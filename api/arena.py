"""Cycle de vie d'une manche et vue WebSocket partagée entre les spectateurs."""
import asyncio
import json
import logging
import os
import uuid
from collections import deque
from itertools import islice

from fastapi import HTTPException

from game import RESERVED, SYMBOLS, TEAMS, simulation
from pipeline import ACTIONS, Pipeline
from rules import RULES
from storage import Store, now_ms

ZONE_FIELDS = ("zx", "zy", "actions", "captures", "reciprocal", "flows")
CHALLENGE_SECONDS = 60
CHALLENGE_RATE = 3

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
        self.latency = None

    def apply(self, events):
        for e in events:
            if e["match_id"] != self.match["match_id"] or e["seq"] <= self.seq:
                continue
            self.seq = e["seq"]
            self.latency = None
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

    async def recent_latency(self, store):
        """Réutiliser un échantillon seulement après toutes les confirmations."""
        if not self.actions:
            return None
        if self.latency is not None:
            return self.latency
        latest, confirmed = await store.latency_sample(self.match["match_id"], 2000, self.seq)
        if confirmed:
            self.latency = latest
        return latest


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
        match = self.board.match
        if match["challenge_team"] is not None and not match["challenge_interrupted"] and now_ms() < match["ends_at"]:
            self.start_challenge(resume=True)
        await self.state()
        self.broadcast_task = asyncio.create_task(self.broadcast())

    async def close(self):
        await self.stop_simulation()
        self.broadcast_task.cancel()
        await asyncio.gather(self.broadcast_task, return_exceptions=True)
        await self.pipeline.stop()
        await self.store.pool.close()

    async def new(self, duration, challenge_team=None):
        async with self.control:
            if challenge_team is not None and not self.pipeline.healthy:
                raise HTTPException(503, "Connexion à Kafka en cours.")
            await self.stop_simulation()
            async with self.refresh:
                # La manche et son adversaire deviennent visibles simultanément.
                self.board = Board(await self.store.new_match(duration, challenge_team))
                self.accepted = 0
                if challenge_team is not None:
                    self.start_challenge()
            self.pipeline.changed.set()
            return await self.state()

    def start_challenge(self, resume=False):
        match = self.board.match
        self.scenario = "challenge"
        self.sim_task = asyncio.create_task(self.run(
            "challenge", match["started_at"], match["challenge_team"], CHALLENGE_RATE, CHALLENGE_SECONDS,
            resume=resume,
        ))

    async def health(self, status=None):
        status = status if status is not None else await self.store.spark_status()
        heartbeat = status.get("heartbeat_ms")
        kafka = self.pipeline.healthy
        return {
            "ok": kafka, "kafka": kafka,
            "spark": bool(heartbeat and now_ms() - heartbeat < 20_000),
            "spark_time": heartbeat,
        }

    async def observe(self, board, status):
        """Retards de chaque étage : arbitre, Spark et latences récentes."""
        try:
            details = json.loads(status.get("details") or "{}")
            aggregated = int(details.get("max_ts") or 0)
            progress = details.get("progress") or {}
            done = {int(k): int(v) for k, v in (progress.get("end_offsets") or {}).items()}
        except (TypeError, ValueError, AttributeError):
            # Une mesure de supervision indisponible ne doit pas interrompre le jeu.
            aggregated, progress, done = 0, {}, {}
        end_offsets = self.pipeline.resolved_end
        known = end_offsets and end_offsets.keys() <= done.keys()
        return {
            "arbiter_lag": self.pipeline.lag,
            # Résultats publiés dans pixel.resolved que Spark n'a pas encore traités.
            "spark_lag": sum(max(0, end - done[part]) for part, end in end_offsets.items()) if known else None,
            "spark": progress,
            # Écart entre le dernier coup arbitré et le dernier coup agrégé par Spark.
            "analysis_delay_ms": max(0, board.last_ms - max(aggregated, board.match["started_at"])),
            "latency": await board.recent_latency(self.store),
        }

    async def state(self):
        async with self.refresh:
            board = self.board
            match_id = board.match["match_id"]
            visible = self.pipeline.applied_end
            async for batch in self.store.batches(match_id, board.seq):
                board.apply(batch)
            zones = await self.store.zones(match_id, board.last_ms, now_ms()) if board.actions else []
            status = await self.store.spark_status()
            observed = await self.observe(board, status)
            return {
                **board.snapshot(now_ms()), **await self.health(status),
                "pending_moves": self.pipeline.pending_moves(visible),
                "scenario": self.scenario, "window_end": zones[0]["window_end"] if zones else None,
                "zones": [{key: row[key] for key in ZONE_FIELDS} for row in zones],
                "submitted": self.accepted, "duplicates": self.pipeline.duplicates, "rejected": self.rejected,
                "rules": RULES, "pipeline": observed,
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
                    # La grille complète est identique pour tous les spectateurs.
                    payload = json.dumps(await self.state(), ensure_ascii=False, separators=(",", ":"))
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
            zone = action["x"] // 10, action["y"] // 10
            challenge_team = self.board.match["challenge_team"]
            if challenge_team is not None:
                if self.board.match["challenge_interrupted"]:
                    raise HTTPException(409, "Défi interrompu. Ouvre une nouvelle manche.")
                if action["team"] != TEAMS[challenge_team]:
                    raise HTTPException(409, "Le défi se joue avec l’équipe choisie au départ.")
                if zone != (4, 4):
                    raise HTTPException(409, "Le défi se joue uniquement dans la zone (4, 4).")
            if zone in RESERVED.get(self.scenario, ()):
                raise HTTPException(409, "Zone réservée au scénario témoin.")
            action["ts"] = now_ms()
            async with asyncio.timeout(8):
                await self.pipeline.send(ACTIONS, [action])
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
            if config.match_id is not None and config.match_id != self.board.match["match_id"]:
                raise HTTPException(409, "Une autre manche a commencé.")
            if self.board.match["challenge_team"] is not None:
                raise HTTPException(409, "Ouvre une nouvelle manche pour quitter le défi.")
            if config.scenario == "stop":
                await self.stop_simulation()
                return {"ok": True, "scenario": None}
            self.require_open()
            if self.scenario:
                raise HTTPException(409, "Arrête la simulation en cours avant de continuer.")
            start = now_ms()
            if config.scenario in RESERVED:
                if self.accepted or (await self.state())["actions"]:
                    raise HTTPException(409, "Le scénario témoin nécessite une manche vierge.")
                start = (start // 5000 + 1) * 5000
                if start + 15_000 >= self.board.match["ends_at"]:
                    raise HTTPException(409, "Temps insuffisant. Lance une nouvelle manche.")
            self.scenario = config.scenario
            self.sim_task = asyncio.create_task(self.run(config.scenario, start, config.seed,
                                                         config.rate, config.seconds))
            self.pipeline.changed.set()
            return {"ok": True, "scenario": config.scenario, "start": start}

    async def run(self, scenario, start, seed, rate, seconds, *, resume=False):
        """L'horloge règle le nombre de coups dus. Tous passent par pixel.actions."""
        match = self.board.match
        try:
            gen = simulation(scenario, seed)
            witness = scenario in RESERVED
            count = 160 if witness else seconds * rate
            duration_ms = 15_000 if witness else seconds * 1000
            sent = 0
            if resume:
                # Après redémarrage, reprendre au prochain coup prévu. Ne jamais
                # rejouer les coups déjà émis ni envoyer en rafale les coups manqués.
                sent = min(count, max(0, (now_ms() - start) * count // duration_ms + 1))
                gen = islice(gen, sent, None)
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
                async with asyncio.timeout(10):
                    await self.pipeline.send(ACTIONS, batch)
                sent += len(batch)
                self.accepted += len(batch)
        except Exception:
            logger.exception("Simulation interrompue")
            if scenario == "challenge":
                match["challenge_interrupted"] = True
                try:
                    await self.store.interrupt_challenge(match["match_id"])
                except Exception:
                    logger.exception("Échec de l’enregistrement du défi interrompu")
        finally:
            self.scenario = None
            self.pipeline.changed.set()
