// #3389 (part of #3314, epic #3309): "fit" walk. Every screen of ci/universe.json is opened (ci/screens.js openers) in short desktop windows and at three browser zoom levels.
//   Window rule: widths 960 / 1280 x heights 450 / 550: a screen breaks it when the page scrolls, a visible button is cut off by the window edge, or the main button is not fully in view.
//   Zoom rule: zoom 67% / 100% / 150% (the window shrinks / grows in CSS px like a real browser zoom): a screen breaks it when a visible button is under 44 px (#3300) or two buttons overlap.
// #3391: the rules are ENFORCED now (the report mode of #3389 is gone): every broken screen is a FAIL line that lists the screens.
//   Also here: a desktop start tap asks for full screen (a phone does not, a refusal is harmless), and leaving full screen never breaks a screen.
const W = require('./walk'), L = require('./lib'), S = require('../ci/screens');
const { chromium } = require('playwright');
const IDS = require('../ci/universe.json').screens;
const { WINDOWS, ZOOMS, ZOOM_BASE, MIN, MEASURE, windowRule, zoomRule } = require('./fitrules');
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
  // #5271 a desktop browser zoomed out (Ctrl -): the game scales itself back up. A zoomed browser shows the page base/z CSS px while outerWidth stays base,
  // so the test sets exactly that. The SAME elements are measured at 100% and zoomed: physical size = layout size x the CSS zoom on it x z.
  const zoomCtx = async (vp, o = {}) => { const ctx = await b.newContext({ viewport: { width: vp[0], height: vp[1] }, serviceWorkers: 'block', ...o });
    await ctx.addInitScript(() => { try { localStorage.clear(); } catch (e) {} window.__fast = true; window.__noFamily = true;
      Object.defineProperty(window, 'outerWidth', { configurable: true, get: () => window.__ow || innerWidth }); });
    const p = await ctx.newPage(); p.errs = []; p.on('pageerror', e => p.errs.push(e.message)); p.on('dialog', d => d.dismiss());
    await p.goto(L.URL); await L.noCoach(p);
    await p.evaluate(() => { const O = window.OREN; O.save.story.intro = 1; window.TAL.S().prof = { an: 'cat', col: '#3a8fc4', love: 'art' }; O.showMap(); }); await L.sleep(200);
    return { ctx, p }; };
  const setZoom = async (p, base, z) => { await p.evaluate(ow => { window.__ow = ow; }, base[0]);
    await p.setViewportSize({ width: Math.round(base[0] / z), height: Math.round(base[1] / z) }); await L.sleep(300); };
  const BASE = [1366, 768];
  const CSS = () => [...document.styleSheets].map(s => { try { return [...s.cssRules].map(r => r.cssText).join(''); } catch (e) { return ''; } }).join('');
  const SIZES = z => { if (!window.__m) window.__m = [...document.querySelectorAll('#screens > .screen:not([hidden]) *, #hud *')].filter(e => e.offsetWidth && (e.matches('button,[role=button]') || [...e.childNodes].some(n => n.nodeType === 3 && n.textContent.trim())));
    return window.__m.filter(e => e.isConnected && e.offsetWidth).map(e => { const k = e.currentCSSZoom * z; return { i: window.__m.indexOf(e), id: (e.id || e.getAttribute('class') || e.tagName).split(' ')[0], btn: e.matches('button,[role=button]'), w: e.offsetWidth * k, h: e.offsetHeight * k, f: parseFloat(getComputedStyle(e).fontSize) * k }; }); };
  for (const z of [0.67, 0.8, 0.9]) {
    const { ctx, p } = await zoomCtx(BASE);
    let base;
    const css0 = await p.evaluate(CSS);
    const w = await W.walkScreens(IDS, async id => { await setZoom(p, BASE, 1); const f = S.SCREENS_OPEN[id]; if (!f) throw new Error('no way to open it'); await f(p); await L.sleep(300);
      await p.evaluate(() => { window.__m = null; }); base = await p.evaluate(SIZES, 1); await setZoom(p, BASE, z); },
      async () => { const now = new Map((await p.evaluate(SIZES, z)).map(x => [x.i, x])), off = (a, c) => Math.abs(a - c) > Math.max(2, c * 0.03);
        const bad = base.filter(x => { const y = now.get(x.i); return y && (off(y.f, x.f) || (x.btn && (off(y.w, x.w) || off(y.h, x.h)))); })
          .map(x => { const y = now.get(x.i); return x.id + ' ' + [x.w, x.h, x.f].map(Math.round) + ' -> ' + [y.w, y.h, y.f].map(Math.round); });
        if (!base.length || now.size < base.length / 2) return 'nothing measured';
        return bad.length ? bad.slice(0, 3).join(' | ') : true; });
    res.push(W.walkLine('fit desktop zoomed to ' + Math.round(z * 100) + '% draws the 100% sizes', w));
    // overlays placed from element rects land on their target under the scale too
    await setZoom(p, BASE, z); await p.evaluate(() => { window.OREN.showMap(); }); await L.sleep(200);
    const c = await p.evaluate(async () => { const t = document.querySelector('#sHome .door, #sHome .bigbtn'); window.TAL.S().coach = {}; window.TAL.coach(t, 'x', 'z5271', 9); await new Promise(r => setTimeout(r, 450));
      const a = t.getBoundingClientRect(), h = document.querySelector('.chand'); if (!h) return null; const r = h.getBoundingClientRect(); return { dx: r.left - a.left - a.width / 2, dy: r.top - a.bottom, up: h.classList.contains('up'), k: h.currentCSSZoom }; });
    ok('zoom ' + Math.round(z * 100) + '%: the pointing hand stays on its button', !!c && Math.abs(c.dx / c.k + 22) < 6 && (c.up || Math.abs(c.dy / c.k + 8) < 14), JSON.stringify(c));
    // #5307 the other overlays placed from element rects: the tour spotlight, the flying gems, the trio bubble's tail (layout px = rect / the CSS zoom on it)
    const sp = await p.evaluate(async () => { document.querySelectorAll('.coach').forEach(e => e.remove()); window.TAL.S().coach = { tour: 1 }; window.TAL.tour(); await new Promise(r => setTimeout(r, 700));
      const t = document.querySelector('#sHome .hpair'), s = document.querySelector('.tour .tspot'); if (!t || !s) return null; const a = t.getBoundingClientRect(), r = s.getBoundingClientRect(), k = s.currentCSSZoom;
      const out = { dx: (r.left - a.left) / k, dy: (r.top - a.top) / k, dw: (r.width - a.width) / k, dh: (r.height - a.height) / k }; document.querySelector('.tour')._end(); return out; });
    ok('zoom ' + Math.round(z * 100) + '%: the tour spotlight frames its target', !!sp && Math.abs(sp.dx + 8) < 4 && Math.abs(sp.dy + 8) < 4 && Math.abs(sp.dw - 16) < 5 && Math.abs(sp.dh - 16) < 5, JSON.stringify(sp));
    const gm = await p.evaluate(async () => { window.__fast = false; const from = document.querySelector('#sHome .door, #sHome .bigbtn'), app = document.querySelector('#app');
      window.OREN.addGems(1, from); const g = document.querySelector('.gemfly'); if (!g) return null; const k = g.currentCSSZoom, a = app.getBoundingClientRect(), s = from.getBoundingClientRect(), t = document.querySelector('#gemc').getBoundingClientRect();
      const left = parseFloat(g.style.left), top = parseFloat(g.style.top), from_ = [left - ((s.left + s.width / 2 - a.left) / k - 13), top - ((s.top + s.height / 2 - a.top) / k - 13)];
      await new Promise(r => setTimeout(r, 150)); const m = /translate\((-?[\d.]+)px,\s*(-?[\d.]+)px\)/.exec(g.style.transform); window.__fast = true;
      return { from: from_, to: m && [left + +m[1] - (t.left - a.left) / k, top + +m[2] - (t.top - a.top) / k] }; });
    ok('zoom ' + Math.round(z * 100) + '%: a gem flies from its button to the gem counter', !!gm && !!gm.to && Math.abs(gm.from[0]) <= 21 && Math.abs(gm.from[1]) < 2 && Math.abs(gm.to[0]) <= 45 && Math.abs(gm.to[1]) <= 30, JSON.stringify(gm));
    const tt = await p.evaluate(async () => { window.__trioAuto = 60000; window.__fast = false; const O = window.OREN; O.hush(); O.showMap(); delete window.TAL.S().set.noTrio; O.save.trio = { met: 1, due: 0 };
      if (window.TRIO.visit(() => {}) !== true) return 'no visit';
      for (let i = 0; i < 300 && !document.querySelector('.trio.ask'); i++) await new Promise(r => setTimeout(r, 50));
      await new Promise(r => setTimeout(r, 500)); const b = document.querySelector('.trio .tbub'); if (!b || b.hidden) return 'no bubble';
      const e = document.querySelector('.trio .tch.' + ['g', 'b', 'r'].find(c => b.classList.contains(c))), br = b.getBoundingClientRect(), er = e.getBoundingClientRect(), k = b.currentCSSZoom;
      const want = Math.max(18, Math.min(br.width / k - 18, (er.left + er.width / 2 - br.left) / k)), got = parseFloat(b.style.getPropertyValue('--tx')); window.TRIO.skip(); window.__fast = true; return { got, want, w: br.width / k }; });
    ok('zoom ' + Math.round(z * 100) + '%: the trio bubble\'s tail points at who speaks', !!tt && Math.abs(tt.got - tt.want) < 6, JSON.stringify(tt));
    ok('zoom ' + Math.round(z * 100) + '%: no script error', p.errs.length === 0, p.errs.join('|'));
    const app = await p.evaluate(() => { const r = document.querySelector('#app').getBoundingClientRect(); return { w: r.width - innerWidth, h: r.height - innerHeight }; });
    ok('zoom ' + Math.round(z * 100) + '%: the game still fills the window exactly', Math.abs(app.w) < 2 && Math.abs(app.h) < 2, JSON.stringify(app));
    await setZoom(p, BASE, 1);
    ok('back to 100% after ' + Math.round(z * 100) + '% leaves the game as designed', await p.evaluate(() => !document.documentElement.style.zoom) && await p.evaluate(CSS) === css0);
    await ctx.close();
  }
  // nothing changes at 100% and above, with Windows display scaling, and on phones and tablets
  for (const [name, vp, o, ow] of [['100%', BASE, {}, 1366], ['a windowed browser at 100% (window borders)', [1350, 700], {}, 1366], ['zoomed in 125%', [1093, 614], {}, 1366], ['zoomed in 150%', [911, 512], {}, 1366],
    ['Windows display scaling 125%', [1093, 614], { deviceScaleFactor: 1.25 }, 1093], ['Windows display scaling 150%', [911, 512], { deviceScaleFactor: 1.5 }, 911],
    ['a phone', [980, 1700], { isMobile: true, hasTouch: true }, 390], ['a tablet', [1180, 820], { isMobile: true, hasTouch: true }, 820], ['a minimized window', BASE, {}, 160]]) {
    const { ctx, p } = await zoomCtx(vp, o); await p.evaluate(ow => { window.__ow = ow; dispatchEvent(new Event('resize')); }, ow); await L.sleep(200);
    const r = await p.evaluate(() => document.documentElement.style.zoom);
    ok('no scaling: ' + name, r === '', r); await ctx.close(); }
  await b.close();
  L.finish('fit', res);
})();
