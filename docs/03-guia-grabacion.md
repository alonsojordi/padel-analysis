# Guía de grabación

Fecha: 6 dic 2026

## Diagnóstico del montaje actual
Móvil detrás del cristal de fondo, centrado, a ~1 m de altura, grabando a través del cristal.

| Aspecto | Estado | Impacto en el análisis |
|---|---|---|
| Centrado en la línea central | Bien | Simetría útil para la calibración |
| Altura (~1 m) | Muy baja | La mitad lejana queda comprimida en unos 70 px de alto frente a unos 500 px de la mitad cercana (aprox.): la posición de la pareja lejana tendrá errores grandes |
| Red | Tapa el suelo del campo lejano | Los pies de los jugadores lejanos quedan detrás de la banda de la red; la homografía usa los pies |
| Postes del cristal | Dos barras verticales en primer plano | Ocultan a la pareja cercana cuando se pega a las esquinas (salidas de pared) |
| Reflejos en el cristal | Cielo y rótulo reflejados | Bajan el contraste y pueden generar falsas detecciones de bola |
| Inclinación | Ligeramente girado (la línea de saque no está horizontal) | Corregible en la calibración, pero mejor nivelar |
| Personas fuera de pista y pista vecina al fondo | Visibles | Se filtran con la máscara de pista |
| Luz | Nublado, uniforme | Bien |

## Montaje de referencia: cámara baja (ADR 0008)
El montaje es **un solo móvil a 1-1,7 m de altura, pegado al cristal de fondo**. No se usa cámara elevada ni segundo móvil. Buenas prácticas a esa altura:
1. **Centrado entre los postes:** en la línea central de la pista, en el hueco entre los dos postes del cristal de fondo, para que no tapen a los jugadores y la imagen sea simétrica.
2. **Objetivo contra el cristal:** apoyado en él, con el cristal limpio y evitando juntas y postes. Elimina reflejos y falsas detecciones.
3. **Lo más alto posible dentro de 1-1,7 m:** cada centímetro de altura reduce la compresión de la mitad lejana. No inclinar el móvil hacia arriba más de lo necesario.
4. **Nivelado:** horizonte recto (cuadrícula o nivel de la cámara). Un giro de 2-3° se corrige en la calibración, pero mejor evitarlo.
5. **Encuadre:** que se vean la línea de saque cercana entera, la línea central, los dos postes de la red y las dos esquinas lejanas, con algo de aire para los globos. Sin gran angular si no hace falta; si se usa (0,5x), usar siempre el mismo.
6. **Vídeo:** 1080p a **60 fps**, **sin HDR** (desactivar HDR/Dolby Vision en los ajustes de la cámara: evita el paso a SDR y ahorra proceso). Modo avión, batería externa y espacio libre.
7. **Misma posición todo el partido:** móvil fijo, sin zoom ni cambios de encuadre. Un cambio obliga a repetir la calibración.
8. **Antes de empezar:** comprobar en la primera imagen que se ven las líneas de saque y los postes de la red.

## Qué esperar de este montaje
- Pareja cercana: posición ≈ 0,3 m de error y físico razonables.
- Pareja lejana: posiciones menos fiables (1 px = 0,2-0,4 m); sus métricas se marcan como aproximadas.
- Bola: mejor en la mitad lejana y en el aire que en la cercana (TrackNetV3, ver `06-resultados-v0.md`).

## Qué se aprendió de la calibración (iteración 1)
Con el montaje bajo (~1 m) la red tapa la línea de saque lejana y no hay líneas laterales pintadas, así que solo la línea de saque cercana y la central se detectan solas; el resto se marca con 4 clics (ADR 0003). Un pixel en el fondo lejano son 0,2-0,4 m. Los dos postes de la puerta del cristal en primer plano tapan franjas de imagen. Es una limitación asumida del montaje (ADR 0008).
