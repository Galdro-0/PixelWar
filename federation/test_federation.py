"""Tests sans Kafka ni PostgreSQL : python test_federation.py (dans l'image agregateur)."""
import json
import tempfile
import unittest
from pathlib import Path

import numpy as np

import model as M
from bus import region_of
from familles import START, generate
from features import HORIZON, STEP, THRESHOLD, WINDOW, compact, mutual, samples, vector, window
from game import resolve, simulation
from node import Node, Region
from server import STRIKES, Federation

SHIPPED = json.loads(Path(__file__).with_name("modele.json").read_text(encoding="utf8"))


def play(scenario, start, count, rate, match="m1", seed=42):
    """Coups arbitrés d'un scénario du jeu, sans Kafka."""
    owners, events = {}, []
    for i, action in zip(range(count), simulation(scenario, seed)):
        cell = action["x"], action["y"]
        event = resolve({**action, "match_id": match, "event_id": f"{match}-{i}",
                         "ts": start + i * 1000 // rate}, owners.get(cell), 0)
        owners[cell] = action["team"]
        events.append(event)
    return events


def feed(region, events, seconds):
    """Livre les coups et fait avancer l'horloge comme en direct, un pas à la fois."""
    first, shots = events[0]["ts"] // STEP * STEP, []
    for k in range(1, seconds * 1000 // STEP + 1):
        end = first + k * STEP
        batch = [e for e in events if end - STEP <= e["ts"] < end]
        region.ingest(batch, region.offset + len(batch))
        shots.append(region.advance(end))
    return shots


class Features(unittest.TestCase):
    def test_no_look_ahead(self):
        """Un coup futur ne doit rien changer aux variables."""
        events = [compact(e) for e in play("duel", START, 160, 10) if e["x"] >= 70]
        end = START + 5_000
        self.assertEqual(vector(window(events, end), end),
                         vector([e for e in events if e[0] < end], end))

    def test_duel_reciprocal(self):
        events = [compact(e) for e in play("duel", START, 160, 10)]
        duel = [e for e in events if e[1] // 10 == 4]
        self.assertGreaterEqual(mutual(duel)[0], 30)

    def test_labels_look_fifteen_seconds_ahead(self):
        for events in ([compact(e) for e in play("duel", START, 160, 8) if e["x"] >= 70],):
            for end, _, y in samples(events):
                future = max(mutual(window(events, end + d))[0] for d in (5_000, 10_000, 15_000))
                self.assertEqual(y, future >= THRESHOLD)
                self.assertLess(mutual(window(events, end))[0], THRESHOLD)


class Model(unittest.TestCase):
    def setUp(self):
        rng = np.random.default_rng(0)
        self.x = rng.random((200, M.INPUTS))
        self.y = (self.x[:, 0] > self.x[:, 1]).astype(float)

    def test_gradient(self):
        """Gradient analytique contre différences finies."""
        w = M.init(3)
        g, step = M.gradient(w, self.x, self.y, 0), 1e-5
        for i in (0, 50, 191, 200, 210, M.SIZE - 1):
            d = np.zeros(M.SIZE)
            d[i] = step
            numeric = (M.loss(w + d, self.x, self.y) - M.loss(w - d, self.x, self.y)) / (2 * step)
            self.assertAlmostEqual(g[i], numeric, places=6)

    def test_training_and_packing(self):
        w = M.train(M.init(1), self.x, self.y, epochs=60)
        self.assertLess(M.loss(w, self.x, self.y), 0.6 * M.loss(M.init(1), self.x, self.y))
        np.testing.assert_allclose(M.unpack(M.pack(w)), w, atol=1e-6)
        with self.assertRaises(ValueError):
            M.unpack(M.pack(w[:-1]))
        with self.assertRaises(ValueError):
            M.unpack(M.pack(w * np.nan))

    def test_fedavg(self):
        a, b = np.zeros(M.SIZE), np.ones(M.SIZE)
        np.testing.assert_allclose(M.fedavg([(a, 100), (b, 300)]), 0.75)

    def test_average_precision(self):
        self.assertAlmostEqual(M.average_precision(np.array([.9, .8, .7, .6]), np.array([1, 0, 1, 0])), 5 / 6)
        self.assertAlmostEqual(M.average_precision(np.full(4, .5), np.array([1, 0, 0, 0])), 0.25)


class LocalNode(unittest.TestCase):
    def test_stream_matches_offline_samples(self):
        """Le nœud, coup par coup, fabrique les mêmes exemples que l'expérience hors ligne."""
        _, lines = generate("test", 1, 5)
        events = sorted((json.loads(line) for line in lines), key=lambda e: e["ts"])
        for e in events:
            e["event_id"] = f'{e["x"] // 10}{e["y"] // 10}-{e["event_id"]}'
        region = Region()
        feed(region, events, 260)
        got = {(z, t): (json.loads(x), y) for z, t, x, y in
               region.db.execute("SELECT zone, t, x, y FROM samples")}
        expected = {}
        for zone in range(100):
            rows = [compact(e) for e in events if e["y"] // 10 * 10 + e["x"] // 10 == zone]
            expected.update({(zone, t): (x, int(y)) for t, x, y in samples(rows)})
        self.assertGreater(len(expected), 500)
        self.assertEqual(got, expected)

    def test_duplicates_and_restart(self):
        events = play("duel", START, 160, 10)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "n.db"
            region = Region(path)
            region.ingest(events[:80], 80)
            region.advance(START + 8_000)
            region.db.close()
            region = Region(path)                      # reprise : offset, horloge et coups récents
            self.assertEqual((region.offset, region.clock), (80, START + 5_000))
            region.ingest(events[60:], 160)            # vingt coups livrés deux fois
            self.assertEqual(region.total, 160)
            region.advance(START + 80_000)
            direct = Region()
            direct.ingest(events, 160)
            direct.advance(START + 80_000)
            query = "SELECT zone, t, x, y FROM samples ORDER BY 1, 2"
            self.assertEqual(region.db.execute(query).fetchall(), direct.db.execute(query).fetchall())
            region.db.close()

    def test_replaced_match_is_censored(self):
        region = Region()
        first = play("duel", START, 60, 10)
        second = play("duel", START + 8_000, 160, 10, match="m2")
        region.ingest(first + second, 220)
        region.advance(START + 90_000)
        kept = [t for (t,) in region.db.execute("SELECT t FROM samples WHERE match_id = 'm1'")]
        self.assertFalse(kept)
        self.assertTrue(region.db.execute("SELECT count(*) FROM samples WHERE match_id = 'm2'").fetchone()[0])

    def test_long_pause_is_skipped(self):
        region = Region()
        region.ingest(play("duel", START, 160, 10), 160)
        week = 7 * 86_400_000
        region.ingest(play("duel", START + week, 160, 10, match="m2"), 320)
        region.advance(START + week + 60_000)          # immédiat : les heures vides sont sautées
        self.assertEqual(region.db.execute("SELECT count(DISTINCT match_id) FROM samples").fetchone()[0], 2)

    def test_reply_never_contains_moves(self):
        """Seuls des poids et des comptes quittent le nœud."""
        region = Region()
        feed(region, play("battle", START, 8_000, 200), 60)
        node, fed = Node(0, region), Federation(SHIPPED)
        reply = json.loads(json.dumps(node.learn(fed.announce())))
        self.assertLessEqual(set(reply), {"round", "node", "events", "late", "samples", "positives",
                                          "holdout", "check", "weights"})
        text = json.dumps(reply)
        self.assertNotIn("Bot-", text)
        self.assertNotIn("m1", text)
        self.assertLess(len(text), 6_000)
        self.assertIn("weights", reply)
        self.assertNotIn("weights", node.learn(fed.announce()))   # rien de neuf, rien à renvoyer


class Server(unittest.TestCase):
    def reply(self, node, weights=None, loss=(1.0, 1.0), held=100):
        counts = [[10, 5, 5]] * len(M.THRESHOLDS)
        r = {"round": 1, "node": node, "samples": 100, "holdout": held, "check": {
            "served": {"loss": loss[0], "counts": counts}, "candidate": {"loss": loss[1], "counts": counts}}}
        return r | ({"weights": M.pack(weights)} if weights is not None else {})

    def test_quorum_then_promotion(self):
        fed = Federation(SHIPPED)
        better = fed.served + 0.1
        fed.announce()
        self.assertEqual(fed.close([self.reply(0, better)])["participants"], 0)   # un seul nœud : refusé
        self.assertEqual(fed.close([self.reply(0, better), self.reply(1, better)])["participants"], 2)
        np.testing.assert_allclose(fed.candidate, better, atol=1e-5)
        np.testing.assert_allclose(fed.served, M.unpack(SHIPPED["weights"]))       # pas encore servi
        self.assertTrue(fed.close([self.reply(0, loss=(1.0, 0.8))])["promoted"])
        np.testing.assert_allclose(fed.served, better, atol=1e-5)
        self.assertEqual(fed.version, 1)

    def test_bad_candidate_is_dropped(self):
        fed = Federation(SHIPPED)
        good = fed.served.copy()
        fed.close([self.reply(0, good + 1), self.reply(1, good + 1)])
        for _ in range(STRIKES):
            self.assertFalse(fed.close([self.reply(0, loss=(1.0, 2.0))])["promoted"])
        np.testing.assert_allclose(fed.candidate, good)
        np.testing.assert_allclose(fed.served, good)

    def test_corrupt_weights_are_ignored(self):
        fed = Federation(SHIPPED)
        replies = [self.reply(0, fed.served), self.reply(1, fed.served), {**self.reply(2), "weights": "AAAA"}]
        self.assertEqual(fed.close(replies)["participants"], 2)

    def test_regions(self):
        self.assertEqual([region_of(*c) for c in ((0, 0), (50, 49), (49, 50), (99, 99))], [0, 1, 2, 3])


if __name__ == "__main__":
    unittest.main()
