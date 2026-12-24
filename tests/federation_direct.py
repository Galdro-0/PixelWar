"""Apprentissage fédéré sur la chaîne réelle : manches Conquête, Kafka, quatre nœuds.

Ouvre plusieurs manches, puis relève les tours et confronte les prévisions aux
mesures de Spark. Laisser les autres joueurs au repos. Environ 80 s par manche.

    python tests/federation_direct.py --manches 4 --sortie livrables/federation-direct.json

Pour partir d'un modèle neuf : docker compose down -v (efface toutes les parties).
"""
import argparse
import json
import subprocess
import time
import urllib.request
from pathlib import Path


def call(host, path, body=None):
    request = urllib.request.Request(host + "/api/" + path, headers={"Content-Type": "application/json"},
                                     data=None if body is None else json.dumps(body).encode())
    with urllib.request.urlopen(request, timeout=15) as response:
        return json.load(response)


def isolation():
    """Les nœuds n'ont ni l'adresse de la base ni un autre volume que le leur."""
    services = json.loads(subprocess.run(["docker", "compose", "config", "--format", "json"], check=True,
                                         capture_output=True, text=True).stdout)["services"]
    for k in range(4):
        node = services[f"noeud-{k}"]
        assert "DATABASE_URL" not in node["environment"], node["environment"]
        assert [v["source"] for v in node["volumes"]] == [f"noeud{k}"]


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("--host", default="http://127.0.0.1:8765")
    parser.add_argument("--manches", type=int, default=4)
    parser.add_argument("--debit", type=int, default=250)
    parser.add_argument("--graine", type=int, default=500)
    parser.add_argument("--sortie", type=Path, default=Path("federation-direct.json"))
    args = parser.parse_args()
    isolation()
    before = call(args.host, "federation?match_id=aucune")
    assert before["model"] and all(n["alive"] for n in before["nodes"]) and len(before["nodes"]) == 4, before
    results = []
    for k in range(args.manches):
        match = call(args.host, "new", {"duration": 80})["match_id"]
        call(args.host, "sim", {"scenario": "battle", "rate": args.debit, "seconds": 55, "seed": args.graine + k})
        time.sleep(82)
        state = call(args.host, "federation?match_id=" + match)
        def judge(score):
            tp, fp, fn = (score[key] for key in ("tp", "fp", "fn"))
            return {**score, "f1": round(2 * tp / (2 * tp + fp + fn), 4) if tp else 0.0}

        row = {"match_id": match, "coups": call(args.host, "state")["actions"], **judge(state["score"]),
               # Le modèle Spark MLlib, jugé par la même requête sur la même manche.
               "mllib": {**judge(state["mllib"]["score"]), "delai_ms": state["mllib"].get("delai_ms")},
               "version": state["model"]["version"], "tour": state["model"]["round"]}
        assert row["judged"], "Aucune prévision jugée"
        results.append(row)
        print(row, flush=True)
    state = call(args.host, "federation?match_id=" + results[-1]["match_id"])
    raw = sum(n["events"] for n in state["nodes"])
    assert raw >= sum(r["coups"] for r in results), "Des coups manquent dans les nœuds"
    args.sortie.write_text(json.dumps({
        "debit": args.debit, "version_initiale": before["model"]["version"], "manches": results,
        "noeuds": state["nodes"], "tours": state["rounds"], "totaux": state["totals"]}, indent=1), encoding="utf-8")
    print("OK ·", raw, "coups gardés par les nœuds ·", state["totals"]["bytes"], "octets échangés")


if __name__ == "__main__":
    main()
