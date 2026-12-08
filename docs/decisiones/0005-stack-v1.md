# ADR 0005 — Stack de la v1 (propuesto)

Estado: **propuesto** (8 dic 2026), pendiente de decisión del autor.

## Contexto
La v0 es una línea de comandos que funciona en un portátil Windows sin GPU, con todo el proceso local y los vídeos sin salir del ordenador. Un partido de 25 min tarda ~2,5 h. Resultados en `docs/06-resultados-v0.md`.

## Propuesta
- **Aplicación de escritorio para Windows**, con un asistente de pocos pasos (elegir vídeo, 4 clics de pista, confirmar jugadores, dejar procesar, ver el informe). Sin servidores ni cuentas.
- **Reutilizar el paquete `padel`** tal cual (la lógica no depende de la CLI). Interfaz con un marco de escritorio de licencia permisiva (candidatos a comprobar en su fuente oficial: Qt for Python LGPL como librería dinámica, o interfaz web local servida por el propio programa y abierta en el navegador).
- **Procesar en segundo plano** y reanudable (ya lo es), con barra de progreso y tiempo restante.
- **Datos y modelos fuera de la app**, en una carpeta elegida por el usuario. Sin telemetría ni red salvo descarga explícita de modelos.
- **Aceleración opcional**: si hay GPU, usar el mismo ONNX; el rendimiento actual en CPU sirve como mínimo.

## Pendiente antes de decidir
1. Grabar un partido con cámara elevada y repetir la medición.
2. Decidir el camino de la bola: modelo ya entrenado (licencia por confirmar), ajuste con vídeos propios, o prescindir de ella.
3. Elegir marco de interfaz tras comprobar licencias.

## Consecuencias
Mantener la app local protege la privacidad (requisito no negociable), pero el tiempo de proceso depende del portátil del usuario; es el principal coste frente a una solución en la nube, descartada por privacidad.
