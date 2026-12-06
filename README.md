# Análisis de pádel por vídeo

Analiza partidos de pádel grabados con el móvil y genera estadísticas de posicionamiento, físico, puntos y clips para los 4 jugadores. Todo en local: los vídeos no salen del ordenador.

Estado: **v0 (prueba de concepto por línea de comandos)**.

## Requisitos
- Windows 10/11 (CPU, sin GPU necesaria)
- [uv](https://docs.astral.sh/uv/) (gestiona Python 3.12 y las dependencias)
- [FFmpeg](https://ffmpeg.org/download.html) en el PATH
- Git

## Puesta en marcha
```powershell
git clone <url-del-repo>
cd padel-analisis
uv sync
copy padel.toml.example padel.toml   # y edita las rutas
uv run padel models download          # descarga y verifica los pesos
uv run padel --help
```

## Flujo v0
```powershell
uv run padel ingest   C:\padel\videos\partido1.mp4 --name partido1
uv run padel calibrate partido1        # marcar puntos de la pista
uv run padel players   partido1        # asignar los 4 jugadores
uv run padel process   partido1        # detección, tracking, puntos, métricas
uv run padel report    partido1        # informe HTML + clips
uv run padel eval      partido1        # comparar con la verdad de referencia
```
Los comandos se crean durante la v0 (ver `docs/05-plan-v0.md`).

## Carpetas (fuera del repositorio)
Definidas en `padel.toml`:
- `videos_dir`: vídeos originales (no se modifican)
- `work_dir`: un directorio por partido con calibración, datos, informe y clips
- `models_dir`: pesos de los modelos

## Documentación
Ver `docs/`. Licencias de terceros en `THIRD_PARTY.md`.

## Privacidad
Se graba a otras personas: informa a los jugadores y pide su consentimiento antes de grabar y analizar. Este repositorio es público y nunca contiene vídeos, imágenes de partidos, resultados ni datos de jugadores.

## Licencia
Código publicado solo para consulta: todos los derechos reservados (ver `LICENSE`). No se aceptan contribuciones externas por ahora.
