"""Contrôles du calcul distribué : même résultat que le calcul de référence en Python.

    docker compose run --rm --no-deps spark /opt/pixelwar/test_bigdata.py
"""
import sys
from collections import defaultdict
from itertools import chain

from pyspark.sql import SparkSession, functions as F

import generateur as G
from familles import START
from prevision import SCHEMA, variables_directes
from variables import VARIABLES, etiquettes, normaliser, proprietaires, variables, zones


def reference(coups):
    """Exemples calculés par le module des nœuds fédérés, zone par zone."""
    import features
    assert features.FEATURES == VARIABLES
    owners, par_zone = {}, defaultdict(list)
    for ts, partie, _, x, y, equipe, seq in sorted(coups, key=lambda c: (c[1], c[0], c[6])):
        par_zone[partie, x // 10, y // 10].append((ts, y % 10 * 10 + x % 10, equipe, owners.get((partie, x, y))))
        owners[partie, x, y] = equipe
    return {(*zone, fin): (v, float(duel)) for zone, evenements in par_zone.items()
            for fin, v, duel in features.samples(evenements)}


def exemples(spark, coups):
    from game import TEAMS
    df = spark.createDataFrame(coups, G.SCHEMA)
    df = df.withColumn("equipe", F.array_position(F.array(*map(F.lit, TEAMS)), F.col("equipe")).cast("int"))
    return normaliser(etiquettes(variables(proprietaires(zones(df)))))


def main():
    spark = SparkSession.builder.appName("test").config("spark.ui.enabled", "false") \
        .config("spark.sql.shuffle.partitions", "4").getOrCreate()
    spark.sparkContext.setLogLevel("ERROR")
    coups = list(chain(G.bataille(0, 7), G.laboratoire(1, 7), G.laboratoire(3, 7, "stress")))
    attendu = reference(coups)
    obtenu = {(r.partie, r.zx, r.zy, r.fin): ([r[k] for k in VARIABLES], r.duel) for r in exemples(spark, coups).collect()}
    assert attendu.keys() == obtenu.keys(), (len(attendu), len(obtenu))
    ecart = max(abs(a - b) for k in attendu for a, b in zip(attendu[k][0], obtenu[k][0]))
    assert ecart < 1e-9, ecart
    assert all(attendu[k][1] == obtenu[k][1] for k in attendu)

    # Coups livrés dans le désordre et répartis autrement : même résultat.
    melange = {(r.partie, r.zx, r.zy, r.fin): r.duel for r in exemples(spark, coups[::-1]).collect()}
    assert melange == {k: v[1] for k, v in obtenu.items()}

    # En direct, seules trente secondes sont relues : mêmes variables qu'avec tout l'historique.
    messages, detenteur = [], {}
    for ts, partie, _, x, y, equipe, seq in G.bataille(0, 7):
        messages.append((partie, equipe, x, y, detenteur.get((x, y)), ts, seq))
        detenteur[x, y] = equipe
    fin = START + 50_000
    direct = {(r.partie, r.zx, r.zy, r.fin): [r[k] for k in VARIABLES] for r in
              variables_directes(spark.createDataFrame(messages, SCHEMA), fin).collect()}
    historique = {k: v[0] for k, v in obtenu.items() if k[0] == "b000000" and k[3] == fin}
    assert direct.keys() == historique.keys() and len(direct) > 50, (len(direct), len(historique))
    assert max(abs(a - b) for k in direct for a, b in zip(direct[k], historique[k])) < 1e-9

    # Le générateur ne dépend pas du nombre de tranches.
    somme = lambda n: G.parties(spark, 4, 5, n).select(F.sum(F.xxhash64("*").cast("decimal(38,0)")), F.count("*")).first()
    assert somme(1) == somme(3)
    assert min(c[0] for c in G.bataille(2, 5)) == START + 2 * G.ECART
    print(f"OK · {len(coups)} coups, {len(attendu)} exemples égaux au calcul Python (écart max {ecart:.1e}), "
          f"{int(sum(v[1] for v in attendu.values()))} positifs, ordre et tranches indifférents, "
          f"{len(direct)} zones identiques en direct")


if __name__ == "__main__":
    sys.exit(main())
