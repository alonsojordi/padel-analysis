"""Commands of the CLI (orchestration only)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Annotated

import typer

from padel.cli_progress import progress_bar
from padel.core.match import load_match

if TYPE_CHECKING:
    pass

from padel.commands.common import (
    ConfigOption,
    _settings_or_exit,
    _video_or_exit,
)

commands = typer.Typer()


@commands.command("metrics")
def metrics_cmd(
    match: Annotated[str, typer.Argument(help="Partido procesado.")],
    config: ConfigOption = None,
) -> None:
    """Calcula metros recorridos y velocidades, y dibuja los mapas de calor (T-30 a T-32)."""
    from padel.pipeline import PipelineError, compute_match_metrics

    settings = _settings_or_exit(config)
    try:
        with progress_bar("Dibujando mapas de calor") as report:
            text = compute_match_metrics(settings, match, report)
    except PipelineError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(code=1) from None
    typer.echo(text)
    typer.echo(f"Mapas de calor en: {settings.paths.work_dir / match / 'heatmaps'}")


@commands.command("points")
def points_cmd(
    match: Annotated[str, typer.Argument(help="Partido con métricas (padel metrics).")],
    config: ConfigOption = None,
) -> None:
    """Busca el inicio y el final de cada punto a partir del movimiento de los jugadores (T-40)."""
    from padel.pipeline import PipelineError, find_match_points
    from padel.points.segment import clock

    settings = _settings_or_exit(config)
    try:
        found, had_audio = find_match_points(settings, match)
    except PipelineError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(code=1) from None
    if not had_audio:
        typer.echo("Sin audio: uso solo el movimiento de los jugadores (menos fiable).")
    typer.echo(f"Puntos encontrados: {len(found)}")
    for k, p in enumerate(found, 1):
        typer.echo(
            f"  {k:2d}. {clock(p.start)} - {clock(p.end)} ({p.end - p.start:4.1f} s, "
            f"confianza {p.confidence:.0%})"
        )


@commands.command("report")
def report_cmd(
    match: Annotated[str, typer.Argument(help="Partido con métricas (padel metrics).")],
    config: ConfigOption = None,
    clips: Annotated[
        bool, typer.Option("--clips/--sin-clips", help="Crear un clip por punto.")
    ] = True,
    open_browser: Annotated[
        bool, typer.Option("--abrir/--no-abrir", help="Abrir al terminar.")
    ] = True,
) -> None:
    """Crea report.html con los resultados del partido y un clip por punto (versión preliminar)."""
    import webbrowser

    from padel.pipeline import PipelineError, build_report

    settings = _settings_or_exit(config)
    try:
        with progress_bar("Creando clips de los puntos") as report:
            outcome = build_report(settings, match, report, clips)
    except PipelineError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(code=1) from None
    if outcome.clip_warning:
        typer.echo(f"{outcome.clip_warning} Sigo sin clips.", err=True)
    typer.echo(f"Informe: {outcome.path}")
    if open_browser:
        webbrowser.open(outcome.path.as_uri())


@commands.command("web")
def web_cmd(
    port: Annotated[int, typer.Option("--puerto", help="Puerto local de la web.")] = 8000,
    open_browser: Annotated[
        bool, typer.Option("--abrir/--no-abrir", help="Abrir el navegador al arrancar.")
    ] = True,
    config: ConfigOption = None,
) -> None:
    """Abre la web local: lista de partidos e informes. Solo se puede ver desde este ordenador."""
    import webbrowser

    from padel.web.server import create_server

    settings = _settings_or_exit(config)
    try:
        server = create_server(settings, port, resume=True)
    except OSError:
        typer.echo(
            f"El puerto {port} está ocupado. Prueba con otro: padel web --puerto 8001", err=True
        )
        raise typer.Exit(code=1) from None
    url = f"http://localhost:{server.server_address[1]}/"
    typer.echo(f"Web abierta en {url}  (pulsa Ctrl+C para cerrarla)")
    if open_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        typer.echo("Web cerrada.")
    finally:
        server.server_close()


@commands.command("informe-completo")
def full_report_cmd(
    nombre: Annotated[str, typer.Argument(help="Nombre de la carpeta del informe.")],
    partes: Annotated[list[str], typer.Argument(help="Partidos procesados, en orden.")],
    config: ConfigOption = None,
    open_browser: Annotated[
        bool, typer.Option("--abrir/--no-abrir", help="Abrir al terminar.")
    ] = True,
) -> None:
    """Informe de un partido completo grabado en varias partes (necesita padel metrics y points)."""
    import webbrowser

    from padel.report.match_report import build_full_report

    settings = _settings_or_exit(config)
    work = settings.paths.work_dir
    labels = [f"Parte {k}" for k in range(1, len(partes) + 1)]
    try:
        path = build_full_report(work / nombre, nombre, [work / p for p in partes], labels)
    except FileNotFoundError as exc:
        typer.echo(f"Falta calcular las métricas de {exc}: padel metrics", err=True)
        raise typer.Exit(code=1) from exc
    typer.echo(f"Informe: {path}")
    if open_browser:
        webbrowser.open(path.as_uri())


@commands.command("resultado")
def outcome_cmd(
    match: Annotated[str, typer.Argument(help="Partido con puntos (padel points).")],
    sample: Annotated[
        int, typer.Option("--muestra", help="Solo N puntos repartidos por el partido (prueba).")
    ] = 0,
    config: ConfigOption = None,
) -> None:
    """Deduce quién pierde cada punto a partir del último bote de la bola (lento)."""
    from padel.ball.stage import BallMethodError, make_tracker
    from padel.court.calibration import load_calibration
    from padel.court.stabilise import load_motion
    from padel.metrics.positions import load_positions
    from padel.points.audio import AUDIO_FILE, load_hits
    from padel.points.outcome_stage import run_outcomes
    from padel.points.segment import load_points

    settings = _settings_or_exit(config)
    match_dir = settings.paths.work_dir / match
    calibration = load_calibration(match_dir)
    info = load_match(match_dir)
    pos = load_positions(match_dir)
    points = load_points(match_dir)
    wav = match_dir / AUDIO_FILE
    if calibration is None or info is None or pos is None or not points or not wav.is_file():
        typer.echo(
            "Faltan la calibración, las métricas o los puntos: padel metrics y padel points",
            err=True,
        )
        raise typer.Exit(code=1)
    video = _video_or_exit(settings, match_dir, info)
    try:
        tracker = make_tracker("tracknet", settings.paths.models_dir)
    except BallMethodError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(code=1) from exc
    only = None
    if 0 < sample < len(points):
        only = {round(i * (len(points) - 1) / (sample - 1)) + 1 for i in range(sample)}
    with progress_bar("Siguiendo la bola en el final de cada punto") as report:
        rows = run_outcomes(
            match_dir,
            video,
            float(round(info.source.fps)) or 60.0,
            calibration.homography,
            load_motion(match_dir),
            points,
            pos,
            load_hits(wav),
            tracker,
            report,
            only,
        )
    known = [r for r in rows if r.get("winner")]
    typer.echo(f"Puntos con resultado: {len(known)} de {len(rows)}")
