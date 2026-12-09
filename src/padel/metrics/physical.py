"""Physical and positioning metrics from the cleaned positions (T-31)."""

from __future__ import annotations

from dataclasses import dataclass
from itertools import combinations

import numpy as np
import numpy.typing as npt

from padel.metrics.positions import NET_Y, Positions, own_half_far
from padel.players.identity import PLAYER_IDS

FloatArray = npt.NDArray[np.float64]
BoolArray = npt.NDArray[np.bool_]

SPRINT_MPS = 4.0
SPEED_WINDOW_S = 1.0  # speeds are averaged over this time: one detection jump is not a sprint
MAX_SPEED_MPS = 9.0  # nobody runs faster on a padel court; above this it is a tracking error
FAR_WINDOW_S = 1.0  # far-side positions are averaged over this time before measuring distance
SPRINT_MIN_S = 0.5
NET_ZONE_M = 3.0  # |y - net| < 3 m
TRANSITION_M = 6.95  # 3 to 6.95 m from the net
PARALLEL_DY_M = 1.5
FAR_PAIR_MIN_Y = NET_Y

Pair = tuple[str, str]


@dataclass(frozen=True)
class SideMetrics:
    """Metrics of one player while the team defends one end of the court."""

    seconds: float
    distance_m: float
    mean_speed_mps: float
    top_speed_mps: float | None  # ``None`` on the far side: not reliable enough
    net_pct: float
    transition_pct: float
    back_pct: float
    approximate: bool


@dataclass(frozen=True)
class PlayerMetrics:
    player_id: str
    seconds: float  # time with a known position inside play segments
    distance_m: float
    mean_speed_mps: float
    top_speed_mps: float  # 99th percentile
    sprints: int
    net_pct: float
    transition_pct: float
    back_pct: float
    far_half: bool  # mostly on the far half: less precise
    near: SideMetrics | None = None  # while the player's team defends the camera end
    far: SideMetrics | None = None  # while it defends the far end (approximate)


@dataclass(frozen=True)
class PairMetrics:
    players: Pair
    mean_distance_m: float
    parallel_pct: float
    far_half: bool


@dataclass(frozen=True)
class MatchMetrics:
    players: list[PlayerMetrics]
    pairs: list[PairMetrics]


def find_pairs(pos: Positions) -> list[Pair]:
    """Split the four players in two teams: the split that is most often on the same half."""
    side = pos.y > NET_Y  # NaN compares False, so mask it out below
    known = ~np.isnan(pos.y)
    best_score = -1.0
    best_pairs: list[Pair] = []
    ids = list(PLAYER_IDS)
    for a, b in combinations(range(4), 2):
        if a != 0:
            continue
        c, d = (i for i in range(4) if i not in (a, b))
        score = 0.0
        for i, j in ((a, b), (c, d)):
            both = known[i] & known[j]
            score += float(np.sum((side[i] == side[j]) & both))
        if score > best_score:
            best_score, best_pairs = score, [(ids[a], ids[b]), (ids[c], ids[d])]
    return best_pairs


def _speeds(pos: Positions, i: int) -> tuple[FloatArray, BoolArray]:
    """Speed of each step (m/s) and whether both ends are known."""
    dx, dy = np.diff(pos.x[i]), np.diff(pos.y[i])
    dt = np.maximum(np.diff(pos.t), 1e-3)
    ok = ~np.isnan(dx) & ~np.isnan(dy) & (np.diff(pos.t) < 2.5 * pos.step)
    speed = np.where(ok, np.hypot(np.nan_to_num(dx), np.nan_to_num(dy)) / dt, 0.0)
    return speed, ok


def _window_speed(x: FloatArray, y: FloatArray, step: float) -> tuple[FloatArray, BoolArray]:
    """Speed from the displacement over ``SPEED_WINDOW_S``, and whether both ends are known.

    Using the net displacement (not the sum of steps) means a detection that jumps away and
    back does not count as running.
    """
    width = max(round(SPEED_WINDOW_S / step), 1)
    speed = np.zeros(len(x))
    ok = np.zeros(len(x), dtype=bool)
    if len(x) > width:
        dx = x[width:] - x[:-width]
        dy = y[width:] - y[:-width]
        good = ~np.isnan(dx) & ~np.isnan(dy)
        speed[:-width] = np.where(good, np.hypot(np.nan_to_num(dx), np.nan_to_num(dy)), 0.0) / (
            width * step
        )
        ok[:-width] = good
    return speed, ok


def _coarse_distance(
    t: FloatArray, x: FloatArray, y: FloatArray, mask: BoolArray, step: float
) -> float:
    """Distance from positions averaged over ``FAR_WINDOW_S``: jitter does not add up."""
    width = max(round(FAR_WINDOW_S / step), 1)
    total = 0.0
    prev: tuple[float, float] | None = None
    for lo in range(0, len(t) - width + 1, width):
        sel = mask[lo : lo + width] & ~np.isnan(x[lo : lo + width])
        if sel.sum() < max(width // 2, 1):
            prev = None
            continue
        cur = (float(np.mean(x[lo : lo + width][sel])), float(np.mean(y[lo : lo + width][sel])))
        if prev is not None:
            total += float(np.hypot(cur[0] - prev[0], cur[1] - prev[1]))
        prev = cur
    return total


def _zones(y: FloatArray) -> tuple[float, float, float]:
    away = np.abs(y[~np.isnan(y)] - NET_Y)
    n = max(len(away), 1)
    return (
        100.0 * float(np.sum(away < NET_ZONE_M)) / n,
        100.0 * float(np.sum((away >= NET_ZONE_M) & (away < TRANSITION_M))) / n,
        100.0 * float(np.sum(away >= TRANSITION_M)) / n,
    )


def side_metrics(pos: Positions, i: int, far_side: bool) -> SideMetrics | None:
    """Metrics of player ``i`` while the team defends the far end (``far_side``) or the near end."""
    team_far = own_half_far(pos)[i]
    mask = (team_far if far_side else ~team_far) & ~np.isnan(pos.x[i])
    if not mask.any():
        return None
    step = pos.step
    seconds = float(mask.sum()) * step
    speed, ok = _speeds(pos, i)
    wspeed, wok = _window_speed(pos.x[i], pos.y[i], step)
    step_mask = mask[:-1] & mask[1:] & ok
    if far_side:
        distance = _coarse_distance(pos.t, pos.x[i], pos.y[i], mask, step)
        top = None
    else:
        distance = float(np.sum(speed[step_mask] * np.diff(pos.t)[step_mask]))
        valid = wspeed[mask & wok]
        valid = valid[valid <= MAX_SPEED_MPS]
        top = float(np.percentile(valid, 99)) if len(valid) else 0.0
    net, trans, back = _zones(np.where(mask, pos.y[i], np.nan))
    return SideMetrics(
        seconds=seconds,
        distance_m=distance,
        mean_speed_mps=distance / seconds if seconds else 0.0,
        top_speed_mps=top,
        net_pct=net,
        transition_pct=trans,
        back_pct=back,
        approximate=far_side,
    )


def _count_sprints(speed: FloatArray, ok: BoolArray, step: float) -> int:
    need = max(round(SPRINT_MIN_S / step), 1)
    run = count = 0
    for fast in (speed > SPRINT_MPS) & ok:
        if fast:
            run += 1
            if run == need:
                count += 1
        else:
            run = 0
    return count


def player_metrics(pos: Positions, i: int) -> PlayerMetrics:
    """Totals of one player. Distance adds both sides (far side approximate); top speed and
    sprints use only the time the team defends the near end, where positions are reliable."""
    step = pos.step
    seconds = float(np.sum(~np.isnan(pos.x[i]))) * step
    valid_y = pos.y[i][~np.isnan(pos.y[i])]
    away = np.abs(valid_y - NET_Y)
    n = max(len(valid_y), 1)
    near = side_metrics(pos, i, False)
    far = side_metrics(pos, i, True)
    distance = sum(s.distance_m for s in (near, far) if s is not None)
    wspeed, wok = _window_speed(pos.x[i], pos.y[i], step)
    near_only = wok & ~own_half_far(pos)[i] & ~np.isnan(pos.x[i])
    return PlayerMetrics(
        player_id=PLAYER_IDS[i],
        seconds=seconds,
        distance_m=distance,
        mean_speed_mps=distance / seconds if seconds else 0.0,
        top_speed_mps=near.top_speed_mps or 0.0 if near is not None else 0.0,
        sprints=_count_sprints(wspeed, near_only, step),
        net_pct=100.0 * float(np.sum(away < NET_ZONE_M)) / n,
        transition_pct=100.0 * float(np.sum((away >= NET_ZONE_M) & (away < TRANSITION_M))) / n,
        back_pct=100.0 * float(np.sum(away >= TRANSITION_M)) / n,
        far_half=bool(len(valid_y)) and float(np.mean(valid_y > FAR_PAIR_MIN_Y)) > 0.5,
        near=near,
        far=far,
    )


def pair_metrics(pos: Positions, pair: Pair) -> PairMetrics:
    i, j = PLAYER_IDS.index(pair[0]), PLAYER_IDS.index(pair[1])
    both = ~np.isnan(pos.x[i]) & ~np.isnan(pos.x[j])
    n = max(int(both.sum()), 1)
    dist = np.hypot(pos.x[i] - pos.x[j], pos.y[i] - pos.y[j])[both]
    dy = np.abs(pos.y[i] - pos.y[j])[both]
    ys = np.concatenate([pos.y[i][~np.isnan(pos.y[i])], pos.y[j][~np.isnan(pos.y[j])]])
    return PairMetrics(
        players=pair,
        mean_distance_m=float(dist.mean()) if both.any() else 0.0,
        parallel_pct=100.0 * float(np.sum(dy < PARALLEL_DY_M)) / n,
        far_half=bool(len(ys)) and float(np.mean(ys > NET_Y)) > 0.5,
    )


def compute_metrics(pos: Positions) -> MatchMetrics:
    pairs = find_pairs(pos)
    return MatchMetrics(
        players=[player_metrics(pos, i) for i in range(len(PLAYER_IDS))],
        pairs=[pair_metrics(pos, p) for p in pairs],
    )


def flipped_points(pos: Positions, i: int) -> tuple[FloatArray, FloatArray]:
    """Positions of player ``i`` with the far-half stretches turned 180 degrees.

    After this every player appears to defend the camera end, so heat maps from before and after
    a change of ends add up in the same place.
    """
    far = own_half_far(pos)[i]
    x = np.where(far, 10.0 - pos.x[i], pos.x[i])
    y = np.where(far, 20.0 - pos.y[i], pos.y[i])
    ok = ~np.isnan(x)
    return x[ok], y[ok]


def real_points(pos: Positions, i: int) -> tuple[FloatArray, FloatArray]:
    ok = ~np.isnan(pos.x[i])
    return pos.x[i][ok], pos.y[i][ok]


def summary_text(m: MatchMetrics) -> str:
    """Plain Spanish summary written next to the maps."""
    lines = ["Resumen físico (solo tiempo de juego)", ""]
    for p in m.players:
        note = "  (mitad lejana: menos precisa)" if p.far_half else ""
        lines.append(
            f"{p.player_id}: {p.distance_m:.0f} m en {p.seconds / 60:.1f} min · "
            f"velocidad media {p.mean_speed_mps * 3.6:.1f} km/h · "
            f"punta {p.top_speed_mps * 3.6:.1f} km/h · "
            f"{p.sprints} sprints{note}"
        )
        lines.append(
            f"    red {p.net_pct:.0f} % · transición {p.transition_pct:.0f} % · "
            f"fondo {p.back_pct:.0f} %"
        )
        for label, side in (("lado cercano", p.near), ("lado lejano (aproximado)", p.far)):
            if side is None:
                continue
            top = f"punta {side.top_speed_mps * 3.6:.1f} km/h · " if side.top_speed_mps else ""
            lines.append(
                f"    {label}: {side.distance_m:.0f} m en {side.seconds / 60:.1f} min · "
                f"velocidad media {side.mean_speed_mps * 3.6:.1f} km/h · {top}"
                f"red {side.net_pct:.0f} % · fondo {side.back_pct:.0f} %"
            )
    lines.append("")
    for q in m.pairs:
        note = "  (mitad lejana: menos precisa)" if q.far_half else ""
        lines.append(
            f"Pareja {q.players[0]}-{q.players[1]}: distancia media entre ellos "
            f"{q.mean_distance_m:.1f} m · en paralelo {q.parallel_pct:.0f} %{note}"
        )
    return "\n".join(lines) + "\n"
