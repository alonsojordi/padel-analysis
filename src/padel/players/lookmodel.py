"""Find the four players' clothing colours without any manual step (ADR 0006).

All clean detections of the match (well inside the court, alone, confident) are grouped by
colour. Players move all over the court; spectators, referees and passers-by stay in one place,
so the four groups with the widest spatial spread are the four players.
"""

from __future__ import annotations

from itertools import combinations

import numpy as np

from padel.players.appearance import Look, distance, mean_look
from padel.players.identity import PLAYER_IDS, Candidate

CLUSTERS = 6
MIN_CLEAN = 200
MIN_SHARE = 0.03  # a group needs this share of the clean detections
MIN_SPREAD_M = 0.8
ISOLATION_M = 1.5
MIN_SCORE = 0.6
ITERATIONS = 25


Entry = tuple[int, Candidate]  # (sample index, candidate)
BIG_BOX = 0.0  # "big" = box height of at least this share of the 90th percentile (0 = all)
ENSEMBLE = 1.0  # 1: try many groupings and keep the best separated one (ADR 0006)
THRESHOLDS = (0.0, 0.2, 0.3, 0.4, 0.5)
STARTS = 8
PAIR_NAMING = 0.0  # 1: name by pair of first appearance when arrivals differ; 0: by position


def clean_candidates(per_sample: list[list[Candidate]]) -> list[Entry]:
    """Confident, isolated candidates inside the court with a colour descriptor."""
    clean: list[Entry] = []
    for idx, cands in enumerate(per_sample):
        for c in cands:
            if c.look is None or c.score < MIN_SCORE or not (0 <= c.x <= 10 and 0 <= c.y <= 20):
                continue
            if any(o is not c and np.hypot(o.x - c.x, o.y - c.y) < ISOLATION_M for o in cands):
                continue
            clean.append((idx, c))
    return clean


def big_entries(entries: list[Entry], share: float | None = None) -> list[Entry]:
    """Entries whose box is large (near the camera): their colours are the most reliable."""
    if not entries:
        return []
    heights = np.asarray([c.box[3] - c.box[1] for _, c in entries])
    limit = (BIG_BOX if share is None else share) * float(np.percentile(heights, 90))
    return [e for e, h in zip(entries, heights, strict=True) if h >= limit]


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


def _models_from(entries: list[Entry], seed: int) -> tuple[dict[str, Look], float] | None:
    """Group the entries by colour and keep the four widest-moving groups.

    Returns the models and a quality: share of entries in the four groups times the smallest
    colour distance between two of them (high = four clearly different, well covered players).
    """
    if len(entries) < MIN_CLEAN:
        return None
    looks = np.sqrt(np.asarray([c.look for _, c in entries], dtype=np.float64))  # Hellinger
    labels = _kmeans(looks, CLUSTERS, np.random.default_rng(seed))
    groups = []
    for j in range(CLUSTERS):
        members = [e for e, lab in zip(entries, labels, strict=True) if lab == j]
        if len(members) < MIN_SHARE * len(entries):
            continue
        xs = np.asarray([m.x for _, m in members])
        ys = np.asarray([m.y for _, m in members])
        spread = float(np.hypot(xs.std(), ys.std()))
        if spread < MIN_SPREAD_M:
            continue
        groups.append((spread, members))
    if len(groups) < len(PLAYER_IDS):
        return None
    groups = sorted(groups, key=lambda g: -g[0])[: len(PLAYER_IDS)]
    # Name by pair structure. If all four are on court from the start, J1/J2 are the near
    # pair; if they arrive at different times (side change, late arrivals), the pair that
    # appears first is J1/J2. Inside a pair, left (smaller x) first.
    firsts = []
    for _, members in groups:
        head = members[: max(len(members) // 10, 5)]
        firsts.append(
            (
                float(np.mean([i for i, _ in head])),
                float(np.mean([m.x for _, m in head])),
                float(np.mean([m.y for _, m in head])),
            )
        )
    span = max(f[0] for f in firsts) - min(f[0] for f in firsts)
    if not PAIR_NAMING or span < 0.05 * (max(i for i, _ in entries) + 1):
        order = sorted(range(len(groups)), key=lambda i: (firsts[i][2] >= 10, firsts[i][1]))
    else:
        by_time = sorted(range(len(groups)), key=lambda i: firsts[i][0])
        order = sorted(by_time[:2], key=lambda i: firsts[i][1]) + sorted(
            by_time[2:], key=lambda i: firsts[i][1]
        )
    models: dict[str, Look] = {}
    for pid, i in zip(PLAYER_IDS, order, strict=True):
        models[pid] = mean_look([m.look for _, m in groups[i][1] if m.look is not None])
    coverage = sum(len(m) for _, m in groups) / len(entries)
    apart = min(distance(models[a], models[b]) for a, b in combinations(PLAYER_IDS, 2))
    return models, coverage * apart


def build_look_models(per_sample: list[list[Candidate]], seed: int = 0) -> dict[str, Look] | None:
    """The colour model of J1-J4, or ``None`` if four moving groups cannot be found.

    With ``ENSEMBLE`` on, many groupings are tried (several random starts, using all clean
    detections or only the larger boxes at several thresholds) and the one whose four groups
    are best separated and cover most detections wins. Otherwise a single grouping is used.
    """
    clean = clean_candidates(per_sample)
    if not ENSEMBLE:
        if BIG_BOX <= 0:
            found = _models_from(clean, seed)
        else:
            found = _models_from(big_entries(clean), seed) or _models_from(clean, seed)
        return found[0] if found else None
    best: tuple[dict[str, Look], float] | None = None
    for threshold in THRESHOLDS:
        pool = clean if threshold <= 0 else big_entries(clean, threshold)
        for k in range(int(STARTS)):
            found = _models_from(pool, seed + k)
            if found is not None and (best is None or found[1] > best[1]):
                best = found
    return best[0] if best else None
