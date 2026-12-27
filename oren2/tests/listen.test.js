// clock-ok: (#2661) dates here are relative to the same real clock the page uses (yesterday, tomorrow, now), so no calendar day is assumed
// #389 Listen first: the answer buttons rest until the spoken question has ended (4 s at most; no voice: open at once).
// A fast tap after a wrong tap is not judged: the options rest 2 s, the friend says 'let's listen again', the question is read again.
// No penalty, no timer on screen.
// #435 questions that do not test reading (science, thinking, word math): the voice reads the answers one by one, each lit while
// it is read; reading exercises unchanged.
const L = require('./lib');
const { chromium } = require('playwright'); const sleep = L.sleep;
const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
const NIK = /[\u05B0-\u05C7]/;
const ACT = 'sci-animals';                                   /* a quiz with 4 options (window.__quiz tells the right one) */
(async () => {
  const b = await chromium.launch(); const ctx = await b.newContext(L.VIEWPORT);
  await ctx.addInitScript(() => { try { localStorage.clear(); } catch (e) {} window.__noFamily = true; window.__listen = true;
    /* a fake browser voice: keeps the last sentence; the test ends it by hand (u.onend) */
    const fake = { log: [], last: null, speaking: false, speak(u) { this.log.push(u.text); this.last = u; }, cancel() {}, getVoices() { return []; }, onvoiceschanged: null, addEventListener() {} };
    Object.defineProperty(window, 'speechSynthesis', { value: fake, configurable: true }); });
  const p = await ctx.newPage(); const errs = []; p.on('pageerror', e => errs.push(e.message)); await p.goto(L.URL); await L.noCoach(p);
  await p.evaluate(() => { const O = window.OREN, T = window.TAL; O.save.story.intro = 1; T.S().prof = { an: 'cat', col: '#3a8fc4', love: 'art' }; O.save.frk = Object.fromEntries(window.FRIEND.KINDS.map(k => [k.k, 1])); O.showMap(); });   /* #53 kinds already met: no first-time sentence before the question */
  await sleep(300);
  const open = () => p.evaluate(a => { speechSynthesis.log = []; speechSynthesis.last = null; window.TAL.ACT[a].run(() => {}); }, ACT);
  const st = () => p.evaluate(() => { const r = document.querySelector('#sTal .chs'); const q = window.__quiz;
    return { locked: !!(r && r.classList.contains('lsn')), n: r ? r.children.length : 0, ans: q && q.ans, judged: r ? r.querySelectorAll('.ok,.bad,.show').length : -1,
      said: speechSynthesis.log.slice(), timer: !!document.querySelector('#sTal .lsntimer,#sTal progress') }; });
  const tap = k => p.evaluate(k => { const r = document.querySelector('#sTal .chs'); r.children[k].click(); }, k);
  const wrongs = s => [...Array(s.n).keys()].filter(k => k !== s.ans);

  // --- 1. locked until the spoken question ends ---
  await open();
  await p.waitForFunction(() => speechSynthesis.log.length > 0, null, { timeout: 5000 }).catch(() => {});
  let s = await st();
  ok('question is read by itself', s.said.length >= 1, JSON.stringify(s.said));
  ok('answers rest while the question is read', s.locked);
  await tap(s.ans); s = await st();
  ok('a tap while resting is not judged (no penalty)', s.judged === 0 && s.locked, JSON.stringify(s));
  ok('no timer on screen', !s.timer);
  await L.shot(p, { path: L.SHOTDIR + `/389-listen-${L.variant}.png` });
  await p.evaluate(() => { const u = speechSynthesis.last; if (u && u.onend) u.onend({}); }); await sleep(150);
  s = await st();
  ok('the question ended: the answers open', !s.locked);
  await tap(wrongs(s)[0]); s = await st();
  ok('after that a tap is judged', s.judged === 1, JSON.stringify(s));

  // --- 2. two fast wrong taps: rest 2 s, the friend line, the question read again ---
  await sleep(100);
  await p.evaluate(() => { speechSynthesis.log = []; });
  await tap(wrongs(s)[1]); s = await st();
  ok('fast second wrong tap is not judged (no penalty)', s.judged === 1, JSON.stringify(s));
  ok('fast second wrong tap: the options rest', s.locked);
  const line = await p.evaluate(() => window.FRIEND.listen.line);
  // #397 one speech queue: the line waits until the friend's line before it has ended (never cut), so wait for it
  await p.waitForFunction(() => speechSynthesis.log.length > 0, null, { timeout: 3000 }).catch(() => {}); s = await st();
  ok('the friend says "let\'s listen again" (nikud)', s.said.length >= 1 && window_has(s.said[0], line) && NIK.test(line), JSON.stringify(s.said));
  ok('the friend line is in the voice pregen list', await p.evaluate(l => window.FRIEND.speakList().includes(l), line));
  const q0 = await p.evaluate(() => window.OREN.sayNow), q = await p.evaluate(() => window.FRIEND.noGoal(window.OREN.sayNow));   // #414 the mission's goal is said once, not again
  await p.evaluate(() => { const u = speechSynthesis.last; if (u && u.onend) u.onend({}); }); await sleep(150);
  s = await st();
  ok('then the question is read again', s.said.length >= 2 && s.said[s.said.length - 1] === speechSynthesis_like(q, s.said), JSON.stringify({ said: s.said, q }));
  ok('#414 the question read again is the question alone (the goal is not said again)', !/נלמד/.test(bare(s.said[s.said.length - 1] || '')) && (q0 === q || /נִלְמַד/.test(q0)), JSON.stringify({ said: s.said, q0 }));
  ok('still resting before 2 s', s.locked);
  await sleep(2100); s = await st();
  ok('after 2 s the options are open again', !s.locked);
  await tap(s.ans); s = await st();
  ok('the right answer still counts after the rest', await p.evaluate(() => !!document.querySelector('#sTal .chs .ok')), JSON.stringify(s));
  await sleep(1500);

  // --- 3. 4 s at most, even when the voice never ends ---
  await open(); await sleep(500); s = await st();
  ok('4 s cap: resting at first', s.locked);
  await sleep(2500); s = await st();
  ok('4 s cap: still resting at 3 s', s.locked);
  await sleep(1300); s = await st();
  ok('4 s cap: open after 4 s without the voice ending', !s.locked);

  // --- #408 the friend reacts to how the kid plays: one short line, at most one reaction per question ---
  // --- #53 the friend's first-time sentence (a new kind of task) comes first and does not open the answers; the question does ---
  await sleep(1500); await p.evaluate(() => { delete (window.OREN.save.frk || {}).know; delete (window.OREN.save.met || {}).know; }); await open();
  await p.waitForFunction(() => speechSynthesis.log.length > 0, null, { timeout: 5000 }).catch(() => {});
  const intro = await p.evaluate(() => window.FRIEND.KINDS.find(k => k.k === 'know').intro), nk = t => String(t || '').replace(/[\u0591-\u05C7]/g, '');
  s = await st(); const f1 = s.said.slice();
  await p.evaluate(() => { const u = speechSynthesis.last; if (u && u.onend) u.onend({}); }); await sleep(200); s = await st();
  ok('#53 a new kind of task: the friend\'s sentence first; its end does not open the answers, the question is read next', nk(f1[0]) === nk(intro) && s.locked && s.said.length >= 2 && nk(s.said[1]) !== nk(intro), JSON.stringify({ f1, said: s.said, locked: s.locked }));
  await p.evaluate(() => { const u = speechSynthesis.last; if (u && u.onend) u.onend({}); }); await sleep(200); s = await st();
  ok('#53 ...the question heard: the answers open', !s.locked, JSON.stringify(s));
  await p.evaluate(() => window.OREN.showMap()); await sleep(200);
  await p.evaluate(() => window.FRIEND._own());   /* #53 the friend's own lines are one per 30 s: start this part with none just said */
  const RX = await p.evaluate(() => { const R = window.FRIEND.react; R.QUIET = 700; return { lines: R.lines, NIK: Object.values(R.lines).every(t => /[ְ-ׇ]/.test(t)), all: Object.values(R.lines).every(t => window.FRIEND.speakList().includes(t)) }; });
  ok('#408 four triggers, one line each, nikud, all in the voice pregen list', Object.keys(RX.lines).length === 4 && RX.NIK && RX.all, JSON.stringify(RX));
  ok('#408 fast guessing is the listen-first line (one trigger)', RX.lines.fast === line, RX.lines.fast);
  const endVoice = () => p.evaluate(() => { const u = speechSynthesis.last; if (u && u.onend) u.onend({}); });
  /* the question was read to the end: end every line before it (the one speech queue waits for each), then the question's own line */
  const heard = async () => { for (let k = 0; k < 60; k++) { const st2 = await p.evaluate(back => { const b = t => String(t || '').replace(/[\u0591-\u05C7]/g, '').replace(/[^א-תa-z0-9]/gi, '');
        const q = b(window.OREN.sayNow).replace(b(back), '').slice(0, 10), u = speechSynthesis.last; return { q: !!q && !!u && b(u.text).includes(q), u: !!u }; }, RX.lines.back);
      await endVoice(); if (st2.q) break; await sleep(100); }
    await p.waitForFunction(() => { const r = document.querySelector('#sTal .chs'); return r && !r.classList.contains('lsn') && !(window.OREN.tapTooSoon && window.OREN.tapTooSoon()); }, null, { timeout: 5000 }).catch(() => {}); await sleep(50); };   /* #436: taps in the first 400 ms are ignored */
  const rlog = () => p.evaluate(() => window.FRIEND.react.log.slice());
  const fresh = () => p.evaluate(() => { window.FRIEND.react.log.length = 0; const O = window.OREN; O.save.frt = Date.now(); delete O.save.frh; });
  // silence: a long quiet while a question waits -> the friend offers a hint (the help button lights up), only once
  await fresh(); await open(); await heard(); await sleep(1100);
  let r = await p.evaluate(() => ({ last: window.FRIEND.last, offer: !!document.querySelector('#sTal .helpq.offer'), log: window.FRIEND.react.log.slice() }));
  ok('#408 silence: the friend offers a hint, the help button lights up', r.last === RX.lines.hint && r.offer && r.log.join() === 'hint', JSON.stringify(r));
  await endVoice(); await sleep(1100);
  ok('#408 silence: at most one reaction per question', (await rlog()).join() === 'hint', JSON.stringify(await rlog()));
  // fast guessing: the listen-first rest says its line once; no hint on that question afterwards
  await fresh(); await open(); await heard(); s = await st();
  await p.evaluate(() => { speechSynthesis.log = []; }); await tap(wrongs(s)[0]); await sleep(100); await tap(wrongs(s)[1]); await sleep(100);
  ok('#408 fast guessing: the listen-first line', (await rlog()).join() === 'fast' && await p.evaluate(() => window.FRIEND.last) === line, JSON.stringify(await rlog()));
  await endVoice(); await sleep(200); await endVoice(); await sleep(2300); await endVoice(); await sleep(1100);
  ok('#408 fast guessing: no second message on that question (no hint after it)', (await rlog()).join() === 'fast', JSON.stringify(await rlog()));
  // hard yesterday, right today: one line on the first right answer, then normal praise again
  const yday = await p.evaluate(() => { const d = new Date(); d.setDate(d.getDate() - 1); return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0'); });
  await fresh(); await p.evaluate(([a, y]) => { window.OREN.save.frh = { [a]: { d: y, n: 3 } }; }, [ACT, yday]);
  await open(); await heard(); s = await st(); await tap(s.ans); await sleep(100);
  ok('#408 hard yesterday, right today: the friend notices', await p.evaluate(() => window.FRIEND.last) === RX.lines.yday && (await rlog()).join() === 'yday', JSON.stringify(await rlog()));
  await sleep(1400); await heard(); s = await st(); await tap(s.ans); await sleep(100);
  ok('#408 ...only once (the next right answer gets the usual praise)', await p.evaluate(() => window.FRIEND.last) !== RX.lines.yday && (await rlog()).join() === 'yday', JSON.stringify(await rlog()));
  await fresh(); await p.evaluate(([a, y]) => { window.OREN.save.frh = { [a]: { d: y, n: 1 } }; }, [ACT, yday]);
  await open(); await heard(); s = await st(); await tap(s.ans); await sleep(1400);
  const noY = await p.evaluate(() => window.FRIEND.last);
  /* #2389 wait for the NEXT question's row first: a tap on the answered row is ignored */
  await p.waitForFunction(() => { const r = document.querySelector('#sTal .chs'); return r && !r.querySelector('.ok,.bad,.show,.pop'); }, null, { timeout: 5000 }).catch(() => {});
  let fh; for (let k = 0; k < 6; k++) { await heard(); s = await st(); await tap(wrongs(s)[0]); await sleep(150); fh = await p.evaluate(a => window.OREN.save.frh[a], ACT); if (fh && fh.n >= 1) break; }
  ok('#408 not hard yesterday (1 mistake): no line; today\'s mistakes are counted', noY !== RX.lines.yday && !(await rlog()).length && fh.n === 1 && fh.d !== yday, JSON.stringify({ noY, fh, log: await rlog() }));
  // #1341 math play (kind 'math', no activity id): hard yesterday, right today -> the same one line, once
  // #2927: through a REAL math level (keypad), not a direct FRIEND.onCorrect call
  await fresh(); await p.evaluate(([y]) => { window.OREN.save.frh = { math: { d: y, n: 3 } }; const O = window.OREN, X = window.__oren4, lv = O.ALLLV.find(l => l.id === 'num-pv2-1') || O.ALLLV.find(l => l.type === 'game'); O.save.story[lv.w.id + '-in'] = 1; O.startLevel(lv); }, [yday]); await sleep(900);
  const typeAns = async () => { const a = await p.evaluate(() => { const P = window.__oren4.play; return String(P.qs[P.i].ans); }); for (const ch of a) await p.click(`#pad .key[data-k="${ch}"]`); await p.click('#pad .key[data-k="go"]'); };
  await typeAns(); await sleep(300); const m1 = await p.evaluate(() => ({ last: window.FRIEND.last, log: window.FRIEND.react.log.slice() }));
  await p.waitForFunction(() => { const P = window.__oren4.play; return P && P.i >= 1 && !P.lock; }, null, { timeout: 8000 }).catch(() => {});
  await typeAns(); await sleep(300); const m2 = await p.evaluate(() => ({ last: window.FRIEND.last, log: window.FRIEND.react.log.slice() }));
  ok('#1341 math play (real level), hard yesterday, right today: the friend notices once', m1.last === RX.lines.yday && m1.log.join() === 'yday' && m2.log.join() === 'yday', JSON.stringify({ m1, m2 }));
  // back from a break: a welcome before the question is read, once
  await fresh(); await p.evaluate(() => { window.OREN.save.frt = Date.now() - 3 * 3600e3; });
  await open(); await sleep(150);
  r = await p.evaluate(() => ({ last: window.FRIEND.last, say: window.OREN.sayNow, log: window.FRIEND.react.log.slice() }));
  ok('#408 back from a break: the friend welcomes him, before the question', r.last === RX.lines.back && bare(r.say).startsWith(bare(RX.lines.back)) && r.log.join() === 'back', JSON.stringify(r));
  await endVoice(); await sleep(200); await endVoice(); await sleep(1100);
  ok('#408 back from a break: no second reaction on that question', (await rlog()).join() === 'back', JSON.stringify(await rlog()));
  await open(); await sleep(150);
  ok('#408 ...and no welcome again right after', (await rlog()).join() === 'back', JSON.stringify(await rlog()));
  await p.evaluate(() => { window.FRIEND.react.QUIET = 20000; window.OREN.showMap(); }); await sleep(200);

  // --- 4. no voice: open at once (offline, auto-read off) ---
  await p.evaluate(() => { Object.defineProperty(navigator, 'onLine', { get: () => false, configurable: true }); });
  await open(); await sleep(150); s = await st();
  ok('offline: the answers are open at once', s.n > 0 && !s.locked, JSON.stringify(s));
  await p.evaluate(() => { delete navigator.onLine; window.OREN.save.set.autoRead = 0; });
  await open(); await sleep(150); s = await st();
  ok('auto-read off (no voice): the answers are open at once', s.n > 0 && !s.locked, JSON.stringify(s));
  await p.evaluate(() => { delete window.OREN.save.set.autoRead; });

  // --- 5. the speed game keeps its own clock: never held ---
  const sp = await p.evaluate(async () => { const X = window.__oren4; X.playSpeed(X.WORLDS[0]); await new Promise(r => setTimeout(r, 400));
    let r = document.querySelector('#sPlay .chs'); if (!r) { r = document.createElement('div'); r.className = 'chs'; r.innerHTML = '<button class="chb">1</button>'; document.querySelector('#qa').appendChild(r); await new Promise(z => setTimeout(z, 50)); }
    return r ? (r.classList.contains('lsn') ? 'held' : 'open') : 'no-row'; });
  ok('speed game: answers are never held', sp === 'open', sp);

  // --- 6. #435 questions that do not test reading: the voice reads the answers one by one, each lit while it is read ---
  /* a fake Google voice: every clip plays 30 ms (or waits for __next() while __hold); at the start of each clip the lit buttons are noted */
  const c2 = await b.newContext(L.VIEWPORT);
  await c2.addInitScript(() => { try { localStorage.clear(); } catch (e) {} window.__noFamily = true; window.__listen = false; window.__aLog = []; window.__hold = false;
    window.Audio = function (u) { const t = new URLSearchParams(String(u).split('?')[1] || '').get('t'); const a = { paused: false, pause() { a.paused = true; }, addEventListener() {},
      play() { setTimeout(() => { if (a.paused) return; a.onplay && a.onplay(); a.onplaying && a.onplaying();
        window.__aLog.push({ t, lit: [...document.querySelectorAll('.chb.rdlit')].map(x => x.textContent.trim()) }); window.__next = () => { if (!a.paused) a.onended && a.onended(); };
        if (!window.__hold) setTimeout(window.__next, 30); }, 5); return Promise.resolve(); } }; return a; };
    setInterval(() => { if (window.__gv) window.__gv.ok = true; }, 20); });
  const q2 = await c2.newPage(); q2.on('pageerror', e => errs.push(e.message)); await q2.goto(L.URL); await L.noCoach(q2);
  await q2.evaluate(() => { const O = window.OREN, T = window.TAL; O.save.story.intro = 1; T.S().prof = { an: 'cat', col: '#3a8fc4', love: 'art' }; O.showMap(); });
  await sleep(300);
  /* open an activity, wait until its question (and the answers) were spoken to the end */
  const play = async run => { await q2.evaluate(run); await sleep(200); await q2.evaluate(() => { window.__aLog = []; window.OREN.hush(); window.OREN.say(window.OREN.sayNow); });
    await q2.waitForFunction(() => !window.__sq.cur && window.__aLog.length, null, { timeout: 8000 }).catch(() => {}); await sleep(100);
    return q2.evaluate(() => { const r = document.querySelector('#sTal .chs'); const bs = r ? [...r.querySelectorAll('.chb')].map(x => x.textContent.trim()) : [];
      return { bs, flag: !!(r && r.dataset.ra), say: window.OREN.sayNow, log: window.__aLog.slice(), litNow: document.querySelectorAll('.chb.rdlit').length }; }); };
  const readsAll = (name, s) => { const n = s.bs.length, tail = s.log.slice(-n), head = s.log.slice(0, -n);
    ok(`#435 ${name}: the answers are read after the question, one clip each`, n > 1 && s.flag && s.log.length > n && s.say.split('⁣').length > n, JSON.stringify({ bs: s.bs, say: s.say, log: s.log.map(x => x.t) }));
    ok(`#435 ${name}: each answer is lit while it is read, in order, and only it`, tail.length === n && tail.every((x, k) => x.lit.length === 1 && x.lit[0] === s.bs[k]) && head.every(x => !x.lit.length), JSON.stringify(s.log));
    ok(`#435 ${name}: no answer stays lit after the voice ended`, s.litNow === 0); };
  let s2 = await play(() => window.TAL.ACT['sci-body'].run(() => {}));
  readsAll('science (sci-body)', s2);
  ok('#435 science: the spoken answers have nikud', s2.say.split('⁣').slice(-s2.bs.length).every(x => NIK.test(x)), s2.say);
  readsAll('thinking (think-ser)', await play(() => window.TAL.ACT['think-ser'].run(() => {})));
  readsAll('word math (ln-math)', await play(() => window.LEARN.run('ln-math', () => {})));
  // a lit button looks different (the same light as the reading helper's word)
  const look = await q2.evaluate(() => { const r = document.querySelector('#sTal .chs'); const [a, c] = r.querySelectorAll('.chb'); a.classList.add('rdlit');
    const x = getComputedStyle(a), y = getComputedStyle(c); const d = x.backgroundColor !== y.backgroundColor || x.boxShadow !== y.boxShadow || x.outlineStyle !== y.outlineStyle; a.classList.remove('rdlit'); return d; });
  ok('#435 a lit answer looks different', look);
  // hush (screen change, next question) puts the light out at once
  const hu = await q2.evaluate(async () => { window.__hold = true; window.__aLog = []; const O = window.OREN; O.hush(); O.say(O.sayNow); const w = () => new Promise(r => setTimeout(r, 60));
    for (let k = 0; k < 30 && !document.querySelector('.chb.rdlit'); k++) { await w(); if (window.__aLog.length && window.__next) window.__next(); }
    return !!document.querySelector('.chb.rdlit'); });
  await L.shot(q2, { path: L.SHOTDIR + `/435-lit-${L.variant}.png` });   /* word math, an answer lit while it is read */
  const hu2 = await q2.evaluate(() => { window.OREN.hush(); window.__hold = false; return document.querySelectorAll('.chb.rdlit').length; });
  ok('#435 hush puts the light out', hu && hu2 === 0, JSON.stringify({ lit: hu, after: hu2 }));
  // reading exercises: unchanged (no answer clip of its own, nothing lit; the goal line is a clip of its own, #414)
  for (const id of ['read-pw', 'read-sent']) {
    const r = await play(new Function(`window.TAL.ACT['${id}'].run(()=>{})`));
    ok(`#435 reading exercise ${id}: no answer clips, nothing lit`, r.bs.length > 1 && !r.flag && r.log.every(x => !x.lit.length) && !r.say.split('\u2063').some(x => r.bs.some(y => y && bare(x.replace(/^\s*אוֹ\s+/, '')) === bare(y))), JSON.stringify(r));
  }
  // every answer clip of the numbers (word math, number series) is in the pregen list
  const pre = await q2.evaluate(() => { const L = new Set(window.TAL.choiceList()); return [0, 7, 20, 100].flatMap(n => [String(n), 'אוֹ ' + n]).filter(x => !L.has(x)); });
  const pre2 = await q2.evaluate(() => { const L = new Set(window.TAL.choiceList()); return ['אוֹסְטְרַלְיָה', 'יְרוּשָׁלַיִם', 'יוֹנֵק', 'אוֹ יוֹנֵק', 'סוֹל', 'רֹאשׁ', 'נָמוּךְ יוֹתֵר', 'תָּצוּף', 'מַיִם וְאוֹר', 'הַסּוֹלְלָה'].filter(x => ![...L].some(y => y.replace(/[\u0591-\u05C7]/g, '') === x.replace(/[\u0591-\u05C7]/g, '') || y === x)); });
  ok('#1412 answer words of the world/animal/music/science banks are in the pregen list', !pre2.length, pre2.join(' | '));
  ok('#435 number answers are in the pregen list', !pre.length, pre.join(' | '));
  // #1412 a question clip equal to a LATER answer's label does not light that answer; the real answers still light in order
  const ord = await q2.evaluate(() => { const O = window.OREN, d = document.createElement('div'); d.className = 'chs'; d.dataset.ra = 1;
    d.innerHTML = ['א', 'ב', 'ג'].map(x => '<button class="chb">' + x + '</button>').join(''); document.body.appendChild(d);
    const lit = () => [...d.querySelectorAll('.chb.rdlit')].map(x => x.textContent).join('');
    const seq = ['ב', 'א', 'ב', 'ג'].map(t => { O.emit('vpart', t); return lit(); }); O.hush(); d.remove(); return seq; });
  ok('#1412 a question clip equal to a later answer does not light it (then א, ב, ג in order)', ord.join('|') === '|א|ב|ג', JSON.stringify(ord));
  await c2.close();


  // --- 7. #1400 the Google voice path: whenever a clip stops, for any reason, the last voice event is false (the fake pause() fires no onended, like a real browser) ---
  const c3 = await b.newContext(L.VIEWPORT);
  await c3.addInitScript(() => { try { localStorage.clear(); } catch (e) {} window.__noFamily = true; window.__listen = true; window.__vl = []; window.__fa = []; window.__bad = 0;
    window.Audio = function (u) { const a = { paused: false, pause() { a.paused = true; }, addEventListener() {}, url: u,
      play() { const n = window.__fa.push(a); if (window.__bad && n > 1) return Promise.reject(new Error('x'));
        setTimeout(() => { if (a.paused) return; a.onplay && a.onplay(); a.onplaying && a.onplaying(); }, 5); return Promise.resolve(); } }; return a; };
    setInterval(() => { if (window.__gv) window.__gv.ok = true; }, 20); });
  const q3 = await c3.newPage(); q3.on('pageerror', e => errs.push(e.message)); await q3.goto(L.URL); await L.noCoach(q3);
  await q3.evaluate(() => { const O = window.OREN, T = window.TAL; O.save.story.intro = 1; T.S().prof = { an: 'cat', col: '#3a8fc4', love: 'art' }; O.save.frk = Object.fromEntries(window.FRIEND.KINDS.map(k => [k.k, 1])); O.showMap(); O.on('voice', (on, cut) => window.__vl.push([!!on, !!cut])); });
  await sleep(300);
  const rst = () => q3.evaluate(() => { window.OREN.hush(); window.__vl = []; window.__fa = []; window.__bad = 0; window.__sq.scr++; });
  const vl = () => q3.evaluate(() => window.__vl.map(x => x[0] ? 'on' : 'off').join());
  const sayG = (t, bad) => q3.evaluate(([t, bad]) => { window.__bad = bad ? 1 : 0; window.OREN.say(t); }, [t, bad]);
  const playing = () => q3.waitForFunction(() => window.__vl.length && window.__fa.length, null, { timeout: 4000 }).catch(() => {});
  await rst(); await sayG('שָׁלוֹם'); await playing(); await sleep(50);
  await q3.evaluate(() => window.OREN.hush()); await sleep(100);
  ok('#1400 hush while a Google clip plays: the last voice event is false (cut)', (await vl()) === 'on,off' && await q3.evaluate(() => window.__vl[1][1]), await vl());
  await rst(); await sayG('בֹּקֶר טוֹב'); await playing(); await sleep(50);
  await q3.evaluate(() => { const a = window.__fa[0]; a.error = { code: 3 }; a.onerror(); }); await sleep(100);
  ok('#1400 a Google clip that errors mid-play ends with voice false', (await vl()).startsWith('on,off'), await vl());
  await rst(); await sayG('לַיְלָה טוֹב'); await playing(); await sleep(50);
  await q3.evaluate(() => { window.__sq.scr++; window.__fa[0].onerror(); }); await sleep(100);
  ok('#1400 a Google clip dropped on a screen change ends with voice false', (await vl()) === 'on,off', await vl());
  await rst(); await sayG('אחד⁣שתיים', true); await playing(); await sleep(50);
  await q3.evaluate(() => window.__fa[0].onended()); await sleep(2500);
  ok('#1400 a multi-part sentence whose later part is missing ends with voice false', (await vl()) === 'on,off', await vl());
  await rst(); await sayG('שלוש⁣ארבע'); await playing(); await sleep(50);
  await q3.evaluate(() => window.__fa[0].onended()); await sleep(100);
  const mid = await vl();
  await q3.evaluate(() => window.__fa[1] && window.__fa[1].onended()); await sleep(100);
  ok('#1400 between two parts that play there is no voice false; the end sends it', mid === 'on,on' && (await vl()) === 'on,on,off', mid + ' / ' + await vl());
  // wait for the question's OWN clip (queued on the current screen): a late clip of the screen before it (the map's auto-read, 300 ms) also fills __fa; cutting
  // that one let the question start after the cut, and the fake clip never ends, so no hint ever came (#5789)
  const asked = () => q3.waitForFunction(() => window.__fa.length && window.__sq.cur && window.__sq.cur.scr === window.__sq.scr, null, { timeout: 30000 }).catch(() => {});
  // the friend's silence hint after a hush: once, QUIET after the voice stopped; the cut question does not open the answers early
  await rst(); await q3.evaluate(() => { window.FRIEND.react.QUIET = 900; window.FRIEND.react.log.length = 0; const O = window.OREN; O.save.frt = Date.now(); delete O.save.frh; window.TAL.ACT['sci-animals'].run(() => {}); });
  await asked(); await sleep(100);
  await q3.evaluate(() => window.OREN.hush());
  const lk = await q3.evaluate(() => { const r = document.querySelector('#sTal .chs'); return !!(r && r.classList.contains('lsn')); }); await sleep(300);
  const lk2 = await q3.evaluate(() => { const r = document.querySelector('#sTal .chs'); return !!(r && r.classList.contains('lsn')); });
  const early = await q3.evaluate(() => window.FRIEND.react.log.join());
  await q3.waitForFunction(() => window.FRIEND.react.log.join() === 'hint', null, { timeout: 30000 }).catch(() => {}); await sleep(300);   /* #3666 the 4 s cap opens the answers; the hint follows (QUIET after the voice stopped): wait for the hint itself, not a fixed 4.8 s that a loaded machine overran; the short settle after it shows it came once */
  const hintLog = await q3.evaluate(() => window.FRIEND.react.log.join());
  ok('#1400 a question cut by hush does not open the resting answers early', lk && lk2, JSON.stringify({ lk, lk2 }));
  ok('#1400 hush, then silence: the hint comes once, after QUIET (not before)', early === '' && hintLog === 'hint', JSON.stringify({ early, hintLog }));
  // #3053 the same with a sentence cut after its first part (the last part never plays): no early open, the hint comes once
  await q3.reload(); await L.noCoach(q3); await q3.evaluate(() => { const O = window.OREN, T = window.TAL; O.save.story.intro = 1; T.S().prof = { an: 'cat', col: '#3a8fc4', love: 'art' }; O.save.frk = Object.fromEntries(window.FRIEND.KINDS.map(k => [k.k, 1])); O.showMap(); });   /* a fresh friend: its 30 s line gap is free again */
  await sleep(300); await rst(); await q3.evaluate(() => { window.FRIEND.react.QUIET = 900; window.FRIEND.react.log.length = 0; const O = window.OREN; O.save.frt = Date.now(); delete O.save.frh; window.TAL.ACT['sci-animals'].run(() => {}); });
  await asked(); await sleep(100);
  await q3.evaluate(() => { const O = window.OREN; O.emit('voice', false, true); O.emit('voice', true); O.emit('voice', false); O.emit('voice', true); O.hush(); });   /* part 1 ends, part 2 starts and is cut: the last part never ends */
  const cutEarly = await q3.evaluate(() => window.FRIEND.react.log.join()); await q3.waitForFunction(() => window.FRIEND.react.log.join() === 'hint', null, { timeout: 30000 }).catch(() => {}); await sleep(300);   /* #3666 wait for the hint itself, then a short settle: it came once */
  const cutLog = await q3.evaluate(() => window.FRIEND.react.log.join());
  ok('#3053 a sentence cut before its last part: no hint early, then the hint comes once', cutEarly === '' && cutLog === 'hint', JSON.stringify({ cutEarly, cutLog }));
  await c3.close();

  // --- #1559 the gentle stop on content screens (friend.js FRIEND.hold): lesson card, early tap, after the voice, result card, line limit, setting ---
  const c4 = await b.newContext(L.VIEWPORT);
  await c4.addInitScript(() => { try { localStorage.clear(); } catch (e) {} window.__noFamily = true; window.__listen = true;
    const fake = { log: [], last: null, speaking: false, speak(u) { this.log.push(u.text); this.last = u; }, cancel() {}, getVoices() { return []; }, onvoiceschanged: null, addEventListener() {} };
    Object.defineProperty(window, 'speechSynthesis', { value: fake, configurable: true }); });
  const h4 = await c4.newPage(); await h4.goto(L.URL); await L.noCoach(h4);
  await h4.evaluate(() => { const O = window.OREN, T = window.TAL; O.save.story.intro = 1; T.S().prof = { an: 'cat', col: '#3a8fc4', love: 'art' }; O.save.frk = Object.fromEntries(window.FRIEND.KINDS.map(k => [k.k, 1])); O.showMap(); });
  await sleep(300);
  const lesson = async () => { await h4.evaluate(() => { window.__lessons = true; window.__n = 0; window.LESSONS.show(['sci-groups'], () => {}, () => {}); }); await sleep(250); };
  const infL = () => h4.evaluate(() => { const bt = document.querySelector('button.lcgo'); return { dim: !!bt && bt.classList.contains('hold'), shake: !!bt && bt.classList.contains('shake'), card: window.__quiz ? window.__quiz.i : -1, said: window.FRIEND.log.filter(t => /נִשְׁמַע/.test(t)).length }; });
  const tapL = () => h4.evaluate(() => document.querySelector('button.lcgo').click());
  const voiceOn = () => h4.evaluate(() => window.OREN.emit ? window.OREN.emit('voice', true) : 0);
  await lesson(); await sleep(450); await h4.evaluate(() => { const u = speechSynthesis.last; if (u && u.onstart) u.onstart({}); }); await sleep(100);
  await tapL(); let g = await infL();
  ok('#1559 lesson card, the voice reads: an early tap does not continue, the button shakes and rests, the friend line is said', g.card === 0 && g.shake && g.dim && g.said === 1, JSON.stringify(g));
  await tapL(); await sleep(300); g = await infL(); ok('#1559 a second tap during the wait still does not continue and the line is not repeated', g.card === 0 && g.said === 1, JSON.stringify(g));
  await sleep(2000); await tapL(); g = await infL(); ok('#1559 2 s after the first tap the button is open: continue works', g.card === 1, JSON.stringify(g));
  // after the voice has ended: at once, no shake, no line
  await h4.evaluate(() => { const u = speechSynthesis.last; if (u && u.onend) u.onend({}); }); await sleep(300);
  for (let k = 0; k < 3; k++) { await h4.evaluate(() => { const u = speechSynthesis.last; if (u && u.onend) u.onend({}); }); await sleep(150); }
  await tapL(); g = await infL(); ok('#1559 the voice ended: continue works at once, no shake, no line', g.card === 2 && !g.shake && g.said === 1, JSON.stringify(g));
  // the line limit: at most 3 a day, then only the shake + 2 s
  await h4.evaluate(() => { window.OREN.save.hold = { d: window.OREN.today(), n: 3 }; });
  await lesson(); await sleep(450); await h4.evaluate(() => { const u = speechSynthesis.last; if (u && u.onstart) u.onstart({}); }); await sleep(100); const before = (await infL()).said; await tapL(); g = await infL();
  ok('#1559 after the daily limit: shake + 2 s only, no friend line', g.shake && g.dim && g.card === 0 && g.said === before, JSON.stringify(g));
  // a result card is never held
  const rc = await h4.evaluate(async () => { const T = window.TAL; let hit = 0; T.result({ title: 'x', sub: '', stars: 1, gems: 0, back: () => { hit++; } }); await new Promise(r => setTimeout(r, 300));
    const bt = [...document.querySelectorAll('#ov button.bigbtn')].find(x => x.offsetParent); if (bt) { window.OREN.say('שלום'); bt.click(); } return { has: !!bt, hit, held: !!bt && (bt.matches(window.FRIEND.hold.SEL) || bt.classList.contains('hold')) }; });
  ok('#1559 a result card has a normal, instant continue', rc.has && rc.hit === 1 && !rc.held, JSON.stringify(rc));
  // the parent setting off: instant everywhere
  await h4.evaluate(() => { const st = window.OREN.save.set; st.rh = Object.assign(st.rh || {}, { hold: 0 }); });
  await lesson(); await sleep(450); await h4.evaluate(() => { const u = speechSynthesis.last; if (u && u.onstart) u.onstart({}); }); await sleep(100); await tapL(); g = await infL();
  ok('#1559 the setting "לא": the lesson card continues at once', g.card === 1 && !g.shake, JSON.stringify(g));
  await c4.close();

  ok('no page errors', !errs.length, errs.join(' | '));
  await b.close(); L.finish('listen', res);
})().catch(e => { res.forEach(l => console.log(l)); console.log('FAIL crashed — ' + e.message); console.log('RESULT listen 0 1'); process.exit(1); });
/* the fake voice gets the text as the game sends it (fullSpell may add marks): compare without nikud and spaces */
function bare(t) { return String(t || '').replace(/[֑-ׇ]/g, '').replace(/[^א-תa-z0-9]/gi, ''); }
function window_has(said, line) { return bare(said).includes(bare(line)); }
function speechSynthesis_like(q, said) { const last = said[said.length - 1]; return bare(last) === bare(q) || bare(last).includes(bare(q).slice(0, 12)) ? last : '(question not read again)'; }
