// #4061: inside a subject with more than 3 topics the "more" tile stays in the SAME place on every page (a second tap lands on it, not on empty background).
const L = require('./lib');
const { chromium } = require('playwright');
(async () => {
  const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
  const b = await chromium.launch();
  const ctx = await b.newContext(L.VIEWPORT);
  await ctx.addInitScript(() => { try { localStorage.clear(); } catch (e) {} window.__fast = true; window.__noFamily = true; });
  const p = await ctx.newPage(); const errs = []; p.on('pageerror', e => errs.push(e.message)); p.on('dialog', d => d.dismiss());
  await p.goto(L.URL); await L.noCoach(p);
  await p.evaluate(() => { const O = window.OREN; O.save.story.intro = 1; window.TAL.S().prof = { an: 'cat', col: '#3a8fc4', love: 'art' }; O.showMap(); });
  const subjects = await p.evaluate(() => window.TAL.GROUPS.map(g => ({ id: g.id, pages: window.TAL.topicsFor(g, 0).more ? Math.ceil((function () { let n = 0, q = 0; for (let i = 0; i < 20; i++) { const t = window.TAL.topicsFor(g, i); n += t.length; if (t.more === 0 || i > 0 && t.more === 1) break; q = i + 1; } return n; })() / 3) : 1 })));
  const multi = subjects.filter(s => s.pages > 1);
  ok('some subject has more than one page (the test is not empty)', multi.length > 0, JSON.stringify(subjects));
  const broken = [];
  for (const s of multi) {
    const pos = [];
    for (let pg = 0; pg < s.pages; pg++) {
      const r = await p.evaluate(({ id, pg }) => { document.querySelector('#ov').hidden = true; const g = window.TAL.GROUPS.find(x => x.id === id); window.TAL.otherDay(g, pg);
        const e = document.querySelector('#sTal [data-act="o:more:' + id + '"]'); if (!e) return null; const q = e.getBoundingClientRect(); return [Math.round(q.x), Math.round(q.y), Math.round(q.width), Math.round(q.height)]; }, { id: s.id, pg });
      pos.push(r);
    }
    if (pos.some(r => !r) || pos.some(r => r.join() !== pos[0].join())) broken.push(s.id + ': ' + JSON.stringify(pos));
  }
  ok('the "more" tile is in the same place on every page of every subject (' + L.variant + ')', broken.length === 0, broken.join(' | '));
  ok('no page error', errs.length === 0, errs.join('; '));
  await b.close();
  L.finish('morepos', res);
})();
