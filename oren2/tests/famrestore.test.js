// #4474 Bring back an earlier version of the family save: the worker side, on a real SQLite database with the deploy's migrations (test family only, never the real save).
// GET /api/savehist lists the stored earlier versions by date only; POST /api/savehist/restore {hid} keeps the current save first, then puts the chosen version
// in place with a newer restore stamp (rst); a device that still holds the newer save cannot write over it afterwards (409), whatever the sync does.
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
  const SITE = 'https://oren.test', FAM = 'a0'.repeat(16);
  const f = (u, o = {}, e = env) => m.default.fetch(new Request(SITE + u, o), e);
  const put = (body, h = {}) => f('/api/save/' + FAM, { method: 'PUT', headers: Object.assign({ origin: SITE, 'content-type': 'application/json' }, h), body: JSON.stringify(body) });
  const post = (u, body, h = {}) => f(u, { method: 'POST', headers: Object.assign({ origin: SITE, 'content-type': 'application/json' }, h), body: JSON.stringify(body) });
  const row = (t, id = FAM) => { const r = DB.prepare('SELECT data FROM ' + t + ' WHERE id=?').get(id); return r ? JSON.parse(r.data) : null; };
  const hist = () => DB.prepare("SELECT hid,data,at FROM save_hist WHERE src='famsave' AND id=? ORDER BY hid").all(FAM);
  const DAY = 86400000, now = Date.now();

  // a test family with three stored earlier versions (two older than an hour, so the history trigger kept them) and a current save
  DB.prepare('INSERT INTO famsave(id,data,updated) VALUES(?,?,?)').run(FAM, JSON.stringify({ v: 4, gems: 10, t: 1 }), 1);
  DB.prepare("INSERT INTO meta(k,v) VALUES('fam_enforce_at','1')").run();   // famsave is the family save from now on
  const ins = (gems, at) => DB.prepare("INSERT INTO save_hist(src,id,data,at) VALUES('famsave',?,?,?)").run(FAM, JSON.stringify({ v: 4, gems, t: 1 }), at);
  ins(20, now - 3 * DAY); ins(30, now - 2 * DAY); ins(40, now - 1 * DAY);
  DB.prepare("INSERT INTO save_hist(src,id,data,at) VALUES('saves',?,?,?)").run(FAM, JSON.stringify({ v: 4, gems: 99, t: 1 }), now - DAY);   // another table's history: never offered
  DB.prepare("INSERT INTO save_hist(src,id,data,at) VALUES('famsave',?,?,?)").run('b1'.repeat(16), JSON.stringify({ v: 4, gems: 98 }), now - DAY);   // another save's history: never offered

  // ---------- the list: dates only ----------
  const l0 = await f('/api/savehist'); const lj = await l0.json();
  ok('the list gives the earlier versions of the family save, newest first', l0.status === 200 && Array.isArray(lj.list) && lj.list.length === 3 && lj.list[0].at > lj.list[2].at, JSON.stringify(lj).slice(0, 200));
  ok('the list holds a number and a date only: no save content, no play data', lj.list.every(x => Object.keys(x).sort().join() === 'at,h') && !JSON.stringify(lj).includes('gems'));
  ok('another save or another table is not in the list', lj.list.length === 3);
  ok('the list answers only to GET', (await f('/api/savehist', { method: 'POST', headers: { origin: SITE } })).status === 405);
  const hid = k => lj.list[k].h;   // 0 = newest (gems 40), 2 = oldest (gems 20)

  // ---------- refusals change nothing ----------
  const before = JSON.stringify([row('famsave'), hist().length]);
  ok('restore from another page address is refused', (await post('/api/savehist/restore', { hid: hid(1) }, { origin: 'https://elsewhere.test' })).status === 403);
  ok('restore with no number or a number that is not in this list is refused',
    (await post('/api/savehist/restore', {})).status === 400 && (await post('/api/savehist/restore', { hid: 99999 })).status === 404 &&
    (await post('/api/savehist/restore', { hid: DB.prepare("SELECT hid FROM save_hist WHERE src='saves'").get().hid })).status === 404 &&
    (await post('/api/savehist/restore', { hid: DB.prepare("SELECT hid FROM save_hist WHERE id=?").get('b1'.repeat(16)).hid })).status === 404);
  DB.prepare("INSERT INTO save_hist(src,id,data,at) VALUES('famsave',?,?,?)").run(FAM, '{not json', now - 4 * DAY);
  const badH = DB.prepare("SELECT hid FROM save_hist WHERE data='{not json'").get().hid;
  ok('a stored version that cannot be read is refused (422), nothing changes', (await post('/api/savehist/restore', { hid: badH })).status === 422);
  DB.prepare('DELETE FROM save_hist WHERE hid=?').run(badH);
  ok('after the refusals: the save and the history are as before', JSON.stringify([row('famsave'), hist().length]) === before);

  // ---------- restore the oldest version (gems 20) ----------
  const nHist = hist().length;
  const r1 = await post('/api/savehist/restore', { hid: hid(2) }); const j1 = await r1.json();
  ok('restore: the chosen version is the family save now, with a restore stamp', r1.status === 200 && j1.ok === true && row('famsave').gems === 20 && row('famsave').rst === j1.rst && j1.rst >= now, JSON.stringify(j1));
  ok('restore: the current save was kept first (a new entry in the history with gems 10)', hist().length === nHist + 1 && hist().some(h => JSON.parse(h.data).gems === 10));
  const l1 = (await (await f('/api/savehist')).json()).list;
  ok('the kept current save is listed by date, so the restore can be undone from the same place', l1.length === 4 && l1.some(x => x.h === hist().find(h => JSON.parse(h.data).gems === 10).hid));
  ok('a read of the family save gives the restored one', (await (await f('/api/save/' + FAM)).json()).gems === 20);

  // ---------- a device holding the newer save cannot write over it ----------
  const old = await put({ v: 4, gems: 55, t: Date.now(), ft: { gems: Date.now() } });   // a device that never saw the restore (no rst)
  ok('a device holding the newer save: its upload is refused (409), the restored one stays', old.status === 409 && row('famsave').gems === 20, String(old.status));
  const same = await put(Object.assign({}, row('famsave'), { gems: 21, ft: { gems: Date.now() } }));
  ok('a device that took the restored save (same stamp) can save on', same.status === 200 && row('famsave').gems === 21 && row('famsave').rst === j1.rst);
  const lower = await put({ v: 4, gems: 70, rst: j1.rst - 1, ft: { gems: Date.now() } });
  ok('an upload with an older stamp is refused too', lower.status === 409 && row('famsave').gems === 21);
  const newer = await put({ v: 4, gems: 70, rst: j1.rst + 1000, ft: { gems: Date.now() } });
  ok('#5772 an upload cannot raise the restore stamp: refused, nothing changes (only the restore route raises it)', newer.status === 409 && row('famsave').gems === 21 && row('famsave').rst === j1.rst);

  // ---------- undo: restore the kept current save ----------
  const keptH = l1.find(x => JSON.parse(DB.prepare('SELECT data FROM save_hist WHERE hid=?').get(x.h).data).gems === 10).h;
  const r2 = await post('/api/savehist/restore', { hid: keptH }); const j2 = await r2.json();
  ok('undo: the save from before the restore is back, with a newer stamp than the first restore', r2.status === 200 && row('famsave').gems === 10 && j2.rst > j1.rst, JSON.stringify(j2));
  ok('undo: the save from after the first restore is kept too (it can be restored again)', hist().some(h => JSON.parse(h.data).gems === 21));

  // ---------- #5772 a device's own save (a backup import, a full reset) goes through the same route ----------
  { const was = row('famsave'), n = hist().length, far = now + 9e12;
    const r = await post('/api/savehist/restore', { save: { v: 4, gems: 5, rst: far, ft: { gems: 1 } } }), j = await r.json();
    ok('own save: it is the family save now; the server gives the stamp, not the device', r.status === 200 && row('famsave').gems === 5 && row('famsave').rst === j.rst && j.rst > was.rst && j.rst < far, JSON.stringify(j));
    ok('own save: the save from before is kept first', hist().length === n + 1 && hist().some(h => JSON.parse(h.data).rst === was.rst && JSON.parse(h.data).gems === was.gems));
    const cur = JSON.stringify(row('famsave'));
    ok('own save: refused from another page address, not a save, or too big; nothing changes',
      (await post('/api/savehist/restore', { save: { v: 4, gems: 6 } }, { origin: 'https://elsewhere.test' })).status === 403 && (await post('/api/savehist/restore', { save: { gems: 6 } })).status === 400 &&
      (await post('/api/savehist/restore', { save: { v: 4, x: 'a'.repeat(300001) } })).status === 413 && JSON.stringify(row('famsave')) === cur);
    ok('own save: undone from the same list', (await post('/api/savehist/restore', { hid: hist().find(h => JSON.parse(h.data).rst === was.rst && JSON.parse(h.data).gems === was.gems).hid })).status === 200 && row('famsave').gems === was.gems); }

  // ---------- the switch on: only connected devices ----------
  DB.prepare("INSERT INTO meta(k,v) VALUES('fam_enforce','1') ON CONFLICT(k) DO UPDATE SET v=excluded.v").run();
  ok('switch on: a device that is not connected cannot list or restore', (await f('/api/savehist')).status === 401 && (await post('/api/savehist/restore', { hid: hid(1) })).status === 401 && row('famsave').gems === 10);
  const pr = await f('/api/pair', { method: 'POST', headers: { origin: SITE, 'content-type': 'application/json', 'cf-connecting-ip': '9.9.9.9' }, body: JSON.stringify({ code: CODE, label: 'טאבלט' }) });
  const C = { cookie: (pr.headers.get('set-cookie') || '').split(';')[0] };
  ok('switch on: a connected device lists and restores', (await f('/api/savehist', { headers: C })).status === 200 && (await post('/api/savehist/restore', { hid: hid(1) }, C)).status === 200 && row('famsave').gems === 30);

  // ---------- switch off: the older saves table follows (the way back) ----------
  DB.prepare("UPDATE meta SET v='0' WHERE k='fam_enforce'").run();
  const r3 = await post('/api/savehist/restore', { hid: hid(0) });
  ok('switch off: the restored version is also in saves, so an older deployment reads it', r3.status === 200 && row('famsave').gems === 40 && row('saves').gems === 40 && row('saves').rst === row('famsave').rst);

  console.log(res.join('\n')); const bad = res.filter(x => x.startsWith('FAIL')).length; console.log('RESULT famrestore ' + (res.length - bad) + ' ' + bad); process.exit(bad ? 1 : 0);
})().catch(e => { console.log(res.join('\n')); console.log('FAIL crashed — ' + (e && e.stack || e)); console.log('RESULT famrestore 0 1'); process.exit(1); });
