/* #5760 the author's nikud stays next to every sentence the voice says, and one word list holds the pronunciation overrides.
   1. pairs: every clip the game asks for on any screen, and every static list, has a pair whose nikud text gives exactly the sent text;
   2. the sent texts are the same as on main (the count of differences is printed; it must be 0 in the change that moved the word list);
   3. #5765 no clip in a Hebrew voice has a digit or a Latin letter: numbers.js says every number, the English voice says every Latin word;
   4. #6013 no clip in any voice says a bug value (undefined, null, NaN), also when it was cut into its own English clip;
   5. a sentence with a word without nikud (also one letter) and no word-list entry must be in tests/nikud-baseline.txt:
      a new one fails, and a baseline line that no longer fails fails too. node tests/nikud.test.js --update rewrites the file.
   The parent's own words are never in a pair, the baseline or this output.
   Usage (CI / cloud session): node tests/nikud.test.js [--update] */
const L = require('./lib');
process.env.TEST_REAL_CLOCK = '1';   // this suite installs its own page clock; a shifted Date under it made the run depend on the time of day
const W = require('./walk');
const NK = require('../cf/tools/nikud.js');
const PG = require('../cf/tools/pregen.js');
const fs = require('fs'), path = require('path'), os = require('os'), cp = require('child_process');
const { chromium } = require('playwright');
const sleep = L.sleep, ORIGIN = 'https://oren.test', BASE = path.join(__dirname, 'nikud-baseline.txt');
const PARENT = 'גְּזַרְזַרוֹן';   // a made-up word as the parent's saved word
const WORDS = require('../voice-words.json');
const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
/* #6013 the clips that say a bug value, in any voice (the baseline audit below skips the English clips) */
const bugs = clips => [...new Set(clips.filter(x => /\b(undefined|null|NaN)\b/.test(x.t)).map(x => `${x.v}: ${x.t}` + (x.n ? ` (${NK.unmark(x.n)})` : '')))];
const INIT = () => {
  try { localStorage.clear(); } catch (e) {}
  window.__noFamily = true; window.__clips = [];
  window.__seed = n => { let s = n; Math.random = () => { s = (s * 1103515245 + 12345) % 2147483648; return s / 2147483648; }; }; window.__seed(5760);
  window.Audio = function (url) {
    const a = this; a.src = url; a.paused = true; a.ended = false; a.error = null;
    if (/^\/api\/tts\?/.test(url || '')) { const q = new URLSearchParams(url.split('?')[1]); window.__clips.push({ t: q.get('t'), v: q.get('v'), r: +q.get('r') }); }
    a.pause = () => { a.paused = true; a.stop = true; };
    a.play = () => { setTimeout(() => { if (a.stop) return; a.paused = false; a.onplay && a.onplay(); a.onplaying && a.onplaying();
      setTimeout(() => { if (a.paused) return; a.paused = true; a.ended = true; a.onended && a.onended(); }, 5); }, 5); return Promise.resolve(); };
  };
  setInterval(() => { if (window.__gv) window.__gv.ok = true; }, 50);
};

async function open(b, html) {
  const ctx = await b.newContext({ ...L.VIEWPORT, serviceWorkers: 'block' });
  await ctx.addInitScript(NK.PAGE); await ctx.addInitScript(INIT);
  await ctx.route('**/*', r => { const u = new URL(r.request().url());
    if (u.origin !== ORIGIN) return r.fulfill({ status: 404, body: '' });
    if (u.pathname === '/') return r.fulfill({ status: 200, contentType: 'text/html; charset=utf-8', body: html });
    if (u.pathname.startsWith('/api/')) return r.fulfill({ status: 200, contentType: 'application/json', body: '{"ok":true,"ver":3}' });
    return r.fulfill({ status: 404, body: '' }); });
  const p = await ctx.newPage(); p.on('dialog', d => d.dismiss());
  await p.clock.install({ time: new Date('2026-03-02T10:00:00') });   // the same greetings and day names every run
  await p.goto(ORIGIN + '/'); await L.noCoach(p);
  await p.waitForFunction(() => window.TAL && window.TAL.S && window.__gv, null, { timeout: 20000 });
  await p.evaluate(() => { const O = window.OREN, T = window.TAL; O.save.story.intro = 1; O.save.gems = 120; T.S().prof = { an: 'dragon', col: '#8e6fd1', love: 'code' }; });
  return p;
}
/* the sentences of the static lists and the math set, spelled as the page spells them */
const statics = (p, data) => p.evaluate(PG.STATIC, data).then(async s => s.concat(await p.evaluate(() => window.OREN.mathSpeechList()
  .flatMap(x => { window.__nikLog && window.__nikLog(x, false, 'he-IL-Chirp3-HD-Kore', 0.9); return window.__ttsParts(window.__fullSpell(x)); }))));
const sentSet = s => new Set(s.map(x => PG.norm(x)).filter(Boolean).map(PG.idOf));

/* the page of main, for the before/after comparison; null = no git history to compare with */
function mainPage() {
  const git = a => cp.execFileSync('git', a, { cwd: L.ROOT, encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'], maxBuffer: 1 << 26, timeout: 60000 });
  try { try { git(['rev-parse', '--verify', 'origin/main']); } catch (e) { git(['fetch', '--depth=1', 'origin', 'main:refs/remotes/origin/main']); }
    let listOnMain = true; try { git(['cat-file', '-e', 'origin/main:oren2/voice-words.json']); } catch (e) { listOnMain = false; }
    return { html: '<!doctype html><html lang="he" dir="rtl"><head><meta charset="utf-8"></head><body>' + git(['show', 'origin/main:oren2/index.html']) + '</body></html>', listOnMain };
  } catch (e) { return null; }
}

(async () => {
  const list = NK.listed(WORDS);
  // the rule itself, on made-up sentences
  ok('self-check: a bare sentence is a guessed one; one bare letter, a number with no words and a bug value too', ['בוא נשחק', 'הַיּוֹם ו', 'יֵשׁ 3000000 כַּדּוּרִים', 'הַמּוֹן undefined'].every(s => NK.guessed(s, list)));
  ok('self-check #5765: a number and a Latin word have a spoken form; a digit or a Latin letter left in a Hebrew clip is found', !NK.guessed('יֵשׁ 3 כַּדּוּרִים', list) && !NK.guessed('זֶה Minecraft', list)
    && NK.unspoken('יש 3 כדורים') && NK.unspoken('זה Minecraft') && !NK.unspoken('יש שלושה כדורים'));
  ok('self-check: full nikud and a word-list entry pass', !NK.guessed('בּוֹא נְשַׂחֵק!', list) && !NK.guessed('\u2062אַתָּה\u2062 כפול', list));

  const b = await chromium.launch();
  const p = await open(b, fs.readFileSync(L.PAGE, 'utf8'));
  // the client rules read their words from the one list
  const badWords = await p.evaluate(W => Object.entries(W.spell).filter(([k, v]) => window.__fullSpell(k) !== v).map(([k]) => k)
    .concat(Object.entries(W.cmd).filter(([k, v]) => window.__fullSpell(k + ' זה.') !== v + ' זה.').map(([k]) => k)), WORDS);
  ok('the spelling rules of the page use every spell and cmd entry of voice-words.json', !badWords.length, badWords.join(', '));
  ok('voicecheck.js reads its spellings from the list', /require\('\.\.\/\.\.\/voice-words\.json'\)\.check/.test(fs.readFileSync(path.join(L.ROOT, 'cf', 'tools', 'voicecheck.js'), 'utf8')));

  // the static lists, and the same on main
  const data = PG.data({});
  const now = sentSet(await statics(p, data));
  const main = mainPage();
  if (main) { const q = await open(b, main.html); const before = sentSet(await statics(q, data)); await q.context().close();
    const gone = [...before].filter(x => !now.has(x)).length, added = [...now].filter(x => !before.has(x)).length;
    console.log(`sent texts vs main: ${before.size} before, ${now.size} now, ${gone} gone, ${added} new`);
    // later changes may change what is sent on purpose; the change that moved the words into the list may not
    if (!main.listOnMain) ok('the sent-text list is identical to main (static lists and math set)', before.size > 500 && !gone && !added, `${gone} gone, ${added} new`);
  } else ok('main is readable for the before/after comparison', process.env.GITHUB_ACTIONS !== 'true' || !fs.existsSync(path.join(L.ROOT, '..', '.git')), 'no origin/main');   // the game-only workflow runs a tree with no git (#5260)

  // walk every screen, on a stopped clock: each screen gets the same game time on a fast and on a loaded machine, so the same lines every run
  await p.clock.pauseAt(new Date('2026-03-02T11:00:00'));
  const ids = await p.evaluate(() => Object.keys(window.TAL.ACT));
  const worlds = await p.evaluate(() => window.OREN.WORLDS.length), levels = await p.evaluate(() => window.OREN.ALLLV.length);
  const range = (n, k) => Array.from({ length: n }, (_, i) => k + i);
  const screens = ['home', 'other-day', 'hub', ...[0, 1, 2, 3].map(g => 'group-' + g), ...ids.map(i => 'act:' + i), ...range(worlds, 'world-'), ...range(levels, 'level-'),
    'journey', 'kingdom', 'arcade', ...['balloon', 'soccer', 'basket', 'swim', 'mole', 'frog'].map(g => 'arc-' + g)];
  let seed = 0;
  const w = await W.walkScreens(screens, async s => {
    await p.evaluate(n => { window.OREN.hush(); document.querySelector('#ov').hidden = true; document.querySelector('#dlg').hidden = true; window.__seed(n); }, ++seed);
    const i = +s.split('-')[1];
    const f = { home: 'window.OREN.showMap()', 'other-day': 'window.TAL.otherDay()', hub: 'window.TAL.openHub()', journey: 'window.OREN.showJourney()', kingdom: 'window.OREN.kingdom()', arcade: 'window.TAL_arcade(()=>{})' }[s]
      || (s.startsWith('group-') ? `window.TAL.openGroup(window.TAL.GROUPS[${i}])` : s.startsWith('world-') ? `window.OREN.showWorld(window.OREN.WORLDS[${i}])`
        : s.startsWith('level-') ? `(()=>{const O=window.OREN,l=O.ALLLV[${i}];if(l.type==='learn'){delete O.save.seen[l.u.id];O.startLevel(l);}else window.__oren4.playLevel(l);})()`
          : s.startsWith('arc-') ? `(()=>{window.TAL_arcade(()=>{});window.__arc.start('${s.slice(4)}');})()` : `window.TAL.ACT['${s.slice(4)}'].run(()=>{})`);
    await p.evaluate(f); await p.clock.runFor(s.startsWith("level-") ? 500 : 900);
  }, async () => {
    await p.evaluate(() => { for (const s of ['#btnSay', '#dSay']) { const x = document.querySelector(s); if (x && x.offsetParent) x.click(); }
      document.querySelectorAll('.rdb').forEach(x => { if (x.offsetParent) x.click(); }); });
    await p.clock.runFor(100); return true;
  });
  res.push(W.walkLine('every screen opens (walk ran)', { total: w.total, broken: w.broken }));
  await p.clock.resume();

  // pairs: every sent clip has one, and its nikud text gives exactly the sent text
  const pairs = await p.evaluate(() => window.__nikPairs());
  const have = new Set(pairs.map(x => PG.idOf(PG.norm(x) || '')));
  const clips = await p.evaluate(() => window.__clips);
  const lost = [...sentSet(clips), ...now].filter(x => !have.has(x));
  ok('every collected sentence has a pair (walk and static lists)', clips.length > 100 && pairs.length > 1000 && !lost.length, `${clips.length} clips, ${pairs.length} pairs, without a pair: ${lost.slice(0, 5).join(' | ')}`);
  const wrong = await p.evaluate(L => L.filter(x => window.__nikGives(x.n, /^en-/.test(x.v || '')).trim() !== x.t.trim()).map(x => JSON.stringify([x.t, x.n, window.__nikGives(x.n, /^en-/.test(x.v || ""))])), pairs);
  ok("each pair's nikud text gives exactly the sent text", !wrong.length, `${wrong.length}: ${wrong.slice(0, 5).join(' | ')}`);
  // #5765 every sentence with a digit or a Latin word (as the author wrote it) reached the voice in a spoken form
  const he = x => /^he-/.test(x.v || PG.GV), num = pairs.filter(x => /\d/.test(NK.unmark(x.n))).length, eng = pairs.filter(x => !he(x)).length;
  const mute = [...new Set(pairs.concat(clips).filter(x => he(x) && NK.unspoken(x.t)).map(x => x.t))];
  ok(`every number and Latin word has a spoken form (${num} clips with a number, ${eng} English clips)`, num > 50 && eng > 100 && !mute.length, `${mute.length} with no spoken form:\n  ` + mute.join('\n  '));
  const said = bugs(pairs.concat(clips));
  ok('#6013 no clip says undefined, null or NaN, in any voice', !said.length, `${said.length}:\n  ` + said.join('\n  '));
  const cutBug = await p.evaluate(() => { window.__nikRaw.length = 0; window.__nikLog('עָשִׂינוּ הַמּוֹן undefined הַיּוֹם!', false, 'he-IL-Chirp3-HD-Kore', 0.9); return window.__nikPairs(); });
  ok('self-check #6013: a bug value cut out of a Hebrew line into an English clip is found', bugs(cutBug.filter(x => !he(x))).length === 1 && !bugs(cutBug.filter(he)).length, JSON.stringify(cutBug));
  const kept = await p.evaluate(() => { window.__nikRaw.length = 0; const q = 'שְׁנֵי ספרים'; const src = 'סְפָרִים אֲדֻמִּים'; window.__nikKeep('ספרים אדומים', src, '\u2064');
    window.__nikLog(q + '. ספרים אדומים', false, 'he-IL-Chirp3-HD-Kore', 0.9); return window.__nikPairs()[0]; });
  ok('a caller that stripped the nikud early still gives a pair with it', /[\u05B0-\u05BC]/.test(NK.unmark(kept.n).split('.')[1] || ''), NK.unmark(kept.n));

  // the parent's saved word: said, never paired
  const own = await p.evaluate(async word => { const O = window.OREN; window.__nikRaw.length = 0; window.__clips.length = 0;
    O.save.set.words = { n: [word], p: '', f: '' }; O.hush(); O.say('שָׁלוֹם ' + word + '!'); await new Promise(r => setTimeout(r, 400)); O.hush();
    O.say('שָׁלוֹם לְכֻלָּם!'); await new Promise(r => setTimeout(r, 400));
    return { pairs: window.__nikPairs(), clips: window.__clips.map(x => x.t) }; }, PARENT);
  const bare = s => String(s).replace(/[\u0591-\u05C7]/g, '');
  const mine = x => bare(x).includes(bare(PARENT));
  ok("the parent's saved word is said but never paired", own.clips.some(mine) && own.pairs.length >= 1 && !own.pairs.some(x => mine(x.n) || mine(x.t)), `${own.clips.length} clips, ${own.pairs.length} pairs`);

  // the pair file stays on the machine
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'nik-'));
  const id = x => PG.idOf(PG.norm(x)); NK.keep(dir, 'k', pairs.slice(0, 2), id); const n2 = NK.keep(dir, 'k', pairs.slice(1, 3), id), n3 = NK.keep(dir, 'other', pairs.slice(0, 1), id);
  ok('pregen writes the pair file (added up per build)', n2 === 3 && n3 === 1 && fs.existsSync(path.join(dir, NK.FILE)));
  fs.rmSync(dir, { recursive: true, force: true });
  const yml = path.join(L.ROOT, '..', '.github', 'workflows', 'deploy.yml');
  ok('the pair file is outside the folders the workflows upload or cache', !/oren-pregen-nikud/.test(fs.existsSync(yml) ? fs.readFileSync(yml, 'utf8') : '') && /oren-pregen-nikud$/.test(NK.DIR) && !NK.DIR.startsWith(L.ROOT));
  await b.close();

  // the audit against the committed baseline
  const found = [...new Set(pairs.filter(x => !/^en-/.test(x.v || '') && NK.guessed(x.n, list)).map(x => NK.line(x.n)))].filter(x => !mine(x)).sort();
  if (process.argv.includes('--update')) fs.writeFileSync(BASE, found.join('\n') + '\n');
  const base = new Set(fs.existsSync(BASE) ? fs.readFileSync(BASE, 'utf8').split('\n').filter(Boolean) : []);
  const fresh = found.filter(x => !base.has(x)), fixed = [...base].filter(x => !found.includes(x));
  ok(`no new sentence the voice has to guess (${found.length} known)`, !fresh.length, `${fresh.length} without full nikud or a voice-words.json entry:\n  ` + fresh.join('\n  '));
  ok('no baseline line that no longer fails (remove it from tests/nikud-baseline.txt)', !fixed.length, `${fixed.length}:\n  ` + fixed.join('\n  '));
  L.finish('nikud', res);
})();
