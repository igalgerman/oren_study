// Chess club pack (chess.js): legal moves (perft), puzzles verified, every activity played through, a game vs the gentle bot.
// Usage: node tests/chess.test.js [desktop|phone]     SHOTS=<dir> saves screenshots there.
// Before integration the pack files are injected into the built page; after integration they are already in it.
const { chromium } = require('playwright');
const fs = require('fs'), path = require('path');
const L = require('./lib.js');
const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
const E = require('../chess.js');
const SHOTS = process.env.SHOTS && process.env.SHOTS !== '1' ? process.env.SHOTS : null;

// ---- rules engine (node) ----
const pf = (fen, ds) => ds.map(d => E.perft(E.fromFEN(fen), d));
const eq = (a, b) => JSON.stringify(a) === JSON.stringify(b);
let r;
r = pf(E.START, [1, 2, 3]); ok('perft start position 1-3 = 20, 400, 8902', eq(r, [20, 400, 8902]), r.join());
r = pf('r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq -', [1, 2, 3]); ok('perft "kiwipete" (castling, pins, ep) = 48, 2039, 97862', eq(r, [48, 2039, 97862]), r.join());
r = pf('8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - -', [1, 2, 3, 4]); ok('perft position 3 (en passant) = 14, 191, 2812, 43238', eq(r, [14, 191, 2812, 43238]), r.join());
r = pf('r3k2r/Pppp1ppp/1b3nbN/nP6/BBP1P3/q4N2/Pp1P2PP/R2Q1RK1 w kq -', [1, 2, 3]); ok('perft position 4 (promotions) = 6, 264, 9467', eq(r, [6, 264, 9467]), r.join());
r = pf('rnbq1k1r/pp1Pbppp/2p5/8/2B5/8/PPP1NnPP/RNBQK2R w KQ -', [1, 2, 3]); ok('perft position 5 = 44, 1486, 62379', eq(r, [44, 1486, 62379]), r.join());
ok('FEN round trip', E.toFEN(E.fromFEN(E.START)) === E.START);
ok('fool\'s mate is mate', (() => { let p = E.fromFEN(E.START); for (const [f, t] of [['f2', 'f3'], ['e7', 'e5'], ['g2', 'g4'], ['d8', 'h4']]) { const m = E.legal(p).find(m => m.f === E.sqOf(f) && m.t === E.sqOf(t)); p = E.make(p, m); } return E.status(p) === 'mate'; })());
ok('stalemate detected', E.status(E.fromFEN('7k/5Q2/6K1/8/8/8/8/8 b - -')) === 'stale');
E.PUZ.forEach((f, i) => {
  const p = E.fromFEN(f); const m = E.mates(p);
  const legalPos = !E.inCheck(E.fromFEN(f.replace(' w ', ' b ')));
  ok(`puzzle ${i + 1}: legal position, white to move, has a mate in one`, legalPos && p.t === 'w' && m.length >= 1 && E.status(p) !== 'mate', m.map(x => E.sqName(x.f) + E.sqName(x.t)).join());
});

// ---- #1742 pure helpers: mini-game goals, hint, bot levels, good-move kind ----
{
  const S = E.sqOf;
  ok('mini: rook a1 -> stars a5 + e5 needs exactly 2 moves', E.minMoves('R', S('a1'), [S('a5'), S('e5')]) === 2);
  ok('mini: rook a1 -> star e5 alone needs 2 moves (not 1)', E.minMoves('R', S('a1'), [S('e5')]) === 2);
  ok('mini: rook a1 -> star a8 needs 1 move', E.minMoves('R', S('a1'), [S('a8')]) === 1);
  ok('mini: knight b1 -> apple c3 is 1 move, apple b3 is 2', E.minMoves('N', S('b1'), [S('c3')]) === 1 && E.minMoves('N', S('b1'), [S('b3')]) === 2);
  ok('mini: bishop c1 can never reach a square of the other colour', E.minMoves('B', S('c1'), [S('c2')]) === -1 && E.minMoves('B', S('c1'), [S('h6')]) === 1);
  ok('mini: the path really lands on every star', (() => { const t = [S('a5'), S('e5')]; const pth = E.solvePath('R', S('a1'), t); return t.every(x => pth.includes(x)); })());
  // hint = a legal move, and a mate when there is one
  ok('hint: a mate in one is the suggestion on every puzzle', E.PUZ.every(f => { const p = E.fromFEN(f); const m = E.suggest(p); return m && E.status(E.make(p, m)) === 'mate'; }));
  ok('hint: legal at the start and after e4', (() => { for (const f of [E.START, 'rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq -']) { const p = E.fromFEN(f); const m = E.suggest(p); if (!E.legal(p).some(x => x.f === m.f && x.t === m.t)) return false; } return true; })());
  ok('hint: takes a free queen instead of a pawn', (() => { const p = E.fromFEN('4k3/8/8/3q4/2P1P3/8/8/4K3 w - -'); const m = E.suggest(p); return m.cap === 'q'; })());
  // bot levels stay legal (random games, all three levels, every position of the game) and level 3 takes a free queen / mates
  const rr = (() => { let seed = 7; return () => (seed = (seed * 1103515245 + 12345) & 0x7fffffff) / 0x7fffffff; })();
  let bad = 0, nmoves = 0;
  for (const lvl of [1, 2, 3]) for (let g = 0; g < 6; g++) { let p = E.fromFEN(E.START); for (let k = 0; k < 120; k++) { const m = E.botPick(p, lvl, rr); if (!m) break; nmoves++; if (!E.legal(p).some(x => x.f === m.f && x.t === m.t && x.pr === m.pr)) bad++; p = E.make(p, m); if (E.status(p) === 'mate' || E.status(p) === 'stale') break; } }
  ok('bot: levels 1-3 only play legal moves (' + nmoves + ' moves)', bad === 0 && nmoves > 300, 'illegal ' + bad);
  ok('bot level 3 plays the mate in one', E.PUZ.every(f => { const p = E.fromFEN(f); return E.status(E.make(p, E.botPick(p, 3, rr))) === 'mate'; }));
  ok('bot level 2 does not give its queen for a guarded pawn', (() => { const p = E.fromFEN('4k3/8/2p5/3p4/8/8/8/3QK3 w - -'); for (let k = 0; k < 40; k++) { const m = E.botPick(p, 2, rr); if (m.pc === 'Q' && m.t === S('d5')) return false; } return true; })());
  ok('bot level 1 takes when it can', (() => { const p = E.fromFEN('rnbqkbnr/pppp1ppp/8/4p3/3P4/8/PPP1PPPP/RNBQKBNR b KQkq -'); for (let k = 0; k < 30; k++) if (!E.botPick(p, 1, rr).cap) return false; return true; })());
  ok('good move kinds: mate, castle, centre, develop, capture', (() => { const f = (fen, a, b) => { const p = E.fromFEN(fen); return E.goodKind(p, E.legal(p).find(m => E.sqName(m.f) === a && E.sqName(m.t) === b)); };
    return f(E.PUZ[0], 'a1', 'a8') === 'mate' && f('r1bqk1nr/pppp1ppp/2n5/2b1p3/2B1P3/5N2/PPPP1PPP/RNBQK2R w KQkq -', 'e1', 'g1') === 'castle' && f(E.START, 'e2', 'e4') === 'center' && f(E.START, 'g1', 'f3') === 'dev' && f('4k3/8/8/3q4/8/8/3R4/4K3 w - -', 'd2', 'd5') === 'cap'; })());
}

(async () => {
  const b = await chromium.launch(); const ctx = await b.newContext(L.VIEWPORT);
  await ctx.addInitScript(() => { try { localStorage.clear(); } catch (e) {} window.__fast = true; window.__noFamily = true; });
  const p = await ctx.newPage(); const errs = []; p.on('pageerror', e => errs.push(e.message));
  await p.goto(L.URL); await L.noCoach(p);
  if (!(await p.evaluate(() => !!(window.CHESS && window.CHESS.register)))) {
    await p.addStyleTag({ content: fs.readFileSync(path.join(L.ROOT, 'chess.css'), 'utf8') });
    await p.addScriptTag({ content: fs.readFileSync(path.join(L.ROOT, 'chess.js'), 'utf8') });
  }
  await p.evaluate(() => { const O = window.OREN; O.save.story.intro = 1; O.save.set = { brk: 0, hide: {} }; if (!window.TAL.ACT['chess-board']) { window.CHESS.register(window.TAL.building); window.CHESS.register(window.TAL.building); } });
  ok('registered once as a building, in the "explore" door', await p.evaluate(() => window.TAL.BUILD.filter(b => b.id === 'chess').length <= 1 && !!window.TAL.ACT['chess-board'] && window.TAL.GROUPS.some(g => g.ids.includes(window.TAL.ACT['chess-board'].b.id))));
  const ovOpen = () => p.evaluate(() => !document.querySelector('#ov').hidden);
  const shot = async name => { if (!SHOTS) return; fs.mkdirSync(SHOTS, { recursive: true }); await p.screenshot({ path: path.join(SHOTS, `chess-${name}-${L.variant}.png`) }); };
  const solveAll = async (n = 60) => { for (let k = 0; k < n && !(await ovOpen()); k++) { await p.evaluate(() => window.CHESS.solve()); await L.sleep(160); } return ovOpen(); };
  const open = id => p.evaluate(id => { document.querySelector('#ov').hidden = true; window.TAL.ACT[id].run(() => {}); }, id);
  const acts = () => p.evaluate(() => { const b = window.TAL.ACT['chess-board'].b; return b.acts.filter(a => /^chess-/.test(a.id) && (!a.avail || a.avail())).map(a => a.id); });
  // #1742 every lesson opens with the coach: his story, the first task's squares lit one after the other on the board, then "עַכְשָׁו אַתָּה!"
  const coachOk = async (name, story) => { await L.sleep(400); const c = await p.evaluate(story => { const C = window.CHESS, F = window.FRIEND;
      return { told: C.COACHED.slice(-1)[0] === C.COACH[story], n: C.SHOW.sqs.length, lit: C.SHOW.lit, now: C.SHOW.now, said: !!F && F.said.slice(-1)[0] === C.NOW }; }, story);
    ok(`coach (${name}): his story, the move shown on the board (${c.n} squares lit one by one), then "now you"`, c.told && c.n > 0 && c.lit === c.n && c.now === 1 && c.said, JSON.stringify(c)); };

  await p.evaluate(() => window.TAL.openBuilding(window.TAL.ACT['chess-board'].b)); await L.sleep(200);
  ok('at first only "the board and the pieces" is open', eq(await acts(), ['chess-board']));
  await shot('hall-first');

  // ---- 1. board & names ----
  await open('chess-board'); await L.sleep(150);
  await shot('board-line');   // the coach's show: the star's row (or column) lit
  await coachOk('board', 'board');
  // #1742 the board itself first: rows / columns, then light / dark squares
  const ln = await p.evaluate(() => { const c = window.CHESS.cur, s = c.star, ok = [...c.ok]; const row = ok.every(x => (x >> 3) === (s >> 3)), col = ok.every(x => (x & 7) === (s & 7));
    const bad = [...Array(64).keys()].find(x => x !== s && !c.ok.has(x)); document.querySelector(`#sTal .cq[data-s="${bad}"]`).click();
    return { n: ok.length, row, col, star: !!document.querySelector(`#sTal .cq[data-s="${s}"] .czst`), still: window.__quiz.i === 0, q: document.querySelector('#sTal .qq').textContent }; });
  ok('board: the row / column task: the 7 other squares of the star\'s row (or column) are right, another square is refused', ln.n === 7 && (ln.row || ln.col) && ln.star && ln.still && /שׁוּרָה|עַמּוּד/.test(ln.q), JSON.stringify(ln));
  for (let k = 0; k < 4 && (await p.evaluate(() => window.__quiz.i)) < 1; k++) { await p.evaluate(() => window.CHESS.solve()); await L.sleep(160); }
  const cl = await p.evaluate(() => { const c = window.CHESS.cur, s = c.star, q = document.querySelector('#sTal .qq').textContent, dark = q.includes('כֵּהָה');
    const isDark = x => document.querySelector(`#sTal .cq[data-s="${x}"]`).classList.contains('dk');
    const near = x => Math.max(Math.abs((x & 7) - (s & 7)), Math.abs((x >> 3) - (s >> 3))) === 1;
    return { n: c.ok.size, right: [...c.ok].every(x => near(x) && isDark(x) === dark), all: [...Array(64).keys()].filter(x => near(x) && isDark(x) === dark).length === c.ok.size, a1: isDark(0) }; });
  ok('board: the light / dark task: the right squares are exactly the asked colour next to the star (a1 is dark)', cl.n > 0 && cl.right && cl.all && cl.a1, JSON.stringify(cl));
  // wrong answers on a find task are counted, right square ends it
  for (let k = 0; k < 8 && !(await p.evaluate(() => /אֵיפֹה/.test(document.querySelector('#sTal .qq').textContent))); k++) { await p.evaluate(() => window.CHESS.solve()); await L.sleep(160); }
  await shot('find');
  const findOk = await p.evaluate(() => { const q = document.querySelector('#sTal .qq').textContent; return q.includes('גַּע') && document.querySelectorAll('#sTal .czp').length === 32; });
  ok('find-the-piece task on the start position', findOk);
  ok('board & names finishes', await solveAll());
  ok('board: recorded, "how pieces move" opens', await p.evaluate(() => (window.TAL.S().tl['chess-board'] || {}).s === 3) && (await acts()).includes('chess-moves'));

  // ---- 2. moves, one piece at a time ----
  for (let k = 0; k < 6; k++) {
    await open('chess-moves'); await L.sleep(150);
    if (k === 0 || k === 4) await shot('demo-' + k);
    if (k === 0) {
      const cs = await p.evaluate(() => ({ said: window.CHESS.COACHED.slice(-1)[0], story: window.CHESS.COACH.R }));
      ok('coach: the lesson starts with the friend\'s story of the piece (rook = train on a track)', cs.said === cs.story && cs.story.includes('רַכֶּבֶת'), cs.said);
      await L.sleep(1200);
      ok('coach: the move is shown on the board (every square it reaches lights up), then "עַכְשָׁו אַתָּה!"', await p.evaluate(() => { const c = window.CHESS.cur; return c.shown().size === c.total && c.total > 0 && document.querySelectorAll('#sTal .cq .dot').length === c.total; }));
      ok('coach: the friend says "now you"', await p.evaluate(() => { const F = window.FRIEND; return !!F && F.said.some(x => x.includes(window.CHESS.NOW)); }));
    }
    if (k === 0) ok('demo: one green "▶ הַמְשֵׁךְ"', await p.evaluate(() => { const b = document.querySelectorAll('#sTal .bigbtn'); return b.length === 1 && b[0].textContent.includes('הַמְשֵׁךְ'); }));
    if (k === 0) ok('one instruction line per card (no second line)', await p.evaluate(() => !document.querySelector('#sTal .czsub')));
    const u = await p.evaluate(() => document.querySelector('#sTal .czhead b').textContent);
    await p.evaluate(() => window.CHESS.solve()); await L.sleep(150);   // "let's try"
    // the squares marked as targets are exactly the engine's legal destinations, and a wrong tap is refused
    const chk = await p.evaluate(() => { const C = window.CHESS.cur; const t = [...C.target]; const bad = [...Array(64).keys()].find(s => !C.target.has(s) && !document.querySelector(`#sTal .cq[data-s="${s}"] .czp`)); document.querySelector(`#sTal .cq[data-s="${bad}"]`).click(); return { n: t.length, bad }; });
    if (k === 0) await shot('moves-task');
    ok(`moves: ${u} has squares to find (${chk.n})`, chk.n > 0);
    ok(`moves: ${u} finishes`, await solveAll());
    if (k === 2) await shot('moves-result');
    if (k === 0) {
      ok('after the first piece lesson (rook) the mini games stay closed (they need every piece)', eq(await acts(), ['chess-board', 'chess-moves']), JSON.stringify(await acts()));
      const ds = await p.evaluate(() => ({ a: window.CHESS.dayStep(), step: window.CHESS.progress().step, mv: window.CHESS.ST().mv, st: (window.TAL.S().tl['chess-moves'] || {}).s }));
      ok('daily path: with board and moves at 2+ stars but pieces still to learn, chess stays on the path (moves again), parent step = 2', ds.a === 'chess-moves' && ds.step === 2 && ds.mv === 1 && ds.st >= 2, JSON.stringify(ds));
    }
  }
  ok('all six pieces learned; the mini games open next (unlock order: each step after 2+ stars on the one before)', await p.evaluate(() => window.CHESS.ST().mv === 6) && eq(await acts(), ['chess-board', 'chess-moves', 'chess-mini']));
  ok('unlock needs 2+ stars: 1 star on the board lesson keeps the next one closed', await p.evaluate(() => { const S = window.TAL.S(); const old = S.tl['chess-board'].s; S.tl['chess-board'].s = 1; const A = window.TAL.ACT['chess-moves']; const closed = !A.avail(); S.tl['chess-board'].s = old; return closed && A.avail(); }));

  // ---- 2b. mini games: each piece alone, the fewest moves ----
  await open('chess-mini'); await L.sleep(150); await shot('mini');
  ok('mini: the friend opens the lesson with his story', await p.evaluate(() => window.CHESS.COACHED.slice(-1)[0] === window.CHESS.COACH.mini));
  await coachOk('mini', 'mini');
  const goal = await p.evaluate(() => { const sub = document.querySelector('#sTal .czq .czsub'); const t = sub ? sub.textContent : ''; return { t, spoken: String(window.OREN.sayNow || '').includes('הַמַּטָּרָה'), digit: /\d/.test(t) }; });
  ok('mini: the goal line ("הַמַּטָּרָה: …") is in words and is spoken with the instruction', goal.t.includes('הַמַּטָּרָה') && goal.spoken && !goal.digit, JSON.stringify(goal));
  const mg = await p.evaluate(() => { const c = window.CHESS.cur; return { pc: c.pc, tg: c.tg.length, min: c.min, stars: document.querySelectorAll('#sTal .czst').length }; });
  ok('mini: the rook game shows its stars and has a fewest-moves goal', mg.pc === 'R' && mg.tg === 2 && mg.stars === 2 && mg.min === 2, JSON.stringify(mg));
  ok('mini: a square the rook cannot reach is refused (no move counted)', await p.evaluate(() => { const c = window.CHESS.cur; const E = window.CHESS.ENG; const bad = [...Array(64).keys()].find(s => s !== c.cur && (s & 7) !== (c.cur & 7) && (s >> 3) !== (c.cur >> 3)); document.querySelector(`#sTal .cq[data-s="${bad}"]`).click(); return c.moves === 0; }));
  // the rook collects the stars in the minimum number of moves
  const rm = await p.evaluate(() => { const c = window.CHESS.cur; c.solve(); return { moves: c.moves, min: c.min, left: c.left().length }; });
  ok('mini: the rook collects the stars in the minimum number of moves', rm.moves === rm.min && rm.left === 0, JSON.stringify(rm));
  await L.sleep(1700);
  // the knight game: the apple, reached in the fewest jumps; the bishop game keeps to its colour
  for (let k = 0; k < 5; k++) {
    const c = await p.evaluate(() => { const c = window.CHESS.cur; if (!c || !c.pc) return null; return { pc: c.pc, min: c.min, tg: c.tg.length }; });
    if (!c) break;
    if (c.pc === 'N') ok('mini: knight apple needs at least 2 jumps (not a one-step freebie)', c.min >= 2 && c.tg === 1, JSON.stringify(c));
    if (c.pc === 'B') ok('mini: bishop stars are all on one colour', await p.evaluate(() => { const c = window.CHESS.cur; const col = x => ((x & 7) + (x >> 3)) % 2; return c.tg.every(t => col(t) === col(c.cur)); }));
    const r2 = await p.evaluate(() => { const c = window.CHESS.cur; c.solve(); return c.moves === c.min; });
    ok('mini: ' + c.pc + ' game solved in its fewest moves', r2);
    await L.sleep(1700);
  }
  ok('mini lesson finishes', await solveAll());
  ok('capture opens after the mini games (2+ stars)', (await acts()).includes('chess-capture'));
  // the knight jumps; the pawn moves forward and captures diagonally (engine check from the UI side)
  ok('knight on b1 at the start: a3, c3', await p.evaluate(() => { const E = window.CHESS.ENG; return E.legal(E.fromFEN(E.START), E.sqOf('b1')).map(m => E.sqName(m.t)).sort().join() === 'a3,c3'; }));

  // ---- 3. capture ----
  await open('chess-capture'); await L.sleep(150); await shot('capture');
  ok('capture: exactly one black piece can be taken (engine)', await p.evaluate(() => { const E = window.CHESS.ENG, C = window.CHESS.cur; const pos = { b: C.b, t: 'w', c: '', ep: -1 }; const caps = new Set(E.legal(pos).filter(m => m.cap).map(m => m.t)); return caps.size === 1 && caps.has(C.target); }));
  const wc = await p.evaluate(() => { const C = window.CHESS.cur; const s = C.b.findIndex((x, k) => x && x === x.toLowerCase() && k !== C.target); document.querySelector(`#sTal .cq[data-s="${s}"]`).click(); return window.__quiz.i; });
  ok('capture: tapping the wrong black piece does not finish the task', wc === 0);
  // tap a black piece that is NOT the answer -> red, still waiting
  const wrongCap = await p.evaluate(() => { const cells = [...document.querySelectorAll('#sTal .cq')]; const blacks = cells.filter(c => c.querySelector('.czp.b')); return blacks.length; });
  ok('capture: three black pieces on the board', wrongCap === 3, String(wrongCap));
  await coachOk('capture', 'capture');
  // #1742 the last two tasks: two black pieces can be taken, one is guarded; the right one is the unguarded one
  for (let k = 0; k < 12 && (await p.evaluate(() => window.__quiz.i)) < 4; k++) { await p.evaluate(() => window.CHESS.solve()); await L.sleep(160); }
  await shot('capture-guarded');
  const gd = await p.evaluate(() => { const E = window.CHESS.ENG, C = window.CHESS.cur; const pos = { b: C.b, t: 'w', c: '', ep: -1 };
    const caps = E.legal(pos).filter(m => m.cap), tg = [...new Set(caps.map(m => m.t))]; const held = t => caps.filter(m => m.t === t).every(m => E.attacked(E.make(pos, m).b, t, 'b'));
    const r = { i: window.__quiz.i, n: tg.length, safe: !held(C.target), guarded: C.guarded != null && held(C.guarded) && C.guarded !== C.target };
    document.querySelector(`#sTal .cq[data-s="${C.guarded}"]`).click(); r.still = window.__quiz.i === 4; r.msg = document.querySelector('#sTal .czmsg').textContent.includes('שָׁמוּר'); return r; });
  ok('capture: two black pieces can be taken, one guarded; taking the guarded one is refused ("it is guarded")', gd.i === 4 && gd.n === 2 && gd.safe && gd.guarded && gd.still && gd.msg, JSON.stringify(gd));
  ok('capture finishes', await solveAll());
  ok('check opens after capture', (await acts()).includes('chess-check'));

  // ---- 4. check ----
  await open('chess-check'); await L.sleep(150); await shot('is-check');
  await coachOk('check', 'check');
  const ans = await p.evaluate(() => window.__quiz.ans);
  ok('is-the-king-in-check: yes/no answer matches the engine', await p.evaluate(() => { const E = window.CHESS.ENG, C = window.CHESS.cur; return (C.ans() === 0) === E.inCheck(C.pos) && C.pos.b.includes('k'); }));
  for (let k = 0; k < 6 && !(await p.evaluate(() => document.querySelector('#sTal .qq').textContent.includes('הַצֵּל'))); k++) { await p.evaluate(() => window.CHESS.solve()); await L.sleep(160); }
  await shot('escape');
  // a move that leaves the king in check is refused
  ok('escape: the king in check is marked', await p.evaluate(() => !!document.querySelector('#sTal .cq.chk')));
  const ref = await p.evaluate(() => {
    const E = window.CHESS.ENG, C = window.CHESS.cur, pos = C.pos;
    const bad = E.pseudo(pos, C.K).find(m => E.inCheck(E.make(pos, m), 'w'));
    if (!bad) return { skip: 1 };
    document.querySelector(`#sTal .cq[data-s="${bad.t}"]`).click();
    return { msg: document.querySelector('#sTal .czmsg').textContent, still: window.CHESS.cur.pos === pos };
  });
  ok('escape: a king move that stays in check is refused ("still check")', ref.skip || (ref.msg.includes('עֲדַיִן שַׁח') && ref.still), JSON.stringify(ref));
  ok('check lesson finishes', await solveAll());
  ok('mate opens after check', (await acts()).includes('chess-mate'));

  // ---- 5. mate in one ----
  await open('chess-mate'); await L.sleep(150);
  await coachOk('mate', 'mate');
  // a non-mating legal move is refused with "not mate"
  const nm = await p.evaluate(() => {
    const E = window.CHESS.ENG; const fen = E.PUZ[0]; const pos = E.fromFEN(fen);
    const m = E.legal(pos).find(x => E.status(E.make(pos, x)) !== 'mate');
    document.querySelector(`#sTal .cq[data-s="${m.f}"]`).click(); const dots = document.querySelectorAll('#sTal .cq .dot,#sTal .cq .ring').length;
    document.querySelector(`#sTal .cq[data-s="${m.t}"]`).click();
    return { dots, msg: document.querySelector('#sTal .czmsg').textContent };
  });
  ok('mate: selecting a piece shows its moves; a non-mate move is refused', nm.dots > 0 && nm.msg.includes('לֹא מָט'), JSON.stringify(nm));
  await shot('mate');
  ok('mate puzzles finish (level 1)', await solveAll());
  ok('mate level 2 next time', await p.evaluate(() => window.CHESS.ST().mate === 2));
  await open('chess-mate'); await L.sleep(150); await shot('mate-2');
  ok('mate puzzles finish (level 2)', await solveAll());

  // ---- 5b. the opening ideas ----
  ok('the opening ideas open after mate (2+ stars)', (await acts()).includes('chess-open') && !(await acts()).includes('chess-play'));
  await open('chess-open'); await L.sleep(150); await shot('open');
  ok('open: the friend tells the idea first', await p.evaluate(() => window.CHESS.COACHED.slice(-1)[0] === window.CHESS.COACH.open));
  await coachOk('open', 'open');
  ok('open: a non-centre move is refused (still on task 1)', await p.evaluate(() => { const E = window.CHESS.ENG; const pos = E.fromFEN(E.START); const m = E.legal(pos).find(x => E.sqName(x.f) === 'a2' && E.sqName(x.t) === 'a3'); document.querySelector(`#sTal .cq[data-s="${m.f}"]`).click(); document.querySelector(`#sTal .cq[data-s="${m.t}"]`).click(); return window.__quiz.i === 0; }));
  ok('opening lesson finishes (centre, knight, bishop, castle)', await solveAll());
  ok('open: the castle task is a real castle (engine)', await p.evaluate(() => { const E = window.CHESS.ENG; const p = E.fromFEN('r1bqk1nr/pppp1ppp/2n5/2b1p3/2B1P3/5N2/PPPP1PPP/RNBQK2R w KQkq -'); return E.legal(p).some(m => m.cs === 'K'); }));

  // ---- 6. game vs the gentle bot ----
  ok('game opens after the opening lesson', (await acts()).includes('chess-play'));
  await open('chess-play'); await L.sleep(200); await shot('game-start');
  await coachOk('game', 'game');
  ok('game: one instruction line + a big arrow hint for the first move; no a–h/1–8 labels', await p.evaluate(() => document.querySelectorAll('#sTal .czarrow').length === 1 && document.querySelectorAll('#sTal .czq,#sTal .czsub').length === 0 && !document.querySelector('#sTal .rk,#sTal .fl') && !/[a-h][1-8]|\b[1-8]\b/.test(document.querySelector('#sTal .czb').textContent)));
  // #7: the one line is short, spoken, and points at the arrow; the arrow shows a legal first move (e2 → e4)
  const gi = await p.evaluate(() => { const t = document.querySelector('#sTal .czmsg').textContent; const s = String(window.OREN.sayNow || '');
    const ln = document.querySelector('#sTal .czarrow line'); return { t, spoken: s.includes('הַחֵץ') || s.includes('החץ'), x1: ln && +ln.getAttribute('x1'), y1: ln && +ln.getAttribute('y1') }; });
  ok('game: the start line is short, spoken and points at the arrow', gi.t.includes('הַחֵץ') && gi.t.replace(/[֑-ׇ]/g, '').length <= 32 && gi.spoken, JSON.stringify(gi));
  ok('game: the arrow starts on the e2 pawn', gi.x1 === 4 * 12.5 + 6.25 && gi.y1 === 6 * 12.5 + 6.25, JSON.stringify(gi));
  // the friend's hint: points at one of the kid's pieces in the friend's words, and never plays a move
  const hn = await p.evaluate(() => { const C = window.CHESS; const before = JSON.stringify(C.cur.pos); const m = C.cur.hint(); const F = window.FRIEND; return { same: JSON.stringify(C.cur.pos) === before, turn: C.cur.pos.t, piece: !!m, marked: document.querySelectorAll('#sTal .cq.hint').length, line: C.COACHED.slice(-1)[0], said: F ? F.said.slice(-1)[0] : '', hints: C.cur.hints, line2: C.hintLine('N') }; });
  ok('hint: the board is unchanged and it is still the kid\'s turn (the hint never makes a move)', hn.same && hn.turn === 'w' && hn.piece, JSON.stringify(hn));
  ok('hint: one piece is marked and the friend says "maybe look at your knight?" style line', hn.marked === 1 && hn.line2 === 'אוּלַי תִּסְתַּכֵּל עַל הַפָּרָשׁ שֶׁלְּךָ?' && hn.hints === 1, JSON.stringify(hn));
  if (SHOTS) await L.sleep(250);   // the friend's bubble is in (fast mode keeps it only a moment)
  await shot('game-hint');
  ok('hint: the "רֶמֶז" button is on the game screen', await p.evaluate(() => [...document.querySelectorAll('#sTal .czhint')].some(b => b.textContent.includes('רֶמֶז'))));
  ok('game: the level starts at 1 and the bot at that level is legal (browser engine)', await p.evaluate(() => { const C = window.CHESS, E = C.ENG; if (C.cur.lvl !== 1) return false; for (const lvl of [1, 2, 3]) { const pos = E.fromFEN(E.START); for (let k = 0; k < 20; k++) { const m = C.botMove(pos, lvl); if (!E.legal(pos).some(x => x.f === m.f && x.t === m.t)) return false; } } return true; }));
  await p.evaluate(() => { const C = window.CHESS, E = C.ENG; C.cur.play(E.legal(C.cur.pos).find(m => E.sqName(m.f) === 'e2' && E.sqName(m.t) === 'e4')); });
  ok('game: the arrow goes away after the first move', await p.evaluate(() => !document.querySelector('#sTal .czarrow')));
  const g = await p.evaluate(async () => {
    const C = window.CHESS, E = C.ENG; const sleep = ms => new Promise(r => setTimeout(r, ms));
    let moves = 0, illegal = 0;
    for (let k = 0; k < 400; k++) {
      if (!document.querySelector('#ov').hidden) break;
      const cur = C.cur; if (!cur || !cur.pos) break; const pos = cur.pos;   // the game is over: the best-move screen has no position
      if (pos.t !== 'w') { await sleep(60); continue; }
      const ms = E.legal(pos); if (!ms.length) { await sleep(60); continue; }
      // a simple attacker for the test: mate if possible, else take the biggest piece, else random
      const V = { q: 9, r: 5, b: 3, n: 3, p: 1, '': 0 };
      const mate = ms.find(m => E.status(E.make(pos, m)) === 'mate');
      const m = mate || ms.slice().sort((a, b) => V[b.cap] - V[a.cap] || Math.random() - .5)[0];
      cur.play(m); moves++; await sleep(80);
      if (C.cur && C.cur.pos === pos) illegal++;
    }
    let best = null; for (let k = 0; k < 40 && document.querySelector('#ov').hidden; k++) { if (C.cur && C.cur.best) { best = { f: E.sqName(C.cur.best.m.f), t: E.sqName(C.cur.best.m.t), txt: document.querySelector('#sTal .qq').textContent, board: document.querySelectorAll('#sTal .cq.good').length }; C.solve(); } await sleep(100); }
    return { best, moves, illegal, over: !document.querySelector('#ov').hidden, title: document.querySelector('#ov h2') && document.querySelector('#ov h2').textContent };
  });
  ok('game: every move accepted, the bot answers, the game ends (an early mate is a valid end)', g.illegal === 0 && g.over && g.moves >= 1, JSON.stringify(g));
  await shot('game-end');
  ok('game: after the game the friend shows the kid\'s best move on a board, then the result', !!g.best && g.best.board === 1 && g.best.txt.includes('הֲכִי יָפֶה') && g.over, JSON.stringify(g.best));
  ok('game recorded', await p.evaluate(() => (window.TAL.S().tl['chess-play'] || {}).n >= 1));
  // the bot never makes an illegal move, prefers captures
  ok('bot: only legal moves, takes when it can', await p.evaluate(() => { const C = window.CHESS, E = C.ENG; const pos = E.fromFEN('rnbqkbnr/pppp1ppp/8/4p3/3P4/8/PPP1PPPP/RNBQKBNR b KQkq -'); const key = m => m.f + '-' + m.t; const lg = new Set(E.legal(pos).map(key));
    for (let k = 0; k < 40; k++) { const m = C.botMove(pos); if (!lg.has(key(m)) || !m.cap) return false; } return true; }));
  // a game in progress: screenshot mid-game on a fresh board
  await open('chess-play'); await L.sleep(150);
  await p.evaluate(async () => { const C = window.CHESS, E = C.ENG; const s = ms => new Promise(r => setTimeout(r, ms)); for (const mv of [['e2', 'e4'], ['g1', 'f3'], ['f1', 'c4']]) { while (C.cur.pos.t !== 'w') await s(30); const m = E.legal(C.cur.pos).find(x => E.sqName(x.f) === mv[0] && E.sqName(x.t) === mv[1]); if (m) C.cur.play(m); await s(120); } document.querySelector(`#sTal .cq[data-s="${E.sqOf('d1')}"]`).click(); });
  await L.sleep(150); await shot('game-mid');
  ok('no horizontal scroll', await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
  const sk = await p.evaluate(() => window.CHESS.skills());
  ok('parent skill "שחמט" with stars and plays', sk.length === 1 && sk[0].name === 'שחמט' && sk[0].plays >= 6, JSON.stringify(sk));
  // ---- the daily path offers one chess lesson, the parent day view shows the step ----
  const dp = await p.evaluate(() => { const C = window.CHESS; const a = C.dayStep(); const pr = C.progress(); return { a, pr }; });
  ok('daily path: after the course is played to the game the next lesson to offer is none (long game never on the path)', dp.a === null, JSON.stringify(dp));
  const dp2 = await p.evaluate(() => { const C = window.CHESS; const S = window.TAL.S(); const keep = JSON.parse(JSON.stringify(S.tl)); S.tl['chess-mini'].s = 1; const a = C.dayStep(); const pr = C.progress(); S.tl = keep; return { a, step: pr.step }; });
  ok('daily path: offers the first lesson with under 2 stars (here the mini games), parent step = 3', dp2.a === 'chess-mini' && dp2.step === 3, JSON.stringify(dp2));
  // a tap during the coach's show ends it quietly ("now you" not said over the kid's play) and gives the screen's auto-read back (#398)
  const tp = await p.evaluate(async () => { const C = window.CHESS, F = window.FRIEND, n0 = F.said.length; document.querySelector('#ov').hidden = true; window.TAL.ACT['chess-capture'].run(() => {});
    document.querySelector('#sTal .tq').dispatchEvent(new PointerEvent('pointerdown', { bubbles: true })); await new Promise(r => setTimeout(r, 400));
    return { now: C.SHOW.now, lit: document.querySelectorAll('#sTal .cq.lit').length, nowSaid: F.said.slice(n0).includes(C.NOW), held: (window.__autoSaid || 0) > Date.now() }; });
  ok('coach: a tap during the show stops it quietly and gives the auto-read back', tp.now === 0 && tp.lit === 0 && !tp.nowSaid && !tp.held, JSON.stringify(tp));
  // choose() really puts the chess lesson on the day's first path (never swapped out), and never on a bonus path
  const cp = await p.evaluate(() => { const T = window.TAL, S = T.S(); const keep = JSON.parse(JSON.stringify(S.tl)), kd = S.daily, bad = [];
    for (let i = 0; i < 12; i++) { S.tl['chess-mini'].s = 1; delete S.daily; T.chooseDay(['math', 'readg'][i % 2], null, 1); const t = S.daily.t.slice(); if (!t.includes('chess-mini')) bad.push('first: ' + t.join());
      S.tl['chess-mini'].s = 3; S.tl['chess-capture'].s = 1; T.newDay(); const t2 = S.daily.t.slice(t.length); if (t2.some(x => /^chess-/.test(x))) bad.push('bonus: ' + t2.join()); S.tl = JSON.parse(JSON.stringify(keep)); }
    // a together path keeps its own shape (#424): no chess lesson on it
    S.tl['chess-mini'].s = 1; delete S.daily; T.chooseDay('tog', null, 1); const tg = S.daily.t.slice(); if (tg.some(x => /^chess-/.test(x))) bad.push('together: ' + tg.join());
    S.tl = keep; S.daily = kd; return bad; });
  ok('daily path: choose() puts the chess lesson on the first path every time, never on a bonus or together path', cp.length === 0, cp.slice(0, 3).join(' | '));
  ok('parent day view: shows the chess step reached', await p.evaluate(() => { const O = window.OREN; const box = document.createElement('div'); const secs = []; window.PDAY.view(box, { sec: (b, t, html) => { secs.push(t + '|' + (html || '')); const d = document.createElement('div'); d.innerHTML = html || ''; b.appendChild(d); return d; } }); return secs.some(x => x.startsWith('שחמט|') && /שלב \d+ מתוך 8/.test(x)) || secs.some(x => x.startsWith('שחמט|') && x.includes('סיים')); }));
  ok('no JS errors', errs.length === 0, errs.slice(0, 5).join(' | '));
  await b.close(); L.finish('chess', res);
})();
