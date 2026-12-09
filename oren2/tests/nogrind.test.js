// #3190 (C3 of #3175): no grinding. Repeating the same quest the same day gives no extra completion bonus; a new quest does.
// And a used reward visibly moves the ship forward (one extra, one step). Synthetic fixtures only (no play data).
const L = require('./lib'); const { chromium } = require('playwright'); const sleep = L.sleep;
(async () => {
  const b = await chromium.launch(); const errs = [], res = [];
  const ctx = await b.newContext({ viewport: { width: 1366, height: 768 } });
  await ctx.addInitScript(() => { try { localStorage.clear(); } catch (e) {} window.__fast = true; window.__noFamily = true; });
  const p = await ctx.newPage(); p.on('pageerror', e => errs.push(e.message)); p.on('dialog', d => d.dismiss());
  await p.goto(L.URL); await L.noCoach(p);
  await p.evaluate(() => { const O = window.OREN, T = window.TAL; O.save.story.intro = 1; T.S().prof = { an: 'cat', col: '#3a8fc4', love: 'art' }; O.save.gems = 0; });
  const gems = () => p.evaluate(() => window.OREN.save.gems | 0);
  const fin = async id => { await p.evaluate(i => { document.querySelector('#ov').hidden = true; window.TAL.finishAct(i, 0, 1, 0, null); }, id); await sleep(150); };
  await fin('think-maze'); const g1 = await gems();
  res.push((g1 > 0 ? 'PASS ' : 'FAIL ') + 'first finish of a quest pays its bonus — ' + g1);
  await fin('think-maze'); await fin('think-maze'); const g2 = await gems();
  res.push((g2 === g1 ? 'PASS ' : 'FAIL ') + 'repeating the same quest the same day gives nothing extra — ' + g1 + ' -> ' + g2);
  await fin('think-mem'); const g3 = await gems();
  res.push((g3 > g2 ? 'PASS ' : 'FAIL ') + 'a new quest shows progress (pays) — ' + g2 + ' -> ' + g3);
  await p.evaluate(() => { const T = window.TAL; T.S().bd = { d: '2000-01-01', ids: ['think-maze'] }; });
  await fin('think-maze'); const g4 = await gems();
  res.push((g4 > g3 ? 'PASS ' : 'FAIL ') + 'the next day the same quest pays again — ' + g3 + ' -> ' + g4);
  // a quest that pays per round (read-build, a quiz-style quest): once finished today, a replay pays nothing per round or at the end; a different quest still pays
  const rnd = await p.evaluate(() => { const O = window.OREN, T = window.TAL; const out = {}; O.save.gems = 0; O.save.bd = { d: '', ids: [] };
    T.ACT['read-build'].run(() => {}); O.addGems(2); out.r1 = O.save.gems | 0; T.finishAct('read-build', 0, 1, 2, null); out.e1 = O.save.gems | 0;
    document.querySelector('#ov').hidden = true; T.ACT['read-build'].run(() => {}); O.addGems(2); out.r2 = O.save.gems | 0; T.finishAct('read-build', 0, 1, 2, null); out.e2 = O.save.gems | 0;
    const card = document.querySelector('#ov .gain'); out.card = card ? card.textContent : '';
    document.querySelector('#ov').hidden = true; T.ACT['art-sym'].run(() => {}); O.addGems(2); out.n = O.save.gems | 0; O.floatText(document.body, '+2'); return out; });
  res.push((rnd.r1 === 2 && rnd.e1 > 2 && rnd.r2 === rnd.e1 && rnd.e2 === rnd.e1 && rnd.card === '' ? 'PASS ' : 'FAIL ') + 'a quest that pays per round: the same-day replay pays nothing (round or end, no +n on the result card) — ' + JSON.stringify(rnd));
  res.push((rnd.n === rnd.e2 + 2 ? 'PASS ' : 'FAIL ') + 'a different quest the same day still pays per round — ' + JSON.stringify(rnd));
  // a used reward moves the ship one step: one more extra on the picture, the cost paid
  const ship = await p.evaluate(() => { const O = window.OREN, S = window.SHIP; O.save.ship = { n: 0, x: [], d: '2000-01-01' }; O.save.gems = 30; const n0 = document.querySelectorAll('.shx').length;
    S.offer(() => {}); document.querySelector('#ov .shpick .bigbtn').click(); return { x: S.get().x.length, g: O.save.gems | 0, n0, shown: document.querySelectorAll('#ov .shx').length }; });
  res.push((ship.x === 1 && ship.g === 30 - 10 && ship.shown === 1 ? 'PASS ' : 'FAIL ') + 'a used reward moves the ship one step, visibly — ' + JSON.stringify(ship));
  res.push((errs.length ? 'FAIL' : 'PASS') + ' no page errors' + (errs.length ? ' — ' + errs.join(' | ') : ''));
  await b.close(); L.finish('nogrind', res);
})().catch(e => { console.error(e); process.exit(1); });
