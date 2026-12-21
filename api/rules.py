"""Les trois détecteurs comparés par PixelWar et l'ordre des flux de reprises.

Les seuils A et B sont ceux du cahier des charges. Le seuil C a été choisi sur
la partie « calibration » du banc d'essai (spark/benchmark.py), puis figé avant
la mesure sur la partie « test ». Le contrôle hors ligne vérifie cette égalité.
"""
from game import TEAMS

# Douze flux orientés, dans le même ordre que spark/stream.py :
# (équipe qui reprend la case, équipe qui la détenait).
FLOWS = tuple((team, prev) for team in TEAMS for prev in TEAMS if team != prev)
PAIRS = tuple((a, b) for i, a in enumerate(TEAMS) for b in TEAMS[i + 1:])

RULES = {
    "A": {"name": "Volume seul", "min_actions": 40,
          "text": "Au moins 40 coups dans la zone sur 30 s."},
    "B": {"name": "Volume et reprises", "min_actions": 40, "min_rate": 0.5,
          "text": "Au moins 40 coups et 50 % de reprises."},
    "C": {"name": "Reprises réciproques", "min_reciprocal": 2,
          "text": "Au moins 2 reprises réciproques dans la zone sur 30 s, toutes paires confondues."},
}


def decide(actions, captures, reciprocal):
    """Décision des trois méthodes pour une zone et une fenêtre."""
    a, b, c = RULES["A"], RULES["B"], RULES["C"]
    return {
        "A": actions >= a["min_actions"],
        "B": actions >= b["min_actions"] and captures >= b["min_rate"] * actions,
        "C": reciprocal >= c["min_reciprocal"],
    }


def reciprocal(flows):
    """Somme, sur les six paires d'équipes, du plus petit des deux sens."""
    if not flows:
        return 0
    flow = dict(zip(FLOWS, flows))
    return sum(min(flow[a, b], flow[b, a]) for a, b in PAIRS)


def rivals(flows):
    """Paire la plus engagée dans des reprises croisées, ou None."""
    if not flows:
        return None
    flow = dict(zip(FLOWS, flows))
    # À égalité, garder la première paire dans l'ordre des équipes, comme l'interface.
    scores = ((min(flow[a, b], flow[b, a]), a, b) for a, b in PAIRS)
    score, a, b = max(scores, key=lambda item: item[0])
    if not score:
        return None
    return {"teams": [a, b], "a_from_b": flow[a, b], "b_from_a": flow[b, a], "reciprocal": score}
