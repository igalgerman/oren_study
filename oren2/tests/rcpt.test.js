// #2619 pause/resume proof on the TEST profile: pause then resume produce the three receipts (sent -> seen -> applied) and restore the prior state;
// the TEST profile never reads or writes the real family save. Worker bundle + fake KV/D1, and the device code (core.html paRcpt) run as shipped.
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
  const TOK = 'tok-' + 'x'.repeat(40), env = { MCP_TOKEN: TOK, MCP_RATE: 1e5, MCP_WRITES: 1e5, SAVES: KV, DB: fakeD1() };
  const FAM = 'a0'.repeat(16), TEST = '7e577e577e577e577e577e577e577e57', now = Date.now(), day = new Date(now).toISOString().slice(0, 10);
  const REAL = JSON.stringify({ v: 4, gems: 1, t: now, setT: 1, time: { [day]: 600 }, set: { pw: 'X', lim: { daily: 60, bed: 0, today: { d: day, min: 99, add: 1 } } } });
  const PREV = { d: day, min: 45 };
  kv.set(FAM, REAL); kv.set(TEST, JSON.stringify({ v: 4, smoke: true, t: now, setT: 1, time: { [day]: 600 }, set: { lim: { daily: 30, bed: 0, today: PREV } } }));
  let n = 0;
  const call = async (name, prof = 'test') => { const h = { 'content-type': 'application/json', authorization: 'Bearer ' + TOK }; if (prof) h['x-test-profile'] = prof;
    const r = await m.default.fetch(new Request('https://site.test/api/mcp', { method: 'POST', headers: h, body: JSON.stringify({ jsonrpc: '2.0', id: ++n, method: 'tools/call', params: { name, arguments: {} } }) }), env);
    const j = await r.json(); const t = j.result.content[0].text; return { err: !!j.result.isError, text: t, j: (() => { try { return JSON.parse(t); } catch (e) { return {}; } })() }; };
  const D = env.DB.db; D.exec('CREATE TABLE IF NOT EXISTS famsave(id TEXT PRIMARY KEY, data TEXT, updated INTEGER)');
  const get = id => { const r = D.prepare('SELECT data FROM famsave WHERE id=?').get(id); return r ? r.data : kv.get(id); };
  const put = (id, v) => D.prepare('INSERT INTO famsave(id,data,updated) VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET data=excluded.data').run(id, v, Date.now());
  const save = () => JSON.parse(get(TEST));
  // the device code as shipped in core.html (the block between the markers)
  const src = fs.readFileSync(path.join(L.ROOT, 'core.html'), 'utf8'); const a = src.indexOf('/*PA_RCPT*/'), b = src.indexOf('/*/PA_RCPT*/');
  ok('core.html has the device receipt code', a > 0 && b > a);
  const { paRcpt, rcptJoin } = new Function(src.slice(a, b) + '; return {paRcpt, rcptJoin};')();

  const p = await call('pause_today');
  ok('pause on the test profile: receipt id and state sent', !p.err && p.j.state === 'sent' && !!p.j.id, p.text);
  ok('after the pause only "sent" is stored (nothing seen yet)', save().set.rcpt[p.j.id].s === 'sent');
  ok('the pause changed the test save: today = what was played', save().set.lim.today.min === 10);
  const S = save(); paRcpt(S.set, day, now + 1000); put(TEST, JSON.stringify(S));
  ok('pause receipt is applied on the device', save().set.rcpt[p.j.id].s === 'applied' && !!save().set.rcpt[p.j.id].seen && !!save().set.rcpt[p.j.id].ap, JSON.stringify(save().set.rcpt[p.j.id]));
  const r = await call('resume_today');
  ok('resume: receipt sent', !r.err && r.j.state === 'sent' && r.j.id !== p.j.id, r.text);
  const S2 = save(); paRcpt(S2.set, day, now + 2000); put(TEST, JSON.stringify(S2));
  const rc = save().set.rcpt;
  ok('resume receipt is applied on the device', rc[r.j.id].s === 'applied');
  ok('both receipts keep the three states, only id/action/state/times (no kid data)', Object.keys(rc[p.j.id]).sort().join() === 'a,ap,id,s,seen,t');
  ok('prior state restored exactly', JSON.stringify(save().set.lim.today) === JSON.stringify(PREV) && save().set.lim.daily === 30 && !save().set.mcpPrev);
  // a receipt whose effect is not visible stays seen (never applied on a guess)
  { const set = { lim: { today: null }, rcpt: { x: { id: 'x', a: 'pause_today', s: 'sent', t: now } } }; paRcpt(set, day, now);
    ok('no visible effect = seen, not applied', set.rcpt.x.s === 'seen'); }

  // two copies at equal setT: the kid's device stamped applied, the parent's copy still says sent -> the join keeps applied (both directions, idempotent)
  { const kid = { x: { id: 'x', a: 'pause_today', s: 'applied', t: 5, seen: 6, ap: 7 } }, par = { x: { id: 'x', a: 'pause_today', s: 'sent', t: 5 }, y: { id: 'y', a: 'resume_today', s: 'sent', t: 9 } };
    const j1 = rcptJoin(par, kid), j2 = rcptJoin(kid, par);
    ok('join: applied survives a parent copy that still says sent (both directions)', j1.x.s === 'applied' && j1.x.ap === 7 && j2.x.s === 'applied' && j2.x.seen === 6);
    ok('join: a receipt only one copy has is kept; joining twice changes nothing', j1.y.s === 'sent' && JSON.stringify(rcptJoin(j1, j1)) === JSON.stringify(j1));
    const many = {}; for (let i = 0; i < 30; i++) many['r' + i] = { id: 'r' + i, a: 'pause_today', s: 'sent', t: i }; ok('join keeps the newest 20', Object.keys(rcptJoin(many, null)).length === 20); }
  ok('mergeIn joins receipts and uploads the stamp at once', /rcptJoin\(mineRc/.test(src) && /paRcpt\(save\.set[^;]*;[^\n]*cloudSave\(\)/.test(src));
  // isolation
  ok('the real family save is untouched by the test profile', get(FAM) === REAL);
  const real = await call('pause_today', null); ok('without the test header the real save is used (control)', !real.err && JSON.parse(get(FAM)).set.lim.today.min === 10);
  put(FAM, REAL);
  for (const t of D.prepare("SELECT name FROM sqlite_master WHERE type='table'").all()) { const c = D.prepare('PRAGMA table_info(' + t.name + ')').all().map(x => x.name); const k = ['id', 'k', 'dev'].find(x => c.includes(x)); if (k && t.name !== 'evlog') try { D.prepare('DELETE FROM ' + t.name + ' WHERE ' + k + '=?').run(TEST); } catch (e) {} } kv.delete(TEST); const none = await call('pause_today');
  ok('test profile with no test save: error, never falls back to the real save', none.err && get(FAM) === REAL, none.text);
  for (const t of ['get_day_summary', 'get_play_log']) { const x = await call(t); ok(t + ' refused on the test profile', x.err && /test profile/.test(x.text)); }
  // #2799 the TEST profile is the Dot's TEST-only entry: pause_today / resume_today ONLY, no code, revocable, every call audited, family save never touched
  { kv.set(TEST, JSON.stringify({ v: 4, smoke: true, t: now, setT: 1, time: { [day]: 600 }, set: { lim: { daily: 30, bed: 0, today: PREV } } })); D.prepare('DELETE FROM famsave WHERE id=?').run(TEST); put(FAM, REAL);
    const raw = async (body, prof) => { const h = { 'content-type': 'application/json', authorization: 'Bearer ' + TOK }; if (prof !== undefined) h['x-test-profile'] = prof;
      const r = await m.default.fetch(new Request('https://site.test/api/mcp', { method: 'POST', headers: h, body: JSON.stringify(body) }), env); return { st: r.status, j: await r.json() }; };
    const audit = () => { try { return D.prepare('SELECT route, ok FROM dot_audit ORDER BY id').all().filter(x => /^test:/.test(x.route)); } catch (e) { return []; } };
    const t0 = audit().length, before = get(TEST);
    const list = await raw({ jsonrpc: '2.0', id: 1, method: 'tools/list' }, 'test');
    ok('tools/list on the test profile shows only pause_today and resume_today', list.j.result.tools.map(x => x.name).sort().join() === 'pause_today,resume_today', JSON.stringify(list.j.result.tools.map(x => x.name)));
    for (const t of ['send_message', 'send_reminder', 'change_plan', 'get_progress', 'get_day_summary', 'get_play_log', 'no_such_tool']) {
      const x = await raw({ jsonrpc: '2.0', id: 2, method: 'tools/call', params: { name: t, arguments: { text: 'hi', kind: 'water', op: 'reset' } } }, 'test');
      ok('test profile refuses ' + t, x.j.result && x.j.result.isError && /test profile/.test(x.j.result.content[0].text), JSON.stringify(x.j)); }
    ok('refused tools changed nothing in the test save', get(TEST) === before);
    ok('every refused call is one audit row (no params)', audit().length - t0 === 7 && audit().slice(t0).every(x => x.route === 'test:other' && x.ok === 0), JSON.stringify(audit().slice(t0)));
    for (const prof of ['family', 'prod', 'TEST', '']) {
      const x = await raw({ jsonrpc: '2.0', id: 3, method: 'tools/call', params: { name: 'pause_today', arguments: {} } }, prof);
      ok('profile "' + prof + '" is refused (400), never the family save', x.st === 400 && get(FAM) === REAL && get(TEST) === before, x.st); }
    ok('a refused profile is one audit row each', audit().slice(t0 + 7).length === 4 && audit().slice(t0 + 7).every(x => x.route === 'test:profile' && x.ok === 0));
    const a1 = audit().length;
    const pa = await call('pause_today'), re = await call('resume_today');
    ok('pause and resume on the test profile work with no code and give receipts', !pa.err && pa.j.state === 'sent' && !re.err && re.j.state === 'sent');
    ok('previous TEST value restored exactly', JSON.stringify(save().set.lim.today) === JSON.stringify(PREV) && !save().set.mcpPrev);
    ok('each allowed call is one audit row', audit().slice(a1).map(x => x.route + ':' + x.ok).join() === 'test:pause_today:1,test:resume_today:1', JSON.stringify(audit().slice(a1)));
    const nr = await call('resume_today'); ok('a resume with nothing to resume is an error and audited as refused', nr.err && audit().slice(-1)[0].ok === 0);
    // revoke: MCP_TEST_OFF set -> both actions refused, nothing changes, still audited; unset -> works again
    env.MCP_TEST_OFF = '1'; const b2 = get(TEST), a2 = audit().length;
    for (const t of ['pause_today', 'resume_today']) { const x = await call(t); ok('revoked: ' + t + ' is refused', x.err && /revoked/.test(x.text), x.text); }
    ok('revoked: the test save is untouched, 2 refused audit rows', get(TEST) === b2 && audit().slice(a2).length === 2 && audit().slice(a2).every(x => x.ok === 0));
    ok('revoked test access does not touch the family route (no header still works)', !(await call('pause_today', null)).err); put(FAM, REAL);
    delete env.MCP_TEST_OFF; ok('access granted again: pause works', !(await call('pause_today')).err);
    ok('through all of this the family save was never changed', get(FAM) === REAL); }
  L.finish('rcpt', res);   // prints the RESULT line run.sh needs (without it the suite counts as failed)
})().catch(e => { console.log(res.join('\n')); console.log('FAIL crashed — ' + e.stack); console.log('RESULT rcpt 0 1'); process.exitCode = 1; });
