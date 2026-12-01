// #1608 the child's progress is saved reliably on every device: reload keeps it, a failed/full local store is recorded and loses nothing,
// a first family read that fails is retried (a PC browser must not stay unsynced for the whole session), an older copy never overwrites newer progress.
const L = require('./lib');
const http=require('http'),fs=require('fs'),path=require('path');const {chromium}=require('playwright');const sleep=ms=>new Promise(r=>setTimeout(r,ms));
const PUB=path.join(L.ROOT,'cf','public');const KV=new Map();let GETFAIL=0;
const srv=http.createServer((q,r)=>{const m=/^\/api\/save\/([a-f0-9]{32})$/.exec(q.url);
  if(m){if(q.method==='GET'){if(GETFAIL>0){GETFAIL--;r.writeHead(500);return r.end('{}');}const v=KV.get(m[1]);r.writeHead(v?200:404,{'content-type':'application/json'});return r.end(v||'{}');}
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
  ok('every field of a live save has a merge rule',!live.filter(k=>!M[k]).length,live.filter(k=>!M[k]).join(','));
  ok('the formerly unmerged fields have a rule',need.every(k=>M[k]),need.filter(k=>!M[k]).join(','));}
 // 6 a two-device round trip of every field: empty second device gets it; a stale second device never overwrites a newer value
 {const X={gems:77,av:{hair:'black',skin:'light',shirt:'blue',pants:'olive',pet:'cat'},k:{x:1},bw:{x:1},tc:[1],made:{x:1},art:[{x:1}],tunes:[{x:1}],daily:{d:'2099-01-01',t:['a'],done:[0]},typ:{x:1},kpic:{x:1},jar:[{x:1}],mood:[{x:1}],prof:{an:'owl',col:'#4fae4f',love:'music'},arc:{x:1},togL:{x:1},ship:{x:1},garden:{x:1},bag:{x:1},
   frt:5e12,wrT:5e12,petMig:1,avOren:1,frtch:'p1',carryK:'c1',askw:['מילה'],mixw:{dog:3},mixs:{i:4,w:'dog'},gls:{d:'2099-01-01',i:['m1']},jw:{d:'2099-01-01',ids:['a','b'],done:[1,0],fin:0},frh:{read:{d:'2099-01-01',n:2,pd:'',pn:0}},
   s:{'zz-0':3},m:{zz:5},seen:{zz:1},story:{zz:1},days:['2099-01-01'],ans:900,ok:800,trains:7,sp:{zz:2},owned:{zz:1},lc:{zz:1},mixIntro:1};
  const kvAll=()=>JSON.parse(KV.get(FIX));const Bc=await mk();await Bc.goto(BASE()+'/');await Bc.waitForFunction(()=>window.OREN&&window.OREN.family,null,{timeout:20000});await sleep(400);
  // B is now "stale": it will not pull again while A changes everything
  await Bc.evaluate(()=>{window.OREN.famPull=()=>{};});
  await sleep(50);await A.evaluate(X=>{const O=window.OREN;for(const [k,v] of Object.entries(X)){if(k==='s'||k==='m'||k==='seen'||k==='story'||k==='sp'||k==='owned'||k==='lc')O.save[k]=Object.assign(O.save[k]||{},v);else if(k==='days')O.save.days=[...O.save.days,...v];else O.save[k]=v;}O.persist();},X);
  for(let i=0;i<100&&kvAll().gems!==77;i++)await sleep(100);
  // B (stale: did not see A's change) now plays something of its own and uploads
  await Bc.evaluate(()=>{const O=window.OREN;O.save.ans=(O.save.ans|0)+1;O.persist();});await sleep(300);
  await Bc.evaluate(()=>{const O=window.OREN;O.save.ans=(O.save.ans|0)+1;O.persist();});await sleep(3000);
  const k1=kvAll();const bad=Object.keys(X).filter(k=>{const v=k1[k];if(k==='s'||k==='m'||k==='seen'||k==='story'||k==='sp'||k==='owned'||k==='lc')return !v||Object.keys(X[k]).some(z=>!(z in v)&&JSON.stringify(v).indexOf(z)<0);if(k==='days')return !v.includes('2099-01-01');if(k==='ans'||k==='ok'||k==='trains')return (v|0)<X[k];if(k==='gls'||k==='jw'||k==='frh'||k==='mixw')return JSON.stringify(v).indexOf(JSON.stringify(X[k]).slice(1,12))<0&&!v;return JSON.stringify(v)!==JSON.stringify(X[k]);});
  ok('a stale second device upload does not overwrite or drop any field (every field kept in the family copy)',!bad.length,bad.join(','));
  // an empty (new) device gets every field
  const Cc=await mk();await Cc.goto(BASE()+'/');await Cc.waitForFunction(()=>window.OREN&&window.OREN.family,null,{timeout:20000});await sleep(500);
  const got=await Cc.evaluate(()=>JSON.parse(JSON.stringify(window.OREN.save)));
  const miss2=Object.keys(X).filter(k=>{const v=got[k];if(v==null)return true;if(k==='s'||k==='m'||k==='seen'||k==='story'||k==='sp'||k==='owned'||k==='lc')return Object.keys(X[k]).some(z=>!(z in v));if(k==='days')return !v.includes('2099-01-01');if(k==='ans'||k==='ok'||k==='trains')return (v|0)<X[k];return JSON.stringify(v)!==JSON.stringify(X[k]);});
  ok('an empty second device receives every field',!miss2.length,miss2.join(','));
  // the loose fields merge by their own rules
  const R=await Cc.evaluate(()=>{const O=window.OREN,sv=O.save;O.mergeIn({gls:{d:'2099-01-01',i:['m2']},jw:{d:'2099-01-01',ids:['a','b'],done:[0,1],fin:1},mixw:{dog:2,cat:1},frh:{read:{d:'2099-01-01',n:5,y:1}}});return {g:sv.gls.i.slice().sort(),j:sv.jw.done,jf:sv.jw.fin,w:sv.mixw,f:sv.frh.read.n};});
  ok('lists of a same-day field are joined, not replaced',R.g.join()==='m1,m2'&&R.j.join()==='1,1'&&R.jf===1&&R.w.dog===2&&R.w.cat===1&&R.f===5,JSON.stringify(R));
  await Bc.context().close();await Cc.context().close();}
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
 await b.close();srv.close();L.finish('savesafe',res);})();
