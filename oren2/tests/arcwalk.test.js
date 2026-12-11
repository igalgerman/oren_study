// #3299 (UX audit #656 slice): walk EVERY arcade screen (the hall + each cabinet's first screen) for the four rules that must hold on every screen:
// voice (the screen has a line to read aloud and a visible read-aloud button), back/forward (a visible, tappable back that returns to the hall, the hall's back leaves the arcade;
// forward is hidden or works), help (the rule line / the instruction is on screen, in Hebrew with nikud, so the kid can see and replay it), button size (every visible tap target >= 44 px on phone and desktop).
// Synthetic fixtures only: a fresh save, the dummy name. Run as: node tests/arcwalk.test.js [phone|desktop] (L.VIEWPORT picks the size).
const W = require('./walk'); const L = require('./lib'); const { chromium } = require('playwright');
const NIK = /[ְ-ׇּׁׂ]/, HEB = /[א-ת]/;
(async () => {
  const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
  const b = await chromium.launch(); const ctx = await b.newContext(L.VIEWPORT);
  await ctx.addInitScript(() => { try { localStorage.clear(); } catch (e) {} window.__fast = true; window.__noFamily = true; });
  const p = await ctx.newPage(); const errs = []; p.on('pageerror', e => errs.push(e.message)); p.on('dialog', d => d.dismiss());
  await p.goto(L.URL); await L.noCoach(p); await L.sleep(300);
  const hall = async () => { await p.evaluate(() => { const ov = document.querySelector('#ov'); if (ov) ov.hidden = true; window.OREN.save.story.intro = 1; window.TAL.S().prof = { an: 'cat', col: '#3a8fc4', love: 'art' }; window.TAL_arcade(() => window.OREN.showMap()); }); await L.sleep(250); };
  await hall();
  const n = await p.locator('.cab').count();
  const names = await p.evaluate(() => [...document.querySelectorAll('.cab b')].map(e => e.textContent));
  ok('the hall lists its cabinets (13 at the moment of writing; a new one joins the walk by itself)', n >= 13, String(n));
  const ids = ['hall', ...names.map((t, i) => 'cab' + i + ' ' + t)];
  const open = async id => {
    await hall(); if (id === 'hall') return;
    await p.locator('.cab').nth(+/^cab(\d+)/.exec(id)[1]).click(); await L.sleep(500);
    // a game opens with a countdown; an instruction screen: leave it as it is (the first screen is what the kid sees)
  };
  const vis = e => { if (!e || e.hidden || getComputedStyle(e).visibility === 'hidden') return false; const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  // voice: something to read aloud, and the read-aloud button is there and tappable
  const wVoice = await W.walkScreens(ids, open, async id => p.evaluate(() => {
    const t = (window.OREN.sayNow || '').trim(), s = document.getElementById('btnSay'); const r = s && s.getBoundingClientRect();
    const rule = document.querySelector('#sTal .rule'); const spoken = t || (rule && rule.textContent.trim());
    if (!spoken) return 'nothing to read aloud (sayNow empty, no rule line)';
    if (!s || s.hidden || getComputedStyle(s).visibility === 'hidden' || !r.width) return 'read-aloud button not visible';
    return true; }));
  res.push(W.walkLine('voice: every arcade screen has a line to read aloud and a visible read-aloud button', wVoice));
  // back / forward: back visible and not covered; pressing it from a game lands in the hall, from the hall leaves the arcade; forward hidden or visible+labelled
  const wBack = await W.walkScreens(ids, open, async id => {
    const st = await p.evaluate(() => { const e = document.getElementById('btnBack'); const v = e && !e.hidden && getComputedStyle(e).visibility !== 'hidden'; const r = e.getBoundingClientRect();
      const t = v && r.width ? document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2) : null; const f = document.getElementById('btnFwd');
      return { shown: !!(t && (t === e || e.contains(t))), lab: (e.getAttribute('aria-label') || '').trim(), fwdBad: f && getComputedStyle(f).visibility !== 'hidden' && !(f.getAttribute('aria-label') || '').trim() }; });
    if (!st.shown) return 'back button hidden or covered'; if (!st.lab) return 'back has no label'; if (st.fwdBad) return 'forward visible without a label';
    await p.locator('#btnBack').click(); await L.sleep(450);
    const inHall = await p.evaluate(() => !!document.querySelector('#sTal .cabs') && !document.querySelector('#sTal').hidden);
    if (id === 'hall') return inHall ? 'back from the hall stays in the hall' : true;
    return inHall ? true : 'back does not return to the hall';
  });
  res.push(W.walkLine('back/forward: every arcade screen has a visible, labelled back that goes one step up', wBack));
  // help: the instruction is on screen (the rule line, or the hall's choices named) in Hebrew with nikud
  const wHelp = await W.walkScreens(ids, open, async id => p.evaluate(() => {
    const sc = document.querySelector('#sTal'); const rule = sc.querySelector('.rule'); const txt = ((rule && rule.textContent) || (sc.querySelector('.arch') || {}).textContent || sc.textContent || '').trim();
    const mid = (document.getElementById('hudMid') || {}).textContent || '';
    if (!txt && !mid.trim()) return 'no instruction or title on screen';
    const he = (txt + mid).match(/[א-ת]/); if (!he) return 'no Hebrew text';
    return /[ְ-ׇ]/.test(txt + mid) ? true : 'Hebrew without nikud'; }));
  res.push(W.walkLine('help: every arcade screen shows its instruction or title in Hebrew with nikud', wHelp));
  // button size: every visible tap target >= 44 px (layout size)
  const wSize = await W.walkScreens(ids, open, async id => p.evaluate(() => {
    const bad = [...document.querySelectorAll('button,.ibtn,[role=button],a[href]')].filter(e => e.offsetParent !== null && getComputedStyle(e).visibility !== 'hidden' && !e.closest('[hidden]'))
      .map(e => ({ n: (e.id || e.className || e.tagName).toString().split(' ')[0] + (e.textContent.trim().slice(0, 8) ? '"' + e.textContent.trim().slice(0, 8) + '"' : ''), w: e.offsetWidth, h: e.offsetHeight })).filter(r => r.w < 44 || r.h < 44);
    return bad.length ? bad.map(r => r.n + ' ' + r.w + 'x' + r.h).join('; ') : true; }));
  res.push(W.walkLine('button size: every arcade tap target is at least 44x44 px', wSize));
  ok('no page errors during the walk', errs.length === 0, errs.slice(0, 3).join(' | '));
  await b.close(); L.finish('arcwalk', res);
})().catch(e => { console.log('FAIL crashed — ' + e.message); process.exit(1); });
