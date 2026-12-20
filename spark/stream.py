"""Calcul des cartes d’activité et de conflit de PixelWar."""

import json
import logging
import os
import time

from pyspark.sql import DataFrame, SparkSession, functions as F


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
    CREATE TABLE IF NOT EXISTS spark_status (
        id int PRIMARY KEY, heartbeat_ms bigint, details text
    );
"""

UPSERT = """
    INSERT INTO zone_metrics
        (match_id, window_end, zx, zy, actions, captures, updated_ms)
    VALUES %s
    ON CONFLICT (match_id, window_end, zx, zy) DO UPDATE SET
        actions = EXCLUDED.actions,
        captures = EXCLUDED.captures,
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
    """Valide le contrat JSON, supprime les doublons puis agrège en temps événementiel."""
    events = (
        records.select(F.from_json(F.col("value").cast("string"), SCHEMA).alias("e"))
        .select("e.*")
        .where("event_id <> '' AND match_id <> '' AND x BETWEEN 0 AND 99 "
               "AND y BETWEEN 0 AND 99 AND outcome IN ('capture','first_claim','same_team') "
               "AND ts > 0 AND ts <= unix_millis(current_timestamp()) + 30000")
        .withColumn("event_time", F.timestamp_millis("ts"))
        .withWatermark("event_time", "120 seconds")
        # Une republication par l'arbitre conserve l'horodatage et l'identifiant.
        # Le champ temporel dans la clé permet à Spark de purger son état.
        .dropDuplicates(["match_id", "event_id", "event_time"])
    )
    return (
        events.groupBy(
            "match_id",
            F.window("event_time", "30 seconds", "5 seconds").alias("period"),
            F.floor(F.col("x") / 10).alias("zx"),
            F.floor(F.col("y") / 10).alias("zy"),
        )
        .agg(
            F.count("*").alias("actions"),
            F.sum((F.col("outcome") == "capture").cast("int")).alias("captures"),
            F.max("ts").alias("last_event"),
        )
        .select("match_id", F.unix_millis("period.end").alias("window_end"),
                "zx", "zy", "actions", "captures", "last_event")
    )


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

    def heartbeat(self):
        """Le statut reste visible même en l’absence de nouveaux coups."""
        with self.connect() as conn, conn.cursor() as cur:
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
        with self.connect() as conn, conn.cursor() as cur:
            execute_values(cur, UPSERT, [
                (r.match_id, r.window_end, r.zx, r.zy, r.actions, r.captures, updated)
                for r in rows
            ], page_size=1000)
        self.status = {
            **self.status,
            "batch_id": batch_id,
            "rows": len(rows),
            "max_ts": max(self.status["max_ts"], max(r.last_event for r in rows)),
        }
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
    query = (
        metrics(records).writeStream.queryName("conflits")
        .outputMode("update")
        .option("checkpointLocation", os.getenv("CHECKPOINT_DIR", "/checkpoint/pixelwar"))
        .trigger(processingTime="2 seconds")
        .foreachBatch(sink.save)
        .start()
    )
    while query.isActive:
        sink.heartbeat()
        if query.awaitTermination(3):
            break
    query.awaitTermination()


if __name__ == "__main__":
    main()
