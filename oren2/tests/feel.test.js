// Batch #457 — how the kid screens feel:
// #393 the top progress strip: the hero chases the Mixer (one step per finished mission, the last one catches him), same size as the old dots.
// #427 the end of a mission: one fixed 2 s celebration, always the same; confetti + music only as bigCelebration() at the end of a story chapter.
// #421 the instruction lights up word by word while the voice reads it (the stories' word light); the whole line when the timing is unknown.
const L = require('./lib');
const { chromium } = require('playwright'); const sleep = L.sleep;
const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
const PHONE = L.variant === 'phone';
(async () => {
  const b = await chromium.launch(); const ctx = await b.newContext(L.VIEWPORT);
  /* a fake Google voice: every clip waits for __next() while __hold, else plays __clipMs ms; __dur = the clip length it reports (undefined = unknown) */
  await ctx.addInitScript(() => { try { localStorage.clear(); } catch (e) {} window.__noFamily = true; window.__listen = false; window.__fast = true;
    window.__aLog = []; window.__hold = false; window.__clipMs = 30; window.__dur = undefined;
    window.Audio = function (u) { const t = new URLSearchParams(String(u).split('?')[1] || '').get('t'); const a = { paused: false, pause() { a.paused = true; }, addEventListener() {},
      get duration() { return window.__dur; },
      play() { setTimeout(() => { if (a.paused) return; a.onplay && a.onplay(); a.onplaying && a.onplaying(); window.__aLog.push(t);
        window.__next = () => { if (!a.paused) a.onended && a.onended(); }; if (!window.__hold) setTimeout(window.__next, window.__clipMs); }, 5); return Promise.resolve(); } }; return a; };
    setInterval(() => { if (window.__gv) window.__gv.ok = true; }, 20); });
  const p = await ctx.newPage(); const errs = []; p.on('pageerror', e => errs.push(e.message)); await p.goto(L.URL); await L.noCoach(p);
  await p.evaluate(() => { const O = window.OREN, T = window.TAL; O.save.story.intro = 1; T.S().prof = { an: 'cat', col: '#3a8fc4', love: 'art' }; O.showMap(); });
  await sleep(300);

  // ================= #393 the hero chases the Mixer =================
  const strip = (n, k, all) => p.evaluate(([n, k, all]) => { const O = window.OREN, T = window.TAL, d = T.dailyEnsure();
    d.t = Array(n).fill('math'); d.done = Array(n).fill(0).map((_, j) => j < k ? 1 : 0); d.bs = 0; d.ch = 'math'; O.persist();
    O.setScreen('sTal', 'meadow', O.showMap); window.FRIEND.stepStart(Math.min(k, n - 1));
    if (all) { d.done = d.done.map(() => 1); window.PATHBAR.render(); }
    const e = document.querySelector('#hudMid #frPath'); if (!e) return null; const R = x => x && x.getBoundingClientRect();
    const hr = e.querySelector('.fph'), mx = e.querySelector('.fpm'), t = e.querySelector('.fpt'), a = R(hr), m = R(mx), r = R(e);
    return { w: r.width, h: r.height, dots: e.querySelectorAll('i').length, btn: e.querySelectorAll('button').length, hero: !!(hr && hr.querySelector('svg')), mix: !!(mx && mx.querySelector('svg')),
      k: t ? +t.dataset.k : -1, caught: !!(t && t.classList.contains('caught')), touch: !!(a && m && a.left < m.right && a.right > m.left),
      gap: a && m ? Math.min(Math.abs(m.left - a.right), Math.abs(a.left - m.right)) : -1, hx: a ? a.left + a.width / 2 : 0, mxx: m ? m.left + m.width / 2 : 0, label: e.getAttribute('aria-label') }; }, [n, k, !!all]);
  /* the old dots strip measured on 27 Nov 2026: desktop 64 + 14 px per mission x 24 high, phone 51 + 11 px x 19 high */
  const oldW = n => PHONE ? 51 + 11 * n : 64 + 14 * n, oldH = PHONE ? 19 : 24;
  const bad = [];
  for (let n = 1; n <= 6; n++) {
    let prev = null;
    for (let k = 0; k < n; k++) { const s = await strip(n, k); if (!s) { bad.push(`n${n} k${k}: no strip`); continue; }
      if (!s.hero || !s.mix || s.dots || s.btn) bad.push(`n${n} k${k}: hero/mixer/dots/button ${JSON.stringify(s)}`);
      if (s.k !== k || s.caught || s.touch) bad.push(`n${n} k${k}: step/caught ${JSON.stringify(s)}`);
      if (s.label !== `${k}/${n}`) bad.push(`n${n} k${k}: label ${s.label}`);
      if (prev && !(Math.abs(s.hx - s.mxx) < Math.abs(prev.hx - prev.mxx) - 3)) bad.push(`n${n} k${k}: not closer ${prev.hx}->${s.hx} (mixer ${s.mxx})`);
      if (s.h > oldH + 0.5 || s.w > oldW(n) + 10) bad.push(`n${n} k${k}: size ${s.w}x${s.h} (old ${oldW(n)}x${oldH})`);
      prev = s; }
    const c = await strip(n, n - 1, true);
    if (!c || !c.caught || !c.touch || c.k !== n || c.label !== `${n}/${n}`) bad.push(`n${n}: last mission, no catch ${JSON.stringify(c)}`);
  }
  ok('#393 1..6 missions: hero + Mixer (no dots, no button), one step closer per finished mission, the last one catches him, size as before', !bad.length, bad.join(' | '));
  await strip(5, 2); await L.shot(p, { path: L.SHOTDIR + `/393-strip-${L.variant}.png` });
  await strip(5, 4, true); await sleep(200); await L.shot(p, { path: L.SHOTDIR + `/393-caught-${L.variant}.png` });
  await p.evaluate(() => window.OREN.showMap()); await sleep(100);
  ok('#393 home: no strip', await p.evaluate(() => !document.querySelector('#frPath')));

  // ================= #427 calm celebration =================
  /* count the big things: the win music (sfx.win) and the confetti rain */
  await p.evaluate(() => { const O = window.OREN; window.__big = { win: 0 }; const w = O.sfx.win; O.sfx.win = (...a) => { window.__big.win++; return w(...a); }; });
  const cel = () => p.evaluate(() => ({ win: window.__big.win, rain: (window.__celeb || {}).rain | 0, calm: (window.__celeb || {}).calm | 0, chime: (window.__celeb || {}).chime | 0, big: (window.__celeb || {}).big | 0,
    card: !!document.querySelector('#ov:not([hidden]) .card.celeb') }));
  const zero = () => p.evaluate(() => { window.__big.win = 0; if (window.__celeb) Object.assign(window.__celeb, { rain: 0, calm: 0, big: 0, chime: 0 }); });
  ok('#427 bigCelebration() exists', await p.evaluate(() => typeof window.OREN.bigCelebration === 'function'));
  // an activity mission (quiz / maze / memory use the same result card)
  await zero(); await p.evaluate(() => { window.__fast = false; window.TAL.finishAct('think-maze', 0, 1, 3, () => {}, null, 'יָצָאתָ מֵהַמָּבוֹךְ!'); }); await sleep(150);
  let c1 = await cel(); await sleep(2100); let c2 = await cel();
  ok('#427 activity mission: one calm celebration on the card, no confetti, no win music', c1.calm === 1 && c1.card && !c1.win && !c1.rain && !c1.big, JSON.stringify(c1));
  ok('#427 ...it lasts 2 s', c1.card && !c2.card, JSON.stringify({ c1, c2 }));
  await p.evaluate(() => { document.querySelector('#ov').hidden = true; });
  // a math level
  await zero(); await p.evaluate(() => { window.__fast = true; const X = window.__oren4, lv = X.ALLLV.find(l => l.type === 'game'); X.save.story[lv.w.id + '-in'] = 1; X.startLevel(lv); });
  await sleep(300); await p.evaluate(() => { window.__fast = false; window.__oren4.finishLevel(); }); await sleep(600);
  c1 = await cel(); await sleep(2000); c2 = await cel();
  ok('#427 math level: the same calm celebration, 2 s, no confetti, no win music', c1.calm === 1 && c1.card && !c2.card && !c1.win && !c1.rain && !c1.big, JSON.stringify({ c1, c2 }));
  const look = await p.evaluate(() => { const c = document.querySelector('#ov .card'); if (!c) return null; c.classList.add('celeb'); const a = getComputedStyle(c).animationName, d = getComputedStyle(c).animationDuration; return { a, d }; });
  ok('#427 the celebration is one fixed 2 s animation', look && look.a !== 'none' && look.d === '2s', JSON.stringify(look));
  await p.evaluate(() => { window.__fast = true; document.querySelector('#ov').hidden = true; window.OREN.showMap(); }); await sleep(100);
  // the end of a story chapter (scene 5 of a chapter): the big one; any other scene: only the calm one
  const pathMission = sc => p.evaluate(async sc => { const O = window.OREN, T = window.TAL, d = T.dailyEnsure(); O.save.mix = sc; d.t = ['think-maze', 'think-mem']; d.done = [0, 0]; d.bs = 0; d.ch = 'think'; d.claimed = 0; O.persist();
    window.FRIEND.stepStart(0); d.done[0] = 1; O.persist(); T.finishAct('think-maze', 0, 1, 3, () => {}, null, 'יָצָאתָ!'); await new Promise(r => setTimeout(r, 300)); }, sc);
  await zero(); await pathMission({ c: 1, s: 2 }); c1 = await cel();
  ok('#427 a mission in the middle of a chapter: calm only (with its chime)', c1.calm === 1 && c1.chime === 1 && !c1.big && !c1.win && !c1.rain, JSON.stringify(c1));
  await p.evaluate(() => { document.querySelector('#ov').hidden = true; });
  await zero(); await pathMission({ c: 1, s: 5 }); c1 = await cel();
  ok('#427 the mission that ends a story chapter: the big celebration (confetti + music) once', c1.big === 1 && c1.win === 1 && c1.rain === 1, JSON.stringify(c1));
  ok('#1421 chapter end: the calm chime is skipped, only the win music plays', c1.chime === 0, JSON.stringify(c1));
  ok('#427 ...the story moved on to the next chapter', await p.evaluate(() => JSON.stringify(window.OREN.save.mix)) === '{"c":2,"s":1}');
  await L.shot(p, { path: L.SHOTDIR + `/427-card-${L.variant}.png` });
  await p.evaluate(() => { document.querySelector('#ov').hidden = true; window.OREN.showMap(); }); await sleep(100);

  // ================= #421 the instruction lights up word by word =================
  /* open a quiz, then read its question again with a held voice clip; sample which word of the question is lit */
  const open = id => p.evaluate(id => { window.__hold = false; window.TAL.ACT[id].run(() => {}); }, id);
  const readHeld = async (sel, dur) => p.evaluate(async ([sel, dur]) => { const O = window.OREN, el = document.querySelector(sel); if (!el) return { none: 1 };
    window.__fast = false; window.__dur = dur; window.__hold = true; window.__aLog = []; O.hush(); await new Promise(r => setTimeout(r, 50)); O.say(O.sayNow);
    const lit = () => { const ws = [...el.querySelectorAll('.rw')]; return ws.map((w, j) => w.classList.contains('on') ? j : -1).filter(j => j >= 0); };
    const seen = []; let words = 0, t0 = Date.now();
    /* every clip before the question's own (the goal, the story line): let it end */
    for (let k = 0; k < 200 && Date.now() - t0 < 7000; k++) { await new Promise(r => setTimeout(r, 40));
      const l = lit(); words = el.querySelectorAll('.rw').length; if (l.length) seen.push(l.join(','));
      if (!l.length && window.__next && window.__aLog.length && !seen.length && k % 3 === 2) window.__next(); }
    window.__next && window.__next(); window.__hold = false; await new Promise(r => setTimeout(r, 300)); window.__fast = true;
    return { words, seen: [...new Set(seen)], after: lit().length, log: window.__aLog.slice() }; }, [sel, dur]);
  await open('sci-body'); await sleep(400);
  let r = await readHeld('#sTal .tqc .qq', 4);
  const order = r.seen.map(x => x.split(',').map(Number));
  ok('#421 quiz question: its words light up one at a time, in order, while it is read', r.words > 2 && order.length >= Math.min(3, r.words) && order.every(x => x.length === 1) && order.every((x, j) => !j || x[0] > order[j - 1][0]) && order[0][0] === 0, JSON.stringify(r));
  ok('#421 ...the light goes out when the voice ends', r.after === 0, JSON.stringify(r));
  if (process.env.SHOTS) { await p.evaluate(() => { window.__fast = false; window.__dur = 4; window.__hold = true; const O = window.OREN; O.hush(); O.say(O.sayNow); });   /* a word lit, mid-question */
    await sleep(200); await p.evaluate(() => window.__next && window.__next()); await sleep(1200); await L.shot(p, { path: L.SHOTDIR + `/421-quiz-${L.variant}.png` });
    await p.evaluate(() => { window.__hold = false; window.__next && window.__next(); window.__fast = true; }); await sleep(300); }
  r = await readHeld('#sTal .tqc .qq', undefined);
  ok('#421 timing unknown: the whole line lights up while it is read', r.seen.length >= 1 && r.seen.includes([...Array(r.words).keys()].join(',')) && r.after === 0, JSON.stringify(r));
  ok('#421 no new button on the question', await p.evaluate(() => document.querySelectorAll('#sTal .tqc .qq button:not(.rdb)').length === 0));
  // the math play bubble, the home sentence
  await p.evaluate(() => { window.OREN.showMap(); }); await sleep(200);
  await p.evaluate(() => { const X = window.__oren4, lv = X.ALLLV.find(l => l.id === 'num-pv2-1') || X.ALLLV.find(l => l.type === 'game'); X.save.story[lv.w.id + '-in'] = 1; X.startLevel(lv); }); await sleep(500);
  r = await readHeld('#sPlay .wcard', 3);
  ok('#421 math word question: its words light one by one', r.words > 2 && r.seen.length >= 3 && r.seen.every(x => !x.includes(',')) && r.after === 0, JSON.stringify(r));
  await p.evaluate(() => { window.OREN.showMap(); }); await sleep(300);
  r = await readHeld('#sHome .hbub2', 3);
  ok('#421 home: the friend\'s sentence lights word by word', r.words > 1 && r.seen.length >= 2 && r.after === 0, JSON.stringify(r));
  await open('mus-rhythm'); await sleep(400);
  r = await readHeld('#sTal .lcap', 3);
  ok('#1421 rhythm caption (.lcap): its words light one by one while it is read', r.words > 2 && r.seen.length >= 3 && r.seen.every(x => !x.includes(',')) && r.after === 0, JSON.stringify(r));
  const bf = await p.evaluate(async () => { const O = window.OREN, el = document.querySelector('#sTal .lcap'), w = ms => new Promise(r => setTimeout(r, ms)), ss = window.speechSynthesis, sp0 = ss.speak;
    const ok0 = window.__gv.ok; window.__gv.ok = false; window.__fast = false; window.__noAuto = true; let u0 = null; ss.speak = u => { u0 = u; u.onstart && u.onstart(); };   /* the browser voice, no clip */
    O.hush(); await w(50); window.__gv.pending = false; window.__gv.ok = false; O.say(el.textContent.replace('🔊', '')); await w(300);
    const n = el.querySelectorAll('.rw').length, lit = el.querySelectorAll('.rw.on').length; if (u0 && u0.onend) u0.onend(); await w(100);
    const after = el.querySelectorAll('.rw.on').length; ss.speak = sp0; window.__gv.ok = ok0; window.__fast = true; return { n, lit, after, spoke: !!u0 }; });
  ok('#1421 browser voice (no clip): the whole line lights while it is spoken, then goes out', bf.spoke && bf.n > 2 && bf.lit === bf.n && bf.after === 0, JSON.stringify(bf));
  await p.evaluate(() => { window.OREN.showMap(); }); await sleep(200);
  // stories keep their own light (a tap on a line); the instruction light never runs at the same time
  ok('#421 the stories\' highlighter is the one used (T.readFollow in reading.js)', await p.evaluate(() => typeof window.TAL.readFollow === 'function'));
  // ================= #836 "how do I feel" suggests a calm mission not played today =================
  const feelReply = (played, quick) => p.evaluate(async ([played, quick]) => { const O = window.OREN, T = window.TAL, d = T.dailyEnsure(); d.t = played.slice(); d.done = played.map(() => 1); d.q = quick.slice(); O.persist();
    T.ACT['mind-feel'].run(O.showMap); await new Promise(r => setTimeout(r, 100)); document.querySelector('#sTal .face').click(); await new Promise(r => setTimeout(r, 150));
    const names = { 'mind-jar': 'צִנְצֶנֶת', 'mind-sounds': 'צְלִילִים', 'mind-breath': 'בּוּעָה', 'mind-scan': 'סְרִיקַת' }, said = document.querySelector('#sTal .lsent'), go = document.querySelector('#sTal .bigbtn:not(.plain)');
    return { go: !!go, no: !!document.querySelector('#sTal .bigbtn.plain'), line: said ? said.textContent : '', named: said ? Object.keys(names).filter(k => said.textContent.includes(names[k])) : [] }; }, [played, quick]);
  let fr = await feelReply([], []);
  ok('#836 happy, nothing played: the gratitude jar as before, the line names it', fr.go && fr.named.join() === 'mind-jar', JSON.stringify(fr));
  fr = await feelReply(['mind-jar'], []);
  if (process.env.SHOTS) await L.shot(p, { path: L.SHOTDIR + `/836-feel-${L.variant}.png` });
  ok('#836 happy, jar played today (path): another mission, the line names it, not the jar', fr.go && fr.named.length === 1 && fr.named[0] !== 'mind-jar', JSON.stringify(fr));
  fr = await feelReply([], ['mind-jar', 'mind-sounds']);
  ok('#836 happy, jar + sounds played (quick exits): a third one', fr.go && fr.named.length === 1 && !['mind-jar', 'mind-sounds'].includes(fr.named[0]), JSON.stringify(fr));
  fr = await feelReply(['mind-jar', 'mind-sounds'], ['mind-breath', 'mind-scan']);
  ok('#836 happy, all calm missions played today: no "let\'s try" button, only "not now"', !fr.go && fr.no && !fr.line, JSON.stringify(fr));
  await p.evaluate(() => { const d = window.TAL.dailyEnsure(); d.t = []; d.done = []; d.q = []; window.OREN.showMap(); });

  // ================= #6131 a calm activity the parent switched off is never offered =================
  const NAME = { 'mind-jar': 'צִנְצֶנֶת', 'mind-sounds': 'צְלִילִים', 'mind-breath': 'בּוּעָה', 'mind-scan': 'סְרִיקַת' };
  const ask = (face, off, played) => p.evaluate(async ([face, off, played, NAME]) => { const O = window.OREN, T = window.TAL, d = T.dailyEnsure(); d.t = []; d.done = []; d.q = played.slice();
    O.save.set.offA = Object.fromEntries(off.map(k => [k, 1])); O.persist(); T.ACT['mind-feel'].run(O.showMap); await new Promise(r => setTimeout(r, 100));
    document.querySelectorAll('#sTal .face')[face].click(); await new Promise(r => setTimeout(r, 150));
    const line = document.querySelector('#sTal .fresp .lsent'), go = document.querySelector('#sTal .bigbtn:not(.plain)');
    const res = { reply: !!(document.querySelector('#sTal .fresp h2') || {}).textContent, line: line ? line.textContent : '', named: line ? Object.keys(NAME).filter(k => line.textContent.includes(NAME[k])).join() : '', go: !!go, buttons: document.querySelectorAll('#sTal .btnrow button').length, no: !!document.querySelector('#sTal .bigbtn.plain') };
    if (go) { go.click(); await new Promise(r => setTimeout(r, 150)); res.opened = !document.querySelector('#sTal .fresp'); } return res; }, [face, off, played, NAME]);
  // per feeling (in screen order): its calm list, best first
  const LISTS = [['happy', ['mind-jar', 'mind-sounds', 'mind-breath']], ['calm', ['mind-sounds', 'mind-breath', 'mind-scan']], ['excited', ['mind-breath', 'mind-scan', 'mind-sounds']],
    ['tired', ['mind-scan', 'mind-sounds', 'mind-breath']], ['sad', ['mind-breath', 'mind-sounds', 'mind-scan']], ['angry', ['mind-breath', 'mind-sounds', 'mind-scan']]];
  for (const [i, [face, [a, b2, c]]] of LISTS.entries()) {
    let x = await ask(i, [a], []);
    ok(`#6131 ${face}: ${a} switched off, the next one (${b2}) is offered and opens`, x.go && x.named === b2 && x.opened, JSON.stringify(x));
    x = await ask(i, [a], [b2]);
    ok(`#6131 ${face}: ${a} off and ${b2} played today, ${c} is offered`, x.go && x.named === c, JSON.stringify(x));
    x = await ask(i, [a, b2], [c]);
    ok(`#6131 ${face}: all off or played: the reply shows, no offer, no try button, only "not now"`, x.reply && !x.line && !x.go && x.no && x.buttons === 1, JSON.stringify(x));
    x = await ask(i, [], []);
    ok(`#6131 ${face}: switched on again, ${a} is offered again`, x.go && x.named === a, JSON.stringify(x));
  }
  await p.evaluate(() => { const d = window.TAL.dailyEnsure(); d.t = []; d.done = []; d.q = []; window.OREN.save.set.offA = {}; window.OREN.showMap(); });

  // ================= #2728 calm sounds played again today (not the first time ever) still count as played today: the feel offer does not repeat them =================
  {const r = await p.evaluate(async () => { const O = window.OREN, T = window.TAL, d = T.dailyEnsure(); d.t = []; d.done = []; d.q = []; T.S().tl['mind-sounds'] = { s: 3, n: 4, b: 0 }; O.persist();
      const gemsBefore = O.save.gems;
      T.ACT['mind-sounds'].run(O.showMap); await new Promise(r => setTimeout(r, 100)); document.querySelector('#sTal .ambb').click();
      const real = Date.now; Date.now = () => real() + 61000; await new Promise(r => setTimeout(r, 1300)); Date.now = real;
      return { q: (T.dailyEnsure().q || []).slice(), n: T.S().tl['mind-sounds'].n, fin: !!document.querySelector('#sTal .faces.sm'), gemsBefore, gemsAfter: O.save.gems }; });
    ok('#2728 sounds played a later time today is in today\'s played list (no repeat offer); the first-time gems stay first-time only', r.fin && r.q.includes('mind-sounds') && r.n === 5 && r.gemsAfter === r.gemsBefore, JSON.stringify(r));
    await p.evaluate(() => { const d = window.TAL.dailyEnsure(); d.t = []; d.done = []; d.q = []; window.OREN.showMap(); });}
  // ================= #1007 a right answer pops: confetti, light vibration, a note that rises with the streak =================
  await p.evaluate(() => { const O = window.OREN; window.__vib = 0; navigator.vibrate = () => { window.__vib++; return true; }; window.__notes = [];
    for (const k of ['ok', 'no']) { const f = O.RAW[k]; O.RAW[k] = (...a) => { window.__notes.push(k === 'ok' ? 'ok' + a[0] : 'no'); return f(...a); }; }
    window.__pop.streak = 0; });
  const seq = () => p.evaluate(() => { const n = window.__notes.slice(); window.__notes.length = 0; return n; });
  await p.evaluate(() => { const O = window.OREN; for (let i = 0; i < 9; i++) O.sfx.ok(0); O.sfx.no(); O.sfx.ok(5); O.sfx.ok(5); });
  let nt = await seq();
  ok('#1007 each right answer in a row is a higher note, the top note stays, a miss starts again (whatever the caller passes)', nt.join() === 'ok0,ok1,ok2,ok3,ok4,ok5,ok6,ok7,ok7,no,ok0,ok1', nt.join());
  await p.evaluate(() => { const O = window.OREN; window.__pop.streak = 0; O.sfx.ok(); O.sfx.ok(); O.setScreen('sTal', 'meadow', O.showMap); O.sfx.ok(); });
  nt = await seq();
  ok('#1007 a new screen starts the streak again', nt.join() === 'ok0,ok1,ok0', nt.join());
  // #1809: wait for the state (pixels drawn / canvas empty), never a fixed delay: the confetti lives a number of animation FRAMES, so its wall time grows on a slow CI box
  const inkPx = () => { const cv = document.querySelector('#fx'), d = cv.getContext('2d').getImageData(0, 0, cv.width, cv.height).data; let n = 0; for (let i = 3; i < d.length; i += 4) if (d[i]) n++; return n; };
  const waitInk = (more, ms) => p.evaluate(async ([more, ms, src]) => { const ink = eval('(' + src + ')'); const t0 = performance.now(); let n = ink();
    let fr = 0; while (more ? n <= 20 : n > 0) { if (performance.now() - t0 > ms) break; await new Promise(r => requestAnimationFrame(r)); fr++; n = ink(); } window.__inkFrames = fr; return n; }, [more, ms, inkPx.toString()]);
  const ctr = () => p.evaluate(() => ({ conf: window.__pop.conf, vib: window.__pop.vib, v: window.__vib, n: window.__pop.n }));
  await sleep(100); /* the product skips a pop within 50 ms of the last burst (dedupe rule): this is the one wait that IS about time */ let ppc0 = await ctr(); await p.evaluate(async () => { window.OREN.sfx.ok(0); await Promise.resolve(); await new Promise(r => requestAnimationFrame(r)); }); let ppc1 = await ctr();
  ok('#1007 a right answer: one small confetti burst and one light vibration', ppc1.conf === ppc0.conf + 1 && ppc1.vib === ppc0.vib + 1 && ppc1.v === ppc0.v + 1, JSON.stringify({ ppc0, ppc1 }));
  await p.evaluate(async () => { window.OREN.sfx.yes(2); window.OREN.sfx.no(); await Promise.resolve(); await new Promise(r => requestAnimationFrame(r)); }); let ppc2 = await ctr();
  ok('#1007 a plain confirmation (sfx.yes) and a miss: no pop, no vibration', ppc2.conf === ppc1.conf && ppc2.vib === ppc1.vib && ppc2.n === ppc1.n, JSON.stringify({ ppc1, ppc2 }));
  await p.evaluate(async () => { document.body.classList.add('inpar'); window.OREN.sfx.ok(0); document.body.classList.remove('inpar'); await Promise.resolve(); await new Promise(r => requestAnimationFrame(r)); }); let ppc3 = await ctr();
  ok('#1007 the parent panel never pops', ppc3.conf === ppc2.conf && ppc3.vib === ppc2.vib, JSON.stringify({ ppc2, ppc3 }));
  // review of #1007: the effects canvas covers the whole screen (not the 300x150 default), and a burst lands where the tap was
  const fxs = await p.evaluate(() => { const cv = document.querySelector('#fx'), a = document.querySelector('#app').getBoundingClientRect(), c = cv.getBoundingClientRect(), d = devicePixelRatio;
    return { a: [a.left, a.top, a.width, a.height].map(Math.round), c: [c.left, c.top, c.width, c.height].map(Math.round), vw: innerWidth, vh: innerHeight, bw: cv.width, bh: cv.height, d }; });
  ok('#1007 the effects canvas covers the whole app (' + fxs.vw + 'x' + fxs.vh + ')', fxs.c.join() === fxs.a.join() && fxs.c[2] >= fxs.vw * .9 && fxs.c[3] >= fxs.vh * .9
    && Math.abs(fxs.bw - fxs.c[2] * fxs.d) <= 2 && Math.abs(fxs.bh - fxs.c[3] * fxs.d) <= 2, JSON.stringify(fxs));
  const near = await p.evaluate(async () => { window.__fast = false; const cv = document.querySelector('#fx'), g = cv.getContext('2d'), c = cv.getBoundingClientRect(), d = devicePixelRatio;
    const tx = c.left + c.width * .75, ty = c.top + c.height * .6; g.clearRect(0, 0, cv.width, cv.height); window.OREN.burst(tx - c.left, ty - c.top, 24, .5);
    for (let k = 0; k < 3; k++) await new Promise(r => requestAnimationFrame(r)); const im = g.getImageData(0, 0, cv.width, cv.height).data; let n = 0, sx = 0, sy = 0;
    for (let i = 3; i < im.length; i += 4) if (im[i]) { const k = i >> 2; sx += k % cv.width; sy += (k / cv.width) | 0; n++; }
    window.__fast = true; return { n, dx: n ? Math.abs(sx / n / d - (tx - c.left)) : -1, dy: n ? Math.abs(sy / n / d - (ty - c.top)) : -1, w: c.width, h: c.height }; });
  ok('#1007 a burst is drawn around the tap point (same coordinates as the tap)', near.n > 20 && near.dx < near.w * .15 && near.dy < near.h * .25, JSON.stringify(near));
  await p.evaluate(async () => { window.__fast = false; const cv = document.querySelector('#fx'), g = cv.getContext('2d'); g.clearRect(0, 0, cv.width, cv.height); window.OREN.sfx.ok(0); window.__fast = false; return true; });
  const px = await waitInk(true, 5000); await p.evaluate(() => { window.__fast = true; });
  ok('#1007 the confetti is really drawn (some pixels on the effects canvas)', px > 20, 'px=' + px);
  await p.evaluate(() => { window.__fast = false; const cv = document.querySelector('#fx'); cv.getContext('2d').clearRect(0, 0, cv.width, cv.height); window.OREN.sfx.ok(0); });
  await waitInk(true, 5000); const small = await waitInk(false, 8000); const smallFr = await p.evaluate(() => { window.__fast = true; return window.__inkFrames; });
  ok('#1007 ...and short: gone once its animation frames ran out (at most 140 animation frames, counted not timed)', small === 0 && smallFr <= 140, 'px=' + small + ' frames=' + smallFr);
  await p.evaluate(() => { window.__celeb.big = 0; window.__celeb.rain = 0; window.OREN.sfx.ok(0); });
  ok('#1007 the big chapter celebration (#427) is not triggered by a pop', await p.evaluate(() => !window.__celeb.big && !window.__celeb.rain));
  // a real activity: click options (a wrong one resets the streak, the right one pops once and never waits)
  await open('sci-body'); await sleep(400); await seq(); ppc0 = await ctr();
  // #1809 cause: the quiz ignores a tap within 400 ms of the question showing (O.tapTooSoon), so a blind click on a slow CI box was swallowed (or two wrong clicks locked the question) and no right click ever happened.
  // Now: wait for the question to be on screen (state), click one wrong option then the right one (__quiz.ans), and retry each click until the option shows its state (bad / ok); frames, no fixed delay.
  const real = await p.evaluate(async () => { const frame = () => new Promise(r => requestAnimationFrame(r)); let dt = -1;
    const wrap = () => document.querySelector('#sTal .chs');
    const until = async f => { const t0 = performance.now(); while (!f()) { if (performance.now() - t0 > 15000) return false; await frame(); } return true; };
    if (!await until(() => wrap() && window.__quiz && window.__quiz.ans != null)) return { dt, why: 'no question' };
    const ans = window.__quiz.ans, ch = [...wrap().children], wrong = ch.findIndex((_, k) => k !== ans);
    await until(() => { if (!ch[wrong].classList.contains('bad')) ch[wrong].click(); return ch[wrong].classList.contains('bad'); });
    // #2293 flaky: under load the first wrong click can move the quiz on (a new question, new buttons), so the right click used the old buttons and never popped.
    // Each frame re-reads the CURRENT question and its buttons; the pop is judged from the counters of the click that really made an option 'ok'.
    let c0 = 0, v0 = 0, hit = false; await until(() => { const cur = window.__quiz && window.__quiz.ans, w = wrap(); if (cur == null || !w) return false; const b = w.children[cur]; if (!b) return false;
      c0 = window.__pop.conf; v0 = window.__pop.vib; b.click(); if (b.classList.contains('ok')) { hit = true; return true; } return false; });
    if (hit) { await Promise.resolve(); dt = (window.__pop.conf > c0 && window.__pop.vib > v0) ? 0 : -1; }
    return { dt }; });
  nt = await seq(); ppc1 = await ctr();
  ok('#1007 in a real quiz: a right click pops at once (confetti + vibration), a note index = right answers in a row since the last miss', ppc1.conf > ppc0.conf && ppc1.vib > ppc0.vib && real.dt === 0 && nt.length >= 1
    && (() => { let s = 0; return nt.every(x => x === 'no' ? (s = 0, true) : x === 'ok' + Math.min(s++, 7)); })(), JSON.stringify({ ppc0, ppc1, real, nt }));
  await p.evaluate(() => { document.querySelector('#ov').hidden = true; window.OREN.showMap(); });
  // review of #1007: choosing a face (sad, angry, tired...) is not a right answer, so it never pops
  await sleep(100); ppc0 = await ctr();
  const faces = await p.evaluate(async () => { const T = window.TAL, O = window.OREN, picked = []; window.__notes.length = 0;
    for (let i = 0; ; i++) { T.ACT['mind-feel'].run(O.showMap); await new Promise(r => setTimeout(r, 100));
      const f = document.querySelectorAll('#sTal .face')[i]; if (!f) break; picked.push(f.querySelector('span').textContent); f.click(); await new Promise(r => setTimeout(r, 100)); }
    O.showMap(); return { picked, notes: window.__notes.slice() }; });
  ppc1 = await ctr();
  ok('#1007 tapping a face in the feelings check-in causes no pop (no confetti, no vibration, no streak note)', ppc1.conf === ppc0.conf && ppc1.vib === ppc0.vib && ppc1.n === ppc0.n && faces.picked.includes('עָצוּב') && !faces.notes.some(x => x.startsWith('ok')), JSON.stringify({ ppc0, ppc1, faces }));
  // ================= #1008 'What is hiding?': each right answer uncovers a piece of a hidden original picture =================
  const hid = () => p.evaluate(() => { const h = document.querySelector('#sTal .hid'), R = x => x && x.getBoundingClientRect(), hr = R(h), card = R(document.querySelector('#sTal .tqc')), row = R(document.querySelector('#sTal .chs'));
    const hs = window.__hide; return { has: !!h, total: hs && hs.total, open: hs && hs.open, whole: !!(h && h.classList.contains('whole')), tiles: h ? h.querySelectorAll('.hp').length : -1, gone: h ? h.querySelectorAll('.hp.gone').length : -1,
      btn: h ? h.querySelectorAll('button,a,input,[onclick]').length : -1, svg: !!(h && h.querySelector('svg')), name: hs && hs.name,
      hw: hr && hr.width, hh: hr && hr.height, ca: card ? card.width * card.height : 0, ha: hr ? hr.width * hr.height : 0,
      overlap: !!(hr && ((card && hr.bottom > card.top + 1 && hr.top < card.bottom - 1 && hr.right > card.left + 1 && hr.left < card.right - 1) || (row && hr.bottom > row.top + 1 && hr.top < row.bottom - 1 && hr.right > row.left + 1 && hr.left < row.right - 1))),
      inView: !!(hr && hr.left >= 0 && hr.right <= innerWidth && hr.top >= 0), vh: innerHeight, rowBottom: row ? row.bottom : 0 }; });
  // returns how many answers the question had: a planned miss needs 3+, or the miss ends the question (q.opts.length<=2) and the next right click is ignored
  const clickQ = good => p.evaluate(good => { const q = window.__quiz, ch = [...document.querySelector('#sTal .chs').children], right = ch[q.ans];
    const b = good ? right : ch.find(x => x !== right && !x.disabled); b.click(); return ch.length; }, good);
  const said = () => p.evaluate(() => window.__said.splice(0));
  await p.evaluate(() => { const O = window.OREN; window.__said = []; if (!window.__sayWrapped) { window.__sayWrapped = 1; const f = O.say; O.say = (...a) => { window.__said.push(String(a[0])); return f(...a); }; } });
  // review of #1522: 'read-pw' always has 3 answers and is not adaptive (not in TAL.ADAPT); the adaptive 'sci-body' can drop to 2 answers after earlier misses in this suite
  await open('read-pw'); await sleep(400);
  let h0 = await hid(); const names = await p.evaluate(() => window.TAL.hideList ? window.TAL.hideList() : []);
  ok('#1008 a hidden picture (inline art, no button) opens with the mission: one piece per question, none open yet', h0.has && h0.svg && h0.btn === 0 && h0.total >= 3 && h0.tiles === h0.total && h0.open === 0 && h0.gone === 0 && !h0.whole, JSON.stringify(h0));
  ok('#1008 at least 6 original pictures, each with a Hebrew name with nikud that the voice says (pregen list)', names.length >= 6 && names.every(x => /[ְ-ׇ]/.test(x)), JSON.stringify(names));
  ok('#1008 the question stays the main thing: the picture is small, apart from the question and the answers, inside the screen', !h0.overlap && h0.inView && h0.ha < h0.ca * .6 && h0.hh <= (PHONE ? 110 : 140) && h0.rowBottom < h0.vh, JSON.stringify(h0));
  await L.shot(p, { path: L.SHOTDIR + `/1008-start-${L.variant}.png` });
  const n1 = await clickQ(false); await sleep(100); let h1 = await hid();
  ok('#1008 a miss removes nothing and takes nothing away', n1 >= 3 && h1.open === 0 && h1.gone === 0 && h1.tiles === h0.total, JSON.stringify({ answers: n1, ...h1 }));
  await clickQ(true); await sleep(100); h1 = await hid();
  ok('#1008 a right answer (also after a miss) removes exactly one piece', h1.open === 1 && h1.gone === 1 && !h1.whole, JSON.stringify(h1));
  await sleep(1500); const n2 = await clickQ(false); await sleep(100); let h2 = await hid();
  ok('#1008 the next question: the picture is still there with its piece open, a miss again changes nothing', n2 >= 3 && h2.has && h2.open === 1 && h2.gone === 1, JSON.stringify({ answers: n2, ...h2 }));
  await clickQ(true); await sleep(100); h2 = await hid();
  ok('#1008 the second right answer: two pieces open', h2.open === 2 && h2.gone === 2, JSON.stringify(h2));
  await L.shot(p, { path: L.SHOTDIR + `/1008-mid-${L.variant}.png` });
  await said();
  const fin = await p.evaluate(async total => { const tick = ms => new Promise(r => setTimeout(r, ms)); let seenWhole = false, opens = [];
    for (let k = 0; k < 12; k++) { await tick(1300); const w = document.querySelector('#sTal .chs'); if (!w) break; const q = window.__quiz;
      if (document.querySelector('#sTal .hid.whole')) seenWhole = true; opens.push(window.__hide && window.__hide.open);
      const b = w.children[q.ans]; if (!b || b.disabled) continue; b.click(); if (window.__hide && window.__hide.open >= total) break; }
    await tick(300); return { seenWhole, opens, open: window.__hide && window.__hide.open, whole: !!document.querySelector('#sTal .hid.whole'), name: window.__hide && window.__hide.name }; }, h0.total);
  await sleep(1300); const h3 = await hid(); const sd = await said();
  ok('#1008 after the last right answer the whole picture shows and the voice names it', (fin.whole || h3.whole) && h3.gone === h3.tiles && sd.some(x => x === (fin.name || h3.name)) && !!(fin.name || h3.name), JSON.stringify({ fin, h3, sd }));
  await L.shot(p, { path: L.SHOTDIR + `/1008-whole-${L.variant}.png` });
  await sleep(3200);
  ok('#1008 the mission ends as before (the result card, with the same whole picture on it, no new button)', await p.evaluate(() => !document.querySelector('#ov').hidden && !!document.querySelector('#ov .card .win .hid.whole svg') && !document.querySelector('#ov .card .hid button') && document.querySelectorAll('#ov .card .bigbtn').length <= 2));
  ok('#1010 the quiz mission: the card shows the picture it uncovered (the same one, no second picture)', await p.evaluate(() => window.__win.pic === window.__hide.pi && document.querySelectorAll('#ov .card .hid').length === 1));
  await p.evaluate(() => { document.querySelector('#ov').hidden = true; window.OREN.showMap(); });
  // all wrong: no piece opens during the mission, and the kid still gets the whole picture and its name at the end (a miss never costs him the surprise)
  await open('sci-body'); await sleep(400); await said();
  const miss = await p.evaluate(async () => { const tick = ms => new Promise(r => setTimeout(r, ms)); let mx = 0, n = 0;
    for (let k = 0; k < 8; k++) { const w = document.querySelector('#sTal .chs'); if (!w) break; const q = window.__quiz, right = w.children[q.ans];
      for (const b of [...w.children].filter(x => x !== right).slice(0, 2)) { b.click(); await tick(60); } mx = Math.max(mx, window.__hide ? window.__hide.open : 0); n++; await tick(2900); if (document.querySelector('#sTal .hid.whole')) break; }
    return { mx, n, whole: !!document.querySelector('#sTal .hid.whole') }; });
  ok('#1008 a mission of misses opens no piece (the pieces the kid did not open are shown together at the end)', miss.mx === 0 && miss.whole, JSON.stringify(miss));
  await sleep(3500); await p.evaluate(() => { document.querySelector('#ov').hidden = true; window.OREN.showMap(); });
  // ================= #1010 the small win: every mission ends with the same 2 s moment (friend dances + a picture is revealed) =================
  const winState = () => p.evaluate(() => { const c = document.querySelector('#ov:not([hidden]) .card'), w = c && c.querySelector('.win'), f = w && w.querySelector('.wf'), pic = w && w.querySelector('.hid');
    const R = x => x && x.getBoundingClientRect(), cr = R(c), fr = R(f), pr = R(pic), btn = c && c.querySelectorAll('.btnrow .bigbtn');
    return { card: !!c, win: !!w, friend: !!(f && f.querySelector('svg')), pic: !!(pic && pic.querySelector('svg')), pieces: pic ? pic.querySelectorAll('.hp').length : -1, gone: pic ? pic.querySelectorAll('.hp.gone').length : -1,
      whole: !!(pic && pic.classList.contains('whole')), dance: f ? getComputedStyle(f).animationName : '', dur: f ? getComputedStyle(f).animationDuration : '', buttons: w ? w.querySelectorAll('button,a,input,[onclick]').length : -1,
      one: btn ? btn.length : -1, inside: !!(cr && fr && pr && fr.left >= cr.left && pr.right <= cr.right && fr.top >= cr.top && pr.bottom <= cr.bottom), vh: innerHeight, bottom: cr ? cr.bottom : 0, n: window.__win.n }; });
  const closeOv = () => p.evaluate(() => { document.querySelector('#ov').hidden = true; window.OREN.showMap(); });
  await closeOv(); await sleep(100);
  // an activity mission that is not a quiz: a random original picture opens piece by piece
  await p.evaluate(() => { window.__fast = false; window.TAL.finishAct('think-maze', 0, 1, 3, () => {}, null, 'יָצָאתָ מֵהַמָּבוֹךְ!'); });
  await sleep(250); const w1 = await winState(); await sleep(900); const w2 = await winState(); await sleep(1200); const w3 = await winState();
  ok('#1010 an activity mission ends with the small win inside the result card: the friend (dancing, 2 s) and a picture with all its pieces still shut at first', w1.win && w1.friend && w1.pic && w1.pieces === 6 && w1.gone < 6 && !w1.whole && w1.dance === 'windance' && w1.dur === '2s', JSON.stringify(w1));
  ok('#1010 ...the picture opens piece by piece and is whole within the 2 s', w2.gone > w1.gone && w3.gone === 6 && w3.whole, JSON.stringify({ w1, w2, w3 }));
  ok('#1010 ...it adds no button and no screen: the card still has its one continue tap, and all of it fits the screen', w3.buttons === 0 && w3.one <= 2 && w3.inside && w3.bottom <= w3.vh, JSON.stringify(w3));
  await L.shot(p, { path: L.SHOTDIR + `/1010-win-${L.variant}.png` });
  await p.evaluate(() => { window.__fast = true; }); await closeOv(); await sleep(100);
  // the same moment on a result card that a game builds by itself (arcade, chess, reading...), and on a math level
  const n0 = (await winState()).n;
  await p.evaluate(() => { window.TAL.result({ title: 'כָּל הַכָּבוֹד!', stars: 2, gems: 0, back: () => {} }); }); await sleep(200);
  const w4 = await winState(); ok('#1010 a game result card (arcade, chess, reading...) gets the same moment', w4.win && w4.friend && w4.pic && w4.n === n0 + 1, JSON.stringify(w4));
  await closeOv(); await sleep(100);
  await p.evaluate(() => { const X = window.__oren4, lv = X.ALLLV.find(l => l.type === 'game'); X.save.story[lv.w.id + '-in'] = 1; X.startLevel(lv); }); await sleep(300);
  await p.evaluate(() => { window.__oren4.finishLevel(); }); await sleep(700); const w5 = await winState();
  ok('#1010 a math level ends with the same moment (the card replaces nothing else, it is the end screen)', w5.win && w5.friend && w5.pic && w5.pieces === 6 && w5.buttons === 0 && w5.one === 1, JSON.stringify(w5));
  await closeOv(); await sleep(100);
  // the daily training (אִמּוּן יוֹמִי) ends through its own branch of finishLevel: the same moment on its card
  const nT = (await winState()).n;
  await p.evaluate(() => { const X = window.__oren4, u = X.ALLU.find(x => !x.boss); X.save.s[u.id + '-0'] = X.save.s[u.id + '-0'] || 1; X.startTraining(); }); await sleep(300); // training draws from finished units
  await p.evaluate(() => { window.__oren4.finishLevel(); }); await sleep(700); const w6 = await winState();
  ok('#1010 the daily training ends with the same moment on its card', w6.win && w6.friend && w6.pic && w6.pieces === 6 && w6.buttons === 0 && w6.n === nT + 1, JSON.stringify(w6));
  await closeOv(); await sleep(100);
  // the big chapter celebration (#427) stays: the last scene of a chapter still plays confetti + the win music once, with the small win on its card
  await p.evaluate(async () => { const O = window.OREN, T = window.TAL, d = T.dailyEnsure(); O.save.mix = { c: 1, s: 5 }; d.t = ['think-maze', 'think-mem']; d.done = [0, 0]; d.bs = 0; d.ch = 'think'; d.claimed = 0; O.persist();
    window.__celeb.big = 0; window.FRIEND.stepStart(0); d.done[0] = 1; O.persist(); T.finishAct('think-maze', 0, 1, 3, () => {}, null, 'יָצָאתָ!'); await new Promise(r => setTimeout(r, 300)); });
  ok('#1010 the big chapter celebration (#427) stays, and its card has the small win too', await p.evaluate(() => window.__celeb.big === 1 && !!document.querySelector('#ov .card .win')));
  await closeOv();
  ok('no page errors', !errs.length, errs.join(' | '));
  await require('./feel-1158')(b, L, ok, res);   // batch #1158: friend mood, the hard-for-me-too line, button press, screen transitions, the 'new' dot
  await b.close(); L.finish('feel', res);
})().catch(e => { console.log('FAIL crashed — ' + e.message); console.log('RESULT feel 0 1'); process.exitCode = 1; });
