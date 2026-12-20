"""Tests du traitement Spark sur des événements synthétiques déterministes."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from stream import metrics, session

START = 1700000000000  # multiple de 5 000 ms


def event(index, duel):
    return {
        "match_id": "test",
        "event_id": f"{int(duel)}-{index}",
        "ts": START + 300 * index,
        "x": (70 if duel else 20) + index % 10,
        "y": 20 if duel else 20 + index // 10,
        "outcome": "capture" if duel and index >= 10 else "first_claim",
    }


def verify(spark, folder):
    files = folder / "events"
    files.mkdir()
    totals = {}

    def save(frame, batch_id):
        for r in frame.collect():
            totals[r.window_end, r.zx, r.zy] = (r.actions, r.captures)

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

    run("01", [event(i, duel) for i in range(40) for duel in (False, True)])
    assert totals[START + 30_000, 7, 2] == (40, 30), totals

    rows = [event(i, duel) for i in range(40, 80) for duel in (False, True)]
    # Doublon interne, doublon du lot précédent, coordonnées invalides et JSON incomplet.
    rows.extend([event(63, True), event(0, True), dict(event(81, True), x=100), {}])
    # Un coup à la borne haute appartient à la fenêtre suivante.
    rows.append(dict(event(80, True), ts=START + 30_000))
    run("02", rows)
    assert totals[START + 30_000, 2, 2] == (80, 0), totals
    assert totals[START + 30_000, 7, 2] == (80, 70), totals
    assert totals[START + 60_000, 7, 2] == (1, 1), totals
    assert {(x, y) for _, x, y in totals} == {(2, 2), (7, 2)}
    print("OK · dessin 80/0, duel 80/70, bornes, filtrage, déduplication et reprise")


if __name__ == "__main__":
    spark = session()
    try:
        with TemporaryDirectory() as tmp:
            verify(spark, Path(tmp))
    finally:
        spark.stop()
