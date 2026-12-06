# App de análisis de pádel por vídeo — Diseño funcional (v1)

Fecha: 6 dic 2026 · Basado en `01-requisitos.md`

## 1. Principios de diseño
- **Local primero.** El vídeo nunca sale del portátil. El móvil consulta informes en la red local.
- **La máquina propone, la persona decide.** Todo evento automático (golpe, punto, ganador/error) lleva un nivel de confianza y se puede corregir. Se revisan primero los dudosos.
- **Honestidad del dato.** Cada métrica muestra su origen (automática / corregida) y su fiabilidad esperada. Nada de números inventados con apariencia de precisión.
- **Cada corrección mejora el sistema.** Las correcciones se guardan como datos etiquetados para reentrenar los modelos (bucle de mejora).
- **Evidencia en vídeo.** Todo consejo enlaza a los clips que lo justifican.

## 2. Perfiles
| Perfil | Qué hace | v1 |
|---|---|---|
| Analista (autor) | Importa vídeos, calibra, procesa, revisa y genera informes | Sí (ordenador) |
| Jugador | Consulta su informe, clips y evolución | Sí (móvil, red local) |
| Entrenador | Consulta informes de sus alumnos, edita biblioteca de ejercicios | Parcial (misma vista que el jugador + biblioteca) |

En v1 no hay cuentas ni login: es una app de un solo usuario en el portátil. Los "jugadores" son perfiles locales.

## 3. Flujos principales

### F1. Grabar (móvil)
1. Abrir "Asistente de grabación".
2. La app muestra una guía superpuesta sobre la cámara: silueta de la pista, nivel horizontal y comprobación de que se ven las 4 esquinas y la red.
3. Recomendaciones: cámara centrada en el fondo, lo más alta posible (pértiga o soporte en la valla), 1080p, 30 o 60 fps, modo avión, batería y espacio suficientes. Detalle en `03-guia-grabacion.md`.
4. Grabar (cámara nativa o de la app). Al terminar, recordatorio de pasar el vídeo al portátil (cable o red local).

### F2. Importar partido (ordenador)
1. Seleccionar archivo de vídeo (no se copia; se referencia y se genera una versión ligera para la interfaz).
2. Datos: fecha, club, pista, tipo (partido / entrenamiento / clips), formato (sets, punto de oro sí/no).
3. Confirmar consentimiento de los 4 jugadores (casilla obligatoria + fecha).

### F3. Calibrar pista
1. Elegir un fotograma limpio.
2. Marcar los puntos de la pista que pide la guía (esquinas, líneas de saque, red). La app propone y el usuario ajusta.
3. Vista previa: la pista 2D superpuesta para validar.
4. Recortar inicio y fin del vídeo (calentamiento fuera).

### F4. Identificar jugadores
1. La app detecta a las personas en un fotograma.
2. El usuario toca a cada jugador y le asigna un perfil (existente o nuevo), equipo y lado (drive / revés).
3. Si el tracking pierde a alguien durante el procesado, se pedirá reasignación en la revisión.

### F5. Procesar
1. Elegir calidad: Rápida (menos fotogramas) / Normal / Máxima (para dejar de noche).
2. Cola de trabajos con progreso, tiempo estimado, pausa y reanudación (si se cierra el portátil, continúa donde lo dejó).
3. Aviso al terminar (notificación de escritorio).

### F6. Revisar y corregir
1. Línea de tiempo del partido dividida en puntos.
2. Por cada punto: quién saca, golpes detectados (jugador, tipo, momento), cómo acaba (ganador / error no forzado / error forzado) y quién lo cierra.
3. Filtro "Revisar dudosos primero": ordena por confianza baja.
4. Corrección rápida con teclado: cambiar jugador, tipo de golpe, resultado, añadir o borrar golpe, partir o unir puntos.
5. Marcador: se reconstruye a partir de los puntos; el usuario confirma el resultado final y la app señala incoherencias.
6. Estado de revisión por punto (sin revisar / revisado).

### F7. Informe del partido
Secciones:
- **Resumen**: resultado, duración, puntos jugados, 3 claves del partido.
- **Por pareja**: puntos ganados por ganador vs por error del rival, rachas, momentos clave (bolas de break, punto de oro).
- **Por jugador**: físico, posicionamiento, golpes, ganadores y errores, puntos fuertes y débiles.
- **Clips**: lista filtrable (por jugador, golpe, resultado).
- **Consejos y plan de entrenamiento** (F8).
- Indicador por sección: % de eventos revisados.

### F8. Consejos y plan de entrenamiento
1. Motor de reglas detecta patrones (p. ej. "60 % de errores no forzados del jugador X son en volea de revés").
2. LLM local redacta los consejos en lenguaje natural a partir de las métricas (nunca del vídeo), citando la evidencia y enlazando clips.
3. Plan de entrenamiento: 2-4 focos prioritarios con ejercicios de una biblioteca editable (el entrenador puede añadir los suyos).
4. Aviso: orientativo, no sustituye a un entrenador.

### F9. Evolución del jugador
- Histórico de partidos del perfil.
- Gráficas de evolución de métricas clave (errores no forzados por juego, % tiempo en red, distancia, etc.).
- Comparación entre dos partidos.

### F10. Consultar en el móvil (red local)
1. En el ordenador, "Compartir en mi red" muestra un código QR.
2. El móvil abre la web local: informes, clips y evolución.
3. Solo funciona con el portátil encendido y en la misma wifi. Acceso protegido con un PIN.

### F11. Exportar
- Informe en PDF.
- Clips MP4 (sueltos o recopilatorio por jugador).
- Datos en CSV/JSON.
- "Resumen para IA externa": texto con estadísticas (sin vídeo ni nombres, opcional) para pegar en Claude u otro asistente.

### F12. Gestión y privacidad
- Perfiles de jugadores: crear, fusionar, borrar.
- Borrar un partido o todos los datos de un jugador (incluye clips, métricas y datos de entrenamiento derivados).
- Ajustes: carpeta de trabajo, calidad por defecto, idioma, tema claro/oscuro.

## 4. Mapa de pantallas
**Ordenador:** Inicio (partidos y cola) · Importar · Calibrar · Identificar jugadores · Procesando · Revisión (vídeo + línea de tiempo + panel de evento) · Informe · Jugador (evolución) · Biblioteca de ejercicios · Ajustes.

**Móvil:** Asistente de grabación · Lista de partidos · Informe · Clips · Mi evolución.

## 5. Catálogo de métricas v1
Fiabilidad esperada con un móvil en el fondo (a validar con los vídeos de prueba).

| Métrica | Cómo se obtiene | Fiabilidad |
|---|---|---|
| Posición, mapa de calor, % tiempo red/fondo/transición | Detección de jugadores + homografía | Alta (pareja cercana), media (pareja del fondo) |
| Distancia recorrida, velocidad media y punta, nº sprints | Trayectoria de cada jugador | Media-alta |
| Distancia entre compañeros, huecos en pista | Posición de la pareja | Media-alta |
| Nº de puntos, duración, golpes por punto | Bola + movimiento + revisión | Media |
| Golpes por jugador | Momento de impacto + jugador más cercano | Media → revisión |
| Tipo de golpe (saque, resto, volea, bandeja, víbora, remate, globo, salida de pared, fondo) | Pose + posición + trayectoria | Baja-media → revisión obligatoria en v1 |
| Ganadores / errores no forzados / forzados | Último golpe + resultado del punto | Baja-media → revisión |
| Marcador y momentos clave | Reconstruido desde los puntos | Alta tras revisión |

**Fuera de v1:** dirección de bola y zonas de bote, uso de paredes, velocidad de bola, patrones del rival, técnica del gesto.

## 6. Requisitos no funcionales
- Windows 10/11, CPU Intel/AMD, sin GPU dedicada. Objetivo: partido de 90 min procesado en ≤ 4-6 h en calidad Normal; clips de 15 min en < 1 h.
- No duplicar vídeos grandes: trabajar con referencias, proxies ligeros y clips cortos.
- Reanudable ante cierres o suspensión.
- Interfaz en español (preparada para catalán e inglés), modo oscuro, WCAG 2.2 AA.
- RGPD/LOPDGDD: consentimiento registrado, minimización (sin reconocimiento facial ni biométrico), borrado completo por jugador, todo en local.

## 7. Fases
- **v0 (prueba de concepto):** pipeline por línea de comandos sobre los 3 vídeos de prueba → posiciones, mapas de calor, físico y detección de puntos. Medir qué funciona con la cámara actual. Detalle en `04-diseno-tecnico-v0.md` y `05-plan-v0.md`.
- **v1:** app de escritorio con F2-F8, F10 y F11.
- **v2:** dirección de bola, paredes, patrones del rival, asistente de grabación (F1) y evolución avanzada.
- **v3:** técnica del gesto, reconocimiento automático de pista, valoración de producto comercial.

## 8. Criterios de aceptación de v0 (con los 3 vídeos de prueba)
- Los 4 jugadores seguidos > 90 % del tiempo de juego sin cambios de identidad sin corregir.
- Distancia recorrida coherente (contraste manual en un tramo).
- Detección de inicio y fin de punto ≥ 80 % de los puntos.
- Procesado de un vídeo de 15 min en < 1 h en el portátil.

## Pendiente
- Validar fiabilidades con los vídeos reales (v0).
- Mockups de las pantallas de Revisión e Informe (antes de la v1).
