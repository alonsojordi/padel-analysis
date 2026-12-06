# 0003 — Calibración de pista semiautomática con modelo de cámara

Fecha: 6 dic 2026 · Estado: aceptada (a revisar con un montaje elevado)

## Contexto
Con el móvil a ~1 m de altura detrás del cristal, la línea de saque lejana y las líneas
laterales no se ven: la red las tapa y las paredes no tienen línea pintada. Solo son fiables la
línea de saque cercana y la línea central. Una homografía suelta (8 incógnitas) no se puede
resolver con ellas.

## Pruebas (3 vídeos de prueba, 1280x720)
- Detección totalmente automática, usando también la cinta de la red y los bordes del césped:
  en cuatro rondas de ajuste, la cinta se confundió siempre con la malla, la base de la red o
  estructuras del fondo (la franja de la red es toda brillante). Dos de tres partidos con la
  pista colapsada; la confianza basada solo en el residuo de líneas daba 0,92 con una cámara a
  11 cm del suelo.
- Línea de saque cercana y línea central: detectadas bien en los 3 partidos (error ≤ 5 px).

## Decisión
1. Modelo de cámara de 7 parámetros (focal, 3 ángulos, posición) en lugar de una homografía
   libre; siempre da una cámara físicamente posible.
2. Modo por defecto **semiautomático**: línea de saque cercana y central automáticas, más 4 clics
   del usuario (base de los postes de la red y esquinas del fondo lejano). ~2 min por partido.
3. La confianza automática vale 0 si la cámara no es plausible (focal, altura, posición, ángulos).
   La calibración totalmente automática se mantiene y se usa si supera 0,6; si no, pide los clics.
4. Modo `--manual` (12 puntos) como último recurso.

## Consecuencias
- Cada vídeo nuevo con montaje similar necesita 4 clics.
- Con simulaciones: clics con 2 px de error dan un error de posición de 0,1-0,3 m en la mitad
  cercana. Con la cámara tan baja, la mitad lejana queda muy comprimida: 1 px en el fondo lejano
  son 0,2-0,4 m de profundidad. Documentado en `03-guia-grabacion.md`.
- Con una cámara elevada (3-4 m) la detección automática debería funcionar mejor: repetir la
  prueba cuando haya un vídeo así.
