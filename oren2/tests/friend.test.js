// The friend on activity screens (#53 coaching): on a right answer a fixed sound + a line naming what he did, on a mistake it hands
// over to the help button, one sentence on what to do the first time in a new kind of task, its own voice, fixed sounds/lines per
// event, lines of its own at most one per 30 s and never over another voice; says the word a picture stands for, never covers the answers; the day's path strip in the top bar,
// the story line at the start / end of each step, and the two clear choices when the whole day is done.
const L = require('./lib');
const { chromium } = require('playwright'); const sleep = L.sleep;
const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
const NIK = /[ְ-ׇּׁׂ]/, HEB = /[א-ת]/;
(async () => {
  const b = await chromium.launch(); const ctx = await b.newContext(L.VIEWPORT); await L.fixedClock(ctx); /* #2661 */
  await ctx.addInitScript(() => { try { localStorage.clear(); } catch (e) {} window.__fast = true; window.__noFamily = true;
    const fake = { log: [], speaking: false, speak(u) {
      this.log.push(u.text);
      if (this.sentences) this.sentences.push({ text: u.text, sentence: window.__sq.cur?.t });
    }, cancel() {}, getVoices() { return []; }, onvoiceschanged: null, addEventListener() {} };
    Object.defineProperty(window, 'speechSynthesis', { value: fake, configurable: true }); });
  const p = await ctx.newPage(); const errs = []; p.on('pageerror', e => errs.push(e.message)); await p.goto(L.URL); await L.noCoach(p);
  if (!await p.evaluate(() => !!window.FRIEND)) { await p.addStyleTag({ path: L.ROOT + '/friend.css' }); await p.addScriptTag({ path: L.ROOT + '/friend.js' }); }
  await p.evaluate(() => { const O = window.OREN, T = window.TAL; O.save.story.intro = 1; T.S().prof = { an: 'cat', col: '#3a8fc4', love: 'art' }; O.showMap(); });
  await sleep(300);
  // --- the lines ---
  const lines = await p.evaluate(() => window.FRIEND.speakList());
  const bad = lines.filter(t => HEB.test(t) && !NIK.test(t));
  ok('friend lines: all with nikud', lines.length >= 40 && !bad.length, bad.join(' | '));
  const FX = await p.evaluate(() => { const F = window.FRIEND; return { voice: F.VOICE, ev: Object.fromEntries(Object.entries(F.EVENTS).map(([k, e]) => [k, e.line])), kinds: F.KINDS.map(k => [k.k, k.intro, k.ok]), vl: F.voiceList(), sl: F.speakList(), help: F.HELPTAP, hint: F.react.lines.hint }; });
  ok('#53 at most 5 events, each with a fixed line and sound', Object.keys(FX.ev).length <= 5 && ['right', 'wrong', 'newtype', 'done', 'streak'].every(k => FX.ev[k]), JSON.stringify(FX.ev));
  ok('#53 every kind of task: one short sentence on what to do + a specific praise, nikud, in the friend-voice list', FX.kinds.length >= 10 && FX.kinds.every(([, a, b]) => NIK.test(a) && NIK.test(b) && a.split(' ').length <= 9 && FX.vl.includes(a) && FX.vl.includes(b)), JSON.stringify(FX.kinds.filter(([, a, b]) => !(NIK.test(a) && NIK.test(b)))));
  ok('#53 the friend has its own Google Chirp3-HD Hebrew voice, not the narrator\'s', /^he-IL-Chirp3-HD-[A-Za-z]+$/.test(FX.voice) && FX.voice !== 'he-IL-Chirp3-HD-Kore', FX.voice);
  ok('#53 one wording for the help button: the wrong-answer line and the silence hint (#408)', FX.ev.wrong.endsWith(FX.help) && FX.hint.endsWith(FX.help), JSON.stringify([FX.ev.wrong, FX.hint]));
  ok('#53 the friend-voice lines are all in the full list, every one with nikud', FX.vl.length >= 40 && FX.vl.every(t => FX.sl.includes(t)) && !FX.vl.filter(t => HEB.test(t) && !NIK.test(t)).length);
  const missingChessCoach = await p.evaluate(() => {
    const { COACH, NOW } = window.CHESS;
    const listed = new Set(window.FRIEND.voiceList());
    return [...new Set([...Object.values(COACH), NOW])].filter(line => !listed.has(line));
  });
  ok('#6407 every chess coach line is in the friend voice list', !missingChessCoach.length, missingChessCoach.join(' | '));
  const KN = Object.fromEntries(FX.kinds.map(([k, a, b]) => [k, { intro: a, ok: b }]));
  // --- #1852 hero look: long hair stays over glasses / scarf, an unset trousers key is the default olive ---
  const hv = await p.evaluate(() => { const O = window.OREN, keep = O.save.av, fill = (svg, x, y) => (svg.match(new RegExp('<rect x="' + x + '" y="' + y + '" width="1.04" height="1.04" fill="([^"]+)"')) || [])[1];
    const look = av => { O.save.av = Object.assign({ hair: 'black', skin: 'light', shirt: 'black', pants: 'olive' }, av); return O.AV(); };
    const r = { gl: fill(look({ hs: 'long', acc: 'glasses' }), 1, 8), sc: fill(look({ hs: 'long', acc: 'scarf' }), 2, 13), sh: fill(look({ hs: 'short', acc: 'glasses' }), 1, 8), un: look({ pants: undefined }) === look({ pants: 'olive' }) && look({ pants: 'zzz' }) === look({ pants: 'olive' }) };
    O.save.av = keep; return r; });
  ok('#1852 long hair is not cut by the glasses or the scarf (short hair has none there)', hv.gl === '#1f1f24' && hv.sc === '#1f1f24' && hv.sh !== '#1f1f24', JSON.stringify(hv));
  ok('#1852 an unset or unknown trousers key draws the default olive, the same as the blank save', hv.un, JSON.stringify(hv));
  ok('#1852 one unlock rule for the wardrobe and the friend lists', await p.evaluate(() => { const O = window.OREN; return O.avOpen('hs', 'short') && !O.avOpen('hs', 'long') === (O.totalStars() < 3); }));
  ok('no "you are smart" praise', !lines.some(t => /גָּאוֹן|חָכָם/.test(t)));
  // --- a day path: math done, now "first letter" ---
  await p.evaluate(() => { const T = window.TAL, d = T.dailyEnsure(); d.t = ['math', 'read-first', 'read-wp', 'eng-word']; d.done = [1, 0, 0, 0]; d.ch = 'readg'; window.OREN.persist(); });
  const said = async (f, ms = 700) => { await p.evaluate(() => { speechSynthesis.log = []; window.__fast = false; }); await f(); await sleep(ms);
    if (await p.evaluate(() => speechSynthesis.log.some(x => /^[A-Za-z ]+$/.test(x)))) await sleep(900);   // #6138 a line with an English word is several utterances, one after the other
    return p.evaluate(() => { window.__fast = true; return speechSynthesis.log.slice(); }); };
  const V = t => p.evaluate(t => (window.__fullSpell ? window.__fullSpell(t) : t).replace(/[\u0591-\u05C7]/g, ''), t);   // how a line sounds in the voice log
  const has = async (s, t) => { const v = await V(t); return s.some(x => x.replace(/[\u0591-\u05C7]/g, '').includes(v)); };
  let claimed = false;   /* #767 the friend claims the screen's auto-read at once, so a slow machine cannot say the question before him and again after */
  let s = await said(() => p.evaluate(() => { window.__claim = false; const iv = setInterval(() => { if ((window.__autoSaid || 0) > Date.now() + 1000) window.__claim = true; }, 5); setTimeout(() => clearInterval(iv), 3000); window.TAL_step(1); /* #1528 poll the claim (no property hook) */ }), 900);
  const w = await p.evaluate(() => window.FRIEND.word || '');
  ok('"first letter": the picture\'s word is said', !!w && await has(s, w), JSON.stringify({ w, s }));
  const ii = await V(KN.first.intro), nq = x => x.replace(/[\u0591-\u05C7]/g, '');
  ok('#53 first time in a new kind of task: the friend says what to do (once, saved)', s.some(x => nq(x).includes(ii)) && await p.evaluate(() => !!window.OREN.save.met.first), JSON.stringify(s));
  ok('#53 ...then the question, never two sentences before it (the goal waits this time)', s.length >= 2 && nq(s[0]).includes(ii) && /באיזו אות/.test(nq(s[s.length - 1])) && !s.slice(0, -1).some(x => /באיזו אות/.test(nq(x))), JSON.stringify(s));
  claimed = await p.evaluate(() => !!window.__claim);
  ok('#767 the question is said once, after the friend\'s sentence (the auto-read was claimed at step start)', claimed && s.filter(x => /באיזו אות/.test(nq(x))).length === 1, JSON.stringify({ claimed, s }));
  ok('#53 it never blocks: the answers are on the screen at once', await p.evaluate(() => !!document.querySelector('#sTal .chs .chb')));
  ok('step start: the friend ties it to the day\'s story', s.some(x => /בוא|מתחילים|עוד צעד/.test(x.replace(/[\u0591-\u05C7]/g, ''))), JSON.stringify(s));
  const ui = await p.evaluate(() => { const f = document.querySelector('.frc'), pb = document.querySelector('#hudMid #frPath');
    const t = pb && pb.querySelector('.fpt'); return { fr: !!f && !f.hidden, hero: !!(pb && pb.querySelector('.fph svg')), mix: !!(pb && pb.querySelector('.fpm svg')), k: t ? t.dataset.k : '', label: pb && pb.getAttribute('aria-label'), pic: !!document.querySelector('#sTal .tqc .pic.frpic') }; });
  ok('friend is on the activity screen', ui.fr);
  ok('path strip in the top bar: the hero chases the Mixer, one step per finished mission (#393)', ui.hero && ui.mix && ui.k === '1' && ui.label === '1/4', JSON.stringify(ui));
  ok('tapping the picture says the word again', ui.pic);
  const overlap = () => p.evaluate(() => { const f = document.querySelector('.frc'); if (!f || f.hidden) return false; const a = f.getBoundingClientRect();
    return [...document.querySelectorAll('#screens .chb, #screens .tqc, #screens .bigbtn')].some(x => { const r = x.getBoundingClientRect(); return r.width && a.left < r.right && a.right > r.left && a.top < r.bottom && a.bottom > r.top; }); });
  ok('friend does not cover the question or the answers', !await overlap());
  // right answer: a spoken line; wrong: a gentle line; fixed: effort praise
  const pickAns = async right => { await p.waitForFunction(() => !(window.OREN.tapTooSoon && window.OREN.tapTooSoon()), null, { polling: 50 }); return p.evaluate(r => { const q = window.__quiz, ch = q.wrap.querySelector('.chs').children; const k = r ? q.ans : [...ch].findIndex((x, j) => j !== q.ans && !x.disabled); ch[k].click(); }, right); };   /* #436: taps in the first 400 ms of a new question are ignored */
  s = await said(() => pickAns(true), 300);
  let last = await p.evaluate(() => window.FRIEND.last);
  ok('#53 right answer: the friend names what he found ("first letter")', last === KN.first.ok && await has(s, last) && await p.evaluate(() => window.FRIEND.lastEvent === 'right'), JSON.stringify({ last, s }));
  ok('friend hops', await p.evaluate(() => document.querySelector('.frc').classList.contains('joy')));
  const settle = () => p.waitForFunction(() => { const q = window.__quiz; return q && q.wrap.isConnected && ![...q.wrap.querySelectorAll('.chs .chb')].some(x => x.classList.contains('ok') || x.classList.contains('show')); }, null, { timeout: 8000 }).catch(() => {});
  // streak + variety: questions 1-3 right (#394: a path round is 4 questions, so the mistake comes on question 4)
  const got = [last]; await sleep(300); await settle();
  for (let k = 0; k < 2; k++) { await pickAns(true); await sleep(80); got.push(await p.evaluate(() => window.FRIEND.last)); await sleep(300); await settle(); }
  ok('three in a row: a streak line', got[2] === 'שָׁלֹשׁ בְּרֶצֶף!', JSON.stringify(got));
  ok('#53 the same event gives the same line (so he knows it)', got[0] === KN.first.ok && got[1] === got[0], JSON.stringify(got));
  s = await said(() => pickAns(false), 300); last = await p.evaluate(() => window.FRIEND.last);
  ok('#53 wrong answer: the friend hands over to the help button (it says so, the button lights up)', last === FX.ev.wrong && await has(s, last) && await p.evaluate(() => !!document.querySelector('#sTal .helpq.offer')), last);
  ok('friend looks sad', await p.evaluate(() => document.querySelector('.frc').classList.contains('sad')));
  await pickAns(true); await sleep(100); last = await p.evaluate(() => window.FRIEND.last);
  ok('fixed after a mistake: the same right-answer line, or the once-a-session retry praise (#1560)', last === KN.first.ok || last === await p.evaluate(() => window.FRIEND.POSL.retry), last);
  await sleep(300); await settle();
  // end of the step: one story line on the result card (answer the rest of the round first)
  for (let k = 0; k < 12 && await p.evaluate(() => document.querySelector('#ov').hidden); k++) { await pickAns(true).catch(() => {}); await sleep(300); await settle(); }
  await p.waitForSelector('#ov:not([hidden]) .frstory', { timeout: 15000 }).catch(() => {});
  const st = await p.evaluate(() => { const e = document.querySelector('#ov:not([hidden]) .frstory'); return e && e.textContent; });
  ok('step done: a story line on the result card', !!st && NIK.test(st), String(st));
  // #1421 end to end: on this real scene result card, "continue" opens a friend moment (break offer or teach card) when one is due, and the path goes on after it
  const fm = await p.evaluate(async () => { const O = window.OREN; O.save.frb = 1000; O.save.frtch = ''; const rows = document.querySelectorAll('#ov .btnrow'), b = rows.length && rows[rows.length - 1].lastElementChild; if (!b) return { nob: 1 }; b.click(); await new Promise(r => setTimeout(r, 300));
    const c = document.querySelector('#ov:not([hidden]) .card.frm'); return { moment: !!c, kind: c ? c.className : '', closed: !!document.querySelector('#ov').hidden }; });
  ok('#1421 a real scene result card: "continue" opens a friend moment when one is due', fm.moment, JSON.stringify(fm));
  // leaving: no friend on home, no strip
  await p.evaluate(() => window.OREN.showMap()); await sleep(200);
  ok('home: no corner friend, no strip', await p.evaluate(() => { const f = document.querySelector('.frc'); return (!f || f.hidden) && !document.querySelector('#frPath'); }));
  // a reading question (try to read first): only the word is said, not the question
  s = await said(() => p.evaluate(() => window.TAL_step(2)), 900);
  const wpW = await p.evaluate(() => { const e = document.querySelector('#sTal .tqc .bigw'); return e ? window.TAL.plainHe(e.textContent).trim() : '§'; });
  ok('"which picture": the word to read is not said', !s.some(x => x.split(/[\s.,!?]+/).includes(wpW)) && await p.evaluate(() => !window.FRIEND.word), JSON.stringify({ wpW, s }));
  await p.evaluate(() => window.OREN.showMap()); await sleep(200);
  // --- math: the friend is there and reacts ---
  await p.evaluate(() => { const O = window.OREN; const lv = O.ALLLV.find(x => x.type !== 'learn' && x.type !== 'train'); O.save.story[lv.w.id + '-in'] = 1; O.startLevel(lv); });
  await sleep(400);
  ok('math screen: the friend is there (or the math friend already is)', await p.evaluate(() => { const f = document.querySelector('.frc'); return (f && !f.hidden) || !!document.querySelector('#sPlay #pet'); }));
  const ansMath = async () => { const a = await p.evaluate(() => { const P = window.__oren4.play; if (P.choice) { P.choice.row.children[P.choice.ans].click(); return null; } return (P.boxes || []).filter(x => !x.done).map(x => String(x.ans)); });
    if (a) { for (const v of a) { await p.keyboard.type(v); } await p.keyboard.press('Enter'); } };
  s = await said(ansMath, 300); last = await p.evaluate(() => window.FRIEND.last);
  ok('math right answer: the friend says "you solved it"', [KN.math.ok, FX.ev.streak].includes(last) && await has(s, last), JSON.stringify({ last, s }));
  ok('math: friend does not cover the answer pad', !await overlap());
  // --- #53 events, voice, rate limit (on a plain activity screen) ---
  await p.evaluate(() => window.OREN.showMap()); await sleep(200);
  const flag = async () => { await p.evaluate(() => { const T = window.TAL; T.ACT['world-flag'].run(() => {}); }); await p.waitForSelector('#sTal .tqc', { timeout: 8000 }).catch(() => {}); await sleep(300); };
  await flag();
  const ev = await p.evaluate(async () => { const F = window.FRIEND, O = window.OREN, w = ms => new Promise(r => setTimeout(r, ms)); const snd = [], lines = {};
    const sf0 = {}; Object.entries(F.EVENTS).forEach(([k, e]) => { sf0[k] = e.sfx; e.sfx = () => snd.push(k); });
    F.mount(); F.question({}, null, { id: 'none', i: 1 });   /* a kind without its own praise: the event's own line */
    const run = k => { F.reset(); if (k === 'right') F.onCorrect({}); else if (k === 'wrong') F.onWrong({}); else if (k === 'streak') { F.onCorrect({}); F.onCorrect({}); F.onCorrect({}); }
      else if (k === 'done') O.emit('tlDone', 'x', 3); else if (k === 'newtype') { delete (O.save.frk || {}).know; delete (O.save.met || {}).know; F.question({}, document.querySelector('#sTal .tqc'), { id: 'sci-x', i: 0 }); } };
    for (const k of ['right', 'wrong', 'streak', 'done', 'newtype']) { lines[k] = []; for (let j = 0; j < 2; j++) { snd.length = 0; run(k); await w(k === 'done' ? 150 : k === 'newtype' ? 80 : 0); lines[k].push([F.last, snd[snd.length - 1]]); } }
    Object.entries(sf0).forEach(([k, f]) => { F.EVENTS[k].sfx = f; }); const ov = document.querySelector('#ov'); if (ov) ov.hidden = true; return lines; });
  const evOk = Object.entries(ev).every(([k, r]) => r.every(([t, sn]) => sn === k && t === (k === 'newtype' ? KN.know.intro : FX.ev[k])));
  ok('#53 each event plays its fixed sound and its fixed line, the same every time', evOk && Object.keys(ev).length === 5, JSON.stringify(ev));
  const vu = await p.evaluate(async () => { const G = window.__gv, O = window.OREN, A0 = window.Audio, ok0 = G.ok, urls = []; window.Audio = function (x) { urls.push(x); return { play: () => Promise.resolve(), pause() {} }; };
    const v = u => new URLSearchParams(String(u).split('?')[1] || '').get('v'); G.ok = true; window.__fast = false;
    O.hush(); window.FRIEND.onCorrect({}); await new Promise(r => setTimeout(r, 50)); const f = urls.map(v); urls.length = 0;
    O.hush(); O.say('שָׁלוֹם'); await new Promise(r => setTimeout(r, 50)); const n = urls.map(v); O.hush();
    window.__fast = true; G.ok = ok0; window.Audio = A0; G.audio = null; return { f, n, voice: window.FRIEND.VOICE }; });
  ok('#53 the friend voice id is used for friend lines only (the narrator stays Kore)', vu.f.length && vu.f.every(x => x === vu.voice) && vu.n.length && vu.n.every(x => x === 'he-IL-Chirp3-HD-Kore'), JSON.stringify(vu));
  const rl = await p.evaluate(async () => { const F = window.FRIEND, O = window.OREN, w = ms => new Promise(r => setTimeout(r, ms)), card = document.querySelector('#sTal .tqc');
    O.sayNow = ''; F._lead(''); F._own(); F.question({}, card, { id: 'sci-x', i: 0 }); await w(80); const a = F.last   /* a known kind, no story/goal line: one short line */
    F.question({}, card, { id: 'sci-x', i: 0 }); await w(80); const b = F.log.filter(x => x === F.START).length;  /* again at once: nothing */
    F._own(); window.__sq.cur = { t: 'x' }; const n0 = F.log.length; F.question({}, card, { id: 'sci-x', i: 0 }); await w(80); const c = F.log.length - n0;   /* a voice is speaking: nothing */
    window.__sq.cur = null; return { a, b, c, start: F.START }; });
  ok('#53 mission start: one short line of the friend\'s own', rl.a === rl.start, JSON.stringify(rl));
  ok('#53 never more than one own line per ~30 s, never over another voice', rl.b === 1 && rl.c === 0, JSON.stringify(rl));
  await p.evaluate(() => { const F = window.FRIEND; F.react.QUIET = 300; F._own(Date.now()); window.OREN.showMap(); }); await flag();
  await p.evaluate(() => window.OREN.emit('voice', false));   /* the voice before has ended (a stubbed voice above never reported it) */
  const qh = await p.evaluate(async () => { const F = window.FRIEND, w = ms => new Promise(r => setTimeout(r, ms)), n0 = F.log.length;
    await w(900); const early = F.log.slice(n0).filter(x => x === F.react.lines.hint).length; F._own(); await w(900);
    const late = F.log.slice(n0).filter(x => x === F.react.lines.hint).length, lit = !!document.querySelector('#sTal .helpq.offer'); F.react.QUIET = 20000; return { early, late, lit }; });
  ok('#53 the silence hint (#408) is one of the friend\'s own lines: not within 30 s of another, then once, the help button lit', qh.early === 0 && qh.late === 1 && qh.lit, JSON.stringify(qh));
  const hp = await p.evaluate(() => { const F = window.FRIEND, n0 = F.log.length; F.hint('<b>x</b>', 'x'); const w = F.onWrong({ tries: 1 }); const pr = F.onCorrect({ tries: 0 }); const l = F.log.slice(n0); return { log: l.length, pr, praise: l.includes(pr) && pr !== w, wrongShown: l.includes(w) }; });
  ok('#1421 after a hint only the mistake line is skipped, the praise still shows', hp.praise && !hp.wrongShown, JSON.stringify(hp));
  await p.evaluate(() => window.OREN.showMap()); await sleep(200);
  // --- #634 the whole path done (and its story ending): no "day done" screen, the next path's choice comes at once ---
  await p.evaluate(() => { const O = window.OREN, d = window.TAL.dailyEnsure(); d.done = d.t.map(() => 1); d.claimed = 1; O.persist(); O.showMap(); }); await sleep(300);
  const hd = await p.evaluate(() => { const b = document.querySelector('#sHome .bigbtn.huge'); return { map: !!document.querySelector('#sHome .lmap .lvl.cur'), play: !!b && b.textContent.includes('הַמְשֵׁךְ'), more: !!document.querySelector('#sHome .dmore'), end: !!document.querySelector('#sHome .frdone,#sHome .frbadge') }; });
  ok('#634 path done: no end screen, the level map and one big play for the next path (and "something else", #677)', hd.map && hd.play && hd.more && !hd.end, JSON.stringify(hd));
  await p.click('#sHome .bigbtn.huge', { force: true }); await sleep(300);
  const bp = await p.evaluate(() => { const d = window.TAL.dailyEnsure(); const nw = d.t.slice(d.bs | 0); const r = { home: !document.querySelector('#sHome').hidden, n: nw.length, rep: nw.filter(x => x !== 'math' && d.t.slice(0, d.bs | 0).includes(x)) };
    window.OREN.showMap(); r.go = !!document.querySelector('#sHome .bigbtn.huge'); return r; });
  ok('#634 the next path is a full one (3-5 new steps), none of today\'s missions again; play starts it at once (#677)', !bp.home && bp.n >= 3 && bp.n <= 5 && !bp.rep.length && bp.go, JSON.stringify(bp));
  await L.shot(p, { path: L.SHOTDIR + '/friend-' + L.variant + '.png' });
  // --- #433: an error in the middle of a mission: the friend says "oops, back to our path", home, progress kept, error logged ---
  const OOPS = 'חוֹזְרִים לַמַּסָּע!';
  await p.evaluate(() => { const T = window.TAL, a = T.ACT['read-first'] || Object.values(T.ACT).find(x => !x.avail || x.avail()); a.run(() => {}); }); await sleep(400);
  const inAct = await p.evaluate(() => !document.querySelector('#sTal').hidden || !document.querySelector('#sPlay').hidden);
  const g0 = await p.evaluate(() => { const O = window.OREN; O.save.gems = (O.save.gems | 0) + 7; return O.save.gems; });   // not saved yet
  s = await said(async () => { await p.addScriptTag({ content: 'setTimeout(function boom433(){throw new Error("test433 boom")},0)\n//# sourceURL=boom433.js' }); }, 600);
  const rec = await p.evaluate(() => { const O = window.OREN; let st = {}; try { st = JSON.parse(localStorage.getItem('oren4-v1') || '{}'); } catch (e) {}
    const e = (O.save.iss || []).find(x => x.k === 'err' && /test433/.test(x.m || ''));
    return { home: !document.querySelector('#sHome').hidden, tal: !document.querySelector('#sTal').hidden, play: !document.querySelector('#sPlay').hidden,
      gems: O.save.gems, stored: st.gems, last: window.FRIEND.last, m: e && e.m }; });
  ok('#433 error in a mission: home appears', inAct && rec.home && !rec.tal && !rec.play, JSON.stringify({ inAct, rec }));
  ok('#433 progress was saved first', rec.gems === g0 && rec.stored === g0, JSON.stringify({ g0, rec }));
  ok('#433 the friend says "oops, back to our path" (nikud, in the voice list)', rec.last === OOPS && await has(s, OOPS) && (await p.evaluate(() => window.FRIEND.speakList())).includes(OOPS), JSON.stringify({ last: rec.last, s }));
  ok('#433 the error is logged with file and line', /test433 boom @ boom433 boom433\.js:\d+:\d+/.test(rec.m || ''), rec.m);
  const home2 = await p.evaluate(() => { window.OREN.showMap(); return 1; }); await sleep(100);
  await p.addScriptTag({ content: 'setTimeout(function boom433b(){throw new Error("test433 home")},0)' }); await sleep(300);
  ok('#433 an error on the home screen does not loop (home stays)', home2 && await p.evaluate(() => !document.querySelector('#sHome').hidden));
  errs.splice(0, errs.length, ...errs.filter(m => !/test433/.test(m)));
  ok('no page errors', !errs.length, errs.join(' | '));
  // --- #386 the story engine: the save keeps chapter + scene, the friend says the script's lines, a hint for tomorrow ---
  const SM = await p.evaluate(() => { const M = window.STORYMIX; return { n: M.SCRIPT.length, sc: M.SCRIPT.map(c => c.sc.length), all: M.speakList(), fr: window.FRIEND.speakList(),
    neutral: M.neutral, s11: M.scene({ c: 1, s: 1 }), s12: M.scene({ c: 1, s: 2 }), wrap: M.next({ c: 12, s: 5 }), ch: M.next({ c: 1, s: 5 }) }; });
  ok('#386 the script: 12 chapters x 5 scenes', SM.n === 12 && SM.sc.every(x => x === 5), JSON.stringify(SM.sc));
  ok('#386 every script line and hint has nikud and is in the voice list', SM.all.every(t => NIK.test(t) && SM.fr.includes(t)) && SM.all.length >= 120,
    SM.all.filter(t => !NIK.test(t) || !SM.fr.includes(t)).join(' | '));
  ok('#386 the story goes on: 1.5 -> 2.1, 12.5 -> 1.1', SM.ch.c === 2 && SM.ch.s === 1 && SM.wrap.c === 1 && SM.wrap.s === 1, JSON.stringify([SM.ch, SM.wrap]));
  // a fresh day at scene 1.1: open line at the start, close line on the result card, the save moves to 1.2
  const voiced = async (s, t) => has(s, t);
  await p.evaluate(() => { const O = window.OREN, T = window.TAL; delete O.save.mix; const d = T.dailyEnsure(); d.t = ['read-first', 'read-wp']; d.done = [0, 0]; d.ch = 'readg'; d.claimed = 0; d.bs = 0; O.persist(); O.showMap(); });
  s = await said(() => p.evaluate(() => window.TAL_step(0)), 900);
  ok('#386 an old save without chapter/scene starts at chapter 1, scene 1 (no crash)', await p.evaluate(() => { const q = window.STORYMIX.pos(); return q.c + '.' + q.s; }) === '1.1');
  /* #1326 the first path step is a reading mission: the story plays a reading scene of chapter 1 (the position is still 1.1) */
  const S1 = await p.evaluate(() => window.STORYMIX.scene());
  ok('#386 step start: the friend says the opening line of the scene at 1.1 (a reading one, #1326)', S1.c === 1 && S1.s === 1 && S1.topic === 'read' && await voiced(s, S1.open), JSON.stringify(s));
  for (let k = 0; k < 14 && await p.evaluate(() => document.querySelector('#ov').hidden); k++) { await pickAns(true).catch(() => {}); await sleep(300); await settle(); }
  await p.waitForSelector('#ov:not([hidden]) .frstory', { timeout: 15000 }).catch(() => {});
  const cl = await p.evaluate(() => { const e = document.querySelector('#ov:not([hidden]) .frstory'); return e && e.textContent; });
  ok('#386 step done: the closing line of scene 1.1 on the result card', !!cl && cl.includes(S1.close), String(cl));
  const saved = await p.evaluate(() => { try { return JSON.parse(localStorage.getItem('oren4-v1') || '{}').mix; } catch (e) { return null; } });
  ok('#386 the save moves on to chapter 1, scene 2', !!saved && saved.c === 1 && saved.s === 2, JSON.stringify(saved));
  // #1421 end to end: the REAL result card of the scene just played (not a made-up one): "continue" gives the friend moment first (the break, every 3rd scene), skip goes on
  const e2e = await p.evaluate(async () => { const O = window.OREN, ov = document.querySelector('#ov'); const card = ov.querySelector('.card'), real = !!card && !!card.querySelector('.frstory');
    O.save.frb = 3; const rows = card.querySelectorAll('.btnrow'), go = rows[rows.length - 1].lastElementChild; go.click(); const brk = !!ov.querySelector('.frbrk') && !ov.hidden;
    const skip = ov.querySelector('.frbrk .bigbtn.plain'); if (skip) skip.click(); await new Promise(r => setTimeout(r, 300)); return { real, brk, frb: O.save.frb, left: ov.hidden || !ov.querySelector('.frbrk') }; });
  ok('#1421 end to end: on the real scene result card "continue" shows the friend moment (the break), skip goes on, the counter resets', e2e.real && e2e.brk && e2e.left && e2e.frb === 0, JSON.stringify(e2e));
  await sleep(1500); await p.evaluate(() => { document.querySelector('#ov').hidden = true; window.OREN.showMap(); }); await sleep(200);
  // closing and reopening, and skipping a day: a new page from that save (yesterday's path, two days ago) goes on at 1.2
  const json = await p.evaluate(() => { const sv = JSON.parse(localStorage.getItem('oren4-v1')); sv.daily.d = '2000-01-01'; return JSON.stringify(sv); });
  const reopen = async (j, f) => { const c2 = await b.newContext(L.VIEWPORT); await L.fixedClock(c2); await c2.addInitScript(j => { try { localStorage.clear(); localStorage.setItem('oren4-v1', j); } catch (e) {} window.__fast = true; window.__noFamily = true;
      const fake = { log: [], speaking: false, speak(u) { this.log.push(u.text); }, cancel() {}, getVoices() { return []; }, onvoiceschanged: null, addEventListener() {} };
      Object.defineProperty(window, 'speechSynthesis', { value: fake, configurable: true }); }, j);
    const p2 = await c2.newPage(); const e2 = []; p2.on('pageerror', e => e2.push(e.message)); await p2.goto(L.URL); await L.noCoach(p2); const r = await p2.evaluate(f); await sleep(300); await c2.close(); return { r, e2 }; };
  const nx = await reopen(json, () => { const T = window.TAL, O = window.OREN, d = T.dailyEnsure(); d.t = ['read-first', 'read-wp']; d.done = [0, 0]; d.ch = 'readg'; O.persist(); speechSynthesis.log = []; window.__fast = false;
    window.TAL_step(0); return new Promise(r => setTimeout(() => r({ pos: window.STORYMIX.pos(), fresh: d.d !== '2000-01-01', said: speechSynthesis.log.slice() }), 900)); });
  ok('#386 reopened after a skipped day: a new day, the same scene (1.2)', nx.r.fresh && nx.r.pos.c === 1 && nx.r.pos.s === 2 && !nx.e2.length, JSON.stringify(nx));
  ok('#386 ...and the friend opens with the line of scene 1.2', (await voiced(nx.r.said, SM.s12.open) || await voiced(nx.r.said, SM.neutral)), JSON.stringify(nx.r.said));
  // an old save (no chapter/scene, the old quest day) loads without a crash and starts at 1.1
  const old = await reopen(JSON.stringify({ gems: 5, story: { intro: 1 }, prof: { an: 'cat', col: '#3a8fc4' }, daily: { d: '2000-01-01', t: ['math'], done: [1], claimed: 1, ch: 'math' } }),
    () => { window.OREN.showMap(); return { pos: window.STORYMIX.pos(), home: !document.querySelector('#sHome').hidden }; });
  ok('#386 an old save without chapter/scene: home, chapter 1 scene 1, no page errors', old.r.home && old.r.pos.c === 1 && old.r.pos.s === 1 && !old.e2.length, JSON.stringify(old));
  // the end of the day: the finale card gives the hint for tomorrow (and says it)
  await p.evaluate(() => { const O = window.OREN, d = window.TAL.dailyEnsure(); O.save.mix = { c: 1, s: 5 }; window.STORYMIX.advance(); d.done = d.t.map(() => 1); d.claimed = 0; d.sg = 1; O.persist(); O.showMap(); }); await sleep(300);
  s = await said(() => p.evaluate(() => document.querySelector('#sHome .bigbtn.huge').click()), 700);
  const fin = await p.evaluate(() => ({ h: (document.querySelector('#ov:not([hidden]) .qwin h2') || { textContent: '' }).textContent, hint: window.STORYMIX.hint() }));
  ok('#386 end of the day: a hint for tomorrow (next chapter: we sail to the island of clocks)', fin.h.endsWith(fin.hint) && /מַפְלִיגִים אֶל אִי הַשְּׁעוֹנִים/.test(fin.h) && await voiced(s, fin.hint), JSON.stringify({ fin, s }));
  await L.shot(p, { path: L.SHOTDIR + '/story-hint-' + L.variant + '.png' });
  ok('#386 family save: the device further on in the story wins', await p.evaluate(() => { const M = window.STORYMIX; return JSON.stringify(M.merge({ c: 1, s: 2 }, { c: 2, s: 1 })) === '{"c":2,"s":1}' && JSON.stringify(M.merge({ c: 3, s: 1 }, { c: 2, s: 4 })) === '{"c":3,"s":1}' && JSON.stringify(M.merge(undefined, { c: 1, s: 3 })) === '{"c":1,"s":3}'; }));
  ok('#1088 family save after the 12.5 -> 1.1 wrap: a stale device (chapter 12) does not pull the story back', await p.evaluate(() => { const M = window.STORYMIX, O = window.OREN, keep = O.save.mix; try { O.save.mix = { c: 12, s: 5 }; M.advance(); const w = O.save.mix, st = { c: 12, s: 4 }; return w.c === 1 && w.s === 1 && w.l === 1 && JSON.stringify(M.merge(w, st)) === JSON.stringify(w) && JSON.stringify(M.merge(st, w)) === JSON.stringify(w) && M.idx({ c: 12, s: 5 }) < M.idx(w); } finally { O.save.mix = keep; } }));
  // #1325 one page: the family sync (mergeIn of the other device's save, as it comes through JSON) carries save.mix, the further device wins, a stale one never pulls it back
  ok('#1325 mergeIn (one page, the A/B case is in family-sync.test.js): story mixer progress of the other device arrives; a stale device does not pull it back (also across the 12.5 -> 1.1 lap)', await p.evaluate(() => { const O = window.OREN, keep = O.save.mix, J = x => JSON.parse(JSON.stringify(x)), r = [];
    O.save.mix = { c: 1, s: 2 }; O.mergeIn(J({ mix: { c: 3, s: 4 }, t: 1 })); r.push(JSON.stringify(O.save.mix) === '{"c":3,"s":4}');
    O.mergeIn(J({ mix: { c: 2, s: 5 }, t: 2 })); r.push(JSON.stringify(O.save.mix) === '{"c":3,"s":4}');
    O.save.mix = { c: 12, s: 5 }; O.mergeIn(J({ mix: { c: 1, s: 1, l: 1 } })); r.push(JSON.stringify(O.save.mix) === '{"c":1,"s":1,"l":1}');
    O.mergeIn(J({ mix: { c: 12, s: 4 } })); r.push(JSON.stringify(O.save.mix) === '{"c":1,"s":1,"l":1}');
    delete O.save.mix; O.mergeIn(J({ mix: { c: 2, s: 2 } })); r.push(JSON.stringify(O.save.mix) === '{"c":2,"s":2}');
    O.save.mix = { c: 2, s: 2 }; O.mergeIn(J({ mix: 'junk' })); O.mergeIn(J({ mix: { c: 99, s: 9 } })); r.push(JSON.stringify(O.save.mix) === '{"c":2,"s":2}');
    if (keep === undefined) delete O.save.mix; else O.save.mix = keep; window.__r1325 = r; return r.every(Boolean); }), await p.evaluate(() => JSON.stringify(window.__r1325)));
  // --- #1444 a step with no scene of its kind (art step, or the chapter's last scene) says no story line and no English word ---
  const W1444 = await p.evaluate(() => { const M = window.STORYMIX, O = window.OREN, F = window.FRIEND, T = window.TAL, out = []; const keep = O.save.mix;
    const run = (name, mix, id) => { O.save.mix = mix; T.S().daily = null; T.chooseDay('math', null, 1); const d = T.dailyEnsure(); d.t = [id, 'add-0']; d.done = [0, 0]; d.bs = 0; F.stepStart(0);
      const l = String(F._lead() || ''), sc = M.scene(), w = M.word(); if (w && l.includes(M.wordSay(w).slice(0, 8))) out.push(name + ': ' + id + ' got the English word of another subject\'s scene'); };
    run('art at 1.1', { c: 1, s: 1 }, 'art-mix'); run('last scene', { c: 1, s: 5 }, 'think-maze');
    const ok2 = (() => { O.save.mix = { c: 1, s: 1 }; const sc = M.scene(), k = M.kind(sc.topic), id = { math: 'add-0', read: 'read-wp', think: 'think-maze', eng: 'eng-voc' }[k]; T.S().daily = null; T.chooseDay('math', null, 1); const d = T.dailyEnsure(); d.t = [id, 'add-0']; d.done = [0, 0]; d.bs = 0; F.stepStart(0); return String(F._lead() || '').includes(M.scene().open.slice(0, 12)); })();
    O.save.mix = keep; return { out, ok2 }; });
  ok('#1444 art step / the chapter\'s last scene: the scene line stays but no English word is added', !W1444.out.length, W1444.out.join(' | '));
  ok('#1444 a step that matches the scene still starts with the story line', W1444.ok2);
  // --- #1326 the scene that plays has the kind of the path step that plays it: walk the day's path in every chapter and domain; fail with the list of steps that differ ---
  const W1326 = await p.evaluate(() => { const O = window.OREN, T = window.TAL, F = window.FRIEND, M = window.STORYMIX, K = M.kind; const wrong = [], seen = { n: 0, free: 0, nomore: 0 }, last5 = []; let order = true;
    for (let c = 1; c <= M.SCRIPT.length; c++) for (const dm of ['math', 'b:read', 'b:eng', 'b:think', 'b:art']) {
      O.save.mix = { c, s: 1 }; T.S().daily = null; T.chooseDay(dm, null, 1); const d = T.dailyEnsure(), played = [];
      d.t.forEach((id, i) => { if (/^ask:/.test(id)) { d.done[i] = 1; return; }   /* the #685 break (every 3rd day) plays no scene */
        const k = M.stepKind(id), p0 = M.pos(); if (p0.c !== c) return;
        const left = []; for (let j = p0.s; j <= 5; j++) if (j < 5 || j === p0.s) left.push(K(M.scene({ c, s: j, o: p0.o }).topic));   /* the kinds of the scenes still to play in this chapter (scene 5, the ending, never moves) */
        d.done[i] = 0; F.stepStart(i); const sc = M.scene(), q = M.pos(); seen.n++; if (q.o && q.o[4] !== 5) last5.push(`${c}.${p0.s} ${dm} o=${q.o}`);
        if (!k || !['math', 'read', 'think', 'eng'].includes(k)) seen.free++; else if (!left.includes(k)) seen.nomore++;
        else if (K(sc.topic) !== k) wrong.push(`${c}.${p0.s} ${dm} step ${i + 1} ${id} (${k}) plays a ${sc.topic} scene`);
        played.push(sc.open); d.done[i] = 1; F.stepCheck(); });
      if (new Set(played).size !== played.length) order = false;   /* no scene plays twice in a path */ }
    return { wrong, seen, order, last5 }; });
  ok('#1326 every step of the day\'s path (12 chapters x 5 domains) plays a scene of its own kind; the failing steps are listed', W1326.seen.n > 100 && !W1326.wrong.length, W1326.wrong.slice(0, 12).join(' | ') + ' ' + JSON.stringify(W1326.seen));
  ok('#1326 swapping scenes inside a chapter never plays one twice', W1326.order);
  ok('#1326 the chapter\'s last scene (its ending, the big celebration) is never swapped: o[4] is 5 in every chapter', !W1326.last5.length, W1326.last5.slice(0, 8).join(' | '));
  /* a think step at 1.1 (a reading scene there) surely swaps: the order is a permutation, kept to the next scene, dropped at the next chapter;
     the chase card ('what happened') then lists the closing line that played, not the one of the scene in script order, and every line is a pregenerated clip */
  const S1326 = await p.evaluate(() => { const M = window.STORYMIX, O = window.OREN, F = window.FRIEND, T = window.TAL; O.save.mix = { c: 1, s: 1 };
    const d = T.dailyEnsure(); d.t = ['code-maze', 'math']; d.done = [0, 0]; d.bs = 0; O.persist(); F.stepStart(0); const m = M.pos(), sc = M.scene(), a = M.next(m), z = M.next({ c: 3, s: 5, o: [1, 2, 3, 4, 5] });
    d.done[0] = 1; F.stepCheck(); const ch = F.chase(), parts = new Set(F.voiceList().flatMap(x => String(x).split('\u2063').map(y => y.trim())));
    const r = { o: m.o, perm: !!m.o && m.o.length === 5 && new Set(m.o).size === 5 && m.o[4] === 5, kept: !!m.o && JSON.stringify(a.o) === JSON.stringify(m.o), dropped: !z.o && z.c === 4,
      kind: M.kind(sc.topic) === 'think', played: sc.close, past: ch.past, voiced: [...ch.past, ch.next].every(x => parts.has(x.trim())) };
    O.save.mix = { c: 1, s: 1 }; return r; });
  ok('#1326 a swap: the scene order is a valid permutation (scene 5 stays last), kept to the next scene and dropped at the next chapter', S1326.perm && S1326.kept && S1326.dropped && S1326.kind, JSON.stringify(S1326.o));
  ok('#1326 the chase card after a swap: \'what happened\' is the closing line that played', JSON.stringify(S1326.past) === JSON.stringify([S1326.played]), JSON.stringify(S1326.past));
  ok('#1326 the chase card lines are pregenerated clips (each line its own clip)', S1326.voiced);
  ok('#1088 the finale card: the hint is the one title (a single h2)', await p.evaluate(() => document.querySelectorAll('#ov:not([hidden]) .qwin h2').length === 1));
  ok('#386 no page errors', !errs.length, errs.join(' | '));
  // --- #387 every path mission: opens with the scene's line, ends with a 2 s story picture (the ship, the new piece), one tap skips ---
  const ids = await p.evaluate(() => ['math', ...window.TAL.dailyPool()]);
  const miss = [];
  for (const id of ids) {
    const r = await p.evaluate(id => { const O = window.OREN, T = window.TAL, F = window.FRIEND, M = window.STORYMIX; O.save.mix = { c: 2, s: 3 };
      const d = T.dailyEnsure(); d.t = ['read-first', id]; d.done = [1, 0]; d.bs = 0; O.persist();
      const fit = M.fit(id); F.stepStart(1); const sc = M.scene(); const lead = F._lead(); d.done[1] = 1;
      const ov = document.querySelector('#ov'); ov.innerHTML = '<div class="card"><h2>x</h2><div class="btnrow"><button class="bigbtn">ok</button></div></div>'; ov.hidden = false;
      F.stepCheck(); const pic = ov.querySelector('.frsp'), shp = pic && pic.querySelectorAll('.shp').length, nw = pic && pic.querySelectorAll('.shp.nw').length;
      F._lead(''); ov.hidden = true; ov.innerHTML = ''; return { open: fit ? lead.includes(sc.open) : lead.includes(M.neutral) && !lead.includes(sc.open),   /* #2262 a scene of another kind: the neutral line */ pic: !!pic, shp, nw, item: pic && pic.getAttribute('aria-label') === M.scene({ c: sc.c, s: sc.s }).item }; }, id);   /* #1326 the label names the piece drawn (by position) */
    if (!(r.open && r.pic && r.shp === 8 && r.nw === 1 && r.item)) miss.push(id + ' ' + JSON.stringify(r));
  }
  ok('#387 every path mission (' + ids.length + '): the scene\'s opening line + a story picture with the new ship piece', ids.length >= 5 && !miss.length, miss.join(' | '));
  const pic = await p.evaluate(() => { const O = window.OREN, T = window.TAL, F = window.FRIEND, ov = document.querySelector('#ov');
    O.save.mix = { c: 1, s: 1 }; const d = T.dailyEnsure(); d.t = ['math', 'read-first']; d.done = [0, 0]; O.persist(); window.__fast = false;
    F.stepStart(0); d.done[0] = 1; ov.innerHTML = '<div class="card"><h2>x</h2><div class="btnrow"><button class="bigbtn">ok</button></div></div>'; ov.hidden = false;
    let tapped = 0; ov.querySelector('.bigbtn').onclick = () => tapped++; F.stepCheck(); const e = ov.querySelector('.frsp');
    return { on: !!e && e.isConnected, cover: !!e && getComputedStyle(e).position === 'absolute' }; });
  ok('#387 the picture is on the result card', pic.on && pic.cover, JSON.stringify(pic));
  await L.shot(p, { path: L.SHOTDIR + '/story-pic-' + L.variant + '.png' });
  await sleep(2400);
  ok('#387 the picture goes away by itself after 2 s (never blocks)', await p.evaluate(() => !document.querySelector('#ov .frsp')));
  const skip = await p.evaluate(() => { const O = window.OREN, T = window.TAL, F = window.FRIEND, ov = document.querySelector('#ov');
    O.save.mix = { c: 1, s: 2 }; const d = T.dailyEnsure(); d.t = ['math', 'read-first']; d.done = [0, 0]; O.persist();
    F.stepStart(0); d.done[0] = 1; ov.innerHTML = '<div class="card"><h2>x</h2><div class="btnrow"><button class="bigbtn">ok</button></div></div>'; ov.hidden = false;
    let tapped = 0; ov.querySelector('.bigbtn').onclick = () => tapped++; F.stepCheck(); const e = ov.querySelector('.frsp'); e.click();
    const gone = !ov.querySelector('.frsp'); window.__fast = true; ov.hidden = true; ov.innerHTML = ''; return { gone, tapped }; });
  ok('#387 one tap skips the picture (and does not press the card\'s button)', skip.gone && skip.tapped === 0, JSON.stringify(skip));
  ok('#387 no new spoken sentences outside the voice list', await p.evaluate(() => { const all = window.FRIEND.speakList(); return window.STORYMIX.SCRIPT.every(ch => ch.sc.every(x => all.includes(x[1]))); }));
  ok('#387 no page errors', !errs.length, errs.join(' | '));
  // --- #411 end of a scene, at most every third scene: 'easy or hard?' with two big faces, one tap; the answer moves the level and is stored ---
  const card = () => { const ov = document.querySelector('#ov'); ov.innerHTML = '<div class="card"><h2>x</h2><div class="btnrow"><button class="bigbtn">ok</button></div></div>'; ov.hidden = false; return ov; };
  const asks = await p.evaluate(card => { card = eval(card); const O = window.OREN, T = window.TAL, F = window.FRIEND; O.save.ez = {}; const out = [];
    for (let k = 0; k < 7; k++) { O.save.mix = { c: 1, s: 1 }; const d = T.dailyEnsure(); d.t = ['read-first', 'world-flag']; d.done = [0, 0]; d.bs = 0; O.persist();
      F.stepStart(1); d.done[1] = 1; const ov = card(); F.stepCheck(); const q = ov.querySelector('.frez');
      out.push(q ? { f: q.querySelectorAll('button.frezf').length, h: Math.min(...[...q.querySelectorAll('button.frezf')].map(x => x.getBoundingClientRect().height)) } : 0);
      ov.hidden = true; ov.innerHTML = ''; }
    F._lead(''); return out; }, card.toString());
  ok('#411 asked on every third scene only (scenes 3 and 6 of 7)', asks.map(x => x ? 1 : 0).join('') === '0010010', JSON.stringify(asks));
  ok('#411 two big faces (64 px or more)', asks[2] && asks[2].f === 2 && asks[2].h >= 64, JSON.stringify(asks[2]));
  ok('#411 the question is in the voice list, with nikud', await p.evaluate(() => { const q = window.FRIEND.EZ; return !!q && /[ְ-ׇּׁׂ]/.test(q.q) && window.FRIEND.speakList().includes(q.q) && q.q.includes('קַל') && q.q.includes('קָשֶׁה'); }));
  const tapEz = (id, l, a) => p.evaluate(([card, id, l, a]) => { card = eval(card); const O = window.OREN, T = window.TAL, F = window.FRIEND, LN = window.LEARN, sk = 'a:' + id;
    O.save.ez = { n: 2 }; LN.start(sk, 1); LN.state().k[sk].l = l; LN.state().k[sk].lk = 0; O.save.mix = { c: 1, s: 1 };
    const d = T.dailyEnsure(); d.t = ['read-first', id]; d.done = [0, 0]; d.bs = 0; O.persist(); F.stepStart(1); d.done[1] = 1; const ov = card(); F.stepCheck();
    const bs = [...ov.querySelectorAll('.frez button.frezf')]; const pic = ov.querySelector('.frsp'); if (pic) pic.click(); const bt = bs.find(x => x.dataset.a === a); bt.click(); bt.click(); bs.forEach(x => x.click());
    const lv = LN.state().k[sk].l, dis = bs.every(x => x.disabled), row = (O.save.alog[O.today()].e || []).filter(e => e[1] === id && e[6] === 'f').pop();
    ov.hidden = true; ov.innerHTML = ''; F._lead(''); return { lv, dis, row: row && row[7] && row[7].ez, rows: (O.save.alog[O.today()].e || []).filter(e => e[1] === id && e[6] === 'f').length }; }, [card.toString(), id, l, a]);
  const hard = await tapEz('world-flag', 2, 'h');
  ok('#411 "hard": the next round of that mission is one level easier, one tap only', hard.lv === 1 && hard.dis && hard.row === 'h' && hard.rows === 1, JSON.stringify(hard));
  const easy = await tapEz('sci-animals', 2, 'e');
  ok('#411 "easy": one level up', easy.lv === 3 && easy.row === 'e', JSON.stringify(easy));
  const lock = await p.evaluate(card => { card = eval(card); const O = window.OREN, T = window.TAL, F = window.FRIEND, LN = window.LEARN, sk = 'a:world-ani';
    O.save.ez = { n: 2 }; LN.start(sk, 1); LN.state().k[sk].l = 2; LN.state().k[sk].lk = 1; const d = T.dailyEnsure(); d.t = ['read-first', 'world-ani']; d.done = [0, 0]; d.bs = 0;
    F.stepStart(1); d.done[1] = 1; const ov = card(); F.stepCheck(); ov.querySelector('.frez button.frezf[data-a="h"]').click(); const l = LN.state().k[sk].l; LN.state().k[sk].lk = 0; ov.hidden = true; ov.innerHTML = ''; F._lead(''); return l; }, card.toString());
  ok('#411 a level the parent locked stays', lock === 2, String(lock));
  // math: "hard" after a level -> the next path math mission plays that level again (no new one yet)
  const mth = await p.evaluate(card => { card = eval(card); const O = window.OREN, T = window.TAL, F = window.FRIEND; O.save.ez = { n: 2 };
    const lv = T.nextLevel(); const d = T.dailyEnsure(); d.t = ['math', 'math']; d.done = [0, 0]; d.bs = 0; O.persist(); F.stepStart(0);
    O.emit('levelDone', lv, 2); d.done[0] = 1; const ov = card(); F.stepCheck(); ov.querySelector('.frez button.frezf[data-a="h"]').click(); ov.hidden = true; ov.innerHTML = '';
    const had = O.save.s[lv.id]; O.save.s[lv.id] = 2; const nx = T.nextLevel(); let went = null; const pl = O.pathLevel; O.pathLevel = id => { went = id; }; const sl = O.startLevel, sw = O.showWorld; O.startLevel = () => {}; O.showWorld = () => {};
    window.TAL_step(1); O.pathLevel = pl; O.startLevel = sl; O.showWorld = sw; const again = O.save.ez.rep; let went2 = null; O.pathLevel = id => { went2 = id; }; O.startLevel = () => {}; O.showWorld = () => {}; window.TAL_step(1); O.pathLevel = pl; O.startLevel = sl; O.showWorld = sw;
    if (had == null) delete O.save.s[lv.id]; else O.save.s[lv.id] = had; F._lead(''); O.showMap();
    return { lv: lv.id, nx: nx && nx.id, went, went2, again: again || null, row: (O.save.alog[O.today()].e || []).some(e => e[1] === 'lv:' + lv.id && e[6] === 'f' && e[7].ez === 'h') }; }, card.toString());
  ok('#411 math "hard": the next path math mission repeats that level, once', mth.nx !== mth.lv && mth.went === mth.lv && mth.went2 === mth.nx && !mth.again && mth.row, JSON.stringify(mth));
  await p.evaluate(() => window.TAL.parentPanel('day')); await sleep(300);
  const pv = await p.evaluate(() => (document.querySelector('#sPar') || document.body).innerText);
  ok('#411 the parent day view shows the answers', pv.includes('אמר: היה קשה') && pv.includes('אמר: היה קל'), pv.replace(/\s+/g, ' ').slice(0, 300));
  await p.evaluate(() => window.OREN.showMap()); await sleep(200);
  const shot = await p.evaluate(card => { card = eval(card); const O = window.OREN, T = window.TAL, F = window.FRIEND; O.save.ez = { n: 2 }; O.save.mix = { c: 1, s: 3 };
    const d = T.dailyEnsure(); d.t = ['read-first', 'world-il']; d.done = [1, 0]; d.bs = 0; O.persist(); F.stepStart(1); d.done[1] = 1; const ov = card(); F.stepCheck(); const pic = ov.querySelector('.frsp'); if (pic) pic.click(); return !!ov.querySelector('.frez'); }, card.toString());
  if (process.env.SHOTS) await sleep(900);
  await L.shot(p, { path: L.SHOTDIR + '/easy-hard-' + L.variant + '.png' });
  await p.evaluate(() => { const ov = document.querySelector('#ov'); ov.hidden = true; ov.innerHTML = ''; window.FRIEND._lead(''); });
  ok('#411 screenshot of the question on the result card', shot);
  ok('#411 no page errors', !errs.length, errs.join(' | '));
  // --- #407 the friend remembers: at the start of the day yesterday + today, at the end two things he did + a hint ---
  const SEP = '⁣', nSent = t => (t.match(/[^.!?]+[.!?]+/g) || [t]).filter(x => /[א-ת]/.test(x)).length;
  const R = await p.evaluate(() => { const M = window.STORYMIX, T = window.TAL, O = window.OREN;
    const ids = Object.keys(T.ACT), by = {}; ids.forEach(id => { const k = M.topicOf(id); if (k && !by[k]) by[k] = id; }); by.math = 'lv:x';
    const ks = Object.keys(by), outs = [];
    const keep = JSON.stringify({ alog: O.save.alog, mix: O.save.mix });
    for (const a of ks) for (const c of ks) for (let ch = 1; ch <= 12; ch++) { const e = [[600, by[a], 1, 3, 3, 0, 'c'], [620, by[c], 1, 3, 3, 0, 'c']];
      O.save.mix = { c: ch, s: ch === 1 ? 1 : 3 }; O.save.alog = { [M.dayKey(-1)]: { e }, [O.today()]: { e } }; outs.push(M.dayStart(), M.dayEnd()); }
    const k0 = JSON.parse(keep); O.save.alog = k0.alog || {}; O.save.mix = k0.mix; return { ks, outs, voice: window.FRIEND.speakList() }; });
  const parts = [...new Set(R.outs.flatMap(t => t.split(SEP).map(x => x.trim())))];
  ok('#407 the lines are built from fixed parts that are all in the voice list (pregen)', R.ks.length >= 5 && parts.every(t => R.voice.includes(t)), parts.filter(t => !R.voice.includes(t)).slice(0, 5).join(' | '));
  ok('#407 every start / end line: at most 2 sentences, kid text with nikud', R.outs.every(t => nSent(t.split(SEP).join(' ')) <= 2) && parts.every(t => NIK.test(t)),
    R.outs.filter(t => nSent(t.split(SEP).join(' ')) > 2).slice(0, 3).join(' | '));
  // the save: yesterday he did math and a reading mission (and left a riddle in the middle: not a fact)
  const mem = await p.evaluate(() => { const M = window.STORYMIX, O = window.OREN, T = window.TAL;
    O.save.alog = { [M.dayKey(-1)]: { e: [[600, 'lv:a1', 2, 3, 3, 0, 'c'], [610, 'read-first', 1, 4, 5, 0, 'c'], [620, 'read-wp', 1, 2, 2, 0, 'c'], [630, M.byTopic('think'), 0, 0, 1, 0, 'q']] } };
    O.save.mix = { c: 2, s: 3 }; return { s: M.dayStart(), math: M.DID.math[0], read: M.DID.read[1], think: M.DID.think, today: M.TODAY(2) }; });
  ok('#407 start of the day: by name, what we did yesterday (math + reading), what comes today', mem.s.startsWith('נוֹעַם, אֶתְמוֹל ') && mem.s.includes(mem.math) && mem.s.includes(mem.read) && mem.s.endsWith(SEP + mem.today), JSON.stringify(mem));
  ok('#407 no invented facts: a mission left in the middle is not told', !mem.think.some(t => mem.s.includes(t)), mem.s);
  const empty = await p.evaluate(() => { const M = window.STORYMIX, O = window.OREN; O.save.alog = { [M.dayKey(-3)]: { e: [[600, 'read-first', 1, 4, 5, 0, 'c']] } }; return { s: M.dayStart(), z: M.dayEnd(), hint: M.hint() }; });
  ok('#407 empty history (nothing yesterday): no memory line; the day ends with the hint alone', empty.s === '' && empty.z === empty.hint, JSON.stringify(empty));
  // home at the start of the day: the memory line is said; with no history, the plain welcome
  const home = async (log) => p.evaluate(log => { const M = window.STORYMIX, O = window.OREN, T = window.TAL; O.save.alog = log ? { [M.dayKey(-1)]: { e: log } } : {};
    O.save.mix = { c: 1, s: 2 }; O.save.daily = null; const d = T.dailyEnsure(); d.t = []; d.done = []; d.ch = 0; O.persist(); window.__fast = false; speechSynthesis.log = []; O.showMap();
    return new Promise(r => setTimeout(() => { window.__fast = true; r({ bub: (document.querySelector('#sHome .hbub2') || { textContent: '' }).textContent, said: speechSynthesis.log.slice(), want: M.dayStart() }); }, 900)); }, log);
  let hm = await home([[600, 'lv:a1', 2, 3, 3, 0, 'c'], [610, 'read-first', 1, 4, 5, 0, 'c']]);
  ok('#407 home at the start of the day: the friend says the memory line', /אֶתְמוֹל/.test(hm.bub) && await voiced(hm.said, hm.want.split(SEP)[0]) && await voiced(hm.said, hm.want.split(SEP).slice(-1)[0]), JSON.stringify(hm));
  await L.shot(p, { path: L.SHOTDIR + '/memory-start-' + L.variant + '.png' });
  hm = await home(null);
  ok('#407 empty history: a plain welcome on home', !/אֶתְמוֹל/.test(hm.bub) && /נוֹעַם/.test(hm.bub), JSON.stringify(hm));
  // --- #1163/#407 the friend names ONE specific thing learned yesterday (an English word the story taught, or the fact of a story): from the save, nothing invented ---
  const spec = await p.evaluate(() => { const M = window.STORYMIX, O = window.OREN, E = window.ENGLISH2, G = window.GOALS; const sv = JSON.stringify({ alog: O.save.alog, mix: O.save.mix, mixw: O.save.mixw });
    const out = {}; const mk = (e) => { O.save.alog = e ? { [M.dayKey(-1)]: { e } } : {}; };
    O.save.mix = { c: 2, s: 3 }; const w0 = M.WORDS()[0];
    O.save.mixw = { [w0]: E.day() - 1 }; mk([[600, 'lv:a1', 2, 3, 3, 0, 'c']]); out.word = M.dayStart(); out.w0 = w0; out.say = M.wordSay(w0); out.today = M.TODAY(2);
    O.save.mixw = {}; mk([[600, 'lv:a1', 2, 3, 3, 0, 'c'], [610, 'story-5', 2, 3, 3, 0, 'c']]); out.story = M.dayStart(); out.goal = G.T['story-5'];
    mk([[600, 'lv:a1', 2, 3, 3, 0, 'c'], [610, 'read-first', 1, 4, 5, 0, 'c']]); out.plain = M.dayStart();
    O.save.mixw = { [w0]: E.day() - 3 }; out.old = M.dayStart(); mk(null); out.none = M.dayStart();
    O.save.mixw = { [w0]: E.day() - 1 }; mk(null); out.wordOnly = M.dayStart();
    const k0 = JSON.parse(sv); O.save.alog = k0.alog || {}; O.save.mix = k0.mix; O.save.mixw = k0.mixw || {};
    const parts = []; for (const w of M.WORDS()) { O.save.mixw = { [w]: E.day() - 1 }; O.save.alog = {}; parts.push(M.dayStart()); }
    for (const id of Object.keys(G.T).filter(k => /^story-\d+$/.test(k))) { O.save.mixw = {}; O.save.alog = { [M.dayKey(-1)]: { e: [[600, id, 2, 3, 3, 0, 'c']] } }; parts.push(M.dayStart()); }
    O.save.alog = k0.alog || {}; O.save.mixw = k0.mixw || {}; out.all = parts; out.voice = window.FRIEND.speakList(); return out; });
  ok('#407 a word the story taught yesterday: the line names it, then what comes today', spec.word.startsWith('נוֹעַם, אֶתְמוֹל לָמַדְנוּ בְּאַנְגְּלִית:') && spec.word.includes(spec.say) && spec.word.endsWith(SEP + spec.today), JSON.stringify(spec.word));
  ok('#407 a story finished yesterday: the line names what the story taught', spec.story.startsWith('נוֹעַם, אֶתְמוֹל לָמַדְנוּ ' + spec.goal) && spec.story.endsWith(SEP + spec.today), spec.story);
  ok('#407 nothing specific saved (only math and reading, a word of 3 days ago, an empty day): the old line is unchanged, nothing invented', spec.plain.includes('אֶתְמוֹל פָּתַרְנוּ') && !spec.plain.includes('לָמַדְנוּ') && !spec.old.includes('לָמַדְנוּ בְּאַנְגְּלִית') && spec.none === '', JSON.stringify([spec.plain, spec.old, spec.none]));
  ok('#407 a word taught yesterday and nothing else played: the word is still named', spec.wordOnly.includes(spec.say), spec.wordOnly);
  const sparts = [...new Set(spec.all.flatMap(t => t.split(SEP).map(x => x.trim())))];
  ok('#407 every specific line (all words, all story facts): fixed parts in the voice list (pregen), nikud, at most 2 sentences', spec.all.length > 50 && sparts.every(t => spec.voice.includes(t) && NIK.test(t)) && spec.all.every(t => nSent(t.split(SEP).join(' ')) <= 2),
    sparts.filter(t => !spec.voice.includes(t)).slice(0, 4).join(' | '));
  hm = await p.evaluate(() => { const M = window.STORYMIX, O = window.OREN, T = window.TAL, E = window.ENGLISH2; O.save.alog = {}; O.save.mixw = { [M.WORDS()[0]]: E.day() - 1 };
    O.save.mix = { c: 1, s: 2 }; O.save.daily = null; const d = T.dailyEnsure(); d.t = []; d.done = []; d.ch = 0; O.persist(); window.__fast = false; speechSynthesis.log = []; O.showMap();
    return new Promise(r => setTimeout(() => { window.__fast = true; r({ bub: (document.querySelector('#sHome .hbub2') || { textContent: '' }).textContent, said: speechSynthesis.log.slice(), want: M.dayStart() }); }, 1900)); });   // #6138 the English word in the line makes it several utterances
  ok('#407 home at the start of the day: the friend shows and says the specific line (one bubble)', /לָמַדְנוּ בְּאַנְגְּלִית/.test(hm.bub) && await voiced(hm.said, hm.want.split(SEP)[0]) && await voiced(hm.said, hm.want.split(SEP).slice(-1)[0]), JSON.stringify(hm).slice(0, 400));
  await L.shot(p, { path: L.SHOTDIR + '/memory-specific-' + L.variant + '.png' });
  await p.evaluate(() => { window.OREN.save.mixw = {}; window.OREN.save.alog = {}; });
  const later = await p.evaluate(() => { const M = window.STORYMIX, O = window.OREN, T = window.TAL; O.save.alog = { [M.dayKey(-1)]: { e: [[600, 'lv:a1', 2, 3, 3, 0, 'c']] } };
    const d = T.dailyEnsure(); d.t = ['math', 'read-first']; d.done = [1, 0]; d.ch = 'math'; O.persist(); O.showMap(); return (document.querySelector('#sHome .hbub2') || { textContent: '' }).textContent; });
  ok('#407 after the first step of the day: no memory line any more', !/אֶתְמוֹל/.test(later), later);
  // the end of the day: two things he did today + the hint for tomorrow
  await p.evaluate(() => { const M = window.STORYMIX, O = window.OREN, d = window.TAL.dailyEnsure(); O.save.alog = { [O.today()]: { e: [[600, 'lv:a1', 2, 3, 3, 0, 'c'], [610, 'read-first', 1, 4, 5, 0, 'c'], [620, 'lv:a2', 2, 3, 3, 0, 'c']] } };
    O.save.mix = { c: 1, s: 3 }; d.t = ['math', 'read-first']; d.done = [1, 1]; d.claimed = 0; d.sg = 1; O.persist(); O.showMap(); }); await sleep(300);
  s = await said(() => p.evaluate(() => document.querySelector('#sHome .bigbtn.huge').click()), 700);
  const end = await p.evaluate(() => { const M = window.STORYMIX; return { h: (document.querySelector('#ov:not([hidden]) .qwin h2') || { textContent: '' }).textContent, z: M.dayEnd(), hint: M.hint(), math: M.DID.math[0], read: M.DID.read[1] }; });
  ok('#407 end of the day: two things he did today, then the hint', end.h === end.z && end.z.startsWith('הַיּוֹם ' + end.math + ' ' + end.read) && end.z.endsWith(SEP + end.hint) && await voiced(s, end.hint), JSON.stringify({ end, s }));
  await L.shot(p, { path: L.SHOTDIR + '/memory-end-' + L.variant + '.png' });
  await p.evaluate(() => { document.querySelector('#ov').hidden = true; });
  ok('#407 no page errors', !errs.length, errs.join(' | '));
  // --- #414 every mission has one short learning goal: the friend says it once at the start, the day log keeps it when finished ---
  const gt = await p.evaluate(() => { const G = window.GOALS, T = window.TAL, O = window.OREN; if (!G) return { none: 1 };
    const ids = [...Object.keys(T.ACT), 'math', ...O.ALLLV.map(l => 'lv:' + l.id)];
    return { miss: ids.filter(id => !G.of(id)), extra: Object.keys(G.T).filter(k => !/^w:/.test(k) && k !== 'math' && !T.ACT[k]),
      lines: G.speakList(), fl: window.FRIEND.speakList(), n: ids.length }; });
  ok('#414 every activity + math level has a goal in the one table (none missing, none left over)', !gt.none && !gt.miss.length && !gt.extra.length, JSON.stringify({ miss: gt.miss, extra: gt.extra }));
  const gbad = (gt.lines || []).filter(t => t.replace(/[^א-ת֑-ׇ ]/g, '').split(' ').some(w => w.length > 1 && !NIK.test(w)) || t.length > 70);
  ok('#414 goal lines: short, kid text with nikud on every word', gt.lines && gt.lines.length >= 100 && !gbad.length, gbad.join(' | '));
  ok('#414 every goal line is in the friend\'s pregen list', gt.lines && gt.lines.every(t => gt.fl.includes(t)));
  // --- #6144 no key twice in the goals table (read from the source text: the loaded object has already dropped the first one) ---
  const gsrc = require('fs').readFileSync(L.ROOT + '/goals.js', 'utf8'), gtab = gsrc.slice(gsrc.indexOf('const G={T:{'), gsrc.indexOf('G.key=')).replace(/\/\*[\s\S]*?\*\//g, '');
  const gkeys = [...gtab.matchAll(/'([^']+)'\s*:/g)].map(m => m[1]), gdup = [...new Set(gkeys.filter((k, i) => gkeys.indexOf(k) !== i))];
  const gload = await p.evaluate(() => Object.keys(window.GOALS.T));
  const sourceOnly = [...new Set(gkeys.filter(k => !gload.includes(k)))], loadedOnly = gload.filter(k => !gkeys.includes(k));
  const keyProblems = [['repeated', gdup], ['source only', sourceOnly], ['loaded only', loadedOnly]]
    .filter(([, keys]) => keys.length).map(([label, keys]) => label + ': ' + keys.join(', '));
  ok('#6144 goals table keys match the source and none are repeated (goals.js)', !keyProblems.length, keyProblems.join(' | '));
  const hub = await p.evaluate(() => window.GOALS.line('games-hub'));
  ok('#6144 thinking games hub: the goal says "to play", and it is in the pregen list', hub === 'הַיּוֹם נִלְמַד לִבְחֹר מִשְׂחָק חֲשִׁיבָה וּלְשַׂחֵק בּוֹ.' && gt.lines.includes(hub) && gt.fl.includes(hub), hub);
  ok('#6144 no goal line ends with the old wrong sentence', !gt.lines.some(t => t.endsWith('לִשְׂחֹק בּוֹ.')), gt.lines.filter(t => t.endsWith('לִשְׂחֹק בּוֹ.')).join(' | '));
  // free play: an activity opens -> its goal is said before the instruction, once a day
  const goalRun = async id => { let o; const s = await said(async () => { o = await p.evaluate(id => { const O = window.OREN, T = window.TAL; O.showMap(); T.ACT[id].run(O.showMap); return { line: window.GOALS.line(id) }; }, id); }, 900);
    o.bub = await p.evaluate(() => [...document.querySelectorAll('.frb, #bText')].map(e => e.textContent).join(' ')); o.s = s; return o; };
  await p.evaluate(() => { const O = window.OREN; O.save.gls = null; O.save.alog = {}; O.save.frk = Object.fromEntries(window.FRIEND.KINDS.map(k => [k.k, 1])); const d = window.TAL.dailyEnsure(); d.t = []; d.done = []; O.persist(); });   /* #53 kinds already met: the goal is the one sentence */
  let g1 = await goalRun('sci-float');
  ok('#414 quiz activity: the friend says the goal at the start (voice + bubble)', await voiced(g1.s, g1.line) && g1.bub.includes(g1.line), JSON.stringify(g1));
  const g2 = await goalRun('sci-plant');
  ok('#414 hands-on activity (no quiz): the goal is said too', await voiced(g2.s, g2.line), JSON.stringify(g2));
  g1 = await goalRun('sci-float');
  ok('#414 the same mission again today: the goal is not said again', !await voiced(g1.s, g1.line), JSON.stringify(g1.s));
  // the path: the story line first, then the goal
  await p.evaluate(() => { const O = window.OREN, T = window.TAL; O.save.gls = null; O.showMap(); const d = T.dailyEnsure(); d.t = ['math', 'read-wp', 'read-pw']; d.done = [1, 0, 0]; O.persist(); });
  await said(() => p.evaluate(() => { speechSynthesis.sentences = []; window.TAL_step(1); }), 900);
  const { gp, story, sentences } = await p.evaluate(() => {
    const M = window.STORYMIX, sentences = speechSynthesis.sentences;
    delete speechSynthesis.sentences;
    return { gp: window.GOALS.line('read-wp'), story: [M.scene().open, M.neutral], sentences };
  });
  const goalSpeech = await V(gp), stripMarks = text => text.replace(/[\u0591-\u05C7]/g, '');
  const storyBeforeGoal = sentences.some(({ text, sentence }) => {
    if (!stripMarks(text).includes(goalSpeech) || !sentence) return false;
    // #6138 English words can split one queued sentence into several utterances.
    const parts = sentence.split(SEP).map(part => part.trim());
    const goalAt = parts.indexOf(gp);
    return goalAt > 0 && parts.slice(0, goalAt).some(part => story.some(line => part.endsWith(line)));
  });
  ok('#414 path mission: the goal is spoken in the same sentence after the story line', storyBeforeGoal, JSON.stringify({ gp, story, sentences }));
  // finished -> the goal goes into the day log line (parent text, no nikud); left in the middle -> not learned
  const grec = await p.evaluate(() => { const O = window.OREN, T = window.TAL, G = window.GOALS; O.emit('tlDone', 'read-wp', 2);
    T.ACT['sci-mag'].run(O.showMap); O.showMap();
    const e = (O.save.alog[O.today()] || {}).e || [], row = id => e.filter(x => x[1] === id).pop();
    return { done: row('read-wp'), left: row('sci-mag'), want: G.plain('read-wp'), learned: G.learned(O.today()) }; });
  ok('#414 finished: the goal is recorded on its day log line (no nikud)', grec.done && grec.done[6] === 'c' && grec.done[7] && grec.done[7].lg === grec.want && !NIK.test(grec.want), JSON.stringify(grec));
  ok('#414 left in the middle: no goal recorded; the day\'s learned list has the finished one', grec.left && !(grec.left[7] && grec.left[7].lg) && grec.learned.includes(grec.want) && grec.learned.length === 1, JSON.stringify(grec));
  ok('#414 no page errors', !errs.length, errs.join(' | '));
  // --- friend moments (#572): a fake scene result card; 'continue' runs the card's own button unless a moment comes first ---
  const scene = (o) => p.evaluate(o => { const O = window.OREN, T = window.TAL, F = window.FRIEND, ov = document.querySelector('#ov');
    if (o.frb != null) O.save.frb = o.frb; if ('frtch' in o) O.save.frtch = o.frtch; O.save.mix = { c: 1, s: 2 };
    const d = T.dailyEnsure(); d.t = ['read-first', 'world-flag']; d.done = [0, 0]; d.bs = o.bs | 0; O.persist();
    F.stepStart(1); d.done[1] = 1; ov.innerHTML = '<div class="card"><h2>x</h2><div class="btnrow"><button class="bigbtn">ok</button></div></div>'; ov.hidden = false;
    window.__tapped = 0; ov.querySelector('.bigbtn').onclick = () => { window.__tapped++; ov.hidden = true; }; F.stepCheck(); const pic = ov.querySelector('.frsp'); if (pic) pic.click();
    ov.querySelector('.btnrow .bigbtn').click();
    const m = ov.hidden ? null : ov.querySelector('.frbrk') ? 'brk' : ov.querySelector('.frtch') ? 'tch' : null; F._lead(''); return { m, tapped: window.__tapped, frb: O.save.frb, key: d.d + ':' + (d.bs | 0) }; }, o);
  const noKnow = () => p.evaluate(() => { const K = window.KNOW.st(); Object.keys(K.k).forEach(id => { if (K.k[id].ok) K.k[id].ok = 0; }); });
  await noKnow();
  // #428 the break: every third scene, the friend picks the game, one tap yes / skip
  const brks = []; await p.evaluate(() => { window.OREN.save.frb = 0; });
  for (let k = 0; k < 6; k++) { const r = await scene({}); brks.push(r.m === 'brk' ? 1 : 0);
    if (r.m === 'brk') await p.evaluate(() => document.querySelector('#ov .frbrk .bigbtn.plain').click()); }
  ok('#428 the break is offered after every 3rd scene only (scenes 3 and 6 of 6)', brks.join('') === '001001', brks.join(''));
  const off = await scene({ frb: 2 });
  const offer = await p.evaluate(() => { const c = document.querySelector('#ov .frbrk'), G = window.TAL.arcGames;
    return { bs: c ? [...c.querySelectorAll('.btnrow .bigbtn')].map(x => x.textContent) : [], game: c && G.some(g => c.textContent.includes(g.n)), menu: c ? c.querySelectorAll('.cab').length : -1,
      voice: window.FRIEND.speakList().includes(window.FRIEND.last), nik: /[ְ-ׇּׁׂ]/.test(c ? c.textContent : '') }; });
  ok('#428 the offer: the friend names ONE game he picked (no menu), two buttons yes / skip, said and in the voice list', off.m === 'brk' && off.tapped === 0 && offer.bs.length === 2 && offer.game && offer.menu === 0 && offer.voice && offer.nik, JSON.stringify({ off, offer }));
  await L.shot(p, { path: L.SHOTDIR + '/break-offer-' + L.variant + '.png' });
  const skipB = await p.evaluate(() => { document.querySelector('#ov .frbrk .bigbtn.plain').click(); return { tapped: window.__tapped, frb: window.OREN.save.frb }; });
  ok('#428 skip: the story goes on at once (the card\'s continue)', skipB.tapped === 1 && skipB.frb === 0, JSON.stringify(skipB));
  await scene({ frb: 2 });
  const play = await p.evaluate(() => { const A = window.__arc, st = A.state(); st.lv = {}; window.TAL.arcGames.forEach(g => { st.lv[g.id] = 4; });
    document.querySelector('#ov .frbrk .bigbtn:not(.plain)').click(); const g = { id: A.brkId };
    return { inBreak: A.inBreak, tal: !document.querySelector('#sTal').hidden, game: !!document.querySelector('#sTal .arc.game'), lv: g.id ? A.tune(g.id).lv : -1, ov: document.querySelector('#ov').hidden }; });
  ok('#428 yes: one round of that game at the calm base speed (#351 level 0, even after good rounds)', play.inBreak && play.tal && play.game && play.lv === 0 && play.ov, JSON.stringify(play));
  await sleep(300);
  const back = await p.evaluate(async () => { const A = window.__arc; A.finish(3); await new Promise(r => setTimeout(r, 200)); const ov = document.querySelector('#ov');
    const bs = [...ov.querySelectorAll('.btnrow .bigbtn')]; const again = bs.length; bs[bs.length - 1].click(); await new Promise(r => setTimeout(r, 100));
    return { again, tapped: window.__tapped, inBreak: A.inBreak, lv: A.state().lv[Object.keys(A.state().lv)[0]] }; });
  ok('#428 after the round: one "continue" (no "again"), back to the story; the game\'s own level is untouched', back.again === 1 && back.tapped === 1 && !back.inBreak && back.lv === 4, JSON.stringify(back));
  await p.evaluate(() => window.OREN.showMap()); await sleep(200);
  // #410 teach the friend: once per path, only on a skill he knows, one tap of 3 corrects him
  let t0 = await scene({ frb: 0, frtch: null });
  ok('#410 nothing he knows yet: no mistake to correct', t0.m === null && t0.tapped === 1, JSON.stringify(t0));
  await p.evaluate(() => { window.KNOW.st().k['mm-ten@1'] = { r: 3, w: 0, ok: 1 }; });
  t0 = await scene({ frb: 0, frtch: null });
  const tq = await p.evaluate(() => { const c = document.querySelector('#ov .frtch'), q = window.FRIEND.teaching, bs = c ? [...c.querySelectorAll('.frto')] : [];
    return { n: bs.length, vals: bs.map(x => +x.dataset.v), q, wrongShown: c && c.querySelector('.frtq .frtw').textContent === String(q.wrong), gems: window.OREN.save.gems | 0 }; });
  ok('#410 the friend gets a known skill wrong (mm-ten), 3 choices with the right one', t0.m === 'tch' && tq.q.skill === 'mm-ten@1' && tq.n === 3 && tq.vals.includes(tq.q.right) && tq.vals.includes(tq.q.wrong) && tq.wrongShown, JSON.stringify({ t0, tq }));
  await L.shot(p, { path: L.SHOTDIR + '/teach-' + L.variant + '.png' });
  const fix = await p.evaluate(async r => { document.querySelector(`#ov .frtch .frto[data-v="${r}"]`).click(); const c = document.querySelector('#ov .frtch');
    const o = { t: c.querySelector('.frmt').textContent, ok: !!c.querySelector('.frto.ok'), dis: [...c.querySelectorAll('.frto')].every(x => x.disabled) };
    await new Promise(r => setTimeout(r, 400)); o.tapped = window.__tapped; o.gems = window.OREN.save.gems | 0; return o; }, tq.q.right);
  ok('#410 one tap corrects him: the friend says thanks, the story goes on', fix.t === await p.evaluate(() => window.FRIEND.TCH.thanks) && fix.ok && fix.dis && fix.tapped === 1 && fix.gems === tq.gems, JSON.stringify(fix));
  const again1 = await scene({ frb: 0 });
  ok('#410 at most once per path (the same path: not again)', again1.m === null && again1.tapped === 1, JSON.stringify(again1));
  await scene({ frb: 0, bs: 1 });
  const gentle = await p.evaluate(async () => { const q = window.FRIEND.teaching, c = document.querySelector('#ov .frtch'); if (!c) return { none: 1 };
    const w = [...c.querySelectorAll('.frto')].find(x => +x.dataset.v !== q.right); w.click(); const o = { t: c.querySelector('.frmt').textContent, show: !!c.querySelector(`.frto.show[data-v="${q.right}"]`) };
    await new Promise(r => setTimeout(r, 400)); o.tapped = window.__tapped; o.known = window.KNOW.known(q.skill); o.gems = window.OREN.save.gems | 0; return o; });
  ok('#410 the next path: again once; a wrong correction is gentle (the right one lights up), no penalty', !gentle.none && gentle.t === await p.evaluate(() => window.FRIEND.TCH.gentle) && gentle.show && gentle.tapped === 1 && gentle.known && gentle.gems === tq.gems, JSON.stringify(gentle));
  ok('#410 the lines: kid text with nikud, in the voice list', await p.evaluate(() => { const T = window.FRIEND.TCH, all = window.FRIEND.speakList(); return Object.values(T).every(t => /[ְ-ׇּׁׂ]/.test(t) && all.includes(t)); }));
  await noKnow();
  // #412 the friend holds the latest collected item on home and mentions it when a scene opens
  const held = await p.evaluate(() => { const O = window.OREN, S = window.SHIP; O.save.ship = { n: 0, x: [] }; O.persist(); O.showMap();
    const none = !document.querySelector('#sHome .hpair .hheld'); O.save.ship = { n: 3, x: [], d: '2000-01-01' }; O.persist(); O.showMap();
    const e = document.querySelector('#sHome .hpair .hheld'); return { none, txt: e && e.textContent, want: S.PIECES[2].n }; });
  ok('#412 home: the latest piece is shown with the friend (none on an empty ship)', held.none && held.txt && held.txt.includes(held.want), JSON.stringify(held));
  await L.shot(p, { path: L.SHOTDIR + '/held-' + L.variant + '.png' });
  s = await said(() => p.evaluate(() => document.querySelector('#sHome .hheld').click()), 300);
  const tapTxt = await p.evaluate(() => { const b = document.querySelector('#sHome .hbub2'), h = document.querySelector('#sHome .hheld'); return { b: b && b.textContent, want: window.SHIP.pieceSay(2), i: h && h.dataset.i }; });
  ok('#412 a tap on it: the friend says what it is (#392 line)', (tapTxt.b || '').replace(/🔊/g, '').trim() === tapTxt.want, JSON.stringify(tapTxt));
  const open1 = await p.evaluate(() => { const O = window.OREN, T = window.TAL, F = window.FRIEND, S = window.SHIP; const d = T.dailyEnsure(); d.t = ['read-first', 'eng-voc']; d.done = [0, 0]; d.bs = 0; O.persist();   /* #1444 the word comes with a step whose kind matches the scene (eng) */
    F.stepStart(1); const a = F._lead(''); O.save.ship = { n: 0, x: [] }; F.stepStart(1); const z = F._lead(''); O.showMap(); return { a, z, want: S.carrySay(2), open: window.STORYMIX.scene().open, neutral: window.STORYMIX.neutral }; });   /* #2262 a step of another kind than the scene gets the neutral line in place of the scene line */
  ok('#412 the scene\'s opening line mentions the last item, as its own clip before the scene line', open1.a.split('⁣')[0] === open1.want && (open1.a.includes(open1.open) || open1.a.includes(open1.neutral)), JSON.stringify(open1));
  const open2 = await p.evaluate(() => { const O = window.OREN, T = window.TAL, F = window.FRIEND, S = window.SHIP; const d = T.dailyEnsure(); d.t = ['read-first', 'world-flag']; d.done = [0, 0]; d.bs = 0; O.save.ship = { n: 3, x: [] }; O.save.carryK = ''; O.persist();
    F.stepStart(1); const a = F._lead(''); F.stepStart(1); const b = F._lead(''); O.save.ship = { n: 4, x: [] }; F.stepStart(1); const c = F._lead(''); O.showMap(); return { a: a.includes(S.carrySay(2)), b: b.includes(S.carrySay(2)), c: c.includes(S.carrySay(3)) }; });
  ok('#1421 the carry line is said once per new piece and day, not before every scene', open2.a && !open2.b && open2.c, JSON.stringify(open2));
  ok('#412 no item yet: the opening line is the scene line alone', !open1.z.includes('קִבַּלְתָּ') && (open1.z.includes(open1.open) || open1.z.includes(open1.neutral)), JSON.stringify(open1));
  ok('#412 every item line: nikud, in the voice list', await p.evaluate(() => { const S = window.SHIP, all = window.FRIEND.speakList(); return S.PIECES.every((_, i) => all.includes(S.carrySay(i)) && /[ְ-ׇּׁׂ]/.test(S.carrySay(i))); }));
  // --- #423 one English word per scene, in the English program's order; it comes back on later days (en2 spaced review) ---
  const EW = await p.evaluate(() => { const O = window.OREN, M = window.STORYMIX, E = window.ENGLISH2, SEP = '⁣';
    const order = E.LEVELS[0].units.flatMap(u => u.items).map(k => k.slice(2));
    O.save.en2 = {}; O.save.mixw = {}; delete O.save.mixs; O.save.mix = { c: 1, s: 1 }; const got = [], leads = [];
    for (let k = 0; k < 7; k++) { const w1 = M.word(), w2 = M.word(); leads.push(M.lead()); got.push(w1 === w2 ? w1 : '!' + w1 + '/' + w2); M.advance(); }
    const t = E.day(), red = O.save.en2.i['v:red'].slice();
    // the English building already taught the first 12 words: the next scene gets the 13th
    O.save.en2 = { i: {} }; order.slice(0, 12).forEach(w => { O.save.en2.i['v:' + w] = [2, t + 5]; }); O.save.mix = { c: 3, s: 2 }; const skip = M.word();
    // a later day: 'red' was taught, now it is due -> it comes back in the next scene; then not again until its next review day
    O.save.en2 = { i: { 'v:red': [0, t] } }; O.save.mixw = { red: t - 1 }; O.save.mix = { c: 4, s: 1 }; const back = M.lead(), due1 = O.save.en2.i['v:red'][1];
    M.advance(); const again = M.lead();
    O.save.en2.i['v:red'] = [3, t - 2]; M.advance(); M.lead(); const due3 = O.save.en2.i['v:red'][1];
    // a word taught today does not come back the same day
    O.save.en2 = { i: { 'v:red': [0, t] } }; O.save.mixw = { red: t }; O.save.mix = { c: 5, s: 1 }; const same = M.lead();
    delete O.save.mix; delete O.save.mixw; O.save.en2 = {}; O.persist();
    return { order: order.slice(0, 7), got, leads, red, t, skip, want13: order[12], back, due1, again, due3, same, SEP,
      say0: M.wordSay('red'), back0: M.backSay('red'), all: M.speakList(), fr: window.FRIEND.speakList(), n: order.length,
      lines: order.flatMap(w => [M.wordSay(w), M.backSay(w)]), key: M.wordSay('key') }; });
  ok('#423 each scene has one word, the next one of the English program (no word out of order), the same word all scene long',
    JSON.stringify(EW.got) === JSON.stringify(EW.order), JSON.stringify(EW));
  ok('#423 a word he already learned in the English building is not taught again: the next unlearned one', EW.skip === EW.want13, EW.skip + ' / ' + EW.want13);
  ok('#423 the scene\'s opening line + the word as its own clip ("key זֶה מַפְתֵּחַ")', EW.leads[0].split(EW.SEP)[1] === EW.say0 && EW.key === 'key זֶה מַפְתֵּחַ.', JSON.stringify(EW.leads[0]));
  ok('#423 the taught word goes into the English skill model (en2), due tomorrow', EW.red[0] === 0 && EW.red[1] === EW.t + 1, JSON.stringify(EW.red));
  ok('#423 a later day: the due word comes back in the next scene ("זוֹכֵר? ...")', EW.back.split(EW.SEP).includes(EW.back0) && !EW.again.includes(EW.back0), JSON.stringify([EW.back, EW.again]));
  ok('#423 ...spaced by the skill model: box 0 -> back in 1 day, box 3 -> in 3 days', EW.due1 === EW.t + 1 && EW.due3 === EW.t + 3, JSON.stringify([EW.due1, EW.due3, EW.t]));
  ok('#423 a word taught today does not come back the same day', !EW.same.includes(EW.back0), EW.same);
  ok('#423 every word line: Hebrew with nikud, in the voice list (pregen)', EW.lines.length === 2 * EW.n && EW.lines.every(x => NIK.test(x) && EW.all.includes(x) && EW.fr.includes(x)),
    EW.lines.filter(x => !NIK.test(x) || !EW.fr.includes(x)).join(' | '));
  const st423 = await p.evaluate(() => { const O = window.OREN, T = window.TAL, F = window.FRIEND; O.save.en2 = {}; delete O.save.mixs; const M = window.STORYMIX; let at = { c: 1, s: 1 }; for (let c = 1; c <= M.SCRIPT.length && at.c === 1 && at.s === 1; c++) for (let j = 1; j < 5; j++) if (M.kind(M.scene({ c, s: j }).topic) === 'eng') { at = { c, s: j }; break; }
    O.save.mix = at; const eid = T.dailyPool().find(x => M.stepKind(x) === 'eng') || 'eng-abc';   /* a step in today's pool (dailyEnsure swaps any other) */ const d = T.dailyEnsure(); d.t = ['read-first', eid]; d.done = [0, 0]; d.bs = 0; O.persist();   /* #1444 the word comes with a step whose kind matches the scene (eng) */
    F.stepStart(1); const a = F._lead(''); O.showMap(); return { a, want: window.STORYMIX.wordSay('red') }; });
  ok('#423 the path step: the friend says the scene word after the opening line', st423.a.split('⁣').includes(st423.want), JSON.stringify(st423));
  // --- #681 hero challenge: after 3 fast right answers in a row one offer per mission (yes / not now); a miss costs nothing; logged + parent row ---
  const H = await p.evaluate(async () => { window.__hero = true; const O = window.OREN, T = window.TAL, F = window.FRIEND, sl = ms => new Promise(r => setTimeout(r, ms)); const out = {};
    const mk = id => { let n = 0; T.quiz({ id, title: 't', n: 9, back: () => {}, gen: () => { n++; return { pr: 'שאלה ' + n, opts: ['א', 'ב', 'ג'], ans: n % 3, key: id + n }; } }); };
    const W = () => window.__quiz.wrap, click = async (right, slow) => { const q = window.__quiz; if (slow) { /* the question has been open a long time */ } const w = q.wrap, r = q.ans; const bs = [...w.querySelectorAll('.chs .chb')]; await sl(30); const t0 = Date.now(); bs[right ? r : (r + 1) % 3].click(); await sl(200); };
    const next = () => sl(1500);
    const rows = id => (O.save.alog[O.today()].e || []).filter(e => e[1] === id && e[6] === 'h');
    // A: 3 fast right -> offer (not before), "not now" -> normal level, no second offer
    mk('hero-a'); await sl(100); out.offerEarly = !!W().querySelector('.frhero');
    for (let k = 0; k < 3; k++) { await click(true); await next(); }
    out.offerA = !!W().querySelector('.frhero'); out.btnsA = W().querySelectorAll('.frhero button').length; out.sayA = F.said.includes(F.HERO.ask);
    W().querySelectorAll('.frhero button')[1].click(); await sl(200);
    out.afterNo = !W().querySelector('.frhero') && !!W().querySelector('.chs');
    for (let k = 0; k < 3; k++) { await click(true); await next(); } out.twice = !!W().querySelector('.frhero'); out.rowA = rows('hero-a').map(e => e[7]);
    // B: slow right answers -> no offer
    mk('hero-b'); await sl(100); for (let k = 0; k < 3; k++) { window.__quiz.wrap.querySelector('.tqc'); const qq = window.__quiz; await sl(30); /* make the question look old */ const cur = qq.wrap; cur.dispatchEvent(new Event('x')); const bs = [...qq.wrap.querySelectorAll('.chs .chb')]; const real = Date.now; Date.now = () => real() + 9000; bs[qq.ans].click(); Date.now = real; await sl(200); await next(); }
    out.slowOffer = !!W().querySelector('.frhero'); out.rowB = rows('hero-b').length;
    // C: yes -> hero round, a miss ends it without loss, back to the normal level
    mk('hero-c'); await sl(100); for (let k = 0; k < 3; k++) { await click(true); await next(); }
    W().querySelectorAll('.frhero button')[0].click(); await sl(200); out.heroOn = W().classList.contains('hero');
    const g0 = (O.save.gems | 0); await click(false); out.missEnds = !W().classList.contains('hero'); await sl(2800);
    out.afterMiss = !W().classList.contains('hero') && !!W().querySelector('.chs'); out.rowC = rows('hero-c').map(e => e[7]);
    return out; });
  ok('#681 no offer before 3 fast right answers; offered after them with two buttons (yes / not now), said aloud', !H.offerEarly && H.offerA && H.btnsA === 2 && H.sayA, JSON.stringify(H));
  ok('#681 "not now": the normal question goes on, never a second offer in the same mission, logged as hr n', H.afterNo && !H.twice && JSON.stringify(H.rowA) === '[{"hr":"n"}]', JSON.stringify([H.afterNo, H.twice, H.rowA]));
  ok('#681 slow right answers never trigger the offer', !H.slowOffer && !H.rowB);
  ok('#681 "yes": a hero round; a miss ends it at once, back to the normal level with no loss, logged (hr y, 0 of 1)', H.heroOn && H.missEnds && H.afterMiss && JSON.stringify(H.rowC) === '[{"hr":"y","ok":0,"n":1}]', JSON.stringify([H.heroOn, H.missEnds, H.afterMiss, H.rowC]));
  // #1550 notes 5-7 (PR #831): hero round left midway is logged; the offer line is honest for every quiz; gems + help hidden in the round
  const HM = await p.evaluate(async () => { window.__hero = true; window.__fast = true; const O = window.OREN, T = window.TAL, sl = ms => new Promise(r => setTimeout(r, ms)); const out = {};
    let n = 0; T.quiz({ id: 'hero-d', title: 't', n: 9, back: () => {}, gen: () => { n++; return { pr: 'שאלה ' + n, opts: ['א', 'ב', 'ג'], ans: n % 3, key: 'hero-d' + n }; } }); await sl(100);
    const W = () => window.__quiz.wrap;
    for (let k = 0; k < 3; k++) { await sl(30); [...W().querySelectorAll('.chs .chb')][window.__quiz.ans].click(); await sl(1700); }
    W().querySelectorAll('.frhero button')[0].click(); await sl(200); out.on = W().classList.contains('hero'); out.helpHidden = !W().querySelector('.helpq') && !document.querySelector('#sTal .helpq');
    const g0 = O.save.gems | 0; [...W().querySelectorAll('.chs .chb')][window.__quiz.ans].click(); await sl(300); out.gems = (O.save.gems | 0) - g0; out.oneTry = W().classList.contains('hero');
    O.showMap(); await sl(200);
    out.rows = (O.save.alog[O.today()].e || []).filter(e => e[1] === 'hero-d' && e[6] === 'h').map(e => e[7]); out.ask = window.FRIEND.HERO.ask; window.__hero = false; return out; });
  ok('#1550 hero round: help hidden, a right answer earns gems (3)', HM.on && HM.helpHidden && HM.gems >= 3, JSON.stringify(HM));
  ok('#1550 hero round left midway (the kid goes away) is logged once, with what was done so far', JSON.stringify(HM.rows) === '[{"hr":"y","ok":1,"n":1}]', JSON.stringify(HM.rows));
  ok('#1550 hero offer says what it is (one try, no help), not "harder questions"', !/קָשׁוֹת/.test(HM.ask) && /עֶזְרָה/.test(HM.ask), HM.ask);
  await p.evaluate(() => { window.__hero = false; });
  const HV = await p.evaluate(() => { const D = window.DAYLOG; return [D.rowHTML([600, 'sci-float', 0, 0, 0, 0, 'h', { hr: 'y', ok: 2, n: 3 }]), D.rowHTML([601, 'sci-float', 0, 0, 0, 0, 'h', { hr: 'n' }]), window.FRIEND.speakList().includes(window.FRIEND.HERO.ask), window.FRIEND.HERO.ask, window.FRIEND.HERO.yes, window.FRIEND.HERO.no]; });
  ok('#681 the parent view shows the answer and the round; kid text has nikud and is in the pregen list', /אתגר גיבורים: 2 מתוך 3/.test(HV[0]) && /דחה אתגר גיבורים/.test(HV[1]) && HV[2] && [HV[3], HV[4], HV[5]].every(t => NIK.test(t)), HV.slice(0, 2).join(' | '));
  // --- #663 the story comes across: opening, chase strip, one-tap "what happened" ---
  const st663 = await p.evaluate(async () => { const O = window.OREN, T = window.TAL, F = window.FRIEND, M = window.STORYMIX; window.__mixIntro = true; delete O.save.mixIntro;
    const d = T.dailyEnsure(); d.t = ['read-first', 'math']; d.done = [0, 0]; O.save.mix = { c: 1, s: 1 }; O.showMap(); await new Promise(r => setTimeout(r, 500));   // the map's own screen event first, then ONE stepStart on a fresh strip
    F.stepStart(0); let ic1; const ov = document.querySelector('.frintro'), txt = ov ? ov.textContent : '', btn = ov && ov.querySelector('button');
    const held = F._lead(''); if (btn) btn.click(); O.save.mix = { c: 2, s: 3 }; window.PATHBAR && window.PATHBAR.render(); ic1 = (document.querySelector('#frPath .fpc') || {}).textContent; const gone = !document.querySelector('.frintro'), seen = O.save.mixIntro;
    const lines = F.speakList(), again = F.mixIntro();
    const strip = document.querySelector('#frPath'), ic = strip && strip.querySelector('.fpc');
    strip.click(); const cc = document.querySelector('.frchase'), ct = cc ? cc.textContent : '';
    const want = M.scene({ c: 2, s: 2 }).close, nxt = M.scene({ c: 2, s: 3 }).open; const pic = !!(cc && cc.querySelector('svg'));
    cc && cc.querySelector('button').click(); const closed = !document.querySelector('.frchase');
    O.save.mix = { c: 1, s: 1 }; const first = F.chase(); O.save.mix = { c: 1, s: 1 }; delete window.__mixIntro;
    return { txt, held, gone, seen, again, ic: ic1, ct, want, nxt, pic, closed, first, lines, all: M.SCRIPT.flatMap((ch, c) => ch.sc.map((_, i) => F.chase({ c: c + 1, s: i + 1 }))).length }; });
  ok('#663 first time: an opening with the Mixer (who) and what to do, one button, the first scene line waits', /הַמְּבַלְבֵּל/.test(st663.txt) && /מִשִּׂימָה/.test(st663.txt) && st663.held === '', JSON.stringify([st663.txt, st663.held]));
  ok('#663 the button closes it (skip), it is not shown again', st663.gone && st663.seen === 1 && st663.again === false);
  ok('#663 the strip shows the chapter icon', st663.ic === '🕰️', st663.ic);
  ok('#663 a tap on the strip: the chase card with a picture, what happened (closing line of the last scene) and what is next', st663.pic && st663.ct.includes(st663.want) && st663.ct.includes(st663.nxt) && st663.closed, st663.ct);
  // --- #1571 the opening card is HEARD: the mission starts only after its button (a path step, as the home play button starts it) ---
  const o1571 = await p.evaluate(async () => { const O = window.OREN, T = window.TAL, F = window.FRIEND, w = ms => new Promise(r => setTimeout(r, ms)); window.__mixIntro = true; const out = {};
    const said = []; const say0 = O.say; O.say = function (t) { said.push(String(t)); return say0.apply(this, arguments); };
    let cur0 = false; const run = async (ids, back) => { delete O.save.mixIntro; O.save.mix = { c: 1, s: 1 }; const d = T.dailyEnsure(); d.t = ids; d.done = ids.map(() => 0); O.showMap(); await w(500); said.length = 0; const sn0 = String(O.sayNow || '') + String(O.leadTxt || '');
      window.TAL_step(0); await w(300); const up = !!document.querySelector('.frintro'), scr = (document.querySelector('.screen.on, .scr.on') || {}).id, cur = window.__sq && window.__sq.cur && window.__sq.cur.t; cur0 = /הַמְּבַלְבֵּל/.test(String(cur || '')) || /הַמְּבַלְבֵּל/.test(String(O.sayNow || '')); const during = said.slice().concat(cur ? [String(cur)] : []); await w(1500); const during2 = said.slice();
      const mixLine = during.some(x => /הַמְּבַלְבֵּל/.test(x)), other = during2.filter(x => !/הַמְּבַלְבֵּל|בּוֹנִים סְפִינָה|מְקָרֶבֶת/.test(x)); const sn = String(O.sayNow || '') + String(O.leadTxt || ''); if (sn !== sn0) other.push('sayNow:' + sn);
      if (back) { history.back(); await w(600); const stuck = !!document.querySelector('.frintro'); said.length = 0; await w(1500); return { up, mixLine, other, stuck, later: said.length, unseen: !O.save.mixIntro }; }
      said.length = 0; const seen = new Set(); const poll = setInterval(() => { const c = window.__sq && window.__sq.cur; if (c && c.t) seen.add(String(c.t)); if (O.sayNow) seen.add(String(O.sayNow)); }, 20); document.querySelector('.frintro button').click(); await w(2500); clearInterval(poll); said.push(...seen); const gone = !document.querySelector('.frintro'); return { up, mixLine, curOpen: cur0, other, gone, after: said.filter(x => !/זֶה הַמְּבַלְבֵּל|בּוֹנִים סְפִינָה|מְקָרֶבֶת/.test(x)).length }; };
    const s0 = O.save.s, st0 = JSON.stringify(O.save.story); O.save.s = {}; out.math = await run(['math', 'read-first'], false); O.save.s = s0;   // a fresh save: a math level is open (else the step opens the journey)
     out.non = await run(['read-first', 'math'], false); out.back = await run(['read-first', 'math'], true);
    O.say = say0; window.__mixIntro = false; return out; });
  ok('#1571 math first step: the opening line is spoken, nothing else while the card is up, the mission speaks after "יוֹצְאִים!"', o1571.math.up && o1571.math.mixLine && o1571.math.curOpen && !o1571.math.other.length && o1571.math.gone && o1571.math.after > 0, JSON.stringify(o1571.math));
  ok('#1571 non-math first step: same', o1571.non.up && o1571.non.mixLine && o1571.non.curOpen && !o1571.non.other.length && o1571.non.gone && o1571.non.after > 0, JSON.stringify(o1571.non));
  ok('#1571 back while the card is up: no stuck card and the mission never starts', o1571.back.up && !o1571.back.stuck && o1571.back.later === 0, JSON.stringify(o1571.back));
  ok('#3938 back while the card is up: the opening is not marked seen (shows again next time)', o1571.back.unseen === true, JSON.stringify(o1571.back));
  // --- #1565 the opening once per family; each finished step moves the story one scene; the log and the parent line show it ---
  const s1565 = await p.evaluate(() => { const O = window.OREN, F = window.FRIEND, M = window.STORYMIX; window.__mixIntro = true;
    O.save.mix = { c: 1, s: 1 }; delete O.save.mixIntro; const a = F.mixIntro(); const b = F.mixIntro(), flag = O.save.mixIntro; document.querySelectorAll('.frintro').forEach(e => e.remove());
    delete O.save.mixIntro; O.save.mix = { c: 4, s: 2 }; const old = F.mixIntro();   // an old save past 1.1 without the flag: no opening
    O.save.mix = { c: 1, s: 1 }; M.advance(); M.advance(); M.advance(); const m3 = O.save.mix; window.__mixIntro = false;
    return { a, b, old, m3, line: M.parentLine(), flag }; });
  ok('#1565 the opening shows once, never for a save already past scene 1.1', s1565.a === true && s1565.b === false && s1565.old === false && s1565.flag === 1, JSON.stringify(s1565));
  ok('#1565 three finished steps move the story three scenes; the parent line says where it is', s1565.m3.c === 1 && s1565.m3.s === 4 && /^הסיפור: פרק 1 \(.+\), סצנה 4$/.test(s1565.line), JSON.stringify([s1565.m3, s1565.line]));
  await p.evaluate(() => { window.OREN.save.mix = { c: 1, s: 1 }; });
  ok('#663 chapter start: nothing happened yet (no past lines)', st663.first && st663.first.past.length === 0);
  ok('#663 all opening/chase lines have nikud and are in the pregen list', st663.lines.filter(x => /[א-ת]/.test(x) && !NIK.test(x)).length === 0 && st663.lines.some(x => x.includes('מִשִּׂימָה')) && st663.all === 60);
  // --- #1560 positive moments: three kinds, each at most once per session, at most one per 60 s in all ---
  const pm = await p.evaluate(() => { const F = window.FRIEND, S = window.OREN.save, out = {}; F.posReset(); F._own(); S.fwk = null;
    const go = c => { F.onCorrect(c); return F.last; };
    out.plain = go({ tries: 0, m: 'math' });                        // an ordinary right answer: the usual line
    out.hard = go({ tries: 0, m: 'math', hard: true });             // a hard one solved alone
    out.gap = go({ tries: 1, m: 'math' });                          // 60 s rule: the retry praise waits
    F.posReset(); F._own(); out.retry = go({ tries: 1, m: 'math' });
    F._own(); out.retry2 = go({ tries: 2, m: 'math' });             // same kind again in this session: not again
    F.posReset(); F._own(); S.fwk = { w: Math.floor(Date.now() / 6048e5), c: { math: [10, 9] }, p: { math: [10, 5] } }; out.up = go({ tries: 0, m: 'math' });
    out.lines = Object.values(F.POSL); out.sp = F.speakList(); return out; });
  ok('#1560 an ordinary right answer gets the usual line, no extra praise', pm.plain && !pm.lines.includes(pm.plain), pm.plain);
  ok('#1560 a hard question solved alone: specific praise', pm.hard === 'פָּתַרְתָּ אֶת זֶה לְבַד, כָּל הַכָּבוֹד!', pm.hard);
  ok('#1560 at most one positive line per 60 s: the retry praise right after waits', !pm.lines.includes(pm.gap), pm.gap);
  ok('#1560 a retry that works: a small celebration; each kind once per session', pm.retry === pm.lines[2] && !pm.lines.includes(pm.retry2), JSON.stringify([pm.retry, pm.retry2]));
  ok('#1560 accuracy up on a topic this week: "you improved" line', pm.up === pm.lines[1], pm.up);
  ok('#1560 the three lines have nikud and are pre-generated (speak list)', pm.lines.length === 3 && pm.lines.every(t => NIK.test(t) && pm.sp.includes(t)));
  // --- #2215 the story advances on every finished scene step, also when the kid leaves fast / the page reloads / a second device already moved it; the same opening never repeats ---
  const s2215 = await p.evaluate(async () => { const O = window.OREN, T = window.TAL, F = window.FRIEND, M = window.STORYMIX, w = ms => new Promise(r => setTimeout(r, ms)); const out = {};
    O.save.story.intro = 1; O.save.mixIntro = 1; const fresh = ids => { O.save.mix = { c: 1, s: 1 }; const d = T.dailyEnsure(); d.t = ids; d.done = ids.map(() => 0); d.bs = 0; delete d.sp; O.persist(); return d; };
    const fin = (d, i) => { d.done[i] = 1; O.emit('levelDone', { id: 'x', type: 'learn' }, 2); };
    // A: finish and leave inside the 600 ms the closing line waits: the step is done, so the story moves one scene, once
    let d = fresh(['math', 'read-first']); F.stepStart(0); fin(d, 0); O.showMap(); await w(900); out.leave = M.idx(M.pos());
    // the next step then plays scene 1.2 (not the opening of 1.1 again)
    F.stepStart(1); out.nextScene = M.scene().open; out.first = M.SCRIPT[0].sc[0][0];
    // B: the step was started, the kid went home (the friend forgot it) and finished the mission another way
    d = fresh(['math', 'read-first']); F.stepStart(0); O.showMap(); await w(100); fin(d, 0); await w(900); F.stepStart(1); out.lost = M.idx(M.pos());
    // C: the other device already finished this step and moved the story (mix merged, done mark copied): no second move
    d = fresh(['math', 'read-first']); F.stepStart(0); O.save.mix = { c: 1, s: 2 }; d.done[0] = 1; O.showMap(); await w(100); F.stepStart(1); out.twoDev = M.idx(M.pos());
    // D: the normal case still moves exactly one scene and keeps the closing line of the scene that was played
    d = fresh(['math', 'read-first']); F.stepStart(0); const close = M.scene().close; fin(d, 0); await w(900); out.normal = M.idx(M.pos()); out.close = close;
    // E: a step finished twice (replayed) never moves it twice
    fin(d, 0); await w(900); F.stepCheck(); out.twice = M.idx(M.pos());
    // G (#4410) the guard in stepCheck on its own: this device plays the step, the other device moves the story, then this device finishes: no second move
    d = fresh(['math', 'read-first']); F.stepStart(0); O.save.mix = { c: 1, s: 2 }; fin(d, 0); F.stepCheck(); await w(900); out.guard = M.idx(M.pos());
    O.save.mix = { c: 1, s: 1 }; return out; });
  ok('#4410 other device moved the story, then this device finishes its step: the story moves once, not twice', s2215.guard === 2, JSON.stringify(s2215));
  ok('#2215 finish and leave fast: the story moved one scene', s2215.leave === 2, JSON.stringify(s2215));
  ok('#2215 ...and the next step plays another scene, not the same opening again', !!s2215.nextScene && s2215.nextScene !== s2215.first, s2215.nextScene);
  ok('#2215 the friend forgot the step (went home) and it was finished anyway: the story still moved one scene', s2215.lost === 2, JSON.stringify(s2215));
  ok('#2215 two devices: the other device already moved the story past this scene: no second move', s2215.twoDev === 2, JSON.stringify(s2215));
  ok('#2215 the normal finish moves one scene, a replay of the same step never moves it again', s2215.normal === 2 && s2215.twice === 2, JSON.stringify(s2215));
  // reload: the save holds "finished, not yet moved"; the page that opens it moves the story once, and the next step plays scene 1.2
  const rl2215 = await p.evaluate(async () => { const O = window.OREN, T = window.TAL, F = window.FRIEND, w = ms => new Promise(r => setTimeout(r, ms)); O.save.story.intro = 1; O.save.mixIntro = 1; O.save.mix = { c: 1, s: 1 };
    const d = T.dailyEnsure(); d.t = ['math', 'read-first']; d.done = [0, 0]; d.bs = 0; delete d.sp; F.stepStart(0); d.done[0] = 1; O.persist(); await w(50); return localStorage.getItem('oren4-v1'); });
  const rr = await reopen(rl2215, async () => { const T = window.TAL, F = window.FRIEND, M = window.STORYMIX, d = T.dailyEnsure(); F.stepStart(1); const a = M.idx(M.pos()), sc = M.scene().open; F.stepStart(1); return { a, b: M.idx(M.pos()), sc, d: d.done.slice() }; });
  ok('#2215 after a reload the finished step moved the story once (never twice), the next step plays scene 1.2', rr.r.a === 2 && rr.r.b === 2 && !rr.e2.length, JSON.stringify(rr));
  // the next day: the story is where it was (same scene), a step of the new day moves it once
  const nd = await p.evaluate(async () => { const O = window.OREN, T = window.TAL, F = window.FRIEND, M = window.STORYMIX, w = ms => new Promise(r => setTimeout(r, ms)); O.save.mix = { c: 2, s: 3 };
    O.save.daily.d = '2000-01-01'; const d = T.dailyEnsure(); d.t = ['math', 'read-first']; d.done = [0, 0]; d.bs = 0; const before = M.idx(M.pos()); F.stepStart(0); d.done[0] = 1; O.emit('levelDone', { id: 'x', type: 'learn' }, 2); await w(900); const after = M.idx(M.pos()); O.save.mix = { c: 1, s: 1 }; return { before, after, today: d.d !== '2000-01-01' }; });
  ok('#2215 next day: the story stays on the same scene until a step finishes, then moves exactly one', nd.today && nd.after === nd.before + 1, JSON.stringify(nd));
  // --- #2239 wrong attempts: short first line, a DIFFERENT hint on the second, then silence; rapid taps never repeat a line ---
  const wr = await p.evaluate(async () => { const F = window.FRIEND, w = ms => new Promise(r => setTimeout(r, ms)); F._own(); const seq = [];
    F.question({ word: '' }, document.body, { id: 'math', i: 0 }); await w(50);
    for (let t = 1; t <= 4; t++) { F.said.length = 0; const n0 = 0; F.onWrong({ tries: t, m: 'math' }); await w(1700); seq.push(F.said.slice(n0)); }
    F.said.length = 0; const n1 = 0; F.question({ word: '' }, document.body, { id: 'math', i: 1 }); for (let k = 0; k < 3; k++) { F.reset(); F.onWrong({ tries: 1, m: 'math' }); } await w(100);
    return { seq, rapid: F.said.slice(n1) }; });
  ok('#2239 wrong attempt 1 and 2 speak two DIFFERENT lines, attempt 3 and 4 are silent', wr.seq[0].length === 1 && wr.seq[1].length === 1 && wr.seq[0][0] !== wr.seq[1][0] && !wr.seq[2].length && !wr.seq[3].length, JSON.stringify(wr.seq));
  ok('#2239 rapid wrong taps never say the same line twice in a row', wr.rapid.length <= 1, JSON.stringify(wr.rapid));
  ok('#2239 the hint lines all have nikud and are in the pregen list', await p.evaluate(() => { const F = window.FRIEND, sl = F.speakList(); return F.HINTS.length >= 3 && F.HINTS.every(t => /[\u05b0-\u05c7]/.test(t) && sl.includes(t)); }));
  // --- #2239 the four moments on question activities, each cue at most once; never over the narrator; never on its own ---
  const mo = await p.evaluate(async () => { const F = window.FRIEND, O = window.OREN, w = ms => new Promise(r => setTimeout(r, ms)), kind = F.KINDS.find(k => k.k === 'eng');
    const cnt = t => F.log.filter(x => x === t).length;
    O.save.frk = {}; F._own(); F.log.length = 0; const q = { word: '' };
    F.question(q, document.body, { id: 'eng-x', i: 0 }); await w(400); F.question(q, document.body, { id: 'eng-x', i: 1 }); await w(400);
    const start = cnt(kind.intro);                                                      /* start: said once, not again on the next question */
    F.log.length = 0; F.said.length = 0; const a = F.onWrong({ tries: 1, m: 'eng-x' }), b = F.onWrong({ tries: 2, m: 'eng-x' }); F.onWrong({ tries: 3, m: 'eng-x' }); await w(1700);
    const hints = F.log.filter(x => x !== a);                                          /* stuck: one hint on the 2nd miss, nothing after */
    const kindHint = b !== F.HARD && F.HINTS.includes(b);
    /* a next question of the same mission: the hint now fits the kind (English: listen again), not the picture / counting lines */
    F.question(q, document.body, { id: 'eng-x', i: 1 }); F.onWrong({ tries: 1, m: 'eng-x' }); const k2 = F.onWrong({ tries: 2, m: 'eng-x' });
    F.question(q, document.body, { id: 'math', i: 1 }); F.onWrong({ tries: 1, m: 'math' }); const k3 = F.onWrong({ tries: 2, m: 'math' });
    F.question(q, document.body, { id: 'zzz-unknown', i: 1 }); F.onWrong({ tries: 1 }); const k4 = F.onWrong({ tries: 2 });
    /* never over the narrator: with the speech line busy no friend line of its own is started; once free it is */
    O.save.frk = {}; O.sayNow = ''; F._own(); F.log.length = 0; window.__sq = { cur: {}, list: [] };
    F.question(q, document.body, { id: 'zzz-unknown', i: 0 }); await w(300); const over = F.log.length; window.__sq = null;
    F._own(); O.sayNow = ''; F.question(q, document.body, { id: 'zzz-unknown2', i: 0 }); await w(300); const free = F.log.filter(x => x === F.START).length;
    /* never on its own: nothing is said by itself while the kid does nothing */
    const n0 = F.log.length, s0 = F.said.length; await w(1500);
    return { start, hints: hints.length, kindHint, k2, k3, k4, over, free, idle: F.log.length - n0 + F.said.length - s0, hintK: F.HINTS.length }; });
  const hk = await p.evaluate(() => window.FRIEND.HINT_K);
  ok('#2239 start cue: said once for a new kind, not again on the next question', mo.start === 1, JSON.stringify(mo));
  ok('#2239 stuck: one hint on the 2nd miss, nothing on the 3rd', mo.hints === 1, JSON.stringify(mo));
  ok('#2239 the hint fits the kind of question (English: listen again; math: count; unknown: read again; never count on English)', hk.eng === mo.k2 && hk.math === mo.k3 && mo.k4 !== mo.k3 && mo.k4 !== mo.k2, JSON.stringify(mo));
  ok('#2239 no friend line starts over the narrator; the same moment with a free line does speak', mo.over === 0 && mo.free === 1, JSON.stringify(mo));
  ok('#2239 no friend line repeats by itself while the kid does nothing', mo.idle === 0, JSON.stringify(mo));
  // --- #2239 core math (playLevel, which never calls FRIEND.question): the miss count is per question, not per level ---
  const cm = await p.evaluate(async () => { const O4 = window.__oren4, O = window.OREN, F = window.FRIEND, w = ms => new Promise(r => setTimeout(r, ms));
    const lv = O4.ALLLV.find(l => l.id === 'add-2-0'); if (!lv) return { nolv: 1 };
    const q = () => ({ k: 'bin', l: 8, op: '+', r: 5, res: 13, miss: 'res', ans: 13 }); const outs = [], orig = F.onWrong;
    F.onWrong = c => { const r = orig(c); outs.push({ r, final: !!(c && c.final) }); return r; };
    const guard = async () => { for (let k = 0; k < 80 && O.tapTooSoon && O.tapTooSoon(); k++) await w(50); };
    const ans = async v => { await guard(); O4.play.boxes[0].val = String(v); document.querySelector('#sPlay .key[data-k="go"]').click(); await w(150); };
    try { if (window.HELP) HELP.cfg.idle = 600000; O4.playLevel(lv, [q(), q(), q()]); await w(300);
      await ans(5); await ans(13); for (let k = 0; k < 60 && O4.play.i < 1; k++) await w(50); const i1 = O4.play.i;   /* question 1: one miss, then right */
      await ans(5); await ans(4);                                                                                    /* question 2: two misses */
      return { i1, outs, hints: F.HINTS }; } finally { F.onWrong = orig; if (window.HELP) HELP.stop(); O.showMap(); } });
  await sleep(300);
  const cmo = cm.outs || [], WL = FX.ev.wrong;
  ok('#2239 core math: a miss on the NEXT question gets the short first line again, not the hint and not silence', cm.i1 === 1 && cmo.length === 3 && cmo[0].r === WL && cmo[1].r === WL, JSON.stringify(cm));
  ok('#2239 core math: the 2nd miss on that question gets the different hint', cmo.length === 3 && cmo[2].r !== WL && (cm.hints || []).includes(cmo[2].r), JSON.stringify(cm));
  // --- #2239 the return moment (back after RX.BREAK) on a question activity: welcome at most once, never over the narrator ---
  const rb = await p.evaluate(async () => { const F = window.FRIEND, O = window.OREN, T = window.TAL, w = ms => new Promise(r => setTimeout(r, ms)), B = F.react.lines.back, sp = T.spk(B);
    const row = () => { const r = document.createElement('div'); r.className = 'chs'; r.innerHTML = '<button class="chb">1</button>'; document.body.appendChild(r); return r; };
    const nA = window.__noAuto, rows = []; window.__noAuto = 0; F.react.log.length = 0; F.said.length = 0; O.sayNow = 'Q'; O.save.frt = Date.now() - 3 * 3600e3;
    rows.push(row()); await w(60); const first = { log: F.react.log.slice(), front: String(O.sayNow).startsWith(sp), friendVoice: F.said.filter(s => s === sp).length };
    O.sayNow = 'Q'; rows.push(row()); await w(60); const again = { log: F.react.log.slice(), front: String(O.sayNow).startsWith(sp) };
    F.react.log.length = 0; O.sayNow = 'Q'; O.save.frt = Date.now(); rows.push(row()); await w(60); const noBreak = F.react.log.slice();
    rows.forEach(r => r.remove()); window.__noAuto = nA; O.sayNow = ''; return { first, again, noBreak }; });
  ok('#2239 return after a break: one welcome, put in front of the question in the narrator\'s line (never over it, not in the friend\'s own voice)', rb.first.log.join() === 'back' && rb.first.front && rb.first.friendVoice === 0, JSON.stringify(rb));
  ok('#2239 return after a break: the welcome is at most once (the next question has none)', rb.again.log.join() === 'back' && !rb.again.front, JSON.stringify(rb));
  ok('#2239 no break: no welcome', !rb.noBreak.length, JSON.stringify(rb));
  // --- #2262 the story intro matches the mission that plays (neutral line on a mismatch), never a stale cue, never over an instruction; scene + mission ids in the log ---
  const s2262 = await p.evaluate(async () => { const O = window.OREN, T = window.TAL, F = window.FRIEND, M = window.STORYMIX; const out = {}; const log = []; const old = O.track; O.track = (k, d) => { if (k === 'lead') log.push(d); return old && old.apply(O, [k, d]); };
    O.save.story.intro = 1; O.save.mixIntro = 1; const fresh = (ids, mix) => { O.save.mix = mix; const d = T.dailyEnsure(); d.t = ids; d.done = ids.map(() => 0); d.bs = 0; delete d.sp; O.persist(); return d; };
    const neutral = M.neutral, open = c => M.SCRIPT[c[0] - 1].sc[c[1] - 1][0];
    // A: matching mission (scene 1.1 is a math scene, the step is math): the intro is the scene's own opening, logged with scene + mission ids
    fresh(['math', 'read-first'], { c: 1, s: 1 }); F._lead(''); F.stepStart(0); out.matchLead = F._lead(''); out.matchLog = log.slice(-1)[0];
    // B: mismatching mission (scene 1.3 is read, a math step has no math scene left to swap in): one short neutral line, not the reading scene's opening
    fresh(['math', 'read-first'], { c: 1, s: 3 }); F._lead(''); F.stepStart(0); out.misLead = F._lead(''); out.misLog = log.slice(-1)[0];
    // C: mission switch: the mismatch cue from B is not reused by the next step (a matching one), and a step that is not a scene leaves no cue
    F._lead('STALE'); F.stepStart(1); out.switchLead = F._lead(''); out.switchLog = log.slice(-1)[0];
    F._lead('STALE'); fresh(['math', 'tog:x'], { c: 1, s: 1 }); F.stepStart(1); out.togLead = F._lead('');
    // D: the cue is said before the instruction in one utterance, never over it
    fresh(['math'], { c: 1, s: 1 }); O.sayNow = 'INSTR'; F.stepStart(0); out.sayNow0 = O.sayNow;
    out.neutral = neutral; out.open11 = open([1, 1]); out.open13 = open([1, 3]); O.save.mix = { c: 1, s: 1 }; O.track = old; return out; });
  ok('#2262 matching mission: the intro is the scene\'s own opening line', !!s2262.matchLead && s2262.matchLead.includes(s2262.open11), JSON.stringify(s2262));
  ok('#2262 mismatching mission: one short neutral line, not the other mission\'s opening', !!s2262.neutral && s2262.misLead.endsWith(s2262.neutral) && !s2262.misLead.includes(s2262.open13), JSON.stringify(s2262));
  ok('#2262 mission switch: no stale cue is reused', !s2262.switchLead.includes('STALE') && s2262.switchLead !== s2262.misLead && s2262.togLead === '', JSON.stringify([s2262.switchLead, s2262.togLead]));
  ok('#2262 the cue is never spoken over an instruction (it never replaces or joins the instruction text)', s2262.sayNow0 === 'INSTR', s2262.sayNow0);
  ok('#2262 the synthetic log names the scene and the mission ids', s2262.matchLog && s2262.matchLog.why === 'fit' && s2262.matchLog.sc === '1.1' && s2262.matchLog.st === 'math' && s2262.misLog && s2262.misLog.sc === '1.3' && s2262.misLog.st === 'math' && s2262.misLog.why === 'nofit', JSON.stringify([s2262.matchLog, s2262.misLog]));
  const rl2262 = await p.evaluate(async () => { const O = window.OREN, T = window.TAL, F = window.FRIEND; O.save.story.intro = 1; O.save.mixIntro = 1; O.save.mix = { c: 1, s: 3 }; const d = T.dailyEnsure(); d.t = ['math']; d.done = [0]; d.bs = 0; delete d.sp; O.persist(); return localStorage.getItem('oren4-v1'); });
  const rr2262 = await reopen(rl2262, async () => { const T = window.TAL, F = window.FRIEND, M = window.STORYMIX; T.dailyEnsure(); F.stepStart(0); return { lead: F._lead(''), neutral: M.neutral }; });
  ok('#2262 after a reload the mismatching mission still gets the neutral line', rr2262.r.lead.endsWith(rr2262.r.neutral) && !rr2262.e2.length, JSON.stringify(rr2262));
  // --- #2352 one answer = one automatic feedback (fast taps never stack), skipped audio still shows the visible move, replay / read-aloud stay, story intro matches the mission ---
  const q2352 = await p.evaluate(async () => { const O = window.OREN, T = window.TAL, F = window.FRIEND, w = ms => new Promise(r => setTimeout(r, ms)); const out = {};
    O.save.story.intro = 1; O.save.mixIntro = 1; O.save.mix = { c: 1, s: 1 }; const d = T.dailyEnsure(); d.t = ['read-first', 'read-first']; d.done = [0, 0]; d.bs = 0; delete d.sp; O.persist(); window.__fast = true;
    window.TAL_step(0); await w(900); const tap = async (right, n) => { for (let i = 0; i < 40 && O.tapTooSoon && O.tapTooSoon(); i++) await w(50);
      const q = window.__quiz, ch = [...q.wrap.querySelector('.chs').children], k = right ? q.ans : ch.findIndex((x, j) => j !== q.ans && !x.disabled); speechSynthesis.log = []; F.log.length = 0; const l0 = 0;   /* the log keeps only the last 50 lines: count from empty */
      let calls = 0; const so = O.say; O.say = function () { calls++; return so.apply(this, arguments); };   /* speechSynthesis.log stays empty under __fast: count the real say calls */
      for (let i = 0; i < n; i++) ch[k].click(); await w(60); O.say = so; return { lines: F.log.length - l0, said: calls, ev: F.lastEvent, bar: !!document.querySelector('#sTal .bar, #sTal .bub, .frc .bub, .frbub') }; };
    out.rdb = document.querySelectorAll('#sTal .rdb, #sTal .hagain').length; out.rdbOk = [...document.querySelectorAll('#sTal .rdb, #sTal .hagain')].every(x => x.offsetParent !== null);
    let said = 0; const sn = O.say; O.say = function () { said++; return sn.apply(this, arguments); }; const rb = document.querySelector('#sTal .rdb, #sTal .hagain'); if (rb) rb.click(); await w(100); out.replaySaid = said; O.say = sn;
    out.wrong = await tap(false, 3); const oldQ = window.__quiz; d.done = [0, 0]; O.persist(); window.TAL_step(0); for (let i = 0; i < 60 && window.__quiz === oldQ; i++) await w(50); await w(500); out.right = await tap(true, 3); O.showMap(); return out; });
  ok('#2352 a wrong answer tapped three times fast gives one automatic feedback, not a stack', q2352.wrong.lines === 1 && q2352.wrong.said <= 1, JSON.stringify(q2352.wrong));
  ok('#2352 a right answer tapped three times fast gives one automatic feedback, not a stack', q2352.right.lines === 1 && q2352.right.said <= 1, JSON.stringify(q2352.right));
  ok('#2352 the replay / read-aloud controls stay on the screen and replay on a tap', q2352.rdb >= 1 && q2352.rdbOk && q2352.replaySaid >= 1, JSON.stringify([q2352.rdb, q2352.rdbOk, q2352.replaySaid]));
  // skipped audio: the speech engine never ends an utterance and drops all of them; the visible move (the answer marked, the friend's bubble) still shows and the game goes on
  const sk2352 = await p.evaluate(async () => { const O = window.OREN, T = window.TAL, F = window.FRIEND, w = ms => new Promise(r => setTimeout(r, ms)); const d = T.dailyEnsure(); d.t = ['read-first', 'read-first']; d.done = [0, 0]; d.bs = 0; O.persist();
    window.TAL_step(0); await w(900); speechSynthesis.speak = () => {}; for (let i = 0; i < 40 && O.tapTooSoon && O.tapTooSoon(); i++) await w(50);
    const q = window.__quiz, ch = [...q.wrap.querySelector('.chs').children]; ch[q.ans].click(); await w(80); const marked = ch[q.ans].classList.contains('ok'), bub = !!document.querySelector('.frc .frb, .frc .bub, .frbub') || !!F.last;
    await w(1800); const moved = !q.wrap.isConnected || window.__quiz !== q || [...q.wrap.querySelectorAll('.chs .chb')].every(x => !x.classList.contains('ok')); O.showMap(); return { marked, bub, moved }; });
  ok('#2352 skipped audio: the visible move shows (answer marked, friend line) and the game goes on', sk2352.marked && sk2352.bub && sk2352.moved, JSON.stringify(sk2352));
  // the story intro for every mission that plays: its scene's own opening, or the one neutral line; never another scene's opening
  const si2352 = await p.evaluate(() => { const O = window.OREN, T = window.TAL, F = window.FRIEND, M = window.STORYMIX; O.save.story.intro = 1; O.save.mixIntro = 1; const bad = []; let n = 0;
    const ids = (T.dailyPool ? T.dailyPool() : []).concat(Object.keys(T.ACT)).filter((x, i, a) => a.indexOf(x) === i).slice(0, 70);   /* ~2 scenes (a math one, a reading one) per mission */
    for (const id of ids) for (const ps of [[1, 1], [1, 3]]) { O.save.mix = { c: ps[0], s: ps[1] }; const d = T.dailyEnsure(); d.t = ['read-first', id]; d.done = [1, 0]; d.bs = 0; delete d.sp; O.persist(); F._lead('');
      const fit = M.fit(id); F.stepStart(1); const sc = M.scene(), lead = F._lead(''); F._lead(''); n++;   /* the scene that plays (a matching one may be swapped in, #2262) */
      if (!lead || !(lead.includes(sc.open) || lead.includes(M.neutral)) || (!fit && lead.includes(sc.open))) bad.push(id + '@' + sc.c + '.' + sc.s); }
    O.save.mix = { c: 1, s: 1 }; return { n, bad: bad.slice(0, 8) }; });
  ok('#2352 story intro matches the mission that plays on every screen (' + si2352.n + ' mission x scene pairs)', si2352.n > 20 /* the walk is capped for time */ && !si2352.bad.length, JSON.stringify(si2352));
  // --- #6118 help steps 1 and 2 with the friend shown: every generic line he says is in his own voice list ---
  const hv6118 = await p.evaluate(() => { const O4 = window.__oren4, H = window.HELP, F = window.FRIEND, said = [], orig = F.hint; O4.playLevel(O4.ALLLV.find(l => l.id === 'add-2-0')); H.stop();
    const host = document.querySelector('#sPlay .left'), row = document.createElement('div'); row.innerHTML = '<button>1</button><button>2</button><button>3</button>'; let refused = 0;
    F.hint = (h, sp) => { const r = orig(h, sp); if (r) said.push(sp); else refused++; return r; };
    try { for (const topic of ['math', 'read', 'know']) for (const auto of [0, 1]) { const b = H.button(host, { topic }); if (auto) b.offer(); else b.tap(); b.tap(); }
      const m = H.mc(host, { row, ans: 0, topic: 'know' }); m.tap(); m.tap(); m.el.remove(); } finally { F.hint = orig; }
    const v = F.voiceList(); return { n: new Set(said).size, refused, elim: said.some(x => x.includes(H.BT.elim)), miss: [...new Set(said)].filter(x => !v.includes(x)) }; });
  ok('#6118 every generic help line of steps 1 and 2 (math, read, know; tapped and offered; one answer removed) is in the friend\'s voice list', hv6118.n === 10 && !hv6118.refused && hv6118.elim && !hv6118.miss.length, JSON.stringify(hv6118));
  // #6250 tap the help button on the activity itself and capture speech accepted by the friend.
  const activityHelp = await p.evaluate(async () => {
    const F = window.FRIEND, T = window.TAL, original = F.hint;
    const listed = new Set(F.voiceList()), failures = [];
    let said = [];
    F.hint = (html, line, ms) => {
      const accepted = original(html, line, ms);
      if (accepted) said.push(line);
      return accepted;
    };
    const tapHelp = label => {
      const help = document.querySelector('#sTal .helpbtn');
      if (!help) {
        failures.push(label + ': no help button');
        return;
      }
      said = [];
      help.click();
      help.click();
      if (said.length !== 2) failures.push(label + ': friend said ' + said.length + ' of 2 lines');
      for (const line of said) {
        if (!listed.has(line)) failures.push(label + ': ' + line);
      }
    };
    try {
      for (const id of ['sci-phys', 'sci-bio', 'sci-chem', 'shop-coins', 'bridge-measure', 'pizza-share',
        'place-blocks', 'array-share', 'fraction-forms', 'chess-board']) {
        document.querySelector('#ov').hidden = true;
        T.ACT[id].run(() => {});
        if (id !== 'chess-board') {
          tapHelp(id);
          continue;
        }
        for (let task = 0; task < 6; task++) {
          tapHelp(id + ' task ' + (task + 1));
          if (task === 5) break;
          window.CHESS.cur.solve();
          for (let tries = 0; tries < 100 && window.__quiz.i === task; tries++) {
            await new Promise(resolve => setTimeout(resolve, 50));
          }
          if (window.__quiz.i !== task + 1) {
            failures.push(id + ': could not reach task ' + (task + 2));
            break;
          }
        }
      }
    } finally { F.hint = original; }
    return failures;
  });
  ok('#6250 both activity help lines are in the friend\'s voice list', !activityHelp.length, activityHelp.join(' | '));
  // --- #6406 on tall and short phones, every help tap on the chess light/dark task keeps the controls on screen and clear ---
  // A fresh light/dark question at full speed (the row task before it solved fast), then real speed so the hint stays up.
  const lightDark = async (pg = p) => {
    await pg.evaluate(() => {
      window.__fast = true; window.OREN.save.set.skip = 'all';
      document.querySelector('#ov').hidden = true;
      window.TAL.ACT['chess-board'].run(() => {});
      window.CHESS.cur.solve(); // Finish the row task to reach light/dark.
    });
    await pg.waitForFunction(() => window.__quiz.i === 1);
    await pg.evaluate(() => { window.__fast = false; });
  };
  // Measured with the slide-in animations jumped to their end, instead of waiting for them.
  const measure = (pg = p) => pg.evaluate(() => {
    document.getAnimations().forEach(a => { try { a.finish(); } catch (e) {} }); // an endless one cannot finish
    const bubble = document.querySelector('.frb:not([hidden])');
    const rect = element => element && element.getClientRects().length ? element.getBoundingClientRect().toJSON() : null;
    const at = selector => rect(document.querySelector('#sTal ' + selector));
    const text = document.createRange(); text.selectNodeContents(document.querySelector('#sTal .czb.clr').previousElementSibling.querySelector('.qq'));
    return { lines: [...text.getClientRects()].map(r => r.toJSON()), bubble: rect(bubble), board: at('.czb'), help: at('.helpbtn'), skip: at('.skipbtn'),
      answers: at('.cz .chs'), buttons: [...document.querySelectorAll('#sTal .cz .chs .chb')].map(rect), box: at('.helpbox'), screen: rect(document.querySelector('#screens')), bar: rect(document.querySelector('.pbar2')) };
  });
  const overlaps = (a, b) => a.left < b.right && a.right > b.left && a.top < b.bottom && a.bottom > b.top;
  if (L.variant === 'desktop') {
    // #6674 the same at 900 px and wider; #6675 and from 521 to 760 px
    for (const [width, height] of [[521, 700], [640, 700], [760, 700], [899, 700], [844, 390], [900, 700], [901, 700], [1024, 768], [1280, 720], [1920, 1080]]) {
      const wide = width >= 900 || width <= 760, tag = width <= 760 ? '#6675' : '#6674';
      await p.setViewportSize({ width, height });
      await lightDark();
      if (wide) {
        const open = await measure();
        const top = await p.evaluate(() => document.querySelector('#screens').scrollTop);
        const seen = r => r && r.top >= open.screen.top && r.bottom <= open.screen.bottom && r.left >= 0 && r.right <= width;
        ok(tag + ' the chess light/dark question, the whole board and both answers are on screen without scrolling at ' + width + '×' + height,
          !top && open.lines.length && open.buttons.length === 2 && [...open.lines, open.board, ...open.buttons].every(seen), JSON.stringify({ top, open }));
      }
      for (let tap = 1; tap <= 3; tap++) {
        await p.locator('#sTal .helpbtn').click();
        if (tap === 3) await p.locator('#sTal .helpbox').evaluate(box => {
          box.getAnimations().forEach(animation => animation.finish());
          box.scrollIntoView({ block: 'nearest', behavior: 'instant' });
        });
        const now = await measure();
        const clear = rect => rect && now.bubble && !overlaps(now.bubble, rect);
        ok('#6619 the chess hint is shown and leaves help, skip and answers clear after tap ' + tap + ' at ' + width + '×' + height,
          now.bubble && now.bubble.top >= 0 && now.bubble.bottom <= height &&
            now.bubble.left >= 0 && now.bubble.right <= width && now.buttons.length === 2 && [now.help, now.skip, ...now.buttons].every(clear), JSON.stringify(now));
        if (tap === 3) ok('#6619 the chess hint leaves the scrolled answer box clear at ' + width + '×' + height,
          clear(now.box) && now.box.top >= now.screen.top - 1 && now.box.bottom <= now.screen.bottom + 1, JSON.stringify(now));
        for (const end of ['top', 'bottom']) {
          await p.evaluate(end => { document.querySelector('#screens').scrollTop = end === 'top' ? 0 : 1e5; }, end);
          const at = await measure();
          ok('#6619 the chess hint leaves the question, board and hint box clear, scrolled to the ' + end + ', after tap ' + tap + ' at ' + width + '×' + height,
            at.bubble && at.lines.length && [...at.lines, at.board, ...at.buttons, at.box].concat(wide ? [at.help, at.skip] : []).filter(Boolean).every(r => !overlaps(at.bubble, r)), JSON.stringify(at));
        }
      }
    }
    await p.setViewportSize(L.VIEWPORT.viewport);
  }
  if (L.variant === 'phone') {
    for (const [width, height] of [[390, 844], [390, 780], [390, 750], [375, 667], [360, 640]]) {
      await p.setViewportSize({ width, height });
      await lightDark();
      const inside = box => box && box.width > 0 && box.top >= 0 && box.left >= 0 && box.right <= width && box.bottom <= height;
      const start = await measure(), bad = [], hidden = [];
      // #6646 outside try-out the board keeps the size it had before the try-out rules
      const size = { 844: 327, 780: 263, 750: 233, 667: 215, 640: 188 }[height];
      ok('#6646 outside try-out the light/dark board keeps its size at ' + width + '×' + height, Math.round(start.board.width) === size, start.board.width + ' not ' + size);
      for (let tap = 1; tap <= 3; tap++) {
        await p.locator('#sTal .helpbtn').tap();
        const now = await measure(), names = ['board', 'help', 'skip', 'answers'].concat(tap === 3 ? ['box'] : []);
        const moved = ['board', 'help', 'skip', 'answers'].filter(n => Math.abs(now[n].top - start[n].top) > 4);
        const off = names.filter(n => !inside(now[n]) || (now.bubble && overlaps(now.bubble, now[n])));
        if (!now.bubble || !now.lines.length || now.lines.some(line => overlaps(now.bubble, line))) hidden.push(tap);
        if (!now.bubble || moved.length || off.length) bad.push(JSON.stringify({ tap, moved, off, now }));
      }
      await p.evaluate(() => { document.querySelector('.frb').hidden = true; });
      const closed = await measure();
      const jumped = ['board', 'help', 'skip', 'answers'].filter(n => Math.abs(closed[n].top - start[n].top) > 4);
      ok('#6406 chess light/dark help keeps board, answers, help, skip and the answer box on screen and clear, nothing moves, at ' + width + '×' + height,
        !bad.length && !jumped.length, bad.join(' | ') + ' ' + jumped.join(','));
      // under 690 px there is no free place next to the friend once the answer box is open: there the hint still lies on the question card
      if (height >= 690) ok('#6571 chess light/dark: the open hint covers no line of the question after 1, 2 and 3 help taps, at ' + width + '×' + height,
        !hidden.length, 'covered after tap ' + hidden.join(','));
    }
    // #6646 the parent's try-out, entered the real way: parent card on the start screen, password, "play as parent"
    for (const tall of [844, 780]) { const c7 = await b.newContext(L.VIEWPORT); await L.fixedClock(c7); // 780: the lowest window with room above the bar
      await c7.addInitScript(() => { try { localStorage.clear(); } catch (e) {} window.__fast = true; window.__noFamily = true; window.__moments = false; });
      const p7 = await c7.newPage(); p7.on('pageerror', e => errs.push(e.message)); await p7.goto(L.URL); await L.noCoach(p7);
      await p7.locator('.ucard.par').click(); await p7.fill('#pw1', 'abcd'); await p7.fill('#pw2', 'abcd'); await p7.keyboard.press('Enter');
      await p7.locator('.pchoice .ucard.kid').click(); await p7.waitForFunction(() => window.OREN.isParentPlay);
      await p7.setViewportSize({ width: 390, height: tall }); await lightDark(p7);
      const start = await measure(p7), parts = ['board', 'help', 'skip', 'answers'];
      const shut = ['lines', 'board', 'help', 'skip', 'buttons'].flatMap(n => [].concat(start[n] || { missing: n }).map(r => [n, r]))
        .filter(([, r]) => !r || r.missing || r.top < 0 || r.left < 0 || r.right > 390 || r.bottom > tall || !start.bar || overlaps(r, start.bar)).map(([n]) => n);
      ok('#6646 parent try-out, chess light/dark at 390×' + tall + ': the question, board, answers, help and skip are on screen and above the try-out bar when the question opens',
        !shut.length && start.lines.length > 0 && start.buttons.length === 2, shut.join() + ' ' + JSON.stringify(start));
      const hidden = [], bad = [];
      for (let tap = 1; tap <= 3; tap++) {
        await p7.locator('#sTal .helpbtn').tap();
        const now = await measure(p7), bub = now.bubble;
        if (!bub || !now.lines.length || now.lines.some(line => overlaps(bub, line))) hidden.push(tap);
        const on = ['board', 'help', 'skip', 'answers', 'bar'].concat(tap === 3 ? ['box'] : []).filter(n => !now[n] || !bub || overlaps(bub, now[n]));
        const moved = parts.concat('bar').filter(n => Math.abs(now[n].top - start[n].top) > 4);
        // the hint opening and closing again changes nothing around it
        await p7.evaluate(() => { document.querySelector('.frb').hidden = true; }); const closed = await measure(p7);
        await p7.evaluate(() => { document.querySelector('.frb').hidden = false; });
        const jumped = parts.concat('bar', tap === 3 ? ['box'] : []).filter(n => Math.abs(closed[n].top - now[n].top) > 4);
        if (on.length || moved.length || jumped.length || bub.top < 0 || bub.bottom > tall || bub.left < 0 || bub.right > 390) bad.push(JSON.stringify({ tap, on, moved, jumped, now }));
      }
      ok('#6646 parent try-out: the hint covers no line of the question after 1, 2 and 3 help taps at 390×' + tall, !hidden.length, 'covered after tap ' + hidden.join(','));
      ok('#6646 parent try-out: the hint covers no board, answer, help, skip, answer box or try-out bar, and nothing moves, at 390×' + tall, !bad.length, bad.join(' | '));
      await L.shot(p7, { path: L.SHOTDIR + '/chess-colour-tryout-phone-' + tall + '.png' });
      await c7.close(); }
    // the parent's try-out bar is at the bottom of the window: the hint does not go there
    await p.setViewportSize(L.VIEWPORT.viewport); await lightDark();
    await p.evaluate(() => document.body.classList.add('pplay')); await p.locator('#sTal .helpbtn').tap();
    const parentHint = await measure(); await p.evaluate(() => { document.body.classList.remove('pplay'); document.querySelector('.frb').hidden = true; });
    ok('#6571 in the parent\'s try-out the hint stays off the bar at the bottom', !!parentHint.bubble && parentHint.bubble.bottom <= 844 - 62, JSON.stringify(parentHint.bubble));
    // --- #6676 the screen is turned while the hint is open: it moves to its place for the new window, both directions ---
    const PORTRAIT = { width: 390, height: 844 }, LANDSCAPE = { width: 844, height: 390 };
    const turn = async size => { await p.setViewportSize(size); await p.evaluate(() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))); };
    const inWindow = (r, size) => !!r && r.top >= 0 && r.left >= 0 && r.right <= size.width && r.bottom <= size.height;
    // count the pushes: both lists are cut to 50 entries, so their lengths stop changing once they are full
    const spoken = () => p.evaluate(() => {
      const F = window.FRIEND;
      if (!F.__n) { F.__n = [0, 0]; [F.log, F.said].forEach((l, i) => { const o = l.push; l.push = function (...x) { F.__n[i]++; return o.apply(this, x); }; }); }
      return F.__n.slice();
    });
    const covered = (m, names) => names.filter(n => [].concat(m[n] || []).some(r => !m.bubble || overlaps(m.bubble, r)));
    const QUESTION = ['lines', 'board', 'buttons', 'help', 'skip'];
    const twoTaps = async () => { await lightDark(); for (let tap = 1; tap <= 2; tap++) await p.locator('#sTal .helpbtn').tap(); };
    // where a phone opened in portrait has the hint: the same left edge and the same distance from the bottom
    await turn(PORTRAIT); await twoTaps();
    const native = (await measure()).bubble;
    await turn(LANDSCAPE); await turn(PORTRAIT); // and back again, for the closed hint below
    await twoTaps();
    let said = await spoken();
    await turn(LANDSCAPE);
    for (const end of ['top', 'bottom']) {
      await p.evaluate(end => { document.querySelector('#screens').scrollTop = end === 'top' ? 0 : 1e5; }, end);
      const at = await measure();
      ok('#6676 the open chess hint moves when the phone is turned to landscape, scrolled to the ' + end,
        inWindow(at.bubble, LANDSCAPE) && at.lines.length && at.buttons.length === 2 && !covered(at, QUESTION).length, covered(at, QUESTION).join() + ' ' + JSON.stringify(at));
    }
    await p.locator('#sTal .helpbtn').tap();
    await p.locator('#sTal .helpbox').evaluate(box => { box.getAnimations().forEach(a => a.finish()); box.scrollIntoView({ block: 'nearest', behavior: 'instant' }); });
    const third = await measure();
    ok('#6676 after the third tap in landscape the hint leaves the answer box clear',
      !!third.bubble && !!third.box && !overlaps(third.bubble, third.box), JSON.stringify(third));
    ok('#6676 turning the phone and the third tap say no hint line again', String(await spoken()) === String(said), JSON.stringify([said, await spoken()]));
    await turn(LANDSCAPE); await twoTaps();
    said = await spoken();
    await turn(PORTRAIT);
    const turned = await measure();
    ok('#6676 the hint turned to portrait stands next to the friend as on a phone opened in portrait',
      inWindow(turned.bubble, PORTRAIT) && !!native && Math.abs(turned.bubble.left - native.left) <= 1 && Math.abs(turned.bubble.bottom - native.bottom) <= 1 && !covered(turned, QUESTION).length,
      JSON.stringify({ native, turned }));
    await p.locator('#sTal .helpbtn').tap();
    await p.locator('#sTal .helpbox').evaluate(box => { box.getAnimations().forEach(a => a.finish()); box.scrollIntoView({ block: 'nearest', behavior: 'instant' }); });
    const after = await measure(), onTop = covered(after, QUESTION.concat('box'));
    ok('#6676 after the third tap in portrait the turned hint overlaps no question, board, button or answer box',
      inWindow(after.bubble, PORTRAIT) && !!after.box && !onTop.length && String(await spoken()) === String(said), onTop.join() + ' ' + JSON.stringify(after));
    // a hint that already closed stays closed, and nothing is said
    await twoTaps();
    await p.evaluate(() => { document.querySelector('.frb').hidden = true; });
    said = await spoken();
    await turn(LANDSCAPE); const shutWide = (await measure()).bubble;
    await turn(PORTRAIT); const shutTall = (await measure()).bubble;
    ok('#6676 a closed chess hint stays closed after turning the phone, and its line is not said again',
      !shutWide && !shutTall && String(await spoken()) === String(said), JSON.stringify({ shutWide, shutTall, said }));
    // The hint belongs to its question: after a right answer (or the third tap, which answers) it is not over the next one.
    // Closing does not depend on the screen size, so one phone size is enough.
    await p.setViewportSize(L.VIEWPORT.viewport);
    for (const taps of [1, 2, 3]) {
      await lightDark();
      for (let tap = 1; tap <= taps; tap++) await p.locator('#sTal .helpbtn').tap();
      const hint = await p.evaluate(() => { const b = document.querySelector('.frb.over:not([hidden])'); return b && b.textContent; });
      // fast from here: the next question comes at once, while the hint's own timer (set at real speed) is still running
      await p.evaluate(answer => { window.__fast = true; if (answer) document.querySelectorAll('#sTal .cz .chs .chb')[window.__quiz.ans].click(); }, taps < 3);
      await p.waitForFunction(() => window.__quiz.i === 2, null, { timeout: 15000 });
      const left = await p.evaluate(() => { const b = document.querySelector('.frb:not([hidden])'); return b && { over: b.classList.contains('over'), text: b.textContent }; });
      ok('#6406 chess light/dark hint is gone on the next question after ' + taps + ' help tap(s)',
        !!hint && !(left && (left.over || left.text === hint)), JSON.stringify({ hint, left }));
    }
  }
  // --- #6571 on a computer the whole light/dark question is in the window when it opens, and after the last help tap its answer box too ---
  if (L.variant === 'desktop') {
    await p.evaluate(() => {
      window.__fast = true; window.OREN.save.set.skip = 'all';
      document.querySelector('#ov').hidden = true;
      window.TAL.ACT['chess-board'].run(() => {});
      window.CHESS.cur.solve();
    });
    await p.waitForFunction(() => window.__quiz.i === 1 && document.querySelector('#sTal .czb.clr'));
    const outside = box => p.evaluate(box => {
      const sc = document.querySelector('#screens').getBoundingClientRect(), all = s => [...document.querySelectorAll('#sTal ' + s)];
      const parts = { question: all('.qq'), board: all('.czb.clr'), answers: all('.cz .chs .chb'), help: all('.helpbtn'), skip: all('.skipbtn') };
      if (box) parts.box = all('.helpbox');
      const seen = e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.top >= sc.top && r.bottom <= sc.bottom && r.left >= 0 && r.right <= innerWidth; };
      return Object.keys(parts).filter(k => parts[k].length !== (k === 'answers' ? 2 : 1) || !parts[k].every(seen)).concat(document.querySelector('#screens').scrollTop ? ['scrolled'] : []);
    }, box);
    const open = await outside(false);
    await L.shot(p, { path: L.SHOTDIR + '/chess-colour-desktop.png' });
    ok('#6571 chess light/dark at 1366×768: question, board, both answers, help and skip are on screen without scrolling', !open.length, open.join());
    for (let tap = 1; tap <= 3; tap++) await p.evaluate(() => document.querySelector('#sTal .helpbtn').click());
    const helped = await outside(true);
    ok('#6571 chess light/dark at 1366×768: the answer box of the last help tap is on screen too', !helped.length, helped.join());
    // a short window: the whole screen is scaled to fit (core.html fitNow), so the board must not be made small a second time
    await p.setViewportSize({ width: 1280, height: 600 });
    await p.evaluate(() => { document.querySelector('#ov').hidden = true; window.TAL.ACT['chess-board'].run(() => {}); window.CHESS.cur.solve(); });
    await p.waitForFunction(() => window.__quiz.i === 1 && document.querySelector('#sTal .czb.clr') && document.querySelector('#screens').scrollHeight <= document.querySelector('#screens').clientHeight + 1);
    const short = await outside(false), board = await p.evaluate(() => document.querySelector('#sTal .czb.clr').getBoundingClientRect().width);
    ok('#6571 chess light/dark at 1280×600: all on screen, and the board is at least 190px wide', !short.length && board >= 190, short.join() + ' ' + Math.round(board));
    await p.setViewportSize(L.VIEWPORT.viewport);
  }
  // --- #6206 the 'did you like it?' strip on home never sits on a button: the usual home, a home taller than the window (a long friend line), home with the doors (no daily path); scrolled up and down ---
  { const c6 = await b.newContext(L.VIEWPORT); await L.fixedClock(c6);
    await c6.addInitScript(() => { try { localStorage.clear(); } catch (e) {} window.__fast = true; window.__noFamily = true; window.__moments = false; });
    const p6 = await c6.newPage(); p6.on('pageerror', e => errs.push(e.message)); await p6.goto(L.URL); await L.noCoach(p6);
    for (const st of ['usual', 'tall', 'doors']) {
      const r = await p6.evaluate(async st => { const O = window.OREN, T = window.TAL, DL = window.DAYLOG, w = ms => new Promise(r => setTimeout(r, ms));
        O.save.story.intro = 1; T.S().prof = { an: 'cat', col: '#3a8fc4', love: 'art' }; T.S().set.noDaily = st === 'doors' ? 1 : 0; O.save.lk = null;
        if (DL.cur()) DL.end('b'); DL.begin(T.dailyPool()[0]); DL.cur().n = 2; O.showMap();
        if (st === 'tall') { const t = document.querySelector('#sHome .hbub2'); t.textContent = (t.textContent + ' ').repeat(6); }
        await w(500); const el = document.querySelector('.lkq'), sc = document.querySelector('.screens'); if (!el) return { strip: false };
        const hits = () => { const k = el.getBoundingClientRect(); return [...document.querySelectorAll('button,[role=button]')].filter(x => x.offsetParent !== null && !el.contains(x))
          .filter(x => { const q = x.getBoundingClientRect(); return q.width && q.left < k.right && q.right > k.left && q.top < k.bottom && q.bottom > k.top; }).map(x => x.className); };
        const again = !!document.querySelector('#sHome .againbtn'), out = { strip: true, again, top: hits() }; sc.scrollTop = 1e5; await w(50); out.end = hits();
        const reach = [...el.querySelectorAll('button')].every(x => { const q = x.getBoundingClientRect(); return x.contains(document.elementFromPoint(q.left + q.width / 2, q.top + q.height / 2)); });
        sc.scrollTop = 0; const k = el.getBoundingClientRect(); return Object.assign(out, { reach, seen: k.top >= 0 && k.bottom <= sc.getBoundingClientRect().bottom /* the ground is drawn over what is below */ && k.left >= 0 && k.right <= innerWidth }); }, st);
      if (st === 'usual') await L.shot(p6, { path: L.SHOTDIR + '/like-home-' + L.variant + '.png' });
      ok('#6206 the like strip covers no button on home (' + st + ')', r.strip && r.again && !r.top.length && !r.end.length, JSON.stringify(r));
      ok('#6206 both strip buttons can be tapped on home (' + st + ')', r.reach && (st !== 'usual' || r.seen), JSON.stringify(r)); }
    // #6571 the big play button that is in view when home opens stays whole with the strip up, also when the kid scrolls back to the very top; one, two or three greeting lines
    let play; for (const [width, height, lines] of [[360, 640, 1], [360, 640, 2], [360, 640, 3], [375, 667, 3], [899, 700, 2]]) { await p6.setViewportSize({ width, height });
      play = await p6.evaluate(async lines => { const O = window.OREN, T = window.TAL, DL = window.DAYLOG, w = ms => new Promise(r => setTimeout(r, ms));
        T.S().set.noDaily = 0; O.save.lk = null; if (DL.cur()) DL.end('b'); DL.begin(T.dailyPool()[0]); DL.cur().n = 2; O.showMap();
        const g = document.querySelector('#sHome .hbub2'), sc = document.querySelector('#screens'), go = document.querySelector('#sHome .bigbtn.huge'), mid = () => { const r = go.getBoundingClientRect(); return (r.top + r.bottom) / 2; };
        await w(60); const late = document.createElement('div'); late.style.height = (lines - 1) * 28 + 'px'; g.appendChild(late); // home still grows a moment after it is drawn (the greeting's read button comes late)
        await w(300); const el = document.querySelector('.lkq'), out = { strip: !!el, spoken: !!el && !el.closest('[aria-hidden="true"]') };
        const see = () => { const r = go.getBoundingClientRect(), s = sc.getBoundingClientRect(), x = r.left + r.width / 2; return r.top >= s.top && r.bottom <= s.top + sc.clientHeight + 1 && [r.top + 4, r.top + r.height / 2, r.bottom - 4].every(y => go.contains(document.elementFromPoint(x, y))); };
        out.land = see(); sc.scrollTop = 0; await w(60); out.top = see(); const m = mid(); el.querySelector('button').click(); await w(60);
        return Object.assign(out, { moved: Math.round(Math.abs(mid() - m)), after: see(), left: document.querySelector('#sHome').style.marginTop }); }, lines);
      ok('#6571 the strip leaves the whole big play button in view at ' + width + '×' + height + ' with ' + lines + ' greeting line(s), also scrolled to the very top; nothing jumps when it goes',
        play.strip && play.land && play.top && play.after && play.moved <= 1 && !play.left, JSON.stringify(play)); }
    // #6571 a four-line greeting that is there before the strip: the button's end is already a little below the window, but a tap on its middle works; the strip must not take that away
    await p6.setViewportSize({ width: 360, height: 640 });
    const long = await p6.evaluate(async () => { const O = window.OREN, T = window.TAL, DL = window.DAYLOG, w = ms => new Promise(r => setTimeout(r, ms));
      T.S().set.noDaily = 0; const g = () => document.querySelector('#sHome .hbub2'), sc = document.querySelector('#screens'), go = () => document.querySelector('#sHome .bigbtn.huge');
      const tap = () => { const r = go().getBoundingClientRect(); return go().contains(document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2)); };
      const whole = () => go().getBoundingClientRect().bottom <= sc.getBoundingClientRect().top + sc.clientHeight + 1;
      // the greeting grows until the button is cut but its middle is not: what a long line of the friend does on a small phone
      const add = px => { const x = document.createElement('div'); x.style.height = px + 'px'; g().appendChild(x); return x; };
      if (DL.cur()) DL.end('b'); O.showMap(); await w(300); let px = 0; const x0 = add(0); sc.scrollTop = 0; // home at rest without the strip (its read button is there), so the size is the real one
      while (px < 200 && whole()) x0.style.height = (px += 4) + 'px'; x0.style.height = (px += 8) + 'px'; await w(100);
      const out = { px, cut: !whole(), before: tap() && !document.querySelector('.lkq') };
      O.save.lk = null; DL.begin(T.dailyPool()[0]); DL.cur().n = 2; O.showMap(); add(px); out.early = !document.querySelector('.lkq'); await w(300); // the same greeting, there before the strip
      out.strip = !!document.querySelector('.lkq'); out.land = tap(); sc.scrollTop = 0; await w(60); out.top = tap(); out.whole = whole();
      const x = document.querySelector('.lkq button'); if (x) x.click(); await w(60); sc.scrollTop = 0; return Object.assign(out, { after: tap(), left: document.querySelector('#sHome').style.marginTop }); });
    ok('#6571 a long greeting that already cuts the big play button a little: with the strip up a tap on its middle still works at 360×640, also scrolled to the very top',
      long.cut && long.before && long.early && long.strip && long.land && long.top && long.whole && long.after && !long.left, JSON.stringify(long));
    ok('#6571 the strip is not inside a part hidden from screen readers', play.spoken);
    // #6571 small windows: the strip is in view at any scroll place, and no button is under it (a button counts where it is really drawn: inside the scrolling part)
    for (const [width, height] of [[360, 640], [844, 390], [899, 700]]) { await p6.setViewportSize({ width, height });
      for (const st of ['usual', 'doors']) {
        const r = await p6.evaluate(async st => { const O = window.OREN, T = window.TAL, DL = window.DAYLOG, w = ms => new Promise(r => setTimeout(r, ms));
          T.S().set.noDaily = st === 'doors' ? 1 : 0; O.save.lk = null; if (DL.cur()) DL.end('b'); DL.begin(T.dailyPool()[0]); DL.cur().n = 2; O.showMap(); await w(300);
          const el = document.querySelector('.lkq'), sc = document.querySelector('#screens'); if (!el) return { strip: false };
          const place = to => { sc.scrollTop = to; const k = el.getBoundingClientRect(), s = sc.getBoundingClientRect(), top = s.top + sc.clientTop, end = top + sc.clientHeight;
            const on = (x, q) => x.contains(document.elementFromPoint(q.left + q.width / 2, q.top + q.height / 2));
            const under = [...document.querySelectorAll('button,[role=button]')].filter(x => x.offsetParent !== null && !el.contains(x)).filter(x => { const q = x.getBoundingClientRect(), inSc = sc.contains(x);
              const t = inSc ? Math.max(q.top, top) : q.top, b = inSc ? Math.min(q.bottom, end) : q.bottom; return b > t && q.left < k.right && q.right > k.left && t < k.bottom && b > k.top; }).map(x => x.className);
            const btns = [...el.querySelectorAll('button')];
            return { seen: k.top >= 0 && k.bottom <= innerHeight && k.left >= 0 && k.right <= innerWidth, tap: btns.length === 2 && btns.every(x => on(x, x.getBoundingClientRect())), under }; };
          const max = sc.scrollHeight - sc.clientHeight, places = [0, max / 4, max / 2, max * 3 / 4, max].map(place);
          sc.scrollTop = max; const last = document.querySelector('#sHome .againbtn').getBoundingClientRect(), y = last.top; el.querySelector('button').click(); await w(50);
          return { strip: true, places, moved: Math.abs(document.querySelector('#sHome .againbtn').getBoundingClientRect().top - y), gone: !document.querySelector('.lkq') }; }, st);
        const good = r.strip && r.places.every(x => x.seen && x.tap && !x.under.length);
        ok('#6571 the like strip is seen, tappable and covers no button at ' + width + '×' + height + ' (' + st + '), scrolled up, down and between', good, JSON.stringify(r));
        ok('#6571 a tap on the strip closes it and home does not jump at ' + width + '×' + height + ' (' + st + ')', r.strip && r.gone && r.moved <= 1, JSON.stringify(r.moved)); } }
    // #6716 usual home at the very top: 'again' / 'something else' that take a tap with no strip still take it with the strip up
    for (const [width, height] of [[360, 640], [899, 700]]) { await p6.setViewportSize({ width, height });
      const r = await p6.evaluate(async () => { const O = window.OREN, T = window.TAL, DL = window.DAYLOG, w = ms => new Promise(r => setTimeout(r, ms));
        const home = async strip => { const x = document.querySelector('.lkq button'); if (x) x.click(); T.S().set.noDaily = 0; O.save.lk = strip ? null : { d: O.today(), n: 9, ids: [] };
          if (DL.cur()) DL.end('b'); DL.begin(T.dailyPool()[0]); DL.cur().n = 2; O.showMap(); await w(300); document.querySelector('#screens').scrollTop = 0; await w(60);
          return { strip: !!document.querySelector('.lkq'), taps: ['.againbtn', '.dmore'].map(s => { const el = document.querySelector('#sHome ' + s), q = el.getBoundingClientRect();
            return el.contains(document.elementFromPoint(q.left + q.width / 2, q.top + q.height / 2)); }) }; };
        const bare = await home(false), up = await home(true); return { bare, up }; });
      ok('#6716 the strip takes no tap away from \'again\' or \'something else\' at ' + width + '×' + height + ', scrolled to the top',
        !r.bare.strip && r.up.strip && r.bare.taps.some(Boolean) && r.bare.taps.every((t, i) => !t || r.up.taps[i]), JSON.stringify(r)); }
    // #6794 the real start-of-day greeting (yesterday's memory) is long: with the strip up its top is never cut and its read-aloud button still takes a tap
    for (const [width, height] of [[375, 667], [360, 640]]) { await p6.setViewportSize({ width, height });
      // #6837 the strip measures home either before the greeting's read button comes (fast machine) or after it (loaded machine): both orders are forced and checked, nothing waits a fixed time
      const r = await p6.evaluate(async () => { const O = window.OREN, T = window.TAL, DL = window.DAYLOG, M = window.STORYMIX, LIKE = window.FRIEND.LIKE, ms = LIKE.SHOW_MS; LIKE.SHOW_MS = 6e6; // the strip must not go by itself while a slow machine is measured
        const frame = () => new Promise(r => requestAnimationFrame(() => setTimeout(r, 0))), q = s => document.querySelector('#sHome ' + s), sc = document.querySelector('#screens');
        const until = async f => { for (let i = 0; i < 600 && !f(); i++) await frame(); };
        const still = async () => { let was = '', same = 0; for (let i = 0; i < 600 && same < 5; i++) { await frame(); const now = JSON.stringify([sc.clientHeight, q('').style.marginTop, ...['.hbub2', '.bigbtn.huge', '.againbtn'].map(s => [q(s).offsetTop, q(s).offsetHeight])]); same = now === was ? same + 1 : 0; was = now; } };
        const home = async (strip, late) => { const x = document.querySelector('.lkq button'); if (x) x.click(); T.S().set.noDaily = 0; const off = { d: O.today(), n: 9, ids: [] }; O.save.lk = strip && !late ? null : off;
          O.save.alog = { [M.dayKey(-1)]: { e: [[600, 'lv:a1', 2, 3, 3, 0, 'c'], [610, 'read-first', 1, 4, 5, 0, 'c']] } }; O.save.mix = { c: 2, s: 3 }; O.save.daily = null;
          if (DL.cur()) DL.end('b'); DL.begin(T.dailyPool()[0]); DL.cur().n = 2; O.showMap();
          await until(() => q('.hbub2 .rdb') && (late || !strip || document.querySelector('.lkq'))); await still();
          if (late) { O.save.lk = null; O.emit('dlLeft', 'late', 'screen'); await until(() => document.querySelector('.lkq')); await still(); }
          sc.scrollTop = 0; await still();
          const v = sc.getBoundingClientRect(), tap = el => { const r = el.getBoundingClientRect(); return el.contains(document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2)); };
          const btns = ['.bigbtn.huge', '.againbtn', '.dmore'].map(s => q(s));
          return { strip: !!document.querySelector('.lkq'), mem: q('.hbub2').textContent.includes('אֶתְמוֹל'), top: Math.round(q('.hbub2').getBoundingClientRect().top - v.top), read: tap(q('.hbub2 .rdb')), taps: btns.map(tap),
            visible: sc.clientHeight, greeting: q('.hbub2').offsetHeight, buttons: btns.map(el => { const r = el.getBoundingClientRect(); return [Math.round(r.top - v.top), Math.round(r.bottom - v.top)]; }) }; };
        const bare = await home(false), up = await home(true), late = await home(true, true); document.querySelector('.lkq button').click(); await still(); LIKE.SHOW_MS = ms;
        return { bare, up, late, left: q('').style.marginTop + q('.hrow').style.zoom }; });
      for (const [k, order] of [['up', 'measured as home opens'], ['late', 'measured after the greeting is whole']]) { const s = r[k];
        ok('#6794 the strip leaves the whole start-of-day greeting and its read-aloud button at ' + width + '×' + height + ', and takes no tap from the buttons below (' + order + ')',
          !r.bare.strip && s.strip && s.mem && s.top >= 0 && s.read && s.taps[0] && r.bare.taps.every((t, i) => !t || s.taps[i]) && !r.left, JSON.stringify(r)); } }
    await c6.close(); }
  ok('#572 no page errors', !errs.length, errs.join(' | '));
  await b.close(); L.finish('friend', res);
})().catch(e => { console.log('FAIL crashed — ' + e.message); console.log('RESULT friend 0 1'); process.exitCode = 1; });
