"""Apprentissage fédéré contre nœuds isolés, modèle centralisé et règle calibrée.

Quatre nœuds reçoivent des épisodes de profils volontairement différents (données
non IID) et de tailles inégales. Le protocole est figé avant la mesure : seuils
de décision choisis sur la validation, puis une seule mesure sur le test et sur
le stress, générés avec d'autres graines. Le stress a un bruit jamais vu.

    docker compose run --rm --no-deps -v ./livrables:/out agregateur experience.py

Écrit federation.json, federation.csv (une ligne par exemple de test) et
modele.json, le modèle de départ des nœuds en direct.
"""
import argparse
import csv
import json
import random
import statistics
import time
from pathlib import Path

import numpy as np

import model as M
from familles import FAMILIES, NOISE, START, episode
from features import FEATURES, HORIZON, STEP, samples, window, alert

# Poids des onze familles pour chaque nœud, et nombre d'épisodes d'entraînement.
PROFILES = {
    "Atelier": (600, {"dessin": 5, "retouche": 4, "voisins": 4, "duel_lent": 1, "duel_dessin": 1}),
    "Front": (300, {"duel": 5, "duel_dessin": 4, "melee": 2, "voisins": 1, "conquete": 1}),
    "Expansion": (450, {"conquete": 5, "relais": 4, "dessin": 2, "duel": 1, "duel_etale": 1}),
    "Foule": (150, {"disperse": 5, "melee": 3, "duel_etale": 3, "duel_lent": 2, "retouche": 1}),
}
UNIFORM = {name: 1 for name in FAMILIES}
# Réglages choisis sur la validation seule. Voir federation/README.md.
ROUNDS, EPOCHS, RATE, MOMENTUM = 80, 2, 0.3, 0.9
ADAM = {"epochs": ROUNDS * EPOCHS, "rate": 0.01, "adam": True}  # centralisé et isolés


def episodes(name, count, profile, noise, seed):
    """Épisodes de la même fabrique que le banc Spark, réduits à leurs exemples."""
    rng = random.Random(f"{seed}-federation-{name}")
    kinds, weights = zip(*profile.items())
    cases = []
    for i in range(count):
        case = episode(rng, rng.choices(kinds, weights)[0], NOISE[noise])
        start = START + rng.randrange(30_000)
        events = [(start + t, cell, team, prev) for t, cell, team, prev, _ in case.pop("moves")]
        events.sort(key=lambda e: e[0])
        rows = list(samples(events))
        first = next((end for end in range((events[0][0] // STEP + 1) * STEP, events[-1][0] + 30_001, STEP)
                      if alert(events, end)), None)
        cases.append({"id": f"{name}-{i}", "family": case["family"], "rows": rows, "onset": first,
                      "raw_bytes": sum(len(json.dumps({
                          "ts": t, "x": c % 10, "y": c // 10, "team": team, "previous_team": prev,
                          "event_id": "0" * 32, "match_id": "0" * 12, "player_id": "Bot-b01",
                          "outcome": "first_claim", "pixel_version": 1, "seq": 1}, separators=(",", ":")))
                          for t, c, team, prev in events)})
    return cases


def matrix(cases):
    rows = [row for c in cases for row in c["rows"]]
    return np.array([x for _, x, _ in rows]), np.array([y for *_, y in rows], float)


def federate(nodes, seed, watch=None):
    """FedAvg : à chaque tour, chaque nœud part du modèle global et renvoie ses poids."""
    w, velocity, curve = M.init(seed), np.zeros(M.SIZE), []
    for r in range(ROUNDS):
        updates = [(M.train(w, x, y, EPOCHS, RATE, seed=1000 * seed + 10 * r + k), len(y))
                   for k, (x, y) in enumerate(nodes)]
        # Mêmes 32 bits par poids que dans Kafka, pour mesurer le modèle réellement échangé.
        w, velocity = M.server_step(w, velocity, [(np.float32(u), n) for u, n in updates], MOMENTUM)
        if watch:
            curve.append(round(M.average_precision(M.predict(w, watch[0]), watch[1]), 4))
    return w, curve


def score(p, y, threshold):
    tp, fp, fn = (int(v) for v in ((p >= threshold) & (y > 0), (p >= threshold) & (y == 0),
                                   (p < threshold) & (y > 0)) for v in [v.sum()])
    return {"vp": tp, "fp": fp, "fn": fn, "f1": round(M.f1(tp, fp, fn), 4),
            "precision": round(tp / (tp + fp), 4) if tp + fp else None,
            "rappel": round(tp / (tp + fn), 4) if tp + fn else None}


def lead(cases, p, threshold):
    """Avance entre la première prévision et la première alerte C, en pas de 5 s."""
    i, gains, onsets = 0, [], 0
    for c in cases:
        hits = [end for (end, *_), q in zip(c["rows"], p[i:i + len(c["rows"])]) if q >= threshold]
        i += len(c["rows"])
        # Une alerte dès la première fenêtre ne laisse aucun instant pour anticiper.
        if c["onset"] is None or not any(end < c["onset"] for end, *_ in c["rows"]):
            continue
        onsets += 1
        early = [end for end in hits if c["onset"] - HORIZON <= end < c["onset"]]
        if early:
            gains.append((c["onset"] - min(early)) / 1000)
    return {"duels_anticipables": onsets, "anticipes": len(gains),
            "avance_mediane_s": statistics.median(gains) if gains else None}


def bootstrap(cases, y, columns, rounds, seed):
    """IC 95 % de l'AP par tirage d'épisodes entiers : leurs exemples sont corrélés."""
    rng = np.random.default_rng(seed)
    stops = np.cumsum([len(c["rows"]) for c in cases])
    blocks = [np.arange(b - len(c["rows"]), b) for c, b in zip(cases, stops)]
    draws = {k: [] for k in columns}
    for _ in range(rounds):
        rows = np.concatenate([blocks[i] for i in rng.integers(0, len(blocks), len(blocks))])
        for k, p in columns.items():
            draws[k].append(M.average_precision(p[rows], y[rows]))
    ci = lambda v: [round(float(q), 4) for q in np.percentile(v, (2.5, 97.5))]
    gap = np.subtract(draws["federe"], draws["centralise"])
    return {k: ci(v) for k, v in draws.items()}, ci(gap)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("--graine", type=int, default=2026)
    parser.add_argument("--repetitions", type=int, default=5, help="initialisations différentes")
    parser.add_argument("--bootstrap", type=int, default=500)
    parser.add_argument("--echelle", type=float, default=1, help="fraction des épisodes, pour un essai court")
    parser.add_argument("--sortie", type=Path, default=Path("/out") if Path("/out").is_dir() else Path("."))
    args = parser.parse_args()
    began, size = time.monotonic(), lambda n: max(20, int(n * args.echelle))

    train_cases = [episodes(f"train-{k}", size(n), mix, "calibration", args.graine)
                   for k, (n, mix) in PROFILES.items()]
    # Chaque nœud garde aussi sa validation. Seuls des comptes par seuil en sortent.
    valid_cases = [episodes(f"valid-{k}", size(n // 3), mix, "calibration", args.graine)
                   for k, (n, mix) in PROFILES.items()]
    tests = {"test": episodes("test", size(1200), UNIFORM, "test", args.graine),
             "stress": episodes("stress", size(1200), UNIFORM, "stress", args.graine)}
    nodes, valid = [matrix(c) for c in train_cases], [matrix(c) for c in valid_cases]
    pooled = tuple(np.concatenate(part) for part in zip(*nodes))
    held = tuple(np.concatenate(part) for part in zip(*valid))
    data = {name: matrix(cases) for name, cases in tests.items()}

    # Meilleure règle à une variable, avec toute la validation réunie : référence
    # favorisée, puisqu'elle voit les données de tous les nœuds.
    best = max(((M.f1(*[int(v) for v in (((held[0][:, j] >= t) & (held[1] > 0)).sum(),
                                         ((held[0][:, j] >= t) & (held[1] == 0)).sum(),
                                         ((held[0][:, j] < t) & (held[1] > 0)).sum())]), j, float(t))
                for j in range(M.INPUTS) for t in np.unique(held[0][:, j])))
    _, column, cut = best

    runs, curves = [], []
    for seed in range(1, args.repetitions + 1):
        w, curve = federate(nodes, seed, held)
        central = M.train(M.init(seed), *pooled, seed=seed, **ADAM)
        alone = [M.train(M.init(seed), x, y, seed=seed, **ADAM) for x, y in nodes]
        curves.append(curve)
        runs.append((w, central, alone))
    ap = lambda w, name: M.average_precision(M.predict(w, data[name][0]), data[name][1])
    spread = {name: {
        "federe": [round(ap(w, name), 4) for w, *_ in runs],
        "centralise": [round(ap(c, name), 4) for _, c, _ in runs],
        "isoles": {k: [round(ap(a[i], name), 4) for *_, a in runs] for i, k in enumerate(PROFILES)},
    } for name in tests}

    # Le modèle livré est celui de la première graine, jamais le meilleur sur le test.
    federated, central, alone = runs[0]
    thresholds = {
        "federe": M.best_threshold(sum(M.counts(M.predict(federated, x), y) for x, y in valid)),
        "centralise": M.best_threshold(M.counts(M.predict(central, held[0]), held[1])),
        "isoles": [M.best_threshold(M.counts(M.predict(a, x), y)) for a, (x, y) in zip(alone, valid)],
    }
    results = {}
    for name, cases in tests.items():
        x, y = data[name]
        p = {"federe": M.predict(federated, x), "centralise": M.predict(central, x), "regle": x[:, column]}
        ci, gap = bootstrap(cases, y, p, args.bootstrap, 1)
        cuts = {"federe": thresholds["federe"], "centralise": thresholds["centralise"], "regle": cut}
        results[name] = {
            "exemples": len(y), "positifs": int(y.sum()), "ecart_federe_centralise_ic95": gap,
            **{k: {"ap": round(M.average_precision(q, y), 4), "ap_ic95": ci[k], **score(q, y, cuts[k]),
                   **lead(cases, q, cuts[k])} for k, q in p.items()},
            "isoles": {k: {"ap": round(M.average_precision(M.predict(a, x), y), 4),
                           **score(M.predict(a, x), y, t)}
                       for k, a, t in zip(PROFILES, alone, thresholds["isoles"])},
        }
    exchange = 2 * ROUNDS * M.SIZE * 4
    summary = {
        "graine": args.graine, "repetitions": args.repetitions, "horizon_s": HORIZON // 1000,
        "parametres": M.SIZE, "variables": list(FEATURES), "tours": ROUNDS, "epoques_locales": EPOCHS,
        "pas_local": RATE, "elan_serveur": MOMENTUM,
        "noeuds": {k: {"episodes": len(c), "exemples": len(y), "part_positifs": round(float(y.mean()), 4),
                       "octets_bruts_gardes": sum(e["raw_bytes"] for e in c), "octets_echanges": exchange}
                   for k, c, (_, y) in zip(PROFILES, train_cases, nodes)},
        "regle": {"variable": FEATURES[column], "seuil_normalise": round(cut, 6)}, "seuils": thresholds,
        "validation_par_tour": curves, "ap_par_graine": spread, **results,
        "duree_s": round(time.monotonic() - began, 1),
    }
    args.sortie.mkdir(parents=True, exist_ok=True)
    (args.sortie / "federation.json").write_text(json.dumps(summary, indent=1, ensure_ascii=False), encoding="utf-8")
    (args.sortie / "modele.json").write_text(json.dumps({
        "version": 0, "threshold": thresholds["federe"], "features": list(FEATURES),
        "weights": M.pack(federated)}, indent=1), encoding="utf-8")
    with (args.sortie / "federation.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["split", "episode", "famille", "fin_fenetre", "duel_a_venir", "federe", "centralise", "regle"])
        for name, cases in tests.items():
            x = data[name][0]
            columns = zip(M.predict(federated, x), M.predict(central, x), x[:, column])
            for c in cases:
                for end, _, y in c["rows"]:
                    a, b, r = next(columns)
                    writer.writerow([name, c["id"], c["family"], end - START, int(y),
                                     f"{a:.6f}", f"{b:.6f}", f"{r:.6f}"])
    for name in tests:
        r = results[name]
        print(f"{name:6} AP fédéré {r['federe']['ap']} {r['federe']['ap_ic95']} · centralisé {r['centralise']['ap']}"
              f" · règle {r['regle']['ap']} · isolés", {k: v["ap"] for k, v in r["isoles"].items()})
        print("       F1", {k: r[k]["f1"] for k in ("federe", "centralise", "regle")},
              "avance", {k: (r[k]["anticipes"], r[k]["duels_anticipables"], r[k]["avance_mediane_s"])
                         for k in ("federe", "regle")})
    print("par graine", spread)
    print("OK ·", summary["noeuds"], summary["duree_s"], "s")


if __name__ == "__main__":
    main()
