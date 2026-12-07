# 0006 — Identidades J1-J4 y color de la ropa

Fecha: 7 dic 2026 · Estado: aceptada (a revisar con más partidos)

## Contexto
Primera prueba (partido de 11,9 min): con seguimiento solo por posición, **28 %** de identidades
correctas; con color de ropa aprendido sobre la marcha, **53 %**. Fallos observados: público sentado dentro del margen de la máscara tomado por jugador;
las etiquetas saltan de persona cuando dos compañeros se cruzan; descansos y cambios de lado
contados como juego; tras un cambio de lado nada sigue a su persona.

## Decisión
1. **J1-J4 automáticos**, sin clics: en la primera muestra con dos personas en cada mitad,
   J1 = cercano izquierda, J2 = cercano derecha, J3 = lejano izquierda, J4 = lejano derecha
   (vistos desde la cámara). Son etiquetas; los nombres se pondrán después en `players.json`.
2. **Seguimiento propio de 4 identidades fijas** (velocidad constante + asignación exacta con
   ≤ 4 x 8 candidatos) en lugar de ByteTrack genérico: hay siempre 4 jugadores. Sin SciPy.
3. **Filtro de público**: se descartan personas con los pies a más de 0,4 m fuera de la pista y
   las que están quietas (≥ 30 % de las muestras en la misma celda de 1 m con dispersión
   ≤ 0,2 m).
4. **Color de la ropa** (histograma de color de torso y piernas, 42 valores) como señal
   para mantener las identidades al cruzarse y recuperarlas tras pausas y cambios de lado.
   Los cuatro colores se aprenden solos de todo el partido (agrupando las detecciones limpias;
   los 4 grupos que más se mueven por la pista son los jugadores, el público queda fuera) y
   quedan fijos: no se van contaminando con errores.
   No es reconocimiento facial ni corporal y no identifica a nadie fuera del partido; vive
   solo en la carpeta de trabajo del partido. CLAUDE.md prohíbe lo biométrico; el color de
   la ropa no lo es, pero queda registrado aquí por transparencia y se puede quitar.
5. **Tramos de juego**: intervalos con ≥ 2 identidades vistas, huecos ≤ 6 s unidos, mínimo 10 s.
   El calentamiento y los descansos se separan mejor en T-40; hoy el vídeo de depuración sirve
   para revisarlos.
6. Los resultados intermedios son `detections/chunk_*.json` y `tracks.json` (no Parquet: se
   evita una dependencia pesada; la v0 no la necesita).

## Consecuencias
- Si dos jugadores visten igual, el color no ayuda y se confía en la posición; esos cruces
  quedan marcados como dudosos.
- Una nueva versión del descriptor obliga a repetir la detección (~1 h por partido de 12 min).
