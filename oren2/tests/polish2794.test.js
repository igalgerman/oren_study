// #2794 polish: parent skip chip moves on in a path, top-bar back stays tappable over a result card, path math step back goes home.
const L = require('./lib'); const { chromium } = require('playwright'); const sleep = ms => new Promise(r => setTimeout(r, ms));
const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
(async () => { const b = await chromium.launch();
  for (const vp of [{ width: 390, height: 844 }, { width: 1366, height: 768 }]) {
    const ctx = await b.newContext({ viewport: vp, isMobile: vp.width < 600, hasTouch: vp.width < 600 });
    await ctx.addInitScript(() => { try { localStorage.clear(); } catch (e) {} window.__fast = true; window.__noFamily = true; });
    const p = await ctx.newPage(); const errs = []; p.on('pageerror', e => errs.push(e.message)); p.on('dialog', d => d.dismiss());
    await p.goto(L.URL); await p.waitForFunction(() => window.TAL && window.OREN, null, { timeout: 20000 }); await L.noCoach(p);
    await p.evaluate(() => { const O = window.OREN; O.save.story.intro = 1; window.TAL.S().prof = { an: 'cat', col: '#3a8fc4', love: 'art' }; O.showMap(); });
    const tag = ' @' + vp.width;
    // 1: the parent skip chip in a path mission goes on to the next mission, not home
    const sk = await p.evaluate(async () => { const T = window.TAL, O = window.OREN, w = ms => new Promise(r => setTimeout(r, ms));
      const ids = T.dailyPool().filter(i => i !== 'math' && !/:/.test(i)).slice(0, 2); const d = T.dailyEnsure(); d.t = ids.slice(); d.done = ids.map(() => 0); d.ch = 'math'; d.q = [];
      window.TAL_step(0); await w(400); T.S().last = { id: ids[0] };
      const chip = [...document.querySelectorAll('.pchip')].find(x => /דלג/.test(x.textContent)); if (!chip) return { chip: false };
      const vis = () => [...document.querySelectorAll('.screen')].filter(e => !e.hidden).map(e => e.id).join();
      const before = vis(); chip.click(); await w(600); return { chip: true, before, after: vis(), done: T.dailyEnsure().done.slice(), ids }; });
    ok('parent skip chip in a path mission goes on to the next mission' + tag, sk.chip && sk.after && sk.after !== 'sHome' && sk.done[0], JSON.stringify(sk));
    // 2: a result card (#ov) does not cover the top-bar back / home button
    const cov = await p.evaluate(async () => { const O = window.OREN, T = window.TAL, w = ms => new Promise(r => setTimeout(r, ms)); const id = 'read-first'; T.ACT[id].run(() => O.showMap()); await w(400); T.finishAct(id, 0, 5, 0, () => O.showMap()); await w(500); const ov = document.querySelector('#ov'); const out = { up: !ov.hidden };
      for (const id of ['btnBack']) { const e = document.getElementById(id); const r = e.getBoundingClientRect(); const t = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2); out[id] = !!t && (t === e || e.contains(t)); } ov.hidden = true; return out; });
    ok('top-bar back button is tappable while a result card is up' + tag, cov.up && cov.btnBack === true, JSON.stringify(cov));
    // 3: daily path math step: ‹ on the world screen goes home (not the world map)
    const m = await p.evaluate(async () => { const T = window.TAL, O = window.OREN, w = ms => new Promise(r => setTimeout(r, ms)); const d = T.dailyEnsure(); d.t = ['math']; d.done = [0]; d.ch = 'math'; d.q = [];
      O.save.story[window.__oren4.WORLDS[0].id + '-in'] = 0; window.TAL_step(0); await w(500);
      const vis = () => [...document.querySelectorAll('.screen')].filter(e => !e.hidden).map(e => e.id).join(); const a = vis(); document.getElementById('btnBack').click(); await w(500); return [a, vis()]; });
    ok('path math step: ‹ on the world screen goes home' + tag, m[0] === 'sWorld' && m[1] === 'sHome', JSON.stringify(m));
    ok('no page errors' + tag, errs.length === 0, errs.join(';')); await ctx.close(); }
  await b.close(); L.finish('polish2794', res); })();
