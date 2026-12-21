"""Contrôle de l'API déployée, deux spectateurs et le cycle d'une manche.

Ce test crée des manches dans la base de démonstration. Exécuter sans joueurs :
docker compose exec -e RUN_LIVE=1 api python -m unittest -v test_live
"""
import asyncio
import json
import os
import unittest
import urllib.error
import urllib.request

from websockets.asyncio.client import connect


def call(path, data=None):
    payload = None if data is None else json.dumps(data).encode("utf-8")
    request = urllib.request.Request("http://127.0.0.1:8000/api/" + path, data=payload,
                                     headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=10) as response:
        return json.load(response)


async def wait_for_actions(socket, count):
    async with asyncio.timeout(20):
        while True:
            state = json.loads(await socket.recv())
            if state["actions"] >= count:
                return state


@unittest.skipUnless(os.getenv("RUN_LIVE") == "1", "Test sur une nouvelle manche de démonstration")
class Live(unittest.IsolatedAsyncioTestCase):
    async def test_challenge(self):
        state = await asyncio.to_thread(call, "new", {"duration": 60, "challenge_team": 0})
        self.assertEqual((state["scenario"], state["challenge_team"]), ("challenge", 0))
        self.assertFalse(state["challenge_interrupted"])
        move = {"match_id": state["match_id"], "event_id": "a", "x": 44, "y": 46,
                "team": "blue", "player_id": "Alice"}
        for path, data in (("play", dict(move, x=50)), ("play", dict(move, team="red")),
                           ("sim", {"scenario": "stop"}), ("sim", {"scenario": "load"})):
            with self.assertRaises(urllib.error.HTTPError) as invalid:
                await asyncio.to_thread(call, path, data)
            self.assertEqual(invalid.exception.code, 409)
        self.assertTrue((await asyncio.to_thread(call, "play", move))["ok"])
        async with connect("ws://127.0.0.1:8000/ws") as socket:
            live = await wait_for_actions(socket, 5)
            self.assertEqual(live["challenge_team"], 0)
            self.assertTrue(all(40 <= e["x"] < 50 and 40 <= e["y"] < 50 for e in live["recent"]))
            self.assertTrue(any(e["team"] != "blue" for e in live["recent"]))
        free = await asyncio.to_thread(call, "new", {"duration": 90})
        self.assertIsNone(free["challenge_team"])
        self.assertIsNone(free["scenario"])

    async def test_match(self):
        state = await asyncio.to_thread(call, "new", {"duration": 90})
        key = state["match_id"]
        event = {"match_id": key, "event_id": "a", "x": 24, "y": 6, "team": "blue", "player_id": "Alice"}
        url = "ws://127.0.0.1:8000/ws"
        async with connect(url) as one, connect(url) as two:
            for item in [event, event, dict(event, event_id="b"),
                         dict(event, event_id="c", team="red", player_id="Bob")]:
                await asyncio.to_thread(call, "play", item)
            for socket in [one, two]:
                state = await wait_for_actions(socket, 3)
                self.assertEqual(state["board"][624], "2")
                self.assertEqual(state["captures"], 1)
                self.assertEqual(state["actions"], 3)
                self.assertEqual(state["players"], 2)
                self.assertEqual(state["recent"][0]["pixel_version"], 3)

        async with connect(url) as other:
            async with asyncio.timeout(15):
                recovered = json.loads(await other.recv())
                while recovered["pending_moves"]:
                    recovered = json.loads(await other.recv())
            self.assertEqual(recovered["board"], state["board"])
        replay = await asyncio.to_thread(call, "replay?match_id=" + key)
        self.assertEqual([e["outcome"] for e in replay], ["first_claim", "same_team", "capture"])
        summary = await asyncio.to_thread(call, "summary?match_id=" + key)
        self.assertEqual((summary["actions"], summary["captures"], summary["players"], summary["occupied"]),
                         (3, 1, 2, 1))
        self.assertEqual(summary["top_player"], {"player_id": "Alice", "actions": 2, "captures": 0})
        self.assertEqual(summary["most_contested"], {"x": 24, "y": 6, "captures": 1})
        self.assertIsNone(summary["peak_zone"])
        with self.assertRaises(urllib.error.HTTPError) as missing:
            await asyncio.to_thread(call, "summary?match_id=inconnue")
        self.assertEqual(missing.exception.code, 404)
        with self.assertRaises(urllib.error.HTTPError) as invalid:
            await asyncio.to_thread(call, "play", dict(event, x=-1))
        self.assertEqual(invalid.exception.code, 422)

        new = await asyncio.to_thread(call, "new", {"duration": 1})
        self.assertEqual(new["board"], "0" * 10000)
        for scenario in ("load", "stop"):
            with self.assertRaises(urllib.error.HTTPError) as stale:
                await asyncio.to_thread(call, "sim", {"scenario": scenario, "match_id": key})
            self.assertEqual(stale.exception.code, 409)
        with self.assertRaises(urllib.error.HTTPError) as stale:
            await asyncio.to_thread(call, "play", event)
        self.assertEqual(stale.exception.code, 409)
        await asyncio.sleep(1.1)
        with self.assertRaises(urllib.error.HTTPError) as expired:
            await asyncio.to_thread(call, "play", dict(event, match_id=new["match_id"]))
        self.assertEqual(expired.exception.code, 409)
        self.assertEqual((await asyncio.to_thread(call, "state"))["actions"], 0)
