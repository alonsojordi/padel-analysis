"""Strengths, weak points and exercises per player and pair, from positioning only.

Uses the side where the team defends the camera end (reliable positions) for net / middle / back
shares, and set against set for effort. Names are never in this module: callers map ids to names.

The exercises are working ideas from two public coaching documents (a level-2 padel session
published by the Madrid city council, and the 2022-23 "Libro Blanco de Metodología de Pádel" of
Escuela de Pádel); a qualified coach should validate them.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from padel.metrics.physical import MatchMetrics, PairMetrics, PlayerMetrics

BACK_HIGH = 50.0  # % of time at the back (near side) that is worth a remark
NET_LOW = 10.0  # % of time at the net (near side) below which the net is hardly used
BACK_LOW = 45.0
MID_HIGH = 45.0  # % of time in the middle zone
RATE_UP = 0.08  # relative rise of metres per minute, second part against first
RATE_DOWN = 0.03  # relative fall worth a remark
RATE_STEADY = 0.04
PARALLEL_UP = 8.0  # points of percentage
CLOSER_M = 0.5

EX_NET = (
    "Fondo contra red en cruzado: dos voleas y una bandeja; quien termina en la red empieza "
    "ahí el siguiente punto."
)
EX_MIDDLE = (
    "Transición: tras un globo del compañero, subir y bloquear; practicar la decisión «subo o "
    "me quedo» antes del golpe del rival."
)
EX_UPDOWN = (
    "«Sube y baja»: la pareja que gana el punto avanza a la red y la que pierde se queda atrás."
)
EX_STAMINA = "Peloteos largos de 5 a 10 minutos al 60-70 % del esfuerzo, para sostener el ritmo."
EX_BLOCK = (
    "Moverse en bloque: desplazarse juntos adelante y atrás según dónde esté la bola, "
    "manteniéndose a la misma altura."
)


@dataclass(frozen=True)
class Advice:
    strengths: list[str]
    weaknesses: list[str]
    exercises: list[str]


def _dec(x: float) -> str:
    return f"{x:.1f}".replace(".", ",")


def rate(p: PlayerMetrics) -> float:
    return p.distance_m / (p.seconds / 60.0) if p.seconds > 0 else 0.0


def player_advice(
    i: int, first: MatchMetrics, second: MatchMetrics | None, total: MatchMetrics
) -> Advice:
    p = total.players[i]
    good: list[str] = []
    bad: list[str] = []
    ex: list[str] = []
    r1 = rate(first.players[i])
    r2 = rate(second.players[i]) if second is not None else 0.0
    rates = [rate(q) for q in total.players]
    if rate(p) == max(rates):
        good.append(f"Es quien más se mueve del grupo ({rate(p):.0f} m por minuto).")
    elif rate(p) == min(rates):
        bad.append(f"Es quien menos se mueve del grupo ({rate(p):.0f} m por minuto).")
    if second is not None and r1 > 0:
        change = (r2 - r1) / r1
        if change >= RATE_UP:
            good.append(f"Sube de ritmo con el partido: de {r1:.0f} a {r2:.0f} m por minuto.")
        elif change <= -RATE_DOWN:
            bad.append(
                f"Baja el ritmo en el segundo set: de {r1:.0f} a {r2:.0f} m por minuto, "
                f"un {-100 * change:.0f} % menos."
            )
            ex.append(EX_STAMINA)
        elif abs(change) <= RATE_STEADY:
            good.append(f"Mantiene el ritmo todo el partido ({r1:.0f} y {r2:.0f} m por minuto).")
    near = p.near
    if near is not None:
        if near.back_pct >= BACK_HIGH:
            most = near.back_pct == max(q.near.back_pct for q in total.players if q.near)
            bad.append(
                f"Cuando su pareja defiende el lado de la cámara pasa el {near.back_pct:.0f} % "
                f"al fondo{', el que más de los cuatro' if most else ''}: cuesta cerrar el punto."
            )
            ex.append(EX_NET)
        if near.net_pct < NET_LOW:
            bad.append(
                f"Pisa poco la red cuando defienden el lado de la cámara "
                f"({near.net_pct:.0f} % del tiempo)."
            )
            if EX_NET not in ex:
                ex.append(EX_UPDOWN)
        if near.transition_pct >= MID_HIGH:
            bad.append(
                f"Pasa casi la mitad del tiempo ({near.transition_pct:.0f} %) en la zona "
                "intermedia, la más vulnerable."
            )
            ex.append(EX_MIDDLE)
    if near is not None and near.back_pct < BACK_LOW:
        good.append(
            f"No se queda atrás: solo el {near.back_pct:.0f} % al fondo cuando defienden el "
            "lado de la cámara."
        )
    if rate(p) not in (max(rates), min(rates)) and not any("ritmo" in t for t in good):
        good.append(f"Esfuerzo en la media del grupo ({rate(p):.0f} m por minuto).")
    if not good:
        good.append("Reparto equilibrado de esfuerzo y de zonas de la pista.")
    return Advice(good, bad, ex[:2])


def pair_advice(
    k: int,
    first: MatchMetrics,
    second: MatchMetrics | None,
    total: MatchMetrics,
    label: Callable[[str], str],
) -> Advice:
    q: PairMetrics = total.pairs[k]
    good: list[str] = []
    bad: list[str] = []
    ex: list[str] = []
    if second is not None and k < len(first.pairs) and k < len(second.pairs):
        a, b = first.pairs[k], second.pairs[k]
        if a.players == b.players:
            if b.parallel_pct - a.parallel_pct >= PARALLEL_UP:
                good.append(
                    f"Mejoran la coordinación: a la misma altura el {a.parallel_pct:.0f} % del "
                    f"tiempo en el primer set y el {b.parallel_pct:.0f} % en el segundo."
                )
            elif abs(b.parallel_pct - a.parallel_pct) < PARALLEL_UP and b.parallel_pct < 50:
                bad.append(
                    f"Solo van a la misma altura el {b.parallel_pct:.0f} % del tiempo y no mejora "
                    "con el partido: pueden dejar huecos."
                )
            if a.mean_distance_m - b.mean_distance_m >= CLOSER_M:
                good.append(
                    f"Se acercan entre sí: de {_dec(a.mean_distance_m)} m a "
                    f"{_dec(b.mean_distance_m)} m de distancia."
                )
    nets = [
        side.net_pct
        for pl in total.players
        if pl.player_id in q.players and (side := pl.near) is not None
    ]
    if nets and all(n < NET_LOW for n in nets):
        bad.append(
            "Defendiendo el lado de la cámara, ninguno de los dos ocupa la red "
            f"({' % y '.join(f'{n:.0f}' for n in nets)} % del tiempo): ceden la red al rival."
        )
        ex.append(EX_BLOCK)
    if not good:
        good.append(f"Distancia media entre ellos de {_dec(q.mean_distance_m)} m.")
    return Advice(good, bad, ex[:1])
