# ADR 0008 — Montaje de referencia: cámara baja

Fecha: 8 dic 2026 · Estado: aceptada (decisión del autor)

## Contexto
Los vídeos de prueba se graban con un móvil detrás del cristal de fondo, a 1-1,7 m de altura. Se valoró una cámara elevada (3-4 m) o un segundo móvil. El autor las descarta: el uso real será con un solo móvil, sin montajes especiales.

## Decisión
- El montaje de referencia es **un solo móvil a 1-1,7 m, pegado al cristal de fondo y centrado**. No habrá cámara elevada ni segundo móvil.
- Todas las mediciones y mejoras se hacen para ese montaje. Lo que no se pueda hacer bien con él (pareja lejana, bola cercana) se resuelve con mejor software, no con otra cámara, o se marca como aproximado.
- `docs/03-guia-grabacion.md` recoge las buenas prácticas para esta altura.

## Consecuencias
- Se retiran de los pendientes «grabar a 3-4 m» y todo lo que dependía de ello (ADR 0003, ADR 0005, plan v0). Lo ya escrito en `docs/06-resultados-v0.md` queda como histórico.
- La calibración sigue siendo semiautomática (ADR 0003): la red tapa la línea de saque lejana y no hay líneas laterales.
- Las posiciones de la mitad lejana serán menos fiables (1 px = 0,2-0,4 m): las métricas de ese lado se marcan como aproximadas.
- Un partido grabado en 1,7 m (2026-12-08) es el partido de referencia nuevo para medir mejoras.
