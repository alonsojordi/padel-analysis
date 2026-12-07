"""Identities by continuity and team structure, without relying on clothing colour (ADR 0006).

Partners often wear the same clothes, so colour alone cannot tell them apart. What always
holds in doubles is:

1. A person moves continuously: after a short gap, the same player reappears close to where
   they were going.
2. The four players form two teams that stand on opposite halves of the court.

Identities are given once, when four people are first seen together (J1-J2 on the near half,
J3-J4 on the far half, left to right), and then carried forward tracklet by tracklet. Colour,
when available, is only one more (weighted) term.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

from padel.players.appearance import Look, distance
from padel.players.identity import PLAYER_IDS
from padel.players.tracklets import Tracklet, is_motionless

NET_Y = 10.0
UNASSIGNED_COST = 7.0  # metres-equivalent: leave a tracklet without identity rather than force it
GAP_COST_PER_S = 0.6
SPEED_DECAY_S = 1.0  # extrapolate the last velocity for at most this long
MAX_JUMP_M = 9.0
SIDE_PENALTY = 4.0  # a player on the wrong half of the net for their team
COLOUR_SCALE_M = 6.0  # colour distance (0-1) in metres-equivalent
MIN_ANCHOR_S = 3.0

TEAM = {"J1": 0, "J2": 0, "J3": 1, "J4": 1}


def _anchor(tracklets: list[Tracklet], usable: list[int]) -> dict[int, str] | None:
    """Name the first four people seen together (two on each half), left to right."""
    candidates = sorted(usable, key=lambda k: tracklets[k].start)
    for k in candidates:
        t = tracklets[k].start + 1.0
        alive = [
            j
            for j in usable
            if tracklets[j].start <= t <= tracklets[j].end
            and tracklets[j].end - tracklets[j].start >= MIN_ANCHOR_S
        ]
        if len(alive) < 4:
            continue
        at = {j: _position_at(tracklets[j], t) for j in alive}
        near = sorted((j for j in alive if at[j][1] < NET_Y), key=lambda j: at[j][0])
        far = sorted((j for j in alive if at[j][1] >= NET_Y), key=lambda j: at[j][0])
        if len(near) == 2 and len(far) == 2:
            return dict(zip((*near, *far), PLAYER_IDS, strict=True))
    return None


def _position_at(trk: Tracklet, t: float) -> tuple[float, float]:
    best = min(trk.members, key=lambda m: abs(m[0] - t))
    return best[1].x, best[1].y


def _predict(trk: Tracklet, t: float) -> tuple[float, float]:
    t1, c1 = trk.members[-1]
    if len(trk.members) < 3:
        return c1.x, c1.y
    t0, c0 = trk.members[-3]
    dt = max(t1 - t0, 1e-3)
    vx, vy = (c1.x - c0.x) / dt, (c1.y - c0.y) / dt
    lead = min(max(t - t1, 0.0), SPEED_DECAY_S)
    return c1.x + vx * lead, c1.y + vy * lead


def assign_by_continuity(
    tracklets: list[Tracklet],
    models: dict[str, Look] | None = None,
    colour_weight: float = 0.0,
) -> dict[int, str]:
    """Identity of each tracklet (by index) from continuity, team sides and (optionally) colour."""
    usable = [k for k, trk in enumerate(tracklets) if not is_motionless(trk)]
    owner = _anchor(tracklets, usable)
    if owner is None:
        return {}
    last: dict[str, int] = {pid: k for k, pid in owner.items()}
    pending = sorted((k for k in usable if k not in owner), key=lambda k: tracklets[k].start)
    # Tracklets that started before the anchor are not labelled (nobody is known yet).
    anchor_t = min(tracklets[k].start for k in owner)
    pending = [k for k in pending if tracklets[k].start >= anchor_t]
    i = 0
    while i < len(pending):
        t = tracklets[pending[i]].start
        batch = [pending[i]]
        i += 1
        while i < len(pending) and tracklets[pending[i]].start - t <= 0.4:
            batch.append(pending[i])
            i += 1
        _assign_batch(tracklets, batch, t, owner, last, models, colour_weight)
    return owner


def _assign_batch(
    tracklets: list[Tracklet],
    batch: list[int],
    t: float,
    owner: dict[int, str],
    last: dict[str, int],
    models: dict[str, Look] | None,
    colour_weight: float,
) -> None:
    # Identities not busy at ``t`` (their last tracklet has ended) and the half each team is on.
    free = [pid for pid in PLAYER_IDS if tracklets[last[pid]].end < t]
    halves = _halves(tracklets, owner, last, t)

    def cost(pid: str, k: int) -> float:
        prev = tracklets[last[pid]]
        first = tracklets[k].members[0][1]
        px, py = _predict(prev, tracklets[k].start)
        gap = tracklets[k].start - prev.end
        d = math.hypot(first.x - px, first.y - py)
        if d > MAX_JUMP_M + 6.0 * gap:
            return UNASSIGNED_COST + 1.0
        c = d + GAP_COST_PER_S * gap
        c += _side_cost(pid, first.y, halves)
        if models is not None and colour_weight > 0:
            look = tracklets[k].mean_look()
            if look is not None:
                c += colour_weight * COLOUR_SCALE_M * distance(models[pid], look)
        return c

    # Best way to give each free identity a different tracklet (or none): the search goes over
    # identities (at most four), so it stays small however many tracklets start together.
    costs = {pid: {k: cost(pid, k) for k in batch} for pid in free}

    def search(index: int, taken: frozenset[int]) -> tuple[float, tuple[tuple[str, int], ...]]:
        if index == len(free):
            return 0.0, ()
        pid = free[index]
        best = search(index + 1, taken)  # this identity gets nobody now
        for k in batch:
            c = costs[pid][k]
            if k in taken or c >= UNASSIGNED_COST:
                continue
            total, rest = search(index + 1, taken | {k})
            total += c - UNASSIGNED_COST  # an assigned tracklet no longer counts as unassigned
            if total < best[0]:
                best = (total, ((pid, k), *rest))
        return best

    _, chosen = search(0, frozenset())
    for pid, k in chosen:
        owner[k] = pid
        last[pid] = k


def _halves(
    tracklets: list[Tracklet], owner: dict[int, str], last: dict[str, int], t: float
) -> dict[int, bool]:
    """For each team, whether it is on the far half now (median of its visible members)."""
    ys: dict[int, list[float]] = {0: [], 1: []}
    for pid, k in last.items():
        trk = tracklets[k]
        if trk.end >= t - 2.0:
            ys[TEAM[pid]].append(trk.members[-1][1].y)
    return {team: (sum(v) / len(v) > NET_Y) for team, v in ys.items() if v}


def _side_cost(pid: str, y: float, halves: dict[int, bool]) -> float:
    """Penalty for standing away from the partner or on the opponents' half."""
    team = TEAM[pid]
    other = 1 - team
    on_far = y >= NET_Y
    cost = 0.0
    if team in halves and halves[team] != on_far:
        cost += SIDE_PENALTY * 0.5  # away from the partner
    if other in halves and halves[other] == on_far:
        cost += SIDE_PENALTY  # on the opponents' half
    return cost


def describe(tracklets: Sequence[Tracklet]) -> str:
    return f"{len(tracklets)} tracklets"
