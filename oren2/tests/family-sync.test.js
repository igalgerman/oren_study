// Website mode: every device shares one fixed family save (no codes or links) through a fake /api/save server; an old per-device family id is merged in once.
const L = require('./lib');
const http=require('http'),fs=require('fs'),path=require('path');const {chromium}=require('playwright');const sleep=ms=>new Promise(r=>setTimeout(r,ms));
const PUB=path.join(L.ROOT,'cf','public');const KV=new Map();let HOLD=0,HQ=[],XC=false,puts=0,oks=0,FAILN=0,FAILST=500,FAILB='{}';const DIAGS=[];
const srv=http.createServer(async(q,r)=>{const m=/^\/api\/save\/([a-f0-9]{32})$/.exec(q.url);
  if(m){if(q.method==='GET'){const v=KV.get(m[1]);const go=()=>{r.writeHead(v?200:404,{'content-type':'application/json'});r.end(v||'{}');};if(XC)setTimeout(go,300);else go();return;}
    if(q.method==='PUT'){let b='';q.on('data',c=>b+=c);q.on('end',()=>{const land=()=>{if(HOLD){HQ.push(()=>land2());return;}land2();};const land2=()=>{puts++;if(FAILN>0){FAILN--;r.writeHead(FAILST,{'content-type':'application/json'});return r.end(FAILB);}oks++;KV.set(m[1],b);r.end('{"ok":true}');};if(XC&&b.includes('"daily":61'))setTimeout(land,1200);else land();});return;}}
  if(q.url==='/api/diag'&&q.method==='POST'){let b='';q.on('data',c=>b+=c);q.on('end',()=>{DIAGS.push(JSON.parse(b));r.end('{"ok":true}');});return;}
  const f=path.join(PUB,q.url==='/'?'index.html':q.url.split('?')[0].split('#')[0]);if(fs.existsSync(f)){r.end(fs.readFileSync(f));}else{r.writeHead(404);r.end();}}).listen(0);const BASE=()=>'http://localhost:'+srv.address().port;
const res=[];const ok=(n,c,i='')=>res.push((c?'PASS ':'FAIL ')+n+(i?' — '+i:''));
// #1424: an injected setT must use the page clock (tests/mute.js starts it at 10:00), never node's real clock: the mix gave a ~7 h gap at night (#1492)
{const bad=fs.readFileSync(__filename,'utf8').split('\n').filter(l=>new RegExp('setT\\s*=\\s*\\(?\\s*Date'+'\\.now').test(l));ok('every injected setT uses the page clock, not node Date.now()',!bad.length,bad.map(l=>l.trim().slice(0,80)).join(' | '));}
const FIX='a0a0a0a0a0a0a0a0a0a0a0a0a0a0a0a0',OLD='0123456789abcdef0123456789abcdef';
(async()=>{const b=await chromium.launch();const init=()=>{window.__fast=true;window.__famGap=0;window.__famVerify=1e9;};
 const A=await (await b.newContext({viewport:{width:1366,height:768}})).newPage();await A.addInitScript(init);const errs=[];A.on('pageerror',e=>errs.push('A '+e.message));
 await A.goto(BASE()+'/');await A.waitForFunction(()=>window.OREN&&window.OREN.family,null,{timeout:20000});await sleep(500);
 const fid=await A.evaluate(()=>window.OREN.family);ok('device A uses the one fixed family save',fid===FIX,fid);ok('saved to server',KV.has(fid));
 await A.evaluate(()=>{const O=window.OREN,T=window.TAL;O.save.story.intro=1;O.save.mixIntro=1;O.save.mix={c:3,s:2};O.save.gems=33;O.save.s['add-0-0']=3;T.S().prof={an:'owl',col:'#4fae4f',love:'music'};O.persist();});await sleep(2500);
 // #1424: wait until no device uploads any more (no PUT for 2.5 s): two uploads that start together both read the old family copy and the older lands last (last write wins; the page's own re-check famVerify is off in tests)
 const quiet=async()=>{let p=puts,t=Date.now();let i=0;for(;i<200&&Date.now()-t<2500;i++){await sleep(100);if(puts!==p){p=puts;t=Date.now();}}if(i>=200)console.log('quiet(): gave up after the 20 s cap, uploads still running (puts='+puts+')');};
 // device B (parent's phone, empty storage) just opens the site
 const B=await (await b.newContext({viewport:{width:390,height:844},isMobile:true,hasTouch:true})).newPage();await B.addInitScript(init);B.on('pageerror',e=>errs.push('B '+e.message));
 await B.goto(BASE()+'/');await B.waitForFunction(()=>window.OREN&&window.OREN.family&&window.OREN.save.gems===33,null,{timeout:20000}).catch(()=>{});await sleep(300);
 const rb=await B.evaluate(()=>({f:window.OREN.family,g:window.OREN.save.gems,s:window.OREN.save.s['add-0-0'],p:window.TAL.S().prof&&window.TAL.S().prof.an,mi:window.OREN.save.mixIntro,mix:window.OREN.save.mix,hash:location.hash}));
 ok('#1565 device B gets the Mixer opening flag (shown once per family) and the story position',rb.mi===1&&rb.mix&&rb.mix.c===3&&rb.mix.s===2,JSON.stringify([rb.mi,rb.mix]));
 ok('device B joined same family and sees the kid progress',rb.f===fid&&rb.g===33&&rb.s===3&&rb.p==='owl',JSON.stringify(rb));
 // parent on B: set password + time limit
 await L.noCoach(B);await B.evaluate(()=>window.OREN.showMap());await sleep(300);await B.evaluate(()=>window.TAL_parentGate());await B.fill('#pw1','abcd');await B.fill('#pw2','abcd');await B.keyboard.press('Enter');await sleep(300);
 await B.evaluate(()=>window.TAL.parentPanel('set'));await sleep(200);{const t=await B.textContent('#sPar');ok('no family code or link in settings',!t.includes('#f=')&&!t.includes('מכשירים נוספים'));}
 await B.evaluate(()=>{window.TAL.parentPanel('time');});await sleep(200);await B.evaluate(()=>document.querySelectorAll('#sPar details').forEach(d=>d.open=true));await B.locator('#sPar .psec',{hasText:'הגבלה קבועה'}).locator('.pchip',{hasText:/^45$/}).click();await sleep(2500);await quiet();
 // meanwhile A keeps playing (newer saves)
 await A.evaluate(()=>{const O=window.OREN;O.save.gems=40;O.persist();});await sleep(2500);
 await A.evaluate(()=>window.OREN.famPull());await sleep(800);for(let i=0;i<5&&!(await A.evaluate(()=>(window.TAL.S().set.lim||{}).daily===45));i++){/* #3113 under parallel load the pull can land late: pull again */await A.evaluate(()=>window.OREN.famPull());await sleep(800);}
 const ra=await A.evaluate(()=>({lim:(window.TAL.S().set.lim||{}).daily,pw:!!window.TAL.S().set.pw,g:window.OREN.save.gems}));
 ok('parent change on B reaches A and is not overwritten by A playing',ra.lim===45&&ra.pw&&ra.g===40,JSON.stringify(ra));
 await B.evaluate(()=>window.OREN.famPull());await sleep(800);ok('B sees A latest gems',await B.evaluate(()=>window.OREN.save.gems)===40);
 // #683 words from his own life: typed on the parent's phone B, they reach the family copy and device A; delete removes them from the family copy and from A
 {const W1='פלונמוס',W2='קישואונים';await B.evaluate(()=>window.TAL.parentPanel('words'));await sleep(200);
  await B.evaluate(([a,c])=>{const d=document.querySelector('#sPar details[open]');const i=d.querySelectorAll('input');i[1].value=a;i[2].value=c;[...d.querySelectorAll('button')].find(x=>/שמירה/.test(x.textContent)).click();},[W1,W2]);await sleep(2500);
  await A.evaluate(()=>window.OREN.famPull());await sleep(800);
  ok('#683 words saved on B are in the family copy and reach A',(KV.get(fid)||'').includes(W1)&&await A.evaluate(w=>((window.TAL.S().set.words)||{}).p===w,W1));
  ok('#683 a pull that brings words also writes them to A browser storage (it matches the family copy)',await A.evaluate(w=>(localStorage.getItem('oren4-v1')||'').includes(w),W1));
  await A.evaluate(()=>localStorage.setItem('oren4-v1',JSON.stringify(window.OREN.save)));// A's storage holds the words as after any save on A, so the check below stands without the pull's own write
  await B.evaluate(()=>{const b=[...document.querySelectorAll('#sPar details[open] button')].find(x=>/למחוק/.test(x.textContent));b.click();});await sleep(100);
  await B.evaluate(()=>{const b=[...document.querySelectorAll('#sPar details[open] button')].find(x=>/בטוחים/.test(x.textContent));b.click();});await sleep(2500);
  // tester T3: A stays idle on home; after the delete ONLY a family pull on A, no other action that would save
  await A.evaluate(()=>window.OREN.famPull());await sleep(800);
  const kvAfter=KV.get(fid)||'';
  ok('#683 delete removes the words from the family copy',!kvAfter.includes(W1)&&!kvAfter.includes(W2),kvAfter.includes(W1)?'still there':'');
  ok('#683 delete reaches device A by the pull alone (its save and its browser storage)',await A.evaluate(([a,c])=>!window.TAL.S().set.words&&!localStorage.getItem('oren4-v1').includes(a)&&!localStorage.getItem('oren4-v1').includes(c),[W1,W2]));}
 // #683: the other merge path: A uploads its play, the upload first merges the family copy (a delete made meanwhile) and must clear A's browser storage too
 {const W3='זיקוקונית',kv=()=>JSON.parse(KV.get(fid));await quiet();let o=kv();o.set=Object.assign({},o.set,{words:{p:W3}});o.setT=await A.evaluate(()=>Date.now());/* the page clock (tests/mute.js starts it at 10:00), not the node clock */KV.set(fid,JSON.stringify(o));
  await A.evaluate(()=>window.OREN.famPull());await A.evaluate(()=>localStorage.setItem('oren4-v1',JSON.stringify(window.OREN.save)));const had=await A.evaluate(w=>(localStorage.getItem('oren4-v1')||'').includes(w),W3);
  o=kv();delete o.set.words;o.setT=(await A.evaluate(()=>Date.now()))+60000;KV.set(fid,JSON.stringify(o));
  await A.evaluate(()=>{const O=window.OREN;O.save.gems=41;O.persist();});for(let i=0;i<80&&kv().gems!==41;i++)await sleep(100);
  ok('#683 a delete merged by A own upload also leaves A browser storage without the words',had&&kv().gems===41&&await A.evaluate(w=>!window.TAL.S().set.words&&!(localStorage.getItem('oren4-v1')||'').includes(w),W3),'had='+had);}
 // #41: play time reaches the parent's phone after ONE 15 s tick (not only every 60 s)
 await A.evaluate(()=>{document.querySelector('#hud').hidden=false;window.OREN.timeTick();});
 // #540: wait (up to ~10 s) until the upload has landed in the fake KV, not a fixed sleep that is too short under load
 {const kvT=()=>{const d=KV.get(fid);return d?((JSON.parse(d).time||{})):{};};for(let i=0;i<100;i++){const [d,v]=await A.evaluate(()=>{const d=window.OREN.today();return [d,window.TAL.S().time[d]|0];});if((kvT()[d]|0)===v)break;await sleep(100);}}
 const tA=await A.evaluate(()=>{const d=window.OREN.today();return [d,window.TAL.S().time[d]|0];});
 ok('one play tick is uploaded to the family save',tA[1]>=15&&((JSON.parse(KV.get(fid)).time||{})[tA[0]]|0)===tA[1],JSON.stringify(tA));
 await B.evaluate(()=>{window.__synced=0;window.OREN.on('synced',()=>window.__synced++);});await B.evaluate(()=>window.OREN.famPull());
 await B.waitForFunction(a=>(window.TAL.S().time[a[0]]|0)>=a[1],tA,{timeout:10000}).catch(()=>{});
 {const r=await B.evaluate(a=>({t:window.TAL.S().time[a[0]]|0,sy:window.__synced,sv:(window.OREN.save.time||{})[a[0]]|0}),tA);ok('phone B gets the play time',r.t>=tA[1],JSON.stringify(r)+JSON.stringify(tA));}
 // parent sandbox on B must not reach the server
 const before=KV.get(fid);await B.evaluate(()=>{window.TAL.parentPanel('try');});await B.locator('#sPar .bigbtn',{hasText:'לשחק כהורה'}).click();await sleep(300);await B.evaluate(()=>{window.OREN.save.gems=999;window.OREN.persist();});await sleep(2000);
 ok('parent sandbox never uploads',JSON.parse(KV.get(fid)).gems!==999);
 // a failing save (e.g. KV daily limit) is retried with a short backoff and noted for the parent, not lost
 FAILN=2;await A.evaluate(()=>{window.__famRetry=50;window.__fast=false;const O=window.OREN;O.save.gems=51;O.persist();});
 await A.waitForFunction(()=>true);for(let i=0;i<60&&JSON.parse(KV.get(fid)).gems!==51;i++)await sleep(100);
 ok('failed save is retried until it works',JSON.parse(KV.get(fid)).gems===51&&FAILN===0,String(FAILN));
 ok('failed save is noted in the parent problem log',await A.evaluate(()=>(window.OREN.save.iss||[]).some(x=>x.k==='sync')));
 ok('a save that recovers sends no diagnostics report',DIAGS.length===0,String(DIAGS.length));
 // #349: an outage (the save fails 3 times while the kid keeps playing) is ONE problem for the parent; the backoff retries carry the newest data, no extra writes
 {const cnt=()=>A.evaluate(()=>((window.OREN.save.iss||[]).find(x=>x.k==='sync'&&x.d===window.OREN.today())||{n:0}).n);
  const n0=await cnt(),p0=puts,o0=oks;FAILN=3;
  for(let i=0;i<6;i++){await A.evaluate(g=>{const O=window.OREN;O.save.gems=g;O.persist();},60+i);await sleep(150);}
  for(let i=0;i<80&&JSON.parse(KV.get(fid)).gems!==65;i++)await sleep(100);await sleep(1000);
  const n1=await cnt();
  ok('outage: the newest data is saved once, retries add no extra writes',JSON.parse(KV.get(fid)).gems===65&&FAILN===0&&oks-o0===1&&puts-p0===4,JSON.stringify({g:JSON.parse(KV.get(fid)).gems,FAILN,ok:oks-o0,puts:puts-p0}));
  ok('outage: counted once, not once per retry or per new save',n1-n0===1,n0+'->'+n1);
  await A.evaluate(()=>window.TAL.parentPanel('iss'));await sleep(300);
  const pc=await A.evaluate(()=>[...document.querySelectorAll('#sPar .piss .prow')].filter(r=>r.textContent.includes('השמירה לענן')).map(r=>r.querySelector('.pc').textContent));
  ok('parent panel shows the real failure count',pc.length===1&&pc[0]==='×'+n1,JSON.stringify(pc));
  await A.evaluate(()=>window.TAL.closePanel?window.TAL.closePanel():window.OREN.showMap());await sleep(200);
  FAILN=1;await A.evaluate(()=>{const O=window.OREN;O.save.gems=66;O.persist();});
  for(let i=0;i<60&&JSON.parse(KV.get(fid)).gems!==66;i++)await sleep(100);await sleep(300);
  ok('a new outage after a good save counts again',JSON.parse(KV.get(fid)).gems===66&&await cnt()===n1+1,String(await cnt()));}
 // #129: all retries fail (server write limit) -> the real reason is noted and ONE diag record (rolling log + DOM snapshot) is sent
 FAILN=99;FAILST=503;FAILB='{"error":"store"}';await A.evaluate(()=>{const O=window.OREN;O.save.gems=52;O.persist();});
 for(let i=0;i<80&&!DIAGS.length;i++)await sleep(100);await sleep(1500);
 {const d=DIAGS[0]||{};const L=d.log||[];
  ok('all retries failed: one diag record',DIAGS.length===1,String(DIAGS.length));
  ok('diag has the family id and the rolling log (endpoint, status, retry count, error)',d.fam===fid&&L.length>=5&&L.filter(x=>x.st===503).length>=5&&L.every(x=>x.t>0&&x.ep&&'rt' in x&&'e' in x)&&L.some(x=>x.rt===4),JSON.stringify(L.slice(-2)));
  ok('diag has the visible screen text, whole body under 18000',typeof d.snap==='string'&&d.snap.length>20&&!/<script|<body/i.test(d.snap)&&JSON.stringify(d).length<=18000,String((d.snap||'').length));
  const is=await A.evaluate(()=>(window.OREN.save.iss||[]).find(x=>x.k==='sync'&&x.d===window.OREN.today()));
  ok('parent log shows the server reason, not "no internet", and that a report was sent',is&&is.m==='full'&&is.r===1,JSON.stringify(is));
  // #349: still down after the fast retries: the kid keeps playing, but no save attempt per move (the next try waits for the backoff;
  // #612: the wait is capped at 12 x the first one = 1 min, here 600 ms, so 10 moves in 2 s give at most ~4 tries, not 10)
  const p1=puts;await A.evaluate(async()=>{const O=window.OREN;for(let i=0;i<10;i++){O.save.gems=53+i;O.persist();await new Promise(r=>setTimeout(r,200));}});
  ok('server still down: new saves wait for the backoff, no write per move',puts-p1<=4,String(puts-p1));
  const is2=await A.evaluate(()=>(window.OREN.save.iss||[]).find(x=>x.k==='sync'&&x.d===window.OREN.today()));
  ok('one long outage stays one problem',is2&&is2.n===is.n,JSON.stringify([is.n,is2&&is2.n]));}
 FAILN=0;FAILST=500;FAILB='{}';await A.evaluate(()=>{window.__fast=true;dispatchEvent(new Event('online'));});
 // device C still has an old per-device family id: its old remote save and its local save are merged into the fixed one, once
 KV.set(OLD,JSON.stringify({v:4,t:1,s:{'sub-0-0':2},m:{},seen:{},story:{},rq:[],days:['2026-01-02']}));
 const C=await (await b.newContext({viewport:{width:1366,height:768}})).newPage();
 await C.addInitScript(o=>{if(!sessionStorage.getItem('seeded')){sessionStorage.setItem('seeded',1);localStorage.setItem('oren4-family',o);localStorage.setItem('oren4-v1',JSON.stringify({v:4,t:2,s:{'mul-0-0':1},m:{},seen:{},story:{intro:1},rq:[],days:[]}));}},OLD);await C.addInitScript(init);C.on('pageerror',e=>errs.push('C '+e.message));
 await C.goto(BASE()+'/');await C.waitForFunction(()=>window.OREN&&window.OREN.family,null,{timeout:20000});await sleep(1500);
 const fx=JSON.parse(KV.get(FIX)||'{}');const rc=await C.evaluate(()=>({f:window.OREN.family,ls:localStorage.getItem('oren4-family'),g:window.OREN.save.gems}));
 ok('old family id: old save + local save merged into the fixed one',fx.s&&fx.s['sub-0-0']===2&&fx.s['mul-0-0']===1&&fx.s['add-0-0']===3&&rc.f===FIX&&rc.ls===FIX,JSON.stringify({s:fx.s,rc}));
 const p0=puts;await C.reload();await C.waitForFunction(()=>window.OREN&&window.OREN.family,null,{timeout:20000});await sleep(800);
 ok('migration happens once (old id forgotten)',await C.evaluate(()=>localStorage.getItem('oren4-family'))===FIX&&puts-p0<=2);
 ok('writes stay modest',puts<40,String(puts));ok('no errors',!errs.length,errs.join('|'));

 // #1408: defaults added to save.set are not an edit: no new setT, so a parent setting made meanwhile is never overtaken
 {const mk=async(vp)=>{const pg=await (await b.newContext({viewport:vp})).newPage();await pg.addInitScript(init);pg.on('pageerror',e=>errs.push('X '+e.message));return pg;};
  const kv=()=>JSON.parse(KV.get(fid));const stT=pg=>pg.evaluate(()=>+window.OREN.save.setT||0);
  // the #683 tests above left future-dated setT values (+60 s) on the devices and the copy: start this block from a plain one
  {const o=kv();o.setT=1;KV.set(fid,JSON.stringify(o));await B.evaluate(()=>window.OREN.parentPlay(false));for(const pg of [A,B])await pg.evaluate(()=>{window.OREN.save.setT=1;});}
  const E=await mk({width:1366,height:768});await E.goto(BASE()+'/');await E.waitForFunction(()=>window.OREN&&window.OREN.family,null,{timeout:20000});await sleep(1500);
  // 2: the default-creating reads + persist after the settle never change setT
  const t0=await stT(E);
  await E.evaluate(()=>{const O=window.OREN,T=window.TAL;const s=T.S().set;delete s.offA;delete s.offW;delete s.grad;O.persist();});
  await E.evaluate(()=>{const T=window.TAL;T.S().set.offA=T.S().set.offA||{};T.S().set.grad=T.S().set.grad||{on:0,every:2,base:0,extra:0,order:null,seen:0};window.OREN.persist();});
  ok('#1408 default keys added to save.set do not bump setT',await stT(E)===t0,t0+' -> '+await stT(E));
  await quiet();// #1424: E's own uploads from step 2 must land first, or they cross with B's upload (both read the old copy, the older lands last)
  // 1: parent edit on B right after device E loaded and (re)created defaults: E keeps B's value, family copy has it
  await B.evaluate(()=>{window.TAL.S().set.lim=Object.assign(window.TAL.S().set.lim||{},{daily:37});window.OREN.persist();});
  // #1424: B's upload must LAND before E persists. Two uploads that start together (E's persist right after B's) both read the old family copy and the
  // older one lands last (seen 1 ms apart in CI: the copy kept 45, B kept 37, nothing uploads it again): a different race, not what this check proves.
  // E has not pulled yet, so its own upload still has to merge B's newer set instead of overwriting it.
  for(let i=0;i<200&&kv().set.lim.daily!==37;i++)await sleep(100);
  await E.evaluate(()=>{const T=window.TAL;delete T.S().set.grad;T.S().set.grad={on:0,every:2,base:0,extra:0,order:null,seen:0};window.OREN.persist();});
  await sleep(2500);
  await E.evaluate(()=>window.OREN.famPull());await B.evaluate(()=>window.OREN.famPull());await sleep(800);
  const lims=[await E.evaluate(()=>window.TAL.S().set.lim.daily),await B.evaluate(()=>window.TAL.S().set.lim.daily),kv().set.lim.daily];
  ok('#1408 parent limit set right after a device loaded reaches it, stays on B and is in the family copy',lims.every(x=>x===37),JSON.stringify(lims));
  // 3: a set taken from the family copy that lacks default keys: persist keeps its setT
  {const o=kv();const sset=JSON.parse(JSON.stringify(o.set));delete sset.offA;delete sset.offW;delete sset.grad;sset.lim={daily:41};o.set=sset;o.setT=(await E.evaluate(()=>Date.now()))+90000;KV.set(fid,JSON.stringify(o));
   await E.evaluate(()=>window.OREN.famPull());await sleep(500);await E.evaluate(()=>{window.TAL.S().set.offA=window.TAL.S().set.offA||{};window.TAL.S().set.grad=window.TAL.S().set.grad||{on:0,every:2,base:0,extra:0,order:null,seen:0};window.OREN.persist();});
   ok('#1408 after taking a newer set that lacks defaults, persist keeps the family setT',await stT(E)===o.setT,await stT(E)+' vs '+o.setT);}
  // 4: a real edit made before the first successful pull (offline start) still bumps setT and reaches the other device
  await quiet();// #1424: same for F's upload
  {const o=kv();o.setT=1;KV.set(fid,JSON.stringify(o));for(const pg of [A,E,B])await pg.evaluate(()=>{window.OREN.save.setT=1;});
   await quiet();
   const F=await (await b.newContext({viewport:{width:1366,height:768}})).newPage();await F.addInitScript(init);let g=0;await F.route('**/api/save/*',r=>{if(r.request().method()==='GET'&&g++<1)return r.abort();return r.continue();});
   await F.goto(BASE()+'/');await F.waitForFunction(()=>window.OREN&&window.OREN.save,null,{timeout:20000});await sleep(1500);
   const before=await stT(F);await F.evaluate(()=>{window.TAL.S().set.lim=Object.assign(window.TAL.S().set.lim||{},{daily:55});window.OREN.persist();});
   ok('#1408 a real edit bumps setT even before the first pull',await stT(F)>before);
   await F.evaluate(()=>dispatchEvent(new Event('online')));for(let i=0;i<80&&kv().set.lim.daily!==55;i++)await sleep(250);
   for(let i=0;i<8;i++){await B.evaluate(()=>window.OREN.famPull());await sleep(800);if(await B.evaluate(()=>window.TAL.S().set.lim.daily)===55)break;}
   const v=[kv().set.lim.daily,await B.evaluate(()=>window.TAL.S().set.lim.daily)];ok('#1408 the offline-start edit reaches the family copy and the other device',v[0]===55&&v[1]===55,JSON.stringify(v));}
  await quiet();
  // 5: an edit TO 0 is a real edit (missing = on, 0 = off): the parent turns auto-read off / hi off, setT goes up and the other device takes it
  {const o=kv();o.setT=1;KV.set(fid,JSON.stringify(o));await B.evaluate(()=>window.OREN.famPull());await sleep(500);
   for(const pg of [E,B])await pg.evaluate(()=>{const s=window.TAL.S().set;delete s.autoRead;if(s.rh)delete s.rh.hi;else s.rh={ans:1};window.OREN.settleSet();window.OREN.save.setT=1;});
   const t1=await stT(B);await B.evaluate(()=>{const s=window.TAL.S().set;s.autoRead=0;s.rh=s.rh||{};s.rh.hi=0;window.OREN.persist();});
   ok('#1408 an edit to 0 (autoRead=0, rh.hi=0) bumps setT',await stT(B)>t1,t1+' -> '+await stT(B));
   for(let i=0;i<200&&kv().set.autoRead!==0;i++)await sleep(100);
   await E.evaluate(()=>window.OREN.famPull());await sleep(800);
   const z=await E.evaluate(()=>({a:window.TAL.S().set.autoRead,h:(window.TAL.S().set.rh||{}).hi,r:window.OREN.readHelp().auto}));
   ok('#1408 the other device takes autoRead=0 and rh.hi=0 (not overtaken by its own defaults)',z.a===0&&z.h===0&&!z.r,JSON.stringify(z));}}
 // #1434 (5 ms apart, so the old code would stamp a later setT) a device with the old set.msg key drops it WITHOUT stamping a new setT: its stale settings must never beat the parent's newer password
 {const r=await A.evaluate(async()=>{const O=window.OREN,T=window.TAL,H=window.HEALTH;T.S().set.msg='old';O.persist();const t0=O.save.setT;T.S().set.msg='old';await new Promise(z=>setTimeout(z,5));H.dropMsg();return {t0,t1:O.save.setT,has:'msg' in T.S().set};});
  ok('#1434 dropping the old set.msg key does not bump setT (a stale device cannot overwrite the parent password)',!r.has&&r.t1===r.t0,JSON.stringify(r));}
 // #1433: two uploads cross (both read the same old family copy; the older one lands last): the newer parent setting must survive
 {const kv=()=>JSON.parse(KV.get(fid));await quiet();
  {const o=kv();o.setT=1;KV.set(fid,JSON.stringify(o));for(const pg of [A,B])await pg.evaluate(()=>{window.OREN.save.setT=1;});}
  for(const pg of [A,B])await pg.evaluate(()=>{window.__famVerify=1500;});// only this check needs the re-check after an upload (the others reset setT by hand)
  XC=true;
  await A.evaluate(()=>{window.TAL.S().set.lim=Object.assign(window.TAL.S().set.lim||{},{daily:61});window.OREN.persist();window.OREN.save.setT=9e12+1;});
  await sleep(30);
  await B.evaluate(()=>{window.TAL.S().set.lim=Object.assign(window.TAL.S().set.lim||{},{daily:62});window.OREN.persist();window.OREN.save.setT=9e12+2;});
  await quiet();XC=false;
  await A.evaluate(()=>window.OREN.famPull());await B.evaluate(()=>window.OREN.famPull());await sleep(800);
  const v=[kv().set.lim.daily,await A.evaluate(()=>window.TAL.S().set.lim.daily),await B.evaluate(()=>window.TAL.S().set.lim.daily)];
  ok('#1433 two crossing uploads: the newer parent setting survives on the family copy and on both devices',v.every(x=>x===62),JSON.stringify(v));}
 // #1325 (note from PR #1404) A/B story mixer over the fake server: A advances save.mix, B gets it after famPull, a stale upload from B does not pull it back
 {const kv=()=>JSON.parse(KV.get(fid)||'{}');await quiet();await A.evaluate(()=>{const O=window.OREN;O.save.mix={c:6,s:3};O.persist();});await quiet();
  await B.evaluate(()=>window.OREN.famPull());await sleep(800);
  const gotB=await B.evaluate(()=>JSON.stringify(window.OREN.save.mix));
  ok('#1325 A/B: the story position A advanced to reaches B after famPull',gotB==='{"c":6,"s":3}',gotB);
  await B.evaluate(()=>{const O=window.OREN;O.save.mix={c:4,s:1};O.save.gems=(O.save.gems|0)+1;O.persist();});await quiet();
  await A.evaluate(()=>window.OREN.famPull());await B.evaluate(()=>window.OREN.famPull());await sleep(800);
  const fin=[kv().mix,await A.evaluate(()=>window.OREN.save.mix),await B.evaluate(()=>window.OREN.save.mix)].map(x=>JSON.stringify(x));
  ok('#1325 A/B: a stale upload from B does not pull the story back (family copy, A and B stay at the further position)',fin.every(x=>x==='{"c":6,"s":3}'),fin.join(' | '));}
 // #3141 two devices upload at the same moment, no quiet() and the page's own re-check (famVerify) ON: the older upload lands last, the newer change per field still wins
 {const kv=()=>JSON.parse(KV.get(fid)||'{}');await quiet();
  const on=pg=>pg.evaluate(()=>{window.__famVerify=300;});await on(A);await on(B);
  await A.evaluate(()=>window.OREN.famPull());await B.evaluate(()=>window.OREN.famPull());await sleep(800);await quiet();
  {const o=kv();o.setT=1;KV.set(fid,JSON.stringify(o));for(const pg of [A,B])await pg.evaluate(()=>{window.OREN.save.setT=1;});}// the #1433 block above left a far-future setT
  HOLD=2;HQ=[];
  await Promise.all([A.evaluate(()=>{window.OREN.save.gems=(window.OREN.save.gems|0)+101;window.OREN.persist();}),B.evaluate(()=>{window.TAL.S().set.lim=Object.assign(window.TAL.S().set.lim||{},{daily:73});window.OREN.persist();})]);
  for(let i=0;i<100&&HQ.length<2;i++)await sleep(100);
  const two=HQ.length>=2;const q=HQ.splice(0);HOLD=0;for(const f of q.reverse())f();// the upload that arrived first lands last
  for(let i=0;i<60;i++){await sleep(250);const o=kv();if(o.set&&o.set.lim&&o.set.lim.daily===73&&o.gems>=134)break;}
  const o=kv(),gA=await A.evaluate(()=>window.OREN.save.gems);
  ok('#3141 two uploads started together: both were held, then landed in crossed order',two);
  ok('#3141 crossing uploads: the newer change of each field survives in the family copy (gems and parent limit)',o.gems===gA&&gA>=134&&o.set.lim.daily===73,JSON.stringify([o.gems,gA,o.set&&o.set.lim]));}
 // #6647 an answered message / reminder never returns after a grant from a device that had not seen the answer (set.rem is joined, not replaced with the newer set)
 {for(const c of b.contexts())await c.close();KV.delete(fid);const kv=()=>JSON.parse(KV.get(fid)||'{}'),kvRem=()=>((kv().set||{}).rem)||{};
  const till=async(f,n=80)=>{for(let i=0;i<n;i++){if(await f())return true;await sleep(100);}return false;};
  const open=async vp=>{const pg=await (await b.newContext({viewport:vp})).newPage();await pg.addInitScript(init);await pg.addInitScript(()=>{
    window.__health=true; // Enable reminders in an automated browser.
    // This scenario controls pull order. A timer must not give either device the other device's change early.
    window.__pullGap=1e9;
    window.__famTick=1e9;
  });pg.on('pageerror',e=>errs.push('R '+e.message));await pg.goto(BASE()+'/');await pg.waitForFunction(()=>window.OREN&&window.OREN.family,null,{timeout:20000});await L.noCoach(pg);return pg;};
  const K=await open({width:1366,height:768});await K.evaluate(()=>{const O=window.OREN;localStorage.setItem('oren4-played',O.today());O.save.story.intro=1;O.save.mixIntro=1;window.TAL.S().set.lim={daily:30,bed:0,today:null};O.persist();O.showMap();});await quiet();
  const P=await open({width:390,height:844});
  // The fake clocks start separately. Advance the parent clock from within its page so
  // a delay between browser commands cannot make the next settings change older than the kid's.
  const advanceParentClock=async()=>P.evaluate(min=>{
    const D=Date,g=Math.max(0,min-D.now());
    if(!g)return;
    const F=function(...a){return a.length?new D(...a):new D(D.now()+g);};
    F.prototype=D.prototype;F.UTC=D.UTC;F.parse=D.parse;F.now=()=>D.now()+g;window.Date=F;
  },Math.max(kv().setT||0,await K.evaluate(()=>Date.now()))+1);
  await P.evaluate(()=>window.OREN.famPull());await quiet();
  const panel=(tab,sel,re)=>P.evaluate(([t,s,r])=>{window.TAL.parentPanel(t);document.querySelectorAll('#sPar details').forEach(d=>d.open=true);const x=[...document.querySelectorAll('#sPar '+s)].find(e=>new RegExp(r).test(e.textContent));x.click();return x.textContent;},[tab,sel,re]);
  const send=async(sel,re)=>{const was=kvRem().t;await advanceParentClock();await panel('rem',sel,re);await till(()=>!!kvRem().t&&kvRem().t!==was);await quiet();await K.evaluate(()=>window.OREN.famPull());};
  const shown=()=>K.evaluate(()=>{window.HEALTH.idle();window.HEALTH.check();return !!document.querySelector('.hrem');});
  const answer=async sel=>{const up=await till(shown);if(up)await K.click(sel);return up;};
  const back=async()=>{await sleep(2500);return shown();};
  // time runs out on the kid's device, the parent gives 5 more minutes from a panel that has not pulled since before the answer
  const timeUp=async()=>{await K.evaluate(()=>{const O=window.OREN,s=window.TAL.S();document.querySelector('#hud').hidden=false;s.time=s.time||{};s.time[O.today()]=(s.time[O.today()]|0)+(window.TAL.limLeft().min+10)*60;O.persist();window.TAL.limCheck();});return till(()=>K.evaluate(()=>!!document.querySelector('.tlock')));};
  // The parent's page can learn the answer only by reading the family copy, and several of its timers read it. So its reads are
  // cut from before the kid answers until the parent presses the grant: then no pause, however long, lets it see the answer early.
  const noRead=r=>r.request().method()==='GET'?r.abort():r.continue();
  const grant=async()=>{const at=await P.evaluate(()=>(window.TAL.S().set.lim.today||{}).at||0);await advanceParentClock();await P.unroute('**/api/save/*',noRead);await panel('time','.bigbtn','יש לו עוד');const g=await P.evaluate(()=>window.TAL.S().set.lim.today.at);return g!==at&&await till(()=>((kv().set.lim.today)||{}).at===g)&&g;};
  const unlocked=g=>till(()=>K.evaluate(at=>
    (window.TAL.S().set.lim.today||{}).at===at&&!document.querySelector('.tlock'),g));
  const remOf=pg=>pg.evaluate(()=>window.TAL.S().set.rem||{});
  // order 1: the answer is in the family copy, then the parent's device (no pull) uploads the grant over it
  for(const [name,sel,re,btn,face] of [['ready message','.hready','.','.hmsg .hface >> nth=1','😊'],['water reminder','.bigbtn','לשתות מים','.hrem .hback',undefined]]){
   await send(sel,re);await P.route('**/api/save/*',noRead);const up=await answer(btn);await till(()=>!!kvRem().ok);await quiet();const locked=await timeUp();await quiet();
   const had=!!kvRem().ok,pOk=!!(await remOf(P)).ok;const g=await grant();await quiet();await K.evaluate(()=>window.OREN.famPull());
   const free=await unlocked(g),ret=await back(),r=[kvRem(),await remOf(P),await remOf(K)];
   ok('#6647 '+name+': parent uploads a grant over a family copy that has the answer: it arrives, unlocks, and the answer does not come back',up&&locked&&had&&!pOk&&!!g&&free&&!ret,JSON.stringify({up,locked,had,pOk,g,free,ret}));
   ok('#6647 '+name+': family copy, parent and kid keep ok and the face (order 1)',r.every(m=>m.ok===1&&m.f===face),JSON.stringify(r));
   await K.evaluate(()=>{const el=document.querySelector('.hrem');if(el)el.querySelector('.hface,.hback').click();});await quiet();await P.evaluate(()=>window.OREN.famPull());}
  // order 2: the kid's upload of the answer fails, the kid's device pulls the grant first
  {await send('.hready','.');await till(shown);const locked0=await shown();
   const cut=r=>r.request().method()==='PUT'?r.abort():r.continue();await K.route('**/api/save/*',cut);
   const up=await answer('.hmsg .hface >> nth=2');const locked=await timeUp();
   const had=!!kvRem().ok;const g=await grant();await quiet();await K.evaluate(()=>window.OREN.famPull());
   const free=await unlocked(g),ret=await back();
   await K.unroute('**/api/save/*',cut);await K.evaluate(()=>{const O=window.OREN;O.save.gems=(O.save.gems|0)+1;O.persist();O.famNow();});await till(()=>!!kvRem().ok);await quiet();await P.evaluate(()=>window.OREN.famPull());await sleep(500);
   const r=[kvRem(),await remOf(P),await remOf(K)];
   ok('#6647 the kid pulls a grant before the answer was uploaded: it arrives, unlocks, and the message does not come back',locked0&&up&&locked&&!had&&!!g&&free&&!ret,JSON.stringify({locked0,up,locked,had,g,free,ret}));
   ok('#6647 family copy, parent and kid keep ok and the face (order 2)',r.every(m=>m.ok===1&&m.f==='👍'),JSON.stringify(r));}
  // a newer message is never lost or marked by an older copy, and shows once
  {await send('.hready','אִמָּא');const up=await answer('.hmsg .hface >> nth=0');await quiet();const ret=await back();
   ok('#6647 the next message shows once on the kid device',up&&!ret&&kvRem().f==='❤️',JSON.stringify({up,ret,r:kvRem()}));
   const x=await K.evaluate(()=>{const O=window.OREN,S=window.TAL.S(),msg=(t,o)=>Object.assign({k:'msg',x:'m'+t,at:t,t,to:'kid',by:'x'},o);
    const run=(mine,his,newer)=>{S.set.rem=mine;const set=JSON.parse(JSON.stringify(S.set));if(his)set.rem=his;else delete set.rem;O.mergeIn({set,setT:(+O.save.setT||0)+(newer?1000:-1000)});const m=S.set.rem||{};return [m.t,m.ok||0,m.s||0,m.f||''].join();};
    const done={ok:1,s:1,f:'❤️'};
    return [run(msg(2000),msg(1000,done),1),run(msg(2000),null,1),run(msg(1000,done),msg(2000),0),run(msg(2000,done),msg(1000),0),run(msg(2000,{s:1}),msg(2000,{ok:1,f:'😂'}),1)];});
   const want=['2000,0,0,','2000,0,0,','2000,0,0,','2000,1,1,❤️','2000,1,1,😂'];
   ok('#6647 older copy (also one without a message) never loses or marks a newer message; same message keeps ok, s, f of both',JSON.stringify(x)===JSON.stringify(want),JSON.stringify(x));}
  ok('#6647 no errors',!errs.length,errs.join('|'));}
 await b.close();srv.close();L.finish('family-sync',res);})();
