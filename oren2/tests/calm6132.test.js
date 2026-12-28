// #6132: the calm minute counts only seconds of sound that is heard; silent mode, muting, a time-up lock and a parent pause stop the loop; the maze speaks its screen line.
const L = require('./lib');
const { chromium } = require('playwright');
const { sleep } = L;
const USUAL = 'בְּחַר צְלִיל, עֲצֹם עֵינַיִם וְהַקְשֵׁב', OFF = 'הַצְּלִילִים כְּבוּיִים. לְחַץ עַל הָרַמְקוֹל לְמַעְלָה.';
(async () => {
  const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
  const b = await chromium.launch();
  const ctx = await b.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  await ctx.addInitScript(() => {
    try { localStorage.clear(); } catch (e) {} window.__fast = true; window.__noFamily = true;
    // the calm loop is the only looping 3 s buffer: keep the ones that are playing
    window.__loops = new Set(); const P = AudioBufferSourceNode.prototype, start = P.start, stop = P.stop;
    P.start = function (...a) { if (this.loop && this.buffer && this.buffer.duration === 3) window.__loops.add(this); return start.apply(this, a); };
    P.stop = function (...a) { window.__loops.delete(this); return stop.apply(this, a); };
  });
  const p = await ctx.newPage(); const errs = []; p.on('pageerror', e => errs.push(e.message));
  await p.goto(L.URL); await L.noCoach(p);
  await p.evaluate(() => { const O = window.OREN; O.save.story.intro = 1; window.TAL.S().prof = { an: 'cat', col: '#3a8fc4', love: 'art' }; O.showMap();
    window.__clock = Date.now(); Date.now = () => window.__clock; });   // the clock stands still; only the test moves it, the page's own timer reads it
  const open = () => p.evaluate(() => { document.querySelector('#ov').hidden = true; window.TAL.ACT['mind-sounds'].run(() => {}); });
  const tap = i => p.evaluate(i => document.querySelectorAll('#sTal .ambb')[i]?.click(), i);
  const pass = async s => { await p.evaluate(ms => { window.__clock += ms; }, s * 1000); await sleep(600); };
  const st = () => p.evaluate(() => ({ text: (window.__sounds.text.match(/\d:\d\d/) || [''])[0], fin: window.__sounds.fin, on: [...document.querySelectorAll('#sTal .ambb')].map((x, i) => x.classList.contains('on') ? i : -1).filter(i => i >= 0), loops: window.__loops.size, line: [...(document.querySelector('#sTal .lsent') || {}).childNodes || []].filter(n => !(n.classList && n.classList.contains('rdb'))).map(n => n.textContent).join(''), say: window.OREN.sayNow }));
  const J = JSON.stringify;
  const snd = v => p.evaluate(v => { const O = window.OREN; for (let k = 0; k < 3 && O.save.snd !== v; k++) document.querySelector('#btnMusic').click(); }, v);   // the real speaker button

  // 1: only seconds of sound count
  await snd(1); await open(); await tap(0); await pass(20);
  let s = await st(); ok('#6132 the minute counts while a sound plays', s.text === '0:40' && J(s.on) === '[0]' && s.loops === 1, J(s));
  await tap(0); await pass(100); await sleep(1200);
  s = await st(); ok('#6132 a stopped sound freezes the time left, past a minute too', s.text === '0:40' && !s.fin && !s.on.length && !s.loops, J(s));
  await tap(1); await sleep(600);
  s = await st(); ok('#6132 the next sound goes on from the same value', s.text === '0:40' && !s.fin && J(s.on) === '[1]', J(s));
  await pass(38); s = await st(); ok('#6132 not done before 60 s of sound', !s.fin && s.text === '0:02', J(s));
  await pass(3); await sleep(1200); s = await st(); ok('#6132 done after 60 s of sound', s.fin && s.text === '0:00' && !s.loops, J(s));

  // 2: silent
  await snd(0); await open(); await tap(0); await pass(120);
  s = await st(); ok('#6132 silent: a tap starts no loop, marks nothing, counts nothing', !s.loops && !s.on.length && s.text === '1:00' && !s.fin, J(s));
  ok('#6132 silent: the screen line says sounds are off, and it is spoken', s.line === OFF && s.say.includes(OFF), J(s));
  ok('#6132 silent: the line keeps its read-aloud button', await p.evaluate(() => !!document.querySelector('#sTal .lsent .rdb')));
  await snd(1); await sleep(600);
  s = await st(); ok('#6132 sound on again: the usual line returns, nothing starts by itself', s.line.startsWith(USUAL) && s.say.includes(USUAL) && !s.say.includes(OFF) && !s.loops && !s.on.length, J(s));
  await tap(2); await sleep(300);
  s = await st(); ok('#6132 effects on: the loop starts', s.loops === 1 && J(s.on) === '[2]', J(s));

  // 6420: sound off leaves one speaker in the top bar (the one that turns it on); sound on: both, as before
  const bar = () => p.evaluate(() => ['#btnSay', '#btnMusic'].map(s => { const e = document.querySelector(s), c = getComputedStyle(e); return c.display !== 'none' && c.visibility !== 'hidden' && !!e.offsetWidth; }));
  await snd(0); await open();
  ok('#6420 silent: only the sound button shows in the top bar', J(await bar()) === '[false,true]', J(await bar()));
  await snd(1);
  ok('#6420 effects on: read-aloud and the sound button both show', J(await bar()) === '[true,true]', J(await bar()));
  await snd(2);
  ok('#6420 music on: both show too', J(await bar()) === '[true,true]', J(await bar()));
  await snd(1);

  // 3: muting, a time-up lock, a parent pause
  const stops = async (name, block, unblock) => {
    await snd(1); await open(); await tap(3); await pass(10);
    await p.evaluate(block); await sleep(1100); const soon = await st(); await sleep(900);
    const a = await st(); await pass(100); const c = await st();
    ok('#6132 ' + name + ' stops the loop and unmarks the button', !a.loops && !soon.on.length && !a.on.length, J([soon.on, a]));
    ok('#6132 ' + name + ' stops the count, the time left is kept', a.text === '0:50' && c.text === '0:50' && !c.fin, J([a.text, c.text]));
    await p.evaluate(unblock); await snd(1); await sleep(400); await tap(3); await pass(5);
    const d = await st(); ok('#6132 after ' + name + ' a tap goes on from there', d.text === '0:45' && d.loops === 1, J(d));
    await tap(3);
  };
  await stops('muting', () => { document.querySelector('#btnMusic').click(); }, () => {});
  await stops('the time-up lock', () => { const T = window.TAL, S = T.S(); S.set.lim = { daily: 5, nofin: 1 }; S.time[window.OREN.today()] = 600; T.limCheck(); },
    () => { const T = window.TAL, S = T.S(); S.time[window.OREN.today()] = 0; S.set.lim = {}; T.limCheck(); document.querySelectorAll('.tlock,.tyay').forEach(e => e.remove()); document.body.classList.remove('tlocked'); });
  await stops('the parent pause', () => window.OREN.pauseOn(true), () => window.OREN.pauseOff());

  // 5: the maze says what the screen shows
  await p.evaluate(() => { document.querySelector('#ov').hidden = true; window.TAL.ACT['think-maze'].run(() => {}); });
  const m = await p.evaluate(() => ({ line: [...document.querySelector('#sTal .lsent').childNodes].filter(n => !(n.classList && n.classList.contains('rdb'))).map(n => n.textContent).join(''), say: window.OREN.sayNow }));
  ok('#6132 the maze speaks the screen line, same words and vowel signs', !!m.line && m.say.includes(m.line), J(m));

  ok('#6132 no page errors', !errs.length, errs.join(' | '));
  await b.close();
  L.finish('calm6132', res);
})();
