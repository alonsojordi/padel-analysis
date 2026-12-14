"""Command line interface. Orchestration only: logic lives in the library packages."""

from __future__ import annotations

import contextlib
from pathlib import Path
from typing import TYPE_CHECKING, Annotated

import typer

from padel import __version__
from padel.cli_progress import progress_bar
from padel.config import ConfigError, Settings, load_settings, missing_dirs
from padel.core.match import MATCH_FILE, MatchInfo, ingest, list_videos, load_match
from padel.court.calibration import run_calibration
from padel.court.homography import CalibrationError
from padel.models.download import DownloadError, download, is_installed, model_path
from padel.models.registry import REGISTRY, ModelSpec
from padel.video.probe import ProbeError, ToolMissingError
from padel.video.proxy import ProxyError, ProxySettings

if TYPE_CHECKING:
    from padel.video.frames import VideoSource

PARTNER_ALIKE_DISTANCE = 0.3  # colour distance below which partners are told apart badly
COLOUR_COHERENCE_WARN = 0.85  # below this the automatic colours are doubtful (ask the user)

app = typer.Typer(
    name="padel",
    help="Análisis local de vídeos de pádel (v0). Los vídeos nunca salen de este ordenador.",
    no_args_is_help=True,
    add_completion=False,
)


@app.callback()
def _root() -> None:
    """Análisis local de vídeos de pádel (v0). Los vídeos nunca salen de este ordenador."""


@app.command()
def version() -> None:
    """Muestra la versión instalada."""
    typer.echo(f"padel {__version__}")


config_app = typer.Typer(help="Configuración (padel.toml).", no_args_is_help=True)
app.add_typer(config_app, name="config")

ConfigOption = Annotated[
    Path | None,
    typer.Option(
        "--config",
        "-c",
        help="Ruta de padel.toml (por defecto, $PADEL_CONFIG o ./padel.toml).",
    ),
]


@config_app.command("check")
def config_check(config: ConfigOption = None) -> None:
    """Valida padel.toml y comprueba que las carpetas estén fuera del repositorio."""
    try:
        settings = load_settings(config)
    except ConfigError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from None
    typer.echo("padel.toml es válido. Las carpetas están fuera del repositorio.")
    for key in missing_dirs(settings):
        typer.echo(f"Aviso: la carpeta paths.{key} todavía no existe.")


models_app = typer.Typer(help="Pesos de los modelos (registro, descarga y verificación).")
app.add_typer(models_app, name="models")


def _settings_or_exit(config: Path | None) -> Settings:
    try:
        return load_settings(config)
    except ConfigError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from None


def _video_or_exit(settings: Settings, match_dir: Path, info: MatchInfo) -> VideoSource:
    """The original video (T-81) or, for old matches without it, the lightweight copy."""
    from padel.core.match import source_video
    from padel.video.frames import OriginalVideo, ProxyVideo

    source = source_video(info, settings.paths.videos_dir)
    if source is not None:
        return OriginalVideo(source, info.source)
    if info.proxy is not None and (match_dir / info.proxy.file).is_file():
        return ProxyVideo(match_dir / info.proxy.file, info.proxy.digest)
    typer.echo(
        "No encuentro el vídeo original. Déjalo en la carpeta de vídeos o vuelve a importarlo.",
        err=True,
    )
    raise typer.Exit(code=1)


def _calibration_key(info: MatchInfo, video: VideoSource) -> str:
    """Calibrations made on the old copy stay valid: same frames, same pixels."""
    return info.proxy.digest if info.proxy is not None else video.digest()


def _select(names: list[str] | None) -> list[ModelSpec]:
    if not names:
        return list(REGISTRY)
    known = {spec.name: spec for spec in REGISTRY}
    unknown = [n for n in names if n not in known]
    if unknown:
        typer.echo(f"Error: modelos desconocidos: {', '.join(unknown)}", err=True)
        raise typer.Exit(code=1)
    return [known[n] for n in names]


@models_app.command("list")
def models_list(config: ConfigOption = None) -> None:
    """Lista los modelos registrados, su licencia y si están descargados y verificados."""
    if not REGISTRY:
        typer.echo("El registro de modelos está vacío (el detector se elige en T-04).")
        return
    settings = _settings_or_exit(config)
    for spec in REGISTRY:
        state = "instalado" if is_installed(spec, settings.paths.models_dir) else "pendiente"
        typer.echo(f"{spec.name} {spec.version}  [{spec.licence}]  {state}  - {spec.purpose}")


@models_app.command("download")
def models_download(
    names: Annotated[list[str] | None, typer.Argument(help="Modelos (por defecto, todos).")] = None,
    config: ConfigOption = None,
    force: Annotated[bool, typer.Option(help="Descargar aunque ya esté verificado.")] = False,
) -> None:
    """Descarga los pesos y verifica su SHA-256. Única operación con acceso a la red."""
    specs = _select(names)
    if not specs:
        typer.echo("El registro de modelos está vacío: no hay nada que descargar.")
        return
    settings = _settings_or_exit(config)
    failed = False
    for spec in specs:
        try:
            download(spec, settings.paths.models_dir, force=force)
        except DownloadError as exc:
            typer.echo(f"Error: {exc}", err=True)
            failed = True
        else:
            typer.echo(f"{spec.name}: descargado y verificado (SHA-256).")
    if failed:
        raise typer.Exit(code=1)


@app.command("ingest")
def ingest_command(
    video: Annotated[
        Path | None,
        typer.Argument(help="Vídeo a importar. Sin él, importa los vídeos nuevos de videos_dir."),
    ] = None,
    name: Annotated[
        str | None, typer.Option("--nombre", help="Nombre del partido (por defecto, la fecha).")
    ] = None,
    copy: Annotated[
        bool,
        typer.Option("--copia-ligera", hidden=True, help="Crea también la copia de 720p."),
    ] = False,
    config: ConfigOption = None,
) -> None:
    """Importa un vídeo: lee sus datos y extrae el sonido (el vídeo original no se copia)."""
    from padel.points.audio import AUDIO_FILE, extract_audio

    settings = _settings_or_exit(config)
    if video is not None:
        videos = [video]
    elif settings.paths.videos_dir.is_dir():
        videos = list_videos(settings.paths.videos_dir)
    else:
        videos = []
    if not videos:
        typer.echo("No hay vídeos que importar.")
        return
    if name and len(videos) > 1:
        typer.echo("Error: --nombre solo se puede usar con un vídeo.", err=True)
        raise typer.Exit(code=1)

    proxy_settings = ProxySettings(chunk_seconds=settings.processing.chunk_seconds)
    work_dir = settings.paths.work_dir
    work_dir.mkdir(parents=True, exist_ok=True)
    failed = False
    for path in videos:
        typer.echo(f"{path.name}:")

        try:
            with progress_bar("Importando" if not copy else "Creando copia ligera") as report:
                info, created = ingest(
                    path,
                    work_dir,
                    name=name,
                    settings=proxy_settings,
                    progress=report,
                    make_copy=copy,
                )
            wav = work_dir / info.name / AUDIO_FILE
            if not wav.is_file():
                with contextlib.suppress(OSError):
                    extract_audio(path, wav)
        except (ToolMissingError, ProbeError, ProxyError, OSError) as exc:
            typer.echo(f"  Error: {exc}", err=True)
            failed = True
            continue
        state = "importado" if created else "ya estaba importado"
        typer.echo(f"  {state} como '{info.name}' ({info.source.duration_s / 60:.1f} min)")
    if failed:
        raise typer.Exit(code=1)


@app.command("calibrate")
def calibrate_command(
    match: Annotated[
        str | None,
        typer.Argument(help="Partido (nombre de su carpeta). Sin él, calibra los pendientes."),
    ] = None,
    manual: Annotated[bool, typer.Option("--manual", help="Marcar los puntos a mano.")] = False,
    again: Annotated[bool, typer.Option("--repetir", help="Volver a calibrar.")] = False,
    recompute: Annotated[
        bool,
        typer.Option("--recalcular", help="Recalcula con los puntos ya marcados, sin clics."),
    ] = False,
    config: ConfigOption = None,
) -> None:
    """Calibra la pista: automática si es posible y, si no, marcando puntos a mano."""
    settings = _settings_or_exit(config)
    work_dir = settings.paths.work_dir
    if match is not None:
        names = [match]
    elif work_dir.is_dir():
        names = sorted(p.parent.name for p in work_dir.glob(f"*/{MATCH_FILE}"))
    else:
        names = []
    if not names:
        typer.echo("No hay partidos importados. Usa primero: padel ingest")
        return

    from padel.court.manual_ui import mark_points, mark_sides

    failed = False
    for name in names:
        match_dir = work_dir / name
        info = load_match(match_dir)
        if info is None:
            typer.echo(f"{name}: no es un partido importado.", err=True)
            failed = True
            continue
        video = _video_or_exit(settings, match_dir, info)
        try:
            if recompute:
                from padel.court.calibration import recalibrate_from_clicks

                outcome = recalibrate_from_clicks(match_dir, video, _calibration_key(info, video))
                typer.echo(f"{name}: {outcome.message}.")
                if outcome.overlay is not None:
                    typer.echo(f"  Imagen: {outcome.overlay}")
                continue
            with progress_bar("Calibrando pista") as report:
                outcome = run_calibration(
                    match_dir,
                    video,
                    _calibration_key(info, video),
                    manual=manual,
                    force=again,
                    mark_points=mark_points,
                    mark_sides=mark_sides,
                    progress=report,
                )
        except (CalibrationError, OSError) as exc:
            typer.echo(f"{name}: Error: {exc}", err=True)
            failed = True
            continue
        typer.echo(f"{name}: {outcome.message}.")
        if outcome.overlay is not None:
            typer.echo(f"  Comprueba que la pista dibujada encaja: {outcome.overlay}")
        if outcome.calibration is None:
            failed = True
    if failed:
        raise typer.Exit(code=1)


BENCH_MODELS = (
    ("rfdetr-nano", "rfdetr", "rfdetr-nano.onnx"),
    ("rfdetr-small", "rfdetr", "rfdetr-small.onnx"),
    ("yolox-s", "yolox", "yolox-s.onnx"),
    ("yolox-tiny", "yolox", "yolox-tiny.onnx"),
)


@app.command()
def bench(
    match: Annotated[str, typer.Argument(help="Partido calibrado (nombre de su carpeta).")],
    frames: Annotated[int, typer.Option("--fotogramas", help="Fotogramas a probar.")] = 200,
    threads: Annotated[int, typer.Option("--hilos", help="Hilos de CPU (0 = todos).")] = 0,
    views: Annotated[
        str, typer.Option("--vistas", help="completo, mosaicos o completo,mosaicos.")
    ] = "completo,mosaicos",
    config: ConfigOption = None,
) -> None:
    """Compara los detectores de personas que haya en la carpeta de modelos (T-04)."""
    from padel.court.calibration import load_calibration
    from padel.vision.bench import BenchModel, run_bench

    settings = _settings_or_exit(config)
    match_dir = settings.paths.work_dir / match
    info = load_match(match_dir)
    calibration = load_calibration(match_dir) if info else None
    if info is None or calibration is None:
        typer.echo("Importa y calibra antes el partido: padel ingest y padel calibrate", err=True)
        raise typer.Exit(code=1)
    models_dir = settings.paths.models_dir
    models = []
    for name, kind, filename in BENCH_MODELS:
        spec = next((m for m in REGISTRY if m.name == name), None)
        path = model_path(spec, models_dir) if spec else models_dir / filename
        if path.is_file():
            models.append(BenchModel(name=name, kind=kind, path=path))
    if not models:
        typer.echo("No hay modelos en la carpeta de modelos (archivos .onnx).", err=True)
        raise typer.Exit(code=1)
    video = _video_or_exit(settings, match_dir, info)
    with progress_bar("Probando detectores") as report:
        result = run_bench(
            match_dir,
            video,
            calibration.homography,
            models,
            frame_count=frames,
            threads=threads,
            variants=tuple(v.strip() for v in views.split(",")),
            progress=report,
        )
    typer.echo(f"{'modelo':14}{'vista':10}{'ms/foto':>9}{'con 4':>8}{'lejana falta':>14}")
    for r in result.results:
        typer.echo(
            f"{r.model:14}{r.variant:10}{r.ms_mean:9.0f}{r.frames_with_4:8.0%}"
            f"{r.frames_far_pair_missing:14.0%}"
        )
    typer.echo(f"Detalle e imágenes: {match_dir / 'bench'}")


@app.command()
def process(
    match: Annotated[str, typer.Argument(help="Partido calibrado (nombre de su carpeta).")],
    debug_video: Annotated[
        bool,
        typer.Option("--video-depuracion", help="Crea un vídeo con cajas e identidades."),
    ] = False,
    tune: Annotated[
        list[str] | None,
        typer.Option("--ajuste", hidden=True, help="NOMBRE=valor (solo para pruebas)."),
    ] = None,
    config: ConfigOption = None,
) -> None:
    """Detecta a los jugadores y les da una identidad (J1 a J4): detecta y sigue (T-21)."""
    from padel.court.calibration import load_calibration
    from padel.players.debug_video import write_debug_video
    from padel.players.detect_stage import DetectSettings, run_detect
    from padel.players.track_stage import run_track
    from padel.vision.detector import backend_name, open_detector

    settings = _settings_or_exit(config)
    match_dir = settings.paths.work_dir / match
    info = load_match(match_dir)
    calibration = load_calibration(match_dir) if info else None
    if info is None or calibration is None:
        typer.echo("Importa y calibra antes el partido: padel ingest y padel calibrate", err=True)
        raise typer.Exit(code=1)
    model_file = settings.paths.models_dir / "rfdetr-nano.onnx"
    if not model_file.is_file():
        typer.echo("Falta el detector (rfdetr-nano.onnx). Ver scripts/export_rfdetr.py", err=True)
        raise typer.Exit(code=1)
    import os
    import platform
    import time

    from padel.core.match import source_video
    from padel.core.timing import PROFILE_FILE, Timings
    from padel.points.audio import AUDIO_FILE, extract_audio, load_hits
    from padel.points.windows import covered, play_windows, windows_digest

    started = time.perf_counter()
    timings = Timings()
    proc = settings.processing
    video = _video_or_exit(settings, match_dir, info)
    windows = None
    if proc.only_play:
        with timings.measure("buscar_juego_audio"):
            wav = match_dir / AUDIO_FILE
            original = source_video(info, settings.paths.videos_dir)
            if not wav.is_file() and original is not None:
                with contextlib.suppress(OSError):
                    extract_audio(original, wav)
            if wav.is_file():
                windows = play_windows(load_hits(wav), video.duration)
        if windows is None:
            typer.echo("Sin sonido: analizo el vídeo entero.")
        else:
            typer.echo(f"Analizo solo el juego: {covered(windows, video.duration):.0%} del vídeo.")
    with timings.measure("abrir_detector"):
        detector = open_detector(model_file, "rfdetr", proc.threads, proc.detector_backend)
    detector.timings = timings
    detect_settings = DetectSettings(
        detector="rfdetr-nano",
        tiled=True,
        player_fps=proc.player_fps,
        chunk_seconds=proc.chunk_seconds,
        source_fps=info.proxy.fps if info.proxy is not None else round(info.source.fps),
        proxy_digest=video.digest(),
        windows=windows_digest(windows) if windows is not None else "",
    )
    with progress_bar("Buscando jugadores") as report:
        computed = run_detect(
            match_dir,
            video,
            calibration.homography,
            detector,
            detect_settings,
            report,
            windows=windows,
            timings=timings,
        )
    overrides = {k: float(v) for k, v in (t.split("=", 1) for t in tune or [])}
    with timings.measure("seguimiento"):
        tracks = run_track(match_dir, calibration.homography, overrides)
    minutes = video.duration / 60
    elapsed = time.perf_counter() - started
    timings.save(
        match_dir / PROFILE_FILE,
        minutes,
        {
            "cpu": platform.processor(),
            "nucleos_logicos": os.cpu_count(),
            "fps": proc.player_fps,
            "motor": backend_name(detector),
            "lectura": type(video).__name__,
            "solo_juego": windows is not None,
            "fraccion_analizada": round(covered(windows, video.duration), 3)
            if windows is not None
            else 1.0,
            "bloques_calculados": computed,
            "total_s": round(elapsed, 1),
            "total_min_por_min": round(elapsed / 60 / minutes, 3) if minutes else 0.0,
        },
    )
    if computed:
        typer.echo(
            f"Tiempo: {elapsed / 60:.0f} min ({elapsed / 60 / minutes:.1f} min por minuto de vídeo)"
        )
    typer.echo(f"Tramos de juego encontrados: {len(tracks.segments)}")
    for seg in tracks.segments:
        typer.echo(
            f"  {seg.start / 60:5.1f} - {seg.end / 60:5.1f} min "
            f"(vistos {seg.seen_fraction:.0%}, dudosos {seg.doubtful_fraction:.0%})"
        )
    rep = tracks.report
    if rep is not None:
        typer.echo(
            f"Colores de los 4 jugadores encontrados: {'sí' if rep.models_found else 'no'}; "
            f"coherencia de color {rep.colour_coherence:.0%}; dudosos {rep.doubtful_fraction:.0%}; "
            f"tiempo de juego {rep.play_fraction:.0%}"
        )
        typer.echo("  Vistos: " + ", ".join(f"{k} {v:.0%}" for k, v in rep.seen_fraction.items()))
        for pid, cells in rep.hot_cells.items():
            typer.echo(f"  {pid} más tiempo en celdas (x,y metros): " + "; ".join(cells))
        typer.echo(
            "  Distancia de color: " + ", ".join(f"{k} {v}" for k, v in rep.model_distances.items())
        )
        if rep.models_found and rep.colour_coherence < COLOUR_COHERENCE_WARN:
            typer.echo(
                f"  Aviso: el programa no distingue bien a los jugadores por su ropa "
                f"(coherencia {rep.colour_coherence:.0%}). Ayúdale con: "
                f"padel quien {match} --desde-cero"
            )
        for pair in ("J1-J2", "J3-J4"):
            if rep.model_distances.get(pair, 1.0) < PARTNER_ALIKE_DISTANCE:
                typer.echo(
                    f"  Aviso: {pair} visten muy parecido; el programa puede confundirlos "
                    "entre sí. Confirma quién es quién con: padel quien " + match
                )
    if debug_video:
        with progress_bar("Creando vídeo de depuración") as report:
            path = write_debug_video(
                match_dir, video, tracks.result.frames, tracks.segments, report
            )
        typer.echo(f"Vídeo de depuración: {path}")


@app.command("estabilizar")
def stabilise_cmd(
    match: Annotated[str, typer.Argument(help="Partido importado.")],
    reference: Annotated[
        float,
        typer.Option(
            "--referencia",
            help="Segundo en que la cámara está como cuando se calibró (p. ej. el final).",
        ),
    ],
    config: ConfigOption = None,
) -> None:
    """Mide cuánto se ha movido la cámara durante el vídeo, para corregirlo al seguir jugadores."""
    from padel.court.stabilise import drift_summary, estimate_motion, save_motion

    settings = _settings_or_exit(config)
    match_dir = settings.paths.work_dir / match
    info = load_match(match_dir)
    if info is None:
        typer.echo("Importa antes el partido: padel ingest", err=True)
        raise typer.Exit(code=1)
    video = _video_or_exit(settings, match_dir, info)
    with progress_bar("Midiendo el movimiento de la cámara") as report:
        motion = estimate_motion(video, reference, progress=report)
    save_motion(match_dir, motion)
    shift, zoom = drift_summary(motion)
    typer.echo(
        f"Medido en {len(motion.keys)} momentos: movimiento máximo {shift:.0f} px, "
        f"cambio de zoom máximo {zoom:.1%}. Guardado: camera_motion.json"
    )


@app.command("inicio")
def start_cmd(
    match: Annotated[str, typer.Argument(help="Partido importado.")],
    start: Annotated[str, typer.Argument(help="Minuto y segundo del primer punto, p. ej. 6:50.")],
    config: ConfigOption = None,
) -> None:
    """Indica dónde empieza el partido de verdad (si el vídeo empieza con el calentamiento)."""
    from padel.core.start import parse_time, save_start

    settings = _settings_or_exit(config)
    match_dir = settings.paths.work_dir / match
    if load_match(match_dir) is None:
        typer.echo("Importa antes el partido: padel ingest", err=True)
        raise typer.Exit(code=1)
    try:
        seconds = parse_time(start)
    except ValueError:
        typer.echo("Escribe el tiempo como minutos:segundos, por ejemplo 6:50", err=True)
        raise typer.Exit(code=1) from None
    save_start(match_dir, seconds)
    typer.echo(f"El partido empieza en {seconds:.0f} s. Repite: padel metrics y padel points.")


@app.command("colores")
def copy_colours_cmd(
    match: Annotated[str, typer.Argument(help="Partido que aprende los colores.")],
    source: Annotated[
        str, typer.Option("--de", help="Otra parte del mismo partido, ya confirmada con quien.")
    ],
    config: ConfigOption = None,
) -> None:
    """Usa los colores ya aprendidos en otra parte del mismo partido (misma ropa, mismos J)."""
    import shutil

    from padel.court.calibration import load_calibration
    from padel.players.anchors import LOOKS_FILE
    from padel.players.track_stage import run_track

    settings = _settings_or_exit(config)
    work = settings.paths.work_dir
    origin = work / source / LOOKS_FILE
    if not origin.is_file():
        typer.echo(
            f"{source} no tiene colores guardados: confirma antes con padel quien.", err=True
        )
        raise typer.Exit(code=1)
    info = load_match(work / match)
    calibration = load_calibration(work / match) if info else None
    if info is None or calibration is None:
        typer.echo("Procesa antes el partido: padel process", err=True)
        raise typer.Exit(code=1)
    shutil.copyfile(origin, work / match / LOOKS_FILE)
    with progress_bar("Recalculando identidades") as report:
        report(0, 1)
        run_track(work / match, calibration.homography)
        report(1, 1)
    typer.echo("Hecho: identidades recalculadas con los colores de la otra parte.")


@app.command("quien")
def who_is_who_cmd(
    match: Annotated[str, typer.Argument(help="Partido procesado.")],
    count: Annotated[int, typer.Option("--imagenes", help="Cuántas imágenes confirmar.")] = 0,
    from_scratch: Annotated[
        bool,
        typer.Option(
            "--desde-cero",
            help="No te enseña lo que supone el programa: tú dices quién es cada jugador "
            "(y de ahí aprende los colores). Para cuando se confunde mucho.",
        ),
    ] = False,
    reset: Annotated[
        bool, typer.Option("--borrar", help="Olvida las confirmaciones anteriores.")
    ] = False,
    only_images: Annotated[
        bool, typer.Option("--solo-imagenes", help="Solo crea las imágenes, sin preguntar.")
    ] = False,
    config: ConfigOption = None,
) -> None:
    """Confirma quién es quién en unas imágenes (útil si dos compañeros visten igual)."""
    import os

    from padel.court.calibration import load_calibration
    from padel.players.anchors import (
        ANCHOR_DIR,
        ANCHORS_FILE,
        LOOKS_FILE,
        anchor_from_answer,
        choose_anchor_frames,
        export_anchor_images,
        numbered_order,
        save_anchors,
    )
    from padel.players.identity import PLAYER_IDS
    from padel.players.track_stage import load_tracks, run_track

    settings = _settings_or_exit(config)
    match_dir = settings.paths.work_dir / match
    info = load_match(match_dir)
    calibration = load_calibration(match_dir) if info else None
    tracks = load_tracks(match_dir) if info else None
    if info is None or calibration is None or tracks is None:
        typer.echo("Procesa antes el partido: padel process", err=True)
        raise typer.Exit(code=1)
    if reset:
        (match_dir / ANCHORS_FILE).unlink(missing_ok=True)
        (match_dir / LOOKS_FILE).unlink(missing_ok=True)
        for old in (match_dir / ANCHOR_DIR).glob("quien_*.jpg"):
            old.unlink()
        run_track(match_dir, calibration.homography)
        typer.echo("Confirmaciones borradas y partido recalculado.")
        return
    from padel.core.start import load_start

    frames = choose_anchor_frames(
        tracks, count or (6 if from_scratch else 3), load_start(match_dir)
    )
    if not frames:
        typer.echo("No hay momentos con los 4 jugadores bien separados para preguntar.")
        return
    video = _video_or_exit(settings, match_dir, info)
    images = export_anchor_images(match_dir, video, frames, show_ids=not from_scratch)
    if only_images:
        for _, path in images:
            typer.echo(str(path))
        return
    if from_scratch:
        typer.echo(
            "Te enseño imágenes con los jugadores numerados (1 = el de más a la izquierda).\n"
            "Para cada imagen escribe quién es cada número con J1, J2, J3 y J4. Reglas: J1 y J2 "
            "son compañeros de pareja, J3 y J4 la otra pareja, y cada persona siempre la misma "
            "J en todas las imágenes (aunque cambien de lado)."
        )
    else:
        typer.echo(
            "Te enseño imágenes con los jugadores numerados (1 = el de más a la izquierda).\n"
            "Junto a cada número ves la identidad que ha supuesto el programa (J1 a J4)."
        )
    anchors = []
    for n, (frame, path) in enumerate(images, start=1):
        typer.echo(f"\nImagen {n} de {len(images)}: {path}")
        if hasattr(os, "startfile"):
            os.startfile(str(path))  # noqa: S606 - opens the picture for the user
        current = [pid for _, pid, _ in numbered_order(frame)]
        if from_scratch:
            question = "Escribe la J de cada número, de izquierda a derecha (p. ej. J2 J1 J3 J4)"
        else:
            typer.echo("Ahora: " + "  ".join(f"{i}={p}" for i, p in enumerate(current, start=1)))
            question = (
                "Si es correcto pulsa Intro; si no, escribe la identidad de cada número "
                "(p. ej. J2 J1 J3 J4)"
            )
        answer = (
            typer.prompt(question, default="", show_default=False).replace("\ufeff", "").split()
        )
        if not answer and not from_scratch:
            answer = current
        answer = [a.upper() for a in answer]
        if len(answer) != len(current) or sorted(answer) != sorted(PLAYER_IDS):
            typer.echo(
                f"Respuesta no válida ({' '.join(answer)}): usa J1 J2 J3 J4 sin repetir"
                + ("." if from_scratch else ", o solo Intro.")
                + " Salto esta imagen."
            )
            continue
        anchors.append(anchor_from_answer(frame, answer))
    if not anchors:
        typer.echo("Sin confirmaciones: no cambio nada.")
        return
    save_anchors(match_dir, anchors)
    with progress_bar("Recalculando identidades") as report:
        report(0, 1)
        run_track(match_dir, calibration.homography)
        report(1, 1)
    typer.echo("Hecho: identidades recalculadas con tus confirmaciones.")


@app.command("metrics")
def metrics_cmd(
    match: Annotated[str, typer.Argument(help="Partido procesado.")],
    config: ConfigOption = None,
) -> None:
    """Calcula metros recorridos y velocidades, y dibuja los mapas de calor (T-30 a T-32)."""
    import numpy as np

    from padel.metrics.physical import (
        compute_metrics,
        find_pairs,
        flipped_points,
        real_points,
        summary_text,
    )
    from padel.metrics.positions import build_positions, save_positions
    from padel.players.identity import PLAYER_IDS
    from padel.players.track_stage import load_tracks
    from padel.report.heatmap import write_map

    settings = _settings_or_exit(config)
    match_dir = settings.paths.work_dir / match
    info = load_match(match_dir)
    tracks = load_tracks(match_dir) if info else None
    if info is None or tracks is None:
        typer.echo("Procesa antes el partido: padel process", err=True)
        raise typer.Exit(code=1)
    out = match_dir / "heatmaps"
    from padel.core.start import load_start

    pos = build_positions(tracks, load_start(match_dir))
    save_positions(match_dir, pos)
    result = compute_metrics(pos)
    jobs = len(PLAYER_IDS) * 2 + 2 * 2
    done = 0
    with progress_bar("Dibujando mapas de calor") as report:
        for kind, label, points in (
            ("real", "visto desde la cámara", real_points),
            ("giro", "girado por lado", flipped_points),
        ):
            for i, pid in enumerate(PLAYER_IDS):
                x, y = points(pos, i)
                write_map(out / f"{pid}_{kind}.jpg", x, y, f"{pid} · {label}")
                done += 1
                report(done, jobs)
            for a, b in find_pairs(pos):
                ia, ib = PLAYER_IDS.index(a), PLAYER_IDS.index(b)
                xa, ya = points(pos, ia)
                xb, yb = points(pos, ib)
                write_map(
                    out / f"{a}-{b}_{kind}.jpg",
                    np.concatenate([xa, xb]),
                    np.concatenate([ya, yb]),
                    f"{a} y {b} · {label}",
                )
                done += 1
                report(done, jobs)
    text = summary_text(result)
    (match_dir / "metrics.txt").write_text(text, encoding="utf-8")
    typer.echo(text)
    typer.echo(f"Mapas de calor en: {out}")


@app.command("points")
def points_cmd(
    match: Annotated[str, typer.Argument(help="Partido con métricas (padel metrics).")],
    config: ConfigOption = None,
) -> None:
    """Busca el inicio y el final de cada punto a partir del movimiento de los jugadores (T-40)."""
    from padel.metrics.positions import load_positions
    from padel.points.audio import AUDIO_FILE, extract_audio, load_hits
    from padel.points.segment import find_points, save_points, smooth_activity

    settings = _settings_or_exit(config)
    match_dir = settings.paths.work_dir / match
    pos = load_positions(match_dir)
    if pos is None:
        typer.echo("Calcula antes las posiciones: padel metrics", err=True)
        raise typer.Exit(code=1)
    hits = None
    info = load_match(match_dir)
    wav = match_dir / AUDIO_FILE
    if info is not None and not wav.is_file():
        source = settings.paths.videos_dir / info.source_file
        if source.is_file():
            with contextlib.suppress(OSError):
                extract_audio(source, wav)
    if wav.is_file():
        hits = load_hits(wav)
    else:
        typer.echo("Sin audio: uso solo el movimiento de los jugadores (menos fiable).")
    from padel.core.start import load_start

    first = load_start(match_dir)
    found = [p for p in find_points(pos, hits) if p.start >= first]
    save_points(match_dir, found)
    act = smooth_activity(pos)
    rows = ["t,actividad"] + [f"{t:.1f},{a:.2f}" for t, a in zip(pos.t, act, strict=True)]
    (match_dir / "activity.csv").write_text("\n".join(rows) + "\n", encoding="utf-8")
    typer.echo(f"Puntos encontrados: {len(found)}")
    for k, p in enumerate(found, 1):
        typer.echo(
            f"  {k:2d}. {p.start // 60:.0f}:{p.start % 60:04.1f} - "
            f"{p.end // 60:.0f}:{p.end % 60:04.1f} ({p.end - p.start:4.1f} s, "
            f"confianza {p.confidence:.0%})"
        )


@app.command("identidad-sim", hidden=True)
def identity_sim_cmd(
    match: Annotated[str, typer.Argument(help="Partido procesado (con detecciones).")],
    tune: Annotated[
        list[str] | None,
        typer.Option("--ajuste", help="NOMBRE=valor (solo para pruebas)."),
    ] = None,
    config: ConfigOption = None,
) -> None:
    """Prueba de desarrollo: compara métodos de identidad, también con ropa igual simulada."""
    from padel.court.calibration import load_calibration
    from padel.players.identity_sim import compare
    from padel.players.track_stage import tuning

    settings = _settings_or_exit(config)
    match_dir = settings.paths.work_dir / match
    calibration = load_calibration(match_dir)
    if calibration is None:
        typer.echo("Calibra y procesa antes el partido.", err=True)
        raise typer.Exit(code=1)
    overrides = {k: float(v) for k, v in (t.split("=", 1) for t in tune or [])}
    with tuning(overrides):
        results = compare(match_dir, calibration.homography, typer.echo)
    for name, a in results.items():
        typer.echo(
            f"{name}: igual {a.same:.0%} · cubierto {a.covered:.0%} · "
            f"con el mejor renombrado {a.best_relabel:.0%} · "
            f"permitiendo cruzar compañeros {a.partner_swap:.0%}"
        )


@app.command("report")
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

    from padel.core.match import source_video
    from padel.points.segment import load_points
    from padel.report.html import write_report
    from padel.video.clips import ClipError, make_clips
    from padel.video.frames import clip_filter
    from padel.video.proxy import PROXY_NAME, has_filter

    settings = _settings_or_exit(config)
    match_dir = settings.paths.work_dir / match
    info = load_match(match_dir)
    points = load_points(match_dir) if info else None
    original = source_video(info, settings.paths.videos_dir) if info else None
    proxy = match_dir / PROXY_NAME
    clip_source = original or (proxy if proxy.is_file() else None)
    if clips and info is not None and points and clip_source is not None:
        vf = clip_filter(info.source, zscale=has_filter("zscale")) if original else None
        try:
            with progress_bar("Creando clips de los puntos") as report:
                make_clips(match_dir, clip_source, points, info.source.duration_s, report, vf)
        except (ClipError, ToolMissingError) as exc:
            typer.echo(f"{exc} Sigo sin clips.", err=True)
    path = write_report(match_dir, match) if info is not None else None
    if path is None:
        typer.echo("Calcula antes las métricas: padel metrics", err=True)
        raise typer.Exit(code=1)
    typer.echo(f"Informe: {path}")
    if open_browser:
        webbrowser.open(path.as_uri())


@app.command("web")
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
        server = create_server(settings.paths.work_dir, port)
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


@app.command("informe-completo")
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


@app.command("resultado")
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


@app.command("bola", hidden=True)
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


@app.command("regresion")
def regression_cmd(
    matches: Annotated[
        list[str] | None,
        typer.Argument(help="Partidos (por defecto, todos los que tienen referencia)."),
    ] = None,
    save: Annotated[
        bool, typer.Option("--guardar", help="Guarda estos números como nueva referencia.")
    ] = False,
    retrack: Annotated[
        bool,
        typer.Option(
            "--procesar", help="Repite antes el seguimiento (usa las detecciones guardadas)."
        ),
    ] = False,
    tune: Annotated[
        list[str] | None,
        typer.Option("--ajuste", hidden=True, help="NOMBRE=valor (solo para pruebas)."),
    ] = None,
    truth: Annotated[
        str | None,
        typer.Option("--verdad", help="Prepara imágenes y hoja de identidades de este partido."),
    ] = None,
    config: ConfigOption = None,
) -> None:
    """Banco de regresión: identidades, puntos y distancias frente a la referencia guardada."""
    from padel.eval.points_eval import POINTS_TRUTH_FILE
    from padel.eval.regression import (
        BASELINE_FILE,
        IDENTITY_TRUTH_FILE,
        compare,
        export_truth,
        load_baseline,
        measure,
        save_baseline,
    )

    settings = _settings_or_exit(config)
    work = settings.paths.work_dir
    if truth is not None:
        info = load_match(work / truth)
        if info is None:
            typer.echo("Procesa antes el partido: padel process", err=True)
            raise typer.Exit(code=1)
        path = export_truth(work / truth, _video_or_exit(settings, work / truth, info))
        typer.echo(f"Escribe en la columna «person» quién es cada caja (mira las imágenes): {path}")
        return
    names = matches or sorted(
        d.name
        for d in work.iterdir()
        if d.is_dir() and ((d / IDENTITY_TRUTH_FILE).is_file() or (d / POINTS_TRUTH_FILE).is_file())
    )
    overrides = {k: float(v) for k, v in (t.split("=", 1) for t in tune or [])}
    baseline_path = work / BASELINE_FILE
    baseline = load_baseline(baseline_path)
    snapshots = {}
    failed = False
    for name in names:
        try:
            snap = measure(work / name, retrack=retrack, overrides=overrides)
        except FileNotFoundError as err:
            typer.echo(f"{name}: falta {err}", err=True)
            failed = True
            continue
        snapshots[name] = snap
        ident = f"{snap.identity_rate:.0%}" if snap.identity_rate is not None else "sin hoja"
        if snap.identity_skipped:
            ident += f" ({snap.identity_skipped} fotos fuera del juego analizado, no cuentan)"
        points = (
            f"{snap.points_matched}/{snap.points_reference}"
            if snap.points_reference is not None
            else "sin hoja"
        )
        typer.echo(
            f"{name}: identidades {ident} · puntos {points} (detectados {snap.points_detected}) "
            f"· distancias {', '.join(f'{d:.0f}' for d in snap.distances_m)} m"
        )
        if name in baseline:
            problems, warnings = compare(baseline[name], snap)
            for w in warnings:
                typer.echo(f"  Aviso: {w}")
            for p in problems:
                typer.echo(f"  EMPEORA: {p}")
            failed = failed or bool(problems)
        else:
            typer.echo("  (sin referencia guardada)")
    if save:
        save_baseline(baseline_path, {**baseline, **snapshots})
        typer.echo("Referencia guardada.")
    elif failed:
        typer.echo("Hay partidos que empeoran: no fusionar este cambio.", err=True)
        raise typer.Exit(code=1)


@app.command("bola-marcar")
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


@app.command("eval")
def eval_cmd(
    match: Annotated[str, typer.Argument(help="Partido procesado.")],
    sample: Annotated[
        bool, typer.Option("--muestra", help="Genera 20 imágenes para comprobar identidades.")
    ] = False,
    check_points: Annotated[
        bool,
        typer.Option("--puntos", help="Compara los puntos detectados con points_truth.csv."),
    ] = False,
    config: ConfigOption = None,
) -> None:
    """Comprueba las identidades: genera la muestra o calcula el acierto del CSV rellenado."""
    from padel.players.identity_eval import CHECKS_FILE, export_samples, score_checks
    from padel.players.track_stage import load_tracks

    settings = _settings_or_exit(config)
    match_dir = settings.paths.work_dir / match
    if check_points:
        from padel.eval.points_eval import POINTS_TRUTH_FILE, load_truth, score_points
        from padel.points.segment import load_points

        truth_file = match_dir / POINTS_TRUTH_FILE
        found = load_points(match_dir)
        if found is None or not truth_file.is_file():
            typer.echo(
                f"Hacen falta: padel points y {POINTS_TRUTH_FILE} (start_s,end_s).", err=True
            )
            raise typer.Exit(code=1)
        score = score_points(found, load_truth(truth_file))
        typer.echo(
            f"Puntos acertados (inicio y fin a ±2 s): {score.matched} de {score.reference} "
            f"({score.recall:.0%}). Detectados: {score.detected} "
            f"(sobran {score.detected - score.matched})."
        )
        return
    info = load_match(match_dir)
    tracks = load_tracks(match_dir) if info else None
    if info is None or tracks is None:
        typer.echo("Procesa antes el partido: padel process", err=True)
        raise typer.Exit(code=1)
    if sample:
        video = _video_or_exit(settings, match_dir, info)
        path = export_samples(match_dir, video, tracks)
        typer.echo(f"Imágenes y plantilla en: {path.parent}")
        return
    csv_path = match_dir / CHECKS_FILE
    if not csv_path.is_file():
        typer.echo("No hay plantilla. Usa: padel eval PARTIDO --muestra", err=True)
        raise typer.Exit(code=1)
    correct, judged = score_checks(csv_path)
    if judged == 0:
        typer.echo("La plantilla está vacía (ok / mal / no_visible por jugador).")
        return
    typer.echo(f"Identidades correctas: {correct} de {judged} ({correct / judged:.0%})")


def main() -> None:
    """Entry point used by ``python -m padel``."""
    app()
