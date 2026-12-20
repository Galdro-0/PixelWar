"""Tests du traitement Spark sur des événements synthétiques déterministes."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from stream import FLOWS, metrics, session

START = 1700000000000  # multiple de 5 000 ms
SIDES = ("blue", "red")


def event(index, kind):
    """Dessin en (2, 2), duel en (7, 2) et conquête à sens unique en (4, 5)."""
    ts = START + 300 * index
    if kind == "duel":
        team, prev = SIDES[(index // 10) % 2], SIDES[(index // 10 - 1) % 2]
        return {"match_id": "test", "event_id": f"d-{index}", "ts": ts, "x": 70 + index % 10, "y": 20,
                "team": team, "previous_team": prev if index >= 10 else None,
                "outcome": "capture" if index >= 10 else "first_claim"}
    if kind == "conquest":
        return {"match_id": "test", "event_id": f"c-{index}", "ts": ts,
                "x": 40 + index % 10, "y": 50 + (index % 40) // 10,
                "team": "blue" if index < 40 else "red",
                "previous_team": "blue" if index >= 40 else None,
                "outcome": "capture" if index >= 40 else "first_claim"}
    return {"match_id": "test", "event_id": f"p-{index}", "ts": ts, "x": 20 + index % 10,
            "y": 20 + index // 10, "team": "blue", "outcome": "first_claim"}


def verify(spark, folder):
    files = folder / "events"
    files.mkdir()
    totals = {}

    def save(frame, batch_id):
        for r in frame.collect():
            totals[r.window_end, r.zx, r.zy] = (r.actions, r.captures, r.reciprocal, list(r.flows))

    def run(name, records):
        lines = [json.dumps(row) for row in records]
        (files / name).write_text("\n".join(lines), encoding="utf8")
        # Deux requêtes successives, un même point de reprise.
        source = spark.readStream.text(files.as_uri())
        query = (metrics(source).writeStream
                 .option("checkpointLocation", (folder / "checkpoint").as_uri())
                 .outputMode("update").trigger(availableNow=True)
                 .foreachBatch(save).start())
        query.awaitTermination()

    kinds = ("paint", "duel", "conquest")
    run("01", [event(i, k) for i in range(40) for k in kinds])
    assert totals[START + 30_000, 7, 2][:3] == (40, 30, 10), totals

    rows = [event(i, k) for i in range(40, 80) for k in kinds]
    # Doublon interne, doublon du lot précédent, coordonnées invalides et JSON incomplet.
    rows.extend([event(63, "duel"), event(0, "duel"), dict(event(81, "duel"), x=100), {}])
    # Équipe inconnue et reprise sans ancien propriétaire : écartées par le contrat.
    rows.extend([dict(event(82, "duel"), team="purple"), dict(event(83, "duel"), previous_team=None)])
    # Un coup à la borne haute appartient à la fenêtre suivante.
    rows.append(dict(event(80, "duel"), ts=START + 30_000))
    run("02", rows)
    end = START + 30_000
    assert totals[end, 2, 2] == (80, 0, 0, [0] * 12), totals
    duel = totals[end, 7, 2]
    flows = dict(zip(FLOWS, duel[3]))
    # Quatre passages rouges et trois bleus repris : 40 et 30, soit 30 réciproques.
    assert duel[:3] == (80, 70, 30) and flows["red", "blue"] == 40 and flows["blue", "red"] == 30, duel
    assert sum(duel[3]) == 70, duel
    # 40 reprises à sens unique : B déclencherait (50 %), C non.
    conquest = totals[end, 4, 5]
    assert conquest[:3] == (80, 40, 0) and dict(zip(FLOWS, conquest[3]))["red", "blue"] == 40, conquest
    assert totals[START + 60_000, 7, 2][:3] == (1, 1, 0), totals
    assert {(x, y) for _, x, y in totals} == {(2, 2), (7, 2), (4, 5)}
    print("OK · dessin 80/0, duel 80/70 dont 30 réciproques, conquête 80/40 sans réciprocité, "
          "bornes, filtrage, déduplication et reprise")


if __name__ == "__main__":
    spark = session()
    try:
        with TemporaryDirectory() as tmp:
            verify(spark, Path(tmp))
    finally:
        spark.stop()
