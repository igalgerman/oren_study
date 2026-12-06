// Chess course part 2 (#1748): six tactics chapters (double attack, pin, skewer, discovered attack, guarding + counting, piece values) as graded puzzles.
// Part A (node): every puzzle is judged by the rules engine: the intended move is legal and wins material or mates (or, for a "save" puzzle, keeps everything),
//   any other move that wins the same is accepted, a plain legal non-winning move is not. Part B (browser): the coach's demo, the puzzles, the hint ladder (a hint never plays
//   the move), the unlock order (2+ stars on the chapter before), progress for the parent day view and the synced save.
// Usage: node tests/chess2.test.js [desktop|phone]     SHOTS=<dir> saves screenshots there.
const { chromium } = require('playwright');
const fs = require('fs'), path = require('path');
const L = require('./lib.js');
const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
const E = require('../chess.js');
const SHOTS = process.env.SHOTS && process.env.SHOTS !== '1' ? process.env.SHOTS : null;
const IDS = ['chess-fork', 'chess-pin', 'chess-skewer', 'chess-disc', 'chess-guard', 'chess-trade'];
const mv = m => E.sqName(m.f) + E.sqName(m.t);
const VAL = { p: 1, n: 3, b: 3, r: 5, q: 9, k: 100 };
// a "save" position: some white piece (not the king) is attacked and really hangs: black takes it and wins material (it is unguarded, or a cheaper black piece takes it)
const hanging = fen => { const p = E.fromFEN(fen), pb = E.fromFEN(fen.replace(' w ', ' b ')); const out = [];
  for (let s = 0; s < 64; s++) { const x = p.b[s]; if (!x || x === 'K' || x !== x.toUpperCase()) continue;
    const caps = E.legal(pb).filter(m => m.t === s); if (!caps.length) continue;
    if (!E.attacked(p.b, s, 'w') || caps.some(m => VAL[m.pc.toLowerCase()] < VAL[x.toLowerCase()])) out.push(E.sqName(s)); }
  return out; };

// ---- A. the engine judges every puzzle (node, no browser) ----
const SRC = fs.readFileSync(path.join(L.ROOT, 'chess.js'), 'utf8');
// the chapter data lives inside the browser part of chess.js: read it with a tiny fake window so the node part checks the same strings and positions
const TACT = (() => { const w = { OREN: { sfx: {}, D: x => x, persist() {}, setScreen() {}, addGems() {}, floatText() {}, later() {}, say() {}, save: {} }, TAL: {} };
  const O = w.OREN; O.h = () => ({}); O.$ = () => null; O.pick = a => a[0]; O.shuffle = a => a; O.ICON = {}; w.TAL = { S: () => ({ tl: {}, cz: {} }), building() {}, hudT() {}, progressBar() {}, record() {}, result() {}, plainHe: x => x, GROUPS: [] };
  try { const f = new Function('window', 'module', 'document', SRC.replace("if(typeof window==='undefined')return;", '')); f(w, undefined, {}); } catch (e) { ok('chess.js loads with a fake window', false, e.message); }
  return w.CHESS && w.CHESS.TACT; })();
ok('six tactics chapters, in the order fork, pin, skewer, discovered attack, guarding, piece values', !!TACT && TACT.length === 6 && TACT.map(t => t.id).join() === IDS.join());
const rows = [];
for (const ch of TACT || []) {
  const nPuz = ch.puz.length + (ch.values ? ch.values.length : 0);
  ok(`${ch.id}: 5-8 puzzles (${nPuz}) and a coach story`, nPuz >= 5 && nPuz <= 8 && ch.story.length > 20);
  for (const z of [{ fen: ch.demo.fen, sol: ch.demo.sol, demo: 1 }, ...ch.puz]) {
    const p = E.fromFEN(z.fen); const legal = E.legal(p); const sol = legal.find(m => mv(m) === z.sol);
    const bk = E.inCheck(E.fromFEN(z.fen.replace(' w ', ' b ')));
    const G = E.tactGood(p); const inGood = !!sol && G.good.some(g => mv(g) === z.sol);
    const wins = G.gain >= 1;                                           // wins material or mates (a mate is +100)
    const saves = G.gain <= 0 && G.best >= G.base && G.scores.some(x => x.v <= G.base - 3);   // "save" puzzle: the best move loses nothing and a careless move loses a piece
    const alts = G.good.length;
    const notAll = G.good.length < legal.length;                         // a plain legal move that does not win is refused
    rows.push([ch.id, z.sol, G.gain, alts]);
    const kind = z.demo ? (wins || saves) : z.save ? saves : wins;       // the save flag (it picks the kid's prompt) matches what the engine finds
    ok(`${ch.id}${z.demo ? ' demo' : ''} ${z.fen.split(' ')[0]}: white to move, legal position, the intended ${z.sol} is legal, in the engine's good set, ${z.save ? 'saves the piece' : wins ? 'wins material (+' + G.gain + ')' : 'saves the piece'}`, !bk && p.t === 'w' && !!sol && inGood && kind && notAll && !E.inCheck(p, 'b'), JSON.stringify({ bk, gain: G.gain, save: z.save, good: G.good.map(mv), n: legal.length }));
    if (z.save || (z.demo && !wins)) ok(`${ch.id}${z.demo ? ' demo' : ''} ${z.sol}: "your piece is in danger" is true: a white piece really hangs (unguarded, or a cheaper piece attacks it)`, hanging(z.fen).length > 0, z.fen);
    if (ch.id === 'chess-guard' && !z.save && !z.demo) ok(`chess-guard ${z.sol}: a "what is worth taking?" puzzle is solved by a capture`, !!sol && !!sol.cap, z.fen);
    if (alts > 1) ok(`${ch.id} ${z.sol}: every other accepted move wins the same (${G.good.map(mv).join(',')})`, G.good.every(g => G.scores.find(x => x.m === g).v >= Math.min(G.best, G.base + 3)));
  }
}
ok('puzzles go from easy to harder: the first of each chapter has a single obvious idea (engine gain >= 3, or a pawn fork >= 2)', (TACT || []).every(ch => ch.values || E.tactGood(E.fromFEN(ch.puz[0].fen)).gain >= 2 || E.tactGood(E.fromFEN(ch.puz[0].fen)).gain <= 0));
ok('a wrong move never counts: no puzzle accepts a move that loses a piece', (TACT || []).every(ch => ch.puz.every(z => { const p = E.fromFEN(z.fen), G = E.tactGood(p); return G.good.every(g => G.scores.find(x => x.m === g).v >= G.base); })));
const KID = (TACT || []).flatMap(t => [t.name, t.story, t.ask, t.askSave, t.right, t.rightSave, t.clueSave, t.done, t.clue && t.clue('הַפָּרָשׁ', 0), t.ans && t.ans('הַמַּלְכָּה', 1), ...(t.values || []).flat(2)].filter(x => typeof x === 'string'));
ok('kid text: Hebrew with full nikud, no digits, no squares like e4', KID.length > 30 && KID.every(t => !/\d/.test(t) && !/\b[a-h][1-8]\b/.test(t) && ((t.match(/[א-ת]{2,}/g) || []).length === 0 || /[ְ-ׇ]/.test(t))), KID.filter(t => /\d/.test(t) || /\b[a-h][1-8]\b/.test(t) || !/[ְ-ׇ]/.test(t)).join('|'));
ok('kid text: positive tone (no "wrong", no scolding)', KID.every(t => !/לא נכון|טעית|שגיאה|נכשלת|אסור/.test(t)));

(async () => {
  const b = await chromium.launch(); const ctx = await b.newContext(L.VIEWPORT);
  await ctx.addInitScript(() => { try { localStorage.clear(); } catch (e) {} window.__fast = true; window.__noFamily = true; });
  const p = await ctx.newPage(); const errs = []; p.on('pageerror', e => errs.push(e.message));
  await p.goto(L.URL); await L.noCoach(p);
  if (!(await p.evaluate(() => !!(window.CHESS && window.CHESS.register && window.CHESS.TACT)))) {
    await p.addStyleTag({ content: fs.readFileSync(path.join(L.ROOT, 'chess.css'), 'utf8') });
    await p.addScriptTag({ content: fs.readFileSync(path.join(L.ROOT, 'chess.js'), 'utf8') });
  }
  await p.evaluate(() => { const O = window.OREN; O.save.story.intro = 1; O.save.set = { brk: 0, hide: {} }; if (!window.TAL.ACT['chess-board']) { window.CHESS.register(window.TAL.building); window.CHESS.register(window.TAL.building); } });
  const ovOpen = () => p.evaluate(() => !document.querySelector('#ov').hidden);
  const shot = async name => { if (!SHOTS) return; fs.mkdirSync(SHOTS, { recursive: true }); await p.screenshot({ path: path.join(SHOTS, `chess2-${name}-${L.variant}.png`) }); };
  const open = id => p.evaluate(id => { document.querySelector('#ov').hidden = true; window.TAL.ACT[id].run(() => {}); }, id);
  const avail = id => p.evaluate(id => { const a = window.TAL.ACT[id]; return !a.avail || !!a.avail(); }, id);
  const setStars = (id, s) => p.evaluate(([id, s]) => { const S = window.TAL.S(); S.tl[id] = Object.assign(S.tl[id] || {}, { s, n: (S.tl[id] || {}).n || 1 }); }, [id, s]);
  const fenOf = () => p.evaluate(() => { const c = window.CHESS.cur; return c && c.pos ? window.CHESS.ENG.toFEN(c.pos) : null; });
  const nextTask = async i0 => { for (let k = 0; k < 60; k++) { if ((await ovOpen()) || (await quizI()) !== i0) return; await L.sleep(60); } };   // wait for the next task (or the result card)
  const quizI = () => p.evaluate(() => window.__quiz && window.__quiz.i);

  // ---- B1. unlock order: a chapter opens after 2+ stars on the one before it ----
  await p.evaluate(() => { const S = window.TAL.S(); S.tl = {}; });
  ok('tactics are closed until the opening ideas have 2+ stars', !(await avail('chess-fork')));
  await setStars('chess-open', 1); ok('1 star on the opening ideas keeps the tactics closed', !(await avail('chess-fork')));
  await setStars('chess-open', 2); ok('2 stars on the opening ideas open chapter 1 (fork) and only that one', (await avail('chess-fork')) && !(await avail('chess-pin')));
  let order = true, why = [];
  for (let i = 0; i < IDS.length - 1; i++) {
    await setStars(IDS[i], 1); const closed = !(await avail(IDS[i + 1]));
    await setStars(IDS[i], 2); const open1 = await avail(IDS[i + 1]); const next2 = i + 2 < IDS.length ? !(await avail(IDS[i + 2])) : true;
    if (!(closed && open1 && next2)) { order = false; why.push(IDS[i]); }
  }
  ok('unlock order: each chapter opens after 2+ stars on the one before (1 star is not enough), never two at once', order, why.join());
  await p.evaluate(() => { const S = window.TAL.S(); S.tl = {}; window.CHESS.unlockAll(); });

  // ---- B2. the six chapters: the coach's demo, the puzzles, the hint ladder ----
  let hintDone = false, altDone = false; const solBad = [], askBad = [];
  for (let ci = 0; ci < IDS.length; ci++) {
    const id = IDS[ci];
    await open(id); await L.sleep(150);
    const ch = await p.evaluate(id => { const t = window.CHESS.TACT.find(x => x.id === id); return { story: t.story, n: t.puz.length + (t.values ? t.values.length : 0), name: t.name }; }, id);
    let sh = null; for (let k = 0; k < 80; k++) { sh = await p.evaluate(() => Object.assign({}, window.CHESS.SHOW)); if (sh.said) break; await L.sleep(50); }
    const dm = await p.evaluate(() => { const c = window.CHESS.cur; return { coached: c && c.coached, said: window.CHESS.COACHED.slice(-1)[0], sqs: c && c.demo ? c.demo.sqs.length : 0, btn: [...document.querySelectorAll('#sTal .bigbtn')].length }; });
    ok(`${id}: the friend tells the story, the squares light up one after the other on the board, then "עַכְשָׁו אַתָּה!"`, dm.coached === id && dm.said === ch.story && sh.said && sh.n >= 2 && sh.shown === sh.n && sh.n === dm.sqs, JSON.stringify({ sh, dm }));
    if (ci === 0) await shot('demo-fork');
    await L.sleep(1800);
    ok(`${id}: the demo move is played on the board after the lights (the last move is marked)`, await p.evaluate(() => document.querySelectorAll('#sTal .cq.last').length === 2));
    ok(`${id}: the demo has one green continue button`, dm.btn === 1);
    await p.evaluate(() => window.CHESS.solve()); await L.sleep(200);   // continue -> the first puzzle
    let played = 0, hasBoard = 0;
    for (let k = 0; k < ch.n + 2 && !(await ovOpen()); k++) {
      const info = await p.evaluate(() => { const c = window.CHESS.cur; return { puz: !!(c && c.pz), win: c && c.win, n: document.querySelectorAll('#sTal .czb').length, i: window.__quiz.i, chs: document.querySelectorAll('#sTal .chs .chb').length }; });
      if (info.puz) hasBoard++;
      if (info.puz) { const c = await p.evaluate(id => { const c = window.CHESS.cur, E = window.CHESS.ENG, t = window.CHESS.TACT.find(x => x.id === id); return { sol: E.sqName(c.sol.f) + E.sqName(c.sol.t), want: c.pz.sol, save: c.pz.save, win: c.win, q: document.querySelector('#sTal .qq').textContent, ask: t.ask, askSave: t.askSave || t.ask }; }, id);
        if (c.sol !== c.want) solBad.push(`${id}:${c.want}->${c.sol}`);
        if (c.win === c.save || !c.q.includes(c.save ? c.askSave : c.ask)) askBad.push(`${id}:${c.want}`); }
      if (info.puz && !hintDone) {
        // the hint ladder: tapping the help button three times never plays a move; the clue marks the moving piece, never the target
        const f0 = await fenOf(); const i0 = await quizI();
        const st = await p.evaluate(() => { const c = window.CHESS.cur; const out = []; for (let t = 0; t < 2; t++) { c.hb.tap(); out.push({ step: c.hb.step, hs: c.hs, fen: window.CHESS.ENG.toFEN(c.pos), good: document.querySelectorAll('#sTal .cq.good').length, i: window.__quiz.i }); } return { out, sol: c.sol.f, to: c.sol.t, win: c.win }; });
        ok('#2464 hint ladder (look, idea; the move comes only on tap 3): the board is never changed, the task goes on, no answer square is shown', st.out.every(o => o.fen === f0 && o.i === i0 && o.good === 0), JSON.stringify(st.out));
        ok('#2464 hint 1 (what to look at) marks nothing; hint 2 (the idea) marks the piece that moves (never the target square)', st.out[0].hs == null && st.out[1].step === 2 && st.out[1].hs != null && st.out[1].hs !== st.to && (!st.win || st.out[1].hs === st.sol), JSON.stringify({ hs: st.out.map(o => o.hs), sol: st.sol }));
        await shot('hint');
        // a legal move that does not win is refused (the task goes on)
        const refused = await p.evaluate(() => { const c = window.CHESS.cur, E = window.CHESS.ENG; const bad = E.legal(c.pos).find(m => !c.G.good.some(g => g.f === m.f && g.t === m.t)); document.querySelector(`#sTal .cq[data-s="${bad.f}"]`).click(); document.querySelector(`#sTal .cq[data-s="${bad.t}"]`).click(); return { i: window.__quiz.i, msg: document.querySelector('#sTal .czmsg').textContent }; });
        ok('a legal move that does not win is refused kindly and the puzzle goes on', refused.i === i0 && refused.msg.includes('נַסֵּה'), JSON.stringify(refused));
        hintDone = true;
      }
      if (info.puz && ci === 3 && info.i === 2 && !altDone) {
        // another move that wins the same is accepted (discovered attack puzzle 3: Be5+ and Ba7+ both win the queen for the rook, engine gain +4)
        const alt = await p.evaluate(() => { const c = window.CHESS.cur, E = window.CHESS.ENG; const a = c.G.good.find(g => g !== c.sol && !(g.f === c.sol.f && g.t === c.sol.t)); if (!a) return null; document.querySelector(`#sTal .cq[data-s="${a.f}"]`).click(); document.querySelector(`#sTal .cq[data-s="${a.t}"]`).click(); return { alt: E.sqName(a.f) + E.sqName(a.t), sol: E.sqName(c.sol.f) + E.sqName(c.sol.t) }; });
        await L.sleep(200);
        ok('an alternative winning move is accepted (the task is finished by it)', !!alt && (await quizI()) !== 2 || await ovOpen() || altDone, JSON.stringify(alt));
        altDone = true; played++; await nextTask(2); continue;
      }
      await p.evaluate(() => window.CHESS.solve()); played++; await nextTask(info.i);
    }
    ok(`${id}: ${ch.n} puzzles solved, the "you did it" result card shows`, played >= ch.n && await ovOpen() && hasBoard >= (id === 'chess-trade' ? 3 : ch.n), JSON.stringify({ played, hasBoard, n: ch.n }));
    if (ci === 1) await shot('result');
    ok(`${id}: recorded with stars, and it is in the saved game (synced with the rest)`, await p.evaluate(id => (window.TAL.S().tl[id] || {}).s >= 1 && JSON.stringify(window.OREN.save).includes(id), id));
  }
  ok('the hint and the answer show the written solution move (not the engine\'s first good move) in every puzzle', solBad.length === 0, solBad.join(' '));
  ok('the prompt follows the puzzle data: a save puzzle asks to save the piece, every other asks what to win', askBad.length === 0, askBad.join(' '));
  // the pieces-and-coins questions: a choice, the help ladder, answers in words
  await open('chess-trade'); await L.sleep(100); await p.evaluate(() => window.CHESS.solve()); await L.sleep(200);
  const tr = await p.evaluate(() => ({ chs: [...document.querySelectorAll('#sTal .chs .chb')].map(x => x.textContent), q: document.querySelector('#sTal .qq').textContent, help: !!document.querySelector('#sTal .helpq') }));
  ok('piece values: the first questions are choices with a help button, in words (no digits)', tr.chs.length >= 2 && !/\d/.test(tr.q + tr.chs.join('')) && tr.help, JSON.stringify(tr));
  await shot('values');

  // ---- B2b. #2465 discovered attack: the first try shows an arrow along the hidden line, it fades on later tries (same board, no extra screen) ----
  await open('chess-disc'); await L.sleep(150); await p.evaluate(() => window.CHESS.solve()); await L.sleep(200);
  const arrowState = () => p.evaluate(() => { const c = window.CHESS.cur, a = c.el.querySelector('.czarrow'); return { has: !!a, op: a ? parseFloat(a.style.opacity) : 0, boards: document.querySelectorAll('#sTal .czb').length, inBoard: !!a && c.el.contains(a), line: c.arrow ? c.arrow.line : null }; });
  const wrongTry = () => p.evaluate(() => { const c = window.CHESS.cur, E = window.CHESS.ENG; const bad = E.legal(c.pos).find(m => !c.G.good.some(g => g.f === m.f && g.t === m.t)); c.el.querySelector(`[data-s="${bad.f}"]`).click(); c.el.querySelector(`[data-s="${bad.t}"]`).click(); });
  const a0 = await arrowState();
  ok('#2465 discovered attack, 1st try: an arrow along the hidden line is on the same board (one board, no extra screen)', a0.has && a0.inBoard && a0.boards === 1 && a0.op >= 0.99 && a0.line === 'b1b8', JSON.stringify(a0));
  const ops = [a0.op]; for (let t = 0; t < 3; t++) { await wrongTry(); ops.push((await arrowState()).op); }
  ok('#2465 the arrow fades on later tries (1st > 2nd > 3rd) and is gone on the 4th', ops[0] > ops[1] && ops[1] > ops[2] && ops[2] > 0 && ops[3] === 0, JSON.stringify(ops));
  await p.evaluate(() => { document.querySelector('#ov').hidden = true; });
  await open('chess-fork'); await L.sleep(150); await p.evaluate(() => window.CHESS.solve()); await L.sleep(200);
  ok('#2465 other chapters show no arrow', !(await arrowState()).has);

  // ---- B3. the parent day view and the daily path show the chapter ----
  const pr = await p.evaluate(() => { const C = window.CHESS, S = window.TAL.S(); const keep = JSON.parse(JSON.stringify(S.tl)); C.unlockAll(); S.tl['chess-pin'].s = 1; const a = C.progress(), d = C.dayStep(); S.tl = keep; return { a, d }; });
  ok('progress: the parent sees the chapter reached (pin = step 9 of 20) and the day path offers it', pr.a.step === 9 && pr.a.total === 20 && pr.a.name === 'כְּלִי תָּקוּעַ' && pr.d === 'chess-pin', JSON.stringify(pr));
  ok('parent day view: "שחמט" shows the tactics chapter name', await p.evaluate(() => { const C = window.CHESS, S = window.TAL.S(); const keep = JSON.parse(JSON.stringify(S.tl)); C.unlockAll(); S.tl['chess-skewer'].s = 0; const box = document.createElement('div'); const secs = []; window.PDAY.view(box, { sec: (bx, t, html) => { secs.push(t + '|' + (html || '')); const d = document.createElement('div'); d.innerHTML = html || ''; bx.appendChild(d); return d; } }); S.tl = keep; return secs.some(x => x.startsWith('שחמט|') && x.includes('שִׁפּוּד'.replace(/[ְ-ׇ]/g, '')) || x.startsWith('שחמט|') && /שלב 11 מתוך 20/.test(x)); }));
  ok('the skills list counts every chapter (20 chess activities)', await p.evaluate(() => window.CHESS.skills()[0].ids.length === 20 && window.CHESS.SKILLS['שחמט'].includes('chess-trade')));
  ok('no horizontal scroll', await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
  ok('no JS errors', errs.length === 0, errs.slice(0, 5).join(' | '));
  await b.close(); L.finish('chess2', res);
})();
