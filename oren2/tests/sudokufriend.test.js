// #4062: picture sudoku: wrong placements reach the friend. After two wrong placements in one puzzle: one calm line + one
// concrete hint (the row / column / square that already has that picture lights up); later wrong ones stay quiet.
const L = require('./lib');
const { chromium } = require('playwright'); const sleep = L.sleep;
const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
const NIK = /[ְ-ׇּׁׂ]/;
(async () => {
  const b = await chromium.launch(); const ctx = await b.newContext(L.VIEWPORT); await L.fixedClock(ctx);
  await ctx.addInitScript(() => { try { localStorage.clear(); } catch (e) {} window.__fast = true; window.__noFamily = true; });
  const p = await ctx.newPage(); const errs = []; p.on('pageerror', e => errs.push(e.message)); await p.goto(L.URL); await L.noCoach(p);
  await p.evaluate(() => { const O = window.OREN, T = window.TAL; O.save.story.intro = 1; T.S().prof = { an: 'cat', col: '#3a8fc4', love: 'art' }; O.showMap(); });
  await sleep(300);
  const F = await p.evaluate(() => ({ sud: window.FRIEND.SUDHINT, speak: window.FRIEND.speakList(), voice: window.FRIEND.voiceList() }));
  ok('four hint lines (row, column, square, none), Hebrew with nikud, in the voice and speak lists', F.sud && ['row', 'col', 'box', 'none'].every(k => F.sud[k] && NIK.test(F.sud[k]) && F.voice.includes(F.sud[k]) && F.speak.includes(F.sud[k])), JSON.stringify(F.sud));
  await p.evaluate(() => { document.querySelector('#ov').hidden = true; window.TAL.ACT['think-sudoku'].run(() => {}); });
  await sleep(400);
  // one wrong placement the rows/columns/squares can explain: an empty cell + a picture already seen in its row/col/box
  const wrongTap = () => p.evaluate(() => {
    const S = window.__sud, cur = S.cur(), sol = S.sol(); const cells = [...document.querySelectorAll('#sTal .sud .sdc')];
    for (let i = 0; i < 16; i++) if (cur[i] < 0 && !cells[i].classList.contains('ok')) for (let v = 0; v < 4; v++) {
      if (v === sol[i]) continue; const r = (i / 4) | 0, c = i % 4;
      const hit = cur.some((x, j) => x === v && (((j / 4) | 0) === r || j % 4 === c || (((j / 8) | 0) === ((r / 2) | 0) && (((j % 4) / 2) | 0) === ((c / 2) | 0))));
      if (hit) { S.pick(v); cells[i].click(); return true; } }
    return false; });
  const said = () => p.evaluate(() => window.FRIEND.said.slice());
  await p.evaluate(() => { window.FRIEND.said.length = 0; });
  ok('wrong placement #1 found', await wrongTap()); await sleep(900);
  const s1 = await said(); const lit1 = await p.evaluate(() => document.querySelectorAll('#sTal .sdc.hint').length);
  ok('first wrong placement: no hint yet', !s1.some(t => t.includes('בּוֹא נְנַסֶּה יַחַד')) && lit1 === 0, JSON.stringify(s1));
  await wrongTap(); await sleep(900);
  const s2 = await said(); const lit2 = await p.evaluate(() => document.querySelectorAll('#sTal .sdc.hint').length);
  ok('second wrong placement: one calm line + one concrete hint, said once', s2.length === 2 && s2.filter(t => Object.values(F.sud).includes(t)).length === 1, JSON.stringify(s2));
  ok('second wrong placement: the cell that already has that picture lights up', lit2 >= 1, 'lit ' + lit2);
  await wrongTap(); await wrongTap(); await wrongTap(); await sleep(900);
  const s3 = await said();
  ok('more wrong placements: quiet (nothing more said)', s3.length === s2.length, JSON.stringify(s3));
  // #4243: a wrong picture that breaks no visible rule: the 2nd miss still gives a concrete hint (lights the cell itself)
  let found = false;
  for (let t = 0; t < 40 && !found; t++) {
    await p.evaluate(() => { window.TAL.S().tl['think-sudoku'] = { n: 3, s: 0 }; /* #6128 8 hidden cells: with 5 a one-solution puzzle rarely has two such places */ window.TAL.ACT['think-sudoku'].run(() => {}); window.FRIEND.said.length = 0; }); await sleep(300);
    const quiet = () => p.evaluate(() => {
      const S = window.__sud, cur = S.cur(), sol = S.sol(); const cells = [...document.querySelectorAll('#sTal .sud .sdc')];
      for (let i = 0; i < 16; i++) if (cur[i] < 0) for (let v = 0; v < 4; v++) {
        if (v === sol[i]) continue; const r = (i / 4) | 0, c = i % 4;
        const hit = cur.some((x, j) => x === v && (((j / 4) | 0) === r || j % 4 === c || (((j / 8) | 0) === ((r / 2) | 0) && (((j % 4) / 2) | 0) === ((c / 2) | 0))));
        if (!hit) { S.pick(v); cells[i].click(); return i; } }
      return -1; });
    const i1 = await quiet(); if (i1 < 0) continue; await sleep(600);
    const i2 = await p.evaluate(() => { const c = [...document.querySelectorAll('#sTal .sud .sdc')]; const S = window.__sud, cur = S.cur(), sol = S.sol();
      for (let i = 0; i < 16; i++) if (cur[i] < 0 && !c[i].classList.contains('bad')) for (let v = 0; v < 4; v++) { if (v === sol[i]) continue; const r = (i / 4) | 0, cc = i % 4;
        if (!cur.some((x, j) => x === v && (((j / 4) | 0) === r || j % 4 === cc || (((j / 8) | 0) === ((r / 2) | 0) && (((j % 4) / 2) | 0) === ((cc / 2) | 0))))) { S.pick(v); c[i].click(); return i; } }
      return -1; });
    if (i2 < 0) continue; found = true; await sleep(900);
    const sn = await said(); const litN = await p.evaluate(i => document.querySelectorAll('#sTal .sdc.hint').length, i2);
    ok('no rule broken: the 2nd miss says the "try another picture here" line', sn.includes(F.sud.none), JSON.stringify(sn));
    ok('no rule broken: the 2nd miss lights a cell', litN >= 1, 'lit ' + litN);
  }
  ok('found a puzzle with two rule-free wrong placements', found);
  ok('no page errors', errs.length === 0, errs.join(' | '));
  await b.close(); L.finish('sudokufriend-' + L.variant, res);
})().catch(e => { console.error(e); res.push('FAIL crashed — ' + e.message); L.finish('sudokufriend-' + L.variant, res); });
