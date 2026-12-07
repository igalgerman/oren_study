// #2845 a topic card sets "via topic-card" for the mission it starts, and a card that finds no mission sets nothing (the via stays unset).
const { chromium } = require('playwright');
const L = require('./lib.js');
const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
(async () => {
  const b = await chromium.launch(); const ctx = await b.newContext(L.VIEWPORT);
  await ctx.addInitScript(() => { window.__fast = true; window.__noFamily = true; try { localStorage.clear(); } catch (e) {} });
  const p = await ctx.newPage(); const errs = []; p.on('pageerror', e => errs.push(e.message));
  await p.goto(L.URL); await L.noCoach(p);
  const r = await p.evaluate(async () => { const O = window.OREN, T = window.TAL, H = window.HEALTH, sl = ms => new Promise(r => setTimeout(r, ms));
    O.save.story.intro = 1; T.S().prof = { an: 'cat', col: '#3a8fc4', love: 'art' }; O.persist();
    const cnt = () => O.evBuf().filter(e => e.k === 'mis');
    const dm = H.domOf(T.dailyPool().find(id => H.domOf(id) && H.domOf(id) !== 'math' && H.domOf(id) !== 'arcade'));
    const m0 = cnt().length; H.goDom(dm, 'topic-card'); await sl(500); const a = cnt().slice(m0).map(e => e.via);
    await sl(3200); const m1 = cnt().length; H.goDom('no-such-domain', 'topic-card'); await sl(300);
    return { dm, a, none: cnt().length === m1 }; });
  ok('#2845 a topic card that starts a mission logs via topic-card', !!r.dm && r.a.length === 1 && r.a[0] === 'topic-card', JSON.stringify(r));
  ok('#2845 a topic card with no mission starts nothing', r.none);
  ok('no errors', errs.length === 0, errs.join('|'));
  L.finish('topiccard', res); await b.close();
})();
