# ADR 0009 — Bola: plan de ajuste fino de TrackNetV3 (propuesto)

Fecha: 9 dic 2026 · Estado: **aceptado** (opciones 1-2 ejecutadas; resultados en docs/06)

## Contexto
TrackNetV3 (MIT, pesos incluidos) acierta en torno al 56 % (cámara baja, 1158) y 81 % (cámara de 1,7 m, 1209) de los círculos que dibuja, con un recall del 47-72 %. Falla sobre todo en la mitad cercana (bola grande y rápida, a veces tapada por el jugador o los postes). Tarda ≈5 min por 30 s de vídeo en el portátil. Las identidades, posiciones y mapas de calor ya funcionan sin bola; la bola haría falta para golpes, ganadores y errores (tarea 14).

## Medición de entrenamiento en el portátil (9 dic 2026)
Modelo de 11,3 M de parámetros, entrada 8 fotogramas de 512×288 (27 canales). Portátil: 4 núcleos / 8 hilos, 8 GB de RAM, sin GPU.

| Lote | Hilos | s por paso | Memoria pico | Época de 2000 secuencias |
|---|---|---|---|---|
| 2 | 8 | 6,8 | 2,3 GB (3,6 comprometida) | 1,9 h |
| 2 | 4 | 10,0 | 2,3 GB | 2,8 h |
| 8 | 4-8 | 70 | 10 GB (usa paginación) | ≈4,9 h |

Lo viable es lote 2 con los 8 hilos (≈3,4 s por secuencia) y el portátil dedicado: mientras entrena no se puede usar para otra cosa.

## Opciones
1. **CPU del portátil, por la noche.** Unas 1500 secuencias × 2 épocas ≈ 3 h. Posible con pocos datos. Sin coste ni datos fuera del ordenador.
2. **Congelar la parte de entrada del modelo** y entrenar solo las capas finales: menos cálculo por paso (sin medir aún) y menos riesgo de olvidar lo que ya sabe con pocos datos. Se prueba primero.
3. **Alquiler puntual de GPU** (horas, no semanas): 6000 secuencias y varias épocas en un par de horas. Implica subir fotogramas de partidos a un servicio externo: **no se hace sin decisión expresa del autor** (privacidad; los jugadores consintieron grabar, no necesariamente subir).
4. **Prescindir de la bola** en la v1 y estimar golpes por posiciones y audio.

## Herramienta de marcado (propuesta)
Comando `padel bola-marcar PARTIDO` (ventana local con OpenCV, minimalista): muestra fotogramas de tramos de juego elegidos (sobre todo con la bola en la mitad cercana, donde el modelo falla), un clic sobre la bola, una tecla para «no se ve» y otra para saltar; guarda `ball_labels.csv` en la carpeta del partido (nunca en el repositorio). Se marca **un fotograma de cada 4** y se interpola entre marcas cercanas; el modelo se entrena con secuencias de 8 fotogramas consecutivos.
- Cuántas marcas: 600-1000 fotogramas marcados (≈1 h de trabajo), de 10-15 jugadas variadas de 2-3 partidos, con y sin bola visible.
- Dónde entrenar: opción 1 + 2 primero; medir el acierto con las 22 imágenes de revisión de cada partido (que no se usan para entrenar). Si no mejora ≥10 puntos en la mitad cercana, valorar la opción 3.

## Tiempo de la bola en el análisis
Aplicar la bola **solo dentro de los puntos** (≈50 % del tiempo) reduce a la mitad el coste, pero hoy un partido de 90 min costaría ≈3-4 h de bola; haría falta además bajar resolución o recortar la pista. Objetivo: ≤1 h por partido de 90 min. Depende de detectar bien los puntos (tarea 7).

## Decisión pendiente
Del autor: (a) ¿se empieza con las opciones 1-2 en el portátil? (b) ¿se descarta la opción 3 por privacidad? (c) ¿cuánto tiempo de marcado está dispuesto a dedicar (≈1 h)?
