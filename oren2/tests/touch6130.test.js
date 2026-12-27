// #6130: letter tracing pays once per letter, a failed check is judged once until the drawing changes, and only the first finger draws / turns the clock.
// Touches are real browser touches (CDP), so each finger is its own pointer id and the page's own event handlers run.
const W = require('./walk');
const L = require('./lib');
const { chromium } = require('playwright');
const { sleep } = L;
(async () => {
  const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
  const b = await chromium.launch();
  const ctx = await b.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  await ctx.addInitScript(() => { try { localStorage.clear(); } catch (e) {} window.__fast = true; window.__noFamily = true; });
  const p = await ctx.newPage(); const errs = []; p.on('pageerror', e => errs.push(e.message)); p.on('dialog', d => d.dismiss());
  await p.goto(L.URL); await L.noCoach(p);
  await p.evaluate(() => { const O = window.OREN; O.save.story.intro = 1; window.TAL.S().prof = { an: 'cat', col: '#3a8fc4', love: 'art' }; O.showMap();
    window.__ev = []; const a = O.evAns; O.evAns = function (good, o) { window.__ev.push({ good, m: o && o.m }); return a.apply(this, arguments); };
    window.__done = []; O.on('tlDone', id => window.__done.push(id)); });
  const cdp = await ctx.newCDPSession(p);
  const fingers = new Map();   // id -> [x, y] of the fingers now down
  const points = () => [...fingers].map(([id, [x, y]]) => ({ x, y, id }));
  const frame = () => p.evaluate(() => new Promise(r => requestAnimationFrame(() => setTimeout(r, 30))));   // touch moves are delivered with the next frame
  const send = async type => { await cdp.send('Input.dispatchTouchEvent', { type, touchPoints: points() }); await frame(); };
  const down = async (id, at) => { fingers.set(id, at); await send('touchStart'); };
  const move = async (id, at) => { fingers.set(id, at); await send('touchMove'); };
  const up = async id => { const [x, y] = fingers.get(id); fingers.delete(id); await cdp.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: fingers.size ? [{ x, y, id }] : [] }); await frame(); };   // a touchEnd that names one finger lifts only it
  const cancel = async () => { fingers.clear(); await send('touchCancel'); };   // cancels every finger

  // --- tracing ---
  const n = await p.evaluate(() => window.TAL.WRITE.AB.length);
  const open = i => p.evaluate(i => { const T = window.TAL; document.querySelector('#ov').hidden = true; T.ACT['write-trace'].run(() => {}); document.querySelector('#sTal .dmore').click(); document.querySelectorAll('#sTal .abb')[i].click(); }, i);
  const triple = () => p.evaluate(() => { window.__wr.ok(); window.__wr.ok(); window.__wr.ok(); });
  const state = () => p.evaluate(() => ({ ev: window.__ev.filter(e => e.m === 'write-trace'), gems: window.OREN.save.gems | 0, done: window.__done.filter(x => x === 'write-trace').length }));
  const fresh = () => p.evaluate(() => { window.__ev.length = 0; window.__done.length = 0; });
  const w1 = await W.walkScreens([...Array(n).keys()], i => open(i), async () => {
    await fresh(); const g0 = (await state()).gems;
    await p.evaluate(() => window.__wr.fill()); await triple();
    const s = await state();
    return s.ev.length === 1 && s.ev[0].good && s.gems - g0 === 3 ? true : 'answers ' + s.ev.length + ', gems +' + (s.gems - g0);
  });
  res.push(W.walkLine('#6130 three quick taps on done pay a letter once', w1));

  // the last letter of the round: the mission once, gems once, the usual end card
  const next = async () => { const before = await p.evaluate(() => document.querySelector('#sTal .wrl').textContent);
    for (let k = 0; k < 100; k++) { await sleep(30); if (await p.evaluate(b => { const l = document.querySelector('#sTal .wrl'); return !!l && l.textContent !== b && !document.querySelector('#sTal .wrbox.done'); }, before)) return; } };
  await open(0); await fresh();
  for (let k = 0; k < 3; k++) { await p.evaluate(() => window.__wr.fill()); await triple(); await next(); }
  await p.evaluate(() => window.__wr.fill()); const g3 = (await state()).gems; await triple(); await sleep(600);
  const end = await state(); const card = await p.evaluate(() => !document.querySelector('#ov').hidden && !!document.querySelector('#ov [data-act="next"]'));
  ok('#6130 last letter: mission recorded once, one answer per letter, the round ends as usual', end.done === 1 && end.ev.length === 4 && card, JSON.stringify({ done: end.done, ev: end.ev.length, card, gems: end.gems - g3 }));

  // failed check: judged once until the drawing changes
  const guide = () => p.evaluate(() => window.__wr.guide());
  await open(0); await fresh();
  let g = await guide();
  await p.evaluate(g => window.__wr.stroke(g.slice(0, 3)), g); await triple();
  let s = await state();
  ok('#6130 tapping done again on an unchanged failed drawing records one wrong answer', s.ev.length === 1 && !s.ev[0].good, String(s.ev.length));
  await p.evaluate(() => window.__wr.stroke([[2, 2], [60, 2], [90, 2]])); await triple();   // a stray line is taken away: nothing changed
  s = await state(); ok('#6130 a stray line that is taken away does not re-open the check', s.ev.length === 1, String(s.ev.length));
  await p.evaluate(g => window.__wr.stroke(g.slice(3, 6)), g); await triple();
  s = await state(); ok('#6130 after a new line, done is checked again', s.ev.length === 2, String(s.ev.length));
  await p.evaluate(() => document.querySelector('#sTal .bigbtn.plain').click()); await p.evaluate(g => window.__wr.stroke(g.slice(0, 3)), g); await triple();
  s = await state(); ok('#6130 after erase and a redraw, done is checked again', s.ev.length === 3, String(s.ev.length));
  await p.evaluate(() => { window.__wr.fill(); document.querySelector('#sTal .bigbtn.plain').click(); window.__wr.fill(); }); await triple();
  const fb = await p.evaluate(() => document.querySelector('#sTal .lcap').textContent);
  s = await state(); ok('#6130 erase alone re-opens the check', s.ev.length === 4 && s.ev[3].good && /מְצֻיָּן/.test(fb), JSON.stringify(s.ev.map(e => e.good)));

  // second finger while tracing
  const canvas = () => p.evaluate(() => { const r = document.querySelector('#sTal .wrc').getBoundingClientRect(); return { x: r.left, y: r.top, w: r.width }; });
  const ink = () => p.evaluate(() => ({ s: window.__wr.strokes(), k: window.__wr.inkN(), px: document.querySelector('#sTal .wrc').toDataURL() }));
  const second = async (label, lift) => {
    await open(0); const r = await canvas(), at = (x, y) => [r.x + x * r.w / 300, r.y + y * r.w / 300];
    g = await guide(); const a = at(...g[0]), c = at(...g[Math.min(8, g.length - 1)]);
    await down(1, a); await move(1, c);
    const before = await ink();
    await down(2, at(280, 280)); await move(2, at(20, 280)); await move(2, at(150, 20)); await lift();
    const after = await ink();
    ok('#6130 tracing: a second finger that goes down, moves and ' + label + ' changes nothing', before.k > 0 && after.s === before.s && after.k === before.k && after.px === before.px, `strokes ${before.s}->${after.s}, ink ${before.k}->${after.k}`);
    return { at, before, g };
  };
  { const { at, before, g } = await second('lifts', () => up(2));
    await move(1, at(...g[Math.min(20, g.length - 1)])); const more = await ink();
    ok('#6130 tracing: the first finger keeps drawing after the second lifted', more.k > before.k, `${before.k}->${more.k}`);
    await up(1);
    const s0 = (await ink()).s; await down(3, at(...g[1])); await move(3, at(...g[4])); await up(3);
    ok('#6130 tracing: after the first finger lifts the next one draws', (await ink()).s === s0 + 1, String((await ink()).s)); }
  { await open(0); const r = await canvas(), at = (x, y) => [r.x + x * r.w / 300, r.y + y * r.w / 300]; g = await guide();
    await down(1, at(...g[0])); await move(1, at(...g[4])); await cancel(); const s0 = (await ink()).s;
    await down(2, at(...g[5])); await move(2, at(...g[9])); await up(2);
    ok('#6130 tracing: after the first finger is cancelled the next one draws', (await ink()).s === s0 + 1, s0 + '->' + (await ink()).s); }

  // --- turnable clock ---
  await p.evaluate(() => { const O = window.__oren4; O.playLevel(O.ALLLV.find(l => l.id === 'time-half-1'), [O.GT.set([30], 3, 30)]); }); await sleep(300);
  await p.locator('#qa svg.clock.set').scrollIntoViewIfNeeded();
  const cg = await p.evaluate(() => { const r = document.querySelector('#qa svg.clock.set').getBoundingClientRect(); return { x: r.left + r.width / 2, y: r.top + r.height / 2, R: r.width / 2 }; });
  const dial = (deg, f = .72) => [cg.x + f * cg.R * Math.sin(deg * Math.PI / 180), cg.y - f * cg.R * Math.cos(deg * Math.PI / 180)];
  const T = () => p.evaluate(() => +document.querySelector('#qa svg.clock.set').dataset.t);
  const t0 = await T();
  await down(1, dial(t0 % 60 * 6)); await move(1, dial(90)); const t1 = await T();
  await down(2, dial(200)); await move(2, dial(270)); const onClock = await T(); await up(2); const onClockUp = await T();
  ok('#6130 clock: a second finger on the clock does not change the time', t1 % 60 === 15 && onClock === t1 && onClockUp === t1, [t1, onClock, onClockUp].join());
  await down(2, [8, 830]); await move(2, [200, 820]); await move(2, [380, 600]); await up(2); const away = await T();
  ok('#6130 clock: a second finger elsewhere does not change the time', away === t1, t1 + '->' + away);
  await move(1, dial(180)); const t2 = await T();
  ok('#6130 clock: the first finger still turns the hand', t2 % 60 === 30, String(t2));
  await up(1);
  await down(3, dial(180)); await move(3, dial(270)); const t3 = await T(); await cancel();
  ok('#6130 clock: after the first finger lifts the next one turns the hand', t3 % 60 === 45, String(t3));
  await down(4, dial(270)); await move(4, dial(0)); const t4 = await T(); await up(4);
  ok('#6130 clock: after a cancel the next finger turns the hand', t4 % 60 === 0, String(t4));
  ok('no page errors', !errs.length, errs.slice(0, 3).join(' | '));
  await b.close();
  L.finish('touch6130', res);
})();
