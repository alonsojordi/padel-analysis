# Análisis de pádel por vídeo

Herramienta local que analiza vídeos de partidos de pádel (dobles) grabados con un móvil y genera estadísticas, puntos fuertes y débiles, consejos y clips para los 4 jugadores. Uso propio y del club primero; posible producto comercial después. Todo se procesa en el ordenador del usuario: los vídeos nunca salen de él.

Fase actual: **v0, prueba de concepto por línea de comandos** sobre 3 vídeos de prueba de 10-20 min.

Documentación (léela cuando la tarea lo requiera; no la cargues entera por defecto):
- Requisitos: `docs/01-requisitos.md`
- Diseño funcional (flujos F1-F12, métricas): `docs/02-diseno-funcional.md`
- Guía de grabación y diagnóstico de cámara: `docs/03-guia-grabacion.md`
- Diseño técnico v0 (pipeline, stack, datos): `docs/04-diseno-tecnico-v0.md`
- Plan v0 por iteraciones (tareas T-xx): `docs/05-plan-v0.md`
- Decisiones: `docs/decisiones/`

## Entorno
- Windows 10/11, CPU Intel/AMD, **sin GPU**. Todo debe funcionar y medirse en CPU.
- Python 3.12 gestionado con `uv`. FFmpeg como binario externo en el PATH.
- Los comandos deben funcionar en PowerShell. Nada de scripts solo-bash. Rutas siempre con `pathlib`.

## Comandos
<!-- Se crean en la iteración 0; mantener esta lista al día -->
- Instalar: `uv sync`
- CLI: `uv run padel --help`
- Tests: `uv run pytest`
- Calidad: `uv run ruff check .` · `uv run ruff format .` · `uv run mypy src`
- Antes de dar una tarea por terminada: `uv run ruff check . && uv run mypy src && uv run pytest`

## Forma de trabajar
- **Drill-me obligatorio:** antes de empezar cada tarea o iteración, haz al usuario una ronda de preguntas a fondo sobre todo lo que hay que hacer (objetivo, alcance, casos límite, dudas de diseño, lo que no está claro en los documentos) y espera sus respuestas antes de implementar.
- Antes de programar algo no trivial, propone un plan breve y cita la tarea (T-xx) y el flujo (F-xx) que cubre.
- Iteraciones pequeñas que funcionen de extremo a extremo. Una rama por tarea: `feat/t-xx-descripcion`, `fix/...`, `chore/...`.
- Commits convencionales en castellano (`feat: añade calibración de pista`).
- Cada cambio de lógica lleva tests con datos sintéticos (trayectorias, homografías). Nunca tests que dependan de los vídeos reales; esos van en `padel eval`.
- Mide antes de optimizar: cualquier cambio en detección o tracking se acompaña de tiempos (`padel bench`) y precisión (`padel eval`).
- **Banco de regresión:** antes de proponer cualquier cambio en detección, seguimiento, identidades o puntos, ejecuta `uv run padel regresion --procesar` en el portátil. Si algún partido empeora (identidades -2 puntos, puntos -1), no se fusiona. Las referencias están en las carpetas de trabajo, fuera del repo.
- Si una decisión de arquitectura cambia, crea un ADR en `docs/decisiones/`.
- Al terminar una iteración, actualiza `docs/06-resultados.md` con números reales.
- Si algo es ambiguo, pregunta antes de inventar.

## Privacidad (obligatorio, no negociable)
- **Nunca** añadir vídeos, fotogramas, clips, resultados de partidos, verdad de referencia ni pesos de modelos al repositorio. Viven en las carpetas de `padel.toml` (fuera del repo). Revisa `.gitignore` antes de cada commit.
- Sin llamadas de red en tiempo de ejecución. La única excepción es `padel models download`, que descarga pesos explícitamente y verifica su SHA-256.
- Sin telemetría ni analítica.
- Los jugadores se identifican en datos y logs por `player_id`. Los nombres solo en `players.json` de la carpeta de trabajo.
- Sin reconocimiento facial ni biométrico: la identidad la asigna el usuario al inicio y se mantiene por tracking.
- Nada de datos personales en mensajes de error ni en logs.
- Las imágenes y clips de jugadores solo los revisa el autor del proyecto. Claude no abre fotogramas de jugadores salvo que el autor lo pida o lo autorice por escrito para esa comprobación concreta; nunca los copia fuera de la carpeta de trabajo ni al repositorio. Para las pruebas automáticas usa solo datos sintéticos.

## Repositorio público (obligatorio)
El repositorio es **público** (para tener CI gratuita). Todo lo que se sube lo puede ver cualquiera. Ver `docs/decisiones/0002-repositorio-publico.md`.
- Nada personal en el repo: ni nombres de jugadores, ni del club, ni rutas locales con el nombre de usuario de Windows, ni capturas o fotogramas de partidos reales. Los tests usan datos sintéticos.
- Ningún secreto, token ni clave. La v0 no necesita ninguno; si alguna vez hace falta, va en variables de entorno locales o en GitHub Secrets, nunca en el código.
- La CI tiene una comprobación que **falla** si aparece un vídeo, imagen fuera de `docs/`, Parquet, peso de modelo, `padel.toml` o un archivo > 5 MB. No la desactives para "que pase".
- Antes de cada commit, revisa `git status` y el diff buscando datos personales.
- Workflows de GitHub Actions:
  - Solo runners estándar (`ubuntu-latest`). Nada de runners grandes: se cobran incluso en repositorios públicos.
  - `permissions: contents: read` a nivel de workflow; ampliar solo por job y si es imprescindible.
  - Disparadores `push` y `pull_request`. **Prohibido** `pull_request_target` y `workflow_run` con código de forks.
  - Acciones de terceros fijadas por SHA completo del commit (con comentario de la versión), no por etiqueta.
  - Sin secretos en la CI.
- No se aceptan contribuciones externas (PR de terceros) mientras no haya licencia definida: complicarían la propiedad del código.
- `LICENSE`: todos los derechos reservados hasta que se decida otra cosa. No cambiarla sin un ADR.

## Licencias de terceros (obligatorio)
- Permitidas para código, librerías y pesos: MIT, BSD, Apache-2.0, ISC, PSF. LGPL solo como binario o librería dinámica externa (FFmpeg). Datos: CC BY 4.0 (con atribución).
- Herramientas **solo de desarrollo** que no se distribuyen con la app (p. ej. `pathspec`, dependencia de mypy): se admite además MPL-2.0. Regístralas en la sección de desarrollo de `THIRD_PARTY.md`.
- **Prohibidas**: AGPL (incluido Ultralytics YOLO y modelos entrenados con él), GPL en código enlazado, CC BY-NC y cualquier licencia "no comercial" o propietaria (incluida la Roboflow PML 1.0 de RF-DETR XL/2XL/Atto/Femto/Pico).
- Se puede **leer** padel_analytics (CC BY-NC-SA) y Padex (GPLv3) como referencia de ideas. **No copiar** su código.
- Antes de añadir una dependencia o un peso: comprueba su licencia en su fuente oficial y regístralo en `THIRD_PARTY.md` (nombre, versión, licencia, URL, para qué se usa).

## Diseño para el usuario
- Todo lo que ve el usuario (CLI, mensajes, informe, futura app) debe ser **minimalista y fácil de usar**: pocas opciones, valores por defecto sensatos, textos claros en castellano y sin jerga técnica.
- Toda tarea que pueda tardar más de unos segundos muestra una **barra de progreso con el tiempo estimado restante** (`padel.cli_progress.progress_bar`). La lógica informa del avance con un callback `progress(done, total)`; la CLI lo pinta.

## Convenciones de código
- Código, identificadores y docstrings en inglés. Documentación, commits y textos para el usuario en castellano.
- Tipado estricto (`mypy --strict` en `src/`). Esquemas de datos con `pydantic`.
- Paquete `src/padel/`. La lógica (`core/`, `vision/`, `metrics/`, `report/`) no depende de la CLI: la app de la v1 la reutilizará.
- Cada modelo de visión detrás de una interfaz (`PlayerDetector`, `Tracker`, `BallTracker`, `PoseEstimator`) para poder cambiarlo sin tocar el resto.
- Coordenadas de pista en metros: `x` de 0 a 10 (ancho), `y` de 0 a 20 (largo), `y = 0` en el fondo de la cámara, red en `y = 10`.
- Las etapas del pipeline escriben su salida en la carpeta del partido y son reanudables: si la salida existe y su configuración no ha cambiado, se salta.
- Procesado por bloques (chunks) con punto de control: un corte o la suspensión del portátil no pierde más de un bloque.
