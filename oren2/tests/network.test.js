// clock-ok: (#2661) dates here are relative to the same real clock the page uses (yesterday, tomorrow, now), so no calendar day is assumed
// #434 bad network: the real website (cf/dist/_worker.js + /sw.js) on a slow network and with no network.
// Slow (throttled browser context): the game opens, the Google voice plays, the save reaches the server.
// Offline (context.setOffline): the page opens from the service worker's copy, recorded voice plays from the device for lines heard before,
// and a save made offline waits and is sent when the network returns (both mid-session and after an offline reload).
// The service worker registers only on https; this localhost server is http, so the test registers /sw.js itself (localhost is a secure context).
const L = require('./lib');
const path = require('path'), fs = require('fs'), http = require('http');
const { chromium } = require('playwright');
const sleep = ms => new Promise(r => setTimeout(r, ms));
const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
const MP3 = fs.readFileSync(path.join(__dirname, 'fixtures', 'tone.mp3'));
const FIX = 'a0a0a0a0a0a0a0a0a0a0a0a0a0a0a0a0';
const until = async (f, ms) => { const t = Date.now(); while (Date.now() - t < ms) { if (await f()) return true; await sleep(100); } return !!(await f()); };
(async () => {
  const m = L.site(await import(require('url').pathToFileURL(path.join(L.ROOT, 'cf', 'dist', '_worker.js')).href));
  const kv = new Map(); 
  const KV = { get: async k => kv.has(k) ? kv.get(k) : null, put: async (k, v) => { kv.set(k, v); }, delete: async k => { kv.delete(k); }, list: async o => ({ keys: [...kv.keys()].filter(k => k.startsWith(o.prefix || '')).map(name => ({ name })) }) };
  const env = { SAVES: KV, GOOGLE_TTS_KEY: 'test' };   // the real /api/tts/status route needs a key set
  let voices = null;   // the clip list the server answers with (#6559)
  const clipRequests = [];
  const clipFailures = new Map();
  let tts = 0;  // audio requests that reached the server
  const srv = http.createServer((q, r) => { const b = []; q.on('data', c => b.push(c)); q.on('end', async () => {
    const u = new URL(q.url, 'http://x');
    if (u.pathname === '/api/tts/list' && voices === 'fail') { r.writeHead(500); return r.end('boom'); }   // the list cannot be loaded (#6576)
    if (u.pathname === '/api/tts/list' && voices) { r.writeHead(200, { 'content-type': 'application/json' }); return r.end(JSON.stringify(voices)); }
    if (u.pathname === '/api/tts' && q.headers['x-cache-only'] === '1') {
      const clip = u.searchParams.get('t');
      clipRequests.push(clip);
      if (clipFailures.get(clip) === 'disconnect') return q.socket.destroy();
      if (clipFailures.get(clip) === 404) { r.writeHead(404); return r.end(); }
    }
    if (u.pathname === '/api/tts' && u.searchParams.get('t')) { tts++; r.writeHead(200, { 'content-type': 'audio/mpeg', 'content-length': MP3.length }); return r.end(MP3); }   // stands in for Google
    try { const body = b.length && q.method !== 'GET' && q.method !== 'HEAD' ? Buffer.concat(b) : undefined;
      const x = await m.default.fetch(new Request('http://' + q.headers.host + q.url, { method: q.method, headers: q.headers, body }), env, { waitUntil() {} });
      const hd = {}; x.headers.forEach((v, k) => { if (k !== 'content-encoding') hd[k] = v; }); r.writeHead(x.status, hd); r.end(Buffer.from(await x.arrayBuffer()));
    } catch (e) { r.writeHead(500); r.end(String(e)); } }); }).listen(0);
  const BASE = 'http://localhost:' + srv.address().port;
  const saved = () => { for (const [k, v] of kv) if (k.includes(FIX)) try { return JSON.parse(v); } catch (e) {} return null; };
  const b = await chromium.launch({ args: ['--autoplay-policy=no-user-gesture-required'] });
  const errs = [];
  // the test clock (tests/mute.js) starts at 10:00 on every page load; a reload must not go back in time (newer saves would look older), so the clock here runs on from the test start
  const D0 = new Date(), START = new Date(D0.getFullYear(), D0.getMonth(), D0.getDate(), +(process.env.TEST_HOUR || 10)).getTime(), T0 = Date.now();
  const init = ([start, t0]) => { window.__famGap = 0; window.__famRetry = 300; window.TAL_noHome = true;
    const D = Date, real = () => performance.timeOrigin + performance.now(), now = () => Math.round(start + real() - t0);
    const F = function (...a) { return a.length ? new D(...a) : new D(now()); }; F.prototype = D.prototype; F.UTC = D.UTC; F.parse = D.parse; F.now = now; window.Date = F; };
  const ready = p => p.waitForFunction(() => window.OREN && window.OREN.save && window.TAL && window.TAL.S, null, { timeout: 30000 }).then(() => true, () => false);
  const google = p => p.evaluate(() => { const n = window.__vs.n; return Object.values(n).reduce((a, d) => a + (d.google | 0), 0); });
  const browserVoice = p => p.evaluate(() => { const n = window.__vs.n; return Object.values(n).reduce((a, d) => a + (d.browser | 0), 0); });
  const speak = (p, t) => p.evaluate(t => { window.__fast = false; window.OREN.say(t); }, t);
  const LINE = 'שָׁלוֹם נוֹעַם, נְשַׂחֵק?';

  // ---------- slow network ----------
  { const ctx = await b.newContext(L.VIEWPORT); await ctx.addInitScript(init, [START, T0]); const p = await ctx.newPage(); p.on('pageerror', e => errs.push('slow ' + e.message));
    const cdp = await ctx.newCDPSession(p); await cdp.send('Network.enable');
    await cdp.send('Network.emulateNetworkConditions', { offline: false, latency: 400, downloadThroughput: 1.6e6 / 8, uploadThroughput: 750e3 / 8 });   // "fast 3G": 1.6 Mbit/s, 400 ms
    const t0 = Date.now(); await p.goto(BASE + '/', { timeout: 60000 }); const up = await ready(p) && await p.waitForFunction(() => window.OREN.family, null, { timeout: 30000 }).then(() => true, () => false); const secs = (Date.now() - t0) / 1000;
    ok('slow: the game opens', up && await p.evaluate(() => [...document.querySelectorAll('section.screen')].some(x => !x.hidden && x.offsetHeight > 0)), secs.toFixed(1) + ' s');
    await L.noCoach(p);
    await p.evaluate(() => window.__gv.wait); const g0 = await google(p);
    await speak(p, LINE); const played = await until(async () => await google(p) > g0, 10000);
    ok('slow: the recorded voice plays (not the browser voice)', played && await browserVoice(p) === 0, JSON.stringify(await p.evaluate(() => window.__vs.n)));
    await p.evaluate(() => { const O = window.OREN; O.save.gems = 41; O.persist(); });
    ok('slow: a save reaches the server', await until(() => (saved() || {}).gems === 41, 15000), JSON.stringify({ g: (saved() || {}).gems }));
    await ctx.close(); }

  // ---------- no network ----------
  { const ctx = await b.newContext(L.VIEWPORT); await ctx.addInitScript(init, [START, T0]); const p = await ctx.newPage(); p.on('pageerror', e => errs.push('offline ' + e.message));
    await p.goto(BASE + '/'); await ready(p); await p.waitForFunction(() => window.OREN.family, null, { timeout: 20000 }); await L.noCoach(p);
    const ctl = await p.evaluate(async () => { await navigator.serviceWorker.register('/sw.js'); await navigator.serviceWorker.ready;
      for (let i = 0; i < 50 && !navigator.serviceWorker.controller; i++) await new Promise(r => setTimeout(r, 100)); return !!navigator.serviceWorker.controller; });
    ok('offline: the service worker controls the page', ctl);
    await p.evaluate(() => window.__gv.wait);
    await speak(p, LINE); await until(async () => await google(p) > 0, 8000);
    const heard = await p.evaluate(async () => { await new Promise(r => setTimeout(r, 300)); return (await (await caches.open('oren-audio-v2')).keys()).length; });
    ok('online: a heard line is kept on the device', heard >= 1, String(heard));
    // mid-session: the network drops, the kid keeps playing, the save waits and goes out when the network is back
    await ctx.setOffline(true); await sleep(200);
    const g0 = await google(p), t0 = tts;
    await speak(p, LINE); const playedOff = await until(async () => await google(p) > g0, 8000);
    ok('offline: a line heard before plays in the recorded voice from the device', playedOff && tts === t0 && await browserVoice(p) === 0, JSON.stringify({ played: playedOff, tts: tts - t0, n: await p.evaluate(() => window.__vs.n) }));
    await p.evaluate(() => { const O = window.OREN; O.save.gems = 52; O.persist(); }); await sleep(2500);
    ok('offline: the save waits (nothing reaches the server)', (saved() || {}).gems !== 52 && await p.evaluate(() => JSON.parse(localStorage.getItem('oren4-v1')).gems) === 52);
    await ctx.setOffline(false);
    ok('back online: the waiting save is sent', await until(() => (saved() || {}).gems === 52, 15000), JSON.stringify({ g: (saved() || {}).gems }));
    // offline from the start: the page opens from the device's copy, the save made offline is sent after reconnect
    await ctx.setOffline(true);
    const t1 = tts; await p.reload({ timeout: 30000 }).catch(e => errs.push('reload ' + e.message)); const up = await ready(p);
    ok('offline: the game opens with no network', up && await p.evaluate(() => !navigator.onLine && [...document.querySelectorAll('section.screen')].some(x => !x.hidden && x.offsetHeight > 0)));
    await L.noCoach(p); await p.evaluate(() => window.__gv.wait);
    const g1 = await google(p); await speak(p, LINE); const played2 = await until(async () => await google(p) > g1, 8000);
    ok('offline after reload: the recorded voice still plays from the device', played2 && tts === t1 && await browserVoice(p) === 0, JSON.stringify({ played: played2, gv: await p.evaluate(() => window.__gv.ok), n: await p.evaluate(() => window.__vs.n) }));
    await p.evaluate(() => { const O = window.OREN; O.save.gems = 63; O.save.s['add-0-1'] = 2; O.persist(); }); await sleep(2500);
    ok('offline after reload: the save waits on the device', (saved() || {}).gems !== 63 && await p.evaluate(() => JSON.parse(localStorage.getItem('oren4-v1')).gems) === 63);
    await ctx.setOffline(false);
    ok('back online after an offline start: the save is sent', await until(() => { const s = saved() || {}; return s.gems === 63 && (s.s || {})['add-0-1'] === 2; }, 15000), JSON.stringify({ g: (saved() || {}).gems }));
    await ctx.close(); }
  // ---------- #6559 the parent's "download all voices" button, through the real service worker ----------
  { const ctx = await b.newContext(L.VIEWPORT); await ctx.addInitScript(init, [START, T0]); const p = await ctx.newPage(); p.on('pageerror', e => errs.push('voices ' + e.message));
    await p.goto(BASE + '/'); await ready(p); await L.noCoach(p); await p.evaluate(() => window.__gv.wait);
    await p.evaluate(async () => { await navigator.serviceWorker.register('/sw.js'); await navigator.serviceWorker.ready;
      for (let i = 0; i < 50 && !navigator.serviceWorker.controller; i++) await new Promise(r => setTimeout(r, 100)); });
    let shown = [];   // #6576 every text the button showed during the last press, not only the last one
    const tap = async done => { await p.evaluate(() => { const s = document.querySelector('#dlAll span'); window.__shown = [];
        // Each textContent assignment replaces the text node. Read each record so a brief ✓ cannot be hidden by a later assignment.
        window.__voiceObserver = new MutationObserver(records => {
          for (const record of records) window.__shown.push([...record.addedNodes].map(n => n.textContent).join(''));
        });
        window.__voiceObserver.observe(s, { childList: true }); document.querySelector('#dlAll').click(); });
      await until(() => p.evaluate(src => new RegExp(src).test(document.querySelector('#dlAll').textContent), done.source), 15000); await sleep(500);
      shown = await p.evaluate(() => { window.__voiceObserver.disconnect(); return window.__shown; }); return p.evaluate(() => document.querySelector('#dlAll span').textContent); };
    const press = async (done = /שמורים/) => { await p.evaluate(() => { window.TAL.parentPanel('voice'); [...document.querySelectorAll('#sPar button')].find(x => /הורדת כל הקולות/.test(x.textContent)).id = 'dlAll'; }); return tap(done); };
    const clip = i => '/api/tts?t=c' + i + '&k=1', upTo = n => Array.from({ length: n }, (_, i) => clip(i));
    // The worker has six fetch slots. Requests seven and eight start after at least one clip has been saved.
    voices = upTo(8);
    clipFailures.set('c6', 'disconnect');
    clipFailures.set('c7', 404);
    const failed = await press();
    ok('#6601 voices: a dropped connection and a 404 both count as failed, without a ✓', failed === '6 קולות שמורים במכשיר, 2 לא ירדו' && !shown.some(t => t.includes('✓')), JSON.stringify(shown));
    ok('#6601 voices: the same button can be tapped again', await p.evaluate(() => !document.querySelector('#dlAll').disabled));
    clipFailures.clear();
    const beforeRetry = clipRequests.length;
    const recovered = await tap(/✓/);
    ok('#6601 voices: retry fetches only the two missing clips and finishes with ✓', recovered === '✓ 8 קולות שמורים במכשיר' && clipRequests.slice(beforeRetry).sort().join(',') === 'c6,c7', JSON.stringify(shown));
    voices = upTo(5); const all = await press(); ok('#6559 voices: all saved: the text as before', /^✓ \d+ קולות שמורים במכשיר$/.test(all), all);
    voices = upTo(1510); await p.evaluate(async us => { const c = await caches.open('oren-audio-v2'); for (const k of await c.keys()) await c.delete(k); await Promise.all(us.map(u => c.put(u, new Response('x')))); }, upTo(1495));
    const some = await press(); ok('#6559 voices: the list is longer than the device limit: the panel says how many did not fit, with no ✓', some === '1500 קולות שמורים במכשיר, 10 לא נכנסו', some);
    // #6576 the cache already holds all it can: nothing to fetch, so the first message must not look like the end
    await p.evaluate(async us => { const c = await caches.open('oren-audio-v2'); for (const k of await c.keys()) await c.delete(k); await Promise.all(us.map(u => c.put(u, new Response('x')))); }, upTo(1500));
    const full = await press();
    ok('#6576 voices: 1,510 over a full cache: no ✓ at any moment, the last text says what did not fit', full === '1500 קולות שמורים במכשיר, 10 לא נכנסו' && !shown.some(t => t.includes('✓')), JSON.stringify(shown));
    await p.evaluate(async url => (await caches.open('oren-audio-v2')).delete(url), clip(1499));
    clipFailures.set('c1499', 404);
    const mixed = await press();
    ok('#6601 voices: the text gives the saved, over-limit and failed counts, without a ✓', mixed === '1499 קולות שמורים במכשיר, 10 לא נכנסו, 1 לא ירדו' && !shown.some(t => t.includes('✓')), JSON.stringify(shown));
    clipFailures.clear();
    voices = 'fail'; const bad = await press(/נכשלה/);
    ok('#6576 voices: no list: the panel says the download failed, no ✓, no "0 saved"', bad === 'ההורדה נכשלה, נסו שוב' && !shown.some(t => /✓|שמורים/.test(t)), JSON.stringify(shown));
    ok('#6576 voices: no list: the button can be tapped again', await p.evaluate(() => !document.querySelector('#dlAll').disabled));
    voices = upTo(5); const retry = await tap(/✓/);
    ok('#6576 voices: tapping again after a failure finishes with ✓', shown.length > 0 && /^✓ \d+ קולות שמורים במכשיר$/.test(retry), JSON.stringify(shown));
    // #6602 the server answers with an empty list: the same result as a list that cannot be loaded, with an empty cache and with saved clips
    const held = () => p.evaluate(async () => (await (await caches.open('oren-audio-v2')).keys()).map(r => r.url).sort().join(' '));
    for (const [name, clips] of [['empty cache', []], ['saved clips', upTo(3)]]) {
      await p.evaluate(async us => { const c = await caches.open('oren-audio-v2'); for (const k of await c.keys()) await c.delete(k); await Promise.all(us.map(u => c.put(u, new Response('x')))); }, clips);
      const before = await held();
      voices = { urls: [] }; const none = await press(/נכשלה|שמורים/);
      ok('#6602 voices: empty list, ' + name + ': the panel says the download failed, no ✓, no "saved" count', none === 'ההורדה נכשלה, נסו שוב' && !shown.some(t => /✓|שמורים/.test(t)), JSON.stringify(shown));
      ok('#6602 voices: empty list, ' + name + ': the button can be tapped again', await p.evaluate(() => !document.querySelector('#dlAll').disabled));
      ok('#6602 voices: empty list, ' + name + ': the saved clips stay as they were', await held() === before && before.split(' ').filter(Boolean).length === clips.length, before);
      voices = upTo(5); const then = await tap(/✓/);
      ok('#6602 voices: empty list, ' + name + ': once the list has sentences the next tap ends with ✓', then === '✓ 5 קולות שמורים במכשיר', JSON.stringify(shown));
    }
    await ctx.close(); }
  ok('no page errors', !errs.length, errs.join(' | '));
  await b.close(); srv.close();
  L.finish('network', res);
})().catch(e => { console.error(e); process.exit(1); });
