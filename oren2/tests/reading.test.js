// Reading mode: 🔊 on readable text, word-by-word highlighting, try-first auto-read, levels, parent setting.
// Speech is a stub that fires start / word boundaries / end, so the test is deterministic.
const { chromium } = require('playwright');
const L = require('./lib.js');
const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
const STUB = () => {
  window.__fast = false; window.__noFamily = true;
  try { localStorage.clear(); } catch (e) {}
  window.__spoken = []; window.__hl = [];
  let cur = null;
  const fire = (u, type, extra) => { const e = new SpeechSynthesisEvent(type, Object.assign({ utterance: u }, extra || {})); u.dispatchEvent(e); };
  const stub = {
    speaking: false, pending: false, paused: false, onvoiceschanged: null,
    getVoices: () => [],
    cancel() { if (cur) { const u = cur; cur = null; fire(u, 'end'); } },
    speak(u) {
      cur = u; window.__spoken.push(u.text);
      const starts = []; u.text.replace(/\S+/g, (m, o) => { starts.push(o); return m; });
      setTimeout(() => { if (cur !== u) return; fire(u, 'start');
        starts.forEach((ci, k) => setTimeout(() => { if (cur !== u) return; fire(u, 'boundary', { charIndex: ci, name: 'word' });
          /* sample right after the event, not on a later timer: under load a timer can run after the next word lit up */
          window.__hl.push([...document.querySelectorAll('.reading .rw')].findIndex(w => w.classList.contains('on'))); }, 40 * (k + 1)));
        setTimeout(() => { if (cur === u) { cur = null; fire(u, 'end'); } }, 40 * (starts.length + 2));
      }, 20);
    }
  };
  window.__busy = () => !!cur;
  Object.defineProperty(window, 'speechSynthesis', { value: stub, configurable: true });
};
(async () => {
  const b = await chromium.launch(); const ctx = await b.newContext(L.VIEWPORT); await ctx.addInitScript(STUB);
  const p = await ctx.newPage(); const errs = []; p.on('pageerror', e => errs.push(e.message));
  await p.goto(L.URL); await L.noCoach(p);
  await p.evaluate(() => { const O = window.OREN, T = window.TAL; O.save.story.intro = 1; T.S().prof = { an: 'cat', col: '#3a8fc4', love: 'art' }; });
  // 1. 🔊 on quiz question + sentence, cue at level 1
  await p.evaluate(() => window.TAL.ACT['read-sent'].run(() => {}));
  await p.waitForSelector('.tqc .qq .rdb');
  ok('🔊 on quiz question and sentence', await p.evaluate(() => !!document.querySelector('.tqc .qq .rdb') && !!document.querySelector('.tqc .sent .rdb')));
  ok('try-to-read cue at level 1', await p.locator('.rdcue').count() === 1);
  // 2. pressing 🔊 speaks the vocalized text (as full spelling) and lights the words in order, then clears
  /* the question is also read once by itself when the screen settles: let that reading finish before pressing 🔊, or the two overlap */
  await p.waitForFunction(() => window.__spoken.length >= 1 && !window.__busy(), null, { timeout: 8000 }).catch(() => {}); await L.sleep(150);
  await p.waitForFunction(() => !window.__busy(), null, { timeout: 3000 }).catch(() => {});
  await p.evaluate(() => { window.TAL.S().rd.lvl = 3; window.__hl = []; window.__spoken = []; document.querySelector('.tqc .qq .rdb').click(); });   /* level 3: no auto-read can cut in on the button's reading */
  await p.waitForFunction(() => window.__spoken.length >= 1);
  const sent = await p.evaluate(() => window.__spoken[0]);
  const words = await p.evaluate(() => [...document.querySelectorAll('.tqc .qq .rw')].map(w => w.textContent).join(' '));
  const expect = await p.evaluate(w => window.__fullSpell(w), words);
  ok('speaks the question text (full spelling of the vocalized words)', sent === expect, JSON.stringify([sent, expect]));
  await p.waitForFunction(() => !document.querySelector('.reading'), null, { timeout: 5000 });
  const hl = await p.evaluate(() => window.__hl);
  ok('words light up in order', hl.length > 1 && hl.every((v, k) => v === k), JSON.stringify(hl));
  ok('highlight cleared at the end', await p.evaluate(() => document.querySelectorAll('.rw.on').length === 0));
  // 3. level 1 reads by itself after the pause
  await p.evaluate(() => { window.TAL.S().rd.lvl = 1; });
  await p.evaluate(() => { window.__spoken = []; window.TAL.ACT['read-sent'].run(() => {}); });
  /* the instruction may be said at once; the sentence to read is said only after the wait */
  const sentSaid = () => p.evaluate(() => { const e = document.querySelector('#sTal .tqc .sent'); if (!e) return -1;
    /* compare letters only (no niqqud, punctuation or ו/י): the spoken text uses full spelling, the screen text uses the spelling with vowel marks */
    const N = t => t.replace(/[֑-ׇ]/g, '').replace(/[^א-ת]/g, '').replace(/[וי]/g, '');
    const w = N(window.TAL.plainHe(e.textContent).replace(/🔊/g, '').trim().split(/\s+/).slice(0, 2).join(' '));
    return window.__spoken.filter(t => N(t).startsWith(w)).length; });
  await L.sleep(1500); const early = await sentSaid();
  let late = await sentSaid(); for (let k = 0; k < 40 && late < 1; k++) { await L.sleep(250); late = await sentSaid(); }   /* wait for the condition (max 10 s), not a fixed sleep */
  ok('level 1: waits, then reads by itself', early === 0 && late >= 1, `${early} → ${late}` + (late < 1 ? ' ' + JSON.stringify(await p.evaluate(() => ({ s: window.__spoken, rd: window.TAL.S().rd, sent: (document.querySelector('#sTal .tqc .sent') || {}).textContent }))) : ''));
  // 4. level 3 never reads by itself
  await p.evaluate(() => { window.TAL.S().rd.lvl = 3; window.__spoken = []; window.TAL.ACT['read-sent'].run(() => {}); });
  await L.sleep(4000);
  ok('level 3: no auto-read, no cue', await sentSaid() === 0 && await p.evaluate(() => !document.querySelector('.rdcue')));
  // 5. answering correctly without hearing counts as "solo" and moves him up a level
  await p.evaluate(() => { const T = window.TAL; T.S().rd = { lvl: 1, solo: 24 }; T.ACT['read-sent'].run(() => {}); });
  await p.waitForSelector('.tqc .qq .rdb');
  await p.waitForFunction(() => !(window.OREN.tapTooSoon && window.OREN.tapTooSoon()), null, { polling: 50 }); await p.evaluate(() => { const q = window.__quiz; q.wrap.querySelector('.chs').children[q.ans].click(); });   /* #436: taps in the first 400 ms of a new question are ignored */
  const rd = await p.evaluate(() => window.TAL.S().rd);
  ok('solo answer counted, level goes up 1 → 2', rd.solo === 25 && rd.lvl === 2, JSON.stringify(rd));
  // after hearing the question, a correct answer is not solo
  await p.evaluate(() => { window.TAL.ACT['read-sent'].run(() => {}); });
  await p.waitForSelector('.tqc .qq .rdb');
  await p.evaluate(() => document.querySelector('.tqc .qq .rdb').click()); await L.sleep(100);
  await p.waitForFunction(() => !(window.OREN.tapTooSoon && window.OREN.tapTooSoon()), null, { polling: 50 }); await p.evaluate(() => { const q = window.__quiz; q.wrap.querySelector('.chs').children[q.ans].click(); });   /* #436: taps in the first 400 ms of a new question are ignored */
  ok('heard first → not solo', await p.evaluate(() => window.TAL.S().rd.solo === 25));
  // 6. stories (G4): no per-line 🔊, one 🔊 "read to me" that reads line by line
  await p.evaluate(() => window.TAL.ACT['story-0'].run(() => {}));
  await p.waitForSelector('#sTal .sl'); await L.sleep(100);
  ok('G4 story: no per-line 🔊', await p.evaluate(() => document.querySelectorAll('#sTal .sl').length > 0 && document.querySelectorAll('#sTal .sl .rdb').length === 0));
  await p.evaluate(() => { window.__spoken = []; document.querySelector('#sTal .strd').click(); });
  await p.waitForFunction(() => window.__spoken.length >= 2, null, { timeout: 8000 });
  ok('"read to me" goes line by line', await p.evaluate(() => window.__spoken.length >= 2));
  // 7. home bubble has 🔊
  await p.evaluate(() => window.OREN.showMap()); await L.sleep(400);
  ok('🔊 on the home bubble', await p.locator('#sHome .hbub2 .rdb').count() === 1);
  // 8. the parent's reading setting is "עזרה בקריאה" (#613, tests/readhelp.test.js); the sentence level still moves by itself
  const wordPrompts = await p.evaluate(() => {
    const O = window.OREN, T = window.TAL;
    T.S().rd.lvl = 3;
    const results = [];
    for (const mode of ['try', 'alone', 'read']) {
      O.save.set.rh = { m: mode };
      for (const [word, full] of [['צִפּוֹר', 'ציפור'], ['מִטָּה', 'מיטה']]) {
        T.quiz({ id: 'read-wp', title: 'אֵיזוֹ תְּמוּנָה?', bg: 'city', back: () => {}, n: 1, gen: () => ({
          pr: `<div class="bigw">${word}</div><div class="qq">אֵיזוֹ תְּמוּנָה מַתְאִימָה לַמִּלָּה?</div>`,
          opts: ['🐦', '🛏️'], ans: word === 'צִפּוֹר' ? 0 : 1, cls: 'picb', key: word
        }) });
        results.push({ mode, full, bare: T.plainHe(word), said: window.__fullSpell(O.sayNow) });
      }
    }
    return results;
  });
  for (const { mode, full, bare, said } of wordPrompts) {
    ok(`#6026 ${mode}: initial prompt for ${full}`, said.includes('איזו תמונה מתאימה למילה?') &&
      (mode === 'read' ? said === full + ' איזו תמונה מתאימה למילה?' : !said.includes(full) && !said.includes(bare)), said);   /* #6112 read to him: the word exactly once, then the question */
  }
  for (const kind of ['word', 'sentence']) {
    for (const mode of ['alone', 'try', 'read']) {
      const state = await p.evaluate(async ({ kind, mode }) => {
        const O = window.OREN, T = window.TAL, word = kind === 'word';
        const text = word ? 'צִפּוֹר' : 'הַצִּפּוֹר עָפָה';
        const cls = word ? 'bigw' : 'sent';
        const id = word ? 'read-wp' : 'read-sent';
        O.hush();
        O.save.set.rh = { m: mode };
        T.S().rd.lvl = 3; // no delayed reading while testing the manual button
        T.quiz({ id, title: 'x', bg: 'city', back: () => {}, n: 1, gen: () => ({
          pr: `<div class="${cls}">${text}</div><div class="qq">אֵיזוֹ תְּמוּנָה מַתְאִימָה?</div>`,
          opts: ['🐦', '🛏️', '🐱'], ans: 0, cls: 'picb', key: 'speaker-' + mode
        }) });
        const card = window.__quiz.wrap;
        const button = () => card.querySelector('.' + cls + ' .rdb');
        const visible = () => !!button()?.offsetParent;
        const before = visible();
        while (O.tapTooSoon()) await new Promise(resolve => setTimeout(resolve, 30));
        card.querySelectorAll('.chs .chb')[1].click();
        const after = visible();
        let spoken = '';
        if (after) {
          const say = O.say;
          try { O.say = line => { spoken = line; }; button().click(); }
          finally { O.say = say; T.readStop(); }
        }
        return { before, after, spoken, text };
      }, { kind, mode });
      const before = kind === 'sentence' && mode !== 'alone';
      const after = kind === 'sentence' || mode === 'alone';
      ok(`#6207 ${kind}, ${mode}: speaker before and after a wrong answer`,
        state.before === before && state.after === after && state.spoken === (after ? state.text : ''), JSON.stringify(state));
    }
  }
  for (const mode of ['alone', 'try']) {
    const line = await p.evaluate(mode => {
      const O = window.OREN, T = window.TAL;
      O.save.set.rh = { m: mode };
      T.quiz({ id: 'story-0', title: 'x', bg: 'city', back: () => {}, n: 1, gen: () => ({
        pr: '<div class="sent">מִי עָף?</div>', opts: ['ציפור', 'חתול'], ans: 0, key: 'story-answers-' + mode
      }) });
      return O.sayNow;
    }, mode);
    ok(`#6207 story, ${mode}: spoken answers start without a stray period`, line === 'ציפור, חתול', line);
  }
  // #6105 every bank word, sentence and story question through the real quiz: the text to read is not said, the rest of the question is said whole
  const cut = await p.evaluate(() => {
    const O = window.OREN, T = window.TAL, R = window.READBANK2, ASK = 'איזו תמונה מתאימה למילה?', q0 = T.quiz;
    window.__fast = true; let key = 0;   /* no screen-change animation: 600 questions in ~2 s */
    const flat = s => window.__fullSpell(s).replace(/[^א-ת0-9]+/g, ' ').trim();
    /* one question; its answers are pictures, so sayNow is the question alone */
    const said = (id, q) => { T.quiz({ id, title: 'x', bg: 'city', back: () => {}, n: 1, gen: () => Object.assign({ opts: ['🐦', '🛏️'], ans: 0, cls: 'picb', key: 'w' + key++ }, q) }); return O.sayNow; };
    /* the real "picture for the word" question, with its word swapped for each word of the bank */
    let real = null; T.quiz = o => { for (let i = 0; i < 20 && !(real && /class="bigw"/.test(real.pr)); i++) real = o.gen(9); }; try { window.TAL.ACT['read-wp'].run(() => {}); } finally { T.quiz = q0; }
    const words = [...new Set([...R.words, ...T.WORDS].map(w => w.w))], bad = [], S = R.sentences, st = R.stories.flatMap(x => x.q.map(q => q[1])), old = T.STORIES.flatMap(x => x.q.map(q => q[0]));
    O.save.set.rh = { m: 'alone' }; said('read-wp', { pr: real.pr });   /* takes the goal line of the mission opened above */
    for (const w of words) { const s = window.__fullSpell(said('rb2-wp-1', { pr: real.pr.replace(/(<div class="bigw">)[^<]*/, (m, a) => a + w) })); if (s !== ASK) bad.push(w + ' -> ' + s); }
    for (const x of S) { const s = flat(said('rb2-sent-1', { pr: `<div class="sent">${x.t}</div><div class="qq">${x.q}</div>`, say: T.spk(x.q) })); if (s !== flat(x.q)) bad.push(x.t + ' -> ' + s); }
    /* in a story the question itself is the text to read: nothing of it is said */
    for (const x of st) { const s = flat(said('rb2-st-1', { pr: `<div class="sent">${x}</div>`, say: T.spk(x) })); if (s) bad.push(x + ' (story) -> ' + s); }
    for (const x of old) { const s = flat(said('story-0', { pr: `<div class="sent">${x}</div>` })); if (s) bad.push(x + ' (story) -> ' + s); }
    const named = ['try', 'alone'].flatMap(m => { O.save.set.rh = { m }; return ['אִי', 'תְּמוּנָה'].map(w => [m, w, window.__fullSpell(said('read-wp', { pr: `<div class="bigw">${w}</div><div class="qq">אֵיזוֹ תְּמוּנָה מַתְאִימָה לַמִּלָּה?</div>` }))]); });
    /* the story line before the question keeps its own words too */
    O.save.set.rh = { m: 'alone' }; window.FRIEND.goal('נִמְצָא אִי בַּיָּם.'); const lead = window.__fullSpell(said('read-wp', { pr: '<div class="bigw">אִי</div><div class="qq">אֵיזוֹ תְּמוּנָה מַתְאִימָה לַמִּלָּה?</div>' }));
    /* #6112 read to him: the same walk; the text to read is said exactly once, before its question (with and without the question's own say), a story question once.
       At every step of taking the nikud away (0 = full nikud, last = the bank's own plain spelling) */
    const twice = [], stP = R.stories.flatMap(x => x.q.map(q => [q[1], q[2]])), th = T.S().th = T.S().th || window.THINK.blankTh(), nk0 = th.nk, shown = [];
    /* compare without the vowel letters: the plain spelling on the screen and the full spelling of the voice may differ in them */
    const bone = s => flat(s).replace(/[וי]/g, ''), once = (what, s, want) => { if (bone(s) !== bone(want)) twice.push(what + ' -> ' + flat(s)); };
    O.save.set.rh = { m: 'read' };
    for (const w of words) { const s = window.__fullSpell(said('rb2-wp-1', { pr: real.pr.replace(/(<div class="bigw">)[^<]*/, (m, a) => a + w) })); if (s !== window.__fullSpell(w) + ' ' + ASK) twice.push(w + ' -> ' + s); }
    for (const nik of [0, 1, 2, 3]) { th.nk = nik; const N = T.nikudText; shown.push(N(S[0].t, S[0].p));
      for (const x of S) { const pr = `<div class="sent">${N(x.t, x.p)}</div><div class="qq">${N(x.q, x.qp, 1)}</div>`;
        once(x.t + ' (say, nikud step ' + nik + ')', said('rb2-sent-1', { pr, say: T.spk(x.q) }), x.t + ' ' + x.q); once(x.t + ' (nikud step ' + nik + ')', said('read-sent', { pr }), x.t + ' ' + x.q); }
      for (const [q, qp] of stP) once(q + ' (story, nikud step ' + nik + ')', said('rb2-st-1', { pr: `<div class="sent">${N(q, qp, 1)}</div>`, say: T.spk(q) }), q); }
    th.nk = nk0;
    for (const x of old) once(x + ' (story)', said('story-0', { pr: `<div class="sent">${x}</div>` }), x);
    /* #6157 tries first + reads alone, at every step of taking the nikud away: nothing of a story question is said when it appears (the screen may show the bank's plain spelling),
       a story line before it stays whole, and a sentence's own question is still said whole */
    const told = [], leads = [], NIK = [0, 1, 2, 3], stShown = NIK.map(nik => { th.nk = nik; return stP.map(([q, qp]) => T.nikudText(q, qp, 1)).join('|'); });
    for (const m of ['try', 'alone']) { O.save.set.rh = { m };
      for (const nik of NIK) { th.nk = nik; const N = T.nikudText, at = ' (' + m + ', nikud step ' + nik + ')';
        const ask = ([q, qp]) => said('rb2-st-1', { pr: `<div class="sent">${N(q, qp, 1)}</div>`, say: T.spk(q) });
        for (const x of stP) { const s = flat(ask(x)); if (s) told.push(x[0] + at + ' -> ' + s); }
        for (const x of old) { const s = flat(said('story-0', { pr: `<div class="sent">${x}</div>` })); if (s) told.push(x + at + ' -> ' + s); }
        for (const x of S) { const s = flat(said('rb2-sent-1', { pr: `<div class="sent">${N(x.t, x.p)}</div><div class="qq">${N(x.q, x.qp, 1)}</div>`, say: T.spk(x.q) })); if (s !== flat(x.q)) told.push(x.t + ' (sentence)' + at + ' -> ' + s); }
        window.FRIEND.goal('נִמְצָא אִי בַּיָּם.'); leads.push([m, nik, flat(ask(stP.find(x => /רִאשׁוֹן/.test(x[0]))))]); } }
    th.nk = nk0;
    O.save.set.rh = { m: 'read' };   /* a spoken line that holds only the instruction: letters or a word of it are not the word to read */
    const own = ['אִי', 'תְּמוּנָה'].map(w => [window.__fullSpell(w), window.__fullSpell(said('read-wp', { pr: `<div class="bigw">${w}</div><div class="qq">אֵיזוֹ תְּמוּנָה מַתְאִימָה לַמִּלָּה?</div>`, say: 'אֵיזוֹ תְּמוּנָה מַתְאִימָה לַמִּלָּה?' }))]);
    /* #6559 the first question of a round: the goal line, then the sentence, then its question, with and without the question's own say */
    const X = S[0], order = [true, false].map(say => { window.FRIEND.goal('נִמְצָא אִי בַּיָּם.');
      const s = bone(said('rb2-sent-1', Object.assign({ pr: `<div class="sent">${X.t}</div><div class="qq">${X.q}</div>` }, say ? { say: T.spk(X.q) } : {}))); return [say, s === bone('נִמְצָא אִי בַּיָּם. ' + X.t + ' ' + X.q), s]; });
    window.__fast = false; return { order, ASK, bad, named, lead, twice, own, shown, told, leads, stShown, n:[words.length, S.length, st.length, old.length] };
  });
  for (const [say, right, s] of cut.order) ok(`#6559 read: the first question ${say ? 'with' : 'without'} its own say: goal, sentence, question`, right, s);
  for (const [w, s] of cut.own) ok(`#6112 read: with a spoken line that holds only the instruction, ${w} is still said, once`, s === w + ' ' + cut.ASK, s);
  ok('#6112 read: every bank word, sentence and story question is said exactly once, before its question', new Set(cut.shown).size > 2 && !cut.twice.length, JSON.stringify(cut.shown) + ' | ' + cut.twice.length + ' broken: ' + cut.twice.join(' | '));
  ok('#6157 try + alone, every nikud step: no story question is said when it appears, and a sentence keeps its whole question', new Set(cut.stShown).size > 1 && !cut.told.length, new Set(cut.stShown).size + ' spellings shown | ' + cut.told.length + ' broken: ' + cut.told.join(' | '));
  ok('#6157 try + alone, every nikud step: a story line before a story question is said whole, without the question', cut.leads.length === 8 && cut.leads.every(x => x[2] === 'נמצא אי בים'), JSON.stringify(cut.leads));
  for (const [m, w, s] of cut.named) ok(`#6105 ${m}: the word ${w} is not said and the question is whole`, s === cut.ASK, s);
  ok('#6105 every bank word and sentence: not said, the rest of the question whole', cut.n.every(x => x > 20) && !cut.bad.length, cut.n + ' | ' + cut.bad.length + ' broken: ' + cut.bad.join(' | '));
  ok('#6105 a story line before the question keeps its words', cut.lead.includes('נמצא אי בים') && cut.lead.endsWith(cut.ASK), cut.lead);
  // #6157 a story question shown without nikud: "tries first" says nothing, then reads it after the wait; "reads alone" never reads it, its 🔊 comes only after a wrong answer
  const plainQ = m => p.evaluate(async m => { const O = window.OREN, T = window.TAL, th = T.S().th, nk0 = th.nk, rd0 = T.S().rd, wait = ms => new Promise(r => setTimeout(r, ms));
    const flat = s => window.__fullSpell(s).replace(/[^א-ת]+/g, ' ').replace(/[וי]/g, '').trim(), q = window.READBANK2.stories.flatMap(x => x.q).find(x => /רִאשׁוֹן/.test(x[1]));
    O.hush(); O.save.set.rh = { m }; T.S().rd = { lvl: 1, solo: 0 }; th.nk = 3; window.__fast = true; window.__spoken = [];
    T.quiz({ id: 'rb2-st-1', title: 'x', bg: 'city', back: () => {}, n: 1, gen: () => ({ pr: `<div class="sent">${T.nikudText(q[1], q[2], 1)}</div>`, say: T.spk(q[1]), opts: ['🐦', '🛏️'], ans: 0, cls: 'picb', key: 'plain-' + m }) }); window.__fast = false;   /* the wait was set on the fast clock (~0.2 s); the voice itself speaks only on the normal one */
    const sent = document.querySelector('#sTal .tqc .sent'), btn = () => sent.querySelector('.rdb').offsetParent !== null, r = { shown: sent.textContent, want: flat(q[2]), now: flat(O.sayNow || ''), btn0: btn() };
    const has = () => window.__spoken.some(t => flat(t).includes(r.want));
    for (let k = 0; k < (m === 'try' ? 60 : 15) && !has(); k++) await wait(50); r.later = has();
    while (O.tapTooSoon && O.tapTooSoon()) await wait(30);
    [...window.__quiz.wrap.querySelectorAll('.chs .chb')][1].click(); await wait(60); r.btn1 = btn();
    O.hush(); T.readStop(); th.nk = nk0; T.S().rd = rd0; delete O.save.set.rh; window.__fast = false; return r; }, m);
  const pt = await plainQ('try'), pa = await plainQ('alone');
  ok('#6157 try: a story question without nikud is not said at first, and is read after the wait', !/[֑-ׇ]/.test(pt.shown) && !pt.now && pt.later, JSON.stringify(pt));
  ok('#6157 alone: a story question without nikud is never read by itself, its 🔊 comes only after a wrong answer', !/[֑-ׇ]/.test(pa.shown) && !pa.now && !pa.later && !pa.btn0 && pa.btn1, JSON.stringify(pa));
  ok('no JS errors', !errs.length, errs.slice(0, 3).join(' | '));
  await stories(b);
  await ownWords(b);
  L.finish('reading', res); await b.close();
})();

/* ---------- #355 stories: buttons never cover the text, story <-> questions, read first / listen later, day log ---------- */
async function stories(b) {
  const open = async vp => { const ctx = await b.newContext(vp); await ctx.addInitScript(() => { window.__fast = true; window.__noFamily = true; });
    const p = await ctx.newPage(); const errs = []; p.on('pageerror', e => errs.push(e.message)); await p.goto(L.URL); await p.evaluate(() => localStorage.clear()); await p.reload(); await L.noCoach(p);
    await p.evaluate(() => { const O = window.OREN, T = window.TAL; O.save.story.intro = 1; T.S().prof = { an: 'cat', col: '#3a8fc4', love: 'art' }; O.persist(); }); return { ctx, p, errs }; };
  /* story k of the bank at a forced story level (null = the real level) */
  const run = (p, k, lv) => p.evaluate(([k, lv]) => { const R = window.READBANK2; R.levelHook = lv ? () => lv : null; window.__rb2run.story(() => {}, k); }, [k, lv]);
  const vis = async p => { await L.sleep(150); return p.evaluate(() => { const pg = [...document.querySelectorAll('#sTal .story')].pop(); const rd = [...document.querySelectorAll('#sTal .strd')].pop();
    return { line: !!pg && !pg.classList.contains('noline'), all: !!rd && !rd.hidden && rd.offsetParent !== null }; }); };   /* line help = a tap on a line reads it */
  const toQ = p => p.evaluate(() => document.querySelector('#sTal .stgo').click());
  /* 100 ms is enough only because this part runs __fast (the 400 ms tap guard is D(400) = 27 ms); without __fast wait 450 ms */
  const wrongTap = async p => { await L.sleep(100); return p.evaluate(() => { const q = window.__quiz; const bs = [...q.wrap.querySelectorAll('.chs .chb')]; const w = bs.find((x, k) => k !== q.ans); w.click(); return bs.indexOf(w); }); };   /* #436: taps in the first 400 ms of a new question are ignored */
  // 1. buttons under the last line, never over the text, before and after scrolling (laptop and phone)
  for (const [nm, vp] of [['1366x768', { viewport: { width: 1366, height: 768 } }], ['390x844', { viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true }]]) {
    const { ctx, p, errs } = await open(vp);
    const k = await p.evaluate(() => { const S = window.READBANK2.stories; return S.reduce((m, s, i) => s.s.length > S[m].s.length ? i : m, 0); });
    await run(p, k, 1); await p.waitForFunction(() => { const r = document.querySelector('#sTal .strd'); return r && !r.hidden; });
    const overlap = () => p.evaluate(() => { const bs = [...document.querySelectorAll('#sTal .strow .bigbtn')].filter(x => !x.hidden).map(x => x.getBoundingClientRect());
      const ls = [...document.querySelectorAll('#sTal .sl')].map(x => x.getBoundingClientRect());
      const hit = bs.some(a => ls.some(l => a.left < l.right && a.right > l.left && a.top < l.bottom && a.bottom > l.top));
      return { hit, nb: bs.length, below: bs.every(a => a.top >= ls[ls.length - 1].bottom - 1) }; });
    const o1 = await overlap();
    await p.evaluate(() => { const s = document.querySelector('#sTal'); s.scrollTop = s.scrollHeight / 2; window.scrollTo(0, document.body.scrollHeight / 2); }); await L.sleep(100); const o2 = await overlap();
    await p.evaluate(() => { const s = document.querySelector('#sTal'); s.scrollTop = s.scrollHeight; window.scrollTo(0, document.body.scrollHeight); }); await L.sleep(100); const o3 = await overlap();
    ok(`stories ${nm}: the buttons cover no story line, before and after scrolling`, [o1, o2, o3].every(o => !o.hit && o.nb === 2 && o.below), JSON.stringify([o1, o2, o3]));
    ok(`stories ${nm}: no JS errors`, !errs.length, errs.slice(0, 3).join(' | ')); await ctx.close();
  }
  const { ctx, p, errs } = await open(L.VIEWPORT);
  // 2. story -> question 1 -> story -> back to question 1: same question, the wrong answer stays marked
  await run(p, 0, 1); await toQ(p);
  const q0 = await p.evaluate(() => ({ i: window.__quiz.i, t: document.querySelector('#sTal .tqc').textContent }));
  const wi = await wrongTap(p);
  ok('question screen: one "📖 to the story" button', await p.evaluate(() => { const b = document.querySelectorAll('#sTal .qside'); return b.length === 1 && /לַסִּפּוּר/.test(b[0].textContent); }));
  await p.evaluate(() => document.querySelector('#sTal .qside').click());
  const pk = await p.evaluate(() => ({ story: !!document.querySelector('#sTal .stpeek .story .sl'), qHidden: window.__quiz.wrap.hidden, rd: !!document.querySelector('#sTal .stpeek .strd'), back: [...document.querySelectorAll('#sTal .stpeek .stback')].map(x => x.textContent.trim()) }));
  ok('📖 opens the story (text + read to me) with one button back to the question', pk.story && pk.qHidden && pk.rd && pk.back.length === 1 && /הַמְשֵׁךְ/.test(pk.back[0]), JSON.stringify(pk));
  await p.evaluate(() => document.querySelector('#sTal .stback').click());
  const q1 = await p.evaluate(wi => ({ i: window.__quiz.i, t: document.querySelector('#sTal .tqc').textContent, shown: !window.__quiz.wrap.hidden, peek: !!document.querySelector('.stpeek'),
    bad: window.__quiz.wrap.querySelectorAll('.chs .chb')[wi].classList.contains('bad') && window.__quiz.wrap.querySelectorAll('.chs .chb')[wi].disabled }), wi);
  ok('back to question 1: same question, the answers kept', q1.i === 0 && q0.i === 0 && q1.t === q0.t && q1.shown && !q1.peek && q1.bad, JSON.stringify({ q0, q1 }));
  // 3. read first, listen later: the 3 bands of the one table
  const H = await p.evaluate(() => window.TAL.READ_HELP.map(x => [x.band, x.to, x.line, x.all]));
  ok('one table of read-aloud help: low / mid / top', H.length === 3 && H.map(x => x[0]).join() === 'low,mid,top', JSON.stringify(H));
  const fast = s => Math.ceil(s * 1000 / 15) + 200;   /* D(): __fast runs the clock 15x */
  const band = async (lv, wait) => { await run(p, 0, lv); const a = await vis(p); await L.sleep(wait); const b2 = await vis(p);
    await run(p, 0, lv); await toQ(p); await wrongTap(p); await p.evaluate(() => document.querySelector('#sTal .qside').click()); const c = await vis(p); return [a, b2, c]; };
  const say = await (async () => { await run(p, 0, 1); return p.evaluate(() => ({ now: window.OREN.sayNow, fr: window.FRIEND.last })); })();
  ok('story opens with the friend: "first we try to read alone!"', /לבד/.test((say.now || '').replace(/[֑-ׇ]/g, '')) && /קוֹדֶם נְנַסֶּה לִקְרֹא לְבַד/.test(say.fr), JSON.stringify(say));
  let r = await band(1, fast(10));
  ok('low level: tapping a line reads it at once, "read to me" only after ~10 s', r[0].line && !r[0].all && r[1].line && r[1].all, JSON.stringify(r));
  r = await band(3, fast(25));
  ok('middle level: both hidden, both after ~25 s', !r[0].line && !r[0].all && r[1].line && r[1].all, JSON.stringify(r));
  ok('middle level: both at once after a wrong answer', r[2].line && r[2].all, JSON.stringify(r));
  r = await band(5, fast(25));
  ok('top level: no read to me at all; tapping a line reads it only after a wrong answer', !r[0].line && !r[0].all && !r[1].line && !r[1].all && r[2].line && !r[2].all, JSON.stringify(r));
  // 4. day log: read alone / listened, the level and the goal; only stories read alone move the level up
  const finish = () => p.evaluate(async () => { await new Promise(r => setTimeout(r, 100)); for (let k = 0; k < 3; k++) { const q = window.__quiz; q.wrap.querySelector('.chs').children[q.ans].click(); await new Promise(r => setTimeout(r, 250)); } });
  const lv1 = await p.evaluate(() => window.READBANK2.stories.filter(s => s.lv === 1).map(s => s.id));
  await p.evaluate(() => { const T = window.TAL; T.S().tl = {}; window.OREN.realSave.alog = {}; });
  for (const k of lv1.slice(0, 2)) { await run(p, k, null); await p.evaluate(() => document.querySelector('#sTal .strd').click()); await toQ(p); await finish(); }
  const lvL = await p.evaluate(() => window.READBANK2.level('story'));
  for (const k of lv1.slice(2, 4)) { await run(p, k, null); await toQ(p); await finish(); }
  const lvA = await p.evaluate(() => window.READBANK2.level('story'));
  ok('listened stories keep the level; stories read alone move it up', lvL === 1 && lvA === 2, `${lvL} → ${lvA}`);
  const lg = await p.evaluate(() => { const O = window.OREN; return (O.realSave.alog[O.today()].e || []).filter(e => e[1] === 'story-new' && e[6] === 'c').map(e => e[7]); });
  ok('day log: each story line has its goal, level and read alone / listened', lg.length === 4 && lg.every(x => x && x.t && x.g && x.lv === 1) && lg.map(x => x.r).join() === 'l,l,a,a', JSON.stringify(lg));
  await p.evaluate(() => window.TAL.parentPanel('day')); await L.sleep(300);
  const rows = await p.evaluate(() => [...document.querySelectorAll('.dllog .dlrow.dl-c')].map(x => x.textContent));
  ok('parent day log shows the story name, its goal, read alone / listened and the level', rows.length === 4 && rows.every(t => /🎯/.test(t) && /רמה 1/.test(t)) && rows.filter(t => /קרא לבד/.test(t)).length === 2 && rows.filter(t => /האזין/.test(t)).length === 2, JSON.stringify(rows));
  await words420(p, run);
  await chapters731(p);
  await mission731(p);
  ok('stories: no JS errors', !errs.length, errs.slice(0, 3).join(' | '));
  await ctx.close();
  await gate1075(b);
  await why2389(b);
}

/* ---------- #1075: a light read gate before the questions (every story), and varied "what happened first?" / "why?" wording ---------- */
/* ---------- #2389: the story's why-question jumps back to the sentence that answers it ---------- */
async function why2389(b) {
  const ctx = await b.newContext(L.VIEWPORT); await ctx.addInitScript(() => { window.__fast = true; window.__noFamily = true; });
  const p = await ctx.newPage(); await p.goto(L.URL); await p.evaluate(() => localStorage.clear()); await p.reload(); await L.noCoach(p);
  await p.evaluate(() => { const O = window.OREN, T = window.TAL; O.save.story.intro = 1; T.S().prof = { an: 'cat', col: '#3a8fc4', love: 'art' }; O.persist(); });
  /* every story with a why-question (the bedtime stories, the extra ones, the story bank): the first one finds a sentence of the story that shares a word with the right answer */
  const A = await p.evaluate(() => { const T = window.TAL, R = window.READBANK2, G = window.GAPS, all = [];
    T.STORIES.forEach((s, i) => all.push({ n: 'a' + i, L: s.s, q: s.q.map(x => [x[0], x[1], -1]) })); (G.STORIES || []).forEach((s, i) => all.push({ n: 'g' + i, L: s.s, q: s.q.map(x => [x[0], x[1], -1]) }));
    R.stories.forEach((s, i) => all.push({ n: 'b' + i, L: s.s, q: s.q.map(x => [x[1], x[3], x[5] >= 0 ? x[5] : -1]) }));
    const bad = [], tot = { why: 0 }; all.forEach(s => { const k = s.q.findIndex(x => T.isWhy(x[0])); if (k < 0) return; tot.why++; const j = s.q[k][2] >= 0 ? s.q[k][2] : T.whyJump(s.L, s.q[k][1]); if (!(j >= 0 && j < s.L.length)) bad.push(s.n); });
    return { total: all.length, why: tot.why, bad }; });
  ok('#2389 every story with a why-question (' + A.why + ' of ' + A.total + ') has an answering sentence to jump to', A.why >= 30 && A.bad.length === 0, JSON.stringify(A.bad));
  const E = await p.evaluate(() => { const T = window.TAL; return [T.whyJump(['הָיָה שֶׁמֶשׁ.', 'הַדָּג פָּתַח פֶּה.', 'הַבּוּעָה עָלְתָה כִּי אֲוִיר קַל.'], 'כִּי אֲוִיר קַל מִמַּיִם'), T.whyJump(['אֶחָד', 'שְׁנַיִם'], 'כִּי הַדָּג'), T.isWhy('<span>לָמָּה</span> זֶה?'), T.isWhy('מָה זֶה?')]; });
  ok('#2389 whyJump picks the sentence sharing the answer\'s words, -1 when none does; isWhy sees only "why"', E[0] === 2 && E[1] === -1 && E[2] === true && E[3] === false, JSON.stringify(E));
  /* the real screen: the why-question of a story, once; its 📖 opens the story with exactly that sentence lit (and the other questions open it unlit) */
  const R = await p.evaluate(() => { window.READBANK2.levelHook = null; const i = window.READBANK2.stories.findIndex(s => s.q.some(q => /^(לָמָּה|מַדּוּעַ) /.test(q[1]))); window.__rb2run.story(() => {}, i);
    for (let c = 0; c < 8; c++) { const g = document.querySelector('#sTal .stgo'); if (!g) break; g.click(); } return i; });
  await L.sleep(300);
  const res = { lit: null, other: null, whyN: 0 };
  for (let k = 0; k < 12; k++) {
    const st = await p.evaluate(() => { const q = window.__quiz; if (!q || !q.wrap.isConnected) return null; const t = ((q.wrap.querySelector('.sent') || {}).textContent || '').replace('🔊', ''); return { i: q.i, why: window.TAL.isWhy(t) }; });
    if (!st) break;
    const side = await p.evaluate(() => { const bt = document.querySelector('#sTal .qside'); if (!bt) return null; bt.click(); const pk = document.querySelector('#sTal .stpeek'); const r = { lit: [...pk.querySelectorAll('.sl.cur')].map(x => +x.dataset.i), n: pk.querySelectorAll('.sl').length }; pk.querySelector('.stback').click(); return r; });
    if (st.why) { if (!res.whyN++) res.lit = side && side.lit; } else if (res.other === null) res.other = side && side.lit;
    await p.evaluate(() => { const q = window.__quiz, c = q && q.wrap.querySelector('.chs'); if (c && c.children[q.ans]) c.children[q.ans].click(); });
    await L.sleep(500);
  }
  const want = await p.evaluate(i => { const T = window.TAL, s = window.READBANK2.stories[i], k = s.q.findIndex(q => T.isWhy(q[1])); return s.q[k][5] >= 0 ? s.q[k][5] : T.whyJump(s.s, s.q[k][3]); }, R);
  ok('#2389 the why-question\'s 📖 lights exactly the answering sentence (once per story), other questions open the story unlit', res.whyN >= 1 && res.lit && res.lit.length === 1 && res.lit[0] === want && res.other && res.other.length === 0, JSON.stringify({ res, want }));
  await ctx.close();
}
async function gate1075(b) {
  const W = require('./walk');
  const ctx = await b.newContext(L.VIEWPORT); await ctx.addInitScript(() => { window.__fast = true; window.__storyGate = true; window.__noFamily = true; window.__trial = { 'story-gate': true }; });
  const p = await ctx.newPage(); await p.goto(L.URL); await p.evaluate(() => localStorage.clear()); await p.reload(); await L.noCoach(p);
  await p.evaluate(() => { const O = window.OREN, T = window.TAL; O.save.story.intro = 1; T.S().prof = { an: 'cat', col: '#3a8fc4', love: 'art' }; O.persist(); });
  const n1 = await p.evaluate(() => window.TAL.STORIES.length), n2 = await p.evaluate(() => window.READBANK2.stories.length);
  /* #1736 the gate is 200 ms in a __fast page: open the story, walk its chapters and read the gate in ONE evaluate (no timer can run in between, so a slow machine cannot open the gate before it is read), then poll until it opens */
  const open = i => p.evaluate(i => { window.READBANK2.levelHook = null; i < window.TAL.STORIES.length ? window.TAL.readStory(i, () => {}) : window.__rb2run.story(() => {}, i - window.TAL.STORIES.length);
    for (let c = 0; c < 8; c++) { const g = document.querySelector('#sTal .stgo'); if (!g || g.classList.contains('gated')) break; g.click(); }
    const g = document.querySelector('#sTal .stgo'); window.__g0 = g ? { gated: g.classList.contains('gated'), hid: g.hidden } : null; }, i);
  const w = await W.walkScreens(Array.from({ length: n1 + n2 }, (_, i) => i), async i => { await open(i); },
    async i => { const st = await p.evaluate(() => window.__g0);
      if (!st) return 'no way to the questions'; if (!st.gated || !st.hid) return 'the questions open at once';
      let st2 = false; for (let k = 0; k < 50 && !st2; k++) { await L.sleep(100); st2 = await p.evaluate(() => { const g = document.querySelector('#sTal .stgo'); return !!(g && !g.hidden && !g.classList.contains('gated')); }); } return st2 ? true : 'the gate never opens'; });
  ok('#745 every story (' + (n1 + n2) + '): no way to the questions before the short read gate, and it opens after', w.broken.length === 0 && w.total === n1 + n2 && n2 >= 30, w.broken.join(', '));
  const Q = await p.evaluate(() => { const S = window.READBANK2.stories, seq = new Set(), why = new Set(); S.forEach(s => s.q.forEach(q => { if (q[0] === 'seq') seq.add(q[1]); if (/^(לָמָּה|מַדּוּעַ) /.test(q[1])) why.add(q[1].split(' ')[0]); }));
    const al = S.every(s => s.q.every(q => q[1].split(' ').length === q[2].split(' ').length)); return { seq: seq.size, why: why.size, al }; });
  ok('#1075 "what happened first?" has 3 wordings and "why?" 2, plain twins aligned', Q.seq === 3 && Q.why === 2 && Q.al, JSON.stringify(Q));
  /* #1457 the order question compares the three choices on screen ("which of these happened first?"): no wording says "the first thing in the story" or "before everyone" (the answer is often not the story's first line), and every wording is also in the voice list (spoken like the other questions) */
  const Q2 = await p.evaluate(() => { const R = window.READBANK2, W = new Map(); R.stories.forEach(s => s.q.forEach(q => { if (q[0] === 'seq') W.set(q[1], q[2]); })); const sp = new Set(R.speakList ? R.speakList() : []);
    return { ws: [...W.keys()], plain: [...W.values()], spoken: R.speakList ? [...W.keys()].every(x => sp.has(x)) : null }; });
  ok('#1457 every "first" wording points at the shown choices ("these") and none says first-in-the-story / before-everyone, spoken like the others', Q2.ws.length === 3 && Q2.ws.every(x => /אֵלֶּה/.test(x) && !/בַּסִּפּוּר|כֻּלָּם|הַדָּבָר/.test(x)) && Q2.plain.every(x => /אלה/.test(x)) && Q2.spoken === true, JSON.stringify(Q2));
  /* #1082 the on/off trial switch of the story gate: the arm alternates by local day inside the registry's window (oren2/trials.json), the change is on outside it, a pinned arm wins, and OFF really means no gate */
  const reg = JSON.parse(require('fs').readFileSync(require('path').join(__dirname, '..', 'trials.json'), 'utf8')).trials.find(t => t.id === 'story-gate');
  const dayAt = n => { const [y, m, d] = reg.start.split('-').map(Number); return new Date(Date.UTC(y, m - 1, d + n)).toISOString().slice(0, 10); };
  const arms = await p.evaluate(a => { const pin = window.__trial; delete window.__trial; const r = a.map(d => window.TAL_trial('story-gate', d)); window.__trial = pin; return r; }, [-1, 0, 1, 2, reg.days - 2, reg.days - 1, reg.days, reg.days + 1].map(dayAt));
  ok('#1082 story-gate trial: on before the window, alternating on/off inside it (day 0 on), on after it', JSON.stringify(arms) === JSON.stringify([true, true, false, true, true, false, true, true]), JSON.stringify(arms));
  ok('#1082 an unknown trial id is on, a pinned arm wins over the day', await p.evaluate(() => { const a = window.TAL_trial('no-such-trial'), b = window.TAL_trial('story-gate', '2000-01-01'); window.__trial = { 'story-gate': false }; const c = window.TAL_trial('story-gate', '2000-01-01'); window.__trial = { 'story-gate': true }; return a === true && b === true && c === false; }));
  await p.evaluate(() => { window.__trial = { 'story-gate': false }; });
  const off = await p.evaluate(() => { window.READBANK2.levelHook = null; window.TAL.readStory(0, () => {});
    let clicks = 0, gated = false;
    for (let c = 0; c < 12; c++) { const g = document.querySelector('#sTal .stgo'); if (!g) break; if (g.classList.contains('gated') || g.hidden) { gated = true; break; } g.click(); clicks++; }
    return { clicks, gated, questions: !document.querySelector('#sTal .stgo') && !!document.querySelector('.sent') && document.querySelectorAll('.chb').length > 0 }; });
  ok('#1082 trial arm OFF: no read gate, the walk through the chapters reaches the questions screen at once', off.clicks > 0 && !off.gated && off.questions, JSON.stringify(off));
  await p.evaluate(() => { window.__trial = { 'story-gate': true }; });
  await ctx.close();
}

/* ---------- #731: a story mission fits 4 minutes, and a long story is read in chapters ---------- */
/* the model of a mission (a slow first reader): 2 s a word + 30 s a question + the wait for the "read to me" help (the game's own, level 3),
   added up for EVERY story the mission leads him through before it moves on */
const STORY_MISSION_S = 240;
async function mission731(p) {
  const help = await p.evaluate(() => { const T = window.TAL, O = window.OREN, set = T.S().set; delete set.plan; set.noDaily = 0;
    const rw = T.S().rw = T.S().rw || {}; O.WORLDS.concat(T.BUILD).forEach(x => { rw[x.id] = 1; });   /* no real-world step joins the path */
    T.ACT['read-pw'].run = () => { window.__next = 1; }; return T.storyHelp(3).all || 0; });
  /* one story, played to its result card: the model seconds */
  const story = async () => { let words = 0;
    for (let c = 0; c < 6 && await p.evaluate(() => !!document.querySelector('#sTal .stgo')); c++) {
      words += await p.evaluate(() => { const n = [...document.querySelectorAll('#sTal .story .sl')].map(x => x.textContent).join(' ').split(/\s+/).filter(Boolean).length; document.querySelector('#sTal .stgo').click(); return n; }); await L.sleep(150); }
    const q = await p.evaluate(() => window.__quiz.keys.length);
    for (let i = 0; i < 10 && await p.evaluate(() => document.querySelector('#ov').hidden); i++) { await p.evaluate(() => { const Q = window.__quiz, b = Q.wrap.querySelector('.chs').children[Q.ans]; if (b) b.click(); }); await L.sleep(300); }
    return words * 2 + q * 30 + help; };
  for (const k of [3, 11]) {
    await p.evaluate(k => { document.querySelector('#ov').hidden = true; window.__next = 0;
      window.TAL.S().daily = { d: window.OREN.today(), t: ['story-' + k, 'read-pw'], done: [0, 0], claimed: 0, ch: 'plan', cr: [] }; window.TAL_step(0); }, k);
    await L.sleep(150);
    await p.evaluate(k => document.querySelector('#sTal .acts .actc[data-act="story-' + k + '"]').click(), k);   /* #3396 a story step opens the shelf: one tap on the story starts it */
    await L.sleep(150);
    let n = 0, secs = 0;
    while (n < 3) { secs += await story(); n++;
      await p.evaluate(() => document.querySelector('#ov .bigbtn:not(.plain)').click()); await L.sleep(500);
      await p.evaluate(() => { const c = document.querySelector('#sTal .two .dcard[data-act="nx:read-pw"]'); if (c && c.offsetParent) c.click(); }); await L.sleep(300);   /* #678 two big pictures after a mission: the path mission is one of them */
      /* a screen that offers more stories is still the same mission: he picks the next one */
      const more = await p.evaluate(i => { const c = document.querySelectorAll('#sTal:not([hidden]) .acts .actc'); if (window.__next || !c.length) return false; c[i % c.length].click(); return true; }, k + n);
      if (!more) break; await L.sleep(150); }
    const next = await p.evaluate(() => window.__next);
    ok(`#731 mission story-${k} (reading + help wait + questions) is at most 4 minutes: one story, then continue goes to the next mission`, n === 1 && next === 1 && secs <= STORY_MISSION_S, JSON.stringify({ stories: n, next, secs }));
  }
}

async function chapters731(p) {
  const d = await p.evaluate(() => { const T = window.TAL, all = [...window.READBANK2.stories.map(s => ['R' + s.id, s.s]), ...T.STORIES.map((s, k) => ['B' + k, s.s])];
    const bad = all.filter(([, l]) => { const c = T.storyChapters(l.length); return c[0][0] !== 0 || c[c.length - 1][1] !== l.length || c.some(([a, b], i) => b <= a || (i && c[i - 1][1] !== a)); }).map(x => x[0]);
    return { bad, n: all.length, multi: all.filter(([, l]) => T.storyChapters(l.length).length > 1).length }; });
  ok('#731 chapters cover every line of every story; stories of 5+ lines have more than one', d.bad.length === 0 && d.n > 50 && d.multi >= 2, JSON.stringify(d));
  const ch = await p.evaluate(() => { const T = window.TAL, c = T.storyChapters(T.STORIES[11].s.length); return c.map(([a, b]) => b - a); });
  await p.evaluate(() => window.TAL.readStory(11, () => {})); await L.sleep(150);
  const c1 = await p.evaluate(() => ({ lines: document.querySelectorAll('#sTal .story .sl').length, btns: [...document.querySelectorAll('#sTal .strow .bigbtn')].filter(b => !b.hidden && !b.classList.contains('strd')).length, go: !!document.querySelector('#sTal .stgo') }));
  await p.evaluate(() => document.querySelector('#sTal .stgo').click()); await L.sleep(150);
  const c2 = await p.evaluate(() => ({ lines: document.querySelectorAll('#sTal .story .sl').length, stories: document.querySelectorAll('#sTal .story').length, go: !!document.querySelector('#sTal .stgo'), q: !!window.__quiz && !window.__quiz.wrap.hidden }));
  await p.evaluate(() => document.querySelector('#sTal .stgo').click()); await L.sleep(150);
  const c3 = await p.evaluate(() => ({ q: !!document.querySelector('#sTal .tqc, #sTal .chs'), go: !!document.querySelector('#sTal .stgo') }));
  ok('#731 chapter 1 then chapter 2 (cut by storyChapters), each with the one continue button; the last continue opens the questions',
    c1.lines === ch[0] && c1.btns === 1 && c1.go && c2.lines === ch[1] && c2.stories === 1 && c2.go && c3.q && !c3.go, JSON.stringify([ch, c1, c2, c3]));
}

/* ---------- #420: "words we will meet" before a story; words he taps while reading come back the next day in word practice ---------- */
async function words420(p, run) {
  // data: every story (bank + bedtime) has 2-3 words, each with nikud and a picture, met as a word of the story itself
  const dat = await p.evaluate(() => { const C = t => String(t).replace(/<[^>]+>/g, ' ').split(/\s+/).map(w => w.replace(/[^֑-ׇא-ת]/g, ''));
    const all = [...window.READBANK2.stories.map(s => ['R' + s.id, s]), ...window.TAL.STORIES.map((s, k) => ['B' + k, s])];
    return all.filter(([, s]) => { const hw = s.hw || []; const toks = new Set(s.s.flatMap(C));
      return !(hw.length >= 2 && hw.length <= 3 && hw.every(([w, pic]) => /[ְ-ּ]/.test(w) && pic && toks.has(w))); }).map(([id]) => id).concat(['n' + all.length]); });
  ok('#420 every story has 2-3 words we will meet (nikud + picture, words of the story)', dat.length === 1 && dat[0] === 'n60', JSON.stringify(dat));
  // the card: above the story, one tile per word (picture + word), a tap says the word
  const spy = () => p.evaluate(() => { const O = window.OREN; window.__said420 = []; if (!O.__say420) { O.__say420 = O.say; O.say = (t, ...a) => { window.__said420.push(t); return O.__say420(t, ...a); }; } });
  await spy(); await run(p, 0, 1); await L.sleep(150);
  const card = await p.evaluate(() => { const c = document.querySelector('#sTal .sthw'), st = document.querySelector('#sTal .story'); const hw = window.READBANK2.stories[0].hw;
    const ts = c ? [...c.querySelectorAll('.hwt')] : []; if (ts[0]) ts[0].click();
    return { has: !!c, above: !!c && !!st && c.getBoundingClientRect().bottom <= st.getBoundingClientRect().top + 1, title: c && c.querySelector('.sthwt').textContent,
      n: ts.length, want: hw.length, words: ts.map(t => t.querySelector('.hww').textContent).join() === hw.map(x => x[0]).join(), pics: ts.every(t => t.querySelector('.hwp').textContent.trim()), said: window.__said420.slice(), w0: hw[0][0] }; });
  ok('#420 pre-story card above the story: title, one tile per word with picture and word', card.has && card.above && /מִלִּים שֶׁנִּפְגֹּשׁ/.test(card.title) && card.n === card.want && card.words && card.pics, JSON.stringify(card));
  ok('#420 tapping a word tile says the word', card.said.includes(card.w0), JSON.stringify(card.said));
  await p.evaluate(() => window.TAL.readStory(0, () => {})); await L.sleep(150);
  ok('#420 the bedtime stories show the card too', await p.evaluate(() => document.querySelectorAll('#sTal .sthw .hwt').length === window.TAL.STORIES[0].hw.length));
  // tap a word while reading: the word (with nikud) is said and stored; due tomorrow, not today
  await p.evaluate(() => { const S = window.LEARN.state(); if (S.wr) delete S.wr['rb-asked']; if (S.sn) delete S.sn['rb-asked']; window.TAL.S().askw = []; window.LEARN.setNow(null); });
  await spy(); await run(p, 1, 1); await L.sleep(150);
  const tap = await p.evaluate(() => { const ln = document.querySelectorAll('#sTal .story .sl')[2]; const ws = [...ln.querySelectorAll('.rw')]; const w = ws[1]; w.click();
    const want = window.READBANK2.stories[1].s[2].split(/\s+/)[1].replace(/[^֑-ׇא-ת]/g, '');
    return { want, said: window.__said420.slice(), asked: window.READBANK2.asked(), due: window.READBANK2.askedDue() }; });
  ok('#420 tapping a word in the story says that word (with nikud)', tap.said.includes(tap.want) && /[ְ-ּ]/.test(tap.want), JSON.stringify(tap));
  ok('#420 the tapped word is stored, not due the same day', tap.asked.includes(tap.want) && !tap.due.includes(tap.want), JSON.stringify(tap));
  const tmr = await p.evaluate(() => { const L = window.LEARN; L.setNow(() => Date.now() + 864e5); return window.READBANK2.askedDue(); });
  ok('#420 the next day the tapped word is due', tmr.includes(tap.want), JSON.stringify(tmr));
  // next day, word practice: the round starts with it ("which word did you hear?"), the word is said, he picks it among written words
  await spy(); await p.evaluate(() => window.__rb2run.pw(() => {})); await L.sleep(200);
  const q = await p.evaluate(() => { const Q = window.__quiz; const bs = [...Q.wrap.querySelectorAll('.chs .chb')].map(b => b.textContent.trim());
    return { qq: Q.wrap.querySelector('.tqc').textContent, opts: bs, right: bs[Q.ans], said: window.__said420.slice() }; });
  ok('#420 next day: word practice starts with the tapped word (heard, then picked among words)', /אֵיזוֹ מִלָּה שָׁמַעְתָּ/.test(q.qq) && q.right === tap.want && q.opts.length === 3 && q.said.includes(tap.want), JSON.stringify(q));
  await L.sleep(100); await p.evaluate(() => { const Q = window.__quiz; Q.wrap.querySelector('.chs').children[Q.ans].click(); }); await L.sleep(100);
  ok('#420 answered right: not due again that day', await p.evaluate(w => !window.READBANK2.askedDue().includes(w), tap.want));
  // voice: the card title, the question and every word of every story are in the pregen lists
  const pg = await p.evaluate(() => { const R = window.READBANK2, T = window.TAL; const sl = new Set(R.speakList()), wl = new Set(T.storyWordList());
    const miss = [...R.stories.flatMap(s => s.hw.map(x => x[0])).filter(w => !sl.has(w)), ...T.STORIES.flatMap(s => s.hw.map(x => x[0])).filter(w => !wl.has(w))];
    return { miss, title: sl.has(T.HW_T) || wl.has(T.HW_T), heard: sl.has(R.UI.heard), word: wl.has(window.READBANK2.stories[1].s[2].split(/\s+/)[1].replace(/[^֑-ׇא-ת]/g, '')), n: wl.size }; });
  const src = require('fs').readFileSync(require('path').join(__dirname, '../cf/tools/pregen.js'), 'utf8');
  ok('#420 pregen: card words, title, question and all story words', !pg.miss.length && pg.title && pg.heard && pg.word && pg.n > 500 && /storyWordList\(\)/.test(src), JSON.stringify(pg).slice(0, 300));
  await p.evaluate(() => window.LEARN.setNow(null));
}


/* ---------- #1000 the parent's own words (invented here) in "read a sentence"; private: never in the logs the game sends ---------- */
async function ownWords(b) { 
  const W = { n: ['בּוּבּוּלָה', 'קִיקִי'], p: 'נִמְרוֹדוֹן', f: 'חֲמוּצִים' }, bare = x => x.replace(/[֑-ׇ]/g, '');
  const ctx = await b.newContext(L.VIEWPORT); await ctx.addInitScript(() => { window.__fast = true; window.__noFamily = true; });
  const p = await ctx.newPage(); const errs = []; p.on('pageerror', e => errs.push(e.message)); await p.goto(L.URL); await p.evaluate(() => localStorage.clear()); await p.reload(); await L.noCoach(p);
  await p.evaluate(() => { const O = window.OREN, T = window.TAL; O.save.story.intro = 1; T.S().prof = { an: 'cat', col: '#3a8fc4', love: 'art' }; O.persist(); });
  /* a big pool and an empty 'asked today' list (the quiz skips what was asked today; test rounds must not run out of fresh sentences) */
  const fresh = async () => { await p.evaluate(() => { try { localStorage.removeItem('oren-dayq'); } catch (e) {} }); await p.reload(); await L.noCoach(p); await p.evaluate(() => { window.READBANK2.levelHook = sk => sk === 'sent' ? 5 : 0; }); };
  await fresh();
  const round = () => p.evaluate(() => { window.__rb2run.sent(() => {}); return window.__quiz.keys; });
  const rounds = async n => { const o = []; for (let k = 0; k < n; k++) o.push(await round()); return o; };
  // no words: the bank is as before (no own question at all, five questions)
  const none = await rounds(3);
  ok('#1000 no words: no question of the parent\'s words, five questions every round', none.every(ks => ks.length === 5 && !ks.some(k => /^own-/.test(k))), JSON.stringify(none.find(ks => ks.length !== 5 || ks.some(k => /^own-/.test(k)))));
  // words: questions 2 and 4 use them, the rest are the bank
  await p.evaluate(w => { window.OREN.realSave.set = window.OREN.realSave.set || {}; window.OREN.realSave.set.words = w; window.OREN.persist(); }, W);
  await fresh(); const own = await rounds(3);
  ok('#1000 with words: still five questions, only the 2nd and 4th are the parent\'s words (different kinds), the rest are the bank', own.every(ks => ks.length === 5 && ks.every((k, i) => /^own-/.test(k) === (i === 1 || i === 3)) && new Set(ks).size === 5), JSON.stringify(own.find(ks => !(ks.length === 5 && ks.every((k, i) => /^own-/.test(k) === (i === 1 || i === 3)) && new Set(ks).size === 5))));
  // second and third round of the same day (keys 'asked today' by now): the own questions are still there
  await p.evaluate(() => { try { localStorage.removeItem('oren-dayq'); } catch (e) {} });
  const two = []; for (let k = 0; k < 3; k++) { await p.evaluate(() => { window.__rb2run.sent(() => {}); }); await L.sleep(150); two.push(await p.evaluate(() => window.__quiz.keys.slice())); await p.evaluate(() => { const Q = window.__quiz; try { for (let j = 0; j < 5; j++) { Q.wrap.querySelector('.chs').children[Q.ans].click(); } } catch (e) {} }); await L.sleep(100); }
  ok('#1000 several rounds on the same day (own questions already asked today): the 2nd and 4th are still the parent\'s words', two.every(ks => ks.length === 5 && ks.every((k, i) => /^own-/.test(k) === (i === 1 || i === 3))), JSON.stringify(two));
  // #634 kept: own questions asked today use no extra tries of the round (300 tries turned the no-repeat-today check off for the bank questions)
  await fresh(); await p.evaluate(() => { window.__rb2run.sent(() => {}); }); await L.sleep(100);/* a reload: the bank 'holds' each sentence it picked for 20 min, and the rounds above used up the level's pool */
  for (let k = 1; k <= 3; k++) { await p.evaluate(() => { const Q = window.__quiz; Q.wrap.querySelector('.chs').children[Q.ans].click(); }); await p.waitForFunction(k => window.__quiz.i === k, k, { timeout: 8000 }).catch(() => {}); await L.sleep(80); }
  const tries = await p.evaluate(() => { const T = window.TAL, q0 = T.quiz; let n = 0; T.quiz = o => { const g = o.gen; o.gen = i => { n++; return g(i); }; return q0(o); };
    try { window.__rb2run.sent(() => {}); } finally { T.quiz = q0; } return { n, own: window.__quiz.keys.filter(k => /^own-/.test(k)).length }; });
  ok('#1000 own questions asked today use no extra tries: the bank questions keep the no-repeat-today check (#634)', tries.n < 60 && tries.own === 2, JSON.stringify(tries));
  // the question shows the word as typed (with its nikud) and the right answer is the word; the wrong ones are common words, never another private word
  await fresh(); await p.evaluate(() => { window.__rb2run.sent(() => {}); }); await L.sleep(250);
  await p.evaluate(() => { const Q = window.__quiz; Q.wrap.querySelector('.chs').children[Q.ans].click(); });
  await p.waitForFunction(() => window.__quiz.i === 1, null, { timeout: 8000 }).catch(() => {}); await L.sleep(200);
  const shown = await p.evaluate(() => { const Q = window.__quiz, w = Q.wrap; return { i: Q.i, key: Q.keys[Q.i], sent: (w.querySelector('.sent') || {}).textContent || '', opts: [...w.querySelectorAll('.chs .chb')].map(x => x.textContent.trim()), ans: Q.ans }; });
  const mine = [...W.n, W.p, W.f];
  ok('#1000 the 2nd question shows the sentence with the word as typed; the right answer is that word, the wrong ones are common words', shown.i === 1 && /^own-/.test(shown.key) && mine.some(x => shown.sent.includes(x)) && mine.includes(shown.opts[shown.ans]) && shown.opts.filter((o, k) => k !== shown.ans).every(o => !mine.includes(o)) && shown.opts.length === 3, JSON.stringify(shown));
  ok('#1000 the sentence builder: the typed word is the right answer, two common wrong answers, the word is in the sentence', await p.evaluate(w => { const r = window.READBANK2.ownSents(w); return r.length === 3 && r.every(x => x.t.includes(x.a) && x.ds.length === 2 && !x.ds.includes(x.a)) && r.find(x => x.kind === 'f').a === w.f && r.find(x => x.kind === 'p').a === w.p && w.n.includes(r.find(x => x.kind === 'n').a); }, W));
  // #1000 tester: the kid hears his parent's word as typed (with the nikud the parent fixed): the same text the parent's 🔊 sends; the rest of the sentence, and any
  // other word, as always (full spelling). The real voice path, with the audio player faked.
  const heard = await p.evaluate(async w => { const O = window.OREN, A0 = window.Audio, got = [], FS = window.__fullSpell;
    window.Audio = function (u) { const a = this; a.src = u; if (/^\/api\/tts\?/.test(u || '')) got.push(new URL(u, 'https://x.invalid').searchParams.get('t')); a.pause = () => { a.stop = 1; };
      a.play = () => { setTimeout(() => { if (a.stop) return; a.onplay && a.onplay(); a.onplaying && a.onplaying(); setTimeout(() => { if (!a.stop && a.onended) a.onended(); }, 5); }, 5); return Promise.resolve(); }; };
    const other = w.p.replace('נִ', 'נַ'), C = [['יֵשׁ לִי ' + w.p + '.', FS('יֵשׁ לִי') + ' ' + w.p.normalize('NFC') + '.'], [w.p, w.p.normalize('NFC')], ['יֵשׁ לִי ' + other + '.', FS('יֵשׁ לִי ' + other + '.')], ['אֲנִי אוֹהֵב לֶחֶם.', FS('אֲנִי אוֹהֵב לֶחֶם.')]];
    window.__fast = false; window.__gv.ok = true; const out = [];
    try { for (const [t, want] of C) { O.hush(); O.say(t); let k = 0; while (k++ < 80 && !got.includes(want)) await new Promise(r => setTimeout(r, 25)); out.push({ want, ok: got.includes(want) }); } }
    finally { O.hush(); window.Audio = A0; window.__fast = true; window.__gv.ok = false; }
    return { out, got, nik: /[֑-ׇ]/.test(C[2][1] + C[3][1]) }; }, W);
  ok('#1000 the game voice gets the parent\'s word exactly as typed (with its nikud), in a sentence and alone; another spelling of it and the bank go as before (no nikud)', heard.out.every(x => x.ok) && !heard.nik && heard.out[0].want !== heard.out[2].want, JSON.stringify(heard));
  // privacy: the problem report text, the voice stats and the bad-voice mark never carry a word
  const leak = await p.evaluate(w => { const O = window.OREN; const all = [...w.n, w.p, w.f]; const page = all.map(x => 'יֵשׁ לִי ' + x + '.').join(' ') + ' ' + all.map(x => 'ל' + x).join(' ') + ' ' + all.map(x => 'וְשֶׁהַ' + x).join(' ');
    const u = new SpeechSynthesisUtterance('אֲנִי אוֹהֵב ' + w.f + '.'); u.lang = 'he-IL'; try { speechSynthesis.speak(u); } catch (e) {} try { speechSynthesis.cancel(); } catch (e) {}
    return { scrub: O.ownScrub(page), stats: JSON.stringify(window.__vs.ev), ctl: O.ownScrub('שלום עולם, כלב וחתול') }; }, W);
  ok('#1000 ownScrub hides every word (with nikud, with a prefix letter) and leaves other text alone', ![...W.n, W.p, W.f].some(x => leak.scrub.includes(bare(x)) || leak.scrub.includes(x)) && /▫/.test(leak.scrub) && leak.ctl === 'שלום עולם, כלב וחתול', leak.scrub);
  ok('#1000 the voice stats event of a browser-voice sentence has no word', !leak.stats.includes(bare(W.f)) && !leak.stats.includes(W.f) && /▫/.test(leak.stats), leak.stats.slice(0, 200));
  // an entry of two words or with a hyphen (the sentence builder takes it): every part is hidden, in the scrub and in the voice stats
  const W2 = { n: ['זוּזִי פּוּפִּי', 'לוּלוּ-בֶּלָה'], p: W.p }, parts = ['זוּזִי', 'פּוּפִּי', 'לוּלוּ', 'בֶּלָה'];
  const multi = await p.evaluate(w => { const O = window.OREN; O.realSave.set.words = w; O.persist();
    const S = w.n.map(n => window.READBANK2.ownSents({ n: [n] }).find(x => x.kind === 'n'));
    const page = S.map(x => x && x.t).join(' ') + ' ' + w.n.map(n => 'וְל' + n).join(' ');
    window.__vs.ev.length = 0; const u = new SpeechSynthesisUtterance(S[0] ? S[0].t : ''); u.lang = 'he-IL'; try { speechSynthesis.speak(u); } catch (e) {} try { speechSynthesis.cancel(); } catch (e) {}
    return { built: S.every(x => x && w.n.includes(x.a)), scrub: O.ownScrub(page), stats: JSON.stringify(window.__vs.ev) }; }, W2);
  const leaks = s => parts.filter(x => s.includes(x) || s.includes(bare(x)));
  ok('#1000 a two-word or hyphenated name: the sentence builder takes it, and every part of it is hidden (scrub and voice stats)', multi.built && !leaks(multi.scrub).length && /^▫ ▫ וַאֲנִי מְשַׂחֲקִים\. ▫-▫ וַאֲנִי/.test(multi.scrub) && !leaks(multi.stats).length && /▫ ▫/.test(multi.stats), multi.scrub + ' | ' + multi.stats.slice(0, 200));
  // delete: the next round is the bank again
  await p.evaluate(() => { delete window.OREN.realSave.set.words; window.OREN.persist(); });
  await fresh(); const gone = await rounds(2);
  ok('#1000 after the words are deleted no question uses them', gone.every(ks => !ks.some(k => /^own-/.test(k))));
  ok('#1000 no JS errors', !errs.length, errs.slice(0, 3).join(' | ')); await ctx.close();
}
