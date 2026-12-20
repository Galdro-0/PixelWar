"""Calcul des cartes d’activité, de conflit et de duel de PixelWar."""

import json
import logging
import os
import time
from functools import reduce
from operator import add

from pyspark.sql import DataFrame, SparkSession, functions as F


TEAMS = ("blue", "red", "green", "yellow")
# Douze flux orientés (équipe qui reprend, équipe dépossédée), même ordre que api/rules.py.
FLOWS = [(team, prev) for team in TEAMS for prev in TEAMS if team != prev]
PAIRS = [(a, b) for i, a in enumerate(TEAMS) for b in TEAMS[i + 1:]]

SCHEMA = """
    event_id STRING, match_id STRING, player_id STRING, team STRING,
    x INT, y INT, previous_team STRING, outcome STRING,
    pixel_version INT, ts LONG, seq LONG
"""

DDL = """
    CREATE TABLE IF NOT EXISTS zone_metrics (
        match_id text, window_end bigint, zx int, zy int,
        actions int, captures int, updated_ms bigint,
        PRIMARY KEY (match_id, window_end, zx, zy)
    );
    ALTER TABLE zone_metrics ADD COLUMN IF NOT EXISTS reciprocal int NOT NULL DEFAULT 0;
    ALTER TABLE zone_metrics ADD COLUMN IF NOT EXISTS flows int[];
    CREATE TABLE IF NOT EXISTS spark_status (
        id int PRIMARY KEY, heartbeat_ms bigint, details text
    );
"""

UPSERT = """
    INSERT INTO zone_metrics
        (match_id, window_end, zx, zy, actions, captures, reciprocal, flows, updated_ms)
    VALUES %s
    ON CONFLICT (match_id, window_end, zx, zy) DO UPDATE SET
        actions = EXCLUDED.actions,
        captures = EXCLUDED.captures,
        reciprocal = EXCLUDED.reciprocal,
        flows = EXCLUDED.flows,
        updated_ms = EXCLUDED.updated_ms
"""


def now_ms() -> int:
    return time.time_ns() // 1_000_000


def session() -> SparkSession:
    spark = (SparkSession.builder.appName("PixelWar")
             .config("spark.sql.session.timeZone", "UTC")
             .config("spark.ui.enabled", "false")
             .config("spark.sql.shuffle.partitions", "3")
             .config("spark.sql.streaming.noDataMicroBatches.enabled", "false")
             .getOrCreate())
    spark.sparkContext.setLogLevel("WARN")
    return spark


def metrics(records: DataFrame) -> DataFrame:
    """Valide le contrat JSON, supprime les doublons puis agrège en temps événementiel.

    Une seule agrégation avec état : les douze compteurs de flux sont des sommes
    conditionnelles, et les reprises réciproques une simple projection du résultat.
    """
    teams = ",".join(f"'{t}'" for t in TEAMS)
    events = (
        records.select(F.from_json(F.col("value").cast("string"), SCHEMA).alias("e"))
        .select("e.*")
        .where("event_id <> '' AND match_id <> '' AND x BETWEEN 0 AND 99 "
               "AND y BETWEEN 0 AND 99 AND outcome IN ('capture','first_claim','same_team') "
               f"AND team IN ({teams}) "
               f"AND (outcome <> 'capture' OR previous_team IN ({teams})) "
               "AND ts > 0 AND ts <= unix_millis(current_timestamp()) + 30000")
        .withColumn("event_time", F.timestamp_millis("ts"))
        .withWatermark("event_time", "120 seconds")
        # Une republication par l'arbitre conserve l'horodatage et l'identifiant.
        # Le champ temporel dans la clé permet à Spark de purger son état.
        .dropDuplicates(["match_id", "event_id", "event_time"])
    )
    capture = F.col("outcome") == "capture"
    flow = {
        (team, prev): f"{team}_from_{prev}" for team, prev in FLOWS
    }
    counters = [
        F.sum((capture & (F.col("team") == team) & (F.col("previous_team") == prev)).cast("int"))
        .alias(name) for (team, prev), name in flow.items()
    ]
    # Pour chaque paire, seules les reprises présentes dans les deux sens comptent.
    reciprocal = reduce(add, [F.least(F.col(flow[a, b]), F.col(flow[b, a])) for a, b in PAIRS])
    return (
        events.groupBy(
            "match_id",
            F.window("event_time", "30 seconds", "5 seconds").alias("period"),
            F.floor(F.col("x") / 10).alias("zx"),
            F.floor(F.col("y") / 10).alias("zy"),
        )
        .agg(
            F.count("*").alias("actions"),
            F.sum(capture.cast("int")).alias("captures"),
            *counters,
            F.max("ts").alias("last_event"),
        )
        .select("match_id", F.unix_millis("period.end").alias("window_end"),
                "zx", "zy", "actions", "captures",
                reciprocal.cast("int").alias("reciprocal"),
                F.array(*[F.col(name).cast("int") for name in flow.values()]).alias("flows"),
                "last_event")
    )


def offsets(text) -> dict:
    """Offsets Kafka publiés par Spark sous forme de JSON {topic: {partition: offset}}."""
    try:
        value = json.loads(text) if isinstance(text, str) else text
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


def progress(query) -> dict:
    """Résumé du dernier micro-lot : débits, durée, watermark et retard sur Kafka."""
    last = query.lastProgress
    if not last:
        return {}
    source = (last.get("sources") or [{}])[0]
    latest, done = offsets(source.get("latestOffset")), offsets(source.get("endOffset"))
    behind = sum(
        max(0, int(offset) - int(done.get(topic, {}).get(part, 0)))
        for topic, parts in latest.items() for part, offset in parts.items()
    )
    state = sum(op.get("numRowsTotal", 0) for op in last.get("stateOperators") or [])
    return {
        # Offsets déjà traités : l'API les compare aux derniers offsets du topic.
        "end_offsets": done.get("pixel.resolved", {}),
        "batch_id": last.get("batchId"),
        "input_rows": last.get("numInputRows"),
        "input_rps": round(last.get("inputRowsPerSecond") or 0, 1),
        "processed_rps": round(last.get("processedRowsPerSecond") or 0, 1),
        "batch_ms": (last.get("durationMs") or {}).get("triggerExecution"),
        "watermark": (last.get("eventTime") or {}).get("watermark"),
        "kafka_lag": behind,
        "state_rows": state,
        "at": last.get("timestamp"),
    }


class PostgresSink:
    """Écrit les totaux absolus du mode Update, y compris en cas de rejeu."""

    def __init__(self, dsn: str, version: str):
        import psycopg2

        self.connect = lambda: psycopg2.connect(dsn)
        self.status = {"version": version, "batch_id": None, "rows": 0, "max_ts": 0}
        with self.connect() as conn, conn.cursor() as cur:
            cur.execute(DDL)
            cur.execute("SELECT details FROM spark_status WHERE id = 1")
            old = cur.fetchone()
            if old and old[0]:
                self.status["max_ts"] = json.loads(old[0]).get("max_ts", 0)

    def heartbeat(self, query=None):
        """Le statut reste visible même en l’absence de nouveaux coups."""
        if query is not None:
            try:
                self.status["progress"] = progress(query)
            except Exception:  # la mesure ne doit jamais arrêter le flux
                logging.exception("Progression Spark illisible")
        with self.connect() as conn, conn.cursor() as cur:
            self.publish(cur)

    def publish(self, cur):
        cur.execute("""
            INSERT INTO spark_status (id, heartbeat_ms, details)
            VALUES (1, %s, %s)
            ON CONFLICT (id) DO UPDATE SET
                heartbeat_ms = EXCLUDED.heartbeat_ms, details = EXCLUDED.details
            """, (now_ms(), json.dumps(self.status)))

    def save(self, frame: DataFrame, batch_id: int):
        from psycopg2.extras import execute_values

        # Seules les zones modifiées sont rapatriées. Une manche en cours
        # représente 100 zones au maximum par fenêtre, et non tous les clics.
        rows = frame.collect()
        if not rows:
            return
        updated = now_ms()
        self.status = {
            **self.status,
            "batch_id": batch_id,
            "rows": len(rows),
            "max_ts": max(self.status["max_ts"], max(r.last_event for r in rows)),
        }
        # Agrégats et horodatage du dernier coup agrégé dans la même transaction :
        # l'API mesure ainsi le retard de l'analyse sans attendre le signal de vie.
        with self.connect() as conn, conn.cursor() as cur:
            execute_values(cur, UPSERT, [
                (r.match_id, r.window_end, r.zx, r.zy, r.actions, r.captures,
                 r.reciprocal, list(r.flows), updated)
                for r in rows
            ], page_size=1000)
            self.publish(cur)
        logging.info("Lot %d · %d lignes agrégées", batch_id, len(rows))


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    spark = session()
    sink = PostgresSink(os.environ["DATABASE_URL"], spark.version)
    records = (
        spark.readStream.format("kafka")
        .option("kafka.bootstrap.servers", os.getenv("KAFKA_BOOTSTRAP", "kafka:9092"))
        .option("subscribe", "pixel.resolved")
        .option("startingOffsets", "earliest")
        .option("maxOffsetsPerTrigger", 30000)
        .load()
    )
    # La version 2 ajoute des colonnes d'état. Un nouveau point de reprise relit
    # les événements encore conservés par Kafka et réécrit les mêmes totaux.
    query = (
        metrics(records).writeStream.queryName("conflits")
        .outputMode("update")
        .option("checkpointLocation", os.getenv("CHECKPOINT_DIR", "/checkpoint/pixelwar-v2"))
        .trigger(processingTime="2 seconds")
        .foreachBatch(sink.save)
        .start()
    )
    while query.isActive:
        sink.heartbeat(query)
        if query.awaitTermination(3):
            break
    query.awaitTermination()


if __name__ == "__main__":
    main()
