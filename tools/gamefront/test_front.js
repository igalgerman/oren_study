// node tools/gamefront/test_front.js : the front (front.js) against the game's REAL worker, run here as "Cloudflare" with an empty database in memory. No network, no real save.
// WORKER=<file> and SITE=<folder> use a worker and a static folder that were built already.
'use strict';
const http = require('node:http'), fs = require('node:fs'), os = require('node:os'), path = require('node:path'), assert = require('node:assert'), { spawn, execFileSync } = require('node:child_process'), { pathToFileURL } = require('node:url');
const ROOT = path.resolve(__dirname, '../..'), TMP = fs.mkdtempSync(path.join(os.tmpdir(), 'front-')), FAM = 'a0'.repeat(16), HOST = 'game.example.ts.net', OWN = 'https://' + HOST;
process.removeAllListeners('warning'); process.on('warning', () => {});
function d1() { const { DatabaseSync } = require('node:sqlite'), db = new DatabaseSync(':memory:');
  const val = v => typeof v === 'boolean' ? +v : v instanceof ArrayBuffer ? new Uint8Array(v) : v, row = r => { for (const k in r) if (r[k] instanceof Uint8Array) r[k] = Array.from(r[k]); return r; };
  const stmt = (sql, a) => { const all = () => { const s = db.prepare(sql), v = a.map(val), g = /\?\d/.test(sql) ? [Object.fromEntries(v.map((x, i) => ['?' + (i + 1), x]))] : v;
      if (s.columns().length) return { success: true, results: s.all(...g).map(row), meta: { changes: db.prepare('SELECT changes() AS n').get().n } }; const r = s.run(...g); return { success: true, results: [], meta: { changes: Number(r.changes) } }; };
    return { bind: (...b) => stmt(sql, b), all: async () => all(), run: async () => all(), now: all, first: async c => { const r = all().results[0]; return r ? (c ? r[c] : r) : null; } }; };
  return { raw: db, prepare: s => stmt(s, []), exec: async s => { db.exec(s); return {}; }, batch: async l => { db.exec('BEGIN'); try { const r = l.map(s => s.now()); db.exec('COMMIT'); return r; } catch (e) { db.exec('ROLLBACK'); throw e; } } }; }
const kv = () => { const m = new Map(); return { get: async k => m.has(k) ? m.get(k) : null, put: async (k, v) => { m.set(k, v); }, delete: async k => { m.delete(k); }, list: async (o = {}) => ({ keys: [...m.keys()].filter(k => k.startsWith(o.prefix || '')).map(name => ({ name })), list_complete: true }) }; };
if (!fs.existsSync(path.join(ROOT, 'oren2'))) { console.log('skip: no game tree'); process.exit(0); }      // game-tree-ok: the guard itself
const MP3 = fs.readFileSync(path.join(ROOT, 'oren2/cf/public/sfx/right.mp3'));      // game-tree-ok: guarded above, skipped with no game tree
let mode = 'ok', calls = [], ttsCalls = 0; const realFetch = globalThis.fetch, wait = ms => new Promise(r => setTimeout(r, ms));
async function until(f, what, ms = 6000) { const t = Date.now(); for (;;) { if (await f()) return; if (Date.now() - t > ms) throw new Error('waited in vain: ' + what); await wait(40); } }
async function cloudflare(worker, env) {
  const srv = http.createServer(async (q, r) => { const l = []; for await (const c of q) l.push(c); calls.push(q.method + ' ' + q.url.split('?')[0]);
    const m = mode; if (m === 'hang') return; if (m === 'cut') return q.socket.destroy();
    if (m === '404') { r.writeHead(404, { 'content-type': 'text/html' }); return r.end('<!doctype html><title>404</title>'); }      // what the site answered on 26 Dec
    if (m === '429') { r.writeHead(429, { 'content-type': 'text/html' }); return r.end('error code: 1027'); }
    if (m === '500') { r.writeHead(500, { 'content-type': 'text/html' }); return r.end('x'); }
    const h = Object.entries(q.headers).map(([k, v]) => [k, String(v)]), w = await worker.fetch(new Request('http://' + q.headers.host + q.url, { method: q.method, headers: h, body: /GET|HEAD/.test(q.method) ? undefined : Buffer.concat(l) }), env, { waitUntil() {} });
    if (m === 'lost') return q.socket.destroy();      // it was stored, the answer never came
    const o = {}; w.headers.forEach((v, k) => { if (k !== 'set-cookie') o[k] = v; }); const ck = w.headers.getSetCookie(); if (ck.length) o['set-cookie'] = ck; r.writeHead(w.status, o); r.end(Buffer.from(await w.arrayBuffer())); });
  await new Promise(r => srv.listen(0, '127.0.0.1', r)); return srv; }
let kids = []; async function front(upPort, data, more = {}) {
  const c = spawn(process.execPath, [path.join(__dirname, 'front.js')], { env: { DATA: data, PORT: '0', PUBLIC_HOST: HOST, UPSTREAM: 'http://127.0.0.1:' + upPort, T_FRESH: '400', T_WAIT: '300', T_CALL: '600', T_REST: '250', T_TICK: '150', ...more }, stdio: ['ignore', 'pipe', 'inherit'] });
  kids.push(c); let log = ''; c.stdout.on('data', d => { log += d; }); await until(() => /FRONT READY (\d+)/.test(log), 'front start'); const port = +/FRONT READY (\d+)/.exec(log)[1]; assert.notEqual(port, 8790, 'PORT=0 takes a free port, never the live one');
  const ask = (m, p, o = {}) => new Promise((ok, no) => { const q = http.request({ port, host: '127.0.0.1', method: m, path: p, headers: { host: HOST, ...(o.local ? {} : { 'x-forwarded-for': '1.2.3.4' }), ...(m === 'GET' ? {} : { origin: OWN, 'content-type': 'application/json' }), ...o.h } }, r => { const l = []; r.on('data', d => l.push(d)); r.on('end', () => { const b = Buffer.concat(l); ok({ s: r.statusCode, h: r.headers, b, t: b.toString(), j: () => JSON.parse(b) }); }); }); q.on('error', no); q.end(o.b); });
  return { c, ask, log: () => log, port, health: async () => (await ask('GET', '/healthz', { local: 1, h: { host: 'localhost:' + port } })).j(), stop: () => new Promise(r => { c.on('exit', r); c.kill(); }) }; }
const sv = (n, x = {}) => JSON.stringify({ v: 4, n, gems: n, ft: { gems: n }, set: {}, setT: 1, upT: Date.now(), ...x }), P = '/api/save/' + FAM;
const tests = []; const t = (n, f) => tests.push([n, f]);

(async () => {
  let file = process.env.WORKER; if (!file) { file = path.join(TMP, '_worker.mjs'); execFileSync('python3', ['cf/tools/make_worker.py'], { cwd: path.join(ROOT, 'oren2'), env: { ...process.env, WORKER_OUT: file, SITE_OUT: path.join(TMP, 'site') }, stdio: ['ignore', 'ignore', 'inherit'] }); }      // game-tree-ok: guarded above
  // the website as Pages serves it (#6242): the fixed files are static, the worker answers the rest
  const made = (await import(pathToFileURL(file).href)).default, worker = require(path.join(ROOT, 'oren2/ci/pages_site.js')).site(process.env.SITE || path.join(TMP, 'site'), made), DB = d1(), env = { DB, SAVES: kv(), LOG_READ_KEY: 'k', GOOGLE_TTS_KEY: 'k' };      // game-tree-ok: guarded above
  for (const f of fs.readdirSync(path.join(ROOT, 'oren2/cf/migrations')).sort()) DB.raw.exec(fs.readFileSync(path.join(ROOT, 'oren2/cf/migrations', f), 'utf8'));      // game-tree-ok: guarded above
  globalThis.fetch = async u => { if (/text:synthesize/.test(String(u.url || u))) { ttsCalls++; return Response.json({ audioContent: MP3.toString('base64') }); } throw new Error('no call out: ' + u); };
  const cf = await cloudflare(worker, env), cport = cf.address().port, direct = (m, p, b, h = {}) => worker.fetch(new Request('http://127.0.0.1:' + cport + p, { method: m, body: b, headers: { origin: 'http://127.0.0.1:' + cport, ...h } }), env, { waitUntil() {} });
  const stored = async () => (await direct('GET', P)).json(), D = path.join(TMP, 'data'), S0 = sv(1); let F;

  t('started while Cloudflare is out: no page and no made-up empty save', async () => { mode = '404'; F = await front(cport, D);
    assert.equal((await F.ask('GET', '/')).s, 503); assert.equal((await F.ask('GET', P)).s, 503); assert.equal((await F.ask('PUT', P, { b: sv(9) })).s, 503); assert.equal((await F.health()).ok, false); });
  t('Cloudflare back: page, sounds and save fill themselves', async () => { assert.equal((await direct('PUT', P, S0)).status, 200); mode = 'ok';
    await until(async () => (await F.health()).ok, 'fill'); await until(() => fs.readdirSync(path.join(D, 'site')).length >= 20, 'sounds'); const h = await F.health(); assert.equal(h.wait, 0); });
  t('the page is byte for byte the page of the worker, also gzipped; 304 on a repeat', async () => { const w = Buffer.from(await (await direct('GET', '/')).arrayBuffer()), a = await F.ask('GET', '/'), z = await F.ask('GET', '/', { h: { 'accept-encoding': 'gzip, br' } });
    assert(a.b.equals(w)); assert.equal(z.h['content-encoding'], 'gzip'); assert(require('node:zlib').gunzipSync(z.b).equals(w)); assert.equal((await F.ask('GET', '/', { h: { 'if-none-match': a.h.etag } })).s, 304);
    for (const p of ['/sw.js', '/manifest.webmanifest', '/icon-192.png', '/sfx/right.mp3']) assert((await F.ask('GET', p)).b.equals(Buffer.from(await (await direct('GET', p)).arrayBuffer())), p); });
  t('an upload goes to Cloudflare and into the copy here', async () => { assert.equal((await F.ask('PUT', P, { b: sv(2) })).s, 200); assert.equal((await stored()).n, 2); assert.equal((await F.ask('GET', P)).j().n, 2); assert.equal(JSON.parse(fs.readFileSync(path.join(D, 'save/now.json'))).n, 2); });
  t('a change made on the old address shows here', async () => { await direct('PUT', P, sv(3)); assert.equal((await F.ask('GET', P)).j().n, 3); });
  t("the worker's own refusals pass through", async () => { assert.equal((await F.ask('PUT', P, { b: '{"v":4,"n":7}' })).s, 409); assert.equal((await F.ask('PUT', P, { b: '{"v":3}' })).s, 400); assert.equal((await F.ask('PUT', P, { b: 'x' })).s, 400); assert.equal((await stored()).n, 3); });
  t('voice: asked once, then from disk, ranges work', async () => { const u = '/api/tts?t=' + encodeURIComponent('שלום') + '&k=1', a = await F.ask('GET', u), n = ttsCalls; assert.equal(a.s, 200); assert(a.b.equals(MP3)); assert.equal((await F.ask('GET', u)).s, 200); assert.equal(ttsCalls, n);
    const r = await F.ask('GET', u, { h: { range: 'bytes=0-1' } }); assert.equal(r.s, 206); assert.equal(r.b.length, 2); assert.equal((await F.ask('GET', '/api/tts/status')).j().ok, true); });
  let n = 10; for (const m of ['404', '429', '500', 'cut', 'hang']) t(`Cloudflare out (${m}): page, voice, save and log keep working, and all of it goes up after`, async () => { mode = m; await wait(300);
    assert.equal((await F.ask('GET', '/')).s, 200); assert.equal((await F.ask('GET', '/api/tts?t=' + encodeURIComponent('שלום') + '&k=1')).s, 200); assert.equal((await F.ask('GET', '/api/tts?t=new&k=1')).s, 503); assert.equal((await F.ask('GET', '/api/tts/status')).j().ok, true);
    const before = (await stored()).n; assert.equal((await F.ask('GET', P)).j().n, before); assert.equal((await F.ask('PUT', P, { b: sv(++n) })).s, 200); assert.equal((await F.ask('PUT', P, { b: sv(++n) })).s, 200); assert.equal((await F.ask('GET', P)).j().n, n);
    assert.equal((await stored()).n, before); assert((await F.health()).wait > 0);
    const l = i => JSON.stringify({ fam: FAM, sid: 'sess' + m + 'aa', ev: [{ i, k: 'tap', t: Date.now() }] }); assert.equal((await F.ask('POST', '/api/log', { b: l(1) })).s, 200); assert.equal((await F.ask('POST', '/api/log', { b: l(2) })).s, 200);
    const rows = () => DB.raw.prepare('SELECT coalesce(sum(n),0) AS n FROM evlog').get().n, r0 = rows(); mode = 'ok';
    await until(async () => { const h = await F.health(); return !h.wait && !h.log; }, 'recovery'); assert.equal((await stored()).n, n); assert.equal(rows(), r0 + 2, 'log events'); });
  t('during an outage the old rules still hold: old build, older settings, older restore', async () => { DB.raw.prepare('UPDATE saves SET data=? WHERE id=?').run(sv(++n, { setT: 50, rst: 5 }), FAM); assert.equal((await F.ask('GET', P)).j().rst, 5); mode = '404'; await wait(300);      // #5772 no upload raises the stamp: it is put in the database
    assert.equal((await F.ask('PUT', P, { b: sv(99, { setT: 60, rst: 6 }) })).s, 409);
    assert.equal((await F.ask('PUT', P, { b: '{"v":4,"n":99,"rst":5,"setT":60}' })).s, 409); assert.equal((await F.ask('PUT', P, { b: sv(99, { setT: 40, rst: 5 }) })).s, 409); assert.equal((await F.ask('PUT', P, { b: sv(99, { setT: 60, rst: 4 }) })).s, 409); assert.equal((await F.ask('GET', P)).j().n, n); mode = 'ok'; await wait(500); });
  t('stored on both sides meanwhile: the newer Cloudflare copy wins, ours stays in the history', async () => { mode = '404'; await wait(300); assert.equal((await F.ask('PUT', P, { b: sv(500, { setT: 60, rst: 5 }) })).s, 200); await direct('PUT', P, sv(600, { setT: 60, rst: 5 })); mode = 'ok';
    await until(async () => !(await F.health()).wait, 'settle'); assert.equal((await stored()).n, 600); assert.equal((await F.ask('GET', P)).j().n, 600); assert(fs.readdirSync(path.join(D, 'save/hist')).some(f => /^gave-way/.test(f) && JSON.parse(fs.readFileSync(path.join(D, 'save/hist', f))).n === 500)); });
  t('Cloudflare stored it but the answer was lost, then one more upload: nothing gives way', async () => { mode = 'lost'; await wait(300); assert.equal((await F.ask('PUT', P, { b: sv(700, { setT: 60, rst: 5 }) })).s, 200); assert.equal((await stored()).n, 700); mode = '404'; assert.equal((await F.ask('PUT', P, { b: sv(701, { setT: 60, rst: 5 }) })).s, 200); mode = 'ok';
    await until(async () => !(await F.health()).wait, 'settle'); assert.equal((await stored()).n, 701); });
  t('a restart in the middle of an outage loses nothing', async () => { mode = '404'; await wait(300); await F.ask('PUT', P, { b: sv(800, { setT: 60, rst: 5 }) }); await F.stop(); F = await front(cport, D); assert.equal((await F.ask('GET', P)).j().n, 800); assert.equal((await F.ask('GET', '/')).s, 200); mode = 'ok';
    await until(async () => !(await F.health()).wait, 'settle'); assert.equal((await stored()).n, 800); });
  t('#6257 a kept save that goes up on another request does not carry the name of that device', async () => { mode = '404'; await wait(300); await F.ask('PUT', P, { b: sv(850, { setT: 60, rst: 5 }) }); mode = 'ok'; await wait(300);
    DB.raw.exec('DELETE FROM famuse'); assert.equal((await F.ask('GET', P, { h: { 'x-game-dev': 'othertab01.tablet' } })).s, 200); await until(async () => !(await F.health()).wait, 'settle'); assert.equal((await stored()).n, 850);
    assert.equal(DB.raw.prepare("SELECT count(*) AS n FROM famuse WHERE dev='othertab01' AND ok=1").get().n, 0); });
  t('another site, another host name and the closed doors are refused', async () => { const evil = { origin: 'https://evil.example' };
    assert.equal((await F.ask('PUT', P, { b: sv(1), h: evil })).s, 403); assert.equal((await F.ask('POST', '/api/log', { b: '{}', h: evil })).s, 403); assert.equal((await F.ask('GET', '/', { h: { host: 'other.example' } })).s, 421); assert.equal((await F.ask('GET', '/healthz', { h: { host: 'localhost' } })).s, 421); assert.equal((await F.ask('GET', '/healthz')).s, 404);
    const c0 = calls.length; for (const p of ['/console', '/api/mcp', '/api/drop/x', '/api/dot/act', '/api/log/raw', '/api/log/summary', '/api/tts/listen', '/api/tts/fix', '/api/tts/ver', '/..%2f..%2fetc/passwd', '/save/now.json', '/api/save/zz']) assert.equal((await F.ask('GET', p)).s, 404, p); assert.equal((await F.ask('POST', '/api/tts/ver')).s, 404); assert.equal(calls.length, c0); assert.equal((await F.ask('DELETE', P)).s, 405); });
  t('earlier versions list and restore work through the front', async () => { const l = (await F.ask('GET', '/api/savehist')).j().list; assert(l.length > 0); const r = await F.ask('POST', '/api/savehist/restore', { b: JSON.stringify({ hid: l[l.length - 1].h }) }); assert.equal(r.s, 200); assert.equal((await F.ask('GET', P)).j().rst, (await stored()).rst); });
  t('a broken new page never replaces the good one', async () => { const real = worker.fetch, good = (await F.ask('GET', '/')).b; worker.fetch = async (q, ...a) => new URL(q.url).pathname === '/' ? new Response('<html>half', { headers: { 'content-type': 'text/html' } }) : real(q, ...a); await wait(500); assert((await F.ask('GET', '/')).b.equals(good)); worker.fetch = real; });
  t('its own daily limit: past it the game goes on from here, without a call to Cloudflare', async () => { await F.stop(); F = await front(cport, D, { DAY_MAX: '3' }); for (let i = 0; i < 5; i++) await F.ask('GET', P); const c0 = calls.length; assert.equal((await F.ask('GET', P)).s, 200); assert.equal((await F.ask('GET', '/')).s, 200); assert.equal(calls.length, c0); await F.stop(); F = await front(cport, D); });
  t('family lock on: an unknown device gets nothing, not in an outage either; a known one goes on', async () => { Object.assign(env, { FAMILY_SIGN: 's', FAMILY_CODE: '1234' }); const pr = await F.ask('POST', '/api/pair', { b: '{"code":"1234","label":"x"}' }); assert.equal(pr.s, 200); const cookie = pr.h['set-cookie'][0].split(';')[0]; DB.raw.exec("INSERT OR REPLACE INTO meta(k,v) VALUES('fam_enforce','1'),('fam_enforce_at','1')");
    assert.equal((await F.ask('GET', P)).s, 401); assert.equal((await F.ask('GET', P, { h: { cookie } })).s, 200); mode = '404'; await wait(300); assert.equal((await F.ask('GET', P)).s, 503); assert.equal((await F.ask('GET', P, { h: { cookie } })).s, 200);
    const s = (await F.ask('GET', P, { h: { cookie } })).j(); s.n = 900; s.setT = 9e12; assert.equal((await F.ask('PUT', P, { b: JSON.stringify(s) })).s, 503); assert.equal((await F.ask('PUT', P, { b: JSON.stringify(s), h: { cookie } })).s, 200); mode = 'ok'; await wait(500); assert.equal((await F.ask('GET', P, { h: { cookie } })).j().n, 900); assert.equal(JSON.parse(DB.raw.prepare('SELECT data FROM famsave').get().data).n, 900); });
  // #6257 the family devices switch: the server copy is a device of its own and has to be connected like the others
  const lock = on => DB.raw.exec(`INSERT OR REPLACE INTO meta(k,v) VALUES('fam_enforce','${on ? 1 : 0}'),('fam_enforce_at','1')`), note = () => (DB.raw.prepare("SELECT ok FROM famuse WHERE dev='server'").get() || {}).ok;
  const here = d => JSON.parse(fs.readFileSync(path.join(d, 'save/now.json'), 'utf8')).n;
  const setup = code => new Promise(ok => { const c = spawn('python3', [path.join(__dirname, 'setup.py'), 'pair'], { env: { ...process.env, GAME_PORT: String(F.port), GAME_BASE: path.join(TMP, 'game') } }); let out = ''; c.stdout.on('data', d => { out += d; }); c.stderr.on('data', d => { out += d; }); c.on('exit', rc => ok({ rc, out })); c.stdin.end(code + '\n'); });      // the command the owner runs on the server
  const phone = async () => (await direct('POST', '/api/pair', '{"code":"1234","label":"phone"}')).headers.getSetCookie()[0].split(';')[0];
  const change = async (ck, k) => { const o = await (await direct('GET', P, undefined, { cookie: ck })).json(); o.n = k; assert.equal((await direct('PUT', P, JSON.stringify(o), { cookie: ck, 'x-game-dev': 'mumsphone.phone' })).status, 200, 'the change on the old address'); };
  t('#6257 lock on: the server copy keeps getting the save, with the connection it saw pass, also after a restart', async () => { await F.stop(); F = await front(cport, D, { T_COPY: '200' });
    await change(await phone(), 901); await until(() => here(D) === 901, 'the copy'); assert.equal(fs.statSync(path.join(D, 'save/fam.key')).mode & 0o777, 0o600);
    assert.equal((await F.ask('GET', P)).s, 401, 'a device that is not connected never gets the save on the connection of the server'); await F.stop(); });
  const D2 = path.join(TMP, 'data2'); let cookie2;
  t('#6257 a server copy that is not connected yet is noted, and one connect call on the server connects it', async () => { lock(false); DB.raw.exec('DELETE FROM famuse'); F = await front(cport, D2, { T_COPY: '200' });
    await until(() => note() === 0, 'noted as not connected');
    const bad = await setup('9999'); assert.equal(bad.rc, 1); assert.match(bad.out, /STOP .*code is wrong/); assert.equal(note(), 0);
    const r = await setup('1234'); assert.equal(r.rc, 0, r.out); assert.match(r.out, /OK .*connected/); assert(!r.out.includes('1234'));
    assert.equal(DB.raw.prepare("SELECT label FROM famdev WHERE label='server'").get().label, 'server');
    await until(() => note() === 1, 'noted as connected'); lock(true); cookie2 = await phone(); await change(cookie2, 902); await until(() => here(D2) === 902, 'the copy with the lock on'); });
  t('#6257 lock on: play log batches kept here during an outage go up with the connection of the server', async () => { lock(false); mode = '404'; await wait(300);
    assert.equal((await F.ask('POST', '/api/log', { b: JSON.stringify({ fam: FAM, sid: 'sesslocked', ev: [{ i: 1, k: 'tap', t: Date.now() }] }) })).s, 200); lock(true); mode = 'ok';
    await until(async () => !(await F.health()).log, 'the batch'); assert.equal(DB.raw.prepare("SELECT count(*) AS n FROM evlog WHERE sid='sesslocked'").get().n, 1); });
  t('#6257 undo: the copy goes on, and an unknown device is served again, in an outage too', async () => { lock(false); await change('', 903); await until(() => here(D2) === 903, 'the copy'); assert.equal((await F.ask('GET', P)).s, 200); mode = '404'; await wait(300); assert.equal((await F.ask('GET', P)).s, 200); mode = 'ok'; await wait(300); });
  let bad = 0; for (const [name, f] of tests) try { await f(); console.log('ok  ', name); } catch (e) { bad++; console.log('FAIL', name, '\n    ', String(e.stack || e).split('\n').slice(0, 4).join('\n     ')); mode = 'ok'; await wait(300); }
  for (const c of kids) c.kill(); cf.closeAllConnections(); cf.close(); fs.rmSync(TMP, { recursive: true, force: true }); console.log(bad ? `${bad} of ${tests.length} FAILED` : `all ${tests.length} passed`); process.exit(bad ? 1 : 0);
})();
