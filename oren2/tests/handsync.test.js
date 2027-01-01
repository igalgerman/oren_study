// #6867 The family save goes up only after a first real tap or key on a device, and only from the main address.
// Every normal case of real progress still uploads: playing, only listening, a tab closed right after a tap, back from the background, a device that was offline, two devices.
// A fake /api/save server with test data only; the page runs with window.__hand = false, so its own rule decides (lib.js sets it to true for the other suites).
const L = require('./lib'), http = require('http'), fs = require('fs'), path = require('path'); const { chromium } = require('playwright'); const sleep = L.sleep;
const PUB = path.join(L.ROOT, 'cf', 'public'), FAM = 'a0'.repeat(16); let KV = null, puts = 0, gets = 0, down = false;
const srv = http.createServer((q, r) => { const m = /^\/api\/save\/([a-f0-9]{32})$/.exec(q.url.split('?')[0]);
  if (m) { if (down) return q.socket.destroy(); if (q.method === 'GET') { gets++; r.writeHead(KV && m[1] === FAM ? 200 : 404, { 'content-type': 'application/json' }); return r.end(KV && m[1] === FAM ? KV : '{}'); }
    let b = ''; q.on('data', c => b += c); q.on('end', () => { if (m[1] === FAM) { puts++; KV = b; } r.end('{"ok":true}'); }); return; }
  const f = path.join(PUB, q.url.split('?')[0] === '/' ? 'index.html' : q.url.split('?')[0]); if (fs.existsSync(f) && fs.statSync(f).isFile()) r.end(fs.readFileSync(f)); else { r.writeHead(404, { 'content-type': 'application/json' }); r.end('{}'); } }).listen(0);
const res = [], ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i !== '' ? ' — ' + i : ''));
const until = async (f, ms = 8000) => { for (let t = 0; t < ms; t += 100) { if (await f()) return true; await sleep(100); } return false; };
const kv = () => JSON.parse(KV || '{}');
(async () => { const b = await chromium.launch(), BASE = 'http://localhost:' + srv.address().port;
  const dev = async (store = {}) => { const c = await b.newContext({ viewport: { width: 1366, height: 768 } });
    await c.addInitScript(() => { window.__hand = false; window.__fast = true; window.__famGap = 0; window.__famVerify = 1e9; window.__famRetry = 300; });
    await c.addInitScript(s => { if (!localStorage.getItem('seeded')) { localStorage.setItem('seeded', '1'); for (const k in s) localStorage.setItem(k, s[k]); } }, store); return c; };
  const open = async (c, url = BASE + '/', wait = true) => { const p = await c.newPage(); await p.goto(url); await p.waitForFunction(() => window.OREN && window.TAL && window.TAL.S, null, { timeout: 20000 }); if (wait) await until(async () => await p.evaluate(() => !!window.OREN.family)); await sleep(300); return p; };
  const tap = p => p.mouse.click(3, 400), star = (p, g) => p.evaluate(g => { window.OREN.save.s['add-' + g] = 3; window.OREN.persist(); }, g), up = g => (kv().s || {})['add-' + g] === 3, ls = (p, k) => p.evaluate(k => localStorage.getItem(k), k);
  // 1 a page that is only opened
  KV = JSON.stringify({ v: 4, s: { 'add-5': 3 }, days: [] }); const first = KV; let c = await dev(), p = await open(c);
  ok('a page that was only opened reads the family save', gets > 0 && await p.evaluate(() => window.OREN.save.s['add-5']) === 3);
  await p.evaluate(() => window.OREN.famNow && window.OREN.famNow()); await sleep(2500); ok('... and uploads nothing', puts === 0 && KV === first, String(puts));
  await p.evaluate(() => document.querySelector('#stage,body').dispatchEvent(new PointerEvent('pointerdown', { bubbles: true }))); await sleep(2000); ok('a tap made by code is not a tap', puts === 0);
  await p.close({ runBeforeUnload: false }); await sleep(500); ok('closing it uploads nothing', puts === 0);
  p = await open(c); await sleep(2000); ok('opened a second time, still untouched: nothing', puts === 0 && await ls(p, 'oren4-family') === null);
  // 2 the first tap
  await tap(p); ok('the first real tap uploads', await until(() => puts > 0)); ok('the device is remembered', await ls(p, 'oren4-hand') === '1' && await ls(p, 'oren4-family') === FAM);
  await star(p, 11); ok('play after the tap uploads', await until(() => up(11)));
  // 3 only listening or watching: a later visit with no tap at all
  await p.close(); p = await open(c); await star(p, 12); ok('a later visit without a tap uploads what changes (listening, watching)', await until(() => up(12)));
  // 4 the tab closes right after a tap
  await tap(p); await star(p, 13); await p.close({ runBeforeUnload: true }); await sleep(600); p = await open(c); ok('a change made just before the tab closed is up, at the latest on the next visit', await until(() => up(13)));
  { const c2 = await dev(), q = await c2.newPage(); await q.goto(BASE + '/'); await q.waitForFunction(() => window.OREN && window.TAL && window.TAL.S); await tap(q); await q.evaluate(() => { window.OREN.save.s['add-0-0'] = 3; window.OREN.persist(); }); await q.close({ runBeforeUnload: true });
    const q2 = await open(c2); ok('the same on a new device whose very first tap came just before the close', await until(() => (kv().s || {})['add-0-0'] === 3) && up(13), JSON.stringify(kv().s)); await c2.close(); }
  // 5 the background
  const vis = (q, v) => q.evaluate(v => { Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => v }); document.dispatchEvent(new Event('visibilitychange')); }, v);
  await star(p, 14); await vis(p, 'hidden'); ok('going to the background uploads', await until(() => up(14))); await sleep(300);
  await vis(p, 'visible'); await star(p, 15); ok('back from the background: play uploads', await until(() => up(15)));
  // 6 offline
  down = true; await star(p, 16); await sleep(1500); await p.close(); ok('offline: nothing reached the server', up(15) && !up(16)); down = false;
  p = await open(c); ok('online again, opened without a tap: the change made offline is up', await until(() => up(16)));
  down = true; c = (await c.close(), await dev()); p = await open(c, undefined, false); await tap(p); await p.evaluate(() => { window.OREN.save.s['add-0-1'] = 2; window.OREN.persist(); }); await sleep(800); await p.close(); down = false;
  p = await open(c); ok('a new device that played offline first: its progress is up, the family\'s stays', await until(() => (kv().s || {})['add-0-1'] === 2) && up(16) && kv().s['add-0-0'] === 3, JSON.stringify(kv().s)); await c.close();
  // 7 a device from before this rule
  { const c3 = await dev({ 'oren4-family': FAM }), q = await open(c3), n = puts; await q.evaluate(() => { window.OREN.save.s['add-0-2'] = 1; window.OREN.persist(); }); ok('a device that synced before this rule needs no tap', await until(() => puts > n && (kv().s || {})['add-0-2'] === 1)); await c3.close(); }
  // 8 two devices
  { const ca = await dev(), cb = await dev(), A = await open(ca), B = await open(cb); await tap(A); await star(A, 30); await until(() => up(30)); await sleep(500); const n = puts;
    await B.evaluate(() => window.OREN.famPull()); ok('two devices: the untouched one sees the play of the other', await B.evaluate(() => window.OREN.save.s['add-30']) === 3); await sleep(2000); ok('... and uploads nothing', puts === n);
    await B.keyboard.press('Shift'); await B.evaluate(() => { const S = window.TAL.S(); S.set = Object.assign({}, S.set, { lim: { daily: 45, bed: 0 } }); window.OREN.save.setT = Date.now(); window.OREN.persist(); });
    ok('a key counts as a touch: its settings upload', await until(() => ((kv().set || {}).lim || {}).daily === 45)); await A.evaluate(() => { window.OREN.save.s['add-0-3'] = 3; window.OREN.persist(); });
    ok('both changes stand', await until(() => (kv().s || {})['add-0-3'] === 3) && kv().set.lim.daily === 45 && up(30), JSON.stringify([kv().set && kv().set.lim, kv().s])); await ca.close(); await cb.close(); }
  // 9 addresses
  for (const [host, sync] of [['abcd1234.oren-game.pages.dev', false], ['oren-game.pages.dev', true]]) { const cx = await dev(), hits = [];
    await cx.route('https://' + host + '/**', r => { const u = new URL(r.request().url()); if (/^\/api\/save\//.test(u.pathname)) hits.push(r.request().method()); if (/^\/api\/log/.test(u.pathname)) hits.push('log');
      return u.pathname === '/' ? r.fulfill({ contentType: 'text/html', body: fs.readFileSync(path.join(PUB, 'index.html')) }) : r.fulfill({ status: 404, contentType: 'application/json', body: '{}' }); });
    const q = await open(cx, 'https://' + host + '/', false); await tap(q); await star(q, 3); sync ? await until(() => hits.includes('PUT')) : await sleep(2500);
    ok(sync ? 'the main address syncs' : 'the address of one deployment plays without sync', sync ? hits.includes('PUT') : !hits.length && await q.evaluate(() => window.OREN.save.s['add-3']) === 3, hits.join()); await cx.close(); }
  await b.close(); srv.close(); L.finish('handsync', res); })().catch(e => { console.log('FAIL ' + e.stack); process.exit(1); });
