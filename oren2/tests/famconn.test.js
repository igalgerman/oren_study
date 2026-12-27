// #1614 Family devices, the game side, through a fake /api/save that can refuse the family save to a device that is not connected (401):
// a device that never synced does not replace the family's gems or settings; a refused device keeps playing from its own copy without
// retries or a problem record, the kid's screens show nothing new, the parent panel says the device is not connected; sync starts again
// when the page is shown again.
const L = require('./lib');
const http = require('http'), fs = require('fs'), path = require('path'); const { chromium } = require('playwright'); const sleep = ms => new Promise(r => setTimeout(r, ms));
const PUB = path.join(L.ROOT, 'cf', 'public'), FIX = 'a0'.repeat(16), KV = new Map();
let DENY = false, DEVH = '1', gets = 0, puts = 0, logs = 0, FAIL5 = false, puts5 = 0;   // FAIL5 (#2353): the family save answers 500   // the site sends x-fam-dev only with an answer it gives, never with a refusal (as the worker)
const NAMED = [];   // #6257 who each family request says it is
const srv = http.createServer((q, r) => {
  const m = /^\/api\/save\/([a-f0-9]{32})$/.exec(q.url);
  if (m) { if (m[1] === FIX) NAMED.push(q.method + ' ' + (q.headers['x-game-dev'] || '')); const h = { 'content-type': 'application/json' }; if (m[1] === FIX && DEVH && !DENY) h['x-fam-dev'] = DEVH;
    if (q.method === 'GET') { if (m[1] === FIX) gets++; if (DENY && m[1] === FIX) { r.writeHead(401, h); return r.end('{"error":"device"}'); }
      const v = KV.get(m[1]); r.writeHead(v ? 200 : 404, h); return r.end(v || '{}'); }
    if (q.method === 'PUT') { let b = ''; q.on('data', c => b += c); q.on('end', () => { if (m[1] === FIX) puts++; if (FAIL5 && m[1] === FIX) { puts5++; r.writeHead(500, h); return r.end('{"error":"x"}'); } if (DENY && m[1] === FIX) { r.writeHead(401, h); return r.end('{"error":"device"}'); } KV.set(m[1], b); r.writeHead(200, h); r.end('{"ok":true}'); }); return; } }
  if (q.url === '/api/log' && q.method === 'POST') { logs++; q.resume(); r.writeHead(DENY ? 401 : 200, { 'content-type': 'application/json' }); return r.end(DENY ? '{"error":"device"}' : '{"ok":true}'); }
  const f = path.join(PUB, q.url === '/' ? 'index.html' : q.url.split('?')[0].split('#')[0]); if (fs.existsSync(f)) r.end(fs.readFileSync(f)); else { r.writeHead(404); r.end(); }
}).listen(0);
const BASE = () => 'http://localhost:' + srv.address().port;
const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
const show = p => p.evaluate(() => { Object.defineProperty(document, 'visibilityState', { value: 'visible', configurable: true }); document.dispatchEvent(new Event('visibilitychange')); });
(async () => {
  const b = await chromium.launch(); const errs = [];
  // the family copy: older change times than anything a device makes now
  KV.set(FIX, JSON.stringify({ v: 4, gems: 300, t: 1000, setT: 1000, set: { lim: { daily: 45 } }, art: ['0'.repeat(256)], tunes: [[60, 62, 64]], ft: { gems: 1000, art: 1000, tunes: 1000 } }));
  // ---------- a device that never synced, with its own newer play ----------
  const C = await (await b.newContext({ viewport: { width: 1366, height: 768 } })).newPage(); C.on('pageerror', e => errs.push('C ' + e.message));
  await C.addInitScript(() => { window.__fast = true; window.__famGap = 0; window.__famVerify = 1e9; window.__famRetry = 200; const n = Date.now();
    if (!localStorage.getItem('oren4-v1')) localStorage.setItem('oren4-v1', JSON.stringify({ v: 4, gems: 5, t: n, setT: n, set: { lim: { daily: 20 } }, ft: { gems: n } })); });
  await C.goto(BASE() + '/'); await C.waitForFunction(() => window.OREN && window.OREN.family, null, { timeout: 20000 }).catch(() => {}); await sleep(1500);
  const rc = await C.evaluate(() => ({ f: window.OREN.family, g: window.OREN.save.gems, lim: ((window.TAL.S().set || {}).lim || {}).daily, mark: localStorage.getItem('oren4-family'), art: (window.TAL.S().art || []).length, tunes: (window.TAL.S().tunes || []).length }));
  ok('a device that never synced takes the family gems and settings, not its own', rc.f === FIX && rc.g === 300 && rc.lim === 45, JSON.stringify(rc));
  ok('#6257 every read and upload of the family save names the device (its random id and kind)', NAMED.some(x => x.startsWith('GET ')) && NAMED.some(x => x.startsWith('PUT ')) && NAMED.every(x => /^(GET|PUT) [a-z0-9]{4,24}\.(phone|tablet|desktop)$/.test(x)), JSON.stringify(NAMED.slice(0, 6)));
  ok('the family copy keeps its gems and settings', JSON.parse(KV.get(FIX)).gems === 300 && JSON.parse(KV.get(FIX)).set.lim.daily === 45 && rc.mark === FIX);
  ok('the family drawings and tunes stay, on the device and in the family copy (the empty start lists of a new browser do not win)', rc.art === 1 && rc.tunes === 1 && (JSON.parse(KV.get(FIX)).art || []).length === 1 && (JSON.parse(KV.get(FIX)).tunes || []).length === 1, JSON.stringify([rc.art, rc.tunes, JSON.parse(KV.get(FIX)).art, JSON.parse(KV.get(FIX)).tunes]));
  // ---------- #6257 before the switch: a device that is not connected already gets the way to connect, in the parent panel only ----------
  { DEVH = '0'; const E = await (await b.newContext({ viewport: { width: 390, height: 844 } })).newPage(); E.on('pageerror', e => errs.push('E ' + e.message));
    await E.addInitScript(() => { window.__fast = true; window.__famGap = 0; window.__famVerify = 1e9; });
    await E.goto(BASE() + '/'); await E.waitForFunction(() => window.OREN && window.OREN.family, null, { timeout: 20000 }).catch(() => {}); await L.noCoach(E);
    await E.evaluate(()=>window.TAL_parentGate()); await E.fill('#pw1', 'abcd'); await E.fill('#pw2', 'abcd'); await E.keyboard.press('Enter'); await sleep(300);
    await E.evaluate(() => window.TAL.parentPanel('day')); await sleep(300);
    ok('#6257 switch off, not connected: the parent panel has one button to connect this device', await E.locator('#sPar .pdfambtn').count() === 1);
    await E.close(); DEVH = '1'; }
  // ---------- refused during play (the parent switched it on): no retries, no problem record ----------
  DENY = true; gets = 0; puts = 0;
  await C.evaluate(() => { const O = window.OREN; O.save.gems = 301; O.persist(); }); await sleep(6000);
  const rc2 = await C.evaluate(() => ({ g: window.OREN.save.gems, need: window.OREN.famNeed(), sync: (window.OREN.save.iss || []).some(x => x.k === 'sync') || window.OREN.evBuf().some(x => x.k === 'sync' || x.k === 'retry'), ls: JSON.parse(localStorage.getItem('oren4-v1')).gems }));
  ok('refused during play: one try, no upload loop', gets <= 2 && puts <= 1, JSON.stringify({ gets, puts }));
  ok('refused during play: play stays on the device, no problem record, the panel is told', rc2.g === 301 && rc2.ls === 301 && rc2.need && !rc2.sync, JSON.stringify(rc2));
  await C.close(); await sleep(1500);   // C's last upload try on close (refused) lands before the counts below start
  // ---------- a device that is not connected starts the game ----------
  gets = 0; puts = 0; logs = 0;
  const D = await (await b.newContext({ viewport: { width: 1366, height: 768 } })).newPage(); D.on('pageerror', e => errs.push('D ' + e.message));
  await D.addInitScript(() => { window.__fast = true; window.__famGap = 0; window.__famVerify = 1e9; window.__famRetry = 200;
    if (!localStorage.getItem('oren4-v1')) localStorage.setItem('oren4-v1', JSON.stringify({ v: 4, gems: 7 })); });
  await D.goto(BASE() + '/'); await D.waitForFunction(() => window.OREN && window.OREN.famNeed && window.OREN.famNeed(), null, { timeout: 20000 }).catch(() => {}); await sleep(4000);
  const rd = await D.evaluate(() => ({ f: window.OREN.family, g: window.OREN.save.gems, need: window.OREN.famNeed() }));
  ok('not connected device: plays from its own copy, asks at most twice (no retry loop), never uploads', rd.f === null && rd.g === 7 && rd.need && gets >= 1 && gets <= 2 && puts === 0 && logs <= 2, JSON.stringify(Object.assign(rd, { gets, puts, logs })));
  await L.noCoach(D); await D.evaluate(() => window.OREN.showMap()); await sleep(300);
  const kidTxt = await D.evaluate(() => document.body.innerText);
  ok('the kid\'s screen says nothing about devices', !/לא מחובר לשמירה|לחבר את המכשיר/.test(kidTxt));
  await D.evaluate(()=>window.TAL_parentGate()); await D.fill('#pw1', 'abcd'); await D.fill('#pw2', 'abcd'); await D.keyboard.press('Enter'); await sleep(300);
  await D.evaluate(() => window.TAL.parentPanel('day')); await sleep(300);
  const par = await D.textContent('#sPar');
  ok('the parent panel says this device is not connected, with a way to connect it', /המכשיר הזה לא מחובר/.test(par) && await D.locator('#sPar .pdfambtn').count() === 1, par.slice(0, 200));
  // ---------- connected now: shown again, it syncs; the family values win over this never-synced copy ----------
  DENY = false; DEVH = '1'; await show(D);
  await D.waitForFunction(() => window.OREN.family, null, { timeout: 20000 }).catch(() => {}); await sleep(1500);
  const rd2 = await D.evaluate(() => ({ f: window.OREN.family, g: window.OREN.save.gems, need: window.OREN.famNeed() }));
  ok('shown again after connecting: it syncs and the notice goes away', rd2.f === FIX && !rd2.need && rd2.g >= 300, JSON.stringify(rd2));
  // ---------- #2353 a synthetic sync failure (server 500): the save is tried again, play goes on, failure and recovery carry the build id ----------
  FAIL5 = true; puts5 = 0;
  await D.evaluate(() => { const O = window.OREN; O.save.gems = 311; O.persist(); }); await sleep(6000);
  const r5 = await D.evaluate(() => ({ g: window.OREN.save.gems, ls: JSON.parse(localStorage.getItem('oren4-v1')).gems, err: !!document.querySelector('.errscreen,#errScreen'), ev: window.OREN.evBuf().filter(e => e.k === 'sync' || e.k === 'retry' || e.k === 'rec').map(e => ({ k: e.k, what: e.what, bid: e.bid })), bid: window.__BUILD }));
  ok('#2353 sync failure: play stays on the device, no error screen, the save is retried (not one try only)', r5.g === 311 && r5.ls === 311 && !r5.err && puts5 >= 2 && r5.ev.some(e => e.k === 'retry' && e.what === 'save'), JSON.stringify(Object.assign(r5, { puts5 })));
  ok('#2353 sync failure is recorded with the build id', r5.ev.filter(e => e.k === 'retry').every(e => e.bid === r5.bid) && r5.ev.some(e => e.k === 'retry'), JSON.stringify(r5.ev));
  FAIL5 = false; await sleep(8000);
  const r6 = await D.evaluate(() => ({ ev: window.OREN.evBuf().filter(e => e.k === 'rec').map(e => ({ what: e.what, bid: e.bid, n: e.n })), bid: window.__BUILD, up: JSON.parse(localStorage.getItem('oren4-v1')).gems }));
  ok('#2353 sync recovery is recorded once, with the build id', r6.ev.length === 1 && r6.ev[0].what === 'save' && r6.ev[0].bid === r6.bid && r6.ev[0].n >= 1 && JSON.parse(KV.get(FIX)).gems === 311, JSON.stringify(r6));
  // ---------- #6120 the real page on the real worker: a connector pause lands between the device's read and its upload; both stay ----------
  { const { DatabaseSync } = require('node:sqlite'), db = new DatabaseSync(':memory:'), W = await import(require('url').pathToFileURL(path.join(L.ROOT, 'cf', 'dist', '_worker.js')).href);
    const st = sql => { let a = []; return { bind(...x) { a = x; return this; }, async run() { const r = db.prepare(sql).run(...a); return { meta: { last_row_id: Number(r.lastInsertRowid), changes: r.changes } }; }, async all() { return { results: db.prepare(sql).all(...a) }; }, async first() { return db.prepare(sql).get(...a) || null; } }; };
    const TOK = 'tok-' + 'x'.repeat(40), env = { MCP_TOKEN: TOK, SAVES: { get: async () => null, put: async () => {}, list: async () => ({ keys: [] }) }, DB: { prepare: st, exec: async q => { db.exec(q); } } };
    // the page's clock is faked (mute.js: it starts at TEST_HOUR) but the seed and the worker use the real one: the seed takes the earlier of the two,
    // else after TEST_HOUR the seed is "newer" than the device's own change and wins over it
    const [h, y, mo, d] = require('./mute').args()[0], pageNow = +new Date(y, mo, d, h);
    const n0 = Math.min(Date.now(), pageNow), puts6 = []; let pause = null, armed = false;
    const call = (u, o) => W.default.fetch(new Request(u, o), env), cur = async () => (await call('http://localhost/api/save/' + FIX)).json();
    const s6 = http.createServer((q, r) => { const c = []; q.on('data', x => c.push(x)); q.on('end', async () => { const base = 'http://' + q.headers.host;
      if (!q.url.startsWith('/api/')) { const f = path.join(PUB, q.url === '/' ? 'index.html' : q.url.split('?')[0]); if (fs.existsSync(f)) return r.end(fs.readFileSync(f)); r.writeHead(404); return r.end(); }
      if (!q.url.startsWith('/api/save/')) { r.writeHead(200, { 'content-type': 'application/json' }); return r.end('{"ok":true}'); }
      if (q.method === 'PUT' && armed && JSON.parse(Buffer.concat(c)).gems === 420) { armed = false;   // his upload is on its way: the connector's pause gets there first
        pause = (await (await call(base + '/api/mcp', { method: 'POST', headers: { authorization: 'Bearer ' + TOK }, body: JSON.stringify({ jsonrpc: '2.0', id: 1, method: 'tools/call', params: { name: 'pause_today', arguments: {} } }) })).json()).result; }
      const a = await call(base + q.url, { method: q.method, headers: q.headers, body: q.method === 'PUT' ? Buffer.concat(c) : undefined }); if (q.method === 'PUT') puts6.push(a.status);
      r.writeHead(a.status, Object.fromEntries(a.headers)); r.end(Buffer.from(await a.arrayBuffer())); }); }).listen(0);
    const B6 = 'http://localhost:' + s6.address().port;
    await call(B6 + '/api/save/' + FIX, { method: 'PUT', headers: { origin: B6 }, body: JSON.stringify({ v: 4, gems: 400, t: 1000, setT: 1000, set: { lim: { daily: 45, bed: 0, today: null } }, ft: { gems: 1000 } }) });   // #6219 a fixed old time, never node's now: the page's clock starts at 10:00 (mute.js), so a real-time stamp is newer than his play later in the day
    const P = await (await b.newContext({ viewport: { width: 1366, height: 768 } })).newPage(); P.on('pageerror', e => errs.push('P ' + e.message));
    await P.addInitScript(() => { window.__fast = true; window.__famGap = 0; window.__famVerify = 1e9; window.__famRetry = 200; });
    await P.goto(B6 + '/'); await P.waitForFunction(() => window.OREN && window.OREN.family && window.OREN.save.gems === 400, null, { timeout: 20000 }).catch(() => {}); await sleep(2500);
    puts6.length = 0; armed = true; await P.evaluate(() => { const O = window.OREN; O.save.gems = 420; O.persist(); });
    let c6 = null; for (let i = 0; i < 40; i++) { await sleep(250); c6 = await cur(); if (c6.gems === 420) break; }
    const day = new Date((((c6.set || {}).mcpLog || [])[0] || {}).t || n0).toISOString().slice(0, 10), isP = x => !!(x && x.lim && x.lim.today && x.lim.today.d === day && x.lim.today.min === 0), dev = await P.evaluate(() => ({ g: window.OREN.save.gems, set: window.OREN.save.set }));
    ok('#6120 a connector pause between the device read and its upload: the family save has the pause and the progress', !!pause && !pause.isError && isP(c6.set) && c6.gems === 420 && Object.values(c6.set.rcpt || {}).some(x => x.a === 'pause_today'), JSON.stringify({ puts6, g: c6.gems, lim: c6.set && c6.set.lim }));
    ok('#6120 the first upload was refused (409), the next one stored; the device has the pause and its progress', puts6[0] === 409 && puts6[1] === 200 && dev.g === 420 && isP(dev.set), JSON.stringify([puts6, dev.g, (dev.set || {}).lim]));
    await P.close(); s6.close(); }
  ok('no page errors', !errs.length, errs.join(' | ').slice(0, 300));
  await b.close(); srv.close(); L.finish('famconn', res);
})().catch(e => { console.log(res.join('\n')); console.log('FAIL crashed — ' + e.stack); console.log('RESULT famconn 0 1'); process.exitCode = 1; try { srv.close(); } catch (x) {} });
