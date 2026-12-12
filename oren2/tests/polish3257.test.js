// #3257 polish: trip fact texts (polar bear emoji, trees sentence, desert-night distractor), the #1325/#1565 comment order in mergeIn,
// 3 path steps through stepStart/stepCheck move the story 3 scenes, the opening shows once across a reload, the story line is in the parent's day view.
const L = require('./lib'); const fs = require('fs'); const { chromium } = require('playwright'); const sleep = ms => new Promise(r => setTimeout(r, ms));
const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
(async () => {
  const trip = fs.readFileSync(__dirname + '/../trip.js', 'utf8'), core = fs.readFileSync(__dirname + '/../core.html', 'utf8');
  ok('polar-bear fact card uses the polar bear emoji', /F\('דֻּבִּים לְבָנִים[^']*','🐻‍❄️'/.test(trip));
  ok('trees fact is the softer sentence', trip.includes("F('הָעֵצִים עוֹזְרִים לַעֲשׂוֹת אֶת הָאֲוִיר שֶׁאָנוּ נוֹשְׁמִים.'"));
  ok('desert-night wrong answer is a temperature word', !trip.includes("'גֶּשֶׁם חָזָק'") && /אֵיךְ בַּמִּדְבָּר בַּלַּיְלָה\?','קַר',\['חַם מְאֹד','חַם'\]/.test(trip));
  const line = core.split('\n').find(l => l.includes('save.mixIntro=1')) || '';
  ok('#1325 comment sits on the mix line, the #1565 comment on the mixIntro line', !/mixIntro=1;[^\n]*#1325/.test(line) && /save\.mix=m;\}[^\n]*#1325/.test(core.split('\n').find(l => l.includes('STORYMIX.merge')) + '') );
  const b = await chromium.launch(); const ctx = await b.newContext({ viewport: { width: 1366, height: 768 } });
  /* a new context starts with empty storage; clearing it from an init script on every load (guarded by sessionStorage) sometimes ran again after the reload (a flake, #3391) */
  await ctx.addInitScript(() => { window.__fast = true; window.__noFamily = true; window.__mixIntro = true; });
  const p = await ctx.newPage(); const errs = []; p.on('pageerror', e => errs.push(e.message)); p.on('dialog', d => d.dismiss());
  const boot = async () => { await p.goto(L.URL); await p.waitForFunction(() => window.TAL && window.OREN, null, { timeout: 20000 }); await L.noCoach(p); };
  await boot();
  // 3 path steps, each through stepStart/stepCheck: the story moves 3 scenes
  const r3 = await p.evaluate(async () => { const O = window.OREN, T = window.TAL, F = window.FRIEND, M = window.STORYMIX, w = ms => new Promise(r => setTimeout(r, ms));
    O.save.story.intro = 1; O.save.mixIntro = 1; T.S().prof = { an: 'cat', col: '#3a8fc4', love: 'art' }; O.save.mix = { c: 1, s: 1 }; T.S().daily = null; T.chooseDay('math', null, 1);
    const d = T.dailyEnsure(); d.t = ['add-0', 'add-0', 'add-0']; d.done = [0, 0, 0]; d.bs = 0; d.sp = {}; O.persist(); const i0 = M.idx(M.pos());
    for (let i = 0; i < 3; i++) { F.stepStart(i); d.done[i] = 1; F.stepCheck(); await w(100); }
    return { moved: M.idx(M.pos()) - i0 }; });
  ok('3 finished path steps (stepStart/stepCheck) move the story exactly 3 scenes', r3.moved === 3, JSON.stringify(r3));
  // the opening once across a reload
  const a = await p.evaluate(async () => { const O = window.OREN, F = window.FRIEND; delete O.save.mixIntro; O.save.mix = { c: 1, s: 1 }; O.persist(); const first = F.mixIntro(); const up = !!document.querySelector('.frintro'); const btn = document.querySelector('.frintro button'); if (btn) btn.click(); return { first, up, seen: O.save.mixIntro }; });
  ok('the opening shows the first time', a.first === true && a.up && a.seen === 1, JSON.stringify(a));
  await boot();
  const c = await p.evaluate(() => { const F = window.FRIEND; const again = F.mixIntro(); return { again, up: !!document.querySelector('.frintro'), seen: window.OREN.save.mixIntro }; });
  ok('after a reload the opening is not shown again', c.again === false && !c.up && c.seen === 1, JSON.stringify(c));
  // the story line in the parent's day view
  const v = await p.evaluate(async () => { const T = window.TAL, O = window.OREN, w = ms => new Promise(r => setTimeout(r, ms)); T.parentPanel('day'); await w(1200); const e = document.querySelector('#sPar .pday .pdstory'); return { t: e ? e.textContent : '' }; });
  ok('the parent day view shows the story line', v.t.length > 5, JSON.stringify(v));
  ok('no page errors', errs.length === 0, errs.join(';'));
  await b.close(); L.finish('polish3257', res); })();
