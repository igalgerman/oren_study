// #54 one help button on every question, in every pack: tap 1 = a small clue, tap 2 = the answer with a short explanation;
// after 2 wrong answers the help comes by itself. Walks every Talents City activity + the math levels.
const L = require('./lib.js'); const { chromium } = require('playwright');
const NIK = /[ְ-ׇּׁׂ]/, HEB = /[א-ת]/;
const heNik = t => HEB.test(t) && NIK.test(t);
// activities that must reach a question screen (a sample from every pack; the walk below checks ALL that have one)
const MUST = ['read-first', 'read-wp', 'read-sent', 'read-sound', 'read-build', 'read-rc', 'read-nik', 'write-mix', 'write-spell',
  'world-flag', 'mus-notes', 'mus2-read', 'mus2-melody', 'sci-float', 'sci-animals', 'think-pat', 'think-ana', 'ln-math', 'chess-board', 'chess-moves', 'chess-mate', 'chess-capture', 'chess-check',
  'eng-voc', 'eng-read', 'sky-sun', 'nat-home', 'map-read', 'his-then', 'yr-gk', 'blk-count'];

// a test (or a prediction) gives no right/wrong feedback (every pick goes to the next question): no 'after 2 wrong' there
const NOFEED = ['think-test', 'sci-phys', 'sci-bio', 'sci-chem'];   // a science prediction has no wrong answer (#1743)

async function clueTransitions(b, errs, url = L.URL) {
  const { walkScreens, walkLine } = require('./walk.js');
  const usePage = async (viewport, run) => {
    const ctx = await b.newContext({ viewport, isMobile: true, hasTouch: true });
    try {
      await ctx.addInitScript(() => { window.__noFamily = true; window.__fast = true; });
      const p = await ctx.newPage();
      p.on('pageerror', e => errs.push(e.message));
      await p.goto(url);
      await L.noCoach(p);
      await p.evaluate(() => {
        const O = window.OREN;
        window.TAL.S().set.thTest = 1;
        O.save.set.skip = 'all';
        const $ = s => document.querySelector(s);
        const visible = s => [...document.querySelectorAll(s)].filter(e => e.offsetWidth || e.offsetHeight);
        const row = () => visible('.helpq')[0];
        const sleep = ms => new Promise(r => setTimeout(r, ms));
        const until = async f => {
          for (let i = 0; i < 80; i++) {
            const result = f();
            if (result) return result;
            await sleep(10);
          }
        };
        const open = async (id, math) => {
          O.showMap(); // also closes the previous round and result card
          if (math) window.__oren4.playLevel(O.ALLLV.find(l => l.id === id));
          else window.TAL.ACT[id].run(() => {});
          await sleep(25);
          for (let i = 0; !row() && i < 8; i++) {
            const choices = visible('#sTal .bigbtn:not([disabled])');
            if (choices.length !== 1 || !$('#ov').hidden) break;
            choices[0].click();
            await sleep(25);
          }
          return row();
        };
        const cluePlaces = () => visible('.frb, #bText, .helpbox');
        const showing = clue => cluePlaces().some(e => e.firstChild === clue);
        const clue = (w, taps) => {
          const previous = new Set(cluePlaces().map(e => e.firstChild));
          // Keep the actual clue timeout even though question transitions use fast mode.
          window.__fast = false;
          try {
            for (let i = 0; i < taps; i++) w.querySelector('.helpbtn').click();
          } finally { window.__fast = true; }
          const e = cluePlaces().find(x => x.firstChild && !previous.has(x.firstChild));
          if (!e) throw Error('help did not display a clue');
          return e.firstChild;
        };
        const gone = (clue, step) => {
          if (showing(clue)) throw Error(step + ': old clue still visible');
        };
        const answer = async (w, math, allowReveal = false) => {
          await until(() => !O.tapTooSoon());
          if (!math) {
            const choice = w.parentElement.querySelector('.chs')?.children[w._help.ans];
            if (!choice) throw Error('no correct choice');
            choice.click();
          } else {
            const pl = window.__oren4.play;
            if (pl.choice && !pl.qs[pl.i].hand) pl.choice.row.children[pl.choice.ans].click();
            else if (!pl.col && pl.boxes.length && pl.boxes.every(b => /^\d+$/.test(b.ans))) {
              for (const box of pl.boxes) {
                for (const digit of String(box.ans)) $('#pad .key[data-k="' + digit + '"]').click();
                $('#pad .key[data-k="go"]').click();
              }
            } else if (allowReveal) {
              for (let i = 0; i < 4; i++) w.querySelector('.helpbtn').click();
            } else throw Error('no supported answer input');
          }
          const next = await until(() => row() !== w && row());
          if (!next) throw Error('answer did not open the next question');
          return next;
        };
        const skip = async (w, ends) => {
          await until(() => !O.tapTooSoon());
          w.querySelector('.skipbtn').click();
          const next = await until(() => ends ? $('.pdskip') :
            (row() !== w && row()) || $('#ov:not([hidden]) .stars'));
          if (!next) throw Error(ends ? 'skip did not exit activity' : 'skip did not open the next question');
          return next;
        };
        const exit = async (w, line, label) => {
          await skip(w, true);
          const stale = showing(line);
          if (!await until(() => !$('.pdskip'))) throw Error('skip screen did not close');
          if (stale) throw Error(label + ': old clue still visible on skip screen');
          gone(line, label);
        };
        window.__clueTransitions = { open, clue, showing, gone, answer, skip, exit, sleep };
      });
      return await run(p);
    } finally { await ctx.close(); }
  };
  const walk = Promise.all([null, 0, 1, 2].map(shard => usePage({ width: 390, height: 844 }, async p => {
    // Separate pages keep the level walk within the helpbtn suite's budget.
    const ids = await p.evaluate(shard => shard === null ? Object.keys(window.TAL.ACT) :
      window.OREN.ALLLV.filter((l, i) => i % 3 === shard).map(l => l.id), shard);
    let tested = 0;
    const math = shard !== null;
    const result = await walkScreens(ids, async () => {}, async id => {
      const result = await p.evaluate(async ({ id, math }) => {
        const { open, clue, gone, answer, skip, exit } = window.__clueTransitions;
        let w = await open(id, math);
        if (!w?.querySelector('.skipbtn')) return math ? 'missing skip button' : null;
        const perQuestion = !!w._help.o.skip;
        const failures = [];
        for (const taps of [1, 2]) {
          if (taps === 2) w = await open(id, math);
          try {
            if (perQuestion) {
              w = await answer(w, math, true);
              const line = clue(w, taps);
              await skip(w, false);
              gone(line, 'next question after skip');
            } else await exit(w, clue(w, taps), 'no per-question skip');
          } catch (e) { failures.push(taps + ' tap(s), ' + e.message); }
        }
        return failures.length ? failures.join('; ') : true;
      }, { id, math });
      if (result !== null) tested++;
      return result === null || result;
    });
    if (!tested) result.broken.push(math ? 'no math levels tested' : 'no pack activities with help and skip tested');
    return result;
  }))).then(results => walkLine('#6650 clue clears after skip', {
    total: results.reduce((n, r) => n + r.total, 0),
    broken: results.flatMap(r => r.broken)
  }));
  const phones = [667, 844].map(height => usePage({ width: 390, height }, async p => {
    const result = await walkScreens(['add-6-1'], async () => {}, () => p.evaluate(async height => {
      const { open, clue, showing, gone, answer, skip, exit, sleep } = window.__clueTransitions;
      let w = await open('add-6-1', true);
      w = await answer(w, true);
      if (window.__oren4.play.i !== 1) return 'question 2 did not open';
      const old = clue(w, 1);
      const oldAt = performance.now();
      if (height === 667) await sleep(1000);
      w = await skip(w, false);
      if (window.__oren4.play.i !== 2) return 'question 3 did not open';
      gone(old, 'question 3 after skip');
      const fresh = clue(w, 1);
      // Cross the old timer's deadline while staying inside the new clue's lifetime.
      if (height === 667) {
        await sleep(Math.max(0, 7150 - (performance.now() - oldAt)));
        if (!showing(fresh))
          return 'new clue disappeared at the old clue deadline';
      }
      w = await answer(w, true);
      gone(fresh, 'next question after correct answer');
      const taps = height === 667 ? 1 : 2;
      w = await open('add-6-1', true);
      await exit(w, clue(w, taps), 'first skip');
      w = await answer(await open('add-6-1', true), true);
      w = await skip(w, false);
      await exit(w, clue(w, taps), 'second consecutive skip');
      if (height === 844) {
        w = await open('read-first', false);
        const packClue = clue(w, taps);
        w = await answer(w, false);
        gone(packClue, 'pack question after correct answer');
        w = await skip(w, false);
        await exit(w, clue(w, taps), 'pack second consecutive skip');
      }
      return true;
    }, height));
    return walkLine('#6650 add-6-1 at 390x' + height, result);
  }));
  return Promise.all([walk, ...phones]);
}

(async () => {
  const res = []; const ok = (c, m) => res.push((c ? 'PASS ' : 'FAIL ') + m);
  const b = await chromium.launch(); const ctx = await b.newContext(L.VIEWPORT);
  await ctx.addInitScript(() => { window.__noFamily = true; window.__fast = true; try { localStorage.clear(); } catch (e) {} });
  const p = await ctx.newPage(); const errs = []; p.on('pageerror', e => errs.push(e.message));
  const transitions = clueTransitions(b, errs).catch(e => ['FAIL #6650 ' + e.message]);
  await p.goto(L.URL); await L.noCoach(p);
  /* #409 the first clue is said by the friend in his bubble (or the math friend's own bubble), the help box stays closed */
  await p.evaluate(() => { window.__clue = () => { const F = window.FRIEND, box = [...document.querySelectorAll('.helpbox')].find(x => !x.hidden && x.offsetParent);
    const t = F && F.hinted ? F.hinted.replace(/<[^>]+>/g, '').trim() : ''; return t && !box && F.log[F.log.length - 1] === F.hinted ? t : ''; };
    /* #1561 tap 3 = the similar example: the help box is open with the step-3 header (the type's exHead, else HELP.BT.same) and the 'now you try' line;
       sim = a similar question drawn in it (.hq-sim, math kinds whose registry type has a 'similar') */
    window.__step3 = (box, exHead) => { const H = window.HELP.BT, hd = box && !box.hidden ? box.querySelector('b') : null, tr = box ? box.querySelector('.hq-x') : null;
      const head = hd ? hd.textContent.replace(/:\s*$/, '').trim() : '', want = exHead || H.same, tryOn = !!tr && tr.textContent.trim() === H.try;
      return { ok: !!hd && head === want && tryOn, head, want, tryOn, sim: !!(box && box.querySelector('.hq-sim')) }; }; });   /* the friend's last line = the hint (in __fast the bubble closes quickly) */

  /* 1. the fixed texts: Hebrew with nikud, and pregen collects them */
  const tx = await p.evaluate(() => window.HELP && window.HELP.allTexts ? window.HELP.allTexts() : []);
  ok(tx.length >= 5 && tx.every(heNik), 'help button texts are Hebrew with nikud: ' + tx.filter(t => !heNik(t)).join(' | '));
  const pre = require('fs').readFileSync(require('path').join(L.ROOT, 'cf/tools/pregen.js'), 'utf8');
  ok(/HELP\.allTexts\(\)/.test(pre), 'pregen collects HELP.allTexts()');

  /* 2. every activity: get to its question screen (past lesson cards), then the help button */
  const state = () => p.evaluate(() => { const s = document.querySelector('#sTal'), vis = e => !!(e && e.offsetParent);
    const chb = [...s.querySelectorAll('.chs .chb')].filter(vis).length, board = !!s.querySelector('.czb') && !!s.querySelector('.helpq,.prq'), keys = !!s.querySelector('.mkb .mw');   /* #1561 piano keyboards too */
    const hb = [...document.querySelectorAll('.helpbtn')].filter(vis);
    return { q: chb >= 2 || ((board || keys) && !!s.querySelector('.helpq')), chb, help: hb.length, ov: !document.querySelector('#ov').hidden }; });
  const open = async id => { await p.evaluate(id => { document.querySelector('#ov').hidden = true; window.TAL.ACT[id].run(() => {}); }, id); await L.sleep(60);
    for (let k = 0; k < 8; k++) { const st = await state(); if (st.q || st.ov) return st;
      const clicked = await p.evaluate(() => { const vis = x => x.offsetParent && !x.disabled && !x.closest('.helpq'), one = [...document.querySelectorAll('#sTal .chs .chb')].filter(vis);
        const b = [...document.querySelectorAll('#sTal .bigbtn')].find(vis) || (one.length === 1 ? one[0] : null);   /* lesson cards: 'next' / a single 'got it' */ if (b) { b.click(); return true; } return false; });
      if (!clicked) return st; await L.sleep(80); }
    return state(); };
  await p.evaluate(() => { window.TAL.S().set.thTest = 1; });   // the timed thinking test is off unless a parent turns it on
  const only = process.env.HB_ONLY ? process.env.HB_ONLY.split(',') : null;   // debugging: HB_ONLY=id1,id2
  const ids = (await p.evaluate(() => Object.keys(window.TAL.ACT))).filter(x => !only || only.includes(x));
  const withQ = [], bad = [];
  for (const id of ids) {
    let st; try { st = await open(id); } catch (e) { bad.push(id + ': ' + e.message.slice(0, 80)); continue; }
    if (!st.q && !MUST.includes(id)) continue;
    if (!st.q) { bad.push(id + ': no question screen'); continue; }
    withQ.push(id);
    if (st.help !== 1) { bad.push(`${id}: ${st.help} help buttons`); continue; }
    /* #1561 the ladder: 1 a thinking hint, 2 narrow it down, 3 a similar one solved together, 4 the answer; steps 1-2 never hold the answer */
    const lad = /^chess-/.test(id) ? null : await p.evaluate(async () => {   /* #2464 chess has its own 3-step ladder, walked by tests/chess7.test.js */ const w = document.querySelector('.helpq'), h = w && w._help; if (!h) return { err: 'NO BUTTON' };
      const bs = [...document.querySelectorAll('#sTal .chs .chb')], E = window.MUSIC2 && window.MUSIC2.ENG, kb = document.querySelector('#sTal .mkb'), key = kb && kb.children[h.ans];
      const label = key ? E.SOL[E.SC.indexOf(+key.dataset.m % 12)] : bs[h.ans] && !bs[h.ans].querySelector('.pic') ? bs[h.ans].textContent : '';   /* a piano key: its note name */
      /* #1561 the answer on screen: the right option or piano key, or the target squares of a board task */
      const cz = document.querySelector('#sTal .czb') && window.CHESS && window.CHESS.cur, tg = cz && cz.target, sq = tg == null ? [] : tg instanceof Set ? [...tg] : [].concat(tg);
      const ansEl = key ? [key] : sq.length ? sq.map(s => document.querySelector(`#sTal .czb .cq[data-s="${s}"]`)).filter(Boolean) : bs[h.ans] ? [bs[h.ans]] : [];
      const txt = () => { const F = window.FRIEND, x = document.querySelector('.helpbox'), f = F && F.hinted ? F.hinted.replace(/<[^>]+>/g, '').trim() : ''; return x && !x.hidden ? x.textContent : f; };
      const out = { label, t: [], lit: [], n: 0, kind: key ? 'keyboard' : sq.length ? 'board' : 'row' };
      for (let k = 0; k < 4; k++) { window.FRIEND.hinted = ''; const b = document.querySelector('.helpbtn'); if (!b) { out.err = 'NO BUTTON at tap ' + (k + 1); break; } b.click();
        out.t.push(txt()); out.lit.push(!!document.querySelector('#sTal .chs .chb.show')); out.n = document.querySelectorAll('.helpbtn').length;
        if (k === 2) { out.s3 = window.__step3(h.box, h.o.exHead); out.lit3 = ansEl.some(e => /\b(show|hint|good)\b/.test(e.className)); } }
      const need = (window.__rb2 && window.__rb2.need) || (window.__spell && window.__spell.need) || null, nk = x => x.replace(/[\u0591-\u05C7]/g, '');
      out.own3 = need && need.length && nk(out.t[2]).includes(nk(need.join(' · '))) ? need.join(' · ') : '';
      out.leak3 = !!key && window.HELP.leaks(out.t[2] || '', label);   /* a keyboard's step 3 never names this note (a row's letter tiles may share letters with the other word) */
      out.leak = out.t.slice(0, 2).map(t => window.HELP.leaks(t, label)); return out; });
    if (!lad) { /* chess: see chess7 */ } else if (lad.err) bad.push(`${id}: ${lad.err}`);
    else if (lad.t.some(t => !t || /undefined|null|NaN/.test(t))) bad.push(`${id}: a ladder step is empty or shows undefined "${lad.t.map(x => x.slice(0, 20)).join(' / ')}"`);
    else if (lad.t.slice(0, 3).some(t => !heNik(t))) bad.push(`${id}: ladder steps 1-3 "${lad.t.slice(0, 3).map(x => x.slice(0, 20)).join(' / ')}"`);
    else if (lad.leak.some(Boolean)) bad.push(`${id}: the answer "${lad.label.slice(0, 20)}" is in step ${lad.leak.indexOf(true) + 1}`);
    else if (new Set(lad.t).size < 4) bad.push(`${id}: two ladder steps say the same`);
    else if (lad.own3) bad.push(`${id}: tap 3 shows this question's own answer "${lad.own3}"`);
    else if (lad.leak3) bad.push(`${id}: tap 3 names this question's answer "${lad.label}"`);
    else if (lad.lit3) bad.push(`${id}: tap 3 lights this question's answer (${lad.kind})`);
    else if (!lad.s3.ok) bad.push(`${id}: tap 3 is not the similar example ${JSON.stringify(lad.s3)}`);
    else if (lad.lit[0] || lad.lit[1]) bad.push(`${id}: step 1-2 light the answer`);
    else if (!heNik(lad.t[3])) bad.push(`${id}: tap 4 does not show the answer "${lad.t[3].slice(0, 40)}"`);
    else if (lad.n !== 1) bad.push(`${id}: ${lad.n} help buttons after tap 4`);
    /* after 2 wrong answers the help is offered by itself */
    if (NOFEED.includes(id)) continue;
    const st2 = await open(id);
    if (!st2.q) { bad.push(id + ': no question on the second run'); continue; }
    await p.evaluate(() => { window.FRIEND.hinted = ''; });
    let wrongs = 0;
    for (let k = 0; k < 2; k++) wrongs += await p.evaluate(() => { const w = document.querySelector('.helpq'), h = w && w._help; if (h && h.wrong) { h.wrong(); return 1; }
      const a = h ? h.ans : -1, kb = document.querySelector('#sTal .mkb'), bs = kb ? [...kb.children] : [...document.querySelectorAll('#sTal .chs .chb')];   /* a piano: a wrong key */
      const x = bs.find((b, i) => i !== a && !b.disabled && b.offsetParent); if (x) { x.click(); return 1; } return 0; });
    await L.sleep(60);
    const auto = await p.evaluate(() => { const x = document.querySelector('.helpbox'); return window.__clue() || (x && !x.hidden ? x.textContent : ''); });   /* a question that ends there shows the answer (step 2) */
    /* #1734 only a real sign of being stuck (2 wrong answers) starts the help by itself; a 2-option question has room for one wrong tap, so nothing pops up */
    /* #3128 chess-rmate: help-taps/wrongs before a try of his own never auto-show the exact move (checked in chess6) */
    if (wrongs >= 2 && !heNik(auto) && id !== 'chess-rmate') bad.push(`${id}: no help after 2 wrong answers`);
    if (wrongs < 2 && heNik(auto)) bad.push(`${id}: help popped up by itself after only ${wrongs} wrong answer`);
  }
  const miss = MUST.filter(x => !withQ.includes(x));
  ok(withQ.length >= 30 && !miss.length, `question screens found in ${withQ.length} activities` + (miss.length ? ' — missing ' + miss.join(',') : ''));
  ok(!bad.length, 'every question has one help button: clue (#409 in the friend\'s bubble, no box), then answer + explanation, offered after 2 wrong (' + bad.length + ') ' + bad.slice(0, +(process.env.HB_ALL || 12)).join(' | '));

  /* #1561 the piano (see the note -> play it) is never the first question of its round, so the walk above never meets it: every note of both clefs here.
     Tap 3 = ANOTHER note solved together on its own staff: it never names this note and never lights its key; tap 4 lights the key. */
  const piano = await p.evaluate(async () => { const M = window.MUSIC2, out = []; let n = 0;
    document.querySelector('#ov').hidden = true; window.TAL.ACT['mus2-read'].run(() => {}); await new Promise(r => setTimeout(r, 60));
    const s = document.querySelector('#sTal');
    for (const [clef, pool] of [['treble', [0, 1, 2, 3, 4, 5, 6, 7]], ['bass', [-7, -6, -5, -4, -3, -2, -1, 0]]]) for (const i of pool) {
      s.innerHTML = ''; const wrap = document.createElement('div'); wrap.className = 'tq m2'; s.appendChild(wrap); M.KIND.piano({ k: 'piano', i, clef, names: 1 }, wrap, () => {}); n++;
      const h = wrap.querySelector('.helpq')._help, key = wrap.querySelector('.mkb').children[h.ans], name = M.ENG.nameOf(i);
      h.tap(); h.tap(); h.tap(); const s3 = window.__step3(h.box, h.o.exHead), t = h.box.textContent, lit3 = key.classList.contains('show');
      if (!s3.ok || window.HELP.leaks(t, name) || lit3 || !h.box.querySelector('svg')) out.push(`${clef} ${name}: ${JSON.stringify(s3)} lit=${lit3} "${t.slice(0, 70)}"`);
      h.tap(); if (!key.classList.contains('show')) out.push(`${clef} ${name}: tap 4 does not light the key`); }
    s.innerHTML = ''; return { out, n }; });
  ok(piano.n === 16 && !piano.out.length, `piano, every note of both clefs (${piano.n}): tap 3 is another note on its own staff (never this note's name or key), tap 4 lights the key (${piano.out.length}) ` + piano.out.slice(0, 4).join(' | '));

  /* #622 a picture answer (read-sent 'מה אבא בונה?' → 🪜): tap 2 must not send the emoji to the voice and must not say only 'the answer is:' */
  const pic = await p.evaluate(async () => { const EMO = /[\p{Extended_Pictographic}️‍]/u, NIK = /[֑-ׇ]/g;
    for (let k = 0; k < 30; k++) { document.querySelector('#ov').hidden = true; window.TAL.ACT['read-sent'].run(() => {}); await new Promise(r => setTimeout(r, 60));
      const w = document.querySelector('#sTal .helpq'), h = w && w._help, bs = [...document.querySelectorAll('#sTal .chs .chb')];
      if (!h || !bs.length || !bs[h.ans] || !bs[h.ans].querySelector('.pic') || /[א-ת]/.test(bs[h.ans].textContent)) continue;
      h.tap(); h.tap(); h.tap(); h.tap(); const said = String(window.OREN.sayNow || ''), bare = said.replace(NIK, '').replace(/[\s:.]+/g, ' ').trim();
      return { said, emoji: EMO.test(said), bare: bare === 'התשובה היא' || !bare, lit: bs[h.ans].classList.contains('show') }; }
    return null; });
  ok(pic && !pic.emoji && !pic.bare && pic.lit, '#622 read-sent picture answer: help tap 2 says no emoji, not just "the answer is:", the picture is lit ' + JSON.stringify(pic));

  /* 3. the math levels (#sPlay) */
  await p.evaluate(() => { document.querySelector('#ov').hidden = true; document.querySelector('#sTal').innerHTML = ''; });   // #424: the last activity's round (its timers) ends here, before the math levels
  const math = await p.evaluate(async () => { const O = window.OREN, G = window.__oren4, out = [], seen = new Set(), sims = new Set();
    for (const lv of O.ALLLV) { if (lv.type === 'learn' || lv.type === 'boss') continue; const q0 = lv.gen(0), ty = (window.HELP.classify(q0, { unit: lv.u && lv.u.id }) || {}).type;
      const k = q0.k + (q0.k === 'bin' ? q0.op : '') + (ty ? '/' + ty : ''); if (seen.has(k)) continue; seen.add(k);   /* #1561 every help-registry type too (add-make10, sub-thru10, ...), not only the first of each kind */
      try { G.playLevel(lv); } catch (e) { out.push(lv.id + ' ERR ' + e.message); continue; } await new Promise(r => setTimeout(r, 40));
      const s = document.querySelector('#sPlay'), hb = [...s.querySelectorAll('.helpbtn')].filter(e => e.offsetParent);
      if (hb.length !== 1) { out.push(`${lv.id} (${k}): ${hb.length} help buttons`); continue; }
      const x = s.querySelector('.helpbox'), ts = []; const txt = () => { const F = window.FRIEND, f = F && F.hinted ? F.hinted.replace(/<[^>]+>/g, '').trim() : ''; return x && !x.hidden ? x.textContent : f; };
      const pl = G.play, e = window.HELP.explain(pl.qs[pl.i], { unit: pl.u && pl.u.id }), wantSim = !!(e && e.similar && e.ex && e.ex.example);   /* a registry type with a similar question */
      let s3 = null;
      for (let k = 0; k < 4; k++) { window.FRIEND.hinted = ''; const b = s.querySelector('.helpbtn'); if (!b) break; b.click(); ts.push(txt()); if (k === 2) s3 = window.__step3(x, null); }
      const shown = !!s.querySelector('.ans.show, .chb.show, .bubb.pop, .helpbox .hq-a'), hq = s.querySelector('.helpbox .hq-a'), at = hq ? hq.textContent : '';
      if (s3 && s3.sim && wantSim) sims.add(e.d.type);
      if (ts.some(t => !t || /undefined|null|NaN/.test(t))) out.push(`${lv.id} (${k}): a ladder step is empty or shows undefined "${ts.map(t => t.slice(0, 24)).join(' / ')}"`);
      else if (ts.length < 4 || ts.slice(0, 3).some(t => !t) || new Set(ts).size < 4 || !shown) out.push(`${lv.id} (${k}): ladder "${ts.map(t => t.slice(0, 14)).join(' / ')}" shown=${shown}`);
      else if (ts.slice(0, 2).some(t => at && window.HELP.leaks(t, at))) out.push(`${lv.id} (${k}): the answer "${at}" is in step 1 or 2`);
      else if (!s3.ok || (wantSim && !s3.sim)) out.push(`${lv.id} (${k}): tap 3 is not the similar example (registry similar=${wantSim}) ${JSON.stringify(s3)}`); }
    return { out, n: seen.size, sims: [...sims] }; });
  ok(math.n >= 5 && !math.out.length, `math questions (${math.n} kinds): one help button, 4-step ladder (hint, narrow, similar, answer) ` + math.out.slice(0, 6).join(' | '));
  /* #1561 the check above can't pass empty: tap 3 draws a similar question (.hq-sim) for most help-registry types (8 runs met 11-16 of them: the questions are random) */
  ok(math.sims.length >= 8, `math: tap 3 draws a similar question (.hq-sim) in ${math.sims.length} registry types (at least 8): ${math.sims.join(',')}`);
  const ans = await p.evaluate(async () => { const O = window.OREN, G = window.__oren4; const lv = O.ALLLV.find(l => l.type !== 'learn' && l.type !== 'boss' && l.gen(0).k === 'bin');
    G.playLevel(lv); await new Promise(r => setTimeout(r, 40)); const pl = G.play; window.HELP.stop(); pl.help = false;   // the ladder off: the button itself must offer the help
    const q = pl.qs[pl.i]; return q.ans != null ? q.ans : q.res; });
  await p.evaluate(() => { window.FRIEND.hinted = ''; });
  for (let k = 0; k < 2; k++) { await p.keyboard.type(String(ans + 1)); await p.keyboard.press('Enter'); await L.sleep(700); }
  const mathAuto = await p.evaluate(() => window.__clue());
  ok(heNik(mathAuto), 'math: after 2 wrong answers the help comes by itself: ' + mathAuto.slice(0, 50));
  /* #2263 the three-digit place-value bridge through the REAL help button: the clue is a short line in the friend's bubble, the bridge stays in the
     hint box (tappable, does not close) and a real click on the three parts finishes the guided attempt */
  const pv = await p.evaluate(async () => { const O = window.OREN, G = window.__oren4; const lv = O.ALLLV.find(l => l.id === 'num-pv3-1') || O.ALLLV.find(l => /^num-pv3/.test(l.id));
    if (!lv) return { err: 'no num-pv3 level' }; G.playLevel(lv); await new Promise(r => setTimeout(r, 40)); const pl = G.play; window.HELP.stop(); pl.help = false;
    let q = pl.qs[pl.i]; for (let k = 0; k < 20 && !q.pv; k++) { pl.i = (pl.i + 1) % pl.qs.length; q = pl.qs[pl.i]; } return { pv: q.pv || 0 }; });
  ok(!pv.err && pv.pv >= 100, 'a num-pv3 question carries its number for the bridge ' + JSON.stringify(pv));
  await p.evaluate(() => { window.FRIEND.hinted = ''; });
  const hbtn = p.locator('.helpbtn:visible').first(); await hbtn.click(); await L.sleep(150);
  const pvb = p.locator('#hint .pvb'); ok(await pvb.count() === 1 && await pvb.isVisible(), 'help button tap 1: the bridge is shown in the hint box');
  const line = await p.evaluate(() => window.FRIEND && window.FRIEND.hinted ? window.FRIEND.hinted.replace(/<[^>]+>/g, '') : '');
  ok(heNik(line) && !/\d/.test(line), 'help button tap 1: the friend says one short line: ' + line.slice(0, 40));
  await L.sleep(1200); ok(await pvb.isVisible(), 'the bridge stays after the friend bubble is gone');
  const chips = p.locator('#hint .pvc'); for (let k = 0; k < 3; k++) await chips.nth(k).evaluate(e => e.click()); /* #2268: a real mouse click is intercepted by the random run-mode scene (.scn.run) on phone, so flaky; the handler is what is tested */
  ok(await p.locator('#hint .pvb.done').count() === 1, 'real clicks on hundreds, tens, ones finish the guided attempt');
  /* #6114 the clue picture of tap 2 (math): every timed part (data-t: jumps, labels, frames, totals, moving blocks) really ends visible, wherever the
     picture lands: the pet's speech text, the friend's own bubble (a scene level has no pet) and the help box (no friend at all) */
  const Q = { line: { l: 63, op: '−', r: 27, res: 36 }, ten: { l: 8, op: '+', r: 5, res: 13 }, tensOnes: { l: 23, op: '+', r: 45, res: 68 }, longest: { l: 99, op: '−', r: 89, res: 10 } };
  const WHERE = { pet: '#sPlay #bText', bubble: '.frc .frb', box: '#sPlay .helpbox' };
  const clue = (p, q, where) => p.evaluate(async ([q, where, sel]) => { const O = window.OREN, G = window.__oren4, FR = window.FRIEND || window.__fr6114; window.__fr6114 = FR;
    const want = Object.assign({ k: 'bin', miss: 'res', ans: q.res }, q), lv = O.ALLLV.find(l => l.type !== 'learn' && l.type !== 'boss' && l.gen(0).k === 'bin');
    window.FRIEND = where === 'box' ? null : FR; if (where === 'box') FR.unmount();
    G.playLevel(Object.assign({}, lv, { type: 'game', mode: where === 'pet' ? 'classic' : 'mine', n: 1 }), [want]);
    for (let k = 0; k < 2; k++) await new Promise(r => setTimeout(r, 300));   /* the level's own opening lines (0 and 150 ms timers) come first, as for a kid */
    const pl = G.play; pl.qs[pl.i] = want; pl.choice = null; window.HELP.stop(); pl.help = false;
    const b = document.querySelector('#sPlay .helpbtn'); b.click(); b.click();
    const pic = document.querySelector(sel + ' .hlp-svg'); return { pic: !!pic, timed: pic ? pic.querySelectorAll('[data-t]').length : 0, jumps: pic ? pic.querySelectorAll('path[data-dash]').length : 0, labels: pic ? pic.querySelectorAll('text[data-t]').length : 0 }; }, [q, where, WHERE[where]]);
  const parts = (p, where) => p.evaluate(sel => { const pic = document.querySelector(sel + ' .hlp-svg'); if (!pic || !pic.getClientRects().length) return { shown: false, left: ['no picture'] };
    const left = [...pic.querySelectorAll('[data-t]')].filter(e => { const c = getComputedStyle(e), d = e.dataset;
      return (d.op != null && Math.abs(+c.opacity - +d.op) > .01) || (d.dash && parseFloat(c.strokeDashoffset) !== 0) || (d.to && c.transform === 'none'); }).map(e => e.tagName + '@' + e.dataset.t);
    return { shown: true, left }; }, WHERE[where]);
  const ends = async (p, where, ms) => { let r; for (const t0 = Date.now(); Date.now() - t0 < ms;) { r = await parts(p, where); if (!r.left.length) break; await L.sleep(50); } return r; };
  /* real speed (in __fast the bubble closes in under half a second); one page per place, side by side, so the real waits overlap */
  const real = async f => { const g = await ctx.newPage(); g.on('pageerror', e => errs.push(e.message)); await g.goto(L.URL); await L.noCoach(g); await g.evaluate(() => { window.__fast = false; }); await f(g); await g.close(); };
  await Promise.all([...Object.keys(WHERE).map(where => real(async g => {
    for (const k of ['line', 'ten', 'tensOnes']) { const c = await clue(g, Q[k], where), r = await ends(g, where, 6000);
      ok(c.pic && c.timed > 0 && (k !== 'line' || (c.jumps === 3 && c.labels === 3)) /* −20, −3, −4 */ && r.shown && !r.left.length, `#6114 ${k} clue in the ${where}: all ${c.timed} timed parts end visible ${r.left.slice(0, 4).join(',')}`); }
    await g.emulateMedia({ reducedMotion: 'reduce' }); await clue(g, Q.line, where); const r = await parts(g, where);
    ok(r.shown && !r.left.length, `#6114 reduced motion: the finished picture shows at once in the ${where} ${r.left.slice(0, 4).join(',')}`); })),
  real(async g => { const c = await clue(g, Q.longest, 'bubble'), r = await ends(g, 'bubble', 9000); await L.sleep(500); const still = (await parts(g, 'bubble')).shown;
    ok(c.timed > 0 && r.shown && !r.left.length && still, `#6114 the longest clue (99 − 89) is finished, and still seen, before the bubble closes ${r.left.slice(0, 4).join(',')}`); })]);
  res.push(...await transitions);
  ok(!errs.length, 'no page errors ' + errs.slice(0, 3).join(' | '));
  await b.close(); L.finish('helpbtn', res);
})();
