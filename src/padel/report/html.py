"""Single-file preliminary HTML report of a match (T-50, early version).

Reads only existing outputs of the match folder (positions, points, heat maps). The page is
self-contained: images are embedded, there is no network access and no external script.
"""

from __future__ import annotations

import base64
import json
from html import escape
from pathlib import Path

from padel.metrics.physical import MatchMetrics, PairMetrics, PlayerMetrics, compute_metrics
from padel.metrics.positions import load_positions
from padel.points.segment import Point, load_points
from padel.report.insights import PlayerNotes, key_points, pair_notes, player_notes
from padel.report.won_lost import PAGE_FILE as WON_LOST_PAGE
from padel.report.won_lost import write_page as write_won_lost
from padel.video.clips import CLIPS_DIR, clip_name

REPORT_FILE = "report.html"
NAMES_FILE = "player_names.json"  # optional, in the match folder only: {"J1": "Name", ...}
HEATMAP_DIR = "heatmaps"
KMH = 3.6

WARNING = (
    "Versión preliminar. Algunos números todavía se van a afinar: la velocidad punta y los "
    "sprints pueden salir inflados, la pareja del fondo es menos precisa y la calibración de "
    "la pista se está corrigiendo."
)

_CSS = """
body{font-family:system-ui,Segoe UI,sans-serif;margin:0;background:#f6f7f5;color:#222;
font-size:18px;line-height:1.5}
main{max-width:980px;margin:0 auto;padding:24px 16px 64px}
h1{font-size:1.7rem;margin:0 0 4px}h2{font-size:1.3rem;margin:40px 0 12px}
.sub{color:#666;margin:0 0 20px}
.warn{background:#fff4d6;border-left:5px solid #e0a800;padding:12px 16px;border-radius:6px}
.tiles{display:flex;gap:12px;flex-wrap:wrap}
.tile{background:#fff;border-radius:10px;padding:14px 20px;min-width:140px}
.tile b{display:block;font-size:1.6rem}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:16px}
.card{background:#fff;border-radius:10px;padding:16px}
.card h3{margin:0 0 8px}.card img{width:100%;border-radius:6px}
.card dl{display:grid;grid-template-columns:1fr auto;gap:2px 12px;margin:8px 0;font-size:.95rem}
.card dt{color:#666}.card dd{margin:0;text-align:right}
.note{color:#a35b00;font-size:.85rem}
table{width:100%;border-collapse:collapse;background:#fff;border-radius:10px;overflow:hidden}
th,td{padding:8px 12px;text-align:left}tr:nth-child(even){background:#f6f7f5}
.low{color:#a35b00}
.tabs{margin:0 0 12px}.tabs button{font:inherit;padding:6px 14px;border:1px solid #bbb;
background:#fff;border-radius:20px;cursor:pointer}.tabs button.on{background:#222;color:#fff}
.hide{display:none}
.good li::marker{content:"✔ ";color:#2e7d32}
.bad li::marker{content:"▲ ";color:#a35b00}
.card ul{padding-left:20px;margin:6px 0;font-size:.95rem}
details{background:#fff;border-radius:10px;padding:12px 16px}
"""

_JS = """
function show(kind){document.querySelectorAll('[data-kind]').forEach(function(e){
e.classList.toggle('hide',e.dataset.kind!==kind)});
document.querySelectorAll('.tabs button').forEach(function(b){
b.classList.toggle('on',b.dataset.k===kind)})}
"""


def load_names(match_dir: Path) -> dict[str, str]:
    """Optional display names per player id. Missing or unreadable file means no names."""
    path = match_dir / NAMES_FILE
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {str(k): str(v).strip() for k, v in data.items() if str(v).strip()}


def _clock(seconds: float) -> str:
    m, s = divmod(round(seconds), 60)
    return f"{m}:{s:02d}"


def _embed(path: Path) -> str | None:
    if not path.is_file():
        return None
    data = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:image/jpeg;base64,{data}"


def _maps(match_dir: Path, stem: str) -> str:
    """Both versions of a heat map; the page script shows one at a time."""
    out = []
    for kind in ("giro", "real"):
        uri = _embed(match_dir / HEATMAP_DIR / f"{stem}_{kind}.jpg")
        if uri:
            hidden = "" if kind == "giro" else " hide"
            out.append(
                f'<img data-kind="{kind}" class="{hidden.strip()}" src="{uri}" '
                f'alt="Mapa de calor de {escape(stem)}">'
            )
    return "".join(out) or '<p class="note">Sin mapa de calor (ejecuta padel metrics).</p>'


def _notes(n: PlayerNotes) -> str:
    out = ""
    if n.strengths:
        out += '<ul class="good">' + "".join(f"<li>{escape(t)}</li>" for t in n.strengths) + "</ul>"
    if n.weaknesses:
        out += '<ul class="bad">' + "".join(f"<li>{escape(t)}</li>" for t in n.weaknesses) + "</ul>"
    return out


def _player_card(
    match_dir: Path, p: PlayerMetrics, group: list[PlayerMetrics], names: dict[str, str]
) -> str:
    note = '<p class="note">Mitad lejana: menos precisa.</p>' if p.far_half else ""
    return (
        f'<div class="card"><h3>{escape(names.get(p.player_id, p.player_id))}</h3>'
        f"{_maps(match_dir, p.player_id)}"
        f"<dl><dt>Distancia</dt><dd>{p.distance_m:.0f} m</dd>"
        f"<dt>Tiempo de juego</dt><dd>{p.seconds / 60:.1f} min</dd>"
        f"<dt>Velocidad media</dt><dd>{p.mean_speed_mps * KMH:.1f} km/h</dd>"
        f"<dt>Velocidad punta*</dt><dd>{p.top_speed_mps * KMH:.1f} km/h</dd>"
        f"<dt>Sprints*</dt><dd>{p.sprints}</dd>"
        f"<dt>En la red</dt><dd>{p.net_pct:.0f} %</dd>"
        f"<dt>Zona intermedia</dt><dd>{p.transition_pct:.0f} %</dd>"
        f"<dt>Al fondo</dt><dd>{p.back_pct:.0f} %</dd></dl>{note}"
        f"{_notes(player_notes(p, group))}</div>"
    )


def _pair_card(match_dir: Path, q: PairMetrics, names: dict[str, str]) -> str:
    a, b = q.players
    note = '<p class="note">Mitad lejana: menos precisa.</p>' if q.far_half else ""
    return (
        f'<div class="card"><h3>Pareja {escape(names.get(a, a))} y {escape(names.get(b, b))}</h3>'
        f"{_maps(match_dir, f'{a}-{b}')}"
        f"<dl><dt>Distancia entre ellos</dt><dd>{q.mean_distance_m:.1f} m</dd>"
        f"<dt>Juntos en paralelo</dt><dd>{q.parallel_pct:.0f} %</dd></dl>{note}"
        f"{_notes(pair_notes(q))}</div>"
    )


def _points_table(points: list[Point], clips_dir: Path | None) -> str:
    if not points:
        return "<p>No se han detectado puntos.</p>"
    rows = []
    for k, p in enumerate(points, 1):
        low = p.confidence < 0.5
        flag = ' class="low"' if low else ""
        name = clip_name(k)
        has_clip = clips_dir is not None and (clips_dir / name).is_file()
        link = f'<a href="{CLIPS_DIR}/{name}">Ver</a>' if has_clip else ""
        rows.append(
            f"<tr{flag}><td>{k}</td><td>{_clock(p.start)} - {_clock(p.end)}</td>"
            f"<td>{p.end - p.start:.0f} s</td><td>{p.confidence:.0%}"
            f"{' (revisar)' if low else ''}</td><td>{link}</td></tr>"
        )
    return (
        "<table><tr><th>Punto</th><th>Momento del vídeo</th><th>Duración</th>"
        "<th>Fiabilidad</th><th>Clip</th></tr>" + "".join(rows) + "</table>"
    )


def render_report(
    name: str,
    metrics: MatchMetrics,
    points: list[Point] | None,
    match_dir: Path,
    extra_html: str = "",
    show_points_table: bool = True,
) -> str:
    """Build the full HTML text. Pure apart from reading the heat map images."""
    pts = points or []
    mean_len = sum(p.end - p.start for p in pts) / len(pts) if pts else 0.0
    tiles = [("Puntos detectados", str(len(pts)) if points is not None else "—")]
    if pts:
        tiles.append(("Duración media del punto", f"{mean_len:.0f} s"))
    tiles.append(
        ("Tiempo de juego", f"{max((p.seconds for p in metrics.players), default=0) / 60:.0f} min")
    )
    tiles_html = "".join(f'<div class="tile"><b>{v}</b>{escape(k)}</div>' for k, v in tiles)
    names = load_names(match_dir)
    keys = key_points(metrics, points, lambda pid: names.get(pid, pid))
    keys_html = (
        "<h3>Lo más destacado</h3><ul>" + "".join(f"<li>{escape(k)}</li>" for k in keys) + "</ul>"
        if keys
        else ""
    )
    pairs = "".join(_pair_card(match_dir, q, names) for q in metrics.pairs)
    players = "".join(_player_card(match_dir, p, metrics.players, names) for p in metrics.players)
    pairs_section = f'<h2>Por pareja</h2><div class="grid">{pairs}</div>' if pairs else ""
    points_section = (
        f"<h2>Puntos del partido</h2>{_points_table(pts, match_dir / CLIPS_DIR)}"
        if show_points_table
        else ""
    )
    return f"""<!doctype html>
<html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Partido {escape(name)}</title><style>{_CSS}</style></head><body><main>
<h1>Partido {escape(name)}</h1>
<p class="sub">Informe generado en tu ordenador. No se ha subido nada.</p>
<p class="warn">{escape(WARNING)}</p>
<h2>Resumen</h2><div class="tiles">{tiles_html}</div>
{keys_html}
<h2>Mapas de calor</h2>
<div class="tabs"><button class="on" data-k="giro" onclick="show('giro')">Girado por lado</button>
<button data-k="real" onclick="show('real')">Visto desde la cámara</button></div>
<p class="sub">«Girado por lado» junta las dos mitades de la pista para comparar a todos
en el mismo sitio.</p>
{pairs_section}
<h2>Por jugador</h2><div class="grid">{players}</div>
<p class="note">* Estos dos datos pueden salir inflados todavía.</p>
{extra_html}
<h2>¿Qué significa cada dato?</h2>
<details><summary>Ver explicaciones</summary><ul>
<li><b>Distancia:</b> metros que ha recorrido el jugador mientras se jugaba.</li>
<li><b>Velocidad media y punta:</b> lo rápido que se mueve; la punta es la más alta.</li>
<li><b>Sprints:</b> arrancadas rápidas de al menos medio segundo.</li>
<li><b>En la red / zona intermedia / al fondo:</b> reparto del tiempo según la distancia
a la red.</li>
<li><b>Juntos en paralelo:</b> tiempo en que los dos de la pareja están a la misma altura.</li>
<li><b>Mapa de calor:</b> cuanto más rojo, más tiempo ha estado el jugador en ese sitio.</li>
<li><b>Fiabilidad de un punto:</b> lo seguro que está el programa de que ese punto es real.</li>
</ul></details>
{points_section}
</main><script>{_JS}</script></body></html>
"""


def write_report(match_dir: Path, name: str, points: list[Point] | None = None) -> Path | None:
    """Write ``report.html`` in the match folder. ``None`` if positions are missing.

    ``points`` are the reviewed points; without them the detected ones are used.
    """
    pos = load_positions(match_dir)
    if pos is None:
        return None
    shown = points if points is not None else load_points(match_dir)
    page = write_won_lost(match_dir, name, _CSS, load_names(match_dir))
    link = (
        f'<h2>Dónde se ganan y se pierden los puntos</h2><p><a href="{WON_LOST_PAGE}">'
        "Ver los mapas de golpes ganadores y errores</a> (según los puntos que has revisado).</p>"
        if page is not None
        else ""
    )
    html = render_report(name, compute_metrics(pos), shown, match_dir, extra_html=link)
    path = match_dir / REPORT_FILE
    path.write_text(html, encoding="utf-8")
    return path
