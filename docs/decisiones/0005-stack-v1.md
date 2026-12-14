# ADR 0005 — Stack de la v1

Estado: **aceptado** (14 dic 2026). El autor elige **interfaz web local abierta en el navegador**.

## Contexto
La v0 es una línea de comandos que funciona en un portátil Windows sin GPU, con todo el proceso local y los vídeos sin salir del ordenador. Un partido de 25 min tarda ~2,5 h. Resultados en `docs/06-resultados-v0.md`.

## Propuesta
- **Aplicación de escritorio para Windows**, con un asistente de pocos pasos (elegir vídeo, 4 clics de pista, confirmar jugadores, dejar procesar, ver el informe). Sin servidores ni cuentas.
- **Reutilizar el paquete `padel`** tal cual (la lógica no depende de la CLI). Interfaz con un marco de escritorio de licencia permisiva (candidatos a comprobar en su fuente oficial: Qt for Python LGPL como librería dinámica, o interfaz web local servida por el propio programa y abierta en el navegador).
- **Procesar en segundo plano** y reanudable (ya lo es), con barra de progreso y tiempo restante.
- **Datos y modelos fuera de la app**, en una carpeta elegida por el usuario. Sin telemetría ni red salvo descarga explícita de modelos.
- **Aceleración opcional**: si hay GPU, usar el mismo ONNX; el rendimiento actual en CPU sirve como mínimo.

## Pendiente antes de decidir
1. Decidir el camino de la bola: modelo ya entrenado (licencia por confirmar), ajuste con vídeos propios, o prescindir de ella.
2. Elegir marco de interfaz tras comprobar licencias.

## Consecuencias
Mantener la app local protege la privacidad (requisito no negociable), pero el tiempo de proceso depende del portátil del usuario; es el principal coste frente a una solución en la nube, descartada por privacidad.

## Decisión (14 dic 2026)
- **Interfaz: web local.** El propio programa sirve páginas en `127.0.0.1` (solo el propio ordenador, sin salir a la red) y las abre en el navegador, con el asistente de pocos pasos de la propuesta. No se usa Qt ni ventanas propias.
- **Bola:** seguimiento con TrackNetV3 ajustado en local (ADR 0009). El **ganador de cada punto queda fuera de la v1**: el experimento del ADR 0010 dio una cobertura del 15 % y no es fiable.
- **Tiempo de proceso:** el límite de 3 h para 90 min deja de ser condición. El autor prioriza la fiabilidad sobre la velocidad; la medida real es de unas 3 h 10 min para 90 min (≈2 min por minuto de vídeo, dos partes de 31 min).
- **Pendiente al empezar la v1:** elegir el servidor web y comprobar su licencia en su fuente oficial antes de añadirlo (`THIRD_PARTY.md`); exigir que escuche solo en `127.0.0.1`.
