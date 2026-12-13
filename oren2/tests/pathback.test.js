// #3126: Back inside an unfinished path step leaves the step (goes to home / the map); it never reopens the same step.
// Walk per step kind (story, quiz, music, arcade-break -> story), via tests/walk.js. No play data.
const W = require('./walk');
const L = require('./lib');
const { chromium } = require('playwright');
const sleep = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
  const b = await chromium.launch();
  const ctx = await b.newContext(L.VIEWPORT);
  await ctx.addInitScript(() => { try { localStorage.clear(); } catch (e) {} window.__fast = true; window.__noFamily = true; });
  const p = await ctx.newPage(); const errs = []; p.on('pageerror', e => errs.push(e.message)); p.on('dialog', d => d.dismiss());
  await p.goto(L.URL); await p.waitForFunction(() => window.TAL && window.TAL.S); await L.noCoach(p);
  await p.evaluate(() => { const O = window.OREN, T = window.TAL; O.save.story.intro = 1; T.S().prof = { an: 'cat', col: '#3a8fc4', love: 'art' }; O.showMap(); });
  await sleep(300);
  // one id of each step kind that is a path mission (no ':' ids)
  const kinds = await p.evaluate(() => { const T = window.TAL, pool = T.dailyPool(), ids = Object.keys(T.ACT).filter(i => pool.includes(i) || /^story-/.test(i)), pick = re => ids.find(i => re.test(i));
    return { story: pick(/^story-/), quiz: pick(/^(math-|sci-|world-)/) || ids.find(i => !/^story-|^music|^mus-/.test(i)), music: pick(/^mus/) }; });
  await p.evaluate(k => { window.__kinds = k; }, kinds); const ids = Object.keys(kinds).filter(k => kinds[k]);
  // install a start counter on every walked mission
  await p.evaluate(k => { const T = window.TAL; window.__starts = {}; Object.values(k).filter(Boolean).forEach(id => { const a = T.ACT[id], r = a.run; a.run = function () { window.__starts[id] = (window.__starts[id] | 0) + 1; return r.apply(this, arguments); }; });
    /* #3396 a story step opens the story shelf instead of running the story: its start is the shelf opening */
    const os = T.openStories; T.openStories = function (back, step) { if (step) window.__starts[step] = (window.__starts[step] | 0) + 1; return os.apply(this, arguments); }; }, kinds);
  const where = () => p.evaluate(() => ({ home: !document.querySelector('#sHome').hidden, tal: !document.querySelector('#sTal').hidden }));
  const w = await W.walkScreens(ids, async kind => {
    await p.evaluate(({ id }) => { const T = window.TAL; document.querySelector('#ov').hidden = true; window.__starts[id] = 0; const d = T.dailyEnsure(); d.t = [id, ...d.t.filter(x => x !== id).slice(0, 3)]; d.done = d.t.map(() => 0); window.OREN.showMap(); T.nextStep ? window.TAL_step(0) : 0; }, { id: kinds[kind] });
    await sleep(300);
    await p.mouse.click(5, 5); await sleep(50);   // a real tap re-arms the back-gesture guard entry
    await p.evaluate(() => history.back()); await sleep(600);   // the phone's back gesture (popstate), not the on-screen button
  }, async kind => {
    const n = await p.evaluate(id => window.__starts[id] | 0, kinds[kind]);
    return n === 1 ? true : 'the step reopened itself (' + n + ' starts)';
  });
  res.push(W.walkLine('#3126 Back inside an unfinished path step does not reopen it', w));
  // arcade break round, then the end card Continue into the next path step, then one Back (the step is the path's own second step, whatever its kind)
  const w2 = await W.walkScreens(['arcade-break -> next step'], async () => {
    const tg = await p.evaluate(() => { const T = window.TAL, O = window.OREN; document.querySelector('#ov').hidden = true; const d = T.dailyEnsure(); const pl = T.dailyPool().filter(x => T.ACT[x] && !/^story-/.test(x)); d.t = [pl[0], pl[1]]; d.done = [0, 0];
      const i = d.t.findIndex((x, k) => k > 0 && T.ACT[x]); if (i < 1) return null;
      d.t = d.t.slice(0, i + 1); d.done = d.t.map(() => 0); const qid = d.t[0], sid = d.t[i]; if (!T.ACT[qid]) return null;
      d.t = [qid, sid]; d.done = [0, 0]; O.save.frb = 3; window.__starts = {}; window.__sid = sid;
      const r = T.ACT[sid].run; T.ACT[sid].run = function () { window.__starts[sid] = (window.__starts[sid] | 0) + 1; return r.apply(this, arguments); };
      T.ACT[qid].run = back => { T.record(qid, 2); T.result({ stars: 2, gems: 0, back }); }; O.showMap(); window.TAL_step(0); return sid; });
    if (!tg) throw new Error('no usable two-step path');
    await sleep(500);
    await p.locator('#ov [data-act=next]').click(); await sleep(400);
    await p.locator('#ov [data-act=brk-yes]').click(); await sleep(600);
    await p.evaluate(() => window.__arc.finish(100)); await sleep(600);
    await p.locator('#ov [data-act=next]').click();
    await p.waitForFunction(() => document.querySelector('#sTal .dcard') || (window.__starts[window.__sid] | 0), null, { timeout: 4000 }).catch(() => {}); await sleep(200);
    if (await p.locator('#sTal .dcard').count()) { await p.locator('#sTal .dcard').first().click(); await sleep(600); }   // the two-choice screen: the path's own step is the first card
    if (await p.evaluate(() => !document.querySelector('#sHome').hidden)) throw new Error('the step did not open');
    await p.mouse.click(5, 5); await sleep(50);
    await p.evaluate(() => history.back()); await sleep(800);
  }, async () => {
    const at = await where(); await sleep(1500); const at2 = await where();   // home, and still home a moment later: nothing reopened the step
    return at.home && at2.home ? true : 'home ' + at.home + ' then ' + at2.home;
  });
  res.push(W.walkLine('#3126 arcade end card Continue into a path step, then Back, lands on home', w2));
  ok('no page errors', errs.length === 0, errs.join(' | '));
  await b.close();
  L.finish('pathback', res);
})();
