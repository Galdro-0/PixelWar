"""Le modèle de laboratoire s'adapte-t-il à de vraies manches ? Mesure prédictive.

Quatre nœuds et l'agrégateur de production enchaînent des manches « Conquête »,
un scénario absent de l'entraînement initial. Chaque prévision est émise AVANT
que l'étiquette existe, puis jugée quinze secondes plus tard : aucune fuite n'est
possible. Kafka est remplacé par des appels directs, l'horloge est simulée.

Quatre prévisionnistes voient les mêmes fenêtres :
  fige     le modèle de laboratoire, jamais réentraîné
  isoles   chaque nœud s'adapte seul, sans échange
  federe   tours FedAvg de production, modèle servi après contrôle
  regle    meilleure règle à une variable, recalibrée après chaque manche sur les
           exemples de TOUS les nœuds réunis (avantage volontaire)

    docker compose run --rm --no-deps -v ./livrables:/out agregateur adaptation.py
"""
import argparse
import json
import statistics
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

import model as M
from bus import NODES, region_of
from familles import START
from features import FEATURES, STEP
from game import resolve, simulation
from node import Node, Region
from server import Federation

RATES = (120, 200, 300, 150, 250, 180, 280, 220)    # coups/s, une manche chacun
SECONDS, GAP, ROUND = 60, 60_000, 15_000
NAMES = ("fige", "isoles", "federe", "regle")
SHIPPED = json.loads(Path(__file__).with_name("modele.json").read_text(encoding="utf8"))


def moves(name, rate, start, seed):
    owners, events = {}, []
    for i, action in zip(range(rate * SECONDS), simulation("battle", seed)):
        cell = action["x"], action["y"]
        events.append(resolve({**action, "match_id": name, "event_id": f"{name}-{i}",
                               "ts": start + i * 1000 // rate}, owners.get(cell), 0))
        owners[cell] = action["team"]
    return events


def recalibrate(x, y):
    """Variable et seuil de meilleur F1 sur les exemples passés."""
    best = (0.0, 0, 9.0)
    for j in range(M.INPUTS):
        for cut in np.unique(np.quantile(x[:, j], np.linspace(0, 1, 60))):
            hit = x[:, j] >= cut
            tp, fp, fn = (hit & (y > 0)).sum(), (hit & (y == 0)).sum(), (~hit & (y > 0)).sum()
            best = max(best, (M.f1(int(tp), int(fp), int(fn)), j, float(cut)))
    return best[1:]


def sequence(seed):
    """Une suite de manches, avec des mémoires vierges au départ."""
    regions = [Region() for _ in range(NODES)]
    shared, alone = [Node(k, r) for k, r in enumerate(regions)], [Node(k, r) for k, r in enumerate(regions)]
    server = Federation(SHIPPED)
    solo = [Federation(SHIPPED, min_nodes=1, min_holdout=15) for _ in range(NODES)]
    frozen, rule, past = M.unpack(SHIPPED["weights"]), None, ([], [])
    results, start = [], START
    for number, rate in enumerate(RATES):
        name = f"m{number}"
        events = moves(name, rate, start, 1000 * seed + number)
        issued = {}
        for end in range(start + STEP, start + SECONDS * 1000 + 45_001, STEP):
            batch = [e for e in events if end - STEP <= e["ts"] < end]
            for k, region in enumerate(regions):
                region.ingest([e for e in batch if region_of(e["x"], e["y"]) == k], 0)
                shot = region.advance(end)
                if not shot or not shot[2]:
                    continue
                x = np.array([v for _, v in shot[2]])
                f, a = shared[k].served, alone[k].served
                columns = zip(M.predict(frozen, x), M.predict(a["weights"], x), M.predict(f["weights"], x))
                for (zone, v), (p0, p1, p2) in zip(shot[2], columns):
                    r = v[rule[0]] if rule else 0.0
                    issued[zone, end] = (
                        (p0, p1, p2, r),
                        (p0 >= SHIPPED["threshold"], p1 >= a["threshold"], p2 >= f["threshold"],
                         bool(rule) and r >= rule[1]), v)
            if (end - start) % ROUND == 0:
                message = server.announce()
                server.close([node.learn(message) for node in shared])
                for node, own in zip(alone, solo):
                    own.close([node.learn(own.announce())])
        truth = {(z, t): y for r in regions for z, t, y in
                 r.db.execute("SELECT zone, t, y FROM samples WHERE match_id = ?", (name,))}
        keys = sorted(truth.keys() & issued.keys())
        y = np.array([truth[k] for k in keys], float)
        row = {"manche": number + 1, "debit": rate, "previsions": len(keys), "positifs": int(y.sum()),
               "version": server.version}
        for i, method in enumerate(NAMES):
            p, hit = np.array([issued[k][0][i] for k in keys]), np.array([issued[k][1][i] for k in keys])
            tp, fp, fn = (int(v.sum()) for v in (hit & (y > 0), hit & (y == 0), ~hit & (y > 0)))
            row[method] = {"ap": round(M.average_precision(p, y), 4), "vp": tp, "fp": fp, "fn": fn,
                           "f1": round(M.f1(tp, fp, fn), 4)}
        results.append(row)
        past[0].extend(issued[k][2] for k in keys)
        past[1].extend(y)
        rule = recalibrate(np.array(past[0]), np.array(past[1]))
        start += SECONDS * 1000 + GAP
    return {"graine": seed, "regle_finale": [FEATURES[rule[0]], round(rule[1], 4)], "manches": results}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("--suites", type=int, default=10, help="suites indépendantes de huit manches")
    parser.add_argument("--graine", type=int, default=1, help="première graine")
    parser.add_argument("--sortie", type=Path, default=Path("/out") if Path("/out").is_dir() else Path("."))
    args = parser.parse_args()
    began = time.monotonic()
    with ProcessPoolExecutor(2) as pool:
        runs = list(pool.map(sequence, range(args.graine, args.graine + args.suites)))
    curve = [{"manche": m + 1, **{method: {
        metric: [round(q(values), 4) for q in (statistics.median, min, max)]
        for metric in ("ap", "f1") for values in [[r["manches"][m][method][metric] for r in runs]]}
        for method in NAMES}} for m in range(len(RATES))]
    summary = {"scenario": "battle", "secondes_par_manche": SECONDS, "suites": runs, "mediane_min_max": curve,
               "duree_s": round(time.monotonic() - began, 1)}
    (args.sortie / "adaptation.json").write_text(json.dumps(summary, indent=1, ensure_ascii=False), encoding="utf-8")
    for row in curve:
        print("manche", row["manche"], {k: (row[k]["ap"], row[k]["f1"]) for k in NAMES})
    print(f"OK · {args.suites} suites, {summary['duree_s']} s")


if __name__ == "__main__":
    main()
