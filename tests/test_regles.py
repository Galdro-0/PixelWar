"""Tests hors ligne de la réciprocité, sans Docker ni dépendance externe."""
import csv
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "api"))
from rules import FLOWS, decide, reciprocal, rivals  # noqa: E402


def flux(*reprises):
    """Chaque triplet indique qui reprend, à qui et combien de fois."""
    compteurs = {(equipe, ancienne): n for equipe, ancienne, n in reprises}
    return [compteurs.get(paire, 0) for paire in FLOWS]


class TestRegleC(unittest.TestCase):
    def test_ordre_des_douze_flux_et_six_paires(self):
        # Les quatre groupes de trois valeurs suivent l'ordre de spark/stream.py.
        valeurs = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12]
        self.assertEqual(reciprocal(valeurs), 1 + 2 + 3 + 5 + 6 + 9)
        self.assertEqual(rivals(valeurs), {
            "teams": ["green", "yellow"], "a_from_b": 9, "b_from_a": 12, "reciprocal": 9,
        })

    def test_deux_paires_franchissent_ensemble_le_seuil(self):
        valeurs = flux(("blue", "red", 1), ("red", "blue", 1),
                       ("green", "yellow", 1), ("yellow", "green", 1))
        total = reciprocal(valeurs)
        self.assertEqual(total, 2)
        self.assertEqual(decide(8, 4, total), {"A": False, "B": False, "C": True})
        # À égalité, l'API et l'interface affichent la première paire.
        self.assertEqual(rivals(valeurs), {
            "teams": ["blue", "red"], "a_from_b": 1, "b_from_a": 1, "reciprocal": 1,
        })

    def test_une_seule_reciproque_reste_sous_le_seuil(self):
        valeurs = flux(("blue", "red", 40), ("red", "blue", 1))
        self.assertEqual(reciprocal(valeurs), 1)
        self.assertFalse(decide(80, 41, reciprocal(valeurs))["C"])

    def test_les_minima_sont_calcules_paire_par_paire(self):
        valeurs = flux(("blue", "red", 7), ("red", "blue", 1),
                       ("red", "green", 3), ("green", "red", 5),
                       ("yellow", "blue", 20))
        self.assertEqual(reciprocal(valeurs), 1 + 3 + 0)
        self.assertEqual(rivals(valeurs), {
            "teams": ["red", "green"], "a_from_b": 3, "b_from_a": 5, "reciprocal": 3,
        })

    def test_un_cycle_sans_retour_direct_ne_compte_pas(self):
        valeurs = flux(("blue", "red", 20), ("red", "green", 20), ("green", "blue", 20))
        self.assertEqual(reciprocal(valeurs), 0)
        self.assertIsNone(rivals(valeurs))
        self.assertEqual(decide(80, 60, reciprocal(valeurs)), {"A": True, "B": True, "C": False})

    def test_decision_sur_les_episodes_spark(self):
        # C dépend uniquement des réciproques. Une alerte sur l'épisode équivaut
        # à atteindre le seuil au moins une fois, donc sur le maximum des fenêtres.
        with (ROOT / "livrables" / "benchmark.csv").open(encoding="utf-8-sig", newline="") as fichier:
            episodes = csv.DictReader(fichier)
            lots = set()
            for ligne in episodes:
                lots.add(ligne["split"])
                alerte = decide(0, 0, int(ligne["max_reciproques"]))["C"]
                self.assertEqual(alerte, bool(int(ligne["C_calib"])), f"Ligne {episodes.line_num}")
        self.assertEqual(lots, {"calibration", "test", "stress"})


if __name__ == "__main__":
    unittest.main()
