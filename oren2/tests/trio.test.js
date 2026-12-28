// #1558 the block trio: own voices, first meeting once (synced), visit timing, skip, parent setting off, each scene runs with one tap and goes on by itself.
const L = require('./lib');
const { chromium } = require('playwright'); const sleep = L.sleep;
const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
const NIK = /[ְ-ׇּׁׂ]/, HEB = /[א-ת]/;
(async () => {
  const b = await chromium.launch(); const ctx = await b.newContext(L.VIEWPORT);
  await ctx.addInitScript(() => { try { localStorage.clear(); } catch (e) {} window.__fast = true; window.__noFamily = true; });
  const p = await ctx.newPage(); const errs = []; p.on('pageerror', e => errs.push(e.message)); await p.goto(L.URL); await L.noCoach(p);
  await p.evaluate(() => { const O = window.OREN, T = window.TAL; O.save.story.intro = 1; T.S().prof = { an: 'cat', col: '#3a8fc4', love: 'art' }; delete T.S().set.noTrio; });
  const has = () => p.evaluate(() => !!document.querySelector('.trio'));
  const waitGone = () => p.waitForFunction(() => !document.querySelector('.trio'), null, { timeout: 15000, polling: 50 }).then(() => true, () => false);
  // --- characters, voices, lines ---
  const I = await p.evaluate(() => { const R = window.TRIO; return { v: R.voices(), fv: R.FV, n: Object.keys(R.CHARS).length, names: Object.fromEntries(Object.entries(R.CHARS).map(([k, c]) => [k, c.n])), sc: R.SCENES.length, sl: R.speakList(), lines: R.lines(), svg: Object.keys(R.CHARS).map(c => R.sprite(c).length > 200) }; });
  const vs = Object.values(I.v);
  ok('three original characters, each with a sprite', I.n === 3 && I.svg.every(Boolean));
  ok('three different Chirp3-HD Hebrew voices: not Kore, not the friend\'s', new Set(vs).size === 3 && vs.every(v => /^he-IL-Chirp3-HD-[A-Za-z]+$/.test(v) && v !== 'he-IL-Chirp3-HD-Kore' && v !== I.fv), JSON.stringify(vs));
  ok('the voices map per character: every line carries its speaker\'s voice', I.lines.every(l => l.v === (l.c === 'f' ? I.fv : I.v[l.c])) && I.lines.length > 20);
  ok('all trio lines have nikud and are in the pregen list', I.sl.length > 20 && !I.sl.filter(t => HEB.test(t) && !NIK.test(t)).length && I.lines.every(l => I.sl.includes(l.t)));
  // #1580 the owner's names: בּוֹנִי (builder) and גַּלִּי (brave one); no placeholder in any line, any scene, or the names
  const PLACE = /בַּנַּאי|אַמִּיץ|בנאי|אמיץ/, strip = s => s.replace(/[ְ-ׇ]/g, '');
  ok('#1580 names are בּוֹנִי and גַּלִּי, and every trio line (all scenes) is free of the placeholders', I.names.b === 'בּוֹנִי' && I.names.r === 'גַּלִּי' && !Object.values(I.names).concat(I.sl).filter(t => PLACE.test(t) || PLACE.test(strip(t))).length && I.sl.some(t => t.includes('אֲנִי בּוֹנִי')) && I.sl.some(t => t.includes('אֲנִי גַּלִּי')), JSON.stringify(I.names));
  ok('5-8 scenes', I.sc >= 5 && I.sc <= 8, String(I.sc));
  // --- parent setting off: no visit, no first meeting ---
  await p.evaluate(() => { window.TAL.S().set.noTrio = 1; });
  const off = await p.evaluate(() => { let called = 0; const f = window.TRIO.first(); window.TRIO.visit(() => called++); return { f, called, on: window.TRIO.on(), has: !!document.querySelector('.trio') }; });
  ok('setting off: no first meeting, no visit, the flow goes on', off.f === false && off.called === 1 && !off.on && !off.has);
  await p.evaluate(() => { delete window.TAL.S().set.noTrio; });
  // the day's time lock on and off (the real limit: 5 min allowed, 10 played), for the lock checks below
  await p.evaluate(() => { window.__lockOn = () => { const O = window.OREN, T = window.TAL, st = T.S().set; T.S().time[O.today()] = 600; st.lim = Object.assign({}, st.lim, { daily: 5 }); T.limCheck(); }; });
  const lockOff = () => p.evaluate(() => { const O = window.OREN, T = window.TAL; T.S().set.lim.daily = 0; T.S().set.lim.today = null; T.S().time[O.today()] = 0; T.limCheck(); document.querySelectorAll('.tlock').forEach(e => e.remove()); document.body.classList.remove('tlocked'); O.hush && O.hush(); });
  // --- the time is up on his first entry: no first meeting behind the lock, no voice over it; it waits for the next home (#1558 T3) ---
  // the real flow: today's limit used up, then home; nothing calls limCheck here (its own tick is every 2 s, later than the trio's 700 ms)
  await p.evaluate(() => { const O = window.OREN, T = window.TAL, st = T.S().set; st.lim = Object.assign({}, st.lim, { today: { d: O.today(), min: 5 } }); T.S().time[O.today()] = 600; O.showMap(); }); await sleep(1000);
  const LK = await p.evaluate(() => ({ lock: !!document.querySelector('.tlock:not(.tyay)'), trio: !!document.querySelector('.trio'), met: !!(window.OREN.save.trio || {}).met, said: window.TRIO.said.length, first: window.TRIO.first() }));
  ok('time is up: no first meeting behind the lock, no trio voice, the meeting is not used up', LK.lock && !LK.trio && !LK.met && !LK.said && LK.first === false, JSON.stringify(LK));
  await lockOff();
  // --- first meeting: on home, once, each greets by name, he gives each a block ---
  await p.evaluate(() => window.OREN.showMap()); await sleep(900);
  ok('first meeting: the trio arrives on home at once', await has());
  const F1 = await p.evaluate(() => ({ met: window.OREN.save.trio.met, chars: document.querySelectorAll('.trio .tch').length, blocks: document.querySelectorAll('.trio .tbk').length }));
  ok('first meeting: three builders + the friend, built from falling blocks, flag saved', F1.met === 1 && F1.chars === 4 && F1.blocks > 100, JSON.stringify(F1));
  await sleep(1500); // hellos
  const hello = await p.evaluate(() => window.TRIO.said.map(x => x.c + ':' + x.t));
  ok('first meeting: each introduces himself in turn and greets him by name', ['g', 'b', 'r'].every(c => hello.some(x => x.startsWith(c + ':') && /[א-ת]/.test(x))), JSON.stringify(hello));
  await p.waitForSelector('.trio .ttap', { timeout: 8000 }); await sleep(100);
  const tp = await p.evaluate(() => document.querySelectorAll('.trio .ttap').length); ok('first meeting: he can give each one a block (3 taps)', tp === 3, String(tp));
  const btns = p.locator('.trio .ttap'); for (let i = 0; i < 3; i++) await btns.nth(i).click({ force: true, timeout: 2000 }).catch(() => {}); await sleep(200);
  const given = await p.evaluate(() => document.querySelectorAll('.trio .tch.has').length); ok('each block lands on its builder', given === 3, String(given));
  ok('the meeting ends by itself', await waitGone());
  const again = await p.evaluate(() => { const o = window.OREN; window.TRIO.first(); const a = !!document.querySelector('.trio'); const s = JSON.parse(JSON.stringify(o.save)); o.persist(); return { a, met: s.trio.met }; });
  ok('the first meeting is once: not repeated on the next home', !again.a && again.met === 1);
  const sync = await p.evaluate(() => { const o = window.OREN; const keep = o.save.trio; o.save.trio = {}; o.mergeIn({ trio: { met: 1, n: 3 } }); const r = o.save.trio.met === 1; o.save.trio = keep; return r; });
  ok('the flag syncs: a save from another device with it set stops the meeting here', sync);
  // --- #6047 the home hint bubble never shows while the friends visit scene is open ---
  { await p.evaluate(() => { const R = window.TRIO, O = window.OREN; if (R.active()) R.skip(); window.__keepTrio = O.save.trio; window.__keepCoach = window.TAL.S().coach; O.save.trio = {}; window.TAL.S().coach = { tour: 1 }; window.__trioAuto = 60000;
      window.__both = 0; window.__sawTrio = 0; window.__bw = setInterval(() => { const t = !!document.querySelector('.trio'); if (t) window.__sawTrio++; if (t && document.querySelector('.coach')) window.__both++; }, 10); O.showMap(); });
    await p.waitForSelector('.trio', { timeout: 5000 }).catch(() => {}); await sleep(600);
    const A = await p.evaluate(() => { const T = window.TAL, b = document.querySelector('#sHome .bigbtn.huge'); const open = !!document.querySelector('.trio'); T.coach(b, 'רֶמֶז', 'c6047', 1);
      return { open, btn: !!b, saw: window.__sawTrio, both: window.__both, now: !!document.querySelector('.coach'), used: T.S().coach.c6047 | 0, home: T.S().coach.home | 0 }; });
    ok('#6047 the visit opens on home with the hint due: no hint bubble over the scene, and a hint asked for during it is not shown and not used up', A.open && A.btn && A.saw > 0 && !A.both && !A.now && !A.used && !A.home, JSON.stringify(A));
    const B = await p.evaluate(async () => { const T = window.TAL; window.TRIO.skip(); window.OREN.showMap(); for (let i = 0; i < 40 && !document.querySelector('.coach'); i++) await new Promise(r => setTimeout(r, 50)); clearInterval(window.__bw);
      const r = { trio: !!document.querySelector('.trio'), hint: !!document.querySelector('.coach'), home: T.S().coach.home | 0 }; window.OREN.save.trio = window.__keepTrio; T.S().coach = window.__keepCoach; delete window.__trioAuto; window.OREN.showMap(); return r; });
    ok('#6047 after the visit the next home shows the hint', !B.trio && B.hint && B.home === 1, JSON.stringify(B)); }
  // --- #2707 polish: sound button, replay, layout, pacing on the end of speech, finite pulse, one day source ---
  const P = await p.evaluate(async () => { const R = window.TRIO, t = R.state(); R._setDue(0); t.used = R.SCENES.filter(s => s.id !== 'tower').map(s => s.id); window.__trioAuto = 60000; R.visit(() => {});
    for (let i = 0; i < 60 && !(document.querySelector('.trio .tbub') && !document.querySelector('.trio .tbub').hidden); i++) await new Promise(r => setTimeout(r, 100)); const ov = document.querySelector('.trio'), q = s => ov.querySelector(s);
    const snd = q('.tsnd'), rep = q('.tbub .trep'), bub = q('.tbub').getBoundingClientRect(), row = q('.trow').getBoundingClientRect();
    const before = window.OREN.save.snd; if (snd) snd.click(); const after = window.OREN.save.snd; window.OREN.save.snd = before;
    const tap = q('.ttap'); const anim = tap ? getComputedStyle(tap).animationIterationCount : '';
    const r0 = q('.tch.g').getBoundingClientRect();
    return { snd: !!snd, sndVisible: !!snd && snd.getBoundingClientRect().width > 20, rep: !!rep, sndChanged: before !== after, gap: q('.trow').offsetTop - (q('.tbub').offsetTop + q('.tbub').offsetHeight), bubTop: bub.top, vh: innerHeight, chW: r0.width, anim }; });
  ok('#2707 a sound button stays on the overlay and changes the sound setting', P.snd && P.sndVisible && P.sndChanged, JSON.stringify(P));
  ok('#2707 the speech bubble has a replay (speaker) button', P.rep);
  const RP = await p.evaluate(async () => { const R = window.TRIO, O = window.OREN, ov = document.querySelector('.trio'), sb = ov.querySelector('.tsnd'), mb = document.querySelector('#btnMusic'), rep = ov.querySelector('.tbub .trep');
    const was = O.save.snd, same = []; for (let i = 0; i < 3; i++) { sb.click(); same.push(sb.title === mb.title && !!sb.title && sb.getAttribute('aria-label') === mb.getAttribute('aria-label') && sb.classList.contains('off') === mb.classList.contains('off') && sb.innerHTML === mb.innerHTML); } const back = O.save.snd === was;
    const line = ov.querySelector('.tbub .ttx').textContent, real = O.say, heard = []; O.say = t => { heard.push(t); }; rep.click(); O.say = real;
    return { same, back, heard, want: window.TAL.spk(line), icon: !!rep.querySelector('svg.say-ico') }; });
  ok('#5446 the overlay sound button copies the label, title and off state of the top bar one', RP.same.every(Boolean) && RP.back, JSON.stringify(RP));
  ok('#5446 a tap on replay says the line again', RP.heard.length === 1 && RP.heard[0] === RP.want, JSON.stringify(RP));
  ok('#5446 the replay button wears the same speaker icon as the other bubbles', RP.icon);
  ok('#2707 the bubble sits right above the cast (not far up in the sky)', P.gap >= -5 && P.gap < 60, String(P.gap));
  ok('#2707 the cast is bigger than before (80 px or more; was 62 on a phone)', P.chW >= 80, String(P.chW));
  ok('#2707 the tap buttons stop pulsing after a few cycles', P.anim !== 'infinite', P.anim);
  const PC = await p.evaluate(async () => { const R = window.TRIO, sl = ms => new Promise(r => setTimeout(r, ms)); R.skip(); R._setDue(0); R.state().used = R.SCENES.filter(s => s.id !== 'tower').map(s => s.id); window.__trioAuto = 60000;
    const n0 = R.said.length; R.visit(() => {}); for (let i = 0; i < 60 && R.said.length === n0; i++) await sl(100);
    window.__sq = { cur: { t: 'slow clip' }, list: [] }; const n1 = R.said.length; await sl(4500); const held = R.said.length - n1;
    window.__sq = { cur: null, list: [] }; await sl(900); const freed = R.said.length - n1; window.__sq = undefined; R.skip(); return { held, freed }; });
  ok('#2707 the next line waits for the end of the voice (a slow clip holds the bubble)', PC.held <= 1 && PC.freed > PC.held, JSON.stringify(PC));
  const DS = await p.evaluate(() => { const R = window.TRIO; return typeof R.dayNum === 'function' && R.dayNum() === Date.parse(R.state().day + 'T00:00:00Z') / 864e5; });
  ok('#2707 scene rotation uses the same (local) day as the used-today list', DS);
  await p.evaluate(() => { const R = window.TRIO; R.skip(); R.state().used = []; window.__trioAuto = 0; delete window.__trioAuto; window.OREN.showMap(); });
  // #5176 the music stays low under the overlay, also between lines (a line ending must not bring it back), and returns after
  const MU = await p.evaluate(async () => { const R = window.TRIO, O = window.OREN, was = O.save.snd; O.save.snd = 2; O.audio();
    const g = O.A.musicBus.gain, real = g.setTargetAtTime.bind(g); let v = null; g.setTargetAtTime = (x, ...a) => { v = x; return real(x, ...a); };
    O.duck(false); const full = v; R.skip(); R._setDue(0); R.state().used = []; window.__trioAuto = 60000; R.visit(() => {}); O.duck(true); O.duck(false); const under = v;
    R.skip(); const back = v; g.setTargetAtTime = real; O.save.snd = was; delete window.__trioAuto; R.state().used = []; O.showMap(); return { full, under, back }; });
  ok('#5176 the music stays low while the trio overlay is up and comes back when it closes', MU.full > 0 && MU.under < MU.full * 0.5 && MU.back === MU.full, JSON.stringify(MU));
  // --- visit timing ---
  const T1 = await p.evaluate(() => { const R = window.TRIO; const out = {}; R._setDue(Date.now() + 5 * 60e3); out.early = R.due(); R._setDue(0); out.late = R.due();
    let n = 0; const vis = R.visit(() => n++); out.visited = vis === true && !!document.querySelector('.trio'); out.nextBefore = n; out.due = R.state().due - Date.now(); out.again = R.due(); return out; });
  ok('timing: not before the gap; due after it', T1.early === false && T1.late === true);
  ok('a visit starts at the safe point and the flow waits for it', T1.visited && T1.nextBefore === 0);
  ok('the next visit is 10-15 min away (at most one per 10 min)', T1.due >= 10 * 60e3 - 2000 && T1.due <= 15 * 60e3 + 2000 && T1.again === false, String(T1.due));
  ok('skip: one tap on ✕ ends it and the flow goes on at once', await (async () => { await p.evaluate(() => { window.TRIO._done = () => { window.__skipped = 1; }; }); await p.locator('.trio .tskip').click(); return p.evaluate(() => !document.querySelector('.trio') && window.__skipped === 1); })());
  // --- no visit during a question / over a voice ---
  const busyT = await p.evaluate(() => { const R = window.TRIO; R._setDue(0); window.TAL.S(); window.__sq = { cur: { t: 'x' }, list: [] }; let n = 0; const v = R.visit(() => n++); const r = { v, n, has: !!document.querySelector('.trio') }; window.__sq = undefined; return r; });
  ok('never over a voice: the visit is skipped, the flow goes on', busyT.v !== true && busyT.n === 1 && !busyT.has);
  const dlg = await p.evaluate(() => { const R = window.TRIO; R._setDue(0); document.querySelector('#dlg').hidden = false; let n = 0; const v = R.visit(() => n++); document.querySelector('#dlg').hidden = true; return { v, n }; });
  ok('never over a question dialog', dlg.v !== true && dlg.n === 1);
  const lockT = await p.evaluate(() => { const R = window.TRIO; R._setDue(0); document.body.appendChild(Object.assign(document.createElement('div'), { className: 'hlock' })); let n = 0; const v = R.visit(() => n++); document.querySelectorAll('.hlock').forEach(e => e.remove()); return { v, n, has: !!document.querySelector('.trio') }; });
  ok('never over a rest lock: the visit is skipped, the flow goes on', lockT.v !== true && lockT.n === 1 && !lockT.has);
  // a lock that comes up during a visit stops it: no more trio lines, the flow goes on behind the lock
  const ML0 = await p.evaluate(() => { const R = window.TRIO; R._setDue(0); R.state().used = []; window.__ml = 0; R.visit(() => { window.__ml = 1; });
    const r = { started: !!document.querySelector('.trio'), n: R.said.length }; window.__lockOn(); return r; });
  await sleep(600);
  const ML = await p.evaluate(n0 => ({ lock: !!document.querySelector('.tlock:not(.tyay)'), trio: !!document.querySelector('.trio'), more: window.TRIO.said.length - n0, next: window.__ml }), ML0.n);
  ok('a lock that comes up during a visit stops it: no more trio voices, the flow goes on', ML0.started && ML.lock && !ML.trio && !ML.more && ML.next === 1, JSON.stringify({ ...ML0, ...ML }));
  await lockOff(); await p.evaluate(() => window.OREN.showMap()); await sleep(200);
  // --- every scene: runs, one tap changes what happens, and it goes on by itself ---
  const ids = I.sc && await p.evaluate(() => window.TRIO.SCENES.map(s => s.id));
  for (const id of ids) {
    // all other scenes count as used today, so the visit picks this one
    await p.evaluate(id => { const R = window.TRIO, t = R.state(); R._setDue(0);
      t.used = R.SCENES.filter(s => s.id !== id).map(s => s.id); window.__done = 0; R.visit(() => { window.__done = 1; }); }, id);
    const shoot = id === ids[0]; // 3 screenshots of one visit (#1558 Acceptance; dummy save, SHOTS=1 only): entrance, tap moment, result
    await sleep(500); const here = await p.evaluate(() => document.querySelector('.trio') && document.querySelector('.trio').dataset.scene);
    if (shoot) await L.shot(p, { path: L.SHOTDIR + `/trio-${L.variant}-1-entrance.png` });
    // wait for the ask, tap once
    await p.waitForSelector('.trio .ttap', { timeout: 8000 }).catch(() => {}); const tap = await p.locator('.trio .ttap').count();
    if (shoot && process.env.SHOTS) { await sleep(2200); await L.shot(p, { path: L.SHOTDIR + `/trio-${L.variant}-2-tap.png` }); } // the block fall is real-time CSS (~2 s); the tap waits 8 s
    if (tap) await p.locator('.trio .ttap').first().click({ force: true }); await sleep(150);
    const fx = await p.evaluate(() => document.querySelector('.trio') && document.querySelector('.trio').className);
    if (shoot) await L.shot(p, { path: L.SHOTDIR + `/trio-${L.variant}-3-result.png` });
    await waitGone(); const done = await p.evaluate(() => window.__done === 1 || window.__arc === 1 || !!document.querySelector('#sTal,#sHome,#sArc,.cab'));
    ok(`scene ${id}: plays, one tap changes it (fx class), ends and the flow goes on`, here === id && tap >= 1 && /fx-/.test(fx || '') && done, JSON.stringify({ here, tap, fx }));
    await p.evaluate(() => window.OREN.showMap()); await sleep(200); await p.evaluate(() => { const o = document.querySelector('.trio'); if (o) o.remove(); });
  }
  // --- no tap: it goes on by itself; each scene once a day ---
  const au = await p.evaluate(() => { window.__trioAuto = 300; const R = window.TRIO, t = R.state(); t.used = []; R._setDue(0); window.__d2 = 0; R.visit(() => { window.__d2 = 1; }); return R.state().used.length; });
  ok('a visit uses its scene for the day (each at most once a day)', au === 1);
  ok('no tap: it goes on by itself (~8 s, scaled in tests) and ends', await waitGone() && await p.evaluate(() => window.__d2 === 1));
  const day = await p.evaluate(() => { const R = window.TRIO, t = R.state(); t.used = R.SCENES.map(s => s.id); R._setDue(0); const none = !R.due(); t.day = '2000-01-01'; const next = R.due(); return { none, next }; });
  ok('all scenes used today: no more visits; a new day brings a fresh set', day.none && day.next);
  // #5512 the FIRST line of a visit, on the real clock (no __fast): the tail points at the speaker once the bubble's pop is over.
  // Every scene, not only the one the date picks (the 'prank' scene was wrong, and only on its own day)
  const rc = await b.newContext(L.VIEWPORT);
  await rc.addInitScript(() => { try { localStorage.clear(); } catch (e) {} window.__noFamily = true; });
  const firstLine = async id => { const q = await rc.newPage(); q.on('pageerror', e => errs.push(e.message)); await q.goto(L.URL); await L.noCoach(q);
    await q.evaluate(id => { const O = window.OREN, T = window.TAL, R = window.TRIO; O.save.story.intro = 1; T.S().prof = { an: 'cat', col: '#3a8fc4', love: 'art' }; delete T.S().set.noTrio; O.save.trio = { met: 1 }; R.state().used = R.SCENES.map(s => s.id).filter(x => x !== id); R._setDue(0); R.visit(() => {}); }, id);
    await q.waitForSelector('.trio .tbub:not([hidden])', { timeout: 10000 }); await sleep(600);
    const r = await q.evaluate(() => { const ov = document.querySelector('.trio'), bub = ov.querySelector('.tbub'), c = window.TRIO.said[window.TRIO.said.length - 1].c, sp = window.__zr(ov.querySelector('.tch.' + c)), br = window.__zr(bub), o = window.__zr(ov);
      const a = getComputedStyle(bub, '::after'), tail = br.left + bub.clientLeft + parseFloat(a.left) + parseFloat(a.marginLeft) + parseFloat(a.borderLeftWidth);
      return { scene: ov.dataset.scene, lines: window.TRIO.said.length, c, off: Math.round(tail - (sp.left + sp.width / 2)), inside: br.left >= o.left && br.right <= o.right }; });
    await q.close(); return r; };
  const all = await p.evaluate(() => window.TRIO.SCENES.map(s => s.id)), lines = [];
  for (let i = 0; i < all.length; i += 3) lines.push(...await Promise.all(all.slice(i, i + 3).map(firstLine)));   // three pages at a time
  for (const [i, id] of all.entries()) { const TL = lines[i];
    ok(`#5512 first line of scene ${id}: the bubble tail points at the speaker, the bubble is on the screen (real clock)`, TL.scene === id && TL.lines === 1 && Math.abs(TL.off) <= 2 && TL.inside, JSON.stringify(TL)); }
  ok('#5512 the prank opens with an outside speaker', lines[all.indexOf('prank')]?.c === 'g', JSON.stringify(lines[all.indexOf('prank')]));
  await rc.close();
  ok('no page errors', !errs.length, errs.join(' | '));
  await b.close(); L.finish('trio', res);
})().catch(e => { console.log('FAIL crashed — ' + e.message); console.log('RESULT trio 0 1'); process.exitCode = 1; });
