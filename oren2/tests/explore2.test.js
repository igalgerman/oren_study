// EXPLORE 2 (space, nature, maps & history, calendar, blocks): data checks + play every activity at every level.
// Standalone: loads the built index.html, injects explore2.js/.css, registers the buildings.
// Usage: node tests/explore2.test.js [desktop|phone]   (SHOTS=1 or SHOTDIR=<dir> saves screenshots)
const L = require('./lib');
const fs = require('fs'), path = require('path');
const { chromium } = require('playwright');
const sleep = ms => new Promise(r => setTimeout(r, ms));
const JS = fs.readFileSync(path.join(L.ROOT, 'explore2.js'), 'utf8'), CSS = fs.readFileSync(path.join(L.ROOT, 'explore2.css'), 'utf8');
const SHOTS = process.env.SHOTDIR || (process.env.SHOTS ? path.join(L.SHOTDIR, 'explore2') : '');
if (SHOTS) fs.mkdirSync(SHOTS, { recursive: true });
const HEB = /[א-ת]/, NIK = /[ְ-ׇּׁׂ]/;
// every Hebrew word must carry nikud (kid-facing text)
const noNikud = s => String(s).replace(/<[^>]+>/g, ' ').split(/[\s\-–.,:;!?()"'/+=…⬅]+/).filter(w => HEB.test(w) && !NIK.test(w));

(async () => {
  const res = [], ok = (c, m) => res.push((c ? 'PASS ' : 'FAIL ') + m);
  const b = await chromium.launch();
  const ctx = await b.newContext(L.VIEWPORT);
  await ctx.addInitScript(() => { try { localStorage.clear(); } catch (e) {} window.__fast = true; window.__noFamily = true; });
  const p = await ctx.newPage(); const errs = [];
  p.on('pageerror', e => errs.push(e.message));
  p.on('console', m => { if (m.type() === 'error' && !/fonts|ERR_|Failed to load/.test(m.text())) errs.push('console: ' + m.text()); });
  await p.goto(L.URL); await L.noCoach(p);
  if (!(await p.evaluate(() => !!window.EXPLORE2))) { await p.addStyleTag({ content: CSS }); await p.addScriptTag({ content: JS }); }
  await p.evaluate(() => { const O = window.OREN; O.save.story.intro = 1; O.save.set = { brk: 0, hide: {} }; O.save.prof = { an: 'cat', col: '#3a8fc4', love: 'art' };
    window.EXPLORE2.register(window.TAL.building, window.TAL.GROUPS); O.showMap(); });

  /* ---------- data checks ---------- */
  const d = await p.evaluate(() => {
    const E = window.EXPLORE2, D = E.DATA, out = {};
    out.ids = E.ids(); out.psz = Object.fromEntries(D.PLANETS.map(x => [x.k, x.r])); out.skills = E.SKILLS; out.planets = D.PLANETS.map(x => x.k); out.hol = D.HOL_ORDER;
    out.inv = D.INV.map(x => [x.k, x.ago]); out.cities = D.CITIES; out.cont = D.CONT; out.fcont = D.FCONT;
    out.banks = Object.entries(D.banks()).map(([id, bank]) => [id, bank.map(q => ({ lv: q.lv, q: q.q, a: q.a, ds: q.ds }))]);
    out.kid = E.kidTexts();
    out.groups = window.TAL.GROUPS.map(g => [g.id, g.ids]); out.sci = D.SCI;
    // generated questions: many runs, every option list distinct with the right answer inside exactly once
    const gq = []; const chk = (tag, q) => { const m = E.gen.mkQ(q); gq.push([tag, m.opts.length, new Set(m.opts).size, m.ans, m.opts[m.ans] === (q.fmt ? q.fmt(q.a) : q.a), q.ds.includes(q.a)]); };
    for (let k = 0; k < 40; k++) for (let L = 1; L <= 3; L++) {
      E.gen.NAT_GRP(L).forEach(q => chk('groups' + L, q)); E.gen.YR_HOL(L).forEach(q => chk('hol' + L, q));
      const c = E.gen.countQ(L); chk('count' + L, c); out.cnt = out.cnt || []; out.cnt.push([c.key, c.a]);
      ['top', 'front'].forEach(kind => { const v = E.gen.viewQ(L, kind); chk('view' + kind + L, v); });
    }
    out.gq = gq;
    // views: the cube picture must match the expected answer for a known shape
    out.view = [E.gen.topView([[1, 1, 0], [1, 0, 0]]).join('/'), E.gen.frontView([[2, 1, 0], [1, 1, 1]]).join('/')];
    out.plans = Object.values(D.PLANS).flat().map(r => r.join('/'));
    out.mirr = Object.values(D.MIRR).flat().map(r => r.every(row => row === [...row].reverse().join('')));
    return out;
  });
  ok(d.ids.length >= 24 && new Set(d.ids).size === d.ids.length, `activity ids unique (${d.ids.length})`);
  ok(d.ids.every(id => d.skills[id] && !NIK.test(d.skills[id])), 'every activity has a parent skill name (no nikud)');
  // ---------- #1743 science tracks: physics / biology / chemistry, one lesson = predict → see → why ----------
  // Facts list (reviewed in the PR): gravity = no air → a ball and a feather fall together; magnets pull iron things (clip, bolt), not wood or leaves, and two magnets pull or push;
  // wood floats, a stone sinks (what counts is how heavy a thing is for its size: a big log floats, a small key sinks, not 'heavy things sink'); a closer lamp makes a bigger shadow; the lighter side sits farther from the middle to balance; a ramp needs less force over a longer way;
  // the heart beats faster when we run; lungs fill and grow when we breathe in; bones hold the body up; plants in the dark are pale and weak;
  // egg → caterpillar → chrysalis → butterfly, and frog: egg → tadpole → frog; rabbit eats grass, fox eats rabbit; ice → water → steam; sugar dissolves (water turns sweet); blue + yellow = green;
  // baking soda + vinegar makes gas bubbles; water in a glass splits sunlight into a rainbow.
  const SC = d.sci, byTr = tr => SC.filter(x => x.tr === tr);
  ok(['phys', 'bio', 'chem'].every(tr => byTr(tr).length >= 5 && byTr(tr).length <= 6), 'science: three tracks of 5-6 lessons ' + ['phys', 'bio', 'chem'].map(tr => byTr(tr).length));
  ok(['sci-phys', 'sci-bio', 'sci-chem'].every(id => d.ids.includes(id)), 'science: the three track activities exist');
  const want = { phys: ['gravity', 'magnet', 'float', 'shadow', 'lever', 'ramp'], bio: ['heart', 'lungs', 'bones', 'plant', 'butterfly', 'chain'], chem: ['states', 'dissolve', 'mix', 'fizz', 'rainbow'] };
  ok(Object.entries(want).every(([tr, ks]) => JSON.stringify(byTr(tr).map(x => x.k)) === JSON.stringify(ks)), 'science: every topic of the issue is a lesson, simple → deeper order');
  ok(SC.every(x => x.q && x.a && x.ds.length === 2 && new Set([x.a, ...x.ds]).size === 3 && x.why && x.sim === 'function'), 'science: each lesson has a prediction question (3 options, the answer once), a simulation and a why line');
  ok(SC.every(x => ![x.name, x.q, x.a, ...x.ds, x.why, ...(x.par || [])].some(t => noNikud(t).length)), 'science: nikud on every word of every lesson ' + SC.flatMap(x => [x.name, x.q, x.a, ...x.ds, x.why, ...(x.par || [])].flatMap(noNikud)).slice(0, 6));
  ok(byTr('chem').filter(x => x.par).length >= 2 && SC.filter(x => x.par).every(x => x.par.length === 2 && /אַבָּא אוֹ אִמָּא/.test(x.par[0]) && x.par[1].length > 20), 'science: home experiments carry a "with a parent" card and a safety line');
  ok(d.kid.includes(SC[0].q) && d.kid.includes(SC[SC.length - 1].why), 'science: the lesson text is in kidTexts (voice pregen + nikud checks)');
  const lsn = k => SC.find(x => x.k === k) || {};
  ok(/לְפִי הַגֹּדֶל/.test(lsn('float').why) && !/דְּבָרִים כְּבֵדִים, כְּמוֹ/.test(lsn('float').why), 'science: the float lesson teaches heavy for its size (a big log floats, a small key sinks)');
  ok(/רֹאשָׁן/.test(lsn('butterfly').why) && /צְפַרְדֵּעַ/.test(lsn('butterfly').why), 'science: the life cycle lesson tells the frog (egg → tadpole → frog) too');
  const allSci = JSON.stringify(SC);
  ok(/מְעַרְבְּבִים/.test(lsn('dissolve').q) && !/בלבל|בַּלְבֵּל|בְּלְבְּל|בַלְבֵּל/.test(allSci.replace(/[֑-ׇ]/g, '')), 'science: the dissolve lesson uses the usual stirring word (מְעַרְבְּבִים), no בלבל left');
  ok(/אִם הַשֶּׁמֶשׁ חֲזָקָה/.test((lsn('rainbow').par || []).join(' ')), 'science: the rainbow home experiment says "if the sun is bright"');
  ok(d.kid.some(t => /עַרְבֵּב/.test(t)), 'science: the stirring button word is in kidTexts for the voice');
  ok(JSON.stringify(d.planets) === JSON.stringify(['mercury', 'venus', 'earth', 'mars', 'jupiter', 'saturn', 'uranus', 'neptune']), 'planet order Mercury→Neptune');
  ok(['mercury', 'mars', 'venus', 'earth', 'neptune', 'uranus', 'saturn', 'jupiter'].every((k, i, A) => !i || d.psz[A[i - 1]] < d.psz[k]), 'planet pictures: sizes in the true order (Mercury smallest, Jupiter biggest)');
  ok(JSON.stringify(d.hol) === JSON.stringify(['rh', 'yk', 'suk', 'han', 'tu', 'pur', 'pes', 'atz', 'lag', 'shav']), 'holidays in calendar order from Rosh Hashana');
  ok(d.inv.every((x, i) => !i || d.inv[i - 1][1] > x[1]), 'inventions sorted oldest→newest ' + d.inv.map(x => x[0]).join(','));
  const C = d.cities, y = k => C[k].xy[1], x = k => C[k].xy[0];
  ok(y('hai') < y('ta') && y('ta') < y('jer') && y('jer') < y('bs') && y('bs') < y('eil'), 'cities north→south: Haifa, Tel Aviv, Jerusalem, Beer Sheva, Eilat');
  ok(x('jer') > x('ta') && x('jer') > x('bs'), 'Jerusalem east of Tel Aviv and Beer Sheva');
  ok(d.cont.length === 7, '7 continents');
  ok(d.fcont.il === 'asia' && d.fcont.jp === 'asia' && d.fcont.fr === 'europe' && d.fcont.br === 'samerica' && d.fcont.us === 'namerica' && d.fcont.ng === 'africa', 'country → continent table');
  ok(d.view[0] === 'B../BB.', 'top view of a known shape ' + d.view[0]);
  ok(d.view[1] === '.../B../BBB', 'front view of a known shape ' + d.view[1]);
  ok(d.mirr.every(Boolean), 'mirror tasks are symmetric');
  let bankBad = [];
  d.banks.forEach(([id, bank]) => bank.forEach(q => {
    const all = [q.a, ...q.ds];
    if (q.ds.length < 1 || new Set(all).size !== all.length) bankBad.push(id + ': ' + q.q);
    if (![1, 2, 3].includes(q.lv)) bankBad.push(id + ' level: ' + q.q);
  }));
  ok(!bankBad.length, 'question banks: one correct answer, distinct options ' + bankBad.slice(0, 5).join(' | '));
  const lvls = d.banks.map(([id, bank]) => [id, [1, 2, 3].map(L => bank.filter(q => q.lv === L).length)]);
  ok(lvls.every(([, n]) => n[0] >= 3), 'every bank has at least 3 level-1 questions ' + lvls.filter(([, n]) => n[0] < 3).map(x => x[0]).join(','));
  const gBad = d.gq.filter(([, n, u, ans, hit, dup]) => n !== u || ans < 0 || !hit || dup || n < 2);
  ok(!gBad.length, `generated questions (${d.gq.length}): distinct options, exactly one correct ` + JSON.stringify(gBad.slice(0, 3)));
  ok(d.cnt.every(([k, a]) => { const [r, c] = k.split('x').map(Number); return r * c === +a; }), 'counting answers = rows × columns');
  const nk = [...new Set(d.kid.flatMap(noNikud))];
  ok(!nk.length, `nikud on all kid text (${d.kid.length} strings) ` + nk.slice(0, 12).join(' '));
  ok(d.groups.find(g => g[0] === 'explore')[1].includes('sky') && d.groups.find(g => g[0] === 'create')[1].includes('blocks'), 'buildings placed in city groups');

  /* ---------- play every activity at every level ---------- */
  const ovOpen = () => p.evaluate(() => !document.querySelector('#ov').hidden);
  const screenNoNikud = async () => noNikud(await p.evaluate(() => [...document.querySelectorAll('#sTal, #hudMid')].map(e => e.innerText + ' ' + [...e.querySelectorAll('svg text')].map(t => t.textContent).join(' ')).join(' ')));
  let shotN = 0;
  const snap = async name => { if (!SHOTS) return; await sleep(150); await p.screenshot({ path: path.join(SHOTS, `${L.variant}-${String(++shotN).padStart(2, '0')}-${name}.png`) }); };
  const LV = { 1: null, 2: { s: 2, n: 1 }, 3: { s: 3, n: 2 } };
  const screenBad = new Set();
  // #216 simplicity (docs/simplicity-spec.md G2/G3/G4/G7), checked on every screen of every activity
  const simp = { card: new Set(), btn: new Set(), font: new Set(), tap: new Set(), opts: new Set() }; let nCards = 0;
  const probe = id => p.evaluate(([id, phone]) => {
    const S = document.querySelector('#sTal'), out = { card: [], btn: [], font: [], tap: [], opts: [], cards: 0 };
    const vis = e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0 && getComputedStyle(e).visibility !== 'hidden'; };
    const he = /[א-ת]/, plain = t => t.replace(/[֑-ׇ]/g, '').trim();
    // G4: an info card shows one short line; the whole text is spoken. G2: its only button is "▶ הַמְשֵׁךְ"
    const card = S.querySelector('.e2card');
    if (card) { out.cards = 1; const se = card.querySelector('.sent'), t = plain(se ? se.textContent : '');
      const lh = se ? parseFloat(getComputedStyle(se).lineHeight) || parseFloat(getComputedStyle(se).fontSize) * 1.3 : 0;
      if (!se || t.length > 40 || se.getBoundingClientRect().height > lh * 1.5) out.card.push(`${id}: "${t}" (${t.length} chars, ${se ? Math.round(se.getBoundingClientRect().height) : 0}px)`);
      const said = plain(window.OREN.sayNow || '');
      if (t && !said.replace(/[.,!?:–\s]/g, '').includes(t.replace(/[.,!?:–\s]/g, '').slice(0, 10))) out.card.push(`${id}: line not spoken`);
      const bs = [...S.querySelectorAll('button')].filter(vis);
      if (bs.length !== 1 || bs[0].textContent.trim() !== 'הַמְשֵׁךְ' || !bs[0].querySelector('svg')) out.btn.push(`${id}: ${bs.map(b => b.textContent.trim()).join('/')}`); }
    for (const b of S.querySelectorAll('button')) if (vis(b) && /הַבָּא|לַשְּׁאֵלוֹת|מַתְחִילִים|לְחִידוֹן|הָלְאָה/.test(b.textContent)) out.btn.push(`${id}: "${b.textContent.trim()}"`);
    if (phone) {
      // G7: kid text >= 16px (SVG labels: font size × picture scale)
      for (const t of S.querySelectorAll('svg text')) { if (!he.test(t.textContent) || !vis(t)) continue; const m = t.getScreenCTM(); const px = parseFloat(getComputedStyle(t).fontSize) * (m ? Math.hypot(m.a, m.b) : 1);
        if (px < 15.5) out.font.push(`${id}: svg "${plain(t.textContent)}" ${px.toFixed(1)}px`); }
      for (const e of S.querySelectorAll('*')) { if (e.closest('svg') || !vis(e)) continue; const own = [...e.childNodes].filter(n => n.nodeType === 3).map(n => n.textContent).join('');
        if (he.test(own) && parseFloat(getComputedStyle(e).fontSize) < 15.5) out.font.push(`${id}: "${plain(own).slice(0, 20)}" ${getComputedStyle(e).fontSize}`); }
      // G7: tap targets >= 44px (a map place = all its tappable shapes together; the core 🔊 .rdb has a 44px hit ring)
      const tg = new Map();
      for (const e of S.querySelectorAll('button:not(.rdb), .e2hit')) { if (!vis(e) || e.disabled) continue; const r = e.getBoundingClientRect(), k = e.dataset.k ? 'k:' + e.dataset.k : e;
        const u = tg.get(k) || { l: 1e9, t: 1e9, r: -1e9, b: -1e9, n: e.tagName.toLowerCase() + '.' + String(e.getAttribute('class')).split(' ').join('.') + (e.dataset.k ? '[' + e.dataset.k + ']' : '') };
        u.l = Math.min(u.l, r.left); u.t = Math.min(u.t, r.top); u.r = Math.max(u.r, r.right); u.b = Math.max(u.b, r.bottom); tg.set(k, u); }
      for (const u of tg.values()) if (Math.min(u.r - u.l, u.b - u.t) < 43.5) out.tap.push(`${id}: ${u.n} ${Math.round(u.r - u.l)}x${Math.round(u.b - u.t)}`);
    }
    // G3: 2-4 answer options, balanced (all rows the same, or one column) - never a lone orphan row
    for (const box of S.querySelectorAll('.chs, .e2items')) { const os = [...box.children].filter(e => e.tagName === 'BUTTON' && e.offsetWidth > 0); if (os.length < 2) continue;
      const rows = {}; os.forEach(o => { const k = Math.round(o.getBoundingClientRect().top / 8); rows[k] = (rows[k] || 0) + 1; }); const n = Object.values(rows);
      const orphan = n.length > 1 && n.some(x => x === 1) && n.some(x => x > 1), uneven = n.length > 1 && Math.max(...n) - Math.min(...n) > 1;
      if ((box.classList.contains('chs') && os.length > 4) || orphan || uneven) out.opts.push(`${id}: ${os.length} options in rows ${n.join('+')}`); }
    return out;
  }, [id, L.variant === 'phone']);
  const addProbe = r => { nCards += r.cards; for (const k in simp) r[k].forEach(x => simp[k].add(x)); };
  for (const id of d.ids) for (const lv of [1, 2, 3]) {
    const e0 = errs.length;
    await p.evaluate(([id, t]) => { document.querySelector('#ov').hidden = true; const s = window.TAL.S(); if (t) s.tl[id] = t; else delete s.tl[id]; window.TAL.ACT[id].run(() => window.TAL.openHub()); }, [id, LV[lv]]);
    await sleep(120);
    const got = await p.evaluate(id => window.EXPLORE2.level(id), id);
    if (lv === 1 || SHOTS) await snap(`${id}-L${lv}-a`);
    let steps = 0, shot2 = false;
    for (; steps < 260 && !(await ovOpen()); steps++) {
      if (steps % 4 === 0) (await screenNoNikud()).forEach(w => screenBad.add(w + ' @' + id));
      if (lv === 1 || steps % 3 === 0) addProbe(await probe(id));
      if (SHOTS && !shot2 && steps === 3) { shot2 = true; await snap(`${id}-L${lv}-b`); }
      if (id === 'blk-free' && steps > 12) break;
      await p.evaluate(() => window.EXPLORE2.step()); await sleep(id === 'blk-free' ? 20 : 45);
    }
    if (id === 'blk-free') { await snap(`${id}-L${lv}-built`); }
    else if (lv === 1) await snap(`${id}-L${lv}-done`);
    const st = await p.evaluate(id => (window.TAL.S().tl[id] || {}).s | 0, id);
    ok(got === lv && st > 0 && errs.length === e0, `${id} L${lv}: level ${got}, stars ${st}, steps ${steps}, errors ${errs.length - e0}`);
  }
  ok(!screenBad.size, 'nikud on every word shown on screen ' + [...screenBad].slice(0, 10).join(' | '));
  const sl = k => [...simp[k]].slice(0, +(process.env.E2N || 8)).join(' | ');
  ok(nCards > 20 && !simp.card.size, `G4 info cards: one short line shown, the rest spoken (${nCards} cards) ` + sl('card'));
  ok(!simp.btn.size, 'G2 info card: one button "▶ הַמְשֵׁךְ"; no הַבָּא/לַשְּׁאֵלוֹת/מַתְחִילִים buttons ' + sl('btn'));
  if (L.variant === 'phone') {
    ok(!simp.font.size, 'G7 phone: kid text and planet/map labels >= 16px ' + sl('font'));
    ok(!simp.tap.size, 'G7 phone: tap targets >= 44px ' + sl('tap'));
  }
  ok(!simp.opts.size, 'G3 answer options: 2-4, balanced rows, no orphan ' + sl('opts'));
  // free build is saved and comes back
  const fb = await p.evaluate(() => { const v = (window.TAL.S().e2 || {}).fb || ''; window.TAL.ACT['blk-free'].run(() => {}); return [v.length, v.split(',').length, document.querySelectorAll('#sTal .e2cell').length]; });
  ok(fb[1] === 30 && fb[0] > 29 && fb[0] < 200 && fb[2] > 30, 'free build saved small and redrawn ' + JSON.stringify(fb));
  // map-flags (#209): every flag stays inside its card (intro card with 3 flags + each quiz card)
  await p.evaluate(() => { document.querySelector('#ov').hidden = true; delete window.TAL.S().tl['map-flags']; window.TAL.ACT['map-flags'].run(() => window.TAL.openHub()); });
  await sleep(150);
  const flagOut = [];
  const checkFlags = tag => p.evaluate(tag => [...document.querySelectorAll('#sTal .flagsvg')].flatMap(f => {
    const c = f.closest('.tqc'), a = f.getBoundingClientRect(), r = c.getBoundingClientRect();
    return a.left < r.left - 0.5 || a.right > r.right + 0.5 ? [`${tag}: flag ${Math.round(a.left)}..${Math.round(a.right)} card ${Math.round(r.left)}..${Math.round(r.right)}`] : [];
  }), tag);
  flagOut.push(...await checkFlags('intro'));
  const nFlags = await p.evaluate(() => document.querySelectorAll('#sTal .e2card .flagsvg').length);
  for (let s = 0; s < 80 && !(await ovOpen()); s++) { await p.evaluate(() => window.EXPLORE2.step()); await sleep(60); flagOut.push(...await checkFlags('step' + s)); }
  ok(nFlags === 3 && !flagOut.length, `map-flags: every flag inside its card (${nFlags} intro flags) ` + flagOut.slice(0, 3).join(' | '));
  // #1743 play every science lesson: prediction screen → simulation (runs: its box fills and a main control exists) → verdict + continue → why card → result
  // the simulation box stays in its card while and after the sim runs (a state class on .e2sim must not hit a global rule: the race game's .run{position:absolute} did)
  // #1799 lever: every slider value keeps the mouse on the plank and clear of the elephant
  await p.evaluate(() => { document.querySelector('#ov').hidden = true; const s = window.TAL.S(); s.e2 = s.e2 || {}; s.e2.sci = s.e2.sci || {}; s.e2.sci.phys = 4; window.TAL.ACT['sci-phys'].run(() => window.TAL.openHub()); });
  await sleep(120);
  for (let st = 0; st < 10 && !(await p.evaluate(() => !!document.querySelector('#sTal .e2simc input[type=range]'))); st++) { await p.evaluate(() => window.EXPLORE2.step()); await sleep(120); }
  const lev = await p.evaluate(async () => { const S = document.querySelector('#sTal'), r = S.querySelector('.e2simc input[type=range]'); if (!r) return null; const out = [], mn = +r.min, mx = +r.max, stp = +r.step || 1;
    for (let v = mn; v <= mx + 1e-9; v += stp) { r.value = v; r.dispatchEvent(new Event('input', { bubbles: true })); const t = [...S.querySelectorAll('.e2sim svg text')].find(x => x.textContent.includes('🐭')); out.push([v, t ? +t.getAttribute('x') : -1]); }
    return out; });
  ok(lev && lev.length >= 2 && lev.every(([, x]) => x >= 35 && x <= 172), 'science: every lever slider value keeps the mouse on the plank ' + JSON.stringify(lev));
  const sciRes = [], simOut = new Set();
  for (const tr of ['phys', 'bio', 'chem']) for (let i = 0; i < d.sci.filter(x => x.tr === tr).length; i++) {
    await p.evaluate(([tr, i]) => { document.querySelector('#ov').hidden = true; const s = window.TAL.S(); s.e2 = s.e2 || {}; s.e2.sci = s.e2.sci || {}; s.e2.sci[tr] = i; window.TAL.ACT['sci-' + tr].run(() => window.TAL.openHub()); }, [tr, i]);
    await sleep(120);
    const ph = []; let simOk = false, optsOk = true;
    for (let st = 0; st < 40 && !(await ovOpen()); st++) {
      const cur = await p.evaluate(() => { const S = document.querySelector('#sTal'); const k = S.querySelector('.e2pred') ? 'predict' : S.querySelector('.e2simc') ? (S.querySelector('.e2verdict') ? 'verdict' : 'sim') : S.querySelector('.e2card') ? 'why' : '?';
        const bx = S.querySelector('.e2simc .e2sim'), c = bx && bx.closest('.e2simc'); let out = '';
        if (bx) { const a = bx.getBoundingClientRect(), r = c.getBoundingClientRect(), pos = getComputedStyle(bx).position;
          if (pos !== 'static' || a.top < r.top - 1 || a.bottom > r.bottom + 1 || a.left < r.left - 1 || a.right > r.right + 1) out = `${pos} box ${Math.round(a.top)}..${Math.round(a.bottom)} card ${Math.round(r.top)}..${Math.round(r.bottom)} (${bx.className})`; }
        const r = { k, out, sim: k === 'sim' && S.querySelector('.e2sim').children.length > 0 && !!S.querySelector('.e2simbtn, input[type=range]'), opts: k === 'predict' ? S.querySelectorAll('.chs .chb').length : 3 };
        window.EXPLORE2.step(); return r; });   // read + step in one page turn: a sim timer firing in between made the step tap 'הַמְשֵׁךְ' before the verdict was read (flaky bio5)
      if (ph[ph.length - 1] !== cur.k) ph.push(cur.k); if (cur.sim) simOk = true; if (cur.opts !== 3) optsOk = false;
      if (cur.out) simOut.add(`${tr}${i} ${cur.k}: ${cur.out}`);
      await sleep(70);
    }
    sciRes.push(`${tr}${i}:${ph.filter(x => x !== '?').join('>')}${simOk && optsOk ? '' : '!bad'}`);
  }
  ok(sciRes.every(r => /:predict>sim>verdict(>predict>sim>verdict)?>why/.test(r) && !/!bad/.test(r)), 'science: all lessons play predict → sim → verdict → why, 3 options, the simulation shows a control ' + sciRes.filter(r => !/:predict>sim>verdict(>predict>sim>verdict)?>why/.test(r) || /!bad/.test(r)).join(' | '));
  ok(!simOut.size, 'science: the simulation box stays position:static inside its card during and after every sim ' + [...simOut].slice(0, 4).join(' | '));
  // the life-cycle simulation shows the butterfly row and the frog row (egg → tadpole → frog), all stages on at the end
  await p.evaluate(() => { document.querySelector('#ov').hidden = true; const s = window.TAL.S(); s.e2.sci.bio = 4; window.TAL.ACT['sci-bio'].run(() => window.TAL.openHub()); });
  await sleep(120); await p.evaluate(() => window.EXPLORE2.step()); await sleep(1100);
  let lc = null;
  for (let st = 0; st < 12 && !(lc && lc.on === lc.n); st++) { lc = await p.evaluate(() => { const S = document.querySelector('#sTal'); const rows = [...S.querySelectorAll('.e2sim .e2lc')].map(r => [...r.querySelectorAll('.e2ls b')].map(b => b.textContent));
    return { rows, n: S.querySelectorAll('.e2sim .e2ls').length, on: S.querySelectorAll('.e2sim .e2ls.on').length }; }); if (lc.on < lc.n) { await p.evaluate(() => window.EXPLORE2.step()); await sleep(120); } }
  ok(lc && lc.rows.length === 2 && JSON.stringify(lc.rows[1]) === JSON.stringify(['בֵּיצָה', 'רֹאשָׁן', 'צְפַרְדֵּעַ']) && lc.rows[0].length === 4 && lc.on === 7, 'science: life cycle shows the butterfly row and the frog row, every stage reached ' + JSON.stringify(lc));
  for (let st = 0; st < 20 && !(await ovOpen()); st++) { await p.evaluate(() => window.EXPLORE2.step()); await sleep(70); }
  const sp = await p.evaluate(() => { const s = window.TAL.S(); return [s.e2.sci.phys, s.e2.sci.bio, s.e2.sci.chem]; });
  ok(sp.every(x => x >= 5), 'science: finishing a lesson moves the track to the next one (saved) ' + sp);
  // the buildings open from the city
  await p.evaluate(() => { document.querySelector('#ov').hidden = true; window.TAL.openBuilding(window.TAL.BUILD.find(b => b.id === 'sky')); });
  await sleep(150); await snap('building-sky');
  const cards = await p.evaluate(() => document.querySelectorAll('#sTal .acts .actc').length);
  ok(cards === 4, 'space building shows its 4 activities');
  const hScroll = await p.evaluate(() => document.documentElement.scrollWidth > innerWidth + 2);
  ok(!hScroll, 'no horizontal page scroll');
  // merge option: fewer doors (nature → lab, maps + calendar → world)
  /* #1733 a perfect, fast round in a lesson mission moves the level up the same day (before, only stars did), and the parent's day shows it */
  {
    const lv = id => p.evaluate(id => window.EXPLORE2.level(id), id);
    for (const id of ['his-then', 'yr-hol']) {
      await p.evaluate(() => { document.querySelector('#ov').hidden = true; });
      const before = await lv(id);
      const rows0 = await p.evaluate(id => { const O = window.OREN, d = O.today(), e = (((O.save.alog || {})[d]) || {}).e || []; return e.filter(x => x[1] === id && x[6] === 'l'); }, id);
      await p.evaluate(id => window.TAL.ACT[id].run(() => window.TAL.openHub()), id); await sleep(150);
      for (let st = 0; st < 80 && !(await ovOpen()); st++) { await p.evaluate(() => window.EXPLORE2.step()); await sleep(60); }
      const after = await lv(id);
      ok(await ovOpen() && after === Math.min(3, before + 1) || (before === 3 && after === 3), `#1733 ${id}: a perfect fast round → level ${before} → ${after} the same day`);
      const rowsOf = id => p.evaluate(id => { const O = window.OREN, d = O.today(), e = (((O.save.alog || {})[d]) || {}).e || []; return e.filter(x => x[1] === id && x[6] === 'l').map(x => x[7]); }, id);
      const row = (await rowsOf(id)).slice(rows0.length);
      ok(before === 3 ? row.length === 0 : row.length === 1 && row[0].lc === 'u' && row[0].lv === after, `#1733 ${id}: the parent day log has a level-change row ` + JSON.stringify(row));
      ok(await p.evaluate(id => { const D = window.DAYLOG; const e = [600, id, 0, 0, 0, 0, 'l', { lc: 'u', lv: 5 }]; return D.rowHTML(e).includes('עלה לרמה 5'); }, id), `#1733 ${id}: the day row reads "עלה לרמה 5"`);
    }
    /* review of #1817: 'again' after a level-up re-runs the mission at the NEW level, so a level is never skipped (from level 1, stars cleared;
       the first mission whose level-1 round offers 'again': a bank of one round has no 'again' button) */
    {
      const play = async () => { for (let st = 0; st < 80 && !(await ovOpen()); st++) { await p.evaluate(() => window.EXPLORE2.step()); await sleep(60); } };
      const rowsOf = id => p.evaluate(id => { const O = window.OREN, e = (((O.save.alog || {})[O.today()]) || {}).e || []; return e.filter(x => x[1] === id && x[6] === 'l').map(x => x[7].lv); }, id);
      let done = '';
      for (const id of ['yr-gk', 'yr-hol', 'his-then', 'nat-home', 'sky-sun', 'blk-count']) {
        await p.evaluate(id => { document.querySelector('#ov').hidden = true; delete window.TAL.S().tl[id]; const st = window.LEARN.state(); if (st.ad) delete st.ad['x2-' + id]; }, id);
        const r0 = (await rowsOf(id)).length, l0 = await lv(id);
        await p.evaluate(id => window.TAL.ACT[id].run(() => window.TAL.openHub()), id); await sleep(150); await play();
        if (!(await p.evaluate(() => !!document.querySelector('#ov .bigbtn.plain')))) continue;
        const l1 = await lv(id);
        await p.evaluate(() => { window.__lvs = []; window.__br = window.LEARN.bandRound; window.LEARN.bandRound = (k, r) => { window.__lvs.push(r.lv); return window.__br(k, r); }; });
        await p.evaluate(() => document.querySelector('#ov .bigbtn.plain').click()); await sleep(150); await play();
        const ag = await p.evaluate(() => { window.LEARN.bandRound = window.__br; return window.__lvs; });
        const l2 = await lv(id), rs = (await rowsOf(id)).slice(r0);
        ok(l0 === 1 && l1 === 2 && ag.length === 1 && ag[0] === 2 && l2 === 3 && rs.join() === '2,3', `#1733 ${id}: 'again' after the level-up plays the new level (levels ${l0} → ${l1} → ${l2}, the again round played ${JSON.stringify(ag)}, rows ${JSON.stringify(rs)})`);
        await p.evaluate(() => { document.querySelector('#ov').hidden = true; }); done = id; break;
      }
      ok(done, `#1733 a mission with 'again' at level 1 was found for the again check (${done})`);
    }
  }
  const p2 = await ctx.newPage(); await p2.goto(L.URL); await L.noCoach(p2);
  if (!(await p2.evaluate(() => !!window.EXPLORE2))) { await p2.addStyleTag({ content: CSS }); await p2.addScriptTag({ content: JS }); }
  const mg = await p2.evaluate(() => { const T = window.TAL, made = window.EXPLORE2.register(T.building, T.GROUPS, { merge: true });
    const acts = id => (T.BUILD.find(b => b.id === id) || { acts: [] }).acts.map(a => a.id);
    return { made, lab: acts('lab'), world: acts('world'), explore: T.GROUPS.find(g => g.id === 'explore').ids, all: window.EXPLORE2.ids().every(id => T.ACT[id] && T.ACT[id].b) }; });
  ok((mg.made === undefined || JSON.stringify(mg.made) === '["sky","blocks"]') && mg.lab.includes('nat-cycle') && ['sci-phys', 'sci-bio', 'sci-chem'].every(x => mg.lab.includes(x)) && mg.world.includes('map-il') && mg.world.includes('yr-hol') && mg.all && !mg.explore.includes('nature') && mg.explore.includes('sky'),
    'merge option: nature→lab, maps+calendar→world, new doors only sky+blocks ' + JSON.stringify(mg.made));
  await p2.evaluate(() => window.TAL.ACT['nat-cycle'].run(() => {})); await sleep(150);
  ok(await p2.evaluate(() => !!document.querySelector('#sTal .e2card')), 'merged activity runs');
  ok(!errs.length, 'no JS errors ' + errs.slice(0, 5).join(' | '));
  // #1924 every pack game logs one question event and one answer event (right/wrong, time) with the level used: ids and numbers only (#786)
  { const evRes = [];
    for (const id of ['map-il', 'map-world', 'his-then', 'yr-order', 'yr-hol', 'nat-groups', 'nat-home', 'sky-order', 'blk-count', 'blk-mirror', 'blk-plan', 'sci-phys', 'sci-bio']) {
      const n0 = await p.evaluate(id => { document.querySelector('#ov').hidden = true; const s = window.TAL.S(); s.e2 = s.e2 || {}; s.e2.sci = s.e2.sci || {}; ['phys', 'bio', 'chem'].forEach(t => { s.e2.sci[t] = 0; }); delete s.tl[id]; window.__EV.buf = []; /* the full buffer would cut the low-tier question events */ const n = window.__EV.n; window.TAL.ACT[id].run(() => window.TAL.openHub()); return n; }, id);
      await sleep(120);
      for (let st = 0; st < 120 && !(await ovOpen()); st++) { await p.evaluate(() => { const q = window.__quiz; if (window.EXPLORE2.step) window.EXPLORE2.step(); const w = document.querySelector('#sTal .chs'); if (q && q.wrap && q.wrap.isConnected && w && w.children[q.ans]) w.children[q.ans].click(); }); await sleep(60); }
      const ev = await p.evaluate(n => window.OREN.evBuf().filter(e => e.i > n), n0), qs = ev.filter(e => e.k === 'q'), as = ev.filter(e => e.k === 'ans');
      const bad = [...qs, ...as].filter(e => Object.entries(e).some(([k, v]) => k !== 'x' && typeof v === 'string' && /[\u0590-\u05ff]/.test(v)));
      evRes.push(qs.length >= 1 && as.length >= 1 && as.every(e => (e.ok === 0 || e.ok === 1) && e.ms >= 0) && qs.every(e => e.lv != null) && as.every(e => e.lv != null) && !bad.length ? '' : `${id}: q ${qs.length} ans ${as.length} ${JSON.stringify((as[0] || qs[0] || {}))}`);
    }
    ok(evRes.every(x => !x), '#1924 pack games: a question event and an answer event (ok, ms, lv), no free text, in every map/order/builder/science/quiz game ' + evRes.filter(Boolean).join(' | ')); }
  // #5962 block builders: a round is one answer. Clean = one right; wrong taps (one or two) = one wrong, not one more at the finish
  { const bad = [];
    for (const id of ['blk-plan', 'blk-mirror']) for (const wrong of [0, 1, 2]) {
      const got = await p.evaluate(async ([id, wrong]) => {
        document.querySelector('#ov').hidden = true; delete window.TAL.S().tl[id]; window.__EV.buf = []; const E = window.EXPLORE2, n0 = window.__EV.n;
        window.TAL.ACT[id].run(() => window.TAL.openHub());
        for (let i = 0; i < 20 && !document.querySelector('#sTal .e2bgrid'); i++) { E.step(); await new Promise(r => setTimeout(r, 60)); }   // the lesson card first
        const grid = document.querySelector('#sTal .e2bgrid'); if (!grid) return 'no grid';
        const as = () => window.OREN.evBuf().filter(e => e.i > n0 && e.k === 'ans').map(e => e.ok).join();
        // a wrong cell = one the target leaves empty: in the plan picture, or (mirror) opposite an empty built cell
        const cols = 1 + Math.max(...[...grid.children].map(c => +c.dataset.x));
        const plan = document.querySelector('#sTal .e2bp svg'), filled = (x, y) => plan ? plan.querySelectorAll('rect')[y * cols + x].getAttribute('fill') !== '#fff' : grid.querySelector(`[data-x="${cols - 1 - x}"][data-y="${y}"]`).classList.contains('on');
        const empty = [...grid.querySelectorAll('.e2bc:not(.lock)')].map(c => [+c.dataset.x, +c.dataset.y]).find(([x, y]) => !filled(x, y));
        if (!empty) return 'no empty cell';
        // one cell is enough (a plan can have a single empty one): on, off, on = two wrong taps
        for (let i = 0; i < 2 * wrong - 1; i++) grid.querySelector(`[data-x="${empty[0]}"][data-y="${empty[1]}"]`).click();
        for (let i = 0; i < 60 && !grid.classList.contains('flash'); i++) E.step();
        return grid.classList.contains('flash') ? as() : 'not finished'; }, [id, wrong]);
      if (got !== (wrong ? '0' : '1')) bad.push(`${id} with ${wrong} wrong taps: answers [${got}]`);
    }
    ok(!bad.length, '#5962 block builders: a clean round records one right, a round with wrong cells records one wrong ' + bad.join(' | ')); }
  await b.close(); L.finish('explore2-' + L.variant, res);
})();
