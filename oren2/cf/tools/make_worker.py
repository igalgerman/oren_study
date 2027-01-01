#!/usr/bin/env python3
"""Build the website for Cloudflare Pages: the worker (cf/dist/_worker.js: every /api route and /pair) and the upload folder cf/dist/site.
#6242: the fixed files (STATIC: page, sw.js, manifest, icons, sounds, robots.txt) are static Pages assets, excluded from the worker in _routes.json, so they use none of its
daily requests and the page stays up when the limit is reached. The folder holds exactly those files + 404.html, _headers, _routes.json and _worker.js."""
import json,os,pathlib,shutil,sys
d=pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0,str(d.parent))
import kidname   # #791: the worker's own texts hold the kid-name tokens; filled like build_talents.py
try: FORMS,KIND=kidname.forms()
except RuntimeError as e: sys.exit('worker build stopped: '+str(e))
pub=d/'public'
html=(pub/'index.html').read_text(encoding='utf-8')
# the fixed list: path -> its headers (as the worker sent them before #6242)
SFX='right wrong tap confirm star win music-day music-deep music-boss back-birds back-crickets back-drip back-waves back-wind back-hum back-tick'.split()   # #5766 the feedback sounds, #5767 music and background
DAY='public, max-age=86400'
STATIC={'/':{'Content-Type':'text/html; charset=utf-8','Cache-Control':'no-cache','X-Content-Type-Options':'nosniff','Referrer-Policy':'no-referrer','X-Robots-Tag':'noindex, nofollow'},   # #5772 a family page: not listed by search engines
 '/robots.txt':{'Content-Type':'text/plain; charset=utf-8'},   # the two search engines that may read the page are told noindex on the page itself
 '/sw.js':{'Content-Type':'text/javascript; charset=utf-8','Cache-Control':'no-cache'},
 '/manifest.webmanifest':{'Content-Type':'application/manifest+json'},
 **{f'/icon-{n}.png':{'Content-Type':'image/png','Cache-Control':DAY} for n in (192,512)},
 **{f'/sfx/{f}.mp3':{'Content-Type':'audio/mpeg','Cache-Control':DAY} for f in SFX}}
odd={f.stem for f in (pub/'sfx').glob('*.mp3')}^set(SFX)
if odd: sys.exit('worker build stopped: public/sfx and the SFX list differ: '+', '.join(sorted(odd)))
# offline mode on the website only: register the service worker (this copy of the page is never used in Claude or file://)
REG="<script>if('serviceWorker' in navigator&&location.protocol==='https:')addEventListener('load',()=>navigator.serviceWorker.register('/sw.js').catch(()=>{}));</script>"
k=html.rindex('</body>');html=html[:k]+REG+html[k:]
LISTEN=r'''<!doctype html><html lang="he" dir="rtl"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>האזנה לקול</title>
<style>body{margin:0;background:#f6f2e8;font-family:system-ui,Arial;color:#222}main{max-width:560px;margin:auto;padding:16px}
h1{font-size:21px;margin:4px 0 2px}.pr{color:#666;font-size:15px;margin:4px 0 10px}.card{background:#fff;border-radius:16px;padding:16px;margin:10px 0}
.sent{font-size:23px;line-height:1.55;margin:6px 0 14px}.sent mark{background:#ffe48a;border-radius:6px;padding:0 3px}
button{font:inherit;border:0;border-radius:14px;cursor:pointer;color:#fff}button:disabled{opacity:.6}
.play{background:#3a8fc4;font-size:22px;padding:14px;width:100%}.row{display:flex;gap:10px;margin-top:12px}.row button{flex:1;font-size:20px;padding:16px 8px}
.ok{background:#4fbf63}.no{background:#e4572e}.var{display:flex;gap:8px;margin:10px 0}.var .play{flex:1;width:auto;font-size:19px;padding:13px}
.var .pick{background:#4fbf63;font-size:17px;padding:13px 14px}.lnk{background:none;color:#3a8fc4;text-decoration:underline;font-size:15px;padding:8px 0;min-height:44px}
.w{display:inline-block;background:#eee;color:#222;font-size:21px;padding:6px 10px;margin:4px 3px;border-radius:10px}.w.on{background:#e4572e;color:#fff}
.done{text-align:center;font-size:21px;padding:30px 0}.top{background:#fff3c4;border-radius:10px;padding:6px 10px;font-size:15px;color:#555}
.var .half{background:#f5a623;font-size:16px;padding:13px 10px}.var .half.on{background:#b36b00}.hint{background:#e8f3fb;border-radius:10px;padding:8px 10px;margin:8px 0;font-size:16px}
textarea{width:100%;box-sizing:border-box;font:inherit;font-size:16px;border:1px solid #ccc;border-radius:10px;padding:8px;margin-top:10px;min-height:56px}
#blind-note{display:block;min-height:88px;resize:vertical;overflow-wrap:anywhere}
.blind-sample audio{display:block;max-width:100%;min-height:44px}
.nx{background:#888;font-size:18px;padding:13px;width:100%;margin-top:8px}
.vs{display:grid;grid-template-columns:repeat(4,1fr);gap:8px}.v{background:#3a8fc4;font-size:17px;padding:12px 2px;min-height:58px}.v.h{background:#7fb3d3}.v.cur{outline:4px solid #f5a623}.best{background:#eee;color:#222;font-size:18px;padding:13px;width:100%;margin-top:8px}.best.on{background:#ffd34d}.go{font-size:18px;padding:13px;width:100%;margin-top:8px}.er{color:#c0392b;font-size:16px;min-height:22px;margin-top:6px}</style><main id="m">טוען…</main>
<script>
const m=document.getElementById('m');let D,a,mode,ci=0,si=0,marks=[],bad=null;
const esc=s=>String(s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const HW=/[֐-ֽֿ-׿]+/g, spelling=t=>t.replace(/[֑-ׇ]/g,'');
const turl=x=>'/api/tts?t='+encodeURIComponent(x.t)+'&v='+(x.v||'he-IL-Chirp3-HD-Kore')+'&r='+(x.r||0.9)+'&fresh='+D.sid;/* never an old copy from this browser's cache */
const preview=x=>'/api/tts/candidate?t='+encodeURIComponent(x.t)+'&v='+(x.v||'he-IL-Chirp3-HD-Kore')+'&r='+(x.r||0.9);
const tryurl=t=>'/api/tts/try?t='+encodeURIComponent(t)+'&v=he-IL-Chirp3-HD-Kore&r=0.9';
function play(u,b){if(a)a.pause();a=new Audio(u);if(b){b.disabled=true;a.onended=a.onerror=()=>{b.disabled=false;};}a.play().catch(()=>{if(b)b.disabled=false;});}
let LS={};try{LS=JSON.parse(localStorage.getItem('listen')||'{}');}catch(e){}
const keep=()=>{try{localStorage.setItem('listen',JSON.stringify(LS));}catch(e){}};
function flush(){if(!marks.length)return;const b=JSON.stringify(marks);marks=[];try{if(!navigator.sendBeacon('/api/tts/listen/marks',b))throw 0;}catch(e){fetch('/api/tts/listen/marks',{method:'POST',body:b,keepalive:true});}}
addEventListener('pagehide',flush);document.addEventListener('visibilitychange',()=>{if(document.hidden)flush();});
async function load(){D=await (await fetch('/api/tts/listen/data')).json();D.votes=D.votes||{};
  D.pend=(D.choose||[]).filter(x=>!((x.id||x.w) in D.votes)).map(x=>({...x,vars:x.vars.slice().sort(()=>Math.random()-.5)}));
  if(LS.sid!==D.sid){LS={sid:D.sid,si:0};keep();}si=LS.si||0;mode=D.pend.length?'c':'s';draw(false);}
function draw(auto){if(mode==='c')choose();else sample(auto);}
const NOTE='הערה (למשל: ב׳ כמעט טוב, אבל ההטעמה בסוף)';
function topBar(){const w=Math.max(0,D.pend.length-ci),s=Math.max(0,(D.sample||[]).length-si);return '<div class="top">ממתינים: '+w+' מילים לבחירה · '+s+' משפטים לבדיקה</div>';}
function choose(){const x=D.pend[ci];if(!x){mode='s';return draw(false);}
  const sub=v=>x.s.replace(HW,t=>spelling(t)===x.w?v:t),half=new Set();
  m.innerHTML=topBar()+'<h1>איזו גרסה נשמעת נכון?</h1><div class="pr">מילה '+(ci+1)+' מתוך '+D.pend.length+'</div>'+(x.hint?'<div class="hint">לפי ההערה שלך: '+esc(x.hint)+'</div>':'')+'<div class="card"><div class="sent">'+esc(x.s).replace(HW,t=>spelling(t)===x.w?'<mark>'+t+'</mark>':t)+'</div>'+
   x.vars.map((v,i)=>'<div class="var"><button class="play" data-i="'+i+'">▶ גרסה '+'אבגדה'[i]+'</button><button class="pick" data-i="'+i+'">נכון</button><button class="half" data-i="'+i+'">חצי</button></div>').join('')+
   '<textarea id="nt" placeholder="'+NOTE+'"></textarea><button class="nx" id="none">אף אחת לא נכונה — הבא</button></div><button class="lnk" id="skip">לדלג לבדיקת משפטים</button>';
  const nt=document.getElementById('nt'),nb=document.getElementById('none');
  m.querySelectorAll('.play').forEach(b=>b.onclick=()=>play(tryurl(sub(x.vars[b.dataset.i])),b));
  m.querySelectorAll('.half').forEach(b=>b.onclick=()=>{const v=x.vars[b.dataset.i];half.has(v)?half.delete(v):half.add(v);b.classList.toggle('on');nb.textContent=half.size?'שמירה והבא':'אף אחת לא נכונה — הבא';});
  m.querySelectorAll('.pick').forEach(b=>b.onclick=()=>vote(x.id||x.w,{v:x.vars[b.dataset.i],half:[...half],note:nt.value.trim()}));
  nb.onclick=()=>vote(x.id||x.w,{v:'',half:[...half],note:nt.value.trim()});document.getElementById('skip').onclick=()=>{mode='s';draw(false);};}
function vote(w,o){D.votes[w]=o;fetch('/api/tts/listen/vote',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({w,...o}),keepalive:true});ci++;draw(false);}
function sample(auto){const L=D.sample||[],x=L[si];
  if(!x){flush();m.innerHTML='<div class="done">סיימת, תודה!<br><small>'+L.length+' משפטים · אפשר לסגור את הדף</small></div>';return;}
  const words=bad?esc(x.t).replace(HW,t=>'<span class="w'+(bad.has(t)?' on':'')+'">'+t+'</span>'):esc(x.t);
  m.innerHTML=topBar()+'<h1>'+(bad?'איזו מילה לא טובה?':'איך זה נשמע?')+'</h1><div class="pr">'+(si+1)+' מתוך '+L.length+(bad?' · לגעת במילה (לא חובה)':'')+'</div><div class="card"><div class="sent"'+(/[a-z]/i.test(x.t)&&!/[א-ת]/.test(x.t)?' dir="ltr"':'')+'>'+words+'</div><button class="play" id="pl">▶ השמעה</button>'+
   (bad?'<textarea id="nt" placeholder="'+NOTE+'"></textarea><div class="row"><button class="ok" id="nx">הבא</button></div>':'<div class="row"><button class="ok" id="g">✓ טוב</button><button class="no" id="b">✗ משהו לא טוב</button></div>')+'</div>';
  const pl=document.getElementById('pl'),good=document.getElementById('g');
  let candidate='',heard=false;
  pl.disabled=true;if(good)good.disabled=true;
  const ready=async()=>{
    try{const r=await fetch(preview(x),{method:'HEAD'});
      if(r.status!==404&&!r.ok)throw 0;
      candidate=r.headers.get('x-voice-candidate')||'';
      pl.disabled=false;
    }catch(e){pl.disabled=false;pl.onclick=()=>sample(false);return;}
    pl.onclick=()=>{heard=false;if(good)good.disabled=true;
      play(candidate?preview(x)+'&id='+candidate:turl(x),pl);
      const finish=a.onended;a.onended=()=>{finish();heard=true;if(good)good.disabled=false;};
      if(candidate)a.onerror=()=>sample(false);};
    if(auto&&pl.isConnected)pl.click();
  };
  ready();
  if(bad){m.querySelectorAll('.w').forEach(s=>s.onclick=()=>{bad.has(s.textContent)?bad.delete(s.textContent):bad.add(s.textContent);s.classList.toggle('on');});
    document.getElementById('nx').onclick=()=>mark(x,false);}
  else{good.onclick=async()=>{if(!heard)return;if(candidate){good.disabled=true;
      try{const r=await fetch('/api/tts/publish',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({...x,candidate,verdict:'parent'})});
        if(!r.ok)throw 0;}catch(e){sample(false);return;}}mark(x,true);};document.getElementById('b').onclick=()=>{bad=new Set();sample(false);};}}
function mark(x,ok){const nt=document.getElementById('nt');marks.push({t:x.t,v:x.v,r:x.r,ok,w:bad?[...bad]:[],note:nt?nt.value.trim().slice(0,300):''});bad=null;si++;LS.si=si;keep();if(marks.length>=5)flush();sample(true);}
/* #5759 the blind listening test (?b=<the test's key>, made by cf/tools/blindtest.js): one sentence, every voice under a number, no names.
   A voice counts as heard once its clip really started; next is closed until all were heard; the marks of a sentence are sent before the page moves on. */
const BK=new URLSearchParams(location.search).get('b'),BU='/api/tts/listen/blind';let B,bi=0,R;
const keepB=()=>{try{localStorage.setItem('blind',JSON.stringify({k:BK,i:bi}));}catch(e){}};
async function blindResult(){
  const q=await fetch(BU+'/result?k='+encodeURIComponent(BK));if(!q.ok)throw 0;
  const r=await q.json();
  if(r.pending){m.textContent='בדיקת הקול עדיין בעבודה.';return;}
  m.innerHTML='<h1>תוצאת מבחן הקולות: '+esc(r.label)+'</h1>'+(r.unknown?'<p>'+r.unknown+' מתוך 80 הקלטות ללא הכרעה</p>':'')+r.samples.map((n,i)=>'<p class="blind-sample"><span>דוגמה '+(i+1)+'</span><audio controls preload="none" src="'+BU+'/clip?k='+encodeURIComponent(BK)+'&n='+n+'"></audio></p>').join('')+
    (r.objected?'<p>ההתנגדות נשמרה.</p>':'<button class="ok go" id="object">יש לי התנגדות</button><p id="objection" role="status"></p>');
  if(!r.objected)document.getElementById('object').onclick=async e=>{const b=e.target;b.disabled=true;
    try{const response=await fetch(BU+'/object',{method:'POST',body:JSON.stringify({k:BK})});if(!response.ok)throw 0;await blindResult();}
    catch(error){b.disabled=false;document.getElementById('objection').textContent='לא נשמר. נסו שוב.';}};
}
async function blind(){if(new URLSearchParams(location.search).has('result'))return blindResult();const q=await fetch(BU+'?k='+encodeURIComponent(BK));if(!q.ok)throw 0;B=await q.json();
  if(B.model){try{await blindResult();}catch(e){m.textContent='בדיקת הקול עדיין בעבודה.';}return;}
  try{const o=JSON.parse(localStorage.getItem('blind')||'{}');if(o.k===BK)bi=+o.i||0;}catch(e){}blindNew();}
function blindNew(){const x=B.s[bi];if(a)a.pause();if(!x){m.innerHTML='<div class="done">סיימת, תודה!<br><small>'+B.s.length+' משפטים · אפשר לסגור את הדף</small></div>';return;}
  R={x,c:x.c.map(n=>({n,w:[]})),h:new Set(),best:null,none:false,note:'',cur:-1,er:''};blindDraw();}
function blindDraw(){const r=R,c=r.c[r.cur],left=r.c.length-r.h.size;
  m.innerHTML='<div class="top">משפט '+(bi+1)+' מתוך '+B.s.length+'</div><h1>איזה קול אומר את זה נכון?</h1><div class="pr">להשמיע כל קול. מילה שנשמעה לא נכון: לגעת בה.</div><div class="card"><div class="vs">'+
   r.c.map((y,i)=>'<button class="v'+(r.h.has(i)?' h':'')+(i===r.cur?' cur':'')+'" data-i="'+i+'">▶ '+(i+1)+(r.best===y.n?' ★':'')+(y.w.length?'<br><small>✗ '+y.w.length+'</small>':'')+'</button>').join('')+'</div><div class="er" id="er">'+r.er+'</div>'+
   '<div class="sent">'+r.x.t.split(' ').map((w,i)=>c?'<span class="w'+(c.w.includes(i)?' on':'')+'" data-i="'+i+'">'+esc(w)+'</span>':esc(w)).join(' ')+'</div>'+
   (c?'<button class="best'+(r.best===c.n?' on':'')+'" id="best">★ קול '+(r.cur+1)+' הכי נעים</button>':'')+
   '<button class="best'+(r.none?' on':'')+'" id="none" aria-pressed="'+r.none+'">אף קול לא טוב</button>'+
   '<p><label for="blind-note">הערה (לא חובה)</label><textarea id="blind-note" maxlength="400"></textarea></p>'+
   '<button class="ok go" id="nx"'+(left?' disabled':'')+'>'+(left?'נשארו '+left+' קולות לשמוע':'המשפט הבא')+'</button></div>';
  m.querySelectorAll('.v').forEach(b=>b.onclick=()=>{const i=+b.dataset.i;if(a)a.pause();r.cur=i;r.er='';blindDraw();a=new Audio(BU+'/clip?k='+BK+'&n='+r.c[i].n);
    a.play().then(()=>{r.h.add(i);if(R===r)blindDraw();}).catch(e=>{if(R===r&&r.cur===i&&!(e&&e.name==='AbortError')){r.er='ההקלטה לא התנגנה. נסו שוב.';blindDraw();}});});
  m.querySelectorAll('.w').forEach(s=>s.onclick=()=>{const i=+s.dataset.i;c.w=c.w.includes(i)?c.w.filter(j=>j!==i):[...c.w,i];blindDraw();});
  if(c)document.getElementById('best').onclick=()=>{r.best=r.best===c.n?null:c.n;r.none=false;blindDraw();};
  document.getElementById('none').onclick=()=>{r.none=!r.none;if(r.none)r.best=null;blindDraw();};
  const note=document.getElementById('blind-note');note.value=r.note;note.oninput=()=>{r.note=note.value;};
  document.getElementById('nx').onclick=async e=>{e.target.disabled=true;let k=false;try{k=(await fetch(BU+'/mark',{method:'POST',body:JSON.stringify({k:BK,i:bi,c:r.c,best:r.best,none:r.none,note:r.note})})).ok;}catch(x){}
    if(k){bi++;keepB();blindNew();}else{r.er='לא נשמר. נסו שוב.';blindDraw();}};}
(BK?blind():load()).catch(()=>{m.textContent='שגיאה בטעינה. נסו לרענן את הדף.';});
</script></html>'''
# #5765 the Hebrew voice reads digits badly and without gender: numbers.js (also in the page) turns them into words. The page sends words already; this is for texts of other callers
NUMJS=(d.parent/'numbers.js').read_text(encoding='utf-8')+'const heNum=t=>NUM.text(t);\n'
SHOTSJS=r'''/* #462 session screenshots, the session review page and the weekly 'where the kid got stuck' digest (all on the #348 event log).
   A batch may carry sh:[{i,d}] = up to 8 small JPEG data URLs, each linked to event i of that session; they go into the SAME evlog row
   (columns sh = the JSON, si = their event ids, ns = how many): still one D1 write per batch. Caps: 30 per session and 100 per day, the
   oldest dropped (the pages show only those; the hourly prune clears rows with none left), deleted after 14 days.
   GET /api/log/review?day=YYYY-MM-DD = the day's sessions as timelines with their screenshots (owner only: the DIAG_KEY or LOG_READ_KEY (#675) as ?key=, the
   x-admin-key header, or the cookie the page sets after one ?key= visit). GET /api/log/digest?days=7 = the 5 places the kid got stuck most
   (wrong answers, 30 s silences, errors) as text with a screenshot link each (&fmt=json for JSON); same key. Never linked from the game. */
const SHOT_SES=30,SHOT_DAY=100,SHOT_DAYS=14,SHOT_MAX=8,SHOT_LEN=60000,SHOT_RE=/^data:image\/jpeg;base64,[A-Za-z0-9+\/=]+$/;
function shotClean(sh){if(!Array.isArray(sh))return [];const out=[],seen=new Set();
 for(const s of sh.slice(-SHOT_MAX)){if(!s||!Number.isInteger(s.i)||s.i<1||seen.has(s.i)||typeof s.d!=='string'||s.d.length>SHOT_LEN||!SHOT_RE.test(s.d))continue;seen.add(s.i);out.push({i:s.i,d:s.d});}return out;}
/* how many of each row's shots are kept (its newest ones): newest rows first, at most 30 per session and 100 per day, none after 14 days */
function shotQuota(rows,now){const per={},day={},Q=new Map();
 for(const r of [...rows].sort((a,b)=>b.id-a.id)){const n=+r.ns||0;if(!n)continue;if(r.at<now-SHOT_DAYS*864e5){Q.set(r.id,0);continue;}
  const s=String(r.sid),d=evDay(r.at,+r.tz||0),k=Math.max(0,Math.min(n,SHOT_SES-(per[s]|0),SHOT_DAY-(day[d]|0)));per[s]=(per[s]|0)+k;day[d]=(day[d]|0)+k;Q.set(r.id,k);}
 return Q;}
const keptOf=(list,k)=>k>0?list.slice(-k):[];
async function shotPrune(env,now){const R=((await env.DB.prepare('SELECT id,sid,at,tz,ns FROM evlog WHERE ns>0').all()).results)||[];const Q=shotQuota(R,now);
 const drop=R.filter(r=>Q.get(r.id)===0).map(r=>r.id);
 for(let k=0;k<drop.length;k+=90){const ids=drop.slice(k,k+90);await env.DB.prepare('UPDATE evlog SET sh=NULL,si=NULL,ns=0 WHERE id IN ('+ids.map(()=>'?').join(',')+')').bind(...ids).run();}}
/* #675 every log read: the parent key (DIAG_KEY) or the separate read token for the automated readers (LOG_READ_KEY, a Pages secret) */
async function evAuth(req,u,env,po){if(!po&&DOTREQ.has(req))return true;/* #2091 the dot's read key was accepted by dotGate for this very request (a read route, GET) */
 const c=/(?:^|;\s*)dk=([^;]+)/.exec(req.headers.get('cookie')||'');
 let k=req.headers.get('x-admin-key')||u.searchParams.get('key')||'';if(!k&&c)try{k=decodeURIComponent(c[1]);}catch(e){}
 if(!k)return false;const h=await sha(k);for(const s of po?[env.DIAG_KEY]:[env.DIAG_KEY,env.LOG_READ_KEY])if(s&&h===(await sha(s)))return true;return false;}
/* #2091 the dot's own key DOT_READ_KEY (Pages secret, at least 32 characters, never the DIAG_KEY / LOG_READ_KEY / MCP_TOKEN). Header only: Authorization: Bearer <key>
   or x-dot-key (never ?key=, never the cookie). Read routes only: GET summary, raw, review, digest, health. A request that carries the dot key on anything else
   (any write, /api/mcp, /api/diag, the admin routes, the audit list) is refused 403 at the door, before any route runs. No expiry (owner, 4 Dec). Revoke = delete the
   secret (tools/owner_scripts/2091_dot_read_key.py --revoke): the key stops working at once. Every use (also a refusal) is one audit row: time, method, route (no
   query, no content) in table dot_audit, read with the parent key only at GET /api/log/dot-audit.
   #2807 the ONE exception: POST /api/dot/act (pause_today / resume_today on the family save, no one-time code), only while the plain Pages variable DOT_ACT_ON is set
   by the owner script tools/owner_scripts/2807_dot_act_route.py (unset = the route is gone: 403 at the gate). Code: dotAct in mcp_part.js. */
const DOT_ROUTES=new Set(['/api/log/summary','/api/log/raw','/api/log/review','/api/log/digest','/api/log/health']),DOT_MIN=32,DOTREQ=new WeakSet();let dotReady=false,dotPruneAt=0;
const dotKeyOf=req=>{const a=/^Bearer\s+(\S+)$/i.exec(req.headers.get('authorization')||'');return (a&&a[1])||req.headers.get('x-dot-key')||'';};
async function dotAudit(env,method,path,ok){console.log('dot-audit',method,path,ok?'ok':'refused');
 if(!env.DB)return;try{if(!dotReady&&env.DB.exec){await env.DB.exec("CREATE TABLE IF NOT EXISTS dot_audit(id INTEGER PRIMARY KEY AUTOINCREMENT,at INTEGER,method TEXT,route TEXT,ok INTEGER);");dotReady=true;}
  const now=Date.now();await env.DB.prepare('INSERT INTO dot_audit(at,method,route,ok) VALUES(?,?,?,?)').bind(now,method,path,ok?1:0).run();
  if(now-dotPruneAt>36e5){dotPruneAt=now;await env.DB.prepare('DELETE FROM dot_audit WHERE at<?').bind(now-365*864e5).run();}}catch(e){}}
async function dotGate(req,u,env){const s=env.DOT_READ_KEY;if(typeof s!=='string'||s.length<DOT_MIN)return null;
 const k=dotKeyOf(req);if(!k||(await sha(k))!==(await sha(s)))return null;
 const path=u.pathname;
 if(req.method==='POST'&&path==='/api/dot/act'&&dotActOn(env)){DOTREQ.add(req);return null;}/* #2807 the one write route: dotAct audits its own row (dot:<action>), so the gate adds none */
 const ok=req.method==='GET'&&(DOT_ROUTES.has(path)||DROP_RE.test(path));await dotAudit(env,req.method,path,ok);
 if(!ok)return J({error:'forbidden',why:'the dot key is read-only'},403);DOTREQ.add(req);return null;}
/* #2240 private file drop: the Factory writes a text document (PUT /api/drop/<name>, header x-drop-key = DROP_WRITE_KEY, a Pages secret of at least 32 characters), the Dot reads it
   (GET /api/drop/<name> with the DOT_READ_KEY; the gate above lets that one read route through). Owner-only: no key = 401, the Dot key can never write or delete (403 at the gate),
   no index/list route, never linked from the page. Stored in D1 table drop_files, kept 7 days, one row per name (a new write replaces it). The text is never logged: the audit row
   holds method + route only. Delete (undo) = DELETE with the write key, or delete the secret. Max 200 KB. */
const DROP_RE=/^\/api\/drop\/[a-z0-9][a-z0-9_-]{0,39}$/,DROP_MAX=200000,DROP_DAYS=7;let dropReady=false;
const dropH={'content-type':'text/plain; charset=utf-8','cache-control':'no-store','referrer-policy':'no-referrer','x-content-type-options':'nosniff'};
async function dropReq(req,u,env){const T=(t,c)=>new Response(t,{status:c,headers:dropH});
 if(!env.DB)return T('no db',503);if(!dropReady&&env.DB.exec){await env.DB.exec("CREATE TABLE IF NOT EXISTS drop_files(name TEXT PRIMARY KEY,body TEXT,at INTEGER);");dropReady=true;}
 const now=Date.now();
 if(!DROP_RE.test(u.pathname))return T('bad name',400);const name=u.pathname.slice(10);
 if(req.method==='GET'){if(!DOTREQ.has(req))return T('unauthorized',401);
  await env.DB.prepare('DELETE FROM drop_files WHERE at<?').bind(now-DROP_DAYS*864e5).run();
  const r=await env.DB.prepare('SELECT body FROM drop_files WHERE name=?').bind(name).first();return r?T(r.body,200):T('not found',404);}
 if(req.method!=='PUT'&&req.method!=='DELETE')return T('method',405);
 const s=env.DROP_WRITE_KEY,k=req.headers.get('x-drop-key')||'';
 if(typeof s!=='string'||s.length<DOT_MIN||!k||(await sha(k))!==(await sha(s)))return T('unauthorized',401);
 if(req.method==='DELETE'){await env.DB.prepare('DELETE FROM drop_files WHERE name=?').bind(name).run();return T('deleted',200);}
 const body=await req.text();if(!body.length)return T('empty',400);if(body.length>DROP_MAX)return T('too big',413);
 await env.DB.prepare('INSERT INTO drop_files(name,body,at) VALUES(?,?,?) ON CONFLICT(name) DO UPDATE SET body=excluded.body,at=excluded.at').bind(name,body,now).run();
 await env.DB.prepare('DELETE FROM drop_files WHERE at<?').bind(now-DROP_DAYS*864e5).run();return T('stored',200);}
const hx=s=>String(s==null?'':s).replace(/[&<>"']/g,c=>'&#'+c.charCodeAt(0)+';');
const hm=(t,tz,sec)=>new Date(t-tz*6e4).toISOString().slice(11,sec?19:16);
const KL={ss:'session start',se:'session end',scr:'screen',mis:'mission opened',q:'question',ans:'answer',help:'help used',pop:'popup',err:'error',cerr:'console error',cwarn:'warning',idle:'no answer for 30 s',sync:'sync failed',retry:'retry'};
const KHIDE=new Set(['tap','vis','lf','perf','au','voice','clip']);
function evSessions(rows,day,now){const S={},Q=shotQuota(rows,now),ses=sid=>S[sid]||(S[sid]={sid,ev:[],shot:new Map(),tz:0});
 for(const r of rows){let L=[];try{L=JSON.parse(r.ev)||[];}catch(e){}const tz=+r.tz||0;
  for(const e of L){const t=+e.t||r.at;if(evDay(t,tz)!==day)continue;const x=ses(String(e.osid||r.sid));x.tz=tz;x.ev.push(Object.assign({},e,{t}));}
  if(r.ns>0&&r.sh){let sh=[];try{sh=JSON.parse(r.sh)||[];}catch(e){}for(const s of keptOf(sh,Q.get(r.id)))ses(String(r.sid)).shot.set(s.i,s.d);}}
 return Object.values(S).filter(x=>x.ev.length).map(x=>{x.ev.sort((a,b)=>a.t-b.t||a.i-b.i);let min=0;for(let k=1;k<x.ev.length;k++){const g=x.ev[k].t-x.ev[k-1].t;if(g<=12e4)min+=g/6e4;}
  x.min=Math.round(min);x.missions=x.ev.filter(e=>e.k==='mis').length;x.errors=x.ev.filter(e=>e.k==='err'||e.k==='cerr').length;
  x.right=x.ev.filter(e=>e.k==='ans'&&e.ok).length;x.wrong=x.ev.filter(e=>e.k==='ans'&&!e.ok).length;x.t0=x.ev[0].t;return x;}).sort((a,b)=>a.t0-b.t0);}
const RCSS='body{margin:0;background:#f6f2e8;font:15px/1.4 system-ui,Arial,sans-serif;color:#222}main{max-width:760px;margin:auto;padding:12px 16px}h1{font-size:20px;margin:6px 0}'
 +'form{display:flex;gap:8px;margin:8px 0 12px}input,button{font:inherit;padding:6px 10px;border-radius:8px;border:1px solid #bbb}button{background:#3a8fc4;color:#fff;border:0}'
 +'.ses{background:#fff;border-radius:14px;padding:10px 12px;margin:12px 0}.sum{font-weight:600}.tl{list-style:none;margin:8px 0 0;padding:0;border-inline-start:3px solid #ddd}'
 +'.tl li{padding:5px 10px;border-bottom:1px solid #f0ede4;overflow-wrap:anywhere}.tl time{color:#777;margin-inline-end:8px;font-variant-numeric:tabular-nums}.tl .s{color:#3a8fc4;margin-inline-end:6px}'
 +'.tl .ok{color:#2e8b3d}.tl .bad{color:#c0392b}.tl li.err{color:#c0392b;background:#fdecea}.tl img{display:block;max-width:100%;width:480px;margin:6px 0;border-radius:8px;border:1px solid #ddd}'
 +'.none{color:#777}';
function evDetail(e){const k=e.k;if(k==='ans')return e.ok?'<span class="ok">right</span>':'<span class="bad">wrong</span>';if(k==='mis')return hx(e.m||'');if(k==='help')return hx(e.h||'');
 if(k==='pop')return hx(e.p||'');if(k==='err'||k==='cerr'||k==='cwarn')return hx(e.msg||'');if(k==='scr')return hx((e.from||'')+' > '+(e.s||''));if(k==='se')return hx((e.dur|0)+' s');if(k==='ss')return hx([e.dev,e.os,e.br].filter(Boolean).join(' '));return '';}
function reviewHtml(day,list,key){const ses=list.map(x=>'<section class="ses" id="s'+hx(x.sid)+'"><div class="sum">'+hm(x.t0,x.tz)+' · '+x.min+' min · '+x.missions+' missions · '
  +x.right+' right / '+x.wrong+' wrong · '+x.errors+' errors · '+x.shot.size+' screenshots</div><ol class="tl">'
  +x.ev.filter(e=>!KHIDE.has(e.k)||x.shot.has(e.i)).map(e=>{const d=x.shot.get(e.i),err=e.k==='err'||e.k==='cerr';
   return '<li class="k-'+hx(e.k)+(err?' err':'')+'" id="s'+hx(x.sid)+'-'+(e.i|0)+'"><time>'+hm(e.t,x.tz,1)+'</time><span class="s">'+hx(e.s||'')+'</span><b>'+hx(KL[e.k]||e.k)+'</b> '+evDetail(e)
    +(d?'<img alt="screenshot" src="'+d+'">':'')+'</li>';}).join('')+'</ol></section>').join('');
 return '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex"><title>{{KID_NAME_EN}} sessions '+hx(day)+'</title><style>'+RCSS+'</style><main>'
  +'<h1>Sessions</h1><form method="get"><input type="date" name="day" value="'+hx(day)+'">'+(key?'<input type="hidden" name="key" value="'+hx(key)+'">':'')+'<button>Show</button></form>'
  +(ses||'<p class="none">No sessions on this day.</p>')+'</main></html>';}
const HTMLH={'content-type':'text/html; charset=utf-8','cache-control':'no-store','referrer-policy':'no-referrer','x-content-type-options':'nosniff'};
const evHd=u=>{const key=u.searchParams.get('key')||'',hd=Object.assign({},HTMLH);if(key)hd['set-cookie']='dk='+encodeURIComponent(key)+'; Path=/api/log; Max-Age=2592000; HttpOnly; Secure; SameSite=Lax';return hd;};
async function evReview(req,env,u){if(!(await evAuth(req,u,env)))return new Response('unauthorized',{status:401,headers:{'content-type':'text/plain'}});
 if(!env.DB)return J({error:'no db'},503);await evInit(env);const now=Date.now();let day=u.searchParams.get('day')||'';
 if(!/^\d{4}-\d\d-\d\d$/.test(day)){const r=await env.DB.prepare('SELECT tz FROM evlog ORDER BY id DESC LIMIT 1').first();day=evDay(now,r?+r.tz||0:0);}
 const rows=await evDayRows(env,'id,sid,at,tz,ev,sh,ns',day);
 const key=u.searchParams.get('key')||'';
 return new Response(reviewHtml(day,evSessions(rows,day,now),key),{headers:evHd(u)});}
/* the places the kid got stuck most: a mission (or a screen) scored by wrong answers + 2 x silences + 3 x errors */
function evDigest(rows,days,now,origin){const from=now-days*864e5,P={},E=new Map(),Q=shotQuota(rows,now);
 for(const r of rows){let L=[];try{L=JSON.parse(r.ev)||[];}catch(e){}const tz=+r.tz||0;
  for(const e of L){const t=+e.t||r.at;if(t<from)continue;const place=String(e.m||e.s||'?'),sid=String(e.osid||r.sid);
   const p=P[place]||(P[place]={place,wrong:0,silence:0,errors:0,score:0,shot:null,_sh:[]});
   if(e.k==='ans'&&!e.ok)p.wrong++;else if(e.k==='idle')p.silence++;else if(e.k==='err'||e.k==='cerr')p.errors++;
   E.set(sid+':'+e.i,{p,k:e.k,day:evDay(t,tz),t,sid,i:e.i});}}
 for(const r of rows){if(!(r.ns>0)||!r.si)continue;const ids=String(r.si).split(',').map(Number);for(const i of keptOf(ids,Q.get(r.id))){const x=E.get(r.sid+':'+i);if(x)x.p._sh.push(x);}}
 const top=Object.values(P).map(p=>{p.score=p.wrong+2*p.silence+3*p.errors;const s=p._sh.sort((a,b)=>((b.k==='ans'||b.k==='idle'||b.k==='err')-(a.k==='ans'||a.k==='idle'||a.k==='err'))||b.t-a.t)[0];
  p.shot=s?origin+'/api/log/review?day='+s.day+'#s'+s.sid+'-'+s.i:null;delete p._sh;return p;}).filter(p=>p.score>0).sort((a,b)=>b.score-a.score).slice(0,5);
 return top;}
const digestText=(top,days)=>'Where {{KID_NAME_EN}} got stuck most (last '+days+' days)\n'+(top.length?top.map((p,k)=>(k+1)+'. '+p.place+' - '+p.wrong+' wrong, '+p.silence+' silences (30 s), '+p.errors+' errors - '+(p.shot||'no screenshot')).join('\n'):'nothing yet')+'\n';
async function evDigestReq(req,env,u){if(!(await evAuth(req,u,env)))return J({error:'unauthorized'},401);if(!env.DB)return J({error:'no db'},503);await evInit(env);
 const now=Date.now(),days=Math.max(1,Math.min(30,Math.round(+u.searchParams.get('days')||7)));
 return evCached(env,u,now,async()=>{
 const rows=((await env.DB.prepare('SELECT id,sid,at,tz,ev,si,ns FROM evlog WHERE at>=? ORDER BY id').bind(now-(days+1)*864e5).all()).results)||[];
 const top=evDigest(rows,days,now,u.origin);
 if(u.searchParams.get('fmt')==='json')return J({days,top});return new Response(digestText(top,days),{headers:{'content-type':'text/plain; charset=utf-8','cache-control':'no-store'}});});}
/* #1069 G6 the weekly game-health page. PUT /api/log/health = the PC writes the page's json (parent key DIAG_KEY ONLY; the read token gets 403),
   meta row ghpage, or ghw:<YYYY-Www> with ?week= (the newest 12 weeks kept). GET = key or review cookie (read token allowed): ?fmt=json = the json
   (+stale:true after 48 h, worked out here so it works with the PC off), ?week= = that snapshot, else a Hebrew RTL page rendered here. No numbers from play. */
const GH_MAX=200000,GH_WEEKS=12,GH_STALE=48*36e5,GH_DOT={g:'ok',y:'check',r:'problem',n:'no data'};
const GH_ACT={fixing:'מתקן',filed:'נפתחה משימה',owner:'צריך אותך'},GH_TR={better:'טוב יותר',worse:'גרוע יותר',same:'ללא שינוי'},GH_BIG={g:'הכל תקין',y:'הכל תקין',r:'יש בעיות',n:'אין נתונים עדיין'};
const ghAgo=ms=>{const m=Math.max(1,Math.floor(ms/6e4)),h=Math.floor(m/60),d=Math.floor(h/24);return d>=1?(d===1?'יום':d+' ימים'):h>=1?(h===1?'שעה':h+' שעות'):(m===1?'דקה':m+' דקות');};
const ghC=c=>GH_DOT[c]?c:'n';
const GHCSS='*{box-sizing:border-box}body{margin:0;background:#f6f2e8;font:17px/1.5 system-ui,Arial,sans-serif;color:#1f2933}main{max-width:640px;margin:auto;padding:16px}'
 +'.big{font-size:44px;line-height:1.2;font-weight:800;text-align:center;margin:20px 0 12px;padding:18px 8px;border-radius:18px;background:#fff;border:4px solid #8a949e;color:#3d4852}.big.g,.big.y{border-color:#2e7d32;color:#1b5e20}.big.r{border-color:#c62828;color:#b71c1c}'
 +'h2{font-size:20px;margin:22px 0 8px}ul{list-style:none;margin:0;padding:0;background:#fff;border-radius:14px}li{padding:10px 14px;border-bottom:1px solid #eee5d3;overflow-wrap:anywhere}li:last-child{border:0}'
 +'.d{display:inline-block;width:14px;height:14px;border-radius:50%;margin-inline-end:8px;vertical-align:middle;background:#8a949e}.d.g{background:#2e7d32}.d.y{background:#f9a825}.d.r{background:#c62828}'
 +'.note{display:block;color:#52606d;font-size:15px}.act{float:left;font-weight:700;color:#b71c1c}.id{color:#52606d;font-size:14px;margin-inline-start:12px;unicode-bidi:isolate}.age{text-align:center;color:#52606d;margin:22px 0 4px}.old{text-align:center;font-weight:700;color:#b71c1c}';
const ghList=a=>Array.isArray(a)?a.filter(x=>x&&typeof x==='object'):[];
function healthHtml(o,stale){const ov=ghC(o.overall),red=ghList(o.red),sec=ghList(o.sections),tr=ghList(o.trend),age=ghAgo(Date.now()-(+o.ts||0));
 return '<!doctype html><html lang="he" dir="rtl"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex"><title>בריאות המשחק</title><style>'+GHCSS+'</style><main>'
  +'<div class="big '+ov+'">'+GH_BIG[ov]+'</div>'
  +(red.length?'<h2>בעיות</h2><ul>'+red.map(r=>'<li><span class="act">'+hx(GH_ACT[r.action]||'')+'</span><span class="d r"></span>'+hx(r.area)+'<span class="id">'+hx(r.id)+'</span></li>').join('')+'</ul>':'')
  +sec.map(x=>'<h2>'+hx(x.title)+'</h2><ul>'+ghList(x.rows).map(r=>'<li><span class="d '+ghC(r.c)+'" role="img" aria-label="'+GH_DOT[ghC(r.c)]+'"></span>'+hx(r.label)+'<span class="id">'+hx(r.id)+'</span>'+(r.note?'<span class="note">'+hx(r.note)+'</span>':'')+'</li>').join('')+'</ul>').join('')
  +(tr.length?'<h2>לעומת שבוע שעבר</h2><ul>'+tr.map(t=>'<li>'+hx(t.area)+': '+hx(GH_TR[t.dir]||'')+'</li>').join('')+'</ul>':'')
  +'<p class="age">עודכן לפני '+age+'</p>'+(stale?'<p class="old">ישן: אולי המחשב כבוי</p>':'')+'</main></html>';}
async function ghPrune(env){let ks=[];
 if(env.DB){await dbInit(env);ks=((await env.DB.prepare("SELECT k FROM meta WHERE k LIKE 'ghw:%'").all()).results||[]).map(r=>r.k);}
 else if(env.SAVES.list)ks=((await env.SAVES.list({prefix:'ghw:'})).keys||[]).map(x=>x.name);
 for(const k of ks.sort().reverse().slice(GH_WEEKS)){if(env.DB)await env.DB.prepare('DELETE FROM meta WHERE k=?').bind(k).run();else await env.SAVES.delete(k);}}
async function ghHealth(req,env,u){const week=u.searchParams.get('week');
 if(week!==null&&!/^\d{4}-W\d\d$/.test(week))return J({error:'bad week'},400);
 const key=week===null?'ghpage':'ghw:'+week;
 if(req.method==='PUT'){if(!(await evAuth(req,u,env,1)))return (await evAuth(req,u,env))?J({error:'forbidden'},403):J({error:'unauthorized'},401);
  const t=await req.text();if(t.length>GH_MAX)return J({error:'too big'},413);let o;
  try{o=JSON.parse(t);if(!o||typeof o!=='object'||Array.isArray(o)||typeof o.ts!=='number'||!isFinite(o.ts)||!GH_DOT[o.overall]||!Array.isArray(o.red)||!Array.isArray(o.sections)||!Array.isArray(o.trend))throw 0;}catch(e){return J({error:'bad request'},400);}
  await kvPut(env,key,t);if(week!==null)await ghPrune(env);return J({ok:true});}
 if(req.method!=='GET')return J({error:'method'},405);
 if(!(await evAuth(req,u,env)))return u.searchParams.get('fmt')==='json'?J({error:'unauthorized'},401):new Response('unauthorized',{status:401,headers:{'content-type':'text/plain'}});
 let o=null;try{o=JSON.parse(await kvGet(env,key));}catch(e){}
 if(!o||typeof o!=='object')return J({error:'none'},404);
 const stale=week===null&&Date.now()-(+o.ts||0)>GH_STALE;
 if(u.searchParams.get('fmt')==='json')return J(stale?Object.assign({},o,{stale:true}):o);
 return new Response(healthHtml(o,stale),{headers:Object.assign(evHd(u),{'content-security-policy':"default-src 'none'; style-src 'unsafe-inline'"})});}
'''
js='''const LISTEN=%s;%s%s
const JH={'content-type':'application/json','cache-control':'no-store'};
/* Storage (#71): Cloudflare D1 (free ~100k row writes a day) instead of Workers KV (1k writes a day). Reads: D1 first, then the old KV
   data (copied to D1 on read); writes: D1 only. No D1 binding (tests, old deploys) = plain KV. Tables: saves(id,data,updated),
   tts_audio(key,bin,created), meta(k,v) for counters and settings. */
const isId=k=>/^[a-f0-9]{32}$/.test(k);const tbl=k=>isId(k)?'saves':/^tts:/.test(k)?'tts_audio':'meta';
const TC={saves:['id','data'],tts_audio:['key','bin'],meta:['k','v']};
const CLIPS="CREATE TABLE IF NOT EXISTS tts_audio(key TEXT PRIMARY KEY,bin BLOB,created INTEGER);";
const dbReady=new WeakSet();
/* #6120 a database that refuses writes also refuses this setup; the tables are there already, so reads go on (really missing tables fail the query itself) */
async function dbInit(env){if(dbReady.has(env.DB)||!env.DB.exec)return;try{await env.DB.exec(CLIPS+"CREATE TABLE IF NOT EXISTS saves(id TEXT PRIMARY KEY,data TEXT,updated INTEGER);CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY,v TEXT);");}catch(e){return;}dbReady.add(env.DB);}
/* #5789 the recorded clips live in their own D1 databases (bindings VOICE1, VOICE2; the game database was almost at the free 500 MB). A clip goes to the database
   its key picks; a read falls back to the game database until /api/tts/move has moved it. No bindings (previews, tests, old deploys) = the game database, as before.
   VOICE_FULL: a voice database this big gets no new clip. */
const VOICE_LIMIT=500e6,VOICE_FULL=450e6;
const voiceDbs=env=>env.DB&&env.VOICE1&&env.VOICE2?[env.VOICE1,env.VOICE2]:null;
const voiceOf=(env,k)=>{const v=voiceDbs(env);return v?v[parseInt(k.slice(4,6),16)&1]:null;};
const voiceReady=new WeakSet();
async function voiceInit(db){if(voiceReady.has(db)||!db.exec)return;await db.exec(CLIPS);voiceReady.add(db);}
const dbSize=async db=>+((await db.prepare('SELECT 1 AS x').all()).meta||{}).size_after||0;
const storeFull=async(env,k)=>{const v=voiceOf(env,k);return !!v&&await dbSize(v)>=VOICE_FULL;};
const toAB=b=>b instanceof ArrayBuffer?b:Array.isArray(b)?new Uint8Array(b).buffer:ArrayBuffer.isView(b)?b.buffer.slice(b.byteOffset,b.byteOffset+b.byteLength):b;
async function dbPut(env,k,v){await dbInit(env);const t=tbl(k),c=TC[t];let db=env.DB;
 const vdb=t==='tts_audio'?voiceOf(env,k):null;if(vdb){await voiceInit(vdb);db=vdb;}
 await db.prepare('INSERT INTO '+t+'('+c[0]+','+c[1]+(t==='meta'?'':','+(t==='saves'?'updated':'created'))+') VALUES(?,?'+(t==='meta'?'':',?')+') ON CONFLICT('+c[0]+') DO UPDATE SET '+c[1]+'=excluded.'+c[1])
  .bind(...(t==='meta'?[k,String(v)]:[k,t==='tts_audio'?toAB(v):String(v),Date.now()])).run();}
async function kvGet(env,k,type){
 if(!env.DB)return env.SAVES.get(k,type);
 await dbInit(env);const t=tbl(k),c=TC[t];
 const vdb=t==='tts_audio'?voiceOf(env,k):null;if(vdb)await voiceInit(vdb);
 let r=null;for(const db of vdb?[vdb,env.DB]:[env.DB]){r=await db.prepare('SELECT '+c[1]+' FROM '+t+' WHERE '+c[0]+'=?').bind(k).first();if(r&&r[c[1]]!=null)break;}
 if(r&&r[c[1]]!=null){const x=r[c[1]];return type==='arrayBuffer'?toAB(x):type==='json'?JSON.parse(x):x;}
 const o=await env.SAVES.get(k,type==='arrayBuffer'?'arrayBuffer':undefined);
 if(o!=null){try{await dbPut(env,k,o);}catch(e){}return type==='json'?JSON.parse(o):o;}
 return null;}
async function kvPut(env,k,v,o){if(!env.DB)return env.SAVES.put(k,v,o);return dbPut(env,k,v);}
/* #612: the newest save failure the kid's device reported in its event log (meta sf:<family>, written only when a save fails);
   GET /api/save sends it as x-sync-fail, so the parent's panel can say "no update from the game since HH:MM" (save.upT is older) */
async function sfGet(env,id){if(!env.DB)return 0;try{await dbInit(env);const r=await env.DB.prepare('SELECT v FROM meta WHERE k=?').bind('sf:'+id).first();return r?+r.v||0:0;}catch(e){return 0;}}
/* #6121 a device clock set ahead: the failure moves back by that much, so it stays before an upload that worked after it; never a time later than the server's (and a later one already stored is replaced).
   #6235 how far ahead = the batch's send time (sent, the device clock) minus the server's time, so a batch that arrives late measures the same. No sent, or a bad one (not a number, older than the newest event,
   so far ahead that no time is left): the newest event stands for the send time, as before */
async function sfPut(env,id,ev,sent){const now=Date.now(),f=Math.max(0,...ev.filter(e=>e.k==='sync'&&e.kid===1).map(e=>+e.t||0));if(!f)return;
 const last=Math.max(...ev.map(e=>+e.t||0)),at=typeof sent==='number'&&sent>=last&&sent-now<f?sent:last,t=f-Math.max(0,at-now);
 try{const old=await sfGet(env,id);if(t>old||old>now)await dbPut(env,'sf:'+id,t);}catch(e){}}

/* /api/diag (#129): when all save retries fail, the game posts {fam,log,snap} (rolling sync log + DOM snapshot) for the orchestrator.
   D1 table diag (kept 30 days); no D1 or D1 refuses (e.g. its write limit) = KV key diag:<time>. GET (needs the DIAG_KEY secret) = newest 20 without snapshots, ?id= = one record; at most 200 records are kept. */
async function diag(req,env,u){
 if(req.method==='POST'){if(!(await famOk(req,env)))return J({error:'device'},401);const t=await req.text();if(t.length>20000)return J({error:'too big'},413);let o;
  try{o=JSON.parse(t);if(!o||!isId(String(o.fam))||!Array.isArray(o.log)||typeof o.snap!=='string')throw 0;}catch(e){return J({error:'bad request'},400);}
  const at=Date.now(),log=JSON.stringify(o.log.slice(-50)),fam=(await sha(String(o.fam))).slice(0,6);/* only a short hash of the family id is kept: the id itself is the save secret */
  if(env.DB)try{if(env.DB.exec)await env.DB.exec("CREATE TABLE IF NOT EXISTS diag(id INTEGER PRIMARY KEY AUTOINCREMENT,fam TEXT,at INTEGER,log TEXT,snap TEXT);");
   const r=await env.DB.prepare('INSERT INTO diag(fam,at,log,snap) VALUES(?,?,?,?)').bind(fam,at,log,o.snap).run();
   try{await env.DB.prepare('DELETE FROM diag WHERE at<?').bind(at-30*864e5).run();await env.DB.prepare('DELETE FROM diag WHERE id NOT IN (SELECT id FROM diag ORDER BY id DESC LIMIT 200)').bind().run();}catch(e){}
   return J({ok:true,id:String(r&&r.meta&&r.meta.last_row_id||at)});}catch(e){}
  try{const k='diag:'+at;await env.SAVES.put(k,JSON.stringify({fam,at,log,snap:o.snap}),{expirationTtl:30*86400});
   try{const old=((await env.SAVES.list({prefix:'diag:'})).keys||[]).map(x=>x.name).sort().reverse().slice(200);for(const x of old)await env.SAVES.delete(x);}catch(e){}
   return J({ok:true,id:k});}catch(e){return J({error:'store'},503);}}
 if(req.method!=='GET')return J({error:'method'},405);
 const key=req.headers.get('x-admin-key')||'';/* GET = parent/admin only: env DIAG_KEY (a secret set in Cloudflare); unset = always refused */
 if(!env.DIAG_KEY||(await sha(key))!==(await sha(env.DIAG_KEY)))return J({error:'unauthorized'},401);
 const id=u.searchParams.get('id');const out=x=>({id:String(x.id),fam:x.fam,at:x.at,log:JSON.parse(x.log||'[]'),snap:x.snap,snapLen:x.snapLen});
 if(id){let x=null;if(/^diag:\\d+$/.test(id)){const v=await env.SAVES.get(id);if(v)x={id,...JSON.parse(v)};}
  else if(env.DB&&/^\\d+$/.test(id))try{x=await env.DB.prepare('SELECT id,fam,at,log,snap FROM diag WHERE id=?').bind(+id).first();}catch(e){}
  return x?J(out(x)):J({error:'not found'},404);}
 let L=[];if(env.DB)try{L=((await env.DB.prepare('SELECT id,fam,at,log,length(snap) AS snapLen FROM diag ORDER BY id DESC LIMIT ?').bind(20).all()).results||[]);}catch(e){}
 try{const ks=((await env.SAVES.list({prefix:'diag:'})).keys||[]).map(k=>k.name).sort().reverse().slice(0,20);
  for(const k of ks){const v=JSON.parse(await env.SAVES.get(k));L.push({id:k,fam:v.fam,at:v.at,log:v.log,snapLen:(v.snap||'').length});}}catch(e){}
 return J(L.sort((a,b)=>b.at-a.at).slice(0,20).map(out));}
/* /api/log (#348): the game's event log. POST {fam,sid,tz,ev:[{i,t,k,...}]} = one batch = ONE D1 row (table evlog); D1 only, never KV
   (1k writes a day): no D1 = 503 and the game keeps the batch. Events keep only numbers and short strings (no objects).
   #675 EVERY GET under /api/log needs a key (x-admin-key header, ?key= or the review cookie): the parent key DIAG_KEY or the read token
   LOG_READ_KEY (Pages secret, for the automated readers: tools/playlog.py, inbox, inspector, dashboard); no key = 401 and no data.
   GET /api/log/summary?days=7 = a daily summary (play minutes, missions with right/wrong, help, popups, errors, voice Google/browser share);
   &raw=N adds the newest N raw events; automated sessions (auto:1 on the session start, #1455) are left out unless &all=1. Raw batches older than 365 days are pruned
   (#641; on a summary read, and on a batch at most once an hour). #5379 summary and digest answers may be up to 5 minutes old (evCached).
   #641 GET /api/log/raw (a key): every raw event, paged. from/to (ms, event time), sid, k (kind), n (per page, max 5000).
   With from: oldest first, the next page is &after=<next>; without: newest first, the next page is &before=<next>. next = null on the last page.
   #5391 each first page (no after / before) is counted in meta: raw:<UTC day>:<caller>:<old|new> (old = `to` over 3 days ago); caller = a closed list from the user-agent; kept 14 days.
   #5974 the caller ends with what started the read (-worker, -review, -tester, -retro, -other) when the user-agent says it; a cloud playlog.py gets 429 after EV_OLD_PAGES pages a UTC day (per caller, every page counts: meta raw:<UTC day>:<caller>:oldpages) of ranges that ended over 3 days ago. */
const EVMAX=400,EVKEEP=365;let evPruneAt=0;
function evClean(e){if(!e||typeof e!=='object'||Array.isArray(e)||typeof e.k!=='string'||!/^[a-z]{1,12}$/.test(e.k))return null;const o={};let n=0;
 for(const [k,v] of Object.entries(e)){if(n>=30||!/^[a-z]{1,8}$/i.test(k))continue;
  if(typeof v==='number'&&isFinite(v))o[k]=v;else if(typeof v==='boolean')o[k]=v?1:0;else if(typeof v==='string')o[k]=v.slice(0,160);else continue;n++;}return o;}
const evReady=new WeakSet();/* #6123 the setup runs once per worker instance (again only if it failed) */
async function evInit(env){if(evReady.has(env.DB))return;if(env.DB.exec)await env.DB.exec("CREATE TABLE IF NOT EXISTS evlog(id INTEGER PRIMARY KEY AUTOINCREMENT,fam TEXT,sid TEXT,at INTEGER,tz INTEGER,n INTEGER,ev TEXT,sh TEXT,si TEXT,ns INTEGER DEFAULT 0,t0 INTEGER);CREATE INDEX IF NOT EXISTS evlog_at ON evlog(at);CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY,v TEXT);");
 try{await env.DB.prepare('SELECT sh,si,ns,t0 FROM evlog LIMIT 0').all();}catch(x){/* #462 an older table without the screenshot columns or t0 (#6121) */
  for(const c of ['sh TEXT','si TEXT','ns INTEGER DEFAULT 0','t0 INTEGER'])try{await env.DB.prepare('ALTER TABLE evlog ADD COLUMN '+c).run();}catch(e){}}
 try{await env.DB.prepare('CREATE INDEX IF NOT EXISTS evlog_ns ON evlog(id) WHERE ns>0').run();
  await env.DB.prepare('CREATE INDEX IF NOT EXISTS evlog_late ON evlog(id) WHERE t0 IS NOT NULL').run();evReady.add(env.DB);}catch(e){}}/* #5379 the hourly shot prune reads only the rows with shots (after the columns: an old table has no ns yet) */
/* #6121 late batches: play from an offline trip arrives days after it happened. Only a batch whose oldest event is over EVLATEMIN old at arrival gets t0 = that event's time (so the partial index
   evlog_late holds only those rows), and a day read looks them up there for up to EVLATE after the day: the normal rows of those weeks are not read. */
const EVLATEMIN=6*36e5,EVLATE=30*864e5,EVFIRST='(SELECT id FROM evlog INDEXED BY evlog_at WHERE at>=? ORDER BY at LIMIT 1)';
const evT0=(ev,now)=>{const t=Math.min(...ev.map(e=>+e.t||now));return t<now-EVLATEMIN?t:null;};
/* the rows that can hold events of a day (YYYY-MM-DD) in any time zone, by id: what arrived from the day before to the end of the day after, then the late batches */
async function evDayRows(env,cols,day){const t=Date.parse(day+'T00:00:00Z'),end=t+2*864e5,q=async(w,...b)=>((await env.DB.prepare('SELECT '+cols+' FROM evlog '+w+' ORDER BY id').bind(...b).all()).results)||[];
 return (await q('INDEXED BY evlog_at WHERE at>=? AND at<?',t-864e5,end)).concat(await q('INDEXED BY evlog_late WHERE t0 IS NOT NULL AND id>='+EVFIRST+' AND id<COALESCE('+EVFIRST+',9007199254740991) AND t0<?',end,end+EVLATE,end));}
/* #5379 rows_read: summary and digest read several days of evlog on every call. Each answer is kept 5 minutes per query string (never ?key=) in D1 meta,
   so every isolate sees it. Call it only after the auth check. Old rows go on the next miss. */
const RC_TTL=3e5;
async function evCached(env,u,now,make){const q=new URLSearchParams(u.search);q.delete('key');const k='rc:'+u.origin+u.pathname+'?'+q;
 try{const r=await env.DB.prepare('SELECT v FROM meta WHERE k=?').bind(k).first(),c=r&&JSON.parse(r.v);if(c&&Math.abs(now-c.at)<RC_TTL)return new Response(c.body,{headers:c.h});}catch(e){}
 const res=await make(),body=await res.text(),h=Object.fromEntries(res.headers);
 try{await env.DB.prepare("DELETE FROM meta WHERE k>='rc:' AND k<'rc;' AND CAST(json_extract(v,'$.at') AS INTEGER)<=?").bind(now-RC_TTL).run();
  await env.DB.prepare('INSERT INTO meta(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v').bind(k,JSON.stringify({at:now,h,body})).run();}catch(e){}
 return new Response(body,{headers:h});}
/* #4886 the prune slot lives in D1 (meta row evprune): every new isolate starts with evPruneAt=0, so the isolate variable alone let ~30 isolates an hour
   each run the full prune (1.65M rows_read a day). The upsert claims the slot only when the stored time is over an hour old; no row back = another isolate has it. */
async function evPrune(env,now){evPruneAt=now;try{if(!(await env.DB.prepare("INSERT INTO meta(k,v) VALUES('evprune',?) ON CONFLICT(k) DO UPDATE SET v=excluded.v WHERE CAST(meta.v AS INTEGER)<=? RETURNING v").bind(String(now),now-36e5).first()))return;}catch(e){return;}
 /* rows with a day in the key: raw: #5391; #6123 D1 has no expiry, so the voice statistics and the daily counters go here */
 const old=(p,d)=>p+new Date(now-d*864e5).toISOString().slice(0,10);
 try{await env.DB.prepare("DELETE FROM meta WHERE k>='raw:' AND k<? OR k>='vstat:' AND k<? OR k>='ttsday:' AND k<? OR k>='voicemove:' AND k<? OR k>='voicelevel:' AND k<?").bind(old('raw:',14),old('vstat:',90),old('ttsday:',2),old('voicemove:',2),old('voicelevel:',2)).run();}catch(e){}
 try{await env.DB.prepare('DELETE FROM evlog WHERE at<?').bind(now-EVKEEP*864e5).run();}catch(e){}try{await shotPrune(env,now);}catch(e){}}
const evDay=(t,tz)=>new Date(t-tz*6e4).toISOString().slice(0,10);
function evSummary(rows,days,now,all){const tz0=rows.length?+rows[rows.length-1].tz||0:0,from=evDay(now-(days-1)*864e5,tz0),D={},S={};
 const day=k=>D[k]||(D[k]={day:k,sessions:0,min:0,events:0,taps:0,screens:0,questions:0,right:0,wrong:0,missions:{},help:{},popups:{},errors:0,warnings:0,syncFail:0,retries:0,audioFail:0,longFrames:0,dropped:0,voice:{google:0,browser:0,claude:0,share:null},_s:{}});
 const inc=(o,k)=>{o[k]=(o[k]|0)+1;};
 /* #1455 sessions whose session-start event carries auto:1 (tour, preview, desktop checks) are left out unless all=1; #3895 so are sessions with any ad:1 (adult try-out, #3388) or bot:1 event */
 const AUTO={};if(!all)for(const r of rows){let L=[];try{L=JSON.parse(r.ev)||[];}catch(e){}for(const e of L)if((e.k==='ss'&&e.auto)||e.ad||e.bot)AUTO[e.osid||r.sid]=1;}
 for(const r of rows){let L=[];try{L=JSON.parse(r.ev)||[];}catch(e){}
  for(const e of L){const t=+e.t||r.at,k=evDay(t,+r.tz||0);if(k<from)continue;if(AUTO[e.osid||r.sid])continue;const d=day(k),sid=e.osid||r.sid;d.events++;d._s[sid]=1;(S[sid]=S[sid]||[]).push(t);
   const mi=()=>{const id=String(e.m||'?');return d.missions[id]||(d.missions[id]={open:0,q:0,right:0,wrong:0,ms:0,_ms:0,_n:0});};
   if(e.k==='tap')d.taps++;else if(e.k==='scr')d.screens++;else if(e.k==='mis')mi().open++;else if(e.k==='q'){d.questions++;mi().q++;}
   else if(e.k==='ans'){const x=mi();if(e.ok)x.right++,d.right++;else x.wrong++,d.wrong++;if(e.ms>=0){x._ms+=+e.ms;x._n++;}}
   else if(e.k==='help')inc(d.help,String(e.h||'?'));else if(e.k==='pop')inc(d.popups,String(e.p||'?'));
   else if(e.k==='err'||e.k==='cerr')d.errors++;else if(e.k==='cwarn')d.warnings++;else if(e.k==='sync')d.syncFail++;else if(e.k==='retry')d.retries++;
   else if(e.k==='au'&&e.ev==='fail')d.audioFail++;else if(e.k==='lf')d.longFrames++;else if(e.k==='se')d.dropped+=+e.drop||0;
   else if(e.k==='voice'&&e.src in d.voice&&e.src!=='share')d.voice[e.src]++;}}
 /* play minutes: the gaps between one session's events, a gap over 2 minutes counts as a pause */
 for(const sid in S){const T=S[sid].sort((a,b)=>a-b);for(let i=1;i<T.length;i++){const g=T[i]-T[i-1];if(g<=12e4){const d=D[evDay(T[i],tz0)];if(d)d.min+=g/6e4;}}}
 return Object.values(D).sort((a,b)=>a.day<b.day?1:-1).map(d=>{d.sessions=Object.keys(d._s).length;delete d._s;d.min=Math.round(d.min*10)/10;
  const v=d.voice,n=v.google+v.browser+v.claude;v.share=n?Math.round(v.google/n*100)/100:null;
  for(const x of Object.values(d.missions)){x.ms=x._n?Math.round(x._ms/x._n):0;delete x._ms;delete x._n;}return d;});}
/* #5391 who reads the raw log: never the user-agent text itself, only one of these names. Our scripts send game-<script>/<pc|cloud>/<what started it> (tools/playlog.py http_get, STARTERS). */
/* #5974 pages of old ranges a cloud playlog.py may read a UTC day, per caller: a day is a few pages (a page looks at up to 3000 rows), so a review of two weeks fits several times over, and all callers together stay under half of the daily read limit (5 million rows). */
const EV_OLD_PAGES=100;
function rawCaller(ua){const m=/^game-(playlog|digest|health-tick)\\/(pc|cloud)(?:\\/(worker|review|tester|retro|other))?$/.exec(ua);if(m)return(m[1]==='health-tick'?m[1]:m[1]+'-'+m[2])+(m[3]?'-'+m[3]:'');
 return /^Mozilla\\//.test(ua)?'browser':/^curl\\//i.test(ua)?'curl':/^python/i.test(ua)?'python':/^(node|undici)/i.test(ua)?'node':'other';}
async function evRaw(req,env,u){if(!(await evAuth(req,u,env)))return J({error:'unauthorized'},401);
 if(!env.DB)return J({error:'no db'},503);await evInit(env);
 const q=u.searchParams,num=k=>{const v=q.get(k);return v!=null&&v!==''&&isFinite(+v)?+v:null;};
 const now=Date.now(),end=num('to'),old=end!=null&&end<now-3*864e5,who=rawCaller(req.headers.get('user-agent')||''),mk='raw:'+new Date(now).toISOString().slice(0,10)+':'+who+':',INC="INSERT INTO meta(k,v) VALUES(?,'1') ON CONFLICT(k) DO UPDATE SET v=CAST(meta.v AS INTEGER)+1";
 if(!q.get('after')&&!q.get('before'))try{await env.DB.prepare(INC).bind(mk+(old?'old':'new')).run();}catch(e){}
 if(old&&who.startsWith('playlog-cloud'))try{const c=await env.DB.prepare(INC+' RETURNING v').bind(mk+'oldpages').first();if(c&&+c.v>EV_OLD_PAGES)return J({error:'daily limit of old days'},429);}catch(e){}/* a failed count does not fail the read */
 const from=num('from'),to=num('to'),sid=q.get('sid')||'',kk=q.get('k')||'',n=Math.max(1,Math.min(5000,Math.round(num('n')||5000))),asc=from!=null;
 /* #4886 since=<row id>: only rows that arrived after that row (game_health_tick reads only what is new each hour, not the whole 24 h again); the answer then carries top = the newest row id read (since when none) */
 const sv=q.get('since');if(sv!=null&&!/^\\d{1,15}$/.test(sv))return J({error:'bad request'},400);const since=sv!=null?+sv:null;let top=since;
 const m=/^(\\d+)\\.(\\d+)$/.exec(String(q.get(asc?'after':'before')||'')),cr=m?+m[1]:null,cj=m?+m[2]:null;
 /* rows by arrival (id); an event's own time t decides from/to (a batch arrives after its events; one that arrives over 2 days after `to` is found through evlog_late, #6121) */
 /* #5092 rows_read: SQLite seeks on ONE lower and ONE upper bound of id and only filters by the others, so with the window start, since and the page cursor as three bounds
    every page walked the window from its start. lo (first id wanted) and hi (first id not wanted) hold the tightest of them; the query gets each once. */
 let lo=0,hi=Infinity;if(cr!=null){if(asc)lo=cr;else hi=cr+1;}
 /* #2623 rows_read: ORDER BY id made SQLite walk the id key over the whole table (13-15 rows read per row returned). ids grow with arrival time, so one index lookup (1 row) gives the first id of the window and the paging starts there. */
 const first=at=>env.DB.prepare('SELECT id FROM evlog INDEXED BY evlog_at WHERE at>=? ORDER BY at LIMIT 1').bind(at).first();
 if(from!=null){const f0=await first(from-36e5);if(!f0)return J(since!=null?{ev:[],next:null,top}:{ev:[],next:null});lo=Math.max(lo,f0.id);}
 /* the same for the end: ids grow with arrival, so the first id past to+2 days ends the paging (no walk to the end of the table) */
 if(since!=null)lo=Math.max(lo,since+1);
 const P=[{lo,hi,end:2*864e5}];/* the parts to read, in reading order */
 if(to!=null){const e0=await first(to+2*864e5);if(e0){P[0].hi=Math.min(hi,e0.id);const e1=await first(to+EVLATE);/* #6121 the late batches: rows past that end */
  const l={lo:Math.max(lo,e0.id),hi:e1?Math.min(hi,e1.id):hi,end:EVLATE,late:1};if(asc)P.push(l);else P.unshift(l);}}
 const R=[];let next=null,last=cr,scanned=0,full=false;
 while(!full&&scanned<3000&&P.length){const p=P[0];if(p.lo>=p.hi){P.shift();continue;}
  const W=[],B=[];if(from!=null){W.push('at>=?');B.push(from-36e5);}if(to!=null){W.push('at<?');B.push(to+p.end);}if(p.late){W.push('t0 IS NOT NULL','t0<?');B.push(to);}
  W.push('id>=?');B.push(p.lo);if(p.hi<Infinity){W.push('id<?');B.push(p.hi);}
  const rows=((await env.DB.prepare('SELECT id,sid,at,ev FROM evlog '+(p.late?'INDEXED BY evlog_late':'NOT INDEXED')+' WHERE '+W.join(' AND ')+' ORDER BY id '+(asc?'ASC':'DESC')+' LIMIT 100').bind(...B).all()).results)||[];
  if(!rows.length){P.shift();continue;}
  for(const r of rows){scanned++;last=r.id;if(asc)p.lo=r.id+1;else p.hi=r.id;if(top!=null&&r.id>top)top=r.id;let L=[];try{L=JSON.parse(r.ev)||[];}catch(e){}
   for(let x=0;x<L.length;x++){const j=asc?x:L.length-1-x;if(r.id===cr&&(asc?j<=cj:j>=cj))continue;const e=L[j]||{},t=+e.t||r.at,s=e.osid||r.sid;
    if((from!=null&&t<from)||(to!=null&&t>=to)||(sid&&s!==sid)||(kk&&e.k!==kk))continue;
    if(R.length>=n){full=true;break;}R.push(Object.assign({sid:s},e,{at:r.at,bsid:r.sid}));/* #1683 arrival time of the batch and the session that sent it */next=r.id+'.'+j;}
   if(full)break;}}
 if(!full&&scanned<3000)next=null;else if(!full)next=last+'.'+(asc?999999:0);/* scan cap: go on after the last row read */
 return J(since!=null?{ev:R,next,top}:{ev:R,next});}
async function evlog(req,env,u){const now=Date.now();
 if(req.method==='GET'&&!(await evAuth(req,u,env)))return J({error:'unauthorized'},401);/* #675 no read of the play log without a key */
 if(u.pathname==='/api/log'){if(req.method!=='POST')return J({error:'method'},405);if(!(await famOk(req,env)))return J({error:'device'},401);const t=await req.text();if(t.length>600000)return J({error:'too big'},413);let o;
  try{o=JSON.parse(t);if(!o||!isId(String(o.fam))||!/^[a-z0-9]{4,16}$/.test(String(o.sid))||!Array.isArray(o.ev)||(!o.ev.length&&!(Array.isArray(o.sh)&&o.sh.length))||o.ev.length>EVMAX)throw 0;}catch(e){return J({error:'bad request'},400);}
  if(JSON.stringify(o.ev).length>64000)return J({error:'too big'},413);const sh=shotClean(o.sh);/* #462 screenshots ride in this row */
  let ev=o.ev.map(evClean).filter(Boolean);if(!ev.length&&!sh.length)return J({error:'bad request'},400);/* #1602 a screenshot may come alone (ev:[]) */
  for(const e of ev)if(e.osid!==undefined&&!/^[a-z0-9]{4,16}$/.test(e.osid))delete e.osid;/* #5926 an older session's id has the shape of a session id */
  if(!env.DB)return J({error:'no db'},503);await evInit(env);
  if(o.dup&&ev.length){/* #1602 dup:1 = some of these events may have been stored by a page-hide beacon: skip the ones already there (same session, same event id) */
   const own=e=>String(e.osid||o.sid),want=new Set(ev.map(own)),have=new Set();
   for(const sd of [...want].slice(0,8)){/* #5926 one read per session: at most 8 of them */const R=((await env.DB.prepare(sd===String(o.sid)?'SELECT sid,ev FROM evlog WHERE at>=? AND sid=?':'SELECT sid,ev FROM evlog WHERE at>=? AND (sid=? OR ev LIKE ?)').bind(now-3*864e5,sd,...(sd===String(o.sid)?[]:['%%"osid":"'+sd+'"%%'])).all()).results)||[];/* only the last 3 days are looked at (the index on at) */
    for(const r of R){let a=[];try{a=JSON.parse(r.ev);}catch(x){}for(const e of a)if((e.osid||r.sid)===sd)have.add(sd+':'+e.i);}}
   ev=ev.filter(e=>!have.has(own(e)+':'+e.i));if(!ev.length&&!sh.length)return J({ok:true,n:0,dup:1});}
  const fam=(await sha(String(o.fam))).slice(0,6),tz=Math.max(-900,Math.min(900,Math.round(+o.tz||0)));/* only a short hash of the family id, as in /api/diag */
  await env.DB.prepare('INSERT INTO evlog(fam,sid,at,tz,n,ev,sh,si,ns,t0) VALUES(?,?,?,?,?,?,?,?,?,?)').bind(fam,String(o.sid),now,tz,ev.length,JSON.stringify(ev),sh.length?JSON.stringify(sh):null,sh.length?sh.map(x=>x.i).join(','):null,sh.length,evT0(ev,now)).run();
  await sfPut(env,String(o.fam),ev,o.sent);
  if(now-evPruneAt>36e5)await evPrune(env,now);
  return J({ok:true,n:ev.length,sh:sh.length});}
 if(u.pathname==='/api/log/summary'){if(req.method!=='GET')return J({error:'method'},405);
  const days=Math.max(1,Math.min(30,Math.round(+u.searchParams.get('days')||7))),raw=Math.max(0,Math.min(500,Math.round(+u.searchParams.get('raw')||0)));
  if(!env.DB)return J({error:'no db'},503);await evInit(env);
  return evCached(env,u,now,async()=>{if(now-evPruneAt>36e5)await evPrune(env,now);/* #2623 throttled like the POST route */
  const rows=((await env.DB.prepare('SELECT sid,at,tz,ev FROM evlog INDEXED BY evlog_at WHERE at>=? ORDER BY id').bind(now-(days+1)*864e5).all()).results)||[];
  const out={days:evSummary(rows,days,now,u.searchParams.get('all')==='1')};
  if(raw){const R=[];for(let i=rows.length-1;i>=0&&R.length<raw;i--){let L=[];try{L=JSON.parse(rows[i].ev)||[];}catch(e){}for(let j=L.length-1;j>=0&&R.length<raw;j--)R.push(Object.assign({sid:L[j].osid||rows[i].sid},L[j]));}out.raw=R;}
  return J(out);});}
 if(u.pathname==='/api/log/raw'){if(req.method!=='GET')return J({error:'method'},405);return evRaw(req,env,u);}
 if(u.pathname==='/api/log/review'){if(req.method!=='GET')return J({error:'method'},405);return evReview(req,env,u);}
 if(u.pathname==='/api/log/digest'){if(req.method!=='GET')return J({error:'method'},405);return evDigestReq(req,env,u);}
 if(u.pathname==='/api/log/dot-audit'){if(req.method!=='GET')return J({error:'method'},405);if(!(await evAuth(req,u,env,1)))return J({error:'unauthorized'},401);/* #2091 parent key only */
  if(!env.DB)return J({error:'no db'},503);await evInit(env);let L=[];try{L=((await env.DB.prepare('SELECT at,method,route,ok FROM dot_audit ORDER BY id DESC LIMIT 200').all()).results)||[];}catch(e){}return J({uses:L});}
 if(u.pathname==='/api/log/health')return ghHealth(req,env,u);
 return J({error:'not found'},404);}
/* Google voice (game voice: Chirp3-HD Kore at 0.9), every sentence created once and kept forever in KV,
   plus a monthly character cap below Google's free tier.
   #3870 the HARD BLOCK: the one place that calls Google is synth(); it first RESERVES the characters it will send (the length of the text
   actually sent) in ONE atomic statement on the D1 counter, and calls Google only if that succeeded. No counter = no call (fail closed).
   TTS_CAP is the cap the owner sets; TTS_STOP is what is enforced: never above the free tier (TTS_FREE) minus a safety margin. */
const TTS_CAP=950000;const TTS_FREE=1000000,TTS_MARGIN=50000,TTS_STOP=Math.min(TTS_CAP,TTS_FREE-TTS_MARGIN);const GAME_VOICE='he-IL-Chirp3-HD-Kore',GAME_RATE=0.9;const VOICES=/^(he-IL-((Standard|Wavenet)-[A-D]|Chirp3-HD-[A-Za-z]+)|en-US-Chirp3-HD-[A-Za-z]+)$/;
async function sha(t){const b=await crypto.subtle.digest('SHA-256',new TextEncoder().encode(t));return [...new Uint8Array(b)].map(x=>x.toString(16).padStart(2,'0')).join('');}
/* #5772 Who may call what. Open: the audio version, a clip of the game (GET /api/tts), the clip list for "download all voices", the play counts the game posts.
   Everything else needs the parent key (x-admin-key = DIAG_KEY, or a page opened once with ?key=, which leaves a cookie for /api/tts), or the short-lived key
   of the voice tools in Actions (x-voice-key: cf/tools/voicekey.js stores only its hash, meta 'ttskey:<hash>' = until when it works). A new route is closed by default.
   The blind listening test (#5759) has its own keys, checked in blind(): the test's key k, DIAG_KEY for its set, upload and results; its link opens the page with ?b=. */
const ttsOwnKey=(m,u)=>u.pathname==='/api/tts/listen/blind'||u.pathname.startsWith('/api/tts/listen/blind/')||(m==='GET'&&u.pathname==='/api/tts/listen'&&!!u.searchParams.get('b'));
const TTS_OPEN=new Set(['GET /api/tts','HEAD /api/tts','GET /api/tts/status','GET /api/tts/health','GET /api/tts/list','POST /api/tts/stats']);
async function voiceKey(req,env){const k=req.headers.get('x-voice-key')||'';if(k.length<32||k.length>200)return false;
 return +(await kvGet(env,'ttskey:'+await sha(k)))>Date.now();}
async function ttsAdmin(req,u,env){return await evAuth(req,u,env,1)||voiceKey(req,env);}
/* the Gemini models the voice tools may ask for (voicecheck.js MODELS takes turns between them, each has its own free daily limit) */
const GM_OK=new Set(['gemini-2.5-flash','gemini-3.6-flash','gemini-3.5-flash','gemini-3-flash-preview','gemini-3.8-flash','gemini-flash-latest','gemini-3.5-flash-lite','gemini-3.1-flash-lite']);
/* The listeners and text tools share the provider's Pacific-day quota. */
async function geminiSlot(env,model,limit){
 if(!env.DB)return true; /* KV-only test and preview workers rely on the provider limit. */
 await dbInit(env);
 const day=new Intl.DateTimeFormat('en-CA',{timeZone:'America/Los_Angeles'}).format(new Date());
 const row=await env.DB.prepare("INSERT INTO meta(k,v) VALUES(?,'1') ON CONFLICT(k) DO UPDATE SET v=CAST(v AS INTEGER)+1 WHERE CAST(v AS INTEGER)<? RETURNING v")
  .bind('gemini-quota:'+day+':'+model,limit).first();
 return !!row;
}
const geminiQuota=()=>J({ok:false,status:429,err:'shared Gemini daily quota reached'});
async function tts(req,env,u){const adm=await ttsAdmin(req,u,env);
 if(!TTS_OPEN.has(req.method+' '+u.pathname)&&!ttsOwnKey(req.method,u)&&!adm)return J({error:'unauthorized'},401);
 const r=await ttsRoute(req,env,u,adm),key=u.searchParams.get('key');
 if(!adm||!key||req.method!=='GET'||!/^text\\/html/.test(r.headers.get('content-type')||''))return r;
 const h=new Headers(r.headers);h.set('set-cookie','dk='+encodeURIComponent(key)+'; Path=/api/tts; Max-Age=2592000; HttpOnly; Secure; SameSite=Lax');h.set('referrer-policy','no-referrer');return new Response(r.body,{status:r.status,headers:h});}
async function ttsRoute(req,env,u,adm){if(u.pathname==='/api/tts/stats')return vstats(req,env,u);if(['/api/tts/candidate','/api/tts/publish','/api/tts/rollback'].includes(u.pathname))return releaseRoute(req,env,u);if(u.pathname==='/api/tts/level')return level(req,env,u);
 if(!env.GOOGLE_TTS_KEY)return new Response('{"ok":false,"why":"no key"}',{status:503,headers:JH});
 if(u.pathname==='/api/tts/status'){let release=0,previous=0;if(env.DB){await releaseInit(env);
   const versions=(await env.DB.prepare('SELECT version FROM tts_release WHERE active=1 ORDER BY version DESC LIMIT 2').all()).results;
   // Previous is one clip release back. Record the current release before a batch to undo that entire batch.
   release=versions[0]?.version||0;previous=versions[1]?.version||0;}
  return J({ok:true,ver:await ttsVer(env),release,previous,d1:!!env.DB,size:u.searchParams.has('size')&&env.DB?await sizes(env):undefined});/* #5789 size: the daily 80 percent alarm (tools/runner/d1_meter_tick.py) *//* the game adds &k=ver to its audio URLs: a bump = fresh audio everywhere */}
 if(u.pathname==='/api/tts/health'&&req.method==='GET'){
  const rows=await kvGet(env,'ttsreview','json'),h=Array.isArray(rows)&&rows[0]?.voiceHealth;
  const keys=['missing','unchecked','bad','waiting','uncheckedSince','waitingSince'];
  if(!h||!keys.every(k=>Number.isSafeInteger(h[k])&&h[k]>=0))return J({error:'voice health unavailable'},404);
  return J(Object.fromEntries(keys.map(k=>[k,h[k]]))); /* aggregate only; /review still needs a key */
 }
 if(u.pathname==='/api/tts/ver'&&req.method==='POST'){/* #2088 header only: x-admin-key = DIAG_KEY (like /api/diag); unset or wrong = 401, the version stays */if(!env.DIAG_KEY||(await sha(req.headers.get('x-admin-key')||''))!==(await sha(env.DIAG_KEY)))return J({error:'unauthorized'},401);if(env.DB){await releaseInit(env);const row=await env.DB.prepare(VOICE_BUMP+' RETURNING v').first();return J({ok:true,ver:+row.v});}
  const v=(await ttsVer(env))+1;await kvPut(env,'ttsver',String(v));return J({ok:true,ver:v});}
 if(['/api/tts/gm','/api/tts/verify','/api/tts/nikud','/api/tts/respell'].includes(u.pathname))return new Response('{"ok":false,"why":"gemini paused"}',{status:503,headers:JH});/* #6806 no request to the Gemini API, also with GEMINI_KEY set (oren2/docs/gemini-terms.md); the routes below stay for a later decision */
 if(u.pathname==='/api/tts/verify'&&req.method==='POST'){/* Gemini listens to the stored audio and reports pronunciation */
  if(!env.GEMINI_KEY)return new Response('{"ok":false,"why":"no GEMINI_KEY"}',{status:503,headers:JH});
  const b=await req.json();if(b.m&&!GM_OK.has(b.m))return J({error:'model'},400);const t=String(b.t||'').slice(0,400),v=b.v||'he-IL-Chirp3-HD-Kore',rt=+b.r||0.9,want=String(b.n||t);
  const c=b.candidate&&await candidateAudio(env,await ttsKey(v,rt,t.trim()),b.candidate);
  if(b.candidate&&!c)return J({ok:false,why:'candidate changed'},409);
  let blindAudio;
  if(Object.hasOwn(b,'blindClip')){
   if(!env.DIAG_KEY||req.headers.get('x-admin-key')!==env.DIAG_KEY)return J({error:'unauthorized'},401);
   const S=JSON.parse(await kvGet(env,'ttsblind')),n=b.blindClip?.n;
   if(!S||S.k!==b.blindClip?.k||!S.s.some(x=>x.c.includes(n)))return J({error:'not found'},404);
   const bin=await kvGet(env,await blindClip(n),'arrayBuffer');if(!bin)return J({error:'not found'},404);
   blindAudio=new Response(bin,{headers:{'content-type':blindMime(bin)}});
  }
  const au=blindAudio|| (c?new Response(c.bin):b.fresh?await tryTts(env,t,v,rt):await clip(req,env,new URL(u.origin+'/api/tts?t='+encodeURIComponent(t)+'&v='+encodeURIComponent(v)+'&r='+rt),true));if(!au.ok)return J({ok:false,why:'audio '+au.status},au.status===409?409:502);
  const buf=new Uint8Array(await au.arrayBuffer());let bin='';for(let i=0;i<buf.length;i+=8192)bin+=String.fromCharCode.apply(null,buf.subarray(i,i+8192));
  const prompt=blindAudio?
   'Listen to this Hebrew clip. Transcribe the actual sounds, in broad Israeli Hebrew IPA, even for mistakes, unfamiliar words, or nonsense. Separate spoken words with spaces. Use ˈ before the stressed syllable of each multisyllabic word. Do not repair pronunciation or guess intended words from context. If unsure, set ipa to null. Separately give your opinion of naturalness: true if natural, false if unnatural, null if unsure. Return JSON only {"ipa":"<IPA>","natural":true}.':b.blind?(v.startsWith('en-')?'Transcribe exactly what is said in this recording, by its sounds, even if a word sounds wrong or makes no sense. Do not correct or guess from context. Reply JSON {"heard":"<transcript>"}':
    'תמלל בדיוק את מה שנשמע בהקלטה, בניקוד מלא, לפי הצלילים בפועל — גם אם יוצאת מילה אחרת ממה שהגיוני או משפט בלי היגיון. אל תתקן ואל תנחש לפי ההקשר: אם נשמע אַחְדוּת כתוב אַחְדוּת, אם נשמע אֲחָדוֹת כתוב אֲחָדוֹת. מספרים כתוב במילים, בדיוק כפי שנאמרו (למשל שְׁלוֹשָׁה או שָׁלוֹשׁ). החזר JSON בלבד: {"heard":"<התמלול בניקוד מלא>"}'):v.startsWith('en-')?('Listen. The speaker should say exactly: "'+want+'". Reply JSON {"heard":"<exact transcript>","ok":true|false,"issues":[{"word":"","heard_as":"","note":""}]} — ok=false if any word is mispronounced, unclear, skipped or added, or the stress is clearly wrong.'):
   ('הקשב להקלטה בעברית. הדובר אמור לומר בדיוק: "'+want+'". החזר JSON בלבד: {"heard":"<תמלול מדויק עם ניקוד מלא של מה שנאמר בפועל>","ok":true|false,"issues":[{"word":"<המילה בטקסט>","heard_as":"<איך נשמעה, בניקוד>","expected":"<ההגייה הנכונה בניקוד>","note":"<הסבר קצר>"}]}. ok=false אם מילה כלשהי נהגתה בתנועות שגויות, בהטעמה שגויה ברורה, דולגה, נוספה או לא ברורה. היה מחמיר — זה משחק לימודי לילד.');
  if(!await geminiSlot(env,b.m||'gemini-2.5-flash',blindAudio?15:20))return geminiQuota();
  const g=await fetch('https://generativelanguage.googleapis.com/v1beta/models/'+(b.m||'gemini-2.5-flash')+':generateContent',{method:'POST',headers:{'content-type':'application/json','x-goog-api-key':env.GEMINI_KEY},
   body:JSON.stringify({contents:[{parts:[{inline_data:{mime_type:blindAudio?blindAudio.headers.get('content-type'):'audio/mp3',data:btoa(bin)}},{text:prompt}]}],generationConfig:{responseMimeType:'application/json',temperature:0}})});
  const gj=await g.json();const txt=((((gj.candidates||[])[0]||{}).content||{}).parts||[]).map(x=>x.text||'').join('');let res=null;try{res=JSON.parse(txt);}catch(e){}
  return new Response(JSON.stringify({ok:g.ok,status:g.status,res,raw:res?undefined:(txt||gj).toString().slice(0,500),err:gj.error&&gj.error.message}),{status:200,headers:JH});}
 if(u.pathname==='/api/tts/nikud'&&req.method==='POST'){/* text only: Gemini vocalizes up to 25 game sentences by their meaning (the intended reading) */
  if(!env.GEMINI_KEY)return new Response('{"ok":false,"why":"no GEMINI_KEY"}',{status:503,headers:JH});
  const b=await req.json();if(b.m&&!GM_OK.has(b.m))return J({error:'model'},400);const L=(Array.isArray(b.texts)?b.texts:[]).slice(0,25).map(x=>String(x).slice(0,400));
  const prompt='אלה משפטים ממשחק לימודי בעברית לילד בכיתה א׳-ב׳ (חשבון, קריאה, סיפורים). נקד כל משפט בניקוד מלא ומדויק לפי המשמעות בהקשר (למשל: 4 עֲשָׂרוֹת ו-7 אֲחָדוֹת, סְפָרוֹת של מספר). אל תשנה אותיות, מילים או סימנים — רק הוסף ניקוד. מספרים בספרות כתוב במילים מנוקדות, כפי שצריך לומר אותם בקול בעברית תקנית (התאמת מין לשם העצם שאחריהם, ו-2 לפני שם עצם = שְׁנֵי/שְׁתֵּי; מספר בודד או בתרגיל — בצורת הספירה: שָׁלוֹשׁ, שְׁתַּיִם). סימני חשבון כתוב במילים (וְעוֹד, פָּחוֹת, כָּפוּל, חֶלְקִי, שָׁוֶה). החזר JSON בלבד: מערך של מחרוזות באותו סדר ובאותו אורך. המשפטים: '+JSON.stringify(L);
  if(!await geminiSlot(env,b.m||'gemini-3-flash-preview',20))return geminiQuota();
  const g=await fetch('https://generativelanguage.googleapis.com/v1beta/models/'+(b.m||'gemini-3-flash-preview')+':generateContent',{method:'POST',headers:{'content-type':'application/json','x-goog-api-key':env.GEMINI_KEY},
   body:JSON.stringify({contents:[{parts:[{text:prompt}]}],generationConfig:{responseMimeType:'application/json',temperature:0}})});
  const gj=await g.json();const txt=((((gj.candidates||[])[0]||{}).content||{}).parts||[]).map(x=>x.text||'').join('');let res=null;try{res=JSON.parse(txt);}catch(e){}
  return new Response(JSON.stringify({ok:g.ok,status:g.status,res,err:gj.error&&gj.error.message}),{status:200,headers:JH});}
 if(u.pathname==='/api/tts/respell'&&req.method==='POST'){/* text only: new respellings for a word Chirp misreads, following the parent's note */
  if(!env.GEMINI_KEY)return new Response('{"ok":false,"why":"no GEMINI_KEY"}',{status:503,headers:JH});
  const b=await req.json();if(b.m&&!GM_OK.has(b.m))return J({error:'model'},400);const q=k=>String(b[k]||'').slice(0,300);
  const prompt='קול הקראה עברי (Google Chirp3) מתעלם כמעט לגמרי מניקוד, ולכן מתקנים הגייה בכתיב חלופי באותיות בלבד (למשל אחדות נקראה אַחְדוּת, והכתיב אחאדות נקרא נכון אֲחָדוֹת). המילה: "'+q('w')+'" במשפט: "'+q('s')+'". ההגייה הרצויה: '+q('want')+'. כתיבים שכבר נוסו: '+JSON.stringify(b.tried||[])+'. כתיבים שנשמעו "חצי נכון": '+JSON.stringify(b.half||[])+'. הערת ההורה שהאזין: "'+q('note')+'". הצע 3 כתיבים חדשים ושונים זה מזה (אותיות עבריות בלבד, מותר מקף), שלא נוסו, לפי ההערה — למשל אמות קריאה (א/ו/י), הכפלת אות, החלפת אות דומה בצליל (ס/ש, כ/ח, ת/ט), או מקף בין הברות כדי להזיז הטעמה. החזר JSON בלבד: מערך של 3 מחרוזות.';
  if(!await geminiSlot(env,b.m||'gemini-3-flash-preview',20))return geminiQuota();
  const g=await fetch('https://generativelanguage.googleapis.com/v1beta/models/'+(b.m||'gemini-3-flash-preview')+':generateContent',{method:'POST',headers:{'content-type':'application/json','x-goog-api-key':env.GEMINI_KEY},
   body:JSON.stringify({contents:[{parts:[{text:prompt}]}],generationConfig:{responseMimeType:'application/json',temperature:0.4}})});
  const gj=await g.json();const txt=((((gj.candidates||[])[0]||{}).content||{}).parts||[]).map(x=>x.text||'').join('');let res=null;try{res=JSON.parse(txt);}catch(e){}
  return new Response(JSON.stringify({ok:g.ok,status:g.status,res,err:gj.error&&gj.error.message}),{status:200,headers:JH});}
 if(u.pathname==='/api/tts/review'){if(req.method==='POST'){const t=await req.text();if(t.length>4e6)return J({error:'too big'},413);await kvPut(env,'ttsreview',t);return new Response('{"ok":true}',{headers:JH});}
  let d=[];try{const x=await kvGet(env,'ttsreview','json');if(Array.isArray(x))d=x.filter(y=>y&&typeof y==='object'&&!y.voiceHealth);}catch(e){}   /* the page shows the stored text as plain text */
  const html=`<!doctype html><html lang="he" dir="rtl"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>בדיקת הגייה</title><style>body{font-family:system-ui,Arial;margin:0;padding:16px;background:#f6f2e8}main{max-width:640px;margin:auto}h1{font-size:22px}.c{background:#fff;border-radius:12px;padding:10px 12px;margin:8px 0;display:flex;gap:10px;align-items:flex-start}.c.bad{border-right:6px solid #e4572e}.c.fix{border-right:6px solid #4fbf63}.c b{display:block;font-size:17px}.c small{color:#666;display:block}button{font-size:18px;border:0;border-radius:10px;background:#3a8fc4;color:#fff;padding:8px 12px;cursor:pointer}.f{margin:8px 0}.f button{background:#888;font-size:14px;padding:6px 10px}.f button.on{background:#333}</style><main><h1>בדיקת הגייה של הקולות</h1><p id="v"></p><p id="s"></p><div class="f"><button class="on" onclick="f('all',this)">הכל</button><button onclick="f('bad',this)">בעייתיים</button><button onclick="f('fix',this)">תוקנו</button><button onclick="f('ok',this)">תקינים</button></div><div id="l"></div></main>
<script>const D=${JSON.stringify(d).replace(/</g,'\\\\u003c')};let a,F='all';const E=s=>(typeof s==='string'||typeof s==='number'?String(s):'').replace(/[&<>"']/g,c=>'&#'+c.charCodeAt(0)+';'),C=x=>['ok','fix','bad'].includes(x.st)?x.st:'';const S=D.filter(x=>x.t);/* #5761 a row without a sentence (the local checker's verdict) is a plain line: not counted, not filtered, nothing to play */document.getElementById('v').innerHTML=D.filter(x=>!x.t).map(x=>E(x.n)).join('<br>');function draw(){const L=S.filter(x=>F==='all'||x.st===F);document.getElementById('s').textContent='נבדקו '+S.length+' · תקינים '+S.filter(x=>x.st==='ok').length+' · תוקנו '+S.filter(x=>x.st==='fix').length+' · בעייתיים '+S.filter(x=>x.st==='bad').length;
document.getElementById('l').innerHTML=L.map((x,i)=>'<div class="c '+C(x)+'"><button onclick="pl('+S.indexOf(x)+')">▶</button><div><b>'+E(x.n)+'</b>'+(x.note?'<small>'+E(x.note)+'</small>':'')+'</div></div>').join('');}
function f(k,b){F=k;document.querySelectorAll('.f button').forEach(x=>x.classList.toggle('on',x===b));draw();}
function pl(i){const x=S[i];if(a)a.pause();a=new Audio('/api/tts?t='+encodeURIComponent(x.t)+'&v='+encodeURIComponent(x.v||'he-IL-Chirp3-HD-Kore')+'&r='+encodeURIComponent(x.r||0.9));a.play();}draw();</script></html>`;
  return new Response(html,{headers:{'content-type':'text/html; charset=utf-8','cache-control':'no-store'}});}
 if(u.pathname==='/api/tts/fix')return fix(req,env);
 if(u.pathname.startsWith('/api/tts/listen'))return listen(req,env,u);
 if(u.pathname==='/api/tts/try'){const t=(u.searchParams.get('t')||'').slice(0,400).trim(),v=u.searchParams.get('v')||GAME_VOICE,rt=Math.min(1.3,Math.max(.7,+u.searchParams.get('r')||GAME_RATE));if(!t||!VOICES.test(v))return J({error:'bad request'},400);return tryTts(env,t,v,rt);}
 if(u.pathname==='/api/tts/pregen')return pregen(req,env);
 if(u.pathname==='/api/tts/move')return move(req,env,u);
 if(u.pathname==='/api/tts/queue')return queue(req,env);
 if(u.pathname==='/api/tts/list')return list(req,env);
 if(u.pathname!=='/api/tts')return J({error:'not found'},404);
 return clip(req,env,u,adm);}
/* #5762 Legacy clips are version 0. New audio is stored under immutable candidate keys.
   Only the publish statement can add a candidate to the public history. The trigger
   consumes that candidate and changes the browser cache version in the same transaction. */
const VOICE_KEEP=30*864e5, CANDIDATE=/^(?:[a-f0-9]{64}\\.)?[a-f0-9-]{36}$/;
const VOICE_BUMP="INSERT INTO meta(k,v) VALUES('ttsver','2') ON CONFLICT(k) DO UPDATE SET v=CAST(MAX(1,CAST(v AS INTEGER))+1 AS TEXT)";
const releaseReady=new WeakSet();
async function releaseInit(env){
 await dbInit(env);
 if(releaseReady.has(env.DB)||!env.DB.exec)return;
 await env.DB.exec(`CREATE TABLE IF NOT EXISTS tts_pending(key TEXT PRIMARY KEY,clip TEXT NOT NULL,at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS tts_discard(clip TEXT PRIMARY KEY,at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS tts_release(version INTEGER PRIMARY KEY AUTOINCREMENT,key TEXT NOT NULL,clip TEXT NOT NULL,at INTEGER NOT NULL,active INTEGER NOT NULL DEFAULT 1,retired INTEGER,purged INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS tts_release_clip ON tts_release(key,active,version);
CREATE INDEX IF NOT EXISTS tts_release_active ON tts_release(active,version);`);
 await env.DB.prepare(`CREATE TRIGGER IF NOT EXISTS tts_candidate_replaced AFTER UPDATE OF clip ON tts_pending BEGIN
  INSERT INTO tts_discard(clip,at) VALUES(OLD.clip,NEW.at);
 END`).run();
 await env.DB.prepare(`CREATE TRIGGER IF NOT EXISTS tts_release_publish AFTER INSERT ON tts_release BEGIN
  DELETE FROM tts_pending WHERE key=NEW.key AND clip=NEW.clip;
  ${VOICE_BUMP};
 END`).run();
 await env.DB.prepare(`CREATE TRIGGER IF NOT EXISTS tts_release_restore AFTER UPDATE OF active ON tts_release
 WHEN OLD.active=1 AND NEW.active=0 BEGIN
  ${VOICE_BUMP};
 END`).run();
 // Preserve a pre-D1 cache version without overwriting a concurrent publication.
 const legacy=await env.SAVES.get('ttsver');
 if(legacy!=null)await env.DB.prepare("INSERT OR IGNORE INTO meta(k,v) VALUES('ttsver',?)").bind(String(legacy)).run();
 releaseReady.add(env.DB);
}
const pendingKey=async(env,key)=>{
 if(!env.DB)return kvGet(env,'ttspending:'+key);
 await releaseInit(env);
 return (await env.DB.prepare('SELECT clip FROM tts_pending WHERE key=?').bind(key).first())?.clip;
};
const publishedKey=async(env,key)=>{
 if(!env.DB)return key;
 await releaseInit(env);
 return (await env.DB.prepare('SELECT clip FROM tts_release WHERE key=? AND active=1 ORDER BY version DESC LIMIT 1').bind(key).first())?.clip||key;
};
async function stageClip(env,key,bin,replace=false,repair=''){
 const id=(repair?repair+'.':'')+crypto.randomUUID(), clip=key+':'+id;
 await kvPut(env,clip,bin);
 if(env.DB){
  await releaseInit(env);
  const conflict=replace?'DO UPDATE SET clip=excluded.clip,at=excluded.at':'DO NOTHING';
  const r=await env.DB.prepare('INSERT INTO tts_pending(key,clip,at) VALUES(?,?,?) ON CONFLICT(key) '+conflict).bind(key,clip,Date.now()).run();
  if(!r.meta.changes)await deleteClip(env,clip);
 }else await kvPut(env,'ttspending:'+key,clip);
 return id;
}
const itemKey=x=>{const [t,v,r]=qItem(x);return ttsKey(v,r,t);};
async function deleteClip(env,clip){
 const db=voiceOf(env,clip);
 if(db)await db.prepare('DELETE FROM tts_audio WHERE key=?').bind(clip).run();
 await env.DB.prepare('DELETE FROM tts_audio WHERE key=?').bind(clip).run();
}
async function pruneVoiceHistory(env){
 await releaseInit(env);
 const cutoff=Date.now()-VOICE_KEEP;
 // Only remove audio that no allowed rollback could reach. Legacy keys remain intact.
 /* #5764 the original of a levelled clip is never removed */
 const old=(await env.DB.prepare(`SELECT version,clip FROM tts_release AS old WHERE purged=0 AND
  (retired<?1 OR (active=1 AND at<?1 AND EXISTS(SELECT 1 FROM tts_release AS newer
    WHERE newer.key=old.key AND newer.active=1 AND newer.version>old.version AND newer.at<?1)
   AND (SELECT n.clip FROM tts_release AS n WHERE n.key=old.key AND n.active=1 AND n.version>old.version ORDER BY n.version LIMIT 1) NOT GLOB '*lv-*'))
  LIMIT 3`).bind(cutoff).all()).results;
 for(const {version,clip} of old){
  await deleteClip(env,clip);
  await env.DB.prepare('UPDATE tts_release SET purged=1 WHERE version=?').bind(version).run();
 }
 const discarded=(await env.DB.prepare('SELECT clip FROM tts_discard WHERE at<? LIMIT 1').bind(cutoff).all()).results;
 for(const {clip} of discarded){
  await deleteClip(env,clip);
  await env.DB.prepare('DELETE FROM tts_discard WHERE clip=?').bind(clip).run();
 }
 return old.length===3||discarded.length===1;
}
async function candidateAudio(env,key,id){
 const clip=await pendingKey(env,key);
 if(!clip||id&&clip!==key+':'+id)return null;
 const bin=await kvGet(env,clip,'arrayBuffer');
 return bin?{bin,id:clip.slice(key.length+1)}:null;
}
async function publishCandidate(env,key,id){
 if(!env.DB)return J({error:'voice release requires D1'},503);
 await releaseInit(env);
 const r=await env.DB.prepare('INSERT INTO tts_release(key,clip,at) SELECT key,clip,? FROM tts_pending WHERE key=? AND clip=?')
  .bind(Date.now(),key,key+':'+id).run();
 return r.meta.changes?J({ok:true}):J({error:'candidate changed'},409);
}
/* #5764 Voice levelling: cf/tools/voicelevel.js (in Actions) trims and levels the recorded clips. Both calls take the voice tools' key only, not the parent's.
   GET = the sentences that need nothing (levelled, also when rolled back since) or wait for approval, as key ids, and the voice store fill in percent.
   POST ?t&v&r&src=<sha256 of the clip it was made from>, body = the levelled MP3: a new release, only while that clip is still the live one and nothing waits
   for approval. The tool checks the audio before it sends it. A levelled clip is named key:[repair.]lv-<id>~<source id>, with an empty source for the original. */
const LEVEL_DAY=2000;
async function level(req,env,u){
 if(!await voiceKey(req,env))return J({error:'unauthorized'},401);
 if(!env.DB)return J({error:'voice release requires D1'},503);
 await releaseInit(env);
 if(req.method==='GET'){
  const ids=async q=>((await env.DB.prepare('SELECT group_concat(substr(key,5,16)) AS ids FROM ('+q+')').first())||{}).ids||'';
  const newest=where=>"SELECT key FROM (SELECT key,clip,MAX(version) FROM tts_release "+where+" GROUP BY key) WHERE clip GLOB '*lv-*'";
  const size=Math.max(...await Promise.all((voiceDbs(env)||[env.DB]).map(dbSize)));
  return J({ok:true,done:await ids(newest('WHERE active=1')+' UNION '+newest('')),waiting:await ids('SELECT key FROM tts_pending'),fill:Math.round(100*size/VOICE_LIMIT)});
 }
 if(req.method!=='POST')return J({error:'method'},405);
 const x=qClean(Object.fromEntries(u.searchParams)),bin=await req.arrayBuffer();
 if(x==null||!bin.byteLength||bin.byteLength>1500000)return J({error:'bad request'},400);
 const key=await itemKey(x);
 if(await pendingKey(env,key))return J({ok:false,why:'awaiting voice approval'},409);
 const live=await publishedKey(env,key),old=await kvGet(env,live,'arrayBuffer');
 const hash=old&&[...new Uint8Array(await crypto.subtle.digest('SHA-256',old))].map(n=>n.toString(16).padStart(2,'0')).join('');
 if(hash!==u.searchParams.get('src'))return J({ok:false,why:'changed'},409);
 if(await storeFull(env,key))return J({ok:false,why:'full'},429);
 const day='voicelevel:'+today();
 if(+((await env.DB.prepare('SELECT v FROM meta WHERE k=?').bind(day).first())||{}).v>=LEVEL_DAY)return J({ok:false,why:'daily'},429);
 const id=live.slice(key.length+1),repair=id.includes('.')?id.slice(0,id.indexOf('.')+1):'';
 const source=id.split('~')[1]??id.slice(repair.length);
 const clip=key+':'+repair+'lv-'+crypto.randomUUID()+'~'+source;
 await kvPut(env,clip,bin);
 const r=await env.DB.prepare('INSERT INTO tts_release(key,clip,at) SELECT ?1,?2,?3 WHERE NOT EXISTS(SELECT 1 FROM tts_pending WHERE key=?1) AND COALESCE((SELECT clip FROM tts_release WHERE key=?1 AND active=1 ORDER BY version DESC LIMIT 1),?1)=?4').bind(key,clip,Date.now(),live).run();
 if(!r.meta.changes){await deleteClip(env,clip);return J({ok:false,why:'changed'},409);}
 await env.DB.prepare('INSERT INTO meta(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=CAST(v AS INTEGER)+1').bind(day,'1').run();
 return J({ok:true});
}
/* GET /api/tts/status reports the current and previous release numbers.
   Parent rollback: POST /api/tts/rollback {version:<release number>}. Version 0
   serves the pre-gate clips. The cache version always advances after a switch. */
async function releaseRoute(req,env,u){
 const path=u.pathname;
 if(path==='/api/tts/candidate'&&(req.method==='GET'||req.method==='HEAD')){
  const x=qClean(Object.fromEntries(u.searchParams));if(x==null)return J({error:'bad request'},400);
  const key=await itemKey(x),c=await candidateAudio(env,key,u.searchParams.get('id'));
  const headers={...AH,'cache-control':'private, no-store'};
  if(c)headers['x-voice-candidate']=c.id;
  if(req.method==='HEAD'){
   const live=await publishedKey(env,key);
   if(live!==key)headers['x-voice-live']=live.slice(key.length+1);
   return new Response(null,{status:c?200:404,headers});
  }
  return c?new Response(c.bin,{headers}):J({error:'no candidate'},404);
 }
 if(req.method!=='POST')return J({error:'method'},405);
 let b;try{b=await req.json();}catch(e){return J({error:'bad json'},400);}
 if(path==='/api/tts/publish'){
  const x=qClean(b);
  if(x==null||!CANDIDATE.test(b.candidate||'')||!['pass','parent'].includes(b.verdict))return J({error:'bad request'},400);
  if(b.verdict==='parent'&&!await evAuth(req,u,env,1))return J({error:'unauthorized'},401);
  return publishCandidate(env,await itemKey(x),b.candidate);
 }
 if(!await evAuth(req,u,env,1))return J({error:'unauthorized'},401);
 if(!Number.isSafeInteger(b?.version)||b.version<0)return J({error:'bad version'},400);
 if(!env.DB)return J({error:'voice release requires D1'},503);
 await releaseInit(env);
 // The first active release after the target is when that version stopped being live.
 // Mark the whole newer branch inactive in one statement, so later releases cannot revive it.
 const now=Date.now();
 const r=await env.DB.prepare(`WITH boundary AS MATERIALIZED (SELECT at FROM tts_release WHERE active=1 AND version>?1 ORDER BY version LIMIT 1)
  UPDATE tts_release SET active=0,retired=?3 WHERE active=1 AND version>?1
  AND (?1=0 OR EXISTS(SELECT 1 FROM tts_release WHERE version=?1 AND active=1))
  AND (SELECT at FROM boundary)>=?2`)
  .bind(b.version,now-VOICE_KEEP,now).run();
 return r.meta.changes?J({ok:true,release:b.version,ver:await ttsVer(env)}):J({error:'version unavailable'},409);
}
const waitingClip=()=>J({ok:false,why:'awaiting voice approval'},409);
/* one clip: a stored one is open to everyone. A new one costs voice characters: without the key all callers together get TTS_OPEN_DAY characters a day
   (the game's own new sentences fit in it), so nobody can use up the month's voice from outside; after that 429, the game's backup voice speaks.
   A clip counts as TTS_OPEN_MIN characters at least: 1,000 clips a day at most, a fifth of dayBudget, so very short ones cannot use up the day's clips either */
/* #5762 a sentence with no clip yet (it may hold the parent's own words) is stored and played at once; its text is kept nowhere.
   #6806 while Gemini is paused nothing checks and publishes a waiting recording by itself, so a sentence with no live clip plays it (still waiting for review,
   never cached by HTTP); a replacement of a live clip waits for the parent. 409 (the device voice speaks) only when the waiting recording is gone. */
const TTS_OPEN_DAY=25000,TTS_OPEN_MIN=25;
async function clip(req,env,u,adm){
 const x=qClean(Object.fromEntries(u.searchParams));
 if(x==null)return J({error:'bad request'},400);
 const [text,voice,rate]=qItem(x),key=await itemKey(x);
 const hit=await kvGet(env,await publishedKey(env,key),'arrayBuffer');if(hit)return new Response(req.method==='HEAD'?null:hit,{headers:AH});
 if(req.method==='HEAD'||req.headers.get('x-cache-only'))return J({ok:false,why:'not published'},404);
 if(req.headers.get('x-walk'))return noClip('walk');
 if(await pendingKey(env,key)){const w=await candidateAudio(env,key);return w?new Response(w.bin,{headers:{...AH,'cache-control':'no-store'}}):waitingClip();}
 if(await storeFull(env,key))return noClip('full');
 const du=await dayUsed(env);if(du>=dayBudget(env))return overBudget();
 if(!adm){const a=await ttsAdd(env,'ttsopen:'+new Date().toISOString().slice(0,10),Math.max(TTS_OPEN_MIN,text.length),TTS_OPEN_DAY);if(a==='cap')return overBudget();if(a!=='ok')return synthFail({length:0,status:503,why:'counter'});}
 const bin=await synth(env,voice,rate,text);if(!bin.length)return synthFail(bin);
 await kvPut(env,key,bin);
 await dayPut(env,du+1);
 return new Response(bin,{headers:AH});}
const AH={'content-type':'audio/mpeg','cache-control':'public, max-age=31536000, immutable'};/* fixed audio reaches devices through &k=ver (see /api/tts/status) */
const ttsVer=async env=>+(await kvGet(env,'ttsver'))||1;
/* #3870 Google bills by calendar month in Pacific time (not UTC): 1 Jan 00:00 in Los Angeles is 08:00 UTC */
const monthKey=()=>{const p=new Intl.DateTimeFormat('en-US',{timeZone:'America/Los_Angeles',year:'numeric',month:'2-digit'}).formatToParts(new Date());return 'ttsuse:'+p.find(x=>x.type==='year').value+'-'+p.find(x=>x.type==='month').value;};
/* #3870 add n (negative = give back) to the month counter in ONE statement, only if the total stays within TTS_STOP and the stored value is a number:
   D1 runs a statement alone, so two calls at once can never both pass the cap. -> 'ok' | 'cap' (over, or a counter that is not a number) | 'counter' (cannot read or write: fail closed).
   Without a D1 binding the counter is refused ('counter') unless env.TTS_COUNTER==='kv' (tests only: Workers KV cannot add atomically; one isolate at a time here). */
let rsvQ=Promise.resolve();
async function ttsAdd(env,k,n,lim=TTS_STOP){try{
  if(env.DB){await dbInit(env);
   const r=await env.DB.prepare("INSERT INTO meta(k,v) VALUES(?1,?2) ON CONFLICT(k) DO UPDATE SET v=CAST(CAST(v AS INTEGER)+CAST(?2 AS INTEGER) AS TEXT) WHERE v GLOB '[0-9]*' AND CAST(v AS INTEGER)+CAST(?2 AS INTEGER)<=?3").bind(k,String(n),lim).run();
   return r&&r.meta&&r.meta.changes>0?'ok':'cap';}
  if(env.TTS_COUNTER!=='kv')return 'counter';
  const p=rsvQ.then(async()=>{const raw=await kvGet(env,k);if(raw!=null&&!/^[0-9]+$/.test(String(raw)))return 'cap';const u=+raw||0;if(u+n>lim)return 'cap';await kvPut(env,k,String(u+n),{expirationTtl:60*60*24*62});return 'ok';});
  rsvQ=p.catch(()=>{});return await p;
 }catch(e){return 'counter';}}
const ttsUsed=async env=>{const v=await kvGet(env,monthKey());return /^[0-9]+$/.test(String(v))?+v:0;};
const synthFail=b=>J({ok:false,why:b.why||'google '+b.status},b.why?b.status:502);
/* Daily KV write budget (Workers KV free tier: ~1000 writes a day, shared with the family save). Voice (TTS) writes stop at
   TTS_DAY_BUDGET (env, default 600 new sentences a day; 5000 with D1, #610); the family save (api) never looks at it. State: one KV key 'ttsday:YYYY-MM-DD',
   written once per batch (pregen, queue) and at most every 5th single sentence. When it is used up /api/tts answers 429
   and the game plays the browser voice for audio that is not made yet. */
/* #610 with D1 bound (#71: 100k writes a day) the KV limit is gone: 5000 a day, so the backlog of new sentences is made in a day or two
   (600 left most sentences unmade for weeks: the game got 429 and stayed silent) */
const dayBudget=env=>+env.TTS_DAY_BUDGET||(env.DB?5000:600);
/* #36: the background (queue, pregen) stops this many before the budget, so a sentence the game meets is still made (a tenth, at least 100) */
const bgBudget=env=>{const b=dayBudget(env);return b-Math.max(100,Math.round(b/10));};
const dayKey=()=>'ttsday:'+new Date().toISOString().slice(0,10);
const dayUsed=async env=>+(await kvGet(env,dayKey()))||0;
const dayPut=(env,n)=>kvPut(env,dayKey(),String(n),{expirationTtl:172800});
const overBudget=()=>J({ok:false,error:'daily voice budget used, retry tomorrow',why:'daily budget'},429);
const ttsKey=async(voice,rate,text)=>'tts:'+await sha(voice+'|'+rate.toFixed(2)+'|'+text);
/* Pronunciation dictionary for the Hebrew voices: KV 'ttsfixw' = {plainWord: vocalized or respelled}, exact whole words only
   (a word = a run of Hebrew letters/nikud; prefixed forms like ועשרות are their own entries). Kept in isolate memory for 5 minutes. */
let fxW=null,fxAt=0;const FX_TTL=300000;
async function fixWords(env,fresh){if(fresh||!fxW||Date.now()-fxAt>FX_TTL){let w=null;try{w=JSON.parse(await kvGet(env,'ttsfixw'));}catch(e){}fxW=w&&typeof w==='object'?w:{};fxAt=Date.now();}return fxW;}
const fxApply=(text,W)=>text.replace(/[\\u0590-\\u05BD\\u05BF-\\u05FF]+/g,x=>{
 const w=x.replace(/[֑-ׇ]/g,'');return Object.prototype.hasOwnProperty.call(W,w)?W[w]??x:x;
});
async function fixText(env,text,only){return fxApply(text,{...await fixWords(env),...only});}
const FX_KEY=/^[\\u05D0-\\u05EA]{1,30}$/,FX_VAL=/^[\\u0591-\\u05F4'\\- ]{1,60}$/;
function fxMap(o){if(o==null)return {};if(typeof o!=='object'||Array.isArray(o))return null;const m={};
 for(const k in o){const v=o[k];if(!FX_KEY.test(k)||(v!==null&&(typeof v!=='string'||!FX_VAL.test(v))))return null;m[k]=v;}return m;}
/* POST /api/tts/fix {t,v?,r?,words:{plain:fixed|null},only?:{plain:fixed}}: words are merged into the dictionary (null removes one;
   one write, only if it changed), "only" applies to this sentence alone. The replacement needs review before the game's URL changes.
   A repair id deduplicates a chosen reading on retry. It only replaces a recorded clip.
   GET gives the dictionary. A replacement needs room for both versions. */
async function fix(req,env){if(req.method==='GET')return J(await fixWords(env,true));
 if(req.method!=='POST')return J({error:'method'},405);
 let b;try{b=await req.json();}catch(e){return J({error:'bad json'},400);}
 const t=String(b&&b.t||'').slice(0,400).trim(),v=b.v||GAME_VOICE,rate=Math.min(1.3,Math.max(.7,+b.r||GAME_RATE));
 const words=fxMap(b.words),only=fxMap(b.only);
 if(!t||!VOICES.test(v)||!words||!only)return J({error:'bad request'},400);
 const repair=b.repair||'',key=await ttsKey(v,rate,t);
 if(typeof repair!=='string'||repair&&!/^[a-f0-9]{64}$/.test(repair))return J({error:'bad repair id'},400);
 if(repair){
  const prefix=key+':'+repair+'.';
  const live=await publishedKey(env,key),pending=await pendingKey(env,key);
  const prior=[pending,live].find(clip=>clip?.startsWith(prefix));
  if(prior)return J({ok:true,reused:true,candidate:prior.slice(key.length+1)});
  if(!pending&&!await kvGet(env,live,'arrayBuffer'))return J({ok:false,why:'no recording'},404);
 }
 const du=await dayUsed(env);if(du>=dayBudget(env))return overBudget();
 const W={...await fixWords(env,true)};let changed=false;
 for(const k in words){if(words[k]===null){if(k in W){delete W[k];changed=true;}}else if(W[k]!==words[k]){W[k]=words[k];changed=true;}}
 const overrides={...words,...only};
 const sent=v.startsWith('he-')?await fixText(env,heNum(noEmoji(t)),overrides):noEmoji(t);
 if(await storeFull(env,key))return noClip('full');
 const bin=await synth(env,v,rate,t,overrides);if(!bin.length)return synthFail(bin);
 if(changed){await kvPut(env,'ttsfixw',JSON.stringify(W));fxW=W;fxAt=Date.now();}
 const candidate=await stageClip(env,key,bin,true,repair);await dayPut(env,du+1);
 return J({ok:true,sent,changed,candidate,words:Object.keys(W).length});}
/* a sentence made fresh (with the dictionary) and NOT stored: variants to choose from, checks of a respelling */
async function tryTts(env,t,v,rt){
 const bin=await synth(env,v,rt,t);if(!bin.length)return synthFail(bin);
 return new Response(bin,{headers:{'content-type':'audio/mpeg','cache-control':'public, max-age=86400'}});}
/* #5759, #6447 The public test link carries only its test key. The clip map,
   model ratings and existing marks are private to the parent-key route. */
const blindClip=async n=>'tts:'+await sha('blind|'+n);
const blindMime=a=>String.fromCharCode(...new Uint8Array(a).subarray(0,4))==='RIFF'?'audio/wav':'audio/mpeg';
const blindObjectionMs=48*60*60*1000;
const blindMap=(s,map)=>{
 if(!map||typeof map!=='object'||Array.isArray(map))return false;
 const clips=s.flatMap(x=>x.c);
 return new Set(clips).size===clips.length&&Object.keys(map).length===clips.length&&
  clips.every(n=>Object.hasOwn(map,n)&&typeof map[n]==='string'&&/^[a-z-]{1,32}$/.test(map[n]));
};
async function blind(req,env,u,p){
 const post=req.method==='POST',n=+(u.searchParams.get('n')||NaN),okN=x=>Number.isInteger(x)&&x>=0&&x<1000;
 const bad=()=>J({error:'bad request'},400),missing=()=>J({error:'not found'},404);
 const get=async k=>{try{return JSON.parse(await kvGet(env,k));}catch(e){return null;}};
 const put=(k,b)=>kvPut(env,k,JSON.stringify(b));
 const S=await get('ttsblind');
 if(['/results','/set','/map','/controls','/notified'].includes(p)||(post&&['/clip','/result'].includes(p))){
  if(!env.DIAG_KEY||(await sha(req.headers.get('x-admin-key')||''))!==(await sha(env.DIAG_KEY)))return J({error:'unauthorized'},401);
  if(p==='/clip'){
   const b=await req.arrayBuffer();if(!okN(n)||!b.byteLength||b.byteLength>1500000)return bad();
   if(S?.s.some(x=>x.c.includes(n)))return J({error:'active clip'},409);
   const k=await blindClip(n);if(await storeFull(env,k))return noClip('full');await kvPut(env,k,b);return J({ok:true});
  }
  if(p==='/set'){
   let b;try{b=await req.json();}catch(e){return bad();}
   if(!post||!b||!/^[a-f0-9]{32}$/.test(b.k)||!Array.isArray(b.s)||!b.s.length||b.s.length>60||
      !b.s.every(x=>x&&typeof x.t==='string'&&x.t.length<=400&&Array.isArray(x.c)&&x.c.length<=12&&x.c.every(okN))||
      (b.map!==undefined&&!blindMap(b.s,b.map)))return bad();
   if(b.k===S?.k||b.s.some(x=>x.c.some(n=>S?.s.some(y=>y.c.includes(n)))))return J({error:'active test'},409);
   await put('ttsblind',{k:b.k,s:b.s.map(x=>({t:x.t,c:x.c})),map:b.map});return J({ok:true});
  }
  if(!S)return missing();
  const slot='ttsblind:result:'+S.k, result=await get(slot);
  if(p==='/results'&&!post){
   const marks=await Promise.all(S.s.map((x,i)=>get('ttsblind:'+i)));
   const byClip=new Map(marks.filter(x=>x&&x.k===S.k).flatMap(m=>m.c.map(c=>[c.n,{...c,none:!!m.none,note:m.note||''}])));
   const current=result&&{...result,ratings:result.ratings.map(r=>({...r,parent:byClip.get(r.n)||null}))};
   const notified=await get('ttsblind:notified:'+S.k),objected=!!await get('ttsblind:objected:'+S.k);
   return J({...S,controls:await get('ttsblind:controls:'+S.k),result:current,notified,objected,
    ready:!!(result&&result.id!=='neither'&&notified&&Date.now()-notified>=blindObjectionMs&&!objected),
    marks:marks.filter(x=>x&&x.k===S.k)});
  }
  let b;try{b=await req.json();}catch(e){return bad();}
  if(!post||b?.k!==S.k)return bad();
  if(p==='/map'){
   if(!blindMap(S.s,b.map))return bad();
   if(S.map)return J({error:'map already installed'},409);
   await put('ttsblind',{...S,map:b.map});return J({ok:true});
  }
  if(p==='/controls'){
   const c=b.controls;
   if(!Array.isArray(c)||c.length<10||c.length>80||new Set(c.map(x=>x?.n)).size!==c.length||
      !c.every(x=>S.s.some(y=>y.c.includes(x?.n))&&['ipa','wrong'].every(k=>typeof x[k]==='string'&&x[k].length>0&&x[k].length<=500)))return bad();
   if(result||await get('ttsblind:controls:'+S.k))return J({error:'controls already fixed'},409);
   await put('ttsblind:controls:'+S.k,c);return J({ok:true});
  }
  if(p==='/result'){
   if(result)return J({error:'result already recorded'},409);
   const r=b.result,clips=S.s.flatMap(x=>x.c);
   if(!S.map||clips.length!==80||!r||!Array.isArray(r.ratings)||r.ratings.length!==80||
      new Set(r.ratings.map(x=>x?.n)).size!==80||!r.ratings.every(x=>clips.includes(x?.n)&&['good','bad','unknown'].includes(x.status))||
      !Array.isArray(r.samples)||r.samples.length<2||r.samples.length>3||new Set(r.samples).size!==r.samples.length||
      !r.samples.every(n=>clips.includes(n)))return bad();
   const eligible=id=>{const group=r.ratings.filter(x=>S.map[x.n]===id);return group.length===40&&group.every(x=>x.status==='good');};
   if(r.id!==(['google-plain','google-nikud'].find(eligible)||'neither'))return bad();
   await put(slot,r);return J({ok:true});
  }
  if(p==='/notified'){
   if(!result)return missing();
   const key='ttsblind:notified:'+S.k;
   if(!await get(key))await put(key,Date.now());
   return J({ok:true});
  }
  return bad();
 }
 let b=null;
 if(post){try{b=await req.json();}catch(e){return bad();}if(!b)return bad();}
 if(!S||(post?b.k:u.searchParams.get('k'))!==S.k)return missing();
 if(p===''&&!post)return J({s:S.s,model:S.s.length===40&&S.s.every(x=>x.c.length===2)||undefined});
 if(p==='/clip'&&!post){
  const a=S.s.some(x=>x.c.includes(n))?await kvGet(env,await blindClip(n),'arrayBuffer'):null;
  if(!a)return missing();
  return new Response(a,{headers:{'content-type':blindMime(a),'cache-control':'private, max-age=86400'}});
 }
 if(p==='/result'&&!post){
  const result=await get('ttsblind:result:'+S.k);if(!result)return J({pending:true},202);
  const label={'google-plain':'אותיות ללא ניקוד','google-nikud':'ניקוד',neither:'אף אפשרות לא מתאימה'}[result.id];
  return J({label,samples:result.samples,unknown:result.ratings.filter(x=>x.status==='unknown').length,objected:!!await get('ttsblind:objected:'+S.k)});
 }
 if(p==='/object'&&post){
  if(!await get('ttsblind:result:'+S.k))return missing();
  await put('ttsblind:objected:'+S.k,true);return J({ok:true});
 }
 if(p==='/mark'&&post){
  const x=S.s[b.i],c=b.c,w=x?x.t.split(' ').length:0;
  if(!Number.isInteger(b.i)||!x||!Array.isArray(c)||c.length!==x.c.length||
     !c.every((y,j)=>y&&y.n===x.c[j]&&Array.isArray(y.w)&&y.w.length<=w&&y.w.every(q=>Number.isInteger(q)&&q>=0&&q<w))||
     !(b.best===null||x.c.includes(b.best))||(b.none!==undefined&&typeof b.none!=='boolean')||(b.none&&b.best!==null)||
     (b.note!==undefined&&(typeof b.note!=='string'||b.note.length>400)))return bad();
  await put('ttsblind:'+b.i,{k:S.k,i:b.i,c:c.map(y=>({n:y.n,w:y.w})),best:b.best,none:!!b.none,note:b.note||''});return J({ok:true});
 }
 return missing();
}
/* #6052, #6418: show parent-key instructions on the listening and review pages when access is denied. */
const ttsKeyPage=(req,u,r)=>r.status!==401||req.method!=='GET'||!['/api/tts/listen','/api/tts/review'].includes(u.pathname)?r:
 new Response('<!doctype html><html lang="he" dir="rtl"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>האזנה לקול</title><body style="font:21px system-ui,Arial;background:#f6f2e8;color:#222;text-align:center;padding:40px 16px">כדי לפתוח את הדף, מוסיפים בסוף הכתובת <bdi dir="ltr">?key=</bdi> ואחריו את מפתח ההורה.</body></html>',{status:401,headers:{'content-type':'text/html; charset=utf-8','cache-control':'no-store'}});
/* /api/tts/listen: the parent's page. 'ttslisten' = {choose:[{w,s,vars}],sample:[{t,v,r}],sid} (voicecheck.js posts it),
   'ttsvote' = {word: chosen spelling ('' = none is right)}, 'ttsmarks' = [{t,v,r,ok,w:[words],at}] (sent in batches of 5) */
async function listen(req,env,u){const p=u.pathname;if(p.startsWith('/api/tts/listen/blind'))return blind(req,env,u,p.slice(21));
 const get=async k=>{try{return JSON.parse(await kvGet(env,k));}catch(e){return null;}};
 if(p==='/api/tts/listen')return new Response(LISTEN,{headers:{'content-type':'text/html; charset=utf-8','cache-control':'no-store'}});
 if(p==='/api/tts/listen/data'){const q=await get('ttslisten')||{};return J({choose:q.choose||[],sample:q.sample||[],sid:q.sid||'',votes:await get('ttsvote')||{},marks:u.searchParams.has('marks')?(await get('ttsmarks')||[]):undefined});}
 if(req.method!=='POST')return J({error:'method'},405);
 let b;try{b=JSON.parse(await req.text());}catch(e){return J({error:'bad json'},400);}
 if(p==='/api/tts/listen/q'){if(!b||!Array.isArray(b.choose)||!Array.isArray(b.sample))return J({error:'bad request'},400);
  const votes=await get('ttsvote')||{}, answered=[], open=[];
  for(const x of b.choose){if(!x||typeof (x.id||x.w)!=='string')continue;
   (Object.prototype.hasOwnProperty.call(votes,x.id||x.w)?answered:open).push(x);}
  await kvPut(env,'ttslisten',JSON.stringify({choose:[...open.slice(0,200),...answered],sample:b.sample.slice(0,300),sid:String(Date.now())}));return J({ok:true});}
 if(p==='/api/tts/listen/vote'){const w=String(b&&b.w||''),v=b&&b.v;if(!/^[\u05D0-\u05EA]{1,30}(#[0-9]{1,3})?$/.test(w)||typeof v!=='string'||(v&&!FX_VAL.test(v)))return J({error:'bad request'},400);
  const half=(Array.isArray(b.half)?b.half:[]).filter(x=>typeof x==='string'&&FX_VAL.test(x)).slice(0,5),note=String(b.note||'').slice(0,300);
  const V=await get('ttsvote')||{};V[w]={v,half,note,at:Date.now()};await kvPut(env,'ttsvote',JSON.stringify(V));return J({ok:true});}
 if(p==='/api/tts/listen/marks'){if(!Array.isArray(b)||b.length>50)return J({error:'bad request'},400);const M=await get('ttsmarks')||[];
  for(const x of b)if(x&&typeof x.t==='string')M.push({t:x.t.slice(0,400),v:VOICES.test(x.v||'')?x.v:GAME_VOICE,r:+x.r||GAME_RATE,ok:!!x.ok,w:(Array.isArray(x.w)?x.w:[]).slice(0,10).map(w=>String(w).slice(0,30)),note:String(x.note||'').slice(0,300),at:Date.now()});
  if(M.length>3000)M.splice(0,M.length-3000);await kvPut(env,'ttsmarks',JSON.stringify(M));return J({ok:true});}
 return J({error:'not found'},404);}
/* what the voice must not read aloud: emoji and pictographs (with their variation selectors, joiners, keycaps, flags) and ✓ ✗ */
const noEmoji=t=>{const c=t.replace(/\\s*[\\u2190-\\u21FF]\\s*/g,', ').replace(/[\\p{Extended_Pictographic}\\p{Regional_Indicator}\\p{Emoji_Modifier}\\u{E0020}-\\u{E007F}\\u200D\\uFE0E\\uFE0F\\u20E3\\u2713\\u2717\\u2714\\u2718]/gu,'').replace(/[ ]{2,}/g,' ').trim();return c||t;};
async function synth(env,voice,rate,text,only){text=noEmoji(text);if(voice.startsWith('he-'))text=await fixText(env,heNum(text),only);
 if(!text.length)return {length:0,status:400};
 const mk=monthKey(),rs=text.length>TTS_STOP?'cap':await ttsAdd(env,mk,text.length);/* #3870 reserve what is sent, then call (the only Google call in this worker) */
 if(rs==='cap')return {length:0,status:429,why:'monthly cap'};if(rs!=='ok')return {length:0,status:503,why:'counter'};
 let r=null;try{r=await fetch('https://texttospeech.googleapis.com/v1beta1/text:synthesize',{method:'POST',headers:{'content-type':'application/json','x-goog-api-key':env.GOOGLE_TTS_KEY},
   body:JSON.stringify({input:{text},voice:{languageCode:voice.slice(0,5),name:voice},audioConfig:{audioEncoding:'MP3_64_KBPS',speakingRate:rate}})});}catch(e){}/* #5764 MP3 64 kbps mono (v1beta1 only) */
 if(!r||!r.ok){if(r&&r.status>=400&&r.status<500)await ttsAdd(env,mk,-text.length);return {length:0,status:r?r.status:502};}/* give the characters back only on a 4xx (Google surely did not bill); a throw, timeout or 5xx may have been billed: keep it counted */
 let s='';try{s=atob((await r.json()).audioContent||'');}catch(e){}if(!s)return {length:0,status:204};/* #6123 an answer with no audio is a failure like any other */const bin=new Uint8Array(s.length);for(let i=0;i<s.length;i++)bin[i]=s.charCodeAt(i);return bin;}
/* Create game sentences in advance: POST {texts:[...]} up to 15, each a text (game voice) or {t,v,r} (e.g. the English voice); existing recordings are skipped. New recordings are staged for review. */
async function pregen(req,env){if(req.method!=='POST')return new Response('{"error":"method"}',{status:405,headers:JH});
 let L;try{L=(await req.json()).texts;if(!Array.isArray(L)||L.length>15||L.some(t=>typeof t!=='string'&&!(t&&typeof t==='object'&&typeof t.t==='string')))throw 0;}catch(e){return new Response('{"error":"bad request"}',{status:400,headers:JH});}
 const out=[];const du=await dayUsed(env);let made=0;
 for(const x of L){const c=qClean(x);if(c==null){out.push(typeof x==='string'||!x.t.trim()?'empty':'bad voice');continue;}const i=qItem(c),text=i[0],voice=i[1],rate=+i[2];
  const key=await ttsKey(voice,rate,text);
  if(await pendingKey(env,key)){out.push('pending');continue;}
  if(await kvGet(env,await publishedKey(env,key),'arrayBuffer')){out.push('hit');continue;}
  if(await storeFull(env,key)){out.push('full');continue;}
  if(du+made>=bgBudget(env)){out.push('budget');continue;}
  const bin=await synth(env,voice,rate,text);if(!bin.length){out.push(bin.why?(bin.why==='monthly cap'?'cap':'counter'):'google '+bin.status);if(!bin.why&&bin.status>=500)break;continue;}/* #4077 a Google 5xx (or a throw = 502) stays counted: stop the batch, no later text is sent or listed */
  await stageClip(env,key,bin);made++;out.push('staged');}
 if(made)await dayPut(env,du+made);
 return new Response(JSON.stringify({ok:true,res:out,used:await ttsUsed(env),cap:TTS_CAP}),{headers:JH});}
const J=(o,s)=>new Response(JSON.stringify(o),{status:s||200,headers:JH});
/* no new clip (a walk, or a full store): 429, the game uses the browser voice */
const noClip=why=>new Response('{"ok":false,"why":"'+(why==='walk'?'walk':'voice store full')+'"}',{status:429,headers:{...JH,'x-voice':why}});
/* #6052 next: the first clip that still waits in the game database (the move goes in key order; one row read), null = nothing more can move */
async function sizes(env){const v=voiceDbs(env)||[];let next;if(v.length){await dbInit(env);next=((await env.DB.prepare('SELECT key FROM tts_audio ORDER BY key LIMIT 1').first())||{key:null}).key;}
 return {main:await dbSize(env.DB),voice:await Promise.all(v.map(dbSize)),limit:VOICE_LIMIT,next};}
/* #5789 POST /api/tts/move?after=<key>: a few clips of the game database are copied to their voice database, the copy is read back, and only a matching one
   is removed from the game database (a copy that differs is removed from the voice database instead). A newer clip already there (made after the change)
   is kept and replaces the old one, as a new recording always did. Only tts_audio. ?left=1 also counts the clips left: it reads every row, so the caller asks once, not on every call, and at the daily limit it is not counted. Small batches: D1 allows 50 queries a call and the free plan
   10 ms CPU; MOVE_DAY a day, the 100k row writes a day are shared with the saves. Caller: ci/deploy_ci.py voicemove. */
const MOVE_N=8,MOVE_DAY=4000;
const sameBytes=(a,b)=>{const x=new Uint8Array(a),y=new Uint8Array(b);return x.length===y.length&&x.every((n,i)=>n===y[i]);};
async function move(req,env,u){if(req.method!=='POST')return J({error:'method'},405);
 const v=voiceDbs(env);if(!v)return J({ok:false,why:'no voice databases'});
 await dbInit(env);for(const d of v)await voiceInit(d);
 const day='voicemove:'+today(),used=+((await env.DB.prepare('SELECT v FROM meta WHERE k=?').bind(day).first())||{}).v||0;
 const left=async()=>u.searchParams.has('left')?{left:(await env.DB.prepare('SELECT COUNT(*) AS n FROM tts_audio').first()).n}:{};
 const n=Math.min(MOVE_N,Math.max(1,+u.searchParams.get('n')||MOVE_N),MOVE_DAY-used);
 if(n<=0)return J({ok:true,moved:0,bad:0,more:false,why:'daily'});
 const rows=(await env.DB.prepare('SELECT key,bin,created FROM tts_audio WHERE key>? ORDER BY key LIMIT ?').bind(u.searchParams.get('after')||'',n).all()).results;
 let moved=0,bad=0;
 for(const r of rows){if(r.bin==null){bad++;continue;}
  const to=voiceOf(env,r.key),src=toAB(r.bin);
  await to.prepare('INSERT INTO tts_audio(key,bin,created) VALUES(?,?,?) ON CONFLICT(key) DO UPDATE SET bin=excluded.bin,created=excluded.created WHERE COALESCE(excluded.created,0)>=COALESCE(tts_audio.created,0)').bind(r.key,src,r.created).run();
  const c=await to.prepare('SELECT bin,created FROM tts_audio WHERE key=?').bind(r.key).first();
  if(c&&c.bin!=null&&(c.created>r.created||sameBytes(toAB(c.bin),src))){await env.DB.prepare('DELETE FROM tts_audio WHERE key=?').bind(r.key).run();moved++;}
  else{bad++;await to.prepare('DELETE FROM tts_audio WHERE key=? AND created IS ?').bind(r.key,r.created).run();}}
 if(rows.length)await env.DB.prepare('INSERT INTO meta(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=CAST(CAST(v AS INTEGER)+CAST(excluded.v AS INTEGER) AS TEXT)').bind(day,String(rows.length)).run();
 const more=rows.length===n||await pruneVoiceHistory(env);
 return J({ok:true,moved,bad,last:rows.length?rows[rows.length-1].key:'',more,...await left()});}
/* #36 voice stats: the game counts every spoken sentence per day by voice (google / claude / browser) and records each use of the
   browser voice with its reason; it POSTs them in one batch (a beacon, text/plain, also from the Claude artifact) about once a minute.
   Kept per day in 'vstat:YYYY-MM-DD' = {n:{google,claude,browser},r:{reason:n},ev:[last 50]}. GET = the parent's page, ?json = data. */
const VS_WHY=/^(status-failed|artifact-host|no-site|timeout|audio-error|no-audio|blocked|direct-call|voice-approval)$/,VS_DAY=/^\\d{4}-\\d\\d-\\d\\d$/,VS_HOW=['google','claude','browser'];
const esc=x=>String(x).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'})[c]);
async function vstats(req,env,u){const bad=()=>J({error:'bad request'},400);
 if(req.method==='POST'){const og=req.headers.get('origin')||'';if(og&&og!=='null'&&!/^https?:\\/\\/([^\\/]+\\.)?(claude\\.ai|claudeusercontent\\.com|oren-game\\.pages\\.dev)(:\\d+)?$/.test(og)&&og!==u.origin&&!/^https?:\\/\\/(localhost|127\\.0\\.0\\.1)(:\\d+)?$/.test(og))return J({error:'origin'},403);const t=await req.text();if(t.length>30000)return J({error:'too big'},413);let o;
  try{o=JSON.parse(t);if(!o||!o.days||typeof o.days!=='object'||Array.isArray(o.days)||Object.keys(o.days).length>3||(o.ev!=null&&(!Array.isArray(o.ev)||o.ev.length>100)))throw 0;}catch(e){return bad();}
  const near=d=>Math.abs(Date.now()-Date.parse(d))<15*864e5;/* #5772 a day outside the two weeks the page shows is dropped, not stored */
  const add={},day=d=>add[d]=add[d]||{n:{google:0,claude:0,browser:0},r:{},ev:[]};
  for(const [d,c] of Object.entries(o.days)){if(!VS_DAY.test(d)||!c||typeof c!=='object')return bad();if(!near(d))continue;const x=day(d);
   for(const k of VS_HOW){const v=c[k]==null?0:+c[k];if(!Number.isInteger(v)||v<0||v>5000)return bad();x.n[k]+=v;}}
  for(const e of o.ev||[]){if(!e||!VS_DAY.test(String(e.d))||!VS_WHY.test(String(e.r)))return bad();if(!near(e.d))continue;const x=day(e.d);x.r[e.r]=(x.r[e.r]|0)+1;
   x.ev.push({at:Date.now(),r:e.r,k:String(e.k||'').slice(0,60),ms:+e.ms|0,h:String(e.h||'').slice(0,60),l:e.l==='en'?'en':'he'});}
  for(const [d,x] of Object.entries(add)){const k='vstat:'+d;let s=null;try{s=JSON.parse(await kvGet(env,k));}catch(e){}if(!s||!s.n)s={n:{google:0,claude:0,browser:0},r:{},ev:[]};
   for(const h of VS_HOW)s.n[h]=(s.n[h]|0)+x.n[h];for(const [r,n] of Object.entries(x.r))s.r[r]=(s.r[r]|0)+n;s.ev=s.ev.concat(x.ev).slice(-50);
   await kvPut(env,k,JSON.stringify(s),{expirationTtl:90*86400});}
  return new Response('{"ok":true}',{headers:{...JH,'access-control-allow-origin':'*'}});}
 if(req.method!=='GET')return J({error:'method'},405);
 const L=[];for(let i=-1;i<14;i++){const d=new Date(Date.now()-i*864e5).toISOString().slice(0,10);let s=null;try{s=JSON.parse(await kvGet(env,'vstat:'+d));}catch(e){}
  if(!s||!s.n)continue;const total=VS_HOW.reduce((a,h)=>a+(s.n[h]|0),0);L.push({d,total,browserPct:total?Math.round(1000*(s.n.browser|0)/total)/10:0,...s});}
 if(u.searchParams.has('json'))return J(L);
 const rows=L.map(x=>'<tr><td>'+x.d+'</td><td><b>'+x.browserPct+'%%</b></td><td>'+x.total+'</td><td>'+(x.n.google|0)+'</td><td>'+(x.n.browser|0)+'</td><td>'+(x.n.claude|0)+'</td><td>'+Object.entries(x.r).map(([r,n])=>esc(r)+' ×'+n).join(', ')+'</td></tr>').join('');
 const ev=L.flatMap(x=>x.ev.map(e=>({d:x.d,...e}))).slice(0,60).map(e=>'<tr><td>'+e.d+'</td><td>'+esc(e.r)+'</td><td dir="rtl">'+esc(e.k)+'</td><td>'+esc(e.h)+'</td><td>'+(e.ms|0)+'</td></tr>').join('');
 return new Response('<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Voice stats</title><style>body{font:15px system-ui,sans-serif;margin:16px;background:#fff;color:#222}table{border-collapse:collapse;margin:8px 0 20px}td,th{border:1px solid #ccc;padding:4px 8px;text-align:left}.sc{overflow-x:auto}</style></head><body><h1>Game voice: Google vs browser</h1><p>Per day: sentences spoken and how many by the Google game voice, Claude&#39;s voice and the browser (backup) voice, with the reasons for the browser voice.</p><div class="sc"><table><tr><th>Day</th><th>Browser share</th><th>Sentences</th><th>Google</th><th>Browser</th><th>Claude</th><th>Reasons</th></tr>'+(rows||'<tr><td colspan="7">No data yet</td></tr>')+'</table></div><h2>Latest browser-voice uses</h2><div class="sc"><table><tr><th>Day</th><th>Reason</th><th>Sentence</th><th>Host</th><th>Wait ms</th></tr>'+ev+'</table></div></body></html>',{headers:{'content-type':'text/html; charset=utf-8','cache-control':'no-store'}});}
/* Automatic pregen queue (no cron, no person): cf/tools/pregen.js POSTs the sentences the server does not have yet
   (JSON array of texts, or {t,v,r}) to /api/tts/queue. Ordinary save requests (/api/save; the page itself is a static file, #6242) then make a few in the
   background with ctx.waitUntil: at most QN new per batch, a batch at most every QGAP ms (Google: 20 a minute, shared
   with the game itself), at most QDAY new a day (KV free tier: 1000 writes a day, shared with family saves).
   All state is one KV key 'ttsq' = {q:[item...],at,day,n,f}; item = text (game voice) or [text,voice,rate].
   #6123 f = {item id: failed tries}: a sentence with no audio or a clip that is not stored goes to the end of the queue and is dropped after QTRY tries
   (each may be billed). The batch ends there; "at" is stored after every call to Google. A Google 5xx or failed fetch also moves it to the end, without using a retry, so one failing sentence does not hold the others. Another service refusal (403, 429) leaves it first.
   Per batch: one write per new sentence + the queue once + the month counter once. */
const QN=5,QGAP=30000,QDAY=300,QMAX=10000,QTRY=3;let qAt=0;
const today=()=>new Date().toISOString().slice(0,10);
const qItem=x=>typeof x==='string'?[x,GAME_VOICE,GAME_RATE]:x;
const qId=x=>{const i=qItem(x);return i[1]+'|'+(+i[2]).toFixed(2)+'|'+i[0];};
function qClean(x){const o=typeof x==='string'?{t:x}:x;if(!o||typeof o!=='object'||typeof o.t!=='string')return null;
 const t=o.t.slice(0,400).trim(),v=o.v||GAME_VOICE,r=Math.min(1.3,Math.max(.7,+o.r||GAME_RATE));
 if(!t||!VOICES.test(v))return null;return v===GAME_VOICE&&r===GAME_RATE?t:[t,v,r];}
async function qLoad(env){let s=null;try{s=JSON.parse(await kvGet(env,'ttsq'));}catch(e){}
 if(!s||!Array.isArray(s.q))s={q:[],at:0,day:'',n:0};s.f=s.f||{};if(s.day!==today()){s.day=today();s.n=0;}return s;}
async function queue(req,env){
 if(req.method==='GET'){const s=await qLoad(env);return J({ok:true,left:s.q.length,doneToday:s.n,dayMax:QDAY});}
 if(req.method!=='POST')return J({error:'method'},405);
 let L;try{L=await req.json();if(!Array.isArray(L)||L.length>QMAX)throw 0;}catch(e){return J({error:'bad request'},400);}
 const s=await qLoad(env);const seen=new Set(s.q.map(qId));let added=0;
 for(const x of L){const c=qClean(x);if(c==null)continue;const id=qId(c);if(seen.has(id)||s.q.length>=QMAX)continue;seen.add(id);s.q.push(c);added++;}
 if(added)await kvPut(env,'ttsq',JSON.stringify(s));
 return J({ok:true,added,left:s.q.length,doneToday:s.n});}
async function qRun(env){if(!env.GOOGLE_TTS_KEY)return;const now=Date.now();if(now-qAt<QGAP)return;qAt=now;
 const s=await qLoad(env);if(!s.q.length||s.n>=QDAY||now-(s.at||0)<QGAP)return;
 const done=new Set();let made=0,looked=0,tried=false,bad=null,free=false;const du=await dayUsed(env);
 for(const x of s.q){if(made>=QN||s.n>=QDAY||looked>=4*QN)break;looked++;const i=qItem(x),t=i[0],v=i[1],r=+i[2];
  const key=await ttsKey(v,r,t);
  if(await pendingKey(env,key)||await kvGet(env,await publishedKey(env,key),'arrayBuffer')){done.add(qId(x));continue;}
  if(du+made>=bgBudget(env)||await storeFull(env,key))break;
  const bin=await synth(env,v,r,t);if(bin.why)break;/* cap or counter: stop */
  tried=true;if(bin.status===400){done.add(qId(x));continue;}/* 400: Google will never make it */
  if(!bin.length){if(bin.status===204||bin.status>=500){bad=x;free=bin.status>=500;}break;}
  try{await stageClip(env,key,bin);}catch(e){bad=x;break;}
  made++;s.n++;done.add(qId(x));}
 if(made)await dayPut(env,du+made);
 if(!done.size&&!tried)return;
 const s2=await qLoad(env);/* read again so sentences queued meanwhile are kept */
 s2.q=s2.q.filter(x=>!done.has(qId(x)));for(const i of done)delete s2.f[i];
 if(bad){const b=qId(bad),n=s2.q.length;s2.q=s2.q.filter(x=>qId(x)!==b);if(s2.q.length<n){s2.f[b]=(s2.f[b]||0)+(free?0:1);if(s2.f[b]<QTRY)s2.q.push(bad);else delete s2.f[b];}}
 s2.at=now;s2.day=s.day;s2.n=s.n;await kvPut(env,'ttsq',JSON.stringify(s2));}
/* the list of all game sentences (pregen.js POSTs it, texts or {t,v,r}; one KV write), for "download all voices to this device" */
const ttsUrl=x=>{const i=qItem(x);return '/api/tts?t='+encodeURIComponent(i[0])+'&v='+i[1]+'&r='+i[2];};
async function list(req,env){
 if(req.method==='GET'){let L=[];try{L=JSON.parse(await kvGet(env,'ttsall'))||[];}catch(e){}const k=await ttsVer(env);const urls=[];let skipped=0;for(const x of L){try{urls.push(ttsUrl(x)+'&k='+k);}catch(e){skipped++;}}/* #3056 a lone surrogate makes encodeURIComponent throw URI malformed: skip it, count it, never print its text */return J({ver:k,urls,skipped});}
 if(req.method!=='POST')return J({error:'method'},405);
 let L;try{L=await req.json();if(!Array.isArray(L)||L.length>QMAX)throw 0;}catch(e){return J({error:'bad request'},400);}
 const seen=new Set();L=L.map(qClean).filter(c=>c!=null&&!seen.has(qId(c))&&seen.add(qId(c)));await kvPut(env,'ttsall',JSON.stringify(L));return J({ok:true,n:L.length});}
/*FAM_PART*/
/*MCP_PART*/
/*PARENTPUSH_PART*/
/* #3733 the console left this site (#3730: its own Pages project). The old addresses stay for a while so a bookmark, the home-screen icon or a connector finds the new one:
   the PAGE answers 302 to the console address, every other console door (api, mcp + OAuth, the GitHub hook) answers 410 with a short JSON hint. Nothing of the console is served here.
   Each hit is counted (table old_console_hits, migration 0020): one row per route kind and hour, the kind only (never a path, a query or a key). After 7 days with no row
   a follow-up removes the console paste from this builder and deploy.sh (tools/runner/old_console_hits.py reads the count). The target is the CONSOLE_URL variable (a https pages.dev address), else the default. */
const OC_HOME='https://sw-factory.pages.dev';
function ocKind(p){if(p==='/console'||p==='/console/'||p==='/console.webmanifest')return 'page';if(p==='/mcp'||p.startsWith('/oauth/')||p.startsWith('/.well-known/oauth-'))return 'mcp';if(p==='/api/gh-webhook'||p==='/api/gh-events')return 'hook';if(p.startsWith('/api/console/'))return 'api';return '';}
function ocBase(env,u){try{const x=new URL(String(env&&env.CONSOLE_URL||'').trim());if(x.protocol==='https:'&&x.pathname==='/'&&x.hostname.endsWith('.pages.dev')&&x.hostname!==u.hostname)return x.origin;}catch(e){}return OC_HOME;}
async function ocCount(env,k){if(!env||!env.DB)return;const now=Date.now();
 if(await env.DB.prepare("SELECT 1 AS x FROM old_console_hits WHERE kind=? AND at>? LIMIT 1").bind(k,now-36e5).first())return;
 await env.DB.prepare("INSERT INTO old_console_hits(at,kind) VALUES(?,?)").bind(now,k).run();}
async function oldConsole(req,env,u,ctx){const k=ocKind(u.pathname),base=ocBase(env,u);
 const rec=Promise.resolve().then(()=>ocCount(env,k)).catch(()=>{});if(ctx&&ctx.waitUntil)ctx.waitUntil(rec);else await rec;
 if(k==='page')return new Response(null,{status:302,headers:{location:base+(u.pathname==='/console.webmanifest'?'/console.webmanifest':'/console'),'cache-control':'no-store'}});
 return J({error:'moved',use:base+u.pathname,hint:'the console has its own address now: use the address in use'},410);}
/*CONSOLE_PART*/
/*GHHOOK_PART*/
export default{async fetch(req,env,ctx){const u=new URL(req.url);const p=u.pathname;
 {const dg=await dotGate(req,u,env);if(dg)return dg;}/* #2091 the dot's read-only key: refused on everything but the read routes */
 if(ctx&&ctx.waitUntil&&p.startsWith('/api/save/'))ctx.waitUntil(qRun(env).catch(()=>{}));
 if(p==='/api/dot/act')return dotAct(req,env).catch(e=>J({error:'dot'},503));/* #2807 */
 if(p.startsWith('/api/drop/'))return dropReq(req,u,env).catch(e=>new Response('drop error',{status:503,headers:dropH}));/* #2240 */
 if(p.startsWith('/api/tts'))return tts(req,env,u).then(r=>ttsKeyPage(req,u,r)).catch(e=>J({ok:false,why:String(e&&e.message||e).slice(0,200)},503));/* a failing KV write (daily limit) used to be Cloudflare error 1101 */
 if(p==='/api/log'&&req.method==='OPTIONS')return new Response(null,{status:204,headers:{'access-control-allow-origin':'*','access-control-allow-methods':'POST','access-control-allow-headers':'content-type','access-control-max-age':'86400'}});/* #1602 a copy of the game on another address (the Claude artifact, a local file) logs to the family site */
 /* #1650 guard: keep this route BEFORE any later catch-all; a catch-all must itself answer prod /api/log (POST and OPTIONS), or the game's event log is lost */
 if(p==='/api/log'||p.startsWith('/api/log/')){const r=await evlog(req,env,u).catch(e=>J({error:'log',why:String(e&&e.message||e).slice(0,200)},503));if(p==='/api/log'&&req.method==='POST'){const h=new Headers(r.headers);h.set('access-control-allow-origin','*');return new Response(r.body,{status:r.status,headers:h});}return r;}
 if(ocKind(p))return oldConsole(req,env,u,ctx);/* #3733 the old console address: the page redirects, every console door answers 410 (the console has its own site since #3730) */
 if(p.startsWith('/api/pp/'))return parentPush(req,env,u).catch(e=>J({error:'pp'},503));/* #1727 */
 if(p==='/api/mcp')return mcp(req,env).catch(e=>J({error:'mcp'},503));
 if(p==='/api/diag')return diag(req,env,u).catch(e=>J({error:'diag',why:String(e&&e.message||e).slice(0,200)},503));
 const m=/^\\/api\\/save\\/([^/]+)$/.exec(p);if(m)return api(req,env,m[1],u).catch(e=>J({error:'save',why:String(e&&e.message||e).slice(0,200)},503));/* #6120 a database error: the game tries again */
 if(p==='/api/savehist'||p==='/api/savehist/restore')return famHist(req,env,u).catch(e=>J({error:'hist',why:String(e&&e.message||e).slice(0,200)},503));/* #4474 */
 if(p==='/api/pair')return famPair(req,env,u).catch(()=>J({error:'pair'},503));/* #1614 */
 if(p==='/pair')return new Response(PAIR,{headers:{'content-type':'text/html; charset=utf-8','cache-control':'no-store','x-frame-options':'DENY','referrer-policy':'no-referrer'}});
 return new Response('Not found',{status:404});}};/* #6242 the page, sw.js, manifest, icons and sounds never come here: static files, excluded in _routes.json */
'''%(json.dumps(LISTEN,ensure_ascii=False),NUMJS,SHOTSJS)
js=js.replace('/*FAM_PART*/',(d/'tools'/'fam_part.js').read_text(encoding='utf-8'))
# #2397 tools/list = the typed catalog (oren2/parent_actions.json), built in oren2/pa_catalog.py
import pa_catalog
MCPT=json.dumps(pa_catalog.mcp_tools(),ensure_ascii=False)
js=js.replace('/*MCP_PART*/',(d/'tools'/'mcp_part.js').read_text(encoding='utf-8').replace('/*PA_TOOLS*/[]',MCPT))
js=js.replace('/*PARENTPUSH_PART*/',(d/'tools'/'parentpush_part.js').read_text(encoding='utf-8'))
# #1379 the owner console (page, api, github hook) lives in INFRA, tools/console/ (CONSOLE_DIR overrides). A game-only checkout has none: its worker
# has no console paste (its stub answers 404 if ever reached; the old routes redirect / answer 410 first, #3733) (tests and previews of the game); deploy.sh refuses to deploy such a build to production, except from the GAME repo (file cf/game-only, #6803).
CON=pathlib.Path(os.environ.get('CONSOLE_DIR') or d.parent.parent/'tools'/'console')
if (CON/'console_part.js').is_file():
  js=js.replace('/*CONSOLE_PART*/',(CON/'console_part.js').read_text(encoding='utf-8').replace('/*CONSOLE_PAGE*/','const CON_PAGE='+json.dumps((CON/'console_page.html').read_text(encoding='utf-8'),ensure_ascii=False)+';'))
  js=js.replace('/*GHHOOK_PART*/',(CON/'ghhook_part.js').read_text(encoding='utf-8'))
else:
  print('worker: no console folder ('+str(CON)+'): the old console routes still redirect / answer 410 (#3733)',file=sys.stderr)
  js=js.replace('/*CONSOLE_PART*/',"const consoleMcp=async()=>J({error:'no console in this build'},404),consoleApi=consoleMcp,conPage=()=>new Response('Not found',{status:404});")
  js=js.replace('/*GHHOOK_PART*/',"const ghHookApi=async()=>J({error:'no console in this build'},404);")
js=kidname.fill(js,FORMS)
# WORKER_OUT=<file>: write the bundle there instead of cf/dist/_worker.js (#1379: test builds never overwrite the build another run reads)
out=pathlib.Path(os.environ.get('WORKER_OUT') or d/'dist'/'_worker.js');out.parent.mkdir(parents=True,exist_ok=True)
out.write_text(js,encoding='utf-8')
if os.environ.get('SITE_OUT') or not os.environ.get('WORKER_OUT'):   # the upload folder, new on every build; SITE_OUT=<folder>: build it there (#6257, the server copy's test)
  site=pathlib.Path(os.environ.get('SITE_OUT') or out.parent/'site');shutil.rmtree(site,ignore_errors=True);(site/'sfx').mkdir(parents=True)
  text=lambda name,t:(site/name).write_text(kidname.fill(t,FORMS),encoding='utf-8')
  text('index.html',html)
  text('robots.txt','User-agent: Googlebot\nUser-agent: Bingbot\nDisallow: /api/\n\nUser-agent: *\nDisallow: /\n')
  for f in ('sw.js','manifest.webmanifest'): text(f,(pub/f).read_text(encoding='utf-8'))
  for f in STATIC:
    if f.endswith(('.png','.mp3')): shutil.copyfile(pub/f[1:],site/f[1:])
  text('404.html','<!doctype html><meta charset="utf-8"><title>404</title>Not found')   # without it Pages answers an unknown path (and /api/* past a used-up worker) with 200 and the game page
  text('_headers',''.join(p+'\n'+''.join(f'  {k}: {v}\n' for k,v in h.items()) for p,h in STATIC.items()))
  text('_routes.json',json.dumps({'version':1,'include':['/*'],'exclude':[p for p in STATIC if not p.startswith('/sfx/')]+['/index.html','/sfx/*']}))
  shutil.copyfile(out,site/'_worker.js')
print('worker',len(js.encode()))
