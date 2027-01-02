// #6754 no help bubble covers the question, the answers, help, skip or the answer box, at any window size.
// Walks every screen that has a help button (gameScreens + walkScreens of walk.js) and the chess light/dark question, taps help through every step
// and measures the shown bubble (the friend's, or the math screen's own) at every size in SIZES. Run as parts: node bubblewalk.test.js 1..PARTS.
// Faults already on main are listed in bubblewalk-known.json: a fault not in the list fails, and so does a listed one that no longer happens.
const fs = require('fs'), path = require('path');
const L = require('./lib.js'), W = require('./walk.js');
const { chromium } = require('playwright');

// The size table (width x height). A bubble fault at a NEW window size is added as a row here (see tests/README.md), not as a new one-size check.
const SIZES = [
  [360, 640], [375, 667], [390, 667], [390, 720], [390, 844], [844, 390], [521, 700], [640, 700], [760, 700], [761, 700], [800, 620],
  [899, 700], [900, 700], [901, 700], [1024, 768], [1280, 620], [1280, 720], [1366, 625], [1366, 641], [1366, 681], [1366, 768], [1920, 1080],
];
const PARTS = 6, JOBS = 3;            // PARTS = the lines "bubblewalk n" in suites-extra.txt; JOBS = windows measured side by side
// One font for every text: which fonts the game's own list finds differs between machines, and a few pixels move an overlap in or out of the list.
const FONT = "*{font-family:'Liberation Sans','Noto Color Emoji'!important}";
const CHESS = 'chess-light-dark';     // the second question of chess-board: a plain walk does not reach it
const MATH = 'level-2';               // a math level whose screen has its own bubble
const SUDOKU = 'act:think-sudoku';    // its mistake line must not lie on the board
const MIN_HELP = 250;                // screens with a help button in the whole game (~300): a walk that finds far fewer is broken
const KNOWN = path.join(__dirname, 'bubblewalk-known.json');
const sizeName = ([w, h]) => w + 'x' + h;
const hash = s => [...s].reduce((a, c) => (Math.imul(a, 31) + c.charCodeAt(0)) >>> 0, 7);

// in the page: seeded Math.random (mulberry32), so two runs ask the same questions
function init() {
  window.__noFamily = true; window.__fast = true; window.__moments = false;
  try { localStorage.clear(); } catch (e) {}
  let a = 1;
  Math.random = () => { a = (a + 0x6D2B79F5) >>> 0; let t = a; t = Math.imul(t ^ (t >>> 15), t | 1); t ^= t + Math.imul(t ^ (t >>> 7), t | 61); return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
  let screen = 0;
  window.__seed = n => { a = n >>> 0; screen++; };
  // Draws that would come at their own pace are taken back, so they do not move the question's: the sky, particle and idle loops (always),
  // and a timer left over from an earlier screen (it fires sooner or later depending on the machine's load).
  const aside = (f, mine) => typeof f !== 'function' ? f : function (...x) { const at = a, kept = mine === screen; try { return f.apply(this, x); } finally { if (!kept) a = at; } };
  const raf = window.requestAnimationFrame.bind(window), every = window.setInterval.bind(window), later = window.setTimeout.bind(window);
  window.requestAnimationFrame = f => raf(aside(f));
  window.setInterval = (f, ...x) => every(aside(f), ...x);
  window.setTimeout = (f, ...x) => later(aside(f, screen), ...x);
}

async function newPage(b, [width, height], errs) {
  const phone = width <= 520 || height <= 500;
  const ctx = await b.newContext({ viewport: { width, height }, isMobile: phone, hasTouch: phone });
  await L.fixedClock(ctx);
  await ctx.addInitScript(init);
  const p = await ctx.newPage(); p.on('pageerror', e => errs.push(e.message)); p.on('dialog', d => d.dismiss());
  await p.goto(L.URL); await L.noCoach(p);
  await p.addStyleTag({ content: FONT });
  await p.evaluate(() => {
    window.OREN.save.set.skip = 'all'; window.TAL.S().set.thTest = 1;
    window.__snap = JSON.stringify(window.OREN.save);
    // the "try to read first" line stays, as it opens: the reading aloud that takes it away comes on a timer, sooner or later by the machine's load
    window.TAL.readEl = () => new Promise(() => {});
  });
  return { ctx, p };
}

// every screen starts from the same save and its own seed, and every run walks the same screens in the same order
async function open(p, id) {
  // walk.js's own opener, as code: it runs in the same step as the seed, so nothing draws a random number in between
  const code = id === CHESS ? "window.TAL.ACT['chess-board'].run(()=>{}); window.CHESS.cur.solve()" : W.screenCode(id);
  await p.evaluate(([seed, code]) => {
    const O = window.OREN;
    document.querySelector('#ov').hidden = true; window.__fast = true; O.showMap();
    for (const k of Object.keys(O.save)) delete O.save[k];
    Object.assign(O.save, JSON.parse(window.__snap));
    window.__seed(seed);
    (0, eval)(code);
  }, [hash(id), code]);
  if (id === CHESS) await p.waitForFunction(() => window.__quiz.i === 1, null, { timeout: 5000 });
  // some activities start behind one button; then, only where the screen is taller than its window, 130 ms for its own fit (core.html fitNow, 90-120 ms later)
  return p.evaluate(async () => {
    const sleep = ms => new Promise(r => setTimeout(r, ms));
    const shown = s => [...document.querySelectorAll(s)].filter(e => e.getClientRects().length);
    for (let i = 0; i < 6 && !shown('.helpq').length; i++) {
      await sleep(25);
      const c = shown('#sTal .bigbtn:not([disabled])');
      if (shown('.helpq').length || c.length !== 1 || !document.querySelector('#ov').hidden) break;
      c[0].click();
    }
    const box = document.querySelector('#screens');
    await sleep(box.scrollHeight > box.clientHeight + 1 ? 130 : 20);
    return !!shown('.helpq').length;
  });
}

// in the page: tap help through every step; after each step, what does the shown bubble cover? Returns { faults: [[step, what]], bubbles, steps, unread, err }:
// steps = the help steps that show a bubble, unread = [[step, why]] of a bubble whose text cannot all be read
function tapAndMeasure() {
  const QUESTION = '.prq,.qarea,.qq,.qside,.czq,.shop,.bridge,.pizza,.place,.arscr,.fr';
  const BOARD = '.czb,.mkb,.arrgrid,.tank,.slots,.bubs,svg.clock.set,.pz,.ctray';   // things the kid answers on that are not buttons
  const W = innerWidth, H = innerHeight, faults = new Map(), steps = new Set(), unread = new Map();
  let bubbles = 0;
  const screens = document.querySelector('#screens');
  const shown = e => e.getClientRects().length && getComputedStyle(e).visibility !== 'hidden';
  const inBubble = e => e.closest('.frb,.bubble');
  // what of this rect can be seen: a part scrolled out of its box is not covered by anything
  const clip = (rect, el) => {
    let { left, top, right, bottom } = rect;
    for (let p = el; p && p !== document.body; p = p.parentElement) {
      const s = getComputedStyle(p);
      if (s.overflowX === 'visible' && s.overflowY === 'visible') continue;
      const r = p.getBoundingClientRect();
      left = Math.max(left, r.left); top = Math.max(top, r.top); right = Math.min(right, r.right); bottom = Math.min(bottom, r.bottom);
    }
    return right - left > 1 && bottom - top > 1 ? { left, top, right, bottom } : null;
  };
  const targets = () => {
    const out = [], add = (what, el, r) => { const c = clip(r, el); if (c) out.push([what, c]); };
    const all = (what, sel) => screens.querySelectorAll(sel).forEach(e => { if (shown(e) && !inBubble(e)) add(what, e.parentElement, e.getBoundingClientRect()); });
    all('help', '.helpbtn'); all('skip', '.skipbtn'); all('answer box', '.helpbox,.ans,.cb');
    all('answer', 'button:not(.helpbtn):not(.skipbtn):not(.rdb),[data-s],.key'); all('answer', BOARD);
    const range = document.createRange();
    screens.querySelectorAll(QUESTION).forEach(q => {
      const walk = document.createTreeWalker(q, NodeFilter.SHOW_TEXT);
      for (let t = walk.nextNode(); t; t = walk.nextNode()) {
        const e = t.parentElement;
        if (!t.textContent.trim() || e.closest('button,.helpq,.frb,.bubble,#hint') || !shown(e)) continue;
        range.selectNodeContents(t);
        for (const r of range.getClientRects()) add('question', e, r);
      }
      q.querySelectorAll('.pic').forEach(e => { if (shown(e) && !e.closest('button')) add('question', e.parentElement, e.getBoundingClientRect()); });
    });
    return out;
  };
  // the whole text of the bubble can be read: each line is inside the bubble and inside the window, and nothing in it is cut or has to be scrolled
  const cut = bub => {
    const b = bub.getBoundingClientRect(), range = document.createRange(), walk = document.createTreeWalker(bub, NodeFilter.SHOW_TEXT), friend = bub.matches('.frb');
    for (const e of [bub, ...bub.querySelectorAll('*')]) {
      const s = getComputedStyle(e);
      const r = e.getBoundingClientRect();
      if (e !== bub && !e.parentElement.closest('svg') && r.width && r.height && (r.left < b.left - 2 || r.right > b.right + 2 || r.top < b.top - 4 || r.bottom > b.bottom + 4)) return 'picture or text outside the bubble';
      if (s.overflowY !== 'visible' && e.scrollHeight > e.clientHeight + 1 || s.overflowX !== 'visible' && e.scrollWidth > e.clientWidth + 1) if (!e.closest('svg')) return 'cut';
    }
    for (let t = walk.nextNode(); t; t = walk.nextNode()) {
      const e = t.parentElement;
      if (!t.textContent.trim() || e.closest('svg')) continue;
      if (!shown(e)) return 'hidden text';
      if (parseFloat(getComputedStyle(e).fontSize) < 11) return 'tiny text';
      range.selectNodeContents(t);
      for (const r of range.getClientRects()) {
        if (r.left < b.left - 2 || r.right > b.right + 2 || r.top < b.top - 4 || r.bottom > b.bottom + 4) return 'text outside the bubble';
        if (r.left < -1 || r.right > W + 1 || friend && (r.top < -1 || r.bottom > H + 1)) return 'text outside the window';
      }
    }
    return '';
  };
  const measure = step => {
    document.getAnimations().forEach(a => { try { a.finish(); } catch (e) {} });   // an endless one cannot finish
    const found = [...document.querySelectorAll('.frb,#sPlay #bubble')].filter(shown);
    if (!found.length) return;
    bubbles++; if (found.some(e => e.textContent.trim())) steps.add(step);   // an emptied math bubble (its clue is closed) is no clue
    const t = targets();
    for (const bub of found) {
      const b = bub.getBoundingClientRect(), mark = what => faults.set(step + '|' + what, [step, what]);
      // the friend's bubble lies over the page: it must be inside the window. The math screen's own bubble scrolls with its page: only its sides.
      if (b.left < -1 || b.right > W + 1 || (bub.matches('.frb') && (b.top < -1 || b.bottom > H + 1))) mark('outside window');
      const why = cut(bub); if (why) unread.set(step + '|' + why, [step, why]);
      const v = bub.matches('.frb') ? b : clip(b, bub.parentElement);
      if (v) for (const [what, r] of t) if (Math.min(v.right, r.right) - Math.max(v.left, r.left) > 2 && Math.min(v.bottom, r.bottom) - Math.max(v.top, r.top) > 2) mark(what);
    }
  };
  let taps = 0;
  for (let step = 1; step <= 4; step++) {
    const w = [...document.querySelectorAll('.helpq')].find(e => e.getClientRects().length);
    if (!w) return { faults: [...faults.values()], bubbles, steps: [...steps], unread: [...unread.values()], err: 'help is gone before step ' + step };
    const btn = w.querySelector('.helpbtn');
    if (btn.disabled) break;
    const before = w._help.step;
    window.__fast = false;            // the bubble keeps its real time, so it is still open while it is measured
    try { btn.click(); } finally { window.__fast = true; }
    if (w._help.step === before) return { faults: [...faults.values()], bubbles, steps: [...steps], unread: [...unread.values()], err: 'help tap ' + step + ' did nothing' };
    taps = step;
    const at = screens.scrollTop;
    measure(step);                                       // as the window opens
    if (screens.scrollHeight > screens.clientHeight) {   // else there is nothing to scroll: the three looks are the same one
      screens.scrollTop = 0; measure(step);
      screens.scrollTop = 1e5; measure(step);
      screens.scrollTop = at;
    }
  }
  return { faults: [...faults.values()], bubbles, taps, steps: [...steps], unread: [...unread.values()] };
}

// all the given screens at one size: fault lines "screen|step|size|what"; a screen that cannot be opened or tapped is broken
async function walkSize(p, size, ids) {
  const faults = [], none = [], unread = [], over = [];
  let bubbles = 0, shown = 0, reacted = 0, res;
  const w = await W.walkScreens(ids, async id => {
    res = null;
    if (!await open(p, id)) throw new Error('no help button');
  }, async id => {
    const said = await reactions(p, size, id); over.push(...said.faults); reacted += said.lines;
    res = await p.evaluate(tapAndMeasure);
    bubbles += res.bubbles; shown += res.steps.length;
    for (let step = 1; step <= res.taps; step++) if (!res.steps.includes(step)) none.push([id, step, size].join('|'));
    for (const [step, why] of res.unread) unread.push([id, step, size, why].join('|'));
    for (const [step, what] of res.faults) faults.push([id, step, size, what].join('|'));
    return res.err || true;
  });
  return { faults, bubbles, shown, none, unread, over, reacted, broken: w.broken.map(x => x + ' (at ' + size + ')') };
}

// #6769 the friend's short lines after an answer (two wrong ones, a right one) get no room of their own: on the given keypad levels and the sudoku they cover nothing the kid
// answers with and move nothing, in the game and in the parent's try-out. The screen is open already; any other screen is passed over.
// Returns { lines: how many were measured, faults: ["screen|line|size|what"] }.
async function reactions(p, size, id) {
  if (id !== SUDOKU && !id.startsWith('level-')) return { lines: 0, faults: [] };
  const r = await p.evaluate(sudoku => {
    const F = window.FRIEND, shown = e => e.getClientRects().length;
    const parts = sudoku ? [['answer', '.sdc,.sdp']] : [['answer', '#pad .key'], ['help', '#sPlay .helpbtn'], ['skip', '#sPlay .skipbtn'], ['question', '#qa']];
    if (!sudoku && (document.querySelector('#sPlay').hidden || !document.querySelector('#pad:not([hidden]) .key'))) return { lines: 0, faults: [] };
    const faults = [], all = parts.map(([what, sel]) => [what, [...document.querySelectorAll(sel)].filter(shown)]), rects = () => all.map(([what, l]) => [what, l.map(e => e.getBoundingClientRect())]);
    const still = () => document.getAnimations().forEach(a => { try { a.finish(); } catch (e) {} });   // an endless one cannot finish
    const shut = () => { const old = document.querySelector('.frb'); if (old) old.hidden = true; };
    // the sudoku's second wrong line is its own, longer one
    const says = sudoku ? Object.keys(F.SUDHINT).map(k => ['wrong ' + k, () => { F.reset(); F.onWrong({ m: 'think-sudoku' }); F.onWrong({ m: 'think-sudoku', hint: F.SUDHINT[k] }); }])
      : [['wrong', () => { F.reset(); F.onWrong({}); }], ['wrong again', () => F.onWrong({})], ['right', () => F.onCorrect({})]];
    const tryout = document.body.classList.contains('pplay'), random = Math.random;
    let lines = 0;
    window.__fast = false;            // the line keeps its real time, so it is still open while it is measured
    Math.random = () => 0.5;          // the seeded draws stay for the help steps
    try {
      for (const pplay of [false, true]) {
        document.body.classList.toggle('pplay', pplay); shut(); still();
        const before = rects();
        for (const [name, say] of says) {
          say(); still();
          const bub = [...document.querySelectorAll('.frb')].find(shown), mark = what => faults.push([name + (pplay ? ' in the try-out' : ''), what]);
          if (!bub) continue;   // where the maths pet is on the screen the line is in its bubble, a part of the page
          const b = bub.getBoundingClientRect(); lines++;
          if (b.left < -1 || b.top < -1 || b.right > innerWidth + 1 || b.bottom > innerHeight + 1) mark('outside window');
          rects().forEach(([what, l], k) => {
            if (l.some(r => Math.min(b.right, r.right) - Math.max(b.left, r.left) > 2 && Math.min(b.bottom, r.bottom) - Math.max(b.top, r.top) > 2)) mark(what);
            if (l.some((r, i) => Math.abs(r.top - before[k][1][i].top) > 4 || Math.abs(r.left - before[k][1][i].left) > 4)) mark('moved ' + what);
          });
        }
      }
    } finally { document.body.classList.toggle('pplay', tryout); F.reset(); shut(); Math.random = random; window.__fast = true; }
    return { lines, faults };
  }, id === SUDOKU);
  return { lines: r.lines, faults: r.faults.map(([line, what]) => [id, line, size, what].join('|')) };
}

// which of the screens have a help button (open(id) says true). The others are not measured, so the log names them.
async function helpScreens(ids, open, log) {
  const have = [], none = [];
  const w = await W.walkScreens(ids, async id => { ((await open(id)) ? have : none).push(id); }, async () => true);
  log('screens with no help button (not measured): ' + (none.join(', ') || 'none'));
  return { have, broken: w.broken };
}

// bubblewalk-known.json, one line per screen: { screen: { "help-steps what-is-covered": "size size ..." } }, e.g. "3,4 answer box".
// In memory a fault is one line "screen|step|size|what".
const readKnown = (file = KNOWN) => !fs.existsSync(file) ? [] : Object.entries(JSON.parse(fs.readFileSync(file, 'utf8'))).flatMap(([screen, rows]) =>
  Object.entries(rows).flatMap(([row, sizes]) => { const [steps, ...what] = row.split(' ');
    return steps.split(',').flatMap(step => sizes.split(' ').map(size => [screen, step, size, what.join(' ')].join('|'))); }));
function writeKnown(faults, file = KNOWN) {
  const out = {}, order = SIZES.map(sizeName), at = f => order.indexOf(f.split('|')[2]);
  for (const f of [...faults].sort((a, b) => at(a) - at(b))) {
    const [screen, step, size, what] = f.split('|'), rows = out[screen] = out[screen] || {}, row = step + '|' + what;
    (rows[row] = rows[row] || []).push(size);
  }
  const lines = Object.keys(out).sort().map(screen => {
    const same = {};   // steps that cover the same thing at the same sizes share one entry
    for (const row of Object.keys(out[screen]).sort()) { const [step, what] = row.split('|'), k = what + '|' + out[screen][row].join(' '); (same[k] = same[k] || []).push(step); }
    return JSON.stringify(screen) + ': ' + JSON.stringify(Object.fromEntries(Object.entries(same).map(([k, steps]) => { const [what, sizes] = k.split('|'); return [steps.join(',') + ' ' + what, sizes]; })));
  });
  fs.writeFileSync(file, '{\n' + lines.join(',\n') + '\n}\n');
}
// BUBBLEWALK_UPDATE: the walked screens' lines are rewritten, but never after a run with a broken screen: its faults were not measured and would be dropped
function updateKnown(walked, got, broken, file = KNOWN) {
  if (broken.length) return false;
  writeKnown(readKnown(file).filter(f => !walked.includes(f.split('|')[0])).concat(got), file);
  return true;
}
// the known faults of the screens this part walks, and the listed screens among them with no help button: their faults stay, and they fail the suite
function knownOf(list, walked, have) {
  const known = list.filter(f => walked.includes(f.split('|')[0]));
  return { known, noHelp: [...new Set(known.map(f => f.split('|')[0]))].filter(id => !have.includes(id)) };
}
// Steps 1-3 show a clue at every size. The answer (step 4 of most math levels, step 3 of chess-moves) closes it: then at every size, never at some only.
// The math levels in KEEPS (with this file's seeds) show their clue at step 4 too. Returns what is missing; keeps = their screen names ("level-65").
const KEEPS = ['add-13-1', 'add-14-2', 'add-15-1', 'add-15-2', 'len-1-1', 'len-1-2', 'len-2-1', 'len-2-2', 'num-eo-1', 'num-eo-2', 'pict-1-1', 'pict-1-2', 'pict-2-1', 'pict-2-2',
  'shp-1-1', 'shp-1-2', 'shp-2-1', 'shp-2-2', 'sub-12-1', 'sub-14-1', 'sub-14-2', 'time-add-1', 'time-add-2', 'time-frac-1', 'time-h2-2', 'word-3-2', 'word-c1-1', 'word-c2-1'];
function lostBubbles(none, sizes, keeps) {
  const closes = f => { const [id, step] = f.split('|'); return step === '4' && id.startsWith('level-') && !keeps.includes(id) || step === '3' && id === 'act:chess-moves'; };
  return none.filter(f => { const at = f.split('|').slice(0, 2).join('|') + '|'; return !(closes(f) && none.filter(x => x.startsWith(at)).length === sizes); });
}
const sayFault = f => { const [id, step, size, what] = f.split('|'); return id + ', help step ' + step + ', ' + size + ': covers ' + what; };

(async () => {
  const part = +process.argv[2] || 1, res = [], errs = [];
  const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (c || !i ? '' : ' — ' + i));
  const b = await chromium.launch();
  const base = await newPage(b, [1366, 768], errs);
  const ids = await W.gameScreens(base.p);
  const keeps = await base.p.evaluate(list => list.map(id => 'level-' + window.OREN.ALLLV.findIndex(l => l.id === id)), KEEPS);
  const mine = ids.filter((id, i) => i % PARTS === part - 1);
  const found = await helpScreens(mine, id => open(base.p, id), line => console.log('part ' + part + ', ' + line));
  const have = found.have;
  ok('every screen of this part opens', !found.broken.length, found.broken.join(', '));
  ok('this part finds its share of the help screens', have.length >= MIN_HELP / PARTS, have.length + ' of at least ' + MIN_HELP / PARTS);
  if (part === 1) {
    have.push(CHESS);
    const sample = ['act:read-first', 'act:think-pat', 'level-1', CHESS];
    const asked = async () => { const c = await newPage(b, [1366, 768], errs), out = [];
      for (const id of sample) { await open(c.p, id); out.push(await c.p.evaluate(() => [...document.querySelectorAll('#screens .qq,#screens .chs,#screens .qarea')].filter(e => e.getClientRects().length).map(e => e.textContent).join('/'))); }
      await c.ctx.close(); return out; };
    const one = await asked(), two = await asked();
    ok('seeded: two runs ask the same questions', one.every(Boolean) && JSON.stringify(one) === JSON.stringify(two), JSON.stringify([one, two]));
    // the test catches a fault: a bubble pushed over the whole window by CSS added here is listed with its screen and size
    await base.p.setViewportSize({ width: 390, height: 844 });
    await base.p.addStyleTag({ content: '.frb:not([hidden]){position:fixed!important;inset:-5px!important;max-width:none!important;width:auto!important;margin:0!important}' });
    const bad = await walkSize(base.p, '390x844', [CHESS, 'no-such-screen']);
    ok('a bubble pushed over an answer is listed with its screen, step and size', bad.faults.includes([CHESS, 1, '390x844', 'answer'].join('|')), bad.faults.join(' ; '));
    ok('... and so are the question, help, skip and a bubble that leaves the window', ['question', 'help', 'skip', 'outside window'].every(what => bad.faults.includes([CHESS, 1, '390x844', what].join('|'))), bad.faults.join(' ; '));
    ok('a screen that cannot be opened counts as broken', bad.broken.length === 1 && /^no-such-screen/.test(bad.broken[0]), bad.broken.join(', '));
    // the math screen draws its own bubble, not the friend's: the same push, on a math level, with the friend's out of sight
    await base.p.addStyleTag({ content: '.frb{visibility:hidden!important} #sPlay #bubble{position:fixed!important;inset:-5px!important;max-width:none!important;width:auto!important;margin:0!important}' });
    const math = await walkSize(base.p, '390x844', [MATH]);
    ok('the math screen\'s own bubble is measured: answers and the window', ['answer', 'outside window'].every(what => math.faults.some(f => f.startsWith(MATH + '|') && f.endsWith('|' + what))), math.faults.join(' ; '));
    ok('a covered answer box is listed', bad.faults.concat(math.faults).some(f => f.endsWith('|answer box')), bad.faults.concat(math.faults).join(' ; '));
    // #6769 a bubble that is taken away, or whose text is cut, to make room is caught too
    const gone1 = await newPage(b, [390, 844], errs);
    await gone1.p.addStyleTag({ content: '.frb:not([hidden]){max-height:20px!important;overflow:hidden!important}' });
    const cutOff = await walkSize(gone1.p, '390x844', [CHESS]);
    ok('a bubble whose text is cut is listed', cutOff.unread.includes([CHESS, 1, '390x844', 'cut'].join('|')) && !cutOff.none.length, JSON.stringify(cutOff));
    await gone1.p.addStyleTag({ content: '.frb{display:none!important}' });
    const away = await walkSize(gone1.p, '390x844', [CHESS]);
    ok('a help step with no bubble is listed', [1, 2, 3].every(step => away.none.includes([CHESS, step, '390x844'].join('|'))) && !away.shown, JSON.stringify(away));
    ok('... only a math level may close its clue at step 4, at every size, and not one that keeps it',
      lostBubbles(['level-1|4|a', 'level-1|4|b', 'level-2|4|a', 'level-3|3|a', 'level-4|4|a', 'level-4|4|b', 'act:x|4|a', 'act:x|4|b'], 2, ['level-4']).join() === 'level-2|4|a,level-3|3|a,level-4|4|a,level-4|4|b,act:x|4|a,act:x|4|b');
    ok('every math level that keeps its clue is a level of the game', keeps.length === KEEPS.length && !keeps.includes('level--1'), keeps.join());
    // the reaction check catches a line on the keys: the friend's bubble put there by CSS added here
    const onKeys = await newPage(b, [390, 844], errs);
    await onKeys.p.addStyleTag({ content: '.frb:not(.clue):not([hidden]){position:fixed!important;inset:0!important;max-width:none!important;width:auto!important;margin:0!important}' });
    const hitKeys = [];
    for (const id of have.filter(id => id.startsWith('level-')).slice(0, 12).concat(SUDOKU)) { await open(onKeys.p, id); hitKeys.push(...(await reactions(onKeys.p, '390x844', id)).faults); }
    ok('a reaction line over the keypad keys or the sudoku is listed', ['level-', SUDOKU].every(id => hitKeys.some(f => f.startsWith(id) && f.endsWith('|answer'))), hitKeys.slice(0, 20).join(' ; '));
    await onKeys.ctx.close();
    await gone1.ctx.close();
    // the settable clock, the pizza and the coin tray are answers too: a made page where the bubble lies over only that one
    const made1 = await newPage(b, [390, 844], errs);
    for (const [name, html] of [['settable clock', '<svg class="clock set"'], ['pizza', '<svg class="pz"'], ['coin tray', '<div class="ctray"']]) {
      const got = await made1.p.evaluate(([html, fn]) => {
        const at = 'position:fixed;left:40px;width:200px;height:200px';
        document.querySelector('#ov').hidden = true;
        document.querySelector('#screens').innerHTML = `<div class="helpq" style="position:fixed;left:40px;top:500px"><button class="helpbtn">?</button></div>${html} style="${at};top:100px;display:block">${html.startsWith('<svg') ? '</svg>' : '</div>'}<div class="frb" style="${at};top:100px"></div>`;
        const help = document.querySelector('.helpq'); help._help = { step: 0 };
        help.firstChild.onclick = () => { help._help.step++; help.firstChild.disabled = true; };
        return (0, eval)('(' + fn + ')')().faults;
      }, [html, String(tapAndMeasure)]);
      ok('a bubble over the ' + name + ' is listed', got.some(([, what]) => what === 'answer'), JSON.stringify(got));
    }
    await made1.ctx.close();
    // a screen with no help button is not measured: the log names it
    const said = [], sorted = await helpScreens(['yes', 'no', 'gone'], async id => { if (id === 'gone') throw new Error('gone'); return id === 'yes'; }, line => said.push(line));
    ok('screens with no help button are named in the log', sorted.have.join() === 'yes' && sorted.broken.length === 1 && said.length === 1 && /: no$/.test(said[0]), JSON.stringify([sorted, said]));
    // the known list is not rewritten after a run with a broken screen: its faults were not measured
    const file = path.join(L.TMP, 'bubblewalk-known-self.json'), was = ['with|1|390x844|answer'];
    writeKnown(was, file);
    const refused = !updateKnown(['with'], [], ['with (at 390x844)'], file), kept = readKnown(file).join() === was.join();
    ok('BUBBLEWALK_UPDATE writes nothing when a screen was broken', refused && kept, JSON.stringify([refused, readKnown(file)]));
    ok('... and rewrites the walked screens\' lines when none was', updateKnown(['with'], [], [], file) && !readKnown(file).length, JSON.stringify(readKnown(file)));
    const all = ids.concat(CHESS), sizes = SIZES.map(sizeName);
    const stale = readKnown().filter(f => !all.includes(f.split('|')[0]) || !sizes.includes(f.split('|')[2]));
    ok('every known fault names a real screen and a size of the table', !stale.length, stale.join(', '));
    const made = ['with|1|390x844|answer', 'without|1|390x844|help', 'other-part|1|390x844|skip'], lost = knownOf(made, ['with', 'without'], ['with']);
    ok('a listed screen with no help button is named and keeps its known faults', lost.noHelp.join() === 'without' && lost.known.join() === made.slice(0, 2).join(), JSON.stringify(lost));
  }
  await base.ctx.close();

  const faults = [], broken = [], none = [], unread = [], over = [], queue = SIZES.slice();
  let bubbles = 0, shown = 0, reacted = 0;
  await Promise.all(Array.from({ length: JOBS }, async () => {
    for (let size = queue.shift(); size; size = queue.shift()) {
      const { ctx, p } = await newPage(b, size, errs);
      const r = await walkSize(p, sizeName(size), have);
      faults.push(...r.faults); broken.push(...r.broken); none.push(...r.none); unread.push(...r.unread); bubbles += r.bubbles; shown += r.shown;
      over.push(...r.over); reacted += r.reacted;
      if (part === 1) { await open(p, SUDOKU); const said = await reactions(p, sizeName(size), SUDOKU); over.push(...said.faults); reacted += said.lines; }   // it has no help button, so the walk passes it over
      await ctx.close();
    }
  }));
  const listed = knownOf(readKnown(), part === 1 ? mine.concat(CHESS) : mine, have), known = new Set(listed.known);
  ok('every screen on the known list still has a help button', !listed.noHelp.length, listed.noHelp.join(', '));
  const got = new Set(faults);
  const fresh = [...got].filter(f => !known.has(f)).sort(), gone = [...known].filter(f => !got.has(f)).sort();
  ok('bubbles were measured', bubbles > have.length, bubbles + ' measurements over ' + have.length + ' screens');
  ok('every help screen opens and takes every help tap, at every size', !broken.length, broken.length + ' broken: ' + broken.slice(0, 40).join(', '));
  ok('no help bubble covers anything, apart from the known faults', !fresh.length, fresh.length + ' new: ' + fresh.map(sayFault).join(' ; '));
  ok('#6769 the friend\'s lines after a wrong and a right answer cover no key, help, skip or question of a keypad level, no square or choice of the sudoku, and move none of them, also in the parent\'s try-out',
    reacted > 0 && !over.length, over.length + ' of ' + reacted + ' lines: ' + over.slice(0, 40).join(' ; '));
  const lost = lostBubbles(none, SIZES.length, keeps);
  ok('#6769 every help step shows its bubble, at every size', !lost.length, lost.length + ' missing: ' + lost.slice(0, 40).join(' ; '));
  ok('#6769 the whole text of every bubble can be read: not cut, no scrolling, inside the window', !unread.length, unread.length + ' unreadable: ' + unread.slice(0, 40).join(' ; '));
  ok('every known fault still happens (a fixed one is taken off bubblewalk-known.json)', !gone.length, gone.length + ' gone: ' + gone.map(sayFault).join(' ; '));
  // after layout fixes: BUBBLEWALK_UPDATE=1, one part at a time, rewrites the list's lines for the screens of that part
  if (process.env.BUBBLEWALK_UPDATE) ok('the known list is rewritten', updateKnown(have, [...got], found.broken.concat(broken)), 'not written: a screen was broken in this run');
  ok('no page errors', !errs.length, [...new Set(errs)].slice(0, 3).join(' | '));
  console.log('screens with help in part ' + part + ': ' + have.length + ', sizes: ' + SIZES.length + ', bubbles shown (screen x help step x size): ' + shown);
  await b.close();
  L.finish('bubblewalk-' + part, res);
})();
