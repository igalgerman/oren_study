// Checkers (#2392): guided capture tutorial (a forced-capture demo, two guided captures), then a short game on a small 6x6 board.
// Part A (node): the rules engine on synthetic positions (legal steps, captures, forced capture, kings, the gentle bot).
// Part B (browser): every screen walked (tests/walk.js, #745): kid text with nikud, one main action, no horizontal scroll, board fits the viewport; the tutorial and the game played.
// Usage: node tests/checkers.test.js [desktop|phone]
const { chromium } = require('playwright');
const L = require('./lib.js');
const W = require('./walk.js');
const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
const E = require('../checkers.js');
const hebBad = t => (t.match(/[א-תְ-ׇ]+/g) || []).some(w => (w.match(/[א-ת]/g) || []).length > 1 && !/[ְ-ׇ]/.test(w));
const nm = s => 'abcdef'[s % 6] + (6 - Math.floor(s / 6));      // square name: column letter + row number from the bottom
const key = m => nm(m.f) + '-' + nm(m.t);
const P = (rows, t = 'w') => E.fromRows(rows, t);

// ---- A. engine on synthetic positions ----
{ const p = P(E.START_ROWS);
  ok('start: 6 men each on the dark squares of a 6x6 board', p.b.filter(x => x === 'w').length === 6 && p.b.filter(x => x === 'b').length === 6 && p.b.length === 36);
  ok('start: white has 5 legal steps and no capture', E.moves(p).length === 5 && E.moves(p).every(m => !m.caps.length), E.moves(p).map(key).join()); }
{ const p = P(['......', '......', '...b..', '..w...', '......', 'w.....']);
  const ms = E.moves(p);
  ok('forced capture: with a jump available, the only legal move is the jump (the other man has steps but may not use them)', ms.length === 1 && key(ms[0]) === 'c3-e5' && ms[0].caps.length === 1, ms.map(key).join());
  const q = E.make(p, ms[0]); ok('the jump removes the jumped man and moves the jumper', q.b.filter(x => x === 'b').length === 0 && q.b[1 * 6 + 4] === 'w' && q.t === 'b'); }
{ const p = P(['......', '......', '......', '.b.b..', '......', '..w...']); // no capture: plain forward steps only
  ok('a man steps forward only, one square', E.moves(p).length === 2 && E.moves(p).every(m => m.t < m.f)); }
{ const p = P(['......', '......', '...b..', '......', '.b....', 'w.....']);
  const ms = E.moves(p); ok('a double jump is one move (chain), both men removed', ms.length === 1 && ms[0].caps.length === 2 && key(ms[0]) === 'a1-e5', ms.map(key).join()); }
{ const p = P(['......', '..w...', '......', '......', '......', '.....b'], 'w');
  const m = E.moves(p).find(x => nm(x.t) === 'b6' || nm(x.t) === 'd6'); const q = E.make(p, m);
  ok('a man reaching the far row becomes a king', q.b.includes('W'));
  const k = P(['......', '......', '..W...', '......', '......', '.....b']); ok('a king steps in all four directions', E.moves(k).length === 4); }
{ const p = P(['b.....', '......', '......', '......', '......', '......'], 'b'); // black man cornered by nothing: still can move; and a side with no move is stuck
  ok('status: a side with no legal move is stuck', E.status(P(['......', '......', '......', '......', '......', 'w.....'], 'b')) === 'stuck' && E.status(p) === ''); }
{ let bad = 0, n = 0; const rr = (() => { let s = 5; return () => (s = (s * 1103515245 + 12345) & 0x7fffffff) / 0x7fffffff; })();
  for (let g = 0; g < 30; g++) { let p = P(E.START_ROWS); for (let k = 0; k < 80; k++) { const ms = E.moves(p); if (!ms.length) break; const m = k % 2 ? E.botPick(p, rr) : ms[Math.floor(rr() * ms.length)]; n++;
    if (!ms.some(x => x.f === m.f && x.t === m.t)) bad++; p = E.make(p, m); } }
  ok(`bot and random play only legal moves (${n} moves)`, bad === 0 && n > 300); }
{ const p = P(['......', '......', '..b...', '...w..', '......', '......'], 'b'); const ms = E.moves(p);
  ok('the bot also must capture when it can', ms.every(m => m.caps.length) && E.botPick(p, Math.random).caps.length === 1);
  // the bot avoids stepping next to a man that takes it
  ok('the bot prefers a step that is not captured right away', (() => { for (let i = 0; i < 20; i++) { const m = E.botPick(P(['.b....', '......', '......', '...w..', '......', '......'], 'b'), Math.random); const a = E.make(P(['.b....', '......', '......', '...w..', '......', '......'], 'b'), m); if (E.moves(a).some(x => x.caps.length)) return false; } return true; })()); }

(async () => {
  const b = await chromium.launch(); const ctx = await b.newContext(L.VIEWPORT);
  await ctx.addInitScript(() => { try { localStorage.clear(); } catch (e) {} window.__fast = true; window.__noFamily = true; });
  const p = await ctx.newPage(); const errs = []; p.on('pageerror', e => errs.push(e.message));
  await p.goto(L.URL); await L.noCoach(p);
  await p.evaluate(() => { const O = window.OREN; O.save.story.intro = 1; O.save.set = { brk: 0, hide: {} }; });
  await p.evaluate(() => { window.__evs = []; const O = window.OREN, t0 = O.track; O.track = function (k, d) { if (k === 'cgame') window.__evs.push(Object.assign({}, d)); return t0 && t0.apply(this, arguments); }; }); // #3131
  const ovOpen = () => p.evaluate(() => !document.querySelector('#ov').hidden);

  const missingVoice = await p.evaluate(() => {
    const T = window.TAL;
    const clips = new Set(T.choiceList());
    return [...Object.values(window.CHECKERS.TEXT), 'הַמְשֵׁךְ'].filter(line => !clips.has(T.spk(line)));
  });
  ok('checkers text and demo button are registered for voice pre-generation', missingVoice.length === 0, missingVoice.join(' | '));

  // ---- B1. the hub shows the checkers tile and it starts the tutorial ----
  await p.evaluate(() => { document.querySelector('#ov').hidden = true; const T = window.TAL; T.openBuilding(T.BUILD.find(b => b.id === 'games')); }); await L.sleep(150);
  const tiles = await p.evaluate(() => [...document.querySelectorAll('#sTal .gameshub .actc')].map(c => c.dataset.act));
  ok('the games hub has a checkers tile next to chess', tiles.includes('game:checkers') && tiles.includes('game:chess'), tiles.join());
  await p.evaluate(() => document.querySelector('.actc[data-act="game:checkers"]').click()); await L.sleep(200);
  ok('the tile opens the first tutorial screen (a board and the demo)', await p.evaluate(() => !!document.querySelector('#sTal .ckb') && window.CHECKERS.cur.screen === 'demo'));

  // ---- B2. kid text ----
  const KT = await p.evaluate(() => Object.values(window.CHECKERS.TEXT));
  ok('kid text: Hebrew with full nikud, no digits, positive', KT.length >= 8 && KT.every(t => !/\d/.test(t) && !hebBad(t) && !/לא נכון|טעית|שגיאה|נכשלת|הפסדת/.test(t)), KT.filter(t => /\d/.test(t) || hebBad(t)).join('|'));

  // ---- B3. walk every screen: one main action, a visible way back, the board fits, no horizontal scroll ----
  const SC = ['demo', 'cap1', 'cap2', 'game'];
  const openScr = async id => {
    await p.evaluate(id => { document.querySelector('#ov').hidden = true; window.CHECKERS.run(() => {}, id); }, id);
    await L.sleep(250);
  };
  const w = await W.walkScreens(SC, openScr,
    async id => p.evaluate(() => {
      const vis = e => e && e.offsetParent !== null && getComputedStyle(e).visibility !== 'hidden';
      const btns = [...document.querySelectorAll('#sTal button')].filter(vis);                     // buttons inside the screen
      const main = btns.filter(e => e.classList.contains('ckn'));
      const bd = document.querySelector('#sTal .ckb'); if (!bd) return 'no board'; const r = bd.getBoundingClientRect();
      if (r.width < 200 || r.left < -1 || r.right > innerWidth + 1 || r.bottom > innerHeight + 1) return 'board does not fit ' + Math.round(r.left) + ',' + Math.round(r.right) + ',' + Math.round(r.bottom);
      if (document.documentElement.scrollWidth > innerWidth + 1) return 'horizontal scroll';
      if (main.length > 1) return main.length + ' main buttons';
      const back = ['btnBack', 'btnHome'].some(i => vis(document.getElementById(i)));
      if (!back) return 'no back control';
      if (!document.querySelector('#sTal .cksay') || !document.querySelector('#sTal .cksay').textContent.trim()) return 'no sentence';
      return true; }));
  res.push(W.walkLine('every checkers screen: board fits, one main action, back control, a sentence, no horizontal scroll', w));

  const voiceWalk = await W.walkScreens([...SC, 'demo-complete'], async id => {
    if (id === 'demo-complete') {
      await openScr('demo');
      await p.locator('#sTal .ckn').waitFor({ state: 'visible', timeout: 5000 });
    } else {
      await p.evaluate(id => window.CHECKERS.run(() => {}, id), id);
    }
  }, async () => p.evaluate(() => {
    const T = window.TAL;
    const clips = new Set(T.choiceList());
    const sentence = document.querySelector('#sTal .cksay')?.textContent.trim();
    if (!sentence) return 'no sentence';
    const lines = [sentence, ...[...document.querySelectorAll('#sTal .ckn:not([hidden])')].map(e => e.textContent.trim())];
    const missing = lines.filter(line => !clips.has(T.spk(line)));
    return missing.length ? 'missing voice registration for ' + missing.join(' | ') : true;
  }));
  res.push(W.walkLine('every checkers screen has its shown lines registered for voice pre-generation', voiceWalk));

  // ---- B4. the tutorial ----
  await p.evaluate(() => { document.querySelector('#ov').hidden = true; window.CHECKERS.run(() => {}, 'demo'); }); await L.sleep(100);
  const d1 = await p.evaluate(() => ({ must: document.querySelectorAll('#sTal .ckb .cq.must').length, text: document.querySelector('#sTal .cksay').textContent }));
  ok('demo: the man that must jump glows, the sentence says a jump is a must', d1.must === 1 && d1.text.includes('חַיָּבִים'), JSON.stringify(d1));
  // the demo board takes no taps: tapping the glowing man and its landing square must not break the demo (reviewer bug)
  await p.evaluate(() => { const c = window.CHECKERS.cur; c.tapSq(c.jumper); c.tapSq(c.landing); }); await L.sleep(400);
  ok('demo: taps on the demo board do nothing (no selection, no landing dots)', await p.evaluate(() => document.querySelectorAll('#sTal .ckb .cq.sel,#sTal .ckb .dot').length === 0));
  await L.sleep(1800);
  ok('demo: after taps the demo still plays and shows the button, no page error', await p.evaluate(() => { const b = document.querySelector('#sTal .ckn'); return !!b && !b.hidden; }) && errs.length === 0, errs.join('|'));
  for (let k = 0; k < 40 && (await p.evaluate(() => window.CHECKERS.cur.screen)) === 'demo'; k++) { await L.sleep(100); const n = await p.evaluate(() => { const e = document.querySelector('#sTal .ckn'); if (e && e.offsetParent) { e.click(); return 1; } return 0; }); if (n) break; }
  await L.sleep(200);
  ok('demo: after the jump is shown the one button goes on to the first guided capture', await p.evaluate(() => window.CHECKERS.cur.screen === 'cap1'));
  // wrong tap first: a non-capturing man may not move; the forced capture is shown again
  const wrong = await p.evaluate(() => { const C = window.CHECKERS; const bad = C.cur.tapSq(C.cur.decoy); return { sel: document.querySelectorAll('#sTal .ckb .cq.sel').length, dots: document.querySelectorAll('#sTal .ckb .dot').length, scr: C.cur.screen, must: document.querySelectorAll('#sTal .ckb .cq.must').length }; });
  ok('guided capture 1: tapping the man that has no jump selects nothing and the jumper still glows', wrong.sel === 0 && wrong.dots === 0 && wrong.scr === 'cap1' && wrong.must === 1, JSON.stringify(wrong));
  await p.evaluate(() => { const c = window.CHECKERS.cur; c.tapSq(c.jumper); }); await L.sleep(50);
  const sel = await p.evaluate(() => ({ sel: document.querySelectorAll('#sTal .ckb .cq.sel').length, dots: document.querySelectorAll('#sTal .ckb .dot').length }));
  ok('guided capture 1: tapping the jumper shows exactly the landing square', sel.sel === 1 && sel.dots === 1, JSON.stringify(sel));
  await p.evaluate(() => { const c = window.CHECKERS.cur; c.tapSq(c.landing); }); await L.sleep(500);
  ok('guided capture 1 done: goes on to guided capture 2', await p.evaluate(() => window.CHECKERS.cur.screen === 'cap2'));
  await p.evaluate(() => { const c = window.CHECKERS.cur; c.tapSq(c.jumper); c.tapSq(c.landing); }); await L.sleep(500);
  ok('guided capture 2 done: the small game starts, white (the kid) first', await p.evaluate(() => window.CHECKERS.cur.screen === 'game' && window.CHECKERS.cur.turn() === 'w'));

  // a blocked man in the start position: no false "you must jump", no error counted
  await p.evaluate(() => { document.querySelector('#ov').hidden = true; window.CHECKERS.run(() => {}, 'game'); }); await L.sleep(200);
  const blk = await p.evaluate(() => { const c = window.CHECKERS.cur; c.tapSq(5 * 6); return { t: document.querySelector('#sTal .cksay').textContent, T: window.CHECKERS.TEXT }; });
  ok('game: tapping a blocked man on the first turn does not say a jump is a must', blk.t !== blk.T.must && blk.t === blk.T.blocked, blk.t);
  ok('game: that tap counts no error', await p.evaluate(() => window.CHECKERS.cur.errs() === 0));
  // #3131 the game opened above and was left for the tutorial: one start and one leave, no end; the done mark is not written
  await L.sleep(800);
  const ev1 = await p.evaluate(() => window.__evs.slice());
  ok('a checkers game left before its end logs a start and a leave per game left (the open one has none), no end', ev1.filter(e => e.md === 'checkers' && e.a === 'start').length >= 1 && ev1.filter(e => e.a === 'leave').length >= 1 && ev1.filter(e => e.a === 'leave').length === ev1.filter(e => e.a === 'start').length - 1 && ev1.every(e => e.a !== 'end'), JSON.stringify(ev1));
  ok('leaving a game early does not write the done mark', await p.evaluate(() => !(window.TAL.S().ck && window.TAL.S().ck.done)));
  await p.evaluate(() => { window.__evs.length = 0; });
  await p.evaluate(() => { document.querySelector('#ov').hidden = true; window.CHECKERS.run(() => {}, 'demo'); window.CHECKERS.run(() => {}, 'cap2'); window.CHECKERS.cur.tapSq(window.CHECKERS.cur.jumper); window.CHECKERS.cur.tapSq(window.CHECKERS.cur.landing); }); await L.sleep(700);
  // ---- B5. the game: play to the end with legal moves; the result card shows ----
  let guard = 0; while (guard++ < 150 && !(await ovOpen())) { await p.evaluate(() => window.CHECKERS.solve()); await L.sleep(60); }
  ok('the small game ends with the result card (win, loss or the move limit)', await ovOpen(), 'moves tried ' + guard);
  const ev2 = await p.evaluate(() => window.__evs.slice()), g2 = ev2.filter(e => e.md === 'checkers');
  ok('a played checkers game logs one start and one end (result, moves, seconds), ids and numbers only', g2.filter(e => e.a === 'start').length === 1 && g2.filter(e => e.a === 'end').length === 1 && /^(win|lose)$/.test((g2.find(e => e.a === 'end') || {}).res) && (g2.find(e => e.a === 'end') || {}).mv > 0 && typeof (g2.find(e => e.a === 'end') || {}).sec === 'number' && !/[֐-׿]/.test(JSON.stringify(ev2)), JSON.stringify(ev2));
  ok('after the game the tutorial is marked done in the save', await p.evaluate(() => !!(window.TAL.S().ck && window.TAL.S().ck.done)));
  ok('no page errors', errs.length === 0, errs.join('|'));
  await b.close();
  L.finish('checkers', res);
})();
