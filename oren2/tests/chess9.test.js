// #3195 chess rescue: a short "save your piece" game with optional hints, no timer, no speed reward.
// Synthetic positions only. Solved with and without hints (and with wrong tries) gives the SAME reward; a wrong move offers a retry.
// Usage: node tests/chess9.test.js [desktop|phone]
const { chromium } = require('playwright');
const L = require('./lib.js');
const E = require('../chess.js');
const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
const hebBad = t => (t.match(/[א-תְ-ׇ]+/g) || []).some(w => (w.match(/[א-ת]/g) || []).length > 1 && !/[ְ-ׇ]/.test(w));

// ---- A. the engine side: every rescue position is a real rescue ----
{ const R = E.RESCUE;
  ok('a few rescue positions (3)', Array.isArray(R) && R.length === 3, String(R && R.length));
  const bad = [];
  (R || []).forEach((f, i) => { const p = E.fromFEN(f); const ms = E.legal(p), saves = ms.filter(m => !E.threatened(E.make(p, m), 'w').length);
    if (!E.threatened(p, 'w').length) bad.push(i + ':nothing in danger'); if (E.inCheck(p)) bad.push(i + ':in check'); if (E.inCheck(Object.assign({}, p, { t: 'b' }))) bad.push(i + ':black (not to move) is in check'); if (ms.some(m => m.cap && m.cap.toLowerCase() === 'k')) bad.push(i + ':a move takes a king'); if (!saves.length) bad.push(i + ':no rescue'); if (saves.length === ms.length) bad.push(i + ':every move rescues'); });
  ok('each position: a piece is in danger, a rescue exists, and not every move is one', (R || []).length > 0 && !bad.length, bad.join(',')); }

(async () => {
  const br = await chromium.launch(); const ctx = await br.newContext(L.VIEWPORT);
  await ctx.addInitScript(() => { try { localStorage.clear(); } catch (e) {} window.__fast = true; window.__noFamily = true; });
  const p = await ctx.newPage(); const errs = []; p.on('pageerror', e => errs.push(e.message));
  await p.goto(L.URL); await L.noCoach(p);
  await p.evaluate(() => { const O = window.OREN; O.save.story.intro = 1; O.save.set = { brk: 0, hide: {} }; window.CHESS.unlockAll(); window.__gems = 0; const g0 = O.addGems; O.addGems = function (n) { window.__gems += (n | 0); return g0.apply(this, arguments); }; });
  const open = () => p.evaluate(() => { document.querySelector('#ov').hidden = true; window.OREN.sayNow = ''; window.TAL.ACT['chess-rescue'].run(() => {}); });
  const info = await p.evaluate(() => { const a = window.TAL.ACT['chess-rescue'], T = window.CHESS.RESCUE_TXT; return { has: !!a, noMenu: a && a.noMenu, isl: window.CHESS.ISL[3].ids.join(), texts: a ? [a.name, ...Object.values(T)] : [] }; });
  ok('a step on the games island, off the menu, kid text with nikud and no digits', info.has && info.noMenu && info.isl.includes('chess-rescue') && info.texts.every(t => typeof t === 'string' && t && !/\d/.test(t) && !hebBad(t)), JSON.stringify(info));

  // one full run; mode 'plain' = no help, no mistakes; 'help' = every help tap + a wrong move first on every round
  const run = async mode => {
    await p.evaluate(() => { window.__gems = 0; delete window.TAL.S().tl['chess-rescue']; });
    await open(); await L.sleep(250);
    const out = { wrongKept: true, retryMsg: true, boards: 0, btnsOk: true };
    for (let r = 0; r < 3; r++) {
      const st = await p.evaluate(() => ({ i: window.__quiz.i, boards: document.querySelectorAll('#sTal .czb').length, res: !document.querySelector('#ov').hidden }));
      if (st.i !== r || st.res) { out.wrongKept = false; break; }
      out.boards = st.boards;
      if (mode === 'help') {
        for (let k = 0; k < 3; k++) { await p.evaluate(() => { const b = document.querySelector('#sTal .helpbtn'); if (b) b.click(); }); await L.sleep(60); }
        const w = await p.evaluate(async () => { const c = window.CHESS.cur, i0 = window.__quiz.i, fen0 = c.fen(); c.bad(); await new Promise(r => setTimeout(r, 150));
          const m = document.querySelector('#sTal .czmsg'); return { same: window.__quiz.i === i0 && c.fen() === fen0 && document.querySelector('#ov').hidden, msg: m ? m.textContent : '' }; });
        if (!w.same) out.wrongKept = false; if (!/נַסֵּה שׁוּב/.test(w.msg)) out.retryMsg = false;
      }
      await p.evaluate(() => window.CHESS.cur.solve()); await L.sleep(mode === 'help' ? 2600 : 1700);
    }
    await L.sleep(500);
    const fin = await p.evaluate(() => ({ shown: !document.querySelector('#ov').hidden, stars: document.querySelectorAll('#ov .stars .on, #ov .star.on').length, ovText: document.querySelector('#ov').textContent, rec: (window.TAL.S().tl['chess-rescue'] || {}).s | 0, gems: window.__gems }));
    return Object.assign(out, fin); };
  const a = await run('plain'), b = await run('help');
  ok('plain run ends on the result card with 3 stars', a.shown && a.rec === 3, JSON.stringify([a.shown, a.rec]));
  ok('a run with every hint and a wrong move first on each round ends the same: result card, 3 stars', b.shown && b.rec === 3 && b.stars === a.stars, JSON.stringify([b.shown, b.rec, b.stars, a.stars]));
  ok('same reward (gems) with and without hints and wrong tries', a.gems > 0 && a.gems === b.gems, a.gems + ' vs ' + b.gems);
  ok('a wrong move changes nothing and offers a retry (the same round, the same board, a gentle line)', b.wrongKept && b.retryMsg, JSON.stringify(b));
  ok('one board per round, no countdown or timer on the screen', a.boards === 1 && await p.evaluate(() => !document.querySelector('#sTal .timer, #sTal .tmr, #sTal [class*="countdown"]')));
  // #6768 after the third help tap the shown move stays playable: one tap on the green square plays it.
  // The lesson's next-board timer is held, so the test decides when the next board comes.
  const hold = () => p.evaluate(() => { const T = window.TAL, w = window.__quiz.wrap; window.__jobs = []; window.__oks = 0;
    window.__stay0 = window.__stay0 || T.stay; T.stay = (el, fn, ms) => (el === w && (ms === window.OREN.D(1400) || ms === window.OREN.D(2200)) ? window.__jobs.push(fn) : window.__stay0(el, fn, ms));
    window.__ok0 = window.__ok0 || window.OREN.sfx.ok; window.OREN.sfx.ok = n => { window.__oks++; return window.__ok0(n); }; });
  const sq = s => `#sTal .cq[data-s="${s}"]`;
  const TXT = await p.evaluate(() => window.CHESS.RESCUE_TXT);
  const look = () => p.evaluate(() => ({ i: window.__quiz.i, fen: window.CHESS.cur.fen(), good: [...document.querySelectorAll('#sTal .cq.good')].map(c => +c.dataset.s),
    sel: [...document.querySelectorAll('#sTal .cq.sel')].map(c => +c.dataset.s), msg: (document.querySelector('#sTal .czmsg') || {}).textContent || '', jobs: window.__jobs.length, oks: window.__oks }));
  const after = (fen, f, t) => { const q = E.fromFEN(fen); return E.toFEN(E.make(q, E.legal(q).find(m => m.f === f && m.t === t))); };
  const moves = fen => { const q = E.fromFEN(fen); return E.legal(q).map(m => ({ f: m.f, t: m.t, save: !E.threatened(E.make(q, m), 'w').length })); };
  // one run of the three boards; play(board) makes the taps and returns '' or what went wrong
  const shownRun = async play => {
    await p.evaluate(() => { window.__gems = 0; const s = window.TAL.S(); delete s.tl['chess-rescue']; s.bd.ids = s.bd.ids.filter(x => x !== 'chess-rescue'); });
    await open(); await L.sleep(100); await hold();
    const bad = [];
    for (let r = 0; r < 3; r++) {
      await p.evaluate(() => { window.__jobs = []; window.__oks = 0; });
      for (let k = 0; k < 3; k++) { await p.evaluate(() => document.querySelector('#sTal .helpbtn').click()); await L.sleep(30); }
      const s = await look();
      if (s.i !== r || s.good.length !== 1 || s.sel.length !== 1) { bad.push(r + ': no shown move ' + JSON.stringify(s)); break; }
      const why = await play({ fen: s.fen, f: s.sel[0], t: s.good[0], r });
      if (why) bad.push(r + ': ' + why);
      if ((await look()).jobs !== 1) { bad.push(r + ': not one next step, ' + (await look()).jobs); break; }
      await p.evaluate(() => window.__jobs.shift()()); await L.sleep(30);
    }
    await p.waitForFunction(() => !document.querySelector('#ov').hidden, null, { timeout: 3000 }).catch(() => {});
    const end = await p.evaluate(() => { window.TAL.stay = window.__stay0; window.OREN.sfx.ok = window.__ok0;
      return { shown: !document.querySelector('#ov').hidden, stars: (window.TAL.S().tl['chess-rescue'] || {}).s | 0, gems: window.__gems }; });
    return Object.assign(end, { bad }); };
  const solved = async (fen, f, t) => { const s = await look();
    return s.fen === after(fen, f, t) && s.msg === TXT.right && s.oks === 1 && s.jobs === 1 ? '' : 'not played: ' + JSON.stringify(s); };
  const plays = {
    'one tap on the green square': async b => { await p.click(sq(b.t)); return solved(b.fen, b.f, b.t); },
    'the marked piece, then the green square': async b => { await p.click(sq(b.f)); const s = await look(); await p.click(sq(b.t));
      return (s.good.join() === String(b.t) ? '' : 'the green square lost its mark; ') + await solved(b.fen, b.f, b.t); },
    'another rescue move': async b => { const m = moves(b.fen).find(m => m.save && (m.f !== b.f || m.t !== b.t)); if (!m) return 'no other rescue';
      await p.click(sq(m.f)); await p.click(sq(m.t)); return solved(b.fen, m.f, m.t); },
    'a move that does not rescue, then the green square': async b => { const m = moves(b.fen).find(m => !m.save && m.t !== b.t);
      await p.click(sq(m.f)); await p.click(sq(m.t)); const s = await look(); await p.click(sq(b.t));
      return (s.fen === b.fen && s.msg === TXT.retry && s.jobs === 0 && s.good.join() === String(b.t) ? '' : 'wrong move: ' + JSON.stringify(s) + '; ') + await solved(b.fen, b.f, b.t); },
    'a piece that cannot reach the green square, then the green square': async b => { const m = moves(b.fen).find(m => m.f !== b.f && !moves(b.fen).some(x => x.f === m.f && x.t === b.t));
      if (!m) return 'no such piece'; await p.click(sq(m.f)); await p.click(sq(b.t)); return solved(b.fen, b.f, b.t); },
    'quick repeated taps': async b => { await p.evaluate(s => { const el = document.querySelector(s); el.click(); el.click(); el.click(); }, sq(b.t)); return solved(b.fen, b.f, b.t); },
  };
  for (const parent of [false, true]) {
    if (parent) { await p.evaluate(() => window.TAL.parentPanel('try')); await p.locator('#sPar .bigbtn', { hasText: 'לשחק כהורה' }).click(); }
    const mode = parent ? 'parent try-out' : 'kid lesson';
    ok(mode + ' uses the expected save (#6768)', await p.evaluate(() => window.OREN.isParentPlay) === parent);
    for (const viewport of [{ width: 1366, height: 768 }, { width: 390, height: 844 }]) {
      await p.setViewportSize(viewport);
      const where = '#6768 ' + mode + ' ' + viewport.width + 'x' + viewport.height + ', ';
      // the reference: the same three moves made by picking the piece, then the square
      const ref = await shownRun(plays['the marked piece, then the green square']);
      ok(where + 'after three help taps the marked piece then the green square plays the move, the square stays green', !ref.bad.length && ref.shown && ref.stars === 3 && ref.gems > 0, JSON.stringify(ref));
      // every way of tapping once (kid, desktop); the other screens and the try-out check the reported one tap (time budget)
      const first = !parent && viewport.width === 1366;
      for (const name of first ? Object.keys(plays).filter(n => n !== 'the marked piece, then the green square') : ['one tap on the green square']) {
        const got = await shownRun(plays[name]);
        ok(where + name + ': played once, same stars and gems', !got.bad.length && got.shown && got.stars === ref.stars && got.gems === ref.gems, JSON.stringify(got) + ' vs ' + ref.stars + '/' + ref.gems);
      }
    }
  }
  ok('no JS errors', errs.length === 0, errs.slice(0, 5).join(' | '));
  await br.close();
  console.log(res.join('\n')); const f = res.filter(x => x.startsWith('FAIL')).length;
  console.log(`RESULT chess9 ${res.length - f} ${f}`); process.exit(f ? 1 : 0);
})();
