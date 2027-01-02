// #2464 chess help teaches before it solves: every chess lesson with a help button has a 3-step ladder
// (1 what to look at, 2 the idea, 3 the exact move, last and once). Rule 745: ONE test walks all chess lessons (walk.js)
// and fails with the list of lessons that jump straight to the answer (a first tap that shows it, a miss that skips a step, a repeat).
// Usage: node tests/chess7.test.js [desktop|phone]
const { chromium } = require('playwright');
const L = require('./lib.js');
const W = require('./walk.js');
const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
// Hold only the lesson's question timer so every click lands during the reveal.
async function revealedAnswers(p, { focused = false, auto = false, taps = 1 } = {}) {
  return p.evaluate(({ focused, auto, taps }) => {
    const { OREN: O, TAL: T, CHESS: C, __quiz: q } = window;
    if (!q?.wrap.isConnected || !q.wrap.matches('#sTal .cz')) return { checked: 0, broken: [] };
    const wrap = q.wrap, jobs = [], wrong = [], delays = [], questions = [], broken = [];
    const { stay } = T, { pop } = O.sfx, { track } = O;
    let sounds = 0, checked = 0;
    const startGems = O.save.gems;
    T.stay = (el, fn, ms) => {
      if (el === wrap && (ms === O.D(2200) || ms === O.D(1400))) {
        jobs.push(fn);
        delays.push(ms);
      } else return stay(el, fn, ms);
    };
    O.sfx.pop = n => { if (n === 1) sounds++; return pop(n); };
    O.track = (k, d) => { if (k === 'cwrong') wrong.push([d.q, d.n]); return track(k, d); };
    try {
      while (wrap.isConnected && C.cur) {
        const i = q.i, help = wrap.querySelector('.helpbtn');
        const color = !!wrap.querySelector('.czb.clr');
        const label = color ? 'light/dark' : 'question ' + (i + 1);
        questions.push(i);
        const solvedRow = focused && i === 0;
        if (!help || solvedRow) C.solve();
        else if (auto && color) {
          wrap.querySelectorAll('.chs .chb')[1 - q.ans].click();
        } else if (auto && i === 5) {
          const kingFile = Number(wrap.querySelector('.cq.sel').dataset.s) % 8;
          const miss = [...wrap.querySelectorAll('.cq')].find(sq => Number(sq.dataset.s) % 8 !== kingFile);
          for (let tries = 0; tries < 8 && !jobs.length; tries++) miss.click();
        } else {
          help.click(); help.click(); help.click();
        }

        const revealed = help && !solvedRow && jobs.length > 0;
        if (focused && !jobs.length) broken.push(label + ' did not schedule an advance');
        // Some lessons reveal a move for the child to play themselves.
        // #6768 where the question stays open, a tap on the shown square must do something
        const open = !jobs.length && help && wrap.querySelector('.cq.good');
        if (open) {
          const before = wrap.innerHTML;
          open.click();
          if (!jobs.length && wrap.innerHTML === before) broken.push(label + ' ignores a tap on the shown square');
        }
        if (!jobs.length && help) C.solve();
        if (!jobs.length) break;
        if (revealed) {
          const shown = [...wrap.querySelectorAll('.chb.show, .cq.good')];
          if (!shown.length) broken.push(label + ' has no marked answer');
          shown.forEach(target => {
            checked++;
            for (let j = 0; j < taps; j++) {
              const before = sounds, animations = target.getAnimations();
              // the question is still being read: the row is resting (#408; suites switch that hold off, so on for this tap)
              const listen = window.__listen;
              window.__listen = true;
              target.closest('.chs')?.classList.add('lsn');
              target.click();
              window.__listen = listen;
              if (sounds !== before + 1 || !target.getAnimations().some(a => !animations.includes(a))) {
                broken.push(label + ' did not acknowledge a shown answer');
                break;
              }
            }
          });
          const other = wrap.querySelector(shown[0]?.matches('button') ? '.chb:not(.show)' : '.cq:not(.good)');
          const before = sounds;
          other?.click();
          if (sounds !== before) broken.push(label + ' acknowledged an unmarked answer');
        }
        if (jobs.length !== 1 || q.i !== i) {
          broken.push(label + ' changed the advance');
          break;
        }
        jobs.shift()();
        if (q.i !== i + 1) {
          broken.push(label + ' skipped a question');
          break;
        }
      }
      return { checked, broken: [...new Set(broken)], delays, questions, wrong,
        gems: O.save.gems - startGems, stars: T.S().tl['chess-board']?.s };
    } finally {
      T.stay = stay;
      O.sfx.pop = pop;
      O.track = track;
    }
  }, { focused, auto, taps });
}

async function checkRevealedAnswers(p, ids, open) {
  await p.evaluate(() => window.CHESS.unlockAll()); // includes the daily puzzle
  let checked = 0;
  const walk = await W.walkScreens(ids, open, async () => {
    const r = await revealedAnswers(p);
    checked += r.checked;
    return r.broken.join(', ') || true;
  });
  res.push(W.walkLine('#6692 shown chess answers acknowledge a tap', walk));
  ok('the reveal walk reached chess answers', checked >= 10, 'answers checked ' + checked);

  const revealDelay = await p.evaluate(() => window.OREN.D(2200));
  for (const parent of [false, true]) {
    if (parent) {
      await p.evaluate(() => window.TAL.parentPanel('try'));
      await p.locator('#sPar .bigbtn', { hasText: 'לשחק כהורה' }).click();
    }
    const mode = parent ? 'parent try-out' : 'kid lesson';
    ok(mode + ' uses the expected save', await p.evaluate(() => window.OREN.isParentPlay) === parent);
    for (const auto of [false, true]) {
      const via = auto ? 'with automatic reveals' : 'after three help taps';
      const runs = [];
      for (const taps of [0, 1, 3]) {
        // Gems are paid once a day (#3190): every run starts as the first finish, so the runs can be compared.
        await p.evaluate(() => { const s = window.TAL.S(); delete s.tl['chess-board']; s.bd.ids = s.bd.ids.filter(x => x !== 'chess-board'); });
        await open('chess-board');
        runs.push(await revealedAnswers(p, { focused: true, auto, taps }));
      }
      const baseline = runs[0];
      ok(mode + ' acknowledges answers including light/dark ' + via,
        runs.every(r => r.checked > 0 && !r.broken.length), runs.flatMap(r => r.broken || []).join(', '));
      const outcome = ({ delays, questions, wrong, gems, stars }) => JSON.stringify({ delays, questions, wrong, gems, stars });
      ok(mode + ' keeps the question timing, gems, stars and wrong-answer record ' + via,
        baseline.questions?.join() === '0,1,2,3,4,5' && baseline.delays[1] === revealDelay && Number.isInteger(baseline.stars) && baseline.gems > 0 &&
        baseline.wrong.some(([q, n]) => q === 1 && n === 2) && runs.every(r => outcome(r) === outcome(baseline)),
        runs.map(outcome).join(' | '));
    }
  }
}

// #6740 help on a chess board question: after every help step the whole board and the help text are on screen, below the top bar, and
// the shown green square takes a tap. The whole board is checked, so no random position is needed to put the answer in the upper rows.
async function boardInView(p, auto, id) {
  return p.evaluate(async ({ auto, id }) => {
    const { OREN: O, TAL: T, CHESS: C, __quiz: q } = window;
    const out = { checked: 0, lines: 0, broken: [] };
    if (!q?.wrap.isConnected || !q.wrap.matches('#sTal .cz')) return out;
    const wrap = q.wrap, jobs = [], { stay } = T, sc = document.getElementById('screens');
    T.stay = (el, fn, ms) => (el === wrap && (ms === O.D(2200) || ms === O.D(1400)) ? jobs.push(fn) : stay(el, fn, ms));
    const frame = () => new Promise(r => requestAnimationFrame(r));
    const boards = () => [...wrap.querySelectorAll('.czb:not(.mini)')];
    const look = (label, line) => {   // line: a look at the message line after help, where the help text may be gone
      out.checked++;
      const pb = document.querySelector('.pbar2');   // the parent's try-out bar covers the bottom of the screen
      const s = sc.getBoundingClientRect(), low = Math.min(s.bottom, innerHeight, pb && !pb.hidden && pb.offsetHeight ? pb.getBoundingClientRect().top : Infinity);
      const inside = r => r.top >= s.top - 1 && r.bottom <= low + 1 && r.left >= -1 && r.right <= innerWidth + 1;
      const bad = why => out.broken.push(label + ' ' + why);
      const rs = boards().map(b => b.getBoundingClientRect());
      if (!rs.every(inside)) bad('board off screen (' + rs.map(r => Math.round(r.top) + '..' + Math.round(r.bottom)).join() + ' of ' + Math.round(s.top) + '..' + Math.round(low) + ')');
      if (rs.some(r => r.width < 180)) bad('board too small');
      const box = wrap.querySelector('.helpbox'), bub = document.querySelector('.frb');
      [box, bub].forEach(e => e?.getAnimations().forEach(a => a.finish()));   // measure where they land, not mid-appearance
      if (box && !box.hidden) {
        const t = box.getBoundingClientRect(), b = bub && !bub.hidden && bub.getBoundingClientRect();
        if (!inside(t)) bad('help text off screen');
        if (b && b.left < t.right - 2 && b.right > t.left + 2 && b.top < t.bottom - 2 && b.bottom > t.top + 2) bad('help bubble over the help text');
        if (id === 'chess-moves' && innerWidth <= 520 && bub && !bub.hidden) {
          const f = bub.getBoundingClientRect();
          for (const [el, name] of [[box, 'help text'], [wrap.querySelector('.skipbtn'), 'Skip']]) {
            if (!el?.getClientRects().length) continue;
            const r = el.getBoundingClientRect();
            if (f.left < r.right && f.right > r.left && f.top < r.bottom && f.bottom > r.top) {
              bad('previous hint covers ' + name);
            }
          }
        }
      }
      else if (line) { /* nothing more to measure */ }
      else if (!bub || bub.hidden || !bub.textContent.trim()) bad('no help text');
      else { const f = bub.getBoundingClientRect();
        if (f.top < -1 || f.bottom > innerHeight + 1) bad('help bubble off screen');
        if (rs.some(r => f.left < r.right - 2 && f.right > r.left + 2 && f.top < r.bottom - 4 && f.bottom > r.top + 4)) bad('help bubble over the board'); }
      wrap.querySelectorAll('.czb:not(.mini) .cq.good').forEach(sq => { const r = sq.getBoundingClientRect();
        if (document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2)?.closest('.cq') !== sq) bad('a tap on the green square misses it'); });
      // #6863 the message line (success, wrong move, shown answer) is on screen too, also while it is still empty
      const m = wrap.querySelector('.czmsg');
      if (m) { const r = m.getBoundingClientRect();
        if (!inside(r)) bad('message line off screen (' + Math.round(r.top) + '..' + Math.round(r.bottom) + ' of ' + Math.round(s.top) + '..' + Math.round(low) + ')');
        else if (m.textContent.trim()) { out.lines++;
          if (document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2)?.closest('.czmsg') !== m) bad('message line covered'); } }
    };
    try {
      while (wrap.isConnected && C.cur) {
        const i = q.i, hb = wrap.querySelector('.helpq')?._help;
        if (hb && boards().length) {
          sc.scrollTop = sc.scrollHeight;   // the kid scrolled down to what is under the board
          for (let k = 0; k < 8 && hb.step < 3 && !jobs.length; k++) {
            const before = hb.step;
            if (!auto) { hb.btn.scrollIntoView({ block: 'nearest' }); hb.btn.click(); }
            else if (hb.wrong) hb.wrong();
            else wrap.querySelectorAll('.chs .chb')[[...wrap.querySelectorAll('.chs .chb')].findIndex((b, n) => n !== q.ans && !b.disabled)]?.click();
            await frame();
            if (hb.step > before) look('q' + (i + 1) + ' step ' + hb.step);
          }
          // #6863 after help: a wrong move (on its own: more of them until the answer is shown), then the right move
          if (hb.step && wrap.querySelector('.czmsg')) {
            for (let k = 0; k < (auto ? 6 : 1) && !jobs.length && hb.wrong; k++) { hb.wrong(); await frame(); look('q' + (i + 1) + ' wrong move', true); }
            if (!jobs.length) { C.solve(); await frame(); }
            if (jobs.length) look('q' + (i + 1) + ' answered', true);
          }
        }
        if (!jobs.length) C.solve();
        if (!jobs.length) break;
        jobs.shift()();
        if (q.i !== i + 1) break;
      }
      return out;
    } finally { T.stay = stay; }
  }, { auto, id });
}

async function checkBoardInView(p, ids, open, mode) {
  await p.evaluate(() => window.CHESS.unlockAll());
  for (const auto of [false, true]) {
    let checked = 0, lines = 0;
    const walk = await W.walkScreens(ids, open, async id => {
      const r = await boardInView(p, auto, id);
      checked += r.checked; lines += r.lines;
      return r.broken.slice(0, 3).join(', ') || true;
    });
    const via = auto ? 'help opening by itself' : 'after each help tap';
    res.push(W.walkLine('#6740 #6863 ' + mode + ', ' + via + ': the whole board, the help text, the green square and the message line are on screen', walk));
    ok(mode + ' ' + via + ' reached board questions', checked >= 30, 'steps checked ' + checked);
    ok(mode + ' ' + via + ' saw message lines with text', lines >= 20, 'lines checked ' + lines);
  }
}

// the reported steps, with real clicks: save the king, three help taps, tap the green square
async function reportedRepro(p, open) {
  await open('chess-check');
  for (let k = 0; k < 2; k++) { await p.evaluate(() => window.CHESS.cur.solve()); await p.waitForFunction(k => window.__quiz.i === k + 1, k); }
  await p.evaluate(() => { const { TAL: T, OREN: O } = window, s = T.stay, w = window.__quiz.wrap; window.__stay = s;
    T.stay = (el, fn, ms) => (el === w && ms === O.D(2200) ? 0 : s(el, fn, ms)); });
  for (let k = 0; k < 3; k++) { await p.click('#sTal .helpbtn'); await L.sleep(60); }
  const at = await p.evaluate(() => { const sq = document.querySelector('#sTal .cq.good'), r = sq.getBoundingClientRect();
    window.__hit = null; document.addEventListener('click', e => { window.__hit = e.target.closest('.cq') === sq; }, { capture: true, once: true });
    return { x: r.left + r.width / 2, y: r.top + r.height / 2, top: r.top, board: sq.closest('.czb').getBoundingClientRect().top, bar: document.getElementById('screens').getBoundingClientRect().top }; });
  if (at.y > 0) await p.mouse.click(at.x, at.y);
  // the board's top too: the answer square is random, and it may be in any row
  ok('#6740 repro: after the third help tap the green square (and every row above it) is below the top bar and a tap reaches it',
    at.top >= at.bar && at.board >= at.bar && await p.evaluate(() => window.__hit) === true,
    'square top ' + Math.round(at.top) + ', board top ' + Math.round(at.board) + ', bar ends ' + Math.round(at.bar));
  await p.evaluate(() => { window.TAL.stay = window.__stay; });
}

// #6863 the reported steps, with real clicks: chess-rescue, three help taps, the marked piece, then the green square
async function messageRepro(p, open) {
  await open('chess-rescue');
  await p.evaluate(() => { const { TAL: T, OREN: O } = window, s = T.stay, w = window.__quiz.wrap; window.__stay = s;
    T.stay = (el, fn, ms) => (el === w && ms === O.D(1400) ? 0 : s(el, fn, ms)); });
  for (let k = 0; k < 3; k++) { await p.click('#sTal .helpbtn'); await L.sleep(60); }
  await p.click('#sTal .cq.sel');
  await p.click('#sTal .cq.good');
  const at = await p.evaluate(() => { const m = document.querySelector('#sTal .czmsg'), r = m.getBoundingClientRect();
    return { text: m.textContent, right: m.textContent === window.CHESS.RESCUE_TXT.right, top: r.top, bar: document.getElementById('screens').getBoundingClientRect().top,
      seen: document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2)?.closest('.czmsg') === m }; });
  ok('#6863 repro: after three help taps and the right move the success line is below the top bar, not covered',
    at.right && at.top >= at.bar && at.seen, 'line top ' + Math.round(at.top) + ', bar ends ' + Math.round(at.bar) + ', seen ' + at.seen + ', right line ' + at.right);
  await p.evaluate(() => { window.TAL.stay = window.__stay; });
}

// #6863 a phone held sideways: the first two help taps must not collapse the board
async function sidewaysBoard(p, ids, open) {
  const was = p.viewportSize();
  for (const [width, height] of [[844, 390], [667, 375], [740, 360]]) {
    await p.setViewportSize({ width, height });
    let checked = 0;
    const walk = await W.walkScreens(ids, open, async () => {
      const r = await p.evaluate(async () => {
        const h = document.querySelector('#sTal .helpq')?._help;
        const sizes = () => [...document.querySelectorAll('#sTal .czb:not(.mini)')].map(b => b.offsetWidth);
        const before = sizes(), out = { checked: 0, bad: '' };
        if (!h || !before.length) return out;
        for (const tap of [1, 2]) {
          h.tap(); await new Promise(r => requestAnimationFrame(r)); out.checked++;
          sizes().forEach((w, i) => { if (w < Math.min(before[i], 180)) out.bad = 'help tap ' + tap + ' shrinks the board from ' + before[i] + 'px to ' + w + 'px'; });
        }
        return out;
      });
      checked += r.checked;
      return r.bad || true;
    });
    res.push(W.walkLine('#6863 sideways ' + width + 'x' + height + ': two help taps keep the board big', walk));
    ok('sideways ' + width + 'x' + height + ' reached board questions', checked >= 10, 'taps checked ' + checked);
  }
  await p.setViewportSize(was);
}

(async () => {
  const br =await chromium.launch(); const ctx = await br.newContext(L.VIEWPORT);
  await ctx.addInitScript(() => { try { localStorage.clear(); } catch (e) {} window.__fast = true; window.__noFamily = true; });
  const p = await ctx.newPage(); const errs = []; p.on('pageerror', e => errs.push(e.message));
  await p.goto(L.URL); await L.noCoach(p);
  // record every spoken line and every event (ids only)
  await p.evaluate(() => { window.__said = []; window.__evs = []; const O = window.OREN, s0 = O.say, t0 = O.track;
    O.say = function (t) { window.__said.push(String(t)); return s0 && s0.apply(this, arguments); }; O.track = function (k, d) { if (k === 'chint') window.__evs.push(d); return t0 && t0.apply(this, arguments); }; });
  const ids = (await p.evaluate(() => Object.keys(window.TAL.ACT))).filter(x => /^chess-/.test(x));
  const open = async id => { await p.evaluate(id => { document.querySelector('#ov').hidden = true; window.TAL.ACT[id].run(() => {}); }, id); await L.sleep(60);
    for (let k = 0; k < 8; k++) { if (await p.evaluate(() => !!document.querySelector('#sTal .helpq'))) return;
      const c = await p.evaluate(() => { const vis = x => x.offsetParent && !x.disabled && !x.closest('.helpq'), one = [...document.querySelectorAll('#sTal .chs .chb')].filter(vis);
        const b = [...document.querySelectorAll('#sTal .bigbtn')].find(vis) || (one.length === 1 ? one[0] : null); if (b) { b.click(); return true; } return false; });
      if (!c) return; await L.sleep(80); } };
  let walked = 0;
  const w = await W.walkScreens(ids, async id => { await open(id); }, async id => {
    const has = await p.evaluate(() => !!document.querySelector('#sTal .helpq'));
    if (!has) return true;   // a lesson with no question and help button (a story, a game) has no ladder
    walked++;
    const r = await p.evaluate(async () => { const h = document.querySelector('#sTal .helpq')._help, out = { steps: [], said: 0, bad: [] };
      window.__said.length = 0; window.__evs.length = 0;
      const lit = () => !!document.querySelector('#sTal .chb.show, #sTal .cq.good, #sTal .hq-a');
      const tap = () => { h.tap(); out.steps.push(h.step); out.lit = (out.lit || []).concat(lit()); };
      tap(); tap(); tap(); tap(); tap();                         // five taps: only three steps exist
      out.noBoard = !document.querySelector('#sTal .czb'); out.look1 = (window.__said[0] || '');
      out.said = window.__said.length; out.dup = window.__said.length !== new Set(window.__said).size;
      out.ev = window.__evs.map(e => e.hk + e.n).join(','); out.evKeys = window.__evs.every(e => Object.keys(e).every(k => /^(hk|n|sec|po|md|ls)$/.test(k)));
      return out; });
    if (r.steps.join() !== '1,2,3,3,3') return 'help has ' + r.steps.join('/') + ' taps instead of 3 steps';
    if (r.lit[0] || r.lit[1]) return 'step 1 or 2 already shows the answer';
    if (!r.lit[2]) return 'step 3 does not show the move';
    if (r.dup || r.said > 3) return 'a step is spoken more than once (' + r.said + ' lines)';
    if (r.look1 && r.noBoard && /לוּחַ|הַלּוּחַ/.test(r.look1)) return 'step 1 talks about a board on a screen with no board';
    if (r.ev !== 'l1,i2,a3') return 'help steps recorded as ' + r.ev;
    if (!r.evKeys) return 'a help record holds more than ids';
    return true; });
  res.push(W.walkLine('#2464 every chess lesson: help goes look, idea, exact move (last, once); never straight to the answer', w));
  ok('some lessons really have the ladder (not an empty walk)', walked >= 10, 'walked ' + walked);

  // misses climb one rung each: none jumps from nothing to the answer
  const w2 = await W.walkScreens(ids, async id => { await open(id); }, async id => {
    if (!(await p.evaluate(() => !!document.querySelector('#sTal .helpq')))) return true;
    const steps = await p.evaluate(async () => { const h = document.querySelector('#sTal .helpq')._help, out = [];
      for (let k = 0; k < 8; k++) { const bs = [...document.querySelectorAll('#sTal .chs .chb')];
        if (h.wrong) h.wrong(); else { const x = bs.find((b, i) => i !== h.ans && !b.disabled && b.offsetParent); if (!x) break; x.click(); }
        out.push(h.step); await new Promise(r => setTimeout(r, 30)); }
      return out; });
    for (let i = 0; i < steps.length; i++) if (steps[i] - (i ? steps[i - 1] : 0) > 1) return 'misses show steps ' + steps.join('/') + ' (a step is skipped)';
    return true; });
  res.push(W.walkLine('#2464 every chess lesson: wrong tries climb the help one step at a time', w2));
  await p.evaluate(() => window.CHESS.unlockAll());
  await reportedRepro(p, open);
  await messageRepro(p, open);
  await sidewaysBoard(p, ids, open);
  await checkBoardInView(p, ids, open, 'kid lesson');
  await checkRevealedAnswers(p, ids, open);   // ends in the parent's try-out
  ok('the board walk runs next in the parent try-out', await p.evaluate(() => window.OREN.isParentPlay) === true);
  await checkBoardInView(p, ids, open, 'parent try-out');
  ok('no JS errors', errs.length === 0, errs.slice(0, 5).join(' | '));
  await br.close(); L.finish('chess7', res);
})();
