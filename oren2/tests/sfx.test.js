// #5767 the produced music loops and background sounds, and the parent's pick between them and the quieter generated music, are checked here too.
// #5766 the six produced feedback sounds (right, wrong, tap, confirm, star, win), on the real website (cf/dist/_worker.js + /sw.js):
// the files (licence, size), the climbing scale, the old tone when a file fails, offline, the parent's old / new pick, and a walk of every screen.
const L = require('./lib');
process.env.TEST_REAL_CLOCK = '1';   // the walk installs its own page clock
const W = require('./walk');
const path = require('path'), fs = require('fs'), http = require('http');
const { chromium } = require('playwright');
const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i && !c ? ' — ' + i : ''));
const DIR = path.join(L.ROOT, 'cf', 'public', 'sfx');
const FILES = ['confirm', 'right', 'star', 'tap', 'win', 'wrong'].map(x => x + '.mp3');
const LOOPS = ['music-boss', 'music-day', 'music-deep'].map(x => x + '.mp3'), BACK = ['birds', 'crickets', 'drip', 'hum', 'tick', 'waves', 'wind'].map(x => 'back-' + x + '.mp3');   // #5767
const WAS = { map: .0324, valley: .0336, forest: .0325, cave: .0227, mount: .0345, sea: .0269, city: .0353, clock: .034, final: .035, boss: .0394 };   // #5767 rms of the generated music before it was made quieter
const CALLS = { ok: 'right', no: 'wrong', pop: 'tap', yes: 'confirm', star: 'star', win: 'win' };   // the game's call -> its file
(async () => {
  // ---- the files ----
  const on = fs.readdirSync(DIR).filter(f => f !== 'LICENSE.md').sort();
  ok('the six sounds, the three music loops and the seven background sounds are files', on.join() === [...FILES, ...LOOPS, ...BACK].sort().join(), on.join());
  const size = on.reduce((a, f) => a + fs.statSync(path.join(DIR, f)).size, 0);
  ok('all sound files together are under 500 KB', size > 0 && size < 500 * 1024, size + ' bytes');
  const rows = fs.readFileSync(path.join(DIR, 'LICENSE.md'), 'utf8').split('\n').filter(x => x.startsWith('|')).map(x => x.split('|').map(y => y.trim()));
  const bad = on.filter(f => !rows.some(r => r[1] === f && r[2] && r[3]));
  ok('the licence file lists the source and the licence of every sound', !bad.length, bad.join());

  // ---- the site ----
  const m = L.site(await import(require('url').pathToFileURL(path.join(L.ROOT, 'cf', 'dist', '_worker.js')).href));
  const KV = { get: async () => null, put: async () => {}, delete: async () => {}, list: async () => ({ keys: [] }) };
  const srv = http.createServer(async (q, r) => { q.resume();
    try { const x = await m.default.fetch(new Request('http://' + q.headers.host + q.url, { headers: q.headers }), { SAVES: KV }, { waitUntil() {} });
      const hd = {}; x.headers.forEach((v, k) => { hd[k] = v; }); r.writeHead(x.status, hd); r.end(Buffer.from(await x.arrayBuffer())); } catch (e) { r.writeHead(500); r.end(); } }).listen(0);
  const BASE = 'http://localhost:' + srv.address().port;
  const b = await chromium.launch({ args: ['--autoplay-policy=no-user-gesture-required'] });
  const errs = [];
  const open = async (o = {}) => {
    const ctx = await b.newContext({ ...L.VIEWPORT, serviceWorkers: o.sw ? 'allow' : 'block' });
    await ctx.addInitScript(() => { window.__noFamily = true; window.TAL_noHome = true; window.__started = []; const bufs = [], id = b => { if (!bufs.includes(b)) bufs.push(b); return bufs.indexOf(b); };
      // what really plays: every sample started and every tone, with its pitch
      const P = AudioBufferSourceNode.prototype, s = P.start; P.start = function (...a) { if (this.buffer && this.buffer !== (window.OREN && OREN.A || {}).noise) window.__started.push({ id: id(this.buffer), secs: this.buffer.duration, rate: this.playbackRate.value, loop: this.loop, ls: this.loopStart, le: this.loopEnd }); return s.apply(this, a); };
      const Q = OscillatorNode.prototype, t = Q.start; Q.start = function (...a) { window.__started.push({ osc: this.frequency.value }); return t.apply(this, a); }; });
    if (o.fail) await ctx.route('**/sfx/*', r => o.fail === 'junk' ? r.fulfill({ status: 200, contentType: 'audio/mpeg', body: 'not a sound' }) : r.fulfill({ status: 503, body: '' }));
    const p = await ctx.newPage(); p.on('pageerror', e => errs.push(e.message)); p.on('dialog', d => d.dismiss());
    if (o.clock) await p.clock.install({ time: new Date('2026-03-02T10:00:00') });
    // #2160: the slow machine on purpose: until window.__hold the game's timers do not tick, so no music starts
    else await ctx.addInitScript(() => { const si = window.setInterval.bind(window); window.__hold = 0; window.setInterval = (f, ...a) => si((...x) => { if (Date.now() >= window.__hold) f(...x); }, ...a); });
    await p.goto(BASE + '/'); await L.noCoach(p); await p.waitForFunction(() => window.__oren4.SF.done, null, { timeout: 20000 });
    await p.evaluate(() => { const O = window.OREN; O.save.story.intro = 1; O.save.snd = 1; O.save.gems = 120; TAL.S().prof = { an: 'dragon', col: '#8e6fd1', love: 'code' }; });
    return p;
  };
  const hear = (p, k, ...a) => p.evaluate(([k, a]) => { window.__started.length = 0; window.OREN.sfx[k](...a); return window.__started.slice(); }, [k, a]);
  const isFile = x => x.length === 1 && x[0].secs > 0, isTone = x => x.length > 0 && x.every(y => y.osc > 0);

  { const p = await open(); const got = {}; for (const k in CALLS) got[k] = await hear(p, k);
    ok('each of the six calls plays one sound file', Object.values(got).every(isFile) && new Set(Object.values(got).map(x => x[0].secs)).size === 6, JSON.stringify(got));
    ok('a sound outside the six keeps its tone', (await hear(p, 'carry')).every(x => x.osc));
    await p.evaluate(() => { window.__pop.streak = 0; }); const up = []; for (let i = 0; i < 9; i++) up.push((await hear(p, 'ok'))[0].rate);
    const semis = up.map(r => Math.round(12 * Math.log2(r)));
    ok('answers in a row climb a major scale, the top note stays', semis.join() === '0,2,4,5,7,9,11,12,12', semis.join());
    await hear(p, 'no'); ok('a wrong answer starts the scale again', (await hear(p, 'ok'))[0].rate === 1);
    await p.evaluate(() => { window.OREN.save.snd = 0; }); ok('sound off: nothing plays', !(await hear(p, 'win')).length);
    await p.context().close(); }

  for (const fail of ['503', 'junk']) { const p = await open({ fail }); const bad = []; for (const k in CALLS) if (!isTone(await hear(p, k))) bad.push(k);
    ok(`the file does not load (${fail}): the old tone plays`, !bad.length, bad.join()); await p.context().close(); }

  // ---- offline ----
  { const p = await open({ sw: true });
    const ctl = await p.evaluate(async () => { await navigator.serviceWorker.register('/sw.js'); await navigator.serviceWorker.ready; for (let i = 0; i < 50 && !navigator.serviceWorker.controller; i++) await new Promise(r => setTimeout(r, 100)); return !!navigator.serviceWorker.controller; });
    await p.context().setOffline(true); await p.reload(); await L.noCoach(p); await p.waitForFunction(() => window.__oren4.SF.done, null, { timeout: 20000 }); await p.evaluate(() => { window.OREN.save.snd = 1; });
    const bad = []; for (const k in CALLS) if (!isFile(await hear(p, k))) bad.push(k);
    ok('offline after a reload: the six sound files still play', ctl && !bad.length, bad.join()); await p.context().close(); }

  // ---- the parent's pick ----
  { const p = await open(); await p.evaluate(() => { window.OREN.save.snd = 0; TAL.parentPanel('parts'); });
    const row = p.locator('.popt.sfxab'), B = row.locator('button');
    ok('the parent panel has the old / new pick, new is chosen', await B.count() === 2 && /on/.test(await B.nth(1).getAttribute('class')) && !/on/.test(await B.nth(0).getAttribute('class')), await row.innerText());
    const press = async i => { await p.evaluate(() => { window.__started.length = 0; }); await B.nth(i).click(); await p.waitForTimeout(6500); return p.evaluate(() => window.__started.slice()); };
    const old = await press(0);
    ok('old: the old tones are heard (also when the kid turned the sound off) and saved as a setting', isTone(old) && old.length > 15 && await p.evaluate(() => JSON.parse(localStorage.getItem('oren4-v1')).set.sfx) === 'old', JSON.stringify(old.length));
    ok('old is marked as chosen', /on/.test(await B.nth(0).getAttribute('class')));
    await p.evaluate(() => { window.OREN.save.snd = 1; }); const g = []; for (const k in CALLS) g.push(isTone(await hear(p, k)));
    ok('after picking old the game plays the old tones', g.every(Boolean), g.join());
    const nw = await press(1);
    ok('new: the six files are heard, and the game plays them again', nw.filter(x => x.secs).length === 6 && nw.length === 6 && isFile(await hear(p, 'win')), JSON.stringify(nw));
    await p.context().close(); }
  { const p = await open({ fail: '503' }); await p.evaluate(() => TAL.parentPanel('parts')); ok('no files: no pick to offer', await p.locator('.sfxab, .bgmab').count() === 0); await p.context().close(); }

  // ---- #5767 music and background ----
  const heard = (p, ms) => p.evaluate(async ms => { window.__started.length = 0; await new Promise(r => setTimeout(r, ms)); return window.__started.slice(); }, ms);
  // #2160 wait for what is asserted, not a fixed time: all that started since the last clear, once `there` holds and at least ms passed (gives up after 15 s)
  const until = async (p, there, ms) => { const t0 = Date.now(); for (;;) { const x = await p.evaluate(() => window.__started.slice()), t = Date.now() - t0; if (t >= 15000 || t >= ms && there(x)) return x; await p.waitForTimeout(100); } };
  const clear = p => p.evaluate(() => { window.__started.length = 0; });
  const world = (p, w) => p.evaluate(w => window.OREN.setScreen('sWorld', w, () => {}), w);
  // (the background: its own switch; Chromium does not update the gain value of a bus on which nothing plays)
  const level = p => p.evaluate(() => ({ mus: window.OREN.A.musicBus.gain.value, amb: window.__oren4.amb.on }));
  const button = (p, want) => p.evaluate(want => { for (let i = 0; i < 3 && window.OREN.save.snd !== want; i++) document.querySelector('#btnMusic').click(); window.__started.length = 0; }, want);   // #2160: cleared in the same task as the press (its own pop is not the music)
  const loops = x => x.filter(y => y.loop), oscs = x => x.filter(y => y.osc);
  // the sound button's three states and the lowering under speech, the same for both picks
  const slow = p => p.evaluate(() => { window.__hold = Date.now() + 2500; });   // #2160 the sound starts later than a fixed listen
  const states = async (p, what, isMusic) => {
    await world(p, 'forest'); await button(p, 0); await slow(p); await button(p, 2); const on = await until(p, isMusic, 1500), a = await level(p);
    await p.evaluate(() => window.OREN.duck(true)); await p.waitForTimeout(1500); const low = await level(p); await p.evaluate(() => window.OREN.duck(false)); await p.waitForTimeout(1500); const back = await level(p);
    ok(what + ': music under speech goes down to about a third, the background is silent, both come back', a.mus > .1 && Math.abs(low.mus / back.mus - .35) < .03 && !low.amb && back.amb, JSON.stringify([a, low, back]));
    await button(p, 1); await p.waitForTimeout(1500); const fx = await level(p), left = await p.evaluate(() => !!window.__oren4.mus.src || !!window.__oren4.mus.timer);
    await button(p, 0); await p.waitForTimeout(900); const off = await level(p), none = await heard(p, 1500);
    ok(what + ': the sound button is music and sounds, sounds only (with the background), quiet', isMusic(on) && fx.mus < .01 && !left && fx.amb && off.mus < .01 && !off.amb && !none.length, JSON.stringify([on.length, fx, left, off, none.length])); };

  await Promise.all([   // independent pages, side by side
  async () => { const p = await open();
    await states(p, 'produced', x => loops(x).length === 1);
    await button(p, 1); const kinds = {}; for (const w of ['valley', 'cave', 'mount', 'sea', 'city', 'clock', 'meadow']) { await p.evaluate(() => { window.__started.length = 0; }); await world(p, w); await p.waitForTimeout(1200); kinds[w] = await p.evaluate(() => window.__started.slice()); }
    ok('the background of every world is a sound file, seven different ones', Object.values(kinds).every(x => x.some(y => y.secs) && !oscs(x).length) && new Set(Object.values(kinds).map(x => x[0] && x[0].id)).size === 7, JSON.stringify(kinds));
    await button(p, 0); await world(p, 'meadow'); await button(p, 2); const seen = [loops(await heard(p, 900))[0] || await p.evaluate(() => window.__oren4.mus.src.what)];
    for (const w of ['sea', 'valley']) { await world(p, w); await p.waitForTimeout(1000); }
    const used = await p.evaluate(() => window.__started.filter(x => x.loop).map(x => [x.secs.toFixed(2), x.rate.toFixed(2)].join('@')));
    ok('another world plays another loop or key, and only one loop is on', new Set(used).size === used.length && used.length >= 2 && !!seen.length, used.join());
    const seam = await p.evaluate(async files => { const out = {}; for (const f of files) { const b = await new OfflineAudioContext(1, 1, 44100).decodeAudioData(await (await fetch('/sfx/' + f)).arrayBuffer()), d = b.getChannelData(0), S = window.__oren4.LOOP[f.replace('.mp3', '')];
        const i = Math.round(S.from * 44100), j = Math.round((S.from + S.secs) * 44100), n = 4000; let ab = 0, aa = 0, bb = 0; for (let k = 0; k < n; k++) { const x = d[i + k], y = d[j + k]; ab += x * y; aa += x * x; bb += y * y; } out[f] = +(ab / Math.sqrt(aa * bb)).toFixed(3); } return out; }, LOOPS);
    ok('a loop has no seam: the sound after its end is the sound at its start', Object.values(seam).every(x => x > .95), JSON.stringify(seam));
    await p.context().close(); },

  // #6146 whatever sets the music level respects a speaking line (duck) and an overlay (musicLow): a theme change, the sound button, a direct musicStart
  ...['theme', 'button', 'start'].map(how => async () => { const p = await open(); await world(p, 'forest'); await button(p, 0); await button(p, 2);
    // Wait for the full gain (.26) within a tighter margin than the 3% assertions below.
    const full = await (await p.waitForFunction(() => {
      const gain = window.OREN.A.musicBus.gain.value;
      return Math.abs(gain - .26) < .001 && gain;
    }, null, { timeout: 15000 })).jsonValue();
    // the highest music level from the change until it has settled, and the level then (a part of the full level)
    const settle = () => p.evaluate(async full => { const g = window.OREN.A.musicBus.gain; let top = 0; for (let i = 0; i < 50; i++) { await new Promise(r => setTimeout(r, 50)); top = Math.max(top, g.value); } return { top: top / full, end: g.value / full }; }, full);
    let n = 0;
    const change = async hold => { if (how !== 'theme') { await button(p, 1); await p.waitForTimeout(1200); }   // the music is off before it starts again
      if (hold) { await p.evaluate(h => window.OREN[h](true), hold); if (how === 'theme') await p.waitForTimeout(1500); }
      if (how === 'theme') await p.evaluate(t => window.__oren4.setTheme(t), ['sea', 'valley', 'cave'][n++]);
      else if (how === 'button') await button(p, 2); else await p.evaluate(() => { window.OREN.save.snd = 2; window.OREN.musicStart(); });
      return settle(); };
    const is = (x, v) => Math.abs(x - v) < .03, name = { theme: 'a theme change', button: 'the sound button', start: 'a music start' }[how];
    for (const [hold, what] of [['duck', 'a line speaks'], ['musicLow', 'an overlay holds the music low']]) { const low = await change(hold); await p.evaluate(h => window.OREN[h](false), hold); const back = await settle();
      ok(`${name} while ${what}: the music stays low`, full > .1 && is(low.end, .35) && low.top < .4, JSON.stringify([full, low]));
      ok(`${name} while ${what}: full again after it`, is(back.end, 1), JSON.stringify([full, back])); }
    const plain = await change(''); ok(`${name} with nothing speaking: the music reaches full level`, is(plain.end, 1), JSON.stringify([full, plain]));
    await p.context().close(); }),

  ...['pick', '503', 'junk'].map(how => async () => { const p = await open(how === 'pick' ? {} : { fail: how }); if (how === 'pick') await p.evaluate(() => { TAL.S().set.bgm = 'quiet'; });
    const name = how === 'pick' ? 'quieter generated' : `the files do not load (${how}), generated`; await states(p, name, x => !loops(x).length && oscs(x).length > 3);
    if (how === 'pick') { const l = await p.evaluate(async () => { const v = []; for (const t of Object.keys(window.__oren4.THEMES)) v.push([t, (await window.__oren4.renderAudio('music', t, 8)).rms]); return v; });
      // the loudness of every theme before #5767, measured with the same call
      ok('the generated music is clearly quieter than it was (at most 60%)', l.every(([t, x]) => x > 0 && x <= .6 * WAS[t]), JSON.stringify(l)); }
    await p.context().close(); }),

  // the parent's pick reaches an open game through the family merge, while the music plays; the loops were never loaded there
  ...[false, true].map(broken => async () => { const p = await open(); await p.evaluate(() => { TAL.S().set.bgm = 'quiet'; window.OREN.persist(); }); await world(p, 'forest'); await button(p, 2);
    const arrive = v => p.evaluate(v => { window.__started.length = 0; const s = JSON.parse(JSON.stringify(window.OREN.save)); s.set.bgm = v; s.setT = Math.max(Date.now(), s.setT || 0) + 1000; window.OREN.mergeIn(s); return window.OREN.save.set.bgm; }, v);
    let asked = 0; p.on('request', r => { if (/\/sfx\/music-/.test(r.url())) asked++; }); if (broken) await p.context().route('**/sfx/*', r => r.fulfill({ status: 503, body: '' }));
    const was = await heard(p, 1500), took = await arrive('loop'); await p.waitForTimeout(broken ? 1500 : 0);
    if (broken) { const x = await heard(p, 2000); ok('produced arrives while the game is open but the loops do not load: the generated music goes on, each loop is asked for once', took === 'loop' && !loops(x).length && oscs(x).length > 3 && asked === 3, JSON.stringify([took, x.length, asked])); }
    else { const x = await heard(p, 3000), y = await heard(p, 1500); ok('produced arrives while the game is open: the loop starts by itself and the generated music stops', !loops(was).length && oscs(was).length > 3 && took === 'loop' && loops(x).length === 1 && !oscs(y).length && !loops(y).length && await p.evaluate(() => !!window.__oren4.mus.src), JSON.stringify([was.length, took, x.length, y.length, asked]));
      await arrive('quiet'); await p.waitForTimeout(500); await slow(p); await clear(p); const z = await until(p, z => oscs(z).length > 3, 1500); await slow(p); await arrive('loop'); const w = await until(p, w => loops(w).length > 0, 1500); ok('and back to quiet and to produced again, one music at a time', !loops(z).length && oscs(z).length > 3 && loops(w).length === 1 && asked === 3, JSON.stringify([z.length, w.length, asked])); }
    await p.context().close(); }),

  async () => { const p = await open({ sw: true });
    await p.evaluate(async () => { await navigator.serviceWorker.register('/sw.js'); await navigator.serviceWorker.ready; for (let i = 0; i < 50 && !navigator.serviceWorker.controller; i++) await new Promise(r => setTimeout(r, 100)); });
    await p.context().setOffline(true); await p.reload(); await L.noCoach(p); await p.waitForFunction(() => window.__oren4.SF.done, null, { timeout: 20000 });
    const got = await p.evaluate(async fs => { const bad = []; for (const f of fs) { try { const r = await fetch('/sfx/' + f); if (!r.ok) bad.push(f); } catch (e) { bad.push(f); } } return bad; }, on);
    await p.evaluate(() => { window.OREN.save.snd = 0; }); await world(p, 'sea'); await button(p, 2); const x = await heard(p, 2500);
    ok('offline after a reload: every sound file is there, the loop and the background play', !got.length && loops(x).length === 1 && x.some(y => y.secs && !y.loop) && !oscs(x).length, got.join() + JSON.stringify(x)); await p.context().close(); },

  // #6138 the parent's preview of the produced music waits for a slow loop: no generated music meanwhile, 8 s from the first sound; a failed load = the generated music; leaving ends it
  ...['slow', 'failed', 'left'].map(how => async () => { const p = await open(); await p.evaluate(() => { window.OREN.save.snd = 0; TAL.parentPanel('parts'); });
    await p.context().route('**/sfx/music-*', async r => { await new Promise(s => setTimeout(s, how === 'left' ? 4000 : 7000)); try { how === 'failed' ? await r.fulfill({ status: 503, body: '' }) : await r.continue(); } catch (e) {} });
    const now = () => p.evaluate(() => ({ demo: window.__oren4.mus.demo, loop: !!window.__oren4.mus.src, tones: window.__started.filter(x => x.osc).length }));
    await p.evaluate(() => { window.__started.length = 0; }); await p.locator('.popt.bgmab button').nth(1).click();
    if (how === 'left') { await p.waitForTimeout(1000); await p.evaluate(() => window.OREN.showMap()); await p.waitForTimeout(5000); const a = await now();
      ok('preview: leaving the panel while the loop is loading ends it', !a.demo && !a.loop && !a.tones, JSON.stringify(a)); }
    else { await p.waitForTimeout(6300); const wait = await now();
      ok(`preview, ${how} loop: no generated music while it loads`, wait.demo && !wait.loop && !wait.tones, JSON.stringify(wait));
      await p.waitForTimeout(6500); const mid = await now();   // about 6 s after the load ended
      ok(`preview, ${how} loop: then ${how === 'slow' ? 'the produced loop' : 'the generated music'} plays, the 8 s counted from there`, mid.demo && (how === 'slow' ? mid.loop && !mid.tones : !mid.loop && mid.tones > 5), JSON.stringify(mid));
      await p.waitForTimeout(3500); const end = await now(); ok(`preview, ${how} loop: it ends after 8 s`, !end.demo && !end.loop, JSON.stringify(end)); }
    await p.context().close(); }),

  // #6559 the loop's request never ends: the preview waits about 30 s, then plays the generated music for its 8 s (the page's clock jumps, no real wait)
  async () => { const p = await open({ clock: true }); await p.evaluate(() => { window.OREN.save.snd = 0; TAL.parentPanel('parts'); });
    await p.context().route('**/sfx/music-*', () => {});
    const now = () => p.evaluate(() => ({ demo: window.__oren4.mus.demo, tones: window.__started.filter(x => x.osc).length }));
    await p.evaluate(() => { window.__started.length = 0; }); await p.locator('.popt.bgmab button').nth(1).click(); await p.waitForTimeout(300);
    await p.clock.fastForward(25000); await p.waitForTimeout(500); const wait = await now();
    await p.clock.fastForward(8000); await p.waitForTimeout(1500); const play = await now();
    await p.clock.fastForward(8000); await p.waitForTimeout(300); const end = await now();
    ok('preview, a loop that never arrives: silent for 25 s, then the generated music, then it ends', wait.demo && !wait.tones && play.demo && play.tones > 5 && !end.demo, JSON.stringify([wait, play, end])); await p.context().close(); },

  async () => { const p = await open(); await p.evaluate(() => { window.OREN.save.snd = 0; TAL.parentPanel('parts'); });
    const row =p.locator('.popt.bgmab'), B = row.locator('button');
    ok('the parent panel has the quiet / produced music pick, produced is chosen', await B.count() === 2 && /on/.test(await B.nth(1).getAttribute('class')) && !/on/.test(await B.nth(0).getAttribute('class')), '');
    const press = async i => { await p.evaluate(() => { window.__started.length = 0; }); await B.nth(i).click(); await p.waitForTimeout(2500); return p.evaluate(() => window.__started.slice()); };
    const q = await press(0); ok('quiet: the generated music is heard with the sound off, and saved as a setting', !loops(q).length && oscs(q).length > 5 && await p.evaluate(() => JSON.parse(localStorage.getItem('oren4-v1')).set.bgm) === 'quiet' && /on/.test(await B.nth(0).getAttribute('class')), JSON.stringify(q.length));
    const n = await press(1); ok('produced: the loop and a background sound are heard', loops(n).length === 1 && n.some(y => y.secs && !y.loop), JSON.stringify(n));
    await p.waitForTimeout(7000); const end = await p.evaluate(() => [!!window.__oren4.mus.src, window.__oren4.amb.on, window.OREN.save.snd]);
    ok('the sample ends by itself and the kid\'s sound button is as it was', end.join() === 'false,false,0', end.join());
    await press(1); await p.evaluate(() => window.OREN.showMap()); await p.waitForTimeout(1300); const lv = await level(p);
    ok('leaving the panel ends the sample', !(await p.evaluate(() => !!window.__oren4.mus.src)) && lv.mus < .01 && !lv.amb, JSON.stringify(lv)); await p.context().close(); }].map(f => f()));

  ok('no page errors', !errs.length, errs.slice(0, 3).join(' | '));

  // ---- every screen ---- (four pages side by side, each walks every fourth screen)
  const walker = async () => { const p = await open({ clock: true }), mine = []; p.on('pageerror', e => mine.push(e.message)); await p.clock.pauseAt(new Date('2026-03-02T11:00:00'));
    const go = async s => { await p.evaluate(() => { window.OREN.hush(); document.querySelector('#ov').hidden = true; document.querySelector('#dlg').hidden = true; window.OREN.save.snd = 1; const F = window.__oren4.SF; F.err = 0; F.why = ''; }); mine.length = 0;
      await W.openGameScreen(p, s); await p.clock.runFor(300); };
    const rule = async () => {
      // the screen's own calls: tap what it shows; then each of the six sounds
      const r = await p.evaluate(calls => { const S = window.OREN.sfx, F = window.__oren4.SF, scr = [...document.querySelectorAll('section.screen')].find(x => !x.hidden);
        [...(scr ? scr.querySelectorAll('button:not([disabled])') : [])].filter(e => e.offsetParent).slice(0, 6).forEach(e => { if (e.isConnected) e.click(); });
        const no = []; for (const k of calls) { const n = F.file; try { S[k](1); } catch (e) { no.push(k + ' threw'); continue; } if (F.file !== n + 1) no.push(k); }
        return { no, err: F.err, why: F.why }; }, Object.keys(CALLS));
      await p.clock.runFor(200);
      return r.no.length ? 'no sound: ' + r.no.join() : r.err ? 'a sound call failed: ' + r.why : mine.length ? 'page error: ' + mine[0] : true; };
    return { p, go, rule }; };
  { const four = await Promise.all([0, 1, 2, 3].map(walker)), { p, go, rule } = four[0], screens = await W.gameScreens(p);
    // the walk itself: a call that breaks on one screen is named
    await p.evaluate(() => { const R = window.__oren4.RAW; window.__h0 = R.hit; R.hit = () => { throw new Error('broken'); }; window.TAL.ACT.zz = { run: () => { window.OREN.sfx.hit(); } }; });
    const self = await W.walkScreens(['home', 'act:zz'], go, rule);
    ok('self-check: the walk names the screen where a sound call breaks', self.broken.length === 1 && /^act:zz: .*hit/.test(self.broken[0]), self.broken.join(' | '));
    await p.evaluate(() => { window.__oren4.RAW.hit = window.__h0; delete window.TAL.ACT.zz; });
    const parts = await Promise.all(four.map((f, k) => W.walkScreens(screens.filter((_, i) => i % 4 === k), f.go, f.rule)));
    res.push(W.walkLine('every screen: its own sound calls and the six feedback sounds play', { total: screens.length, broken: parts.flatMap(x => x.broken) })); }
  await b.close(); srv.close();
  L.finish('sfx', res);
})().catch(e => { res.forEach(x => console.log(x)); console.log('FAIL crashed — ' + e.stack); process.exit(1); });
