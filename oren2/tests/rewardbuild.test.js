// #3188 (C1 of #3175): from the ordinary flow (home screen, after a quest) a reward leads the kid to the build in ONE tap, on phone and desktop.
// Walks the screens with a synthetic save (tests/walk.js, #745); the failure line lists every screen where the reward does not lead to the build.
const L = require('./lib'); const W = require('./walk');
const { chromium } = require('playwright'); const sleep = L.sleep;
(async () => {
  const b = await chromium.launch(); const errs = []; const res = [];
  for (const [tag, vp] of [['desktop', { viewport: { width: 1366, height: 768 } }], ['phone', { viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true }]]) {
    const ctx = await b.newContext(vp);
    await ctx.addInitScript(() => { try { localStorage.clear(); } catch (e) {} window.__fast = true; window.__noFamily = true; });
    const p = await ctx.newPage(); p.on('pageerror', e => errs.push(e.message)); p.on('dialog', d => d.dismiss());
    await p.goto(L.URL); await L.noCoach(p);
    await p.evaluate(() => { const O = window.OREN, T = window.TAL; O.save.story.intro = 1; T.S().prof = { an: 'cat', col: '#3a8fc4', love: 'art' }; O.save.gems = 5; });
    const inBuild = async () => (await p.locator('#sKing .bwc').count()) === 64 && await p.locator('#sKing').isVisible();
    const SCR = {
      'journey screen (the hub when no reward card is open)': async () => { await p.evaluate(() => { document.querySelector('#ov').hidden = true; const O = window.OREN; O.save.story[O.WORLDS[0].id + '-in'] = 1; O.showJourney(); }); await sleep(250); },
      'path day-end reward card': async () => { await p.evaluate(() => { const T = window.TAL, O = window.OREN; delete T.S().daily; T.chooseDay('math'); const d = T.S().daily;
        d.t = d.t.filter(x => !/^tog:/.test(x)); d.done = d.t.map(() => 1); d.claimed = 0; d.sg = 1; document.querySelector('#ov').hidden = true; O.showMap(); }); await sleep(200);
        await p.locator('#sHome [data-act="finale"]').click({ force: true }); await sleep(250); },
      'solo day-done card': async () => { await p.evaluate(() => { document.querySelector('#ov').hidden = true; window.TAL.dayDone(); }); await sleep(250); },
    };
    const w = await W.walkScreens(Object.keys(SCR), async id => { await SCR[id](); }, async id => {
      const sel = id.startsWith('journey') ? '#sWorld button.tool:has-text("הַמַּמְלָכָה")' : '#ov .qwin .mybuild';
      if (!(await p.locator(sel).count())) return 'no entry to my build';
      if (!(await p.locator(sel).first().isVisible())) return 'the entry is not visible';
      await p.locator(sel).first().click({ force: true }); await sleep(300);
      return (await inBuild()) || 'one tap does not open my build';
    });
    res.push(W.walkLine(tag + ': after a quest (home flow) the reward leads to my build in one tap', w));
  }
  res.push((errs.length ? 'FAIL' : 'PASS') + ' no page errors' + (errs.length ? ' — ' + errs.join(' | ') : ''));
  await b.close(); L.finish('rewardbuild', res);
})().catch(e => { console.error(e); process.exit(1); });
