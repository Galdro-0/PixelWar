"""Agrégateur : ouvre les tours, moyenne les poids et ne sert un modèle que s'il progresse.

Il ne lit jamais pixel.resolved ni les topics régionaux. Le modèle candidat reçoit
les tours FedAvgM. Le modèle servi ne change que si le candidat fait mieux sur les
exemples de contrôle de l'ensemble des nœuds, évalués sur place.
"""
import asyncio
import json
import logging
import os
from pathlib import Path

import numpy as np
from psycopg.types.json import Jsonb
from psycopg_pool import AsyncConnectionPool

import bus
import model as M

PERIOD, PATIENCE = float(os.getenv("ROUND_SECONDS", "15")), 6
MIN_NODES, MIN_HOLDOUT = 2, 60
MOMENTUM = 0.5
MARGIN = 0.995         # gain minimal de 0,5 % sur la perte, pour ignorer les écarts infimes
STRIKES = 4            # contrôles perdus avant de ramener le candidat au modèle servi


class Federation:
    """État du modèle global. Testable sans Kafka ni PostgreSQL."""

    def __init__(self, shipped, min_nodes=MIN_NODES, min_holdout=MIN_HOLDOUT):
        self.min_nodes, self.min_holdout = min_nodes, min_holdout
        self.round, self.version = 0, shipped["version"]
        self.threshold = shipped["threshold"]
        self.served = M.unpack(shipped["weights"])
        self.candidate, self.velocity, self.strikes = self.served.copy(), np.zeros(M.SIZE), 0

    def announce(self):
        self.round += 1
        return {"round": self.round,
                "served": {"version": self.version, "threshold": self.threshold, "weights": M.pack(self.served)},
                "candidate": {"weights": M.pack(self.candidate)}}

    def close(self, replies):
        """Clôt un tour avec les réponses reçues à temps. Les absents ne bloquent rien."""
        checks = [(r["holdout"], r["check"]) for r in replies if r.get("check")]
        held = sum(n for n, _ in checks)
        result = {"round": self.round, "holdout": held, "loss_served": None, "loss_candidate": None,
                  "promoted": False, "participants": 0, "examples": 0}
        if held:
            for name in ("served", "candidate"):
                result["loss_" + name] = sum(n * c[name]["loss"] for n, c in checks) / held
            moved = not np.array_equal(self.served, self.candidate)
            if moved and held >= self.min_holdout:
                if result["loss_candidate"] < MARGIN * result["loss_served"]:
                    self.promote(sum(np.array(c["candidate"]["counts"]) for _, c in checks))
                    result["promoted"] = True
                elif result["loss_candidate"] > result["loss_served"]:
                    self.strikes += 1
        updates = []
        for r in replies:
            try:
                if r.get("weights"):
                    updates.append((M.unpack(r["weights"]), r["samples"]))
            except ValueError:
                logging.warning("Poids illisibles du nœud %s", r["node"])
        if self.strikes >= STRIKES:
            # Les poids reçus partent de l'ancien candidat : ne pas les mélanger.
            self.candidate, self.velocity, self.strikes = self.served.copy(), np.zeros(M.SIZE), 0
        elif len(updates) >= self.min_nodes:
            self.candidate, self.velocity = M.server_step(self.candidate, self.velocity, updates, MOMENTUM)
            result.update(participants=len(updates), examples=sum(n for _, n in updates))
        return result

    def promote(self, counts):
        self.served, self.version, self.strikes = self.candidate.copy(), self.version + 1, 0
        # Trop peu de duels de contrôle donneraient un seuil instable : garder l'ancien.
        if counts[0][0] + counts[0][2] >= 30:
            self.threshold = M.best_threshold(counts)


class Archive:
    """Bilan des tours, prévisions et modèle dans PostgreSQL, pour l'API et l'audit."""

    def __init__(self, pool):
        self.pool = pool

    async def restore(self, fed):
        async with self.pool.connection() as con:
            row = await (await con.execute(
                "SELECT round, version, threshold, served, candidate FROM fl_model WHERE id = 1")).fetchone()
        if row:
            fed.round, fed.version, fed.threshold = row[:3]
            fed.served, fed.candidate = M.unpack(row[3]), M.unpack(row[4])

    async def save(self, fed, result, replies, sizes):
        async with self.pool.connection() as con:
            await con.execute("""
                INSERT INTO fl_model(id, round, version, threshold, served, candidate, updated_ms)
                VALUES (1, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (id) DO UPDATE SET (round, version, threshold, served, candidate, updated_ms) =
                    (EXCLUDED.round, EXCLUDED.version, EXCLUDED.threshold, EXCLUDED.served,
                     EXCLUDED.candidate, EXCLUDED.updated_ms)
                """, (fed.round, fed.version, fed.threshold, M.pack(fed.served), M.pack(fed.candidate), bus.now_ms()))
            for r in replies:
                await con.execute("""
                    INSERT INTO fl_nodes(node, seen_ms, round, events, samples, positives, holdout, trained)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (node) DO UPDATE SET (seen_ms, round, events, samples, positives, holdout, trained) =
                        (EXCLUDED.seen_ms, EXCLUDED.round, EXCLUDED.events, EXCLUDED.samples,
                         EXCLUDED.positives, EXCLUDED.holdout, EXCLUDED.trained)
                    """, (r["node"], bus.now_ms(), r["round"], r["events"], r["samples"], r["positives"],
                          r["holdout"], bool(r.get("weights"))))
            # Un tour sans apprentissage ni promotion n'apporte rien à l'historique.
            if result["participants"] or result["promoted"]:
                await con.execute("""
                    INSERT INTO fl_rounds(round, at_ms, participants, examples, holdout, loss_served,
                                          loss_candidate, promoted, version, threshold, bytes)
                    VALUES (%(round)s, %(at)s, %(participants)s, %(examples)s, %(holdout)s, %(loss_served)s,
                            %(loss_candidate)s, %(promoted)s, %(version)s, %(threshold)s, %(bytes)s)
                    ON CONFLICT (round) DO NOTHING
                    """, {**result, "at": bus.now_ms(), "version": fed.version, "threshold": fed.threshold,
                          "bytes": sizes})

    async def forecasts(self, messages):
        rows = [{"match_id": m["match_id"], "t": m["t"], "zx": zx, "zy": zy, "p": p,
                 "alert": p >= m["threshold"], "version": m["version"]}
                for m in messages for zx, zy, p in m["zones"]]
        async with self.pool.connection() as con:
            await con.execute("""
                INSERT INTO fl_forecasts(match_id, t, zx, zy, p, alert, version)
                SELECT match_id, t, zx, zy, p, alert, version FROM jsonb_to_recordset(%s)
                    AS f(match_id text, t bigint, zx int, zy int, p real, alert boolean, version int)
                ON CONFLICT DO NOTHING
                """, (Jsonb(rows),))


async def main():
    fed = Federation(json.loads(Path(__file__).with_name("modele.json").read_text(encoding="utf8")))
    inbox, forecasts, sink = bus.consumer(bus.UPDATES), \
        bus.consumer(bus.FORECASTS, group="pixelwar-agregateur"), bus.producer()

    async def rounds(archive):
        while True:
            opened = asyncio.get_running_loop().time()
            message = bus.encode(fed.announce())
            await sink.send_and_wait(bus.ROUNDS, message)
            replies, size = {}, len(message)
            while len(replies) < bus.NODES:
                left = opened + PATIENCE - asyncio.get_running_loop().time()
                if left <= 0:
                    break
                for records in (await inbox.getmany(timeout_ms=int(1000 * min(left, 0.5)))).values():
                    for record in records:
                        reply = json.loads(record.value)
                        if reply["round"] == fed.round:   # une réponse tardive est ignorée
                            replies[reply["node"]] = reply
                            size += len(record.value)
            result = fed.close(list(replies.values()))
            await archive.save(fed, result, replies.values(), size)
            if result["participants"] or result["promoted"]:
                logging.info("Tour %(round)d · %(participants)d nœuds · %(examples)d exemples · "
                             "perte servie %(loss_served)s, candidate %(loss_candidate)s · promu %(promoted)s", result)
            await asyncio.sleep(max(0, opened + PERIOD - asyncio.get_running_loop().time()))

    async def collect(archive):
        while True:
            batch = await forecasts.getmany(timeout_ms=1000)
            messages = [json.loads(r.value) for records in batch.values() for r in records]
            if messages:
                await archive.forecasts(messages)
                await forecasts.commit()

    async with AsyncConnectionPool(os.environ["DATABASE_URL"], min_size=1, max_size=3, open=False) as pool:
        archive = Archive(pool)
        await archive.restore(fed)
        try:
            for client in (inbox, forecasts, sink):
                await client.start()
            logging.info("Agrégateur prêt · modèle v%d · tour %d", fed.version, fed.round)
            async with asyncio.TaskGroup() as group:
                group.create_task(rounds(archive))
                group.create_task(collect(archive))
        finally:
            for client in (inbox, forecasts, sink):
                await client.stop()


if __name__ == "__main__":
    bus.run(main)
