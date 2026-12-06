# Guía de grabación (v0) — basada en el primer fotograma de prueba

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

## Montaje recomendado
1. **Altura:** por encima del cristal de fondo (3 m) o al nivel de la malla, entre 3 y 4 m. El fondo reglamentario son 3 m de pared y 1 m de malla (4 m en total). Opciones: trípode con pértiga, o soporte con pinza en la malla del fondo (pedir permiso al club).
2. **Posición:** centrado en la línea central y lo más pegado posible al cerramiento.
3. **Si se graba a través del cristal:** objetivo apoyado contra el cristal (elimina reflejos), cristal limpio y evitando las juntas y postes.
4. **Encuadre:** que se vean las 4 esquinas de la pista, la red entera y algo de aire por encima para los globos. Si no entra con el objetivo normal, usar el gran angular (0,5x) y corregir la distorsión en la calibración.
5. **Vídeo:** 1080p a 60 fps (la bola mejora más con fps que con resolución). Modo avión, batería externa y espacio libre.
6. **Nivelado:** horizonte recto (usar la cuadrícula o el nivel de la cámara).

## Qué esperar de los vídeos actuales en la prueba v0
- Pareja cercana: posición y físico razonables.
- Pareja lejana: posiciones poco fiables.
- Bola: difícil en el campo lejano.
Sirven para montar el pipeline de extremo a extremo; para medir precisión real conviene grabar al menos un vídeo con el montaje elevado.

## Qué se aprendió de la calibración (iteración 1)
Con el montaje bajo (~1 m) la red tapa la línea de saque lejana y no hay líneas laterales pintadas, así que solo la línea de saque cercana y la central se detectan solas; el resto se marca con 4 clics (ADR 0003). Un pixel en el fondo lejano son 0,2-0,4 m. Los dos postes de la puerta del cristal en primer plano tapan franjas de imagen. Una cámara más alta (3-4 m) mejora todo esto.
