"""Cycle de vie d'une manche et vue WebSocket partagée entre les spectateurs."""
import asyncio
import logging
import os
import uuid
from collections import deque

from fastapi import HTTPException

from game import SYMBOLS, simulation
from pipeline import ACTIONS, Pipeline
from storage import Store, now_ms

logger = logging.getLogger("uvicorn.error")


class Board:
    """Projection incrémentale du journal SQL. Reconstructible après un arrêt."""
    def __init__(self, match):
        self.match = match
        self.cells = ["0"] * 10000
        self.players = set()
        self.recent = deque(maxlen=15)
        self.times = deque()
        self.actions = self.captures = self.seq = self.last_ms = 0

    def apply(self, events):
        for e in events:
            if e["match_id"] != self.match["match_id"] or e["seq"] <= self.seq:
                continue
            self.seq = e["seq"]
            self.actions += 1
            self.captures += e["outcome"] == "capture"
            self.players.add(e["player_id"])
            self.cells[e["y"] * 100 + e["x"]] = SYMBOLS[e["team"]]
            self.recent.appendleft(e)
            self.times.append(e["ts"])
            self.last_ms = max(self.last_ms, e["ts"])

    def snapshot(self, now):
        self.times = deque(t for t in self.times if t > now - 3000)
        return {
            **self.match, "now": now, "board": "".join(self.cells), "actions": self.actions,
            "captures": self.captures, "players": len(self.players), "rate": round(len(self.times) / 3, 1),
            "recent": list(self.recent),
        }


class Arena:
    def __init__(self):
        self.store = Store(os.environ["DATABASE_URL"])
        self.pipeline = Pipeline(os.environ["KAFKA_BOOTSTRAP"], self.store)
        self.control, self.refresh = asyncio.Lock(), asyncio.Lock()
        self.scenario = self.sim_task = None
        self.accepted = self.rejected = 0
        self.subscribers = set()

    async def start(self):
        self.board = Board(await self.store.start())
        for _ in range(60):
            try:
                await self.pipeline.start()
                break
            except Exception:
                logger.exception("En attente du courtier Kafka")
                await self.pipeline.stop()
                await asyncio.sleep(3)
        else:
            raise RuntimeError("Impossible de joindre Kafka")
        await self.state()
        self.broadcast_task = asyncio.create_task(self.broadcast())

    async def close(self):
        await self.stop_simulation()
        self.broadcast_task.cancel()
        await asyncio.gather(self.broadcast_task, return_exceptions=True)
        await self.pipeline.stop()
        await self.store.pool.close()

    async def new(self, duration):
        async with self.control:
            await self.stop_simulation()
            async with self.refresh:
                self.board = Board(await self.store.new_match(duration))
                self.accepted = 0
            self.pipeline.changed.set()
            return await self.state()

    async def health(self):
        status = await self.store.spark_status()
        heartbeat = status.get("heartbeat_ms")
        kafka = self.pipeline.healthy
        return {
            "ok": kafka, "kafka": kafka,
            "spark": bool(heartbeat and now_ms() - heartbeat < 20_000),
            "spark_time": heartbeat,
        }

    async def state(self):
        async with self.refresh:
            now = now_ms()
            board = self.board
            match_id = board.match["match_id"]
            async for batch in self.store.batches(match_id, board.seq):
                board.apply(batch)
            zones = await self.store.zones(match_id, board.last_ms, now) if board.actions else []
            return {
                **board.snapshot(now), **await self.health(),
                "scenario": self.scenario, "window_end": zones[0]["window_end"] if zones else None,
                "zones": [{key: row[key] for key in ("zx", "zy", "actions", "captures")} for row in zones],
                "submitted": self.accepted, "duplicates": self.pipeline.duplicates, "rejected": self.rejected,
            }

    async def broadcast(self):
        # Une seule vue SQL pour toutes les connexions. Un spectateur lent ne
        # bloque personne et reçoit directement le dernier instantané complet.
        while True:
            try:
                try:
                    await asyncio.wait_for(self.pipeline.changed.wait(), 1.5)
                except asyncio.TimeoutError:
                    pass
                await asyncio.sleep(0.5)
                self.pipeline.changed.clear()
                if self.subscribers:
                    payload = await self.state()
                    for queue in self.subscribers:
                        if queue.full():
                            queue.get_nowait()
                        queue.put_nowait(payload)
            except Exception:
                logger.exception("Actualisation de la partie différée")
                await asyncio.sleep(1)

    def require_open(self):
        if now_ms() >= self.board.match["ends_at"]:
            raise HTTPException(409, "Manche terminée. Ouvre une nouvelle manche.")
        if not self.pipeline.healthy:
            raise HTTPException(503, "Connexion à Kafka en cours.")

    async def play(self, action):
        async with self.control:
            self.require_open()
            if action["match_id"] != self.board.match["match_id"]:
                raise HTTPException(409, "Une autre manche a commencé.")
            if self.scenario == "duel" and (action["x"] // 10, action["y"] // 10) in ((2, 2), (7, 2)):
                raise HTTPException(409, "Zone réservée au scénario témoin.")
            action["ts"] = now_ms()
            await asyncio.wait_for(self.pipeline.send(ACTIONS, [action]), timeout=8)
            self.accepted += 1
        return {"ok": True, "event_id": action["event_id"]}

    async def stop_simulation(self):
        if self.sim_task:
            self.sim_task.cancel()
            await asyncio.gather(self.sim_task, return_exceptions=True)
            self.sim_task = self.scenario = None
            self.pipeline.changed.set()

    async def simulate(self, config):
        async with self.control:
            if config.scenario == "stop":
                await self.stop_simulation()
                return {"ok": True, "scenario": None}
            self.require_open()
            if self.scenario:
                raise HTTPException(409, "Arrête la simulation en cours avant de continuer.")
            start = now_ms()
            if config.scenario == "duel":
                if self.accepted or (await self.state())["actions"]:
                    raise HTTPException(409, "Le scénario témoin nécessite une manche vierge.")
                start = (start // 5000 + 1) * 5000
                if start + 15_000 >= self.board.match["ends_at"]:
                    raise HTTPException(409, "Temps insuffisant. Lance une nouvelle manche.")
            self.scenario = config.scenario
            self.sim_task = asyncio.create_task(self.run(config, start))
            self.pipeline.changed.set()
            return {"ok": True, "scenario": config.scenario, "start": start}

    async def run(self, config, start):
        """L'horloge règle le nombre de coups dus. Tous passent par pixel.actions."""
        match = self.board.match
        try:
            gen = simulation(config.scenario, config.seed)
            count = 160 if config.scenario == "duel" else config.seconds * config.rate
            duration_ms = 15_000 if config.scenario == "duel" else config.seconds * 1000
            sent = 0
            while sent < count:
                now = now_ms()
                if now >= match["ends_at"]:
                    break
                due = min(count, (now - start) * count // duration_ms + 1)
                if due <= sent:
                    await asyncio.sleep(0.05)
                    continue
                batch = [
                    {**next(gen), "match_id": match["match_id"], "event_id": uuid.uuid4().hex, "ts": now}
                    for _ in range(min(200, due - sent))
                ]
                await asyncio.wait_for(self.pipeline.send(ACTIONS, batch), timeout=10)
                sent += len(batch)
                self.accepted += len(batch)
        except Exception:
            logger.exception("Simulation interrompue")
        finally:
            self.scenario = None
            self.pipeline.changed.set()
