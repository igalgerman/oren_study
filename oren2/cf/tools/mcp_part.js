/* #674 MCP server (POST /api/mcp, JSON-RPC over HTTP, "Streamable HTTP" without streaming) so Claude / ChatGPT can analyze the kid's day.
   PRIVATE: every call (also GET) needs `Authorization: Bearer <MCP_TOKEN>` (Pages secret; no secret = the server is off, 401). Not the DIAG_KEY / LOG_READ_KEY.
   Revoke = set a new MCP_TOKEN secret (and redeploy): the old one is dead at once. The token is never accepted in a URL.
   Read tools: get_day_summary, get_play_log, get_progress (only whitelisted fields of the save: never the parent password, the family id or any key).
   Write tools = only what the parent panel can already do: send_message, send_reminder (set.rem), change_plan (set.pc command, same format as the panel),
   pause_today / resume_today (set.lim.today; resume restores the previous value, #2330). No delete tool. Each write is appended to set.mcpLog (newest 30; shown in the parent panel under the reminder tab).
   #2799 TEST profile (header x-test-profile: test): on the TEST save only, no one-time code; first only pause_today / resume_today, widened by #2806 (below); every other tool (reads too) and any other header value is refused;
   revoke = set the Pages variable MCP_TEST_OFF=1 and redeploy (owner script tools/owner_scripts/2799_mcp_test_access.py): both are then refused. Every TEST call, refused ones too, is one dot_audit row (route test:<tool>|test:other|test:profile, never params).
   #2806 the general route: on the TEST profile the Dot may also run every reversible catalog action with NO code: change_plan (drop/off/know only: the ops with an exact device undo), next_by_topic, skip_now, grant_time,
   and undo_action (exact undo by receipt id). send_message / send_reminder there only SHOW the exact text ({state:'needs_yes',shown}) until the call carries confirm:'yes' (the owner's yes to the shown text; still no code).
   #2840 pause_timed (1-240 min): like pause_today plus set.lim.resume_at (ms); the kid's device puts the earlier limit back at that time by itself (core.html paResume) and bumps setT.
   next_by_topic / skip_now / grant_time / pause_timed / undo_action exist ONLY on the TEST profile (refused on the family route and not in its tools/list). Same switch MCP_TEST_OFF, same audit rows.
   Limits per token: MCP_RATE calls/minute (60), MCP_WRITES writes/hour (60); counters live in the worker instance. */
const MCP_FAM='a0a0a0a0a0a0a0a0a0a0a0a0a0a0a0a0',MCP_TEST_FAM='7e577e577e577e577e577e577e577e57',MCP_MAXMSG=120,MCP_PLAN=['drop','add','up','down','off','know','reset','new'],MCP_REM=['water','toilet','eat'],MCP_TOPICS=['math','readg','explore','create','calm'],MCP_TEST_PLAN=['drop','off','know'],MCP_TEST_ONLY=['next_by_topic','skip_now','grant_time','pause_timed','undo_action'],MCP_TEST_TOOLS=['pause_today','pause_timed','resume_today','change_plan','send_message','send_reminder',...MCP_TEST_ONLY];
const mcpCnt=new Map();
function mcpHit(k,lim){const now=Date.now();for(const [a,v] of mcpCnt)if(v.e<now)mcpCnt.delete(a);const v=mcpCnt.get(k)||{n:0,e:0};if(!v.e)v.e=now+(k.startsWith('w')?36e5:6e4);v.n++;mcpCnt.set(k,v);return v.n<=lim;}
const mcpR=(id,result)=>J({jsonrpc:'2.0',id:id==null?null:id,result});
const mcpE=(id,code,message)=>J({jsonrpc:'2.0',id:id==null?null:id,error:{code,message}});
const mcpT=(o,err)=>({content:[{type:'text',text:typeof o==='string'?o:JSON.stringify(o)}],isError:!!err});
/* #2397 the tool list is the typed catalog (oren2/parent_actions.json, one source with the parent panel): make_worker.py fills the token */
const MCP_TOOLS=/*PA_TOOLS*/[];
async function mcpAuth(req,env){const m=/^Bearer\s+(\S+)$/i.exec(req.headers.get('authorization')||'');const t=env.MCP_TOKEN;
 if(!m||typeof t!=='string'||t.length<20)return null;const a=await sha(m[1]);return a===(await sha(t))?a:null;}
async function mcpTz(env){try{const r=await env.DB.prepare('SELECT tz FROM evlog ORDER BY id DESC LIMIT 1').first();return r?+r.tz||0:0;}catch(e){return 0;}}
const mcpDay=s=>typeof s==='string'&&/^\d{4}-\d\d-\d\d$/.test(s)&&!isNaN(Date.parse(s+'T00:00:00Z'))&&new Date(s+'T00:00:00Z').toISOString().slice(0,10)===s;
/* #6121 a day the log cannot know (not come yet, or past the EVKEEP kept days) is an error, never an empty day */
const mcpDayErr=(day,now,tz)=>!mcpDay(day)?'day must be YYYY-MM-DD':day>evDay(now,tz)?'day is in the future':day<evDay(now-EVKEEP*864e5,tz)?'day is too old: the play log is kept for '+EVKEEP+' days':'';
/* #2619 the TEST profile: header x-test-profile: test sends every call to ONE separate save (MCP_TEST_FAM); it never reads or writes the family save and never reads the play log */
/* s = the save (null: none yet), cur = its stored text and enf = the switch, both for famSwap (#6120) */
async function mcpLoad(env,fid=MCP_FAM){const enf=await famEnforced(env),cur=await famRead(env,enf,fid);let o=null;try{o=JSON.parse(cur);}catch(e){}return {s:o&&typeof o==='object'&&o.v===4?o:null,cur,enf};}
async function mcpLogRows(env,n){await evInit(env);return ((await env.DB.prepare('SELECT sid,at,tz,ev FROM evlog ORDER BY id DESC LIMIT ?').bind(n).all()).results)||[];}
async function mcpRead(name,a,env,fid=MCP_FAM){const now=Date.now();
 if(fid!==MCP_FAM&&(name==='get_day_summary'||name==='get_play_log'))return mcpT('not available on the test profile',1);
 if(!env.DB&&name!=='get_progress')return mcpT('no database',1);
 if(name==='get_day_summary'){await evInit(env);const tz=await mcpTz(env),day=a.day==null?evDay(now,tz):a.day;const bad=mcpDayErr(day,now,tz);if(bad)return mcpT(bad,1);
  const days=Math.ceil((now-Date.parse(day+'T00:00:00Z'))/864e5)+2,rows=await evDayRows(env,'sid,at,tz,ev',day);
  const D=(evSummary(rows,days,now)||[]).find(x=>x.day===day)||{day,min:0,sessions:0,questions:0,right:0,wrong:0,missions:{}};return mcpT(D);}
 if(name==='get_play_log'){const lim=Math.max(1,Math.min(200,Math.round(+a.limit||50)));
  if(a.day!=null){await evInit(env);const bad=mcpDayErr(a.day,now,await mcpTz(env));if(bad)return mcpT(bad,1);const E=[];
   for(const r of await evDayRows(env,'sid,at,tz,ev',a.day)){let L=[];try{L=JSON.parse(r.ev)||[];}catch(e){}for(const e of L){const t=+e.t||r.at;if(evDay(t,+r.tz||0)===a.day)E.push(Object.assign({},e,{t,sid:e.osid||r.sid}));}}
   return mcpT({events:E.reverse().sort((x,y)=>y.t-x.t).slice(0,lim)});}
  const rows=await mcpLogRows(env,60),out=[];
  for(const r of rows){let L=[];try{L=JSON.parse(r.ev)||[];}catch(e){}
   for(let j=L.length-1;j>=0&&out.length<lim;j--){const t=+L[j].t||r.at;out.push(Object.assign({},L[j],{t,sid:L[j].osid||r.sid}));}
   if(out.length>=lim)break;}return mcpT({events:out});}
 if(name==='get_progress'){const {s}=await mcpLoad(env,fid);if(!s)return mcpT('no save yet',1);const days=Object.keys(s.time||{}).sort().slice(-14),min={};days.forEach(d=>{min[d]=Math.round((+s.time[d]||0)/60);});
  const k=(s.lrn&&s.lrn.k)||{},lv={};Object.keys(k).slice(0,200).forEach(x=>{if(k[x]&&typeof k[x]==='object')lv[x]=k[x].l||1;});
  const st={};Object.keys(s.s||{}).slice(0,400).forEach(x=>{if(typeof s.s[x]==='number')st[x]=s.s[x];});
  return mcpT({gems:+s.gems||0,stars:st,minutes:min,levels:lv});}
 return null;}
/* writes: read the family save, change ONE field of set, bump setT (the devices take newer settings), log it, write it back.
   #6120 written only if the save is still the one that was read (famSwap); else the change is made again on the newer save, at most MCP_TRIES times */
/* #2619/#2806 receipt 'sent' (the device later adds seen, applied; core.html paRcpt) + the exact prior value an undo puts back (set.mcpUndo, never in the receipt) */
function mcpRcpt(set,name,now,extra,prior){const rid=now.toString(36)+Math.random().toString(36).slice(2,6),rc=set.rcpt=(set.rcpt&&typeof set.rcpt==='object')?set.rcpt:{};
 rc[rid]=Object.assign({id:rid,a:name,s:'sent',t:now},extra||{});Object.keys(rc).sort((x,y)=>rc[x].t-rc[y].t).slice(0,-20).forEach(k=>delete rc[k]);
 if(prior!==undefined){const u=set.mcpUndo=(set.mcpUndo&&typeof set.mcpUndo==='object')?set.mcpUndo:{};u[rid]={v:prior};Object.keys(u).sort((x,y)=>(rc[x]?rc[x].t:0)-(rc[y]?rc[y].t:0)).slice(0,-20).forEach(k=>delete u[k]);}return rid;}
const mcpPc=(set,c)=>{const day=c.d;set.pc=[...(Array.isArray(set.pc)?set.pc:[]).filter(x=>x&&x.d===day),c].slice(-40);};
const MCP_TRIES=5;
async function mcpWrite(name,a,env,tokH,fid=MCP_FAM){if(!mcpHit('w'+tokH,+env.MCP_WRITES||60))return mcpT('write limit reached (per hour); try later',1);
 for(let i=0;i<MCP_TRIES;i++){const r=await mcpEdit(name,a,env,fid);if(r!==false)return r;}return mcpT('not sent: the save kept changing; try again',1);}
/* one try: the tool's answer, or false = the save changed meanwhile and nothing was written */
async function mcpEdit(name,a,env,fid){const {s,cur,enf}=await mcpLoad(env,fid);if(!s)return mcpT('no save yet',1);const now=Date.now(),set=s.set=(s.set&&typeof s.set==='object')?s.set:{};let note='',rcptId=null;
 if(name==='send_message'){const x=typeof a.text==='string'?a.text.trim():'';if(!x||x.length>MCP_MAXMSG)return mcpT('text must be 1-'+MCP_MAXMSG+' characters',1);
  if(fid===MCP_TEST_FAM&&a.confirm!=='yes')return mcpT({state:'needs_yes',shown:x});/* #2806 nothing is written until the owner said yes to this exact text */
  set.rem={k:'msg',x,at:now,t:now,to:'kid',by:'ai'};note=x;if(fid===MCP_TEST_FAM)rcptId=mcpRcpt(set,name,now,{r:now});}
 else if(name==='send_reminder'){const m=a.in_minutes==null?0:+a.in_minutes;if(!MCP_REM.includes(a.kind)||!(m>=0&&m<=60)||m!==Math.floor(m))return mcpT('kind water|toilet|eat, in_minutes 0-60',1);
  if(fid===MCP_TEST_FAM&&a.confirm!=='yes')return mcpT({state:'needs_yes',shown:a.kind+' +'+m});
  set.rem={k:a.kind,at:now+m*6e4,t:now,to:'kid',by:'ai'};note=a.kind+' +'+m;if(fid===MCP_TEST_FAM)rcptId=mcpRcpt(set,name,now,{r:now});}
 else if(name==='change_plan'){const op=a.op,need=op!=='reset'&&op!=='new';if(!MCP_PLAN.includes(op))return mcpT('op must be one of '+MCP_PLAN.join(),1);
  if(need&&!(typeof a.mission==='string'&&/^[\w:.-]{1,40}$/.test(a.mission)))return mcpT('mission id needed for '+op,1);
  if(fid===MCP_TEST_FAM&&!MCP_TEST_PLAN.includes(op))return mcpT('on the test profile op must be one of '+MCP_TEST_PLAN.join()+' (the ops with an exact undo)',1);
  const day=evDay(now,await mcpTz(env)),c={i:now.toString(36)+Math.random().toString(36).slice(2,6),k:op,d:day,t:now,to:'kid',by:'ai'};if(need)c.a=a.mission;
  mcpPc(set,c);note=op+(need?' '+a.mission:'');if(fid===MCP_TEST_FAM)rcptId=mcpRcpt(set,name,now,{c:c.i});}
 else if(name==='next_by_topic'||name==='skip_now'){const day=evDay(now,await mcpTz(env)),c={i:now.toString(36)+Math.random().toString(36).slice(2,6),d:day,t:now,to:'kid',by:'ai'};
  if(name==='next_by_topic'){if(!MCP_TOPICS.includes(a.topic))return mcpT('topic must be one of '+MCP_TOPICS.join(),1);c.k='topic';c.a=a.topic;}else c.k='now';
  mcpPc(set,c);note=name+(c.a?' '+c.a:'');rcptId=mcpRcpt(set,name,now,{c:c.i});}
 else if(name==='grant_time'){const m=a.minutes,day=evDay(now,await mcpTz(env)),l=set.lim=(set.lim&&typeof set.lim==='object')?set.lim:{daily:0,bed:0,today:null};
  if(!Number.isInteger(m)||m<1||m>60)return mcpT('minutes must be a whole number 1-60',1);
  const t=l.today,played=Math.floor((+((s.time||{})[day])||0)/60),base=Math.max(played,t&&t.d===day&&+t.min||0),prior=t===undefined?null:t;
  l.today={d:day,min:base+m,add:m,u:base,at:now};note='+'+m;rcptId=mcpRcpt(set,name,now,{g:now},prior);}
 else if(name==='undo_action'){/* #2806 exact undo of ONE earlier reversible action by its receipt id: puts back what was there; messages / reminders / reads cannot be undone */
  const id=typeof a.id==='string'?a.id:'',rc=set.rcpt&&typeof set.rcpt==='object'?set.rcpt:{},r=rc[id];if(!r||!/^[\w.:-]{1,40}$/.test(id))return mcpT('no such receipt',1);
  if(r.un)return mcpT('already undone',1);if(r.s==='sent')return mcpT('not applied yet: the device has not taken it',1);if(r.s==='failed')return mcpT('nothing to undo: it did not happen on the device',1);
  const day=evDay(now,await mcpTz(env)),l=set.lim=(set.lim&&typeof set.lim==='object')?set.lim:{daily:0,bed:0,today:null};let ex={u:id};
  if(r.a==='pause_today'||r.a==='pause_timed'){const pv=set.mcpPrev&&typeof set.mcpPrev==='object'&&set.mcpPrev.d===day?set.mcpPrev:null;if(!pv)return mcpT('nothing to undo: the pause is no longer open',1);l.today=pv.v;delete set.mcpPrev;delete l.resume_at;ex.k='pause';}
  else if(r.a==='grant_time'){const u=set.mcpUndo&&set.mcpUndo[id];if(!u)return mcpT('nothing to put back',1);l.today=u.v;delete set.mcpUndo[id];ex.k='lim';ex.g=r.g;}
  else if(r.a==='change_plan'||r.a==='next_by_topic'||r.a==='skip_now'){const c={i:now.toString(36)+Math.random().toString(36).slice(2,6),k:'undo',a:r.c,d:day,t:now,to:'kid',by:'ai'};mcpPc(set,c);ex.k='pc';ex.c=r.c;ex.cu=c.i;}
  else return mcpT('this action cannot be undone',1);
  r.un=now;note='undo '+r.a;rcptId=mcpRcpt(set,name,now,ex);}
 else if(name==='pause_timed'){const m=a.minutes,day=evDay(now,await mcpTz(env)),l=set.lim=(set.lim&&typeof set.lim==='object')?set.lim:{daily:0,bed:0,today:null};
  if(!Number.isInteger(m)||m<1||m>240)return mcpT('minutes must be a whole number 1-240',1);
  /* #2840 the earlier limit is kept ONCE in set.mcpPrev (like pause_today: a second pause keeps the value from before the first); resume_at is when the device puts it back */
  const pv=set.mcpPrev&&typeof set.mcpPrev==='object'&&set.mcpPrev.d===day?set.mcpPrev:null;
  if(!pv)set.mcpPrev={d:day,v:l.today===undefined?null:l.today};l.today={d:day,min:Math.floor((+((s.time||{})[day])||0)/60)};l.resume_at=now+m*6e4;note=m+' min';rcptId=mcpRcpt(set,name,now,{ra:l.resume_at});}
 else if(name==='pause_today'||name==='resume_today'){const day=evDay(now,await mcpTz(env)),l=set.lim=(set.lim&&typeof set.lim==='object')?set.lim:{daily:0,bed:0,today:null};
  /* #2330 resume puts back the EXACT value that was there before the first pause of today (kept in set.mcpPrev), once; no pause of today to undo = an error, nothing changes */
  const pv=set.mcpPrev&&typeof set.mcpPrev==='object'&&set.mcpPrev.d===day?set.mcpPrev:null;
  if(name==='pause_today'){if(!pv)set.mcpPrev={d:day,v:l.today===undefined?null:l.today};l.today={d:day,min:Math.floor((+((s.time||{})[day])||0)/60)};delete l.resume_at;}
  else{if(!pv)return mcpT('nothing to resume: no pause_today of today to undo',1);l.today=pv.v;delete set.mcpPrev;delete l.resume_at;}
  /* #2619 receipt, step 1 of 3: 'sent' (the device later adds seen, applied; core.html paRcpt). The parent sees id and state only */
  const rid=now.toString(36)+Math.random().toString(36).slice(2,6),rc=set.rcpt=(set.rcpt&&typeof set.rcpt==='object')?set.rcpt:{};rc[rid]={id:rid,a:name,s:'sent',t:now};Object.keys(rc).sort((x,y)=>rc[x].t-rc[y].t).slice(0,-20).forEach(k=>delete rc[k]);rcptId=rid;}
 else return null;
 set.mcpLog=[...(Array.isArray(set.mcpLog)?set.mcpLog:[]),{t:now,tool:name,x:note.slice(0,120)}].slice(-30);
 s.setT=Math.max(now,(+s.setT||0)+1);if(!(await famSwap(env,cur,JSON.stringify(s),enf,fid)))return false;return mcpT(rcptId?{ok:true,id:rcptId,state:'sent'}:{ok:true});}
async function mcp(req,env){const tokH=await mcpAuth(req,env);
 if(!tokH)return new Response('{"error":"unauthorized"}',{status:401,headers:Object.assign({'www-authenticate':'Bearer'},JH)});
 if(req.method!=='POST')return J({error:'method'},405);
 if(!mcpHit('r'+tokH,+env.MCP_RATE||60))return new Response('{"error":"rate limited"}',{status:429,headers:Object.assign({'retry-after':'60'},JH)});
 const th=req.headers.get('x-test-profile'),test=th==='test';
 if(th!==null&&!test){await dotAudit(env,'MCP','test:profile',false);return J({error:'unknown test profile'},400);}
 const fid=test?MCP_TEST_FAM:MCP_FAM,t=await req.text();let o;if(t.length>20000)return mcpE(null,-32600,'too big');
 try{o=JSON.parse(t);if(!o||typeof o!=='object'||Array.isArray(o))throw 0;}catch(e){return mcpE(null,-32700,'parse error');}
 if(o.id===undefined&&typeof o.method==='string')return new Response(null,{status:202});/* a notification */
 const id=o.id,p=o.params&&typeof o.params==='object'?o.params:{};
 if(o.method==='initialize')return mcpR(id,{protocolVersion:typeof p.protocolVersion==='string'?p.protocolVersion:'2025-03-26',capabilities:{tools:{}},serverInfo:{name:'oren-day',version:'1'}});
 if(o.method==='ping')return mcpR(id,{});
 if(o.method==='tools/list')return mcpR(id,{tools:test?MCP_TOOLS.filter(x=>MCP_TEST_TOOLS.includes(x.name)):MCP_TOOLS.filter(x=>!MCP_TEST_ONLY.includes(x.name))});
 if(o.method==='tools/call'){const name=String(p.name||''),a=p.arguments&&typeof p.arguments==='object'?p.arguments:{};
  const tn='test:'+(MCP_TEST_TOOLS.includes(name)?name:'other');
  if(test&&(!MCP_TEST_TOOLS.includes(name)||/^(1|true|on|yes)$/i.test(String(env.MCP_TEST_OFF||'')))){await dotAudit(env,'MCP',tn,false);return mcpR(id,mcpT(MCP_TEST_TOOLS.includes(name)?'the test profile access is revoked':'not available on the test profile',1));}
  if(!MCP_TOOLS.some(x=>x.name===name))return mcpE(id,-32602,'unknown tool');
  if(!test&&MCP_TEST_ONLY.includes(name))return mcpR(id,mcpT('this tool exists only on the test profile',1));
  try{const r=(await mcpRead(name,a,env,fid))||(await mcpWrite(name,a,env,tokH,fid));if(test)await dotAudit(env,'MCP',tn,!r.isError&&!/"state":"needs_yes"/.test(r.content[0].text));return mcpR(id,r);}catch(e){return mcpR(id,mcpT('failed: '+String(e&&e.message||e).slice(0,100),1));}}
 return mcpE(id,-32601,'method not found');}
/* #2807 the Dot's production entry: POST /api/dot/act {"action":"pause_today"|"resume_today"} with the Dot's own key (DOT_READ_KEY, accepted by dotGate), on the FAMILY save, NO one-time code
   (owner decision 7 Dec). The route exists only while the plain Pages variable DOT_ACT_ON is set (owner script tools/owner_scripts/2807_dot_act_route.py; unset = 403 at the gate);
   deleting DOT_READ_KEY revokes it too. Same code as the MCP write (resume puts back the exact previous value, receipt id + state sent). Every other action = 400.
   One dot_audit row per call (route dot:pause_today | dot:resume_today | dot:other, ok 0/1, never the body). The answer is {ok,id,state} only: no save field. */
const dotActOn=env=>/^(1|true|on|yes)$/i.test(String(env.DOT_ACT_ON||''));
async function dotAct(req,env){if(!DOTREQ.has(req)||req.method!=='POST'||!dotActOn(env))return J({error:'unauthorized'},401);
 const t=await req.text();let a=null;if(t.length<=2000)try{const o=JSON.parse(t);if(o&&typeof o==='object'&&!Array.isArray(o)&&typeof o.action==='string')a=o.action;}catch(e){}
 if(a!=='pause_today'&&a!=='resume_today'){await dotAudit(env,'POST','dot:other',false);return J({error:'only pause_today and resume_today'},400);}
 let r;try{r=await mcpWrite(a,{},env,'dot',MCP_FAM);}catch(e){r=mcpT('failed',1);}
 let o={};try{o=JSON.parse(r.content[0].text);}catch(e){}
 if(r.isError||!o.ok){await dotAudit(env,'POST','dot:'+a,false);return J({error:String(r.content[0].text).slice(0,100)},409);}
 await dotAudit(env,'POST','dot:'+a,true);return J({ok:true,id:o.id,state:o.state});}
