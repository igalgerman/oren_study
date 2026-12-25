// #3178 (quest A1): every route the kid can reach is in the ORDINARY flow from the home screen, on a phone and on a desktop (suite arg: phone | desktop).
// Walks with tests/walk.js (#745) by real taps only: home -> "something else" -> the tiles -> the buildings, the arcade hall, the world screen tools.
// Fails with the list of routes it cannot reach. A route that is known not to be reachable yet is in KNOWN with the issue that fixes it; the walk fails
// when a route that is not listed breaks, and when a listed one is reachable again (so the list stays true). Synthetic profile only (#786).
const L = require('./lib'); const W = require('./walk');
const { chromium } = require('playwright'); const sleep = L.sleep;
const HUBONLY = 'free drawing, the gallery and free build (art and blocks menus, from the tiles of something else)';
const KNOWN = {};   // route id -> issue that fixes it (A1 findings)
(async () => {
  const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
  const b = await chromium.launch(); const errs = [];
  const ctx = await b.newContext(L.VIEWPORT);
  await ctx.addInitScript(() => { try { localStorage.clear(); } catch (e) {} window.__fast = true; window.__noFamily = true; window.__moments = false; });
  const p = await ctx.newPage(); p.on('pageerror', e => errs.push(e.message)); p.on('dialog', d => d.dismiss());
  await p.goto(L.URL); await L.noCoach(p);
  await p.evaluate(() => { const O = window.OREN, T = window.TAL; O.save.story.intro = 1; O.WORLDS.forEach(w => { O.save.story[w.id + '-in'] = 1; });
    T.S().prof = { an: 'cat', col: '#3a8fc4', love: 'art' }; T.S().set.noTrio = 1; O.persist();
    window.__ran = []; Object.keys(T.ACT).forEach(id => { T.ACT[id].run = function () { window.__ran.push(id); }; }); const os = T.openStories; T.openStories = (back, step) => { if (step && T.ACT[step]) T.ACT[step].run(back); else os(back, step); };   /* #3396 a story step opens the shelf: the stub counts it as run */ });   // a started activity is only written down: the walk is about the way in
  /* #3666 after a click or a redraw, wait until the screen has really stopped changing (the visible screen, its size and the started-activity list the same on 3 frame pairs in a row) instead of a fixed 300 ms that a loaded machine overran (the cause of the flaky 'every route is reachable' check); a short 100 ms floor first */
  /* #2293 the math tile opens the journey's next level also when the variety rule (T.vary) dropped the level from the new steps: it opened another mission then (ln-math, a story, music),
     about 1 walk in 40, by the random first path step. The journey route forces that case (__noMath), so every run covers it */
  await p.evaluate(() => { const T = window.TAL, vary = T.vary; T.vary = function (...a) { const r = vary.apply(this, a); if (!window.__noMath) return r; window.__noMath = 0; return ['ln-math', ...r.filter(x => x !== 'math' && x !== 'ln-math')]; }; });
  const settle = async () => { await sleep(100); let prev = '', same = 0;
    for (let k = 0; k < 60 && same < 3; k++) { const sig = await p.evaluate(() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(() => { const s = [...document.querySelectorAll('#screens > *')].find(e => !e.hidden && e.id); r((s ? s.id + ':' + s.innerHTML.length : '') + ':' + window.__ran.length); }))));
      same = sig === prev ? same + 1 : 0; prev = sig; } };
  const home = async () => { await p.evaluate(() => { document.querySelector('#ov').hidden = true; window.TAL.dailyEnsure().f2 = 1; window.OREN.showMap(); window.__ran.length = 0; }); await settle(); };
  const here = () => p.evaluate(() => { const s = [...document.querySelectorAll('#screens > *')].find(e => !e.hidden && e.id); return s ? s.id : ''; });
  const vis = sel => p.evaluate(sel => [...document.querySelectorAll(sel)].some(e => e.offsetParent !== null && e.getBoundingClientRect().width > 0), sel);
  const tap = async sel => { if (!await vis(sel)) throw new Error('no visible ' + sel); await p.evaluate(sel => [...document.querySelectorAll(sel)].find(e => e.offsetParent !== null).click(), sel); await settle(); };
  const ran = () => p.evaluate(() => window.__ran.slice());
  const more = async () => { await home(); await tap('#sHome [data-act="more"]'); };
  /* #3666 wait on the screen itself (15 s cap, then the check reports what it saw): the level is open once the visible screen is no longer the tiles; the back arrow is done once the world screen is visible */
  const shown = f => p.waitForFunction(f, null, { timeout: 15000 }).catch(() => {});
  const leftTiles = () => shown(() => { const s = [...document.querySelectorAll('#screens > *')].find(e => !e.hidden && e.id); return !!s && s.id !== 'sTal'; });
  const atWorld = () => shown(() => { const s = [...document.querySelectorAll('#screens > *')].find(e => !e.hidden && e.id); return !!s && s.id === 'sWorld'; });
  /* #3992 tool() runs after the journey: by then the math tile opens no level (it starts a math step, stubbed: __ran grows, the tiles stay; or it goes home) and the back arrow
     goes home, so here wait for what really happens (left the tiles, or __ran grew, or home; then the world screen or home), never the 15 s cap of a screen that never comes */
  const scr = () => { const s = [...document.querySelectorAll('#screens > *')].find(e => !e.hidden && e.id); return s ? s.id : ''; };
  const tool = async name => { await more(); const n0 = (await ran()).length; await tap('#sTal [data-act="o:math"]');
    await shown(`((${scr})() !== 'sTal') || window.__ran.length > ${n0}`); await tap('#btnBack'); await shown(`['sWorld', 'sHome'].includes((${scr})())`);   // the math tile starts the level (first visit); its back arrow is the way to the world screen
    const ok2 = await p.evaluate(n => { const t = [...document.querySelectorAll('#sWorld .tool')].find(e => e.textContent.includes(n)); if (t) t.click(); return !!t; }, name); if (!ok2) throw new Error('no tool ' + name); await sleep(400); };
  const on = await p.evaluate(() => window.TAL.BUILD.filter(x => window.TAL.bState(x) === 'on').map(x => x.id));
  const poolB = await p.evaluate(() => { const pool = window.TAL.dailyPool(); return window.TAL.BUILD.map(x => x.id + ':' + x.acts.filter(a => pool.includes(a.id)).length + ':' + x.acts.filter(a => a.peer).length); });

  // 1. the fixed routes, each by taps from home
  const fixed = {
    'path step (the big play)': async () => { await home(); await tap('#sHome [data-act="go"]'); return (await here()) !== 'sHome' || (await ran()).length > 0 || 'home did not change'; },
    'something else (the 6 tiles)': async () => { await more(); return (await vis('#sTal [data-act^="o:"]')) || 'no tiles'; },
    'the journey (math level, then the world screen)': async () => { await p.evaluate(() => { window.__noMath = 1; }); await more(); await tap('#sTal [data-act="o:math"]'); await leftTiles(); const lvl = await here(); await tap('#btnBack'); await atWorld(); return (await here()) === 'sWorld' && (await vis('#sWorld .tool')) || 'level ' + lvl + ' then ' + (await here()); },
    'the kingdom and the building world (build)': async () => { await tool('הַמַּמְלָכָה'); return (await here()) === 'sKing' && (await vis('#sKing')) || 'no kingdom: ' + (await here()); },
    'the teacher': async () => { await tool('הַמּוֹרֶה'); return (await here()) === 'sTeach' || 'no teacher: ' + (await here()); },
    'the times table': async () => { await tool('לוּחַ הַכֶּפֶל'); return (await here()) === 'sTable' || 'no table: ' + (await here()); },
    'the arcade hall': async () => { await more(); await tap('#sTal [data-act="o:arcade"]'); return (await vis('#sTal .cab')) || 'no cabinets'; },
    'playing with a parent (together)': async () => { await more(); await tap('#sTal [data-act="o:tog"]'); return (await here()) !== 'sHome' && ((await ran()).length > 0 || (await here()) !== 'sTal' || (await vis('#sTal'))) || 'nothing started'; },
    'three minutes': async () => { await more(); await tap('#sTal [data-act="o:three"]'); return (await ran()).length > 0 || 'no mission started'; },
    // #3241 the art tile and the blocks tile open their own menu: free drawing, the gallery and free build (not in the daily pool) are in it
    [HUBONLY]: async () => { const miss = [];
      for (const [bid, acts] of [['art', ['art-draw', 'art-gal']], ['blocks', ['blk-free']]]) {
        await more(); const g = await p.evaluate(() => [...document.querySelectorAll('#sTal [data-act^="o:g:"]')].map(e => e.dataset.act)); let found = false;
        for (const t of g) { await more(); await tap('#sTal [data-act="' + t + '"]'); const sel = '#sTal [data-act="o:b:' + bid + '"]';
          for (let pg = 0; pg < 4 && !await vis(sel); pg++) { const mo = '#sTal [data-act^="o:more:"]'; if (!await vis(mo)) break; await tap(mo); }
          if (!await vis(sel)) continue; await tap(sel); found = true;
          for (const a of acts) if (!await vis('#sTal [data-act="a:' + a + '"]')) miss.push(a + ' not in the ' + bid + ' menu');
          break; }
        if (!found) miss.push('no tile for ' + bid); }
      return miss.length === 0 || miss.join(', '); },
  };
  const w1 = await W.walkScreens(Object.keys(fixed), async () => {}, async id => { await sleep(0); const r = await fixed[id](); return r === true ? true : String(r); });
  // 2. every building: its tile is on a door the kid can tap, and the tap starts one of its activities
  const reach = {};
  const bw = await W.walkScreens(on, async id => {
    await more(); const g = await p.evaluate(() => [...document.querySelectorAll('#sTal [data-act^="o:g:"]')].map(e => e.dataset.act));
    reach[id] = null;
    for (const t of g) { await more(); await tap('#sTal [data-act="' + t + '"]');
      const sel = '#sTal [data-act="o:b:' + id + '"]';
      for (let pg = 0; pg < 4 && !await vis(sel); pg++) { const mo = '#sTal [data-act^="o:more:"]'; if (!await vis(mo)) break; await tap(mo); }   // #3179 the "עוֹד" tile shows the next 3 topics
      if (await vis(sel)) { await tap(sel); reach[id] = (await ran()).map(x => x); if (!reach[id].length && await vis('#sTal .acts .actc')) reach[id] = ['menu']; return; }   // #3241 art / blocks: the tile opens the building's menu
      const r = await ran(); if (r.length && await p.evaluate((a, id) => a.some(x => window.TAL.ACT[x] && window.TAL.ACT[x].b.id === id), r, id)) { reach[id] = r; return; } }
  }, async id => reach[id] && reach[id].length ? true : reach[id] ? 'tile found but no activity started' : 'no door leads to this building');
  const typing = on.includes('type'), stories = on.includes('stories');
  ok('typing is reached on a desktop and left out on a touch-only phone (it needs a keyboard, by design); stories always', stories && typing === (L.variant !== 'phone'), 'type=' + typing + ' stories=' + stories);
  // 3. the rule: nothing breaks that is not listed with its issue, and nothing listed is reachable again
  const bad = [...w1.broken, ...bw.broken.map(x => 'building ' + x)];
  const idOf = s => s.split(': ')[0];
  const known = Object.keys(KNOWN), unlisted = bad.filter(s => !known.some(k => idOf(s) === k || idOf(s) === 'building ' + k));
  const stale = known.filter(k => !bad.some(s => idOf(s) === k || idOf(s) === 'building ' + k));
  res.push(W.walkLine('#3178 every route is reachable from home by taps (' + L.variant + '), not counting known gaps', { total: Object.keys(fixed).length + on.length, broken: unlisted }));
  ok('#3178 every known gap is still a gap (else delete it from KNOWN)', stale.length === 0, stale.join(', '));
  console.log('NOTE routes: ' + (Object.keys(fixed).length + on.length) + ' walked, known gaps: ' + known.map(k => k + ' ' + KNOWN[k]).join(' | '));
  console.log('NOTE buildings (id:pool acts:peer acts): ' + poolB.join(' '));
  ok('no page error', errs.length === 0, errs.slice(0, 3).join(' | '));
  await b.close(); L.finish('routes-' + L.variant, res);
})().catch(e => { console.log('FAIL crashed — ' + e.message); console.log('RESULT routes-' + L.variant + ' 0 1'); process.exitCode = 1; });
