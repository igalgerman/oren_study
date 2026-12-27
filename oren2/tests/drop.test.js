// #2240 private file drop: the Factory writes (DROP_WRITE_KEY), the Dot reads (DOT_READ_KEY), owner-only. Synthetic documents only. Worker bundle + fake D1, no browser.
const L = require('./lib');
const path = require('path');
const { DatabaseSync } = require('node:sqlite');
const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
function fakeD1() {
  const db = new DatabaseSync(':memory:');
  const st = sql => { let a = []; return { bind(...x) { a = x; return this; },
    async run() { const r = db.prepare(sql).run(...a); return { meta: { changes: r.changes } }; },
    async all() { return { results: db.prepare(sql).all(...a) }; }, async first() { return db.prepare(sql).get(...a) || null; } }; };
  return { db, prepare: st, exec: async sql => { db.exec(sql); } };
}
(async () => {
  const m = L.site(await import(require('url').pathToFileURL(path.join(L.ROOT, 'cf', 'dist', '_worker.js')).href));
  const kv = new Map(); const KV = { get: async k => kv.get(k) || null, put: async (k, v) => { kv.set(k, v); }, delete: async k => { kv.delete(k); }, list: async () => ({ keys: [] }) };
  const D1 = fakeD1(), DK = 'dotk_' + 'd'.repeat(40), WK = 'dropw_' + 'w'.repeat(40);
  const env = { DIAG_KEY: 'sekret', DOT_READ_KEY: DK, DROP_WRITE_KEY: WK, SAVES: KV, DB: D1 };
  const f = (u, o, e = env) => m.default.fetch(new Request('https://oren.test' + u, o), e);
  const W = { 'x-drop-key': WK }, R = { authorization: 'Bearer ' + DK };
  const DOC = 'SYNTHETIC-DOC-2240 line one\nשורה שתיים';
  const put = (n, body, h = W, e = env) => f('/api/drop/' + n, { method: 'PUT', headers: h, body }, e);
  // write then read back
  ok('Factory writes a synthetic document (200)', (await put('test-report', DOC)).status === 200);
  { const r = await f('/api/drop/test-report', { headers: R }); const t = await r.text();
    ok('the Dot reads it back unchanged, no-store, text', r.status === 200 && t === DOC && r.headers.get('cache-control') === 'no-store' && /text\/plain/.test(r.headers.get('content-type')), String(r.status)); }
  // owner-only: no key / wrong key / other keys
  ok('read without a key = 401', (await f('/api/drop/test-report')).status === 401);
  ok('read with the parent key or the write key = 401 (separate keys)', (await f('/api/drop/test-report', { headers: { 'x-admin-key': 'sekret' } })).status === 401
    && (await f('/api/drop/test-report', { headers: { authorization: 'Bearer ' + WK } })).status === 401);
  ok('the key in the URL is refused', (await f('/api/drop/test-report?key=' + DK)).status === 401);
  ok('write without / with the Dot read key = refused (the Dot is read-only)', (await put('x1', DOC, {})).status === 401 && (await put('x2', DOC, R)).status === 403);
  ok('write with the Dot key in x-drop-key = 401', (await put('x3', DOC, { 'x-drop-key': DK })).status === 401);
  ok('write key unset or under 32 chars = every write refused', (await put('x4', DOC, W, { ...env, DROP_WRITE_KEY: undefined })).status === 401 && (await put('x4', DOC, { 'x-drop-key': 'short' }, { ...env, DROP_WRITE_KEY: 'short' })).status === 401);
  ok('the Dot key cannot list (no /api/drop index), delete or write', (await f('/api/drop', { headers: R })).status !== 200
    && (await f('/api/drop/test-report', { method: 'DELETE', headers: R })).status === 403 && (await f('/api/drop/test-report', { headers: R })).status === 200);
  // validation
  ok('bad name rejected (400)', (await put('Bad Name!', DOC)).status === 400 && (await put('a%2Fb', DOC)).status === 400 && (await put('UPPER', DOC)).status === 400);
  ok('empty and oversized body rejected (400 / 413)', (await put('e1', '')).status === 400 && (await put('big', 'a'.repeat(300000))).status === 413);
  ok('missing document = 404', (await f('/api/drop/nope', { headers: R })).status === 404);
  // replace + expiry + delete
  await put('test-report', 'second version'); ok('a second write replaces the first', (await (await f('/api/drop/test-report', { headers: R })).text()) === 'second version');
  D1.db.exec('UPDATE drop_files SET at=at-8*86400000'); ok('a document older than 7 days is gone (404) and removed', (await f('/api/drop/test-report', { headers: R })).status === 404 && D1.db.prepare('SELECT count(*) c FROM drop_files').get().c === 0);
  await put('del1', DOC); ok('Factory deletes (undo): then 404', (await f('/api/drop/del1', { method: 'DELETE', headers: W })).status === 200 && (await f('/api/drop/del1', { headers: R })).status === 404);
  // nothing from the document in any log / audit row
  { const logs = []; const o = console.log; console.log = (...a) => logs.push(a.join(' ')); await put('lg1', DOC); await f('/api/drop/lg1', { headers: R }); console.log = o;
    const audit = JSON.stringify(D1.db.prepare('SELECT * FROM dot_audit').all());
    ok('no document text in the console log or the audit table; the read is audited (route only)', !logs.join('\n').includes('SYNTHETIC') && !audit.includes('SYNTHETIC') && /api\/drop\/lg1/.test(audit)); }
  ok('the page itself never links the drop', !(await (await f('/')).text()).includes('/api/drop'));
  L.finish('drop', res);
})().catch(e => { console.error(e); process.exit(1); });
