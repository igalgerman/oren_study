/* ===== #1727 the parent's phone notification "lock / don't lock / nudge" (Web Push, no payload: nothing to encrypt).
   KV: pp:<sha(fam)> = {subs:[{endpoint}]} (the family id itself is the save secret, so only its hash is a key); ppep:<sha(endpoint)> = that hash.
   #6122 the waiting request is ppreq:<sha(fam)> = {i,x,at} through kvPut (D1 meta): the phone reads it right after the push, and KV can show an old value for up to a minute.
   GET  /api/pp/key                 -> {key} (VAPID public key, null while the secrets are not set)
   POST /api/pp/<fam>/sub|unsub     {endpoint} (the parent panel's "לקבל התראות" button)
   POST /api/pp/<fam>/ask           {i,x}: the kid's game asks; one push per request
   #5926 an endpoint is stored and called only when it is a browser push service; under the family switch the POSTs take a connected device (famOk).
   GET  /api/pp/pending?ep=<endpoint> -> {i,x} for the service worker (the push has no body: it asks which request waits) */
const PP_OLD=2*3600e3,PP_MAX=5;
/* the push services of Chrome/Edge, Safari and Firefox */
const PP_HOSTS=/^(fcm\.googleapis\.com|android\.googleapis\.com|([a-z0-9-]+\.)*(push\.apple\.com|push\.services\.mozilla\.com|notify\.windows\.com))$/;
const ppEp=ep=>{try{const u=new URL(ep);return u.protocol==='https:'&&!u.port&&!u.username&&!u.password&&PP_HOSTS.test(u.hostname);}catch(e){return false;}};
const ppB64u=s=>{s=String(s).replace(/-/g,'+').replace(/_/g,'/');while(s.length%4)s+='=';const r=atob(s),a=new Uint8Array(r.length);for(let i=0;i<r.length;i++)a[i]=r.charCodeAt(i);return a;};
const ppB64e=a=>btoa(String.fromCharCode(...new Uint8Array(a))).replace(/\+/g,'-').replace(/\//g,'_').replace(/=+$/,'');
async function ppVapid(env,endpoint,origin){
 const pub=ppB64u(env.VAPID_PUBLIC_KEY);if(pub.length!==65)throw new Error('vapid key');
 const key=await crypto.subtle.importKey('jwk',{kty:'EC',crv:'P-256',x:ppB64e(pub.slice(1,33)),y:ppB64e(pub.slice(33)),d:env.VAPID_PRIVATE_KEY,ext:true},{name:'ECDSA',namedCurve:'P-256'},false,['sign']);
 const enc=x=>ppB64e(new TextEncoder().encode(JSON.stringify(x)));
 const head=enc({typ:'JWT',alg:'ES256'})+'.'+enc({aud:new URL(endpoint).origin,exp:Math.floor(Date.now()/1000)+12*3600,sub:env.VAPID_SUBJECT||origin});
 const sig=await crypto.subtle.sign({name:'ECDSA',hash:'SHA-256'},key,new TextEncoder().encode(head));
 return 'vapid t='+head+'.'+ppB64e(sig)+', k='+env.VAPID_PUBLIC_KEY;}
const ppGet=async(env,k)=>{try{return JSON.parse(await env.SAVES.get(k))||null;}catch(e){return null;}};
const ppReq=async(env,fh)=>{try{return JSON.parse(await kvGet(env,'ppreq:'+fh))||null;}catch(e){return null;}};
async function parentPush(req,env,u){
 const p=u.pathname,get=req.method==='GET';
 if(p==='/api/pp/key'&&get)return J({key:env.VAPID_PUBLIC_KEY&&env.VAPID_PRIVATE_KEY?env.VAPID_PUBLIC_KEY:null});
 if(p==='/api/pp/pending'&&get){const ep=u.searchParams.get('ep')||'';const fh=ep&&await env.SAVES.get('ppep:'+await sha(ep));const r=fh&&await ppReq(env,fh);
  return J(r&&Date.now()-r.at<PP_OLD?{i:r.i,x:r.x,t:'\u05e0\u05e2\u05d9\u05dc\u05d4?',a:['\u05dc\u05e0\u05e2\u05d5\u05dc','\u05dc\u05d0 \u05dc\u05e0\u05e2\u05d5\u05dc','\u05dc\u05e0\u05d3\u05e0\u05d3']}:{});}   /* t = the notification title, a = the three action titles (lock / no / nudge): kept here so the service worker has no new text */
 const m=/^\/api\/pp\/([a-f0-9]{32})\/(sub|unsub|ask)$/.exec(p);if(!m||req.method!=='POST')return J({error:'not found'},404);
 if(req.headers.get('origin')!==u.origin)return J({error:'origin'},403);if((m[1]!==MCP_FAM&&m[1]!==MCP_TEST_FAM)||!(await famOk(req,env)))return J({error:'device'},401);/* #5772 the family's own page and id only, by the device rule of the family save */
 let b;try{b=await req.json();}catch(e){return J({error:'bad request'},400);}if(!b||typeof b!=='object')return J({error:'bad request'},400);
 const fh=await sha(m[1]),key='pp:'+fh,o=(await ppGet(env,key))||{subs:[]};
 if(m[2]==='sub'||m[2]==='unsub'){const ep=String(b.endpoint||'');if(!/^https:\/\/.{8,500}$/.test(ep)||(m[2]==='sub'&&!ppEp(ep)))return J({error:'bad endpoint'},400);
  o.subs=o.subs.filter(s=>s.endpoint!==ep);
  if(m[2]==='sub'){o.subs.push({endpoint:ep});o.subs=o.subs.slice(-PP_MAX);await env.SAVES.put('ppep:'+await sha(ep),fh);}else await env.SAVES.delete('ppep:'+await sha(ep));
  await env.SAVES.put(key,JSON.stringify(o));return J({ok:true,n:o.subs.length});}
 const i=String(b.i||'').slice(0,40),x=String(b.x||'').slice(0,80);if(!i||!x)return J({error:'bad request'},400);
 const was=await ppReq(env,fh);if(was&&was.i===i)return J({ok:true,sent:0,dup:1});
 await kvPut(env,'ppreq:'+fh,JSON.stringify({i,x,at:Date.now()}));
 if(!env.VAPID_PUBLIC_KEY||!env.VAPID_PRIVATE_KEY)return J({ok:true,sent:0});
 o.subs=o.subs.filter(s=>ppEp(s.endpoint));
 let sent=0;const dead=[];await Promise.all(o.subs.map(async s=>{try{
  const r=await fetch(s.endpoint,{method:'POST',headers:{authorization:await ppVapid(env,s.endpoint,u.origin),ttl:'3600',urgency:'high','content-length':'0'},signal:typeof AbortSignal!=='undefined'&&AbortSignal.timeout?AbortSignal.timeout(4000):undefined});
  if(r.ok)sent++;else if(r.status===404||r.status===410){dead.push(s.endpoint);await env.SAVES.delete('ppep:'+await sha(s.endpoint));}}catch(e){}}));
 if(dead.length){const n=(await ppGet(env,key))||o;n.subs=n.subs.filter(s=>!dead.includes(s.endpoint));await env.SAVES.put(key,JSON.stringify({subs:n.subs}));}/* read again: a phone may have subscribed meanwhile */
 return J({ok:true,sent});}
