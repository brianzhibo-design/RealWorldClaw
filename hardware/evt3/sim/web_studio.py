"""Generate the browser-only edition from Glass Studio. Do not ship the local bridge."""
from pathlib import Path
from sys import argv

root=Path(__file__).resolve().parents[1]
html=(root/'device/studio/Glass-Studio.html').read_text()
html=html[:html.index('<div class="dock">')]+html[html.index('</section>'):]
html=html[:html.index('function packArt(')] + html[html.index('// A local image'):]
css="""
html.stage,html.stage body{background:transparent;overflow:hidden}
.stage :is(header,footer,.editor,.preview > :not(#glass)){display:none}
.stage main,.stage .preview{width:100vw;height:100svh;margin:0;padding:0;display:grid;grid-template-columns:1fr;gap:0;place-items:center}
.stage #glass{width:min(100vw,112svh);min-width:0}
"""
js="""
// Public demo: only three drawing poses. Never open a port or call a model.
if(window.parent!==window){
 document.documentElement.classList.add('stage');
 window.addEventListener('message',e=>{
  if(e.source!==window.parent || e.origin!==location.origin || e.data?.type!=='rwc-preview')return;
  const {edit,pose}=e.data;
  if(typeof edit!=='boolean'||![0,1,2].includes(pose)||busy)return;
  document.documentElement.classList.toggle('stage',!edit);
  if(!edit){remember();stop();phase(pose);if(pose===2)cue(now()+.08)}
  else select(sel);
 });
 window.addEventListener('keydown',e=>{
  if(e.key==='Escape')parent.postMessage({type:'close-editor'},location.origin);
 });
}
"""
html=html.replace('</style>',css+'</style>').replace('</script>',js+'</script>')
assert all(x not in html for x in ('navigator.serial','fetch(','SpeechRecognition','/state','localhost'))
dest=root.parents[1]/'frontend/public/evt3/studio.html'
if '--check' in argv:
    assert dest.read_text()==html
else:
    dest.write_text(html)
