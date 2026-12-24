"""Contrôle hors ligne des résultats fournis. Python 3.10+, sans dépendance.

Chaque chiffre du dossier est recalculé à partir des fichiers bruts de livrables/ :
journal du duel, fenêtres Spark, évaluation, charge, reprise, audit SQL et banc
d'essai statistique et prévisions fédérées. Les seuils viennent de api/rules.py, la source unique.
"""
import base64
import csv
import json
import statistics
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


def average_precision(rows, key):
    """Aire précision-rappel, scores égaux regroupés. Indépendant de federation/model.py."""
    groups = defaultdict(lambda: [0, 0])
    for r in rows:
        groups[float(r[key])][0] += r["duel_a_venir"] == "1"
        groups[float(r[key])][1] += 1
    positives = sum(tp for tp, _ in groups.values())
    area = tp = seen = 0
    for score in sorted(groups, reverse=True):
        hits, n = groups[score]
        tp, seen = tp + hits, seen + n
        area += hits * tp / seen
    return area / positives


def check_federation():
    lab, rows = read("federation.json"), table("federation.csv")
    cuts = {"federe": lab["seuils"]["federe"], "centralise": lab["seuils"]["centralise"],
            "regle": lab["regle"]["seuil_normalise"]}
    for split in ("test", "stress"):
        part = [r for r in rows if r["split"] == split]
        assert len(part) == lab[split]["exemples"]
        for key, cut in cuts.items():
            got, hits = lab[split][key], [(r["duel_a_venir"] == "1", float(r[key]) >= cut) for r in part]
            counts = sum(y and p for y, p in hits), sum(p and not y for y, p in hits), sum(y and not p for y, p in hits)
            assert (got["vp"], got["fp"], got["fn"]) == counts, (split, key, counts)
            assert abs(got["ap"] - average_precision(part, key)) < 2e-4, (split, key)
        assert lab[split]["federe"]["ap"] > max(r["ap"] for r in lab[split]["isoles"].values())
    # Le modèle livré aux nœuds est bien celui qui a été mesuré.
    shipped = json.loads((ROOT / "federation" / "modele.json").read_text(encoding="utf-8"))
    assert shipped["features"] == lab["variables"] and shipped["threshold"] == lab["seuils"]["federe"]
    assert len(base64.b64decode(shipped["weights"])) == 4 * lab["parametres"]
    runs = read("adaptation.json")
    for row in runs["mediane_min_max"]:
        for method in ("fige", "isoles", "federe", "regle"):
            values = [r["manches"][row["manche"] - 1][method] for r in runs["suites"]]
            for v in values:
                assert abs(v["f1"] - f1(v["vp"], v["fp"], v["fn"])) < 1e-4
            assert abs(row[method]["f1"][0] - statistics.median(v["f1"] for v in values)) < 1e-4
    live = read("federation-direct.json")
    assert sum(n["events"] for n in live["noeuds"]) >= sum(m["coups"] for m in live["manches"])
    for m in live["manches"]:
        assert m["tp"] + m["fp"] + m["fn"] <= m["judged"] and abs(m["f1"] - f1(m["tp"], m["fp"], m["fn"])) < 1e-4
    last = runs["mediane_min_max"][-1]
    print(f"Fédération : {len(rows)} prévisions recalculées ; précision moyenne {lab['test']['federe']['ap']} "
          f"contre {lab['test']['centralise']['ap']} (centralisé) et {lab['test']['regle']['ap']} (règle) ; "
          f"F1 en manche 8 : {last['federe']['f1'][0]} contre {last['fige']['f1'][0]} (modèle figé).")


def check_bigdata():
    """Cohérence du lac, des scores MLlib et des mesures de passage à l'échelle."""
    lake, ml, scale = (read(name) for name in ("lac-jeu.json", "mllib-jeu.json", "passage.json"))
    stages = lake["etages"]
    assert stages["bronze"]["lignes"] == stages["argent"]["lignes"], "Des coups ont disparu entre deux étages"
    assert stages["or"]["lignes"] == lake["or"]["exemples"]
    # Les marges entre lots écartent quelques exemples, jamais l'inverse.
    kept = sum(v["exemples"] for v in ml["lots"].values())
    assert 0.99 * lake["or"]["exemples"] < kept <= lake["or"]["exemples"], kept
    lab = read("federation.json")
    for name, model in ml["modeles"].items():
        assert model["choisi"]["ap"] == max(t["ap"] for t in model["essais"]), name
        for r in (model["test"], ml["federation_test"][name], ml["federation_stress"][name]):
            assert abs(r["f1"] - f1(r["vp"], r["fp"], r["fn"])) < 1e-4 and r["vp"] + r["fn"] == r["positifs"], name
        for lot in ("test", "stress"):  # mêmes fenêtres que l'apprentissage fédéré
            assert ml["federation_" + lot][name]["exemples"] == lab[lot]["exemples"]
            assert ml["federation_" + lot][name]["positifs"] == lab[lot]["positifs"]
    assert ml["servi"] == max(ml["modeles"], key=lambda k: ml["modeles"][k]["choisi"]["ap"])
    shipped = json.loads((ROOT / "bigdata" / "modele" / "seuil.json").read_text())
    assert shipped == {"modele": ml["servi"], "seuil": ml["seuil"]}
    one = scale["coeurs"][0]
    for r in scale["coeurs"]:
        assert r["coups"] == one["coups"] and r["secondes"] == statistics.median(r["essais"])
        assert abs(r["acceleration"] - one["secondes"] / r["secondes"]) < 0.006
    # r/place : vrais joueurs, mêmes calculs, sans la comparaison fédérée.
    real, seen, card = (read(name) for name in ("lac-rplace.json", "mllib-rplace.json", "rplace-carte.json"))
    assert 0 < real["etages"]["argent"]["lignes"] <= real["etages"]["bronze"]["lignes"]
    assert all(len(card[k]) == card["largeur"] * card["hauteur"] for k in ("activite", "duels"))
    for r in [*(m["test"] for m in seen["modeles"].values()), seen["regle"], seen["transfert"]]:
        assert abs(r["f1"] - f1(r["vp"], r["fp"], r["fn"])) < 1e-4 and r["vp"] + r["fn"] == r["positifs"]
    print(f"Big Data : {stages['argent']['lignes']} coups, {stages['or']['lignes']} exemples ; précision moyenne "
          f"{ml['modeles'][ml['servi']]['test']['ap']} ({ml['servi']}) contre {ml['regle']['ap']} (règle) ; "
          f"accélération ×{scale['coeurs'][-1]['acceleration']} avec {scale['coeurs'][-1]['coeurs']} cœurs.")


def main():
    check_bigdata()
    check_federation()
    check_duel()
    check_evaluation()
    check_load()
    check_recovery_and_audit()
    check_benchmark()


if __name__ == "__main__":
    main()
