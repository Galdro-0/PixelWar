"""Règles et scénarios. Ce module se teste sans Kafka ni PostgreSQL."""

from dataclasses import dataclass
from math import hypot, sin
from random import Random

TEAMS = ("blue", "red", "green", "yellow")
SYMBOLS = {team: str(i + 1) for i, team in enumerate(TEAMS)}


def resolve(action, previous_team, version):
    if previous_team is None:
        outcome = "first_claim"
    elif previous_team == action["team"]:
        outcome = "same_team"
    else:
        outcome = "capture"
    return {**action, "outcome": outcome, "previous_team": previous_team, "pixel_version": version + 1}


def duel():
    """80 coups par zone. Le premier passage remplit les 10 cases du duel."""
    for i in range(80):
        yield 20 + i % 10, 20 + i // 10, "blue"
        yield 70 + i % 10, 24, ("blue", "red")[(i // 10) % 2]


def conquest():
    """Piège pour les méthodes A et B : 80 coups et au moins 50 % de reprises
    dans deux zones. En (2, 2), les Rouges conquièrent une seule fois les 40 cases
    bleues. En (7, 2), le duel témoin alterne. Seul le duel est réciproque."""
    for i in range(80):
        yield 20 + i % 10, 20 + (i % 40) // 10, "blue" if i < 40 else "red"
        yield 70 + i % 10, 24, ("blue", "red")[(i // 10) % 2]


# Zones réservées par les scénarios témoins pendant leur exécution.
RESERVED = {"duel": ((2, 2), (7, 2)), "conquest": ((2, 2), (7, 2))}


def load(seed):
    rng = Random(seed)
    while True:
        yield rng.randrange(100), rng.randrange(100), rng.choice(TEAMS)


def challenge(seed):
    """Les trois autres équipes se relaient dans la zone centrale (4, 4)."""
    if not 0 <= seed < len(TEAMS):
        raise ValueError("Équipe inconnue")
    opponents = [team for i, team in enumerate(TEAMS) if i != seed]
    # Même difficulté pour chaque couleur. Les positions restent reproductibles.
    rng = Random(42)
    while True:
        for team in opponents:
            yield rng.randrange(40, 50), rng.randrange(40, 50), team


# Quatre blasons en réserve. Le terrain libre forme les dessins.
BADGES = (
    ("....##.", "...##..", "..##...", ".#####.", "...##..", "..##...", ".##...."),
    (".##.##.", "#######", "#######", "#######", ".#####.", "..###..", "...#..."),
    ("...#...", "..###..", ".#####.", "...#...", "..###..", ".#####.", "...#..."),
    ("...#...", "..#.#..", ".#.#.#.", "#.###.#", ".#.#.#.", "..#.#..", "...#..."),
)
BASES = ((24, 24), (74, 24), (24, 74), (74, 74))


@dataclass
class Terrain:
    growth: list
    front: list


def terrain(seed):
    """Classer les cases par distance à leur base, en faisant onduler les bords."""
    rng = Random(seed)
    growth, front = [], []
    for y in range(100):
        for x in range(100):
            dx = x - 49 + 5 * sin(y / 6) + 2 * sin(y / 2) + rng.uniform(-2, 2)
            dy = y - 49 + 4 * sin(x / 5) + 3 * sin(x / 3) + rng.uniform(-2, 2)
            team = int(dx > 0) + 2 * int(dy > 0)
            cx, cy = BASES[team]
            bx, by = (x - cx + 7) // 2, (y - cy + 7) // 2
            if 0 <= bx < 7 and 0 <= by < 7 and BADGES[team][by][bx] == "#":
                continue
            dist = hypot(x - cx, y - cy)
            if min(abs(dx), abs(dy)) < 3:
                rival = team ^ (1 if abs(dx) < abs(dy) else 2)
                front.append((x, y, (TEAMS[team], TEAMS[rival])))
            if min(x, 99-x, y, 99-y) < 2 or (dist > 12 and rng.random() < 0.06):
                continue
            radius = dist + rng.gauss(0, 2.6) + 3 * sin(x / 4 + y / 5)
            growth.append((radius, x, y, TEAMS[team]))
    growth.sort()
    return Terrain(growth, front)


def battle(seed):
    rng = Random(seed)
    arena = terrain(seed)
    for i, (_, x, y, team) in enumerate(arena.growth):
        yield x, y, team
        if i > 1500 and i % 9 == 0:
            fx, fy, rivals = rng.choice(arena.front)
            yield fx, fy, rng.choice(rivals)
    # Les frontières continuent de bouger une fois l'expansion terminée.
    while True:
        x, y, rivals = rng.choice(arena.front)
        yield x, y, rng.choice(rivals)


def simulation(scenario, seed):
    witness = {"duel": duel, "conquest": conquest}.get(scenario)
    moves = witness() if witness else {
        "challenge": challenge, "battle": battle, "load": load
    }[scenario](seed)
    rng = Random(seed)
    for x, y, team in moves:
        player = f"Bot-{team}" if scenario == "challenge" else f"Bot-{team[0]}{rng.randrange(1, 33):02}"
        yield {"player_id": player, "team": team, "x": x, "y": y}
