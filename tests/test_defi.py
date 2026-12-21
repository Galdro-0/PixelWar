"""Invariants reproductibles du défi sans conteneur."""
import sys
import unittest
from collections import Counter
from itertools import islice
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "api"))
from game import TEAMS, simulation


class Defi(unittest.TestCase):
    def test_opponents(self):
        positions = None
        for i, human in enumerate(TEAMS):
            with self.subTest(human=human):
                actions = list(islice(simulation("challenge", i), 180))
                self.assertEqual(Counter(a["team"] for a in actions),
                                 {t: 60 for t in TEAMS if t != human})
                self.assertEqual(len({a["player_id"] for a in actions}), 3)
                xy = [(a["x"], a["y"]) for a in actions]
                self.assertTrue(all(x // 10 == y // 10 == 4 for x, y in xy))
                self.assertGreater(len(set(xy)), 70)
                if positions is not None:
                    self.assertEqual(xy, positions)
                positions = xy

    def test_invalid_team(self):
        for i in (-1, 4):
            with self.assertRaises(ValueError):
                next(simulation("challenge", i))


if __name__ == "__main__":
    unittest.main()
