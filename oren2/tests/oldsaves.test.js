// #432 old or damaged saves: each of the 21 saves in tests/fixtures/saves/ (missing fields, empty lists, wrong types, broken JSON,
// old save formats) is put in the browser storage; the game must open, start (start button) and show the home map with no console error.
const L = require('./lib'); const { chromium } = require('playwright'); const sleep = L.sleep; const path = require('path'); const fs = require('fs');
const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
const DIR = path.join(__dirname, 'fixtures', 'saves');
const FIX = fs.readdirSync(DIR).filter(f => f.endsWith('.json')).sort();
(async () => { const b = await chromium.launch();
  ok('21 fixture saves', FIX.length === 21, String(FIX.length));
  const one = async f => { const store = JSON.parse(fs.readFileSync(path.join(DIR, f), 'utf8'));
    const ctx = await b.newContext(L.VIEWPORT);
    await ctx.addInitScript(st => { window.__fast = true; if (!sessionStorage.getItem('fx')) { sessionStorage.setItem('fx', 1); localStorage.clear(); for (const [k, v] of Object.entries(st)) localStorage.setItem(k, v); } }, store);
    const p = await ctx.newPage(); const errs = [];
    p.on('pageerror', e => errs.push('pageerror: ' + e.message));
    p.on('console', m => { if (m.type() === 'error' && !/Failed to load resource|net::ERR|ERR_FILE_NOT_FOUND/.test(m.text())) errs.push('console: ' + m.text()); });
    try {
      await p.goto(L.URL); await L.noCoach(p);
      const start = await p.locator('#btnStart').isVisible();
      await p.click('#btnStart', { timeout: 5000 }); await sleep(800);
      // a first-time save plays the intro story; then home (the talents city or the map)
      await p.evaluate(() => window.OREN.showMap()); await sleep(600);
      const map = await p.evaluate(() => { const on = [...document.querySelectorAll('#screens > .screen')].filter(e => !e.hidden).map(e => e.id); return on.length === 1 && on[0] !== 'sStart' && document.querySelector('#' + on[0]).children.length > 0 ? on[0] : false; });
      // the world map (journey) opens too
      // #1003: the math entry is the world screen (no 'my way' screen); opening it changes no saved progress (stars, story flags, daily path)
      const jr = await p.evaluate(async () => { const O = window.OREN, snap = () => JSON.stringify([O.save.s, O.save.story, window.TAL.S().daily || null]); const a = snap(); O.showJourney(); await new Promise(r => setTimeout(r, 400));
        return { same: snap() === a, world: !document.querySelector('#sWorld').hidden, noOld: !document.querySelector('#sMap') }; });
      // the save written back after the start is a valid save again
      const back = await p.evaluate(() => { window.OREN.persist(); try { const v = JSON.parse(localStorage.getItem('oren4-v1')); return v && v.v === 4 && typeof v.s === 'object' && !Array.isArray(v.s) && Array.isArray(v.days); } catch (e) { return false; } });
      ok(f + ': opens, start, home map, math entry = world screen with progress unchanged, no console error', start && map && back && jr.same && jr.world && jr.noOld && !errs.length, JSON.stringify({ start, map, back, jr, errs: errs.slice(0, 3) }));
    } catch (e) { ok(f + ': opens, start, home map, no console error', false, e.message.split('\n')[0] + ' ' + JSON.stringify(errs.slice(0, 3))); }
    await ctx.close(); };
  for (let i = 0; i < FIX.length; i += 4) await Promise.all(FIX.slice(i, i + 4).map(one));
  const ctx = await b.newContext(L.VIEWPORT);
  await ctx.addInitScript(() => {
    window.__noFamily = true;
    localStorage.setItem('oren4-v1', JSON.stringify({ v: 4, typ: { best: { 0: 12 }, wpm: 12, c: { 0: 1 } } }));
  });
  const p = await ctx.newPage();
  await p.goto(L.URL);
  const typing = await p.evaluate(() => {
    const O = window.OREN, T = window.TAL;
    const loaded = T.S().typ;
    O.mergeIn({ typ: { best: { 0: 15 }, wpm: 15, c: { 0: 2 } }, ft: { typ: Date.now() + 1000 } });
    const merged = T.S().typ;
    O.partReset('b:type');
    const reset = T.S().typ;
    delete O.save.typ;
    return { loaded, merged, reset, defaults: T.S().typ };
  });
  ok('a legacy typing record loads and merges with its progress intact',
    typing.loaded.wpm === 12 && typing.loaded.best[0] === 12 && typing.loaded.c[0] === 1 &&
    typing.merged.wpm === 15 && typing.merged.best[0] === 15 && typing.merged.c[0] === 2);
  const emptyTyping = x => !Object.hasOwn(x, 'wpm') && Object.keys(x.best).length === 0 && Object.keys(x.c).length === 0;
  ok('new and reset typing records have empty progress without wpm', emptyTyping(typing.defaults) && emptyTyping(typing.reset));
  await ctx.close();
  await b.close(); L.finish('oldsaves', res);
})().catch(e => { console.error(e); process.exit(1); });
