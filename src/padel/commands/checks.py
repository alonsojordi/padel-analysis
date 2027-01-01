"""Commands of the CLI (orchestration only)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Annotated

import typer

from padel.cli_progress import progress_bar
from padel.core.match import load_match
from padel.models.download import model_path
from padel.models.registry import REGISTRY

if TYPE_CHECKING:
    pass

from padel.commands.common import (
    ConfigOption,
    _settings_or_exit,
    _video_or_exit,
)

commands = typer.Typer()

BENCH_MODELS = (
    ("rfdetr-nano", "rfdetr", "rfdetr-nano.onnx"),
    ("rfdetr-small", "rfdetr", "rfdetr-small.onnx"),
    ("yolox-s", "yolox", "yolox-s.onnx"),
    ("yolox-tiny", "yolox", "yolox-tiny.onnx"),
)


@commands.command()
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


@commands.command("regresion")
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


@commands.command("eval")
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
