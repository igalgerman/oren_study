// #1608 the child's progress is saved reliably on every device: reload keeps it, a failed/full local store is recorded and loses nothing,
// a first family read that fails is retried (a PC browser must not stay unsynced for the whole session), an older copy never overwrites newer progress.
const L = require('./lib');
const http=require('http'),fs=require('fs'),path=require('path');const {chromium}=require('playwright');const sleep=ms=>new Promise(r=>setTimeout(r,ms));
const PUB=path.join(L.ROOT,'cf','public');const KV=new Map();let GETFAIL=0,GETSLOW=0,OUT=0;/* GETSLOW: every family read answers this many ms late; OUT: the server is down, every family request answers this status with an HTML page */
const srv=http.createServer((q,r)=>{const m=/^\/api\/save\/([a-f0-9]{32})$/.exec(q.url);
  if(m){if(OUT){r.writeHead(OUT,{'content-type':'text/html'});return r.end('<!doctype html><title>404</title>Not found');}
    if(q.method==='GET'){if(GETFAIL>0){GETFAIL--;r.writeHead(500);return r.end('{}');}const v=KV.get(m[1]);return setTimeout(()=>{r.writeHead(v?200:404,{'content-type':'application/json'});r.end(v||'{}');},GETSLOW);}
    if(q.method==='PUT'){let b='';q.on('data',c=>b+=c);q.on('end',()=>{KV.set(m[1],b);r.end('{"ok":true}');});return;}}
  const f=path.join(PUB,q.url==='/'?'index.html':q.url.split('?')[0].split('#')[0]);if(fs.existsSync(f)){r.end(fs.readFileSync(f));}else{r.writeHead(404);r.end();}}).listen(0);
const BASE=()=>'http://localhost:'+srv.address().port;
const res=[];const ok=(n,c,i='')=>res.push((c?'PASS ':'FAIL ')+n+(i?' — '+i:''));
const FIX='a0a0a0a0a0a0a0a0a0a0a0a0a0a0a0a0';
(async()=>{const b=await chromium.launch();const init=()=>{window.__fast=true;window.__famGap=0;window.__famVerify=1e9;window.__famRetry=50;};
 const mk=async()=>{const p=await (await b.newContext({viewport:{width:1366,height:768}})).newPage();await p.addInitScript(init);return p;};
 const A=await mk();
 // 1 reload keeps progress and it reaches the family copy
 await A.goto(BASE()+'/');await A.waitForFunction(()=>window.OREN&&window.OREN.family,null,{timeout:20000});
 await A.evaluate(()=>{const O=window.OREN;O.save.gems=20;O.save.s['add-0-0']=3;O.persist();});await sleep(2500);
 await A.reload();await A.waitForFunction(()=>window.OREN&&window.OREN.family,null,{timeout:20000});
 ok('reload keeps the progress',await A.evaluate(()=>window.OREN.save.s['add-0-0']===3&&window.OREN.save.gems===20));
 ok('progress is in the family copy',(()=>{try{return JSON.parse(KV.get(FIX)).s['add-0-0']===3;}catch(e){return false;}})());
 // 2 a full local store: recorded, progress still reaches the family copy
 await A.evaluate(()=>{Storage.prototype.setItem=function(){throw new DOMException('full','QuotaExceededError');};});
 await A.evaluate(()=>{const O=window.OREN;O.save.s['add-0-1']=2;O.persist();});await sleep(2500);
 ok('full store: progress still reaches the family copy',(()=>{try{const j=JSON.parse(KV.get(FIX));return j.s['add-0-1']===2;}catch(e){return false;}})());
 ok('full store: the failure is recorded in the problem log',await A.evaluate(()=>(window.OREN.save.iss||[]).some(x=>x.k==='store'&&x.n>=1)));
 ok('full store: progress is kept in memory',await A.evaluate(()=>window.OREN.save.s['add-0-1']===2));
 // 3 first family read fails (server error): retried, device still syncs both ways
 KV.set(FIX,JSON.stringify(Object.assign(JSON.parse(KV.get(FIX)),{gems:30,s:Object.assign(JSON.parse(KV.get(FIX)).s,{'sub-0-0':3})})));
 GETFAIL=2;const C=await mk();await C.goto(BASE()+'/');
 await C.waitForFunction(()=>window.OREN&&window.OREN.family,null,{timeout:20000}).catch(()=>{});
 ok('failed first read is retried: device C joins the family',await C.evaluate(()=>!!(window.OREN&&window.OREN.family)));
 ok('device C sees the other device progress',await C.evaluate(()=>window.OREN.save.s['sub-0-0']===3&&window.OREN.save.gems>=30));
 // 4 an older copy never overwrites newer progress
 await C.evaluate(()=>{const O=window.OREN;O.save.s['add-0-0']=1;O.persist();});await sleep(2500);
 const kv=JSON.parse(KV.get(FIX));ok('an older copy does not lower stars in the family copy',kv.s['add-0-0']===3&&kv.s['sub-0-0']===3,JSON.stringify([kv.s['add-0-0']]));

 // ---- #1613 ----
 // 5 every save field has a merge rule: the written table covers every field the sources write and every field of a live save
 {const src=['core.html',...fs.readdirSync(L.ROOT).filter(f=>/\.js$/.test(f))].map(f=>fs.readFileSync(path.join(L.ROOT,f),'utf8')).join('\n');
  const found=new Set([...src.matchAll(/\b(?:save|S\(\)|O\.save|OREN\.save)\.([A-Za-z][A-Za-z0-9_]*)\s*(?:=[^=>]|\|\|=)/g)].map(m=>m[1]));
  const T=['click','onclick','innerHTML','textContent','value','hidden','disabled','style','src','href','id','className','checked','ontimeupdate'];
  const M=await A.evaluate(()=>window.OREN.MERGE);const live=await A.evaluate(()=>Object.keys(window.OREN.save));
  const miss=[...found].filter(k=>!T.includes(k)&&k.length>1&&!M[k]&&!/^(on|inner|text)/.test(k));
  const need=['frh','jw','gls','mixw','mixs','askw','frt','wrT','frtch','carryK','petMig','avOren','gems','bag','garden','daily'];
  ok('every save field the sources write has a merge rule (MERGE)',!miss.filter(k=>!['t'].includes(k)).length,miss.join(','));
  /* #1680 fields written through a local alias (const s=S(), S0=T.S(), ...): the alias is found per file; names that are not save fields (DOM props, local state objects) are listed in NOT_SAVE */
  {const NOT_SAVE=new Set(['innerHTML','key','door','gateOpen','held','won','e2','re','until','wait','w','said','at','open','rc','id','hw','scrollTop','offA','offW','grad','onclick','pw','pwT','pwReset','words','plan','lim','voiceOk','noDaily','noTrio','sfx','bgm','all','textContent','value','hidden','style']);
   const al={};for(const f of ['core.html',...fs.readdirSync(L.ROOT).filter(f=>/\.js$/.test(f))]){const t=fs.readFileSync(path.join(L.ROOT,f),'utf8');const names=new Set(['save']);
    for(const a of t.matchAll(/[,;{(\s](?:const|let|var)\s+(\w+)\s*=\s*(?:\w+\.)?(?:S\(\)|save|O\.save|OREN\.save|T\.S\(\))\s*[,;)]/g))names.add(a[1]);
    for(const a of t.matchAll(/[,\s](?:const|let|var)\s+\w+\s*=[^;]*?,\s*(\w+)\s*=\s*(?:T\.)?S\(\)/g))names.add(a[1]);
    for(const n of names)for(const x of t.matchAll(new RegExp('\\b'+n+'\\.([A-Za-z][A-Za-z0-9_]*)\\s*(?:=[^=>]|\\|\\|=|\\+=|-=)','g')))if(!NOT_SAVE.has(x[1])&&!M[x[1]]&&x[1]!=='t')(al[x[1]]=al[x[1]]||new Set()).add(f);}
   ok('every save field written through an alias has a merge rule (or is local)',!Object.keys(al).length,Object.entries(al).map(([k,v])=>k+' ('+[...v].join(',')+')').join('; '));}
  ok('every field of a live save has a merge rule',!live.filter(k=>!M[k]).length,live.filter(k=>!M[k]).join(','));
  ok('the formerly unmerged fields have a rule',need.every(k=>M[k]),need.filter(k=>!M[k]).join(','));}
 // 6 a two-device round trip of EVERY field of MERGE (driven from MERGE: a field added there later fails here until it has a sample):
 //   an empty second device gets every value, a stale second device (with its own OLDER values) never overwrites or drops a newer one
 {const M=await A.evaluate(()=>window.OREN.MERGE);
  const SAMPLE={s:{'zz-0':3},m:{zz:5},seen:{zz:1},story:{zz:1},met:{zz:1},rq:[{q:{k:'word',tx:'zzword'}}],rqx:{zz:2},days:['2099-01-01'],ans:900,ok:800,trains:7,sp:{zz:2},owned:{zz:1},avT:1.7e12,
   tl:{zz:{s:2,n:3,b:1}},code:{zz:2},wr:{zz:2},m2:{zz:2},cz:{zz:2},en2:{i:{zz:[3,0]},u:{zz:1},g:{zz:2}},trio:{met:1,n:4},mix:{l:9,c:1,s:1},mixIntro:1,
   th:{lv:{zz:3},nk:2,best:{zz:4}},alog:{'2099-01-01':{a:{zz:2},s:3,k:{zz:[2,1]}}},now:{id:'zz',t:1.6e12,s:1.6e12,dv:'zz'},time:{zz:9},st:{zz:{a:3,o:2}},set:{zz:1},setT:1,
   iss:[{d:'2099-01-01',k:'zz',n:2}],last:{id:'zz',d:'2099-01-01'},dom:{zz:2},rw:{zz:2},coach:{zz:2},cnt:{zz:2},tg:{zz:2},pcA:{zz:2},pcU:{zz:2},pcE:{zz:2},pcN:{zz:2},pk:{zz:2},pkx:{zz:2},hb:{zz:2},
   lrn:{k:{zz:{n:99,d:99999,l:2}},pl:{zz:3}},kn:{k:{zz:{ok:1}},pl:{zz:1},t:5e12},help:{items:{zz:{n:3,last:'2099-01-01'}},tb:Array.from({length:30},(_,i)=>'zz'+i),t:5},health:{'2099-01-01':{on:5,ba:1,dom:{zz:2}}},
   gems:777,av:{hair:'black',skin:'light',shirt:'blue',pants:'olive',pet:'cat'},k:{x:1},bw:{x:1},tc:[1],made:{x:1},art:[{x:1}],tunes:[{x:1}],daily:{d:'2099-01-01',t:['a'],done:[0]},typ:{x:1},kpic:{x:1},
   jar:[{x:1}],mood:[{x:1}],prof:{an:'owl',col:'#4fae4f',love:'music'},arc:{x:1},togL:{x:1},ship:{x:1},garden:{x:1},bag:{x:1},mom:{s:{n:3,d:'2099-01-01',t:1},r:{n:3,d:'2099-01-01',a:0}},frtch:'p1',carryK:'c1',
   frt:5e12,wrT:5e12,rl:{r:2,up:1,dn:0},rst:0/* #4474 the restore stamp: a higher one replaces the whole save on the other device (tests/restoreui.test.js), so this round trip uses 0 */,rstBy:0,rsp:{zz:2},petMig:1,avOren:1,askw:['מילה'],mixw:{dog:3},mixs:{i:40,w:'dog'},gls:{d:'2099-01-01',i:['m1']},jw:{d:'2099-01-01',ids:['a','b'],done:[1,0],fin:0},frh:{read:{d:'2099-01-01',n:2,pd:'',pn:0}},lc:{zz:1},ck:{done:1},fo:{taught:1,lv:2,loss:1},mem:{lv:1,weak:1},bg:{n:2,w:1},fwk:{w:1,c:{x:1},p:{}},frk:{x:1},frb:3,ez:{rep:'zz'},inv:{list:[]},rd:{lvl:2,solo:1},artT:5e12,kpicT:5e12,moodT:5e12,profT:5e12,jarT:5e12};
  const keys=Object.keys(M).filter(k=>M[k]!=='local'&&k!=='t'&&k!=='ft');
  ok('every MERGE field has a round-trip sample',keys.every(k=>k in SAMPLE),keys.filter(k=>!(k in SAMPLE)).join(','));
  /* x is contained in a: every key / list item of x is there; a number equal (ft: the newest own value) or at least it (max, union, newer) */
  const has=(a,x,eq)=>Array.isArray(x)?Array.isArray(a)&&x.every(e=>a.some(y=>has(y,e,eq))):x&&typeof x==='object'?!!a&&typeof a==='object'&&Object.keys(x).every(k=>has(a[k],x[k],eq)):typeof x==='number'?typeof a==='number'&&(eq?a===x:a>=x):a===x;
  const lost=got=>keys.filter(k=>k in SAMPLE&&!has(got[k],SAMPLE[k],M[k]==='ft'));
  const kvAll=()=>JSON.parse(KV.get(FIX));const Bc=await mk();await Bc.goto(BASE()+'/');await Bc.waitForFunction(()=>window.OREN&&window.OREN.family,null,{timeout:20000});await sleep(400);
  // B has its own OLDER values of the friend's marks, the tapped words and the last activity; then it goes "stale" (no pulls while A changes everything)
  await Bc.evaluate(()=>{const O=window.OREN;O.famPull=()=>{};Object.assign(O.save,{askw:['ישן'],frtch:'old',carryK:'old',last:{id:'old',d:'2000-01-01'}});O.persist();});
  for(let i=0;i<100&&kvAll().frtch!=='old';i++)await sleep(100);await sleep(50);
  await A.evaluate(X=>{const O=window.OREN,sv=O.save,po=x=>x&&typeof x==='object'&&!Array.isArray(x);for(const [k,v] of Object.entries(X))sv[k]=po(v)&&po(sv[k])?Object.assign({},sv[k],v):v;O.persist();},SAMPLE);
  for(let i=0;i<100&&kvAll().gems!==777;i++)await sleep(100);
  ok('the family copy holds every field after the first device saves',!lost(kvAll()).length,lost(kvAll()).join(','));
  // B (stale: did not see A's change) now plays something of its own and uploads
  await Bc.evaluate(()=>{const O=window.OREN;O.save.ans=(O.save.ans|0)+1;O.persist();});await sleep(300);
  await Bc.evaluate(()=>{const O=window.OREN;O.save.ans=(O.save.ans|0)+1;O.persist();});await sleep(3000);
  const k1=kvAll();ok('a stale second device upload does not overwrite or drop any field (every field kept in the family copy)',!lost(k1).length,lost(k1).join(','));
  ok('the older own values of the second device lose (friend marks, last activity) and its tapped words are joined',k1.frtch==='p1'&&k1.carryK==='c1'&&k1.last.id==='zz'&&k1.askw.includes('ישן')&&k1.askw.includes('מילה'),JSON.stringify([k1.frtch,k1.carryK,k1.last,k1.askw]));
  ok('the stale device itself now has the newer values',await Bc.evaluate(()=>{const s=window.OREN.save;return s.frtch==='p1'&&s.carryK==='c1'&&s.gems===777&&s.askw.includes('מילה');}));
  // an empty (new) device gets every field
  const Cc=await mk();await Cc.goto(BASE()+'/');await Cc.waitForFunction(()=>window.OREN&&window.OREN.family,null,{timeout:20000});await sleep(500);
  const got=await Cc.evaluate(()=>JSON.parse(JSON.stringify(window.OREN.save)));
  ok('an empty second device receives every field',!lost(got).length,lost(got).join(','));
  // the loose fields merge by their own rules
  const R=await Cc.evaluate(()=>{const O=window.OREN,sv=O.save;O.mergeIn({gls:{d:'2099-01-01',i:['m2']},jw:{d:'2099-01-01',ids:['a','b'],done:[0,1],fin:1},mixw:{dog:2,cat:1},frh:{read:{d:'2099-01-01',n:5,y:1}}});return {g:sv.gls.i.slice().sort(),j:sv.jw.done,jf:sv.jw.fin,w:sv.mixw,f:sv.frh.read.n};});
  ok('lists of a same-day field are joined, not replaced',R.g.join()==='m1,m2'&&R.j.join()==='1,1'&&R.jf===1&&R.w.dog===2&&R.w.cat===1&&R.f===5,JSON.stringify(R));
  await Bc.context().close();await Cc.context().close();}
 // 6b #1680 a field the uploading device does not know is kept in the family copy (it is not dropped by the upload)
 {const Bd=await mk();await Bd.goto(BASE()+'/');await Bd.waitForFunction(()=>window.OREN&&window.OREN.family,null,{timeout:20000});await sleep(400);
  await Bd.evaluate(()=>{window.OREN.famPull=()=>{};});/* B is stale: it does not see A's change by a pull */
  {const o=JSON.parse(KV.get(FIX));o.zzOnlyA={n:42,list:['a']};o.fwk={w:99999,c:{zz:1},p:{}};o.ez={rep:'zz'};o.frb=4;o.rd={lvl:3,solo:2};o.artT=9e12;o.ft=Object.assign({},o.ft,{fwk:9e15,ez:9e15,frb:9e15,rd:9e15});KV.set(FIX,JSON.stringify(o));}
  await Bd.evaluate(()=>{const O=window.OREN;O.save.gems+=1;O.persist();});await sleep(3000);
  const k=JSON.parse(KV.get(FIX));
  ok('an upload from another device keeps a field it never wrote (unknown field)',!!k.zzOnlyA&&k.zzOnlyA.n===42,JSON.stringify(k.zzOnlyA));
  ok('an upload from another device keeps the fields A wrote with a rule (fwk, ez, frb, rd, artT)',!!k.fwk&&k.fwk.w===99999&&k.ez&&k.ez.rep==='zz'&&k.frb===4&&k.rd&&k.rd.lvl===3&&k.artT===9e12,JSON.stringify([k.fwk,k.ez,k.frb,k.rd,k.artT]));
  await Bd.context().close();}
 // 7 never upload before a successful pull: while the family read fails, no PUT is sent and the family copy stays as it was
 {const before=KV.get(FIX);let puts=0;const old=KV.set.bind(KV);KV.set=(k,v)=>{puts++;return old(k,v);};GETFAIL=1000;
  await A.evaluate(()=>{const O=window.OREN;O.save.gems=555;O.persist();});await sleep(2500);GETFAIL=0;
  ok('no upload while the family read fails; the family copy is unchanged',puts===0&&KV.get(FIX)===before,'puts '+puts);
  await sleep(6000);for(let i=0;i<100&&JSON.parse(KV.get(FIX)).gems!==555;i++)await sleep(100);
  ok('the upload follows once the read works again',JSON.parse(KV.get(FIX)).gems===555);KV.set=old;}
 // 8 tab close: the change is in the browser copy and goes up (or, failing that, on the next visit, pulled first, newer stamp)
 {await A.evaluate(()=>{const O=window.OREN;O.save.gems=601;O.persist();dispatchEvent(new Event('pagehide'));});await sleep(1500);
  for(let i=0;i<60&&JSON.parse(KV.get(FIX)).gems!==601;i++)await sleep(100);
  ok('closing the tab sends the last change to the family copy',JSON.parse(KV.get(FIX)).gems===601);
  // the upload failed on close (server down): next visit keeps the change and an older family value does not win
  {const o=JSON.parse(KV.get(FIX));o.gems=601;o.ft=Object.assign({},o.ft,{gems:1});KV.set(FIX,JSON.stringify(o));}/* an old family value (old stamp; the page clocks of the test pages differ, so the stamp is fixed here) */
  const D=await mk();await D.goto(BASE()+'/');await D.waitForFunction(()=>window.OREN&&window.OREN.family,null,{timeout:20000});await sleep(400);
  await D.evaluate(()=>{window.OREN.famPull=()=>{};});GETFAIL=1000;
  await D.evaluate(()=>{const O=window.OREN;O.save.gems=700;O.persist();dispatchEvent(new Event('pagehide'));});await sleep(1200);GETFAIL=0;
  const st=JSON.parse(await D.evaluate(()=>localStorage.getItem('oren4-v1')));ok('the last change before close is kept in the browser copy',st.gems===700);
  await D.reload();await D.waitForFunction(()=>window.OREN&&window.OREN.family,null,{timeout:20000});
  for(let i=0;i<100&&JSON.parse(KV.get(FIX)).gems!==700;i++)await sleep(100);
  ok('next visit: the kept change reaches the family copy and the older family value does not win',JSON.parse(KV.get(FIX)).gems===700&&await D.evaluate(()=>window.OREN.save.gems)===700);await D.context().close();}
 // 9 a damaged stored save is kept aside and recorded, never silently replaced
 {const E=await mk();await E.addInitScript(()=>{try{if(!sessionStorage.getItem('dm')){sessionStorage.setItem('dm','1');localStorage.setItem('oren4-v1','{"v":4,"s":{"add-0-0":3},"gems":12');}}catch(e){}});await E.goto(BASE()+'/');await E.waitForFunction(()=>window.OREN&&window.OREN.family,null,{timeout:20000});
  const r=await E.evaluate(()=>({aside:Object.keys(localStorage).filter(k=>k.indexOf('oren4-damaged-')===0).map(k=>localStorage.getItem(k)),iss:(window.OREN.save.iss||[]).filter(x=>x.k==='damaged').length}));
  ok('a damaged stored save is kept aside (original text)',r.aside.length>=1&&r.aside.some(t=>t.includes('"gems":12')),JSON.stringify(r.aside.length));
  ok('a damaged stored save is recorded in the problem log',r.iss>=1);
  // an intact stored save is never touched
  await E.evaluate(()=>{window.OREN.save.gems=88;window.OREN.persist();});const n0=await E.evaluate(()=>Object.keys(localStorage).filter(k=>k.indexOf('oren4-damaged-')===0).length);
  await E.reload();await E.waitForFunction(()=>window.OREN&&window.OREN.family,null,{timeout:20000});
  ok('existing stored progress is kept (no copy aside for an intact save)',await E.evaluate(n=>window.OREN.save.gems>=88&&Object.keys(localStorage).filter(k=>k.indexOf('oren4-damaged-')===0).length===n,n0));await E.context().close();}
 // 10 restore from backup in the parent panel brings back every newest-change field (the backup carries its own older field stamps)
 {const P=await mk();await P.goto(BASE()+'/');await P.waitForFunction(()=>window.OREN&&window.OREN.family&&window.TAL&&window.TAL.parentPanel,null,{timeout:20000});await sleep(300);
  await P.evaluate(()=>window.TAL.parentPanel('set'));await P.waitForSelector('#sPar .pta');
  await P.evaluate(()=>[...document.querySelectorAll('#sPar button')].find(b=>b.textContent.includes('הצג גיבוי')).click());
  const bk=await P.evaluate(()=>document.querySelector('#sPar .pta').value);const B0=JSON.parse(bk);
  const ftK=await P.evaluate(()=>{const M=window.OREN.MERGE;return Object.keys(M).filter(k=>M[k]==='ft'&&k!=='ft');});
  const used=ftK.filter(k=>B0[k]!=null);await sleep(30);
  /* every field is changed after the backup, as a NEWER own change (the stamps are pushed far ahead, because the clocks of the test pages differ and a pull must not undo the change) */
  await P.evaluate(K=>{const O=window.OREN,sv=O.save;for(const k of K){const v=sv[k];sv[k]=typeof v==='number'?v+33:typeof v==='string'?v+'x':Array.isArray(v)?[...v,'chg']:Object.assign({},v,{chg:1});}O.persist();for(const k of K)sv.ft[k]=Date.now()+1e9;O.persist();},used);await sleep(300);
  ok('the fields differ from the backup before the restore',await P.evaluate(([K,B])=>K.every(k=>JSON.stringify(window.OREN.save[k])!==JSON.stringify(B[k])),[used,B0]));
  await P.evaluate(t=>{document.querySelector('#sPar .pta').value=t;[...document.querySelectorAll('#sPar button')].find(b=>b.textContent.includes('שחזור מגיבוי')).click();},bk);await sleep(800);
  const after=await P.evaluate(()=>JSON.parse(JSON.stringify(window.OREN.save)));
  const notBack=used.filter(k=>JSON.stringify(after[k])!==JSON.stringify(B0[k]));
  ok('restore from backup brings back every newest-change field',used.length>=10&&!notBack.length,notBack.join(',')+' (of '+used.length+')');
  for(let i=0;i<60&&JSON.parse(KV.get(FIX)).gems!==B0.gems;i++)await sleep(100);
  ok('the restored values reach the family copy',JSON.parse(KV.get(FIX)).gems===B0.gems);await P.context().close();}
 // 11 a device that never changed a field never wins it because it saved something else later (T3: the parent's limit wiped the kid's gems)
 {const kvG=()=>{try{return JSON.parse(KV.get(FIX)).gems;}catch(e){return null;}};const lost=[];
  for(let run=0;run<3;run++){KV.delete(FIX);/* a fresh family: two blank devices, the kid's laptop and the parent's phone */
   const K=await mk(),Pp=await mk();for(const p of [K,Pp]){await p.goto(BASE()+'/');await p.waitForFunction(()=>window.OREN&&window.OREN.family,null,{timeout:20000});await p.evaluate(()=>{window.__famVerify=400;});}await sleep(300);/* the check after an upload is on here (as live): both uploads read the empty copy, the later one lands last */
   await K.evaluate(()=>{const O=window.OREN;O.addGems(5);O.persist();});
   await Pp.evaluate(()=>{const O=window.OREN;O.save.set=Object.assign({},O.save.set,{zzLim:30});O.persist();});/* a settings change (the daily limit) right after */
   await sleep(3500);await Pp.evaluate(()=>window.OREN.famPull());await K.evaluate(()=>window.OREN.famPull());await sleep(300);
   const g=await K.evaluate(()=>window.OREN.save.gems),pg=await Pp.evaluate(()=>window.OREN.save.gems);if(g!==5||kvG()!==5||pg!==5)lost.push([run,g,kvG(),pg]);
   await K.context().close();await Pp.context().close();}
  ok('kid addGems(5)+persist while the other device saves a settings change: kid, family copy and the other device keep 5 (3 fresh families)',!lost.length,JSON.stringify(lost));
  {const o=JSON.parse(KV.get(FIX));o.ft=Object.assign({},o.ft,{gems:1});KV.set(FIX,JSON.stringify(o));}/* #6089 every page clock starts at 10:00, so the stamp the kid's page wrote above can be ahead of Q's clock and win over Q's 21; an old stamp is fixed here, as in 8 */
  GETSLOW=150;/* #6089 a loaded machine: the read before Q's first upload is still on the way when Q sets 21 below, and lands inside the 300 ms wait */
  const Q=await mk();await Q.goto(BASE()+'/');await Q.waitForFunction(()=>window.OREN&&window.OREN.family,null,{timeout:20000});
  const r=await Q.evaluate(async()=>{const O=window.OREN,s=O.save;O.famPull=()=>{};s.gems=21;O.persist();const T1=+s.ft.gems;await new Promise(r=>setTimeout(r,300));
   O.mergeIn({gems:0,ft:{},t:Date.now()+1e6});const never=s.gems;/* the other copy never changed gems: its stamp is 0, its newer save time does not count */
   O.addGems(5);/* in memory only, not saved yet */O.mergeIn({gems:0,ft:{gems:T1+5},t:T1+5});/* a copy changed after the last save, but before this unsaved change */
   return {never,unsaved:s.gems,old:(O.mergeIn({gems:3,t:T1+10}),s.gems)};});GETSLOW=0;
  ok('a copy with a stamp of 0 for a field does not win it, however new its save time',r.never===21,JSON.stringify(r));
  ok('a change made in memory and not saved yet is stamped before a pull compares it',r.unsaved===26,JSON.stringify(r));
  ok('an old save with no stamps still counts its save time (older than the change here: kept)',r.old===26,JSON.stringify(r));
  /* the check after an upload re-uploads only what another upload overwrote: a change waiting for the 25 s gap is not sent early */
  await Q.evaluate(()=>{
    const O=window.OREN, gap=60000, verifyDelay=window.__famVerify=1e9;
    const schedule=window.setTimeout;
    const probe=window.saveGapProbe={verify:null,deferred:false,restore:()=>{window.setTimeout=schedule;}};
    window.setTimeout=(fn,ms,...args)=>{
      if(ms===verifyDelay){
        probe.verify=fn;
        return schedule(()=>{},ms);
      }
      if(window.__famGap===gap&&ms>30000&&ms<=gap)probe.deferred=true;
      return schedule(fn,ms,...args);
    };
    // Persist with the gap still off. Arming verification signals a successful PUT.
    O.persist();
  });
  await Q.waitForFunction(()=>window.saveGapProbe.verify&&Date.now()>window.OREN.save.ft.gems);
  const uploaded=JSON.parse(KV.get(FIX)).gems;
  await Q.evaluate(()=>{
    window.__famGap=60000;
    const O=window.OREN;O.save.gems+=1;O.persist();
  });
  await Q.waitForFunction(()=>window.saveGapProbe.deferred);
  const requests=[];
  Q.on('request',req=>{if(req.url()===BASE()+'/api/save/'+FIX)requests.push(req.method());});
  await Q.evaluate(()=>{const probe=window.saveGapProbe;probe.restore();return probe.verify();});
  ok('a change waiting for the upload gap makes no extra upload after the check',
    requests.join() === 'GET' && JSON.parse(KV.get(FIX)).gems === uploaded,requests.join());
  await Q.context().close();}

 // 12 #4474 a backup imported after a family restore (this device's rst is higher) still takes effect
 {const P=await mk();await P.goto(BASE()+'/');await P.waitForFunction(()=>window.OREN&&window.OREN.family&&window.TAL&&window.TAL.parentPanel,null,{timeout:20000});await sleep(300);
  await P.evaluate(()=>{const O=window.OREN;O.famPull=()=>{};O.save.rst=5e12;O.save.gems=7;O.persist();});
  await P.evaluate(()=>window.TAL.parentPanel('set'));await P.waitForSelector('#sPar .pta');
  const bk=await P.evaluate(()=>{const o=JSON.parse(JSON.stringify(window.OREN.save));o.gems=99;o.rst=0;return JSON.stringify(o);});
  await P.evaluate(t=>{document.querySelector('#sPar .pta').value=t;[...document.querySelectorAll('#sPar button')].find(b=>b.textContent.includes('שחזור מגיבוי')).click();},bk);await sleep(300);
  ok('a backup import after a restore (rst higher here) is applied, not ignored',await P.evaluate(()=>window.OREN.save.gems)===99);await P.context().close();}
 // 13 #4492 after a family restore (rst set here): a full reset stays after the next sync, and a backup with LOWER values really replaces the save
 {const P=await mk();await P.goto(BASE()+'/');await P.waitForFunction(()=>window.OREN&&window.OREN.family&&window.TAL&&window.TAL.parentPanel,null,{timeout:20000});await sleep(300);
  await P.evaluate(()=>{const O=window.OREN;O.famPull=()=>{};O.save.rst=5e12;O.save.gems=50;O.save.s['add-0-0']=3;O.persist();});
  await P.evaluate(()=>window.TAL.parentPanel('set'));await P.waitForSelector('#sPar .pta');
  const bk=await P.evaluate(()=>{const o=JSON.parse(JSON.stringify(window.OREN.save));o.gems=4;o.s={};return JSON.stringify(o);});
  await P.evaluate(t=>{document.querySelector('#sPar .pta').value=t;[...document.querySelectorAll('#sPar button')].find(b=>b.textContent.includes('שחזור מגיבוי')).click();},bk);await sleep(400);
  ok('a backup with lower values after a restore replaces the save (no silent no-op)',await P.evaluate(()=>window.OREN.save.gems===4&&!window.OREN.save.s['add-0-0']),await P.evaluate(()=>window.OREN.save.gems));
  const R=await P.evaluate(()=>{const O=window.OREN;const rst=O.save.rst;O.resetAll({});const kept=O.save.rst>=rst;const fam=JSON.stringify({v:4,rst,gems:60,s:{'add-0-0':3},t:Date.now()});O.mergeIn(JSON.parse(fam));return {kept,gems:O.save.gems,rst};});
  ok('a full reset keeps (raises) the restore stamp and is not undone by the next sync of the same family copy',R.kept&&R.gems===0,JSON.stringify(R));await P.context().close();}
 // 14 #6246 a new device opened while the server is down plays from an empty state; after the server is back the earlier diamonds, garden and bag are still there.
 //   404 = the static 404.html that answers /api/* when the Worker is past its limit (#6242): it must not be read as "the family has no save yet"
 for(const st of [404,500]){const EARLIER={v:4,t:1,gems:500,garden:{n:40,d:'2030-12-30',c:[1,2],s:40,w:0,a:0,k:9,kd:'2030-12-30'},bag:{h:['zz-a','zz-b']},ft:{gems:1e12,garden:1e12,bag:1e12}};
  KV.set(FIX,JSON.stringify(EARLIER));OUT=st;const N=await mk();await N.goto(BASE()+'/');const up=()=>N.waitForFunction(()=>window.OREN&&window.TAL&&window.GARDEN,null,{timeout:20000});await up();await sleep(500);
  const play=()=>N.evaluate(()=>{const O=window.OREN;O.addGems(3);const g=window.GARDEN.get();g.n+=1;O.save.bag={h:['zz-new']};O.persist();});
  await play();await sleep(2000);await N.reload();await up();await play();await sleep(2000);
  ok('outage '+st+': the empty new device played and the family copy is unchanged',await N.evaluate(()=>window.OREN.save.gems===6)&&KV.get(FIX)===JSON.stringify(EARLIER));
  OUT=0;const kv=()=>JSON.parse(KV.get(FIX));for(let i=0;i<150&&KV.get(FIX)===JSON.stringify(EARLIER);i++)await sleep(100);await sleep(1000);
  const kept=x=>x.gems===500&&!!x.garden&&x.garden.n>=40&&x.garden.k===9&&!!x.bag&&['zz-a','zz-b'].every(i=>x.bag.h.includes(i));
  ok('outage '+st+': server back, the earlier diamonds, garden and bag are still in the family copy',kept(kv()),JSON.stringify([kv().gems,kv().garden,kv().bag]));
  const d=await N.evaluate(()=>JSON.parse(JSON.stringify(window.OREN.save)));ok('outage '+st+': and the new device now has them',kept(d),JSON.stringify([d.gems,d.garden,d.bag]));await N.context().close();}
 await b.close();srv.close();L.finish('savesafe',res);})();
