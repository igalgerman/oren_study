// Simplicity G1/G6/G7 in the core: kid activity top bar has back + repeat + the music/sound button (#610); hubs keep home/gems; tap targets >=44px.
const L = require('./lib');
const { chromium } = require('playwright');
(async () => {
  const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
  const b = await chromium.launch();
  const ctx = await b.newContext(L.VIEWPORT);
  await ctx.addInitScript(() => { try { localStorage.clear(); } catch (e) {} window.__fast = true; });
  const p = await ctx.newPage(); const errs = []; p.on('pageerror', e => errs.push(e.message));
  await p.goto(L.URL); await L.noCoach(p);
  const vis = sel => p.evaluate(s => { const e = document.querySelector(s); return !!e && e.offsetParent !== null && getComputedStyle(e).display !== 'none'; }, sel);
  const bar = async () => ({ gems: await vis('#gemc'), music: await vis('#btnMusic'), home: await vis('#btnHome'), chip: await p.evaluate(() => [...document.querySelectorAll('#hudMid .chip')].some(e => e.offsetParent !== null)), say: await vis('#btnSay'), back: await vis('#btnBack') });
  await p.evaluate(() => { const O = window.OREN; O.save.story.intro = 1; window.TAL.S().prof = { an: 'cat', col: '#3a8fc4', love: 'art' }; window.TAL.openHub(); });
  let t = await bar();
  ok('G1 hub keeps gems/music/title area', t.gems && t.music, JSON.stringify(t));
  await p.evaluate(() => window.TAL.quiz ? 0 : 0);
  await p.evaluate(() => window.TAL.openBuilding(window.TAL.BUILD[0]));
  await p.evaluate(() => { const O = window.OREN; O.setScreen('sTal', 'city', () => {}); window.TAL.hudT('בְּדִיקָה', ''); });
  t = await bar();
  ok('G1 activity: gems hidden', !t.gems, JSON.stringify(t));
  ok('#610 owner rule: the music/sound button stays on activity screens', t.music, JSON.stringify(t));
  ok('G1 activity: home hidden', !t.home, JSON.stringify(t));
  ok('G1 activity: title chip hidden', !t.chip, JSON.stringify(t));
  ok('G1 activity: back + repeat stay', t.back && t.say, JSON.stringify(t));
  await p.evaluate(() => { window.OREN.setScreen('sTal', 'valley', () => {}); window.OREN.hud(''); });
  t = await bar();
  ok('G1 leaving the activity restores gems + music', t.gems && t.music, JSON.stringify(t));
  // #610: the button on an activity screen has the same 3 states (music / effects only / quiet), and the choice is kept after a reload
  { await p.evaluate(() => { window.OREN.setScreen('sTal', 'city', () => {}); window.TAL.hudT('בְּדִיקָה', ''); });
    const st = []; for (let k = 0; k < 3; k++) { await p.click('#btnMusic'); st.push(await p.evaluate(() => [window.OREN.save.snd, document.querySelector('#btnMusic').title])); }
    ok('#610 activity: the button cycles music -> effects only -> quiet', new Set(st.map(x => x[0])).size === 3 && st.every(x => x[1]), JSON.stringify(st));
    }
  // G7: top-bar buttons are at least 44px
  const sz = await p.evaluate(() => ['#btnBack', '#btnSay', '#btnMusic'].map(s => { const e = document.querySelector(s); return Math.min(e.offsetWidth, e.offsetHeight); }));   // layout size: the press bounce (#1014) scales a button for 0.3 s after a tap, that does not count
  ok('G7 top-bar buttons >=44px', sz.every(x => x >= 44), sz.join(','));

  /* ---------- P1 (docs/simplicity-spec.md) ---------- */
  await p.evaluate(() => { const O = window.OREN; O.save.set = { brk: 0, hide: {} }; O.save.prof = { an: 'cat', col: '#3a8fc4', love: 'art' }; window.__said = []; const o = O.say; O.say = (t, ...a) => { window.__said.push(String(t)); return o(t, ...a); }; });
  // P1.1 number series: the missing item is a "?" slot, the answer is not shown
  let r = await p.evaluate(() => { const T = window.TAL; T.ACT['think-ser'].run(() => window.OREN.showMap()); const q = window.__think.q; const sl = [...document.querySelectorAll('#sTal .thser .thi')];
    return { n: sl.length, miss: sl.filter(e => e.classList.contains('miss')).map(e => e.textContent.trim()), atQi: (sl[q.qi] || {}).textContent || '' }; });
  ok('P1.1 series: one "?" slot where the answer goes', r.miss.length === 1 && r.miss[0] === '?' && r.atQi.trim() === '?', JSON.stringify(r));
  // P1.2 "something else": at most 6 big tiles (math, the doors, together), no list of every building; a door drills down
  r = await p.evaluate(() => { const T = window.TAL; delete T.S().daily; T.otherDay(); const names = [...document.querySelectorAll('#sTal .dall .dcard b')].map(x => x.textContent);
    return { names, groups: T.GROUPS.filter(g => names.includes(g.n)).length, blds: T.BUILD.filter(b => names.includes(b.name)).length }; });
  ok('P1.2 something else: <= 6 big tiles (topic tiles + the arcade, #1002)', r.names.length >= 4 && r.names.length <= 6, JSON.stringify(r.names));
  ok('P1.2 something else: the doors, not every building', r.groups >= 2 && r.blds === 0, JSON.stringify(r));
  // #1002: no round journey / city / kingdom / jump buttons any more; the arcade is one of the tiles
  r = await p.evaluate(() => ({ round: document.querySelectorAll('#sTal .door,#sTal .doors2').length, arcade: [...document.querySelectorAll('#sTal .dall .dcard b')].filter(b => b.textContent.includes('אַרְקֵייד')).length }));
  ok('#1002 something else: no round door buttons, one arcade tile', r.round === 0 && r.arcade === 1, JSON.stringify(r));
  // #3113 desktop: six tiles are 3 per row (3x2); the top bar has the back arrow (not home) on "something else"; the arcade tile's back returns to "something else" (#3135: not home)
  r = await p.evaluate(async () => { const T = window.TAL, O = window.OREN, sl = ms => new Promise(x => setTimeout(x, ms)); delete T.S().daily; T.otherDay(); await sl(100);
    const cards = [...document.querySelectorAll('#sTal .dall .dcard')], tops = [...new Set(cards.map(c => c.offsetTop))], first = cards.filter(c => c.offsetTop === tops[0]).length;
    const icon = (() => { const d = document.createElement('div'); d.innerHTML = O.ICON.home; return document.querySelector('#btnBack').innerHTML !== d.innerHTML; })(), n = cards.length, ar = document.querySelector('#sTal [data-act="o:arcade"]'); if (ar) ar.click(); await sl(300); O.backTo(); await sl(300);
    return { n, rows: tops.length, first, icon, backOther: !!document.querySelector('#sTal [data-act="o:arcade"]') }; });
  ok('#3113 something else: 3 tiles per row, back arrow in the top bar, back from the arcade returns to \'something else\' (#3135)', r.icon && r.backOther && r.first === Math.min(3, r.n) && r.rows === Math.ceil(r.n / 3), JSON.stringify(r));
  // #1002: nothing becomes unreachable: every building that has a mission is behind a tile (or inside a tile's own drill-down)
  // #4505 a tile draws the next screen inside the click itself, so one turn of the event loop between clicks is enough (~150 clicks: fixed 30-80 ms sleeps cost ~18 s)
  r = await p.evaluate(async () => { const T = window.TAL, sl = ms => new Promise(x => setTimeout(x, ms)); const title = () => (document.querySelector('#sTal .whead h1') || {}).textContent;
    const cards = () => [...document.querySelectorAll('#sTal .dall .dcard')]; T.otherDay(); const n = cards().length; const reach = new Set();
    for (let i = 0; i < n; i++) { T.otherDay(); await sl(0); const t0 = title(); cards()[i].click(); await sl(0);
      if (title() !== t0 && document.querySelector('#sTal .dall')) { /* #3179 a subject shows 3 topics and an "עוֹד" tile for the next 3: walk every page */ for (let pg = 0; pg < 4; pg++) { const m = cards().length; for (let j = 0; j < m; j++) { T.otherDay(); await sl(0); cards()[i].click(); await sl(0); for (let q = 0; q < pg; q++) { document.querySelector('#sTal [data-act^="o:more:"]').click(); await sl(0); } const c = cards()[j]; if (!c || /^o:more:/.test(c.dataset.act)) continue; c.click(); await sl(0); reach.add((T.S().daily || {}).ch); if (document.querySelector('#sTal .acts') && /^o:b:/.test(c.dataset.act)) reach.add(c.dataset.act.slice(2)); /* #3241 art / blocks: the tile opens the building's own menu */ } T.otherDay(); await sl(0); cards()[i].click(); await sl(0); for (let q = 0; q <= pg; q++) { const mo = document.querySelector('#sTal [data-act^="o:more:"]'); if (!mo) break; mo.click(); await sl(0); } } }
      else reach.add((T.S().daily || {}).ch); }
    const need = T.BUILD.filter(b => T.dailyPool().some(a => T.ACT[a].b.id === b.id)).map(b => b.id);
    const have = id => reach.has('b:' + id) || [...reach].some(c => /^[a-z]/.test(c) && !/^b:|^math$|^tog$/.test(c) && T.GROUPS.find(g => g.id === c && g.ids.includes(id)));
    return { missing: need.filter(id => !have(id)), reach: [...reach] }; });
  ok('#1002 every building with a mission is still reachable from something else', r.missing.length === 0, JSON.stringify(r));
  // #1002 review + #1003: the kingdom stays reachable (with a daily path too): the math world screen has a visible kingdom button that opens it (hero inside)
  r = await p.evaluate(async () => { const T = window.TAL, O = window.OREN, sl = ms => new Promise(x => setTimeout(x, ms)); delete T.S().daily; O.WORLDS.forEach(w => { O.save.story[w.id + '-in'] = 1; }); T.otherDay(); await sl(30);
    const m = [...document.querySelectorAll('#sTal .dall .dcard')].find(x => x.textContent.includes('חֶשְׁבּוֹן')); if (m) m.click(); await sl(150);
    const path = ((T.S().daily || {}).t || []).length; document.querySelector('#ov').hidden = true; O.showJourney(); await sl(150);
    const world = !document.querySelector('#sWorld').hidden; const k = [...document.querySelectorAll('#sWorld .topbar .tool')].find(x => x.textContent.includes('הַמַּמְלָכָה'));
    const vis = !!k && k.offsetParent !== null; if (k) k.click(); await sl(150);
    return { math: !!m, path, world, vis, king: !document.querySelector('#sKing').hidden, hero: !!document.querySelector('#sKing .kmine .tool') }; });
  ok('#1002 something else -> math: the world screen shows a kingdom button that opens the kingdom (hero inside)', r.math && r.path > 0 && r.world && r.vis && r.king && r.hero, JSON.stringify(r));
  await p.evaluate(() => { const T = window.TAL; delete T.S().daily; T.otherDay(); }); await L.sleep(100);
  await p.evaluate(() => { const c = [...document.querySelectorAll('#sTal .dall .dcard')].find(x => x.textContent.includes('חוֹקְרִים')); if (c) c.click(); }); await L.sleep(200);
  r = await p.evaluate(() => { const T = window.TAL; const g = T.GROUPS.find(x => x.id === 'explore'); return { names: [...document.querySelectorAll('#sTal .dall .dcard:not([data-act^="o:more:"]) b')].map(x => x.textContent), ids: g.ids.map(id => (T.BUILD.find(b => b.id === id) || {}).name) }; });
  ok('P1.2 a door drills down to its buildings', r.names.length >= 2 && r.names.every(n => r.ids.includes(n)), JSON.stringify(r));
  await p.evaluate(() => { const c = document.querySelector('#sTal .dall .dcard'); if (c) c.click(); }); await L.sleep(200);
  r = await p.evaluate(() => String((window.TAL.S().daily || {}).ch));
  ok('P1.2 picking a building builds the day from it', /^b:/.test(r), r);
  // P1.3 explore door: <= 5 buildings (#2208: the Thinking Games World is a peer entry by owner order), no "0/24" star counts
  r = await p.evaluate(() => { const T = window.TAL; T.openGroup(T.GROUPS.find(g => g.id === 'explore')); const c = [...document.querySelectorAll('#sTal .bld')]; return { n: c.length, txt: c.map(x => x.textContent) }; });
  ok('P1.3 explore door: <= 5 buildings (#2208 owner order: new peer entry)', r.n >= 2 && r.n <= 5, JSON.stringify(r));
  ok('P1.3 building cards: no "0/24" counts', !r.txt.some(t => /\d+\/\d+/.test(t)), JSON.stringify(r.txt));
  // P1.4 building screen: description spoken not shown, <= 4 tiles at first, one more after trying them all, no word race in the kid menu
  r = await p.evaluate(() => { const T = window.TAL; const b = T.BUILD.find(x => x.id === 'read'); window.__said = []; T.openBuilding(b);
    return { lsent: !!document.querySelector('#sTal .lsent'), tiles: [...document.querySelectorAll('#sTal .actc .an')].map(e => e.textContent), say: T.plainHe(window.OREN.sayNow), blurb: T.plainHe(b.blurb) }; });
  ok('P1.4 building: no description box', !r.lsent, JSON.stringify(r));
  ok('P1.4 building: description is spoken', r.say.includes(r.blurb.slice(0, 10)), r.say);
  ok('P1.4 building: <= 4 tiles at first', r.tiles.length >= 1 && r.tiles.length <= 4, JSON.stringify(r.tiles));
  ok('P1.4 library: no word race (⏱️) for the kid', !r.tiles.some(t => t.includes('מֵרוֹץ')), JSON.stringify(r.tiles));
  r = await p.evaluate(() => { const T = window.TAL; const b = T.BUILD.find(x => x.id === 'read'); T.openBuilding(b); const shown = [...document.querySelectorAll('#sTal .actc')].length;
    const ids = b.acts.filter(a => (!a.avail || a.avail()) && !a.noMenu).slice(0, 8).map(a => a.id); ids.slice(0, shown).forEach(id => { T.S().tl[id] = { s: 1, n: 1 }; });
    T.openBuilding(b); const after = document.querySelectorAll('#sTal .actc').length; T.S().set.all = 1; T.openBuilding(b); const all = document.querySelectorAll('#sTal .actc').length; delete T.S().set.all;
    return { shown, after, all }; });
  ok('P1.4 building: one more tile opens after trying the shown ones', r.after === r.shown + 1, JSON.stringify(r));
  ok('P1.4 building: parent "all open" shows every tile', r.all > r.after, JSON.stringify(r));
  // P1.5 math question: no "challenge" chip, no "לִמּוּד" text button; at most one small 💡
  r = await p.evaluate(() => new Promise(res => { const O = window.OREN; const lv = O.ALLLV.find(l => l.type === 'chal' && (l.u.lesson || l.u.table || l.u.div)); O.save.story[lv.w.id + '-in'] = 1; O.startLevel(lv);
    setTimeout(() => { const s = document.querySelector('#sPlay'); const hb = [...s.querySelectorAll('.hintrow button')]; res({ badge: !!s.querySelector('.badge'), lsn: /לִמּוּד/.test(s.querySelector('.left').textContent), hb: hb.map(b => b.textContent.trim()) }); }, 600); }));
  ok('P1.5 question: no "challenge" chip', !r.badge, JSON.stringify(r));
  ok('P1.5 question: no "לִמּוּד" text button, at most one small 💡', !r.lsn && r.hb.length <= 1 && r.hb.every(t => t === '💡'), JSON.stringify(r));
  // P1.6 nikud ladder intro: the examples are display-only
  r = await p.evaluate(() => { window.GAPS.nikIntro(0, () => window.OREN.showMap()); const ex = [...document.querySelectorAll('#sTal .gp-ex')]; return { n: ex.length, tap: ex.some(e => e.onclick), btn: document.querySelectorAll('#sTal .bigbtn').length }; });
  ok('P1.6 nikud intro: examples display-only, one start button', r.n > 0 && !r.tap && r.btn === 1, JSON.stringify(r));
  // P1.7 reading comprehension: spoken instruction, one audio control (the top 🔊)
  r = await p.evaluate(() => new Promise(res => { window.__said = []; window.TAL.ACT['read-rc'].run(() => window.OREN.showMap());
    setTimeout(() => { const s = document.querySelector('#sTal'); res({ said: window.__said.slice(), say: window.OREN.sayNow, cardBtns: s.querySelectorAll('.tqc button').length }); }, 900); }));
  ok('P1.7 reading: the instruction is spoken', r.said.some(t => /קְרָא|קרא/.test(t) && /תְּשׁוּבָה|תשובה/.test(t)), JSON.stringify(r.said));
  ok('P1.7 reading: one audio control (no button inside the card), 🔊 has something to say', r.cardBtns === 0 && !!r.say, JSON.stringify(r));
  // P1.8 colour mixing: the next button only after a mix
  r = await p.evaluate(() => { window.TAL.ACT['art-mix'].run(() => window.OREN.showMap()); const go = () => { const b = document.querySelector('#sTal .btnrow .bigbtn'); return !!b && !b.hidden && b.offsetParent !== null; };
    const before = go(); const m = document.querySelectorAll('#sTal .mixb'); m[0].click(); m[1].click(); return { before, after: go() }; });
  ok('P1.8 colour mixing: next button only after mixing', !r.before && r.after, JSON.stringify(r));
  // P1.9 breaks: one counter, no clock digits; the button fills as progress (also meals)
  r = await p.evaluate(() => { const H = window.HEALTH; const info = () => { const e = document.querySelector('.hlock'); const b = e.querySelector('.hback'); return { clock: /\d+:\d\d/.test(e.textContent), counters: e.querySelectorAll('.hcnt,.hcd').length, fill: b.style.getPropertyValue('--p') }; };
    const j = (H.showBreak('jump'), info()); const w = (H.showBreak('water'), info()); const m = (H.showMeal(H.MEALS ? H.MEALS[0][0] : 'b'), info()); document.querySelectorAll('.hlock').forEach(e => { clearInterval(e._iv); e.remove(); }); document.body.classList.remove('hlocked'); return { j, w, m }; });
  ok('P1.9 jump break: one counter, no clock', !r.j.clock && r.j.counters === 1, JSON.stringify(r.j));
  ok('P1.9 water break / meal: no clock digits', !r.w.clock && !r.m.clock && r.w.counters === 0 && r.m.counters === 0, JSON.stringify([r.w, r.m]));
  ok('P1.9 break and meal buttons fill as progress', [r.j, r.w, r.m].every(x => x.fill !== ''), JSON.stringify(r));
  /* ---------- P2 kid (docs/simplicity-spec.md) ---------- */
  const btns = () => p.evaluate(() => [...document.querySelectorAll('#sTal button')].filter(b => b.offsetParent !== null).map(b => b.textContent.replace(/\s+/g, ' ').trim()).filter(t => t !== '🔊' && !/הַרְאֵה לִי שׁוּב/.test(t)));   // the small lesson 'show me again' (#258) is not a main action
  // P2.1 code robot: one big "שָׁלָב N ▶" (the next unfinished level), no level grid
  r = await p.evaluate(() => { const T = window.TAL; T.S().code = { 0: 3, 1: 2 }; T.ACT['code-maze'].run(() => window.OREN.showMap()); return { grid: document.querySelectorAll('#sTal .lvb').length, go: [...document.querySelectorAll('#sTal .lvgo')].map(b => b.textContent.trim()) }; });
  ok('P2.1 code menu: no level tiles, one big "שָׁלָב 3" button', r.grid === 0 && r.go.length === 1 && /שָׁלָב 3\b/.test(r.go[0]), JSON.stringify(r));
  ok('P2.1 code menu: that is the only button', (await btns()).length === 1, JSON.stringify(await btns()));
  await p.evaluate(() => document.querySelector('#sTal .lvgo')?.click()); await L.sleep(150);
  ok('P2.1 code menu: the button opens level 3', await p.evaluate(() => !!document.querySelector('#sTal .cboard') && /שָׁלָב 3\b/.test(document.querySelector('#hud').textContent)), await p.evaluate(() => document.querySelector('#hud').textContent));
  // typing course (#1729): one big start button
  r = await p.evaluate(() => { const T = window.TAL; T.S().typ = { best: {}, wpm: 0, c: { 0: 2 } }; T.ACT['type-lessons'].run(() => window.OREN.showMap()); return { tiles: document.querySelectorAll('#sTal .actc').length, go: [...document.querySelectorAll('#sTal .lvgo')].map(b => b.textContent.trim()), lsent: !!document.querySelector('#sTal .lsent') }; });
  ok('P2.1 typing: no lesson tiles, one big start button', r.tiles === 0 && r.go.length === 1 && /בּוֹא נִלְמַד לְהַקְלִיד/.test(r.go[0]) && !r.lsent, JSON.stringify(r));
  ok('P2.1 typing: that is the only button', (await btns()).length === 1, JSON.stringify(await btns()));
  // P2.2 pixel editor: 8 colours, 3 tools, one "שְׁמֹר"
  r = await p.evaluate(() => { window.TAL.ACT['art-draw'].run(() => window.OREN.showMap()); const s = document.querySelector('#sTal');
    return { sw: s.querySelectorAll('.pxpal .sw').length, tools: [...s.querySelectorAll('.pxtools .tbtn')].map(b => b.textContent.trim()), big: [...s.querySelectorAll('.btnrow button:not(.bwshow)')].map(b => b.textContent.trim()) }; });
  ok('P2.2 pixel editor: 8 colours', r.sw === 8, JSON.stringify(r));
  ok('P2.2 pixel editor: 3 tools', r.tools.length === 3, JSON.stringify(r.tools));
  ok('P2.2 pixel editor: one "שְׁמֹר" button', r.big.length === 1 && r.big[0] === 'שְׁמֹר', JSON.stringify(r.big));
  // P2.3 colour by number: 6x6, 2-3 colours, single-digit numbers, text >= 18px
  r = await p.evaluate(() => { const T = window.TAL; const out = []; for (let k = 0; k < 8; k++) { T.S().tl['art-cbn'] = { s: 1, n: k }; T.ACT['art-cbn'].run(() => window.OREN.showMap()); const s = document.querySelector('#sTal');
    const cells = [...s.querySelectorAll('.cbn .cbc')]; const txt = cells.filter(c => !c.classList.contains('bg')).map(c => c.textContent);
    out.push({ n: cells.length, cols: s.querySelectorAll('.cleg .lg').length, nums: Object.values(window.__cbn.ans), multi: txt.filter(t => /\d\d/.test(t)), fs: Math.min(...cells.filter(c => !c.classList.contains('bg')).map(c => parseFloat(getComputedStyle(c).fontSize))) }); } delete T.S().tl['art-cbn']; return out; });
  ok('P2.3 colour by number: 6x6 grid', r.every(x => x.n === 36), JSON.stringify(r.map(x => x.n)));
  ok('P2.3 colour by number: 2-3 colours', r.every(x => x.cols >= 2 && x.cols <= 3), JSON.stringify(r.map(x => x.cols)));
  ok('P2.3 colour by number: single-digit numbers only', r.every(x => x.nums.every(n => n >= 1 && n <= 9) && !x.multi.length), JSON.stringify(r.map(x => [x.nums, x.multi])));
  ok('P2.3 colour by number: cell text >= 18px', r.every(x => x.fs >= 18), JSON.stringify(r.map(x => x.fs)));
  // P2.4 piano: first a choice of two big buttons; free play has no recording; song lights the key, no note names
  r = await p.evaluate(() => { window.TAL.ACT['mus-piano'].run(() => window.OREN.showMap()); const s = document.querySelector('#sTal');
    return { modes: [...s.querySelectorAll('.pmode')].map(b => b.textContent.trim()), keys: s.querySelectorAll('.piano').length, all: [...s.querySelectorAll('button')].filter(b => b.textContent.trim() !== '🔊').length }; });
  ok('P2.4 piano: a choice screen with two big buttons 🎹 / 🎵', r.modes.length === 2 && r.modes[0].includes('🎹') && r.modes[1].includes('🎵') && r.keys === 0 && r.all === 2, JSON.stringify(r));
  r = await p.evaluate(() => { document.querySelectorAll('#sTal .pmode')[0]?.click(); const s = document.querySelector('#sTal');
    return { keys: s.querySelectorAll('.piano .pw').length, rec: /הַקְלָטָה|הַשְׁמָעָה/.test(s.textContent), songs: s.querySelectorAll('.acts .actc').length, extra: [...s.querySelectorAll('button')].filter(b => !b.closest('.piano') && !b.classList.contains('bwshow') && b.textContent.trim() !== '🔊').length }; });
  ok('P2.4 piano free play: keys + one save button (#1022), no recording, no song list', r.keys >= 8 && !r.rec && !r.songs && r.extra === 1, JSON.stringify(r));
  r = await p.evaluate(() => { window.TAL.ACT['mus-piano'].run(() => window.OREN.showMap()); document.querySelectorAll('#sTal .pmode')[1]?.click(); const s = document.querySelector('#sTal'); const P = window.__piano;
    const lit = [...s.querySelectorAll('.piano .next')].map(k => +k.dataset.m); const names = ['דּוֹ', 'רֶה', 'מִי', 'פָה', 'סוֹל', 'לָה', 'סִי']; return { song: !!P.song, lit, want: P.song && P.song[1][P.pos], noteText: names.filter(n => s.textContent.includes(n)) }; });
  ok('P2.4 piano song: the key to press is lit', r.song && r.lit.length === 1 && r.lit[0] === r.want, JSON.stringify(r));
  ok('P2.4 piano song: no note-name text', !r.noteText.length, JSON.stringify(r.noteText));

  // #1022 a small studio: drawings and short piano tunes are kept; one gallery shows and plays them again
  {
    r = await p.evaluate(() => { const T = window.TAL, s = T.S(); s.art = []; s.tunes = []; delete s.kpic; T.ACT['art-draw'].run(() => window.OREN.showMap());
      window.__art.paint(0, 2); window.__art.paint(17, 5); window.__art.save();
      T.ACT['mus-piano'].run(() => window.OREN.showMap()); document.querySelectorAll('#sTal .pmode')[0].click();
      const sv = [...document.querySelectorAll('#sTal button')].filter(b => !b.closest('.piano') && !b.classList.contains('bwshow') && b.textContent.trim() !== '🔊');
      sv[0].click(); const empty = s.tunes.length;   // nothing played yet: nothing saved
      [60, 62, 64, 60].forEach(m => window.__piano.press(m)); sv[0].click();
      return { saveBtns: sv.length, empty, tunes: JSON.parse(JSON.stringify(s.tunes)), art: s.art.length }; });
    ok('#1022 piano free play: nothing played = nothing saved; one tap saves the tune (the notes in order)', r.saveBtns === 1 && r.empty === 0 && r.tunes.length === 1 && JSON.stringify(r.tunes[0]) === '[60,62,64,60]', JSON.stringify(r));
    ok('#1022 the drawing was saved by the existing button', r.art === 1, JSON.stringify(r));
    r = await p.evaluate(() => { const T = window.TAL, s = T.S(); s.tunes = []; T.ACT['mus-piano'].run(() => window.OREN.showMap()); document.querySelectorAll('#sTal .pmode')[0].click();
      const sv = [...document.querySelectorAll('#sTal button')].filter(b => !b.closest('.piano') && b.textContent.trim() !== '🔊')[0];
      for (let i = 0; i < 40; i++) window.__piano.press(60 + (i % 5)); sv.click(); const n = s.tunes[0].length;
      for (let k = 0; k < 9; k++) { window.TAL.ACT['mus-piano'].run(() => window.OREN.showMap()); document.querySelectorAll('#sTal .pmode')[0].click();
        const b2 = [...document.querySelectorAll('#sTal button')].filter(b => !b.closest('.piano') && b.textContent.trim() !== '🔊')[0]; window.__piano.press(60 + k % 3); window.__piano.press(62); b2.click(); }
      return { n, count: s.tunes.length, last: s.tunes[s.tunes.length - 1].length, bytes: JSON.stringify(s.tunes).length }; });
    ok('#1022 caps: a tune keeps at most 24 notes, at most 6 tunes (the oldest goes)', r.n === 24 && r.count === 6 && r.last === 2 && r.bytes < 800, JSON.stringify(r));
    r = await p.evaluate(() => { const T = window.TAL, s = T.S(); for (let k = 0; k < 14; k++) { window.TAL.ACT['art-draw'].run(() => window.OREN.showMap()); window.__art.paint(k, 2 + k % 6); window.__art.save(); } return { art: s.art.length, max: Math.max(...s.art.map(x => x.length)) }; });
    ok('#1022 caps: at most 12 drawings of 256 cells', r.art === 12 && r.max === 256, JSON.stringify(r));
    // the gallery: one place, drawings + tunes
    r = await p.evaluate(() => { const T = window.TAL, s = T.S(); s.tunes = [[60, 62, 64], [67, 65]]; T.ACT['art-gal'].run(() => window.OREN.showMap());
      const g = document.querySelector('#sTal');
      return { pics: g.querySelectorAll('.glpic svg').length, tunes: g.querySelectorAll('.gltune').length, inArt: T.BUILD.find(b => b.id === 'art').acts.some(a => a.id === 'art-gal'), long: !!T.ACT['art-gal'].long, pool: T.dailyPool().includes('art-gal'), said: window.OREN.sayNow }; });
    ok('#1022 the gallery shows every saved drawing and every saved tune; it lives in the art studio, never on the daily path', r.pics === 12 && r.tunes === 2 && r.inArt && r.long && !r.pool && /\S/.test(r.said), JSON.stringify(r));
    await L.shot(p, { path: require('path').join(L.SHOTDIR, `1022-gallery-${L.variant}.png`) });
    r = await p.evaluate(async () => { const T = window.TAL; window.__heard = []; const pm = T.playMidi; T.playMidi = (m, ...a) => { window.__heard.push(m); return pm(m, ...a); };
      document.querySelectorAll('#sTal .gltune')[0].click(); await new Promise(r => setTimeout(r, 1500)); T.playMidi = pm; return window.__heard; });
    ok('#1022 tapping a tune plays its notes again, in order', JSON.stringify(r) === '[60,62,64]', JSON.stringify(r));
    r = await p.evaluate(() => { const T = window.TAL, s = T.S(); s.art = []; s.tunes = []; T.ACT['art-gal'].run(() => window.OREN.showMap()); const g = document.querySelector('#sTal'); return { pics: g.querySelectorAll('.glpic').length, tunes: g.querySelectorAll('.gltune').length, text: g.textContent.trim().length > 5, imp: g.textContent.includes('וּשְׁמֹר') && !g.textContent.includes('וְשָׁמֹר') }; });
    ok('#1022 an empty gallery says so (no empty boxes), with the imperative וּשְׁמֹר', r.pics === 0 && r.tunes === 0 && r.text && r.imp, JSON.stringify(r));
    r = await p.evaluate(() => { const O = window.OREN, s = O.save; s.tunes = 'junk'; s.art = [3, 'x', '.'.repeat(255) + 'a']; const T = window.TAL; const t = T.S(); T.ACT['art-gal'].run(() => O.showMap()); return { tunes: Array.isArray(t.tunes), pics: document.querySelectorAll('#sTal .glpic').length }; });
    ok('#1022 a broken or foreign save does not break the gallery (bad items are skipped)', r.tunes && r.pics === 1, JSON.stringify(r));
    r = await p.evaluate(() => { const src = [...document.scripts].map(x => x.textContent).join('\n'); const i = src.indexOf("'gems','av'"); return i > 0 && /'tunes'/.test(src.slice(i, i + 200)); });
    ok('#1022 tunes travel with the family save (same merge list as drawings)', r);
    await p.evaluate(() => { const s = window.TAL.S(); s.art = []; s.tunes = []; window.OREN.showMap(); });
  }
  // P2.5 gratitude jar: 6 options
  r = await p.evaluate(() => { window.TAL.ACT['mind-jar'].run(() => window.OREN.showMap()); return document.querySelectorAll('#sTal .thb').length; });
  ok('P2.5 jar: 6 options', r === 6, String(r));
  /* ---------- batch #216: G2 one "▶ הַמְשֵׁךְ", G3 balanced options, G4 one instruction line + one 🔊 ---------- */
  // G2: every kid "next step" button says הַמְשֵׁךְ (no הַבָּא / לַשְּׁאֵלוֹת / לַחִידוֹן / מַמְשִׁיכִים / הַלְאָה ... on a ▶ button)
  { const src = require('fs').readFileSync(require('path').join(L.ROOT, 'index.html'), 'utf8');
    const bad = (src.match(/ICON\.play\s*\+\s*[`'][^`']*<span>(הַבָּא|לַשְּׁאֵלוֹת|לַשְּׁאֵלָה|לַחִידוֹן|לַחִידוֹת|מַמְשִׁיכִים|הַלְאָה|לַמַּסְלוּל|מַתְחִילִים|יוֹצְאִים)[^`']*[`']/g) || []);
    ok('G2 next buttons: always "▶ הַמְשֵׁךְ"', !bad.length, bad.join(' | ')); }
  // balanced rows: never 3+1 (rows differ by at most one, the last row has 2+ when there are several rows)
  const rowsOf = sel => p.evaluate(sel => { const bs = [...document.querySelectorAll(sel)].filter(b => b.offsetParent !== null); const m = {}; bs.forEach(b => { const t = Math.round(b.getBoundingClientRect().top / 8); m[t] = (m[t] || 0) + 1; });
    return Object.keys(m).sort((a, b) => a - b).map(k => m[k]); }, sel);
  const balanced = r => r.length === 1 || (Math.max(...r) - Math.min(...r) <= 1 && r[r.length - 1] >= 2);
  const card = () => p.evaluate(() => { const c = document.querySelector('#sTal .tqc'); const t = c && c.querySelector('.tqi'); const lh = t ? parseFloat(getComputedStyle(t).lineHeight) || parseFloat(getComputedStyle(t).fontSize) * 1.3 : 0;
    return { tqi: t ? t.textContent.trim() : null, top: !!t && c.firstElementChild === t, oneLine: !!t && t.getBoundingClientRect().height <= lh * 1.5, rdb: c ? c.querySelectorAll('.rdb').length : -1,
      say: c ? c.querySelectorAll('.hintbtn').length : -1, lsent: document.querySelectorAll('#sTal .lsent').length }; });
  for (const id of ['read-build', 'write-mix', 'write-spell']) {
    await p.evaluate(id => { window.__said = []; window.TAL.ACT[id].run(() => window.OREN.showMap()); }, id); await L.sleep(300);
    r = await card();
    ok(`G4 ${id}: one instruction line at the top of the card`, r.tqi && r.top && r.oneLine && !r.lsent, JSON.stringify(r));
    ok(`G4 ${id}: one 🔊 in the card`, r.rdb + r.say <= 1, JSON.stringify(r));
    const said = await p.evaluate(() => window.TAL.plainHe(window.OREN.sayNow || ''));
    ok(`G4 ${id}: the instruction is spoken`, said.includes(await p.evaluate(t => window.TAL.plainHe(t), r.tqi || '#')), said);
    const rows = await rowsOf('#sTal .chs .chb');
    ok(`G3 ${id}: letter tiles in balanced rows`, balanced(rows), JSON.stringify(rows));
  }
  // G3: a 4-option question is 4 in a row or 2x2, never 3+1
  await p.evaluate(() => window.TAL.quiz({ id: 'g3test', title: 'בְּדִיקָה', bg: 'city', back: () => window.OREN.showMap(), n: 1, gen: () => ({ pr: '<div class="qq">מָה?</div>', opts: ['אַרְיֵה גָּדוֹל', 'פִּיל אָפֹר', 'גִּ׳ירָפָה', 'זֶבְּרָה'], ans: 0, cls: 'tx' }) })); await L.sleep(200);
  r = await rowsOf('#sTal .chs .chb');
  ok('G3 four options: balanced rows', balanced(r), JSON.stringify(r));
  // G4 story: no per-line 🔊; one 🔊 (read to me) + one "▶ הַמְשֵׁךְ"
  await p.evaluate(() => window.TAL.readStory(0, () => window.OREN.showMap())); await L.sleep(200);
  r = await p.evaluate(() => ({ line: document.querySelectorAll('#sTal .sl .rdb').length, row: [...document.querySelectorAll('#sTal .strow button')].map(b => b.textContent.trim() || b.getAttribute('aria-label')) }));
  ok('G4 story: no per-line 🔊', r.line === 0, JSON.stringify(r));
  ok('G2 story: one 🔊 + "הַמְשֵׁךְ"', r.row.length === 2 && r.row[1] === 'הַמְשֵׁךְ', JSON.stringify(r));
  // G5 (#1003: the 'my way' screen is gone): the way into the math is the world screen: one big "הַמְשֵׁךְ", the times table and the teacher on it; other worlds only with stars
  const jr = () => p.evaluate(() => { const O = window.OREN; O.WORLDS.forEach(w => { O.save.story[w.id + '-in'] = 1; }); O.showJourney(); const cs = [...document.querySelectorAll('#sWorld .worlds > .wcard2')].filter(c => !c.hidden);
    const go = [...document.querySelectorAll('#sWorld .wtop .bigbtn')]; const tools = [...document.querySelectorAll('#sWorld .topbar .tool')].map(t => t.textContent.trim());
    return { shown: !document.querySelector('#sWorld').hidden, oldScreen: !!document.querySelector('#sMap'), n: cs.length, locked: cs.filter(c => c.classList.contains('locked')).length, cur: (document.querySelector('#sWorld h1') || {}).textContent,
      go: go.map(b => b.textContent.trim()), tools, w0: O.WORLDS.filter(w => cs.some(c => c.querySelector('.nm').textContent === w.name) && !w.levels.some(l => O.stars(l.id))).length }; });
  await p.evaluate(() => { const O = window.OREN; O.save.s = {}; O.save.set = { brk: 0, hide: {} }; });
  r = await jr();
  ok('G5 #1003: no "my way" screen; the math opens on the world screen', r.shown && !r.oldScreen, JSON.stringify(r));
  ok('G5 #1003 (fresh): one big "הַמְשֵׁךְ", no other world tiles (no stars yet)', r.go.length === 1 && r.go[0] === 'הַמְשֵׁךְ' && r.n === 0 && r.locked === 0, JSON.stringify(r));
  ok('G5 #1003: the times table and the teacher are on the world screen', r.tools.some(t => t.includes('לוּחַ הַכֶּפֶל')) && r.tools.some(t => t.includes('הַמּוֹרֶה')), JSON.stringify(r));
  r = await p.evaluate(async () => { const O = window.OREN, sl = ms => new Promise(x => setTimeout(x, ms)); const t = n => [...document.querySelectorAll('#sWorld .topbar .tool')].find(x => x.textContent.includes(n));
    t('לוּחַ הַכֶּפֶל').click(); await sl(150); const table = !document.querySelector('#sTable').hidden; document.querySelector('#btnBack').click(); await sl(150); const back1 = !document.querySelector('#sWorld').hidden;
    t('הַמּוֹרֶה').click(); await sl(150); const teach = !document.querySelector('#sTeach').hidden; document.querySelector('#btnBack').click(); await sl(150); const back2 = !document.querySelector('#sWorld').hidden;
    document.querySelector('#sWorld .wtop .bigbtn').click(); await sl(250); const play = !document.querySelector('#sPlay').hidden || !document.querySelector('#sLearn').hidden;
    return { table, back1, teach, back2, play }; });
  ok('G5 #1003: times table, teacher and continue work from the world screen (back returns to it)', r.table && r.back1 && r.teach && r.back2 && r.play, JSON.stringify(r));
  await p.evaluate(() => { const O = window.OREN; [O.WORLDS[0], O.WORLDS[2]].forEach(w => { O.save.s[w.levels[0].id] = 2; }); });
  r = await jr();
  ok('G5 #1003: other worlds with stars show as tiles under the trail (not the current one)', r.n === 1 && r.locked === 0 && r.w0 === 0, JSON.stringify(r));
  await p.evaluate(() => { const O = window.OREN; O.save.set.all = 1; }); r = await jr(); await p.evaluate(() => { delete window.OREN.save.set.all; });
  ok('G5 #1003: parent "all open" shows every other open world', r.n === (await p.evaluate(() => window.OREN.WORLDS.filter(w => w.id !== 'fin').length)) - 1, JSON.stringify(r));
  // G6: the world screen has no "x / N" star count
  await p.evaluate(() => { const O = window.OREN; O.save.story[O.WORLDS[0].id + '-in'] = 1; O.showWorld(O.WORLDS[0]); });
  r = await p.evaluate(() => document.querySelector('#hud').textContent);
  ok('G6 world screen: no "x / N" count', !/\d+\s*\/\s*\d+/.test(r), r);
  // G7 (phone): kid text >= 16px and tap targets >= 44px on the menus (the 🔊 .rdb has a 44px hit area of its own; the parent button is not for the kid)
  if (L.variant === 'phone') {
    const g7 = () => p.evaluate(() => { const out = []; const vis = e => e.offsetParent !== null && getComputedStyle(e).visibility !== 'hidden';
      document.querySelectorAll('#sTal button,#sWorld button').forEach(e => { if (!vis(e) || e.closest('.rdb')) return; const r = e.getBoundingClientRect(); if (r.width < 43.5 || r.height < 43.5) out.push(e.className + ' ' + Math.round(r.width) + 'x' + Math.round(r.height)); });
      document.querySelectorAll('#sTal *,#sWorld *').forEach(e => { if (!vis(e) || e.closest('.statline,.reset')) return; if (![...e.childNodes].some(c => c.nodeType === 3 && /[א-ת]/.test(c.textContent))) return; const fs = parseFloat(getComputedStyle(e).fontSize); if (fs < 16) out.push((e.parentElement.className || '') + '>' + e.tagName + ' ' + fs + 'px'); });
      return [...new Set(out)]; });
    for (const [nm, fn] of [['hub', () => window.TAL.openHub()], ['journey (math world)', () => { const O = window.OREN; O.WORLDS.forEach(w => { O.save.story[w.id + '-in'] = 1; }); O.save.s[O.WORLDS[1].levels[0].id] = 1; O.showJourney(); }], ['world', () => { const O = window.OREN; O.showWorld(O.WORLDS[0]); }],
      ['something else', () => { const T = window.TAL; delete T.S().daily; T.otherDay(); }], ['pixel editor', () => window.TAL.ACT['art-draw'].run(() => window.OREN.showMap())]]) {
      await p.evaluate(fn); await L.sleep(150); r = await g7();
      ok(`G7 phone ${nm}: text >= 16px, taps >= 44px`, !r.length, JSON.stringify(r));
    }
  }
  /* ---------- #8 P3 leftovers (docs/simplicity-spec.md + docs/qa-deep-report.md) ---------- */
  await p.evaluate(() => { document.querySelector('#ov').hidden = true; window.__arc.open(() => {}); }); await L.sleep(150);
  ok('#8 arcade: no "✨ new" tag on the cabinets', await p.evaluate(() => document.querySelectorAll('#sTal .cab').length === 13 && !document.querySelector('#sTal .hs.new') && !/חָדָשׁ/.test(document.querySelector('#sTal .cabs').textContent)));
  await p.evaluate(() => window.__arc.start('frog')); await L.sleep(300);
  r = await p.evaluate(() => { const bg = e => getComputedStyle(e).backgroundColor; const f = document.querySelector('.jb:not(.back)'), m = document.querySelector('.jb.back'); return { f: bg(f), m: bg(m) }; });
  ok('#8 frog: "−1" is quieter than the forward jumps (not yellow)', r.m !== 'rgb(255, 210, 63)' && r.m !== r.f, JSON.stringify(r));
  await p.evaluate(() => { if (window.__arc.cur) window.__arc.cur.stop(); document.querySelector('#ov').hidden = true; });
  // studio (#662): 6 group buttons, big picture options, no hat row, nothing to buy
  const studioCats = first => p.evaluate(f => { window.OREN.save.gems = 0; window.OREN.studio(f, () => {}); return [...document.querySelectorAll('#sStudio .wcat b')].map(e => e.textContent); }, first);
  const s1 = await studioCats(true), s2 = await studioCats(false);
  ok('#662 studio: the same 6 groups on the first visit and later, no hat group', s1.length === 6 && s1.join() === s2.join() && !s1.includes('כּוֹבַע'), s1.join());
  r = await p.evaluate(() => ({ sw: Math.min(...[...document.querySelectorAll('#sStudio .wopt')].map(e => e.getBoundingClientRect().width)) }));
  if (L.variant === 'phone') ok('#8 studio: option pictures >= 44px on the phone', r.sw >= 43.5, String(r.sw));
  // reading: the music note "תָּו" is never a picture to guess
  ok('#8 read-first: "תָּו" has no picture (the note looked like other things)', await p.evaluate(() => !window.READBANK2.words.some(w => w.pic === 'note')));
  // a home mission that asks "how many" ends with "tell dad or mom", so "done" fits
  r = await p.evaluate(() => { window.TAL.dailyEnsure().t[0] = 'rw:num'; window.TAL_step(0); return document.querySelector('#sTal .tspec .lsent').textContent; });
  ok('#8 home mission: "how many?" -> "tell dad or mom", then "done"', /סַפֵּר לְאַבָּא אוֹ לְאִמָּא/.test(r), r);
  // The speed challenge always shows the keypad, below or beside the question area.
  await p.evaluate(() => window.__oren4.playSpeed(window.OREN.WORLDS[0])); await L.sleep(300);
  r = await p.evaluate(() => ({
    question: document.querySelector('#qa').getBoundingClientRect().toJSON(),
    pad: document.querySelector('#pad').getBoundingClientRect().toJSON(),
  }));
  const { question, pad } = r;
  ok('#8 play: keypad below or beside the question area', question.width > 0 && question.height > 0 && pad.width > 0 && pad.height > 0
    && (pad.top >= question.bottom || pad.right <= question.left || pad.left >= question.right), JSON.stringify(r));
  ok('#8 speed challenge: one counter (the time bar), no score box', await p.evaluate(() => !!document.querySelector('#tbar') && !document.querySelector('#sPlay #score')));
  // a stale top-bar label never stays on the next screen
  r = await p.evaluate(() => { const O = window.OREN; document.querySelector('#hudMid').innerHTML = '<div class="chip">old</div>'; O.setScreen('sTal', 'city', () => {}); return document.querySelector('#hudMid').textContent; });
  ok('#8 HUD: the last screen\'s label is cleared on a new screen', !r.includes('old'), r);
  // a building with one activity opens it straight away
  r = await p.evaluate(() => { const T = window.TAL, O = window.OREN; O.save.set.all = 0; O.save.en2 = {}; const b = T.BUILD.find(x => x.id === 'eng'); const n = b.acts.filter(a => (!a.avail || a.avail())).length; T.openBuilding(b); return { n, menu: !!document.querySelector('#sTal .acts') }; });
  ok('#8 one-activity building: no menu, the activity opens', r.n === 1 && !r.menu, JSON.stringify(r));
  // the topic suggestion's "continue playing" is a real button
  r = await p.evaluate(() => { window.HEALTH.day().sug = {}; window.HEALTH.showTopic('read'); const o = document.querySelector('.hlock .hcont'); const cs = o && getComputedStyle(o), chip = document.querySelector('.hlock .hcards .dcard'); const out = o ? { t: o.textContent, h: o.getBoundingClientRect().height, w: o.getBoundingClientRect().width, u: cs.textDecorationLine, bg: cs.backgroundColor, fs: parseFloat(cs.fontSize), ok: getComputedStyle(document.documentElement).getPropertyValue('--ok').trim() } : null; document.querySelectorAll('.hlock').forEach(e => e.remove()); return out; });
  ok('#8 #1725 topic suggestion: "continue playing" is a BIG green main button (>= 60 px tall, >= 24 px text, not the white chip), not a link', r && /לְהַמְשִׁיךְ לְשַׂחֵק/.test(r.t) && r.h >= 60 && r.fs >= 24 && r.w >= 200 && r.bg !== 'rgb(255, 255, 255)' && r.u !== 'underline', JSON.stringify(r));
  /* ---------- #426 rewards: only stars + gems (gems build the kingdom); badges, hats and records are gone ---------- */
  await p.evaluate(() => { document.querySelector('#ov').hidden = true; const O = window.OREN; O.save.story.intro = 1; O.kingdom(); }); await L.sleep(200);
  r = await p.evaluate(() => ({ btn: [...document.querySelectorAll('.kmine .tool')].map(x => x.textContent), wall: typeof window.TAL.badges }));
  ok('#426 kingdom: no badges button, no badge wall', !r.btn.some(t => /תַּגִּים/.test(t)) && r.btn.some(t => /הַגִּבּוֹר/.test(t)) && r.wall === 'undefined', JSON.stringify(r));
  await L.shot(p, { path: require('path').join(L.SHOTDIR, `426-kingdom-${L.variant}.png`) });
  await p.evaluate(() => window.OREN.studio(false, () => {})); await L.sleep(200);
  r = await p.evaluate(() => ({ rows: [...document.querySelectorAll('#sStudio .wcat b')].map(x => x.textContent), price: document.querySelectorAll('#sStudio .pr').length }));
  ok('#426 studio: no hat row, nothing to buy', !r.rows.some(t => /כּוֹבַע/.test(t)) && r.price === 0 && r.rows.length >= 2, JSON.stringify(r));
  await L.shot(p, { path: require('path').join(L.SHOTDIR, `426-studio-${L.variant}.png`) });
  /* ---------- #661 the friend: name, colour, hat, accessory, age (+ kind) ---------- */
  r = await p.evaluate(() => { const O = window.OREN; O.save.av = { hair: 'brown', skin: 'light', shirt: 'blue', pants: 'jeans', pet: 'cat' }; O.save.story.intro = 1; O.persist();
    const NIK = /[ְ-ׇּׁׂ]/, kinds = { kind: Object.keys(O.PETS).length, colour: O.FCOL.length, hat: O.FHAT.length, acc: O.FACC.length, name: O.FNAME.length, age: O.FAGE.length };
    O.save.s = {}; /* 0 stars: the first visit */ O.studio(false, () => {}); const rows = [...document.querySelectorAll('#sStudio .frow')]; const pics = rows.map(x => x.querySelectorAll('button').length);
    const base = O.PET().s(); O.save.av.pcol = 'red'; O.save.av.phat = 'cap'; O.save.av.pacc = 'bow'; O.save.av.pname = 'זִיו'; O.save.av.page = 5;
    const dressed = O.PET().s(), hello = window.TAL.friend(), nm = O.PET().n;
    const texts = O.friendTexts(); return { kinds, pics, titles: rows.map(x => x.querySelector('h4').textContent), changed: base !== dressed && hello === dressed, nm, nik: texts.every(t => NIK.test(t)), nt: texts.length, lockedBtn: document.querySelectorAll('#sStudio .frow .lk').length }; });
  ok('#661 friend: 5+ kinds of choices (kind, colour, hat, accessory, name, age), 4+ options each', Object.values(r.kinds).filter(n => n >= 4).length >= 5, JSON.stringify(r));
  ok('#661 friend: some options are locked until stars are earned', r.lockedBtn >= 3, String(r.lockedBtn));
  ok('#661 friend: colour/hat/accessory change the picture everywhere (home sprite), the chosen name shows, all texts with nikud', r.changed && r.nm === 'זִיו' && r.nik && r.nt >= 8, JSON.stringify(r));
  /* #1550 note 1 (PR #826): the friend screen starts with 3 rows (colour, name, age); hat and accessory join at 3 stars */
  r = await p.evaluate(() => { const O = window.OREN; O.save.s = {}; O.studio(false, () => {}); const rows = [...document.querySelectorAll('#sStudio .frow')]; return { titles: rows.map(x => x.querySelector('h4').textContent), pics: rows.map(x => x.querySelectorAll('button').length) }; });
  ok('#1550 friend screen at 0 stars: 3 rows (colour, name, age), 4+ options each', r.titles.length === 3 && !r.titles.some(t => /כּוֹבַע|קִשּׁוּט/.test(t)) && r.pics.every(n => n >= 4), JSON.stringify([r.titles, r.pics]));
  r = await p.evaluate(() => { const O = window.OREN; O.save.s[O.WORLDS[0].levels[0].id] = 3; O.studio(false, () => {}); const t = [...document.querySelectorAll('#sStudio .frow h4')].map(x => x.textContent); O.save.s[O.WORLDS[0].levels[0].id] = 0; return t; });
  ok('#1550 friend screen at 3 stars: hat and accessory rows join (5 rows)', r.length === 5 && r.some(t => /כּוֹבַע/.test(t)) && r.some(t => /קִשּׁוּט/.test(t)), JSON.stringify(r));
  /* #1550 notes 2+3 (PR #826): age buttons show the digit and the word; a tap says "name, age word" (spoken line tested) */
  r = await p.evaluate(async () => { const O = window.OREN; window.__fast = false; O.save.av.pname = 'זִיו'; O.studio(false, () => {});
    const ab = [...document.querySelectorAll('#sStudio .frow')].find(x => /גִּיל/.test(x.querySelector('h4').textContent)); const btns = [...ab.querySelectorAll('button')];
    const shown = btns.map(b => b.textContent); const said = []; const q = window.__sq, o = q.list.push.bind(q.list); q.list.push = x => { said.push(x.t); return o(x); }; btns.find(b => /^5/.test(b.textContent)).click(); await new Promise(r => setTimeout(r, 100)); q.list.push = o; window.__fast = true; return { shown, said, page: O.save.av.page }; });
  ok('#1550 age buttons show digit + word', r.shown.length === 4 && r.shown.every(t => /\d/.test(t) && /[\u05D0-\u05EA]/.test(t)), JSON.stringify(r.shown));
  ok('#1550 tapping an age says the name and the age word', r.page === 5 && r.said.includes('זִיו, גִּיל חָמֵשׁ'), JSON.stringify(r));
  r = await p.evaluate(() => { const O = window.OREN; O.studio(false, () => {}); window.__saidLast = null; const w = O.say; const names = [...document.querySelectorAll('#sStudio .fname')]; names[0].click(); const sel = document.querySelector('#sStudio .fname.sel'); return { n: O.save.av.pname, sel: sel && sel.textContent, back: Object.values(localStorage).some(v => v.includes('"pname":"' + O.save.av.pname + '"')) }; });
  ok('#661 friend: tapping a name picks it, saves it (in save.av, synced with the hero)', r.n === r.sel && r.back, JSON.stringify(r));
  await p.evaluate(() => { window.OREN.save.av.pcol = 'purple'; window.OREN.save.av.phat = 'wizard'; window.OREN.studio(false, () => {}); }); await L.sleep(200);
  r = await p.evaluate(() => ({ lk: document.querySelectorAll('#sStudio .frow .lk').length, hs: document.documentElement.scrollWidth <= innerWidth + 1 }));
  ok('#661 friend studio: no horizontal overflow', r.hs, JSON.stringify(r));
  await L.shot(p, { path: require('path').join(L.SHOTDIR, `661-friend-${L.variant}.png`), fullPage: true });
  r = await p.evaluate(() => { const T = window.TAL; T.parentPanel('full'); return /תגים/.test(document.querySelector('#sPar').textContent); });
  ok('#426 parent panel: no badge count', !r);
  await p.locator('#sPar .bigbtn', { hasText: 'יציאה' }).click(); await L.sleep(300);
  await p.evaluate(() => { window.__arc.state().best.frog = 5; document.querySelector('#ov').hidden = true; window.__arc.open(() => {}); }); await L.sleep(150);
  ok('#426 arcade cabinets: no record tag', await p.evaluate(() => !/שִׂיא/.test(document.querySelector('#sTal .cabs').textContent) && !document.querySelector('#sTal .hs')));
  const ovRec = () => p.evaluate(() => { const o = document.querySelector('#ov'); const t = o.hidden ? '' : o.textContent; o.hidden = true; return t; });
  await p.evaluate(() => window.__arc.start('frog')); await L.sleep(200); await p.evaluate(() => window.__arc.finish(99)); await L.sleep(300);
  r = await ovRec(); ok('#426 arcade: a new best shows no "record" title', r && !/שִׂיא/.test(r), r);
  await p.evaluate(() => { window.OREN.save.sp = {}; window.__oren4.playSpeed(window.OREN.WORLDS[0]); }); await L.sleep(200);
  await p.evaluate(() => { const q = window.__oren4.play; q.score = 12; q.end = 0; }); await L.sleep(500);
  r = await ovRec(); ok('#426 speed challenge: the end card has no record line', /12/.test(r) && !/שִׂיא/.test(r), r);
  await p.evaluate(() => { window.TAL.S().tl['read-flu'] = { s: 2, n: 1, b: 9 }; window.GAPS.dict = null; window.GAPS.race(() => {}); }); await L.sleep(200);
  r = await p.evaluate(() => document.querySelector('#sTal').textContent);
  ok('#426 word race: the start screen has no record line', !/שִׂיא/.test(r), r);
  await p.evaluate(() => window.GAPS.raceRun(() => {}, null, 9)); await L.sleep(150); await p.evaluate(() => window.__race.end()); await L.sleep(300);
  r = await ovRec(); ok('#426 word race: the end card has no record line', r && !/שִׂיא/.test(r), r);
  // an old save with badges, a bought hat and records still loads; the hat's gems come back once
  r = await p.evaluate(() => { const O = window.OREN; const T1 = Date.now() + 1e6; O.mergeIn({ t: T1, gems: 5, av: { hair: 'black', skin: 'light', shirt: 'green', hat: 'crown', pet: 'cat' }, owned: { none: 1, cap: 1, crown: 1, helmet: 1 }, bdg: { star1: 1 }, sp: { add: 9 }, arc: { best: { frog: 7 }, plays: 3 } });
    const tUp = O.save.t > T1; O.hatsBack(); const a = O.save.gems; O.hatsBack(); const svg = O.AV(); return { a, tUp, b: O.save.gems, hat: O.save.av.hat, svg: /<svg/.test(svg) }; });
  ok('#426 old save: a bought hat is refunded once (crown 60 + helmet 20), the hero still draws', r.a === 85 && r.tUp && r.b === 85 && !r.hat && r.svg, JSON.stringify(r));
  await p.evaluate(() => window.OREN.showMap());
  ok('no page errors', !errs.length, errs.join(' | '));
  // #610 music is OFF by default (owner, 27 Nov): a fresh save is 'effects only' (snd 1); an old save with music (snd 2) moves to 1 once
  // (flag in the save); after that his own choice is kept after a reload. A reload = a new page that starts from the stored save
  // (a file:// page in a test browser sometimes loses its storage on q.reload(), so the stored text is carried over by hand).
  { const page = async stored => { const c = await b.newContext(L.VIEWPORT);
      await c.addInitScript(s => { window.__fast = true; try { localStorage.clear(); if (s) localStorage.setItem('oren4-v1', s); } catch (e) {} }, stored || null);
      const q = await c.newPage(); await q.goto(L.URL); await L.noCoach(q); return { c, q }; };
    const st = q => q.evaluate(() => [window.OREN.save.snd, window.OREN.save.sndMig610, document.querySelector('#btnMusic').title]);
    const reload = async x => { const s = await x.q.evaluate(() => localStorage.getItem('oren4-v1')); await x.c.close(); return page(s); };
    const tap = async (q, n) => { await q.evaluate(() => { const O = window.OREN; O.showMap(); O.setScreen('sTal', 'city', () => {}); window.TAL.hudT('בְּדִיקָה', ''); });
      for (let k = 0; k < n; k++) await q.click('#btnMusic'); return q.evaluate(() => window.OREN.save.snd); };
    let x = await page(); const fresh = await st(x.q);
    ok('#610 a fresh save starts with no music: effects only (snd 1)', fresh[0] === 1 && fresh[2] === 'רַק צְלִילִים', JSON.stringify(fresh));
    x = await reload(x); const fresh2 = await st(x.q); ok('#610 a fresh save stays without music after a reload', fresh2[0] === 1, JSON.stringify(fresh2)); await x.c.close();
    x = await page(JSON.stringify({ v: 4, snd: 2, t: 1, gems: 7, story: { intro: 1 } })); const old = await st(x.q);
    ok('#610 an old save with music (snd 2) gives effects only (1) after the one-time migration', old[0] === 1 && !!old[1] && (await x.q.evaluate(() => window.OREN.save.gems)) === 7, JSON.stringify(old));
    const want = await tap(x.q, 2);   // 1 -> 0 -> 2
    x = await reload(x); const got = await st(x.q);
    ok('#610 after the migration his own choice (music, 2) is kept after a reload', want === 2 && got[0] === 2 && got[2] === 'מוּזִיקָה וּצְלִילִים', want + ' ' + JSON.stringify(got));
    const w0 = await tap(x.q, 2); x = await reload(x); const g0 = await st(x.q);   // 2 -> 1 -> 0
    ok('#610 the sound choice made on an activity screen is kept after a reload (quiet, 0)', w0 === 0 && g0[0] === 0 && g0[2] === 'שֶׁקֶט', JSON.stringify([w0, g0])); await x.c.close(); }

  // #1016 quiet background sounds per world: birds in the forest, waves at sea. No new button: the existing sound button mutes them;
  // they stop on leaving a world and never play over speech. The rule 'ambience follows the screen' is walked over EVERY screen (#745).
  { const W = require('./walk.js');
    const q = await (async () => { const c = await b.newContext(L.VIEWPORT); await c.addInitScript(() => { window.__fast = true; try { localStorage.clear(); } catch (e) {} }); const pg = await c.newPage(); await pg.goto(L.URL); await L.noCoach(pg); return pg; })();
    const worlds = ['meadow', 'valley', 'forest', 'cave', 'mount', 'sea', 'city', 'clock', 'final'];
    const amb = () => q.evaluate(() => { const a = window.__oren4.amb; return { kind: a.kind, on: a.on, n: a.n, hushed: a.hushed }; });
    const open = id => q.evaluate(id => { const O = window.OREN; O.audio(); if (id === 'start') O.setScreen('sStart'); else if (id === 'par') O.setScreen('sPar'); else if (id === 'map') O.showMap(); else O.setScreen('sWorld', id, () => {}); }, id);
    const kinds = {};
    const w1 = await W.walkScreens(worlds, open, async id => { const a = await amb(); kinds[id] = a.kind; return !!a.kind && a.on === true ? true : 'no ambience (' + JSON.stringify(a) + ')'; });
    ok('#1016 every world has its own quiet ambience while the sound is on', w1.broken.length === 0 && new Set(Object.values(kinds)).size >= 6 && kinds.forest !== kinds.sea, JSON.stringify(w1.broken) + JSON.stringify(kinds));
    ok('#1016 forest = birds, sea = waves', kinds.forest === 'birds' && kinds.sea === 'waves', JSON.stringify(kinds));
    const w2 = await W.walkScreens(['start', 'par'], open, async id => { const a = await amb(); return !a.kind && !a.on ? true : 'still playing ' + JSON.stringify(a); });
    ok('#1016 the ambience stops on the start screen and the parent panel', w2.broken.length === 0, JSON.stringify(w2.broken));
    await open('sea'); await q.waitForTimeout(700); const run = await amb();
    ok('#1016 the ambience schedules sounds while a world is open', run.n > 0, JSON.stringify(run));
    await open('start'); const n0 = (await amb()).n; await q.waitForTimeout(500);
    ok('#1016 after leaving, nothing more is scheduled', (await amb()).n === n0, n0 + ' -> ' + (await amb()).n);
    await open('forest'); await q.evaluate(() => window.OREN.duck(true)); const sp = await amb(); await q.evaluate(() => window.OREN.duck(false)); const sp2 = await amb();
    ok('#1016 never over speech: silent while the voice speaks, back after', sp.hushed === true && sp.on === false && sp2.hushed === false && sp2.on === true, JSON.stringify([sp, sp2]));
    const st = []; for (const sn of [0, 1, 2]) { await q.evaluate(sn => { window.OREN.save.snd = sn; window.OREN.setScreen('sWorld', 'forest', () => {}); window.__oren4.ambSync(); }, sn); st.push((await amb()).on); }
    ok('#1016 the existing sound button mutes it: quiet = off, effects and music = on', JSON.stringify(st) === '[false,true,true]', JSON.stringify(st));
    const wn = await q.evaluate(() => [window.TAL.winHTML(null, true), window.TAL.winHTML(null, false)]);
    ok('#3247 a card that already shows the castle piece keeps only the dancing friend (no small-win picture)', /class="wf"/.test(wn[0]) && !/win-pic/.test(wn[0]) && /win-pic/.test(wn[1]), wn[0].slice(0, 80));
    await open('forest');
    const lk = [];
    for (const f of [() => document.body.classList.add('paused'), () => document.body.classList.remove('paused'), () => { const d = document.createElement('div'); d.className = 'tlock'; d.id = 'tlk3247'; document.body.appendChild(d); }, () => { document.getElementById('tlk3247').remove(); const d = document.createElement('div'); d.className = 'tlock tyay'; d.id = 'tlk3247'; document.body.appendChild(d); }, () => document.getElementById('tlk3247').remove()]) { await q.evaluate(f); await q.evaluate(() => window.__oren4.ambSync()); lk.push((await amb()).on); }
    ok('#3247 the ambience is silent under the pause overlay and a full-screen lock, back after', JSON.stringify(lk) === '[false,true,false,true,true]', JSON.stringify(lk));
    const btns = await q.evaluate(() => [...document.querySelectorAll('#hud .hud-side button')].map(e => e.id));
    ok('#1016 no new button: the top bar keeps back, repeat and the one sound button', btns.includes('btnSay') && btns.includes('btnMusic') && !btns.some(b => /amb/i.test(b)), btns.join());
    const rn = await q.evaluate(async k => { const o = {}; for (const x of k) o[x] = await window.__oren4.renderAudio('amb', x, 8); return o; }, ['birds', 'waves', 'wind', 'drip', 'crickets', 'hum', 'tick']);
    ok('#1016 every ambience sound is real but quiet (not silent, peak below 0.12)', Object.values(rn).every(r => r.rms > 0.0003 && r.peak < 0.12), JSON.stringify(rn));
    await q.context().close(); }
  // #2216 K3: the sTal hub - doors big and spaced, a tap on a dead area gives a friendly signal (doors wiggle + the question is said)
  { await p.evaluate(() => { window.__said = []; const s0 = window.OREN.say; window.OREN.say = (...x) => { window.__said.push(String(x[0])); return s0.apply(window.OREN, x); }; window.TAL.openHub(); }); await p.waitForTimeout(300);
    const g = await p.evaluate(() => { const r = [...document.querySelectorAll('#sTal .gdoor')].map(e => e.getBoundingClientRect()); const gap = r.length > 1 ? Math.min(...r.slice(1).map((x, i) => Math.max(x.left - r[i].right, x.top - r[i].bottom, r[i].left - x.right, r[i].top - x.bottom))) : 99; return { n: r.length, minW: Math.min(...r.map(x => x.width)), minH: Math.min(...r.map(x => x.height)), gap }; });
    ok('#2216 hub doors are large (>=100px) and spaced (>=8px)', g.n > 0 && g.minW >= 100 && g.minH >= 100 && g.gap >= 8, JSON.stringify(g));
    await p.evaluate(() => { window.__said = []; document.querySelector('#sTal .whead h1').click(); });
    const d = await p.evaluate(() => ({ nudge: document.querySelector('#sTal .gdoors').classList.contains('nudge'), said: window.__said.filter(x => x === 'מָה נְשַׂחֵק?').length }));
    ok('#2216 a tap on a dead area of the hub gives the signal (doors wiggle, question said)', d.nudge && d.said >= 1, JSON.stringify(d));
    await p.evaluate(() => { window.__said = []; document.querySelector('#sTal .gdoor').dispatchEvent(new MouseEvent('click', { bubbles: true })); });
    ok('#2216 a tap on a door is not a dead tap (no nudge line)', await p.evaluate(() => !window.__said.includes('מָה נְשַׂחֵק?')), '');
    await p.evaluate(() => { window.TAL.openGroup(window.TAL.GROUPS[0]); window.__said = []; ; document.querySelector('#sTal .whead h1').click(); });
    ok('#2216 after leaving the hub, a non-button tap on another sTal screen gives no hub nudge', await p.evaluate(() => !window.__said.includes('מָה נְשַׂחֵק?') && !document.querySelector('.gdoors.nudge')), await p.evaluate(() => JSON.stringify([window.__said, !!document.querySelector('.gdoors.nudge')])));
  }
  await b.close();
  L.finish('simplicity', res);
})();
