"""Prévision en direct : le modèle MLlib appliqué aux trente dernières secondes de jeu.

Une requête Structured Streaming lit pixel.resolved deux fois par seconde. À chaque
fin de fenêtre, toutes les cinq secondes, Spark calcule les variables avec le code de
l'entraînement (variables.py) et écrit une probabilité par zone. Au démarrage, la
lecture reprend trente secondes en arrière : aucun point de reprise n'est nécessaire.
"""
import json
import logging
import os
import time
from functools import reduce
from pathlib import Path

from pyspark.ml import PipelineModel
from pyspark.ml.functions import vector_to_array
from pyspark.sql import DataFrame, Window, functions as F

import generateur
from familles import START
from game import TEAMS
from lac import SOURCES, session
from variables import ZONE, normaliser, proprietaires, variables, zones

SCHEMA = "match_id STRING, team STRING, x INT, y INT, previous_team STRING, ts LONG, seq LONG"
REGLES = SOURCES["jeu"]
FENETRE, PAS = REGLES["fenetre"], REGLES["pas"]
ATTENTE_MS = 400              # temps laissé à l'arbitre pour publier les derniers coups

DDL = """
    CREATE TABLE IF NOT EXISTS ml_forecasts (
        match_id text, t bigint, zx int, zy int, p real, alert boolean, version int,
        PRIMARY KEY (match_id, t, zx, zy));
    CREATE TABLE IF NOT EXISTS ml_status (
        id int PRIMARY KEY, heartbeat_ms bigint, modele text, seuil real, delai_ms int, coups int);
"""


def fenetre_directe(messages: DataFrame, fin: int) -> DataFrame:
    """Coups de [fin − 30 s, fin[ et propriétaire de chaque case à l'ouverture.

    Ce propriétaire figure dans le premier coup de la fenêtre. On le replace juste
    avant l'ouverture, sous forme de coup fictif : les fonctions de fenêtrage
    retrouvent alors ce qu'elles verraient avec tout l'historique.
    """
    rang = lambda c: F.array_position(F.array(*map(F.lit, TEAMS)), F.col(c)).cast("int")
    coups = (messages.where((F.col("ts") >= fin - FENETRE) & (F.col("ts") < fin))
             .select(F.col("match_id").alias("partie"), "ts", "seq", "x", "y",
                     rang("team").alias("equipe"), rang("previous_team").alias("avant"))
             .dropDuplicates(["partie", "seq", "x", "y"]))
    premier = Window.partitionBy("partie", "x", "y").orderBy("ts", "seq")
    ouverture = (coups.withColumn("r", F.row_number().over(premier)).where("r = 1 AND avant IS NOT NULL")
                 .select("partie", F.lit(fin - FENETRE - 1).alias("ts"), F.lit(-1).cast("long").alias("seq"),
                         "x", "y", F.col("avant").alias("equipe")))
    return coups.drop("avant").unionByName(ouverture)


def variables_directes(messages: DataFrame, fin: int) -> DataFrame:
    """Zones actives et pas encore en duel à l'instant `fin`."""
    brut = variables(proprietaires(zones(fenetre_directe(messages, fin))), FENETRE, PAS, fin)
    return normaliser(brut.where(F.col("reciproques") < REGLES["seuil"]))


class Sortie:
    def __init__(self, dsn, modele, seuil):
        import psycopg2
        self.ouvrir, self.modele, self.seuil = (lambda: psycopg2.connect(dsn)), modele, seuil
        with self.ouvrir() as conn, conn.cursor() as cur:
            cur.execute(DDL)

    def ecrire(self, fin, lignes, coups):
        """Écrit les prévisions et leur délai : temps écoulé depuis la fin de la fenêtre."""
        from psycopg2.extras import execute_values
        with self.ouvrir() as conn, conn.cursor() as cur:
            if lignes:
                execute_values(cur, "INSERT INTO ml_forecasts VALUES %s ON CONFLICT DO NOTHING", [
                    (r.partie, fin, r.zx, r.zy, r.p, r.p >= self.seuil, 1) for r in lignes], page_size=1000)
            delai = time.time_ns() // 1_000_000 - fin
            self.signaler(cur, delai, coups)
        return delai

    def signaler(self, cur=None, delai=None, coups=None):
        """Signal de vie, y compris entre deux manches."""
        if cur is None:
            with self.ouvrir() as conn, conn.cursor() as cur:
                return self.signaler(cur)
        cur.execute("""INSERT INTO ml_status VALUES (1, %s, %s, %s, %s, %s) ON CONFLICT (id) DO UPDATE SET
            (heartbeat_ms, modele, seuil, delai_ms, coups) = (excluded.heartbeat_ms, excluded.modele, excluded.seuil,
             coalesce(excluded.delai_ms, ml_status.delai_ms), coalesce(excluded.coups, ml_status.coups))""",
                    (time.time_ns() // 1_000_000, self.modele, self.seuil, delai, coups))


class Previsions:
    """Garde les coups récents en mémoire et prévoit à chaque fin de fenêtre."""

    def __init__(self, modele, sortie):
        self.modele, self.sortie, self.lots, self.derniere = modele, sortie, [], 0

    def calculer(self, coups, fin):
        return self.modele.transform(variables_directes(coups, fin)).select(
            "partie", "zx", "zy", vector_to_array("probability")[1].alias("p")).collect()

    def prechauffer(self, spark, tours=8):
        """Exécute le calcul sur une manche simulée. Sans cela, Java compilerait le code
        pendant les premières fenêtres de la vraie manche, qui auraient dix secondes de retard."""
        messages, detenteur = [], {}
        for ts, partie, _, x, y, equipe, seq in generateur.bataille(0, 1):
            messages.append((partie, equipe, x, y, detenteur.get((x, y)), ts, seq))
            detenteur[x, y] = equipe
        table = spark.createDataFrame(messages, SCHEMA).coalesce(1).localCheckpoint()
        for k in range(tours):
            debut = time.monotonic()
            self.calculer(table, START + 25_000 + k * PAS)
        logging.info("Préchauffage terminé, dernier calcul en %d ms", 1000 * (time.monotonic() - debut))

    def recevoir(self, lot: DataFrame, _):
        """Appelé par Spark à chaque micro-lot. Une fenêtre est close quand arrive un
        coup joué ATTENTE_MS après sa fin : l'horloge du programme n'intervient pas."""
        lot = lot.persist()
        recent = lot.agg(F.max("ts")).first()[0]
        if recent is None:
            lot.unpersist()
            return
        self.lots.append(lot)
        fin = (recent - ATTENTE_MS) // PAS * PAS
        if fin > self.derniere:
            self.derniere = fin
            self.prevoir(fin)

    def prevoir(self, fin):
        # Les petits lots sont fondus en une seule table, qui sert de départ à la fenêtre suivante.
        table = reduce(DataFrame.union, self.lots).where(F.col("ts") >= fin - FENETRE).coalesce(1).localCheckpoint()
        for ancien in self.lots:
            ancien.unpersist()
        self.lots = [table]
        # Seule la manche en cours compte ; la précédente peut encore occuper la fenêtre.
        tete = (table.where(F.col("ts") < fin).groupBy("match_id")
                .agg(F.max("ts").alias("ts"), F.count("*").alias("n")).orderBy(F.desc("ts")).first())
        if tete is None:
            return
        lignes = self.calculer(table.where(F.col("match_id") == tete.match_id), fin)
        delai = self.sortie.ecrire(fin, lignes, tete.n)
        logging.info("Fenêtre %d · %d coups · %d zones prévues %d ms après sa fin", fin, tete.n, len(lignes), delai)


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    logging.getLogger("py4j").setLevel(logging.WARNING)
    spark = session("prevision", **{
        # Quelques milliers de coups tiennent dans une partition : plus rien à redistribuer.
        "spark.sql.shuffle.partitions": "1", "spark.sql.adaptive.enabled": "false",
        # Compiler du code Java à chaque fenêtre coûterait plus que le calcul lui-même.
        "spark.sql.codegen.wholeStage": "false", "spark.cleaner.periodicGC.interval": "5min"})
    dossier = Path(os.getenv("MODELE", Path(__file__).with_name("modele")))
    fiche = json.loads((dossier / "seuil.json").read_text())
    modele = PipelineModel.load(str(dossier / "pipeline"))
    sortie = Sortie(os.environ["DATABASE_URL"], fiche["modele"], fiche["seuil"])
    logging.info("Modèle %s chargé, seuil %s", fiche["modele"], fiche["seuil"])
    Previsions(modele, None).prechauffer(spark)
    while True:
        try:
            requete = (
                spark.readStream.format("kafka")
                .option("kafka.bootstrap.servers", os.getenv("KAFKA_BOOTSTRAP", "kafka:9092"))
                .option("subscribe", "pixel.resolved")
                .option("startingTimestamp", str(time.time_ns() // 1_000_000 - FENETRE - PAS))
                .option("startingOffsetsByTimestampStrategy", "latest").option("failOnDataLoss", "false").load()
                .select(F.from_json(F.col("value").cast("string"), SCHEMA).alias("m")).select("m.*")
                .where("match_id <> '' AND ts > 0")
                .writeStream.queryName("previsions").trigger(processingTime="500 milliseconds")
                .foreachBatch(Previsions(modele, sortie).recevoir).start())
            while not requete.awaitTermination(5):
                sortie.signaler()
        except Exception:
            logging.exception("Flux interrompu, nouvelle tentative")
            time.sleep(3)


if __name__ == "__main__":
    main()
