/* #1110 GitHub webhooks: POST /api/gh-webhook stores ONE small row (event, repo, action, number: never the payload), #5818 at most one a minute,
   after the X-Hub-Signature-256 HMAC (Pages secret GH_WEBHOOK_SECRET). GET /api/gh-events?since=<id> (CONSOLE_READ_KEY) lets the PC read them. */
const GH_SQL="CREATE TABLE IF NOT EXISTS gh_events(id INTEGER PRIMARY KEY AUTOINCREMENT,delivery TEXT UNIQUE,event TEXT NOT NULL,repo TEXT,action TEXT,num INTEGER,at INTEGER);";
/* #5818 the PC only asks once a minute "did anything come?" (ghwebhook.py), so a delivery within GH_GAP_MS of the last stored one writes nothing: a stored row costs about 5 of
   the account's 100,000 free D1 row writes a day. What such a delivery changed is read by the next refresh, at most 2 min later (SLOW_S). */
const ghDbs=new WeakSet(),GH_GAP_MS=60000;
async function ghSigOk(secret,raw,header){
 const m=/^sha256=([a-f0-9]{64})$/.exec(header||'');if(!m||!secret)return false;
 const k=await crypto.subtle.importKey('raw',new TextEncoder().encode(secret),{name:'HMAC',hash:'SHA-256'},false,['sign']);
 const sig=new Uint8Array(await crypto.subtle.sign('HMAC',k,raw));
 const want=m[1];let d=0;for(let i=0;i<32;i++)d|=sig[i]^parseInt(want.substr(i*2,2),16);return d===0;/* constant time */}
async function ghHookApi(req,env,u){
 if(!env.DB)return J({error:'no db'},503);
 if(!ghDbs.has(env.DB)){if(env.DB.exec)await env.DB.exec(GH_SQL);ghDbs.add(env.DB);}
 if(u.pathname==='/api/gh-events'){
  if(req.method!=='GET')return J({error:'method'},405);
  if(!(await conAuth(req,env.CONSOLE_READ_KEY)))return J({error:'forbidden'},403);
  const since=parseInt(u.searchParams.get('since')||'0',10)||0;
  const rows=((await env.DB.prepare('SELECT id,event,repo,action,num,at FROM gh_events WHERE id>? ORDER BY id LIMIT 200').bind(since).all()).results)||[];
  return J({events:rows});}
 if(req.method!=='POST')return J({error:'method'},405);
 if(!env.GH_WEBHOOK_SECRET)return J({error:'not configured'},503);
 const raw=new Uint8Array(await req.arrayBuffer());if(raw.length>2000000)return J({error:'too big'},413);
 if(!(await ghSigOk(env.GH_WEBHOOK_SECRET,raw,req.headers.get('x-hub-signature-256'))))return J({error:'bad signature'},401);
 let o;try{o=JSON.parse(new TextDecoder().decode(raw));}catch(e){return J({error:'bad json'},400);}
 const ev=String(req.headers.get('x-github-event')||'').slice(0,40),dl=String(req.headers.get('x-github-delivery')||'').slice(0,64);
 if(!/^[\w.-]+$/.test(ev)||!/^[\w-]+$/.test(dl))return J({error:'bad headers'},400);
 const repo=o&&o.repository&&typeof o.repository.full_name==='string'?o.repository.full_name.slice(0,100):null;
 const n=o&&(o.number||(o.issue&&o.issue.number)||(o.pull_request&&o.pull_request.number))||null;
 const now=Date.now(),last=await env.DB.prepare('SELECT at FROM gh_events ORDER BY id DESC LIMIT 1').bind().first();
 if(last&&now-last.at<GH_GAP_MS&&now>=last.at)return J({ok:true,stored:false});
 await env.DB.prepare('INSERT OR IGNORE INTO gh_events(delivery,event,repo,action,num,at) VALUES(?,?,?,?,?,?)').bind(dl,ev,repo,typeof o.action==='string'?o.action.slice(0,40):null,Number.isInteger(n)?n:null,now).run();
 await env.DB.prepare('DELETE FROM gh_events WHERE id<(SELECT MAX(id) FROM gh_events)-1000').run();
 return J({ok:true});}
