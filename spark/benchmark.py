"""Banc d'essai statistique des trois détecteurs, avec le code Spark réel.

Chaque zone d'une manche synthétique reçoit un épisode tiré d'une famille
étiquetée AVANT la génération (duel ou non). Les coups sont arbitrés comme par
l'API, puis traités par la fonction metrics() de stream.py en Structured
Streaming. Les seuils sont choisis sur la partie « calibration » et mesurés une
seule fois sur la partie « test », générée avec d'autres graines.

    docker compose run --rm --no-deps -v ./livrables:/out spark /opt/pixelwar/benchmark.py

Seule la bibliothèque standard est utilisée pour les statistiques.
"""
import argparse
import csv
import json
import math
import random
import statistics
import time
from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory

from familles import FAMILIES, NOISE, generate
from stream import FLOWS, TEAMS, metrics, session

PREREGISTERED = {"A": {"min_actions": 40}, "B": {"min_actions": 40, "min_rate": 0.5}}
GRID = {
    "A": [{"min_actions": a} for a in range(5, 155, 5)],
    "B": [{"min_actions": a, "min_rate": r / 10} for a in range(5, 105, 5) for r in range(1, 10)],
    "C": [{"min_reciprocal": c} for c in range(1, 21)],
    "D": [{"min_engagement": d} for d in range(1, 41)],
}


def engagement(flows):
    """Exploratoire : pour chaque équipe, min(reprises faites, reprises subies).
    Détecte aussi les rotations à trois équipes, mais compte l'équipe du milieu d'un relais."""
    out, into = defaultdict(int), defaultdict(int)
    for (team, prev), n in zip(FLOWS, flows):
        out[team] += n
        into[prev] += n
    return sum(min(out[t], into[t]) for t in TEAMS)


# --------------------------------------------------------------------------- Spark
def aggregate(spark, folder, lines):
    """Exécute la requête de production sur les coups générés, en un passage."""
    (folder / "events").mkdir()
    (folder / "events" / "coups.json").write_text("\n".join(lines), encoding="utf8")
    windows = {}

    def save(frame, batch_id):
        for r in frame.collect():
            windows[r.match_id, r.zx, r.zy, r.window_end] = (
                r.actions, r.captures, r.reciprocal, engagement(r.flows))

    query = (metrics(spark.readStream.text((folder / "events").as_uri())).writeStream
             .option("checkpointLocation", (folder / "checkpoint").as_uri())
             .outputMode("update").trigger(availableNow=True).foreachBatch(save).start())
    query.awaitTermination()
    zones = defaultdict(list)
    for (match_id, zx, zy, end), values in windows.items():
        zones[match_id, zx, zy].append((end, *values))
    return zones, len(windows)


# --------------------------------------------------------------------------- règles et statistiques
def fires(method, rule, actions, captures, reciprocal, engaged):
    if method == "A":
        return actions >= rule["min_actions"]
    if method == "B":
        return actions >= rule["min_actions"] and captures >= rule["min_rate"] * actions
    if method == "C":
        return reciprocal >= rule["min_reciprocal"]
    return engaged >= rule["min_engagement"]


def decision(method, rule, rows, start):
    """Alerte si une fenêtre quelconque de l'épisode vérifie la règle ; délai jusqu'à sa fin."""
    ends = [end for end, *values in rows if fires(method, rule, *values)]
    return (True, (min(ends) - start) / 1000) if ends else (False, None)


def confusion(cases, key):
    tp = sum(c["label"] and c[key] for c in cases)
    fp = sum(not c["label"] and c[key] for c in cases)
    fn = sum(c["label"] and not c[key] for c in cases)
    return tp, fp, fn, len(cases) - tp - fp - fn


def f1(tp, fp, fn):
    return 2 * tp / (2 * tp + fp + fn) if tp else 0.0


def wilson(k, n, z=1.96):
    if not n:
        return None
    p = k / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return [round(max(0, centre - half), 4), round(min(1, centre + half), 4)]


def bootstrap_f1(cases, key, rounds, seed):
    rng = random.Random(seed)
    pairs = [(c["label"], c[key]) for c in cases]
    scores = []
    for _ in range(rounds):
        sample = [pairs[rng.randrange(len(pairs))] for _ in pairs]
        tp = sum(y and p for y, p in sample)
        fp = sum(p and not y for y, p in sample)
        fn = sum(y and not p for y, p in sample)
        scores.append(f1(tp, fp, fn))
    scores.sort()
    return [round(scores[int(0.025 * rounds)], 4), round(scores[int(0.975 * rounds) - 1], 4)]


def mcnemar(cases, first, second):
    """Test exact de McNemar : désaccords où une seule méthode a raison."""
    b = sum((c[first] == c["label"]) and (c[second] != c["label"]) for c in cases)
    c_ = sum((c[first] != c["label"]) and (c[second] == c["label"]) for c in cases)
    n = b + c_
    tail = sum(math.comb(n, k) for k in range(0, min(b, c_) + 1)) / 2 ** n if n else 1.0
    return {"seule_" + first: b, "seule_" + second: c_, "p_value": min(1.0, 2 * tail)}


def report(cases, key, rounds, seed):
    tp, fp, fn, tn = confusion(cases, key)
    delays = sorted(c[key + "_delai_s"] for c in cases if c["label"] and c[key])
    return {
        "vp": tp, "fp": fp, "fn": fn, "vn": tn,
        "precision": round(tp / (tp + fp), 4) if tp + fp else None, "precision_ic95": wilson(tp, tp + fp),
        "rappel": round(tp / (tp + fn), 4) if tp + fn else None, "rappel_ic95": wilson(tp, tp + fn),
        "f1": round(f1(tp, fp, fn), 4), "f1_ic95": bootstrap_f1(cases, key, rounds, seed),
        "delai_median_s": round(statistics.median(delays), 1) if delays else None,
        "delai_p90_s": round(delays[int(0.9 * (len(delays) - 1))], 1) if delays else None,
    }


def calibrate(cases, method):
    """Seuil de meilleur F1 sur la calibration ; à égalité, la meilleure précision."""
    best = None
    for rule in GRID[method]:
        tp = fp = fn = 0
        for c in cases:
            hit = any(fires(method, rule, *values) for _, *values in c["rows"])
            tp += c["label"] and hit
            fp += hit and not c["label"]
            fn += c["label"] and not hit
        score = (round(f1(tp, fp, fn), 6), round(tp / (tp + fp), 6) if tp + fp else 0)
        if best is None or score > best[0]:
            best = (score, rule)
    return best[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--parties", type=int, default=12, help="manches de 100 zones par partie")
    parser.add_argument("--graine", type=int, default=2026)
    parser.add_argument("--bootstrap", type=int, default=2000)
    parser.add_argument("--sortie", type=Path, default=Path("/out") if Path("/out").is_dir() else Path("."))
    args = parser.parse_args()
    began = time.monotonic()

    calibration, lines = generate("calibration", args.parties, args.graine)
    test, more = generate("test", args.parties, args.graine)
    stress, extra = generate("stress", args.parties, args.graine)
    spark = session()
    try:
        with TemporaryDirectory() as tmp:
            zones, rows = aggregate(spark, Path(tmp), lines + more + extra)
        version = spark.version
    finally:
        spark.stop()
    for c in calibration + test + stress:
        c["rows"] = sorted(zones.get((c["match_id"], c["zx"], c["zy"]), []))
        # Contrôle : chaque coup appartient à six fenêtres, sans perte ni doublon.
        assert sum(row[1] for row in c["rows"]) == 6 * c["events"], c
        for i, name in enumerate(("max_actions", "max_reprises", "max_reciproques", "max_engagement")):
            c[name] = max(row[i + 1] for row in c["rows"])

    rules = {"A_prereg": ("A", PREREGISTERED["A"]), "B_prereg": ("B", PREREGISTERED["B"])}
    calibrated = {m: calibrate(calibration, m) for m in "ABCD"}
    rules.update({f"{m}_calib": (m, calibrated[m]) for m in "ABCD"})
    for c in calibration + test + stress:
        for key, (method, rule) in rules.items():
            c[key], c[key + "_delai_s"] = decision(method, rule, c["rows"], c["start"])

    summary = {
        "spark": version, "graine": args.graine, "parties_par_split": args.parties,
        "cas": {"calibration": len(calibration), "test": len(test), "stress": len(stress)},
        "bruit_lambda": NOISE,
        "coups": len(lines) + len(more) + len(extra), "lignes_spark": rows,
        "positifs_test": sum(c["label"] for c in test),
        "regles": {k: {"methode": m, **r} for k, (m, r) in rules.items()},
        "calibration": {k: report(calibration, k, args.bootstrap, 1) for k in rules},
        "test": {k: report(test, k, args.bootstrap, 2) for k in rules},
        "stress": {k: report(stress, k, args.bootstrap, 3) for k in rules},
        "bruit_test_f1": {
            label: {k: round(f1(*confusion([c for c in test if low <= c["noise"] <= high], k)[:3]), 4)
                    for k in rules} | {"cas": sum(low <= c["noise"] <= high for c in test)}
            for label, low, high in (("0-1", 0, 1), ("2-3", 2, 3), ("4-5", 4, 5), ("6+", 6, 99))
        },
        "familles_test": {
            name: {"duel": label, "cas": sum(c["family"] == name for c in test),
                   **{k: round(sum(c[k] for c in test if c["family"] == name)
                               / max(1, sum(c["family"] == name for c in test)), 3) for k in rules}}
            for name, (label, _) in FAMILIES.items()
        },
        "mcnemar_test": {"C_vs_B_prereg": mcnemar(test, "C_calib", "B_prereg"),
                         "C_vs_B_calib": mcnemar(test, "C_calib", "B_calib"),
                         "C_vs_A_calib": mcnemar(test, "C_calib", "A_calib"),
                         "C_vs_D_calib": mcnemar(test, "C_calib", "D_calib")},
        "mcnemar_stress": {"C_vs_B_calib": mcnemar(stress, "C_calib", "B_calib"),
                           "C_vs_D_calib": mcnemar(stress, "C_calib", "D_calib")},
        "duree_s": round(time.monotonic() - began, 1),
    }
    args.sortie.mkdir(parents=True, exist_ok=True)
    fields = ["split", "match_id", "zx", "zy", "family", "label", "events", "noise", "duration_s",
              "max_actions", "max_reprises", "max_reciproques", "max_engagement"]
    fields += [k for key in rules for k in (key, key + "_delai_s")]
    with (args.sortie / "benchmark.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for c in calibration + test + stress:
            writer.writerow({**c, "label": int(c["label"]), **{k: int(c[k]) for k in rules}})
    (args.sortie / "benchmark.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False),
                                                 encoding="utf-8")
    for key in rules:
        t, x = summary["test"][key], summary["stress"][key]
        print(f"{key:9} seuil {rules[key][1]} · test P {t['precision']} R {t['rappel']} "
              f"F1 {t['f1']} {t['f1_ic95']} · stress F1 {x['f1']} · délai médian {t['delai_median_s']} s",
              flush=True)
    print("McNemar", summary["mcnemar_test"])
    print(f"OK · {summary['coups']} coups, {rows} lignes Spark, {summary['duree_s']} s")


if __name__ == "__main__":
    main()
