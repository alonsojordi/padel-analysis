"""HTML of the web pages. Plain HTML, one small script each, no external resources."""

from __future__ import annotations

from html import escape

STYLE = """
*{box-sizing:border-box}
body{font-family:system-ui,sans-serif;max-width:980px;margin:28px auto;padding:0 16px;
color:#222;background:#f6f6f6}
h1{font-size:1.5rem;margin:0 0 6px}
p.sub{color:#555;margin:0 0 18px}
ul{list-style:none;padding:0}
li{background:#fff;border:1px solid #ddd;border-radius:10px;padding:14px 16px;margin:10px 0;
display:flex;justify-content:space-between;align-items:center;gap:12px}
a{color:#0b5cad;text-decoration:none;font-weight:600}
.estado{color:#666;font-size:.9rem}
.card{background:#fff;border:1px solid #ddd;border-radius:10px;padding:16px;margin:12px 0}
button,.btn{background:#0b5cad;color:#fff;border:0;border-radius:8px;padding:10px 16px;
font-size:1rem;cursor:pointer;display:inline-block}
button.sec,.btn.sec{background:#e4e8ee;color:#222}
button:disabled{opacity:.45;cursor:default}
input[type=text]{padding:8px;border:1px solid #bbb;border-radius:6px;font-size:1rem;width:100%}
label{display:block;margin:10px 0 4px;font-weight:600}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:10px}
.msg{margin:10px 0;color:#444}.err{color:#b00020;font-weight:600}.ok{color:#14733b;font-weight:600}
.row{display:flex;gap:10px;flex-wrap:wrap;margin:12px 0;align-items:center}
.top{display:flex;justify-content:space-between;align-items:center;gap:12px}
"""

_API_JS = """
function api(path, body){
  return fetch(path,{method:'POST',headers:{'X-Padel':'1','Content-Type':'application/json'},
    body:JSON.stringify(body||{})}).then(function(r){return r.json()});
}
function wait(jobId, onProgress){
  return new Promise(function(resolve,reject){
    (function poll(){
      fetch('/api/trabajos/'+jobId).then(function(r){return r.json()}).then(function(j){
        if(j.state==='running'){setTimeout(poll,1000)}
        else if(j.state==='done'){resolve(j.result)}
        else{reject(new Error(j.error||'Algo ha fallado.'))}
      }).catch(function(){reject(new Error('Se ha perdido la conexión con el programa.'))});
    })();
  });
}
"""


def _page(title: str, body: str, script: str = "") -> str:
    return (
        '<!doctype html><html lang="es"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>{escape(title)}</title><style>{STYLE}</style></head><body>{body}"
        f"<script>{_API_JS}{script}</script></body></html>"
    )


INDEX_JS = """
var rows={};
document.querySelectorAll('li[data-match]').forEach(function(li){
  rows[li.dataset.match]={li:li,st:li.querySelector('.st'),orig:li.querySelector('.st').innerHTML,
    ready:li.dataset.ready==='1'}});
function fmt(s){
  if(s==null)return 'calculando…';
  var m=Math.round(s/60);if(m<2)return 'menos de 2 min';
  if(m<60)return 'unos '+m+' min';
  var h=Math.floor(m/60);return 'unos '+h+' h '+(m%60)+' min';
}
function el(tag,text,cls){var e=document.createElement(tag);if(text)e.textContent=text;
  if(cls)e.className=cls;return e}
function btn(text,act,match,sec){var b=el('button',text,sec?'sec':'');
  b.onclick=function(){api('/api/cola/'+match+'/'+act).then(refresh)};return b}
function render(it){
  var r=rows[it.match];if(!r)return;
  if(r.ready&&it.state==='done'){if(r.dirty){r.st.innerHTML=r.orig;bind(r.st);r.dirty=false}return}
  r.dirty=true;var st=r.st;st.innerHTML='';
  if(it.state==='waiting'){st.appendChild(el('span','En cola','estado'));
    st.appendChild(btn('Cancelar','cancelar',it.match,true))}
  else if(it.state==='running'){
    var t='Paso '+(it.step+1)+' de '+it.steps+' · '+it.step_name+(it.eta_s==null?' · calculando…':' · '+it.percent+' % del paso · quedan '+fmt(it.eta_s));
    if(it.resumed)t='Continúa tras un corte · '+t;
    var bar=el('div');bar.style.cssText='background:#e4e8ee;border-radius:6px;height:8px;width:260px;margin:4px 0';
    var fill=el('div');fill.style.cssText='background:#0b5cad;height:8px;border-radius:6px;width:'+it.percent+'%';
    bar.appendChild(fill);var box=el('span');box.appendChild(el('span',t,'estado'));
    box.appendChild(el('br'));box.appendChild(bar);st.appendChild(box);
    st.appendChild(btn('Cancelar','cancelar',it.match,true))}
  else if(it.state==='error'){st.appendChild(el('span',it.error,'estado err'));
    st.appendChild(btn('Reintentar','encolar',it.match))}
  else if(it.state==='cancelled'){
    st.appendChild(el('span','Cancelado (lo ya calculado se conserva)','estado'));
    st.appendChild(btn('Continuar','encolar',it.match))}
  else if(it.state==='who'){
    st.appendChild(el('span','Falta confirmar quién es quién','estado'));
    var a=el('a','Confirmar');a.href='/quien/'+it.match;a.className='btn';a.style.color='#fff';
    st.appendChild(a)}
  else if(it.state==='done'){location.reload()}
}
var last={};
function refresh(){
  fetch('/api/cola').then(function(r){return r.json()}).then(function(d){
    var seen={};
    d.items.forEach(function(it){seen[it.match]=1;render(it)});
    Object.keys(rows).forEach(function(k){
      if(!seen[k]){rows[k].st.innerHTML=rows[k].orig;bind(rows[k].st)}});
  }).catch(function(){});
}
function bind(root){root.querySelectorAll('button[data-act]').forEach(function(b){
  var url=b.dataset.act==='repetir-quien'?'/api/quien/'+b.dataset.match+'/repetir'
    :'/api/cola/'+b.dataset.match+'/'+b.dataset.act;
  b.onclick=function(){api(url).then(function(r){
    document.getElementById('msg').textContent=r.error||'';refresh()})}})}
bind(document);refresh();setInterval(refresh,3000);
"""


def index_page(items_html: str) -> str:
    body = (
        '<div class="top"><h1>Mis partidos</h1>'
        '<a class="btn" href="/nuevo" style="color:#fff">Nuevo partido</a></div>'
        '<p id="msg" class="msg err"></p>'
        f"{items_html}"
    )
    return _page("Mis partidos", body, INDEX_JS)


NEW_BODY = """
<p><a href="/">← Mis partidos</a></p>
<h1>Nuevo partido</h1>
<p class="sub">El vídeo no se copia ni sale de tu ordenador.</p>
<div class="card">
  <div class="row"><button id="pick">Elegir vídeo…</button><span id="chosen" class="msg"></span></div>
  <div id="list"></div>
</div>
<div class="card">
  <label for="name">Nombre del partido (opcional; por defecto, la fecha)</label>
  <input type="text" id="name" maxlength="60" autocomplete="off">
  <label>Jugadores (opcional; se guardan solo en este ordenador)</label>
  <div class="grid">
    <input type="text" id="J1" placeholder="J1" maxlength="40" autocomplete="off">
    <input type="text" id="J2" placeholder="J2" maxlength="40" autocomplete="off">
    <input type="text" id="J3" placeholder="J3" maxlength="40" autocomplete="off">
    <input type="text" id="J4" placeholder="J4" maxlength="40" autocomplete="off">
  </div>
</div>
<div class="row"><button id="go" disabled>Importar y calibrar la pista</button></div>
<p id="msg" class="msg"></p>
"""

NEW_JS = """
var token=null, msg=document.getElementById('msg'), go=document.getElementById('go');
function choose(t,n){token=t;document.getElementById('chosen').textContent=n;go.disabled=false}
document.getElementById('pick').onclick=function(){
  msg.className='msg';msg.textContent='Elige el vídeo en la ventana que se ha abierto…';
  api('/api/elegir-video').then(function(r){
    if(r.token){choose(r.token,r.name);msg.textContent=''}
    else{msg.textContent=r.error||'No se ha elegido ningún vídeo.'}
  });
};
fetch('/api/videos').then(function(r){return r.json()}).then(function(r){
  var box=document.getElementById('list');
  if(!r.videos.length)return;
  box.innerHTML='<p class="msg">O elige uno de tu carpeta de vídeos:</p>';
  r.videos.forEach(function(v){
    var b=document.createElement('button');b.className='sec';b.style.margin='4px 6px 4px 0';
    b.textContent=v.name;b.onclick=function(){choose(v.token,v.name)};box.appendChild(b);
  });
});
go.onclick=function(){
  go.disabled=true;msg.className='msg';msg.textContent='Importando el vídeo… (puede tardar un minuto)';
  var players={};['J1','J2','J3','J4'].forEach(function(k){
    var v=document.getElementById(k).value.trim();if(v)players[k]=v});
  api('/api/importar',{video:token,name:document.getElementById('name').value.trim()||null,
    players:players}).then(function(r){
    if(r.error)throw new Error(r.error);
    return wait(r.job);
  }).then(function(res){location.href='/calibrar/'+res.match})
  .catch(function(e){msg.className='msg err';msg.textContent=e.message;go.disabled=false});
};
"""


def new_match_page() -> str:
    return _page("Nuevo partido", NEW_BODY, NEW_JS)


CAL_BODY = """
<p><a href="/">← Mis partidos</a></p>
<h1>Calibrar la pista</h1>
<p class="sub" id="sub">Preparando la imagen… (puede tardar unos segundos)</p>
<p id="msg" class="msg"></p>
<div id="auto" style="display:none">
  <img id="overlay" style="max-width:100%;border-radius:8px" alt="Pista dibujada sobre el vídeo">
  <div class="row"><a class="btn" href="/">Está bien</a>
  <button class="sec" id="manual">Ajustar a mano</button></div>
</div>
<div id="mark" style="display:none">
  <div class="row"><button class="sec" id="undo">Deshacer</button>
  <button class="sec" id="skip" style="display:none">No se ve</button>
  <button id="save" disabled>Guardar</button></div>
  <div style="position:relative">
    <canvas id="cv" style="width:100%;border-radius:8px;cursor:crosshair;touch-action:none"></canvas>
    <canvas id="loupe" width="160" height="160"
      style="position:absolute;top:8px;right:8px;border:2px solid #fff;border-radius:8px;
      box-shadow:0 0 6px #0006;display:none"></canvas>
  </div>
</div>
<div id="done" style="display:none">
  <img id="result" style="max-width:100%;border-radius:8px" alt="Pista dibujada sobre el vídeo">
  <div class="row"><a class="btn" href="/">Está bien</a>
  <button class="sec" id="again">Repetir</button></div>
</div>
"""

CAL_JS = """
var NAME=location.pathname.split('/').pop();
var $=function(i){return document.getElementById(i)}, msg=$('msg'), cv=$('cv'), ctx=cv.getContext('2d');
var lp=$('loupe'), lctx=lp.getContext('2d');
var img=new Image(), order=[], pts={}, skipped={}, semi=false, drag=null, W=0, H=0;
function show(id){['auto','mark','done'].forEach(function(x){$(x).style.display=x===id?'block':'none'})}
function fail(e){msg.className='msg err';msg.textContent=e.message}
function nextKey(){for(var i=0;i<order.length;i++){var k=order[i].key;
  if(!pts[k]&&!skipped[k])return order[i]}return null}
function count(){return Object.keys(pts).length}
function refresh(){
  var n=nextKey(), s=count();
  $('sub').textContent=n?('Haz clic en: '+n.label):'Arrastra los puntos para afinarlos y pulsa Guardar.';
  $('save').disabled=!(semi?s===order.length:s>=4);
  $('skip').style.display=(!semi&&n)?'inline-block':'none';
  draw();
}
function sc(){return cv.getBoundingClientRect().width/W}
function draw(){
  ctx.drawImage(img,0,0,W,H);
  var r=Math.max(6,W/200);
  order.forEach(function(o,i){var p=pts[o.key];if(!p)return;
    ctx.lineWidth=Math.max(2,W/600);ctx.strokeStyle='#ff2d2d';ctx.beginPath();
    ctx.arc(p[0],p[1],r,0,7);ctx.stroke();
    ctx.fillStyle='#ff2d2d';ctx.font=(r*2.2)+'px sans-serif';ctx.fillText(o.key,p[0]+r+3,p[1]-r)});
}
function pos(e){var b=cv.getBoundingClientRect();
  return [(e.clientX-b.left)*W/b.width,(e.clientY-b.top)*H/b.height]}
function hit(p){var best=null,bd=1e9,lim=14/sc();
  Object.keys(pts).forEach(function(k){var d=Math.hypot(pts[k][0]-p[0],pts[k][1]-p[1]);
    if(d<lim&&d<bd){bd=d;best=k}});return best}
cv.addEventListener('pointerdown',function(e){
  var p=pos(e), k=hit(p);
  if(k){drag=k;cv.setPointerCapture(e.pointerId)}
  else{var n=nextKey();if(n){pts[n.key]=p;refresh()}}
});
cv.addEventListener('pointermove',function(e){
  var p=pos(e);
  if(drag){pts[drag]=p;draw()}
  var z=160/4;lp.style.display='block';lctx.fillStyle='#000';lctx.fillRect(0,0,160,160);
  lctx.drawImage(img,p[0]-z/2,p[1]-z/2,z,z,0,0,160,160);
  lctx.strokeStyle='#00e5ff';lctx.beginPath();lctx.moveTo(80,64);lctx.lineTo(80,96);
  lctx.moveTo(64,80);lctx.lineTo(96,80);lctx.stroke();
});
cv.addEventListener('pointerup',function(){if(drag){drag=null;refresh()}});
cv.addEventListener('pointerleave',function(){lp.style.display='none'});
$('undo').onclick=function(){
  for(var i=order.length-1;i>=0;i--){var k=order[i].key;
    if(pts[k]){delete pts[k];break}else if(skipped[k]){delete skipped[k];break}}
  refresh()};
$('skip').onclick=function(){var n=nextKey();if(n){skipped[n.key]=true;refresh()}};
function loadMark(r){
  W=r.width;H=r.height;cv.width=W;cv.height=H;order=r.order;semi=r.semi;pts={};skipped={};
  Object.keys(r.proposal).forEach(function(k){pts[k]=r.proposal[k]});
  img.onload=function(){show('mark');refresh()};img.src='/m/'+NAME+'/calibration_frame.jpg?t='+Date.now();
}
function prepare(manual){
  show('none');msg.className='msg';msg.textContent='';$('sub').textContent='Preparando la imagen… (puede tardar unos segundos)';
  api('/api/calibrar/'+NAME+'/preparar',{manual:manual}).then(function(r){
    if(r.error)throw new Error(r.error);return wait(r.job)}).then(function(r){
    if(r.auto_ok){$('sub').textContent='La pista se ha encontrado sola. Comprueba que encaja.';
      $('overlay').src='/m/'+NAME+'/calibration.jpg?t='+Date.now();show('auto')}
    else{loadMark(r)}
  }).catch(fail);
}
$('manual').onclick=function(){prepare(true)};
$('again').onclick=function(){prepare(true)};
$('save').onclick=function(){
  $('save').disabled=true;msg.className='msg';msg.textContent='Calculando la pista…';
  api('/api/calibrar/'+NAME+'/guardar',{points:pts}).then(function(r){
    if(r.error)throw new Error(r.error);return wait(r.job)}).then(function(r){
    msg.className=r.warning?'msg err':'msg ok';msg.textContent=r.warning||r.message;
    $('sub').textContent='Comprueba que la pista dibujada encaja con las líneas del vídeo.';
    $('result').src='/m/'+NAME+'/calibration.jpg?t='+Date.now();show('done');
  }).catch(function(e){fail(e);$('save').disabled=false});
};
prepare(location.search.indexOf('repetir')>=0);
"""


def calibrate_page() -> str:
    return _page("Calibrar la pista", CAL_BODY, CAL_JS)


WHO_BODY = """
<p><a href="/">← Mis partidos</a></p>
<h1>¿Quién es quién?</h1>
<p class="sub">En cada imagen, di quién es cada número (1 = el de más a la izquierda).
J1 y J2 son pareja; J3 y J4, la otra pareja. Cada persona es siempre la misma J, aunque cambie
de lado. Si no estás seguro de una imagen, déjala sin rellenar.</p>
<p id="msg" class="msg"></p>
<div id="images"></div>
<div class="card" id="namesbox" style="display:none">
  <label>Nombre de cada jugador</label>
  <div class="grid" id="names"></div>
</div>
<div class="row"><button id="save" disabled>Guardar y continuar</button>
<span id="count" class="msg"></span></div>
<div id="few" style="display:none" class="card">
  <p>No hay suficientes momentos con los 4 jugadores bien separados para preguntarte.</p>
  <button class="sec" id="skip">Continuar sin confirmar</button>
</div>
"""

WHO_JS = """
var NAME=location.pathname.split('/').pop(), $=function(i){return document.getElementById(i)};
var data=null, sels=[], inputs={};
function answer(i){
  var v=sels[i].map(function(s){return s.value});
  if(v.some(function(x){return !x}))return null;
  var u={};v.forEach(function(x){u[x]=1});
  return Object.keys(u).length===v.length?v:null;
}
function check(){
  var ok=0;
  sels.forEach(function(row,i){var a=answer(i),
    filled=row.some(function(s){return s.value}),
    st=$('st'+i);
    if(a){ok++;st.textContent='✓ confirmada';st.className='ok'}
    else if(filled){st.textContent='Falta alguno o hay una J repetida';st.className='err'}
    else{st.textContent='sin rellenar';st.className='msg'}});
  var names=data.players.every(function(p){return inputs[p].value.trim()});
  $('count').textContent=ok+' de '+sels.length+' confirmadas (mínimo '+data.min+')';
  $('save').disabled=!(ok>=data.min&&names);
}
function build(d){
  data=d;
  if(d.images.length<d.min){$('few').style.display='block';return}
  var box=$('images');
  d.images.forEach(function(url,i){
    var card=document.createElement('div');card.className='card';
    var img=new Image();img.src=url;img.style.cssText='max-width:100%;border-radius:8px';
    card.appendChild(img);
    var row=document.createElement('div');row.className='row';sels[i]=[];
    for(var n=1;n<=4;n++){
      var lab=document.createElement('span');lab.textContent='Número '+n+':';row.appendChild(lab);
      var s=document.createElement('select');s.style.cssText='padding:6px;font-size:1rem';
      s.add(new Option('—',''));d.players.forEach(function(p){s.add(new Option(p,p))});
      s.onchange=check;row.appendChild(s);sels[i].push(s);
    }
    var st=document.createElement('span');st.id='st'+i;row.appendChild(st);
    card.appendChild(row);box.appendChild(card);
  });
  d.players.forEach(function(p){
    var w=document.createElement('div');var l=document.createElement('label');l.textContent=p;
    var inp=document.createElement('input');inp.type='text';inp.maxLength=40;inp.value=d.names[p]||'';
    inp.oninput=check;inputs[p]=inp;w.appendChild(l);w.appendChild(inp);$('names').appendChild(w)});
  $('namesbox').style.display='block';check();
}
fetch('/api/quien/'+NAME).then(function(r){return r.json()}).then(function(d){
  if(d.error){$('msg').className='msg err';$('msg').textContent=d.error}else build(d)});
$('save').onclick=function(){
  $('save').disabled=true;
  var names={};data.players.forEach(function(p){names[p]=inputs[p].value.trim()});
  api('/api/quien/'+NAME+'/guardar',{answers:sels.map(function(_,i){return answer(i)}),names:names})
  .then(function(r){if(r.error)throw new Error(r.error);location.href='/'})
  .catch(function(e){$('msg').className='msg err';$('msg').textContent=e.message;$('save').disabled=false});
};
$('skip').onclick=function(){api('/api/quien/'+NAME+'/omitir').then(function(r){
  if(r.error){$('msg').className='msg err';$('msg').textContent=r.error}else location.href='/'})};
"""


def who_page() -> str:
    return _page("¿Quién es quién?", WHO_BODY, WHO_JS)
