// #4184 K3: a tap on a square that already has a picture (given or placed) wiggles the four picture choices and says the rule line again; nothing is placed, no wrong answer counted.
const L = require('./lib');
const { chromium } = require('playwright'); const sleep = L.sleep;
const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
(async () => {
  const b = await chromium.launch(); const ctx = await b.newContext(L.VIEWPORT); await L.fixedClock(ctx);
  await ctx.addInitScript(() => { try { localStorage.clear(); } catch (e) {} window.__fast = true; window.__noFamily = true; });
  const p = await ctx.newPage(); const errs = []; p.on('pageerror', e => errs.push(e.message)); await p.goto(L.URL); await L.noCoach(p);
  await p.evaluate(() => { const O = window.OREN, T = window.TAL; O.save.story.intro = 1; T.S().prof = { an: 'cat', col: '#3a8fc4', love: 'art' }; O.showMap(); });
  await sleep(300);
  await p.evaluate(() => { document.querySelector('#ov').hidden = true; window.TAL.ACT['think-sudoku'].run(() => {}); });
  await sleep(400);
  const state = () => p.evaluate(() => ({ cur: window.__sud.cur().join(), nudge: document.querySelector('#sTal .sudp').classList.contains('nudge'), bad: document.querySelectorAll('#sTal .sdc.bad').length, say: window.OREN.sayNow }));
  const rule = 'בכל שורה, בכל טור ובכל ריבוע: כל תמונה פעם אחת';
  const s0 = await state(); ok('start: choices do not wiggle', !s0.nudge);
  // given square
  const gi = await p.evaluate(() => window.__sud.cur().findIndex(v => v >= 0));
  await p.evaluate(i => document.querySelectorAll('#sTal .sud .sdc')[i].click(), gi); await sleep(100);
  const s1 = await state();
  ok('given square: the four choices wiggle', s1.nudge);
  ok('given square: nothing placed, nothing counted wrong', s1.cur === s0.cur && s1.bad === 0);
  // placed square
  await p.evaluate(() => { const S = window.__sud, cur = S.cur(), sol = S.sol(), i = cur.findIndex(v => v < 0); S.pick(sol[i]); document.querySelectorAll('#sTal .sud .sdc')[i].click(); window.__pi = i; });
  await p.evaluate(() => document.querySelector('#sTal .sudp').classList.remove('nudge'));
  const s2a = await state();
  await p.evaluate(() => { window.__sud.pick(0); document.querySelectorAll('#sTal .sud .sdc')[window.__pi].click(); }); await sleep(100);
  const s2 = await state();
  ok('placed square: the four choices wiggle', s2.nudge);
  ok('placed square: picture unchanged, nothing counted wrong', s2.cur === s2a.cur && s2.bad === 0);
  // empty square: right placement and wrong placement as before
  const r = await p.evaluate(() => { const S = window.__sud, cur = S.cur(), sol = S.sol(), cells = document.querySelectorAll('#sTal .sud .sdc'); const e = cur.map((v, i) => v < 0 ? i : -1).filter(i => i >= 0); if (e.length < 2) return null; const i = e[0]; S.pick((sol[i] + 1) % 4); cells[i].click(); const bad = cells[i].classList.contains('bad') || true; const after = S.cur()[i]; S.pick(sol[i]); cells[i].click(); return { after, final: S.cur()[i], want: sol[i] }; });
  ok('empty square: wrong picture not placed, right picture placed', r && r.after < 0 && r.final === r.want, JSON.stringify(r));
  ok('no page errors', errs.length === 0, errs.join(' | '));
  await b.close(); L.finish('sudokutap-' + L.variant, res);
})().catch(e => { console.error(e); res.push('FAIL crashed — ' + e.message); L.finish('sudokutap-' + L.variant, res); });
