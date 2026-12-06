# 0004 — Detector de jugadores

Fecha: 7 dic 2026 · Estado: aceptada (provisional hasta medir identidades en la iteración 3)

## Contexto
Hay que encontrar a los 4 jugadores en cada fotograma, solo con CPU, con una cámara baja detrás
del cristal. La pareja lejana mide ~80 px de alto en la copia 720p. Presupuesto: un partido de
15 min en menos de 1 h de proceso.

## Candidatos (licencias comprobadas en su fuente oficial)
- RF-DETR Nano (384 px) y Small (512 px): Apache-2.0 (los tamaños XL/2XL/Atto/Femto/Pico son
  PML 1.0 y están prohibidos). Exportados una vez a ONNX con `scripts/export_rfdetr.py` en un
  entorno aparte con PyTorch; la app solo necesita ONNX Runtime (MIT).
- YOLOX-s (640 px) y YOLOX-tiny (416 px): Apache-2.0, ONNX publicado en su release oficial.
- RTMDet se descartó: no publica ONNX listo y exportarlo exige mmdeploy; YOLOX cubre el mismo
  papel de alternativa clásica. `rtmlib` no se usa: envoltorio ONNX propio (`vision/detector.py`).

## Pruebas (`padel bench`, 200 fotogramas por partido, portátil sin GPU, todos los hilos)
Vista «completo» = fotograma entero. Vista «mosaicos» = dos mitades con solapamiento, a altura
completa, sin ampliar. «Falta lejana» = fotogramas con menos de 2 personas con confianza ≥ 0,5
en la mitad lejana de la pista. Medias de los 3 partidos (mosaicos: solo partido 1158, tras
corregir un error que cortaba las cajas por la red).

| Modelo | Vista | ms/foto | Jugadores en pista | Falta lejana |
|---|---|---|---|---|
| RF-DETR Nano | completo | ~230 | 3,5 | 26 % |
| RF-DETR Nano | mosaicos | ~405 | 4,1 | 12,5 % |
| RF-DETR Small | completo | ~420 | 3,6 | 21 % |
| RF-DETR Small | mosaicos | ~780 | 3,8 | 14,5 % |
| YOLOX-s | completo | ~155 | 3,4 | 33 % |
| YOLOX-s | mosaicos | ~310 | 3,7 | 19,5 % |
| YOLOX-tiny | completo | ~45 | 2,8 | 62 % |

Faltan en ~22-25 % de los fotogramas los dos jugadores cercanos con todos los modelos: jugadores
cortados por el borde de la imagen, tapados por los postes del cristal o descansos. No es un
fallo de detección.

## Decisión
1. Detector por defecto: **RF-DETR Nano** con **mosaicos** (≈ 0,4 s/foto). A 5 fps un partido
   de 15 min son ~30 min de proceso, dentro del presupuesto.
2. Alternativa rápida (vista previa, partidos largos): RF-DETR Nano a imagen completa (~0,23 s).
3. RF-DETR Small no compensa: el doble de tiempo por una mejora pequeña. YOLOX-tiny es
   demasiado débil con la pareja lejana.
4. La detección va detrás de la interfaz `PlayerDetector`: se puede cambiar sin tocar el resto.

## Consecuencias y riesgos
- Con mosaicos RF-DETR Nano da > 4 personas en pista en parte de los fotogramas (personas
  reales del público dentro de la máscara o cajas duplicadas en el solapamiento). La
  iteración 3 debe resolverlo con tracking, la asignación de 4 identidades y un NMS más estricto.
- Los pesos de RF-DETR no tienen URL de descarga fija: se generan con el script. El registro
  de modelos solo lista YOLOX por ahora.
- Rendimiento medido con la cámara baja de los vídeos de prueba; repetir con otro montaje.
