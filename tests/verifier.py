"""Contrôle hors ligne des résultats fournis. Python 3.10+, sans dépendance.

Chaque chiffre du dossier est recalculé à partir des fichiers bruts de livrables/ :
journal du duel, fenêtres Spark, évaluation, charge, reprise, audit SQL et banc
d'essai statistique. Les seuils viennent de api/rules.py, la source unique.
"""
import csv
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "livrables"
sys.path.insert(0, str(ROOT / "api"))
from rules import FLOWS, RULES, decide, reciprocal  # noqa: E402


def table(name):
    with (OUT / name).open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def read(name):
    return json.loads((OUT / name).read_text(encoding="utf-8"))


def check_duel():
    events = read("duel.json")
    assert len(events) == len({e["event_id"] for e in events}) == 160
    board = {}
    windows = defaultdict(lambda: {"actions": 0, "captures": 0, "flows": [0] * 12})
    for e in events:
        xy = e["x"], e["y"]
        prev = board.get(xy)
        assert prev == e["previous_team"]
        outcome = "first_claim" if prev is None else "same_team" if prev == e["team"] else "capture"
        assert e["outcome"] == outcome
        board[xy] = e["team"]
        for i in range(1, 7):
            w = windows[(e["ts"] // 5000 + i) * 5000, xy[0] // 10, xy[1] // 10]
            w["actions"] += 1
            if outcome == "capture":
                w["captures"] += 1
                w["flows"][FLOWS.index((e["team"], prev))] += 1
    assert Counter(board.values()) == {"blue": 80, "red": 10}
    spark = table("fenetres.csv")
    assert len(windows) == len(spark)
    for row in spark:
        key = tuple(int(row[k]) for k in ("window_end", "zx", "zy"))
        values = windows.pop(key)
        assert int(row["actions"]) == values["actions"] and int(row["captures"]) == values["captures"]
        mutual = reciprocal(values["flows"])
        assert int(row["reciprocal"]) == mutual, (key, row["reciprocal"], mutual)
        hit = decide(values["actions"], values["captures"], mutual)
        assert [row[k] == "True" for k in ("volume_alert", "conflict_alert", "duel_alert")] == \
               [hit["A"], hit["B"], hit["C"]]
    assert not windows
    print("Duel : 160 événements, 90 cases, toutes les fenêtres et les trois alertes concordent.")


def check_evaluation():
    cases = table("evaluation.csv")
    assert len(cases) == 10 and sum(int(r["actions"]) for r in cases) == 615
    for r in cases:
        hit = decide(int(r["actions"]), int(r["captures"]), int(r["reciproques"]))
        assert [hit[m] for m in "ABC"] == [bool(int(r["alerte_" + m])) for m in "ABC"], r
    for method, expected in [("A", (4, 4, 1)), ("B", (3, 1, 2)), ("C", (5, 0, 0))]:
        counts = Counter((int(r["duel_attendu"]), int(r["alerte_" + method])) for r in cases)
        assert (counts[1, 1], counts[0, 1], counts[1, 0]) == expected, (method, counts)
    print("Évaluation en direct : décisions A, B, C et matrices de confusion vérifiées.")


def check_load():
    charge = table("charge.csv")
    assert len(charge) >= 3
    for row in charge:
        assert row["coups_emis"] == row["coups_arbitres"] == row["coups_spark"]
        assert int(row["coups_emis"]) == int(row["cible_coups_s"]) * int(row["duree_cible_s"])
        p = [float(row[f"latence_arbitrage_p{q}_ms"]) for q in (50, 95, 99)]
        r = [float(row[f"latence_publication_p{q}_ms"]) for q in (50, 95, 99)]
        assert 0 <= p[0] <= p[1] <= p[2] and 0 <= r[0] <= r[1] <= r[2] and p[0] <= r[0], row
    levels = sorted({int(row["cible_coups_s"]) for row in charge})
    print(f"Charge : {len(charge)} mesures sur {len(levels)} paliers, jusqu'à {levels[-1]} coups/s, "
          "tous les coups retrouvés par Spark, percentiles ordonnés.")


def check_recovery_and_audit():
    r = read("reprise.json")
    assert r["coups_spark_apres_reprise"] == r["coups_pendant_pause"] == 300
    audit = table("audit.csv")
    assert audit and all(row["ecarts"] == "0" and row["coups_journal"] == row["coups_spark"] for row in audit)
    print("Reprise et contrôle SQL indépendant (y compris réciprocité) validés sur", len(audit), "manches.")


def f1(tp, fp, fn):
    return 2 * tp / (2 * tp + fp + fn) if tp else 0.0


def check_benchmark():
    summary, rows = read("benchmark.json"), table("benchmark.csv")
    splits = defaultdict(list)
    for row in rows:
        splits[row["split"]].append(row)
    assert {k: len(v) for k, v in splits.items()} == summary["cas"]
    for split, cases in splits.items():
        for key in summary["regles"]:
            tp = sum(r["label"] == "1" and r[key] == "1" for r in cases)
            fp = sum(r["label"] == "0" and r[key] == "1" for r in cases)
            fn = sum(r["label"] == "1" and r[key] == "0" for r in cases)
            got = summary[split][key]
            assert (got["vp"], got["fp"], got["fn"]) == (tp, fp, fn), (split, key)
            assert abs(got["f1"] - f1(tp, fp, fn)) < 1e-4
    # Le seuil C de l'application est celui qui maximise F1 sur la seule calibration.
    calibration = splits["calibration"]
    scores = {}
    for theta in range(1, 21):
        hits = [(r["label"] == "1", int(r["max_reciproques"]) >= theta) for r in calibration]
        tp = sum(y and p for y, p in hits)
        fp = sum(p and not y for y, p in hits)
        fn = sum(y and not p for y, p in hits)
        scores[theta] = (round(f1(tp, fp, fn), 6), round(tp / (tp + fp), 6) if tp + fp else 0)
    best = max(scores, key=lambda t: (scores[t], -t))
    assert summary["regles"]["C_calib"]["min_reciprocal"] == best == RULES["C"]["min_reciprocal"], best
    test = summary["test"]
    assert test["C_calib"]["f1"] > max(test[k]["f1"] for k in test if k != "C_calib")
    print(f"Banc d'essai : {summary['coups']} coups, {sum(summary['cas'].values())} épisodes, "
          f"seuil C = {best} recalculé ; F1 test C {test['C_calib']['f1']} "
          f"contre B {test['B_prereg']['f1']} (cahier) et {test['B_calib']['f1']} (calibré).")


def main():
    check_duel()
    check_evaluation()
    check_load()
    check_recovery_and_audit()
    check_benchmark()


if __name__ == "__main__":
    main()
