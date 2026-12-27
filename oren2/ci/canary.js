// Daily canary (#1083): walk every screen (tests/walk.js) of a live URL in the real Edge (channel msedge, desktop) and at a tablet viewport,
// and check that the voice clips really load and play. A clip that fails to load (HTTP error, empty or non-audio body) or to play is red.
// Usage: node oren2/ci/canary.js [url]     Prints `PASS|FAIL ...` lines, then `CANARY: PASS` or `CANARY: FAIL <list>`; exit 1 on a fail.
// Runs in CI / cloud only (daily workflow), never on the owner's PC. Never touches the real family save (all /api/save calls are answered locally);
// no play data is written anywhere: only screen ids and clip counts are printed (#786).
const path = require('path');
try { require(path.join(__dirname, '../tests/mute.js')); } catch (e) {}
const W = require('../tests/walk');
const { hush } = require('./hush');
const sleep = ms => new Promise(r => setTimeout(r, ms));
const EDGE_UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36 Edg/130.0.0.0';
const PROFILES = {
  edge: { viewport: { width: 1366, height: 768 }, userAgent: EDGE_UA },
  tablet: { viewport: { width: 800, height: 1280 }, isMobile: true, hasTouch: true, deviceScaleFactor: 2 },   // Galaxy Tab S4 size (portrait)
};
// Clip rule. loads: [{ text, status, type, bytes }] (one per /api/tts?t= response), plays: [{ text, ok: true | 'reason' }] (one per play() / media error).
// Returns the list of broken clips ('reason: clip number'); a walk where no clip was requested at all is broken too (the voice would be silent everywhere).
// #3805: HTTP 429 = the site's voice budget is used up (the game then plays the browser voice): the site is healthy, so a 429 clip (and the failed play of that same clip)
// is a note, not red. A missing clip (404, empty, not audio) and a walk with no clip playing at all stay red.
const clipLimited = loads => [...new Set(loads.filter(l => l.status === 429).map(l => l.text))];
function clipVerdict(loads, plays) {
  const bad = [], lim = new Set(loads.filter(l => l.status === 429 || l.was429).map(l => l.text)); loads = loads.filter(l => l.status !== 429);   // a clip that got 429 at first (even if a retry got it) was refused to the game's own player: its failed play is the browser-voice fallback
  const numbers = new Map();
  const tag = text => {
    if (!numbers.has(text)) numbers.set(text, numbers.size + 1);
    return 'clip ' + numbers.get(text);
  };
  loads.forEach(l => { if (l.status !== 200) bad.push('http ' + (Number.isInteger(l.status) ? l.status : hush(l.status)) + ': ' + tag(l.text)); else if (!/^audio\//.test(l.type || '')) bad.push('not audio (' + hush(l.type) + '): ' + tag(l.text)); else if (!(l.bytes > 0)) bad.push('empty: ' + tag(l.text)); });
  plays.forEach(p => { if (p.ok !== true && p.ok !== 'aborted' && !lim.has(p.text)) bad.push('play failed (' + hush(p.ok) + '): ' + tag(p.text)); });   // 'aborted' = the game stopped its own clip (screen moved on): normal
  if (!loads.length && !lim.size) bad.push('no clip requested in the whole walk');
  else if (!plays.some(p => p.ok === true)) bad.push('no clip played in the whole walk');
  return [...new Set(bad)];
}
// opts: { ids (default: every activity), setup(ctx) (extra routes, registered after ours), settle (ms per screen) }
async function runCanary(chromium, base, opts = {}) {
  const lines = [], fails = [];
  for (const name of opts.profiles || Object.keys(PROFILES)) {
    let b, prof = PROFILES[name];
    if (name === 'edge') {   // the real Edge browser (channel msedge); only the local self-test may fall back to the Edge user agent
      try { b = await chromium.launch({ channel: 'msedge' }); }
      catch (e) { if (opts.requireEdge) { fails.push('edge: msedge not installed'); continue; }
        lines.push('note edge: msedge not installed, UA only'); b = await chromium.launch(); }
    } else b = await chromium.launch();
    try {
      const ctx = await b.newContext({ ...prof, serviceWorkers: 'block' });
      await ctx.route('**/api/**', r => { const u = r.request().url();
        if (/\/api\/tts(\?|\/status)/.test(u)) return r.continue({ headers: { ...r.request().headers(), 'x-walk': '1' } });   // the clips themselves: the real thing; #5789 recorded ones only, a walk adds none (429 = a note)
        return r.fulfill({ status: /\/api\/save\//.test(u) && r.request().method() === 'GET' ? 404 : 200, contentType: 'application/json', body: '{"ok":true}' }); });
      if (opts.setup) await opts.setup(ctx);
      await ctx.addInitScript(() => {
        window.__fast = false; window.__famGap = 0; window.__moments = false; window.__cn = { plays: [] };
        const text = u => (new URLSearchParams(String(u).split('?')[1]).get('t') || String(u)).slice(0, 40);
        const P = HTMLMediaElement.prototype, pl = P.play;
        P.play = function () { const t = text(this.currentSrc || this.src || ''), rec = { text: t, ok: 'not played' }; window.__cn.plays.push(rec);
          this.addEventListener('playing', () => { rec.ok = true; }); this.addEventListener('error', () => { rec.ok = 'media error ' + (this.error && this.error.code); });
          let r; try { r = pl.apply(this, arguments); } catch (e) { rec.ok = 'play threw'; return Promise.reject(e); }
          return r && r.then ? r.catch(e => { if (rec.ok !== true) rec.ok = e && e.name === 'AbortError' ? 'aborted' : 'play refused ' + (e && e.name); throw e; }) : r; }; });
      const p = await ctx.newPage(); p.setDefaultTimeout(8000); const loads = [], errs = [];
      p.on('pageerror', e => errs.push(e.message));
      const pending = [], retryMs = opts.retryMs || [1500, 4000, 9000];
      p.on('response', r => { const u = r.url(); if (!/\/api\/tts\?t=/.test(u) || r.request().headers()['x-canary-retry']) return;
        pending.push((async () => {
          const rec = { text: (new URL(u).searchParams.get('t') || '').slice(0, 40), status: r.status(), type: r.headers()['content-type'] || '', bytes: 0 };
          try { rec.bytes = (await r.body()).length; } catch (e) {}
          // #3805: a 429 is asked again with growing waits (the budget may be a short burst limit); the clip counts as loaded if a retry gets it
          if (rec.status === 429) rec.was429 = true;
          for (let i = 0; rec.status === 429 && r.headers()['x-voice'] !== 'walk' && i < retryMs.length && !p.isClosed(); i++) { await sleep(retryMs[i]);
            try { const n = await p.evaluate(async u => { const x = await fetch(u, { headers: { 'x-canary-retry': '1' } }); return { status: x.status, type: x.headers.get('content-type') || '', bytes: (await x.arrayBuffer()).byteLength }; }, u); Object.assign(rec, n); } catch (e) { break; } }
          loads.push(rec); })()); });
      await p.goto(base + '/?auto=1'); await p.waitForFunction(() => window.OREN && window.TAL && window.TAL.S, null, { timeout: 20000 });
      await p.evaluate(() => { const O = window.OREN, T = window.TAL; T.S().coach = { home: 99, hub: 99, group: 99, map: 99, tour: 1, 'i-city': 1, 'i-map': 1, 'i-king': 1, 'i-arc': 1 };
        O.save.story.intro = 1; T.S().prof = { an: 'cat', col: '#3a8fc4', love: 'art' }; O.showMap(); });
      const ids = opts.ids || await p.evaluate(() => Object.keys(window.TAL.ACT));
      const w = await W.walkScreens(ids, async id => {
        try {
          await p.evaluate(() => { const o = document.querySelector('#ov'); if (o) o.hidden = true; window.TAL.openHub(); });
          await p.evaluate(id => { window.TAL.ACT[id].run(() => window.TAL.openHub()); }, id); await sleep(opts.settle || 700);
        } catch (e) { throw new Error(hush(e)); }
      }, async () => {
        try { return await p.evaluate(() => document.body && document.body.innerText.trim().length > 0) ? true : 'blank'; }
        catch (e) { return hush(e); }
      });
      lines.push(W.walkLine(name + ': every screen opens', w)); if (w.broken.length || !w.total) fails.push(name + ' walk: ' + w.broken.slice(0, 5).join(', '));
      for (let i = 0; i < 12 && await p.evaluate(() => window.__cn.plays.some(r => r.ok === 'not played')); i++) await sleep(250);   // slow clips: wait up to 3 s for pending plays
      await Promise.all(pending);
      const plays = await p.evaluate(() => window.__cn.plays), bad = clipVerdict(loads, plays);
      lines.push((bad.length ? 'FAIL ' : 'PASS ') + name + ': clips load and play (' + loads.length + ' loaded, ' + plays.length + ' play calls)' + (bad.length ? ' — ' + bad.slice(0, 5).join('; ') : ''));
      const limd = clipLimited(loads); if (limd.length) lines.push('note ' + name + ': ' + limd.length + ' clips rate-limited (HTTP 429, voice budget), not red');
      if (bad.length) fails.push(name + ' clips: ' + bad.slice(0, 3).join('; '));
      if (errs.length) lines.push('note ' + name + ': page errors ' + errs.length);
      await ctx.close();
    } finally { await b.close(); }
  }
  return { lines, fails };
}
module.exports = { clipVerdict, clipLimited, runCanary, PROFILES, EDGE_UA };
if (require.main === module) (async () => {
  const base = (process.argv[2] || 'https://oren-game.pages.dev').replace(/\/+$/, '');
  let r; try { r = await runCanary(require('playwright').chromium, base, { requireEdge: !!process.env.CI }); } catch (e) { r = { lines: [], fails: ['canary: ' + hush(e)] }; }
  r.lines.forEach(l => console.log(l));
  console.log(r.fails.length ? ('CANARY: FAIL ' + r.fails.join('; ')).slice(0, 399) : 'CANARY: PASS');
  process.exit(r.fails.length ? 1 : 0);
})();
