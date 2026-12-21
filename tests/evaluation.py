"""Comparer trois détecteurs sur des situations connues de l'expérience.

Exécuter depuis la racine avec « python tests/evaluation.py ». Une nouvelle
manche est ouverte. Éviter de jouer pendant les quelques secondes d'injection.
Seule la bibliothèque standard Python est nécessaire.
"""
import argparse
import csv
from http.client import HTTPConnection
import io
import json
from pathlib import Path
from random import Random
import time
from urllib.parse import urlsplit


# Un duel désigne ici des reprises réciproques répétées sur les mêmes cases.
# Le changement de propriétaire à sens unique n'est pas un duel.
# Chaque ligne fixe l'étiquette avant de générer les coups.
# Nom, duel attendu, cases disputées, passages, cases de dessin, reprises attendues.
CASES = [
    ("Dessin",             False,  0, 0, 80,  0),
    ("Même équipe",        False, 10, 8,  0,  0),
    ("Voisins",            False,  0, 0, 80,  0),
    ("Conquête unique",    False, 40, 2,  0, 40),
    ("Duel témoin",        True,  10, 8,  0, 70),
    ("Duel lent",          True,   5, 4,  0, 15),
    ("Duel au seuil",      True,  10, 3, 10, 20),
    ("Duel et dessin",     True,  10, 3, 50, 20),
    ("Petit dessin",       False,  0, 0, 15,  0),
    ("Duel soutenu",       True,  10, 6,  0, 50),
]


def reciprocal(sequence):
    """Arbitrage hors ligne : reprises présentes dans les deux sens entre deux équipes."""
    owners, flows = {}, {}
    for cell, team in sequence:
        prev = owners.get(cell)
        owners[cell] = team
        if prev not in (None, team):
            flows[team, prev] = flows.get((team, prev), 0) + 1
    return sum(min(n, flows.get((b, a), 0)) for (a, b), n in flows.items() if a < b)


def scenarios(seed):
    rng = Random(seed)
    moves = []
    labels = {}
    zones = rng.sample([(x, y) for y in range(10) for x in range(10)], len(CASES))
    for (zx, zy), (name, label, width, passes, drawings, captures) in zip(zones, CASES):
        cells = rng.sample(range(100), width + drawings)
        sequence = []
        for i in range(passes):
            team = "blue" if i % 2 == 0 or name == "Même équipe" else "red"
            sequence.extend((cell, team) for cell in cells[:width])
        for i, cell in enumerate(cells[width:]):
            team = "red" if name == "Voisins" and i % 2 else "blue"
            sequence.append((cell, team))
        labels[zx, zy] = (name, label, width * passes + drawings, captures, reciprocal(sequence))
        moves.append([
            {"x": 10 * zx + cell % 10, "y": 10 * zy + cell // 10, "team": team,
             "player_id": "Test-" + team, "event_id": f"eval-{zx}-{zy}-{i}"}
            for i, (cell, team) in enumerate(sequence)
        ])
    # Alterner les zones à chaque tour limite le décalage temporel entre cas.
    actions = [batch[i] for i in range(max(map(len, moves))) for batch in moves if i < len(batch)]
    return labels, actions


def decide(rules, actions, captures, mutual):
    a, b, c = rules["A"], rules["B"], rules["C"]
    return (actions >= a["min_actions"],
            actions >= b["min_actions"] and captures >= b["min_rate"] * actions,
            mutual >= c["min_reciprocal"])


def evaluate(match_id, expected, rows, seed, rules):
    windows = {}
    for r in rows:
        key = int(r["zx"]), int(r["zy"])
        windows.setdefault(int(r["window_end"]), {})[key] = r
    for end, zones in sorted(windows.items()):
        if not all(k in zones and int(zones[k]["actions"]) == exp[2] for k, exp in expected.items()):
            continue
        report = []
        for (zx, zy), (name, label, actions, captures, mutual) in expected.items():
            r = zones[zx, zy]
            if int(r["captures"]) != captures:
                raise AssertionError(f"{name} · {r['captures']} reprises observées, {captures} attendues")
            if int(r["reciprocal"]) != mutual:
                raise AssertionError(f"{name} · {r['reciprocal']} réciproques observées, {mutual} attendues")
            a, b, c = (r[k].lower() == "true" for k in ("volume_alert", "conflict_alert", "duel_alert"))
            if (a, b, c) != decide(rules, actions, captures, mutual):
                raise AssertionError(f"{name} · décisions de l'API différentes des seuils publiés")
            report.append(dict(
                match_id=match_id, seed=seed, window_end=end, zx=zx, zy=zy, scenario=name,
                duel_attendu=int(label), actions=actions, captures=int(r["captures"]),
                reciproques=mutual, taux_pct=r["conflict_pct"],
                alerte_A=int(a), alerte_B=int(b), alerte_C=int(c),
            ))
        return report


def summarize(report):
    for method in ("alerte_A", "alerte_B", "alerte_C"):
        tp = sum(row["duel_attendu"] and row[method] for row in report)
        fp = sum(not row["duel_attendu"] and row[method] for row in report)
        fn = sum(row["duel_attendu"] and not row[method] for row in report)
        tn = len(report) - tp - fp - fn
        print(f"{method} · VP {tp}, FP {fp}, FN {fn}, VN {tn} · "
              f"précision {tp/(tp+fp) if tp+fp else float('nan'):.1%}, rappel {tp/(tp+fn):.1%}, "
              f"F1 {2*tp/(2*tp+fp+fn):.1%}")


def run(base_url, seed, output):
    address = urlsplit(base_url)
    conn = HTTPConnection(address.hostname, address.port, timeout=15)

    def api(path, data=None):
        payload = json.dumps(data).encode() if data is not None else None
        conn.request("POST" if payload else "GET", "/api/" + path, payload,
                     {"Content-Type": "application/json"})
        response = conn.getresponse()
        body = response.read().decode("utf-8")
        if response.status >= 400:
            raise RuntimeError(f"{path} HTTP {response.status} · {body}")
        return body if path.startswith("export.csv") else json.loads(body)

    try:
        expected, moves = scenarios(seed)
        rules = api("rules")["rules"]
        if not api("health")["spark"]:
            raise RuntimeError("Attendre que Spark soit actif avant de lancer le banc d'essai.")
        match_id = api("new", {"duration": 180})["match_id"]
        print(f"Manche {match_id} · {len(moves)} coups", flush=True)
        start = time.monotonic()
        for move in moves:
            api("play", {**move, "match_id": match_id})
        elapsed = time.monotonic() - start
        print(f"Envoi terminé en {elapsed:.2f} s, recherche d'une fenêtre commune.", flush=True)
        deadline = time.monotonic() + 120
        while time.monotonic() < deadline:
            csv_text = api(f"export.csv?match_id={match_id}")
            rows = csv.DictReader(io.StringIO(csv_text))
            report = evaluate(match_id, expected, rows, seed, rules)
            if report:
                output.parent.mkdir(exist_ok=True, parents=True)
                with output.open("w", encoding="utf-8", newline="") as f:
                    writer = csv.DictWriter(f, fieldnames=report[0])
                    writer.writeheader()
                    writer.writerows(report)
                summarize(report)
                return
            time.sleep(2)
        raise RuntimeError("Aucune fenêtre commune. Vérifier le délai d'envoi, Spark et les coups externes.")
    finally:
        conn.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", "--url", default="http://127.0.0.1:8765")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--sortie", "--output", type=Path,
                        default=Path(__file__).resolve().parents[1] / "livrables/evaluation.csv")
    args = parser.parse_args()
    run(args.host, args.seed, args.sortie)
