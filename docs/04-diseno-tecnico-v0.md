# Diseño técnico v0 — prueba de concepto

Fecha: 6 dic 2026 · Relacionado: `02-diseno-funcional.md`, `decisiones/0001-modelos.md`

## 1. Objetivo de la v0
Una CLI en Python que, a partir de un vídeo, una calibración manual de pista y la asignación de los 4 jugadores, genere:
1. Trayectorias de los 4 jugadores en metros sobre la pista.
2. Métricas físicas y de posicionamiento (distancia, velocidades, sprints, mapas de calor, % tiempo red/transición/fondo, distancia entre compañeros).
3. Segmentación de puntos (inicio y fin) por heurística.
4. Seguimiento de bola **experimental** (opcional).
5. Informe HTML autónomo y clips por punto.
6. Medidas de tiempo de proceso y de precisión frente a una verdad de referencia anotada a mano.

No es objetivo de la v0: tipo de golpe, ganadores/errores, consejos con LLM, interfaz gráfica, móvil.

## 2. Stack
| Pieza | Elección | Licencia | Notas |
|---|---|---|---|
| Lenguaje y entorno | Python 3.12 + `uv` | PSF / MIT-Apache | `rfdetr` y `supervision` requieren Python ≥ 3.10 |
| Calidad | `ruff`, `mypy --strict`, `pytest` | MIT | |
| CLI | `typer` | MIT | |
| Config y esquemas | `pydantic` + TOML (`tomllib`) | MIT | |
| Vídeo | OpenCV (lectura y dibujo) + FFmpeg externo (proxies, clips) | Apache-2.0 / LGPL binario | FFmpeg nunca enlazado, solo invocado |
| Inferencia CPU | ONNX Runtime | MIT | Exportar modelos a ONNX cuando sea posible |
| Detección de jugadores | **Candidato A:** RF-DETR Nano/Small (COCO, clase persona). **Candidato B:** YOLOX o RTMDet vía `rtmlib` | Apache-2.0 | Se elige en T-04 midiendo velocidad y acierto en CPU (ADR 0004) |
| Tracking | ByteTrack (implementación de `supervision` o del paquete `trackers` de Roboflow) | MIT / Apache-2.0 | Verificar licencia y API de la versión instalada |
| Asignación de identidades | Algoritmo húngaro (`scipy`) sobre 4 identidades fijas | BSD | |
| Calibración | Homografía con `cv2.findHomography` (RANSAC) | Apache-2.0 | |
| Bola (experimental) | TrackNetV3 preentrenado + línea base clásica (diferencia de fotogramas + Kalman) | MIT (verificar LICENSE) | Entrenado en bádminton: esperar resultados flojos sin ajuste |
| Datos | `pandas` + `pyarrow` (Parquet) | BSD / Apache-2.0 | |
| Informe | `jinja2` + `plotly` (HTML autónomo, sin CDN) | BSD / MIT | Sin recursos externos en el HTML |
| Pose (no v0) | RTMPose vía `rtmlib` | Apache-2.0 | v2-v3 |

## 3. Sistema de coordenadas y calibración
- Pista: `x` ∈ [0, 10] m (ancho), `y` ∈ [0, 20] m (largo). `y = 0` es el fondo donde está la cámara; red en `y = 10`; líneas de saque en `y = 3,05` y `y = 16,95`; línea central de saque en `x = 5`.
- Puntos de referencia marcables (los que se vean; mínimo 4 no colineales, recomendado ≥ 6):
  `FL, FR` (esquinas del fondo lejano) · `FSL, FST, FSR` (línea de saque lejana: izquierda, T, derecha) · `NL, NR` (red en el suelo, laterales) · `NSL, NST, NSR` (línea de saque cercana) · `CL, CR` (esquinas del fondo cercano, si se ven).
- `padel calibrate` abre una ventana de OpenCV sobre un fotograma, el usuario marca los puntos y se guarda `calibration.json` con la homografía, los puntos y el **error de reproyección** (aviso si > 1 % del ancho de la imagen).
- Si el vídeo se grabó con gran angular, guardar además parámetros de distorsión (fase posterior; en v0 se asume objetivo normal).
- La máscara de pista (polígono proyectado + margen de 1,5 m fuera de las paredes para salidas de pared) filtra personas fuera de pista y de pistas vecinas.

## 4. Pipeline
Cada etapa lee la salida de la anterior y escribe la suya en `work_dir/<partido>/`. Si la salida existe y el hash de su configuración coincide, se salta (reanudable).

| # | Etapa | Entrada | Salida | Notas |
|---|---|---|---|---|
| 0 | `ingest` | vídeo | `meta.json`, `proxy.mp4` | `ffprobe`: fps, resolución, duración, rotación. Proxy 720p para revisión. El original no se copia. |
| 1 | `calibrate` | fotograma | `calibration.json` | Manual |
| 2 | `players` | fotograma | `players.json` | Detecta personas, el usuario hace clic en cada jugador y le asigna `player_id`, equipo (`near`/`far`) y lado (`drive`/`reves`) |
| 3 | `detect` | vídeo | `detections/chunk_XXXX.parquet` | Muestreo a `player_fps`, por bloques de `chunk_seconds` con punto de control |
| 4 | `track` | detecciones | `tracks.parquet` | ByteTrack → filtro por máscara → asignación a las 4 identidades (continuidad + campo + lado). Marca huecos y cambios de identidad dudosos |
| 5 | `project` | tracks | `positions.parquet` | Punto de apoyo = centro inferior de la caja → homografía → metros. Suavizado (Savitzky-Golay o Kalman) e interpolación de huecos ≤ 1 s |
| 6 | `ball` (opcional) | vídeo | `ball.parquet` | Solo si `[ball] enabled = true` |
| 7 | `points` | posiciones (+ bola) | `points.json` | Heurística: el punto empieza cuando el sacador se coloca tras la línea de saque y los demás en posición, y acaba con una pausa de movimiento colectivo o recolocación. Cada punto lleva confianza |
| 8 | `metrics` | posiciones + puntos | `metrics.json` | Por jugador, por pareja y por punto |
| 9 | `report` | todo | `report.html`, `clips/` | Clips por punto con FFmpeg (copia de flujo cuando sea posible, sin recodificar) |
| — | `eval` | salidas + `ground_truth/` | `eval.json` | Precisión frente a la anotación manual |
| — | `bench` | vídeo | `bench.json` | Tiempos por etapa y por fotograma |

`padel process <partido>` ejecuta 3→9 en orden.

## 5. Métricas v0
Definiciones (todas en `metrics/`, con tests sintéticos):
- **Distancia recorrida**: suma de desplazamientos entre muestras suavizadas, descartando saltos físicamente imposibles (> 8 m/s).
- **Velocidad media en juego** (solo dentro de puntos) y **velocidad punta** (percentil 99, no el máximo, para evitar ruido).
- **Sprints**: tramos > 4 m/s durante ≥ 0,5 s (umbral ajustable).
- **Zonas**: red (`|y − 10| < 3`), transición (3-6,95 m de la red), fondo (resto). % de tiempo en juego en cada zona.
- **Mapa de calor**: histograma 2D a 0,5 m por jugador y por pareja.
- **Distancia entre compañeros** y **% de tiempo en paralelo** (diferencia de `y` entre compañeros < 1,5 m).
- **Puntos**: número, duración media y máxima.

## 6. Estructura del repositorio
```
padel-analisis/
├─ CLAUDE.md
├─ README.md
├─ THIRD_PARTY.md
├─ pyproject.toml
├─ padel.toml.example
├─ .github/workflows/ci.yml        # ruff + mypy + pytest (sin vídeos)
├─ docs/
│  ├─ 01-requisitos.md … 05-plan-v0.md
│  ├─ 06-resultados-v0.md          # se rellena con números reales
│  └─ decisiones/
├─ src/padel/
│  ├─ cli.py                       # typer: ingest, calibrate, players, process, report, eval, bench, models
│  ├─ config.py                    # padel.toml → pydantic
│  ├─ core/                        # modelos de datos, carpeta de partido, caché/reanudación
│  ├─ video/                       # lectura por bloques, ffprobe, ffmpeg (proxy, clips)
│  ├─ court/                       # geometría de pista, homografía, máscara
│  ├─ vision/
│  │  ├─ interfaces.py             # PlayerDetector, Tracker, BallTracker, PoseEstimator
│  │  ├─ detectors/                # rfdetr_onnx.py, rtmlib_yolox.py
│  │  ├─ tracking/                 # bytetrack + asignación de identidades
│  │  └─ ball/                     # tracknet, baseline clásica
│  ├─ points/                      # segmentación de puntos
│  ├─ metrics/                     # físicas y de posicionamiento
│  ├─ report/                      # plantillas jinja2 + gráficos
│  ├─ eval/                        # comparación con verdad de referencia
│  └─ models/                      # registro de pesos (URL, SHA-256, licencia)
└─ tests/                          # datos sintéticos, sin vídeos reales
```

## 7. Verdad de referencia (para `padel eval`)
Por cada vídeo de prueba, el usuario rellena en `work_dir/<partido>/ground_truth/`:
- `points.csv`: `start_s, end_s, winner_team (near|far), notes` → precisión y exhaustividad de la segmentación (acierto si el inicio y el fin están a ±2 s).
- `identity_checks.csv`: 20 momentos aleatorios generados por `padel eval --sample`, con el `player_id` correcto de cada caja → tasa de identidades correctas.
- `distance_checks.csv` (opcional): 2-3 tramos donde un jugador va de un punto conocido a otro (p. ej. de la línea de saque a la red) → error de distancia.

## 8. Rendimiento
- Presupuesto: vídeo de 15 min a 30 fps = 27.000 fotogramas; a 10 fps de muestreo son 9.000 inferencias. Para cumplir < 1 h, la detección debe ir a ≤ ~0,3 s por fotograma en CPU con todo lo demás.
- Primero medir (T-04) y luego decidir: tamaño de entrada, fps de muestreo, modelo y número de hilos.
- Decodificar con salto de fotogramas sin descomprimir los intermedios cuando sea posible.

## 9. Seguridad y privacidad
- Sin red en ejecución salvo `padel models download` (URLs fijadas en el registro y verificación SHA-256).
- Carpetas de trabajo fuera del repo; `.gitignore` bloquea vídeos, imágenes, Parquet y pesos.
- Logs con `player_id`, sin nombres.
- `padel delete <partido>` y `padel delete-player <id>` borran todos los derivados (requisito F12).

## 10. Preparado para la v1
- La lógica es una librería; la CLI solo la orquesta.
- La v1 necesitará interfaz de revisión en el ordenador y consulta desde el móvil en la red local. Opciones a comparar en el ADR 0004 tras la v0: (a) servidor local FastAPI + PWA servida en la red local, (b) Tauri + PWA, (c) Electron. La (a) encaja de partida con "ver informes en el móvil por wifi".
