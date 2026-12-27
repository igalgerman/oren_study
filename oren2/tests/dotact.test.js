// #2807 the Dot's production entry: POST /api/dot/act, pause_today / resume_today ONLY, on the family save, NO one-time code, behind a switch the owner script sets
// (Pages variable DOT_ACT_ON) and the Dot's own key DOT_READ_KEY. Worker bundle + fake KV/D1 (synthetic saves only), the device code (core.html paRcpt) as shipped.
const L = require('./lib');
const path = require('path'), fs = require('fs');
const { DatabaseSync } = require('node:sqlite');
const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
function fakeD1() {
  const db = new DatabaseSync(':memory:');
  const st = sql => { let a = []; return { bind(...x) { a = x; return this; },
    async run() { const r = db.prepare(sql).run(...a); return { meta: { last_row_id: Number(r.lastInsertRowid), changes: r.changes } }; },
    async all() { return { results: db.prepare(sql).all(...a) }; }, async first() { return db.prepare(sql).get(...a) || null; } }; };
  return { db, prepare: st, exec: async sql => { db.exec(sql); } };
}
(async () => {
  const m = await import(require('url').pathToFileURL(path.join(L.ROOT, 'cf', 'dist', '_worker.js')).href);
  const kv = new Map(); const KV = { get: async k => kv.get(k) || null, put: async (k, v) => { kv.set(k, v); }, delete: async k => { kv.delete(k); }, list: async () => ({ keys: [] }) };
  const DK = 'dotk_' + 'd'.repeat(40), TOK = 'tok-' + 'x'.repeat(40);
  const env = { DOT_READ_KEY: DK, DOT_ACT_ON: '1', MCP_TOKEN: TOK, MCP_RATE: 1e5, MCP_WRITES: 1e5, SAVES: KV, DB: fakeD1() };
  const FAM = 'a0'.repeat(16), TEST = '7e577e577e577e577e577e577e577e57', now = Date.now(), day = new Date(now).toISOString().slice(0, 10);
  const PREV = { d: day, min: 99, add: 1 };
  const mk = today => JSON.stringify({ v: 4, gems: 1, t: now, setT: 1, time: { [day]: 600 }, set: { pw: 'SECRET-PW', lim: { daily: 60, bed: 0, today } } });
  const TESTSAVE = JSON.stringify({ v: 4, smoke: true, t: now, setT: 1, time: { [day]: 600 }, set: { lim: { daily: 30, bed: 0, today: { d: day, min: 45 } } } });
  kv.set(FAM, mk(PREV)); kv.set(TEST, TESTSAVE);
  const D = env.DB.db; D.exec('CREATE TABLE IF NOT EXISTS famsave(id TEXT PRIMARY KEY, data TEXT, updated INTEGER)');
  const T = id => id === FAM ? 'famsave' : 'saves';   // #6143 the TEST save lives in saves, like the TEST page's
  const get = id => { let r = null; try { r = D.prepare('SELECT data FROM ' + T(id) + ' WHERE id=?').get(id); } catch (e) {} return r ? r.data : kv.get(id); };
  const put = (id, v) => D.prepare('INSERT INTO ' + T(id) + '(id,data,updated) VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET data=excluded.data').run(id, v, Date.now());
  const save = () => JSON.parse(get(FAM));
  const rows = () => { try { return D.prepare('SELECT method, route, ok FROM dot_audit ORDER BY id').all(); } catch (e) { return []; } };
  const act = async (body, o = {}) => { const h = { 'content-type': 'application/json' }; const k = 'key' in o ? o.key : DK; if (k) h.authorization = 'Bearer ' + k; Object.assign(h, o.h || {});
    const r = await m.default.fetch(new Request('https://site.test/api/dot/act', { method: o.method || 'POST', headers: h, body: o.method === 'GET' ? undefined : (typeof body === 'string' ? body : JSON.stringify(body)) }), env);
    const t = await r.text(); let j = {}; try { j = JSON.parse(t); } catch (e) {} return { st: r.status, t, j }; };
  const src = fs.readFileSync(path.join(L.ROOT, 'core.html'), 'utf8'); const a = src.indexOf('/*PA_RCPT*/'), b = src.indexOf('/*/PA_RCPT*/');
  const { paRcpt } = new Function(src.slice(a, b) + '; return {paRcpt};')();

  // 1. the switch is off by default: nothing is wired until the owner script sets DOT_ACT_ON
  delete env.DOT_ACT_ON; const before = get(FAM), n0 = rows().length;
  let x = await act({ action: 'pause_today' });
  ok('switch off: the route refuses (403) and the family save is untouched', x.st === 403 && get(FAM) === before, x.st);
  ok('switch off: one audit row, refused', rows().length - n0 === 1 && rows().slice(-1)[0].ok === 0 && rows().slice(-1)[0].route === '/api/dot/act', JSON.stringify(rows().slice(n0)));
  env.DOT_ACT_ON = '1';

  // 2. the key: none or wrong = 401, nothing changes, the key never works as MCP_TOKEN or in other places
  const n1 = rows().length;
  for (const k of [null, 'wrong-' + 'k'.repeat(40), TOK]) { x = await act({ action: 'pause_today' }, { key: k }); ok('key "' + (k ? k.slice(0, 6) : 'none') + '" is refused 401, family save untouched', x.st === 401 && get(FAM) === before, x.st); }
  ok('the Dot key still does not open /api/mcp (403)', (await m.default.fetch(new Request('https://site.test/api/mcp', { method: 'POST', headers: { authorization: 'Bearer ' + DK, 'content-type': 'application/json' }, body: '{}' }), env)).status === 403);
  x = await act({ action: 'pause_today' }, { method: 'GET' }); ok('GET on the route is refused (403)', x.st === 403 && get(FAM) === before, x.st);
  ok('the MCP token does not become a Dot key: no row says ok for it', rows().slice(n1).filter(r => r.route === 'dot:pause_today').length === 0);

  // 3. pause: no one-time code, the family save, a receipt, ONE audit row
  const n2 = rows().length;
  x = await act({ action: 'pause_today' });
  ok('pause works with the Dot key alone (no code): 200, state sent, an id', x.st === 200 && x.j.ok === true && x.j.state === 'sent' && !!x.j.id, x.t);
  ok('the pause changed the FAMILY save: today = minutes played', save().set.lim.today.min === 10 && save().set.lim.today.d === day);
  ok('receipt is stored as sent', save().set.rcpt[x.j.id].s === 'sent');
  ok('the TEST save was never touched', get(TEST) === TESTSAVE);
  ok('pause = exactly one audit row dot:pause_today ok', rows().slice(n2).map(r => r.route + ':' + r.ok).join() === 'dot:pause_today:1', JSON.stringify(rows().slice(n2)));
  ok('the answer holds no password, save field or child data', !/SECRET-PW|gems|time|set"/.test(x.t) && Object.keys(x.j).sort().join() === 'id,ok,state', x.t);
  const S = save(); paRcpt(S.set, day, now + 1000); put(FAM, JSON.stringify(S));
  ok('the device makes the receipt applied', save().set.rcpt[x.j.id].s === 'applied');

  // 4. resume puts back the EXACT previous value; a second resume has nothing to resume
  const n3 = rows().length;
  const r = await act({ action: 'resume_today' });
  ok('resume: 200, state sent, new id', r.st === 200 && r.j.state === 'sent' && r.j.id !== x.j.id, r.t);
  ok('the previous value is back exactly, no leftover marker', JSON.stringify(save().set.lim.today) === JSON.stringify(PREV) && !save().set.mcpPrev && save().set.lim.daily === 60);
  ok('resume = exactly one audit row dot:resume_today ok', rows().slice(n3).map(q => q.route + ':' + q.ok).join() === 'dot:resume_today:1', JSON.stringify(rows().slice(n3)));
  const again = await act({ action: 'resume_today' });
  ok('a resume with nothing to resume is refused (409) and audited as refused', again.st === 409 && JSON.stringify(save().set.lim.today) === JSON.stringify(PREV) && rows().slice(-1)[0].route === 'dot:resume_today' && rows().slice(-1)[0].ok === 0, again.t);

  // 5. only these two actions: everything else is refused, changes nothing, one audit row each (no params)
  const cur = get(FAM), n4 = rows().length;
  const bad = [{ action: 'send_message', text: 'hi' }, { action: 'change_plan', op: 'reset' }, { action: 'send_reminder', kind: 'water' }, { action: 'get_progress' }, { action: 'delete' }, { action: '' }, {}, { tool: 'pause_today' }, [], 'not json'];
  for (const q of bad) { const y = await act(q); ok('refused 400: ' + JSON.stringify(q).slice(0, 40), y.st === 400 && get(FAM) === cur, y.st); }
  ok('every refused call is one audit row, route dot:other, ok 0', rows().slice(n4).length === bad.length && rows().slice(n4).every(q => q.route === 'dot:other' && q.ok === 0), JSON.stringify(rows().slice(n4)));
  ok('the audit has no params or body: only method, route, ok', Object.keys(rows()[0]).sort().join() === 'method,ok,route');

  // 6. the TEST header does not redirect this route: it is the family save only
  x = await act({ action: 'pause_today' }, { h: { 'x-test-profile': 'test' } });
  ok('x-test-profile is ignored: the family save changed, the TEST save did not', x.st === 200 && save().set.lim.today.min === 10 && get(TEST) === TESTSAVE, x.t);
  await act({ action: 'resume_today' }); ok('resume again restores the exact value', JSON.stringify(save().set.lim.today) === JSON.stringify(PREV));

  // 7. revoke: (a) the switch off removes the live route, (b) deleting the Dot key kills it, (c) both leave the save alone
  const cur2 = get(FAM), n5 = rows().length;
  delete env.DOT_ACT_ON;
  for (const act1 of ['pause_today', 'resume_today']) { x = await act({ action: act1 }); ok('revoked (switch off): ' + act1 + ' is refused', x.st === 403 && get(FAM) === cur2, x.st); }
  ok('revoked calls are audited as refused', rows().slice(n5).length === 2 && rows().slice(n5).every(q => q.ok === 0));
  env.DOT_ACT_ON = '1'; const k0 = env.DOT_READ_KEY; delete env.DOT_READ_KEY;
  x = await act({ action: 'pause_today' }); ok('revoked (Dot key deleted): the same call is refused 401', x.st === 401 && get(FAM) === cur2, x.st);
  env.DOT_READ_KEY = k0; x = await act({ action: 'pause_today' }); ok('access granted again: pause works', x.st === 200); await act({ action: 'resume_today' });
  ok('through all of this the save ends exactly as it began', JSON.stringify(save().set.lim.today) === JSON.stringify(PREV) && save().set.pw === 'SECRET-PW');

  // 8. the old routes keep their rules (the Dot key never writes elsewhere)
  for (const [mth, p] of [['PUT', '/api/log/health'], ['POST', '/api/log'], ['GET', '/api/diag'], ['GET', '/api/log/dot-audit'], ['POST', '/api/dot/other']]) {
    const y = await m.default.fetch(new Request('https://site.test' + p, { method: mth, headers: { authorization: 'Bearer ' + DK }, body: mth === 'GET' ? undefined : '{}' }), env); ok('the Dot key on ' + mth + ' ' + p + ' is still refused (403)', y.status === 403, y.status); }
  L.finish('dotact', res);
})().catch(e => { console.log(res.join('\n')); console.log('FAIL crashed — ' + e.stack); console.log('RESULT dotact 0 1'); process.exitCode = 1; });
