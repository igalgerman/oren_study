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
 await b.close();srv.close();L.finish('savesafe',res);})();
