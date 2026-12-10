"""Identity assignment by tracklets and clothing colour (ADR 0006).

Frame-by-frame colour matching is noisy: far players are only ~30 px wide and boxes are
sometimes partly hidden. Instead:

1. People are linked from sample to sample into short *tracklets* by position only, and a
   tracklet is cut whenever two people come close (that is where identities get swapped).
2. A tracklet's colour is the average over all its samples, which is far more reliable than a
   single box.
3. Tracklets are given an identity (J1-J4) longest first, each taking the player whose colour
   model is closest, never the same identity for two tracklets that overlap in time.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

from padel.players.appearance import Look, distance, mean_look
from padel.players.identity import (
    PLAYER_IDS,
    Candidate,
    Frame,
    PlayerState,
    TrackResult,
    merge_duplicates,
)

LINK_BASE_M = 1.0
LINK_SPEED_MPS = 6.0
MAX_LINK_GAP_S = 1.0
SEPARATION_M = 1.3  # people closer than this: cut the tracklets (possible swap)
ACCEPT = 0.55  # a tracklet whose colour is farther than this from every player stays unlabelled
COAST_S = 2.0
MOTIONLESS_MIN_S = 10.0
MOTIONLESS_EXTENT_M = 0.6
REFINE_ROUNDS = 4
REFINE_MIN_LEN = 8
POSITION_WEIGHT = 0.1  # tie-break by where each player was last seen (0 = colour only)
POSITION_CAP_M = 10.0
POSITION_TAU_S = 90.0  # the hint fades with the time since the player's nearest tracklet


@dataclass
class Tracklet:
    """Consecutive detections of one person, linked by position."""

    members: list[tuple[float, Candidate]] = field(default_factory=list)  # (time, candidate)
    closed: bool = False

    @property
    def start(self) -> float:
        return self.members[0][0]

    @property
    def end(self) -> float:
        return self.members[-1][0]

    def predict(self, t: float) -> tuple[float, float]:
        """Constant-velocity guess of where this person is at time ``t``."""
        t1, c1 = self.members[-1]
        if len(self.members) < 2:
            return c1.x, c1.y
        t0, c0 = self.members[-2]
        dt = max(t1 - t0, 1e-3)
        vx, vy = (c1.x - c0.x) / dt, (c1.y - c0.y) / dt
        lead = min(t - t1, MAX_LINK_GAP_S)
        return c1.x + vx * lead, c1.y + vy * lead

    def mean_look(self) -> Look | None:
        looks = [c.look for _, c in self.members if c.look is not None]
        return mean_look(looks) if looks else None


def build_tracklets(samples: Sequence[tuple[float, Sequence[Candidate]]]) -> list[Tracklet]:
    """Link candidates into tracklets (position only, cut where people come close)."""
    done: list[Tracklet] = []
    active: list[Tracklet] = []
    for t, raw in samples:
        cands = merge_duplicates(raw)
        for trk in list(active):
            if t - trk.end > MAX_LINK_GAP_S:
                trk.closed = True
                done.append(trk)
                active.remove(trk)
        pairs = []
        for i, trk in enumerate(active):
            px, py = trk.predict(t)
            gap = t - trk.end
            gate = LINK_BASE_M + LINK_SPEED_MPS * gap
            for j, c in enumerate(cands):
                d = math.hypot(c.x - px, c.y - py)
                if d <= gate:
                    pairs.append((d, i, j))
        pairs.sort()
        used_t: set[int] = set()
        used_c: set[int] = set()
        links: dict[int, int] = {}
        for _, i, j in pairs:
            if i in used_t or j in used_c:
                continue
            used_t.add(i)
            used_c.add(j)
            links[i] = j
        # Cut where two people are close: do not carry a tracklet through a possible swap.
        close_cands = {
            j
            for j, a in enumerate(cands)
            if any(
                k != j and math.hypot(a.x - b.x, a.y - b.y) < SEPARATION_M
                for k, b in enumerate(cands)
            )
        }
        next_active: list[Tracklet] = []
        for i, trk in enumerate(active):
            link = links.get(i)
            if link is None:
                next_active.append(trk)  # keep waiting (gap) until MAX_LINK_GAP_S
                continue
            j = link
            if j in close_cands:
                trk.closed = True
                done.append(trk)
                fresh = Tracklet(members=[(t, cands[j])])
                next_active.append(fresh)
            else:
                trk.members.append((t, cands[j]))
                next_active.append(trk)
        for j, c in enumerate(cands):
            if j not in used_c:
                next_active.append(Tracklet(members=[(t, c)]))
        active = next_active
    done.extend(active)
    return done


def is_motionless(trk: Tracklet) -> bool:
    """A long tracklet that never leaves a small area: a spectator or an object, not a player."""
    if trk.end - trk.start < MOTIONLESS_MIN_S:
        return False
    xs = [c.x for _, c in trk.members]
    ys = [c.y for _, c in trk.members]
    return max(max(xs) - min(xs), max(ys) - min(ys)) <= MOTIONLESS_EXTENT_M


def refine_models(
    tracklets: list[Tracklet], models: dict[str, Look], rounds: int | None = None
) -> dict[str, Look]:
    """Improve the colour models with what we know about tracklets (EM with constraints).

    Two tracklets alive at the same time are different people, so assigning tracklets to
    players under that rule and re-averaging their colours separates players whose colours
    were mixed in the first grouping.
    """
    current = dict(models)
    for _ in range(REFINE_ROUNDS if rounds is None else rounds):
        owner = assign_identities(tracklets, current)
        updated = dict(current)
        for pid in PLAYER_IDS:
            looks = []
            for k, who in owner.items():
                trk = tracklets[k]
                if who == pid and len(trk.members) >= REFINE_MIN_LEN:
                    look = trk.mean_look()
                    if look is not None:
                        looks.extend([look] * len(trk.members))
            if looks:
                updated[pid] = mean_look(looks)
        current = updated
    return current


def assign_identities(
    tracklets: list[Tracklet],
    models: dict[str, Look],
    forced: dict[int, str] | None = None,
) -> dict[int, str]:
    """Identity of each tracklet (by index), longest tracklets first.

    ``forced`` are identities the user confirmed (F4): they are placed first and never changed.
    """
    order = sorted(range(len(tracklets)), key=lambda k: -len(tracklets[k].members))
    taken: dict[str, list[int]] = {pid: [] for pid in PLAYER_IDS}
    result: dict[int, str] = {}
    for k, pid in (forced or {}).items():
        overlap = any(
            tracklets[o].start <= tracklets[k].end and tracklets[k].start <= tracklets[o].end
            for o in taken[pid]
        )
        if not overlap:
            taken[pid].append(k)
            result[k] = pid
    for k in order:
        if k in result:
            continue
        trk = tracklets[k]
        look = trk.mean_look()
        if look is None or is_motionless(trk):
            continue
        ranked = sorted(
            PLAYER_IDS,
            key=lambda pid: (
                distance(models[pid], look)
                + _position_cost(trk, [tracklets[o] for o in taken[pid]])
            ),
        )
        for pid in ranked:
            if distance(models[pid], look) > ACCEPT:
                break
            overlap = any(
                tracklets[o].start <= trk.end and trk.start <= tracklets[o].end for o in taken[pid]
            )
            if not overlap:
                taken[pid].append(k)
                result[k] = pid
                break
    return result


def _position_cost(trk: Tracklet, others: list[Tracklet]) -> float:
    """Small extra cost for a player whose nearest tracklet in time ended far from this one.

    Players start each point from the same place most of the time, so between two partners
    who dress alike the colour cannot decide, but where each one was last seen can.
    """
    if not POSITION_WEIGHT or not others:
        return 0.0
    best_gap = math.inf
    best_d = 0.0
    for o in others:
        if o.end <= trk.start:
            gap = trk.start - o.end
            a, b = o.members[-1][1], trk.members[0][1]
        elif trk.end <= o.start:
            gap = o.start - trk.end
            a, b = trk.members[-1][1], o.members[0][1]
        else:
            continue
        if gap < best_gap:
            best_gap, best_d = gap, math.hypot(a.x - b.x, a.y - b.y)
    if math.isinf(best_gap):
        return 0.0
    return (
        POSITION_WEIGHT * min(best_d / POSITION_CAP_M, 1.0) * math.exp(-best_gap / POSITION_TAU_S)
    )


def track_with_models(
    samples: Sequence[tuple[float, Sequence[Candidate]]],
    models: dict[str, Look],
    forced_for: Callable[[list[Tracklet]], dict[int, str]] | None = None,
    refine: bool = True,
) -> TrackResult:
    """Identities for every sample from tracklets and the players' colour models."""
    tracklets = build_tracklets(samples)
    if refine:  # colours the user named are not re-learned from the program's own labels
        models = refine_models(tracklets, models)
    owner = assign_identities(tracklets, models, forced_for(tracklets) if forced_for else None)
    return frames_from_owner(samples, tracklets, owner, models)


def frames_from_owner(
    samples: Sequence[tuple[float, Sequence[Candidate]]],
    tracklets: list[Tracklet],
    owner: dict[int, str],
    models: dict[str, Look] | None,
) -> TrackResult:
    """Per-sample player states from an identity for each tracklet."""
    at: dict[float, dict[str, tuple[Candidate, int]]] = {}
    for k, pid in owner.items():
        for t, c in tracklets[k].members:
            at.setdefault(t, {})[pid] = (c, k)
    last_seen: dict[str, tuple[float, float, float]] = {}
    frames: list[Frame] = []
    for t, _ in samples:
        here = at.get(t, {})
        players: list[PlayerState] = []
        for pid in PLAYER_IDS:
            if pid in here:
                c, k = here[pid]
                last_seen[pid] = (t, c.x, c.y)
                short = len(tracklets[k].members) < 3
                own = best = None
                if models is not None:
                    own = distance(models[pid], c.look)
                    best = min(distance(m, c.look) for m in models.values())
                players.append(
                    PlayerState(
                        player_id=pid,
                        state="seen",
                        x=c.x,
                        y=c.y,
                        box=c.box,
                        doubtful=short,
                        look_own=own,
                        look_best=best,
                    )
                )
            elif pid in last_seen and t - last_seen[pid][0] <= COAST_S:
                _, x, y = last_seen[pid]
                players.append(PlayerState(player_id=pid, state="predicted", x=x, y=y))
            else:
                players.append(PlayerState(player_id=pid, state="unset"))
        frames.append(Frame(t=t, players=players))
    return TrackResult(frames=frames, identity_breaks=[])
