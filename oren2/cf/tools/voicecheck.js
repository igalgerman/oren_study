#!/usr/bin/env node
/* Pronunciation check of every game sentence in its recorded voice and rate. Run after pregen.js.
   #6806 PAUSED: nothing is sent to Gemini (steps 1, 2 and the Gemini variants of 3 do not run, no sentence is heard); steps 4 and 5 still run.
   Lessons so far: Gemini that is told the intended text "hears" what it expects (it passed אחדות read as אַחְדוּת),
   and Chirp mostly ignores nikud — respellings work (אחדות → אחאדות). So:
   1. Gemini vocalizes every sentence by its meaning (text only, /api/tts/nikud, 25 a call) = the intended reading.
   2. Gemini transcribes the stored audio BLIND, with nikud (/api/tts/verify blind). Each word is compared by sound
      with the intended reading; a word that differs in two blind listens is a suspect.
   3. Respelling variants for suspect words go to the parent's page
      https://oren-game.pages.dev/api/tts/listen ("which one sounds right") — never applied on Gemini's word alone.
   4. The parent's choices (KV ttsvote) and the words he marked while listening (KV ttsmarks) are read on every run:
      choices are applied (word = dictionary + all its sentences made again; word#n = that sentence only),
      marked words get variants on the page.
   5. The summary goes to /api/tts/review (one KV write).
   Resumable: state in ~/.cache/oren-voicecheck/ (state.json, log.txt). Gemini paced to 8 a minute.
   Usage:  node oren2/cf/tools/voicecheck.js           apply choices, check new sentences, update both pages
           node oren2/cf/tools/voicecheck.js --pages   only apply choices + update the listening page and the review
           node oren2/cf/tools/voicecheck.js --again   check every sentence again
           node oren2/cf/tools/voicecheck.js --report  no network: coverage + static findings over every sentence (#405)
           node oren2/cf/tools/voicecheck.js --local            #5761 every Hebrew clip against the author's nikud, by local models only (voicelocal.js); acts only after --measure passed
           node oren2/cf/tools/voicecheck.js --local --measure  the same check on the clips the parent marked: PASS or FAIL here, the numbers in ~/.oren/voicecheck-local.json
   Runs in CI after pregen (deploy.yml, #405), state kept in the Actions cache: every sentence gets checked over the days.
   #570: the full check runs once a day (a second run that day only applies choices + updates the pages) and stops
   while RESERVE (default 5) of each model's DAILY (default 20) Gemini calls are left for targeted runs (--pages).
   Env: SITE, PER_MIN (default 8), WRITES (KV writes this script may use a day, default 250), MAX_MIN (stop after n min)                    */
const path = require('path'), fs = require('fs'), os = require('os');
const { createHash } = require('node:crypto');
const { sid, errLine } = require('./shortid.js');   // #5770 output holds counts and short ids only; full findings go to the review page
const VL = require('./voicelocal.js'), { plain, tokens, mat, variants } = VL;   // #5761 the local checker and the shared Hebrew helpers
const MAIN = require.main === module;   // required by tests: only the functions, no run
if (MAIN && process.env.HTTPS_PROXY && !process.env.NODE_USE_ENV_PROXY) {   // Node's fetch reads the proxy only with this flag
  const c = require('child_process').spawn(process.execPath, process.argv.slice(1), { stdio: 'inherit', env: { ...process.env, NODE_USE_ENV_PROXY: '1', NODE_NO_WARNINGS: '1' } });
  for (const sig of ['SIGINT', 'SIGTERM']) process.on(sig, () => c.kill(sig));
  c.on('exit', code => process.exit(code == null ? 1 : code)); return;
}
const SITE = (process.env.SITE || 'https://oren-game.pages.dev').replace(/\/$/, '');
const MODELS = ['gemini-3.6-flash', 'gemini-3.5-flash', 'gemini-3-flash-preview', 'gemini-3.8-flash', 'gemini-flash-latest', 'gemini-3.5-flash-lite', 'gemini-3.1-flash-lite']; let mi = 0; const VOICE = 'he-IL-Chirp3-HD-Kore', RATE = 0.9;
const PER_MIN = +process.env.PER_MIN || 8, WRITES = +process.env.WRITES || 250, MAX_MIN = +process.env.MAX_MIN || 0;
const DAILY = +process.env.DAILY || 20, RESERVE = +process.env.RESERVE || 5;   // #570 Gemini calls a day per model; the sweep leaves RESERVE of them
const DIR = path.join(os.homedir(), '.cache', 'oren-voicecheck'); fs.mkdirSync(DIR, { recursive: true });
const STATE = path.join(DIR, 'state.json'), LOG = path.join(DIR, 'log.txt');
const PRE = path.join(os.homedir(), '.cache', 'oren-pregen');
const sleep = ms => new Promise(r => setTimeout(r, ms));
const arg = a => process.argv.includes(a);
const today = () => new Date().toISOString().slice(0, 10);
const qday = (d = new Date()) => d.toLocaleDateString('en-CA', { timeZone: 'America/Los_Angeles' });   // #570 Gemini's quota day: resets at midnight Pacific
const log = m => { const l = new Date().toISOString().slice(11, 19) + ' ' + m; console.log(l); fs.appendFileSync(LOG, l + '\n'); };
let S = { items: {}, nik: {}, applied: {}, queue: [], day: '', writes: 0 };
const HAD = fs.existsSync(STATE);   // #815 no state file = an empty cache (the first run in a new repo)
// Cached state can be uploaded by CI. Keep measurement counts in the private report.
const cachedMeasure = ({ pass, few, limit, by, sig }) => ({ pass, few, limit, by, sig });
try { S = { ...S, ...JSON.parse(fs.readFileSync(STATE, 'utf8')) }; } catch (e) {}
if (S.measure) S.measure = cachedMeasure(S.measure);
const save = () => {
  const { queue, retry, applied, voteProgress, ...state } = S;
  // Listening data is fetched from the site. Never put it in the Actions cache.
  fs.writeFileSync(STATE, JSON.stringify(state, (key, value) =>
    key === 'note' && typeof value === 'string' &&
    (value.startsWith('הערת ההורה:') || value.startsWith('מספר:') ||
      value.includes(NONE_RIGHT_NOTE) || value.startsWith('תוקן:')) ? '' : value));
};
if (S.day !== today()) { S.day = today(); S.writes = 0; }

/* ---- Hebrew helpers ---- */
const VW = { 'ִ': 'i', 'ֵ': 'e', 'ֶ': 'e', 'ַ': 'a', 'ָ': 'a', 'ֹ': 'o', 'ֺ': 'o', 'ֻ': 'u', 'ֱ': 'e', 'ֲ': 'a', 'ֳ': 'o', 'ׇ': 'o' };
const CN = { 'ב': 'b', 'ג': 'g', 'ד': 'd', 'ו': 'v', 'ז': 'z', 'ח': 'k', 'ט': 't', 'י': 'y', 'כ': 'k', 'ך': 'k', 'ל': 'l', 'מ': 'm', 'ם': 'm', 'נ': 'n', 'ן': 'n', 'ס': 's', 'פ': 'p', 'ף': 'p', 'צ': 'c', 'ץ': 'c', 'ק': 'k', 'ר': 'r', 'ת': 't' };
/* rough sound of a vocalized word; b/v k/kh p/f, ח/כ, ט/ת, א/ע/ה and shva are not told apart (transcription noise) */
function phon(w) {
  const n = w.normalize('NFD'), g = n.match(/[א-ת][֑-ׇ]*/g) || []; let out = '';
  g.forEach((x, i) => { const l = x[0], k = x.slice(1), v = [...k].map(c => VW[c] || '').join('');
    if (l === 'ו' && k.includes('ּ') && !v) { out += 'u'; return; }
    if (l === 'ו' && v === 'o') { out += 'o'; return; }
    if (l === 'י' && !v && i > 0) return;
    out += (l === 'ש' ? (k.includes('ׂ') ? 's' : 'S') : CN[l] || '') + v; });
  if (n[0] === 'ו') out = out.replace(/^(va|ve|vi|u)/, 'u');
  return out.replace(/(.)\1+/g, '$1');
}
/* the words whose sound differs between the intended reading and what was heard (tokens matched by their letters) */
function diff(intended, heard) {
  const A = tokens(intended), B = tokens(heard); const out = []; let j = 0;
  for (const a of A) { const k = B.slice(j, j + 4).findIndex(b => mat(b) === mat(a)); if (k < 0) continue;
    const b = B[j + k]; j += k + 1; if (phon(a) !== phon(b)) out.push({ word: plain(a), want: a.normalize('NFC'), heard: b }); }
  return out;
}
/* Gemini's vocalized text keeps every word of the game text in order (numbers may become words) */
function sameWords(t, v) { const B = tokens(v).map(mat), A = tokens(t).filter(w => plain(w).length >= 2).map(mat); let j = 0, hit = 0;
  for (const a of A) { const k = B.indexOf(a, j); if (k >= 0) { hit++; j = k + 1; } } return hit >= Math.ceil(A.length * 0.8); }
/* number words: checked and reported, never respelled (synth() makes them from digits) */
const NUMW = new Set('אפס אחד אחת שניים שתיים שתים שני שתי שלוש שלושה שלושת ארבע ארבעה ארבעת חמש חמישה חמשת שש שישה ששת שבע שבעה שבעת שמונה שמונת תשע תשעה תשעת עשר עשרה עשרים שלושים ארבעים חמישים שישים שבעים שמונים תשעים מאה מאות מאתיים אלף אלפים אלפיים'.split(' '));
const isNum = w => NUMW.has(w) || (w[0] === 'ו' && NUMW.has(w.slice(1)));
/* ---- site calls ---- */
let lastG = 0, gStreak = 0;
const KEY = () => process.env.VOICE_KEY ? { 'x-voice-key': process.env.VOICE_KEY } : {};   // #5772 the site's voice routes need it (voicekey.js makes it in the deploy)
async function call(p, body, headers, timeLeft) {
  for (let i = 0; ; i++) {
    const signal = timeLeft && AbortSignal.timeout(Math.ceil(timeLeft()));
    try { const r = await fetch(SITE + p, body === undefined ? { headers: KEY(), signal } : { method: 'POST', headers: { 'content-type': 'application/json', ...KEY(), ...(headers || {}) }, body: JSON.stringify(body), signal });
      const tx = await r.text(); if (r.status === 401) throw new NoKey(p); let j = null; try { j = JSON.parse(tx); } catch (e) {} return { status: r.status, j, tx };
    } catch (e) {
      if (e instanceof NoKey) throw e;
      const left = timeLeft ? timeLeft() : Infinity;
      if (i >= 3) return { status: 0, j: null, tx: String(e) };
      await sleep(Math.min(5000 * (i + 1), left));
    }
  }
}
class Stop extends Error {}
class NoKey extends Error { constructor(p) { super('the site refused ' + p + ': no valid voice key (VOICE_KEY, made by cf/tools/voicekey.js)'); } }
/* #570 the full sweep (CI, after every deploy) runs once a day and leaves a reserve of each model's daily calls,
   so targeted runs (--pages, the parent's picks, regen) still work on a day with many deploys */
const sweepDue = (st, day, had = true) => had && st.swept !== day;   // #815 never on the first run with an empty cache
const usedOf = (st, day, m) => (st.used && st.used.day === day && st.used[m]) || 0;
const mayCall = (st, day, m, sweep, daily = DAILY, reserve = RESERVE) => !sweep || usedOf(st, day, m) < daily - reserve;
function countCall(st, day, m) { if (!st.used || st.used.day !== day) st.used = { day }; st.used[m] = (st.used[m] || 0) + 1; }
const sweepNote = (why, n) => {
  if (why === 'ran') return 'sweep skipped: ran today';
  if (why === 'first') return "sweep skipped: first run with an empty cache (starts from the site's marks)";
  if (why === 'reserve') return `reserve kept: ${n} calls per model`;
  return 'sweep complete';
};
let SWEEP = false;
const AUDIO_PENDING = Symbol('audio pending');
const PAUSED = 'Gemini check is paused (#6806)';
async function gemini(p, body, timeLeft) {      // paced; another model when one is busy or at its daily limit (free tier: ~20 a day each)
  throw new Stop(PAUSED);   // #6806 no request leaves: the terms bar Gemini on a child's site (oren2/docs/gemini-terms.md); the code below stays
  const wait = ms => sleep(Math.min(ms, timeLeft ? timeLeft() : Infinity));
  timeLeft?.();
  const live = () => MODELS.filter(m => (S.gone || {})[m] !== qday() && mayCall(S, qday(), m, SWEEP));
  if (SWEEP && !live().length && MODELS.some(m => (S.gone || {})[m] !== qday())) {
    throw new Stop(sweepNote('reserve', RESERVE));
  }
  const next = () => { const L = live(); if (!L.length) return false; mi = (L.indexOf(MODELS[mi]) + 1) % L.length; mi = MODELS.indexOf(L[mi]); return true; };
  if (!live().includes(MODELS[mi]) && !next()) throw new Stop('every Gemini model is at its daily limit');
  for (let i = 0, busy = 0; i < 12; i++) {
    const w = lastG + 60000 / PER_MIN - Date.now(); if (w > 0) await wait(w); lastG = Date.now();
    const { status, j, tx } = await call(p, { ...body, m: MODELS[mi] }, undefined, timeLeft);
    timeLeft?.();
    if (p === '/api/tts/verify' && j?.why === 'audio 409') return AUDIO_PENDING;
    countCall(S, qday(), MODELS[mi]);
    if (j && j.res) { gStreak = 0; return j.res; }
    const why = String((j && (j.err || j.why || j.raw)) || tx);
    if (j && j.status === 429 && /per ?day|PerDay|daily|requests per day/i.test(why)) {
      S.gone = S.gone || {}; S.gone[MODELS[mi]] = qday(); save(); log(`  ${MODELS[mi]}: daily limit reached`);
      if (!next()) throw new Stop('every Gemini model is at its daily limit'); continue; }
    if (j && (j.status === 429 || j.status === 503 || j.status === 404)) {
      if (++gStreak > 40) throw new Stop('Gemini keeps refusing: ' + j.status);
      if (j.status === 404) { S.gone = S.gone || {}; S.gone[MODELS[mi]] = qday(); if (!next()) throw new Stop('no Gemini model'); continue; }
      if (++busy % 2 === 0 && next()) { log(`  gemini busy, trying ${MODELS[mi]}`); continue; }
      log(`  gemini ${j.status} (${MODELS[mi]}), waiting…`); await wait(20000 * Math.min(4, busy)); continue;
    }
    log(`  ${p} failed (${status})`);
    if (status >= 500 || status === 0 || (j && j.status >= 500)) { await wait(20000); continue; }
    return null;
  }
  timeLeft?.();
  return null;
}
async function fix({ t, v, r }, words, only, repair) {
  for (const k of Object.keys(S.local || {})) if (S.local[k].t === t) delete S.local[k];   // #5761 a clip made again is heard again
  for (let i = 0; i < 4; i++) {
    const { status, j } = await call('/api/tts/fix', { t, v, r, words, only, repair });
    if (repair && ['monthly cap', 'daily budget', 'google 429', 'voice store full', 'counter'].includes(j?.why)) {   // every clip would meet it
      log('choice recordings stopped at a voice limit; remaining clips resume on a later run');
      return null;
    }
    if ((j?.ok && j.reused) || (repair && j?.why === 'no recording')) return j;
    if (j && j.ok) { S.writes += 1 + (j.changed ? 1 : 0); const o = S.items[id(item({ t, v, r }))]; if (o) { o.at = 0; o.st = 'err'; } save(); await sleep(3500); return j; }   // Google: 20 a minute, shared
    log(`  fix failed (${status}) ${sid(t)}`);
    if (status === 502 || status === 429 || status === 0 || status >= 500) { await sleep(60000); continue; }
    return false;   // this clip only (null = a limit)
  }
  return false;
}

/* ---- words known to be risky (homographs in a 1st-2nd grade game): the parent chooses, not Gemini ---- */
const RISKY = [
  { w: 'עשרת', want: 'עֲשֶׂרֶת', vars: ['עשרת', 'עֲשֶׂרֶת', 'אשרת'] },
  { w: 'ספרתי', want: 'סִפְרָתִי', vars: ['ספרתי', 'סִפְרָתִי', 'ספראתי'] },
  { w: 'ספרת', want: 'סִפְרַת', vars: ['ספרת', 'סִפְרַת', 'ספראת'] },
  { w: 'שארית', want: 'שְׁאֵרִית', vars: ['שארית', 'שְׁאֵרִית', 'שאירית'] },
  { w: 'כפול', want: 'כָּפוּל', vars: ['כפול', 'כָּפוּל', 'כאפול'] },
  { w: 'ישן', want: 'יָשֵׁן', vars: ['ישן', 'יָשֵׁן', 'יאשן'] },
  { w: 'פתח', want: 'פָּתַח', vars: ['פתח', 'פָּתַח', 'פאתח'] },
  { w: 'שמה', want: 'שָׂמָה', vars: ['שמה', 'סמה', 'סאמה'] },
  { w: 'רבע', want: 'רֶבַע', vars: ['רבע', 'רֶבַע', 'רעבע'] },
  { w: 'ספר', s: 'באיזו אות מתחילה המילה ספר', want: 'סֵפֶר', vars: ['ספר', 'סֵפֶר', 'סעפר'] },
  { w: 'ספר', s: 'בליילה הריאשון הוא ספר עשרה כוכבים.', want: 'סָפַר', vars: ['ספר', 'סָפַר', 'סאפאר'] },
  { w: 'ספר', s: 'ספר איזו תמונה מתאימה למלה?', want: 'סַפֵּר', vars: ['ספר', 'סַפֵּר', 'ספאר'] },
  // from the parent's spot-check notes (s = what is said after numbers become words, t = the game text = the audio key)
  { w: 'ושתי', t: '4 עשרות ו- 2 אחדות הן המספר:', s: 'ארבע עשרות ושתי אחדות הן המספר:', want: 'וּשְׁתֵּי', vars: ['ושתי', 'וּשְׁתֵּי', 'ושתיי', 'ו-שתי'], ctx: false, hint: '2 לא נשמע טוב' },
  { w: 'ממאה', t: 'מ-100 מורידים קודם עשרות, ואחר כך אחדות.', s: 'ממאה מורידים קודם עשרות, ואחר כך אחדות.', want: 'מִמֵּאָה', vars: ['ממאה', 'מִמֵּאָה', 'מ-מאה', 'ממיאה'], ctx: false, hint: '100' },
  { w: 'עשר', t: 'כותבים מספר מעל מספר. מתחילים מהאחדות, מימין. אים יוצא 10 או יותר, כותבים את האחדות ומעבירים 1 לעשרות.', s: 'כותבים מספר מעל מספר. מתחילים מהאחדות, מימין. אים יוצא עשר או יותר, כותבים את האחדות ומעבירים אחת לעשרות.', want: 'עֶשֶׂר', vars: ['עשר', 'עֶשֶׂר', 'עסר', 'אסר'], hint: '10 לא נשמע טוב' },
  { w: 'עשר', t: 'לדני יש 23 צדפים, ולמאייה יש 11 צדפים. כמה צדפים יש להם ביחד?', s: 'לדני יש עשרים ושלושה צדפים, ולמאייה יש אחד עשר צדפים. כמה צדפים יש להם ביחד?', want: 'עָשָׂר', vars: ['עשר', 'עָשָׂר', 'עסאר', 'עשאר'], hint: '23 ו 11' },
  { w: 'הכסא', s: 'החתול ישן על הכסא. מי ישן?', want: 'הַכִּסֵּא', vars: ['הכסא', 'הכיסא', 'הַכִּסֵּא'], ctx: false, hint: 'המילה כסא לא נכונה, זה צריך להיות כיסא', forms: { 'כסא': 'כיסא' } },
  { w: 'מידי', s: 'מתחילים מהאחדות. אים הספרה למעלה קטנה מידי, פורטים עשרת אחת ל-10 אחדות.', want: 'מִדַּי', vars: ['מידי', 'מדאי', 'מידאי', 'מִדַּי'], ctx: false },
  { w: 'ולמאייה', s: 'לדני יש 23 צדפים, ולמאייה יש 11 צדפים. כמה צדפים יש להם ביחד?', want: 'וּלְמָאיָה', vars: ['ולמאייה', 'ולמאיה', 'ולמאיא', 'ולמאי-יה'], ctx: false },
  { w: 'למלה', s: 'תפוח איזו תמונה מתאימה למלה?', want: 'לַמִּלָּה', vars: ['למלה', 'למילה', 'לַמִּלָּה'], ctx: false, hint: 'המילה מילה לא נכונה' },
];

let SAID = [], DICT = {}, PREGEN = {}, votesForHealth = {};
const item = x => typeof x === 'string' ? { t: x.slice(0, 400).trim(), v: VOICE, r: RATE } : { t: String(x.t).slice(0, 400).trim(), v: x.v || VOICE, r: +x.r || RATE };
const id = it => it.v + '|' + it.r.toFixed(2) + '|' + it.t;
// Pregen uses bare text for the default clip and an unpadded rate for other clips.
const pregenKey = x => x.v === VOICE && x.r === RATE ? x.t : x.v + '|' + x.r + '|' + x.t;
const has = (t, w) => tokens(t).includes(w);
const rec = x => { const it = item(x), k = id(it); return S.items[k] || (S.items[k] = { ...it, n: S.nik[it.t] || it.t }); };
function markFix(it, w, v) { const o = rec(it); o.note = (o.st === 'fix' && o.note ? o.note + ', ' : 'תוקן: ') + w + ' → ' + v; o.st = 'fix'; o.pend = (o.pend || []).filter(p => p.word !== w); }

/* which entry a vote answers, for the whole word (global) or one sentence, and whether its note gets new variants (ask).
   A follow-up (word#1xx) missing from this machine's queue (the state lives on the machine that made it) takes the scope
   of its word; it is never asked again from here. A 'none is right' that already has a follow-up is not asked again (#86). */
function voteScope(k, vo, queue, risky, votes) {
  const w = k.split('#')[0], q = queue.find(x => x.id === k);
  if (!q && /#1\d\d$/.test(k)) { const b = queue.find(x => x.id === w && x.global !== false) || risky.find(r => r.w === w && !r.s && r.ctx !== true);
    const contextual = queue.some(x => x.w === w && x.global === false) || risky.some(r => r.w === w && r.s && r.ctx !== false);
    return { q: b && !contextual ? { ...b, id: k } : null, w, global: !!b && !contextual, ask: false }; }
  const followed = Object.keys(votes || {}).some(x => x.startsWith(w + '#1') && /#1\d\d$/.test(x) && ((votes[x] || {}).at || 0) >= (vo.at || 0) && x !== k);
  return { q, w, global: q && 'global' in q ? q.global : !k.includes('#'), ask: !!q && !followed && ((vo.half || []).length > 0 || !!vo.note) };
}

/* #6715 the words a note offers as a spelling: the whole note is one word, or the word is in quotes or right after צריך,
   צריך להיות, לכתוב or תכתוב. Every other word of the note is explanation. */
function offered(note) {
  const Q = `["'“”‘’״׳]`, W = `[\\u0591-\\u05C7א-ת'\\-]+`;
  const wholeWord = new RegExp(`^${Q}*(${W})${Q}*$`);
  const quotedWord = new RegExp(`(?:["“”״]|(?<![א-ת])['‘’׳])(${W}?)(?:["“”״]|['‘’׳](?![א-ת]))`, 'g');
  const afterCue = new RegExp(`(?<![א-ת])(?=(?:צריך להיות|צריך|לכתוב|תכתוב)[\\s:\\-–]+${Q}*(${W}))`, 'g');
  const single = note.trim().replace(/[,.!?]+$/, '').replace(/^\((.*)\)$|^\[(.*)\]$/, '$1$2').trim();
  const found = [
    single.match(wholeWord)?.[1],
    ...Array.from(note.matchAll(quotedWord), m => m[1]),
    ...Array.from(note.matchAll(afterCue), m => m[1]),
  ];
  return found.filter(Boolean).flatMap(tokens).map(plain);
}

/* the parent's choices: word → that spelling in the dictionary, for every prefixed form, all its sentences made again;
   word#n → that sentence only; '' → none of the variants is right */
const NONE_RIGHT_NOTE = ': אף גרסה לא נשמעה נכון — צריך לבדוק';
const voteValue = raw => typeof raw === 'string' ? raw : raw?.v;
const { text: speakNumbers } = require('../../numbers.js');
const speechWords = text => new Set(tokens(speakNumbers(text)).map(plain));
let choicePlan = new Map(), chosenWords = [], clipsMadeAgain = 0;
const failedClips = new Set();   // #6715 their recording failed in this run: the next run tries again
// Levelling preserves the source after ~. Old levelled IDs without a source are opaque.
function plainClipSource(clip) {
  const source = clip?.startsWith('lv-') ? clip.split('~')[1] : undefined;
  return source === '' ? null : source ?? clip ?? null;
}
const samePlainClip = (live, known) => plainClipSource(live) === plainClipSource(known);
// Return the live clip ID (null for the original) when a plain choice needs no recording.
async function plainRecording(key, plan) {
  const spellings = Object.entries({ ...plan.words, ...plan.only });
  if (spellings.some(([w, v]) => v !== w || (DICT[w] != null && DICT[w] !== w)) ||
      S.items[key]?.st === 'fix' || S.local?.[key]?.st === 'fix') return undefined;
  const made = S.choiceClips[healthKey(key)];
  if (made && !made.plain) return undefined;
  const r = await choiceHead(plan.x);
  if (!r) return undefined;
  const live = r.headers.get('x-voice-live');
  if (made && !samePlainClip(live, made.live)) return undefined;
  if ([live, r.headers.get('x-voice-candidate')].some(id => /^[a-f0-9]{64}\./.test(id || ''))) return undefined;
  return live;
}

// Keep the scope of respellings in the signature, as global choices also update the dictionary.
function choiceSignature({ x, words, only }) {
  const effective = { ...DICT, ...words, ...only };
  const respelled = map => Object.entries(map).filter(([w, v]) => v != null && v !== w).sort();
  const heard = Object.fromEntries([...x.tokens].map(w => [w, effective[w]]));
  return healthKey(JSON.stringify([respelled(words), respelled(only), respelled(heard)]));
}
async function applyVotes() {
  const { j } = await call('/api/tts/listen/data?marks');
  if (!j) throw new Stop('listening data unavailable');
  const votes = j.votes || {}, marks = j.marks || [];
  const listed = new Set(SAID.map(id));
  // The site owns the scope and the variants. Keep the cached queue as a fallback for older entries.
  const queue = [...(j.choose || []), ...(S.queue || [])].map(q => q.id ? q : { ...q, id: q.w });
  S.queue = queue.filter((q, i) => queue.findIndex(x => x.id === q.id) === i);
  choicePlan = new Map();
  chosenWords = [];
  const clips = SAID.filter(x => x.v.startsWith('he-')).map(x => ({ ...x, tokens: speechWords(x.t) }));
  for (const [k, raw] of Object.entries(votes).sort((a, b) => (a[1]?.at || 0) - (b[1]?.at || 0))) {
    const vo = typeof raw === 'string' ? { v: raw } : raw, v = voteValue(raw);
    const { q, w, global, ask } = voteScope(k, vo, S.queue, RISKY, votes);
    // Cached notes are not kept, so a word missing from the queue still finds its sentence.
    const t = q?.t || q?.s || (!v && !k.includes('#') ? SAID.find(x => speechWords(x.t).has(k))?.t : undefined);
    if (!v) {
      if (ask && !S.queue.some(c => c.from === k)) {
        const used = new Set([...Object.keys(votes), ...S.queue.map(c => c.id)]);
        let n = 100;
        while (used.has(w + '#' + n)) n++;
        const tried = new Set(S.queue.filter(c => c.w === w && c.s === q.s).flatMap(c => c.vars || []).concat(q.vars || []));
        let res = null;   // new respellings that follow the note
        try { res = await gemini('/api/tts/respell', { w, s: q.s, want: q.want, tried: [...tried], half: vo.half, note: vo.note }); } catch (e) { if (!(e instanceof Stop)) throw e; }
        const fresh = x => !tried.has(x) && /^[\u05D0-\u05EA'\-]{1,40}$/.test(x);
        // A spelling he offered comes first, and only one that differs from the word in vowel letters (א ה ו י).
        const bones = x => x.replace(/[אהוי'\-]/g, '');
        const own = offered(vo.note || '').filter(x => x !== w && x[0] === w[0] && bones(w).length > 1 && bones(x) === bones(w) && fresh(x));
        const vars = [...new Set([...own, ...(vo.half || []), ...(Array.isArray(res) ? res : []).map(x => String(x).trim()).filter(fresh),
          ...variants(w, q.want || w).filter(x => !tried.has(x))])].slice(0, 4);
        if (n <= 199 && vars.length) S.queue.push({ ...q, id: w + '#' + n, from: k, vars, hint: vo.note || q.hint });
      }
      if (t && SAID.some(x => x.t === t)) {
        const o = rec(t);
        o.st = 'bad';
        o.note = w + NONE_RIGHT_NOTE;
      }
      continue;
    }
    const forms = global ? { ...q?.forms, [w]: v } : {};
    const keys = Object.keys(global ? forms : { [w]: v });
    const targets = clips.filter(x => keys.some(word => x.tokens.has(word)) && (global || x.t === t));
    const choice = { w, targets, global };
    chosenWords.push(choice);
    for (const x of targets) {
      const key = id(x);
      if (!choicePlan.has(key)) choicePlan.set(key, { x, words: {}, only: {} });
      const plan = choicePlan.get(key);
      if (global) Object.assign(plan.words, forms);
      else plan.only[w] = v;
    }
  }
  S.choiceClips ||= {};
  // One operation per affected clip, combining all global and contextual choices.
  // Its stable id also lets the site recognize a retry after the runner loses its cache.
  for (const [key, plan] of choicePlan) {
    const { only } = plan;
    plan.repair = healthKey(JSON.stringify([key, Object.entries(plan.words).sort(), Object.entries(only).sort()]));
    const made = S.choiceClips[healthKey(key)];
    plan.cached = made?.repair === plan.repair || made?.signature === choiceSignature(plan);
  }
  for (const [key, plan] of choicePlan) {
    if (plan.cached || failedClips.has(key)) continue;
    const live = await plainRecording(key, plan);
    if (live !== undefined) {
      plan.cached = true;
      S.choiceClips[healthKey(key)] = { repair: plan.repair, plain: true, live };
      save();
      continue;
    }
    const words = Object.fromEntries(Object.entries(plan.words).filter(([w, v]) => DICT[w] !== v));
    if (S.writes + 1 + (Object.keys(words).length ? 1 : 0) > WRITES) {
      log('write budget for today used up; the other choices are applied next run');
      break;
    }
    const result = await fix(plan.x, words, plan.only, plan.repair);
    if (result === null) break;
    if (!result) { failedClips.add(key); continue; }   // one clip that fails must not stop the later ones
    if (!result.ok) { plan.missing = true; continue; }
    for (const [w, v] of Object.entries(words)) DICT[w] = v;
    plan.cached = true;
    S.choiceClips[healthKey(key)] = { repair: plan.repair, candidate: result.candidate,
      ...(!result.reused && { signature: choiceSignature(plan) }) };
    if (!result.reused) clipsMadeAgain++;
    // A cached review of the previous audio cannot verify this candidate.
    Object.assign(rec(plan.x), { st: 'err', at: 0, note: '', pend: [] });
    save();
  }
  return { marks: marks.filter(m => listed.has(id(item(m)))), votes };
}

/* the listening page: words to choose a spelling for, then sentences to spot-check (risky first) */
async function pages(votes, marks) {
  const old = S.queue || [], choose = [], seen = new Set();
  const add = (w, s, want, vars, ctx, hint, x) => { const key = ctx ? w + '|' + s : w; if (seen.has(key)) return; seen.add(key);
    if (!ctx && voteValue(votes[w])) return;                                          // already in the dictionary
    const C = old.filter(x => x.w === w && (!ctx || x.s === s) && !/#1\d\d$/.test(x.id) && !!x.id.includes('#') === ctx), o = C[0];
    if (C.some(x => voteValue(votes[x.id]))) return;                          // already chosen (a follow-up with new variants may be queued)
    choose.push({ id: o ? o.id : (ctx ? w + '#' : w), w, s, want, vars, global: !ctx, hint: hint || undefined, ...(x || {}) }); };
  // the intended reading of the sentences the parent flagged (one Gemini call), so their variants make sense
  const flagged = [...new Set((marks || []).filter(m => !m.ok && (m.w || []).length && !S.nik[m.t]).map(m => m.t))].slice(0, 25);
  if (flagged.length && !arg('--local')) { try { const r = await gemini('/api/tts/nikud', { texts: flagged }); if (Array.isArray(r) && r.length === flagged.length) flagged.forEach((t, q) => { if (typeof r[q] === 'string' && sameWords(t, r[q])) S.nik[t] = r[q]; }); save(); } catch (e) { if (!(e instanceof Stop)) throw e; } }
  for (const r of RISKY) { const s = r.s || (SAID.find(x => has(x.t, r.w)) || {}).t; if (s) add(r.w, s, r.want, r.vars, r.ctx != null ? r.ctx : !!r.s, r.hint, r.t ? { t: r.t, forms: r.forms } : r.forms ? { forms: r.forms } : null); }
  const oldNikud = require('../../voice-marked.json').nikud;
  for (const m of marks || []) { if (m.ok) continue;
    if (!(m.w || []).length && m.note) { const o = rec(m); o.st = 'bad'; o.note = 'הערת ההורה: ' + m.note; }
    for (const w0 of m.w || []) { const w = plain(w0); if (!w) continue;
      const previous = old.find(c => c.w === w && c.global);
      const want = tokens(S.nik[m.t] || oldNikud[m.t] || '').find(t => plain(t) === w) || previous?.want || w;
      const options = previous?.vars || variants(w, want);
      const choices = options.length > 1 ? options : variants(w, w[0] + 'ָ' + w.slice(1));
      add(w, m.t, want, choices, false, m.note); } }
  for (const x of Object.values(S.items)) for (const p of (x.pend || []).filter(p => !isNum(p.word))) add(p.word, x.t, p.want, variants(p.word, p.want), false);
  for (const r of old.filter(x => /#1\d\d$/.test(x.id))) if (!choose.some(c => c.id === r.id)) choose.push(r);
  for (const o of old) if (!choose.some(c => c.id === o.id) && o.id in (votes || {})) choose.push(o);   // keep answered ones findable
  const ids = new Set(choose.filter(c => !c.id.endsWith('#')).map(c => c.id)); let n = 1;
  for (const c of choose) if (c.id.endsWith('#')) { while (ids.has(c.w + '#' + n)) n++; c.id = c.w + '#' + n; ids.add(c.id); }
  S.queue = choose;
  votesForHealth = votes || {};
  // spot-check: risky sentences first (math words, homographs, numbers, short items, English), then a random sample
  const RISK = /עשרות|אחדות|מאות|ספר|עשר|שארית|כפול|חילוק|חיסור|חיבור|שווה|שוה|זוגי|חצי|רבע|שליש|ישן|פתח|שמה|אחר|שמונה/;
  const score = x => (/\d/.test(x.t) ? 6 : 0) + (x.st === 'bad' ? 9 : 0) + (x.st === 'fix' ? 5 : 0) + (RISK.test(x.t) ? 3 : 0) + (/\d/.test(x.t) ? 1 : 0) + (tokens(x.t).length <= 2 ? 2 : 0) + (/[A-Za-z]/.test(x.t) ? 2 : 0);
  const pool = SAID.map(x => ({ x, s: score({ ...x, ...(S.items[id(x)] || {}) }) + Math.random() })).sort((a, b) => b.s - a.s);
  const risky = pool.filter(p => p.s >= 3).slice(0, 30).map(p => p.x), rest = pool.filter(p => p.s < 3).sort(() => Math.random() - .5).slice(0, 40 - risky.length).map(p => p.x);
  const awaiting = [...choicePlan.values()].filter(p => p.awaitingApproval).map(p => p.x);
  const sample = [...new Map([...awaiting, ...risky, ...rest].map(x => [id(x), x])).values()]
    .slice(0, 40).map(x => ({ t: x.t, v: x.v, r: x.r }));
  const { j } = await call('/api/tts/listen/q', { choose, sample }); S.writes++; save();
  log(`listening page: ${choose.filter(c => !(c.id in (votes || {}))).length} words to choose, ${sample.length} sentences → ${SITE}/api/tts/listen ${j && j.ok ? '' : '(failed)'}`);
}
/* new audio under old URLs: bump the version the game puts in its URLs (&k=ver), so devices fetch it again.
   #3967 the version is the row 'ttsver' of the meta table in the site's database. The deploy's voice check adds 1 there itself with
   CLOUDFLARE_API_TOKEN (deploy.sh already uses it for this database): no site key, no owner step. The token goes only in the header
   to api.cloudflare.com; errors carry a status, never a response or a header. live = the version the site reports now. */
async function bumpDb(token, live) {
  const acc = process.env.CLOUDFLARE_ACCOUNT_ID || '4c3b50ff49c164a76d735099e5d0e932', project = process.env.PAGES_PROJECT || 'oren-game';
  const cf = async (p, body) => { const r = await fetch('https://api.cloudflare.com/client/v4/accounts/' + acc + p, { headers: { authorization: 'Bearer ' + token, 'content-type': 'application/json' }, ...(body ? { method: 'POST', body: JSON.stringify(body) } : {}) });
    const j = await r.json().catch(() => null); if (!r.ok || !j || !j.success) throw Object.assign(new Error(), { why: 'Cloudflare status ' + r.status }); return j.result; };
  const db = (await cf('/pages/projects/' + project)).deployment_configs.production.d1_databases.DB.id;
  const q = await cf('/d1/database/' + db + '/query', { sql: "INSERT INTO meta(k,v) VALUES('ttsver',?) ON CONFLICT(k) DO UPDATE SET v=CAST(MAX(CAST(v AS INTEGER)+1,CAST(excluded.v AS INTEGER)) AS TEXT) RETURNING v", params: [String(live + 1)] });
  return +q[0].results[0].v;
}
async function bump() {
  if (!S.dirty) return;
  const token = (process.env.CLOUDFLARE_API_TOKEN || '').trim();
  if (!token) return log('version bump skipped: no CLOUDFLARE_API_TOKEN (the deploy has it)');
  try {
    const { j } = await call('/api/tts/status'); if (!j || !(j.ver > 0)) throw Object.assign(new Error(), { why: 'the site did not report its version' });
    const v = await bumpDb(token, j.ver); S.dirty = 0; S.writes++; save(); log(`audio version → ${v}`);
  } catch (e) {   // stays dirty: the next run tries again
    const m = `audio version bump failed: ${e.why || e.name}`; log(m); if (process.env.GITHUB_ACTIONS) console.log('::warning::' + m); }
}
async function review() {
  const ng = readNG(), MARK = ' · בדיקה: ';   // #5770 the static findings are shown here, not in the CI output
  const found = x => x.v.startsWith('he-') ? lint(x.t, ng).map(f => f.rule + ' ' + f.word + (f.fix ? ' → ' + f.fix : '')).join(', ') : '';
  const L = Object.values(S.items).filter(x => checked(x) && (x.st !== 'fix' || x.at)).map(x => { const f = found(x), note = (x.note || '').split(MARK)[0];
    return { t: x.t, n: x.n || x.t, st: x.st, note: f ? note + MARK + f : note, v: x.v, r: x.r }; });
  const order = { bad: 0, fix: 1, ok: 2 }; L.sort((a, b) => order[a.st] - order[b.st]);
  const m = S.measure; if (m) L.unshift({ t: '', n: `הבודק המקומי מול הסימונים שלך: ${m.pass ? 'עבר' : m.few ? 'אין עדיין מספיק סימונים' : 'לא עבר'}`, st: m.pass ? 'ok' : 'bad', note: '' });   // #5761 this page has no login: the verdict only, the numbers stay in the private file
  const { status, j } = await call('/api/tts/review', [{ t: '', voiceHealth: voiceHealth() }, ...L]); S.writes++; save();
  log(`review: ${L.length - (m ? 1 : 0)} sentences (${status} ${j && j.ok ? 'ok' : 'failed'}) → ${SITE}/api/tts/review`);
}

const healthKey = key => createHash('sha256').update(key).digest('hex');
function voiceHealth() {
  const now = Math.floor(Date.now() / 1000), prev = S.healthSince || {};
  const unchecked = Object.create(null), waiting = Object.create(null);
  let bad = 0, missing = 0;
  const made = PREGEN.done;   // no pregen state (voice-local run): what was recorded is unknown here
  for (const x of SAID) {
    const k = id(x), o = S.items[k] || {}, local = (S.local || {})[k]?.st;
    const failed = o.st === 'bad' || local === 'bad' || local === 'wait';
    const heard = checked(o) || ['ok', 'fix', 'bad', 'wait'].includes(local);
    const verified = heard && !(o.st === 'fix' && !o.at && local !== 'fix' && local !== 'ok');
    if (failed) bad++;
    // A successful listen or repair can discover audio after pregen saved its snapshot.
    const ageKey = healthKey(k), since = prev.unchecked?.[ageKey];
    if (made && !made[pregenKey(x)] && !heard) missing++;
    else if (!verified && (made || heard || since !== undefined)) unchecked[ageKey] = since ?? now;
  }
  for (const q of S.queue) {
    if (q.id in votesForHealth) continue;
    const k = healthKey(q.global ? q.id : JSON.stringify([q.id, q.t || q.s]));
    waiting[k] = prev.waiting?.[k] ?? now;
  }
  S.healthSince = { unchecked, waiting };
  if (made) S.healthMissing = missing; else missing = S.healthMissing || 0;
  const summary = { missing, bad };
  for (const [name, entries] of Object.entries(S.healthSince)) {
    const times = Object.values(entries);
    summary[name] = times.length;
    summary[name + 'Since'] = times.length ? Math.min(...times) : 0;
  }
  return summary;
}

/* one sentence: blind listen (twice when something differs), compare with the intended reading */
async function choiceStatus() {
  for (const [key, plan] of choicePlan) {
    if (!plan.cached) continue;
    const made = S.choiceClips[healthKey(key)];
    const r = await choiceHead(plan.x);
    if (made.plain) {
      plan.live = !!r && samePlainClip(r.headers.get('x-voice-live'), made.live);
      continue;
    }
    const matches = id => !!id && (id === made.candidate || id.startsWith(made.repair + '.'));
    plan.live = matches(r?.headers.get('x-voice-live'));
    plan.awaitingApproval = !plan.live && matches(r?.headers.get('x-voice-candidate'));
  }
}
function choiceSummary(note, marks) {
  const plans = [...choicePlan.values()];
  const applied = chosenWords.filter(c => {
    const targets = c.targets.map(x => choicePlan.get(id(x))).filter(p => !p.missing);
    return targets.length && targets.every(p => p.live);
  }).length;
  const waiting = plans.filter(p => p.awaitingApproval).length;
  const remaining = chosenWords.filter(c => !c.targets.length ||
    c.targets.some(x => { const p = choicePlan.get(id(x)); return !p.cached && !p.missing; })).length;
  const unchosen = new Set(marks.filter(m => !m.ok).flatMap(m => (m.w || []).map(plain)
    .filter(w => w && !chosenWords.some(c => c.w === w && (c.global || c.targets.some(x => x.t === m.t))))));
  for (const r of RISKY.filter(r => r.hint && SAID.some(x => x.t === (r.t || r.s)))) {
    if (!chosenWords.some(c => c.w === r.w && (c.global || c.targets.some(x => x.t === (r.t || r.s))))) unchosen.add(r.w);
  }
  const unconfirmed = plans.filter(p => p.cached && !p.live && !p.awaitingApproval).length;
  note(`Voice choices — ${applied} words applied · ${clipsMadeAgain} clips made again · ${waiting} clips still waiting for approval · ${unchosen.size} marked words with no chosen reading · ${remaining} choices still to record · ${unconfirmed} clips without a confirmed publication status`);
}

const candidateUrl = it => SITE + '/api/tts/candidate?' + new URLSearchParams({ t: it.t, v: it.v, r: it.r });
async function choiceHead(it) {
  const r = await fetch(candidateUrl(it), { method: 'HEAD', headers: KEY() }).catch(() => null);
  if (r?.status === 401) throw new NoKey('/api/tts/candidate');
  return r && (r.ok || r.status === 404) ? r : null;
}
async function candidateOf(it, method = 'GET') {
  const r = method === 'HEAD' ? await choiceHead(it) : await fetch(candidateUrl(it), { method, headers: KEY() });
  if (!r) throw new Error('candidate unavailable');
  if (r.status === 401) throw new NoKey('/api/tts/candidate');
  if (r.status === 404) return null;
  const id = r.headers.get('x-voice-candidate');
  if (!r.ok || !id) throw new Error('candidate unavailable');
  return { id, bytes: method === 'HEAD' ? null : Buffer.from(await r.arrayBuffer()) };
}
async function publishChecked(it, candidate) {
  if (!candidate) return true;
  const { j } = await call('/api/tts/publish', { ...it, candidate, verdict: 'pass' });
  return !!(j && j.ok);
}
async function check(it, timeLeft) {
  const want = S.nik[it.t];
  if (it.v.startsWith('he-') && !want) return { st: 'err' };
  let candidate;
  try { candidate = (await candidateOf(it, 'HEAD'))?.id; } catch (e) { if (e instanceof NoKey) throw e; return { st: 'err' }; }
  const listen = () => gemini('/api/tts/verify', { t: it.t, v: it.v, r: it.r, blind: 1, candidate }, timeLeft);
  const pass = async result => await publishChecked(it, candidate) ? result : { st: 'err' };
  let h1 = await listen();
  if (h1 === AUDIO_PENDING) {
    try { candidate = (await candidateOf(it, 'HEAD'))?.id; } catch (e) { if (e instanceof NoKey) throw e; return { st: 'err' }; }
    if (candidate) h1 = await listen();
  }
  if (!h1 || !h1.heard) return { st: 'err' };
  if (it.v.startsWith('en-')) { const n = s => String(s).toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim();
    return n(h1.heard) === n(it.t) ? pass({ st: 'ok', n: h1.heard }) : { st: 'bad', n: it.t, note: 'נשמע: ' + h1.heard }; }
  if (!want) return { st: 'err' };
  let d = diff(want, h1.heard); if (!d.length) return pass({ st: 'ok', n: want });
  const h2 = await listen(); if (!h2 || !h2.heard) return { st: 'err' };
  const d2 = diff(want, h2.heard); d = d.filter(x => d2.some(y => y.word === x.word && phon(y.heard) === phon(x.heard)));
  if (!d.length) return pass({ st: 'ok', n: want });                         // the two listens disagree: transcription noise
  const note = d.map(x => `${x.word}: נשמע ${x.heard} במקום ${x.want}`).join('; ');
  return { st: 'bad', n: want, note: note + ' — לבחירה בדף ההאזנה', pend: d.map(x => ({ word: x.word, want: x.want })) };
}

/* #815 an empty cache = the first run in a new repo (the Actions cache does not move): start from what the site already has,
   The review is a record of checks, not evidence that any choice was recorded. */
const reviewData = html => { const m = /const D=(\[[\s\S]*?\]);let a,/.exec(html || ''); try { return m ? JSON.parse(m[1]) : []; } catch (e) { return []; } };
function seed(st, { choose, review }, said, made) {
  for (const x of review || []) if (x && x.t && checked(x)) { const it = item(x); st.items[id(it)] = { ...it, st: x.st, n: x.n || x.t, note: x.note || '', pend: [], at: x.st === 'bad' ? 0 : 1 }; }
  st.queue = choose || []; st.regen = st.regen || {}; for (const x of said) if (made[pregenKey(x)]) st.regen[pregenKey(x)] = 'num2';
  return st; }
// Old runs labeled a listen without the intended reading as ok.
const unverified = x => x.st === 'ok' && (x.note || '').startsWith('לא נבדק מול ניקוד');
const checked = x => ['ok', 'fix', 'bad'].includes(x.st) && !unverified(x);
/* #405: what to listen to = every sentence of the pregen list not checked yet (plain, English, not only risky/new ones) */
const todo = (said, items, again) => said.filter(x => { const o = items[id(x)]; return again || !o || !o.st || unverified(o) || o.st === 'err' || (o.st === 'fix' && !o.at) || (o.st === 'bad' && o.at === 0); });
/* #405: a static pass over every sentence (no network): what the voice is likely to misread.
   spell = a spelling the voice reads wrong (fix it at the source); num-noun = a digit before a plural noun the worker's
   number gender list (ng in numbers.js) does not know (the number may get the wrong gender); risky = a homograph
   the parent picks on the listening page; latin = Latin letters inside a Hebrew sentence */
const SPELL = require('../../voice-words.json').check;   /* #5760 the one word list */
const readNG = () => require('../../numbers.js').ng;   /* #5765 the one list */
function lint(t, ng) {
  const out = [], P = plain(t), W = tokens(P);
  for (const w of W) if (SPELL[w]) out.push({ rule: 'spell', word: w, fix: SPELL[w] });
  for (const m of P.matchAll(/\d+\s+([א-ת]+)/g)) { const n = m[1]; if (/(ים|ות|יים)$/.test(n) && !(n in ng)) out.push({ rule: 'num-noun', word: n }); }
  const R = new Set(RISKY.map(r => r.w)); for (const w of W) if (R.has(w)) out.push({ rule: 'risky', word: w });
  if (/[א-ת]/.test(P) && /[A-Za-z]/.test(P)) out.push({ rule: 'latin', word: (P.match(/[A-Za-z]+/) || [''])[0] });
  return out.filter((f, i) => out.findIndex(g => g.rule === f.rule && g.word === f.word) === i);
}
/* the findings list (markdown) of the CI output: coverage of the pregen list, then counts and short ids only (#5770) */
function report(said, items, ng) {
  const he = said.filter(x => x.v.startsWith('he-')), done = said.filter(x => { const o = items[id(x)]; return o && checked(o); });
  const F = {}; for (const x of he) for (const f of lint(x.t, ng)) { const G = F[f.rule] || (F[f.rule] = { n: 0, ids: new Set() }); G.n++; G.ids.add(sid(x.t)); }
  const bad = said.filter(x => (items[id(x)] || {}).st === 'bad');
  const some = ids => ids.slice(0, 20).join(' ') + (ids.length > 20 ? ` (+${ids.length - 20})` : '');
  const L = [`voicecheck: ${said.length} sentences in the pregen list · ${done.length} checked · ${said.length - done.length} to check`, ''];
  const names = { spell: 'spelling the voice misreads', 'num-noun': 'number before a noun of unknown gender', risky: 'homograph (parent picks on the listen page)', latin: 'Latin letters in Hebrew' };
  for (const r of Object.keys(names)) if (F[r]) L.push(`### ${names[r]} (${F[r].n} in ${F[r].ids.size} sentences)`, some([...F[r].ids]), '');
  if (bad.length) L.push(`### heard wrong (${bad.length})`, some(bad.map(x => sid(x.t))), '');
  return L.join('\n');
}

/* ---- #5761 the local check: no sentence and no clip goes to an outside service; the output holds counts and short ids only ---- */
const clipOf = async (it, p = '/api/tts') => { for (let i = 0; i < 3; i++) { try {
  const r = await fetch(SITE + p + '?t=' + encodeURIComponent(it.t) + '&v=' + it.v + '&r=' + it.r, { headers: p === '/api/tts' ? { 'x-cache-only': '1' } : {} });
  if (r.ok && /audio/.test(r.headers.get('content-type') || '')) return Buffer.from(await r.arrayBuffer()); if (r.status < 500) return null; } catch (e) {} await sleep(3000); } return null; };
const localIo = (ear, it, make) => ({ target: L => ear.target(L), hear: (b, again) => ear.hear(b, again), clip: () => clipOf(it),
  make: make && (t => clipOf({ ...it, t }, '/api/tts/try')), store: (t, only) => S.writes + 1 <= WRITES ? fix({ ...it, t }, {}, only) : null });
const WORDLIST = require('../../voice-words.json'), TRIES = +process.env.TRIES || 60;   // TRIES: clips made to try another input form, a run
async function local() {
  const NK = require('./nikud.js'); let pairs = []; try { pairs = JSON.parse(fs.readFileSync(path.join(NK.DIR, NK.FILE), 'utf8')).pairs; } catch (e) {}
  if (!pairs.length && !arg('--measure')) { log('local check: no nikud pairs on this machine: run pregen.js --collect first'); process.exitCode = 1; return; }
  const nik = VL.nikudOf(pairs.concat(Object.entries(require('../../voice-marked.json').nikud).map(([t, n]) => ({ t, n })))), ear = VL.ear(), T0 = Date.now(), late = () => MAX_MIN && Date.now() - T0 > MAX_MIN * 60000; S.local = S.local || {};
  try {
    /* only a checker that passed against the parent's marks may change or list clips; its pass holds until the checker changes (the clips it mends are no evidence any more) */
    const stands = S.measure && S.measure.pass && S.measure.by === checker();
    if (!stands) { S.measure = await measureLocal(nik, ear); save(); } else if (arg('--measure')) log('measure: PASS (an earlier run, same checker)');
    if (arg('--measure')) { if (S.measure && process.env.GITHUB_OUTPUT) { process.exitCode = 0; if (S.measure.pass) fs.appendFileSync(process.env.GITHUB_OUTPUT, 'pass=1\n'); } return; }   // CI: a finished fail only closes the next steps
    if (!S.measure || !S.measure.pass) { await review(); return; }
    const he = SAID.filter(x => x.v.startsWith('he-') && nik(x.t)), sig = x => sid(nik(x.t)), C = {}; let tries = 0, n = 0;
    const Q = he.filter(x => { const o = S.local[id(x)]; return arg('--again') || !o || o.n !== sig(x) || o.st === 'wait'; });
    const passedBad = [];
    log(`local check: ${Q.length} to hear of ${he.length}`);
    for (const x of Q) { if (late()) break; const io = localIo(ear, x, tries < TRIES), mk = io.make; if (mk) io.make = t => tries++ < TRIES ? mk(t) : null;
      let candidate;
      io.clip = async () => {
        candidate = await candidateOf(x);
        if (/^[a-f0-9]{64}\./.test(candidate?.id || '')) io.make = null;
        return candidate ? candidate.bytes : clipOf(x);
      };
      let r;
      try { r = await VL.checkClip(x.t, nik(x.t), WORDLIST, io, S.measure.limit); }
      catch (e) { if (e instanceof NoKey) throw e; r = { st: 'wait' }; }
      if ((r.st === 'ok' || r.st === 'fix') && !await publishChecked(x, candidate?.id)) r = { st: 'wait' };
      C[r.st] = (C[r.st] || 0) + 1; n++;
      if (r.st !== 'none') S.local[id(x)] = { t: x.t, st: r.st, n: sig(x) };
      if (r.st === 'ok' && S.items[id(x)]?.st === 'bad') {
        passedBad.push(x);
        S.local[id(x)].st = 'wait';   // retry if the run stops before checking the parent's marks
      }
      if (r.st === 'fix') {
        for (const [w, v] of Object.entries(r.only)) markFix(x, w, v);
        rec(x).at = Date.now();
      }
      if (r.st === 'bad') {
        const o = rec(x);
        o.st = 'bad';
        o.n = nik(x.t);
        if (!o.note?.includes(NONE_RIGHT_NOTE)) o.note = 'הבודק המקומי: ' + (r.words.join(', ') || 'מילה מיותרת');
        o.pend = r.words.map(w => ({ word: w, want: S.nik[x.t] && tokens(S.nik[x.t]).find(t => plain(t) === w) || w }));
      }
      if (r.st === 'fix' || r.st === 'bad') log(`${r.st.padEnd(3)} ${sid(x.t)}`); save(); }
    log(`local check: ${n} heard ${JSON.stringify(C)}, ${Q.length - n} left`); await bump();
    const { j } = await call('/api/tts/listen/data?marks');
    if (j) {
      S.queue = j.choose || S.queue;
      for (const [k, raw] of Object.entries(j.votes || {})) {
        if (voteValue(raw) !== '') continue;
        const q = S.queue.find(x => x.id === k);
        const t = q?.t || q?.s || (!k.includes('#') && SAID.find(x => speechWords(x.t).has(k))?.t);
        if (t && SAID.some(x => x.t === t)) {
          const o = rec(t);
          o.st = 'bad';
          o.note = k.split('#')[0] + NONE_RIGHT_NOTE;
        }
      }
    }
    const flagged = new Set((j?.marks || []).filter(m => !m.ok).map(m => id(item(m))));
    if (j) for (const x of passedBad) {
      S.local[id(x)].st = 'ok';
      const o = rec(x);
      // Applied votes are not replayed. Keep the verdict recorded by applyVotes, including older cached entries.
      if (!flagged.has(id(x)) && !o.note?.includes(NONE_RIGHT_NOTE)) Object.assign(o, { st: 'ok', n: nik(x.t), note: '', pend: [], at: Date.now() });
    }
    if (j) await pages(j.votes || {}, (j.marks || []).filter(m => SAID.some(x => id(x) === id(item(m)))));
    await review();
  } finally { ear.close(); }
}
const checker = () => sid(['voicelocal.js', 'voicelocal.py', 'nikud.js', '../../voice-words.json'].map(f => fs.readFileSync(path.join(__dirname, f), 'utf8')).join() + (process.env.VOICE_EAR || ''));
/* the parent's marks against the local check: the numbers and the clips go to a private file only */
async function measureLocal(nik, ear) {
  const { j } = await call('/api/tts/listen/data?marks'); if (!j) { log('measure: the site did not answer'); process.exitCode = 1; return; }
  const dict = (await call('/api/tts/fix')).j; if (!dict) { log('measure: the site did not answer'); process.exitCode = 1; return; }
  const L = VL.marked(j.marks || [], x => (S.items[id(x)] || {}).st === 'fix' || !x.ok && !!(S.regen || {})[pregenKey(x)] || VL.repaired(x, dict, j.votes || {})), rows = [];
  const sig = sid(JSON.stringify([checker(), L])); if (S.measure && S.measure.sig === sig) { log(`measure: ${S.measure.pass ? 'PASS' : 'FAIL'} (an earlier run: same checker, same marks)`); if (!S.measure.pass) process.exitCode = 1; return S.measure; }
  for (const x of L) { const n = nik(x.t); if (!n) continue;   // judged under every limit, the clip fetched and heard once
    const io = localIo(ear, x, false), heard = {}, passed = {}; let clip, r;
    const once = { ...io, clip: () => clip = clip || io.clip(), hear: (b, again) => heard[!!again] = heard[!!again] || io.hear(b, again) };
    for (const limit of VL.LIMITS) { r = await VL.checkClip(x.t, n, WORDLIST, once, limit); if (r.st === 'none' || r.st === 'unjudged') break; passed[limit] = r.st === 'ok'; }
    if (r.st !== 'none' && r.st !== 'unjudged') rows.push({ t: sid(x.t), good: x.good, passed }); }
  const m = VL.tune(rows), dir = '~/.oren/'.replace('~', os.homedir()), file = path.join(dir, 'voicecheck-local.json'); fs.mkdirSync(dir, { recursive: true });
  fs.writeFileSync(file, JSON.stringify({ at: new Date().toISOString(), ...m, marks: L.length, judged: rows.length, rows }, null, 1));
  log(`measure: ${m.pass ? 'PASS' : 'FAIL'}${m.few ? ', too few marks to judge' : ''} (bad caught: ${m.sharp ? 'pass' : 'fail'}, false alarms: ${m.calm ? 'pass' : 'fail'}; the numbers: ${file})`); if (!m.pass) process.exitCode = 1;
  return cachedMeasure({ ...m, by: checker(), sig });
}
if (!MAIN) module.exports = { checker, clipOf, localIo, voteScope, variants, diff, todo, lint, report, sweepDue, mayCall, countCall, sweepNote, qday, reviewData, seed, bump, S };
else (async () => {
  if (arg('--local') && arg('--measure')) return local();   // reads the site only, so a dummy-name build may run it
  try { SAID = JSON.parse(fs.readFileSync(path.join(PRE, 'said.json'), 'utf8')).map(item).filter(x => x.t); } catch (e) { log('no said.json — run pregen.js --collect first'); return; }
  /* #791: a voice list collected from a dummy-name build (said.kind, written by pregen.js) never goes to the site; --report stays local */
  if (!arg('--report')) { let k = ''; try { k = fs.readFileSync(path.join(PRE, 'said.kind'), 'utf8').trim(); } catch (e) {}
    if (k !== 'real') { console.log('voicecheck ' + require('./kidname.js').REFUSE); process.exitCode = 1; return; } }
  const rep = () => { const r = report(SAID, S.items, readNG()); console.log(r); if (process.env.GITHUB_STEP_SUMMARY) fs.appendFileSync(process.env.GITHUB_STEP_SUMMARY, '## Voice check\n\n' + r + '\n'); };
  if (arg('--report')) return rep();   // no network: the findings list over every sentence
  try { PREGEN = JSON.parse(fs.readFileSync(path.join(PRE, 'state.json'), 'utf8')); } catch (e) {}
  if (arg('--local')) return local();   // #5761
  const made = PREGEN.done || {};
  DICT = (await call('/api/tts/fix')).j || {};
  const note = m => { log(m); if (process.env.GITHUB_STEP_SUMMARY) fs.appendFileSync(process.env.GITHUB_STEP_SUMMARY, m + '\n\n'); };
  if (!HAD) { const { j } = await call('/api/tts/listen/data'), rv = await call('/api/tts/review');   // #815 the site's marks, before anything is applied
    if (!j || rv.status !== 200) { log('first run with an empty cache: the site did not answer, nothing done'); return; }
    seed(S, { ...j, review: reviewData(rv.tx) }, SAID, made); S.swept = qday(); save(); }
  let { marks, votes } = await applyVotes(); await bump(); DICT = (await call('/api/tts/fix')).j || DICT;
  await choiceStatus(); await pages(votes, marks);
  if (arg('--pages')) { choiceSummary(note, marks); return review(); }
  note(`${PAUSED}: no sentence is listened to; the parent's choices and pages are still updated`); choiceSummary(note, marks); await review(); return rep();   // #6806 the sweep below is off
  if (!sweepDue(S, qday(), HAD) && !arg('--again')) { note(sweepNote(HAD ? 'ran' : 'first')); choiceSummary(note, marks); await review(); return rep(); }   // #570 once a day; #815 not on the first run
  S.swept = qday(); save(); SWEEP = true;
  let stopReason = sweepNote('complete');
  try {
    // 1. what to listen to: risky ones first (numbers, math words, what the parent flagged), made ones before not-yet-made
    const RISK = /עשרות|אחדות|מאות|ספר|עשר|שארית|כפול|חילוק|חיסור|חיבור|שווה|שוה|זוגי|חצי|רבע|שליש|ישן|פתח|שמה|אחר|שמונה/;
    const pr = x => (/\d/.test(x.t) ? 4 : 0) + (RISK.test(x.t) ? 3 : 0) + (tokens(x.t).length <= 2 ? 1 : 0) + (made[pregenKey(x)] ? 2 : 0);
    const pending = x => Number(!!choicePlan.get(id(x))?.awaitingApproval);
    const Q = todo(SAID, S.items, arg('--again')).sort((a, b) => pending(b) - pending(a) || pr(b) - pr(a));
    log(`voicecheck: ${Q.length} to check of ${SAID.length}; dictionary ${Object.keys(DICT).length} words; ${S.writes}/${WRITES} writes today`);
    const T0 = Date.now(), deadline = T0 + MAX_MIN * 60000;
    const timeLeft = MAX_MIN ? () => {
      const left = deadline - Date.now();
      if (left <= 0) throw new Stop(`time box of ${MAX_MIN} min used up`);
      return left;
    } : undefined;
    // 2. the intended reading (Gemini vocalizes by meaning, 25 a call), just before those sentences are listened to
    const nikud = async k => { const L = Q.slice(k, k + 25).filter(x => x.v.startsWith('he-') && !S.nik[x.t]).map(x => x.t); if (!L.length) return;
      const r = await gemini('/api/tts/nikud', { texts: L }, timeLeft);
      if (Array.isArray(r) && r.length === L.length) L.forEach((t, q) => { if (typeof r[q] === 'string' && sameWords(t, r[q])) S.nik[t] = r[q]; }); save(); };
    let n = 0;
    for (const it of Q) {
      timeLeft?.();   // CI: stop before the job's timeout
      if (n % 25 === 0) await nikud(n);
      n++; if (!made[pregenKey(it)] && (!it.v.startsWith('he-') || S.nik[it.t])) S.writes += 2;
      const r = await check(it, timeLeft); const o = S.items[id(it)] || {};
      S.items[id(it)] = { t: it.t, v: it.v, r: it.r, st: r.st, n: r.n, note: r.note || '', pend: r.pend || [], at: Date.now() };
      if (o.st === 'fix' && r.st === 'ok') { S.items[id(it)].st = 'fix'; S.items[id(it)].note = o.note; }   // fixed by a choice, now heard right
      save(); log(`${n}/${Q.length} ${r.st.padEnd(3)} ${sid(it.t)}`);
      if (n % 20 === 0) { const c = {}; for (const x of Object.values(S.items)) { const st = unverified(x) ? 'err' : x.st; c[st] = (c[st] || 0) + 1; }
        log(`progress ${n}/${Q.length} · ${Math.round((Date.now() - T0) / 60000)} min · ${JSON.stringify(c)} · writes ${S.writes}`);
        SWEEP = false; const nv = await applyVotes(); await bump(); DICT = (await call('/api/tts/fix')).j || DICT; marks = nv.marks; votes = nv.votes; await pages(votes, marks); SWEEP = true; }   // the parent may be choosing right now
    }
  } catch (e) { if (!(e instanceof Stop)) throw e; stopReason = 'sweep stopped: ' + e.message; }
  SWEEP = false; note(stopReason);
  await bump(); await choiceStatus(); choiceSummary(note, marks);
  await pages(votes, marks); await review();
  const c = {}; for (const x of Object.values(S.items)) { const st = unverified(x) ? 'err' : x.st; c[st] = (c[st] || 0) + 1; }
  log('done: ' + JSON.stringify(c) + ` · dictionary: ${Object.keys(DICT).length} words`);
  rep();
})().catch(e => { log('crashed: ' + (e instanceof NoKey ? e.message : errLine(e))); save(); process.exitCode = 1; });
