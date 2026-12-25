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
  ok('ten alone, and ten inside eleven, are read differently', forms('עשר ועוד אחד עשר', 'x') === 'עֶשֶׂר וְעוֹד אֶחָד עָשָׂר', forms('עשר ועוד אחד עשר', 'x'));
  ok('every number 0-1000 and every plural command has a reading', !V.missingSay(WORDS).length, V.missingSay(WORDS).join(' '));
  ok('a word with no nikud and no entry has no reading (never guessed)', say('גלגל', 'גלגל')[0].n === null);

  /* 2. heard against target */
  const T = V.targets([{ w: 'ספרת', n: ['a'] }, { w: 'האחדות', n: ['b'] }], [['sifʁˈat'], ['haʔaχadˈot']]);
  const j = h => V.judge(T, h);
  ok('the right reading passes', j('sifʁˈat haʔaχadˈot').ok); ok('no space, no stress, no glottal stop: still right', j('sifʁataaχadot').ok, JSON.stringify(j('sifʁataaχadot')));
  ok('a wrong vowel (אַחְדוּת) fails and names the word', (r => !r.ok && r.wrong.join() === '1')(j('sifʁat haʔaχdut')), JSON.stringify(j('sifʁat haʔaχdut')));
  ok('a missing word fails', (r => !r.ok && r.missing.join() === '1')(j('sifʁat')), JSON.stringify(j('sifʁat')));
  ok('an extra word fails', (r => !r.ok && r.extra === 1 && !r.wrong.length)(j('sifʁat ʃaloʃ haʔaχadot')), JSON.stringify(j('sifʁat ʃaloʃ haʔaχadot')));
  ok('silence fails', !j('').ok);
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
  ok('8 of 10 caught is a fail', !V.measure([...many(8, row(false, false)), ...many(2, row(false, true)), ...many(10, row(true, true))]).pass);
  ok('2 of 10 false alarms is a fail', !V.measure([...many(10, row(false, false)), ...many(8, row(true, true)), ...many(2, row(true, false))]).pass);
  ok('no marks is never a pass', !V.measure([]).pass && !V.measure(many(5, row(false, false))).pass);

  /* 4. one clip: heard, made again in another input form, or listed for a person. The clip is fake: its bytes are the sounds it says */
  const IPA = { 'סִפְרַת': 'sifʁˈat', 'הָאֲחָדוֹת': 'haʔaχadˈot' }, BAD = 'sifʁat haʔaχdut', GOOD = 'sifʁat haʔaχadot';
  const world = (first, tries) => { const w = { live: first, tried: [], stored: [] };
    w.io = { target: async L => L.map(n => IPA[n] || ''), hear: async b => String(b), clip: async () => w.live && Buffer.from(w.live),
      make: async t => { w.tried.push(t); return Buffer.from(tries(t)); }, store: async (t, only) => { w.stored.push(only); w.live = tries(t); return true; } }; return w; };
  const T1 = 'ספרת האחדות', N1 = 'סִפְרַת הָאֲחָדוֹת', run = w => V.checkClip(T1, N1, WORDS, w.io);
  { const w = world(GOOD, () => GOOD), r = await run(w); ok('a good clip passes and nothing is made', r.st === 'ok' && !w.tried.length && !w.stored.length, JSON.stringify(r)); }
  { const w = world(BAD, () => GOOD), r = await run(w); ok('a failed clip is made again with nikud on the wrong word only, and stored when it is right', r.st === 'fix' && w.tried[0] === 'ספרת הָאֲחָדוֹת' && w.stored.length === 1 && w.stored[0]['האחדות'] === 'הָאֲחָדוֹת', JSON.stringify([r, w.tried, w.stored])); }
  { const w = world(BAD, t => /[\u05B0-\u05BC]/.test(t) ? BAD : GOOD), r = await run(w); ok('nikud did not help: the next form is a respelling', r.st === 'fix' && w.tried.length === 2 && !/[\u05B0-\u05BC]/.test(w.tried[1]) && w.tried[1] !== T1, JSON.stringify(w.tried)); }
  { const w = world(BAD, () => BAD), r = await run(w); ok('still wrong in every form: listed with its word, the live clip is not touched', r.st === 'bad' && r.words.join() === 'האחדות' && w.tried.length >= 2 && w.tried.length <= 3 && !w.stored.length, JSON.stringify([r, w.tried])); }
  { const w = world(BAD, () => GOOD); w.io.store = async () => true; const r = await run(w); ok('the stored clip is heard again: still wrong = listed, not called fixed', r.st === 'bad', JSON.stringify(r)); }
  { const w = world(BAD, () => GOOD); w.io.make = null; const r = await run(w); ok('no budget to make a clip: it waits, it is not listed as beyond repair', r.st === 'wait', JSON.stringify(r)); }
  { const w = world('', () => GOOD), r = await run(w); ok('a clip that was not made yet is not judged', r.st === 'none'); }

  /* 5. the author's nikud of a sent text: the pair, or the same sentence with other numbers */
  const src = V.nikudOf([{ t: 'יש 3 כדורים', v: 'he-x', r: 0.9, n: 'יֵשׁ 3 כַּדּוּרִים' }, { t: 'שלום', v: 'he-x', r: 0.9, n: '\u2062שָׁלוֹם\u2062' }]);
  ok('nikud of a sent text: exact, without the pair marks', src('שלום') === 'שָׁלוֹם', src('שלום'));
  ok('nikud of a sent text: the same sentence with another number', src('יש 5 כדורים') === 'יֵשׁ 5 כַּדּוּרִים', src('יש 5 כדורים'));
  ok('nikud of a sent text: unknown = empty', src('אין') === '');

  /* 6. the marks: the newest one of a clip counts; a clip made again after its mark is no evidence */
  const M = V.marked([{ t: 'א', v: 'he-x', r: 0.9, ok: false, at: 1 }, { t: 'א', v: 'he-x', r: 0.9, ok: true, at: 2 }, { t: 'ב', v: 'he-x', r: 0.9, ok: false, at: 3 }, { t: 'cat', v: 'en-x', r: 0.85, ok: true, at: 4 }], x => x.t === 'ב');
  ok('marks: newest per clip, Hebrew only, remade clips left out', M.length === 1 && M[0].t === 'א' && M[0].good === true, JSON.stringify(M));

  /* 7. the python side: one JSON line in, one out; its errors carry no text */
  const D = fs.mkdtempSync(path.join(os.tmpdir(), 'vl-')); fs.mkdirSync(path.join(D, 'phonikud'));
  fs.writeFileSync(path.join(D, 'phonikud', '__init__.py'), 'def phonemize(t, **k):\n    if t == "boom": raise ValueError("secret " + t)\n    return "<" + t + ">"\n');
  const ear = V.ear({ python: 'python3', env: { ...process.env, PYTHONPATH: D } });
  ok('voicelocal.py: the sounds of each reading, in order', (await ear.target(['אָ', 'בָּ'])).join() === '<אָ>,<בָּ>');
  const err = await ear.target(['boom']).then(() => '', e => e.message); ok('voicelocal.py: an error says its type only', /ValueError/.test(err) && !/secret|boom/.test(err), err);
  ok('voicelocal.py: goes on after an error', (await ear.target(['ג'])).join() === '<ג>'); ear.close(); fs.rmSync(D, { recursive: true, force: true });
  for (const x of res) console.log(x);
  const f = res.filter(x => x.startsWith('FAIL')).length; console.log(`RESULT voicelocal ${res.length - f} ${f}`); process.exit(f ? 1 : 0);
})().catch(e => { console.log('FAIL crashed ' + e.stack); console.log('RESULT voicelocal 0 1'); process.exit(1); });
