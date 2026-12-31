// Chess thinking games, packet 4 (#2390): "compare two boards that differ by one piece" and "replay one teachable position after a game, no ranking".
// Part A (node, synthetic positions): diffSquares() finds the one changed square; every compare pair differs by exactly one piece; teachOf() turns a game review into a replay position.
// Part B (browser): the compare lesson (tap the changed square on the right board, soft wrong answer), the replay screen (one board, one button, no stars, gems or score words, the
//   friend's idea shown as an arrow after the kid's try), the replay is offered only after a game left one, every screen has Back and voice and fits the screen (walk.js, #745).
// #2462: + the step before the queen mate and the stalemate-trap lesson (+ the cstale event).
// #2463: + the map moves on after FAIL_MAX honest tries on one lesson and brings it back on a later day (node, synthetic profile + fake dates; browser: the map's next stone).
// Usage: node tests/chess6.test.js [desktop|phone]
const { chromium } = require('playwright');
const L = require('./lib.js');
const W = require('./walk.js');
const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
const E = require('../chess.js');
const hebBad = t => (t.match(/[א-תְ-ׇ]+/g) || []).some(w => (w.match(/[א-ת]/g) || []).length > 1 && !/[ְ-ׇ]/.test(w));

// ---- A. the engine side ----
const a = E.fromFEN('4k3/8/8/8/3p4/2N5/8/4K3 w - -'), b = E.fromFEN('4k3/8/8/8/3p4/8/8/4K3 w - -'), same = E.fromFEN('4k3/8/8/8/3p4/2N5/8/4K3 w - -');
ok('diffSquares: one missing piece = that one square; equal boards = none', E.diffSquares(a, b).map(E.sqName).join() === 'c3' && E.diffSquares(a, same).length === 0, E.diffSquares(a, b).join());
ok('diffSquares: a piece of another kind on the same square counts as the one difference', E.diffSquares(a, E.fromFEN('4k3/8/8/8/3p4/2B5/8/4K3 w - -')).map(E.sqName).join() === 'c3');
ok('compare pairs: at least 3, every pair differs by exactly one square, both boards are real positions', E.COMPARE.length >= 3 && E.COMPARE.every(z => { const x = E.fromFEN(z.a), y = E.fromFEN(z.b); return E.diffSquares(x, y).length === 1 && E.diffSquares(x, y)[0] === E.sqOf(z.sq) && x.b.filter(p => p === 'K').length === 1 && y.b.filter(p => p === 'K').length === 1; }));
{ const p = E.fromFEN('4k3/8/8/3q4/8/8/3R4/4K3 w - -'), poor = E.legal(p).find(m => E.sqName(m.f) === 'e1' && E.sqName(m.t) === 'f1');
  const rv = E.gameReview([{ p, m: poor }]), t = E.teachOf(rv);
  ok('teachOf: a game with a clearly better move gives that position (start of the move) and the better move', !!t && t.fen === E.toFEN(p) && E.legal(p).some(m => m.f === t.f && m.t === t.t) && !('score' in t) && !('rank' in t), JSON.stringify(t));
  ok('teachOf: a game with nothing to teach gives nothing', E.teachOf({ best: null, next: null }) === null); }

// ---- A3. #3128 the rook mate gets a small step before it, led to after two low-star runs ----
{ ok('#3128 the pure rule: two weak finishes of chess-rmate lead to chess-rstep; fewer or a good finish do not', E.leadsTo({ fl: { 'chess-rmate': 2 } }) === 'chess-rstep' && !E.leadsTo({ fl: { 'chess-rmate': 1 } }) && !E.leadsTo({}), JSON.stringify([E.leadsTo({ fl: { 'chess-rmate': 2 } }), E.leadsTo({})]));
  const pf = { tl: {} }; E.tryNote(pf, 'chess-rmate', 1, '2026-12-05'); E.tryNote(pf, 'chess-rmate', 0, '2026-12-05');
  ok('#3128 two real weak runs recorded by tryNote lead to the step', E.leadsTo(pf) === 'chess-rstep', JSON.stringify(pf));
  const q = { tl: {} }; E.tryNote(q, 'chess-rmate', 1, '2026-12-05'); E.tryNote(q, 'chess-rmate', 2, '2026-12-05'); E.tryNote(q, 'chess-rmate', 1, '2026-12-05');
  ok('#3128 a 2-star run before the step is earned starts the count again', !E.leadsTo(q), JSON.stringify(q)); }

// ---- A4. #6724 once earned, the small step stays offered: past FAIL_MAX and on later days (synthetic profile, fake dates) ----
{ const pf = { tl: {} }, R = 'chess-rmate', to = () => E.leadsTo(pf) === 'chess-rstep';
  E.tryNote(pf, R, 1, '2026-12-05'); E.tryNote(pf, R, 1, '2026-12-05'); E.tryNote(pf, R, 1, '2026-12-05');
  ok('#6724 the weak finish that reaches FAIL_MAX keeps the small step offered', to(), JSON.stringify(pf));
  E.tryNote(pf, R, 1, '2026-12-06');
  ok('#6724 a weak finish on a later day keeps it offered', to(), JSON.stringify(pf));
  const old = { tl: {}, fl: { [R]: 0 }, sk: { [R]: '2026-12-01' } };
  ok('#6724 a saved profile that was already put aside (count back at zero) also gets the small step', E.leadsTo(old) === 'chess-rstep');
  E.tryNote(old, R, 1, '2026-12-06');
  ok('#6724 and keeps it after the next weak finish', E.leadsTo(old) === 'chess-rstep', JSON.stringify(old));
  const g = { tl: {}, rs: { fen: '4k3/8/8/8/8/8/8/4K3 w - -', n: 4 } }, keep = JSON.stringify(g.rs);
  ok('#6724 a saved friend game alone earns nothing', !E.leadsTo(g));
  E.tryNote(g, R, 1, '2026-12-05'); E.tryNote(g, R, 1, '2026-12-05'); E.tryNote(g, R, 1, '2026-12-05');
  ok('#6724 weak finishes never touch the saved friend game', JSON.stringify(g.rs) === keep, JSON.stringify(g));
  E.tryNote(g, R, 3, '2026-12-06');
  ok('#6724 nor does a good finish, and passing the rook mate itself keeps the earned small step', JSON.stringify(g.rs) === keep && E.leadsTo(g) === 'chess-rstep', JSON.stringify(g)); }

// ---- A2. #2463 the map moves on after a few honest tries ----
{ const pf = { tl: {} }, d1 = '2026-12-05', d2 = '2026-12-06';
  ok('#2463 the rule is one plain constant: 3 tries', E.FAIL_MAX === 3);
  E.tryNote(pf, 'chess-check', 1, d1); E.tryNote(pf, 'chess-check', 1, d1);
  ok('#2463 two failed tries: the lesson is still the one to do', !E.easedOn(pf, 'chess-check', d1));
  E.tryNote(pf, 'chess-check', 1, d1);
  ok('#2463 the third failed try puts the lesson aside for that day', E.easedOn(pf, 'chess-check', d1) && !E.easedOn(pf, 'chess-mate', d1));
  ok('#2463 on a later day the lesson comes back, with fresh tries', !E.easedOn(pf, 'chess-check', d2) && (pf.fl['chess-check'] | 0) === 0);
  E.tryNote(pf, 'chess-check', 2, d2); E.tryNote(pf, 'chess-mate', 1, d2); E.tryNote(pf, 'chess-mate', 3, d2); E.tryNote(pf, 'chess-mate', 1, d2); E.tryNote(pf, 'chess-mate', 1, d2);
  ok('#2463 a good try (2+ stars) starts the count again', !E.easedOn(pf, 'chess-mate', d2) && !E.easedOn(pf, 'chess-check', d2)); }

(async () => {
  const br = await chromium.launch(); const ctx = await br.newContext(L.VIEWPORT);
  await ctx.addInitScript(() => { try { localStorage.clear(); } catch (e) {} window.__fast = true; window.__noFamily = true; });
  const p = await ctx.newPage(); const errs = []; p.on('pageerror', e => errs.push(e.message));
  await p.goto(L.URL); await L.noCoach(p);
  await p.evaluate(() => { const O = window.OREN; O.save.story.intro = 1; O.save.set = { brk: 0, hide: {} }; window.CHESS.unlockAll(); window.__backs = 0; });
  const open = id => p.evaluate(id => { document.querySelector('#ov').hidden = true; window.OREN.sayNow = ''; window.CHESS.COACHED.length = 0; window.TAL.ACT[id].run(() => { window.__backs++; }); }, id);
  const rule = async id => { const r = await p.evaluate(() => { const bk = document.querySelector('#btnBack'); const r = bk && bk.getBoundingClientRect();
      const bs = [...document.querySelectorAll('#sTal .czb')].map(c => { const q = c.getBoundingClientRect(); return q.left >= -1 && q.right <= innerWidth + 1 && q.bottom <= innerHeight + 1; });
      return { back: !!bk && !bk.hidden && r.width > 0, say: String(window.OREN.sayNow || '') || (window.CHESS.COACHED.length ? 'coach' : ''), fit: bs.every(x => x), sw: document.documentElement.scrollWidth <= innerWidth + 1 }; });
    const bad = []; if (!r.back) bad.push('no Back button'); if (!r.say.trim()) bad.push('nothing spoken'); if (!r.fit) bad.push('board outside the screen'); if (!r.sw) bad.push('horizontal scroll'); return bad.length ? bad.join(' + ') : true; };

  // ---- B1. compare ----
  const cmp = await p.evaluate(() => { const a = window.TAL.ACT['chess-compare']; return { has: !!a, isl: window.CHESS.ISL[3].ids.join(), noMenu: a && a.noMenu, texts: [a.name, ...Object.values(window.CHESS.CMP_TXT)] }; });
  ok('compare: a step on the games island, off the menu, kid text with nikud and no digits', cmp.has && cmp.isl.includes('chess-compare') && cmp.noMenu && cmp.texts.every(t => typeof t === 'string' && t && !/\d/.test(t) && !hebBad(t)), JSON.stringify(cmp));
  await open('chess-compare'); await L.sleep(300);
  const c1 = await p.evaluate(() => { const c = window.CHESS.cur; return { boards: document.querySelectorAll('#sTal .czb').length, btns: document.querySelectorAll('#sTal .bigbtn').length, kind: c && c.cmp }; });
  ok('compare: two boards on one screen, no extra button, a timer-free question', c1.boards === 2 && c1.btns === 0 && c1.kind === 'compare', JSON.stringify(c1));
  const wr = await p.evaluate(async () => { const c = window.CHESS.cur; const bad = [...c.right.querySelectorAll('.cq')].find(q => +q.dataset.s !== c.sq); bad.click(); await new Promise(r => setTimeout(r, 200)); return { msg: document.querySelector('#sTal .czmsg').textContent, ov: !document.querySelector('#ov').hidden, still: window.CHESS.cur.cmp === 'compare' }; });
  ok('compare: a wrong square is soft (text, no failure screen, the question stays)', wr.still && !wr.ov && !/לא נכון|טעית|שגיאה/.test(wr.msg) && wr.msg.length > 3, JSON.stringify(wr));
  const all = await p.evaluate(async () => { const C = window.CHESS; const seen = []; for (let k = 0; k < 3 && C.cur && C.cur.cmp; k++) { const c = C.cur; seen.push(C.ENG.sqName(c.sq)); c.solve(); await new Promise(r => setTimeout(r, 400)); } return { seen, ov: !document.querySelector('#ov').hidden }; });
  for (let k = 0; k < 60 && !(await p.evaluate(() => !document.querySelector('#ov').hidden)); k++) await L.sleep(100);
  ok('compare: tapping the changed square on each pair finishes the lesson with a result card', all.seen.length === 3 && await p.evaluate(() => !document.querySelector('#ov').hidden && (window.TAL.S().tl['chess-compare'] || {}).n >= 1), JSON.stringify(all));

  // ---- B2. replay ----
  await p.evaluate(() => { const C = window.CHESS; delete C.ST().tp; });
  ok('replay: not offered when no game left a teachable position', await p.evaluate(() => !window.TAL.ACT['chess-replay'].avail()));
  await p.evaluate(() => { const C = window.CHESS; C.ST().tp = { fen: '4k3/8/8/3q4/8/8/3R4/4K3 w - -', f: C.ENG.sqOf('d2'), t: C.ENG.sqOf('d5') }; });
  const rp = await p.evaluate(() => { const a = window.TAL.ACT['chess-replay']; return { open: a.avail(), isl: window.CHESS.ISL[3].ids.join(), noMenu: a.noMenu, texts: [a.name, ...Object.values(window.CHESS.RPL_TXT)] }; });
  ok('replay: offered after a game left a position; kid text with nikud and no digits, none of rank/score words', rp.open && rp.isl.includes('chess-replay') && rp.noMenu && rp.texts.every(t => typeof t === 'string' && t && !/\d/.test(t) && !hebBad(t) && !/נִקּוּד|מָקוֹם רִאשׁוֹן|דֵּרוּג|נְקֻדּוֹת|כּוֹכָבִים/.test(t)), JSON.stringify(rp));
  const before = await p.evaluate(() => ({ g: window.OREN.save.gems | 0, n: (window.TAL.S().tl['chess-replay'] || {}).n | 0 }));
  await open('chess-replay'); await L.sleep(300);
  const r1 = await p.evaluate(() => ({ boards: document.querySelectorAll('#sTal .czb').length, btns: document.querySelectorAll('#sTal .bigbtn').length, arrows: document.querySelectorAll('#sTal .czarrow').length, text: document.querySelector('#sTal').textContent }));
  ok('replay: one board, no button before the try, no arrow yet, no number or score on the screen', r1.boards === 1 && r1.btns === 0 && r1.arrows === 0 && !/\d/.test(r1.text.replace(/[a-h]\d/g, '')), JSON.stringify({ ...r1, text: r1.text.slice(0, 60) }));
  const r2 = await p.evaluate(async () => { const c = window.CHESS.cur, E = window.CHESS.ENG; const m = E.legal(c.pos).find(x => E.sqName(x.f) === 'e1' && E.sqName(x.t) === 'f1'); c.play(m); await new Promise(r => setTimeout(r, 400));
    return { arrows: document.querySelectorAll('#sTal .czarrow').length, btns: document.querySelectorAll('#sTal .bigbtn').length, msg: document.querySelector('#sTal .czmsg').textContent }; });
  ok('replay: after the kid\'s try the friend\'s idea shows as one arrow and one Continue button, kind text', r2.arrows === 1 && r2.btns === 1 && r2.msg.length > 3 && !/לא נכון|טעית|שגיאה/.test(r2.msg), JSON.stringify(r2));
  const fin = await p.evaluate(async () => { const n0 = window.__backs; document.querySelector('#sTal .bigbtn').click(); await new Promise(r => setTimeout(r, 300)); return { backs: window.__backs - n0, ov: !document.querySelector('#ov').hidden, tp: !!window.CHESS.ST().tp, g: window.OREN.save.gems | 0, n: (window.TAL.S().tl['chess-replay'] || {}).n | 0 }; });
  ok('replay: Continue goes back, no result card, no stars or gems, the position is used up', fin.backs === 1 && !fin.ov && !fin.tp && fin.g === before.g && fin.n === before.n, JSON.stringify({ fin, before }));
  await p.evaluate(() => { const C = window.CHESS; C.ST().tp = { fen: '4k3/8/8/3q4/8/8/3R4/4K3 w - -', f: C.ENG.sqOf('d2'), t: C.ENG.sqOf('d5') }; });
  await open('chess-replay'); await L.sleep(300);
  const r3 = await p.evaluate(async () => { const c = window.CHESS.cur, E = window.CHESS.ENG; c.play(E.legal(c.pos).find(x => E.sqName(x.f) === 'd2' && E.sqName(x.t) === 'd5')); await new Promise(r => setTimeout(r, 300)); return { msg: document.querySelector('#sTal .czmsg').textContent, arrows: document.querySelectorAll('#sTal .czarrow').length }; });
  ok('replay: playing the friend\'s idea is praised, no arrow needed', /יָפֶה/.test(r3.msg) && r3.arrows === 0, JSON.stringify(r3));

  // ---- B3. a game that ends leaves its teachable position (the normal game) ----
  const sv = await p.evaluate(async () => { const C = window.CHESS; delete C.ST().tp; const t = C.teachOf({ next: { r: { p: C.ENG.fromFEN('4k3/8/8/3q4/8/8/3R4/4K3 w - -'), m: {} }, better: { f: C.ENG.sqOf('d2'), t: C.ENG.sqOf('d5') } } }); C.ST().tp = t; return { ok: !!window.TAL.ACT['chess-replay'].avail(), t }; });
  ok('a position from teachOf is what the replay step reads', sv.ok, JSON.stringify(sv.t));

  // ---- B4. every screen of both steps: Back, voice, fits the screen (#745) ----
  await p.evaluate(() => { const C = window.CHESS; C.ST().tp = { fen: '4k3/8/8/3q4/8/8/3R4/4K3 w - -', f: C.ENG.sqOf('d2'), t: C.ENG.sqOf('d5') }; });
  const w = await W.walkScreens(['chess-compare', 'chess-replay'], async id => { await open(id); await L.sleep(350); }, rule);
  res.push(W.walkLine('every screen of the two steps has Back and speaks, fits the screen, no horizontal scroll (#745)', w));

  // ---- B5. #2462 a short step before the queen mate, and the stalemate trap taught alone ----
  const qs = await p.evaluate(() => { const C = window.CHESS, a = window.TAL.ACT['chess-qstep'], b = window.TAL.ACT['chess-staletrap'], ids = C.ISL[2].ids;
    return { a: !!a && a.noMenu, b: !!b && b.noMenu, before: ids.indexOf('chess-qstep') >= 0 && ids.indexOf('chess-qstep') < ids.indexOf('chess-qmate'), trap: ids.includes('chess-staletrap'),
      texts: [a && a.name, b && b.name, C.QSTEP && C.QSTEP.story, C.STALETRAP && C.STALETRAP.story].concat((C.STALETRAP && C.STALETRAP.puz || []).map(z => z.tip)) }; });
  ok('#2462 the step before the queen mate and the stalemate-trap lesson are on the endgame map; kid text has nikud, no digits', qs.a && qs.b && qs.before && qs.trap && qs.texts.filter(t => t).every(t => !/\d/.test(t) && !hebBad(t)), JSON.stringify(qs));
  { const ids = await p.evaluate(() => [window.CHESS.QSTEP, window.CHESS.STALETRAP].map(c => c.puz.map(z => window.CHESS.ENG.winIn(window.CHESS.ENG.fromFEN(z.fen), 6, 'mate')).join()));
    ok('#2462 every position of the two lessons is a forced mate (one move for the step before the queen mate)', ids[0].split(',').every(n => n === '1') && ids[1].split(',').every(n => +n >= 1), ids.join(' | ')); }
  await open('chess-qstep'); await L.sleep(300);
  const q1 = await p.evaluate(() => ({ boards: document.querySelectorAll('#sTal .czb').length, btns: document.querySelectorAll('#sTal .bigbtn').length }));
  ok('#2462 the step before the queen mate: one board and one Continue button on its first screen, one action', q1.boards === 1 && q1.btns === 1, JSON.stringify(q1));
  await p.evaluate(() => document.querySelector('#sTal .bigbtn').click()); await L.sleep(300);
  const q2 = await p.evaluate(async () => { const c = window.CHESS.cur; c.solve(); await new Promise(r => setTimeout(r, 300)); return { st: window.CHESS.ENG.status(c.pos), boards: document.querySelectorAll('#sTal .czb').length }; });
  ok('#2462 a puzzle of the step shows one board; the queen move that is asked gives mate', q2.boards === 1 && q2.st === 'mate', JSON.stringify(q2));
  // the stalemate trap on a synthetic position: the stalemating move is taken back, one event with ids only, the friend speaks once
  await open('chess-staletrap'); await L.sleep(300);
  await p.evaluate(() => document.querySelector('#sTal .bigbtn').click()); await L.sleep(300);
  const E0 = await p.evaluate(() => window.__EV.buf.length);
  const t1 = await p.evaluate(async () => { const c = window.CHESS.cur, E = window.CHESS.ENG; window.CHESS.COACHED.length = 0;
    const bad = E.legal(c.pos).find(m => E.status(E.make(c.pos, m)) === 'stale'); if (!bad) return { none: 1 };
    const tap = () => { c.el.querySelector(`[data-s="${bad.f}"]`).click(); c.el.querySelector(`[data-s="${bad.t}"]`).click(); };
    tap(); await new Promise(r => setTimeout(r, 300)); const said1 = window.CHESS.COACHED.length; await new Promise(r => setTimeout(r, 2800));
    tap(); await new Promise(r => setTimeout(r, 300));
    return { said1, said2: window.CHESS.COACHED.length, stales: c.stales, back: ['', 'check'].includes(E.status(c.pos)) }; });
  const se = (await p.evaluate(n => window.__EV.buf.slice(n).filter(e => e.k === 'cstale').map(e => Object.assign({}, e)), E0));
  ok('#2462 the stalemating move is refused and the board is back; the friend explains it only once', !t1.none && t1.stales === 2 && t1.said1 === 1 && t1.said2 === 1 && t1.back, JSON.stringify(t1));
  ok('#2462 each stalemate is recorded as a cstale event through the chess event path: ids only (mode, lesson id, position id), no text', se.length === 2 && se.every(e => e.md === 'lesson' && e.ls === 'chess-staletrap' && typeof e.po === 'string' && e.po.length > 0 && Object.values(e).every(v => typeof v !== 'string' || !/[א-ת]/.test(v))), JSON.stringify(se));
  const w2 = await W.walkScreens(['chess-qstep', 'chess-rstep', 'chess-staletrap'], async id => { await open(id); await L.sleep(350); }, rule);
  res.push(W.walkLine('#2462 every screen of the two new steps has Back and speaks, fits the screen, no horizontal scroll (#745)', w2));
  // ---- B6. #3128 the step before the rook mate; no automatic exact move in chess-rmate before a try ----
  const rs = await p.evaluate(() => { const C = window.CHESS, a = window.TAL.ACT['chess-rstep'], ids = C.ISL[2].ids;
    return { a: !!a && a.noMenu, before: ids.indexOf('chess-rstep') >= 0 && ids.indexOf('chess-rstep') < ids.indexOf('chess-rmate'), mates: C.RSTEP ? C.RSTEP.puz.map(z => C.ENG.winIn(C.ENG.fromFEN(z.fen), 6, 'mate')).join() : '',
      rooks: C.RSTEP ? C.RSTEP.puz.every(z => /R/.test(z.fen.split(' ')[0]) && !/[Qq]/.test(z.fen)) : false, texts: [a && a.name, C.RSTEP && C.RSTEP.story] }; });
  ok('#3128 the rook-mate step is listed before chess-rmate on the endgame island; every position is a one-move mate with a rook; kid text has nikud, no digits', rs.a && rs.before && rs.rooks && rs.mates.split(',').length >= 3 && rs.mates.split(',').every(n => n === '1') && rs.texts.filter(t => t).length === 2 && rs.texts.every(t => !/\d/.test(t) && !hebBad(t)), JSON.stringify(rs));
  await open('chess-rmate'); await L.sleep(300);
  await p.evaluate(() => document.querySelector('#sTal .bigbtn').click()); await L.sleep(300);
  const na = await p.evaluate(async () => { const c = window.CHESS.cur; let shown = 0; const o = c.hb.answer; c.hb.answer = () => { shown++; return o(); };
    c.hb.tap(); c.hb.tap(); for (let i = 0; i < 8; i++) c.hb.wrong(); await new Promise(r => setTimeout(r, 300));
    const before = shown; c.hb.answer = o; return { before, moves: c.moves, boards: document.querySelectorAll('#sTal .czb').length }; });
  ok('#3128 chess-rmate: help rungs and help-taps alone (no try of his own) never show the exact move by themselves', na.before === 0 && na.moves === 0 && na.boards === 1, JSON.stringify(na));
  // #2463 browser: three weak finishes of the first lesson -> the map's next stone is the one after it; the next day the first lesson is next again
  { const r = await p.evaluate(() => { const O = window.OREN, C = window.CHESS, T = window.TAL;
      { const s = T.S(); s.tl = {}; s.cz = { mv: 0, mate: 1 }; } const a = C.dayStep(); const real = O.today; let day = '2026-12-05'; O.today = () => day;
      for (let i = 0; i < 3; i++) C.tryNote(T.S().cz, a, 1, day);
      const b = C.dayStep(), pr = C.progress().done; C.runMap(() => {}); const stick = !!document.querySelector('#sTal .czstone[data-id="' + a + '"] .czsk'); day = '2026-12-06'; const c = C.dayStep(); O.today = real; return { a, b, c, pr, stick }; });
    ok('#2463 the day path: after three weak tries the next lesson is offered, the next day the hard one is back, no sticker and no progress for it', r.a === 'chess-board' && r.b !== r.a && r.b && r.c === r.a && r.pr === 0 && !r.stick, JSON.stringify(r)); }
  // ---- #6724 a left run, every offer of the game (day path, next button, marked stone), a kid's own pick ----
  { await p.evaluate(() => { const T = window.TAL, s = T.S(), O = window.OREN; window.__day = '2026-12-05'; window.__today = O.today; O.today = () => window.__day;
      s.tl = {}; s.cz = { mv: 6, mate: 2 }; const C = window.CHESS; const before = C.ISL[2].ids.slice(); C.unlockAll(); delete s.tl['chess-rmate']; delete s.tl['chess-pawn']; delete s.tl['chess-stale']; delete s.tl['chess-rstep']; });
    // wait for the event, not for a fixed time (shard time budget): __moved(fn) runs fn and resolves once a new screen is up
    await p.evaluate(() => { let n = 0; window.OREN.on('screen', () => { n++; }); window.__moved = async fn => { const n0 = n, end = Date.now() + 5000; fn(); while (n === n0 && Date.now() < end) await new Promise(r => setTimeout(r, 20)); if (n === n0) throw new Error('no new screen within 5 s'); await new Promise(r => setTimeout(r, 60)); }; });
    const start = async () => { await open('chess-rmate'); await p.waitForSelector('#sTal .bigbtn'); await p.evaluate(() => document.querySelector('#sTal .bigbtn').click());
      await p.waitForFunction(() => { const c = window.CHESS.cur; return c && c.hb && document.querySelector('#sTal .czb'); }, null, { timeout: 5000 }); };
    const leave = () => p.evaluate(() => { window.OREN.showMap(); });
    await start(); await leave(); const l0 = await p.evaluate(() => window.CHESS.dayStep());
    ok('#6724 a run left with no help and no wrong move counts as nothing', l0 === 'chess-rmate' && await p.evaluate(() => !(window.CHESS.ST().fl || {})['chess-rmate']), l0);
    const left = async () => { await start(); await p.evaluate(() => { const c = window.CHESS.cur; c.hb.tap(); c.hb.tap(); c.hb.tap(); }); await leave(); return p.evaluate(() => window.CHESS.dayStep()); };
    const l1 = await left(), n1 = await p.evaluate(() => (window.CHESS.ST().fl || {})['chess-rmate'] | 0);
    ok('#6724 a run left after the third help step counts as one weak try', l1 === 'chess-rmate' && n1 === 1, JSON.stringify({ l1, n1 }));
    // the family sync comes between the third help tap and leaving: the family copy (this device's own upload) is merged back in
    const sync = () => p.evaluate(() => { const O = window.OREN; O.persist(); window.__fam = JSON.parse(JSON.stringify(O.save)); O.mergeIn(JSON.parse(JSON.stringify(window.__fam))); });
    await start(); await p.evaluate(() => { const c = window.CHESS.cur; c.hb.tap(); c.hb.tap(); c.hb.tap(); }); await sync(); await leave();
    const l2 = await p.evaluate(() => window.CHESS.dayStep()), sy = await p.evaluate(() => { const O = window.OREN, n = () => window.CHESS.ST().fl['chess-rmate'] | 0, n0 = n(); O.mergeIn(JSON.parse(JSON.stringify(window.__fam))); window.CHESS.dayStep(); return [n0, n()]; });
    ok('#6724 a family sync before leaving keeps the weak try, and the old family copy never counts it twice', l2 === 'chess-rstep' && sy.join() === '2,2', JSON.stringify({ l2, sy }));
    const l3 = await left();
    ok('#6724 left runs earn the small step, and it stays offered past FAIL_MAX', l2 === 'chess-rstep' && l3 === 'chess-rstep', JSON.stringify({ l2, l3 }));
    const map = await p.evaluate(() => { window.__day = '2026-12-07'; window.CHESS.runMap(() => {}); const n = document.querySelector('#sTal .czstone.next'); return n && n.dataset.id; });
    ok('#6724 on a later day the marked stone on the map is the small step', map === 'chess-rstep', map);
    const path = () => p.evaluate(() => { const T = window.TAL, d = T.dailyEnsure(); d.t = ['chess-rmate']; d.done = [0]; d.ch = 'math'; window.OREN.persist(); T.S().set.noDaily = false; });
    await path(); const run = await p.evaluate(async () => { window.OREN.showMap(); await window.__moved(() => window.TAL_step(0)); return { t: window.TAL.dailyEnsure().t.join(), ls: document.querySelector('#sTal .czmsg, #sTal .tq') ? 1 : 0 }; });
    ok('#6724 the day path step runs the small step instead of the rook mate', run.t === 'chess-rstep', JSON.stringify(run));
    await path(); const nx = await p.evaluate(async () => { window.OREN.showMap(); await window.__moved(() => window.TAL.nextStep(true)); return window.TAL.dailyEnsure().t.join(); });
    ok('#6724 the "next" button uses the same rule', nx === 'chess-rstep', nx);
    await path(); const own = await p.evaluate(async () => { window.OREN.showMap(); await window.__moved(() => window.TAL_step(0, 1)); const t = window.TAL.dailyEnsure().t.join(); window.CHESS.runMap(() => {}); await window.__moved(() => document.querySelector('#sTal .czstone[data-id="chess-rmate"]').click()); return { t, title: document.querySelector('#hud') ? document.querySelector('#hud').textContent : document.body.textContent }; });
    ok('#6724 a stone or step the kid picks himself still opens what he picked', own.t === 'chess-rmate' && own.title.includes(await p.evaluate(() => window.TAL.ACT['chess-rmate'].name)), JSON.stringify({ t: own.t }));
    // small step, rook mate, story on the path: the rook-mate slot is never skipped (before, after a weak finish, after a family sync)
    const three = await p.evaluate(async () => { const O = window.OREN, T = window.TAL, d = T.dailyEnsure(), st = Object.keys(T.ACT).find(x => /^story-/.test(x)), at = () => { const x = T.dailyEnsure(); return x.t.map((y, i) => (y === st ? 'story' : y) + ':' + x.done[i]).join(' '); };
      const out = {}, S = T.S(), prof = S.prof; S.prof = { an: 'owl', col: '#4fae4f', love: 'music' };/* with a profile showMap draws home */ d.t = ['chess-rmate', 'chess-rstep', st]; d.done = [0, 0, 0]; d.q = []; O.showMap(); out.swap = at();
      d.t = ['chess-rstep', 'chess-rmate', st]; d.done = [0, 0, 0]; O.showMap(); out.first = at();
      T.record('chess-rstep', 1); await window.__moved(() => T.nextStep()); out.weak = at(); out.hud = document.querySelector('#hud').textContent.includes(T.ACT['chess-rstep'].name);
      O.persist(); O.mergeIn(JSON.parse(JSON.stringify(O.save))); out.sync = at(); window.CHESS.runMap(() => {}); out.map = document.querySelector('#sTal .czstone.next').dataset.id; if (prof) S.prof = prof; else delete S.prof; return out; });
    ok('#6724 small step then rook mate on the path: both wait in order, also when the path had them the other way round', three.first === 'chess-rstep:0 chess-rmate:0 story:0' && three.swap === three.first, JSON.stringify(three));
    ok('#6724 after a weak small step "next" opens the small step again in the rook-mate slot, like the marked stone, and a family sync keeps it', three.weak === 'chess-rstep:1 chess-rstep:0 story:0' && three.hud && three.sync === three.weak && three.map === 'chess-rstep', JSON.stringify(three));
    // the small step opened and finished weakly from the map (so it is on today's not-again list), then a path with the rook mate first: a family sync never swaps the slot, on this device
    // (home already shows the small step) nor on the parent's (its copy still says rook mate), and the big Play opens what the map marks. Another mission he left is still swapped (#2708)
    const syn = await p.evaluate(async () => { const O = window.OREN, T = window.TAL, S = T.S(), prof = S.prof, copy = () => JSON.parse(JSON.stringify(O.save)), at = () => T.dailyEnsure().t.join(' '), out = {};
      const [st, st2] = Object.keys(T.ACT).filter(x => /^story-/.test(x)); S.prof = { an: 'owl', col: '#4fae4f', love: 'music' };
      let d = T.dailyEnsure(); d.t = [st]; d.done = [0]; d.q = []; window.CHESS.runMap(() => {}); await window.__moved(() => document.querySelector('#sTal .czstone[data-id="chess-rstep"]').click()); T.record('chess-rstep', 1); O.persist(); O.mergeIn(copy());
      d = T.dailyEnsure(); out.q = d.q.includes('chess-rstep'); const seed = () => { const x = T.dailyEnsure(); x.t = ['chess-rmate', st]; x.done = [0, 0]; x.q = ['chess-rmate', 'chess-rstep']; O.persist(); };
      seed(); O.mergeIn(copy()); out.parent = at(); O.showMap(); out.home = at(); O.mergeIn(copy()); out.sync = at(); O.mergeIn(Object.assign(copy(), { t: 1 })); out.again = at();
      O.showMap(); await window.__moved(() => document.querySelector('#sHome [data-act="go"]').click()); out.play = document.querySelector('#hud').textContent.includes(T.ACT['chess-rstep'].name);
      window.CHESS.runMap(() => {}); out.map = document.querySelector('#sTal .czstone.next').dataset.id;
      const x = T.dailyEnsure(); x.t = [st2, st]; x.done = [0, 0]; x.q = [st2]; O.mergeIn(copy()); out.other = !T.dailyEnsure().t.includes(st2); out.st = st; if (prof) S.prof = prof; else delete S.prof; return out; });
    ok('#6724 a family sync keeps the small step on the path after a weak finish from the map: the path, the big Play and the marked stone agree', syn.q && syn.parent === 'chess-rmate ' + syn.st && syn.home === 'chess-rstep ' + syn.st && syn.sync === syn.home && syn.again === syn.home && syn.play && syn.map === 'chess-rstep', JSON.stringify(syn));
    ok('#6724 and the sync still swaps another mission he left (#2708)', syn.other, JSON.stringify(syn));
    const altRun = () => p.evaluate(async () => { const T = window.TAL, d = T.dailyEnsure(), pool = T.pathPool; window.OREN.showMap(); const a = Object.keys(T.ACT).find(x => /^story-/.test(x));
      d.t = [a]; d.done = [0]; d.q = []; window.OREN.persist();/* d.q: left quickly earlier in this test */ T.pathPool = () => ['chess-rmate']; await window.__moved(() => T.nextStep(true)); T.pathPool = pool;
      return [...document.querySelectorAll('#sTal .dcard')].map(b => b.dataset.act); });
    const alt = await altRun();
    ok('#6724 the other card of "next" never offers the rook mate while the small step waits', !alt.includes('nx:chess-rmate'), JSON.stringify(alt));
    const done = await p.evaluate(() => { window.TAL.record('chess-rstep', 3); window.OREN.showMap(); const r = window.CHESS.dayStep(); window.OREN.today = window.__today; return r; });
    ok('#6724 once the small step is finished the rook mate is offered again', done === 'chess-rmate', done);
    const free = await altRun();
    ok('#6724 and the other card of "next" may offer it then (the setup above is a real offer)', free.includes('nx:chess-rmate'), JSON.stringify(free));
    // earned, then the kid picks the rook mate on the map himself and passes it (a real run): the small step stays marked until it is finished, only then the pawn lesson
    await p.evaluate(() => { const T = window.TAL, tl = T.S().tl, C = window.CHESS, day = window.OREN.today(); delete tl['chess-rstep']; delete tl['chess-rmate']; C.ST().fl = {}; C.ST().sk = {}; delete C.ST().rms; C.tryNote(C.ST(), 'chess-rmate', 1, day); C.tryNote(C.ST(), 'chess-rmate', 1, day);
      C.runMap(() => {}); document.querySelector('#sTal .czstone[data-id="chess-rmate"]').click(); });
    await p.waitForSelector('#sTal .bigbtn'); await p.evaluate(() => { document.querySelector('#ov').hidden = true; document.querySelector('#sTal .bigbtn').click(); });
    for (let k = 0; k < 200 && await p.evaluate(() => document.querySelector('#ov').hidden); k++) { await p.evaluate(() => window.CHESS.solve()); await L.sleep(60); }
    const pass = await p.evaluate(() => { const T = window.TAL, C = window.CHESS, mark = () => { C.runMap(() => {}); return document.querySelector('#sTal .czstone.next').dataset.id; }; document.querySelector('#ov').hidden = true;
      const r = { s: (T.S().tl['chess-rmate'] || {}).s | 0, map: mark(), day: C.dayStep() }; T.record('chess-rstep', 3); r.after = mark(); return r; });
    ok('#6724 the rook mate picked and passed by himself: the earned small step stays the marked stone until it is finished, then comes the pawn lesson', pass.s >= 2 && pass.map === 'chess-rstep' && pass.day === 'chess-rstep' && pass.after === 'chess-pawn', JSON.stringify(pass)); }
  ok('no JS errors', errs.length === 0, errs.slice(0, 5).join(' | '));
  await br.close(); L.finish('chess6', res);
})();
