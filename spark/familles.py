"""Générateur d'épisodes étiquetés, partagé par le banc d'essai et l'apprentissage fédéré.

Chaque famille est étiquetée AVANT la génération (duel ou non). Seule la
bibliothèque standard est utilisée : benchmark.py y ajoute Spark et
federation/experience.py y ajoute NumPy.
"""
import json
import math
import random

TEAMS = ("blue", "red", "green", "yellow")  # même ordre que api/game.py
START = 1_700_000_000_000  # multiple de 5 000 ms, dans le passé (filtre anti-futur)
NOISE = {"calibration": (0, 6), "test": (0, 6), "stress": (6, 15)}


# --------------------------------------------------------------------------- familles
def passes(cells, order):
    return [(cell, team) for team in order for cell in cells]


def interleave(*sequences):
    """Mélange plusieurs séquences en conservant l'ordre interne de chacune."""
    tagged = [(i / len(s), k, i, m) for k, s in enumerate(sequences) for i, m in enumerate(s) if s]
    return [m for *_, m in sorted(tagged)]


def dessin(rng):
    team = rng.choice(TEAMS)
    return [(c, team) for c in rng.sample(range(100), rng.randint(15, 100))], rng.uniform(5, 28)


def retouche(rng):
    team = rng.choice(TEAMS)
    cells = rng.sample(range(100), rng.randint(5, 20))
    return passes(cells, [team] * rng.randint(2, 6)), rng.uniform(5, 28)


def voisins(rng):
    a, b = rng.sample(TEAMS, 2)
    n1, n2 = rng.randint(10, 45), rng.randint(10, 45)
    cells = rng.sample(range(100), n1 + n2)
    return interleave([(c, a) for c in cells[:n1]], [(c, b) for c in cells[n1:]]), rng.uniform(5, 28)


def conquete(rng):
    a, b = rng.sample(TEAMS, 2)
    return passes(rng.sample(range(100), rng.randint(10, 50)), [a, b]), rng.uniform(5, 28)


def relais(rng):
    """Trois conquêtes successives sans retour : beaucoup de reprises, aucun échange."""
    return passes(rng.sample(range(100), rng.randint(8, 30)), rng.sample(TEAMS, 3)), rng.uniform(8, 28)


def disperse(rng):
    return [(rng.randrange(100), rng.choice(TEAMS)) for _ in range(rng.randint(5, 40))], rng.uniform(5, 28)


def duel(rng):
    a, b = rng.sample(TEAMS, 2)
    cells = rng.sample(range(100), rng.randint(5, 15))
    return passes(cells, [(a, b)[i % 2] for i in range(rng.randint(3, 8))]), rng.uniform(8, 28)


def duel_lent(rng):
    a, b = rng.sample(TEAMS, 2)
    cells = rng.sample(range(100), rng.randint(2, 5))
    return passes(cells, [(a, b)[i % 2] for i in range(rng.randint(3, 5))]), rng.uniform(15, 28)


def duel_dessin(rng):
    a, b = rng.sample(TEAMS, 2)
    w, n = rng.randint(5, 10), rng.randint(20, 60)
    cells = rng.sample(range(100), w + n)
    fight = passes(cells[:w], [(a, b)[i % 2] for i in range(rng.randint(3, 5))])
    return interleave(fight, [(c, rng.choice((a, b))) for c in cells[w:]]), rng.uniform(10, 28)


def melee(rng):
    """Trois équipes ; chaque passage revient à une équipe différente de la précédente."""
    trio = rng.sample(TEAMS, 3)
    order = [rng.choice(trio)]
    for _ in range(rng.randint(3, 7) - 1):
        order.append(rng.choice([t for t in trio if t != order[-1]]))
    return passes(rng.sample(range(100), rng.randint(5, 15)), order), rng.uniform(8, 28)


def duel_etale(rng):
    """Duel plus long que la fenêtre de 30 s : limite connue des fenêtres glissantes."""
    a, b = rng.sample(TEAMS, 2)
    cells = rng.sample(range(100), rng.randint(3, 8))
    return passes(cells, [(a, b)[i % 2] for i in range(rng.randint(4, 6))]), rng.uniform(60, 120)


FAMILIES = {
    "dessin": (False, dessin), "retouche": (False, retouche), "voisins": (False, voisins),
    "conquete": (False, conquete), "relais": (False, relais), "disperse": (False, disperse),
    "duel": (True, duel), "duel_lent": (True, duel_lent), "duel_dessin": (True, duel_dessin),
    "melee": (True, melee), "duel_etale": (True, duel_etale),
}


def poisson(rng, lam):
    limit, k, p = math.exp(-lam), 0, 1.0
    while True:
        p *= rng.random()
        if p <= limit:
            return k
        k += 1


def episode(rng, family, noise_range):
    """Coups horodatés d'une zone, bruit compris, arbitrés case par case."""
    label, make = FAMILIES[family]
    sequence, seconds = make(rng)
    duration = int(seconds * 1000)
    step = duration / len(sequence)
    timed = [(int(i * step + rng.uniform(0, step)), 0, cell, team) for i, (cell, team) in enumerate(sequence)]
    noise = poisson(rng, rng.uniform(*noise_range))
    timed += [(rng.randrange(duration), 1, rng.randrange(100), rng.choice(TEAMS)) for _ in range(noise)]
    owners, moves = {}, []
    for t, _, cell, team in sorted(timed):
        prev = owners.get(cell)
        outcome = "first_claim" if prev is None else "same_team" if prev == team else "capture"
        owners[cell] = team
        moves.append((t, cell, team, prev, outcome))
    return {"family": family, "label": label, "duration_s": round(seconds, 1),
            "noise": noise, "moves": moves}


def generate(split, matches, seed):
    rng = random.Random(f"{seed}-{split}")
    names = list(FAMILIES)
    cases, lines = [], []
    for m in range(matches):
        match_id = f"{split}-{m:02}"
        for zone in range(100):
            zx, zy = zone % 10, zone // 10
            case = episode(rng, names[(m * 100 + zone) % len(names)], NOISE[split])
            start = START + rng.randrange(30_000)
            case.update(split=split, match_id=match_id, zx=zx, zy=zy, start=start, events=len(case["moves"]))
            for i, (t, cell, team, prev, outcome) in enumerate(case.pop("moves")):
                lines.append(json.dumps({
                    "event_id": f"{zone}-{i}", "match_id": match_id, "player_id": "Banc",
                    "team": team, "previous_team": prev, "outcome": outcome,
                    "x": 10 * zx + cell % 10, "y": 10 * zy + cell // 10, "ts": start + t,
                }, separators=(",", ":")))
            cases.append(case)
    return cases, lines
