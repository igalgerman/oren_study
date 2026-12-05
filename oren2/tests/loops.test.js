// #2388 learning loops, packet 2/5: (1) one transfer exercise after a success, (2) near-hundred comparison number line,
// (3) optional multi-method puzzle after mastery, (4) mini-lesson then a short game on the same concept, (5) science: predict again after one variable changes.
// Part A is pure (LEARN in Node); part B plays the screens (synthetic profile) and walks every screen of the loop with tests/walk.js (#745).
// Usage: node tests/loops.test.js [desktop|phone]
const W = require('./walk'); const L = require('./lib');
global.window = {}; L.loadSrc('learn.js'); const C = window.LEARN; const K = C.core;
const { chromium } = require('playwright'); const sleep = ms => new Promise(r => setTimeout(r, ms));
const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
const NIK = /[ְ-ׇ]/; const strip = s => String(s).replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim();
const ev = s => Function('return ' + strip(s).replace(/−/g, '-').replace(/×/g, '*'))();
(async () => {
  /* ---- A1 transfer: a different context than the round's own skill, one per round ---- */
  { let bad = []; for (const sk of C.DRILL_IDS) for (let lv = 1; lv <= C.maxLv(sk); lv++) for (let i = 0; i < 40; i++) {
      const t = C.transferQ(sk, lv);
      if (!t.transfer || t.sk === sk || t.ctx === C.ctxOf(sk) || t.opts.length !== 4 || t.opts[t.ans] !== t.v) bad.push(sk + lv + ' ' + t.sk + ' ' + t.ctx); }
    ok('transfer: another skill and another context (story vs bare sum) for every skill and level, answer among 4 options', !bad.length, bad.slice(0, 3).join(' | '));
    ok('transfer: story for a bare-sum round, a bare sum for a story round', C.transferQ('mm-ten', 2).ctx === 'story' && C.transferQ('wp', 2).ctx === 'bare'); }
  /* ---- A2 near-hundred number line ---- */
  { let bad = []; for (let lv = 1; lv <= 2; lv++) for (let i = 0; i < 200; i++) { const q = C.lineQ(lv), [a, b] = q.opts;
      if (a === b || a < 90 || b < 90 || a > 110 || b > 110 || q.opts[q.ans] !== Math.max(a, b) || q.v !== Math.max(a, b) || !/nl100/.test(q.html) || (lv === 2 && Math.abs(a - b) > 4)) bad.push(lv + ' ' + a + ',' + b); }
    ok('number line: pairs are near 100 (90..110), the answer is the bigger, the line is drawn; level 2 pairs differ by at most 4', !bad.length, bad.slice(0, 3).join(' | '));
    ok('number line: the default level is the close-pairs level (not lowered) and no drill level changed', C.LINE_DEFAULT === 2 && C.maxLv('mm-pv') === 6 && C.maxLv('mm-ten') === 5 && C.DRILL_IDS.join() === 'mm-ten,mm-dbl,mm-comp,mm-skip,mm-pv,wp,ch'); }
  /* ---- A3 puzzle: only after mastery, once a day, with two ways that reach the same answer ---- */
  { const st = K.ensure(null); ok('puzzle: not offered without mastery', C.puzzleOffer(st) === null);
    const sk = 'mm-ten'; for (let i = 0; i < 8; i++) { K.start(st, sk, 1); K.record(st, sk, true, true, 3000); } ok('puzzle: offered once a skill is mastered', C.puzzleOffer(st) === sk, C.zone(st.k[sk]));
    C.puzzleDone(st); ok('puzzle: not offered again the same day', C.puzzleOffer(st) === null);
    let bad = []; for (let i = 0; i < 100; i++) { const q = C.puzzleQ(); if (q.ways.length < 2 || q.ways.some(w => ev(w.lines[w.lines.length - 1].split('=')[0]) !== q.v || !NIK.test(w.name)) || q.opts[q.ans] !== q.v) bad.push(JSON.stringify(q.ways)); }
    ok('puzzle: two ways, each one really ends at the answer, names with nikud', !bad.length, bad[0]); }
  /* ---- A4 mini-lesson then a game on the same concept ---- */
  { let bad = []; for (const sk of ['mm-ten', 'mm-dbl', 'mm-comp', 'mm-skip', 'mm-pv']) { const g = C.gameQs(sk, 2, 3); if (g.length !== 3 || g.some(q => q.sk !== sk) || new Set(g.map(q => q.key)).size !== 3) bad.push(sk); }
    ok('game: three different questions of the lesson skill', !bad.length, bad.join()); }
  /* ---------- B: the screens ---------- */
  const b = await chromium.launch(); const ctx = await b.newContext(L.VIEWPORT);
  await ctx.addInitScript(() => { try { localStorage.clear(); } catch (e) {} window.__fast = true; window.__noFamily = true; });
  const p = await ctx.newPage(); const errs = []; p.on('pageerror', e => errs.push(e.message)); p.on('dialog', d => d.dismiss());
  await p.goto(L.URL); await L.noCoach(p);
  await p.evaluate(() => { const O = window.OREN, T = window.TAL; O.save.story.intro = 1; T.S().prof = { an: 'cat', col: '#3a8fc4', love: 'art' }; window.__lessons = true; });
  const round = (setup) => p.evaluate(s => { document.querySelector('#ov').hidden = true; const O = window.OREN; if (s) (new Function('O', s))(O); window.LEARN.run('ln-math', O.showMap); }, setup || '');
  const answer = async right => { await p.evaluate(r => { const Lr = window.__learn; const bs = Lr.wrap.querySelectorAll('.chs .chb'); bs[r ? Lr.ans : (Lr.ans + 1) % bs.length].click(); }, right); await sleep(260); };
  const info = () => p.evaluate(() => { const Lr = window.__learn; return Lr && Lr.wrap.isConnected && document.getElementById('ov').hidden && !document.querySelector('#sTal .pzoffer') ? { sk: Lr.q.sk, tr: !!Lr.q.transfer, mode: Lr.mode || '', ctx: Lr.q.ctx || '', n: Lr.wrap.querySelectorAll('.chs .chb').length } : null; });
  const vis = () => p.evaluate(() => { const bad = []; document.querySelectorAll('#sTal button').forEach(e => { const r = e.getBoundingClientRect(); if (r.width && (r.right > innerWidth + 1 || r.left < -1)) bad.push('offscreen ' + e.textContent.trim().slice(0, 12)); }); return bad; });
  const skipLessons = 'O.save.lc={"math-ten":1,"math-dbl":1,"math-comp":1,"math-skip":1,"math-pv":1};window.TAL.S().lc=O.save.lc;';
  /* B1 all right -> exactly one transfer after the 6 questions, then the round ends; B1b one mistake -> no transfer */
  await round(skipLessons); await sleep(250);
  let seen = [], tr = 0; for (let k = 0; k < 10; k++) { const i = await info(); if (!i) break; seen.push(i); if (i.tr) tr++; await answer(true); }
  ok('transfer: after a round with no mistake, exactly one extra question in a new context, then the end', seen.length === 7 && tr === 1 && seen[6].tr && seen[6].ctx !== seen[0].ctx, JSON.stringify(seen.map(x => x.sk + (x.tr ? '*' : ''))));
  await sleep(300); ok('transfer: the round still ends with the result card', await p.evaluate(() => !document.getElementById('ov').hidden));
  await round(skipLessons); await sleep(250); seen = []; tr = 0; for (let k = 0; k < 10; k++) { const i = await info(); if (!i) break; seen.push(i); if (i.tr) tr++; if (k === 1) { await answer(false); await answer(true); await p.evaluate(() => { const b = document.querySelector('#sTal .hintbox button'); if (b) b.click(); }); await sleep(200); } else await answer(true); }
  ok('transfer: no transfer after a round with a mistake', seen.length === 6 && tr === 0, seen.length + ' questions');
  /* B2 the near-hundred line shows up in a round when the kid is working on the hundred (mm-pv level 3+) */
  await p.evaluate(() => { document.querySelector('#ov').hidden = true; });
  const lineScreens = []; for (let t = 0; t < 12 && !lineScreens.length; t++) {
    await round(skipLessons + 'var s=O.save.lrn=window.LEARN.core.ensure(O.save.lrn);["mm-pv","mm-comp"].forEach(function(k){s.k[k]={l:3,h:"1111",n:6,d:window.LEARN.dayNum(),i:0,u:0,f:0};});s.pf.focus=["mm-pv"];'); await sleep(200);
    for (let k = 0; k < 10; k++) { const i = await info(); if (!i) break; if (i.sk === 'cmp-line') lineScreens.push(await p.evaluate(() => ({ line: !!document.querySelector('#sTal .nl100'), opts: document.querySelectorAll('#sTal .chs .chb').length, nikud: /[ְ-ׇ]/.test(document.querySelector('#sTal .qq').textContent) })));
      await answer(true); } }
  ok('number line: a near-hundred question with the line drawn, two answers, Hebrew with nikud', lineScreens.length >= 1 && lineScreens[0].line && lineScreens[0].opts === 2 && lineScreens[0].nikud, JSON.stringify(lineScreens));
  /* B3 puzzle: offered after mastery, skippable, and the answer screen shows both ways */
  const masterSetup = skipLessons + 'var s=O.save.lrn=window.LEARN.core.ensure(O.save.lrn);s.pz=0;["mm-ten","mm-dbl","mm-comp","mm-skip","mm-pv","wp"].forEach(function(k){s.k[k]={l:1,h:"111111111111",n:12,d:window.LEARN.dayNum(),i:3,u:window.LEARN.dayNum()+9,f:0};});';
  const playRound = async () => { for (let k = 0; k < 12; k++) { const i = await info(); if (!i) break; await answer(true); } await sleep(250); };
  await round(masterSetup); await sleep(250); await playRound();
  const offer = await p.evaluate(() => ({ puzzle: !!document.querySelector('#sTal .pzoffer'), go: !!document.querySelector('#sTal .pzoffer .pzgo'), skip: !!document.querySelector('#sTal .pzoffer .pzskip'), btns: [...document.querySelectorAll('#sTal .pzoffer button')].filter(e => !e.classList.contains('rdb') && !e.classList.contains('hagain')).length, ov: !document.getElementById('ov').hidden }));
  ok('puzzle: offered at the end of a round after mastery with one big button and a skip', offer.puzzle && offer.go && offer.skip && offer.btns === 2 && !offer.ov, JSON.stringify(offer));
  ok('puzzle: no screen of the offer overflows', !(await vis()).length, (await vis()).join());
  await p.evaluate(() => document.querySelector('#sTal .pzskip').click()); await sleep(300);
  ok('puzzle: skipping goes straight to the result card and the puzzle does not come back today', await p.evaluate(() => !document.getElementById('ov').hidden && window.OREN.save.lrn.pz === window.LEARN.dayNum()));
  await round(masterSetup.replace('s.pz=0;', 's.pz=0;') ); await sleep(250); await playRound();
  await p.evaluate(() => document.querySelector('#sTal .pzgo').click()); await sleep(300);
  const pz = await p.evaluate(() => ({ q: window.__learn && window.__learn.q.sk, mode: window.__learn && window.__learn.mode, n: document.querySelectorAll('#sTal .chs .chb').length }));
  ok('puzzle: playing it shows one question with a sum to solve', pz.q === 'puzzle' && pz.n === 4, JSON.stringify(pz));
  await answer(true); await sleep(300);
  const ways = await p.evaluate(() => document.querySelectorAll('#sTal .pzway').length);
  ok('puzzle: after the answer both ways are shown', ways >= 2, String(ways));
  /* B4 mini-lesson then a game of the same concept (fresh lessons, lessoncard.js) */
  await round('O.save.lc={};window.TAL.S().lc={};var s=O.save.lrn=window.LEARN.core.ensure(O.save.lrn);s.k={};s.pf.focus=["mm-ten"];'); await sleep(300);
  const lesson = await p.evaluate(() => { const l = document.querySelector('#sTal .lccard'); return l ? l.querySelector('.sent').textContent : null; });
  let guard = 0; while (guard++ < 8 && await p.evaluate(() => !!document.querySelector('#sTal .lcgo'))) { await p.locator('#sTal .lcgo').click(); await sleep(150); }
  const g = []; for (let k = 0; k < 3; k++) { const i = await info(); if (i) g.push(i); await answer(true); }
  const nxt = await info();
  ok('lesson then game: after the lesson cards a short game of 3 on the same skill, then the normal round', !!lesson && g.length === 3 && g.every(x => x.mode === 'game' && x.sk === g[0].sk) && nxt && nxt.mode !== 'game', JSON.stringify({ lesson: !!lesson, g, nxt }));
  /* B5 science: after the first prediction, one variable changes and the kid predicts again */
  await p.evaluate(() => { document.querySelector('#ov').hidden = true; const s = window.TAL.S(); s.e2 = s.e2 || {}; s.e2.sci = s.e2.sci || {}; s.e2.sci.phys = 4; window.TAL.ACT['sci-phys'].run(() => window.TAL.openHub()); }); await sleep(200);
  const phases = []; for (let st = 0; st < 40 && !(await p.evaluate(() => !document.getElementById('ov').hidden)); st++) {
    const cur = await p.evaluate(() => { const S = document.querySelector('#sTal'); const k = S.querySelector('.e2pred') ? 'predict' : S.querySelector('.e2simc') ? (S.querySelector('.e2verdict') ? 'verdict' : 'sim') : S.querySelector('.e2card') ? 'why' : '?';
      const r = { k, change: !!S.querySelector('.e2change'), q: (S.querySelector('.e2pred .qq') || {}).textContent || '', opts: S.querySelectorAll('.e2pred .chs .chb').length }; window.EXPLORE2.step(); return r; });
    if (phases.length === 0 || phases[phases.length - 1].k !== cur.k || cur.k === 'predict') { if (!phases.length || phases[phases.length - 1].k !== cur.k) phases.push(cur); } await sleep(80); }
  const names = phases.map(x => x.k).filter(x => x !== '?').join('>'); const preds = phases.filter(x => x.k === 'predict');
  ok('science: predict > sim > verdict, then ONE changed variable and a second prediction, then why', /^predict>sim>verdict>predict>sim>verdict>why/.test(names), names);
  ok('science: the second prediction says what changed, has 3 options, a different question, Hebrew with nikud', preds.length === 2 && preds[1].change && preds[1].opts === 3 && preds[0].q !== preds[1].q && NIK.test(preds[1].q), JSON.stringify(preds));
  ok('science: lessons without a changed variable stay as before (predict > sim > verdict > why)', await (async () => { await p.evaluate(() => { document.querySelector('#ov').hidden = true; const s = window.TAL.S(); s.e2.sci.bio = 0; window.TAL.ACT['sci-bio'].run(() => window.TAL.openHub()); }); await sleep(200);
    const ph = []; for (let st = 0; st < 30 && !(await p.evaluate(() => !document.getElementById('ov').hidden)); st++) { const k = await p.evaluate(() => { const S = document.querySelector('#sTal'); const k = S.querySelector('.e2pred') ? 'predict' : S.querySelector('.e2simc') ? (S.querySelector('.e2verdict') ? 'verdict' : 'sim') : S.querySelector('.e2card') ? 'why' : '?'; window.EXPLORE2.step(); return k; }); if (ph[ph.length - 1] !== k) ph.push(k); await sleep(80); }
    return /^predict>sim>verdict>why$/.test(ph.filter(x => x !== '?').join('>')); })());
  ok('science: no lesson text is without nikud', await p.evaluate(() => window.EXPLORE2.kidTexts().filter(t => /[א-ת]/.test(t) && !/[ְ-ׇ]/.test(t)).length === 0));
  /* ---- #745: walk every screen of the loop; a rule that holds on every screen: one main action, buttons inside the viewport, Hebrew with nikud ---- */
  const screens = ['transfer', 'line', 'puzzle-offer', 'puzzle-q', 'game', 'sci-again'];
  const w = await W.walkScreens(screens, async id => {
    await p.evaluate(() => { document.querySelector('#ov').hidden = true; });
    if (id === 'transfer') { await round(skipLessons); await sleep(200); for (let k = 0; k < 6; k++) await answer(true); }
    else if (id === 'line') { await round(skipLessons + 'var s=O.save.lrn=window.LEARN.core.ensure(O.save.lrn);["mm-pv","mm-comp"].forEach(function(k){s.k[k]={l:3,h:"1111",n:6,d:window.LEARN.dayNum(),i:0,u:0,f:0};});s.pf.focus=["mm-pv"];'); await sleep(200); for (let k = 0; k < 8 && (await info()) && (await info()).sk !== 'cmp-line'; k++) await answer(true); }
    else if (id === 'puzzle-offer' || id === 'puzzle-q') { await round(masterSetup); await sleep(200); await playRound(); if (id === 'puzzle-q') { await p.evaluate(() => document.querySelector('#sTal .pzgo').click()); await sleep(250); } }
    else if (id === 'game') { await round('O.save.lc={};window.TAL.S().lc={};var s=O.save.lrn=window.LEARN.core.ensure(O.save.lrn);s.k={};s.pf.focus=["mm-ten"];'); await sleep(250); for (let k = 0; k < 8 && await p.evaluate(() => !!document.querySelector('#sTal .lcgo')); k++) { await p.locator('#sTal .lcgo').click(); await sleep(120); } }
    else { await p.evaluate(() => { const s = window.TAL.S(); s.e2.sci.phys = 4; window.TAL.ACT['sci-phys'].run(() => window.TAL.openHub()); }); await sleep(200); for (let k = 0; k < 30 && !(await p.evaluate(() => !!document.querySelector('#sTal .e2change'))); k++) { await p.evaluate(() => window.EXPLORE2.step()); await sleep(80); } }
  }, async id => {
    const r = await p.evaluate(() => { const S = document.querySelector('#sTal'); const btns = [...S.querySelectorAll('button')].filter(e => e.offsetParent !== null && !e.closest('.lcagain') && !e.classList.contains('lcagain') && !e.classList.contains('pzskip') && !e.classList.contains('rdb') && !e.classList.contains('hagain') && !e.classList.contains('helpbtn') && !e.classList.contains('skipbtn') && !e.closest('.hbox,.chs'));
      const off = [...S.querySelectorAll('button')].filter(e => { const r = e.getBoundingClientRect(); return r.width && (r.right > innerWidth + 1 || r.left < -1 || r.bottom > innerHeight + 1); }).length;
      const text = S.innerText.split('\n').filter(t => /[א-ת]/.test(t)); const noNik = text.filter(t => !/[ְ-ׇ]/.test(t) && !/^\s*[א-ת\s]{1,3}$/.test(t)); return { main: btns.length, names: btns.map(e => e.className + '/' + e.textContent.trim().slice(0, 10)).join(','), off, noNik: noNik.slice(0, 2) }; });
    if (r.off) return r.off + ' button(s) outside the screen'; if (r.main > 1) return r.main + ' main buttons: ' + r.names; if (r.noNik.length) return 'text without nikud: ' + r.noNik.join(' / '); return true; });
  res.push(W.walkLine('#745 loop screens: buttons inside the viewport, one main button, Hebrew with nikud', w));
  ok('no page error', !errs.length, errs.slice(0, 2).join(' | '));
  await b.close(); L.finish('loops-' + L.variant, res); process.exit(process.exitCode || 0);
})().catch(e => { res.push('FAIL suite crashed — ' + e.stack.split('\n').slice(0,3).join(' ')); L.finish('loops-' + L.variant, res); process.exit(1); });
