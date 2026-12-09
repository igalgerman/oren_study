// #2464 chess help teaches before it solves: every chess lesson with a help button has a 3-step ladder
// (1 what to look at, 2 the idea, 3 the exact move, last and once). Rule 745: ONE test walks all chess lessons (walk.js)
// and fails with the list of lessons that jump straight to the answer (a first tap that shows it, a miss that skips a step, a repeat).
// Usage: node tests/chess7.test.js [desktop|phone]
const { chromium } = require('playwright');
const L = require('./lib.js');
const W = require('./walk.js');
const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
(async () => {
  const br = await chromium.launch(); const ctx = await br.newContext(L.VIEWPORT);
  await ctx.addInitScript(() => { try { localStorage.clear(); } catch (e) {} window.__fast = true; window.__noFamily = true; });
  const p = await ctx.newPage(); const errs = []; p.on('pageerror', e => errs.push(e.message));
  await p.goto(L.URL); await L.noCoach(p);
  // record every spoken line and every event (ids only)
  await p.evaluate(() => { window.__said = []; window.__evs = []; const O = window.OREN, s0 = O.say, t0 = O.track;
    O.say = function (t) { window.__said.push(String(t)); return s0 && s0.apply(this, arguments); }; O.track = function (k, d) { if (k === 'chint') window.__evs.push(d); return t0 && t0.apply(this, arguments); }; });
  const ids = (await p.evaluate(() => Object.keys(window.TAL.ACT))).filter(x => /^chess-/.test(x));
  const open = async id => { await p.evaluate(id => { document.querySelector('#ov').hidden = true; window.TAL.ACT[id].run(() => {}); }, id); await L.sleep(60);
    for (let k = 0; k < 8; k++) { if (await p.evaluate(() => !!document.querySelector('#sTal .helpq'))) return;
      const c = await p.evaluate(() => { const vis = x => x.offsetParent && !x.disabled && !x.closest('.helpq'), one = [...document.querySelectorAll('#sTal .chs .chb')].filter(vis);
        const b = [...document.querySelectorAll('#sTal .bigbtn')].find(vis) || (one.length === 1 ? one[0] : null); if (b) { b.click(); return true; } return false; });
      if (!c) return; await L.sleep(80); } };
  let walked = 0;
  const w = await W.walkScreens(ids, async id => { await open(id); }, async id => {
    const has = await p.evaluate(() => !!document.querySelector('#sTal .helpq'));
    if (!has) return true;   // a lesson with no question and help button (a story, a game) has no ladder
    walked++;
    const r = await p.evaluate(async () => { const h = document.querySelector('#sTal .helpq')._help, out = { steps: [], said: 0, bad: [] };
      window.__said.length = 0; window.__evs.length = 0;
      const lit = () => !!document.querySelector('#sTal .chb.show, #sTal .cq.good, #sTal .hq-a');
      const tap = () => { h.tap(); out.steps.push(h.step); out.lit = (out.lit || []).concat(lit()); };
      tap(); tap(); tap(); tap(); tap();                         // five taps: only three steps exist
      out.noBoard = !document.querySelector('#sTal .czb'); out.look1 = (window.__said[0] || '');
      out.said = window.__said.length; out.dup = window.__said.length !== new Set(window.__said).size;
      out.ev = window.__evs.map(e => e.hk + e.n).join(','); out.evKeys = window.__evs.every(e => Object.keys(e).every(k => /^(hk|n|sec|po|md|ls)$/.test(k)));
      return out; });
    if (r.steps.join() !== '1,2,3,3,3') return 'help has ' + r.steps.join('/') + ' taps instead of 3 steps';
    if (r.lit[0] || r.lit[1]) return 'step 1 or 2 already shows the answer';
    if (!r.lit[2]) return 'step 3 does not show the move';
    if (r.dup || r.said > 3) return 'a step is spoken more than once (' + r.said + ' lines)';
    if (r.look1 && r.noBoard && /לוּחַ|הַלּוּחַ/.test(r.look1)) return 'step 1 talks about a board on a screen with no board';
    if (r.ev !== 'l1,i2,a3') return 'help steps recorded as ' + r.ev;
    if (!r.evKeys) return 'a help record holds more than ids';
    return true; });
  res.push(W.walkLine('#2464 every chess lesson: help goes look, idea, exact move (last, once); never straight to the answer', w));
  ok('some lessons really have the ladder (not an empty walk)', walked >= 10, 'walked ' + walked);

  // misses climb one rung each: none jumps from nothing to the answer
  const w2 = await W.walkScreens(ids, async id => { await open(id); }, async id => {
    if (!(await p.evaluate(() => !!document.querySelector('#sTal .helpq')))) return true;
    const steps = await p.evaluate(async () => { const h = document.querySelector('#sTal .helpq')._help, out = [];
      for (let k = 0; k < 8; k++) { const bs = [...document.querySelectorAll('#sTal .chs .chb')];
        if (h.wrong) h.wrong(); else { const x = bs.find((b, i) => i !== h.ans && !b.disabled && b.offsetParent); if (!x) break; x.click(); }
        out.push(h.step); await new Promise(r => setTimeout(r, 30)); }
      return out; });
    for (let i = 0; i < steps.length; i++) if (steps[i] - (i ? steps[i - 1] : 0) > 1) return 'misses show steps ' + steps.join('/') + ' (a step is skipped)';
    return true; });
  res.push(W.walkLine('#2464 every chess lesson: wrong tries climb the help one step at a time', w2));
  ok('no JS errors', errs.length === 0, errs.slice(0, 5).join(' | '));
  await br.close(); L.finish('chess7', res);
})();
