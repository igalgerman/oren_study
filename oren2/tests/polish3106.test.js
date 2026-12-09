// #3106 polish: solo day-done card, jump label padding, bridge word + countable squares, kingdom/table/teacher back path; #3166 all three return to the world screen.
const L = require('./lib'); const fs = require('fs'); const { chromium } = require('playwright'); const sleep = ms => new Promise(r => setTimeout(r, ms));
const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
(async () => { const b = await chromium.launch();
  for (const vp of [{ width: 390, height: 844 }, { width: 1366, height: 768 }]) {
    const ctx = await b.newContext({ viewport: vp, isMobile: vp.width < 600, hasTouch: vp.width < 600 });
    await ctx.addInitScript(() => { try { localStorage.clear(); } catch (e) {} window.__fast = true; window.__noFamily = true; });
    const p = await ctx.newPage(); const errs = []; p.on('pageerror', e => errs.push(e.message)); p.on('dialog', d => d.dismiss());
    await p.goto(L.URL); await p.waitForFunction(() => window.TAL && window.OREN, null, { timeout: 20000 }); await L.noCoach(p);
    await p.evaluate(() => { const O = window.OREN; O.save.story.intro = 1; window.TAL.S().prof = { an: 'cat', col: '#3a8fc4', love: 'art' }; O.showMap(); });
    const tag = ' @' + vp.width;
    // 1: the solo day-done card (from the meadow) does not claim a finished ship
    const dd = await p.evaluate(async () => { window.TAL.dayDone(); await new Promise(r => setTimeout(r, 300)); const c = document.querySelector('#ov .card'); const t = c ? c.textContent : ''; document.querySelector('#ov').hidden = true; return { up: !!c, ship: /הַסְּפִינָה שְׁלֵמָה|מַתְחִילִים מַסָּע/.test(t), len: t.length }; });
    ok('solo day-done card has a line but no ship/new-journey claim' + tag, dd.up && !dd.ship && dd.len > 5, JSON.stringify(dd));
    // 2: the jump label keeps a gap from the button edge
    await p.evaluate(() => { document.querySelector('#ov').hidden = true; window.TAL.jump(() => window.OREN.showMap()); });
    const jb = await p.evaluate(async () => { const O = window.OREN; await new Promise(r => setTimeout(r, 300)); const b = document.querySelector('.jw-j'); if (!b) return null; const s = b.querySelector('span'), br = b.getBoundingClientRect(), sr = s.getBoundingClientRect(); return { right: br.right - sr.right, left: sr.left - br.left }; });
    ok('jump button label keeps >=8px from both edges' + tag, jb && jb.right >= 8 && jb.left >= 8, JSON.stringify(jb));
    // 3: bridge: no unfamiliar word, level 5 squares at least 14 px wide
    const src = fs.readFileSync(__dirname + '/../bridge.js', 'utf8') + fs.readFileSync(__dirname + '/../goals.js', 'utf8');
    ok('bridge texts do not use the hard word פֶּרֶץ' + tag, !src.includes('פֶּרֶץ'));
    const cw = await p.evaluate(async () => { const T = window.TAL, w = ms => new Promise(r => setTimeout(r, ms)); const O = window.OREN, r0 = O.rand; O.rand = () => 24; T.ACT['bridge-measure'].run(() => O.showMap()); O.rand = r0; await w(400);
      const g = document.querySelector('.brgap'); if (!g) return null; await w(100);
      const cells = [...g.children].map(c => c.getBoundingClientRect().width); return { min: Math.min(...cells), n: cells.length }; });
    ok('a 24-square gap has squares >= 14 px wide' + tag, cw && cw.min >= 14, JSON.stringify(cw));
    // #3166 the training-end button goes home (showMap), so its word is "home", not "map"
    { const core = fs.readFileSync(__dirname + '/../core.html', 'utf8'); ok('training end button says הַבַּיְתָה, no "map" word' + tag, /ICON\.homeW\+'<span>הַבַּיְתָה<\/span>'\);m\.onclick=\(\)=>showMap\(\)/.test(core) && !core.includes('<span>לַמַּפָּה</span>')); }
    // 4: kingdom / teacher / times table from the world screen (this test opens the world with OREN.showWorld; the kid's own click route to the world, math tile -> world screen, is covered by simplicity.test.js, #1002 case): back goes to the world, back again leaves it
    for (const [nm, idx] of [['kingdom', 0], ['teacher', 1], ['table', -1]]) {
      const r = await p.evaluate(async ([nm, idx]) => { const O = window.OREN, w = ms => new Promise(r => setTimeout(r, ms)); O.showMap(); await w(300); const W = window.__oren4.WORLDS[0]; O.save.story[W.id + '-in'] = 1; O.showWorld(W); await w(400);
        const vis = () => [...document.querySelectorAll('.screen')].filter(e => !e.hidden).map(e => e.id).join();
        const tools = [...document.querySelectorAll('#sWorld .topbar .tool')]; const t = idx >= 0 ? tools[idx] : tools.find(x => /כֶּפֶל/.test(x.textContent)); if (!t) return { none: 1, n: tools.length };
        t.click(); await w(500); const a = vis(); document.getElementById('btnBack').click(); await w(500); const b1 = vis(); document.getElementById('btnBack').click(); await w(500); const c = vis(); return { a, b1, c }; }, [nm, idx]);
      ok(nm + ': back leaves the screen (kingdom, teacher, table: to the world, then out)' + tag, r && !r.none && (r.b1 === 'sWorld' && r.c !== 'sWorld'), JSON.stringify(r)); }
    ok('no page errors' + tag, errs.length === 0, errs.join(';')); await ctx.close(); }
  await b.close(); L.finish('polish3106', res); })();
