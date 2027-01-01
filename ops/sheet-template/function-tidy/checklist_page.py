import json,sys
S=sys.argv[1]; J=json.load(open(S+'/small.json'))
why={"BFG_MORSE":"? and * came out as the letter A.","MORSE_TO":"* came out as the letter A.","MISSING_LETTERS":"Gave an error on hyphens and empty cells.","SCRABBLE":"A blank tile, ?, scored 1. It should score 0.","BFG_SCRABBLE_TILE":"Same blank tile problem. This also fixes BFG_SCRABBLE, which uses it.","BRAILLE":"Only turned letters into braille. This version also reads braille characters and dot numbers."}
steps=[{"n":k,"w":why[k],"a":v["arg"],"f":v["formula"]} for k,v in J.items()]
steps[-1]["d"]="Converts either way: letters to braille, or braille characters or dot numbers (such as 125 24, with 0 for a space) to letters."
steps+=[{"n":"ROTATE","del":1,"w":"CYCLE_STRING is identical, and the name suggests turning a grid."},{"n":"INDEX_INTO_WORD","del":1,"w":"INDEX_INTO_SENTENCE is identical, and the name suggests a letter in a word."}]
data=json.dumps(steps,ensure_ascii=False).replace("<","\\u003c").replace("\ufffd","\\ufffd")
open(S+'/page/index.html','w').write('''<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>Template formula fixes</title>
<meta name="claude:search" content="A checklist of eight small fixes to the named functions in a puzzle hunt spreadsheet template. Each step has a formula to copy and paste into Google Sheets, and a tick box remembered in the browser.">
<meta name="viewport" content="width=device-width"><link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Inter:wght@400;600&family=Space+Grotesk:wght@700&display=swap"><style>
:root{color-scheme:light dark;--bg:light-dark(#fff,#000);--ink:light-dark(#000,#fff);--mint:light-dark(#b8f5d0,#0f4a2b);--line:light-dark(#bbb,#555)}
:root[data-theme=light]{color-scheme:light}:root[data-theme=dark]{color-scheme:dark}
*{box-sizing:border-box;min-width:0}body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.55 Inter,sans-serif;overflow-x:clip}
header,main{padding:28px max(5vw,16px)}header{background:var(--mint)}header>*,main>*{max-width:860px;margin-inline:auto}
h1,h2{font-family:"Space Grotesk",sans-serif;line-height:1.1;margin:0 auto 14px}h1{font-size:clamp(32px,6vw,48px)}h2{font-size:21px;margin:0;overflow-wrap:anywhere}
ol{padding-left:22px}a{color:inherit}section{border-top:1px solid var(--line);padding:20px 0}section p{margin:6px 0 12px}
.top{display:flex;gap:12px;align-items:center}input{width:24px;height:24px;flex:none;accent-color:#16794a}
pre{margin:0 0 10px;padding:12px;border:1px solid var(--line);font-size:13px;max-height:130px;overflow:auto;white-space:pre-wrap;overflow-wrap:anywhere}
button{font:600 16px Inter,sans-serif;min-height:44px;padding:0 18px;border:0;background:var(--ink);color:var(--bg);cursor:pointer;margin-bottom:10px}
:focus-visible{outline:3px solid #16794a;outline-offset:2px}.done h2{text-decoration:line-through}
</style></head><body><header><h1>Template formula fixes</h1><p>Eight edits in the <a href="EDIT_COPY_URL">shared edit copy</a>. The live master is not touched.</p>
<ol><li>Open Data &gt; Named functions.</li><li>Find the function by its exact name, open its three-dot menu and choose Edit.</li><li>Replace everything in the formula definition box. Leave the name, arguments and help text alone unless the step says otherwise.</li><li>Go through to the end and save.</li></ol><p id="count" role="status"></p></header><main id="list"></main><script>{
const S='''+data+''';const K='template-fixes-2027-01';let T={};try{T=JSON.parse(localStorage.getItem(K))||{}}catch{}
const el=(t,x,p)=>{const e=document.createElement(t);if(x)e.textContent=x;p?.append(e);return e},list=document.getElementById('list');
const copy=(p,text,label)=>{const pre=el('pre',text,p),b=el('button',label,p);b.onclick=async()=>{try{await navigator.clipboard.writeText(text);b.textContent='Copied'}catch{getSelection().selectAllChildren(pre);b.textContent='Selected: press Ctrl+C'}setTimeout(()=>b.textContent=label,2500)}};
const show=()=>document.getElementById('count').textContent=S.filter(s=>T[s.n]).length+' of '+S.length+' done';
for(const s of S){const c=el('section','',list),t=el('div','',c);t.className='top';const i=el('input','',t);i.type='checkbox';i.id='t-'+s.n;i.checked=!!T[s.n];i.setAttribute('aria-label',s.n+' done');el('h2',(s.del?'Delete ':'Edit ')+s.n,t);
const m=()=>c.classList.toggle('done',i.checked);m();i.onchange=()=>{T[s.n]=i.checked;try{localStorage.setItem(K,JSON.stringify(T))}catch{}m();show()};
el('p',s.w,c);if(s.del)el('p','Choose Remove in the three-dot menu. The REFERENCE tab no longer uses it.',c);else{el('p','Its one argument should be called '+s.a+'.',c);copy(c,s.f,'Copy formula')}
if(s.d){el('p','Then replace the function description:',c);copy(c,s.d,'Copy description')}}show()}</script></body></html>''')
