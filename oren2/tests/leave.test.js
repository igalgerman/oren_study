// #5928 and #5959: leave in the tick that schedules a delayed step, including after the last answer.
// Home stays unchanged, completed activities count, and staying lets the step run.
const W = require('./walk');
const L = require('./lib');
const { chromium } = require('playwright');
(async () => {
  const res = [], errs = [];
  // each walk has its own page (own storage), so the walks run at the same time; the two that leave mostly wait, so each is split over two pages
  const b = await chromium.launch(); const open = async () => { const ctx = await b.newContext({ viewport: { width: 1366, height: 768 } });
  await ctx.addInitScript(() => { try { localStorage.clear(); } catch (e) {} window.__fast = true; window.__noFamily = true;
    // a microphone that only this suite has: __mic(text) = he read the word and the listening ended
    let fin, st; const d = { onFinal: f => { fin = f; }, onPartial: () => {}, onState: f => { st = f; }, start: async () => {}, stop: () => {} };
    window.__mic = t => { fin({ text: t }); st({ state: 'idle' }); }; window.claude = { use: async k => k === 'dictation' ? d : null };
    // read-bank2.js replaces read-build with its own round; keep the one of talents.js (the file under test) before that
    let tal; Object.defineProperty(window, 'TAL', { configurable: true, get: () => tal, set: v => { tal = v; let a; Object.defineProperty(v.ACT, 'read-build', { configurable: true, enumerable: true, get: () => a, set: x => { a = x; window.__build0 = x.run; } }); } }); });
  const p = await ctx.newPage(); p.on('pageerror', e => errs.push(e.message)); await p.goto(L.URL); await L.noCoach(p);
  await p.evaluate(() => { const O = window.OREN, T = window.TAL; O.save.story.intro = 1; O.save.set = Object.assign({}, O.save.set, { brk: 0, hide: {}, noTrio: 1 }); O.save.prof = { an: 'cat', col: '#3a8fc4', love: 'art' };
    const LESSONS = window.LESSONS; window.LESSONS = null;   // no first-time lesson before the activity
    const $ = s => document.querySelector(s), key = c => document.dispatchEvent(new KeyboardEvent('keydown', { key: c, code: c === ' ' ? 'Space' : c, bubbles: true, cancelable: true }));
    const run = id => T.ACT[id].run(O.showMap), wait = ms => new Promise(r => setTimeout(r, ms)), until = async f => { for (let i = 0; i < 400; i++) { if (f()) return; await wait(5); } throw new Error('the step did not come'); };
    const says = []; const say0 = O.say; O.say = function (t) { says.push(String(t).slice(0, 40)); return say0.apply(this, arguments); };
    const mouse = (sel, k) => { const e = document.querySelectorAll(sel)[k || 0]; e.click(); };
    const jumped = f => { const j = O.sfx.jump; let n = 0; O.sfx.jump = function () { n++; const r = j && j.apply(this, arguments); if (n >= window.__code.L.len) { O.sfx.jump = j; Promise.resolve().then(f); } return r; }; };
    // act: opens the activity. step(go): does what starts the delayed step and calls go() in the same tick (or the first moment it is pending). rounds: how many steps to the result card (0 = no card, it moves to a next screen). id: the record it earns.
    const solveTiles = (q, go) => { for (const tile of q.need) [...q.row.children].find(b => !b.disabled && b.textContent === tile).click(); go(); };
    const setNumber = (prefix, value, root = $('#sTal')) => {
      const current = +root.querySelector('.' + prefix + 'num').textContent;
      const button = root.querySelector('.' + prefix + (value > current ? 'plus' : 'minus'));
      for (let k = 0; k < Math.abs(value - current); k++) button.click();
    };
    const counterRound = (id, hook, prefix, answer) => ({
      act: () => run(id), step: go => { answer(window[hook]); mouse('#sTal .' + prefix + 'check'); go(); },
      rounds: 3, id, progress: () => window[hook].round
    });
    const explore = (id, selector, rounds) => ({
      act: () => { run(id); while ($('#sTal .e2next')) mouse('#sTal .e2next'); },
      step: go => { const total = document.querySelectorAll('#sTal ' + selector).length; for (let k = 0; k < total; k++) window.EXPLORE2.step(); go(); }, rounds, id
    });
    // #6072 the maths round: two skills are due, so every round mixes them; know = every skill is mastered (the puzzle is offered)
    const MATH = ['mm-ten', 'mm-dbl']; let gems0 = 0;
    const openMath = (know, lesson) => { const L = window.LEARN, t = L.dayNum(), st = O.save.lrn = L.core.ensure({}); T.S().bd = { d: '', ids: [] }; T.S().tl['ln-math'] = undefined;
      L.DRILL_IDS.forEach(k => { const due = MATH.includes(k); if (know || due) st.k[k] = { l: 1, h: know ? '111111111111' : '0', n: know ? 12 : 1, d: t - 1, i: 3, u: due ? t - 1 : t + 9, f: 0 }; });
      window.LESSONS = lesson ? LESSONS : null; window.__lessons = !!lesson; T.S().lc = {}; gems0 = O.save.gems | 0; run('ln-math'); while ($('#sTal .lcgo')) mouse('#sTal .lcgo'); window.LESSONS = null; window.__lessons = false; };
    const answerMath = right => { const l = window.__learn; l.wrap.querySelectorAll('.chs .chb')[right ? l.ans : (l.ans + 1) % l.q.opts.length].click(); };
    const mathState = () => $('#sTal .pzoffer') || window.__learn.q;
    const mathStep = go => { if ($('#sTal .pzoffer')) mouse('#sTal .pzskip'); else answerMath(true); go(); };
    // the round counts once: 3 stars, the gems, and both skills closed with the 6 answers
    const mathCounted = (know, gems) => () => { const c = T.S().tl['ln-math'] || {}, k = MATH.map(x => O.save.lrn.k[x]), got = (O.save.gems | 0) - gems0;
      return (c.n === 1 && c.s === 3 && got === gems && k.every(x => !x.r) && k[0].n + k[1].n === (know ? 24 : 2) + 6) || 'counted wrong: ' + JSON.stringify([c, got, gems, k]); };
    const mathRound = (know, rounds, left, stayed) => ({ act: () => openMath(know), step: mathStep, rounds, last: 6, id: 'ln-math', progress: mathState, left: mathCounted(know, left), stayed: mathCounted(know, stayed) });
    const A = window.__A = {
      'ln-math': mathRound(false, 7, 23, 25),   // 6 questions, the bonus question
      'ln-math with the puzzle': mathRound(true, 8, 23, 25),   // 6 questions, the bonus question, the puzzle offer
      'ln-math, the last answer is wrong': Object.assign(mathRound(true, 7, 21, 21), { step: go => {   // no bonus question: the puzzle offer comes next
        if (window.__learn.i < 5 || $('#sTal .pzoffer')) return mathStep(go);
        answerMath(false); $('#sTal .chs .chb:not([disabled]):not(:nth-child(' + (window.__learn.ans + 1) + '))').click(); go(); if (!$('#sTal').hidden) mouse('#sTal .hintbox:not([hidden]) .bigbtn'); } }),
      'ln-math lesson game': { act: () => { openMath(false, true); if (window.__learn.mode !== 'game') throw new Error('no lesson game'); }, step: mathStep, rounds: 0, progress: mathState },
      'read-rc': { act() { const K = window.THINK, pick = K.rcPick; this.rounds = 0;   // the stories have 1 to 3 questions: draw the round's three now, so its length is known
          const l = [0, 1, 2].map(() => pick(1, T.S().th && T.S().th.rcR)); l.forEach(x => { this.rounds += x.qs.length; }); K.rcPick = () => l.shift() || pick(1); run('read-rc'); }, step: go => { mouse('#sTal .chs .chb', window.__think.ans); go(); }, id: 'read-rc', progress: () => window.__think.q },
      'think-test': { act: () => { T.S().set = Object.assign({}, T.S().set, { thTest: 1 }); run('think-test'); mouse('#sTal .bigbtn'); }, step: go => { mouse('#sTal .chs .chb', window.__think.ans); go(); }, rounds: 4, id: 'think-test', progress: () => window.__think.q },
      'typing invite': { act: () => T.typeInvite(() => {}), step: go => go(), rounds: 0 },
      'workshop restart': { act: () => run('type-workshop'), step: go => { const q = [...window.__shop.seq]; for (let i = 0; i < 9; i++) key(q[0] === 'ש' ? 'ד' : 'ש'); for (const c of q) key(c); go(); }, rounds: 0 },
      'read-build': { act: () => window.__build0(O.showMap), step: go => { for (let i = 0; i < 40; i++) document.querySelectorAll('#sTal .chs .chb:not([disabled])').forEach(x => x.click()); go(); }, rounds: 6, id: 'read-build' },
      'read-build pack': { act: () => run('read-build'), step: go => solveTiles(window.__rb2, go), rounds: 6, id: () => 'rb2-build-' + window.READBANK2.level('word') },
      'write-mix pack': { act: () => run('write-mix'), step: go => { const { miss, row } = window.__rb2; if (!miss) return solveTiles(window.__rb2, go); [...row.children].find(b => b.textContent === miss.ans).click(); go(); }, rounds: 6, id: () => 'rb2-mix-' + window.READBANK2.level('mix') },
      'write-spell pack': { act: () => run('write-spell'), step: go => solveTiles(window.__spell, go), rounds: 6, id: () => 'spell-' + window.GAPS.level('spell', 3) },
      'array sharing': counterRound('array-share', '__arr', 'ar', q => { setNumber('ar', q.res, $('#sTal [data-k=t]')); if (q.needLeft) setNumber('ar', q.left, $('#sTal [data-k=o]')); }),
      'place value': counterRound('place-blocks', '__place', 'pl', q => { setNumber('pl', Math.floor(q.res / 10), $('#sTal [data-k=t]')); setNumber('pl', q.res % 10, $('#sTal [data-k=o]')); }),
      'bridge measurement': counterRound('bridge-measure', '__bridge', 'br', q => setNumber('br', q.width)),
      'pizza sharing': counterRound('pizza-share', '__pizza', 'pz', q => setNumber('pz', q.each)),
      'fraction forms': counterRound('fraction-forms', '__fr', 'fr', q => setNumber('fr', q.n2)),
      'fraction bridge': { act: () => run('fraction-bridge'), step: go => { for (const part of window.__fb.sol) mouse('#sTal .fbtray [data-n="' + part.n + '"][data-d="' + part.d + '"]'); go(); }, rounds: 1, id: 'fraction-bridge' },
      'coin shop': counterRound('shop-coins', '__shop', 'sh', q => O.coinPut($('#sTal .coins'), O.COIN.make(q.price))),
      'four in a row lesson': { act: () => window.FOUR.run(O.showMap, 'step1'), step: go => { window.FOUR.solve(); go(); }, rounds: 0 },
      'four in a row result': {
        act: () => window.FOUR.run(O.showMap, 'game', { mode: 'friend', rows: ['.......', '.......', '.......', '.......', 'mm.....', 'sss....'], t: 's' }),
        step: go => { window.FOUR.cur.tapCol(3); go(); }, rounds: 1, id: 'fo-game'
      },
      'checkers lesson': { act: () => window.CHECKERS.run(O.showMap, 'cap1'), step: go => { window.CHECKERS.solve(); go(); }, rounds: 0 },
      'backgammon lesson': { act: () => window.BGM.step(0), step: go => { [10, 6, 8, 6].forEach(window.BGM.cur.tap); go(); }, rounds: 1, id: () => 'bg-' + window.BGM.cur.id },
      'chess board': { act: () => run('chess-board'), step: go => { window.CHESS.cur.solve(); go(); }, rounds: 6, id: 'chess-board', progress: () => window.__quiz.i },
      'music high or low': { act: () => run('mus3-hl'), step: async go => { await wait(35); mouse('#sTal .chs .chb', window.__quiz.ans); go(); }, rounds: 5, id: 'mus3-hl', progress: () => window.__quiz.i },
      'English daily round': { act() { this.rounds = window.ENGLISH2.dayScene(O.save).length; run('en-day'); }, step: go => { mouse('#sTal .chs .chb', window.__e2q?.ans); go(); }, id: 'en-day', progress: () => $('#sTal .tqc') },
      'thinking patterns': { act: () => run('think-pat'), step: go => { mouse('#sTal .chs .chb', window.__think.ans); go(); }, rounds: 6, id: 'think-pat', progress: () => window.__think.i },
      'planet order': explore('sky-order', '.e2it', 1),
      'map of Israel': explore('map-il', '.e2mapq', 5),
      'build from a plan': explore('blk-plan', '.e2bc', 3),
      'read-voice': { act: () => run('read-voice'), step: go => { mouse('#sTal .btnrow .plain'); go(); }, rounds: 6, id: 'read-voice' },
      'read-voice listening': { act: () => run('read-voice'), step: go => { const w = $('#sTal .bigw').textContent; mouse('#sTal .btnrow .blue'); go(); window.__mic(w); }, rounds: 6 },
      'rhythm: the pattern plays': { act: () => run('mus-rhythm'), step: go => { mouse('#sTal > .bigbtn'); go(); }, rounds: 4 },
      'rhythm: the round is over': { act: () => run('mus-rhythm'), step: async go => { mouse('#sTal > .bigbtn'); await until(() => /בְּדִיּוּק|פָּגַעְתָּ/.test($('#sTal .lcap').textContent)); go(); }, rounds: 4, id: 'mus-rhythm' },
      'piano result': { act: () => { run('mus-piano'); mouse('#sTal .pmode', 1); }, step: go => { const P = window.__piano; P.song[1].forEach(m => P.press(m)); go(); }, rounds: 1, id: 'mus-piano' },
      'plant quiz': { act: () => run('sci-plant'), step: go => { for (let k = 0; k < 4; k++) { window.__plant.water(); window.__plant.next(); } go(); }, rounds: 0 },
      'circuit quiz': { act: () => run('sci-circ'), step: go => { mouse('#sTal .btnrow button', 0); mouse('#sTal .btnrow button', 1); go(); }, rounds: 0 },
      'symmetry': { act: () => run('art-sym'), step: go => { window.__sym.solve(); go(); }, rounds: 5, id: 'art-sym' },
      'colour by number': { act: () => run('art-cbn'), step: go => { window.__cbn.solve(); go(); }, rounds: 1, id: 'art-cbn' },
      'code maze': { act: () => { T.S().code = {}; run('code-maze'); mouse('#sTal .lvgo'); }, step: go => new Promise(r => { jumped(() => { go(); r(); }); window.__code.solve(); }), rounds: 1, id: 'code-maze' },
      'sudoku': { act: () => run('think-sudoku'), step: go => { window.__sud.solve(); go(); }, rounds: 3, id: 'think-sudoku' },
      'maze': { act: () => run('think-maze'), step: go => { window.__maze.solve(); go(); }, rounds: 1, id: 'think-maze' },
      'memory': { act: () => run('think-mem'), step: async go => { const by = {}; document.querySelectorAll('#sTal .mc').forEach(c => (by[c.dataset.k] = by[c.dataset.k] || []).push(c)); const l = Object.values(by);
        for (let i = 0; i < l.length; i++) { l[i][0].click(); l[i][1].click(); if (i < l.length - 1) await until(() => l[i][1].classList.contains('got')); } go(); }, rounds: 1, id: 'think-mem' },
      'letter tracing': { act: () => { run('write-trace'); mouse('#sTal .bigbtn.huge'); }, step: go => { window.__wr.fill(); window.__wr.ok(); go(); }, rounds: 4, id: 'write-trace' },
      'body scan': { act: () => run('mind-scan'), step: go => go(), rounds: 0, same: 1 },
      'breath': { act: () => run('mind-breath'), step: go => go(), rounds: 0, same: 1 },
      'city greeting': { act: () => { T.S().coach = { tour: 1, home: 99 }; T.openHub(); }, step: go => go(), rounds: 0, same: 1 } };
    window.__again = async () => { $('#ov').hidden = true; O.showMap(); openMath(false, true); const c = () => T.S().tl['ln-math'] || {}, next = async () => { const q = mathState(); mathStep(() => {}); await until(() => !$('#ov').hidden || mathState() !== q); };
      while (!window.__learn.q.transfer) await next(); if (c().n !== 1) return 'counted ' + c().n + ' before the bonus question'; const g = O.save.gems;
      mouse('#sTal .lcagain'); while ($('#sTal .lcgo')) mouse('#sTal .lcgo'); await until(() => !window.__learn.q.transfer && window.__learn.i === 0);
      for (let k = 0; k < 9 && $('#ov').hidden; k++) await next(); const shown = !$('#ov').hidden; $('#ov').hidden = true;
      return (shown && c().n === 2 && O.save.gems === g) || JSON.stringify({ shown, n: c().n, gems: O.save.gems - g }); };
    const look = () => ({ screen: [...$('#screens').children].filter(e => e.classList.contains('screen') && !e.hidden).map(e => e.id).join(), card: !$('#ov').hidden, dialog: !$('#dlg').hidden, coach: !!document.querySelector('.coach'), hud: $('#hudMid').textContent + $('#hudMid').children.length, line: O.sayNow });
    const activityState = a => [$('#sTal').firstElementChild, a.progress?.()];
    const moved = (a, [el, progress]) => !$('#ov').hidden || !el?.isConnected || a.progress?.() !== progress;
    window.__names = Object.keys(A);
    window.__open = async name => { $('#ov').hidden = true; delete T.S().daily; T.S().typ = { best: {}, wpm: 0, c: {} }; O.showMap(); await wait(60); A[name].act(); await wait(20); };
    const n = id => ((T.S().tl[id] || {}).n) | 0;
    // In the final-round walk, play the preceding rounds before leaving.
    window.__leave = async (name, last) => { const a = A[name]; await window.__open(name); for (let k = 1; last && k < (a.last || a.rounds); k++) { const state = activityState(a); await a.step(() => {}); await until(() => moved(a, state)); }
      const id = typeof a.id === 'function' ? a.id() : a.id; const n0 = id ? n(id) : 0; let home = null, opened = 0, s0 = 0; const ss = O.setScreen; await a.step(() => { O.showMap(); home = look(); s0 = says.length; O.setScreen = function (id) { opened = id; return ss.apply(this, arguments); }; });
      await wait(700); O.setScreen = ss; const now = look(); $('#ov').hidden = true;
      if (opened) return 'opened ' + opened; const d = Object.keys(now).filter(k => now[k] !== home[k]); if (d.length) return 'home changed (' + d.join(', ') + ')'; if (says.length > s0) return 'spoke: ' + says.slice(s0).join(' / ');
      if (last && id && n(id) !== n0 + 1) return 'the finished activity was not recorded'; return !last || !a.left || a.left(); };
    window.__stay = async name => { const a = A[name]; await window.__open(name); const r = Math.max(1, a.rounds), id = typeof a.id === 'function' ? a.id() : a.id, n0 = id ? n(id) : 0;
      if (a.same) { const t = $('#sTal').innerHTML, s0 = says.length; await until(() => $('#sTal').innerHTML !== t || says.length > s0 || document.querySelector('.coach')); return true; }
      for (let k = 1; k <= r; k++) { const state = activityState(a); await a.step(() => {}); await until(() => moved(a, state)); if (k < r && !$('#ov').hidden) return 'the result card came after round ' + k; }
      if (a.rounds && $('#ov').hidden) return 'no result card'; if (!a.rounds && !$('#ov').hidden) return 'a card instead of the next screen'; const got = id ? n(id) - n0 : 1; $('#ov').hidden = true; return got !== 1 ? 'recorded ' + got + ' times' : !a.stayed || a.stayed(); }; });
  return p; };
  const [p, p2, p3, p4, p5] = await Promise.all([open(), open(), open(), open(), open()]);
  const names = await p.evaluate(() => window.__names);
  const walk = (pg, f, l, part = names) => W.walkScreens(part, async () => {}, id => pg.evaluate(([f, id, l]) => window[f](id, l), [f, id, l]));
  const split = async (a, b, l) => { const [x, y] = await Promise.all([a, b].map((pg, k) => walk(pg, '__leave', l, names.filter((_, i) => i % 2 === k)))); return { total: x.total + y.total, broken: [...x.broken, ...y.broken] }; };
  const [w1, w2, w3] = await Promise.all([split(p, p4, 0), split(p2, p5, 1), walk(p3, '__stay')]);
  res.push(W.walkLine('he goes home while a delayed step waits: no screen, card or voice comes over home', w1));
  res.push(W.walkLine('he goes home right after the last round: no card over home, the activity is recorded', w2));
  res.push(W.walkLine('he stays: the next round, the next screen or the result card still comes, recorded once', w3));
  // #6072 the round is already counted when the bonus question comes: "show me again" there starts a new round that ends with its own card, and pays nothing more today
  const again = await p3.evaluate(() => window.__again()).catch(e => String(e.message || e).split('\n')[0]);
  res.push((again === true ? 'PASS ' : 'FAIL ') + 'the maths lesson opened again during the bonus question: a new round, counted once more, no more gems today' + (again === true ? '' : ' — ' + again));
  // the same rule in the parents' panel: 'save the template' reopens the panel 0.9 s later, not after he left it
  const pan = await p.evaluate(async () => { const O = window.OREN, T = window.TAL; T.parentPanel('tmpl'); document.querySelectorAll('#sPar details').forEach(d => { d.open = true; });
    [...document.querySelectorAll('#sPar button')].find(x => /שמירת התבנית/.test(x.textContent)).click(); O.showMap(); await new Promise(r => setTimeout(r, 1200)); return [document.querySelector('#sHome').hidden, document.querySelector('#sPar').hidden, !!document.querySelector('#pw1')].join(); });
  res.push((pan === 'false,true,false' ? 'PASS ' : 'FAIL ') + 'the parents\' panel does not come back after he left it' + (pan === 'false,true,false' ? '' : ' — ' + pan));
  res.push((errs.length ? 'FAIL ' : 'PASS ') + 'no page errors' + (errs.length ? ' — ' + errs.slice(0, 3).join(' | ') : ''));
  await b.close(); L.finish('leave', res);
})().catch(e => { console.log('FAIL crashed — ' + (e && e.stack || e)); process.exit(1); });
