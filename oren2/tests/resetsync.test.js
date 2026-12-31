// #5928 a parent reset of one math world or one building holds after the family sync: on both devices and in the family copy, whatever the upload order. Also (#6725): only opening a game on a second device never replaces the family's record of it.
// The real path: two devices of the built site, a fake /api/save server, the real reset buttons of the parents' panel.
const L = require('./lib');
const http = require('http'), fs = require('fs'), path = require('path'); const { chromium } = require('playwright'); const sleep = L.sleep;
const PUB = path.join(L.ROOT, 'cf', 'public'), FIX = 'a0a0a0a0a0a0a0a0a0a0a0a0a0a0a0a0';
let KV = null, puts = 0, late = 0;
const srv = http.createServer((q, r) => {
  if (/^\/api\/save\/[a-f0-9]{32}$/.test(q.url)) {
    if (q.method === 'GET') { const v = q.url.endsWith(FIX) ? KV : null; r.writeHead(v ? 200 : 404, { 'content-type': 'application/json' }); return r.end(v || '{}'); }
    if (q.method === 'PUT') { let b = ''; q.on('data', c => b += c); q.on('end', () => { puts++; KV = b; r.end('{"ok":true}'); }); return; } }
  const f = path.join(PUB, q.url === '/' ? 'index.html' : q.url.split('?')[0]); if (late && f.endsWith('index.html')) { const h = fs.readFileSync(f, 'utf8'), i = h.lastIndexOf('<script>', h.indexOf('window.TAL={')); r.writeHead(200, { 'content-type': 'text/html; charset=utf-8' }); r.write(h.slice(0, i)); return setTimeout(() => r.end(h.slice(i)), late); }
  if (fs.existsSync(f)) r.end(fs.readFileSync(f)); else { r.writeHead(404); r.end(); }
}).listen(0);
const res = [], ok = (n, c, i) => res.push((c ? 'PASS ' : 'FAIL ') + n + (c || !i ? '' : ' — ' + (typeof i === 'string' ? i : JSON.stringify(i))));
// the progress both devices hold before the reset: world add + the buildings think, write, type are reset; world sub, building read must stay (and the robot levels save.code: no reset button deletes them today)
const SEED = { s: { 'add-0-0': 3, 'sub-0-0': 2 }, story: { intro: 1, 'add-in': 1, 'add-out': 1, 'sub-in': 1 }, st: {}, tl: { 'code-maze': { s: 3, n: 4, b: 5 }, 'write-trace': { s: 2, n: 2, b: 0 }, 'type-workshop': { s: 3, n: 1, b: 0 }, 'read-build': { s: 2, n: 3, b: 0 }, 'think-mem': { s: 3, n: 2, b: 0 } }, mem: { lv: 2, weak: 0 }, code: { 0: 3, 1: 2 }, wr: { 'א': 3 }, typ: { best: { 3: 90 }, wpm: 9, c: { 1: 3 } } };
(async () => {
  const b = await chromium.launch(), errs = [];
  const dev = async () => { const p = await (await b.newContext({ viewport: { width: 1366, height: 768 }, serviceWorkers: 'block' /* the late-script case needs the page from the server */ })).newPage(); p.on('pageerror', e => errs.push(e.message));
    await p.addInitScript(() => { window.__fast = true; window.__famGap = 0; window.__famVerify = 1e9; window.__famTick = 1e9; });
    await boot(p, () => p.goto('http://localhost:' + srv.address().port + '/')); return p; };
  // a page start ends with one upload; before it is through, famNow() uploads nothing and the next device would read an empty family copy
  const boot = async (p, go) => { const n = puts; await go(); await p.waitForFunction(() => window.OREN && window.OREN.family && window.TAL && window.FOUR, null, { timeout: 20000 });
    for (let i = 0; i < 200 && puts === n; i++) await sleep(50); await sleep(200); await L.noCoach(p); };
  const quiet = async () => { for (let n = puts, t = Date.now(), i = 0; i < 100 && Date.now() - t < 700; i++) { await sleep(50); if (puts !== n) { n = puts; t = Date.now(); } } };
  const up = async p => { await p.evaluate(() => { window.OREN.persist(); return window.OREN.famNow(); }); await quiet(); };
  const pull = async p => { await p.evaluate(() => window.OREN.famPull()); await quiet(); };
  const click = (p, id) => p.evaluate(id => { const O = window.OREN, T = window.TAL; const nm = (O.WORLDS.find(w => w.id === id) || T.BUILD.find(x => x.id === id)).name;
    const row = [...document.querySelectorAll('#sPar .prow')].find(r => r.querySelector('.pn').textContent === nm && /איפוס/.test(r.textContent + (r.querySelector('.pmore') ? (r.querySelector('.pmore').click(), r.textContent) : '')));
    const bt = [...row.querySelectorAll('button')].find(x => /איפוס/.test(x.textContent)); bt.click(); bt.click(); }, id);
  const reset = async (p, ids) => { await p.evaluate(() => { if (!document.querySelector('#sPar') || document.querySelector('#sPar').hidden) window.TAL_parentGate(); });
    if (await p.locator('#pw1').count()) { await p.fill('#pw1', 'abcd'); if (await p.locator('#pw2').count()) await p.fill('#pw2', 'abcd'); await p.keyboard.press('Enter'); await sleep(200); }
    for (const id of ids) { await p.evaluate(() => { window.TAL.parentPanel('prog'); document.querySelectorAll('#sPar details').forEach(d => { d.open = true; }); }); await click(p, id); } };
  const seed = async p => { await p.evaluate(X => { const sv = window.OREN.save, u = window.OREN.WORLDS.find(w => w.id === 'add').units[0].id, u2 = window.OREN.WORLDS.find(w => w.id === 'sub').units[0].id;
    for (const [k, v] of Object.entries(JSON.parse(JSON.stringify(X)))) sv[k] = ['typ'].includes(k) ? v : Object.assign({}, sv[k], v); sv.st = { [u]: { a: 9, o: 8 }, [u2]: { a: 5, o: 4 } }; }, SEED); };
  const view = sv => ({ add: Object.keys(sv.s).filter(k => /^add-/.test(k) && sv.s[k]).length + ['add-in', 'add-out'].filter(k => (sv.story || {})[k]).length + Object.keys(sv.st || {}).filter(k => /^add/.test(k)).length,
    code: ((sv.tl || {})['code-maze'] || {}).s | 0, mem: sv.mem ? 1 : 0, wr: Object.keys(sv.wr || {}).length + (((sv.tl || {})['write-trace'] || {}).s | 0), typ: Object.keys((sv.typ || {}).best || {}).length + (((sv.typ || {}).wpm) | 0) + (((sv.tl || {})['type-workshop'] || {}).s | 0),
    keep: [sv.s['sub-0-0'], (sv.story || {})['sub-in'], ((sv.tl || {})['read-build'] || {}).s, ((sv.tl || {})['read-build'] || {}).n, Object.keys(sv.st || {}).filter(k => /^sub/.test(k)).length, (sv.code || {})[0]].join() });
  const CLEAN = JSON.stringify({ add: 0, code: 0, mem: 0, wr: 0, typ: 0, keep: '2,1,2,3,1,3' });
  const all = async (A, B) => { const v = { A: view(await A.evaluate(() => JSON.parse(JSON.stringify(window.OREN.save)))), B: view(await B.evaluate(() => JSON.parse(JSON.stringify(window.OREN.save)))), family: view(JSON.parse(KV)) };
    return { good: Object.values(v).every(x => JSON.stringify(x) === CLEAN), v }; };
  const start = async () => { KV = null; const A = await dev(); await seed(A); await up(A); const B = await dev(); await pull(B);
    const v = view(await B.evaluate(() => window.OREN.save)); if (!v.add || !v.code || !v.mem || !v.typ) ok('both devices start with the progress', false, v); return [A, B]; };
  const IDS = ['add', 'think', 'write', 'type'];

  { const [A, B] = await start(); await reset(A, IDS);
    { const v = view(await A.evaluate(() => JSON.parse(JSON.stringify(window.OREN.save)))); ok('the reset buttons clear the world and the buildings on this device', JSON.stringify(v) === CLEAN, v); }
    { const n = await A.evaluate(() => { window.TAL.ACT['think-mem'].run(() => {}); return document.querySelectorAll('#sTal .memg .mc').length; }); ok('#6725 after the reset of the thinking tower memory starts again with 8 cards', n === 8, n + ' cards'); }
    await up(A); await pull(B); await up(B); await pull(A); await up(A);
    let r = await all(A, B); ok('A resets, sync A, B, A: 0 stars there on both devices and in the family copy, the rest unchanged', r.good, r.v);
    ok('the reset a pull brought is written to the browser copy of B', JSON.stringify(view(await B.evaluate(() => JSON.parse(localStorage.getItem('oren4-v1'))))) === CLEAN);
    // new progress after the reset syncs both ways
    await B.evaluate(() => { const sv = window.OREN.save; sv.s['add-0-0'] = 2; sv.story['add-in'] = 1; sv.tl['code-maze'] = { s: 1, n: 1, b: 1 }; sv.mem = { lv: 1, weak: 0 }; sv.wr = { 'ב': 2 }; sv.typ = { best: { 1: 70 }, wpm: 4, c: {} }; });
    await up(B); await pull(A); await A.evaluate(() => { window.OREN.save.s['add-0-1'] = 3; }); await up(A); await pull(B);
    const got = await Promise.all([A, B].map(p => p.evaluate(() => { const s = window.OREN.save; return [s.s['add-0-0'], s.s['add-0-1'], s.story['add-in'], s.tl['code-maze'].s, (s.mem || {}).lv, s.wr['ב'], s.typ.wpm].join(); })));
    ok('progress earned after the reset syncs normally', got.every(x => x === '2,3,1,1,1,2,4'), got);
    await A.context().close(); await B.context().close(); }

  { const [A, B] = await start(); await reset(A, IDS);   // B uploads first, with its own newer changes there (also newer typing)
    await sleep(30); await B.evaluate(() => { const sv = window.OREN.save; sv.s['add-0-1'] = 3; sv.tl['code-maze'].n = 9; sv.mem = { lv: 1, weak: 1 }; sv.typ.wpm = 12; sv.typ.best[4] = 99; });
    await up(B); await up(A); await pull(B); await up(B); await pull(A);
    let r = await all(A, B); ok('B with the old progress uploads first: the reset still holds everywhere', r.good, r.v);
    // B has local changes not uploaded yet when the reset reaches it
    await seed(B); await B.evaluate(() => { delete window.OREN.save.rsp; }); await up(B); await pull(A);
    r = await all(A, B); ok('a device with old progress and no reset stamp cannot bring it back', r.good, r.v);
    // an old save arrives as the family copy itself
    KV = JSON.stringify(Object.assign(JSON.parse(KV), JSON.parse(JSON.stringify(SEED)), { rsp: undefined, st: {}, ft: Object.assign({}, JSON.parse(KV).ft, { typ: 9e12, mem: 9e12 }) })); { const o = JSON.parse(KV); o.st = await A.evaluate(() => window.OREN.save.st); KV = JSON.stringify(o); }
    await pull(A); await up(A); await pull(B); r = await all(A, B); ok('an old family copy with no reset stamp cannot bring it back', r.good, r.v);
    await A.context().close(); await B.context().close(); }

  { // the page arrives in two parts: the family copy answers while the second script (window.TAL, the list of what a building reset deletes) is still on its way
    const reload = async p => { late = 1500; await p.reload(); late = 0; await p.waitForFunction(() => window.OREN && window.OREN.family && window.TAL, null, { timeout: 20000 }); await quiet(); };
    let [A, B] = await start(); await reset(A, IDS); await up(A); await reload(B); await up(B); await pull(A);
    let r = await all(A, B); ok('late second script, the family copy holds the reset: a device with old progress takes it', r.good, r.v);
    await A.context().close(); await B.context().close();
    [A, B] = await start(); const old = KV; await reset(A, IDS); await up(A); KV = old; await reload(A); await up(A); await pull(B);
    r = await all(A, B); ok('late second script, this device holds the reset: an old family copy cannot bring it back', r.good, r.v);
    await A.context().close(); await B.context().close(); }

  { // two uploads at the same moment: the old copy lands last; the check after the upload sends the reset again with nobody playing on A
    const [A, B] = await start(); const old = KV; await B.context().close(); await A.context().close();
    KV = old; const C = await b.newContext({ viewport: { width: 1366, height: 768 } }); await C.addInitScript(() => { window.__famVerify = 600; });
    const p = await C.newPage(); await p.addInitScript(() => { window.__fast = true; window.__famGap = 0; window.__famTick = 1e9; }); await p.goto('http://localhost:' + srv.address().port + '/');
    await p.waitForFunction(() => window.OREN && window.OREN.family, null, { timeout: 20000 }); await L.noCoach(p); await sleep(900); await reset(p, ['add', 'think']); const n = puts; await p.evaluate(() => window.OREN.famNow());
    for (let i = 0; i < 40 && puts === n; i++) await sleep(25);
    { const o = JSON.parse(old), k = JSON.parse(KV); KV = JSON.stringify(Object.assign({}, k, { s: o.s, story: o.story, tl: o.tl, st: o.st, rsp: undefined })); }
    await sleep(2500); const v = view(JSON.parse(KV)); ok('a reset overwritten by a parallel upload is sent again', !v.add && !v.code, v); await C.close(); }
  { // #6725 only opening four in a row on a second, offline device is no change: its empty record must not replace the tutorial mark and the friend's strength
    KV = null; const B = await dev(), A = await dev(); await B.context().setOffline(true);
    await A.evaluate(() => { window.OREN.save.fo = { taught: 1, lv: 2 }; }); await up(A);
    const later = await A.evaluate(() => window.OREN.save.ft.fo); await B.waitForFunction(t => Date.now() > t, later, { timeout: 20000 }); // B opens the game after A's change
    await B.evaluate(() => { window.FOUR.run(() => {}); window.OREN.persist(); }); const first = await B.evaluate(() => window.FOUR.cur.screen);
    await B.context().setOffline(false); await up(B);
    await boot(A, () => A.reload());
    const at = p => p.evaluate(() => { window.FOUR.run(() => {}); return [window.FOUR.cur.screen, (window.OREN.save.fo || {}).lv].join(); }), got = [first, await at(A), await at(B), JSON.stringify(JSON.parse(KV).fo)];
    ok('#6725 four in a row opened on an offline second device: after the sync both devices open the menu with strength 2', got[0] === 'step1' && got[1] === 'menu,2' && got[2] === 'menu,2', got);
    await A.context().close(); await B.context().close(); }
  ok('no page errors', !errs.length, errs.slice(0, 3));
  await b.close(); srv.close(); L.finish('resetsync', res); process.exit(process.exitCode || 0);
})().catch(e => { console.log('FAIL crashed — ' + (e && e.stack || e)); process.exit(1); });
