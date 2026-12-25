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
    const pp = (p, b, h = {}) => f('/api/pp/' + FAM + '/' + p, { method: 'POST', headers: h, body: JSON.stringify(b) });
    for (const ep of [EVIL, 'https://fcm.googleapis.com.elsewhere.test/x1234567', 'https://fcm.googleapis.com@elsewhere.test/x1234567', 'https://fcm.googleapis.com:8443/x1234567'])
      ok('#5926 an address that is no push service is refused: ' + ep, (await pp('sub', { endpoint: ep })).status === 400);
    for (const ep of [FCM, 'https://web.push.apple.com/QGabcdefgh', 'https://updates.push.services.mozilla.com/wpush/v2/gAAAA', 'https://wns2-db5p.notify.windows.com/w/?token=abcd'])
      ok('#5926 the browsers\' push services are taken: ' + new URL(ep).hostname, (await pp('sub', { endpoint: ep })).status === 200);
    // a stored address from before the check is not called; a good one is
    const key = [...kv.keys()].find(k => k.startsWith('pp:')); kv.set(key, JSON.stringify({ subs: [{ endpoint: EVIL }, { endpoint: FCM }] }));
    const pair2 = await crypto.subtle.generateKey({ name: 'ECDSA', namedCurve: 'P-256' }, true, ['sign']), jwk = await crypto.subtle.exportKey('jwk', pair2.privateKey);
    const pub = Buffer.from(await crypto.subtle.exportKey('raw', pair2.publicKey)).toString('base64url'), V = Object.assign({ VAPID_PUBLIC_KEY: pub, VAPID_PRIVATE_KEY: jwk.d }, env);
    const called = [], real = globalThis.fetch; globalThis.fetch = async u => { called.push(String(u)); return new Response('', { status: 201 }); };
    try { await f('/api/pp/' + FAM + '/ask', { method: 'POST', body: JSON.stringify({ i: 'q1', x: 'x' }) }, V); } finally { globalThis.fetch = real; }
    ok('#5926 only the push service is called', called.length === 1 && called[0] === FCM, JSON.stringify(called));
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

  // #6019 devices that are not connected share an hourly budget of log uploads; a connected device is never held back by it
  { const E = Object.assign({}, env, { LOG_QUOTA: '35000' }), at = "SELECT v FROM meta WHERE k>='lq:' AND k<'lq;'", n = () => DB.prepare("SELECT count(*) AS n FROM evlog WHERE sid='sess6019'").get().n;
    const send = (h = {}, ev = [{ i: 1, t: Date.now(), k: 'tap' }]) => f('/api/log', { method: 'POST', headers: h, body: JSON.stringify({ fam: FAM, sid: 'sess6019', tz: 0, ev }) }, E);
    DB.prepare("DELETE FROM meta WHERE k>='lq:' AND k<'lq;'").run(); DB.prepare("INSERT INTO meta(k,v) VALUES('lq:2020-01-01T00','9')").run();
    const s = []; for (let i = 0; i < 3; i++) s.push((await send()).status);
    ok('#6019 not connected: uploads inside the hourly budget are stored', s.join() === '200,200,200' && n() === 3, s.join());
    const used = DB.prepare(at + " ORDER BY k DESC").get().v, late = await send();
    ok('#6019 not connected: over the budget is 429 (the game keeps those events), nothing stored or counted', late.status === 429 && n() === 3 && DB.prepare(at + " ORDER BY k DESC").get().v === used, late.status + ' ' + used);
    ok('#6019 a connected device is stored even then', (await send(C)).status === 200 && n() === 4);
    ok('#6019 a cookie with a wrong signature counts as not connected', (await send({ cookie: '__Host-fam=v1.' + 'a'.repeat(32) + '.' + 'b'.repeat(64) })).status === 429);
    DB.prepare("DELETE FROM meta WHERE k>='lq:2021' AND k<'lq;'").run();
    const big = [...Array(300)].map((_, i) => ({ i, t: Date.now(), k: 'tap', s: 'x'.repeat(60) }));
    ok('#6019 a big upload takes its size from the budget', (await send({}, big)).status === 200 && (await send()).status === 429);
    DB.prepare("DELETE FROM meta WHERE k='evprune'").run(); const m2 = await import(require('url').pathToFileURL(path.join(L.ROOT, 'cf', 'dist', '_worker.js')).href + '?iso6019');
    await m2.default.fetch(new Request('https://oren.test/api/log', { method: 'POST', headers: C, body: JSON.stringify({ fam: FAM, sid: 'sess6019', tz: 0, ev: [{ i: 1, t: Date.now(), k: 'tap' }] }) }), E);
    ok('#6019 budgets of past hours are removed', !DB.prepare("SELECT 1 FROM meta WHERE k='lq:2020-01-01T00'").get()); }

  // ---------- the page and the built files ----------
  const pg = await f('/pair'); const ph = await pg.text();
  ok('/pair page: parent form, not kept in caches', pg.status === 200 && /text\/html/.test(pg.headers.get('content-type')) && pg.headers.get('cache-control') === 'no-store' && /id="c"/.test(ph) && /\/api\/pair/.test(ph) && !ph.includes(CODE));
  const built = ['index.html', path.join('cf', 'public', 'index.html'), path.join('cf', 'public', 'sw.js')].map(p => fs.readFileSync(path.join(L.ROOT, p), 'utf8')).join('\n');
  ok('no family secret name or value in the built page or service worker', !/FAMILY_(CODE|SIGN|ADMIN_KEY)/.test(built) && !built.includes(env.FAMILY_SIGN));

  L.finish('famdev', res);
})().catch(e => { console.log(res.join('\n')); console.log('FAIL crashed — ' + e.stack); console.log('RESULT famdev 0 1'); process.exitCode = 1; });
