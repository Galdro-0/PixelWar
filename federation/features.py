"""Du journal des coups d'une zone aux exemples d'apprentissage.

Question posée au modèle, à une fin de fenêtre t (multiple de 5 s) : la méthode C
signalera-t-elle cette zone dans les 15 prochaines secondes, alors qu'elle ne la
signale pas encore ? Les variables n'utilisent que les coups de [t − 30 s, t[.
Les fenêtres et le score de réciprocité sont ceux de Spark (spark/stream.py).
"""
from bisect import bisect_left
from collections import defaultdict
from math import log1p

from rules import FLOWS, RULES, TEAMS, reciprocal

STEP, WINDOW, HORIZON = 5_000, 30_000, 15_000
THRESHOLD = RULES["C"]["min_reciprocal"]
FLOW_INDEX = {pair: i for i, pair in enumerate(FLOWS)}

# Nom et valeur de référence de chaque variable. log1p(v) / log1p(référence)
# borne l'échelle sans calculer de moyenne globale, qui supposerait de réunir
# les données des nœuds.
SCALES = {
    "coups_30s": 100, "coups_10s": 50, "coups_5s": 25,
    "reprises_30s": 50, "reprises_10s": 25, "reprises_5s": 12,
    "reciproques": 1, "flux_dominant": 50,
    "cases_jouees": 100, "cases_reprises": 25, "retours_ancien_proprietaire": 5,
    "coups_max_par_case": 8, "equipes": 4, "part_equipe_dominante": 1,
    "part_reprises": 1, "calme_depuis_reprise_s": 30,
}
FEATURES = tuple(SCALES)
_LOGS = tuple(log1p(v) for v in SCALES.values())


def compact(event):
    """Champs utiles d'un coup de pixel.resolved : (ts, case, équipe, ancien propriétaire)."""
    return event["ts"], event["y"] % 10 * 10 + event["x"] % 10, event["team"], event.get("previous_team")


def window(events, end, span=WINDOW):
    """Coups de [end − span, end[ dans une liste triée par horodatage."""
    return events[bisect_left(events, (end - span,)):bisect_left(events, (end,))]


def mutual(events):
    """Score de la méthode C pour les coups d'une fenêtre, et flux orientés."""
    flows = [0] * len(FLOWS)
    for _, _, team, prev in events:
        if prev is not None and prev != team:
            flows[FLOW_INDEX[team, prev]] += 1
    return reciprocal(flows), flows


def vector(events, end):
    """Les seize variables d'une fenêtre [end − 30 s, end[ non vide, entre 0 et 1 environ."""
    score, flows = mutual(events)
    since10, since5 = end - 10_000, end - 5_000
    n10 = n5 = c10 = c5 = returns = last_capture = 0
    teams, cells, former = defaultdict(int), defaultdict(int), defaultdict(set)
    for ts, cell, team, prev in events:
        teams[team] += 1
        cells[cell] += 1
        capture = prev is not None and prev != team
        n10 += ts >= since10
        n5 += ts >= since5
        if capture:
            c10 += ts >= since10
            c5 += ts >= since5
            last_capture = ts
            returns += team in former[cell]
            former[cell].add(prev)
    captures = sum(flows)
    raw = (
        len(events), n10, n5, captures, c10, c5, score, max(flows),
        len(cells), len(former), returns, max(cells.values()), len(teams),
        max(teams.values()) / len(events), captures / len(events),
        min(30, (end - last_capture) / 1000) if captures else 30,
    )
    return [min(2.0, log1p(v) / scale) for v, scale in zip(raw, _LOGS)]


def alert(events, end):
    """Décision de la méthode C à la fin de fenêtre `end`."""
    return mutual(window(events, end))[0] >= THRESHOLD


def label(events, end):
    """Vrai si la méthode C se déclenche sur l'une des trois fenêtres suivantes."""
    return any(alert(events, end + d) for d in range(STEP, HORIZON + 1, STEP))


def samples(events):
    """Exemples (t, variables, étiquette) d'une zone dont l'activité est terminée.

    Les fenêtres où C est déjà déclenchée sont exclues : il n'y a plus rien à
    anticiper, et les garder gonflerait artificiellement les scores.
    """
    if not events:
        return
    first = (events[0][0] // STEP + 1) * STEP
    last = events[-1][0] + WINDOW
    flags = {end: alert(events, end) for end in range(first, last + HORIZON + STEP, STEP)}
    for end in range(first, last + 1, STEP):
        current = window(events, end)
        if current and not flags[end]:
            yield end, vector(current, end), any(
                flags.get(end + d, False) for d in range(STEP, HORIZON + 1, STEP))


assert set(TEAMS) == {team for pair in FLOWS for team in pair}
