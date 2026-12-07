"""Find the four players' clothing colours without any manual step (ADR 0006).

All clean detections of the match (well inside the court, alone, confident) are grouped by
colour. Players move all over the court; spectators, referees and passers-by stay in one place,
so the four groups with the widest spatial spread are the four players.
"""

from __future__ import annotations

import numpy as np

from padel.players.appearance import Look, mean_look
from padel.players.identity import PLAYER_IDS, Candidate

CLUSTERS = 6
MIN_CLEAN = 200
MIN_SHARE = 0.03  # a group needs this share of the clean detections
MIN_SPREAD_M = 0.8
ISOLATION_M = 1.5
MIN_SCORE = 0.6
ITERATIONS = 25


def clean_candidates(per_sample: list[list[Candidate]]) -> list[Candidate]:
    """Confident, isolated candidates inside the court with a colour descriptor."""
    clean: list[Candidate] = []
    for cands in per_sample:
        for c in cands:
            if c.look is None or c.score < MIN_SCORE or not (0 <= c.x <= 10 and 0 <= c.y <= 20):
                continue
            if any(o is not c and np.hypot(o.x - c.x, o.y - c.y) < ISOLATION_M for o in cands):
                continue
            clean.append(c)
    return clean


def _kmeans(data: np.ndarray, k: int, rng: np.random.Generator) -> np.ndarray:
    """k-means with k-means++ start; returns the group index of every row."""
    centres = [data[rng.integers(len(data))]]
    for _ in range(k - 1):
        d2 = np.min([((data - c) ** 2).sum(axis=1) for c in centres], axis=0)
        total = d2.sum()
        if total <= 0:
            break
        centres.append(data[rng.choice(len(data), p=d2 / total)])
    centre = np.asarray(centres)
    labels = np.zeros(len(data), dtype=int)
    for _ in range(ITERATIONS):
        labels = ((data[:, None, :] - centre[None]) ** 2).sum(axis=2).argmin(axis=1)
        for j in range(len(centre)):
            members = data[labels == j]
            if len(members):
                centre[j] = members.mean(axis=0)
    return labels


def build_look_models(per_sample: list[list[Candidate]], seed: int = 0) -> dict[str, Look] | None:
    """The colour model of J1-J4, or ``None`` if four moving groups cannot be found."""
    clean = clean_candidates(per_sample)
    if len(clean) < MIN_CLEAN:
        return None
    looks = np.sqrt(np.asarray([c.look for c in clean], dtype=np.float64))  # Hellinger space
    labels = _kmeans(looks, CLUSTERS, np.random.default_rng(seed))
    groups = []
    for j in range(CLUSTERS):
        members = [c for c, lab in zip(clean, labels, strict=True) if lab == j]
        if len(members) < MIN_SHARE * len(clean):
            continue
        xs = np.asarray([m.x for m in members])
        ys = np.asarray([m.y for m in members])
        spread = float(np.hypot(xs.std(), ys.std()))
        if spread < MIN_SPREAD_M:
            continue
        groups.append((spread, members))
    if len(groups) < len(PLAYER_IDS):
        return None
    groups = sorted(groups, key=lambda g: -g[0])[: len(PLAYER_IDS)]
    # Name them by where they first appear: near-left, near-right, far-left, far-right.
    firsts = []
    for _, members in groups:
        head = members[: max(len(members) // 10, 5)]
        firsts.append((float(np.mean([m.x for m in head])), float(np.mean([m.y for m in head]))))
    order = sorted(range(len(groups)), key=lambda i: (firsts[i][1] >= 10, firsts[i][0]))
    models: dict[str, Look] = {}
    for pid, i in zip(PLAYER_IDS, order, strict=True):
        models[pid] = mean_look([m.look for m in groups[i][1] if m.look is not None])
    return models
