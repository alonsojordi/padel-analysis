# 0007 — Rendimiento: proceso de un partido en el portátil

Fecha: 8 dic 2026 · Estado: aceptada · Tareas T-80 a T-84

## Contexto
Un partido de 90 min tardaba unas 8-9 horas en el portátil de pruebas (Intel i7-6700HQ, 4 núcleos y
8 hilos, gráfica integrada HD 530, sin gráfica dedicada, plan de energía «Equilibrado», enchufado).
Objetivo: menos de 3 horas, sin empeorar la precisión y sin que nada salga del ordenador.
Todas las medidas son del partido 1158 (11,9 min, cámara baja) con `padel process`, que ahora
guarda `perfil.json` con el tiempo de cada etapa.

## Lo medido
1. **Dónde se va el tiempo (T-80).** La v0 analizaba **10 fotos por segundo** (`padel.toml.example`
   tenía `player_fps = 10`; el valor del código era 5). El 95 % del tiempo es la inferencia del
   detector: unos 224 ms por mosaico y 2 mosaicos por foto. Decodificar el vídeo es el 1 %.
   Sin estrangulamiento térmico (una inferencia fija tarda 221 ms al principio y 194 ms al final).
2. **Leer el original (T-81).** Leer el vídeo original con FFmpeg ya reducido a 720p, en SDR y solo
   a las fotos que se analizan cuesta 5 ms por foto, lo mismo que la copia. La copia de 720p
   (1,0-1,4 min por minuto de vídeo) deja de ser necesaria.
3. **Solo el juego (T-82).** Ráfagas de golpes en el audio (como en los puntos), unidas si el
   silencio es de 30 s o menos, con 10 s de margen. Se analiza el 94 % del 1158, el 89 % del 1140
   y el 85 % del 1210. Con golpes sueltos salía el 100 %: el ruido de otras pistas lo tapa todo.
4. **Fotos por segundo (T-83).** 5, 4 y 3 fps tardan 2,2, 1,7 y 1,6 min por minuto con la CPU.
   La caída de identidades que se vio al principio no venía de los fps sino del azar al agrupar
   colores de ropa: con la misma entrada, distintas semillas daban del 55 % al 94 %.
5. **Gráfica integrada (T-84).** Con OpenVINO: en la CPU da cajas distintas (2,2 por foto frente a
   5,9) y se descarta; en la gráfica coincide en el 98,7 % de las cajas. Lo más rápido es repartir:
   un mosaico en la gráfica y el otro en la CPU a la vez (≈ 240-280 ms por foto frente a 405).
   INT8 en CPU no acelera (411 ms) y cambia cajas (87,7 % de coincidencia): descartado.
6. **Opciones finales** frente a la referencia (el mismo partido a 10 fps con el método nuevo de
   colores; distancias comparadas solo dentro de los tramos de juego):

   | | A: 5 fps, gráfica + CPU | C: 10 fps, gráfica + CPU |
   |---|---|---|
   | Minutos de proceso por minuto de vídeo | 1,42 | 2,68 |
   | Partido de 90 min | **≈ 2,1 h** | ≈ 4,0 h |
   | Identidades correctas (referencia 94 %) | 88 % | 84 % |
   | Puntos a ±2 s | 6 de 10 | 6 de 10 |
   | Distancia por jugador | 0, −3, −4 y −9 % | 0, +1, +1 y −6 % |
   | Zonas (puntos de %) | ≤ 4 | ≤ 4 |

7. **Mitad lejana en 1080p.** Recortar la mitad lejana del original en 1080p no mejora nada con un
   mosaico (87,0 %, igual que en 720p): el detector reduce la imagen a su tamaño de entrada. Con
   dos mosaicos la pareja del fondo sale completa en el 91,7 % de las fotos frente al 89,0 % actual,
   pero añade ≈ 420 ms por foto. No compensa.

8. **Banco de regresión, 4 partidos** (`padel regresion`, identidades en juego; referencia guardada
   el 8 dic con el método anterior a 10 fps). Las fotos de verdad que caen en calentamiento o pausas
   ya no se cuentan (ver decisión 7):

   | Partido | Referencia | Solo seguimiento nuevo | 5 fps | 7 fps | **10 fps (elegido)** |
   |---|---|---|---|---|---|
   | 1158 | 98 % | 98 % | 86 % | 95 % | **92 %** |
   | 1209 (cámara 1,7 m) | 70 % | 72 % | 92 % | 87 % | **85 %** |
   | 1140 | 75 % | 96 % | 94 % | 91 % | **94 %** |
   | 1210 | 84 % | 88 % | 88 % | 83 % | **94 %** |
   | Minutos de proceso por minuto de vídeo | ≈ 5,9 | — | 1,2-1,6 | 1,4-2,1 | **2,1-2,7** |

   Los puntos no cambian en ningún caso. El 1158 baja más de 2 puntos, que es el límite del banco,
   en las tres pruebas con detección nueva, también a 10 fps (98 → 92 %). De las 7 fotos falladas
   a 10 fps, 5 son del jugador del fondo que no se detectó en ese momento (sin etiqueta) y solo 2
   son un cambio de identidad: no es un problema de colores sino de una detección más. La
   visibilidad de la pareja lejana en el 1158 es 58 % frente a 61 % antes. Los otros tres partidos
   mejoran entre 10 y 19 puntos.

## Decisión
1. **10 fps por defecto.** Jordi decidió (8 dic) que, si 7 fps bajaba algo, se quedaba en 10 fps:
   el objetivo de 3 h no se cumple en este portátil, pero no se pierde precisión, y en un ordenador
   o servidor más potente irá mucho más rápido.
2. **Se lee el vídeo original** con FFmpeg (escalar y bajar fps antes del mapeo de tonos). La copia
   ligera solo se hace si se pide (`padel ingest --copia-ligera`, oculta). Los clips se cortan del
   original.
3. **Solo se analiza el juego** (`only_play = true`), con las ventanas de audio descritas. Los
   bloques fuera del juego se guardan vacíos para que la etapa siga siendo reanudable.
4. **Gráfica integrada + CPU** (`detector_backend = "auto"`): si OpenVINO ve una gráfica Intel, un
   mosaico va a la gráfica y otro a la CPU. Si no, todo en la CPU como antes. Se usa OpenVINO
   nativo (Apache-2.0). Su paquete arrastra `openvino-telemetry`, que solo usan sus herramientas de
   conversión: la app nunca lo importa y un test lo comprueba.
5. **Colores de ropa, 8 intentos**: el agrupamiento se repite con 8 semillas y se queda el de
   mayor coherencia de color. Cuesta unos 30-60 s por partido y quita la lotería de identidades.
6. **Suavizado en segundos** (0,5 s cerca, 0,9 s lejos), no en muestras, para que no cambie al
   cambiar los fps.
7. **El banco no cuenta los momentos que no se analizan**: una foto de verdad sin ninguna muestra a
   menos de 0,6 s se deja fuera y se informa aparte («N fotos fuera del juego analizado»). Aprobado
   por Jordi el 8 dic.

## Consecuencias
- **El banco bloquea por el 1158** (−6 puntos, límite 2). Se lleva a Jordi para que decida: los
  otros tres partidos mejoran mucho y cada foto de verdad vale 1,2 puntos en este partido.
- Un partido de 90 min pasa de ≈ 9 h a ≈ 4 h en este portátil (2,7 min por minuto de vídeo), sin
  copia previa ni espacio extra en disco. No cumple las 3 h; con 5 fps serían ≈ 2 h, a costa de
  identidades en algún partido.
- Ordenadores sin gráfica Intel: todo en CPU, ≈ 4 min por minuto a 10 fps.
- Las distancias cambian respecto a la v0 (el banco avisa): ahora no se suman los paseos del
  calentamiento ni de las pausas, y el suavizado depende del tiempo y no del número de muestras.
