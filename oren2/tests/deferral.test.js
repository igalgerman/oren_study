// #3182 (A5): one Back leaves the step and the same step does not come back the same day unless the kid chose it (deferral);
// a repeat he asked for (replay, practice again) is kept. Walk over the flow: Back once, Back twice, replay by choice, next day.
// Fake clock, synthetic path only; no play data.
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
  await p.evaluate(() => { const O = window.OREN, T = window.TAL; O.save.story.intro = 1; T.S().prof = { an: 'cat', col: '#3a8fc4', love: 'art' }; O.showMap();
    window.__off = 0; const r = Date.now; Date.now = () => r() + window.__off; window.__bk = {}; window.__runs = {};
    const ids = Object.keys(T.ACT).filter(i => T.pathPool().includes(i)); window.__ids = ids;
    ids.forEach(id => { T.ACT[id].run = back => { window.__bk[id] = back; window.__runs[id] = (window.__runs[id] | 0) + 1; }; }); const os = T.openStories; T.openStories = (back, step) => { if (step && T.ACT[step]) T.ACT[step].run(back); else os(back, step); };   /* #3396 a story step opens the shelf: the stub counts it as run */ });
  await sleep(300);
  // a path of 4 distinct steps of different kinds; the first is left by Back after 1 s
  const setup = () => p.evaluate(() => { const T = window.TAL, O = window.OREN, kinds = {}, pick = [];
    window.__ids.forEach(id => { const k = T.kindOf(id); if (!kinds[k] && pick.length < 4) { kinds[k] = 1; pick.push(id); } });
    T.S().daily = { d: O.today(), t: pick.slice(), done: pick.map(() => 0), claimed: 0, ch: 'plan', cr: [] }; window.__off = 0; window.__runs = {}; window.__bk = {}; return pick; });
  const backOnce = id => p.evaluate(id => { const T = window.TAL; window.__off = 0; window.TAL_step(T.S().daily.t.indexOf(id)); window.__off = 1000; window.__bk[id](); }, id);
  const st = () => p.evaluate(() => { const T = window.TAL, d = T.S().daily; return { t: d.t.slice(), q: (d.q || []).slice(), done: d.done.slice() }; });
  // 1. Back once: the step leaves today's path, is on today's deferral list, and Go does not pick it again
  const pick = await setup(); const id0 = pick[0];
  if (pick.length < 3) throw new Error('need 3 kinds of path steps, got ' + pick.length);
  await backOnce(id0); const s1 = await st();
  ok('#3182 Back once: the step leaves today\'s path and is deferred for the day', !s1.t.includes(id0) && s1.q.includes(id0), JSON.stringify(s1));
  ok('#3182 Back once: the path keeps its length (another step takes the place) and nothing is marked done', s1.t.length === pick.length && s1.done.every(x => !x), JSON.stringify(s1));
  const offer = await p.evaluate(id => { const T = window.TAL, d = T.dailyEnsure(); return { three: d.t.includes(id), pool: T.pathPool().filter(x => !d.t.includes(x) && !(d.q || []).includes(x)).includes(id) }; }, id0);
  ok('#3182 Back once: Go and the day\'s offers do not bring the same step back today', !offer.three && !offer.pool, JSON.stringify(offer));
  // 2. Back twice: a second Back from another step defers that one too; no deferred step returns
  const id1 = s1.t[0]; await backOnce(id1); const s2 = await st();
  ok('#3182 Back twice: both steps are deferred and neither is in the path', [id0, id1].every(x => !s2.t.includes(x) && s2.q.includes(x)), JSON.stringify(s2));
  // 3. a replay he chose stays: picking the deferred step himself runs it, keeps it, and a quick Back from it is not another deferral
  const r3 = await p.evaluate(id => { const T = window.TAL, O = window.OREN; const qn0 = ((T.S().daily.quickN || {})[T.kindOf(id)]) | 0; window.__off = 0; window.__runs[id] = 0; T.pathFirst(id); const ran = window.__runs[id] | 0; const inPath = T.S().daily.t.includes(id);
    window.__off = 1000; if (window.__bk[id]) window.__bk[id](); const d = T.S().daily; return { ran, inPath, stays: d.t.includes(id), n: (d.quickN || {})[T.kindOf(id)] | 0, qn0 }; }, id0);
  ok('#3182 a replay he chose runs, is kept in the path, and its quick Back is not a deferral', r3.ran === 1 && r3.inPath && r3.stays && r3.n === r3.qn0, JSON.stringify(r3));
  // 4. next day: the deferral is gone, the step is offered again
  const r4 = await p.evaluate(id => { const T = window.TAL, O = window.OREN; const d = T.S().daily; d.d = '2000-01-01'; const nd = T.dailyEnsure(); return { q: (nd.q || []).length, pool: T.pathPool().includes(id), hid: T.kindHidden(id) }; }, id0);
  ok('#3182 next day: the step is offered again (deferral does not carry over)', r4.q === 0 && r4.pool && !r4.hid, JSON.stringify(r4));
  // 5. walk over every kind: one Back defers it, a long try (5 s+) does not
  const kinds = await setup(); const w = await W.walkScreens(kinds, async id => { await setup(); await p.evaluate(ids => { const T = window.TAL; T.S().daily.t = ids.slice(); T.S().daily.done = ids.map(() => 0); }, kinds); await backOnce(id); },
    async id => { const s = await st(); return !s.t.includes(id) && s.q.includes(id) ? true : 'it came back or was not deferred'; });
  res.push(W.walkLine('#3182 one Back defers a step of every kind for the day', w));
  await setup(); const lt = await p.evaluate(id => { const T = window.TAL; window.__off = 0; window.TAL_step(0); window.__off = 20000; window.__bk[window.TAL.S().daily.t[0]](); const d = T.S().daily; return { first: d.t[0], q: (d.q || []).length }; }, kinds[0]);
  ok('#3182 a long try then Back does not defer the step', lt.first === kinds[0] && lt.q === 0, JSON.stringify(lt));
  ok('no page errors', errs.length === 0, errs.join(' | '));
  await b.close();
  L.finish('deferral', res);
})();
