// clock-ok: (#2661) dates here are relative to the same real clock the page uses (yesterday, tomorrow, now), so no calendar day is assumed
// #1727 lock request: the game asks the parent (lock / don't lock / nudge), no answer = no lock; two devices (A = kid laptop, B = parent phone).
// (setup copied from kidcmd) #617: parent -> kid commands (message, reminder, skip) are shown and taken ONLY on the kid's play device, never on the device where
// the parent panel sent them; with two play devices, the one with the latest play heartbeat; the parent sees "נשלח…" -> "נועם שמע ✓".
// Two devices through a fake /api/save: A = the kid's laptop (playing), B = the parent's phone (panel open; the kid also played on it today).
const L = require('./lib');
const http = require('http'), fs = require('fs'), path = require('path'); const { chromium } = require('playwright'); const sleep = ms => new Promise(r => setTimeout(r, ms));
const PP = { sub: [], unsub: [], ask: [], keyAsked: 0 };
const PUB = path.join(L.ROOT, 'cf', 'public'); const KV = new Map();
const srv = http.createServer((q, r) => { const m = /^\/api\/save\/([a-f0-9]{32})$/.exec(q.url);
  if (m) { if (q.method === 'GET') { const v = KV.get(m[1]); r.writeHead(v ? 200 : 404, { 'content-type': 'application/json' }); return r.end(v || '{}'); }
    if (q.method === 'PUT') { let b = ''; q.on('data', c => b += c); q.on('end', () => { KV.set(m[1], b); r.end('{"ok":true}'); }); return; } }
  if (q.url.startsWith('/api/pp/')) { let b = ''; q.on('data', c => b += c); q.on('end', () => { let j = {}; try { j = JSON.parse(b || '{}'); } catch (e) { }
      const m2 = /^\/api\/pp\/([a-f0-9]{32})\/(sub|unsub|ask)$/.exec(q.url);
      if (q.url === '/api/pp/key') PP.keyAsked++; else if (m2) PP[m2[2]].push(j);
      r.writeHead(200, { 'content-type': 'application/json' }); r.end(JSON.stringify(q.url === '/api/pp/key' ? { key: 'QUJDREVGR0g' } : { ok: true })); }); return; }
  if (q.url.startsWith('/api/')) { r.writeHead(200, { 'content-type': 'application/json' }); return r.end('{}'); }
  const pn = q.url.split('?')[0].split('#')[0]; const f = path.join(PUB, pn === '/' ? 'index.html' : pn); if (fs.existsSync(f)) r.end(fs.readFileSync(f)); else { r.writeHead(404); r.end(); } }).listen(0);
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

  /* the parent's phone: a stub push stack (a real subscription needs https + a push service) */
  await B.addInitScript(() => { const subs = { cur: null }; const reg = { pushManager: { getSubscription: async () => subs.cur, subscribe: async () => (subs.cur = { endpoint: 'https://push.example/abc123def', unsubscribe: async () => { subs.cur = null; return true; } }) } };
    Object.defineProperty(navigator, 'serviceWorker', { value: { register: async () => reg, ready: Promise.resolve(reg) }, configurable: true });
    window.PushManager = window.PushManager || function () { }; window.Notification = { permission: 'default', async requestPermission() { return this.permission = 'granted'; } }; });
  await B.reload(); await B.waitForFunction(() => window.OREN && window.OREN.family && window.TAL && window.TAL.S().daily && window.HEALTH, null, { timeout: 20000 }).catch(() => { }); await L.noCoach(B);
  await B.evaluate(() => localStorage.setItem('oren4-played', window.OREN.today()));
  const kidLock = () => A.evaluate(() => ({ t: [...document.querySelectorAll('.tlock h2')].map(x => x.textContent), h: [...document.querySelectorAll('.hlock h2')].map(x => x.textContent) }));
  const noLock = async () => { const k = await kidLock(); return !k.t.length && !k.h.length; };
  const pullAll = async () => { await A.evaluate(() => window.OREN.famPull()); await sleep(300); };
  const aMenu = async () => { await A.evaluate(() => { window.OREN.showMap(); }); await sleep(250); await A.evaluate(() => window.HEALTH.check()); await sleep(300); };
  /* #6153 the requests are joined by id, so a reset clears every copy (both pages and the shared save); an upload still on its way can bring them back: looked at again */
  const clearLq = () => { window.TAL.S().set.lq = { q: [] }; };
  const reset = async () => { for (let k = 0; k < 6; k++) {
      await A.evaluate(() => { document.querySelectorAll('.hlock,.tlock').forEach(e => e.remove()); document.body.classList.remove('hlocked', 'tlocked'); });
      await A.evaluate(clearLq);
      for (const [id, v] of KV) { const j = JSON.parse(v); if (j.set && j.set.lq) { j.set.lq = { q: [] }; KV.set(id, JSON.stringify(j)); } }
      await A.evaluate(() => { window.OREN.persist(); window.OREN.save.setT = Date.now(); return window.OREN.famNow(); }); await sleep(100);
      await B.evaluate(clearLq); await B.evaluate(() => window.OREN.famPull()); await sleep(100);   /* the laptop's settings are the newest: the phone takes them whole */
      if (!kvLq().length && !(await lqs()).length && !(await lqs(B)).length) return; }
    ok('test setup: every copy of the requests is empty after a reset', false); };
  const ask = x => A.evaluate(x => window.HEALTH.lockAsk(x), x);
  const lqs = (pg = A) => pg.evaluate(() => window.HEALTH.lq().map(q => ({ i: q.i, x: q.x, a: q.a, k: q.k })));
  const kvSet = () => ([...KV.values()].map(v => JSON.parse(v)).find(j => j.set) || { set: {} }).set, kvLq = () => (kvSet().lq || {}).q || [];
  /* B answers through the day view (its three buttons); returns after the answer is on the server */
  const bAnswer = async (what) => { await B.evaluate(() => window.TAL.parentPanel('day')); await until(B, () => !!document.querySelector('#sPar .hlqrow'), null, 8000);
    await B.locator('#sPar .hlq-' + what).first().click(); await sleep(200); await B.evaluate(() => window.OREN.famNow()); await sleep(500); await exitB(); };
  await reset(); await sleep(600);

  // ---------- 1. the hook: one request, a push to the parent, never a lock ----------
  ok('the hook takes a reason and returns true (a request was opened)', await ask('15 דק׳ ארקייד'));
  { const q = await lqs(); ok('the request is in the synced settings with its reason and no answer', q.length === 1 && q[0].x === '15 דק׳ ארקייד' && !q[0].a, JSON.stringify(q)); }
  ok('the parent\'s phone is pushed once, with the reason', await until(A, () => true, null, 100) && await (async () => { const t0 = Date.now(); while (Date.now() - t0 < 4000 && !PP.ask.length) await sleep(100); return PP.ask.length === 1 && PP.ask[0].x === '15 דק׳ ארקייד' && !!PP.ask[0].i; })(), JSON.stringify(PP.ask));
  ok('at most one open request: a second reason is refused while the first waits', (await ask('סיים 6 משימות')) === false && (await lqs()).length === 1 && PP.ask.length === 1);
  await aMenu(); await A.evaluate(() => { const q = window.HEALTH.lq()[0]; q.t -= 10 * 60000; }); await aMenu(); await sleep(1500); await aMenu();
  ok('no answer: the kid is never locked (screens, checks, time)', await noLock(), JSON.stringify(await kidLock()));
  ok('no answer: the request stays unanswered, nothing was acted on', (await lqs())[0].a === 0 || !(await lqs())[0].a);
  await A.evaluate(() => { window.HEALTH.lq()[0].t -= 3 * 3600e3; });
  ok('an unanswered request older than 2 hours is no longer "open": the next one may ask', await ask('סיים 6 משימות'));
  ok('the parent\'s phone never asks for itself (the hook works only on the kid\'s play device)', (await B.evaluate(() => window.HEALTH.lockAsk('בדיקה'))) === false);

  // ---------- 2. the day cap and "the same reason not again today" ----------
  await reset(); await sleep(400); PP.ask.length = 0;
  await ask('א'); await A.evaluate(() => window.HEALTH.lqAnswer(window.HEALTH.lq()[0].i, 'no'));
  ok('after "לא לנעול" the same reason is not asked again today', (await ask('א')) === false);
  ok('another reason can be asked', await ask('ב')); await A.evaluate(() => window.HEALTH.lqAnswer(window.HEALTH.lq()[1].i, 'nudge'));
  ok('a third request the same day', await ask('ג')); await A.evaluate(() => window.HEALTH.lqAnswer(window.HEALTH.lq()[2].i, 'no'));
  ok('the daily cap: no fourth request today', (await ask('ד')) === false && (await lqs()).length === 3, JSON.stringify(await lqs()));
  ok('a request of another day does not count against today', await (async () => { await A.evaluate(() => { window.HEALTH.lq().forEach(q => { q.d = '2000-01-01'; q.t -= 9e9; }); }); return ask('ה'); })());

  // ---------- 3. the three answers act on the kid page (two pages) ----------
  await reset(); await sleep(400); await ask('20 דק׳ ארקייד'); await A.evaluate(() => window.OREN.famNow()); await sleep(600); await pullAll();
  await B.evaluate(() => window.OREN.famPull()); await sleep(500);
  await B.evaluate(() => window.TAL.parentPanel('day')); await until(B, () => !!document.querySelector('#sPar .hlqrow'), null, 8000);
  { const t = await B.evaluate(() => document.querySelector('#sPar .hlqrow').textContent); ok('the parent day view lists the open request with its reason', /20 דק׳ ארקייד/.test(t), t); }
  ok('the three buttons: לנעול / לא לנעול / לנדנד', await B.evaluate(() => ['lock', 'no', 'nudge'].map(a => (document.querySelector('#sPar .hlq-' + a) || {}).textContent).join('|')) === 'לנעול|לא לנעול|לנדנד');
  await exitB(); await bAnswer('no'); await landed('"a":"no"'); await pullAll(); await aMenu();
  ok('"לא לנעול": nothing happens on the kid page', await noLock() && (await lqs())[0].a === 'no');
  ok('"לא לנעול": the same reason is not asked again today', (await ask('20 דק׳ ארקייד')) === false);
  await B.evaluate(() => window.TAL.parentPanel('day')); await until(B, () => /לא נעלנו/.test((document.querySelector('#sPar') || {}).textContent || ''), null, 6000);
  ok('the parent day view lists the answer', await B.evaluate(() => /20 דק׳ ארקייד/.test(document.querySelector('#sPar').textContent) && /לא נעלנו/.test(document.querySelector('#sPar').textContent)));
  await exitB();

  await reset(); await sleep(400); await ask('סיים 6 משימות'); await A.evaluate(() => window.OREN.famNow()); await sleep(600); await B.evaluate(() => window.OREN.famPull()); await sleep(500);
  await bAnswer('nudge'); await landed('"a":"nudge"'); await pullAll(); await aMenu();
  { const k = await kidLock(); ok('"לנדנד": the friend says one gentle line with a "להמשיך" button, no stop screen', !k.t.length && k.h.length === 1 && k.h[0] === 'אוּלַי נְנַסֶּה מַשֶּׁהוּ אַחֵר?' && await A.evaluate(() => (document.querySelector('.hlock.hnudge .hcont') || {}).textContent === 'לְהַמְשִׁיךְ'), JSON.stringify(k)); }
  await A.locator('.hlock .hcont').click(); await sleep(500); ok('"לנדנד": "להמשיך" closes it and the game goes on', await noLock());
  await aMenu(); ok('"לנדנד": it is said once, not again', await noLock());
  ok('B (the parent\'s phone) never showed the nudge or a stop screen', await B.evaluate(() => !document.querySelector('.hlock,.tlock') && !window.__kidUI.length));

  await reset(); await sleep(400); await ask('20 דק׳ ארקייד'); await A.evaluate(() => window.OREN.famNow()); await sleep(600); await B.evaluate(() => window.OREN.famPull()); await sleep(500);
  await bAnswer('lock'); await landed('"a":"lock"'); await pullAll();
  await A.evaluate(() => { window.OREN.showMap(); }); await sleep(200);
  await until(A, () => { window.HEALTH.check(); return !!document.querySelector('.tlock h2'); }, null, 6000);
  { const k = await kidLock(); ok('"לנעול": the gentle stop screen on the kid page (positive wording, no red)', k.t.length === 1 && k.t[0] === 'עָשִׂיתָ הַרְבֵּה הַיּוֹם!', JSON.stringify(k)); }
  ok('"לנעול": B (the parent\'s phone) is never locked', await B.evaluate(() => !document.querySelector('.hlock,.tlock')));
  ok('"לנעול": the parent sees the kid heard it', await (async () => { await A.evaluate(() => window.OREN.famNow()); await sleep(600); await B.evaluate(() => window.OREN.famPull()); await B.evaluate(() => window.TAL.parentPanel('day')); return until(B, () => /נעלנו · נועם שמע ✓/.test((document.querySelector('#sPar') || {}).textContent || ''), null, 6000); })());
  await exitB();

  // ---------- 4. push subscribe / unsubscribe (stub) and a tap on the notification ----------
  await B.evaluate(() => window.TAL.parentPanel('day')); await until(B, () => !!document.querySelector('#sPar .hppbtn'), null, 8000);
  ok('one "לקבל התראות" button on the parent day view', await B.evaluate(() => document.querySelector('#sPar .hppbtn').textContent === '🔔 לקבל התראות'));
  await B.locator('#sPar .hppbtn').click(); await until(B, () => /התראות פועלות/.test((document.querySelector('#sPar .hppbtn') || {}).textContent || ''), null, 6000);
  ok('subscribe: the browser subscription goes to the server, the button says it works', PP.sub.length === 1 && PP.sub[0].endpoint === 'https://push.example/abc123def' && PP.keyAsked >= 1 && await B.evaluate(() => /פועלות/.test(document.querySelector('#sPar .hppbtn').textContent)), JSON.stringify(PP.sub));
  await B.locator('#sPar .hppbtn').click(); await until(B, () => /לקבל התראות/.test((document.querySelector('#sPar .hppbtn') || {}).textContent || ''), null, 6000);
  ok('unsubscribe: the server is told, the button is back', PP.unsub.length === 1 && PP.unsub[0].endpoint === 'https://push.example/abc123def' && await B.evaluate(() => /לקבל/.test(document.querySelector('#sPar .hppbtn').textContent)), JSON.stringify(PP.unsub));
  await exitB();
  await reset(); await sleep(400); await ask('15 דק׳ ארקייד'); await A.evaluate(() => window.OREN.famNow()); await sleep(600);
  const rid = (await lqs())[0].i;
  { const C = await (await b.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true })).newPage(); C.on('pageerror', e => errs.push('C ' + e.message)); await C.addInitScript(sameClock, OFF); await C.addInitScript(init);
    await C.goto(BASE + '?lq=no&i=' + rid); await C.waitForFunction(() => window.OREN && window.OREN.family && window.HEALTH, null, { timeout: 20000 }).catch(() => { });
    const got = await until(C, id => (window.HEALTH.lq().find(q => q.i === id) || {}).a === 'no', rid, 12000);
    ok('a tap on a notification action (/?lq=no&i=..) writes the answer once the request has synced, and cleans the address', got && await C.evaluate(() => !/lq=/.test(location.search)), String(got)); await C.context().close(); }
  // ---------- 5. #6153 a newer save from a device that has not seen a request, its answer or its "done" mark never drops it ----------
  /* the only pulls are the ones below: the laptop's own pull (every few seconds while it is locked or has a time limit) would hide the order */
  await A.evaluate(() => { window.__pullGap = 1e9; });
  const sync = async pg => { await pg.evaluate(() => window.OREN.famPull()); await sleep(150); };
  /* wait for the shared copy only, with no upload from the phone (landed() would make one) */
  const kvWait = async f => { const t0 = Date.now(); while (Date.now() - t0 < 8000) { if (f()) return true; await sleep(50); } return false; };
  const press = (sel, tx) => A.evaluate(([q, t]) => { const e = [...document.querySelectorAll(q)].find(x => x.textContent.includes(t)); if (e) e.click(); return !!e; }, [sel, tx]);
  const PW = 'test1234', login = async () => { await until(A, () => !!document.querySelector('#ov:not([hidden]) #pw1'), null, 5000);
    await A.evaluate(p => { ['#pw1', '#pw2'].forEach(q => { const e = document.querySelector(q); if (e) e.value = p; }); document.querySelector('#ov .btnrow .bigbtn:not(.plain)').click(); }, PW); };
  await A.evaluate(() => { window.OREN.showMap(); window.TAL.login(() => { window.__in = 1; }); }); await login(); await until(A, () => window.__in === 1, null, 5000);
  /* the device that "has not seen it yet" has no network meanwhile, so an upload of its own still waiting cannot bring the news early; back online it uploads its newer settings */
  const net = (pg, on) => pg.context().setOffline(!on);
  const online = async (pg, setT) => { await net(pg, true); const t0 = Date.now(); while (Date.now() - t0 < 10000 && kvSetT() < setT) { await pg.evaluate(() => window.OREN.famNow()); await sleep(50); } };
  /* the real green button "he has N more minutes", on the phone that is offline since before the laptop's news */
  const green = async () => { const r = await B.evaluate(() => { const had = window.HEALTH.lq().map(q => [q.a, q.k || 0]); window.TAL.parentPanel('time'); const b = [...document.querySelectorAll('#sPar .bigbtn')].find(x => /יש לו עוד/.test(x.textContent)); b.click(); return { had: had, setT: window.OREN.save.setT }; });
    await online(B, r.setT); await exitB(); return r.had; };
  const kvSetT = () => Math.max(0, ...[...KV.values()].map(v => +JSON.parse(v).setT || 0));
  const answered = async (x, a, off) => { await reset(); await ask(x); await kvWait(() => kvLq().length); await sync(B); if (off) await net(A, false); await B.evaluate(a => window.HEALTH.lqAnswer(window.HEALTH.lq()[0].i, a), a); await kvWait(() => (kvLq()[0] || {}).a === a); };
  const acted = async sel => { await net(B, false); await sync(A); await A.evaluate(() => window.OREN.showMap()); const y = await until(A, q => { window.HEALTH.check(); return !!document.querySelector(q); }, sel, 6000); await kvWait(() => (kvLq()[0] || {}).k); return y; };

  await answered('נעילה ראשונה', 'lock');
  { const shown = await acted('.tlock h2'), had = await green();
    ok('#6153 (setup) the laptop is locked and the phone saves a newer setting without the "done" mark', shown && had.length === 1 && had[0][0] === 'lock' && !had[0][1], JSON.stringify(had));
    await press('.tlock button', 'להורים'); await login(); await until(A, () => /להמשיך לשחק היום\?/.test(document.querySelector('#ov').textContent), null, 5000);
    await press('#ov button', 'להמשיך לשחק היום'); await A.evaluate(() => window.OREN.famNow()); await aMenu(); const k1 = await kidLock();
    for (let n = 0; n < 2; n++) { await sync(A); await B.evaluate(() => window.OREN.famNow()); await sync(A); await aMenu(); }
    const k2 = await kidLock(); ok('#6153 one press of "להמשיך לשחק היום" unlocks and the lock stays off, also after the next syncs', !k1.t.length && !k2.t.length, JSON.stringify([k1, k2])); }

  await answered('נדנוד ראשון', 'nudge');
  { const shown = await acted('.hlock.hnudge'); await A.evaluate(() => document.querySelector('.hlock .hcont').click()); const had = await green(); await sync(A); await aMenu(); await sync(A); await aMenu();
    ok('#6153 a nudge already said is not said again after a newer parent save without the mark', shown && had.length === 1 && !had[0][1] && await noLock() && (await lqs())[0].k === 1, JSON.stringify([had, await kidLock()])); }

  await reset(); await sync(B); await net(B, false); await ask('בקשה חדשה'); await kvWait(() => kvLq().length);
  { const had = await green(); await sync(A); await sync(B); const all = [await lqs(), await lqs(B), kvLq()];
    ok('#6153 a new request survives a newer parent save that does not have it yet (laptop, phone, shared copy)', !had.length && all.every(q => q.length === 1 && q[0].x === 'בקשה חדשה'), JSON.stringify([had, all])); }

  await answered('תשובה', 'no', true);
  { const before = (await lqs())[0].a; await online(A, await A.evaluate(() => { window.HEALTH.setCfg('brk', window.HEALTH.cfg().brk === 20 ? 30 : 20); return window.OREN.save.setT; })); await sync(B); await sync(A);
    const all = [await lqs(), await lqs(B), kvLq()]; ok('#6153 the parent\'s answer survives a newer save from the laptop that does not have it yet', !before && all.every(q => q.length === 1 && q[0].a === 'no'), JSON.stringify([before, all])); }

  /* both uploads read the shared copy at the same moment and the phone's lands last: the laptop's check after its upload puts the request back (as #1433 for a setting) */
  await reset(); await sync(B);
  { const old = [...KV.entries()]; await A.evaluate(() => { window.__famVerify = 700; }); await ask('בקשה במרוץ'); await kvWait(() => kvLq().length);
    for (const [id, v] of old) { const j = JSON.parse(v); if (j.set) { j.setT = kvSetT() + 1; KV.set(id, JSON.stringify(j)); } } const lost = !kvLq().length;
    ok('#6153 a request overwritten in the shared copy by a simultaneous phone upload is uploaded again', lost && await kvWait(() => kvLq().length === 1), 'lost ' + lost);
    await A.evaluate(() => { delete window.__famVerify; }); }

  /* the two lists meet: 15 older requests on each device, 12 of them different, and a request both answered (the earlier answer wins) */
  await reset();
  { const fill = ([from, a, at]) => { const t = 1e12, L = []; for (let n = from; n < from + 15; n++) L.push({ i: 'r' + n, d: '2001-09-09', t: t + n, x: 'ישן ' + n, a: 0 }); const both = L.find(x => x.i === 'r13'); both.a = a; both.at = t + at; both.by = a; window.TAL.S().set.lq = { q: L }; window.OREN.persist(); };
    await A.evaluate(fill, [0, 'nudge', 200]); await B.evaluate(fill, [12, 'no', 100]);
    await A.evaluate(() => window.OREN.famNow()); await B.evaluate(() => window.OREN.famNow()); await sync(A); await A.evaluate(() => window.OREN.famNow()); await sync(B);
    const full = pg => pg.evaluate(() => JSON.stringify(window.HEALTH.lq())), a = await full(A), b2 = await full(B), q = JSON.parse(a), two = q.find(x => x.i === 'r13') || {};
    ok('#6153 both devices and the shared copy end with the same list, the newest 20', a === b2 && a === JSON.stringify(kvLq()) && q.length === 20 && q[0].i === 'r7' && q[19].i === 'r26', JSON.stringify(q.map(x => x.i)));
    ok('#6153 two different answers: the earlier one wins, whole', two.a === 'no' && two.by === 'no' && two.at === 1e12 + 100, JSON.stringify(two));
    const st = () => Promise.all([A, B].map(p => p.evaluate(() => window.OREN.save.setT))), t1 = await st(); await sync(A); await sync(B); await A.evaluate(() => window.OREN.persist()); await B.evaluate(() => window.OREN.persist()); const t2 = await st();
    ok('#6153 a pull with nothing new does not change setT, and the lists stay the same', JSON.stringify(t1) === JSON.stringify(t2) && await full(A) === a && await full(B) === a, JSON.stringify([t1, t2])); }
  ok('no page errors', !errs.length, errs.join(' | '));
  await b.close(); srv.close();
  console.log(res.join('\n')); const f = res.filter(x => x.startsWith('FAIL')).length; console.log('RESULT lockask', res.length - f, f); process.exit(f ? 1 : 0);
})().catch(e => { console.log(res.join('\n')); console.error(String(e).slice(0, 400)); console.log('RESULT lockask 0 1'); process.exit(1); });
