// #745: the example screen walker (tests/walk.js). Self-check of the helper (no browser), then one real walk: every Talents City activity
// shows a visible back/home control (the rule of #356, as the template for the #266 / #356 follow-ups).
const W = require('./walk');
const L = require('./lib');
const { chromium } = require('playwright');
(async () => {
  const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
  // #6837: the results are printed only at the end, so near the suite's time limit (tests/budget.txt + 30 s) say where it is; WALK_DEADLINE_S forces it low
  let at = 'the helper self-check'; const sec = n => { at = n; };
  const budget = +(require('fs').readFileSync(require('path').join(__dirname, 'budget.txt'), 'utf8').match(/^walk\s+(\d+)/m) || [0, 60])[1];
  const deadline = +process.env.WALK_DEADLINE_S || budget + 20;
  setTimeout(() => { const line = 'FAIL walk is near its time limit (' + deadline + ' s) — in section: ' + at; console.log(line); res.push(line); }, deadline * 1000).unref();
  // the helper itself: lists every broken screen, survives a throw, FAILs on an empty walk
  const w =await W.walkScreens(['a', 'b', 'c', 'd'], async id => { if (id === 'c') throw new Error('boom\nmore'); }, id => id === 'a' ? true : id === 'b' ? 'no back' : false);
  ok('walker lists all broken screens', w.total === 4 && w.broken.join('|') === 'b: no back|c: boom|d', w.broken.join('|'));
  ok('walkLine names them', /^FAIL .*3 break it: b: no back, c: boom, d$/.test(W.walkLine('r', w)), W.walkLine('r', w));
  ok('walkLine passes a clean walk, fails an empty one', /^PASS /.test(W.walkLine('r', { total: 2, broken: [] })) && /^FAIL /.test(W.walkLine('r', { total: 0, broken: [] })));
  // #6795: the code that opens a screen, without a page (bubblewalk runs it in one step with its seed)
  ok('screenCode gives the code that opens a screen', W.screenCode && W.screenCode('home') === 'window.OREN.showMap()' && W.screenCode('act:x') === "window.TAL.ACT['x'].run(()=>{})" && W.screenCode('world-2') === 'window.OREN.showWorld(window.OREN.WORLDS[2])');
  // the example walk
  const b = await chromium.launch();
  const ctx = await b.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  await ctx.addInitScript(() => { try { localStorage.clear(); } catch (e) {} window.__fast = true; window.__noFamily = true; });
  const p = await ctx.newPage(); const errs = []; p.on('pageerror', e => errs.push(e.message)); p.on('dialog', d => d.dismiss());
  await p.goto(L.URL); await L.noCoach(p);
  await p.evaluate(() => { const O = window.OREN; O.save.story.intro = 1; window.TAL.S().prof = { an: 'cat', col: '#3a8fc4', love: 'art' }; O.showMap(); });
  const ids = await p.evaluate(() => Object.keys(window.TAL.ACT));
  const atHub = () => p.evaluate(() => !document.querySelector('#sTal').hidden && !!document.querySelector('#sTal .gdoors') && document.querySelector('#dlg').hidden);
  const skipped = [];
  // #100: every read-aloud speaker button (.rdb, .hagain) that is visible on a screen is at least 44x44 px (measured while walking the same screens)
  // size is measured on each activity's first screen only: fine while .rdb has one global size (#1201)
  const spk = () => p.evaluate(() => [...document.querySelectorAll('.rdb,.hagain')].filter(e => e.offsetParent !== null && getComputedStyle(e).visibility !== 'hidden')
    .map(e => ({ width: e.offsetWidth, height: e.offsetHeight })).filter(r => r.width < 44 || r.height < 44).map(r => r.width + 'x' + r.height));   // layout size: a screen's pop-in animation does not count
  const wSpk = { total: 0, broken: [] };
  const w2 = await W.walkScreens(ids, async id => {
    sec('every activity (#745, #100): ' + id);
    await p.evaluate(() => { document.querySelector('#ov').hidden = true; window.TAL.openHub(); });
    await p.evaluate(id => { const T = window.TAL; T.ACT[id].run(() => T.openHub()); }, id); await L.sleep(100);
    await p.evaluate(() => { const ov = document.querySelector('#ov'); if (!ov.hidden) ov.hidden = true; });
  }, async id => {
    if (await atHub()) { skipped.push(id); return true; }   // not open for the kid yet: went straight back
    wSpk.total++; { const bad = await spk(); if (bad.length) wSpk.broken.push(id + ': ' + bad.join(' ')); }
    const seen = await p.evaluate(() => ['btnBack', 'btnHome'].some(i => { const e = document.getElementById(i); if (!e || e.hidden || getComputedStyle(e).visibility === 'hidden') return false;
      const r = e.getBoundingClientRect(); if (!r.width) return false; const t = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2); return !!t && (t === e || e.contains(t)); }));
    return seen || 'no back control';
  });
  res.push(W.walkLine('every activity shows a back/home control', w2));
  { // the home bubble and the story screen too
    sec('home and story speaker buttons (#100)');
    const w4 = await W.walkScreens(['home', 'story-0'], async id => { await p.evaluate(id => { document.querySelector('#ov').hidden = true; if (id === 'home') window.OREN.showMap(); else window.TAL.ACT[id].run(() => {}); }, id); await L.sleep(400); },
      async id => { const bad = await spk(); return bad.length ? bad.join(' ') : true; });
    wSpk.total += w4.total; wSpk.broken.push(...w4.broken);
  }
  res.push(W.walkLine('#100 every speaker button is at least 44x44 px', wSpk));
  // #356 (UX audit #656): 'something else', the world list, a story and an activity all show the SAME back arrow; back / pause carry an accessible label
  sec('the same back arrow (#356)');
  const shape = () =>p.evaluate(() => { const b = document.getElementById('btnBack'); const r = b.getBoundingClientRect(); return { html: b.innerHTML, vis: getComputedStyle(b).visibility, x: Math.round(r.x), y: Math.round(r.y) }; });
  const ref = await (async () => { await p.evaluate(() => { window.TAL.openHub(); window.TAL.ACT['story-0'].run(() => window.TAL.openHub()); }); await L.sleep(100); return shape(); })();
  const SC = { other: () => window.TAL.otherDay(), 'other-door': () => { const g = window.TAL.GROUPS.find(x => x.ids.length > 1); window.TAL.otherDay(g); } };
  const w3 = await W.walkScreens(Object.keys(SC), async id => { await p.evaluate(f => { document.querySelector('#ov').hidden = true; (new Function('return ' + f))()(); }, SC[id].toString()); await L.sleep(100); },
    async id => { const s = await shape(); return s.vis === 'visible' && s.html === ref.html && s.x === ref.x && s.y === ref.y ? true : 'back differs: ' + (s.html === ref.html) + ' ' + (s.html.includes('M9 5') ? 'arrow' : 'other') + '/' + (ref.html.includes('M9 5') ? 'arrow' : 'other') + ' ' + s.vis + ' ' + s.x + ',' + s.y + ' vs ' + ref.x + ',' + ref.y; });
  res.push(W.walkLine('#356 something else (and its doors) show the same back arrow as an activity', w3));
  const lab = await p.evaluate(() => ['btnBack', 'btnPause', 'btnFwd', 'btnHome'].filter(i => { const e = document.getElementById(i); return e && !(e.getAttribute('aria-label') || '').trim(); }));
  ok('#356 every back / pause / forward / home button has an accessible label', lab.length === 0, lab.join(', '));
  // #1083 daily canary (ci/canary.js): the clip rule, then a real Edge + tablet walk of two screens against the local page; broken clips make it red
  { sec('the canary self-test (#1083)');
    const C = require('../ci/canary'), fs = require('fs'), path = require('path');
    const good = [{ text: 'a', status: 200, type: 'audio/mpeg', bytes: 10 }], played = [{ text: 'a', ok: true }];
    await require('../ci/hush.test');
    ok('#1083 clip rule: good clips pass', C.clipVerdict(good, played).length === 0);
    ok('#1083 clip rule: http error, empty, non-audio, failed play are red', C.clipVerdict([...good, { text: 'b', status: 404, type: 'audio/mpeg', bytes: 5 }, { text: 'c', status: 200, type: 'audio/mpeg', bytes: 0 }, { text: 'd', status: 200, type: 'text/html', bytes: 9 }], [...played, { text: 'e', ok: 'play refused NotAllowedError' }]).length === 4);
    ok('#1083 clip rule: an aborted clip (the game stopped it) is not red, but a walk with only aborted clips is', C.clipVerdict(good, [...played, { text: 'f', ok: 'aborted' }]).length === 0 && C.clipVerdict(good, [{ text: 'f', ok: 'aborted' }]).length === 1);
    // #3805: a 429 is the voice budget, not a broken site (the game then plays the browser voice); a really missing clip (404, empty, not audio) stays red
    const lim = { text: 'L', status: 429, type: 'application/json', bytes: 9 };
    ok('#3805 clip rule: a 429 clip and its failed play are not red while other clips play', C.clipVerdict([...good, lim], [...played, { text: 'L', ok: 'media error 4' }]).length === 0 && C.clipLimited([...good, lim]).length === 1);
    ok('#3805 clip rule: a 404 clip next to a 429 clip is still red (only the 404 is named)', (b => b.length === 1 && /^http 404/.test(b[0]))(C.clipVerdict([...good, lim, { text: 'b', status: 404, type: 'text/html', bytes: 5 }], played)));
    ok('#3805 clip rule: a walk where every clip is 429 is still red (the voice is silent everywhere)', C.clipVerdict([lim], [{ text: 'L', ok: 'media error 4' }]).length >= 1);
    ok('#3805 clip rule: a failed play of a clip that was NOT limited is still red', C.clipVerdict([...good, lim], [...played, { text: 'a2', ok: 'play refused NotSupportedError' }]).length === 1);
    ok('#1083 clip rule: a walk with no clip at all is red', C.clipVerdict([], []).length === 1);
    ok('#1083 canary profiles: Edge user agent, tablet viewport', /Edg\//.test(C.PROFILES.edge.userAgent) && C.PROFILES.tablet.viewport.width >= 768 && C.PROFILES.tablet.hasTouch);
    const HTML = fs.readFileSync(L.PAGE, 'utf8'), tone = fs.readFileSync(path.join(__dirname, 'fixtures', 'tone.mp3'));
    const serve = broken => ctx => ctx.route('**/*', r => { const u = new URL(r.request().url());
      if (u.origin !== 'https://oren.test') return r.fulfill({ status: 404, body: '' });
      if (u.pathname === '/') return r.fulfill({ status: 200, contentType: 'text/html; charset=utf-8', body: HTML });
      if (u.pathname === '/api/tts/status') return r.fulfill({ status: 200, contentType: 'application/json', body: '{"ok":true,"ver":3}' });
      if (u.pathname === '/api/tts') return broken ? r.fulfill({ status: 404, body: '' }) : r.fulfill({ status: 200, contentType: 'audio/mpeg', body: tone });
      return r.fulfill({ status: 404, body: '' }); });
    const run = broken => C.runCanary(chromium, 'https://oren.test', { ids: ['read-first', 'story-0'], settle: 600, setup: serve(broken) });
    const g = await run(false);
    ok('#1083 canary walks Edge and tablet, clips load and play', g.fails.length === 0 && g.lines.filter(l => /^PASS (edge|tablet): clips load/.test(l)).length === 2, g.fails.join(' | ') + ' ' + g.lines.join(' | ').slice(0, 300));
    // #3805 live-like: the first request of every clip answers 429, the retry gets the clip -> green; one clip that stays 429 -> still green, noted
    { const seen = new Set(); const once = ctx => ctx.route('**/*', r => { const u = new URL(r.request().url());
        if (u.origin !== 'https://oren.test') return r.fulfill({ status: 404, body: '' });
        if (u.pathname === '/') return r.fulfill({ status: 200, contentType: 'text/html; charset=utf-8', body: HTML });
        if (u.pathname === '/api/tts/status') return r.fulfill({ status: 200, contentType: 'application/json', body: '{"ok":true,"ver":3}' });
        if (u.pathname === '/api/tts') { const t = u.searchParams.get('t') || ''; const first = !seen.has(t); seen.add(t);
          if (first) return r.fulfill({ status: 429, contentType: 'application/json', body: '{"ok":false,"why":"daily budget"}' });
          return r.fulfill({ status: 200, contentType: 'audio/mpeg', body: tone }); }
        return r.fulfill({ status: 404, body: '' }); });
      const g2 = await C.runCanary(chromium, 'https://oren.test', { ids: ['read-first', 'story-0'], settle: 600, setup: once, retryMs: [50, 50, 50] });
      ok('#3805 canary retries a 429 clip and goes green when the retry gets it', g2.fails.length === 0, g2.fails.join(' | ') + ' ' + g2.lines.join(' | ').slice(0, 300));
      let stuck = null; const stay = ctx => ctx.route('**/*', r => { const u = new URL(r.request().url());
        if (u.origin !== 'https://oren.test') return r.fulfill({ status: 404, body: '' });
        if (u.pathname === '/') return r.fulfill({ status: 200, contentType: 'text/html; charset=utf-8', body: HTML });
        if (u.pathname === '/api/tts/status') return r.fulfill({ status: 200, contentType: 'application/json', body: '{"ok":true,"ver":3}' });
        if (u.pathname === '/api/tts') { const t = u.searchParams.get('t') || ''; if (stuck === null) stuck = t; if (t === stuck) return r.fulfill({ status: 429, contentType: 'application/json', body: '{"ok":false,"why":"monthly cap"}' });
          return r.fulfill({ status: 200, contentType: 'audio/mpeg', body: tone }); }
        return r.fulfill({ status: 404, body: '' }); });
      const g3 = await C.runCanary(chromium, 'https://oren.test', { ids: ['read-first', 'story-0'], settle: 600, setup: stay, retryMs: [20, 20] });
      ok('#3805 canary stays green when some clips stay 429 (budget) and says so in a note', g3.fails.length === 0 && g3.lines.some(l => /^note .*rate-limited/.test(l)), g3.fails.join(' | ') + ' ' + g3.lines.join(' | ').slice(0, 300)); }
    const r = await run(true);
    ok('#1083 canary is red when clips fail to load (both browsers)', r.fails.some(f => /^edge clips/.test(f)) && r.fails.some(f => /^tablet clips/.test(f)), r.fails.join(' | '));
  }
  // #1226 (G8, game health S5) ci/screens.js: every screen id of ci/universe.json opens, shows its main control, throws nothing and has its back control; a seeded broken screen fails the walk with its id
  { sec('the universe screens (#1226)');
    const S = require('../ci/screens'), ids = require('../ci/universe.json').screens; p.errs = errs; const e0 = errs.length;
    const clean = await S.walkTwice(p, ids);
    res.push(W.walkLine('#1226 every screen of universe.json opens (local build)', clean));
    ok('#1226 the clean walk covers every universe screen', clean.total === ids.length && ids.length >= 12 && clean.broken.length === 0, clean.broken.join(' | '));
    const seeded = await S.walkTwice(p, ids, { openers: Object.assign({}, S.SCREENS_OPEN, { sKing: async () => { throw new Error('seeded'); }, sTal: async pg => { await pg.evaluate(() => { window.TAL.openHub(); document.querySelector('#sTal').hidden = true; }); } }) });
    ok('#1226 a seeded broken screen fails the walk and is named (opener throws, screen not shown)', seeded.broken.length === 2 && seeded.broken.some(x => x === 'sKing: seeded') && seeded.broken.some(x => /^sTal: did not open/.test(x)), seeded.broken.join(' | '));
    ok('#1226 the walk line names the broken screens', /^FAIL .*2 break it: .*sKing.*sTal/.test(W.walkLine('r', seeded)), W.walkLine('r', seeded));
    errs.length = e0; }
  // #2170: every talents-city screen (the hub, each door, each building, 'something else') has a clear back control (uniqueness against the home button is not checked): visible, at least 44x44, labelled, the same place as everywhere, and a tap on it goes one level up
  sec('talents screens back control (#2170)');
  { let SAME = null;// #4400: the expected back position is read from the reference screen (the hub: first in TC), not hard-coded
    const TC = await p.evaluate(() => ['hub', 'other', ...window.TAL.GROUPS.map((g, i) => 'g' + i), ...window.TAL.BUILD.map(x => 'b:' + x.id)]);
    const open = id => p.evaluate(id => { document.querySelector('#ov').hidden = true; const T = window.TAL; if (id === 'hub') T.openHub(); else if (id === 'other') T.otherDay(); else if (/^g\d/.test(id)) T.openGroup(T.GROUPS[+id.slice(1)]); else T.openBuilding(T.BUILD.find(x => 'b:' + x.id === id)); }, id);
    const here = () => p.evaluate(() => !document.querySelector('#sTal').hidden && !!document.querySelector('#sTal .whead'));
    const w5 = await W.walkScreens(TC, async id => { await open(id); await L.sleep(120); }, async id => {
      if (!(await here())) return true;   // a building with one activity opens it straight away: the activity screens are walked above
      const r = await p.evaluate(() => { const e = document.getElementById('btnBack'), q = e.getBoundingClientRect(); const t = document.elementFromPoint(q.x + q.width / 2, q.y + q.height / 2);
        return { vis: !e.hidden && getComputedStyle(e).visibility === 'visible', w: q.width, h: q.height, x: Math.round(q.x), y: Math.round(q.y), hit: !!t && (t === e || e.contains(t)), lab: (e.getAttribute('aria-label') || '').trim() }; });
      if (!r.vis || !r.hit) return 'no visible back control';
      if (r.w < 44 || r.h < 44) return 'back control too small ' + r.w + 'x' + r.h;
      if (!r.lab) return 'back control has no label';
      if (!SAME) SAME = { x: r.x, y: r.y };   // the first screen walked (the hub) is the reference place
      return r.x === SAME.x && r.y === SAME.y ? true : 'back control in another place ' + r.x + ',' + r.y; });
    res.push(W.walkLine('#2170 every talents screen has one clear back control', w5));
    // a tap on it: door -> hub, hub -> home map
    await open('g0'); await L.sleep(120); await p.click('#btnBack'); await L.sleep(150);
    ok('#2170 back from a door goes to the talents hub', await p.evaluate(() => !!document.querySelector('#sTal .gdoors') && !document.querySelector('#sTal').hidden));
    await p.click('#btnBack'); await L.sleep(200);
    ok('#2170 back from the hub goes home', await p.evaluate(() => document.querySelector('#sTal').hidden));
    // voice and forward still work from the hub: it has its spoken line and no stray forward button
    await open('hub'); await L.sleep(150);
    ok('#2170 the hub still has its spoken line and no stray forward button', await p.evaluate(() => /עִיר/.test(window.OREN.sayNow || '') && getComputedStyle(document.getElementById('btnFwd')).visibility === 'hidden'));
  }
  ok('no page errors', !errs.length, errs.slice(0, 3).join(' | '));
  await b.close();
  L.finish('walk', res);
})();
