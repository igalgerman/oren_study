// #2466 chess: a clear start of a game against the friend. One picture (your colour), one spoken line (once), one big start button;
// leaving in the first seconds is one leave event (ids and numbers only). Usage: node tests/chess8.test.js [desktop|phone]
const { chromium } = require('playwright');
const L = require('./lib.js');
const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
(async () => {
  const br = await chromium.launch(); const ctx = await br.newContext(L.VIEWPORT);
  await ctx.addInitScript(() => { try { localStorage.clear(); } catch (e) {} window.__fast = true; window.__noFamily = true; });
  const p = await ctx.newPage(); const errs = []; p.on('pageerror', e => errs.push(e.message));
  await p.goto(L.URL); await L.noCoach(p);
  await p.evaluate(() => { window.__said = []; window.__evs = []; const O = window.OREN, s0 = O.say, t0 = O.track;
    O.say = function (t) { window.__said.push(String(t)); return s0 && s0.apply(this, arguments); };
    O.track = function (k, d) { if (k === 'cgame') window.__evs.push(Object.assign({}, d)); return t0 && t0.apply(this, arguments); }; });
  await p.evaluate(() => { const T = window.TAL.S(); T.tl = T.tl || {}; T.tl['chess-open'] = { n: 1, s: 3 }; });
  const open = id => p.evaluate(id => { document.querySelector('#ov').hidden = true; window.TAL.ACT[id].run(() => {}); }, id);
  await open('chess-play'); await L.sleep(250);
  const s = await p.evaluate(() => { const vis = x => x.offsetParent && !x.disabled, st = document.querySelector('#sTal .czstart');
    const bs = st ? [...st.querySelectorAll('button')].filter(vis) : [], r = bs[0] && bs[0].getBoundingClientRect(), pic = st ? [...st.querySelectorAll('svg.czp')] : [];
    return { has: !!st, board: !!document.querySelector('#sTal .czb'), btns: bs.length, inView: !!r && r.top >= 0 && r.bottom <= innerHeight && r.left >= 0 && r.right <= innerWidth, big: !!r && r.height >= 44,
      white: pic.filter(x => x.classList.contains('w')).length, said: window.__said.slice(), scroll: document.documentElement.scrollWidth <= innerWidth + 1, ev: window.__evs.slice(), txt: st ? st.textContent : '' }; });
  ok('the start screen shows, no board yet', s.has && !s.board, JSON.stringify(s));
  ok('exactly one big start button, fully on the screen (no scroll)', s.btns === 1 && s.big && s.inView && s.scroll, JSON.stringify(s));
  ok('the button is a start word (not continue)', /מַתְחִילִים/.test(s.txt) && !/הַמְשֵׁךְ/.test(s.txt) && /מַתְחִילִים/.test(await p.evaluate(() => window.CHESS.START_TXT)), s.txt);
  ok('your colour is a picture (a white piece)', s.white >= 1);
  const line = await p.evaluate(() => window.CHESS.START_TXT);
  ok('the line says who plays which colour and what to tap', /הַלְּבָנִים/.test(line) && /הַשְּׁחוֹרִים/.test(line) && /לְחַץ|לוֹחֲצִים|תִּלְחַץ|לָחַץ/.test(line), line);
  ok('the line is spoken once', s.said.filter(t => t.replace(/[֑-ׇ]/g, '') === line.replace(/[֑-ׇ]/g, '')).length === 1, JSON.stringify(s.said));
  ok('the line is in the pregen list', await p.evaluate(() => window.CHESS.speakList().includes(window.CHESS.START_TXT)));
  ok('no game start event yet', s.ev.filter(e => e.a === 'start').length === 0, JSON.stringify(s.ev));
  // leave from the start screen in the first seconds: one leave event, ids and numbers only
  await open('chess-world'); await L.sleep(1300);
  const lv = await p.evaluate(() => window.__evs.slice());
  ok('leaving the start screen is one leave event with a small sec, at:start', lv.filter(e => e.a === 'leave' && e.at === 'start' && e.sec <= 3).length === 1 && lv.filter(e => e.a === 'end').length === 0, JSON.stringify(lv));
  ok('events hold no Hebrew text', lv.every(e => !/[֐-׿]/.test(JSON.stringify(e))));
  // start: the board opens, one start event, the line is not said again
  await p.evaluate(() => { window.__said.length = 0; window.__evs.length = 0; });
  await open('chess-play'); await L.sleep(200); await p.evaluate(() => { window.__said.length = 0; window.__evs.length = 0; });
  await p.click('#sTal .czstart button'); await L.sleep(250);
  const g = await p.evaluate(() => ({ board: !!document.querySelector('#sTal .czb'), start: !!document.querySelector('#sTal .czstart'), cur: !!window.CHESS.cur, ev: window.__evs.slice(), said: window.__said.slice() }));
  ok('the start button opens the board with the game running', g.board && !g.start && g.cur);
  ok('one game start event', g.ev.filter(e => e.a === 'start').length === 1 && g.ev.filter(e => e.a === 'leave').length === 0, JSON.stringify(g.ev));
  ok('the start line is not said again on the board', !g.said.some(t => t.replace(/[֑-ׇ]/g, '') === line.replace(/[֑-ׇ]/g, '')), JSON.stringify(g.said));
  // play again (after a result) and a resumed game go straight to the board
  await p.evaluate(() => { window.CHESS.cur.end('win'); });
  for (let k = 0; k < 60 && !(await p.evaluate(() => !!document.querySelector('#ov') && !document.querySelector('#ov').hidden)); k++) await L.sleep(100);
  await p.evaluate(() => { window.CHESS.ST().rs = window.CHESS.ENG.toSave(window.CHESS.ENG.fromFEN(window.CHESS.ENG.PUZ[0])); window.OREN.persist(); document.querySelector('#ov').hidden = true; window.TAL.ACT['chess-play'].run(() => {}); });
  await L.sleep(150);
  ok('a game in progress shows the resume offer, not the start screen', await p.evaluate(() => !!document.querySelector('#sTal .czresume') && !document.querySelector('#sTal .czstart')));
  await p.click('#sTal .czresume button'); await L.sleep(200);
  ok('resume goes straight to the board', await p.evaluate(() => !!document.querySelector('#sTal .czb') && !document.querySelector('#sTal .czstart')));
  ok('no JS errors', errs.length === 0, errs.slice(0, 5).join(' | '));
  await br.close(); L.finish('chess8', res);
})();
