// Chess course part 4 (#1750): the chess world map, the friend at 6 levels, the daily puzzle, playing with Dad/Mom, the parent day view.
// Part A (node): the bot levels (legal at every level, stronger levels play better), the level rule (up after 2 wins, down after 3 losses), the after-game review.
// Part B (browser): the map (one entry in the building, islands, the next step, locks, stickers), the daily puzzle (from finished chapters, a missed one comes back),
//   two players on one device (turns alternate legally, hints only for the kid on request), the game vs the friend (level up/down, the review), the parent day view.
// Usage: node tests/chess4.test.js [desktop|phone]     SHOTS=<dir> saves screenshots there.
const { chromium } = require('playwright');
const fs = require('fs'), path = require('path');
const L = require('./lib.js');
const W = require('./walk.js');
const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
const E = require('../chess.js');
const SHOTS = process.env.SHOTS && process.env.SHOTS !== '1' ? process.env.SHOTS : null;
const mv = m => E.sqName(m.f) + E.sqName(m.t);
const find = (p, s) => E.legal(p).find(m => mv(m) === s);
const rr = (() => { let seed = 11; return () => (seed = (seed * 1103515245 + 12345) & 0x7fffffff) / 0x7fffffff; })();

// ---- A1. the level rule ----
const LA = E.levelAfter;
ok('6 bot levels', E.BOT_MAX === 6);
{ let z = { gl: 1 }; z = LA(z, 'win'); const one = z.gl; z = LA(z, 'win');
  ok('level up after 2 wins (1 win is not enough), the counts start again', one === 1 && z.gl === 2 && z.gw === 0 && z.gls === 0, JSON.stringify(z)); }
{ let z = { gl: 3 }; z = LA(z, 'lose'); z = LA(z, 'lose'); const two = z.gl; z = LA(z, 'lose');
  ok('level down after 3 losses (2 are not enough)', two === 3 && z.gl === 2 && z.gls === 0, JSON.stringify(z)); }
ok('a draw changes nothing', JSON.stringify(LA({ gl: 4, gw: 1, gls: 2 }, 'draw')) === JSON.stringify({ gl: 4, gw: 1, gls: 2 }));
{ let z = { gl: 6 }; for (let k = 0; k < 6; k++) z = LA(z, 'win'); let y = { gl: 1 }; for (let k = 0; k < 9; k++) y = LA(y, 'lose');
  ok('the level stays between 1 and 6', z.gl === 6 && y.gl === 1, JSON.stringify([z, y])); }
ok('an old save (level 0 or missing) starts at level 1', LA({}, 'draw').gl === 1 && LA(undefined, 'win').gl === 1);

// ---- A2. the bot at every level: legal moves only; the stronger levels mate in one, take a free queen, never hang the queen ----
{ let bad = 0, n = 0; const t0 = Date.now();
  for (let lvl = 1; lvl <= 6; lvl++) for (let g = 0; g < (lvl >= 5 ? 1 : 3); g++) { let p = E.fromFEN(E.START);
    for (let k = 0; k < (lvl >= 5 ? 40 : 80); k++) { const m = E.botPick(p, lvl, rr); if (!m) break; n++; if (!E.legal(p).some(x => x.f === m.f && x.t === m.t && x.pr === m.pr)) bad++; p = E.make(p, m); const s = E.status(p); if (s === 'mate' || s === 'stale') break; } }
  ok(`bot: all 6 levels only play legal moves (${n} moves, ${Date.now() - t0} ms)`, bad === 0 && n > 400, 'illegal ' + bad); }
ok('bot levels 3-6 play the mate in one', [3, 4, 5, 6].every(l => E.PUZ.every(f => { const p = E.fromFEN(f); return E.status(E.make(p, E.botPick(p, l, rr))) === 'mate'; })));
ok('bot levels 4-6 take a free queen', [4, 5, 6].every(l => { const p = E.fromFEN('4k3/8/8/3q4/8/8/3R4/4K3 w - -'); return E.botPick(p, l, rr).cap === 'q'; }));
ok('bot levels 4-6 never give the queen for a guarded pawn', [4, 5, 6].every(l => { const p = E.fromFEN('4k3/8/2p5/3p4/8/8/8/3QK3 w - -'); for (let k = 0; k < 10; k++) { const m = E.botPick(p, l, rr); if (m.pc === 'Q' && E.sqName(m.t) === 'd5') return false; } return true; }));
ok('level 6 sees a knight fork (wins the queen two moves later), level 1 does not aim for it', (() => { const p = E.fromFEN('q3k3/8/8/3N4/8/8/8/4K3 w - -');
  const six = E.botPick(p, 6, rr); let one = 0; for (let k = 0; k < 20; k++) if (mv(E.botPick(p, 1, rr)) === 'd5c7') one++; return mv(six) === 'd5c7' && one < 20; })());
{ // a short match: level 6 (white) vs level 1 (black), 40 moves each; level 6 is ahead in material (or has mated) every time
  let wins = 0; const t0 = Date.now(); for (let g = 0; g < 2; g++) { let p = E.fromFEN(E.START), end = '';
    for (let k = 0; k < 80; k++) { const m = E.botPick(p, p.t === 'w' ? 6 : 1, rr); if (!m) break; p = E.make(p, m); const s = E.status(p); if (s) { if (s === 'mate') end = p.t === 'b' ? 'w' : 'b'; if (s === 'mate' || s === 'stale') break; } }
    if (end === 'w' || (!end && E.mat(p.b) > 0)) wins++; }
  ok(`level 6 beats level 1 (${wins} of 2 short games, ${Date.now() - t0} ms)`, wins === 2); }
{ const p = E.fromFEN('r1bqkbnr/pppp1ppp/2n5/4p3/2B1P3/5Q2/PPPP1PPP/RNB1K1NR b KQkq -'); const t0 = Date.now(); E.botPick(p, 6, rr);
  ok('level 6 answers fast enough for a tablet (under 1.5 s in node)', Date.now() - t0 < 1500, (Date.now() - t0) + ' ms'); }

// ---- A3. the review after a game: one good moment, one "next time try ..." ----
{ const p1 = E.fromFEN('4k3/8/8/3q4/8/8/3R4/4K3 w - -'), m1 = find(p1, 'd2d5');            // took a free queen: the good moment
  const p2 = E.fromFEN('4k3/4p3/8/8/8/8/3Q4/4K3 w - -'), m2 = find(p2, 'd2d6');             // the queen goes where the pawn takes her
  const r = E.gameReview([{ p: p1, m: m1 }, { p: p2, m: m2 }]);
  ok('review: the good moment is the best move of the game (the free queen)', !!r.best && r.best.m === m1, JSON.stringify(r.best && mv(r.best.m)));
  ok('review: next time = check before moving whether the piece can be taken (the queen was left to be taken)', !!r.next && r.next.r.m === m2 && r.tip === 'guard', r.tip);
  const p3 = E.fromFEN(E.PUZ[0]), m3 = find(p3, 'g1f1');
  ok('review: a missed mate in one -> next time look for a check that is also mate', E.gameReview([{ p: p3, m: m3 }]).tip === 'mate');
  const p4 = E.fromFEN('4k3/8/8/3q4/8/8/3R4/4K3 w - -'), m4 = find(p4, 'e1f1');
  ok('review: a missed free capture -> next time look for a piece to take for free', E.gameReview([{ p: p4, m: m4 }]).tip === 'cap');
  ok('review: a quiet game has a good moment and the general tip (develop, castle)', (() => { const p = E.fromFEN(E.START), m = find(p, 'e2e4'); const q = E.gameReview([{ p, m }]); return q.best && q.best.m === m && q.tip === 'dev'; })()); }

const hebBad = t => (t.match(/[א-תְ-ׇ]+/g) || []).some(w => (w.match(/[א-ת]/g) || []).length > 1 && !/[ְ-ׇ]/.test(w));

(async () => {
  const b = await chromium.launch(); const ctx = await b.newContext(L.VIEWPORT);
  await ctx.addInitScript(() => { try { localStorage.clear(); } catch (e) {} window.__fast = true; window.__noFamily = true; });
  const p = await ctx.newPage(); const errs = []; p.on('pageerror', e => errs.push(e.message));
  await p.goto(L.URL); await L.noCoach(p);
  await p.evaluate(() => { const O = window.OREN; O.save.story.intro = 1; O.save.set = { brk: 0, hide: {} }; });
  const ovOpen = () => p.evaluate(() => !document.querySelector('#ov').hidden);
  const shot = async name => { if (!SHOTS) return; fs.mkdirSync(SHOTS, { recursive: true }); await p.screenshot({ path: path.join(SHOTS, `chess4-${name}-${L.variant}.png`) }); };
  const open = id => p.evaluate(id => { document.querySelector('#ov').hidden = true; window.TAL.ACT[id].run(() => {}); }, id);
  const reset = () => p.evaluate(() => { const S = window.TAL.S(); S.tl = {}; S.cz = { mv: 0, mate: 1 }; });

  // ---- kid text: nikud, no digits, positive ----
  const KT = await p.evaluate(() => { const C = window.CHESS; return [...Object.values(C.TIP), C.LVL_UP, C.LVL_DOWN, C.DUO_HI, C.LOCKED, ...C.ISL.map(i => i.n), ...['chess-world', 'chess-duo', 'chess-daily'].map(id => window.TAL.ACT[id].name)]; });
  ok('kid text: Hebrew with full nikud, no digits', KT.length > 12 && KT.every(t => !/\d/.test(t) && !hebBad(t)), KT.filter(t => /\d/.test(t) || hebBad(t)).join('|'));
  ok('kid text: positive tone ("next time try", never "wrong")', KT.every(t => !/לא נכון|טעית|שגיאה|נכשלת|הפסדת/.test(t)) && (await p.evaluate(() => Object.values(window.CHESS.TIP).every(t => t.startsWith('בַּפַּעַם הַבָּאָה נַסֵּה')))));

  // ---- B1. the chess world map ----
  await reset();
  const menu = await p.evaluate(() => { const T = window.TAL, b = T.ACT['chess-board'].b; T.S().set.all = 1; T.openBuilding(b); delete T.S().set.all;
    return [...document.querySelectorAll('#sTal .actc .an')].map(x => (b.acts.find(a => a.name === x.textContent) || {}).id).filter(id => /^chess-/.test(id || '')); });
  ok('the building shows ONE chess entry: the chess world (the course steps open from the map)', menu.join() === 'chess-world', menu.join('|'));
  await open('chess-world'); await L.sleep(150);
  const m0 = await p.evaluate(() => ({ isl: [...document.querySelectorAll('#sTal .czisl .czih b')].map(x => x.textContent), stones: document.querySelectorAll('#sTal .czstone').length, open: [...document.querySelectorAll('#sTal .czstone:not(.shut)')].map(x => x.dataset.id), next: [...document.querySelectorAll('#sTal .czstone.next')].map(x => x.dataset.id), say: String(window.OREN.sayNow || '') }));
  ok('map: four islands in order (basics, tactics, endgames, games), 22 stones', m0.isl.join() === 'אִי הַיְּסוֹדוֹת,אִי הַתַּכְסִיסִים,אִי הַסִּיּוּמִים,אִי הַמִּשְׂחָקִים' && m0.stones === 22, JSON.stringify(m0));
  ok('map, new player: only the first step is open and it is the one glowing "next" stone, spoken', m0.open.join() === 'chess-board' && m0.next.join() === 'chess-board' && m0.say.includes('הַלּוּחַ וְהַכֵּלִים'), JSON.stringify(m0));
  await shot('map-new');
  await p.evaluate(() => window.CHESS.cur.stone('chess-fork').click()); await L.sleep(100);
  ok('map: a closed stone stays on the map and says it is still closed', await p.evaluate(() => !!window.CHESS.cur && window.CHESS.cur.map && String(window.OREN.sayNow).includes('סָגוּר')));
  await p.evaluate(() => window.CHESS.cur.stone('chess-board').click()); await L.sleep(150);
  ok('map: the open stone starts the lesson', await p.evaluate(() => !document.querySelector('#sTal .czmap') && document.querySelectorAll('#sTal .czb').length >= 1));
  for (let k = 0; k < 40 && !(await ovOpen()); k++) { await p.evaluate(() => window.CHESS.solve()); await L.sleep(160); }
  const r1 = await p.evaluate(() => ({ sub: (document.querySelector('#ov') || {}).textContent || '', s: (window.TAL.S().tl['chess-board'] || {}).s }));
  ok('reward: the first time a chapter is done the result card gives its sticker', r1.s >= 2 && r1.sub.includes('מַדְבֵּקָה') && r1.sub.includes('🗺️'), r1.sub.slice(0, 200));
  await open('chess-board'); for (let k = 0; k < 40 && !(await ovOpen()); k++) { await p.evaluate(() => window.CHESS.solve()); await L.sleep(160); }
  ok('reward: the same chapter again gives no second sticker', !(await p.evaluate(() => document.querySelector('#ov').textContent.includes('מַדְבֵּקָה'))));
  await open('chess-world'); await L.sleep(100);
  const m1 = await p.evaluate(() => ({ next: [...document.querySelectorAll('#sTal .czstone.next')].map(x => x.dataset.id), sk: [...document.querySelectorAll('#sTal .czstone .czsk')].map(x => x.closest('.czstone').dataset.id), st: document.querySelectorAll('#sTal .czstone[data-id="chess-board"] .czss i.on').length }));
  ok('map: progress shows (stars on the done step, its sticker, the next stone moved on)', m1.next.join() === 'chess-moves' && m1.sk.join() === 'chess-board' && m1.st >= 2, JSON.stringify(m1));
  const rw = await p.evaluate(() => { const C = window.CHESS; const a = C.stickers(); C.unlockAll(); const b = C.stickers(); return { n: a.length, uniq: new Set(a.map(x => x.s)).size, got0: a.filter(x => x.got).length, got1: b.filter(x => x.got).length, ids: a.map(x => x.id) }; });
  ok('rewards: one original sticker per chapter (19 chapters, all different), earned when the chapter is done', rw.n === 19 && rw.uniq === 19 && rw.got0 === 1 && rw.got1 === 19 && !rw.ids.includes('chess-play'), JSON.stringify(rw));
  await open('chess-world'); await L.sleep(300);
  const m2 = await p.evaluate(() => ({ sk: document.querySelectorAll('#sTal .czstone .czsk').length, shut: document.querySelectorAll('#sTal .czstone.shut').length, scroll: document.documentElement.scrollWidth <= innerWidth + 1 }));
  ok('map, all done: 19 stickers on the map, nothing closed, no horizontal scroll', m2.sk === 19 && m2.shut === 0 && m2.scroll, JSON.stringify(m2));
  await shot('map-all');

  // ---- B2. the daily puzzle ----
  await reset();
  ok('daily puzzle: not offered before a chapter with puzzles is finished', await p.evaluate(() => { const C = window.CHESS; C.unlockAll(); const S = window.TAL.S(); ['chess-mate', ...C.TACT.map(t => t.id), ...C.ENDG.map(t => t.id)].forEach(id => { S.tl[id].s = 1; }); return !C.daySteps().includes('chess-daily') && C.dailyItems().length === 0; }));
  const dl = await p.evaluate(() => { const C = window.CHESS, S = window.TAL.S(), K = window.LEARN; S.tl['chess-fork'].s = 2; S.tl['chess-backrank'].s = 3;
    const day0 = Date.now(); const ids = new Set(); const keys = [];
    for (let k = 0; k < 11; k++) { K.setNow(() => day0 + k * 864e5); const it = C.dailyPick(); ids.add(it.id); keys.push(it.k); const again = C.dailyPick(); if (again.k !== it.k) return { same: false };
      window.LEARN.seen('chess-daily', it.k, true, false); S.cz.dp.r = 1; }
    K.setNow(null); return { same: true, ids: [...ids], keys, steps: (delete S.cz.dp, C.daySteps()) }; });
  ok('daily puzzle: comes only from the finished chapters (here: the fork and the back-rank mate)', dl.same && dl.ids.length === 2 && dl.ids.every(i => ['chess-fork', 'chess-backrank'].includes(i)), JSON.stringify(dl));
  ok('daily puzzle: one puzzle all day (the same one when opened again), a new one each day until all 11 were seen', dl.same && new Set(dl.keys).size === dl.keys.length, JSON.stringify(dl.keys));
  ok('daily puzzle: it is a step of the day\'s chess list once a chapter is done', dl.steps.includes('chess-daily'), JSON.stringify(dl.steps));
  const inPath = await p.evaluate(() => { const T = window.TAL; let n = 0; for (let k = 0; k < 6; k++) { delete T.S().daily; T.chooseDay('math'); if (T.S().daily.t.includes('chess-daily')) n++; } document.querySelector('#ov').hidden = true; return n; });
  ok('daily puzzle: the day\'s path offers it', inPath === 6, inPath + ' of 6');
  // play today's puzzle with the help ladder to the answer = missed; tomorrow the same puzzle comes back
  await p.evaluate(() => { const K = window.LEARN, now = Date.now() + 40 * 864e5; window.__d0 = now; K.setNow(() => now); delete window.TAL.S().cz.dp; return true; });
  await open('chess-daily'); await L.sleep(200);
  const miss = await p.evaluate(async () => { const C = window.CHESS; const it = C.cur && C.cur.daily; const c = C.cur;
    for (let k = 0; k < 4 && c.hb && document.querySelector('#ov').hidden; k++) { c.hb.tap(); await new Promise(r => setTimeout(r, 120)); }
    for (let k = 0; k < 60 && document.querySelector('#ov').hidden; k++) await new Promise(r => setTimeout(r, 80));
    return { k: it && it.k, over: !document.querySelector('#ov').hidden, sub: document.querySelector('#ov').textContent, done: C.dailyDone(), steps: C.daySteps() }; });
  ok('daily puzzle: played with the help to the answer = missed; the card says it will come back, today it is done (off the list)', miss.over && miss.done && miss.sub.includes('שׁוּב') && !miss.steps.includes('chess-daily'), JSON.stringify(miss).slice(0, 300));
  const back = await p.evaluate(k => { const K = window.LEARN; K.setNow(() => window.__d0 + 864e5); const it = window.CHESS.dailyPick(); K.setNow(null); return it.k === k; }, miss.k);
  ok('daily puzzle: the missed puzzle comes back the next day (task pool #360)', back);
  const left = await p.evaluate(() => { const K = window.LEARN, C = window.CHESS, d0 = window.__d0 + 10 * 864e5; K.setNow(() => d0); const a = C.dailyPick(); const out = []; for (let k = 1; k <= 3; k++) { K.setNow(() => d0 + k * 864e5); out.push(C.dailyPick().k); window.TAL.S().cz.dp.r = 1; window.LEARN.seen('chess-daily', out[out.length - 1], true, false); } K.setNow(null); return { a: a.k, out }; });
  ok('daily puzzle: a puzzle left unplayed comes back on a later day', left.out.slice(1).includes(left.a) && left.out[0] !== left.a, JSON.stringify(left));
  await open('chess-daily'); await L.sleep(250); await shot('daily');
  await p.evaluate(() => { window.LEARN.setNow(null); });

  // ---- B3. two players on one device ----
  await reset(); await p.evaluate(() => window.CHESS.unlockAll());
  ok('play with Dad/Mom: opens after the opening lesson, on the games island, never on the daily path', await p.evaluate(() => { const A = window.TAL.ACT['chess-duo']; return A.long && !window.TAL.dailyPool().includes('chess-duo') && window.CHESS.ISL[3].ids.includes('chess-duo') && A.avail(); }));
  await open('chess-duo'); await L.sleep(150);
  const du = await p.evaluate(() => { const C = window.CHESS, E = C.ENG, c = C.cur, sq = E.sqOf, out = {};
    const st = () => E.toFEN(c.pos), hb = () => !document.querySelector('#sTal .czhint').hidden, msg = () => document.querySelector('#sTal .czmsg').textContent;
    out.start = { t: c.pos.t, hb: hb(), msg: msg(), coach: C.COACHED.slice(-1)[0] === C.DUO_HI };
    const f0 = st(); c.tap(sq('e7')); c.tap(sq('e5')); out.blackFirst = st() === f0;                   // black may not move first
    c.tap(sq('e2')); c.tap(sq('e5')); out.illegal = st() === f0;                                          // a pawn cannot jump three
    const h = c.hint(); out.hint = { m: !!h, same: st() === f0, marked: document.querySelectorAll('#sTal .cq.hint').length, n: c.hints };
    c.tap(sq('e2')); c.tap(sq('e4')); out.after1 = { t: c.pos.t, hb: hb(), msg: msg() };
    out.hintBlack = c.hint() === null && c.hints === 1;                                                   // no hint on the parent's turn
    const f1 = st(); c.tap(sq('d2')); c.tap(sq('d4')); out.whiteTwice = st() === f1;                      // white may not move twice
    c.tap(sq('e7')); c.tap(sq('e5')); out.after2 = { t: c.pos.t, hb: hb() };
    return out; });
  ok('two players: white (the kid) starts, the turn line says so, the hint button is there', du.start.t === 'w' && du.start.hb && du.start.msg.includes('תּוֹרְךָ') && du.start.coach, JSON.stringify(du.start));
  ok('two players: turns alternate legally (black cannot move first, white cannot move twice, an illegal move is refused)', du.blackFirst && du.illegal && du.whiteTwice && du.after1.t === 'b' && du.after2.t === 'w', JSON.stringify(du));
  ok('two players: the friend\'s hint only on request and only for the kid (it marks a piece, never moves; none on the parent\'s turn, the button hides)', du.hint.m && du.hint.same && du.hint.marked === 1 && du.hint.n === 1 && du.hintBlack && !du.after1.hb && du.after1.msg.includes('אַבָּא אוֹ אִמָּא') && du.after2.hb, JSON.stringify(du));
  await shot('duo');
  await p.evaluate(() => { const C = window.CHESS, E = C.ENG, c = C.cur, sq = E.sqOf; for (const [a, z] of [['f1', 'c4'], ['b8', 'c6'], ['d1', 'h5'], ['g8', 'f6'], ['h5', 'f7']]) { c.tap(sq(a)); c.tap(sq(z)); } });
  for (let k = 0; k < 40 && !(await ovOpen()); k++) await L.sleep(60);
  ok('two players: the kid\'s mate ends the game with "you won", recorded', (await ovOpen()) && await p.evaluate(() => document.querySelector('#ov').textContent.includes('נִצַּחְתָּ') && (window.TAL.S().tl['chess-duo'] || {}).n >= 1));

  // ---- B4. the game vs the friend: level up after 2 wins, down after 3 losses, the review after the game ----
  const game = async res => { await open('chess-play'); await L.sleep(100);
    await p.evaluate(r => { const C = window.CHESS, E = C.ENG; C.cur.play(E.legal(C.cur.pos).find(m => E.sqName(m.f) === 'e2' && E.sqName(m.t) === 'e4')); }, res); await L.sleep(120);
    for (let k = 0; k < 20 && (await p.evaluate(() => window.CHESS.cur && window.CHESS.cur.pos && window.CHESS.cur.pos.t !== 'w')); k++) await L.sleep(60);
    await p.evaluate(r => window.CHESS.cur.end(r), res);
    let rv = null; for (let k = 0; k < 40 && !(await ovOpen()); k++) { rv = rv || await p.evaluate(() => { const c = window.CHESS.cur; return c && c.best ? { tip: c.tip, sub: (document.querySelector('#sTal .czsub') || {}).textContent, good: document.querySelectorAll('#sTal .cq.good').length } : null; }); if (rv) { await p.evaluate(() => window.CHESS.solve()); } await L.sleep(80); }
    return { rv, gl: await p.evaluate(() => window.CHESS.ST().gl), sub: await p.evaluate(() => document.querySelector('#ov').textContent) }; };
  await p.evaluate(() => { const z = window.CHESS.ST(); z.gl = 1; z.gw = 0; z.gls = 0; delete z.gd; });
  const g1 = await game('win');
  ok('after a game the friend shows one good moment (a board) and one "next time try ..." line', !!g1.rv && g1.rv.good === 1 && g1.rv.sub.startsWith('בַּפַּעַם הַבָּאָה נַסֵּה'), JSON.stringify(g1.rv));
  const g2 = await game('win');
  ok('level: 1 win keeps level 1, the 2nd win goes up to 2 and the card says so', g1.gl === 1 && g2.gl === 2 && g2.sub.includes('עָלִיתָ שָׁלָב'), JSON.stringify([g1.gl, g2.gl]));
  await shot('level-up');
  const l1 = await game('lose'), l2 = await game('lose'), l3 = await game('lose');
  ok('level: 2 losses keep it, the 3rd goes down (positive words on the card)', l1.gl === 2 && l2.gl === 2 && l3.gl === 1 && l3.sub.includes('בְּנַחַת') && l3.sub.includes('הֶחָבֵר נִצֵּחַ'), JSON.stringify([l1.gl, l2.gl, l3.gl]));
  ok('the friend plays at the saved level (level 6 = the strongest)', await p.evaluate(async () => { window.CHESS.ST().gl = 6; window.TAL.ACT['chess-play'].run(() => {}); const l = window.CHESS.cur.lvl; window.CHESS.ST().gl = 1; return l === 6; }));
  await p.evaluate(() => { window.CHESS.ST().gl = 2; });

  // ---- B5. the parent day view ----
  const pv = await p.evaluate(() => { const box = document.createElement('div'); const secs = []; window.PDAY.view(box, { sec: (b, t, html) => { secs.push(t + '|' + (html || '')); const d = document.createElement('div'); d.innerHTML = html || ''; b.appendChild(d); return d; } }); const s = secs.find(x => x.startsWith('שחמט|')) || ''; const d = document.createElement('div'); d.innerHTML = s; return d.textContent; });
  ok('parent day view: the chess level, the games vs the friend that day (with wins), the chapters done', pv.includes('רמת המשחק מול החבר: 2 מתוך 6') && pv.includes('משחקים מול החבר ביום הזה: 5 (ניצחונות: 2)') && pv.includes('פרקים שהושלמו: 19 מתוך 19'), pv);
  // ---- C. #2208 Thinking Games World: a new peer of the thinking tower, a hub with Chess first, nothing starts by itself ----
  const tw = await p.evaluate(() => { const T = window.TAL, th = T.BUILD.find(b => b.id === 'think'), g = T.BUILD.find(b => b.id === 'games'), grp = T.GROUPS.find(x => x.ids.includes('think'));
    return { thinkActs: th.acts.map(a => a.id).join(), thinkName: th.name, games: !!g, same: !!grp && grp.ids.includes('games'), order: grp ? grp.ids.indexOf('games') - grp.ids.indexOf('think') : 0 }; });
  ok('#2208 the new world is a peer of the thinking tower (same group, next to it); the tower is unchanged', tw.games && tw.same && tw.order === 1 && tw.thinkActs.startsWith('think-sudoku,think-maze,think-mem,think-pat') && !tw.thinkActs.includes('games-hub') && tw.thinkName === 'מִגְדַּל הַחֲשִׁיבָה', JSON.stringify(tw));
  await p.evaluate(() => { const S = window.TAL.S(); S.tl = {}; S.cz = { mv: 6, mate: 1 }; ['chess-board', 'chess-moves', 'chess-mini'].forEach(id => window.TAL.record(id, 2)); window.__before = JSON.stringify([S.tl, S.cz]); });
  const hub = await p.evaluate(() => { document.querySelector('#ov').hidden = true; const T = window.TAL; window.__cur0 = window.CHESS.cur; T.openBuilding(T.BUILD.find(b => b.id === 'games'));
    const tiles = [...document.querySelectorAll('#sTal .gameshub .actc')].map(e => e.dataset.act);
    return { tiles, shown: !document.querySelector('#sTal').hidden, chessStarted: window.CHESS.cur !== window.__cur0, hud: document.querySelector('#hudMid').textContent }; });
  ok('#2208 opening the new world shows the hub with Chess as the first tile, and nothing starts by itself', hub.shown && hub.tiles[0] === 'game:chess' && !hub.chessStarted && hub.hud.includes('מִשְׂחֲקֵי'), JSON.stringify(hub));
  await p.click('#sTal .gameshub .actc[data-act="game:chess"]');
  const cm = await p.evaluate(() => { const C = window.CHESS; return { map: !!(C.cur && C.cur.map), next: C.cur && C.cur.next, same: JSON.stringify([window.TAL.S().tl, window.TAL.S().cz]) === window.__before }; });
  ok('#2208 the Chess tile opens the existing chess course map at the same place; the saved progress is unchanged', cm.map && cm.next === 'chess-capture' && cm.same, JSON.stringify(cm));
  await p.click('#btnBack');
  ok('#2208 one Back from the chess map returns to the hub; one Back from the hub leaves the world', await p.evaluate(() => !!document.querySelector('#sTal .gameshub')) && (await p.click('#btnBack'), await p.evaluate(() => !document.querySelector('#sTal .gameshub'))));
  // ---- D. #2208 the owner's path with an ACTIVE daily path: Something else > Explore > Thinking Games World > Chess (real clicks, walk.js) ----
  // the hub is noDaily and the quick picker lists daily-eligible buildings only: the world must still be reachable, and the chess progress stays as it was
  await p.evaluate(() => { document.querySelector('#ov').hidden = true; const T = window.TAL, S = T.S(); S.prof = { an: 'cat', col: '#3a8fc4', love: 'art' }; S.coach = { tour: 1 }; delete S.daily; T.chooseDay('math'); window.__before2 = JSON.stringify([S.tl, S.cz]); window.OREN.showMap(); });
  const click = async sel => { await p.waitForSelector(sel, { state: 'visible', timeout: 3000 }); await p.click(sel); await L.sleep(250); };
  const STEPS = ['home with an active path', 'Something else', 'Explore', 'Thinking Games World', 'Chess'];
  const wp = await W.walkScreens(STEPS, async id => {
    if (id === STEPS[0]) { const d = await p.evaluate(() => { const d = window.TAL.S().daily; return !!(d && d.t.length && d.done.some(x => !x)); }); if (!d) throw new Error('no active daily path'); }
    else if (id === STEPS[1]) { await click('#sHome .dmore[data-act="more"]'); if (await p.evaluate(() => !!document.querySelector('#sTal .two'))) { await p.click('#btnBack'); await L.sleep(250); await click('#sHome .dmore[data-act="more"]'); } }
    else if (id === STEPS[2]) await click('#sTal .dcard[data-act="o:g:explore"]');
    else if (id === STEPS[3]) await click('#sTal .dcard[data-act="o:b:games"]');
    else await click('#sTal .gameshub .actc[data-act="game:chess"]');
  }, async id => {
    const at = await p.evaluate(() => ({ other: !!document.querySelector('#sTal .dall'), hub: !!document.querySelector('#sTal .gameshub'), map: !!(window.CHESS.cur && window.CHESS.cur.map), pathOn: !!(window.TAL.S().daily && window.TAL.S().daily.t.length) }));
    if (id === STEPS[0]) return at.pathOn || 'no daily path';
    if (id === STEPS[1] || id === STEPS[2]) return at.other || 'the "other" list is not shown';
    if (id === STEPS[3]) return at.hub || 'the Games hub did not open';
    return (at.map && JSON.stringify(await p.evaluate(() => [window.TAL.S().tl, window.TAL.S().cz])) === await p.evaluate(() => window.__before2)) || 'the chess map did not open with the saved progress';
  });
  res.push(W.walkLine('#2208 Something else > Explore > Thinking Games World > Chess works with an active daily path, progress kept', wp));
  await p.click('#btnBack');
  ok('#2208 Back from the chess map returns to the Games hub, then to the Explore list', await p.evaluate(() => !!document.querySelector('#sTal .gameshub')) && (await p.click('#btnBack'), await p.evaluate(() => !!document.querySelector('#sTal .dall'))));
  // ---- B5. #2268 play events: moves (legal or not, who), the position shown and chosen, wrong answers, hints with timing, game start / end / leave, the mode. Synthetic play only, each event once. ----
  const EK = ['cmove', 'cshow', 'cwrong', 'chint', 'cgame'];
  const evs = () => p.evaluate(ks => window.__EV.buf.filter(e => ks.includes(e.k)).map(e => Object.assign({}, e)), EK);
  const ev0 = async () => { const n = (await evs()).length; return async () => (await evs()).slice(n); };
  const sel = (a, k, o = {}) => a.filter(e => e.k === k && Object.keys(o).every(x => e[x] === o[x]));
  { // lesson: the opening lesson shows position o0, a wrong (legal but not asked) move is logged, then the right one; one wrong answer for the question
    const get = await ev0(); await open('chess-open'); await L.sleep(150);
    await p.evaluate(() => { const c = window.CHESS.cur, el = c.el, t = s => el.querySelector(`[data-s="${window.CHESS.ENG.sqOf(s)}"]`); t('e2').click(); t('e3').click(); });
    await L.sleep(100); await p.evaluate(() => window.CHESS.cur.solve()); await L.sleep(100);
    const a = await get();
    ok('#2268 lesson: the opening position is logged as shown once (id only), mode lesson', sel(a, 'cshow', { po: 'o0', md: 'lesson', ls: 'chess-open' }).length === 1, JSON.stringify(a));
    ok('#2268 lesson: each tap that moves is one cmove with piece, squares and the position id; the wrong choice and the right choice both there', sel(a, 'cmove', { po: 'o0', md: 'lesson', ok: 1, by: 'k', pc: 'p', fr: 'e2', to: 'e3' }).length === 1 && sel(a, 'cmove', { po: 'o0', ok: 1 }).length === 2, JSON.stringify(sel(a, 'cmove')));
    ok('#2268 lesson: one wrong answer is logged once for the question', sel(a, 'cwrong', { q: 0, n: 1 }).length === 1, JSON.stringify(sel(a, 'cwrong')));
    await p.evaluate(() => { document.querySelector('#ov').hidden = true; });
  }
  { // two players: an illegal tap, a hint (timing), moves by the kid and by the adult, start
    const get = await ev0(); await open('chess-duo'); await L.sleep(150);
    await p.evaluate(() => { const C = window.CHESS, c = C.cur, sq = C.ENG.sqOf; c.tap(sq('e2')); c.tap(sq('e5')); c.hint(); c.tap(sq('e2')); c.tap(sq('e4')); c.tap(sq('e7')); c.tap(sq('e5')); });
    const a = await get();
    ok('#2268 duo: one start in mode duo', sel(a, 'cgame', { a: 'start', md: 'duo' }).length === 1, JSON.stringify(sel(a, 'cgame')));
    ok('#2268 duo: the illegal tap is one cmove ok:0, the two legal moves are ok:1 by the kid then by the adult', sel(a, 'cmove', { md: 'duo', ok: 0, pc: 'p' }).length === 1 && sel(a, 'cmove', { md: 'duo', ok: 1, by: 'k', fr: 'e2', to: 'e4' }).length === 1 && sel(a, 'cmove', { md: 'duo', ok: 1, by: 'a', fr: 'e7', to: 'e5' }).length === 1, JSON.stringify(sel(a, 'cmove')));
    const h = sel(a, 'chint', { md: 'duo' });
    ok('#2268 duo: the hint request is one chint with its timing in seconds', h.length === 1 && typeof h[0].sec === 'number' && h[0].sec >= 0 && h[0].sec < 30, JSON.stringify(h));
    await open('chess-world'); await L.sleep(1600);
    const b = await get();
    ok('#2268 duo: leaving before the end is one leave event (no end)', sel(b, 'cgame', { a: 'leave', md: 'duo' }).length === 1 && sel(b, 'cgame', { a: 'end' }).length === 0, JSON.stringify(sel(b, 'cgame')));
  }
  { // game vs the friend: start with the level, the kid's move, the friend's reply (by f), the hint, the outcome once
    const get = await ev0(); await open('chess-play'); await L.sleep(150);
    await p.evaluate(() => { const C = window.CHESS, E = C.ENG; C.cur.hint(); C.cur.play(E.legal(C.cur.pos).find(m => E.sqName(m.f) === 'e2' && E.sqName(m.t) === 'e4')); });
    for (let k = 0; k < 30 && (await p.evaluate(() => window.CHESS.cur.pos.t !== 'w')); k++) await L.sleep(60);
    await p.evaluate(() => window.CHESS.cur.end('win')); await L.sleep(100);
    const a = await get();
    ok('#2268 game: one start (mode game, with the level) and one end with the result, the number of kid moves and hints', sel(a, 'cgame', { a: 'start', md: 'game' }).length === 1 && typeof sel(a, 'cgame', { a: 'start' })[0].lv === 'number' && sel(a, 'cgame', { a: 'end', md: 'game', res: 'win', mv: 1, hn: 1 }).length === 1, JSON.stringify(sel(a, 'cgame')));
    ok('#2268 game: the kid\'s move is by k, the friend\'s reply is one cmove by f', sel(a, 'cmove', { md: 'game', by: 'k', ok: 1 }).length === 1 && sel(a, 'cmove', { md: 'game', by: 'f', ok: 1 }).length === 1, JSON.stringify(sel(a, 'cmove')));
    ok('#2268 game: one hint with timing', sel(a, 'chint', { md: 'game' }).length === 1, JSON.stringify(sel(a, 'chint')));
    ok('#2268 events carry ids and numbers only (no Hebrew text)', a.every(e => !/[\u0590-\u05ff]/.test(JSON.stringify(e))), JSON.stringify(a.slice(0, 3)));
    await p.evaluate(() => { document.querySelector('#ov').hidden = true; });
  }
  ok('no JS errors', errs.length === 0, errs.slice(0, 5).join(' | '));
  await b.close(); L.finish('chess4', res);
})();
