"""Depuis Docker : docker compose exec api python -m unittest -v test_game."""
import asyncio
import os
import unittest
import uuid
from itertools import islice
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import psycopg
from fastapi import HTTPException

from arena import Arena, Board
from game import resolve, simulation
from main import NewMatch, Scenario, Summary
from pipeline import ACTIONS, Pipeline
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
    def test_challenge_team(self):
        for index in range(4):
            self.assertEqual(NewMatch(challenge_team=index).duration, 60)
        for invalid in (-1, 4, True):
            with self.assertRaises(ValueError):
                NewMatch(challenge_team=invalid)
        with self.assertRaises(ValueError):
            NewMatch(challenge_team=1, duration=120)
        self.assertIsNone(NewMatch().challenge_team)
        self.assertEqual(NewMatch().duration, 300)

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


class Monitoring(unittest.IsolatedAsyncioTestCase):
    async def test_pending_until_database_read(self):
        pipeline = Pipeline("unused", None)
        partition = SimpleNamespace(partition=0)
        consumer = SimpleNamespace(assignment=lambda: [partition], highwater=lambda p: 8,
                                   position=AsyncMock(return_value=8))
        self.assertTrue(pipeline.pending_moves(pipeline.applied_end))
        await pipeline.measure(consumer)
        visible = pipeline.applied_end
        self.assertFalse(pipeline.pending_moves(visible))

        # Le délai du client expire, mais Kafka accuse ensuite réception.
        receipt = asyncio.get_running_loop().create_future()
        pipeline.producer = SimpleNamespace(send=AsyncMock(return_value=receipt))
        action = dict(match_id="match", x=2, y=3)
        task = asyncio.create_task(pipeline.send(ACTIONS, [action]))
        await asyncio.sleep(0)
        self.assertTrue(pipeline.pending_moves(visible))
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        receipt.set_result(SimpleNamespace(partition=0, offset=8))
        await asyncio.sleep(0)
        self.assertEqual(pipeline.in_flight, 0)
        self.assertTrue(pipeline.pending_moves(visible))

        # L'arbitre a avancé pendant la lecture. Seule la grille suivante est complète.
        consumer.position.return_value = 9
        await pipeline.measure(consumer)
        self.assertTrue(pipeline.pending_moves(visible))
        self.assertFalse(pipeline.pending_moves(pipeline.applied_end))

    async def test_failed_send_releases_pending(self):
        pipeline = Pipeline("unused", None)
        pipeline.producer = SimpleNamespace(send=AsyncMock(side_effect=TimeoutError()))
        with self.assertRaises(TimeoutError):
            await pipeline.send(ACTIONS, [dict(match_id="match", x=0, y=0)])
        self.assertFalse(pipeline.pending_moves({0: 1}))

    async def test_partial_offsets_and_invalid_status(self):
        pipeline = SimpleNamespace(lag=0, resolved_end={0: 15, 1: 3})
        arena = SimpleNamespace(pipeline=pipeline, store=None)
        board = Board({"started_at": 10000})
        board.last_ms = 11500
        for details in ("[1]", '{"progress": {"end_offsets": {"0": 15}}}'):
            result = await Arena.observe(arena, board, {"details": details})
            self.assertIsNone(result["spark_lag"])
            self.assertEqual(result["analysis_delay_ms"], 1500)
        status = {"details": '{"max_ts": 11000, "progress": {"end_offsets": {"0": 11, "1": 3}}}'}
        result = await Arena.observe(arena, board, status)
        self.assertEqual(result["spark_lag"], 4)
        self.assertEqual(result["analysis_delay_ms"], 500)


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

    async def test_summary_and_duplicate(self):
        key = self.match["match_id"]
        times = {k: self.match[k] for k in ("match_id", "started_at", "ends_at")}
        self.assertIsNone(await self.store.summary("missing"))
        empty = await self.store.summary(key)
        self.assertEqual(empty, dict(times, actions=0, captures=0, occupied=0, players=0,
                                     top_player=None, most_contested=None, peak_zone=None))
        first = dict(match_id=key, ts=now_ms(), team="blue", player_id="Alice", x=3, y=9, event_id="a")
        second = dict(first, team="red", player_id="Bob", event_id="b")
        events = [first, second, dict(first, event_id="c"), dict(second, event_id="d", x=4)]
        await self.store.apply(key, events + events)
        summary = Summary.model_validate(await self.store.summary(key)).model_dump()
        self.assertEqual(summary, dict(
            times, actions=4, captures=2, occupied=2, players=2,
            top_player={"player_id": "Alice", "actions": 2, "captures": 1},
            most_contested={"x": 3, "y": 9, "captures": 2}, peak_zone=None,
        ))
        new = await self.store.new_match(60)
        await self.store.apply(new["match_id"], [dict(first, match_id=new["match_id"])])
        self.assertEqual((await self.store.summary(key))["actions"], 4)
        self.assertIsNone((await self.store.summary(new["match_id"]))["most_contested"])

    def arena(self):
        with patch.dict(os.environ, {"KAFKA_BOOTSTRAP": "unused"}), patch("arena.Store", return_value=self.store):
            arena = Arena()
        arena.pipeline.last_ok = now_ms()
        self.addAsyncCleanup(arena.stop_simulation)
        return arena

    async def test_stale_simulation(self):
        arena = self.arena()
        state = await arena.new(90)
        with patch.object(arena.pipeline, "send"):
            old = self.match["match_id"]
            with self.assertRaises(HTTPException) as stale:
                await arena.simulate(Scenario(scenario="battle", match_id=old))
            self.assertEqual(stale.exception.status_code, 409)
            await arena.simulate(Scenario(scenario="load", match_id=state["match_id"]))
            with self.assertRaises(HTTPException) as stale:
                await arena.simulate(Scenario(scenario="stop", match_id=old))
            self.assertEqual(stale.exception.status_code, 409)
            self.assertEqual(arena.scenario, "load")
            self.assertTrue((await arena.simulate(Scenario(scenario="stop")))["ok"])

    async def test_interrupted_challenge(self):
        arena = self.arena()
        with patch.object(arena.pipeline, "send", side_effect=TimeoutError()), self.assertLogs("uvicorn.error"):
            state = await arena.new(60, challenge_team=0)
            await arena.sim_task
        self.assertTrue((await arena.state())["challenge_interrupted"])
        self.assertTrue((await self.store.start())["challenge_interrupted"])
        with self.assertRaises(HTTPException) as denied:
            await arena.play(dict(match_id=state["match_id"], x=41, y=42, team="blue"))
        self.assertEqual(denied.exception.status_code, 409)
        self.assertFalse((await arena.new(90))["challenge_interrupted"])

    async def test_challenge_lifecycle(self):
        arena = self.arena()
        with patch.object(arena.pipeline, "send") as send:
            state = await arena.new(60, challenge_team=0)
            self.assertEqual(state["scenario"], "challenge")
            self.assertEqual(state["challenge_team"], 0)
            self.assertEqual(state["ends_at"] - state["started_at"], 60000)
            self.assertEqual((await self.store.start())["challenge_team"], 0)
            self.assertTrue(send.await_count >= 1)
            event = dict(match_id=state["match_id"], x=40, y=49, team="blue", player_id="Alice", event_id="a")
            for invalid in (dict(event, team="red"), dict(event, x=39), dict(event, y=50)):
                with self.assertRaises(HTTPException) as denied:
                    await arena.play(invalid)
                self.assertEqual(denied.exception.status_code, 409)
            self.assertTrue((await arena.play(event))["ok"])
            for scenario in ("stop", "battle"):
                with self.assertRaises(HTTPException) as denied:
                    await arena.simulate(Scenario(scenario=scenario))
                self.assertEqual(denied.exception.status_code, 409)
            self.assertFalse(arena.sim_task.done())
            free = await arena.new(90)
            self.assertIsNone(free["challenge_team"])
            self.assertIsNone(free["scenario"])
            self.assertIsNone(arena.sim_task)

    async def test_latency_waits_for_confirmation(self):
        key = self.match["match_id"]
        board = Board(self.match)
        first = dict(match_id=key, ts=now_ms(), team="blue", player_id="Alice", x=3, y=9, event_id="a")
        await self.store.apply(key, [first])
        board.apply(await self.store.events(key))
        seq = board.seq
        self.assertIsNone((await board.recent_latency(self.store))["resolved_p95"])
        # Une deuxième action écrite après la lecture ne doit pas entrer dans l'échantillon.
        await self.store.apply(key, [dict(first, event_id="b")])
        with patch("storage.now_ms", return_value=first["ts"] + 100):
            await self.store.sent([seq])
        confirmed = await board.recent_latency(self.store)
        self.assertEqual(confirmed["moves"], 1)
        self.assertEqual(confirmed["resolved_p95"], 100)
        with patch("storage.now_ms", return_value=first["ts"] + 500):
            await self.store.sent([seq])
        self.assertEqual((await self.store.latency(key))["resolved_max"], 100)
        self.assertIs(await board.recent_latency(self.store), confirmed)
        board.apply(await self.store.events(key))
        self.assertEqual((await board.recent_latency(self.store))["moves"], 2)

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
        # Quatre fenêtres superposées ne doivent pas multiplier les coups du bilan.
        summary = await self.store.summary(key)
        self.assertEqual((summary["actions"], summary["captures"], summary["occupied"]), (160, 110, 50))
        self.assertEqual(summary["peak_zone"], {"zx": 7, "zy": 2, "reciprocal": 30, "window_end": 5000})
