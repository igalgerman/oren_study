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
    // #3189 (C2): after a quest TWO visible uses of the gems (build a block, add to the ship), each undone once with the exact amount back
    { const G0 = 25, gems = () => p.evaluate(() => window.OREN.save.gems | 0), shipX = () => p.evaluate(() => window.SHIP.get().x.slice());
      await p.evaluate(g => { const T = window.TAL, O = window.OREN; delete T.S().daily; T.chooseDay('math'); const d = T.S().daily; d.t = d.t.filter(x => !/^tog:/.test(x)); d.done = d.t.map(() => 1); d.claimed = 0; d.sg = 1;
        O.save.ship = { n: 0, x: [], d: '2000-01-01' }; O.save.gems = g; document.querySelector('#ov').hidden = true; O.showMap(); }, G0); await sleep(200);
      await p.locator('#sHome [data-act="finale"]').click({ force: true }); await sleep(250);
      const two = await p.evaluate(() => ({ b: document.querySelectorAll('#ov .qwin .mybuild').length, s: document.querySelectorAll('#ov .qwin .shipuse').length }));
      res.push((two.b === 1 && two.s === 1 ? 'PASS ' : 'FAIL ') + tag + ': the reward card shows two uses (build, ship) — ' + JSON.stringify(two));
      { // the build use is its own way: with the ship button on the card, 'my build' opens the build at once (no ship picker first)
        await p.locator('#ov .qwin .mybuild').first().click({ force: true }); await sleep(300);
        const mbGo = { build: await inBuild(), picker: await p.locator('#ov:not([hidden]) .shpick').count(), g: await gems() };
        res.push((mbGo.build && !mbGo.picker && mbGo.g === G0 ? 'PASS ' : 'FAIL ') + tag + ": with gems for the ship, 'my build' on the reward card opens the build (not the ship picker) — " + JSON.stringify(mbGo));
        await p.evaluate(() => { const d = window.TAL.S().daily; d.claimed = 0; document.querySelector('#ov').hidden = true; window.OREN.showMap(); }); await sleep(200);
        await p.locator('#sHome [data-act="finale"]').click({ force: true }); await sleep(250);
      }
      if (two.s) {
        await p.locator('#ov .qwin .shipuse').first().click({ force: true }); await sleep(250);
        const cost = await p.evaluate(() => window.SHIP.COST);
        await p.locator('#ov .shpick .bigbtn').first().click(); await sleep(250);
        const afterBuy = { g: await gems(), x: (await shipX()).length, undo: await p.locator('#ov .shundo').count() };
        res.push((afterBuy.g === G0 - cost && afterBuy.x === 1 && afterBuy.undo === 1 ? 'PASS ' : 'FAIL ') + tag + ': ship use spends the cost and offers undo — ' + JSON.stringify(afterBuy));
        if (afterBuy.undo) {
          await p.locator('#ov .shundo').first().click(); await sleep(250);
          const afterUndo = { g: await gems(), x: (await shipX()).length };
          res.push((afterUndo.g === G0 && afterUndo.x === 0 ? 'PASS ' : 'FAIL ') + tag + ': ship undo returns the exact amount — ' + JSON.stringify(afterUndo));
          res.push((await p.evaluate(() => document.querySelector('#ov').hidden || !document.querySelector('#ov .shpick')) && await gems() === G0 ? 'PASS ' : 'FAIL ') + tag + ': after the undo the card closes and the gems stay with the kid (no forced second buy)');
        }
      }
      // use 2: the build. A placed block spends its gems; tapping it takes it away and the exact gems come back
      await p.evaluate(g => { document.querySelector('#ov').hidden = true; window.OREN.save.gems = g; window.OREN.kingdom(); }, G0); await sleep(300);
      const placed = await p.evaluate(() => { const cells = [...document.querySelectorAll('#sKing .bwc')], before = new Set(cells.filter(e => e.dataset.b).map(e => e.dataset.x + ',' + e.dataset.y));
        cells.find(e => !e.dataset.b).click(); const now = [...document.querySelectorAll('#sKing .bwc')].filter(e => e.dataset.b).map(e => e.dataset.x + ',' + e.dataset.y).find(k => !before.has(k)); return { key: now, g: window.OREN.save.gems | 0 }; }); await sleep(200);
      res.push((placed.key && placed.g < G0 ? 'PASS ' : 'FAIL ') + tag + ': build use spends gems — ' + JSON.stringify(placed));
      if (placed.key) { await p.evaluate(k => { const [x, y] = k.split(','); document.querySelector(`#sKing .bwc[data-x="${x}"][data-y="${y}"]`).click(); }, placed.key); await sleep(200);
        res.push(((await gems()) === G0 ? 'PASS ' : 'FAIL ') + tag + ': build undo (tap the block) returns the exact gems — ' + (await gems())); }
    }
    res.push(W.walkLine(tag + ': after a quest (home flow) the reward leads to my build in one tap', w));
  }
  res.push((errs.length ? 'FAIL' : 'PASS') + ' no page errors' + (errs.length ? ' — ' + errs.join(' | ') : ''));
  await b.close(); L.finish('rewardbuild', res);
})().catch(e => { console.error(e); process.exit(1); });
