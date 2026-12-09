// #3133 test-only switch: a browser profile with the flag 'oren4-testsave' (a 32-hex test id) syncs the TEST save instead of the family save,
// only on localhost or a pr-<n> preview host. The family site ignores the flag. Shows pause + resume receipts going seen -> applied.
// clock-ok: the page and the worker both run on the real clock, so the day string is read from it (a fixed clock would split them).
const L = require('./lib');
const { DatabaseSync } = require('node:sqlite');
const http = require('http'), fs = require('fs'), path = require('path'); const { chromium } = require('playwright'); const sleep = ms => new Promise(r => setTimeout(r, ms));
const PUB = path.join(L.ROOT, 'cf', 'public'), FAM = 'a0'.repeat(16), TEST = '7e577e577e577e577e577e577e577e57', HITS = [];
const d0 = new Date(), day = d0.getFullYear() + '-' + String(d0.getMonth() + 1).padStart(2, '0') + '-' + String(d0.getDate()).padStart(2, '0'), now = Date.now();
function fakeD1() {
  const db = new DatabaseSync(':memory:');
  const st = sql => { let a = []; return { bind(...x) { a = x; return this; },
    async run() { const r = db.prepare(sql).run(...a); return { meta: { last_row_id: Number(r.lastInsertRowid), changes: r.changes } }; },
    async all() { return { results: db.prepare(sql).all(...a) }; }, async first() { return db.prepare(sql).get(...a) || null; } }; };
  return { db, prepare: st, exec: async sql => { db.exec(sql); } };
}
const TOK = 'tok-' + 'x'.repeat(40), SITE = 'https://site.test';
const kv = new Map(); const KVS = { get: async k => kv.get(k) || null, put: async (k, v) => { kv.set(k, v); }, delete: async k => { kv.delete(k); }, list: async () => ({ keys: [] }) };
const env = { MCP_TOKEN: TOK, MCP_RATE: 1e5, MCP_WRITES: 1e5, SAVES: KVS, DB: fakeD1() };
let worker; const srv = http.createServer((q, r) => {
  const m = /^\/api\/save\/([a-f0-9]{32})$/.exec(q.url);
  if (m) { HITS.push(q.method + ' ' + m[1]); let b = ''; q.on('data', c => b += c); q.on('end', async () => {
    const w = await worker.default.fetch(new Request(SITE + q.url, { method: q.method, headers: { 'content-type': 'application/json', origin: SITE }, body: q.method === 'GET' || q.method === 'HEAD' ? undefined : b }), env);
    r.writeHead(w.status, { 'content-type': 'application/json' }); r.end(Buffer.from(await w.arrayBuffer())); }); return; }
  if (q.url === '/api/diag' || q.url.startsWith('/api/log')) { r.end('{"ok":true}'); return; }
  const f = path.join(PUB, q.url === '/' ? 'index.html' : q.url.split('?')[0].split('#')[0]); if (fs.existsSync(f)) r.end(fs.readFileSync(f)); else { r.writeHead(404); r.end(); } }).listen(0);
const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
// the page's /api/save/<id> keeps a test save in the saves table (worker kvGet); read it the same way
const getSave = id => { let r = null; try { r = env.DB.db.prepare('SELECT data FROM saves WHERE id=?').get(id); } catch (e) {} return r ? r.data : kv.get(id); };
const rc = () => { const s = getSave(TEST); return s ? ((JSON.parse(s).set || {}).rcpt || {}) : {}; };
let n = 0;
const call = async (name) => { const r = await worker.default.fetch(new Request(SITE + '/api/mcp', { method: 'POST', headers: { 'content-type': 'application/json', authorization: 'Bearer ' + TOK, 'x-test-profile': 'test' }, body: JSON.stringify({ jsonrpc: '2.0', id: ++n, method: 'tools/call', params: { name, arguments: {} } }) }), env);
  const j = await r.json(); const t = j.result.content[0].text; let o = {}; try { o = JSON.parse(t); } catch (e) {} return { err: !!j.result.isError, text: t, j: o }; };
(async () => { worker = await import(require('url').pathToFileURL(path.join(L.ROOT, 'cf', 'dist', '_worker.js')).href); env.DB.db.exec('CREATE TABLE IF NOT EXISTS famsave(id TEXT PRIMARY KEY, data TEXT, updated INTEGER)');
  const b = await chromium.launch();
  const open = async (flag, url) => { const P = await (await b.newContext({ viewport: { width: 1366, height: 768 } })).newPage();
    await P.addInitScript(([f, d]) => { window.__fast = true; window.__famTick = 200; window.__famGap = 0; try { if (f) { localStorage.setItem('oren4-testsave', f); localStorage.setItem('oren4-played', d); } } catch (e) {} }, [flag, day]);
    await P.goto(url); await P.waitForFunction(() => window.OREN && window.OREN.family, null, { timeout: 20000 }); await sleep(800); return P; };
  const base = 'http://localhost:' + srv.address().port + '/';
  // family site: the flag is ignored
  const P0 = await (await b.newContext()).newPage(); await P0.route('https://oren-game.pages.dev/**', r => r.fulfill({ status: 200, contentType: 'text/html', body: fs.readFileSync(path.join(PUB, 'index.html')) }));
  await P0.route('https://oren-game.pages.dev/api/**', r => { const m = /\/api\/save\/([a-f0-9]{32})/.exec(r.request().url()); if (m) HITS.push(r.request().method() + ' ' + m[1]); r.fulfill({ status: 404, body: '{}' }); });
  await P0.addInitScript(f => { window.__fast = true; try { localStorage.setItem('oren4-testsave', f); } catch (e) {} }, TEST);
  await P0.goto('https://oren-game.pages.dev/'); await sleep(2500);
  ok('family host ignores the flag: reads the family save only', HITS.length > 0 && HITS.every(h => h.endsWith(FAM)), HITS.join());
  await P0.context().close(); HITS.length = 0;
  // test profile on localhost: the TEST save is read and written, the family save never
  kv.set(TEST, JSON.stringify({ v: 4, smoke: true, t: now, setT: 1, time: { [day]: 600 }, set: { lim: { daily: 30, bed: 0 } } }));
  const P = await open(TEST, base); await sleep(800);
  ok('flagged profile syncs the TEST save', HITS.some(h => h.endsWith(TEST)), HITS.join());
  ok('flagged profile never touches the family save', !HITS.some(h => h.endsWith(FAM)), HITS.join());
  // pause and resume made through the real worker, TEST profile (x-test-profile: test)
  const p = await call('pause_today'); ok('pause through the TEST MCP profile: receipt sent', !p.err && p.j.state === 'sent' && !!p.j.id, p.text);
  let t0 = Date.now(); const pid = p.j.id; while (Date.now() - t0 < 20000 && !(rc()[pid] && rc()[pid].s === 'applied')) await sleep(300);
  ok('pause: the tab takes it, receipt seen then applied', rc()[pid] && rc()[pid].s === 'applied' && !!rc()[pid].seen && !!rc()[pid].ap, JSON.stringify(rc()[pid]));
  const r = await call('resume_today'); ok('resume through the TEST MCP profile: receipt sent', !r.err && r.j.state === 'sent' && !!r.j.id, r.text);
  t0 = Date.now(); const rid = r.j.id; while (Date.now() - t0 < 20000 && !(rc()[rid] && rc()[rid].s === 'applied')) await sleep(300);
  ok('resume: the tab takes it, receipt applied', rc()[rid] && rc()[rid].s === 'applied' && !!rc()[rid].seen, JSON.stringify(rc()[rid]));
  ok('family save still untouched after the whole run', !HITS.some(h => h.endsWith(FAM)));
  await b.close(); srv.close(); L.finish('testsave', res); })();
