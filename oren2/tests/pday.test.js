// clock-ok: (#2661) dates here are relative to the same real clock the page uses (yesterday, tomorrow, now), so no calendar day is assumed
// #359: the parent panel's day view — one day with ‹ ›, what he did (live), the plan ahead (changes reach the kid's device by sync),
// skips from the parent's phone (now · a mission · a topic · a level he knows), undo, an offline queue, no level drop, no settings on the main view.
// Two devices through a fake /api/save: A = the kid's device (desktop), B = the parent's phone (390x844).
const L = require('./lib');
const http = require('http'), fs = require('fs'), path = require('path'); const { chromium } = require('playwright'); const sleep = ms => new Promise(r => setTimeout(r, ms));
const PUB = path.join(L.ROOT, 'cf', 'public');
const serve = KV => http.createServer((q, r) => { const m = /^\/api\/save\/([a-f0-9]{32})$/.exec(q.url);
  if (m) { if (q.method === 'GET') { const v = KV.get(m[1]); r.writeHead(v ? 200 : 404, { 'content-type': 'application/json' }); return r.end(v || '{}'); }
    if (q.method === 'PUT') { let b = ''; q.on('data', c => b += c); q.on('end', () => { KV.set(m[1], b); r.end('{"ok":true}'); }); return; } }
  if (q.url.startsWith('/api/')) { r.writeHead(200, { 'content-type': 'application/json' }); return r.end('{}'); }
  const f = path.join(PUB, q.url === '/' ? 'index.html' : q.url.split('?')[0].split('#')[0]); if (fs.existsSync(f)) r.end(fs.readFileSync(f)); else { r.writeHead(404); r.end(); } }).listen(0);
const KV = new Map(), srv = serve(KV);
const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
const until = (pg, fn, arg, ms = 8000) => pg.waitForFunction(fn, arg, { timeout: ms, polling: 100 }).then(() => true).catch(() => false);
// #621: a fresh family (its own fake save server): the kid opens his first mission of the day, the parent's day view shows
// "playing now" and never "עוד לא שיחק היום" with it (day view and the health part); no heartbeat and no rows: the line is back.
async function playingNoRows(b, errs) { const KV2 = new Map(), s2 = serve(KV2); const BASE = 'http://localhost:' + s2.address().port + '/', FAM = 'a0'.repeat(16);
  const K = await (await b.newContext({ viewport: { width: 1366, height: 768 } })).newPage(); K.on('pageerror', e => errs.push('K ' + e.message));
  await K.addInitScript(() => { window.__fast = true; window.__moments = false; window.__famGap = 0; window.__pcGap = 300; });
  await K.goto(BASE); await K.waitForFunction(() => window.OREN && window.OREN.family, null, { timeout: 20000 }); await L.noCoach(K);
  await K.evaluate(() => { const O = window.OREN, T = window.TAL; O.save.story.intro = 1; T.S().prof = { an: 'cat', col: '#3a8fc4', love: 'art' }; localStorage.setItem('oren4-played', O.today()); O.persist(); O.showMap(); O.famNow(); }); await sleep(500);
  const P = await (await b.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true })).newPage(); P.on('pageerror', e => errs.push('P ' + e.message));
  await P.addInitScript(() => { window.__fast = true; window.__moments = false; window.__famGap = 0; window.__parPull = 400; });
  await P.goto(BASE); await P.waitForFunction(() => window.OREN && window.OREN.family && window.TAL, null, { timeout: 20000 }); await L.noCoach(P);
  const txt = () => P.evaluate(() => document.querySelector('#sPar').textContent);
  await P.evaluate(() => window.TAL.parentPanel('day')); await until(P, () => /עוד לא שיחק היום/.test(document.querySelector('#sPar').textContent), null, 8000);   // #1736 wait for the line, not a fixed sleep
  { const t = await txt(); ok('#621 not played yet today, no heartbeat: "עוד לא שיחק היום"', /עוד לא שיחק היום/.test(t) && !/משחק עכשיו/.test(t), t.slice(0, 160)); }
  const id = await K.evaluate(() => window.TAL.dailyPool().find(id => !/^arc-|^ln-/.test(id)));
  await K.evaluate(id => { window.TAL.ACT[id].run(() => {}); document.querySelector('#hud').hidden = false; window.OREN.timeTick(); }, id);
  const live = await until(P, () => /משחק עכשיו/.test(document.querySelector('#sPar').textContent), null, 10000);
  { const t = await txt(); ok('#621 the kid opens a mission: within 10 s "משחק עכשיו" and no "עוד לא שיחק היום"', live && !/עוד לא שיחק היום/.test(t), t.slice(0, 200)); }
  await P.evaluate(() => window.TAL.parentPanel('rem')); await sleep(300);
  { const t = await txt(); ok('#621 health part while he plays: no "עוד לא שיחק היום"', !/עוד לא שיחק היום/.test(t), t.slice(0, 200)); }
  /* he stops: no heartbeat for 10 min (stale now.t), still no finished rows -> the line is back */
  await K.close(); { let last = null; for (let k = 0; k < 30; k++) { const cur = KV2.get(FAM); if (cur === last) break; last = cur; await sleep(300); } }   /* #1736 his last save may still be on its way: let the server copy settle before it is made stale by hand */
  const stale = await P.evaluate(() => Date.now() - 10 * 60000); const sv = JSON.parse(KV2.get(FAM)); sv.now = Object.assign(sv.now || {}, { t: stale, s: stale }); KV2.set(FAM, JSON.stringify(sv));
  await P.evaluate(t => { const O = window.OREN; O.realSave.now = Object.assign(O.realSave.now || {}, { t, s: t }); const T = window.TAL; T.S().time && delete T.S().time[O.today()];
    const hd = (O.realSave.health || {})[O.today()]; if (hd) hd.dom = {}; window.TAL.parentPanel('day'); }, stale); await until(P, () => /עוד לא שיחק היום/.test(document.querySelector('#sPar').textContent) && !/משחק עכשיו/.test(document.querySelector('#sPar').textContent), null, 8000);   // #1736
  { const t = await txt(); ok('#621 stale heartbeat, no rows: "עוד לא שיחק היום" again', /עוד לא שיחק היום/.test(t) && !/משחק עכשיו/.test(t), t.slice(0, 200)); }
  await P.context().close(); await K.context().close(); s2.close(); }
// #6218: a long lesson goal in a day view row wraps inside its own column: at phone and desktop no two texts of the hour list overlap,
// the goal is whole and on the screen, and the page does not scroll sideways. Synthetic rows; the text boxes are the drawn lines of every text node.
async function longGoal(b, errs, w, hgt) { const at = `#6218 ${w}x${hgt}: `, s2 = serve(new Map()), phone = w < 700, goal = 'להבין מה קרה בתחילת הסיפור, מה קרה באמצע ומה קרה בסוף, ולספר את זה במילים שלו';
  const P = await (await b.newContext({ viewport: { width: w, height: hgt }, isMobile: phone, hasTouch: phone })).newPage(); P.on('pageerror', e => errs.push('G ' + e.message));
  await P.addInitScript(() => { window.__fast = true; window.__moments = false; });
  await P.goto('http://localhost:' + s2.address().port + '/'); await P.waitForFunction(() => window.OREN && window.TAL && window.DAYLOG && window.PDAY, null, { timeout: 20000 }); await L.noCoach(P);
  await P.evaluate(goal => { const O = window.OREN, D = window.DAYLOG, d = O.today(), t = 'הדרקון שאיבד את הכובע', id = 'story-new', other = window.TAL.dailyPool().find(i => !/^(ln|arc)-/.test(i));
    O.save.story.intro = 1; D.add(d, [1, id, 0, 1, 4, 2, 'q', { t, g: goal, lv: 3, r: 'l', ra: 2, sc: 240 }]); D.add(d, [2, id, 0, 0, 0, 0, 'q', { t, g: goal }]);
    D.add(d, [3, id, 3, 4, 4, 0, 'c', { t, g: goal, lv: 3, r: 'a' }]); D.add(d, [4, other, 0, 1, 3, 0, 'q']); D.add(d, [5, id, 0, 1, 4, 2, 'q', { t, g: 'א'.repeat(50), lv: 3, r: 'l' }]); /* one unbroken word breaks inside its column too */ O.persist(); window.TAL.parentPanel('day'); }, goal);
  await until(P, () => document.querySelectorAll('#sPar .pday .dllog .dlgoal').length === 4);
  const r = await P.evaluate(() => { const list = document.querySelector('#sPar .pday .dllog'), box = [], hit = [], W = document.documentElement.clientWidth; list.closest('details').open = true;
    const tw = document.createTreeWalker(list, NodeFilter.SHOW_TEXT); let n, i = 0;
    while ((n = tw.nextNode())) { if (!n.data.trim()) continue; i++; const g = document.createRange(); g.selectNodeContents(n); for (const c of g.getClientRects()) if (c.width > 1) box.push({ i, t: n.data.trim().slice(0, 24), l: c.left, r: c.right, y: c.top, b: c.bottom }); }
    /* a line box is a little taller than its line step: up to 4 px of height shared by two neighbour lines is not an overlap of the letters */
    box.forEach((p, k) => box.slice(k + 1).forEach(q => { if (p.i !== q.i && Math.min(p.r, q.r) - Math.max(p.l, q.l) > 1 && Math.min(p.b, q.b) - Math.max(p.y, q.y) > 4) hit.push(p.t + ' × ' + q.t); }));
    const gs = [...list.querySelectorAll('.dlgoal')];
    return { n: box.length, hit, mid: (list.textContent.match(/יצא באמצע/g) || []).length, goals: gs.map(e => e.textContent), apart: gs.every(e => e.parentElement.querySelector('small').getClientRects()[0].top >= e.getBoundingClientRect().bottom - 4), col: [...list.querySelectorAll('.dlrow .pn')].map(e => Math.round(e.getBoundingClientRect().width)), out: box.filter(c => c.l < 0 || c.r > W).map(c => c.t),
      cut: gs.some(e => { for (let x = e; x && x !== list.parentElement; x = x.parentElement) if (getComputedStyle(x).overflowX !== 'visible' && x.scrollWidth > x.clientWidth + 1) return true; return false; }),
      side: [document.scrollingElement, document.querySelector('#sPar')].some(e => e.scrollWidth > e.clientWidth + 1) }; });
  if (process.env.SHOT_DIR) { await P.evaluate(() => document.querySelector('#sPar .pday .dllog').scrollIntoView({ block: 'center' })); await P.screenshot({ path: path.join(process.env.SHOT_DIR, `pday-${w}.png`) }); }
  ok(at + 'long goals and "יצא באמצע" rows: no two texts of the list overlap', r.n > 8 && r.mid === 4 && !r.hit.length, r.hit.slice(0, 4).join(' | '));
  ok(at + 'the goal is whole, not cut, inside the screen; no sideways scroll', r.goals.length === 4 && r.goals.every(g => g.includes(goal) || g.includes('א'.repeat(50))) && !r.cut && !r.out.length && !r.side, JSON.stringify({ cut: r.cut, out: r.out, side: r.side }));
  ok(at + 'a long result text does not squeeze the name column (the goal stays readable)', r.col.length === 5 && r.col.every(c => c >= 120), r.col.join(','));
  ok(at + 'the subject label starts on its own line, not as the last words of the goal', r.apart);
  await P.context().close(); s2.close(); }
(async () => { const b = await chromium.launch(); const errs = []; const BASE = 'http://localhost:' + srv.address().port + '/';
  const A = await (await b.newContext({ viewport: { width: 1366, height: 768 } })).newPage(); A.on('pageerror', e => errs.push('A ' + e.message)); A.setDefaultTimeout(8000);
  await A.addInitScript(() => { window.__fast = true; window.__moments = false; window.__famGap = 0; window.__pcGap = 300; window.__skipWait = 6000; });
  await A.goto(BASE); await A.waitForFunction(() => window.OREN && window.OREN.family, null, { timeout: 20000 }); await L.noCoach(A);
  // The kid's path for today: math + three missions from three different topics; he played on this device today
  const ids = await A.evaluate(() => { const O = window.OREN, T = window.TAL, P = window.PDAY; O.save.story.intro = 1; T.S().prof = { an: 'cat', col: '#3a8fc4', love: 'art' };
    const pool = T.dailyPool(); const by = t => pool.find(id => P.topOf(id) === t && !/^ln-/.test(id));
    const ids = { r: by('readg'), e: by('explore'), c: by('create') }; T.S().daily = { d: O.today(), t: ['math', ids.r, ids.e, ids.c], done: [0, 0, 0, 0], ch: 'math', cr: [] };
    localStorage.setItem('oren4-played', O.today());
    const y = new Date(); y.setDate(y.getDate() - 1); const yd = y.getFullYear() + '-' + String(y.getMonth() + 1).padStart(2, '0') + '-' + String(y.getDate()).padStart(2, '0');
    window.DAYLOG.add(yd, [540, ids.c, 3, 5, 6, 0, 'c']); const nm = new Date().getHours() * 60 + new Date().getMinutes(); window.__m0 = Math.max(0, nm - 60); window.DAYLOG.add(O.today(), [window.__m0, ids.r, 2, 4, 6, 1, 'c', { lv: 2, ra: 1 }]);
    O.persist(); O.showMap(); return Object.assign(ids, { yd }); });
  await A.evaluate(() => window.OREN.famNow()); await sleep(800);

  const B = await (await b.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true })).newPage(); B.on('pageerror', e => errs.push('B ' + e.message)); B.setDefaultTimeout(8000);
  await B.addInitScript(() => { window.__fast = true; window.__moments = false; window.__famGap = 0; window.__parPull = 400; });
  await B.goto(BASE); await B.waitForFunction(() => window.OREN && window.OREN.family && window.TAL && window.TAL.S().daily, null, { timeout: 20000 }).catch(() => { });
  await B.evaluate(() => window.TAL.parentPanel('day')); await until(B, () => document.querySelectorAll('#sPar .pday .dllog .dlrow').length >= 1 && document.querySelectorAll('#sPar .pday .pdplan .pn').length >= 1, null, 8000);   // #1736 wait for the day to arrive from the server, not a fixed sleep
  const view = () => B.evaluate(() => { const v = document.querySelector('#sPar .pday'); return { day: (v.querySelector('.pdday') || {}).textContent, did: [...v.querySelectorAll('.dllog .dlrow')].map(r => r.textContent),
    plan: [...v.querySelectorAll('.pdplan .pn')].map(r => r.textContent), txt: v.textContent }; });

  // ---------- the main view ----------
  { const v = await view(); ok('opens on today, with what he did: name, topic, ✓/✗, stars, level, help, read-aloud', v.day === 'היום' && v.did.length === 1 && /✓ 4 · ✗ 2/.test(v.did[0]) && /⭐⭐/.test(v.did[0]) && /רמה 2/.test(v.did[0]) && /עזרה ×1/.test(v.did[0]) && /הקראה אחת/.test(v.did[0]), JSON.stringify(v.did)); }
  { const v = await view(); ok('the plan ahead: the open missions in order', v.plan.length === 4 && /חשבון/.test(v.plan[0]), JSON.stringify(v.plan)); }
  { const m = await B.evaluate(() => { const s = document.querySelector('#sPar'); return { inputs: s.querySelectorAll('input,select,textarea').length, more: [...s.querySelectorAll('button')].filter(x => /הגדרות ועוד/.test(x.textContent)).length,
      words: /הגבלה קבועה|סיסמה|בדיקת קול|תזכורת לנועם|תקלות/.test(s.textContent), tabs: s.querySelectorAll('.ptabs').length }; });
    ok('the main view has no settings controls, one "הגדרות ועוד" entry', m.inputs === 0 && m.more === 1 && !m.words && !m.tabs, JSON.stringify(m)); }
  { await B.locator('#sPar .pdmore').click(); await sleep(200); const t = await B.evaluate(() => [...document.querySelectorAll('#sPar summary')].map(x => x.textContent).join('|'));
    ok('"הגדרות ועוד" holds time, reminders + message, voice, the template', /זמן משחק/.test(t) && /תזכורת/.test(t) && /קול/.test(t) && /התבנית/.test(t), t);
    await B.locator('#sPar .pdback').click(); await sleep(200); }
  { const m = await B.evaluate(() => ({ learn: !!document.querySelector('#sPar .pdlearn'), ask: !!document.querySelector('#sPar .pdask') }));
    ok('#429 #430 nothing finished with a goal yet: no "מה למד היום", no question', !m.learn && !m.ask, JSON.stringify(m)); }
  if (process.env.SHOTS) { fs.mkdirSync(L.SHOTDIR, { recursive: true }); await B.screenshot({ path: path.join(L.SHOTDIR, 'pday-phone.png'), fullPage: true }); }

  // ---------- day navigation ----------
  await B.locator('#sPar .pdprev').click(); await sleep(200);
  { const v = await view(); ok('› shows yesterday with yesterday\'s rows only, no plan', v.day === 'אתמול' && v.did.length === 1 && /✓ 5 · ✗ 1/.test(v.did[0]) && !v.plan.length, JSON.stringify(v)); }
  await B.locator('#sPar .pdprev').click(); await sleep(200);
  { const v = await view(); ok('a day without play says so', /לא שיחק ביום הזה/.test(v.txt) && !v.did.length, v.txt.slice(0, 120)); }
  ok('#431 an empty week shows no week picture', !(await B.evaluate(() => !!document.querySelector('#sPar .pdweek'))));
  await B.locator('#sPar .pdnext').click(); await B.locator('#sPar .pdnext').click(); await sleep(200);
  { const v = await view(); ok('‹ back to today', v.day === 'היום' && v.did.length === 1 && await B.evaluate(() => document.querySelector('#sPar .pdnext').disabled), v.day); }

  // ---------- live ----------
  await A.evaluate(id => { window.DAYLOG.add(window.OREN.today(), [window.__m0 + 30, id, 3, 6, 6, 0, 'c']); window.OREN.persist(); window.OREN.famNow(); }, ids.e);
  ok('live: a new activity on his device appears on the open day view by itself', await until(B, () => document.querySelectorAll('#sPar .pday .dllog .dlrow').length === 2));

  // ---------- plan changes reach the kid's device ----------
  const kidPlan = () => A.evaluate(() => { const d = window.TAL.S().daily; return d.t.filter((x, n) => !d.done[n]); });
  const pull = () => A.evaluate(() => window.OREN.famPull()).then(() => sleep(300));
  /* the parent's view follows his device (his save goes up ~1.5 s after a change) */
  const syncB = () => until(B, () => !window.PDAY.cmds().some(c => !(window.OREN.save.pcA || {})[c.i]), null, 6000).then(() => sleep(200));
  /* #628 note: a stale parent copy (loaded before the tap, not pulled since) saves a setting after the planned skip: the skip must stay */
  const C0 = await (await b.newContext({ viewport: { width: 390, height: 844 } })).newPage(); C0.on('pageerror', e => errs.push('C0 ' + e.message));
  await C0.addInitScript(() => { window.__fast = true; window.__moments = false; window.__famGap = 0; });
  await C0.goto(BASE); await C0.waitForFunction(() => window.OREN && window.OREN.family, null, { timeout: 20000 }); await sleep(300);
  await B.locator('#sPar .pdplan', { hasText: await B.evaluate(id => window.TAL.stepName(id), ids.r) }).locator('.tdx').click(); await sleep(300);
  { const v = await view(); ok('✕ on a mission: it leaves the plan at once, "דילג (הורה) · נשלח…" with בטל', v.plan.length === 3 && v.did.some(x => /דילג \(הורה\).*נשלח…/.test(x)), JSON.stringify(v)); }
  { const n0 = await B.evaluate(() => window.PDAY.cmds().filter(c => c.k === 'off' || c.k === 'drop').length);
    for (let i = 0; i < 40 && !(((JSON.parse(KV.values().next().value).set || {}).pc || []).length >= n0 && n0 >= 1); i++) await sleep(250);   /* his ✕ is on the server first */
    await C0.evaluate(() => { const O = window.OREN, s = window.TAL.S().set; s.brk = 25; O.persist(); O.save.setT = Date.now() + 600000; return O.famNow(); }); await sleep(300);
    const sv = JSON.parse(KV.values().next().value), pc = (sv.set || {}).pc || [];
    ok('#628 a stale parent copy saving a setting keeps the planned "✕" skip on the server', n0 >= 1 && pc.filter(c => c.k === 'off' || c.k === 'drop').length >= n0 && sv.set.brk === 25, JSON.stringify(pc.map(c => c.k)));
    await C0.context().close(); }
  await pull();
  { const k = await kidPlan(); const row = await A.evaluate(id => (window.OREN.save.alog[window.OREN.today()].e || []).find(e => e[6] === 'p' && e[1] === id), ids.r);
    ok('the kid\'s device takes it on the next sync: the mission is off today, a "p" line in the log', !k.includes(ids.r) && k.length === 3 && !!row, JSON.stringify(k)); }
  await until(B, () => [...document.querySelectorAll('#sPar .dllog .dl-p')].some(r => !/נשלח…/.test(r.textContent)), null, 6000);
  { const v = await view(); ok('the parent sees "דילג (הורה)" from his device, with בטל', v.did.some(x => /דילג \(הורה\)/.test(x) && !/נשלח…/.test(x)) && await B.locator('#sPar .dllog .dl-p button', { hasText: 'בטל' }).count() === 1, JSON.stringify(v.did)); }
  await B.locator('#sPar .dllog .dl-p button', { hasText: 'בטל' }).click(); await sleep(300); await pull();
  { const k = await kidPlan(); ok('undo: the mission is back on his device, in its place', k.length === 4 && k[1] === ids.r, JSON.stringify(k)); }
  await until(B, () => !document.querySelector('#sPar .dllog .dl-p'), null, 6000);
  { const v = await view(); ok('undo: the skip line is gone from the day list', !v.did.some(x => /דילג/.test(x)) && v.plan.length === 4, JSON.stringify(v)); }
  // move a mission up
  { await syncB(); const row = B.locator('#sPar .pdplan', { hasText: await B.evaluate(id => window.TAL.stepName(id), ids.c) }); await row.click(); await row.locator('button', { hasText: 'למעלה' }).click(); await sleep(300); await pull();
    const k = await kidPlan(); ok('▲ on the parent\'s phone moves the mission up on his device', k.indexOf(ids.c) === 2 && k.indexOf(ids.e) === 3, JSON.stringify(k)); }
  // a topic not today
  { await syncB(); const row = B.locator('#sPar .pdplan', { hasText: await B.evaluate(id => window.TAL.stepName(id), ids.e) }); await row.click(); await row.locator('button', { hasText: 'לא היום' }).click(); await sleep(300); await pull();
    const k = await kidPlan(); const topic = await A.evaluate(id => window.PDAY.topOf(id), ids.e);
    ok('"לא היום": all missions of that topic leave today on his device', !(await A.evaluate((k, t) => k.some(x => window.PDAY.topOf(x) === t), [k, topic])) && k.length === 3, JSON.stringify(k)); }
  { /* ... and come back tomorrow: a copy of today's path is moved one day back, the next day's path is built from it, then today is restored */
    const nd = await A.evaluate(() => { const T = window.TAL, O = window.OREN, keep = JSON.stringify(T.S().daily); T.S().daily.d = '2000-01-01';
      const d = T.dailyEnsure(); const r = { d: d.d === O.today(), next: d.t.concat(d.cr || []) }; T.S().daily = JSON.parse(keep); O.persist(); return r; });
    ok('"לא היום": the topic\'s missions come back in tomorrow\'s path', nd.d && nd.next.includes(ids.e), JSON.stringify(nd)); }
  // back to the regular plan
  { await syncB(); await B.locator('#sPar .bigbtn', { hasText: 'חזרה לתוכנית הרגילה' }).click(); await sleep(300); await pull(); const k = await kidPlan();
    ok('"חזרה לתוכנית הרגילה": the regular plan is back on his device', JSON.stringify(k) === JSON.stringify(['math', ids.r, ids.e, ids.c]), JSON.stringify(k)); }
  // he already knows: math level and an activity's level; no stars, no drop
  { await syncB(); const lv0 = await A.evaluate(() => { const lv = window.TAL.nextLevel(); return { id: lv.id, st: window.OREN.totalStars() }; });
    const row = B.locator('#sPar .pdplan').first(); await row.click(); await row.locator('button', { hasText: 'הוא כבר יודע' }).click(); await sleep(300); await pull();
    const r = await A.evaluate(id => { const O = window.OREN, lv = window.TAL.nextLevel(); return { next: lv && lv.id, stars: O.stars(id), total: O.totalStars(), known: O.known(id) }; }, lv0.id);
    ok('"הוא כבר יודע" on math: the picker moves to the next level, no stars given', r.next !== lv0.id && r.stars === 0 && r.total === lv0.st && r.known, JSON.stringify([lv0, r])); }
  { await syncB(); const l0 = await A.evaluate(id => ((window.OREN.save.lrn || {}).k || {})['a:' + id], ids.c); const lvA = l0 ? l0.l || 1 : 1;
    const row = B.locator('#sPar .pdplan', { hasText: await B.evaluate(id => window.TAL.stepName(id), ids.c) }); await row.click(); await row.locator('button', { hasText: 'הוא כבר יודע' }).click(); await sleep(300); await pull();
    const l1 = await A.evaluate(id => window.OREN.save.lrn.k['a:' + id].l, ids.c); ok('"הוא כבר יודע" on an activity: his level goes up by one (never down)', l1 === lvA + 1, lvA + ' -> ' + l1); }

  // ---------- skip now: waits for the answer in progress ----------
  await A.evaluate(id => { const d = window.TAL.S().daily; d.done[0] = 1; window.TAL_step(d.t.indexOf(id)); }, ids.r); await sleep(500);
  await A.evaluate(() => window.OREN.timeTick && window.OREN.timeTick());
  for (let k = 0; k < 30 && !(await B.evaluate(() => window.OREN.famPull().then(() => !!(window.OREN.save.now || {}).id))); k++) await sleep(250); await B.evaluate(() => window.TAL.parentPanel('day')); await sleep(200);
  const skipBtn = await B.locator('#sPar .pnow .pdskipnow').count(); ok('"דלג עכשיו" next to "משחק עכשיו" while he plays', skipBtn === 1, await B.evaluate(() => document.querySelector('#sPar .pnow').textContent));
  if (skipBtn) await B.locator('#sPar .pnow .pdskipnow').click(); else await B.evaluate(() => window.PDAY.send('now'));
  await sleep(1500);
  { const r = await A.evaluate(() => ({ pend: !!window.PDAY.pending(), cur: !!(window.DAYLOG.cur() && !window.DAYLOG.cur().end), bubble: !!document.querySelector('.pdskip') }));
    ok('skip now: taken by his device, but it waits for the answer in progress', r.pend && r.cur && !r.bubble, JSON.stringify(r)); }
  await A.evaluate(id => window.OREN.emit('tq', id, true), ids.r);
  ok('after his answer: the friend says "בּוֹא נַעֲבֹר לְמַשֶּׁהוּ אַחֵר!"', await until(A, () => /בּוֹא נַעֲבֹר לְמַשֶּׁהוּ אַחֵר/.test((document.querySelector('.pdskip') || {}).textContent || ''), null, 4000));
  ok('and the next planned mission opens', await until(A, ids => { const d = window.TAL.S().daily; const cu = window.DAYLOG.cur(); return !document.querySelector('.pdskip') && cu && !cu.end && cu.id === ids.e && d.done[d.t.indexOf(ids.r)] === 2; }, ids, 5000), await A.evaluate(() => JSON.stringify([window.TAL.S().daily, window.DAYLOG.cur()])));
  { const r = await A.evaluate(id => { const e = window.OREN.save.alog[window.OREN.today()].e.filter(x => x[1] === id).pop(); return { o: e && e[6], st: (window.TAL.S().tl[id] || {}).s | 0 }; }, ids.r);
    ok('a skip is never a failure and gives no stars ("p", not "q")', r.o === 'p' && r.st === 0, JSON.stringify(r)); }

  // ---------- #614 skip now from the panel: feedback, another parent copy, offline kid, undo ----------
  const nowTxt = () => B.evaluate(() => (document.querySelector('#sPar .pnow') || {}).textContent || '');
  ok('#614 the parent sees "דולג ✓" once his device left the activity', await until(B, () => /דולג ✓/.test((document.querySelector('#sPar .pnow') || {}).textContent || ''), null, 8000), await nowTxt());
  const inAct = id => A.evaluate(id => { const c = window.DAYLOG.cur(); return !!(c && !c.end && c.id === id); }, id);
  { /* a second parent copy (another phone / tab, loaded before the tap, not pulled since) changes a setting after the tap: the skip must survive */
    const C = await (await b.newContext({ viewport: { width: 390, height: 844 } })).newPage(); C.on('pageerror', e => errs.push('C ' + e.message));
    await C.addInitScript(() => { window.__fast = true; window.__moments = false; window.__famGap = 0; });
    await C.goto(BASE); await C.waitForFunction(() => window.OREN && window.OREN.family, null, { timeout: 20000 }); await sleep(300);
    await A.evaluate(() => { window.OREN.timeTick && window.OREN.timeTick(); return window.OREN.famNow(); });   /* his heartbeat: the next mission */
    await A.route('**/api/save/**', r => r.abort());   /* his device is offline */
    await B.evaluate(() => { window.__pcLate = 1500; window.TAL.parentPanel('day'); });
    ok('#614 "דלג עכשיו" is back once the panel sees the next mission', await until(B, () => !!document.querySelector('#sPar .pnow .pdskipnow'), null, 8000), await nowTxt());
    await B.locator('#sPar .pnow .pdskipnow').click(); await sleep(300);
    const nid = await B.evaluate(() => window.PDAY.cmds().filter(c => c.k === 'now').pop().i);
    ok('#614 right after the tap the parent sees "נשלח…"', /נשלח…/.test(await nowTxt()), await nowTxt());
    ok('#614 (the skip is on the server)', ((JSON.parse(KV.values().next().value).set || {}).pc || []).some(c => c.i === nid));
    /* each test page has its own fake clock from its load, so C's write gets a later time by hand (like a device whose clock runs ahead) */
    await C.evaluate(() => { const O = window.OREN, s = window.TAL.S().set; s.brk = 30; O.persist(); O.save.setT = Date.now() + 600000; return O.famNow(); });
    /* famNow() does nothing while another sync of that page is still in flight (it only marks the save dirty), so ask again until C's save is on the server (a fixed sleep was too short under load) */
    /* #2377 keep the other writers out of this window: A is offline, B is blocked too, so only C's own write can change the server; a skip missing afterwards is then a real drop (#614), not B writing it back */
    await B.route('**/api/save/**', r => r.abort());
    const brkOnServer = () => (JSON.parse(KV.values().next().value).set || {}).brk;
    for (let k = 0, t0 = Date.now(); brkOnServer() !== 30 && Date.now() - t0 < 20000; k++) { await sleep(100); await C.evaluate(() => { const O = window.OREN, s = window.TAL.S().set; if (s.brk !== 30) { s.brk = 30; O.persist(); O.save.setT = Date.now() + 600000; } return O.famNow(); }); }   /* wait only for C's own save, with a timeout; a late first pull of C can put its local setting back (seen under load: C kept brk 25), so C's edit is made again then */
    await B.unroute('**/api/save/**');
    const srvPc = (JSON.parse(KV.values().next().value).set || {}).pc || [];
    ok('#614 a later save from another parent copy keeps the skip on the server', srvPc.some(c => c.i === nid) && JSON.parse(KV.values().next().value).set.brk === 30, JSON.stringify({ k: srvPc.map(c => c.k), skip: srvPc.some(c => c.i === nid), brk: JSON.parse(KV.values().next().value).set.brk }));
    await C.context().close();
    ok('#614 his device is offline: after 30 s the parent sees "המשחק לא קיבל עדיין"', await until(B, () => /המשחק לא קיבל עדיין/.test((document.querySelector('#sPar .pnow') || {}).textContent || ''), null, 6000), await nowTxt());
    await A.unroute('**/api/save/**');
    ok('#614 back online: his device takes the skip within the poll time', await until(A, i => !!(window.OREN.save.pcA || {})[i] && !!window.PDAY.pending(), nid, 8000));
    await A.evaluate(id => window.OREN.emit('tq', id, true), ids.e);
    ok('#614 after his answer he leaves the activity, the next planned mission opens', await until(A, id => { const c = window.DAYLOG.cur(); return !document.querySelector('.pdskip') && !!c && !c.end && c.id !== id; }, ids.e, 6000));
    ok('#614 ... and the parent sees "דולג ✓"', await until(B, () => /דולג ✓/.test((document.querySelector('#sPar .pnow') || {}).textContent || ''), null, 8000), await nowTxt());
    ok('#614 the day view shows "דילג (הורה)" for both skips', await until(B, () => [...document.querySelectorAll('#sPar .dllog .dl-p')].filter(r => /דילג \(הורה\)/.test(r.textContent)).length >= 2, null, 6000)); }
  { /* undo before his device took it */
    await A.evaluate(() => { window.OREN.timeTick && window.OREN.timeTick(); return window.OREN.famNow(); });
    const cur = await A.evaluate(() => window.DAYLOG.cur().id); await A.route('**/api/save/**', r => r.abort());
    await B.evaluate(() => window.TAL.parentPanel('day')); await until(B, () => !!document.querySelector('#sPar .pnow .pdskipnow'), null, 6000);
    await B.locator('#sPar .pnow .pdskipnow').click(); await sleep(300);
    await B.evaluate(() => window.PDAY.refresh && window.PDAY.refresh()); await until(B, () => [...document.querySelectorAll('#sPar .dllog .pdpend')].some(r => /מה שהוא משחק עכשיו/.test(r.textContent)), null, 3000);
    ok('#3157 a waiting skip has ONE "בטל" for the playing activity (the chip in the now row), not a second one on the log row', await B.evaluate(() => !!document.querySelector('#sPar .pnow .pdskipwait') && [...document.querySelectorAll('#sPar .dllog .pdpend')].some(r => /מה שהוא משחק עכשיו/.test(r.textContent)) && [...document.querySelectorAll('#sPar .dllog .pdpend')].filter(r => /מה שהוא משחק עכשיו/.test(r.textContent) && r.querySelector('button')).length === 0), await B.evaluate(() => [...document.querySelectorAll('#sPar .dllog .dl-p')].map(r => r.textContent + (r.querySelector('button') ? '[btn]' : '')).join(' // ')));
    await B.locator('#sPar .pnow .pdskipwait').click(); await sleep(500);
    await A.unroute('**/api/save/**'); await pull(); await sleep(1500);
    ok('#614 "בטל" before his device took it: he stays in the activity', !(await A.evaluate(() => !!window.PDAY.pending())) && await inAct(cur), await A.evaluate(() => JSON.stringify(window.DAYLOG.cur())));
    /* undo after his device took it (it waits for his answer) */
    await until(B, () => !!document.querySelector('#sPar .pnow .pdskipnow'), null, 6000);
    await B.locator('#sPar .pnow .pdskipnow').click(); ok('#614 (taken, waiting for his answer)', await until(A, () => !!window.PDAY.pending(), null, 6000));
    await until(B, () => !!document.querySelector('#sPar .pnow .pdskipwait'), null, 3000); await B.locator('#sPar .pnow .pdskipwait').click(); await sleep(500); await pull();
    await A.evaluate(id => window.OREN.emit('tq', id, true), cur); await sleep(2500);
    ok('#614 "בטל" after his device took it: the skip is called off, he stays in the activity', !(await A.evaluate(() => !!window.PDAY.pending())) && !(await A.evaluate(() => !!document.querySelector('.pdskip'))) && await inAct(cur), await A.evaluate(() => JSON.stringify(window.DAYLOG.cur()))); }

  // ---------- offline: queued, applied on the next sync ----------
  await A.evaluate(() => { const c = window.DAYLOG.cur(); if (c && !c.end) window.DAYLOG.end('q'); window.OREN.showMap(); }); await sleep(300);
  await B.evaluate(() => window.OREN.famPull()); await B.evaluate(() => window.TAL.parentPanel('day')); await sleep(200);
  await A.route('**/api/save/**', r => r.abort());
  await B.locator('#sPar .pdplan .tdx').last().click(); await sleep(400);
  const last = await B.evaluate(() => { const c = window.PDAY.cmds(); return c[c.length - 1]; });
  await A.evaluate(() => window.OREN.famPull()); await sleep(300);
  ok('offline: his device has not taken it yet', !(await A.evaluate(i => !!(window.OREN.save.pcA || {})[i], last.i)));
  await A.unroute('**/api/save/**'); await pull();
  ok('back online: the queued skip is applied on the next sync', await A.evaluate(c => !!(window.OREN.save.pcA || {})[c.i] && !window.TAL.S().daily.t.filter((x, n) => !window.TAL.S().daily.done[n]).includes(c.a), last), JSON.stringify(last));
  // the parent's phone never applies commands itself
  ok('the parent\'s phone does not apply commands to its own copy', await B.evaluate(() => !Object.keys(window.OREN.save.pcA || {}).length || !localStorage.getItem('oren4-played')));
  // ---------- #429 learned today, #430 one question, #431 the week picture ----------
  const exp = await A.evaluate(ids => { const O = window.OREN, G = window.GOALS, DL = window.DAYLOG, T = window.TAL; const m = window.__m0 + 40;
    const lv = (O.ALLLV || []).find(l => l.w && G.T['w:' + l.w.id] && l.w.id === 'add') || (O.ALLLV || [])[0];
    const fin = ['lv:' + lv.id, ids.c, ids.e, 'eng-voc'];
    fin.forEach((id, k) => DL.add(O.today(), [m + k, id, 2, 3, 4, 0, 'c', { lg: G.plain(id) }]));
    const kd = k => { const x = new Date(); x.setDate(x.getDate() - k); return x.getFullYear() + '-' + String(x.getMonth() + 1).padStart(2, '0') + '-' + String(x.getDate()).padStart(2, '0'); };
    T.S().time[kd(0)] = 1500; T.S().time[kd(1)] = 600; T.S().time[kd(3)] = 2400;
    O.persist(); O.famNow(); return { learned: G.learned(O.today()), all: Object.values(G.T).map(g => T.plainHe(g)), qs: [].concat(...Object.values(G.Q)) }; }, ids);
  await B.evaluate(() => window.TAL.parentPanel('day'));
  ok('#429 a finished mission: "מה למד היום" appears by itself', await until(B, () => document.querySelectorAll('#sPar .pdlearn li').length > 0, null, 8000));
  { const r = await B.evaluate(() => { const v = document.querySelector('#sPar .pday'); const l = v.querySelector('.pdlearn'); const secs = [...v.children];
      return { li: [...l.querySelectorAll('li')].map(x => x.textContent.trim()), title: l.querySelector('h3').textContent, at: secs.indexOf(l), did: secs.indexOf(v.querySelector('.dllog').closest('section')) }; });
    ok('#429 up to 3 lines, at the top of the day view (before what he did)', r.title === 'מה למד היום' && r.li.length === 3 && r.at >= 0 && r.at < r.did, JSON.stringify(r));
    ok('#429 the lines come from the goal table (the day\'s finished goals, in order)', JSON.stringify(r.li) === JSON.stringify(exp.learned.slice(0, 3)) && r.li.every(x => exp.all.includes(x)), JSON.stringify([r.li, exp.learned])); }
  { const r = await B.evaluate(() => { const v = document.querySelector('#sPar .pday'); const q = v.querySelectorAll('.pdask'); const secs = [...v.children];
      return { n: q.length, t: q[0] && q[0].textContent, last: !!q[0] && secs.indexOf(q[0]) === secs.length - 1 }; });
    const q = (r.t || '').replace(/^.*?:\s*/, '');
    ok('#430 one question at the end of the day, from the fixed list', r.n === 1 && r.last && /^תשאל אותו:/.test(r.t) && exp.qs.includes(q), JSON.stringify(r));
    const same = await B.evaluate(() => { window.PDAY.refresh(); return document.querySelector('#sPar .pdask').textContent; });
    ok('#430 the same question all day (one per day)', same === r.t, same); }
  { const r = await A.evaluate(() => { const G = window.GOALS, O = window.OREN, all = [].concat(...Object.values(G.Q)); const out = new Set();
      for (let k = 0; k < 20; k++) { const d = '2026-01-' + String(k + 1).padStart(2, '0'); const x = G.askOf(d, [['lv:' + ((O.ALLLV || [])[0] || {}).id, 'c'], ['read-first', 'c']]); if (x) out.add(x); }
      return { tied: [...out].every(q => G.Q.math.includes(q) || G.Q.readg.includes(q)), many: out.size > 1, none: G.askOf('2026-01-01', []) === '' && G.askOf('2026-01-01', [['read-first', 'q']]) === '', inList: [...out].every(q => all.includes(q)) }; });
    ok('#430 the question is tied to what he finished (its topic), changes by day, none when nothing finished', r.tied && r.many && r.none && r.inList, JSON.stringify(r)); }
  { const r = await B.evaluate(() => { const w = document.querySelector('#sPar .pdweek'); if (!w) return null; const bars = [...w.querySelectorAll('.pdwk i')].map(x => parseFloat(x.style.height) || 0);
      const nums = (w.textContent.match(/\d+/g) || []); return { bars, sh: [...w.querySelectorAll('.pdsh')].map(x => x.textContent), nums, barTxt: [...w.querySelectorAll('.pdwk')].map(x => x.textContent).join('') }; });
    ok('#431 week picture: 7 bars of minutes (today on the right, the biggest day full height)', r && r.bars.length === 7 && r.bars[3] === 100 && r.bars[6] > r.bars[5] && r.bars[5] > 0 && r.bars[4] === 0, JSON.stringify(r));
    ok('#431 under them 3 topic shares (math, reading, English) and no other numbers', r && r.sh.length === 3 && /חשבון/.test(r.sh[0]) && /קריאה/.test(r.sh[1]) && /אנגלית/.test(r.sh[2]) && r.nums.length === 3 && !/\d/.test(r.barTxt), JSON.stringify(r)); }
  { const w = await A.evaluate(() => window.PDAY.week(window.OREN.today()));
    ok('#431 shares come from the day log (math 1, reading 1 of the 3 topics, English 1)', w && w.sh.math > 0 && w.sh.readg > 0 && w.sh.eng > 0 && Math.round(w.sh.math + w.sh.readg + w.sh.eng) === 100, JSON.stringify(w)); }
  if (process.env.SHOTS) { fs.mkdirSync(L.SHOTDIR, { recursive: true }); await B.screenshot({ path: path.join(L.SHOTDIR, 'pday-learn-phone.png'), fullPage: true });
    await B.evaluate(() => document.querySelector('#sPar .pdweek').scrollIntoView()); await sleep(200); await B.screenshot({ path: path.join(L.SHOTDIR, 'pday-week-phone.png') });
    await A.evaluate(() => window.TAL.parentPanel('day')); await sleep(300); await A.screenshot({ path: path.join(L.SHOTDIR, 'pday-learn-desktop.png'), fullPage: true });
    await A.evaluate(() => document.querySelector('#sPar .pdweek').scrollIntoView()); await sleep(200); await A.screenshot({ path: path.join(L.SHOTDIR, 'pday-week-desktop.png') }); }
  // ---------- #2391 private parent lines: voluntary repeats, help, the next suggestion, "unknown" where data is missing (synthetic rows only) ----------
  { const W = require('./walk');
    const pure = await A.evaluate(() => { const P = window.PDAY; const r = [[600, 'math', 3, 4, 4, 2, 'c'], [620, 'math', 2, 3, 4, 1, 'c'], [640, 'math', 2, 3, 4, 0, 'c'], [650, 'art', 1, 0, 0, 3, 'c'], [655, 'art', 0, 0, 0, 0, 'k']];
      return { full: P.priv(r, [r], ['math', 'readg']), none: P.priv([], [], []), nohelp: P.priv([[600, 'math', 3, 4, 4, undefined, 'c']], [], []) }; });
    ok('#2391 repeats = finished lines of the same mission beyond the first; help = the help taps', pure.full.rep === 2 && pure.full.help === 6, JSON.stringify(pure.full));
    ok('#2391 a suggestion that already exists comes through (a topic not played this week)', pure.full.next && pure.full.next.k === 'miss' && pure.full.next.tp === 'readg', JSON.stringify(pure.full.next));
    ok('#2391 no data: repeats and help are null (shown as unknown), no suggestion', pure.none.rep === null && pure.none.help === null && pure.none.next === null && pure.nohelp.help === null, JSON.stringify(pure));
    const day = await A.evaluate(() => { const D = window.DAYLOG, O = window.OREN, f = k => { const y = new Date(); y.setDate(y.getDate() - k); return y.getFullYear() + '-' + String(y.getMonth() + 1).padStart(2, '0') + '-' + String(y.getDate()).padStart(2, '0'); };
      const d = f(5), id = Object.keys(window.TAL.ACT)[0]; D.add(d, [600, id, 3, 4, 4, 2, 'c']); D.add(d, [620, id, 2, 3, 4, 1, 'c']); D.add(d, [640, id, 2, 3, 4, 0, 'c']); O.persist(); return { d, none: f(7) }; });
    const view = async d => { await A.evaluate(d => { window.PDAY.vd = d; window.TAL.parentPanel('day'); }, d); await sleep(300); return A.evaluate(() => { const e = document.querySelector('#sPar .pdpriv'); return e ? e.textContent : null; }); };
    const w = await W.walkScreens([day.d, day.none], async d => { A.__t = await view(d); }, d => { const t = A.__t; if (!t) return 'no private section'; if (/[ְ-ׇ]/.test(t)) return 'nikud in parent text'; if (d === day.d) return /חזרות\s*2/.test(t) && /×3/.test(t) ? true : 'wrong numbers: ' + t; return (t.match(/לא ידוע/g) || []).length >= 2 ? true : 'unknown not shown: ' + t; });
    res.push(W.walkLine('#2391 the private lines show the numbers, or "לא ידוע" where data is missing', w));
    // every section of the day view: parent text without nikud, no new button besides the existing ones
    await view(day.d);
    const secs = await A.evaluate(() => [...document.querySelectorAll('#sPar .pday .psec')].map((e, i) => i));
    const w2 = await W.walkScreens(secs, async () => {}, async i => { const r = await A.evaluate(i => { const e = document.querySelectorAll('#sPar .pday .psec')[i]; return { t: e.textContent, h: (e.querySelector('h3') || {}).textContent || '', priv: e.classList.contains('pdpriv'), b: e.querySelectorAll('button').length }; }, i);
      if (r.priv && (r.b || /[ְ-ׇ]/.test(r.t))) return r.h + ': nikud or a button in the private lines'; return true; });
    res.push(W.walkLine('#2391 day view sections: the private lines have no nikud and no button', w2));
    const html = await A.evaluate(() => document.documentElement.innerHTML.includes('pdpriv') && !document.querySelector('#sPar .pdpriv button'));
    ok('#2391 no new button or setting in the private lines', html); }
  // ---------- #660 a fixture day: summary on top, details on tap, same numbers ----------
  { const fx = await A.evaluate(ids => { const D = window.DAYLOG, O = window.OREN; const d = (() => { const y = new Date(); y.setDate(y.getDate() - 2); return y.getFullYear() + '-' + String(y.getMonth() + 1).padStart(2, '0') + '-' + String(y.getDate()).padStart(2, '0'); })();
      D.add(d, [600, ids.r, 3, 4, 4, 0, 'c', { sc: 300 }]); D.add(d, [620, ids.e, 0, 1, 5, 2, 'q', { sc: 180 }]); D.add(d, [640, ids.c, 1, 3, 3, 1, 'c', { sc: 90, ez: 'h' }]); D.add(d, [650, ids.c, 0, 0, 0, 0, 'k']);
      O.persist(); O.famNow(); return { d, hard: D.nameOf(ids.e), hard2: D.nameOf(ids.c) }; }, ids); await sleep(800);
    await B.evaluate(d => { window.PDAY.vd = d; window.TAL.parentPanel('day'); }, fx.d); await sleep(400);
    const r = await B.evaluate(() => { const v = document.querySelector('#sPar .pday'), sm = v.querySelector('.dlsum'), dt = v.querySelector('details.dldet');
      return { sum: sm ? sm.textContent : '', open: dt ? dt.open : null, rows: [...v.querySelectorAll('.dllog .dlrow')].map(x => x.textContent), top: !!sm && !!dt && (sm.compareDocumentPosition(dt) & 4) > 0 }; });
    ok('#660 the day has a short summary above the details', r.top && /2 משימות הושלמו/.test(r.sum) && /1 יצא באמצע/.test(r.sum) && /דילג על 1/.test(r.sum), r.sum);
    { const sk = await B.evaluate(() => window.DAYLOG.sum([[600,'x',0,0,0,0,'s'],[610,'y',0,0,0,0,'k']]).skip); ok('#1521 the summary counts a path step he did not reach (s) like the list shows it', sk === 2, String(sk)); }
    ok('#660 the summary numbers match the lines: 8 of 12 right (4+1+3 of 4+5+3), help ×3', /8 מתוך 12 נכון/.test(r.sum) && /עזרה ×3/.test(r.sum), r.sum);
    ok('#660 what was hard: the half-right mission and the one he said was hard', r.sum.includes(fx.hard) && r.sum.includes(fx.hard2) && /קשה לו/.test(r.sum), r.sum);
    ok('#660 details on tap: closed on another day, the lines in time order with minutes, left-in-the-middle and what he skipped',
      r.open === false && r.rows.length === 4 && /5 דק׳/.test(r.rows[0]) && /3 דק׳/.test(r.rows[1]) && /יצא באמצע/.test(r.rows[1]) && /היה לו קשה/.test(r.rows[1]) && /אמר: היה קשה/.test(r.rows[2]) && /2 דק׳/.test(r.rows[2]), JSON.stringify(r.rows));
    await B.locator('#sPar details.dldet > summary').click(); await sleep(200);
    ok('#660 a tap opens the details', await B.evaluate(() => document.querySelector('#sPar details.dldet').open && document.querySelector('#sPar .dllog .dlrow').offsetHeight > 0));
    { const t = await B.evaluate(() => { window.PDAY.vd = null; window.TAL.parentPanel('day'); const v = document.querySelector('#sPar'), dt = v.querySelector('details.dldet'), n = k => v.querySelectorAll('.dllog .dlrow.dl-' + k).length, sm = (v.querySelector('.dlsum') || {}).textContent || '';
        const g = re => { const m = re.exec(sm); return m ? +m[1] : 0; };
        return { open: dt && dt.open, done: n('c'), sdone: /משימה אחת הושלמה/.test(sm) ? 1 : g(/(\d+) משימות הושלמו/), left: n('q'), sleft: g(/(\d+) יצא באמצע/), sm }; });
      ok('#660 today stays open (live rows + skip buttons) and the summary counts equal the lines (no contradiction)', t.open === true && t.done > 0 && t.done === t.sdone && t.left === t.sleft, JSON.stringify(t)); }
    if (process.env.SHOTS) { await B.evaluate(d => { window.PDAY.vd = d; window.TAL.parentPanel('day'); }, fx.d); await sleep(300); await B.screenshot({ path: path.join(L.SHOTDIR, 'pday-sum-phone.png'), fullPage: true }); await A.evaluate(d => { window.PDAY.vd = d; window.TAL.parentPanel('day'); }, fx.d); await sleep(300); await A.screenshot({ path: path.join(L.SHOTDIR, 'pday-sum-desktop.png'), fullPage: true }); }
    await B.evaluate(() => { window.PDAY.vd = null; window.TAL.parentPanel('day'); }); await sleep(300); }

  // #2806 the Dot's "next by topic" command (pc k:'topic'): the device picks the topic's next mission and makes it the first open one; an undo takes it out again, exactly
  { const r = await A.evaluate(async () => { const O = window.OREN, T = window.TAL, P = window.PDAY, d0 = O.today(), pool = T.dailyPool();
      const by = t => pool.find(id => P.topOf(id) === t && !/^ln-/.test(id)), r = by('readg'), e = by('explore');
      T.S().daily = { d: d0, t: ['math', r, e], done: [1, 0, 0], ch: 'math', cr: [] }; O.realSave.set = O.realSave.set || {}; O.realSave.set.pc = [{ i: 'tp1', k: 'topic', a: 'create', d: d0, t: Date.now(), to: 'kid', by: 'ai' }];
      O.realSave.pcA = {}; O.realSave.pcU = {}; localStorage.setItem('oren4-played', d0); if (O.save.now) delete O.save.now.dv; document.getElementById('sPar').hidden = true; P.apply(); const dl = T.S().daily, j = dl.done.findIndex(x => !x), first = dl.t[j];
      const after = { t: dl.t.slice(), top: P.topOf(first), len: dl.t.length, ran: !!O.realSave.pcA.tp1, r, e };
      O.realSave.set.pc.push({ i: 'tp2', k: 'undo', a: 'tp1', d: d0, t: Date.now(), to: 'kid', by: 'ai' }); P.apply();
      return Object.assign(after, { back: T.S().daily.t.slice(), undone: !!O.realSave.pcU.tp1 }); });
    ok('#2806 next by topic: the device ran it, a mission of that topic is the first open one, the rest keeps its order', r.ran && r.top === 'create' && r.len === 4 && r.t[0] === 'math' && r.t[2] === r.r && r.t[3] === r.e, JSON.stringify(r));
    ok('#2806 the undo takes exactly that mission out again and the device marks it undone', r.undone && JSON.stringify(r.back) === JSON.stringify(['math', r.r, r.e]), JSON.stringify(r.back)); }
  // #2806 receipts on the real device: pcE (effect seen) / pcN (ran, nothing happened) / pcU (undone) tell paRcpt the truth; no 'applied' for a no-op, a waiting skip or an undo that put nothing back
  { const csrc = fs.readFileSync(path.join(L.ROOT, 'core.html'), 'utf8'), rsrc = csrc.slice(csrc.indexOf('/*PA_RCPT*/'), csrc.indexOf('/*/PA_RCPT*/'));   // the device's own paRcpt, as rcpt.test.js runs it
    const r = await A.evaluate(async rsrc => { const { paRcpt } = new Function(rsrc + '; return {paRcpt};')(); const O = window.OREN, T = window.TAL, P = window.PDAY, DL = window.DAYLOG, d0 = O.today(), pool = T.dailyPool(), sl = ms => new Promise(f => setTimeout(f, ms));
      const logged = new Set((((O.save.alog || {})[d0] || {}).e || []).map(x => x[1])), free = pool.filter(id => !/^ln-/.test(id) && id !== 'math' && !logged.has(id)), rm = free[0], em = free[1], out = {}, step0 = window.TAL_step;   // missions with no line in today's log (a logged one counts as done again)
      const reset = () => { T.S().daily = { d: d0, t: ['math', rm, em], done: [1, 0, 0], ch: 'math', cr: [] }; O.realSave.set = O.realSave.set || {}; O.realSave.set.pc = []; O.realSave.pcA = {}; O.realSave.pcE = {}; O.realSave.pcN = {}; O.realSave.pcU = {};
        localStorage.setItem('oren4-played', d0); document.getElementById('sPar').hidden = true; const c = DL.cur(); if (c && !c.end) DL.end('q'); };
      const cmd = (i, k, a) => { O.realSave.set.pc.push({ i, k, a, d: d0, t: Date.now(), to: 'kid', by: 'ai' }); P.apply(); };
      const rc = (a, c, extra) => { const set = { rcpt: { x: Object.assign({ id: 'x', a, s: 'sent', t: 1, c }, extra || {}) } }; paRcpt(set, d0, 5, O.realSave.pcA, O.realSave.pcU, O.realSave.pcE, O.realSave.pcN); paRcpt(set, d0, 6, O.realSave.pcA, O.realSave.pcU, O.realSave.pcE, O.realSave.pcN); return set.rcpt.x.s; };
      const sv = O.realSave; window.TAL_step = () => {};
      // 1 a drop of a mission that is not in the plan: the device took it, nothing happened -> failed
      reset(); cmd('d1', 'drop', 'no-such-mission'); out.dropNoop = { pcA: !!sv.pcA.d1, pcE: !!sv.pcE.d1, pcN: !!sv.pcN.d1, s: rc('change_plan', 'd1') };
      // 2 a drop that works -> applied
      reset(); cmd('d2', 'drop', rm); out.dropOk = { pcE: !!sv.pcE.d2, pcN: !!sv.pcN.d2, plan: T.S().daily.t.slice(), s: rc('change_plan', 'd2') };
      // 3 a skip with no mission playing -> failed
      reset(); cmd('s0', 'now'); out.skipNone = { pcA: !!sv.pcA.s0, pcE: !!sv.pcE.s0, s: rc('skip_now', 's0') };
      // 4 a skip that still waits (12 s): taken (pcA) but not applied; then the parent undoes it: the skip never happens, the undo applies, the skip receipt fails
      reset(); DL.begin(rm); await sl(50); cmd('s1', 'now'); out.wait = { pend: !!P.pending(), pcA: !!sv.pcA.s1, pcE: !!sv.pcE.s1, pcN: !!sv.pcN.s1, s: rc('skip_now', 's1') };
      cmd('u1', 'undo', 's1'); out.cancel = { pend: !!P.pending(), pcU: !!sv.pcU.s1, pcN: !!sv.pcN.s1, skip: rc('skip_now', 's1'), undo: rc('undo_action', 's1', { k: 'pc', cu: 'u1' }), doneRm: T.S().daily.done[1] };
      // 5 a fired skip, undone before the next mission began: his mission is open again and the undo applies
      reset(); DL.begin(rm); await sl(50); cmd('s2', 'now'); O.emit('tq', rm, true); for (let k = 0; k < 40 && !sv.pcE.s2; k++) await sl(100);
      out.fired = { pcE: !!sv.pcE.s2, done: T.S().daily.done[1], s: rc('skip_now', 's2') }; cmd('u2', 'undo', 's2');
      out.fired.back = T.S().daily.done[1]; out.fired.pcU = !!sv.pcU.s2; out.fired.undo = rc('undo_action', 's2', { k: 'pc', cu: 'u2' });
      // 6 a fired skip undone too late (the next mission began): nothing restored, so the undo is failed, never applied
      reset(); DL.begin(rm); await sl(50); cmd('s3', 'now'); O.emit('tq', rm, true); for (let k = 0; k < 40 && !sv.pcE.s3; k++) await sl(100); await sl(30); DL.begin(em); await sl(50); cmd('u3', 'undo', 's3');
      out.late = { pcU: !!sv.pcU.s3, pcN: !!sv.pcN.u3, done: T.S().daily.done[1], undo: rc('undo_action', 's3', { k: 'pc', cu: 'u3' }) };
      // 7 an undo of a command the device never ran (called off first): no effect to undo, the command is failed and the undo applies
      reset(); O.realSave.set.pc.push({ i: 'd9', k: 'drop', a: rm, d: d0, t: Date.now(), to: 'kid', by: 'ai' }, { i: 'u9', k: 'undo', a: 'd9', d: d0, t: Date.now() + 1, to: 'kid', by: 'ai' }); P.apply();
      out.called = { plan: T.S().daily.t.slice(), pcN: !!sv.pcN.d9, drop: rc('change_plan', 'd9'), undo: rc('undo_action', 'd9', { k: 'pc', cu: 'u9' }) };
      window.TAL_step = step0; out.rm = rm; return out; }, rsrc);
    const J = JSON.stringify(r);
    ok('#2806 a drop of a mission that is not in the plan: the device took it but nothing happened -> pcN, receipt failed (not applied)', r.dropNoop.pcA && !r.dropNoop.pcE && r.dropNoop.pcN && r.dropNoop.s === 'failed', J);
    ok('#2806 a drop that changes the plan: pcE and applied', r.dropOk.pcE && !r.dropOk.pcN && !r.dropOk.plan.includes(r.rm) && r.dropOk.s === 'applied', J);
    ok('#2806 a skip with no mission playing: nothing happened -> failed', r.skipNone.pcA && !r.skipNone.pcE && r.skipNone.s === 'failed', J);
    ok('#2806 a skip still waiting for its safe moment is taken but NOT applied (stays seen)', r.wait.pend && r.wait.pcA && !r.wait.pcE && !r.wait.pcN && r.wait.s === 'seen', J);
    ok('#2806 undo of a waiting skip: the skip is cancelled (never happens), the undo applies, the skip receipt fails', !r.cancel.pend && r.cancel.pcU && r.cancel.pcN && r.cancel.skip === 'failed' && r.cancel.undo === 'applied' && r.cancel.doneRm === 0, J);
    ok('#2806 a fired skip: effect seen (pcE), applied; undo before the next mission puts his mission back (done 2 -> 0) and applies', r.fired.pcE && r.fired.done === 2 && r.fired.s === 'applied' && r.fired.back === 0 && r.fired.pcU && r.fired.undo === 'applied', J);
    ok('#2806 an undo of a fired skip that is too late restores nothing: no pcU, undo failed (never applied with nothing restored)', !r.late.pcU && r.late.pcN && r.late.done !== 0 && r.late.undo === 'failed', J);
    ok('#2806 a command called off before the device ran it: the plan is unchanged, the command fails, its undo applies', r.called.plan.includes(r.rm) && r.called.pcN && r.called.drop === 'failed' && r.called.undo === 'applied', J); }
  await playingNoRows(b, errs);
  await longGoal(b, errs, 320, 640); await longGoal(b, errs, 390, 844); await longGoal(b, errs, 1366, 768);
  ok('no page errors', !errs.length, errs.join(' | '));
  await b.close(); srv.close(); L.finish('pday', res);
})().catch(e => { console.error(e); srv.close(); L.finish('pday', res.concat(['FAIL crashed: ' + e.message])); });
