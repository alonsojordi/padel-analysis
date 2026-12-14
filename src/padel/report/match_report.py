"""Report of a whole match recorded in several parts (T-144).

Each part has its own processed folder (positions, points). The parts are joined on one timeline
so the usual metrics, heat maps and pair logic apply to the full match, and every part is also
measured alone to compare sets. Winners of points are not included: they need the ball.
"""

from __future__ import annotations

from dataclasses import dataclass
from html import escape
from pathlib import Path

import numpy as np

from padel.metrics.physical import (
    MatchMetrics,
    PlayerMetrics,
    compute_metrics,
    find_pairs,
    flipped_points,
    real_points,
)
from padel.metrics.positions import Positions, load_positions
from padel.players.identity import PLAYER_IDS
from padel.points.segment import Point, load_points
from padel.report.advice import Advice, pair_advice, player_advice
from padel.report.heatmap import write_map
from padel.report.html import HEATMAP_DIR, NAMES_FILE, REPORT_FILE, load_names, render_report

GAP_S = 60.0  # artificial gap between parts on the joined timeline
MIN_SET_MIN = 5.0  # shorter parts are not compared
CHANGE_PCT = 8.0  # difference between sets (points of percentage) worth a comment
CHANGE_DIST = 0.10  # relative difference of metres per minute worth a comment
SHORT_POINT_S = 10.0
LONG_POINT_S = 25.0


@dataclass(frozen=True)
class Part:
    label: str
    positions: Positions
    points: list[Point]
    metrics: MatchMetrics


def join_positions(parts: list[Positions], gap: float = GAP_S) -> Positions:
    """Put the parts one after another on a single timeline, ``gap`` seconds apart."""
    ts, xs, ys, plays = [], [], [], []
    offset = 0.0
    for p in parts:
        ts.append(p.t + offset)
        xs.append(p.x)
        ys.append(p.y)
        plays.append(p.play)
        offset = float(ts[-1][-1]) + gap
    return Positions(
        t=np.concatenate(ts),
        x=np.concatenate(xs, axis=1),
        y=np.concatenate(ys, axis=1),
        play=np.concatenate(plays),
    )


def join_points(parts: list[tuple[Positions, list[Point]]], gap: float = GAP_S) -> list[Point]:
    out: list[Point] = []
    offset = 0.0
    for pos, pts in parts:
        out += [Point(p.start + offset, p.end + offset, p.confidence, p.activity) for p in pts]
        offset += float(pos.t[-1]) + gap
    return out


def per_minute(p: PlayerMetrics) -> float:
    return p.distance_m / (p.seconds / 60.0) if p.seconds > 0 else 0.0


def _name(names: dict[str, str], pid: str) -> str:
    return names.get(pid, pid)


def comparison_notes(a: Part, b: Part, names: dict[str, str]) -> list[str]:
    """Plain-Spanish differences between two parts (usually the first and second set)."""
    notes: list[str] = []
    for pa, pb in zip(a.metrics.players, b.metrics.players, strict=True):
        who = _name(names, pa.player_id)
        ra, rb = per_minute(pa), per_minute(pb)
        if ra > 0 and (rb - ra) / ra <= -CHANGE_DIST:
            notes.append(
                f"{who} corrió un {100 * (ra - rb) / ra:.0f} % menos por minuto en "
                f"{b.label} que en {a.label}: posible cansancio."
            )
        elif ra > 0 and (rb - ra) / ra >= CHANGE_DIST:
            notes.append(
                f"{who} corrió un {100 * (rb - ra) / ra:.0f} % más por minuto en {b.label}."
            )
        if pb.net_pct - pa.net_pct >= CHANGE_PCT:
            notes.append(
                f"{who} subió más a la red en {b.label} ({pa.net_pct:.0f} % → {pb.net_pct:.0f} %)."
            )
        elif pa.net_pct - pb.net_pct >= CHANGE_PCT:
            notes.append(
                f"{who} subió menos a la red en {b.label} "
                f"({pa.net_pct:.0f} % → {pb.net_pct:.0f} %)."
            )
    for qa, qb in zip(a.metrics.pairs, b.metrics.pairs, strict=False):
        if qa.players != qb.players:
            continue
        who = f"{_name(names, qa.players[0])} y {_name(names, qa.players[1])}"
        if qb.mean_distance_m - qa.mean_distance_m >= 0.7:
            notes.append(f"La pareja {who} jugó más separada en {b.label}.")
        if qa.parallel_pct - qb.parallel_pct >= CHANGE_PCT:
            notes.append(
                f"La pareja {who} se coordinó peor en {b.label} (en paralelo "
                f"{qa.parallel_pct:.0f} % → {qb.parallel_pct:.0f} %)."
            )
    return notes


def point_notes(parts: list[Part]) -> list[str]:
    lens = [p.end - p.start for part in parts for p in part.points]
    if not lens:
        return []
    arr = np.array(lens)
    return [
        f"{len(lens)} puntos detectados; duran {arr.mean():.0f} s de media "
        f"(mediana {np.median(arr):.0f} s).",
        f"{100 * np.mean(arr < SHORT_POINT_S):.0f} % son cortos (menos de {SHORT_POINT_S:.0f} s: "
        f"saques fallados o puntos rápidos) y {100 * np.mean(arr > LONG_POINT_S):.0f} % largos "
        f"(más de {LONG_POINT_S:.0f} s).",
    ]


def _advice_card(title: str, adv: Advice) -> str:
    def block(cls: str, lines: list[str]) -> str:
        return f'<ul class="{cls}">' + "".join(f"<li>{escape(t)}</li>" for t in lines) + "</ul>"

    out = f'<div class="card"><h3>{escape(title)}</h3>'
    if adv.strengths:
        out += block("good", adv.strengths)
    if adv.weaknesses:
        out += block("bad", adv.weaknesses)
    if adv.exercises:
        out += (
            "<p><b>Ejercicios</b></p><ul>"
            + "".join(f"<li>{escape(t)}</li>" for t in adv.exercises)
            + "</ul>"
        )
    return out + "</div>"


def _advice_html(parts: list[Part], total: MatchMetrics, names: dict[str, str]) -> str:
    first = parts[0].metrics
    second = parts[1].metrics if len(parts) > 1 else None
    cards = "".join(
        _advice_card(_name(names, p.player_id), player_advice(i, first, second, total))
        for i, p in enumerate(total.players)
    )
    pairs = "".join(
        _advice_card(
            f"Pareja {_name(names, q.players[0])} y {_name(names, q.players[1])}",
            pair_advice(k, first, second, total, lambda pid: _name(names, pid)),
        )
        for k, q in enumerate(total.pairs)
    )
    note = (
        '<p class="note">Salen de la posición y el movimiento, no de golpes ni de ganadores. '
        "Los ejercicios son ideas de trabajo tomadas de dos documentos públicos (una sesión de "
        "pádel de nivel 2 del Ayuntamiento de Madrid y el Libro Blanco de Metodología de Pádel "
        "2022-23 de Escuela de Pádel); conviene que los valide un entrenador titulado.</p>"
    )
    return (
        f'{note}<div class="grid">{cards}</div><h3>Por pareja</h3><div class="grid">{pairs}</div>'
    )


def _ul(lines: list[str]) -> str:
    return (
        "<ul>" + "".join(f"<li>{escape(t)}</li>" for t in lines) + "</ul>"
        if lines
        else "<p>Sin diferencias destacadas.</p>"
    )


def _sets_table(parts: list[Part], names: dict[str, str]) -> str:
    head = "".join(
        f"<th>{escape(p.label)}: m/min</th><th>red %</th><th>fondo %</th>" for p in parts
    )
    rows = ""
    for i, pid in enumerate(PLAYER_IDS):
        cells = ""
        for part in parts:
            m = part.metrics.players[i]
            cells += (
                f"<td>{per_minute(m):.0f}</td><td>{m.net_pct:.0f}</td><td>{m.back_pct:.0f}</td>"
            )
        rows += f"<tr><td>{escape(_name(names, pid))}</td>{cells}</tr>"
    return f"<table><tr><th>Jugador</th>{head}</tr>{rows}</table>"


def extra_sections(parts: list[Part], total: MatchMetrics, names: dict[str, str]) -> str:
    html = (
        "<h2>Comparación por partes</h2>"
        '<p class="note">El porcentaje «en la red» es aproximado: en el lado lejano la posición '
        "puede salir hasta medio metro más cerca de la red y eso lo infla. Compara partes entre "
        "sí, no lados.</p>" + _sets_table(parts, names)
    )
    if len(parts) >= 2:
        html += "<h3>Qué ha cambiado</h3>" + _ul(comparison_notes(parts[0], parts[1], names))
    html += "<h2>Los puntos</h2>" + _ul(point_notes(parts))
    html += (
        '<p class="note">Todavía no se indica quién gana cada punto: eso necesita seguir la bola '
        "y llegará en la siguiente versión.</p>"
    )
    html += "<h2>Recomendaciones por jugador</h2>" + _advice_html(parts, total, names)
    return html


def build_full_report(out_dir: Path, name: str, part_dirs: list[Path], labels: list[str]) -> Path:
    """Write ``report.html`` for the joined match. Raises ``FileNotFoundError`` if a part lacks
    positions (run ``padel metrics`` first)."""
    parts: list[Part] = []
    raw: list[tuple[Positions, list[Point]]] = []
    for d, label in zip(part_dirs, labels, strict=True):
        pos = load_positions(d)
        if pos is None:
            raise FileNotFoundError(d.name)
        pts = load_points(d) or []
        raw.append((pos, pts))
        parts.append(Part(label, pos, pts, compute_metrics(pos)))
    joined = join_positions([r[0] for r in raw])
    total = compute_metrics(joined)
    out_dir.mkdir(parents=True, exist_ok=True)
    names = load_names(out_dir) or load_names(part_dirs[0])
    if names and not (out_dir / NAMES_FILE).is_file():
        import json

        (out_dir / NAMES_FILE).write_text(json.dumps(names, ensure_ascii=False), encoding="utf-8")
    maps = out_dir / HEATMAP_DIR
    for kind, label, fn in (
        ("real", "visto desde la cámara", real_points),
        ("giro", "girado por lado", flipped_points),
    ):
        for i, pid in enumerate(PLAYER_IDS):
            x, y = fn(joined, i)
            write_map(maps / f"{pid}_{kind}.jpg", x, y, f"{_name(names, pid)} · {label}")
        for a, b in find_pairs(joined):
            ia, ib = PLAYER_IDS.index(a), PLAYER_IDS.index(b)
            xa, ya = fn(joined, ia)
            xb, yb = fn(joined, ib)
            write_map(
                maps / f"{a}-{b}_{kind}.jpg",
                np.concatenate([xa, xb]),
                np.concatenate([ya, yb]),
                f"{_name(names, a)} y {_name(names, b)} · {label}",
            )
    html = render_report(
        name,
        total,
        join_points(raw),
        out_dir,
        extra_html=extra_sections(parts, total, names),
        show_points_table=False,
    )
    path = out_dir / REPORT_FILE
    path.write_text(html, encoding="utf-8")
    return path
