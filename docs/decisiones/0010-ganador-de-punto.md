# ADR 0010 — Quién gana cada punto: reglas del pádel y qué se puede ver en el vídeo

Estado: propuesto.

## Contexto
El informe necesita saber qué pareja gana cada punto sin que el usuario lo marque. La decisión se
toma según el reglamento oficial: **Federación Internacional de Pádel, «Reglas del Pádel»**
(<https://www.padelfip.com/wp-content/uploads/2025/12/FIP_Reglas-del-Padel.pdf>, ed. dic. 2025).
Los artículos están citados según ese documento.

## Reglas que se aplican (y cómo se ven en el vídeo)
- **Doble bote** (R. 13c) y **la bola bota en tu campo y sale por encima de la pared o por una
  puerta** (R. 13d): pierde el lado donde botó por última vez. Es la regla principal.
- **Devolución correcta** (R. 14b–e, i): la bola bota en el campo contrario y después toca pared,
  valla, red o sale de la pista. Gana quien golpeó. El rebote en pared tras el bote **no** cambia el
  resultado, así que se ignora cualquier contacto posterior.
- **La bola bota en el campo propio tras tu golpe** (R. 13l) o **toca la red y cae en el propio
  campo**: pierde quien golpea. Es el mismo caso que «último bote en su lado».
- **La bola cae fuera de la pista** (R. 13d, 13g): pierde quien golpeó. Se necesita saber quién fue
  el último golpeador (el jugador más cercano a la bola en el golpe de audio).
- **La bola toca pared o valla del campo contrario antes de botar** (R. 13g, 13h): pierde quien
  golpea, aunque después bote en la pista. Se detecta un giro brusco de la bola sin bote ni golpe;
  si aparece, el punto se deja **sin determinar** (no se decide).
- **Saque fallado, doble falta, red en el saque** (R. 7, 9, 13q): un punto muy corto (≤ 2 golpes y
  < 6 s) se deja sin determinar.

## Lo que el vídeo no permite ver (siempre «sin determinar» o fuera de alcance)
Tocar la red o los postes (13a), doble golpe (13i, 13o), la bola que toca al jugador o a su
compañero (13j, 13k), saltar la red (13n), pies fuera de pista (13p). Si esto decide un punto, el
programa puede acertar mal el ganador; la comprobación a ojo mide con qué frecuencia pasa.

## Decisión
Se implementa `padel resultado` (`src/padel/points/outcome.py`). Solo se pone ganador cuando el
último bote de la bola dentro de la pista es claro; el resto queda «sin determinar» con la razón.
La fiabilidad se mide revisando a ojo imágenes del último bote (sin que el usuario marque nada).
