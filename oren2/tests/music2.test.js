// Music 2 pack (music2.js): exact pitch, staff positions, engraving, and every activity played through.
// Usage: node tests/music2.test.js [desktop|phone]     SHOTS=<dir> saves screenshots there.
// Before integration the pack files are injected into the built page; after integration they are already in it.
const { chromium } = require('playwright');
const fs = require('fs'), path = require('path');
const L = require('./lib.js');
const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
const E = require('../music2.js');
const SHOTS = process.env.SHOTS && process.env.SHOTS !== '1' ? process.env.SHOTS : null;

// ---- pure checks (node) ----
const near = (a, b) => Math.abs(a - b) < 1e-6;
ok('A4 = 440 Hz', near(E.freq(69), 440));
ok('middle C = 261.6256 Hz', Math.abs(E.freq(60) - 261.6255653) < 1e-6);
ok('equal temperament: every semitone ×2^(1/12), octave ×2', [...Array(36).keys()].every(k => near(E.freq(48 + k + 1) / E.freq(48 + k), Math.pow(2, 1 / 12))) && near(E.freq(72) / E.freq(60), 2));
ok('steps -> MIDI (C4 D4 E4 F4 G4 A4 B4 C5, C3)', JSON.stringify([0, 1, 2, 3, 4, 5, 6, 7, -7].map(E.midiOf)) === '[60,62,64,65,67,69,71,72,48]');
ok('solfège names', [0, 1, 2, 3, 4, 5, 6, 7, -4].map(E.nameOf).join(' ') === 'דּוֹ רֶה מִי פָה סוֹל לָה סִי דּוֹ פָה');
// treble: lines E4 G4 B4 D5 F5 = y 88 76 64 52 40; middle C on the first ledger line below (y 100)
ok('treble lines E G B D F', [2, 4, 6, 8, 10].map(i => E.yOf(i)).join() === '88,76,64,52,40');
ok('treble spaces F A C E', [3, 5, 7, 9].map(i => E.yOf(i)).join() === '82,70,58,46');
ok('middle C: one ledger line below', E.yOf(0) === 100 && JSON.stringify(E.ledgers(0)) === '[0]' && E.ledgers(1).length === 0 && E.ledgers(2).length === 0);
ok('A5 one ledger above, C6 two', JSON.stringify(E.ledgers(12)) === '[12]' && JSON.stringify(E.ledgers(14)) === '[12,14]');
ok('bass lines G2 B2 D3 F3 A3; middle C one ledger above', [-10, -8, -6, -4, -2].map(i => E.yOf(i, 'bass')).join() === '88,76,64,52,40' && E.yOf(0, 'bass') === 28 && JSON.stringify(E.ledgers(0, 'bass')) === '[0]');
ok('stems: up below the middle line, down on/above it', E.stemUp(5) && !E.stemUp(6) && !E.stemUp(7) && E.stemUp(0) && E.stemUp(-7, 'bass') && !E.stemUp(-6, 'bass'));
// engraving in the SVG: head y, stem side
const svg = E.staffSVG([{ i: 0, d: 'q' }, { i: 7, d: 'h' }, { i: 4, d: 'w' }]);
const heads = [...svg.matchAll(/<ellipse cx="([\d.]+)" cy="([\d.]+)"/g)].map(m => [+m[1], +m[2]]);
const stems = [...svg.matchAll(/<line x1="([\d.]+)" x2="[\d.]+" y1="([\d.]+)" y2="([\d.]+)" stroke="#23303b" stroke-width="2.3"/g)].map(m => [+m[1], +m[2], +m[3]]);
ok('SVG: heads on C4 / C5 / G4', heads[0][1] === 100 && heads[1][1] === 58 && heads[2][1] === 76, JSON.stringify(heads));
ok('SVG: C4 stem up on the right, C5 stem down on the left, whole note no stem', stems.length === 2 && stems[0][0] > heads[0][0] && stems[0][2] < stems[0][1] && stems[1][0] < heads[1][0] && stems[1][2] > stems[1][1], JSON.stringify(stems));
ok('SVG: half and whole notes are hollow', (svg.match(/class="hole"/g) || []).length === 2);
ok('melodies: every bar has 4 beats', E.parseMel && ['2q 1q 0h | 2q 1q 0h', '0q 0q 4q 4q | 5q 5q 4h | 3q 3q 2q 2q | 1q 1q 0h'].every(s => E.barBeats(E.parseMel(s)).every(b => b === 4)));
// ---- #615 play-first games: pure right/wrong logic ----
const seq = a => { let k = 0; return () => a[k++ % a.length]; };
ok('#615 high/low pair: two different sounds, "high" exactly when the 2nd is higher, the gap shrinks by level', E.hlPair && [1, 2, 3].every(lv => [0, .3, .5, .7, .99].every(r => { const q = E.hlPair(lv, seq([r, r, 1 - r])); const g = Math.abs(q.b - q.a); const [lo, hi] = E.HLGAP[lv - 1]; return q.a !== q.b && q.hi === (q.b > q.a) && g >= lo && g <= hi; })) && E.HLGAP[0][0] > E.HLGAP[2][1]);
ok('#615 high/low pair: both sounds stay in a comfortable range', E.hlPair && [...Array(200)].every(() => { const q = E.hlPair(1 + Math.floor(Math.random() * 3)); return [q.a, q.b].every(m => m >= 48 && m <= 84); }));
ok('#615 copy the rhythm: 2-4 claps, growing slowly by level', E.COPY && E.COPY.length >= 3 && E.COPY[0].every(p => p.length >= 2 && p.length <= 3) && E.COPY[E.COPY.length - 1].some(p => p.length === 4) && E.COPY.flat().every(p => p.length >= 2 && p.length <= 4 && p[0] === 0));
{ const on = [0, 600, 900, 1500], tol = 280; const sh = (a, d) => a.map(t => t + d);
  ok('#615 rhythm copy: the same taps (any start time) are right', E.copyJudge && E.copyJudge(on, sh(on, 5000), tol));
  ok('#615 rhythm copy: within the tolerance is right', E.copyJudge && E.copyJudge(on, [5000, 5700, 5850, 6620], tol));
  ok('#615 rhythm copy: a tap too late is wrong', E.copyJudge && !E.copyJudge(on, [5000, 5600, 5900, 6900], tol));
  ok('#615 rhythm copy: too few or too many taps are wrong', E.copyJudge && !E.copyJudge(on, [5000, 5600, 5900], tol) && !E.copyJudge(on, [5000, 5600, 5900, 6500, 6800], tol));
  ok('#615 rhythm copy: even taps for an uneven rhythm are wrong', E.copyJudge && !E.copyJudge([0, 300, 1200], [0, 600, 1200], tol)); }
// #2391 two-beat listen-and-repeat: early / late feedback, and nothing is recorded (no microphone, no audio stored)
{ const on2 = E.COPY[0][0].map(o => o * 600), tol = 280;
  ok('#2391 two-beat pattern at level 1', on2.length === 2);
  ok('#2391 feel: right = ok, too soon = early, too slow = late, wrong count = count', E.copyFeel && E.copyFeel(on2, [0, 600], tol) === 'ok' && E.copyFeel(on2, [0, 150], tol) === 'early' && E.copyFeel(on2, [0, 1500], tol) === 'late' && E.copyFeel(on2, [0], tol) === 'count' && E.copyFeel(on2, [0, 600, 1200], tol) === 'count');
  const src = fs.readFileSync(path.join(__dirname, '..', 'music2.js'), 'utf8');
  ok('#2391 no audio is stored: the music pack never touches the microphone, a recorder or sound storage', !/getUserMedia|MediaRecorder|AudioWorklet|createMediaStreamSource|captureStream|createScriptProcessor/.test(src)); }
ok('#615 color memory: right so far = more, all = ok, a wrong key = bad', E.memCheck && E.memCheck([0, 2, 1], [0]) === 'more' && E.memCheck([0, 2, 1], [0, 2]) === 'more' && E.memCheck([0, 2, 1], [0, 2, 1]) === 'ok' && E.memCheck([0, 2, 1], [0, 1]) === 'bad' && E.memCheck([0, 2, 1], [1]) === 'bad');
ok('#615 color memory: the melody grows by one each time', E.memSeqs && (() => { const s = E.memSeqs(1, seq([.1, .6, .3, .9, .2, .5, .8])); return s.length >= 3 && s.length <= 5 && s.every((x, k) => k === 0 || (x.length === s[k - 1].length + 1 && x.slice(0, -1).join() === s[k - 1].join())) && s.flat().every(k => k >= 0 && k < E.MEMKEYS.length); })());
ok('#615 every note keeps its own color (the same in every octave), 7 different colors', E.colOf && E.colOf(0) === E.colOf(7) && E.colOf(2) === E.colOf(-5) && new Set([0, 1, 2, 3, 4, 5, 6].map(E.colOf)).size === 7);
ok('#615 my song: played back in order, starting at once, pauses kept but never too long or too short', E.songPlan && (() => { const pl = E.songPlan([{ m: 60, t: 1000 }, { m: 64, t: 1400 }, { m: 67, t: 5000 }, { m: 62, t: 5010 }]); return pl.map(x => x.m).join() === '60,64,67,62' && pl[0].at === 0 && Math.abs(pl[1].at - .4) < 1e-9 && pl[2].at - pl[1].at <= .9 + 1e-9 && pl[3].at - pl[2].at >= .25 - 1e-9; })());

// ---- #3196 wow quest D3: build an instrument that plays the rhythm he made (synthetic fixture only) ----
{ const fix = [{ m: 60, t: 1000 }, { m: 64, t: 1400 }, { m: 67, t: 1700 }, { m: 62, t: 2600 }];
  const r = E.rhythmOf && E.rhythmOf(fix);
  ok('#3196 my rhythm = the start times (seconds) of the notes he played, first at 0, in order', r && JSON.stringify(r) === '[0,0.4,0.7,1.6]', JSON.stringify(r));
  ok('#3196 my rhythm keeps at most 16 beats', E.rhythmOf && E.rhythmOf(Array.from({ length: 30 }, (_, k) => ({ m: 60, t: k * 500 }))).length === 16);
  ok('#3196 the instrument has a few parts, each with a few pictured choices', E.INSTR && E.INSTR.parts.length >= 2 && E.INSTR.parts.every(p => p.opts.length >= 2 && p.opts.every(o => o.pic && o.name)));
  const built = E.INSTR && E.INSTR.parts.map(p => p.opts[0].id), built2 = E.INSTR && E.INSTR.parts.map(p => p.opts[p.opts.length - 1].id);
  const plan = E.instrPlan && E.instrPlan(fix.length ? r : [], built);
  ok('#3196 a fixture rhythm plays in the right order on the built instrument (times = the rhythm, ascending, one hit each)', plan && plan.length === 4 && plan.map(x => x.at).join() === r.join() && plan.every((x, k) => !k || x.at > plan[k - 1].at), JSON.stringify(plan));
  const v1 = E.instrVoice && E.instrVoice(built), v2 = E.instrVoice && E.instrVoice(built2);
  ok('#3196 every hit uses the built instrument\'s voice, and different parts sound different', plan && plan.every(x => JSON.stringify(x.voice) === JSON.stringify(v1)) && JSON.stringify(v1) !== JSON.stringify(v2));
  ok('#3196 no rhythm saved yet: a plain default rhythm plays instead', E.instrPlan && E.instrPlan([], built).length >= 3 && E.instrPlan(null, built).length >= 3);
  ok('#3196 a damaged saved rhythm is ignored (not numbers, not ascending, too long)', E.cleanRhythm && E.cleanRhythm(['a', 1]) === null && E.cleanRhythm([0, 2, 1]) === null && E.cleanRhythm(Array.from({ length: 40 }, (_, k) => k)) === null && JSON.stringify(E.cleanRhythm([0, .5, 1])) === '[0,0.5,1]'); }

(async () => {
  const b = await chromium.launch(); const ctx = await b.newContext(L.VIEWPORT);
  await ctx.addInitScript(() => { try { localStorage.clear(); } catch (e) {} window.__fast = true; window.__noFamily = true; window.__micAsked = 0; try { const md = navigator.mediaDevices; if (md) md.getUserMedia = () => { window.__micAsked++; return Promise.reject(new Error('no mic')); }; } catch (e) {} const MR = window.MediaRecorder; window.MediaRecorder = function () { window.__micAsked++; throw new Error('no recorder'); }; });
  const p = await ctx.newPage(); const errs = []; p.on('pageerror', e => errs.push(e.message));
  await p.goto(L.URL); await L.noCoach(p);
  if (!(await p.evaluate(() => !!(window.MUSIC2 && window.MUSIC2.register)))) {
    await p.addStyleTag({ content: fs.readFileSync(path.join(L.ROOT, 'music2.css'), 'utf8') });
    await p.addScriptTag({ content: fs.readFileSync(path.join(L.ROOT, 'music2.js'), 'utf8') });
  }
  await p.evaluate(() => { const O = window.OREN; O.save.story.intro = 1; O.save.snd = 2; window.MUSIC2.register(window.TAL.building); window.MUSIC2.register(window.TAL.building); });
  ok('registered once inside the music hall', await p.evaluate(() => { const m = window.TAL.BUILD.find(b => b.id === 'music'); return ['mus2-read', 'mus2-ear', 'mus2-rhythm', 'mus2-melody'].every(id => m.acts.filter(a => a.id === id).length === 1 && window.TAL.ACT[id].b === m); }));
  // #1506 the piano menu says its two choices once (the choiceSay list), not in the opening line as well
  { const ps = await p.evaluate(() => { window.TAL.MUSIC.pianoMenu(window.OREN.showMap); return window.OREN.sayNow; }); const nm = (ps.match(/נְגִינָה חָפְשִׁית/g) || []).length, so = (ps.match(/שִׁיר/g) || []).length;
    ok('piano menu: each choice is named once in the spoken line', nm === 1 && so === 1, ps); await p.evaluate(() => window.OREN.showMap()); }
  // record every pitch the game plays
  await p.evaluate(() => { window.__freqs = []; const O = window.OREN; const t = O.tone; O.tone = (f, ...a) => { window.__freqs.push(f); return t(f, ...a); }; O.audio(); });
  const ovOpen = () => p.evaluate(() => !document.querySelector('#ov').hidden);
  const shot = async name => { if (!SHOTS) return; fs.mkdirSync(SHOTS, { recursive: true }); await p.screenshot({ path: path.join(SHOTS, `music-${name}-${L.variant}.png`) }); };
  const noHScroll = () => p.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1);
  async function playThrough(key, id, solve) {
    for (let k = 0; k < 120 && !(await ovOpen()); k++) { await p.evaluate(solve); await L.sleep(90); }
    return ovOpen();
  }
  const solveAny = () => { const M = window.MUSIC2; if (M.cur && M.cur.solve) M.cur.solve(); };

  // ---- #615 play first: a fresh save sees only the no-theory games ----
  const PLAY = ['mus3-hl', 'mus3-copy', 'mus3-mem', 'mus3-song'], THEORY = ['mus2-read', 'mus2-ear', 'mus2-rhythm', 'mus2-melody', 'mus-rhythm'];
  await p.evaluate(() => window.TAL.openBuilding(window.TAL.BUILD.find(b => b.id === 'music'))); await L.sleep(200);
  const fresh = await p.evaluate(([PLAY, THEORY]) => { const T = window.TAL, m = T.BUILD.find(b => b.id === 'music'); const ids = [...document.querySelectorAll('#sTal .actc')].map(c => c.dataset.id || '');
    const txt = document.querySelector('#sTal').textContent; return { first: m.acts.slice(0, 4).map(a => a.id), open: m.acts.filter(a => !a.avail || a.avail()).map(a => a.id),
      names: PLAY.map(id => T.ACT[id] && T.ACT[id].name), shown: PLAY.every(id => txt.includes(T.ACT[id].name)), pool: T.dailyPool().filter(id => T.ACT[id].b === m), theoryShown: THEORY.some(id => T.ACT[id] && txt.includes(T.ACT[id].name)) }; }, [PLAY, THEORY]);
  ok('#615 the music hall opens with the 4 play games first', JSON.stringify(fresh.first) === JSON.stringify(PLAY) && fresh.shown, JSON.stringify(fresh));
  ok('#615 play game names: Hebrew with nikud', fresh.names.every(n => /[\u0591-\u05C7]/.test(n || '')), JSON.stringify(fresh.names));
  ok('#615 fresh save: no theory activity is open in the hall', !THEORY.some(id => fresh.open.includes(id)) && !fresh.theoryShown, JSON.stringify(fresh.open));
  ok('#615 fresh save: the daily path picks only play games for music', fresh.pool.length > 0 && fresh.pool.every(id => !THEORY.includes(id)) && PLAY.filter(id => id !== 'mus3-song').every(id => fresh.pool.includes(id)), JSON.stringify(fresh.pool));
  await shot('hall-play');
  // high or low: two sounds, bird or bear, the answer matches the pitches played
  await p.evaluate(() => { window.__freqs = []; window.TAL.ACT['mus3-hl'].run(() => {}); }); await L.sleep(250);
  const hl1 = await p.evaluate(() => { const q = window.__quiz, c = q.wrap.querySelector('.chs'); const cur = window.MUSIC2.cur; return { n: c.children.length, t: c.textContent, ans: q.ans, a: cur.q.a, b: cur.q.b, said: window.OREN.sayNow, freqs: window.__freqs.length, prog: document.querySelectorAll('#hud .progress > *').length, big: Math.min(...[...c.children].map(x => x.getBoundingClientRect().height)) }; });
  ok('#615 high/low: two big targets, bird (high) and bear (low)', hl1.n === 2 && hl1.t.includes('🐦') && hl1.t.includes('🐻') && hl1.big >= 90, JSON.stringify(hl1));
  ok('#615 high/low: the bird is right exactly when the 2nd sound is higher', (hl1.b > hl1.a) === (hl1.ans === 0), JSON.stringify(hl1));
  ok('#615 high/low: plays the two sounds by itself, one spoken instruction', hl1.freqs >= 2 && (hl1.said || '').includes('הַצְּלִיל הַשֵּׁנִי גָּבוֹהַּ כְּמוֹ צִפּוֹר, אוֹ נָמוּךְ כְּמוֹ דֹּב?'), JSON.stringify(hl1));
  ok('#615 high/low: a short round (3-5 tasks)', hl1.prog >= 3 && hl1.prog <= 5, String(hl1.prog));
  await shot('play-hl');
  const playRight = () => { const q = window.__quiz; if (!q || !q.wrap.isConnected) return; const M = window.MUSIC2; if (M.cur && M.cur.solve && !M.cur.q) { M.cur.solve(); return; } const c = q.wrap.querySelector('.chs'); if (c && q.ans != null && c.children[q.ans]) c.children[q.ans].click(); };
  ok('#615 high/low round plays through', await playThrough('hl', 'mus3-hl', playRight));
  const g1 = await p.evaluate(() => ({ good: window.MUSIC2.ST().good, s: (window.TAL.S().tl['mus3-hl'] || {}).s | 0, open: window.TAL.ACT['mus2-read'].avail() }));
  ok('#615 a good play round counts; theory still locked after one', g1.good === 1 && g1.s >= 2 && !g1.open, JSON.stringify(g1));
  // a weak round (all wrong) does not count
  await p.evaluate(() => { document.querySelector('#ov').hidden = true; window.TAL.ACT['mus3-hl'].run(() => {}); }); await L.sleep(200);
  await playThrough('hl', 'mus3-hl', () => { const q = window.__quiz; if (!q || !q.wrap.isConnected) return; const c = q.wrap.querySelector('.chs'); const b = c && [...c.children].find((x, k) => k !== q.ans && !x.disabled); if (b) b.click(); });
  ok('#615 a weak round (1 star) does not count toward the unlock', await p.evaluate(() => window.MUSIC2.ST().good === 1));
  // #1734 automatic help: at most once per question, never on a correct answer, never after one wrong tap of a 2-option question
  await p.evaluate(() => { document.querySelector('#ov').hidden = true; window.__autoHelp = []; const O = window.OREN, t = O.track; O.track = function (k, d) { if (k === 'help' && d && d.auto) window.__autoHelp.push(d.n); return t && t.apply(this, arguments); }; window.TAL.ACT['mus3-hl'].run(() => {}); }); await L.sleep(250);
  const ah = async wrong => { const r = await p.evaluate(wr => { const q = window.__quiz, c = q.wrap.querySelector('.chs'), i0 = q.i; const b = [...c.children][wr ? 1 - q.ans : q.ans]; window.__autoHelp.length = 0; b.click(); return { i0, n: window.__autoHelp.length }; }, wrong); await L.sleep(100); return r; };
  const ahR = await ah(false); ok('#1734 a correct answer shows no automatic help', ahR.n === 0, JSON.stringify(ahR));
  await L.sleep(1500);
  const ahW = await ah(true); ok('#1734 4 quick wrong taps in high/low: at most one automatic help', ahW.n <= 1, JSON.stringify(ahW));
  const ahQ = await p.evaluate(async () => { let n = 0; const sleep = ms => new Promise(r => setTimeout(r, ms)); for (let k = 0; k < 3; k++) { await sleep(1700); const q = window.__quiz; if (!q || !q.wrap.isConnected) break; const c = q.wrap.querySelector('.chs'); if (!c) break; const b = [...c.children].find((x, j) => j !== q.ans && !x.disabled); if (b) b.click(); n++; } return { taps: n + 1, auto: window.__autoHelp.length }; });
  ok('#1734 wrong taps across questions: automatic help stays at most once in total', ahQ.auto <= 1, JSON.stringify(ahQ));

  // copy the rhythm: the friend claps, the kid taps the big drum back
  await p.evaluate(() => { document.querySelector('#ov').hidden = true; window.TAL.ACT['mus3-copy'].run(() => {}); }); await L.sleep(150);
  const cp = await p.evaluate(() => { const d = document.querySelector('#sTal .m2drum'); const r = d.getBoundingClientRect(); return { drum: !!d, w: r.width, said: window.OREN.sayNow, n: window.MUSIC2.cur.on.length }; });
  ok('#615 copy the rhythm: a big drum, 2-3 claps at level 1, one instruction', cp.drum && cp.w >= 110 && cp.n >= 2 && cp.n <= 3 && !!cp.said, JSON.stringify(cp));
  await shot('play-copy');
  const cpBtn = await p.evaluate(() => { const b = document.querySelector('#sTal .tqc .hintbtn'); const svg = x => ((x.match(/<path d="[^"]*"/) || [''])[0]); const i = b ? svg(b.innerHTML) : null; return { redo: !!b && i === svg(window.OREN.ICON.redo), say: !!b && i === svg(window.OREN.ICON.say), n: document.querySelectorAll('#sTal .tqc .hintbtn').length }; });
  ok('#3054 copy the rhythm: the replay button is a redo button, so the card has one speaker (the read-aloud) only', cpBtn.redo && !cpBtn.say, JSON.stringify(cpBtn));
  const waitTap = () => p.waitForFunction(() => window.MUSIC2.cur && window.MUSIC2.cur.phase === 'tap', null, { timeout: 5000 });
  await waitTap();
  ok('#6116 copy rhythm ignores repeated Space during the tap phase', await p.evaluate(() => {
    const event = new KeyboardEvent('keydown', { code: 'Space', key: ' ', repeat: true, cancelable: true, bubbles: true });
    document.querySelector('#sTal .m2drum').dispatchEvent(event);
    return event.defaultPrevented && !document.querySelector('#sTal .m2dots .ok');
  }));
  // tapped right (relative timing, any start) -> excellent; taps sent with their own times through the drum's hook
  const cpOk = await p.evaluate(() => { const c = window.MUSIC2.cur; c.on.forEach(o => c.hit(10000 + o * c.beat)); return document.querySelector('#sTal .m2msg').textContent; });
  ok('#615 copy the rhythm: the same rhythm tapped back is "excellent"', cpOk.includes('מְעֻלֶּה'), cpOk);
  await L.sleep(250); await waitTap();
  const cpBad = await p.evaluate(() => { const c = window.MUSIC2.cur; c.on.forEach((o, k) => c.hit(10000 + o * c.beat + (k === c.on.length - 1 ? 3 * c.beat : 0))); return document.querySelector('#sTal .m2msg').textContent; });
  ok('#615 copy the rhythm: a clap far off the rhythm is "almost, again"', cpBad.includes('כִּמְעַט'), cpBad);
  ok('#2391 a clap too slow is told "a bit late", in Hebrew with nikud', cpBad.includes('מְאֻחָּר') && /[ְ-ׇ]/.test(cpBad), cpBad);
  /* fast mode shrinks the beat to 40 ms and the tolerance floor is 60 ms: "too soon" can only be told for a pattern whose last clap is 2+ beats in, so draw again until there is one */
  for (let g = 0; g < 30; g++) { await p.evaluate(() => { document.querySelector('#ov').hidden = true; window.TAL.ACT['mus3-copy'].run(() => {}); }); await L.sleep(150); await waitTap(); if (await p.evaluate(() => window.MUSIC2.cur.on[window.MUSIC2.cur.on.length - 1] >= 2)) break; }
  const cpEarly = await p.evaluate(() => { const c = window.MUSIC2.cur; c.on.forEach(() => c.hit(10000)); return document.querySelector('#sTal .m2msg').textContent; });
  ok('#2391 a clap too soon is told "a bit early"', cpEarly.includes('מֻקְדָּם'), cpEarly);
  // #3105 (#625 note): too few taps, then silence: after the 3-beat idle timeout the round is judged by itself (a miss, "almost, again", no early/late hint)
  await L.sleep(250); await p.evaluate(() => { document.querySelector('#ov').hidden = true; window.TAL.ACT['mus3-copy'].run(() => {}); }); await L.sleep(150); await waitTap();
  const cpIdle = await p.evaluate(() => { const c = window.MUSIC2.cur; c.hit(); return { n: c.on.length, phase: c.phase, msg: document.querySelector('#sTal .m2msg').textContent }; });
  /* the judged message stays only ~80 ms in fast mode (then the friend claps again), so catch it by polling the page, not by sleeping */
  const cpIdle2 = await p.evaluate(() => new Promise(res => { const t0 = Date.now(), m = document.querySelector('#sTal .m2msg'); (function f() { const c = window.MUSIC2.cur; if (c.phase !== 'tap' || Date.now() - t0 > 3000) res({ phase: c.phase, msg: m.textContent }); else requestAnimationFrame(f); })(); }));
  ok('#3105 copy the rhythm: too few taps are judged after the idle timeout (a miss, no early/late hint)', cpIdle.n >= 2 && cpIdle.phase === 'tap' && cpIdle2.phase !== 'tap' && cpIdle2.msg.includes('כִּמְעַט') && !cpIdle2.msg.includes('מֻקְדָּם') && !cpIdle2.msg.includes('מְאֻחָּר'), JSON.stringify({ cpIdle, cpIdle2 }));
  ok('#2391 nothing was recorded during the copy game: no microphone request, no recorder', await p.evaluate(() => !(window.__micAsked | 0)), '');
  ok('#615 copy the rhythm round plays through', await playThrough('cp', 'mus3-copy', () => { const c = window.MUSIC2.cur; if (c && c.solve) c.solve(); }));
  ok('#615 a 2nd good round', await p.evaluate(() => window.MUSIC2.ST().good === 2));

  // color memory: colored keys light up a growing melody, he repeats it
  await p.evaluate(() => { document.querySelector('#ov').hidden = true; window.TAL.ACT['mus3-mem'].run(() => {}); }); await L.sleep(150);
  const mm = await p.evaluate(() => { const pads = [...document.querySelectorAll('#sTal .m2pad')]; return { n: pads.length, cols: pads.map(x => getComputedStyle(x).backgroundColor), h: Math.min(...pads.map(x => x.getBoundingClientRect().height)), seq: window.MUSIC2.cur.seq.slice() }; });
  ok('#615 color memory: 4 big colored keys, each its own color', mm.n === 4 && new Set(mm.cols).size === 4 && mm.h >= 80, JSON.stringify(mm));
  await shot('play-mem');
  await p.waitForFunction(() => window.MUSIC2.cur && window.MUSIC2.cur.phase === 'tap', null, { timeout: 5000 });
  const mbad = await p.evaluate(() => { const c = window.MUSIC2.cur, pads = document.querySelectorAll('#sTal .m2pad'); const wrong = (c.seq[0] + 1) % pads.length; pads[wrong].click(); return { err: c.err, phase: c.phase }; });
  ok('#615 color memory: a wrong key -> shown again', mbad.err === 1 && mbad.phase === 'show', JSON.stringify(mbad));
  ok('#615 color memory round plays through (the melody grows)', await playThrough('mem', 'mus3-mem', () => { const c = window.MUSIC2.cur; if (!c || c.phase !== 'tap') return; document.querySelectorAll('#sTal .m2pad')[c.ans()].click(); }));
  const g3 = await p.evaluate(() => ({ good: window.MUSIC2.ST().good, sub: (document.querySelector('#ov .sub') || {}).textContent || '' }));
  ok('#615 3 good play rounds -> the result says new games are open', g3.good === 3 && /חֲדָשִׁים/.test(g3.sub), JSON.stringify(g3));

  // my song: free play on big colored keys, then hear it played back
  await p.evaluate(() => { document.querySelector('#ov').hidden = true; window.TAL.ACT['mus3-song'].run(() => {}); }); await L.sleep(150);
  const sg0 = await p.evaluate(() => ({ keys: document.querySelectorAll('#sTal .m2pad').length, btn: !!document.querySelector('#sTal .m2listen:not([hidden])') }));
  ok('#615 my song: big colored keys, the listen button waits for a few notes', sg0.keys >= 5 && !sg0.btn, JSON.stringify(sg0));
  await p.evaluate(() => { const ks = document.querySelectorAll('#sTal .m2pad'); [0, 2, 4, 2, 1].forEach(k => ks[k].click()); });
  await shot('play-song');
  const sg1 = await p.evaluate(async () => { window.__freqs = []; document.querySelector('#sTal .m2listen').click(); await new Promise(r => setTimeout(r, 400)); return { n: window.__freqs.length }; });
  ok('#615 my song: "listen" plays his song back', sg1.n >= 5, JSON.stringify(sg1));
  for (let k = 0; k < 40 && !(await ovOpen()); k++) await L.sleep(60);
  ok('#615 my song ends on the result card', await ovOpen());

  // #3196 build an instrument: it plays the rhythm of "my song" (5 notes just played) in the same order
  const mine = await p.evaluate(() => window.MUSIC2.ST().mine);
  ok('#3196 listening to my song saved its rhythm (5 beats, first at 0)', Array.isArray(mine) && mine.length === 5 && mine[0] === 0, JSON.stringify(mine));
  await p.evaluate(() => { document.querySelector('#ov').hidden = true; window.TAL.ACT['mus3-inst'].run(() => {}); }); await L.sleep(150);
  const in0 = await p.evaluate(() => ({ rows: document.querySelectorAll('#sTal .m2irow').length, btns: document.querySelectorAll('#sTal .m2irow button').length, go: !!document.querySelector('#sTal .m2listen') }));
  ok('#3196 the build screen: a few parts with big pictured choices and one play button', in0.rows >= 2 && in0.btns >= 4 && in0.go, JSON.stringify(in0));
  await p.evaluate(() => { document.querySelectorAll('#sTal .m2irow')[0].children[1].click(); });
  const in1 = await p.evaluate(async () => { document.querySelector('#sTal .m2listen').click(); await new Promise(r => setTimeout(r, 900)); const i = window.__instr; return { pick: i.pick, played: i.played, plan: i.plan.map(x => x.at), mine: window.MUSIC2.ST().mine, ov: !document.querySelector('#ov').hidden }; });
  ok('#3196 the built instrument plays his rhythm in the right order', JSON.stringify(in1.played) === JSON.stringify(in1.mine) && in1.pick[0] === 'metal', JSON.stringify(in1));
  ok('#3196 playback is the reward: no score card', !in1.ov);
  // #3196 fix: a merge with a copy whose mine is null (or a stale 0) keeps his rhythm; a copy that has it fills an empty one
  const mg = await p.evaluate(() => { const O = window.OREN, keep = JSON.stringify(window.MUSIC2.ST().mine); O.mergeIn({ t: Date.now() + 5000, m2: { mine: null } }); const a = JSON.stringify(window.MUSIC2.ST().mine);
    O.mergeIn({ t: Date.now() + 6000, m2: { mine: 0 } }); const b = JSON.stringify(window.MUSIC2.ST().mine); O.save.m2.mine = null; O.mergeIn({ t: Date.now() + 7000, m2: { mine: [0, .5, 1] } }); return { keep, a, b, c: JSON.stringify(window.MUSIC2.ST().mine) }; });
  ok('#3196 mergeIn: a copy with mine null or 0 does not wipe it; a copy with a rhythm fills an empty one', mg.a === mg.keep && mg.b === mg.keep && mg.c === '[0,0.5,1]', JSON.stringify(mg));

  // ---- theory is open now: later levels, with the same colors ----
  await p.evaluate(() => { document.querySelector('#ov').hidden = true; window.TAL.openBuilding(window.TAL.BUILD.find(b => b.id === 'music')); }); await L.sleep(200);
  const un = await p.evaluate(([PLAY, THEORY]) => { const T = window.TAL, m = T.BUILD.find(b => b.id === 'music'); const open = m.acts.filter(a => !a.avail || a.avail()).map(a => a.id);
    return { open, first: open.slice(0, 4), pool: T.dailyPool().filter(id => T.ACT[id].b === m) }; }, [PLAY, THEORY]);
  ok('#615 after 3 good rounds: theory opens, after the play games', ['mus2-read', 'mus2-ear', 'mus2-rhythm'].every(id => un.open.includes(id)) && JSON.stringify(un.first) === JSON.stringify(PLAY) && un.open.indexOf('mus2-read') > 3, JSON.stringify(un));
  ok('#615 after the unlock the daily path may pick theory too', un.pool.includes('mus2-read'), JSON.stringify(un.pool));
  await shot('hall-open');

  // hall shows the new activities (the parent's "all open": the hall itself opens new ones a few at a time)
  await p.evaluate(() => { window.TAL.S().set.all = 1; window.TAL.openBuilding(window.TAL.BUILD.find(b => b.id === 'music')); }); await L.sleep(200);
  ok('music hall shows reading, ear and rhythm; melody waits for reading', await p.evaluate(() => { const t = document.querySelector('#sTal').textContent; return t.includes('קְרִיאַת תָּוִים') && t.includes('שְׁמִיעָה') && t.includes('קוֹרְאִים קֶצֶב') && !t.includes('מְנַגְּנִים מֵהַתָּוִים'); }));
  ok('older note-name / length / ear quizzes leave the hall (still in ACT)', await p.evaluate(() => { const m = window.TAL.BUILD.find(b => b.id === 'music'); return ['mus-notes', 'mus-dur', 'mus-ear'].every(id => !m.acts.some(a => a.id === id) && window.TAL.ACT[id]) && m.acts.some(a => a.id === 'mus-piano') && m.acts.some(a => a.id === 'mus-rhythm'); }));
  await shot('hall');

  // ---- reading: name the note, then play it on the piano ----
  await p.evaluate(() => window.TAL.ACT['mus2-read'].run(() => {})); await L.sleep(200);
  ok('reading L1: staff + 3 solfège options', await p.evaluate(() => !!document.querySelector('#sTal .m2staff') && document.querySelectorAll('#sTal .chs .chb').length === 3));
  ok('#615 reading: the note on the staff has its own color', await p.evaluate(() => { const e = document.querySelector('#sTal .prq .m2staff .m2n ellipse'); return !!e && e.getAttribute('fill').toLowerCase() !== '#23303b'; }));
  await shot('read-name');
  // answer the name question correctly -> the note sounds at its exact pitch
  const q0 = await p.evaluate(() => { window.__freqs = []; const q = window.__quiz; q.wrap.querySelector('.chs').children[q.ans].click(); return document.querySelector('#sTal .chb.ok').textContent; });
  await L.sleep(50);
  const f0 = await p.evaluate(() => window.__freqs[0]);
  const expectF = { 'דּוֹ': 261.6255653, 'רֶה': 293.6647679, 'מִי': 329.6275569 }[q0];
  ok('the named note sounds at its exact frequency', f0 && Math.abs(f0 - expectF) < 1e-3, `${q0} ${f0}`);
  await L.sleep(250);
  ok('then: see the note -> play it on the piano (8 white + 5 black keys)', await p.evaluate(() => document.querySelectorAll('#sTal .mkb .mw').length === 8 && document.querySelectorAll('#sTal .mkb .mbk').length === 5));
  ok('#615 the piano keys keep the colors of the play games (do = the same color)', await p.evaluate(() => { const E = window.MUSIC2.ENG, k = document.querySelector('#sTal .mkb .mw[data-m="60"]'); return !!k && k.style.getPropertyValue('--nc').trim().toLowerCase() === E.colOf(0).toLowerCase() && E.MEMKEYS[0] === 0; }));
  await shot('read-piano');
  // a wrong key first: marked, counted
  await p.evaluate(() => { const q = window.__quiz; const kb = q.wrap.querySelector('.mkb'); const k = [...kb.children].findIndex((x, j) => j !== q.ans && x.classList.contains('mw')); kb.children[k].click(); });
  ok('wrong key: piano still waits for the right one', await p.evaluate(() => window.__quiz.i === 1));
  await p.evaluate(() => { window.__freqs = []; const q = window.__quiz; q.wrap.querySelector('.mkb').children[q.ans].click(); });
  const f1 = await p.evaluate(() => window.__freqs[0]);
  ok('pressing a key plays an equal-tempered pitch', [60, 62, 64, 65, 67, 69, 71, 72].some(m => Math.abs(f1 - 440 * Math.pow(2, (m - 69) / 12)) < 1e-6), String(f1));
  ok('reading lesson finishes', await playThrough('read', 'mus2-read', () => { const q = window.__quiz; if (!q || !q.wrap.isConnected) return; const c = q.wrap.querySelector('.chs'); if (c && c.children[q.ans]) c.children[q.ans].click(); }));
  ok('reading: stars recorded; all right → do-re-mi known (#57), so it moves on to the next skill (level 3)', await p.evaluate(() => (window.TAL.S().tl['mus2-read'] || {}).s >= 2 && window.MUSIC2.ST().read === 3));
  await shot('read-result');
  // every reading level, incl. bass clef: the note asked is drawn where it belongs
  for (let lv = 2; lv <= 5; lv++) {
    await p.evaluate(lv => { document.querySelector('#ov').hidden = true; window.MUSIC2.setLevel('read', lv); window.TAL.ACT['mus2-read'].run(() => {}); }, lv); await L.sleep(150);
    if (lv === 5) await shot('read-bass');
    if (lv === 4) ok('4 answers are laid out as a balanced group (2x2 on phones)', await p.evaluate(() => { const c = document.querySelector('#sTal .chs'); if (!c || c.children.length !== 4) return true; if (!c.classList.contains('g4')) return false; const tops = [...c.children].map(b => Math.round(b.getBoundingClientRect().top)); const rows = {}; tops.forEach(t => rows[t] = (rows[t] || 0) + 1); return Object.values(rows).every(n => n === 2 || n === 4); }));
    const done = await playThrough('read', 'mus2-read', () => { const q = window.__quiz; if (!q || !q.wrap.isConnected) return; const c = q.wrap.querySelector('.chs'); if (c && c.children[q.ans]) c.children[q.ans].click(); });
    ok(`reading level ${lv} plays through`, done);
  }
  ok('bass-clef level uses the lower octave (C3–C4)', await p.evaluate(() => { const r = window.MUSIC2.READ[4]; return r.clef === 'bass' && r.pool[0] === -7; }));

  // ---- #1078 ear training: a gentle first entry, an easy first level, a climb only after success ----
  // (no play data anywhere here: a fresh browser save, made-up levels, nothing read from or written to a fixture)
  ok('#1078 ear: the first level has a big pitch gap, the later high/low level a much finer one', E.EARGAP && E.EARGAP['hl-big'][0] >= 10 && E.EARGAP['hl-big'][1] <= 12 && E.EARGAP['hl-big'][0] > E.EARGAP['hl-small'][1] + 4, JSON.stringify(E.EARGAP));
  const lv1 = await p.evaluate(() => { window.MUSIC2.setLevel('ear', 1); const qs = [...Array(20)].flatMap(() => window.MUSIC2.earQs()); return { n: qs.length, kinds: [...new Set(qs.map(q => q.k))], opts: [...new Set(qs.map(q => q.opts.length))], gaps: [...new Set(qs.map(q => Math.abs(q.b - q.a)))].sort((x, y) => x - y), ok: qs.every(q => (q.b > q.a) === (q.ans === 0)), lo: Math.min(...qs.map(q => Math.min(q.a, q.b))), hi: Math.max(...qs.map(q => Math.max(q.a, q.b))) }; });
  ok('#1078 ear level 1: only high-or-low (2 choices), the two notes always far apart, the answer matches the pitches', lv1.kinds.join() === 'choice' && lv1.opts.join() === '2' && lv1.gaps[0] >= 10 && lv1.ok && lv1.lo >= 48 && lv1.hi <= 84, JSON.stringify(lv1));
  // a kid already on a later level (same-or-different, which note) never gets the high-or-low explanation
  // first entry: the voice explains, ONE example plays, only then the first question
  for (const lv of [2, 4]) {
    await p.evaluate(lv => { document.querySelector('#ov').hidden = true; window.__lessons = true; window.MUSIC2.setLevel('ear', lv); window.TAL.ACT['mus2-ear'].run(() => {}); }, lv); await L.sleep(400);
    const lc = await p.evaluate(() => ({ card: !!document.querySelector('#sTal .lccard'), q: document.querySelectorAll('#sTal .m2 .chb').length, seen: window.LESSONS.seen('mus-ear') }));
    ok('#1078 ear level ' + lv + ': a fresh save goes straight to the question, no high-or-low lesson card', !lc.card && lc.q >= 2 && !lc.seen, JSON.stringify(lc));
  }
  await p.evaluate(() => { document.querySelector('#ov').hidden = true; window.__lessons = true; window.__played = []; const T = window.TAL, pm = T.playMidi; T.playMidi = function (m) { window.__played.push(m); return pm.apply(this, arguments); }; window.MUSIC2.setLevel('ear', 1); window.TAL.ACT['mus2-ear'].run(() => {}); }); await L.sleep(400);
  const ec1 = await p.evaluate(() => { const s = document.querySelector('#sTal'), c = s.querySelector('.lccard'); return { card: !!c, t: c ? c.querySelector('.sent').textContent : '', said: window.OREN.sayNow || '', q: s.querySelectorAll('.m2 .chb').length, played: window.__played.length, cards: ((window.LESSONS.DEF['mus-ear'] || {}).cards || []).length, go: s.querySelectorAll('.lcgo').length }; });
  ok('#1078 ear, first entry: an explanation card (Hebrew with nikud, spoken) comes before any question, and no sound yet', ec1.card && /[֑-ׇ]/.test(ec1.t) && /צְלִילִים/.test(ec1.t) && /גָּבוֹהַּ/.test(ec1.t) && !!ec1.said && ec1.q === 0 && ec1.played === 0 && ec1.go === 1, JSON.stringify(ec1));
  ok('#1078 ear lesson: just two cards (explain, then one example)', ec1.cards === 2, JSON.stringify(ec1));
  await p.locator('#sTal .lcgo').click(); await L.sleep(300);
  for (let k = 0; k < 60 && (await p.evaluate(() => window.__played.length)) < 2; k++) await L.sleep(300);   // the example plays after the voice has read the card (an estimate of a few seconds without a real voice)
  await L.sleep(500);
  const ec2 = await p.evaluate(() => ({ played: window.__played.slice(), card: !!document.querySelector('#sTal .lccard'), q: document.querySelectorAll('#sTal .m2 .chb').length, said: window.OREN.sayNow || '' }));
  ok('#1078 ear, first entry: the example is exactly two notes (low, then high), played before the first question', ec2.played.length === 2 && ec2.played[1] > ec2.played[0] && ec2.card && ec2.q === 0 && !!ec2.said, JSON.stringify(ec2));
  await p.locator('#sTal .lcgo').click(); await L.sleep(300);
  ok('#1078 ear, after the example: the first question (2 big choices)', await p.evaluate(() => document.querySelectorAll('#sTal .m2 .chb').length === 2 && !document.querySelector('#sTal .lccard')));
  ok('#1078 ear: the explanation is marked as seen', await p.evaluate(() => window.LESSONS.seen('mus-ear')));
  await p.evaluate(() => { window.__played = []; document.querySelector('#ov').hidden = true; window.TAL.ACT['mus2-ear'].run(() => {}); }); await L.sleep(500);
  const ec3 = await p.evaluate(() => ({ card: !!document.querySelector('#sTal .lccard'), q: document.querySelectorAll('#sTal .m2 .chb').length, played: window.__played.length }));
  ok('#1078 ear, second entry: no explanation, the question comes at once (only its own pair of notes plays)', !ec3.card && ec3.q === 2 && ec3.played === 2, JSON.stringify(ec3));
  await p.evaluate(() => { window.__lessons = false; });
  // the climb: a round of wrong answers keeps the level; a round of right answers moves up one level
  const wrongAll = () => { const q = window.__quiz; if (!q || !q.wrap.isConnected) return; const c = q.wrap.querySelector('.chs'); const b = c && [...c.children].find((x, k) => k !== q.ans && !x.disabled); if (b) b.click(); };
  await p.evaluate(() => { document.querySelector('#ov').hidden = true; window.MUSIC2.setLevel('ear', 1); window.TAL.ACT['mus2-ear'].run(() => {}); }); await L.sleep(250);
  ok('#1078 ear level 1: a round of wrong answers ends', await playThrough('ear', 'mus2-ear', wrongAll));
  ok('#1078 ear: after a weak round he stays on level 1 (no climb without success)', await p.evaluate(() => window.MUSIC2.ST().ear === 1));
  await p.evaluate(() => { document.querySelector('#ov').hidden = true; window.TAL.ACT['mus2-ear'].run(() => {}); }); await L.sleep(250);
  ok('#1078 ear level 1: a round of right answers ends', await playThrough('ear', 'mus2-ear', () => { const q = window.__quiz; if (!q || !q.wrap.isConnected) return; const c = q.wrap.querySelector('.chs'); if (c && c.children[q.ans]) c.children[q.ans].click(); }));
  ok('#1078 ear: after success he moves up exactly one level', await p.evaluate(() => window.MUSIC2.ST().ear === 2));

  // ---- ear training: all 5 levels ----
  for (let lv = 1; lv <= 5; lv++) {
    await p.evaluate(lv => { document.querySelector('#ov').hidden = true; window.MUSIC2.setLevel('ear', lv); window.__freqs = []; window.TAL.ACT['mus2-ear'].run(() => {}); }, lv); await L.sleep(250);
    if (lv === 1 || lv === 4) await shot('ear-' + lv);
    ok(`ear level ${lv}: plays two notes by itself`, await p.evaluate(() => window.__freqs.length >= 2));
    ok(`ear level ${lv} plays through`, await playThrough('ear', 'mus2-ear', () => { const q = window.__quiz; if (!q || !q.wrap.isConnected) return; const c = q.wrap.querySelector('.chs'); if (c && c.children[q.ans]) c.children[q.ans].click(); }));
  }
  // answers are right: higher/lower matches the pitches played
  await p.evaluate(() => { document.querySelector('#ov').hidden = true; window.MUSIC2.setLevel('ear', 3); window.__freqs = []; window.TAL.ACT['mus2-ear'].run(() => {}); }); await L.sleep(300);
  const hl = await p.evaluate(() => { const f = window.__freqs.filter((x, i, a) => true); return { f, ans: window.__quiz.ans }; });
  // the synth plays 3 partials per note; first partial of note 1 and note 2
  const fa = hl.f[0], fb = hl.f.find((x, i) => i > 0 && Math.abs(x - fa) > 1 && Math.abs(x - fa * 2) > 1 && Math.abs(x - fa * 3) > 1);
  ok('ear: "higher" is the answer exactly when the 2nd note is higher', fb && ((fb > fa) === (hl.ans === 0)), JSON.stringify([fa, fb, hl.ans]));

  // ---- rhythm: values + tapping ----
  await p.evaluate(() => { document.querySelector('#ov').hidden = true; window.MUSIC2.setLevel('rhy', 3); window.TAL.ACT['mus2-rhythm'].run(() => {}); }); await L.sleep(200);
  await shot('rhy-value');
  // play until the first tap round, then tap it for real (fast mode timings)
  for (let k = 0; k < 10; k++) { const t = await p.evaluate(() => !!document.querySelector('#sTal .m2drum')); if (t) break; await p.evaluate(() => { const q = window.__quiz; q.wrap.querySelector('.chs').children[q.ans].click(); }); await L.sleep(150); }
  await shot('rhy-tap');
  const tapped = await p.evaluate(async () => {
    document.querySelector('#sTal .bigbtn').click();
    await new Promise(r => setTimeout(r, Math.ceil(9 * 60 / 72 * 1000 / 15) + 5));
    return { msg: document.querySelector('#sTal .m2msg').textContent };
  });
  ok('rhythm: listen, count 1-2-3-4, then "now you"', tapped.msg.includes('עַכְשָׁו'), tapped.msg);
  await L.sleep(400);
  ok('rhythm: no taps -> "almost, try again"', await p.evaluate(() => document.querySelector('#sTal .m2msg').textContent.includes('נַסֵּה')));
  // simpler: use the hook to finish taps (timing logic is checked above)
  const rhythmBefore = await p.evaluate(() => {
    const n = (window.TAL.S().tl['mus2-rhythm'] || {}).n || 0;
    window.MUSIC2.solve();
    window.MUSIC2.solve(); // The same question can report completion again before it advances.
    return n;
  });
  ok('rhythm lesson finishes', await playThrough('rhy', 'mus2-rhythm', solveAny));
  ok('rhythm recorded once', await p.evaluate(n => (window.TAL.S().tl['mus2-rhythm'] || {}).n === n + 1, rhythmBefore));
  // real tapping on the onsets is judged correct
  await p.evaluate(() => { document.querySelector('#ov').hidden = true; window.MUSIC2.setLevel('rhy', 2); window.TAL.ACT['mus2-rhythm'].run(() => {}); }); await L.sleep(150);
  for (let k = 0; k < 10; k++) { const t = await p.evaluate(() => !!document.querySelector('#sTal .m2drum')); if (t) break; await p.evaluate(() => { const q = window.__quiz; q.wrap.querySelector('.chs').children[q.ans].click(); }); await L.sleep(150); }
  const judged = await p.evaluate(async () => {
    const go = document.querySelector('#sTal .bigbtn'); const dr = document.querySelector('#sTal .m2drum');
    const pat = window.MUSIC2.cur.pat, BE = { w: 4, h: 2, q: 1, e: .5 }, beat = Math.ceil(60 / 72 * 1000 / 15);
    go.click();
    await new Promise(r => setTimeout(r, 9 * beat + 3));
    let t = 0; const ons = []; pat.forEach(d => { ons.push(t); t += BE[d]; });
    ons.forEach(o => setTimeout(() => {
      dr.dispatchEvent(new KeyboardEvent('keydown', { code: 'Space', key: ' ', bubbles: true, cancelable: true }));
      dr.dispatchEvent(new KeyboardEvent('keydown', { code: 'Space', key: ' ', bubbles: true, cancelable: true, repeat: true }));
    }, o * beat));
    await new Promise(r => setTimeout(r, 5 * beat));
    return { msg: document.querySelector('#sTal .m2msg').textContent, pat };
  });
  ok('#6116 rhythm: tapping Space on the beat is excellent even with repeated keydowns', judged.msg.includes('מְעֻלֶּה'), JSON.stringify(judged));
  await p.evaluate(() => { document.querySelector('#ov').hidden = true; });

  // ---- melodies ----
  await p.evaluate(() => window.TAL.openBuilding(window.TAL.BUILD.find(b => b.id === 'music'))); await L.sleep(150);
  ok('melody activity appears after reading', await p.evaluate(() => document.querySelector('#sTal').textContent.includes('מְנַגְּנִים מֵהַתָּוִים')));
  for (let lv = 1; lv <= 4; lv++) {
    await p.evaluate(lv => { document.querySelector('#ov').hidden = true; window.MUSIC2.setLevel('mel', lv); window.TAL.ACT['mus2-melody'].run(() => {}); }, lv); await L.sleep(150);
    if (lv === 1 || lv === 3 || lv === 4) await shot('melody-' + lv);
    if (lv === 1) {
      // wrong key twice -> the help is offered; the right key glows only with the answer (#1561 hint ladder: step 4)
      await p.evaluate(() => { const q = window.__quiz; const kb = q.wrap.querySelector('.mkb'); const k = [...kb.children].findIndex((x, j) => j !== q.ans && x.classList.contains('mw')); kb.children[k].click(); kb.children[k].click(); });
      ok('melody: two misses -> the right key does NOT glow yet (#1561 hint ladder: only at step 4)', await p.evaluate(() => { const q = window.__quiz; return !q.wrap.querySelector('.mkb').children[q.ans].classList.contains('show'); }));
      const g = await p.evaluate(() => { const q = window.__quiz, a = q.ans, kb = q.wrap.querySelector('.mkb'), h = document.querySelector('.helpq')._help; while (h.step < 3) h.tap();
        const at3 = kb.children[a].classList.contains('show'); h.tap(); return { at3, at4: kb.children[a].classList.contains('show') }; });
      ok('melody: help step 3 (another note) -> the right key does NOT glow; step 4 -> it glows ' + JSON.stringify(g), !g.at3 && g.at4);
    }
    ok(`melody level ${lv} plays through`, await playThrough('mel', 'mus2-melody', () => { const q = window.__quiz; if (!q || !q.wrap.isConnected || q.ans == null) return; q.wrap.querySelector('.mkb').children[q.ans].click(); }));
    if (lv === 3) await shot('melody-result');
  }
  // ---- #2351 note-duration and ear-training routes: the sound comes before the choice, the answer is recorded once, no obsolete duplicate ----
  // sound = a synth tone or a drum noise; answer = O.evAns (the event log's answer record)
  await p.evaluate(() => { const O = window.OREN; if (window.__ev2351) return; window.__ev2351 = []; const w = (o, k) => { const f = o[k]; o[k] = function () { window.__ev2351.push('S'); return f.apply(this, arguments); }; };
    w(O, 'tone'); w(O, 'noise'); const a = O.evAns; O.evAns = function () { window.__ev2351.push('A'); return a ? a.apply(this, arguments) : undefined; }; });
  for (const [route, track, actId, lv] of [['note-duration', 'rhy', 'mus2-rhythm', 1], ['ear-training', 'ear', 'mus2-ear', 3]]) {
    await p.evaluate(([track, actId, lv]) => { document.querySelector('#ov').hidden = true; window.__lessons = false; window.MUSIC2.setLevel(track, lv); window.__ev2351.length = 0; window.TAL.ACT[actId].run(() => {}); }, [track, actId, lv]); await L.sleep(30);
    await L.sleep(700);
    const heard = await p.evaluate(() => window.__ev2351.join(''));
    ok(`#2351 ${route}: the sound plays by itself, before any answer`, /^S+$/.test(heard), heard);
    await p.evaluate(() => { window.__ev2351.length = 0; const q = window.__quiz; q.wrap.querySelector('.chs').children[q.ans].click(); });
    await L.sleep(30);
    const rec = await p.evaluate(() => window.__ev2351.join('').split('').filter(x => x === 'A').length);
    ok(`#2351 ${route}: the right answer is recorded exactly once`, rec === 1, String(rec));
    await p.evaluate(() => { document.querySelector('#ov').hidden = true; });
  }
  // no obsolete duplicate: the old note-length / ear quizzes (kept in ACT only for old records) must not be offered anywhere
  { const dup = await p.evaluate(() => { const T = window.TAL, OLD = ['mus-notes', 'mus-dur', 'mus-ear'], found = [];
      T.BUILD.forEach(b => b.acts.forEach(a => { if (OLD.includes(a.id)) found.push('hall:' + b.id + '/' + a.id); }));
      T.dailyPool().forEach(id => { if (OLD.includes(id)) found.push('daily:' + id); });
      OLD.forEach(id => { const a = T.ACT[id]; if (a && !(a.avail && !a.avail()) && !found.some(f => f.endsWith(id)) && !a.offPath && !a.noDaily) found.push('reachable:' + id); });
      return found; });
    ok('#2351 no obsolete note-length / ear route is reachable (routes: ' + dup.join(', ') + ')', dup.length === 0, JSON.stringify(dup)); }
  ok('no horizontal scroll', await noHScroll());
  // parent info
  const sk = await p.evaluate(() => window.MUSIC2.skills());
  ok('parent skills: קריאת תווים / שמיעה / קצב with stars and level', sk.map(s => s.name).join() === 'קריאת תווים,שמיעה,קצב' && sk.every(s => s.plays > 0 && s.level >= 1), JSON.stringify(sk));
  // Keep the tap window open while Playwright sends real key and pointer input.
  await p.clock.install({ time: new Date('2026-03-02T10:00:00') });
  await p.clock.pauseAt(new Date('2026-03-02T10:00:01'));
  const hold = async key => {
    for (let k = 0; k < 4; k++) await p.keyboard.down(key);
    await p.keyboard.up(key);
  };
  const drum = p.locator('#sTal .m2drum');
  const inputs = [
    ['held Enter', () => hold('Enter')],
    ['separate Enter presses', () => p.keyboard.press('Enter')],
    ['held Space', () => hold('Space')],
    ['pointer', () => L.variant === 'phone' ? drum.tap({ force: true }) : drum.click({ force: true })],
  ];
  for (const [game, id] of [['tap', 'mus2-rhythm'], ['copy', 'mus3-copy']]) {
    for (const [label, input] of inputs) {
      await p.evaluate(id => {
        document.querySelector('#ov').hidden = true;
        window.__lessons = false;
        window.MUSIC2.setLevel('rhy', 3);
        window.TAL.ACT[id].run(() => {});
      }, id);
      if (game === 'tap') {
        for (let k = 0; k < 3; k++) {
          await p.clock.runFor(50);
          await p.evaluate(() => {
            const q = window.__quiz;
            q.wrap.querySelector('.chs').children[q.ans].click();
          });
          await p.clock.runFor(150);
        }
        await p.evaluate(() => document.querySelector('#sTal .bigbtn').click());
        await p.clock.runFor(501);
      } else {
        await p.clock.runFor(400);
      }
      const offsets = await p.evaluate(game => {
        const cur = window.MUSIC2.cur;
        if (game === 'copy') return cur.on.map(o => o * cur.beat);
        const beats = { w: 4, h: 2, q: 1, e: .5 };
        let onset = 0;
        return cur.pat.map(note => {
          const offset = onset * window.OREN.D(60 / 72 * 1000);
          onset += beats[note];
          return offset;
        });
      }, game);
      await drum.focus();
      for (let k = 0; k < offsets.length; k++) {
        if (k) await p.clock.runFor(offsets[k] - offsets[k - 1]);
        await input();
      }
      if (game === 'tap') await p.clock.runFor(760 - 501 - offsets.at(-1));
      const feedback = await p.locator('#sTal .m2msg').textContent();
      ok(`#6230 ${game}: ${label} counts as one tap per beat`, feedback.includes('מְעֻלֶּה'), feedback);
    }
  }
  ok('no JS errors', errs.length === 0, errs.slice(0, 5).join(' | '));
  await b.close(); L.finish('music2', res);
})();
