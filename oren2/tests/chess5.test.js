// Chess lesson-to-game loop "is my piece safe?" (#2381, slice A of the design report): the friend's demo, two "save your piece" puzzles,
// a short practice game (about 10 moves) from a reduced position, then the normal review. A hint ladder on a button only.
// Part A (node): threatened() and safeHint() (rung 1 marks the piece in danger, rung 2 two safe moves, never in duo mode, rung 3 explains afterwards).
// Part B (browser): the loop runs in order, a wrong answer is soft, no timer and no hint without a press, every screen has Back and voice (walk.js, #745),
//   the screen fits the phone (390x844) and the desktop (1366x768).
// Usage: node tests/chess5.test.js [desktop|phone]
const { chromium } = require('playwright');
const L = require('./lib.js');
const W = require('./walk.js');
const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
const E = require('../chess.js');
const mv = m => E.sqName(m.f) + E.sqName(m.t);
const hebBad = t => (t.match(/[א-תְ-ׇ]+/g) || []).some(w => (w.match(/[א-ת]/g) || []).length > 1 && !/[ְ-ׇ]/.test(w));

// ---- A. the engine side ----
const hang = E.fromFEN('4k3/8/8/8/3p4/2N5/8/4K3 w - -');           // a black pawn attacks the white knight
const calm = E.fromFEN('4k3/8/8/8/3p4/8/4N3/4K3 w - -');           // nothing of white is attacked
ok('threatened: a piece a pawn can take is in danger, a piece nobody attacks is not', E.threatened(hang, 'w').map(E.sqName).join() === 'c3' && E.threatened(calm, 'w').length === 0, E.threatened(hang, 'w').join());
{ const g = E.fromFEN('4k3/8/8/4b3/8/2N5/1P6/4K3 w - -');             // black bishop e5 attacks knight c3, guarded by b2: equal trade -> not in danger
  const g2 = E.fromFEN('4k3/8/8/4p3/3p4/2N5/1P6/4K3 w - -');          // pawn d4 attacks knight c3 although b2 guards it: cheaper attacker -> in danger
  ok('threatened: guarded and attacked by an equal piece = safe; attacked by a cheaper piece = in danger', E.threatened(g, 'w').length === 0 && E.threatened(g2, 'w').map(E.sqName).join() === 'c3', E.threatened(g, 'w') + '|' + E.threatened(g2, 'w')); }
const h1 = E.safeHint(hang, 1), h2 = E.safeHint(hang, 2, 'bot'), h2d = E.safeHint(hang, 2, 'duo'), h3 = E.safeHint(hang, 3, 'bot');
ok('hint rung 1 marks the piece in danger and moves nothing', h1.rung === 1 && h1.sqs.map(E.sqName).join() === 'c3' && !h1.moves);
ok('hint rung 2 (bot) offers two legal moves after which nothing is in danger', h2.rung === 2 && h2.moves.length === 2 && h2.moves.every(m => E.legal(hang).some(x => x.f === m.f && x.t === m.t) && E.threatened(E.make(hang, m), 'w').length === 0), h2.moves && h2.moves.map(mv).join());
ok('duo mode never gets a move-showing rung (rung 2 is refused, rung 1 and 3 show no move)', h2d === null && !E.safeHint(hang, 1, 'duo').moves && !E.safeHint(hang, 3, 'duo').moves);
ok('hint rung 3 explains after the move (it shows nothing before)', h3.rung === 3 && h3.explain === true && !h3.moves && !h3.sqs);

(async () => {
  const b = await chromium.launch(); const ctx = await b.newContext(L.VIEWPORT);
  await ctx.addInitScript(() => { try { localStorage.clear(); } catch (e) {} window.__fast = true; window.__noFamily = true; });
  const p = await ctx.newPage(); const errs = []; p.on('pageerror', e => errs.push(e.message));
  await p.goto(L.URL); await L.noCoach(p);
  await p.evaluate(() => { const O = window.OREN; O.save.story.intro = 1; O.save.set = { brk: 0, hide: {} }; window.CHESS.unlockAll(); window.TAL.S().tl['chess-guard'].s = 2; window.__backs = 0; });
  const ovOpen = () => p.evaluate(() => !document.querySelector('#ov').hidden);
  const open = () => p.evaluate(() => { document.querySelector('#ov').hidden = true; window.TAL.ACT['chess-safe'].run(() => { window.__backs++; }); });
  const trace = () => p.evaluate(() => window.CHESS.SAFE_TRACE.join());

  // ---- B1. kid text ----
  const KT = await p.evaluate(() => { const C = window.CHESS, S = C.SAFE; return [S.name, S.story, S.ask, S.askSave, S.rightSave, S.clueSave, S.ans('הַפָּרָשׁ', false), ...Object.values(C.SAFE_TXT)]; });
  ok('kid text: Hebrew with full nikud, no digits, positive tone', KT.length > 10 && KT.every(t => typeof t === 'string' && t && !/\d/.test(t) && !hebBad(t) && !/לא נכון|טעית|שגיאה|נכשלת|הפסדת/.test(t)), KT.filter(t => /\d/.test(t) || hebBad(t)).join('|'));
  ok('the step is on the chess map (games island), opens after the "guard and count" chapter, no new setting', await p.evaluate(() => { const C = window.CHESS, a = window.TAL.ACT['chess-safe']; return !!a && C.ISL[3].ids.includes('chess-safe') && a.long && a.noMenu; }));

  // ---- B2. the loop runs in order: demo, two puzzles, the practice game, the review ----
  await p.evaluate(() => { window.CHESS.COACHED.length = 0; window.OREN.sayNow = ''; }); await open(); await L.sleep(200);
  ok('screen 1 is the friend\'s demo (one button, no puzzle yet)', (await trace()) === 'demo' && await p.evaluate(() => document.querySelectorAll('#sTal .bigbtn').length === 1));
  const stage = () => p.evaluate(() => window.CHESS.SAFE_TRACE.slice(-1)[0]);
  const walkIds = ['demo', 'puzzle1', 'puzzle2', 'game', 'review'];
  const seen = {};
  const rule = async id => { const r = await p.evaluate(() => { const bk = document.querySelector('#btnBack'); const r = bk && bk.getBoundingClientRect();
      return { back: !!bk && !bk.hidden && r.width > 0 && getComputedStyle(bk).visibility !== 'hidden', say: String(window.OREN.sayNow || '') || (window.CHESS.COACHED.length ? 'coach' : ''), board: (() => { const c = document.querySelector('#sTal .czb'); if (!c) return null; const q = c.getBoundingClientRect(); return { l: q.left, r: q.right, t: q.top, b: q.bottom }; })(), sw: document.documentElement.scrollWidth <= innerWidth + 1, iw: innerWidth, ih: innerHeight }; });
    seen[id] = r; const bad = [];
    if (!r.back) bad.push('no Back button'); if (!r.say.trim()) bad.push('nothing spoken'); if (!r.sw) bad.push('horizontal scroll');
    if (r.board && (r.board.l < -1 || r.board.r > r.iw + 1)) bad.push('board outside the screen');
    return bad.length ? bad.join(' + ') : true; };
  const advance = async id => {       // bring the next screen of the loop up
    if (id === 'demo') return;
    await p.evaluate(() => { window.OREN.sayNow = ''; window.CHESS.COACHED.length = 0; });
    if (id === 'puzzle1') { await p.evaluate(() => document.querySelector('#sTal .bigbtn').click()); }
    else if (id === 'puzzle2') { await p.evaluate(() => window.CHESS.solve()); }
    else if (id === 'game') { await p.evaluate(() => window.CHESS.solve()); }
    else { await p.evaluate(async () => { const C = window.CHESS; for (let k = 0; k < 14 && C.SAFE_TRACE.slice(-1)[0] !== 'review'; k++) { C.solve(); await new Promise(r => setTimeout(r, 400)); } }); }
    for (let k = 0; k < 60 && (await stage()) !== (id === 'puzzle1' || id === 'puzzle2' ? 'puzzle' : id); k++) await L.sleep(100);
    await L.sleep(300); };
  // the first puzzle shows the trace entry 'puzzle'; the 2nd adds another
  const w = await W.walkScreens(walkIds, async id => { if (id === 'puzzle2') { for (let k = 0; k < 60 && (await p.evaluate(() => window.CHESS.SAFE_TRACE.filter(x => x === 'puzzle').length)) < 2; k++) { if (k === 0) await p.evaluate(() => window.CHESS.solve()); await L.sleep(100); } await L.sleep(300); } else await advance(id); }, rule);
  res.push(W.walkLine('every screen of the loop has Back and speaks, fits the screen, no horizontal scroll (#745)', w));
  ok('the loop ran in order: demo, puzzle, puzzle, game, review', (await trace()) === 'demo,puzzle,puzzle,game,review', await trace());
  ok('the review screen is the normal review: the best move on a board with one "next time" line', await p.evaluate(() => { const c = window.CHESS.cur; const s = document.querySelector('#sTal .czsub'); return !!c && !!c.best && !!s && s.textContent.startsWith('בַּפַּעַם הַבָּאָה נַסֵּה') && document.querySelectorAll('#sTal .czb').length === 1; }));
  await p.evaluate(() => window.CHESS.solve());
  for (let k = 0; k < 60 && !(await ovOpen()); k++) await L.sleep(100);
  ok('after the review the result card shows (stars recorded)', (await ovOpen()) && await p.evaluate(() => (window.TAL.S().tl['chess-safe'] || {}).n >= 1));
  ok('Back from a screen of the loop goes back (one press)', await (async () => { await open(); await L.sleep(150); const n0 = await p.evaluate(() => window.__backs); await p.click('#btnBack'); await L.sleep(150); return (await p.evaluate(() => window.__backs)) === n0 + 1; })());

  // ---- B3. a wrong puzzle answer is soft: text, no failure screen, the puzzle stays ----
  await open(); await L.sleep(150); await p.evaluate(() => document.querySelector('#sTal .bigbtn').click()); await L.sleep(300);
  const wr = await p.evaluate(async () => { const C = window.CHESS, c = C.cur, E = C.ENG; const p0 = c.pos, good = new Set(c.G.good.map(g => g.f + '-' + g.t));
    const bad = E.legal(p0).find(m => !good.has(m.f + '-' + m.t)); c.el.querySelector(`[data-s="${bad.f}"]`).click(); c.el.querySelector(`[data-s="${bad.t}"]`).click(); await new Promise(r => setTimeout(r, 200));
    return { msg: (document.querySelector('#sTal .czmsg') || {}).textContent || '', ov: !document.querySelector('#ov').hidden, same: E.toFEN(c.pos) === E.toFEN(p0) }; });
  ok('a wrong puzzle answer: soft text, no failure screen, the puzzle stays', wr.msg.startsWith('כִּמְעַט') && !wr.ov && wr.same && !/לא נכון|טעית|שגיאה/.test(wr.msg), JSON.stringify(wr));

  // ---- B4. the practice game and its hint ladder: only on a button, no timer ----
  await open(); await L.sleep(150);
  await p.evaluate(async () => { const C = window.CHESS; document.querySelector('#sTal .bigbtn').click(); for (let k = 0; k < 40 && C.SAFE_TRACE.slice(-1)[0] !== 'game'; k++) { if (C.cur && C.cur.solve && C.SAFE_TRACE.slice(-1)[0] === 'puzzle') C.solve(); await new Promise(r => setTimeout(r, 250)); } });
  ok('the practice game starts from a reduced position with a piece in danger', await p.evaluate(() => { const c = window.CHESS.cur, E = window.CHESS.ENG; return c && c.safe === 'game' && E.threatened(c.pos, 'w').length >= 1 && c.pos.b.filter(x => x).length <= 20; }));
  await L.sleep(2500);
  const quiet = await p.evaluate(() => ({ h: window.CHESS.cur.hints, hint: document.querySelectorAll('#sTal .cq.hint').length, arrows: document.querySelectorAll('#sTal .czarrow').length, t: window.CHESS.cur.pos.t }));
  ok('no hint without a button press: after waiting nothing is marked, no arrow, no hint counted (no timer)', quiet.h === 0 && quiet.hint === 0 && quiet.arrows === 0 && quiet.t === 'w', JSON.stringify(quiet));
  const press = async () => { await p.click('#sTal .czhint'); await L.sleep(250); return p.evaluate(() => ({ rung: window.CHESS.cur.rung, hint: document.querySelectorAll('#sTal .cq.hint').length, arrows: document.querySelectorAll('#sTal .czarrow').length, fen: window.CHESS.ENG.toFEN(window.CHESS.cur.pos), msg: document.querySelector('#sTal .czmsg').textContent })); };
  const f0 = await p.evaluate(() => window.CHESS.ENG.toFEN(window.CHESS.cur.pos));
  const r1 = await press(), r2 = await press(), r3 = await press();
  ok('hint ladder rung 1: the threatened piece is marked, no move shown', r1.rung === 1 && r1.hint === 1 && r1.arrows === 0 && r1.fen === f0, JSON.stringify(r1));
  ok('hint ladder rung 2 (practice = bot mode): two candidate moves are shown, nothing is played', r2.rung === 2 && r2.arrows === 2 && r2.fen === f0, JSON.stringify(r2));
  ok('hint ladder rung 3: says it will explain after the move; nothing new on the board', r3.rung === 3 && r3.fen === f0 && r3.arrows === 0 && r3.msg.includes('אֲסַבֵּר'), JSON.stringify(r3));
  const ex = await p.evaluate(async () => { const C = window.CHESS, E = C.ENG, c = C.cur; 
    c.play(E.safeHint(c.pos, 2).moves[0]); await new Promise(r => setTimeout(r, 150)); return { msg: document.querySelector('#sTal .czmsg').textContent, rung: c.rung, hint: document.querySelectorAll('#sTal .cq.hint').length, arrows: document.querySelectorAll('#sTal .czarrow').length }; });
  ok('after the move the friend explains why (spoken), and the hint is reset', /אַף כְּלִי שֶׁלְּךָ לֹא בְּסַכָּנָה|בְּסַכָּנָה, כִּי/.test(ex.msg) && ex.rung === 0 && ex.arrows === 0, JSON.stringify(ex));
  // play it out: at most 10 moves of the kid, then the review (the normal one)
  const fin = await p.evaluate(async () => { const C = window.CHESS, E = C.ENG; let n = 0; for (let k = 0; k < 40 && C.SAFE_TRACE.slice(-1)[0] !== 'review'; k++) { const c = C.cur; if (c && c.safe === 'game' && c.pos.t === 'w' && !c.over) { c.solve(); n++; } await new Promise(r => setTimeout(r, 350)); } return { tr: C.SAFE_TRACE.join(), kidMoves: C.cur && C.cur.best ? 'review' : n }; });
  ok('the practice game ends by itself after about 10 moves and goes to the review', fin.tr.endsWith('game,review') && await p.evaluate(() => window.CHESS.SAFE_N >= 4 && window.CHESS.SAFE_N <= 10), JSON.stringify(fin) + ' n=' + await p.evaluate(() => window.CHESS.SAFE_N));

  // ---- B5. duo mode keeps no move-showing hint ----
  await p.evaluate(() => { document.querySelector('#ov').hidden = true; window.TAL.ACT['chess-duo'].run(() => {}); }); await L.sleep(150);
  const du = await p.evaluate(() => { const c = window.CHESS.cur; c.hint(); return { marked: document.querySelectorAll('#sTal .cq.hint').length, arrows: document.querySelectorAll('#sTal .czarrow').length }; });
  ok('duo mode: the hint marks one piece, never shows a move (no arrow)', du.marked === 1 && du.arrows === 0, JSON.stringify(du));
  ok('no JS errors', errs.length === 0, errs.slice(0, 5).join(' | '));
  await b.close(); L.finish('chess5', res);
})();
