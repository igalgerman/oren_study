/* #869 owner console: questions + notices in D1, first answer wins. Two separate keys (Pages secrets, never in the repo):
   CONSOLE_PUSH_KEY creates/updates, CONSOLE_READ_KEY lists. One key opens only its own door. Answers and commands take no key (#5709): only the owner's own session.
   #866 exception, on purpose: /api/console/pc-watch takes only its own CONSOLE_WATCH_KEY, or the outside clock's CONSOLE_CLOCK_KEY (#5520, clock_worker.js) (#3503: the READ key gets 403 there) and WRITES one notice row (and sends the push) when the PC has been silent 30 min / is back; it can write nothing else. */
/* #3401 an update is owner-facing unless it is an agent alarm (the alarm push line, ALARM / NEEDS-ATTENTION / WATCHDOG lines): the agents handle those, they live in the journal and in the panel's one folded line */
const CON_AGENT_NOTICE=/^\s*(?:\u26a0\ufe0f?\s*\u05d4\u05ea\u05e8\u05d0\u05d4|ALARM\b|NEEDS-ATTENTION\b|WATCHDOG\b)/;
const CON_SQL="CREATE TABLE IF NOT EXISTS con_gen(id INTEGER PRIMARY KEY,n INTEGER);CREATE TABLE IF NOT EXISTS questions(repo TEXT NOT NULL,key TEXT NOT NULL,project TEXT,issue INTEGER,gates TEXT,text_he TEXT,options TEXT,recommended TEXT,asked_at INTEGER,answer TEXT,answered_at INTEGER,via TEXT,PRIMARY KEY(repo,key));CREATE INDEX IF NOT EXISTS idx_questions_answered ON questions(answered_at);CREATE TABLE IF NOT EXISTS notices(id INTEGER PRIMARY KEY AUTOINCREMENT,repo TEXT,project TEXT,at INTEGER,text_he TEXT,issue INTEGER);CREATE INDEX IF NOT EXISTS idx_notices_project ON notices(project,id);CREATE TABLE IF NOT EXISTS todos(key TEXT PRIMARY KEY,project TEXT NOT NULL,repo TEXT NOT NULL,issue INTEGER,kind TEXT NOT NULL,title_he TEXT NOT NULL,steps_he TEXT,\"check\" TEXT,status TEXT NOT NULL DEFAULT 'open',created_at INTEGER,done_at INTEGER,done_by TEXT,tap_at INTEGER,missing TEXT);CREATE INDEX IF NOT EXISTS idx_todos_status_created ON todos(status,created_at);CREATE TABLE IF NOT EXISTS console_msgs(id INTEGER PRIMARY KEY AUTOINCREMENT,kind TEXT NOT NULL,text_he TEXT NOT NULL,status TEXT NOT NULL DEFAULT 'draft',created_at INTEGER,sent_at INTEGER,issue INTEGER,title TEXT,reply TEXT,replied_at INTEGER,project TEXT,repo TEXT);CREATE TABLE IF NOT EXISTS console_projects(name TEXT PRIMARY KEY,repo TEXT NOT NULL,at INTEGER);CREATE TABLE IF NOT EXISTS pending_answers(repo TEXT NOT NULL,key TEXT NOT NULL,answer TEXT,quote TEXT,at INTEGER,until INTEGER,state TEXT NOT NULL DEFAULT 'pending',decision TEXT,decided_at INTEGER,PRIMARY KEY(repo,key));CREATE TABLE IF NOT EXISTS topics_view(id INTEGER PRIMARY KEY CHECK(id=1),at INTEGER,body TEXT);CREATE TABLE IF NOT EXISTS push_subs(endpoint TEXT PRIMARY KEY,p256dh TEXT NOT NULL,auth TEXT NOT NULL,at INTEGER);CREATE TABLE IF NOT EXISTS push_subs_key(endpoint TEXT PRIMARY KEY,p256dh TEXT NOT NULL,auth TEXT NOT NULL,at INTEGER);CREATE TABLE IF NOT EXISTS console_state(project TEXT PRIMARY KEY,repo TEXT NOT NULL,json TEXT NOT NULL,at INTEGER NOT NULL);CREATE TABLE IF NOT EXISTS console_cmds(id INTEGER PRIMARY KEY AUTOINCREMENT,cmd TEXT NOT NULL,arg TEXT,confirm INTEGER NOT NULL DEFAULT 0,status TEXT NOT NULL DEFAULT 'queued',created_at INTEGER,done_at INTEGER,result TEXT);CREATE TABLE IF NOT EXISTS merge_cards(repo TEXT NOT NULL,key TEXT NOT NULL,pr INTEGER NOT NULL,head TEXT NOT NULL,state TEXT NOT NULL DEFAULT 'asked',detail TEXT,at INTEGER,PRIMARY KEY(repo,key));CREATE INDEX IF NOT EXISTS idx_todos_created ON todos(created_at);CREATE INDEX IF NOT EXISTS idx_merge_cards_at ON merge_cards(at);CREATE INDEX IF NOT EXISTS idx_merge_cards_key ON merge_cards(key);CREATE INDEX IF NOT EXISTS idx_todos_done_at ON todos(done_at);CREATE TABLE IF NOT EXISTS merge_card_links(repo TEXT NOT NULL,key TEXT NOT NULL,link TEXT,PRIMARY KEY(repo,key));CREATE TABLE IF NOT EXISTS question_why(repo TEXT NOT NULL,key TEXT NOT NULL,why TEXT,keep TEXT,why_you TEXT,blocks TEXT,PRIMARY KEY(repo,key));CREATE TABLE IF NOT EXISTS question_card(repo TEXT NOT NULL,key TEXT NOT NULL,card TEXT,PRIMARY KEY(repo,key));CREATE TABLE IF NOT EXISTS journal_adds(id INTEGER PRIMARY KEY AUTOINCREMENT,at INTEGER NOT NULL,source TEXT NOT NULL,kind TEXT NOT NULL,text TEXT NOT NULL,task INTEGER,corrects INTEGER);CREATE INDEX IF NOT EXISTS journal_adds_at ON journal_adds(at);CREATE TRIGGER IF NOT EXISTS journal_adds_no_update BEFORE UPDATE ON journal_adds BEGIN SELECT RAISE(ABORT,'journal_adds is append only'); END;CREATE TRIGGER IF NOT EXISTS journal_adds_no_delete BEFORE DELETE ON journal_adds BEGIN SELECT RAISE(ABORT,'journal_adds is append only'); END;CREATE TABLE IF NOT EXISTS con_sessions(hash TEXT PRIMARY KEY,at INTEGER NOT NULL,exp INTEGER NOT NULL);CREATE TABLE IF NOT EXISTS con_login(at INTEGER NOT NULL,ip TEXT);CREATE INDEX IF NOT EXISTS idx_questions_answered ON questions(answered_at);CREATE INDEX IF NOT EXISTS idx_questions_asked ON questions(asked_at);CREATE INDEX IF NOT EXISTS idx_questions_answered_asked ON questions(answered_at,asked_at);CREATE TABLE IF NOT EXISTS events(id TEXT PRIMARY KEY,ts INTEGER NOT NULL,source TEXT NOT NULL,project TEXT,kind TEXT NOT NULL,event TEXT NOT NULL,severity TEXT NOT NULL,worker TEXT,issue INTEGER,cid TEXT,text TEXT NOT NULL,detail TEXT,icon TEXT);CREATE INDEX IF NOT EXISTS events_ts ON events(ts);CREATE INDEX IF NOT EXISTS events_issue ON events(issue,ts);CREATE INDEX IF NOT EXISTS events_kind_ts ON events(kind,ts);CREATE INDEX IF NOT EXISTS events_project_ts ON events(project,ts);CREATE INDEX IF NOT EXISTS events_sev_ts ON events(severity,ts);CREATE TABLE IF NOT EXISTS con_events_day(id INTEGER PRIMARY KEY,day INTEGER NOT NULL,base INTEGER NOT NULL,purged INTEGER NOT NULL,last INTEGER NOT NULL);CREATE TABLE IF NOT EXISTS event_packs(id INTEGER PRIMARY KEY,day INTEGER NOT NULL,dayn INTEGER NOT NULL,bad INTEGER NOT NULL,body TEXT NOT NULL);CREATE INDEX IF NOT EXISTS event_packs_bad ON event_packs(id) WHERE bad=1;CREATE TRIGGER IF NOT EXISTS event_packs_no_update BEFORE UPDATE ON event_packs BEGIN SELECT RAISE(ABORT,'events is append only'); END;CREATE TRIGGER IF NOT EXISTS event_packs_keep_14d BEFORE DELETE ON event_packs WHEN OLD.id > (CAST(strftime('%s','now') AS INTEGER) - 14*86400)*1000 BEGIN SELECT RAISE(ABORT,'events: only rows older than 14 days can go'); END;CREATE TRIGGER IF NOT EXISTS events_no_update BEFORE UPDATE ON events BEGIN SELECT RAISE(ABORT,'events is append only'); END;CREATE TRIGGER IF NOT EXISTS events_keep_14d BEFORE DELETE ON events WHEN OLD.ts > CAST(strftime('%s','now') AS INTEGER) - 14*86400 BEGIN SELECT RAISE(ABORT,'events: only rows older than 14 days can go'); END;CREATE TABLE IF NOT EXISTS con_later(repo TEXT NOT NULL,key TEXT NOT NULL,until INTEGER NOT NULL,PRIMARY KEY(repo,key));CREATE TABLE IF NOT EXISTS con_waits(repo TEXT NOT NULL,key TEXT NOT NULL,on_what TEXT,until_when TEXT,PRIMARY KEY(repo,key));CREATE TABLE IF NOT EXISTS site_keys(name TEXT PRIMARY KEY,sealed TEXT NOT NULL,at INTEGER NOT NULL);";
/* #4989 "open OR done since" as two indexed branches: an OR (and the ORDER BY with it) walked the whole table on every poll. Bind: the done cut in ms. */
const conTodoSince=(cols,limit)=>"SELECT * FROM (SELECT "+cols+" FROM todos WHERE status='open' ORDER BY created_at DESC LIMIT "+limit+") UNION ALL SELECT * FROM (SELECT "+cols+" FROM todos INDEXED BY idx_todos_done_at WHERE done_at>? AND status<>'open') ORDER BY created_at DESC LIMIT "+limit;
const conDbs=new WeakSet();/* tables created once per DB binding */
async function conAuth(req,secret){const k=req.headers.get('x-console-key')||'';if(!k||!secret)return false;return (await sha(k))===(await sha(secret));}
/* #5728 the key store: an agent makes a console-site key and stores it here through POST /api/console/key-store (tools/console_key.py), with no owner step per key. Write only: no route returns a stored value.
   Its own token CONSOLE_STORE_TOKEN opens this one door. Only the names below can be stored: machine doors. NEVER add a key that decides who the owner is or speaks for him: the sign key,
   the sign-in secrets (Google, owner address), the push key, the hook secret, or the store's own two. A new door's key: add its name here and read it with conSiteKey.
   Values are encrypted (AES-GCM) with the site secret CONSOLE_STORE_SEAL, tied to their name. Weaker than a site secret: whoever has BOTH the database and that secret can read them. */
const CON_STORE_NAMES=['CONSOLE_WATCH_KEY','CONSOLE_SUBSCRIBE_KEY'];
const conSealKey=async env=>crypto.subtle.importKey('raw',await crypto.subtle.digest('SHA-256',new TextEncoder().encode('console-key-store|'+env.CONSOLE_STORE_SEAL)),'AES-GCM',false,['encrypt','decrypt']);
const conSealOpt=(iv,name)=>({name:'AES-GCM',iv,additionalData:new TextEncoder().encode(name)});
async function conSeal(env,name,value){const iv=crypto.getRandomValues(new Uint8Array(12)),c=new Uint8Array(await crypto.subtle.encrypt(conSealOpt(iv,name),await conSealKey(env),new TextEncoder().encode(value)));
 return btoa(String.fromCharCode(...iv,...c));}
/* the value of a storable key: the site secret first, then the store; undefined (= the door stays shut) when it is in neither or does not decrypt. No key in the request = no database read. */
async function conSiteKey(req,env,name){
 if(env[name])return env[name];
 if(!req.headers.get('x-console-key')||!env.CONSOLE_STORE_SEAL)return undefined;
 const r=await env.DB.prepare('SELECT sealed FROM site_keys WHERE name=?').bind(name).first();if(!r)return undefined;
 try{const b=conB64u(r.sealed);return new TextDecoder().decode(await crypto.subtle.decrypt(conSealOpt(b.slice(0,12),name),await conSealKey(env),b.slice(12)));}catch(e){return undefined;}}
async function conStoreKey(req,env,o){
 if(!env.CONSOLE_STORE_TOKEN||!env.CONSOLE_STORE_SEAL)return J({error:'key store not set up'},503);
 if(!(await conAuth(req,env.CONSOLE_STORE_TOKEN)))return J({error:'forbidden'},403);
 const name=o.name,v=o.value;
 if(typeof name!=='string'||!CON_STORE_NAMES.includes(name))return J({error:'name not allowed'},400);
 if(typeof v!=='string'||!/^[\w-]{32,200}$/.test(v)||v===env.CONSOLE_STORE_TOKEN)return J({error:'bad value'},400);/* the token as a value would make it open a second door */
 if(env[name])return J({error:'set as a site secret'},409);/* the site secret wins, so a stored one would do nothing */
 const w=await env.DB.prepare('INSERT INTO site_keys(name,sealed,at) VALUES(?,?,?) ON CONFLICT(name) DO '+(o.replace===true?'UPDATE SET sealed=excluded.sealed,at=excluded.at':'NOTHING')).bind(name,await conSeal(env,name,v),Date.now()).run();
 return w&&w.meta&&w.meta.changes===1?J({ok:true,name}):J({error:'already stored'},409);}
/* #3732 sign in with Google, the owner's account only. The worker runs the server-side OAuth code flow (state + PKCE in a short cookie), checks Google's ID token itself
   (RS256 against Google's published keys, aud, issuer, expiry, email_verified, nonce, email = OWNER_EMAIL) and starts a session: a random cookie (HttpOnly, Secure, SameSite=Strict, 30 days),
   stored only as its hash in D1. A session opens the page's own doors (read, answer and command); it never opens a push door, the journal add door or the mcp door.
   Every POST with a session must carry our own Origin. The machine keys (header) still work for scripts. Secrets (Pages): GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET, OWNER_EMAIL. */
const CON_SESS_S=30*86400,CON_OA_S=600,CON_LOGIN_MAX=20,CON_LOGIN_WIN_MS=10*6e4,CON_CERTS_MIN_MS=6e4,CON_CERTS_TTL_MS=36e5;
const CON_G_AUTH='https://accounts.google.com/o/oauth2/v2/auth',CON_G_TOKEN='https://oauth2.googleapis.com/token',CON_G_CERTS='https://www.googleapis.com/oauth2/v3/certs';
const conCookie=(req,n)=>{for(const c of (req.headers.get('cookie')||'').split(';')){const i=c.indexOf('=');if(i>0&&c.slice(0,i).trim()===n)return c.slice(i+1).trim();}return '';};
const conTimeout=ms=>typeof AbortSignal!=='undefined'&&AbortSignal.timeout?AbortSignal.timeout(ms):undefined;
const conSessMemo=new WeakMap();
function conSession(req,env){/* true when the request carries a live session cookie; asked once per request */
 if(!conSessMemo.has(req))conSessMemo.set(req,(async()=>{const t=conCookie(req,'con_sess');if(!/^[0-9a-f]{64}$/.test(t)||!env.DB)return false;
  return !!(await env.DB.prepare('SELECT 1 AS x FROM con_sessions WHERE hash=? AND exp>?').bind(await sha(t),Date.now()).first());})());
 return conSessMemo.get(req);}
/* a key in the header is judged by the key alone; with no key, a live session opens the door, and a session POST must come from our own page (Origin) */
async function conAuthS(req,env,secret){
 if(req.headers.get('x-console-key'))return conAuth(req,secret);
 if(!(await conSession(req,env)))return false;
 if(req.method!=='GET'&&req.method!=='HEAD'&&req.headers.get('origin')!==new URL(req.url).origin)return false;
 return true;}
const conEq=(a,b)=>{if(typeof a!=='string'||typeof b!=='string'||a.length!==b.length)return false;let d=0;for(let i=0;i<a.length;i++)d|=a.charCodeAt(i)^b.charCodeAt(i);return d===0;};
let conCerts=null;/* {at, keys}: Google's published keys, kept an hour; an unknown key id refetches at most once a minute */
async function conGKeys(kid){
 const age=conCerts?Date.now()-conCerts.at:-1,fresh=age>=0&&age<CON_CERTS_TTL_MS,known=conCerts&&conCerts.keys.find(k=>k.kid===kid);/* a clock that went back counts as stale */
 if(fresh&&(known||age<CON_CERTS_MIN_MS))return known||null;
 const r=await fetch(CON_G_CERTS,{signal:conTimeout(6000)});if(!r.ok)throw new Error('certs');
 const j=await r.json();conCerts={at:Date.now(),keys:Array.isArray(j.keys)?j.keys:[]};
 return conCerts.keys.find(k=>k.kid===kid)||null;}
/* -> {ok:true} or {ok:false,why}; throws only when Google's keys cannot be read */
async function conGVerify(env,jwt,nonce){
 const p=typeof jwt==='string'?jwt.split('.'):[];if(p.length!==3)return {ok:false,why:'shape'};
 let h,c;try{h=JSON.parse(new TextDecoder().decode(conB64u(p[0])));c=JSON.parse(new TextDecoder().decode(conB64u(p[1])));}catch(e){return {ok:false,why:'shape'};}
 if(!h||h.alg!=='RS256'||typeof h.kid!=='string'||!c||typeof c!=='object')return {ok:false,why:'alg'};
 const k=await conGKeys(h.kid);if(!k||k.kty!=='RSA')return {ok:false,why:'kid'};
 let good=false;try{const key=await crypto.subtle.importKey('jwk',{kty:'RSA',n:k.n,e:k.e,alg:'RS256',ext:true},{name:'RSASSA-PKCS1-v1_5',hash:'SHA-256'},false,['verify']);
  good=await crypto.subtle.verify('RSASSA-PKCS1-v1_5',key,conB64u(p[2]),new TextEncoder().encode(p[0]+'.'+p[1]));}catch(e){}
 if(!good)return {ok:false,why:'signature'};
 const now=Date.now()/1000;
 if(c.iss!=='https://accounts.google.com'&&c.iss!=='accounts.google.com')return {ok:false,why:'iss'};
 if(typeof env.GOOGLE_CLIENT_ID!=='string'||c.aud!==env.GOOGLE_CLIENT_ID)return {ok:false,why:'aud'};
 if(typeof c.exp!=='number'||c.exp<=now)return {ok:false,why:'exp'};
 if(typeof c.iat==='number'&&c.iat>now+300)return {ok:false,why:'iat'};
 if(typeof nonce!=='string'||!conEq(c.nonce||'',nonce))return {ok:false,why:'nonce'};
 if(c.email_verified!==true&&c.email_verified!=='true')return {ok:false,why:'unverified'};
 if(typeof c.email!=='string'||typeof env.OWNER_EMAIL!=='string'||!env.OWNER_EMAIL||c.email.trim().toLowerCase()!==env.OWNER_EMAIL.trim().toLowerCase())return {ok:false,why:'account'};
 return {ok:true};}
const conLoginPage=(msg,status,extra)=>{const r=conHtml('<h2>'+conEsc(msg)+'</h2><p><a href="/console">חזרה לקונסולה</a></p>',status);r.headers.set('cache-control','no-store');for(const x of extra||[])r.headers.append('set-cookie',x);return r;};
const CON_OA_CLEAR='con_oa=; Max-Age=0; Path=/api/console/auth; HttpOnly; Secure; SameSite=Lax';
async function conLogin(req,env,u){
 const p=u.pathname.slice('/api/console/auth/'.length),now=Date.now();
 if(p==='logout'){
  if(req.method!=='POST')return J({error:'method'},405);
  if(req.headers.get('origin')!==u.origin)return J({error:'forbidden'},403);
  const t=conCookie(req,'con_sess');if(/^[0-9a-f]{64}$/.test(t))await env.DB.prepare('DELETE FROM con_sessions WHERE hash=?').bind(await sha(t)).run();
  const r=J({ok:true});r.headers.append('set-cookie','con_sess=; Max-Age=0; Path=/; HttpOnly; Secure; SameSite=Strict');return r;}
 if((p!=='start'&&p!=='callback')||req.method!=='GET')return J({error:'not found'},404);
 /* the rate limit, per caller (a hash of the address Cloudflare saw, never the address): every start and callback is one row; more than CON_LOGIN_MAX in the window = 429 (old rows are dropped on the way).
    Per caller, so a stranger who spams the start cannot lock the owner out of his own sign-in. */
 const ip=await sha('ip|'+(req.headers.get('cf-connecting-ip')||''));
 await env.DB.prepare('DELETE FROM con_login WHERE at<?').bind(now-36e5).run();
 const n=await env.DB.prepare('SELECT COUNT(*) AS n FROM con_login WHERE at>? AND ip=?').bind(now-CON_LOGIN_WIN_MS,ip).first();
 if(n&&n.n>=CON_LOGIN_MAX)return conLoginPage('יותר מדי נסיונות כניסה. נסו שוב בעוד כמה דקות.',429);
 await env.DB.prepare('INSERT INTO con_login(at,ip) VALUES(?,?)').bind(now,ip).run();
 const missing=['GOOGLE_CLIENT_ID','GOOGLE_CLIENT_SECRET','OWNER_EMAIL'].filter(k=>!env[k]);
 if(missing.length)return conLoginPage('הכניסה עדיין לא הוגדרה באתר הזה.',503);
 const redirect=u.origin+'/api/console/auth/callback';
 if(p==='start'){
  const state=conRand(16),verifier=conRand(32),nonce=conRand(16);
  const q=new URLSearchParams({client_id:env.GOOGLE_CLIENT_ID,redirect_uri:redirect,response_type:'code',scope:'openid email',state,nonce,code_challenge:await conB64url(verifier),code_challenge_method:'S256'});
  return new Response(null,{status:302,headers:{location:CON_G_AUTH+'?'+q,'cache-control':'no-store','set-cookie':'con_oa='+state+'.'+verifier+'.'+nonce+'; Max-Age='+CON_OA_S+'; Path=/api/console/auth; HttpOnly; Secure; SameSite=Lax'}});}
 /* callback: Google answers with ?code&state (or ?error) */
 const sp=u.searchParams,mine=conCookie(req,'con_oa').split('.');
 if(sp.get('error'))return conLoginPage('הכניסה בוטלה.',400,[CON_OA_CLEAR]);
 if(mine.length!==3||!sp.get('code')||!conEq(sp.get('state')||'',mine[0]))return conLoginPage('הכניסה לא תקינה. התחילו שוב.',400,[CON_OA_CLEAR]);
 let tk;try{
  const r=await fetch(CON_G_TOKEN,{method:'POST',headers:{'content-type':'application/x-www-form-urlencoded'},signal:conTimeout(8000),
   body:new URLSearchParams({grant_type:'authorization_code',code:sp.get('code'),redirect_uri:redirect,client_id:env.GOOGLE_CLIENT_ID,client_secret:env.GOOGLE_CLIENT_SECRET,code_verifier:mine[1]}).toString()});
  if(r.status!==200)return conLoginPage('גוגל לא אישרה את הכניסה. נסו שוב.',r.status<500?403:502,[CON_OA_CLEAR]);
  tk=(await r.json()).id_token;
 }catch(e){return conLoginPage('לא הצלחתי לדבר עם גוגל. נסו שוב.',502,[CON_OA_CLEAR]);}
 let v;try{v=await conGVerify(env,tk,mine[2]);}catch(e){return conLoginPage('לא הצלחתי לבדוק את הכניסה מול גוגל. נסו שוב.',502,[CON_OA_CLEAR]);}
 if(!v.ok)return conLoginPage(v.why==='account'?'החשבון הזה לא מורשה להיכנס לקונסולה.':'הכניסה נכשלה. נסו שוב.',403,[CON_OA_CLEAR]);
 const tok=conRand(32);await env.DB.prepare('DELETE FROM con_sessions WHERE exp<?').bind(now).run();
 await env.DB.prepare('INSERT INTO con_sessions(hash,at,exp) VALUES(?,?,?)').bind(await sha(tok),now,now+CON_SESS_S*1000).run();
 return new Response(null,{status:302,headers:[['location','/console'],['cache-control','no-store'],['set-cookie',CON_OA_CLEAR],['set-cookie','con_sess='+tok+'; Max-Age='+CON_SESS_S+'; Path=/; HttpOnly; Secure; SameSite=Strict']]});}
const conStr=(x,n)=>typeof x==='string'&&x.length>0&&x.length<=n;
const conRepo=x=>conStr(x,100)&&/^[\w.-]+\/[\w.-]+$/.test(x);
/* #3035 the console link of a merge card: https only, one card id in the fragment, no query (so no key or token); anything else is dropped */
const conLink=x=>typeof x==='string'&&x.length<=300&&/^https:\/\/[^\s?#]+\/console#[\w.:%-]+$/.test(x)?x:null;
const conKey=x=>conStr(x,120)&&/^[\w.:#-]+$/.test(x);
const conCheck=x=>typeof x==='string'&&/^[\w:.=#\/-]{0,80}$/.test(x);/* #4431 a done check: a strict allow-list (letters, digits, _ : . - and = # / for a `main-has:path=text` or `variable:NAME=VALUE` check); no space, quote, backtick, $ or ; ; the checks are read back and run by the watchdog */
/* gates: repo#n strings; a plain n (number or "n") = the question's own repo */
function conGates(g){if(g==null)return [];if(!Array.isArray(g)||g.length>20)return null;const o=[];for(const x of g){const s=String(x);if(!/^(\d{1,7}|[\w.-]+\/[\w.-]+#\d{1,7})$/.test(s))return null;o.push(s);}return o;}
/* Messages to deliver, and delivered tasks still waiting for an issue number (for a week). */
async function conQueuedMsgs(env){return ((await env.DB.prepare("SELECT id,kind,text_he,status,created_at,sent_at,issue,project,repo FROM console_msgs WHERE status='queued' OR (status='sent' AND kind='task' AND issue IS NULL AND sent_at>?) ORDER BY status='queued' DESC,id LIMIT 50").bind(Date.now()-7*864e5).all()).results)||[];}

/* #6393 the card read (conQuestions) is kept for 300 s (QUESTIONS_CACHE_S, 0 = off), so old chat cards stop using up the D1 read limit. #6401 one answer for ALL server instances (conShared: this isolate's memory, then the
   Cache API), also for the merge card and reason lookups of the page's lists. Every write of a row the card shows calls conBump: the next call, in ANY instance, sees another number in con_gen (a one-row read) and reads again.
   A new writer of those rows must be added to CON_CARD_WRITES / CON_CARD_TOOLS (or call conBump itself). */
const CON_Q_CACHE_S=300,conShMem=new WeakMap();
/* #6442 the database rows brake: the PC's meter (d1_meter_tick.py) POSTs /api/console/brake at 70 percent of the day's rows; kept in con_gen row 2 as the ms it ends (never past the next 00:00 UTC, it ends by itself).
   While on, the question card, the console state, the topics, the journal, the diary and the factory read answer from a cache of up to CON_BRAKE_CACHE_S. It lives here, so an old open chat window is slowed too. The owner's answers and every write are never touched.
   Each instance looks at the row once a minute; a failed read is "off". */
const CON_BRAKE_CACHE_S=900,conBrakeMem=new WeakMap();
async function conBrakeUntil(env,now){let m=conBrakeMem.get(env.DB);
 if(!m||now-m.at>=60e3||now<m.at){let until=0;try{until=((await env.DB.prepare('SELECT n FROM con_gen WHERE id=2').first())||{}).n||0;}catch(e){}conBrakeMem.set(env.DB,m={at:now,until});}
 return now<m.until?m.until:0;}
/* the cache seconds to use: the usual `base`, or longer while the brake is on (never past its end) */
async function conTtl(env,now,base){const until=await conBrakeUntil(env,now);return until?Math.max(base,Math.min(CON_BRAKE_CACHE_S,Math.ceil((until-now)/1e3))):base;}
/* a read that is not cached at all unless the brake is on */
async function conSlow(env,origin,name,compute){const now=Date.now();return (await conBrakeUntil(env,now))?conShared(env,origin,name,compute):compute(now);}
async function conShared(env,origin,name,compute){
 const now=Date.now(),ttl=await conTtl(env,now,env.QUESTIONS_CACHE_S==null?CON_Q_CACHE_S:Math.max(0,Number(env.QUESTIONS_CACHE_S)||0));if(!ttl)return compute(now);
 const gen=((await env.DB.prepare('SELECT n FROM con_gen WHERE id=1').first())||{}).n||0;/* read BEFORE the rows: a write during the read reloads next time */
 let mem=conShMem.get(env.DB);if(!mem)conShMem.set(env.DB,mem=new Map());
 const fresh=e=>!!e&&e.gen===gen&&now-e.at<ttl*1e3,keep=e=>{if(mem.size>40)mem.clear();mem.set(name,e);return e.v;};
 let e=mem.get(name);if(fresh(e))return e.v;
 const cApi=typeof caches!=='undefined'&&caches.default?caches.default:null,ck=origin+'/__console-cache/'+name+'?gen='+gen;
 if(cApi)try{const c=await cApi.match(new Request(ck));if(c){e=await c.json();if(fresh(e))return keep(e);}}catch(x){}/* a failing cache never breaks the read */
 e={gen,at:now,v:await compute(now)};
 if(cApi)try{await cApi.put(new Request(ck),new Response(JSON.stringify(e),{headers:{'content-type':'application/json','cache-control':'public, s-maxage='+ttl}}));}catch(x){}
 return keep(e);}
/* #6401 the merge cards (merge = true) and reasons of the shown cards, shared and cached by exactly which cards are shown */
async function conLooks(env,origin,cards,merge){
 if(!cards.length)return {mc:{},wm:{}};
 return conShared(env,origin,(merge?'cards-':'why-')+await sha(JSON.stringify(cards.map(r=>r.repo+'|'+r.key).sort())),async()=>({mc:merge?await conMergeCards(env,cards):{},wm:await conWhyMap(env,cards)}));}
const CON_CARD_WRITES=/^\/api\/console\/(question|question-close|question-reopen|todo|todo-done|todo-tap|later|pending|answer|merge-receipt)$/,CON_CARD_TOOLS=/^(answer_question|tap_todo|decide_answer)$/;
async function conBump(env){try{await env.DB.prepare('INSERT INTO con_gen(id,n) VALUES(1,1) ON CONFLICT(id) DO UPDATE SET n=n+1').run();}catch(e){}/* the write itself stands; the cache time still ends */}
async function consoleApi(req,env,u){
 if(!env.DB||req.method!=='POST'||!CON_CARD_WRITES.test(u.pathname))return conRoute(req,env,u);
 let r;try{r=await conRoute(req,env,u);}catch(e){await conBump(env);/* it may have written a part */throw e;}
 if(r.status<400)await conBump(env);
 return r;}
async function conRoute(req,env,u){
 if(!env.DB)return J({error:'no db'},503);
 if(!conDbs.has(env.DB)){if(env.DB.exec)await env.DB.exec(CON_SQL);conDbs.add(env.DB);}
 if(u.pathname.startsWith('/api/console/auth/'))return conLogin(req,env,u);/* #3732 sign in with Google */
 const p=u.pathname,get=req.method==='GET',post=req.method==='POST';
 let o={};if(post){try{const raw=await req.text();o=raw.trim()===''?{}:JSON.parse(raw);if(!o||typeof o!=='object'||Array.isArray(o))throw 0;}catch(e){return J({error:'bad request'},400);}}
 if(p==='/api/console/question'||p==='/api/console/notice'){
  if(!post)return J({error:'method'},405);
  if(!(await conAuth(req,env.CONSOLE_PUSH_KEY)))return J({error:'forbidden'},403);
  if(!conRepo(o.repo)||!conStr(o.text_he,2000)||(o.project!=null&&!conStr(o.project,60))||(o.issue!=null&&!Number.isInteger(o.issue)))return J({error:'bad request'},400);
  const now=Date.now();
  if(p==='/api/console/notice'){const r=await env.DB.prepare('INSERT INTO notices(repo,project,at,text_he,issue) VALUES(?,?,?,?,?)').bind(o.repo,o.project||null,now,o.text_he,o.issue==null?null:o.issue).run();if(o.ring===true)await conPushAll(env,u.origin);/* #6312 a step that needs him now rings; a plain notice never does */return J({ok:true,id:r&&r.meta?r.meta.last_row_id:null});}
  const g=conGates(o.gates);if(!conKey(o.key)||g===null||(o.options!=null&&(!Array.isArray(o.options)||o.options.length>10))||(o.recommended!=null&&!conStr(o.recommended,200)))return J({error:'bad request'},400);
  /* the same (repo,key) is one row: a second push updates the text of a question still open; an answered one is never touched */
  await conSaveWhy(env,o.repo,o.key,o.why);/* #3399 why / why-you / keep / what it blocks: a side table, like the merge card link */
  const had=await env.DB.prepare('SELECT 1 AS x FROM questions WHERE repo=? AND key=?').bind(o.repo,o.key).first();
  if(had){await env.DB.prepare('UPDATE questions SET project=?,issue=?,gates=?,text_he=?,options=?,recommended=? WHERE repo=? AND key=? AND answered_at IS NULL').bind(o.project||null,o.issue==null?null:o.issue,JSON.stringify(g),o.text_he,JSON.stringify(o.options||[]),o.recommended||null,o.repo,o.key).run();return J({ok:true,created:false});}
  await env.DB.prepare('INSERT INTO questions(repo,key,project,issue,gates,text_he,options,recommended,asked_at) VALUES(?,?,?,?,?,?,?,?,?)').bind(o.repo,o.key,o.project||null,o.issue==null?null:o.issue,JSON.stringify(g),o.text_he,JSON.stringify(o.options||[]),o.recommended||null,now).run();
  if(o.merge&&Number.isInteger(o.merge.pr)&&/^[0-9a-f]{40}$/.test(o.merge.head||'')){await env.DB.prepare('INSERT OR IGNORE INTO merge_cards(repo,key,pr,head,at) VALUES(?,?,?,?,?)').bind(o.repo,o.key,o.merge.pr,o.merge.head,now).run();await env.DB.prepare('INSERT OR IGNORE INTO merge_card_links(repo,key,link) VALUES(?,?,?)').bind(o.repo,o.key,conLink(o.merge.link)).run();}/* #2869 a merge card: tied to this exact head */
  await conPushNew(env,o.repo,o.key,u.origin);/* #879 one push per NEW question (never for an update, a notice or an answered one) */
  return J({ok:true,created:true});}
 if(p==='/api/console/brake'){/* #6442 the rows brake is switched on by the PC's meter, with the push key */
  if(!post)return J({error:'method'},405);
  if(!(await conAuth(req,env.CONSOLE_PUSH_KEY)))return J({error:'forbidden'},403);
  const now=Date.now();if(!Number.isInteger(o.until)||o.until<=now)return J({error:'bad request'},400);
  const until=Math.min(o.until,(Math.floor(now/864e5)+1)*864e5);
  await env.DB.prepare('INSERT INTO con_gen(id,n) VALUES(2,?) ON CONFLICT(id) DO UPDATE SET n=excluded.n').bind(until).run();conBrakeMem.delete(env.DB);
  return J({ok:true,until});}
 if(p==='/api/console/key-store')return post?conStoreKey(req,env,o):J({error:'method'},405);/* #5728 write only */
 /* #866 the silent-PC tick (see conPcSilence): its own watch key, GET or POST, no body */
 if(p==='/api/console/pc-watch'){
  if(!(get||post))return J({error:'method'},405);
  if(!(await conAuth(req,await conSiteKey(req,env,'CONSOLE_WATCH_KEY')))&&!(await conAuth(req,env.CONSOLE_CLOCK_KEY)))return J({error:'forbidden'},403);
  return conPcWatch(env,u);}
 /* #879 Web Push: the page asks the public key, then stores its browser subscription (#3424: login session, never the read key) */
 if(p==='/api/console/vapid-key'){
  if(!get)return J({error:'method'},405);
  if(!(await conAuthS(req,env,env.CONSOLE_READ_KEY)))return J({error:'forbidden'},403);
  return J({key:env.VAPID_PUBLIC_KEY&&env.VAPID_PRIVATE_KEY?env.VAPID_PUBLIC_KEY:null});}
 /* #3730 how many phones are subscribed to notifications on THIS site (a count, never an endpoint or key): the owner to-do 'console-own-site' closes only once the owner turned them on here */
 if(p==='/api/console/push-count'){
  if(!get)return J({error:'method'},405);
  if(!(await conAuth(req,env.CONSOLE_READ_KEY)))return J({error:'forbidden'},403);
  return J({n:((await env.DB.prepare('SELECT COUNT(*) AS n FROM push_subs').first())||{}).n|0});}
 if(p==='/api/console/push-subscribe'){
  if(!post)return J({error:'method'},405);
  /* #3424 its own door: the owner's login session (his phone, table push_subs) or the dedicated CONSOLE_SUBSCRIBE_KEY (a script, table push_subs_key). The read key is refused. */
  if(!(await conAuthS(req,env,await conSiteKey(req,env,'CONSOLE_SUBSCRIBE_KEY'))))return J({error:'forbidden'},403);
  const tbl=req.headers.get('x-console-key')?'push_subs_key':'push_subs';
  const k=o.keys||{};
  if(!conStr(o.endpoint,600)||!/^https:\/\/[^\s]+$/.test(o.endpoint)||!conStr(k.p256dh,200)||!conStr(k.auth,100))return J({error:'bad request'},400);
  await env.DB.prepare('INSERT OR REPLACE INTO '+tbl+'(endpoint,p256dh,auth,at) VALUES(?,?,?,?)').bind(o.endpoint,k.p256dh,k.auth,Date.now()).run();
  return J({ok:true});}
 if(p==='/api/console/questions'||p==='/api/console/notices'){
  if(!get)return J({error:'method'},405);
  if(!(await conAuthS(req,env,env.CONSOLE_READ_KEY)))return J({error:'forbidden'},403);
  if(p==='/api/console/notices')return J({notices:(((await env.DB.prepare('SELECT id,repo,project,at,text_he,issue FROM notices ORDER BY id DESC LIMIT 200').all()).results)||[]).filter(r=>!CON_AGENT_NOTICE.test(r.text_he||''))});/* #3401 the updates list shows owner-facing kinds only */
  const st=u.searchParams.get('state')||'open';if(!/^(open|answered|all)$/.test(st))return J({error:'bad request'},400);
  /* #3419 lite=1 (the runner's mirror): no merge cards, no why texts; since=<ms> (answered only): answers newer than the mirror's last good pull */
  const lite=u.searchParams.get('lite')==='1',sc=u.searchParams.get('since');if(sc!=null&&!/^\d{1,15}$/.test(sc))return J({error:'bad request'},400);
  const W=st==='open'?' WHERE answered_at IS NULL':st==='answered'?' WHERE answered_at IS NOT NULL'+(sc!=null?' AND answered_at>?':''):'';
  /* #4886 with since the planner picked the asked_at index (no sort) and walked EVERY question on each mirror poll: the answered_at index reads only the newer answers */
  const stm=env.DB.prepare('SELECT repo,key,project,issue,gates,text_he,options,recommended,asked_at,answer,answered_at,via FROM questions'+(st==='answered'&&sc!=null?' INDEXED BY idx_questions_answered':'')+W+' ORDER BY asked_at DESC LIMIT 200');
  const rows=((await (st==='answered'&&sc!=null?stm.bind(Number(sc)):stm).all()).results)||[];
  const {mc,wm}=lite?{mc:{},wm:{}}:await conLooks(env,u.origin,rows,true),lm=await conLaterMap(env),wt=lite?{}:await conWaitMap(env);/* #5017 a card that waits on other work is marked for the page (the mirror's lite read is unchanged) */
  return J({questions:rows.map(r=>({...r,...(wt[r.repo+'|'+r.key]?{waiting:wt[r.repo+'|'+r.key]}:{}),...(lm[r.repo+'|'+r.key]?{later_until:lm[r.repo+'|'+r.key]}:{}),gates:JSON.parse(r.gates||'[]'),options:JSON.parse(r.options||'[]'),...(mc[r.repo+'|'+r.key]?{merge:mc[r.repo+'|'+r.key]}:{}),...(wm[r.repo+'|'+r.key]?{why:wm[r.repo+'|'+r.key]}:{})}))});}
 /* #1619 a question closed on the owner's side (answered another way, merged or closed PR, stale): the push key takes it off the waiting list.
    It is NOT an owner answer: answer stays empty, via='closed-local'; the pull and the page's answered list skip it. Only an open row changes. */
 if(p==='/api/console/question-close'){
  if(!post)return J({error:'method'},405);
  if(!(await conAuth(req,env.CONSOLE_PUSH_KEY)))return J({error:'forbidden'},403);
  if(!conRepo(o.repo)||!conKey(o.key))return J({error:'bad request'},400);
  const r=await env.DB.prepare("UPDATE questions SET answer='',answered_at=?,via='closed-local' WHERE repo=? AND key=? AND answered_at IS NULL").bind(Date.now(),o.repo,o.key).run();
  return J({ok:true,changed:!!(r&&r.meta&&r.meta.changes)});}
 /* #5929 the owner typed a question back, not an answer: the push key opens exactly that row again (the same answered_at: a newer answer is never wiped; a row closed locally stays closed). No phone push. */
 if(p==='/api/console/question-reopen'){
  if(!post)return J({error:'method'},405);
  if(!(await conAuth(req,env.CONSOLE_PUSH_KEY)))return J({error:'forbidden'},403);
  if(!conRepo(o.repo)||!conKey(o.key)||!Number.isInteger(o.answered_at))return J({error:'bad request'},400);
  const r=await env.DB.prepare("UPDATE questions SET answer=NULL,answered_at=NULL,via=NULL WHERE repo=? AND key=? AND answered_at=? AND COALESCE(via,'')<>'closed-local'").bind(o.repo,o.key,o.answered_at).run();
  return J({ok:true,changed:!!(r&&r.meta&&r.meta.changes)});}
 /* #895 owner to-do list: push key writes (upsert; a done row is never reopened), read key lists, same key closes */
 if(p==='/api/console/todo'||p==='/api/console/todo-done'){
  if(!post)return J({error:'method'},405);
  if(!(await conAuth(req,env.CONSOLE_PUSH_KEY)))return J({error:'forbidden'},403);
  const now=Date.now();
  if(p==='/api/console/todo-done'){
   if(!conKey(o.key)||!/^(done|dropped)$/.test(o.status||'done')||!/^(check|owner|agent|retired|credit_review)$/.test(o.done_by||''))return J({error:'bad request'},400);
   const r=await env.DB.prepare("UPDATE todos SET status=?,done_at=?,done_by=? WHERE key=? AND status='open'").bind(o.status||'done',now,o.done_by,o.key).run();
   return J({ok:true,changed:!!(r&&r.meta&&r.meta.changes===1)});}
  const st=Array.isArray(o.steps_he)?o.steps_he:[];
  if(!conKey(o.key)||!conStr(o.project,60)||!conRepo(o.repo)||!conStr(o.title_he,300)||!/^(question|step|merge-ok|notice)$/.test(o.kind||'')||st.length>3||!st.every(x=>conStr(x,200))||(o.check!=null&&!conCheck(o.check)))return J({error:'bad request'},400);
  await conSaveWhy(env,o.repo,o.key,o.why);/* #3399 a to-do takes the same why / why-you */
  const seeded=o.status==='done'?'done':'open';
  const had=await env.DB.prepare('SELECT status FROM todos WHERE key=?').bind(o.key).first();
  if(had){if(had.status==='open')await env.DB.prepare("UPDATE todos SET title_he=?,steps_he=?,\"check\"=?,issue=?,missing=? WHERE key=? AND status='open'").bind(o.title_he,JSON.stringify(st),o.check||'',o.issue==null?null:o.issue,o.missing==null?null:String(o.missing).slice(0,200),o.key).run();return J({ok:true,created:false});}
  await env.DB.prepare('INSERT INTO todos(key,project,repo,issue,kind,title_he,steps_he,"check",status,created_at,done_at,done_by) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)').bind(o.key,o.project,o.repo,o.issue==null?null:o.issue,o.kind,o.title_he,JSON.stringify(st),o.check||'',seeded,now,seeded==='done'?now:null,seeded==='done'?(o.done_by||'check'):null).run();
  return J({ok:true,created:true});}
 /* #4992 (#3954) the steps that wait on other work: owner_todo.waits_pass pushes the WHOLE list (push key); it replaces the saved one.
    The chat card and the console's to-do list leave them out (the same rule as the board); the runner's own todos read still lists them, marked waiting. */
 if(p==='/api/console/waits'){
  if(!post)return J({error:'method'},405);
  if(!(await conAuth(req,env.CONSOLE_PUSH_KEY)))return J({error:'forbidden'},403);
  const ws=o.waits;if(!Array.isArray(ws)||ws.length>400||!ws.every(x=>x&&conRepo(x.repo)&&conKey(x.key)&&(x.on==null||typeof x.on==='string')&&(x.when==null||typeof x.when==='string')))return J({error:'bad request'},400);
  /* #5017 one D1 batch (one transaction): a failure partway leaves the old list, never half of it; long texts are cut, never a refused list
     #5818 only the rows that differ are written (the whole list on every change was rows x 4 of the account's 100,000 free row writes a day) */
  const id=x=>x.repo+'|'+x.key,want=new Map(ws.map(x=>[id(x),[x.repo,x.key,(x.on||'').slice(0,300)||null,(x.when||'').slice(0,300)||null]]));
  const had=new Map((((await env.DB.prepare('SELECT repo,key,on_what,until_when FROM con_waits').all()).results)||[]).map(r=>[id(r),r]));
  const sts=[...had.values()].filter(r=>!want.has(id(r))).map(r=>env.DB.prepare('DELETE FROM con_waits WHERE repo=? AND key=?').bind(r.repo,r.key))
   .concat([...want].filter(([k,v])=>{const r=had.get(k);return !r||r.on_what!==v[2]||r.until_when!==v[3];}).map(([,v])=>env.DB.prepare('INSERT INTO con_waits(repo,key,on_what,until_when) VALUES(?,?,?,?) ON CONFLICT(repo,key) DO UPDATE SET on_what=excluded.on_what,until_when=excluded.until_when').bind(...v)));
  if(!sts.length)return J({ok:true,count:ws.length});
  if(typeof env.DB.batch==='function')await env.DB.batch(sts);else for(const s of sts)await s.run();
  await conBump(env);/* #6393 only when a row changed: the whole list is pushed often */
  return J({ok:true,count:ws.length});}
 if(p==='/api/console/todos'){
  if(!get)return J({error:'method'},405);
  if(!(await conAuthS(req,env,env.CONSOLE_READ_KEY)))return J({error:'forbidden'},403);
  const st=u.searchParams.get('state')||'open';if(!/^(open|all|full)$/.test(st))return J({error:'bad request'},400);
  /* #2628: open = open rows; all = open OR done in the last 24 h (bounded, what the card shows); full = every row, only for the seed's duplicate check (once an hour) */
  const cols='key,project,repo,issue,kind,title_he,steps_he,"check",status,created_at,done_at,done_by,tap_at,missing';
  const q=env.DB.prepare(st==='all'?conTodoSince(cols,400):'SELECT '+cols+' FROM todos'+(st==='open'?" WHERE status='open'":'')+' ORDER BY created_at DESC LIMIT 400');
  const trows=((await (st==='all'?q.bind(Date.now()-864e5):q).all()).results)||[];const {wm}=await conLooks(env,u.origin,trows,false),lm=await conLaterMap(env),wt=await conWaitMap(env);
  return J({todos:conTodoRows(trows).map(t=>({...t,...(wt[t.repo+'|'+t.key]?{waiting:wt[t.repo+'|'+t.key]}:{}),...(wm[t.repo+'|'+t.key]?{why:wm[t.repo+'|'+t.key]}:{}),...(lm[t.repo+'|'+t.key]?{later_until:lm[t.repo+'|'+t.key]}:{})}))});}
/* #3405 the owner taps "עשיתי, לבדוק" on the console page: the same effect as the chat card's tap_todo (a to-do with a done check waits for the watchdog's check, one without is closed). The owner's session; it is not an answer and writes no question. */
 /* #4443 later / back: the owner's own tap (his session). One row per item, any kind (question, merge card, to-do step); nothing is answered, done or dropped. */
 if(p==='/api/console/later'){
  if(get){if(!(await conAuthS(req,env,env.CONSOLE_READ_KEY)))return J({error:'forbidden'},403);await conaInit(env);return J({later:((await env.DB.prepare('SELECT repo,key,until FROM con_later WHERE until>? LIMIT 400').bind(Date.now()).all()).results)||[]});}
  if(!post)return J({error:'method'},405);
  if(!(await conAuthS(req,env,null)))return J({error:'forbidden'},403);
  if(!conRepo(o.repo)||!conKey(o.key)||(o.until!=null&&!(Number.isInteger(o.until)&&o.until>Date.now()&&o.until<=LATER_OPEN)))return J({error:'bad request'},400);
  await conaInit(env);
  if(o.back)await env.DB.prepare('DELETE FROM con_later WHERE repo=? AND key=?').bind(o.repo,o.key).run();
  else await env.DB.prepare('INSERT OR REPLACE INTO con_later(repo,key,until) VALUES(?,?,?)').bind(o.repo,o.key,o.until==null?LATER_OPEN:o.until).run();
  return J({ok:true});}
 if(p==='/api/console/todo-tap'){
  if(!post)return J({error:'method'},405);
  if(!(await conAuthS(req,env,null)))return J({error:'forbidden'},403);
  if(!conRepo(o.repo)||!conKey(o.key))return J({error:'bad request'},400);
  const t=await conTapTodo(env,o.repo,o.key);
  if(!t)return J({error:'already closed'},409);
  return J({ok:true,checking:!!t.ck});}
 /* #971 safeguard: an answer that did NOT come from the owner's own tap on the card (inspector chat #803) is shown on the card for 10 min with בטל / אשר.
    The watchdog pushes it (state pending), reads the owner's tap (decision) and clears it (final|undone|closed). It never writes a question. */
 if(p==='/api/console/pending'){
  if(post){
   if(!(await conAuth(req,env.CONSOLE_PUSH_KEY)))return J({error:'forbidden'},403);
   if(!conRepo(o.repo)||!conKey(o.key)||!/^(pending|final|undone|closed)$/.test(o.state||''))return J({error:'bad request'},400);
   if(o.state!=='pending'){const r=await env.DB.prepare("UPDATE pending_answers SET state=? WHERE repo=? AND key=? AND state='pending'").bind(o.state,o.repo,o.key).run();return J({ok:true,changed:!!(r&&r.meta&&r.meta.changes)});}
   if(!conStr(o.answer,2000)||!conStr(o.quote,500)||!Number.isInteger(o.at)||!Number.isInteger(o.until))return J({error:'bad request'},400);
   const had=await env.DB.prepare('SELECT 1 AS x FROM pending_answers WHERE repo=? AND key=?').bind(o.repo,o.key).first();
   if(had){await env.DB.prepare("UPDATE pending_answers SET answer=?,quote=?,at=?,until=? WHERE repo=? AND key=? AND state='pending'").bind(o.answer,o.quote,o.at,o.until,o.repo,o.key).run();return J({ok:true,created:false});}
   await env.DB.prepare("INSERT INTO pending_answers(repo,key,answer,quote,at,until,state) VALUES(?,?,?,?,?,?,'pending')").bind(o.repo,o.key,o.answer,o.quote,o.at,o.until).run();return J({ok:true,created:true});}
  if(!get)return J({error:'method'},405);
  if(!(await conAuthS(req,env,env.CONSOLE_READ_KEY)))return J({error:'forbidden'},403);
  return J({pending:((await env.DB.prepare("SELECT repo,key,answer,quote,at,until,decision,decided_at FROM pending_answers WHERE state='pending' ORDER BY at LIMIT 100").all()).results)||[]});}
 if(p==='/api/console/answer'){
  if(!post)return J({error:'method'},405);
  if(!(await conAuthS(req,env,null)))return J({error:'forbidden'},403);/* #5709 the owner's own session only, no key; so `via` is written here, never read from the body */
  if(!conRepo(o.repo)||!conKey(o.key)||!conStr(o.answer,2000))return J({error:'bad request'},400);
  const now=Date.now();
  const r=await env.DB.prepare("UPDATE questions SET answer=?,answered_at=?,via='console' WHERE repo=? AND key=? AND answered_at IS NULL").bind(o.answer,now,o.repo,o.key).run();
  if(r&&r.meta&&r.meta.changes===1)return J({ok:true,answered_at:now});
  const x=await env.DB.prepare('SELECT via,answered_at FROM questions WHERE repo=? AND key=?').bind(o.repo,o.key).first();
  if(!x)return J({error:'no such question'},404);
  return J({error:'already answered ('+x.via+', '+new Date(x.answered_at).toISOString()+')',via:x.via,answered_at:x.answered_at},409);}
 /* #2869 the receipt of a merge card: the push key (the watchdog) writes merged | refused once, after the owner's tap; the tap itself shows 'התקבל' at once */
 if(p==='/api/console/merge-receipt'){
  if(!post)return J({error:'method'},405);
  if(!(await conAuth(req,env.CONSOLE_PUSH_KEY)))return J({error:'forbidden'},403);
  if(!conRepo(o.repo)||!conKey(o.key)||!/^(merged|refused)$/.test(o.state||'')||(o.detail!=null&&!conStr(o.detail,200)))return J({error:'bad request'},400);
  const r=await env.DB.prepare("UPDATE merge_cards SET state=?,detail=?,at=? WHERE repo=? AND key=? AND state='asked'").bind(o.state,o.detail||'',Date.now(),o.repo,o.key).run();
  return J({ok:true,changed:!!(r&&r.meta&&r.meta.changes)});}
 /* #887 messages from the chat: the watchdog pushes the projects list, reads what the owner queued and writes back sent / issue / reply */
 if(p==='/api/console/projects'){
  if(!post)return J({error:'method'},405);
  if(!(await conAuth(req,env.CONSOLE_PUSH_KEY)))return J({error:'forbidden'},403);
  const ps=o.projects;if(!Array.isArray(ps)||ps.length>50||!ps.every(x=>x&&conStr(x.name,60)&&conRepo(x.repo)))return J({error:'bad request'},400);
  await env.DB.prepare('DELETE FROM console_projects').run();
  for(const x of ps)await env.DB.prepare('INSERT OR REPLACE INTO console_projects(name,repo,at) VALUES(?,?,?)').bind(x.name,x.repo,Date.now()).run();
  return J({ok:true,n:ps.length});}
 if(p==='/api/console/msgs'){
  if(!get)return J({error:'method'},405);
  if(!(await conAuth(req,env.CONSOLE_READ_KEY)))return J({error:'forbidden'},403);
  return J({msgs:await conQueuedMsgs(env)});}
 if(p==='/api/console/msg-sent'||p==='/api/console/msg-issue'||p==='/api/console/msg-reply'){
  if(!post)return J({error:'method'},405);
  if(!(await conAuth(req,env.CONSOLE_PUSH_KEY)))return J({error:'forbidden'},403);
  if(!Number.isInteger(o.id))return J({error:'bad request'},400);
  const done=r=>!!(r&&r.meta&&r.meta.changes===1);
  if(p==='/api/console/msg-sent')return J({ok:true,changed:done(await env.DB.prepare("UPDATE console_msgs SET status='sent',sent_at=? WHERE id=? AND status='queued'").bind(Date.now(),o.id).run())});
  if(p==='/api/console/msg-issue'){
   if(!Number.isInteger(o.issue)||(o.title!=null&&!conStr(o.title,300)))return J({error:'bad request'},400);
   return J({ok:true,changed:done(await env.DB.prepare("UPDATE console_msgs SET issue=?,title=? WHERE id=? AND status='sent' AND issue IS NULL").bind(o.issue,o.title||null,o.id).run())});}
  if(!conStr(o.reply,1500))return J({error:'bad request'},400);
  if(done(await env.DB.prepare("UPDATE console_msgs SET reply=?,replied_at=? WHERE id=? AND status='sent' AND (reply IS NULL OR reply<>?)").bind(o.reply,Date.now(),o.id,o.reply).run()))return J({ok:true,changed:true});
  const x=await env.DB.prepare("SELECT 1 AS x FROM console_msgs WHERE id=? AND status='sent'").bind(o.id).first();
  return x?J({ok:true,changed:false}):J({error:'no such sent message'},404);}
 /* #3411 ask the AI about a card: the owner's own session (or the read key) queues ONE console message to the inspector with the card key in its text; the existing
    tick delivers it and the inspector replies with console.py reply. It is a message, never an answer: this route never reads or writes an answer table or gate. */
 if(p==='/api/console/ask'||p==='/api/console/asks'){
  if(p==='/api/console/asks'){
   if(!get)return J({error:'method'},405);
   if(!(await conAuthS(req,env,env.CONSOLE_READ_KEY)))return J({error:'forbidden'},403);
   const rs=((await env.DB.prepare("SELECT id,text_he,status,created_at,sent_at,reply,replied_at FROM console_msgs WHERE kind='inspector' AND text_he LIKE '[כרטיס %' AND status IN ('queued','sent') ORDER BY id").all()).results)||[],out={};
   for(const r of rs){const x=/^\[כרטיס ([^|\]]+)\|([^\]]+)\] ([\s\S]*)$/.exec(r.text_he);if(x)out[x[1]+'|'+x[2]]={id:r.id,repo:x[1],key:x[2],text:x[3],status:r.status,created_at:r.created_at,sent_at:r.sent_at,reply:r.reply,replied_at:r.replied_at};}
   return J({asks:Object.values(out)});}
  if(!post)return J({error:'method'},405);
  if(!(await conAuthS(req,env,null)))return J({error:'forbidden'},403);/* the owner's own session only: no key (not even the read key) can queue a message */
  const text=typeof o.text==='string'?o.text.trim():'';
  if(!conRepo(o.repo)||!conKey(o.key)||!conStr(text,1000))return J({error:'bad request'},400);
  const card=(await env.DB.prepare('SELECT project FROM questions WHERE repo=? AND key=?').bind(o.repo,o.key).first())||(await env.DB.prepare('SELECT project FROM todos WHERE repo=? AND key=?').bind(o.repo,o.key).first());
  if(!card)return J({error:'no such card'},404);
  const now=Date.now(),tag='[כרטיס '+o.repo+'|'+o.key+'] ';
  const open=await env.DB.prepare("SELECT 1 AS x FROM console_msgs WHERE kind='inspector' AND substr(text_he,1,?)=? AND status IN ('queued','sent') AND reply IS NULL").bind(tag.length,tag).first();
  if(open)return J({error:'a question on this card is still open'},409);
  if((await env.DB.prepare('SELECT COUNT(*) AS n FROM console_msgs WHERE created_at>?').bind(now-36e5).first()).n>=CON_MSGS_H)return J({error:'too many messages this hour'},429);
  const r=await env.DB.prepare("INSERT INTO console_msgs(kind,text_he,status,created_at,project,repo) VALUES('inspector',?,'queued',?,?,?)").bind(tag+text,now,card.project||'',o.repo).run();
  return J({ok:true,id:r.meta.last_row_id});}
 /* end ask */
 /* #949 topics table + range view: the watchdog (tools/runner/topics.py, a plain script, no model) pushes ONE row; the card reads it */
 if(p==='/api/console/topics'){
  if(!(post||get))return J({error:'method'},405);
  if(!(await (post?conAuth(req,env.CONSOLE_PUSH_KEY):conAuthS(req,env,env.CONSOLE_READ_KEY))))return J({error:'forbidden'},403);
  if(get){const r=await conSlow(env,u.origin,'topics',()=>env.DB.prepare('SELECT at,body FROM topics_view WHERE id=1').first());return J(r?{at:r.at,...JSON.parse(r.body)}:{at:null,projects:[],topics:[],events:{merged:[],closed:[],opened:[]}});}
  const v=conTopicsClean(o);if(!v)return J({error:'bad request'},400);
  await env.DB.prepare('INSERT OR REPLACE INTO topics_view(id,at,body) VALUES(1,?,?)').bind(Date.now(),JSON.stringify(v)).run();
  return J({ok:true,topics:v.topics.length});}
 /* #880 'שליטה': the owner's taps are queued here (his own session only), the watchdog PULLS them (read key) and acknowledges (push key); nothing connects into the PC.
    Commands: mode fast|normal|save, freeze (stop), unfreeze (continue), undo (needs confirm:true = the page's second tap). There is no release command. */
 if(p==='/api/console/cmd'){
  if(!post)return J({error:'method'},405);
  if(!(await conAuthS(req,env,null)))return J({error:'forbidden'},403);
  if(!conCmdOk(o))return J({error:'bad request'},400);
  if(o.cmd==='undo'&&o.confirm!==true)return J({error:'undo needs the second confirm'},400);
  const now=Date.now();
  const dup=await env.DB.prepare("SELECT id FROM console_cmds WHERE cmd=? AND IFNULL(arg,'')=? AND status='queued'").bind(o.cmd,o.arg||'').first();
  if(dup)return J({ok:true,id:dup.id,queued:false});
  const r=await env.DB.prepare('INSERT INTO console_cmds(cmd,arg,confirm,created_at) VALUES(?,?,?,?)').bind(o.cmd,o.arg||null,o.confirm===true?1:0,now).run();
  return J({ok:true,id:r&&r.meta?r.meta.last_row_id:null,queued:true});}
 if(p==='/api/console/cmds'){
  if(!get)return J({error:'method'},405);
  const q=u.searchParams.get('queued')==='1',msgs=q&&u.searchParams.get('msgs')==='1';
  /* The joined response includes the message queue, which requires the read key. */
  const allowed=msgs?await conAuth(req,env.CONSOLE_READ_KEY):await conAuthS(req,env,env.CONSOLE_READ_KEY);
  if(!allowed)return J({error:'forbidden'},403);
  /* ?queued=1 (the watchdog): only the queued rows, oldest first; plain (the page): the last 20 of any status */
  const rows=((await env.DB.prepare(q?"SELECT id,cmd,arg,confirm,status,created_at,done_at,result FROM console_cmds WHERE status='queued' ORDER BY id LIMIT 20":'SELECT id,cmd,arg,confirm,status,created_at,done_at,result FROM console_cmds ORDER BY id DESC LIMIT 20').all()).results)||[];
  const out={cmds:rows.map(r=>({...r,confirm:r.confirm===1}))};
  if(!q)out.cmds.reverse();
  if(msgs)out.msgs=await conQueuedMsgs(env);
  return J(out);}
 if(p==='/api/console/cmd-done'){
  if(!post)return J({error:'method'},405);
  if(!(await conAuth(req,env.CONSOLE_PUSH_KEY)))return J({error:'forbidden'},403);
  if(!Number.isInteger(o.id)||(o.result!=null&&!conStr(o.result,120))||(o.ok!=null&&typeof o.ok!=='boolean'))return J({error:'bad request'},400);
  /* ok:false = the PC looked at it and did nothing (too old, bad mode): 'failed', the page shows 'לא בוצעה' */
  await env.DB.prepare("UPDATE console_cmds SET status=?,done_at=?,result=? WHERE id=? AND status='queued'").bind(o.ok===false?'failed':'done',Date.now(),o.result||null,o.id).run();
  return J({ok:true});}
 if(p==='/api/console/now'){
  if(!get)return J({error:'method'},405);
  if(!(await conAuthS(req,env,env.CONSOLE_READ_KEY)))return J({error:'forbidden'},403);
  const r=(await conSlow(env,u.origin,'now',()=>conStates(env,'now')))[0];return J(r?{at:r.at,repo:r.repo,...r.state}:{at:null});}
 /* #888 per-project status ('מה קורה'): the watchdog pushes ONE small json per project (push key, at most 10 KB), the card reads them (read key).
    Shared with #880 (one table, one push). Only counts and scrubbed issue titles; never play data (#786). `at` = the push time (the card's 'ישן' test). */
 if(p==='/api/console/state'){
  if(!(post||get))return J({error:'method'},405);
  if(!(await (post?conAuth(req,env.CONSOLE_PUSH_KEY):conAuthS(req,env,env.CONSOLE_READ_KEY))))return J({error:'forbidden'},403);
  if(get){const pj=u.searchParams.get('project');if(pj!=null&&!conStr(pj,60))return J({error:'bad request'},400);return J({states:await conSlow(env,u.origin,'state-'+encodeURIComponent(pj||''),()=>conStates(env,pj))});}
  if(!conStr(o.project,60)||!conRepo(o.repo))return J({error:'bad request'},400);
  const smax=o.project==='journal'?CON_JOURNAL_IN_MAX:CON_STATE_MAX,sz=x=>new TextEncoder().encode(JSON.stringify(x==null?null:x)).length;if(sz(o.state)>smax)return J({error:'too big (max '+smax+' bytes)'},413);
  const v=(o.project==='health'?conHealthClean:o.project==='now'?conNowClean:o.project==='weekly'?conWeeklyClean:o.project==='journal'?conJournalClean:conStateClean)(o.state);if(!v)return J({error:'bad request'+(o.project==='journal'&&conJWhy?' ('+conJWhy+')':'')},400);
  if(o.project==='journal'&&sz(v)>CON_JOURNAL_MAX)return J({error:'too big (max '+CON_JOURNAL_MAX+' bytes)'},413);/* #4264 the stored row is checked AFTER the clean: an old-shape push (its 48 h events inside, up to 26000 B) is accepted, the events are dropped */
  await env.DB.prepare('INSERT INTO console_state(project,repo,json,at) VALUES(?,?,?,?) ON CONFLICT(project) DO UPDATE SET repo=excluded.repo,json=excluded.json,at=excluded.at')/* #5818 one row written, a REPLACE is a delete and an insert */.bind(o.project,o.repo,JSON.stringify(v),Date.now()).run();
  return J({ok:true});}
 /* #3736 the console DIARY: every journal event the PC pushes. #6167 the events of one push are ONE row of D1 table `event_packs` (migration 0025, their list inside); the one-per-event rows of table `events` (migration 0015) are still read until they are 14 days old.
    PUSH (push key): a batch of at most 200 events a minute, deduped by event id (append only, the tables refuse UPDATE; #5998 at most CON_EVT_DAY events a UTC day for all pushers, the answer counts the refused as `capped`), `purge:true` once a day drops rows older than 14 days (at most CON_EVT_PURGE a UTC day).READ (session, journal read key or console read key): filters + text search on the plain sentence + cursor paging (at most 100 rows),
    one answer cached 60 s per query AFTER the key check. The numbers are in tools/runner/d1_budget.json (`events`, a test compares them with the constants here). No play data: an event with a secret shape, a private-looking
    field (answer, text, question, kid, play ...), free text or a bad shape is SKIPPED, a question event keeps no detail. */
 if(p==='/api/console/events'){
  if(!(get||post))return J({error:'method'},405);
  if(post){
   if(!(await conAuth(req,env.CONSOLE_PUSH_KEY)))return J({error:'forbidden'},403);
   if(!Array.isArray(o.events)||o.events.length>CON_EVT_BATCH||(o.purge!=null&&typeof o.purge!=='boolean'))return J({error:'bad request'},400);
   let skipped=0;const rows=[];
   for(const x of o.events){const r=conEvClean(x);if(r)rows.push(r);else skipped++;}
   const out={ok:true,...(await conEvStore(env,rows)),skipped};
   if(o.purge===true)out.purged=await conEvPurge(env);
   return J(out);}
  if(!((await conAuth(req,env.JOURNAL_READ_KEY))||(await conAuthS(req,env,env.CONSOLE_READ_KEY))))return J({error:'forbidden'},403);
  const qy=conEvQuery(u);if(qy.err)return J({error:'bad request: '+qy.err},400);
  const now=Date.now(),ttl=await conTtl(env,now,env.EVENTS_CACHE_S==null?CON_EVT_CACHE_S:Math.max(0,Number(env.EVENTS_CACHE_S)||0)),ck=u.origin+'/__events-cache?'+qy.key;
  const cApi=typeof caches!=='undefined'&&caches.default?caches.default:null;
  if(ttl>0){
   if(cApi){const c=await cApi.match(new Request(ck));if(c)return new Response(await c.text(),{status:200,headers:{...JH,'x-events-cache':'hit'}});}
   else{const m=conFactoryMem.get(ck);if(m&&now-m.at<ttl*1e3)return new Response(m.body,{status:200,headers:{...JH,'x-events-cache':'hit'}});}}
  const old=((await env.DB.prepare(qy.sql).bind(...qy.args).all()).results)||[],rows=old.concat(await conEvScan(env,{need:qy.limit+1,...qy.scan})).sort(conEvOrder).slice(0,qy.limit+1),more=rows.length>qy.limit;if(more)rows.pop();
  const last=rows[rows.length-1];
  const out=JSON.stringify({api:1,at:now,events:rows.map(r=>({id:r.id,t:r.ts,s:r.source,p:r.project,k:r.kind,e:r.event,v:r.severity,w:r.worker,i:r.issue,c:r.cid,x:r.text,d:r.detail,ic:r.icon})),next:more&&last?last.ts+':'+last.id:null});
  if(ttl>0){if(cApi)await cApi.put(new Request(ck),new Response(out,{headers:{'cache-control':'public, s-maxage='+ttl}}));else{if(conFactoryMem.size>40)conFactoryMem.clear();conFactoryMem.set(ck,{at:now,body:out});}}
  return new Response(out,{status:200,headers:JH});}
 /* #2761 the shared journal API: READ (the pushed journal row + the added entries) and ADD (a new entry), nothing else. Own keys, deny by default: JOURNAL_READ_KEY reads, JOURNAL_ADD_KEY adds
    (the owner's console read key also reads: the page's journal tab uses this one API). No key is created by the code: a key that is not set as a secret means 403; replacing or removing the secret revokes it at once.
    An added entry is data only: source and time are set HERE, the text passes the journal's filters, nothing reads it as an approval or a command, it is never edited or deleted (the table refuses both). */
 if(p==='/api/console/journal'){
  if(!(get||post))return J({error:'method'},405);
  if(get){
   if(!((await conAuth(req,env.JOURNAL_READ_KEY))||(await conAuthS(req,env,env.CONSOLE_READ_KEY))))return J({error:'forbidden'},403);
   return J(await conSlow(env,u.origin,'journal',async now=>{
   const r=await env.DB.prepare("SELECT json,at FROM console_state WHERE project='journal'").first();
   const added=((await env.DB.prepare('SELECT id,at,source,kind,text,task,corrects FROM journal_adds ORDER BY id DESC LIMIT 50').all()).results)||[];
   let v=null;try{v=r?JSON.parse(r.json):null;}catch(e){}
   return {api:1,at:now,state:!v?'unknown':now-r.at>CON_JOURNAL_STALE_MS?'stale':'ok',pushed_at:v?r.at:null,store:v?v.store:null,workers:v?v.workers:null,lanes:v?v.lanes:null,
    incidents_open:v?v.incidents_open:null,incident:v?(v.incident||{state:'unknown'}):null,forecast:v?v.forecast:null,items:v?(v.items||null):null,day:v?(v.day||null):null,week:v?(v.week||null):null,nd:v?(v.nd||null):null,pj:v?(v.pj||null):null,built_at:v?v.at:null,pc_off:v?(v.pc_off||[]):[],added};}));}
  if(!(await conAuth(req,env.JOURNAL_ADD_KEY)))return J({error:'forbidden'},403);
  const t=conJournalAddClean(o);if(!t)return J({error:'bad request'},400);
  if(t.corrects!=null&&!(await env.DB.prepare('SELECT 1 AS x FROM journal_adds WHERE id=?').bind(t.corrects).first()))return J({error:'bad request'},400);
  const now=Date.now(),n=(await env.DB.prepare('SELECT COUNT(*) AS n FROM journal_adds WHERE at>?').bind(now-36e5).first());
  if(n&&n.n>=CON_JOURNAL_ADDS_PER_HOUR)return J({error:'too many (max '+CON_JOURNAL_ADDS_PER_HOUR+' an hour)'},429);
  const r=await env.DB.prepare('INSERT INTO journal_adds(at,source,kind,text,task,corrects) VALUES(?,?,?,?,?,?)').bind(now,CON_JOURNAL_ADD_SOURCE,t.kind,t.text,t.task,t.corrects).run();
  return J({ok:true,id:r&&r.meta?r.meta.last_row_id:null,source:CON_JOURNAL_ADD_SOURCE,at:now});}

 /* #3445 Roy's read-only factory API: ONE GET that answers what the console shows (workers, queue, 48 h of journal events, owner questions as metadata, to-dos, health, review route) from the rows the factory already pushes.
    Own key FACTORY_READ_KEY (deny by default; the owner's console read key also reads, like the journal API); opens THIS door only, none of the write, answer, merge or command doors, and no other read door.
    No personal or game data: it reads only console_state rows now / journal / health, the question and to-do METADATA (never the question text, options, answer, merge detail or the to-do steps) and never the game's tables.
    Removing or replacing the secret revokes the key at once. An unknown part is null / "unknown", never 0. */
 if(p==='/api/console/factory'){
  if(!get)return J({error:'method'},405);
  if(!((await conAuth(req,env.FACTORY_READ_KEY))||(await conAuthS(req,env,env.CONSOLE_READ_KEY))))return J({error:'forbidden'},403);
  const q=u.searchParams,sev=q.get('severity'),src=q.get('source'),iss=q.get('issue'),hrs=q.get('hours');
  if((sev!=null&&!/^(debug|info|warn|error|critical)$/.test(sev))||(src!=null&&!/^[\w.-]{1,64}$/.test(src))||(iss!=null&&!/^\d{1,9}$/.test(iss))||(hrs!=null&&!(/^\d{1,2}$/.test(hrs)&&+hrs>=1&&+hrs<=48)))return J({error:'bad request'},400);
  const hours=hrs==null?48:+hrs,now=Date.now();
  /* the read is cheap to repeat (D1 is shared with the kid's saves): ONE answer (all 48 h of events, no filter) is cached 60 s, AFTER the key check (a refused key never reaches the cache), and every filter is applied to that copy,
     so a poller that changes the query string still costs at most one D1 read a minute. Cache API when there is one, else this isolate's memory. FACTORY_CACHE_S (a plain variable, 0 = off) exists for the tests. */
  const ttl=await conTtl(env,now,env.FACTORY_CACHE_S==null?60:Math.max(0,Number(env.FACTORY_CACHE_S)||0)),ck=u.origin+'/__factory-cache';
  const cApi=typeof caches!=='undefined'&&caches.default?caches.default:null;
  const view=(b,hit)=>{const t=Date.now()/1000;b.events={...b.events,hours,from:Math.floor(t-hours*3600),filters:{source:src,severity:sev,issue:iss==null?null:+iss},
   items:b.events.items.filter(e=>e.t>=t-hours*3600&&(src==null||e.s===src)&&(sev==null||e.v===sev)&&(iss==null||String(e.k)===iss))};
   return new Response(JSON.stringify(b),{status:200,headers:hit?{...JH,'x-factory-cache':'hit'}:JH});};
  if(ttl>0){
   if(cApi){const c=await cApi.match(new Request(ck));if(c)return view(await c.json(),1);}
   else{const m=conFactoryMem.get(ck);if(m&&now-m.at<ttl*1e3)return view(JSON.parse(m.body),1);}}
  const rows=((await env.DB.prepare("SELECT project,json,at FROM console_state WHERE project IN ('now','journal','health')").all()).results)||[],by={};
  for(const r of rows){try{by[r.project]={v:JSON.parse(r.json),at:r.at};}catch(e){}}
  const nw=by.now,jn=by.journal,hl=by.health,age=r=>r?now-r.at:null;
  const st=(r,ms)=>!r?'unknown':now-r.at>ms?'stale':'ok';
  const N=nw?nw.v:null,JV=jn?jn.v:null,cn=N?N.counts||{}:null,sNow=st(nw,CON_NOW_STALE_MS),sJn=st(jn,CON_JOURNAL_STALE_MS);
  const lane=k=>JV&&JV.lanes&&JV.lanes[k]?JV.lanes[k].v:null;
  const workers={state:sNow,at:nw?nw.at:null,working:cn?cn.running:null,allowed:cn?cn.allowed:null,requested:lane('requested'),cap:lane('cap'),actual:lane('actual'),lanes_state:sJn,running:N?N.running:null};
  const tk=k=>N?(N.tasks||[]).filter(x=>x.s===k).map(x=>({n:x.n,t:x.t,p:x.p})):null;
  const queue=N?{startable:tk('ready'),blocked:N.blocked||[],waits_for_you:tk('needs_you'),manual:tk('waiting'),parts:(N.work&&N.work.parts)||null,total:N.work?N.work.total:null,counts:cn}:null;
  /* #4264 the events come from the diary table (the snapshot has none): the newest CON_FACTORY_EVENTS of the 48 h in the old snapshot shape, newest first; the filters are applied per request, to the cached copy */
  const wsince=Math.floor(now/1000-172800),inW=r=>r.ts>=wsince;
  const er=(((await env.DB.prepare('SELECT id,ts,source,project,event,severity,worker,issue,cid,detail FROM events WHERE ts>=? ORDER BY ts DESC,id DESC LIMIT 201').bind(wsince).all()).results)||[]).concat(await conEvScan(env,{need:201,from:wsince,match:inW})).sort(conEvOrder).slice(0,201),erCut=er.length>200;if(erCut)er.pop();/* one row more than shown: a cut is said only when the table really holds more */
  /* #4989 one indexed branch per severity and one for the problems (the OR read them all, then sorted) */
  const wc='SELECT id,ts,source,project,event,severity,worker,issue,cid,detail FROM events ',wb=w=>'SELECT * FROM ('+wc+'WHERE '+w+' AND ts>=? ORDER BY ts DESC,id DESC LIMIT 121)';
  const wr=(((await env.DB.prepare([wb("severity='warn'"),wb("severity='error'"),wb("severity='critical'"),wb("kind='prob' AND severity NOT IN ('warn','error','critical')")].join(' UNION ALL ')+' ORDER BY ts DESC,id DESC LIMIT 121').bind(wsince,wsince,wsince,wsince).all()).results)||[]).concat(await conEvScan(env,{need:121,from:wsince,bad:true,match:r=>inW(r)&&conEvIsBad(r)})).sort(conEvOrder).slice(0,121),wrCut=wr.length>120;if(wrCut)wr.pop();/* warn+ rows and every incident_* row (kind prob, an incident_resolved row is info) of the whole 48 h next to the newest rows */
  const seenE=new Set(er.map(r=>r.id)),rfT=erCut?er[er.length-1].ts:null,pfT=erCut&&wrCut?wr[wr.length-1].ts:null,erAll=er.concat(wr.filter(r=>!seenE.has(r.id))).sort((a,b)=>b.ts-a.ts||(a.id<b.id?1:-1));
  const evs=erAll.map(r=>({t:r.ts,s:r.source,v:r.severity,e:r.event,c:r.cid,...(r.project?{p:r.project}:{}),...(r.worker!=null?{w:r.worker}:{}),...(r.issue!=null?{k:r.issue}:{}),...(r.detail?{d:r.detail}:{})}));
  const qs=((await env.DB.prepare('SELECT * FROM ('+['answered_at IS NULL','answered_at IS NOT NULL'].map((w,i)=>'SELECT * FROM (SELECT repo,key,project,issue,gates,asked_at,answered_at,via FROM questions'+(i?' INDEXED BY idx_questions_asked':'')+' WHERE '+w+' ORDER BY asked_at DESC LIMIT 50)').join(' UNION ALL ')+') ORDER BY answered_at IS NOT NULL,asked_at DESC LIMIT 50').all()).results)||[];/* pending first; the answer and the text are never read */
  const mc={};if(qs.length)for(const x of(((await env.DB.prepare('SELECT m.repo,m.key,m.pr,m.head,m.state FROM merge_cards m WHERE m.key IN ('+qs.map(()=>'?').join(',')+')').bind(...qs.map(r=>r.key)).all()).results)||[]))mc[x.repo+'|'+x.key]=x;/* only the shown questions */
  const questions=qs.map(r=>{const m=mc[r.repo+'|'+r.key],g=[];try{for(const x of JSON.parse(r.gates||'[]'))g.push(String(x));}catch(e){}
   return {repo:r.repo,key:r.key,project:r.project,issue:r.issue,gates:g,state:r.answered_at==null?'pending':r.via==='closed-local'?'closed':'answered',asked_at:r.asked_at,answered_at:r.answered_at,via:r.answered_at==null?null:r.via,
    ...(m?{merge:{pr:m.pr,head:m.head,state:m.state}}:{}),card:u.origin+'/console#'+encodeURIComponent(r.key)};});/* the card link opens only with the owner's own sign-in; the text and the answer stay on the card */
  const ts0=((await env.DB.prepare(conTodoSince('key,project,repo,issue,kind,title_he,status,created_at,done_at,done_by',50)).bind(now-864e5).all()).results)||[];const fwt=await conWaitMap(env);/* #5017 a step that waits on other work carries the same waiting mark as the to-do read */
  const ts=ts0.map(t=>fwt[t.repo+'|'+t.key]?{...t,waiting:fwt[t.repo+'|'+t.key]}:t);
  const base={api:1,at:now,state:sNow,pushed_at:{now:nw?nw.at:null,journal:jn?jn.at:null,health:hl?hl.at:null},workers,queue,review_route:N?(N.running||[]).map(x=>({n:x.n,step:x.step,pr:x.pr==null?null:x.pr})):null,
   tiles:N?N.tiles||null:null,health:hl?{...hl.v,at:hl.at,state:st(hl,CON_NOW_STALE_MS)}:null,deploy:N?N.deploy:null,governor:N?N.governor:null,
   events:{state:sJn,hours:48,from:Math.floor(now/1000-172800),routine_from:rfT,problems_from:pfT,incidents_open:JV?JV.incidents_open:null,filters:{source:null,severity:null,issue:null},items:evs},
   questions,todos:ts};
  const out=JSON.stringify(base);
  if(ttl>0){if(cApi)await cApi.put(new Request(ck),new Response(out,{headers:{'cache-control':'public, s-maxage='+ttl}}));else{if(conFactoryMem.size>40)conFactoryMem.clear();conFactoryMem.set(ck,{at:now,body:out});}}
  return view(base,0);}
 return J({error:'not found'},404);}
/* #879 Web Push without a payload (nothing to encrypt, no text leaves the site): the service worker shows a fixed Hebrew line. VAPID: ES256 JWT from two Pages secrets
   (VAPID_PUBLIC_KEY = base64url of the 65-byte public point, VAPID_PRIVATE_KEY = base64url of the 32-byte private d, VAPID_SUBJECT optional mailto:/https: contact). */
const conB64u=s=>{s=String(s).replace(/-/g,'+').replace(/_/g,'/');while(s.length%4)s+='=';const r=atob(s),a=new Uint8Array(r.length);for(let i=0;i<r.length;i++)a[i]=r.charCodeAt(i);return a;};
const conB64e=a=>btoa(String.fromCharCode(...new Uint8Array(a))).replace(/\+/g,'-').replace(/\//g,'_').replace(/=+$/,'');
async function conVapid(env,endpoint,origin){
 const pub=conB64u(env.VAPID_PUBLIC_KEY);if(pub.length!==65)throw new Error('vapid key');
 const key=await crypto.subtle.importKey('jwk',{kty:'EC',crv:'P-256',x:conB64e(pub.slice(1,33)),y:conB64e(pub.slice(33)),d:env.VAPID_PRIVATE_KEY,ext:true},{name:'ECDSA',namedCurve:'P-256'},false,['sign']);
 const enc=x=>conB64e(new TextEncoder().encode(JSON.stringify(x)));
 const head=enc({typ:'JWT',alg:'ES256'})+'.'+enc({aud:new URL(endpoint).origin,exp:Math.floor(Date.now()/1000)+12*3600,sub:env.VAPID_SUBJECT||origin});
 const sig=await crypto.subtle.sign({name:'ECDSA',hash:'SHA-256'},key,new TextEncoder().encode(head));
 return 'vapid t='+head+'.'+conB64e(sig)+', k='+env.VAPID_PUBLIC_KEY;}
async function conPushNew(env,repo,key,origin){
 try{
  if(!env.VAPID_PUBLIC_KEY||!env.VAPID_PRIVATE_KEY)return;
  const q=await env.DB.prepare('SELECT answered_at FROM questions WHERE repo=? AND key=?').bind(repo,key).first();
  if(!q||q.answered_at!=null)return;
  await conPushAll(env,origin);
 }catch(e){}}
/* urgency high: a sleeping phone gets it now, not at its next wake-up; ttl one day: a phone that was off still gets it */
async function conPushAll(env,origin){
 try{
  if(!env.VAPID_PUBLIC_KEY||!env.VAPID_PRIVATE_KEY)return;
  const subs=((await env.DB.prepare('SELECT endpoint FROM (SELECT endpoint,0 AS rk,at FROM push_subs UNION ALL SELECT endpoint,1 AS rk,at FROM push_subs_key) ORDER BY rk,at DESC,endpoint LIMIT 20').all()).results)||[];
  await Promise.all(subs.map(async s=>{try{
   const r=await fetch(s.endpoint,{method:'POST',headers:{authorization:await conVapid(env,s.endpoint,origin),ttl:'86400',urgency:'high','content-length':'0'},signal:typeof AbortSignal!=='undefined'&&AbortSignal.timeout?AbortSignal.timeout(4000):undefined});
   if(r.status===404||r.status===410){await env.DB.prepare('DELETE FROM push_subs WHERE endpoint=?').bind(s.endpoint).run();await env.DB.prepare('DELETE FROM push_subs_key WHERE endpoint=?').bind(s.endpoint).run();}
  }catch(e){}}));
 }catch(e){}}
/* #866 the silent-PC alarm, run from OUTSIDE the PC. The PC pushes its state here at least every 10 min while it works (console_mirror, EVERY_S), so the newest `console_state.at` is its beat.
   ONE pure function (tested alone with a fake clock): now, last push (ms or null), the newest pc-watch notice {kind:'silent'|'back', at} or null, the limit (ms) -> 'send' | 'back' | 'no'.
   No state of its own: an episode = a 'silent' notice with no later 'back'. No repeat inside an episode; a PC that restarted and pushes nothing (nobody signed in) is the same as any silence. */
function conPcSilence(now,last,ev,limitMs){
 if(last==null)return 'no';
 if(ev&&ev.kind==='silent')return last>ev.at?'back':'no';
 return now-last>=limitMs?'send':'no';}
/* end conPcSilence */
const CON_PC_SILENT_MS=30*6e4;
/* the tick: any clock outside the PC may call it (GET or POST, the read key). The notice row is the episode record AND what the console page lists; it is inserted only if no other
   pc-watch row appeared since this call read the table, so two callers at once give ONE notice (and one push). */
async function conPcWatch(env,u){
 const last=await env.DB.prepare('SELECT MAX(at) AS at,(SELECT repo FROM console_state ORDER BY at DESC LIMIT 1) AS repo FROM console_state').first(),lastAt=last&&last.at!=null?Number(last.at):null,now=Date.now();
 const row=await env.DB.prepare("SELECT id,project,at,repo FROM notices WHERE project IN ('pcwatch-silent','pcwatch-back') ORDER BY id DESC LIMIT 1").first();
 const act=conPcSilence(now,lastAt,row?{kind:row.project==='pcwatch-silent'?'silent':'back',at:row.at}:null,CON_PC_SILENT_MS);
 const age=lastAt==null?null:Math.max(0,Math.floor((now-lastAt)/6e4));
 if(act==='no')return J({action:'no',age_min:age});
 const repo=(last&&last.repo)||'unknown/unknown';
 const text=act==='send'?'המחשב של המפעל (השרת) לא שלח כלום כבר 30 דקות — ייתכן שהוא כבוי או שהמפעל עליו נעצר':'המחשב של המפעל חזר ושולח';
 const r=await env.DB.prepare("INSERT INTO notices(repo,project,at,text_he,issue) SELECT ?,?,?,?,NULL WHERE (SELECT COALESCE(MAX(id),0) FROM notices WHERE project IN ('pcwatch-silent','pcwatch-back'))=?").bind(repo,act==='send'?'pcwatch-silent':'pcwatch-back',now,text,row?row.id:0).run();
 if(!r||!r.meta||!r.meta.changes)return J({action:'no',age_min:age,raced:true});
 await conPushAll(env,u.origin);
 return J({action:act,age_min:age});}
/* #949 the pushed view, checked and cut to the known fields (a link is a github.com address or nothing: the card never renders another scheme) */
function conTopicsClean(o){
 const arr=(x,n)=>Array.isArray(x)&&x.length<=n,sx=(x,n)=>typeof x==='string'&&x.length<=n;
 if(!o||!arr(o.topics,150)||!o.events||!arr(o.projects||[],50))return null;
 const ev={};
 for(const k of ['merged','closed','opened']){const rows=o.events[k];if(!arr(rows,2000)||!rows.every(r=>Array.isArray(r)&&Number.isFinite(r[0])&&sx(r[1],120)&&sx(r[2],60)))return null;ev[k]=rows.map(r=>[Math.floor(r[0]),r[1],r[2]]);}
 const topics=[];
 for(const t of o.topics){
  if(!t||!sx(t.key,120)||!sx(t.title,200)||!sx(t.project,60)||!/^(need|run|wait|done)$/.test(t.state)||!sx(t.status,60)||!arr(t.items||[],8)||!Number.isInteger(t.open)||!Number.isInteger(t.done))return null;
  if(t.eta!=null&&!(t.eta&&sx(t.eta.label,60)&&sx(t.eta.basis,200)))return null;
  if(t.link!=null&&!(sx(t.link,300)&&/^https:\/\/github\.com\//.test(t.link)))return null;
  const items=[];for(const i of t.items||[]){if(!i||!Number.isInteger(i.n)||!sx(i.t,200)||!/^(open|done)$/.test(i.s))return null;items.push({n:i.n,t:i.t,s:i.s});}
  topics.push({key:t.key,title:t.title,project:t.project,state:t.state,status:t.status,open:t.open,done:t.done,eta:t.eta||null,link:t.link||null,items});}
 /* since (seconds) = the window start: events are kept only from there (days = its length); the card cuts an older range to it */
 if(o.since!=null&&!(Number.isFinite(o.since)&&o.since>=0))return null;
 if(o.days!=null&&!(Number.isInteger(o.days)&&o.days>0&&o.days<=366))return null;
 const v={projects:(o.projects||[]).filter(x=>sx(x,60)),topics,events:ev,...(o.since!=null?{since:Math.floor(o.since)}:{}),...(o.days!=null?{days:o.days}:{})};
 return JSON.stringify(v).length<=600000?v:null;}

/* #885 owner console in the Claude chat: a SECOND route `/mcp` (+ OAuth 2.1 under /oauth and /.well-known/oauth-*), separate from /api/mcp (#674).
   Own small OAuth flow (workers-oauth-provider needs a Workers KV/DO setup that does not fit the single generated Pages _worker.js).
   Login = the owner's Google session (#3786); there is no mailed code any more (#5709). CONSOLE_SIGN_KEY peppers every stored hash,
   so a new CONSOLE_SIGN_KEY revokes every token and card code at once. Only hashes are stored in D1; the keys never leave the worker. */
const CONA_SQL="CREATE TABLE IF NOT EXISTS con_clients(id TEXT PRIMARY KEY,redirects TEXT,at INTEGER);CREATE TABLE IF NOT EXISTS con_txn(id TEXT PRIMARY KEY,client TEXT,redirect TEXT,challenge TEXT,state TEXT,at INTEGER,code_hash TEXT,code_exp INTEGER,tries INTEGER DEFAULT 0,used INTEGER DEFAULT 0);CREATE TABLE IF NOT EXISTS con_tokens(hash TEXT PRIMARY KEY,kind TEXT,client TEXT,exp INTEGER,txn TEXT);CREATE TABLE IF NOT EXISTS con_otc(hash TEXT PRIMARY KEY,exp INTEGER);CREATE INDEX IF NOT EXISTS idx_con_otc_exp ON con_otc(exp);";
let conaReady=false;
const CON_CLIENTS=50,CON_TOKEN_MS=30*864e5,CON_OTC_MS=12*36e5;
function conRand(n){const a=new Uint8Array(n);crypto.getRandomValues(a);return [...a].map(x=>x.toString(16).padStart(2,'0')).join('');}
const conH=(env,k,v)=>sha((env.CONSOLE_SIGN_KEY||'')+'|'+k+'|'+v);
const conOrigin=u=>u.origin;
async function conMergeCards(env,cards){/* #6386 only the shown keys, like conWhyMap: one indexed read per repo and 40 keys (the newest-400 read cost ~800 D1 rows on every poll) */const m={},by={};for(const c of cards||[])if(c&&c.repo&&c.key!=null)(by[c.repo]=by[c.repo]||new Set()).add(c.key);for(const repo of Object.keys(by)){const all=[...by[repo]];for(let i=0;i<all.length;i+=40){const ks=all.slice(i,i+40);for(const x of(((await env.DB.prepare('SELECT m.repo,m.key,m.pr,m.head,m.state,m.detail,l.link FROM merge_cards m LEFT JOIN merge_card_links l ON l.repo=m.repo AND l.key=m.key WHERE m.repo=? AND m.key IN ('+ks.map(()=>'?').join(',')+')').bind(repo,...ks).all()).results)||[]))m[x.repo+'|'+x.key]={pr:x.pr,head:x.head,state:x.state,detail:x.detail||'',link:x.link||null};}}return m;}
/* #3399 why / why-you / keep / what it blocks of a card or to-do: ONE side table row per (repo,key); the page shows 'אין סיבה רשומה' when a card has none */
const conWhyIn=w=>{if(!w||typeof w!=='object')return null;const t=(x,n)=>typeof x==='string'?x.replace(/\s+/g,' ').trim().slice(0,n):'';const b=w.blocks&&Number.isInteger(w.blocks.n)&&w.blocks.n>0?{n:w.blocks.n,titles:(Array.isArray(w.blocks.titles)?w.blocks.titles:[]).slice(0,8).map(x=>t(x,100)).filter(Boolean)}:null;const r={why:t(w.why,400),keep:/^(money|secret|privacy|delete|account-click|settings|merge-system|judgment)$/.test(w.keep||'')?w.keep:'',why_you:t(w.why_you,400),blocks:b};const cd=w.card&&typeof w.card==='object'?{}:null;if(cd){for(const k of['title','asked','reco','yes','no']){const v=t(w.card[k],200);if(v)cd[k]=v;}}r.card=cd&&Object.keys(cd).length?cd:null;/* #3737 the Hebrew card fields */return r.why||r.why_you||r.keep||r.blocks||r.card?r:null;};
async function conSaveWhy(env,repo,key,w){const r=conWhyIn(w);if(!r)return;await env.DB.prepare('INSERT OR REPLACE INTO question_why(repo,key,why,keep,why_you,blocks) VALUES(?,?,?,?,?,?)').bind(repo,key,r.why||null,r.keep||null,r.why_you||null,r.blocks?JSON.stringify(r.blocks):null).run();if(r.card)await env.DB.prepare('INSERT OR REPLACE INTO question_card(repo,key,card) VALUES(?,?,?)').bind(repo,key,JSON.stringify(r.card)).run();}
async function conWhyMap(env,cards){/* #4671 only the shown cards: one indexed read per repo and 40 keys (the old newest-800 read of each table cost ~1600 D1 rows on every poll) */const m={},by={};for(const c of cards||[])if(c&&c.repo&&c.key!=null)(by[c.repo]=by[c.repo]||new Set()).add(c.key);const get=async(tbl,cols,repo,ks)=>((await env.DB.prepare('SELECT '+cols+' FROM '+tbl+' WHERE repo=? AND key IN ('+ks.map(()=>'?').join(',')+')').bind(repo,...ks).all()).results)||[];for(const repo of Object.keys(by)){const all=[...by[repo]];for(let i=0;i<all.length;i+=40){const ks=all.slice(i,i+40);for(const x of await get('question_why','repo,key,why,keep,why_you,blocks',repo,ks)){const v={};if(x.why)v.why=x.why;if(x.keep)v.keep=x.keep;if(x.why_you)v.why_you=x.why_you;if(x.blocks){try{v.blocks=JSON.parse(x.blocks);}catch(e){}}m[x.repo+'|'+x.key]=v;}for(const x of await get('question_card','repo,key,card',repo,ks)){try{const c=JSON.parse(x.card);if(c){const k=x.repo+'|'+x.key;m[k]=m[k]||{};m[k].card=c;}}catch(e){}}}}return m;}
/* #3405 the facts of ONE card, the same for the page and the chat card (pure, self-contained: it is injected as source): the kind (word + icon id), the recommended answer, why, why it is his, what it blocks.
   A card with no why record says 'אין סיבה רשומה' (nothing invented); 'לא חוסם כלום' only when a record exists and names no blocked work. */
function conCardFacts(q){
 const w=q.why||null,NR='אין סיבה רשומה',g=(q.gates||[]).map(x=>String(x).includes('#')?String(x):'#'+x),b=w&&w.blocks;
 const kind=w&&w.keep==='money'?['money','כסף','meter']:q.todo?(q.kind==='merge-ok'?['merge','אישור מיזוג','merge']:['step','צעד שלך','work']):(q.merge||g.length)?['merge','אישור מיזוג','merge']:['question','שאלה','bell'];
 const blocks=b&&b.n?(b.n===1?'משימה אחת מחכה לזה':b.n+' משימות מחכות לזה')+((b.titles||[]).length?': '+b.titles.join('; '):''):g.length?'חוסם: '+g.join(', '):w?'לא חוסם כלום':NR;
 /* the plain title: the first line without a '#n' and cut to 90; a merge-ok line (merge_ok.question: 'אישור מיזוג: PR #n - <title>. בדיקה עצמאית: PASS. בדיקות אוטומטיות: עברו. גרסה abc1234. [אצלך כי: …] 1) … 2) …')
    loses its kind prefix and 'PR #n - ', and its review / tests / version tail goes to 'what is asked'. The link and the machine marker lines are not shown. */
 const lines=String(q.text_he||'').split('\n').map(x=>x.trim()).filter(Boolean),rest=lines.slice(1).filter(x=>!/^https?:\/\/\S+$/.test(x)&&!/^merge-ok /.test(x));
 let first=lines[0]||'',tail='';
 const mm=/^אישור מיזוג:\s*PR #\d+\s*-\s*/.exec(first);
 if(mm){first=first.slice(mm[0].length);const i=first.search(/\. (?:בדיקה עצמאית|סקירת הקוד):/);/* #3500 the review has two names: older cards say 'בדיקה עצמאית' */if(i>=0){tail=first.slice(i+2).replace(/\s*1\)\s.*$/,'').replace(/PASS-NOTES/g,'עבר עם הערות').replace(/PASS/g,'עבר').trim();first=first.slice(0,i);}else first=first.replace(/\s*1\)\s.*$/,'');}
 first=first.replace(/\s*\bPR\s*#\d+/g,'').replace(/\s*#\d+/g,'').replace(/\s+/g,' ').trim();
 const title=first.length>90?first.slice(0,87)+'…':first,asked=[tail].concat(rest).filter(Boolean).join(' ').replace(/\s*\bPR\s*#\d+/g,'').replace(/\s*#\d+/g,'').slice(0,700);/* #4034: the card already keeps whole sentences (verdict 120, why 230, each plus the rest-is-in-the-PR sentence): 700 holds the longest card, so this never cuts a sentence */
 const why=(w&&w.why)||NR,whyYou=(w&&w.why_you)||NR;
 /* the boxes, in order: ONE list for the page and the chat card (c = colour class) */
 const boxes=(q.recommended?[{k:'rec',c:'g',l:'ההמלצה',t:q.recommended}]:[]).concat([{k:'why',c:'',l:'למה',t:why},{k:'you',c:'a',l:q.todo?'למה זה אצלך':'למה זה אצלך (לא מאושר אוטומטית)',t:whyYou},{k:'blocks',c:'',l:'מה זה חוסם',t:blocks}]);
 /* #3737 a card with its Hebrew fields (owner_card.py): the order is title, what is asked, the recommendation and why, yes, no, why it needs him, then what it blocks. An old card keeps the boxes above. */
 const cd=w&&w.card;
 if(cd&&(cd.title||cd.asked||cd.reco)){const rw=[cd.reco,w.why].filter(Boolean).join(' - ');
  const nb=[{k:'rec',c:'g',l:'ההמלצה',t:rw||q.recommended||NR}].concat(cd.yes?[{k:'yes',c:'',l:'אם כן',t:cd.yes}]:[],cd.no?[{k:'no',c:'',l:'אם לא',t:cd.no}]:[],[{k:'you',c:'a',l:'למה זה אצלך',t:whyYou},{k:'blocks',c:'',l:'מה זה חוסם',t:blocks}]);
  return {kind:{k:kind[0],word:kind[1],ic:kind[2]},title:cd.title||title,asked:cd.asked||asked,rec:q.recommended||cd.reco||'',why,whyYou,blocks,boxes:nb,card:true};}
 return {kind:{k:kind[0],word:kind[1],ic:kind[2]},title,asked,rec:q.recommended||'',why,whyYou,blocks,boxes};}
/* ---- ONE pure function: which questions show, in which order, what collapses (also for #873's page) ---- */
function conSortCollapse(qs,now,keepMs){
 keepMs=keepMs||864e5;now=now||Date.now();
 const gl=q=>(q.gates||[]).length;
 /* #2869 the answered line of a merge card: 'התקבל' at once (the tap), then 'מוזג' or 'נדחה: why' when the receipt arrives */
 const ml=q=>{const m=q.merge;if(!m)return null;const sh=String(m.head||'').slice(0,7);
  if(m.state==='merged')return '✓ התקבל · מוזג ('+sh+')';if(m.state==='refused')return '✗ התקבל · נדחה: '+(m.detail||'');
  return q.answer==='לא עכשיו'?'✓ התקבל: לא עכשיו':'✓ התקבל · ממתין למיזוג ('+sh+')';};
 const lt=q=>q.later>now;/* #4443 later: out of the count and the groups, kept in its own list; past its due time it is waiting again */
 const later=qs.filter(q=>q.answered_at==null&&lt(q)).sort((a,b)=>(a.asked_at||0)-(b.asked_at||0));
 const open=qs.filter(q=>q.answered_at==null&&!lt(q)).sort((a,b)=>(gl(b)-gl(a))||((a.asked_at||0)-(b.asked_at||0)));
 const answered=qs.filter(q=>q.answered_at!=null&&q.via!=='closed-local'&&now-q.answered_at<=keepMs).sort((a,b)=>b.answered_at-a.answered_at).map(q=>({repo:q.repo,key:q.key,project:q.project,line:ml(q)||((q.todo?'✓ ':'✓ נענה: ')+q.answer),via:q.via,answered_at:q.answered_at}));
 const groups=[];
 for(const q of open){const p=q.project||q.repo||'';let g=groups.find(x=>x.project===p);if(!g){g={project:p,count:0,items:[]};groups.push(g);}g.count++;g.items.push(q);}
 return {count:open.length,title:'מחכה לך ('+open.length+')',open,later,answered,groups,projects:groups.map(g=>g.project)};}
/* #3405 the owner's tap on a to-do (the chat card's tap_todo and the page's todo-tap): a step with a done check waits for the watchdog's check (tap_at), one without is closed. null = no open step. */
async function conTapTodo(env,repo,key){
 const t=await env.DB.prepare("SELECT \"check\" AS ck FROM todos WHERE repo=? AND key=? AND status='open'").bind(repo,key).first();
 if(!t)return null;
 if(t.ck)await env.DB.prepare('UPDATE todos SET tap_at=?,missing=NULL WHERE repo=? AND key=?').bind(Date.now(),repo,key).run();
 else await env.DB.prepare("UPDATE todos SET status='done',done_at=?,done_by='owner' WHERE repo=? AND key=? AND status='open'").bind(Date.now(),repo,key).run();
 return t;}
/* #4443 'later' is kept here, once for every device: a row in con_later (until = ms; open-ended = LATER_OPEN, a due time = its ms). An item with until>now is out of the waiting count and in the later list; past its due it is waiting again by itself. */
const LATER_OPEN=8.64e15;
/* #4992 repo|key -> {on,when} of the steps that wait on other work ({} when none or unreadable) */
async function conWaitMap(env){const m={};try{for(const x of(((await env.DB.prepare('SELECT repo,key,on_what,until_when FROM con_waits').all()).results)||[]))m[x.repo+'|'+x.key]={on:x.on_what||'',when:x.until_when||''};}catch(e){}return m;}
async function conLaterMap(env){const m={};try{for(const x of(((await env.DB.prepare('SELECT repo,key,until FROM con_later WHERE until>?').bind(Date.now()).all()).results)||[]))m[x.repo+'|'+x.key]=x.until;}catch(e){}return m;}
function conTodoRows(rows){return rows.map(r=>({...r,steps_he:JSON.parse(r.steps_he||'[]')}));}
/* a to-do shown like a question row (the pure sort/group above handles both); its answered line is '✓ title' */
const conTodoQ=t=>({repo:t.repo,key:t.key,project:t.project,issue:t.issue,gates:[],text_he:t.title_he,options:[],recommended:null,asked_at:t.created_at,answer:t.title_he,answered_at:t.status==='open'?null:(t.done_at||0),via:t.done_by,todo:true,steps:t.steps_he,check:t.check,missing:t.missing,tap_at:t.tap_at,kind:t.kind,why:t.why});
function conRows(rows){return rows.map(r=>({...r,gates:JSON.parse(r.gates||'[]'),options:JSON.parse(r.options||'[]')}));}
async function conaInit(env){if(!conaReady){if(env.DB.exec)await env.DB.exec(CONA_SQL+CON_SQL);conaReady=true;}}
async function conQuestions(env,origin){await conaInit(env);
 const c=await conShared(env,origin,'questions',now=>conQuestionRows(env,now));
 const v=conSortCollapse(c.raw,Date.now());v.raw=c.raw;v.pending=c.pending;return v;}
async function conQuestionRows(env,now){
 const since=now-864e5;/* #2628: only rows still needed (open, or answered in the last 24 h); the filter below stays as the safety net */
 const rows=((await env.DB.prepare(['FROM questions WHERE answered_at IS NULL ORDER BY asked_at DESC LIMIT 400','FROM questions INDEXED BY idx_questions_answered WHERE answered_at>?'].map(w=>'SELECT * FROM (SELECT repo,key,project,issue,gates,text_he,options,recommended,asked_at,answer,answered_at,via '+w+')').join(' UNION ALL ')+' ORDER BY asked_at DESC LIMIT 400').bind(since).all()).results)||[];
 const trs=((await env.DB.prepare(conTodoSince('key,project,repo,issue,kind,title_he,steps_he,"check",status,created_at,done_at,done_by,tap_at,missing',400)).bind(since).all()).results)||[];
 const mcs=await conMergeCards(env,rows.concat(trs)),wm=await conWhyMap(env,rows.concat(trs)),lm=await conLaterMap(env),wt=await conWaitMap(env);const raw=conRows(rows.filter(r=>!wt[r.repo+'|'+r.key])).map(r=>({...r,...(lm[r.repo+'|'+r.key]?{later:lm[r.repo+'|'+r.key]}:{}),...(mcs[r.repo+'|'+r.key]?{merge:mcs[r.repo+'|'+r.key]}:{}),...(wm[r.repo+'|'+r.key]?{why:wm[r.repo+'|'+r.key]}:{})})).concat(conTodoRows(trs).filter(t=>!wt[t.repo+'|'+t.key]).map(t=>({...conTodoQ(wm[t.repo+'|'+t.key]?{...t,why:wm[t.repo+'|'+t.key]}:t),...(lm[t.repo+'|'+t.key]?{later:lm[t.repo+'|'+t.key]}:{})})))
  .filter(q=>q.answered_at==null||now-q.answered_at<=864e5);
 const pending=((await env.DB.prepare("SELECT repo,key,answer,quote,at,until,decision FROM pending_answers WHERE state='pending' AND until>? ORDER BY at LIMIT 20").bind(now-36e5).all()).results)||[];return {raw,pending};}
async function conNewOtc(env){const c=conRand(24),now=Date.now();await env.DB.prepare('DELETE FROM con_otc WHERE exp<?').bind(now).run();await env.DB.prepare('INSERT INTO con_otc(hash,exp) VALUES(?,?)').bind(await conH(env,'otc',c),now+CON_OTC_MS).run();return c;}
async function conUseOtc(env,c){if(typeof c!=='string'||c.length!==48)return false;const r=await env.DB.prepare('DELETE FROM con_otc WHERE hash=? AND exp>?').bind(await conH(env,'otc',c),Date.now()).run();return !!(r&&r.meta&&r.meta.changes===1);}
/* ---- the card (a ui:// MCP App resource): the only place the one-time code lives ---- */
const CON_RPC_JS=`
const $=s=>document.querySelector(s),esc=s=>String(s==null?'':s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
let id=0,pend={};
addEventListener('message',e=>{const m=e.data;if(m&&m.jsonrpc==='2.0'&&m.id!=null&&pend[m.id]){pend[m.id](m);delete pend[m.id];}});
const rpc=(method,params)=>new Promise(r=>{const i=++id;pend[i]=r;parent.postMessage({jsonrpc:'2.0',id:i,method,params},'*');setTimeout(()=>{if(pend[i]){delete pend[i];r({error:{message:'timeout'}});}},15000);});
const call=(name,args)=>rpc('tools/call',{name,arguments:args});`;
const CON_CARD_JS=`
let code=window.__CODE__,D=null,P=[],filter='all',busy=false;try{filter=localStorage.getItem('conFilter')||'all';}catch(e){}
const sorted=${conSortCollapse.toString()},facts=${conCardFacts.toString()};
function ago(t){const m=Math.max(0,Math.round((Date.now()-t)/6e4));return m<60?m+' דק׳':m<1440?Math.round(m/60)+' שע׳':Math.round(m/1440)+' ימים';}
const KEM={money:'💰',merge:'✅',step:'🛠',question:'❓'};
/* #3405 the card top and the four boxes, the same words as the console page (conCardFacts) */
function head1(q,f){return '<div class="pj">'+KEM[f.kind.k]+' <b>'+esc(f.kind.word)+'</b> · '+esc(q.project||q.repo)+' · מחכה '+ago(q.asked_at)+'</div><p class="tx">'+esc(f.title)+'</p>'+(f.asked?'<p class="mut">'+esc(f.asked)+'</p>':'');}
function boxes1(f){return f.boxes.map(b=>'<div class="bx'+(b.c?' '+b.c:'')+'"><b>'+esc(b.l)+'</b>'+esc(b.t)+'</div>').join('');}
/* #3411 'שאל את ה-AI' here only leads to the same card in the console (where the box and the reply are); it asks and answers nothing itself */
const askLk=q=>window.__CONSOLE__?'<p><a class="lk" href="'+esc(window.__CONSOLE__+'#'+encodeURIComponent(q.repo+'|'+q.key))+'" data-open="1" data-ask="1">שאל את ה-AI</a></p>':'';
function wireOpen(el){el.querySelectorAll('a[data-open]').forEach(a=>a.onclick=e=>{e.preventDefault();rpc('ui/open-link',{url:a.getAttribute('href')});});}/* #3035 the sandboxed app cannot follow a plain link: the host opens it */
function q1(q){const el=document.createElement('section');el.className='q';el.dataset.k=q.repo+'|'+q.key;const f=facts(q);
 if(q.todo){el.innerHTML=head1(q,f)+boxes1(f)+
  ((q.steps||[]).length?'<ol class="st">'+q.steps.map(x=>'<li>'+esc(x)+'</li>').join('')+'</ol>':'')+
  (q.missing?'<p class="err">'+esc(q.missing)+'</p>':q.tap_at&&q.check?'<p class="mut">בודק…</p>':'')+
  '<div class="bt"><button class="main" data-todo="1">עשיתי, לבדוק</button></div>'+askLk(q);
  wireOpen(el);el.querySelector('button').onclick=()=>send(q,'done',el);return el;}
 const opts=q.options||[];const rec=q.recommended;const ordered=opts.slice().sort((a,b)=>(a===rec?-1:0)-(b===rec?-1:0));
 el.innerHTML=head1(q,f)+boxes1(f)+
  (ordered.length?'<div class="bt">'+ordered.map((o,i)=>'<button class="'+(o===rec?'main':'')+'" data-a="'+esc(o)+'">'+(o===rec?'⭐ מומלץ: ':'')+esc(o)+'</button>').join('')+'</div>'
   :'<div class="free"><textarea rows="2" maxlength="2000" placeholder="התשובה שלך"></textarea><button class="main" data-free="1">שלח</button></div>')+
  (q.merge&&q.merge.link?'<p><a class="lk" href="'+esc(q.merge.link)+'" data-open="1">פתח בקונסולה</a></p>':'')+
  askLk(q)+((q.gates||[]).length?'<details><summary>פרטים נוספים</summary><div class="dt">חוסם: '+q.gates.map(g=>esc(String(g).includes('#')?g:'#'+g)).join(', ')+'</div></details>':'');
 wireOpen(el);
 el.querySelectorAll('button').forEach(b=>b.onclick=()=>send(q,b.dataset.free?el.querySelector('textarea').value.trim():b.dataset.a,el));return el;}
function left(t){return Math.max(0,Math.ceil((t-Date.now())/6e4));}
function pend1(p){const el=document.createElement('section');el.className='q pend';
 el.innerHTML='<p class="tx">נרשמה תשובה: '+esc(p.quote)+' - '+(p.decision?'ההחלטה נשלחה':'בטל ('+left(p.until)+' דק׳)')+'</p>'+(p.decision?'':'<div class="bt"><button data-d="undo">בטל</button><button class="main" data-d="approve">אשר</button></div>');
 el.querySelectorAll('button').forEach(b=>b.onclick=async()=>{if(busy)return;busy=true;el.classList.add('wait');const r=await call('decide_answer',{repo:p.repo,key:p.key,decision:b.dataset.d,code}),res=r.result,c=res&&res._meta&&res._meta.code;if(c)code=c;busy=false;
  if(!res||res.isError){el.classList.remove('wait');const m=res&&res.structuredContent&&res.structuredContent.error;let n=el.querySelector('.err');if(!n){n=document.createElement('p');n.className='err';el.appendChild(n);}n.textContent=m||'לא נשמר, נסה שוב';return;}
  await load();});return el;}
function saveDrafts(L){const m={};L.querySelectorAll('textarea').forEach(t=>{const q=t.closest('.q'),k=q&&q.dataset.k;if(k&&t.value)m[k]=t.value;});return m;}
function restoreDrafts(L,m,fk){L.querySelectorAll('textarea').forEach(t=>{const q=t.closest('.q'),k=q&&q.dataset.k;if(k&&m[k]!=null){t.value=m[k];if(k===fk){t.focus();try{t.setSelectionRange(t.value.length,t.value.length);}catch(e){}}}});}
function draw(){const v=D.view,all=v.projects;if(filter!=='all'&&all.indexOf(filter)<0)filter='all';
 $('#t').textContent=v.title;
 $('#f').innerHTML=all.length>1?['all'].concat(all).map(p=>'<button class="chip'+(p===filter?' on':'')+'" data-p="'+esc(p)+'">'+(p==='all'?'הכל':esc(p))+'</button>').join(''):'';
 $('#f').querySelectorAll('button').forEach(b=>b.onclick=()=>{filter=b.dataset.p;try{localStorage.setItem('conFilter',filter);}catch(e){}draw();});
 const L=$('#l');const ae=document.activeElement,fq=ae&&ae.tagName==='TEXTAREA'&&ae.closest('.q'),fk=fq?fq.dataset.k:null,dr=saveDrafts(L);L.innerHTML='';P.forEach(p=>L.appendChild(pend1(p)));
 v.groups.filter(g=>filter==='all'||g.project===filter).forEach(g=>{const h=document.createElement('h2');h.textContent=g.project+' ('+g.count+')';L.appendChild(h);g.items.forEach(q=>L.appendChild(q1(q)));});
 if(!v.count){const p=document.createElement('p');p.className='none';p.textContent='אין שאלות פתוחות';L.appendChild(p);}
 v.answered.filter(a=>filter==='all'||a.project===filter).forEach(a=>{const d=document.createElement('div');d.className='done';d.textContent=a.line;L.appendChild(d);});
 restoreDrafts(L,dr,fk);}
async function load(){const r=await call('refresh_questions',{});if(r.result&&r.result.structuredContent){D={view:sorted(r.result.structuredContent.questions,Date.now())};P=r.result.structuredContent.pending||[];const c=r.result._meta&&r.result._meta.code;if(c)code=c;draw();}else if(!D)$('#t').textContent='מחכה לך';}
async function send(q,a,el){if(busy||!a)return;busy=true;el.classList.add('wait');
 const r=await call(q.todo?'tap_todo':'answer_question',q.todo?{repo:q.repo,key:q.key,code}:{repo:q.repo,key:q.key,answer:a,code});busy=false;
 const res=r.result,c=res&&res._meta&&res._meta.code;if(c)code=c;
 if(!res||res.isError){el.classList.remove('wait');const m=res&&res.structuredContent&&res.structuredContent.error;let n=el.querySelector('.err');if(!n){n=document.createElement('p');n.className='err';el.appendChild(n);}n.textContent=m||'לא נשמר, נסה שוב';return;}
 await load();}
(async()=>{await rpc('ui/initialize',{appInfo:{name:'console',version:'1'},appCapabilities:{},protocolVersion:'2025-11-21'});parent.postMessage({jsonrpc:'2.0',method:'ui/notifications/initialized'},'*');
 load();setInterval(()=>{if(!document.hidden)load();},300000);/* #6386 */document.addEventListener('visibilitychange',()=>{if(!document.hidden)load();});})();`;
const CON_CARD_CSS=`:root{color-scheme:light dark;--bg:#fbf8f1;--card:#fff;--tx:#222;--mut:#666;--ac:#2d7ff9;--ok:#2a9d4a;--bad:#c62828;--ln:#e3ddd0}@media(prefers-color-scheme:dark){:root{--bg:#1d1d1f;--card:#2a2a2d;--tx:#eee;--mut:#aaa;--ln:#3c3c40;--bad:#ff8a80}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--tx);font:16px/1.45 system-ui,Arial,sans-serif;padding:12px;max-width:640px;margin-inline:auto;overflow-x:hidden}
h1{font-size:22px;margin:0 0 8px}h2{font-size:16px;color:var(--mut);margin:16px 0 6px}.q{background:var(--card);border:1px solid var(--ln);border-radius:14px;padding:12px;margin:8px 0}.q.wait{opacity:.5}
.bx{border-radius:2px;border-inline-start:4px solid rgba(128,128,128,.45);cursor:default;padding:8px 10px;margin:6px 0;background:rgba(128,128,128,.12);font-size:15px}.bx b{display:block;font-size:13px;margin-bottom:2px}.bx.g{background:rgba(42,157,74,.15)}.bx.a{background:rgba(184,110,0,.16)}.pj{font-size:13px;color:var(--mut)}.tx{margin:4px 0 10px;font-size:17px;overflow-wrap:anywhere}.bt{display:flex;flex-direction:column;gap:8px}
button{font:inherit;border:1px solid var(--ln);background:var(--card);color:var(--tx);border-radius:12px;padding:12px;min-height:44px;cursor:pointer;text-align:start}button.main{background:var(--ac);color:#fff;border-color:var(--ac)}
textarea{width:100%;font:inherit;border:1px solid var(--ln);border-radius:10px;padding:8px;margin-bottom:8px;background:var(--bg);color:var(--tx)}
#f{display:flex;flex-wrap:wrap;gap:6px}.chip{padding:6px 12px;min-height:36px;border-radius:99px}.chip.on{background:var(--ac);color:#fff}
.pend{border-color:#9a6200}.done{color:var(--ok);padding:6px 4px;font-size:15px}.none{text-align:center;color:var(--mut);padding:20px}.err{color:#d33;margin:6px 0 0}details{margin-top:8px;color:var(--mut);font-size:14px}.st{margin:0 0 10px;padding-inline-start:22px}.mut{color:var(--mut);margin:0 0 8px}`;
function conCardHtml(code,origin){return '<!doctype html><html lang="he" dir="rtl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>מחכה לך</title><style>'+CON_CARD_CSS+'</style></head><body><h1 id="t">מחכה לך</h1><div id="f"></div><div id="l"></div><script>window.__CODE__='+JSON.stringify(code)+';window.__CONSOLE__='+JSON.stringify(origin?origin+'/console':'')+';'+(CON_RPC_JS+CON_CARD_JS).replace(/<\//g,'<\\/')+'</script></body></html>';}
/* ---- #887 messages from the chat: a new task (to the project's inbox) or a note to the inspector. The model writes a DRAFT only; the owner's tap on
   the card (the one-time code of #885) queues it; the watchdog (tools/runner/console.py) delivers it. Never an answer: nothing here touches questions. ---- */
const CON_MSGS_H=20,CON_LATE_MS=18e5,CON_MSG_URI='ui://console/message.html';
/* ONE pure function: the state (colour) and the words of a message row on the card */
function conMsgView(m,now){
 if(m.status==='dropped')return {state:'',line:'בוטל. כתוב את התיקון בצ׳אט'};
 if(m.status==='draft')return {state:'need',line:'מחכה לאישור שלך'};
 if(m.status==='queued')return {state:'run',line:'בתור לשליחה'};
 if(m.issue)return {state:'done',line:'נפתח '+String(m.repo||'').split('/').pop()+'#'+m.issue+(m.title?': '+m.title:'')};
 if(m.kind==='inspector')return {state:m.reply?'done':'run',line:'נשלח למפקח'};
 if(now-m.sent_at>=18e5)return {state:'stuck',line:'ממתין ל-inbox'};
 return {state:'run',line:'נשלח, מחכה למספר'};}
/* end conMsgView */
const conProjects=async env=>((await env.DB.prepare('SELECT name,repo FROM console_projects ORDER BY name').all()).results)||[];
async function conMsgTool(name,a,env){
 await conaInit(env);a=a||{};
 const fail=(m,meta)=>conMcpT(m,{error:m},meta,1);
 const get=id=>env.DB.prepare('SELECT id,kind,text_he,status,created_at,sent_at,issue,title,reply,replied_at,project,repo FROM console_msgs WHERE id=?').bind(id).first();
 if(name==='propose_task'||name==='message_inspector'){
  const text=typeof a.text_he==='string'?a.text_he.trim():'';
  if(!conStr(text,2000))return fail('טקסט ריק או ארוך מ-2000 תווים');
  if(a.project!=null&&a.project!==''&&!conStr(a.project,60))return fail('בקשה לא תקינה');
  const now=Date.now();
  if((await env.DB.prepare('SELECT COUNT(*) AS n FROM console_msgs WHERE created_at>?').bind(now-36e5).first()).n>=CON_MSGS_H)return fail('יותר מ-20 הודעות בשעה, נסה מאוחר יותר');
  const ps=await conProjects(env),names=ps.map(p=>p.name);
  let project=a.project||'';
  if(!project){const last=await env.DB.prepare("SELECT project FROM console_msgs WHERE status IN ('queued','sent') ORDER BY id DESC LIMIT 1").first();project=last&&names.indexOf(last.project)>=0?last.project:'';}
  const hit=ps.find(p=>p.name===project),kind=name==='propose_task'?'task':'inspector';
  const r=await env.DB.prepare("INSERT INTO console_msgs(kind,text_he,status,created_at,project,repo) VALUES(?,?,'draft',?,?,?)").bind(kind,text,now,project,hit?hit.repo:'').run();
  const id=r.meta.last_row_id;
  return conMcpT('ככה הבנתי: '+text+'\nטיוטה בלבד: נשלחת רק כשהבעלים לוחץ "פתח" בכרטיס.'+(hit?'\nפרויקט: '+project:'\n'+(project?'פרויקט לא מוכר: '+project+'. ':'לא נבחר פרויקט. ')+'פרויקטים: '+names.join(', ')+'. אם לא ברור, שאל את הבעלים.'),{id,kind,status:'draft',project,projects:names});}
 if(!Number.isInteger(a.id))return fail('בקשה לא תקינה');
 if(name==='message_status'){const m=await get(a.id);if(!m)return fail('אין הודעה כזו');
  return conMcpT(conMsgView(m,Date.now()).line,{message:m,projects:(await conProjects(env)).map(p=>p.name)},{code:await conNewOtc(env)});}
 /* submit_message / drop_message: app only, and only with the card's one-time code */
 if(!(await conUseOtc(env,a.code)))return fail('הכרטיס פג תוקף, רענן');
 const meta={code:await conNewOtc(env)},m=await get(a.id);
 if(!m||m.status!=='draft')return fail('הטיוטה כבר לא פתוחה',meta);
 let w;
 if(name==='drop_message')w=await env.DB.prepare("UPDATE console_msgs SET status='dropped' WHERE id=? AND status='draft'").bind(a.id).run();
 else{const hit=(await conProjects(env)).find(p=>p.name===(a.project!=null?a.project:m.project));
  if(!hit)return fail('בחר פרויקט מהרשימה',meta);
  w=await env.DB.prepare("UPDATE console_msgs SET status='queued',project=?,repo=? WHERE id=? AND status='draft'").bind(hit.name,hit.repo,a.id).run();}
 if(!(w&&w.meta&&w.meta.changes===1))return fail('הטיוטה כבר לא פתוחה',meta);
 return conMcpT('נשמר',{ok:true},meta);}
/* the message card: ONE message, the id comes from the tool result, the text always from the server (what is shown = what is sent) */
const CON_MSG_JS=`
const view=${conMsgView.toString()};
let MID=null,code=window.__CODE__,M=null,projects=[],pick=null,busy=false,at=0,err='';
function draw(){const F=$('#fresh');
 if(at){const old=Date.now()-at>6e5;F.textContent='נתונים מ-'+new Date(at).toLocaleTimeString('he-IL',{hour:'2-digit',minute:'2-digit'})+(old?' · הנתונים ישנים':'');F.className=old?'mut old':'mut';}
 if(!M)return;
 const draft=M.status==='draft',insp=M.kind==='inspector',v=view(M,Date.now());
 $('#t').textContent=draft?'ככה הבנתי:':insp?'הודעה למפקח':'משימה חדשה';
 let h='<section class="q"><p class="tx">'+esc(M.text_he)+'</p>';
 if(insp)h+='<p class="mut">זו הודעה למפקח, לא תשובה לשאלה.</p>';
 if(draft)h+=(projects.length?'<p class="pj">פרויקט:</p><div id="f">'+projects.map(p=>'<button class="chip'+(p===pick?' on':'')+'" data-p="'+esc(p)+'" aria-pressed="'+(p===pick)+'">'+(p===pick?'✓ ':'')+'<bdi>'+esc(p)+'</bdi></button>').join('')+'</div>':'<p class="err">אין עדיין רשימת פרויקטים</p>')+
  '<div class="bt"><button class="main" id="go">פתח</button><button class="link" id="fix">תקן</button></div>';
 else h+='<p class="pj"><bdi>'+esc(M.project)+'</bdi></p><p class="state s-'+v.state+'">'+esc(v.line)+'</p>'+(M.reply?'<p class="reply">תשובה: '+esc(M.reply)+'</p>':'');
 $('#l').innerHTML=h+(err?'<p class="err">'+esc(err)+'</p>':'')+'</section>';
 document.querySelectorAll('.chip').forEach(b=>b.onclick=()=>{pick=b.dataset.p;err='';draw();});
 if(draft){$('#go').onclick=()=>{if(!pick){err='בחר פרויקט';draw();return;}act('submit_message',{project:pick});};$('#fix').onclick=()=>act('drop_message',{});}}
async function load(){if(MID==null)return;const r=await call('message_status',{id:MID}),s=r.result&&!r.result.isError&&r.result.structuredContent;
 if(s){M=s.message;projects=s.projects;if(projects.indexOf(pick)<0)pick=projects.indexOf(M.project)>=0?M.project:null;const c=r.result._meta&&r.result._meta.code;if(c)code=c;at=Date.now();}draw();}
async function act(name,args){if(busy)return;busy=true;err='';const r=await call(name,Object.assign({id:MID,code},args)),res=r.result;
 if(!res||res.isError)err=(res&&res.structuredContent&&res.structuredContent.error)||'לא נשמר, נסה שוב';await load();busy=false;}
addEventListener('message',e=>{const m=e.data;if(!m||m.jsonrpc!=='2.0'||m.method!=='ui/notifications/tool-result')return;const s=m.params&&m.params.structuredContent;if(s&&s.id){MID=s.id;load();}else if(s&&s.error)$('#l').innerHTML='<p class="err">'+esc(s.error)+'</p>';});
(async()=>{await rpc('ui/initialize',{appInfo:{name:'console-message',version:'1'},appCapabilities:{},protocolVersion:'2025-11-21'});parent.postMessage({jsonrpc:'2.0',method:'ui/notifications/initialized'},'*');
 setInterval(()=>{if(!document.hidden)load();else draw();},30000);document.addEventListener('visibilitychange',()=>{if(!document.hidden)load();});})();`;
const CON_MSG_CSS=`.tx{white-space:pre-wrap}#f{margin-bottom:12px}.bt .link{border:0;background:none;color:var(--mut);text-align:center;text-decoration:underline}
.state{font-size:19px;font-weight:600;margin:8px 0 0}.s-need{color:#9a6200}.s-run{color:var(--ac)}.s-done{color:var(--ok)}.s-stuck{color:#d33}
.reply{white-space:pre-wrap;overflow-wrap:anywhere;border-top:1px solid var(--ln);padding-top:10px;margin:10px 0 0}#fresh{font-size:13px;margin:12px 0 0}#fresh.old{color:#9a6200}`;
function conMsgHtml(code){return '<!doctype html><html lang="he" dir="rtl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>קונסולה</title><style>'+CON_CARD_CSS+CON_MSG_CSS+'</style></head><body><h1 id="t">קונסולה</h1><div id="l"><p class="none">טוען…</p></div><p id="fresh" class="mut"></p><script>window.__CODE__='+JSON.stringify(code)+';'+(CON_RPC_JS+CON_MSG_JS).replace(/<\//g,'<\\/')+'</script></body></html>';}

/* ---- #949 the topics card: ONE pure function (also tested alone) turns the pushed view + a range [a,b] (ms) into the counts at the top and the rows ---- */
function conTopicsView(d,a,b,now){
 /* events exist only from d.since (the window start): a range that starts earlier is cut to it and says so (cut), never counted short in silence */
 const s=Number.isFinite(d.since)?d.since*1e3:-Infinity,cut=a<s;if(cut)a=s;
 const ev=d.events||{merged:[],closed:[],opened:[]},inr=r=>r[0]*1e3>=a&&r[0]*1e3<=b;
 const cnt=rows=>rows.filter(inr).length,per=(rows,k)=>rows.filter(r=>inr(r)&&r[1]===k).length;
 const counts={merged:cnt(ev.merged),closed:cnt(ev.closed),opened:cnt(ev.opened)},rows=[];
 for(const t of d.topics||[]){const m=per(ev.merged,t.key),c=per(ev.closed,t.key);
  if(t.state==='done'&&!m&&!c)continue;/* a finished topic shows only when something of it happened in the range */
  rows.push({...t,merged:m,closedN:c});}
 const order={need:0,run:1,wait:2,done:3};rows.sort((x,y)=>order[x.state]-order[y.state]);
 const n=s=>rows.filter(r=>r.state===s).length;
 return {counts,rows,need:n('need'),run:n('run'),wait:n('wait'),done:n('done'),open:n('need')+n('run')+n('wait'),from:a,cut};}
/* end conTopicsView */
const CON_TOPICS_URI='ui://console/topics.html';
async function conTopics(env){await conaInit(env);
 const r=await env.DB.prepare('SELECT at,body FROM topics_view WHERE id=1').first();
 const v=r?{at:r.at,...JSON.parse(r.body)}:{at:null,projects:[],topics:[],events:{merged:[],closed:[],opened:[]}};
 return {text:v.topics.length+' נושאים',sc:v};}
const CON_TOPICS_JS=`
const view=${conTopicsView.toString()};
const STW={need:'מחכה לך',run:'רצה',wait:'מוכנה',done:'הסתיים'};
let D=null,more=false,from=null,to=null,seen=0,fresh=0;
try{seen=+localStorage.getItem('conTopicsVisit')||0;}catch(e){}
const DAY=864e5,sod=s=>new Date(s+'T00:00:00').getTime(),eod=s=>new Date(s+'T23:59:59').getTime();
const dstr=t=>{const d=new Date(t),p=n=>String(n).padStart(2,'0');return d.getFullYear()+'-'+p(d.getMonth()+1)+'-'+p(d.getDate());};
const hm=t=>new Date(t).toLocaleTimeString('he-IL',{hour:'2-digit',minute:'2-digit'});
function range(){const now=Date.now();if(from||to)return [from?sod(from):now-7*DAY,to?eod(to):now];return [seen||now-DAY,now];}
const safe=u=>/^https:\\/\\/github\\.com\\//.test(u||'')?u:'';
function row(t,multi){const e=t.eta;
 const det='<div class="dt"><div>פתוחות: '+t.open+' · הסתיימו: '+t.done+(t.merged?' · הוכנסו למשחק: '+t.merged:'')+'</div>'+(e?'<div>חישוב: '+esc(e.basis)+'</div>':'')+
  '<ul class="it">'+(t.items||[]).map(i=>'<li>'+(i.s==='done'?'✓ ':'')+'<bdi>#'+i.n+'</bdi> '+esc(i.t)+'</li>').join('')+'</ul>'+(safe(t.link)?'<a class="lk" target="_blank" rel="noopener" href="'+esc(safe(t.link))+'">לפתוח</a>':'')+'</div>';
 return '<details class="tp"><summary><span class="s s-'+t.state+'"><span aria-hidden="true">●</span> '+esc(t.status||STW[t.state])+'</span><span class="tt">'+esc(t.title)+'</span>'+
  '<span class="mt">'+[multi?'<bdi>'+esc(t.project)+'</bdi>':'',t.state==='done'?'':(e?esc(e.label):'—')].filter(Boolean).join(' · ')+'</span></summary>'+det+'</details>';}
function draw(){if(!D)return;const [a,b]=range(),v=view(D,a,b,Date.now()),multi=(D.projects||[]).length>1;
 $('#t').textContent=!D.topics.length?'עוד אין נתונים':v.open?(v.open===1?'נושא אחד פתוח':v.open+' נושאים פתוחים'):'אין נושאים פתוחים';
 $('#sub').textContent=v.need?(v.need===1?'אחד מהם מחכה לך':v.need+' מהם מחכים לך'):'';
 const mn=Number.isFinite(D.since)?' min="'+dstr(D.since*1e3)+'"':'',fv=v.cut||!from?dstr(v.from):from,tv=to||dstr(b);
 $('#rg').innerHTML='<label>מתאריך <input type="date" id="df"'+mn+' value="'+fv+'"></label><label>עד תאריך <input type="date" id="dt"'+mn+' value="'+tv+'"></label>'+
  '<p class="ct">הוכנסו למשחק: <b>'+v.counts.merged+'</b> · נסגרו: <b>'+v.counts.closed+'</b> · נפתחו: <b>'+v.counts.opened+'</b></p>'+
  (v.cut?'<p class="mut">רק '+(D.days||14)+' הימים האחרונים</p>':from||to?'':'<p class="mut">מאז הביקור הקודם</p>');
 $('#df').onchange=e=>{from=e.target.value;draw();};$('#dt').onchange=e=>{to=e.target.value;draw();};
 const rows=v.rows,shown=more?rows:rows.slice(0,5);
 $('#l').innerHTML=shown.map(t=>row(t,multi)).join('')+(rows.length>5&&!more?'<button class="more" id="mo">עוד '+(rows.length-5)+'</button>':'');
 const mo=$('#mo');if(mo)mo.onclick=()=>{more=true;draw();};
 const F=$('#fresh'),old=Date.now()-fresh>6e5;F.textContent=D.at?'נתונים מ-'+hm(D.at)+(old?' · הנתונים ישנים':''):'';F.className=old?'mut old':'mut';}
async function load(){const r=await call('refresh_topics',{}),s=r.result&&!r.result.isError&&r.result.structuredContent;if(s){D=s;fresh=s.at||0;draw();}else if(!D)$('#t').textContent='לא הצלחתי לטעון';}
addEventListener('pagehide',()=>{try{localStorage.setItem('conTopicsVisit',String(Date.now()));}catch(e){}});
document.addEventListener('visibilitychange',()=>{if(document.hidden){try{localStorage.setItem('conTopicsVisit',String(Date.now()));}catch(e){}}else load();});
(async()=>{await rpc('ui/initialize',{appInfo:{name:'console-topics',version:'1'},appCapabilities:{},protocolVersion:'2025-11-21'});parent.postMessage({jsonrpc:'2.0',method:'ui/notifications/initialized'},'*');
 load();setInterval(()=>{if(!document.hidden)load();},60000);})();`;
const CON_TOPICS_CSS=`#sub{margin:-4px 0 12px;color:var(--mut)}#rg{display:flex;flex-wrap:wrap;gap:8px 14px;margin-bottom:12px}#rg label{font-size:14px;color:var(--mut)}#rg input{font:inherit;min-height:44px;margin-inline-start:6px}.ct{width:100%;margin:0;font-size:16px;color:var(--tx)}#rg .mut{width:100%;margin:0}
.tp{background:var(--card);border:1px solid var(--ln);border-radius:14px;margin:8px 0}.tp summary{display:grid;grid-template-columns:auto 1fr;gap:2px 10px;padding:12px;min-height:44px;cursor:pointer;list-style:none}.tp summary::-webkit-details-marker{display:none}
.tt{font-size:17px;overflow-wrap:anywhere}.mt{grid-column:2;font-size:14px;color:var(--mut)}.s{font-size:14px;font-weight:600;white-space:nowrap}.s-need{color:#9a6200}.s-run{color:var(--ac)}.s-done{color:var(--ok)}.s-wait{color:var(--mut)}
.dt{padding:0 12px 12px;font-size:14px;color:var(--mut)}.it{margin:6px 0;padding-inline-start:18px}.lk{display:inline-block;min-height:44px;line-height:44px;color:var(--ac)}.more{width:100%;text-align:center}.mut.old,#fresh.old{color:#9a6200}`;
function conTopicsHtml(){return '<!doctype html><html lang="he" dir="rtl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>נושאים</title><style>'+CON_CARD_CSS+CON_TOPICS_CSS+'</style></head><body><h1 id="t">נושאים</h1><p id="sub"></p><div id="rg"></div><div id="l"><p class="none">טוען…</p></div><p id="fresh" class="mut"></p><script>'+(CON_RPC_JS+CON_TOPICS_JS).replace(/<\//g,'<\\/')+'</script></body></html>';}
/* ---- #888 the status card 'מה קורה': per project what is open, what waits, the last deploy ---- */
const CON_STATE_MAX=10240;/* bytes of one project's json */
const CON_JOURNAL_MAX=20480,CON_JOURNAL_IN_MAX=26624;/* the stored row / the request: an old PC still pushes the old shape (26000 B with the events) until it updates *//* #2760 the journal view (project journal): a 24 h forecast, the sample arrays; #4264 no events (the diary has them) */
const CON_JOURNAL_ADDS_PER_HOUR=20;/* #2761 D1 budget: at most 20 added rows an hour (one count read + one write each); a read lists at most 50 rows */
const conFactoryMem=new Map();/* #3445 the 60 s answer cache of /api/console/factory when the platform has no Cache API (per isolate) */
const CON_NOW_STALE_MS=9e5,CON_JOURNAL_STALE_MS=18e5,CON_JOURNAL_ADD_SOURCE='dot-api';
/* #2761 the text of an added entry: the SAME rules as the journal writer (tools/runner/factory_journal.py: secret shapes, emails, phones, short text only), a bit stricter because the cloud has no names list:
   one line of printable ASCII, 3-100 characters (a private name or a prompt cannot ride along in Hebrew or in a long text). Only these fields; the sender never sets the source, the time or the id. */
const CON_JADD_BAD=/(\bsk-[A-Za-z0-9_-]{8,}|\bgh[pousr]_[A-Za-z0-9]{16,}|github_pat_\w{10,}|\bAKIA[0-9A-Z]{12,}|\bbearer\s+\S{8,}|[\w.+-]+@[\w-]+\.[\w.-]+|-----BEGIN [A-Z ]*KEY|(?:passw\w*|secret|token|api[_-]?key)\s*[=:]|\+\d[\d -]{8,}\d|(?<!\d)\(?\d{2,3}\)?[ -]\d{3}[ -]\d{3,4}(?!\d)|(?<![\w.])0[2-9]\d{8}(?!\w))/i;
function conJournalAddClean(o){
 if(!o||typeof o!=='object'||Array.isArray(o))return null;
 for(const k of Object.keys(o))if(!['text','kind','task','corrects'].includes(k))return null;
 if(typeof o.text!=='string'||!/^[\x20-\x7E]{3,100}$/.test(o.text)||CON_JADD_BAD.test(o.text)||!/^\s*\S/.test(o.text))return null;
 if(o.kind!=='note'&&o.kind!=='correction')return null;
 const id=x=>x==null||(Number.isInteger(x)&&x>0&&x<=1e9);
 if(!id(o.task)||!id(o.corrects)||(o.corrects!=null&&o.kind!=='correction'))return null;
 return {text:o.text.trim(),kind:o.kind,task:o.task==null?null:o.task,corrects:o.corrects==null?null:o.corrects};}
/* #3736 the diary: limits (tools/runner/d1_budget.json `events` says the same numbers; a test compares), the plain-sentence builder (the wording of the page's #3408 table, as text) and the checks */
const CON_EVT_BATCH=200,CON_EVT_PAGE=100,CON_EVT_KEEP_DAYS=14,CON_EVT_CACHE_S=60,CON_EVT_PURGE=2500;
/* #5998 the daily cap, held HERE for all pushers together, per UTC day of insert: CON_EVT_DAY_INFO events of any severity, up to CON_EVT_DAY with warn / error / critical (journal_view.py keeps the same two as its first filter).
   #6167 the day's count travels in the rows themselves (`dayn` of the newest row), so no counter is written; a push's row goes in only if no other row went in since it was counted, so two pushes cannot both take the last place. */
const CON_EVT_DAY=2300,CON_EVT_DAY_INFO=2000;
const conEvTx=async(env,l)=>{if(typeof env.DB.batch==='function')return env.DB.batch(l);const out=[];for(const s of l)out.push(await s.run());return out;};
const conEvNewDay=env=>env.DB.prepare('INSERT INTO con_events_day(id,day,base,purged,last) SELECT 1,?,COALESCE((SELECT rowid FROM events ORDER BY rowid DESC LIMIT 1),0),0,0 WHERE true ON CONFLICT(id) DO UPDATE SET day=excluded.day,base=excluded.base,purged=0,last=0 WHERE excluded.day>con_events_day.day').bind(Math.floor(Date.now()/864e5));
/* rows (conEvClean) -> {added, dup (the id is stored), capped (refused: the day is full)} */
async function conEvStore(env,rows){
 if(!rows.length)return {added:0,dup:0,capped:0};
 const uniq=[...new Map(rows.map(r=>[r[0],r])).values()],ids=JSON.stringify(uniq.map(r=>r[0])),low=Math.min(...uniq.map(r=>r[1]))*1000;
 for(let tries=0;tries<8;tries++){
  const last=await env.DB.prepare('SELECT id,day,dayn FROM event_packs ORDER BY id DESC LIMIT 1').first(),today=Math.floor(Date.now()/864e5),cur=!!last&&last.day>=today;
  /* stored already: an old one-per-event row, or a row stored since the oldest event of this push (a row's id is never below the event times inside it) */
  const have=new Set((((await env.DB.prepare('SELECT id FROM events WHERE id IN (SELECT value FROM json_each(?))').bind(ids).all()).results)||[]).map(x=>x.id));
  for(const p of(((await env.DB.prepare('SELECT body FROM event_packs WHERE id>=?').bind(low).all()).results)||[]))for(const a of JSON.parse(p.body))have.add(a[0]);
  /* the day's first row counts the old-shape rows stored today (the day of the deploy) */
  let n=cur?last.dayn:0;if(!cur){const o=await env.DB.prepare('SELECT (SELECT COALESCE(MAX(rowid),0) FROM events)-base AS n FROM con_events_day WHERE id=1 AND day>=?').bind(today).first();if(o&&o.n>0)n=o.n;}
  const fresh=uniq.filter(r=>!have.has(r[0])),take=[];
  for(const r of fresh)if(n<(CON_EVT_BAD.includes(r[6])?CON_EVT_DAY:CON_EVT_DAY_INFO)){take.push(r);n++;}
  const out={added:take.length,dup:rows.length-fresh.length,capped:fresh.length-take.length};
  if(!take.length)return out;
  const key=Math.max(Date.now(),Math.max(...take.map(r=>r[1]))*1000,last?last.id+1:0),bad=take.some(r=>conEvIsBad(conEvRow(r)))?1:0;
  const w=await env.DB.prepare('INSERT INTO event_packs(id,day,dayn,bad,body) SELECT ?,?,?,?,? WHERE COALESCE((SELECT id FROM event_packs ORDER BY id DESC LIMIT 1),0)=?').bind(key,cur?last.day:today,n,bad,JSON.stringify(take),last?last.id:0).run();
  if(w.meta&&w.meta.changes>0)return out;}
 throw new Error('diary: other pushes kept coming first');}
/* #6167 reading: the stored rows are lists in the column order of conEvClean */
const CON_EVT_COLS=['id','ts','source','project','kind','event','severity','worker','issue','cid','text','detail','icon'],CON_EVT_BAD=['warn','error','critical'];
const conEvRow=a=>Object.fromEntries(CON_EVT_COLS.map((c,i)=>[c,a[i]])),conEvIsBad=r=>CON_EVT_BAD.includes(r.severity)||r.kind==='prob';
const conEvOrder=(a,b)=>b.ts-a.ts||(a.id<b.id?1:a.id>b.id?-1:0),conEvLow=s=>s.replace(/[A-Z]/g,c=>c.toLowerCase())/* like SQL LIKE: only ASCII ignores case */;
/* the newest `need` events of the pushed rows that pass `match`, newest first. `like` = strings a row's text must hold (a row without them is not even sent here), `bad` = only rows with a problem (partial index), `from` = oldest event time.
   Rows are walked newest first and no row holds an event later than its own id, so the walk stops as soon as the rows left cannot reach the answer. One D1 row read per stored row. */
async function conEvScan(env,{need,match,like=[],bad=false,from=null}){
 const sql='SELECT id,body FROM event_packs'+(bad?' INDEXED BY event_packs_bad WHERE bad=1 AND':' WHERE')+' id<? AND id>=?'+like.map(()=>' AND instr(lower(body),lower(?))>0').join('')+' ORDER BY id DESC LIMIT ?';
 let out=[],before=Number.MAX_SAFE_INTEGER,n=need;
 for(;;){
  const ps=((await env.DB.prepare(sql).bind(before,from==null?0:from*1000,...like,n).all()).results)||[];
  for(const p of ps)for(const a of JSON.parse(p.body)){const r=conEvRow(a);if(match(r))out.push(r);}
  out=out.sort(conEvOrder).slice(0,need);
  if(ps.length<n)return out;
  before=ps[ps.length-1].id;
  if(out.length===need&&out[need-1].ts>before/1000)return out;
  n=Math.min(n*2,4000);}}
/* the daily purge -> rows dropped. A 1 h margin: a row only just past 14 days is left for the next purge, so the table's own 14-day rule never meets a clock a little apart. #5818 the oldest first;
   old-shape rows (7 row writes each) by event time, #5998 at most CON_EVT_PURGE a UTC day however many pushers ask; #6167 rows of a push by the time they were stored, at most CON_EVT_PURGE a request. */
async function conEvPurge(env){
 const old=Math.floor(Date.now()/1000)-CON_EVT_KEEP_DAYS*86400-3600,pick=' FROM events WHERE ts<?';
 const k='(SELECT COUNT(*) FROM (SELECT 1'+pick+' LIMIT (SELECT MAX(0,'+CON_EVT_PURGE+'-purged) FROM con_events_day WHERE id=1)))';
 const r=await conEvTx(env,[conEvNewDay(env),
  env.DB.prepare('UPDATE con_events_day SET last='+k+',purged=purged+'+k+' WHERE id=1 AND (last>0 OR '+k+'>0)').bind(old,old,old),
  env.DB.prepare('DELETE FROM events WHERE id IN (SELECT id'+pick+' ORDER BY ts LIMIT (SELECT last FROM con_events_day WHERE id=1))').bind(old)]);
 const p=await env.DB.prepare('DELETE FROM event_packs WHERE id IN (SELECT id FROM event_packs WHERE id<? ORDER BY id LIMIT ?)').bind(old*1000,CON_EVT_PURGE).run();
 return (r[2]&&r[2].meta?r[2].meta.changes:0)+((p.meta&&p.meta.changes)||0);}
const CON_EVT_CHIPS=['prob','merge','work','q','restart'],CON_EVT_SEV=['debug','info','warn','error','critical'];
const conEvOn=(T,w)=>T?' '+w+' '+T:'',conEvOf=T=>T||'משימה',conEvRs=e=>((/\bresult=(\w+)/.exec(e.d||'')||[])[1]||''),conEvDv=(e,k)=>((new RegExp('\\b'+k+'=(\\S+)').exec(e.d||'')||[])[1]||'');
const CON_PVN={claude:'Claude',codex:'Codex',agy:'Agy',opencode:'OpenCode'},CON_PVW={limit:'הגיע לגבול',error:'שגיאה',outage:'תקלה אצל הספק',login:'כניסה נכשלה',timeout:'לא ענה בזמן',busy:'עסוק'},conPvw=w=>CON_PVW[w]?' ('+CON_PVW[w]+')':'';      /* #5061 a fallback or a dead end of the provider router, one line in the hour it happened */
const CON_EVT={
 work_intake:['work','i-work',T=>'נפתחה משימה חדשה'+(T?': '+T:'')],
 work_started:['work','i-work',T=>'התחילה עבודה'+conEvOn(T,'על')],
 worker_up:['work','i-work',T=>'עובד התחיל לעבוד'+conEvOn(T,'על')],
 worker_gone:['work','i-work',T=>'עובד סיים לעבוד'+conEvOn(T,'על')],
 worker_queued:['work','i-work',()=>'עובד מחכה בתור להתחלה'],
 workers_unknown:['work','i-q',()=>'לא ידוע כמה עובדים עובדים עכשיו'],
 work_finished:['work','i-work',T=>'עובד סיים את '+conEvOf(T)+' והעביר לסקירה'],
 provider_moved:['work','i-chip',(T,e)=>'העבודה על '+conEvOf(T)+' עברה מ-'+(CON_PVN[conEvDv(e,'from')]||conEvDv(e,'from')||'ספק אחר')+' ל-'+(CON_PVN[conEvDv(e,'to')]||conEvDv(e,'to')||'ספק אחר')+conPvw(conEvDv(e,'why'))],
 provider_stuck:['prob','i-warn',T=>'אף ספק לא יכול לקחת את '+conEvOf(T)+': היא ממתינה'],
 work_held:['work','i-work',T=>'העבודה על '+conEvOf(T)+' נעצרה וממתינה'],
 work_resumed:['work','i-work',T=>'העבודה על '+conEvOf(T)+' התחדשה'],
 work_ended:['work','i-work',T=>'העבודה על '+conEvOf(T)+' הסתיימה'],
 test_result:['work','i-check',(T,e)=>conEvRs(e)==='fail'?'הבדיקות של '+conEvOf(T)+' נכשלו':conEvRs(e)==='pass'?'הבדיקות של '+conEvOf(T)+' עברו':'הבדיקות של '+conEvOf(T)+' הסתיימו'],
 ci_result:['work','i-check',(T,e)=>conEvRs(e)==='green'?'הבדיקות הראשיות של '+conEvOf(T)+' עברו':'הבדיקות הראשיות של '+conEvOf(T)+' לא עברו'],
 review_done:['work','i-check',T=>'הסקירה של '+conEvOf(T)+' הסתיימה'],
 lane_started:['work','i-work',()=>'התחילה עבודה במסלול חדש'],
 lane_freed:['work','i-work',()=>'מסלול עבודה התפנה'],
 lanes_changed:['work','i-meter',()=>'מספר העובדים המותר השתנה'],
 run_usage:['work','i-work',(T,e)=>'ריצת '+({worker:'עובד',fix:'תיקון',reviewer:'סוקר',tester:'בודק'}[conEvDv(e,'role')]||'עובד')+' על '+conEvOf(T)],
 work_merged:['merge','i-merge',T=>'מוזג וחי באתר'+(T?': '+T:'')],
 pr_merged:['merge','i-merge',T=>'מוזג וחי באתר'+(T?': '+T:'')],
 owner_question:['q','i-bell',()=>'שאלה חדשה מחכה לך'],
 owner_answer:['q','i-bell',()=>'ענית על שאלה'],
 restarted:['restart','i-redo',(T,e)=>{const w=conEvDv(e,'what'),n=conEvDv(e,'name'),rc=conEvDv(e,'rc'),bad=rc!==''&&rc!=='0',who=w==='control'?'חלון בקרה'+(n?' '+n:''):w==='watchdog'?'המשגיח':'';
  return who?(bad?'ההפעלה מחדש של '+who+' נכשלה':who+' הופעל מחדש'):bad?'ההפעלה מחדש נכשלה':'המערכת הופעלה מחדש';}],
 watchdog_outage:['restart','i-redo',(T,e)=>{const m=/\bminutes=(\d+)/.exec(e.d||'');return m?'המשגיח לא פעל במשך '+m[1]+' דקות וחזר לפעול':'המשגיח הפסיק לפעול וחזר לפעול';}],
 pc_down:['restart','i-redo',(T,e)=>{const m=/\bminutes=(\d+)/.exec(e.d||'');return m?'המחשב היה כבוי '+m[1]+' דקות וחזר לפעול':'המחשב היה כבוי וחזר לפעול';}],
 poller_exit:['restart','i-redo',()=>'מנגנון ההפעלה נעצר'],
 poller_replaced:['restart','i-redo',()=>'מנגנון ההפעלה הוחלף בגרסה חדשה'],
 incident_open:['prob','i-warn',()=>'נפתחה בעיה שדורשת טיפול'],
 incident_owner:['prob','i-warn',()=>'הבעיה הועברה לטיפול'],
 incident_action:['prob','i-warn',()=>'נעשתה פעולה לטיפול בבעיה'],
 incident_resolved:['prob','i-check',()=>'הבעיה נפתרה'],
 incident_repeated:['prob','i-warn',()=>'הבעיה חזרה שוב']
};
const CON_EVP=[['deploy',['merge','i-merge',()=>'האתר עודכן']],['incident_',['prob','i-warn',()=>'עדכון על בעיה']]],CON_EVG=['','i-q',T=>'אירוע במערכת'+(T?' ('+T+')':'')];
/* -> [kind (the chip), icon, the plain sentence] for a pushed event {e, v, d, k}; title = the cached title of its task (may be '') */
function conEvSentence(e,title){
 const T=e.k==null?'':(title||'משימה #'+e.k);const t=CON_EVT[e.e]||(CON_EVP.find(([k])=>e.e.indexOf(k)===0)||[])[1]||CON_EVG;
 const bad=e.v==='warn'||e.v==='error'||e.v==='critical',kind=['restart','q','merge'].includes(t[0])?t[0]:(e.e.indexOf('incident_')===0||bad?'prob':t[0]);
 return [kind,t[1],t[2](T,e)];}
const CON_EVT_ID=/^[\w.:#\/-]{1,64}$/,CON_EVT_CTRL=/[\x00-\x1f\x7f-\x9f\u2028\u2029\u200e\u200f\u202a-\u202e\u2066-\u2069]/,CON_EVT_PRIV=/(?:^|\s)(?:\w*_)?(?:answers?|text|question|prompt|transcript|kid|child|words?|play)\w*=/i;
/* one pushed event -> the row to store, or null (skipped). Same secret shapes as the journal writer (CON_JADD_BAD); the PC pushes only what the journal accepted, this is the second lock. */
function conEvClean(x){
 if(!x||typeof x!=='object'||Array.isArray(x))return null;
 const idn=(v,req)=>v==null||v===''?!req:typeof v==='string'&&CON_EVT_ID.test(v);
 if(!idn(x.id,1)||!idn(x.s,1)||!idn(x.e,1)||!idn(x.c,1)||!idn(x.w,0))return null;
 if(!Number.isInteger(x.t)||x.t<1e9||x.t>Date.now()/1000+86400/* #6167 a row's id is never below its events' times, so a time days ahead would push the ids ahead too */||!CON_EVT_SEV.includes(x.v))return null;
 if(x.k!=null&&!(Number.isInteger(x.k)&&x.k>0&&x.k<=1e9))return null;
 if(x.p!=null&&!(typeof x.p==='string'&&/^[\w-]{1,30}$/.test(x.p)))return null;
 const txt=(v,n)=>v==null||(typeof v==='string'&&v.length<=n&&!CON_EVT_CTRL.test(v)&&!CON_JADD_BAD.test(v));
 if(!txt(x.d,100)||!txt(x.ti,80)||(x.d!=null&&CON_EVT_PRIV.test(x.d)))return null;
 const [kind,icon,text]=conEvSentence(x,x.ti||'');
 return [x.id,x.t,x.s,x.p||null,kind,x.e,x.v,x.w||null,x.k==null?null:x.k,x.c,text,kind==='q'||x.d==null||x.d===''?null:x.d,icon];}
/* the read query (GET): every value is checked, an unknown name is refused. -> {err} | {sql,args,limit,key (the cache key: the sorted query)} */
function conEvQuery(u){
 const sp=u.searchParams,names=['from','to','project','source','kind','severity','issue','q','cursor','limit'];
 for(const k of new Set(sp.keys()))if(!names.includes(k)||sp.getAll(k).length>1)return {err:k};
 const g=k=>sp.has(k)?sp.get(k):null,bad=k=>({err:k}),int=v=>/^\d{1,10}$/.test(v)&&+v<=4e9;
 const from=g('from'),to=g('to'),pj=g('project'),src=g('source'),kind=g('kind'),sev=g('severity'),iss=g('issue'),cur=g('cursor'),lim=g('limit');let q=g('q');
 if(from!=null&&!int(from))return bad('from');if(to!=null&&!int(to))return bad('to');if(from!=null&&to!=null&&+from>=+to)return bad('from');
 if(pj!=null&&!/^[\w-]{1,30}$/.test(pj))return bad('project');if(src!=null&&!/^[\w.:#-]{1,64}$/.test(src))return bad('source');
 if(kind!=null&&!CON_EVT_CHIPS.includes(kind))return bad('kind');if(sev!=null&&!CON_EVT_SEV.includes(sev))return bad('severity');
 if(iss!=null&&!/^[1-9]\d{0,8}$/.test(iss))return bad('issue');
 if(q!=null){q=q.replace(/^#/,'').trim();if(!q||q.length>60||CON_EVT_CTRL.test(q))return bad('q');}
 let cm=null;if(cur!=null){cm=/^(\d{1,10}):([\w.:#\/-]{1,64})$/.exec(cur);if(!cm)return bad('cursor');}
 if(lim!=null&&!(/^\d{1,3}$/.test(lim)&&+lim>=1&&+lim<=CON_EVT_PAGE))return bad('limit');
 const limit=lim==null?CON_EVT_PAGE:+lim,w=[],a=[],eq=(c,v)=>{if(v!=null){w.push(c+'=?');a.push(v);}};
 if(from!=null){w.push('ts>=?');a.push(+from);}if(to!=null){w.push('ts<?');a.push(+to);}
 eq('project',pj);eq('source',src);eq('kind',kind);eq('severity',sev);eq('issue',iss==null?null:+iss);
 if(q!=null){if(/^\d{1,9}$/.test(q)&&+q>0){w.push('issue=?');a.push(+q);}else{w.push("text LIKE ? ESCAPE '\\'");a.push('%'+q.replace(/[\\%_]/g,'\\$&')+'%');}}
 if(cm){w.push('(ts<? OR (ts=? AND id<?))');a.push(+cm[1],+cm[1],cm[2]);}
 /* #6167 the same filters over the stored rows of a push */
 const num=q!=null&&/^\d{1,9}$/.test(q)&&+q>0,word=q!=null&&!num?conEvLow(q):null,is=iss==null?null:+iss,qi=num?+q:null;
 const match=r=>(from==null||r.ts>=+from)&&(to==null||r.ts<+to)&&(pj==null||r.project===pj)&&(src==null||r.source===src)&&(kind==null||r.kind===kind)&&(sev==null||r.severity===sev)&&(is==null||r.issue===is)&&(qi==null||r.issue===qi)&&(word==null||conEvLow(r.text).includes(word))&&(!cm||r.ts<+cm[1]||(r.ts===+cm[1]&&r.id<cm[2]));
 const like=[pj,src,kind,sev].filter(v=>v!=null).map(v=>JSON.stringify(v)).concat([is,qi].filter(v=>v!=null).map(v=>','+v+',"'),word==null?[]:[JSON.stringify(q).slice(1,-1)]);
 return {scan:{match,like,bad:kind==='prob'||(sev!=null&&CON_EVT_BAD.includes(sev)),from:from==null?null:+from},sql:'SELECT id,ts,source,project,kind,event,severity,worker,issue,cid,text,detail,icon FROM events'+(w.length?' WHERE '+w.join(' AND '):'')+' ORDER BY ts DESC,id DESC LIMIT ?',args:[...a,limit+1],limit,
  key:[...sp.entries()].sort((x,y)=>x[0]<y[0]?-1:1).map(([k,v])=>k+'='+encodeURIComponent(v)).join('&')};}
/* the pushed state, checked and cut to the known fields (counts, short issue titles, one governor line); anything else is dropped */
function conStateClean(o){
 const nn=x=>Number.isInteger(x)&&x>=0&&x<=100000,sx=(x,n)=>typeof x==='string'&&x.length<=n;
 if(!o||typeof o!=='object'||Array.isArray(o))return null;
 const p=o.open||{},pr=o.prs||{},out={open:{}};
 for(const k of ['P0','P1','P2','P3','none']){const v=p[k]==null?0:p[k];if(!nn(v))return null;out.open[k]=v;}
 for(const k of ['blocked','human']){const v=o[k]==null?0:o[k];if(!nn(v))return null;out[k]=v;}
 out.prs={};for(const k of ['green','red','wait']){const v=pr[k]==null?0:pr[k];if(!nn(v))return null;out.prs[k]=v;}
 if(o.states!=null){if(typeof o.states!=='object'||Array.isArray(o.states))return null;out.states={};/* #6596 one count per task state (task_state.py); an older push has none */
  for(const k of ['working','waits_for_you','stuck','verifying','merging','blocked','can_start','unsorted','parked']){const v=o.states[k];if(v==null)continue;if(!nn(v))return null;out.states[k]=v;}}
 if(o.deploy!=null){if(typeof o.deploy!=='object'||!Number.isFinite(o.deploy.at)||typeof o.deploy.ok!=='boolean')return null;out.deploy={at:Math.floor(o.deploy.at),ok:o.deploy.ok};}else out.deploy=null;
 if(o.lanes!=null&&!sx(o.lanes,300))return null;out.lanes=o.lanes||null;
 const ts=o.titles==null?[]:o.titles;if(!Array.isArray(ts)||ts.length>8)return null;out.titles=[];
 for(const t of ts){if(!t||!Number.isInteger(t.n)||!sx(t.t,120))return null;out.titles.push({n:t.n,t:t.t});}
 return out;}
/* #880 the 'עכשיו' / 'משימות' json (project 'now', tools/runner/console_now.py): lanes, the governor line, running / blocked / waiting issues, the last deploy, the stop flag and the lane mode.
   Only these fields are kept (counts, scrubbed short titles; no play data can ride along, #786). */
function conNowClean(o){
 const nn=x=>Number.isInteger(x)&&x>=0&&x<=100000,sx=(x,n)=>typeof x==='string'&&x.length<=n;
 if(!o||typeof o!=='object'||Array.isArray(o)||!sx(o.lanes||'',300)||!sx(o.governor||'',300)||!sx(o.mode||'',60)||typeof o.frozen!=='boolean'||!(o.ask_ai==null||typeof o.ask_ai==='boolean'))return null;
 const out={ask_ai:o.ask_ai===true,lanes:o.lanes||'',governor:o.governor||'',mode:o.mode||'',frozen:o.frozen,counts:{},running:[],blocked:[],tasks:[],deploy:null};
 const c=o.counts||{};for(const k of ['running','allowed','needs_you','blocked','waiting','ready']){const v=c[k]==null?null:c[k];if(v!==null&&!nn(v))return null;out.counts[k]=v;}/* #3397: null = unknown (a stale lane line), kept as null, never shown as 0 */
 const list=(a,max,f)=>{if(a==null)return true;if(!Array.isArray(a)||a.length>max)return false;for(const x of a){if(!x||!Number.isInteger(x.n)||!sx(x.t,120)||!f(x))return false;}return true;};
 const pj=x=>x==null||(typeof x==='string'&&x.length<=60);/* #3734 the project of a row: a name (text, at most 60), none when the sender has no registry */
 if(!list(o.running,12,x=>sx(x.step||'',40)&&pj(x.project)&&(x.min==null||nn(x.min))&&(x.waits==null||typeof x.waits==='boolean')&&(x.lane==null||(typeof x.lane==='string'&&/^[\w-]{1,20}$/.test(x.lane)))&&(x.pr==null||(Number.isInteger(x.pr)&&x.pr>=0&&x.pr<=1e7))&&(x.who==null||(typeof x.who==='object'&&!Array.isArray(x.who)&&['p','m','d','e'].every(k=>typeof x.who[k]==='string'&&/^[\w.-]{1,20}$/.test(x.who[k])))))||!list(o.blocked,10,x=>pj(x.project))||!list(o.tasks,30,x=>/^(needs_you|ready|waiting|stuck|verifying|merging|unsorted)$/.test(x.s)&&sx(x.p||'',4)&&sx(x.w||'',100)&&pj(x.project)))return null;
 out.running=(o.running||[]).map(x=>({n:x.n,t:x.t,step:x.step||'',min:x.min==null?null:x.min,lane:x.lane||null,pr:x.pr==null?null:x.pr,project:x.project||'',who:x.who?{p:x.who.p,m:x.who.m,d:x.who.d,e:x.who.e}:null,waits:x.waits===true}));/* #3445 lane and PR of each worker, for the read-only factory API; #5061 who = provider, mode, model, effort of its step (null = no record); #5278 waits = the row uses no worker */
 /* #5061 one row per enabled provider (the panel's rows): name, mode (local / online), week % (null = unknown, never 0), the state word. Optional (an older push has none). */
 if(o.providers!=null){if(!Array.isArray(o.providers)||o.providers.length>6)return null;out.providers=[];
  for(const x of o.providers){if(!x||typeof x!=='object'||!/^[\w-]{1,20}$/.test(x.name||'')||!sx(x.mode||'',20)||!sx(x.state||'',20)||!(x.week==null||(Number.isFinite(x.week)&&x.week>=0&&x.week<=1000)))return null;out.providers.push({name:x.name,mode:x.mode||'',week:x.week==null?null:x.week,state:x.state||''});}}
 out.blocked=(o.blocked||[]).map(x=>({n:x.n,t:x.t,w:typeof x.w==='string'?x.w.slice(0,100):'',project:x.project||''}));
 /* #3397 the six tiles (value + why + source time; an unknown one has value null) and the work breakdown (five parts that sum to the open issues, each with its top reasons): ONE snapshot with the panel. Both optional (an older push has neither). */
 if(o.tiles!=null){if(!Array.isArray(o.tiles)||o.tiles.length>6)return null;out.tiles=[];
  for(const x of o.tiles){if(!x||!/^(needs_you|workers|can_start|done_today|health|week)$/.test(x.key)||!sx(x.why,200)||typeof x.unknown!=='boolean'||!(x.value==null||(Number.isInteger(x.value)&&x.value>=0&&x.value<=1e6)||sx(x.value,20))||!(x.at==null||(Number.isInteger(x.at)&&x.at>=0&&x.at<=4e9)))return null;
   if(x.unknown!==(x.value==null))return null;/* never a number for an unknown tile */
   out.tiles.push({key:x.key,value:x.value==null?null:x.value,why:x.why,unknown:x.unknown,at:x.at==null?null:Math.floor(x.at)});}}
 if(o.work!=null){const w=o.work,P=['working','can_start','waits_for_you','blocked','parked'];if(typeof w!=='object'||Array.isArray(w)||!(w.total==null||nn(w.total))||!w.parts||typeof w.parts!=='object')return null;
  out.work={total:w.total==null?null:w.total,parts:{}};
  for(const k of P.concat(['stuck','verifying','merging','unsorted'].filter(k=>w.parts[k]!=null))){const x=w.parts[k];if(!x||!nn(x.n)||!Array.isArray(x.reasons)||x.reasons.length>5||x.reasons.some(r=>!r||!sx(r.w,100)||!nn(r.n)))return null;out.work.parts[k]={n:x.n,reasons:x.reasons.map(r=>({w:r.w,n:r.n}))};}}
 out.tasks=(o.tasks||[]).map(x=>({n:x.n,t:x.t,s:x.s,p:x.p||'-',w:x.w||'',project:x.project||''}));
 /* #3734 the switcher: the project names (at most 8, text) and, per project, the numbers that add up to the numbers of 'all' (a count, or null = unknown); both optional (an older push has neither) */
 if(o.projects!=null){if(!Array.isArray(o.projects)||o.projects.length>8||!o.projects.every(x=>typeof x==='string'&&x.length>0&&x.length<=60))return null;out.projects=o.projects;}
 if(o.by_project!=null){const b=o.by_project;if(typeof b!=='object'||Array.isArray(b)||Object.keys(b).length>8)return null;out.by_project={};
  for(const k of Object.keys(b)){const x=b[k];if(!k||k.length>60||!x||typeof x!=='object'||Array.isArray(x))return null;const r={};
   for(const f of ['working','can_start','waits_for_you','blocked','parked','stuck','verifying','merging','unsorted','prs','done_today','needs_you','idle']){const v=x[f]==null?null:x[f];if(v!==null&&!nn(v))return null;r[f]=v;}out.by_project[k]=r;}}
 /* #5333 the status table per sub-project: per row the name and six numbers, plus the 'the 7-day count is partial' mark. Optional (an older push has none; null = unknown) */
 if(o.areas!=null){const a=o.areas;if(typeof a!=='object'||!Array.isArray(a.rows)||a.rows.length>12||typeof a.partial!=='boolean')return null;out.areas={rows:[],partial:a.partial};
  for(const x of a.rows){if(!x||!x.name||!sx(x.name,40))return null;const r={name:x.name};for(const k of ['open','working','waits','blocked','done_24h','done_7d']){if(!nn(x[k]))return null;r[k]=x[k];}out.areas.rows.push(r);}}
 /* #3410 the health screen: the fixed checks of #3401 (state word, one sentence, since) and the folded agent alarms (a number only); both optional, null = unknown */
 if(o.health!=null){if(!Array.isArray(o.health)||o.health.length>20)return null;/* #6749 5 fixed rows + at most 15 red factory checks (console_now.py MAX_RED_ROWS) */out.health=[];
  for(const x of o.health){if(!x||!/^[a-z_]{1,20}$/.test(x.key||'')||!/^(ok|failing|unknown)$/.test(x.state)||!sx(x.label,40)||!sx(x.text,200)||!sx(x.since_local,12)||!pj(x.project))return null;out.health.push({key:x.key,label:x.label,state:x.state,text:x.text,since_local:x.since_local,project:x.project||''});}}
 if(o.agent_alarms!=null){if(!nn(o.agent_alarms))return null;out.agent_alarms=o.agent_alarms;}
 /* #3735 the Projects screen: the open PRs (title, one word why, project), the total, the usage numbers with their reset times and age, the credit pace numbers and the owner's topic rows. All optional (an older push has none), null = unknown; an amount is a plain number, never a key or a free text. */
 const num=x=>typeof x==='number'&&Number.isFinite(x)&&Math.abs(x)<=1e7,nl=(x,f)=>x==null||f(x);
 if(o.prs!=null){if(!Array.isArray(o.prs)||o.prs.length>10)return null;out.prs=[];
  for(const x of o.prs){if(!x||!Number.isInteger(x.n)||x.n<0||!sx(x.t||'',120)||!sx(x.w||'',20)||!pj(x.project))return null;out.prs.push({n:x.n,t:x.t||'',w:x.w||'',project:x.project||''});}}
 if(o.open_prs!=null){if(!nn(o.open_prs))return null;out.open_prs=o.open_prs;}
 if(o.gh_at!=null){if(!Number.isInteger(o.gh_at)||o.gh_at<0||o.gh_at>1e11)return null;out.gh_at=o.gh_at;}      /* #3942 when GitHub was read (epoch s) */
 if(o.usage!=null){const u=o.usage;if(typeof u!=='object'||Array.isArray(u)||!nl(u.five_h,num)||!nl(u.week,num)||!nl(u.five_h_reset,x=>sx(x,20))||!nl(u.week_reset,x=>sx(x,20))||!nl(u.age_min,nn))return null;
  out.usage={five_h:u.five_h==null?null:u.five_h,week:u.week==null?null:u.week,five_h_reset:u.five_h_reset||null,week_reset:u.week_reset||null,age_min:u.age_min==null?null:u.age_min};}
 if(o.credit!=null){const c=o.credit;if(typeof c!=='object'||Array.isArray(c)||!sx(c.status,20)||!['left','per_day','need_per_day','days'].every(k=>num(c[k]))||!nl(c.unused,num)||!nl(c.runs_out_days,num)||!sx(c.ends||'',20))return null;
  out.credit={status:c.status,left:c.left,per_day:c.per_day,need_per_day:c.need_per_day,days:c.days,ends:c.ends||'',unused:c.unused==null?null:c.unused,runs_out_days:c.runs_out_days==null?null:c.runs_out_days};}
 if(o.topics!=null){if(!Array.isArray(o.topics)||o.topics.length>8)return null;out.topics=[];
  for(const x of o.topics){if(!x||!sx(x.title||'',40)||!sx(x.status||'',100)||!sx(x.tone||'plain',10)||typeof x.stale!=='boolean'||typeof x.needs_owner!=='boolean')return null;out.topics.push({title:x.title||'',status:x.status||'',tone:x.tone||'plain',stale:x.stale,needs_owner:x.needs_owner});}}
 if(o.deploy!=null){if(typeof o.deploy!=='object'||!Number.isFinite(o.deploy.at)||typeof o.deploy.ok!=='boolean')return null;out.deploy={at:Math.floor(o.deploy.at),ok:o.deploy.ok};}
 return out;}
/* #5709 only the page's own commands with only their own fields; an approval is queued by the chat's answer_card tool, never through this route */
const conCmdOk=o=>Object.keys(o).every(k=>k==='cmd'||k==='arg'||k==='confirm')&&((o.cmd==='mode'&&/^(fast|normal|save)$/.test(o.arg||''))||(/^(freeze|unfreeze|undo)$/.test(o.cmd||'')&&o.arg==null));
/* #2760 the Factory journal view (project 'journal', tools/runner/journal_view.py): the last 24 h of the ONE journal + a next-24-hours forecast in its own key.
   Only these fields are kept; short ids and scrubbed titles, no prompts, no credentials, no play data (#786). The forecast is data of the scheduler, never an event. */
/* #2910 the rule that refused a journal push (a name only, never the payload text): the 400 body says it, so the sender's log names the failing field */
let conJWhy='';function conJW(w){conJWhy=w;return null;}
function conJournalClean(o){conJWhy='';
 const nn=x=>Number.isInteger(x)&&x>=0&&x<=1e12,sx=(x,n,min)=>typeof x==='string'&&x.length>=(min==null?1:min)&&x.length<=n,arr=(x,n)=>Array.isArray(x)&&x.length<=n,ob=x=>x&&typeof x==='object'&&!Array.isArray(x);
 const ST=['ok','stale','unknown'],nul=(x,f)=>x==null||f(x);
 if(!ob(o)||o.v!==1||!nn(o.at)||!ob(o.store)||!ST.includes(o.store.state)||!nul(o.store.newest_age_s,nn)||!nn(o.store.n)||!nn(o.incidents_open))return conJW('top');
 const w=o.workers,l=o.lanes,f=o.forecast;
 if(!ob(w)||!ST.includes(w.state)||!nul(w.age_s,nn)||!nn(w.n)||!ob(l)||!ob(f))return conJW('workers_lanes_forecast');
 const out={v:1,at:o.at,store:{state:o.store.state,newest_age_s:o.store.newest_age_s==null?null:o.store.newest_age_s,n:o.store.n},workers:{state:w.state,age_s:w.age_s==null?null:w.age_s,n:w.n},lanes:{},incidents_open:o.incidents_open,forecast:null};
 for(const k of ['requested','cap','actual']){const x=l[k];if(!ob(x)||!ST.includes(x.state)||!nul(x.v,v=>Number.isFinite(v)&&v>=0&&v<=1e6)||!nul(x.age_s,nn))return conJW('lanes.item');out.lanes[k]={v:x.v==null?null:x.v,state:x.state,age_s:x.age_s==null?null:x.age_s};}
 /* #4264 an older PC may still push `events` / store.routine_from: they are dropped here, the diary table has every event */
 if(!ST.includes(f.state)||!sx(f.source,120)||!nul(f.updated_at,nn)||!arr(f.items,12)||!arr(f.windows,6)||!nul(f.more,nn))return conJW('forecast.head');
 const fc={state:f.state,source:f.source,updated_at:f.updated_at==null?null:f.updated_at,items:[],windows:[],more:f.more||0};
 for(const i of f.items){
  if(!ob(i)||!nn(i.n)||!sx(i.t,80,0)||!sx(i.p,4)||!['running','ready','waiting','blocked','needs_you'].includes(i.st)||!arr(i.blockers,5)||!i.blockers.every(nn)||typeof i.in24!=='boolean'||(i.why!=null&&!sx(i.why,60))||(i.j!=null&&!sx(i.j,60))||(i.eta!=null&&!(ob(i.eta)&&nn(i.eta.lo)&&nn(i.eta.hi))))return conJW('forecast.item');
  const r={n:i.n,t:i.t,p:i.p,st:i.st,blockers:i.blockers,eta:i.eta==null?null:{lo:i.eta.lo,hi:i.eta.hi},in24:i.in24};if(i.why)r.why=i.why;if(i.j)r.j=i.j;fc.items.push(r);}
 for(const x of f.windows){
  if(!ob(x)||!['retro','mode','frozen'].includes(x.what)||!ST.includes(x.state)||!nul(x.at,nn)||!nul(x.until,nn)||(x.name!=null&&!sx(x.name,30)))return conJW('forecast.window');
  const r={what:x.what,state:x.state};if(x.at!==undefined)r.at=x.at;if(x.until!==undefined)r.until=x.until;if(x.name)r.name=x.name;fc.windows.push(r);}
 const n=o.incident;
 if(n!=null){
  if(!ob(n)||!['ok','unknown'].includes(n.state))return conJW('incident.shape');
  if(n.state==='unknown')out.incident={state:'unknown'};
  else{if(!sx(n.cid,64)||!sx(n.kind,40)||!sx(n.owner,40)||!sx(n.source,64)||!nn(n.opened)||!nn(n.resolved)||!sx(n.resolution,60)||!nn(n.open_min)||!nn(n.repeats))return conJW('incident.field');
   out.incident={state:'ok',cid:n.cid,kind:n.kind,owner:n.owner,source:n.source,opened:n.opened,resolved:n.resolved,resolution:n.resolution,open_min:n.open_min,repeats:n.repeats};}}
 /* #2782 cached item info (title, state, labels, last-updated of the issues / PRs the events name): optional (an older push has none); a missing one carries only n and f */
 const it=o.items;
 if(it!=null){
  if(!ob(it)||!nul(it.at,nn)||!arr(it.list,30))return conJW('items.head');
  const li=[];
  for(const i of it.list){
   if(!ob(i)||!(Number.isSafeInteger(i.n)&&i.n>=0)||!['ok','stale','missing'].includes(i.f))return conJW('items.item');
   if(i.f==='missing'){li.push({n:i.n,f:'missing'});continue;}
   if(!['issue','pr'].includes(i.k)||!sx(i.t,80)||!['open','closed','merged'].includes(i.st)||!arr(i.lb,5)||!i.lb.every(x=>sx(x,30))||!nn(i.u)||!nn(i.r))return conJW('items.fields');
   li.push({n:i.n,k:i.k,t:i.t,st:i.st,lb:i.lb,u:i.u,r:i.r,f:i.f});}
  out.items={at:it.at==null?null:it.at,list:li};}
 /* #3402 the sample buckets: 24 h in 15-min buckets (96) and 7 days in hourly buckets (168); a bucket = [most workers, allowed, can start, blocked, merges, problem flag, unknown flag] + (#3407) [most waiting for you, the why word of the last sample] (7 or 9 values), null = no data. Optional (an older push has none). */
 for(const [k,max] of [['day',96],['week',168]]){const a=o[k];if(a==null)continue;
  if(!arr(a,max)||!a.every(b=>Array.isArray(b)&&(b.length===7||b.length===9)&&b.slice(0,5).every(x=>x==null||nn(x))&&(b[5]==null||b[5]===0||b[5]===1)&&(b[6]===0||b[6]===1)&&(b.length===7||((b[7]==null||nn(b[7]))&&(b[8]==null||(typeof b[8]==='string'&&b[8].length<=20))))))return conJW('buckets.'+k);
  out[k]=a.map(b=>b.slice());}
 /* #3564 the gaps the PC was off (the last 7 days): [{from,to,label:'PC off'}], at most 20; the page draws them as one 'PC off' block, not as empty buckets. Optional. */
 if(o.pc_off!=null){if(!arr(o.pc_off,20)||!o.pc_off.every(g=>g&&nn(g.from)&&nn(g.to)&&g.to>=g.from&&g.label==='PC off'))return conJW('pc_off');out.pc_off=o.pc_off.map(g=>({from:g.from,to:g.to,label:'PC off'}));}
 /* #3738 why a quarter has no data (the whole last 7 days): {from, q}, q = one character per 15-min quarter, '-' sampled, '1' PC off, '2' PC up but the sampler silent, '0' unknown. Optional. */
 if(o.nd!=null){if(!ob(o.nd)||!nn(o.nd.from)||typeof o.nd.q!=='string'||o.nd.q.length>672||!/^[-012]*$/.test(o.nd.q))return conJW('nd');out.nd={from:o.nd.from,q:o.nd.q};}
 /* #3738 the timeline of one project: {project:{day:[...96],week:[...168]}}, a bucket = ONE whole number (workers + 100 x merged + 10000 x problem flag) or null = no data. Optional, at most 6 projects. */
 if(o.pj!=null){if(!ob(o.pj)||Object.keys(o.pj).length>6)return conJW('pj');out.pj={};
  for(const [k,v] of Object.entries(o.pj)){if(!sx(k,30)||!ob(v))return conJW('pj.item');const r={};
   for(const [t,max] of [['day',96],['week',168]]){const a=v[t];if(a==null)continue;if(!arr(a,max)||!a.every(x=>x===null||(Number.isInteger(x)&&x>=0&&x<=19999)))return conJW('pj.'+t);r[t]=a.slice();}
   out.pj[k]=r;}}
 out.forecast=fc;return out;}
/* #1726 the system-health card (project 'health', tools/runner/health_act.py build_card): the word, 'N מתוך M תקינים', the red list with its state, self-fixes in 24 h.
   Only these fields are kept (no play data can ride along, #786); at most 200 reds, 10 KB in all (checked before). */
function conHealthClean(o){
 const nn=x=>Number.isInteger(x)&&x>=0&&x<=100000,sx=(x,n)=>typeof x==='string'&&x.length>0&&x.length<=n;
 if(!o||typeof o!=='object'||Array.isArray(o)||!sx(o.word,40)||!sx(o.counts,60)||!['g','y','r','n'].includes(o.overall)||!nn(o.yellow)||!nn(o.fixes_24h))return null;
 const rs=o.reds==null?[]:o.reds;if(!Array.isArray(rs)||rs.length>200)return null;
 const out={word:o.word,overall:o.overall,counts:o.counts,yellow:o.yellow,fixes_24h:o.fixes_24h,reds:[]};
 for(const r of rs){if(!r||!sx(r.id,20)||!sx(r.state,30)||(r.label!=null&&typeof r.label!=='string')||(r.label||'').length>80||!(r.v==null||Number.isFinite(r.v)))return null;out.reds.push({id:r.id,label:r.label||'',v:r.v==null?null:r.v,state:r.state});}
 if(o.more_reds!=null){if(!nn(o.more_reds))return null;out.more_reds=o.more_reds;}
 return out;}
/* #1084 the weekly owner page (project 'weekly', tools/runner/owner_weekly.py): system health, game health, the play-report links, what fixed itself.
   Only these fields are kept (a number or a sentence from play cannot ride along, #786); it is read with the read key only (the console's own key, never public). */
function conWeeklyClean(o){
 const nn=x=>Number.isInteger(x)&&x>=0&&x<=100000,sx=(x,n,min)=>typeof x==='string'&&x.length>=(min==null?1:min)&&x.length<=n,arr=(x,n)=>Array.isArray(x)&&x.length<=n,ob=x=>x&&typeof x==='object'&&!Array.isArray(x),L12=12;
 if(!ob(o)||o.v!==1||!sx(o.week,10)||!/^\d{4}-W\d{2}$/.test(o.week))return null;
 const out={v:1,week:o.week,system:null,game:null,play:{links:[]},fixed:{days:7,count:0,items:[]}};
 if(o.system!=null){const s=o.system;
  if(!ob(s)||!sx(s.word,40)||!['g','y','r','n'].includes(s.overall)||!sx(s.counts==null?'':s.counts,30,0)||!arr(s.reds||[],L12)||!nn(s.more==null?0:s.more))return null;
  out.system={word:s.word,overall:s.overall,counts:s.counts||'',reds:[],more:s.more||0};
  for(const r of s.reds||[]){if(!ob(r)||!sx(r.id,20)||!sx(r.label==null?'':r.label,80,0)||!sx(r.state==null?'':r.state,30,0))return null;out.system.reds.push({id:r.id,label:r.label||'',state:r.state||''});}}
 if(o.game!=null){const g=o.game;
  if(!ob(g)||!sx(g.word,40)||!['g','y','r'].includes(g.overall)||!arr(g.reds||[],L12)||!nn(g.yellow==null?0:g.yellow))return null;
  out.game={word:g.word,overall:g.overall,reds:[],yellow:g.yellow||0};
  for(const r of g.reds||[]){if(!ob(r)||!sx(r.id,20)||!sx(r.label==null?'':r.label,60,0))return null;out.game.reds.push({id:r.id,label:r.label||''});}}
 if(o.play!=null){if(!ob(o.play)||!arr(o.play.links||[],4))return null;
  for(const l of o.play.links||[]){if(!ob(l)||!sx(l.label,60)||!sx(l.url,200)||!/^https:\/\/[^\s<>"']+$/.test(l.url))return null;out.play.links.push({label:l.label,url:l.url});}}
 if(o.fixed!=null){const f=o.fixed;
  if(!ob(f)||!nn(f.days==null?7:f.days)||!nn(f.count==null?0:f.count)||!arr(f.items||[],L12))return null;
  out.fixed={days:f.days==null?7:f.days,count:f.count||0,items:[]};
  for(const i of f.items||[]){if(!ob(i)||!['system','game'].includes(i.src)||!sx(i.id,20)||!sx(i.label==null?'':i.label,80,0)||!nn(i.n))return null;out.fixed.items.push({src:i.src,id:i.id,label:i.label||'',n:i.n});}}
 return out;}
async function conStates(env,project){
 const rows=((await env.DB.prepare('SELECT project,repo,json,at FROM console_state WHERE '+(project?'project=?':"project NOT IN ('now','journal')")+' ORDER BY project LIMIT 100').bind(...(project?[project]:[])).all()).results)||[];
 return rows.map(r=>{let s={};try{s=JSON.parse(r.json);}catch(e){}return {project:r.project,repo:r.repo,at:r.at,state:s};});}
/* ONE pure function (also run by the card, and tested alone): the pushed rows + the chosen project (or none = all) + now (ms) -> what the card draws.
   A card is stale ('ישן: אולי המחשב כבוי') when its push is older than 30 min; the watchdog pushes at least every 10 min while the PC is on. */
function conStatusView(rows,project,now){
 now=now||Date.now();
 const all=(rows||[]).filter(r=>r.project!=='weekly'&&r.project!=='journal').sort((a,b)=>a.project<b.project?-1:a.project>b.project?1:0),names=all.map(r=>r.project);
 const sel=project&&names.indexOf(project)>=0?project:null;
 const ago=m=>m<1?'עכשיו':m===1?'לפני דקה':m<60?'לפני '+m+' דקות':m<120?'לפני שעה':m<1440?'לפני '+Math.floor(m/60)+' שעות':'לפני '+Math.floor(m/1440)+' ימים';
 const cards=(sel?all.filter(r=>r.project===sel):all).map(r=>{
  const s=r.state||{},o=s.open||{},pr=s.prs||{},age=Math.max(0,Math.floor((now-r.at)/6e4)),d=s.deploy||null;
  const n=k=>o[k]||0;
  return {project:r.project,repo:r.repo,at:r.at,age_min:age,ago:ago(age),stale:age>30,
   open:{P0:n('P0'),P1:n('P1'),P2:n('P2'),P3:n('P3'),none:n('none')},total:n('P0')+n('P1')+n('P2')+n('P3')+n('none'),
   blocked:s.blocked||0,human:s.human||0,states:s.states||null,prs:{green:pr.green||0,red:pr.red||0,wait:pr.wait||0},
   deploy:d?{ok:d.ok,at:d.at,ago:ago(Math.max(0,Math.floor((now-d.at*1e3)/6e4)))}:null,lanes:s.lanes||null,titles:s.titles||[],health:typeof s.word==='string'?{word:s.word,overall:s.overall,counts:s.counts||'',yellow:s.yellow||0,fixes_24h:s.fixes_24h||0,reds:s.reds||[],more_reds:s.more_reds||0}:null};});
 return {projects:names,selected:sel,cards,stale:cards.some(c=>c.stale),empty:!all.length};}
/* end conStatusView */
const CON_STATUS_URI='ui://console/status.html';
async function conStatus(env,project,origin){
 const rows=await conSlow(env,origin,'status',()=>conStates(env));
 const v=conStatusView(rows,project,Date.now());
 const text=v.empty?'עוד אין נתונים':v.cards.length+' פרויקטים'+(v.stale?' · ישן: אולי המחשב כבוי':'');
 return {text,sc:{rows,selected:v.selected,now:Date.now()}};}
const CON_STATUS_JS=`
const view=${conStatusView.toString()};
const STN=[['working','רצה'],['waits_for_you','מחכה לך'],['stuck','תקועה'],['verifying','באימות'],['merging','במיזוג'],['blocked','חסומה'],['can_start','מוכנה'],['unsorted','לא מוינה'],['parked','בצד']];/* #6596 the names of GLOSSARY.md, in its order */
let D=null,sel=null,fresh=0;
function hline(c){const h=c.health;
 return '<section class="pc hc '+h.overall+(c.stale?' old':'')+'"><h2><bdi>'+esc(c.project)+'</bdi></h2>'+
  (c.stale?'<p class="warn">ישן: אולי המחשב כבוי</p>':'')+
  '<p class="big">'+esc(h.word)+'</p><p class="cn">'+esc(h.counts)+(h.yellow?' · '+h.yellow+' לתשומת לב':'')+'</p>'+
  (h.reds.length?'<ul class="rd">'+h.reds.map(r=>'<li><bdi>'+esc(r.id)+'</bdi> '+esc(r.label)+' <span class="hs">'+esc(r.state)+'</span></li>').join('')+'</ul>'+(h.more_reds?'<p class="ag">ועוד '+h.more_reds+'</p>':''):'')+
  '<p class="ag">תוקנו לבד ב־24 שעות: '+h.fixes_24h+'</p><p class="ag">עודכן '+esc(c.ago)+'</p></section>';}
function line(c){if(c.health)return hline(c);const o=c.open;
 return '<section class="pc'+(c.stale?' old':'')+'"><h2><bdi>'+esc(c.project)+'</bdi></h2>'+
  (c.stale?'<p class="warn">ישן: אולי המחשב כבוי</p>':'')+
  '<p class="ag">עודכן '+esc(c.ago)+'</p>'+
  '<dl><dt>פתוחות</dt><dd>'+c.total+' · <bdi>P0 '+o.P0+'</bdi> · <bdi>P1 '+o.P1+'</bdi> · <bdi>P2 '+o.P2+'</bdi> · <bdi>P3 '+o.P3+'</bdi></dd>'+
  (c.states?STN.filter(([k])=>c.states[k]>0).map(([k,w])=>'<dt>'+w+'</dt><dd>'+c.states[k]+'</dd>').join(''):'<dt>מחכות לך</dt><dd>'+c.human+'</dd>')+
  '<dt><bdi>PR</bdi> ממתינים</dt><dd>ירוקים '+c.prs.green+' · אדומים '+c.prs.red+' · בבדיקה '+c.prs.wait+'</dd>'+
  '<dt>פריסה אחרונה</dt><dd>'+(c.deploy?(c.deploy.ok?'הצליחה':'נכשלה')+' · '+esc(c.deploy.ago):'אין נתון')+'</dd>'+
  (c.lanes?'<dt>מסלולים</dt><dd>'+esc(c.lanes)+'</dd>':'')+'</dl>'+
  (c.titles.length?'<ul class="it">'+c.titles.map(t=>'<li><bdi>#'+t.n+'</bdi> '+esc(t.t)+'</li>').join('')+'</ul>':'')+'</section>';}
function draw(){if(!D)return;const v=view(D.rows,sel,Date.now());
 $('#t').textContent=v.empty?'עוד אין נתונים':'מה קורה';
 $('#sub').textContent=v.stale?'ישן: אולי המחשב כבוי':'';$('#sub').className=v.stale?'warn':'';
 $('#ch').innerHTML=v.projects.length>1?'<button class="chip'+(sel?'':' on')+'" data-p="">הכול</button>'+v.projects.map(p=>'<button class="chip'+(sel===p?' on':'')+'" data-p="'+esc(p)+'"><bdi>'+esc(p)+'</bdi></button>').join(''):'';
 [].forEach.call(document.querySelectorAll('.chip'),b=>{b.onclick=()=>{sel=b.dataset.p||null;draw();};});
 $('#l').innerHTML=v.cards.map(line).join('');}
async function load(){const r=await call('refresh_status',{}),s=r.result&&!r.result.isError&&r.result.structuredContent;if(s){D=s;if(sel===null&&s.selected&&!picked)sel=s.selected;draw();}else if(!D)$('#t').textContent='לא הצלחתי לטעון';}
let picked=false;
addEventListener('message',e=>{const m=e.data;if(m&&m.jsonrpc==='2.0'&&m.method==='ui/notifications/tool-input'){const a=(m.params&&m.params.arguments)||{};if(typeof a.project==='string'&&a.project){sel=a.project;picked=true;draw();}}});
document.addEventListener('visibilitychange',()=>{if(!document.hidden)load();});
(async()=>{await rpc('ui/initialize',{appInfo:{name:'console-status',version:'1'},appCapabilities:{},protocolVersion:'2025-11-21'});parent.postMessage({jsonrpc:'2.0',method:'ui/notifications/initialized'},'*');
 load();setInterval(()=>{if(!document.hidden)load();},60000);})();`;
const CON_STATUS_CSS=`#sub{margin:-4px 0 12px;color:var(--mut)}.warn{color:#9a6200;font-weight:600;margin:4px 0}#ch{display:flex;flex-wrap:wrap;gap:8px;margin-bottom:12px}.chip{min-height:44px;padding:0 16px;border-radius:22px}.chip.on{font-weight:600}
.pc{background:var(--card);border:1px solid var(--ln);border-radius:14px;padding:12px;margin:8px 0}.pc.old{opacity:.75}.pc h2{margin:0 0 4px;font-size:18px;color:var(--tx)}.ag{margin:0 0 8px;font-size:14px;color:var(--mut)}
dl{display:grid;grid-template-columns:auto 1fr;gap:4px 12px;margin:0}dt{color:var(--mut);font-size:14px}dd{margin:0;overflow-wrap:anywhere}.it{margin:8px 0 0;padding-inline-start:18px;font-size:14px;color:var(--mut)}.hc .big{margin:4px 0;font-size:34px;font-weight:700;line-height:1.2}.hc.g .big{color:var(--ok)}.hc.y .big{color:#9a6200}.hc.r .big{color:var(--bad)}.cn{margin:0 0 8px;font-size:18px}.rd{margin:8px 0;padding-inline-start:18px}.rd li{margin:6px 0;overflow-wrap:anywhere}.hs{font-weight:600;white-space:nowrap}`;
function conStatusHtml(){return '<!doctype html><html lang="he" dir="rtl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>מה קורה</title><style>'+CON_CARD_CSS+CON_STATUS_CSS+'</style></head><body><h1 id="t">מה קורה</h1><p id="sub"></p><div id="ch"></div><div id="l"><p class="none">טוען…</p></div><script>'+(CON_RPC_JS+CON_STATUS_JS).replace(/<\//g,'<\\/')+'</script></body></html>';}
/* ---- MCP tools ---- */
const CON_URI='ui://console/questions.html';
const CON_TOOLS=[
 {name:'show_questions',description:'Show the owner the card of questions that wait for him. Takes no input. Never answer a question for him.',inputSchema:{type:'object',properties:{}},_meta:{ui:{resourceUri:CON_URI,visibility:['model','app']}}},
 {name:'answer_card',description:'The owner approves a card or answers it, in his own words (#4713). ref = a PR number, a card key, or "all" (every merge-OK card, recommended yes). quote = his exact words, required. Same path as the inspector chat: exact option only, quote stored, PR head check. Never use it without his explicit words; permission-rule cards need him to name them.',inputSchema:{type:'object',properties:{ref:{type:'string'},quote:{type:'string'}},required:['ref','quote']},_meta:{ui:{visibility:['model']}}},
 {name:'refresh_questions',description:'App only: the current questions for the card.',inputSchema:{type:'object',properties:{}},_meta:{ui:{resourceUri:CON_URI,visibility:['app']}}},
 {name:'show_topics',description:'Show the owner the table of topics (what is open, what is done, with status and ETA) and the from-to view of what got done. Takes no input. Read-only.',inputSchema:{type:'object',properties:{}},_meta:{ui:{resourceUri:CON_TOPICS_URI,visibility:['model','app']}}},
 {name:'show_status',description:'Show the owner the card "מה קורה": per project what is open (by P-level), how many open tasks are in each state, PRs waiting (green / red), the last deploy and the lanes line. Optional project = the one to start on (default: all projects in one list). Read-only; changes nothing.',inputSchema:{type:'object',properties:{project:{type:'string'}}},_meta:{ui:{resourceUri:CON_STATUS_URI,visibility:['model','app']}}},
 {name:'refresh_status',description:'App only: the current status rows for the card.',inputSchema:{type:'object',properties:{}},_meta:{ui:{resourceUri:CON_STATUS_URI,visibility:['app']}}},
 {name:'refresh_topics',description:'App only: the current topics view for the card.',inputSchema:{type:'object',properties:{}},_meta:{ui:{resourceUri:CON_TOPICS_URI,visibility:['app']}}},
 {name:'answer_question',description:'App only: the owner taps an option on the card.',inputSchema:{type:'object',properties:{repo:{type:'string'},key:{type:'string'},answer:{type:'string'},code:{type:'string'}},required:['repo','key','answer','code']},_meta:{ui:{resourceUri:CON_URI,visibility:['app']}}},
 {name:'decide_answer',description:'App only: the owner taps בטל or אשר on a recorded answer that waits on the card.',inputSchema:{type:'object',properties:{repo:{type:'string'},key:{type:'string'},decision:{type:'string',enum:['undo','approve']},code:{type:'string'}},required:['repo','key','decision','code']},_meta:{ui:{resourceUri:CON_URI,visibility:['app']}}},
 {name:'tap_todo',description:'App only: the owner taps "עשיתי" on a to-do. A to-do with a done check is checked by the watchdog; one without is closed.',inputSchema:{type:'object',properties:{repo:{type:'string'},key:{type:'string'},code:{type:'string'}},required:['repo','key','code']},_meta:{ui:{resourceUri:CON_URI,visibility:['app']}}},
 {name:'propose_task',description:'The owner asks for a new task. Pass his Hebrew text as he wrote it. project = the project name it belongs to, inferred from the text and the chat; when it is unclear ASK him first; omit it to use the last one. Writes a DRAFT only: nothing is sent until he taps "פתח" on the card.',inputSchema:{type:'object',properties:{text_he:{type:'string'},project:{type:'string'}},required:['text_he']},_meta:{ui:{resourceUri:CON_MSG_URI,visibility:['model','app']}}},
 {name:'message_inspector',description:'The owner writes to the inspector. Pass his Hebrew text as he wrote it (project as in propose_task). It is a message, never an answer to a question. Writes a DRAFT only: nothing is sent until he taps "פתח" on the card.',inputSchema:{type:'object',properties:{text_he:{type:'string'},project:{type:'string'}},required:['text_he']},_meta:{ui:{resourceUri:CON_MSG_URI,visibility:['model','app']}}},
 {name:'message_status',description:'App only: one message and its state, for the card.',inputSchema:{type:'object',properties:{id:{type:'integer'}},required:['id']},_meta:{ui:{resourceUri:CON_MSG_URI,visibility:['app']}}},
 {name:'submit_message',description:'App only: the owner taps "פתח" on the card.',inputSchema:{type:'object',properties:{id:{type:'integer'},code:{type:'string'},project:{type:'string'}},required:['id','code']},_meta:{ui:{resourceUri:CON_MSG_URI,visibility:['app']}}},
 {name:'drop_message',description:'App only: the owner taps "תקן" on the card.',inputSchema:{type:'object',properties:{id:{type:'integer'},code:{type:'string'}},required:['id','code']},_meta:{ui:{resourceUri:CON_MSG_URI,visibility:['app']}}}];
const conMcpT=(text,sc,meta,err)=>({content:[{type:'text',text}],...(sc?{structuredContent:sc}:{}),...(meta?{_meta:meta}:{}),isError:!!err});
async function conTool(name,a,env,origin){
 if(!env.DB)return conMcpT('no database',null,null,1);
 if(!CON_CARD_TOOLS.test(name))return conToolRun(name,a,env,origin);
 try{return await conToolRun(name,a,env,origin);}finally{await conBump(env);}}
async function conToolRun(name,a,env,origin){
 if(name==='show_questions'){const v=await conQuestions(env,origin);return conMcpT(v.title,{count:v.count,questions:v.raw,pending:v.pending});}
 if(name==='answer_card'){
  if(!a||typeof a.ref!=='string'||typeof a.quote!=='string'||!a.ref||!a.quote.trim()||a.quote.length>500||a.ref.length>80)return conMcpT('בקשה לא תקינה',{error:'bad request'},null,1);
  const arg=JSON.stringify({ref:a.ref,quote:a.quote,channel:'app'});
  const dup=await env.DB.prepare("SELECT id FROM console_cmds WHERE cmd='approve' AND IFNULL(arg,'')=? AND status='queued'").bind(arg).first();
  if(!dup)await env.DB.prepare("INSERT INTO console_cmds(cmd,arg,confirm,created_at) VALUES('approve',?,0,?)").bind(arg,Date.now()).run();
  return conMcpT('התשובה נשלחה; היא תיכנס לתוקף תוך דקה',{queued:true});}
 if(name==='refresh_questions'){const v=await conQuestions(env,origin);return conMcpT(v.title,{count:v.count,questions:v.raw,pending:v.pending},{code:await conNewOtc(env)});}
 if(name==='show_status'||name==='refresh_status'){const pj=a&&typeof a.project==='string'&&a.project.length<=60?a.project:null;const v=await conStatus(env,pj,origin);return conMcpT(v.text,v.sc);}
 if(name==='show_topics'||name==='refresh_topics'){const v=await conSlow(env,origin,'topics-card',()=>conTopics(env));return conMcpT(v.text,v.sc);}
 if(name==='decide_answer'){
  const fail=(m,meta)=>conMcpT(m,{error:m},meta||null,1);
  if(!a||!conRepo(a.repo)||!conKey(a.key)||(a.decision!=='undo'&&a.decision!=='approve'))return fail('בקשה לא תקינה');
  if(!(await conUseOtc(env,a.code)))return fail('הכרטיס פג תוקף, רענן');
  const meta={code:await conNewOtc(env)};
  const r=await env.DB.prepare("UPDATE pending_answers SET decision=?,decided_at=? WHERE repo=? AND key=? AND state='pending' AND decision IS NULL").bind(a.decision,Date.now(),a.repo,a.key).run();
  if(r&&r.meta&&r.meta.changes===1)return conMcpT('נשמר',{ok:true},meta);
  return fail('התשובה כבר לא ממתינה',meta);}
 if(name==='tap_todo'){
  const fail=m=>conMcpT(m,{error:m},null,1);
  if(!a||!conRepo(a.repo)||!conKey(a.key))return fail('בקשה לא תקינה');
  if(!(await conUseOtc(env,a.code)))return fail('הכרטיס פג תוקף, רענן');
  const t=await conTapTodo(env,a.repo,a.key),meta={code:await conNewOtc(env)};
  if(!t)return conMcpT('הפריט כבר סגור',{error:'הפריט כבר סגור'},meta,1);
  return conMcpT(t.ck?'נבדק':'נשמר',{ok:true,checking:!!t.ck},meta);}
 if(name==='answer_question'){
  const fail=m=>conMcpT(m,{error:m},null,1);
  if(!a||typeof a.repo!=='string'||!conRepo(a.repo)||!conKey(a.key)||!conStr(a.answer,2000))return fail('בקשה לא תקינה');
  if(!(await conUseOtc(env,a.code)))return fail('הכרטיס פג תוקף, רענן');
  const q=await env.DB.prepare('SELECT options,answered_at,answer,via FROM questions WHERE repo=? AND key=?').bind(a.repo,a.key).first();
  if(!q)return conMcpT('אין שאלה כזו',{error:'אין שאלה כזו'},{code:await conNewOtc(env)},1);
  const opts=JSON.parse(q.options||'[]');
  if(opts.length&&opts.indexOf(a.answer)<0)return conMcpT('תשובה לא מהרשימה',{error:'תשובה לא מהרשימה'},{code:await conNewOtc(env)},1);
  const now=Date.now(),r=await env.DB.prepare("UPDATE questions SET answer=?,answered_at=?,via='chat-card' WHERE repo=? AND key=? AND answered_at IS NULL").bind(a.answer,now,a.repo,a.key).run();
  const meta={code:await conNewOtc(env)};
  if(r&&r.meta&&r.meta.changes===1)return conMcpT('נשמר',{ok:true},meta);
  const x=await env.DB.prepare('SELECT via,answered_at FROM questions WHERE repo=? AND key=?').bind(a.repo,a.key).first();
  const m='כבר נענה ('+x.via+', '+new Date(x.answered_at).toISOString()+')';return conMcpT(m,{error:m},meta,1);}
 if(/^(propose_task|message_inspector|message_status|submit_message|drop_message)$/.test(name))return conMsgTool(name,a,env);
 return conMcpT('unknown tool',null,null,1);}
/* ---- OAuth 2.1 (authorization code + PKCE S256, dynamic client registration, refresh) ---- */
const conHtml=(b,s)=>new Response('<!doctype html><html lang="he" dir="rtl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>קונסולה</title><style>body{font:18px system-ui,Arial;background:#fbf8f1;color:#222;margin:0;padding:24px;max-width:420px;margin-inline:auto}button,input{font:inherit;width:100%;padding:14px;border-radius:12px;border:1px solid #ccc;margin-top:12px}button{background:#2d7ff9;color:#fff;border:0}input{text-align:center;letter-spacing:6px}.e{color:#c22}</style></head><body>'+b+'</body></html>',{status:s||200,headers:{'content-type':'text/html; charset=utf-8','cache-control':'no-store','x-frame-options':'DENY','referrer-policy':'same-origin'}});
const conEsc=s=>String(s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
/* #5709 only Claude's own callback (claude.com/docs/connectors/building/authentication, 'Callback URLs'); no other site and no localhost: the connector is used through claude.ai only.
   Asked at registration, at authorize, at every token call and at every /mcp call, so a client stored before this rule gets nothing. */
const CON_REDIRS=['https://claude.ai/api/mcp/auth_callback','https://claude.com/api/mcp/auth_callback'],conRedirOk=x=>CON_REDIRS.includes(x),conClientOk=c=>!!c&&JSON.parse(c.redirects).every(conRedirOk);
async function conB64url(t){const b=await crypto.subtle.digest('SHA-256',new TextEncoder().encode(t));return btoa(String.fromCharCode(...new Uint8Array(b))).replace(/\+/g,'-').replace(/\//g,'_').replace(/=+$/,'');}
function conMeta(u){const o=conOrigin(u);return {
 '/.well-known/oauth-authorization-server':{issuer:o,authorization_endpoint:o+'/oauth/authorize',token_endpoint:o+'/oauth/token',registration_endpoint:o+'/oauth/register',response_types_supported:['code'],grant_types_supported:['authorization_code','refresh_token'],code_challenge_methods_supported:['S256'],token_endpoint_auth_methods_supported:['none']},
 '/.well-known/oauth-protected-resource':{resource:o+'/mcp',authorization_servers:[o],bearer_methods_supported:['header']}};}
async function conTokens(env,client,txn){const now=Date.now(),a=conRand(32),r=conRand(32);
 await env.DB.prepare('DELETE FROM con_tokens WHERE exp<?').bind(now).run();
 for(const [k,t] of [['access',a],['refresh',r]])await env.DB.prepare('INSERT INTO con_tokens(hash,kind,client,exp,txn) VALUES(?,?,?,?,?)').bind(await conH(env,k,t),k,client,now+CON_TOKEN_MS,txn).run();
 return {access_token:a,token_type:'Bearer',expires_in:CON_TOKEN_MS/1000,refresh_token:r};}
const conOff=env=>J({error:'console is off',missing:[!env.DB&&'DB',!env.CONSOLE_SIGN_KEY&&'CONSOLE_SIGN_KEY'].filter(Boolean)},503);
async function conOauth(req,env,u){
 const p=u.pathname,post=req.method==='POST',o=conOrigin(u);
 if(!env.DB||!env.CONSOLE_SIGN_KEY)return conOff(env);/* #3586: off = no registration advertised, a readable 503 everywhere */
 const wk=conMeta(u);const pn=p.replace(/\/mcp$/,'');
 if(wk[pn])return J(wk[pn]);
 await conaInit(env);const now=Date.now();
 const oerr=(e,s)=>J({error:e},s||400);
 if(p==='/oauth/register'){if(!post)return J({error:'method'},405);
  let b;try{b=JSON.parse(await req.text());}catch(e){return oerr('invalid_client_metadata');}
  const rs=b&&Array.isArray(b.redirect_uris)?b.redirect_uris:[];if(!rs.length||rs.length>5||!rs.every(conRedirOk))return oerr('invalid_redirect_uri');
  /* #5709 full: the oldest client with no live token makes room (a chat that was never approved, or whose tokens ran out); 429 only when every one is in use */
  if((await env.DB.prepare('SELECT COUNT(*) AS n FROM con_clients').first()).n>=CON_CLIENTS){
   const d=await env.DB.prepare('DELETE FROM con_clients WHERE id=(SELECT id FROM con_clients WHERE id NOT IN (SELECT client FROM con_tokens WHERE exp>? AND client IS NOT NULL) ORDER BY at LIMIT 1)').bind(now).run();
   if(!(d&&d.meta&&d.meta.changes===1))return oerr('too many clients',429);}
  const id=conRand(16);await env.DB.prepare('INSERT INTO con_clients(id,redirects,at) VALUES(?,?,?)').bind(id,JSON.stringify(rs),now).run();
  return J({client_id:id,redirect_uris:rs,token_endpoint_auth_method:'none',grant_types:['authorization_code','refresh_token'],response_types:['code']},201);}
 if(p==='/oauth/authorize'){
  if(req.method==='GET'){const q=u.searchParams;
   const c=await env.DB.prepare('SELECT redirects FROM con_clients WHERE id=?').bind(q.get('client_id')||'').first();
   const ru=q.get('redirect_uri')||'';
   if(!c||!conRedirOk(ru)||JSON.parse(c.redirects).indexOf(ru)<0)return conHtml('<p class="e">בקשה לא תקינה</p>',400);
   if(q.get('response_type')!=='code'||q.get('code_challenge_method')!=='S256'||!/^[\w-]{43,128}$/.test(q.get('code_challenge')||''))return conHtml('<p class="e">בקשה לא תקינה</p>',400);
   const id=conRand(16);await env.DB.prepare('DELETE FROM con_txn WHERE at<?').bind(now-36e5).run();
   await env.DB.prepare('INSERT INTO con_txn(id,client,redirect,challenge,state,at) VALUES(?,?,?,?,?,?)').bind(id,q.get('client_id'),ru,q.get('code_challenge'),q.get('state')||'',now).run();
   /* #3786 the Google session approves. The approve button is a same-origin POST: the Strict session cookie is not sent on this cross-site GET.
      #5709 the page says who gets the access (the callback's host) and that an approval he did not start is not his */
   return conHtml('<h1>קונסולה</h1><p>Claude מבקש להתחבר לקונסולה. מי שמחובר רואה את השאלות שמחכות לך ויכול לענות עליהן בשמך.</p><p>החיבור יעבור אל: <b><bdi>'+conEsc(new URL(ru).hostname)+'</bdi></b></p><p class="e">לאשר רק אם התחלת עכשיו את החיבור בעצמך, מתוך Claude. הגעת לכאן מקישור? לסגור את הדף.</p><form method="post" action="/oauth/authorize"><input type="hidden" name="txn" value="'+id+'"><input type="hidden" name="step" value="approve"><button>אישור חיבור (כניסה עם Google)</button></form>');}
  if(!post)return J({error:'method'},405);
  const f=new URLSearchParams(await req.text()),txn=f.get('txn')||'';
  const t=await env.DB.prepare('SELECT * FROM con_txn WHERE id=? AND used=0 AND at>?').bind(txn,now-36e5).first();
  if(!t||!conRedirOk(t.redirect))return conHtml('<p class="e">הבקשה פגה, התחל שוב מהצ׳אט</p>',400);
  if(f.get('step')==='approve'){
   if(!(await conAuthS(req,env,null)))return conHtml('<p class="e">צריך להיכנס קודם עם Google</p><p><a href="/api/console/auth/start">כניסה עם Google</a>, ואז לחזור לצ׳אט ולנסות שוב.</p>',403);
   const w=await env.DB.prepare('UPDATE con_txn SET used=1 WHERE id=? AND used=0').bind(txn).run();if(!(w&&w.meta&&w.meta.changes===1))return conHtml('<p class="e">הבקשה כבר נוצלה</p>',400);
   const ac=conRand(24);await env.DB.prepare('INSERT INTO con_tokens(hash,kind,client,exp,txn) VALUES(?,?,?,?,?)').bind(await conH(env,'authcode',ac),'authcode',t.client,now+6e4,txn).run();
   const ru=new URL(t.redirect);ru.searchParams.set('code',ac);if(t.state)ru.searchParams.set('state',t.state);
   return new Response(null,{status:302,headers:{location:ru.toString(),'cache-control':'no-store'}});}
  return conHtml('<p class="e">בקשה לא תקינה</p>',400);}
 if(p==='/oauth/token'){if(!post)return J({error:'method'},405);
  const f=new URLSearchParams(await req.text()),gt=f.get('grant_type');
  if(gt==='authorization_code'){
   const h=await conH(env,'authcode',f.get('code')||''),row=await env.DB.prepare("SELECT * FROM con_tokens WHERE hash=? AND kind='authcode' AND exp>?").bind(h,now).first();
   const del=await env.DB.prepare('DELETE FROM con_tokens WHERE hash=?').bind(h).run();/* single use */
   if(!row||!(del&&del.meta&&del.meta.changes===1)||row.client!==f.get('client_id'))return oerr('invalid_grant');
   const t=await env.DB.prepare('SELECT challenge,redirect FROM con_txn WHERE id=?').bind(row.txn).first();
   if(!t||!conRedirOk(t.redirect)||(await conB64url(f.get('code_verifier')||''))!==t.challenge||f.get('redirect_uri')!==t.redirect)return oerr('invalid_grant');
   return J(await conTokens(env,row.client,row.txn));}
  if(gt==='refresh_token'){
   const h=await conH(env,'refresh',f.get('refresh_token')||''),row=await env.DB.prepare("SELECT * FROM con_tokens WHERE hash=? AND kind='refresh' AND exp>?").bind(h,now).first();
   if(!row||row.client!==f.get('client_id'))return oerr('invalid_grant');
   if(!conClientOk(await env.DB.prepare('SELECT redirects FROM con_clients WHERE id=?').bind(row.client).first()))return oerr('invalid_grant');
   await env.DB.prepare('DELETE FROM con_tokens WHERE hash=?').bind(h).run();return J(await conTokens(env,row.client,row.txn));}
  return oerr('unsupported_grant_type');}
 return J({error:'not found'},404);}
/* ---- /mcp: streamable HTTP, POST JSON-RPC ---- */
const conRpcR=(id,result)=>J({jsonrpc:'2.0',id:id==null?null:id,result});
const conRpcE=(id,code,message)=>J({jsonrpc:'2.0',id:id==null?null:id,error:{code,message}});
async function conAuthed(req,env){const m=/^Bearer\s+(\S+)$/i.exec(req.headers.get('authorization')||'');if(!m||!env.DB||!env.CONSOLE_SIGN_KEY)return false;await conaInit(env);
 return conClientOk(await env.DB.prepare("SELECT c.redirects FROM con_tokens t JOIN con_clients c ON c.id=t.client WHERE t.hash=? AND t.kind='access' AND t.exp>?").bind(await conH(env,'access',m[1]),Date.now()).first());}
async function conMcp(req,env,u){
 if(!env.DB||!env.CONSOLE_SIGN_KEY)return conOff(env);
 if(!(await conAuthed(req,env)))return new Response(JSON.stringify({error:'unauthorized'}),{status:401,headers:{...JH,'www-authenticate':'Bearer resource_metadata="'+conOrigin(u)+'/.well-known/oauth-protected-resource"'}});
 if(req.method!=='POST')return J({error:'method'},405);
 let b;try{b=JSON.parse(await req.text());}catch(e){return conRpcE(null,-32700,'parse error');}
 if(!b||typeof b!=='object'||Array.isArray(b)||b.jsonrpc!=='2.0'||typeof b.method!=='string')return conRpcE(null,-32600,'invalid request');
 if(b.id===undefined)return new Response(null,{status:202});/* notification */
 const id=b.id,m=b.method;
 if(m==='initialize')return conRpcR(id,{protocolVersion:'2025-06-18',capabilities:{tools:{},resources:{}},serverInfo:{name:'oren-console',version:'1'}});
 if(m==='ping')return conRpcR(id,{});
 if(m==='tools/list')return conRpcR(id,{tools:CON_TOOLS});
 if(m==='resources/list')return conRpcR(id,{resources:[{uri:CON_URI,name:'questions',mimeType:'text/html;profile=mcp-app'},{uri:CON_MSG_URI,name:'message',mimeType:'text/html;profile=mcp-app'},{uri:CON_TOPICS_URI,name:'topics',mimeType:'text/html;profile=mcp-app'},{uri:CON_STATUS_URI,name:'status',mimeType:'text/html;profile=mcp-app'}]});
 if(m==='resources/read'){const uri=b.params&&b.params.uri;if(uri!==CON_URI&&uri!==CON_MSG_URI&&uri!==CON_TOPICS_URI&&uri!==CON_STATUS_URI)return conRpcE(id,-32002,'resource not found');
  const code=await conNewOtc(env);
  return conRpcR(id,{contents:[{uri,mimeType:'text/html;profile=mcp-app',text:uri===CON_URI?conCardHtml(code,conOrigin(u)):uri===CON_TOPICS_URI?conTopicsHtml():uri===CON_STATUS_URI?conStatusHtml():conMsgHtml(code),_meta:{ui:{prefersBorder:false}}}]});}
 if(m==='tools/call'){const n=b.params&&b.params.name;if(!CON_TOOLS.some(t=>t.name===n))return conRpcE(id,-32602,'unknown tool');
  return conRpcR(id,await conTool(n,b.params.arguments||{},env,u.origin));}
 return conRpcE(id,-32601,'method not found');}
async function consoleMcp(req,env,u){const p=u.pathname;if(p==='/mcp')return conMcp(req,env,u);return conOauth(req,env,u);}
/* #873 the console page (tools/console/console_page.html): ONE html file; it holds no data, the read key (kept in the browser) opens /api/console/questions.
   It uses the same pure sort/collapse function as the Claude card (#885), pasted in at serve time. */
/*CONSOLE_PAGE*/
const CON_MAN=JSON.stringify({name:'מחכה לך',short_name:'מחכה לך',lang:'he',dir:'rtl',start_url:'/console',scope:'/console',display:'standalone',background_color:'#fbf8f1',theme_color:'#fbf8f1',icons:[{src:'/icon-192.png',sizes:'192x192',type:'image/png'},{src:'/icon-512.png',sizes:'512x512',type:'image/png',purpose:'any maskable'}]});
function conPage(p){if(p==='/console.webmanifest')return new Response(CON_MAN,{headers:{'content-type':'application/manifest+json'}});
 return new Response(CON_PAGE.replace('/*SORT*/',()=>'('+conSortCollapse.toString()+')').replace('/*FACTS*/',()=>'('+conCardFacts.toString()+')').replace('/*TODOQ*/',()=>'('+conTodoQ.toString()+')'),{headers:{'content-type':'text/html; charset=utf-8','cache-control':'no-cache','x-content-type-options':'nosniff','referrer-policy':'no-referrer'}});}
