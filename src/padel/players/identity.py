"""Stage ``track``: keep four fixed identities (J1-J4) alive across the sampled frames.

There are always exactly four players, so instead of a general multi-object tracker we match the
people found in each sample to four known identities with a motion model (constant velocity) and
an exhaustive assignment (at most 4 identities x 8 candidates, so it is cheap and exact).

Identities are given automatically at the first sample with two players on each half of the
court: J1 near-left, J2 near-right, J3 far-left, J4 far-right (as seen by the camera). They are
labels only. A coarse clothing-colour histogram (ADR 0006; no faces, no body recognition) helps
keep partners apart when they cross and recovers identities after pauses and side changes.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Sequence
from typing import Literal

from pydantic import BaseModel, ConfigDict

from padel.players.appearance import Look, blend, distance

NET_Y = 10.0
PLAYER_IDS = ("J1", "J2", "J3", "J4")
MAX_SPEED_MPS = 8.0  # faster than any player: used to gate matches
BASE_GATE_M = 1.2
MAX_GATE_M = 12.0
DUPLICATE_M = 0.7  # two detections closer than this are the same person (tile overlap)
MAX_CANDIDATES = 8
APPEARANCE_WEIGHT_M = 4.0  # metres of cost per unit of colour distance
LOST_FULL_S = 6.0  # after this long unseen, position no longer counts, only colour
LOST_START_S = 2.0
LOOK_ALPHA = 0.1
LOOK_ACCEPT = 0.6  # with colour models, people farther than this from every player are ignored
APP_VETO = 0.85  # colour distance above this is never accepted unless nothing else is close
CROSSING_M = 1.5  # two identities closer than this may be swapped
AMBIGUOUS_M = 1.0  # a second candidate this close to the match makes it doubtful
VELOCITY_SMOOTHING = 0.5

State = Literal["seen", "predicted", "unset"]


class Candidate(BaseModel):
    """A person found on the court: feet in metres plus the image box."""

    model_config = ConfigDict(frozen=True)

    x: float
    y: float
    score: float
    box: tuple[float, float, float, float]
    look: Look | None = None


class PlayerState(BaseModel):
    """What we know about one identity at one sample."""

    model_config = ConfigDict(frozen=True)

    player_id: str
    state: State
    x: float | None = None
    y: float | None = None
    box: tuple[float, float, float, float] | None = None
    doubtful: bool = False
    look_own: float | None = None  # colour distance to this identity's model
    look_best: float | None = None  # smallest colour distance to any of the four models


class Frame(BaseModel):
    model_config = ConfigDict(frozen=True)

    t: float
    players: list[PlayerState]


class TrackResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    frames: list[Frame]
    identity_breaks: list[float]  # times (s) where identities were given again


def merge_duplicates(candidates: Sequence[Candidate]) -> list[Candidate]:
    """Court-space NMS: keep the best-scoring candidate among those closer than DUPLICATE_M."""
    kept: list[Candidate] = []
    for cand in sorted(candidates, key=lambda c: -c.score):
        if all(math.hypot(cand.x - k.x, cand.y - k.y) >= DUPLICATE_M for k in kept):
            kept.append(cand)
    return kept[:MAX_CANDIDATES]


def initial_assignment(candidates: Sequence[Candidate]) -> dict[str, Candidate] | None:
    """Give J1-J4 if there are two people on each half; ``None`` otherwise."""
    near = sorted((c for c in candidates if c.y < NET_Y), key=lambda c: -c.score)[:2]
    far = sorted((c for c in candidates if c.y >= NET_Y), key=lambda c: -c.score)[:2]
    if len(near) < 2 or len(far) < 2:
        return None
    n_left, n_right = sorted(near, key=lambda c: c.x)
    f_left, f_right = sorted(far, key=lambda c: c.x)
    return {"J1": n_left, "J2": n_right, "J3": f_left, "J4": f_right}


class _Track:
    """Motion state of one identity."""

    def __init__(
        self, x: float | None, y: float | None, t: float, look: Look | None, learn: bool = True
    ) -> None:
        self.seen = x is not None
        self.x, self.y = (x or 0.0), (y or 0.0)
        self.look = look
        self.learn_looks = learn
        self.vx = self.vy = 0.0
        self.t_seen = t
        self.t_update = t
        self.matched_once = False

    def predict(self, t: float) -> tuple[float, float]:
        dt = min(t - self.t_update, 1.0)
        return self.x + self.vx * dt, self.y + self.vy * dt

    def gate(self, t: float) -> float:
        gap = t - self.t_seen
        return min(BASE_GATE_M + MAX_SPEED_MPS * gap, MAX_GATE_M)

    def position_weight(self, t: float) -> float:
        """1 while recently seen, fading to 0 when lost for a long time (or never seen)."""
        if not self.seen:
            return 0.0
        gap = t - self.t_seen
        return min(max((LOST_FULL_S - gap) / (LOST_FULL_S - LOST_START_S), 0.0), 1.0)

    def update(self, cand: Candidate, t: float, learn: bool) -> None:
        self.seen = True
        if learn and self.learn_looks and cand.look is not None:
            self.look = cand.look if self.look is None else blend(self.look, cand.look, LOOK_ALPHA)
        dt = max(t - self.t_seen, 1e-3)
        if dt <= 1.0:
            vx, vy = (cand.x - self.x) / dt, (cand.y - self.y) / dt
            self.vx += VELOCITY_SMOOTHING * (vx - self.vx)
            self.vy += VELOCITY_SMOOTHING * (vy - self.vy)
        else:
            self.vx = self.vy = 0.0
        self.x, self.y = cand.x, cand.y
        self.t_seen = self.t_update = t
        self.matched_once = True

    def coast(self, t: float) -> None:
        self.x, self.y = self.predict(t)
        self.vx *= 0.8
        self.vy *= 0.8
        self.t_update = t


def best_assignment(costs: list[list[float]], gates: list[float]) -> list[int | None]:
    """For each identity, the index of its candidate (or ``None``), minimising total cost.

    A pair is allowed only if its cost is within the identity's gate. Unmatched identities cost
    their gate, so matching as many as possible is preferred when it is cheap enough.
    """
    n_ids = len(costs)
    n_cands = len(costs[0]) if costs else 0
    best: tuple[float, tuple[int | None, ...]] = (math.inf, (None,) * n_ids)
    options = [[None, *range(n_cands)] for _ in range(n_ids)]
    for combo in itertools.product(*options):
        used = [c for c in combo if c is not None]
        if len(used) != len(set(used)):
            continue
        total = 0.0
        valid = True
        for i, c in enumerate(combo):
            if c is None:
                total += gates[i]
            elif costs[i][c] > gates[i]:
                valid = False
                break
            else:
                total += costs[i][c]
        if valid and total < best[0]:
            best = (total, combo)
    return list(best[1])


def _crossing(players: list[PlayerState]) -> set[str]:
    """Identities that are close to another one (they may have been swapped)."""
    located = [(p.player_id, (p.x, p.y)) for p in players if p.x is not None and p.y is not None]
    close: set[str] = set()
    for (a, pa), (b, pb) in itertools.combinations(located, 2):
        if pa[0] is not None and math.dist(pa, pb) < CROSSING_M:
            close.update((a, b))
    return close


def track_players(
    samples: Sequence[tuple[float, Sequence[Candidate]]],
    models: dict[str, Look] | None = None,
) -> TrackResult:
    """Run the identity tracker over ``(time, candidates)`` samples in time order.

    With ``models`` (the four players' clothing colours, fixed for the whole match) people who
    look like nobody are ignored, and identities are found by colour alone at the start and
    after any long gap. Without them the first sample with two people per half gives J1-J4.
    """
    tracks: dict[str, _Track] = (
        {pid: _Track(None, None, 0.0, models[pid], learn=False) for pid in PLAYER_IDS}
        if models
        else {}
    )
    frames: list[Frame] = []
    ids = list(PLAYER_IDS)
    for t, raw in samples:
        cands = merge_duplicates(raw)
        if models:
            cands = [
                c
                for c in cands
                if c.look is None
                or min(distance(m, c.look) for m in models.values()) <= LOOK_ACCEPT
            ]
        if not tracks:
            first = initial_assignment(cands)
            if first is None:
                frames.append(
                    Frame(t=t, players=[PlayerState(player_id=p, state="unset") for p in ids])
                )
                continue
            tracks = {pid: _Track(c.x, c.y, t, c.look) for pid, c in first.items()}
            frames.append(
                Frame(
                    t=t,
                    players=[
                        PlayerState(player_id=pid, state="seen", x=c.x, y=c.y, box=c.box)
                        for pid, c in first.items()
                    ],
                )
            )
            continue

        weights = [tracks[pid].position_weight(t) for pid in ids]
        gates = [
            tracks[pid].gate(t) if w > 0 else MAX_GATE_M
            for pid, w in zip(ids, weights, strict=True)
        ]
        costs: list[list[float]] = []
        for pid, w in zip(ids, weights, strict=True):
            trk = tracks[pid]
            px, py = trk.predict(t)
            row = []
            for c in cands:
                dist = math.hypot(c.x - px, c.y - py)
                app = distance(trk.look, c.look)
                weight_app = APPEARANCE_WEIGHT_M * (1 + 2 * (1 - w))
                row.append(w * dist + weight_app * app if app <= APP_VETO else math.inf)
            costs.append(row)
        # Gates apply to the combined cost (position part for recent identities).
        gate_costs = [
            g + APPEARANCE_WEIGHT_M * (1 + 2 * (1 - w)) * 0.5
            for g, w in zip(gates, weights, strict=True)
        ]
        choice: list[int | None] = (
            [None] * len(ids) if not cands else best_assignment(costs, gate_costs)
        )

        players: list[PlayerState] = []
        for i, pid in enumerate(ids):
            trk = tracks[pid]
            idx = choice[i]
            if idx is None:
                if not trk.seen:
                    players.append(PlayerState(player_id=pid, state="unset"))
                    continue
                trk.coast(t)
                players.append(PlayerState(player_id=pid, state="predicted", x=trk.x, y=trk.y))
                continue
            cand = cands[idx]
            neighbours = any(
                j != idx and math.hypot(cands[j].x - cand.x, cands[j].y - cand.y) < AMBIGUOUS_M
                for j in range(len(cands))
            )
            doubtful = costs[i][idx] > 0.5 * gate_costs[i] or neighbours
            trk.update(cand, t, learn=not doubtful and weights[i] >= 1.0)
            own = best = None
            if models and cand.look is not None:
                own = distance(models[pid], cand.look)
                best = min(distance(m, cand.look) for m in models.values())
            players.append(
                PlayerState(
                    player_id=pid,
                    state="seen",
                    x=cand.x,
                    y=cand.y,
                    box=cand.box,
                    doubtful=doubtful,
                    look_own=own,
                    look_best=best,
                )
            )
        close = _crossing(players)
        players = [
            p.model_copy(update={"doubtful": True}) if p.player_id in close else p for p in players
        ]
        frames.append(Frame(t=t, players=players))
    return TrackResult(frames=frames, identity_breaks=[])
