// #1818 "the kid game shows English instead of Hebrew": an automatic walk over EVERY screen the kid can open (home, other-day, the city hub, every group,
// every building, every activity with a few answers, the world levels, the arcade, the parent panel is left out: it is parent text).
// Two rules on each screen (tests/walk.js, #745; the failure line lists every screen that breaks a rule):
//   text   no visible kid text without a Hebrew letter ("en-text"), except a lesson that teaches an English word (the building 'eng', the scene 'en-day',
//          anything inside .ltr / .bigw / .en: the English word itself) and pure symbols / numbers / chess squares (a1..h8) / keyboard keys
//   voice  every clip with the Hebrew game voice (he-IL-Chirp3-HD-Kore) is a line with a Hebrew letter or digit; the English voice (en-US) only speaks
//          inside an English lesson. Wrong way round = "voice reads Hebrew in English" or the other way
// Runs in an English browser (locale en-US, Accept-Language en-US): the owner sees the English on his PC. Registered as desktop.
// Usage (CI / cloud session): node tests/hebrew-only.test.js [desktop|phone]
const L = require('./lib');
const W = require('./walk');
const fs = require('fs');
const { chromium } = require('playwright');
const sleep = L.sleep, ORIGIN = 'https://oren.test';
const HTML = fs.readFileSync(L.PAGE, 'utf8');
const INIT = () => {
  try { localStorage.clear(); } catch (e) {}
  let seed = 1818; Math.random = () => { seed = (seed * 1103515245 + 12345) % 2147483648; return seed / 2147483648; };
  window.__clips = [];
  window.Audio = function (url) {
    const a = this; a.src = url; a.paused = true; a.ended = false; a.error = null;
    if (/^\/api\/tts\?/.test(url || '')) { const q = new URLSearchParams(url.split('?')[1]); window.__clips.push({ t: q.get('t') || '', v: q.get('v') || '' }); }
    a.pause = () => { a.paused = true; a.stop = true; };
    a.play = () => { setTimeout(() => { if (a.stop) return; a.paused = false; a.onplay && a.onplay(); a.onplaying && a.onplaying();
      setTimeout(() => { if (a.paused) return; a.paused = true; a.ended = true; a.onended && a.onended(); }, 5); }, 5); return Promise.resolve(); };
  };
};
// kid text without any Hebrew letter: visible leaf text, aria-label, title, placeholder, alt. Returns the list of strings.
const SCAN = () => {
  const out = [], vis = e => { for (let x = e; x && x !== document.body; x = x.parentElement) { const s = getComputedStyle(x); if (s.display === 'none' || s.visibility === 'hidden') return false; if (x.hidden) return false; }
    return e.getClientRects().length > 0; };
  const okEl = e => !!e.closest('.ltr,.bigw,.en,[lang=en],[dir=ltr],.kb,.kk,svg,#bver,.edgehint');   // the English word itself, the keyboard, the build id
  const sym = t => !/[A-Za-z]{2}/.test(t) || /^[a-h][1-8]$/i.test(t.trim());
  document.querySelectorAll('body *').forEach(e => {
    if (['SCRIPT', 'STYLE', 'CANVAS'].includes(e.tagName) || !vis(e) || okEl(e)) return;
    const t = [...e.childNodes].filter(n => n.nodeType === 3).map(n => n.nodeValue.trim()).join(' ').trim();
    if (t && !/[א-ת]/.test(t) && !sym(t)) out.push(t.slice(0, 50));
    for (const a of ['aria-label', 'title', 'placeholder', 'alt']) { const v = e.getAttribute(a); if (v && !/[א-ת]/.test(v) && !sym(v)) out.push(a + ': ' + v.slice(0, 50)); }
  });
  return out;
};
const clean = t => String(t).replace(/<[^>]+>/g, ' ');
(async () => {
  const res = [];
  // the rule itself, on made-up input (no browser): the scan finds English text and ignores the allowed kinds
  {
    const b0 = await chromium.launch(); const p0 = await (await b0.newContext()).newPage();
    await p0.setContent('<body><div id=a>Hello world</div><div class=ltr>apple</div><div>שלום</div><div>3 + 4</div><div>e4</div><button aria-label="Close menu"></button><div style="display:none">Hidden text</div></body>');
    const f = await p0.evaluate(SCAN); await b0.close();
    res.push((f.join('|') === 'Hello world|aria-label: Close menu' ? 'PASS ' : 'FAIL ') + 'the English-text rule finds English, ignores the English word, symbols, squares and hidden text — ' + f.join('|'));
  }
  const b = await chromium.launch();
  // the owner's PC opens the game in an English browser: en-US locale + Accept-Language, every screen must still be Hebrew (owner's added acceptance point)
  const ctx = await b.newContext({ ...L.VIEWPORT, locale: 'en-US', extraHTTPHeaders: { 'Accept-Language': 'en-US,en;q=0.9' }, serviceWorkers: 'block' });
  await ctx.addInitScript(INIT);
  await ctx.route('**/*', r => {
    const u = new URL(r.request().url());
    if (u.origin !== ORIGIN) return r.fulfill({ status: 404, body: '' });
    if (u.pathname === '/') return r.fulfill({ status: 200, contentType: 'text/html; charset=utf-8', body: HTML });
    if (u.pathname === '/api/tts/status') return r.fulfill({ status: 200, contentType: 'application/json', body: '{"ok":true,"ver":3}' });
    if (u.pathname.startsWith('/api/')) return r.fulfill({ status: 200, contentType: 'application/json', body: '{"ok":true}' });
    return r.fulfill({ status: 404, body: '' });
  });
  const p = await ctx.newPage(); p.on('dialog', d => d.dismiss());
  await p.goto(ORIGIN + '/'); await L.noCoach(p);
  await p.waitForFunction(() => window.__gv && window.__gv.ok, null, { timeout: 10000 });
  await p.evaluate(() => { const O = window.OREN, T = window.TAL; O.save.story.intro = 1; O.save.gems = 120; T.S().prof = { an: 'dragon', col: '#8e6fd1', love: 'code' }; });
  const EN_IDS = id => /^(eng|en-)/.test(id);   // the English lessons (building 'eng', the day scene 'en-day', eng-* activities)
  const engBld = await p.evaluate(() => window.TAL.BUILD.filter(b => b.id === 'eng').flatMap(b => b.acts.map(a => a.id)));
  const isEnLesson = id => EN_IDS(id) || engBld.includes(id);
  const ids = await p.evaluate(() => Object.keys(window.TAL.ACT));
  const screens = ['home', 'other-day', 'hub', ...[0, 1, 2, 3].map(g => 'group-' + g), ...ids.map(i => 'act:' + i)];
  const open = async s => {
    await p.evaluate(() => { window.OREN.hush(); document.querySelector('#ov').hidden = true; });
    const f = {
      home: `window.OREN.showMap()`, 'other-day': `window.TAL.otherDay()`, hub: `window.TAL.openHub()`,
    }[s] || (s.startsWith('group-') ? `window.TAL.openGroup(window.TAL.GROUPS[${s.slice(6)}])` : `window.TAL.ACT['${s.slice(4)}'].run(()=>{})`);
    await p.evaluate(f); await sleep(380);
    if (s.startsWith('act:')) for (let k = 0; k < 3; k++) {   // a few answers: the right one when it is a quiz, else any big button
      await p.evaluate(() => { const q = window.__quiz; if (q && q.wrap.isConnected) { const c = q.wrap.querySelector('.chs'); if (c && c.children[q.ans]) { c.children[q.ans].click(); return; } }
        const bt = [...document.querySelectorAll('#sTal .bigbtn,#sTal .chb,#sTal .actc')].filter(x => !x.disabled && x.offsetParent); if (bt.length) bt[0].click(); }).catch(() => {});
      await sleep(120); }
  };
  const seen = {}, textBad = { total: 0, broken: [] }, voiceBad = { total: 0, broken: [] };
  const w = await W.walkScreens(screens, async s => { const n0 = await p.evaluate(() => window.__clips.length); await open(s); seen[s] = n0; }, async s => {
    const id = s.startsWith('act:') ? s.slice(4) : '', en = isEnLesson(id);
    textBad.total++; voiceBad.total++;
    const txt = en ? [] : await p.evaluate(SCAN);
    if (txt.length) textBad.broken.push(s + ': ' + [...new Set(txt)].slice(0, 3).join(' / '));
    const clips = await p.evaluate(n => window.__clips.slice(n), seen[s]);
    const bad = clips.filter(c => /^he-/.test(c.v) ? !/[א-ת0-9]/.test(clean(c.t)) : !en);
    if (bad.length) voiceBad.broken.push(s + ': ' + bad.slice(0, 2).map(c => c.v.slice(0, 5) + ' "' + clean(c.t).slice(0, 30) + '"').join(' / '));
    return true;
  });
  res.push(W.walkLine('every screen opens (walk ran)', { total: w.total, broken: w.broken }));
  res.push(W.walkLine('#1818 no kid text without Hebrew letters (English lessons excepted)', textBad));
  res.push(W.walkLine('#1818 Hebrew voice speaks only Hebrew lines, English voice only inside an English lesson', voiceBad));
  // #1818 the browser must never translate the Hebrew game into English by itself (Chrome / Edge offer "translate this page" on a Hebrew page when the
  // device language is English, and one tap on "always translate Hebrew" turns EVERY screen English, the voice stays Hebrew). Both the running page and the
  // built website page say translate=no, so no browser offers it.
  {
    const live = await p.evaluate(() => ({ nav: navigator.language, tr: document.documentElement.translate, meta: !!document.querySelector('meta[name=google][content=notranslate]'), lang: document.documentElement.lang }));
    res.push((live.tr === false && live.meta && live.lang === 'he' && /^en/.test(live.nav) ? 'PASS ' : 'FAIL ') + '#1818 the running page is lang=he, translate=no and has the notranslate meta — ' + JSON.stringify(live));
    const site = fs.readFileSync(require('path').join(L.ROOT, 'cf', 'public', 'index.html'), 'utf8').slice(0, 3000);
    res.push((/<html[^>]*lang="he"[^>]*translate="no"|<html[^>]*translate="no"[^>]*lang="he"/.test(site) && /<meta name="google" content="notranslate">/.test(site) ? 'PASS ' : 'FAIL ') + '#1818 the website page (cf/public/index.html) is translate="no" with the notranslate meta');
  }
  await b.close();
  L.finish('hebrew-only', res);
})();
