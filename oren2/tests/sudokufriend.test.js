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
  ok('three hint lines (row, column, square), Hebrew with nikud, in the voice and speak lists', F.sud && ['row', 'col', 'box'].every(k => F.sud[k] && NIK.test(F.sud[k]) && F.voice.includes(F.sud[k]) && F.speak.includes(F.sud[k])), JSON.stringify(F.sud));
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
  ok('no page errors', errs.length === 0, errs.join(' | '));
  await b.close(); L.finish('sudokufriend-' + L.variant, res);
})().catch(e => { console.error(e); res.push('FAIL crashed — ' + e.message); L.finish('sudokufriend-' + L.variant, res); });
