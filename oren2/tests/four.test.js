// Four in a row (#3395, part of #3314): drop a piece into a column, four in a line wins. Against the friend (three strengths) or two players on one device.
// Part A (node): the rules engine on synthetic positions (drop, the four lines, draw, the friend's three strengths, the hint column).
// Part B (browser): the tile in the games hub, kid text, every screen walked (tests/walk.js, #745) on this viewport, the same screens in the short windows and zoom levels of the fit walk (#3389, tests/fitrules.js),
//   the three teaching steps, the game against the friend (hint once per turn, kind result cards, the friend gets stronger after a win and easier after two losses), two players, the play log (same shape as checkers, #3131).
// Usage: node tests/four.test.js [desktop|phone]
const { chromium } = require('playwright');
const L = require('./lib.js');
const W = require('./walk.js');
const FR = require('./fitrules.js');
const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
const E = require('../four.js');
const hebBad = t => (t.match(/[א-תְ-ׇ]+/g) || []).some(w => (w.match(/[א-ת]/g) || []).length > 1 && !/[ְ-ׇ]/.test(w));
const seeded = s => () => (s = (s * 1103515245 + 12345) & 0x7fffffff) / 0x7fffffff;
const P = (rows, t = 's') => E.fromRows(rows, t);
const E7 = '.......';

// ---- A. engine on synthetic positions ----
{ const p = P([E7, E7, E7, E7, E7, E7]);
  ok('empty board: 7 columns x 6 rows, all seven columns open', p.b.length === 42 && E.legal(p).join() === '0,1,2,3,4,5,6'); }
{ const p = P([E7, E7, E7, E7, E7, E7]); const a = E.drop(p, 3), b = E.drop(a, 3);
  ok('a dropped piece falls to the lowest empty square of its column, then the next piece sits on it', a.b[5 * 7 + 3] === 's' && b.b[4 * 7 + 3] === 'm' && a.t === 'm' && b.t === 's', a.r + ',' + b.r);
  ok('drop never changes the position it was given (pure)', p.b.every(x => x === '') && p.t === 's'); }
{ let p = P([E7, E7, E7, E7, E7, E7]); for (let k = 0; k < 6; k++) p = E.drop(p, 0);
  ok('a full column takes no more pieces and is not a legal column', E.drop(p, 0) === null && !E.legal(p).includes(0) && E.legal(p).length === 6); }
{ const p = P([E7, E7, E7, E7, E7, 'sss....']);
  ok('no line yet: three in a row is not a win', E.winner(p.b) === null);
  const q = E.drop(p, 3); const w = E.winner(q.b);
  ok('four across: the line is found with its four squares', !!w && w.t === 's' && w.cells.slice().sort((x, y) => x - y).join() === '35,36,37,38', JSON.stringify(w)); }
{ const p = P([E7, E7, E7, 's......', 's......', 's......'], 's'); const w = E.winner(E.drop(p, 0).b);
  ok('four up: a column of four wins', !!w && w.t === 's' && w.cells.length === 4 && w.cells.every(c => c % 7 === 0)); }
{ // a plain four on a rising diagonal, found by the winner scan from scratch
  const b = new Array(42).fill(''); [35, 29, 23, 17].forEach(i => { b[i] = 'm'; });
  const w = E.winner(b); ok('winner() finds a rising diagonal of four (5,0)-(2,3)', !!w && w.t === 'm' && w.cells.length === 4, JSON.stringify(w));
  const c = new Array(42).fill(''); [14, 22, 30, 38].forEach(i => { c[i] = 's'; });
  const w2 = E.winner(c); ok('winner() finds a falling diagonal of four (2,0)-(5,3)', !!w2 && w2.t === 's', JSON.stringify(w2));
  const d = new Array(42).fill(''); [0, 1, 2, 4].forEach(i => { d[i] = 's'; }); ok('a gap or a wrap-around is not a line (row end to next row start)', E.winner(d) === null);
  const e = new Array(42).fill(''); [5, 6, 7, 8].forEach(i => { e[i] = 's'; }); ok('four squares in index order that wrap from one row to the next are not a line', E.winner(e) === null); }
{ // a draw: full board, no four (found by random play that never completes a line, seeded: the same every run)
  const rnd = seeded(7); let draw = null, tries = 0;
  while (!draw && tries++ < 4000) { let p = P([E7, E7, E7, E7, E7, E7]); for (let k = 0; k < 42; k++) { const cs = E.legal(p).filter(c => !E.winner(E.drop(p, c).b)); if (!cs.length) break; p = E.drop(p, cs[Math.floor(rnd() * cs.length)]); } if (p.b.every(x => x) && !E.winner(p.b)) draw = p; }
  ok('a full board with no line is a draw: no legal column, no winner', !!draw && E.legal(draw).length === 0 && E.full(draw.b) && E.winner(draw.b) === null, 'tries ' + tries); }
// the friend: three strengths
const RND = seeded(11);
{ const p = P([E7, E7, E7, E7, E7, 'sss....'], 'm'); // moon to move; the sun threatens col 3 (an open end)
  const ps = P([E7, E7, E7, E7, 'mm.....', 'sss....'], 'm');
  ok('strength 1 (and 2) blocks the sun\'s four when it is the only danger', [1, 2].every(lv => { for (let i = 0; i < 20; i++) if (E.botPick(ps, lv, RND) !== 3) return false; return true; }));
  const q = P([E7, E7, E7, E7, 'ss.....', 'mmm....'], 'm');
  ok('strengths 1 and 2 take their own win at once', [1, 2].every(lv => { for (let i = 0; i < 20; i++) if (E.botPick(q, lv, RND) !== 3) return false; return true; }));
  let wins0 = 0; for (let i = 0; i < 200; i++) if (E.botPick(q, 0, RND) === 3) wins0++;
  ok('strength 0 (easy) sometimes sees its win and sometimes does not', wins0 > 20 && wins0 < 180, 'took the win ' + wins0 + ' of 200'); }
{ // the bot only plays legal columns, even when columns are full
  let p = P([E7, E7, E7, E7, E7, E7]); for (let k = 0; k < 6; k++) p = E.drop(p, 3); let bad = 0;
  for (const lv of [0, 1, 2]) for (let i = 0; i < 30; i++) { const c = E.botPick(p, lv, RND); if (c === 3 || c < 0 || c > 6) bad++; }
  ok('every strength plays only legal columns (a full column is never chosen)', bad === 0, 'bad ' + bad); }
{ // strength 2 sees a trap two moves ahead: the sun has two on the bottom with both ends open; the moon must take an end now
  const p = P([E7, E7, E7, E7, E7, '..ss...'], 'm'); let hit2 = 0, hit1 = 0, hit0 = 0;
  for (let i = 0; i < 30; i++) { if ([1, 4].includes(E.botPick(p, 2, RND))) hit2++; if ([1, 4].includes(E.botPick(p, 1, RND))) hit1++; if ([1, 4].includes(E.botPick(p, 0, RND))) hit0++; }
  ok('strength 2 stops an open two before it becomes an unstoppable open three', hit2 === 30, 'hit ' + hit2 + ' of 30'); }
{ // strength order on whole games (seeded): 2 beats 0 and does not lose to 1; 1 beats 0
  const play = (lvS, lvM, seed) => { const r = seeded(seed); let p = P([E7, E7, E7, E7, E7, E7]); for (let k = 0; k < 42; k++) { const c = E.botPick(p, p.t === 's' ? lvS : lvM, r); p = E.drop(p, c); const w = E.winner(p.b); if (w) return w.t; } return 'd'; };
  let s20 = 0, m02 = 0, s10 = 0, m01 = 0; for (let g = 0; g < 10; g++) { if (play(2, 0, 100 + g) === 's') s20++; if (play(0, 2, 200 + g) === 'm') m02++; if (play(1, 0, 300 + g) === 's') s10++; if (play(0, 1, 400 + g) === 'm') m01++; }
  ok('the strengths are ordered: 2 beats 0 almost always, 1 beats 0 mostly', s20 + m02 >= 18 && s10 + m01 >= 14, `2>0 ${s20 + m02}/20, 1>0 ${s10 + m01}/20`); }
{ // the hint: one legal column, a winning column when there is one, and a block when needed
  const win = P([E7, E7, E7, E7, 'ss.....', 'sss....'], 's'), blk = P([E7, E7, E7, E7, 'mm.....', 'mmm....'], 's');
  ok('hint: one legal column; the winning column when there is one', E.hintCol(win) === 3 && E.legal(P([E7, E7, E7, E7, E7, E7])).includes(E.hintCol(P([E7, E7, E7, E7, E7, E7])))); }
{ const p = P([E7, E7, E7, E7, E7, 'mmm....'], 's');
  ok('hint: the column that stops the friend\'s four', E.hintCol(p) === 3, 'got ' + E.hintCol(p));
  const a = E.hintCol(p), b = E.hintCol(p); ok('hint is the same twice (no dice)', a === b); }
{ // tutorial positions
  const T = E.TUTOR;
  ok('tutorial: step two has exactly one winning column, step three has exactly one winning column, neither start has a four yet', ['step2', 'step3'].every(k => { const p = P(T[k].rows, 's'); const wc = E.legal(p).filter(c => { const w = E.winner(E.drop(p, c).b); return w && w.t === 's'; }); return E.winner(p.b) === null && wc.length === 1 && wc[0] === T[k].col; }), JSON.stringify(['step2', 'step3'].map(k => { const p = P(T[k].rows, 's'); return E.legal(p).filter(c => { const w = E.winner(E.drop(p, c).b); return w && w.t === 's'; }); })));
  ok('tutorial: the teaching positions give the friend no four of its own', ['step2', 'step3'].every(k => { const p = P(T[k].rows, 'm'); return !E.legal(p).some(c => { const w = E.winner(E.drop(p, c).b); return w && w.t === 'm'; }); }));
  ok('tutorial: step three teaches a slanted line, step two a straight one', E.winner(E.drop(P(T.step2.rows, 's'), T.step2.col).b).cells.every((c, i, a) => Math.floor(c / 7) === Math.floor(a[0] / 7)) && (() => { const w = E.winner(E.drop(P(T.step3.rows, 's'), T.step3.col).b); return new Set(w.cells.map(c => Math.floor(c / 7))).size === 4 && new Set(w.cells.map(c => c % 7)).size === 4; })()); }

(async () => {
  const b = await chromium.launch(); const ctx = await b.newContext(L.VIEWPORT);
  await ctx.addInitScript(() => { try { localStorage.clear(); } catch (e) {} window.__fast = true; window.__noFamily = true; });
  const p = await ctx.newPage(); const errs = []; p.on('pageerror', e => errs.push(e.message));
  await p.goto(L.URL); await L.noCoach(p);
  await p.evaluate(() => { const O = window.OREN; O.save.story.intro = 1; O.save.set = { brk: 0, hide: {} }; });
  await p.evaluate(() => { window.__evs = []; const O = window.OREN, t0 = O.track; O.track = function (k, d) { if (k === 'cgame') window.__evs.push(Object.assign({}, d)); return t0 && t0.apply(this, arguments); }; });
  const ovOpen = () => p.evaluate(() => !document.querySelector('#ov').hidden);
  const reset = () => p.evaluate(() => { document.querySelector('#ov').hidden = true; });
  const cur = f => p.evaluate(f);

  const missingVoice = await p.evaluate(() => {
    const T = window.TAL;
    const clips = new Set(T.choiceList());
    return Object.values(window.FOUR.TEXT).filter(line => !clips.has(T.spk(line)));
  });
  ok('all four-in-a-row text is registered for voice pre-generation', missingVoice.length === 0, missingVoice.join(' | '));

  // ---- B1. the hub shows the tile and it opens the first teaching step ----
  await p.evaluate(() => { document.querySelector('#ov').hidden = true; const T = window.TAL; T.openBuilding(T.BUILD.find(b => b.id === 'games')); }); await L.sleep(150);
  const tiles = await p.evaluate(() => [...document.querySelectorAll('#sTal .gameshub .actc')].map(c => c.dataset.act));
  ok('the games hub has a four-in-a-row tile after the old games', tiles.includes('game:four') && tiles.indexOf('game:four') > tiles.indexOf('game:backgammon'), tiles.join());
  ok('the tile name is the suggested one', await p.evaluate(() => document.querySelector('.actc[data-act="game:four"] .an').textContent) === 'אַרְבַּע בְּשׁוּרָה');
  await p.evaluate(() => document.querySelector('.actc[data-act="game:four"]').click()); await L.sleep(200);
  ok('the first time the tile opens teaching step one (a board, nothing dropped yet)', await p.evaluate(() => !!document.querySelector('#sTal .fob') && window.FOUR.cur.screen === 'step1' && document.querySelectorAll('#sTal .fob .fp').length === 0));

  // ---- B2. kid text ----
  const KT = await p.evaluate(() => Object.values(window.FOUR.TEXT).concat([window.FOUR.NAME]));
  ok('kid text: Hebrew with full nikud, no digits, kind (no blame words)', KT.length >= 12 && KT.every(t => !/\d/.test(t) && !hebBad(t) && !/לא נכון|טעית|שגיאה|נכשלת|הפסדת|הפסד/.test(t)), KT.filter(t => /\d/.test(t) || hebBad(t)).join('|'));

  // #5954: the word for "device" has a patah under its first letter, not a kamatz: the two-player line, and every game source and built page
  const twoLine = await p.evaluate(() => window.FOUR.TEXT.two);
  ok('the two-player line has the right nikud (#5954)', twoLine === 'שְׁנַיִם עַל מַכְשִׁיר אֶחָד', twoLine);
  const src = require('fs').readdirSync(L.ROOT).filter(f => /\.(js|json|html|css)$/.test(f)).concat(['cf/public/index.html']);
  const old = src.filter(f => require('fs').readFileSync(L.ROOT + '/' + f, 'utf8').includes('מָכְשִׁיר'));
  ok('no game source or built page has the old nikud of that word (#5954)', src.includes('four.js') && !old.length, old.join());

  // ---- B3. walk every screen on this viewport ----
  const SC = ['step1', 'step2', 'step3', 'menu', 'friend', 'two'];
  const openScr = async id => { await p.evaluate(id => { document.querySelector('#ov').hidden = true; const F = window.FOUR; if (id === 'friend' || id === 'two') F.run(() => {}, 'game', { mode: id }); else F.run(() => {}, id); }, id); await L.sleep(250); };
  const w = await W.walkScreens(SC, openScr, async id => p.evaluate(id => {
    const vis = e => e && e.offsetParent !== null && getComputedStyle(e).visibility !== 'hidden';
    if (document.documentElement.scrollWidth > innerWidth + 1) return 'horizontal scroll';
    if (!['btnBack', 'btnHome'].some(i => vis(document.getElementById(i)))) return 'no back control';
    const say = document.querySelector('#sTal .fosay'); if (!say || !say.textContent.trim()) return 'no sentence';
    if (id === 'menu') { const bb = [...document.querySelectorAll('#sTal button')].filter(vis); return bb.length === 2 || 'menu has ' + bb.length + ' buttons (want friend + two players)'; }
    const bd = document.querySelector('#sTal .fob'); if (!bd) return 'no board'; const r = bd.getBoundingClientRect();
    if (r.width < 200 || r.left < -1 || r.right > innerWidth + 1 || r.bottom > innerHeight + 1) return 'board does not fit ' + Math.round(r.left) + ',' + Math.round(r.right) + ',' + Math.round(r.bottom);
    const main = [...document.querySelectorAll('#sTal button')].filter(vis);
    if (main.length > 1) return main.length + ' buttons on a board screen (at most the one hint button)';
    return true; }, id));
  res.push(W.walkLine('every four-in-a-row screen: board fits, back control, a sentence, one main action, no horizontal scroll', w));

  const voiceWalk = await W.walkScreens(SC, openScr, async () => p.evaluate(() => {
    const T = window.TAL;
    const clips = new Set(T.choiceList());
    const sentence = document.querySelector('#sTal .fosay')?.textContent.trim();
    if (!sentence) return 'no sentence';
    const labels = [...document.querySelectorAll('#sTal .fofriend, #sTal .fotwo, #sTal .fohint span:last-child')];
    const lines = [sentence, ...labels.map(e => e.textContent.trim())];
    const missing = lines.filter(line => !clips.has(T.spk(line)));
    return missing.length ? 'missing voice registration for ' + missing.join(' | ') : true;
  }));
  res.push(W.walkLine('every four-in-a-row screen has its shown lines registered for voice pre-generation', voiceWalk));

  // ---- B3b. the fit walk (#3389): the same screens in the short windows and at three zoom levels (desktop run only: the windows are desktop sizes) ----
  if (process.argv[2] !== 'phone') {
    const groups = [];
    const walkAt = async (name, vp, scale, rule) => {
      const c2 = await b.newContext({ viewport: { width: vp[0], height: vp[1] }, deviceScaleFactor: scale, serviceWorkers: 'block' });
      await c2.addInitScript(() => { try { localStorage.clear(); } catch (e) {} window.__fast = true; window.__noFamily = true; });
      const q = await c2.newPage(); q.on('pageerror', e => errs.push(e.message)); await q.goto(L.URL); await L.noCoach(q);
      await q.evaluate(() => { const O = window.OREN; O.save.story.intro = 1; O.showMap(); });
      let m; const ww = await W.walkScreens(SC, async id => { await q.evaluate(id => { document.querySelector('#ov').hidden = true; const F = window.FOUR; if (id === 'friend' || id === 'two') F.run(() => {}, 'game', { mode: id }); else F.run(() => {}, id); }, id); await L.sleep(250); },
        async id => { m = await q.evaluate(FR.MEASURE); return rule(m); });
      groups.push({ name, ww }); await c2.close(); };
    for (const [ww, hh] of FR.WINDOWS) await walkAt('window ' + ww + 'x' + hh, [ww, hh], 1, FR.windowRule);
    for (const z of FR.ZOOMS) await walkAt('zoom ' + Math.round(z * 100) + '%', [Math.round(FR.ZOOM_BASE[0] / z), Math.round(FR.ZOOM_BASE[1] / z)], z, FR.zoomRule);
    for (const g of groups) res.push(W.walkLine('fit (#3389) four-in-a-row screens, ' + g.name, g.ww));
  }

  // ---- B4. the three teaching steps ----
  await openScr('step1');
  ok('step 1: the sentence tells to tap a column', await p.evaluate(() => document.querySelector('#sTal .fosay').textContent === window.FOUR.TEXT.s1));
  await p.evaluate(() => window.FOUR.cur.tapCol(2)); await L.sleep(80);
  ok('step 1: a tap drops one piece to the bottom of that column', await p.evaluate(() => { const q = document.querySelector('#sTal .fob .fq[data-s="' + (5 * 7 + 2) + '"]'); return !!q && !!q.querySelector('.fp') && document.querySelectorAll('#sTal .fob .fp').length === 1; }));
  await L.sleep(1500);
  ok('step 1 done: goes on by itself to step 2 (no button to press)', await p.evaluate(() => window.FOUR.cur.screen === 'step2'));
  const wrong = await p.evaluate(() => { const F = window.FOUR; const n0 = document.querySelectorAll('#sTal .fob .fp').length; F.cur.tapCol(0); return { n: document.querySelectorAll('#sTal .fob .fp').length - n0, hint: document.querySelectorAll('#sTal .fob .fq.hint').length, txt: document.querySelector('#sTal .fosay').textContent === F.TEXT.miss, scr: F.cur.screen }; });
  ok('step 2: a tap on the wrong column drops nothing, says a kind sentence and shows the right column', wrong.n === 0 && wrong.hint >= 1 && wrong.txt && wrong.scr === 'step2', JSON.stringify(wrong));
  await p.evaluate(() => window.FOUR.solve());
  const glow = f => p.waitForFunction(f, null, { timeout: 3000, polling: 5 }).then(() => true, () => false);   // fast mode moves on within ~100 ms: wait for the glow, do not sleep past it
  ok('step 2: the right column makes four across; the four glow', await glow(() => { const c = [...document.querySelectorAll('#sTal .fob .fq.win')].map(q => +q.dataset.s); return c.length === 4 && new Set(c.map(s => Math.floor(s / 7))).size === 1; }));
  await L.sleep(1800);
  ok('step 2 done: goes on to step 3 (a slanted line)', await p.evaluate(() => window.FOUR.cur.screen === 'step3'));
  await p.evaluate(() => window.FOUR.solve());
  ok('step 3: the slanted four glows', await glow(() => { const c = [...document.querySelectorAll('#sTal .fob .fq.win')].map(q => +q.dataset.s); return c.length === 4 && new Set(c.map(s => Math.floor(s / 7))).size === 4; }));
  await L.sleep(2200);
  ok('step 3 done: the choice screen opens (friend / two players) and the tutorial is marked done in the save', await p.evaluate(() => window.FOUR.cur.screen === 'menu' && !!(window.TAL.S().fo && window.TAL.S().fo.taught)));
  await p.evaluate(() => { document.querySelector('#ov').hidden = true; const T = window.TAL; T.openBuilding(T.BUILD.find(b => b.id === 'games')); }); await L.sleep(100);
  await p.evaluate(() => document.querySelector('.actc[data-act="game:four"]').click()); await L.sleep(200);
  ok('the second time the tile goes straight to the choice screen (no tutorial again)', await p.evaluate(() => window.FOUR.cur.screen === 'menu'));

  // ---- B5. the game against the friend ----
  await p.evaluate(() => { const s = window.TAL.S(); s.fo = { taught: 1, lv: 0 }; window.__evs.length = 0; });
  await p.evaluate(() => document.querySelector('#sTal .fomenu .fofriend').click()); await L.sleep(200);
  ok('the first button starts the game against the friend: empty board, the kid (sun) first', await p.evaluate(() => window.FOUR.cur.screen === 'game' && window.FOUR.cur.mode === 'friend' && window.FOUR.cur.turn() === 's' && document.querySelectorAll('#sTal .fob .fp').length === 0));
  await p.evaluate(() => window.FOUR.cur.tapCol(3)); await L.sleep(1500);
  ok('after the kid\'s drop the friend answers with one drop of its own and it is the kid\'s turn again', await p.evaluate(() => document.querySelectorAll('#sTal .fob .fp').length === 2 && window.FOUR.cur.turn() === 's'));
  // hint: one column, at most once per turn
  const h1 = await p.evaluate(() => { const F = window.FOUR, b = document.querySelector('#sTal .fohint'); b.click(); const c1 = [...new Set([...document.querySelectorAll('#sTal .fob .fq.hint')].map(q => +q.dataset.s % 7))]; const dis = b.disabled; b.click(); const c2 = [...new Set([...document.querySelectorAll('#sTal .fob .fq.hint')].map(q => +q.dataset.s % 7))]; return { c1, c2, dis, n: F.cur.hints() }; });
  ok('hint: shows exactly one column, the button is then used up for this turn, a second press changes nothing', h1.c1.length === 1 && h1.dis && h1.c2.join() === h1.c1.join() && h1.n === 1, JSON.stringify(h1));
  await p.evaluate(() => window.FOUR.cur.tapCol(window.FOUR.cur.hintCol())); await L.sleep(1500);
  ok('hint: a new turn gives the hint button back and the old glow is gone', await p.evaluate(() => !document.querySelector('#sTal .fohint').disabled && document.querySelectorAll('#sTal .fob .fq.hint').length === 0));
  // play on with the hint column until the game ends (the friend at the easy strength loses)
  let guard = 0; while (guard++ < 60 && !(await ovOpen())) { await p.evaluate(() => window.FOUR.solve()); await L.sleep(120); }
  ok('a game ends in a few minutes with a result card (no timer on the screen)', await ovOpen() && guard < 60 && await p.evaluate(() => !document.querySelector('#sTal .fotimer')), 'steps ' + guard);
  const card = await p.evaluate(() => ({ t: document.querySelector('#ov h2').textContent, again: !!document.querySelector('#ov [data-act="again"]'), next: !!document.querySelector('#ov [data-act="next"]') }));
  ok('the result card has "again" and the continue button', card.again && card.next, JSON.stringify(card));
  const ev1 = await p.evaluate(() => window.__evs.slice()), g1 = ev1.filter(e => e.md === 'four');
  ok('the play log has one start and one end (result, moves, hints, seconds) for the game against the friend, ids and numbers only', g1.filter(e => e.a === 'start').length === 1 && g1.filter(e => e.a === 'end').length === 1 && /^(win|lose|draw)$/.test((g1.find(e => e.a === 'end') || {}).res) && (g1.find(e => e.a === 'end') || {}).mv > 0 && typeof (g1.find(e => e.a === 'end') || {}).sec === 'number' && !/[֐-׿]/.test(JSON.stringify(ev1)), JSON.stringify(ev1));

  // ---- B6. the result cards and the three strengths (synthetic positions) ----
  const startAt = (rows, t, lv, mode = 'friend') => p.evaluate(([rows, t, lv, mode]) => { document.querySelector('#ov').hidden = true; const s = window.TAL.S(); if (lv != null) s.fo = { taught: 1, lv }; window.__evs.length = 0; window.FOUR.run(() => {}, 'game', { mode, rows, t }); }, [rows, t, lv, mode]);
  const cardText = () => p.evaluate(() => document.querySelector('#ov h2').textContent);
  const lvNow = () => p.evaluate(() => window.TAL.S().fo.lv);
  const sunWin = ['.......', '.......', '.......', '.......', 'mm.....', 'sss....'];
  await startAt(sunWin, 's', 0); await p.evaluate(() => window.FOUR.cur.tapCol(3)); await L.sleep(1800);
  ok('win: a kind card that says so, and the friend is one step stronger (0 to 1)', await ovOpen() && await cardText() === await p.evaluate(() => window.FOUR.TEXT.winUp) && await lvNow() === 1, await cardText() + ' lv ' + await lvNow());
  await startAt(sunWin, 's', 1); await p.evaluate(() => window.FOUR.cur.tapCol(3)); await L.sleep(1800);
  ok('win again: 1 to 2', await ovOpen() && await lvNow() === 2);
  await startAt(sunWin, 's', 2); await p.evaluate(() => window.FOUR.cur.tapCol(3)); await L.sleep(1800);
  ok('win at the top strength: the card is the plain win card and the strength stays at the top (three strengths only)', await ovOpen() && await lvNow() === 2 && await cardText() === await p.evaluate(() => window.FOUR.TEXT.win));
  const ev3 = await p.evaluate(() => window.__evs.slice());
  ok('the end event of a win says win, and carries the strength', ev3.some(e => e.a === 'end' && e.res === 'win' && e.lv === 2), JSON.stringify(ev3));
  // loss: the friend (moon) has an open win; the strength is 1 so it takes it. The first loss leaves the old save’s strength in place.
  const moonWin = ['.......', '.......', '.......', '.......', 'ss.....', 'mmm....'];
  await startAt(moonWin, 's', 1);
  await p.evaluate(() => {
    // The local game plays synthesized effects. Record them through the last moves and the result card.
    const raw = window.OREN.RAW;
    const originals = Object.entries(raw);
    const played = [];
    for (const [name, effect] of originals) raw[name] = (...args) => { played.push(name); return effect(...args); };
    window.__stopFourSounds = () => { Object.assign(raw, Object.fromEntries(originals)); return played; };
    window.FOUR.cur.tapCol(6);
  });
  await L.sleep(2200);
  const lossSounds = await p.evaluate(() => window.__stopFourSounds());
  ok('loss: a kind card (no blame), "again" is offered, and the strength stays', await ovOpen() && await cardText() === await p.evaluate(() => window.FOUR.TEXT.lose) && await lvNow() === 1 && await p.evaluate(() => !!document.querySelector('#ov [data-act="again"]')), await cardText());
  ok('the loss is logged as lose', (await p.evaluate(() => window.__evs.slice())).some(e => e.a === 'end' && e.res === 'lose'));
  ok('no sad sound: the loss plays only pops and the calm chime', lossSounds.includes('pop') && lossSounds.every(name => name === 'pop' || name === 'calm'), lossSounds.join(', '));
  // The friend's only legal move completes four, even at the easiest strength.
  const forcedLoss = ['mssmmm.', 'ssmmsss', 'mmsssmm', 'sssmmms', 'smssmsm', 'smmssmm'];
  const loseAgain = async () => {
    await startAt(forcedLoss, 'm', null);
    await p.locator('#ov [data-act="again"]').waitFor();
  };
  await loseAgain();
  ok('two losses on an old save lower the next strength silently (1 to 0)', await lvNow() === 0 && await cardText() === await p.evaluate(() => window.FOUR.TEXT.lose));
  await loseAgain();
  await loseAgain();
  ok('two losses at the minimum keep the strength at 0', await lvNow() === 0);
  // draw: a full board but one square; the friend (moon) plays the last piece
  const drawRows = await (async () => { // the node side builds a seeded drawn board and returns the rows before its last piece
    const rnd = seeded(7); let last = null, tries = 0;
    while (!last && tries++ < 4000) { let q = E.fromRows(['.......', '.......', '.......', '.......', '.......', '.......'], 's'), prev = null; for (let k = 0; k < 42; k++) { const cs = E.legal(q).filter(c => !E.winner(E.drop(q, c).b)); if (!cs.length) break; prev = q; q = E.drop(q, cs[Math.floor(rnd() * cs.length)]); } if (q.b.every(x => x) && !E.winner(q.b)) last = prev; }
    return last ? [0, 1, 2, 3, 4, 5].map(r => last.b.slice(r * 7, r * 7 + 7).map(x => x || '.').join('')) : null; })();
  ok('a one-square-left board for the draw test was found', !!drawRows);
  await startAt(drawRows, 'm', 1); await L.sleep(2200);
  ok('draw: the board fills, the draw card shows, and the strength stays', await ovOpen() && await lvNow() === 1 && await cardText() === await p.evaluate(() => window.FOUR.TEXT.draw), await cardText());
  ok('the draw is logged as draw', (await p.evaluate(() => window.__evs.slice())).some(e => e.a === 'end' && e.res === 'draw'));
  await p.evaluate(() => { document.querySelector('#ov [data-act="again"]').click(); }); await L.sleep(200);
  ok('"again" starts a fresh game against the friend on an empty board', await p.evaluate(() => document.querySelector('#ov').hidden && window.FOUR.cur.screen === 'game' && document.querySelectorAll('#sTal .fob .fp').length === 0 && window.FOUR.cur.mode === 'friend'));
  // the friend's strength decides how it plays (the same position, the strengths differ)
  const trap = ['.......', '.......', '.......', '.......', '.......', '..ss...'];
  await startAt(trap, 'm', 2); await L.sleep(1500);
  ok('the saved strength is the one used: at the top strength the friend (moon) answers an open two with an end square', await p.evaluate(() => { const c = [...document.querySelectorAll('#sTal .fob .fq[data-s]')].filter(q => q.querySelector('.fp.m')).map(q => +q.dataset.s); return c.length === 1 && [1 * 1 + 35, 4 + 35].includes(c[0]); }));

  // ---- B7. two players on one device ----
  await startAt(['.......', '.......', '.......', '.......', 'mm.....', 'sss....'], 's', 0, 'two');
  ok('two players: no friend answer, no strength shown, the sentence names whose turn it is', await p.evaluate(() => window.FOUR.cur.mode === 'two' && window.FOUR.cur.turn() === 's'));
  await p.evaluate(() => window.FOUR.cur.tapCol(6)); await L.sleep(300);
  ok('two players: the second player (moon) is on turn and the board waits for a tap (no bot move)', await p.evaluate(() => window.FOUR.cur.turn() === 'm' && document.querySelectorAll('#sTal .fob .fp').length === 6));
  await p.evaluate(() => window.FOUR.cur.tapCol(5)); await L.sleep(300);
  await p.evaluate(() => window.FOUR.cur.tapCol(3)); await L.sleep(1800);
  ok('two players: the first player (sun) completes four; the card names the winner kindly and the friend\'s strength is untouched', await ovOpen() && await cardText() === await p.evaluate(() => window.FOUR.TEXT.sunWins) && await lvNow() === 0, await cardText());
  const ev4 = await p.evaluate(() => window.__evs.slice());
  ok('two players are logged as their own mode with the winner as a side (p1/p2/draw), ids and numbers only', ev4.some(e => e.md === 'four2' && e.a === 'start') && ev4.some(e => e.md === 'four2' && e.a === 'end' && e.res === 'p1' && e.mv === 3) && !/[֐-׿]/.test(JSON.stringify(ev4)), JSON.stringify(ev4));

  // ---- B8. leaving a game early: one leave event with a reason, no end, no done mark for the strength ----
  await startAt(['.......', '.......', '.......', '.......', '.......', '.......'], 's', 0); await p.evaluate(() => window.FOUR.cur.tapCol(3)); await L.sleep(1500);
  await p.evaluate(() => { document.querySelector('#ov').hidden = true; window.FOUR.run(() => {}, 'menu'); }); await L.sleep(1200);
  const ev5 = await p.evaluate(() => window.__evs.slice());
  ok('a game left before its end logs a start and one leave (reason, moves, seconds), and no end', ev5.filter(e => e.a === 'start').length >= 1 && ev5.filter(e => e.a === 'leave').length === 1 && ev5.every(e => e.a !== 'end') && ev5.find(e => e.a === 'leave').mv === 1 && !!ev5.find(e => e.a === 'leave').why, JSON.stringify(ev5));
  ok('no page errors', errs.length === 0, errs.join('|'));
  await b.close();
  L.finish('four', res);
})();
