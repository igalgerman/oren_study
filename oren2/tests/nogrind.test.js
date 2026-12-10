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
  // round 2: quests that call record() BEFORE their own end payment (mind-breath, code-maze): the first finish today pays, a replay does not
  const ovOpen = () => p.evaluate(() => !document.querySelector('#ov').hidden);
  await p.evaluate(() => { const O = window.OREN; O.save.gems = 0; O.save.bd = { d: '', ids: [] }; document.querySelector('#ov').hidden = true; window.TAL.ACT['mind-breath'].run(() => {}); window.__breath.finish(); });
  await sleep(100); const b1 = await gems();
  await p.evaluate(() => { window.TAL.ACT['mind-breath'].run(() => {}); window.__breath.finish(); });
  await sleep(100); const b2 = await gems();
  res.push((b1 === 4 && b2 === 4 ? 'PASS ' : 'FAIL ') + 'mind-breath: the first finish today pays, the second the same day does not — ' + b1 + ' -> ' + b2);
  const maze = async again => { if (again) await p.locator('#ov [data-act="again"]').click(); else { await p.evaluate(() => { document.querySelector('#ov').hidden = true; window.TAL.ACT['code-maze'].run(() => {}); }); await sleep(150);
      if (await p.locator('#sTal .lvgo').count()) await p.locator('#sTal .lvgo').click(); }
    for (let k = 0; k < 40; k++) { if (await p.evaluate(() => !!window.__code)) break; await sleep(50); }
    await p.evaluate(() => { document.querySelector('#ov').hidden = true; window.__code.solve(); }); for (let k = 0; k < 150 && !(await ovOpen()); k++) await sleep(50);
    return p.evaluate(() => { const c = document.querySelector('#ov .gain'); return { g: window.OREN.save.gems | 0, card: c ? c.textContent.trim() : '' }; }); };
  await p.evaluate(() => { window.OREN.save.gems = 0; window.__code = null; });
  const m1 = await maze(false); await sleep(100); const m2 = await maze(true);
  res.push((m1.g > 0 && m1.card.startsWith('+' + m1.g) ? 'PASS ' : 'FAIL ') + 'code-maze: the first finish today pays and its card shows what was paid — ' + JSON.stringify(m1));
  res.push((m2.g === m1.g && m2.card === '' ? 'PASS ' : 'FAIL ') + 'code-maze: a replay the same day (its "again" button) pays nothing and the card shows no gems — ' + JSON.stringify(m2));
  // round 3: the other quests that call record() BEFORE their own end payment (mind-scan, art-draw, mind-sounds, mind-jar): the first finish today pays, a same-day replay does not
  const runQ = (id, finish) => p.evaluate(async ([id, finish]) => { const O = window.OREN, T = window.TAL; document.querySelector('#ov').hidden = true; const g0 = O.save.gems | 0;
    T.ACT[id].run(() => {}); await new Promise(r => setTimeout(r, 50));
    if (finish === 'scan') { for (let k = 0; k < 30 && document.querySelector('#ov').hidden; k++) document.querySelector('#sTal .btnrow .bigbtn').click(); }
    else if (finish === 'art') { window.__art.paint(0, 1); window.__art.save(); }
    else if (finish === 'sounds') window.__sounds.finish();
    else if (finish === 'jar') { document.querySelector('#sTal .thb').click(); document.querySelector('#sTal .btnrow .bigbtn').click(); }
    await new Promise(r => setTimeout(r, 50)); return (O.save.gems | 0) - g0; }, [id, finish]);
  await p.evaluate(() => { const O = window.OREN, s = window.TAL.S(); O.save.bd = { d: '', ids: [] }; ['mind-scan', 'art-draw', 'mind-sounds', 'mind-jar'].forEach(i => delete s.tl[i]); s.jar = []; });
  for (const [id, fz] of [['mind-scan', 'scan'], ['art-draw', 'art'], ['mind-sounds', 'sounds'], ['mind-jar', 'jar']]) {
    const q1 = await runQ(id, fz), q2 = await runQ(id, fz);
    res.push((q1 > 0 && q2 === 0 ? 'PASS ' : 'FAIL ') + id + ': the first finish today pays, a replay the same day does not — ' + q1 + ' then ' + q2); }
  // round 2: a core math level replayed the same day pays nothing (per answer or level bonus); another level still pays
  const lvRun = id => p.evaluate(async id => { const O4 = window.__oren4, O = window.OREN; document.querySelector('#ov').hidden = true; const lv = O4.ALLLV.find(l => l.id === id); const g0 = O.save.gems | 0;
    const q = { k: 'bin', l: 8, op: '+', r: 5, res: 13, miss: 'res', ans: 13 }; if (window.HELP) window.HELP.cfg.idle = 600000; O4.playLevel(lv, [q]);
    while (O.tapTooSoon && O.tapTooSoon()) await new Promise(r => setTimeout(r, 50));
    O4.play.boxes[0].val = '13'; document.querySelector('#sPlay .key[data-k="go"]').click();
    for (let k = 0; k < 100 && document.querySelector('#ov').hidden; k++) await new Promise(r => setTimeout(r, 50));
    const c = document.querySelector('#ov .gain'); return { paid: (O.save.gems | 0) - g0, card: c ? c.textContent.trim() : '', open: !document.querySelector('#ov').hidden }; }, id);
  const l1 = await lvRun('add-2-0'), l2 = await lvRun('add-2-0'), l3 = await lvRun('add-2-1');
  res.push((l1.paid > 2 && l1.card.startsWith('+' + l1.paid) ? 'PASS ' : 'FAIL ') + 'a math level: the first finish today pays per answer and its bonus — ' + JSON.stringify(l1));
  res.push((l2.open && l2.paid === 0 && l2.card === '' ? 'PASS ' : 'FAIL ') + 'the same math level replayed the same day pays nothing (no answer gems, no bonus, no +n on the card) — ' + JSON.stringify(l2));
  res.push((l3.paid > 0 ? 'PASS ' : 'FAIL ') + 'another math level the same day still pays — ' + JSON.stringify(l3));
  // a used reward moves the ship one step: one more extra on the picture, the cost paid
  const ship = await p.evaluate(() => { const O = window.OREN, S = window.SHIP; O.save.ship = { n: 0, x: [], d: '2000-01-01' }; O.save.gems = 30; const n0 = document.querySelectorAll('.shx').length;
    S.offer(() => {}); document.querySelector('#ov .shpick .bigbtn').click(); return { x: S.get().x.length, g: O.save.gems | 0, n0, shown: document.querySelectorAll('#ov .shx').length }; });
  res.push((ship.x === 1 && ship.g === 30 - 10 && ship.shown === 1 ? 'PASS ' : 'FAIL ') + 'a used reward moves the ship one step, visibly — ' + JSON.stringify(ship));
  res.push((errs.length ? 'FAIL' : 'PASS') + ' no page errors' + (errs.length ? ' — ' + errs.join(' | ') : ''));
  await b.close(); L.finish('nogrind', res);
})().catch(e => { console.error(e); process.exit(1); });
