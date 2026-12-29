#!/usr/bin/env node
/* #5759, #6447 The blind listening test for the game's Google voice input form.
   See oren2/docs/voice-map.md for calibration, quota resume and the re-record gate.
   Usage:  node oren2/cf/tools/blindtest.js             the plan: candidates, characters, cost. Makes no call at all
           node oren2/cf/tools/blindtest.js --go        make the clips (PAID: only after the owner's yes), upload them, print the page's link
           node oren2/cf/tools/blindtest.js --results   read the private result and report the decision with sample clips
           node oren2/cf/tools/blindtest.js --pick      pick the 40 sentences again from the game's text into blindset.json (needs the built game;
                                                        a new sentence gets an empty "ipa", to be written by hand: --go refuses until it is)
   A vendor takes part when its key is in the environment: GEMINI_API_KEY, AZURE_SPEECH_KEY + AZURE_SPEECH_REGION, ELEVENLABS_API_KEY.
   All clips use 0.9×. Gemini and ElevenLabs need FFmpeg on PATH to set the tempo without changing the pitch.
   Google goes through our own site, so its characters count in the monthly voice cap (#3870). The site's parent key: DIAG_KEY or ~/.oren/diag.key.
   Private (#786): local clips, the clip map and spending are kept in ~/.oren/blindtest/. The site stores uploaded clips, marks and the private result.
   Keep this data and the printed results out of GitHub. Use a fresh private OREN_HOME for a separately approved test.
   HARD CAP: the cost of a call is written down BEFORE the call (a failed one stays counted); a call that would pass CAP_USD is not made.
   Prices: list prices read on 2026-12-25, free tiers not subtracted, so the real bill is lower or the same.

   #6447 Decision rule, fixed before listening: all 40 clips of a form must be
   judged good for words and stress. Unknowns block eligibility. When both forms
   qualify, keep plain letters. If neither qualifies, choose neither. Naturalness
   is a separate model opinion and never affects this decision. */
const path = require('path'), fs = require('fs'), os = require('os'), crypto = require('crypto');
const { spawn, spawnSync } = require('child_process');
const ROOT = path.resolve(__dirname, '..', '..');                  // oren2/
const SETF = path.join(__dirname, 'blindset.json');

/* ---- the 40 sentences ---- */
const bare = s => s.normalize('NFD').replace(/[\u0591-\u05C7]/g, '');
const words = s => s.normalize('NFD').match(/[\u05D0-\u05EA][\u0591-\u05C7\u05D0-\u05EA]*/g) || [];
/* hard words and numbers the voice got wrong before (voicecheck.js RISKY), and one spelling with several readings: one sentence for each */
// Pick a standalone 10 so baseline spelling uses the counting form without guessing a noun's gender.
const HARD = ['שְׁתֵּי', 'סִפְרַת', 'שְׁאֵרִית', 'כָּפוּל', 'רֶבַע', 'עֲשָׂרוֹת', 'חֲמִשִּׁים', 'עָשָׂר', /\b10[.!?]?$/, /\b3\b/];
const READ = ['סֵפֶר', 'סָפַר', 'סִפֵּר', 'סְפֹר', 'יָשֵׁן', 'יָשָׁן', 'פֶּתַח', 'פָּתַח', 'שָׂמָה', 'אֹכֶל'];
/* every fully vocalized Hebrew text in the game's own source: no kid-name token, no markup, no Latin letters */
function pool() {
  const F = fs.readdirSync(ROOT).filter(f => /\.js$/.test(f)).sort().concat('core.html'), S = new Set();
  for (const f of F) for (const m of fs.readFileSync(path.join(ROOT, f), 'utf8').matchAll(/(['"])((?:(?!\1)[^\\\n<>{}$_`=|/])+)\1/g)) {
    const t = m[2].trim(); if (!/^[\u05B0-\u05EA 0-9.,!?:–-]+$/.test(t) || !/[\u05B0-\u05BB]/.test(t)) continue;
    if (t.split(/\s+/).some(w => /[א-ת].*[א-ת]/.test(w) && !/[\u05B0-\u05BC\u05C1\u05C2]/.test(w))) continue; S.add(t); }
  return [...S];
}
function pick(L = pool()) {
  const out = [], used = new Set(), add = (g, t) => { if (!t) throw new Error('no sentence left for ' + g); used.add(t); out.push({ g, t }); };
  const n = t => t.split(/\s+/).length, line = L.filter(t => n(t) >= 4 && n(t) <= 9 && /[.!?]$/.test(t));
  /* a command at the start is said in the plural by the game (fullSpell), so the parent would hear another word than he reads */
  const has = w => { const free = L.filter(t => !used.has(t) && n(t) >= 3 && n(t) <= 9); const f = w instanceof RegExp ? t => w.test(t) : t => words(t).some(x => x.endsWith(w.normalize('NFD')));
    return free.find(t => f(t) && /[.!?]$/.test(t)) || free.find(f) || L.find(t => !used.has(t) && n(t) >= 2 && f(t)); };
  for (const w of HARD) add('hard', has(w)); for (const w of READ) add('readings', has(w));
  const spread = (g, P) => { for (let i = 0; i < 10; i++) add(g, P.slice(Math.floor(i * P.length / 10)).find(t => !used.has(t))); };
  spread('everyday', line.filter(t => !/\d/.test(t))); spread('short', L.filter(t => n(t) <= 2 && /[!?]$/.test(t)));
  return out;
}

/* ---- the candidates: voice + input form ---- */
const env = process.env, SITE = (env.SITE || 'https://oren-game.pages.dev').replace(/\/$/, '');
const CAP_USD = 2;
const RATE = 0.9;
const RATE_PERCENT = Math.round((RATE - 1) * 100) + '%';
/* a text with every word replaced by f(its IPA), the punctuation kept; x.ipa has one entry for each word of the spoken text */
const said = x => x.say || x.t;
const byIpa = (x, f) => { const P = x.ipa.split(' '); let i = 0; return said(x).normalize('NFC').replace(/[\u05D0-\u05EA][\u0591-\u05C7\u05D0-\u05EA]*/g, w => f(P[i++], w)); };
const FORMS = { plain: x => x.sent, nikud: x => said(x).normalize('NFC') };
const google = { voice: 'Google Chirp3-HD Kore', usd: s => s.length * 30 / 1e6,     // cloud.google.com/text-to-speech/pricing: $30 per 1M characters
  call: s => ({ url: SITE + '/api/tts/try?t=' + encodeURIComponent(s) + '&v=he-IL-Chirp3-HD-Kore&r=' + RATE, headers: { 'x-admin-key': siteKey() } }) };
/* $1 per 1M text tokens in, $18 per 1M audio tokens out (from 2027-01-01); counted high: a token a character, 32 audio tokens a second, 6 characters a second */
const gemini = { voice: 'Gemini 3.8 Flash TTS Kore', needsTempoAdjustment: true, keys: ['GEMINI_API_KEY'], usd: s => s.length / 1e6 + (2 + s.length / 6) * 32 * 18 / 1e6,
  call: s => ({ url: 'https://generativelanguage.googleapis.com/v1beta/interactions', headers: { 'content-type': 'application/json', 'x-goog-api-key': env.GEMINI_API_KEY },
    body: JSON.stringify({ model: 'gemini-3.8-flash-tts', input: s, response_format: { type: 'audio' }, generation_config: { speech_config: [{ voice: 'Kore' }] } }) }) };
const azure = { voice: 'Azure he-IL-HilaNeural', keys: ['AZURE_SPEECH_KEY', 'AZURE_SPEECH_REGION'], usd: s => s.length * 16 / 1e6,   // $16 per 1M characters, markup counted
  call: s => ({ url: 'https://' + env.AZURE_SPEECH_REGION + '.tts.speech.microsoft.com/cognitiveservices/v1',
    headers: { 'content-type': 'application/ssml+xml', 'Ocp-Apim-Subscription-Key': env.AZURE_SPEECH_KEY, 'X-Microsoft-OutputFormat': 'audio-24khz-96kbitrate-mono-mp3', 'user-agent': 'blindtest' },
    body: '<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" xml:lang="he-IL"><voice name="he-IL-HilaNeural"><prosody rate="' + RATE_PERCENT + '">' + s + '</prosody></voice></speak>' }) };
const eleven = { voice: 'ElevenLabs v4', needsTempoAdjustment: true, keys: ['ELEVENLABS_API_KEY'], usd: s => s.length * 80 / 1e6,    // $80 per 1M characters
  call: s => ({ url: 'https://api.elevenlabs.io/v1/text-to-speech/JBFqnCBsd6RMkjVDRZzb?output_format=mp3_44100_128', headers: { 'content-type': 'application/json', 'xi-api-key': env.ELEVENLABS_API_KEY },
    body: JSON.stringify({ text: s, model_id: 'eleven_v4' }) }) };
const TODAY = 'google-plain';                                       // what the game does now
const CANDS = [
  { id: TODAY, v: google, form: 'plain letters (today)', text: FORMS.plain },
  { id: 'google-nikud', v: google, form: 'nikud', text: FORMS.nikud },                       // Google's custom pronunciations leave he-IL out, so no phoneme form
  { id: 'gemini-plain', v: gemini, form: 'plain letters', text: FORMS.plain },
  { id: 'gemini-nikud', v: gemini, form: 'nikud', text: FORMS.nikud },                       // no phoneme input
  { id: 'azure-nikud', v: azure, form: 'nikud', text: FORMS.nikud },
  { id: 'azure-ipa', v: azure, form: 'exact phonemes', text: x => byIpa(x, (p, w) => '<phoneme alphabet="ipa" ph="' + p + '">' + bare(w) + '</phoneme>') },
  { id: 'eleven-nikud', v: eleven, form: 'nikud', text: FORMS.nikud },
  { id: 'eleven-ipa', v: eleven, form: 'exact phonemes', text: x => byIpa(x, p => '/' + p + '/') },
];                                                                  // OpenAI is not here: its speech API closes on 2027-01-06
const costOf = (c, set) => set.reduce((a, x) => a + c.v.usd(c.text(x)), 0);
const missing = c => (c.v.keys || []).filter(k => !env[k]);

/* ---- the private folder ---- */
const HOME = env.OREN_HOME || '~/.oren/'.replace('~', os.homedir()), DIR = path.join(HOME, 'blindtest'), STATE = path.join(DIR, 'state.json');
const load = () => { try { return JSON.parse(fs.readFileSync(STATE, 'utf8')); } catch (e) { if (e.code === 'ENOENT') return { spent: 0 }; throw e; } };   // a broken file stops here: it holds the money spent
const save = st => { fs.mkdirSync(DIR, { recursive: true }); fs.writeFileSync(STATE + '.tmp', JSON.stringify(st)); fs.renameSync(STATE + '.tmp', STATE); };
const siteKey = () => { if (env.DIAG_KEY) return env.DIAG_KEY; try { return fs.readFileSync(path.join(HOME, 'diag.key'), 'utf8').trim(); } catch (e) { return ''; } };
const readSet = () => { const L = JSON.parse(fs.readFileSync(SETF, 'utf8')); const bad = L.filter(x => !x.sent || (/\d/.test(x.t) && !x.say) || (x.ipa || '').split(' ').filter(Boolean).length !== words(said(x)).length);
  if (L.length !== 40 || bad.length) throw new Error('blindset.json is not ready: ' + L.length + ' sentences, without a full ipa / say / sent: ' + bad.map(x => x.t).join(' | ')); return L; };

function plan(set, log) {
  log('40 sentences: ' + ['hard', 'readings', 'everyday', 'short'].map(g => set.filter(x => x.g === g).length + ' ' + g).join(', '));
  let sum = 0;
  for (const c of CANDS) { const usd = costOf(c, set), no = missing(c); if (!no.length) sum += usd;
    log(`${c.id.padEnd(13)} ${(c.v.voice + ', ' + c.form).padEnd(48)} ${String(set.reduce((a, x) => a + c.text(x).length, 0)).padStart(5)} chars  $${usd.toFixed(3)}  ${no.length ? 'left out: no ' + no.join(', ') : 'takes part'}`); }
  log(`all ${CANDS.length} candidates: $${CANDS.reduce((a, c) => a + costOf(c, set), 0).toFixed(2)} · with the keys here: $${sum.toFixed(2)} · hard cap: $${CAP_USD.toFixed(2)}`);
  return sum;
}

/* ---- making the clips ---- */
const wav = pcm => { const h = Buffer.alloc(44); h.write('RIFF', 0); h.writeUInt32LE(36 + pcm.length, 4); h.write('WAVEfmt ', 8); h.writeUInt32LE(16, 16); h.writeUInt16LE(1, 20); h.writeUInt16LE(1, 22);
  h.writeUInt32LE(24000, 24); h.writeUInt32LE(48000, 28); h.writeUInt16LE(2, 32); h.writeUInt16LE(16, 34); h.write('data', 36); h.writeUInt32LE(pcm.length, 40); return Buffer.concat([h, pcm]); };
function adjustTempo(clip) {
  const r = spawnSync('ffmpeg', ['-v', 'error', '-i', 'pipe:0', '-af', 'atempo=' + RATE,
    '-ar', '24000', '-ac', '1', '-f', 's16le', 'pipe:1'], { input: clip, maxBuffer: 1500000 - 44, timeout: 10000 });
  if (r.error) throw r.error;
  if (r.status !== 0 || !r.stdout.length) throw new Error('FFmpeg tempo conversion failed: ' + r.stderr.toString().trim());
  return wav(r.stdout);
}
const audioIn = o => { if (!o || typeof o !== 'object') return ''; if (typeof o.data === 'string' && o.data.length > 100) return o.data; for (const v of Object.values(o)) { const d = audioIn(v); if (d) return d; } return ''; };
async function audio(r) {
  if (!r.ok) throw new Error(r.status + ' ' + (await r.text()).slice(0, 200));
  if (!/json/.test(r.headers.get('content-type') || '')) { const b = Buffer.from(await r.arrayBuffer()); if (!b.length) throw new Error('an empty clip'); return b; }
  const d = audioIn(await r.json()); if (!d) throw new Error('no audio in the answer');           // Gemini: base64 WAV, or bare 24 kHz PCM
  const b = Buffer.from(d, 'base64'); return b.subarray(0, 4).toString() === 'RIFF' ? b : wav(b);
}
class Cap extends Error {}
const clipFile = (c, i) => path.join(DIR, c.id + '-' + i);
async function make(c, set, st, log, gap) {
  let fails = 0;
  for (let i = 0; i < set.length; i++) {
    if (fs.existsSync(clipFile(c, i))) continue;
    const s = c.text(set[i]), usd = c.v.usd(s);
    if (st.spent + usd > CAP_USD) throw new Cap(`HARD CAP: $${st.spent.toFixed(3)} spent, the next clip would pass $${CAP_USD.toFixed(2)}. Stopped.`);
    st.spent += usd; save(st);
    const q = c.v.call(s);
    try {
      const clip = await audio(await fetch(q.url, { method: q.body ? 'POST' : 'GET', headers: q.headers, body: q.body }));
      fs.writeFileSync(clipFile(c, i), c.v.needsTempoAdjustment ? adjustTempo(clip) : clip); fails = 0;
    }
    catch (e) { log(`  ${c.id} sentence ${i + 1}: ${String(e.message || e)}`); if (++fails >= 2) { log(`  ${c.id}: two failures in a row, stopped`); return; } }
    await new Promise(r => setTimeout(r, gap));
  }
}
const shuffle = L => { const a = L.slice(); for (let i = a.length - 1; i > 0; i--) { const j = crypto.randomInt(i + 1); [a[i], a[j]] = [a[j], a[i]]; } return a; };
async function site(p, o = {}, allowMissing = false) { const r = await fetch(SITE + '/api/tts/listen/blind' + p, { ...o, headers: { 'x-admin-key': siteKey() } }); if (allowMissing && r.status === 404) return null; if (!r.ok) throw new Error('site ' + p + ': ' + r.status + ' ' + (await r.text()).slice(0, 200)); return r.json(); }
const linkOf = st => SITE + '/api/tts/listen?b=' + st.k;

async function go(set, log, gap = 4000) {                              // 15 calls a minute at most (Google 20 a minute, shared)
  const st = load(); if (st.k) { log('the test is already on the page: ' + linkOf(st)); return st; }
  const C = CANDS.filter(c => !missing(c).length);
  if (!siteKey()) throw new Error('no parent key (DIAG_KEY or ~/.oren/diag.key): nothing was made');
  const need = C.reduce((a, c) => a + set.reduce((b, x, i) => b + (fs.existsSync(clipFile(c, i)) ? 0 : c.v.usd(c.text(x))), 0), 0);
  if (st.spent + need > CAP_USD) throw new Cap(`HARD CAP: $${st.spent.toFixed(3)} spent and $${need.toFixed(3)} to go is over $${CAP_USD.toFixed(2)}. Nothing was made.`);
  const sig = crypto.createHash('sha256').update(JSON.stringify(set)).digest('hex');
  if (st.sig && st.sig !== sig) throw new Error('the 40 sentences changed since the first clips were made: delete ' + DIR + ' to start again');
  if (C.some(c => c.v.needsTempoAdjustment && set.some((x, i) => !fs.existsSync(clipFile(c, i))))) {
    const ffmpeg = spawnSync('ffmpeg', ['-version'], { stdio: 'ignore', timeout: 10000 });
    if (ffmpeg.error || ffmpeg.status !== 0) {
      throw new Error('FFmpeg is required on PATH to set the Gemini and ElevenLabs playback tempo. Nothing was made.');
    }
  }
  st.sig = sig; save(st);
  for (const c of C) await make(c, set, st, log, gap);
  const full = C.filter(c => set.every((x, i) => fs.existsSync(clipFile(c, i))));
  log('complete: ' + (full.map(c => c.id).join(', ') || 'none') + ` · counted so far: $${st.spent.toFixed(3)}`);
  if (full.length < C.length || full.length < 2 || !full.some(c => c.id === TODAY)) throw new Error('not every candidate with a key is complete, nothing is on the page. Run --go again (only missing clips are made), or remove the key of the one that fails.');
  /* Only the parent-key route receives the clip map. */
  const active = await site('/results', {}, true);
  const used = new Set(active?.s.flatMap(x => x.c) || []);
  const slots = shuffle(Array.from({ length: 1000 }, (_, n) => n).filter(n => !used.has(n))), map = {}, s = [];
  for (const i of shuffle(set.map((x, i) => i))) { const row = { t: set[i].t, c: [] };
    for (const c of shuffle(full)) { const n = slots.pop(); map[n] = c.id; await site('/clip?n=' + n, { method: 'POST', body: fs.readFileSync(clipFile(c, i)) }); row.c.push(n); } s.push(row); }
  const k = crypto.randomBytes(16).toString('hex'); await site('/set', { method: 'POST', body: JSON.stringify({ k, s, map }) });
  st.k = k; st.map = map; save(st); log('blind test uploaded: ' + linkOf(st)); return st;
}

/* ---- #6447 blind model ratings ---- */
const { measure, ear } = require('./voicelocal.js');
const MODELS = ['local', 'gemini-3.6-flash', 'gemini-3.5-flash', 'gemini-3-flash-preview',
  'gemini-3.8-flash', 'gemini-3.5-flash-lite', 'gemini-3.1-flash-lite'];
const ipaWords = ipa => ipa.trim().replace(/ɡ/g, 'g').replace(/[xħ]/g, 'χ')
  .replace(/[rɾ]/g, 'ʁ').replace(/ʔ/g, '').replace(/[.,!?;:]/g, '').split(/\s+/);
const sound = word => word.replace(/[ˈˌ]/g, '');
const stressAt = word => word.includes('ˈ') ? (word.split('ˈ')[0].match(/[aeiou]/g) || []).length : -1;
function compare(want, heard) {
  if (typeof heard !== 'string' || heard.length > 2000 ||
      !/^[a-zɡχħʁɾʔʃʒˈˌ\s.,!?;:]+$/iu.test(heard) || !/[aeiou]/.test(heard)) return null;
  const expected = ipaWords(want), actual = ipaWords(heard), wrong = [], stress = [];
  // Index stress by vowel in the continuous utterance so word breaks do not
  // shift stress or turn a matching transcription into a pronunciation error.
  if (sound(expected.join('')) === sound(actual.join(''))) {
    const accents = new Set();
    let vowel = 0;
    for (const token of actual) {
      if (stressAt(token) >= 0) accents.add(vowel + stressAt(token));
      vowel += (token.match(/[aeiou]/g) || []).length;
    }
    vowel = 0;
    let unclear = false;
    expected.forEach((word, i) => {
      const length = (word.match(/[aeiou]/g) || []).length;
      const at = stressAt(word);
      if (at >= 0 && !accents.has(vowel + at)) {
        if ([...accents].some(x => x >= vowel && x < vowel + length)) stress.push(i);
        else unclear = true;
      }
      vowel += length;
    });
    return unclear && !stress.length ? null : { wrong, stress };
  }
  if (expected.length !== actual.length) return { wrong: null, stress: [], wordCount: actual.length };
  let unclear = false;
  expected.forEach((word, i) => {
    if (sound(word) !== sound(actual[i])) wrong.push(i);
    else if (stressAt(word) >= 0 && stressAt(actual[i]) < 0) unclear = true;
    else if (stressAt(word) >= 0 && stressAt(word) !== stressAt(actual[i])) stress.push(i);
  });
  return unclear && !wrong.length && !stress.length ? null : { wrong, stress };
}
const clean = r => r && r.wrong?.length === 0 && !r.stress.length;

/* A judge that keeps failing on one clip abstains on it after this many tries (one try a run). */
const TRIES = 3;
/* The reply of /api/tts/verify as a listen result. 429 is handled by the caller. */
function heardFrom(status, answer) {
  const code = status === 200 ? answer.status : status;
  if (status === 200 && code === 404) return { gone: true };
  if (status === 200 && answer.ok) return answer.res || { failed: 'unreadable reply' };
  if ((code === 400 && !/api.?key/i.test(answer?.err)) || code === 413 || code === 500) return { failed: 'refused the listen (' + code + ')' };
  throw new Error('blind verification unavailable (' + code + '); resume with --rate');
}

async function rate({ rows, marks, controls, models, progress, listen, save, log }) {
  // At least ten independently verified clips, each giving a true and a false
  // reference. Include current human marks as additional word-only checks.
  const byClip = new Map(rows.flatMap(row => row.c.map(n => [n, row.ipa])));
  if (controls.length < 10 || new Set(controls.map(c => c.n)).size !== controls.length ||
      controls.some(c => !byClip.has(c.n) || !c.ipa || !c.wrong || !compare(c.ipa, c.wrong) || clean(compare(c.ipa, c.wrong)))) {
    throw new Error('need ten distinct verified controls with true and deliberately wrong IPA references');
  }
  const human = new Map(marks.flatMap(m => m.c.map(c => [c.n, { ...c, none: !!m.none, note: m.note || '' }])));
  const get = async (model, n) => {
    const heard = progress[model] ??= {};
    if (heard[n] && 'ipa' in heard[n]) return heard[n];
    const answer = await listen(model, n);
    if (answer?.deferred) return undefined;
    if (answer?.gone) return null;
    if (!answer || !(answer.ipa === null || typeof answer.ipa === 'string' && answer.ipa.length <= 2000)) {
      const tries = (heard[n]?.tries || 0) + 1;
      if (tries < TRIES) {
        heard[n] = { tries };
        await save();
        throw new Error(model + ' ' + (answer?.failed || 'returned no transcription response') + '; resume with --rate');
      }
      log(model + ' failed ' + tries + ' times on one clip: no answer is kept for it');
      heard[n] = { ipa: null, natural: null };
    } else heard[n] = { ipa: answer.ipa, natural: typeof answer.natural === 'boolean' ? answer.natural : null };
    await save();
    return heard[n];
  };
  const judges = [], qualification = [];
  let pending = false;
  for (const model of models) {
    const checks = [];
    let deferred = false, gone = false;
    for (const { n, ipa, wrong } of controls) {
      const answer = await get(model, n);
      if (answer === null) { gone = true; break; }
      if (answer === undefined) { deferred = true; break; }
      const yes = compare(ipa, answer?.ipa), no = compare(wrong, answer?.ipa);
      checks.push({ good: true, passed: !!clean(yes) }, { good: false, passed: !no || !!clean(no) });
    }
    if (gone) { log('SKIP ' + model + ' · not available (404)'); continue; }
    const proof = measure(checks);
    if (!deferred) {
      for (const [n, mark] of human) {
        if (!byClip.has(n) || (mark.none && !mark.w.length)) continue;
        const answer = await get(model, n);
        if (answer === null) { gone = true; break; }
        if (answer === undefined) { deferred = true; break; }
        const reading = compare(byClip.get(n), answer?.ipa);
        checks.push({ good: !mark.w.length, passed: reading ? reading.wrong?.length === 0 : !!mark.w.length });
      }
    }
    if (gone) { log('SKIP ' + model + ' · not available (404)'); continue; }
    if (deferred) { pending = true; continue; }
    const combined = measure(checks);
    const pass = proof.pass && combined.pass;
    qualification.push({ model, pass, controls: proof, combined });
    log(`${pass ? 'PASS' : 'FAIL'} ${model} · controls: ${proof.caught}/${proof.bad} caught, ${proof.alarms}/${proof.good} false alarms · with existing marks: ${combined.caught}/${combined.bad} caught, ${combined.alarms}/${combined.good} false alarms`);
    if (pass) judges.push(model);
    if (judges.length === 3) break;
  }
  if (pending && judges.length < 3) return { complete: false };
  if (judges.length < 2) return { complete: false, reason: 'no judge qualified' };
  const ratings = [];
  for (const row of rows) for (const n of row.c) {
    const votes = [];
    for (const model of judges) {
      const answer = await get(model, n);
      if (answer === undefined) return { complete: false };
      // A judge that disappeared during the rating: choose the judges again without it.
      if (answer === null) return rate({ rows, marks, controls, models: models.filter(m => m !== model), progress, listen, save, log });
      const reading = compare(row.ipa, answer?.ipa);
      votes.push({ model, reading, natural: answer?.natural ?? null });
      if (votes.length === 2 && votes[0].reading && JSON.stringify(votes[0].reading) === JSON.stringify(reading)) break;
    }
    const winner = votes.find(v => v.reading && votes.filter(w => JSON.stringify(w.reading) === JSON.stringify(v.reading)).length >= 2);
    const opinions = votes.map(v => v.natural).filter(v => typeof v === 'boolean');
    ratings.push({ n, status: winner ? clean(winner.reading) ? 'good' : 'bad' : 'unknown',
      ...winner?.reading, votes, natural: opinions.length && opinions.every(v => v === opinions[0]) ? opinions[0] : null,
      parent: human.get(n) || null });
  }
  return { complete: true, ratings, qualification };
}

function decide(ratings, map) {
  const eligible = id => {
    const clips = ratings.filter(r => map[r.n] === id);
    return clips.length === 40 && clips.every(r => r.status === 'good');
  };
  return { id: [TODAY, 'google-nikud'].find(eligible) || 'neither' };
}

const post = body => ({ method: 'POST', body: JSON.stringify(body) });
async function privateTest() {
  const r = await site('/results');
  if (r.map) return r;
  const st = load();
  if (st.k !== r.k || !st.map) throw new Error('existing blind test needs its original private clip map imported by the clip-making agent');
  await site('/map', post({ k: st.k, map: st.map }));
  return site('/results');
}
const label = id => ({ [TODAY]: 'plain letters', 'google-nikud': 'nikud', neither: 'neither is good' })[id];
function report(r, log) {
  const result = r.result;
  if (!result) { log('Model ratings are pending.'); return; }
  const url = SITE + '/api/tts/listen?b=' + r.k + '&result=1';
  const unknown = result.ratings.filter(rating => rating.status === 'unknown').length;
  log(`Voice test: ${label(result.id)}${unknown ? ` (${unknown} of 80 clips unknown)` : ''} · sample clips: ${result.samples.map(n => SITE + '/api/tts/listen/blind/clip?k=' + r.k + '&n=' + n).join(' ')}${result.natural ? ` · model naturalness opinions: ${result.natural.natural} natural, ${result.natural.unnatural} unnatural, ${result.natural.uncertain} uncertain` : ''} · object: ${url}`);
  if (result.id === 'neither') {
    log('QUESTION: May agents test alternative voices? Azure Hila is $16 per million characters (AZURE_SPEECH_KEY and AZURE_SPEECH_REGION); ElevenLabs is estimated at $80 per million characters (ELEVENLABS_API_KEY). (recommend: Azure Hila under a $2 cap)');
  }
}
async function results(set, log) {
  const r = await privateTest();
  report(r, log);
  return r;
}
async function runRatings(set, log) {
  const r = await privateTest();
  if (r.result) return report(r, log);
  const candidates = new Map(set.map(x => [x.t, x.ipa]));
  const rows = r.s.map(x => ({ ...x, ipa: candidates.get(x.t) }));
  if (rows.length !== 40 || new Set(rows.map(x => x.t)).size !== 40 ||
      rows.some(x => !x.ipa || x.c.length !== 2 || !x.c.some(n => r.map[n] === TODAY) ||
        !x.c.some(n => r.map[n] === 'google-nikud'))) throw new Error('the current test must contain both Google forms of the 40 reference sentences');
  const controls = r.controls;
  if (!controls) throw new Error('no verified controls on the site; use --controls with a private reference manifest');
  const st = load(), progress = st.rating?.k === r.k ? st.rating.progress : {};
  st.rating = { k: r.k, progress };
  const quotaDay = () => new Date().toLocaleDateString('en-CA', { timeZone: 'America/Los_Angeles' });
  const localModel = env.VOICE_EAR || path.join(os.homedir(), '.cache', 'voice-ear');
  let lastCall = 0, local;
  const listen = async (model, n) => {
    if (model === 'local') {
      local ??= ear();
      const response = await fetch(SITE + '/api/tts/listen/blind/clip?k=' + r.k + '&n=' + n);
      if (!response.ok) throw new Error('clip unavailable; resume with --rate');
      return { ipa: await local.hear(Buffer.from(await response.arrayBuffer())) };
    }
    const wait = 7500 - (Date.now() - lastCall);
    if (wait > 0) await new Promise(resolve => setTimeout(resolve, wait));
    const day = quotaDay();
    if (st.quota?.day !== day) st.quota = { day, counts: {} };
    if ((st.quota.counts[model] || 0) >= 15) return { deferred: true };
    st.quota.counts[model] = (st.quota.counts[model] || 0) + 1;
    save(st);
    lastCall = Date.now();
    const response = await fetch(SITE + '/api/tts/verify', {
      ...post({ m: model, blindClip: { k: r.k, n } }),
      headers: { 'x-admin-key': siteKey(), 'content-type': 'application/json' },
      signal: AbortSignal.timeout(60000),
    });
    const answer = response.ok ? await response.json() : null;
    if (answer?.status === 429) {
      st.quota.counts[model] = 15;
      save(st);
      return { deferred: true };
    }
    return heardFrom(response.status, answer);
  };
  let result;
  try { result = await rate({ rows, marks: r.marks, controls, models: MODELS.filter(model => model !== 'local' || fs.existsSync(localModel)), progress, listen, log, save: () => save(st) }); }
  finally { local?.close(); }
  if (!result.complete) { log(result.reason || 'Daily quota reached. Resume with --rate after the Pacific quota reset.'); return; }
  const { id } = decide(result.ratings, r.map);
  const natural = result.ratings.reduce((count, row) => {
    count[row.natural === null ? 'uncertain' : row.natural ? 'natural' : 'unnatural']++;
    return count;
  }, { natural: 0, unnatural: 0, uncertain: 0 });
  const samples = id === 'neither' ? rows[0].c : rows.slice(0, 3).map(row => row.c.find(n => r.map[n] === id));
  const finished = { id, ratings: result.ratings, qualification: result.qualification, samples, natural };
  await site('/result', post({ k: r.k, result: finished }));
  report({ ...r, result: finished }, log);
}

/* the game's own spelling of each sentence (what the voice gets today), from the built page */
async function pickFile(log) {
  const old = fs.existsSync(SETF) ? JSON.parse(fs.readFileSync(SETF, 'utf8')) : [], L = pick();
  const b = await require('playwright').chromium.launch(); let sent;
  try { const p = await b.newPage(); await p.goto(require('url').pathToFileURL(path.join(ROOT, 'index.html')).href); await p.waitForFunction(() => window.__fullSpell);
    sent = await p.evaluate(T => T.map(t => window.__fullSpell(t)), L.map(x => x.t)); } finally { await b.close(); }
  const rows = L.map((x, i) => { const o = old.find(y => y.t === x.t) || {}; return { ...x, sent: sent[i], ...(/\d/.test(x.t) ? { say: o.say || '' } : {}), ipa: o.ipa || '' }; });
  fs.writeFileSync(SETF, '[\n' + rows.map(r => JSON.stringify(r)).join(',\n') + '\n]\n'); log(rows.filter(r => !r.ipa).length + ' sentences still need their ipa in ' + SETF);
}
module.exports = { pick, pool, bare, words, CANDS, TODAY, CAP_USD, costOf, readSet, plan, go, results, rate, decide, heardFrom };
if (require.main === module) (async () => {
  const a = process.argv.slice(2); if (a.length > 1 || (a[0] && !['--go', '--results', '--pick', '--rate', '--controls', '--notified', '--rerecord-ready'].includes(a[0]))) { console.error('usage: blindtest.js [--go | --results | --pick | --rate | --controls | --notified | --rerecord-ready]'); process.exitCode = 2; return; }
  if (a[0] && a[0] !== '--pick' && env.HTTPS_PROXY && !env.NODE_USE_ENV_PROXY) {   // Node's fetch reads the proxy only with this flag
    spawn(process.execPath, process.argv.slice(1), { stdio: ['inherit', 'inherit', 'inherit', 'ipc'], env: { ...env, NODE_USE_ENV_PROXY: '1' } })
      .on('exit', c => { process.exitCode = c == null ? 1 : c; })
      .on('error', e => { console.error(e.message); process.exitCode = 1; });
    return;
  }
  // The IPC channel closes even if the proxy parent is forcibly killed.
  if (process.channel) {
    process.once('disconnect', () => process.exit(1));
    process.channel.unref();
  }
  const log = m => console.log(m);
  if (a[0] === '--pick') return pickFile(log);
  const set = readSet(); if (a[0] === '--results') return void await results(set, log);
  if (a[0] === '--rate') return runRatings(set, log);
  if (a[0] === '--controls') {
    const r = await privateTest();
    if (!env.BLIND_CONTROLS) throw new Error('BLIND_CONTROLS must point to a private JSON array of {n, ipa, wrong} verified by an agent listening to those clips');
    return site('/controls', post({ k: r.k, controls: JSON.parse(fs.readFileSync(env.BLIND_CONTROLS, 'utf8')) }));
  }
  if (a[0] === '--notified') {
    const r = await privateTest();
    return site('/notified', post({ k: r.k }));
  }
  if (a[0] === '--rerecord-ready') {
    const r = await privateTest();
    if (!r.ready) throw new Error('re-record is waiting for a qualifying result and the owner objection window (#5763)');
    log('Re-record ready for ' + label(r.result.id));
    return;
  }
  plan(set, log); if (a[0] === '--go') await go(set, log); else log('nothing was called. To make the clips: --go (paid, only after the owner said yes)');
})().catch(e => { console.error(String(e && e.message || e)); process.exitCode = 1; });
