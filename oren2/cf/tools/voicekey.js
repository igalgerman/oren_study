#!/usr/bin/env node
/* #5772 A short-lived key for the voice tools (pregen.js, voicecheck.js) in Actions (deploy.yml, voice-local.yml): the site's voice routes refuse a caller without one.
   Makes a random key, stores only its SHA-256 in the site's database (meta 'ttskey:<hash>' = the time it stops working, 3 hours from now), removes
   the ones that ran out, and hands the key to the next steps of the job as VOICE_KEY (masked in the log). It uses the deploy's CLOUDFLARE_API_TOKEN,
   so there is no secret to set or rotate by hand. One row per key: two jobs that overlap do not disturb each other.
   Usage: node oren2/cf/tools/voicekey.js        (only in Actions: without GITHUB_ENV nothing is made) */
const fs = require('fs'), { randomBytes, createHash } = require('crypto');
const TTL = 3 * 3600e3;
async function makeKey(token, now = Date.now()) {
  const acc = process.env.CLOUDFLARE_ACCOUNT_ID || '4c3b50ff49c164a76d735099e5d0e932', project = process.env.PAGES_PROJECT || 'oren-game';
  const cf = async (p, body) => { const r = await fetch('https://api.cloudflare.com/client/v4/accounts/' + acc + p, { headers: { authorization: 'Bearer ' + token, 'content-type': 'application/json' }, ...(body ? { method: 'POST', body: JSON.stringify(body) } : {}) });
    const j = await r.json().catch(() => null); if (!r.ok || !j || !j.success) throw new Error('Cloudflare status ' + r.status); return j.result; };
  const db = (await cf('/pages/projects/' + project)).deployment_configs.production.d1_databases.DB.id;
  const sql = (q, ...params) => cf('/d1/database/' + db + '/query', { sql: q, params: params.map(String) });
  const key = randomBytes(32).toString('hex'), hash = createHash('sha256').update(key).digest('hex');
  await sql("INSERT INTO meta(k,v) VALUES(?,?)", 'ttskey:' + hash, now + TTL);
  await sql("DELETE FROM meta WHERE k GLOB 'ttskey:*' AND CAST(v AS INTEGER)<CAST(? AS INTEGER)", now);
  return key;
}
module.exports = { makeKey, TTL };
if (require.main === module) (async () => {
  const token = (process.env.CLOUDFLARE_API_TOKEN || '').trim(), out = process.env.GITHUB_ENV;
  if (!token || !out) { console.log('voice key: not made (' + (token ? 'not in Actions' : 'no CLOUDFLARE_API_TOKEN') + ')'); process.exitCode = 1; return; }
  const key = await makeKey(token);
  console.log('::add-mask::' + key); fs.appendFileSync(out, 'VOICE_KEY=' + key + '\n'); console.log('voice key made, works for 3 hours');
})().catch(e => { console.log('voice key: not made (' + e.message + ')'); process.exitCode = 1; });
