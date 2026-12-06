# Resultados v0

Se rellena con números reales al cerrar cada iteración. Indicar siempre vídeo, montaje de cámara (bajo / elevado), configuración y fecha.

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
