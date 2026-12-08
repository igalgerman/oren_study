// #2840 timed pause on the Dot TEST route (pause_timed): worker tool + device receipt + the kid's device puts the earlier limit back at resume_at by itself,
// bumping setT so a stale copy cannot undo it (two copies, real core.html mergeIn). Worker bundle + fake KV/D1, device code as shipped.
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
  const { paRcpt, rcptJoin, paResume } = new Function(src.slice(a, b) + '; return {paRcpt, rcptJoin, paResume};')();

  const putAll = S => { const j = JSON.stringify(S); put(TEST, j); kv.set(TEST, j); D.prepare('INSERT INTO saves(id,data,updated) VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET data=excluded.data').run(TEST, j, Date.now()); };
  const reset = () => { const j = JSON.stringify({ v: 4, smoke: true, t: now, setT: 1, time: { [day]: 600 }, set: { lim: { daily: 30, bed: 0, today: PREV } } }); kv.set(TEST, j); D.prepare('DELETE FROM famsave WHERE id=?').run(TEST); try { D.prepare('DELETE FROM saves WHERE id=?').run(TEST); } catch (e) {} put(FAM, REAL); delete env.MCP_TEST_OFF; };
  const callA = async (name, args, prof = 'test') => { const h = { 'content-type': 'application/json', authorization: 'Bearer ' + TOK }; if (prof) h['x-test-profile'] = prof;
    const r = await m.default.fetch(new Request('https://site.test/api/mcp', { method: 'POST', headers: h, body: JSON.stringify({ jsonrpc: '2.0', id: ++n, method: 'tools/call', params: { name, arguments: args || {} } }) }), env);
    const j = await r.json(); const t = j.result.content[0].text; return { err: !!j.result.isError, text: t, j: (() => { try { return JSON.parse(t); } catch (e) { return {}; } })() }; };
  const audit = () => { try { return D.prepare('SELECT route, ok FROM dot_audit ORDER BY id').all().filter(x => /^test:/.test(x.route)); } catch (e) { return []; } };
  const dev = t => { const S = save(); paRcpt(S.set, day, t, {}, {}, {}, {}); putAll(S); };
  const rc = id => save().set.rcpt[id];
  const listNames = async prof => { const h = { 'content-type': 'application/json', authorization: 'Bearer ' + TOK }; if (prof) h['x-test-profile'] = prof;
    const r = await m.default.fetch(new Request('https://site.test/api/mcp', { method: 'POST', headers: h, body: JSON.stringify({ jsonrpc: '2.0', id: 1, method: 'tools/list' }) }), env); return (await r.json()).result.tools.map(x => x.name); };

  // ---- worker: the tool exists on the TEST profile only, no code, bad minutes refused ----
  reset();
  ok('pause_timed is listed on the test profile', (await listNames('test')).includes('pause_timed'));
  ok('pause_timed is NOT listed on the family route and is refused there', !(await listNames(null)).includes('pause_timed') && /only on the test profile/.test((await callA('pause_timed', { minutes: 5 }, null)).text));
  ok('the family save is untouched by that refusal', get(FAM) === REAL);
  const b0 = get(TEST), a0 = audit().length;
  for (const bad of [0, 241, '5', 1.5, null, undefined]) { const x = await callA('pause_timed', bad === undefined ? {} : { minutes: bad }); ok('bad minutes ' + JSON.stringify(bad) + ' refused, nothing written', x.err && get(TEST) === b0); }
  ok('refused calls are audited as not ok', audit().slice(a0).length === 6 && audit().slice(a0).every(x => x.route === 'test:pause_timed' && x.ok === 0));

  // ---- a timed pause: receipt, the pause is today's limit = what he played, resume_at set, the earlier limit kept once ----
  const t0 = Date.now(), p1 = await callA('pause_timed', { minutes: 30 });
  const s1 = save();
  ok('pause_timed: receipt sent, no code', !p1.err && p1.j.state === 'sent' && !!p1.j.id, p1.text);
  ok('today = what he played (10 min), resume_at = now + 30 min, the earlier limit is kept', s1.set.lim.today.min === 10 && !s1.set.lim.today.add && s1.set.lim.resume_at >= t0 + 30 * 6e4 && s1.set.lim.resume_at <= Date.now() + 30 * 6e4 && JSON.stringify(s1.set.mcpPrev) === JSON.stringify({ d: day, v: PREV }), JSON.stringify(s1.set));
  ok('the receipt holds the resume time and no kid data', rc(p1.j.id).ra === s1.set.lim.resume_at && rc(p1.j.id).s === 'sent');
  dev(now + 1); ok('device receipt: applied when the pause is visible', rc(p1.j.id).s === 'applied' && !!rc(p1.j.id).seen && !!rc(p1.j.id).ap, JSON.stringify(rc(p1.j.id)));
  { const set = { lim: { today: PREV }, rcpt: { x: { id: 'x', a: 'pause_timed', s: 'sent', t: now } } }; paRcpt(set, day, now);
    ok('no visible pause (limit untouched) = seen, not applied', set.rcpt.x.s === 'seen');
    const set2 = { lim: { today: { d: day, min: 10 } }, mcpPrev: { d: day, v: null }, rcpt: { x: { id: 'x', a: 'pause_timed', s: 'sent', t: now } } }; paRcpt(set2, day, now);
    ok('a pause without a resume time is not a timed pause: seen, not applied', set2.rcpt.x.s === 'seen'); }

  // ---- exact undo before the timer: the earlier limit and no resume time ----
  const u1 = await callA('undo_action', { id: p1.j.id });
  ok('undo_action of a timed pause puts back the exact earlier limit and drops resume_at', !u1.err && JSON.stringify(save().set.lim.today) === JSON.stringify(PREV) && !('resume_at' in save().set.lim) && !save().set.mcpPrev, u1.text);
  dev(now + 2); ok('the undo receipt is applied by the device, the original is marked undone', rc(u1.j.id).s === 'applied' && !!rc(p1.j.id).un);
  ok('a second undo is refused', /already undone/.test((await callA('undo_action', { id: p1.j.id })).text));

  // ---- the other pause tools clear the timer; a second timed pause keeps the value from before the FIRST ----
  reset(); await callA('pause_timed', { minutes: 30 }); await callA('pause_timed', { minutes: 60 });
  ok('two timed pauses: the later time wins, the earlier limit is still the one from before the first', save().set.lim.resume_at > Date.now() + 59 * 6e4 && JSON.stringify(save().set.mcpPrev.v) === JSON.stringify(PREV));
  await callA('resume_today'); ok('resume_today puts the limit back and clears resume_at', JSON.stringify(save().set.lim.today) === JSON.stringify(PREV) && !('resume_at' in save().set.lim));
  reset(); await callA('pause_timed', { minutes: 30 }); await callA('pause_today');
  ok('a later pause_today (for the day) clears the timer: it does not end by itself', !('resume_at' in save().set.lim) && save().set.lim.today.min === 10);

  // ---- the device timer (pure): nothing before the time, the exact earlier limit at it, a grant after the pause stays ----
  { const mk = (today, ra) => ({ lim: { daily: 30, today, resume_at: ra }, mcpPrev: { d: day, v: PREV } });
    const a = mk({ d: day, min: 10 }, 1000); ok('paResume: before resume_at nothing changes', paResume(a, day, 999) === false && a.lim.resume_at === 1000 && !!a.mcpPrev);
    ok('paResume: at resume_at the exact earlier limit goes back and the pause is closed', paResume(a, day, 1000) === true && JSON.stringify(a.lim.today) === JSON.stringify(PREV) && !('resume_at' in a.lim) && !a.mcpPrev);
    ok('paResume is idempotent (a second call does nothing)', paResume(a, day, 5000) === false);
    const g = mk({ d: day, min: 40, add: 30, at: 7 }, 1000); paResume(g, day, 2000);
    ok('a grant given after the pause stays (only the timer is dropped)', g.lim.today.add === 30 && !('resume_at' in g.lim));
    const nul = { lim: { today: { d: day, min: 10 }, resume_at: 1 }, mcpPrev: { d: day, v: null } }; paResume(nul, day, 2);
    ok('an earlier "no limit" goes back as no limit', nul.lim.today === null);
    const old = { lim: { today: { d: 'y', min: 10 }, resume_at: 1 }, mcpPrev: { d: 'y', v: PREV } }; paResume(old, day, 2);
    ok('a pause of another day is not put back over today', old.lim.today.d === 'y' && !('resume_at' in old.lim)); }
  ok('the family route is untouched through all of this', get(FAM) === REAL);

  // ---- the kid's device, real core.html: it puts the limit back BY ITSELF (no parent device), bumps setT, and a stale copy cannot undo it ----
  const { chromium } = require('playwright'); const br = await chromium.launch(); const errs = [];
  try {
    const ctx = await br.newContext({ viewport: { width: 1366, height: 768 } });
    await ctx.addInitScript(() => { try { localStorage.clear(); } catch (e) {} window.__fast = true; window.__noFamily = true; });
    const pg = await ctx.newPage(); pg.on('pageerror', e => errs.push(e.message)); await pg.goto(L.URL); await L.noCoach(pg);
    const R = await pg.evaluate(async () => { const O = window.OREN, d = O.today(), T1 = Date.now() + 5000, PRE = { d, min: 45 };
      const paused = () => ({ lim: { daily: 30, bed: 0, today: { d, min: 10 }, resume_at: Date.now() + 1200 }, mcpPrev: { d, v: PRE } });
      const stale = { t: T1, setT: T1, set: paused() };                 // the parent's phone: still shows the pause
      O.mergeIn(JSON.parse(JSON.stringify(stale)));
      const got = { paused: JSON.stringify(O.save.set.lim.today) === JSON.stringify({ d, min: 10 }), has: !!O.save.set.lim.resume_at, setT0: +O.save.setT };
      const early = O.paResumeNow();
      await new Promise(r => setTimeout(r, 4500));                       // the 2 s tick of the game does it, nobody calls it
      const lim = O.save.set.lim, setT1 = +O.save.setT;
      const after = { today: JSON.stringify(lim.today), has: 'resume_at' in lim, prev: !!O.save.set.mcpPrev, setT1 };
      O.mergeIn(JSON.parse(JSON.stringify(stale)));                      // the stale copy (setT T1 = the old one) comes back from the other device
      const again = { today: JSON.stringify(O.save.set.lim.today), has: 'resume_at' in O.save.set.lim, setT2: +O.save.setT };
      const newer = { t: setT1 + 9e6, setT: setT1 + 9e6, set: { lim: { daily: 30, bed: 0, today: { d, min: 77 } } } };
      O.mergeIn(newer); const took = JSON.stringify(O.save.set.lim.today);   // a later parent change still wins
      return { got, early, after, again, T1, took, PRE: JSON.stringify(PRE), d }; });
    ok('the kid device took the paused settings', R.got.paused && R.got.has, JSON.stringify(R.got));
    ok('before the time paResumeNow does nothing', R.early === false);
    ok('by itself (the 2 s tick) the exact earlier limit is back and the pause is closed', R.after.today === R.PRE && !R.after.has && !R.after.prev, JSON.stringify(R.after));
    ok('the device bumped setT above the stale copy', R.after.setT1 > R.T1, R.after.setT1 + ' vs ' + R.T1);
    ok('two devices: the stale copy that still says "paused" does NOT undo it', R.again.today === R.PRE && !R.again.has && R.again.setT2 === R.after.setT1, JSON.stringify(R.again));
    ok('a newer parent change still wins afterwards', R.took === JSON.stringify({ d: R.d, min: 77 }), R.took);
    ok('no page errors', errs.length === 0, errs.join('|'));
  } finally { await br.close(); }
  L.finish('pausetimed', res);
})().catch(e => { console.log(res.join('\n')); console.log('FAIL crashed — ' + e.stack); console.log('RESULT pausetimed 0 1'); process.exitCode = 1; });
