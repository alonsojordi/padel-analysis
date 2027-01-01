"""Commands of the CLI (orchestration only)."""

from __future__ import annotations

import time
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


@commands.command("bola", hidden=True)
def ball_cmd(
    match: Annotated[str, typer.Argument(help="Partido calibrado.")],
    desde: Annotated[float, typer.Option(help="Segundo donde empieza el tramo.")] = 0.0,
    segundos: Annotated[float, typer.Option(help="Duración del tramo.")] = 30.0,
    etiqueta: Annotated[str, typer.Option(help="Nombre del tramo.")] = "tramo1",
    metodo: Annotated[str, typer.Option(help="clasico o tracknet.")] = "clasico",
    config: ConfigOption = None,
) -> None:
    """Experimento (iteración 7): sigue la bola en un tramo y prepara imágenes para comprobarlo."""
    from padel.ball.stage import BallMethodError, make_tracker, run_ball
    from padel.court.calibration import load_calibration

    settings = _settings_or_exit(config)
    match_dir = settings.paths.work_dir / match
    calibration = load_calibration(match_dir)
    info = load_match(match_dir)
    if calibration is None or info is None:
        typer.echo("Calibra antes el partido.", err=True)
        raise typer.Exit(code=1)
    video = _video_or_exit(settings, match_dir, info)
    try:
        tracker = make_tracker(metodo, settings.paths.models_dir)
    except BallMethodError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(code=1) from exc
    with progress_bar("Siguiendo la bola") as report:
        stats = run_ball(
            match_dir,
            video,
            float(round(info.source.fps)) or 60.0,
            calibration.homography,
            desde,
            segundos,
            etiqueta,
            tracker=tracker,
            progress=report,
        )
    typer.echo(
        f"Fotogramas: {stats.frames} · bola encontrada en {stats.seen_fraction:.0%} "
        f"(cerca {stats.seen_near}/{stats.near_frames}, lejos {stats.seen_far}/{stats.far_frames})"
    )


@commands.command("bola-puntos")
def ball_points_cmd(
    match: Annotated[str, typer.Argument(help="Partido con puntos.")],
    fps: Annotated[float, typer.Option(help="Fotogramas por segundo a analizar.")] = 60.0,
    limite: Annotated[
        float | None, typer.Option(help="Solo los primeros puntos hasta sumar estos segundos.")
    ] = None,
    motor: Annotated[
        str, typer.Option(help="hybrid (gráfica y procesador), cpu u openvino.")
    ] = "hybrid",
    config: ConfigOption = None,
) -> None:
    """Sigue la bola solo dentro de los puntos (usa los revisados si existen)."""
    from padel.pipeline import PipelineError, track_ball_in_points

    settings = _settings_or_exit(config)
    started = time.perf_counter()
    try:
        with progress_bar("Siguiendo la bola en los puntos") as report:
            result = track_ball_in_points(settings, match, fps, report, limite, motor)
    except PipelineError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(code=1) from exc
    done = result.get("pieces_done", {})
    spots = sum(len(v) for v in done.values()) if isinstance(done, dict) else 0
    typer.echo(
        f"Bola localizada en {spots} fotogramas · {time.perf_counter() - started:.0f} s · "
        "guardado en ball_points.json"
    )


@commands.command("bola-marcar")
def ball_label_cmd(
    match: Annotated[str, typer.Argument(help="Partido procesado.")],
    clips: Annotated[int, typer.Option("--tramos", help="Cuántos tramos de 3 s marcar.")] = 40,
    config: ConfigOption = None,
) -> None:
    """Marca a mano dónde está la pelota (un clic por imagen) para enseñar al programa."""
    from padel.ball.labeling import (
        LABEL_FPS,
        LABELS_FILE,
        Image,
        choose_clips,
        clip_done,
        load_labels,
        run_labeling,
        tile_spans,
    )
    from padel.eval.points_eval import POINTS_TRUTH_FILE, load_truth
    from padel.players.track_stage import load_tracks
    from padel.points.segment import load_points

    settings = _settings_or_exit(config)
    match_dir = settings.paths.work_dir / match
    info = load_match(match_dir)
    if info is None:
        typer.echo("Importa y procesa antes el partido: padel ingest / padel process", err=True)
        raise typer.Exit(code=1)
    spans: list[tuple[float, float]] = []
    truth_file = match_dir / POINTS_TRUTH_FILE
    found = load_points(match_dir)
    tracks = load_tracks(match_dir)
    if truth_file.is_file():
        spans = load_truth(truth_file)
    elif found:
        spans = [(p.start, p.end) for p in found]
    elif tracks is not None:
        spans = [(s.start, s.end) for s in tracks.segments]
    if not spans:
        typer.echo("No hay puntos ni tramos de juego: ejecuta antes padel process.", err=True)
        raise typer.Exit(code=1)
    video = _video_or_exit(settings, match_dir, info)
    length = 3.0

    def frames_of(start: float) -> list[tuple[float, Image]]:
        return list(video.window(start, length, LABEL_FPS))

    labels_path = match_dir / LABELS_FILE
    labels = load_labels(labels_path)
    pending = [t for t in tile_spans(spans) if not clip_done(labels, t)]
    already = sum(1 for t in tile_spans(spans) if clip_done(labels, t))
    starts = choose_clips(pending, max(clips - already, 0))
    if not starts:
        typer.echo(f"Ya tienes {already} tramos marcados: con {clips} basta. Más: --tramos N")
        return
    typer.echo(f"Tramos marcados: {already}. Faltan {len(starts)} para llegar a {clips}.")
    total = run_labeling(frames_of, starts, labels_path)
    typer.echo(f"Marcas guardadas: {total}. Puedes cerrar y seguir otro día: se reanuda solo.")
