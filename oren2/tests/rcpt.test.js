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
  const call = async (name, prof = 'test', args = {}) => { const h = { 'content-type': 'application/json', authorization: 'Bearer ' + TOK }; if (prof) h['x-test-profile'] = prof;
    const r = await m.default.fetch(new Request('https://site.test/api/mcp', { method: 'POST', headers: h, body: JSON.stringify({ jsonrpc: '2.0', id: ++n, method: 'tools/call', params: { name, arguments: args } }) }), env);
    const j = await r.json(); const t = j.result.content[0].text; return { err: !!j.result.isError, text: t, j: (() => { try { return JSON.parse(t); } catch (e) { return {}; } })() }; };
  const D = env.DB.db; D.exec('CREATE TABLE IF NOT EXISTS famsave(id TEXT PRIMARY KEY, data TEXT, updated INTEGER)');
  const T = id => id === FAM ? 'famsave' : 'saves';   // #6143 the TEST save lives in saves, like the TEST page's
  const get = id => { let r = null; try { r = D.prepare('SELECT data FROM ' + T(id) + ' WHERE id=?').get(id); } catch (e) {} return r ? r.data : kv.get(id); };
  const put = (id, v) => D.prepare('INSERT INTO ' + T(id) + '(id,data,updated) VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET data=excluded.data').run(id, v, Date.now());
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
  { kv.set(TEST, JSON.stringify({ v: 4, smoke: true, t: now, setT: 1, time: { [day]: 600 }, set: { lim: { daily: 30, bed: 0, today: PREV } } })); D.prepare('DELETE FROM saves WHERE id=?').run(TEST); put(FAM, REAL);
    const raw = async (body, prof) => { const h = { 'content-type': 'application/json', authorization: 'Bearer ' + TOK }; if (prof !== undefined) h['x-test-profile'] = prof;
      const r = await m.default.fetch(new Request('https://site.test/api/mcp', { method: 'POST', headers: h, body: JSON.stringify(body) }), env); return { st: r.status, j: await r.json() }; };
    const audit = () => { try { return D.prepare('SELECT route, ok FROM dot_audit ORDER BY id').all().filter(x => /^test:/.test(x.route)); } catch (e) { return []; } };
    const t0 = audit().length, before = get(TEST);
    const list = await raw({ jsonrpc: '2.0', id: 1, method: 'tools/list' }, 'test');
    ok('tools/list on the test profile shows only the Dot route tools (no reads)', list.j.result.tools.map(x => x.name).sort().join() === 'change_plan,grant_time,next_by_topic,pause_timed,pause_today,resume_today,send_message,send_reminder,skip_now,undo_action', JSON.stringify(list.j.result.tools.map(x => x.name)));
    for (const t of ['get_progress', 'get_day_summary', 'get_play_log', 'no_such_tool', 'pay_money', 'show_secret', 'delete_save', 'merge_pr']) {
      const x = await raw({ jsonrpc: '2.0', id: 2, method: 'tools/call', params: { name: t, arguments: { text: 'hi', kind: 'water', op: 'reset' } } }, 'test');
      ok('test profile refuses ' + t, x.j.result && x.j.result.isError && /test profile/.test(x.j.result.content[0].text), JSON.stringify(x.j)); }
    ok('refused tools changed nothing in the test save', get(TEST) === before);
    ok('every refused call is one audit row (no params)', audit().length - t0 === 8 && audit().slice(t0).every(x => x.route === 'test:other' && x.ok === 0), JSON.stringify(audit().slice(t0)));
    for (const prof of ['family', 'prod', 'TEST', '']) {
      const x = await raw({ jsonrpc: '2.0', id: 3, method: 'tools/call', params: { name: 'pause_today', arguments: {} } }, prof);
      ok('profile "' + prof + '" is refused (400), never the family save', x.st === 400 && get(FAM) === REAL && get(TEST) === before, x.st); }
    ok('a refused profile is one audit row each', audit().slice(t0 + 8).length === 4 && audit().slice(t0 + 8).every(x => x.route === 'test:profile' && x.ok === 0));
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

  // ===== #2806 the general Dot route on the TEST profile: every reversible catalog action with NO code, device receipts, exact undo; words to the child only after a yes =====
  { const SAVE0 = () => JSON.stringify({ v: 4, smoke: true, t: now, setT: 1, time: { [day]: 600 }, set: { lim: { daily: 30, bed: 0, today: PREV } } });
    const reset = () => { kv.set(TEST, SAVE0()); try { D.prepare('DELETE FROM saves WHERE id=?').run(TEST); } catch (e) {} put(FAM, REAL); delete env.MCP_TEST_OFF; };
    const callA = async (name, args, prof = 'test') => { const h = { 'content-type': 'application/json', authorization: 'Bearer ' + TOK }; if (prof) h['x-test-profile'] = prof;
      const r = await m.default.fetch(new Request('https://site.test/api/mcp', { method: 'POST', headers: h, body: JSON.stringify({ jsonrpc: '2.0', id: ++n, method: 'tools/call', params: { name, arguments: args || {} } }) }), env);
      const j = await r.json(); const t = j.result.content[0].text; return { err: !!j.result.isError, text: t, j: (() => { try { return JSON.parse(t); } catch (e) { return {}; } })() }; };
    const audit = () => { try { return D.prepare('SELECT route, ok FROM dot_audit ORDER BY id').all().filter(x => /^test:/.test(x.route)); } catch (e) { return []; } };
    // the device pass: stamp receipts the way the kid's device does (core.html paRcpt), with the commands it took (pcA), whose effect it saw (pcE), that did nothing (pcN) or that it undid (pcU)
    const dev = (t, pcA, pcU, pcE, pcN) => { const S = save(); paRcpt(S.set, day, t, pcA || {}, pcU || {}, pcE || {}, pcN || {}); putAll(S); };
    const rc = id => save().set.rcpt[id];
    // the device's upload
    const putAll = S => put(TEST, JSON.stringify(S));
    reset();
    // family route: the four test-only tools do not exist there (not listed, refused), send_message there keeps sending without a yes (unchanged)
    const fl = await (async () => { const r = await m.default.fetch(new Request('https://site.test/api/mcp', { method: 'POST', headers: { 'content-type': 'application/json', authorization: 'Bearer ' + TOK }, body: JSON.stringify({ jsonrpc: '2.0', id: 1, method: 'tools/list' }) }), env); return (await r.json()).result.tools.map(x => x.name); })();
    ok('the family tools/list has none of the five test-only tools', ['next_by_topic', 'skip_now', 'grant_time', 'pause_timed', 'undo_action'].every(t => !fl.includes(t)) && fl.includes('send_message'), fl.join());
    for (const t of ['next_by_topic', 'skip_now', 'grant_time', 'pause_timed', 'undo_action']) { const x = await callA(t, { topic: 'math', minutes: 5, id: 'x' }, null); ok('family route refuses ' + t, x.err && /only on the test profile/.test(x.text), x.text); }
    ok('the family save is untouched by those refusals', get(FAM) === REAL);
    const fm = await callA('send_message', { text: 'hello' }, null); ok('family send_message still sends with no yes step (unchanged)', !fm.err && fm.j.ok === true && JSON.parse(get(FAM)).set.rem.x === 'hello'); put(FAM, REAL);
    const a0 = audit().length;

    // grant_time: no code, receipt, device applied, exact undo
    const g = await callA('grant_time', { minutes: 15 });
    ok('grant_time: receipt sent, today = the limit it was (45) + 15, like the panel', !g.err && g.j.state === 'sent' && save().set.lim.today.min === 60 && save().set.lim.today.add === 15, g.text);
    ok('grant_time is applied by the device only when the limit is that grant', (dev(now + 1), rc(g.j.id).s === 'applied'));
    ok('grant_time: bad minutes refused, nothing changed', (await callA('grant_time', { minutes: 61 })).err && (await callA('grant_time', { minutes: 0 })).err && (await callA('grant_time', { minutes: '5' })).err && save().set.lim.today.add === 15);
    const ug = await callA('undo_action', { id: g.j.id });
    ok('undo_action puts back the EXACT earlier limit', !ug.err && ug.j.state === 'sent' && JSON.stringify(save().set.lim.today) === JSON.stringify(PREV), ug.text);
    ok('the undo receipt is applied by the device, and the original is marked undone', (dev(now + 2), rc(ug.j.id).s === 'applied' && !!rc(g.j.id).un));
    ok('a second undo of the same receipt is refused', /already undone/.test((await callA('undo_action', { id: g.j.id })).text));
    ok('undo of an unknown receipt is refused', (await callA('undo_action', { id: 'nope' })).err);
    ok('undo of a pause still works through the same tool (exact previous value)', await (async () => { const p = await callA('pause_today'); dev(now + 3); const u = await callA('undo_action', { id: p.j.id }); return !u.err && JSON.stringify(save().set.lim.today) === JSON.stringify(PREV); })());

    // skip_now / next_by_topic / change_plan: a plan command for the kid's device; applied only when the device ran it; undo = the device's own pc undo
    reset();
    const sk = await callA('skip_now');
    const cmd = save().set.pc.find(x => x.k === 'now');
    ok('skip_now writes one pc command (same format as the panel) and a receipt', !sk.err && !!cmd && cmd.to === 'kid' && rc(sk.j.id).c === cmd.i && rc(sk.j.id).s === 'sent');
    dev(now + 1, {}); ok('the device has not run it yet: seen, never applied on a guess', rc(sk.j.id).s === 'seen');
    dev(now + 1.5, { [cmd.i]: now }); ok('#2806 the device TOOK it (pcA) but no effect is visible yet (a skip still waiting): still seen, not applied', rc(sk.j.id).s === 'seen');
    dev(now + 2, { [cmd.i]: now }, {}, { [cmd.i]: now }); ok('the device ran it and saw the effect (pcE): applied', rc(sk.j.id).s === 'applied');
    const us = await callA('undo_action', { id: sk.j.id }); const ucmd = save().set.pc.find(x => x.k === 'undo');
    ok('undo of a skip = a pc undo command naming the skip (the device already has this)', !us.err && !!ucmd && ucmd.a === cmd.i && rc(us.j.id).c === cmd.i);
    dev(now + 3, { [cmd.i]: now }, {}, { [cmd.i]: now }); ok('undo not applied until the device marks it (pcU)', rc(us.j.id).s === 'seen');
    dev(now + 4, { [cmd.i]: now }, { [cmd.i]: now }, { [cmd.i]: now }); ok('undo applied once the device undid it', rc(us.j.id).s === 'applied');
    const bt = await callA('next_by_topic', { topic: 'music' }); ok('next_by_topic: an unknown topic is refused, nothing written', bt.err && !save().set.pc.some(x => x.k === 'topic'));
    const nt = await callA('next_by_topic', { topic: 'math' }); const tc = save().set.pc.find(x => x.k === 'topic');
    ok('next_by_topic writes a topic command (the device picks the mission) and a receipt', !nt.err && tc && tc.a === 'math' && rc(nt.j.id).c === tc.i);
    const cp = await callA('change_plan', { op: 'drop', mission: 'm1' }); ok('change_plan drop: pc command + receipt', !cp.err && save().set.pc.some(x => x.k === 'drop' && x.a === 'm1') && !!rc(cp.j.id));
    for (const op of ['up', 'down', 'add', 'reset', 'new']) { const x = await callA('change_plan', { op, mission: 'm1' }); ok('on the test profile change_plan ' + op + ' is refused (no exact undo)', x.err && /exact undo/.test(x.text)); }
    ok('on the family route those ops still work (unchanged)', !(await callA('change_plan', { op: 'up', mission: 'm1' }, null)).err); put(FAM, REAL);

    // #2806 a command that ran and changed nothing is 'failed' (like the model), never applied; its undo is then refused
    { const sk2 = await callA('skip_now'), c2 = save().set.pc.filter(x => x.k === 'now').pop();
      dev(now + 5, { [c2.i]: now }, {}, {}, { [c2.i]: now }); ok('#2806 a skip that did not happen (pcN) is failed, not applied', rc(sk2.j.id).s === 'failed', JSON.stringify(rc(sk2.j.id)));
      ok('#2806 a failed action cannot be undone (nothing to put back)', /did not happen/.test((await callA('undo_action', { id: sk2.j.id })).text));
      const dp = await callA('change_plan', { op: 'drop', mission: 'zz9' }), c3 = save().set.pc.filter(x => x.k === 'drop').pop();
      dev(now + 6, { [c3.i]: now }, {}, {}, { [c3.i]: now }); ok('#2806 a drop of a mission that is not in the plan is failed', rc(dp.j.id).s === 'failed');
      const tp = await callA('next_by_topic', { topic: 'calm' }), c4 = save().set.pc.filter(x => x.k === 'topic').pop();
      dev(now + 7, { [c4.i]: now }, {}, {}, { [c4.i]: now }); ok('#2806 a topic with no mission left is failed', rc(tp.j.id).s === 'failed');
      const ok4 = await callA('change_plan', { op: 'drop', mission: 'm4' }), c5 = save().set.pc.filter(x => x.k === 'drop').pop(); dev(now + 8, { [c5.i]: now }, {}, { [c5.i]: now });
      const u5 = await callA('undo_action', { id: ok4.j.id }), cu = save().set.pc.find(x => x.k === 'undo' && x.a === c5.i);
      ok('#2806 the undo receipt names its own command (cu)', rc(u5.j.id).cu === cu.i);
      dev(now + 9, { [c5.i]: now, [cu.i]: now }, {}, { [c5.i]: now }, { [cu.i]: now }); ok('#2806 an undo that put nothing back (pcN) is failed, never applied', rc(u5.j.id).s === 'failed'); }

    // messages and reminders: show the exact text first; nothing written, nothing queued, no receipt until the owner's yes; no code at any step
    reset(); const b4 = get(TEST), n4 = audit().length;
    const sm = await callA('send_message', { text: ' Dinner is ready ' });
    ok('send_message without a yes only shows the exact text', !sm.err && sm.j.state === 'needs_yes' && sm.j.shown === 'Dinner is ready', sm.text);
    const sr = await callA('send_reminder', { kind: 'water', in_minutes: 5 });
    ok('send_reminder without a yes only shows the exact action', sr.j.state === 'needs_yes' && sr.j.shown === 'water +5', sr.text);
    ok('nothing was sent: the test save is byte-identical', get(TEST) === b4);
    ok('a wrong confirm value is not a yes', (await callA('send_message', { text: 'Hi', confirm: 'true' })).j.state === 'needs_yes' && get(TEST) === b4);
    ok('the two shown-only calls are audited as not sent (ok 0)', audit().slice(n4).slice(0, 2).every(x => x.ok === 0 && /^test:send_/.test(x.route)));
    ok('a bad text is refused even with a yes', (await callA('send_message', { text: 'x'.repeat(121), confirm: 'yes' })).err && get(TEST) === b4);
    const ym = await callA('send_message', { text: 'Dinner is ready', confirm: 'yes' });
    ok('with the yes the message is sent: receipt sent, set.rem holds the shown text', !ym.err && ym.j.state === 'sent' && save().set.rem.x === 'Dinner is ready' && rc(ym.j.id).r === save().set.rem.t);
    { const S = save(); S.set.rem.ok = 1; putAll(S); } dev(now + 5); ok('message applied once the device showed it (set.rem.ok)', rc(ym.j.id).s === 'applied');
    const yr = await callA('send_reminder', { kind: 'eat', in_minutes: 0, confirm: 'yes' }); ok('a reminder is sent only with the yes', !yr.err && save().set.rem.k === 'eat');
    ok('a message cannot be undone', /cannot be undone/.test((await callA('undo_action', { id: ym.j.id })).text));
    ok('receipts keep no text and no kid data', !JSON.stringify(save().set.rcpt).includes('Dinner'));
    ok('mcpLog has the message (as before, shown in the parent panel)', save().set.mcpLog.some(x => x.tool === 'send_message'));
    ok('the family save is still untouched', get(FAM) === REAL);

    // revoke covers every new tool; every call is one audit row; no params in it
    reset(); env.MCP_TEST_OFF = '1'; const b5 = get(TEST), a5 = audit().length;
    const tools = [['grant_time', { minutes: 5 }], ['skip_now', {}], ['next_by_topic', { topic: 'math' }], ['change_plan', { op: 'drop', mission: 'm1' }], ['send_message', { text: 'hi', confirm: 'yes' }], ['send_reminder', { kind: 'water', confirm: 'yes' }], ['undo_action', { id: 'x' }]];
    for (const [t, a] of tools) { const x = await callA(t, a); ok('revoked: ' + t + ' refused', x.err && /revoked/.test(x.text), x.text); }
    ok('revoked: nothing written, one refused audit row each', get(TEST) === b5 && audit().slice(a5).length === 7 && audit().slice(a5).every(x => x.ok === 0));
    delete env.MCP_TEST_OFF; ok('granted again: grant_time works', !(await callA('grant_time', { minutes: 5 })).err);
    ok('audit rows hold only the route and ok (no params, no text)', audit().every(x => Object.keys(x).sort().join() === 'ok,route'));
    ok('through all of #2806 the family save was never changed', get(FAM) === REAL);
  }
  // ===== #6143 the TEST page (GET / PUT /api/save/<TEST>) and the connector use the SAME save: before the family switch was ever on, with it on, and with it off again =====
  { const page = async (method, body) => { const x = await m.default.fetch(new Request('https://site.test/api/save/' + TEST, { method, headers: { 'content-type': 'application/json', origin: 'https://site.test' }, body }), env); return { st: x.status, s: await x.json() }; };
    const sw = (k, v) => D.prepare('INSERT INTO meta(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v').run(k, v);
    const fresh = { v: 4, smoke: true, t: now, setT: 1, time: { [day]: 600 }, set: { lim: { daily: 30, bed: 0, today: PREV } } };
    const famRow = () => JSON.stringify(D.prepare('SELECT data FROM famsave WHERE id=?').get(FAM)); const fam0 = famRow();
    await page('PUT', JSON.stringify(fresh));
    for (const [when, set] of [['switch never on', () => {}], ['switch on', () => { sw('fam_enforce', '1'); sw('fam_enforce_at', String(now)); }], ['switch off again', () => sw('fam_enforce', '0')]]) {
      set();
      const p6 = await call('pause_today'), g6 = await page('GET'), r6 = ((g6.s.set || {}).rcpt || {})[p6.j.id];
      ok('#6143 ' + when + ': a pause on the TEST profile reaches the TEST page', !p6.err && g6.st === 200 && !!r6 && r6.s === 'sent' && g6.s.set.lim.today.min === 10, p6.text + ' ' + JSON.stringify(g6.s.set));
      if (!r6) continue;
      paRcpt(g6.s.set, day, Date.now()); const u6 = await page('PUT', JSON.stringify(g6.s));
      // the connector's own view: undo is refused as 'not applied yet' until it sees the receipt the page uploaded
      const z6 = await call('undo_action', 'test', { id: p6.j.id }), h6 = await page('GET');
      ok('#6143 ' + when + ": the page's receipt reaches the connector (its undo is accepted) and the undo reaches the page", u6.st === 200 && !z6.err && JSON.stringify(h6.s.set.lim.today) === JSON.stringify(PREV), z6.text); }
    ok('#6143 the family save is untouched by all of it', famRow() === fam0); }
  L.finish('rcpt', res);   // prints the RESULT line run.sh needs (without it the suite counts as failed)
})().catch(e => { console.log(res.join('\n')); console.log('FAIL crashed — ' + e.stack); console.log('RESULT rcpt 0 1'); process.exitCode = 1; });
