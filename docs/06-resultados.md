# Resultados

Medidas reales de cada versión, con los números de los partidos de prueba. Versión 0: prueba de concepto por línea de comandos (6-10 dic 2026). Versión 1: web local (desde el 14 dic 2026, abajo del todo).

## Versión 0

Se rellena con números reales al cerrar cada iteración. Indicar siempre vídeo, montaje de cámara (altura), configuración y fecha.

## Rendimiento (portátil, CPU)
| Vídeo | Duración | Montaje | Etapa | Tiempo | ms/fotograma |
|---|---|---|---|---|---|

## Precisión
| Vídeo | Montaje | Identidades correctas | Puntos detectados (±2 s) | Error distancia (cercana / lejana) | Bola encontrada (cercana / lejana) |
|---|---|---|---|---|---|

## Conclusiones y decisiones

### Iteración 0 — base del proyecto (6 dic 2026)
Sin números de rendimiento ni de precisión todavía: esta iteración solo prepara la base (CLI, configuración, CI, comprobación del repositorio y registro de modelos). 52 tests sintéticos en verde. El registro de modelos está vacío hasta elegir detector en T-04.

### Iteración 1 — vídeo y calibración (6 dic 2026)
Montaje: bajo (~1 m, detrás del cristal). iPhone, HEVC 10 bits HDR (HLG / Dolby Vision), 1080p a 60 fps. Portátil Windows sin GPU.

| Vídeo | Duración | `padel ingest` (copia 720p SDR, 60 fps) | Tamaño copia |
|---|---|---|---|
| A (16,9 min) | 16,9 min | 24,2 min | 211 MB |
| B (11,9 min) | 11,9 min | 15,4 min | 150 MB |
| C (25,7 min) | 25,7 min | 30,9 min | 325 MB |

Decodificar el HEVC original: 4,8x tiempo real (~285 fps). La conversión HDR→SDR y el codificado H.264 hacen que `ingest` tarde ~1,0-1,4 min por minuto de vídeo; se hace una sola vez por vídeo.

Calibración de pista (error de reproyección de los 4 clics: 0,4-2,9 px; cámara ajustada: 0,97-1,00 m de altura, 1,6-1,7 m detrás del cristal, focal ~820 px, ≈76° de campo):
- Totalmente automática: 1 de 3 partidos con resultado aceptable tras 4 rondas de ajuste. Falla en la cinta de la red.
- Línea de saque cercana y central automáticas: 3 de 3 (≤ 5 px).
- Semiautomática (4 clics): 3 de 3, líneas dentro de ~5 px. Ver ADR 0003.
- Limitación: la mitad lejana está comprimida (1 px en el fondo = 0,2-0,4 m); las esquinas cercanas quedan fuera de imagen.

### Iteración 2 — banco de detectores (7 dic 2026)
200 fotogramas por partido, 3 partidos, portátil sin GPU. Tabla y decisión completas en el ADR 0004. Resumen: RF-DETR Nano con mosaicos (≈ 0,4 s/foto, falta la pareja lejana en ~12 % de fotogramas) como detector por defecto; RF-DETR Nano a imagen completa (≈ 0,23 s) como alternativa rápida. Hallazgos: el recorte ampliado no ayuda (el modelo reduce igual la imagen); los mosaicos sí; en 22-25 % de fotogramas faltan los jugadores cercanos por estar cortados por el borde o tapados por los postes.

### Iteración 3 — jugadores (7 dic 2026)
Detección con RF-DETR Nano y mosaicos a 5 fps, por bloques reanudables; el partido de 11,9 min tardó ~52 min (4,4 min por minuto de vídeo). El seguimiento y los tramos tardan segundos.

Identidades correctas (20 fotogramas al azar en juego del partido de 11,9 min, revisados uno a uno por Claude):

| Versión | Cambio | Correctas |
|---|---|---|
| 1 | Solo posición | 28 % (18 de 65) |
| 2 | + color de ropa aprendido sobre la marcha | 53 % (31 de 59) |
| 3 | Colores fijos del partido, tramos cortos | 59-67 % |
| 4 | + refinado con restricciones, filtro de objetos fijos | 71 % (46 de 65) |
| 5 | + descarte de celdas muy ocupadas (objeto fijo tras la red) | **97 % (67 de 69)** |

Causas de los fallos que se fueron corrigiendo: público y objetos fijos detrás de la red tomados por jugadores; etiquetas que saltan al cruzarse los compañeros; colores de dos jugadores mezclados en el primer agrupamiento; descanso contado como juego. Quedan 2 fallos, al final del partido, entre los dos jugadores con ropa azul parecida. Detalle y riesgos en el ADR 0006. Los parámetros se ajustaron con este partido; validación en los otros dos (sin ajustar nada más):

| Partido | Duración | Detección | Correctas | Cambios de lado | Etiquetas sobre algo que no es jugador |
|---|---|---|---|---|---|
| A (11,9 min) | 11,9 min | ~52 min | 97 % (67 de 69) | 1 | 0 |
| B (16,9 min) | 16,9 min | ~74 min | 93 % (65 de 70) | 1 | 0 |
| C (25,7 min) | 25,7 min | ~110 min | 100 % (69 de 69) | 4 | 0 |

Fallos que quedan (B): un intercambio breve de dos jugadores durante el cambio de lado, que se corrige solo, y un jugador medio tapado por el poste de la puerta. Los tres partidos tienen los mismos 4 jugadores: falta probar con otros jugadores y con parejas que vistan igual. El descanso queda casi siempre fuera de los tramos; el paseo del cambio de lado (10-15 s) aún cuenta como juego.


### Iteración 4 — posiciones, métricas y mapas de calor (7 dic 2026)
`padel metrics PARTIDO` tarda unos segundos por partido. Solo cuenta el tiempo de juego. Salidas en la carpeta del partido: `positions.npz`, `metrics.txt` y `heatmaps/` (por jugador y por pareja, versión «real» y versión «giro por lado»).

Resultados (3 partidos, sin ajustar nada): distancia por jugador entre 700 y 1 800 m según la duración (≈ 80-85 m por minuto), velocidad media 4-5 km/h, red 12-30 %, transición 31-52 %, fondo 32-50 %, distancia media entre compañeros 4,7-5,9 m, en paralelo 40-54 %.

Límites conocidos:
- **Velocidad punta y sprints (17-27 km/h; 8-57 sprints) probablemente sobreestimados**: el ruido de posición (sobre todo en la mitad lejana) suma velocidad. Sin verificar contra una distancia conocida.
- Pendiente: comprobar la distancia recorrida con tramos de longitud conocida (objetivo error < 15 % en la pareja cercana).
- Las identidades J1-J4 son por partido: las parejas salen distintas entre partidos (J1-J3 en dos, J1-J2 en el otro) porque cada partido asigna sus propios colores.

### Iteración 5 — puntos (7 dic 2026, primera versión)
`padel points PARTIDO` busca los puntos con el sonido de los golpes (el audio se extrae del vídeo original, queda en la carpeta del partido y no sale del ordenador) y el movimiento de los jugadores. Un punto empieza en el primer golpe tras un silencio de más de 4 s y acaba 1 s después del último golpe. Cada punto lleva una confianza (golpes y ritmo, más contraste de movimiento).

| Partido | Duración | Solo movimiento | Con sonido |
|---|---|---|---|
| 1158 | 11,9 min | 10 puntos, muchos pegados | 27 puntos |
| 1140 | 16,9 min | 13 | 34 |
| 1210 | 25,7 min | 13 | 61 |

Solo con el movimiento, de los 4 jugadores no se distinguen bien el punto y la pausa: se juntaban varios puntos. El sonido separa mucho mejor (silencios claros entre puntos).

**Aún sin medir el acierto**: no hay verdad de referencia. Mirando fotogramas cada 2 s sin ver la bola no se pueden marcar inicios y finales a ±2 s con fiabilidad. `padel eval PARTIDO --puntos` compara con un `points_truth.csv` (`start_s,end_s`) en la carpeta del partido.

Límites conocidos: algunos puntos salen muy largos (de 46 a 59 s) porque varios puntos seguidos con menos de 4 s de silencio se juntan; hay golpes de otras pistas y ruido que pueden crear puntos falsos cortos (de baja confianza).

### Correcciones tras revisión (7 dic 2026)
- **Cajas cortadas**: la imagen revisada era del experimento «recorte» de la iteración 2 (descartado). El detector real usa mosaicos de altura completa; no afecta a pies, tracks ni métricas.
- **Calibración**: con 4 clics más sobre el borde del césped de los laterales, la cámara apenas cambia (focal 818,8 → 819,2 px; pose igual en el partido 1140), así que la línea de pista ya encajaba con el borde del césped en los 3 partidos. Las posiciones de los jugadores caen dentro de la pista (percentil 0,5-99,5 de x entre 0,4 y 9,2 m). Queda un sesgo posible de ~0,4 m en el centro (mediana de x en 4,5 m).
- **Identidad con ropa igual simulada**: ver ADR 0006. Con ropa igual el acuerdo baja a 64-96 % (permutando nombres). Alternativas por continuidad descartadas. Ahora hay aviso cuando los compañeros visten parecido.

### Iteración 7 — bola, línea base clásica (8 dic 2026)
Experimento (T-60/T-61): diferencia de tres fotogramas para hallar manchas pequeñas que se mueven y filtro de Kalman para enlazarlas (`padel bola`, comando oculto). Probado en 3 tramos de 30 s (1800 fotogramas a 60 fps) de puntos largos, uno por partido, en el portátil.

| Tramo | Fotogramas con «bola» según el programa | Mitad cercana | Mitad lejana |
|---|---|---|---|
| 1158 | 65 % | 146/312 | 1022/1366 |
| 1140 | 67 % | 94/216 | 1110/1475 |
| 1210 | 63 % | 40/114 | 1101/1568 |

**Comprobación a mano (22 fotogramas del tramo 1158):** la bola era visible en 20. De las 16 imágenes con círculo, solo **1 (6 %)** estaba sobre la bola; el resto eran brazos, piernas o ropa de los jugadores. En las 6 imágenes sin círculo, la bola se veía en 4: la línea base ni encuentra la bola ni distingue lo que mueve el cuerpo de un jugador. El 65 % de la tabla es, por tanto, casi todo falsos positivos.

**Conclusión:** con la cámara baja (~1 m) la bola mide pocos píxeles y se confunde con los jugadores; el movimiento solo no basta. Para seguirla hace falta un modelo entrenado. TrackNetV3 declara licencia MIT en su repositorio oficial, pero no se pudo confirmar el archivo de licencia ni la de los datos de entrenamiento (bádminton), así que no se ha descargado. Pendiente: confirmar licencia, medir en los mismos 22 fotogramas y valorar ajuste fino o cámara más alta.

### Comprobación de posiciones contra la línea de saque (8 dic 2026)
En vez de medir recorridos, se usó una referencia pintada: la línea de saque cercana (y = 3,05 m). `scripts/check_service_line.py` toma momentos en que un jugador cercano figura a ±0,25 m de esa línea y dibuja la línea y su posición seguida sobre el fotograma. En 9 de 9 imágenes revisadas (3 partidos) los pies del jugador estaban sobre la línea o a menos de un pie de ella (~0,3 m), y la cruz cae entre los dos pies. Conclusión: **en la pareja cercana el error de posición en profundidad es del orden de 0,3 m** (menos de 15 % en cualquier recorrido de más de 2 m). No se ha medido la pareja lejana (1 px = 0,2-0,4 m allí, error esperado mayor) ni la velocidad punta, que sigue sin verificar.

## Resumen de cierre de la v0 (8 dic 2026)

Cámara baja (~1 m, detrás del cristal), 3 partidos de 12-26 min, portátil sin GPU. (La cámara elevada se descartó: ADR 0008.)

| Etapa | Tiempo en el portátil (por minuto de vídeo) | Resultado |
|---|---|---|
| Importar (copia 720p SDR) | ≈ 1,0-1,4 min | una vez por vídeo |
| Calibrar | 4 clics + unos segundos | línea dentro de ~5 px, 3 de 3 |
| Detectar jugadores | ≈ 4,4 min | 4 jugadores en cada fotograma de juego (faltan los cercanos en 22-25 % de fotos sueltas, se recuperan al seguirlos) |
| Identidades J1-J4 | segundos | 97 %, 93 % y 100 % |
| Posiciones, métricas, mapas | segundos | posición cercana ≈ 0,3 m de error |
| Puntos (sonido + movimiento) | segundos | 6 de 10 dentro de ±2 s; los fallos son límites de 3-8 s |
| Bola (movimiento + Kalman) | ≈ 1 min por 30 s de vídeo | 6 % de aciertos reales: no sirve |
| Informe y clips | minutos | otro hilo; ver iteración 6 |

Un partido de 25 min tarda en total ≈ 2,5 horas de proceso en el portátil, casi todo detección (≈ 110 min), y se puede dejar de un tirón por la noche.

**Funciona**: mapas de calor y distancias por jugador y por pareja; identidades con ropa distinta; puntos aproximados; informe y clips.

**No funciona o no se midió**:
- La bola, con la cámara baja y la línea base clásica (6 %).
- Los límites exactos de cada punto (±3-8 s en 4 de 10) y los saques fallados, que cuentan como punto.
- La identidad si dos compañeros visten igual (64-96 % con permutación; ahora hay aviso).
- Velocidad punta y sprints (probablemente inflados) y la pareja lejana.

**Siguiente paso recomendado** (actualizado el 8 dic: la cámara elevada se descartó, ADR 0008): con el montaje bajo de referencia, ajustar un modelo de bola con tus vídeos (marcar unas cientos de bolas; entrenar en CPU es lento, hay que valorar un alquiler de GPU puntual) o confirmar la licencia de un modelo ya entrenado. Propuesta de producto en el ADR 0005.

#### Iteración 7 (8 dic 2026): modelo entrenado TrackNetV3
TrackNetV3 (MIT, código y pesos; ver `THIRD_PARTY.md`) exportado a ONNX (`scripts/export_tracknet.py`) y ejecutado en CPU con onnxruntime desde `padel bola --metodo tracknet`. Mismos 3 tramos de 30 s. Tarda ≈ 5 min por cada 30 s de vídeo (unas 10 veces más lento que el tiempo real).

| Tramo | Fotogramas con bola según el programa | Mitad cercana | Mitad lejana |
|---|---|---|---|
| 1158 | 47 % | 2 | 852 |
| 1140 | 30 % | 16 | 516 |
| 1210 | 35 % | 17 | 609 |

(Aquí «cerca» y «lejos» son recuentos de detecciones, no tasas.)

Comprobación a mano (22 fotogramas del tramo 1158, mismos criterios que la línea base): de 16 círculos, **9 estaban sobre la bola (56 %)**; la bola en juego se veía en 19 imágenes y el modelo la marcó bien en 9 (**47 % de las veces que se veía**). Línea base clásica: 1 de 16 círculos (6 %). El modelo apenas detecta la bola en la mitad cercana (2-17 fotogramas de 1 800), donde se ve más grande pero borrosa y cruzada por los jugadores.

Lectura: el modelo entrenado en bádminton ya es útil (de 6 % a 56 % de precisión) sin ajustar nada, pero no es fiable ni cubre la pareja cercana. Mejoras por probar: filtrar por trayectoria continua (descartar saltos imposibles), el segundo modelo de TrackNetV3 que rellena huecos, y ajuste fino con bolas marcadas de estos vídeos. La muestra es de 22 fotogramas de un solo tramo: orientativa.

## Rendimiento (T-80 a T-84, 8 dic 2026)

Partido 1158 (11,9 min, cámara baja), portátil i7-6700HQ con gráfica integrada HD 530, enchufado.
Detalle y decisiones en el ADR 0007. Tiempos en minutos de proceso por minuto de vídeo.

| Etapa | Antes (v0: copia 720p, 10 fps, CPU, todo el vídeo) | Ahora, elegido (original, 10 fps, gráfica + CPU, solo juego) | Con 5 fps |
|---|---|---|---|
| Copia ligera 720p al importar | 1,0-1,4 | ya no se hace | ya no se hace |
| Buscar el juego en el audio | — | 0,00 (analiza el 94 % del vídeo) | 0,00 |
| Leer fotogramas | 0,04 | 0,04 | 0,02 |
| Preparar imágenes para el detector | 0,14 | 0,30 | 0,13 |
| Detectar jugadores (2 mosaicos) | 4,49 | 2,51 (los dos mosaicos a la vez) | 1,32 |
| Color de ropa, seguimiento y resto | 0,03 | 0,13 (incluye 8 intentos de colores) | 0,05 |
| **Total** | **≈ 5,9** | **2,68** | **1,42** |
| **Partido de 90 min** | **≈ 8,9 h** | **≈ 4,0 h** | **≈ 2,1 h** |

Banco de regresión a 10 fps con todo lo nuevo (identidades en juego, referencia entre paréntesis):
1158 92 % (98), 1209 85 % (70), 1140 94 % (75), 1210 94 % (84); puntos sin cambios. Tiempos de
2,1 a 2,7 min por minuto de vídeo. El 1158 baja 6 puntos (el límite era 2): 5 de las 7 fotos
falladas son del jugador del fondo sin detectar y 2 son un cambio de identidad. Los otros tres
partidos mejoran de 10 a 19 puntos. Pendiente del OK de Jordi para fusionar.

Se elige 10 fps porque con 5 y 7 fps el partido 1158 pierde identidades en el banco de regresión
(98 % → 86 % y 95 %; tabla en el ADR 0007). Decisión de Jordi: mejor precisión ahora y más
velocidad con un ordenador o servidor más potente. Sin gráfica Intel (solo CPU) a 5 fps: 2,2 min
por minuto.

Mitad lejana en 1080p (300 fotos de juego del 1158, CPU): la pareja del fondo sale completa en el
89,0 % de las fotos con el método actual (2 mosaicos de 720p sobre toda la pista). Recortando solo
la mitad lejana: 87,0 % en 720p y 87,0 % en 1080p con un mosaico (≈ 210 ms), y 91,7 % en 1080p con
dos mosaicos (≈ 420 ms, solo para esa mitad). Más resolución sola no ayuda, porque el detector
reduce la imagen a su tamaño de entrada; con dos mosaicos gana 2,7 puntos pero casi duplica el
tiempo de detección. No se adopta.

## Banco de regresión (8 dic 2026)
`padel regresion` mide cada partido de referencia y lo compara con la última referencia guardada. Identidades: 24 fotogramas por partido con la persona de cada caja anotada por la ropa (≈80 cajas; las dudosas, vacías); se cuenta cada persona contra una única etiqueta durante todo el partido. Puntos: `points_truth.csv` con los puntos que Jordi confirmó o corrigió (1158: 9, 1209: 7; 1140 y 1210 sin hoja). Distancias: sin verdad real, solo cambios (>5 % avisa).

| Partido | Identidades | Puntos acertados (±2 s) | Distancias por jugador (m) |
|---|---|---|---|
| 2026-12-06_1158 | 98 % | 5 de 9 | 695, 799, 836, 874 |
| 2026-12-06_1140 | 75 % | sin hoja | 824, 973, 1157, 1331 |
| 2026-12-06_1210 | 84 % | sin hoja | 1316, 1643, 1705, 2068 |
| 2026-12-08_1209 (cámara 1,7 m) | 70 % | 0 de 7 | 643, 744, 860, 1037 |

Repetir el seguimiento (`--procesar`) da exactamente las mismas cifras. Regla: un cambio se bloquea si las identidades bajan más de 2 puntos o los puntos más de 1 en cualquier partido.

## Puntos con la cámara de 1,7 m: diagnóstico (8 dic 2026)
Referencia: 9 puntos del 1158 y 8 del 1209 (`points_truth.csv`). Resultado actual: 4 de 9 y 0 de 8.

- En el 1158 el inicio de cada punto coincide con el primer golpe y el final con el último golpe + 1 s; los fallos son pausas de más de 4 s dentro de un punto, que lo parten, o golpes sueltos antes y después.
- En el 1209 el audio no falla por oír poco sino por oír demasiado: entre puntos hay «golpes» casi tan frecuentes como en el juego (0,7-1 por segundo frente a 0,5-0,8 dentro del punto), muchos largos (0,3-0,4 s) y graves, propios de cristal, botes y otras pistas, y entre el 50 y el 90 % de la energía está en la banda de la voz. Esos sonidos rellenan los silencios que separan puntos y los puntos 5 y 6 se unen.
- Barrido (`scripts/points_sweep.py`): descartar golpes demasiado largos (0,1-0,2 s), demasiado débiles (8-12 veces el fondo) y cambiar el hueco que corta un punto (4-6 s). Ninguna combinación pasa de 4 puntos acertados entre los dos partidos (referencia: 4); las más estrictas bajan a 0-2. **Ningún ajuste simple mejora, no se aplica ninguno.**
- Conclusión: con el audio solo no basta con esta cámara y este entorno. Siguientes caminos: usar el movimiento de los jugadores y sus posiciones (saque desde detrás de la línea, pareja en posición de resto) junto al audio, o la bola (TrackNetV3) dentro de los tramos de juego. Hace falta más referencia (hojas de puntos de 1140 y 1210) para no ajustar a solo dos partidos.

### Identidades con conjunto de agrupaciones de color (9 dic 2026)
Identidades según el banco (persona anotada por la ropa en ≈80 cajas por partido):

| Partido | Referencia (8 dic) | Versión rápida (PR 17) | Conjunto de agrupaciones |
|---|---|---|---|
| 1158 | 98 % | 98 % | 98 % |
| 1140 | 75 % | 96 % | 96 % |
| 1210 | 84 % | 88 % | 88 % |
| 1209 (1,7 m) | 70 % | 72 % | 90 % |

Pasada de colores y seguimiento de los 4 partidos: 248 s (versión rápida sola: 381 s). Los puntos no cambian (1158: 4 de 9, 1209: 0 de 8).

### Compañeros con ropa igual: pista de posición (9 dic 2026)
Prueba con `padel identidad-sim` (se sustituyen los colores de cada pareja por su media). Acuerdo exacto con la referencia / cruzando compañeros:

| Peso de posición | 1158 | 1210 |
|---|---|---|
| 0 (antes) | 16 % / 42 % | 0 % / 100 % |
| 0,1 (elegido) | 60 % / 60 % | 51 % / 100 % |
| 0,2 | 77 % / 77 % | 51 % / 100 % |
Con ropa real, el banco con peso 0,1: 1158 98 %, 1140 96 %, 1210 86 % (88 %), 1209 90 %; con 0,2 baja el 1209 a 87 %.

## Métricas por lado y velocidad máxima (9 dic 2026, tareas 8 y 9)
- Cada jugador tiene ahora métricas separadas según defienda el lado cercano o el lejano (según el lado del equipo, `own_half_far`). El lado cercano es fiable (≈0,3 m de error). El lejano se marca como **aproximado**: la distancia se mide sobre posiciones promediadas de 1 s (para que el temblor de la detección no sume metros) y no se da velocidad máxima. El total de distancia es la suma de ambos lados.
- Velocidad máxima y sprints: se calculan por **desplazamiento en 1 s** (un salto de la detección que va y vuelve ya no cuenta) y con tope de 9 m/s (32 km/h) como error de seguimiento, y solo en el lado cercano.

Resultados en los 4 partidos (punta y sprints antes → después; distancia media por jugador antes → después):

| Partido | Punta (km/h) | Sprints | Distancia por jugador (m) |
|---|---|---|---|
| 1158 | 19-25 → 8-11 | 8-21 → 0-2 | 693-860 → 481-667 |
| 1140 | 16-26 → 9-11 | 6-48 → 0-1 | 1000-1126 → 694-884 |
| 1210 | 20-25 → 10-12 | 15-60 → 0-3 | 1592-1806 → 1109-1332 |
| 1209 (1,7 m) | 20-27 → 9-15 | 8-42 → 0-2 | 632-932 → 537-657 |

La velocidad media sobre el tiempo de juego baja de 4-6 km/h a 3-4 km/h. No hay medida real para validarlo todavía (haría falta recorrer una distancia conocida); queda como comprobación pendiente. Las distancias del banco de regresión cambian con este PR (son avisos, no bloqueos): hay que guardar una referencia nueva tras fusionar.

## Bola: ajuste fino de TrackNet con marcas propias (9 dic 2026, tarea 10)
Herramientas: `padel bola-marcar` (marcado a mano, un clic por imagen) y `scripts/finetune_tracknet.py` (entrenamiento en CPU, entorno PyTorch aparte; nada sale del ordenador).

- Datos: 1646 marcas del partido 2026-12-08_1209 (36 tramos de 3 s, 87 % con bola visible). 610 secuencias de 8 fotogramas para entrenar y 145 para comprobar (15 % de los segundos apartados).
- Entrenamiento: lote 2, 8 hilos, 31 de 53 tensores congelados, ≈38 min por época. Se cortó en la época 5 (cierre de la sesión de control remoto, no fallo del script); se usan los pesos de la época 4.
- Comprobación interna (secuencias apartadas del mismo partido): precisión/recall 66 %/38 % antes → 79/43, 86/52, 89/60, **90/62** tras 4 épocas (la mejora se frena).
- Prueba en un partido no usado para entrenar (1158, tramo de 30 s desde 361 s, 22 imágenes revisadas por el autor): círculo en la bola **9/16 (56 %) → 14/16 (88 %)**; bola visible sin círculo, 3 de 6 igual. El modelo marca menos fotogramas (38 % frente a 47 %) pero se equivoca mucho menos.
- Límites: 16 círculos por hoja (cada imagen son 6 puntos), un solo tramo, un solo partido de entrenamiento. Falta repetir con otro tramo y con partidos de otra pareja/cámara. La hoja de 1209 no se rellenó (ese tramo estaba en el entrenamiento).
- Los pesos ajustados viven fuera del repositorio (`C:\padel\models\ft\`).

## Confirmar quién es quién (9 dic 2026, tarea 6, F4)
`padel process` avisa si dos compañeros visten muy parecido (distancia de color < 0,3) y `padel quien PARTIDO` enseña 3 imágenes con los 4 jugadores numerados y la identidad supuesta; Intro = correcto, o se escribe la identidad real de cada número. Las respuestas se guardan en `identity_anchors.json` (carpeta del partido, fuera del repo): las personas de esos momentos quedan fijadas y el resto sale del seguimiento normal (color, posición). `padel quien PARTIDO --borrar` lo deshace.

- Sin confirmaciones el comportamiento no cambia: banco de regresión idéntico (identidades 96 % / 98 % / 86 % / 90 % en 1140 / 1158 / 1210 / 1209).
- Probado de punta a punta en 1209 aceptando lo supuesto: imágenes generadas, recálculo correcto, resultado igual.
- Limitación: ninguno de los 4 partidos tiene compañeros con ropa igual, así que la mejora real no está medida; solo hay un test sintético en el que dos compañeros de color idéntico se separan gracias a las confirmaciones. Pendiente de medir en el primer partido con ropa igual.

## Puntos con 4 partidos de referencia (9 dic 2026, tarea 7)
Referencias del autor: 37 puntos en 4 partidos (1158: 9, 1140: 10, 1210: 10, 1209: 8; tramos de ≈5 min por partido). Detector actual (audio de golpes + movimiento), solo dentro del tramo anotado:

| Criterio | Actual | Inicio −2 s, cola 0, hueco 5 s |
|---|---|---|
| Inicio y fin a ±2 s | 5 de 37 | 8 de 37 |
| Inicio y fin a ±4 s | 9 | 11 |
| Solape (IoU) ≥ 0,5 | 19 | 23 |
| Solape (IoU) ≥ 0,7 | 7 | 12 |

- El número de puntos detectados dentro del tramo es parecido al real (10-13 frente a 8-10): el detector «ve» más o menos los puntos que hay; lo que falla son los límites (inicio unos 2 s tarde, final variable). 1209 (cámara a 1,7 m) no acierta ninguno a ±4 s.
- Con 1140 y 1210 sale mejor la variante con inicio −2 s, pero dejando un partido fuera la mejora es mínima (5 → 6 de 37 a ±2 s) y a ±3-4 s empeora 1210. **No se aplica** (`START_PAD_S` queda en 0).
- Conclusión: con solo audio de golpes y movimiento de los jugadores no se pasa de ≈50 % de puntos bien acotados. Mejorar de verdad pide otra señal (la bola, ahora más fiable tras el ajuste fino) o aceptar un error de ±3-4 s en los límites.
- Herramientas: `scripts/points_sweep2.py` (barrido con validación dejando un partido fuera) y `scripts/points_tolerance.py` (tolerancias y solape).

## Partido completo en dos partes (10 dic 2026, tarea 14)
Dos vídeos de 31 min (calentamiento + 1.er set; 2.º set), misma cámara baja.

- **Deriva de la cámara.** En la parte 1 la imagen estuvo desplazada hasta 37 px (y con un zoom distinto de hasta 3,2 %) durante los primeros ≈25 min y se fue asentando. `padel estabilizar PARTIDO --referencia S` mide el movimiento cada 10 s (ORB sobre la parte alta de la imagen) y el seguimiento corrige la posición de los pies antes de aplicar la calibración (`camera_motion.json`). Sin ese archivo no cambia nada.
- **Calentamiento.** `padel inicio PARTIDO 6:50` marca dónde empieza el partido: métricas, puntos y aprendizaje de colores lo ignoran antes de ese instante.
- **Identidades.** Con el aprendizaje automático de colores, 61 % (parte 1) y 75 % (parte 2) en unos 100 recortes revisados a ojo por vídeo: el programa partía a la misma persona en dos grupos (cerca/lejos) y confundía rojo con granate. `padel quien PARTIDO --desde-cero` (6 imágenes, el usuario escribe J1-J4) aprende los colores de todo el recorrido de las personas confirmadas, sin retocarlos: **90 % y 98 %**. Copiar los colores de la otra parte (`padel colores`) no mejoró más (90 %). Los 4 partidos antiguos no cambian (96/98/86/90 %).
- Medidas con la misma muestra con que se ajustó el arreglo: pueden ser algo optimistas.
- Tiempo de procesado: 2,0-2,1 min por minuto de vídeo (≈66 min por parte de 31 min).

## Ganador de cada punto por el último bote (experimento, dic 2026)

Regla según las Reglas del Pádel de la FIP (ver `docs/decisiones/0010-ganador-de-punto.md`): pierde el
lado donde la bola botó por última vez sin ser devuelta; si cae fuera, pierde quien golpeó; pared
antes del bote o saque corto quedan «sin determinar». Comando oculto `padel resultado`.

Prueba con 20 puntos repartidos del segundo set (revisados a ojo en el vídeo):

| Versión | Con ganador | Acierto entre los decididos |
|---|---|---|
| Primera | 4 de 20 (20 %) | 2 de 4 probables, 1 error, 1 no se puede saber |
| + ignorar botes tardíos y bolas en el aire | 3 de 20 (15 %) | 2 de 3 probables, 1 error |

Causa principal de la baja cobertura: en 14 de 20 puntos no se ve ningún bote tras el último golpe
(la bola se pierde al fondo de la pista). Un error viene de un jugador que hace botar la bola
antes de sacar, dentro del tramo final del punto. **Conclusión:** con el seguimiento de bola actual no
es fiable; el informe no usa ganadores. Mejorar exige más ajuste fino de la bola en los finales de
punto (decisión pendiente del usuario).

## Versión 1

## Web local v1, iteración (a): lista de partidos e informe (14 dic 2026)
`uv run padel web` arranca un servidor solo con la biblioteca estándar de Python (sin dependencias nuevas), ligado a `127.0.0.1`, y abre el navegador. Muestra la lista de partidos de la carpeta de trabajo y su informe con mapas de calor y clips (con salto de posición en los vídeos). Solo se sirven el informe, `heatmaps/` y `clips/`; posiciones, audio y el resto de la carpeta no se exponen. Se rechazan peticiones con un `Host` que no sea local. Tests con datos sintéticos en `tests/test_web.py`.

## Web local v1, iteración (b): nuevo partido y calibración (14 dic 2026)
En la web: "Nuevo partido" (elegir vídeo con el selector de Windows o de la lista de `videos_dir`, nombre y jugadores opcionales) importa el vídeo y lleva a "Calibrar la pista": si la pista se detecta sola con fiabilidad se enseña para confirmarla; si no, se marcan 4 puntos (o 12 si no se ven las líneas pintadas) con lupa y se pueden arrastrar para afinar. Usa las mismas funciones que `padel calibrate`. La web nunca recibe rutas del disco (solo un código por vídeo) y las peticiones de escritura exigen una cabecera propia y origen local. La lista oculta las carpetas que no son partidos (`_…`). Pendiente en (c): procesar el partido desde la web.

## Web local v1, tarea A1: procesar desde la web (14 dic 2026)
`padel web` ya procesa partidos: botón «Procesar» en la lista, cola con un solo trabajo pesado a la vez (`cola.json` en la carpeta de trabajo), cada partido en su propio proceso (`padel.web.worker`), progreso en `progreso.json` del partido, tiempo restante, cancelar y reanudar. El código de `process`, `metrics`, `points` y `report` pasó a `src/padel/pipeline.py` (la CLI y la web usan las mismas funciones). Los clips se envían por trozos de 256 KB y los códigos de vídeo caducan a los 30 min. Mientras procesa, el portátil no se suspende y el proceso corre con prioridad baja.

Medido en el portátil del autor (copia de un partido procesado de 17 min):
- Banco de regresión (`padel regresion --procesar`): sin cambios; identidades 96, 98, 86 y 90 %.
- Partido de 17 min por la web hasta el informe: ≈55 min (47 buscando jugadores, 8 creando 34 clips). Extrapolado a 90 min: ≈4 h 50 min (calculado, no medido). Supera el límite de 4 h; el autor decidió dejarlo así y usar la cola nocturna.
- Cancelar: detiene el trabajo al instante y se puede continuar. Cerrar la web a mitad: el proceso se detiene en menos de 1 s y al abrirla continúa solo.

## Web local v1, tarea A2: quién es quién obligatorio (14 dic 2026)
Tras buscar a los jugadores, el worker se detiene (código de salida 10), prepara 6 imágenes con los jugadores numerados y el partido pasa a «Falta confirmar quién es quién» sin ocupar el hueco de la cola. En `/quien/<partido>` el usuario dice quién es cada número (J1 a J4), con mínimo 3 imágenes confirmadas, y escribe los 4 nombres (obligatorios; se guardan en `player_names.json`). Al guardar, el partido vuelve a la cola: se recalculan las identidades con esas confirmaciones y siguen métricas, puntos e informe. Si hay menos de 3 momentos buenos se puede continuar sin confirmar. «Repetir quién es quién» borra las respuestas y vuelve a preguntar. Las imágenes viven en `identity_anchors/` del partido (fuera del repositorio) y solo las muestra la web local.

Medido en el portátil del autor con dos copias de un partido de 31 min ya procesado (sin abrir ninguna imagen; respuestas de prueba inventadas, así que no mide aciertos): banco de regresión sin cambios (identidades 96, 98, 86 y 90 %); cada partido se detiene a preguntar tras ≈100 s (aprovechando lo calculado) con 6 imágenes y el segundo no espera al primero; confirmar → informe con 40 clips en ≈7 min; continuar sin confirmar → ≈8 min; repetir vuelve a preguntar. Coste estimado del paso nuevo en un partido de 90 min: entre 1 y 5 min (el total sigue ≈4 h 50 min).

## Web local v1, tarea A3: revisión de puntos (15 dic 2026)
`/revisar/<partido>`: línea de tiempo con los puntos (naranja = dudoso, verde = revisado, gris = sin revisar), clip de cada punto cortado al abrirlo (con sonido y 6 s de margen a cada lado; ventanas de 40 s para buscar puntos que faltan), atajos de teclado para ajustar inicio y fin, partir, unir, borrar y añadir puntos, y para marcar qué pareja gana, cómo acaba y quién da el último golpe. Todo se guarda al instante en `revision.json` del partido (se puede deshacer); los puntos detectados no se tocan. «Dar por terminada la revisión» escribe `points_truth_revision.csv` (nunca sobrescribe `points_truth.csv`). «Actualizar informe» rehace el informe y los clips con los puntos revisados.

Medido en el portátil del autor con una copia de un partido de 31 min (40 puntos detectados, 7 dudosos; sin abrir ningún clip): banco de regresión sin cambios (identidades 96, 98, 86 y 90 %); cortar un clip de revisión de ≈30 s tarda 12-14 s (H.264 con audio AAC, duración exacta; repetirlo es instantáneo; un tramo de 2 min tardó 48 s); la página prepara el clip del siguiente punto mientras se mira el actual; editar, deshacer y terminar funcionan y no tocan `points_truth.csv` ni `points.json`; informe con los puntos revisados en 411 s con 39 clips (uno por punto no borrado).

## B1: bola solo dentro de los puntos (15 dic 2026)
`padel bola-puntos PARTIDO` sigue la bola con TrackNet ajustado solo en los puntos (los revisados en la web si existen, si no los detectados) con 2 s de margen, en trozos de ≤15 s con punto de control (`ball_points.json`, reanudable). Por defecto 20 fotogramas/s y motor `hybrid`.

Medición en el portátil, partido 1158 (no entrenado con él), 81 s de vídeo de puntos (8 trozos):

| Fps | Motor | Reloj | s de reloj por s de vídeo | Fotogramas con bola |
|---|---|---|---|---|
| 60 | cpu | 733 s | 9,0 | 1600 de 4884 |
| 30 | cpu | 411 s | 5,0 | 736 de 2442 |
| 20 | cpu | 278 s | 3,4 | 411 de 1628 |
| 30 | openvino (procesador) | 455 s | 5,6 | 736 (idénticos a cpu) |
| 30 | hybrid | 277 s | 3,4 | 728; 99,2 % a <3 px de cpu |
| 20 | hybrid | 198 s | 2,4 | 400; 99,2 % a <3 px de cpu |

- El modelo es el 90 % del tiempo (154 ms por fotograma); leer el vídeo, ≈15 ms por fotograma.
- `hybrid` reparte las ventanas de 8 fotogramas entre la gráfica integrada y el procesador a la vez: 1,4-1,5× más rápido con casi el mismo resultado. OpenVINO solo en el procesador es más lento que ONNX Runtime.
- Extrapolado a 90 min (≈52 min de vídeo con puntos y margen en el 1158; es un partido con mucho juego seguido): hybrid 20 fps ≈ 2,1 h; hybrid 30 fps ≈ 2,9 h. **No se alcanza 1 h.** Jordi aceptó ≈2 h (cola nocturna) en vez de perder calidad.
- Coste: baja el porcentaje de fotogramas con bola al bajar los fps (33 % a 60, 30 % a 30, 25 % a 20), sin medir aún si cambia el acierto. Pendiente: comprobar el acierto con marcas de otro partido (`padel bola-marcar`) y valorar INT8 / imagen más pequeña.

### B1 en la web: botón «Seguir la bola» (15 dic 2026)
En la lista, los partidos con informe tienen un botón «Seguir la bola» que mete la tarea en la misma cola (un trabajo pesado a la vez, con barra de progreso, cancelar y reanudar tras un corte). Solo se ejecuta si la pides: un partido de 90 min añade unas 2 h, así que conviene hacerlo después de revisar los puntos (se usan los revisados). Sigue la bola a 20 fotogramas/s con el motor `hybrid`. Si faltan los puntos o `tracknet-v3.onnx`, la web lo dice con un mensaje claro.

### Guía de uso en la web (15 dic 2026)
Página `/guia` con enlace fijo («Inicio · Guía») arriba de todas las pantallas y un recuadro «Para empezar» con los 4 pasos en el inicio, que se cierra y no vuelve a salir (se recuerda en el navegador). Texto en castellano llano: pasos, tiempos, atajos de teclado de la revisión, qué hacer si algo falla y privacidad. Sin capturas de partidos reales (repositorio público). Se actualiza con cada función nueva.

### B1: corrección, la bola se sigue a 60 fotogramas/s (16 dic 2026)
Las mediciones de B1 del 15 dic (20 fps, motor híbrido) eran de velocidad y de coherencia entre motores, no de acierto. La prueba de golpes mostró que a 20 fps el modelo no sigue la bola. Comprobado contra las marcas manuales del partido 1209 (un minuto de juego, 134 instantes con la bola visible; acierto = a ≤15 px de la marca):

| Fps | Cuando dice «aquí está la bola», acierta | De las veces que la bola se veía, la encuentra |
|---|---|---|
| 20 | 54 % | 28 % |
| 60 | 83 % | 68 % |

En el partido 1158 (no usado para ajustar), 30 imágenes revisadas por el autor (círculo sobre la bola): a 20 fps 3 de 12 seguras; a 60 fps 7 de 12. Fallos típicos: poste negro, cinta de la red, cristal del fondo. El modelo se ajustó con 60 fps y con ventanas de 8 fotogramas, y a 20 ve un movimiento distinto. Por fiabilidad, el valor por defecto pasa a **60 fps** (la CPU tarda ≈2,5 veces más: unas 5 h por partido de 90 min con el motor híbrido, estimado, no medido en un partido entero). Además, el motor híbrido se quedó colgado una vez en el portátil: ahora cada ventana tiene un límite de 120 s; si un motor no responde se deja de usar y sigue el otro, y si ninguno responde se avisa.

## Versión 1 · C1: dónde se ganan y se pierden los puntos

- Página nueva `ganados_perdidos.html` (`src/padel/report/won_lost.py`), enlazada desde el informe y servida por la web. Para cada jugador y cada pareja, dos mapas de calor: puntos que acabaron con un golpe ganador y puntos que acabaron con un error (forzado o no). Se coloca donde estaba el jugador que dio el último golpe (mediana de su posición entre 2,0 y 0,5 s antes del final del punto).
- Solo cuentan los puntos que el usuario ha revisado, con jugador del último golpe y resultado conocidos. La página dice cuántos faltan. Con menos de 10 puntos revisados por jugador avisa de que hay pocos datos, y recuerda que el lado lejano es aproximado.
- No necesita la bola. Tiempo añadido: despreciable (se genera con el informe).
- Pruebas: solo con datos sintéticos (`tests/test_won_lost.py`). **Sin medir con datos reales**: falta un partido con puntos revisados. La ventana de 2,0 a 0,5 s es una estimación y se comprobará entonces.
