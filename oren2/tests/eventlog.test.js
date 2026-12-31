// #348 game event log: track(kind,data) on the device -> batches to /api/log (one D1 row per batch) -> /api/log/summary.
// Part 1: the worker bundle with an in-memory SQLite standing in for D1 (batching, validation, summary, prune, write budget).
// Part 2: the real page served by that worker in a browser: play two questions, then the summary shows them; buffer cap, session cap, no retry loop.
const L = require('./lib');
const W = require('./walk');
const path = require('path'), http = require('http');
const { chromium } = require('playwright');
const { DatabaseSync } = require('node:sqlite');
const sleep = ms => new Promise(r => setTimeout(r, ms));
const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
// a tiny D1: prepare(sql).bind(...).run/all/first + exec, every statement logged (to count writes)
function fakeD1() {
  const db = new DatabaseSync(':memory:'), log = [];
  const st = sql => { let a = []; return { bind(...x) { a = x; return this; },
    async run() { log.push(sql); const r = db.prepare(sql).run(...a); return { meta: { last_row_id: Number(r.lastInsertRowid), changes: r.changes } }; },
    async all() { log.push(sql); return { results: db.prepare(sql).all(...a) }; },
    async first() { log.push(sql); return db.prepare(sql).get(...a) || null; } }; };
  return { db, log, prepare: st, exec: async sql => { db.exec(sql); } };
}
// #6723 Exercise the client sender with synthetic play, a local storage stub, and HTTP responses.
async function outageRegression(ok) {
  const { readFileSync } = require('node:fs');
  const vm = require('node:vm');
  const core = readFileSync(path.join(__dirname, '../core.html'), 'utf8');
  const source = core.slice(core.indexOf('const adultOn='), core.indexOf('const COACH_DONE='));
  const storage = new Map(), landed = [];
  let status = 200, tracked = 0, rejectPoison = false;
  async function load() {
    const listeners = {};
    const page = {
      BUILD: 'test', FAM: { on: true, id: 'family' }, kidSave: null,
      navigator: { sendBeacon: () => false }, location: { protocol: 'https:', hostname: 'localhost', host: 'localhost', search: '' },
      screen: {}, innerWidth: 800, innerHeight: 600, devicePixelRatio: 1,
      document: { addEventListener() {} }, console: {},
      addEventListener: (kind, fn) => { listeners[kind] = fn; },
      setTimeout() {}, clearTimeout() {}, setInterval() {},
      localStorage: { getItem: k => storage.get(k), setItem: (k, v) => storage.set(k, v), removeItem: k => storage.delete(k) },
      fetch: async (url, { body }) => {
        const { ev } = JSON.parse(body);
        const code = rejectPoison && ev.some(e => e.k === 'pzn') ? 400 : status;
        if (code === 200) landed.push(...ev);
        return { status: code, ok: code === 200 };
      }
    };
    page.window = page;
    const run = script => vm.runInContext(script, context);
    const context = vm.createContext(page);
    run(source);
    tracked++; // ss
    run('evStart()');
    await new Promise(setImmediate);
    return {
      track(kind, data) { tracked++; run('track(' + JSON.stringify(kind) + ',' + JSON.stringify(data) + ')'); },
      end() { tracked++; listeners.pagehide({}); },
      async send() { run("evFlush('sync')"); await new Promise(setImmediate); },
      buffer: () => run('EV.buf.slice()')
    };
  }
  const first = await load();
  first.track('mis', { m: 'synthetic' });
  first.track('ans', { q: 'synthetic', ok: 1 });
  first.track('mdone', { m: 'synthetic' });
  for (let i = 0; i < 600; i++) first.track('tap', { tg: '#synthetic' });
  let oneWaiting = true;
  for (let i = 0; i < 160; i++) {
    status = i % 2 ? 404 : 405;
    first.track('fs', { r: 'fail' });
    first.track('sync', {});
    first.track('sout', { out: 'fail' });
    first.track('retry', { what: 'save' });
    await first.send();
    oneWaiting &&= first.buffer().filter(e => e.k === 'drp').length === 1;
  }
  first.end();
  const saved = JSON.parse(storage.get('oren4-ev'));
  ok('#2774 the refused marker and pending drops survive in local storage',
    saved.ev.filter(e => e.k === 'drp').length === 1 && saved.drop > 0 && saved.dm === saved.drop);
  status = 200;
  const next = await load(); // reload with the previous page's backlog still stored
  next.end();
  for (let i = 0; i < 8; i++) await next.send();
  const count = kind => landed.filter(e => e.k === kind).length;
  const markers = landed.filter(e => e.k === 'drp');
  const cuts = tracked - landed.filter(e => !['drp', 'snd', 'prv'].includes(e.k)).length;
  ok('#6723 at most one waiting drop marker through 404/405 refusals', oneWaiting);
  ok('#6723 the retained answers, missions, sessions and taps reach the server', count('ans') === 1 &&
    count('mis') === 1 && count('mdone') === 1 && count('ss') === 2 && count('se') === 2 && count('tap') >= 590);
  ok('#6723 one recovered marker accounts for every cut', markers.length === 1 && markers[0].n === cuts,
    JSON.stringify({ markers: markers.length, cuts, marked: markers.reduce((n, e) => n + e.n, 0) }));
  const reported = landed.filter(e => e.k === 'se').reduce((n, e) => n + e.drop, 0);
  ok('#6723 session ends together report each cut once across reload', reported === cuts, reported + ' vs ' + cuts);

  // The permanent-refusal path still splits a batch and reissues the marker
  // with the additional cut when the singleton poison event is rejected.
  const before = landed.length;
  rejectPoison = true;
  next.track('pzn', {});
  next.track('ans', { q: 'after-poison', ok: 1 });
  for (let i = 0; i < 601; i++) next.track('tap', { tg: '#poison-test' });
  for (let i = 0; i < 30 && next.buffer().length; i++) await next.send();
  const recovered = landed.slice(before);
  const poisonCuts = 603 - recovered.filter(e => ['ans', 'tap'].includes(e.k)).length;
  ok('#1728 / #3946 the permanent refusal cuts the poison event and preserves the marker',
    recovered.some(e => e.k === 'ans' && e.q === 'after-poison') &&
    recovered.filter(e => e.k === 'drp').reduce((n, e) => n + e.n, 0) === poisonCuts &&
    recovered.every(e => e.k !== 'pzn'));
}
(async () => {
  await outageRegression(ok);
  const m = L.site(await import(require('url').pathToFileURL(path.join(L.ROOT, 'cf', 'dist', '_worker.js')).href));
  const kv = new Map(); const KV = { get: async k => kv.get(k) || null, put: async (k, v) => { kv.set(k, v); }, delete: async k => { kv.delete(k); }, list: async o => ({ keys: [...kv.keys()].filter(k => k.startsWith(o.prefix)).map(name => ({ name })) }) };
  const D1 = fakeD1(); const env = { DIAG_KEY: 'sekret', LOG_READ_KEY: 'rd-key-675', SAVES: KV, DB: D1 };
  const f = (u, o, e = env) => m.default.fetch(new Request('https://oren.test' + u, o), e);
  const fam = 'a0'.repeat(16), H = { headers: { 'x-admin-key': 'sekret' } };
  const post = (b, e) => f('/api/log', { method: 'POST', body: typeof b === 'string' ? b : JSON.stringify(b) }, e);
  const rows = () => D1.db.prepare('SELECT * FROM evlog').all();
  const fresh = () => D1.db.exec("DELETE FROM meta WHERE k LIKE 'rc:%'");   // #5379 summary answers are kept 5 minutes: forget them before reading new batches
  const t0 = Date.now();
  // ---------- part 1: server ----------
  { const ev = [{ i: 1, t: t0, k: 'ss', dev: 'desktop' }, { i: 2, t: t0 + 1000, k: 'mis', m: 'add-0' }, { i: 3, t: t0 + 2000, k: 'q', m: 'add-0', q: 'x1' },
      { i: 4, t: t0 + 5000, k: 'ans', m: 'add-0', q: 'x1', ok: 1, ms: 3000 }, { i: 5, t: t0 + 6000, k: 'q', m: 'add-0', q: 'x2' },
      { i: 6, t: t0 + 9000, k: 'ans', m: 'add-0', q: 'x2', ok: 0, ms: 3000 }, { i: 7, t: t0 + 10000, k: 'help', h: 'tip' },
      { i: 8, t: t0 + 11000, k: 'pop', p: 'tb' }, { i: 9, t: t0 + 12000, k: 'voice', src: 'google' }, { i: 10, t: t0 + 13000, k: 'voice', src: 'browser', why: 'timeout' },
      { i: 11, t: t0 + 14000, k: 'err', msg: 'boom', s: 'sPlay', nest: { a: 1 }, long: 'z'.repeat(500) }, { i: 12, t: t0 + 15000, k: 'tap', s: 'sPlay', tg: '#btnBack' }];
    const w0 = D1.log.length;
    const r = await post({ fam, sid: 'abcd1234', tz: -120, ev }); const j = await r.json();
    ok('log: a batch is stored', r.status === 200 && j.ok && j.n === ev.length, JSON.stringify(j));
    const R = rows(); ok('log: one D1 row per batch (one write)', R.length === 1 && R[0].n === ev.length && D1.log.slice(w0).filter(s => /^\s*(INSERT|UPDATE|REPLACE)/i.test(s) && !/INTO meta\(k,v\) VALUES\('evprune'/.test(s)).length === 1 /* #4886 the hourly prune slot claim is not the batch's write */, String(R.length));
    ok('log: only a short hash of the family id is kept', R[0].fam.length === 6 && !JSON.stringify(R).includes(fam));
    const st = JSON.parse(R[0].ev); ok('log: nested objects dropped, long strings cut', st[10].nest === undefined && st[10].long.length <= 160 && st[10].msg === 'boom', JSON.stringify(st[10]).slice(0, 120));
    const w1 = D1.log.length; await post({ fam, sid: 'abcd1234', tz: -120, ev: [{ i: 13, t: t0 + 16000, k: 'tap', s: 'sPlay', tg: '.key' }] });
    ok('log: a second batch is one more INSERT and no extra prune write', D1.log.slice(w1).filter(s => /^\s*(INSERT|DELETE|UPDATE)/i.test(s)).length === 1, JSON.stringify(D1.log.slice(w1)));
    ok('log: bad family id / bad body / empty / too many events rejected', (await post({ fam: 'x', sid: 'abcd1234', ev })).status === 400 && (await post('x')).status === 400
      && (await post({ fam, sid: 'abcd1234', ev: [] })).status === 400 && (await post({ fam, sid: 'abcd1234', ev: Array(401).fill({ k: 'tap', t: t0 }) })).status === 400 && (await post({ fam, sid: '!', ev })).status === 400);
    ok('log: oversized batch rejected (413)', (await post({ fam, sid: 'abcd1234', ev: [{ k: 'tap', t: t0, x: 'a'.repeat(70000) }] })).status === 413);
    ok('log: GET on /api/log is 405 (with a key; 401 without)', (await f('/api/log', H)).status === 405 && (await f('/api/log')).status === 401);
    const nk = new Map(); const noDb = await post({ fam, sid: 'abcd1234', ev }, { SAVES: { ...KV, put: async (k, v) => nk.set(k, v) } });
    ok('log: no D1 = 503 and nothing written to KV (1k writes a day)', noDb.status === 503 && nk.size === 0);
    // #675 every GET under /api/log needs the parent key (DIAG_KEY) or the separate read token (LOG_READ_KEY): no key = 401, no data
    { const RK = { headers: { 'x-admin-key': 'rd-key-675' } }, BAD = { headers: { 'x-admin-key': 'nope' } };
      for (const pth of ['/api/log/summary?days=7', '/api/log/raw', '/api/log/review', '/api/log/digest', '/api/log/nosuch', '/api/log']) {
        const a = await f(pth), at = await a.text(), b = await f(pth, BAD), c = await f(pth, H), d = await f(pth, RK);
        ok('#675 ' + pth + ': no key = 401 with no data', a.status === 401 && at.length < 40 && !/days|ev|sid|tap/.test(at), a.status + ' ' + at.slice(0, 80));
        ok('#675 ' + pth + ': wrong key = 401, the parent key and the read token both open it', b.status === 401 && c.status !== 401 && d.status !== 401, [b.status, c.status, d.status].join(' ')); }
      ok('#675 summary: the read token gives the same summary as the parent key', JSON.stringify(await (await f('/api/log/summary?days=7', RK)).json()) === JSON.stringify(await (await f('/api/log/summary?days=7', H)).json()));
      ok('#675 no secrets set = every read refused (an empty key never matches)', (await f('/api/log/summary', { headers: { 'x-admin-key': '' } }, { ...env, DIAG_KEY: undefined, LOG_READ_KEY: undefined })).status === 401
        && (await f('/api/log/summary', RK, { ...env, LOG_READ_KEY: '' })).status === 401); }
    // #715 the read token is read-only: summary 200, but a write or delete with it is refused and stores nothing
    { const RK = { headers: { 'x-admin-key': 'rd-key-675' } }, n0 = rows().length;
      ok('#715 LOG_READ_KEY reads /api/log/summary (200)', (await f('/api/log/summary?days=7', RK)).status === 200);
      const bad = []; for (const mt of ['DELETE', 'PUT', 'PATCH']) for (const pth of ['/api/log', '/api/log/summary', '/api/log/raw']) { const r = await f(pth, { method: mt, headers: { 'x-admin-key': 'rd-key-675' } }); if (r.status < 400) bad.push(mt + ' ' + pth + ' ' + r.status); }
      ok('#715 LOG_READ_KEY is refused on any write (DELETE/PUT/PATCH on every log path fail, nothing stored or removed)', !bad.length && rows().length === n0, bad.join(', ') + ' ' + rows().length + '/' + n0); }
    // #1567 the read key stays read-only: the admin endpoints (diag reports, tts admin writes) refuse it
    { const RK = { headers: { 'x-admin-key': 'rd-key-675' } }; const bad = [];
      for (const pth of ['/api/diag', '/api/diag?id=1']) { const r = await f(pth, RK); if (r.status !== 401) bad.push('GET ' + pth + ' ' + r.status); }
      for (const pth of ['/api/tts/ver', '/api/tts/review']) { const r = await f(pth, { method: 'POST', body: '{}', headers: { 'x-admin-key': 'rd-key-675' } }); if (r.status < 400 && r.status !== 503) bad.push('POST ' + pth + ' ' + r.status); }
      ok('#1567 LOG_READ_KEY is refused on the admin endpoints (/api/diag reads 401)', !bad.length, bad.join(', ')); }
    // #2091 the dot's own read key DOT_READ_KEY: header only, read routes only, refused on everything else at the door, every use audited, revoke = delete the secret, no expiry
    { const DK = 'dotk_' + 'd'.repeat(40), MT = 'mcp-' + 'm'.repeat(40), ED = { ...env, DOT_READ_KEY: DK, MCP_TOKEN: MT };
      const fd = (u, o, e = ED) => f(u, o, e), BEARER = { authorization: 'Bearer ' + DK }, XDOT = { 'x-dot-key': DK };
      const audit = async () => ((await (await f('/api/log/dot-audit', H, ED)).json()).uses || []);
      const READS = ['/api/log/summary?days=7', '/api/log/raw', '/api/log/review', '/api/log/digest?days=7', '/api/log/health'];
      for (const pth of READS) for (const [nm, h] of [['Authorization: Bearer', BEARER], ['x-dot-key', XDOT]]) {
        const r = await fd(pth, { headers: h }); ok('#2091 dot key (' + nm + ') opens ' + pth.split('?')[0] + ' (not 401/403)', r.status !== 401 && r.status !== 403, String(r.status)); }
      ok('#2091 dot key reads real data (summary has the day)', (await (await fd('/api/log/summary?days=7', { headers: BEARER })).json()).days.length >= 1);
      // header only: never in the URL, never in the cookie, never as the parent / read-token header; the other keys do not open the dot's header either
      for (const pth of READS) {
        const a = await fd(pth + (pth.includes('?') ? '&' : '?') + 'key=' + DK), b = await fd(pth, { headers: { cookie: 'dk=' + DK } }), c = await fd(pth, { headers: { 'x-admin-key': DK } });
        ok('#2091 ' + pth.split('?')[0] + ': the dot key in ?key=, in the dk cookie or in x-admin-key is refused 401', a.status === 401 && b.status === 401 && c.status === 401, [a.status, b.status, c.status].join(' ')); }
      ok('#2091 the read token and the parent key in the dot header do not open anything (separate keys)', (await fd('/api/log/raw', { headers: { 'x-dot-key': 'rd-key-675' } })).status === 401 && (await fd('/api/log/raw', { headers: { authorization: 'Bearer sekret' } })).status === 401);
      ok('#2091 wrong / short / empty dot key = 401; secret unset, empty or under 32 characters = every dot request refused',
        (await fd('/api/log/raw', { headers: { 'x-dot-key': 'nope' } })).status === 401 && (await fd('/api/log/raw', { headers: { authorization: 'Bearer ' } })).status === 401
        && (await fd('/api/log/raw', { headers: BEARER }, { ...ED, DOT_READ_KEY: undefined })).status === 401 && (await fd('/api/log/raw', { headers: BEARER }, { ...ED, DOT_READ_KEY: '' })).status === 401
        && (await fd('/api/log/raw', { headers: { 'x-dot-key': 'short' } }, { ...ED, DOT_READ_KEY: 'short' })).status === 401);
      ok('#2091 revoke = delete the secret: the same key stops working at once; no expiry (still works after the time moves on)', (await fd('/api/log/raw', { headers: BEARER }, { ...ED, DOT_READ_KEY: undefined })).status === 401
        && await (async () => { const real = Date.now; Date.now = () => real() + 400 * 864e5; try { return (await fd('/api/log/raw', { headers: BEARER })).status === 200; } finally { Date.now = real; } })());
      // never any write route, never /api/mcp, never the admin reads: every one is refused 403 at the door, and nothing is stored
      const n0 = rows().length, kv0 = kv.size, bad = [], VALID = JSON.stringify({ ts: Date.now(), overall: 'green', red: [], sections: [], trend: [] });
      const WRITES = [['POST', '/api/log', JSON.stringify({ fam, sid: 'dot00001', ev: [{ k: 'tap', t: Date.now() }] })], ['PUT', '/api/log/health', VALID], ['PUT', '/api/log/health?week=2026-W49', VALID],
        ['POST', '/api/log/summary', '{}'], ['DELETE', '/api/log/raw', ''], ['PATCH', '/api/log/review', '{}'], ['PUT', '/api/log', '{}'], ['POST', '/api/log/dot-audit', '{}'],
        ['PUT', '/api/save/' + fam, '{"v":4,"gems":99}'], ['DELETE', '/api/save/' + fam, ''], ['POST', '/api/tts/ver', '{}'], ['POST', '/api/tts/review', '{}'], ['POST', '/api/tts/pregen', '{}'], ['POST', '/api/tts/queue', '{}'],
        ['POST', '/api/tts/verify', '{}'], ['POST', '/api/tts/fix', '{}'], ['POST', '/api/pair', '{}'], ['POST', '/api/pp/subscribe', '{}'], ['POST', '/api/gh-webhook', '{}'], ['POST', '/api/console/x', '{}'],
        ['POST', '/api/mcp', '{"jsonrpc":"2.0","id":1,"method":"tools/list"}'], ['GET', '/api/mcp', ''], ['POST', '/mcp', '{}'], ['PUT', '/api/mcp', '{}']];
      for (const [mt, pth, body] of WRITES) for (const [nm, h] of [['Bearer', BEARER], ['x-dot-key', XDOT]]) {
        const r = await fd(pth, { method: mt, headers: { ...h, origin: 'https://oren.test' }, ...(mt === 'GET' || mt === 'DELETE' ? {} : { body }) }); if (r.status !== 403) bad.push(mt + ' ' + pth + ' (' + nm + ') ' + r.status); }
      ok('#2091 the dot key on every write route and on /api/mcp is refused 403 (' + WRITES.length * 2 + ' calls)', !bad.length, bad.join(', '));
      ok('#2091 ... and nothing was stored, changed or removed', rows().length === n0 && kv.size === kv0);
      const rd = []; for (const pth of ['/api/diag', '/api/diag?id=1', '/api/log/dot-audit', '/api/log/nosuch', '/api/tts/stats', '/api/tts/list', '/api/tts/listen', '/api/console/state', '/api/pp/vapid']) { const r = await fd(pth, { headers: BEARER }); if (r.status !== 403) rd.push(pth + ' ' + r.status); }
      ok('#2091 the dot key is also refused on the admin reads (diag, audit list, tts, console), 403', !rd.length, rd.join(', '));
      ok('#2091 the dot key cannot read the audit list; the parent key can, the read token cannot', (await f('/api/log/dot-audit', { headers: { 'x-admin-key': 'rd-key-675' } }, ED)).status === 401 && (await f('/api/log/dot-audit', H, ED)).status === 200);
      // audit: one row per use (also a refusal): time, method, route (no query), ok; never a key, a query or a body
      const U = await audit(), now = Date.now();
      ok('#2091 audit: every use is a row (route, method, time, ok), refusals too', U.length >= READS.length * 2 + WRITES.length * 2 && U.filter(x => x.at < now + 864e5).every(x => Math.abs(now - x.at) < 120000 && /^[A-Z]+$/.test(x.method) && x.route.startsWith('/') && (x.ok === 0 || x.ok === 1)), JSON.stringify(U.slice(0, 2)));
      ok('#2091 audit: reads are ok=1, writes are ok=0, no query string, no key and no content stored', U.some(x => x.route === '/api/log/raw' && x.method === 'GET' && x.ok === 1) && U.some(x => x.route === '/api/mcp' && x.method === 'POST' && x.ok === 0)
        && !U.some(x => x.route.includes('?') || x.route.includes('key=')) && !JSON.stringify(D1.db.prepare('SELECT * FROM dot_audit').all()).match(new RegExp(DK + '|sekret|rd-key-675|dot00001|week=')));
      const na = (await audit()).length; await fd('/api/log/raw', { headers: { 'x-dot-key': 'nope' } }); await fd('/api/log/raw', { headers: H });
      ok('#2091 audit: a wrong key or another key is not a dot use (no row)', (await audit()).length === na);
 }
    const s = await (await f('/api/log/summary?days=7', H)).json(); const d = s.days && s.days[0];
    ok('summary: one day with sessions, events and play minutes', s.days.length === 1 && d.sessions === 1 && d.events === 13 && d.min > 0.2 && d.min < 0.4, JSON.stringify(d));
    ok('summary: right/wrong per mission, questions and answer time', d.missions['add-0'] && d.missions['add-0'].open === 1 && d.missions['add-0'].q === 2 && d.missions['add-0'].right === 1 && d.missions['add-0'].wrong === 1 && d.missions['add-0'].ms === 3000 && d.right === 1 && d.wrong === 1, JSON.stringify(d.missions));
    ok('summary: help, popups, errors, taps, voice Google/browser share', d.help.tip === 1 && d.popups.tb === 1 && d.errors === 1 && d.taps === 2 && d.voice.google === 1 && d.voice.browser === 1 && d.voice.share === 0.5, JSON.stringify(d));
    ok('summary: no raw events without the admin key', s.raw === undefined && (await f('/api/log/summary?raw=50')).status === 401);
    const sr = await (await f('/api/log/summary?days=7&raw=5', H)).json();
    ok('summary: raw recent events (newest first) with the admin key', Array.isArray(sr.raw) && sr.raw.length === 5 && sr.raw[0].k === 'tap' && sr.raw[0].i === 13 && sr.raw[0].sid === 'abcd1234', JSON.stringify(sr.raw && sr.raw[0]));
    D1.db.prepare('INSERT INTO evlog(fam,sid,at,tz,n,ev) VALUES(?,?,?,?,?,?)').run('old', 'old00000', t0 - 31 * 864e5, 0, 1, JSON.stringify([{ k: 'tap', t: t0 - 31 * 864e5 }]));
    D1.db.prepare('INSERT INTO evlog(fam,sid,at,tz,n,ev) VALUES(?,?,?,?,?,?)').run('mid', 'mid00000', t0 - 20 * 864e5, 0, 1, JSON.stringify([{ k: 'tap', t: t0 - 20 * 864e5 }]));
    D1.db.prepare('INSERT INTO evlog(fam,sid,at,tz,n,ev) VALUES(?,?,?,?,?,?)').run('yr', 'yr000000', t0 - 366 * 864e5, 0, 1, JSON.stringify([{ k: 'tap', t: t0 - 366 * 864e5 }]));
    D1.db.prepare('INSERT INTO evlog(fam,sid,at,tz,n,ev) VALUES(?,?,?,?,?,?)').run('half', 'half0000', t0 - 200 * 864e5, 0, 1, JSON.stringify([{ k: 'tap', t: t0 - 200 * 864e5 }]));
    const s30 = await (async () => { const real = Date.now; Date.now = () => real() + 2 * 36e5; try { return await (await f('/api/log/summary?days=30', H)).json(); } finally { Date.now = real; } })();   // #2623 the prune is hourly now: the clock is 2 h on
    ok('#641 prune: raw events older than 365 days are deleted, newer ones (20, 31, 200 days) kept', !rows().some(x => x.fam === 'yr') && ['old', 'mid', 'half'].every(k => rows().some(x => x.fam === k)) && s30.days.length === 2, JSON.stringify(rows().map(x => x.fam)));
    D1.db.exec('DELETE FROM evlog'); }
  // #641 raw read with paging and filters: /api/log/raw?from&to&sid&k&n&after|before (admin key only)
  { const day = t0 - 5 * 864e5; const E = (i, k, sid) => ({ i, t: day + i * 1000, k, ...(sid ? { osid: sid } : {}) });
    D1.db.prepare('INSERT INTO evlog(fam,sid,at,tz,n,ev) VALUES(?,?,?,?,?,?)').run('f', 'sessa000', day + 4000, 0, 3, JSON.stringify([E(1, 'ss'), E(2, 'tap'), E(3, 'mis')]));
    D1.db.prepare('INSERT INTO evlog(fam,sid,at,tz,n,ev) VALUES(?,?,?,?,?,?)').run('f', 'sessb000', day + 7000, 0, 3, JSON.stringify([E(4, 'ss'), E(5, 'tap'), E(6, 'tap')]));
    D1.db.prepare('INSERT INTO evlog(fam,sid,at,tz,n,ev) VALUES(?,?,?,?,?,?)').run('f', 'sessc000', day + 9e7, 0, 1, JSON.stringify([E(90000, 'tap')]));   // the next day: outside `to`
    const raw = async (q, h = H) => { const r = await f('/api/log/raw?' + q, h); return r.status === 200 ? r.json() : { status: r.status }; };
    const Q = 'from=' + day + '&to=' + (day + 864e5);
    ok('#641 raw: no admin key = 401', (await raw(Q, {})).status === 401);
    const p1 = await raw(Q + '&n=3'), p2 = await raw(Q + '&n=3&after=' + encodeURIComponent(p1.next || ''));
    const all = (p1.ev || []).concat(p2.ev || []).map(e => e.i);
    ok('#641 raw paging: two pages of 3 events give 6 in order, no gaps or repeats', p1.ev.length === 3 && p2.ev.length === 3 && JSON.stringify(all) === '[1,2,3,4,5,6]' && !!p1.next && !p2.next, JSON.stringify({ p1, p2 }));
    ok('#641 raw: every event carries its session id', p1.ev[0].sid === 'sessa000' && p2.ev[0].sid === 'sessb000', JSON.stringify(p2.ev[0]));
    const one = await raw(Q + '&n=5000');
    ok('#641 raw: one page of up to 5000, only events inside from..to', one.ev.length === 6 && !one.next, JSON.stringify(one.ev.map(e => e.i)));
    // #4886 since=<row id>: only rows that arrived after that row (the hourly game-health tick reads only what is new); top = the newest row id read
    { const s0 = await raw(Q + '&n=5000&since=0'), maxId = D1.db.prepare('SELECT MAX(id) m FROM evlog').get().m;
      ok('#4886 raw since=0: every event of the window and top = the newest row id read', s0.ev.length === 6 && s0.top === maxId && one.top === undefined, JSON.stringify({ top: s0.top, maxId, n: s0.ev.length }));
      D1.db.prepare('INSERT INTO evlog(fam,sid,at,tz,n,ev) VALUES(?,?,?,?,?,?)').run('f', 'sessd000', day + 8000, 0, 1, JSON.stringify([E(7, 'tap')]));
      const s1 = await raw(Q + '&n=5000&since=' + s0.top), s2 = await raw(Q + '&n=5000&since=' + (s0.top + 1));
      ok('#4886 raw since=top: only the row that arrived later; nothing new = no events, top stays', s1.ev.map(e => e.i).join() === '7' && s1.top === s0.top + 1 && s2.ev.length === 0 && s2.top === s0.top + 1, JSON.stringify({ s1, s2 }));
      ok('#4886 raw: a bad since is refused', (await raw(Q + '&since=x')).status === 400);
      D1.db.prepare("DELETE FROM evlog WHERE sid='sessd000'").run(); }
    ok('#641 raw filters: sid and kind', (await raw(Q + '&sid=sessb000')).ev.map(e => e.i).join() === '4,5,6' && (await raw(Q + '&k=ss')).ev.map(e => e.i).join() === '1,4', '');
    const n1 = await raw('n=2'), n2 = await raw('n=2&before=' + encodeURIComponent(n1.next || ''));
    ok('#641 raw without from: newest first, before= gives the older page', n1.ev.map(e => e.i).join() === '90000,6' && n2.ev.map(e => e.i).join() === '5,4', JSON.stringify({ n1, n2 }));
    // #2623 rows_read: the window query must not scan the table from id 1 (13-15 rows read per row returned in production)
    { const L0 = D1.log.length; await raw(Q + '&n=3');
      const sel = D1.log.slice(L0).filter(x => /FROM evlog/.test(x) && /at>=\?/.test(x));
      const plan = q => D1.db.prepare('EXPLAIN QUERY PLAN ' + q).all(...(q.match(/\?/g) || []).map(() => 1)).map(r => r.detail).join(' | ');
      const first = sel.find(x => /LIMIT 1/.test(x)), page = sel.find(x => /LIMIT 100/.test(x));
      ok('#2623 raw window: first id comes from the at index (1 row), the page starts at that id, no full scan', !!first && !!page && /evlog_at/.test(plan(first)) && /id>=\?/.test(page) && /PRIMARY KEY/.test(plan(page)) && !/TEMP B-TREE/.test(plan(page)) && !/SCAN evlog(?! USING)/.test(plan(page)) && !/SCAN evlog(?! USING)/.test(plan(first)), JSON.stringify({ first: first && plan(first), page: page && plan(page) }));
      const L1 = D1.log.length; await f('/api/log/summary?days=7', H);
      const sm = D1.log.slice(L1).filter(x => /FROM evlog/.test(x) && /at>=\?/.test(x));
      ok('#2623 summary uses the at index', sm.length > 0 && sm.every(x => /evlog_at/.test(plan(x))), JSON.stringify(sm.map(plan)));
      const L2 = D1.log.length; await f('/api/log/summary?days=7', H); await f('/api/log/summary?days=7', H);
      ok('#2623 GET routes do not run the prune delete every call (throttled to hourly)', D1.log.slice(L2).filter(x => /^DELETE FROM evlog/.test(x)).length === 0); }
    D1.db.exec('DELETE FROM evlog'); }
  // #5092 rows_read: a page or a since read must seek to its own first row, not walk there from the start of the window. visit() counts every row SQLite really looks at.
  { const N = 2000, day = t0 - 5 * 864e5, ins = D1.db.prepare('INSERT INTO evlog(fam,sid,at,tz,n,ev) VALUES(?,?,?,?,?,?)');
    D1.db.exec('BEGIN'); for (let i = 0; i < N; i++) ins.run('f', 'sess5092', day + i * 1000, 0, 1, JSON.stringify([{ i, t: day + i * 1000, k: 'tap' }])); ins.run('f', 'late5092', t0, 0, 1, JSON.stringify([{ i: N, t: t0, k: 'tap' }]));/* a row past to + 2 days */ D1.db.exec('COMMIT');
    const lo = D1.db.prepare('SELECT MIN(id) m FROM evlog').get().m, W = 'from=' + day + '&to=' + (day + 864e5);
    let seen = 0; D1.db.function('visit', { deterministic: false }, v => { seen++; return v; });
    const DB = { ...D1, prepare: q => D1.prepare(/LIMIT 100/.test(q) ? q.replace(/ WHERE /, ' WHERE visit(at) IS NOT NULL AND ') : q) };
    const read = async q => { seen = 0; const r = await (await f('/api/log/raw?' + q, H, { ...env, DB })).json(); return { ids: r.ev.map(e => e.i), next: r.next, top: r.top, seen }; };
    const span = (r, a, b) => r.ids.length === Math.abs(b - a) + 1 && r.ids[0] === a && r.ids[r.ids.length - 1] === b;
    const say = r => JSON.stringify({ seen: r.seen, n: r.ids.length, first: r.ids[0], last: r.ids[r.ids.length - 1], next: r.next });
    const p1 = await read(W + '&n=100'); ok('#5092 raw: the first page of 100 looks at no more than 200 rows', span(p1, 0, 99) && p1.seen >= 100 && p1.seen <= 200, say(p1));
    const late = await read(W + '&n=100&after=' + (lo + 1499) + '.0'); ok('#5092 raw: a late page of 100 looks at no more than 200 rows (not the rows before its cursor)', span(late, 1500, 1599) && late.seen <= 200, say(late));
    const sn = await read(W + '&n=5000&since=' + (lo + N - 11)); ok('#5092 raw: since= looks only at the rows after it', span(sn, N - 10, N - 1) && sn.top === lo + N - 1 && sn.seen <= 20, say(sn));
    const both = await read(W + '&n=100&since=' + (lo + 499) + '&after=' + (lo + 1499) + '.0'); ok('#5092 raw: since= with a page cursor starts at the later of the two', span(both, 1500, 1599) && both.seen <= 200, say(both));
    const whole = await read(W + '&n=5000'); ok('#5092 raw: a whole window read looks at each row about once', span(whole, 0, N - 1) && whole.seen <= 2 * N, say(whole));
    const back = await read('n=100&to=' + (day + 864e5) + '&before=' + (lo + 500) + '.0'); ok('#5092 raw: a late page of the newest-first read looks at no more than 200 rows', span(back, 499, 400) && back.seen <= 200, say(back));
    D1.db.exec('DELETE FROM evlog'); }
  // #6121 a batch that arrives 5 days late is on its own day: the raw read (both directions, paged) and the review page; only late rows are looked up beyond the normal window
  { const now = Date.now(), D = new Date(now - 5 * 864e5).toISOString().slice(0, 10), d0 = Date.parse(D + 'T00:00:00Z'), noon = d0 + 432e5;
    const at = async (when, b) => { const real = Date.now; Date.now = () => when; try { return await post(b); } finally { Date.now = real; } }, T = (i, t, k = 'tap') => ({ i, t, k, s: 'sPlay' });
    await at(noon + 5000, { fam, sid: 'ontime01', tz: 0, ev: [T(1, noon), T(2, noon + 1000)] });
    await at(d0 + 4 * 864e5, { fam, sid: 'other001', tz: 0, ev: [T(1, d0 + 4 * 864e5)] });
    await post({ fam, sid: 'late0001', tz: 0, ev: [T(9, now, 'snd'), T(1, noon + 2000, 'mis'), T(2, noon + 3000)] });/* the fresh marker comes first in a real late batch */
    const raw = async q => { const r = await (await f('/api/log/raw?' + q, H)).json(); return { ids: r.ev.map(e => e.sid + e.i).join(), next: r.next }; }, W = 'from=' + d0 + '&to=' + (d0 + 864e5);
    const one = await raw(W), all = 'ontime011,ontime012,late00011,late00012';
    ok('#6121 raw: the late batch is in the read of its own day, the marker of today is not', one.ids === all && !one.next, JSON.stringify(one));
    const pg = async (q, c) => { const out = []; let next = ''; do { const r = await raw(q + '&n=1' + (next && '&' + c + '=' + next)); if (r.ids) out.push(r.ids); next = r.next; } while (next && out.length < 20); return out.join(); };
    ok('#6121 raw: paging one by one gives the same events, oldest first and newest first', await pg(W, 'after') === all && await pg('to=' + (d0 + 864e5), 'before') === all.split(',').reverse().join(), await pg(W, 'after') + ' | ' + await pg('to=' + (d0 + 864e5), 'before'));
    const html = await (await f('/api/log/review?day=' + D, H)).text();
    ok('#6121 review page: the late session is on its own day, the session of another day is not', /id="slate0001"/.test(html) && /id="sontime01"/.test(html) && !/other001/.test(html), html.slice(-300));
    const L0 = D1.log.length; await raw(W); await f('/api/log/review?day=' + D, H); const late = D1.log.slice(L0).filter(q => /t0 IS NOT NULL/.test(q)), plan = q => D1.db.prepare('EXPLAIN QUERY PLAN ' + q).all(...(q.match(/\?/g) || []).map(() => 1)).map(r => r.detail).join(' | ');
    ok('#6121 the late lookup reads only late rows (partial index, no scan, no sort)', late.length >= 2 && late.every(q => /SEARCH evlog USING INDEX evlog_late/.test(plan(q)) && !/SCAN|TEMP B-TREE/.test(plan(q))), JSON.stringify(late.map(plan)));
    ok('#6121 a batch on time is not in the late index', rows().filter(r => r.t0 != null).map(r => r.sid).join() === 'late0001', JSON.stringify(rows().map(r => [r.sid, r.t0])));
    D1.db.exec('DELETE FROM evlog'); }
  // #5391 D1 reads: every FIRST page of /api/log/raw adds one to meta raw:<UTC day>:<caller>:<old|new> (who reads whole days again); later pages add nothing
  { const counts = () => Object.fromEntries(D1.db.prepare("SELECT k,v FROM meta WHERE k>='raw:' AND k<'raw;'").all().map(r => [r.k, +r.v]));
    const wipe = () => D1.db.exec("DELETE FROM meta WHERE k>='raw:' AND k<'raw;'"), today = new Date().toISOString().slice(0, 10), key = (who, age) => 'raw:' + today + ':' + who + ':' + age;
    const read = (q, ua, e = env) => f('/api/log/raw?' + q, { headers: { 'x-admin-key': 'rd-key-675', ...(ua ? { 'user-agent': ua } : {}) } }, e);
    const now = Date.now(), NEW = 'from=' + (now - 864e5) + '&to=' + now, OLD = 'from=' + (now - 9 * 864e5) + '&to=' + (now - 8 * 864e5);
    wipe(); await read(NEW, 'game-playlog/pc'); await read(NEW, 'game-playlog/pc'); await read(OLD, 'curl/8.5.0');
    const two = counts(); ok('#5391 raw: first pages from two callers give two counters (window of today = new, ended over 3 days ago = old)', JSON.stringify(two) === JSON.stringify({ [key('curl', 'old')]: 1, [key('playlog-pc', 'new')]: 2 }), JSON.stringify(two));
    await read(NEW + '&after=1.0', 'game-playlog/pc'); await read('before=1.0', 'curl/8.5.0'); await read('n=1', 'curl/8.5.0', { ...env, LOG_READ_KEY: 'other' });
    ok('#5391 raw: a later page (after / before) and a refused read add nothing', JSON.stringify(counts()) === JSON.stringify(two), JSON.stringify(counts()));
    wipe(); const UA = { 'game-playlog/cloud': 'playlog-cloud', 'game-digest/pc': 'digest-pc', 'game-digest/cloud': 'digest-cloud', 'game-health-tick/pc': 'health-tick', 'game-playlog/cloud/worker': 'playlog-cloud-worker', 'game-playlog/cloud/review': 'playlog-cloud-review', 'game-playlog/cloud/tester': 'playlog-cloud-tester', 'game-playlog/pc/retro': 'playlog-pc-retro', 'game-digest/pc/other': 'digest-pc-other', 'game-health-tick/pc/other': 'health-tick-other', 'game-playlog/cloud/private-words': 'other', 'Mozilla/5.0 (Windows NT 10.0) Chrome/130': 'browser', 'Python-urllib/3.12': 'python', 'python-requests/2.32': 'python', 'node': 'node', 'undici': 'node', 'Wget/1.21 private-words': 'other', '': 'other' };
    for (const ua of Object.keys(UA)) await read('n=1', ua);
    const want = {}; for (const who of Object.values(UA)) want[key(who, 'new')] = (want[key(who, 'new')] || 0) + 1;
    ok('#5391 raw: the caller name comes from the closed list, never the user-agent text', JSON.stringify(Object.entries(counts()).sort()) === JSON.stringify(Object.entries(want).sort()), JSON.stringify(counts()));
    // #5974 a cloud playlog.py reads at most 100 pages of old ranges (ended over 3 days ago) a UTC day per caller; every page counts, also a later one (after / before)
    { const MAX = 100, W1 = 'game-playlog/cloud/worker', many = async (q, ua, n) => { const st = []; for (let i = 0; i < n; i++) st.push((await read(q, ua)).status); return st; };
      wipe(); const st = [...await many(OLD, W1, 1), ...await many(OLD + '&after=1.0', W1, 60), ...await many('to=' + (now - 8 * 864e5) + '&before=9.0', W1, MAX - 61)];
      ok('#5974 raw: 100 old pages of a cloud playlog.py are answered', st.length === MAX && st.every(x => x === 200), JSON.stringify(st));
      const over = [await read(OLD, W1), await read(OLD + '&after=1.0', W1), await read('to=' + (now - 8 * 864e5) + '&before=9.0', W1)];
      ok('#5974 raw: then 429 on every page (first, after, before) and no event in the answer', over.every(r => r.status === 429) && !(await over[1].json()).ev, JSON.stringify(over.map(r => r.status)));
      const free = { retro: await read(OLD, 'game-playlog/cloud/retro'), review: await read(OLD, 'game-playlog/cloud/review'), owner: await read(OLD, 'game-playlog/pc/other'), digest: await read(OLD, 'game-digest/cloud/other'), browser: await read(OLD, 'Mozilla/5.0 (X)'), 'new day': await read(NEW, W1), 'ended 2 days ago': await read('from=' + (now - 3 * 864e5) + '&to=' + (now - 2 * 864e5), W1) };
      ok('#5974 raw: the retro, a review, a local key, other readers and newer days are not blocked by it', Object.values(free).every(r => r.status === 200), JSON.stringify(Object.fromEntries(Object.entries(free).map(([k, r]) => [k, r.status]))));
      ok('#5974 raw: a local key has no limit', (await many(OLD, 'game-playlog/pc/retro', MAX + 5)).every(x => x === 200));
      ok('#5974 raw: a script older than the starter names has the limit too', (await many(OLD, 'game-playlog/cloud', MAX + 1)).join() === [...Array(MAX).fill(200), 429].join());
      { const real = Date.now; Date.now = () => real() + 864e5; let r; try { r = await read(OLD, W1); } finally { Date.now = real; } ok('#5974 raw: the next UTC day starts from zero', r.status === 200, String(r.status)); }
      wipe(); const ins = D1.db.prepare('INSERT INTO evlog(fam,sid,at,tz,n,ev) VALUES(?,?,?,?,?,?)'), B = JSON.stringify(Array.from({ length: 5 }, (_, i) => ({ i, k: 'tap' })));
      D1.db.exec('BEGIN'); for (let d = 18; d > 4; d--) for (let i = 0; i < 1500; i++) ins.run('f', 'sess5974', now - d * 864e5 + i * 1000, 0, 5, B); D1.db.exec('COMMIT');
      let pages = 0, bad = 0, got = 0; for (let d = 18; d > 4; d--) for (let next = ''; next != null;) { const r = await read('from=' + (now - d * 864e5) + '&to=' + (now - (d - 1) * 864e5) + '&n=5000' + (next && '&after=' + next), 'game-playlog/cloud/review'); pages++; if (r.status !== 200) { bad++; break; } const j = await r.json(); got += j.ev.length; next = j.next; }
      ok('#5974 raw: a review of 14 busy old days (7500 events each) is read whole, at half of the limit or less', !bad && got === 14 * 7500 && pages <= MAX / 2, JSON.stringify({ pages, bad, got }));
      D1.db.exec('DELETE FROM evlog'); wipe(); }
    const broken = { prepare: q => { if (/VALUES\(\?,'1'\)/.test(q)) throw new Error('count fails'); return D1.prepare(q); }, exec: D1.exec };
    ok('#5391 raw: a failed count does not fail the read', (await read('n=1', 'curl/8', { ...env, DB: broken })).status === 200);
    const later = Date.now() + 3 * 36e5, dayAgo = d => new Date(later - d * 864e5).toISOString().slice(0, 10); // days count from the prune's clock, also across UTC midnight
    wipe(); for (const d of [20, 15, 14, 1]) D1.db.prepare('INSERT INTO meta(k,v) VALUES(?,?)').run('raw:' + dayAgo(d) + ':curl:new', '1');
    D1.db.exec("DELETE FROM meta WHERE k='evprune' OR k LIKE 'rc:%'");
    { const real = Date.now; Date.now = () => later; try { await f('/api/log/summary?days=1', H); } finally { Date.now = real; } }
    const left = Object.keys(counts()).map(k => k.slice(4, 14)).sort(); ok('#5391 prune: raw: counters older than 14 days are deleted', JSON.stringify(left) === JSON.stringify([dayAgo(14), dayAgo(1)]), JSON.stringify(left));
    wipe(); D1.db.exec("DELETE FROM meta WHERE k='evprune' OR k LIKE 'rc:%'"); }
  // #6123 the table setup runs once per worker instance; a table that has all the columns gets no ALTER, an old one gets them
  { const setup = async (n, old) => { const D = fakeD1(), ran = []; if (old) D.db.exec('CREATE TABLE evlog(id INTEGER PRIMARY KEY AUTOINCREMENT, fam TEXT, sid TEXT, at INTEGER, tz INTEGER, n INTEGER, ev TEXT)');
      let down = !old && n === 3; const DB = { prepare: q => { if (/ALTER TABLE evlog|INDEX IF NOT EXISTS evlog_(ns|late)/.test(q)) ran.push(q); return D.prepare(q); }, exec: async q => { if (/evlog/.test(q)) { ran.push(q); if (down) { down = false; throw new Error('D1 down'); } } return D.exec(q); } };
      const w = (await import(require('url').pathToFileURL(path.join(L.ROOT, 'cf', 'dist', '_worker.js')).href + '?iso6123=' + n)).default;
      const send = async () => (await w.fetch(new Request('https://oren.test/api/log', { method: 'POST', body: JSON.stringify({ fam, sid: 'setup001', tz: 0, ev: [{ i: 1, t: t0, k: 'tap' }] }) }), { ...env, DB })).status;
      const s1 = await send(), n1 = ran.length, s2 = await send(); return { s1, s2, n1, n2: ran.length, alters: ran.filter(q => /ALTER/.test(q)).length, stored: D.db.prepare('SELECT COUNT(*) AS n FROM evlog WHERE ns=0').get().n }; };
    const a = await setup(1, false), b = await setup(2, true), c = await setup(3, false);
    ok('#6123 setup: two batches in one worker instance run the table setup once', a.s1 === 200 && a.s2 === 200 && a.n1 > 0 && a.n2 === a.n1 && a.stored === 2, JSON.stringify(a));
    ok('#6123 setup: no column addition when the table has the columns', a.alters === 0, JSON.stringify(a));
    ok('#6123 setup: an old table still gets the four columns (#462, and t0 of #6121), once', b.s1 === 200 && b.s2 === 200 && b.alters === 4 && b.n2 === b.n1 && b.stored === 2, JSON.stringify(b));
    ok('#6123 setup: a setup that failed runs again on the next batch', c.s1 === 503 && c.s2 === 200 && c.n2 > c.n1 && c.stored === 1, JSON.stringify(c)); }
  // #6123 the hourly prune also deletes the daily voice statistics (90 days) and the daily counters (2 days); everything else in meta stays
  { const at = Date.now() + 6 * 36e5, day = d => new Date(at - d * 864e5).toISOString().slice(0, 10), put = k => D1.db.prepare('INSERT INTO meta(k,v) VALUES(?,?)').run(k, '1');
    D1.db.exec("DELETE FROM meta WHERE k='evprune' OR k LIKE 'rc:%' OR k LIKE 'vstat:%' OR k LIKE 'ttsday:%' OR k LIKE 'voicemove:%'");
    const keep = ['vstat:' + day(90), 'vstat:' + day(1), 'vstat:' + day(0), 'ttsday:' + day(2), 'ttsday:' + day(0), 'voicemove:' + day(2), 'voicemove:' + day(0), 'ttsuse:2020-01', 'ttsver', 'zz6123', 'aa6123'];
    for (const k of [...keep, 'vstat:' + day(91), 'vstat:2020-01-01', 'ttsday:' + day(3), 'ttsday:2020-01-01', 'voicemove:' + day(3)]) put(k);
    const all = () => D1.db.prepare('SELECT k FROM meta').all().map(r => r.k), before = all(), real = Date.now; Date.now = () => at;
    try { await post({ fam, sid: 'prune001', tz: 0, ev: [{ i: 1, t: at, k: 'tap' }] }); } finally { Date.now = real; }
    const gone = before.filter(k => !all().includes(k)).sort();
    ok('#6123 prune: only vstat rows older than 90 days and daily counters older than 2 days are deleted', JSON.stringify(gone) === JSON.stringify(['ttsday:' + day(3), 'ttsday:2020-01-01', 'voicemove:' + day(3), 'vstat:' + day(91), 'vstat:2020-01-01'].sort()), JSON.stringify(gone));
    D1.db.exec("DELETE FROM evlog WHERE sid='prune001'"); D1.db.exec("DELETE FROM meta WHERE k IN ('evprune','ttsuse:2020-01','ttsver','zz6123','aa6123') OR k LIKE 'rc:%' OR k LIKE 'vstat:%' OR k LIKE 'ttsday:%' OR k LIKE 'voicemove:%'"); }
  // #1683 a retry (dup:1) stores each (session, i) once; the prv row lives in the new session; raw shows the batch arrival time and the sending session
  { const E = (i, k, x) => ({ i, t: t0 + i * 1000, k, ...(x || {}) }), cnt = async sid => ((await (await f('/api/log/raw?sid=' + sid, H)).json()).ev || []);
    await post({ fam, sid: 'retry001', tz: 0, ev: [E(1, 'ss'), E(2, 'tap'), E(3, 'tap')] });
    await post({ fam, sid: 'retry001', tz: 0, dup: 1, ev: [E(2, 'tap'), E(3, 'tap'), E(4, 'tap')] });
    const r1 = await cnt('retry001');
    ok('#1683 a batch that may have landed, sent again with dup:1, is stored once per (session, i)', r1.map(e => e.i).sort().join() === '1,2,3,4', JSON.stringify(r1.map(e => e.i)));
    await post({ fam, sid: 'startin01', tz: 0, ev: [E(1, 'ss')] }); await post({ fam, sid: 'startin01', tz: 0, dup: 1, ev: [E(1, 'ss'), E(2, 'tap')] });
    ok('#1683 a start row stored by one send and carried by the page-hide beacon (dup:1) gives one copy', (await cnt('startin01')).map(e => e.i).sort().join() === '1,2');
    await post({ fam, sid: 'oldsess01', tz: 0, ev: [E(1, 'ss'), E(2, 'tap')] });
    await post({ fam, sid: 'newsess01', tz: 0, dup: 1, ev: [E(2, 'prv', { psid: 'oldsess01', net: 1 }), E(3, 'ss'), E(2, 'tap', { osid: 'oldsess01' })] });
    const pn = await cnt('newsess01'), po = await cnt('oldsess01');
    ok('#1683 the prv row (own number i, names the old session in psid) never collides with a row of the old session', pn.some(e => e.k === 'prv' && e.i === 2 && e.psid === 'oldsess01') && !po.some(e => e.k === 'prv') && po.filter(e => e.i === 2).length === 1 && po.filter(e => e.i === 2).length === 1, JSON.stringify({ pn, po }));
    ok('#1683 /api/log/raw adds the batch arrival time and the sending session to each event', pn.every(e => e.at > t0 - 6e4 && e.at < Date.now() + 6e4 && e.bsid === 'newsess01') && po.some(e => e.osid === undefined) && po.filter(e => e.k === 'tap' && e.i === 2).every(e => e.bsid === 'newsess01' || e.bsid === 'oldsess01'), JSON.stringify(pn.concat(po)));
    D1.db.exec('DELETE FROM evlog'); }
  // #1455 an automated session (auto:1 on its session start) stays in the raw log, marked, and the summary leaves it out unless all=1
  { await post({ fam, sid: 'real0001', tz: 0, ev: [{ i: 1, t: t0, k: 'ss', dev: 'tablet', auto: 0 }, { i: 2, t: t0 + 1000, k: 'q', m: 'add-0', q: 'r1' }] });
    await post({ fam, sid: 'auto0001', tz: 0, ev: [{ i: 1, t: t0, k: 'ss', dev: 'desktop', auto: 1 }, { i: 2, t: t0 + 1000, k: 'q', m: 'add-0', q: 'a1' }, { i: 3, t: t0 + 2000, k: 'q', m: 'add-0', q: 'a2' }] });
    fresh();
    const d0 = ((await (await f('/api/log/summary?days=1', H)).json()).days || [])[0] || {}, d1 = ((await (await f('/api/log/summary?days=1&all=1', H)).json()).days || [])[0] || {};
    const rw = await (await f('/api/log/raw?sid=auto0001', H)).json();
    ok('#1455 summary skips the automated session by default (1 session, 1 question)', d0.sessions === 1 && d0.questions === 1, JSON.stringify([d0.sessions, d0.questions]));
    ok('#1455 summary with all=1 counts it too', d1.sessions === 2 && d1.questions === 3, JSON.stringify([d1.sessions, d1.questions]));
    ok('#1455 the raw log keeps the automated session, with its mark', (rw.ev || []).length === 3 && (rw.ev.find(e => e.k === 'ss') || {}).auto === 1, JSON.stringify(rw.ev));
    // #3895 an adult try-out session (ad:1 on any event) or a bot:1 session is left out of the summary unless all=1, like auto:1 (#3388)
    D1.db.exec('DELETE FROM evlog');
    await post({ fam, sid: 'real0002', tz: 0, ev: [{ i: 1, t: t0, k: 'ss', dev: 'tablet' }, { i: 2, t: t0 + 1000, k: 'q', m: 'add-0', q: 'r1' }] });
    await post({ fam, sid: 'adlt0001', tz: 0, ev: [{ i: 1, t: t0, k: 'ss', dev: 'tablet' }, { i: 2, t: t0 + 1000, k: 'q', m: 'add-0', q: 'a1', ad: 1 }] });
    await post({ fam, sid: 'bot00001', tz: 0, ev: [{ i: 1, t: t0, k: 'ss', dev: 'tablet' }, { i: 2, t: t0 + 1000, k: 'q', m: 'add-0', q: 'b1', bot: 1 }] });
    fresh();
    const e0 = ((await (await f('/api/log/summary?days=1', H)).json()).days || [])[0] || {}, e1 = ((await (await f('/api/log/summary?days=1&all=1', H)).json()).days || [])[0] || {};
    ok('#3895 summary skips adult (ad:1) and bot (bot:1) sessions by default', e0.sessions === 1 && e0.questions === 1, JSON.stringify([e0.sessions, e0.questions]));
    ok('#3895 summary with all=1 counts them too', e1.sessions === 3 && e1.questions === 3, JSON.stringify([e1.sessions, e1.questions]));
    D1.db.exec('DELETE FROM evlog'); }
  // #612: a save failure on the kid's device (sync, kid 1) comes back with the save (x-sync-fail), so the parent's panel can say "no update since"
  { await f('/api/save/' + fam, { method: 'PUT', headers: { origin: 'https://oren.test' }, body: JSON.stringify({ v: 4, upT: t0 }) });
    const h0 = (await f('/api/save/' + fam)).headers.get('x-sync-fail');
    await post({ fam, sid: 'par00001', tz: -120, ev: [{ i: 1, t: t0 - 50000, k: 'sync', why: 'net', n: 0, kid: 0 }] });
    const h1 = (await f('/api/save/' + fam)).headers.get('x-sync-fail');
    const w = D1.log.length; await post({ fam, sid: 'kid00001', tz: -120, ev: [{ i: 1, t: t0 - 60000, k: 'sync', why: 'net', n: 0, kid: 1 }, { i: 2, t: t0 - 59000, k: 'tap' }] });
    const writes = D1.log.slice(w).filter(s => /^\s*(INSERT|UPDATE)/i.test(s)).length;
    const r2 = await f('/api/save/' + fam); const h2 = r2.headers.get('x-sync-fail');
    await post({ fam, sid: 'kid00001', tz: -120, ev: [{ i: 3, t: t0 - 90000, k: 'sync', why: 'net', n: 1, kid: 1 }] });
    const h3 = (await f('/api/save/' + fam)).headers.get('x-sync-fail');
    ok('#612 save failure: none -> no header; the parent phone\'s own failure is not counted', h0 === null && h1 === null, String([h0, h1]));
    ok('#612 save failure on the kid\'s device: GET /api/save has x-sync-fail = its time (one extra write), the save itself unchanged', h2 === String(t0 - 60000) && writes === 2 && (await r2.json()).upT === t0, String([h2, writes]));
    ok('#612 an older failure arriving later does not move it back', h3 === String(t0 - 60000), String(h3));
    // #6121 a device clock one day ahead: the server's own time is stored; a future time stored before the fix is replaced by the next failure
    { const sf = async t => { const a = Date.now(); await post({ fam, sid: 'kid00001', tz: -120, ev: [{ i: 4, t, k: 'sync', why: 'net', n: 1, kid: 1 }] }); const v = +(await f('/api/save/' + fam)).headers.get('x-sync-fail'); return { v, a, b: Date.now() }; };
      const r = await sf(Date.now() + 864e5); ok('#6121 a failure stamped one day ahead is stored as server time', r.v >= r.a && r.v <= r.b, JSON.stringify(r));
      D1.db.prepare('UPDATE meta SET v=? WHERE k=?').run(String(Date.now() + 864e5), 'sf:' + fam); const real = Date.now() - 1000, r2 = await sf(real);
      ok('#6121 a future time already stored does not block the next real failure', r2.v === real, JSON.stringify({ r2, real })); }
    // #6121 both times come from a clock one day ahead: the upload time is stored as server time too, so the panel (failure later than upload = warning) sees a real outage and no false one
    { const DAY = 864e5, up = async t => { const r = await f('/api/save/' + fam, { method: 'PUT', headers: { origin: 'https://oren.test' }, body: JSON.stringify({ v: 4, upT: t, gems: 7 }) }); return r.status; };
      const see = async () => { const r = await f('/api/save/' + fam), s = await r.json(); return { sf: +r.headers.get('x-sync-fail'), upT: s.upT, gems: s.gems }; };
      const fail = (i, t, next) => post({ fam, sid: 'kid00002', tz: -120, ev: [{ i, t, k: 'sync', why: 'net', n: 1, kid: 1 }, { i: i + 1, t: next, k: 'tap' }] });
      const realNow = Date.now;
      let now = realNow();
      Date.now = () => now;
      try {
        const st = await up(now + DAY), s1 = await see();
        ok('#6121 an upload stamped one day ahead is stored as server time, the rest of the save unchanged', st === 200 && s1.upT === now && s1.gems === 7, JSON.stringify({ now, s1 }));

        now += 20;
        await fail(1, now + DAY, now + DAY);
        const s2 = await see();
        ok('#6121 clock ahead, then uploads fail: the failure is later than the last upload (warning)', s2.sf > s2.upT, JSON.stringify(s2));

        now += 20;
        const recoveredAt = now;
        await up(recoveredAt + DAY);
        // The failure happened before recovery, but its batch arrives after it.
        now += 20;
        await fail(3, recoveredAt + DAY - 10, now + DAY);
        const s3 = await see();
        ok('#6121 clock ahead, the upload works again and the log arrives after it: no warning', s3.sf > s2.sf && s3.sf < s3.upT, JSON.stringify(s3));
      } finally {
        Date.now = realNow;
      }
      const past = Date.now() - 5000; await up(past); ok('#6121 an upload time that is not in the future is kept as sent', (await see()).upT === past);
      /* #5772 a backup import goes through the restore route: the same rule there */
      D1.db.exec('CREATE TABLE IF NOT EXISTS save_hist(hid INTEGER PRIMARY KEY AUTOINCREMENT, src TEXT, id TEXT, data TEXT, at INTEGER)');
      const a2 = Date.now(), rr = await f('/api/savehist/restore', { method: 'POST', headers: { origin: 'https://oren.test' }, body: JSON.stringify({ save: { v: 4, upT: a2 + DAY, gems: 8 } }) }), b2 = Date.now(), s4 = await see();
      ok('#6121 a restore upload stamped one day ahead is stored as server time', rr.status === 200 && s4.upT >= a2 && s4.upT <= b2 && s4.gems === 8, JSON.stringify({ st: rr.status, a2, b2, s4 })); }
    // #6235 device clock one day ahead, the batch arrives late: the batch's send time (sent) gives the real clock offset
    { const DAY = 864e5, MIN = 6e4, realNow = Date.now; let now = realNow(); Date.now = () => now;
      const see = async () => { const r = await f('/api/save/' + fam), s = await r.json(); return { sf: +r.headers.get('x-sync-fail'), upT: s.upT, rst: s.rst }; };
      const { rst } = await see(); // #5772 the restore above stamped the family save: like a real device, upload with the stamp it pulled (else 409)
      const up = () => f('/api/save/' + fam, { method: 'PUT', headers: { origin: 'https://oren.test' }, body: JSON.stringify({ v: 4, rst, upT: now + DAY }) });
      const reset = () => D1.db.prepare("DELETE FROM meta WHERE k=?").run('sf:' + fam);
      // fail at the device time of now; wait `late` ms; then the batch is sent (sent = device time then, or `sent` as given)
      const scene = async (late, recover, sent) => { reset(); await up(); now += MIN; const failAt = now; now += MIN; if (recover) await up(); now += late;
        const b = { fam, sid: 'kid00003', tz: -120, ev: [{ i: 1, t: failAt + DAY, k: 'sync', why: 'net', n: 1, kid: 1 }, { i: 2, t: failAt + DAY + 100, k: 'tap' }] };
        if (sent !== null) b.sent = sent === undefined ? now + DAY : sent;
        const st = (await post(b)).status; return { st, failAt, arrived: now, ...(await see()) }; };
      try {
        const a = await scene(10 * MIN, true);
        ok('#6235 clock ahead, a failure, a good upload, the log 10 minutes late: no warning', a.st === 200 && a.sf === a.failAt && a.sf <= a.upT, JSON.stringify(a));
        const b1 = await scene(0, false), b2 = await scene(10 * MIN, false);
        ok('#6235 clock ahead, a failure after the last upload, the log on time or late: the warning stays', b1.sf === b1.failAt && b1.sf > b1.upT && b2.sf === b2.failAt && b2.sf > b2.upT, JSON.stringify([b1, b2]));
        const bad = []; // without the send time, or with a bad one: stored as before (the newest event is taken as "now")
        for (const sent of [null, 'x', -5, 0, 1e300, 9e15]) { const r = await scene(10 * MIN, false, sent); if (!(r.st === 200 && r.sf === r.arrived - 100)) bad.push({ sent, ...r }); }
        ok('#6235 a batch without the send time, or with a bad one, is stored as before and not refused', !bad.length, JSON.stringify(bad));
      } finally { Date.now = realNow; }
      reset(); }
    D1.db.exec('DELETE FROM evlog'); }
  // (after the summary checks: it adds an event to the shared in-memory log)
    // #1080 a parent watch-along mark is an ordinary private event: stored in the same D1 row kind, read only with a key
    { const sid = 'mark1234', r = await post({ fam, sid, tz: 0, ev: [{ i: 1, t: t0, k: 'pmark', w: 'lost', ks: 'add-0', kt: t0 - 5000 }] });
      const row = rows().find(x => x.sid === sid), e = row && JSON.parse(row.ev)[0];
      ok('#1080 log: a pmark event is stored (mark, kid activity, its time)', r.status === 200 && e && e.k === 'pmark' && e.w === 'lost' && e.ks === 'add-0' && e.kt === t0 - 5000, JSON.stringify(e));
      ok('#1080 log: the marks are readable only with a key', (await f('/api/log/raw?sid=' + sid)).status === 401 && JSON.stringify(await (await f('/api/log/raw?sid=' + sid, H)).json()).includes('pmark'));
      D1.db.exec('DELETE FROM evlog'); }
  // ---------- part 2: the real page through the worker ----------
  let FAIL = false, posts = 0; const CHAIN = {}; const MKS = [], MODE = { chain: 0, fail: 0, hang: 0, slow: 0, shfail: 0, poison: 0 }, SEEN = {}, WIRE = [];   // #1602 per-request test modes: first `fail` posts 503, next `hang` posts hang, `slow` ms delay, `shfail` screenshot posts 503
  const srv = http.createServer(async (q, r) => { let b = []; q.on('data', c => b.push(c)); q.on('end', async () => {
    let release = null;
    if (q.url === '/api/log' && q.method === 'POST') { posts++; if (FAIL) { r.writeHead(503); return r.end('{}'); }
      let j = null; try { j = JSON.parse(Buffer.concat(b).toString()); } catch (e) {}
      if (j && j.sid && j.sid !== MODE.skip) { WIRE.push({ sent: j.sent, sid: j.sid, ver: j.ver, ev: (j.ev || []).length, sh: (j.sh || []).length, dup: j.dup || 0, len: Buffer.concat(b).length });
        if (MODE.fail > 0) { MODE.fail--; r.writeHead(503); return r.end('{}'); }
        if (MODE.hang > 0) { MODE.hang--; return; }
        if (MODE.poison && (j.ev || []).some(e => e.k === 'pzn')) { r.writeHead(400); return r.end('{"error":"bad request"}'); }   // #1728 a batch the server refuses for good
        for (const e of (j.ev || [])) if (e.k === 'drp') MKS.push(e);   // #3946 the markers the server accepted
        if (MODE.shfail > 0 && j.sh && j.sh.length) { MODE.shfail--; r.writeHead(503); return r.end('{}'); }
        if (MODE.chain) { const prev = CHAIN[j.sid] || Promise.resolve(); CHAIN[j.sid] = new Promise(r => { release = r; }); await prev; }   // #1736 MODE.chain: one request of a session at a time, in arrival order (two slow requests used to be handled at once under load, so the dup check of the second could run before the first stored)
        if (MODE.slow) await sleep(MODE.slow);
        SEEN[j.sid] = (SEEN[j.sid] || 0) + 1; } }
    try {   // #1736 review: release the MODE.chain slot in finally, so a throwing worker fetch never hangs the session's later requests
    const body = b.length ? Buffer.concat(b) : undefined;
    let x = await m.default.fetch(new Request('http://' + q.headers.host + q.url, { method: q.method, headers: q.headers, body: q.method === 'GET' || q.method === 'HEAD' ? undefined : body }), env);
    const hd = {}; x.headers.forEach((v, k) => { hd[k] = v; }); let ab = Buffer.from(await x.arrayBuffer());
    if (MODE.build && q.method === 'GET' && (q.url === '/' || q.url.startsWith('/?'))) { ab = Buffer.from(ab.toString('utf8').replace('@@BUILD@@', MODE.build)); hd['content-length'] = String(ab.length); delete hd['content-encoding']; }   // #1681 a deploy build id on the served page
    r.writeHead(x.status, hd); r.end(ab);
    } finally { if (release) release(); } }); }).listen(0);
  const BASE = 'http://localhost:' + srv.address().port;
  const summary = async (raw) => { fresh(); return (await fetch(BASE + '/api/log/summary?days=1&all=1' + (raw ? '&raw=' + raw : ''), H)).json(); };
  const b = await chromium.launch();
  const ctx = await b.newContext(L.VIEWPORT); await L.fixedClock(ctx); /* #2661 */ await ctx.addInitScript(() => { window.__fast = true; window.__famGap = 0; window.TAL_noHome = true; });
  const p = await ctx.newPage(); const errs = []; p.on('pageerror', e => errs.push(e.message));
  await p.goto(BASE + '/'); await p.waitForFunction(() => window.OREN && window.OREN.family, null, { timeout: 20000 }); await L.noCoach(p);
  await p.evaluate(() => { const O = window.__oren4; O.save.story.intro = 1; O.playLevel(O.ALLLV[0]); }); await sleep(400);
  const q0 = await p.evaluate(() => { const P = window.__oren4.play; return { k: P.qs[P.i].k, ans: P.qs[P.i].ans, ch: P.choice ? P.choice.ans : null, n: P.choice ? P.choice.opts.length : 0, m: P.lv.u.id }; });
  // answer with real taps: the pad keys (or the choice button)
  const tapAnswer = async (v) => { const c = await p.evaluate(() => { const P = window.__oren4.play; return P.choice ? P.choice.ans : null; });
    if (c != null) { await p.locator('#qa .chs button, #qa .bubs button').nth(v === 'wrong' ? (c + 1) % 2 : c).click(); return; }
    const a = await p.evaluate(() => { const P = window.__oren4.play; return P.qs[P.i].ans; });
    for (const d of String(v === 'wrong' ? a + 1 : a)) await p.locator(`#pad .key[data-k="${d}"]`).click();
    await p.locator('#pad .key.go').click(); };
  await tapAnswer('right'); await sleep(1200);
  await tapAnswer('wrong'); await sleep(900); await tapAnswer('right'); await sleep(600);
  await p.evaluate(() => dispatchEvent(new Event('pagehide'))); await sleep(800);
  const s = await summary(); const d = (s.days || [])[0] || {}; const mm = (d.missions || {})[q0.m] || {};
  ok('play two questions, then the summary shows them', mm.q >= 2 && mm.right === 2 && mm.wrong === 1 && mm.open >= 1 && d.right === 2 && d.wrong === 1, JSON.stringify({ m: q0.m, mm, k: q0.k }));
  const raw = (await summary(400)).raw || [];
  const K = k => raw.filter(e => e.k === k);
  { const ss = K('ss')[0] || {};
    ok('session start: device, host, version, viewport, browser, language, network', ss.dev === 'desktop' && !!ss.os && ss.sid.length === 10 && ss.host === 'localhost' && ss.ver === 'dev' && ss.auto === 1 && ss.vw === 1366 && /Chrom/.test(ss.br) && !!ss.lang && 'net' in ss, JSON.stringify(ss));
    ok('#641 session start is the first event of the session and has the screen size', raw[raw.length - 1] && raw[raw.length - 1].k === 'ss' && ss.scw > 0 && ss.sch > 0, JSON.stringify(ss)); }
  // #1456 the build id: the committed (dummy) build has none ('dev', nothing shown); a deploy build fills '@@BUILD@@' with 7 hex
  // (build_talents.py, tested in ci/test_kidname.py). Here the page is served with that fill done the same way (one text replace):
  // small and visible on the start screen, the same value in the session-start event and window.__BUILD,
  // and the grass strip (.ground, painted after .screens) does not cover it: the rects may not overlap, on a laptop, a phone and a short screen
  { const ID = 'abc1234'; let v = {}; const bad = [];
    const p0 = await b.newPage(); await p0.goto(BASE + '/'); await p0.waitForFunction(() => window.OREN && document.getElementById('bver'), null, { timeout: 20000 });
    const d0 = await p0.evaluate(() => ({ b: window.__BUILD, t: document.getElementById('bver').textContent })); await p0.close();
    ok('#1456 the dummy build shows no build id and calls itself dev', d0.b === 'dev' && d0.t === '', JSON.stringify(d0));
    for (const [w, h] of [[1366, 768], [390, 844], [740, 360]]) {
      const pg = await b.newPage(); await pg.setViewportSize({ width: w, height: h });
      await pg.route(BASE + '/', async r => { const resp = await r.fetch(); await r.fulfill({ response: resp, body: (await resp.text()).replace('@@BUILD@@', ID) }); });
      await pg.goto(BASE + '/'); await pg.waitForFunction(() => window.OREN && document.getElementById('bver'), null, { timeout: 20000 });
      const r1 = await pg.evaluate(() => { const e = document.getElementById('bver'), cs = getComputedStyle(e), r = e.getBoundingClientRect(), g = document.querySelector('.ground').getBoundingClientRect(); return { t: e.textContent, b: window.__BUILD, ver: (window.OREN.evBuf().find(x => x.k === 'ss') || {}).ver, fs: parseFloat(cs.fontSize), op: parseFloat(cs.opacity), vis: !document.getElementById('sStart').hidden && r.width > 0 && r.bottom <= innerHeight && r.right <= innerWidth, free: r.bottom <= g.top || r.top >= g.bottom || r.right <= g.left || r.left >= g.right }; }); await pg.close();
      if (w === 1366) v = r1; if (!r1.vis || !r1.free) bad.push(w + 'x' + h + ' ' + JSON.stringify(r1)); }
    ok('#1456 a small build id is visible on the start screen', v.t === ID && v.b === ID && v.fs <= 12 && v.op < 1 && v.vis, JSON.stringify(v));
    ok('#1456 the grass strip does not cover the build id (1366x768, 390x844, 740x360)', bad.length === 0, bad.join(' | '));
    ok('#1456 the session-start event records the same build id', v.ver === ID, v.ver + ' / ' + ID); }
  { const ms = K('mis')[0] || {};
    ok('#641 mission start says why it was picked (the tap and screen that opened it, or auto)', ms.auto === 1 || (!!ms.tg && !!ms.via), JSON.stringify(ms)); }
  { /* #3134 the tap-then-mission case (not only auto): a tap just before names its screen + target; a tap older than 3 s is not the reason */
    const last = () => p.evaluate(() => window.OREN.evBuf().filter(e => e.k === 'mis').pop());
    await p.mouse.click(200, 300); await p.evaluate(() => window.OREN.evMission('m-tap')); const a = await last();
    await p.waitForTimeout(3300); await p.evaluate(() => window.OREN.evMission('m-old')); const b = await last();
    ok('#3134 a tap right before a mission start: the start carries its tap target (tg) and screen (via), not auto', a && !a.auto && 'tg' in a && 'via' in a && a.how === 'child', JSON.stringify(a));
    ok('#3134 a tap older than 3 s is not the reason: the start is auto', b && b.auto === 1 && !b.tg, JSON.stringify(b)); }
  // #730 mission ends: mdone / mskip / mleft, each written once (DAYLOG end paths)
  { const r = await p.evaluate(() => { const O = window.OREN, DL = window.DAYLOG; const ids = window.TAL.dailyPool().slice(0, 4); if (DL.cur()) DL.end('b'); const n0 = O.evBuf().length;
      DL.begin(ids[0]); DL.end('c', 3); DL.end('c', 3);      /* done (2nd end ignored) */
      DL.begin(ids[1]); DL.end('k');                         /* skipped */
      DL.begin(ids[2]); DL.cur().n = 2; DL.end('q');         /* left in the middle */
      DL.begin(ids[3]); DL.end('q');                         /* opened and closed at once = left */
      DL.begin(ids[0]); DL.end('p'); DL.begin(ids[1]); DL.end('b');   /* parent skip and break: no event */
      return { ids, ev: O.evBuf().slice(n0).filter(e => /^m(done|skip|left)$/.test(e.k)).map(e => [e.k, e.m, typeof e.sec]) }; });
    ok('#730 mdone, mskip, mleft: one event per mission end, with mission id and seconds; parent skip and break write none',
      JSON.stringify(r.ev) === JSON.stringify([['mdone', r.ids[0], 'number'], ['mskip', r.ids[1], 'number'], ['mleft', r.ids[2], 'number'], ['mleft', r.ids[3], 'number']]), JSON.stringify(r)); }
  // #3122 why a mission or an arcade round was left: next / same for a restart; back, other for an arcade round left before its end
  { const r = await p.evaluate(async () => { const O = window.OREN, DL = window.DAYLOG, sl = ms => new Promise(r => setTimeout(r, ms)); const ids = window.TAL.dailyPool().slice(0, 2);
      if (DL.cur()) DL.end('b'); const n0 = O.evBuf().length; const mk = () => O.evBuf().slice(n0).filter(e => e.k === 'mleft').map(e => [e.m, e.why]);
      DL.begin(ids[0]); DL.cur().n = 2; DL.begin(ids[0]); DL.cur().n = 2; DL.begin(ids[1]); DL.cur().n = 2; DL.end('c', 3);
      const miss = mk(); 
      window.__arc.start('mole'); await sl(300); document.querySelector('#btnBack').click(); await sl(200);
      window.__arc.start('mole'); await sl(300); O.showMap(); await sl(200);
      const arc = O.evBuf().filter(e => /^arc-/.test(e.m || '') && e.k === 'mleft').map(e => [e.m, e.why, typeof e.sec]);
      return { ids, miss, arc }; });
    ok('#3122 a mission left because another began says next; the same mission again says same', JSON.stringify(r.miss) === JSON.stringify([[r.ids[0], 'same'], [r.ids[0], 'next']]), JSON.stringify(r.miss));
    ok('#3122 an arcade round left by back writes one mleft (reason back, seconds); left by another screen says other', JSON.stringify(r.arc) === JSON.stringify([['arc-mole', 'back', 'number'], ['arc-mole', 'other', 'number']]), JSON.stringify(r.arc)); }
  // #4064 play log gaps: each has its own event or field (ids and kinds only, never text or answers)
  { const r = await p.evaluate(async () => { const O = window.OREN, DL = window.DAYLOG, T = window.TAL, sl = ms => new Promise(r => setTimeout(r, ms)); if (DL.cur()) DL.end('b');
      const att = id => O.evBuf().filter(e => e.k === 'mis' && e.m === id).pop().att;
      // 1. mleft keeps the attempt it ends, in both orders (mission event first, or day-log begin first)
      const n0 = O.evBuf().length;
      O.evMission('gap-a'); DL.begin('gap-a'); DL.cur().n = 2; O.evMission('gap-b'); DL.begin('gap-b');
      DL.begin('gap-c'); DL.cur().n = 2; O.evMission('gap-c'); DL.begin('gap-d');
      const ml = O.evBuf().slice(n0).filter(e => e.k === 'mleft').map(e => [e.m, e.att]);
      const exp = [['gap-a', att('gap-a')], ['gap-b', att('gap-b')], ['gap-c', att('gap-c')]];
      // 1b. #4245 the SAME mission id starts again before the first run's end is written: the first mleft keeps its own attempt (both orders)
      const nS = O.evBuf().length, mis = id => O.evBuf().filter(e => e.k === 'mis' && e.m === id).map(e => e.att);
      if (DL.cur()) DL.end('b');
      O.evMission('gap-s'); DL.begin('gap-s'); DL.cur().n = 2; O.evMission('gap-s'); DL.begin('gap-s'); DL.cur().n = 2;
      DL.begin('gap-t'); O.evMission('gap-t'); DL.cur().n = 2; DL.begin('gap-t'); O.evMission('gap-t'); DL.cur().n = 2; DL.begin('gap-u');
      const sm = id => O.evBuf().slice(nS).filter(e => e.k === 'mleft' && e.m === id).map(e => e.att);
      const same = { s: [sm('gap-s'), mis('gap-s')], t: [sm('gap-t'), mis('gap-t')], all: O.evBuf().slice(nS).filter(e => /^(mis|mleft)$/.test(e.k)).map(e => e.k + e.m + (e.att||'') + (e.why||'')) };
      if (DL.cur()) DL.end('b');
      // 1c. #4283 menu then level (same id): the level keeps its own attempt; a leftover attempt (parent play) is not kept either
      const lv = {}, nM = O.evBuf().length, misA = id => O.evBuf().slice(nM).filter(e => e.k === 'mis' && e.m === id).map(e => e.att);
      O.evMission('gap-m'); DL.begin('gap-m'); O.evMission('gap-m'); lv.menu = [DL.cur().att, misA('gap-m')]; DL.end('q'); lv.mleft = O.evBuf().slice(nM).filter(e => e.k === 'mleft' && e.m === 'gap-m').map(e => e.att);
      O.evMission('gap-p'); DL.begin('gap-p'); O.evMission('gap-p'); lv.left = [DL.cur().att, misA('gap-p')]; DL.end('q');
      // 2. a board game opened from the games hub starts its own mission
      T.ACT['games-hub'].run(() => {}); await sl(100); const n1 = O.evBuf().length;
      document.querySelector('[data-act="game:four"]').click(); await sl(300);
      const hub = O.evBuf().slice(n1).filter(e => e.k === 'mis').map(e => e.m);
      // 3. the coding maze writes a question and an answer per level run
      if (DL.cur()) DL.end('b'); const n2 = O.evBuf().length;
      window.__lessons = false; T.ACT['code-maze'].run(() => {}); await sl(150); document.querySelector('.lvgo').click(); await sl(150); window.__code.solve(); await sl(4000);
      const cm = O.evBuf().slice(n2).filter(e => e.m === 'code-maze').map(e => e.k);
      // 4. the two home buttons have their own tap names
      const hm = document.createElement('div'); hm.innerHTML = '<div class="hrow"></div>'; document.body.appendChild(hm); window.MOM.mount(hm); const acts = [...hm.querySelectorAll('.momb')].map(b => b.dataset.act); hm.remove();
      // 5. the typing invite writes one event when shown and one for the answer
      O.setScreen && O.showMap(); const n3 = O.evBuf().length; let went = 0; T.typeInvite(() => { went++; }); await sl(100);
      const shown = O.evBuf().slice(n3).filter(e => e.k === 'tyinv').map(e => e.a || e.what || '');
      document.querySelector('.tinv .bigbtn.plain').click(); await sl(100);
      const all = O.evBuf().slice(n3).filter(e => e.k === 'tyinv').map(e => e.a || e.what || '');
      return { lv, same, ml, exp, hub, cm, acts, shown, all, went }; });
    ok('#4064 mleft carries the attempt of the mission it ends, not the next one', JSON.stringify(r.ml) === JSON.stringify(r.exp) && r.ml.every(x => x[1]), JSON.stringify(r));
    ok('#4245 the same mission started again keeps each attempt on its own mleft (both orders)', JSON.stringify(r.same.s[0]) === JSON.stringify(r.same.s[1]) && JSON.stringify(r.same.t[0]) === JSON.stringify(r.same.t[1]) && r.same.s[0].length === 2, JSON.stringify(r.same));
    ok('#4283 menu then level: the level line keeps its own (second) attempt and its mleft names it', r.lv.menu[1].length === 2 && r.lv.menu[0] === r.lv.menu[1][1] && r.lv.menu[0] !== r.lv.menu[1][0] && r.lv.mleft.length === 1 && r.lv.mleft[0] === r.lv.menu[1][1], JSON.stringify(r.lv));
    ok('#4283 a leftover attempt (parent play, never claimed) is not kept: the line takes the new attempt', r.lv.left[1].length === 2 && r.lv.left[0] === r.lv.left[1][1], JSON.stringify(r.lv));
    ok('#4064 a board game opened from the games hub starts its own mission (mis, m=four)', r.hub.includes('four'), JSON.stringify(r.hub));
    ok('#4064 the coding maze writes a question, then an answer', r.cm.includes('q') && r.cm.includes('ans'), JSON.stringify(r.cm));
    ok('#4064 the daily surprise and the riddle of the day are two different taps', r.acts.length === 2 && r.acts[0] && r.acts[1] && r.acts[0] !== r.acts[1], JSON.stringify(r.acts));
    ok('#4064 the typing invite writes tyinv when shown and when answered (not now)', JSON.stringify(r.shown) === JSON.stringify(['show']) && JSON.stringify(r.all) === JSON.stringify(['show', 'no']), JSON.stringify(r)); }
  // #4064 a lesson card writes one event per step (card id and step number only)
  { const r = await p.evaluate(async () => { const O = window.OREN, L = window.LESSONS, sl = ms => new Promise(r => setTimeout(r, ms)); window.__lessons = false; const id = Object.keys(L.DEF)[0], n = L.DEF[id].cards.length;
      const n0 = O.evBuf().length; L.show([id], () => {}, () => {}); await sl(150);
      for (let k = 1; k < n; k++) { document.querySelector('.lcgo').click(); await sl(150); }
      return { n, ev: O.evBuf().slice(n0).filter(e => e.k === 'lcs').map(e => [e.id, e.n]), id }; });
    ok('#4064 a lesson card writes lcs for each step: card id and step number', r.n > 1 && JSON.stringify(r.ev) === JSON.stringify(Array.from({ length: r.n }, (_, k) => [r.id, k + 1])), JSON.stringify(r)); }
  // #3122 a hidden tab and the time limit during an arcade round are written at once, with their own reason (no screen change follows); the round then goes on and its end keeps its seconds
  { const r = await p.evaluate(async () => { const O = window.OREN, sl = ms => new Promise(r => setTimeout(r, ms)); const mk = () => O.evBuf().filter(e => /^arc-/.test(e.m || '') && e.k === 'mleft').map(e => [e.m, e.why]);
      const vis = v => { Object.defineProperty(document, 'visibilityState', { get: () => v, configurable: true }); document.dispatchEvent(new Event('visibilitychange')); };
      const base = mk().length; window.__arc.start('mole'); await sl(300); vis('hidden'); await sl(100); vis('visible'); await sl(100);
      const hid = mk().slice(base); window.TAL.askStop(); await sl(200); const tim = mk().slice(base);
      const o = Date.now; Date.now = () => o.call(Date) + 60000; try { window.__arc.finish(5); } finally { Date.now = o; } await sl(200);
      const end = O.evBuf().filter(e => e.k === 'mdone' && e.m === 'arc-mole').pop();
      return { hid, tim, dur: end && end.sec }; });
    ok('#3122 a hidden tab in an arcade round writes one mleft with reason hidden; the time limit writes timeout; the end still has its seconds',
      JSON.stringify(r.hid) === JSON.stringify([['arc-mole', 'hidden']]) && JSON.stringify(r.tim) === JSON.stringify([['arc-mole', 'hidden'], ['arc-mole', 'timeout']]) && r.dur >= 59, JSON.stringify(r)); }
  // #1528 x.sc is the time the tab was visible: 600 s in the mission, 500 s of it hidden -> about 100 s (not 600)
  { const r = await p.evaluate(() => { const DL = window.DAYLOG, id = window.TAL.dailyPool()[0]; if (DL.cur()) DL.end('b');
      const vis = v => { Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => v }); document.dispatchEvent(new Event('visibilitychange')); };
      DL.begin(id); const c = DL.cur(); c.t = Date.now() - 600000; vis('hidden'); c.h0 -= 500000; vis('visible'); const d = c.d; DL.end('c', 3); delete document.visibilityState;
      const e = DL.rows(d).filter(x => x[1] === id && x[6] === 'c')[0]; return { sc: e && e[7] && e[7].sc, e }; });
    ok('#1528 time in a mission leaves out the time the tab was hidden', r.sc >= 95 && r.sc <= 110, JSON.stringify(r)); }
  // #6115 the end event of a mission says the same seconds as its log line: hidden time is left out of both (finished, left, skipped; also ended while still hidden)
  { const r = await p.evaluate(() => { const DL = window.DAYLOG, O = window.OREN, id = window.TAL.dailyPool()[0], out = []; if (DL.cur()) DL.end('b');
      const vis = v => { Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => v }); document.dispatchEvent(new Event('visibilitychange')); };
      const tr = O.track; let got = []; O.track = (k, d) => { got.push({ k, ...d }); return tr.call(O, k, d); };
      for (const [o, still] of [['c', 0], ['q', 0], ['k', 0], ['q', 1]]) { got = []; DL.begin(id); const c = DL.cur(); c.t = Date.now() - 600000; vis('hidden'); c.h0 -= 500000; if (!still) vis('visible'); DL.end(o, 0);
        const ev = got.filter(e => /^(mdone|mleft|mskip)$/.test(e.k) && e.m === id), ln = O.save.alog[c.d].e.slice(-1)[0]; out.push({ o, still, n: ev.length, ev: ev[0] && ev[0].sec, line: ln[7] && ln[7].sc }); }
      O.track = tr; delete document.visibilityState; document.dispatchEvent(new Event('visibilitychange')); return out; });
    ok('#6115 the end event (mdone, mleft, mskip) has the same seconds as the log line, without the hidden time', r.length === 4 && r.every(x => x.n === 1 && x.ev === x.line && x.ev >= 95 && x.ev <= 110), JSON.stringify(r)); }
  // #838 end screens: finale -> one pathend, time-up -> one timeup (each once per showing)
  { const r = await p.evaluate(async () => { const O = window.OREN, T = window.TAL, sl = ms => new Promise(r => setTimeout(r, ms)); const cnt = k => O.evBuf().filter(e => e.k === k);
      T.S().prof = { an: 'cat', col: '#3a8fc4', love: 'art' }; const d = T.dailyEnsure(); d.t = T.dailyPool().slice(0, 3); d.done = d.t.map(() => 1); d.claimed = 0; d.bs = 0; d.ch = 'math'; T.home(); await sl(300);
      const btn = document.querySelector('.today .bigbtn.gold'); if (btn) btn.click(); await sl(300);
      const pe = cnt('pathend').map(e => [e.n, e.len, d.t.length]);
      document.querySelector('#ov').hidden = true;
      const st = T.S().set; st.lim = Object.assign(st.lim || {}, { bed: 1, bedOff: null }); document.querySelectorAll('.tlock').forEach(e => e.remove());
      T.limCheck(); await sl(200); T.limCheck(); await sl(200);
      return { btn: !!btn, pe, tu: cnt('timeup').map(e => e.kind), lock: !!document.querySelector('.tlock') }; });
    ok('#838 finale shows -> one pathend with missions done and path length', r.btn && r.pe.length === 1 && r.pe[0][0] === r.pe[0][2] && r.pe[0][1] === r.pe[0][2], JSON.stringify(r));
    ok('#838 time-up screen shows -> one timeup with its kind (shown again while it is up: still one)', r.lock && r.tu.length === 1 && r.tu[0] === 'bed', JSON.stringify(r));
    // #839 a built path -> one path event with the domain and each step with its source; a story from the list -> a mission with via
    { const r = await p.evaluate(async () => { const O = window.OREN, T = window.TAL, sl = ms => new Promise(r => setTimeout(r, ms)); const cnt = k => O.evBuf().filter(e => e.k === k);
        T.S().prof = { an: 'cat', col: '#3a8fc4', love: 'art' }; const d = T.dailyEnsure(); d.t = []; d.done = []; d.q = []; d.cr = ['tog:' + (T.TOG[0] || {}).k]; d.ch = null; d.bs = 0; d.rv = 1; d.en = 1;
        const n0 = cnt('path').length; T.chooseDay('math', null, 1); await sl(100);
        const pe = cnt('path').slice(n0), e = pe[0] || {}; const ps = Object.keys(e).filter(k => /^p\d+$/.test(k)).sort().map(k => e[k]);
        const m0 = cnt('mis').length; T.openStories(() => {}); await sl(100); const card = document.querySelector('#sTal .actc'); if (card) card.click(); await sl(200);
        const ms = cnt('mis').slice(m0);
        /* the #685 break (every 3rd day) is added after the path event: count the missions only */
        return { n: pe.length, dm: e.dm, cnt: e.n, ps, len: d.t.filter(x => !/^ask:/.test(x)).length, mis: ms.map(x => [x.m, x.via]), card: !!card }; });
      const SRCS = ['first', 'engine', 'random', 'surprise', 'review', 'vary', 'english', 'parent'];
      ok('#839 a built path -> one path event: domain, steps in order, each with a known source', r.n === 1 && r.dm === 'math' && r.cnt === r.len && r.ps.length === r.len && r.ps.every(x => SRCS.includes(x.split(':').pop())) && r.ps.some(x => /:(engine|random)$/.test(x)), JSON.stringify(r));
      ok('#839 a story opened from the list -> a mission begin with via stories-list', r.card && r.mis.length === 1 && /^story-/.test(r.mis[0][0]) && r.mis[0][1] === 'stories-list', JSON.stringify(r)); }
    // #6047 "something else" -> math, and the variety rule dropped the level: the level put back is in the path event too, in the order of the path
    { const r = await p.evaluate(async () => { const O = window.OREN, T = window.TAL, sl = ms => new Promise(r => setTimeout(r, ms)); const cnt = k => O.evBuf().filter(e => e.k === k), out = [];
        for (const drop of [1, 0]) { const d = T.dailyEnsure(); d.t = []; d.done = []; d.q = []; d.cr = []; d.ch = null; d.bs = 0; d.en = 1; d.ask = { k: 'x', st: 'o' };
          const vary = T.vary; T.vary = function (...a) { const v = vary.apply(this, a).filter(x => x !== 'math'); return drop ? v : ['math', ...v]; };
          const n0 = cnt('path').length; T.otherDay(); const b = document.querySelector('#sTal [data-act="o:math"]'); if (b) b.click(); T.vary = vary; await sl(200);
          const pe = cnt('path').slice(n0), e = pe[0] || {}, ps = []; for (let i = 0; i < 12; i++) if (e['p' + i]) ps.push(e['p' + i]);
          out.push({ drop, tile: !!b, n: pe.length, cnt: e.n, ps, t: d.t.slice() }); O.showMap(); }
        return out; });
      ok('#6047 the level put back by the other-level pick is in the path event: same steps as the path, the level once and first (also when the rule kept it)', r.every(x => x.tile && x.n === 1 && x.cnt === x.t.length && x.ps.map(y => y.replace(/:[^:]*$/, '')).join() === x.t.join() && x.t[0] === 'math' && x.t.filter(y => y === 'math').length === 1 && x.ps.every(y => /:(first|engine|random|surprise|review|vary|english|parent)$/.test(y))), JSON.stringify(r)); }
    // #1926 own page without the family (the quiz answers stamp save.frt, and the family sync would hand it to the later #1681 page)
    const cq = await b.newContext(L.VIEWPORT); await cq.addInitScript(() => { window.__fast = true; window.__noFamily = true; window.TAL_noHome = true; window.__ssWait = 100; });
    const pq = await cq.newPage(); await pq.goto(BASE + '/'); await pq.waitForFunction(() => window.OREN && window.OREN.evlog, null, { timeout: 20000 }); await L.noCoach(pq);
    // #1926 story chapter reading time + peeks (numbers only), hero offer evaluation (offered or not + the rule); synthetic data
    { const r = await pq.evaluate(async () => { const O = window.OREN, T = window.TAL, sl = ms => new Promise(r => setTimeout(r, ms)); const cnt = k => O.evBuf().filter(e => e.k === k);
        const c0 = cnt('chap').length, k0 = cnt('peek').length; T.readStory(0, () => {}); await sl(250);
        let n = 0; while (!document.querySelector('#sTal .stgo') === false && n++ < 10) { const g = document.querySelector('#sTal .stgo'); const was = document.querySelector('#sTal .sl'); g.click(); await sl(250); if (document.querySelector('#sTal .qside')) break; }
        const side = document.querySelector('#sTal .qside'); if (side) { side.click(); await sl(150); const b = document.querySelector('#sTal .stback'); if (b) b.click(); await sl(100); }
        const ch = cnt('chap').slice(c0), pk = cnt('peek').slice(k0);
        window.__hero = true; window.__fast = true; const h0 = cnt('heroev').length; let q = 0;
        T.quiz({ id: 'hero-e', title: 't', n: 9, back: () => {}, gen: () => { q++; return { pr: 'שאלה ' + q, opts: ['א', 'ב', 'ג'], ans: q % 3, key: 'hero-e' + q }; } }); await sl(100);
        for (let k = 0; k < 3; k++) { await sl(30); [...window.__quiz.wrap.querySelectorAll('.chs .chb')][window.__quiz.ans].click(); await sl(1700); }
        const he = cnt('heroev').slice(h0); window.__hero = false;
        return { ch: ch.map(e => [e.c, typeof e.ms, e.m]), pk: pk.map(e => e.m), side: !!side, he: he.map(e => [e.m, e.off, e.why]) }; });
      ok('#1926 each chapter is logged with its number and reading time (numbers only)', r.ch.length >= 1 && r.ch.every(x => typeof x[0] === 'number' && x[1] === 'number' && /^story-0$/.test(x[2])), JSON.stringify(r.ch));
      ok('#1926 each peek into the story is logged', r.side && r.pk.length === 1 && r.pk[0] === 'story-0', JSON.stringify(r.pk));
      ok('#1926 hero offer evaluation is logged: offered, with the rule', r.he.length === 1 && r.he[0][0] === 'hero-e' && r.he[0][1] === 1 && r.he[0][2] === 'streak', JSON.stringify(r.he)); }
    { const r = await pq.evaluate(async () => { const O = window.OREN, T = window.TAL, sl = ms => new Promise(r => setTimeout(r, ms)); const cnt = k => O.evBuf().filter(e => e.k === k);
        window.__hero = true; window.__fast = true; const h0 = cnt('heroev').length; let q = 0;
        T.quiz({ id: 'hero-f', title: 't', n: 4, back: () => {}, gen: () => { q++; return { pr: 'שאלה ' + q, opts: ['א', 'ב', 'ג'], ans: q % 3, key: 'hero-f' + q }; } }); await sl(100);
        for (let k = 0; k < 3; k++) { await sl(30); [...window.__quiz.wrap.querySelectorAll('.chs .chb')][window.__quiz.ans].click(); await sl(1700); }
        const he = cnt('heroev').slice(h0); window.__hero = false; return he.map(e => [e.m, e.off, e.why]); });
      ok('#1926 hero offer evaluation is logged: not offered (too few questions left), with the rule', r.length === 1 && r[0][1] === 0 && r[0][2] === 'few-left', JSON.stringify(r)); }
    await cq.close();
    await p.evaluate(() => { document.querySelectorAll('.tlock').forEach(e => e.remove()); document.body.classList.remove('tlocked'); window.TAL.S().set.lim.bedOff = window.OREN.today(); });
    await p.evaluate(() => { const O = window.__oren4; O.playLevel(O.ALLLV[0]); }); await sleep(400); }
  ok('session end on page hide', K('se').length === 1 && K('se')[0].dur >= 0, '');
  ok('screen changes with time spent', K('scr').some(e => e.s === 'sPlay') && K('scr').every(e => typeof e.ms === 'number'), JSON.stringify(K('scr').slice(0, 3)));
  ok('answers carry the time to answer and the question id', K('ans').length === 3 && K('ans').every(e => e.ms >= 0 && e.q && e.m === q0.m), JSON.stringify(K('ans')));
  ok('#2306 real answer taps (pad keys, choice buttons) are not flagged dead', K('tap').length >= 3 && K('tap').every(e => !e.dead), JSON.stringify(K('tap').filter(e => e.dead).slice(0, 2)));
  ok('every tap: screen + target id, no text', K('tap').length >= 3 && K('tap').every(e => e.s && e.tg && Object.keys(e).every(k => ['i', 't', 'k', 's', 'tg', 'm', 'x', 'sid', 'bot', 'gv', 'dead', 'early', 'pt'].includes(k))), JSON.stringify(K('tap').slice(0, 2)));
  ok('performance: page load time', K('perf').length === 1 && K('perf')[0].load > 0, JSON.stringify(K('perf')));
  ok('no personal data or kid text: no Hebrew in any event', !/[א-ת]/.test(JSON.stringify(raw)));
  // errors, console errors/warnings and rejections carry a small state snapshot
  await p.evaluate(() => { setTimeout(() => { throw new Error('boom348'); }, 0); console.error('cerr348'); console.warn('cwarn348'); Promise.reject(new Error('rej348')); }); await sleep(300);
  await p.evaluate(() => window.OREN.evFlush('hide')); await sleep(600);
  { const r2 = (await summary(100)).raw || []; const e = r2.find(x => x.k === 'err' && /boom348/.test(x.msg)) || {};
    ok('JS error logged with a state snapshot (screen, mission, question, level, stars)', e.s === 'sPlay' && e.m === q0.m && !!e.q && !!e.lv && 'st' in e, JSON.stringify(e));
    ok('unhandled rejection, console error and warning logged', r2.some(x => x.k === 'err' && /rej348/.test(x.msg) && x.rej === 1) && r2.some(x => x.k === 'cerr' && /cerr348/.test(x.msg) && x.s) && r2.some(x => x.k === 'cwarn' && /cwarn348/.test(x.msg)), JSON.stringify(r2.filter(x => /err|warn/.test(x.k)))); }
  // #1226 (G9) a broken <img> is one `err` event with rs:'img' and the path WITHOUT its query; the same path again is not logged twice (a flood is bounded)
  await p.evaluate(() => { for (let k = 0; k < 2; k++) { const im = document.createElement('img'); im.src = '/g9-missing.png?v=123&x=y'; document.body.appendChild(im); } const j = document.createElement('img'); j.src = '/g9-other.png'; document.body.appendChild(j); }); await sleep(600);
  await p.evaluate(() => window.OREN.evFlush('hide')); await sleep(600);
  { const im = ((await summary(100)).raw || []).filter(x => x.k === 'err' && x.rs === 'img');
    ok('#1226 broken images: one err per path, rs img, path without the query string', im.length === 2 && im.some(x => x.at === '/g9-missing.png') && im.some(x => x.at === '/g9-other.png') && im.every(x => !/[?#]/.test(x.at) && !x.msg), JSON.stringify(im));
    // cap respected: broken images go through track(), so past EV.cap they stop and are counted in EV.drop
    // #6299 all of it is ONE synchronous task: the 7 `error` events are dispatched here (handled by the game's listener when dispatchEvent returns; the
    // images' own later errors are the same paths, so not logged again) and the buffer is set aside, so a slow response, a send or another event cannot change the result
    const c = await p.evaluate(() => { const E = window.__EV, old = { cap: E.cap, buf: E.buf, n: E.n, drop: E.drop }, imgs = [];
      try { E.buf = []; E.cap = E.n + 3;
        for (let k = 0; k < 7; k++) { const j = document.createElement('img'); j.src = '/g9-cap' + k + '.png'; imgs.push(document.body.appendChild(j)); j.dispatchEvent(new Event('error')); }
        return { n: E.buf.filter(e => e.k === 'err' && e.rs === 'img' && /^\/g9-cap/.test(e.at)).length, d: E.drop - old.drop }; }
      finally { Object.assign(E, old); imgs.forEach(j => j.remove()); } });
    ok('#1226 broken images respect the event cap (3 kept, the other 4 counted in EV.drop)', c.n === 3 && c.d === 4, JSON.stringify(c)); }
  // batching: at most one send per ~60 s besides page hide
  { await p.evaluate(() => { window.__logGap = 60000; window.OREN.evFlush('hide'); }); await sleep(300); const n0 = posts;
    await p.evaluate(() => { for (let k = 0; k < 3; k++) { window.OREN.track('tap', { s: 'x', tg: '#a' }); window.OREN.persist(); window.OREN.evFlush('tick'); } }); await sleep(500);
    ok('batching: saves and ticks within a minute make no extra send', posts === n0, String(posts - n0)); }
  // #4070 a parent's pmark goes out at once, inside the 60 s gap (no __logGap=0 here)
  { await p.evaluate(() => { window.__logGap = 0; window.OREN.evFlush('tick'); }); await sleep(300); const n4 = posts;
    await p.evaluate(() => { window.__logGap = 60000; window.__EV.last = Date.now(); window.OREN.track('pmark', { w: 'bored', ks: 'x', kt: 1 }); window.OREN.evFlush('pmark'); }); await sleep(400); const a = posts;
    await p.evaluate(() => { window.__EV.last = Date.now(); window.OREN.track('tap', { s: 'x', tg: '#g' }); window.OREN.evFlush('tick'); }); await sleep(250);
    ok('#4070 pmark skips the 60 s log gap (a plain tick still waits)', a > n4 && posts === a, JSON.stringify({ n4, a, posts })); }
  // #3249 a fast burst (synthetic taps, more than 200 and up to the 600 buffer limit, then past it) inside one 60 s gap: nothing is cut, EV.drop stays 0
  { const r = await p.evaluate(async () => { const O = window.OREN, E = window.__EV, sl = ms => new Promise(r => setTimeout(r, ms)); window.__logGap = 0; for (let k = 0; k < 20 && (E.buf.length || E.busy); k++) { O.evFlush('tick'); await sl(150); }
      window.__logGap = 60000; E.last = Date.now(); const d0 = E.drop, n0 = E.n;
      for (let k = 0; k < 560; k++) O.track('tap', { s: 'x', tg: '#z' + k }); await sl(400);   // 560 events in one minute, no tick yet
      const mid = { d: E.drop - d0, b: E.buf.length };
      for (let k = 0; k < 300; k++) O.track('tap', { s: 'x', tg: '#y' + k }); await sl(400);   // 860 in the minute: more than the buffer holds
      for (let k = 0; k < 20 && (E.buf.length || E.busy); k++) { window.__logGap = 0; O.evFlush('tick'); await sl(150); }
      return { mid, drop: E.drop - d0, sent: E.n - n0, buf: E.buf.length }; });
    ok('#3249 a burst of 860 events in one minute (past the 600 buffer): none cut, EV.drop stays 0, the buffer empties', r.mid.d === 0 && r.drop === 0 && r.buf === 0 && r.sent >= 860, JSON.stringify(r)); }
  // offline: capped buffer, oldest dropped, no retry loop
  { FAIL = true; const p0 = posts; await p.evaluate(() => { window.__logGap = 0; for (let k = 0; k < 700; k++) window.OREN.track('tap', { s: 'x', tg: '#b' + k }); window.OREN.evFlush('tick'); });
    for (let k = 0; k < 50 && posts === p0; k++) await sleep(100);   // wait for the first (failing) send to reach the server: under load a fixed sleep counted it as a retry
    // #1736 the page's own 60 s tick (setInterval) also sends when the gap is 0: under load it can land in this window and look like a retry, so from here the normal gap holds (a retry loop that ignores it, like 'sync', is still caught)
    await p.evaluate(() => { window.__logGap = 60000; }); await sleep(300); const n0 = posts; await sleep(1500);
    const st = await p.evaluate(() => window.OREN.evlog());
    const tp = await p.evaluate(() => window.OREN.evBuf().filter(e => e.k === 'tap').map(e => e.tg));   // #1073 save sync rows (fs) may come after the last tap
    ok('offline: the buffer is capped (oldest dropped) and kept on the device', st.buf === 600 && tp[tp.length - 1] === '#b699' && tp[0] !== '#b0' && st.kept === 600, JSON.stringify(st));
    ok('offline: no retry loop (no new sends while nothing happens)', posts === n0, String(posts - n0));
    ok('#1072 trim: the 100+ events cut by the trim are counted, not lost silently', st.drop >= 100, JSON.stringify(st));
    { const B = await p.evaluate(() => window.OREN.evBuf()); const m = B.filter(e => e.k === 'drp' || e.k === 'snd');   // #1736 the markers put back with a failed batch carry bot:1 too (this was the flaky #1604 check)
      ok('#1736 the drop / send-state markers of an automated page carry bot:1', m.length >= 1 && B.every(e => e.bot === 1), JSON.stringify({ n: B.length, m: m.length, nobot: B.filter(e => e.bot !== 1).map(e => e.k) })); }
    // a failed send puts the batch back: when the buffer is full again the cut events are counted too
    const d0 = st.drop; await p.evaluate(() => { for (let k = 0; k < 50; k++) window.OREN.track('tap', { s: 'x', tg: '#e' + k }); }); const d1 = (await p.evaluate(() => window.OREN.evlog())).drop;
    ok('#1072 failed-send re-queue: events cut when the batch goes back are counted', d1 === d0 + 50, d0 + ' -> ' + d1);   // #2774 exact: the buffer is full, so each of the 50 new events cuts exactly one old one
    { await p.evaluate(() => { window.__logGap = 0; window.OREN.evFlush('hide'); }); await sleep(300); const kept = await p.evaluate(() => JSON.parse(localStorage.getItem('oren4-ev') || 'null')); const lg = await p.evaluate(() => window.OREN.evlog());
      ok('#2774 the drop count is kept with the buffer on the device (survives a reload)', kept && kept.drop > 0 && kept.drop <= lg.drop && typeof kept.dm === 'number', JSON.stringify({ kd: kept && kept.drop, kdm: kept && kept.dm, d: lg.drop })); }
    FAIL = false; await p.evaluate(() => { window.__logGap = 0; window.OREN.evFlush('tick'); }); await sleep(600);
    ok('back online: the next send carries the kept events', (await p.evaluate(() => window.OREN.evlog().buf)) <= 400, JSON.stringify(await p.evaluate(() => window.OREN.evlog())));
    { const tot = (await p.evaluate(() => window.OREN.evlog())).drop; const mk = ((await (await fetch(BASE + '/api/log/raw?k=drp&sid=' + (await p.evaluate(() => window.OREN.evlog().sid)) + '&n=5000', H)).json()).ev || []).sort((a, b) => a.i - b.i);   // #1728 asked by kind: the backlog now lands in one go, so the marker is no longer among the newest 500
      ok('#1072 the drop count reaches the server as a marker event (no session-end event needed)', mk.length >= 1 && mk.reduce((a, e) => a + e.n, 0) === tot && mk[mk.length - 1].tot === tot, JSON.stringify(mk) + ' tot=' + tot); } }
  // #1072 a failed send of a full batch: the re-queue overflows the buffer, the cut events are counted
  { FAIL = true; const r = await p.evaluate(async () => { const O = window.OREN; window.__logGap = 0; O.evFlush('tick'); await new Promise(r => setTimeout(r, 300)); const d0 = O.evlog().drop;
      for (let k = 0; k < 300; k++) O.track('tap', { s: 'x', tg: '#f' + k }); O.evFlush('tick'); await new Promise(r => setTimeout(r, 500)); return { d0, d1: O.evlog().drop, buf: O.evlog().buf }; });
    ok('#1072 re-queue after a failed send never exceeds the cap and counts what it cuts', r.buf <= 600 && r.d1 >= r.d0, JSON.stringify(r));
  // #3166 the real runaway guard (EV.cap = 20000): at the cap new events are not kept, but counted in EV.drop
  { const r = await p.evaluate(() => { const E = window.__EV, O = window.OREN; const cap = E.cap, n0 = E.n; E.n = E.cap; const d0 = E.drop, b0 = E.buf.length; for (let k = 0; k < 5; k++) O.track('tap', { s: 'x', tg: '#cap' + k }); const r = { cap, d: E.drop - d0, b: E.buf.length - b0 }; E.n = n0; return r; });
    ok('#3166 the 20000 runaway guard keeps nothing past the cap and counts every cut event in drop', r.cap === 20000 && r.d === 5 && r.b === 0, JSON.stringify(r)); }
    FAIL = false; await p.evaluate(() => window.OREN.evFlush('tick')); await sleep(600); }
  // #1450 a long session is recorded to its end (no 2000 cap); the session-end event reports failed sends
  { const st = await p.evaluate(() => { for (let k = 0; k < 2500; k++) window.OREN.track('tap', { s: 'x', tg: '#c' + k }); const O = window.OREN; return { ...O.evlog(), lastEv: O.evBuf().pop().tg }; });
    ok('#1450 long session: events past 2000 are still recorded (the last one is kept)', st.n >= 2500 && st.lastEv === '#c2499', JSON.stringify(st)); }
  // #1450 a hung send times out, busy clears, the batch goes back and a later batch is still sent; the failure is counted
  { const r = await p.evaluate(async () => { const O = window.OREN, of = window.fetch; window.__logGap = 0; window.__logTimeout = 300;
      let aborted; const abortSeen = new Promise(r => { aborted = r; });
      window.fetch = (u, o) => /api\/log/.test(u) ? new Promise((_, rej) => { o.signal.addEventListener('abort', () => { rej(new Error('abort')); aborted(); }); }) : of(u, o);
      const f0 = O.evlog().fail; O.evFlush('tick'); const busy1 = O.evlog().busy; await Promise.race([abortSeen, new Promise(r => setTimeout(r, 30000))]); for (let k = 0; k < 50 && O.evlog().busy; k++) await Promise.resolve(); const a = O.evlog();   /* #3940 wait on the abort event itself (no sleep, no poll of the clock): the rejection then settles in a few microtask turns, which are counted, not timed */
      window.fetch = of; return { f0, busy1, busy2: a.busy, f1: a.fail, buf: a.buf }; });
    ok('#1450 hung send: busy is set while it hangs, then the timeout clears it and counts a failure', r.busy1 === 1 && r.busy2 === 0 && r.f1 === r.f0 + 1 && r.buf > 0, JSON.stringify(r));
    const n0 = posts; await p.evaluate(() => { window.OREN.evFlush('tick'); }); for (let k = 0; k < 50 && posts === n0; k++) await sleep(100);
    ok('#1450 after a timeout the next batch is sent', posts > n0, String(posts - n0)); }
  // #1728 a batch the server refuses for good (4xx) never blocks the log: it is split, the one bad event is cut and counted, everything else goes on
  { MODE.poison = 1; const r = await p.evaluate(async () => { const O = window.OREN, sl = ms => new Promise(r => setTimeout(r, ms)); window.__logGap = 0; for (let k = 0; k < 6 && O.evlog().buf; k++) { O.evFlush('tick'); await sl(250); } const d0 = O.evlog().drop;
      O.track('tap', { s: 'x', tg: '#p0' }); O.track('pzn', {}); for (let k = 0; k < 300; k++) O.track('tap', { s: 'x', tg: '#p1_' + k });
      for (let k = 0; k < 30 && O.evlog().buf; k++) { O.evFlush('tick'); await sl(200); } return { d0, ...O.evlog() }; });
    MODE.poison = 0;
    ok('#1728 a refused (4xx) batch is split and its bad event cut and counted: the buffer drains, the rest arrives (drop +1)', r.buf === 0 && r.drop - r.d0 === 1, JSON.stringify({ buf: r.buf, d0: r.d0, drop: r.drop })); }
  // #3946 a refused batch of ONE real event + the drop marker: the event is cut and counted, and the marker's count is not lost (the marker goes out again with the new total)
  { MODE.poison = 1; const r = await p.evaluate(async () => { const O = window.OREN, E = window.__EV, sl = ms => new Promise(r => setTimeout(r, ms)); window.__logGap = 0; for (let k = 0; k < 6 && O.evlog().buf; k++) { O.evFlush('tick'); await sl(250); }
      const d0 = E.drop; E.drop += 5; E.bn = 1; O.track('pzn', {});
      for (let k = 0; k < 30 && (O.evlog().buf || E.drop > E.dm); k++) { O.evFlush('tick'); await sl(200); } return { d0, drop: E.drop, dm: E.dm, buf: O.evlog().buf }; });
    MODE.poison = 0; const sum = MKS.filter(e => e.tot >= r.d0 + 6).reduce((a, e) => a + e.n, 0);
    ok('#3946 a refused 1-event+marker batch: the event is cut (drop +6) and the 5 marked drops are not lost: a marker with tot=' + (r.d0 + 6) + ' reached the server and nothing is left unmarked', r.drop === r.d0 + 6 && r.dm === r.drop && r.buf === 0 && sum >= 6, JSON.stringify({ r, sum })); }
  // #3946 a trimmed snd (status) marker is not a drop: it is not an event of the kid
  { FAIL = true; const r = await p.evaluate(() => { const E = window.__EV, O = window.OREN; window.__logGap = 0; const n0 = E.drop;
      for (let k = 0; k < 600; k++) E.buf.push({ i: ++E.n, t: Date.now(), k: 'snd' }); O.track('ans', { q: 'z', ok: 1 }); return { d: E.drop - n0, snd: E.buf.filter(e => e.k === 'snd').length }; });
    FAIL = false; await p.evaluate(async () => { for (let k = 0; k < 10 && window.OREN.evlog().buf; k++) { window.OREN.evFlush('tick'); await new Promise(r => setTimeout(r, 250)); } });
    ok('#3946 snd markers cut by the trim are not counted as drops', r.d === 0, JSON.stringify(r)); }
  // #1728 a session open for 12 h with a steady event rate: every batch goes out, nothing is dropped while online
  { const r = await p.evaluate(async () => { const O = window.OREN, sl = ms => new Promise(r => setTimeout(r, ms)); window.__logGap = 0; for (let k = 0; k < 6 && O.evlog().buf; k++) { O.evFlush('tick'); await sl(250); } const d0 = O.evlog().drop;
      for (let t = 0; t < 720; t++) { for (let k = 0; k < 8; k++) O.track(k % 4 ? 'tap' : 'ans', { s: 'x', tg: '#h' + t + '_' + k }); O.evFlush('tick'); await sl(4); }
      for (let k = 0; k < 40 && O.evlog().buf; k++) { O.evFlush('tick'); await sl(150); } return { d0, ...O.evlog() }; });
    ok('#1728 a fake 12 h session (720 ticks, 5760 events) online: drop stays 0 and the buffer is empty at the end', r.drop === r.d0 && r.buf === 0, JSON.stringify({ d0: r.d0, drop: r.drop, buf: r.buf, fail: r.fail })); }
  // #1728 offline overflow cuts the low-value kinds first (tap, au, clip ...), the answers, missions and errors stay
  { FAIL = true; const r = await p.evaluate(() => { const O = window.OREN; window.__logGap = 0; const n0 = O.evlog().drop;
      for (let k = 0; k < 120; k++) { O.track('ans', { q: 'a' + k, ok: 1 }); O.track('mdone', { m: 'm' + k, sec: 5 }); O.track('err', { msg: 'e' + k }); }
      for (let k = 0; k < 800; k++) { O.track(k % 3 ? 'tap' : 'au', { s: 'x', tg: '#o' + k }); }
      // #2293 flaky (Q6): on a loaded runner the page itself logged a stray ans/err of its own in the same moment (ans=122), so only OUR events (a<n>, m<n>, e<n>) are counted
      const mine = { ans: e => /^a\d+$/.test(e.q), mdone: e => /^m\d+$/.test(e.m), err: e => /^e\d+$/.test(e.msg) };
      const c = {}; for (const e of O.evBuf()) c[e.k] = (c[e.k] || 0) + (mine[e.k] && !mine[e.k](e) ? 0 : 1); return { c, drop: O.evlog().drop - n0, buf: O.evlog().buf }; });
    FAIL = false; await p.evaluate(async () => { for (let k = 0; k < 10 && window.OREN.evlog().buf; k++) { window.OREN.evFlush('tick'); await new Promise(r => setTimeout(r, 250)); } });
    ok('#1728 offline overflow: the buffer stays at 600, all 360 answers, mission ends and errors are kept, only taps and audio are cut', r.buf === 600 && r.c.ans === 120 && r.c.mdone === 120 && r.c.err === 120 && r.drop >= 800 - 240, JSON.stringify(r)); }
  // #1728 an arcade round sends a real mdone.sec (time from start to the end of the round) and its score
  { const r = await p.evaluate(async () => { const O = window.OREN, sl = ms => new Promise(r => setTimeout(r, ms)); const n0 = O.evBuf().length; window.__arc.start('mole'); await sl(300);
      const o = Date.now; Date.now = () => o.call(Date) + 90000; try { window.__arc.finish(9); } finally { Date.now = o; } await sl(200);
      return O.evBuf().slice(n0).filter(e => e.k === 'mdone' && /arc-mole/.test(e.m)); });
    ok('#1728 an arcade round: one mdone with m arc-mole, sec >= 90 (not 0) and the score', r.length === 1 && r[0].sec >= 90 && r[0].sec < 200 && r[0].sc === 9, JSON.stringify(r)); }
  // #3946 the arcade round seconds leave out the time the tab was hidden (like #1528)
  { const r = await p.evaluate(async () => { const O = window.OREN, sl = ms => new Promise(r => setTimeout(r, ms)); window.__arc.start('mole'); await sl(300); const got = [], t0 = O.track; O.track = (k, d) => { got.push({ k, ...d }); return t0.call(O, k, d); };
      const vis = st => { Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => st }); document.dispatchEvent(new Event('visibilitychange')); };
      const o = Date.now; let off = 0; Date.now = () => o.call(Date) + off;
      try { vis('hidden'); off = 100000; vis('visible'); off = 160000; window.__arc.finish(4); } finally { Date.now = o; delete document.visibilityState; O.track = t0; } await sl(200);
      return got.filter(e => e.k === 'mend' && /arc-mole/.test(e.m)); });
    ok('#3946 an arcade round (mend.dur): 100 s hidden of 160 s is not counted (sec about 60)', r.length === 1 && r[0].dur >= 55 && r[0].dur < 90, JSON.stringify(r)); }
  // #3946 the arcade round seconds leave out the pause-button time
  { const r = await p.evaluate(async () => { const O = window.OREN, sl = ms => new Promise(r => setTimeout(r, ms)); window.__arc.start('mole'); await sl(300);
      const got = [], t0 = O.track; O.track = (k, d) => { got.push({ k, ...d }); return t0.call(O, k, d); };
      const o = Date.now; let off = 0; Date.now = () => o.call(Date) + off;
      try { O.pauseOn(); off = 100000; O.pauseOff(); off = 160000; window.__arc.finish(4); } finally { Date.now = o; O.track = t0; } await sl(200);
      return got.filter(e => e.k === 'mend' && /arc-mole/.test(e.m)); });
    ok('#3946 an arcade round (mend.dur): 100 s paused of 160 s is not counted (about 60)', r.length === 1 && r[0].dur >= 55 && r[0].dur < 90, JSON.stringify(r)); }
  // #1602 a slow and a failing upload: a long session reaches the server whole, in order, with no gap; the counters match what the server saw
  { const c2 = await b.newContext(L.VIEWPORT); await c2.addInitScript(() => { window.__fast = true; window.__famGap = 0; window.TAL_noHome = true; window.__logTimeout = 400; window.__ssWait = 100; window.__logGap = 0; });
    MODE.skip = await p.evaluate(() => window.OREN.evlog().sid); const p2 = await c2.newPage(); MODE.fail = 2; MODE.hang = 1; MODE.slow = 60;           // the session start fails twice (retried alone), then one send hangs past the timeout, then slow ok sends
    await p2.goto(BASE + '/'); await p2.waitForFunction(() => window.OREN && window.OREN.family, null, { timeout: 20000 });
    await p2.waitForFunction(() => window.OREN.evlog().ss === 1, null, { timeout: 15000 });
    const sid = await p2.evaluate(() => window.OREN.evlog().sid);
    for (let r = 0; r < 25; r++) { await p2.evaluate(r => { for (let k = 0; k < 40; k++) window.OREN.track('tap', { s: 'x', tg: '#r' + r + '_' + k }); window.OREN.evFlush('tick'); }, r); await sleep(120); }
    for (let k = 0; k < 40 && (await p2.evaluate(() => window.OREN.evlog().buf)) > 0; k++) { await p2.evaluate(() => window.OREN.evFlush('tick')); await sleep(250); }
    await sleep(700); const st = await p2.evaluate(() => ({ ...window.OREN.evlog(), n: window.OREN.evlog().n }));
    const rw = (await (await fetch(BASE + '/api/log/raw?sid=' + sid + '&n=5000', H)).json()).ev.reverse();
    const ids = rw.map(e => e.i), taps = rw.filter(e => e.k === 'tap').map(e => e.i);
    ok('#1602 long session over a failing and a slow upload: every event arrives (no gap, none twice)', st.buf === 0 && JSON.stringify([...ids].sort((x, y) => x - y)) === JSON.stringify(Array.from({ length: st.n }, (_, k) => k + 1)) && taps.length === 1000, JSON.stringify({ n: st.n, got: ids.length, taps: taps.length, buf: st.buf, drop: st.drop }));
    ok('#1602 the events arrive in order', taps.every((x, k) => !k || x > taps[k - 1]) && rw[0].k === 'ss', JSON.stringify(taps.slice(0, 5)));
    const snd = rw.filter(e => e.k === 'snd').pop() || {};
    ok('#1602 the counters match what happened: the 2 failed starts (5xx), the aborted send, and the ok sends the server saw', st.st.srv === 2 && st.st.abt === 1 && st.st.ok === SEEN[sid] && st.st.mxb > 0, JSON.stringify({ st: st.st, seen: SEEN[sid] }));
    ok('#1602 the counters reach the server in the log itself (a snd event), with the failures counted', snd.srv === 2 && snd.abt === 1 && snd.ok > 0 && snd.mxb > 0 && snd.lst === 200, JSON.stringify(snd));
    // the session start went alone, first, after the retries
    const wire = WIRE.filter(w => w.sid === sid); const firstOk = rw[0];
    ok('#1602 the session start is sent alone (one event in its request) and retried until it lands', wire[0].ev === 1 && wire[1].ev === 1 && wire[2].ev === 1 && firstOk.k === 'ss', JSON.stringify(wire.slice(0, 4)));
    // session end carries the counters
    await p2.evaluate(() => dispatchEvent(new Event('pagehide'))); await sleep(500);
    const se = ((await (await fetch(BASE + '/api/log/raw?sid=' + sid + '&k=se&n=10', H)).json()).ev || [])[0] || {};
    ok('#1602 the session-end event carries the send counters', se.k === 'se' && se.srv === 2 && se.abt === 1 && se.ok > 0 && 'bcn' in se && 'shd' in se && typeof se.fail === 'number', JSON.stringify(se));
    // screenshots: own request, one at a time, after their event landed; one that fails twice is dropped and counted
    MODE.slow = 0; const w0 = WIRE.length;
    const r2 = await p2.evaluate(async () => { const O = window.OREN, S = window.SHOTS, J = 'data:image/jpeg;base64,' + btoa('x'.repeat(900)); O.track('help', { h: 'tip' }); const i1 = O.evBuf().pop().i; O.track('help', { h: 'tip2' }); const i2 = O.evBuf().pop().i;
      S.back([{ i: i1, d: J }, { i: i2, d: J }]); return { i1, i2 }; });
    MODE.shfail = 2; await p2.evaluate(() => window.OREN.evFlush('tick')); await sleep(900); await p2.evaluate(() => window.OREN.evFlush('tick')); await sleep(900); await p2.evaluate(() => window.OREN.evFlush('tick')); await sleep(900);
    const ws = WIRE.slice(w0), st2 = await p2.evaluate(() => window.OREN.evlog().st);
    ok('#1602 events never carry screenshots: a request has events or one screenshot, never both', ws.every(w => !(w.ev && w.sh)) && ws.every(w => w.sh <= 1) && ws.some(w => w.sh === 1), JSON.stringify(ws));
    ok('#1602 the screenshots come after the events they belong to, one per request; one that fails twice is dropped and counted', ws.findIndex(w => w.ev) < ws.findIndex(w => w.sh) && st2.shd === 1 && st2.shs === 1, JSON.stringify({ ws, st2, r2 }));
    await c2.close(); }
  // #1602 the page-hide batch is a beacon that fits 64 KB and stays on the device; a reload delivers the stored events (the beacon's copies are not doubled) and the new page's first batch
  { MODE.skip = null; const c3 = await b.newContext(L.VIEWPORT); await c3.addInitScript(() => { window.__fast = true; window.__famGap = 0; window.TAL_noHome = true; window.__ssWait = 100; window.__logGap = 0; });
    const p3 = await c3.newPage(); await p3.goto(BASE + '/'); await p3.waitForFunction(() => window.OREN && window.OREN.family && window.OREN.evlog().ss === 1, null, { timeout: 20000 });
    const sid3 = await p3.evaluate(() => window.OREN.evlog().sid);
    await p3.evaluate(() => { for (let k = 0; k < 150; k++) window.OREN.track('tap', { s: 'x', tg: '#h' + k + 'x'.repeat(100) }); });
    const w1 = WIRE.length; MODE.fail = 0;
    await p3.evaluate(() => { window.__bc = []; window.__bcb = []; const o = navigator.sendBeacon.bind(navigator); navigator.sendBeacon = (u, d) => { window.__bc.push(d.size); window.__bcb.push([d, Date.now()]); return o(u, d); }; dispatchEvent(new Event('pagehide')); }); await sleep(700);
    const bc = await p3.evaluate(() => window.__bc), kept = await p3.evaluate(() => window.OREN.evlog().kept);
    ok('#1602 the page-hide beacon fits the 64 KB limit and its events stay on the device', bc.length === 1 && bc[0] < 64000 && kept >= 150, JSON.stringify({ bc, kept }));
    { const bs = await p3.evaluate(async () => Promise.all(window.__bcb.map(async ([d, at]) => ({ sent: JSON.parse(await d.text()).sent, at }))));
      ok('#6235 the page-hide beacon carries the device send time', bs.length === 1 && Math.abs(bs[0].sent - bs[0].at) < 5000, JSON.stringify(bs)); }
    const got1 = ((await (await fetch(BASE + '/api/log/raw?sid=' + sid3 + '&n=5000', H)).json()).ev || []).filter(e => e.k === 'tap').length;
    // reload the same page (same storage): the stored events are sent again (dup:1) and the server keeps one copy; the new page's session start lands
    await p3.reload(); await p3.waitForFunction(() => window.OREN && window.OREN.family && window.OREN.evlog().ss === 1, null, { timeout: 20000 });
    await p3.waitForFunction(() => window.OREN.evlog().kept === 0 || window.OREN.evlog().buf < 5, null, { timeout: 8000 }); await sleep(800);
    const sid4 = await p3.evaluate(() => window.OREN.evlog().sid);
    const old = ((await (await fetch(BASE + '/api/log/raw?sid=' + sid3 + '&n=5000', H)).json()).ev || []), nw = ((await (await fetch(BASE + '/api/log/raw?sid=' + sid4 + '&n=5000', H)).json()).ev || []);
    const tapsOld = old.filter(e => e.k === 'tap'), uniq = new Set(old.map(e => e.i));
    ok('#1602 a reload delivers the stored events once (the beacon copies are not doubled) and the new page\'s own first batch', got1 > 0 && tapsOld.length === 150 && uniq.size === old.length && nw.some(e => e.k === 'ss'), JSON.stringify({ got1, old: old.length, uniq: uniq.size, taps: tapsOld.length, nw: nw.length, dups: old.map(e => e.i).filter((x, k, a) => a.indexOf(x) !== k).map(x => old.filter(e => e.i === x).map(e => e.k + '/' + (e.osid || 'own'))), wire: WIRE.slice(w1).map(w => [w.ev, w.dup]) }));
    // a desktop browser logs too (this run is a desktop viewport, no touch): its session start says so; a page with no family id counts the missing send
    ok('#1602 a desktop browser logs its session (the start event says desktop) ', nw.some(e => e.k === 'ss' && e.dev === 'desktop'), JSON.stringify(nw.filter(e => e.k === 'ss')));
    const nf = await p3.evaluate(() => { const O = window.OREN; const was = window.__noFamily; return O.evlog().st.nof; });
    ok('#1602 logging does not wait for the family save (a web page uses its fixed family id)', nf === 0, String(nf));
    // a tablet (touch) browser logs its session too, and a page that cannot send at all (no family id, like the Claude artifact) counts the missing send instead of staying silent
    { const c5 = await b.newContext({ viewport: { width: 1024, height: 768 }, hasTouch: true, isMobile: true, userAgent: 'Mozilla/5.0 (Linux; Android 14; SM-X710) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36' }); await c5.addInitScript(() => { window.__fast = true; window.__famGap = 0; window.TAL_noHome = true; });
      const p5 = await c5.newPage(); await p5.goto(BASE + '/'); await p5.waitForFunction(() => window.OREN && window.OREN.family && window.OREN.evlog().ss === 1, null, { timeout: 20000 }); const s5 = await p5.evaluate(() => window.OREN.evlog().sid); await sleep(300);
      const t5 = ((await (await fetch(BASE + '/api/log/raw?sid=' + s5 + '&k=ss', H)).json()).ev || [])[0] || {};
      ok('#1602 a tablet logs its session too (session start lands, device tablet)', t5.k === 'ss' && t5.dev === 'tablet', JSON.stringify(t5));
      ok('#1602 the device field separates a touch computer from a tablet: an Android tablet is not a touch computer (tpc 0)', t5.k === 'ss' && t5.dev === 'tablet' && t5.tpc === 0, JSON.stringify(t5));
      // a touch computer (Windows laptop with a touch screen): touch, but tpc 1
      const c9 = await b.newContext({ viewport: { width: 1366, height: 768 }, screen: { width: 1366, height: 768 }, hasTouch: true, userAgent: 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36' }); await c9.addInitScript(() => { window.__fast = true; window.__famGap = 0; window.TAL_noHome = true; });
      const p9 = await c9.newPage(); await p9.goto(BASE + '/'); await p9.waitForFunction(() => window.OREN && window.OREN.family && window.OREN.evlog().ss === 1, null, { timeout: 20000 }); const s9 = await p9.evaluate(() => window.OREN.evlog().sid); await sleep(300);
      const t9 = ((await (await fetch(BASE + '/api/log/raw?sid=' + s9 + '&k=ss', H)).json()).ev || [])[0] || {};
      ok('#1602 the device field separates a touch computer from a tablet: a touch Windows computer says tpc 1', t9.k === 'ss' && t9.tpc === 1, JSON.stringify(t9));
      ok('#1677 a touch Windows computer is never a tablet or phone (dev desktop) and the start row carries maxTouchPoints, userAgentData.mobile and platform', t9.dev === 'desktop' && t9.mtp >= 1 && 'um' in t9 && typeof t9.plat === 'string', JSON.stringify(t9));
      await c9.close();
      const c6 = await b.newContext(L.VIEWPORT); await c6.addInitScript(() => { window.__fast = true; window.__noFamily = true; window.TAL_noHome = true; window.__ssWait = 100; });
      const p6 = await c6.newPage(); await p6.goto(BASE + '/'); await p6.waitForFunction(() => window.OREN, null, { timeout: 20000 }); await sleep(1200);
      const e6 = await p6.evaluate(() => window.OREN.evlog());
      ok('#1602 a page that cannot send (no family id) counts the missing send, not silent', e6.st.nof === 1 && e6.ss === 0 && e6.buf >= 1, JSON.stringify(e6));
      await c5.close(); await c6.close(); }
    // #1602 the stored state of an affected browser (a full store of old events, the page before never sent): the new page's start and the old events still land, and the failed page's counts go first
    { const c7 = await b.newContext(L.VIEWPORT); await c7.addInitScript(() => { window.__fast = true; window.__famGap = 0; window.TAL_noHome = true; window.__ssWait = 100; window.__logGap = 0;
        if (!localStorage.getItem('seeded')) { localStorage.setItem('seeded', '1'); const T = Date.now(); localStorage.setItem('oren4-ev', JSON.stringify({ sid: 'oldsess001', ev: Array.from({ length: 600 }, (_, k) => ({ i: k + 1, t: T - 9e5 + k, k: 'tap', s: 'x', tg: '#o' + k })) }));
          localStorage.setItem('oren4-evst', JSON.stringify({ sid: 'oldsess001', st: { ok: 0, cli: 0, srv: 0, abt: 7, net: 3, mxb: 99, szb: 99, lst: 0, shs: 0, shd: 2, bcn: 0, nof: 0 } })); } });
      const p7 = await c7.newPage(); await p7.goto(BASE + '/'); await p7.waitForFunction(() => window.OREN && window.OREN.evlog().ss === 1, null, { timeout: 20000 }); const s7 = await p7.evaluate(() => window.OREN.evlog().sid);
      for (let k = 0; k < 20 && (await p7.evaluate(() => window.OREN.evlog().buf)) > 5; k++) { await p7.evaluate(() => window.OREN.evFlush('tick')); await sleep(300); } await sleep(500);
      let n7, o7; for (let k = 0; k < 100; k++) { n7 = ((await (await fetch(BASE + '/api/log/raw?sid=' + s7 + '&n=5000', H)).json()).ev || []); o7 = ((await (await fetch(BASE + '/api/log/raw?sid=oldsess001&n=5000', H)).json()).ev || []);   /* #3666 read what the server holds until the old events have landed (a single read right after a sleep saw 589 of 600 under load) */
        if (o7.filter(e => e.k === 'tap').length >= 590 && n7.concat(o7).some(e => e.k === 'prv')) break; await sleep(200); }
      const prv = n7.concat(o7).find(e => e.k === 'prv') || {}, ss7 = n7.find(e => e.k === 'ss');
      ok('#1602 a full store: the new page\'s session start lands first, the failed page\'s counts with it, and the stored old events arrive', !!ss7 && prv.abt === 7 && prv.net === 3 && prv.shd === 2 && o7.filter(e => e.k === 'tap').length >= 590, JSON.stringify({ prv, ss: !!ss7, old: o7.length }));
      ok('#1602 a non-touch desktop is neither a tablet nor a touch computer (dev desktop, tpc 0)', ss7 && ss7.tpc === 0 && ss7.dev === 'desktop', JSON.stringify(ss7));
      await c7.close(); }
    // #1683 a send that lands but times out (the server is slower than the page's timeout), then its retry: one stored copy, the retry carries dup:1
    { const c10 = await b.newContext(L.VIEWPORT); await c10.addInitScript(() => { window.__fast = true; window.__famGap = 0; window.TAL_noHome = true; window.__ssWait = 100; window.__logGap = 0; window.__logTimeout = 400; });
      const p10 = await c10.newPage(); await p10.goto(BASE + '/'); await p10.waitForFunction(() => window.OREN && window.OREN.family && window.OREN.evlog().ss === 1, null, { timeout: 20000 }); const s10 = await p10.evaluate(() => window.OREN.evlog().sid);
      for (let k = 0; k < 10 && (await p10.evaluate(() => window.OREN.evlog().buf)) > 0; k++) { await p10.evaluate(() => window.OREN.evFlush('sync')); await sleep(300); }
      MODE.slow = 1200; const w10 = WIRE.length; await p10.evaluate(() => { for (let k = 0; k < 3; k++) window.OREN.track('tap', { s: 'x', tg: '#late' + k }); window.OREN.evFlush('sync'); }); await sleep(2200);
      MODE.slow = 0; await p10.evaluate(() => window.OREN.evFlush('sync')); await sleep(900);
      const w = WIRE.slice(w10).filter(x => x.sid === s10 && x.ev), t10 = ((await (await fetch(BASE + '/api/log/raw?sid=' + s10 + '&k=tap&n=5000', H)).json()).ev || []).filter(e => /^#late/.test(e.tg || ''));
      ok('#1683 a send that lands but times out, then its retry (dup:1), gives one stored copy', w.length >= 2 && w[0].dup === 0 && w[w.length - 1].dup === 1 && t10.length === 3, JSON.stringify({ w, n: t10.length }));
      await c10.close();
      // the session-start row still in flight when the page hides: the beacon carries it with dup:1, one copy
      const c11 = await b.newContext(L.VIEWPORT); await c11.addInitScript(() => { window.__fast = true; window.__famGap = 0; window.TAL_noHome = true; window.__ssWait = 100; window.__logGap = 0; });
      MODE.slow = 1000; MODE.chain = 1; const w11 = WIRE.length; const p11 = await c11.newPage(); await p11.goto(BASE + '/'); await p11.waitForFunction(() => window.OREN && window.OREN.evlog().sid, null, { timeout: 20000 }); const s11 = await p11.evaluate(() => window.OREN.evlog().sid);
      for (let k = 0; k < 50 && !WIRE.slice(w11).some(x => x.sid === s11); k++) await sleep(100);
      await p11.evaluate(() => dispatchEvent(new Event('pagehide'))); await sleep(3000); MODE.slow = 0; MODE.chain = 0;
      const ss11 = ((await (await fetch(BASE + '/api/log/raw?sid=' + s11 + '&k=ss&n=5000', H)).json()).ev || []), w11s = WIRE.slice(w11).filter(x => x.sid === s11);
      ok('#1683 a start row in flight plus the page-hide beacon gives one stored copy (the beacon carries dup:1)', ss11.length === 1 && w11s.length >= 2 && w11s.slice(1).some(x => x.dup === 1), JSON.stringify({ n: ss11.length, w: w11s }));
      await c11.close(); }
    // #1602 a copy on another address (the Claude artifact) logs to the family site with an absolute address (the worker answers the preflight)
    { const c8 = await b.newContext(L.VIEWPORT); await c8.addInitScript(() => { window.__fast = true; window.TAL_noHome = true; window.__ssWait = 100; });
      const seen8 = []; await c8.route('https://claude.ai/**', async r => { const x = await fetch(BASE + '/'); await r.fulfill({ status: 200, contentType: 'text/html', body: await x.text() }); });
      await c8.route('https://oren-game.pages.dev/**', async r => { const q = r.request(); seen8.push(q.method() + ' ' + new URL(q.url()).pathname); if (q.method() === 'OPTIONS') { const x = await fetch(BASE + '/api/log', { method: 'OPTIONS' }); const h = {}; x.headers.forEach((v, k) => { h[k] = v; }); return r.fulfill({ status: x.status, headers: h }); }
        const x = await fetch(BASE + new URL(q.url()).pathname, { method: q.method(), body: q.postData() || undefined, headers: { 'content-type': 'application/json' } }); const h = {}; x.headers.forEach((v, k) => { h[k] = v; }); await r.fulfill({ status: x.status, headers: h, body: Buffer.from(await x.arrayBuffer()) }); });
      const p8 = await c8.newPage(); await p8.goto('https://claude.ai/x'); await p8.waitForFunction(() => window.OREN && window.OREN.evlog().ss === 1, null, { timeout: 20000 });
      const o8 = await fetch(BASE + '/api/log', { method: 'OPTIONS' });
      ok('#1602 an artifact copy logs its session start to the family site (absolute address, CORS allowed)', seen8.includes('POST /api/log') && o8.status === 204 && o8.headers.get('access-control-allow-origin') === '*', JSON.stringify(seen8.slice(0, 4)));
      await c8.close(); }
    // #5186 (PR #1611) a file:// copy opened by a person logs to the family site; the same file under automation logs nothing. The person is played by hiding navigator.webdriver (isAuto); every send is answered by the in-test worker
    for (const person of [true, false]) { const cf = await b.newContext(L.VIEWPORT); await cf.addInitScript(person => { window.__fast = true; window.TAL_noHome = true; window.__ssWait = 100; if (person) Object.defineProperty(Navigator.prototype, 'webdriver', { get: () => false, configurable: true }); }, person);
      const seen = []; await cf.route('https://oren-game.pages.dev/**', async r => { const q = r.request(), path = new URL(q.url()).pathname; seen.push(q.method() + ' ' + path);
        const x = await fetch(BASE + path, { method: q.method(), body: q.method() === 'OPTIONS' ? undefined : q.postData() || undefined, headers: { 'content-type': 'application/json' } }); const h = {}; x.headers.forEach((v, k) => { h[k] = v; }); await r.fulfill({ status: x.status, headers: h, body: Buffer.from(await x.arrayBuffer()) }); });
      const pf = await cf.newPage(); await pf.goto(L.URL); await pf.waitForFunction(() => window.OREN && window.OREN.evlog().sid, null, { timeout: 20000 });
      if (person) await pf.waitForFunction(() => window.OREN.evlog().ss === 1, null, { timeout: 20000 }).catch(() => {}); else await sleep(2000);
      const sid = await pf.evaluate(() => window.OREN.evlog().sid), stored = ((await (await fetch(BASE + '/api/log/raw?sid=' + sid + '&k=ss&n=10', H)).json()).ev || []).length;
      if (person) ok('#5186 a file:// copy opened by a person logs its session start to the family site', seen.includes('POST /api/log') && stored === 1, JSON.stringify({ seen: seen.slice(0, 4), stored }));
      else ok('#5186 an automated file:// page sends no play log at all', !seen.length && !stored, JSON.stringify({ seen: seen.slice(0, 4), stored }));
      await cf.close(); }
    await c3.close(); }
  // #1604 every event of an automated page carries bot:1 (so a lost session start cannot unmark it)
  { for (let k = 0; k < 50 && (await p.evaluate(() => window.OREN.evlog().busy)); k++) await sleep(100);   // let the sends of the blocks above settle first (a batch put back under load is not tracked by this page)
    const r = await p.evaluate(() => { const O = window.OREN; O.track('tap', { s: 'x', tg: '#bot' }); const B = O.evBuf(); const x = B.find(e => e.bot !== 1); return { n: B.length, all: !x, ss: B.some(e => e.k === 'ss'), first: x }; });
    ok('#1604 every buffered event of an automated page carries bot:1 (session start or not)', r.n >= 1 && r.all, JSON.stringify(r));
  }
  // #1681 a page open across a deploy notices the new build and reloads at home (never during a mission); every log batch carries its build id
  { MODE.build = 'aaaaaaa'; const c6 = await b.newContext(L.VIEWPORT); await c6.addInitScript(() => { window.__fast = true; window.__famGap = 0; window.__logGap = 0; });
    const p6 = await c6.newPage(); await p6.goto(BASE + '/'); await p6.waitForFunction(() => window.OREN && window.OREN.family && window.__BUILD === 'aaaaaaa' && window.__buildCheck, null, { timeout: 20000 }); await L.noCoach(p6);
    await p6.evaluate(() => { window.__marker1681 = 1; const O = window.__oren4; O.save.story.intro = 1; O.save.frt = 77; O.save.k1681 = 77; window.OREN.persist(); O.playLevel(O.ALLLV[0]); }); await sleep(500);
    const sid6 = await p6.evaluate(() => window.OREN.evlog().sid);
    await p6.evaluate(() => window.OREN.track('tap', { s: 'x', tg: '#b1681' })); await p6.evaluate(() => window.OREN.flush && window.OREN.flush('sync')); await sleep(300);
    MODE.build = 'bbbbbbb'; await p6.evaluate(() => window.__buildCheck()); await sleep(1500);
    ok('#1681 the new build is seen, but a running mission is never interrupted', await p6.evaluate(() => window.__marker1681 === 1 && window.__BUILD === 'aaaaaaa' && !document.getElementById('sPlay').hidden));
    const nav = p6.waitForFunction(() => window.__BUILD === 'bbbbbbb' && window.OREN && window.OREN.family, null, { timeout: 20000 });
    await p6.evaluate(() => { window.__oren4.showMap(); }); await nav;
    const rl = await p6.evaluate(() => ({ m: window.__marker1681, g: window.OREN.save.k1681, b: window.__BUILD })); ok('#1681 back at home the page reloads onto the new build, and the progress is still there', rl.m === undefined && rl.g === 77 && rl.b === 'bbbbbbb', JSON.stringify(rl));
    const seen = WIRE.filter(w => w.sid === sid6); ok('#1681 every log batch of the old page carries its build id', seen.length > 0 && seen.every(w => w.ver === 'aaaaaaa'), JSON.stringify(seen));
    await c6.close(); MODE.build = ''; }
  // #6235 every batch of this whole run (session start, tick, retry, beacon, screenshot alone, a second tab) carried the device send time
  { const no = WIRE.filter(w => !(typeof w.sent === 'number' && w.sent > 0));
    ok('#6235 every log batch carries the device send time', WIRE.length > 30 && WIRE.some(w => w.sh) && WIRE.some(w => w.dup) && !no.length, JSON.stringify({ n: WIRE.length, no: no.slice(0, 3) })); }
  // #1604 the test setup stubs the production log address: a page on an artifact host that posts there lands on the stub (never the network), and the suite would fail at exit
  { const c9 = await b.newContext(L.VIEWPORT); await c9.addInitScript(() => { window.__fast = true; window.TAL_noHome = true; window.__ssWait = 100; }); await c9.route('https://claude.ai/**', async r => { const x = await fetch(BASE + '/'); await r.fulfill({ status: 200, contentType: 'text/html', body: await x.text() }); });
    const p9 = await c9.newPage(); L.prodLogClear(); await p9.goto('https://claude.ai/guard1604');
    await p9.waitForFunction(() => window.OREN && window.OREN.evlog().ss === 1, null, { timeout: 20000 }).catch(() => {});
    ok('#1604 a test page that posts to the production log is caught by the stub (nothing leaves the machine)', L.prodLogHits().some(h => h.startsWith('POST ')), JSON.stringify(L.prodLogHits())); L.prodLogClear(); await c9.close(); }
  // #1073 the missing events (no player-visible change): every new event is one short row of ids and numbers, never text of the player
  { const buf = () => p.evaluate(() => window.OREN.evBuf());
    const of = async k => (await buf()).filter(e => e.k === k);
    const flat = e => Object.values(e).every(v => typeof v === 'number' || (typeof v === 'string' && v.length <= 120));
    // 3 + 4: a tap carries its data-act label (again / continue differ); a tap on a drawing without an id says where it landed
    const t = await p.evaluate(async () => { const O = window.OREN, bx = document.createElement('div'); bx.id = 'x1073'; bx.style.cssText = 'position:fixed;left:0;top:0;width:200px;height:100px;z-index:99999';
      bx.innerHTML = '<button class="bigbtn" data-act="again">a</button><button class="bigbtn" data-act="go">b</button><svg width="100" height="100"><g><path class="reg" d="M0 0H100V100H0Z"/></g></svg>'; document.body.appendChild(bx);
      const n0 = window.__EV.n; bx.querySelector('[data-act=again]').click(); bx.querySelector('[data-act=go]').click();
      const pa = bx.querySelector('path'), r = pa.getBoundingClientRect(); pa.dispatchEvent(new MouseEvent('click', { bubbles: true, clientX: r.left + r.width * 0.25, clientY: r.top + r.height * 0.75 }));
      const ev = O.evBuf().filter(e => e.i > n0).filter(e => e.k === 'tap'); bx.remove(); return ev; });
    ok('#1073 tap names come from data-act: two buttons of one class differ', t.length === 3 && t[0].tg === '@again' && t[1].tg === '@go', JSON.stringify(t));
    ok('#1073 a tap on an svg part without an id logs where it landed (percent of the drawing)', t[2] && t[2].sv === 1 && Math.abs(t[2].px - 25) <= 3 && Math.abs(t[2].py - 75) <= 3, JSON.stringify(t[2]));
    // 5: the result card (stars, gems) and its two buttons; gems earned
    const r1 = await p.evaluate(async () => { const O = window.OREN, T = window.TAL; const n0 = window.__EV.n; let a = 0, b = 0;
      T.result({ title: 'x', stars: 2, gems: 9, back: () => { b++; }, again: () => { a++; } }); const ov = document.querySelector('#ov'); const bs = ov.querySelectorAll('.btnrow button'); bs[0].click();
      T.result({ title: 'x', stars: 3, gems: 0, back: () => { b++; } }); document.querySelector('#ov .btnrow button').click(); await new Promise(r => setTimeout(r, 100));
      O.addGems(4); return { a, b, ev: O.evBuf().filter(e => e.i > n0).filter(e => ['res', 'tap', 'gem'].includes(e.k)) }; });
    const rr = r1.ev.filter(e => e.k === 'res'), tt = r1.ev.filter(e => e.k === 'tap').map(e => e.tg), gg = r1.ev.filter(e => e.k === 'gem');
    ok('#1073 the result card is logged with its stars and gems', rr.length === 2 && rr[0].st === 2 && rr[0].gm === 9 && rr[0].ag === 1 && rr[1].st === 3 && !rr[1].ag, JSON.stringify(rr));
    ok('#1073 result card buttons: "again" and "continue" are different taps', tt.includes('@again') && tt.includes('@next') && r1.a === 1 && r1.b === 1, JSON.stringify(tt));
    ok('#1073 gems earned are logged (amount, total)', gg.length >= 1 && gg[gg.length - 1].n === 4 && gg[gg.length - 1].tot > 0, JSON.stringify(gg));
    // 5: the easy / hard answer and the arcade break offer (accept / decline); 9: an arcade game logs a mission start and an end with its duration
    const z = await p.evaluate(async () => { const O = window.OREN, F = window.FRIEND; const n0 = window.__EV.n; const out = {};
      F.brkOffer(() => {}); document.querySelector('.frbrk .bigbtn.plain').click(); out.no = O.evBuf().filter(e => e.i > n0).filter(e => e.k === 'brk');
      const n1 = window.__EV.n; F.brkOffer(() => {}); document.querySelector('.frbrk .bigbtn:not(.plain)').click(); await new Promise(r => setTimeout(r, 400)); out.yes = O.evBuf().filter(e => e.i > n1).filter(e => ['brk', 'mis'].includes(e.k));
      out.gid = window.__arc.brkId; const n2 = window.__EV.n; window.__arc.finish(); await new Promise(r => setTimeout(r, 300)); out.end = O.evBuf().filter(e => e.i > n2).filter(e => ['mend', 'res'].includes(e.k)); document.querySelector('#ov').hidden = true;
      const n3 = window.__EV.n; const card = document.createElement('div'); document.querySelector('#ov').hidden = false; document.querySelector('#ov').appendChild(card); O.save.ez = { n: 2 }; F.ezAsk(card, 'math', 'x'); card.querySelector('.frez button[data-a="h"]').click(); out.ez = O.evBuf().filter(e => e.i > n3).filter(e => e.k === 'ez'); return out; });
    ok('#1073 break offer: decline and accept are logged', z.no.length === 1 && z.no[0].a === 0 && z.yes.some(e => e.k === 'brk' && e.a === 1), JSON.stringify([z.no, z.yes]));
    ok('#1073 an arcade game logs its own mission start (not the previous mission)', z.yes.some(e => e.k === 'mis' && e.m === 'arc-' + z.gid), JSON.stringify(z.yes));
    ok('#1073 an arcade game end has a duration, the stars and the mission', z.end.some(e => e.k === 'mend' && e.m === 'arc-' + z.gid && e.dur >= 0 && e.st >= 0), JSON.stringify(z.end));
    ok('#1073 the easy / hard answer is logged (mission and answer only)', z.ez.length === 1 && z.ez[0].a === 'h' && z.ez[0].m === 'math', JSON.stringify(z.ez));
    // 2 + 11: session end says why; a page that ended without a page-hide leaves a 'lost' row at the next load
    const se = await p.evaluate(() => { const O = window.OREN, n0 = window.__EV.n; dispatchEvent(new Event('pagehide')); const a = O.evBuf().filter(e => e.i > n0).filter(e => e.k === 'se');
      const ev = new Event('pagehide'); ev.persisted = true; dispatchEvent(ev); return { a, b: O.evBuf().filter(e => e.i > n0).filter(e => e.k === 'se').pop() }; });
    ok('#1073 the session end carries a reason (close, or bfcache when the page is kept)', se.a.length === 1 && se.a[0].why === 'close' && se.b.why === 'bfcache', JSON.stringify(se));
    const c10 = await b.newContext(L.VIEWPORT); await c10.addInitScript(() => { window.__fast = true; window.__famGap = 0; window.TAL_noHome = true; if (!localStorage.getItem('oren4-evlive')) localStorage.setItem('oren4-evlive', JSON.stringify({ sid: 'oldsess01', t: Date.now() - 90000, n: 40, m: 'add-0' })); });
    await c10.route('**/api/log', r => r.abort()); const p10 = await c10.newPage(); await p10.goto(BASE + '/'); await p10.waitForFunction(() => window.OREN && window.OREN.family, null, { timeout: 20000 }); await sleep(300);
    const lost = await p10.evaluate(() => window.OREN.evBuf().filter(e => e.k === 'lost' || e.k === 'ss'));
    ok('#1073 a page that ended with no page-hide is logged at the next load (its session, last mission, seconds since its last sign of life)', lost.some(e => e.k === 'lost' && e.psid === 'oldsess01' && e.n === 40 && e.lm === 'add-0' && e.ago >= 89 && e.ago <= 120), JSON.stringify(lost.map(e => ({ k: e.k, psid: e.psid, ago: e.ago }))));
    ok('#1073 the session start carries an anonymous device id and the build', lost.some(e => e.k === 'ss' && typeof e.did === 'string' && e.did.length >= 6 && e.ver), JSON.stringify(lost.filter(e => e.k === 'ss')));
    await c10.close();
    // review of #1923: a normal close (pagehide, then the sends it starts) must NOT leave a 'lost' row at the next load; a bfcache restore lives on
    const c11 = await b.newContext(L.VIEWPORT); await c11.addInitScript(() => { window.__fast = true; window.__famGap = 0; window.TAL_noHome = true; });
    await c11.route('**/api/log', r => r.abort()); const p11 = await c11.newPage(); await p11.goto(BASE + '/'); await p11.waitForFunction(() => window.OREN && window.OREN.family, null, { timeout: 20000 }); await sleep(300);
    const sid11 = await p11.evaluate(async () => { dispatchEvent(new Event('pagehide')); await new Promise(r => setTimeout(r, 300)); return window.__EV.sid; });
    const live11 = await p11.evaluate(() => JSON.parse(localStorage.getItem('oren4-evlive') || 'null'));
    ok('#1073 after a normal page hide (and the send it starts) the heartbeat keeps its end flag', live11 && live11.sid === sid11 && live11.end === 1, JSON.stringify(live11));
    const bf11 = await p11.evaluate(() => { const e = new Event('pageshow'); e.persisted = true; dispatchEvent(e); const a = JSON.parse(localStorage.getItem('oren4-evlive') || 'null'); dispatchEvent(new Event('pagehide')); return a; });
    ok('#1073 a page restored from bfcache clears the end flag (it lives on)', bf11 && bf11.sid === sid11 && !bf11.end && bf11.t > 0, JSON.stringify(bf11));
    await p11.goto('about:blank'); const p11b = await c11.newPage(); await p11.close(); await p11b.goto(BASE + '/'); await p11b.waitForFunction(() => window.OREN && window.OREN.family, null, { timeout: 20000 }); await sleep(300);
    const lost11 = await p11b.evaluate(() => window.OREN.evBuf().filter(e => e.k === 'lost'));
    ok('#1073 a normally closed page leaves no lost row at the next load', !lost11.some(e => e.psid === String(sid11).slice(0, 16)), JSON.stringify(lost11));
    await c11.close();
    // 10: resize and orientation
    const rs = await p.evaluate(async () => { const O = window.OREN, n0 = window.__EV.n; window.dispatchEvent(new Event('resize')); window.dispatchEvent(new Event('resize')); window.dispatchEvent(new Event('orientationchange')); await new Promise(r => setTimeout(r, 900)); return O.evBuf().filter(e => e.i > n0).filter(e => e.k === 'rsz'); });
    ok('#1073 resize / orientation changes are logged once (debounced) with the new size', rs.length === 1 && rs[0].vw > 0 && rs[0].vh > 0, JSON.stringify(rs));
    // 8 (task time): pause is logged and a pause does not count in the answer time
    const pz = await p.evaluate(async () => { const O = window.OREN, n0 = window.__EV.n; O.evQ('pz1073', { m: 'x' }); await new Promise(r => setTimeout(r, 200)); O.pauseOn(); await new Promise(r => setTimeout(r, 700)); O.pauseOff(); await new Promise(r => setTimeout(r, 200)); O.evAns(1, { m: 'x' });
      const ev = O.evBuf().filter(e => e.i > n0); return { pz: ev.filter(e => e.k === 'pz'), ans: ev.filter(e => e.k === 'ans').pop(), n0, sid: O.evlog().sid }; });
    /* #3666 a send between the two rows moves them out of the buffer (a loaded run saw [] or only the off row): the rows that left are read back from the server, joined by their index */
    for (let k = 0; k < 50 && new Set(pz.pz.map(e => e.i)).size < 2; k++) { await p.evaluate(() => window.OREN.evFlush('tick')); await sleep(200);
      const sv = ((await (await fetch(BASE + '/api/log/raw?k=pz&sid=' + pz.sid + '&n=5000', H)).json()).ev || []).filter(e => e.i > pz.n0);
      const ids = new Set(pz.pz.map(e => e.i)); for (const e of sv) if (!ids.has(e.i)) pz.pz.push(e); }
    pz.pz.sort((x, y) => x.i - y.i);
    ok('#1073 pause on / off are logged (the off row has the paused ms)', pz.pz.length === 2 && pz.pz[0].on === 1 && pz.pz[1].on === 0 && pz.pz[1].ms >= 650, JSON.stringify(pz.pz));
    ok('#1073 the answer time leaves the paused time out (real task time) and says how much was paused', pz.ans && pz.ans.ms >= 350 && pz.ans.ms < 700 && pz.ans.pz >= 650, JSON.stringify(pz.ans));
    // 6 + save sync: every pull / upload leaves one short row (ok / not found / failed + status); a failure while the page is hidden is marked page-close
    const fs = await p.evaluate(async () => { const O = window.OREN, n0 = window.__EV.n; await O.famPull(); O.save.frt = (O.save.frt | 0) + 1; await O.famNow(); return O.evBuf().filter(e => e.i > n0).filter(e => e.k === 'fs'); });
    ok('#1073 save sync: a pull and an upload each log their result', fs.some(e => e.op === 'pull' && e.r === 'ok') && fs.some(e => e.op === 'up' && e.r === 'ok'), JSON.stringify(fs));
    FAIL = true;   // the log server refuses, so the rows stay in the buffer to be read
    await p.route('**/api/save/**', r => r.abort()); await p.route('**/api/save', r => r.abort());
    const fh = await p.evaluate(async () => { const O = window.OREN, n0 = window.__EV.n; Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => 'hidden' }); O.save.frt = (O.save.frt | 0) + 1;
      try { await O.famNow(); } catch (e) {} await new Promise(r => setTimeout(r, 300)); delete document.visibilityState; return O.evBuf().filter(e => e.i > n0).filter(e => e.k === 'fs' || e.k === 'sync'); });
    await p.unroute('**/api/save/**'); await p.unroute('**/api/save');
    FAIL = false;
    ok('#1073 a sync failure while the page is hidden is marked page-close (pc:1), not a real outage', fh.some(e => e.k === 'fs' && e.r === 'fail' && e.pc === 1) && fh.filter(e => e.k === 'sync').every(e => e.pc === 1), JSON.stringify(fh));
    ok('#1073 no new event holds text of the player (numbers and short ids only)', (await buf()).filter(e => ['res', 'gem', 'brk', 'ez', 'mend', 'lost', 'rsz', 'pz', 'fs'].includes(e.k)).every(flat));
  }
  // #1927 four more events, numbers and ids only: limset (the daily limit changed), tuend (time-up screen closed), quiet (30 s+ without input, no open question), famretry (family read retry + outcome)
  { const r = await p.evaluate(async () => { const O = window.OREN, T = window.TAL, sl = ms => new Promise(r => setTimeout(r, ms));
      const lg = [], orig = O.track; O.track = (k, d, f) => { lg.push([k, d]); return orig(k, d, f); };
      T.parentPanel('time'); await sl(300); document.querySelectorAll('#sPar details').forEach(d => { d.open = true; }); await sl(50);
      const chip = t => [...document.querySelectorAll('#sPar .pchip')].find(x => x.textContent === t);
      chip('45').click(); await sl(200); T.parentPanel('time'); await sl(300); document.querySelectorAll('#sPar details').forEach(d => { d.open = true; });
      const big = [...document.querySelectorAll('#sPar .bigbtn')].find(x => /יש לו עוד/.test(x.textContent)); big.click(); await sl(200);
      T.parentPanel('time'); await sl(300); document.querySelectorAll('#sPar details').forEach(d => { d.open = true; }); chip('ללא הגבלה').click(); await sl(200);
      O.track = orig; return lg.filter(x => x[0] === 'limset').map(x => [x[1].w, x[1].min, Object.keys(x[1]).filter(k => k !== 'w' && k !== 'min').join()]); });
    ok('#1927 limit changed -> one limset each (daily 45 / grant 5 / none), numbers only', JSON.stringify(r.map(x => x.slice(0, 2))) === JSON.stringify([['daily', 45], ['grant', 5], ['none', 0]]) && r.every(x => !x[2]), JSON.stringify(r)); }
  { const r = await p.evaluate(async () => { const O = window.OREN, T = window.TAL, sl = ms => new Promise(r => setTimeout(r, ms));
      const lg = [], orig = O.track; O.track = (k, d, f) => { lg.push([k, d]); return orig(k, d, f); };
      O.showMap(); await sl(200); const st = T.S().set; st.lim = Object.assign(st.lim || {}, { bed: 1, bedOff: null }); document.querySelectorAll('.tlock').forEach(e => e.remove());
      T.limCheck(); await sl(300); const shown = !!document.querySelector('.tlock:not(.tyay)');
      st.lim.bed = 0; T.limCheck(); await sl(200); O.track = orig;
      return { shown, ev: lg.filter(x => x[0] === 'tuend').map(x => [x[1].kind, x[1].why, typeof x[1].ms]) }; });
    ok('#1927 time-up screen closed -> one tuend with its kind, how it closed and how long it was up', r.shown && JSON.stringify(r.ev) === JSON.stringify([['bed', 'sync', 'number']]), JSON.stringify(r)); }
  // #4025 (PR #1943 notes): the parent path logs why:'parent'; a lock that ends by itself (new day) logs 'auto'; the bedtime and stop-when-done toggles log limset
  { const shown = await p.evaluate(async () => { const O = window.OREN, T = window.TAL, sl = ms => new Promise(r => setTimeout(r, ms));
      window.__tl = []; const orig = O.track; window.__tlOrig = orig; O.track = (k, d, f) => { window.__tl.push([k, d]); return orig(k, d, f); };
      O.showMap(); await sl(200); T.S().set.lim = { bed: 1, bedOff: null }; document.querySelectorAll('.tlock').forEach(e => e.remove());
      T.limCheck(); await sl(300); return !!document.querySelector('.tlock:not(.tyay)'); });
    await p.click('.tlock .tpb'); await sleep(300);
    if (await p.locator('#pw1').count()) { await p.fill('#pw1', 'sod1234'); if (await p.locator('#pw2').count()) await p.fill('#pw2', 'sod1234'); await p.keyboard.press('Enter'); await sleep(400); }
    const gv = await p.locator('#ov .bigbtn.sm').count(); if (gv) await p.locator('#ov .bigbtn.sm').first().click(); await sleep(400);
    const r = await p.evaluate(() => { const O = window.OREN; O.track = window.__tlOrig; document.querySelectorAll('.tlock,.tyay').forEach(e => e.remove()); window.TAL.S().set.lim = {};
      return window.__tl.filter(x => x[0] === 'tuend').map(x => [x[1].kind, x[1].why, typeof x[1].ms]); });
    ok('#4025 the parent gives time on the lock -> one tuend why:parent', shown && gv > 0 && JSON.stringify(r) === JSON.stringify([['bed', 'parent', 'number']]), JSON.stringify({ shown, gv, r })); }
  { const r = await p.evaluate(async () => { const O = window.OREN, T = window.TAL, sl = ms => new Promise(r => setTimeout(r, ms));
      const lg = [], orig = O.track; O.track = (k, d, f) => { lg.push([k, d]); return orig(k, d, f); };
      O.showMap(); await sl(200); const st = T.S(); st.set.lim = { daily: 5, nofin: 1 }; st.time[O.today()] = 10 * 60; document.querySelectorAll('.tlock').forEach(e => e.remove());
      T.limCheck(); await sl(300); const shown = !!document.querySelector('.tlock:not(.tyay)');
      st.time[O.today()] = 0; T.limCheck(); await sl(200); O.track = orig; document.querySelectorAll('.tlock,.tyay').forEach(e => e.remove()); st.set.lim = {};
      return { shown, ev: lg.filter(x => x[0] === 'tuend').map(x => [x[1].kind, x[1].why]) }; });
    ok('#4025 the lock ends by itself (the day starts again, limit unchanged) -> tuend why:auto, not sync', r.shown && JSON.stringify(r.ev) === JSON.stringify([['time', 'auto']]), JSON.stringify(r)); }
  { const r = await p.evaluate(async () => { const O = window.OREN, T = window.TAL, sl = ms => new Promise(r => setTimeout(r, ms));
      const lg = [], orig = O.track; O.track = (k, d, f) => { lg.push([k, d]); return orig(k, d, f); };
      T.S().set.lim = {}; T.parentPanel('time'); await sl(300); document.querySelectorAll('#sPar details').forEach(d => { d.open = true; }); await sl(50);
      const chip = t => [...document.querySelectorAll('#sPar .pchip')].find(x => x.textContent === t);
      chip('20:00').click(); await sl(200); T.parentPanel('time'); await sl(300); document.querySelectorAll('#sPar details').forEach(d => { d.open = true; });
      chip('לעצור אותו כשסיים את משימות היום').click(); await sl(200); T.parentPanel('time'); await sl(300); document.querySelectorAll('#sPar details').forEach(d => { d.open = true; });
      chip('לעצור אותו כשסיים את משימות היום').click(); await sl(200); O.track = orig; T.S().set.lim = {};
      return lg.filter(x => x[0] === 'limset').map(x => [x[1].w, x[1].min, Object.keys(x[1]).filter(k => k !== 'w' && k !== 'min').join()]); });
    ok('#4025 bedtime and stop-when-done toggles -> one limset each (bed 20 / stopdone 1 / stopdone 0), numbers only', JSON.stringify(r.map(x => x.slice(0, 2))) === JSON.stringify([['bed', 20], ['stopdone', 1], ['stopdone', 0]]) && r.every(x => !x[2]), JSON.stringify(r)); }
  { const r = await p.evaluate(() => { const O = window.OREN, E = window.__EV; O.showMap(); E.qOpen = 0; const n0 = E.n; const qs = (n, k) => O.evBuf().filter(e => e.i > n && e.k === k);
      E.act = Date.now() - 45000; document.dispatchEvent(new Event('pointerdown', { bubbles: true })); document.body.click();
      const long = qs(n0, 'quiet').map(e => [e.s, Math.round(e.ms / 1000)]), idleOld = qs(n0, 'idle').length;
      const n1 = E.n; E.act = Date.now() - 5000; document.body.click(); const short = qs(n1, 'quiet').length;
      const n2 = E.n; E.s = 'sPlay'; E.act = Date.now() - 45000; document.body.click(); const play = qs(n2, 'quiet').length;
      // a question is open on sTal: a 45 s wait is the unanswered-question case (shots.js 'idle'), no 'quiet'
      const n3 = E.n; E.s = 'sTal'; E.qOpen = 1; E.qS = 'sTal'; E.act = Date.now() - 45000; document.body.click(); const qopen = qs(n3, 'quiet').length + qs(n3, 'idle').length;
      // typing keeps the quiet clock alive: keys for a while, then a click after 20 s more is not a 30 s gap
      const n4 = E.n; E.qOpen = 0; E.act = Date.now() - 45000; document.dispatchEvent(new KeyboardEvent('keydown', { key: 'a', bubbles: true })); const typed = qs(n4, 'quiet').length; E.act = Date.now() - 20000; document.body.click(); const afterKeys = qs(n4, 'quiet').length;
      // the question is answered right: quiet counts again
      E.qOpen = 1; E.qS = 'sTal'; O.evAns(1, {}); const n5 = E.n; E.act = Date.now() - 45000; document.body.click(); const answered = qs(n5, 'quiet').length;
      return { long, idleOld, short, play, qopen, typed, afterKeys, answered }; });
    ok('#1927 a 45 s quiet stretch -> one quiet (own key, never idle; screen, seconds); short, sPlay, an open question (sTal) -> none; a key ends the stretch like a tap; after the answer it counts again',
      r.long.length === 1 && r.long[0][1] >= 44 && r.long[0][1] <= 50 && r.idleOld === 0 && r.short === 0 && r.play === 0 && r.qopen === 0 && r.typed === 1 && r.afterKeys === 1 && r.answered === 1, JSON.stringify(r)); }
  { const c4 = await b.newContext(L.VIEWPORT); await c4.addInitScript(() => { window.__fast = true; window.__famGap = 0; window.TAL_noHome = true; window.__famRetry = 50; });
    const p4 = await c4.newPage(); let down = true; await p4.route('**/api/save/**', r => down ? r.fulfill({ status: 500, body: '{}' }) : r.continue());
    await p4.goto(BASE + '/'); await p4.waitForFunction(() => window.OREN && window.__EV, null, { timeout: 20000 });
    await p4.waitForFunction(() => window.OREN.evBuf().filter(e => e.k === 'famretry').length >= 2, null, { timeout: 15000 }).catch(() => {});
    down = false; await p4.waitForFunction(() => window.OREN.evBuf().some(e => e.k === 'famretry' && e.ok === 1), null, { timeout: 15000 }).catch(() => {});
    const fr = await p4.evaluate(() => window.OREN.evBuf().filter(e => e.k === 'famretry').map(e => [e.n, e.ok, e.st | 0, Object.keys(e).filter(k => !['s', 'm', 'i', 't', 'k', 'n', 'ok', 'st', 'wait', 'bot', 'gv'].includes(k)).join()]));
    ok('#1927 family read fails then works -> famretry per retry (n, ok:0 + status), then one with ok:1; numbers only', fr.length >= 3 && fr.slice(0, -1).every((x, i) => x[0] === i + 1 && x[1] === 0) && fr[fr.length - 1][1] === 1 && fr.every(x => !x[3]), JSON.stringify(fr));
    await c4.close(); }
  // #2306 observability: how play started, attempt ids, one sync outcome per attempt, first input, dead taps, coaching, game version
  { const c5 = await b.newContext(L.VIEWPORT); await c5.addInitScript(() => { window.__fast = true; window.__noFamily = true; window.TAL_noHome = true; });
    const p5 = await c5.newPage(); await p5.goto(BASE + '/'); await p5.waitForFunction(() => window.OREN && window.__EV && window.OREN.evMission, null, { timeout: 20000 }); await L.noCoach(p5);
    const r = await p5.evaluate(async () => { const O = window.OREN, E = window.__EV, out = {}; const n0 = E.n, ev = () => O.evBuf().filter(e => e.i > n0);
      // plan: no tap before it; child: a tap just before; replay: the mission already has stars
      O.evMission('t2306-a'); const btn = document.createElement('button'); btn.id = 't2306b'; document.body.appendChild(btn); btn.click(); O.evMission('t2306-b');
      O.save.tl = O.save.tl || {}; O.save.tl['t2306-c'] = { s: 2 }; O.evMission('t2306-c');
      out.mis = ev().filter(e => e.k === 'mis').map(e => [e.m, e.how, !!e.att]);
      // end + duplicate end of one attempt: stored once
      const att = E.att; O.track('mdone', { st: 3 }); O.track('mdone', { st: 3 }); out.done = ev().filter(e => e.k === 'mdone' && e.att === att).length;
      // first input after a question opens, once per question
      O.evQ && O.evQ('k2306'); btn.click(); btn.click(); out.fi = ev().filter(e => e.k === 'fi').map(e => [typeof e.ms, !!e.att]);
      // dead tap (nothing there) and a wrong tap (too soon after a question opened)
      const n1 = E.n; document.body.click(); out.dead = O.evBuf().filter(e => e.i > n1 && e.k === 'tap').map(e => e.dead | 0);
      // coaching prompt: one line when shown, timestamps only
      O.evCoach && O.evCoach('hint'); out.coach = ev().filter(e => e.k === 'coach').map(e => [e.what, typeof e.t]);
      // sync outcome: one per attempt, never twice for the same attempt
      O.evSyncOut && (O.evSyncOut('save', 1, 0, 500), O.evSyncOut('save', 1, 0, 500), O.evSyncOut('save', 2, 1)); out.sout = ev().filter(e => e.k === 'sout').map(e => [e.sa, e.out, e.n]);
      // the game version on every event
      out.noGv = ev().filter(e => !e.gv).map(e => e.k); out.gvOk = ev().every(e => e.gv === window.__BUILD);
      return out; });
    ok('#2306 how play started: plan / child / replay', JSON.stringify(r.mis) === JSON.stringify([['t2306-a', 'plan', true], ['t2306-b', 'child', true], ['t2306-c', 'replay', true]]), JSON.stringify(r.mis));
    ok('#2306 a duplicate result of one attempt is stored once', r.done === 1, String(r.done));
    ok('#2306 first input logged once per question, ms only', JSON.stringify(r.fi) === JSON.stringify([['number', true]]), JSON.stringify(r.fi));
    // #2306 review: real taps on a drawing, on a tile whose handler is set in code, and on a real answer key are NOT dead
    await p5.evaluate(() => { const O = window.OREN; O.evMission('t2306-live'); const sv = document.createElementNS('http://www.w3.org/2000/svg', 'svg'); sv.id = 't2306sv'; sv.setAttribute('width', '60'); sv.setAttribute('height', '60'); sv.style.cssText = 'position:fixed;left:10px;top:10px;z-index:99999'; sv.innerHTML = '<circle cx="30" cy="30" r="25" fill="red"/>'; document.body.appendChild(sv);
      const tl = document.createElement('div'); tl.id = 't2306tile'; tl.textContent = 'x'; tl.style.cssText = 'position:fixed;left:100px;top:10px;width:60px;height:60px;z-index:99999;cursor:pointer;background:#ccc'; tl.addEventListener('click', () => {}); document.body.appendChild(tl); window.__n2306 = window.__EV.n; });
    await p5.mouse.click(40, 40); await p5.mouse.click(130, 40);
    const live = await p5.evaluate(() => window.OREN.evBuf().filter(e => e.i > window.__n2306 && e.k === 'tap').map(e => [e.tg, e.dead | 0]));
    ok('#2306 a tap on a drawing and on a code-handled tile is not dead', live.length === 2 && live.every(x => !x[1]), JSON.stringify(live));
    ok('#2306 a tap on nothing is flagged dead', JSON.stringify(r.dead) === '[1]', JSON.stringify(r.dead));
    ok('#2306 coaching prompt logged when shown', JSON.stringify(r.coach) === JSON.stringify([['hint', 'number']]), JSON.stringify(r.coach));
    ok('#2306 one sync outcome per attempt (fail, then ok)', JSON.stringify(r.sout) === JSON.stringify([['save1', 'fail', 1], ['save2', 'ok', 2]]), JSON.stringify(r.sout));
    ok('#2306 every event carries the game version', r.gvOk && !r.noGv.length, r.noGv.join());
    // rule on every screen (#745): walk the screens, list those whose events miss the version or whose taps are not flagged
    const ids = await p5.evaluate(() => Object.keys(window.TAL.ACT)); const sk = [];
    const w = await W.walkScreens(ids.concat(['home']), async id => { await p5.evaluate(() => { document.querySelector('#ov').hidden = true; window.TAL.openHub(); });
        await p5.evaluate(id => { if (id === 'home') return window.OREN.showMap(); const T = window.TAL; T.ACT[id].run(() => T.openHub()); }, id); await sleep(60); },
      async id => { // every event of the screen carries the version; a real tap on its first visible button (not back/home) is never flagged dead
        const bad = await p5.evaluate(() => window.OREN.evBuf().filter(e => !e.gv).length); if (bad) return bad + ' events without game version';
        const r = await p5.evaluate(() => { const bt = [...document.querySelectorAll('button')].find(e => !/^btn(Back|Home)$/.test(e.id) && e.offsetParent !== null && !e.disabled && getComputedStyle(e).visibility !== 'hidden' && e.getBoundingClientRect().width > 0);
          if (!bt) return null; const n = window.__EV.n; const q = bt.getBoundingClientRect(); const x = q.x + q.width / 2, y = q.y + q.height / 2; const top = document.elementFromPoint(x, y); if (!top) return null; top.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true }));
          const t = window.OREN.evBuf().filter(e => e.i > n && e.k === 'tap'); return t.length ? (t[0].dead ? 'dead' : 'live') : null; });
        return r === 'dead' ? 'a tap on its button is flagged dead' : true; });
    res.push(W.walkLine('#2306 every screen: events carry the version, taps on its button are not dead', w));
    await c5.close(); }
  // #3388 pointer kind on every tap; one parent switch marks an adult try-out; the mark changes only the log
  { const r = await p.evaluate(async () => { const O = window.OREN, out = {}; const b = document.createElement('button'); b.id = 't3388b'; b.textContent = 'x'; b.style.cssText = 'position:fixed;left:5px;top:5px;z-index:99999'; document.body.appendChild(b);
      const tapAs = t => { const n = O.evBuf().length; b.dispatchEvent(new PointerEvent('click', { bubbles: true, pointerType: t })); return O.evBuf().slice(n).filter(e => e.k === 'tap').map(e => e.pt); };
      out.pt = [tapAs('touch'), tapAs('mouse'), tapAs('pen'), tapAs('')]; b.remove();
      out.noAd = O.evBuf().filter(e => e.ad).length;
      window.TAL.parentPanel('more'); await new Promise(r => setTimeout(r, 300)); const s0 = JSON.stringify(O.save); // #2293 flaky: read AFTER the panel settled, a timer saved during the 300 ms wait made it differ under load
      const sw = document.querySelector('#parAdult'); out.sw = !!sw && sw.offsetParent !== null; out.swTx = sw ? sw.textContent : '';
      if (sw) sw.click(); const n = O.evBuf().length; O.track('tap', { s: 'x', tg: '#a' }); out.on = O.evBuf().slice(n).map(e => e.ad); out.ss = sessionStorage.getItem('oren4-adult');
      const sw2 = document.querySelector('#parAdult'); if (sw2) sw2.click(); const n2 = O.evBuf().length; O.track('tap', { s: 'x', tg: '#b' }); out.off = O.evBuf().slice(n2).map(e => e.ad);
      out.same = JSON.stringify(O.save) === s0; return out; });
    ok('#3388 a tap carries its pointer kind (touch, mouse, pen; keyboard click none)', JSON.stringify(r.pt) === '[["touch"],["mouse"],["pen"],[null]]' || JSON.stringify(r.pt) === '[["touch"],["mouse"],["pen"],[]]' || (r.pt[3].length === 1 && r.pt[3][0] == null), JSON.stringify(r.pt));
    ok('#3388 no mark while the switch is off', r.noAd === 0, String(r.noAd));
    ok('#3388 the parent area has one switch, in Hebrew', r.sw && /[\u05d0-\u05ea]/.test(r.swTx), r.swTx);
    ok('#3388 switch on: events carry ad:1 and the mark lives in the tab (sessionStorage)', JSON.stringify(r.on) === '[1]' && r.ss === '1', JSON.stringify([r.on, r.ss]));
    ok('#3388 switch off: no mark', JSON.stringify(r.off) === '[null]', JSON.stringify(r.off));
    ok('#3388 the mark changes only the log, the saved progress is the same', r.same);
    const cA = await b.newContext(L.VIEWPORT); await cA.addInitScript(() => { window.__fast = true; window.__noFamily = true; window.TAL_noHome = true; window.__ssWait = 100; try { sessionStorage.setItem('oren4-adult', '1'); } catch (e) {} });
    const pA = await cA.newPage(); await pA.goto(BASE + '/'); await pA.waitForFunction(() => window.OREN && window.OREN.evBuf().some(e => e.k === 'ss'), null, { timeout: 20000 });
    const ssA = await pA.evaluate(() => window.OREN.evBuf().filter(e => e.k === 'ss').map(e => e.ad)); ok('#3388 the session start carries the adult mark while the switch is on', JSON.stringify(ssA) === '[1]', JSON.stringify(ssA));
    await p.evaluate(() => { const sw = document.querySelector('#parAdult'); if (sw && !window.OREN.adultOn()) sw.click(); }); /* #3895 the switch is ON in p before pB opens */
    const onP = await p.evaluate(() => window.OREN.adultOn());
    const ev4935 = await p.evaluate(() => localStorage.getItem('oren4-ev'));   // #4935 pB plants a fake event in the buffer ctx shares with p: keep the old value, put it back after pB closes
    const pB = await ctx.newPage();
    /* #4923 the event buffer is shared by the tabs (localStorage oren4-ev): the new tab loads the first tab's marked events that were not uploaded yet (a loaded runner uploads later; it was the flaky cause).
       Plant one such event, so this always runs the worst case; the new tab's own events must carry no mark */
    await pB.addInitScript(() => { try { if (!sessionStorage.getItem('t4923')) { sessionStorage.setItem('t4923', '1'); localStorage.setItem('oren4-ev', JSON.stringify({ sid: 'tabA4923', ev: [{ i: 1, t: Date.now(), k: 'tap', s: 'x', ad: 1 }] })); } } catch (e) {} });
    await pB.goto(BASE + '/'); await pB.waitForFunction(() => window.OREN, null, { timeout: 20000 });
    ok('#3895 the switch is on in the first tab', onP === true);
    const offB = await pB.evaluate(() => ({ on: window.OREN.adultOn(), own: window.OREN.evBuf().filter(e => !e.osid && e.ad).length }));   // #4923 events loaded from another tab carry osid (core: the buffer restore) and keep their own mark
    ok('#3388 the switch turns itself off in a new tab (tab closed)', !offB.on && offB.own === 0, JSON.stringify(offB)); await pA.close(); await cA.close(); await pB.close();
    await p.evaluate(v => { if (v == null) localStorage.removeItem('oren4-ev'); else localStorage.setItem('oren4-ev', v); }, ev4935);
    ok('#4935 the planted tabA4923 event does not stay in the shared buffer of ctx after pB closes', await p.evaluate(() => !(localStorage.getItem('oren4-ev') || '').includes('tabA4923'))); }
  // parent play (sandbox) is not logged
  { const st = await p.evaluate(() => { const O = window.OREN; const n = O.evlog().drop; O.parentPlay(true); O.track('tap', { s: 'x', tg: '#d' }); const r = O.evlog().drop === n + 0; O.parentPlay(false); return r; });
    ok('parent sandbox is not logged', st); }
  ok('no page errors except the test ones', errs.every(e => /boom348|rej348/.test(e)), errs.join('; '));
  await b.close(); srv.close();
  L.finish('eventlog', res);
})().catch(e => { console.error(e); process.exit(1); });
