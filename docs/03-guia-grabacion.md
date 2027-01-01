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
- Bola: mejor en la mitad lejana y en el aire que en la cercana (TrackNetV3, ver `06-resultados.md`).

## Qué se aprendió de la calibración (iteración 1)
Con el montaje bajo (~1 m) la red tapa la línea de saque lejana y no hay líneas laterales pintadas, así que solo la línea de saque cercana y la central se detectan solas; el resto se marca con 4 clics (ADR 0003). Un pixel en el fondo lejano son 0,2-0,4 m. Los dos postes de la puerta del cristal en primer plano tapan franjas de imagen. Es una limitación asumida del montaje (ADR 0008).

## Qué grabar para validar el programa (E1 y E2)
Con el montaje de referencia de arriba (mismo móvil, misma altura, mismo encuadre). Todo con el consentimiento de las personas que salgan. Los vídeos se quedan en tu ordenador; nada de esto va al repositorio.

### E1. Otros jugadores y ropa parecida
Sirve para saber si el programa distingue a los jugadores cuando no son los de siempre.
1. **Un partido de 10-15 minutos con otros cuatro jugadores**, que no hayan salido en los vídeos de prueba. Mejor con ropa de colores distintos entre sí.
2. **Otro partido de 10-15 minutos con ropa parecida** entre compañeros de pareja (por ejemplo, los dos de camiseta negra), o entre las dos parejas. Es el caso difícil: el programa lo detecta y te pide confirmar quién es quién.
3. **Un partido con jugadoras o jugadores de distinta altura** si es posible (cambia lo que mide el recuadro de cada persona).
4. **Una pista distinta** (otro club o otra pista del mismo), con la misma colocación del móvil, para comprobar que la calibración y la detección no dependen de una sola pista.
5. Para cada partido, anota **cuántas personas juegan y quién es quién** (J1-J4, de izquierda a derecha en el lado cercano) y si hay público o gente en pistas vecinas.
6. Después, en la web: importar, calibrar, procesar, confirmar «quién es quién» y revisar unos pocos puntos. Con eso se mide el acierto de identidades frente a tu confirmación.

### E2. Recorrido medido para validar distancias
Sirve para saber si los metros que calcula el programa son los de verdad.
1. **Material:** una cinta métrica (5-10 m) y cuatro marcas en el suelo (conos, cinta de colores o los propios números de la pista).
2. **Recorrido:** una persona camina o trota a ritmo constante por un recorrido de longitud conocida, por ejemplo la línea de fondo de lado a lado (10 m), de la línea de saque a la red (6,95 m) y un rectángulo de 10 × 6,95 m. Mide cada tramo con la cinta.
3. **Repeticiones:** cada recorrido al menos 3 veces, una en el lado cercano y otra en el lejano. En el lejano el error será mayor; por eso se prueban por separado.
4. **Grabación:** con el móvil fijo, empieza con 5 segundos con la persona parada en una marca y acaba parada en otra. Di en voz alta o anota la hora de cada salida y llegada.
5. **Anota** (en un papel o en un mensaje a ti mismo): el recorrido, la longitud medida, qué lado y cuántas veces.
6. Después se procesa como un partido, se mira la distancia que sale para esa persona y se compara con los metros medidos. Hasta ahora, en los partidos se observó que la distancia sale entre un 15 % menos y un 35 % menos que lo esperado, y la mitad lejana hasta 0,5 m más cerca de la red: este recorrido dirá cuánto de eso es real.

### Qué me tienes que decir al terminar
El nombre de cada vídeo, de qué prueba es (E1 o E2) y las medidas de la cinta. Con eso preparo la comparación sin que tengas que hacer nada más.
