"""Who loses each point, from the last bounce of the ball (T-145).

Rule: the last time the ball touches the floor, the team on that side of the net did not return
it, so it loses the point. This covers a ball that lands in the opponent's court unreturned and
also one that lands in the hitter's own court (net, short shot). It does not cover a ball that
leaves the court, hits the fence before bouncing, or any case where the ball track is poor: those
points are left as "undetermined" with the reason, never guessed.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
import numpy.typing as npt

FloatArray = npt.NDArray[np.float64]

OUTCOMES_FILE = "outcomes.json"
TAIL_S = 8.0  # seconds before the end of a point where the ball is followed
AFTER_S = 1.0  # a little after the end, the ball may still bounce
BOUNCE_WINDOW_S = 0.12  # the bounce is the lowest image point within this time
BOUNCE_DROP_PX = 6.0  # how much higher the ball is before and after, in image pixels
BOUNCE_SPAN_S = (0.05, 0.25)  # where "before" and "after" are measured
MERGE_S = 0.25  # bounces closer than this are one
HIT_EXCLUDE_S = 0.08  # a direction change next to an audio hit is the racket, not the floor
COURT_MARGIN_M = 0.3
NET_Y = 10.0
NET_DOUBT_M = 0.8  # a bounce this close to the net is too close to call
SHORT_POINT_S = 6.0
MAX_FLIGHT_S = 2.5  # a bounce later than this after the last hit is not play (ball picked up)
PLANE_MARGIN_M = 2.0  # farther outside the court than this, the position is a ball in the air
MIN_SEEN = 8  # ball positions needed in the window


@dataclass(frozen=True)
class Bounce:
    t: float
    x: float  # image position
    y: float


@dataclass(frozen=True)
class Outcome:
    """``loser`` is ``near`` (camera end), ``far`` or ``None`` when undetermined."""

    loser: str | None
    reason: str
    confidence: float
    bounce_t: float | None = None
    court_x: float | None = None
    court_y: float | None = None


def find_bounces(
    t: FloatArray, x: FloatArray, y: FloatArray, hits: FloatArray | None = None
) -> list[Bounce]:
    """Floor contacts in an image-space ball track (``y`` grows downwards)."""
    out: list[Bounce] = []
    lo_b, hi_b = BOUNCE_SPAN_S
    for i in range(len(t)):
        near = np.abs(t - t[i]) <= BOUNCE_WINDOW_S
        if y[i] < float(y[near].max()):
            continue
        before = (t >= t[i] - hi_b) & (t <= t[i] - lo_b)
        after = (t >= t[i] + lo_b) & (t <= t[i] + hi_b)
        if not before.any() or not after.any():
            continue
        if y[i] - float(y[before].min()) < BOUNCE_DROP_PX:
            continue
        if y[i] - float(y[after].min()) < BOUNCE_DROP_PX:
            continue
        if hits is not None and len(hits) and float(np.min(np.abs(hits - t[i]))) < HIT_EXCLUDE_S:
            continue
        if out and t[i] - out[-1].t < MERGE_S:
            if y[i] > out[-1].y:
                out[-1] = Bounce(float(t[i]), float(x[i]), float(y[i]))
            continue
        out.append(Bounce(float(t[i]), float(x[i]), float(y[i])))
    return out


def find_kinks(
    t: FloatArray,
    x: FloatArray,
    y: FloatArray,
    exclude: list[float],
    window_s: float = 0.1,
    min_speed: float = 150.0,
    min_angle_deg: float = 100.0,
) -> list[float]:
    """Times where the ball turns sharply and is not at a bounce or an audio hit.

    A bounce only flips the vertical movement; a wall or fence contact turns the whole direction
    of travel. Used only to doubt a point, never to decide one (image speed in px/s).
    """
    out: list[float] = []
    for i in range(len(t)):
        if any(abs(t[i] - e) < 2 * window_s for e in exclude):
            continue
        before = (t >= t[i] - window_s) & (t < t[i])
        after = (t > t[i]) & (t <= t[i] + window_s)
        if before.sum() < 2 or after.sum() < 2:
            continue
        v1 = np.array([x[i] - x[before].mean(), y[i] - y[before].mean()]) / window_s
        v2 = np.array([x[after].mean() - x[i], y[after].mean() - y[i]]) / window_s
        n1, n2 = float(np.hypot(*v1)), float(np.hypot(*v2))
        if n1 < min_speed or n2 < min_speed:
            continue
        cos = float(np.dot(v1, v2) / (n1 * n2))
        if np.degrees(np.arccos(np.clip(cos, -1.0, 1.0))) >= min_angle_deg and (
            not out or t[i] - out[-1] > MERGE_S
        ):
            out.append(float(t[i]))
    return out


def _in_court(cx: float, cy: float, margin: float = COURT_MARGIN_M) -> bool:
    return -margin <= cx <= 10 + margin and -margin <= cy <= 20 + margin


def _side(cy: float) -> str:
    return "near" if cy < NET_Y else "far"


def decide(
    bounces: list[tuple[float, float, float]],
    hits: FloatArray,
    point_end: float,
    seen: int,
    kinks: list[float] | None = None,
    hitter: str | None = None,
    point_start: float | None = None,
) -> Outcome:
    """Who loses the point, by the FIP Reglas del Pádel (see ``docs/decisiones/0010``).

    ``bounces`` are (time, court x, court y) in metres; ``hitter`` is ``near``/``far`` for the
    last audio hit. Pure rule, no video. Anything the video cannot show is left undetermined.
    """
    if seen < MIN_SEEN:
        return Outcome(None, "casi no se ve la bola", 0.0)
    if point_start is not None and len(hits):
        n_hits = int(np.sum((hits >= point_start - 1.0) & (hits <= point_end + AFTER_S)))
        if n_hits <= 2 and point_end - point_start < SHORT_POINT_S:
            return Outcome(
                None, "punto muy corto: posible saque fallado o repetido (R. 7, 9, 13q)", 0.0
            )
    last_hit = float(hits[hits <= point_end + AFTER_S].max()) if len(hits) else None
    after = [
        b
        for b in bounces
        if last_hit is None or last_hit + HIT_EXCLUDE_S < b[0] <= last_hit + MAX_FLIGHT_S
    ]
    if not after:
        return Outcome(None, "no se ve ningún bote tras el último golpe", 0.0)
    inside = [b for b in after if _in_court(b[1], b[2])]
    first = after[0]
    far_out = [b for b in after if not _in_court(b[1], b[2], PLANE_MARGIN_M)]
    if far_out and not inside:
        t, cx, cy = far_out[-1]
        return Outcome(
            None, "la bola va por el aire fuera de la pista: sin posición fiable", 0.0, t, cx, cy
        )
    if kinks and any((last_hit is None or k > last_hit) and k < first[0] - 0.05 for k in kinks):
        return Outcome(None, "la bola toca pared o valla antes de botar (R. 13g)", 0.0, *first)
    if not inside:
        t, cx, cy = after[-1]
        if hitter is None:
            return Outcome(
                None, "la bola sale fuera y no sé quién golpeó (R. 13d, 13g)", 0.0, t, cx, cy
            )
        return Outcome(
            hitter, "la bola cae fuera de la pista: pierde quien golpea (R. 13g)", 0.7, t, cx, cy
        )
    t, cx, cy = inside[-1]
    if abs(cy - NET_Y) < NET_DOUBT_M:
        return Outcome(None, "el último bote está pegado a la red", 0.0, t, cx, cy)
    margin = min(abs(cy - NET_Y) / 3.0, 1.0)
    quiet = min(max(point_end - t, 0.0) / 1.0, 1.0)
    conf = round(0.5 + 0.3 * margin + 0.2 * quiet, 2)
    return Outcome(
        _side(cy), "último bote en su lado sin devolver (R. 13c, 13d, 13l, 14)", conf, t, cx, cy
    )


def hitter_side(t: FloatArray, y: FloatArray, hit_t: float, ball_court_y: float) -> str | None:
    """Side of the player closest, in depth, to the ball when it was hit (``near``/``far``)."""
    k = int(np.argmin(np.abs(t - hit_t)))
    ys = y[:, k]
    ys = ys[~np.isnan(ys)]
    if not len(ys):
        return None
    return _side(float(ys[np.argmin(np.abs(ys - ball_court_y))]))


def team_on_side(
    t: FloatArray,
    y: FloatArray,
    pairs: list[tuple[str, str]],
    ids: tuple[str, ...],
    start: float,
    end: float,
    near: bool,
) -> tuple[str, str] | None:
    """The pair that stands on the near (``y < 10``) or far half during ``start..end``."""
    sel = (t >= start) & (t <= end)
    best: tuple[str, str] | None = None
    best_gap = 0.0
    for pair in pairs:
        ys = np.concatenate([y[ids.index(p)][sel] for p in pair])
        ys = ys[~np.isnan(ys)]
        if not len(ys):
            continue
        mean = float(ys.mean())
        gap = (NET_Y - mean) if near else (mean - NET_Y)
        if best is None or gap > best_gap:
            best, best_gap = pair, gap
    return best if best is not None and best_gap > 0 else None


def save_outcomes(match_dir: Path, rows: list[dict[str, object]]) -> Path:
    path = match_dir / OUTCOMES_FILE
    path.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    return path


def load_outcomes(match_dir: Path) -> list[dict[str, object]] | None:
    path = match_dir / OUTCOMES_FILE
    if not path.is_file():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    return data if isinstance(data, list) else None


def outcome_row(
    index: int, start: float, end: float, o: Outcome, winner: str | None
) -> dict[str, object]:
    return {"point": index, "start": start, "end": end, "winner": winner, **asdict(o)}
