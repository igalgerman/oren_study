// Chess course part 3 (#1749): checkmate patterns and simple endgames with the friend coach (6 chapters: back-rank mate, queen + king, the ladder, rook + king, pawns, stalemate).
// Part A (node): the rules engine judges every position: white to move, a legal position, the goal (mate, or a safe promotion) can be FORCED in K moves and the written move is one of the forcing ones;
//   the defending bot never gives a win away (it keeps the draw when the kid errs, and every winning line against it ends in the goal); stalemate detection, the stalemate chapter's traps.
// Part B (browser): the coach's demo, the practice vs the bot, the hint ladder, a stalemate is explained gently and taken back, the unlock order, progress for the parent, the synced save.
// Usage: node tests/chess3.test.js [desktop|phone]     SHOTS=<dir> saves screenshots there.
const { chromium } = require('playwright');
const fs = require('fs'), path = require('path');
const L = require('./lib.js');
const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
const E = require('../chess.js');
const SHOTS = process.env.SHOTS && process.env.SHOTS !== '1' ? process.env.SHOTS : null;
const IDS = ['chess-backrank', 'chess-qmate', 'chess-ladder', 'chess-rmate', 'chess-pawn', 'chess-stale'];
const mv = m => E.sqName(m.f) + E.sqName(m.t);

// ---- A. the engine judges every position (node, no browser) ----
const SRC = fs.readFileSync(path.join(L.ROOT, 'chess.js'), 'utf8');
const ENDG = (() => { const w = { OREN: { sfx: {}, D: x => x, persist() {}, setScreen() {}, addGems() {}, floatText() {}, later() {}, say() {}, save: {} }, TAL: {} };
  const O = w.OREN; O.h = () => ({}); O.$ = () => null; O.pick = a => a[0]; O.shuffle = a => a; O.ICON = {}; w.TAL = { S: () => ({ tl: {}, cz: {} }), building() {}, hudT() {}, progressBar() {}, record() {}, result() {}, plainHe: x => x, GROUPS: [] };
  try { const f = new Function('window', 'module', 'document', SRC.replace("if(typeof window==='undefined')return;", '')); f(w, undefined, {}); } catch (e) { ok('chess.js loads with a fake window', false, e.message); }
  return w.CHESS && w.CHESS.ENDG; })();
ok('six endgame chapters, in the order back-rank, queen+king, ladder, rook+king, pawns, stalemate', !!ENDG && ENDG.length === 6 && ENDG.map(t => t.id).join() === IDS.join());
// stalemate detection
ok('stalemate detection: king h8 vs queen f7 + king g6, black to move, not in check = stale', E.status(E.fromFEN('7k/5Q2/6K1/8/8/8/8/8 b - -')) === 'stale');
ok('mate detection: queen g7 next to the king = mate (not stale)', E.status(E.fromFEN('7k/6Q1/6K1/8/8/8/8/8 b - -')) === 'mate');
ok('a king with a free square is neither mate nor stale', E.status(E.fromFEN('7k/8/6K1/8/8/Q7/8/8 b - -')) === '');
const KIDT = [];
const hebBad = t => (t.match(/[\u05D0-\u05EA\u05B0-\u05C7]+/g) || []).some(w => (w.match(/[\u05D0-\u05EA]/g) || []).length > 1 && !/[\u05B0-\u05C7]/.test(w));
for (const ch of ENDG || []) {
  const goal = ch.goal || 'mate'; ok(`${ch.id}: 5-6 practice positions (${ch.puz.length}) and a coach story`, ch.puz.length >= 4 && ch.puz.length <= 6 && ch.story.length > 20);
  let traps = 0;
  for (const z of [{ fen: ch.demo.fen, sol: ch.demo.sol, demo: 1 }, ...ch.puz]) {
    const p = E.fromFEN(z.fen); const lg = E.legal(p); const sol = lg.find(m => mv(m) === z.sol);
    const K = E.winIn(p, 6, goal); const W = K ? E.winMoves(p, K, goal) : [];
    const stalemating = lg.filter(m => E.status(E.make(p, m)) === 'stale');
    const bpos = E.fromFEN(z.fen.replace(' w ', ' b '));
    if (z.demo && ch.demo.stale) {
      ok(`${ch.id} demo ${z.fen.split(' ')[0]}: the coach's demo move really is a stalemate`, !!sol && E.status(E.make(p, sol)) === 'stale');
      continue; }
    ok(`${ch.id}${z.demo ? ' demo' : ''} ${z.fen.split(' ')[0]}: white to move, a legal position (black not in check), the goal (${goal}) is FORCED in ${K} moves, and ${z.sol} is one of the forcing moves`,
      p.t === 'w' && !E.inCheck(bpos) && K >= 1 && !!sol && W.some(m => mv(m) === z.sol), JSON.stringify({ K, win: W.map(mv) }));
    if (!z.demo && ch.id === 'chess-stale') { traps += stalemating.length ? 1 : 0; ok(`chess-stale ${z.sol} ${z.fen.split(' ')[0]}: a tempting move would stalemate the king (a real trap)`, stalemating.length > 0 && !W.some(m => stalemating.includes(m)), stalemating.map(mv).join()); }
    if (!z.demo) {
      // every forcing line against the bot reaches the goal within K moves (a winning move at every step; the bot never stalemates itself and never gets away)
      const walk = (q, k, d) => { if (k < 1) return false; const ws = E.winMoves(q, k, goal); if (!ws.length) return false;
        return ws.every(m => { const a = E.make(q, m); if (goal === 'mate' ? E.status(a) === 'mate' : (m.pr === 'Q')) return true; if (d > 6) return false; const b = E.defend(a, goal, k - 1 || 1); return !!b && walk(E.make(a, b), k - 1, d + 1); }); };
      ok(`${ch.id} ${z.fen.split(' ')[0]}: every winning line against the defending bot reaches the goal in at most ${K} moves`, walk(p, K, 0));
      // the bot never blunders a draw: when the kid errs (a move that does not force the win), the bot's reply keeps the draw whenever some reply does
      if (K >= 2) { const horizon = Math.min(K, 5); let bad = [];
        for (const m of lg) { if (m.pr && m.pr !== 'Q') continue; const a = E.make(p, m); if (E.status(a) === 'stale' || E.winMoves(p, K, goal).includes(m)) continue;
          const rs = E.legal(a); if (!rs.length) continue; const keeps = rs.filter(r => !E.wins(E.make(a, r), horizon, goal)); if (!keeps.length) continue;
          const b = E.defend(a, goal, horizon); if (E.wins(E.make(a, b), horizon, goal)) bad.push(mv(m) + '/' + mv(b)); }
        ok(`${ch.id} ${z.fen.split(' ')[0]}: after a careless move the bot never blunders a draw into a loss (within ${horizon} moves)`, bad.length === 0, bad.join()); }
    }
  }
  if (ch.id === 'chess-stale') ok('stalemate chapter: every practice position has a stalemate trap', traps === ch.puz.length, traps);
  KIDT.push(ch.name, ch.story, ch.ask, ch.right, ch.done, ch.clue('הַמַּלְכָּה', 1), ch.clue('הַצְּרִיחַ', 0), ch.ans('הַמַּלְכָּה', 1), ch.ans('הַצְּרִיחַ', 0), ...ch.puz.map(z => z.tip).filter(Boolean));
}
// opposition (king in front of the pawn): the kid must see the long way; the pawn chapter's last two positions need more than one move
const PW = (ENDG || []).find(t => t.id === 'chess-pawn');
ok('pawn chapter: the last two positions are the king-and-pawn ones (several moves, the king goes first, a hint in kid words)', !!PW && PW.puz.slice(-2).every(z => E.winIn(E.fromFEN(z.fen), 6, 'queen') >= 4 && z.tip.includes('פָּנִים אֶל פָּנִים') && E.legal(E.fromFEN(z.fen)).find(m => mv(m) === z.sol).pc === 'K'));
if (PW) { // a pawn push that throws the win away is answered with the move that holds the draw
  const bad = []; for (const z of PW.puz.slice(-2)) { const p = E.fromFEN(z.fen); const push = E.legal(p).filter(m => m.pc === 'P' && !E.winMoves(p, 6, 'queen').includes(m));
    for (const m of push) { const a = E.make(p, m); const b = E.defend(a, 'queen', 6); if (E.winIn(E.make(a, b), 6, 'queen')) bad.push(z.fen.split(' ')[0] + ':' + mv(m) + '/' + mv(b)); } }
  ok('opposition: after a hasty pawn push the bot holds the draw (the kid has to use the king first)', bad.length === 0, bad.join()); }
ok('kid text: Hebrew with full nikud, no digits, no squares like e4', KIDT.length > 40 && KIDT.every(t => !/\d/.test(t) && !/\b[a-h][1-8]\b/.test(t) && !hebBad(t)), KIDT.filter(t => /\d/.test(t) || /\b[a-h][1-8]\b/.test(t) || hebBad(t)).join('|').slice(0, 300));
ok('kid text: positive tone (no "wrong", no scolding)', KIDT.every(t => !/לא נכון|טעית|שגיאה|נכשלת|אסור|הפסדת/.test(t)));

(async () => {
  const b = await chromium.launch(); const ctx = await b.newContext(L.VIEWPORT);
  await ctx.addInitScript(() => { try { localStorage.clear(); } catch (e) {} window.__fast = true; window.__noFamily = true; });
  const p = await ctx.newPage(); const errs = []; p.on('pageerror', e => errs.push(e.message));
  await p.goto(L.URL); await L.noCoach(p);
  if (!(await p.evaluate(() => !!(window.CHESS && window.CHESS.register && window.CHESS.ENDG)))) {
    await p.addStyleTag({ content: fs.readFileSync(path.join(L.ROOT, 'chess.css'), 'utf8') });
    await p.addScriptTag({ content: fs.readFileSync(path.join(L.ROOT, 'chess.js'), 'utf8') });
  }
  await p.evaluate(() => { const O = window.OREN; O.save.story.intro = 1; O.save.set = { brk: 0, hide: {} }; if (!window.TAL.ACT['chess-board']) { window.CHESS.register(window.TAL.building); window.CHESS.register(window.TAL.building); } });
  const ovOpen = () => p.evaluate(() => !document.querySelector('#ov').hidden);
  const shot = async name => { if (!SHOTS) return; fs.mkdirSync(SHOTS, { recursive: true }); await p.screenshot({ path: path.join(SHOTS, `chess3-${name}-${L.variant}.png`) }); };
  const open = id => p.evaluate(id => { document.querySelector('#ov').hidden = true; window.TAL.ACT[id].run(() => {}); }, id);
  const avail = id => p.evaluate(id => { const a = window.TAL.ACT[id]; return !a.avail || !!a.avail(); }, id);
  const setStars = (id, s) => p.evaluate(([id, s]) => { const S = window.TAL.S(); S.tl[id] = Object.assign(S.tl[id] || {}, { s, n: (S.tl[id] || {}).n || 1 }); }, [id, s]);
  const fenOf = () => p.evaluate(() => { const c = window.CHESS.cur; return c && c.pos ? window.CHESS.ENG.toFEN(c.pos) : null; });
  const quizI = () => p.evaluate(() => window.__quiz && window.__quiz.i);

  // ---- B1. unlock order: a chapter opens after 2+ stars on the one before it (the first after the last tactics chapter) ----
  await p.evaluate(() => { const S = window.TAL.S(); S.tl = {}; });
  ok('the endgame chapters are closed until the tactics are done', !(await avail('chess-backrank')));
  await setStars('chess-trade', 1); ok('1 star on the last tactics chapter keeps them closed', !(await avail('chess-backrank')));
  await setStars('chess-trade', 2); ok('2 stars on the last tactics chapter open chapter 1 (back-rank mate) and only that one', (await avail('chess-backrank')) && !(await avail('chess-qmate')));
  let order = true, why = [];
  for (let i = 0; i < IDS.length - 1; i++) {
    await setStars(IDS[i], 1); const closed = !(await avail(IDS[i + 1]));
    await setStars(IDS[i], 2); const open1 = await avail(IDS[i + 1]); const next2 = i + 2 < IDS.length ? !(await avail(IDS[i + 2])) : true;
    if (!(closed && open1 && next2)) { order = false; why.push(IDS[i]); }
  }
  ok('unlock order: each chapter opens after 2+ stars on the one before (1 star is not enough), never two at once', order, why.join());
  await p.evaluate(() => { const S = window.TAL.S(); S.tl = {}; window.CHESS.unlockAll(); });

  // ---- B2. the six chapters: demo, practice against the bot, hint ladder, stalemate ----
  let hintDone = false, botDone = false;
  for (let ci = 0; ci < IDS.length; ci++) {
    const id = IDS[ci];
    await open(id); await L.sleep(150);
    const ch = await p.evaluate(id => { const t = window.CHESS.ENDG.find(x => x.id === id); return { story: t.story, n: t.puz.length, name: t.name }; }, id);
    let sh = null; for (let k = 0; k < 80; k++) { sh = await p.evaluate(() => Object.assign({}, window.CHESS.SHOW)); if (sh.said) break; await L.sleep(50); }
    const dm = await p.evaluate(() => { const c = window.CHESS.cur; return { coached: c && c.coached, said: window.CHESS.COACHED.slice(-1)[0], sqs: c && c.demo ? c.demo.sqs.length : 0, btn: [...document.querySelectorAll('#sTal .bigbtn')].length }; });
    ok(`${id}: the friend tells the story, the squares light up one after the other, then the move is shown`, dm.coached === id && dm.said === ch.story && sh.said && sh.n >= 2 && sh.shown === sh.n && sh.n === dm.sqs, JSON.stringify({ sh, dm }));
    if (ci === 0) await shot('demo');
    await L.sleep(1800);
    ok(`${id}: the demo move is played on the board after the lights (the last move is marked), one green continue button`, (await p.evaluate(() => document.querySelectorAll('#sTal .cq.last').length === 2)) && dm.btn === 1);
    await p.evaluate(() => window.CHESS.solve()); await L.sleep(200);
    let played = 0;
    for (let k = 0; k < ch.n + 1 && !(await ovOpen()); k++) {
      const info = await p.evaluate(() => { const c = window.CHESS.cur; return { puz: !!(c && c.pz), i: window.__quiz.i, K: c && c.K }; });
      if (!info.puz) break;
      if (!hintDone) {
        const f0 = await fenOf(); const i0 = await quizI();
        const st = await p.evaluate(() => { const c = window.CHESS.cur; const out = []; for (let t = 0; t < 2; t++) { c.hb.tap(); out.push({ step: c.hb.step, hs: c.hs, fen: window.CHESS.ENG.toFEN(c.pos), i: window.__quiz.i, good: document.querySelectorAll('#sTal .cq.good').length }); } return out; });
        ok('#2464 hint ladder (look, idea): the board is never changed, the task goes on, no answer square is shown, hint 2 marks the piece that moves', st.every(o => o.fen === f0 && o.i === i0 && o.good === 0) && st[1].hs != null && st[0].hs == null, JSON.stringify(st));
        await shot('hint');
        const refused = await p.evaluate(() => { const c = window.CHESS.cur, E = window.CHESS.ENG; const bad = E.legal(c.pos).find(m => E.status(E.make(c.pos, m)) !== 'stale' && !E.winMoves(c.pos, c.K, c.goal).some(g => g.f === m.f && g.t === m.t)); if (!bad) return { none: 1 }; document.querySelector(`#sTal .cq[data-s="${bad.f}"]`).click(); document.querySelector(`#sTal .cq[data-s="${bad.t}"]`).click(); return { i: window.__quiz.i, msg: document.querySelector('#sTal .czmsg').textContent, fen: window.CHESS.ENG.toFEN(c.pos) }; });
        ok('a legal move that does not force the win is refused kindly, the board stays and the puzzle goes on', refused.none || (refused.i === i0 && refused.msg.includes('נַסֵּה') && refused.fen === f0), JSON.stringify(refused));
        hintDone = true;
      }
      if (id === 'chess-qmate' && k === 0) {
        // #2275 a dead tap (no piece chosen yet, empty or black square) gives a short friendly signal and changes nothing; a white piece still selects
        const f0 = await fenOf(); const i0 = await quizI();
        const r = await p.evaluate(() => { const c = window.CHESS.cur; const dead = []; for (let s = 0; s < 64; s++) { const x = c.pos.b[s]; if (!x || x === x.toLowerCase()) dead.push(s); }
          const msg = () => document.querySelector('#sTal .czmsg'); const out = [];
          for (const s of dead.slice(0, 3)) { msg().textContent = ''; document.querySelector(`#sTal .cq[data-s="${s}"]`).click(); out.push(msg().textContent); }
          const w = c.pos.b.findIndex(x => x && x === x.toUpperCase()); document.querySelector(`#sTal .cq[data-s="${w}"]`).click();
          return { out, sel: document.querySelectorAll('#sTal .cq.sel').length, want: window.CHESS.DEAD_MSG }; });
        ok('chess-qmate: a tap on an empty or black square before choosing a piece gives the friendly signal, the board stays, a white piece still selects', r.out.length === 3 && r.out.every(m => m === r.want && m.includes('כְּלִי')) && r.sel === 1 && (await fenOf()) === f0 && (await quizI()) === i0, JSON.stringify(r));
        await p.evaluate(() => document.querySelector('#sTal .cq.sel').click());
      }
      if (id === 'chess-stale' && k === 0) {
        // a stalemating move is shown, explained gently (no scolding), then taken back; the puzzle goes on
        const f0 = await fenOf(); const i0 = await quizI();
        const r = await p.evaluate(() => { const c = window.CHESS.cur, E = window.CHESS.ENG; const m = E.legal(c.pos).find(x => E.status(E.make(c.pos, x)) === 'stale'); document.querySelector(`#sTal .cq[data-s="${m.f}"]`).click(); document.querySelector(`#sTal .cq[data-s="${m.t}"]`).click(); return { msg: document.querySelector('#sTal .czmsg').textContent, stales: c.stales, want: window.CHESS.STALE_MSG }; });
        ok('stalemate: the move is shown, "פָּט" is explained gently and the kid tries again', r.msg === r.want && r.msg.includes('פָּט') && r.msg.includes('בְּסֵדֶר') && r.stales === 1 && (await quizI()) === i0, JSON.stringify(r));
        await shot('stalemate'); await L.sleep(400);
        ok('stalemate: after the explanation the board is back where it was', (await fenOf()) === f0, await fenOf());
      }
      if (!botDone && info.K >= 2) {
        // the bot answers: after the kid's first move black moves and it is white's turn again
        const f0 = await fenOf(); await p.evaluate(() => window.CHESS.cur.solve()); await L.sleep(100);
        const f1 = await p.evaluate(() => window.CHESS.ENG.toFEN(window.CHESS.cur.pos)); await L.sleep(200);
        const aft = await p.evaluate(() => { const c = window.CHESS.cur; return c && c.pos ? { fen: window.CHESS.ENG.toFEN(c.pos), t: c.pos.t, moves: c.moves } : null; });
        ok('the defending bot replies to the kid\'s move (it is white\'s turn again, the position changed)', !!aft && aft.t === 'w' && aft.moves >= 1 && aft.fen !== f0, JSON.stringify(aft));
        botDone = true; await shot('bot');
      }
      // play it to the end: the kid's winning moves against the bot
      let guard = 0; const i0 = info.i;
      while (guard++ < 14 && !(await ovOpen()) && (await quizI()) === i0) { await p.evaluate(() => window.CHESS.cur.solve()); await L.sleep(120); }
      played++; for (let w = 0; w < 40 && !(await ovOpen()) && (await quizI()) === i0; w++) await L.sleep(60);
    }
    ok(`${id}: ${ch.n} practice positions won, the "you did it" result card shows`, played >= ch.n && await ovOpen(), JSON.stringify({ played, n: ch.n }));
    if (ci === 1) await shot('result');
    ok(`${id}: recorded with stars, and it is in the saved game (synced with the rest)`, await p.evaluate(id => (window.TAL.S().tl[id] || {}).s >= 1 && JSON.stringify(window.OREN.save).includes(id), id));
  }

  // ---- B3. the parent day view and the daily path show the chapter ----
  const pr = await p.evaluate(() => { const C = window.CHESS, S = window.TAL.S(); const keep = JSON.parse(JSON.stringify(S.tl)); C.unlockAll(); S.tl['chess-ladder'].s = 1; const a = C.progress(), d = C.dayStep(); S.tl = keep; return { a, d }; });
  ok('progress: the parent sees the chapter reached (ladder = step 16 of 20) and the day path offers it', pr.a.step === 16 && pr.a.total === 20 && pr.a.name === 'הַסֻּלָּם' && pr.d === 'chess-ladder', JSON.stringify(pr));
  ok('the skills list counts every chapter (20 chess activities)', await p.evaluate(() => window.CHESS.skills()[0].ids.length === 20 && window.CHESS.SKILLS['שחמט'].includes('chess-stale')));
  ok('no horizontal scroll', await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
  ok('no JS errors', errs.length === 0, errs.slice(0, 5).join(' | '));
  await b.close(); L.finish('chess3', res);
})();
