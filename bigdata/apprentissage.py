"""Prévision des duels avec Spark MLlib : trois familles de modèles, à grande échelle.

Découpage chronologique : on apprend sur les premières heures, on règle sur les
suivantes, on mesure sur les dernières. Un tirage au hasard placerait dans les deux
lots des fenêtres qui partagent 25 secondes de coups et gonflerait les scores.

    docker compose run --rm --no-deps -v ./livrables:/out spark-ml apprentissage.py

Écrit mllib-<source>.json et, pour la source « jeu », le modèle servi en direct.
Pour « rplace », mesure aussi ce modèle, appris sur des bots, face à de vrais joueurs.
"""
import argparse
import json
import time
from pathlib import Path

from pyspark import StorageLevel
from pyspark.ml import Pipeline, PipelineModel
from pyspark.ml.classification import GBTClassifier, LogisticRegression, RandomForestClassifier
from pyspark.ml.feature import VectorAssembler
from pyspark.ml.functions import vector_to_array
from pyspark.sql import functions as F

import generateur
from lac import LAC, SOURCES, exemples, lire_equipes, session
from variables import VARIABLES

PARTS = (0.70, 0.85)          # bornes chronologiques : apprentissage | validation | test
FRACTIONS = (0.003, 0.01, 0.03, 0.1, 0.3, 1.0)
CASES = 2000                  # finesse de l'histogramme des probabilités


def candidats(graine):
    """Grille volontairement courte : chaque réglage coûte un entraînement complet."""
    base = {"labelCol": "duel", "featuresCol": "variables"}
    return {
        "logistique": [({"regParam": r}, LogisticRegression(maxIter=100, regParam=r, **base)) for r in (0.0, 0.001)],
        "foret": [({"arbres": 40, "profondeur": d}, RandomForestClassifier(
            numTrees=40, maxDepth=d, maxBins=64, seed=graine, **base)) for d in (10, 14)],
        "boosting": [({"arbres": n, "profondeur": d}, GBTClassifier(
            maxIter=n, maxDepth=d, maxBins=64, stepSize=0.2, subsamplingRate=0.7, seed=graine, **base))
            for n, d in ((60, 6), (100, 8))],
    }


def pipeline(estimateur):
    return Pipeline(stages=[VectorAssembler(inputCols=list(VARIABLES), outputCol="variables"), estimateur])


def noter(modele, df):
    return modele.transform(df).withColumn("p", vector_to_array("probability")[1])


def histogramme(notes):
    """Positifs et négatifs par tranche de probabilité. Seules 2 001 lignes au plus
    arrivent sur le driver, quel que soit le nombre d'exemples."""
    lignes = (notes.groupBy(F.floor(F.col("p") * CASES).cast("int").alias("b"))
              .agg(F.sum("duel").alias("pos"), F.count("*").alias("n")).collect())
    return sorted(((r.b, r.pos, r.n - r.pos) for r in lignes), reverse=True)


def f1(vp, fp, fn):
    return 2 * vp / (2 * vp + fp + fn) if vp else 0.0


def mesurer(hist, seuil=None):
    """Précision moyenne, puis F1 au seuil donné ou au meilleur seuil si aucun n'est donné."""
    total, vp, fp, ap, meilleur, fixe = sum(p for _, p, _ in hist), 0, 0, 0.0, (0.0, 1.0), (0, 0)
    for b, pos, neg in hist:
        vp, fp = vp + pos, fp + neg
        ap += pos / total * vp / (vp + fp)
        meilleur = max(meilleur, (f1(vp, fp, total - vp), b / CASES))
        if seuil is not None and b / CASES >= seuil:
            fixe = vp, fp
    if seuil is None:
        return {"ap": round(ap, 4), "seuil": meilleur[1]}
    vp, fp = fixe
    return {"ap": round(ap, 4), "f1": round(f1(vp, fp, total - vp), 4), "vp": int(vp), "fp": int(fp),
            "fn": int(total - vp), "exemples": int(sum(p + n for _, p, n in hist)), "positifs": int(total)}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("--source", choices=SOURCES, default="jeu")
    parser.add_argument("--lac", type=Path, help="autre dossier de lac, pour un essai")
    parser.add_argument("--graine", type=int, default=2026)
    parser.add_argument("--rapide", action="store_true", help="un seul réglage par modèle, pour l'intégration continue")
    parser.add_argument("--sortie", type=Path, default=Path("/out"))
    parser.add_argument("--modele", type=Path, default=Path("/lac/modele"))
    args = parser.parse_args()
    spark, debut = session("apprentissage"), time.monotonic()
    reglages = SOURCES[args.source]
    donnees = spark.read.parquet(str((args.lac or LAC / args.source) / "or"))
    bornes = donnees.stat.approxQuantile("fin", list(PARTS), 0.001)
    # Une marge entre deux lots : aucune fenêtre ni aucune étiquette à cheval.
    marge = reglages["fenetre"] + reglages["horizon"]
    fin = F.col("fin")
    lots = {
        "apprentissage": donnees.where(fin < bornes[0]),
        "validation": donnees.where((fin >= bornes[0] + marge) & (fin < bornes[1])),
        "test": donnees.where(fin >= bornes[1] + marge),
    }
    lots = {k: v.persist(StorageLevel.MEMORY_AND_DISK) for k, v in lots.items()}
    tailles = {k: {"exemples": r.n, "duels": int(r.d), "part": round(r.d / r.n, 4)} for k, v in lots.items()
               for r in [v.agg(F.count("*").alias("n"), F.sum("duel").alias("d")).first()]}
    print(tailles, flush=True)
    resultat = {"source": args.source, "variables": list(VARIABLES), "lots": tailles, "modeles": {}}

    def entrainer(estimateur, df):
        t = time.monotonic()
        return pipeline(estimateur).fit(df), round(time.monotonic() - t, 1)

    gagnants = {}
    for nom, grille in candidats(args.graine).items():
        essais = []
        for parametres, estimateur in grille[:1] if args.rapide else grille:
            modele, secondes = entrainer(estimateur, lots["apprentissage"])
            essais.append(({**parametres, **mesurer(histogramme(noter(modele, lots["validation"]))),
                            "secondes": secondes}, modele, estimateur))
            print(nom, essais[-1][0], flush=True)
        choix, modele, estimateur = max(essais, key=lambda e: e[0]["ap"])
        gagnants[nom] = modele, choix["seuil"], estimateur
        resultat["modeles"][nom] = {"essais": [e[0] for e in essais], "choisi": choix,
                                    "test": mesurer(histogramme(noter(modele, lots["test"])), choix["seuil"])}
        print(nom, "test", resultat["modeles"][nom]["test"], flush=True)

    # Référence : la meilleure variable seule, choisie et seuillée sur la validation.
    regles = {k: mesurer(histogramme(lots["validation"].withColumn("p", F.col(k) / 2))) for k in VARIABLES}
    variable = max(regles, key=lambda k: regles[k]["ap"])
    resultat["regle"] = {"variable": variable, **mesurer(
        histogramme(lots["test"].withColumn("p", F.col(variable) / 2)), regles[variable]["seuil"])}
    print("regle", resultat["regle"], flush=True)

    # Plus de données améliorent-elles le modèle ? Une fraction garde des zones entières.
    tirage = F.pmod(F.xxhash64("partie", "zx", "zy"), F.lit(10_000)) / 10_000
    resultat["volume"] = []
    for part in FRACTIONS[-2:] if args.rapide else FRACTIONS:
        df = lots["apprentissage"].where(tirage < part)
        ligne = {"part": part, "exemples": df.count()}
        for nom in ("logistique", "boosting"):
            modele, secondes = (gagnants[nom][0], resultat["modeles"][nom]["choisi"]["secondes"]) if part == 1 \
                else entrainer(gagnants[nom][2], df)
            ligne[nom] = {"ap": mesurer(histogramme(noter(modele, lots["test"])), 0.5)["ap"], "secondes": secondes}
        resultat["volume"].append(ligne)
        print(ligne, flush=True)

    meilleur = max(resultat["modeles"], key=lambda k: resultat["modeles"][k]["choisi"]["ap"])
    modele, seuil, _ = gagnants[meilleur]
    resultat["servi"], resultat["seuil"] = meilleur, seuil
    for nom in ("foret", "boosting"):
        poids = gagnants[nom][0].stages[-1].featureImportances.toArray()
        resultat["modeles"][nom]["importance"] = {k: round(float(p), 4) for k, p in zip(VARIABLES, poids)}

    if args.source == "jeu":
        # Le lot de test de l'apprentissage fédéré : mêmes épisodes, mêmes étiquettes.
        for nom in ("test", "stress"):
            coups = spark.createDataFrame(spark.sparkContext.parallelize([nom], 1).flatMap(generateur.essai), generateur.SCHEMA)
            coups = lire_equipes(coups)
            lot = exemples(coups, **reglages).cache()
            resultat[f"federation_{nom}"] = {k: mesurer(histogramme(noter(m, lot)), s) for k, (m, s, _) in gagnants.items()}
            print("lot fédéré", nom, resultat[f"federation_{nom}"], flush=True)
        modele.write().overwrite().save(str(args.modele / "pipeline"))
        (args.modele / "seuil.json").write_text(json.dumps({"modele": meilleur, "seuil": seuil}))
    else:
        # Le modèle livré n'a vu que des joueurs simulés. Tient-il face à de vraies personnes ?
        livre = Path(__file__).with_name("modele")
        fiche = json.loads((livre / "seuil.json").read_text())
        resultat["transfert"] = mesurer(histogramme(noter(PipelineModel.load(str(livre / "pipeline")), lots["test"])), fiche["seuil"])
        print("transfert", resultat["transfert"], flush=True)
    resultat["coeurs"], resultat["duree_s"] = spark.sparkContext.defaultParallelism, round(time.monotonic() - debut, 1)
    (args.sortie / f"mllib-{args.source}.json").write_text(
        json.dumps(resultat, indent=1, ensure_ascii=False), encoding="utf-8")
    print("OK ·", meilleur, "servi, seuil", seuil, "·", resultat["duree_s"], "s")


if __name__ == "__main__":
    main()
