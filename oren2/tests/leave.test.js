// #5928 and #5959: leave in the tick that schedules a delayed step, including after the last answer.
// Home stays unchanged, completed activities count, and staying lets the step run.
const W = require('./walk');
const L = require('./lib');
const { chromium } = require('playwright');
(async () => {
  const res = [], errs = [];
  // each walk has its own page (own storage), so the three run at the same time
  const b = await chromium.launch(); const open = async () => { const ctx = await b.newContext({ viewport: { width: 1366, height: 768 } });
  await ctx.addInitScript(() => { try { localStorage.clear(); } catch (e) {} window.__fast = true; window.__noFamily = true;
    // a microphone that only this suite has: __mic(text) = he read the word and the listening ended
    let fin, st; const d = { onFinal: f => { fin = f; }, onPartial: () => {}, onState: f => { st = f; }, start: async () => {}, stop: () => {} };
    window.__mic = t => { fin({ text: t }); st({ state: 'idle' }); }; window.claude = { use: async k => k === 'dictation' ? d : null };
    // read-bank2.js replaces read-build with its own round; keep the one of talents.js (the file under test) before that
    let tal; Object.defineProperty(window, 'TAL', { configurable: true, get: () => tal, set: v => { tal = v; let a; Object.defineProperty(v.ACT, 'read-build', { configurable: true, enumerable: true, get: () => a, set: x => { a = x; window.__build0 = x.run; } }); } }); });
  const p = await ctx.newPage(); p.on('pageerror', e => errs.push(e.message)); await p.goto(L.URL); await L.noCoach(p);
  await p.evaluate(() => { const O = window.OREN, T = window.TAL; O.save.story.intro = 1; O.save.set = Object.assign({}, O.save.set, { brk: 0, hide: {}, noTrio: 1 }); O.save.prof = { an: 'cat', col: '#3a8fc4', love: 'art' };
    window.LESSONS = null;   // no first-time lesson before the activity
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
    const A = window.__A = {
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
    const look = () => ({ screen: [...$('#screens').children].filter(e => e.classList.contains('screen') && !e.hidden).map(e => e.id).join(), card: !$('#ov').hidden, dialog: !$('#dlg').hidden, coach: !!document.querySelector('.coach'), hud: $('#hudMid').textContent + $('#hudMid').children.length, line: O.sayNow });
    const activityState = a => [$('#sTal').firstElementChild, a.progress?.()];
    const moved = (a, [el, progress]) => !$('#ov').hidden || !el?.isConnected || a.progress?.() !== progress;
    window.__names = Object.keys(A);
    window.__open = async name => { $('#ov').hidden = true; delete T.S().daily; T.S().typ = { best: {}, wpm: 0, c: {} }; O.showMap(); await wait(60); A[name].act(); await wait(20); };
    const n = id => ((T.S().tl[id] || {}).n) | 0;
    // In the final-round walk, play the preceding rounds before leaving.
    window.__leave = async (name, last) => { const a = A[name]; await window.__open(name); for (let k = 1; last && k < a.rounds; k++) { const state = activityState(a); await a.step(() => {}); await until(() => moved(a, state)); }
      const id = typeof a.id === 'function' ? a.id() : a.id; const n0 = id ? n(id) : 0; let home = null, opened = 0, s0 = 0; const ss = O.setScreen; await a.step(() => { O.showMap(); home = look(); s0 = says.length; O.setScreen = function (id) { opened = id; return ss.apply(this, arguments); }; });
      await wait(700); O.setScreen = ss; const now = look(); $('#ov').hidden = true;
      if (opened) return 'opened ' + opened; const d = Object.keys(now).filter(k => now[k] !== home[k]); if (d.length) return 'home changed (' + d.join(', ') + ')'; if (says.length > s0) return 'spoke: ' + says.slice(s0).join(' / ');
      if (last && id && n(id) !== n0 + 1) return 'the finished activity was not recorded'; return true; };
    window.__stay = async name => { const a = A[name]; await window.__open(name); const r = Math.max(1, a.rounds), id = typeof a.id === 'function' ? a.id() : a.id, n0 = id ? n(id) : 0;
      if (a.same) { const t = $('#sTal').innerHTML, s0 = says.length; await until(() => $('#sTal').innerHTML !== t || says.length > s0 || document.querySelector('.coach')); return true; }
      for (let k = 1; k <= r; k++) { const state = activityState(a); await a.step(() => {}); await until(() => moved(a, state)); if (k < r && !$('#ov').hidden) return 'the result card came after round ' + k; }
      if (a.rounds && $('#ov').hidden) return 'no result card'; if (!a.rounds && !$('#ov').hidden) return 'a card instead of the next screen'; const got = id ? n(id) - n0 : 1; $('#ov').hidden = true; return got === 1 || 'recorded ' + got + ' times'; }; });
  return p; };
  const [p, p2, p3] = await Promise.all([open(), open(), open()]);
  const names = await p.evaluate(() => window.__names);
  const walk = (pg, f, l) => W.walkScreens(names, async () => {}, id => pg.evaluate(([f, id, l]) => window[f](id, l), [f, id, l]));
  const [w1, w2, w3] = await Promise.all([walk(p, '__leave', 0), walk(p2, '__leave', 1), walk(p3, '__stay')]);
  res.push(W.walkLine('he goes home while a delayed step waits: no screen, card or voice comes over home', w1));
  res.push(W.walkLine('he goes home right after the last round: no card over home, the activity is recorded', w2));
  res.push(W.walkLine('he stays: the next round, the next screen or the result card still comes, recorded once', w3));
  // the same rule in the parents' panel: 'save the template' reopens the panel 0.9 s later, not after he left it
  const pan = await p.evaluate(async () => { const O = window.OREN, T = window.TAL; T.parentPanel('tmpl'); document.querySelectorAll('#sPar details').forEach(d => { d.open = true; });
    [...document.querySelectorAll('#sPar button')].find(x => /שמירת התבנית/.test(x.textContent)).click(); O.showMap(); await new Promise(r => setTimeout(r, 1200)); return [document.querySelector('#sHome').hidden, document.querySelector('#sPar').hidden, !!document.querySelector('#pw1')].join(); });
  res.push((pan === 'false,true,false' ? 'PASS ' : 'FAIL ') + 'the parents\' panel does not come back after he left it' + (pan === 'false,true,false' ? '' : ' — ' + pan));
  res.push((errs.length ? 'FAIL ' : 'PASS ') + 'no page errors' + (errs.length ? ' — ' + errs.slice(0, 3).join(' | ') : ''));
  await b.close(); L.finish('leave', res);
})().catch(e => { console.log('FAIL crashed — ' + (e && e.stack || e)); process.exit(1); });
