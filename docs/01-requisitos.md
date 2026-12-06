# App de análisis de partidos de pádel por vídeo — Requisitos (drill, 6 dic 2026)

## Visión
A partir del vídeo de un partido de pádel, generar estadísticas, puntos fuertes y débiles, consejos, plan de entrenamiento y clips de ejemplo para los 4 jugadores. Primero uso propio (el autor y su club/liga), después posible producto a la venta.

## Usuarios
- El autor (sus propios partidos)
- Jugadores del club/liga
- Entrenadores
- Futuro: producto comercial

## Captura de vídeo
- Móvil en trípode detrás del cristal de fondo.
- Vídeos típicos: partido completo 1080p (60-90 min) y clips de algunos puntos.
- Se quiere un asistente de grabación en el móvil (colocación de cámara).

## Análisis deseado
- Jugadores: los 4.
- Estadísticas: golpes por tipo (bandeja, víbora, remate, globo, volea, salida de pared, saque…), ganadores y errores (forzados/no forzados), marcador y momentos clave, físico (distancia, velocidad).
- Táctica/técnica: posicionamiento (mapas de calor, red vs fondo), dirección de bola y uso de paredes, técnica del gesto, patrones del rival.
- Salida: consejos redactados por IA, plan de entrenamiento, clips de ejemplo, evolución entre partidos.

## Prioridad v1
1. Posicionamiento y físico.
2. Golpes, ganadores y errores.
3. Clips + consejos IA.
(Técnica del gesto queda para más adelante.)

## Interacción
- Modo "revisar y corregir": la app propone eventos (golpes, puntos) y el usuario los valida/corrige.
- Identificación de jugadores: el usuario marca a cada jugador al inicio y le asigna un perfil. Sin reconocimiento biométrico.

## Restricciones técnicas
- Procesado en local. Hardware: portátil Windows Intel/AMD sin GPU dedicada.
- Tiempo de procesado aceptable: unas horas por partido.
- Privacidad: nada sale del ordenador (vídeos, informes). El móvil consulta informes solo en la red local.
- Presupuesto inicial: 0 €/mes.
- Consejos IA: primera prueba con LLM local; más adelante se valoran otras opciones.

## Plataformas
- Ordenador: subir vídeo, procesar, revisar y corregir eventos.
- Móvil: ver informes (en red local) y asistente de grabación.

## Desarrollo y plazos
- Claude Code + GitHub, con la documentación en `docs/`.
- Sin prisa: proyecto también de aprendizaje.

## Riesgos y puntos a resolver en el diseño
- Cámara a 1-2 m detrás del fondo: jugadores del fondo pequeños, oclusiones de los cercanos y bola difícil de seguir. Valorar cámara más alta (trípode con pértiga) y centrada. Ver `03-guia-grabacion.md`.
- CPU sin GPU: modelos pequeños, muestreo de fotogramas y procesado por lotes.
- Clasificación de golpes y errores no forzados es lo menos fiable: de ahí el modo revisar/corregir.
- Licencias de modelos (p. ej. Ultralytics YOLO es AGPL-3.0): relevante si se vende.
- RGPD: se graba a terceros; informar y pedir consentimiento a los jugadores.

## Referencias encontradas
- Open source: Joao-M-Silva/padel_analytics (GitHub), Padex (PyPI), dataset PadelTracker100 (CC BY 4.0, Zenodo 10.5281/zenodo.17020011).
- Competencia: Padel AI, PadelRadar (iOS, en el dispositivo), aiball y PADMI (cámaras de pista), Padelize.
