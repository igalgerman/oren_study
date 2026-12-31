/* #5760 the author's nikud stays next to every sentence the voice says, and one word list holds the pronunciation overrides.
   1. pairs: every clip the game asks for on any screen, and every static list, has a pair whose nikud text gives exactly the sent text;
   2. #6051 the overrides of the word list reach the voice where they apply, and nowhere else (known sentences);
   3. #5765 no clip in a Hebrew voice has a digit or a Latin letter: numbers.js says every number, the English voice says every Latin word;
   4. #6013 no clip in any voice says a bug value (undefined, null, NaN), also when it was cut into its own English clip;
   5. a sentence with a word without its full nikud (also one letter) and no word-list entry that applies there must be in tests/nikud-baseline.txt:
      a new one fails, and a baseline line that no longer fails fails too. node tests/nikud.test.js --update rewrites the file.
   6. #6051 no number word in the wrong form (nikud.js wrongNumber).
   The walk opens every screen, building menu and the profile screen, and plays every activity (wrong and right answers).
   The parent's own words are never in a pair, the baseline or this output.
   Usage (CI / cloud session): node tests/nikud.test.js [--update] */
const L = require('./lib');
process.env.TEST_REAL_CLOCK = '1';   // this suite installs its own page clock; a shifted Date under it made the run depend on the time of day
const W = require('./walk');
const NK = require('../cf/tools/nikud.js');
const PG = require('../cf/tools/pregen.js');
const fs = require('fs'), path = require('path'), os = require('os');
const { chromium } = require('playwright');
const sleep = L.sleep, ORIGIN = 'https://oren.test', BASE = path.join(__dirname, 'nikud-baseline.txt');
const PARENT = 'גְּזַרְזַרוֹן';   // a made-up word as the parent's saved word
const WORDS = require('../voice-words.json');
const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
/* #6013 the clips that say a bug value, in any voice (the baseline audit below skips the English clips) */
const bugs = clips => [...new Set(clips.filter(x => /\b(undefined|null|NaN)\b/.test(x.t)).map(x => `${x.v}: ${x.t}` + (x.n ? ` (${NK.unmark(x.n)})` : '')))];
/* #6051 one action of the kid in the open activity (runs in the page). An open question gets a wrong answer first, then the right one. Else, in turn: the typing key asked for (a wrong
   key first), the main button (check, next, go) and the other things to tap or drag. The help, skip and speaker buttons are left out. Returns wrong / right / tap, or null: nothing to do.
   #6107 an answer counts only when the game got it: the tapped button changes (its classes, its text or disabled), or the game took the key; else 'ignored',
   and the next action is the button that goes on (or 'wait'), never a second answer. */
const TAP = ([k, did]) => { const seen = e => e.getClientRects().length && !e.disabled && getComputedStyle(e).visibility !== 'hidden', ov = document.querySelector('#ov'), box = ov.hidden ? document.querySelector('#sTal') : ov;
  const answer = (e, r) => { const look = () => [e.className, e.disabled, e.isConnected, e.innerHTML].join('|'), was = look(); e.click(); return look() !== was ? r : 'ignored'; };
  const q = ov.hidden && [window.__quiz, window.__think, window.__learn].find(q => q && q.wrap && q.wrap.isConnected && q.wrap.querySelector('.chs') && q.ans !== undefined);
  const stuck = q && did[did.length - 1] === 'ignored';
  if (q && !stuck) { const c = [...q.wrap.querySelector('.chs').children], right = c[q.ans], wrong = c.find(x => x !== right && seen(x));
    if (!did.includes('wrong') && wrong && right) return answer(wrong, 'wrong');
    if (right && seen(right)) return answer(right, 'right'); }
  const key = box.querySelector('.tstage .cur[data-k]'), rain = window.__rain && window.__rain.blocks.find(o => o.b.isConnected), ch = key ? key.dataset.k : rain && rain.ch;
  if (ch) { const x = did.includes('wrong') ? ch : ch === 'ש' ? 'ד' : 'ש'; return dispatchEvent(new KeyboardEvent('keydown', { key: x, bubbles: true, cancelable: true })) ? 'ignored' : did.includes('wrong') ? 'right' : 'wrong'; }
  const drag = box.querySelector('input[type=range]'); if (drag && k < 4) { drag.value = [drag.max, drag.min, (+drag.max + +drag.min) / 2, drag.max][k]; drag.dispatchEvent(new Event('input', { bubbles: true })); drag.dispatchEvent(new Event('change', { bubbles: true })); return 'tap'; }
  const all = [...box.querySelectorAll('button,.cq')].filter(e => seen(e) && !e.matches('.rdb,.helpbtn,.hintbtn,.skipbtn') && !(stuck && !e.matches('.bigbtn')) && (!e.matches('.cq') || e.children.length || e.classList.length > 2));
  const main = all.filter(e => e.matches('.bigbtn') && !/(plus|minus)$/.test(e.className)), check = main.find(e => /check/.test(e.className)) || main[0], move = box.querySelector('.cq .dot,.cq .ring'), other = move ? [move] : all.filter(e => e !== check);
  const e = check && (k % 2 === 0 || !other.length) ? check : other[(k >> 1) % (other.length || 1)];
  if (!e) return stuck ? 'wait' : null; e.dispatchEvent(new MouseEvent('click', { bubbles: true })); return 'tap'; };
/* #6051 nothing to answer or tap: breathing and a song run by themselves, the gallery of a new save is empty. The walk listens to them for as long as it plays the others */
const ALONE = ['mind-breath', 'eng-song', 'art-gal'];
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

/* #6051 one page of the walk, on a stopped clock: each screen gets the same game time and the same seed on a fast and on a loaded machine, so the same lines every run.
   The parts run side by side, each in its own page with its own save. body(page, start) walks; the result is what that page said. */
async function part(b, html, seed0, body) {
  const p = await open(b, html); await p.clock.pauseAt(new Date('2026-03-02T11:00:00')); let seed = seed0;
  const start = () => p.evaluate(n => { window.OREN.hush(); document.querySelector('#ov').hidden = true; document.querySelector('#dlg').hidden = true; window.__quiz = window.__think = window.__learn = null; window.__seed(n); }, ++seed);
  const walk = await body(p, start); await p.clock.resume();
  const out = await p.evaluate(() => { const pairs = window.__nikPairs(); return { pairs, clips: window.__clips, wrong: window.__nikWrong(pairs) }; });
  await p.context().close(); return { ...out, walk };
}
/* the speaker buttons of the open screen */
const speak = async p => { await p.evaluate(() => { for (const s of ['#btnSay', '#dSay']) { const x = document.querySelector(s); if (x && x.offsetParent) x.click(); }
  document.querySelectorAll('.rdb').forEach(x => { if (x.offsetParent) x.click(); }); }); await p.clock.runFor(100); return true; };
/* open every screen of the list and tap its speakers */
const opens = ids => (p, start) => W.walkScreens(ids, async s => { await start(); await W.openGameScreen(p, s); await p.clock.runFor(s.startsWith('level-') ? 500 : 900); }, () => speak(p));
/* #6107 the first tap comes 600 ms after opening: a new question ignores taps for 400 ms (core tapTooSoon).
   #6051 play every activity of the list: up to 12 actions, done after two right answers. The clock goes in steps of 100 ms (runFor would run every animation frame: 3 times slower) */
const go = async (p, ms) => { for (let t = 0; t < ms; t += 100) await p.clock.fastForward(100); };
const plays = ids => async (p, start) => { const acts = {};
  const w = await W.walkScreens(ids, async s => { await start(); await W.openGameScreen(p, s); await go(p, 600); }, async s => { const did = acts[s] = [];
    for (let k = 0; k < 12 && did.filter(x => x === 'right').length < 2; k++) { const d = await p.evaluate(TAP, [k, did]); if (d) did.push(d); await go(p, 900); }
    return did.length > 0 || ALONE.includes(s.slice(4)) || 'nothing to answer or tap'; });
  return { ...w, acts }; };
/* #6107 true when the menu of the building is on the screen (emptied before) with a button for each activity it lists, else what is missing. A building with one activity opens it straight away */
const menuOpen = (p, id) => p.evaluate(id => { const on = c => !!c && c.getClientRects().length > 0, acts = window.TAL.BUILD.find(b => b.id === id).acts.filter(a => !a.noMenu && (!a.avail || a.avail()));
  if (acts.length === 1) return on(document.querySelector('#sTal > *')) || 'its one activity did not open';
  const miss = acts.filter(a => !on(document.querySelector(`#sTal .actc[data-act="a:${a.id}"]`)));
  return acts.length > 0 && !miss.length || 'no button for ' + miss.map(a => a.id).join(' '); }, id);
/* #6051 the menu of every building, with all its activities listed, then the profile screen question by question to its last card */
const menus = async (p, start) => { const blds = await p.evaluate(() => { window.TAL.S().set.all = 1; return window.TAL.BUILD.map(b => b.id); });
  const walk = ids => W.walkScreens(ids, async id => { await start(); await p.evaluate(id => { document.querySelector('#sTal').innerHTML = ''; window.TAL.openBuilding(window.TAL.BUILD.find(b => b.id === id)); }, id); await p.clock.runFor(900); }, async id => { const r = await menuOpen(p, id); await speak(p); return r; });
  const w = await walk(blds);
  await start(); await p.evaluate(() => window.TAL.profile(window.TAL.openHub)); let asked = 0;
  for (; asked < 9 && await p.locator('#sTal .pfb').count(); asked++) { await speak(p); await p.evaluate(() => document.querySelector('#sTal .pfb').click()); await p.clock.runFor(900); }
  const card = await p.locator('#sTal .pcard').count();
  // #6107 the checks themselves: a menu that does not open is a broken one, a tap in the ignore time is not an answer
  await p.evaluate(() => { window.__open = window.TAL.openBuilding; window.TAL.openBuilding = () => {}; }); const shut = await walk(blds); await p.evaluate(() => { window.TAL.openBuilding = window.__open; });
  await start(); await W.openGameScreen(p, 'act:read-first'); const early = await p.evaluate(TAP, [0, []]); await go(p, 600); const late = await p.evaluate(TAP, [0, []]);
  return { ...w, asked, card, shut, early, late }; };

(async () => {
  const list = NK.listed(WORDS);
  // the rule itself, on made-up sentences
  ok('self-check: a bare sentence is a guessed one; one bare letter, a number with no words and a bug value too', ['בוא נשחק', 'הַיּוֹם ו', 'יֵשׁ 3000000 כַּדּוּרִים', 'הַמּוֹן undefined'].every(s => NK.guessed(s, list)));
  ok('self-check #5765: a number and a Latin word have a spoken form; a digit or a Latin letter left in a Hebrew clip is found', !NK.guessed('יֵשׁ 3 כַּדּוּרִים', list) && !NK.guessed('זֶה Minecraft', list)
    && NK.unspoken('יש 3 כדורים') && NK.unspoken('זה Minecraft') && !NK.unspoken('יש שלושה כדורים'));
  ok('self-check: a letter said by its name passes, the same letter as a loose word does not (#5800)',
    ['ב', 'אוֹ מ', 'כְּתֹב מִלָּה בְּ-ב.', 'אֶת הָאוֹת מ חָמֵשׁ', 'יֵשׁ ם סוֹפִית', 'ס״מ', 'ט״וּ בִּשְׁבָט', 'גִּ׳ינְגִ׳י'].every(s => !NK.guessed(s, list))
    && ['הַיּוֹם ב', 'יֵשׁ ב-', 'כַּמָּה יֵשׁ ל שָׁבוּעוֹת', 'ד״ש'].every(s => NK.guessed(s, list)));
  ok('self-check: full nikud and a word-list entry pass', !NK.guessed('בּוֹא נְשַׂחֵק!', list) && !NK.guessed('\u2062אַתָּה\u2062 כפול', list));

  // #6051 an entry covers a bare word only where it changes what the voice gets
  const reported = (name, bad, good) => { const miss = bad.filter(s => !NK.guessed(s, list)), over = good.filter(s => NK.guessed(s, list));
    ok('self-check #6051: ' + name, !miss.length && !over.length, `not reported: ${miss.join(' | ')}; reported by mistake: ${over.join(' | ')}`); };
  reported('a bare word is covered only where its entry applies (spell: never on a bare word, cmd: at a sentence start, check: never, site: anywhere)',
    ['הַיֶּלֶד שׁוֹתֶה מים', 'הַיֶּלֶד קרא סֵפֶר', '\u2063קרא סֵפֶר', 'זֹאת מלה', 'שְׁתַּיִם וכפול'],
    ['הַיֶּלֶד שׁוֹתֶה מַיִם', 'קרא סֵפֶר', 'יָפֶה! קרא סֵפֶר', 'שְׁתַּיִם כפול שָׁלוֹשׁ']);
  reported('a word with only a part of its nikud is not a pointed word',
    ['סֵפר', 'שָׁלום', 'מַתּן', 'שֶׁלי', 'בּוא', 'הַילד', 'יֵשׁ לִי סֵפר יָפֶה'],
    ['סֵפֶר', 'שָׁלוֹם', 'לֹא', 'הוּא', 'הִיא', 'רֹאשׁ', 'עַכְשָׁיו', 'בֵּיתוֹ', 'לִקְרֹא', 'אֵלֶיךָ', 'רוּחַ', 'מְלָאכָה', 'יְרוּשָׁלַיִם', 'גִּ׳ירָפָה', 'מִצְווֹת', 'אֲוִויר', 'שָׁווָה', 'אַרְקֵייד']);
  reported('a missing vowel before yod or alef is not a silent letter (#6107)',
    ['בַּית', 'שְׁתַּים', 'שְׁתַּיים', 'לַילָה', 'עוּגִיה', 'הָיה', 'בִּנְין', 'נִשְׁאר', 'רָאה', 'שָׁאל', 'רוֹאה', 'שׁוֹאל', 'מֵאיר', 'שֶׁאנַחְנוּ', 'מֵאשֶׁר', 'שֶׁיהְיֶה', 'זוּגִיים'],
    ['בַּיִת', 'שְׁתַּיִם', 'לַיְלָה', 'עִיר', 'בֵּיתוֹ', 'עָלֶיהָ', 'עָלָיו', 'שְׁנֵיהֶם', 'רִאשׁוֹן', 'זֹאת', 'שְׂמֹאל', 'קָרָאתִי', 'מָצָאנוּ', 'יוֹצֵאת', 'כְּדַאי', 'כָּאן', 'צַוָּאר', 'לַפַּארְק', 'הַיי']);
  reported('a letter before a hyphen after a number word is a lost prefix, not a letter name',
    ['שָׁלוֹשׁ פְּעָמִים ב-אַרְבַּע', 'כָּל ב-אַרְבַּע', 'שָׁלוֹשׁ ל-אַרְבַּע', 'שָׁלוֹשׁ ב-4'], ['שָׁלוֹשׁ בְּ-אַרְבַּע', 'שָׁלוֹשׁ בְּ-4']);
  { const bad = ['שלושה דקות', 'יש שלוש כדורים', 'שתיים מדבקות', 'שניים ילדים', 'עשרים ושתיים כוכבים', 'שני דקות', 'ושתי כדורים', 'עשרים ושלוש ילדים', 'שלושה עשר דקות', 'שלוש עשרה ילדים', 'שלושה עשרה', 'דקה אחד', 'כדור אחת', 'שלושה ועוד ארבע שווה כמה?', 'שלוש ועוד ארבעה שווה כמה?',
        /* #6107 a noun outside the list of numbers.js, and arithmetic with tens, hundreds or כמה */ 'שלושה קפסאות', 'שלוש בקבוקים', 'שלוש וילונות', 'חמישה עשר מגבות', 'עשרים ושלושה כריות', 'פעם אחד', 'בפעם אחד', 'לילה אחת',
        'שלושה ועוד עשרים שווה כמה?', 'עשרים ועוד שלושה שווה כמה?', 'עשרים ושלושה ועוד ארבע שווה כמה?', 'שלוש ועוד עשרים וארבעה שווה כמה?', 'מאה פחות שלושה שווה כמה?', 'שלושה ועוד כמה שווה שבע?', 'כמה ועוד שלושה שווה שבע?', 'שלוש ועוד כמה שווה שבעה?'],
      good = ['שלוש דקות', 'שלושה כדורים', 'שתי מדבקות', 'שני ילדים', 'ושתי דקות', 'עשרים ושלושה ילדים', 'שלוש עשרה דקות', 'שלושה עשר ילדים', 'עוד עשרים ושניים כוכבים', 'מאה ושתיים פרוסות', 'לפני הרבה שנים אנשים גרו כאן', 'עשר כבשים לבנות', 'עשרים ילדים', 'שלוש, עשר', 'דקה אחת', 'כדור אחד', 'שלוש ועוד ארבע שווה כמה?', 'שלושה ילדים ועוד ארבעה', 'שבע מאות', 'שלושת אלפים',
        /* #6107 the next word is not the counted noun */ 'פעם אחת ילד הלך לים', 'יום שני דקה', 'ביום שני ילדות רצות בגן', 'בשעה שלוש ילדים הולכים הביתה', 'בת שש ילדים אוהבים אותה', 'יום אחד עשר ילדות רצו', 'לכל אחד תמונה', 'נותנים שלוש לילדים', 'שתיים מהילדים', 'שניים רצים', 'רוצה אחד', 'בוחרת אחד', 'סופרים עד שלוש עוצרים',
        'שלוש קפסאות', 'שלושה בקבוקים', 'פעם אחת', 'שלוש ועוד עשרים שווה כמה?', 'שלוש ועוד כמה שווה שבע?', 'שלוש מאות ועוד עשרים שווה כמה?', 'שלושה ועוד ארבעה ילדים', 'שלוש ועוד ארבע שווה שבעה ילדים', 'שלושת אלפים ועוד מאה שווה כמה?'];
    const miss = bad.filter(s => !NK.wrongNumber(s)), over = good.filter(NK.wrongNumber);
    ok('self-check #6051: a number word in the wrong form is found', !miss.length && !over.length, `not found: ${miss.join(' | ')}; found by mistake: ${over.join(' | ')}`); }

  { const nouns = ['ירקות', 'עופות', 'מסעות', 'אוצרות', 'יסודות'];
    ok('self-check #6523: גרב takes the masculine form', !NK.wrongNumber('גרב אחד') && NK.wrongNumber('גרב אחת'));
    ok('self-check #6523: masculine plurals ending in ות take the masculine form',
      nouns.every(noun => !NK.wrongNumber('שלושה ' + noun) && NK.wrongNumber('שלוש ' + noun)));
    ok('self-check #6523: an hour can omit שעה',
      !NK.wrongNumber('בשלוש ילדים הולכים') && !NK.wrongNumber('היום בשתיים ילדים הולכים') &&
      NK.wrongNumber('שלוש ילדים הולכים') && NK.wrongNumber('בשלושה דקות')); }

  const b = await chromium.launch();
  const p = await open(b, fs.readFileSync(L.PAGE, 'utf8'));
  // the client rules read their words from the one list
  const badWords = await p.evaluate(W => Object.entries(W.spell).filter(([k, v]) => window.__fullSpell(k) !== v).map(([k]) => k)
    .concat(Object.entries(W.cmd).filter(([k, v]) => window.__fullSpell(k + ' זה.') !== v + ' זה.').map(([k]) => k)), WORDS);
  ok('the spelling rules of the page use every spell and cmd entry of voice-words.json', !badWords.length, badWords.join(', '));
  const VC = require('../cf/tools/voicecheck.js'), lint = t => VC.lint(t, {}).filter(f => f.rule === 'spell').map(f => f.word + '>' + f.fix).join();
  ok('#6051 voicecheck.js finds every misread spelling of the list, with its fix', lint('זאת מלה ארוכה') === 'מלה>מילה' && !lint('זאת מילה ארוכה') && Object.entries(WORDS.check).every(([k, v]) => lint('זה ' + k) === k + '>' + v));

  // #6107 a math help line has nikud on its sign words, so the voice gets them as a pointed word and not as a guess
  const signs = await p.evaluate(() => ['8 + 5 = ?', '13 − 6 = 7', '4 × 3 = 12', '12 : 3 = ?', '3 &lt; 5', '8 &gt; 5'].map(x => { const n = window.HELP._speech(x); return [n, window.__fullSpell(n)]; }));
  const heard = ['שמונה ועוד חמש שווה כמה?', 'שלוש עשרה פחות שש שווה שבע', 'ארבע כפול שלוש שווה שתים עשרה', 'שתים עשרה חלקי שלוש שווה כמה?', 'שלוש קטן מחמש', 'שמונה גדול מחמש'];
  const barePart = n => n.split(/[\s?]+/).some(w => /^[א-ת]+$/.test(w));
  ok('#6107 the sign words of a math help line have nikud', signs.every(([n, t], i) => !barePart(n) && !NK.guessed(n, list) && t === heard[i]), JSON.stringify(signs));

  // the static lists, and what the game really asks the voice for (known sentences, not a copy of main)
  const data = PG.data({}), now = sentSet(await statics(p, data));
  const asked = await p.evaluate(async L => { const out = []; for (const t of L) { window.OREN.hush(); window.__clips.length = 0; window.OREN.say(t); await new Promise(r => setTimeout(r, 300)); out.push(window.__clips.map(x => x.t).join('|')); } window.OREN.hush(); return out; },
    ['קְרָא אֶת הַמִּלָּה.', 'הַיֶּלֶד קָרָא סֵפֶר.', 'שׁוֹתִים אֶת הַמַּיִם בַּבְּרֵכָה.', 'יֵשׁ 3 כַּדּוּרִים וְ-2 בֻּבּוֹת.']);
  const want = ['קראו את המילה.', 'הילד קרא ספר.', 'שותים את המים בבריכה.', 'יש שלושה כדורים ושתי בובות.'];
  ok('#6051 the game sends the overrides of the list where they apply, and nowhere else', now.size > 5000 && want.every((x, i) => x === asked[i]), `${now.size} static texts; ` + JSON.stringify(asked));

  // walk every screen, play every activity, open the menus and the profile screen
  const html = fs.readFileSync(L.PAGE, 'utf8'), screens = await W.gameScreens(p), lv = screens.filter(s => s.startsWith('level-')), rest = screens.filter(s => !s.startsWith('level-')), ids = rest.filter(s => s.startsWith('act:'));
  const half = Math.ceil(ids.length / 2);
  const own1 = await p.evaluate(() => ({ pairs: window.__nikPairs(), clips: window.__clips }));
  const W4 = await Promise.all([part(b, html, 0, opens(rest)), part(b, html, 1000, opens(lv)), part(b, html, 2000, plays(ids.slice(0, half))),
    part(b, html, 3000, plays(ids.slice(half))), part(b, html, 4000, menus)]);
  const [wRest, wLv, pl1, pl2, wMenu] = W4.map(x => x.walk), acts = { ...pl1.acts, ...pl2.acts }, sum = (x, y) => ({ total: x.total + y.total, broken: x.broken.concat(y.broken) });
  res.push(W.walkLine('every screen opens (walk ran)', sum(wRest, wLv)));
  res.push(W.walkLine('#6051 every building menu opens', wMenu));
  ok('self-check #6107: a building menu that does not open fails the check', wMenu.shut.broken.length === wMenu.total, `${wMenu.shut.broken.length} of ${wMenu.total}`);
  ok('self-check #6107: a tap in the ignore time of a new question is not counted as an answer, a later one is', wMenu.early === 'ignored' && wMenu.late === 'wrong', `${wMenu.early}, then ${wMenu.late}`);
  ok('#6051 the profile screen is walked to its last card', wMenu.asked === 2 && wMenu.card === 1, `${wMenu.asked} questions`);
  res.push(W.walkLine('#6051 every activity is played', sum(pl1, pl2)));
  const did = x => Object.values(acts).filter(a => a.includes(x)).length;
  ok('#6051 the walk answers right and wrong', did('wrong') > 70 && did('right') > 70, `a wrong answer in ${did('wrong')} activities, a right one in ${did('right')}, of ${ids.length}`);

  // pairs: every sent clip has one, and its nikud text gives exactly the sent text
  const pairs = [...new Map([own1, ...W4].flatMap(x => x.pairs).map(x => [JSON.stringify(x), x])).values()];
  const have = new Set(pairs.map(x => PG.idOf(PG.norm(x) || '')));
  const clips = [own1, ...W4].flatMap(x => x.clips);
  const lost = [...sentSet(clips), ...now].filter(x => !have.has(x));
  ok('every collected sentence has a pair (walk and static lists)', clips.length > 100 && pairs.length > 1000 && !lost.length, `${clips.length} clips, ${pairs.length} pairs, without a pair: ${lost.slice(0, 5).join(' | ')}`);
  const wrong = W4.flatMap(x => x.wrong).concat(await p.evaluate(L => window.__nikWrong(L), own1.pairs));
  const planted = await p.evaluate(() => window.__nikWrong([{ t: 'שלום', n: 'שָׁלוֹם' }, { t: 'שלום', n: 'יֶלֶד' }]));
  ok('self-check #6107: a pair that gives another text is found, a right one is not', planted.length === 1 && planted[0].includes('יֶלֶד'), planted.join());
  ok("each pair's nikud text gives exactly the sent text", !wrong.length, `${wrong.length}: ${wrong.slice(0, 5).join(' | ')}`);
  // #5765 every sentence with a digit or a Latin word (as the author wrote it) reached the voice in a spoken form
  const he = x => /^he-/.test(x.v || PG.GV), num = pairs.filter(x => /\d/.test(NK.unmark(x.n))).length, eng = pairs.filter(x => !he(x)).length;
  const mute = [...new Set(pairs.concat(clips).filter(x => he(x) && NK.unspoken(x.t)).map(x => x.t))];
  ok(`every number and Latin word has a spoken form (${num} clips with a number, ${eng} English clips)`, num > 50 && eng > 100 && !mute.length, `${mute.length} with no spoken form:\n  ` + mute.join('\n  '));
  const forms = [...new Set(pairs.concat(clips).filter(x => he(x) && NK.wrongNumber(x.t)).map(x => x.t))];
  ok('#6051 no number word in the wrong form', !forms.length, `${forms.length}:\n  ` + forms.join('\n  '));
  const said = bugs(pairs.concat(clips));
  ok('#6013 no clip says undefined, null or NaN, in any voice', !said.length, `${said.length}:\n  ` + said.join('\n  '));
  const cutBug = await p.evaluate(() => { window.__nikRaw.length = 0; window.__nikLog('עָשִׂינוּ הַמּוֹן undefined הַיּוֹם!', false, 'he-IL-Chirp3-HD-Kore', 0.9); return window.__nikPairs(); });
  ok('self-check #6013: a bug value cut out of a Hebrew line into an English clip is found', bugs(cutBug.filter(x => !he(x))).length === 1 && !bugs(cutBug.filter(he)).length, JSON.stringify(cutBug));
  const kept = await p.evaluate(() => { window.__nikRaw.length = 0; const q = 'שְׁנֵי ספרים'; const src = 'סְפָרִים אֲדֻמִּים'; window.__nikKeep('ספרים אדומים', src, '\u2064');
    window.__nikLog(q + '. ספרים אדומים', false, 'he-IL-Chirp3-HD-Kore', 0.9); return window.__nikPairs()[0]; });
  ok('a caller that stripped the nikud early still gives a pair with it', /[\u05B0-\u05BC]/.test(NK.unmark(kept.n).split('.')[1] || ''), NK.unmark(kept.n));
  /* #6700 one bare form from two nikud texts (a homograph): neither is put into a pair, also after the first one comes back; one text noted twice still is */
  const homo = await p.evaluate(() => {
    const n = src => {
      window.__nikRaw.length = 0;
      const key = src.replace(/<[^>]+>/g, ' ').replace(/[\u0591-\u05C7]/g, '').trim();
      window.__nikKeep(key, src, '\u2062');
      window.__nikLog(key, false, 'he-IL-Chirp3-HD-Kore', 0.9);
      return { key, pair: window.__nikPairs()[0].n };
    };
    n('צוּף'); n('צוֹף'); const two = n('צוּף');
    return { two, tagged: n('<b>גַּן</b>'), plain: n('גַּן') };
  });
  ok('#6700 a homograph gets no nikud in a pair', NK.unmark(homo.two.pair) === 'צוף', JSON.stringify(homo.two));
  ok('#6700 tagged and plain versions of one source share a key and keep their nikud',
    [homo.tagged, homo.plain].every(x => x.key === 'גן' && NK.unmark(x.pair) === 'גַּן'), JSON.stringify([homo.tagged, homo.plain]));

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
  ok('the baseline is empty: every sentence has full nikud or a voice-words.json entry (#5800)', !base.size, `${base.size}:\n  ` + [...base].slice(0, 40).join('\n  '));
  ok('no baseline line that no longer fails (remove it from tests/nikud-baseline.txt)', !fixed.length, `${fixed.length}:\n  ` + fixed.join('\n  '));
  L.finish('nikud', res);
})();
