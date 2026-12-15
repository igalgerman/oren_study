// #3967 changed audio bumps the audio version with no owner step: the deploy's voice check writes the site's database with the Cloudflare
// token it already has. Worker bundle + fake D1 + fake Cloudflare API, no browser, no network.
const L = require('./lib');
const fs = require('fs'), os = require('os'), path = require('path');
const { DatabaseSync } = require('node:sqlite');
const home = fs.mkdtempSync(path.join(os.tmpdir(), 'vbump-'));
process.env.HOME = process.env.USERPROFILE = home;          // voicecheck keeps its state under the home folder: a throwaway one
process.env.SITE = 'https://oren.test';
for (const k of ['CLOUDFLARE_API_TOKEN', 'CLOUDFLARE_ACCOUNT_ID', 'PAGES_PROJECT', 'GITHUB_ACTIONS', 'HTTPS_PROXY']) delete process.env[k];
const ROOT = L.ROOT;
const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
function fakeD1() {
  const db = new DatabaseSync(':memory:');
  const st = sql => { let a = []; return { bind(...x) { a = x; return this; },
    async run() { const r = db.prepare(sql).run(...a); return { meta: { changes: r.changes } }; },
    async all() { return { results: db.prepare(sql).all(...a) }; }, async first() { return db.prepare(sql).get(...a) || null; } }; };
  return { db, prepare: st, exec: async sql => { db.exec(sql); } };
}
(async () => {
  const m = await import(require('url').pathToFileURL(path.join(ROOT, 'cf', 'dist', '_worker.js')).href);
  const D1 = fakeD1(), env = { DIAG_KEY: 'sekret', GOOGLE_TTS_KEY: 'k', DB: D1, SAVES: { get: async () => null, put: async () => {} } };
  D1.db.exec('CREATE TABLE meta(k TEXT PRIMARY KEY,v TEXT)');
  const row = () => (D1.db.prepare("SELECT v FROM meta WHERE k='ttsver'").get() || {}).v;
  const worker = (u, o) => m.default.fetch(new Request('https://oren.test' + u, o), env);

  // the route stays refused without its key
  const post = h => worker('/api/tts/ver', { method: 'POST', headers: h, body: '{}' });
  ok('POST /api/tts/ver with no key is refused', (await post({})).status === 401);
  ok('POST /api/tts/ver with a wrong key is refused', (await post({ 'x-admin-key': 'x' })).status === 401);
  ok('a refused POST leaves the version', row() === undefined);

  const TOKEN = 'cf-test-token', seen = [], out = []; let cfStatus = 200, live = 4;
  globalThis.fetch = async (u, o = {}) => {
    seen.push({ u: String(u), o });
    if (u === 'https://oren.test/api/tts/status') return new Response(JSON.stringify({ ok: true, ver: live, d1: true }));
    const p = String(u).replace(/^https:\/\/api\.cloudflare\.com\/client\/v4\/accounts\/[0-9a-f]{32}/, '');
    if (p === u || o.headers.authorization !== 'Bearer ' + TOKEN) return new Response('{}', { status: 401 });
    if (cfStatus !== 200) return new Response('{"success":false}', { status: cfStatus });
    if (p === '/pages/projects/oren-game') return new Response(JSON.stringify({ success: true, result: { deployment_configs: { production: { d1_databases: { DB: { id: 'db-1' } } } } } }));
    if (p === '/d1/database/db-1/query') { const b = JSON.parse(o.body); return new Response(JSON.stringify({ success: true, result: [{ results: D1.db.prepare(b.sql).all(...b.params) }] })); }
    return new Response('{}', { status: 404 });
  };
  const vc = require(path.join(ROOT, 'cf', 'tools', 'voicecheck.js'));
  const log = console.log; console.log = (...a) => out.push(a.join(' '));
  const run = async dirty => { seen.length = 0; vc.S.dirty = dirty; await vc.bump(); };
  try {
    process.env.CLOUDFLARE_API_TOKEN = TOKEN;
    await run(0); ok('audio unchanged: nothing is called', seen.length === 0 && row() === undefined);
    await run(1); ok('changed audio: the version goes up by one', row() === '5' && vc.S.dirty === 0, row());
    ok('the site serves the new version', (await (await worker('/api/tts/status')).json()).ver === 5);
    live = 5; await run(1); ok('next change: up by one again', row() === '6', row());
    ok('the token is in no URL and only goes to api.cloudflare.com', seen.every(x => !x.u.includes(TOKEN) && (x.u.startsWith('https://api.cloudflare.com/') || !JSON.stringify(x.o).includes(TOKEN))));
    ok('no site key is used', seen.every(x => !/x-admin-key/i.test(JSON.stringify(x.o))));
    cfStatus = 403; await run(1); ok('Cloudflare refuses: stays to be bumped by the next run', vc.S.dirty === 1 && row() === '6' && out.some(l => /bump failed: Cloudflare status 403/.test(l)));
    cfStatus = 200; delete process.env.CLOUDFLARE_API_TOKEN; await run(1); ok('no token: no call, stays to be bumped', seen.length === 0 && vc.S.dirty === 1 && row() === '6');
    ok('the token is never printed', !out.some(l => l.includes(TOKEN)));
  } finally { console.log = log; }
  const step = fs.readFileSync(path.join(ROOT, '..', '.github', 'workflows', 'deploy.yml'), 'utf8').split('- name: Voice check (#405)')[1].split('\n      - ')[0];
  ok('the deploy voice-check step has the Cloudflare token and no DIAG_KEY', /CLOUDFLARE_API_TOKEN: \$\{\{ secrets\.CLOUDFLARE_API_TOKEN \}\}/.test(step) && !/DIAG_KEY/.test(step));
  fs.rmSync(home, { recursive: true, force: true });
  console.log(res.join('\n'));
  const f = res.filter(x => x.startsWith('FAIL')).length; console.log(`RESULT voice-bump ${res.length - f} ${f}`); process.exit(f ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
