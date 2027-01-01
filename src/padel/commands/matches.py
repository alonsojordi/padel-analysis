"""Commands of the CLI (orchestration only)."""

from __future__ import annotations

import contextlib
from pathlib import Path
from typing import TYPE_CHECKING, Annotated

import typer

from padel.cli_progress import progress_bar
from padel.core.match import MATCH_FILE, ingest, list_videos, load_match
from padel.court.calibration import run_calibration
from padel.court.homography import CalibrationError
from padel.video.probe import ProbeError, ToolMissingError
from padel.video.proxy import ProxyError, ProxySettings

if TYPE_CHECKING:
    pass

from padel.commands.common import (
    COLOUR_COHERENCE_WARN,
    PARTNER_ALIKE_DISTANCE,
    ConfigOption,
    _calibration_key,
    _settings_or_exit,
    _video_or_exit,
)

commands = typer.Typer()


@commands.command("ingest")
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


@commands.command("calibrate")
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


@commands.command()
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
    from padel.pipeline import PipelineError, detect_and_track
    from padel.players.debug_video import write_debug_video

    settings = _settings_or_exit(config)
    match_dir = settings.paths.work_dir / match
    overrides = {k: float(v) for k, v in (t.split("=", 1) for t in tune or [])}
    try:
        with progress_bar("Buscando jugadores") as report:
            outcome = detect_and_track(settings, match, report, overrides)
    except PipelineError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(code=1) from None
    video, tracks, minutes, elapsed = (
        outcome.video,
        outcome.tracks,
        outcome.minutes,
        outcome.elapsed_s,
    )
    if outcome.play_fraction is None:
        typer.echo("Sin sonido: analizo el vídeo entero.")
    else:
        typer.echo(f"Analizo solo el juego: {outcome.play_fraction:.0%} del vídeo.")
    if outcome.computed:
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


@commands.command("estabilizar")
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


@commands.command("inicio")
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


@commands.command("colores")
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


@commands.command("quien")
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


@commands.command("identidad-sim", hidden=True)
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
