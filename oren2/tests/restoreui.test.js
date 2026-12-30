// #4474 The parents' panel brings back an earlier version of the family save. A fake family server (same rules as the worker: list by date, the current save is kept
// first, a restore stamp rst, an upload with an older stamp is refused) and test saves only, never the real save.
// Acceptance: the panel lists the stored versions by date (dates only) and restores a chosen one after a confirm step; the current save is kept first, so the restore is
// undone from the same place; not reachable from the kid's screens (walk of every screen); a device holding the newer save does not overwrite the restored one.
const L = require('./lib');
const W = require('./walk');
const http = require('http'), fs = require('fs'), path = require('path');
const { chromium } = require('playwright');
const sleep = ms => new Promise(r => setTimeout(r, ms));
const PUB = path.join(L.ROOT, 'cf', 'public');
const FIX = 'a0a0a0a0a0a0a0a0a0a0a0a0a0a0a0a0';
const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
let LOSE = 0, DOWN = 0;   // #5772 LOSE: the next own-save restore is stored but its answer never arrives, and the server stays away (DOWN) until the test brings it back
let KV = null, RST = 0, PUTS = 0, REFUSED = 0, RAISED = 0; const HIST = []; const HIDREQ = []; let NEXTH = 1;
const kv = () => KV ? JSON.parse(KV) : null;
const srv = http.createServer((q, r) => {
  const J = (o, st = 200) => { r.writeHead(st, { 'content-type': 'application/json' }); r.end(JSON.stringify(o)); };
  let b = ''; q.on('data', c => b += c); q.on('end', () => {
    if (DOWN && q.url.startsWith('/api/save')) return q.socket.destroy();
    if (q.url === '/api/savehist' && q.method === 'GET') { HIDREQ.push('list'); return J({ list: HIST.slice().reverse().map(x => ({ h: x.h, at: x.at })) }); }
    if (q.url === '/api/savehist/restore' && q.method === 'POST') { HIDREQ.push('restore');
      const own = JSON.parse(b).save;   // #5772 a device's own save (a backup import, a full reset)
      const h = own ? { data: JSON.stringify(own) } : HIST.find(x => x.h === JSON.parse(b).hid); if (!h) return J({ error: 'not found' }, 404);
      if (KV) HIST.push({ h: NEXTH++, at: Date.now(), data: KV });   // the current save first
      const o = JSON.parse(h.data); if (own) o.rstBy = +own.rst || 0; else delete o.rstBy; RST = Math.max(Date.now(), RST + 1); o.rst = RST; KV = JSON.stringify(o);
      if (own && LOSE) { LOSE = 0; DOWN = 1; return q.socket.destroy(); } return J({ ok: true, rst: RST }); }
    if (q.url === '/api/save/' + FIX) {
      if (q.method === 'GET') { r.writeHead(KV ? 200 : 404, { 'content-type': 'application/json' }); return r.end(KV || '{}'); }
      if (q.method === 'PUT') { const o = JSON.parse(b); if ((+o.rst || 0) < RST) { REFUSED++; return J({ error: 'restored' }, 409); } if (KV && (+o.rst || 0) > RST) { RAISED++; return J({ error: 'stamp' }, 409); } PUTS++; KV = b; return J({ ok: true }); } }
    if (q.url === '/api/diag' && q.method === 'POST') return J({ ok: true });
    const f = path.join(PUB, q.url === '/' ? 'index.html' : q.url.split('?')[0].split('#')[0]);
    if (fs.existsSync(f)) return r.end(fs.readFileSync(f)); r.writeHead(404); r.end(); });
}).listen(0);
const BASE = () => 'http://localhost:' + srv.address().port;
const until = async (f, ms = 8000) => { for (let i = 0; i < ms / 100; i++) { if (await f()) return true; await sleep(100); } return false; };
(async () => {
  const b = await chromium.launch(); const errs = [];
  const init = () => { window.__fast = true; window.__famGap = 0; window.__famVerify = 1e9; };
  const mk = async (vp) => { const p = await (await b.newContext(vp)).newPage(); await p.addInitScript(init); p.on('pageerror', e => errs.push(e.message)); await p.goto(BASE() + '/'); await p.waitForFunction(() => window.OREN && window.OREN.family, null, { timeout: 20000 }); await L.noCoach(p); return p; };
  // device B: the kid's device, it holds the newer save (gems 50, one level at 3)
  const B = await mk({ viewport: { width: 1366, height: 768 } });
  await B.evaluate(() => { const O = window.OREN; O.save.story.intro = 1; O.save.gems = 50; O.save.s['add-0-0'] = 3; O.persist(); });
  ok('the kid device uploaded its newer save', await until(() => kv() && kv().gems === 50));
  // an earlier version stored a day ago (a test family: made up, no play data)
  HIST.push({ h: NEXTH++, at: Date.now() - 86400000, data: JSON.stringify({ v: 4, gems: 10, s: { 'add-0-0': 1 }, t: 1, ft: { gems: 5 } }) });

  // ---------- not reachable from the kid's screens ----------
  const ids = await B.evaluate(() => [...document.querySelectorAll('#screens > section')].map(e => e.id).filter(i => i !== 'sPar'));
  const w = await W.walkScreens(ids, async id => { await B.evaluate(id => { window.OREN.setScreen(id, 'valley', () => window.OREN.showMap()); }, id); await sleep(30); }, async id => {
    const n = await B.evaluate(() => document.querySelectorAll('.pbk, .pbkconf, [data-sec="back"]').length + (/שחזור שמירה/.test(document.body.innerText) ? 1 : 0));
    return n === 0 ? true : 'a restore control is on this screen';
  });
  res.push(W.walkLine('no kid screen shows the restore of a family save', w));
  await B.evaluate(() => window.OREN.showMap()); await sleep(100);
  await B.evaluate(() => window.TAL_parentGate()); await sleep(200);   // the way a kid would try: the parent door asks for the password
  ok('the parent door shows the password card, not the panel; nothing was asked of the server', await B.evaluate(() => !document.querySelector('#ov').hidden && document.querySelector('#sPar').hidden && !!document.querySelector('#pw1')) && HIDREQ.length === 0, HIDREQ.join());
  await B.evaluate(() => { document.querySelector('#ov').hidden = true; });

  // ---------- the parent's phone: open the section, list, confirm, restore ----------
  const A = await mk({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  await A.evaluate(() => window.OREN.showMap()); await sleep(200);
  await A.evaluate(() => window.TAL_parentGate()); await A.fill('#pw1', 'abcd'); await A.fill('#pw2', 'abcd'); await A.keyboard.press('Enter'); await sleep(300);
  await A.evaluate(() => window.TAL.parentPanel('back')); await sleep(300);
  const sum = await A.evaluate(() => { const d = [...document.querySelectorAll('#sPar details')].find(x => /שחזור/.test(x.querySelector('summary').textContent)); return d ? { open: d.open, txt: d.querySelector('summary').textContent } : null; });
  ok('the parents panel has the section, in Hebrew, and it opens by itself when asked for', !!sum && sum.open && /[\u05d0-\u05ea]/.test(sum.txt), JSON.stringify(sum));
  await until(() => A.evaluate(() => document.querySelectorAll('#sPar .pbk').length >= 1));
  const items = await A.evaluate(() => [...document.querySelectorAll('#sPar .pbk')].map(e => e.textContent.trim()));
  ok('the stored versions are listed by date (one here), only a date and a time', items.length === 1 && /^\D*\d{1,2}[./]\d{1,2}[./]\d{2,4}\D+\d{1,2}:\d{2}\D*$/.test(items[0]), JSON.stringify(items));
  ok('the list shows no play data: no gems number, no level numbers', !/(^|\D)(10|50)(\D|$)/.test(items.join(' ').replace(/\d{1,2}[./]\d{1,2}[./]\d{2,4}|\d{1,2}:\d{2}/g, '')), items.join('|'));
  await A.click('#sPar .pbk'); await sleep(150);
  const conf = await A.evaluate(() => { const c = document.querySelector('#sPar .pbkconf'); return c ? c.textContent : null; });
  ok('a tap on a date asks first (confirm step), says the current save is kept and that settings and the play time of today come back with it (#4492), and changes nothing yet', !!conf && /תישמר/.test(conf) && /ההגדרות/.test(conf) && /זמן המשחק/.test(conf) && kv().gems === 50 && !HIDREQ.includes('restore'), conf);
  await A.click('#sPar .pbkno'); await sleep(100);
  ok('cancel closes the confirm step and changes nothing', await A.evaluate(() => !(document.querySelector('#sPar .pbkconf') || { textContent: '' }).textContent) && kv().gems === 50 && !HIDREQ.includes('restore'));
  await A.click('#sPar .pbk'); await A.click('#sPar .pbkyes');
  ok('confirm: the chosen version is the family save now', await until(() => kv().gems === 10 && kv().rst > 0), JSON.stringify([kv().gems, kv().rst]));
  ok('the current save was kept first (it is in the history)', HIST.length === 2 && JSON.parse(HIST[1].data).gems === 50);
  ok('this device took the restored save at once', await until(() => A.evaluate(() => window.OREN.save.gems === 10)));
  await until(() => A.evaluate(() => document.querySelectorAll('#sPar .pbk').length === 2));
  const items2 = await A.evaluate(() => [...document.querySelectorAll('#sPar .pbk')].length);
  const msg = await A.evaluate(() => (document.querySelector('#sPar .pbkmsg') || {}).textContent || '');
  ok('the list now holds the kept save too, and the panel says it was restored', items2 === 2 && /שוחזר/.test(msg), msg);

  // ---------- the device that holds the newer save does not write over it ----------
  const before = REFUSED;
  await B.evaluate(() => { const O = window.OREN; O.save.gems = 51; O.save.s['add-0-1'] = 2; O.persist(); });   // its own change, made on top of the newer save
  ok('the device with the newer save takes the restored one at its next sync (nothing it holds comes back)', await until(() => B.evaluate(() => window.OREN.save.gems === 10 && window.OREN.save.s['add-0-0'] === 1 && !window.OREN.save.s['add-0-1'])), await B.evaluate(() => JSON.stringify([window.OREN.save.gems, window.OREN.save.s])));
  await sleep(1500);
  ok('the family save is still the restored one after that device synced', kv().gems === 10 && kv().s['add-0-0'] === 1 && kv().rst === RST, JSON.stringify([kv().gems, kv().s]));
  await B.evaluate(() => { window.OREN.save.gems = 12; window.OREN.persist(); });
  ok('after taking it, that device saves on as usual', await until(() => kv().gems === 12 && kv().rst === RST), JSON.stringify([kv().gems, kv().rst]));
  // an upload from a page that never saw the restore (what an old tab does): refused, restored stays
  await B.evaluate(async () => { await fetch('/api/save/a0a0a0a0a0a0a0a0a0a0a0a0a0a0a0a0', { method: 'PUT', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ v: 4, gems: 99, ft: { gems: Date.now() } }) }); });
  ok('an upload that never saw the restore is refused, the saved one stays', kv().gems === 12 && REFUSED > before, String(REFUSED));

  // ---------- undo from the same place ----------
  await A.evaluate(() => window.TAL.parentPanel('back')); await until(() => A.evaluate(() => document.querySelectorAll('#sPar .pbk').length >= 2));
  const keptIdx = await A.evaluate(() => [...document.querySelectorAll('#sPar .pbk')].map(e => e.dataset.h));
  const keptH = HIST.find(x => JSON.parse(x.data).gems === 50).h;
  await A.click('#sPar .pbk[data-h="' + keptH + '"]'); await A.click('#sPar .pbkyes');
  ok('undo: the save from before the restore is back (same place, same steps)', await until(() => kv().gems === 50 && kv().rst === RST), JSON.stringify([kv().gems, keptIdx]));
  ok('undo reaches the other device too', await until(() => B.evaluate(() => window.OREN.save.gems === 50)));

  // ---------- #5772 a backup import on one device reaches the other, and what is played there afterwards is kept (then the same for a full reset) ----------
  const sync = p => p.evaluate(() => window.OREN.famNow());
  const same = n => until(async () => kv().gems === n && kv().rst === RST && (await Promise.all([A, B].map(p => p.evaluate(() => [window.OREN.save.gems, window.OREN.save.rst])))).every(x => x[0] === n && x[1] === RST));
  const see = async () => JSON.stringify([kv().gems, await A.evaluate(() => window.OREN.save.gems), await B.evaluate(() => window.OREN.save.gems), RAISED]);
  // each page has its own test clock (it starts when the page loads): a change counts as newer only once that page's clock has passed the last stored change
  const late = p => until(async () => (await p.evaluate(() => [Date.now(), +(window.OREN.save.ft || {}).gems || 0])).every((x, i, a) => a[0] > Math.max(a[1], +((kv().ft || {}).gems) || 0)), 60000);
  const play = async (p, n) => { await late(p); await p.evaluate(n => { window.OREN.save.gems = n; window.OREN.persist(); }, n); await until(() => kv().gems === n); };
  await sync(A); await sync(B); const nH = HIST.length;
  await A.evaluate(() => window.TAL.parentPanel('set')); await A.waitForSelector('#sPar .pta', { state: 'attached' });
  await A.evaluate(() => { const o = JSON.parse(JSON.stringify(window.OREN.save)); o.gems = 7; o.s = {}; document.querySelector('#sPar .pta').value = JSON.stringify(o); [...document.querySelectorAll('#sPar button')].find(b => b.textContent.includes('שחזור מגיבוי')).click(); });
  ok('import: the backup is the family save, the one from before is kept in the list', await until(() => kv().gems === 7 && !kv().s['add-0-0']) && HIST.length === nH + 1 && JSON.parse(HIST[nH].data).gems === 50, await see());
  await sync(B); ok('import: the other device takes it', await same(7), await see());
  await play(B, 14); await sync(A); ok('import: what is played on the other device afterwards is kept, both are equal', await same(14), await see());
  await play(A, 15); await sync(B); ok('import: the importing device saves on as usual', await same(15), await see());
  await A.evaluate(() => window.OREN.resetAll({})); await until(() => kv().gems === 0); await sync(B); ok('full reset: the other device takes it', await same(0), await see());
  await play(B, 3); await sync(A); ok('full reset: what is played on the other device afterwards is kept, both are equal', await same(3), await see());
  // twice: with the page clock as it is, then with this device's clock a day ahead (its own stamp is then higher than the one the server gives)
  for (const [clock, ahead, n] of [['page clock as it is', 0, 9], ['clock ahead of the server', 86400000, 11]]) {
    if (ahead) await A.evaluate(ms => { const now = Date.now.bind(Date); Date.now = () => now() + ms; }, ahead);
    LOSE = 1; await A.evaluate(() => window.OREN.resetAll({})); await until(() => DOWN === 1);
    ok('a reset whose answer is lost (' + clock + '): it is stored, this device does not know it yet', kv().gems === 0 && await A.evaluate(r => window.OREN.save.rst !== r, RST), await see());
    const lateA = await late(A); await A.evaluate(n => { window.OREN.save.gems = n; window.OREN.persist(); }, n); await sleep(200);
    const R0 = RST; DOWN = 0; await until(async () => { await sync(A); return kv().gems === n; }); await sync(B);
    ok('a reset whose answer is lost (' + clock + '): what was played before the next sync is kept, it is not stored twice, both are equal', lateA && await same(n) && RST === R0, await see());
  }
  ok('no upload tried to raise the stamp by itself', RAISED === 0, String(RAISED));

  // ---------- #6419 versions saved in the same minute (or the same second) are told apart, on the list and in the question ----------
  const M = new Date(2026, 0, 5, 14, 7).getTime(), twins = [M + 5000, M + 40000, M + 50000, M + 50000].map(at => ({ h: NEXTH++, at, data: JSON.stringify({ v: 4, gems: 1 }) }));
  HIST.push(...twins);
  await A.evaluate(() => window.TAL.parentPanel('back')); await until(() => A.evaluate(n => document.querySelectorAll('#sPar .pbk').length === n, HIST.length));
  const labels = [], asked = [];
  for (const t of twins) {
    const sel = '#sPar .pbk[data-h="' + t.h + '"]', label = (await A.textContent(sel)).trim(); labels.push(label);
    await A.click(sel); asked.push((await A.textContent('#sPar .pbkconf')).includes(label + '?'));
  }
  ok('#6419 earlier versions of one minute have different labels on the list', new Set(labels).size === 4, JSON.stringify(labels));
  ok('#6419 the confirm question names the label that was tapped', asked.every(Boolean), JSON.stringify(asked));

  // #5828 start an independent family with progress and no restore stamp on either device.
  await A.context().close(); await B.context().close();
  RST = 0; HIST.length = 0;
  KV = JSON.stringify({ v: 4, gems: 0, s: { 'add-0-0': 3 } });
  const C = await mk({ viewport: { width: 1366, height: 768 } });
  const D = await mk({ viewport: { width: 1366, height: 768 } });
  const pages = [C, D];
  const unstamped = p => p.evaluate(() => {
    const s = window.OREN.save;
    return !s.rst && s.s['add-0-0'] === 3;
  });
  ok('both devices and the family start with unstamped progress', !kv().rst && (await Promise.all(pages.map(unstamped))).every(Boolean));
  await C.evaluate(() => window.TAL.parentPanel('prog'));
  const fullReset = C.locator('#sPar button').filter({ hasText: 'איפוס כל ההתקדמות' });
  await fullReset.evaluate(button => { button.click(); button.click(); });
  await sync(C);
  const reset = await until(() => kv().rst > 0 && !kv().s['add-0-0']);
  await D.evaluate(() => window.OREN.famPull());
  const cleared = await Promise.all(pages.map(p => p.evaluate(() =>
    [window.OREN.save, JSON.parse(localStorage.getItem('oren4-v1'))].every(s => s && !s.s['add-0-0'])
  )));
  ok('a full reset of unstamped progress clears both devices and their browser saves', reset && cleared.every(Boolean));
  const kept = HIST.find(h => JSON.parse(h.data).s['add-0-0'] === 3);
  const listed = await C.evaluate(() => window.OREN.famHist());
  ok('the earlier versions list includes the save from before the full reset', !!kept && listed.some(h => h.h === kept.h));

  ok('no page errors', errs.length === 0, errs.slice(0, 3).join(' | '));
  console.log(res.join('\n')); const bad = res.filter(x => x.startsWith('FAIL')).length; console.log('RESULT restoreui ' + (res.length - bad) + ' ' + bad);
  await b.close(); srv.close(); process.exit(bad ? 1 : 0);
})().catch(e => { console.log(res.join('\n')); console.log('FAIL crashed — ' + (e && e.stack || e)); console.log('RESULT restoreui 0 1'); process.exit(1); });
