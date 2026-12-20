"""Depuis Docker : docker compose exec api python -m unittest -v test_game."""
import os
import unittest
import uuid
from itertools import islice

import psycopg

from arena import Board
from game import resolve, simulation
from storage import Store, now_ms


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
        for scenario in ["duel", "battle", "load"]:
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
