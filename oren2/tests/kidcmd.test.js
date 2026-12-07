// clock-ok: (#2661) dates here are relative to the same real clock the page uses (yesterday, tomorrow, now), so no calendar day is assumed
// #617: parent -> kid commands (message, reminder, skip) are shown and taken ONLY on the kid's play device, never on the device where
// the parent panel sent them; with two play devices, the one with the latest play heartbeat; the parent sees "נשלח…" -> "נועם שמע ✓".
// Two devices through a fake /api/save: A = the kid's laptop (playing), B = the parent's phone (panel open; the kid also played on it today).
const L = require('./lib');
const http = require('http'), fs = require('fs'), path = require('path'); const { chromium } = require('playwright'); const sleep = ms => new Promise(r => setTimeout(r, ms));
const PUB = path.join(L.ROOT, 'cf', 'public'); const KV = new Map();
const srv = http.createServer((q, r) => { const m = /^\/api\/save\/([a-f0-9]{32})$/.exec(q.url);
  if (m) { if (q.method === 'GET') { const v = KV.get(m[1]); r.writeHead(v ? 200 : 404, { 'content-type': 'application/json' }); return r.end(v || '{}'); }
    if (q.method === 'PUT') { let b = ''; q.on('data', c => b += c); q.on('end', () => { KV.set(m[1], b); r.end('{"ok":true}'); }); return; } }
  if (q.url.startsWith('/api/')) { r.writeHead(200, { 'content-type': 'application/json' }); return r.end('{}'); }
  const f = path.join(PUB, q.url === '/' ? 'index.html' : q.url.split('?')[0].split('#')[0]); if (fs.existsSync(f)) r.end(fs.readFileSync(f)); else { r.writeHead(404); r.end(); } }).listen(0);
const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
const until = (pg, fn, arg, ms = 8000) => pg.waitForFunction(fn, arg, { timeout: ms, polling: 100 }).then(() => true).catch(() => false);
(async () => { const b = await chromium.launch(); const errs = []; const BASE = 'http://localhost:' + srv.address().port + '/';
  /* one clock for both devices (tests/mute.js starts each page at 10:00 at its own load, so two pages would be seconds apart and
     "newer settings win" would pick the wrong device); like real devices, both read the same time */
  const d10 = new Date(); d10.setHours(+(process.env.TEST_HOUR || 10), 0, 0, 0); const OFF = d10 - Date.now();
  const sameClock = off => { const D = window.Date, R = () => Math.round(performance.timeOrigin + performance.now() + off);
    const F = function (...a) { return a.length ? new D(...a) : new D(R()); }; F.prototype = D.prototype; F.UTC = D.UTC; F.parse = D.parse; F.now = () => R(); window.Date = F; };
  const init = () => { window.__fast = true; window.__moments = false; window.__famGap = 0; window.__pcGap = 300; window.__skipWait = 6000; window.__health = true; window.__parPull = 400;
    /* every kid overlay this page ever shows: the message / reminder lock, the skip bubble */
    window.__kidUI = []; new MutationObserver(ms => ms.forEach(m => m.addedNodes.forEach(n => { if (n.nodeType === 1 && n.matches && n.matches('.hlock,.pdskip')) window.__kidUI.push(n.className); }))).observe(document, { childList: true, subtree: true });
    /* #1204 the parent panel's "נשלח…" lasts only until the laptop (it polls by itself) answers, so a check after a fixed sleep raced it: remember every panel text that held it */
    window.__kidTx = []; new MutationObserver(ms => ms.forEach(m => m.addedNodes.forEach(n => { if (n.nodeType === 1 && n.matches && n.matches('.pdskip')) window.__kidTx.push(n.textContent); }))).observe(document.body || document, { childList: true, subtree: true });
    window.__sent = []; new MutationObserver(() => { const p = document.getElementById('sPar'), t = p && p.textContent || ''; if (/נשלח…/.test(t) && window.__sent[window.__sent.length - 1] !== t) window.__sent.push(t); }).observe(document, { childList: true, subtree: true, characterData: true }); };
  const A = await (await b.newContext({ viewport: { width: 1366, height: 768 } })).newPage(); A.on('pageerror', e => errs.push('A ' + e.message)); A.setDefaultTimeout(8000);
  await A.addInitScript(sameClock, OFF); await A.addInitScript(init);
  await A.goto(BASE); await A.waitForFunction(() => window.OREN && window.OREN.family && window.HEALTH, null, { timeout: 20000 }); await L.noCoach(A);
  const ids = await A.evaluate(() => { const O = window.OREN, T = window.TAL, P = window.PDAY; O.save.story.intro = 1; T.S().prof = { an: 'cat', col: '#3a8fc4', love: 'art' };
    const pool = T.dailyPool(); const by = t => pool.find(id => P.topOf(id) === t && !/^ln-/.test(id));
    const ids = { r: by('readg'), e: by('explore') }; T.S().daily = { d: O.today(), t: ['math', ids.r, ids.e], done: [1, 0, 0], ch: 'math', cr: [] };
    localStorage.setItem('oren4-played', O.today()); O.persist(); O.showMap(); return ids; });
  /* he plays a mission on his laptop (the play heartbeat), then is back home */
  await A.evaluate(id => window.TAL_step(window.TAL.S().daily.t.indexOf(id)), ids.r); await sleep(400);
  await A.evaluate(() => { const c = window.DAYLOG.cur(); if (c && !c.end) window.DAYLOG.end('q'); window.OREN.showMap(); window.OREN.famNow(); }); await sleep(800);

  const B = await (await b.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true })).newPage(); B.on('pageerror', e => errs.push('B ' + e.message)); B.setDefaultTimeout(8000);
  await B.addInitScript(sameClock, OFF); await B.addInitScript(init);
  await B.goto(BASE); await B.waitForFunction(() => window.OREN && window.OREN.family && window.TAL && window.TAL.S().daily && window.HEALTH, null, { timeout: 20000 }).catch(() => { });
  await L.noCoach(B);
  /* The kid also played on the parent's phone earlier today (the same game page) */
  await B.evaluate(() => localStorage.setItem('oren4-played', window.OREN.today()));
  /* #1204 the friend's face / back button bobs (an animation): a locator click waits for it to be "stable", which under load took longer than the timeout; the in-page click is the same tap */
  const tapA = async sel => { await until(A, q => !!document.querySelector(q), sel, 8000); await A.evaluate(q => { const e = document.querySelector(q); if (e) e.click(); }, sel); };
  /* #1204 a sync redraw can leave the panel between two taps: open the tab again until the control is there */
  const openA = async (tab, sel) => { for (let k = 0; k < 4; k++) { await A.evaluate(t => window.TAL.parentPanel(t), tab); if (await until(A, q => !!document.querySelector(q), sel, 3000)) return true; } return false; };
  const pullA = () => A.evaluate(() => window.OREN.famPull()).then(() => A.evaluate(() => window.HEALTH.check())).then(() => sleep(400));
  const remSec = () => B.locator('#sPar .psec', { hasText: 'תזכורת לנועם' });
  /* #1204 any screen event on the phone (a sync redraw) already leaves the panel: then there is nothing to close; and the reminder tab is reopened if it was left */
  const exitB = async () => { await B.evaluate(() => { const b = [...document.querySelectorAll('#sPar .bigbtn')].find(x => /יציאה מלוח ההורים/.test(x.textContent)); if (b) b.click(); }); await sleep(300); await B.evaluate(() => window.HEALTH.check()); await sleep(1500); };
  const ensureRem = async () => { if (!(await B.evaluate(() => !!document.querySelector('#sPar:not([hidden]) .hmsgin')))) { await B.evaluate(() => window.TAL.parentPanel('rem')); await until(B, () => !!document.querySelector('#sPar .hmsgin'), null, 8000); } };
  const bKid = () => B.evaluate(() => window.__kidUI.slice());
  const sentArm = () => B.evaluate(() => { window.__sent = []; });
  const sentSeen = rx => B.evaluate(r => window.__sent.some(t => new RegExp(r).test(t)), rx.source);
  /* #1204 a command is on the server before the laptop pulls (a fixed sleep after the tap raced the phone's own save: debounce, busy flag, load) */
  const landed = async (needle, ms = 15000) => { const t0 = Date.now();
    while (Date.now() - t0 < ms) { if ([...KV.values()].some(v => v.includes(needle))) return true; await B.evaluate(() => window.OREN.famNow()).catch(() => { }); await sleep(100); }
    return false; };
  const landedSet = async k => landed(JSON.stringify(await B.evaluate(k => window.TAL.S().set[k], k)));

  // ---------- a typed message ----------
  await B.evaluate(() => window.TAL.parentPanel('rem')); await sleep(400);
  await remSec().locator('.pchip', { hasText: /^עכשיו$/ }).click(); await sleep(150);
  await remSec().locator('input.hmsgin').fill('אבא אוהב אותך'); await sentArm(); await remSec().locator('.hmsgsend').click(); await sleep(300);
  { const r = await B.evaluate(() => ({ m: window.TAL.S().set.rem, me: window.OREN.dev })); ok('the message carries its target (kid) and the sender\'s device id', r.m && r.m.to === 'kid' && r.m.by && r.m.by === r.me, JSON.stringify(r)); }
  ok('the parent sees "נשלח…" while it is on its way', await sentSeen(/נשלח…/), await remSec().textContent());
  await landedSet('rem'); await exitB();
  ok('the message never shows on the parent\'s phone, also after the panel is closed', !(await bKid()).length, JSON.stringify(await bKid()));
  await pullA();
  ok('the kid\'s laptop shows the message (the friend says it)', await until(A, () => (document.querySelector('.hlock.hmsg h2') || {}).textContent === 'אבא אוהב אותך', null, 4000));
  await tapA('.hlock .hface'); await sleep(300); await A.evaluate(() => window.OREN.famNow()); await sleep(600);
  await B.evaluate(() => window.TAL.parentPanel('rem')); await sleep(300);
  ok('the parent sees "נועם שמע ✓" (from his laptop, the panel follows by itself)', await until(B, () => /נועם שמע ✓/.test((document.querySelector('#sPar .hremst') || {}).textContent || ''), null, 6000),
    await remSec().textContent().catch(() => ''));

  // ---------- a reminder ----------
  await sentArm(); await remSec().locator('.bigbtn', { hasText: 'מים' }).click(); await sleep(300);
  ok('the reminder: "נשלח…" on the parent\'s phone', await sentSeen(/נשלח…/));
  await landedSet('rem'); await exitB();
  ok('the reminder never shows on the parent\'s phone', !(await bKid()).length, JSON.stringify(await bKid()));
  await pullA();
  ok('the reminder shows on the kid\'s laptop', await until(A, () => !!document.querySelector('.hlock.hrem .hk') && /מַיִם/.test(document.querySelector('.hlock.hrem h2').textContent), null, 4000));
  await tapA('.hlock .hback'); await sleep(300); await A.evaluate(() => window.OREN.famNow()); await sleep(600);
  await B.evaluate(() => window.TAL.parentPanel('rem')); await sleep(300);
  ok('the reminder: "נועם שמע ✓" on the parent\'s phone', await until(B, () => /נועם שמע ✓/.test((document.querySelector('#sPar .hremst') || {}).textContent || ''), null, 6000));

  // ---------- skip now ----------
  await A.evaluate(id => window.TAL_step(window.TAL.S().daily.t.indexOf(id)), ids.e); await sleep(500);
  await A.evaluate(() => { window.OREN.timeTick && window.OREN.timeTick(); window.OREN.famNow(); }); await sleep(600);
  await B.evaluate(() => window.TAL.parentPanel('day')); await sleep(300);
  ok('"דלג עכשיו" on the parent\'s phone while he plays', await until(B, () => !!document.querySelector('#sPar .pnow .pdskipnow'), null, 6000));
  await sentArm(); await B.locator('#sPar .pnow .pdskipnow').click(); await sleep(300);
  { const c = await B.evaluate(() => { const c = window.PDAY.cmds().filter(x => x.k === 'now').pop(); return { c, done: !!(window.OREN.save.pcA || {})[c.i], me: window.OREN.dev }; });
    // pcA is max-merged: "done" here is fine only when it came from the kid's laptop (it may sync first), never from the phone itself
    const aT = await A.evaluate(id => (window.OREN.save.pcA || {})[id] || 0, c.c.i);
    ok('the skip carries the target and the sender, and the parent\'s phone does not take it', c.c.to === 'kid' && c.c.by === c.me && (!c.done || aT > 0), JSON.stringify({ ...c, aT })); }
  ok('the parent sees "נשלח…" on the skip', await sentSeen(/נשלח…/));
  await landed(await B.evaluate(() => window.PDAY.cmds().filter(x => x.k === 'now').pop().i)); await sleep(300); await A.evaluate(() => window.OREN.famPull()); await sleep(400);
  ok('the kid\'s laptop takes the skip (waits for his answer)', await until(A, () => !!window.PDAY.pending(), null, 4000));
  await A.evaluate(id => window.OREN.emit('tq', id, true), ids.e);
  ok('the friend says "let\'s move on" on the kid\'s laptop', await until(A, () => window.__kidTx.some(t => /בּוֹא נַעֲבֹר/.test(t)), null, 8000));  /* sticky: the bubble lives 1.8 s */
  await sleep(2500); await A.evaluate(() => window.OREN.famNow()); await sleep(600);
  ok('the parent sees "נועם שמע ✓" on the skip', await until(B, () => [...document.querySelectorAll('#sPar .dllog .dl-p')].some(r => /נועם שמע ✓/.test(r.textContent)), null, 6000),
    await B.evaluate(() => [...document.querySelectorAll('#sPar .dllog .dlrow')].map(r => r.textContent).join(' | ')));
  ok('the parent\'s phone never showed a kid overlay (message, reminder, skip)', !(await bKid()).length, JSON.stringify(await bKid()));

  // ---------- two play devices: only the one with the latest play heartbeat ----------
  await B.evaluate(() => window.TAL.parentPanel('rem')); await sleep(300);
  /* #1204 the skip above leaves a timer on the laptop (after the friend's "let's move on" it starts the next mission, which writes the play heartbeat).
     Under load it fired AFTER the fake "other device" heartbeat below and put it back to this laptop. Wait until the friend's bubble is gone (that timer ran), then end what it started. */
  await until(A, () => !document.querySelector('.pdskip'), null, 15000);
  await A.evaluate(() => { const c = window.DAYLOG.cur(); if (c && !c.end) window.DAYLOG.end('q'); window.OREN.showMap(); }); await sleep(300);
  await A.evaluate(() => { window.__kidUI = []; const O = window.OREN; window.__beat0 = window.DAYLOG.beat; window.DAYLOG.beat = () => { }; /* #1204 no own timeTick heartbeat while the other device plays (a 15 s tick landing here put it back) */
    O.save.now = { id: null, t: Date.now() + 60000, s: Date.now(), dv: 'other-laptop' }; O.persist(); });
  await ensureRem();
  await remSec().locator('input.hmsgin').fill('עוד הודעה'); await remSec().locator('.hmsgsend').click(); await sleep(300); await landedSet('rem'); await exitB();
  await pullA(); await sleep(600); await A.evaluate(() => window.HEALTH.check()); await sleep(400);
  ok('he plays on another device now (newer heartbeat): this laptop does not take the message', !(await A.evaluate(() => window.__kidUI.length)) && !(await A.evaluate(() => window.TAL.S().set.rem.s)));
  await A.evaluate(() => { const O = window.OREN; window.DAYLOG.beat = window.__beat0; O.save.now = { id: null, t: Date.now() + 120000, s: Date.now(), dv: O.dev }; O.persist(); window.HEALTH.check(); }); await sleep(400);
  ok('... and takes it once its heartbeat is the latest again', await until(A, () => (document.querySelector('.hlock.hmsg h2') || {}).textContent === 'עוד הודעה', null, 4000));
  ok('no kid overlay on the parent\'s phone at all', !(await bKid()).length, JSON.stringify(await bKid()));

  // ---------- the parent uses the panel on the kid's own laptop (it holds the latest heartbeat): a reminder and a ✕ still reach it ----------
  await tapA('.hlock .hface'); await sleep(300);
  ids.c = await A.evaluate(() => { const O = window.OREN, T = window.TAL, d = T.S().daily; const id = T.dailyPool().find(x => window.PDAY.topOf(x) === 'create' && !/^ln-/.test(x) && !d.t.includes(x));
    d.t.push(id); d.done.push(0); O.persist(); window.__kidUI = []; return id; });
  /* #1204 the added mission is on the server first and still on the path (an old pull of the phone's copy of the day could drop it on the laptop) */
  for (let k = 0; k < 20; k++) { await A.evaluate(id => { const d = window.TAL.S().daily; if (!d.t.includes(id)) { d.t.push(id); d.done.push(0); window.OREN.persist(); } return window.OREN.famNow(); }, ids.c);
    if (await A.evaluate(id => window.TAL.S().daily.t.includes(id), ids.c) && [...KV.values()].some(v => v.includes('"daily"') && JSON.parse(v).daily.t.includes(ids.c))) break; await sleep(300); }
  await openA('rem', '#sPar .pchip');
  const remA = () => A.locator('#sPar .psec', { hasText: 'תזכורת לנועם' });
  await remA().locator('.pchip', { hasText: /^עכשיו$/ }).click(); await sleep(150);
  await remA().locator('.bigbtn', { hasText: 'מים' }).click(); await sleep(300);
  await openA('day', '#sPar .pdplan .tdx');
  const nmR = await A.evaluate(id => window.TAL.stepName(id), ids.c);
  await A.locator('#sPar .pdplan', { hasText: nmR }).last().locator('.tdx').click(); await until(A, () => window.PDAY.cmds().some(x => x.k === 'drop'), null, 8000); await sleep(100);
  { const r = await A.evaluate(() => { const c = window.PDAY.cmds().filter(x => x.k === 'drop').pop(); return { c, done: !!(window.OREN.save.pcA || {})[c && c.i], me: window.OREN.dev, ui: window.__kidUI.length }; });
    ok('panel open on his laptop: the reminder waits (no overlay over the panel), the command is from this device', r.c && r.c.by === r.me && !r.ui, JSON.stringify(r)); }
  await A.locator('#sPar .bigbtn', { hasText: 'יציאה מלוח ההורים' }).click(); await sleep(400); await A.evaluate(() => window.HEALTH.check());
  ok('panel closed on his laptop: the reminder shows there', await until(A, () => !!document.querySelector('.hlock.hrem .hk') && /מַיִם/.test(document.querySelector('.hlock.hrem h2').textContent), null, 4000));
  ok('... and the ✕ is applied there (the mission is off today)', await until(A, id => { const d = window.TAL.S().daily, c = window.PDAY.cmds().filter(x => x.k === 'drop').pop();
    return !!(window.OREN.save.pcA || {})[c.i] && !d.t.some((x, n) => x === id && !d.done[n]); }, ids.c, 4000));
  ok('his laptop keeps its play heartbeat after the panel', await A.evaluate(() => { window.DAYLOG.beat(); return window.OREN.save.now.dv === window.OREN.dev; }));

  // ---------- #648 "יום חדש": a done plan + the command -> a new path of missions not done today, on the kid's device only ----------
  await tapA('.hlock .hback'); await sleep(300);
  const before = await A.evaluate(() => { const O = window.OREN, T = window.TAL, d = T.dailyEnsure(); d.done = d.done.map(() => 1); d.claimed = 1; O.persist(); O.showMap();
    window.__tracked = []; const tr = O.track; O.track = function (k, ...a) { window.__tracked.push(k); return tr.call(this, k, ...a); };
    const did = [...new Set([...d.t, ...window.DAYLOG.rows(O.today()).filter(e => !(e[7] && (e[7].k === 'drop' || e[7].k === 'off'))).map(e => e[1])])].filter(x => x !== 'math');
    window.__kidUI = []; window.__kidTx = []; new MutationObserver(ms => ms.forEach(m => m.addedNodes.forEach(n => { if (n.nodeType === 1 && n.matches && n.matches('.pdskip')) window.__kidTx.push(n.textContent); }))).observe(document.body, { childList: true });
    return { did, stars: O.totalStars(), gems: O.save.gems | 0, n: d.t.length }; });
  await A.evaluate(() => window.OREN.famNow()); await sleep(600);
  const bDaily0 = await B.evaluate(() => { window.__kidUI = []; window.__tracked = []; const tr = window.OREN.track; window.OREN.track = function (k, ...a) { window.__tracked.push(k); return tr.call(this, k, ...a); }; return JSON.stringify(window.TAL.S().daily); });
  await B.evaluate(() => window.TAL.parentPanel('day')); await sleep(400);
  const nd = B.locator('#sPar .bigbtn', { hasText: 'יום חדש' });
  ok('the parent day view has one "יום חדש" button', (await nd.count()) === 1);
  await sentArm(); await nd.click(); await sleep(300);
  { const r = await B.evaluate(() => { const c = window.PDAY.cmds().filter(x => x.k === 'new').pop(); return { c, me: window.OREN.dev }; });
    ok('the new-day command is for the kid\'s device and carries the sender', r.c && r.c.to === 'kid' && r.c.by === r.me, JSON.stringify(r)); }
  ok('the parent sees "יום חדש · נשלח…" in today\'s timeline', await sentSeen(/יום חדש[^]*נשלח…/));
  await landed(await B.evaluate(() => window.PDAY.cmds().filter(x => x.k === 'new').pop().i)); await exitB();
  /* B never runs newDay itself: it has no overlay and never fires the 'newday' event (O.track runs only where the command is taken).
     The day-log LINE may reach B legitimately: the kid's laptop polls by itself (__famGap=0), can take the command while B waits, and
     its log line syncs back to B (the root cause of the old flake: it asserted "no newday row on B" against that sync, #1204). */
  ok('the parent\'s phone does not take the new day (no overlay, never ran the new day itself)', !(await bKid()).length && !(await B.evaluate(() => (window.__tracked || []).includes('newday'))), JSON.stringify(await bKid()));
  await pullA();
  ok('the kid\'s laptop: the friend says "יוֹם חָדָשׁ, מַסָּע חָדָשׁ!"', await until(A, () => window.__kidTx.some(t => /יוֹם חָדָשׁ, מַסָּע חָדָשׁ!/.test(t)), null, 4000));
  { const r = await A.evaluate(() => { const O = window.OREN, d = window.TAL.S().daily, o = d.bs | 0;
      return { t: d.t.slice(o), open: d.done.slice(o).filter(x => !x).length, openNM: d.done.slice(o).filter((x, i) => !x && d.t[o + i] !== 'math').length, stars: O.totalStars(), gems: O.save.gems | 0, ev: (window.__tracked || []).includes('newday'),
        row: window.DAYLOG.rows(O.today()).some(e => e[1] === 'newday'), map: !document.querySelector('#sHome').hidden }; });
    /* #1603: 'math' repeats and is the one mission the same-day merge (#1594 dailyApply) may mark done from the old path when the new path happens to hold it; every other mission must be open */
    ok('a new path with open missions starts at once', r.t.length >= 3 && r.openNM === r.t.filter(x => x !== 'math').length && r.open >= r.t.length - r.t.filter(x => x === 'math').length && r.map, JSON.stringify(r));
    ok('none of its missions was done today', !r.t.some(x => before.did.includes(x)), JSON.stringify({ t: r.t, did: before.did }));
    ok('stars and gems unchanged', r.stars === before.stars && r.gems === before.gems, JSON.stringify({ r, before }));
    ok('a play log event and a day log line on his laptop', r.ev && r.row, JSON.stringify(r)); }
  await sleep(2500); await A.evaluate(() => window.OREN.famNow()); await sleep(600);
  await B.evaluate(() => window.TAL.parentPanel('day')); await sleep(300);
  ok('the parent\'s timeline shows "יום חדש" with "נועם שמע ✓"', await until(B, () => [...document.querySelectorAll('#sPar .dllog .dlrow')].some(r => /יום חדש/.test(r.textContent) && /נועם שמע ✓/.test(r.textContent)), null, 6000),
    await B.evaluate(() => [...document.querySelectorAll('#sPar .dllog .dlrow')].map(r => r.textContent).join(' | ')));
  ok('no kid overlay on the parent\'s phone after the new day', !(await bKid()).length, JSON.stringify(await bKid()) + ' ' + bDaily0.length);
  // ---------- #617 (28 Nov): a tap on the phone never makes the laptop speak or act ----------
  await A.evaluate(() => { window.__kidUI = []; window.OREN.showMap(); }); await sleep(800);
  await A.evaluate(() => { window.__syn = 0; window.OREN.on('synced', () => window.__syn++); window.__cancels = 0;
    const fake = { speaking: false, pending: false, speak() { }, cancel() { window.__cancels++; }, getVoices() { return []; }, onvoiceschanged: null, addEventListener() { } };
    Object.defineProperty(window, 'speechSynthesis', { value: fake, configurable: true }); window.__fast = false; });
  await sleep(1200);
  const said0 = await A.evaluate(() => { window.__cancels = 0; return window.__autoSaid || 0; });
  /* The kid (or the parent) taps on the phone: a mission's gems and a sound setting change there, and the phone syncs */
  await B.evaluate(() => { const O = window.OREN; O.addGems(3); O.save.set.vol = (O.save.set.vol | 0) === 1 ? 2 : 1; O.persist(); O.famNow(); }); await sleep(800);
  /* #1204 pull until the phone's change has landed (one fixed pull raced the phone's own save) */
  for (let i = 0; i < 25; i++) { await B.evaluate(() => window.OREN.famNow()).catch(() => { }); await pullA(); if ((await A.evaluate(() => window.__syn)) > 0) break; await sleep(400); }
  await sleep(1500);
  { const r = await A.evaluate(s0 => ({ syn: window.__syn, said: (window.__autoSaid || 0) > s0, cancels: window.__cancels, home: !document.querySelector('#sHome').hidden, kid: window.__kidUI.slice() }), said0);
    await A.evaluate(() => { window.__fast = true; });
    ok('a tap on the phone reaches the laptop (synced)', r.syn > 0, JSON.stringify(r) + ' ' + JSON.stringify({ a: await A.evaluate(() => ({ vol: window.OREN.save.set.vol, g: window.OREN.save.gems, t: window.OREN.save.t, st: window.OREN.save.setT })), b: await B.evaluate(() => ({ vol: window.OREN.save.set.vol, g: window.OREN.save.gems, t: window.OREN.save.t, st: window.OREN.save.setT })) }));
    ok('the laptop does not speak because of a tap on the phone', !r.said, JSON.stringify(r));
    ok('the laptop does not stop its own speech or change screen because of a tap on the phone', !r.cancels && r.home && !r.kid.length, JSON.stringify(r)); }
  // ---------- #1451: a change from another device redraws home, silently, with no console error (O.quiet was called but did not exist) ----------
  { const ce = []; const lis = m => { if (m.type() === 'error') ce.push(m.text()); }; A.on('console', lis);
    const r = await A.evaluate(async () => { const O = window.OREN; O.showMap(); await new Promise(r => setTimeout(r, 300));
      const mk = document.createElement('i'); mk.id = 'mk1451'; document.querySelector('#sHome').appendChild(mk); window.__cancels = 0; const s0 = window.__autoSaid || 0;
      O.emit('synced'); await new Promise(r => setTimeout(r, 400));
      return { redrawn: !document.getElementById('mk1451'), home: !document.querySelector('#sHome').hidden, cancels: window.__cancels, said: (window.__autoSaid || 0) > s0, fn: typeof O.quiet }; });
    A.off('console', lis);
    ok('#1451 a synced event on home redraws it (no console error)', r.redrawn && r.home && r.fn === 'function' && !ce.some(t => /quiet/.test(t)), JSON.stringify(r) + ce.join('|'));
    ok('#1451 the redraw is silent: no cut of the voice, no new line spoken', !r.cancels && !r.said, JSON.stringify(r)); }
  // ---------- #746: the same, with a mission done on the phone, while the laptop is on a mission screen (not home) ----------
  await A.evaluate(id => { window.__fast = true; window.TAL_step(window.TAL.S().daily.t.indexOf(id)); }, ids.e); await sleep(600);
  await A.evaluate(() => { window.__fast = false; window.__kidUI = []; window.__cancels = 0; window.__scr = document.querySelector('.screen:not([hidden])') && document.querySelector('.screen:not([hidden])').id; window.__syn = 0; });
  const said1 = await A.evaluate(() => window.__autoSaid || 0);
  await B.evaluate(() => { const O = window.OREN, d = window.TAL.S().daily, i = d.done.findIndex(x => !x); if (i >= 0) d.done[i] = 1; O.addGems(2); O.persist(); O.famNow(); }); await sleep(800);
  await pullA(); await sleep(1500);
  { const r = await A.evaluate(s0 => ({ said: (window.__autoSaid || 0) > s0, cancels: window.__cancels, scr: (document.querySelector('.screen:not([hidden])') || {}).id, was: window.__scr, kid: window.__kidUI.slice() }), said1);
    await A.evaluate(() => { window.__fast = true; });
    ok('a mission done on the phone: the laptop on a mission screen stays there (no redraw to another screen)', r.scr === r.was && !r.kid.length, JSON.stringify(r));
    ok('... and does not speak or cut its speech', !r.said && !r.cancels, JSON.stringify(r)); }
  // ---------- #679 what he showed: the open parent day tab updates by itself; a parent edit right after never drops it ----------
  await B.evaluate(() => window.TAL.parentPanel('day')); await sleep(400);
  await A.evaluate(() => { window.OREN.save.set = window.OREN.save.set || {}; window.OREN.save.set.show = []; window.BW.show(); window.OREN.famNow(); }); await sleep(600);
  await B.evaluate(() => window.HEALTH.reply(3));   /* the parent edits set (a ready message) before his panel pulled the creation */
  ok('#679 the open parent day tab shows the creation by itself (live pull, no reopen)', await until(B, () => document.querySelectorAll('#sPar .bwshows .bwshow-row').length === 1, null, 10000));
  await pullA(); await sleep(600);
  { const n = x => x.evaluate(() => (window.OREN.save.set.show || []).length);
    ok('#679 a parent edit to set right after he showed does not drop the creation (kept on both devices)', await n(A) === 1 && await n(B) === 1, (await n(A)) + ' ' + (await n(B))); }
  // ---------- #659 pause / resume from the parent panel: only the kid's laptop obeys, saved first, "עצור ✓" only after it confirmed ----------
  const SH = process.env.SHOTS_659; const shot = (pg, n) => SH ? pg.screenshot({ path: path.join(SH, n + '.png') }) : null;
  await B.evaluate(() => window.TAL.parentPanel('rem')); await sleep(400);
  const pzSec = B.locator('#sPar .psec', { hasText: 'עצירת המשחק' });
  ok('the panel has one pause button', (await pzSec.locator('.bigbtn').count()) === 1 && /הפסקה עכשיו/.test(await pzSec.textContent()));
  await A.evaluate(() => { window.__kidUI = []; window.OREN.persist(); });
  const saveT0 = await A.evaluate(() => JSON.stringify(window.OREN.save).length);
  await A.evaluate(() => window.OREN.pauseOn()); await sleep(200);   // #1506 the kid's own pause is on when the parent's arrives: it must become the parent's (resume works)
  await sentArm(); await pzSec.locator('.bigbtn').click(); await sleep(300);
  { const r = await B.evaluate(() => ({ m: window.TAL.S().set.pz, me: window.OREN.dev })); ok('the pause command is for the kid\'s device and carries the sender', r.m && r.m.on === 1 && r.m.to === 'kid' && r.m.by === r.me && !r.m.ok, JSON.stringify(r)); }
  ok('the panel says "נשלח…", not "עצור", before the device confirmed', await sentSeen(/נשלח…/));
  ok('the parent\'s phone is not paused', !(await B.evaluate(() => window.OREN.paused)));
  await landedSet('pz'); await pullA();
  ok('the kid\'s laptop shows the calm pause screen with the friend', await until(A, () => window.OREN.paused && !!document.querySelector('.pzov.remote .hav svg') && !document.querySelector('.pzov.remote button'), null, 4000));
  ok('progress was saved before the pause (save kept, local copy written)', await A.evaluate(n => Object.keys(localStorage).some(k => { const v = localStorage.getItem(k) || ''; return v[0] === '{' && v.length >= n * 0.9; }), saveT0));   // #1542 the PERSISTED copy, not the in-memory one
  await shot(A, 'pause-laptop-1366x768');
  { const vp = A.viewportSize(); await A.setViewportSize({ width: 390, height: 844 }); await sleep(300);   // #1506 the pause screen on a phone
    ok('the pause screen fills a phone screen, calm (friend, no button)', await A.evaluate(() => { const o = document.querySelector('.pzov.remote'), r = o && o.getBoundingClientRect(); return !!r && r.width >= innerWidth - 1 && r.height >= innerHeight - 1 && !!o.querySelector('.hav svg') && !o.querySelector('button'); }));
    await shot(A, 'pause-phone-390x844'); await A.setViewportSize(vp); await sleep(200); }
  await sleep(500); await A.evaluate(() => window.OREN.famNow()); await sleep(600);
  await A.evaluate(() => { window.OREN.showMap(); window.__pzSeen = 0; const f = () => { if (!window.OREN.paused || !document.querySelector('.pzov.remote')) window.__pzSeen++; }; window.__pzIv = setInterval(f, 20); window.OREN.emit && window.OREN.emit('synced'); });
  await sleep(1500);
  ok('a sync / screen change (home redraw) never lifts the parent\'s pause (no flash)', (await A.evaluate(() => { clearInterval(window.__pzIv); return window.__pzSeen; })) === 0);
  ok('the panel shows "המשחק עצור ✓" after the device confirmed (it follows by itself)', await until(B, () => /המשחק עצור ✓/.test((document.querySelector('#sPar .hpzst') || {}).textContent || ''), null, 6000), await pzSec.textContent().catch(() => ''));
  await shot(B, 'panel-phone-390x844');
  ok('still not paused on the parent\'s phone', !(await B.evaluate(() => window.OREN.paused)));
  await pzSec.locator('.bigbtn').click(); await sleep(300); await landedSet('pz');
  await pullA();
  ok('resume: the kid\'s laptop is playing again', await until(A, () => !window.OREN.paused && !document.querySelector('.pzov'), null, 4000));
  await sleep(500); await A.evaluate(() => window.OREN.famNow()); await sleep(600);
  ok('the panel is back to "המשחק פועל"', await until(B, () => /המשחק פועל/.test((document.querySelector('#sPar .hpzst') || {}).textContent || ''), null, 6000));
  ok('no page errors', !errs.length, errs.join(' | '));
  await b.close(); srv.close();
  console.log(res.join('\n')); const f = res.filter(x => x.startsWith('FAIL')).length; console.log('RESULT kidcmd', res.length - f, f); process.exit(f ? 1 : 0);
})().catch(e => { console.log(res.join('\n')); console.error(String(e).slice(0, 300)); console.log('RESULT kidcmd 0 1'); process.exit(1); });

