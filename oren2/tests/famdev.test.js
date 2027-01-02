// #1614 Family devices on the worker: connecting a device on /pair, the family save in its own table (copied once), the switch that
// lets only connected devices use it, the play log and sync reports under the same switch, and test saves of the live checks.
// Worker bundle + a real SQLite database with the deploy's migrations, no browser.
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
  const D1 = fakeD1(), DB = D1.db;
  for (const f of fs.readdirSync(path.join(L.ROOT, 'cf', 'migrations')).filter(f => f.endsWith('.sql')).sort()) DB.exec(fs.readFileSync(path.join(L.ROOT, 'cf', 'migrations', f), 'utf8'));
  const CODE = '123456789012', env = { SAVES: KV, DB: D1, FAMILY_CODE: CODE, FAMILY_SIGN: 'sign-' + 'k'.repeat(40) };
  const SITE = 'https://oren.test', FAM = 'a0'.repeat(16), OTHER = 'ab'.repeat(16);
  const f = (u, o = {}, e = env) => m.default.fetch(new Request(SITE + u, o), e);
  const put = (body, h = {}, id = FAM, e = env) => f('/api/save/' + id, { method: 'PUT', headers: Object.assign({ origin: SITE, 'content-type': 'application/json' }, h), body: JSON.stringify(body) }, e);
  const row = (t, id = FAM) => { const r = DB.prepare('SELECT data FROM ' + t + ' WHERE id=?').get(id); return r ? JSON.parse(r.data) : null; };
  const meta = k => { const r = DB.prepare('SELECT v FROM meta WHERE k=?').get(k); return r ? r.v : null; };
  const pair = (code, ip = '1.1.1.1', h = {}, e = env) => f('/api/pair', { method: 'POST', headers: Object.assign({ origin: SITE, 'content-type': 'application/json', 'cf-connecting-ip': ip }, h), body: JSON.stringify({ code, label: 'טאבלט' }) }, e);
  const ck = r => ((r.headers.get('set-cookie') || '').split(';')[0]);

  // ---------- before the switch: every device works as before, the save moves to its own table once ----------
  DB.prepare('INSERT INTO saves(id,data,updated) VALUES(?,?,?)').run(FAM, JSON.stringify({ v: 4, gems: 50, t: 1 }), 1);
  const g0 = await f('/api/save/' + FAM);
  ok('not connected device reads the family save before the switch', g0.status === 200 && (await g0.json()).gems === 50 && g0.headers.get('x-fam-dev') === '0' && !g0.headers.get('set-cookie'));
  ok('the family save is copied to its own table and the copy is noted', row('famsave').gems === 50 && /^ok \d+$/.test(meta('fam_copy') || ''), meta('fam_copy'));
  const p0 = await put({ v: 4, gems: 51, t: 2 });
  ok('not connected device writes before the switch: both tables, and the time is noted', p0.status === 200 && row('famsave').gems === 51 && row('saves').gems === 51 && +meta('fam_anon') > 0);
  ok('family save from another page address is refused', (await put({ v: 4, gems: 1 }, { origin: 'https://elsewhere.test' })).status === 403 && row('famsave').gems === 51);
  ok('earlier versions of the family save are kept', DB.prepare("SELECT count(*) AS n FROM save_hist WHERE src='famsave' AND id=?").get(FAM).n === 1);
  // an older deployment still writes saves while the switch is off: the family save follows it
  DB.prepare('UPDATE saves SET data=? WHERE id=?').run(JSON.stringify({ v: 4, gems: 99, t: 5 }), FAM);
  ok('switch off: a change written by an older deployment is served and copied', (await (await f('/api/save/' + FAM)).json()).gems === 99 && row('famsave').gems === 99);

  // ---------- connecting a device ----------
  ok('wrong code: refused, no device', (await pair('000000000000')).status === 403 && DB.prepare('SELECT count(*) AS n FROM famdev').get().n === 0);
  ok('connecting from another page address is refused', (await pair(CODE, '1.1.1.1', { origin: 'https://elsewhere.test' })).status === 403);
  const pr = await pair('1234 5678 9012', '2.2.2.2'); const sc = pr.headers.get('set-cookie') || '';
  ok('right code: device connected with a cookie page script cannot read', pr.status === 200 && /^__Host-fam=v1\.[a-f0-9]{32}\.[a-f0-9]{64};/.test(sc) && /HttpOnly/.test(sc) && /Secure/.test(sc) && /SameSite=Strict/.test(sc) && /Path=\//.test(sc) && /Max-Age=34560000/.test(sc), sc);
  ok('the device is listed with its name', DB.prepare('SELECT label FROM famdev').get().label === 'טאבלט');
  const C = { cookie: 'x=1; ' + ck(pr) };
  const g1 = await f('/api/save/' + FAM, { headers: C });
  ok('connected device: read, told it is connected, cookie renewed', g1.status === 200 && g1.headers.get('x-fam-dev') === '1' && /^__Host-fam=/.test(g1.headers.get('set-cookie') || ''));
  { let last; for (let i = 0; i < 10; i++) last = await pair('999999999999', '3.3.3.3');
    ok('ten wrong codes in an hour: that caller waits, even with the right code', last.status === 403 && (await pair(CODE, '3.3.3.3')).status === 429);
    ok('another caller can still connect', (await pair(CODE, '4.4.4.4')).status === 200); }
  ok('no family code set: connecting is not available', (await pair(CODE, '5.5.5.5', {}, { SAVES: KV, DB: D1, FAMILY_SIGN: env.FAMILY_SIGN })).status === 503);

  // ---------- the switch on: only connected devices ----------
  DB.prepare("INSERT INTO meta(k,v) VALUES('fam_enforce','1') ON CONFLICT(k) DO UPDATE SET v=excluded.v").run();
  DB.prepare("INSERT INTO meta(k,v) VALUES('fam_enforce_at','1') ON CONFLICT(k) DO UPDATE SET v=excluded.v").run();   // as the owner's script does
  const fresh = await f('/api/save/' + FAM);
  ok('switch on: not connected device cannot read, write or remove the family save', fresh.status === 401 && (await put({ v: 4, gems: 2 })).status === 401 && (await f('/api/save/' + FAM, { method: 'DELETE', headers: { origin: SITE } })).status === 401 && row('famsave').gems === 99);
  const bad = ck(pr).replace(/.$/, c => c === '0' ? '1' : '0'), dev2 = ck(pr).replace(/v1\.[a-f0-9]/, x => x.slice(0, -1) + (x.slice(-1) === '0' ? '1' : '0'));
  ok('switch on: a cookie with a wrong signature or another device id is refused', (await f('/api/save/' + FAM, { headers: { cookie: bad } })).status === 401 && (await f('/api/save/' + FAM, { headers: { cookie: dev2 } })).status === 401);
  const p1 = await put({ v: 4, gems: 60, t: 3 }, C);
  ok('switch on: connected device writes the family table only', p1.status === 200 && row('famsave').gems === 60 && row('saves').gems === 99);
  DB.prepare('UPDATE saves SET data=? WHERE id=?').run(JSON.stringify({ v: 4, gems: 7, t: 6 }), FAM);
  ok('switch on: connected device reads it back; a write of an older deployment to saves no longer counts', (await (await f('/api/save/' + FAM, { headers: C })).json()).gems === 60 && row('famsave').gems === 60);
  ok('switch on: no family save without the signing secret (a site without it)', (await f('/api/save/' + FAM, { headers: C }, { SAVES: KV, DB: D1, FAMILY_CODE: CODE })).status === 401);
  { const dv = /v1\.([a-f0-9]{32})\./.exec(ck(pr))[1]; DB.prepare('DELETE FROM famdev WHERE dev=?').run(dv);
    ok('switch on: a device taken off the list is refused', (await f('/api/save/' + FAM, { headers: C })).status === 401);
    DB.prepare('INSERT INTO famdev(dev,label,paired,seen) VALUES(?,?,?,?)').run(dv, 'טאבלט', 1, 1); }
  // the play log and the sync report follow the same switch
  const ev = JSON.stringify({ fam: FAM, sid: 'sess1234', tz: 0, ev: [{ i: 1, t: Date.now(), k: 'mis', m: 'add-0' }] });
  ok('switch on: play log only from a connected device', (await f('/api/log', { method: 'POST', body: ev })).status === 401 && (await f('/api/log', { method: 'POST', body: ev, headers: C })).status === 200);
  const dg = JSON.stringify({ fam: FAM, log: [{ t: 1, ep: 'PUT /api/save', st: 503, rt: 4, e: 'store' }], snap: 'x' });
  ok('switch on: sync report only from a connected device', (await f('/api/diag', { method: 'POST', body: dg })).status === 401 && (await f('/api/diag', { method: 'POST', body: dg, headers: C })).status === 200);
  // test saves of the live checks and the tour keep working; another id holds only test saves
  const sid = '5e'.repeat(16);
  ok('switch on: test save round trip without a device', (await put({ v: 4, smoke: 'x' }, { origin: '' }, sid)).status === 200 && (await f('/api/save/' + sid)).status === 200 && (await f('/api/save/' + sid, { method: 'DELETE' })).status === 200 && (await f('/api/save/' + sid)).status === 404);
  ok('another id takes only a test save', (await put({ v: 4, gems: 1 }, {}, OTHER)).status === 403 && !row('saves', OTHER));
  DB.prepare('INSERT INTO saves(id,data,updated) VALUES(?,?,?)').run(OTHER, JSON.stringify({ v: 4, gems: 7 }), 1);
  ok('switch on: an old per-device save is read only by a connected device', (await f('/api/save/' + OTHER)).status === 401 && (await f('/api/save/' + OTHER, { headers: C })).status === 200);
  // switch off again: everything as before at once
  DB.prepare("UPDATE meta SET v='0' WHERE k='fam_enforce'").run();
  const g9 = await f('/api/save/' + FAM);
  ok('switch off again: not connected device works at once, with the family table (not the older saves copy)', g9.status === 200 && (await g9.json()).gems === 60 && row('famsave').gems === 60);
  // #1681 on the family save too: an upload without field stamps never replaces a copy that has them
  ok('family save with field stamps is stored', (await put({ v: 4, gems: 61, ft: { gems: 9 } })).status === 200 && row('famsave').gems === 61);
  { const r = await put({ v: 4, gems: 62 }); ok('family save without field stamps over one with them: refused, nothing lost', r.status === 409 && (await r.json()).error === 'old build' && row('famsave').gems === 61 && row('famsave').ft.gems === 9); }

  // #5926 the parent's notification routes: under the switch only a connected device writes, and only a browser push service is ever called
  { const FCM = 'https://fcm.googleapis.com/fcm/send/abcdef123456', EVIL = 'https://elsewhere.test/hook-12345678';
    const pp = (p, b, h = {}) => f('/api/pp/' + FAM + '/' + p, { method: 'POST', headers: Object.assign({ origin: SITE }, h), body: JSON.stringify(b) });   // #5772 from the family's own page
    for (const ep of [EVIL, 'https://fcm.googleapis.com.elsewhere.test/x1234567', 'https://fcm.googleapis.com@elsewhere.test/x1234567', 'https://fcm.googleapis.com:8443/x1234567'])
      ok('#5926 an address that is no push service is refused: ' + ep, (await pp('sub', { endpoint: ep })).status === 400);
    for (const ep of [FCM, 'https://web.push.apple.com/QGabcdefgh', 'https://updates.push.services.mozilla.com/wpush/v2/gAAAA', 'https://wns2-db5p.notify.windows.com/w/?token=abcd'])
      ok('#5926 the browsers\' push services are taken: ' + new URL(ep).hostname, (await pp('sub', { endpoint: ep })).status === 200);
    // a stored address from before the check is not called; a good one is
    const key = [...kv.keys()].find(k => k.startsWith('pp:')); kv.set(key, JSON.stringify({ subs: [{ endpoint: EVIL }, { endpoint: FCM }] }));
    const pair2 = await crypto.subtle.generateKey({ name: 'ECDSA', namedCurve: 'P-256' }, true, ['sign']), jwk = await crypto.subtle.exportKey('jwk', pair2.privateKey);
    const pub = Buffer.from(await crypto.subtle.exportKey('raw', pair2.publicKey)).toString('base64url'), V = Object.assign({ VAPID_PUBLIC_KEY: pub, VAPID_PRIVATE_KEY: jwk.d }, env);
    const called = [], real = globalThis.fetch; globalThis.fetch = async u => { called.push(String(u)); return new Response('', { status: 201 }); };
    try { await f('/api/pp/' + FAM + '/ask', { method: 'POST', headers: { origin: SITE }, body: JSON.stringify({ i: 'q1', x: 'x' }) }, V); } finally { globalThis.fetch = real; }
    ok('#5926 only the push service is called', called.length === 1 && called[0] === FCM, JSON.stringify(called));
    // #6122 a lock request is one write, and the phone that asks at once finds it although KV still answers with the old copy (up to a minute)
    { const B = 'https://fcm.googleapis.com/fcm/send/second-123456', old = new Map(kv); let puts = [], gone = [];
      const LAG = { ...V, SAVES: { ...env.SAVES, get: async k => old.has(k) ? old.get(k) : null, put: async (k, v) => { puts.push(k); kv.set(k, v); } },
        DB: Object.assign({}, D1, { prepare: q => { if (/^\s*(INSERT|UPDATE)/i.test(q) && /meta/.test(q)) puts.push('D1'); return D1.prepare(q); } }) };
      const ask = async (i, status) => { puts = []; globalThis.fetch = async u => new Response('', { status: String(u) === gone[0] ? 410 : status }); try { return await (await f('/api/pp/' + FAM + '/ask', { method: 'POST', headers: { origin: SITE }, body: JSON.stringify({ i, x: 'why ' + i }) }, LAG)).json(); } finally { globalThis.fetch = real; } };
      const waits = async ep => (await (await f('/api/pp/pending?ep=' + encodeURIComponent(ep), {}, LAG)).json()).i;
      const r1 = await ask('n1', 201); ok('#6122 a lock request with no dead subscription writes once', r1.sent === 1 && puts.length === 1, JSON.stringify([r1, puts]));
      ok('#6122 the phone finds the request at once, also while KV is behind', await waits(FCM) === 'n1', await waits(FCM));
      const r2 = await ask('n1', 201); ok('#6122 the same request again: nothing sent, nothing written', r2.dup === 1 && !puts.length, JSON.stringify([r2, puts]));
      kv.set(key, JSON.stringify({ subs: [{ endpoint: FCM }, { endpoint: B }] })); old.set(key, kv.get(key)); gone = [B];
      await ask('n2', 201); ok('#6122 a dead subscription is removed, the live one stays', JSON.stringify(JSON.parse(kv.get(key)).subs) === JSON.stringify([{ endpoint: FCM }]) && puts.length === 2, kv.get(key) + puts); }
    DB.prepare("UPDATE meta SET v='1' WHERE k='fam_enforce'").run();
    ok('#5926 switch on: a device that is not connected cannot subscribe, unsubscribe or ask', (await pp('sub', { endpoint: FCM })).status === 401 && (await pp('unsub', { endpoint: FCM })).status === 401 && (await pp('ask', { i: 'q2', x: 'x' })).status === 401);
    ok('#5926 switch on: a connected device still can', (await pp('sub', { endpoint: FCM }, C)).status === 200);
    DB.prepare("UPDATE meta SET v='0' WHERE k='fam_enforce'").run(); }
  // #5926 the play log: the re-send check reads the log a bounded number of times, whatever session ids a batch names
  { let n = 0; const CD = Object.assign({}, D1, { prepare: q => { if (/SELECT sid,ev FROM evlog/.test(q)) n++; return D1.prepare(q); } }), E = Object.assign({}, env, { DB: CD });
    const ev = []; for (let i = 0; i < 200; i++) ev.push({ i: i + 1, t: Date.now(), k: 'tap', osid: i % 2 ? 'old' + String(i).padStart(5, '0') : 'not a session %_ ' + i });
    const r = await f('/api/log', { method: 'POST', body: JSON.stringify({ fam: FAM, sid: 'sess5926', tz: 0, dup: 1, ev }) }, E);
    ok('#5926 a batch naming many sessions is stored with at most 9 reads', r.status === 200 && n > 0 && n <= 9, r.status + ' reads ' + n);
    const stored = JSON.parse(DB.prepare("SELECT ev FROM evlog WHERE sid='sess5926'").get().ev);
    ok('#5926 a session id of another shape is not stored', stored.length === 200 && stored.every(e => e.osid === undefined || /^[a-z0-9]{4,16}$/.test(e.osid)) && stored.some(e => e.osid === 'old00001'), stored.length); }

  // ---------- #6120 a database that refuses writes, or fails ----------
  // a database like the real one at its daily write limit: every statement that is not a read is refused (also the table setup), or only the ones `no` names
  const REFUSED = 'D1_ERROR: your account has exceeded the daily row write limit', sw = (k, v) => DB.prepare('INSERT INTO meta(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v').run(k, v);
  const broken = (no, e = env) => { const hit = q => { if (no(q)) throw new Error(REFUSED); }, D = e.DB;
    return Object.assign({}, e, { DB: { prepare: q => { const s = D.prepare(q), r = {}; for (const k of ['run', 'all', 'first']) r[k] = async () => { hit(q); return s[k](); }; r.bind = (...a) => { s.bind(...a); return r; }; return r; }, exec: async q => { hit(q); return D.exec(q); } } }); };
  const fresh6 = () => { const D = fakeD1(); for (const f of fs.readdirSync(path.join(L.ROOT, 'cf', 'migrations')).filter(f => f.endsWith('.sql')).sort()) D.db.exec(fs.readFileSync(path.join(L.ROOT, 'cf', 'migrations', f), 'utf8')); return Object.assign({}, env, { DB: D, SAVES: { get: async () => null, put: async () => {}, list: async () => ({ keys: [] }) } }); };   // a family whose switch was never on: saves is the family save, famsave its copy
  const rowOf = (e, t, id = FAM) => { const r = e.DB.db.prepare('SELECT data FROM ' + t + ' WHERE id=?').get(id); return r ? JSON.parse(r.data) : null; };
  const isWrite = q => !/^\s*SELECT/i.test(q), J6 = async r => { try { return JSON.parse(await r.text()); } catch (e) { return null; } };
  const seenOf = () => DB.prepare('SELECT seen FROM famdev WHERE dev=?').get(/v1\.([a-f0-9]{32})\./.exec(ck(pr))[1]).seen, old = () => DB.prepare('UPDATE famdev SET seen=1').run();
  for (const on of ['1', '0']) { sw('fam_enforce', on); const n = 'switch ' + (on === '1' ? 'on' : 'off');
    old(); const a = await f('/api/save/' + FAM, { headers: C }, broken(q => /UPDATE famdev/.test(q)));
    ok('#6120 ' + n + ': the last-seen write is refused: the device still reads the save, as a connected one', a.status === 200 && (await J6(a)).gems === 61 && a.headers.get('x-fam-dev') === '1' && seenOf() === 1, a.status);
    const m2 = await import(require('url').pathToFileURL(path.join(L.ROOT, 'cf', 'dist', '_worker.js')).href + '?new' + on);   // a worker instance that starts now: its table setup is refused too
    const w = await m2.default.fetch(new Request(SITE + '/api/save/' + FAM, { headers: C }), broken(isWrite));
    ok('#6120 ' + n + ': every write is refused: the device still reads the save', w.status === 200 && (await J6(w)).gems === 61 && w.headers.get('x-fam-dev') === '1', w.status);
    const l = await f('/api/save/' + FAM, { headers: C }, broken(q => /FROM famdev/.test(q))), lj = await J6(l);
    ok('#6120 ' + n + ': the device lookup fails: 503 as JSON (the game tries again), not 401', l.status === 503 && !!lj && !!lj.error && /json/.test(l.headers.get('content-type')), l.status);
    const g = await f('/api/save/' + FAM, { headers: C }); ok('#6120 ' + n + ': the last-seen time is written again when the database takes it', g.status === 200 && seenOf() > 1); }
  sw('fam_enforce', '1');
  ok('#6120 the lookup fails: the play log answers 503 too, so the game keeps the events', (await f('/api/log', { method: 'POST', body: ev, headers: C }, broken(q => /FROM famdev/.test(q)))).status === 503);
  { const un = broken(q => /FROM meta/.test(q)), a = await f('/api/save/' + FAM, {}, un);
    ok('#6120 the switch cannot be read: nothing is served, and the answer is 503, not 401', a.status === 503 && !(await J6(a)).gems, a.status); }
  ok('#6120 a device that is really not connected still gets 401', (await f('/api/save/' + FAM)).status === 401);
  sw('fam_enforce', '0');

  { const e = fresh6(); e.DB.db.prepare('INSERT INTO saves(id,data,updated) VALUES(?,?,?)').run(FAM, JSON.stringify({ v: 4, gems: 70, t: 1 }), 1);
    const noCopy = broken(q => /INTO famsave/.test(q), e), a = await f('/api/save/' + FAM, {}, noCopy);
    ok('#6120 the copy into the family table is refused: the read still gives the save', a.status === 200 && (await J6(a)).gems === 70 && !rowOf(e, 'famsave'), a.status);
    ok('#6120 the next read makes the copy', (await f('/api/save/' + FAM, {}, e)).status === 200 && rowOf(e, 'famsave').gems === 70);
    for (const [n, q0, id] of [['the family table cannot be read', /SELECT data FROM famsave/, FAM], ['the saves table cannot be read', /SELECT data FROM saves/, FAM], ['another save cannot be read', /SELECT data FROM saves/, OTHER]]) {
      const b = await f('/api/save/' + id, {}, broken(q => q0.test(q), e)), j = await J6(b);
      ok('#6120 ' + n + ': 503 as JSON with the reason', b.status === 503 && !!j && j.error === 'save' && j.why === REFUSED && /json/.test(b.headers.get('content-type')), b.status + ' ' + JSON.stringify(j)); } }

  // ---------- #6120 a connector pause and a device upload at the same moment: both stay ----------
  { const TOK = 'tok-' + 'x'.repeat(40), DAY = '2031-01-03', realNow = Date.now; Date.now = () => Date.UTC(2031, 0, 3, 12);   // the worker's clock stands still: the pause is always on this day
    const pause = async e => { const r = await f('/api/mcp', { method: 'POST', headers: { authorization: 'Bearer ' + TOK }, body: JSON.stringify({ jsonrpc: '2.0', id: 1, method: 'tools/call', params: { name: 'pause_today', arguments: {} } }) }, e); return (await r.json()).result; };
    const paused = o => !!(o && o.set && o.set.lim && o.set.lim.today && o.set.lim.today.d === DAY && o.set.lim.today.min === 0 && Object.values(o.set.rcpt || {}).some(x => x.a === 'pause_today') && (o.set.mcpLog || []).some(x => x.tool === 'pause_today'));
    // runs `act` once, just before the first write of the family save (after the request has read it)
    const between = (e, act) => { let todo = act; const D = e.DB; return Object.assign({}, e, { DB: { prepare: q => { const s = D.prepare(q), r = {}; for (const k of ['run', 'all', 'first']) r[k] = async () => { if (todo && /INTO (saves|famsave)|UPDATE (saves|famsave)/.test(q)) { const a = todo; todo = null; await a(); } return s[k](); }; r.bind = (...a) => { s.bind(...a); return r; }; return r; }, exec: D.exec } }); };
    const start = { v: 4, gems: 10, t: 1, setT: 5, set: { lim: { daily: 45, bed: 0, today: null } } };
    for (const [n, enf, ever] of [['switch never on', 0, 0], ['switch on', 1, 1], ['switch off again', 0, 1]]) {
      const mk = () => { const e = Object.assign(fresh6(), { MCP_TOKEN: TOK, MCP_RATE: 1e5, MCP_WRITES: 1e5 }), q = (k, v) => e.DB.db.prepare('INSERT INTO meta(k,v) VALUES(?,?)').run(k, v); if (enf) q('fam_enforce', '1'); if (ever) q('fam_enforce_at', '1');
        for (const t of ['saves', 'famsave']) e.DB.db.prepare('INSERT INTO ' + t + '(id,data,updated) VALUES(?,?,?)').run(FAM, JSON.stringify(start), 1);
        e.DB.db.prepare('INSERT INTO famdev(dev,label,paired,seen) VALUES(?,?,?,?)').run(/v1\.([a-f0-9]{32})\./.exec(ck(pr))[1], 'x', 1, Date.now()); return e; };
      const read = async e => J6(await f('/api/save/' + FAM, { headers: C }, e)), up = (e, o) => put(o, C, FAM, e);
      { const e = mk(), mine = await read(e), p = await pause(e); mine.gems = 11; const r = await up(e, mine), j = await J6(r), cur = await read(e);
        ok('#6120 ' + n + ': an upload from before the pause is refused (409), the pause stays', !p.isError && r.status === 409 && j.error === 'changed' && paused(cur) && cur.gems === 10, r.status + ' ' + JSON.stringify(cur));
        mine.set = cur.set; mine.setT = cur.setT; const r2 = await up(e, mine), c2 = await read(e);
        ok('#6120 ' + n + ': the same upload with the newer settings taken is stored: pause and progress', r2.status === 200 && paused(c2) && c2.gems === 11, r2.status); }
      { const e = mk(), mine = await read(e); mine.gems = 12; let p = null; const r = await up(between(e, async () => { p = await pause(e); }), mine), cur = await read(e);
        ok('#6120 ' + n + ': the pause lands while the upload is being stored: refused (409), the pause stays', !!p && !p.isError && r.status === 409 && paused(cur), r.status); }
      { const e = mk(), mine = await read(e); mine.gems = 13; let r = null; const p = await pause(between(e, async () => { r = await up(e, mine); })), cur = await read(e);
        ok('#6120 ' + n + ': an upload lands while the pause is being stored: both stay', !!r && r.status === 200 && !p.isError && paused(cur) && cur.gems === 13, JSON.stringify([p, cur]));
        ok('#6120 ' + n + ': the pause is stored once', Object.keys(cur.set.rcpt).length === 1 && cur.set.mcpLog.length === 1); }
      { const e = mk(); let k = 0; const D = e.DB, busy = Object.assign({}, e, { DB: { exec: D.exec, prepare: q => { const s = D.prepare(q), r = {}; for (const m of ['run', 'all', 'first']) r[m] = async () => { if (/INTO (saves|famsave)/.test(q)) for (const t of ['saves', 'famsave']) D.db.prepare('UPDATE ' + t + ' SET data=?').run(JSON.stringify(Object.assign({}, start, { gems: 100 + ++k }))); return s[m](); }; r.bind = (...a) => { s.bind(...a); return r; }; return r; } } });
        const p = await pause(busy); ok('#6120 ' + n + ': a save that changes on every try: the connector says it failed, never "sent"', p.isError && !paused(await read(e)), JSON.stringify(p)); }
      { const e = mk(); await pause(e); const r = await f('/api/savehist/restore', { method: 'POST', headers: Object.assign({ origin: SITE, 'content-type': 'application/json' }, C), body: JSON.stringify({ save: Object.assign({}, start, { gems: 77, rst: Date.now() }) }) }, e);   // #5772 an import goes through the restore route
        ok('#6120 ' + n + ': a backup import (newer restore stamp, older settings) is still stored', r.status === 200 && (await read(e)).gems === 77, r.status); }
      { const e = mk(), a = await up(e, Object.assign({}, start, { gems: 14 })), b = await up(e, Object.assign({}, start, { gems: 15, setT: 6 }));
        ok('#6120 ' + n + ': the same or newer settings time: stored as before', a.status === 200 && b.status === 200 && (await read(e)).gems === 15 && (enf ? rowOf(e, 'saves').gems === 10 : rowOf(e, 'saves').gems === 15 && rowOf(e, 'famsave').gems === 15), [a.status, b.status].join()); } }
    { const e = fresh6(), r = await put({ v: 4, gems: 1 }, {}, FAM, e); ok('#6120 the first upload of a new family is stored', r.status === 200 && rowOf(e, 'saves').gems === 1 && rowOf(e, 'famsave').gems === 1); }
    { const e = fresh6(), r = await put({ v: 4, gems: 1 }, {}, FAM, broken(q => /^INSERT INTO (fam)?save/.test(q), e)), j = await J6(r); ok('#6120 a refused upload still answers 503 with the reason', r.status === 503 && j.error === 'store' && j.why === REFUSED, r.status); }
    Date.now = realNow; }

  // ---------- #6257 which devices are in use: the switch waits until each one is connected and has uploaded ----------
  { const e = fresh6(), rows = () => Object.fromEntries(e.DB.db.prepare('SELECT dev,kind,ok FROM famuse').all().map(r => [r.dev, r.ok + ':' + r.kind]));
    const G = (dev, h = {}) => f('/api/save/' + FAM, { headers: Object.assign({ 'user-agent': 'UA-tab' }, dev ? { 'x-game-dev': dev } : {}, h) }, e), U = (o, dev, h = {}) => put(o, Object.assign({ 'user-agent': 'UA-tab' }, dev ? { 'x-game-dev': dev } : {}, h), FAM, e);
    ok('#6257 the migration starts the watch', +(e.DB.db.prepare("SELECT v FROM meta WHERE k='fam_use_at'").get() || {}).v > 0);
    await U({ v: 4, gems: 1 }, 'kidtab01.tablet'); await G('mumphone.phone'); await G('server'); await G('');
    ok('#6257 a device that is not connected is noted on a read and on an upload; a bare read with no device id is not (a tool, not the game)', JSON.stringify(rows()) === JSON.stringify({ 'kidtab01': '0:tablet', 'mumphone': '0:phone', server: '0:' }), JSON.stringify(rows()));
    await G('<script>.tablet'); ok('#6257 a device id of another shape is not stored', Object.keys(rows()).length === 3, JSON.stringify(rows()));
    const p2 = await f('/api/pair', { method: 'POST', headers: { origin: SITE, 'cf-connecting-ip': '7.7.7.7' }, body: JSON.stringify({ code: CODE, label: 'טאבלט' }) }, e), K = { cookie: ck(p2) };
    await G('kidtab01.tablet', K);
    ok('#6257 connected but nothing uploaded yet: still waiting (what it holds has not gone up)', rows().kidtab01 === '0:tablet', rows().kidtab01);
    const held = await U({ v: 4, gems: 40 }, 'kidtab01.tablet', K);
    ok('#6257 the held play goes up and the device is ready', held.status === 200 && rowOf(e, 'famsave').gems === 40 && rows().kidtab01 === '1:tablet', JSON.stringify(rows()));
    await G('server', K); ok('#6257 the server copy only reads: a connected read makes it ready', rows().server === '1:', rows().server);
    ok('#6257 an upload that is not stored does not make a device ready', (await put({ v: 4, gems: 1 }, Object.assign({ 'x-game-dev': 'mumphone.phone' }, K), FAM, broken(q => /^INSERT INTO (fam)?save/.test(q), e))).status === 503 && rows().mumphone === '0:phone');
    await U({ v: 4, gems: 41 }, '', { origin: SITE }); const ua = Object.keys(rows()).find(k => k.startsWith('ua:'));
    ok('#6257 a page from before this change (no device id) that uploads is noted by its browser', !!ua && rows()[ua] === '0:', JSON.stringify(rows()));
    await U({ v: 4, gems: 42 }, 'kidtab01.tablet', K);
    ok('#6788 a connected upload preserves the legacy note from an identical browser', rows()[ua] === '0:' && rows().kidtab01 === '1:tablet', JSON.stringify(rows()));
    const K2 = { cookie: ck(await pair(CODE, '7.7.7.8', {}, e)) };
    await U({ v: 4, gems: 43 }, '', K);
    await U({ v: 4, gems: 44 }, '', K2);
    ok('#6788 two connected legacy pages with the same browser each have their own note',
      Object.keys(rows()).filter(k => k.startsWith('paired:') && rows()[k] === '1:').length === 2 && rows()[ua] === '0:', JSON.stringify(rows()));
    const bad = await f('/api/save/' + FAM, { headers: { 'x-game-dev': 'newdev01.phone' } }, broken(q => /famuse/.test(q), e));
    ok('#6257 a refused note never fails the read', bad.status === 200, bad.status);
    const before = e.DB.db.prepare('SELECT seen FROM famuse WHERE dev=?').get('mumphone').seen; await G('mumphone.phone');
    ok('#6257 the note is written at most once an hour', e.DB.db.prepare('SELECT seen FROM famuse WHERE dev=?').get('mumphone').seen === before);
    // held play and the undo
    e.DB.db.prepare("INSERT INTO meta(k,v) VALUES('fam_enforce','1'),('fam_enforce_at','1')").run();
    ok('#6257 switch on: a connected device that was offline uploads what it holds', (await U({ v: 4, gems: 50 }, 'kidtab01.tablet', K)).status === 200 && rowOf(e, 'famsave').gems === 50);
    ok('#6257 switch on: the server copy still reads with its connection', (await G('server', K)).status === 200);
    e.DB.db.prepare("UPDATE meta SET v='0' WHERE k='fam_enforce'").run();
    ok('#6257 undo: every device reads and uploads again, the newest save stays', (await (await G('mumphone.phone')).json()).gems === 50 && (await U({ v: 4, gems: 51 }, 'mumphone.phone')).status === 200 && rowOf(e, 'famsave').gems === 51 && rowOf(e, 'saves').gems === 51); }

  // ---------- the address of one deployment has no family save ----------
  { const e = fresh6(), at = (h, p, o = {}) => m.default.fetch(new Request('https://' + h + p, Object.assign({}, o, { headers: { 'content-type': 'application/json', origin: 'https://' + h } })), e), SV = '/api/save/' + FAM, one = 'abcd1234.oren-game.pages.dev', main = 'oren-game.pages.dev', body = JSON.stringify({ v: 4, gems: 9 });
    await at(main, SV, { method: 'PUT', body }); const n = await Promise.all([at(one, SV), at(one, SV, { method: 'PUT', body: JSON.stringify({ v: 4, gems: 1 }) }), at(one, '/api/savehist'), at(one, '/api/savehist/restore', { method: 'POST', body: '{"hid":1}' })]);
    ok('a deployment address: no read, upload, list or restore of the family save', n.every(r => r.status === 403) && rowOf(e, 'saves').gems === 9, n.map(r => r.status).join());
    ok('... the main address reads it, and the smoke check\'s own save works on both', (await at(main, SV)).status === 200 && (await at(one, '/api/save/' + 'b1'.repeat(16), { method: 'PUT', body: JSON.stringify({ v: 4, smoke: 'x' }) })).status === 200); }

  // ---------- the page and the built files ----------
  const pg = await f('/pair'); const ph = await pg.text();
  ok('/pair page: parent form, not kept in caches', pg.status === 200 && /text\/html/.test(pg.headers.get('content-type')) && pg.headers.get('cache-control') === 'no-store' && /id="c"/.test(ph) && /\/api\/pair/.test(ph) && !ph.includes(CODE));
  const built = ['index.html', path.join('cf', 'public', 'index.html'), path.join('cf', 'public', 'sw.js')].map(p => fs.readFileSync(path.join(L.ROOT, p), 'utf8')).join('\n');
  ok('no family secret name or value in the built page or service worker', !/FAMILY_(CODE|SIGN|ADMIN_KEY)/.test(built) && !built.includes(env.FAMILY_SIGN));

  L.finish('famdev', res);
})().catch(e => { console.log(res.join('\n')); console.log('FAIL crashed — ' + e.stack); console.log('RESULT famdev 0 1'); process.exitCode = 1; });
