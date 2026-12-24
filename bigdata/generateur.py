"""Coups synthétiques produits en parallèle par les exécuteurs Spark.

Deux sources de comportement déjà présentes dans le projet :
  bataille     le scénario « Conquête » du jeu (api/game.py), 60 s à 120-300 coups/s ;
  laboratoire  100 épisodes indépendants par partie (spark/familles.py).
Une partie ne dépend que de son numéro et de la graine : le résultat est identique
quel que soit le nombre de cœurs.
"""
import random

from familles import FAMILIES, NOISE, START, episode
from game import TEAMS, simulation

SCHEMA = "ts LONG, partie STRING, joueur STRING, x INT, y INT, equipe STRING, seq INT"
SECONDES, ECART = 60, 60_000      # une partie commence chaque minute


def bataille(numero, graine):
    rng = random.Random(f"{graine}-bataille-{numero}")
    debit, debut = rng.randint(120, 300), START + numero * ECART
    for i, a in zip(range(debit * SECONDES), simulation("battle", rng.randrange(1 << 30))):
        yield debut + i * 1000 // debit, f"b{numero:06}", a["player_id"], a["x"], a["y"], a["team"], i


def laboratoire(numero, graine, bruit="calibration"):
    rng = random.Random(f"{graine}-laboratoire-{numero}")
    noms = list(FAMILIES)
    for zone in range(100):
        debut, coups = START + numero * ECART + rng.randrange(30_000), episode(rng, rng.choice(noms), NOISE[bruit])["moves"]
        for i, (t, case, equipe, *_) in enumerate(coups):
            yield (debut + t, f"l{numero:06}", f"Banc-{rng.randrange(32):02}",
                   10 * (zone % 10) + case % 10, 10 * (zone // 10) + case // 10, equipe, 1000 * zone + i)


def essai(nom, nombre=1200, graine=2026):
    """Les épisodes de test de federation/experience.py, à l'identique, sous forme de coups."""
    rng, noms = random.Random(f"{graine}-federation-{nom}"), list(FAMILIES)
    for i in range(nombre):
        coups = episode(rng, rng.choices(noms, [1] * len(noms))[0], NOISE[nom])["moves"]
        debut = START + rng.randrange(30_000)
        for j, (t, case, equipe, *_) in enumerate(coups):
            yield debut + t, f"{nom}-{i}", "Banc", case % 10, case // 10, equipe, j


def parties(spark, nombre, graine, tranches):
    """Parties paires : batailles. Parties impaires : laboratoire."""
    def produire(numeros):
        for n in numeros:
            yield from (laboratoire if n % 2 else bataille)(n, graine)
    return spark.createDataFrame(spark.sparkContext.parallelize(range(nombre), tranches).mapPartitions(produire), SCHEMA)
