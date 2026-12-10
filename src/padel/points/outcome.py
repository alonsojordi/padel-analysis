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


def decide(
    bounces: list[tuple[float, float, float]],
    hits: FloatArray,
    point_end: float,
    seen: int,
) -> Outcome:
    """``bounces`` are (time, court x, court y) in metres. Pure rule, no video."""
    if seen < MIN_SEEN:
        return Outcome(None, "casi no se ve la bola", 0.0)
    if not bounces:
        return Outcome(None, "no se ve ningún bote", 0.0)
    t, cx, cy = bounces[-1]
    late = hits[(hits > t + HIT_EXCLUDE_S) & (hits <= point_end + AFTER_S)] if len(hits) else hits
    if len(late):
        return Outcome(None, "hay un golpe después del último bote", 0.0, t, cx, cy)
    inside = (
        -COURT_MARGIN_M <= cx <= 10 + COURT_MARGIN_M
        and -COURT_MARGIN_M <= cy <= 20 + COURT_MARGIN_M
    )
    if not inside:
        return Outcome(None, "el último bote cae fuera de la pista", 0.0, t, cx, cy)
    if abs(cy - NET_Y) < NET_DOUBT_M:
        return Outcome(None, "el último bote está pegado a la red", 0.0, t, cx, cy)
    # the more clearly inside one half, the more sure; quiet tail after the bounce adds trust
    margin = min(abs(cy - NET_Y) / 3.0, 1.0)
    quiet = min(max(point_end - t, 0.0) / 1.0, 1.0)
    conf = round(0.5 + 0.3 * margin + 0.2 * quiet, 2)
    return Outcome("near" if cy < NET_Y else "far", "último bote en su lado", conf, t, cx, cy)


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
