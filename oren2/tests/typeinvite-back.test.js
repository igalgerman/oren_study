// #4060: Back on the typing invite goes back (home stays home) and starts nothing; the auto start does not fire after Back; "not now" still goes on.
const W = require('./walk');
const L = require('./lib');
const { chromium } = require('playwright');
(async () => {
  const res = [];
  const b = await chromium.launch();
  const ctx = await b.newContext({ viewport: { width: 1366, height: 768 } });
  await ctx.addInitScript(() => { try { localStorage.clear(); } catch (e) {} window.__fast = true; window.__noFamily = true; window.__typeInvite = 1; });
  const p = await ctx.newPage(); const errs = []; p.on('pageerror', e => errs.push(e.message)); p.on('dialog', d => d.dismiss());
  await p.goto(L.URL); await L.noCoach(p);
  await p.evaluate(() => { const O = window.OREN; O.save.story.intro = 1; O.save.set = { brk: 0, hide: {} }; O.save.prof = { an: 'cat', col: '#3a8fc4', love: 'art' }; O.showMap(); });
  await L.sleep(300);
  // each way the invite opens: from the home start button, and between two missions (nextStep)
  const open = {
    home: () => p.evaluate(() => { const T = window.TAL; delete T.S().typ.lv; delete T.S().typ.inv; T.S().typ.c = {}; delete T.S().daily; document.querySelector('#ov').hidden = true; window.OREN.showMap(); }).then(() => L.sleep(300))
      .then(() => p.evaluate(() => { document.querySelector('#sHome .bigbtn.huge').click(); })),
    between: () => p.evaluate(() => { const T = window.TAL; delete T.S().typ.lv; delete T.S().typ.inv; T.S().typ.c = {}; delete T.S().daily; document.querySelector('#ov').hidden = true; window.__sawInv = 0; window.OREN.showMap(); const d = T.dailyEnsure(); const pl = T.dailyPool().filter(x => T.ACT[x] && !/^story-/.test(x) && x !== 'type-lessons'); d.t = [pl[0], pl[1]]; d.done = [1, 0]; T.nextStep(); window.__sawInv = 0; const iv = setInterval(() => { if (document.querySelector('#sTal .tinv')) { clearInterval(iv); window.__sawInv = 1; document.querySelector('#btnBack').click(); } }, 5); setTimeout(() => clearInterval(iv), 3000); }).then(() => L.sleep(100)),
  };
  const w = await W.walkScreens(['home', 'between'], async id => { await open[id](); }, async id => {
    // test mode shortens the ~2 s auto start, so Back is pressed in the same tick the invite is drawn
    if (!(await p.evaluate(() => { if (window.__sawInv) return true; if (!document.querySelector('#sTal .tinv')) return false; document.querySelector('#btnBack').click(); return true; }))) return 'the invite did not open';
    await L.sleep(2800);   // longer than the auto start wait
    const s = await p.evaluate(() => ({ blk: !!document.querySelector('#sTal .tblk'), inv: !!document.querySelector('#sTal .tinv'), talShown: !document.querySelector('#sTal').hidden, home: !document.querySelector('#sHome').hidden, lv: window.TAL.S().typ.lv }));
    if (s.blk || s.talShown || s.lv) return 'Back started or kept something ' + JSON.stringify(s);
    return s.home ? true : 'Back did not land on home';
  });
  res.push(W.walkLine('Back on the typing invite starts no mission and goes home', w));
  // "not now" still goes on
  const nn = await p.evaluate(() => { const T = window.TAL; delete T.S().typ.lv; window.__onw = 0; T.typeInvite(() => { window.__onw++; }); document.querySelector('#sTal .tinv button').click(); return window.__onw; });
  res.push((nn === 1 ? 'PASS ' : 'FAIL ') + '"not now" still goes on');
  res.push((errs.length ? 'FAIL ' : 'PASS ') + 'no page errors' + (errs.length ? ' — ' + errs.slice(0, 3).join(' | ') : ''));
  await b.close();
  L.finish('typeinvite-back', res);
})();
