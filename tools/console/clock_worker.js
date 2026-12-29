/* #5520 the clock of the silent-machine alarm: a tiny Cloudflare Worker with a cron trigger (every 5 min), outside every factory machine.
   It only calls /api/console/pc-watch (console_part.js), which tells the owner when the factory pushed nothing for 30 min.
   Installed by tools/owner_scripts/5520_cloud_clock.py (URL and the secret CLOCK_KEY are its bindings). */
export default{async scheduled(event,env){
 const r=await fetch(env.URL,{method:'POST',headers:{'x-console-key':env.CLOCK_KEY}});
 if(!r.ok)throw new Error('pc-watch '+r.status);}};
