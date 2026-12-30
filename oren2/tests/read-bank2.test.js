// READBANK2: the graded reading & writing bank — words, sentences, stories, writing tasks.
// Pure Node — loads read-bank2.js without a page. Prints PASS/FAIL lines and a RESULT line (like the other suites).
// WARN lines (ktiv male guesses) are for proofreading only and never fail the run.
const fs = require('fs'), path = require('path');
const ROOT = path.resolve(__dirname, '..');
global.window = {};
// #791: the source holds kid-name tokens; fill them with the dummy name (never a real one) before running it
const KN0 = require('../cf/tools/kidname.js'), KN0dummy = KN0.dummy();
{ new Function('window', KN0.fill(fs.readFileSync(path.join(ROOT, 'read-bank2.js'), 'utf8'), KN0.dummy()))(window); }
const R = window.READBANK2;
const out = []; let pass = 0, fail = 0;
const ok = (c, m) => { if (c) { pass++; out.push('PASS ' + m); } else { fail++; out.push('FAIL ' + m); } };
const bad = []; const chk = (c, m) => { if (!c) bad.push(m); };
const flush = name => { ok(!bad.length, name + (bad.length ? ': ' + bad.slice(0, 8).join(' | ') + (bad.length > 8 ? ` (+${bad.length - 8})` : '') : '')); bad.length = 0; };
const warns = [];

const NIK = /[֑-ׇ]/;
const { letters, vowels, bare } = R;
const VM = { 'ָ': 'a', 'ַ': 'a', 'ִ': 'i', 'ֹ': 'o', 'ֺ': 'o', 'ֻ': 'u', 'ֵ': 'e', 'ֶ': 'e', 'ְ': 's', 'ֲ': 'h', 'ֱ': 'h', 'ֳ': 'h' };
const vow = m => [...m].map(c => VM[c]).filter(Boolean);
const tok = s => s.split(/\s+/).filter(Boolean);
const lettersOnly = s => [...s].filter(c => c >= 'א' && c <= 'ת').join('');
/* plain (ktiv male) word: the letters of the vocalized word, in order, with only ו / י added */
function plainOK(v, p) {
  if (p === KN0dummy.he) return '';   // #791: the kid-name entry: syllables are the real name, the plain form the dummy
  if (NIK.test(p)) return 'nikud in plain';
  const a = lettersOnly(v), b = lettersOnly(p); let i = 0;
  for (const c of b) { if (i < a.length && c === a[i]) i++; else if (c !== 'ו' && c !== 'י') return `extra ${c}`; }
  return i === a.length ? '' : 'missing letters';
}
/* a rough guess of the ו / י that ktiv male adds (warnings only, for proofreading) */
function guessAdds(v) {
  const L = letters(v); let n = 0;
  const vv = x => x ? vow(x.m).filter(k => k !== 's') : [];
  L.forEach((x, i) => {
    const nx = L[i + 1], pv = L[i - 1], vs = vow(x.m), last = i === L.length - 1;
    if (vs.includes('o') && x.c !== 'ו' && !(nx && (nx.c === 'ו' || nx.c === 'א')) && !last) n++;      /* holam chaser → ו */
    if (x.m.includes('\u05BB')) n++;                                                              /* qubutz → ו */
    if (vs.includes('i') && nx && nx.c !== 'י' && (vv(nx).length || nx.m.includes('\u05BC') || /[אהחע]/.test(nx.c))) n++;   /* open chirik → י */
    if (x.c === 'י' && i > 0 && !last && (vs.length) && !(pv && /[וי]/.test(pv.c)) && !(nx && /[וי]/.test(nx.c))) n++;      /* consonant yod → יי */
    if (x.c === 'ו' && i > 0 && !last && vs.length && !vs.includes('o')) n++;                      /* consonant vav → וו */
  });
  return n;
}
function textPlain(v, p, where) {
  const A = tok(v), B = tok(p);
  if (A.length !== B.length) { chk(false, `${where}: ${A.length} words vs ${B.length} in plain`); return; }
  A.forEach((w, i) => { const e = plainOK(w, B[i]); chk(!e, `${where}: "${w}" ≠ "${B[i]}" (${e})`);
    if (!e) { const adds = lettersOnly(B[i]).length - lettersOnly(w).length, g = guessAdds(w); if (adds !== g) warns.push(`${w} → ${B[i]} (added ${adds}, guess ${g})`); } });
}

/* ---------- sprite keys from the real sources ---------- */
const KN = require('../cf/tools/kidname.js'), fillD = s => KN.fill(s, KN.dummy());   // #791: sources hold the kid-name tokens, the page the dummy
const tal = fillD(fs.readFileSync(path.join(ROOT, 'talents.js'), 'utf8')), idx = fs.readFileSync(path.join(ROOT, 'index.html'), 'utf8');
const block = (s, start) => { const i = s.indexOf(start); let d = 0, j = i + start.length - 1; for (; j < s.length; j++) { if (s[j] === '{') d++; if (s[j] === '}') { d--; if (!d) break; } } return s.slice(i, j); };
const keys = new Set([...block(tal, 'const X={').matchAll(/^\s*(\w+):/gm), ...block(idx, 'const SPR={').matchAll(/^\s*(\w+):/gm)].map(m => m[1]));
R.SPRITES.forEach(k => chk(keys.has(k), 'sprite listed but missing in the game: ' + k)); flush('every sprite key in the bank exists in SPR / X');
const picOK = k => R.isSpr(k) ? keys.has(k) : !/^[a-zA-Z]+$/.test(k) && !/[א-ת]/.test(k);

/* ---------- 1. words ---------- */
const W = R.words;
ok(W.length >= 250 && W.length <= 300, `250-300 words (${W.length})`);
const LV = R.levels.word;
W.forEach(w => {
  chk(w.syl.join('') === w.w, `syllables join: ${w.syl.join('+')} ≠ ${w.w}`);
  chk(w.syl.every(s => NIK.test(s)), `nikud in every syllable: ${w.w}`);
  const e = plainOK(w.w, w.plain); chk(!e, `plain ${w.w} → ${w.plain}: ${e}`);
  if (!e) { const adds = w.plain.length - lettersOnly(w.w).length, g = guessAdds(w.w); if (adds !== g) warns.push(`word ${w.w} → ${w.plain} (added ${adds}, guess ${g})`); }
  chk(R.themes[w.th], `theme ${w.th} (${w.w})`);
  chk(!w.pic || picOK(w.pic), `picture ${w.pic} (${w.w})`);
  chk(Array.isArray(w.v) && w.v.length, `vowels listed: ${w.w}`);
});
flush('words: syllables join to the word, nikud, plain form, theme, picture');
/* one vowel nucleus per syllable (a closing shva, an onset shva in a cluster and a final furtive patach are fine) */
W.forEach(w => w.syl.forEach((s, si) => {
  const L = letters(s); let nuc = 0;
  L.forEach((x, i) => {
    let v = vow(x.m);
    if (x.c === 'ו' && !v.length && x.m.includes('ּ') && (i === 0 || !vow(L[i - 1].m).length)) v = ['u'];
    const furtive = si === w.syl.length - 1 && i === L.length - 1 && i > 0 && /[חעה]/.test(x.c) && v.length === 1 && v[0] === 'a' && L.slice(0, i).some(y => vow(y.m).some(k => k !== 's') || (y.c === 'ו' && y.m.includes('ּ')));
    if (furtive) return;
    v.filter(k => k !== 's').forEach(() => nuc++);
  });
  const shvas = L.map((x, i) => vow(x.m).includes('s') ? i : -1).filter(i => i >= 0);
  if (!nuc && shvas.length === 1 && shvas[0] === 0) nuc = 1;                 /* a lone vocal shva: מְ */
  chk(nuc === 1, `one vowel in syllable "${s}" of ${w.w} (${nuc})`);
  shvas.forEach(i => chk(i === 0 || i === L.length - 1, `shva inside syllable "${s}" of ${w.w}`));
}));
flush('words: every syllable has exactly one vowel (correct split)');
/* levels: 1 a · 2 +i · 3 +o · 4 +u · 5 +e · 6 +shva · 7 chataf / 4+ syllables / dagesh in yod / long compounds */
const NEW = { 2: 'i', 3: 'o', 4: 'u', 5: 'e', 6: 's' };
W.forEach(w => {
  const vs = vowels(w.w), L = w.lv;
  if (L < 7) { const allowed = LV[L - 1].v; vs.forEach(v => chk(allowed.includes(v), `level ${L} ${w.w} uses ${v}`));
    chk(!vs.includes('h'), `chataf before level 7: ${w.w}`);
    chk(w.syl.length <= (L === 1 ? 2 : 3), `level ${L} syllables ≤ ${L === 1 ? 2 : 3}: ${w.w}`);
    if (NEW[L]) chk(vs.includes(NEW[L]) || (L === 2 && vs.join() === 'a' && w.syl.length === 3), `level ${L} ${w.w} must use the new vowel ${NEW[L]}`); }
  else chk(vs.includes('h') || w.syl.length >= 4 || letters(w.w).some(x => x.c === 'י' && x.m.includes('\u05BC')) || lettersOnly(w.w).length >= 6, `level 7 ${w.w} is not harder`);
});
flush('words: levels follow the nikud ladder (monotonic)');
for (let L = 1; L <= 7; L++) ok(W.filter(w => w.lv === L).length >= 30, `level ${L} has 30+ words (${W.filter(w => w.lv === L).length})`);
const avgLen = L => { const a = W.filter(w => w.lv === L); return a.reduce((s, w) => s + lettersOnly(w.w).length, 0) / a.length; };
ok(avgLen(1) < avgLen(7) && avgLen(6) <= avgLen(7), 'words get longer with the level');
chk(new Set(W.map(w => w.w)).size === W.length, 'duplicate words: ' + W.map(w => w.w).filter((w, i, a) => a.indexOf(w) !== i));
chk(new Set(W.map(w => w.plain)).size === W.length, 'duplicate plain words');
const pics = W.filter(w => w.pic).map(w => w.pic); chk(new Set(pics).size === pics.length, 'two words share a picture: ' + pics.filter((p, i, a) => a.indexOf(p) !== i));
R.NEAR.forEach(g => g.forEach(x => chk(W.some(w => w.w === x), 'near-group word not in the bank: ' + x)));
flush('words: no duplicates, pictures unique, look-alike groups valid');
ok(W.filter(w => w.pic).length >= 200, `200+ words with a picture (${W.filter(w => w.pic).length})`);

/* ---------- 2. sentences ---------- */
const S = R.sentences;
ok(S.length >= 120, `120+ sentences (${S.length})`);
const RANGE = { 1: [2, 3], 2: [3, 4], 3: [4, 5], 4: [5, 6], 5: [6, 8], 6: [7, 8] };
let prevLv = 0;
S.forEach((s, i) => {
  const n = tok(s.t).length; chk(n >= RANGE[s.lv][0] && n <= RANGE[s.lv][1], `sentence level ${s.lv} has ${n} words: ${s.t}`);
  chk(s.lv >= prevLv, `levels in order at ${i}`); prevLv = s.lv;
  chk(NIK.test(s.t) && NIK.test(s.q), `nikud: ${s.t}`);
  textPlain(s.t, s.p, 'sentence'); textPlain(s.q, s.qp, 'question');
  const opts = [s.a, ...s.ds]; chk(opts.length === 3 && new Set(opts).size === 3, `3 different options: ${s.t}`);
  chk(opts.every(o => (o[0] === '@') === (s.a[0] === '@')), `options all pictures or all words: ${s.t}`);
  opts.filter(o => o[0] === '@').forEach(o => chk(picOK(o.slice(1)), `picture option ${o}: ${s.t}`));
  opts.filter(o => o[0] !== '@').forEach(o => chk(NIK.test(o) || /^\d+$/.test(o), `nikud in option ${o}`));
});
chk(new Set(S.map(s => s.t)).size === S.length, 'duplicate sentences');
flush('sentences: graded length, nikud, plain aligned, exactly one correct answer');
for (let L = 1; L <= 6; L++) ok(S.filter(s => s.lv === L).length >= 20, `sentence level ${L} has 20+`);

/* ---------- 3. stories ---------- */
const ST = R.stories;
/* #2957 story-card pictures must show on older phones: not the emoji 🫥 🪈 🪽 (Unicode 14/15, blank on older phones), in these stories and in the gaps.js stories */
{
  const NEWEMO = /[\u{1FAE5}\u{1FA88}\u{1FABD}]/u;   // 🫥 🪈 🪽 (Unicode 14/15, blank on older phones)
  ST.forEach((s, i) => (s.hw || []).forEach(([w, e]) => chk(!NEWEMO.test(e), `read-bank2 story ${i} card "${w}" emoji ${e}`)));
  flush('#2957 read-bank2 story cards avoid 🫥 🪈 🪽');
  const g = fs.readFileSync(path.join(ROOT, 'gaps.js'), 'utf8');
  const hwRe = /hw:\[((?:\['[^']*','[^']*'\],?)+)\]/g; let m, n = 0;
  while ((m = hwRe.exec(g))) { n++; chk(!NEWEMO.test(m[1]), 'gaps.js story card emoji: ' + m[1]); }
  chk(n > 5, 'gaps.js story hw lists found (' + n + ')');
  flush('#2957 gaps.js story cards avoid 🫥 🪈 🪽');
}
ok(ST.length === 40, `40 stories (${ST.length})`);
const oldTitles = [...tal.matchAll(/\{t:'([^']+)',spr:/g)].map(m => m[1]);
const gapsSrc = fs.existsSync(path.join(ROOT, 'gaps.js')) ? fs.readFileSync(path.join(ROOT, 'gaps.js'), 'utf8') : '';
const gapTitles = [...gapsSrc.matchAll(/\{t:'([^']+)',spr:/g)].map(m => m[1]);
prevLv = 0;
ST.forEach(st => {
  chk(st.s.length >= 3 && st.s.length <= 10, `3-10 sentences: ${st.t}`);
  chk(st.lv >= prevLv, 'story levels in order: ' + st.t); prevLv = st.lv;
  chk(st.s.length === st.p.length, `plain has every sentence: ${st.t}`);
  st.s.forEach((x, i) => { chk(NIK.test(x), `nikud: ${x}`); textPlain(x, st.p[i] || '', 'story ' + st.t); });
  textPlain(st.t, st.tp, 'title');
  chk(!oldTitles.includes(st.t) && !gapTitles.includes(st.t), 'title already used: ' + st.t);
  chk(st.spr.length === 2 && st.spr.every(picOK), 'story pictures: ' + st.t);
  chk(st.q.length >= 2 && st.q.length <= 3 && st.q.every(q => ['lit', 'seq', 'inf', 'les'].includes(q[0])), `2-3 questions (lit/seq/inf/les): ${st.t}`);
  chk(st.q.some(q => q[0] === 'les'), `a lesson question ("why / what did we learn"): ${st.t}`);
  chk(['sci', 'math', 'value', 'word'].includes(st.gk), `goal kind sci/math/value/word: ${st.t} (${st.gk})`);
  chk(typeof st.goal === 'string' && /[א-ת]/.test(st.goal) && !NIK.test(st.goal) && st.goal.length <= 60, `one learning goal, parent text without nikud: ${st.t}`);
  st.q.forEach(([, q, qp, a, ds]) => { textPlain(q, qp, 'story question'); const o = [a, ...ds]; chk(o.length === 3 && new Set(o).size === 3, `3 different answers: ${q}`);
    o.forEach(x => chk(NIK.test(x) || /^\d+$/.test(x), 'nikud in answer ' + x)); });
});
chk(new Set(ST.map(s => s.t)).size === ST.length, 'duplicate story titles');
const avgS = L => { const a = ST.filter(s => s.lv === L); return a.reduce((t, s) => t + s.s.length, 0) / a.length; };
for (let L = 2; L <= 5; L++) chk(avgS(L) > avgS(L - 1), `stories get longer: level ${L}`);
flush('stories: 3-10 sentences, graded, plain aligned word by word, a learning goal (#355), 2-3 questions with one answer, one about the lesson');
/* nothing copied from the other banks */
global.window = {}; let thinkTexts = [];
try { require('./lib').loadSrc('think-bank.js'); thinkTexts = window.THINK_BANK.RC.map(r => r.t); } catch (e) { }
window.READBANK2 = R;
const allMine = [...S.map(s => s.t), ...ST.flatMap(s => s.s)];
allMine.forEach(t => chk(!thinkTexts.some(x => x.includes(t)) && !gapsSrc.includes(t) && !tal.includes(t), 'already in another bank: ' + t));
flush('sentences and stories are new (not in think-bank / gaps / talents)');

/* ---------- 4. writing ---------- */
const WR = R.writing;
WR.copy.forEach(c => chk(c.letters.join('') === (W.find(x => x.w === c.w).plain) && c.letters.length, 'copy letters: ' + c.w)); flush('writing: copy items');
ok(WR.dict.length >= 200, `dictation items (${WR.dict.length})`);
const plains = new Set(W.map(w => bare(w.w)));
WR.miss.forEach(m => {
  const L = letters(m.w); chk(L[m.i].c === m.ans, 'missing letter is the answer: ' + m.w);
  chk(m.opts.length === 3 && new Set(m.opts).size === 3 && m.opts.filter(o => o === m.ans).length === 1, 'one correct option: ' + m.w);
  chk(m.show.includes('◌') && m.show.replace('◌', m.ans) === m.w, 'gap shown in place: ' + m.w);
  m.opts.filter(o => o !== m.ans).forEach(o => { const cand = L.map((x, j) => j === m.i ? o : x.c).join(''); chk(!plains.has(cand), `distractor makes another word: ${m.w} → ${cand}`);
    chk(!R.sameSound(o, m.ans) || R.FINAL[m.ans] === o, `distractor sounds the same: ${m.w} ${o}`); });
  if (R.FINAL[m.ans]) chk(m.opts.includes(R.FINAL[m.ans]), 'final letter offered against its regular form: ' + m.w);
});
flush('writing: missing letter — one answer, final letters, no other word');
ok(WR.miss.filter(m => R.FINAL[m.ans]).length >= 60, `final-letter items (${WR.miss.filter(m => R.FINAL[m.ans]).length})`);
WR.order.forEach(o => { chk(o.words.join(' ') === o.t, 'order words: ' + o.t); chk(new Set(o.words).size === o.words.length, 'repeated word in order item: ' + o.t); textPlain(o.t, o.p, 'order'); });
chk(new Set(WR.order.map(o => o.t)).size === WR.order.length, 'duplicate order sentences');
flush('writing: build-a-sentence items');
WR.paper.forEach(p => { textPlain(p.t, p.p, 'paper'); chk(p.chk.length >= 1 && p.chk.every(c => NIK.test(c)), 'check lines with nikud: ' + p.t);
  if (p.ex) chk(R.examples(p.ex, 4).length >= 2, 'example words for ' + p.ex); });
for (let L = 1; L <= 7; L++) chk(WR.paper.filter(p => p.lv === L).length >= 3, 'paper tasks at level ' + L);
ok(WR.paper.some(p => p.par) && WR.paper.some(p => !p.par), 'paper tasks: self-check and parent-check');
ok(WR.paper.some(p => /שֶׁמַּתְחִילוֹת בְּ-מ/.test(p.t)), 'the "3 words that start with מ" task is there');
flush('writing: paper tasks');

/* ---------- 5. API ---------- */
ok(typeof R.speakList === 'function' && typeof R.itemsFor === 'function' && R.levels && R.words && R.sentences && R.stories && R.writing, 'READBANK2 exposes words, sentences, stories, writing, levels, speakList, itemsFor');
const sp = R.speakList(); ok(W.every(w => sp.includes(w.w)) && S.every(s => sp.includes(s.t)) && ST.every(s => s.s.every(x => sp.includes(x))), 'speakList has every word, sentence and story line');
['word', 'sent', 'story', 'copy', 'dict', 'miss', 'order', 'paper'].forEach(sk => { for (let L = sk === 'dict' ? 2 : 1; L <= R.MAXLV[sk]; L++) chk(R.itemsFor(sk, L).length > 0, `itemsFor(${sk}, ${L})`); });
flush('itemsFor gives items for every skill and level');
ok(typeof R.register === 'function' && R.register() === false, 'register() is safe without a page');
ok(Object.keys(R.SKILLS).every(k => !NIK.test(R.SKILLS[k])) && Object.values(R.levels).every(a => a.every(x => !NIK.test(x.p || ''))), 'parent text has no nikud');

/* #6639: check the reveal on the normal clock, with no Playwright click scrolling the page. */
async function detectiveLayout(p) {
  const { walkScreens } = require('./walk');
  const ids = await p.evaluate(() => window.READBANK2.detective.cases.map(c => c.id));
  const viewport = p.viewportSize();
  // A fresh game day lets the quiz draw the requested case first on every walk.
  let day = Date.parse('2031-01-03T10:00:00');
  await p.clock.install({ time: day });
  await p.evaluate(() => { window.__fast = false; });
  try {
    for (const [width, height] of [[1366, 768], [1366, 641], [1920, 1080]]) {
      await p.setViewportSize({ width, height });
      const result = await walkScreens(ids, async id => {
        day += 24 * 60 * 60 * 1000;
        await p.clock.setSystemTime(day);
        await p.evaluate(id => {
          const D = window.READBANK2.detective, item = D.item;
          let index = D.cases.findIndex(c => c.id === id);
          // Cycle real cases from the requested case while the activity builds its round.
          D.item = (_, fx) => item(index++ % D.cases.length, fx);
          try { window.TAL.ACT['read-detective'].run(() => {}); }
          finally { D.item = item; }
        }, id);
        // The 400 ms tap guard reads Date.now, which lib.js ties to the real clock: wait for real (the fake clock moves only the timers).
        await new Promise(r => setTimeout(r, 450));
        await p.clock.runFor(450);
      }, async id => {
        const opened = await p.evaluate(id => {
          const q = window.__quiz;
          if (q.keys[q.i] !== 'dt:' + id) return false;
          const buttons = q.wrap.querySelectorAll('.chs button');
          buttons[(q.ans + 1) % 3].click();
          buttons[(q.ans + 2) % 3].click();
          // Sample every rendered frame through the transition to the next question.
          const first = q.i, faults = new Set();
          const within = el => {
            if (!el || el.hidden) return false;
            const r = el.getBoundingClientRect();
            const view = document.querySelector('#screens').getBoundingClientRect();
            return r.width > 0 && r.height > 0 && r.left >= 0 && r.right <= innerWidth &&
              r.top >= Math.max(0, view.top) && r.bottom <= Math.min(innerHeight, view.bottom);
          };
          const check = () => {
            if (!q.wrap.isConnected) return;
            const clues = q.wrap.querySelectorAll('.tqc .sent');
            const choices = [...q.wrap.querySelectorAll('.chs button')];
            if (q.i !== first) {
              if (clues.length !== 1 || !within(clues[0]) || choices.length !== 3 || !choices.every(within))
                faults.add('next clue or answer buttons clipped');
              return;
            }
            const box = q.wrap.querySelector('.helpbox');
            if (!within(box)) faults.add('answer box clipped or missing');
            if (box && !box.hidden) {
              const a = box.getBoundingClientRect();
              if ([...clues, ...choices].some(el => {
                const b = el.getBoundingClientRect();
                return a.left < b.right && a.right > b.left && a.top < b.bottom && a.bottom > b.top;
              })) faults.add('answer box overlaps a clue or button');
            }
            requestAnimationFrame(check);
          };
          window.__detectiveLayout = { first, faults };
          check();
          return true;
        }, id);
        if (!opened) return 'requested case did not open';
        await p.clock.runFor(4250);
        return p.evaluate(() => {
          const { first, faults } = window.__detectiveLayout;
          if (window.__quiz.i !== first + 1) faults.add('next question did not start');
          return faults.size ? [...faults].join(', ') : true;
        });
      });
      ok(result.total > 0 && !result.broken.length,
        `#6639 detective layout at ${width}x${height} (${result.total} cases)` +
        (result.broken.length ? ' — ' + result.broken.join(' | ') : ''));
    }
  } finally {
    await p.setViewportSize(viewport);
    await p.evaluate(() => { window.__fast = true; window.OREN.showMap(); });
  }
}

/* ---------- 6. in the page (skipped with NOBROWSER=1): every activity runs, records its card, no errors ---------- */
async function browser() {
  let chromium; try { ({ chromium } = require('playwright')); } catch (e) { out.push('SKIP browser (no playwright)'); return; }
  const L = require('./lib');
  const b = await chromium.launch(); const ctx = await b.newContext(L.VIEWPORT);
  await ctx.addInitScript(() => { try { localStorage.clear(); } catch (e) { } window.__fast = true; window.__noFamily = true; });
  const p = await ctx.newPage(); const errs = []; p.on('pageerror', e => errs.push(e.message));
  try {
    await p.goto(L.URL); await L.noCoach(p);
    const built = await p.evaluate(() => !!window.READBANK2);
    if (!built) await p.addScriptTag({ content: fillD(fs.readFileSync(path.join(ROOT, 'read-bank2.js'), 'utf8')) });
    await p.evaluate(() => { const O = window.OREN; O.save.story.intro = 1; O.save.set = { brk: 0, hide: {} }; O.save.prof = { an: 'cat', col: '#3a8fc4', love: 'art' }; O.showMap(); });
    const reg = await p.evaluate(() => { const T = window.TAL, R = window.READBANK2; return { reg: !!R._reg, acts: ['read-first', 'read-pw', 'read-wp', 'read-build', 'read-sent', 'story-new', 'write-mix', 'write-paper'].filter(id => T.ACT[id]),
      inStories: T.BUILD.find(x => x.id === 'stories').acts.some(a => a.id === 'story-new'), inWrite: T.BUILD.find(x => x.id === 'write').acts.filter(a => /^write-(mix|paper)$/.test(a.id)).length }; });
    ok(reg.reg && reg.acts.length === 8 && reg.inStories && reg.inWrite === 2, 'register(): library ids kept, story-new + write-mix + write-paper added — ' + JSON.stringify(reg));
    /* the voice layer's full spelling of every word matches the plain form */
    const fsDiff = await p.evaluate(() => window.__fullSpell ? window.READBANK2.words.filter(w => window.__fullSpell(w.w) !== w.plain).map(w => w.w + ' ' + window.__fullSpell(w.w) + '/' + w.plain) : null);
    if (fsDiff && fsDiff.length) warns.push('voice full spelling differs: ' + fsDiff.join(', '));
    const ovOpen = () => p.evaluate(() => !document.querySelector('#ov').hidden);
    const closeOv = () => p.evaluate(() => { const b = [...document.querySelectorAll('#ov .bigbtn')].pop(); if (b) b.click(); });
    const tl = id => p.evaluate(id => window.TAL.S().tl[id] || null, id);
    const sleep = ms => new Promise(r => setTimeout(r, ms));
    /* #3186 the ladder in the page: the saved rung decides the step; answers move it; nothing is said by itself */
    for (const r of [0, 1, 2, 3]) {
      const sh = await p.evaluate(r => { const T = window.TAL, O = window.OREN; T.S().rl = { r, up: 0, dn: 0 }; window.__said = []; const sy = O.say; O.say = (...a) => { window.__said.push(a[0]); return sy && sy.apply(O, a); }; T.ACT['read-ladder'].run(() => { });
        return { id: !!window.__quiz }; }, r);
      await sleep(250);
      const st = await p.evaluate(() => { const w = window.__quiz && window.__quiz.wrap; return { n: w ? w.querySelectorAll('.chs button').length : 0, blank: w ? /___/.test(w.textContent) : false, said: window.__said.length, raw: w ? [...w.querySelectorAll('.tqc .pic')].map(x => x.textContent).filter(t => /[A-Za-z]{2}/.test(t)) : [] }; });
      ok(sh.id && st.n === 3 && (r === 2) === st.blank, '#3186 rung ' + r + ' shows its step (3 options' + (r === 2 ? ', blank' : '') + ')');
      ok(!st.raw.length, '#3186 rung ' + r + ': the picture is a picture, never its key as text (' + st.raw.join(' | ') + ')');
      const before = await p.evaluate(() => JSON.stringify(window.TAL.S().rl));
      await p.evaluate(() => { const q = window.__quiz, c = q.wrap.querySelector('.chs'); c.children[(q.ans + 1) % 3].click(); });
      const after = await p.evaluate(() => window.TAL.S().rl);
      ok(after.dn === 1 && after.up === 0, '#3186 rung ' + r + ': a first-try miss is counted');
      await p.evaluate(() => { document.querySelector('#ov').hidden = true; window.OREN.showMap(); });
    }
    /* #3197 the detective shows the next clue after each wrong guess */
    { await p.evaluate(() => { window.TAL.ACT['read-detective'].run(() => { }); }); await sleep(250);
      const { expected, shown, choices } = await p.evaluate(() => {
        const q = window.__quiz, w = q.wrap;
        const c = window.READBANK2.detective.cases.find(c => 'dt:' + c.id === q.keys[q.i]);
        const expected = c.clues.map(clue => clue.t);
        const readClues = () => [...w.querySelectorAll('.tqc .sent')].map(line => [...line.childNodes].filter(n => !(n.matches && n.matches('.rdb'))).map(n => n.textContent).join(''));
        const buttons = [...w.querySelectorAll('.chs button')];
        const shown = [readClues()];
        buttons[(q.ans + 1) % 3].click();
        shown.push(readClues());
        buttons[(q.ans + 2) % 3].click();
        shown.push(readClues());
        return { expected, shown, choices: buttons.length };
      });
      ok(choices === 3, '#3197 detective: three answer options');
      shown.forEach((lines, misses) => {
        const want = expected.slice(0, misses + 1);
        ok(lines.length === misses + 1 && lines.every((line, i) => line === want[i]),
          '#3197 detective: shows exactly the first ' + (misses + 1) + ' clues in order after ' + misses + ' wrong guesses');
      });
      await p.evaluate(() => { document.querySelector('#ov').hidden = true; window.OREN.showMap(); }); }
    /* #5961 one game = 3 different cases, also when the random draw gives the same case again and again and when cases were asked earlier today */
    { const g = await p.evaluate(() => { const D = window.READBANK2.detective, real = D.item, games = []; let n = 0;
        D.item = (i, fx) => real(Math.floor(n++ / 5) % D.cases.length, fx);   /* each case is drawn 5 times in a row */
        try { for (let k = 0; k < 12; k++) { window.TAL.ACT['read-detective'].run(() => { }); games.push(window.__quiz.keys.slice()); } } finally { D.item = real; }
        for (let k = 0; k < 12; k++) { window.TAL.ACT['read-detective'].run(() => { }); games.push(window.__quiz.keys.slice()); }
        return games; });
      const rep = g.filter(k => k.length !== 3 || new Set(k).size !== 3);
      ok(g.length === 24 && !rep.length, '#5961 a 3-round detective game never repeats a case ' + JSON.stringify(rep.slice(0, 2)));
      await p.evaluate(() => { document.querySelector('#ov').hidden = true; window.OREN.showMap(); }); }
    /* #3186 fix: at rung 3 the picture answers ('@dog') are pictures, never the raw '@' text */
    { let raw = [], pics = 0;
      for (let k = 0; k < 12; k++) {
        await p.evaluate(() => { const T = window.TAL; T.S().rl = { r: 3, up: 0, dn: 0 }; T.ACT['read-ladder'].run(() => { }); });
        await sleep(150);
        const g = await p.evaluate(() => { const w = window.__quiz && window.__quiz.wrap; const bs = w ? [...w.querySelectorAll('.chs button')] : []; return { t: bs.map(x => x.textContent), pic: bs.filter(x => x.querySelector('.pic')).length }; });
        raw = raw.concat(g.t.filter(t => t.includes('@'))); pics += g.pic;
        await p.evaluate(() => { document.querySelector('#ov').hidden = true; window.OREN.showMap(); });
      }
      ok(!raw.length && pics > 0, '#3186 rung 3: picture answers show pictures, no option reads "@" (' + (raw.slice(0, 3).join(' | ') || pics + ' picture cards') + ')'); }
    /* #3186 without __fast (core auto-read ON): rungs 0-2 say only the instruction, never an option or the sentence */
    { const c2 = await b.newContext(L.VIEWPORT); await c2.addInitScript(() => { try { localStorage.clear(); } catch (e) { } window.__noFamily = true; window.__spoken = []; try { const ss = window.speechSynthesis, o = ss.speak.bind(ss); ss.speak = u => { window.__spoken.push(u.text); return o(u); }; } catch (e) { } });
      const p2 = await c2.newPage(); await p2.goto(L.URL); await L.noCoach(p2);
      await p2.evaluate(() => { const O = window.OREN; O.save.story.intro = 1; O.save.set = { brk: 0, hide: {} }; O.save.prof = { an: 'cat', col: '#3a8fc4', love: 'art' }; O.showMap(); });
      for (const r of [0, 1, 2, 3]) {
        await p2.evaluate(r => { window.TAL.S().rl = { r, up: 0, dn: 0 }; window.__spoken.length = 0; window.TAL.ACT['read-ladder'].run(() => { }); }, r);
        await sleep(1500);
        const g = await p2.evaluate(() => { const q = window.__quiz, w = q.wrap, opts = [...w.querySelectorAll('.chs button')].map(x => x.textContent.replace(/🔊/g, '').trim()), sent = (w.querySelector('.sent') || {}).textContent || '';
          let said = (window.OREN.sayNow || '') + ' ' + window.__spoken.join(' ');
          /* #3482 the friend's once-a-day goal line ('today we learn to climb the reading ladder') is spoken at the start of the mission, not a text read by itself; take it out too
          the instruction itself is allowed; take it out first (a decode option such as 'מַ' is a piece of 'מַתְחִילָה', a false hit) */
          const R2 = window.READBANK2, T2 = window.TAL; const gl = window.GOALS && window.GOALS.line ? window.GOALS.line('read-ladder') : '';
          for (const u of [R2.UI.ladDec, R2.UI.pw, R2.UI.ladSent, gl]) for (const v of [u, T2.spk ? T2.spk(u) : u, R2.strip(u)]) said = said.split(v).join(' ');
          said = said.replace(/הַיּוֹם נִלְמַד[^.]*\.|היום נלמד[^.]*\./g, ' ');   /* #3482 the spoken form may be spelled differently (סולם) */
          return { said, opts, sent: sent.replace(/🔊/g, '').trim() }; });
        const hasOpt = g.opts.some(o => o && g.said.includes(o)), hasSent = r < 3 && g.sent && g.said.includes(g.sent.replace(/___.*/, '').trim().split(' ')[0] || '@@');
        ok(!hasOpt && (r === 3 || !hasSent), '#3186 rung ' + r + ': no option and no text read by itself (said: ' + g.said.trim().slice(0, 60) + ')');
        await p2.evaluate(() => { document.querySelector('#ov').hidden = true; window.OREN.showMap(); });
      }
      await c2.close(); }
    async function quizLoop(n = 60) { for (let k = 0; k < n; k++) { if (await ovOpen()) return true;
      await p.evaluate(() => { const q = window.__quiz; if (!q || !q.wrap.isConnected) return; const c = q.wrap.querySelector('.chs'); if (c && c.children[q.ans] && !c.children[q.ans].disabled) c.children[q.ans].click(); }); await sleep(120); } return ovOpen(); }
    async function tilesLoop(n = 300) { for (let k = 0; k < n; k++) { if (await ovOpen()) return true;
      await p.evaluate(() => { const r = window.__rb2; if (!r || !r.row || !r.row.isConnected) return;
        if (r.miss) { const b = [...r.row.children].find(x => x.textContent === r.miss.ans && !x.disabled); if (b) b.click(); return; }
        const b = [...r.row.children].find(x => !x.disabled && x.dataset.t === r.need[r.k]); if (b) b.click(); }); await sleep(60); } return ovOpen(); }
    const run = (id) => p.evaluate(id => window.TAL.ACT[id].run(() => window.OREN.showMap()), id);
    await p.evaluate(() => { window.__br = window.LEARN.bandRound; window.LEARN.bandRound = () => null; });   // #1733 off: these rounds test the stars / passed-level base
    for (const id of ['read-first', 'read-pw', 'read-wp', 'read-sent']) {
      await run(id); const done = await quizLoop(); const r = await tl(id);
      ok(done && r && r.s === 3, `${id}: a full round at level 1, all right → 3 stars on the card`); await closeOv(); await sleep(100);
      const lvId = await p.evaluate(id => Object.keys(window.TAL.S().tl).filter(k => k.startsWith('rb2-' + id.replace('read-', '') + '-')), id);
      ok(lvId.length === 1, `${id}: the level round is recorded (${lvId})`);
    }
    await run('read-build'); ok(await tilesLoop() && ((await tl('read-build')) || {}).s >= 2, 'read-build: syllables in order'); await closeOv();
    ok(await p.evaluate(() => window.READBANK2.level('word')) === 3, 'word level: two strong activities pass a level (4 rounds → level 3; the #1733 same-day rule is switched off here: it is tested at the end)');
    const bt = await p.evaluate(() => window.TAL.STORIES.filter(s => !(['sci', 'math', 'value', 'word'].includes(s.gk) && /[א-ת]/.test(s.goal || '') && !/[\u0591-\u05C7]/.test(s.goal) && s.q.length >= 2 && s.q.length <= 3 && s.les >= 0 && s.les < s.q.length)).map(s => s.t));
    ok(!bt.length, '#355 bedtime stories: a learning goal, 2-3 questions, one about the lesson ' + bt.join(' | '));
    await run('story-new'); await sleep(200);
    const sty = await p.evaluate(() => { const s = document.querySelectorAll('#sTal .sl'); return s.length; }); ok(sty >= 3, 'story-new shows a story (' + sty + ' lines)');
    await p.evaluate(() => [...document.querySelectorAll('#sTal .bigbtn')].pop().click()); ok(await quizLoop() && ((await tl('story-new')) || {}).s === 3, 'story-new: 3 questions → story card recorded'); await closeOv();
    await run('write-mix'); ok(await tilesLoop() && ((await tl('write-mix')) || {}).s >= 2, 'write-mix: copy + missing letter session'); await closeOv();
    await p.evaluate(() => { const S = window.TAL.S(); [1].forEach(L => { S.tl['rb2-mix-' + L] = { s: 3, n: 1 }; }); });
    const plan = await p.evaluate(() => window.__rb2run.mixPlan(2).map(x => x[0]).join(','));
    ok(plan === 'copy,dict,dict,miss,miss,order', 'write-mix level 2 plan: ' + plan);
    await p.evaluate(() => window.__rb2run.mix(() => window.OREN.showMap())); ok(await tilesLoop(), 'write-mix level 2 (dictation, missing letter, sentence order) runs to the end'); await closeOv();
    await run('write-paper'); await sleep(150);
    await p.evaluate(() => [...document.querySelectorAll('#sTal .bigbtn')].pop().click()); await sleep(150);
    const chkTxt = await p.evaluate(() => document.querySelector('#sTal').textContent);
    ok(/בּוֹא נִבְדֹּק/.test(chkTxt), 'write-paper: the check screen follows the task');
    await p.evaluate(() => [...document.querySelectorAll('#sTal .bigbtn')].pop().click()); await sleep(150);
    ok(await ovOpen() && ((await tl('write-paper')) || {}).s === 3, 'write-paper: done → card recorded'); await closeOv();
    const lvTxt = await p.evaluate(() => window.READBANK2.levelOf('read-pw')); ok(/^רמה \d\/7/.test(lvTxt) && !/[\u0591-\u05C7]/.test(lvTxt), 'levelOf() for the parents: ' + lvTxt);
    await p.evaluate(() => { window.LEARN.bandRound = window.__br; });
    /* #1733 reading words: a perfect fast round of read-pw moves the word level up the same day (the passed-level base alone stays) */
    {
      await p.evaluate(() => { const S = window.TAL.S(); Object.keys(S.tl).filter(k => /^rb2-/.test(k)).forEach(k => delete S.tl[k]); const st = window.LEARN.state(); st.ad = {}; document.querySelector('#ov').hidden = true; });
      const lv0 = await p.evaluate(() => window.READBANK2.level('word'));
      await run('read-pw'); await quizLoop();
      const lv1 = await p.evaluate(() => window.READBANK2.level('word'));
      ok(lv1 === lv0 + 1, `#1733 read-pw: a perfect fast round → word level ${lv0} → ${lv1} the same day`);
      const rows = await p.evaluate(() => { const O = window.OREN, e = (((O.save.alog || {})[O.today()]) || {}).e || []; return e.filter(x => x[1] === 'read-pw' && x[6] === 'l').map(x => x[7]); });
      ok(rows.length >= 1 && rows[rows.length - 1].lc === 'u' && rows[rows.length - 1].lv === lv1, '#1733 read-pw: the parent day log has the level-change row ' + JSON.stringify(rows));
      /* review of #1817: 'again' after the level-up plays the NEW level (not the old one), so the next step never skips a level */
      await p.evaluate(() => { window.__lvs = []; const f = window.LEARN.bandRound; window.LEARN.bandRound = (k, r) => { window.__lvs.push(r.lv); return f(k, r); }; });
      await p.evaluate(() => document.querySelector('#ov .bigbtn.plain').click()); await sleep(150); await quizLoop();
      const ag = await p.evaluate(() => ({ lvs: window.__lvs, lv: window.READBANK2.level('word'), id: !!window.TAL.S().tl['rb2-pw-' + window.__lvs[0]] }));
      ok(ag.lvs.length === 1 && ag.lvs[0] === lv1 && ag.id, `#1733 read-pw 'again' after the level-up plays level ${lv1} (played: ${JSON.stringify(ag.lvs)})`);
      const rows2 = await p.evaluate(() => { const O = window.OREN, e = (((O.save.alog || {})[O.today()]) || {}).e || []; return e.filter(x => x[1] === 'read-pw' && x[6] === 'l').map(x => x[7].lv); });
      ok(ag.lv === Math.min(7, lv1 + 1) && rows2.every((v, k) => k === 0 || v === rows2[k - 1] + 1), `#1733 read-pw: each level-up row is one step from a level he played ${JSON.stringify(rows2)}`);
      await p.evaluate(() => { window.LEARN.bandRound = window.__br; });
      await closeOv();
      await p.evaluate(() => { const st = window.LEARN.bandRound('rb2-word', { n: 5, ok: 5, ms: [1000, 1000, 1000, 1000, 1000], max: 7, base0: 7, base1: 7 }); });
      ok(await p.evaluate(() => window.READBANK2.level('word')) <= 7, '#1733 word level never above the max');
    }
    if (L.variant !== 'phone') await detectiveLayout(p);
    ok(!errs.length, 'no page errors' + (errs.length ? ': ' + errs.slice(0, 3).join(' | ') : ''));
  } catch (e) { ok(false, 'browser run: ' + e.message); }
  await b.close();
}
/* #1000 the parent's own words in "read a sentence" (pure part): invented words only */
{
  const W = { n: ['בּוּבּוּלָה', 'קִיקִי'], p: 'נִמְרוֹדוֹן', f: 'חֲמוּצִים' };
  ok(R.ownSents(null).length === 0 && R.ownSents({}).length === 0 && R.ownSents({ n: [], p: '', f: ' ' }).length === 0 && R.ownSents({ p: 'א' }).length === 0, '#1000 no words (or unusable ones): no own sentence at all');
  const S = R.ownSents(W);
  ok(S.length === 3 && ['f', 'p', 'n'].every(k => S.some(x => x.kind === k)), '#1000 one sentence per kind of word');
  for (const x of S) {
    chk(x.t.includes(x.a), 'sentence has the answer ' + x.kind); chk(x.q && x.ds.length === 2 && !x.ds.includes(x.a), 'two other answers ' + x.kind);
    chk(/^own-[fpn]$/.test(x.key) && !x.key.includes(x.a), 'key is the kind only ' + x.kind);
    chk(x.ds.every(d => NIK.test(d)), 'wrong answers have nikud ' + x.kind);
    chk(![...W.n, W.p, W.f].some(w => x.ds.includes(w)), 'a wrong answer is never one of the parent\'s words ' + x.kind);
  }
  flush('#1000 each own sentence: the typed word is the answer, two common wrong answers, key = kind only');
  ok(S.find(x => x.kind === 'f').t === 'אֲנִי אוֹהֵב חֲמוּצִים.' && S.find(x => x.kind === 'p').t === 'יֵשׁ לִי נִמְרוֹדוֹן.' && /^(בּוּבּוּלָה|קִיקִי) וַאֲנִי מְשַׂחֲקִים\.$/.test(S.find(x => x.kind === 'n').t), '#1000 the sentence shapes (word as typed, with the nikud he fixed)');
  const clash = R.ownSents({ p: 'כֶּלֶב', f: 'לֶחֶם', n: ['אַבָּא'] }), ok2 = clash.every(x => x.ds.length === 2 && !x.ds.some(d => d.replace(/[֑-ׇ]/g, '') === x.a.replace(/[֑-ׇ]/g, '')));
  ok(ok2, '#1000 a word that is also a common answer is never offered twice');
  const src = fs.readFileSync(path.join(ROOT, 'read-bank2.js'), 'utf8');
  ok(!/בובולה|קיקי|נמרודון|חמוצים/.test(src.replace(/[֑-ׇ]/g, '')), '#1000 no family word is written in the source');
}

/* ---- #3186 the reading ladder: decoding -> word -> sentence -> comprehension; synthetic fixtures only ---- */
{
  const L = R.ladder;
  ok(L && L.RUNGS.join() === 'decode,word,sentence,comprehension', '#3186 four rungs in order');
  let s = { r: 0, up: 0, dn: 0 };
  s = L.next(s, true); s = L.next(s, true); ok(s.r === 0, '#3186 two right do not move up yet');
  s = L.next(s, true); ok(s.r === 1 && s.up === 0 && s.dn === 0, '#3186 three right in a row move up one rung');
  s = L.next(s, false); ok(s.r === 1, '#3186 one miss does not move down');
  s = L.next(s, false); ok(s.r === 0, '#3186 two misses in a row move down one rung');
  let t = { r: 0, up: 0, dn: 0 }; for (let i = 0; i < 40; i++) t = L.next(t, true);
  ok(t.r === 3, '#3186 the top rung stays the top');
  let b = { r: 0, up: 0, dn: 0 }; for (let i = 0; i < 6; i++) b = L.next(b, false);
  ok(b.r === 0, '#3186 the bottom rung stays the bottom');
  ok(L.next({ r: 2, up: 2, dn: 0 }, false).up === 0, '#3186 a miss resets the right-in-a-row count');
  ok(L.fix({ r: 9, up: -1 }).r === 3 && L.fix(null).r === 0 && L.fix({ r: 'x' }).r === 0, '#3186 a broken saved state is repaired');
  const NIKV = /[\u05B4\u05B5\u05B6\u05B7\u05B8\u05B9\u05BB]/;
  for (let rung = 0; rung < 4; rung++) {
    for (let k = 0; k < 60; k++) {
      const it = L.item(rung, 7, 3, k % 2 ? () => (k * 0.137) % 1 : Math.random);
      chk(it && it.rung === rung, 'item has its rung ' + rung);
      chk(it.opts.length === 3 && new Set(it.opts).size === 3, 'three different options, rung ' + rung);
      chk(it.ans >= 0 && it.ans < 3, 'answer index, rung ' + rung);
      chk(it.opts.every(o => NIK.test(o) || o[0] === '@'), 'every option has nikud, rung ' + rung);
      chk(rung === 3 ? it.say === it.q : it.say === [R.UI.ladDec, R.UI.pw, R.UI.ladSent][rung], 'only the instruction is said on rung ' + rung);
      if (rung === 0) chk(it.opts.every(o => letters(o).length === 1 && NIKV.test(o)) && new Set(it.opts.map(o => R.strip(o))).size === 1, 'decode: one letter, three vowels');
      if (rung === 2) chk(/_{3}/.test(it.pr) && it.opts[it.ans].length > 0, 'sentence rung has a blank');
      if (rung === 3) chk(it.pr.includes(it.q), 'comprehension shows the sentence and a question');
    }
    flush('#3186 fixtures at rung ' + rung + ': item shape');
  }
  { const shin = R.words.filter(w => w.pic && /^[\u05E9][\u05B0-\u05C7]*[\u05C1\u05C2]/.test(w.w)); let n = 0;
    for (let k = 0; k < 400 && shin.length; k++) { const it = L.item(0, 7, 3, () => (k * 0.0173 + n++ * 0.071) % 1); if (/^\u05E9/.test(it.opts[it.ans])) chk(it.opts.every(o => /[\u05C1\u05C2]/.test(o)), 'shin options keep the dot ' + it.opts.join(',')); }
    flush('#3186 rung 0: a shin / sin option always has its dot'); }
  { const fx = { ans: a => a[0] === '@' ? '<span class="pic">' + a.slice(1) + '</span>' : a, nk: t => t, spk: t => t }; let seen = 0;
    for (let k = 0; k < 120; k++) { const it = L.item(3, 7, 1 + k % 3, () => (k * 0.0617) % 1, fx); if (it.cls === 'picb') seen++;
      chk(it.opts.every(o => !o.includes('@')), 'rung 3 option has no raw "@": ' + it.opts.join(',')); chk(it.opts[it.ans] !== undefined, 'rung 3 answer index'); }
    chk(seen > 0, 'some rung 3 items have picture answers');
    flush('#3186 rung 3: picture answers go through the page formatter (no option text contains "@")'); }
  const d = L.item(0, 7, 3, () => 0.3);
  ok(L.item(1, 7, 3, () => 0.3).opts.every(o => /[א-ת]/.test(o)), '#3186 word rung options are written words');
  ok(d.opts.indexOf(d.opts[d.ans]) === d.ans, '#3186 decode answer index points at an option');
}
/* ---- #3197 D4 the reading detective: sentence clues, a wrong guess shows the next clue; synthetic fixtures only ---- */
{
  const Dt = R.detective;
  ok(Dt && Dt.cases.length >= 4, '#3197 the detective has cases');
  for (const c of Dt.cases) {
    chk(c.clues.length === 3 && c.opts.length === 3 && c.ans >= 0 && c.ans < 3, 'case shape ' + c.id);
    chk(c.clues.every(x => NIK.test(x.t) && x.p && !NIK.test(x.p)), 'clues have nikud and a plain copy ' + c.id);
    chk(c.clues.every(x => x.out.every(i => i !== c.ans)), 'a clue never rules out the answer ' + c.id);
    const gone = new Set(c.clues.flatMap(x => x.out));
    chk(gone.size === 2 && !gone.has(c.ans), 'after the last clue only the answer is left ' + c.id);
    chk(c.clues.slice(0, 1).every(x => new Set(x.out).size < 2), 'the first clue alone does not solve it ' + c.id);
  }
  flush('#3197 clue fixtures lead to the right answer');
  /* #5961 the facts, written by hand and apart from the game's own `out` lists: for which animals each clue is true.
     'yes' = surely true, 'no' = surely false; an animal in neither is in doubt (a whale may be awake at night), and a clue may not rely on it. */
  const FACTS = {
    'הוא לא גר במים.': { yes: ['dog', 'bird'], no: ['fish'] },
    'יש לו ארבע רגלים.': { yes: ['dog'], no: ['bird', 'fish'] },
    'הוא אומר הב הב.': { yes: ['dog'], no: ['bird', 'fish'] },
    'הוא לא גר בים.': { yes: ['cat', 'owl'], no: ['whale'] },
    'יש לו כנפיים.': { yes: ['owl'], no: ['cat', 'whale'] },
    'הוא אומר הו הו.': { yes: ['owl'], no: ['cat', 'whale'] },
    'הוא רץ מהר.': { yes: ['cat'], no: ['turtle'] },
    'אין לו כנפיים.': { yes: ['cat', 'turtle'], no: ['bird'] },
    'הוא אומר מיאו.': { yes: ['cat'], no: ['bird', 'turtle'] },
    'הוא לא שוחה.': { yes: ['owl'], no: ['fish'] },
    'הוא לא הולך לאט.': { yes: ['owl'], no: ['turtle'] },
    'הוא טס בשמים.': { yes: ['owl'], no: ['fish', 'turtle'] } };
  const unusedFacts = new Set(Object.keys(FACTS));
  for (const c of Dt.cases) {
    const left = new Set(c.opts);
    for (const x of c.clues) {
      unusedFacts.delete(x.p);
      const f = FACTS[x.p]; if (!f) { chk(false, c.id + ': no facts for the clue ' + x.p); continue; }
      chk(tok(x.t).length === tok(x.p).length && tok(x.t).every((w, i) => !plainOK(w, tok(x.p)[i])), c.id + ': the nikud and the plain text differ: ' + x.p);
      chk(f.yes.includes(c.opts[c.ans]), c.id + ': the clue is not surely true for the answer: ' + x.p);
      x.out.forEach(i => chk(f.no.includes(c.opts[i]), c.id + ': "' + x.p + '" does not surely rule out ' + c.opts[i]));
      f.no.forEach(a => left.delete(a));
    }
    chk(left.size === 1 && left.has(c.opts[c.ans]), c.id + ': after the 3 clues left: ' + [...left]);
  }
  flush('#5961 every clue surely rules out what it says, after the 3 clues only the answer is left');
  for (const clue of unusedFacts) chk(false, 'unused facts for the clue ' + clue);
  flush('#5961 every facts row is used by a case');
  const spoken = R.speakList();
  for (const c of Dt.cases) c.clues.forEach(x => chk(spoken.includes(x.t), x.p));
  flush('#5961 every clue is in the list the audio is made from after a deploy');
  const c0 = Dt.cases[0];
  const it = Dt.item(Dt.cases.indexOf(c0));
  ok(it.pr.includes(c0.clues[0].t) && !it.pr.includes(c0.clues[1].t), '#3197 only the first clue shows at the start');
  ok(it.opts[it.ans] === '@' + c0.opts[c0.ans], '#3197 the answer option is the right picture');
  ok(it.say === R.UI.detQ && it.key === 'dt:' + c0.id, '#3197 only the question is said by itself');
  for (let k = 0; k < 30; k++) { const x = Dt.item(); chk(x.opts.length === 3 && x.opts[x.ans][0] === '@', 'random item shape'); }
  flush('#3197 random items');
  const src = fs.readFileSync(path.join(ROOT, 'read-bank2.js'), 'utf8');
  ok(/read-detective/.test(src), '#3197 the detective is a library card');
}
(async () => {
  if (!process.env.NOBROWSER) await browser();
  out.forEach(l => console.log(l));
  if (process.env.WARN) warns.forEach(w => console.log('WARN ' + w)); else if (warns.length) console.log(`(${warns.length} proofreading hints — WARN=1 to list them)`);
  console.log(`RESULT read-bank2 ${pass} ${fail}`);
  process.exitCode = fail ? 1 : 0;
})();
