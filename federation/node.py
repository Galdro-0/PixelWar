"""Nœud fédéré : garde les coups de sa région, prévoit les duels, entraîne sur place.

Il lit pixel.region.N et fl.rounds. Il publie ses poids et des comptes agrégés dans
fl.updates, ses prévisions par zone dans fl.forecasts. Aucun coup ne sort du nœud.
"""
import asyncio
import json
import logging
import os
import sqlite3
from bisect import insort
from collections import defaultdict, deque
from pathlib import Path
from zlib import crc32

import numpy as np
from aiokafka import TopicPartition

import bus
import model as M
from features import FEATURES, HORIZON, STEP, WINDOW, alert, compact, vector, window

GRACE = 1_500          # délai laissé aux derniers coups d'une fenêtre pour arriver
KEEP = WINDOW + HORIZON + 2 * STEP
CAPACITY = 4_000       # exemples conservés pour l'entraînement
MIN_TRAIN, MIN_POSITIVES = 40, 3
LOCAL = {"epochs": 4, "rate": 0.3}


class Region:
    """Journal local, exemples et horloge d'une région. Testable sans Kafka."""

    def __init__(self, path=":memory:"):
        self.db = sqlite3.connect(path)
        self.db.executescript("""
            PRAGMA journal_mode = WAL;
            CREATE TABLE IF NOT EXISTS events (
                match_id text, event_id text, ts int, zone int, cell int, team text, prev text,
                PRIMARY KEY (match_id, event_id)) WITHOUT ROWID;
            CREATE INDEX IF NOT EXISTS by_time ON events(ts);
            CREATE TABLE IF NOT EXISTS samples (
                match_id text, zone int, t int, x text, y int, PRIMARY KEY (match_id, zone, t)) WITHOUT ROWID;
            CREATE TABLE IF NOT EXISTS state (name text PRIMARY KEY, value int);
        """)
        self.matches = defaultdict(lambda: defaultdict(list))  # manche -> zone -> coups récents triés
        self.starts = {}                    # manche -> heure du premier coup connu
        self.pending = {}                   # (manche, zone, t) -> variables en attente d'étiquette
        self.flags = {}                     # (manche, zone, t) -> décision de la méthode C
        self.offset, self.clock = self.get("offset", 0), self.get("clock", 0)
        self.late = 0
        rows = self.db.execute("SELECT match_id, zone, ts, cell, team, prev FROM events WHERE ts >= ? ORDER BY ts",
                               (self.clock - KEEP,))
        for match, zone, *event in rows:
            self.matches[match][zone].append(tuple(event))
            self.starts.setdefault(match, event[0])
        # Reprendre les exemples encore sans étiquette au moment de l'arrêt.
        for match, zones in self.matches.items():
            for t in range(self.clock - HORIZON + STEP, self.clock + 1, STEP):
                self.tick(match, zones, t)
        self.data = deque(maxlen=CAPACITY)
        for match, zone, x, y in self.db.execute(
                "SELECT match_id, zone, x, y FROM (SELECT * FROM samples ORDER BY t DESC LIMIT ?) ORDER BY t",
                (CAPACITY,)):
            self.data.append((self.holdout(match, zone), json.loads(x), y))
        self.total = self.db.execute("SELECT count(*) FROM events").fetchone()[0]

    def get(self, name, default):
        row = self.db.execute("SELECT value FROM state WHERE name = ?", (name,)).fetchone()
        return row[0] if row else default

    def put(self, **values):
        self.db.executemany("INSERT OR REPLACE INTO state VALUES (?, ?)", values.items())

    @staticmethod
    def holdout(match, zone):
        """Un quart des zones sert au contrôle. Une zone entière reste du même côté :
        deux fenêtres voisines, presque identiques, ne sont jamais séparées."""
        return crc32(f"{match}:{zone}".encode()) % 4 == 0

    def ingest(self, events, offset):
        """Coups et offset Kafka dans la même transaction : ni perte ni double compte."""
        with self.db:
            for e in events:
                zone = e["y"] // 10 * 10 + e["x"] // 10
                ts, cell, team, prev = item = compact(e)
                added = self.db.execute("INSERT OR IGNORE INTO events VALUES (?,?,?,?,?,?,?)",
                                        (e["match_id"], e["event_id"], ts, zone, cell, team, prev)).rowcount
                if added:
                    self.total += 1
                    self.late += ts < self.clock
                    insort(self.matches[e["match_id"]][zone], item, key=lambda m: m[0])
                    self.starts[e["match_id"]] = min(ts, self.starts.get(e["match_id"], ts))
            self.offset = offset
            self.put(offset=offset)

    def advance(self, until):
        """Avance chaque manche par pas de 5 s, puis renvoie la dernière photographie.

        Une manche ne parcourt que ses propres pas : rejouer une semaine de journal
        ne coûte rien pour les heures sans jeu.
        """
        until = until // STEP * STEP
        if until <= self.clock:
            return None
        order = sorted(self.matches, key=self.starts.get)
        shot = None
        with self.db:
            for match, following in zip(order, [*order[1:], None]):
                zones = self.matches[match]
                last = max(events[-1][0] for events in zones.values())
                t = max(self.clock, self.starts[match] // STEP * STEP)
                while t + STEP <= min(until, last + WINDOW + HORIZON + STEP):
                    t += STEP
                    rows = self.tick(match, zones, t, self.starts.get(following))
                    if t == until and following is None:
                        shot = t, match, rows
            self.clock = until
            self.put(clock=until)
        for match in order:
            zones = {z: kept for z, events in self.matches[match].items()
                     if (kept := [e for e in events if e[0] >= until - KEEP])}
            if zones:
                self.matches[match] = defaultdict(list, zones)
            else:
                del self.matches[match], self.starts[match]
        self.flags = {k: v for k, v in self.flags.items() if k[2] >= until - HORIZON}
        self.pending = {k: v for k, v in self.pending.items() if k[2] > until - HORIZON}
        return shot

    def tick(self, match, zones, t, cut=None):
        """Photographie une manche à l'instant t et étiquette les exemples d'il y a 15 s."""
        rows = []
        for zone, events in zones.items():
            current = window(events, t)
            if not current:
                continue
            fired = self.flags[match, zone, t] = alert(events, t)
            if not fired:
                x = self.pending[match, zone, t] = vector(current, t)
                rows.append((zone, x))
        start = t - HORIZON
        for zone in zones:
            x = self.pending.pop((match, zone, start), None)
            # Une manche remplacée entre-temps n'a pas pu montrer la suite : l'étiquette
            # « pas de duel » serait fausse. L'exemple est écarté.
            if x is None or (cut is not None and t > cut):
                continue
            y = any(self.flags.get((match, zone, start + d), False) for d in range(STEP, HORIZON + 1, STEP))
            self.db.execute("INSERT OR IGNORE INTO samples VALUES (?,?,?,?,?)",
                            (match, zone, start, json.dumps(x), int(y)))
            self.data.append((self.holdout(match, zone), x, int(y)))
        return rows

    def arrays(self, holdout):
        rows = [(x, y) for held, x, y in self.data if held == holdout]
        x = np.array([r[0] for r in rows]).reshape(-1, len(FEATURES))
        return x, np.array([r[1] for r in rows], float)


class Node:
    def __init__(self, number, region):
        self.number, self.region = number, region
        shipped = json.loads(Path(__file__).with_name("modele.json").read_text(encoding="utf8"))
        self.served = {k: shipped[k] for k in ("version", "threshold")} | {"weights": M.unpack(shipped["weights"])}
        self.trained_on = 0         # nombre total d'exemples au dernier entraînement

    def forecast(self, shot):
        """Probabilité d'un duel dans les 15 s, pour les zones actives sans alerte C."""
        t, match, rows = shot
        if not rows:
            return None
        p = M.predict(self.served["weights"], np.array([x for _, x in rows]))
        return {"node": self.number, "match_id": match, "t": t, "version": self.served["version"],
                "threshold": self.served["threshold"],
                "zones": [[zone % 10, zone // 10, round(float(q), 4)] for (zone, _), q in zip(rows, p)]}

    def learn(self, message):
        """Réponse à un tour : contrôle des deux modèles reçus, puis entraînement local."""
        served, candidate = (M.unpack(message[k]["weights"]) for k in ("served", "candidate"))
        self.served = {"version": message["served"]["version"], "threshold": message["served"]["threshold"],
                       "weights": served}
        x, y = self.region.arrays(holdout=False)
        hx, hy = self.region.arrays(holdout=True)
        reply = {"round": message["round"], "node": self.number, "events": self.region.total,
                 "late": self.region.late, "samples": len(y), "positives": int(y.sum()), "holdout": len(hy)}
        if len(hy):
            reply["check"] = {name: {"loss": M.loss(w, hx, hy), "counts": M.counts(M.predict(w, hx), hy).tolist()}
                              for name, w in (("served", served), ("candidate", candidate))}
        seen = self.region.db.execute("SELECT count(*) FROM samples").fetchone()[0]
        if len(y) >= MIN_TRAIN and y.sum() >= MIN_POSITIVES and seen > self.trained_on:
            reply["weights"] = M.pack(M.train(candidate, x, y, seed=message["round"], **LOCAL))
            self.trained_on = seen
        return reply


async def main():
    number = int(os.environ["REGION"])
    region = Region(Path(os.getenv("DATA_DIR", "/data")) / "noeud.db")
    node = Node(number, region)
    partition = TopicPartition(bus.region(number), 0)
    moves, rounds, sink = bus.consumer(), bus.consumer(bus.ROUNDS), bus.producer()

    async def play():
        latest = heard = 0
        while True:
            batch = (await moves.getmany(timeout_ms=400, max_records=2000)).get(partition, [])
            now = bus.now_ms()
            if batch:
                events = [json.loads(r.value) for r in batch]
                region.ingest(events, batch[-1].offset + 1)
                latest, heard = max(latest, max(e["ts"] for e in events)), now
            end = moves.highwater(partition)
            # Pendant un rattrapage, les partitions d'origine arrivent dans le désordre.
            # Lire tout l'arriéré avant de faire avancer l'horloge.
            caught_up = end is None or region.offset >= end
            if not caught_up or (latest < now - 10_000 and now - heard < 3_000):
                continue
            shot = region.advance(now - GRACE)
            if shot and shot[0] > bus.now_ms() - 3 * STEP:
                forecast = node.forecast(shot)
                if forecast:
                    await sink.send_and_wait(bus.FORECASTS, bus.encode(forecast))

    async def study():
        async for record in rounds:
            reply = node.learn(json.loads(record.value))
            await sink.send_and_wait(bus.UPDATES, bus.encode(reply))
            logging.info("Tour %d · %d coups locaux · %d exemples · %s", reply["round"], reply["events"],
                         reply["samples"], "poids envoyés" if "weights" in reply else "en veille")

    await sink.start()
    try:
        await moves.start()
        await rounds.start()
        moves.assign([partition])
        start = (await moves.beginning_offsets([partition]))[partition]
        end = (await moves.end_offsets([partition]))[partition]
        # Un offset hors du topic signale un volume Kafka recréé : repartir du début.
        moves.seek(partition, region.offset if start <= region.offset <= end else start)
        logging.info("Nœud %d prêt · %d coups locaux", number, region.total)
        async with asyncio.TaskGroup() as group:
            group.create_task(play())
            group.create_task(study())
    finally:
        for client in (moves, rounds, sink):
            await client.stop()
        region.db.close()


if __name__ == "__main__":
    bus.run(main)
