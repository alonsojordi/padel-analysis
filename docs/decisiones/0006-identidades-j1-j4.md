# 0006 — Identidades J1-J4 y color de la ropa

Fecha: 7 dic 2026 · Estado: aceptada (a revisar con más partidos)

## Contexto
Primera prueba (partido de 11,9 min): con seguimiento solo por posición, **28 %** de identidades
correctas; con color de ropa aprendido sobre la marcha, **53 %**, y con el método final, **97 %** en el partido con el que
se ajustó y **93 %** y **100 %** en los otros dos sin ajustar nada más (docs/06). Fallos observados: público sentado dentro del margen de la máscara tomado por jugador;
las etiquetas saltan de persona cuando dos compañeros se cruzan; descansos y cambios de lado
contados como juego; tras un cambio de lado nada sigue a su persona.

## Decisión
1. **J1-J4 automáticos**, sin clics. Son etiquetas; los nombres se pondrán después en
   `players.json`. Hay siempre 4 jugadores, así que no se usa un seguimiento genérico (ByteTrack):
   se usa uno propio de 4 identidades fijas.
2. **Detección** (ADR 0004) a 5 fotos por segundo, por bloques de 60 s reanudables
   (`detections/chunk_*.json`).
3. **Quitar lo que no es jugador**: personas con los pies a más de 0,4 m fuera de la pista,
   la zona de los postes de la red, celdas de 1 m ocupadas en ≥ 20 % de todas las muestras
   (objetos o público fijos detrás de la red) y celdas de 0,5 m casi inmóviles (≥ 8 % y
   dispersión ≤ 0,08 m). Los tramos que no salen de 0,6 m durante 10 s o más tampoco son jugadores.
4. **Color de la ropa** (histograma de torso y piernas, 42 valores). Los cuatro colores se
   aprenden solos de todo el partido: se agrupan las detecciones limpias y los 4 grupos que
   más se mueven por la pista son los jugadores. No es reconocimiento facial ni corporal y
   no identifica a nadie fuera del partido; vive solo en la carpeta de trabajo. CLAUDE.md
   prohíbe lo biométrico; el color de la ropa no lo es, pero queda registrado aquí por
   transparencia y se puede quitar.
5. **Tramos cortos (tracklets)**: las personas se enlazan de muestra en muestra solo por
   posición y el tramo se corta cuando dos personas se acercan a menos de 1,3 m (ahí se
   intercambian identidades). Cada tramo recibe un color medio, mucho más fiable que una sola caja.
6. **Asignación**: los tramos se asignan a J1-J4 del más largo al más corto, nunca la misma
   identidad a dos tramos simultáneos. Los colores se refinan 4 rondas con esa misma regla
   (dos tramos vivos a la vez son personas distintas), lo que separa colores que el primer
   agrupamiento había mezclado.
7. **Tramos de juego**: intervalos con ≥ 3 identidades dentro de la pista, huecos ≤ 4 s
   unidos, mínimo 20 s. Los descansos largos quedan fuera; el paseo del cambio de lado (10-15 s)
   aún cuenta como juego y se afinará en T-40 junto con el calentamiento.
8. Resultados intermedios en JSON (`detections/`, `tracks.json`, `segments.json`), no Parquet:
   se evita una dependencia pesada que la v0 no necesita.

## Cómo se mide
`padel process` imprime una **coherencia de color** automática (cuántas etiquetas caen sobre la
persona cuyo color encaja más) y `padel eval --muestra` saca 20 fotogramas al azar en juego;
se rellena `identity_checks.csv` (ok / mal / no_visible por J) y `padel eval` da el porcentaje.
`padel process --ajuste NOMBRE=valor` (oculto) permite probar variantes en segundos sin repetir
la detección.

## Consecuencias y riesgos
- Si dos jugadores visten parecido (en la prueba, dos camisetas azules), el color no basta y
  son los que se confunden al cruzarse; esos casos son los fallos que quedan.
- Si los dos compañeros visten igual (equipación de club), el color no separa a la pareja y
  habrá que apoyarse en la posición; sin probar todavía.
- Una nueva versión del descriptor de color no obliga a repetir la detección: se recalculan
  solo los colores (unos minutos).
- Los tres partidos de prueba tienen los mismos 4 jugadores: hay que validar con otros jugadores
  y con parejas que vistan igual.

## Actualización (7 dic 2026): compañeros con ropa igual
Los 3 vídeos de prueba tienen jugadores que visten distinto, pero en partidos reales los dos compañeros suelen vestir igual. Para medir el daño se simuló: se sustituyen los modelos de color de cada pareja por su media y se compara con el resultado con los colores reales (`padel identidad-sim`, herramienta oculta de desarrollo).

| Partido | Acuerdo con ropa igual simulada (sin cambiar de nombre) | Permitiendo permutar los nombres |
|---|---|---|
| 11,9 min | 0 % (cubierto 81 %) | 96 % |
| 16,9 min | 28 % | 64 % |
| 25,7 min | 20 % | 74 % |

Lectura: el método actual (color + tramos + refinado con restricciones) aguanta bien en un partido y falla en estancias largas de los otros dos; los compañeros se intercambian en parte del partido. Se probaron dos alternativas sin color y **se descartaron por ser peores**: (1) seguir a cada persona solo por continuidad y estructura de equipos (acuerdo ≈ 30 %, etiqueta solo la mitad de las muestras, porque el detector fragmenta a las personas en más de 1 400 tramos, la mayoría de 1-2 muestras); (2) volver a decidir quién es quién dentro de cada pareja por posición y orden de lado (85 % con ropa distinta, donde el color acierta casi el 100 %).

Decisión: mantener el método actual y **avisar** cuando los dos compañeros visten parecido (distancia de color entre ellos < 0,3): `padel process` imprime un aviso y esa pareja debe revisarse. Siguiente paso (v1): confirmación del usuario al inicio de cada pareja y, en los dudosos, un clic por tramo; y un detector que no fragmente tanto a las personas (el origen de gran parte de los fallos).

## Actualización 9 dic 2026: conjunto de agrupaciones de color
El agrupamiento de colores (k-means) es inestable: según el arranque y el umbral con que se reduzcan las cajas (solo las grandes, cercanas, tienen colores más limpios) un partido puede mezclar dos jugadores todo el partido. Quedarse con un umbral fijo mejoraba unos partidos y empeoraba otros sin patrón (con cajas ≥0,3 del percentil 90, 1209 pasaba de 70 % a 91 % pero 1158 bajaba a 94 %; con 0,5 el 1210 caía a 53 %).
**Decisión:** probar 8 arranques con varios umbrales (todas las detecciones y cajas ≥0,2/0,3/0,4/0,5) y quedarse con la agrupación cuyos cuatro grupos están más separados entre sí y cubren más detecciones (`lookmodel.build_look_models`, `ENSEMBLE`). Sustituye a los 8 arranques completos por coherencia del ADR 0007 (`COLOUR_SEEDS = 1`), y es más rápida. Con el banco de regresión: 1158 98 %, 1140 96 %, 1210 88 %, 1209 90 % (antes 98/75/84/70; versión rápida sola 98/96/88/72). Es sensible al número de arranques (3 o 16 empeoran algún partido), por eso el banco valida cada cambio. Nombrar a las parejas por orden de aparición (`PAIR_NAMING`) no cambió nada con estos 4 partidos y queda desactivado.

## Actualización 9 dic 2026: compañeros con ropa igual y pista de posición
Los jugadores suelen empezar cada punto en la misma posición. Cuando el color no distingue a dos compañeros, el programa añade un pequeño coste (`POSITION_WEIGHT = 0,1`) a cada identidad según lo lejos que quedó su tramo más cercano en el tiempo: desempata sin imponerse al color. Medido con ropa igual simulada (`padel identidad-sim`, acuerdo exacto con la referencia): 1158 de 16 % a 60 %, 1210 de 0 % a 51 % (cruzando compañeros, 42 % → 60 % y 100 % → 100 %). Con ropa real y el banco: sin cambios de identidad salvo 1210 88 % → 86 % (dentro de la tolerancia); con peso 0,2 el 1209 bajaba de 90 % a 87 %, así que se queda 0,1. Un desvanecimiento con el tiempo (`POSITION_TAU_S`, 300 s) no mejoró de forma consistente y no se usa.
Sigue el aviso cuando dos compañeros visten parecido (distancia de color < 0,3). Pendiente: que el programa pregunte entonces quién es quién (imagen con las 4 cajas).
