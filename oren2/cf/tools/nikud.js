/* #5760 the author's nikud next to every sent sentence: a pair {t, v, r, n}: t = the text the voice gets, n = the author's text with its nikud.
   Used by pregen.js (keeps the pairs on this machine only) and tests/nikud.test.js. The page hooks are in core.html (window.__nikLog, window.__nikSrc).
   In n, a part the caller stripped before say() is wrapped per word in \u2062 (nikud only removed) or \u2064 (spelled in full), invisible: gives(n) === t. */
const fs = require('fs'), path = require('path'), os = require('os');
const NUM = require('../../numbers.js');
/* NOT inside ~/.cache/oren-pregen: the deploy workflow uploads that folder to the Actions cache, and the pair file of the real build stays here */
const DIR = path.join(os.homedir(), '.cache', 'oren-pregen-nikud'), FILE = 'pairs.json';

/* init script of the page (runs before the game): collects what the game says and pairs it */
const PAGE = () => {
  window.__nikRaw = [];
  window.__nikLog = (t, en, v, r) => { window.__nikRaw.push([String(t), !!en, v, r]); };
  const clean = s => String(s).replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim();
  const strip = s => clean(s).replace(/[\u0591-\u05C7]/g, '').replace(/\s+/g, ' ').trim();
  const spelled = s => window.__fullSpell(clean(s).replace(/\d/g, d => String.fromCharCode(0xE000 + +d))).replace(/[\uE000-\uE009]/g, c => c.charCodeAt(0) - 0xE000);
  const sent = (t, en) => en ? strip(t) : window.__fullSpell(t);
  /* a \u2063 (between the clips of one speech: a question, then each answer) only says "not the start of the text" (no plural command there) */
  window.__nikGives = (n, en) => sent(n.replace(/\u2062(\s+)\u2062/g, '$1').replace(/\u2064(\s+)\u2064/g, '$1')
    .replace(/\u2062([^\u2062]*)\u2062/g, (m, s) => strip(s)).replace(/\u2064([^\u2064]*)\u2064/g, (m, s) => spelled(s)), en).replace(/\u2063/g, ' ').replace(/\s+/g, ' ').trim();
  /* put the author's text back where a caller stripped it: longest first, whole words only */
  const restore = (t, src0) => { const back = []; let s = String(t);
    for (const [out, { src, how }] of src0) {
      if (!/[א-ת]/.test(out) || !s.includes(out)) continue;
      const re = new RegExp('(^|[^א-ת\\u0591-\\u05C7])' + out.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + '(?![א-ת\\u0591-\\u05C7])', 'g');
      s = s.replace(re, (m, p) => { back.push(clean(src).split(' ').map(w => how + w + how).join(' ')); return p + String.fromCharCode(0xF000 + back.length - 1); }); }
    return s.replace(/[\uF000-\uF8FF]/g, c => back[c.charCodeAt(0) - 0xF000]); };
  /* one pair per clip: the author's text is cut where the game cuts the sent one (at \u2063, and after 400 characters) */
  window.__nikPairs = () => { const out = [], seen = new Set(), stripped = [...window.__nikSrc].sort((a, b) => b[0].length - a[0].length);
    for (const [t, en, v, r] of window.__nikRaw) { const id = en + '|' + v + '|' + r + '|' + t; if (seen.has(id)) continue; seen.add(id);
      const parts = window.__ttsParts(sent(t, en)); let n = restore(t, stripped);
      if (window.__nikGives(n, en) !== window.__nikGives(t, en)) n = t;   // never a pair that gives another text
      if (!en) n = window.__latCut(n.replace(/[\u2062\u2064]([A-Za-z'’-]+[.!?,:;]*)[\u2062\u2064]/g, '$1'));   // #5765 cut where the game cuts: a Latin word is its own English clip
      const pair = (t, n) => out.push(!en && window.__partEn(t) ? { t, v: 'en-US-Chirp3-HD-Despina', r: 0.85, n } : { t, v, r, n });
      const fit = (x, part) => ['', '\u2063'].map(p => p + x.trim()).find(y => window.__nikGives(y, en) === part);
      let k = 0;
      for (const seg of n.split('\u2063')) { if (!window.__nikGives(seg, en)) continue;
        const whole = k < parts.length && fit(seg, parts[k]);
        if (whole) { pair(parts[k++], whole); continue; }
        const tok = seg.split(/(\s+)/); let i = 0;
        while (i < tok.length && k < parts.length) { let acc = '', y; while (i < tok.length && !(y = fit(acc, parts[k]))) acc += tok[i++];
          pair(parts[k++], y || fit(acc, parts[k - 1]) || acc.trim()); } } }
    return out; };
};

/* the pair file: one pair per sent clip (id = the pregen id), added to the pairs of the same build (a resumed run) */
function keep(dir, key, pairs, idOf) {
  const file = path.join(dir, FILE); let old = {};
  try { old = JSON.parse(fs.readFileSync(file, 'utf8')); } catch (e) {}
  const by = new Map((old.key === key ? old.pairs : []).concat(pairs).map(x => [idOf(x), x]));
  fs.mkdirSync(dir, { recursive: true }); fs.writeFileSync(file, JSON.stringify({ key, pairs: [...by.values()] }));
  return by.size;
}

const unmark = n => String(n).replace(/[\u2062\u2064]/g, '');
/* every word of the one word list, without nikud: a sentence word found here has a pronunciation entry */
const listed = words => new Set(['spell', 'cmd', 'check', 'site', 'names'].flatMap(k => Object.keys(words[k] || {})).map(w => w.replace(/[\u0591-\u05C7]/g, '')));
/* #5800 a single letter has an entry (its name) only where it stands for the letter itself: alone ("ב", "אוֹ ב"), a final form, after a hyphen (בְּ-ב)
   or after אות / האות / כל / פעמים. Anywhere else a bare letter is a prefix or a word that lost its nikud. */
const asLetter = (t, i) => /[ךםןףץ]/.test(t[i]) || /[א-ת\u05B0-\u05BC]-$/.test(t.slice(0, i))
  || (b => (!b || b === 'או') && !/[א-ת\d]/.test(t.slice(i + 1)) && !/^-/.test(t.slice(i + 1)) || /(^|[^א-ת])(ה?אות|כל|פעמים)$/.test(b))(t.slice(0, i).replace(/[\u0591-\u05BD\u05BF-\u05C7]/g, '').trim());
/* #5765 true = the Hebrew voice gets a digit or a Latin letter: no spoken form (sent = the text of one clip in a Hebrew voice) */
const unspoken = sent => /[\dA-Za-z]/.test(sent);
/* true = a sentence the voice has to guess: a Hebrew word (also one letter) with no nikud and no word-list entry, a number that numbers.js cannot say, or a bug value (undefined).
   #5765 other numbers are words with nikud (numbers.js) and a Latin word is said by the English voice.
   A word with a geresh or gershayim inside (גִּ׳ינְגִ׳י, ט״וּ) is one word. */
function guessed(n, list) {
  const t = unmark(n).replace(/<[^>]+>/g, ' ');
  if (/\b(undefined|null|NaN)\b/.test(t) || /\d/.test(NUM.text(t))) return true;
  for (const { 0: w, index } of t.matchAll(/[א-ת](?:[א-ת\u0591-\u05BD\u05BF\u05C1\u05C2\u05C7]|[׳״](?=[א-ת]))*/g)) {
    if (/[\u05B0-\u05BC\u05C7]/.test(w)) continue;
    if (!list.has(w.replace(/[\u0591-\u05C7]/g, '')) || (/^[א-ת]$/.test(w) && !asLetter(t, index))) return true; }
  return false;
}
/* one baseline line: numbers become # (random questions give new numbers every time) */
const line = n => unmark(n).replace(/<[^>]+>/g, ' ').replace(/\d+/g, '#').replace(/[\s\u2063]+/g, ' ').trim();

module.exports = { PAGE, keep, DIR, FILE, unmark, listed, guessed, unspoken, line };
