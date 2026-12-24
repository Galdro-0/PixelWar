"""Lac de données : du CSV brut aux exemples d'apprentissage, en trois étages.

    bronze   CSV compressé, tel que reçu                (/lac/<source>/bronze)
    argent   coups validés, dédoublonnés, en Parquet,
             une partition par heure                    (/lac/<source>/argent)
    or       une ligne par zone et fenêtre, seize
             variables et l'étiquette                   (/lac/<source>/or)

    docker compose run --rm --no-deps spark-ml lac.py --parties 2000
    docker compose run --rm --no-deps spark-ml lac.py --source rplace   (après telecharger.py)
"""
import argparse
import json
import math
import time
from pathlib import Path

from pyspark.sql import DataFrame, SparkSession, functions as F

import generateur
from game import TEAMS
from variables import etiquettes, normaliser, proprietaires, variables, zones

LAC = Path("/lac")
CASE = ("partie", "zx", "zy", "x", "y")
# r/place : un joueur attend cinq minutes entre deux coups, contre quelques secondes
# ici. Les durées sont donc multipliées par vingt, avec les mêmes proportions.
SOURCES = {
    "jeu": {"fenetre": 30_000, "pas": 5_000, "horizon": 15_000, "seuil": 2, "cote": 10},
    "rplace": {"fenetre": 600_000, "pas": 100_000, "horizon": 300_000, "seuil": 2, "cote": 10},
}


def session(nom, **conf):
    constructeur = (SparkSession.builder.appName(nom)
                    .config("spark.sql.session.timeZone", "UTC")
                    .config("spark.ui.enabled", "false")
                    # Répartir une fois par zone suffit à tous les calculs suivants.
                    .config("spark.sql.shuffle.partitions", "32"))
    for cle, valeur in conf.items():
        constructeur = constructeur.config(cle, valeur)
    spark = constructeur.getOrCreate()
    spark.sparkContext.setLogLevel("ERROR")
    return spark


def octets(dossier):
    return sum(f.stat().st_size for f in Path(dossier).rglob("*") if f.is_file() and not f.name.startswith((".", "_")))


def lire_equipes(coups: DataFrame) -> DataFrame:
    """Remplace le nom de l'équipe par son rang, de 1 à 4 ; 0 pour un nom inconnu."""
    return coups.withColumn("equipe", F.array_position(F.array(*map(F.lit, TEAMS)), F.col("equipe")).cast("int"))


def lire_jeu(spark, dossier) -> DataFrame:
    return lire_equipes(spark.read.schema(generateur.SCHEMA).option("header", True).csv(str(dossier))).where("equipe > 0")


def lire_rplace(spark, dossier) -> DataFrame:
    """Format officiel : timestamp, user_id, pixel_color, coordinate.

    Il n'y a pas d'équipe dans r/place. La couleur en tient lieu : une approximation,
    puisque deux communautés peuvent partager une couleur. Les rectangles posés par
    les modérateurs (quatre coordonnées) ne sont pas des coups et sont écartés.
    """
    lignes = spark.read.option("header", True).csv(str(dossier))
    xy = F.split("coordinate", ",")
    return (lignes.where(F.size(xy) == 2).select(
        F.unix_millis(F.to_timestamp(F.regexp_replace("timestamp", " UTC$", ""))).alias("ts"),
        F.lit("rplace").alias("partie"), F.xxhash64("user_id").cast("string").alias("joueur"),
        xy[0].cast("int").alias("x"), xy[1].cast("int").alias("y"),
        F.conv(F.substring("pixel_color", 2, 6), 16, 10).cast("int").alias("equipe"),
        F.xxhash64("user_id", "coordinate", "pixel_color").alias("seq")))


def argent(bruts: DataFrame) -> DataFrame:
    """Valide, dédoublonne et date les coups. L'ordre dans les fichiers rend les
    statistiques min/max de Parquet utiles : lire une zone évite les autres blocs."""
    return (bruts.where("ts > 0 AND x >= 0 AND y >= 0 AND equipe IS NOT NULL")
            .dropDuplicates(["partie", "ts", "joueur", "x", "y", "equipe", "seq"])
            .withColumn("heure", F.date_format(F.timestamp_millis("ts"), "yyyy-MM-dd-HH"))
            .repartitionByRange("heure", "partie", "y", "x")
            .sortWithinPartitions("heure", "partie", "y", "x", "ts"))


def exemples(coups: DataFrame, fenetre, pas, horizon, seuil, cote, cle=("partie", "zx", "zy")) -> DataFrame:
    """Répartis par zone, les coups ne traversent le réseau qu'une fois : toutes les
    étapes suivantes regroupent par zone ou plus finement. Une zone très disputée
    occupe alors une seule tâche. La clé par case (CASE) l'évite, au prix de trois
    redistributions supplémentaires. Sur quatre cœurs, passage.py la mesure plus lente."""
    repartis = zones(coups, cote).repartition(*cle)
    return normaliser(etiquettes(variables(proprietaires(repartis), fenetre, pas), pas, horizon, seuil))


def carte(joues: DataFrame, gold: DataFrame, cote) -> dict:
    """La toile vue par zones : activité et fenêtres en duel, sur dix niveaux logarithmiques."""
    n = joues.groupBy(F.floor(F.col("x") / cote).alias("zx"), F.floor(F.col("y") / cote).alias("zy")).agg(F.count("*").alias("n"))
    d = gold.groupBy("zx", "zy").agg(F.sum("duel").alias("n"))
    resultat = {}
    for nom, table in (("activite", n), ("duels", d)):
        points = {(r.zx, r.zy): r.n for r in table.collect()}
        if not resultat:
            resultat = {"largeur": max(x for x, _ in points) + 1, "hauteur": max(y for _, y in points) + 1}
        haut = math.log1p(max(points.values()))
        resultat[nom] = "".join(str(math.ceil(9 * math.log1p(points.get((x, y), 0)) / haut))
                                for y in range(resultat["hauteur"]) for x in range(resultat["largeur"]))
    return resultat


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("--source", choices=SOURCES, default="jeu")
    parser.add_argument("--parties", type=int, default=2000, help="parties synthétiques à générer")
    parser.add_argument("--graine", type=int, default=2026)
    parser.add_argument("--sortie", type=Path, default=Path("/out"))
    args = parser.parse_args()
    spark, reglages = session("lac"), SOURCES[args.source]
    racine, bilan = LAC / args.source, {"source": args.source, **SOURCES[args.source], "etages": {}}
    bronze, silver, gold = (str(racine / e) for e in ("bronze", "argent", "or"))
    coeurs = spark.sparkContext.defaultParallelism

    def etage(nom, dossier, ecrire):
        debut = time.monotonic()
        ecrire()
        secondes = time.monotonic() - debut
        lu = spark.read.option("header", True).csv(dossier) if nom == "bronze" else spark.read.parquet(dossier)
        bilan["etages"][nom] = {"lignes": lu.count(), "octets": octets(dossier), "secondes": round(secondes, 1)}
        print(nom, bilan["etages"][nom], flush=True)

    if args.source == "jeu":
        bilan["parties"] = args.parties
        tranches = max(coeurs * 4, args.parties // 25)
        etage("bronze", bronze, lambda: generateur.parties(spark, args.parties, args.graine, tranches)
              .write.mode("overwrite").option("header", True).option("compression", "gzip").csv(bronze))
        lire = lire_jeu
    else:
        etage("bronze", bronze, lambda: None)
        lire = lire_rplace
    etage("argent", silver, lambda: argent(lire(spark, bronze)).write.mode("overwrite").partitionBy("heure").parquet(silver))
    etage("or", gold, lambda: exemples(spark.read.parquet(silver), **reglages).write.mode("overwrite").parquet(gold))
    df = spark.read.parquet(gold)
    bilan["or"] = {k: float(v) for k, v in df.agg(F.count("*").alias("exemples"), F.sum("duel").alias("duels")).first().asDict().items()}
    joues = spark.read.parquet(silver)
    if args.source == "rplace":
        # L'activité réelle est-elle répartie ? Part des coups reçue par le centième des zones le plus joué.
        cote = reglages["cote"]
        par_zone = [r[0] for r in joues.groupBy(F.floor(F.col("x") / cote), F.floor(F.col("y") / cote))
                    .agg(F.count("*").alias("n")).orderBy(F.desc("n")).select("n").collect()]
        r = joues.agg(F.countDistinct("joueur").alias("j"), F.min("ts").alias("a"), F.max("ts").alias("b")).first()
        bilan["reel"] = {"joueurs": r.j, "heures": round((r.b - r.a) / 3_600_000, 2), "zones": len(par_zone),
                         "part_1pct": round(sum(par_zone[:len(par_zone) // 100]) / sum(par_zone), 4),
                         "zone_max": par_zone[0], "zone_mediane": par_zone[len(par_zone) // 2]}
        (args.sortie / "rplace-carte.json").write_text(json.dumps(carte(joues, df, cote)))
    bilan["coeurs"], bilan["spark"] = coeurs, spark.version
    (args.sortie / f"lac-{args.source}.json").write_text(json.dumps(bilan, indent=1, ensure_ascii=False), encoding="utf-8")
    print("OK ·", bilan)


if __name__ == "__main__":
    main()
