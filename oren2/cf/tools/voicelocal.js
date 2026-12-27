/* #5761 the local pronunciation checker: does a clip say what the author's nikud says? No sentence and no clip goes to an outside service.
   target = the author's nikud (nikud.js pairs) + the word list (voice-words.json) -> sounds, by the open phoneme tool phonikud (voicelocal.py);
   heard  = the clip -> sounds, by a local open speech model (voicelocal.py);
   judge()  compares the two word by word: a wrong word, a missing word or an extra word fails the clip.
   Used by voicecheck.js --local (every clip) and --local --measure (against the parent's marks). Test: tests/voicelocal.test.js */
const path = require('path'), { spawn } = require('child_process'), { sid } = require('./shortid.js'), { asLetter } = require('./nikud.js');

/* ---- Hebrew text (also used by voicecheck.js) ---- */
const plain = s => s.replace(/[֑-ׇ]/g, '');
const tokens = s => (s.match(/[\u0590-\u05BD\u05BF-\u05FF]+/g) || [])   /* maqaf splits words */.filter(t => /[א-ת]/.test(t));
const mat = s => plain(s).replace(/[^א-ת]/g, '').replace(/[וי]/g, '').replace(/[ךםןףץ]/g, c => 'כמנפצ'['ךםןףץ'.indexOf(c)]);

/* respelling variants for the parent: plain, vowel letters (a → א in an open syllable, like אחאדות; i → י; o/u → ו), nikud */
function variants(word, want) {
  const g = want.normalize('NFD').match(/[א-ת][֑-ׇ]*/g) || [];
  const isV = k => /[ִ-ׇֻ]/.test(k);
  const mk = all => g.map((x, i) => { const l = x[0], k = x.slice(1), n = g[i + 1]; if (!n || l === 'ו' || l === 'י') return l;
    const open = isV(n.slice(1)) || 'וי'.includes((g[i + 2] || ' ')[0]);
    if (/[ַָ]/.test(k) && !'אהע'.includes(n[0]) && (all || open)) return l + 'א';
    if (/ִ/.test(k) && n[0] !== 'י') return l + 'י';
    if (/[ֹֻ]/.test(k) && n[0] !== 'ו') return l + 'ו';
    return l; }).join('');
  const L = [word, mk(false), mk(true), want.normalize('NFC')].filter(v => v && /^[֑-״'\- ]{1,60}$/.test(v));
  return [...new Set(L)].slice(0, 4);
}

/* the numbers the site says in words: the one place (#5765), plain spelling, as the page sends them */
const heNum = require('../../numbers.js').text;

/* ---- 1. how each spoken word should sound, in nikud: [{w, n: [reading, ...] | null}] (null = nothing says how it sounds) ---- */
const UNIT = new Set('אחד שנים שניים שלושה ארבעה חמישה שישה שבעה שמונה תשעה'.split(' '));
const PRE = { 'ו': ['וְ', 'וּ'], 'ל': ['לְ'], 'ב': ['בְּ'], 'מ': ['מִ', 'מֵ'], 'ה': ['הַ'], 'כ': ['כְּ'], 'ש': ['שֶׁ'] };
function listed(w, prev, next, say) {   // prev, next: the neighbour with only a space between, else ''
  if (w === 'עשר' && UNIT.has(prev.replace(/^[ולבמהכש](?=[א-ת]{3})/, ''))) return ['עָשָׂר'];
  if (w === 'עשרה' && /^(.?אחת|.?שתים|.?שלוש|.?ארבע|.?חמש|.?שש|.?שבע|.?שמונה|.?תשע)$/.test(prev)) return ['עֶשְׂרֵה'];
  if (w === 'שמונה' && next === 'עשר') return ['שְׁמוֹנָה'];
  if (w === 'שמונה' && next === 'עשרה') return ['שְׁמוֹנֶה'];
  return Object.hasOwn(say, w) ? say[w].split('|') : null;
}
/* the same word in full and in short spelling: one only leaves letters out (שלש = שלוש, but שליש is another word) */
const within = (a, b) => { let i = 0; for (const c of b) if (c === a[i]) i++; return i === a.length; }, spelling = (a, b) => within(a, b) || within(b, a);
function reading(t, n, words) {
  const say = words.say, nfd = Object.fromEntries(Object.entries(say).map(([k, v]) => [k.normalize('NFD'), v]));
  const said = heNum(t), W = [...said.matchAll(/[\u05D0-\u05EA]+(?:\u05F4[\u05D0-\u05EA]+)*|=/g)]   /* ״ keeps a short form (ס״מ) one word */, A = tokens(n); let j = 0;
  const and = L => [...new Set(L.flatMap(v => { const e = v.normalize('NFD').replace(/^ו[\u05B7\u05B8\u05BC](?=[א-ת])/, 'וְ'); return e === v.normalize('NFD') ? [v] : [v, e.normalize('NFC')]; }))];   // "and": ve is said for u and va too
  const out = W.map((m, i) => { const w = m[0]; if (w === '=') return { w, n: null }; const joined = k => W[k] && W[k + 1] && said.slice(W[k].index + W[k][0].length, W[k + 1].index) === ' ';
    const k = mat(w) ? A.slice(j, j + 4).findIndex(a => mat(a) === mat(w) && spelling(plain(a), w) && (plain(a).endsWith('ו') || !w.endsWith('ו'))) : A.slice(j, j + 2).findIndex(a => plain(a) === w);
    if (k >= 0) { const a = A[j + k]; j += k + 1; if (/[\u05B0-\u05BC\u05C7]/.test(a)) return { w, n: (nfd[a.normalize('NFD')] || a).split('|') }; }
    const prev = joined(i - 1) ? W[i - 1][0] : '', next = joined(i) ? W[i + 1][0] : '';
    const own = listed(w, prev, next, say); if (own) return { w, n: own };
    if (Object.hasOwn(words.names, w) && (w.length > 1 || asLetter(said, m.index))) return { w, n: [words.names[w]] };   // a letter or a short form, said by its name
    const rest = PRE[w[0]] && listed(w.slice(1), prev, next, say);
    const pre = w[0] === 'ו' && rest && /^([בומפ]|.[\u05C1\u05C2\u05BC]*\u05B0)/.test(rest[0].normalize('NFD')) ? ['וּ', 'וְ'] : PRE[w[0]];   // וּשְׁתֵּי, וְאַרְבַּע
    return { w, n: rest ? pre.flatMap(p => rest.map(r => p + r)) : null }; });
  return out.map(x => x.n ? { ...x, n: and(x.n) } : x);
}
/* the test's list: number words (0-1000, both genders) and plural commands that have no reading */
const missingSay = words => { const S = new Set(Object.values(words.cmd));
  for (let i = 0; i <= 1000; i++) for (const s of [i + '', i + ' ילדים', i + ' ילדות']) for (const w of heNum(s).split(' ')) if (!w.startsWith('ילד')) S.add(w);
  return [...S].filter(w => !reading(w, '', words)[0].n); };

/* ---- 2. the sounds: one letter a sound, without what a listener cannot tell apart (stress, glottal stop, h, the y of "ey") ---- */
const sounds = ipa => ipa.normalize('NFD').replace(/tʃ/g, 'C').replace(/dʒ/g, 'J').replace(/ts/g, 'c').replace(/[ɡ]/g, 'g').replace(/[χxħ]/g, 'X').replace(/[ʁrɾʀ]/g, 'R').replace(/ʃ/g, 'S').replace(/ʒ/g, 'Z').replace(/w/g, 'v')
  .replace(/ej(?![aeiou])/g, 'e').replace(/[^a-zCJXRSZ]/g, '').replace(/h/g, '').replace(/([a-zA-Z])\1+/g, '$1');
const targets = (words, ipa) => words.map((x, i) => ({ w: x.w, alts: ipa[i] ? [...new Set(ipa[i].map(sounds))].filter(Boolean) : null }));
const VOWEL = 'aeiou', LIMITS = [1, 1.5, 2];   // the sound errors that make a word wrong, strictest first; tune() picks one on the parent's marks
const sub = (a, b) => a === b ? 0 : VOWEL.includes(a) !== VOWEL.includes(b) ? 1.5 : 1;
/* sounds between words that are a word of their own: three of them, or a short syllable ("lo", "ze", "im"): an added "lo" turns a sentence around.
   Not caught: one sound alone ("a", also what is left of "ha"), and a short word that melts into its neighbour ("lo or" is heard as "lor") */
const isExtra = g => g.length >= 3 || /[^aeiouj]/.test(g) && /[aeiou]/.test(g);
/* the cheapest way from the target sounds to the heard ones; each error counts for its word, whole extra words apart */
function align(P, H) {   // P = one list of sounds a word (null = no reading: takes any sounds)
  const T = P.flatMap((p, w) => p === null ? [{ w, any: 1 }] : [...p].map((c, i) => ({ w, c, first: i === 0 }))), n = T.length, m = H.length;
  const insc = (i, c) => T[i - 1] && T[i - 1].any ? 0.01 : c === 'e' || c === 'j' ? 0.25 : 1;                 // a shva may be said as e
  /* a sound left out: free when the word before ends in it ("shita achadot" is said, and written by sounds(), as one a) */
  const delc = i => { const t = T[i - 1], q = T[i - 2]; return t.any ? 0 : t.first && q && !q.any && q.c === t.c ? 0.01 : 1; };
  const D = Array.from({ length: n + 1 }, () => new Float64Array(m + 1));
  for (let i = 0; i <= n; i++) for (let j = 0; j <= m; j++) { if (!i && !j) continue; let b = Infinity;
    if (i) b = D[i - 1][j] + delc(i);
    if (j) b = Math.min(b, D[i][j - 1] + insc(i, H[j - 1]));
    if (i && j && !T[i - 1].any) b = Math.min(b, D[i - 1][j - 1] + sub(T[i - 1].c, H[j - 1]));
    D[i][j] = b; }
  const err = P.map(() => 0), gap = new Map(); let i = n, j = m; const eq = (a, b) => Math.abs(a - b) < 1e-6;
  while (i || j) { const t = T[i - 1];
    if (i && j && !t.any && eq(D[i][j], D[i - 1][j - 1] + sub(t.c, H[j - 1]))) { const s = sub(t.c, H[j - 1]); err[t.w] += s; i--; j--; }
    else if (j && eq(D[i][j], D[i][j - 1] + insc(i, H[j - 1]))) { const inside = i && i < n && T[i].w === t.w, c = insc(i, H[j - 1]);
      if (inside) err[t.w] += c; else if (!(t && t.any) && !(T[i] && T[i].any)) gap.set(i, (gap.get(i) || '') + H[j - 1]); j--; }
    else { err[t.w] += delc(i); i--; } }
  return { cost: D[n][m], err, gap: [...gap.values()] };
}
function judge(words, heard, limit = LIMITS[0]) {
  const H = sounds(heard), P = words.map(x => x.alts && x.alts.length ? x.alts[0] : null); let best = align(P, H);
  words.forEach((x, i) => (x.alts || []).slice(1).forEach(a => { const Q = P.slice(); Q[i] = a; const r = align(Q, H); if (r.cost < best.cost) { best = r; P[i] = a; } }));
  /* a missing word: without it the rest fits, better by most of its own sounds */
  const missing = [], wrong = [], gone = P.map(() => false), left = () => P.map((p, i) => gone[i] ? '' : p);
  P.forEach((p, i) => { if (!p || p.length < 2 || best.err[i] < limit) return; gone[i] = true; const r = align(left(), H);
    if (best.cost - r.cost >= 0.75 * p.length) { best = r; missing.push(i); } else gone[i] = false; });
  P.forEach((p, i) => { if (p !== null && !gone[i] && best.err[i] >= limit) wrong.push(i); });
  const extra = best.gap.filter(isExtra).length, unknown = P.filter(p => p === null).length;
  return { ok: !missing.length && !wrong.length && !extra && !!H.length, wrong, missing, extra, unknown, heard: H.length };
}

/* ---- 3. the measurement against the parent's marks: rows {good, passed} ---- */
function measure(rows) {
  const B = rows.filter(r => !r.good), G = rows.filter(r => r.good), caught = B.filter(r => !r.passed).length, alarms = G.filter(r => !r.passed).length;
  const few = B.length < 10 || G.length < 10, sharp = caught >= 0.9 * B.length, calm = alarms <= 0.1 * G.length;   // "9 of 10" needs ten
  return { bad: B.length, caught, good: G.length, alarms, few, sharp, calm, pass: !few && sharp && calm };
}

/* #6016 rows {t, good, passed: {limit: heard as right}} cut in two halves, good and bad alike; the marks of one sentence stay together */
function parts(rows) {
  const by = new Map(), out = [[], []]; for (const r of rows) by.set(r.t, (by.get(r.t) || []).concat(r));
  for (const [, g] of [...by].sort(([a], [b]) => sid(a) < sid(b) ? -1 : 1)) { const has = p => g.reduce((s, r) => s + p.filter(o => o.good === r.good).length, 0); out[has(out[1]) < has(out[0]) ? 1 : 0].push(...g); }
  return out;
}
/* the limit is chosen on the first half only (both bars met, then the most caught for the fewest alarms, then the strictest) and checked on the half
   kept aside: PASS = ten marks of each kind, some of each kept aside, and both bars met on that half and on all marks */
function tune(rows) {
  const [first, aside] = parts(rows), at = (L, limit) => measure(L.map(r => ({ good: r.good, passed: r.passed[limit] })));
  const share = (n, of) => of ? n / of : 0, score = m => (m.sharp && m.calm ? 10 : 0) + share(m.caught, m.bad) - share(m.alarms, m.good);
  const limit = LIMITS.reduce((a, b) => score(at(first, b)) > score(at(first, a)) ? b : a);
  const all = at(rows, limit), held = at(aside, limit), part = ({ bad, caught, good, alarms }) => ({ bad, caught, good, alarms });
  const sharp = all.sharp && held.sharp, calm = all.calm && held.calm;
  const few = all.few || !held.bad || !held.good;   // nothing of a kind kept aside = nothing was checked there
  return { ...all, few, sharp, calm, pass: !few && sharp && calm, limit, tune: part(at(first, limit)), held: part(held) };
}

/* the parent's marks as evidence: the newest mark of each Hebrew clip; remade(x) = the clip was made again after the mark, so it is not what he heard */
function marked(marks, remade = () => false) { const by = new Map();
  for (const x of [...marks].sort((a, b) => (a.at || 0) - (b.at || 0))) if (x.v.startsWith('he-')) by.set(x.v + '|' + x.r + '|' + x.t, x);
  return [...by.values()].filter(x => !remade(x)).map(x => ({ t: x.t, v: x.v, r: x.r, good: !!x.ok })); }

/* was the clip of this bad mark probably made again since? a word he flagged is in the site's dictionary now, or he chose a spelling for a word of it later */
const repaired = (x, dict, votes) => !x.ok && ((x.w || []).some(w => Object.hasOwn(dict, w)) || Object.entries(votes).some(([k, v]) => ((v && v.at) || 0) > (x.at || 0) && tokens(x.t).map(plain).includes(plain(k.split('#')[0]))));

/* the author's nikud of a sent text, from the pairs pregen keeps on this machine (nikud.js): the pair itself, or the same sentence with other numbers */
function nikudOf(pairs) { const by = new Map(), shape = new Map(), num = s => s.replace(/\d+/g, '#');
  for (const p of pairs) { const n = p.n.replace(/[\u2062-\u2064]/g, ''); by.set(p.t, n); if (/\d/.test(p.t) && (n.match(/\d+/g) || []).join() === p.t.match(/\d+/g).join()) shape.set(num(p.t), num(n)); }
  return t => { if (by.has(t)) return by.get(t); const s = /\d/.test(t) && shape.get(num(t)), d = t.match(/\d+/g) || []; let i = 0; return s ? s.replace(/#/g, () => d[i++]) : ''; }; }

/* ---- 4. one clip. io: target(nikud list) -> sounds, hear(clip) -> sounds, clip() -> the live clip or null, make(text) -> a clip that is not stored
   (null = no budget), store(t, only) -> the live clip made again with these spellings ----
   -> {st: 'ok' | 'fix' (made again, now right) | 'bad' (for a person to hear) | 'wait' (wrong, not tried yet) | 'none' (no clip), words: the wrong ones} */
const put = (t, only) => heNum(t).replace(/[\u0590-\u05FF]+/g, w => only[w] || w);   // like the site's fixText()
function retryForms(words, r) {   // other input forms of the words that failed (all of them when none is named): nikud, then respellings
  const at = [...new Set([...r.wrong, ...r.missing])], L = (at.length ? at : words.map((x, i) => i)).map(i => words[i]).filter(x => x.n), out = [];
  const add = f => { const o = {}; for (const x of L) { const v = f(x); if (v && v !== x.w) o[x.w] = v; } if (Object.keys(o).length && !out.some(p => JSON.stringify(p) === JSON.stringify(o))) out.push(o); };
  add(x => x.n[0].normalize('NFC')); for (const k of [0, 1]) add(x => variants(x.w, x.n[0]).filter(v => v !== x.w && !/[\u05B0-\u05BC]/.test(v))[k]);
  return out;
}
async function checkClip(t, n, dict, io, limit) {
  const words = reading(t, n, dict), flat = await io.target(words.flatMap(x => x.n || [])); let k = 0;
  const T = targets(words, words.map(x => x.n && x.n.map(() => flat[k++]))), test = async b => { const r = judge(T, await io.hear(b), limit); if (r.ok) return r;
    const q = judge(T, await io.hear(b, true), limit), at = new Set([...q.wrong, ...q.missing]), both = L => L.filter(i => at.has(i));   // a second listen: the model mishears a sound here and there, a real error is there again
    const wrong = both(r.wrong), missing = both(r.missing), extra = Math.min(r.extra, q.extra);
    return { ...r, wrong, missing, extra, ok: !wrong.length && !missing.length && !extra && !!(r.heard || q.heard) }; };
  const live = await io.clip(); if (!live) return { st: 'none', words: [] };
  const r = await test(live), out = st => ({ st, words: [...new Set([...r.wrong, ...r.missing])].sort((a, b) => a - b).map(i => words[i].w), extra: r.extra, unknown: r.unknown });
  if (r.ok) return out('ok'); if (!io.make) return out('wait');
  for (const only of retryForms(words, r)) { const b = await io.make(put(t, only)); if (!b) return out('wait');
    if (!(await test(b)).ok) continue;
    if (!await io.store(t, only)) return out('wait');
    const now = await io.clip(); if (now && (await test(now)).ok) return { ...out('fix'), only }; }
  return out('bad');
}

/* ---- 5. the two local tools, in one python process (voicelocal.py): JSON lines in and out; its errors carry a type, never a text ---- */
function ear({ python = process.env.VOICE_PY || 'python3', env = process.env } = {}) {
  const p = spawn(python, [path.join(__dirname, 'voicelocal.py')], { stdio: ['pipe', 'pipe', 'ignore'], env }), wait = []; let buf = '', dead = null;
  const end = why => { dead = dead || new Error(why); wait.splice(0).forEach(w => w[1](dead)); };
  p.on('error', e => end('voicelocal.py: ' + e.code)); p.on('exit', c => end('voicelocal.py stopped: ' + c)); p.stdin.on('error', () => {});
  p.stdout.setEncoding('utf8').on('data', d => { buf += d; let i; while ((i = buf.indexOf('\n')) >= 0) { const o = JSON.parse(buf.slice(0, i)), w = wait.shift(); buf = buf.slice(i + 1); if (w) o.err ? w[1](Object.assign(new Error('voicelocal.py: ' + o.err), { code: o.err })) : w[0](o.out); } });
  const ask = o => dead ? Promise.reject(dead) : new Promise((y, n) => { wait.push([y, n]); p.stdin.write(JSON.stringify(o) + '\n'); });
  return { target: L => ask({ target: L }), hear: (b, again) => ask({ hear: b.toString('base64'), again: !!again }), close: () => p.stdin.end() };
}

module.exports = { plain, tokens, mat, variants, heNum, reading, missingSay, sounds, targets, judge, LIMITS, measure, parts, tune, marked, repaired, nikudOf, checkClip, ear };
