"""Depuis Docker : docker compose exec api python -m unittest -v test_game."""
import os
import unittest
import uuid
from itertools import islice

import psycopg

from arena import Board
from game import resolve, simulation
from rules import FLOWS, decide, reciprocal, rivals
from storage import Store, now_ms


def zone_flows(events):
    """Arbitrage hors ligne : (coups, reprises, flux) par zone."""
    owners, zones = {}, {}
    for e in events:
        prev = owners.get((e["x"], e["y"]))
        owners[e["x"], e["y"]] = e["team"]
        zone = zones.setdefault((e["x"] // 10, e["y"] // 10), [0, 0, [0] * 12])
        zone[0] += 1
        if prev not in (None, e["team"]):
            zone[1] += 1
            zone[2][FLOWS.index((e["team"], prev))] += 1
    return zones


class Detectors(unittest.TestCase):
    def test_reciprocal_and_rivals(self):
        duel = [0] * 12
        duel[FLOWS.index(("red", "blue"))], duel[FLOWS.index(("blue", "red"))] = 40, 30
        self.assertEqual(reciprocal(duel), 30)
        self.assertEqual(rivals(duel)["teams"], ["blue", "red"])
        one_way = [0] * 12
        one_way[FLOWS.index(("red", "blue"))] = 40
        self.assertEqual(reciprocal(one_way), 0)
        self.assertIsNone(rivals(one_way))
        self.assertIsNone(rivals(None))

    def test_three_methods(self):
        self.assertEqual(decide(80, 0, 0), {"A": True, "B": False, "C": False})    # dessin
        self.assertEqual(decide(80, 40, 0), {"A": True, "B": True, "C": False})    # conquête
        self.assertEqual(decide(80, 70, 30), {"A": True, "B": True, "C": True})    # duel
        self.assertEqual(decide(20, 15, 5), {"A": False, "B": False, "C": True})   # duel lent

    def test_conquest_trap(self):
        zones = zone_flows(simulation("conquest", 1))
        conquest, fight = zones[2, 2], zones[7, 2]
        self.assertEqual(conquest[:2], [80, 40])
        self.assertEqual(reciprocal(conquest[2]), 0)
        self.assertEqual(fight[:2], [80, 70])
        self.assertEqual(reciprocal(fight[2]), 30)
        self.assertEqual(decide(80, 40, 0)["B"], True)  # le piège de la méthode B
        self.assertEqual(set(zones), {(2, 2), (7, 2)})


class Rules(unittest.TestCase):
    def test_three_moves(self):
        prev, version = None, 0
        observed = []
        for team in ("blue", "blue", "red"):
            event = resolve({"team": team}, prev, version)
            prev, version = event["team"], event["pixel_version"]
            observed.append(event["outcome"])
        self.assertEqual(observed, ["first_claim", "same_team", "capture"])
        self.assertEqual(version, 3)

    def test_repeatable(self):
        for scenario in ["duel", "conquest", "battle", "load"]:
            def sample():
                return list(islice(simulation(scenario, 91), 10000))
            events = sample()
            self.assertEqual(events, sample())
            self.assertTrue(all(0 <= e["x"] < 100 and 0 <= e["y"] < 100 for e in events))


@unittest.skipUnless(os.getenv("DATABASE_URL"), "PostgreSQL absent")
class Database(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        # Schéma jetable. La partie et les tables réelles restent intactes.
        self.schema = "test_" + uuid.uuid4().hex
        self.conn = await psycopg.AsyncConnection.connect(os.environ["DATABASE_URL"], autocommit=True)
        await self.conn.execute(f"CREATE SCHEMA {self.schema}")
        self.store = Store(os.environ["DATABASE_URL"] + "?options=-csearch_path%3D" + self.schema)
        self.match = await self.store.start()

    async def asyncTearDown(self):
        await self.store.pool.close()
        await self.conn.execute(f"DROP SCHEMA {self.schema} CASCADE")
        await self.conn.close()

    async def test_duel_outbox_and_replay(self):
        key = self.match["match_id"]
        events = [dict(e, match_id=key, event_id=str(n), ts=now_ms())
                  for n, e in enumerate(simulation("duel", 42))]
        self.assertEqual(await self.store.apply(key, events + events), 160)
        self.assertEqual(await self.store.apply(key, events), 0)
        sent = await self.store.pending()
        self.assertEqual(len(sent), 160)
        await self.store.sent([e["seq"] for e in sent])
        self.assertEqual(await self.store.pending(), [])
        board = Board(self.match)
        async for batch in self.store.batches(key):
            board.apply(batch)
        board.apply(await self.store.events(key))
        snapshot = board.snapshot(now_ms())
        self.assertEqual(snapshot["captures"], 70)
        self.assertEqual(snapshot["actions"], 160)
        self.assertEqual(snapshot["board"].count("0"), 9910)
        self.assertEqual(snapshot["board"].count("1"), 80)
        self.assertEqual(snapshot["board"].count("2"), 10)
        self.assertEqual(await self.store.zones(key, now_ms(), now_ms()), [])
        self.assertEqual((await self.store.history())[0]["actions"], 160)
        other = await self.store.new_match(120)
        self.assertEqual(await self.store.events(other["match_id"]), [])

    async def test_latency_and_alert_episodes(self):
        key = self.match["match_id"]
        events = [dict(e, match_id=key, event_id=str(n), ts=now_ms())
                  for n, e in enumerate(simulation("conquest", 7))]
        await self.store.apply(key, events)
        await self.store.sent([e["seq"] for e in await self.store.pending()])
        latency = await self.store.latency(key)
        self.assertEqual(latency["moves"], 160)
        self.assertGreaterEqual(latency["arbiter_p50"], 0)
        self.assertLessEqual(latency["arbiter_p50"], latency["arbiter_p99"])
        self.assertLessEqual(latency["arbiter_p99"], latency["resolved_max"])
        # Trois fenêtres consécutives, une interruption, puis une quatrième.
        zones = zone_flows(events)
        async with self.store.pool.connection() as con:
            for end in (5000, 10000, 15000, 25000):
                for (zx, zy), (actions, captures, flows) in zones.items():
                    await con.execute(
                        "INSERT INTO zone_metrics VALUES (%s,%s,%s,%s,%s,%s,0,%s,%s)",
                        (key, end, zx, zy, actions, captures, reciprocal(flows), flows))
        episodes = await self.store.alerts(key)
        by_method = {}
        for e in episodes:
            by_method.setdefault(e["method"], set()).add((e["zx"], e["zy"], e["first_end"], e["windows"]))
        self.assertEqual(by_method["A"], {(z, 2, s, n) for z in (2, 7) for s, n in ((5000, 3), (25000, 1))})
        self.assertEqual(by_method["B"], by_method["A"])
        self.assertEqual(by_method["C"], {(7, 2, 5000, 3), (7, 2, 25000, 1)})
        duel = next(e for e in episodes if e["method"] == "C")
        self.assertEqual(duel["rivals"]["teams"], ["blue", "red"])
        rows = await self.store.metrics(key)
        self.assertEqual(sum(r["duel_alert"] for r in rows), 4)
        self.assertEqual({r["rivals"] for r in rows if r["duel_alert"]}, {"blue-red"})
