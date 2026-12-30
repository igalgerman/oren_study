// #36: the kid must hear the Google game voice (Chirp3 Kore), not the browser voice. Every browser-voice use is counted with its
// reason, sentences are counted per day by voice, the counts go to /api/tts/stats in ONE batch (never per sentence),
// a failed status check is tried again later in the visit, and no screen calls the browser voice directly.
// The page is served at a fake https origin (Playwright route) with a fake Audio element and a fake browser voice.
const L = require('./lib');
const fs = require('fs');
const { chromium } = require('playwright');
const sleep = L.sleep;
const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
const HTML = fs.readFileSync(L.PAGE, 'utf8');
// fake Audio: the URL's text decides what happens. חסרסר = the server has no audio (JSON 429 -> media error 4),
// רשתשת = network error (media error 2), אטאטון = never starts, חסמסם = play() refused (autoplay). Anything else plays.
// אחרחר = a slow fetch: the audio arrives after 400 ms even if pause() was called while it loaded (#399).
const INIT = () => {
  try { localStorage.clear(); } catch (e) {}
  window.__vsTest = true;
  window.__logGap = 1e9;   // #2268 CI: the play-log send (every 60 s) empties the event buffer the checks read; on a slow box it fired mid-check (retry / clip cut lost)
  // #397 __aev: every voice start / natural end / cut (stopped while speaking), browser voice and Google audio alike
  window.__aev = [];
  const fake = { log: [], speaking: false, cur: null, getVoices() { return []; }, onvoiceschanged: null, addEventListener() {},
    speak(u) { this.log.push(u.text); this.cur = u; window.__aev.push(['start', u.text]);
      setTimeout(() => { if (this.cur !== u) return; this.cur = null; window.__aev.push(['end', u.text]); u.onend && u.onend(); }, 40); },
    cancel() { const u = this.cur; if (!u) return; this.cur = null; window.__aev.push(['cut', u.text]); u.onerror && u.onerror({ error: 'interrupted' }); } };
  Object.defineProperty(window, 'speechSynthesis', { value: fake, configurable: true });
  window.__played = [];
  window.__N = s => String(s).replace(/[\u0591-\u05C7]/g, '').replace(/\s+/g, ' ').trim();
  window.Audio = function (url) {
    const a = this; a.src = url; a.paused = true; a.ended = false; a.error = null; a.duration = 2;
    const t = decodeURIComponent((/[?&]t=([^&]*)/.exec(url) || [])[1] || '');
    // #404 __req: every audio request by its text; קפצפץ fails the first try only; __fixed: חסרסר texts the server now has
    //      (the marker words are made-up Hebrew: since #5765 a Latin word is a clip of its own; texts compared without nikud: the audio URL carries the respelled text)
    const N = s => String(s).replace(/[\u0591-\u05C7]/g, '').replace(/\s+/g, ' ').trim(); window.__N = N;
    (window.__req = window.__req || []).push(N(t)); const tries = window.__req.filter(x => x === N(t)).length;
    const fixed = (window.__fixed || []).some(x => N(t).includes(N(x)));
    a.pause = () => { if (!a.paused && !a.ended) window.__aev.push(['cut', t]); a.paused = true; a.stop = true; };
    a.play = () => {
      if (/חסמסם/.test(t)) return Promise.reject(Object.assign(new Error('no gesture'), { name: 'NotAllowedError' }));
      setTimeout(() => {
        if (/אחרחר/.test(t)) return setTimeout(() => { a.paused = false; a.onplay && a.onplay(); a.onplaying && a.onplaying();
          if (a.paused) return; window.__played.push(t); window.__aev.push(['start', t]);
          setTimeout(() => { if (a.paused) return; a.paused = true; a.ended = true; window.__aev.push(['end', t]); a.onended && a.onended(); }, 40); }, 400);
        if (a.stop) return;
        if ((/חסרסר/.test(t) && !fixed) || (/קפצפץ/.test(t) && tries === 1)) { a.error = { code: 4 }; a.onerror && a.onerror(); return; }
        if (/רשתשת/.test(t)) { a.error = { code: 2 }; a.onerror && a.onerror(); return; }
        if (/אטאטון/.test(t)) return;
        a.paused = false; window.__played.push(t); window.__aev.push(['start', t]); a.onplay && a.onplay(); a.onplaying && a.onplaying(); window.__au = a;
        setTimeout(() => { if (a.paused) return; a.paused = true; a.ended = true; window.__aev.push(['end', t]); a.onended && a.onended(); }, /ארכוכון/.test(t) ? 7000 : /ארכרך/.test(t) ? 900 : 40);
      }, 20);
      return Promise.resolve();
    };
  };
  // #635 the one retry is a fetch of the same URL: __fx = every such fetch by its text; חסרסר (not fixed) = the server's JSON
  //      502 'google 429', רשתשת = network error, anything else = audio
  const of = window.fetch.bind(window); window.__fx = [];
  window.fetch = (u, o) => { const s = String(u && u.url || u); if (!/\/api\/tts\?/.test(s)) return of(u, o);
    const N = window.__N, t = N(decodeURIComponent((/[?&]t=([^&]*)/.exec(s) || [])[1] || '')); if (!o || o.method !== 'HEAD') window.__fx.push(t);   /* #3134 the retry probe is a HEAD: __fx counts only the full GETs (a missing line: HEAD + one GET for the reason; a good one: HEAD only) */
    if (/רשתשת/.test(t)) return Promise.reject(new TypeError('Failed to fetch'));
    if (/חסרסר/.test(t) && !(window.__fixed || []).some(x => t.includes(N(x)))) return Promise.resolve(new Response('{"ok":false,"why":"google 429"}', { status: 502, headers: { 'content-type': 'application/json' } }));
    return Promise.resolve(new Response('ID3', { status: 200, headers: { 'content-type': 'audio/mpeg' } })); };
};
(async () => {
  const b = await chromium.launch();
  const open = async (origin, statusFails) => {
    const ctx = await b.newContext({ ...L.VIEWPORT, serviceWorkers: 'block' });
    await ctx.addInitScript(INIT);
    const posts = []; const st = { fails: statusFails || 0, calls: 0 };
    await ctx.route('**/*', async r => {
      const u = new URL(r.request().url());
      if (u.pathname === '/api/tts/stats') { posts.push({ origin: u.origin, body: r.request().postData() }); return r.fulfill({ status: 200, contentType: 'application/json', body: '{"ok":true}' }); }
      // #2375 the event log is "down" (503): its events stay in __EV.buf for the checks below. A 404 is a refusal for good (#1728): the page then
      // flushed the buffer and cut its events one by one, at a time set by its own timers, so under load the clip and au events were gone (the flake)
      if (u.pathname === '/api/log') return r.fulfill({ status: 503, body: '{}' });
      if (u.origin !== origin) return r.fulfill({ status: 404, body: '' });
      if (u.pathname === '/') return r.fulfill({ status: 200, contentType: 'text/html; charset=utf-8', body: HTML });
      if (u.pathname === '/api/tts/status') { st.calls++; if (st.fails-- > 0) return r.fulfill({ status: 503, body: '{}' }); return r.fulfill({ status: 200, contentType: 'application/json', body: '{"ok":true,"ver":3}' }); }
      if (u.pathname === '/api/log') return r.fulfill({ status: 200, contentType: 'application/json', body: '{"ok":true}' });   // #2268: a 404 here is a refused batch, which sends the buffer at once (sync) and empties it mid-check
      // #2375 the family save is "not connected" (401, #1614): no save sync, so no 'synced' redraw of home (#617) that wiped the test's own lines
      // at a moment set by load, and the event log keeps its events (FAM.need)
      if (u.pathname.startsWith('/api/save/')) return r.fulfill({ status: 401, contentType: 'application/json', body: '{"ok":false}' });
      return r.fulfill({ status: 404, body: '' });
    });
    const p = await ctx.newPage(); const errs = []; p.on('pageerror', e => errs.push(e.message));
    await p.goto(origin + '/'); await L.noCoach(p);
    await p.evaluate(() => { window.OREN.save.story.intro = 1; window.TAL.S().prof = { an: 'cat', col: '#3a8fc4', love: 'art' }; window.OREN.showMap(); });
    return { ctx, p, posts, st, errs };
  };
  const speak = (p, t) => p.evaluate(t => { window.__fast = false; window.OREN.hush(); window.OREN.say(t); }, t);
  const vs = p => p.evaluate(() => { const v = window.__vs; return { n: JSON.parse(JSON.stringify(v.n)), ev: v.ev.map(e => ({ ...e })), browser: speechSynthesis.log.slice() }; });
  const today = p => p.evaluate(() => window.OREN.today());

  // 1. family site, status ok, audio served: only Google, 0 browser utterances (story screen: "read to me" + a line's 🔊)
  { const { ctx, p, posts, errs } = await open('https://oren.test');
    await p.waitForFunction(() => window.__gv && window.__gv.ok, null, { timeout: 8000 });
    for (const t of ['שָׁלוֹם נוֹעַם', 'כׇּל הַכָּבוֹד', 'בּוֹא נְשַׂחֵק']) { await speak(p, t); await sleep(150); }
    await p.evaluate(() => { window.__fast = false; window.TAL.readStory(0, () => window.OREN.showMap()); });
    await sleep(700); await p.click('#sTal .btnrow .bigbtn.blue'); await sleep(1500);
    await p.click('#sTal .sl[data-i="2"] .rdb').catch(() => p.click('#sTal .sl[data-i="2"]')); await sleep(800);
    const r = await vs(p); const d = await today(p); const n = r.n[d] || {};
    ok('site + audio: 0 browser utterances (normal sentences, story read-to-me, a line\'s 🔊)', r.browser.length === 0 && !r.ev.length, JSON.stringify(r));
    ok('site + audio: every sentence counted as Google', (n.google | 0) >= 5 && !(n.browser | 0), JSON.stringify(n));
    ok('stats are batched: nothing sent per sentence', posts.length === 0, posts.length + ' posts');
    await p.evaluate(() => window.__voiceFlush());
    await sleep(300);
    const body = posts[0] && JSON.parse(posts[0].body);
    ok('one batch POST to /api/tts/stats with the day counts', posts.length === 1 && body && body.days && body.days[d] && body.days[d].google === n.google, JSON.stringify(posts));
    await p.evaluate(() => window.__voiceFlush()); await sleep(200);
    ok('nothing new = nothing sent', posts.length === 1, posts.length + ' posts');
    // 2. every reason is recorded: no audio on the server, audio network error, timeout, autoplay blocked, a direct browser call
    //    (#404: the browser voice is used only offline, so these sentences are said with the whole session offline)
    await p.evaluate(() => { window.__gv.ms = 400; });
    await ctx.setOffline(true);
    for (const t of ['חסרסר אַחַת', 'רשתשת שְׁתַּיִם', 'אטאטון שָׁלוֹשׁ', 'חסמסם אַרְבַּע']) { await speak(p, t); await sleep(1100); }
    await p.evaluate(() => { const u = new SpeechSynthesisUtterance('ישיר'); u.lang = 'he-IL'; speechSynthesis.speak(u); });
    const r2 = await vs(p); const R = r2.ev.map(e => e.r);
    for (const [why, txt] of [['no-audio', 'חסרסר'], ['audio-error', 'רשתשת'], ['timeout', 'אטאטון'], ['blocked', 'חסמסם'], ['direct-call', 'ישיר']]) {
      const e = r2.ev.find(x => x.r === why);
      ok('reason recorded: ' + why, !!e && e.k.includes(txt) && e.ms === 400 && e.h === 'oren.test', JSON.stringify(r2.ev)); }
    ok('one event per browser use', R.length === 5 && r2.n[d].browser === 5, JSON.stringify(R));
    await ctx.setOffline(false);
    await p.evaluate(() => window.__voiceFlush()); await sleep(300);
    const b2 = posts[1] && JSON.parse(posts[1].body);
    ok('second batch carries the events with reason, text key, GV.ms and host', posts.length === 2 && b2.ev.length === 5 && b2.ev.every(e => e.r && e.k && e.ms === 400 && e.h === 'oren.test' && e.d === d), JSON.stringify(b2));
    ok('no page errors (site)', !errs.length, errs.join('|'));
    await ctx.close(); }

  // 3. status fails once, then works: Google is used
  { const { ctx, p } = await open('https://oren.test', 1);
    await p.waitForFunction(() => window.__gv && window.__gv.ok, null, { timeout: 8000 }).catch(() => {});
    await speak(p, 'נִסָּיוֹן שֵׁנִי'); await sleep(300);
    const r = await vs(p); ok('status fails once then works: Google, no browser voice', r.browser.length === 0 && r.ev.length === 0, JSON.stringify(r));
    await ctx.close(); }

  // 4. status fails for the whole first check: offline -> browser voice with reason status-failed; online (#404) -> the
  //    recording is still tried, no browser voice; the status is checked again later in the visit and Google comes back
  { const { ctx, p, st } = await open('https://oren.test', 3);
    await p.waitForFunction(() => window.__gv && !window.__gv.pending, null, { timeout: 10000 });
    await speak(p, 'שָׁרָת לֹא עוֹנֶה'); await sleep(400);
    const r0 = await vs(p);
    ok('#404 status failed, online: the recording is tried, no browser voice', !r0.browser.length && !r0.ev.length && await p.evaluate(() => window.__req.includes(window.__N('שָׁרָת לֹא עוֹנֶה'))), JSON.stringify(r0));
    await ctx.setOffline(true);
    await p.evaluate(() => { window.__gv.again = 0; });
    await speak(p, 'בְּלִי שָׁרָת'); await sleep(400);
    await ctx.setOffline(false);
    const r = await vs(p); const e = r.ev.find(x => x.k === 'בְּלִי שָׁרָת');
    ok('status failed, offline: reason status-failed recorded', !!e && e.r === 'status-failed' && e.h === 'oren.test', JSON.stringify(r.ev));
    await p.waitForFunction(() => window.__gv.ok, null, { timeout: 5000 }).catch(() => {});
    await speak(p, 'הַשָּׁרָת חָזַר'); await sleep(400);
    const r2 = await vs(p);
    ok('status checked again later in the visit, Google used afterwards', st.calls >= 4 && !r2.ev.some(x => x.k === 'הַשָּׁרָת חָזַר') && r2.browser.length === r.browser.length && r2.n[await today(p)].google >= 1, JSON.stringify({ calls: st.calls, ev: r2.ev, browser: r2.browser }));
    await ctx.close(); }

  // 5. the Claude artifact host: the browser voice is counted with reason artifact-host, and sent to the family site
  { const host = 'https://abc.claudeusercontent.com'; const { ctx, p, posts } = await open(host);
    await sleep(500);
    await speak(p, 'בַּאַרְטִיפַקְט'); await sleep(200);
    const r = await vs(p);
    const e = r.ev.find(x => x.k === 'בַּאַרְטִיפַקְט');
    ok('artifact host: reason artifact-host', !!e && e.r === 'artifact-host' && e.h === 'abc.claudeusercontent.com' && r.ev.every(x => x.r === 'artifact-host'), JSON.stringify(r.ev));
    await p.evaluate(() => window.__voiceFlush()); await sleep(300);
    ok('artifact host: the batch goes to the family site', posts.length === 1 && posts[0].origin === 'https://oren-game.pages.dev', JSON.stringify(posts.map(x => x.origin)));
    await ctx.close(); }

  // #404 one clear rule when a recording is missing: one retry, then the text lights up with a 🔊 that tries again;
  //      the browser voice only when the whole session is offline (offline true / false)
  { const { ctx, p, errs } = await open('https://oren.test');
    await p.waitForFunction(() => window.__gv && window.__gv.ok, null, { timeout: 8000 });
    await p.evaluate(() => { window.__gv.ms = 400; window.__noAuto = true; });
    // a line on the screen, then the voice says it
    const show = (t, tag) => p.evaluate(([t, tag]) => { document.querySelectorAll('.t404').forEach(e => e.remove());
      const s = [...document.querySelectorAll('section.screen')].find(x => !x.hidden); const e = document.createElement(tag || 'div'); e.className = 't404'; e.textContent = t; s.prepend(e); }, [t, tag]);
    const st = t => p.evaluate(t => { const e = document.querySelector('.t404'); const N = window.__N; return { req: window.__req.filter(x => x === N(t)).length, fx: window.__fx.filter(x => x === N(t)).length, played: window.__played.some(x => N(x) === N(t)),
      lit: !!e && e.classList.contains('vmiss'), btn: !!(e && e.querySelector('.vmissb')), hud: document.querySelector('#btnSay').classList.contains('vmiss'), browser: speechSynthesis.log.length }; }, t);
    // case 1: the retry works -> the recording plays, nothing lights up
    await show('קפצפץ שׁוּב'); await speak(p, 'קפצפץ שׁוּב'); await sleep(500);
    let r = await st('קפצפץ שׁוּב');
    ok('#404 case 1: the first try fails, the one retry plays the recording (no browser voice, nothing lit)', r.req === 2 && r.fx === 0 && r.played && !r.lit && !r.btn && !r.browser, JSON.stringify(r));
    // #2353 the retry and its recovery are recorded with the build id (no kid data: only what + why + build)
    { const ev = await p.evaluate(() => ({ e: window.OREN.evBuf().filter(e => e.k === 'retry' || e.k === 'rec').map(e => ({ k: e.k, what: e.what, bid: e.bid })), bid: window.__BUILD }));
      ok('#2353 audio failure: one retry then recovery, both recorded with the build id', ev.e.filter(e => e.k === 'retry' && e.what === 'voice').length === 1 && ev.e.filter(e => e.k === 'rec' && e.what === 'voice').length === 1 && ev.e.every(e => e.bid === ev.bid), JSON.stringify(ev)); }
    // case 2: still missing after the one retry (online) -> the text lights up with a 🔊, no browser voice
    await show('חסרסר חָסֵר'); await speak(p, 'חסרסר חָסֵר'); await sleep(600);
    r = await st('חסרסר חָסֵר');
    ok('#404 case 2 (offline false): exactly one retry, then the text lights up with a 🔊, no browser voice', r.req === 1 && r.fx === 1 && !r.played && r.lit && r.btn && !r.browser, JSON.stringify(r));
    { const ev = await p.evaluate(() => ({ e: window.OREN.evBuf().filter(e => e.k === 'retry' || e.k === 'rec').map(e => ({ k: e.k, what: e.what, bid: e.bid })), bid: window.__BUILD }));
      ok('#2353 audio still failing after the one retry: no second retry, no recovery record, retry carries the build id', ev.e.filter(e => e.k === 'retry').length === 2 && ev.e.filter(e => e.k === 'rec').length === 1 && ev.e.every(e => e.bid === ev.bid), JSON.stringify(ev)); }
    // #641 every audio failure carries the sentence id; the final miss also logs the HTTP status of that sentence's URL
    await sleep(300);
    { const au = await p.evaluate(() => window.OREN.evBuf().filter(e => e.k === 'au' && e.src === 'google'));
      const fl = au.filter(e => e.ev === 'fail'), miss = au.find(e => e.ev === 'missing'), hs = au.find(e => e.ev === 'http');
      ok('#641 audio failure: sentence id on every fail, the HTTP status (502 from the fake server) after the miss', fl.length >= 1 && fl.every(e => !!e.sn) && !!miss && miss.sn === fl[fl.length - 1].sn && !!hs && hs.st === 502 && hs.sn === miss.sn, JSON.stringify(au)); }
    // the 🔊 tries again: now the server has it -> it plays and the light goes off
    await p.evaluate(() => { window.__fixed = ['חסרסר חָסֵר']; });
    await p.click('.t404 .vmissb'); await sleep(400);
    r = await st('חסרסר חָסֵר');
    ok('#404 the 🔊 on the lit text tries again: it plays, the light is off', r.req === 2 && r.played && !r.lit && !r.btn && !r.browser, JSON.stringify(r));
    // a line that is not on the screen as one text (or on a button): the 🔊 in the top bar lights up and retries it
    await p.evaluate(() => { window.__fixed = []; });
    await show('עוֹד', 'button'); await speak(p, 'חסרסר לֹא עַל הַמָּסָךְ'); await sleep(600);
    r = await st('חסרסר לֹא עַל הַמָּסָךְ');
    ok('#404 text not on the screen: the top-bar 🔊 lights up', r.req === 1 && r.fx === 1 && r.hud && !r.browser, JSON.stringify(r));
    await p.evaluate(() => { window.__fixed = ['חסרסר לֹא עַל הַמָּסָךְ']; });
    await p.click('#btnSay'); await sleep(400);
    r = await st('חסרסר לֹא עַל הַמָּסָךְ');
    ok('#404 the top-bar 🔊 retries that line, then its light is off', r.req === 2 && r.played && !r.hud, JSON.stringify(r));
    // #6550 sound off hides the top-bar 🔊 (#6420), but not while it carries the retry mark
    const snd = () => p.evaluate(() => ({ off: document.body.classList.contains('sndoff'), vis: getComputedStyle(document.querySelector('#btnSay')).visibility, lit: document.querySelector('#btnSay').classList.contains('vmiss') }));
    await p.evaluate(() => { window.__fixed = []; window.__sndWas = window.OREN.save.snd; for (let k = 0; k < 3 && !document.body.classList.contains('sndoff'); k++) document.querySelector('#btnMusic').click(); });
    await show('עוֹד', 'button'); await speak(p, 'חסרסר שֶׁקֶט לַמָּסָךְ'); await sleep(600);
    let q = await snd();
    ok('#6550 sound off: the top-bar 🔊 that carries the retry mark stays visible', q.off && q.lit && q.vis === 'visible', JSON.stringify(q));
    await p.evaluate(() => { window.__fixed = ['חסרסר שֶׁקֶט לַמָּסָךְ']; }); await p.click('#btnSay', { timeout: 3000 }).catch(() => {}); await sleep(400);
    q = await snd();
    ok('#6550 sound off: after the retry plays, the light is off and the 🔊 hides again', q.off && !q.lit && q.vis === 'hidden', JSON.stringify(q));
    await p.evaluate(() => { for (let k = 0; k < 3 && window.OREN.save.snd !== window.__sndWas; k++) document.querySelector('#btnMusic').click(); });
    // a text that has its own 🔊 (like the home bubble): it lights up, no second 🔊; its own 🔊 plays it and the light goes off
    await p.evaluate(() => { window.__fixed = []; document.querySelectorAll('.t404').forEach(e => e.remove()); const s = [...document.querySelectorAll('section.screen')].find(x => !x.hidden);
      const e = document.createElement('div'); e.className = 't404'; e.innerHTML = '<button type="button" aria-label="הקראה">🔊</button>חסרסר יֵשׁ לִי'; e.firstChild.onclick = () => window.OREN.say('חסרסר יֵשׁ לִי'); s.prepend(e); });
    await speak(p, 'חסרסר יֵשׁ לִי'); await sleep(600);
    r = await st('חסרסר יֵשׁ לִי'); const own = await p.evaluate(() => document.querySelectorAll('.t404 button').length);
    ok('#404 a text with its own 🔊 lights up, no second 🔊 is added', r.lit && own === 1 && !r.hud, JSON.stringify({ r, own }));
    await p.evaluate(() => { window.__fixed = ['חסרסר יֵשׁ לִי']; }); await p.click('.t404 button'); await sleep(400);
    r = await st('חסרסר יֵשׁ לִי');
    ok('#404 its own 🔊 plays it and the light goes off', r.played && !r.lit, JSON.stringify(r));
    // a screen change (hush) turns every light off
    await show('חסרסר כָּבֶה'); await speak(p, 'חסרסר כָּבֶה'); await p.waitForFunction(() => document.querySelector('.t404.vmiss'), null, { timeout: 3000 }).catch(() => {});
    const lit = (await st('חסרסר כָּבֶה')).lit; await p.evaluate(() => window.OREN.hush());
    ok('#404 hush (screen change) turns the light off', lit && !(await st('חסרסר כָּבֶה')).lit, String(lit));
    // #5414 a lit button with white text (the big continue button) stays readable on the pale yellow
    { const c = await p.evaluate(() => { const b = document.createElement('button'); b.className = 'bigbtn vmiss'; b.innerHTML = '<small style="color:#fff">x</small>'; document.body.append(b);
        const s = getComputedStyle(b), v = { color: s.color, sub: getComputedStyle(b.firstChild).color, bg: s.backgroundColor }; b.remove(); return v; });
      ok('#5414 a lit button has dark text on the pale yellow', c.color === 'rgb(35, 48, 59)' && c.sub === c.color && c.bg === 'rgb(255, 243, 176)', JSON.stringify(c)); }
    // #5414 a lit outlined heading keeps its white fill (dark fill on the dark outline is an unreadable blob)
    { const c = await p.evaluate(() => { const d = document.createElement('div'); d.className = 'whead'; d.innerHTML = '<h1 class="vmiss">x</h1>'; document.body.append(d);
        const s = getComputedStyle(d.firstChild), v = { color: s.color, stroke: s.webkitTextStrokeColor }; d.remove(); return v; });
      ok('#5414 a lit outlined heading stays white inside its dark outline', c.color === 'rgb(255, 255, 255)' && c.stroke === 'rgb(35, 48, 59)', JSON.stringify(c)); }
    // #6050 the 🔊 added inside a lit outlined heading (white text) has a dark icon on its light button, on every outlined heading of the game
    // #6139 OUTLINED: selector -> [class of the heading, class of its parent]; the check below fails when the stylesheets outline a text this list lacks
    const OUTLINED = { '.title': ['title'], '.whead h1': ['', 'whead'], '.learn h1': ['', 'learn'], '.hgt': ['hgt'], '.whot': ['whot'], '.aghead .agt': ['agt', 'aghead'] };
    { const css = await p.evaluate(() => { const out = new Set(), walk = rs => { for (const r of rs) { if (r.style && /text-stroke/.test(r.style.cssText)) r.selectorText.split(',').forEach(x => out.add(x.trim())); if (r.cssRules) walk(r.cssRules); } };
        for (const s of document.styleSheets) if (!s.href) walk(s.cssRules);   // a sheet with an address is the web font, not the game's
        return [...out]; });
      const miss = css.filter(x => !OUTLINED[x]), gone = Object.keys(OUTLINED).filter(x => !css.includes(x));
      ok('#6139 the list of outlined heading styles is the one in the stylesheets', css.length > 0 && !miss.length && !gone.length, JSON.stringify({ miss, gone })); }
    await show('חסרסר כּוֹתֶרֶת', 'h1'); await speak(p, 'חסרסר כּוֹתֶרֶת'); await p.waitForFunction(() => document.querySelector('.t404 .vmissb'), null, { timeout: 3000 }).catch(() => {});
    { const c = await p.evaluate(list => { const e = document.querySelector('.t404'), b = e.querySelector('.vmissb'); if (!b) return [];
        const lum = s => { const [r, g, bl] = s.match(/[\d.]+/g).map(v => (v /= 255) <= .03928 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4); return .2126 * r + .7152 * g + .0722 * bl; };
        return list.map(([k, par]) => { e.className = 't404 vmiss ' + k; const box = document.createElement('div'); box.className = par || ''; e.before(box); box.append(e);
          const text = getComputedStyle(e).color, icon = getComputedStyle(b.querySelector('svg')).stroke, bg = getComputedStyle(b).backgroundColor, l = [lum(icon), lum(bg)].sort((x, y) => y - x);
          box.replaceWith(e); return { h: k || par, text, icon, bg, ratio: +((l[0] + .05) / (l[1] + .05)).toFixed(1) }; }); }, Object.values(OUTLINED));
      ok('#6050 the 🔊 in a lit outlined heading: dark icon on the light button (contrast 4.5 or more), the heading text stays white', c.length === Object.keys(OUTLINED).length && c.every(x => x.text === 'rgb(255, 255, 255)' && x.ratio >= 4.5), JSON.stringify(c)); }
    // #635 the log says why the server had no audio (status + its reason); a missing line counts one failed try and one retry;
    //      the same line said again by itself within a minute makes no request (it lights up at once); a 🔊 tap tries again;
    //      a timeout is not retried
    // a timer that changes the screen meanwhile drops the line (#399): then the case is played again once
    let evs = [], r1 = {}, r2 = {};
    for (let k = 0; k < 2; k++) { const scr = await p.evaluate(() => window.__sq.scr);
      await p.evaluate(() => { window.__fixed = []; window.__miss.clear(); window.__ev0 = window.OREN.evBuf().length; window.__req = []; window.__fx = []; });
      await show('חסרסר נֶעְלָם'); await speak(p, 'חסרסר נֶעְלָם'); await sleep(600);
      evs = await p.evaluate(() => window.OREN.evBuf().slice(window.__ev0).filter(e => e.k === 'au' || e.k === 'retry').map(e => ({ k: e.k, ev: e.ev, why: e.why, st: e.st, sv: e.sv })));
      for (let j = 0; j < 3; j++) { await speak(p, 'חסרסר נֶעְלָם'); await sleep(150); }
      r1 = await st('חסרסר נֶעְלָם');
      if (r1.btn) { await p.evaluate(() => { window.__fixed = ['חסרסר נֶעְלָם']; }); await p.click('.t404 .vmissb'); await sleep(400); }
      r2 = await st('חסרסר נֶעְלָם');
      if (await p.evaluate(() => window.__sq.scr) === scr) break; }
    const mi = evs.find(e => e.ev === 'missing') || {};
    ok('#635 a missing line is logged with the server status and reason', mi.why === 'no-audio' && mi.st === 502 && mi.sv === 'google 429', JSON.stringify(evs));
    ok('#635 a missing line: one failed try, one retry (was two failed tries)', evs.filter(e => e.ev === 'fail').length === 1 && evs.filter(e => e.k === 'retry').length === 1, JSON.stringify(evs));
    ok('#635 said again 3 times by itself: no new request, the text lights up at once', r1.req === 1 && r1.fx === 1 && r1.lit && r1.btn && !r1.browser, JSON.stringify(r1));
    ok('#635 then a 🔊 tap tries again: it plays', r2.req === 2 && r2.played && !r2.lit, JSON.stringify(r2));
    await show('אטאטון חָסֵר'); await speak(p, 'אטאטון חָסֵר'); await sleep(900);
    r = await st('אטאטון חָסֵר');
    ok('#635 a timeout is not retried: one try, then the 🔊 (no second long wait)', r.req === 1 && r.fx === 0 && r.lit && !r.browser, JSON.stringify(r));
    // case 3: the whole session offline -> the browser voice, nothing lights up
    await ctx.setOffline(true);
    // a timer that changes the screen meanwhile (slow under load) drops the line (#399): then the case is played again once
    for (let k = 0; k < 2; k++) { const scr = await p.evaluate(() => window.__sq.scr);
      await show('חסרסר בְּלִי רֶשֶׁת'); await speak(p, 'חסרסר בְּלִי רֶשֶׁת');
      await p.waitForFunction(() => speechSynthesis.log.length || document.querySelector('.t404.vmiss'), null, { timeout: 4000 }).catch(() => {}); await sleep(200);
      r = await st('חסרסר בְּלִי רֶשֶׁת'); if (await p.evaluate(() => window.__sq.scr) === scr) break;
      await p.evaluate(() => { window.__req = []; speechSynthesis.log.length = 0; }); }
    await ctx.setOffline(false);
    ok('#404 case 3 (offline true): the browser voice says it, nothing lights up', r.browser === 1 && !r.lit && !r.btn && !r.hud, JSON.stringify(r));
    ok('#404 no page errors', !errs.length, errs.join('|'));
    await ctx.close(); }

  // #397 one speech queue: two say() calls in a row play one after the other (no overlap, the first is not cut), on the
  // Google voice (family site) and on the browser voice (artifact host without the Claude voice); hush() empties the queue
  for (const [name, host] of [['Google', 'https://oren.test'], ['browser', 'https://abc.claudeusercontent.com']]) {
    const { ctx, p, errs } = await open(host);
    if (name === 'Google') await p.waitForFunction(() => window.__gv && window.__gv.ok, null, { timeout: 8000 }); else await sleep(500);
    const two = async (a, b, then) => { await p.evaluate(([a, b, then]) => { window.__fast = false; window.__noAuto = true; window.OREN.hush(); window.__aev.length = 0;
      window.OREN.say(a); window.OREN.say(b); if (then) window.OREN.hush(); }, [a, b, then]); await sleep(700); return p.evaluate(() => window.__aev.slice()); };
    const ev = (await two('אֶחָד', 'שְׁתַּיִם')).map(e => [e[0], e[1].replace(/[\u0591-\u05C7]/g, '')]);
    ok('#397 ' + name + ': two say() in a row play one after the other, none cut, never two at once',
      ev.map(e => e[0] + ' ' + e[1]).join() === 'start אחד,end אחד,start שתים,end שתים' || ev.map(e => e[0] + ' ' + e[1]).join() === 'start אחד,end אחד,start שתיים,end שתיים', JSON.stringify(ev));
    const ev2 = (await two('שָׁלוֹשׁ', 'אַרְבַּע', true)).map(e => [e[0], e[1].replace(/[\u0591-\u05C7]/g, '')]);
    ok('#397 ' + name + ': hush() stops the voice and empties the queue (nothing waits to be said)', !ev2.some(e => e[1] === 'ארבע') && !ev2.some(e => e[0] === 'end'), JSON.stringify(ev2));
    ok('#397 ' + name + ': no page errors', !errs.length, errs.join('|'));
    await ctx.close(); }

  // #399 the line spoken always belongs to the current screen: each queued line carries its screen id, a line with an old id is dropped
  { const { ctx, p, errs } = await open('https://oren.test');
    await p.waitForFunction(() => window.__gv && window.__gv.ok, null, { timeout: 8000 });
    const starts = () => p.evaluate(() => window.__aev.filter(e => e[0] === 'start').map(e => e[1].replace(/[\u0591-\u05C7]/g, '')));
    // slow audio fetch + fast screen change: the old screen's audio arrives late and is not played; the new screen's line is
    await p.evaluate(() => { window.__fast = false; window.__noAuto = true; window.OREN.hush(); window.__aev.length = 0;
      window.OREN.say('אחרחר מַפָּה'); setTimeout(() => { window.OREN.setScreen('sTal', 'city', null); window.__noAuto = true; window.OREN.say('עִיר'); }, 60); });
    await sleep(1000);
    let st = await starts();
    ok('#399 slow audio fetch + fast screen change: only the current screen\'s line plays', st.join() === 'עיר', JSON.stringify(st));
    // queued lines of the old screen are dropped even when nothing emptied the queue: only the screen id changed
    await p.evaluate(() => { window.OREN.hush(); window.__aev.length = 0; const q = window.__sq;
      window.OREN.say('אֶחָד'); window.OREN.say('שְׁתַּיִם'); window.OREN.say('שָׁלוֹשׁ');
      const ids = q.list.map(x => x.scr).concat(q.cur ? [q.cur.scr] : []); window.__ids = typeof q.scr === 'number' && ids.length === 3 && ids.every(x => x === q.scr); q.scr++; });
    await sleep(700);
    st = await starts();
    ok('#399 each queued line carries its screen id', await p.evaluate(() => window.__ids), '');
    ok('#399 a queued line with an old screen id is dropped', st.join() === 'אחד', JSON.stringify(st));
    await p.evaluate(() => { window.OREN.say('אַרְבַּע'); }); await sleep(400); st = await starts();
    ok('#399 a line of the current screen still plays after the drop', st.join() === 'אחד,ארבע', JSON.stringify(st));
    ok('#399 no page errors', !errs.length, errs.join('|'));
    await ctx.close(); }

  // #724 Edge-like browser (Edge user agent + a Windows tablet): each question's recorded voice plays, no `no-audio` retry/fail, no wait over 5 s
  { const EDGE = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36 Edg/130.0.0.0';
    const ctx = await b.newContext({ ...L.VIEWPORT, serviceWorkers: 'block', userAgent: EDGE });
    await ctx.addInitScript(INIT);
    await ctx.route('**/*', r => { const u = new URL(r.request().url());
      if (u.origin !== 'https://oren.test') return r.fulfill({ status: 404, body: '' });
      if (u.pathname === '/') return r.fulfill({ status: 200, contentType: 'text/html; charset=utf-8', body: HTML });
      if (u.pathname === '/api/tts/status') return r.fulfill({ status: 200, contentType: 'application/json', body: '{"ok":true,"ver":3}' });
      if (u.pathname === '/api/tts/stats') return r.fulfill({ status: 200, contentType: 'application/json', body: '{"ok":true}' });
      return r.fulfill({ status: u.pathname.startsWith('/api/save/') && r.request().method() !== 'GET' ? 200 : 404, contentType: 'application/json', body: '{"ok":true}' }); });
    const p = await ctx.newPage(); await p.goto('https://oren.test/'); await L.noCoach(p);
    await p.evaluate(() => { window.OREN.save.story.intro = 1; window.TAL.S().prof = { an: 'cat', col: '#3a8fc4', love: 'art' }; window.OREN.showMap(); });
    await p.waitForFunction(() => window.__gv && window.__gv.ok, null, { timeout: 8000 });
    const qs = ['כַּמָּה זֶה שָׁלוֹשׁ וְעוֹד אַרְבַּע?', 'אֵיזֶה מִסְפָּר בָּא אַחֲרֵי חָמֵשׁ?', 'בְּחַר אֶת הַתְּשׁוּבָה הַנְּכוֹנָה', 'כָּל הַכָּבוֹד נוֹעַם'];
    const lag = [];
    for (const q of qs) { const t0 = Date.now(); const before = await p.evaluate(() => window.__played.length); await p.evaluate(q => { window.__fast = false; window.OREN.hush(); window.OREN.say(q); }, q);
      await p.waitForFunction(n => window.__played.length > n, before, { timeout: 5000 }).then(() => lag.push(Date.now() - t0), () => lag.push(99999)); await sleep(80); }
    const r = await p.evaluate(() => ({ played: window.__played.length, retry: window.__fx.length, browser: speechSynthesis.log.length, ua: navigator.userAgent }));
    ok('#724 Edge UA: every question plays its recording', r.played === qs.length && /Edg\//.test(r.ua), JSON.stringify(r));
    ok('#724 Edge UA: 0 no-audio retries or fails, no browser voice', r.retry === 0 && r.browser === 0, JSON.stringify(r));
    ok('#724 Edge UA: no silent wait over 5 s', lag.every(x => x < 5000), lag.join(','));
    // #724 note: a recording the server has not made yet (429, JSON 'google 429') in Edge: one retry, then the line is marked missing (#404: the browser voice is only for offline), never a hang
    { const T = 'חסרסר עוֹד לֹא נַעֲשָׂה', t0 = Date.now(); await p.evaluate(() => { window.__fx.length = 0; });
      await p.evaluate(t => { window.__fast = false; window.OREN.hush(); window.OREN.say(t); }, T);
      const done = await p.waitForFunction(() => window.__fx.length > 0 && !!document.querySelector('.vmiss'), null, { timeout: 5000 }).then(() => true, () => false);
      const r2 = await p.evaluate(() => ({ fx: window.__fx.length, browser: speechSynthesis.log.length }));
      ok('#724 Edge UA: a recording the server has not made (429): one retry, the line is marked missing within 5 s, no browser voice online', done && r2.fx === 1 && r2.browser === 0 && Date.now() - t0 < 5000, JSON.stringify(r2) + ' ' + (Date.now() - t0)); }
    await ctx.close(); }

  // 6. source check: no screen makes its own browser utterance (only browserSay does), so one screen never mixes two voices
  { const src = fs.readFileSync(require('path').join(L.ROOT, 'index.html'), 'utf8');
    const n = (src.match(/new SpeechSynthesisUtterance/g) || []).length;
    ok('only browserSay creates a browser utterance', n === 1 && /function browserSay\b(?:(?!\nfunction )[\s\S])*?new SpeechSynthesisUtterance/.test(src), n + ' found');
    // #2793: offline after the first part played, the browser voice reads only the rest, not the whole text again
    ok('#2793 offline fallback after part k reads only the rest of the text', /browserSay\(rest,en\?'en':'he',awaiting\?'voice-approval':why/.test(src) && /rest=raw\.length===parts\.length\?raw\.slice\(part\)\.join\(' '\):t/.test(src)); }
  // #400: after pregen, a read-only report counts the kid sentences with no recording yet (fake sentence list, no network)
  { const path = require('path'), os = require('os'), cp = require('child_process');
    const tool = path.join(L.ROOT, 'cf', 'tools', 'voicemissing.js');
    const site = path.join(fs.mkdtempSync(path.join(os.tmpdir(), 'vsite-')), 'site.cjs');   // #5768: a fake health report, never the live site
    fs.writeFileSync(site, "global.fetch = async () => Response.json({ bad: 0 });\n");
    const run = (dir, extra = {}) => { const sum = path.join(dir, 'summary.md'), out = path.join(dir, 'out.txt'); fs.writeFileSync(sum, ''); fs.writeFileSync(out, '');
      const r = cp.spawnSync(process.execPath, ['--require', site, tool], { encoding: 'utf8', env: { ...process.env, PREGEN_DIR: dir, GITHUB_STEP_SUMMARY: sum, GITHUB_OUTPUT: out, ...extra } });
      return { code: r.status, log: r.stdout + r.stderr, sum: fs.readFileSync(sum, 'utf8'), out: fs.readFileSync(out, 'utf8') }; };
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'vmiss-'));
    const list = Array.from({ length: 24 }, (_, i) => 'מִשְׁפָּט ' + (i + 1) + '.').concat([{ t: 'Hello Noam', v: 'en-US-Chirp3-HD-Despina', r: 0.85 }]);
    const done = { 'מִשְׁפָּט 1.': 1, 'מִשְׁפָּט 2.': 1, 'en-US-Chirp3-HD-Despina|0.85|Hello Noam': 1 };
    fs.writeFileSync(path.join(dir, 'said.json'), JSON.stringify(list)); fs.writeFileSync(path.join(dir, 'state.json'), JSON.stringify({ day: '2026-11-26', newToday: 3, done }));
    const before = fs.readFileSync(path.join(dir, 'said.json'), 'utf8') + fs.readFileSync(path.join(dir, 'state.json'), 'utf8');
    const a = run(dir);
    ok('missing report: exits 0 even when sentences are missing (not a failure)', a.code === 0, a.code + ' ' + a.log.slice(0, 200));
    ok('missing report: count of sentences with no recording', /22 of 25 /.test(a.log) && /^missing=22$/m.test(a.out), a.log.split('\n')[0] + ' | ' + a.out.trim());
    const sid = t => require('crypto').createHash('sha1').update(t).digest('hex').slice(0, 8), ids = a.log.match(/\b[0-9a-f]{8}\b/g) || [];
    ok('missing report: short ids of the first 20, never the text (#5770)', ids.length === 20 && ids.includes(sid('מִשְׁפָּט 3.')) && !ids.includes(sid('מִשְׁפָּט 23.')) && !a.log.includes('מִשְׁפָּט'), ids.length + ' listed');
    ok('missing report: in the job summary too, ids only', /22 of 25/.test(a.sum) && a.sum.includes(sid('מִשְׁפָּט 3.')) && !a.sum.includes('מִשְׁפָּט'), a.sum.slice(0, 120));
    ok('missing report: one-line status text for the dashboard', /^text=22 of 25 kid sentences have no recording yet( · voice \d{4}-\d\d-\d\d: made \d+ · missing 22 · bad \d+)?$/m.test(a.out), a.out.trim());
    ok('missing report: read-only (list and state unchanged)', before === fs.readFileSync(path.join(dir, 'said.json'), 'utf8') + fs.readFileSync(path.join(dir, 'state.json'), 'utf8'));
    fs.writeFileSync(path.join(dir, 'state.json'), JSON.stringify({ done: Object.fromEntries(list.map(x => [typeof x === 'string' ? x : x.v + '|' + x.r + '|' + x.t, 1])) }));
    const z = run(dir);
    ok('missing report: all recorded -> 0', z.code === 0 && /^missing=0$/m.test(z.out) && /0 of 25 /.test(z.log), z.out.trim());
    const e = run(fs.mkdtempSync(path.join(os.tmpdir(), 'vmiss-')));
    ok('missing report: no sentence list yet -> says so, exits 0', e.code === 0 && /no sentence list/.test(e.log) && !/^missing=/m.test(e.out), e.log.trim() + ' | ' + e.out.trim()); }
  // #1715 a clip stopped before its end writes ONE clip event with cut:1 (real = ms played); a clip that ends is unchanged
  { const { ctx, p } = await open('https://oren.test');
    await p.waitForFunction(() => window.__gv && window.__gv.ok, null, { timeout: 8000 });
    const clips = () => p.evaluate(() => window.__EV.buf.filter(e => e.k === 'clip').map(e => ({ ...e })));
    // #2375 under a loaded full run the clip can start late: wait for it to play (and for its event) instead of fixed sleeps
    const nClips = n => p.waitForFunction(n => window.__EV.buf.filter(e => e.k === 'clip').length >= n, n, { timeout: 5000 }).catch(() => {});
    const start = async t => { await p.evaluate(() => { window.__fast = false; window.__EV.buf.length = 0; window.__au = null; }); await speak(p, t);
      await p.waitForFunction(() => window.__au && !window.__au.paused && !window.__au.ended, null, { timeout: 5000 }).catch(() => {}); await sleep(250); };
    const T = 'כֶּלֶב ארכרך גָּדוֹל';
    await start('חָתוּל קָטָן'); await nClips(1); await sleep(100);
    let c = await clips(); ok('#1715 a clip that plays to its end: one clip event, no cut', c.length === 1 && !('cut' in c[0]), JSON.stringify(c) + ' au: ' + JSON.stringify(await p.evaluate(() => window.__EV.buf.filter(e => e.k === 'au'))));
    await start(T); await p.evaluate(() => window.OREN.hush()); await sleep(1100);
    c = await clips(); ok('#2518 a hush cut is logged as a skip (by tap|screen), never as a fault', c.length === 1 && ['tap', 'screen'].includes(c[0].by), JSON.stringify(c));
    c = await clips(); ok('#1715 hush: one clip event with cut:1 and the ms it played', c.length === 1 && c[0].cut === 1 && c[0].real >= 100 && c[0].real < 800 && typeof c[0].exp === 'number', JSON.stringify(c));
    await start(T); await p.evaluate(() => { const a = window.__au; a.error = { code: 2 }; a.onerror(); }); await sleep(1100);
    c = await clips(); ok('#1715 audio error while playing: exactly one clip event with cut:1 (the one retry may play and end by itself)', c.filter(e => e.cut).length === 1 && c.find(e => e.cut).real >= 100, JSON.stringify(c));
    ok('#2518 an audio error cut is the only one logged by:fault', c.find(e => e.cut).by === 'fault', JSON.stringify(c));
    // #2306 audio start / finish / interruption are timestamps on existing events: au play (start), clip with real ms (finish), clip cut:1 (interrupted)
    { await p.evaluate(() => { window.__fast = false; window.__EV.buf.length = 0; }); await speak(p, 'חָתוּל קָטָן'); await sleep(550);
      const ev1 = await p.evaluate(() => window.__EV.buf.filter(e => e.k === 'au' || e.k === 'clip').map(e => ({ k: e.k, ev: e.ev, t: e.t, real: e.real, cut: e.cut })));
      await p.evaluate(() => { window.__EV.buf.length = 0; }); await speak(p, T);
      await p.waitForFunction(() => window.__EV.buf.some(e => e.k === 'au' && e.ev === 'play'), null, { timeout: 5000 }).catch(() => {}); await sleep(150);   // #2268: hush only once the clip plays (a fixed 250 ms was too short on a slow CI box)
      await p.evaluate(() => window.OREN.hush()); await sleep(900);
      const ev2 = await p.evaluate(() => window.__EV.buf.filter(e => e.k === 'clip').map(e => ({ t: e.t, real: e.real, cut: e.cut })));
      ok('#2306 audio started and finished: au play + clip with its ms, each with a timestamp', ev1.some(e => e.k === 'au' && e.ev === 'play' && e.t > 0) && ev1.some(e => e.k === 'clip' && e.real > 0 && !e.cut && e.t > 0), JSON.stringify(ev1));
      ok('#2306 audio interrupted: clip cut:1 with a timestamp', ev2.length === 1 && ev2[0].cut === 1 && ev2[0].t > 0, JSON.stringify(ev2)); }
    // a newer line replaces a clip that is still playing: the speech guard moves the queue on (simulated with done()) while the clip has not ended
    await start('ב ארכוכון'); await p.evaluate(() => { window.OREN.say('חָתוּל קָטָן'); window.__sq.cur.done(); }); await nClips(2); await sleep(100);
    c = await clips(); const cu = c.filter(e => e.cut); ok('#1715 a newer line replaces the clip: exactly one cut event, the new clip ends normally', cu.length === 1 && cu[0].real >= 100 && c.length === 2 && c.filter(e => !e.cut).length === 1, JSON.stringify(c));
    ok('#2518 a clip replaced by a newer line is logged by:newer, not a fault', cu.length === 1 && cu[0].by === 'newer', JSON.stringify(c));
    await ctx.close(); }
  // #2172 a sentence that is playing is not cut by a tap on the same screen; a screen change cuts it only when the next screen speaks; the cut log says which one cut it (tap | screen)
  { const { ctx, p } = await open('https://oren.test');
    await p.waitForFunction(() => window.__gv && window.__gv.ok, null, { timeout: 8000 });
    const W = require('./walk'); const ארכרך = 'כֶּלֶב ארכרך גָּדוֹל', VL = 'כֶּלֶב ארכוכון גָּדוֹל'; // #2375 ארכרך ends after 0.9 s (too short under load), ארכוכון after 7 s: for the cases where something else must cut it
    const clips = () => p.evaluate(() => window.__EV.buf.filter(e => e.k === 'clip').map(e => ({ ...e })));
    const untilPlays = () => p.waitForFunction(() => window.__au && !window.__au.paused && !window.__au.ended, null, { timeout: 5000 }).catch(() => {}); // #2375 it can start late under load
    const start = async (t = VL) => { await p.evaluate(() => { window.__fast = false; window.__noAuto = true; window.OREN.hush(); window.__EV.buf.length = 0; window.__au = null; }); await speak(p, t); await untilPlays(); await sleep(150); };
    const playing = () => p.evaluate(() => !!window.__au && !window.__au.paused && !window.__au.ended);
    // a tap on the same screen (the story dialog's next button) does not cut the sentence
    await start(ארכרך); await p.evaluate(() => { window.OREN.story([['nar', 'א'], ['nar', 'ב']], () => {}); }); await sleep(100);
    await p.click('#dNext'); await sleep(100);
    { const c = await clips(); ok('#2172 a tap on the same screen does not cut the playing sentence', !c.some(e => e.cut) && (await playing() || c.some(e => e.real >= 850)), JSON.stringify(c)); } // under load it may already have played to its end (0.9 s): not a cut
    await p.waitForFunction(() => window.__EV.buf.some(e => e.k === 'clip'), null, { timeout: 5000 }).catch(() => {}); await sleep(100); { const c = await clips(); ok('#2172 it plays to its end: one clip event, no cut', c.length === 1 && !c[0].cut, JSON.stringify(c)); }
    // every screen: a change to it (the next screen says nothing) does not cut the playing sentence
    const ids = await p.evaluate(() => ['sHome', 'sWorld', 'sLearn', 'sPlay', 'sKing', 'sStudio', 'sTeach', 'sTable', 'sFinal', 'sTal', 'sPar'].filter(i => document.getElementById(i)));
    const w = await W.walkScreens(ids, async id => { await start(); await p.evaluate(id => window.OREN.setScreen(id, 'valley', window.OREN.showMap), id); await sleep(80); },
      async id => { const c = await clips(); return await playing() && !c.some(e => e.cut) ? true : 'the sentence was cut by the screen change'; });
    res.push(W.walkLine('#2172 every screen: a change to it does not cut a playing sentence', w));
    // the real home and back buttons (not setScreen): the sentence plays on, and a later line cuts it with by=screen
    const wb = await W.walkScreens(['btnHome', 'btnBack'], async id => { await p.evaluate(() => { window.OREN.showMap(); window.TAL.openHub(); window.__fast = false; window.OREN.hush(); }); await sleep(50); await p.evaluate(() => { window.__EV.buf.length = 0; window.__au = null; }); await speak(p, VL); await untilPlays(); await sleep(150); await p.evaluate(() => { window.__EV.buf.length = 0; }); await p.evaluate(() => { document.getElementById('btnHome').hidden = false; }); await p.evaluate(id => document.getElementById(id).click(), id); await sleep(80); },
      async id => { const c = await clips(); if (!await playing() || c.some(e => e.cut)) return 'the sentence was cut by the button'; await p.evaluate(() => window.OREN.say('חָתוּל קָטָן')); await sleep(100); const cu = (await clips()).filter(e => e.cut); return cu.length === 1 && cu[0].by === 'screen' ? true : 'cut log by=' + (cu[0] && cu[0].by); });
    res.push(W.walkLine('#2172 the real home and back buttons do not cut a playing sentence, a later line cuts it with by=screen', wb));
    // a screen change where the next screen speaks cuts it: reason screen
    await start(); await p.evaluate(() => { window.OREN.setScreen('sTal', 'valley', window.OREN.showMap); window.OREN.say('חָתוּל קָטָן'); }); await sleep(100);
    { const c = await clips(); const cu = c.filter(e => e.cut); ok('#2172 a screen change plus the next screen speaking cuts it, log says screen', cu.length === 1 && cu[0].by === 'screen', JSON.stringify(c)); }
    // a hush on the same screen logs the cut as tap
    await start(); await p.evaluate(() => { window.OREN.hush(); }); await sleep(100);
    { const c = await clips(); const cu = c.filter(e => e.cut); ok('#2172 a hush with no screen change logs the cut as tap', cu.length === 1 && cu[0].by === 'tap', JSON.stringify(c)); }
    await ctx.close(); }
  // #1074 per clip: id, expected and real length, replays, wait; the parent's "bad voice" button marks only the tapped words (synthetic text only)
  { const { ctx, p } = await open('https://oren.test');
    await p.waitForFunction(() => window.__gv && window.__gv.ok, null, { timeout: 8000 });
    await p.evaluate(() => { window.__fast = false; });
    const T1 = 'כֶּלֶב גָּדוֹל רָץ', T2 = 'חָתוּל קָטָן';
    ok('#1074 no clip yet: nothing to mark', await p.evaluate(() => !window.__clip.last));
    // #2375 wait for each clip's event before the next line (fixed sleeps lost a clip under a loaded full run)
    const nClips = n => p.waitForFunction(n => window.__EV.buf.filter(e => e.k === 'clip').length >= n, n, { timeout: 5000 }).catch(() => {});
    await speak(p, T1); await nClips(1); await speak(p, T1); await nClips(2); await speak(p, T2); await nClips(3); await sleep(100);
    const cl = await p.evaluate(() => window.__EV.buf.filter(e => e.k === 'clip').map(e => ({ ...e })));
    ok('#1074 every played clip logs one clip event', cl.length === 3, JSON.stringify(cl));
    ok('#1074 a clip event has id, expected and real length, wait and replays', cl.every(e => e.sn && typeof e.exp === 'number' && typeof e.real === 'number' && e.real >= 0 && typeof e.wait === 'number' && e.wait >= 0 && typeof e.rep === 'number'), JSON.stringify(cl));
    ok('#1074 the same clip played again: same id, replay count 0 then 1; another clip has its own id', cl[0].sn === cl[1].sn && cl[0].rep === 0 && cl[1].rep === 1 && cl[2].sn !== cl[0].sn && cl[2].rep === 0, JSON.stringify(cl));
    ok('#1074 the clip event carries no text (only the id)', cl.every(e => Object.entries(e).every(([k, v]) => typeof v === 'number' || ['s', 'k', 'sn', 'gv'].includes(k))), JSON.stringify(cl));
    ok('#1074 the last clip is remembered for the parent button', await p.evaluate(t => window.__clip.last.t === t, T2));
    const sent = []; p.on('request', r => { if (/\/api\/tts\/listen\/marks/.test(r.url())) sent.push(JSON.parse(r.postData() || '[]')); });
    await p.evaluate(() => window.TAL.parentPanel('voice')); await sleep(300);
    await p.evaluate(() => document.querySelectorAll('#sPar details').forEach(d => { d.open = true; })); await sleep(200);
    const btn = p.locator('#sPar button', { hasText: 'הקול האחרון לא נשמע טוב' }); ok('#1074 the parent voice section has the bad-voice button', await btn.count() === 1);
    await btn.click(); await sleep(150);
    const words = await p.locator('#sPar .vword').allTextContents();
    ok('#1074 the last clip is shown word by word', words.join(' ') === T2, JSON.stringify(words));
    await p.locator('#sPar .vword').nth(1).click();
    await p.locator('#sPar .vbad button', { hasText: 'שליחה' }).click(); await sleep(300);
    ok('#1074 only the tapped word is marked bad (same marks as the listen round)', sent.length === 1 && sent[0].length === 1 && sent[0][0].ok === false && sent[0][0].t === T2 && JSON.stringify(sent[0][0].w) === JSON.stringify(['קָטָן']), JSON.stringify(sent));
    // #1000 a sentence with the parent's own word (invented here): the parent sees the word as it is, the sent mark has ▫ instead of it
    const OW = 'נִמְרוֹדוֹן', T3 = 'יֵשׁ לִי ' + OW + '.';
    await p.evaluate(w => { const s = window.OREN.realSave; s.set = s.set || {}; s.set.words = { p: w }; window.OREN.persist(); window.OREN.showMap(); }, OW);
    await speak(p, T3); await sleep(400);
    await p.evaluate(() => window.TAL.parentPanel('voice')); await sleep(300);
    await p.evaluate(() => document.querySelectorAll('#sPar details').forEach(d => { d.open = true; })); await sleep(200);
    await p.locator('#sPar button', { hasText: 'הקול האחרון לא נשמע טוב' }).click(); await sleep(150);
    const w3 = await p.locator('#sPar .vword').allTextContents();
    ok('#1000 bad voice: the parent sees his own word as it is on this device', w3.includes(OW), JSON.stringify(w3));
    await p.locator('#sPar .vword', { hasText: OW }).click();
    await p.locator('#sPar .vbad button', { hasText: 'שליחה' }).click(); await sleep(300);
    const m3 = JSON.stringify(sent[1] || null), bare = x => x.replace(/[֑-ׇ]/g, '');
    ok('#1000 bad voice: the sent mark has ▫ for the parent\'s word, in the sentence and in the tapped words', sent.length === 2 && !m3.includes(OW) && !bare(m3).includes(bare(OW)) && /^יֵשׁ לִי ▫\.?$/.test(sent[1][0].t) && JSON.stringify(sent[1][0].w) === '["▫"]', m3);
    // #6117 the request fails (offline) or answers 500: a visible line, the form and the picked word stay, and send works again
    await p.locator('#sPar button', { hasText: 'הקול האחרון לא נשמע טוב' }).click(); await sleep(150);
    await p.locator('#sPar .vword').first().click();
    let mode = 'offline'; const marks = /\/api\/tts\/listen\/marks/, sendB = p.locator('#sPar .vbad button', { hasText: 'שליחה' });
    await p.route(marks, r => mode === 'offline' ? r.abort() : r.fulfill({ status: mode === '500' ? 500 : 200, body: '{}' }));
    for (mode of ['offline', '500']) { const n = sent.length; await sendB.click({ timeout: 3000 }).catch(() => {}); await sleep(300);
      const f = { sent: sent.length - n, line: await p.locator('#sPar .vbad .pnote', { hasText: 'לא הצלחנו לשלוח. אפשר לנסות שוב.' }).filter({ visible: true }).count(), on: await p.locator('#sPar .vbad .vword.on').count(), can: await sendB.count() === 1 && await sendB.isEnabled() };
      ok('#6117 bad voice, ' + mode + ': one failure line, the form with the picked word stays, send is on again', f.sent === 1 && f.line === 1 && f.on === 1 && f.can, JSON.stringify(f)); }
    // #6419 a device without the parent key: the message has a link to the listening page
    mode = '401'; await p.unroute(marks); await p.route(marks, r => r.fulfill({ status: mode === '401' ? 401 : 200, body: '{}' })); await sendB.click({ timeout: 3000 }).catch(() => {}); await sleep(300);
    const link = p.locator('#sPar .vbad .pnote a[href="/api/tts/listen"]').filter({ visible: true });
    ok('#6419 bad voice, no parent key: the message links to the listening page (opens beside the game)', await link.count() === 1 && await link.getAttribute('target') === '_blank' && (await link.textContent()).includes('דף ההאזנה'), await p.locator('#sPar .vbad').innerHTML());
    mode = 'ok'; const n6 = sent.length; await sendB.click({ timeout: 3000 }).catch(() => {}); await sleep(300);
    const box6 = await p.locator('#sPar .vbad').textContent();
    ok('#6117 bad voice: sending again after a failure works, the form closes with the thanks line', sent.length === n6 + 1 && sent[n6][0].w.length === 1 && box6.includes('נשלח, תודה') && !box6.includes('לא הצלחנו') && await p.locator('#sPar .vword').count() === 0, box6);
    await p.unroute(marks);
    // #1444 the audio log says what kind of line it was and which mission asked for it; a line that is dropped or cut is an event too (synthetic text only)
    const K = await p.evaluate(async () => { const O = window.OREN, sl = ms => new Promise(r => setTimeout(r, ms)), t0 = Date.now(); O.showMap(); window.__fast = false; window.__noAuto = true; await sl(50);
      O.evMission('t-ask'); O.hush(); O.sayAs('q', () => O.say('שְׁאֵלָה רִאשׁוֹנָה')); await sl(300);
      O.later(200, () => O.say('בְּחִירָה'), 'choice'); O.setScreen('sTal', 'valley', O.showMap); await sl(400);
      O.say('אטאטון אִטִּי'); O.say('מְחַכֶּה'); await sl(80); O.hush(); await sl(50); O.showMap(); window.__noAuto = false;
      return O.evBuf().filter(e => e.t >= t0 && e.k === 'au').map(e => ({ ev: e.ev, why: e.why, lk: e.lk, am: e.am, m: e.m })); });
    ok('#1444 a line that plays: its kind and the mission that asked for it are on the audio event', K.some(e => e.ev === 'play' && e.lk === 'q' && e.am === 't-ask'), JSON.stringify(K));
    ok('#1444 a line asked with O.later, the screen changed before it was due: not played, one drop event with its kind and asker', K.some(e => e.ev === 'drop' && e.why === 'left' && e.lk === 'choice' && e.am === 't-ask') && !K.some(e => e.ev === 'play' && e.lk === 'choice'), JSON.stringify(K));
    ok('#1444 hush: the line being said is one cut event, a waiting line one drop event', K.some(e => e.ev === 'cut' && e.lk === 'now' && e.am === 't-ask') && K.some(e => e.ev === 'drop' && e.why === 'hush' && e.lk === 'now'), JSON.stringify(K));
    // #1925 a cancelled line, every sentence part's end, and the story lead line's own id (synthetic text only)
    const J = await p.evaluate(async () => { const O = window.OREN, sl = ms => new Promise(r => setTimeout(r, ms)), t0 = Date.now();
      const H = s => { let h = 5381; s = String(s); for (let i = 0; i < s.length; i++) h = (h * 33 + s.charCodeAt(i)) >>> 0; return h.toString(36); };
      O.showMap(); window.__fast = false; window.__noAuto = true; O.hush(); await sl(50);
      const LEAD = 'ארכרך פְּתִיחָה לְבַדָּהּ', SCR = 'שְׁאֵלָה שֶׁל הַמָּסָךְ';
      O.sayAs('lead', () => O.say(LEAD + ' ' + SCR), undefined, LEAD); await sl(300);
      O.hush(); await sl(30);
      O.say('חֵלֶק רִאשׁוֹן.\u2063חֵלֶק שֵׁנִי.\u2063חֵלֶק שְׁלִישִׁי.'); await sl(700); O.hush(); await sl(30);
      return { ev: O.evBuf().filter(e => e.t >= t0 && e.k === 'au'), lead: H(LEAD), joined: H(LEAD + ' ' + SCR) }; });
    const ends = J.ev.filter(e => e.ev === 'end' && e.src === 'google');
    ok('#1925 every sentence part gives its own end event (3 parts, 3 ends, each with its part number)', [0, 1, 2].every(i => ends.some(e => e.pt === i && e.sn)), JSON.stringify(ends));
    ok('#1925 a cancelled line is one cut event with its reason', J.ev.some(e => e.ev === 'cut' && e.why === 'hush') && J.ev.every(e => e.ev !== 'cut' || e.why), JSON.stringify(J.ev.filter(e => e.ev === 'cut')));
    const pl = J.ev.filter(e => e.lk === 'lead');
    ok('#1925 the story lead line has its own id (ld), the hash of the lead only, not of the screen text', pl.length > 0 && pl.every(e => e.ld === J.lead) && J.lead !== J.joined, JSON.stringify(pl));
    // #1925 the stale path: a clip that had started playing, then the screen changed WITHOUT hush (the line is old), and the clip fires 'playing' again (a stall that resumes) -> dropped: exactly one cut event, why 'old', with its sn
    const S = await p.evaluate(async () => { const O = window.OREN, sl = ms => new Promise(r => setTimeout(r, ms)), t0 = Date.now();
      O.showMap(); window.__fast = false; window.__noAuto = true; O.hush(); await sl(50);
      O.sayAs('q', () => O.say('ארכרך שְׁאֵלָה יְשָׁנָה')); await sl(250);
      const a = window.__au; window.__sq.scr++; a.onplaying && a.onplaying(); await sl(100);
      const ev = O.evBuf().filter(e => e.t >= t0 && e.k === 'au'); O.hush(); await sl(30);
      return { ev, sn: (ev.find(e => e.ev === 'play') || {}).sn }; });
    const old = S.ev.filter(e => e.ev === 'cut');
    ok('#1925 a clip that started and then went stale (no hush) gives exactly one cut event, why old, with its sn', S.sn && old.length === 1 && old[0].why === 'old' && old[0].sn === S.sn && old[0].lk === 'q', JSON.stringify(S.ev));
    await ctx.close(); }
  await b.close();
  // #396: no code starts the browser's own speech directly; only browserSay (the offline fallback) may, once
  const VS = require('./voicescan');
  const real = VS.scan(VS.gameSources());
  ok('#396 no direct browser speech in the game code', real.hits.length === 0, real.hits.join(' | '));
  ok('#396 the one fallback (browserSay) starts the browser voice exactly once', !!real.fallback && real.fallback.utter === 1 && real.fallback.speak === 1, JSON.stringify(real.fallback));
  // the checker itself catches a planted direct call (in a pack file and in the core), and lets the allowed uses through
  const src = VS.gameSources();
  const planted = VS.scan({ ...src, 'x.js': 'cancel();\nconst u=new SpeechSynthesisUtterance("שלום");speechSynthesis.speak(u);' });
  ok('#396 checker: a planted direct call in a .js file fails', planted.hits.length === 1 && planted.hits[0].startsWith('x.js:2'), planted.hits.join(' | '));
  const core2 = VS.scan({ 'index.html': src['index.html'].replace('function say(', 'function sneak(){window.speechSynthesis.speak(0);}\nfunction say(') });
  ok('#396 checker: a planted call in the core of index.html fails', core2.hits.length === 1, core2.hits.join(' | '));
  const brk = VS.scan({ 'b.js': "window['speechSynthesis']['speak'](u);" });
  ok('#396 checker: bracket access speechSynthesis[\'speak\'](...) fails', brk.hits.length === 1, brk.hits.join(' | '));
  const fine = VS.scan({ 'y.js': 'speechSynthesis.cancel();speechSynthesis.getVoices();const s=speechSynthesis.speaking;const o=ss.speak.bind(ss);TTS.ns.speak(t,{});' });
  ok('#396 checker: cancel / getVoices / speaking / .speak.bind / the Claude voice are allowed', fine.hits.length === 0, fine.hits.join(' | '));
  // #397 all speech goes through the queue: nothing outside it starts a voice (Google audio, browser voice, Claude voice)
  const by = VS.bypass(src);
  ok('#397 every voice is started by the speech queue only (no screen calls googleSay / browserSay / TTS.ns.speak)', by.length === 0, by.join(' | '));
  const by2 = VS.bypass({ ...src, 'z.js': 'O.say(t);\nbrowserSay(t,"he");' });
  ok('#397 checker: a planted call that skips the queue fails', by2.length === 1 && by2[0].startsWith('z.js:2'), by2.join(' | '));
  // voice-map.md names every file that speaks or stops the voice
  const map = fs.readFileSync(require('path').join(__dirname, '..', 'docs', 'voice-map.md'), 'utf8');
  const speakers = Object.entries(src).filter(([f, t]) => f !== 'gaps-math.js' && /speechSynthesis|new Audio\(|\/api\/tts|\bsay\(|\.say\(|sayNow/.test(f === 'index.html' ? VS.core(t) : t)).map(([f]) => f);
  const missing = speakers.filter(f => !map.includes('`' + f + ':') && !map.includes('`' + f + '`'));
  ok('#396 voice-map.md names every file that speaks', missing.length === 0, missing.join(' '));
  L.finish('voice-stats', res);
})().catch(e => { console.log('FAIL crashed — ' + e.message + ' at ' + ((e.stack || '').split('\n').find(l => /voice-stats\.test/.test(l)) || '?').trim().replace(/^at /, '')); console.log('RESULT voice-stats 0 1'); process.exitCode = 1; });
