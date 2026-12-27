// #3394 LEVELUP: a synthetic player who answers everything right and fast. In every drill family the question level
// rises after two rounds and reaches the top within one simulated day (no day change). Prints the families that stay at the bottom.
// Also: an "easy" answer (friend.js ezSet) and an accepted bonus question (the hero challenge) move the level up.
// Synthetic data only (#786). Usage: node tests/levelup.test.js [desktop]
const L = require('./lib');
const { chromium } = require('playwright');
const sleep = ms => new Promise(r => setTimeout(r, ms));
const out = []; const ok = (c, m, info) => out.push((c ? 'PASS ' : 'FAIL ') + m + (!c && info ? ' — ' + info : ''));

/* Families that have no question level on purpose (one written line each, #3394). */
const NO_LEVELS = {
  'blk-free': 'free building with blocks: no questions, so nothing to level',
  'read-ladder': 'its own rung ladder (TAL.S().rl) that moves up and down by streaks, not by levels',
  'story-new': 'a story level passes after two stories read alone, not by a drill round',
};

(async () => {
  const b = await chromium.launch(); const ctx = await b.newContext(L.VIEWPORT);
  await ctx.addInitScript(() => { try { localStorage.clear(); } catch (e) { } window.__fast = true; window.__noFamily = true; window.__lessons = false; });
  const p = await ctx.newPage(); const errs = []; p.on('pageerror', e => errs.push(e.message));
  await p.goto(L.URL); await p.waitForFunction(() => window.TAL && window.TAL.S); await L.noCoach(p);
  await p.evaluate(() => { window.OREN.save.story.intro = 1; window.TAL.S().prof = { an: 'cat', col: '#3a8fc4', love: 'art' }; });
  const ovOpen = () => p.evaluate(() => !document.querySelector('#ov').hidden);
  const closeOv = () => p.evaluate(() => { document.querySelector('#ov').hidden = true; });
  /* one step of the synthetic player: the right answer, at once (choices, tiles, typed number, the explore2 step) */
  const act = () => p.evaluate(() => {
    const q = window.__quiz; if (q && q.wrap.isConnected) { const c = q.wrap.querySelector('.chs'); if (c && c.children[q.ans] && !c.children[q.ans].disabled) c.children[q.ans].click(); return; }
    const nb = document.querySelector('#sTal .pzskip, #sTal .lnr .hintbox:not([hidden]) .bigbtn'); if (nb) { nb.click(); return; }   /* the optional puzzle: not now; the explanation card: on */
    const l = window.__learn; if (l && l.wrap && l.wrap.isConnected) { const bs = l.wrap.querySelectorAll('.chs .chb'); if (bs[l.ans] && !bs[l.ans].disabled) bs[l.ans].click(); else if (l.type) l.type(l.ans); return; }
    const r = window.__rb2; if (r && r.row && r.row.isConnected) { const t = [...r.row.children].find(x => !x.disabled && x.dataset.t === r.need[r.k]); if (t) t.click(); return; }
    const s = window.__spell; if (s && s.row && s.row.isConnected) { const t = [...s.row.children].find(x => !x.disabled && x.dataset.c === s.need[s.k]); if (t) t.click(); return; }
    if (window.EXPLORE2 && window.EXPLORE2.step) window.EXPLORE2.step();
    const g = document.querySelector('#sTal .bigbtn'); if (g) g.click();   /* an intro card: on */
  });
  async function round(run, n = 200) { await p.evaluate(`(${run})()`); await sleep(150); for (let k = 0; k < n; k++) { if (await ovOpen()) { await closeOv(); return true; } await act(); await sleep(60); } return false; }
  const bottom = [];
  /* a family: play rounds until the top (or max rounds); level after 2 rounds must be above the start, the top within `max` rounds */
  async function family(name, run, level, top, max) {
    const tr = [await p.evaluate(`(${level})()`)];
    for (let r = 0; r < max && tr[tr.length - 1] < top; r++) { const d = await round(run); tr.push(await p.evaluate(`(${level})()`)); if (!d) { tr.push('stuck'); break; } }
    const after2 = tr[2] == null ? tr[tr.length - 1] : tr[2];
    const rose = after2 > tr[0], atTop = tr[tr.length - 1] >= top;
    if (!rose || !atTop) bottom.push(name + ' [' + tr.join(' ') + ']');
    ok(rose, `${name}: after two rounds the level is up (${tr.join(' → ')})`);
    ok(atTop, `${name}: the top level ${top} is reached within one day (${max} rounds at most)`);
  }
  const act2 = id => `() => window.TAL.ACT['${id}'].run(() => window.OREN.showMap())`;
  const lvlOf = f => `(${f})()`;
  await family('reading words (read-pw)', act2('read-pw'), () => window.READBANK2.level('word'), 7, 10);
  await p.evaluate(() => { window.LEARN.state().ad = {}; const S = window.TAL.S(); Object.keys(S.tl).filter(k => /^rb2-/.test(k)).forEach(k => delete S.tl[k]); });
  await family('reading words (read-build)', act2('read-build'), () => window.READBANK2.level('word'), 7, 10);
  await family('sentences (read-sent)', act2('read-sent'), () => window.READBANK2.level('sent'), 6, 8);
  /* nikud: the menu card, then the intro card, then the round */
  await family('nikud (read-nik)', act2('read-nik'), () => window.GAPS.level('nik', window.GAPS.RUNG.length), 6, 8);
  await family('first sound (read-sound)', act2('read-sound'), () => window.GAPS.level('snd', 3), 3, 5);
  await family('spelling (write-spell)', act2('write-spell'), () => window.GAPS.level('spell', 3), 3, 5);
  /* number drills: the engine picks two skills a round; every skill's level must be up after its second round and at its top within 20 rounds */
  {
    const sks = await p.evaluate(() => window.LEARN.DRILL_IDS); const lvs = () => p.evaluate(s => s.map(x => [(window.LEARN.state().k[x] || {}).l || 1, window.LEARN.maxLv(x), (window.LEARN.state().k[x] || {}).n | 0]), sks);
    const seen = {}; let r = 0, prev = await lvs(), stuck = 0;
    for (; r < 20; r++) {
      if (!(await round(() => window.LEARN.run('ln-math', window.OREN.showMap), 250))) stuck++;
      const now = await lvs(); now.forEach((x, i) => { if (x[2] > prev[i][2]) { seen[sks[i]] = (seen[sks[i]] || 0) + 1; if (seen[sks[i]] === 2) ok(x[0] > 1, `number drill ${sks[i]}: level up after two rounds of it (level ${x[0]})`, JSON.stringify(x)); } }); prev = now;
      if (now.every(x => x[0] >= x[1])) { r++; break; }
    }
    const fin = await lvs(); const low = sks.filter((s, i) => fin[i][0] < fin[i][1]);
    low.forEach(s => bottom.push('number drill ' + s));
    ok(!low.length, `number drills: every skill reaches its top within one day (${r} rounds; below the top: ${low.join(', ') || 'none'})`);
    ok(stuck === 0, 'number drills: every round could be played to its end by the synthetic player', stuck + ' rounds stuck');
  }
  /* knowledge quizzes: the lesson missions (levels 1..3 by the band rule) */
  for (const id of ['sky-sun', 'his-then', 'yr-hol', 'blk-count']) await family('knowledge quiz (' + id + ')', act2(id), `() => window.EXPLORE2.level('${id}')`, 3, 5);
  /* the adaptive knowledge quizzes (flags, animals, ...): they start at their top and only go down after mistakes, so a right player stays at the top */
  {
    const mx = await p.evaluate(() => window.TAL.ADAPT['world-flag']);
    await round(act2('world-flag')); const lv = await p.evaluate(() => (window.LEARN.state().k['a:world-flag'] || {}).l);
    ok(lv === mx, `knowledge quiz (world-flag): a right and fast player stays at the top level ${mx}`, 'level ' + lv);
  }
  console.log('FAMILIES AT THE BOTTOM: ' + (bottom.length ? bottom.join(' | ') : 'none'));
  Object.entries(NO_LEVELS).forEach(([k, why]) => console.log('NO LEVELS: ' + k + ' — ' + why));
  ok(!bottom.length, 'no family stays at the bottom (list above)', bottom.join(' | '));

  /* ---------- an easy answer moves the level up ---------- */
  const easy = (id) => p.evaluate(id => { const F = window.FRIEND, S = window.OREN.save; S.ez = S.ez || {}; S.ez.n = F.EZ.EVERY - 1;
    const card = document.createElement('div'); card.innerHTML = '<div class="btnrow"></div>'; document.body.appendChild(card); F.ezAsk(card, id, ''); const b = card.querySelector('.frezf[data-a="e"]'); if (!b) { card.remove(); return false; } b.click(); card.remove(); return true; }, id);
  await p.evaluate(() => { window.LEARN.state().ad = {}; const S = window.TAL.S(); Object.keys(S.tl).forEach(k => { if (/^(rb2-|x2-|his-|sky-)/.test(k)) delete S.tl[k]; }); });
  for (const [id, lv, top] of [['read-pw', () => window.READBANK2.level('word'), 7], ['read-sent', () => window.READBANK2.level('sent'), 6], ['read-build', () => window.READBANK2.level('word'), 7], ['his-then', () => window.EXPLORE2.level('his-then'), 3]]) {
    const before = await p.evaluate(lv); const asked = await easy(id); const after = await p.evaluate(lv);
    ok(asked && after === Math.min(top, before + 1), `an "easy" answer on ${id}: level ${before} → ${after}`);
    await p.evaluate(lv);
  }
  {
    const top = await p.evaluate(() => { const F = window.FRIEND; return window.READBANK2.level('sent'); });
    await easy('read-sent'); await easy('read-sent'); await easy('read-sent'); await easy('read-sent'); await easy('read-sent');
    ok(await p.evaluate(() => window.READBANK2.level('sent')) === 6, '"easy" answers stop at the top level (' + top + ' → 6)');
  }
  {
    await p.evaluate(() => { const st = window.LEARN.state(); window.LEARN.setLevel('mm-ten', 2); st.rc = ['mm-ten']; });
    await easy('ln-math');
    ok(await p.evaluate(() => window.LEARN.state().k['mm-ten'].l) === 3, 'an "easy" answer on the number training: mm-ten level 2 → 3');
  }

  /* ---------- an accepted bonus question moves the level up ---------- */
  {
    /* the quiet adaptive quiz (flags): level 1, three fast right, the bonus question accepted and answered right -> level 2 at once */
    await p.evaluate(() => { window.__hero = true; const LN = window.LEARN; LN.setMax('a:world-flag', 2); LN.setLevel('a:world-flag', 1); const k = LN.state().k['a:world-flag']; k.q = 1; });
    await p.evaluate(() => window.TAL.ACT['world-flag'].run(() => window.OREN.showMap())); await sleep(200);
    for (let k = 0; k < 3; k++) { await act(); await sleep(1300); }
    const offered = await p.evaluate(() => !!document.querySelector('.frhero')); ok(offered, 'the bonus question is offered after three fast right answers');
    if (offered) {
      await p.evaluate(() => document.querySelector('.frhero .bigbtn').click()); await sleep(300);
      const lv0 = await p.evaluate(() => window.LEARN.state().k['a:world-flag'].l);
      for (let k = 0; k < 2; k++) { await act(); await sleep(1300); }
      const lv1 = await p.evaluate(() => window.LEARN.state().k['a:world-flag'].l);
      ok(lv0 === 1 && lv1 === 2, `the bonus question answered right: the level goes ${lv0} → ${lv1}`);
    }
    await closeOv(); await p.evaluate(() => { window.OREN.showMap(); });
    /* #6047 the saved level record is gone or unreadable when the bonus question ends: nothing throws, the round ends and is logged */
    for (const how of ['missing', 'broken']) {
      const e0 = errs.length;
      await p.evaluate(() => { const LN = window.LEARN; LN.setLevel('a:world-flag', 1); LN.state().k['a:world-flag'].q = 1; window.TAL.S().dq = null; window.TAL.ACT['world-flag'].run(() => window.OREN.showMap()); }); await sleep(200);
      for (let k = 0; k < 3; k++) { await act(); await sleep(1300); }
      const r = await p.evaluate(async how => { const LN = window.LEARN, O = window.OREN, b = document.querySelector('.frhero .bigbtn'); if (!b) return { offer: false }; b.click(); const sl = ms => new Promise(r => setTimeout(r, ms)); await sl(200);
        const w = window.__quiz.wrap, on = w.classList.contains('hero'), st = LN.state, rows = () => (O.save.alog[O.today()].e || []).filter(e => e[1] === 'world-flag' && e[6] === 'h').length, n0 = rows();
        for (let k = 0; k < 6 && w.classList.contains('hero'); k++) { if (how === 'missing') delete LN.state().k['a:world-flag']; else LN.state = () => ({ v: 1 }); const c = w.querySelector('.chs'); if (c && !c.children[window.__quiz.ans].disabled) c.children[window.__quiz.ans].click(); await sl(100); LN.state = st; await sl(1200); }
        return { offer: true, on, off: !w.classList.contains('hero'), logged: rows() - n0 }; }, how);
      ok(r.offer && r.on && r.off && r.logged === 1 && errs.length === e0, `#6047 path state ${how} at the end of the hero screen: no error, the round ends and is logged`, JSON.stringify([r, errs.slice(e0)]));
      await closeOv(); await p.evaluate(() => { window.OREN.showMap(); });
    }
    /* the band missions (7-question 'yr-gk'): three right + the bonus answered right + the last one wrong = under 90%: the level still goes up */
    await p.evaluate(() => { window.LEARN.state().ad = {}; delete window.TAL.S().tl['yr-gk']; });
    const l0 = await p.evaluate(() => window.EXPLORE2.level('yr-gk'));
    await p.evaluate(() => window.TAL.ACT['yr-gk'].run(() => window.OREN.showMap())); await sleep(250);
    await p.evaluate(() => { const b = document.querySelector('#sTal .bigbtn'); if (b && !window.__quiz) b.click(); }); await sleep(250);
    for (let k = 0; k < 3; k++) { await act(); await sleep(1300); }
    if (await p.evaluate(() => !!document.querySelector('.frhero'))) {
      await p.evaluate(() => document.querySelector('.frhero .bigbtn').click()); await sleep(300);
      for (let k = 0; k < 3; k++) { await act(); await sleep(1300); }
      await p.waitForFunction(() => window.__quiz && window.__quiz.i === 6 && window.__quiz.wrap.querySelector('.chs .chb:not([disabled])'), null, { timeout: 15000 });
      await p.evaluate(() => { const q = window.__quiz, bs = [...q.wrap.querySelectorAll('.chs .chb')]; bs.find((x, i) => i !== q.ans && !x.disabled).click(); }); await sleep(200);   /* a wrong first try on the last question */
      for (let k = 0; k < 40 && !(await ovOpen()); k++) { await act(); await sleep(150); }
      const l1 = await p.evaluate(() => window.EXPLORE2.level('yr-gk'));
      ok(l1 === Math.min(3, l0 + 1), `yr-gk: three right, the bonus answered right, one miss at the end: level ${l0} → ${l1}`);
    } else ok(false, 'yr-gk: the bonus question was offered');
    await p.evaluate(() => { window.__hero = false; });
  }
  ok(!errs.length, 'no page errors', errs.slice(0, 3).join(' | '));
  await b.close();
  L.finish('levelup', out);
})();
