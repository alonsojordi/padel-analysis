"""Plain-Spanish key points, strengths and weaknesses from the metrics (preliminary rules).

Everything is relative (a player against the other three) so the text does not depend on
absolute numbers that are still being tuned. Speed and sprints are never used: they can be
inflated for now.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from padel.metrics.physical import MatchMetrics, PairMetrics, PlayerMetrics
from padel.points.segment import Point

NET_HIGH_PCT = 30.0
BACK_HIGH_PCT = 60.0
PARALLEL_GOOD_PCT = 70.0
PARALLEL_LOW_PCT = 50.0
PAIR_FAR_M = 6.0
MIN_PLAYERS = 3  # relative comparisons need a group


@dataclass(frozen=True)
class PlayerNotes:
    strengths: list[str]
    weaknesses: list[str]


def player_notes(p: PlayerMetrics, group: list[PlayerMetrics]) -> PlayerNotes:
    good: list[str] = []
    bad: list[str] = []
    if len(group) >= MIN_PLAYERS:
        if p.distance_m == max(x.distance_m for x in group):
            good.append("Es quien más metros ha recorrido: mucho movimiento.")
        if p.net_pct == max(x.net_pct for x in group) and p.net_pct >= NET_HIGH_PCT:
            good.append("Es quien más tiempo pasa en la red, la zona de ataque.")
    if p.back_pct >= BACK_HIGH_PCT:
        bad.append("Pasa la mayor parte del tiempo al fondo: cuesta cerrar el punto.")
    if p.net_pct < NET_HIGH_PCT / 2:
        bad.append("Sube poco a la red.")
    if not good and not bad:
        good.append(
            f"Reparto equilibrado: {p.net_pct:.0f} % en la red, "
            f"{p.transition_pct:.0f} % en la zona intermedia y {p.back_pct:.0f} % al fondo."
        )
    return PlayerNotes(good, bad)


def pair_notes(q: PairMetrics) -> PlayerNotes:
    good: list[str] = []
    bad: list[str] = []
    if q.parallel_pct >= PARALLEL_GOOD_PCT:
        good.append("Se mueven juntos, a la misma altura de la pista.")
    elif q.parallel_pct < PARALLEL_LOW_PCT:
        bad.append("Con frecuencia uno va por delante del otro: pueden dejar huecos.")
    if q.mean_distance_m > PAIR_FAR_M:
        bad.append("Mucha distancia entre ellos: cuesta cubrir el centro.")
    return PlayerNotes(good, bad)


def key_points(
    m: MatchMetrics,
    points: list[Point] | None,
    label: Callable[[str], str] = str,
) -> list[str]:
    """Up to three short headlines for the match."""
    lines: list[str] = []
    if points:
        lengths = [p.end - p.start for p in points]
        lines.append(
            f"Se {'ha' if len(points) == 1 else 'han'} detectado {len(points)} "
            f"{'punto' if len(points) == 1 else 'puntos'}, de {sum(lengths) / len(lengths):.0f} s "
            f"de media; el más largo duró {max(lengths):.0f} s."
        )
    if len(m.players) >= MIN_PLAYERS:
        top = max(m.players, key=lambda x: x.distance_m)
        lines.append(f"{label(top.player_id)} es quien más ha corrido: {top.distance_m:.0f} m.")
    for q in m.pairs:
        lines.append(
            f"Pareja {label(q.players[0])} y {label(q.players[1])}: juntos en paralelo el "
            f"{q.parallel_pct:.0f} % del tiempo."
        )
    return lines[:3]
