// #2393 Backgammon pack (backgammon.js): the rules engine on synthetic positions and dice (legal moves only), the guided allocation lessons,
// a short play against a gentle bot, and every screen walked at phone 390x844 and desktop 1366x768 (tests/walk.js, #745).
// Usage: node tests/backgammon.test.js [desktop|phone]
const { chromium } = require('playwright');
const L = require('./lib.js');
const W = require('./walk');
const E = require('../backgammon.js');
const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));

// ---- rules engine (node, synthetic positions and dice) ----
const P = (w, b, o = {}) => { const pts = Array(25).fill(0); for (const [p, n] of Object.entries(w)) pts[p] = n; for (const [p, n] of Object.entries(b)) pts[p] = -n;
  return { pts, bar: Object.assign({ w: 0, b: 0 }, o.bar), off: Object.assign({ w: 0, b: 0 }, o.off), t: o.t || 'w' }; };
const sum = (st, s) => { let n = st.bar[s] + st.off[s]; for (let p = 1; p <= 24; p++) n += s === 'w' ? Math.max(0, st.pts[p]) : Math.max(0, -st.pts[p]); return n; };
const key = m => m.f + '>' + m.t;
ok('start position: 15 checkers each, white moves down, black up', sum(E.START, 'w') === 15 && sum(E.START, 'b') === 15 && E.START.pts[24] === 2 && E.START.pts[1] === -2);
ok('a die moves one checker: white goes down, black goes up', E.singles(P({ 10: 1 }, {}), 3).map(key).join() === '10>7' && E.singles(P({}, { 10: 1 }, { t: 'b' }), 3).map(key).join() === '10>13');
ok('a point with two enemy checkers is closed, one is a blot that is hit', (() => { const st = P({ 10: 1 }, { 7: 2, 6: 1 }); return E.singles(st, 3).length === 0 && E.singles(st, 4).map(m => m.hit).join() === 'true'; })());
ok('hitting sends the enemy to the bar', (() => { const st = P({ 10: 1 }, { 6: 1 }); const m = E.singles(st, 4)[0]; const a = E.apply(st, m); return a.bar.b === 1 && a.pts[6] === 1 && a.pts[10] === 0; })());
ok('a checker on the bar must enter first, with a die d at point 25-d (white)', (() => { const st = P({ 10: 1 }, {}, { bar: { w: 1 } }); const m = E.singles(st, 4); return m.length === 1 && m[0].f === 'bar' && m[0].t === 21; })());
ok('entering onto a closed point is refused (no move at all)', (() => { const st = P({ 10: 1 }, { 21: 2 }, { bar: { w: 1 } }); return E.singles(st, 4).length === 0 && E.turns(st, [4, 4]).every(t => t.length === 0); })());
ok('no bearing off while a checker is outside the home board', E.singles(P({ 3: 1, 9: 1 }, {}), 6).every(m => m.t !== 'off'));
ok('bearing off: exact die, or a bigger die only from the farthest checker', (() => { const st = P({ 3: 1, 2: 1 }, {}); const k3 = E.singles(st, 3).map(key), k6 = E.singles(st, 6).map(key), k5 = E.singles(P({ 2: 1 }, {}), 5).map(key); return k3.includes('3>off') && !k3.includes('2>off') && k6.join() === '3>off' && k5.join() === '2>off'; })());
ok('black bears off at the other end', E.singles(P({}, { 24: 1, 22: 1 }, { t: 'b' }), 1).map(key).sort().join() === '22>23,24>off');
ok('a turn uses both dice when it can; either order is allowed', (() => { const ts = E.turns(P({ 10: 1, 8: 1 }, {}), [4, 2]); return ts.length > 0 && ts.every(t => t.length === 2) && ts.some(t => t[0].d === 4) && ts.some(t => t[0].d === 2); })());
ok('doubles give four moves', (() => { const ts = E.turns(P({ 12: 2 }, {}), [2, 2]); return ts.length > 0 && ts.every(t => t.length === 4 && t.every(m => m.d === 2)); })());
ok('one checker can take both dice (3 then 2), two checkers can take one each', (() => { const ts = E.turns(P({ 9: 1, 8: 1 }, {}), [3, 2]); const one = ts.some(t => t[0].f === t[1].t || t[0].t === t[1].f), two = ts.some(t => t[0].f !== t[1].f && t[0].t !== t[1].f); return one && two; })());
ok('if only one die can be played, the bigger one is forced', (() => { const st = P({ 9: 1 }, { 4: 2 }); const ts = E.turns(st, [2, 3]); return E.singles(st, 2).length > 0 && E.singles(st, 3).length > 0 && ts.length === 1 && ts[0].length === 1 && ts[0][0].d === 3; })());
ok('a die that blocks the other is not forced: the order that plays both dice wins', (() => { const st = P({ 10: 1 }, { 6: 2 }); const ts = E.turns(st, [4, 3]); return ts.length > 0 && ts.every(t => t.length === 2 && t[0].d === 3 && t[1].d === 4); })());
ok('no legal move: the only turn is the empty one', (() => { const st = P({ 3: 1 }, { 1: 2, 2: 2 }); const ts = E.turns(st, [1, 2]); return ts.length === 1 && ts[0].length === 0; })());
ok('every move of every turn is a legal single move at that moment (random positions and dice)', (() => {
  let seed = 11; const rr = () => (seed = (seed * 1103515245 + 12345) & 0x7fffffff) / 0x7fffffff; let bad = 0, n = 0;
  for (let g = 0; g < 40; g++) { let st = E.START; for (let k = 0; k < 40 && !E.won(st); k++) { const dice = [1 + Math.floor(rr() * 6), 1 + Math.floor(rr() * 6)]; const ts = E.turns(st, dice); const t = ts[Math.floor(rr() * ts.length)]; let s = st;
    for (const m of t) { const ok1 = E.singles(s, m.d).some(x => key(x) === key(m)); if (!ok1) bad++; s = E.apply(s, m); n++; if (sum(s, 'w') !== 15 || sum(s, 'b') !== 15) bad++; }
    st = E.endTurn(s); } }
  return bad === 0 && n > 500; })());
ok('the bot plays only legal turns and a short game always ends', (() => {
  let seed = 5, ended = 0; const rr = () => (seed = (seed * 1103515245 + 12345) & 0x7fffffff) / 0x7fffffff;
  for (let g = 0; g < 6; g++) { let st = E.SHORT; let k = 0; for (; k < 600 && !E.won(st); k++) { const dice = [1 + Math.floor(rr() * 6), 1 + Math.floor(rr() * 6)]; const ts = E.turns(st, dice); const t = E.botPick(st, dice, rr);
    if (!ts.some(x => JSON.stringify(x) === JSON.stringify(t))) return false; let s = st; for (const m of t) s = E.apply(s, m); st = E.endTurn(s); } if (E.won(st)) ended++; }
  return ended === 6; })());
ok('the short game: 5 checkers each, contact at the start', sum(E.SHORT, 'w') === 5 && sum(E.SHORT, 'b') === 5);
// the lessons: every lesson is solvable, and a wrong allocation exists (it is a real choice)
ok('4 guided lessons with dice 1-6', E.STEPS.length === 4 && E.STEPS.every(s => s.dice.length === 2 && s.dice.every(d => d >= 1 && d <= 6)));
E.STEPS.forEach((s, i) => {
  const ts = E.turns(s.pos, s.dice); const good = ts.filter(t => s.goal(t.reduce((a, m) => E.apply(a, m), s.pos)));
  ok(`lesson ${i + 1} (${s.id}): has a winning allocation, and also a wrong one (a real choice); the hint is a legal first move`, good.length > 0 && good.length < ts.length && !!E.hintMove(s) && ts.some(t => key(t[0]) === key(E.hintMove(s))), `${good.length}/${ts.length}`);
});
ok('lesson 3: a closed point (two enemy checkers) is never a legal landing', (() => { const s = E.STEPS[2]; const closed = []; for (let q = 1; q <= 24; q++) if (s.pos.pts[q] <= -2) closed.push(q); return closed.length > 0 && s.dice.every(d => E.singles(s.pos, d).every(m => !closed.includes(m.t))); })());

(async () => {
  const b = await chromium.launch(); const ctx = await b.newContext(L.VIEWPORT);
  await ctx.addInitScript(() => { try { localStorage.clear(); } catch (e) {} window.__fast = true; window.__noFamily = true; });
  const p = await ctx.newPage(); const errs = []; p.on('pageerror', e => errs.push(e.message)); p.on('dialog', d => d.dismiss());
  await p.goto(L.URL); await L.noCoach(p);
  ok('the pack is in the page', await p.evaluate(() => !!(window.BGM && window.BGM.runMap)));
  await p.evaluate(() => { const O = window.OREN; O.save.story.intro = 1; O.save.set = { brk: 0, hide: {} }; });
  const hub = () => p.evaluate(() => { document.querySelector('#ov').hidden = true; window.TAL.ACT['games-hub'].run(() => {}); });
  await hub(); await L.sleep(150);
  const tiles = await p.evaluate(() => [...document.querySelectorAll('#sTal .gameshub .actc')].map(e => e.dataset.act));
  ok('the games hub has a Backgammon tile next to Chess', tiles.includes('game:chess') && tiles.includes('game:backgammon'), tiles.join());
  await p.click('#sTal .gameshub .actc[data-act="game:backgammon"]'); await L.sleep(250);
  const st1 = await p.evaluate(() => ({ board: !!document.querySelector('#sTal .bgb'), step: window.BGM.cur && window.BGM.cur.id, say: window.OREN.sayNow }));
  ok('the tile opens the first lesson directly (nothing else to choose)', st1.board && st1.step === 'split' && /\S/.test(st1.say || ''), JSON.stringify(st1));
  // one lesson played for real: a wrong allocation resets with a kind line and a hint after it; the right one finishes
  const playTurn = (turn) => p.evaluate(async turn => { const C = window.BGM.cur; for (const m of turn) { C.tap(m.f); await new Promise(r => setTimeout(r, 30)); C.tap(m.t); await new Promise(r => setTimeout(r, 30)); } }, turn);
  const wrongOf = id => { const s = E.STEPS.find(x => x.id === id); const ts = E.turns(s.pos, s.dice); return ts.find(t => !s.goal(t.reduce((a, m) => E.apply(a, m), s.pos))); };
  const rightOf = id => { const s = E.STEPS.find(x => x.id === id); const ts = E.turns(s.pos, s.dice); return ts.find(t => s.goal(t.reduce((a, m) => E.apply(a, m), s.pos))); };
  await playTurn(wrongOf('split')); await L.sleep(700);
  const wr = await p.evaluate(() => ({ again: window.BGM.cur.tries, msg: (document.querySelector('#sTal .bgmsg') || {}).textContent, moved: window.BGM.cur.seq.length, hint: !!document.querySelector('#sTal .bgm-pt.hint,#sTal .bgm-pt.sel')}));
  ok('a wrong allocation puts the position back with a kind line, nothing lost', wr.again === 1 && wr.moved === 0 && /\S/.test(wr.msg || ''), JSON.stringify(wr));
  await playTurn(wrongOf('split')); await L.sleep(700);
  ok('after the second wrong try the first move of a good allocation is lit', await p.evaluate(() => window.BGM.cur.tries === 2 && !!document.querySelector('#sTal .bgm-pt.hint')));
  await playTurn(rightOf('split')); await L.sleep(900);
  ok('the right allocation finishes the lesson (result screen) and unlocks the next', await p.evaluate(() => !document.querySelector('#ov').hidden && window.TAL.S().bg && window.TAL.S().bg.n === 1));
  // lessons 2-4 solved by their winning turn, then the short play from the continue path
  for (const id of ['hit', 'blocked', 'doubles']) {
    await p.evaluate(() => { document.querySelector('#ov').hidden = true; }); await p.evaluate(() => window.BGM.runMap(() => {})); await L.sleep(250);
    const cur = await p.evaluate(() => window.BGM.cur.id);
    ok(`next lesson is ${id}`, cur === id, cur);
    await playTurn(rightOf(id)); await L.sleep(900);
  }
  ok('all four lessons done', await p.evaluate(() => window.TAL.S().bg.n === 4));
  // the closed point is not offered as a destination (lesson 3)
  await p.evaluate(() => { document.querySelector('#ov').hidden = true; window.BGM.step(2); }); await L.sleep(200);
  ok('lesson 3: tapping the checker lights only open points (the closed one is never lit)', await p.evaluate(() => { const B = window.BGM, s = B.STEPS[2]; const C = B.cur; const closed = []; for (let q = 1; q <= 24; q++) if (s.pos.pts[q] <= -2) closed.push(q); C.tap(B.hintMove(s).f); const lit = [...document.querySelectorAll('#sTal .bgm-pt.dest')].map(e => +e.dataset.p); return lit.length > 0 && lit.every(x => !closed.includes(x)); }));
  // the short play with synthetic dice: queue the dice, the kid plays the first legal turn each time; the bot answers; the game ends
  await p.evaluate(() => { window.__evs = []; const O = window.OREN, t0 = O.track; O.track = function (k, d) { if (k === 'cgame') window.__evs.push(Object.assign({}, d)); return t0 && t0.apply(this, arguments); }; }); // #3131
  await p.evaluate(() => { document.querySelector('#ov').hidden = true; });
  await p.evaluate(() => window.BGM.runMap(() => {})); await L.sleep(300);
  const inPlay = await p.evaluate(() => ({ id: window.BGM.cur.id, board: !!document.querySelector('#sTal .bgb') }));
  ok('after the lessons the next screen is the short play', inPlay.id === 'play' && inPlay.board, JSON.stringify(inPlay));
  await p.evaluate(() => { window.__bgmDice = [[6, 5], [4, 3], [6, 6], [2, 1], [5, 5], [3, 2], [6, 4], [1, 1], [6, 6], [5, 4], [3, 3], [6, 5], [4, 4], [6, 6], [5, 5], [6, 3]]; window.BGM.cur.restart && window.BGM.cur.restart(); });
  await L.sleep(900);
  const evA = await p.evaluate(() => window.__evs.slice()); // #3131 the first play was left by the restart
  ok('a backgammon play left before its end logs a start and a leave, no end', evA.filter(e => e.a === 'start').length === 2 && evA.filter(e => e.a === 'leave').length === 1 && evA.every(e => e.md === 'backgammon' && e.a !== 'end'), JSON.stringify(evA));
  let turns = 0, finished = false;
  for (let k = 0; k < 80 && !finished; k++) {
    const r = await p.evaluate(async () => { const C = window.BGM.cur; if (!C.kidTurn) return { wait: 1, over: !document.querySelector('#ov').hidden }; const t = C.auto(); return { moves: t }; });
    if (r.over) { finished = true; break; }
    if (r.moves !== undefined) turns++;
    await L.sleep(120);
    finished = await p.evaluate(() => !document.querySelector('#ov').hidden);
  }
  ok('a short play runs to the end with legal moves only (kid and bot), then the result screen shows', finished && turns > 3, 'turns ' + turns);
  const evB = await p.evaluate(() => window.__evs.slice()), en = evB.filter(e => e.a === 'end');
  ok('a played backgammon game logs exactly one end (result, moves, seconds), ids and numbers only', en.length === 1 && en[0].md === 'backgammon' && /^(win|lose)$/.test(en[0].res) && en[0].mv > 0 && typeof en[0].sec === 'number' && !/[֐-׿]/.test(JSON.stringify(evB)) && evB.filter(e => e.a === 'start').length === 2, JSON.stringify(evB));
  ok('no page errors', !errs.length, errs.slice(0, 3).join(' | '));

  // ---- every screen walked: back control, a spoken line, a caption, nikud, nothing wider than the screen, no extra button/setting (#745) ----
  const ids = ['hub-tile', 'step-1', 'step-2', 'step-3', 'step-4', 'play'];
  const open = id => p.evaluate(id => { document.querySelector('#ov').hidden = true; const B = window.BGM; if (id === 'hub-tile') { window.TAL.ACT['games-hub'].run(() => {}); document.querySelector('#sTal .gameshub .actc[data-act="game:backgammon"]').click(); } else if (id === 'play') B.step(4); else B.step(+id.slice(5) - 1); }, id);
  const w = await W.walkScreens(ids, async id => { await open(id); await L.sleep(250); }, async id => p.evaluate(() => {
    const back = document.getElementById('btnBack'); const r = back.getBoundingClientRect();
    if (back.hidden || getComputedStyle(back).visibility === 'hidden' || !r.width) return 'no back control';
    if (!(window.OREN.sayNow || '').trim()) return 'no spoken line';
    const s = document.querySelector('#sTal'); if (!s.querySelector('.bgb')) return 'no board';
    if (document.documentElement.scrollWidth > innerWidth + 1) return 'wider than the screen';
    const extra = [...s.querySelectorAll('button')].filter(b => !b.classList.contains('bgm-pt') && !b.classList.contains('bgbar') && !b.classList.contains('bgoff')); if (extra.length) return 'extra button: ' + extra.length;
    const text = s.innerText.replace(/[^א-תְ-ׇ ]/g, ' '); const words = text.split(/\s+/).filter(x => x.replace(/[ְ-ׇ]/g, '').length >= 2); const bare = words.filter(x => !/[ְ-ׇ]/.test(x));
    return bare.length ? 'no nikud: ' + bare.slice(0, 3).join(' ') : true; }));
  res.push(W.walkLine('#745 every backgammon screen: back control, spoken line, board, nikud, one main action, fits the screen', w));
  ok('no page errors after the walk', !errs.length, errs.slice(0, 3).join(' | '));
  await b.close();
  L.finish('backgammon', res);
})();
