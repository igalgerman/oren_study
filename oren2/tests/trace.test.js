// #2350: Tracing (writing house) feedback. Every letter screen: a stroke that leaves the line is taken away alone (the good strokes stay),
// a missing part gets a spoken Hebrew hint, the score threshold is unchanged, drawings are never saved, no new button.
const W = require('./walk');
const L = require('./lib');
const fs = require('fs'), path = require('path');
const { chromium } = require('playwright');
(async () => {
  const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
  const b = await chromium.launch();
  const ctx = await b.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  await ctx.addInitScript(() => { try { localStorage.clear(); } catch (e) {} window.__fast = true; window.__noFamily = true; });
  const p = await ctx.newPage(); const errs = []; p.on('pageerror', e => errs.push(e.message)); p.on('dialog', d => d.dismiss());
  await p.goto(L.URL); await L.noCoach(p);
  await p.evaluate(() => { const O = window.OREN; O.save.story.intro = 1; window.TAL.S().prof = { an: 'cat', col: '#3a8fc4', love: 'art' }; O.showMap(); });
  const n = await p.evaluate(() => window.TAL.WRITE.AB.length);
  const open = i => p.evaluate(i => { const T = window.TAL; T.ACT['write-trace'].run(() => {}); document.querySelector('#sTal .dmore').click(); document.querySelectorAll('#sTal .abb')[i].click(); }, i);
  const HE = /[֑-ׇ]/;
  const idx = [...Array(n).keys()];
  // 1) a stroke outside the line is taken away alone; the good stroke stays; the kid is told (Hebrew with nikud)
  const w1 = await W.walkScreens(idx, i => open(i), async () => {
    const g = await p.evaluate(() => window.__wr.guide());
    await p.evaluate(g => window.__wr.stroke(g.slice(0, 6)), g);
    const before = await p.evaluate(() => ({ s: window.__wr.strokes(), k: window.__wr.inkN() }));
    await p.evaluate(() => window.__wr.stroke([[2, 2], [30, 2], [60, 2], [90, 2]]));
    const after = await p.evaluate(() => ({ s: window.__wr.strokes(), k: window.__wr.inkN(), fb: window.__wr.fb() }));
    if (before.s !== 1 || before.k < 1) return 'good stroke not drawn';
    if (after.s !== 1 || after.k !== before.k) return 'stray stroke not removed alone (strokes ' + after.s + ', ink ' + before.k + '->' + after.k + ')';
    return HE.test(after.fb) ? true : 'no Hebrew feedback with nikud: ' + after.fb;
  });
  res.push(W.walkLine('#2350 a stray stroke is corrected locally, with spoken Hebrew feedback', w1));
  // 2) missing coverage: friendly hint naming the part, no reset of what was drawn
  const w2 = await W.walkScreens(idx, i => open(i), async () => {
    const g = await p.evaluate(() => window.__wr.guide());
    await p.evaluate(g => window.__wr.stroke(g.slice(0, 3)), g);
    await p.evaluate(() => window.__wr.ok());
    const r = await p.evaluate(() => ({ fb: window.__wr.fb(), s: window.__wr.strokes(), say: window.OREN.__lastSay }));
    if (!/עוֹד קְצָת.*הַחֵלֶק/.test(r.fb)) return 'no missing-part hint: ' + r.fb;
    return r.s === 1 ? true : 'the drawing was reset';
  });
  res.push(W.walkLine('#2350 missing coverage gets a friendly hint that names the part', w2));
  // 3) threshold unchanged (full cover passes; the numbers are still .62 and .3 in the source) and no new button
  const w3 = await W.walkScreens(idx, i => open(i), async () => {
    const nb = await p.evaluate(() => document.querySelectorAll('#sTal .btnrow .bigbtn').length);
    if (nb !== 2) return 'buttons on the screen: ' + nb + ' (want 2: erase, done)';
    await p.evaluate(() => { window.__wr.fill(); });
    const sc = await p.evaluate(() => window.__wr.score());
    return sc.cov >= .62 && sc.out <= .3 ? true : 'full cover scores ' + sc.cov.toFixed(2) + '/' + sc.out.toFixed(2);
  });
  res.push(W.walkLine('#2350 full cover passes, still two buttons (erase, done)', w3));
  const src = fs.readFileSync(path.join(L.ROOT, 'talents.js'), 'utf8');
  ok('#2350 scoring threshold unchanged (cov >= .62, out <= .3)', /if\(cov>=\.62&&out<=\.3\)/.test(src) && /near\[yy\*100\+xx\]=1/.test(src) && /dy=-6;dy<=6/.test(src));
  // 4) drawings are never saved
  await open(0);
  const g = await p.evaluate(() => window.__wr.guide());
  await p.evaluate(g => { window.__wr.stroke(g.slice(0, 8)); window.__wr.stroke([[2, 2], [90, 2]]); }, g);
  const dump = await p.evaluate(() => { const O = window.OREN; let ls = ''; try { for (const k of Object.keys(localStorage)) ls += localStorage.getItem(k); } catch (e) {} return JSON.stringify(O.save || {}) + ls + JSON.stringify(window.TAL.S().wr || {}); });
  ok('#2350 no drawing is saved (no image data, no point lists)', !/data:image|toDataURL|"strokes"|"pts"/.test(dump) && !/toDataURL|localStorage/.test(src.slice(src.indexOf('function trace('), src.indexOf("building({id:'write'"))));
  // #3132 a tap on "done" with nothing drawn (a tap left over from the previous screen) is not a wrong; each letter traced along its own path passes first time
  const w5 = await W.walkScreens(idx, i => open(i), async () => {
    await p.evaluate(() => window.__wr.ok());
    const r = await p.evaluate(() => ({ fb: window.__wr.fb(), s: window.__wr.strokes() }));
    return r.fb === '' && r.s === 0 ? true : 'an empty done tap was judged: ' + r.fb;
  });
  res.push(W.walkLine('#3132 an empty tap on done is not judged', w5));
  const w6 = await W.walkScreens(idx, i => open(i), async () => {
    const m = await p.evaluate(() => window.__wr.mask());
    await p.evaluate(m => { for (let y = 0; y < 100; y += 5) { let x = 0; while (x < 100) { if (!m[y * 100 + x]) { x++; continue; } let x0 = x; while (x < 100 && m[y * 100 + x]) x++; window.__wr.stroke([[x0 * 3, y * 3], [(x - 1) * 3, y * 3]]); } } }, m);
    await p.evaluate(() => window.__wr.ok());
    const fb = await p.evaluate(() => window.__wr.fb());
    return /מְצֻיָּן/.test(fb) ? true : 'a clean trace did not pass first time: ' + fb;
  });
  res.push(W.walkLine('#3132 each letter traced along its own path passes first time', w6));
  // #3132 Acceptance 2b: a lifted pen after one short stroke is not judged at once (feedback stays empty, the stroke stays)
  const w7 = await W.walkScreens(idx, i => open(i), async () => {
    const g = await p.evaluate(() => window.__wr.guide());
    await p.evaluate(g => window.__wr.stroke(g.slice(0, 2)), g);
    const r = await p.evaluate(() => ({ fb: window.__wr.fb(), s: window.__wr.strokes() }));
    return r.fb === '' && r.s === 1 ? true : 'short stroke judged at once: ' + r.fb;
  });
  res.push(W.walkLine('#3132 one short stroke is not judged at once', w7));
  ok('no page errors', !errs.length, errs.slice(0, 3).join(' | '));
  await b.close();
  L.finish('trace', res);
})();
