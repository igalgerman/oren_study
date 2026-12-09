// #3192 Quest C5: the path's random fill offers never-played missions first; once every mission of the domain was played,
// nothing finished is put on the path by itself (replay stays the kid's choice: the "again" list). Synthetic fixture only.
const L = require('./lib');
const { chromium } = require('playwright');
(async () => {
  const out = []; const ok = (c, m, i) => out.push((c ? 'PASS ' : 'FAIL ') + m + (c || i == null ? '' : ' — ' + i));
  const b = await chromium.launch(); const ctx = await b.newContext(L.VIEWPORT);
  await ctx.addInitScript(() => { try { localStorage.clear(); } catch (e) {} window.__fast = true; window.__noFamily = true; });
  const page = await ctx.newPage(); const errs = []; page.on('pageerror', e => errs.push(e.message));
  await page.goto(L.URL); await L.noCoach(page);
  await page.waitForFunction(() => window.TAL && window.TAL.S);
  const r = await page.evaluate(() => {
    const T = window.TAL, pool = T.dailyPool(), by = {}; pool.forEach(id => { const k = T.ACT[id].b.id; (by[k] = by[k] || []).push(id); });
    const bid = Object.keys(by).find(k => by[k].length >= 3), g = { id: (T.GROUPS.find(x => x.ids.includes(bid)) || {}).id }, ids = by[bid], tl = T.S().tl;
    const draw = () => { const seen = new Set(); for (let i = 0; i < 30; i++) T.stepsOfRnd(g.id, 3, new Set()).forEach(x => seen.add(x)); return [...seen]; };
    pool.filter(id => id !== ids[0]).forEach(id => { tl[id] = { s: 3, n: 2, b: 0 }; });
    const oneFresh = draw();
    tl[ids[0]] = { s: 3, n: 1, b: 0 };
    const allSeen = draw();
    return { fresh: ids[0], oneFresh, allSeen };
  });
  ok(r.oneFresh.includes(r.fresh), 'one fresh mission left: it is offered', r.oneFresh.join());
  ok(r.oneFresh.every(x => x === r.fresh), 'finished missions are not put beside the fresh one', r.oneFresh.join());
  ok(r.allSeen.length === 0, 'all missions seen: nothing finished is offered by itself (replay by choice only)', r.allSeen.join());
  ok(errs.length === 0, 'no page errors', errs.join());
  console.log(out.join('\n')); await b.close(); L.finish('fresh-rotate', out);
})().catch(e => { console.error(e); process.exit(1); });
