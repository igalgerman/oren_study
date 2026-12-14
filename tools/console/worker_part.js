/* #3730 the console's OWN Cloudflare Pages worker (project sw-factory, its own D1 database): only the console, no game route.
   Built by tools/console/make_console_worker.py: this head + console_part.js + ghhook_part.js, with the three small helpers the console
   parts share with the game worker (J, JH, sha: the same text as the game's, so both builds answer alike). */
const JH={'content-type':'application/json','cache-control':'no-store'};
const J=(o,s)=>new Response(JSON.stringify(o),{status:s||200,headers:JH});
async function sha(t){const b=await crypto.subtle.digest('SHA-256',new TextEncoder().encode(t));return [...new Uint8Array(b)].map(x=>x.toString(16).padStart(2,'0')).join('');}
/*CONSOLE_PART*/
/*GHHOOK_PART*/
export default{async fetch(req,env,ctx){const u=new URL(req.url);const p=u.pathname;
 if(p==='/mcp'||p.startsWith('/oauth/')||p.startsWith('/.well-known/oauth-'))return consoleMcp(req,env,u).catch(e=>J({error:'console'},503));/* #885 owner console in the Claude chat */
 if(p==='/api/gh-webhook'||p==='/api/gh-events')return ghHookApi(req,env,u).catch(e=>J({error:'ghhook'},503));/* #1110 */
 if(p.startsWith('/api/console/'))return consoleApi(req,env,u).catch(e=>J({error:'console'},503));
 if(p==='/console'||p==='/console/'||p==='/console.webmanifest')return conPage(p);/* #873 */
 if(p==='/sw.js')return new Response(CON_SW,{headers:{'content-type':'text/javascript; charset=utf-8','cache-control':'no-cache'}});/* #3965 the notifications button registers it */
 if(p==='/')return new Response(null,{status:302,headers:{location:'/console','cache-control':'no-store'}});/* the address alone opens the console */
 return new Response('Not found',{status:404,headers:{'cache-control':'no-store'}});}};
