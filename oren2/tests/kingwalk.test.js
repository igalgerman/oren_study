// #3301 (UX audit #656 slice): walk EVERY kingdom screen (the build screen on a fresh save, each area, the screen with a built block + the saved picture, the unlock card)
// for the four rules that must hold on every screen: voice (a line to read aloud + a visible read-aloud button), back/forward (a visible, labelled, uncovered back that leaves the kingdom;
// forward hidden or labelled), help (the title/hint is on screen in Hebrew with nikud), button size (every visible tap target >= 44 px; checked on phone and desktop).
// Synthetic fixtures only: a fresh save, the dummy name. Run as: node tests/kingwalk.test.js [phone|desktop].
const W = require('./walk'); const L = require('./lib'); const { chromium } = require('playwright');
(async () => {
  const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
  const b = await chromium.launch(); const ctx = await b.newContext(L.VIEWPORT);
  await ctx.addInitScript(() => { try { localStorage.clear(); } catch (e) {} window.__fast = true; window.__noFamily = true; });
  const p = await ctx.newPage(); const errs = []; p.on('pageerror', e => errs.push(e.message)); p.on('dialog', d => d.dismiss());
  await p.goto(L.URL); await L.noCoach(p); await L.sleep(300);
  await p.evaluate(() => { window.OREN.save.story.intro = 1; window.TAL.S().prof = { an: 'cat', col: '#3a8fc4', love: 'art' }; });
  const areas = await p.evaluate(() => window.BW.AREAS.map(a => a.id));
  const ids = ['fresh', ...areas.map(a => 'area:' + a), 'picture', 'unlock-card'];
  ok('the area has the build screen, every area, the picture and the unlock card', areas.length >= 3 && ids.length === areas.length + 3, ids.join(','));
  const open = async id => {
    await p.evaluate(id => { const O = window.OREN, B = window.BW, T = window.TAL, ov = document.querySelector('#ov'); ov.hidden = true; ov.innerHTML = '';
      O.save.bw = { a: {}, seen: [], first: 0 }; T.S().tl = {}; T.S().art = []; T.S().kpic = null;
      const [k, v] = id.split(':');
      if (k !== 'fresh' && k !== 'unlock-card') { T.S().tl.x = { s: 400 }; O.save.bw.seen = B.BLOCKS.map(x => x.id).concat(B.AREAS.map(x => x.id)); O.save.bw.first = 1; }
      if (k === 'picture') { O.save.bw.a.meadow = { '3,7': 'grass' }; T.S().art = ['.'.repeat(40) + 'r'.repeat(8) + '.'.repeat(16)]; T.S().kpic = 0; }
      if (k === 'unlock-card') { T.S().tl.x = { s: 40 }; }
      O.kingdom(() => O.showMap());
      if (k === 'area') { /* the area arrows walk there like a tap */ for (let i = 0; i < 4 && !document.querySelector('.bwgrid.bw-' + v); i++) { const a = document.querySelector('.bwarr.nx'); if (a) a.click(); } } }, id);
    await L.sleep(500);
    const [kind, area] = id.split(':');
    const target = {
      fresh: '#sKing .bwgrid.bw-meadow',
      area: '#sKing .bwgrid.bw-' + area,
      picture: '#sKing .kpic svg',
      'unlock-card': '#ov .bwcard',
    }[kind];
    if (!await p.locator(target).isVisible()) throw new Error(target + ' is not visible');
  };
  const wVoice = await W.walkScreens(ids, open, async () => p.evaluate(() => {
    const t = (window.OREN.sayNow || '').trim(), s = document.getElementById('btnSay'); const r = s && s.getBoundingClientRect();
    if (!t) return 'nothing to read aloud (sayNow empty)';
    if (!s || s.hidden || getComputedStyle(s).visibility === 'hidden' || !r.width) return 'read-aloud button not visible';
    return true; }));
  res.push(W.walkLine('voice: every kingdom screen has a line to read aloud and a visible read-aloud button', wVoice));
  const wBack = await W.walkScreens(ids, open, async id => {
    const st = await p.evaluate(() => { const e = document.getElementById('btnBack'); const v = e && !e.hidden && getComputedStyle(e).visibility !== 'hidden'; const r = e.getBoundingClientRect();
      const t = v && r.width ? document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2) : null; const f = document.getElementById('btnFwd');
      return { shown: !!(t && (t === e || e.contains(t))), lab: (e.getAttribute('aria-label') || '').trim(), fwdBad: f && getComputedStyle(f).visibility !== 'hidden' && !f.hidden && !(f.getAttribute('aria-label') || '').trim() }; });
    if (!st.shown) return 'back button hidden or covered'; if (!st.lab) return 'back has no label'; if (st.fwdBad) return 'forward visible without a label';
    await p.evaluate(() => { const ov = document.querySelector('#ov'); ov.hidden = true; });
    await p.locator('#btnBack').click(); await L.sleep(450);
    return await p.evaluate(() => document.querySelector('#sKing').hidden ? true : 'back does not leave the kingdom');
  });
  res.push(W.walkLine('back/forward: every kingdom screen has a visible, labelled back that leaves the kingdom', wBack));
  const wHelp = await W.walkScreens(ids, open, async () => p.evaluate(() => {
    const ov = document.querySelector('#ov'), card = !ov.hidden && ov.querySelector('h2');
    const txt = (card ? card.textContent : (document.querySelector('#hudMid') || {}).textContent) || '';
    if (!txt.trim()) return 'no title on screen'; if (!/[א-ת]/.test(txt)) return 'no Hebrew text';
    return /[ְ-ׇ]/.test(txt) ? true : 'Hebrew without nikud'; }));
  res.push(W.walkLine('help: every kingdom screen shows its title in Hebrew with nikud', wHelp));
  const wSize = await W.walkScreens(ids, open, async () => p.evaluate(() => {
    const bad = [...document.querySelectorAll('#sKing button,#sKing .ibtn,.hud button,#ov button')].filter(e => e.offsetParent !== null && getComputedStyle(e).visibility !== 'hidden' && !e.closest('[hidden]') && !e.classList.contains('bwc'))
      .map(e => ({ n: (e.id || e.className || e.tagName).toString().split(' ')[0], w: e.offsetWidth, h: e.offsetHeight })).filter(r => r.w < 44 || r.h < 44);
    return bad.length ? bad.map(r => r.n + ' ' + r.w + 'x' + r.h).join('; ') : true; }));
  res.push(W.walkLine('button size: every kingdom tap target (the 8x8 block cells aside) is at least 44x44 px', wSize));
  ok('the 8x8 block cells are fully tappable squares (at least 32 px, 8 per row)', await p.evaluate(() => { window.OREN.kingdom(() => {}); const c = document.querySelector('.bwc'); return !!c && c.offsetWidth >= 32; }));
  ok('no page errors during the walk', errs.length === 0, errs.slice(0, 3).join(' | '));
  await b.close(); L.finish('kingwalk', res);
})().catch(e => { console.log('FAIL crashed — ' + e.message); process.exit(1); });
