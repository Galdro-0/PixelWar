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
            recovered = json.loads(await other.recv())
            self.assertEqual(recovered["board"], state["board"])
        replay = await asyncio.to_thread(call, "replay?match_id=" + key)
        self.assertEqual([e["outcome"] for e in replay], ["first_claim", "same_team", "capture"])
        with self.assertRaises(urllib.error.HTTPError) as invalid:
            await asyncio.to_thread(call, "play", dict(event, x=-1))
        self.assertEqual(invalid.exception.code, 422)

        new = await asyncio.to_thread(call, "new", {"duration": 1})
        self.assertEqual(new["board"], "0" * 10000)
        with self.assertRaises(urllib.error.HTTPError) as stale:
            await asyncio.to_thread(call, "play", event)
        self.assertEqual(stale.exception.code, 409)
        await asyncio.sleep(1.1)
        with self.assertRaises(urllib.error.HTTPError) as expired:
            await asyncio.to_thread(call, "play", dict(event, match_id=new["match_id"]))
        self.assertEqual(expired.exception.code, 409)
        self.assertEqual((await asyncio.to_thread(call, "state"))["actions"], 0)
