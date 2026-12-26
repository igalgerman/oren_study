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
const bareOf = w => w.replace(/[\u0591-\u05C7]/g, '');
/* #6051 the word list as the audit uses it: each part covers a bare word only where it changes what the voice gets.
   cmd: at the start of a text or a sentence (the page, core fullSpell); site: anywhere, the whole word (the server, make_worker.py fxApply).
   spell never fires on a bare word (its keys have nikud), it only makes a word with that nikud known; check is only a lint (voicecheck.js) and changes nothing.
   #5800 names: a letter or a short form, anywhere (a single letter only where asLetter says it stands for itself). */
const listed = words => ({ spell: Object.keys(words.spell || {}).map(w => w.normalize('NFC')), cmd: new Set(Object.keys(words.cmd || {})), site: new Set(Object.keys(words.site || {})), names: new Set(Object.keys(words.names || {})) });
const covered = (w, before, list) => list.site.has(w) || list.names.has(w) || (list.cmd.has(w) && /(^\s*|[.!?:]\s*)$/.test(before));
/* #5800 a single letter has an entry (its name) only where it stands for the letter itself: alone ("ב", "אוֹ ב"), a final form, after a hyphen (בְּ-ב)
   or after אות / האות / כל / פעמים. Anywhere else a bare letter is a prefix or a word that lost its nikud. */
const asLetter = (t, i) => /[ךםןףץ]/.test(t[i]) || /[א-ת\u05B0-\u05BC]-$/.test(t.slice(0, i))
  || !/^-/.test(t.slice(i + 1)) && (b => (!b || b === 'או') && !/[א-ת\d]/.test(t.slice(i + 1)) || /(^|[^א-ת])(ה?אות|כל|פעמים)$/.test(b))(t.slice(0, i).replace(/[\u0591-\u05BD\u05BF-\u05C7]/g, '').trim());
/* #6051 true = every letter that needs a sign has one. No sign is needed on: the last letter, a letter before a vav that is its vowel (וּ וֹ),
   a silent alef or a yod after a letter with a vowel (הִיא, עָלֶיךָ), and one half of a doubled vav or yod (שָׁווָה, אַרְקֵייד). A dagesh or a shin dot alone is not a vowel. */
function pointed(w) {
  const L = [...w.normalize('NFD').replace(/[׳״]/g, '').matchAll(/([א-ת])([\u0591-\u05C7]*)/g)].map(m => ({ c: m[1], m: m[2] }));
  const vowel = x => /[\u05B0-\u05BB\u05C7]/.test(x.m), vav = x => x && x.c === 'ו' && (/[\u05B9\u05BA]/.test(x.m) || (x.m.includes('\u05BC') && !vowel(x)));
  const twin = i => 'וי'.includes(L[i].c) && !L[i].m && [L[i - 1], L[i + 1]].some(y => y && y.c === L[i].c);
  const voiced = i => i >= 0 && (vowel(L[i]) || vav(L[i]) || (twin(i) && voiced(i - 1)));
  return L.every((x, i) => i === L.length - 1 ? i > 0 || !!x.m : vowel(x) || vav(L[i + 1]) || vav(x) || (twin(i) && voiced(i - 1)) || ('אי'.includes(x.c) && !x.m && voiced(i - 1)));
}
/* #5765 true = the Hebrew voice gets a digit or a Latin letter: no spoken form (sent = the text of one clip in a Hebrew voice) */
const unspoken = sent => /[\dA-Za-z]/.test(sent);
/* #6051 true = a number word in the wrong form (sent = the text of one clip): the wrong gender for the noun after it or, for one, before it ("שלושה דקות"),
   שניים / שתיים right before a noun (not in a bigger number: עשרים ושניים ילדים), the two halves of a teen that do not match, or a masculine number in arithmetic. The forms are written here by hand, not taken
   from numbers.js, so a mistake there is found; only the gender of a noun is its list (ng). */
const FEM = 'אחת שתי שתיים שלוש ארבע חמש שש שבע שמונה תשע עשר'.split(' '), MASC = 'אחד שני שניים שלושה ארבעה חמישה שישה שבעה שמונה תשעה עשרה'.split(' ');
const TEENF = 'אחת שתים שתיים שלוש ארבע חמש שש שבע שמונה תשע'.split(' '), TEENM = 'אחד שנים שניים שלושה ארבעה חמישה שישה שבעה שמונה תשעה'.split(' ');
const NW = [...new Set([...FEM, ...MASC])].sort((a, b) => b.length - a.length).join('|');
const BOTH = ['כבשים'];   // the plural of both כבש and כבשה
const NUMBER = `(?<![א-ת])ו?[בלמהכש]?(${NW}|שתים(?= עשר)|שנים(?= עשר))(?: (עשרה|עשר))?(?![א-ת])`;
function wrongNumber(sent) {
  const t = bareOf(sent).replace(/\s+/g, ' '), of = (w, teen) => [(teen ? TEENF : FEM).includes(w) && (!teen || teen === 'עשרה') && 'f', (teen ? TEENM : MASC).includes(w) && (!teen || teen === 'עשר') && 'm'].filter(Boolean);
  for (const m of t.matchAll(new RegExp(NUMBER + '(?: ([א-ת״׳]+))?', 'g'))) {
    const g = of(m[1], m[2]), noun = BOTH.includes(m[3]) ? '' : NUM.ng[m[3]], more = /(ים|מאה|מאתיים|מאות|אלף|אלפיים|אלפים) $/.test(t.slice(0, m.index)) && m[0][0] === 'ו';
    if (!g.length || (noun && (!g.includes(noun) || (!m[2] && !more && /^(שניים|שתיים)$/.test(m[1]))))) return true; }
  for (const m of t.matchAll(/(?<![א-ת])ה?([א-ת״׳]+) (אחד|אחת)(?![א-ת])/g)) if (/^[mf]$/.test(NUM.ng[m[1]] || '') && !/(ים|ות)$/.test(m[1]) && NUM.ng[m[1]] !== (m[2] === 'אחת' ? 'f' : 'm')) return true;
  for (const m of t.matchAll(new RegExp(NUMBER + ' (?:ועוד|פחות|כפול|חלקי|שווה) (?=' + NUMBER + '(?: (?:ועוד|פחות|כפול|חלקי|שווה)|[.!?]?$))', 'g'))) if (!of(m[1], m[2]).includes('f') || !of(m[3], m[4]).includes('f')) return true;
  return false;
}
/* true = a sentence the voice has to guess: a Hebrew word (also one letter) without its full nikud and with no word-list entry that applies there,
   a number that numbers.js cannot say, or a bug value (undefined).
   #5765 other numbers are words with nikud (numbers.js) and a Latin word is said by the English voice. A word with a geresh or gershayim inside (גִּ׳ירָפָה) is one word. */
function guessed(n, list) {
  const t = unmark(n).replace(/<[^>]+>/g, ' ');
  if (/\b(undefined|null|NaN)\b/.test(t) || /\d/.test(NUM.text(t))) return true;
  for (const { 0: w, index } of t.matchAll(/[א-ת](?:[א-ת\u0591-\u05BD\u05BF\u05C1\u05C2\u05C7]|[׳״](?=[א-ת]))*/g)) {
    if (/[\u05B0-\u05BC\u05C7]/.test(w) ? !pointed(w) && !list.spell.some(k => w.normalize('NFC').endsWith(k)) : !covered(bareOf(w), bareOf(t.slice(0, index)), list) || (/^[א-ת]$/.test(w) && !asLetter(t, index))) return true; }
  return false;
}
/* one baseline line: numbers become # (random questions give new numbers every time) */
const line = n => unmark(n).replace(/<[^>]+>/g, ' ').replace(/\d+/g, '#').replace(/[\s\u2063]+/g, ' ').trim();

module.exports = { PAGE, keep, DIR, FILE, unmark, listed, guessed, unspoken, wrongNumber, line };
