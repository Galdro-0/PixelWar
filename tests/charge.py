"""Mesure la chaîne HTTP → Kafka → arbitre → PostgreSQL → Kafka → Spark.

Pour chaque palier : débit arbitré, percentiles de latence par coup (acceptation
→ arbitrage, acceptation → publication du résultat), retards Kafka de l'arbitre
et de Spark, puis contrôle d'une fenêtre Spark couvrant tout le palier.

Exécution depuis la racine : python tests/charge.py
Ce test ouvre de nouvelles manches. Ne pas jouer pendant les mesures.
"""
import argparse
import csv
import io
import json
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def request(host, path, payload=None, *, raw=False):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(host + "/api/" + path, data=data, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=15) as response:
        text = response.read().decode()
    return text if raw else json.loads(text)


def utc(ts):
    return datetime.fromtimestamp(ts / 1000, timezone.utc).isoformat(timespec="milliseconds")


def run(host, rate, seconds, with_spark, seed, repetition=1):
    expected = rate * seconds
    current = request(host, "new", {"duration": 300})
    match = current["match_id"]
    print(f"Manche {match} / cible {rate} coups/s pendant {seconds} s", flush=True)
    start = request(host, "sim", {"scenario": "load", "seconds": seconds, "rate": rate, "seed": seed})["start"]
    deadline = time.monotonic() + seconds + 90
    lag_max, observed_done = 0, None
    kafka_lag_max = spark_lag_max = analysis_delay_max = 0
    while time.monotonic() < deadline:
        time.sleep(0.2)
        state = request(host, "state")
        if state["match_id"] != match:
            raise RuntimeError("Une nouvelle manche a interrompu la mesure")
        lag_max = max(lag_max, state["submitted"] - state["actions"])
        pipeline = state.get("pipeline") or {}
        kafka_lag_max = max(kafka_lag_max, pipeline.get("arbiter_lag") or 0)
        spark_lag_max = max(spark_lag_max, pipeline.get("spark_lag") or 0)
        analysis_delay_max = max(analysis_delay_max, pipeline.get("analysis_delay_ms") or 0)
        if state["actions"] > expected:
            raise RuntimeError("Le test a reçu des coups extérieurs")
        if state["actions"] == expected and state["scenario"] is None:
            if observed_done is None:
                observed_done = state["now"]
            if not with_spark:
                break
            if sum(z["actions"] for z in state["zones"]) == expected:
                break
    if observed_done is None:
        raise RuntimeError(f"Débit non soutenu, {state['actions']}/{expected} coups traités")

    events = request(host, "replay?match_id=" + match)
    assert len(events) == len(set(e["event_id"] for e in events)) == expected
    assert sum(e["outcome"] == "capture" for e in events) == state["captures"]
    last = max(e["ts"] for e in events)
    duration = max(1, observed_done - start)
    latency = request(host, "latency?match_id=" + match)
    result = {
        "match_id": match,
        "repetition": repetition,
        "debut_utc": utc(start),
        "dernier_coup_utc": utc(last),
        "fin_arbitrage_observee_utc": utc(observed_done),
        "graine": seed,
        "cible_coups_s": rate,
        "duree_cible_s": seconds,
        "duree_observee_ms": duration,
        "coups_emis": state["submitted"],
        "coups_arbitres": state["actions"],
        "reprises": state["captures"],
        "debit_arbitre_coups_s": round(1000 * state["actions"] / duration, 2),
        "ecart_max_observe_coups": lag_max,
        "delai_final_observe_ms": observed_done - last,
        "latence_arbitrage_p50_ms": latency["arbiter_p50"],
        "latence_arbitrage_p95_ms": latency["arbiter_p95"],
        "latence_arbitrage_p99_ms": latency["arbiter_p99"],
        "latence_publication_p50_ms": latency["resolved_p50"],
        "latence_publication_p95_ms": latency["resolved_p95"],
        "latence_publication_p99_ms": latency["resolved_p99"],
        "retard_kafka_arbitre_max": kafka_lag_max,
        "retard_kafka_spark_max": spark_lag_max,
        "retard_analyse_max_ms": analysis_delay_max,
        "coups_spark": "",
        "fin_fenetre_spark_utc": "",
        "delai_derniere_ecriture_spark_ms": "",
    }
    if with_spark:
        # Comparer UNE fenêtre couvrant tout le palier, jamais la somme des
        # fenêtres qui se recouvrent et comptent chaque coup plusieurs fois.
        window_end = (last // 5000 + 1) * 5000
        csv_data = request(host, "export.csv?match_id=" + match, raw=True)
        rows = [r for r in csv.DictReader(io.StringIO(csv_data)) if int(r["window_end"]) == window_end]
        if (sum(int(r["actions"]) for r in rows) != expected
                or sum(int(r["captures"]) for r in rows) != state["captures"]):
            raise RuntimeError("La fenêtre Spark n'a pas confirmé les totaux attendus")
        result.update(
            coups_spark=expected,
            fin_fenetre_spark_utc=utc(window_end),
            delai_derniere_ecriture_spark_ms=max(int(r["updated_ms"]) for r in rows) - last,
        )
    print(result, flush=True)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="http://127.0.0.1:8765")
    parser.add_argument("--sans-spark", action="store_true")
    parser.add_argument("--sortie", type=Path, default=ROOT / "livrables" / "charge.csv")
    parser.add_argument("--paliers", type=int, nargs="+", default=[10, 50, 100, 250, 500, 1000],
                        help="débits cibles en coups/s, 1000 au maximum pour le simulateur")
    parser.add_argument("--duree", type=int, default=20)
    parser.add_argument("--repetitions", type=int, default=3,
                        help="mesures par palier, pour juger de la dispersion")
    args = parser.parse_args()
    status = request(args.host, "health")
    if not status["ok"] or (not status["spark"] and not args.sans_spark):
        raise SystemExit("Attendre le démarrage de Kafka et Spark avant le test.")
    # Préchauffage non enregistré : connexions, JIT de Spark et caches PostgreSQL.
    run(args.host, 50, 5, not args.sans_spark, seed=7, repetition=0)
    rows = [run(args.host, rate, args.duree, not args.sans_spark, seed=42 + k, repetition=k + 1)
            for rate in args.paliers for k in range(args.repetitions)]
    args.sortie.parent.mkdir(exist_ok=True, parents=True)
    with args.sortie.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(f"Mesures écrites dans {args.sortie}")


if __name__ == "__main__":
    main()
