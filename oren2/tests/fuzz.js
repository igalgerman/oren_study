// #3601: random-tap fuzz runner for the kid's game. Seed in, random taps / swipes / keys / rotation out; the same seed sends the same actions.
// It fails (and prints the seed to replay) on: an uncaught page error, a console error, a page crash, or a screen that does not change for
// --stuck seconds while taps keep coming. Output holds only the seed, step numbers and element tags/ids (never texts, never answers): no kid data.
// Module: run(opts) -> { ok, seed, steps, failures[] }.   CLI: node tests/fuzz.js --seed 7 --steps 400 [--seconds 120] [--variant phone|desktop] [--stuck 20] [--url file://...]
// Replay: see tests/FUZZ.md (the failure prints the full replay line). Never on the owner's PC (#284): tests/lib.js refuses there.
const L = require('./lib');
const { chromium } = require('playwright');

// mulberry32: tiny seeded generator; the action choices AND the page's own Math.random come from it
function rng(seed) { let a = seed >>> 0; return () => { a = (a + 0x6D2B79F5) >>> 0; let t = a; t = Math.imul(t ^ (t >>> 15), t | 1); t ^= t + Math.imul(t ^ (t >>> 7), t | 61); return ((t ^ (t >>> 14)) >>> 0) / 4294967296; }; }

const KEYS = ['Enter', 'Space', 'Escape', 'ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown', 'Tab', 'Backspace', '0', '1', '2', '3', '5', '7', '9', 'a', 'b', 'x', 'א', 'ב', 'ש'];
const SIZES = { desktop: [{ width: 1366, height: 768 }, { width: 768, height: 1024 }], phone: [{ width: 390, height: 844 }, { width: 844, height: 390 }] };

// what the kid could tap now: visible, on-screen buttons / inputs / elements with a click handler look (cursor:pointer), in DOM order (stable for a seed)
const TARGETS = () => {
  const out = [], vw = innerWidth, vh = innerHeight;
  for (const e of document.querySelectorAll('button,[role=button],input,textarea,select,[onclick],.btn,.bigbtn,.chb,.tile,.door,.opt,[class*=card],[class*=btn]')) {
    const r = e.getBoundingClientRect(); if (r.width < 4 || r.height < 4) continue;
    const x = Math.round(Math.min(Math.max(r.x + r.width / 2, 1), vw - 2)), y = Math.round(Math.min(Math.max(r.y + r.height / 2, 1), vh - 2));
    if (r.right < 0 || r.bottom < 0 || r.x > vw || r.y > vh) continue;
    const t = document.elementFromPoint(x, y); if (!t || !(t === e || e.contains(t) || t.contains(e))) continue;   // covered by something else
    out.push([x, y, e.tagName.toLowerCase() + (e.id ? '#' + e.id : '')]);
  }
  return out;
};
// what the screen looks like: the visible screen's id + its shown text (an animation or a clock that changes it counts as "changed")
const SIGNATURE = () => { const vis = [...document.querySelectorAll('.screen:not([hidden])')].map(s => s.id).join(','), dlg = [...document.querySelectorAll('#ov:not([hidden]),#dlg:not([hidden])')].map(s => s.id).join(',');
  let h = 0; const txt = document.body.innerText; for (let i = 0; i < txt.length; i++) h = (h * 31 + txt.charCodeAt(i)) | 0;
  return vis + '|' + dlg + '|' + txt.length + '|' + h + '|' + document.querySelectorAll('*').length; };

async function run(o = {}) {
  const seed = o.seed == null ? 1 : o.seed >>> 0, steps = o.steps || 300, maxMs = (o.seconds || 150) * 1000, stuckMs = (o.stuck || 20) * 1000;
  const variant = o.variant || 'desktop', url = o.url || L.URL, R = rng(seed), failures = [], log = o.log || (() => {});
  let lastFail = 0;     // the step of the last failure: the replay --steps must reach it (a break leaves the loop counter one short)
  const fail = (step, why) => { why = String(why).replace(/[^\x00-\x7f]/g, '?'); lastFail = step; if (failures.length < 20) { failures.push('step ' + step + ': ' + why); log('FUZZ FAIL seed=' + seed + ' step ' + step + ': ' + why); } };
  const b = await chromium.launch();
  const phone = variant === 'phone', ctx = await b.newContext(phone ? { viewport: SIZES.phone[0], isMobile: true, hasTouch: true } : { viewport: SIZES.desktop[0] });
  await L.fixedClock(ctx);
  await ctx.addInitScript(s => { try { localStorage.clear(); } catch (e) {} window.__noFamily = true;
    let a = s >>> 0; Math.random = () => { a = (a + 0x6D2B79F5) >>> 0; let t = a; t = Math.imul(t ^ (t >>> 15), t | 1); t ^= t + Math.imul(t ^ (t >>> 7), t | 61); return ((t ^ (t >>> 14)) >>> 0) / 4294967296; }; }, seed ^ 0x9e3779b9);
  await ctx.route(u => !/^(file|data|blob|about):/.test(u.toString()), r => r.abort());          // nothing leaves the test: no network, no play log
  const page = await ctx.newPage(); let step = 0, cdp = null;
  const tap = (x, y) => phone ? page.touchscreen.tap(x, y) : page.mouse.click(x, y);      // phone: real touch events (the game's touchstart handlers)
  page.on('pageerror', e => fail(step, 'uncaught error: ' + String(e && e.message || e).split('\n')[0].slice(0, 160)));
  page.on('console', m => { if (m.type() === 'error' && !/Failed to load resource|net::ERR_/.test(m.text())) fail(step, 'console error: ' + m.text().split('\n')[0].slice(0, 160)); });
  page.on('crash', () => fail(step, 'the page crashed'));
  page.on('dialog', d => (R() < .5 ? d.accept() : d.dismiss()).catch(() => {}));
  await page.goto(url); await L.sleep(1500);
  let sig = null, since = Date.now(), tapsSince = 0, stuckReported = false, rot = 0; const t0 = Date.now(), counts = {}, seen = new Set();
  for (step = 1; step <= steps && Date.now() - t0 < maxMs && !failures.length; step++) {
    if (page.isClosed()) { fail(step, 'the page is gone'); break; }
    try {
      const r = R(), kind = r < .55 ? 'tap' : r < .7 ? 'randomtap' : r < .8 ? 'swipe' : r < .92 ? 'key' : r < .97 ? 'rotate' : 'wait'; counts[kind] = (counts[kind] || 0) + 1;
      if (kind === 'tap' || kind === 'randomtap') {
        const vp = page.viewportSize(), ts = kind === 'tap' ? await page.evaluate(TARGETS) : [];
        if (ts.length) { const t = ts[Math.floor(R() * ts.length)]; await tap(t[0], t[1]); log('step ' + step + ' tap ' + t[2]); }
        else { const x = Math.floor(R() * vp.width), y = Math.floor(R() * vp.height); await tap(x, y); log('step ' + step + ' tap at ' + x + ',' + y); }
        tapsSince++;
      } else if (kind === 'swipe') {
        const vp = page.viewportSize(), x1 = Math.floor(R() * vp.width), y1 = Math.floor(R() * vp.height), x2 = Math.floor(R() * vp.width), y2 = Math.floor(R() * vp.height);
        if (phone) { cdp = cdp || await ctx.newCDPSession(page); const send = (type, x, y) => cdp.send('Input.dispatchTouchEvent', { type, touchPoints: type === 'touchEnd' ? [] : [{ x, y }] });
          await send('touchStart', x1, y1); await send('touchMove', (x1 + x2) / 2, (y1 + y2) / 2); await send('touchMove', x2, y2); await send('touchEnd', x2, y2); }
        else { await page.mouse.move(x1, y1); await page.mouse.down(); await page.mouse.move((x1 + x2) / 2, (y1 + y2) / 2, { steps: 3 }); await page.mouse.move(x2, y2, { steps: 3 }); await page.mouse.up(); }
        log('step ' + step + ' swipe'); tapsSince++;
      } else if (kind === 'key') { const k = KEYS[Math.floor(R() * KEYS.length)]; if (/^[\x00-\x7f]/.test(k) || k.length > 1) await page.keyboard.press(k); else await page.keyboard.insertText(k); log('step ' + step + ' key ' + (k.charCodeAt(0) < 128 ? k : 'U+' + k.charCodeAt(0).toString(16))); tapsSince++; }
      else if (kind === 'rotate') { rot++; const s = SIZES[variant][rot % 2]; await page.setViewportSize(s).catch(() => log('step ' + step + ' rotate refused (fullscreen)')); log('step ' + step + ' rotate ' + s.width + 'x' + s.height); tapsSince++; }
      else await L.sleep(100 + Math.floor(R() * 400));
      if (o.each) await o.each(page, step);
      await L.sleep(40);
      const now = await page.evaluate(SIGNATURE);
      seen.add(now.split('|')[0]); if (now !== sig) { sig = now; since = Date.now(); tapsSince = 0; stuckReported = false; }
      else if (!stuckReported && tapsSince >= (o.stuckTaps || 25) && Date.now() - since >= stuckMs) { stuckReported = true; fail(step, 'the screen did not change for ' + Math.round((Date.now() - since) / 1000) + ' s and ' + tapsSince + ' actions'); }
    } catch (e) { if (/closed|crash|Target/i.test(String(e && e.message))) fail(step, 'the page is gone'); else fail(step, 'runner error: ' + String(e && e.message).split('\n')[0].slice(0, 160)); break; }
  }
  await L.sleep(300);
  const done = failures.length ? lastFail : Math.min(step - 1, steps); await b.close().catch(() => {});
  return { ok: !failures.length, seed, steps: done, failures, counts, screens: [...seen] };
}

module.exports = { run, rng };

if (require.main === module) {
  const a = process.argv.slice(2), arg = (n, d) => { const i = a.indexOf('--' + n); return i >= 0 ? a[i + 1] : d; };
  const seed = +arg('seed', process.env.FUZZ_SEED || 1), variant = arg('variant', 'desktop'), stuck = +arg('stuck', 20);
  run({ seed, steps: +arg('steps', process.env.FUZZ_STEPS || 300), seconds: +arg('seconds', process.env.FUZZ_SECONDS || 150), variant, stuck, url: arg('url', undefined), log: process.env.FUZZ_VERBOSE ? console.log : undefined })
    .then(r => { console.log((r.ok ? 'FUZZ OK' : 'FUZZ FAIL') + ' seed=' + r.seed + ' steps=' + r.steps + ' ' + JSON.stringify(r.counts) + ' screens=' + r.screens.join('/')); r.failures.forEach(f => console.log('  ' + f));
      if (!r.ok) console.log('replay: node oren2/tests/fuzz.js --seed ' + r.seed + ' --steps ' + r.steps + ' --seconds 100000 --variant ' + variant + ' --stuck ' + stuck + (arg('url') ? ' --url ' + arg('url') : '')); process.exit(r.ok ? 0 : 1); })
    .catch(e => { console.error(e); process.exit(2); });
}
