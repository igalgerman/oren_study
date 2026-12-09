// #3187: typing ladder: keys -> words -> sentences; a step is passed on accuracy only, speed is never a requirement nor shown.
// Synthetic fixtures only: accurate slow typing passes; fast inaccurate typing does not. A wrong key = gentle retry (same key stays).
const L = require('./lib');
const { chromium } = require('playwright'); const sleep = ms => new Promise(r => setTimeout(r, ms));
const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
(async () => {
  const b = await chromium.launch(); const ctx = await b.newContext(L.VIEWPORT);
  await ctx.addInitScript(() => { try { localStorage.clear(); } catch (e) {} window.__fast = true; window.__noFamily = true; });
  const p = await ctx.newPage(); const errs = []; p.on('pageerror', e => errs.push(e.message));
  await p.goto(L.URL); await L.noCoach(p);
  await p.evaluate(() => { const O = window.OREN; O.save.story.intro = 1; window.TAL.S().prof = { an: 'cat', col: '#3a8fc4', love: 'art' }; O.save.set = Object.assign(O.save.set || {}, { brk: 0, hide: {} }); });
  const kinds = await p.evaluate(() => window.TAL.TYPE.COURSE.map(l => l.k));
  const firstWords = kinds.indexOf('words'), lastBlocks = kinds.lastIndexOf('blocks');
  ok('ladder order: keys first, then letters, then words/sentences', kinds[0] === 'keys' && lastBlocks < firstWords && kinds.slice(firstWords).every(k => k === 'words'), kinds.join(','));
  const key = c => p.evaluate(c => document.dispatchEvent(new KeyboardEvent('keydown', { key: c, code: c.length > 1 || c === ' ' ? ({ ' ': 'Space', Enter: 'Enter', Backspace: 'Backspace' })[c] : '', bubbles: true, cancelable: true })), c);
  /* play a words level (the first one, "words") with a synthetic clock: gapMs per key, `wrong` wrong keys at the start */
  const play = async (gapMs, wrong) => {
    await p.evaluate(() => { const T = window.TAL; T.S().typ.c = {}; document.querySelector('#ov').hidden = true; window.__fakeNow = 0; if (!window.__dn) { window.__dn = Date.now; } Date.now = () => window.__dn() + window.__fakeNow; });
    const n = await p.evaluate(() => window.TAL.TYPE.COURSE.findIndex(l => l.k === 'words'));
    await p.evaluate(n => { window.TAL.ACT['type-lessons'].run(window.OREN.showMap); }, n);
    await sleep(100); await p.evaluate(n => { const T = window.TAL; for (let k = 0; k < n; k++) T.S().typ.c[k] = 2; }, n);
    await p.evaluate(() => window.TAL.ACT['type-lessons'].run(window.OREN.showMap)); await sleep(100);
    await p.locator('#sTal .lvgo').click(); await sleep(200);
    const lvl = await p.evaluate(() => window.__type.level); const seqLen = await p.evaluate(() => window.__type.seq.length);
    for (let w = 0; w < wrong; w++) { const cur = await p.evaluate(() => window.__type.cur); await key(cur === 'ש' ? 'ד' : 'ש'); await p.evaluate(g => { window.__fakeNow += g; }, gapMs); }
    const iAfterWrong = await p.evaluate(() => window.__type.i);
    for (let k = 0; k < seqLen; k++) { const c = await p.evaluate(() => window.__type.cur); await key(c); await p.evaluate(g => { window.__fakeNow += g; }, gapMs); }
    await sleep(200);
    return p.evaluate(({ lvl, iAfterWrong }) => ({ lvl, iAfterWrong, c: window.TAL.S().typ.c[lvl] | 0, txt: document.querySelector('#ov') ? document.querySelector('#ov').innerText : '', body: document.body.innerText }), { lvl, iAfterWrong });
  };
  const slow = await play(4000, 0);
  ok('accurate but very slow typing passes (2+ stars)', slow.c >= 2, 'c=' + slow.c);
  const m = slow.body.match(/.{0,20}(בְּדַקָּה|בדקה|WPM).{0,10}/i); ok('no speed score shown (no words per minute)', !m, m ? m[0] : '');
  const fast = await play(30, 12);
  ok('a wrong key is a gentle retry: the step does not advance', fast.iAfterWrong === 0);
  ok('fast but inaccurate typing does not pass (under 2 stars)', fast.c < 2, 'c=' + fast.c);
  ok('no page errors', errs.length === 0, errs.join('|'));
  console.log(res.join('\n')); await b.close(); process.exit(res.some(r => r.startsWith('FAIL')) ? 1 : 0);
})();
