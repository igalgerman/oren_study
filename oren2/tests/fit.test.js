// #3389 (part of #3314, epic #3309): "fit" walk. Every screen of ci/universe.json is opened (ci/screens.js openers) in short desktop windows and at three browser zoom levels.
//   Window rule: widths 960 / 1280 x heights 450 / 550: a screen breaks it when the page scrolls, a visible button is cut off by the window edge, or the main button is not fully in view.
//   Zoom rule: zoom 67% / 100% / 150% (the window shrinks / grows in CSS px like a real browser zoom): a screen breaks it when a visible button is under 44 px (#3300) or two buttons overlap.
// #3391: the rules are ENFORCED now (the report mode of #3389 is gone): every broken screen is a FAIL line that lists the screens.
//   Also here: a desktop start tap asks for full screen (a phone does not, a refusal is harmless), and leaving full screen never breaks a screen.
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
  const res = [], b = await chromium.launch();
  // the rules themselves (pure): a fitting screen passes, each kind of breakage is named
  const R = (o = {}) => ({ vw: 960, vh: 450, scrollH: 450, scrollW: 960, scrollIn: 0, overlap: [], rects: [{ id: 'go', x: 10, y: 10, w: 100, h: 60, main: true }], ...o });
  const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
  ok('window rule: a fitting screen passes', windowRule(R()) === true);
  ok('window rule: scrolling, cut-off and hidden main button are named', /scrolling/.test(windowRule(R({ scrollH: 700 }))) && /cut off/.test(windowRule(R({ rects: [{ id: 'x', x: 10, y: 420, w: 50, h: 60, main: true }] }))) && /main button hidden/.test(windowRule(R({ rects: [{ id: 'x', x: 10, y: 440, w: 50, h: 60, main: true }] }))));
  ok('zoom rule: small button and overlap are named', zoomRule(R()) === true && /under 44/.test(zoomRule(R({ rects: [{ id: 's', x: 0, y: 0, w: 30, h: 50 }] }))) && /overlap/.test(zoomRule(R({ overlap: ['a/b'] }))));
  const groups = [];   // [{ rule, total, broken }]
  async function walkAt(name, vp, scale, rule, leave) {
    const ctx = await b.newContext({ viewport: { width: vp[0], height: vp[1] }, deviceScaleFactor: scale, serviceWorkers: 'block' });
    await ctx.addInitScript(() => { try { localStorage.clear(); } catch (e) {} window.__fast = true; window.__noFamily = true; });
    const p = await ctx.newPage(); p.errs = []; p.on('pageerror', e => p.errs.push(e.message)); p.on('dialog', d => d.dismiss());
    await p.goto(L.URL); await L.noCoach(p);
    if (leave) { await p.setViewportSize({ width: leave[0], height: leave[1] }); await p.evaluate(() => document.dispatchEvent(new Event('fullscreenchange'))); await L.sleep(200); }   // the window shrinks when full screen is left
    await p.evaluate(() => { const O = window.OREN; O.save.story.intro = 1; window.TAL.S().prof = { an: 'cat', col: '#3a8fc4', love: 'art' }; O.showMap(); });
    let m; const w = await W.walkScreens(IDS, async id => { const f = S.SCREENS_OPEN[id]; if (!f) throw new Error('no way to open it'); await f(p); await L.sleep(250); },
      async id => { if (!await p.evaluate(id => { const v = [...document.querySelectorAll('#screens > .screen')].filter(e => !e.hidden && getComputedStyle(e).display !== 'none'); return v.length === 1 && v[0].id === id; }, id)) return 'did not open';
        m = await p.evaluate(MEASURE); return rule(m); });
    groups.push({ name, w }); await ctx.close();
  }
  for (const [w, h] of WINDOWS) await walkAt('window ' + w + 'x' + h, [w, h], 1, windowRule);
  // browser zoom z: the page sees a window of base/z CSS px (what a real zoom does)
  for (const z of ZOOMS) await walkAt('zoom ' + Math.round(z * 100) + '%', [Math.round(ZOOM_BASE[0] / z), Math.round(ZOOM_BASE[1] / z)], z, zoomRule);
  // leaving full screen: the page was made for 1366x768 and the window drops to 960x450 / 1280x550 (the fixes of a short window must follow it, and must go away again)
  for (const [w, h] of [[960, 450], [1280, 550]]) await walkAt('left full screen to ' + w + 'x' + h, [1366, 768], 1, windowRule, [w, h]);
  for (const g of groups) {
    const line = W.walkLine('fit ' + g.name, g.w);
    res.push(line);
  }
  // the start tap asks for full screen on a desktop browser only; a refusal changes nothing
  async function startCase(name, ctxOpt, stub) {
    const ctx = await b.newContext({ serviceWorkers: 'block', ...ctxOpt });
    await ctx.addInitScript(stub => { try { localStorage.clear(); } catch (e) {} window.__fast = true; window.__noFamily = true; window.__fs = 0;
      Element.prototype.requestFullscreen = function () { window.__fs++; return stub === 'refuse' ? Promise.reject(new TypeError('not allowed')) : Promise.resolve(); }; }, stub);
    const p = await ctx.newPage(); p.errs = []; p.on('pageerror', e => p.errs.push(e.message)); p.on('unhandledrejection', e => p.errs.push('rej'));
    await p.goto(L.URL); await L.noCoach(p); await p.click('#btnStart'); await L.sleep(500);
    const r = { fs: await p.evaluate(() => window.__fs), errs: p.errs.length, started: await p.evaluate(() => document.querySelector('#sStart').hidden || !document.querySelector('#dlg').hidden) }; await ctx.close(); return r;
  }
  { const d = await startCase('desktop', { viewport: { width: 1366, height: 768 } }, 'ok');
    ok('start tap on a desktop browser asks for full screen once', d.fs === 1 && d.errs === 0 && d.started, JSON.stringify(d));
    const r = await startCase('refused', { viewport: { width: 1366, height: 768 } }, 'refuse');
    ok('a refused full screen request changes nothing (no error, the game starts)', r.fs === 1 && r.errs === 0 && r.started, JSON.stringify(r));
    const ph = await startCase('phone', { viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true }, 'ok');
    ok('start tap on a phone does not ask for full screen (as before)', ph.fs === 0 && ph.errs === 0 && ph.started, JSON.stringify(ph)); }
  // the fit follows the window and goes away again: a short window scales the screen, a tall one leaves it alone; a phone is never touched
  { const ctx = await b.newContext({ viewport: { width: 1366, height: 768 }, serviceWorkers: 'block' });
    await ctx.addInitScript(() => { try { localStorage.clear(); } catch (e) {} window.__fast = true; window.__noFamily = true; });
    const p = await ctx.newPage(); await p.goto(L.URL); await L.noCoach(p);
    await p.evaluate(() => { const O = window.OREN; O.save.story.intro = 1; window.TAL.S().prof = { an: 'cat', col: '#3a8fc4', love: 'art' }; O.showMap(); }); await L.sleep(300);
    const zoomOf = () => p.evaluate(() => { const e = document.querySelector('#sHome'); return { z: e.style.zoom, over: document.querySelector('#screens').scrollHeight > document.querySelector('#screens').clientHeight + 1 }; });
    await p.setViewportSize({ width: 960, height: 450 }); await L.sleep(400); const s = await zoomOf();
    await p.setViewportSize({ width: 1366, height: 768 }); await L.sleep(400); const t = await zoomOf();
    ok('a short window scales the open screen to fit, a tall window leaves it as designed', s.z && +s.z < 1 && !s.over && t.z === '', JSON.stringify({ short: s, tall: t }));
    await ctx.close();
    const pc = await b.newContext({ viewport: { width: 844, height: 390 }, isMobile: true, hasTouch: true, serviceWorkers: 'block' });
    await pc.addInitScript(() => { try { localStorage.clear(); } catch (e) {} window.__fast = true; window.__noFamily = true; });
    const q = await pc.newPage(); await q.goto(L.URL); await L.noCoach(q);
    await q.evaluate(() => { const O = window.OREN; O.save.story.intro = 1; window.TAL.S().prof = { an: 'cat', col: '#3a8fc4', love: 'art' }; O.showMap(); }); await L.sleep(300);
    ok('a phone (even sideways) is never scaled', await q.evaluate(() => !document.documentElement.classList.contains('fitshort') && ![...document.querySelectorAll('.screen')].some(e => e.style.zoom)));
    await pc.close(); }
  await b.close();
  L.finish('fit', res);
})();
