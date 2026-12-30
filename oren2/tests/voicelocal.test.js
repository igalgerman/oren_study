// #5761 the local pronunciation checker: target sounds from the author's nikud against what a local model heard (cf/tools/voicelocal.js, voicecheck.js --local).
// The IPA strings are real answers of phonikud 0.4.1 (targets) or hand-written wrong readings (heard); no model and no network here.
const L = require('./lib'), fs = require('fs'), os = require('os'), path = require('path');
const V = require(path.join(L.ROOT, 'cf', 'tools', 'voicelocal.js')), WORDS = require('../voice-words.json');
const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (!c && i ? ' — ' + i : ''));
const say = (t, n) => V.reading(t, n, WORDS), forms = (t, n) => say(t, n).map(x => x.n ? x.n[0] : '?').join(' ');
(async () => {
  /* 1. the reading of each spoken word: the author's nikud, then the word list */
  ok('each spoken word takes the author\'s nikud, also in full spelling', forms('חילוק עים שארית', 'חִלּוּק עִם שְׁאֵרִית') === 'חִלּוּק עִם שְׁאֵרִית', forms('חילוק עים שארית', 'חִלּוּק עִם שְׁאֵרִית'));
  ok('a command said in the plural takes the word list, not the author\'s singular', forms('לחצו על הכפתור', 'לְחַץ עַל הַכַּפְתּוֹר') === 'לַחֲצוּ עַל הַכַּפְתּוֹר', forms('לחצו על הכפתור', 'לְחַץ עַל הַכַּפְתּוֹר'));
  ok('numbers: digits get their reading, with a joined prefix', forms('יש 4 עשרות ו- 2 אחדות', 'יֵשׁ 4 עֲשָׂרוֹת וְ- 2 אֲחָדוֹת') === 'יֵשׁ אַרְבַּע עֲשָׂרוֹת וּשְׁתֵּי אֲחָדוֹת', forms('יש 4 עשרות ו- 2 אחדות', 'יֵשׁ 4 עֲשָׂרוֹת וְ- 2 אֲחָדוֹת'));
  ok('a number word never takes the nikud of another word with the same consonants', forms('חצי, 3 ← שליש', 'חֲצִי, 3 ← שְׁלִישׁ') === 'חֲצִי שָׁלוֹשׁ שְׁלִישׁ', forms('חצי, 3 ← שליש', 'חֲצִי, 3 ← שְׁלִישׁ'));
  ok('ten alone, and ten inside eleven, are read differently', forms('עשר ועוד אחד עשר', 'x') === 'עֶשֶׂר וְעוֹד אֶחָד עָשָׂר', forms('עשר ועוד אחד עשר', 'x'));
  ok('every number 0-1000 and every plural command has a reading', !V.missingSay(WORDS).length, V.missingSay(WORDS).join(' '));
  ok('"and" may be said ve, also where the book says u or va', say('ומורידים ויום', 'וּמוֹרִידִים וָיוֹם').map(x => x.n[1]).join(' ') === 'וְמוֹרִידִים וְיוֹם' && say('שלום', 'שָׁלוֹם')[0].n.length === 1, JSON.stringify(say('ומורידים ויום', 'וּמוֹרִידִים וָיוֹם')));
  ok('a sign the voice may read aloud (=) is a place for any word, not an extra word', say('זוגי = אפשר', 'זוּגִי = אֶפְשָׁר').map(x => x.n ? 1 : 0).join('') === '101', JSON.stringify(say('זוגי = אפשר', 'זוּגִי = אֶפְשָׁר')));
  ok('a word with no nikud and no entry has no reading (never guessed)', say('גלגל', 'גלגל')[0].n === null);
  ok('a letter said by its name takes the names list, and another sound fails', forms('האות א', 'הָאוֹת א') === 'הָאוֹת אָלֶף' && forms('5 ס״מ', '5 ס״מ').endsWith(' סֶנְטִימֶטֶר')
    && !V.judge(V.targets(say('א', 'א'), [['ʔˈalef']]), 'bet').ok, JSON.stringify([say('האות א', 'הָאוֹת א'), say('5 ס״מ', '5 ס״מ')]));
  ok('a bare letter that does not stand for itself takes no name', say('גלגל ה גדול', 'x')[1].n === null, JSON.stringify(say('גלגל ה גדול', 'x')));

  /* 2. heard against target */
  const T = V.targets([{ w: 'ספרת', n: ['a'] }, { w: 'האחדות', n: ['b'] }], [['sifʁˈat'], ['haʔaχadˈot']]);
  const j = h => V.judge(T, h);
  ok('the right reading passes', j('sifʁˈat haʔaχadˈot').ok); ok('no space, no stress, no glottal stop: still right', j('sifʁataaχadot').ok, JSON.stringify(j('sifʁataaχadot')));
  ok('a wrong vowel (אַחְדוּת) fails and names the word', (r => !r.ok && r.wrong.join() === '1')(j('sifʁat haʔaχdut')), JSON.stringify(j('sifʁat haʔaχdut')));
  ok('a missing word fails', (r => !r.ok && r.missing.join() === '1')(j('sifʁat')), JSON.stringify(j('sifʁat')));
  ok('an extra word fails', (r => !r.ok && r.extra === 1 && !r.wrong.length)(j('sifʁat ʃaloʃ haʔaχadot')), JSON.stringify(j('sifʁat ʃaloʃ haʔaχadot')));
  const extra = h => (r => !r.ok && r.extra === 1 && !r.wrong.length && !r.missing.length)(j(h));
  ok('an extra word of two sounds fails: lo at the start and between words, ze at the end', extra('lo sifʁat haʔaχadot') && extra('sifʁat lo haʔaχadot') && extra('sifʁat haʔaχadot ze'), JSON.stringify(['lo sifʁat haʔaχadot', 'sifʁat lo haʔaχadot', 'sifʁat haʔaχadot ze'].map(j)));
  ok('one stray sound between words is not an extra word (a named limit)', j('sifʁat haʔaχadot a').ok && j('sifʁat haʔaχadot m').ok);
  ok('silence fails', !j('').ok);
  const J = V.targets([{ w: 'שיטה', n: ['a'] }, { w: 'אחדות', n: ['b'] }], [['ʃitˈa'], ['ʔaχadˈot']]);
  ok('two words that meet in the same sound are said as one: right; a sound missing elsewhere is still wrong', V.judge(J, 'ʃitˈa ʔaχadˈot').ok && V.judge(J, 'ʃitaχadot').ok && !V.judge(J, 'ʃita ʔaχdot').ok && !V.judge(J, 'ʃit ʔχadot').ok);
  const P = V.targets([{ w: 'פעמה', n: ['x'] }], [['pʔamˈa']]);
  ok('a shva said as e is not an error, another vowel is', V.judge(P, 'peʔama').ok && !V.judge(P, 'poʔama').ok);
  const U = V.targets([{ w: 'גלגל', n: null }, { w: 'גדול', n: ['x'] }], [null, ['ɡadˈol']]);
  ok('a word with no reading is not judged, the others are', (r => r.ok && r.unknown === 1)(V.judge(U, 'ɡalɡal ɡadol')) && !V.judge(U, 'ɡalɡal ɡdola').ok);
  const A = V.targets([{ w: 'שמונה', n: ['a', 'b'] }], [['ʃmonˈe', 'ʃmonˈa']]);
  ok('two allowed readings: each passes, a third does not', V.judge(A, 'ʃmone').ok && V.judge(A, 'ʃmona').ok && !V.judge(A, 'ʃmini').ok);

  /* 3. the measurement against the human marks */
  const row = (good, passed) => ({ good, passed }), many = (n, x) => Array(n).fill(x);
  const m = V.measure([...many(9, row(false, false)), row(false, true), ...many(9, row(true, true)), row(true, false)]);
  ok('9 of 10 bad caught and 1 of 10 good flagged is a pass', m.pass && m.caught === 9 && m.bad === 10 && m.alarms === 1 && m.good === 10, JSON.stringify(m));
  ok('8 of 10 caught is a fail, of that half only', (m => !m.pass && !m.sharp && m.calm)(V.measure([...many(8, row(false, false)), ...many(2, row(false, true)), ...many(10, row(true, true))])));
  ok('2 of 10 false alarms is a fail, of that half only', (m => !m.pass && m.sharp && !m.calm)(V.measure([...many(10, row(false, false)), ...many(8, row(true, true)), ...many(2, row(true, false))])));
  ok('fewer than 10 bad or 10 good marks is never a pass, and says so', [[], many(5, row(false, false)), [...many(9, row(false, false)), ...many(30, row(true, true))], [...many(30, row(false, false)), ...many(9, row(true, true))]].every(L => (m => !m.pass && m.few)(V.measure(L))) && !m.few);

  /* 3b. #6016 the limit is tuned on one part of the marks and checked on the other, which was kept aside */
  const mk = (good, n, passed, from = 0) => [...Array(n)].map((_, i) => ({ t: (good ? 'g' : 'b') + (from + i), good, passed: typeof passed === 'function' ? passed(from + i) : passed }));
  const at = (a, b, c) => ({ 1: a, 1.5: b, 2: c });
  const P10 = V.parts([...mk(true, 10, at(true, true, true)), ...mk(false, 10, at(false, false, false))]);
  ok('the split keeps good and bad examples in both parts of this fixture, regardless of order', P10.every(p => p.some(r => r.good) && p.some(r => !r.good))
    && JSON.stringify(V.parts([...P10[1], ...P10[0]].reverse()).map(p => p.map(r => r.t).sort())) === JSON.stringify(P10.map(p => p.map(r => r.t).sort())), JSON.stringify(P10.map(p => p.map(r => r.t))));
  const added = V.parts([...P10.flat(), ...mk(true, 12, at(true, true, true), 10), ...mk(false, 12, at(false, false, false), 10)]);
  ok('adding marks leaves every existing held mark in the held part', P10[1].every(r => added[1].includes(r)));
  ok('two marks of one sentence never sit in both parts', (p => p.every(x => !x.some(r => p.find(y => y !== x).some(o => o.t === r.t))))(V.parts([...mk(true, 10, at(true, true, true)), ...mk(true, 10, at(true, true, true))])));
  const T1b = V.tune([...mk(true, 10, at(false, true, true)), ...mk(false, 10, at(false, false, true))]);
  ok('tune: the strictest limit that does best on the tune part is taken', T1b.pass && T1b.limit === 1.5 && T1b.held.caught === T1b.held.bad && T1b.held.alarms === 0 && T1b.tune.bad > 0 && T1b.bad === 10, JSON.stringify(T1b));
  /* the kept-aside part alone decides which of its clips are wrong: the choice of limit does not see them */
  const rows = [...mk(true, 10, at(true, true, true)), ...mk(false, 10, at(false, true, true))], [, held] = V.parts(rows);
  held.filter(r => !r.good).forEach(r => r.passed = at(true, true, true));
  const T2 = V.tune(rows);
  ok('a limit that fits the tune part but misses on the kept-aside part is not a pass', !T2.pass && T2.limit === 1 && T2.tune.caught === T2.tune.bad && T2.held.caught === 0 && !T2.sharp && T2.calm, JSON.stringify(T2));
  const rows3 = [...mk(true, 10, at(true, true, true)), ...mk(false, 10, at(false, false, false))]; V.parts(rows3)[1].filter(r => r.good)[0].passed = at(false, false, false);
  ok('one held false alarm fails the held bar even when all marks meet it', (r => !r.pass && !r.calm && r.sharp && r.alarms === 1)(V.tune(rows3)));
  ok('tune: fewer than 10 bad or good marks is never a pass', (r => !r.pass && r.few)(V.tune([...mk(true, 30, at(true, true, true)), ...mk(false, 9, at(false, false, false))])) && !V.tune([]).pass);

  /* one sentence holds every mark of a kind: the kept-aside part has none of it, so nothing was checked there */
  const one = good => [...Array(10)].map(() => ({ t: 'g0', good, passed: at(good, good, good) }));
  ok('tune: a kept-aside part with no bad or no good mark is too few, never a pass', [[false, true], [true, false]].every(([lone, other]) => (r => !r.pass && r.few)(V.tune([...one(lone), ...mk(other, 10, at(other, other, other))]))));

  /* 4. one clip: heard, made again in another input form, or listed for a person. The clip is fake: its bytes are the sounds it says */
  const IPA = { 'סִפְרַת': 'sifʁˈat', 'הָאֲחָדוֹת': 'haʔaχadˈot' }, BAD = 'sifʁat haʔaχdut', GOOD = 'sifʁat haʔaχadot';
  const world = (first, tries) => { const w = { live: first, tried: [], stored: [] };
    w.io = { target: async L => L.map(n => IPA[n] || ''), hear: async b => String(b), clip: async () => w.live && Buffer.from(w.live),
      make: async t => { w.tried.push(t); return Buffer.from(tries(t)); }, store: async (t, only) => { w.stored.push(only); w.live = tries(t); return true; } }; return w; };
  const T1 = 'ספרת האחדות', N1 = 'סִפְרַת הָאֲחָדוֹת', run = w => V.checkClip(T1, N1, WORDS, w.io);
  { const w = world(GOOD, () => GOOD); let listens = 0;
    w.io.hear = async () => { listens++; return GOOD; };
    const r = await V.checkClip('גלגל', 'גלגל', WORDS, w.io);
    ok('no known reading: judge cannot pass and the clip is reported as unjudged', !V.judge([{ w: 'גלגל', alts: null }], GOOD).ok && r.st === 'unjudged' && !listens && !w.tried.length && !w.stored.length); }
  { const w = world(GOOD, () => GOOD), r = await run(w); ok('a good clip passes and nothing is made', r.st === 'ok' && !w.tried.length && !w.stored.length, JSON.stringify(r)); }
  { const w = world(BAD, () => GOOD); w.io.hear = async (b, again) => again ? 'sifʁut haʔaχadot' : String(b); const r = await run(w); ok('an error counts only when both listens have it at the same word', r.st === 'ok' && !w.tried.length, JSON.stringify(r)); }
  { const w = world(BAD, () => BAD); w.io.hear = async (b, again) => again ? 'sifʁut haʔaχdut' : String(b); const r = await run(w); ok('two listens: only the word that is wrong in both is named', r.st === 'bad' && r.words.join() === 'האחדות', JSON.stringify(r)); }
  { const w = world(BAD, () => GOOD), r = await run(w); ok('a failed clip is made again with nikud on the wrong word only, and stored when it is right', r.st === 'fix' && w.tried[0] === 'ספרת הָאֲחָדוֹת' && w.stored.length === 1 && w.stored[0]['האחדות'] === 'הָאֲחָדוֹת', JSON.stringify([r, w.tried, w.stored])); }
  { const w = world(BAD, t => /[\u05B0-\u05BC]/.test(t) ? BAD : GOOD), r = await run(w); ok('nikud did not help: the next form is a respelling', r.st === 'fix' && w.tried.length === 2 && !/[\u05B0-\u05BC]/.test(w.tried[1]) && w.tried[1] !== T1, JSON.stringify(w.tried)); }
  { const w = world(BAD, () => BAD), r = await run(w); ok('still wrong in every form: listed with its word, the live clip is not touched', r.st === 'bad' && r.words.join() === 'האחדות' && w.tried.length >= 2 && w.tried.length <= 3 && !w.stored.length, JSON.stringify([r, w.tried])); }
  { const w = world(BAD, () => GOOD); w.io.store = async () => true; const r = await run(w); ok('the stored clip is heard again: still wrong = listed, not called fixed', r.st === 'bad', JSON.stringify(r)); }
  { const w = world(BAD, () => GOOD); w.io.make = null; const r = await run(w); ok('no budget to make a clip: it waits, it is not listed as beyond repair', r.st === 'wait', JSON.stringify(r)); }
  { const w = world('sifʁut haʔaχadot', () => GOOD), a = await run(w), b = await V.checkClip(T1, N1, WORDS, w.io, 1.5); ok('the limit of the clip check is the tuned one', a.st !== 'ok' && b.st === 'ok', JSON.stringify([a, b])); }
  { const w = world('', () => GOOD), r = await run(w); ok('a clip that was not made yet is not judged', r.st === 'none'); }

  /* 5. the author's nikud of a sent text: the pair, or the same sentence with other numbers */
  const src = V.nikudOf([{ t: 'יש 3 כדורים', v: 'he-x', r: 0.9, n: 'יֵשׁ 3 כַּדּוּרִים' }, { t: 'שלום', v: 'he-x', r: 0.9, n: '\u2062שָׁלוֹם\u2062' }]);
  ok('nikud of a sent text: exact, without the pair marks', src('שלום') === 'שָׁלוֹם', src('שלום'));
  ok('nikud of a sent text: the same sentence with another number', src('יש 5 כדורים') === 'יֵשׁ 5 כַּדּוּרִים', src('יש 5 כדורים'));
  ok('nikud of a sent text: unknown = empty', src('אין') === '');

  /* 6. the marks: the newest one of a clip counts; a clip made again after its mark is no evidence */
  const M = V.marked([{ t: 'א', v: 'he-x', r: 0.9, ok: false, at: 1 }, { t: 'א', v: 'he-x', r: 0.9, ok: true, at: 2 }, { t: 'ב', v: 'he-x', r: 0.9, ok: false, at: 3 }, { t: 'cat', v: 'en-x', r: 0.85, ok: true, at: 4 }], x => x.t === 'ב');
  ok('marks: newest per clip, Hebrew only, remade clips left out', M.length === 1 && M[0].t === 'א' && M[0].good === true, JSON.stringify(M));

  ok('marks: a bad mark whose word was corrected later is no evidence (the clip was made again), a good one stays', V.repaired({ t: 'ספרת האחדות', w: ['האחדות'], ok: false, at: 5 }, { 'האחדות': 'x' }, {}) && V.repaired({ t: 'ספרת האחדות', w: [], ok: false, at: 5 }, {}, { 'ספרת#1': { v: 'y', at: 9 } })
    && !V.repaired({ t: 'ספרת האחדות', w: [], ok: false, at: 5 }, { 'שלום': 'x' }, { 'ספרת': { v: 'y', at: 3 } }) && !V.repaired({ t: 'ספרת האחדות', w: [], ok: true, at: 5 }, { 'האחדות': 'x' }, {}));
  ok('every older marked sentence has a reading for its words, and its nikud gives the same consonants', Object.entries(require('../voice-marked.json').nikud).every(([t, n]) => V.mat(t) === V.mat(n) && say(t, n).filter(x => !x.n).length <= 1));

  /* 7. the python side: one JSON line in, one out; its errors carry no text */
  const D = fs.mkdtempSync(path.join(os.tmpdir(), 'vl-')); fs.mkdirSync(path.join(D, 'phonikud'));
  fs.writeFileSync(path.join(D, 'phonikud', '__init__.py'), 'def phonemize(t, **k):\n    if t == "boom": raise ValueError("secret " + t)\n    return "<" + t + ">"\n');
  const ear = V.ear({ python: 'python3', env: { ...process.env, PYTHONPATH: D } });
  ok('voicelocal.py: the sounds of each reading, in order', (await ear.target(['אָ', 'בָּ'])).join() === '<אָ>,<בָּ>');
  const err = await ear.target(['boom']).then(() => '', e => require('../cf/tools/shortid.js').errLine(e)); ok('voicelocal.py: an error says its type and code line only, also in the output', /ValueError __init__\.py:\d+/.test(err) && !/secret|boom/.test(err), err);
  ok('voicelocal.py: goes on after an error', (await ear.target(['ג'])).join() === '<ג>'); ear.close();
  /* the speech model: a fake faster_whisper that takes only what the real one takes; it hears the clip's own bytes */
  fs.writeFileSync(path.join(D, 'faster_whisper.py'), `import io
class Seg:
    def __init__(s, t): s.text = t
class WhisperModel:
    n = 0
    def __init__(s, name, *, device="auto", compute_type="default", cpu_threads=0): WhisperModel.n += 1; assert name == "/ear"
    def transcribe(s, audio, *, language=None, task="transcribe", beam_size=5, temperature=0.0, condition_on_previous_text=True):
        assert language == "he" and WhisperModel.n == 1
        if not isinstance(audio, io.BytesIO): return iter([Seg('n%d %s' % (audio.n, audio.kind))]), None
        return iter([Seg(" " + w) for w in audio.read().decode().split()]), None
`);
  fs.writeFileSync(path.join(D, 'numpy.py'), 'class A:\n    def __init__(s, n): s.n = n; s.kind = ""\n    def astype(s, k): s.kind = k; return s\ndef arange(a, b=None, step=1): return A(int(((a if b is None else b)) / step + 0.999))\ndef interp(x, xp, fp): return A(x.n)\n');
  fs.rmSync(path.join(D, 'faster_whisper'), { recursive: true, force: true }); fs.mkdirSync(path.join(D, 'faster_whisper')); fs.renameSync(path.join(D, 'faster_whisper.py'), path.join(D, 'faster_whisper', '__init__.py'));
  fs.writeFileSync(path.join(D, 'faster_whisper', 'audio.py'), 'def decode_audio(f): return [0.0] * len(f.read())\n');
  const ear2 = V.ear({ python: 'python3', env: { ...process.env, PYTHONPATH: D, VOICE_EAR: '/ear' } });
  ok('voicelocal.py: a clip gives the sounds of all its parts in IPA (the example of the model card), the model is loaded once', (await ear2.hear(Buffer.from("Sal'om qol'am"))) === 'ʃalˈom ʔolˈam' && (await ear2.hear(Buffer.from('dZirafa')) ) === 'dʒiʁafa');
  ok('voicelocal.py: the second listen hears the clip slower (longer), as float32', (await ear2.hear(Buffer.from('x'.repeat(92)), true)) === 'n100 float32'); ear2.close(); fs.rmSync(D, { recursive: true, force: true });
  /* 8. the real command on a fake site: measure first, then check, store and list; the output holds counts and short ids only */
  const cp = require('child_process'), GOODMARK = 'שלום', V0 = 'he-IL-Chirp3-HD-Kore';
  const cli = async (badHeard, args, state, goodHeard, marks = [], first = BAD, { votes = {}, trial = GOOD } = {}) => {
    const H = fs.mkdtempSync(path.join(os.tmpdir(), 'vlh-'));
    const G10 = [...'אבגדהוזחטי'].map(c => 'שלום ' + c), B10 = [...'אבגדהוזחטי'].map(c => 'ספרת ' + c), clips = { [T1]: first, [GOODMARK]: goodHeard || 'ʃalom' }; G10.forEach(t => clips[t] = goodHeard || '~ʃalom'); B10.forEach(t => clips[t] = badHeard || 'x'); const SAID = [T1, GOODMARK].map(t => ({ t, v: V0, r: 0.9 }));
    const allMarks = [...G10.map(t => ({ t, v: V0, r: 0.9, ok: true, at: 1 })), ...B10.map(t => ({ t, v: V0, r: 0.9, ok: false, at: 1 })), ...marks];
    const w = (f, o) => { f = path.join(H, f); fs.mkdirSync(path.dirname(f), { recursive: true }); fs.writeFileSync(f, typeof o === 'string' ? o : JSON.stringify(o)); };
    function fakeSite({ clips, marks, good, home, votes }) {
      const seen = { try: [], fix: [], publish: [], review: null, other: [] }, pending = {};
      process.on('exit', () => require('fs').writeFileSync(require('path').join(home, 'seen.json'), JSON.stringify(seen)));
      global.fetch = async (url, opts = {}) => {
        const u = new URL(url), t = u.searchParams.get('t'), body = opts.body && JSON.parse(opts.body);
        const J = (o, status = 200) => Response.json(o, { status });
        const A = (x, headers) => new Response(x, { headers: { 'content-type': 'audio/mpeg', ...headers } });
        if (u.pathname === '/api/tts') return opts.headers?.['x-cache-only'] && clips[t] ? A(clips[t]) : J({ ok: false }, 404);
        if (u.pathname === '/api/tts/candidate') return pending[t] ? A(pending[t], { 'x-voice-candidate': 'local-candidate' }) : J({}, 404);
        if (u.pathname === '/api/tts/publish') { seen.publish.push(body); clips[body.t] = pending[body.t]; delete pending[body.t]; return J({ ok: true }); }
        if (u.pathname === '/api/tts/try') { seen.try.push(t); return A(good); }
        if (u.pathname === '/api/tts/fix' && opts.method === 'POST') { seen.fix.push(body); pending[body.t] = good; return J({ ok: true, changed: 1, candidate: 'local-candidate' }); }
        if (u.pathname === '/api/tts/listen/data') return J({ votes, choose: [], marks });
        if (u.pathname === '/api/tts/fix') return J({});
        if (u.pathname === '/api/tts/review' && opts.method === 'POST') { seen.review = body.filter(x => !x.voiceHealth); return J({ ok: true }); }
        seen.other.push(u.pathname);
        return J({ ok: true });
      };
    }
    w('site.cjs', '(' + fakeSite.toString() + ')(' + JSON.stringify({ clips, marks: allMarks, good: trial, home: H, votes }) + ');');
    w('.cache/oren-pregen/said.json', SAID); w('.cache/oren-pregen/said.kind', 'real');
    w('.cache/oren-pregen-nikud/pairs.json', { key: 'k', pairs: [{ t: T1, v: V0, r: 0.9, n: N1 }, { t: GOODMARK, v: V0, r: 0.9, n: 'שָׁלוֹם' }, ...G10.map(t => ({ t, v: V0, r: 0.9, n: 'שָׁלוֹם ' + t.slice(-1) })), ...B10.map(t => ({ t, v: V0, r: 0.9, n: 'סִפְרַת ' + t.slice(-1) }))] });
    w('py/phonikud/__init__.py', 'M = ' + JSON.stringify({ ...IPA, 'שָׁלוֹם': 'ʃalˈom' }) + '\ndef phonemize(t, **k): return M[t]\n');
    /* the second listen gets the clip through decode_audio and numpy (fakes); a clip that starts with ~ is misheard the first time only */
    w('py/numpy.py', 'class A:\n    def __init__(s, d=None): s.d = d\n    def astype(s, k): return s.d\ndef arange(*a): return None\ndef interp(x, xp, fp): return A(fp)\n');
    w('py/faster_whisper/audio.py', 'def decode_audio(f): return f.read().decode()\n');
    w('py/faster_whisper/__init__.py', 'class S:\n    def __init__(s, t): s.text = t\nclass WhisperModel:\n    def __init__(s, *a, **k): pass\n    def transcribe(s, f, **k):\n        if isinstance(f, str): return [S(f.lstrip("~"))], None\n        t = f.read().decode(); return [S("Sulum" if t[0] == "~" else t)], None\n');
    if (state) w('.cache/oren-voicecheck/state.json', state);
    const env = { ...process.env, HOME: H, USERPROFILE: H, PYTHONPATH: path.join(H, 'py'), SITE: 'https://voicecheck.invalid', VOICE_PY: 'python3' };
    for (const k of ['HTTPS_PROXY', 'https_proxy', 'HTTP_PROXY', 'http_proxy', 'CLOUDFLARE_API_TOKEN', 'GITHUB_STEP_SUMMARY', 'GITHUB_OUTPUT']) delete env[k];
    if (args.includes('--measure')) { env.GITHUB_OUTPUT = path.join(H, 'gh-out'); w('gh-out', ''); if (badHeard === null) w('py/faster_whisper/__init__.py', 'raise OSError("secret")\n'); }
    const output = path.join(H, 'output.log'), fd = fs.openSync(output, 'w');
    const c = cp.spawn(process.execPath, ['--require', path.join(H, 'site.cjs'), path.join(L.ROOT, 'cf', 'tools', 'voicecheck.js'), ...args], { env, stdio: ['ignore', fd, fd] });
    fs.closeSync(fd);
    const code = await new Promise(r => c.on('close', r));
    const out = fs.readFileSync(output, 'utf8'), seen = JSON.parse(fs.readFileSync(path.join(H, 'seen.json'), 'utf8')); let priv = null, st = null; try { st = fs.readFileSync(path.join(H, '.cache/oren-voicecheck/state.json'), 'utf8'); } catch (e) {} try { priv = JSON.parse(fs.readFileSync(path.join('~/.oren/'.replace('~', H), 'voicecheck-local.json'), 'utf8')); } catch (e) {}
    let step = ''; try { step = fs.readFileSync(path.join(H, 'gh-out'), 'utf8').trim(); } catch (e) {}
    fs.rmSync(H, { recursive: true, force: true }); return { out, code, seen, priv, step, st }; };
  const [run1, run2, run3, run4, run5] = await Promise.all([cli('sifʁut', ['--local']), cli('sifʁat', ['--local']), cli('sifʁut', ['--local', '--measure']), cli('sifʁat', ['--local', '--measure']), cli(null, ['--local', '--measure'])]);
  ok('--measure in CI: a pass opens the next steps, a finished fail does not but is no error, a crash is one', run3.step === 'pass=1' && run4.code === 0 && run4.step === '' && /measure: FAIL/.test(run4.out) && run5.code !== 0 && run5.step === '' && !/secret/.test(run5.out), JSON.stringify([run4.code, run4.step, run5.code, run5.out]));
  ok('--local: the measurement passes, the wrong clip is made again in another form and stored', run1.code === 0 && /measure: PASS \(bad caught: pass, false alarms: pass;/.test(run1.out) && run1.seen.try[0] === 'ספרת הָאֲחָדוֹת' && run1.seen.fix.length === 1 && run1.seen.publish.some(x => x.t === T1 && x.candidate === 'local-candidate') && run1.seen.fix[0].v === V0 && run1.seen.fix[0].r === 0.9 && run1.seen.fix[0].only['האחדות'] === 'הָאֲחָדוֹת', run1.out + JSON.stringify(run1.seen));
  ok('--local: the open review page says pass or fail only, no counts', [run1, run2].every(r => r.seen.review && !/\d/.test(r.seen.review[0].n)) && /עבר/.test(run1.seen.review[0].n) && /לא עבר/.test(run2.seen.review[0].n) && run1.seen.review[0].st === 'ok', JSON.stringify(run1.seen.review));
  ok('--local: a measurement that fails changes no clip and lists none, only the verdict is shown', run2.code === 1 && /measure: FAIL \(bad caught: fail, false alarms: pass;/.test(run2.out) && !run2.seen.try.length && !run2.seen.fix.length && run2.seen.review && run2.seen.review.length === 1 && run2.seen.review[0].st === 'bad', run2.out + JSON.stringify(run2.seen));
  ok('--measure: numbers in the private file, nothing written to the site', run3.code === 0 && run3.priv && run3.priv.bad === 10 && run3.priv.caught === 10 && run3.priv.good === 10 && run3.priv.alarms === 0 && !run3.seen.fix.length && !run3.seen.review, run3.out + JSON.stringify(run3.priv));
  const run6 = await cli('sifʁat', ['--local', '--measure'], run4.st);
  ok('--measure: same checker and same marks = nothing is heard again', run6.code === 0 && /measure: FAIL \(an earlier run/.test(run6.out) && !run6.priv && run6.step === '', run6.out);
  /* #6016 every good mark has one sound misheard and every bad one two: the tuned limit is 1.5, and the run that acts uses it */
  const run7 = await cli('sufʁut', ['--local'], undefined, 'ʃalum');
  ok('--local: acts with the limit tuned on the marks; the numbers of both parts are in the private file only', run7.code === 0 && /measure: PASS/.test(run7.out) && run7.priv.limit === 1.5 && run7.priv.tune.bad > 0 && run7.priv.held.bad > 0 && run7.seen.try.every(t => t !== GOODMARK) && run7.seen.fix.length === 1 && !/limit|1\.5|tune|held/.test(run7.out + JSON.stringify(run7.seen.review)), run7.out + JSON.stringify([run7.seen, run7.priv]));
  const passState = JSON.parse(run3.st);
  const oldBad = t => ({ t, v: V0, r: 0.9, st: 'bad', note: 'earlier local failure', pend: [] });
  for (const t of [T1, GOODMARK]) passState.items[V0 + '|0.90|' + t] = oldBad(t);
  const rerun = await cli('sifʁut', ['--local', '--again'], JSON.stringify(passState), undefined,
    [{ t: GOODMARK, v: V0, r: 0.9, ok: false, w: [GOODMARK], at: 2 }], GOOD);
  ok('--again: a passing clip leaves the review bad list, while the parent-flagged clip stays', rerun.code === 0 &&
    !rerun.seen.review.some(x => x.t === T1 && x.st === 'bad') &&
    rerun.seen.review.some(x => x.t === GOODMARK && x.st === 'bad'), JSON.stringify(rerun.seen.review));
  const voteNote = 'האחדות: אף גרסה לא נשמעה נכון — צריך לבדוק';
  const wrongRun = { trial: BAD };
  const listed = await cli('sifʁut', ['--local'], run3.st, undefined, [], BAD, wrongRun);
  const votes = { 'האחדות': { v: '', at: 2 } };
  const voted = await cli('sifʁut', ['--pages'], listed.st, undefined, [], BAD, { votes });
  const stillWrong = await cli('sifʁut', ['--local', '--again'], voted.st, undefined, [], BAD, { ...wrongRun, votes });
  const nowRight = await cli('sifʁut', ['--local', '--again'], stillWrong.st, undefined, [], GOOD, { votes });
  const keepsVote = run => run.code === 0 && run.seen.review.some(x => x.t === T1 && x.st === 'bad' && x.note.startsWith(voteNote));
  ok('--again: the applied none-is-right vote survives a wrong hearing followed by a passing hearing',
    voted.code === 0 && keepsVote(voted) && keepsVote(stillWrong) && keepsVote(nowRight) &&
    JSON.parse(nowRight.st).local[V0 + '|0.90|' + T1].st === 'ok', JSON.stringify([voted.seen.review, stillWrong.seen.review, nowRight.seen.review]));
  ok('cached measurement contains only the verdict, limit and cache keys', [run3, run4, run7].every(r =>
    Object.keys(JSON.parse(r.st).measure).sort().join(',') === 'by,few,limit,pass,sig'));
  ok('output: counts and short ids only, no Hebrew and no sounds', [run1, run2, run3, run4, run5, run7].every(r => r.out && !/[\u0590-\u05FF]|ʃ|ʁ|sif/.test(r.out)), run1.out + run2.out + run3.out);
  for (const x of res) console.log(x);
  const f = res.filter(x => x.startsWith('FAIL')).length; console.log(`RESULT voicelocal ${res.length - f} ${f}`); process.exit(f ? 1 : 0);
})().catch(e => { console.log('FAIL crashed ' + e.stack); console.log('RESULT voicelocal 0 1'); process.exit(1); });
