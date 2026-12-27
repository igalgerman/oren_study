// #6128: every picture sudoku has exactly one solution, so a picture that breaks no rule and leads to a full correct grid is never marked wrong.
// Everything goes through the real screen (TAL.ACT['think-sudoku']); the solutions are counted here, by brute force, not by the game's own counter.
const L = require('./lib');
const { chromium } = require('playwright'); const sleep = L.sleep;
const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
const WANT = 200;                                       // puzzles per number of hidden cells
const PLAYS = [[0, [5, 6, 7]], [1, [6, 7, 8]], [2, [7, 8, 9]], [3, [8, 9, 10]], [7, [8, 9, 10]]];   // earlier plays -> hidden cells in rounds 1, 2, 3
// all 288 full 4x4 grids, written down cell by cell from the rule alone; a puzzle's solutions are the grids that agree with its shown cells
const GRIDS = [];
(function grow(g) { if (g.length === 16) return GRIDS.push(g); const i = g.length, r = i >> 2, c = i & 3;
  for (let v = 0; v < 4; v++) if (!g.some((x, j) => x === v && (j >> 2 === r || (j & 3) === c || (j >> 3 === r >> 1 && (j & 3) >> 1 === c >> 1)))) grow([...g, v]); })([]);
const solutions = cur => GRIDS.filter(g => cur.every((v, i) => v < 0 || v === g[i]));
(async () => {
  const b = await chromium.launch(); const ctx = await b.newContext(L.VIEWPORT); await L.fixedClock(ctx);
  await ctx.addInitScript(() => { try { localStorage.clear(); } catch (e) {} window.__fast = true; window.__noFamily = true; });
  const p = await ctx.newPage(); const errs = []; p.on('pageerror', e => errs.push(e.message)); await p.goto(L.URL); await L.noCoach(p);
  await p.evaluate(() => { const O = window.OREN, T = window.TAL; O.save.story.intro = 1; T.S().prof = { an: 'cat', col: '#3a8fc4', love: 'art' }; O.showMap(); });
  await sleep(300);
  // open the screen `runs` times after `plays` earlier plays; every round is solved with the stored solution -> [[shown cells of round 1, 2, 3], ...]
  // (the pause between rounds is cut to 1 ms: 800 of them would take a minute)
  const play = (plays, runs) => p.evaluate(async ([plays, runs]) => { const out = [], real = window.setTimeout; window.setTimeout = (f, ms, ...a) => real(f, Math.min(ms | 0, 1), ...a);
    for (let k = 0; k < runs; k++) { const rounds = []; document.querySelector('#ov').hidden = true;
      window.TAL.S().tl['think-sudoku'] = { n: plays, s: 0 }; window.__EV.buf = []; window.__sud = null; window.TAL.ACT['think-sudoku'].run(() => {});
      for (let r = 0; r < 3; r++) { const S = window.__sud; rounds.push(S.cur()); if (r === 2) break; S.solve();
        for (let t = 0; t < 400 && window.__sud === S; t++) await new Promise(f => real(f, 1));
        if (window.__sud === S) throw new Error('round ' + (r + 1) + ' solved but the next one did not come'); }
      out.push(rounds); }
    window.setTimeout = real; return out; }, [plays, runs]);
  ok('the test knows all 288 full grids', GRIDS.length === 288, String(GRIDS.length));

  // the same number of hidden cells per round and play count as before
  const holes = cur => cur.filter(v => v < 0).length, bag = {}; const keep = all => all.forEach(rs => rs.forEach(c => (bag[holes(c)] = bag[holes(c)] || []).push(c)));
  for (const [n, want] of PLAYS) { const all = await play(n, 5); keep(all);
    ok(`after ${n} plays the rounds hide ${want.join(', ')} cells`, all.every(rs => rs.map(holes).join() === want.join()), JSON.stringify(all.map(rs => rs.map(holes)))); }

  // 200 puzzles for every number of hidden cells: one solution each
  for (const n of [0, 3]) keep(await play(n, WANT));
  for (let h = 5; h <= 10; h++) { const all = bag[h] || [], many = all.filter(c => solutions(c).length !== 1);
    ok(`${h} hidden cells: every puzzle has exactly one solution`, all.length >= WANT && !many.length, `${many.length} of ${all.length} have more or none`); }
  ok('no other number of hidden cells', Object.keys(bag).join() === '5,6,7,8,9,10', Object.keys(bag).join());

  // a picture that breaks a visible rule is still marked wrong and counted (event, and 1 gem for the puzzle instead of 3)
  const open = () => p.evaluate(() => { document.querySelector('#ov').hidden = true; window.TAL.S().tl['think-sudoku'] = { n: 3, s: 0 }; window.TAL.ACT['think-sudoku'].run(() => {});
    if (!window.__ans) { const O = window.OREN, was = O.evAns, add = O.addGems; window.__ans = []; window.__gems = []; O.evAns = (good, o) => { window.__ans.push([o.m, good]); return was(good, o); }; O.addGems = (n, ...a) => { window.__gems.push(n); return add(n, ...a); }; }
    window.__ans.length = window.__gems.length = 0; });
  await open();
  const w = await p.evaluate(() => { const S = window.__sud, cur = S.cur(), cells = [...document.querySelectorAll('#sTal .sud .sdc')], i = cur.findIndex((v, j) => v < 0 && cur.some((x, q) => x >= 0 && q >> 2 === j >> 2));
    const v = cur.find((x, q) => x >= 0 && q >> 2 === i >> 2); S.pick(v); cells[i].click();
    const o = { bad: cells[i].classList.contains('bad'), cur: S.cur()[i], ans: window.__ans.slice() }; S.solve(); return { ...o, gems: window.__gems.slice() }; });
  ok('a picture already in the row: marked wrong, not placed', w.bad && w.cur === -1, JSON.stringify(w));
  ok('a picture already in the row: counted as one wrong answer', w.ans.length === 1 && w.ans[0][0] === 'think-sudoku' && !w.ans[0][1], JSON.stringify(w.ans));
  ok('a picture already in the row: the puzzle pays 1 gem', w.gems.join() === '1', JSON.stringify(w.gems));

  ok('no page errors', errs.length === 0, errs.join(' | '));
  await b.close(); L.finish('sudokuunique-' + L.variant, res);
})().catch(e => { console.error(e); res.push('FAIL crashed — ' + e.message); L.finish('sudokuunique-' + L.variant, res); });
