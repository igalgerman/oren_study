/* #674 MCP server (POST /api/mcp, JSON-RPC over HTTP, "Streamable HTTP" without streaming) so Claude / ChatGPT can analyze the kid's day.
   PRIVATE: every call (also GET) needs `Authorization: Bearer <MCP_TOKEN>` (Pages secret; no secret = the server is off, 401). Not the DIAG_KEY / LOG_READ_KEY.
   Revoke = set a new MCP_TOKEN secret (and redeploy): the old one is dead at once. The token is never accepted in a URL.
   Read tools: get_day_summary, get_play_log, get_progress (only whitelisted fields of the save: never the parent password, the family id or any key).
   Write tools = only what the parent panel can already do: send_message, send_reminder (set.rem), change_plan (set.pc command, same format as the panel),
   pause_today / resume_today (set.lim.today; resume restores the previous value, #2330). No delete tool. Each write is appended to set.mcpLog (newest 30; shown in the parent panel under the reminder tab).
   #2799 TEST profile (header x-test-profile: test): ONLY pause_today / resume_today, on the TEST save, no one-time code; every other tool (reads too) and any other header value is refused;
   revoke = set the Pages variable MCP_TEST_OFF=1 and redeploy (owner script tools/owner_scripts/2799_mcp_test_access.py): both are then refused. Every TEST call, refused ones too, is one dot_audit row (route test:<tool>|test:other|test:profile, never params).
   Limits per token: MCP_RATE calls/minute (60), MCP_WRITES writes/hour (60); counters live in the worker instance. */
const MCP_FAM='a0a0a0a0a0a0a0a0a0a0a0a0a0a0a0a0',MCP_TEST_FAM='7e577e577e577e577e577e577e577e57',MCP_MAXMSG=120,MCP_PLAN=['drop','add','up','down','off','know','reset','new'],MCP_REM=['water','toilet','eat'],MCP_TEST_TOOLS=['pause_today','resume_today'];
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
/* #2619 the TEST profile: header x-test-profile: test sends every call to ONE separate save (MCP_TEST_FAM); it never reads or writes the family save and never reads the play log */
async function mcpSave(env,fid=MCP_FAM){let o=null;try{o=JSON.parse(await famRead(env,await famEnforced(env),fid));}catch(e){}return o&&typeof o==='object'&&o.v===4?o:null;}
async function mcpLogRows(env,n){await evInit(env);return ((await env.DB.prepare('SELECT sid,at,tz,ev FROM evlog ORDER BY id DESC LIMIT ?').bind(n).all()).results)||[];}
async function mcpRead(name,a,env,fid=MCP_FAM){const now=Date.now();
 if(fid!==MCP_FAM&&(name==='get_day_summary'||name==='get_play_log'))return mcpT('not available on the test profile',1);
 if(!env.DB&&name!=='get_progress')return mcpT('no database',1);
 if(name==='get_day_summary'){await evInit(env);const tz=await mcpTz(env),day=a.day==null?evDay(now,tz):a.day;if(!mcpDay(day))return mcpT('day must be YYYY-MM-DD',1);
  const days=Math.max(1,Math.min(30,Math.ceil((now-Date.parse(day+'T00:00:00Z'))/864e5)+1));
  const rows=((await env.DB.prepare('SELECT sid,at,tz,ev FROM evlog WHERE at>=? ORDER BY id').bind(now-(days+1)*864e5).all()).results)||[];
  const D=(evSummary(rows,days,now)||[]).find(x=>x.day===day)||{day,min:0,sessions:0,questions:0,right:0,wrong:0,missions:{}};return mcpT(D);}
 if(name==='get_play_log'){const lim=Math.max(1,Math.min(200,Math.round(+a.limit||50)));if(a.day!=null&&!mcpDay(a.day))return mcpT('day must be YYYY-MM-DD',1);
  const rows=await mcpLogRows(env,60),out=[];
  for(const r of rows){let L=[];try{L=JSON.parse(r.ev)||[];}catch(e){}
   for(let j=L.length-1;j>=0&&out.length<lim;j--){const t=+L[j].t||r.at;if(a.day&&evDay(t,+r.tz||0)!==a.day)continue;out.push(Object.assign({},L[j],{t,sid:L[j].osid||r.sid}));}
   if(out.length>=lim)break;}return mcpT({events:out});}
 if(name==='get_progress'){const s=await mcpSave(env,fid);if(!s)return mcpT('no save yet',1);const days=Object.keys(s.time||{}).sort().slice(-14),min={};days.forEach(d=>{min[d]=Math.round((+s.time[d]||0)/60);});
  const k=(s.lrn&&s.lrn.k)||{},lv={};Object.keys(k).slice(0,200).forEach(x=>{if(k[x]&&typeof k[x]==='object')lv[x]=k[x].l||1;});
  const st={};Object.keys(s.s||{}).slice(0,400).forEach(x=>{if(typeof s.s[x]==='number')st[x]=s.s[x];});
  return mcpT({gems:+s.gems||0,stars:st,minutes:min,levels:lv});}
 return null;}
/* writes: read the family save, change ONE field of set, bump setT (the devices take newer settings), log it, write it back */
async function mcpWrite(name,a,env,tokH,fid=MCP_FAM){if(!mcpHit('w'+tokH,+env.MCP_WRITES||60))return mcpT('write limit reached (per hour); try later',1);
 const s=await mcpSave(env,fid);if(!s)return mcpT('no save yet',1);const now=Date.now(),set=s.set=(s.set&&typeof s.set==='object')?s.set:{};let note='',rcptId=null;
 if(name==='send_message'){const x=typeof a.text==='string'?a.text.trim():'';if(!x||x.length>MCP_MAXMSG)return mcpT('text must be 1-'+MCP_MAXMSG+' characters',1);set.rem={k:'msg',x,at:now,t:now,to:'kid',by:'ai'};note=x;}
 else if(name==='send_reminder'){const m=a.in_minutes==null?0:+a.in_minutes;if(!MCP_REM.includes(a.kind)||!(m>=0&&m<=60)||m!==Math.floor(m))return mcpT('kind water|toilet|eat, in_minutes 0-60',1);set.rem={k:a.kind,at:now+m*6e4,t:now,to:'kid',by:'ai'};note=a.kind+' +'+m;}
 else if(name==='change_plan'){const op=a.op,need=op!=='reset'&&op!=='new';if(!MCP_PLAN.includes(op))return mcpT('op must be one of '+MCP_PLAN.join(),1);
  if(need&&!(typeof a.mission==='string'&&/^[\w:.-]{1,40}$/.test(a.mission)))return mcpT('mission id needed for '+op,1);
  const day=evDay(now,await mcpTz(env)),c={i:now.toString(36)+Math.random().toString(36).slice(2,6),k:op,d:day,t:now,to:'kid',by:'ai'};if(need)c.a=a.mission;
  set.pc=[...(Array.isArray(set.pc)?set.pc:[]).filter(x=>x&&x.d===day),c].slice(-40);note=op+(need?' '+a.mission:'');}
 else if(name==='pause_today'||name==='resume_today'){const day=evDay(now,await mcpTz(env)),l=set.lim=(set.lim&&typeof set.lim==='object')?set.lim:{daily:0,bed:0,today:null};
  /* #2330 resume puts back the EXACT value that was there before the first pause of today (kept in set.mcpPrev), once; no pause of today to undo = an error, nothing changes */
  const pv=set.mcpPrev&&typeof set.mcpPrev==='object'&&set.mcpPrev.d===day?set.mcpPrev:null;
  if(name==='pause_today'){if(!pv)set.mcpPrev={d:day,v:l.today===undefined?null:l.today};l.today={d:day,min:Math.floor((+((s.time||{})[day])||0)/60)};}
  else{if(!pv)return mcpT('nothing to resume: no pause_today of today to undo',1);l.today=pv.v;delete set.mcpPrev;}
  /* #2619 receipt, step 1 of 3: 'sent' (the device later adds seen, applied; core.html paRcpt). The parent sees id and state only */
  const rid=now.toString(36)+Math.random().toString(36).slice(2,6),rc=set.rcpt=(set.rcpt&&typeof set.rcpt==='object')?set.rcpt:{};rc[rid]={id:rid,a:name,s:'sent',t:now};Object.keys(rc).sort((x,y)=>rc[x].t-rc[y].t).slice(0,-20).forEach(k=>delete rc[k]);rcptId=rid;}
 else return null;
 set.mcpLog=[...(Array.isArray(set.mcpLog)?set.mcpLog:[]),{t:now,tool:name,x:note.slice(0,120)}].slice(-30);
 s.setT=Math.max(now,(+s.setT||0)+1);await famWrite(env,JSON.stringify(s),await famEnforced(env),fid);return mcpT(rcptId?{ok:true,id:rcptId,state:'sent'}:{ok:true});}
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
 if(o.method==='tools/list')return mcpR(id,{tools:test?MCP_TOOLS.filter(x=>MCP_TEST_TOOLS.includes(x.name)):MCP_TOOLS});
 if(o.method==='tools/call'){const name=String(p.name||''),a=p.arguments&&typeof p.arguments==='object'?p.arguments:{};
  const tn='test:'+(MCP_TEST_TOOLS.includes(name)?name:'other');
  if(test&&(!MCP_TEST_TOOLS.includes(name)||/^(1|true|on|yes)$/i.test(String(env.MCP_TEST_OFF||'')))){await dotAudit(env,'MCP',tn,false);return mcpR(id,mcpT(MCP_TEST_TOOLS.includes(name)?'the test profile access is revoked':'not available on the test profile',1));}
  if(!MCP_TOOLS.some(x=>x.name===name))return mcpE(id,-32602,'unknown tool');
  try{const r=(await mcpRead(name,a,env,fid))||(await mcpWrite(name,a,env,tokH,fid));if(test)await dotAudit(env,'MCP',tn,!r.isError);return mcpR(id,r);}catch(e){return mcpR(id,mcpT('failed: '+String(e&&e.message||e).slice(0,100),1));}}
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
