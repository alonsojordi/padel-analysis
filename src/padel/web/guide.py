"""Plain-language user guide and the short start box of the home page."""

from __future__ import annotations

STEPS = (
    (
        "1. Nuevo partido",
        "Elige el vídeo del móvil. Se copia su información; el original no se toca.",
    ),
    (
        "2. Calibrar",
        "Haz 4 clics en las esquinas de la pista para que el programa sepa dónde está.",
    ),
    (
        "3. Procesar y confirmar",
        "Pulsa «Procesar». Al acabar de buscar a los jugadores te pide confirmar quién es quién.",
    ),
    ("4. Revisar puntos", "Comprueba cuándo empieza y acaba cada punto y quién lo gana."),
)

START_BOX = (
    '<div class="card" id="inicio" style="display:none"><b>Para empezar</b><ol class="plain">'
    + "".join(f"<li><b>{t[3:]}</b>: {d}</li>" for t, d in STEPS)
    + '</ol><p class="msg"><a href="/guia">Ver la guía completa</a> · '
    '<a href="#" id="cerrar-inicio">Cerrar</a></p></div>'
    "<script>(function(){var b=document.getElementById('inicio');"
    "if(!localStorage.getItem('padel-inicio-cerrado'))b.style.display='block';"
    "document.getElementById('cerrar-inicio').onclick=function(e){e.preventDefault();"
    "localStorage.setItem('padel-inicio-cerrado','1');b.style.display='none'}})()</script>"
)

GUIDE_BODY = """
<h1>Guía</h1>
<p class="sub">Todo se hace en tu ordenador. Los vídeos y los resultados no salen de él.</p>

<div class="card"><h2>1. Nuevo partido</h2>
<p>Pulsa «Nuevo partido» en el inicio y elige el vídeo del móvil. El programa lee sus datos;
el vídeo original no se modifica ni se mueve. El nombre del partido es la fecha.</p></div>

<div class="card"><h2>2. Calibrar</h2>
<p>Haz clic en las cuatro esquinas de la pista (las dos del lado cercano y las dos del lejano).
Así el programa pasa de píxeles a metros. Si te equivocas, puedes repetir la calibración.</p></div>

<div class="card"><h2>3. Procesar</h2>
<p>Pulsa «Procesar». Es la parte lenta: un partido de 90 minutos puede tardar varias horas, así
que lo mejor es dejarlo trabajando de noche con el ordenador enchufado. Verás una barra con el
tiempo que queda. Puedes cancelar y continuar después sin repetir lo ya hecho. Si se corta la
luz o cierras el programa, al abrirlo continúa solo. Solo se procesa un partido a la vez; los
demás esperan en la cola.</p></div>

<div class="card"><h2>4. Quién es quién</h2>
<p>Al acabar de buscar a los jugadores, el programa se detiene y te enseña seis imágenes
numeradas. Indica qué número es cada jugador (J1 a J4) y escribe sus nombres. Los nombres se
guardan solo en tu ordenador.</p></div>

<div class="card"><h2>5. Revisar puntos</h2>
<p>Verás una línea de tiempo con el vídeo de cada punto. Primero salen los dudosos. Corrige
inicio y final, parte o une puntos, borra los que no lo sean o añade los que falten, y marca
quién gana cada punto. Cuando termines, pulsa «Terminar» para crear el informe con tus puntos.</p>
<p><b>Atajos de teclado:</b> Espacio (pausa/reproducir) · ← → (saltar) · I y O (inicio y final) ·
S (partir) · U (unir con el siguiente) · Supr (borrar) · Intro (siguiente) · 1 y 2 (quién
gana) · Ctrl+Z (deshacer).</p></div>

<div class="card"><h2>6. Informe y bola</h2>
<p>«Ver informe» abre el resumen con mapas de calor, distancias y clips. «Seguir la bola» es
opcional y añade unas 5 horas por partido de 90 minutos; conviene pulsarlo después de revisar
los puntos.</p></div>

<div class="card"><h2>Si algo falla</h2>
<ul class="plain">
<li>Si ves un error en rojo, pulsa «Reintentar»: lo ya calculado se conserva.</li>
<li>Si «Procesar» no aparece, falta calibrar el partido.</li>
<li>Si no encuentra el vídeo original, déjalo en la carpeta de vídeos.</li>
</ul></div>

<div class="card"><h2>Privacidad</h2>
<p>El programa no envía nada a internet: ni vídeos, ni imágenes, ni nombres, ni resultados.
Solo escucha en tu propio ordenador.</p></div>
"""
