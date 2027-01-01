"""Where points are won and lost (task C1, flow F8).

Uses only the points the user has reviewed (who hit last and how the point ended) and the
smoothed player positions. It does not need the ball: the position is that of the player who
hit last, a short time before the point ends. A dot is green when the point ended with a winning
shot and red when it ended with an error (forced or not).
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
from padel.report.heatmap import render_dots

PLAYER_IDS = ("J1", "J2", "J3", "J4")
PAIRS = {"A": ("J1", "J2"), "B": ("J3", "J4")}
# The last hit happens before the point ends (the end includes the ball dying down). The
# position is the median over this window before the end. To be checked with real reviewed data.
WINDOW_FROM_END_S = (2.0, 0.5)
MIN_POINTS = 10  # below this the map is shown with a "few data" warning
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


def _image(dots: list[Dot], title: str) -> bytes:
    won = sum(d.won for d in dots)
    sub = f"{won} ganadores · {len(dots) - won} errores"
    img = render_dots([(d.x, d.y, d.won) for d in dots], title, sub)
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 90])
    if not ok:
        raise OSError("No se pudo crear la imagen")
    return buf.tobytes()


def _card(title: str, dots: list[Dot], names: dict[str, str]) -> str:
    uri = "data:image/jpeg;base64," + base64.b64encode(_image(dots, title)).decode("ascii")
    warn = ""
    if len(dots) < MIN_POINTS:
        warn = f'<p class="note">Pocos datos ({len(dots)}): tómalo como orientación.</p>'
    label = escape(names.get(title, title))
    return f'<div class="card"><h3>{label}</h3><img src="{uri}" alt="{label}">{warn}</div>'


def section_html(match_dir: Path, names: dict[str, str] | None = None) -> str:
    """The report section; empty text when there is no review or no positions yet."""
    review = load_review(match_dir)
    pos = load_positions(match_dir)
    if review is None or pos is None:
        return ""
    result = collect(live_points(review), pos)
    if result.reviewed == 0:
        return ""
    names = names or {}
    cards = [_card(pid, [d for d in result.dots if d.player == pid], names) for pid in PLAYER_IDS]
    left = result.total - result.reviewed
    pending = f" Faltan {left} por revisar." if left else ""
    note = (
        f"Según los {result.reviewed} puntos que has revisado (de {result.total}).{pending} "
        "Verde: punto ganado con un golpe ganador. Rojo: punto perdido por un error. "
        "El sitio es donde estaba el jugador que dio el último golpe. "
        "El lado lejano es aproximado."
    )
    return (
        "<section><h2>Dónde se ganan y se pierden los puntos</h2>"
        f'<p class="note">{escape(note)}</p><div class="grid">{"".join(cards)}</div></section>'
    )
