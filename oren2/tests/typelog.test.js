// #2254: the typing lesson is logged with a real start, a finish only on a real finish, and the duration between them.
// Paths that start a level: the lesson menu, the friend's invite (starts by itself), "again" on the result card.
// Synthetic UI test (synthetic saves, no real records): start, finish, duration, early exit, reload; no completion without a start.
// Usage: node tests/typelog.test.js [desktop|phone]
const L = require('./lib');
const { chromium } = require('playwright'); const sleep = ms => new Promise(r => setTimeout(r, ms));
const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
(async () => {
  const b = await chromium.launch(); const ctx = await b.newContext(L.VIEWPORT);
  /* the save must survive the reload below: clear it only on the very first load of this test */
  await ctx.addInitScript(() => { try { if (!sessionStorage.getItem('__t2254')) { localStorage.clear(); sessionStorage.setItem('__t2254', '1'); } } catch (e) {} window.__fast = true; window.__noFamily = true; window.__typeInvite = 1; });
  const p = await ctx.newPage(); const errs = []; p.on('pageerror', e => errs.push(e.message));
  const boot = async () => { await L.noCoach(p); await p.evaluate(() => { const O = window.OREN; O.save.story.intro = 1; window.TAL.S().prof = { an: 'cat', col: '#3a8fc4', love: 'art' }; O.save.set = Object.assign(O.save.set || {}, { brk: 0, hide: {} }); }); };
  await p.goto(L.URL); await boot();
  /* what the play log and the parent's day log hold about the typing lesson */
  const snap = () => p.evaluate(() => { const O = window.OREN, d = O.today(), ev = O.evBuf().filter(e => e.m === 'type-lessons' && /^m(is|done|left)$/.test(e.k)).map(e => ({ k: e.k, sec: e.sec, why: e.why, i: e.i }));
    const rows = (((O.realSave.alog || {})[d] || {}).e || []).filter(r => r[1] === 'type-lessons').map(r => ({ o: r[6], sc: (r[7] || {}).sc }));
    return { ev, rows, cur: window.DAYLOG.cur() && window.DAYLOG.cur().id }; });
  const cnt = (s, k) => s.ev.filter(e => e.k === k).length;
  /* play the level on screen to its end with key presses (the game reads document keydown) */
  const typeAll = async () => { for (let k = 0; k < 120; k++) { const c = await p.evaluate(() => window.__type && window.__type.i < window.__type.seq.length ? window.__type.cur : null); if (c == null) break;
      await p.evaluate(c => document.dispatchEvent(new KeyboardEvent('keydown', { key: c, code: c.length > 1 || c === ' ' ? ({ ' ': 'Space', Enter: 'Enter', Backspace: 'Backspace' })[c] : '', bubbles: true, cancelable: true })), c); await sleep(10); }
    await sleep(150); };
  const fresh = () => p.evaluate(() => { const O = window.OREN, T = window.TAL; document.querySelector('#ov').hidden = true; if (window.DAYLOG.cur()) window.DAYLOG.end('b'); T.S().typ.c = {}; delete T.S().typ.lv; delete T.S().typ.inv; delete O.save.alog; O.showMap(); });
  const openMenuAndStart = async () => { await p.evaluate(() => { window.TAL.ACT['type-lessons'].run(window.OREN.showMap); }); await sleep(150); await p.locator('#sTal .lvgo').click(); await sleep(250); };

  // ---- 1. the lesson menu: start, a real wait, finish ----
  await fresh(); const s0 = await snap();
  await openMenuAndStart(); const s1 = await snap();
  ok('start: playing a level logs a start (mis) and a day-log line is open', cnt(s1, 'mis') === cnt(s0, 'mis') + 1 && s1.cur === 'type-lessons', JSON.stringify(s1));
  await sleep(1300); await typeAll(); const s2 = await snap();
  ok('finish: one mdone, with the seconds since the start (not 0), and one done line with its minutes', cnt(s2, 'mdone') === cnt(s1, 'mdone') + 1 && s2.ev.filter(e => e.k === 'mdone').pop().sec >= 1, JSON.stringify(s2));
  ok('finish: the day log holds exactly one finished line (c), no exit line', s2.rows.filter(r => r.o === 'c').length === 1 && !s2.rows.some(r => r.o === 'q'), JSON.stringify(s2.rows));

  // ---- 2. "again" on the result card starts a new level: it logs its own start before its own finish ----
  const a0 = await snap();
  await p.locator('#ov [data-act=again]').click(); await sleep(250); const a1 = await snap();
  ok('again: the new level logs a start (mis) and opens a log line', cnt(a1, 'mis') === cnt(a0, 'mis') + 1 && a1.cur === 'type-lessons', JSON.stringify(a1));
  await sleep(1300); await typeAll(); const a2 = await snap();
  ok('again: its finish is one more mdone with a real duration', cnt(a2, 'mdone') === cnt(a1, 'mdone') + 1 && a2.ev.filter(e => e.k === 'mdone').pop().sec >= 1 && a2.rows.filter(r => r.o === 'c').length === 2, JSON.stringify(a2));

  // ---- 3. the friend's invite starts a level by itself: same rules ----
  await fresh(); const i0 = await snap();
  await p.evaluate(() => { window.TAL.typeInvite(() => {}); }); await sleep(2800); const i1 = await snap();
  ok('invite: the level that starts by itself logs a start (mis) and opens a log line', cnt(i1, 'mis') === cnt(i0, 'mis') + 1 && i1.cur === 'type-lessons', JSON.stringify(i1));
  await sleep(1300); await typeAll(); const i2 = await snap();
  ok('invite: finishing is one mdone with a real duration and one finished line', cnt(i2, 'mdone') === cnt(i1, 'mdone') + 1 && i2.ev.filter(e => e.k === 'mdone').pop().sec >= 1 && i2.rows.filter(r => r.o === 'c').length === 1, JSON.stringify(i2));

  // ---- 4. leaving early (the back button) is an exit, never a finish ----
  for (const how of ['menu', 'invite']) {
    await fresh(); const e0 = await snap();
    if (how === 'menu') await openMenuAndStart(); else { await p.evaluate(() => { window.TAL.typeInvite(() => {}); }); await sleep(2800); }
    await sleep(1300); await p.evaluate(() => document.querySelector('#btnBack').click()); await sleep(250); const e1 = await snap();
    ok('early exit (' + how + '): one mleft (why back), no mdone, no finished line', cnt(e1, 'mleft') === cnt(e0, 'mleft') + 1 && e1.ev.filter(e => e.k === 'mleft').pop().why === 'back' && cnt(e1, 'mdone') === cnt(e0, 'mdone') && e1.rows.filter(r => r.o === 'c').length === 0 && e1.cur == null, JSON.stringify(e1));
    ok('early exit (' + how + '): the level is not passed and the exit is counted', await p.evaluate(() => !window.TAL.S().typ.c[0] && window.TAL.S().typ.lv && window.TAL.S().typ.lv.n >= 1));
  }

  // ---- 5. reload in the middle: no finish for the abandoned level; the next full play is one start + one finish ----
  await fresh(); await openMenuAndStart(); await sleep(300);
  await p.evaluate(() => { const O = window.OREN; document.dispatchEvent(new KeyboardEvent('keydown', { key: ' ', code: 'Space', bubbles: true })); O.persist(); }); await sleep(200);
  await p.reload(); await boot(); await sleep(400);
  const r0 = await snap();
  ok('reload mid-level: no finished line and no mdone for the typing lesson', r0.rows.filter(r => r.o === 'c').length === 0 && cnt(r0, 'mdone') === 0, JSON.stringify(r0));
  await p.evaluate(() => { const T = window.TAL; T.S().typ.c = {}; delete T.S().typ.lv; });
  await openMenuAndStart(); await sleep(1300); await typeAll(); const r1 = await snap();
  ok('after the reload: a full play is one start and one finish with a duration', cnt(r1, 'mis') === 1 && cnt(r1, 'mdone') === 1 && r1.ev.filter(e => e.k === 'mdone').pop().sec >= 1 && r1.rows.filter(r => r.o === 'c').length === 1, JSON.stringify(r1));


  // ---- 6. #3176 counts: open / start / finish by run id; reload and re-entry add nothing; no typed text in the log ----
  const ty = () => p.evaluate(() => window.OREN.evBuf().filter(e => /^ty(open|start|fin)$/.test(e.k) || (e.m === 'type-lessons' && e.k === 'mleft')));
  const uniq = (L, k) => new Set(L.filter(e => e.k === k).map(e => e.rid)).size;
  await fresh(); const y0 = (await ty()).length;
  await openMenuAndStart(); let y = (await ty()).slice(y0);
  ok('#3176 open only: one open, no start, no finish', uniq(y, 'tyopen') === 1 && uniq(y, 'tystart') === 0 && uniq(y, 'tyfin') === 0, JSON.stringify(y));
  await p.evaluate(() => document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Backspace', code: 'Backspace', bubbles: true }))); await sleep(100);
  await p.evaluate(() => document.dispatchEvent(new KeyboardEvent('keydown', { key: ' ', code: 'Space', bubbles: true }))); await sleep(100); y = (await ty()).slice(y0);
  ok('#3176 first real key: one start, a second key adds none', y.filter(e => e.k === 'tystart').length === 1, JSON.stringify(y));
  await p.evaluate(() => document.querySelector('#btnBack').click()); await sleep(250); y = (await ty()).slice(y0);
  ok('#3176 early exit: an exit (mleft), no finish', uniq(y, 'tyfin') === 0 && y.some(e => e.k === 'mleft'), JSON.stringify(y));
  await openMenuAndStart(); await sleep(1300); await typeAll(); y = (await ty()).slice(y0);
  ok('#3176 full run: 2 opens, 2 starts, 1 finish (unique run ids)', uniq(y, 'tyopen') === 2 && uniq(y, 'tystart') === 2 && uniq(y, 'tyfin') === 1 && y.filter(e => e.k === 'tyfin').length === 1, JSON.stringify(y));
  const logTxt = JSON.stringify(y); const typed = await p.evaluate(() => (window.__type ? window.__type.seq : []).filter(c => /[א-ת]/.test(c)));
  ok('#3176 the logged records hold only kind, time and run id: no typed letter', y.every(e => Object.keys(e).every(k => ['s', 'm', 'i', 't', 'k', 'gv', 'rid', 'sec', 'why', 'att', 'bot'].includes(k))) && !typed.some(c => logTxt.includes(c)), logTxt);

  // ---- 6b. #3176 reload mid-run: the old run adds no second start and no finish; the next full play is one open + one start + one finish under a new run id ----
  await fresh(); await openMenuAndStart(); await sleep(300);
  await p.evaluate(() => { document.dispatchEvent(new KeyboardEvent('keydown', { key: ' ', code: 'Space', bubbles: true })); window.OREN.persist(); }); await sleep(200);
  const pre = await ty(); const oldRid = (pre.filter(e => e.k === 'tyopen').pop() || {}).rid;
  ok('#3176 reload setup: the run had one open and one start before the reload', !!oldRid && pre.filter(e => e.rid === oldRid && e.k === 'tystart').length === 1, JSON.stringify(pre));
  await p.reload(); await boot(); await sleep(400);
  const post = await ty(), oldAll = pre.concat(post.filter(e => !pre.some(q => q.i === e.i && q.t === e.t)));
  ok('#3176 reload mid-run: the old run id has no finish and still at most one start', !oldAll.some(e => e.rid === oldRid && e.k === 'tyfin') && oldAll.filter(e => e.rid === oldRid && e.k === 'tystart').length <= 1, JSON.stringify(oldAll));
  await p.evaluate(() => { const T = window.TAL; T.S().typ.c = {}; delete T.S().typ.lv; });
  const before = (await ty()).length; await openMenuAndStart(); await sleep(1300); await typeAll(); const fresh2 = (await ty()).slice(before);
  const nr = new Set(fresh2.map(e => e.rid));
  ok('#3176 after the reload: the next full play is one open, one start, one finish under a new run id', nr.size === 1 && !nr.has(oldRid) && uniq(fresh2, 'tyopen') === 1 && uniq(fresh2, 'tystart') === 1 && uniq(fresh2, 'tyfin') === 1 && fresh2.length === 3, JSON.stringify(fresh2));

  // ---- the rule over the whole run: never more finishes than starts, and a finish never comes before its start ----
  const all = await snap(); let open = 0, bad = 0;
  all.ev.forEach(e => { if (e.k === 'mis') open++; else if (e.k === 'mdone' || e.k === 'mleft') { if (open <= 0) bad++; else open--; } });
  ok('no completion without a start: every mdone/mleft of the typing lesson follows its own mis', bad === 0, JSON.stringify(all.ev));
  ok('no page errors', errs.length === 0, errs[0] || '');
  await b.close(); L.finish('typelog-' + L.variant, res);
})().catch(e => { console.log('FAIL crash — ' + (e && e.stack || e)); console.log('RESULT typelog 0 1'); process.exit(1); });
