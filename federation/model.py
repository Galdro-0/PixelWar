"""Petit réseau de neurones en NumPy et agrégation FedAvg.

16 variables → 12 neurones tanh → 1 probabilité, soit 217 paramètres. Tout tient
dans une page pour pouvoir être expliqué : propagation, gradient, moyenne pondérée
des poids, élan du serveur. Seul le vecteur de poids aplati circule dans Kafka.
"""
import base64

import numpy as np

from features import FEATURES

INPUTS, HIDDEN = len(FEATURES), 12
SIZE = INPUTS * HIDDEN + HIDDEN + HIDDEN + 1
THRESHOLDS = np.round(np.arange(0.05, 1.0, 0.05), 2)


def init(seed=0):
    rng = np.random.default_rng(seed)
    w = np.zeros(SIZE)
    w[:INPUTS * HIDDEN] = rng.normal(0, 1 / np.sqrt(INPUTS), INPUTS * HIDDEN)
    w[INPUTS * HIDDEN + HIDDEN:-1] = rng.normal(0, 1 / np.sqrt(HIDDEN), HIDDEN)
    return w


def split(w):
    """Vues sur le vecteur aplati : poids et biais des deux couches."""
    a = INPUTS * HIDDEN
    return w[:a].reshape(INPUTS, HIDDEN), w[a:a + HIDDEN], w[a + HIDDEN:-1], w[-1:]


def predict(w, x):
    w1, b1, w2, b2 = split(w)
    logits = np.tanh(np.atleast_2d(x) @ w1 + b1) @ w2 + b2
    return 1 / (1 + np.exp(-np.clip(logits, -30, 30)))


def loss(w, x, y):
    p = np.clip(predict(w, x), 1e-7, 1 - 1e-7)
    return float(-np.mean(y * np.log(p) + (1 - y) * np.log(1 - p)))


def gradient(w, x, y, decay):
    w1, b1, w2, b2 = split(w)
    hidden = np.tanh(x @ w1 + b1)
    p = 1 / (1 + np.exp(-np.clip(hidden @ w2 + b2, -30, 30)))
    error = (p - y) / len(y)                       # dérivée de l'entropie croisée
    back = np.outer(error, w2) * (1 - hidden ** 2)
    grad = np.concatenate([(x.T @ back).ravel(), back.sum(0), hidden.T @ error, [error.sum()]])
    return grad + decay * w


def train(w, x, y, epochs=2, rate=0.3, batch=64, decay=1e-4, seed=0, adam=False):
    """Descente de gradient par mini-lots à partir des poids reçus.

    Les nœuds utilisent la version simple. Adam repart de moments nuls à chaque
    tour : ses premiers pas, normalisés, font diverger les nœuds entre eux.
    Il est réservé aux modèles entraînés d'une traite (centralisé, isolés).
    """
    rng = np.random.default_rng(seed)
    w, m, v, step = w.copy(), np.zeros(SIZE), np.zeros(SIZE), 0
    for _ in range(epochs):
        order = rng.permutation(len(y))
        for i in range(0, len(y), batch):
            rows, step = order[i:i + batch], step + 1
            g = gradient(w, x[rows], y[rows], decay)
            if adam:
                m, v = 0.9 * m + 0.1 * g, 0.999 * v + 0.001 * g * g
                g = (m / (1 - 0.9 ** step)) / (np.sqrt(v / (1 - 0.999 ** step)) + 1e-8)
            w -= rate * g
    return w


def fedavg(updates):
    """Moyenne des poids, pondérée par le nombre d'exemples (McMahan et al., 2017)."""
    total = sum(n for _, n in updates)
    return sum(np.asarray(w) * (n / total) for w, n in updates)


def server_step(w, velocity, updates, momentum):
    """FedAvgM : la moyenne donne une direction, l'élan amortit les tours contradictoires."""
    velocity = momentum * velocity + (fedavg(updates) - w)
    return w + velocity, velocity


def counts(p, y):
    """(VP, FP, FN) pour chaque seuil : le seul bilan d'erreurs qui quitte un nœud."""
    hit, y = p[:, None] >= THRESHOLDS, y[:, None] > 0
    return np.stack([(hit & y).sum(0), (hit & ~y).sum(0), (~hit & y).sum(0)], axis=1)


def f1(tp, fp, fn):
    return 2 * tp / (2 * tp + fp + fn) if tp else 0.0


def best_threshold(table):
    """Seuil de meilleur F1 à partir des comptes additionnés de tous les nœuds."""
    scores = [f1(*row) for row in table]
    return float(THRESHOLDS[int(np.argmax(scores))])


def average_precision(p, y):
    """Aire sous la courbe précision-rappel, scores égaux regroupés."""
    order = np.argsort(-p, kind="stable")
    p, y = p[order], np.asarray(y)[order]
    last = np.r_[p[1:] != p[:-1], True]
    tp = np.cumsum(y)[last]
    seen = (np.arange(len(y)) + 1)[last]
    if not len(y) or tp[-1] == 0:
        return 0.0
    return float(np.sum(np.diff(np.r_[0, tp]) * tp / seen) / tp[-1])


def pack(w):
    """Poids en 32 bits, encodés en base64 : 1 160 caractères pour 217 paramètres."""
    return base64.b64encode(np.asarray(w, dtype="<f4").tobytes()).decode()


def unpack(text):
    w = np.frombuffer(base64.b64decode(text), dtype="<f4").astype(float)
    if w.shape != (SIZE,) or not np.isfinite(w).all():
        raise ValueError("Poids invalides")
    return w
