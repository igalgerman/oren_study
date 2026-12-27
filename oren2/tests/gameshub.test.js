// #3392 The thinking games hub also shows the puzzles that already exist (coding maze, picture sudoku, maze, memory) beside chess, checkers and backgammon.
// Browser only. Synthetic data only. Usage: node tests/gameshub.test.js
// A. the hub tiles (8, at most 8, Hebrew names with nikud, one name each)   B. no scrolling at 960x450, 1280x550 and phone 390x844
// C. each new tile opens its game and one Back returns to the hub           D. the games also stay where they are today (the thinking tower, the same act ids)
// F. #6131 a switched-off activity or hidden building has no puzzle tile
// E. the hub is walked on every viewport (tests/walk.js, #745): the failure line lists the screens that break the rule
const { chromium } = require('playwright');
const L = require('./lib.js');
const W = require('./walk.js');
const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
const hebBad = t => (t.match(/[א-תְ-ׇ]+/g) || []).some(w => (w.match(/[א-ת]/g) || []).length > 1 && !/[ְ-ׇ]/.test(w));
const NEW = { 'game:code': 'code-maze', 'game:sudoku': 'think-sudoku', 'game:maze': 'think-maze', 'game:memory': 'think-mem' };
const OLD = ['game:chess', 'game:checkers', 'game:backgammon', 'game:four'];
const VIEWS = [['960x450', { width: 960, height: 450 }], ['1280x550', { width: 1280, height: 550 }], ['phone 390x844', { width: 390, height: 844 }]];

(async () => {
  const b = await chromium.launch(); const errs = [];
  const open = async (vp, phone) => {
    const ctx = await b.newContext(phone ? { viewport: vp, isMobile: true, hasTouch: true } : { viewport: vp });
    await ctx.addInitScript(() => { try { localStorage.clear(); } catch (e) {} window.__fast = true; window.__noFamily = true; });
    const p = await ctx.newPage(); p.on('pageerror', e => errs.push(e.message));
    await p.goto(L.URL); await L.noCoach(p);
    await p.evaluate(() => { const O = window.OREN; O.save.story.intro = 1; O.save.set = { brk: 0, hide: {} }; });
    return { ctx, p };
  };
  const showHub = async p => { await p.evaluate(() => { document.querySelector('#ov').hidden = true; const T = window.TAL; T.openBuilding(T.BUILD.find(x => x.id === 'games')); }); await L.sleep(200); };
  const hubInfo = p => p.evaluate(() => {
    const tiles = [...document.querySelectorAll('#sTal .gameshub .actc')];
    const doc = document.documentElement, s = document.querySelector('#sTal');
    const last = Math.max(0, ...tiles.map(t => t.getBoundingClientRect().bottom)), right = Math.max(0, ...tiles.map(t => t.getBoundingClientRect().right)), left = Math.min(1e5, ...tiles.map(t => t.getBoundingClientRect().left));
    return { ids: tiles.map(t => t.dataset.act), names: tiles.map(t => t.querySelector('.an').textContent), n: tiles.length,
      vScroll: Math.max(doc.scrollHeight, document.body.scrollHeight) > innerHeight + 1 || s.scrollHeight > s.clientHeight + 1, hScroll: doc.scrollWidth > innerWidth + 1,
      lastBottom: Math.round(last), innerH: innerHeight, inside: left >= -1 && right <= innerWidth + 1 };
  });

  // ---- A. the tiles ----
  const A = await open({ width: 1366, height: 768 }, false); const p = A.p;
  await showHub(p);
  const h0 = await hubInfo(p);
  ok('A1 the hub shows chess, checkers, backgammon, four in a row (#3395), the coding maze, the picture sudoku, the maze and memory', [...OLD, ...Object.keys(NEW)].every(id => h0.ids.includes(id)), h0.ids.join());
  ok('A2 at most 8 tiles, the old games and four in a row keep the first places', h0.n <= 8 && h0.n === 8 && OLD.every((id, i) => h0.ids[i] === id), h0.ids.join());
  ok('A3 each tile has one name in Hebrew with nikud, all names different', h0.names.every(t => t.trim() && !hebBad(t) && !/\d/.test(t)) && new Set(h0.names).size === h0.n, h0.names.join('|'));

  // ---- C. each new tile opens its game, one Back returns to the hub ----
  const hudOf = () => p.evaluate(() => document.querySelector('#hudMid').textContent);
  for (const [tile, act] of Object.entries(NEW)) {
    await showHub(p);
    const want = await p.evaluate(a => window.TAL.ACT[a].name, act);
    await p.click(`#sTal .gameshub .actc[data-act="${tile}"]`); await L.sleep(300);
    const at = await p.evaluate(() => ({ hub: !!document.querySelector('#sTal .gameshub'), ov: !document.querySelector('#ov').hidden, tal: !document.querySelector('#sTal').hidden, txt: document.querySelector('#sTal').textContent.length }));
    // the lesson card (first visit of the coding maze) may cover the game: it is the game's own start, not the hub
    ok(`C1 ${tile} opens its game (${act}), not the hub`, !at.hub && (at.ov || (at.tal && at.txt > 0)), JSON.stringify(at) + ' ' + (await hudOf()) + ' want ' + want);
    await p.evaluate(() => { document.querySelector('#ov').hidden = true; });
    await p.click('#btnBack'); await L.sleep(300);
    ok(`C2 ${tile}: one Back returns to the hub`, await p.evaluate(() => !!document.querySelector('#sTal .gameshub')));
  }
  ok('C3 one more Back from the hub leaves the world (no second hub)', (await p.click('#btnBack'), await L.sleep(250), await p.evaluate(() => !document.querySelector('#sTal .gameshub'))));

  // ---- F. #6131 the parent's switches: a switched-off puzzle (or its hidden building) has no tile ----
  const tilesWith = async (offA, hide) => { await p.evaluate(([offA, hide]) => { const S = window.OREN.save.set; S.offA = offA; S.hide = hide; }, [offA, hide]); await showHub(p); return (await hubInfo(p)).ids; };
  const ALL = OLD.concat(Object.keys(NEW));
  for (const [tile, act] of Object.entries(NEW)) {
    const ids = await tilesWith({ [act]: 1 }, {});
    ok(`F1 ${act} switched off: only its tile is gone, the others keep their order`, ids.join() === ALL.filter(x => x !== tile).join(), ids.join());
  }
  const hid = await tilesWith({}, { think: 1 });
  ok('F2 the thinking tower hidden by the parent: the puzzle tiles are gone, the board games stay', hid.join() === OLD.join(), hid.join());
  const back = await tilesWith({}, {});
  ok('F3 switched on again (same save, no reload): all 8 tiles', back.join() === ALL.join(), back.join());

  // ---- D. the games also stay where they are today ----
  const D = await p.evaluate(() => { const T = window.TAL, th = T.BUILD.find(x => x.id === 'think'), g = T.BUILD.find(x => x.id === 'games');
    return { think: th.acts.map(a => a.id), games: g.acts.map(a => a.id), code: T.ACT['code-maze'] && T.ACT['code-maze'].b && T.ACT['code-maze'].b.id, byId: ['code-maze', 'think-sudoku', 'think-maze', 'think-mem'].every(id => !!T.ACT[id]) }; });
  ok('D1 the thinking tower still lists the sudoku, the maze and memory, and the coding maze', ['think-sudoku', 'think-maze', 'think-mem', 'code-maze'].every(id => D.think.includes(id)), D.think.join());
  ok('D2 the world holds only its hub act (no duplicated activities, no new activity ids)', D.games.length === 1 && D.games[0] === 'games-hub' && D.byId, D.games.join());
  const own = await p.evaluate(() => { const T = window.TAL; document.querySelector('#ov').hidden = true; T.openBuilding(T.BUILD.find(x => x.id === 'think')); return [...document.querySelectorAll('#sTal .actc')].map(c => c.dataset.act); });
  ok('D3 the thinking tower screen still shows the sudoku, the maze and memory as its own tiles (the coding maze is in its act list, D1)', ['think-sudoku', 'think-maze', 'think-mem'].every(id => own.includes('a:' + id)), own.join());
  await A.ctx.close();

  // ---- B + E. no scrolling and the walk on every viewport ----
  const ids = ['hub'].concat(Object.keys(NEW));
  for (const [label, vp] of VIEWS) {
    const V = await open(vp, label.startsWith('phone')); const q = V.p;
    await showHub(q); const h = await hubInfo(q);
    ok(`B ${label}: the hub does not scroll (vertical or horizontal) and every tile is inside the screen`, !h.vScroll && !h.hScroll && h.inside && h.lastBottom <= h.innerH, JSON.stringify({ vScroll: h.vScroll, hScroll: h.hScroll, lastBottom: h.lastBottom, innerH: h.innerH, inside: h.inside }));
    const w = await W.walkScreens(ids, async id => {
      await showHub(q);
      if (id !== 'hub') { await q.click(`#sTal .gameshub .actc[data-act="${id}"]`); await L.sleep(300); }
    }, async id => {
      if (id === 'hub') { const x = await hubInfo(q); return (!x.vScroll && !x.hScroll && x.n === 8) || 'hub scrolls or has ' + x.n + ' tiles'; }
      const left = await q.evaluate(() => !document.querySelector('#sTal .gameshub'));
      await q.evaluate(() => { document.querySelector('#ov').hidden = true; }); await q.click('#btnBack'); await L.sleep(250);
      const back = await q.evaluate(() => !!document.querySelector('#sTal .gameshub'));
      return (left && back) || (!left ? 'tile did not open the game' : 'Back did not return to the hub');
    });
    res.push(W.walkLine(`E ${label}: the hub and each tile open, and Back returns`, w));
    await V.ctx.close();
  }
  ok('no page errors', errs.length === 0, errs.slice(0, 3).join(' | '));
  await b.close();
  L.finish('gameshub', res);
})().catch(e => { console.log('FAIL crash — ' + (e && e.stack || e)); process.exit(1); });
