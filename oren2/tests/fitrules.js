// #3389 / #3395: the fit rules, shared by tests/fit.test.js (every screen of ci/universe.json) and the suites of new games that walk their own screens in the same windows and zoom levels.
//   Window rule: widths 960 / 1280 x heights 450 / 550: a screen breaks it when the page scrolls, a visible button is cut off by the window edge, or the main button is not fully in view.
//   Zoom rule: zoom 67% / 100% / 150% (the window shrinks / grows in CSS px like a real browser zoom): a screen breaks it when a visible button is under 44 px (#3300) or two buttons overlap.
// MEASURE runs inside the page (page.evaluate(MEASURE)); windowRule / zoomRule take its result and return true or the reasons.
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
module.exports = { WINDOWS, ZOOMS, ZOOM_BASE, MIN, MEASURE, windowRule, zoomRule };
