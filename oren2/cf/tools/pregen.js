#!/usr/bin/env node
/* Create every game sentence in the Google voice IN ADVANCE, so the kid never waits for a new sentence.
   1. collect: runs the built game (oren2/index.html) in a headless browser with a fake Audio and records every
      text the game sends to /api/tts, while driving all screens and activities; plus a static pass over the finite
      data (worlds, intro, quests, words, sentences, stories), each through the page's own fullSpell, so the texts
      are exactly what the client sends. Random math questions are skipped (made on demand, then cached),
      except the math sentence set (#402: every question of the small math units).
   2. upload: POST /api/tts/pregen on the site, 15 texts per call, at most 15 new sentences a minute (Google quota),
      stops after 400 new sentences a day (Cloudflare KV free tier: 1000 writes/day, shared with family saves and the
      site's own queue of up to 300 a day) and hands the rest to the site's queue (/api/tts/queue).
      Resumable: state in ~/.cache/oren-pregen/ (done texts + today's count). Run it again tomorrow to continue.
   #5350 ends at once (no collect, no calls) when this build's sentences are all done, or the voice cap stopped a run of this build today.
   #5307 the collect is saved per screen size (collect.json): a cancelled or repeated run of the same build does not redo a finished part.
   #6118 a sentence the site did not answer for is tried once more, then queued; 5 failed calls in a row end the run; a failed collection step is
   counted and the build is not marked complete.
   #5760 the author's nikud text of every collected sentence is kept next to it (nikud.js), on this machine only: never uploaded.
   Usage:  node oren2/cf/tools/pregen.js              collect + upload to https://oren-game.pages.dev
           node oren2/cf/tools/pregen.js --collect    collect only (prints count)      --upload  upload last list only
           SITE=https://... node oren2/cf/tools/pregen.js                                                           */
const path = require('path'), fs = require('fs'), os = require('os');
if (require.main === module && process.env.HTTPS_PROXY && !process.env.NODE_USE_ENV_PROXY) {   // Node's fetch reads the proxy only with this flag
  const c = require('child_process').spawn(process.execPath, process.argv.slice(1), { stdio: 'inherit', env: { ...process.env, NODE_USE_ENV_PROXY: '1' } });
  for (const sig of ['SIGINT', 'SIGTERM']) process.on(sig, () => c.kill(sig));
  c.on('exit', code => process.exit(code == null ? 1 : code)); return;
}
const ROOT = path.resolve(__dirname, '..', '..');                  // oren2/
const SITE = (process.env.SITE || 'https://oren-game.pages.dev').replace(/\/$/, '');
const DIR = path.join(os.homedir(), '.cache', 'oren-pregen'); if (require.main === module) fs.mkdirSync(DIR, { recursive: true });
const LIST = path.join(DIR, 'said.json'), STATE = path.join(DIR, 'state.json'), KIND = path.join(DIR, 'said.kind');   // #791 said.kind: 'real' | 'dummy' (the name in said.json)
const KN = require('./kidname.js'), NK = require('./nikud.js');
const { sid, errLine } = require('./shortid.js');
/* #5770 CI output holds counts and short ids only: of a site answer just its numbers, of a per-sentence result just its known codes */
const nums = o => JSON.stringify(Object.fromEntries(Object.entries(o || {}).filter(([, v]) => typeof v === 'number')));
const CODE = /^(budget|bad voice|cap|counter|full|google \d{3})$/;
const DAY_MAX = 400, PER_MIN = 15, BATCH = 4;   // staging also checks the live and pending indexes on D1
/* a sentence: plain text = game voice (Kore 0.9), else {t,v,r} (e.g. English: Despina 0.85) */
const GV = 'he-IL-Chirp3-HD-Kore', GR = 0.9;
const txt = x => typeof x === 'string' ? x : x.t, idOf = x => typeof x === 'string' ? x : x.v + '|' + x.r + '|' + x.t;
const norm = x => { if (!x) return null; const o = typeof x === 'string' ? { t: x } : x; const t = String(o.t || '').slice(0, 400).trim(); if (!t) return null;
  const v = o.v || GV, r = +o.r || GR; return v === GV && r === GR ? t : { t, v, r }; };
/* #5772 the voice routes need a key: VOICE_KEY, made by voicekey.js in the deploy. Refused = stop with an error, never the wait-and-retry loop */
const HD = () => ({ 'content-type': 'application/json', ...(process.env.VOICE_KEY ? { 'x-voice-key': process.env.VOICE_KEY } : {}) });
class NoKey extends Error { constructor(u) { super('the site refused ' + u + ': no valid voice key (VOICE_KEY, made by cf/tools/voicekey.js)'); } }
const post = async (u, body) => {
  const r = await fetch(SITE + u, { method: 'POST', headers: HD(), body: JSON.stringify(body) });
  if (r.status === 401) throw new NoKey(u);
  if (!r.ok) throw new Error('HTTP ' + r.status);
  return r.json();
};
const sleep = ms => new Promise(r => setTimeout(r, ms));
const arg = a => process.argv.includes(a);
/* #994 the daily 400 go to what the kid meets first: tiers in play order (home + daily path, then the journey, then the city and arcade,
   then the static lists), each text once, at its earliest tier. Order only, no play data. */
const prioritise = tiers => { const seen = new Set(), out = []; for (const t of tiers) for (const x of t) { const c = norm(x); if (c && !seen.has(idOf(c))) { seen.add(idOf(c)); out.push(c); } } return out; };

/* a pure-data array literal from a file: const NAME=[ ... ]; (#791: the BUILT page index.html, so the kid's name is filled in) */
function literal(file, name) {
  const s = fs.readFileSync(path.join(ROOT, file), 'utf8'); const i = s.indexOf('const ' + name + '=['); if (i < 0) return [];
  let j = s.indexOf('[', i), d = 0, q = null;
  for (let k = j; k < s.length; k++) { const c = s[k];
    if (q) { if (c === '\\') k++; else if (c === q) q = null; continue; }
    if (c === "'" || c === '"' || c === '`') q = c; else if (c === '[') d++; else if (c === ']' && --d === 0) {
      try { return new Function('return ' + s.slice(j, k + 1))(); } catch (e) { console.log('skip', name, e.name); return []; } } }
  return [];
}

/* random math questions (new numbers every time) are skipped: made on first use, then cached */
const RANDOM = /שווה כמה|כמה שווה|ועוד כמה|כמה כפול|פותרים במאונך|^מה השעה\?|קטן, שווה, גדול$|^\d+ \? \d+|בבוקר, ועוד \d+|(התשובה|זריקה|לשחות)\. \d|חילק \d+|^‎?\d+ : \?|המבלבל חטף|בבוקר, ועוד|בכל שורה יש .* שורות\?|שווה בשווה ל|כמה עגולים ציי?רת\?$/;   /* #416: the story word problems (numbers said as words); the draw paper task */
/* static pass: finite data through the client's own text path (fullSpell, then the same 400-char parts, #401); runs in the page.
   D = data(): { SENT, STORIES, INTRO } (literal() of the built index.html) + NAMED. Also used by tests/voice-audit.test.js (#406). */
/* #791 the sentences with the kid's name that only this tool says (the source holds tokens; filled from the KID_NAME secret, else the dummy) */
const NAMED = ['{{KID_NAME_NIKUD}}, אַתָּה אַלּוּף הַחֶשְׁבּוֹן שֶׁל אֶרֶץ הַבְּלוֹקִים!', 'זְמַן לָנוּחַ. כָּל הַכָּבוֹד הַיּוֹם, {{KID_NAME_NIKUD}}! נִתְרָאֶה מָחָר.', 'הַזְּמַן שֶׁל הַיּוֹם נִגְמַר. כָּל הַכָּבוֹד הַיּוֹם, {{KID_NAME_NIKUD}}! נִתְרָאֶה מָחָר.'];
/* the data STATIC reads: the built page's lists + NAMED (also tests/voice-audit.test.js); env = where the KID_NAME secret is */
const data = (env = process.env) => { const f = KN.forms(env).forms;
  return { SENT: literal('index.html', 'SENT'), STORIES: literal('index.html', 'STORIES'), INTRO: literal('index.html', 'INTRO'), NAMED: NAMED.map(x => KN.fill(x, f)) }; };
/* #791: an upload only from a real-name build with the secret (a dummy build would fill the voice store with the dummy name) */
const realOk = (env = process.env) => { try { return KN.buildKind() === 'real' && KN.forms(env).kind === 'real'; } catch (e) { return false; } };
const STATIC = D => { const O = window.OREN, T = window.TAL, out = [], sp = s => String(s).replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim();
  const log = (s, v = 'he-IL-Chirp3-HD-Kore', r = 0.9, en = false) => window.__nikLog && window.__nikLog(s, en, v, r);   // #5760 the text before it is spelled
  /* #5765 a Latin word inside a Hebrew line is a clip in the English voice (older pages may lack __partEn) */
  const cut = (s, v) => window.__ttsParts(window.__fullSpell(s)).map(t => window.__partEn && window.__partEn(t) ? { t, v: 'en-US-Chirp3-HD-Despina', r: 0.85 } : v ? { t, v, r: 0.9 } : t);
  const add = s => { if (s && /[א-ת]/.test(s)) { log(s); out.push(...cut(s)); } };   // #401: the same parts the game asks for
  (D.INTRO || []).forEach(x => add(x[1])); add((D.NAMED || [])[0]);
  O.WORLDS.forEach(w => { (w.intro || []).forEach(add); (w.outro || []).forEach(add); add(w.say); });
  (T.TOG || []).forEach(a => add(sp(typeof a.kid === 'function' ? a.kid('') : a.kid))); Object.values(T.RW || {}).forEach(r => add(sp(r.t))); (T.ASK || []).forEach(a => add(sp(a.t)));
  (T.WORDS || []).forEach(w => add(sp(w.w)));
  /* English words and letters (eng-word, eng-listen, eng-letter) in the English game voice */
  (T.WORDS || []).filter(w => w.en).forEach(w => [w.en, w.en[0].toUpperCase() + '. ' + w.en].forEach(t => log(sp(t), 'en-US-Chirp3-HD-Despina', 0.85, true) || window.__ttsParts(sp(t)).forEach(t => out.push({ t, v: 'en-US-Chirp3-HD-Despina', r: 0.85 }))));
  [(D.NAMED || [])[1], (D.NAMED || [])[2], 'עוֹד דַּקָּה אַחַת לְסִיּוּם הַיּוֹם', 'עָצַרְנוּ לְרֶגַע.', 'עָצַרְנוּ לְרֶגַע. אַבָּא אוֹ אִמָּא יַמְשִׁיכוּ אִתְּךָ.', ...[2, 3, 4, 5].map(n => `עוֹד ${n} דַּקּוֹת לְסִיּוּם הַיּוֹם`)].forEach(add);
  (D.SENT || []).forEach(s => { add(s[0]); add(s[1]); });
  (D.STORIES || []).forEach(st => { add(st.t); st.s.forEach(add); st.q.forEach(q => add(q[0])); });
  /* the content packs: their own lists of what they say */
  const W = window, tryf = f => { try { f(); } catch (e) { (W.__failed = W.__failed || []).push('list ' + (String(f).match(/\b(?:W|T|window\.OREN)\.\w+/) || ['?'])[0]); } };   // #6118 a broken list is counted
  tryf(() => (T.STORIES || []).forEach(st => { add(st.t); st.s.forEach(add); st.q.forEach(q => add(q[0])); }));
  tryf(() => W.READBANK2.speakList().forEach(add));
  tryf(() => T.storyWordList().forEach(add));   /* #420: a word tapped in a story is said alone; the "words we will meet" card */
  tryf(() => W.GAPS.speakList().forEach(add));   /* rhymes (#419) */
  tryf(() => W.CHESS.speakList().forEach(s => add(sp(s))));   /* #2466 the start line of a game against the friend */
  tryf(() => W.EXPLORE2.kidTexts().forEach(s => add(sp(s))));
  tryf(() => { const fv = new Set(W.FRIEND.voiceList ? W.FRIEND.voiceList() : []); W.FRIEND.speakList().filter(s => !fv.has(s)).forEach(s => add(sp(s))); });   /* #53 the friend's own lines: below, in his voice */
  tryf(() => W.FRIEND.voiceList().forEach(s => { s = sp(s); if (/[א-ת]/.test(s)) { log(s, W.FRIEND.VOICE); out.push(...cut(s, W.FRIEND.VOICE)); } }));   /* #53 the friend's own voice */
  tryf(() => W.OREN.WARD_SAY.forEach(s => add(sp(s))));   /* the wardrobe lines (#662) */
  tryf(() => (window.OREN.friendTexts()).forEach(s => add(sp(s))));   /* #661 the friend's names, ages and lock hints */
  tryf(() => window.OREN.FNAME.forEach(n => window.OREN.FAGE.forEach(a => add(sp(n + ', גִּיל ' + a[1])))));
  tryf(() => W.TRIO.lines().forEach(({ t, v }) => { const s = sp(t); if (/[א-ת]/.test(s)) { log(s, v); out.push(...cut(s, v)); } }));   /* #1558 the block trio: each in its own voice */
  tryf(() => W.BW.speakList().forEach(s => add(sp(s))));   /* the building world (#64) */
  tryf(() => W.HELP.allTexts().forEach(s => add(sp(s))));
  tryf(() => W.LESSONS.speakList().forEach(s => add(sp(s))));
  tryf(() => W.HEALTH.remTexts().forEach(add));
  tryf(() => W.PDAY.speakList().forEach(add));   /* the parent's skip / new day (#648) */
  tryf(() => T.hideList().forEach(add));   /* #1008 'What is hiding?': the name of each hidden picture, said when it is whole */
  tryf(() => T.choiceList().forEach(add));   /* #266 choice screens: each opening and each choice is its own clip */
  tryf(() => W.ENGLISH2.speakList().forEach(t => { t = sp(t); if (/[א-ת]/.test(t)) add(t); else if (t) [0.85, 0.7].forEach(r => log(t, 'en-US-Chirp3-HD-Despina', r, true)), window.__ttsParts(t).forEach(t => out.push({ t, v: 'en-US-Chirp3-HD-Despina', r: 0.85 }, { t, v: 'en-US-Chirp3-HD-Despina', r: 0.7 })); }));   /* r 0.7: the slow replay, a second tap on the speaker (#425) */
  return out; };

// Runs in the page, like STATIC. A failed start must leave the rest of the levels collectable.
async function startLevels() {
  const O = window.OREN, G = window.__oren4;
  for (const lv of O.ALLLV) {
    try {
      if (lv.type === 'learn') {
        delete O.save.seen[lv.u.id];
        O.startLevel(lv);
      } else {
        G.playLevel(lv);
      }
    } catch (e) {
      (window.__failed = window.__failed || []).push('level ' + lv.id);
    }
    await new Promise(r => setTimeout(r, 80));
    window.__sweep();
  }
}

/* #5307 save each successful part as soon as it ends. Return failed parts too, so this run can report their failures. */
async function collectParts(key, names, run) {
  const file = path.join(DIR, 'collect.json'); let saved = {};
  if (key) try { saved = JSON.parse(fs.readFileSync(file, 'utf8')); } catch (e) {}
  if (saved.key !== key || !saved.parts) saved = { key, parts: {} };
  const parts = [];
  for (const n of names) {
    if (saved.parts[n]) {
      console.log('collect part', n, ': saved by an earlier run of this build');
      parts.push(saved.parts[n]);
      continue;
    }
    const part = await run(n);
    parts.push(part);
    if (key && !part.failed?.length) {
      saved.parts[n] = part;
      fs.mkdirSync(DIR, { recursive: true });
      fs.writeFileSync(file, JSON.stringify(saved));
    }
  }
  return parts;
}

/* the last step of one collected part. #402 the math sentence set: every question of the small math units, through the same text path (kept past the random filter).
   #5760 then the nikud pairs (not in collect.json: that folder is uploaded): an extra, so a failure there only warns (counts and error type, no text) and the collect goes on */
async function mathsAndPairs(p, key) {
  const maths = await p.evaluate(() => window.OREN.mathSpeechList().flatMap(s => { window.__nikLog(s, false, 'he-IL-Chirp3-HD-Kore', 0.9); return window.__ttsParts(window.__fullSpell(s)); }));
  try { const pairs = await p.evaluate(() => window.__nikPairs());
    if (pairs.length) NK.keep(NK.DIR, key || buildKey(), pairs, x => idOf(norm(x) || ''));
    else console.log('warning: nikud pairs: 0 found, none kept for this part');
  } catch (e) { console.log('warning: nikud pairs not kept for this part:', [e && e.name || 'error', e && e.code].filter(Boolean).join(' ')); }
  return maths;
}

/* #6118 one collection step: a throw or a timeout never ends the collect, but its name (ev.at) goes into `failed`: a short list must not mark the build complete */
function stepper(p, failed) {
  const run = (f, ms = 8000) => Promise.race([p.evaluate(f), sleep(ms).then(() => { throw new Error('slow'); })]);
  const ev = async (f, w = 400, ms) => { const at = ev.at; try { await run(f, ms); } catch (e) { failed.add(at); } await sleep(w);
    if (w >= 200) try { await run(() => window.__sweep()); } catch (e) { failed.add(at); } };
  ev.at = 'start'; ev.run = run; return ev;
}
const VIEWS = { desktop: { viewport: { width: 1366, height: 768 } }, phone: { viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true } };
async function collect(key) {
  const { chromium } = require('playwright');
  const page = path.join(os.tmpdir(), 'oren-pregen-page.html');
  fs.writeFileSync(page, '<!doctype html><html lang="he" dir="rtl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"></head><body>' + fs.readFileSync(path.join(ROOT, 'index.html'), 'utf8') + '</body></html>');
  const DATA = data();
  const SAID = new Map(), MATHS = new Map(), TIER = [[], [], [], []]; let b;
  const parts = await collectParts(key, Object.keys(VIEWS), async name => {
    b = b || await chromium.launch(); const vp = VIEWS[name], tier = [[], [], [], []];
    const ctx = await b.newContext(vp);
    await ctx.addInitScript(NK.PAGE);
    await ctx.addInitScript(() => { window.__noFamily = true; try { localStorage.clear(); } catch (e) {} window.__said = [];
      window.Audio = function (u) { if (u && u.startsWith('/api/tts?')) { const q = new URLSearchParams(u.split('?')[1]); window.__said.push({ t: q.get('t'), v: q.get('v'), r: +q.get('r') }); }
        const a = { play: () => { setTimeout(() => { a.onplaying && a.onplaying(); a.onended && a.onended(); }, 5); return Promise.resolve(); }, pause() {}, addEventListener() {} }; return a; };
      setInterval(() => { if (window.__gv) window.__gv.ok = true; }, 50);
      /* press every "read to me" on the screen: the HUD 🔊, the dialog 🔊 and each small 🔊 of the reading helper */
      window.__sweep = () => { for (const s of ['#btnSay', '#dSay']) { const x = document.querySelector(s); if (x && x.offsetParent) x.click(); }
        document.querySelectorAll('.rdb').forEach(x => { if (x.offsetParent) x.click(); }); }; });
    const p = await ctx.newPage(); await p.goto('file://' + page); await p.waitForFunction(() => window.TAL && window.TAL.S, null, { timeout: 20000 }); await sleep(800);
    const T0 = Date.now(), log = m => console.log(`  [${Math.round((Date.now() - T0) / 1000)}s] ${m}`);
    const failed = new Set(), ev = stepper(p, failed), run = ev.run;
    const prep = `(()=>{const O=window.OREN,T=window.TAL;O.save.story.intro=1;O.save.gems=120;T.S().prof={an:'dragon',col:'#8e6fd1',love:'code'};})()`;
    await ev(prep); await ev(`window.OREN.showMap()`);
    await ev(`(()=>{window.TAL.S().prof=null;window.TAL.profile(window.OREN.showMap);})()`); await ev(prep);
    ev.at = 'home';
    // home: first-time tour, the level map (#677), something else, the path, the story ending, the together suggestion
    for (let d = 0; d < 3; d++) {
      await ev(`(()=>{const T=window.TAL;T.S().coach={};delete T.S().daily;window.OREN.showMap();})()`, 1500);
      await ev(`(async()=>{for(let i=0;i<16;i++){const t=document.querySelector('.tour');if(!t)break;t.click();await new Promise(r=>setTimeout(r,300));}})()`, 300, 10000);
      await ev(`window.TAL.otherDay()`, 300);
      await ev(`(()=>{const T=window.TAL,O=window.OREN;O.showMap();const g=T.GROUPS.filter(x=>T.dailyPool().some(a=>x.ids.includes(T.ACT[a].b.id)));if(g.length)T.chooseDay(g[${d}%g.length].id,null,1);O.showMap();})()`, 300);
      await ev(`(()=>{const d=window.TAL.dailyEnsure();d.done=d.done.map(()=>1);d.claimed=0;d.sg=0;d.t=d.t.filter(x=>!/^tog:/.test(x));d.done=d.t.map(()=>1);window.OREN.showMap();})()`, 300);
      await ev(`document.querySelector('#sHome .bigbtn.huge')&&document.querySelector('#sHome .bigbtn.huge').click()`, 300);
      await ev(`(()=>{const b=document.querySelector('#ov .bigbtn');b&&b.click();})()`, 300);
      await ev(`(()=>{document.querySelector('#ov').hidden=true;window.TAL.S().daily.claimed=1;window.OREN.showMap();})()`, 300); }
    tier[0].push(...await p.evaluate(() => window.__said.slice())); log('home done');
    // journey: worlds and every level start
    ev.at = 'journey';
    await ev(`(async()=>{const O=window.OREN;O.save.story={intro:1};for(const w of O.WORLDS){O.showWorld(w);await new Promise(r=>setTimeout(r,150));window.__sweep();document.querySelector('#dlg').hidden=true;}})()`, 500, 60000);
    await ev(startLevels, 1500, 90000);   // #6118 wait for the loop itself (8 s was always too short, so it counted as failed)
    await ev(`window.OREN.showJourney()`, 1500); await ev(`window.OREN.kingdom()`, 1500); await ev(`window.OREN.studio(false)`);
    tier[1].push(...await p.evaluate(() => window.__said.slice())); log('journey done');
    // city: hub, groups, buildings, every activity a few times (answers right; each new question is read)
    ev.at = 'city';
    await ev(`window.TAL.openHub()`, 1500); for (let g = 0; g < 4; g++) await ev(`window.TAL.openGroup(window.TAL.GROUPS[${g}])`);
    const acts = await p.evaluate(() => window.TAL.BUILD.flatMap(b => [['B', b.id], ...b.acts.map(a => ['A', a.id])]));
    for (const [k, id] of acts) {
      ev.at = (k === 'B' ? 'building ' : 'activity ') + id;
      if (k === 'B') { log('building ' + id); await ev(`window.TAL.openBuilding(window.TAL.BUILD.find(b=>b.id==='${id}'))`, 250); continue; }
      for (let rep = 0; rep < (vp.isMobile ? 1 : 3); rep++) {
        await ev(`(()=>{document.querySelector('#ov').hidden=true;const a=window.TAL.ACT['${id}'];if(!a.avail||a.avail())a.run(()=>{});})()`, 300);
        for (let k2 = 0; k2 < 40; k2++) {
          await ev(`(()=>{window.__sweep();const q=window.__quiz;if(q&&q.wrap.isConnected){const c=q.wrap.querySelector('.chs');if(c&&c.children[q.ans]){window.__fast=true;c.children[q.ans].click();window.__fast=false;}return;}
            const b=[...document.querySelectorAll('#sTal .bigbtn,#sTal .chb,#sTal .actc')].filter(x=>!x.disabled&&x.offsetParent);if(b.length)b[Math.floor(Math.random()*b.length)].click();})()`, 150);
          if (await run(() => !document.querySelector('#ov').hidden).catch(() => false)) { await ev(`window.__sweep()`, 100); break; } } } }
    log('city done');
    // arcade and other kid lines
    ev.at = 'arcade';
    await ev(`(()=>{document.querySelector('#ov').hidden=true;window.TAL_arcade(()=>{});})()`, 1500);
    for (const g of ['balloon', 'soccer', 'basket', 'swim', 'mole', 'frog']) { await ev(`(()=>{window.TAL_arcade(()=>{});window.__arc.start('${g}');})()`, 1200); await ev(`window.__arc.finish(9)`, 300); }
    ev.at = 'parent';
    await ev(`window.TAL.callParents('כְּדֵי לִקְרֹא בְּקוֹל צָרִיךְ אִשּׁוּר שֶׁל הוֹרֶה לַמִּיקְרוֹפוֹן.')`); await ev(`window.TAL.breakTime&&window.TAL.breakTime()`);
    await ev(`(()=>{window.TAL.parentPanel('voice');const b=[...document.querySelectorAll('#sPar button')].find(x=>/השמיעו|דוגמה/.test(x.textContent));b&&b.click();})()`, 300);
    const stat = await p.evaluate(STATIC, DATA); tier[2] = await p.evaluate(() => window.__said); tier[3] = stat;
    const maths = await mathsAndPairs(p, key);
    (await p.evaluate(() => window.__failed || [])).forEach(x => failed.add(x));
    await ctx.close(); return { tier, maths, failed: [...failed] }; });
  const failed = [...new Set(parts.flatMap(x => x.failed || []))];
  for (const { tier, maths } of parts) { tier.forEach((t, i) => TIER[i].push(...t));
    tier[2].concat(tier[3]).forEach(x => { const c = norm(x); if (c) SAID.set(idOf(c), c); });
    maths.forEach(x => { const c = norm(x); if (c) MATHS.set(idOf(c), c); });
    console.log('collected', SAID.size, 'so far'); }
  if (b) await b.close(); const MATH = [...MATHS.values()].filter(x => !SAID.has(idOf(x)) || RANDOM.test(txt(x)));
  const keep = new Set([...SAID.keys(), ...MATH.map(idOf)]);
  const L = prioritise([...TIER, [...SAID.values()], MATH]).filter(x => keep.has(idOf(x)) && (!RANDOM.test(txt(x)) || MATHS.has(idOf(x)))); fs.writeFileSync(LIST, JSON.stringify(L));
  fs.writeFileSync(KIND, realOk() ? 'real' : 'dummy');
  console.log('sentences', L.length, 'chars', L.reduce((a, x) => a + txt(x).length, 0), '→', LIST); return { list: L, failed };
}

/* #3903 a stop on the monthly voice cap must not end green: the FIRST stop of a month writes an ::error annotation + the job summary (the step stays
   green on purpose: a red pregen check on main would make main_red.py file a P0 and start a worker for an owner-only cap), and remembers the month in state.json (saved on every run, restored by the workflow's cache);
   later runs the same month print no annotation (one alarm per month). #6118 a failed counter read ('counter') never comes here: it is no cap. The month key is the same slice as in voicemissing.js. voicemissing.js (the report step after pregen) reads st.capMonth into the
   'voice-missing' commit status, which the dashboard and the night report show. No cap = nothing here runs. */
const capAlarm = (st, save, used, cap, why = 'cap', key = '') => {
  const day = new Date().toISOString().slice(0, 10), month = day.slice(0, 7);
  st.capDay = day; st.capKey = key;
  if (st.capMonth === month) { save(); return; }
  st.capMonth = month; save();
  const msg = why === '403' ? 'Google text-to-speech answered 403 (the API is switched off, e.g. by the 1 USD budget block, #3990): new sentences have NO sound until it is switched on again'
    : `monthly voice cap reached (${used}/${cap}): new sentences have NO sound until the cap is raised (TTS_CAP, #3870) or the month turns`;
  console.log('::error title=Voice pregen stopped on the ' + (why === '403' ? 'Google 403' : 'monthly cap') + '::' + msg); 
  if (process.env.GITHUB_STEP_SUMMARY) try { fs.appendFileSync(process.env.GITHUB_STEP_SUMMARY, `### Voice pregen: ALARM\n${msg}\n`); } catch (e) {}
};

/* #815 an empty cache (the first run in a new repo: Actions caches do not move between repos) checks every sentence with the
   site; a sentence already stored there answers 'hit' = done, no recording, no daily count, no wait */
/* #5350 the early end. key = the built page + this script: the same key = the same page; only random extras can differ, so a run that finished it is enough.
   A cap stop ends the same day's runs of the same build only (#5307: a new build is still collected, so its lists are fresh): the next day asks the site again (the cap may be raised, the API switched on). */
const buildKey = () => require('crypto').createHash('sha256').update(fs.readFileSync(path.join(ROOT, 'index.html'))).update(fs.readFileSync(__filename)).digest('hex');
const earlyEnd = (st, key, now = new Date()) => { const day = now.toISOString().slice(0, 10);
  if (st.capMonth === day.slice(0, 7) && st.capDay === day && st.capKey === key) return 'the voice cap stopped a run today';
  return key && st.complete === key ? 'all clips were recorded (same build as the last complete run)' : ''; };
const readState = () => { try { return JSON.parse(fs.readFileSync(STATE, 'utf8')); } catch (e) { return {}; } };

/* #6118 a call that fails FAIL_MAX times in a row ends the run (the next run goes on from the saved state); a text with no answer or a Google error
   is tried once more at the end, then handed to the site's queue; failed = how many collection steps failed (the list can be short: never complete) */
const FAIL_MAX = 5, NEVER = /^(bad voice|google 400)$/;   // NEVER: no later call can make it
async function upload(L, key, failed = 0) {
  fs.mkdirSync(DIR, { recursive: true });
  const st = readState();
  const today = new Date().toISOString().slice(0, 10); if (st.day !== today) { st.day = today; st.newToday = 0; } st.done = st.done || {};
  const save = () => fs.writeFileSync(STATE, JSON.stringify(st));
  const never = new Set(), missing = () => L.filter(x => !st.done[idOf(x)]), left = () => missing().filter(x => !never.has(idOf(x)));
  const todo = left(); let made = 0, chars = 0, hits = 0, pending = 0, used = '?', fails = 0;
  const handOff = async why => { save(); const rest = left(); let q = null;
    if (rest.length) try { q = await post('/api/tts/queue', rest); } catch (e) { if (e instanceof NoKey) throw e; console.log('queue hand-off failed:', e.name); }
    console.log(`${why} (${st.newToday} new today). ${missing().length} of ${L.length} sentences still missing` + (q ? `, ${rest.length} handed to the site's queue (made automatically while the game is used): ${nums(q)}` : '')); };
  try { console.log('download list:', nums(await post('/api/tts/list', L))); } catch (e) { if (e instanceof NoKey) throw e; console.log('list upload failed:', e.name); }
  console.log(`site ${SITE} · to check ${todo.length} of ${L.length} · new today so far ${st.newToday}/${DAY_MAX}`);
  for (let pass = 0, list = todo; pass < 2 && list.length; pass++, list = left()) {
    if (pass) console.log(`trying ${list.length} sentences without a recording once more`);
    for (let i = 0; i < list.length;) {
      if (st.newToday + BATCH > DAY_MAX) return handOff('daily limit reached');
      const part = list.slice(i, i + BATCH); let j, status = 0;
      try { const r = await fetch(SITE + '/api/tts/pregen', { method: 'POST', headers: HD(), body: JSON.stringify({ texts: part }) });
        if (r.status === 401) throw new NoKey('/api/tts/pregen'); status = r.status; j = await r.json(); if (!r.ok || !j.ok) throw new Error(); }
      catch (e) {
        if (e instanceof NoKey) throw e;
        if (++fails >= FAIL_MAX) { save(); console.log(`::warning title=Voice pregen stopped::the site failed ${fails} calls in a row (${status || e.name}): ${missing().length} of ${L.length} sentences still missing, the next run goes on`); return; }
        console.log('call failed:', status || e.name, '— waiting a minute'); await sleep(60000); continue; }
      fails = 0;
      let n = 0; j.res.forEach((x, k) => { const id = idOf(part[k]); if (['hit', 'new', 'staged', 'pending', 'empty'].includes(x)) st.done[id] = 1; else if (NEVER.test(x)) never.add(id);
        if (x === 'pending' || x === 'staged') pending++;
        if (x === 'new' || x === 'staged') { n++; chars += txt(part[k]).length; } if (x === 'hit') hits++; });
      made += n; st.newToday += n; used = +j.used; i += BATCH; save();
      const bad = j.res.filter(x => !['hit', 'new', 'staged', 'pending', 'empty'].includes(x)), none = part.length - j.res.length;
      console.log(`${Math.min(i, list.length)}/${list.length} checked · new ${made} (${chars} chars) · live ${hits} · awaiting review ${pending} · month ${used}/${+j.cap}${none > 0 ? ` · no answer ${none}` : ''}${bad.length ? ` · problems ${bad.length}: ` + j.res.map((x, k) => bad.includes(x) ? sid(txt(part[k])) + ' ' + (CODE.test(x) ? x : 'other') : '').filter(Boolean).join(', ') : ''}`);
      if (bad.includes('full')) { console.log('the voice store is full (#5789): no new sentences; stopping.'); return; }
      if (bad.includes('google 403')) { console.log('google 403 (API off); stopping.'); capAlarm(st, save, used, +j.cap, '403', key); return; }   // #4295 a 403 is a stop like the cap (no sleep loop), one alarm a month
      if (bad.includes('cap')) { console.log('monthly cap reached; stopping.'); capAlarm(st, save, used, +j.cap, 'cap', key); return; }
      if (bad.includes('counter')) { console.log('::warning title=Voice pregen stopped::the site cannot read its character counter (#3870), so it makes nothing; stopping, the next run asks again.'); return; }   // #6118 no cap: capMonth stays unset, a later real cap still alarms
      if (bad.includes('budget')) return handOff('the site\'s daily voice budget is used');
      if (n || bad.length) await sleep(Math.ceil((n + bad.length) * 60000 / PER_MIN));   // ≤15 Google requests a minute
    }
  }
  if (missing().length) return handOff(`end of the run, new now ${made} (${chars} chars)`);
  if (failed) { console.log(`the ${L.length} collected sentences are recorded, but ${failed} collection steps failed: the list can be short, this build is not marked complete. new now ${made} (${chars} chars), new today ${st.newToday}.`); return; }
  if (key) { st.complete = key; save(); }
  console.log(`done: all ${L.length} sentences are recorded. ${pending} found awaiting review this run. new now ${made} (${chars} chars), new today ${st.newToday}.`);
}

/* #5307 the whole run (the early end, collect, upload); collectFn is replaced by tests */
async function main(collectFn = collect) {
  const key = arg('--collect') || arg('--upload') ? '' : buildKey();   // a stale or unsent list never marks a build complete
  const end = key && earlyEnd(readState(), key); if (end) { console.log('pregen: nothing to do: ' + end); return; }
  const { list, failed } = arg('--upload') ? { list: JSON.parse(fs.readFileSync(LIST, 'utf8')), failed: [] } : await collectFn(key);
  if (failed.length) console.log(`::warning title=Voice pregen list can be short::${failed.length} collection steps failed: ${failed.join(', ')}`);
  if (!arg('--collect')) await upload(list, key, failed.length);
}

module.exports = { main, buildKey, collectParts, stepper, mathsAndPairs, prioritise, STATIC, startLevels, RANDOM, literal, norm, idOf, txt, GV, GR, NAMED, data, realOk, KIND, upload, STATE, earlyEnd };
if (require.main === module) (async () => {
  /* #791: a dummy build (or no secret) never uploads: one line, before any network call; --collect alone stays allowed */
  if (!arg('--collect') && (!realOk() || (arg('--upload') && (fs.existsSync(KIND) ? fs.readFileSync(KIND, 'utf8') : '') !== 'real'))) { console.log('pregen ' + KN.REFUSE); process.exit(1); }
  await main();
})().catch(e => { console.error(e instanceof NoKey ? e.message : errLine(e)); process.exit(1); });
