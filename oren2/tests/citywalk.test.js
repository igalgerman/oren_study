// #3300 (UX audit #656 slice): walk EVERY city screen (the hub, the four group screens, every building menu) for the four rules that must hold on every screen:
// voice (a line to read aloud + a visible read-aloud button), back/forward (a visible, labelled, uncovered back that goes one step up; forward hidden or labelled),
// help (the title/choices are on screen in Hebrew with nikud), button size (every visible tap target >= 44 px). Run as: node tests/citywalk.test.js [phone|desktop].
// Synthetic fixtures only: a fresh save, the dummy name. A building with a single activity opens it straight away (no menu, #8): it is listed as "direct", not walked here.
const W = require('./walk'); const L = require('./lib'); const { chromium } = require('playwright');
(async () => {
  const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
  const b = await chromium.launch(); const ctx = await b.newContext(L.VIEWPORT);
  await ctx.addInitScript(() => { try { localStorage.clear(); } catch (e) {} window.__fast = true; window.__noFamily = true; });
  const p = await ctx.newPage(); const errs = []; p.on('pageerror', e => errs.push(e.message)); p.on('dialog', d => d.dismiss());
  await p.goto(L.URL); await L.noCoach(p); await L.sleep(300);
  await p.evaluate(() => { window.OREN.save.story.intro = 1; window.TAL.S().prof = { an: 'cat', col: '#3a8fc4', love: 'art' }; });
  const plan = await p.evaluate(() => { const T = window.TAL; const bs = T.BUILD || [];
    return { groups: T.GROUPS.map(g => g.id), blds: bs.map(x => x.id) }; });
  ok('the area has the hub, four groups and buildings', plan.groups.length === 4 && plan.blds.length >= 10, plan.groups.length + ' groups, ' + plan.blds.length + ' buildings');
  const menus = await p.evaluate(ids => ids.filter(id => { const T = window.TAL, x = T.BUILD.find(q => q.id === id); return x.acts.filter(a => (!a.avail || a.avail()) && !a.noMenu).length > 1; }), plan.blds);
  const ids = ['hub', ...plan.groups.map(g => 'group:' + g), ...menus.map(m => 'building:' + m)];
  ok('every building with a menu is in the walk list', menus.length >= 5 && ids.length === 1 + plan.groups.length + menus.length, ids.join(','));
  const open = async id => {
    await p.evaluate(id => { const ov = document.querySelector('#ov'); if (ov) ov.hidden = true; const T = window.TAL, [k, v] = id.split(':');
      if (k === 'hub') T.openHub(); else if (k === 'group') T.openGroup(T.GROUPS.find(g => g.id === v)); else T.openBuilding(T.BUILD.find(x => x.id === v)); }, id);
    await L.sleep(350); };
  const wVoice = await W.walkScreens(ids, open, async () => p.evaluate(() => {
    const t = (window.OREN.sayNow || '').trim(), s = document.getElementById('btnSay'); const r = s && s.getBoundingClientRect();
    if (!t) return 'nothing to read aloud (sayNow empty)';
    if (!s || s.hidden || getComputedStyle(s).visibility === 'hidden' || !r.width) return 'read-aloud button not visible';
    return true; }));
  res.push(W.walkLine('voice: every city screen has a line to read aloud and a visible read-aloud button', wVoice));
  const wBack = await W.walkScreens(ids, open, async id => {
    const st = await p.evaluate(() => { const e = document.getElementById('btnBack'); const v = e && !e.hidden && getComputedStyle(e).visibility !== 'hidden'; const r = e.getBoundingClientRect();
      const t = v && r.width ? document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2) : null; const f = document.getElementById('btnFwd');
      return { shown: !!(t && (t === e || e.contains(t))), lab: (e.getAttribute('aria-label') || '').trim(), fwdBad: f && getComputedStyle(f).visibility !== 'hidden' && !f.hidden && !(f.getAttribute('aria-label') || '').trim() }; });
    if (!st.shown) return 'back button hidden or covered'; if (!st.lab) return 'back has no label'; if (st.fwdBad) return 'forward visible without a label';
    await p.locator('#btnBack').click(); await L.sleep(450);
    const where = await p.evaluate(() => ({ hub: !!document.querySelector('#sTal .gdoors') && !document.querySelector('#sTal').hidden, grp: !!document.querySelector('#sTal .gsub') }));
    if (id === 'hub') return where.hub ? 'back from the hub stays in the hub' : true;
    if (id.startsWith('group:')) return where.hub ? true : 'back from a group does not return to the hub';
    return where.hub || where.grp ? true : 'back from a building does not return to its group or the hub';
  });
  res.push(W.walkLine('back/forward: every city screen has a visible, labelled back that goes one step up', wBack));
  const wHelp = await W.walkScreens(ids, open, async () => p.evaluate(() => {
    const txt = (document.querySelector('#sTal h1') || {}).textContent || '';
    if (!txt.trim()) return 'no title on screen'; if (!/[א-ת]/.test(txt)) return 'no Hebrew text';
    return /[ְ-ׇ]/.test(txt) ? true : 'Hebrew without nikud'; }));
  res.push(W.walkLine('help: every city screen shows its title in Hebrew with nikud', wHelp));
  const wSize = await W.walkScreens(ids, open, async () => p.evaluate(() => {
    const bad = [...document.querySelectorAll('button,.ibtn,[role=button],a[href]')].filter(e => e.offsetParent !== null && getComputedStyle(e).visibility !== 'hidden' && !e.closest('[hidden]'))
      .map(e => ({ n: (e.id || e.className || e.tagName).toString().split(' ')[0] + (e.textContent.trim().slice(0, 8) ? '"' + e.textContent.trim().slice(0, 8) + '"' : ''), w: e.offsetWidth, h: e.offsetHeight })).filter(r => r.w < 44 || r.h < 44);
    return bad.length ? bad.map(r => r.n + ' ' + r.w + 'x' + r.h).join('; ') : true; }));
  res.push(W.walkLine('button size: every city tap target is at least 44x44 px', wSize));
  ok('no page errors during the walk', errs.length === 0, errs.slice(0, 3).join(' | '));
  await b.close(); L.finish('citywalk', res);
})().catch(e => { console.log('FAIL crashed — ' + e.message); process.exit(1); });
