# Plan v0 por iteraciones

Cada tarea termina con: código + tests + `ruff`/`mypy`/`pytest` en verde + nota en `docs/06-resultados-v0.md` si hay números.

## Iteración 0 — Base del proyecto
- **T-01** `pyproject.toml` con `uv`, estructura `src/padel/`, `ruff`, `mypy --strict`, `pytest`, CLI `padel --help` con `typer`.
- **T-02** `config.py` que lee `padel.toml` y valida rutas (deben estar fuera del repo). CI en GitHub Actions (lint, tipos, tests; sin vídeos ni pesos) endurecida según `CLAUDE.md` (repositorio público): `permissions: contents: read`, acciones fijadas por SHA, solo `ubuntu-latest`, sin `pull_request_target`.
- **T-02b** Comprobación de seguridad del repositorio (`scripts/check_repo.py`, en la CI y como hook de pre-commit): falla si hay vídeos, imágenes fuera de `docs/`, Parquet, pesos (`.onnx`, `.pt`…), `padel.toml` o archivos > 5 MB. Añadir `.github/dependabot.yml` (pip y github-actions).
- **T-03** Registro de modelos (`padel models list/download`) con URL, licencia y SHA-256; `THIRD_PARTY.md` actualizado.

Hecho cuando: `uv sync && uv run padel --help` funciona en Windows y la CI pasa.

## Iteración 1 — Vídeo y calibración (F2, F3)
- **T-10** `padel ingest`: `ffprobe` → `meta.json` (fps, resolución, duración, rotación) y proxy 720p.
- **T-11** `court/`: geometría reglamentaria, homografía, error de reproyección, máscara de pista. Tests con homografías sintéticas.
- **T-12** `padel calibrate`: automática si es fiable; si no, línea de saque + central automáticas y 4 clics (ADR 0003); `--manual` como último recurso. Guarda `calibration.json` y una imagen de comprobación con la pista superpuesta.

Hecho cuando: los 3 vídeos están calibrados y la superposición encaja a ojo.

## Iteración 2 — Banco de pruebas de detectores (decisión)
- **T-04** `padel bench`: extrae 200 fotogramas por vídeo y compara RF-DETR Nano/Small (ONNX) frente a YOLOX (envoltorio ONNX propio; RTMDet descartado) en CPU: ms por fotograma, personas detectadas dentro de la máscara, fallos en la pareja lejana.
- **T-05** ADR `docs/decisiones/0004-detector.md` con la elección y los números.

Hecho cuando: hay detector elegido con tiempos medidos en el portátil.

## Iteración 3 — Jugadores (F4)
- **T-20** `padel players`: detectar en un fotograma, clic en cada jugador, asignar `player_id`, equipo y lado → `players.json`.
- **T-21** `padel process --until track`: detección por bloques reanudables + ByteTrack + máscara + asignación de 4 identidades.
- **T-22** Vídeo de depuración opcional con cajas e identidades dibujadas (`--debug-video`), guardado en la carpeta de trabajo.

Hecho cuando: en `identity_checks` > 90 % de identidades correctas en los 3 vídeos.

## Iteración 4 — Posiciones y métricas
- **T-30** Proyección a metros, suavizado e interpolación de huecos.
- **T-31** Métricas físicas y de posicionamiento (definiciones en `04-diseno-tecnico-v0.md` §5) con tests sintéticos.
- **T-32** Mapas de calor por jugador y por pareja.

Hecho cuando: los `distance_checks` dan un error < 15 % para la pareja cercana (anotar el de la lejana).

## Iteración 5 — Puntos
- **T-40** Segmentación heurística de puntos con confianza.
- **T-41** `padel eval` para puntos e identidades frente a `ground_truth/`.

Hecho cuando: ≥ 80 % de los puntos detectados con inicio y fin a ±2 s.

## Iteración 6 — Informe y clips (F7, F11 parcial)
- **T-50** `report.html` autónomo: resumen, por pareja, por jugador, mapas de calor, lista de puntos.
- **T-51** Clips por punto con FFmpeg, enlazados desde el informe.

Hecho cuando: el informe se abre sin conexión y los clips cuadran con los puntos.

## Iteración 7 — Bola (experimental)
- **T-60** Línea base clásica (diferencia de fotogramas + Kalman) y TrackNetV3 preentrenado, detrás de `BallTracker`.
- **T-61** Medir en 3 tramos anotados a mano: % de fotogramas con bola encontrada, por campo (cercano/lejano).

Hecho cuando: hay números para decidir si hace falta ajuste fino o cambiar de cámara.

## Iteración 8 — Cierre de la v0
- **T-70** `docs/06-resultados-v0.md` completo: tiempos, precisión, qué funciona y qué no con la cámara baja frente a la elevada.
- **T-71** Propuesta de siguiente paso: ajuste fino (y dónde entrenar sin GPU), ADR 0005 de stack de la v1.

## Tareas del autor
- Grabar al menos un partido con la cámara elevada (3-4 m) siguiendo `03-guia-grabacion.md`.
- Rellenar `ground_truth/points.csv` de cada vídeo de prueba (inicio, fin y pareja que gana cada punto).
- Responder a `padel eval --sample` (identidades en 20 momentos por vídeo).
