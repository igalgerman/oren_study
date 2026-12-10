// #3389 (part of #3314, epic #3309): "fit" walk. Every screen of ci/universe.json is opened (ci/screens.js openers) in short desktop windows and at three browser zoom levels.
//   Window rule: widths 960 / 1280 x heights 450 / 550: a screen breaks it when the page scrolls, a visible button is cut off by the window edge, or the main button is not fully in view.
//   Zoom rule: zoom 67% / 100% / 150% (the window shrinks / grows in CSS px like a real browser zoom): a screen breaks it when a visible button is under 44 px (#3300) or two buttons overlap.
// REPORT MODE (#3314): the broken screens are written to the run log as `REPORT ...` lines; the suite stays green. Set FIT_ENFORCE=1 (the fix task) to make them FAIL lines.
const W = require('./walk'), L = require('./lib'), S = require('../ci/screens');
const { chromium } = require('playwright');
const IDS = require('../ci/universe.json').screens;
const WINDOWS = [[960, 450], [960, 550], [1280, 450], [1280, 550]], ZOOMS = [0.67, 1, 1.5], ZOOM_BASE = [1280, 720], MIN = 44;
// measured in the page: visible buttons of the open screen + the hud buttons
const MEASURE = () => {
  const vis = e => { const r = e.getBoundingClientRect(), cs = getComputedStyle(e); return r.width > 0 && r.height > 0 && cs.visibility !== 'hidden' && cs.display !== 'none' && !e.closest('[hidden]') && cs.opacity !== '0'; };
  const scr = [...document.querySelectorAll('#screens > .screen')].find(e => !e.hidden && getComputedStyle(e).display !== 'none');
  const sel = 'button, .bigbtn, .ucard, .chb, .lvl, .tool, [role=button]';
  const btns = [...(scr ? scr.querySelectorAll(sel) : []), ...document.querySelectorAll('#btnBack,#btnHome,#btnPause,#btnFwd')].filter(vis)
    .filter((e, i, a) => a.indexOf(e) === i && !a.some(o => o !== e && o.contains(e) && o.matches(sel) && false));
  const rects = btns.map(e => { const r = e.getBoundingClientRect(); return { id: (e.id || e.className || e.tagName).toString().split(' ')[0], x: r.x, y: r.y, w: r.width, h: r.height, main: !!e.matches('.bigbtn,.ucard,.chb,.lvl,.tool,button'), el: e }; });
  const de = document.documentElement, out = { vw: innerWidth, vh: innerHeight, scrollH: Math.max(de.scrollHeight, document.body.scrollHeight), scrollW: Math.max(de.scrollWidth, document.body.scrollWidth),
    scrollIn: scr ? [scr, ...scr.querySelectorAll('*')].filter(e => { const o = getComputedStyle(e).overflowY; return (o === 'auto' || o === 'scroll') && e.scrollHeight > e.clientHeight + 2 && e.clientHeight > 0; }).length : 0,
    rects: rects.map(({ el, ...r }) => r) };
  out.overlap = []; for (let i = 0; i < rects.length; i++) for (let j = i + 1; j < rects.length; j++) { const a = rects[i], b = rects[j];
    if (a.el.contains(b.el) || b.el.contains(a.el)) continue;
    const ox = Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x), oy = Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y);
    if (ox > 2 && oy > 2) out.overlap.push(a.id + '/' + b.id); }
  return out;
};
const windowRule = m => {
  const why = [];
  if (m.scrollH > m.vh + 1 || m.scrollIn) why.push('needs scrolling');
  const cut = m.rects.filter(r => r.y < -1 || r.x < -1 || r.y + r.h > m.vh + 1 || r.x + r.w > m.vw + 1).map(r => r.id);
  if (cut.length) why.push('cut off: ' + [...new Set(cut)].slice(0, 3).join(','));
  if (m.rects.length && !m.rects.some(r => r.main && r.y >= -1 && r.y + r.h <= m.vh + 1 && r.x >= -1 && r.x + r.w <= m.vw + 1)) why.push('main button hidden');
  return why.length ? why.join('; ') : true;
};
const zoomRule = m => {
  const why = [], small = m.rects.filter(r => r.w < MIN || r.h < MIN).map(r => r.id + ' ' + Math.round(r.w) + 'x' + Math.round(r.h));
  if (small.length) why.push('button under ' + MIN + ' px: ' + [...new Set(small)].slice(0, 3).join(','));
  if (m.overlap.length) why.push('overlap: ' + [...new Set(m.overlap)].slice(0, 3).join(','));
  return why.length ? why.join('; ') : true;
};
(async () => {
  const res = [], enforce = process.env.FIT_ENFORCE === '1', b = await chromium.launch();
  // the rules themselves (pure): a fitting screen passes, each kind of breakage is named
  const R = (o = {}) => ({ vw: 960, vh: 450, scrollH: 450, scrollW: 960, scrollIn: 0, overlap: [], rects: [{ id: 'go', x: 10, y: 10, w: 100, h: 60, main: true }], ...o });
  const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
  ok('window rule: a fitting screen passes', windowRule(R()) === true);
  ok('window rule: scrolling, cut-off and hidden main button are named', /scrolling/.test(windowRule(R({ scrollH: 700 }))) && /cut off/.test(windowRule(R({ rects: [{ id: 'x', x: 10, y: 420, w: 50, h: 60, main: true }] }))) && /main button hidden/.test(windowRule(R({ rects: [{ id: 'x', x: 10, y: 440, w: 50, h: 60, main: true }] }))));
  ok('zoom rule: small button and overlap are named', zoomRule(R()) === true && /under 44/.test(zoomRule(R({ rects: [{ id: 's', x: 0, y: 0, w: 30, h: 50 }] }))) && /overlap/.test(zoomRule(R({ overlap: ['a/b'] }))));
  const groups = [];   // [{ rule, total, broken }]
  async function walkAt(name, vp, scale, rule) {
    const ctx = await b.newContext({ viewport: { width: vp[0], height: vp[1] }, deviceScaleFactor: scale, serviceWorkers: 'block' });
    await ctx.addInitScript(() => { try { localStorage.clear(); } catch (e) {} window.__fast = true; window.__noFamily = true; });
    const p = await ctx.newPage(); p.errs = []; p.on('pageerror', e => p.errs.push(e.message)); p.on('dialog', d => d.dismiss());
    await p.goto(L.URL); await L.noCoach(p);
    await p.evaluate(() => { const O = window.OREN; O.save.story.intro = 1; window.TAL.S().prof = { an: 'cat', col: '#3a8fc4', love: 'art' }; O.showMap(); });
    let m; const w = await W.walkScreens(IDS, async id => { const f = S.SCREENS_OPEN[id]; if (!f) throw new Error('no way to open it'); await f(p); await L.sleep(250); },
      async id => { if (!await p.evaluate(id => { const v = [...document.querySelectorAll('#screens > .screen')].filter(e => !e.hidden && getComputedStyle(e).display !== 'none'); return v.length === 1 && v[0].id === id; }, id)) return 'did not open';
        m = await p.evaluate(MEASURE); return rule(m); });
    groups.push({ name, w }); await ctx.close();
  }
  for (const [w, h] of WINDOWS) await walkAt('window ' + w + 'x' + h, [w, h], 1, windowRule);
  // browser zoom z: the page sees a window of base/z CSS px (what a real zoom does)
  for (const z of ZOOMS) await walkAt('zoom ' + Math.round(z * 100) + '%', [Math.round(ZOOM_BASE[0] / z), Math.round(ZOOM_BASE[1] / z)], z, zoomRule);
  for (const g of groups) {
    const line = W.walkLine('fit ' + g.name, g.w);
    if (enforce) res.push(line); else { console.log('REPORT (expected to fail until #3314 fixes it) ' + line.replace(/^(PASS|FAIL) /, '')); res.push('PASS report ' + g.name + ' walked ' + g.w.total + ' screens (' + g.w.broken.length + ' break the rule)'); }
  }
  await b.close();
  L.finish('fit', res);
})();
