"""Where points are won and lost (task C1, flow F8).

Uses only the points the user has reviewed (who hit last and how the point ended) and the
smoothed player positions. It does not need the ball: the position is that of the player who
hit last, a short time before the point ends. Two heat maps per player and per pair: points ended
with a winning shot, and points ended with an error (forced or not).
"""

from __future__ import annotations

import base64
from dataclasses import dataclass
from html import escape
from pathlib import Path

import cv2
import numpy as np

from padel.metrics.positions import Positions, load_positions
from padel.points.review import RPoint, live_points, load_review
from padel.report.heatmap import render

PLAYER_IDS = ("J1", "J2", "J3", "J4")
PAIRS = {"A": ("J1", "J2"), "B": ("J3", "J4")}
# The last hit happens before the point ends (the end includes the ball dying down). The
# position is the median over this window before the end. To be checked with real reviewed data.
WINDOW_FROM_END_S = (2.0, 0.5)
MIN_POINTS = 10  # below this the map is shown with a "few data" warning
PAGE_FILE = "ganados_perdidos.html"
REPORT_FILE = "report.html"
ERROR_RESULTS = ("unforced", "forced")


@dataclass(frozen=True)
class Dot:
    player: str
    x: float
    y: float
    won: bool  # True = winning shot, False = error


@dataclass(frozen=True)
class WonLost:
    dots: list[Dot]
    reviewed: int  # points the user has reviewed
    total: int  # points in the match (not deleted)
    without_position: int  # reviewed points we could not place on the court


def position_at_last_hit(pos: Positions, player: str, end: float) -> tuple[float, float] | None:
    """Median position of ``player`` shortly before ``end``; ``None`` if never seen there."""
    i = PLAYER_IDS.index(player)
    lo, hi = end - WINDOW_FROM_END_S[0], end - WINDOW_FROM_END_S[1]
    sel = (pos.t >= lo) & (pos.t <= hi)
    x, y = pos.x[i, sel], pos.y[i, sel]
    ok = ~(np.isnan(x) | np.isnan(y))
    if not ok.any():
        return None
    return float(np.median(x[ok])), float(np.median(y[ok]))


def _usable(p: RPoint) -> bool:
    return (
        p.status == "reviewed"
        and p.last_hitter in PLAYER_IDS
        and (p.result == "winner" or p.result in ERROR_RESULTS)
    )


def collect(points: list[RPoint], pos: Positions) -> WonLost:
    dots: list[Dot] = []
    reviewed = missing = 0
    for p in points:
        if p.status == "reviewed":
            reviewed += 1
        if not _usable(p) or p.last_hitter is None:
            continue
        at = position_at_last_hit(pos, p.last_hitter, p.end)
        if at is None:
            missing += 1
            continue
        dots.append(Dot(p.last_hitter, at[0], at[1], p.result == "winner"))
    return WonLost(dots, reviewed, len(points), missing)


def _heat(dots: list[Dot], title: str) -> str:
    """One heat map (blurred density of the dots) as an embedded image, or a short note."""
    if not dots:
        return '<p class="note">Sin datos.</p>'
    x = np.asarray([d.x for d in dots], dtype=np.float64)
    y = np.asarray([d.y for d in dots], dtype=np.float64)
    ok, buf = cv2.imencode(".jpg", render(x, y, title), [cv2.IMWRITE_JPEG_QUALITY, 90])
    if not ok:
        raise OSError("No se pudo crear la imagen")
    uri = "data:image/jpeg;base64," + base64.b64encode(buf.tobytes()).decode("ascii")
    return f'<img src="{uri}" alt="{escape(title)}">'


def _card(label: str, dots: list[Dot]) -> str:
    """Two maps: points won with a winning shot, and points lost with an error."""
    won = [d for d in dots if d.won]
    lost = [d for d in dots if not d.won]
    warn = ""
    if len(dots) < MIN_POINTS:
        warn = f'<p class="note">Pocos datos ({len(dots)} puntos): tómalo como orientación.</p>'
    name = escape(label)
    return (
        f'<div class="card"><h3>{name}</h3>'
        f"<p><b>Golpes ganadores ({len(won)})</b></p>{_heat(won, f'{label} · ganadores')}"
        f"<p><b>Errores ({len(lost)})</b></p>{_heat(lost, f'{label} · errores')}"
        f"{warn}</div>"
    )


def page_html(
    name: str, match_dir: Path, css: str, names: dict[str, str] | None = None
) -> str | None:
    """The "where points are won and lost" page; ``None`` without review or positions."""
    review = load_review(match_dir)
    pos = load_positions(match_dir)
    if review is None or pos is None:
        return None
    result = collect(live_points(review), pos)
    if result.reviewed == 0:
        return None
    names = names or {}
    cards = [
        _card(names.get(pid, pid), [d for d in result.dots if d.player == pid])
        for pid in PLAYER_IDS
    ]
    pair_cards = [
        _card(
            " y ".join(names.get(pid, pid) for pid in members),
            [d for d in result.dots if d.player in members],
        )
        for members in PAIRS.values()
    ]
    left = result.total - result.reviewed
    pending = f" Faltan {left} por revisar." if left else ""
    note = (
        f"Según los {result.reviewed} puntos que has revisado (de {result.total}).{pending} "
        "Cada mapa muestra dónde estaba el jugador que dio el último golpe: cuanto más rojo, "
        "más puntos. El lado lejano de la pista es aproximado."
    )
    return (
        f'<!DOCTYPE html><html lang="es"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>Dónde se ganan y se pierden los puntos · {escape(name)}</title>"
        f"<style>{css}</style></head><body><main>"
        f'<p><a href="{REPORT_FILE}">← Volver al informe</a></p>'
        "<h1>Dónde se ganan y se pierden los puntos</h1>"
        f'<p class="sub">{escape(note)}</p>'
        f'<h2>Por jugador</h2><div class="grid">{"".join(cards)}</div>'
        f'<h2>Por pareja</h2><div class="grid">{"".join(pair_cards)}</div>'
        "</main></body></html>"
    )


def write_page(
    match_dir: Path, name: str, css: str, names: dict[str, str] | None = None
) -> Path | None:
    html = page_html(name, match_dir, css, names)
    path = match_dir / PAGE_FILE
    if html is None:
        path.unlink(missing_ok=True)  # the review was undone: no stale page
        return None
    path.write_text(html, encoding="utf-8")
    return path
