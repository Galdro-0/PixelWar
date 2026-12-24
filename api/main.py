"""API de démonstration locale de PixelWar. Utiliser un seul processus Uvicorn."""
import asyncio
import csv
import io
import json
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Query, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.exception_handlers import http_exception_handler, request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, model_validator

from arena import CHALLENGE_SECONDS, Arena
from rules import FLOWS, RULES


class Move(BaseModel):
    match_id: str = Field(min_length=1, max_length=64)
    player_id: str = Field(min_length=1, max_length=64, pattern=r"^[\w .-]+$")
    event_id: str = Field(min_length=1, max_length=128, pattern=r"^[\w:.-]+$")
    team: Literal["blue", "red", "green", "yellow"]
    x: int = Field(ge=0, le=99, strict=True)
    y: int = Field(ge=0, le=99, strict=True)


class NewMatch(BaseModel):
    duration: int = Field(default=300, ge=1, le=86400)
    challenge_team: int | None = Field(default=None, ge=0, le=3, strict=True)

    @model_validator(mode="after")
    def challenge_duration(self):
        if self.challenge_team is not None:
            if "duration" in self.model_fields_set and self.duration != CHALLENGE_SECONDS:
                raise ValueError("Le défi dure exactement 60 secondes.")
            self.duration = CHALLENGE_SECONDS
        return self


class Scenario(BaseModel):
    scenario: Literal["battle", "duel", "conquest", "load", "stop"]
    match_id: str | None = Field(default=None, min_length=1, max_length=64)
    rate: int = Field(default=200, ge=1, le=1000)
    seconds: int = Field(default=30, ge=1, le=3600)
    seed: int = 42


class PlayerStats(BaseModel):
    player_id: str
    actions: int
    captures: int


class ContestedPixel(BaseModel):
    x: int
    y: int
    captures: int


class PeakZone(BaseModel):
    zx: int
    zy: int
    reciprocal: int
    window_end: int


class Summary(BaseModel):
    match_id: str
    started_at: int
    ends_at: int
    actions: int
    captures: int
    players: int
    occupied: int
    top_player: PlayerStats | None
    most_contested: ContestedPixel | None
    peak_zone: PeakZone | None


@asynccontextmanager
async def lifespan(app):
    app.state.arena = Arena()
    await app.state.arena.start()
    try:
        yield
    finally:
        await app.state.arena.close()


app = FastAPI(title="PixelWar", version="3.0.0", lifespan=lifespan)
app.add_middleware(GZipMiddleware, minimum_size=2048, compresslevel=3)


@app.middleware("http")
async def cache_policy(request: Request, call_next):
    """index.html toujours revalidé ; fichiers Vite nommés par leur empreinte, immuables."""
    response = await call_next(request)
    path = request.url.path
    if path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    elif path.startswith("/assets/"):
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    else:
        response.headers["Cache-Control"] = "no-cache"
    return response


@app.exception_handler(RequestValidationError)
async def invalid(request: Request, error: RequestValidationError):
    if request.url.path == "/api/play":
        app.state.arena.rejected += 1
    return await request_validation_exception_handler(request, error)


@app.exception_handler(HTTPException)
async def rejected(request: Request, error: HTTPException):
    if request.url.path == "/api/play":
        app.state.arena.rejected += 1
    return await http_exception_handler(request, error)


@app.get("/api/health")
async def health():
    return await app.state.arena.health()


@app.get("/api/state")
async def state():
    return await app.state.arena.state()


@app.post("/api/new")
async def new_match(settings: NewMatch):
    """Ouvre une manche libre ou lance le défi de 60 s en zone (4, 4)."""
    return await app.state.arena.new(settings.duration, settings.challenge_team)


@app.post("/api/play", status_code=202)
async def play(move: Move):
    try:
        return await app.state.arena.play(move.model_dump())
    except asyncio.TimeoutError:
        raise HTTPException(503, "Kafka n'a pas confirmé le coup. Réessaie avec le même identifiant.")


@app.post("/api/sim")
async def simulate(settings: Scenario):
    return await app.state.arena.simulate(settings)


@app.get("/api/matches")
async def matches():
    return await app.state.arena.store.history()


@app.get("/api/summary", response_model=Summary)
async def summary(match_id: str = Query(min_length=1, max_length=64)):
    """Bilan de manche. Le premier joueur est classé par coups, puis reprises.

    Le pixel le plus disputé a subi le plus de captures. Le pic est le maximum
    de réciprocité d’une seule fenêtre Spark, nul en l’absence d’échanges.
    """
    result = await app.state.arena.store.summary(match_id)
    if result is None:
        raise HTTPException(404, "Manche introuvable.")
    return result


@app.get("/api/replay")
async def replay(match_id: str):
    async def stream():
        yield "["
        separator = ""
        async for batch in app.state.arena.store.batches(match_id):
            yield separator + json.dumps(batch, separators=(",", ":"))[1:-1]
            separator = ","
        yield "]"

    return StreamingResponse(stream(), media_type="application/json")


@app.get("/api/rules")
async def rules():
    """Seuils des trois méthodes et ordre des douze flux de reprises."""
    return {"rules": RULES, "flows": ["-".join(pair) for pair in FLOWS]}


@app.get("/api/alerts")
async def alerts(match_id: str, limit: int = 60):
    """Chronologie des épisodes d'alerte, par zone et par méthode."""
    return await app.state.arena.store.alerts(match_id, max(1, min(limit, 500)))


@app.get("/api/latency")
async def latency(match_id: str, recent: int | None = Query(default=None, ge=0)):
    """Percentiles des délais d'arbitrage et de publication d'une manche."""
    return await app.state.arena.store.latency(match_id, recent)


@app.get("/api/federation")
async def federation(match_id: str = Query(min_length=1, max_length=64)):
    """Tours fédérés, nœuds et prévisions de duel confrontées aux mesures de Spark."""
    return await app.state.arena.store.federation(match_id)


@app.get("/api/export.csv")
async def export_csv(match_id: str):
    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=[
        "match_id", "window_end", "zx", "zy", "actions", "captures", "reciprocal", "conflict_pct",
        "volume_alert", "conflict_alert", "duel_alert", "rivals", "updated_ms",
    ])
    writer.writeheader()
    writer.writerows(await app.state.arena.store.metrics(match_id))
    return Response(output.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="pixelwar.csv"'})


@app.websocket("/ws")
async def socket(ws: WebSocket):
    await ws.accept()
    arena = app.state.arena
    queue = asyncio.Queue(maxsize=1)
    try:
        payload = await arena.state()
        arena.subscribers.add(queue)
        await ws.send_json(payload)
        while True:
            await ws.send_text(await queue.get())
    except WebSocketDisconnect:
        pass
    finally:
        arena.subscribers.discard(queue)


if Path("/web").is_dir():
    app.mount("/", StaticFiles(directory="/web", html=True), name="web")
