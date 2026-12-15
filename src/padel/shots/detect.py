"""Shot (hit) events inside the points (B2).

A hit is a sharp sound (audio) and/or a sudden change in the ball's direction; the hitter is the
player whose body box in the image is closest to the ball at that moment. The ball is compared in
the image, not on the court plane: with a low camera a flying ball projects to impossible court
positions (measured on a real match). The sound alone also comes from bounces and walls, so a hit
only counts when a player is close to the ball. Everything here is plain functions on arrays so it
can be tested with invented data.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
import numpy.typing as npt

FloatArray = npt.NDArray[np.float64]

TURN_DEG = 35.0  # direction change that counts as a possible hit
STRONG_TURN_DEG = 60.0  # change alone (no sound) is enough above this
SPAN_S = 0.1  # time on each side used to measure the direction
SPAN_TOL_S = 0.04
MIN_MOVE_PX = 4.0  # shorter ball moves are noise
MATCH_S = 0.2  # sound and direction change this close are the same hit
NEAR = 0.6  # the hitter's box must be this close to the ball, in body heights
NEAR_STRONG = 0.4
DOUBT_GAP = 0.35  # two players this similar in distance (body heights): not sure who hit
BOX_TOL_S = 0.5  # farthest in time a player box may be from the moment of the hit
PLAYERS = ("J1", "J2", "J3", "J4")


@dataclass(frozen=True)
class Shot:
    t: float
    player: str  # J1..J4, or "" when unknown
    source: str  # "audio+bola", "audio" or "bola"
    distance: float  # hitter box to ball, in body heights; -1 if no ball
    doubtful: bool


@dataclass(frozen=True)
class Turn:
    t: float
    angle_deg: float


def _nearest(times: FloatArray, t: float, tol: float) -> int | None:
    if len(times) == 0:
        return None
    i = int(np.argmin(np.abs(times - t)))
    return i if abs(float(times[i]) - t) <= tol else None


def direction_changes(spots: Sequence[tuple[float, float, float]]) -> list[Turn]:
    """Moments where the ball changes direction. ``spots`` are (t, x, y) in image pixels."""
    if len(spots) < 3:
        return []
    a = np.asarray(sorted(spots), dtype=np.float64)
    t, x, y = a[:, 0], a[:, 1], a[:, 2]
    out: list[Turn] = []
    for k in range(len(t)):
        i, j = _nearest(t, t[k] - SPAN_S, SPAN_TOL_S), _nearest(t, t[k] + SPAN_S, SPAN_TOL_S)
        if i is None or j is None:
            continue
        v1 = (x[k] - x[i], y[k] - y[i])
        v2 = (x[j] - x[k], y[j] - y[k])
        n1, n2 = math.hypot(*v1), math.hypot(*v2)
        if n1 < MIN_MOVE_PX or n2 < MIN_MOVE_PX:
            continue
        cos = max(-1.0, min(1.0, (v1[0] * v2[0] + v1[1] * v2[1]) / (n1 * n2)))
        angle = math.degrees(math.acos(cos))
        if angle >= TURN_DEG:
            out.append(Turn(float(t[k]), angle))
    return _peaks(out)


def _peaks(turns: list[Turn]) -> list[Turn]:
    """One turn per burst: keep the sharpest of those closer than ``MATCH_S``."""
    kept: list[Turn] = []
    for turn in turns:
        if kept and turn.t - kept[-1].t < MATCH_S:
            if turn.angle_deg > kept[-1].angle_deg:
                kept[-1] = turn
        else:
            kept.append(turn)
    return kept


def hitter(
    t: float, ball: tuple[float, float], box_t: FloatArray, boxes: FloatArray
) -> tuple[str, float, bool]:
    """Player whose box is closest to the ball at time ``t``: (id, distance in body heights,
    doubtful). ``boxes`` has shape (4, samples, 4) = x1, y1, x2, y2, NaN where not seen."""
    if len(box_t) == 0:
        return "", -1.0, False
    k = int(np.argmin(np.abs(box_t - t)))
    if abs(float(box_t[k]) - t) > BOX_TOL_S:
        return "", -1.0, False
    b = boxes[:, k, :]
    height = np.maximum(b[:, 3] - b[:, 1], 1.0)
    dx = np.maximum(np.maximum(b[:, 0] - ball[0], ball[0] - b[:, 2]), 0.0)
    dy = np.maximum(np.maximum(b[:, 1] - ball[1], ball[1] - b[:, 3]), 0.0)
    d = np.hypot(dx, dy) / height
    d = np.where(np.isnan(d), np.inf, d)
    order = np.argsort(d)
    best = float(d[order[0]])
    if not math.isfinite(best):
        return "", -1.0, False
    second = float(d[order[1]]) if len(order) > 1 else math.inf
    return PLAYERS[int(order[0])], best, second - best < DOUBT_GAP


def find_shots(
    hits: FloatArray,
    turns: Sequence[Turn],
    ball_at: Sequence[tuple[float, float, float]],
    box_t: FloatArray,
    boxes: FloatArray,
    start: float,
    end: float,
) -> list[Shot]:
    """Shots of one point. Without a ball, the sound alone gives the moment but not the hitter."""
    shots: list[Shot] = []
    turn_t = np.asarray([tn.t for tn in turns], dtype=np.float64)
    used: set[int] = set()
    spots = np.asarray(sorted(ball_at), dtype=np.float64).reshape(-1, 3)

    def ball_near(t: float) -> tuple[float, float] | None:
        i = _nearest(spots[:, 0], t, 0.15) if len(spots) else None
        return None if i is None else (float(spots[i, 1]), float(spots[i, 2]))

    def person(t: float) -> tuple[str, float, bool]:
        px = ball_near(t)
        if px is None:
            return "", -1.0, False
        return hitter(t, px, box_t, boxes)

    for h in (float(v) for v in hits if start <= v <= end):
        i = _nearest(turn_t, h, MATCH_S)
        if i is not None:
            used.add(i)
        who, dist, doubt = person(h)
        has_ball = dist >= 0
        if has_ball and dist > NEAR:
            continue  # a bounce or a wall: nobody is next to the ball
        source = "audio+bola" if i is not None else "audio"
        shots.append(Shot(h, who, source, dist, doubt or not has_ball))
    for k, tn in enumerate(turns):
        if k in used or not (start <= tn.t <= end) or tn.angle_deg < STRONG_TURN_DEG:
            continue
        who, dist, doubt = person(tn.t)
        if dist < 0 or dist > NEAR_STRONG:
            continue
        shots.append(Shot(tn.t, who, "bola", dist, doubt))
    return sorted(shots, key=lambda s: s.t)
