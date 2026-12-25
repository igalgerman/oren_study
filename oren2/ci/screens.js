// #1226 G8 (docs/design/1069-game-health.md 5.1 S5, C3): the synthetic walk of EVERY screen on a live URL.
// Every screen id of ci/universe.json is opened in a real browser (throwaway family, as ci/tour.js), at phone 390x844 and desktop 1366x768. A screen passes when
//   it opens (visible, the others hidden), it shows its main control, it throws no script error, and its back control works (the #745 rule; the start and home screens need none).
// A failing screen is walked once more; it fails only when it fails twice (a network blip is not a broken screen).
// Usage: node ci/screens.js [url]    (default https://oren-game.pages.dev)
// Prints `PASS|FAIL every screen opens <viewport> (N screens) — ...` (walk.js walkLine), then `SCREENS: PASS` or `SCREENS: FAIL id,id` (ids only, no spaces: the deploy status text), exit 1 on a fail.
// When the page did not load or the walk crashed it prints `SCREENS: ERROR` (no verdict, grey): an unreachable site is S1's job, never a list of broken screens.
// Never touches the real family: every /api/save/<id> goes to a throwaway id (marked smoke, deleted at the end); event logs and diagnostics are answered locally.
// Exports (for tests/walk.test.js): walkOnce, walkTwice, SCREENS_OPEN (the opener of each screen id), mainControl, backControl.
const path = require('path'), crypto = require('crypto');
const W = require('../tests/walk');
const sleep = ms => new Promise(r => setTimeout(r, ms));
const until = (p, f, arg, ms = 8000) => p.waitForFunction(f, arg, { timeout: ms, polling: 100 }).then(() => true, () => false);
const VPS = { desktop: { viewport: { width: 1366, height: 768 } }, phone: { viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true } };

/* how each screen id is brought up (a function in the page; it may return a promise). A screen id with no entry here is opened by name: that is itself a failure, so a new screen
   in universe.json that nobody added here shows up as `no way to open it` instead of passing silently. */
const SCREENS_OPEN = {
  sStart: p => p.evaluate(() => { document.querySelector('#ov').hidden = true; window.OREN.setScreen('sStart', 'meadow', null); }),
  sHome: p => p.evaluate(() => { document.querySelector('#ov').hidden = true; window.OREN.showMap(); }),
  sWorld: p => p.evaluate(() => { document.querySelector('#ov').hidden = true; const O = window.OREN, w = O.WORLDS[0]; O.save.story[w.id + '-in'] = 1; O.showWorld(w); }),
  sLearn: p => p.evaluate(() => { const O = window.OREN; document.querySelector('#ov').hidden = true; delete O.save.seen; O.save.seen = {};
    const lv = O.ALLLV.find(l => l.type === 'learn' && (l.u.table || l.u.div || l.u.lesson)); if (!lv) throw new Error('no lesson level'); O.startLevel(lv); }),
  sPlay: p => p.evaluate(() => { const O = window.OREN; document.querySelector('#ov').hidden = true; const lv = O.ALLLV.find(l => l.type !== 'learn') || O.ALLLV[0]; O.startLevel(lv); }),
  sKing: p => p.evaluate(() => { document.querySelector('#ov').hidden = true; window.OREN.kingdom(); }),
  sStudio: p => p.evaluate(() => { document.querySelector('#ov').hidden = true; window.OREN.studio(false, window.OREN.showMap); }),
  sTal: p => p.evaluate(() => { document.querySelector('#ov').hidden = true; window.TAL.openHub(); }),
  /* the world screen's own tool buttons open these three (the same way a child gets there) */
  sTeach: p => openTool(p, 'sTeach', /הַמּוֹרֶה/),
  sTable: p => openTool(p, 'sTable', /לוּחַ הַכֶּפֶל/),
  sFinal: p => openTool(p, 'sFinal', /הַתְּעוּדָה/, o => { o.save.s['fin-boss'] = Math.max(1, o.save.s['fin-boss'] | 0); }),
  /* the parent panel: the password form of a throwaway family (no password yet: it creates one), then the panel */
  sPar: async p => { await p.evaluate(() => { document.querySelector('#ov').hidden = true; window.OREN.showMap(); window.TAL.parentPanel('day'); });
    if (!await until(p, () => !document.querySelector('#sPar').hidden, null, 1500)) {
      await p.fill('#pw1', 'abcd'); if (await p.locator('#pw2').count()) await p.fill('#pw2', 'abcd'); await p.keyboard.press('Enter');
      await p.locator('#ov .pchoice .ucard.par').click({ timeout: 3000 }).catch(() => {});   // "parent panel / together time" choice
      if (!await until(p, () => !document.querySelector('#sPar').hidden, null, 8000)) throw new Error('the parent panel did not open'); } },
};
async function openTool(p, id, label, pre) {
  await p.evaluate(pre ? `(${pre.toString()})(window.OREN)` : '0');
  await p.evaluate(() => { const O = window.OREN, w = O.WORLDS[0]; document.querySelector('#ov').hidden = true; O.save.story[w.id + '-in'] = 1; O.showWorld(w); });   // the world's first-visit story is marked seen: the screen itself comes up
  const hit = await p.evaluate(src => { const re = new RegExp(src); const b = [...document.querySelectorAll('#sWorld button, #sWorld .tool')].find(e => re.test(e.textContent) && e.offsetParent); if (b) b.click(); return !!b; }, label.source);
  if (!hit) throw new Error('its button is not on the world screen');
}

/* the page is on screen `id`: it is the only visible screen */
const isOpen = (p, id) => p.evaluate(id => { const v = [...document.querySelectorAll('#screens > .screen')].filter(e => !e.hidden && getComputedStyle(e).display !== 'none').map(e => e.id); return v.length === 1 && v[0] === id; }, id);
/* a visible control a child can press, inside the screen (the certificate has none: its main thing is the certificate itself) */
const MAIN_EXTRA = { sFinal: ' .final' };
const mainControl = (p, id) => p.evaluate(([id, extra]) => [...document.querySelectorAll((extra ? '#' + id + extra + ',' : '') + '#' + id + ' button, #' + id + ' .bigbtn, #' + id + ' .ucard, #' + id + ' .chb, #' + id + ' .lvl, #' + id + ' .tool, #' + id + ' [onclick], #' + id + ' [role=button]')]
  .some(e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0 && getComputedStyle(e).visibility !== 'hidden'; }), [id, MAIN_EXTRA[id] || '']);
/* the hud back or home control is visible and is what a tap on its middle would hit (as tests/walk.test.js) */
const backControl = p => p.evaluate(() => ['btnBack', 'btnHome'].some(i => { const e = document.getElementById(i); if (!e || e.hidden || getComputedStyle(e).visibility === 'hidden') return false;
  const r = e.getBoundingClientRect(); if (!r.width) return false; const t = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2); return !!t && (t === e || e.contains(t)); }));
const NO_BACK = new Set(['sStart', 'sHome']);   // the start screen has no hud, the home is where back goes to

/* one walk over `ids` on a page. open(id) / rule(id) can be replaced (a seeded broken screen in a test). -> { total, broken: ['id: reason'] } */
async function walkOnce(p, ids, o = {}) {
  const open = o.open || (async id => { const f = (o.openers || SCREENS_OPEN)[id]; if (!f) throw new Error('no way to open it'); await f(p); await sleep(o.settle == null ? 250 : o.settle); });
  const errs0 = () => (p.errs || []).length; let before = 0;
  const rule = o.rule || (async id => {
    if (!await isOpen(p, id)) return 'did not open';
    if (!await mainControl(p, id)) return 'no main control';
    if (errs0() > before) return 'script error: ' + p.errs[p.errs.length - 1].slice(0, 80);
    if (!NO_BACK.has(id) && id !== 'sPar' && !await backControl(p)) return 'back control missing';
    return true; });
  return W.walkScreens(ids, async id => { before = errs0(); await open(id); }, rule);
}
/* a failing screen is walked once more; it counts only when it fails twice */
async function walkTwice(p, ids, o = {}) {
  const first = await walkOnce(p, ids, o);
  if (!first.broken.length) return first;
  const idOf = s => s.split(':')[0], retry = first.broken.map(idOf);
  const second = await walkOnce(p, retry, o);
  return { total: ids.length, broken: second.broken };
}

/* a page on a throwaway family id, on the kid's map (as tour.js) */
async function openPage(b, base, vp, tid, family) {
  const ctx = await b.newContext({ ...VPS[vp], serviceWorkers: 'block' });
  await ctx.route('**/api/**', r => { const q = r.request(), u = q.url();
    if (/\/api\/(log|diag|tts\/stats)/.test(u)) return r.fulfill({ status: 200, contentType: 'application/json', body: '{"ok":true}' });
    const m = /\/api\/save\/([a-f0-9]{32})/.exec(u); if (!m) return r.continue(/\/api\/tts/.test(u) ? { headers: { ...q.headers(), 'x-walk': '1' } } : {});   // #5789 a walk adds no voice clip
    if (m[1] !== family && m[1] !== tid) return r.abort();   // never another family
    const o = { url: u.replace(family, tid) };
    if (q.method() === 'PUT') { try { const j = JSON.parse(q.postData()); j.smoke = 'screens'; o.postData = JSON.stringify(j); } catch (e) {} }
    return r.continue(o); });
  await ctx.addInitScript(() => { window.__fast = true; window.__famGap = 0; window.__pullGap = 500; window.__parPull = 1000; window.__pcGap = 1000; window.__moments = false; navigator.sendBeacon = () => false; });
  const p = await ctx.newPage(); p.setDefaultTimeout(8000); p.errs = []; p.on('pageerror', e => p.errs.push(String(e.message)));
  p.on('dialog', d => d.dismiss());
  await p.goto(base + '/?auto=1'); await p.waitForFunction(() => window.OREN && window.OREN.family && window.TAL && window.TAL.S, null, { timeout: 20000 });
  await p.evaluate(() => { window.TAL.S().coach = { home: 99, hub: 99, group: 99, map: 99, tour: 1, 'i-city': 1, 'i-map': 1, 'i-king': 1, 'i-arc': 1 }; window.TAL.S().set.noTrio = 1;
    const O = window.OREN, T = window.TAL; O.save.story.intro = 1; T.S().prof = { an: 'cat', col: '#3a8fc4', love: 'art' }; O.persist(); O.showMap(); });
  return p;
}

async function main(argv) {
  const base = (argv[2] || 'https://oren-game.pages.dev').replace(/\/+$/, '');
  try { require(path.join(__dirname, '../tests/mute.js')); } catch (e) {}
  const { chromium } = require('playwright');
  const FAMILY = 'a0a0a0a0a0a0a0a0a0a0a0a0a0a0a0a0', uni = require('./universe.json'), ids = uni.screens, tids = new Set(), failed = new Set(), lines = [];
  let noLoad = false;
  const b = await chromium.launch();
  try {
    for (const vp of Object.keys(VPS)) {
      const tid = crypto.randomBytes(16).toString('hex'); tids.add(tid);
      let w;
      try { const p = await openPage(b, base, vp, tid, FAMILY); w = await walkTwice(p, ids); await p.context().close(); }
      catch (e) { noLoad = true; console.log('ERROR every screen opens ' + vp + ': the page did not load (' + String(e.message || e).split('\n')[0].slice(0, 60) + ')'); continue; }
      w.broken.forEach(s => failed.add(s.split(':')[0]));
      lines.push(W.walkLine('every screen opens ' + vp, w)); console.log(lines[lines.length - 1]);
    }
  } finally {
    let gone = 0; try { const c = await b.newContext(), p = await c.newPage(); await p.goto(base + '/api/tts/status').catch(() => {});
      for (const t of tids) gone += await p.evaluate(t => fetch('/api/save/' + t, { method: 'DELETE' }).then(r => r.status === 200 || r.status === 404), t).catch(() => false); } catch (e) {}
    await b.close(); console.error('test saves deleted ' + gone + '/' + tids.size);
  }
  console.log(noLoad ? 'SCREENS: ERROR' : failed.size ? 'SCREENS: FAIL ' + [...failed].sort().join(',') : 'SCREENS: PASS');
  return noLoad || failed.size ? 1 : 0;
}
module.exports = { walkOnce, walkTwice, SCREENS_OPEN, mainControl, backControl, isOpen, openPage, VPS };
if (require.main === module) main(process.argv).then(c => process.exit(c), e => { console.log('the walk crashed: ' + String(e.message || e).split('\n')[0].slice(0, 80)); console.log('SCREENS: ERROR'); process.exit(1); });
