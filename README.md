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
cd padel-analysis
uv sync
copy padel.toml.example padel.toml   # y edita las rutas (fuera del repositorio)
uv run padel config check             # valida padel.toml
uv run padel models download          # descarga y verifica los pesos
uv run padel --help
git config core.hooksPath .githooks   # activa la comprobación antes de cada commit
```

### Si el repositorio está en una carpeta sincronizada (Google Drive, OneDrive…)
Deja el entorno virtual fuera de la carpeta sincronizada para evitar conflictos y subidas de miles de archivos. Usa una carpeta normal como `C:\padel\venv` (no `AppData`: algunas aplicaciones empaquetadas de Windows desvían lo que se escribe ahí). En PowerShell, una sola vez:
```powershell
[Environment]::SetEnvironmentVariable("UV_PROJECT_ENVIRONMENT", "C:\padel\venv", "User")
```
Abre una terminal nueva y ejecuta `uv sync`. El hook de git usa la misma variable. Ver [documentación de uv](https://docs.astral.sh/uv/concepts/projects/config/#project-environment-path).

En PowerShell 5.1, para ver bien los acentos de los archivos del repo usa `Get-Content -Encoding utf8`.

## Flujo v0
```powershell
uv run padel ingest                   # importa los vídeos nuevos de videos_dir
uv run padel calibrate                # automática; si no es fiable, 4 clics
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
