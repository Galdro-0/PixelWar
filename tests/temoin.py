"""Rejoue les scénarios témoins sur la plateforme active et exporte leurs données.

    python tests/temoin.py

« Dessin & duel » produit livrables/duel.json et livrables/fenetres.csv.
« Conquête & duel » produit livrables/conquete.json et livrables/conquete.csv.
Chaque scénario ouvre une nouvelle manche. Ne pas jouer pendant les 40 s de mesure.
Seule la bibliothèque standard Python est nécessaire.
"""
import argparse
import csv
import io
import json
import time
from pathlib import Path

from charge import request

ROOT = Path(__file__).resolve().parents[1]
# Fenêtre complète attendue par zone : coups, reprises, réciproques et alertes A, B, C.
EXPECTED = {
    "duel": {(2, 2): (80, 0, 0, "True", "False", "False"), (7, 2): (80, 70, 30, "True", "True", "True")},
    "conquest": {(2, 2): (80, 40, 0, "True", "True", "False"), (7, 2): (80, 70, 30, "True", "True", "True")},
}
FILES = {"duel": ("duel.json", "fenetres.csv"), "conquest": ("conquete.json", "conquete.csv")}


def wait(condition, seconds, message):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        state = request(HOST, "state")
        if condition(state):
            return state
        time.sleep(0.5)
    raise RuntimeError(message)


def run(scenario, folder):
    match = request(HOST, "new", {"duration": 300})["match_id"]
    start = request(HOST, "sim", {"scenario": scenario})["start"]
    print(f"{scenario} · manche {match}, départ aligné à {start}", flush=True)
    wait(lambda s: s["actions"] == 160 and s["scenario"] is None, 60, "Arbitrage incomplet")
    wait(lambda s: sum(z["actions"] for z in s["zones"]) == 160, 120, "Spark n'a pas agrégé les 160 coups")
    time.sleep(6)  # dernières fenêtres glissantes, toutes écrites par le même micro-lot
    events = request(HOST, "replay?match_id=" + match)
    table = request(HOST, "export.csv?match_id=" + match, raw=True)
    rows = list(csv.DictReader(io.StringIO(table)))
    assert len(events) == 160 and rows, (len(events), len(rows))
    full = {(int(r["zx"]), int(r["zy"])): r for r in rows if int(r["actions"]) == 80}
    for zone, expected in EXPECTED[scenario].items():
        r = full[zone]
        got = (int(r["actions"]), int(r["captures"]), int(r["reciprocal"]),
               r["volume_alert"], r["conflict_alert"], r["duel_alert"])
        assert got == expected, (scenario, zone, got)
    log, windows = FILES[scenario]
    (folder / log).write_text(json.dumps(events, indent=2), encoding="utf-8")
    (folder / windows).write_text(table, encoding="utf-8", newline="")
    print(f"{scenario} validé · {log} et {windows} écrits", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="http://127.0.0.1:8765")
    parser.add_argument("--sortie", type=Path, default=ROOT / "livrables")
    parser.add_argument("scenarios", nargs="*", default=["duel", "conquest"])
    args = parser.parse_args()
    HOST = args.host
    args.sortie.mkdir(parents=True, exist_ok=True)
    if not request(HOST, "health")["spark"]:
        raise SystemExit("Attendre que Spark soit actif.")
    for name in args.scenarios:
        run(name, args.sortie)
