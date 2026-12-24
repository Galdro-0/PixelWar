"""Variables des modèles, calculées par Spark sans aucune boucle Python.

Le même code sert à l'entraînement sur l'historique (lac.py) et à la prévision en
direct (prevision.py) : une variable ne peut donc pas changer de sens entre les deux.
Les seize variables sont celles des nœuds fédérés (federation/features.py) et
test_bigdata.py vérifie l'égalité des deux calculs.

Colonnes attendues : partie, ts (ms), seq, x, y, equipe (entier).
"""
from math import log1p

from pyspark.sql import DataFrame, Window, functions as F

ZONE = ("partie", "zx", "zy")
ECHELLES = {
    "coups_30s": 100, "coups_10s": 50, "coups_5s": 25,
    "reprises_30s": 50, "reprises_10s": 25, "reprises_5s": 12,
    "reciproques": 1, "flux_dominant": 50,
    "cases_jouees": 100, "cases_reprises": 25, "retours_ancien_proprietaire": 5,
    "coups_max_par_case": 8, "equipes": 4, "part_equipe_dominante": 1,
    "part_reprises": 1, "calme_depuis_reprise_s": 30,
}
VARIABLES = tuple(ECHELLES)


def zones(coups: DataFrame, cote=10) -> DataFrame:
    return (coups.withColumn("zx", F.floor(F.col("x") / cote).cast("int"))
            .withColumn("zy", F.floor(F.col("y") / cote).cast("int")))


def proprietaires(coups: DataFrame) -> DataFrame:
    """Ajoute l'ancien propriétaire de la case et la date à laquelle l'équipe l'avait perdue.

    Le coup précédent d'une équipe sur une case qu'elle doit reprendre est forcément
    suivi du coup qui la lui a prise. Deux fonctions de fenêtrage suffisent, quel que
    soit le nombre d'équipes : `lead` sur la case, puis `lag` sur la case et l'équipe.
    La zone figure dans les clés pour réutiliser une répartition déjà faite par zone.
    """
    case = Window.partitionBy(*ZONE, "x", "y").orderBy("ts", "seq")
    sienne = Window.partitionBy(*ZONE, "x", "y", "equipe").orderBy("ts", "seq")
    return (coups.withColumn("ancienne", F.lag("equipe").over(case))
            .withColumn("_suivant", F.lead("ts").over(case))
            .withColumn("perdue_ts", F.lag("_suivant").over(sienne))
            .drop("_suivant"))


def variables(coups: DataFrame, fenetre=30_000, pas=5_000, fin=None) -> DataFrame:
    """Une ligne par zone et fin de fenêtre non vide, sur [fin − fenetre, fin[.

    Compter à la fois les cases, les équipes et les paires d'adversaires demande trois
    regroupements. Chaque coup est donc émis trois fois avec une clé différente, puis
    tout est réuni par zone : ni jointure, ni tableau rapatrié sur le driver.
    Avec `fin`, seule cette fenêtre est calculée.
    """
    reprise = F.col("ancienne").isNotNull() & (F.col("ancienne") != F.col("equipe"))
    recent, dernier = F.col("fin") - fenetre // 3, F.col("fin") - fenetre // 6
    entier = lambda c: c.cast("int")
    if fin is None:
        premier = F.floor(F.col("ts") / pas) * pas
        dates = coups.withColumn("fin", F.explode(F.sequence(premier + pas, premier + fenetre, F.lit(pas))))
    else:
        dates = coups.where((F.col("ts") >= fin - fenetre) & (F.col("ts") < fin)).withColumn("fin", F.lit(fin).cast("long"))
    base = (
        dates.withColumn("c", entier(reprise))
        .groupBy(*ZONE, "fin", "x", "y", "equipe", "ancienne")
        .agg(F.count("*").alias("n"),
             F.sum(entier(F.col("ts") >= recent)).alias("n10"),
             F.sum(entier(F.col("ts") >= dernier)).alias("n5"),
             F.sum("c").alias("c"),
             F.sum(F.col("c") * entier(F.col("ts") >= recent)).alias("c10"),
             F.sum(F.col("c") * entier(F.col("ts") >= dernier)).alias("c5"),
             F.sum(F.col("c") * F.coalesce(entier(F.col("perdue_ts") >= F.col("fin") - fenetre), F.lit(0))).alias("retours"),
             F.max(F.when(F.col("c") == 1, F.col("ts"))).alias("reprise_ts"))
    )
    a, b = F.col("equipe"), F.col("ancienne")
    cle = lambda genre, k1, k2: F.struct(F.lit(genre).alias("genre"), k1.cast("int").alias("k1"), k2.cast("int").alias("k2"))
    triple = base.withColumn("cle", F.explode(F.when(F.col("c") > 0, F.array(
        cle(0, F.col("x"), F.col("y")), cle(1, a, F.lit(0)), cle(2, F.least(a, b), F.greatest(a, b)))).otherwise(F.array(
        cle(0, F.col("x"), F.col("y")), cle(1, a, F.lit(0))))))
    groupes = triple.groupBy(*ZONE, "fin", "cle.genre", "cle.k1", "cle.k2").agg(
        *(F.sum(k).alias(k) for k in ("n", "n10", "n5", "c", "c10", "c5", "retours")),
        F.max("reprise_ts").alias("reprise_ts"),
        F.sum(F.when(a < b, F.col("c")).otherwise(0)).alias("aller"),
        F.sum(F.when(a > b, F.col("c")).otherwise(0)).alias("retour"))
    par = lambda genre, valeur: F.when(F.col("genre") == genre, valeur)
    somme = lambda k: F.sum(par(1, F.col(k)))
    brut = groupes.groupBy(*ZONE, "fin").agg(
        somme("n").alias("coups_30s"), somme("n10").alias("coups_10s"), somme("n5").alias("coups_5s"),
        somme("c").alias("reprises_30s"), somme("c10").alias("reprises_10s"), somme("c5").alias("reprises_5s"),
        F.coalesce(F.sum(par(2, F.least("aller", "retour"))), F.lit(0)).alias("reciproques"),
        F.coalesce(F.max(par(2, F.greatest("aller", "retour"))), F.lit(0)).alias("flux_dominant"),
        F.count(par(0, F.lit(1))).alias("cases_jouees"),
        F.sum(par(0, entier(F.col("c") > 0))).alias("cases_reprises"),
        somme("retours").alias("retours_ancien_proprietaire"),
        F.max(par(0, F.col("n"))).alias("coups_max_par_case"),
        F.count(par(1, F.lit(1))).alias("equipes"),
        F.max(par(1, F.col("n"))).alias("_dominante"),
        F.max("reprise_ts").alias("_reprise_ts"))
    return (brut
            .withColumn("part_equipe_dominante", F.col("_dominante") / F.col("coups_30s"))
            .withColumn("part_reprises", F.col("reprises_30s") / F.col("coups_30s"))
            # Calme exprimé en trentièmes de fenêtre : des secondes pour une fenêtre de 30 s.
            .withColumn("calme_depuis_reprise_s", F.coalesce(F.least(
                F.lit(30.0), (F.col("fin") - F.col("_reprise_ts")) * 30 / fenetre), F.lit(30.0)))
            .drop("_dominante", "_reprise_ts"))


def etiquettes(brut: DataFrame, pas=5_000, horizon=15_000, seuil=2) -> DataFrame:
    """Étiquette : C se déclenche-t-elle dans l'horizon ? Les zones déjà en duel sont exclues."""
    avenir = Window.partitionBy(*ZONE).orderBy("fin").rangeBetween(pas, horizon)
    alerte = F.col("reciproques") >= seuil
    return (brut.withColumn("duel", F.coalesce(F.max(alerte.cast("int")).over(avenir), F.lit(0)).cast("double"))
            .where(~alerte))


def normaliser(brut: DataFrame) -> DataFrame:
    """log1p(v) / log1p(référence), borné à 2 : même échelle que les nœuds fédérés."""
    return brut.select(*[c for c in brut.columns if c not in ECHELLES], *(
        F.least(F.lit(2.0), F.log1p(F.col(k).cast("double")) / F.lit(log1p(ref))).alias(k)
        for k, ref in ECHELLES.items()))
