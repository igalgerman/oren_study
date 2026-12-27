// #3302 UX audit slice: the parent's listening page (/api/tts/listen, the LISTEN page of cf/tools/make_worker.py).
// Walks every screen (pick the version, how does it sound, which word is bad, finished, load error) and fails with the list of screens that break a rule:
// 1. a play button plays the clip of the item on screen  2. leaving and reopening loses no vote or mark and continues where the parent stopped
// 3. the screen says in plain Hebrew what to do next  4. every button and tappable word is at least 44 px high (phone).
// Synthetic data only (#786): made-up words, no play data, no kid name. (Named listenpage: the suite "listen" is the kid-side listen-first test.)
const fs = require('fs'), path = require('path'); const L = require('./lib'); const { chromium } = require('playwright'); const sleep = L.sleep;
const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
const src = fs.readFileSync(path.join(L.ROOT, 'cf/tools/make_worker.py'), 'utf8');
const a0 = src.indexOf("LISTEN=r'''") + 11; const PAGE = src.slice(a0, src.indexOf("'''", a0));
const ORIGIN = 'http://listen.test';
const DATA = { sid: 'S1', choose: [{ w: 'בדיקה', s: 'זו בדיקה קטנה', vars: ['בדיקה', 'בדיקא'] }, { w: 'ניסוי', s: 'זה ניסוי קטן', vars: ['ניסוי', 'ניסוּי'] }], sample: [{ t: 'משפט ראשון לבדיקה', v: 'he-IL-Chirp3-HD-Kore', r: 0.9 }, { t: 'משפט שני לבדיקה', v: 'he-IL-Chirp3-HD-Kore', r: 0.9 }, { t: 'משפט שלישי', v: 'he-IL-Chirp3-HD-Kore', r: 0.9 }] };
(async () => {
  const b = await chromium.launch(); const errs = []; const bad = {};   // screen name -> [broken rules]
  const flag = (screen, rule) => { (bad[screen] = bad[screen] || []).push(rule); };
  // a fake server that remembers the votes and the marks, like the worker does
  const srv = { votes: {}, marks: [], fail: false };
  const ctx = await b.newContext(L.VIEWPORT);
  await ctx.addInitScript(() => { window.__played = []; Math.random = () => 0.5; window.Audio = class { constructor(u) { this.u = u; } play() { window.__played.push(this.u); setTimeout(() => this.onended && this.onended(), 20); /* #5762 'good' opens when the clip ended */ return Promise.resolve(); } pause() {} };
    navigator.sendBeacon = (u, d) => { fetch(u, { method: 'POST', body: d, keepalive: true }); return true; }; });
  await ctx.route(ORIGIN + '/**', async r => { const u = new URL(r.request().url()), p = u.pathname;
    if (p === '/api/tts/listen') return r.fulfill({ contentType: 'text/html; charset=utf-8', body: PAGE });
    if (p === '/api/tts/listen/data') return srv.fail ? r.fulfill({ status: 500, body: 'x' }) : r.fulfill({ contentType: 'application/json', body: JSON.stringify({ ...DATA, votes: srv.votes }) });
    if (p === '/api/tts/listen/vote') { const o = JSON.parse(r.request().postData()); srv.votes[o.w] = o; return r.fulfill({ body: '{}' }); }
    if (p === '/api/tts/listen/marks') { srv.marks.push(...JSON.parse(r.request().postData())); return r.fulfill({ body: '{}' }); }
    if (p === '/api/tts/candidate') return r.fulfill({ status: 404, body: '' });   // #5762 no recording waits for review
    return r.fulfill({ body: '' }); });
  const p = await ctx.newPage(); p.on('pageerror', e => errs.push(e.message));
  const text = () => p.evaluate(() => document.getElementById('m').innerText);
  const played = () => p.evaluate(() => window.__played.slice());
  const open = async () => { await p.goto(ORIGIN + '/api/tts/listen'); await p.waitForSelector('#m button, #m .done, #m:not(:has(*))', { timeout: 3000 }).catch(() => {}); await sleep(250); };
  const click = async sel => { await p.locator(sel).first().click(); await sleep(250); };
  // rule 4: size of every tappable thing on the screen (phone)
  const sizes = screen => p.evaluate(() => [...document.querySelectorAll('#m button, #m .w, #m textarea')].filter(e => e.offsetParent !== null).map(e => [e.id || e.className || e.tagName, Math.round(e.getBoundingClientRect().height)]))
    .then(a => { if (L.variant === 'phone') a.filter(x => x[1] < 44).forEach(x => flag(screen, 'tap target under 44 px: ' + x[0] + ' (' + x[1] + ' px)')); });
  const next = (screen, re) => text().then(t => { if (!re.test(t)) flag(screen, 'no plain Hebrew next step (expected ' + re + ')'); });

  // ---- screen: load error
  srv.fail = true; await open();
  await next('load error', /לרענן|לנסות שוב|נסו/); await sizes('load error'); srv.fail = false;

  // ---- screen: pick the right version (word 1)
  await open(); const S1 = 'pick the version';
  await next(S1, /איזו גרסה נשמעת נכון/); await sizes(S1);
  const tryu = t => '/api/tts/try?t=' + encodeURIComponent(t) + '&v=he-IL-Chirp3-HD-Kore&r=0.9';
  for (let i = 0; i < 2; i++) { await p.locator('.play').nth(i).click(); await sleep(100); const last = (await played()).pop() || '';
    const want = tryu('זו בדיקה קטנה'.replace('בדיקה', DATA.choose[0].vars[i])); if (last !== want) flag(S1, 'play button ' + i + ' plays ' + decodeURIComponent(last) + ', not the clip of version ' + i); }
  // a vote on word 1 is kept when the page is left and reopened; the page continues with word 2
  await click('.pick'); await sleep(200);
  ok('word 1 vote reached the server', !!srv.votes['בדיקה'] && srv.votes['בדיקה'].v === 'בדיקה', JSON.stringify(srv.votes));
  await p.goto('about:blank'); await open();
  if (!/מילה 2 מתוך 1\b|ניסוי/.test(await text()) && !(await text()).includes('ניסוי')) flag('resume', 'after leaving and reopening the page does not continue at word 2');
  if ((await text()).includes('זו בדיקה קטנה')) flag('resume', 'a voted word comes back after reopening');
  // vote word 2 with "no version": then the sentence checks start
  await click('#none'); await sleep(200);
  ok('word 2 vote reached the server', 'ניסוי' in srv.votes, JSON.stringify(Object.keys(srv.votes)));

  // ---- screen: how does it sound (sentence 1)
  const S2 = 'how does it sound'; await next(S2, /איך זה נשמע/); await sizes(S2);
  await p.locator('#pl').click(); await sleep(100);
  if ((await played()).pop() !== '/api/tts?t=' + encodeURIComponent(DATA.sample[0].t) + '&v=he-IL-Chirp3-HD-Kore&r=0.9&fresh=S1') flag(S2, 'the play button does not play the sentence on screen');
  // ---- screen: which word is bad
  await click('#b'); const S3 = 'which word is bad';
  await next(S3, /איזו מילה לא טובה/); await sizes(S3);
  await p.locator('.w').first().click(); await sleep(100);
  await p.locator('#pl').click(); await sleep(100);
  if ((await played()).pop() !== '/api/tts?t=' + encodeURIComponent(DATA.sample[0].t) + '&v=he-IL-Chirp3-HD-Kore&r=0.9&fresh=S1') flag(S3, 'the play button does not play the sentence on screen');
  await click('#nx'); await sleep(200);
  // sentence 2 is marked good, then the page is left right away: mark 1 and 2 must not be lost, the page continues at sentence 3
  await p.locator('#g').click(); await sleep(300);
  await p.evaluate(() => dispatchEvent(new Event('pagehide'))); await sleep(500);   // the browser's "leaving" signal (a real unload cannot be seen by the fake server)
  await p.goto('about:blank');
  if (srv.marks.length !== 2) flag('resume', 'marks reached the server: ' + srv.marks.length + ' of 2 after leaving the page');
  else if (!(srv.marks[0].ok === false && srv.marks[0].w.length === 1 && srv.marks[1].ok === true)) flag('resume', 'a mark arrived changed: ' + JSON.stringify(srv.marks));
  await open(); const t3 = await text();
  if (!t3.includes(DATA.sample[2].t) || t3.includes(DATA.sample[0].t) || t3.includes(DATA.sample[1].t)) flag('resume', 'after reopening it does not continue at sentence 3');
  // ---- screen: finished
  await p.locator('#pl').click(); await sleep(100);   // #5762 reopened, nothing auto-played: listen, then 'good' opens
  await p.locator('#g').click(); await sleep(300); const S4 = 'finished';
  await next(S4, /סיימת/); await next(S4, /אפשר לסגור/); await sizes(S4);

  // ---- report
  const screens = Object.keys(bad);
  ok('every screen of the listening page follows the rules', !screens.length, screens.map(s => s + ': ' + bad[s].join('; ')).join(' || '));
  ok('no page errors', !errs.length, errs.join(' | '));
  await b.close(); L.finish('listenpage', res);
})().catch(e => { console.error(e); process.exit(1); });
