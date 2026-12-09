// QA fixes: lesson example is a real question (3 answers, hint, then "your turn"), place-value blocks, coach remembered after
// a reload, parent sandbox without tour/intros, home has one main action (doors inside "something else"), world screen with one
// "continue" button, compact parent "today", one companion (studio pet), back button / browser back.
const L = require('./lib');
const { chromium } = require('playwright'); const sleep = L.sleep;
const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
let b = null;
(async () => {
  b = await chromium.launch(); const ctx = await b.newContext(L.VIEWPORT);
  await ctx.addInitScript(() => { window.__fast = true; window.__noFamily = true; });
  let p = await ctx.newPage(); const errs = []; p.on('pageerror', e => errs.push(e.message));
  await p.goto(L.URL); await p.evaluate(() => localStorage.clear()); await p.reload();
  await p.waitForFunction(() => window.TAL && window.OREN);
  await p.evaluate(() => { const O = window.OREN, T = window.TAL; O.save.story.intro = 1; T.S().prof = { col: '#3a8fc4', love: 'art' }; O.persist(); });
  // --- lesson: question + 3 big answers, no input box, one button only after answering ---
  await p.evaluate(() => { const O = window.OREN; O.startLevel(O.ALLLV.find(l => l.id === 'add-0-0')); }); await sleep(200);
  let l = await p.evaluate(() => ({ ch: document.querySelectorAll('#sLearn .lch .chb').length, box: document.querySelectorAll('#sLearn .ans.empty').length, btn: document.querySelectorAll('#sLearn .bigbtn').length }));
  ok('lesson: 3 answers, no input box, no button yet', l.ch === 3 && l.box === 0 && l.btn === 0, JSON.stringify(l));
  // find a run where the first two taps are wrong (the order is random)
  let r1 = null, r2 = null;
  for (let k = 0; k < 30 && !r2; k++) {
    await p.evaluate(() => { const O = window.OREN; delete O.save.seen['add-0']; O.startLevel(O.ALLLV.find(l => l.id === 'add-0-0')); }); await sleep(100);
    r1 = await p.evaluate(() => { const bs = document.querySelectorAll('#sLearn .lch .chb'); bs[0].click(); return { hint: !document.querySelector('#sLearn .hintbox').hidden, btn: document.querySelectorAll('#sLearn .bigbtn').length, ok: bs[0].classList.contains('ok') }; });
    if (r1.ok) continue;
    const t = await p.evaluate(() => { const bs = document.querySelectorAll('#sLearn .lch .chb'); bs[1].click(); return { ok: bs[1].classList.contains('ok'), show: !!document.querySelector('#sLearn .lch .chb.show'), btn: [...document.querySelectorAll('#sLearn .bigbtn')].map(x => x.textContent.trim()) }; });
    if (!t.ok) r2 = t; }
  ok('lesson: wrong → hint, still no button', r1 && r1.hint && r1.btn === 0, JSON.stringify(r1));
  ok('lesson: 2nd wrong → right answer lit + one "your turn" button', r2 && r2.show && r2.btn.length === 1 && /תּוֹרְךָ/.test(r2.btn[0]), JSON.stringify(r2));
  await p.locator('#sLearn .bigbtn').click(); await sleep(150);
  ok('lesson: "your turn" starts the practice', await p.evaluate(() => !document.querySelector('#sPlay').hidden));
  // place value: tens sticks on the left, ones on the right
  await p.evaluate(() => { const O = window.OREN; delete O.save.seen['num-pv2']; O.startLevel(O.ALLLV.find(l => l.id === 'num-pv2-0')); }); await sleep(200);
  const pv = await p.evaluate(() => { const t = document.querySelector('#sLearn .mblk .mbt'), o = document.querySelector('#sLearn .mblk .mbo'); if (!t || !o) return null;
    return { left: t.getBoundingClientRect().left < o.getBoundingClientRect().left, rods: t.children.length, ones: o.children.length, x: /×/.test(document.querySelector('#sLearn').textContent) }; });
  ok('place value lesson: sticks left of cubes, no ×', pv && pv.left && pv.rods >= 2 && pv.ones >= 1 && !pv.x, JSON.stringify(pv));
  // --- #267 hands-on math: the kid does the bundle / break himself (no watch-only animation) ---
  const startLesson = id => p.evaluate(id => { const O = window.OREN; delete O.save.seen[id]; O.startLevel(O.ALLLV.find(l => l.id === id + '-0')); }, id);
  const board = () => p.evaluate(() => { const b = document.querySelector('#sLearn .mbh'); if (!b) return null; const row = document.querySelector('#sLearn .lch');
    return { carry: b.dataset.carry === '1', borrow: b.dataset.borrow === '1', rods: b.querySelectorAll('.mbt .rod:not(.take)').length, newRod: b.querySelectorAll('.mbt .rod.new').length,
      ones: b.querySelectorAll('.mbo .one:not(.gst):not(.take)').length, ghosts: b.querySelectorAll('.mbo .one.gst').length, glow: b.querySelectorAll('.mbo .one.b10').length,
      took: b.querySelectorAll('.take').length, done: b.classList.contains('done'), rowHidden: !row || row.hidden || !row.offsetParent }; });
  const tapNext = () => p.evaluate(() => { const n = document.querySelector('#sLearn .mbh .nxt'); if (n) n.dispatchEvent(new MouseEvent('click', { bubbles: true })); return !!n; });
  /* #574 the lesson question is random: retry until the board fits the check (carry: cubes reach 10; borrow: at least one loose cube,
     a round first number like 40−7 has none), and every tap loop is bounded by the taps still needed, so the suite never crashes */
  let lastSeen = null;   // the last board pick() looked at, for the skip FAIL lines
  const pick = async (id, fits) => { let s = null; for (let k = 0; k < 30; k++) { await startLesson(id); await sleep(150); s = await board(); lastSeen = s; if (s && fits(s)) return s; } return null; };
  const cb = await pick('add-8', s => s.carry && s.ones + s.ghosts >= 10);
  await sleep(400); const cb0 = cb && await board();
  ok('#20 carry lesson: the board waits for the kid (no stick appears by itself, answers hidden)', cb0 && cb0.carry && cb0.newRod === 0 && cb0.ghosts > 0 && cb0.rowHidden, JSON.stringify(cb0));
  let glowAt = null, last = cb0; if (cb0) for (let k = 0; k <= 10 - cb0.ones; k++) { last = await board(); if (last && last.glow === 10) { glowAt = last; break; } if (!await tapNext()) break; await sleep(30); }
  ok('#20 carry: tapping adds the cubes one by one, 10 loose cubes light up', glowAt && glowAt.glow === 10 && glowAt.newRod === 0, JSON.stringify(glowAt || last));
  if (!glowAt) ok('#20 carry: bundle and answers skipped (no board with 10 glowing cubes)', false, JSON.stringify(last));
  else {
    await p.evaluate(() => document.querySelector('#sLearn .mbh .one.b10').dispatchEvent(new MouseEvent('click', { bubbles: true }))); await sleep(60);
    const cb1 = await board();
    ok('#20 carry: tapping the 10 cubes bundles them into one stick', cb1.newRod === 1 && cb1.ones < 10 && cb1.glow === 0, JSON.stringify(cb1));
    for (let k = 0; k < cb1.ghosts && await tapNext(); k++) await sleep(30);
    const cb2 = await board();
    ok('#20 carry: board done → the answers appear to count and answer', cb2.done && !cb2.rowHidden && cb2.ghosts === 0, JSON.stringify(cb2));
  }
  const sb = await pick('sub-10', s => s.borrow && s.ones > 0);
  ok('#20 borrow lesson: waits for the kid, answers hidden', sb && sb.borrow && sb.took === 0 && sb.rowHidden, JSON.stringify(sb));
  if (!sb) ok('#20 borrow: break and take skipped (no borrow board with a loose cube)', false, JSON.stringify(lastSeen));
  else {
    const o0 = sb.ones; await p.evaluate(() => document.querySelector('#sLearn .mbh .mbo .one').dispatchEvent(new MouseEvent('click', { bubbles: true }))); await sleep(60);
    const sb1 = await board();
    ok('#20 borrow: not enough cubes → a cube tap takes nothing yet', sb1.took === 0 && sb1.ones === o0, JSON.stringify(sb1));
    await p.evaluate(() => { const r = document.querySelectorAll('#sLearn .mbh .mbt .rod'); r[r.length - 1].dispatchEvent(new MouseEvent('click', { bubbles: true })); }); await sleep(60);
    const sb2 = await board();
    ok('#20 borrow: tapping a stick breaks it into 10 cubes', sb2.rods === sb.rods - 1 && sb2.ones === o0 + 10, JSON.stringify(sb2));
    const r = await p.evaluate(() => +document.querySelector('#sLearn .mbh').dataset.r);
    for (let k = 0; k < r % 10 + Math.floor(r / 10) && await tapNext(); k++) await sleep(30);
    const sb3 = await board();
    ok('#20 borrow: the kid takes the cubes and sticks away himself, then the answers appear', sb3.done && sb3.took > 0 && !sb3.rowHidden, JSON.stringify(sb3));
  }
  const hb = await p.evaluate(() => { const O = window.__oren4; O.playLevel(O.ALLLV.find(l => l.id === 'add-8-1'), [{ k: 'bin', l: 27, op: '+', r: 15, res: 42, miss: 'res', ans: 42 }]);
    const h = O.hintHTML(O.play.qs[0], 1); const d = document.createElement('div'); d.id = 'hbtest'; d.innerHTML = h; document.querySelector('#sPlay').appendChild(d);
    const b = d.querySelector('.mbh'); return { has: !!b, ghosts: b ? b.querySelectorAll('.one.gst').length : 0 }; });
  await p.evaluate(() => { const n = document.querySelector('#hbtest .mbh .nxt'); if (n) n.dispatchEvent(new MouseEvent('click', { bubbles: true })); }); await sleep(40);
  const hb2 = await p.evaluate(() => { const b = document.querySelector('#hbtest .mbh'); const r = b ? b.querySelectorAll('.one.gst').length : -1; document.querySelector('#hbtest').remove(); return r; });
  ok('#20 the hint of a carry question opens the same tappable board', hb.has && hb.ghosts === 5 && hb2 === 4, JSON.stringify(hb) + ' after tap ' + hb2);
  // --- #267 fix: a lesson example is never a hands-on question (its single check button would always win) ---
  const lx = await p.evaluate(() => { const O = window.OREN, out = [];
    for (const id of ['time-h', 'time-half', 'time-q', 'time-frac']) for (let k = 0; k < 25; k++) { delete O.save.seen[id]; O.startLevel(O.ALLLV.find(l => l.id === id + '-0'));
      if (document.querySelector('#sLearn svg.clock.set, #sLearn svg.pz')) out.push(id); }
    return out; });
  ok('#267 time and fraction lessons never show the hands-on clock or pizza (100 lessons)', !lx.length, lx.join(','));
  // --- #21 times lesson: tap the array to add a whole group; no "one more group" button ---
  await p.evaluate(() => { const O = window.OREN; delete O.save.seen['mul-5']; O.startLevel(O.ALLLV.find(l => l.id === 'mul-5-0')); }); await sleep(150);
  const rows = () => p.evaluate(() => ({ n: document.querySelectorAll('#sLearn .lpanel .arr .r').length, nw: document.querySelectorAll('#sLearn .lpanel .arr .r.nw').length,
    btns: [...document.querySelectorAll('#sLearn .btnrow .bigbtn')].filter(x => !x.hidden).map(x => x.textContent.trim()) }));
  const m0 = await rows();
  ok('#21 times lesson: one row, no "עוֹד קְבוּצָה" button, "לַתִּרְגּוּל" stays', m0.n === 1 && !m0.btns.some(t => /עוֹד קְבוּצָה/.test(t)) && m0.btns.some(t => /לַתִּרְגּוּל/.test(t)), JSON.stringify(m0));
  const tapArr = () => p.evaluate(() => document.querySelector('#sLearn .lpanel .arr').dispatchEvent(new MouseEvent('click', { bubbles: true })));
  await tapArr(); await sleep(30); const m1 = await rows();
  ok('#21 tapping the array adds one whole group, the new row flashes', m1.n === 2 && m1.nw === 1, JSON.stringify(m1));
  for (let k = 0; k < 12; k++) { await tapArr(); await sleep(20); }
  const m2 = await rows();
  ok('#21 rows stop at 10; then "now your turn"', m2.n === 10 && m2.btns.length === 1 && /תּוֹרְךָ/.test(m2.btns[0]), JSON.stringify(m2));
  const ah = await p.evaluate(() => { const O = window.__oren4; O.playLevel(O.ALLLV.find(l => l.id === 'mul-5-1'), [{ k: 'bin', l: 4, op: '×', r: 3, res: 12, miss: 'res', ans: 12, f: [3, 4] }]);
    const d = document.createElement('div'); d.id = 'ahtest'; d.innerHTML = O.hintHTML(O.play.qs[0], 1); document.querySelector('#sPlay').appendChild(d);
    const a = d.querySelector('.arr.tap'); const n0 = a ? a.querySelectorAll('.r').length : -1; const out = [n0];
    for (let k = 0; k < 6; k++) { if (a) a.dispatchEvent(new MouseEvent('click', { bubbles: true })); out.push(a.querySelectorAll('.r').length); } d.remove(); return out; });
  ok('#21 the hint of a times question opens the same tappable array (up to the number of groups)', ah[0] === 1 && ah[1] === 2 && ah[ah.length - 1] === 4, JSON.stringify(ah));
  // --- #18 turnable clock: drag the hands, minute snaps to 5, hour hand follows ---
  const hd = await p.evaluate(() => { const H = window.__oren4.HANDS; return {
    snap: [0, 14, 32, 177, 358, 92].map(H.snap),
    fwd: H.min(3 * 60 + 55, 0), back: H.min(4 * 60, 55), half: H.min(3 * 60, 30), hr: H.hour(3 * 60 + 30, 7.4), ang: H.ang(3 * 60 + 30) }; });
  ok('#18 minute hand snaps to 5 minutes', JSON.stringify(hd.snap) === JSON.stringify([0, 0, 5, 30, 0, 15]), JSON.stringify(hd.snap));
  ok('#18 hour hand follows the minute hand (3:55 → past 12 → 4:00, back → 3:55, 3:30 = hour hand half way)', hd.fwd === 240 && hd.back === 235 && hd.half === 210 && hd.ang.h === 105 && hd.ang.m === 180 && hd.hr === 7 * 60 + 30, JSON.stringify(hd));
  const startSet = (h, m) => p.evaluate(([h, m]) => { const O = window.__oren4; O.playLevel(O.ALLLV.find(l => l.id === 'time-half-1'), [O.GT.set([m], h, m)]); }, [h, m]);
  await startSet(3, 30); await sleep(150);
  const cg = await p.evaluate(() => { const s = document.querySelector('#qa svg.clock.set'); const r = s.getBoundingClientRect(); return { x: r.left + r.width / 2, y: r.top + r.height / 2, R: r.width / 2, t: window.__oren4.play.qs[0].chk.t }; });
  const at = (deg, f) => [cg.x + f * cg.R * Math.sin(deg * Math.PI / 180), cg.y - f * cg.R * Math.cos(deg * Math.PI / 180)];
  const drag = async (a0, a1, f) => { await p.mouse.move(...at(a0, f)); await p.mouse.down(); for (let k = 1; k <= 12; k++) await p.mouse.move(...at(a0 + (a1 - a0) * k / 12, f)); await p.mouse.up(); await sleep(40); };
  const T = () => p.evaluate(() => +document.querySelector('#qa svg.clock.set').dataset.t);
  await drag(0, 178, .72); const t1 = await T();
  ok('#18 dragging the minute hand to 6 sets :30 and the hour hand moves with it', cg.t === 'setclock' && t1 === 30, String(t1));
  const wrong = await p.evaluate(() => { const P = window.__oren4.play; P.choice.row.children[0].click(); return { tries: P.tries, dis: P.choice.row.children[0].disabled, i: P.i }; }); await sleep(700);
  ok('#18 check with the wrong time = a wrong answer (existing hint flow), the check button stays', wrong.tries === 1 && !wrong.dis && wrong.i === 0, JSON.stringify(wrong));
  await drag(15, 105, .4); const t2 = await T();
  ok('#18 dragging the hour hand sets the hour (3:30)', t2 === 210, String(t2));
  const right = await p.evaluate(() => { const P = window.__oren4.play; P.choice.row.children[0].click(); return { lock: P.lock, i: P.i }; });
  ok('#18 check with the right time = correct', right.lock, JSON.stringify(right));
  // --- #19 pizza: tap slices to eat, tap again to put back; check the eaten part ---
  await p.evaluate(() => { const O = window.__oren4; O.playLevel(O.ALLLV.find(l => l.id === 'time-frac-1'), [O.GT.pz('eat', 4)]); }); await sleep(150);
  const slice = i => p.evaluate(i => { document.querySelectorAll('#qa svg.pz .sl')[i].dispatchEvent(new MouseEvent('click', { bubbles: true })); return document.querySelectorAll('#qa svg.pz .sl.eat').length; }, i);
  const pz = { n: await p.evaluate(() => document.querySelectorAll('#qa svg.pz .sl').length), a: await slice(0), b: await slice(1), c: await slice(1) };
  ok('#19 pizza in 4 slices: tap eats a slice, tapping it again puts it back', pz.n === 4 && pz.a === 1 && pz.b === 2 && pz.c === 1, JSON.stringify(pz));
  await slice(2); const pw = await p.evaluate(() => { const P = window.__oren4.play; P.choice.row.children[0].click(); return { tries: P.tries, lock: P.lock }; }); await sleep(700);
  ok('#19 "eat a quarter" with 2 slices eaten = wrong', pw.tries === 1 && !pw.lock, JSON.stringify(pw));
  await slice(2); const pr = await p.evaluate(() => { const P = window.__oren4.play; P.choice.row.children[0].click(); return { lock: P.lock }; });
  ok('#19 "eat a quarter" with 1 slice eaten = correct', pr.lock, JSON.stringify(pr));
  const pl = await p.evaluate(() => { const O = window.__oren4, q = O.GT.pz('left', 3); O.playLevel(O.ALLLV.find(l => l.id === 'time-frac-1'), [q]);
    return { opts: q.opts, right: q.opts[q.ans], sl: document.querySelectorAll('#qa svg.pz .sl').length, pr: q.pr.replace(/<svg[\s\S]*<\/svg>/, '') }; });
  ok('#19 "slices left": a third eaten from 3 slices → 2 left', pl.sl === 3 && String(pl.right) === '2' && /נִשְׁאֲרוּ/.test(pl.pr), JSON.stringify(pl));
  // --- #417 ten-frame: the kid taps to complete ten, then the rest (the lesson; the hint of a practice question; "fill the ten") ---
  const tfs = () => p.evaluate(() => { const b = document.querySelector('#sLearn .tfh'); if (!b) return null; const f = [...b.querySelectorAll('.frame')];
    return { op: b.dataset.op, l: +b.dataset.l, r: +b.dataset.r, f: f.map(x => x.querySelectorAll('i.a,i.b').length), on: f.findIndex(x => x.classList.contains('on')),
      lines: [...b.querySelectorAll('.tfs div')].map(x => x.textContent), done: b.classList.contains('done'), rowHidden: document.querySelector('#sLearn .lch').hidden }; });
  const tapTf = sel => p.evaluate(sel => { const n = document.querySelector('#sLearn .tfh ' + sel); if (n) n.dispatchEvent(new MouseEvent('click', { bubbles: true })); return !!n; }, sel);
  for (const id of ['add-2', 'sub-2']) {
    await p.evaluate(id => { const O = window.OREN; delete O.save.seen[id]; O.startLevel(O.ALLLV.find(l => l.id === id + '-0')); }, id); await sleep(150);
    const t0 = await tfs();
    ok(`#417 ${id} lesson: a ten-frame board waits for the kid, answers hidden`, t0 && t0.on === (t0.op === '+' ? 0 : 1) && t0.rowHidden && !t0.done && !t0.lines.length, JSON.stringify(t0));
    if (!t0) continue;
    const add = t0.op === '+', n1 = add ? 10 - t0.l : t0.l - 10, n2 = t0.r - n1;
    await tapTf('.frame:not(.on) i'); const tw = await tfs();
    ok(`#417 ${id}: a tap on the other frame changes nothing`, JSON.stringify(tw.f) === JSON.stringify(t0.f), JSON.stringify(tw));
    for (let k = 0; k < n1; k++) { await tapTf('.frame.on i'); await sleep(20); }
    const t1 = await tfs();
    ok(`#417 ${id}: step 1 reaches exactly ten, its line shows, answers still hidden`, t1.f[0] === 10 && t1.f[1] === 0 && t1.lines.length === 1 && / = 10$/.test(t1.lines[0]) && t1.rowHidden, JSON.stringify(t1));
    for (let k = 0; k < n2; k++) { await tapTf('.frame.on i'); await sleep(20); }
    const t2 = await tfs();
    ok(`#417 ${id}: step 2 ${add ? 'adds' : 'takes away'} the rest → both lines, the answers appear`, t2.done && t2.f[0] + t2.f[1] === (add ? t0.l + t0.r : t0.l - t0.r) && t2.lines.length === 2 && !t2.rowHidden, JSON.stringify(t2));
  }
  const th = await p.evaluate(() => { const O = window.__oren4; O.playLevel(O.ALLLV.find(l => l.id === 'add-2-1'), [{ k: 'bin', l: 5, op: '+', r: 8, res: 13, miss: 'res', ans: 13 }]);
    const d = document.createElement('div'); d.id = 'tftest'; d.innerHTML = O.hintHTML(O.play.qs[0], 1); document.querySelector('#sPlay').appendChild(d);
    const b = d.querySelector('.tfh'); const c = b && b.querySelector('.frame.on i'); if (c) c.dispatchEvent(new MouseEvent('click', { bubbles: true }));
    const r = b ? [...b.querySelectorAll('.frame')].map(x => x.querySelectorAll('i.a,i.b').length) : null; d.remove(); return r; });
  ok('#417 the hint of a make-ten question (5 + 8) opens the same tappable ten-frame, bigger number first', JSON.stringify(th) === '[9,0]', JSON.stringify(th));
  const tq = await p.evaluate(() => { const O = window.__oren4, q = O.tfFillQ(7); O.playLevel(O.ALLLV.find(l => l.id === 'add-2-1'), [q]);
    const cells = () => document.querySelectorAll('#qa .tff i.a, #qa .tff i.b').length; const n0 = cells();
    document.querySelectorAll('#qa .tff i.e').forEach(x => x.dispatchEvent(new MouseEvent('click', { bubbles: true })));
    return { n0, n1: cells(), right: q.opts[q.ans] }; });
  ok('#417 "fill the ten": tapping the empty cells fills the frame; the answer = how many were added', tq.n0 === 7 && tq.n1 === 10 && String(tq.right) === '3', JSON.stringify(tq));
  // --- #418 coins: tap 1, 2, 5, 10 coins to pay the price; tap a paid coin to take it back; check ---
  await p.evaluate(() => { const O = window.__oren4; O.playLevel(O.ALLLV.find(l => l.id === 'word-c1-1'), [O.GC.pay(8)]); }); await sleep(150);
  const coin = v => p.evaluate(v => { const b = document.querySelector(`#qa .coins .cbank .coinb[data-v="${v}"]`); b.dispatchEvent(new MouseEvent('click', { bubbles: true }));
    return { n: document.querySelectorAll('#qa .coins .ctray .tc').length, sum: document.querySelector('#qa .coins .csum').textContent.replace(/\D/g, '') }; }, v);
  const c0 = await p.evaluate(() => ({ bank: [...document.querySelectorAll('#qa .coins .cbank .coinb')].map(x => x.dataset.v).join(','), btn: window.__oren4.play.choice.opts.length, bub: (document.querySelector('#bText') || { textContent: null }).textContent }));
  ok('#418 pay 8: four coins (1, 2, 5, 10) and one check button', c0.bank === '1,2,5,10' && c0.btn === 1 && (c0.bub === null || /מַּטְבְּעוֹת/.test(c0.bub)), JSON.stringify(c0));
  const c1 = await coin(5), c2 = await coin(2), c3 = await coin(2);
  ok('#418 tapping coins puts them on the tray and adds them up', c1.sum === '5' && c2.sum === '7' && c3.sum === '9' && c3.n === 3, JSON.stringify([c1, c2, c3]));
  const cw = await p.evaluate(() => { const P = window.__oren4.play; P.choice.row.children[0].click(); return { tries: P.tries, lock: P.lock }; }); await sleep(700);
  ok('#418 check with 9 for a price of 8 = wrong', cw.tries === 1 && !cw.lock, JSON.stringify(cw));
  const cbk = await p.evaluate(() => { const t = document.querySelectorAll('#qa .coins .ctray .tc'); t[t.length - 1].dispatchEvent(new MouseEvent('click', { bubbles: true }));
    return document.querySelector('#qa .coins .csum').textContent.replace(/\D/g, ''); });
  const c4 = await coin(1);
  const cr = await p.evaluate(() => { const P = window.__oren4.play; P.choice.row.children[0].click(); return { lock: P.lock }; });
  ok('#418 tap a paid coin takes it back; 5 + 2 + 1 = 8 → correct', cbk === '7' && c4.sum === '8' && cr.lock, JSON.stringify({ cbk, c4, cr }));
  const cc = await p.evaluate(() => { const O = window.__oren4, q = O.GC.change(7, 10); O.playLevel(O.ALLLV.find(l => l.id === 'word-c2-1'), [q]); return { want: q.hand.want, t: q.pr.replace(/<div class="coins"[\s\S]*$/, '').replace(/<[^>]+>/g, '') }; });
  ok('#418 simple change: price 7, paid 10 → give 3 in coins', cc.want === 3 && /עֹדֶף/.test(cc.t), JSON.stringify(cc));
  const shopSnap = await p.evaluate(() => JSON.stringify(window.OREN.save));
  // --- #682 the harbor shop: ONE story action, pay with coins, the world changes (the item flies from the stall to the ship) ---
  await p.evaluate(() => { const LN = window.LEARN; LN.setLevel('a:shop-coins', 1); window.TAL.ACT['shop-coins'].run(() => {}); }); await sleep(250);
  const sh0 = await p.evaluate(() => { const s = document.querySelector('#sTal .shop'); if (!s) return null; const pr = window.__shop;
    return { price: pr.price, tag: s.querySelector('.shtag').textContent.replace(/\D/g, ''), slots: s.querySelectorAll('.sslot').length, full: s.querySelectorAll('.sslot.full').length,
      stall: s.querySelectorAll('.shstall .shitem').length, bank: [...s.querySelectorAll('.coins .cbank .coinb')].map(x => x.dataset.v).join(','), checks: s.querySelectorAll('.shcheck').length,
      lv: window.LEARN.state().k['a:shop-coins'].l }; });
  ok('#682 shop: a stall with one item and its price, an empty ship with 3 places, coins 1 2 5 10, one check button', sh0 && sh0.slots === 3 && sh0.full === 0 && sh0.stall === 1 && sh0.bank === '1,2,5,10' && sh0.checks === 1 && String(sh0.price) === sh0.tag, JSON.stringify(sh0));
  ok('#682 shop: the price comes from the skill model (level 1: 2 to 5 shekels)', sh0 && sh0.lv === 1 && sh0.price >= 2 && sh0.price <= 5, JSON.stringify(sh0));
  const pays = async () => p.evaluate(async () => { const s = document.querySelector('#sTal .shop'), want = window.__shop.price, put = v => s.querySelector(`.coins .cbank .coinb[data-v="${v}"]`).dispatchEvent(new MouseEvent('click', { bubbles: true }));
    let n = want; for (const v of [5, 2, 1]) while (n >= v) { put(v); n -= v; } return want; });
  const tray = () => p.evaluate(() => document.querySelector('#sTal .shop .coins .csum').textContent.replace(/\D/g, ''));
  // #2969 an empty tray is not a miss
  await p.evaluate(() => document.querySelector('#sTal .shop .shcheck').click()); await sleep(100);
  const emp = await p.evaluate(() => ({ h: window.LEARN.state().k['a:shop-coins'].h, help: !!document.querySelector('#sTal .shop .helpq.offer') }));
  ok('#2969 shop: checking an empty tray is not a miss', emp.h === '' || emp.h == null, JSON.stringify(emp));
  // a mistake: one coin too many → the check says no, nothing moves, the tray stays, and he can fix it and try again
  const want1 = await pays(); await p.evaluate(() => document.querySelector('#sTal .shop .coins .cbank .coinb[data-v="1"]').dispatchEvent(new MouseEvent('click', { bubbles: true })));
  await p.evaluate(() => document.querySelector('#sTal .shop .shcheck').click()); await sleep(200);
  const bad = await p.evaluate(() => ({ full: document.querySelectorAll('#sTal .shop .sslot.full').length, stall: document.querySelectorAll('#sTal .shop .shstall .shitem').length, ov: !document.querySelector('#ov').hidden,
    h: window.LEARN.state().k['a:shop-coins'].h, msg: document.querySelector('#sTal .shop .shsay').textContent }));
  ok('#682 shop: a wrong payment moves nothing, says "try again" and is noted as a miss', bad.full === 0 && bad.stall === 1 && !bad.ov && /0$/.test(bad.h) && /ננסה שוב/.test(bad.msg.replace(/[\u0591-\u05C7]/g, '')), JSON.stringify(bad));
  const tTake = await p.evaluate(() => { const t = document.querySelectorAll('#sTal .shop .coins .ctray .tc'); t[t.length - 1].dispatchEvent(new MouseEvent('click', { bubbles: true })); return document.querySelector('#sTal .shop .coins .csum').textContent.replace(/\D/g, ''); });
  ok('#682 shop: a coin on the tray can be taken back (the tray shows the price again)', String(tTake) === String(want1), tTake + ' vs ' + want1);
  await p.evaluate(() => document.querySelector('#sTal .shop .shcheck').click()); await sleep(250);
  const good = await p.evaluate(() => ({ full: document.querySelectorAll('#sTal .shop .sslot.full').length, placed: document.querySelectorAll('#sTal .shop .sslot.full .shitem').length, h: window.LEARN.state().k['a:shop-coins'].h }));
  ok('#682 shop: the right payment puts the item on the ship (the world changes) and notes a second-try answer as a miss', good.full === 1 && good.placed === 1 && good.h === bad.h && /0$/.test(good.h), JSON.stringify(good));
  await sleep(2300);
  const shr2 = await p.evaluate(() => ({ stall: document.querySelectorAll('#sTal .shop .shstall .shitem').length, full: document.querySelectorAll('#sTal .shop .sslot.full').length, tray: document.querySelectorAll('#sTal .shop .coins .ctray .tc').length, round: window.__shop.round }));
  ok('#682 shop: the next item is on the stall, the ship keeps the first one, the tray is empty', shr2.stall === 1 && shr2.full === 1 && shr2.tray === 0 && shr2.round === 1, JSON.stringify(shr2));
  // #2969 help after 2 misses: the right coins appear on the tray
  const hp0 = await p.evaluate(() => { const s = document.querySelector('#sTal .shop'), put = v => s.querySelector(`.coins .cbank .coinb[data-v="${v}"]`).dispatchEvent(new MouseEvent('click', { bubbles: true })); const was = !!s.querySelector('.helpq.offer');
    const chk = () => s.querySelector('.shcheck').click(); put(10); chk(); const one = !!s.querySelector('.helpq.offer'); chk(); const two = !!s.querySelector('.helpq.offer'); const has = !!s.querySelector('.helpq .helpbtn');
    for (let k = 0; k < 3; k++) { const hb = s.querySelector('.helpq .helpbtn'); if (hb && !hb.disabled) hb.click(); }
    return { was, one, two, has, sum: s.querySelector('.coins .csum').textContent.replace(/\D/g, ''), price: String(window.__shop.price) }; });
  ok('#2969 shop: #3157 the one HELP.button is there, pulses after the 2nd miss and its last tap puts the right coins on the tray', hp0.has && !hp0.was && !hp0.one && hp0.two && hp0.sum === hp0.price, JSON.stringify(hp0));
  await p.evaluate(() => document.querySelector('#sTal .shop .shcheck').click()); await sleep(2300);
  await L.shot(p, { path: L.SHOTDIR + '/shop-' + L.variant + '.png' });
  for (let k = 0; k < 1; k++) { await pays(); await p.evaluate(() => document.querySelector('#sTal .shop .shcheck').click()); await sleep(2400); }
  const end = await p.evaluate(() => ({ ov: !document.querySelector('#ov').hidden, stars: (window.TAL.S().tl['shop-coins'] || {}).s | 0, h: window.LEARN.state().k['a:shop-coins'].h, r: window.LEARN.state().k['a:shop-coins'].r }));
  const tagGone = await p.evaluate(() => document.querySelectorAll('#sTal .shop .shstall .shtag, #sTal .shop .shstall .shitem').length);
  ok('#3053 shop: after the last item the stall is empty, no price tag is left', tagGone === 0, String(tagGone));
  ok('#682 shop: after the 3rd item the ship is full and the result card opens; the round is closed in the skill model', end.ov && end.stars > 0 && end.r == null && end.h === '001', JSON.stringify(end));
  const lv4 = await p.evaluate(() => { const LN = window.LEARN, out = []; for (let i = 0; i < 12; i++) { LN.setLevel('a:shop-coins', 4); document.querySelector('#ov').hidden = true; window.TAL.ACT['shop-coins'].run(() => {}); out.push(window.__shop.price); } document.querySelector('#ov').hidden = true; return out; }); await sleep(100);
  ok('#682 shop: at level 4 the prices are 8 to 20 shekels', lv4.every(x => x >= 8 && x <= 20) && new Set(lv4).size > 2, JSON.stringify(lv4));
  { const hf = await p.evaluate(() => { const s = document.querySelector('#sTal .shop'), k = window.LEARN.state().k['a:shop-coins'], h0 = (k && k.h) || ''; const F = window.FRIEND, said = [], oh = F && F.hint; if (oh) F.hint = (t, v) => { said.push(v || t); return oh.call(F, t, v); }; for (let n = 0; n < 3; n++) { const x = s.querySelector('.helpq .helpbtn'), m = said.length; if (x && !x.disabled) x.click(); if (said.length === m) { const b = s.querySelector('.helpq .helpbox'); said.push(b ? b.textContent : ''); } } if (oh) F.hint = oh;
      const h1 = window.LEARN.state().k['a:shop-coins'].h || '', v = window.FRIEND && window.FRIEND.voiceList ? window.FRIEND.voiceList() : [], BT = window.HELP.BT, txt = window.HELP_TEXTS || [];
      return { h0, h1, said, hc: window.SHOP.says()[2], hn: window.SHOP.says()[3], voice: txt.length > 0 && [window.SHOP.says()[2], window.SHOP.says()[3]].every(t => txt.includes(t) && v.includes(BT.clue + ': ' + t) && v.includes(BT.offer + ': ' + t)) }; });
    ok('#3157 shop-coins: help tapped 3 times on a fresh question, before any wrong check, is noted as a miss', hf.h1 === hf.h0 + '0', JSON.stringify(hf));
    ok('#3157 shop-coins: help tap 1 says the mission\'s own clue and tap 2 its own narrowing line (not the generic hint)', hf.said.length === 3 && hf.said[0].includes(hf.hc) && hf.said[1].includes(hf.hn), JSON.stringify(hf.said.slice(0, 2)));
    ok('#3157 shop-coins: the hint lines are in HELP_TEXTS, so pregen makes them in the friend\'s voice with their heading', hf.voice, JSON.stringify(hf)); }
  const kt = await p.evaluate(() => ({ say: window.SHOP.says(), ch: window.TAL.choiceList() })); const NIKUD = /[ְ-ׇ]/;
  ok('#682 shop: every kid sentence is Hebrew with nikud and is in the pregen list', kt.say.length > 20 && kt.say.every(t => NIKUD.test(t)) && kt.say.every(t => kt.ch.includes(t)), kt.say.filter(t => !NIKUD.test(t) || !kt.ch.includes(t)).join(' | '));
  ok('#2969 shop: the price 2 is spoken "שְׁנֵי שְׁקָלִים", never the digit 2 before שְׁקָלִים', kt.say.some(t => /שְׁנֵי שְׁקָלִים/.test(t)) && !kt.say.some(t => /(^|\D)2 שְׁקָלִים/.test(t)), kt.say.filter(t => /2/.test(t)).join('|'));
  const inb = await p.evaluate(() => ({ b: window.TAL.ACT['shop-coins'].b.id, pool: window.TAL.dailyPool().includes('shop-coins') }));
  ok('#682 shop: it is a mission of the thinking tower and can be picked for the day path', inb.b === 'think' && inb.pool, JSON.stringify(inb));
  await p.evaluate(snap => { const sv = window.OREN.save; document.querySelector('#ov').hidden = true; for (const k of Object.keys(sv)) delete sv[k]; Object.assign(sv, JSON.parse(snap)); window.OREN.persist(); }, shopSnap);   // the shop's gems and stars do not leak into the kingdom checks below
  // --- #998 the broken bridges (slice 2 of #682): ONE story action, measure the gap, the planks lay down and the hero crosses ---
  const brSnap = await p.evaluate(() => JSON.stringify(window.OREN.save));
  await p.evaluate(() => { document.querySelector('#ov').hidden = true; const LN = window.LEARN; LN.setLevel('a:bridge-measure', 1); window.TAL.ACT['bridge-measure'].run(() => {}); }); await sleep(250);
  const br0 = await p.evaluate(() => { const s = document.querySelector('#sTal .bridge'); if (!s) return null; const b = window.__bridge;
    return { w: b.width, cells: s.querySelectorAll('.brgap .brcell').length, marks: s.querySelectorAll('.brmark').length, built: s.querySelectorAll('.brmark.full').length, checks: s.querySelectorAll('.brcheck').length,
      btns: s.querySelectorAll('.brminus,.brplus').length, planks: s.querySelectorAll('.brcell.plank').length, lv: window.LEARN.state().k['a:bridge-measure'].l }; });
  ok('#998 bridge: a gap drawn as a ruler of squares, 3 road marks (none built), a - / + counter and one check button', br0 && br0.cells === br0.w && br0.marks === 3 && br0.built === 0 && br0.checks === 1 && br0.btns === 2 && br0.planks === 0, JSON.stringify(br0));
  ok('#998 bridge: the width comes from the skill model (level 1: 2 to 5 squares)', br0 && br0.lv === 1 && br0.w >= 2 && br0.w <= 5, JSON.stringify(br0));
  const setN = n => p.evaluate(n => { const s = document.querySelector('#sTal .bridge'); let cur = +s.querySelector('.brnum').textContent; while (cur < n) { s.querySelector('.brplus').click(); cur++; } while (cur > n) { s.querySelector('.brminus').click(); cur--; } return cur; }, n);
  const chkb = () => p.evaluate(() => document.querySelector('#sTal .bridge .brcheck').click());
  await setN(br0.w + 1); await chkb(); await sleep(200);
  const bbad = await p.evaluate(() => ({ planks: document.querySelectorAll('#sTal .bridge .brcell.plank').length, built: document.querySelectorAll('#sTal .bridge .brmark.full').length, ov: !document.querySelector('#ov').hidden,
    h: window.LEARN.state().k['a:bridge-measure'].h, msg: document.querySelector('#sTal .bridge .brsay').textContent.replace(/[֑-ׇ]/g, ''), n: document.querySelector('#sTal .bridge .brnum').textContent }));
  ok('#998 bridge: a wrong number builds nothing, says "too long, try again", keeps the number and is noted as a miss', bbad.planks === 0 && bbad.built === 0 && !bbad.ov && /0$/.test(bbad.h) && /ארך מדי/.test(bbad.msg) && /ננסה שוב/.test(bbad.msg) && bbad.n === String(br0.w + 1), JSON.stringify(bbad));
  { const hb = await p.evaluate(() => { const s = document.querySelector('#sTal .bridge'), q = !!s.querySelector('.helpq .helpbtn'); const taps = []; for (let k = 0; k < 3; k++) { const x = s.querySelector('.helpq .helpbtn'); if (x && !x.disabled) x.click(); taps.push(s.querySelector('.brnum').textContent); } return { q, taps, w: window.__bridge.width }; });
    ok('#3157 bridge-measure: one HELP.button; the last tap sets the right number', hb.q && hb.taps[2] === String(hb.w), JSON.stringify(hb)); }
  await setN(br0.w - 1); await chkb(); await sleep(100);
  const bshort = await p.evaluate(() => document.querySelector('#sTal .bridge .brsay').textContent.replace(/[֑-ׇ]/g, ''));
  ok('#998 bridge: too few planks says "too short"', /קצר מדי/.test(bshort), bshort);
  await setN(br0.w);
  const bgood = await p.evaluate(() => { document.querySelector('#sTal .bridge .brcheck').click(); return ({ planks: document.querySelectorAll('#sTal .bridge .brcell.plank').length, built: document.querySelectorAll('#sTal .bridge .brmark.full').length, over: document.querySelectorAll('#sTal .bridge .brhero.over').length, w: window.__bridge.width }); });   // read in the same tick as the click (the fast mode cuts the 2.4 s pause)
  ok('#998 bridge: the right number lays the planks across the gap, the hero crosses and the road mark is built (the world changes)', bgood.planks === bgood.w && bgood.built === 1 && bgood.over === 1, JSON.stringify(bgood));
  await sleep(2600);
  const br2 = await p.evaluate(() => ({ cells: document.querySelectorAll('#sTal .bridge .brgap .brcell').length, w: window.__bridge.width, planks: document.querySelectorAll('#sTal .bridge .brcell.plank').length, built: document.querySelectorAll('#sTal .bridge .brmark.full').length, n: document.querySelector('#sTal .bridge .brnum').textContent, round: window.__bridge.round, over: document.querySelectorAll('#sTal .bridge .brhero.over').length }));
  ok('#998 bridge: the next gap is open (counter back to 0, hero back on the first bank), the road keeps the first built mark', br2.round === 1 && br2.cells === br2.w && br2.planks === 0 && br2.built === 1 && br2.n === '0' && br2.over === 0, JSON.stringify(br2));
  await L.shot(p, { path: L.SHOTDIR + '/bridge-' + L.variant + '.png' });
  for (let k = 0; k < 2; k++) { const w = await p.evaluate(() => window.__bridge.width); await setN(w); await chkb(); await sleep(2700); }
  const bend = await p.evaluate(() => ({ ov: !document.querySelector('#ov').hidden, stars: (window.TAL.S().tl['bridge-measure'] || {}).s | 0, h: window.LEARN.state().k['a:bridge-measure'].h, r: window.LEARN.state().k['a:bridge-measure'].r }));
  ok('#998 bridge: after the 3rd bridge the result card opens; the round is closed in the skill model', bend.ov && bend.stars > 0 && bend.r == null && bend.h === '011', JSON.stringify(bend));
  const blv = await p.evaluate(() => { const LN = window.LEARN, out = []; for (let i = 0; i < 12; i++) { LN.setLevel('a:bridge-measure', 4); document.querySelector('#ov').hidden = true; window.TAL.ACT['bridge-measure'].run(() => {}); out.push(window.__bridge.width); } document.querySelector('#ov').hidden = true; return out; }); await sleep(100);
  ok('#998 bridge: at level 4 the gaps are 8 to 16 squares', blv.every(x => x >= 8 && x <= 16) && new Set(blv).size > 2, JSON.stringify(blv));
  { const hf = await p.evaluate(() => { const s = document.querySelector('#sTal .bridge'), k = window.LEARN.state().k['a:bridge-measure'], h0 = (k && k.h) || ''; const F = window.FRIEND, said = [], oh = F && F.hint; if (oh) F.hint = (t, v) => { said.push(v || t); return oh.call(F, t, v); }; for (let n = 0; n < 3; n++) { const x = s.querySelector('.helpq .helpbtn'), m = said.length; if (x && !x.disabled) x.click(); if (said.length === m) { const b = s.querySelector('.helpq .helpbox'); said.push(b ? b.textContent : ''); } } if (oh) F.hint = oh;
      const h1 = window.LEARN.state().k['a:bridge-measure'].h || '', v = window.FRIEND && window.FRIEND.voiceList ? window.FRIEND.voiceList() : [], BT = window.HELP.BT, txt = window.HELP_TEXTS || [];
      return { h0, h1, said, hc: window.BRIDGE.says()[0], hn: window.BRIDGE.says()[1], voice: txt.length > 0 && [window.BRIDGE.says()[0], window.BRIDGE.says()[1]].every(t => txt.includes(t) && v.includes(BT.clue + ': ' + t) && v.includes(BT.offer + ': ' + t)) }; });
    ok('#3157 bridge-measure: help tapped 3 times on a fresh question, before any wrong check, is noted as a miss', hf.h1 === hf.h0 + '0', JSON.stringify(hf));
    ok('#3157 bridge-measure: help tap 1 says the mission\'s own clue and tap 2 its own narrowing line (not the generic hint)', hf.said.length === 3 && hf.said[0].includes(hf.hc) && hf.said[1].includes(hf.hn), JSON.stringify(hf.said.slice(0, 2)));
    ok('#3157 bridge-measure: the hint lines are in HELP_TEXTS, so pregen makes them in the friend\'s voice with their heading', hf.voice, JSON.stringify(hf)); }
  const bkt = await p.evaluate(() => ({ say: window.BRIDGE.says(), ch: window.TAL.choiceList() })); const NIKUD2 = /[ְ-ׇ]/;
  ok('#998 bridge: every kid sentence is Hebrew with nikud and is in the pregen list', bkt.say.length >= 11 && bkt.say.every(t => NIKUD2.test(t)) && bkt.say.every(t => bkt.ch.includes(t)), bkt.say.filter(t => !NIKUD2.test(t) || !bkt.ch.includes(t)).join(' | '));
  const binb = await p.evaluate(() => ({ b: window.TAL.ACT['bridge-measure'].b.id, pool: window.TAL.dailyPool().includes('bridge-measure') }));
  ok('#998 bridge: it is a mission of the thinking tower and can be picked for the day path', binb.b === 'think' && binb.pool, JSON.stringify(binb));
  await p.evaluate(snap => { const sv = window.OREN.save; document.querySelector('#ov').hidden = true; for (const k of Object.keys(sv)) delete sv[k]; Object.assign(sv, JSON.parse(snap)); window.OREN.persist(); }, brSnap);
  // --- #999 the pizza party (slice 3 of #682): ONE story action, share a pizza evenly, the friends are happy and join the party ---
  const pzSnap = await p.evaluate(() => JSON.stringify(window.OREN.save));
  await p.evaluate(() => { document.querySelector('#ov').hidden = true; const LN = window.LEARN; LN.setLevel('a:pizza-share', 2); window.TAL.ACT['pizza-share'].run(() => {}); }); await sleep(250);
  const pz0 = await p.evaluate(() => { const s = document.querySelector('#sTal .pizza'); if (!s) return null; const z = window.__pizza;
    return { f: z.friends, e: z.each, t: z.total, wedges: s.querySelectorAll('.pzw').length, friends: s.querySelectorAll('.pzfriend').length, checks: s.querySelectorAll('.pzcheck').length,
      btns: s.querySelectorAll('.pzminus,.pzplus').length, gone: s.querySelectorAll('.pzw.gone').length, party: s.querySelectorAll('.pzguest').length, lv: window.LEARN.state().k['a:pizza-share'].l }; });
  ok('#999 pizza: a pizza cut in as many slices as the total, one plate per friend, a - / + counter, one check button, nothing eaten yet', pz0 && pz0.wedges === pz0.t && pz0.t === pz0.f * pz0.e && pz0.friends === pz0.f && pz0.checks === 1 && pz0.btns === 2 && pz0.gone === 0 && pz0.party === 0, JSON.stringify(pz0));
  ok('#999 pizza: the numbers come from the skill model (level 2: 2 to 3 friends, 2 to 4 slices each)', pz0 && pz0.lv === 2 && pz0.f >= 2 && pz0.f <= 3 && pz0.e >= 2 && pz0.e <= 4, JSON.stringify(pz0));
  const setP = n => p.evaluate(n => { const s = document.querySelector('#sTal .pizza'); let cur = +s.querySelector('.pznum').textContent; while (cur < n) { s.querySelector('.pzplus').click(); cur++; } while (cur > n) { s.querySelector('.pzminus').click(); cur--; } return cur; }, n);
  const chkp = () => p.evaluate(() => document.querySelector('#sTal .pizza .pzcheck').click());
  await setP(pz0.e - 1); const pzLive = await p.evaluate(() => ({ gone: document.querySelectorAll('#sTal .pizza .pzw.gone').length, minis: [...document.querySelectorAll('#sTal .pizza .pzplate')].map(x => x.querySelectorAll('.pzmini').length) }));
  ok('#999 pizza: setting the number puts that many slices on every plate and takes them off the pizza', pzLive.gone === (pz0.e - 1) * pz0.f && pzLive.minis.length === pz0.f && pzLive.minis.every(n => n === pz0.e - 1), JSON.stringify(pzLive));
  { const all = await setP(0) === 0 && await setP(pz0.e + 3) >= 0 && await p.evaluate(() => { const s = document.querySelector('#sTal .pizza'), w = s.querySelectorAll('.pzw'); return { gone: s.querySelectorAll('.pzw.gone').length, n: w.length, base: getComputedStyle(s.querySelector('.pzbase')).opacity }; });
    ok('#3157 pizza: when every slice has left, the base is hidden too, so the emptied pizza does not read as a whole one', all.gone < all.n || +all.base < 0.3, JSON.stringify(all)); await setP(pz0.e - 1); }
  await chkp(); await sleep(200);
  const pzBad = await p.evaluate(() => ({ happy: document.querySelectorAll('#sTal .pizza .pzfriend.happy').length, party: document.querySelectorAll('#sTal .pizza .pzguest').length, ov: !document.querySelector('#ov').hidden,
    h: window.LEARN.state().k['a:pizza-share'].h, msg: document.querySelector('#sTal .pizza .pzsay').textContent.replace(/[֑-ׇ]/g, ''), n: document.querySelector('#sTal .pizza .pznum').textContent }));
  ok('#999 pizza: too few slices builds nothing, says "slices are left, try again", keeps the number and is noted as a miss', pzBad.happy === 0 && pzBad.party === 0 && !pzBad.ov && /0$/.test(pzBad.h) && /נשארו פרוסות/.test(pzBad.msg) && /ננסה שוב/.test(pzBad.msg) && pzBad.n === String(pz0.e - 1), JSON.stringify(pzBad));
  { const hp = await p.evaluate(() => { const s = document.querySelector('#sTal .pizza'), q = !!s.querySelector('.helpq .helpbtn'); const taps = []; for (let k = 0; k < 3; k++) { const x = s.querySelector('.helpq .helpbtn'); if (x && !x.disabled) x.click(); taps.push(s.querySelector('.pznum').textContent); } return { q, taps, e: window.__pizza.each }; });
    ok('#3157 pizza-share: one HELP.button; the last tap sets the right number', hp.q && hp.taps[2] === String(hp.e), JSON.stringify(hp)); }
  await setP(pz0.e + 1); await chkp(); await sleep(100);
  const pzMore = await p.evaluate(() => document.querySelector('#sTal .pizza .pzsay').textContent.replace(/[֑-ׇ]/g, ''));
  ok('#999 pizza: too many slices says "not enough slices"', /אין מספיק פרוסות/.test(pzMore), pzMore);
  await setP(pz0.e);
  const pzGood = await p.evaluate(() => { document.querySelector('#sTal .pizza .pzcheck').click(); return ({ happy: document.querySelectorAll('#sTal .pizza .pzfriend.happy').length, party: document.querySelectorAll('#sTal .pizza .pzguest').length, gone: document.querySelectorAll('#sTal .pizza .pzw.gone').length, wedges: document.querySelectorAll('#sTal .pizza .pzw').length, f: window.__pizza.friends }); });   // read in the same tick as the click (the fast mode cuts the 2.4 s pause)
  ok('#999 pizza: the right number empties the pizza, every friend is happy and joins the party row (the world changes)', pzGood.happy === pzGood.f && pzGood.party === pzGood.f && pzGood.gone === pzGood.wedges, JSON.stringify(pzGood));
  await sleep(2600);
  const pz2 = await p.evaluate(() => { const z = window.__pizza; return { round: z.round, wedges: document.querySelectorAll('#sTal .pizza .pzw').length, t: z.total, gone: document.querySelectorAll('#sTal .pizza .pzw.gone').length, happy: document.querySelectorAll('#sTal .pizza .pzfriend.happy').length, n: document.querySelector('#sTal .pizza .pznum').textContent, party: document.querySelectorAll('#sTal .pizza .pzguest').length }; });
  ok('#999 pizza: the next pizza is whole (counter back to 0), the party row keeps the first friends', pz2.round === 1 && pz2.wedges === pz2.t && pz2.gone === 0 && pz2.happy === 0 && pz2.n === '0' && pz2.party === pz0.f, JSON.stringify(pz2));
  await L.shot(p, { path: L.SHOTDIR + '/pizza-' + L.variant + '.png' });
  for (let k = 0; k < 2; k++) { const e = await p.evaluate(() => window.__pizza.each); await setP(e); await chkp(); await sleep(2700); }
  const pzEnd = await p.evaluate(() => ({ ov: !document.querySelector('#ov').hidden, stars: (window.TAL.S().tl['pizza-share'] || {}).s | 0, h: window.LEARN.state().k['a:pizza-share'].h, r: window.LEARN.state().k['a:pizza-share'].r }));
  ok('#999 pizza: after the 3rd pizza the result card opens; the round is closed in the skill model', pzEnd.ov && pzEnd.stars > 0 && pzEnd.r == null && pzEnd.h === '011', JSON.stringify(pzEnd));
  const pzLv = await p.evaluate(() => { const LN = window.LEARN, out = []; for (let i = 0; i < 12; i++) { LN.setLevel('a:pizza-share', 5); document.querySelector('#ov').hidden = true; window.TAL.ACT['pizza-share'].run(() => {}); out.push(window.__pizza.pairs); } document.querySelector('#ov').hidden = true; return out; }); await sleep(100);
  ok('#999 pizza: at level 5 there are 4 to 6 friends and 3 to 4 slices each, three different pairs per round', pzLv.every(r => r.length === 3 && new Set(r.map(x => x.f + 'x' + x.e)).size === 3 && r.every(x => x.f >= 4 && x.f <= 6 && x.e >= 3 && x.e <= 4)), JSON.stringify(pzLv[0]));
  { const hf = await p.evaluate(() => { const s = document.querySelector('#sTal .pizza'), k = window.LEARN.state().k['a:pizza-share'], h0 = (k && k.h) || ''; const F = window.FRIEND, said = [], oh = F && F.hint; if (oh) F.hint = (t, v) => { said.push(v || t); return oh.call(F, t, v); }; for (let n = 0; n < 3; n++) { const x = s.querySelector('.helpq .helpbtn'), m = said.length; if (x && !x.disabled) x.click(); if (said.length === m) { const b = s.querySelector('.helpq .helpbox'); said.push(b ? b.textContent : ''); } } if (oh) F.hint = oh;
      const h1 = window.LEARN.state().k['a:pizza-share'].h || '', v = window.FRIEND && window.FRIEND.voiceList ? window.FRIEND.voiceList() : [], BT = window.HELP.BT, txt = window.HELP_TEXTS || [];
      return { h0, h1, said, hc: window.PIZZA.says()[0], hn: window.PIZZA.says()[1], voice: txt.length > 0 && [window.PIZZA.says()[0], window.PIZZA.says()[1]].every(t => txt.includes(t) && v.includes(BT.clue + ': ' + t) && v.includes(BT.offer + ': ' + t)) }; });
    ok('#3157 pizza-share: help tapped 3 times on a fresh question, before any wrong check, is noted as a miss', hf.h1 === hf.h0 + '0', JSON.stringify(hf));
    ok('#3157 pizza-share: help tap 1 says the mission\'s own clue and tap 2 its own narrowing line (not the generic hint)', hf.said.length === 3 && hf.said[0].includes(hf.hc) && hf.said[1].includes(hf.hn), JSON.stringify(hf.said.slice(0, 2)));
    ok('#3157 pizza-share: the hint lines are in HELP_TEXTS, so pregen makes them in the friend\'s voice with their heading', hf.voice, JSON.stringify(hf)); }
  const pzSay = await p.evaluate(() => ({ say: window.PIZZA.says(), ch: window.TAL.choiceList() })); const NIKUD3 = /[ְ-ׇ]/;
  ok('#999 pizza: every kid sentence (also with each possible number) is Hebrew with nikud and is in the pregen list', pzSay.say.length >= 20 && pzSay.say.every(t => NIKUD3.test(t)) && pzSay.say.every(t => pzSay.ch.includes(t)) && pzSay.ch.includes('בַּפִּיצָה יֵשׁ 24 פְּרוּסוֹת.') && pzSay.ch.includes('וְיֵשׁ 6 חֲבֵרִים.'), pzSay.say.filter(t => !NIKUD3.test(t) || !pzSay.ch.includes(t)).join(' | '));
  const pzInb = await p.evaluate(() => ({ b: window.TAL.ACT['pizza-share'].b.id, pool: window.TAL.dailyPool().includes('pizza-share') }));
  ok('#999 pizza: it is a mission of the thinking tower and can be picked for the day path', pzInb.b === 'think' && pzInb.pool, JSON.stringify(pzInb));
  await p.evaluate(snap => { const sv = window.OREN.save; document.querySelector('#ov').hidden = true; for (const k of Object.keys(sv)) delete sv[k]; Object.assign(sv, JSON.parse(snap)); window.OREN.persist(); }, pzSnap);
  // --- #415 a wrong number: the hint is about that exact mistake (typed answer and a bubble choice); unknown → the usual hint ---
  const typed = async (q, lv, keys) => { await p.evaluate(([q, lv]) => { const O = window.__oren4; O.playLevel(O.ALLLV.find(l => l.id === lv), [q]); }, [q, lv]); await sleep(150);
    await p.keyboard.type(keys); await p.keyboard.press('Enter'); await sleep(60);
    return p.evaluate(() => { const O = window.__oren4, h = document.querySelector('#hint'); return { mk: O.play.mk || null, hint: h.hidden ? '' : h.textContent, clue: O.hintHTML(O.play.qs[0], 1).replace(/<[^>]+>/g, ' '), tries: O.play.tries }; }); };
  const Q = (l, op, r) => { const res = op === '+' ? l + r : l - r; return { k: 'bin', l, op, r, res, miss: 'res', ans: res }; };
  const k1 = await typed(Q(13, '−', 5), 'sub-2-1', '18');
  ok('#415 13 − 5, typed 18 (added): the hint and the clue say "you added, this is subtraction"', k1.tries === 1 && k1.mk === 'op' && /חִבַּרְתָּ/.test(k1.hint) && /חִבַּרְתָּ/.test(k1.clue), JSON.stringify(k1));
  const k2 = await typed(Q(34, '+', 20), 'add-6-1', '45');
  ok('#415 34 + 20, typed 45: swapped digits', k2.mk === 'swap' && /הִתְהַפְּכוּ/.test(k2.hint), JSON.stringify(k2));
  const k3 = await typed(Q(34, '+', 20), 'add-6-1', '64');
  ok('#415 34 + 20, typed 64: off by ten', k3.mk === 'ten' && /הָעֲשָׂרוֹת/.test(k3.hint), JSON.stringify(k3));
  const k4 = await typed(Q(7, '+', 5), 'add-0-1', '20');
  ok('#415 7 + 5, typed 20: no known mistake → the usual hint (no mistake line)', k4.tries === 1 && k4.mk === null && !/טָעִיתָ|הִתְהַפְּכוּ|חִבַּרְתָּ|הָאֲחָדוֹת נְכוֹנוֹת/.test(k4.hint + k4.clue), JSON.stringify(k4));
  await p.evaluate(() => { const O = window.__oren4, q = { k: 'bin', l: 7, op: '+', r: 5, res: 12, miss: 'res', ans: 12 }; O.playLevel(O.ALLLV.find(l => l.id === 'add-3-1'), [q]); });
  await sleep(150);
  const k5b = await p.evaluate(() => { const O = window.__oren4, P = O.play; if (!P.choice) return { noChoice: true }; const i = P.choice.opts.findIndex(o => Math.abs(+o - 12) === 1); P.choice.row.children[i].click();
    const h = document.querySelector('#hint'); return { mk: P.mk, hint: h.hidden ? '' : h.textContent, tries: P.tries }; });
  ok('#415 a bubble choice one away from the answer: "off by one"', k5b.tries === 1 && k5b.mk === 'one' && /עוֹד צַעַד אֶחָד/.test(k5b.hint), JSON.stringify(k5b));
  // --- world: one big continue button, path from the right ---
  await p.evaluate(() => { const O = window.OREN; O.save.story['num-in'] = 1; O.save.s = {}; O.showWorld(O.WORLDS[0]); }); await sleep(200);
  const w = await p.evaluate(() => { const n = [...document.querySelectorAll('#sWorld .pnode')]; return { big: document.querySelectorAll('#sWorld .bigbtn').length, cur: n.findIndex(x => x.classList.contains('cur')),
    rtl: n[0].getBoundingClientRect().left > n[1].getBoundingClientRect().left, kl: n[0].querySelector('.kl').textContent }; });
  ok('world: one big button, first node current and on the right, kind label', w.big === 1 && w.cur === 0 && w.rtl && /לוֹמְדִים/.test(w.kl), JSON.stringify(w));
  await p.evaluate(() => document.querySelectorAll('#sWorld .pnode')[4].click()); await sleep(100);
  ok('world: a future node does not start', await p.evaluate(() => !document.querySelector('#sWorld').hidden));
  // --- home: one main action; doors inside "something else"; path icons not buttons ---
  await p.evaluate(() => { const T = window.TAL; T.S().coach = { tour: 1 }; T.chooseDay('math'); window.OREN.showMap(); }); await sleep(300);
  const hm = await p.evaluate(() => ({ big: document.querySelectorAll('#sHome .bigbtn').length, doors: document.querySelectorAll('#sHome .door').length, stepBtns: document.querySelectorAll('#sHome .lmap button,#sHome .lmap .lvl[role=button]:not(.lock):not(.cur)').length, more: !!document.querySelector('#sHome .dmore') }));
  ok('home: one big button, no doors, level map: no step buttons (#677; a locked level only explains, #996), "something else"', hm.big === 1 && hm.doors === 0 && hm.stepBtns === 0 && hm.more, JSON.stringify(hm));
  await p.evaluate(() => { window.TAL.dailyEnsure().f2 = 1; }); /* #1019: the first tap of the day is two big pictures; this checks the list */
  await p.locator('#sHome .dmore').click(); await sleep(200);
  ok('"something else" has no round doors (#1002), the arcade is a tile', await p.evaluate(() => document.querySelectorAll('#sTal .door').length === 0 && [...document.querySelectorAll('#sTal .dcard b')].some(b => b.textContent.includes('אַרְקֵייד'))));
  // --- coach: remembered after a reload ---
  await p.evaluate(() => { const T = window.TAL; T.S().coach = { tour: 1 }; window.OREN.persist(); window.__fast = false; window.OREN.showMap(); }); await sleep(1500);
  ok('home coach shows once', await p.locator('.coach').count() === 1);
  await p.reload(); await p.waitForFunction(() => window.TAL && window.OREN); await p.evaluate(() => { window.__fast = false; window.OREN.showMap(); }); await sleep(1500);
  ok('coach remembered after reload (not shown again)', await p.locator('.coach').count() === 0 && await p.locator('.tour').count() === 0);
  ok('coach bubble never blocks taps', await p.evaluate(() => { const c = document.createElement('div'); c.className = 'coach'; c.innerHTML = '<div class="cbub">x</div>'; document.body.appendChild(c); const v = getComputedStyle(c.firstChild).pointerEvents; c.remove(); return v === 'none'; }));
  await p.evaluate(() => { window.__fast = true; });
  // --- parent sandbox: no tour, no intros; progress kept between entries ---
  await p.evaluate(() => { window.OREN.parentPlay(true); window.__fast = false; window.OREN.showMap(); }); await sleep(1500);
  ok('parent sandbox: no tour, no coach', await p.locator('.tour').count() === 0 && await p.locator('.coach').count() === 0 && await p.evaluate(() => window.OREN.save.coach.tour === 1));
  await p.evaluate(() => { window.__fast = true; window.OREN.save.gems = 123; window.OREN.persist(); window.OREN.parentPlay(false); window.OREN.parentPlay(true); });
  ok('parent sandbox keeps its progress', await p.evaluate(() => window.OREN.save.gems === 123));
  await p.evaluate(() => window.OREN.parentPlay(false));
  // --- one companion: the studio pet; an old profile animal wins once ---
  const cp = await p.evaluate(() => { const O = window.OREN, T = window.TAL; O.save.av.pet = 'cat'; delete O.save.petMig; T.S().prof = { an: 'owl', col: '#3a8fc4', love: 'art' }; const s = T.friend(); return { pet: O.save.av.pet, same: s === O.PET().s() }; });
  ok('companion: profile animal migrates to the studio pet', cp.pet === 'owl' && cp.same, JSON.stringify(cp));
  await p.evaluate(() => { const T = window.TAL; T.S().prof = { col: '#3a8fc4', love: 'art' }; delete T.S().prof; T.profile(() => {}); }); await sleep(150);
  ok('profile does not ask for an animal', await p.evaluate(() => !/חַיָּה/.test(document.querySelector('#sTal').textContent)));
  // --- parent "today": compact ---
  await p.evaluate(() => { window.TAL.parentPanel('time'); }); await sleep(200);
  const pt = await p.evaluate(() => { const s = document.querySelector('#sPar .pbody .psec'); const row = null;
    return { h: s.querySelector('h3').textContent, big: [...s.querySelectorAll('.pbig .bigbtn')].map(x => x.textContent.trim()), vis: [...s.querySelectorAll('.pchip')].filter(x => x.checkVisibility()).length,
      rowBtns: row ? [...row.querySelectorAll('button')].filter(x => x.offsetParent).map(x => x.textContent) : [], gems: getComputedStyle(document.querySelector('#gemc')).display }; });
  /* #359: the mission rows live on the day view ("plan ahead"): one ✕ per row, the rest behind a tap */
  const rb = await p.evaluate(() => { const T = window.TAL, d = T.dailyEnsure(); if (!d.t.length) { d.t = ['math', T.dailyPool()[0]]; d.done = [0, 0]; } T.parentPanel('day');
    const row = document.querySelector('#sPar .pdplan'); const r = row ? [...row.querySelectorAll('button')].filter(x => x.offsetParent).map(x => x.textContent) : []; return r; });
  ok('parent today: status + the minutes stepper (− N +) and one big button, the rest folded (#658)', pt.h === '⏱️ היום' && pt.big.join('|') === 'יש לו עוד 5 דק׳' && pt.vis === 2, JSON.stringify(pt));
  ok('parent day view: a mission row shows only ✕', rb.length === 1 && rb[0] === '✕', JSON.stringify(rb));
  ok('parent panel hides the kid gems', pt.gems === 'none');
  await p.locator('#sPar .tdrow').first().click(); await sleep(100);
  ok('tap a mission row: more options', await p.evaluate(() => [...document.querySelectorAll('#sPar .tdrow')[0].querySelectorAll('.tdmore .pchip')].some(x => x.offsetParent)));
  // --- back: in-game ‹ and the browser back go to the previous screen ---
  { const q = await ctx.newPage(); q.on('pageerror', e => errs.push(e.message)); await q.goto(L.URL); await q.waitForFunction(() => window.TAL && window.OREN); await L.noCoach(q);
  await q.evaluate(() => { const O = window.OREN; O.save.story.intro = 1; window.TAL.S().prof = { col: '#3a8fc4', love: 'art' }; O.showMap(); }); await sleep(100); await q.mouse.click(5, 300);
  const p0 = p; p = q;
  await p.evaluate(() => window.OREN.kingdom()); await sleep(100); await p.locator('.kmine .tool').first().click(); await sleep(150);
  ok('kingdom → my hero', await p.evaluate(() => !document.querySelector('#sStudio').hidden));
  await p.keyboard.press('Shift'); await p.evaluate(() => history.back()); await sleep(300);
  ok('browser back: hero → kingdom', await p.evaluate(() => !document.querySelector('#sKing').hidden));
  await p.keyboard.press('Shift'); await p.evaluate(() => history.back()); await sleep(300);
  ok('browser back: kingdom → home', await p.evaluate(() => !document.querySelector('#sHome').hidden));
  await p.keyboard.press('Shift'); await p.evaluate(() => history.back()); await sleep(300);
  ok('browser back at home: stays in the game', await p.evaluate(() => !document.querySelector('#sHome').hidden && /t\.html/.test(location.href)));
  p = p0; }
  ok('no page errors', !errs.length, errs.join(' | '));
  L.finish('qa-fix-' + L.variant, res);
})().catch(e => { console.log('FAIL crashed — ' + e.message); console.log('RESULT qa-fix 0 1'); process.exitCode = 1; })
  .finally(() => b && b.close()); // #574: always close the browser, so a failing run exits on its own (no 120 s hang)
