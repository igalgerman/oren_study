// Healthy screen time (health.js): body breaks at the end of an activity, meal pauses by the clock,
// topic switching (#1725: only a once-a-day suggestion, never a lock), parent settings, family merge.
// Time is simulated through HEALTH.clock.  Usage: node tests/health.test.js [desktop|phone]   (HSHOTS=dir saves screenshots)
const L = require('./lib');
const fs = require('fs'), path = require('path');
const { chromium } = require('playwright'); const sleep = ms => new Promise(r => setTimeout(r, ms));
const res = []; const ok = (n, c, i = '') => { res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : '')); if (process.env.DBG) console.log(res[res.length - 1]); };
// the built game; if health.js is not injected yet, inject it here
let html = fs.readFileSync(path.join(L.ROOT, 'index.html'), 'utf8');
const BUILT = html.includes('window.HEALTH=H');   // integrated into the game (phase 2): also test the parent panel and sync
if (!BUILT) {
  const css = fs.readFileSync(path.join(L.ROOT, 'health.css'), 'utf8'), js = require('../cf/tools/kidname.js').fill(fs.readFileSync(path.join(L.ROOT, 'health.js'), 'utf8'), require('../cf/tools/kidname.js').dummy());   // #791 tokens -> the dummy, as the build
  html = html.replace('<!--/TALENTS-->', '<style>' + css + '</style>\n<script>\n' + js + '\n</script>\n<!--/TALENTS-->');
}
const PAGE = path.join(L.TMP, 'health-' + L.variant + '.html'); fs.mkdirSync(L.TMP, { recursive: true }); fs.writeFileSync(PAGE, L.wrap(html));
const SH = process.env.HSHOTS; if (SH) fs.mkdirSync(SH, { recursive: true });
(async () => {
  const b = await chromium.launch(); const ctx = await b.newContext(L.VIEWPORT);
  await ctx.addInitScript(() => { window.__fast = true; window.__noFamily = true; window.__health = true; });
  const p = await ctx.newPage(); p.setDefaultTimeout(5000); const errs = []; p.on('pageerror', e => errs.push(e.message));
  const shot = async n => { if (SH) await p.screenshot({ path: path.join(SH, n + '-' + L.variant + '.png') }); };
  const T0 = '2026-11-25T10:00:00';
  const boot = async t => {
    await p.waitForFunction(() => window.HEALTH && window.TAL && window.TAL.S, null, { timeout: 15000 });
    await p.evaluate(t => { window.__t = +new Date(t); window.HEALTH.clock = () => window.__t; const O = window.OREN, T = window.TAL; O.save.story.intro = 1; T.S().prof = T.S().prof || { an: 'cat', col: '#3a8fc4', love: 'art' }; }, t);
    await L.noCoach(p);
  };
  const clock = (ms) => p.evaluate(ms => { window.__t += ms; }, ms);
  const setClock = (t) => p.evaluate(t => { window.__t = +new Date(t); }, t);
  const home = () => p.evaluate(() => { window.OREN.showMap(); });
  const ticks = (min) => p.evaluate(min => { for (let i = 0; i < min * 4; i++) { window.__t += 15000; window.HEALTH.tick(15); } }, min);
  const st = () => p.evaluate(() => { const r = window.HEALTH.day(); return JSON.parse(JSON.stringify(r)); });
  const lock = () => p.evaluate(() => { const e = document.querySelector('.hlock'); if (!e) return null; const bt = e.querySelector('.hback'); return { cls: e.className, h2: (e.querySelector('h2') || {}).textContent, sub: (e.querySelector('.sub') || {}).textContent, dis: bt ? bt.disabled : null, cards: [...e.querySelectorAll('.hcards .dcard b')].map(x => x.textContent), one: !!e.querySelector('.hcont'), cont: (e.querySelector('.hcont') || {}).textContent,  par: !!e.querySelector('.hpar') }; });
  const pressBack = () => p.locator('.hlock .hback').click();
  const readAct = () => p.evaluate(() => window.TAL.dailyPool().find(id => window.HEALTH.domOf(id) === 'read'));
  // a whole activity: start it, finish it, press "continue" on the result window
  const playAct = async (id) => { await p.evaluate(id => { const T = window.TAL, O = window.OREN; T.ACT[id].run(() => O.showMap()); }, id); await sleep(150);
    await p.evaluate(id => { const T = window.TAL, O = window.OREN; T.finishAct(id, 0, 5, 0, () => O.showMap()); }, id); await sleep(150);
    await p.locator('#ov .bigbtn:not(.plain)').click(); await sleep(400); };

  await p.goto('file://' + PAGE); await boot(T0); await home(); await sleep(300);
  ok('nothing shows at the start', !(await lock()));
  // ---------- body breaks ----------
  await ticks(19); await sleep(300); ok('no break before the interval', !(await lock()));
  await ticks(1.25); await sleep(300); let l = await lock();
  ok('after 20 active minutes, at home: a break screen', l && /hbrk/.test(l.cls), JSON.stringify(l));
  ok('the first break: water', l && l.h2 === 'בּוֹא נִשְׁתֶּה מַיִם!', l && l.h2);
  ok('"I\'m back" waits for a short countdown', l && l.dis === true);
  await shot('break-water');
  await clock(31000); await sleep(400); l = await lock(); ok('then the button turns on', l && l.dis === false);
  await pressBack(); await sleep(450); ok('back where he was (home)', !(await lock()) && await p.evaluate(() => !document.getElementById('sHome').hidden));
  let r = await st(); ok('break logged as taken', r.breaks.length === 1 && r.breaks[0].k === 'water' && r.breaks[0].ok === 1, JSON.stringify(r.breaks));
  // never in the middle of an activity
  const rid = await readAct(); ok('a reading activity exists', !!rid, rid);
  await p.evaluate(id => window.TAL.ACT[id].run(() => window.OREN.showMap()), rid); await sleep(200);
  await ticks(21); await sleep(1300); ok('no break in the middle of an activity', !(await lock()));
  await p.evaluate(id => window.TAL.finishAct(id, 0, 5, 0, () => window.OREN.showMap()), rid); await sleep(1300);
  ok('not over the result window either', !(await lock()) && await p.evaluate(() => !document.getElementById('ov').hidden));
  await p.locator('#ov .bigbtn:not(.plain)').click(); await sleep(400); l = await lock();
  ok('the break comes when the activity ends', l && /hbrk/.test(l.cls));
  ok('breaks rotate (2nd: toilet)', l && l.h2 === 'אוּלַי צָרִיךְ לָלֶכֶת לַשֵּׁרוּתִים?', l && l.h2);
  r = await st(); ok('activities and minutes are counted per domain', (r.act.read | 0) >= 1 && (r.dom.read | 0) >= 20 * 60, JSON.stringify({ act: r.act, dom: r.dom }));
  await clock(31000); await sleep(350); await pressBack(); await sleep(500); l = await lock();
  // ---------- topic switching (right after the break: 21 minutes of reading) ----------
  ok('over 15 minutes of reading: the friend suggests something else (#1725 one gentle line, no "tomorrow")', l && /htopic/.test(l.cls) && l.h2 === 'עָשִׂינוּ הַמּוֹן קְרִיאָה הַיּוֹם!' && l.sub === 'רוֹצֶה לְנַסּוֹת גַּם מַשֶּׁהוּ אַחֵר?' && !/מָחָר|מחר/.test(l.h2 + l.sub), JSON.stringify(l));
  ok('two big cards of other domains + the big "continue playing" button', l && l.cards.length === 2 && !l.cards.includes('קוֹרְאִים וְכוֹתְבִים') && l.one && l.cont === 'לְהַמְשִׁיךְ לְשַׂחֵק', JSON.stringify(l && l.cards));
  await shot('topic');
  await p.locator('.hlock .hcont').click(); await sleep(400); ok('"continue playing" closes it', !(await lock()));
  r = await st(); ok('#1725 reading does NOT rest: only a once-a-day suggestion is logged', r.sug.read === 1 && await p.evaluate(() => !window.HEALTH.resting && !window.HEALTH.review));
  await playAct(rid); l = await lock(); ok('#1725 after the suggestion: never asked again for reading today', !l || !/htopic/.test(l.cls));
  if (l) { await p.evaluate(() => { document.querySelectorAll('.hlock').forEach(e => e.remove()); document.body.classList.remove('hlocked'); }); }
  // no resting doors: a save with today\'s rest/one set is ignored
  await p.evaluate(() => { const r = window.HEALTH.day(); r.rest = { read: 'x', arcade: 'arcade' }; r.one = { read: 1 }; r.ov = {}; const T = window.TAL; document.getElementById('dlg').hidden = true; T.openGroup(T.GROUPS.find(g => g.id === 'readg')); }); await sleep(300);
  const moons = await p.evaluate(() => [...document.querySelectorAll('#sTal .bld.hrest, #sTal .hmoon')].length);
  ok('#1725 a save with today\'s rest set: no moon, no resting door, not locked', moons === 0 && !(await lock()) && await p.evaluate(() => !window.HEALTH.resting && !window.HEALTH.review));
  await p.locator('#sTal .bld').first().click(); await sleep(300); ok('#1725 tapping a building opens it (no suggestion screen)', !(await lock()));
  await p.evaluate(() => { const r = window.HEALTH.day(); r.rest = {}; r.one = {}; });
  // #1725 the setting: off -> no suggestion; 30 -> not yet at 20 min
  await p.evaluate(() => { const H = window.HEALTH, r = H.day(); r.sug = {}; r.dom.read = 40 * 60; H.setCfg('thr', 0); });
  ok('#1725 setting off: no suggestion, even after 40 minutes', await p.evaluate(() => { const H = window.HEALTH; return !H.cfg().thr; }));
  await p.evaluate(() => { const id = window.TAL.dailyPool().find(id => window.HEALTH.domOf(id) === 'read'); window.HEALTH.onActivityEnd('read', id); }); await sleep(2900); await p.evaluate(() => window.HEALTH.check()); await sleep(200);
  ok('#1725 setting off: nothing shows after the activity', !(await lock()));
  await p.evaluate(() => { window.HEALTH.setCfg('thr', 30); const r = window.HEALTH.day(); r.dom.read = 20 * 60; });
  ok('#1725 setting 30: cfg is 30', await p.evaluate(() => window.HEALTH.cfg().thr === 30));
  await p.evaluate(() => { const id = window.TAL.dailyPool().find(id => window.HEALTH.domOf(id) === 'read'); window.HEALTH.onActivityEnd('read', id); }); await sleep(2900); await p.evaluate(() => window.HEALTH.check()); await sleep(200);
  ok('#1725 setting 30: 20 minutes of reading gives no suggestion', !(await lock()) && !(await st()).sug.read);
  await p.evaluate(() => { window.HEALTH.setCfg('thr', 15); const r = window.HEALTH.day(); r.sug = {}; r.dom.read = 0; });
  // #634 no count limit: many short activities in one domain never close it for the day (only the minutes setting does)
  const sid = await p.evaluate(() => window.TAL.dailyPool().find(id => window.HEALTH.domOf(id) === 'sci'));
  if (sid) { for (let i = 0; i < 5; i++) { await playAct(sid); if (await lock()) break; }
    ok('#634 5 science activities: no topic switch by count', !(await lock()) && !(await st()).sug.sci);
    /* the minutes still do (the parent's setting): 16 min of science, then the topic switch */
    await p.evaluate(id => { const r = window.HEALTH.day(); r.dom.sci = 16 * 60; window.HEALTH.onActivityEnd('sci', id); }, sid); await sleep(2900); await p.evaluate(() => window.HEALTH.check()); await sleep(200);
    l = await lock(); ok('#634 16 minutes of science: topic switch for science', l && l.h2 === 'עָשִׂינוּ הַמּוֹן מַדָּע הַיּוֹם!', l && l.h2);
    if (l) { await p.locator('.hlock .hcont').click(); await sleep(300); } }
  // calm never rests
  await p.evaluate(() => { const r = window.HEALTH.day(); r.dom.calm = 3600; r.act.calm = 9; window.HEALTH.onActivityEnd('calm', 'x'); }); await sleep(2900); await p.evaluate(() => window.HEALTH.check()); await sleep(200);
  ok('calm activities never rest', !(await lock()) && !(await st()).rest.calm);
  // movement + eyes
  await p.evaluate(() => window.HEALTH.showBreak()); await sleep(200); l = await lock();
  ok('3rd: movement, the friend jumps', l && /hjump|hstretch/.test(l.cls) && /קוֹפְצִים|מִתְמַתְּחִים/.test(l.h2), l && l.h2);
  await sleep(300); await shot('break-move'); await clock(31000); await sleep(350); await pressBack(); await sleep(400);
  await p.evaluate(() => window.HEALTH.showBreak()); await sleep(200); l = await lock(); ok('4th: eyes rest', l && l.h2 === 'מְנוּחָה לָעֵינַיִם');
  await clock(21000); await sleep(350); await pressBack(); await sleep(400);
  // ---------- meals ----------
  // #1434 default: NO scheduled meal pause, also with old saved settings (old default times in set.hl.meals are ignored)
  await p.evaluate(() => { window.TAL.S().set.hl = Object.assign(window.TAL.S().set.hl || {}, { meals: { b: '07:30', l: '13:00', d: '18:30' } }); });
  await home(); await setClock('2026-11-25T13:05:00'); await p.evaluate(() => window.HEALTH.check()); await sleep(300);
  ok('#1434 no meal pause by default, even with old saved default times', !(await lock()) && !(await p.evaluate(() => Object.keys(window.HEALTH.cfg().meals).length)));
  await p.evaluate(() => { window.__t = +new Date('2026-11-25T07:35:00'); window.HEALTH.setCfg('meals', { b: '07:30', l: '13:00', d: '18:30' });; window.HEALTH.setCfg('off', { water: 1, toilet: 1, move: 1, eyes: 1 }); });
  // #1434 root cause of the stuck screen: the family merge swaps the day's meal records, so "I ate" wrote to an orphan and the pause came back
  await home(); await setClock('2026-11-25T07:35:00'); await p.evaluate(() => window.HEALTH.check()); await sleep(300);
  await p.evaluate(() => { const O = window.OREN, H = window.HEALTH, d = JSON.parse(JSON.stringify(O.save.health)); O.save.health = H.merge(O.save.health, d); const k = Object.keys(O.save.health)[0]; O.save.health[k].meals.b = Object.assign({}, O.save.health[k].meals.b); });
  { const l0 = await lock(); ok('#1434 the typed 07:30 meal pause shows', l0 && /hmeal/.test(l0.cls), JSON.stringify(l0)); }
  await clock(10 * 60000 + 1000); await sleep(400); await pressBack(); await sleep(400);
  await p.evaluate(() => window.HEALTH.check()); await sleep(300);
  ok('#1434 "I ate" still frees the game after a family merge swapped the meal record', !(await lock()) && (await st()).meals.b.e > 0);
  // #1434 owner point: from the parent panel on another device the parent clears the meal time (or turns meal pauses off) while the pause is on the kid's screen:
  // the family sync swaps set for the parent's newer copy, and the pause ends within the next checks, without a reload (window.__live is gone after a reload)
  const mealAgain = async () => { await p.evaluate(() => { window.__live = 1; delete window.HEALTH.day().meals.b; }); await home(); await setClock('2026-11-25T07:50:00'); await p.evaluate(() => window.HEALTH.check()); await sleep(300); return lock(); };
  const synced = how => p.evaluate(how => { const O = window.OREN, s = JSON.parse(JSON.stringify(O.save.set)); if (how === 'clear') delete s.hl.mt.b; else s.hl.off = Object.assign({}, s.hl.off, { meal: 1 }); O.save.set = s; }, how);
  { const l1 = await mealAgain(); ok('#1434 the breakfast pause is on screen (again)', l1 && /hmeal/.test(l1.cls), JSON.stringify(l1)); }
  await synced('clear'); await clock(2000); await sleep(1500);
  { const mb = (await st()).meals.b; ok('#1434 the parent clears the time on another device: the pause on screen ends without reload, logged as ended by a parent', !(await lock()) && mb && mb.e > 0 && mb.p === 1 && await p.evaluate(() => window.__live === 1), JSON.stringify(mb)); }
  await p.evaluate(() => window.HEALTH.setCfg('meals', { b: '07:30' }));
  { const l1 = await mealAgain(); ok('#1434 with the time typed again the pause shows', l1 && /hmeal/.test(l1.cls), JSON.stringify(l1)); }
  await synced('off'); await clock(2000); await sleep(1500);
  { const mb = (await st()).meals.b; ok('#1434 the parent turns meal pauses off on another device: the pause on screen ends without reload', !(await lock()) && mb && mb.e > 0 && await p.evaluate(() => window.__live === 1), JSON.stringify(mb)); }
  { const om = await p.evaluate(() => { window.HEALTH.setCfg('meals', { b: '07:30' }); return !!window.HEALTH.cfg().off.meal; });
    ok('#1434 typing a meal time clears an old "meals off" (its chip is gone, so the parent could not see it)', !om); }
  await p.evaluate(() => { window.HEALTH.setCfg('meals', { b: 0 }); window.HEALTH.setCfg('off', { water: 0, toilet: 0, move: 0, eyes: 0 }); });
  await home(); await setClock('2026-11-25T13:05:00'); await p.evaluate(() => window.HEALTH.check()); await sleep(300); l = await lock();
  ok('lunch time: the game pauses', l && /hmeal/.test(l.cls) && l.h2 === 'הִגִּיעַ זְמַן לֶאֱכֹל!' && /נַמְשִׁיךְ אַחֲרֵי הָאֹכֶל/.test(l.sub), JSON.stringify(l));
  ok('"I ate" waits (minimum pause)', l && l.dis === true);
  await shot('meal');
  await clock(9 * 60000); await sleep(350); ok('still waiting after 9 minutes', (await lock()).dis === true);
  // a reload does not skip the meal
  await p.reload();
  await boot('2026-11-25T13:14:30'); await home(); await sleep(400); l = await lock();
  ok('after a reload the meal pause is still there', l && /hmeal/.test(l.cls));
  await clock(60000); await sleep(400); l = await lock(); ok('after 10 minutes "I ate" turns on', l && l.dis === false, JSON.stringify([l, await st().then(r => r.meals), await p.evaluate(() => new Date(window.HEALTH.clock()).toString())]));
  await pressBack(); await sleep(400); r = await st(); ok('meal logged', r.meals.l && r.meals.l.e > r.meals.l.s);
  await p.evaluate(() => window.HEALTH.check()); await sleep(200); ok('only once per meal per day', !(await lock()));
  // parent unlock with the password (existing login)
  if (await p.evaluate(() => !!window.TAL.login)) {
    await setClock('2026-11-25T18:40:00'); await p.evaluate(() => window.HEALTH.check()); await sleep(300); l = await lock();
    ok('dinner pause has a small parent button', l && /hmeal/.test(l.cls) && l.par);
    await p.locator('.hlock .hpar').click(); await sleep(300);
    await p.fill('#pw1', 'abcd'); if (await p.locator('#pw2').count()) await p.fill('#pw2', 'abcd'); await p.locator('#ov .bigbtn:not(.plain)').click(); await sleep(600);
    r = await st(); ok('the parent password ends the pause early', !(await lock()) && r.meals.d && r.meals.d.p === 1, JSON.stringify(r.meals));
  }
  // ---------- settings ----------
  await p.evaluate(() => { window.HEALTH.setCfg('off', { water: 1, toilet: 1, move: 1, eyes: 1, meal: 1 }); }); await ticks(40); await home(); await sleep(400);
  ok('all reminders off: no breaks', !(await lock()));
  await p.evaluate(() => { window.HEALTH.setCfg('off', { move: 0 }); window.HEALTH.setCfg('brk', 15); }); await home(); await sleep(400); l = await lock();
  ok('only movement on, every 15 minutes', l && /hjump|hstretch/.test(l.cls)); await clock(31000); await sleep(350); await pressBack(); await sleep(300);
  // parent panel
  if (BUILT) {
    /* #7: the settings live under הגדרות, today's log stays on the day tab */
    await p.evaluate(() => window.TAL.parentPanel('rem')); await sleep(400);
    const lg0 = await p.evaluate(() => { const lg = [...document.querySelectorAll('#sPar .psec')].find(x => /הפסקות וזמן לפי תחום/.test(x.textContent)); return { log: lg ? lg.textContent : '', set: /הפסקות, ארוחות/.test(document.getElementById('sPar').textContent), old: /תזכורת הפסקה אחרי/.test(document.getElementById('sPar').textContent) }; });
    await p.evaluate(() => window.TAL.parentPanel('health')); await sleep(400);
    const pn = await p.evaluate(() => { const s = [...document.querySelectorAll('#sPar .psec')].find(x => /הפסקות, ארוחות/.test(x.textContent));
      return { sec: !!s, chips: s ? s.querySelectorAll('.pchip').length : 0, times: s ? s.querySelectorAll('input[type=time]').length : 0, old: /תזכורת הפסקה אחרי/.test(document.getElementById('sPar').textContent) }; });
    pn.log = lg0.log; pn.old = pn.old || lg0.old; pn.onDay = lg0.set;
    ok('#7 break settings are not on the day tab', !pn.onDay);
    ok('parent panel: reminders, interval, meal times, topic threshold', pn.sec && pn.chips === 10 && pn.times === 3, JSON.stringify(pn));
    ok('parent panel: today\'s log (breaks, minutes per domain)', /קריאה וכתיבה/.test(pn.log) && /💧/.test(pn.log), pn.log.slice(0, 200));
    ok('the old break reminder row is gone', !pn.old);
    await p.evaluate(() => { const s = [...document.querySelectorAll('#sPar .psec')].find(x => /הפסקות, ארוחות/.test(x.textContent)); s.scrollIntoView(); }); await sleep(200); await shot('parent');
    await p.locator('#sPar .psec', { hasText: 'הפסקות, ארוחות' }).locator('.pchip', { hasText: '30 דק׳' }).first().click(); await sleep(300);
    ok('interval chip saves', await p.evaluate(() => window.HEALTH.cfg().brk === 30));
    await p.evaluate(() => window.OREN.showMap()); await sleep(200);
  }
  // ---------- #46: a reminder from the parent (bathroom / water / eat), now or in X minutes ----------
  await p.evaluate(() => { window.__says = []; const O = window.OREN, s0 = O.say; O.say = t => { window.__says.push(String(t)); return s0 && s0(t); }; });
  const rem = () => p.evaluate(() => { const e = document.querySelector('.hlock.hrem'); if (!e) return null; return { h2: (e.querySelector('h2') || {}).textContent, ok: !!e.querySelector('.hback'), dis: (e.querySelector('.hback') || {}).disabled, k: (e.querySelector('.hk') || {}).textContent }; });
  ok('three fixed reminder sentences, with nikud', await p.evaluate(() => { const t = window.HEALTH.remTexts(); return t.length === 3 && t.every(s => /[ְ-ּ]/.test(s)); }));
  if (BUILT) {
    await p.evaluate(() => window.TAL.parentPanel('rem')); await sleep(400);
    const rs = p.locator('#sPar .psec', { hasText: 'תזכורת לנועם' });
    const rp = await rs.evaluate(s => ({ big: [...s.querySelectorAll('.bigbtn')].map(b => b.textContent.trim()), chips: [...s.querySelectorAll('.pchip')].map(b => b.textContent.trim()), inputs: s.querySelectorAll('input,textarea').length })).catch(() => null);
    ok('parent panel: 3 reminder buttons, "now" or in X minutes, one message field (#353)', rp && rp.big.length === 3 && rp.chips[0] === 'עכשיו' && rp.chips.length >= 3 && rp.inputs === 1, JSON.stringify(rp));
    await rs.locator('.pchip', { hasText: /^5 דק׳$/ }).click(); await sleep(200);
    await p.locator('#sPar .psec', { hasText: 'תזכורת לנועם' }).locator('.bigbtn', { hasText: 'מים' }).click(); await sleep(300);
    const sr = await p.evaluate(() => ({ r: window.TAL.S().set.rem, now: window.HEALTH.clock() }));
    ok('parent sends "water in 5 minutes"', sr.r && sr.r.k === 'water' && sr.r.at === sr.now + 5 * 60000 && !sr.r.ok, JSON.stringify(sr));
    ok('the panel says when it will show', /תופיע ב-/.test(await p.locator('#sPar .psec', { hasText: 'תזכורת לנועם' }).textContent()));
    await shot('parent-reminder');
    await p.evaluate(() => window.OREN.showMap()); await sleep(200);
  } else await p.evaluate(() => { window.TAL.S().set.rem = { k: 'water', at: window.HEALTH.clock() + 5 * 60000, t: window.HEALTH.clock() }; });
  await p.evaluate(() => window.HEALTH.check()); await sleep(200); ok('a later reminder waits for its time', !(await rem()));
  await clock(5 * 60000); await p.evaluate(() => window.HEALTH.check()); await sleep(600); l = await rem();
  ok('at its time, at home: a big picture with the sentence', l && l.k === '💧' && /לִשְׁתּוֹת מַיִם/.test(l.h2) && l.ok && !l.dis, JSON.stringify(l));
  ok('the game voice reads it', await p.evaluate(() => window.__says.some(s => /מַיִם/.test(s))));
  await shot('reminder-water');
  await pressBack(); await sleep(400);
  ok('ok dismisses it, and it is marked seen', !(await rem()) && await p.evaluate(() => window.TAL.S().set.rem.ok === 1));
  await p.evaluate(() => window.HEALTH.check()); await sleep(200); ok('and it does not come back', !(await rem()));
  // it does not interrupt: during an activity it waits for the end
  await p.evaluate(id => window.TAL.ACT[id].run(() => window.OREN.showMap()), rid); await sleep(200);
  await p.evaluate(() => { const t = window.HEALTH.clock(); window.TAL.S().set.rem = { k: 'toilet', at: t, t }; window.HEALTH.check(); }); await sleep(300);
  await clock(30000); await p.evaluate(() => window.HEALTH.check()); await sleep(300);
  ok('reminder "now" does not interrupt an activity', !(await rem()));
  await p.evaluate(id => window.TAL.finishAct(id, 0, 5, 0, () => window.OREN.showMap()), rid); await sleep(600);
  ok('not over the result window', !(await rem()));
  await p.locator('#ov .bigbtn:not(.plain)').click(); await sleep(500); l = await rem();
  ok('it shows when the activity ends', l && l.k === '🚽' && /לַשֵּׁרוּתִים/.test(l.h2), JSON.stringify(l));
  await pressBack(); await sleep(400); if (await lock()) { await clock(31000); await sleep(400); await pressBack(); await sleep(400); }
  // ... but at most about a minute
  await p.evaluate(id => window.TAL.ACT[id].run(() => window.OREN.showMap()), rid); await sleep(200);
  await p.evaluate(() => { const t = window.HEALTH.clock(); window.TAL.S().set.rem = { k: 'eat', at: t, t }; window.HEALTH.check(); }); await sleep(300);
  await clock(61000); await p.evaluate(() => window.HEALTH.check()); await sleep(400); l = await rem();
  ok('after about a minute it shows even in an activity', l && l.k === '🍽️' && /לֶאֱכֹל/.test(l.h2), JSON.stringify(l));
  await pressBack(); await sleep(300); await p.evaluate(() => window.OREN.showMap()); await sleep(300);
  if (await lock()) { await clock(31000); await sleep(400); await pressBack(); await sleep(400); }
  // an old reminder (device was off for hours) is not shown
  await p.evaluate(() => { const t = window.HEALTH.clock() - 3 * 3600e3; window.TAL.S().set.rem = { k: 'water', at: t, t }; window.HEALTH.check(); }); await sleep(300);
  ok('a reminder from hours ago is skipped', !(await rem()));
  // ---------- #353: a typed message from the parent, the friend says it aloud ----------
  const msg = () => p.evaluate(() => { const e = document.querySelector('.hlock.hmsg'); if (!e) return null; return { h2: (e.querySelector('h2') || {}).textContent, again: !!e.querySelector('.hagain'), close: !!e.querySelector('.hback'), faces: [...e.querySelectorAll('.hface')].map(b => b.textContent), fr: !!e.querySelector('.hav') }; });
  const TXT = 'נועם, יש לך 2 דקות ואז לאכול <b>';
  if (BUILT) {
    await p.evaluate(() => window.TAL.parentPanel('rem')); await sleep(400);
    const ms = () => p.locator('#sPar .psec', { hasText: 'תזכורת לנועם' });
    const fld = await ms().evaluate(s => { const i = s.querySelector('input.hmsgin'); return i ? { ph: i.placeholder, max: i.maxLength, lbl: s.textContent.includes('הודעה מהחבר') } : null; }).catch(() => null);
    ok('#353 one text field "a message from the friend", max ~120 chars', fld && fld.lbl && fld.max >= 100 && fld.max <= 140, JSON.stringify(fld));
    // #674 what an AI helper (MCP) sent or changed is listed in this tab, only when there is something
    ok('#674 no AI list when the AI did nothing', !(await ms().locator('.pmcplog').count()));
    await p.evaluate(() => { window.TAL.S().set.mcpLog = [{ t: Date.now(), tool: 'send_message', x: 'כל הכבוד' }, { t: Date.now(), tool: 'pause_today', x: '' }]; window.TAL.parentPanel('rem'); }); await sleep(400);
    { const t = await ms().locator('.pmcplog').textContent().catch(() => ''); ok('#674 the panel lists what the AI sent or changed', /עוזר AI/.test(t) && /הודעה · כל הכבוד/.test(t) && /עצירה להיום/.test(t), t); }
    await p.evaluate(() => { window.TAL.S().set.mcpLog = null; window.TAL.parentPanel('rem'); }); await sleep(300);
    await p.evaluate(() => { window.TAL.S().set.rem = null; });
    await ms().locator('.pchip', { hasText: /^עכשיו$/ }).click(); await sleep(200);
    await ms().locator('input.hmsgin').fill('   '); const dis = await ms().locator('.hmsgsend').isDisabled();
    await ms().locator('.hmsgsend').evaluate(b => { b.disabled = false; b.click(); }); await sleep(200);
    ok('#353 an empty / only-spaces message cannot be sent', dis && await p.evaluate(() => !window.TAL.S().set.rem));
    await ms().locator('input.hmsgin').fill(TXT); await sleep(100);
    await p.evaluate(() => { const s = [...document.querySelectorAll('#sPar .psec')].find(x => /תזכורת לנועם/.test(x.textContent)); s.scrollIntoView(); }); await shot('parent-message');
    await ms().locator('.hmsgsend').click(); await sleep(300);
    const sm = await p.evaluate(() => ({ r: window.TAL.S().set.rem, now: window.HEALTH.clock() }));
    ok('#353 parent sends the text "now", same delivery path as the reminders', sm.r && sm.r.k === 'msg' && sm.r.x === 'נועם, יש לך 2 דקות ואז לאכול <b>' && sm.r.at === sm.now && !sm.r.ok, JSON.stringify(sm));
    ok('#353 #617 the panel says it was sent ("נשלח…") until his device shows it', /נשלח…/.test(await ms().textContent()));
    await p.evaluate(() => { window.__msg = window.TAL.S().set.rem; window.TAL.S().set.rem = null; window.OREN.showMap(); }); await sleep(200);
  } else await p.evaluate(x => { window.__msg = { k: 'msg', x }; }, TXT);
  // "now" during an activity: delivered at the next safe point (the end of the activity)
  await p.evaluate(id => window.TAL.ACT[id].run(() => window.OREN.showMap()), rid); await sleep(200);
  await p.evaluate(() => { window.__says = []; const t = window.HEALTH.clock(); window.TAL.S().set.rem = Object.assign({}, window.__msg, { at: t, t }); window.HEALTH.check(); }); await sleep(300);
  ok('#353 the message does not interrupt an activity', !(await msg()));
  await p.evaluate(id => window.TAL.finishAct(id, 0, 5, 0, () => window.OREN.showMap()), rid); await sleep(600);
  await p.locator('#ov .bigbtn:not(.plain)').click(); await sleep(700); l = await msg();
  ok('#353 at the end of the activity: the friend big, the text big, hear-again; #413 the kid answers with one face (no other close)', l && l.fr && l.h2 === TXT && l.again && !l.close && l.faces.length >= 3 && l.faces.length <= 5, JSON.stringify(l));
  ok('#353 the friend says the text in the game voice', await p.evaluate(x => window.__says.some(s => s.includes('נועם, יש לך 2 דקות ואז לאכול')), TXT), JSON.stringify(await p.evaluate(() => window.__says)));
  ok('#353 digits are spoken as Hebrew words (#122 path)', await p.evaluate(() => !/\d/.test(window.__fullSpell('יש לך 2 דקות')) && /שתי/.test(window.__fullSpell('יש לך 2 דקות'))));
  await shot('message-kid');
  await p.evaluate(() => { window.__says = []; }); await p.locator('.hlock .hagain').click(); await sleep(300);
  ok('#353 "hear again" says it again', await p.evaluate(() => window.__says.some(s => s.includes('2 דקות'))) && !!(await msg()));
  ok('#353 shown = said', await p.evaluate(() => !!window.TAL.S().set.rem.s));
  const face = await p.locator('.hlock .hface').nth(1).textContent(); await p.locator('.hlock .hface').nth(1).click(); await sleep(300);
  ok('#353 a face closes it and it does not come back', !(await msg()) && await p.evaluate(() => { window.HEALTH.check(); return window.TAL.S().set.rem.ok === 1 && !document.querySelector('.hlock.hmsg'); }));
  ok('#413 the face the kid tapped is stored as his answer', await p.evaluate(f => window.TAL.S().set.rem.f === f, face), face);
  if (BUILT) { await p.evaluate(() => window.TAL.parentPanel('rem')); await sleep(300);
    const pt = await p.locator('#sPar .psec', { hasText: 'תזכורת לנועם' }).textContent();
    ok('#353 #617 the parent sees "נועם שמע ✓"; #413 and the kid\'s face answer', /נועם שמע ✓/.test(pt) && pt.includes('נועם ענה') && pt.includes(face), pt.slice(0, 200));
    await p.evaluate(() => window.OREN.showMap()); await sleep(300); }
  // ---------- #413: 6 ready one-tap messages, pre-generated audio ----------
  const rd = await p.evaluate(() => { const R = window.HEALTH.readyMsgs(), L = new Set(window.TAL.choiceList()), sp = window.TAL.spk; return { R, nik: R.every(x => /[ְ-ּ]/.test(x)), pre: R.filter(x => !L.has(sp(x))) }; });
  ok('#413 six ready messages, Hebrew with nikud', rd.R.length === 6 && rd.nik && rd.R.includes('אַבָּא גֵּאֶה בְּךָ!') && rd.R.includes('עוֹד מְעַט אוֹכֶל!'), JSON.stringify(rd.R));
  ok('#413 every ready message is in the pregen list (audio made in advance)', !rd.pre.length, JSON.stringify(rd.pre));
  // ---------- #6013: the topic suggestions in the pregen list: one line per topic that can be suggested, none for a free topic (calm) ----------
  const LINES = ['עָשִׂינוּ הַמּוֹן חֶשְׁבּוֹן הַיּוֹם!', 'עָשִׂינוּ הַמּוֹן קְרִיאָה הַיּוֹם!', 'עָשִׂינוּ הַמּוֹן אַנְגְּלִית הַיּוֹם!', 'עָשִׂינוּ הַמּוֹן חֲשִׁיבָה הַיּוֹם!',
    'עָשִׂינוּ הַמּוֹן מַדָּע הַיּוֹם!', 'עָשִׂינוּ הַמּוֹן יְצִירָה הַיּוֹם!', 'עָשִׂינוּ הַמּוֹן מוּזִיקָה הַיּוֹם!', 'שִׂחַקְנוּ הַמּוֹן בָּאַרְקֵייד הַיּוֹם!'].map(x => x + ' רוֹצֶה לְנַסּוֹת גַּם מַשֶּׁהוּ אַחֵר?');
  const tl = await p.evaluate(X => { const T = window.TAL, D = window.HEALTH.DOMS, want = X.map(T.spk), sub = T.spk('רוֹצֶה לְנַסּוֹת גַּם מַשֶּׁהוּ אַחֵר?'), got = T.choiceList().filter(x => x.endsWith(sub) && x !== sub);
    return { free: D.filter(d => d.free).map(d => d.id), can: D.filter(d => !d.free).length, lost: want.filter(x => !got.includes(x)), extra: got.filter(x => !want.includes(x)) }; }, LINES);
  ok('#6013 the voice list has no topic suggestion for a free topic (calm)', tl.free.includes('calm') && !tl.extra.length, JSON.stringify(tl));
  ok('#6013 every topic that can be suggested has its line in the voice list, same text', tl.can === LINES.length && !tl.lost.length, JSON.stringify(tl));
  if (BUILT) {
    await p.evaluate(() => { window.TAL.S().set.rem = null; window.TAL.parentPanel('rem'); }); await sleep(300);
    const ms = () => p.locator('#sPar .psec', { hasText: 'תזכורת לנועם' });
    const rb = await ms().evaluate(s => [...s.querySelectorAll('.hready')].map(b => b.textContent.trim()));
    ok('#413 the parent sees the 6 ready messages as one-tap buttons', rb.length === 6 && rb.includes('אַבָּא גֵּאֶה בְּךָ!'), JSON.stringify(rb));
    await ms().locator('.pchip', { hasText: /^עכשיו$/ }).click(); await sleep(200);
    await p.evaluate(() => { const s = [...document.querySelectorAll('#sPar .psec')].find(x => /תזכורת לנועם/.test(x.textContent)); s.scrollIntoView(); }); await shot('parent-ready');
    await ms().locator('.hready', { hasText: 'אַבָּא גֵּאֶה בְּךָ!' }).click(); await sleep(300);
    const r1 = await p.evaluate(() => ({ r: window.TAL.S().set.rem, now: window.HEALTH.clock() }));
    ok('#413 one tap sends it "now" (no typing)', r1.r && r1.r.k === 'msg' && r1.r.x === 'אַבָּא גֵּאֶה בְּךָ!' && r1.r.at === r1.now && !r1.r.ok, JSON.stringify(r1));
    await p.evaluate(() => { window.__says = []; window.OREN.showMap(); window.HEALTH.check(); }); await sleep(600);
    const k1 = await msg();
    ok('#413 the friend says the ready message at once (on home)', k1 && k1.h2 === 'אַבָּא גֵּאֶה בְּךָ!' && await p.evaluate(() => window.__says.some(s => s.includes(window.TAL.spk('אַבָּא גֵּאֶה בְּךָ!')))), JSON.stringify(k1));
    await shot('ready-kid');
    await p.locator('.hlock .hface').first().click(); await sleep(300);
    ok('#413 the kid answers with one face', !(await msg()) && await p.evaluate(() => !!window.TAL.S().set.rem.f));
    await p.evaluate(() => window.OREN.showMap()); await sleep(200);
  }
  await p.evaluate(() => { const t = window.HEALTH.clock(); window.TAL.S().set.rem = { k: 'msg', x: '   ', at: t, t }; window.HEALTH.check(); }); await sleep(300);
  ok('#353 an empty message is never shown', !(await msg()));
  await p.evaluate(() => { window.TAL.S().set.rem = null; });
  // ---------- tomorrow ----------
  await setClock('2026-11-26T09:00:00'); await p.evaluate(() => { const r = window.HEALTH.day(); r.on = 60; });
  ok('#1725 tomorrow nothing rests and the path has no review of rested domains (the old hooks are gone)', await p.evaluate(() => !window.HEALTH.resting && !window.HEALTH.review && !window.HEALTH.allow && !window.HEALTH.decorate));
  // ---------- family merge ----------
  const mg = await p.evaluate(() => window.HEALTH.merge({ '2026-11-25': { on: 100, ba: 50, dom: { math: 60 }, act: { math: 1 }, breaks: [{ k: 'water', t: '10:00' }], meals: {} } },
    { '2026-11-25': { on: 80, ba: 70, dom: { math: 30, read: 40 }, act: { math: 3 }, breaks: [{ k: 'water', t: '10:00', ok: 1 }, { k: 'eyes', t: '11:00' }], meals: { l: { s: 5, e: 9 } } } }));
  const m = mg['2026-11-25']; ok('merge: max per field, union of breaks', m.on === 100 && m.ba === 70 && m.dom.math === 60 && m.dom.read === 40 && m.act.math === 3 && m.breaks.length === 2 && m.breaks[0].ok === 1 && m.meals.l.e === 9, JSON.stringify(m));
  if (await p.evaluate(() => window.OREN.mergeIn.toString().includes('HEALTH') || window.OREN.mergeIn.toString().includes('health'))) {
    const fm = await p.evaluate(() => { const O = window.OREN; O.mergeIn({ health: { '2026-11-20': { on: 999, dom: { eng: 120 }, breaks: [] } } }); return O.save.health['2026-11-20']; });
    ok('family sync merges the health log', fm && fm.on === 999 && fm.dom.eng === 120, JSON.stringify(fm));
  }
  const cap = await p.evaluate(() => { const s = window.TAL.S(); for (let i = 0; i < 80; i++) s.health['2025-01-' + String(i).padStart(3, '0')] = { on: 1 }; window.__t += 864e5; window.HEALTH.day(); return Object.keys(s.health).length; });
  ok('history is capped at 60 days', cap <= 61, cap);
  // ---------- #388: in the daily path, a due break comes first, then the next mission starts by itself ----------
  {
    const acts = await p.evaluate(() => { const T = window.TAL, O = window.OREN, H = window.HEALTH; document.querySelectorAll('.hlock').forEach(e => e.remove()); document.body.classList.remove('hlocked'); document.getElementById('ov').hidden = true;
      H.setCfg('off', { water: 0, toilet: 0, move: 0, eyes: 0, meal: 1 }); H.setCfg('brk', 20);   /* earlier checks turned breaks off */
      const a = T.dailyPool().filter(id => T.ACT[id].run).slice(0, 2); window.__st = [];
      a.forEach(id => { const r = T.ACT[id].run; T.ACT[id].run = bk => { window.__bk = bk; window.__st.push(id); return r(bk); }; });
      T.S().daily = { d: O.today(), t: a, done: [0, 0], claimed: 0, ch: 'plan', cr: [] }; const r = H.day(); r.ba = r.on; O.showMap(); return a; });
    await p.evaluate(() => window.TAL_step(0)); await sleep(200);
    await ticks(21); await p.evaluate(() => { const r = window.HEALTH.day(); r.dom = {}; r.act = {}; }); await sleep(300);
    await p.evaluate(id => window.TAL.finishAct(id, 0, 5, 0, window.__bk), acts[0]); await sleep(300);
    await p.locator('#ov .bigbtn:not(.plain)').click(); await sleep(500); l = await lock();
    const s1 = await p.evaluate(() => window.__st.length);
    ok('#388 path: the break comes before the next mission', l && /hbrk/.test(l.cls) && s1 === 1, JSON.stringify({ l, s1 }));
    await clock(31000); await sleep(400); await pressBack(); await sleep(1500);
    { const c1 = p.locator('#sTal .two .dcard[data-act="nx:' + acts[1] + '"]'); if (await c1.count()) { await c1.click(); await sleep(500); } }   /* #678 after a mission: two big pictures, the path mission is one of them */
    const s2 = await p.evaluate(() => ({ st: window.__st.slice(), home: !document.getElementById('sHome').hidden, lock: !!document.querySelector('.hlock') }));
    ok('#388 path: after "I\'m back" the next mission starts (no home)', s2.st.length === 2 && s2.st[1] === acts[1] && !s2.home && !s2.lock, JSON.stringify(s2));
    await home(); await sleep(200);
  }
  // ---------- #834: a topic switch due at the end of a mission shows BEFORE the next mission; its cards continue the path ----------
  {
    const pre = await p.evaluate(() => { const T = window.TAL, O = window.OREN, H = window.HEALTH; document.querySelectorAll('.hlock').forEach(e => e.remove()); document.body.classList.remove('hlocked'); document.getElementById('ov').hidden = true;
      H.setCfg('off', { water: 1, toilet: 1, move: 1, eyes: 1, meal: 1 });   /* no break or meal in this block: only the topic switch */
      const seen = new Set(), a = T.dailyPool().filter(id => { const dm = H.domOf(id); if (!T.ACT[id].run || !dm || dm === 'math' || dm === 'arcade' || seen.has(dm)) return false; seen.add(dm); return true; }).slice(0, 3); window.__s834 = [];
      Object.keys(T.ACT).filter(id => T.ACT[id].run).forEach(id => { const r = T.ACT[id].run; T.ACT[id].run = bk => { window.__bk834 = bk; window.__s834.push(id); return r(bk); }; });
      T.S().daily = { d: O.today(), t: a, done: [0, 0, 0], claimed: 0, ch: 'plan', cr: [] };
      const r = H.day(); r.rest = {}; r.ov = {}; r.one = {}; r.dom = { math: 99999, arcade: 99999 }; r.dom[H.domOf(a[0])] = 15 * 60 + 60; r.ba = r.on; O.showMap(); return { a, dm: H.domOf(a[0]) }; });
    await p.evaluate(() => window.TAL_step(0)); await sleep(200);
    // the result window and the tap on "continue" in the same moment (no check ran in between)
    await p.evaluate(id => { window.TAL.finishAct(id, 0, 5, 0, window.__bk834); document.querySelector('#ov .bigbtn:not(.plain)').click(); }, pre.a[0]); await sleep(150);
    l = await lock(); let n = await p.evaluate(() => window.__s834.length);
    ok('#834 topic switch due at the end of a mission: the topic screen shows, no mission started under it', l && /htopic/.test(l.cls) && n === 1, JSON.stringify({ l, n }));
    await sleep(1800); l = await lock(); n = await p.evaluate(() => window.__s834.length);
    ok('#834 still no mission under the topic screen later', l && /htopic/.test(l.cls) && n === 1, JSON.stringify({ l, n }));
    await shot('topic-after-mission');
    // a card puts a mission of that domain first among the open steps and runs it as a path step
    await p.evaluate(() => { const names = [...document.querySelectorAll('.hlock .hcards .dcard b')]; window.__cardN = names.length; });
    await p.locator('.hlock .hcards .dcard').first().click(); await sleep(400);
    const c = await p.evaluate(pre => { const d = window.TAL.S().daily, i = d.done.findIndex(x => !x), id = window.__s834[window.__s834.length - 1]; return { n: window.__s834.length, id, i, first: d.t[i], inPath: d.t.includes(id), dm: window.HEALTH.domOf(id), lock: !!document.querySelector('.hlock'), len: d.t.length }; }, pre);
    ok('#834 a card runs a mission of another domain, put first among the open steps (a path step)', !c.lock && c.n === 2 && c.inPath && c.first === c.id && c.dm !== pre.dm, JSON.stringify(c));
    const nx = await p.evaluate(() => { window.TAL.finishAct(window.__s834[window.__s834.length - 1], 0, 5, 0, window.__bk834); const d = window.TAL.S().daily; return d.t[d.done.findIndex(x => !x)]; }); await sleep(150);   /* a finished mission can add a special step (rw:...), which is then the next one */
    await p.locator('#ov .bigbtn:not(.plain)').click(); await sleep(1500);
    { const c1 = p.locator('#sTal .two .dcard[data-act="nx:' + nx + '"]'); if (await c1.count()) { await c1.click(); await sleep(500); } }   /* #678 two big pictures after a mission */
    const c2 = await p.evaluate(() => ({ n: window.__s834.length, home: !document.getElementById('sHome').hidden, lock: !!document.querySelector('.hlock'), scr: ['sTal', 'sPlay'].filter(x => { const e = document.getElementById(x); return e && !e.hidden; }) }));
    ok('#834 continue after the card mission goes on along the path (the next open step starts, not home)', !c2.home && !c2.lock && (c2.n === 3 || (/:/.test(nx) && c2.scr.length)), JSON.stringify({ c2, nx }));
    await home(); await sleep(200);
  }
  // ---------- #834: with the daily path off (set.noDaily) the topic cards work as before: math starts its level, a mission goes to d.q (#634) ----------
  {
    const scr = () => p.evaluate(() => ({ home: !document.getElementById('sHome').hidden, lock: !!document.querySelector('.hlock'), scr: ['sWorld', 'sPlay', 'sTal'].filter(x => { const e = document.getElementById(x); return e && !e.hidden; }) }));
    const setup = (lo) => p.evaluate(lo => { const T = window.TAL, O = window.OREN, H = window.HEALTH; document.querySelectorAll('.hlock').forEach(e => e.remove()); document.body.classList.remove('hlocked'); document.getElementById('ov').hidden = true;
      T.S().set.noDaily = 1; window.__s834 = []; T.S().daily = { d: O.today(), t: [], done: [], claimed: 0, ch: 'plan', cr: [] };
      const r = H.day(); r.rest = {}; r.ov = {}; r.one = {}; r.dom = {}; H.DOMS.forEach(d => { r.dom[d.id] = d.id === lo ? 0 : 99999; }); O.showMap(); return H.DOMS.find(d => d.id === lo).n; }, lo);
    const mathN = await setup('math'); const lv = await p.evaluate(() => !!window.TAL.nextLevel());
    await p.evaluate(() => window.HEALTH.showTopic('read')); await sleep(300);
    await p.locator('.hlock .hcards .dcard', { hasText: mathN }).click(); await sleep(400);
    const m = await scr();
    ok('#834 daily path off: the math card on the topic screen starts the next math level, not home', lv && !m.home && !m.lock && m.scr.some(x => x === 'sWorld' || x === 'sPlay'), JSON.stringify({ lv, m }));
    await home(); await sleep(200);
    const dm = await p.evaluate(() => { const T = window.TAL, H = window.HEALTH; const id = T.dailyPool().find(id => { const d = H.domOf(id); return T.ACT[id].run && d && d !== 'math' && d !== 'arcade' && d !== 'read'; }); return H.domOf(id); });
    const dmN = await setup(dm);
    await p.evaluate(() => window.HEALTH.showTopic('read')); await sleep(300);
    await p.locator('.hlock .hcards .dcard', { hasText: dmN }).click(); await sleep(400);
    const c = await p.evaluate(dm => { const d = window.TAL.S().daily, id = window.__s834[0]; return { n: window.__s834.length, id, dm: id && window.HEALTH.domOf(id), want: dm, q: d.q || [], t: d.t }; }, dm);
    const s = await scr();
    ok('#834 daily path off: a mission card runs a mission of that domain and adds it to d.q (#634), the path stays empty', c.n === 1 && c.dm === dm && c.q.includes(c.id) && c.t.length === 0 && !s.home && !s.lock, JSON.stringify({ c, s }));
    await p.evaluate(() => { const T = window.TAL, H = window.HEALTH; T.S().set.noDaily = 0; const r = H.day(); r.rest = {}; r.dom = {}; });
    await home(); await sleep(200);
  }
  // ---------- #1725: 20 minutes in the arcade: no lock, the door stays open, at most one suggestion, a button back to the game ----------
  {
    await p.evaluate(() => { const H = window.HEALTH, T = window.TAL, O = window.OREN; document.querySelectorAll('.hlock').forEach(e => e.remove()); document.body.classList.remove('hlocked'); document.getElementById('ov').hidden = true;
      H.setCfg('off', { water: 1, toilet: 1, move: 1, eyes: 1, meal: 1 }); H.setCfg('thr', 15); const r = H.day(); r.sug = {}; r.ov = {}; r.rest = {}; r.dom = { arcade: 20 * 60 }; r.ba = r.on; O.showMap(); window.__cont = 0; });
    const fire = async () => { await p.evaluate(() => { window.HEALTH.onActivityEnd('arcade', 'arc-tower'); }); await sleep(2900); await p.evaluate(() => window.HEALTH.check()); await sleep(250); };
    await fire(); l = await lock();
    ok('#1725 20 min in the arcade: one suggestion with the "continue playing" button, no "tomorrow"', l && /htopic/.test(l.cls) && l.h2 === 'שִׂחַקְנוּ הַמּוֹן בָּאַרְקֵייד הַיּוֹם!' && l.cont === 'לְהַמְשִׁיךְ לְשַׂחֵק' && !/מָחָר|מחר|🌙/.test(l.h2 + l.sub), JSON.stringify(l));
    await p.locator('.hlock .hcont').click(); await sleep(500);
    ok('#1725 the arcade is not resting: the door is open, no moon, no lock after continuing', !(await lock()) && await p.evaluate(() => !document.querySelector('.hmoon,.hrest')));
    await fire(); ok('#1725 the second time the same day: no suggestion again', !(await lock()));
  }
  // ---------- layout ----------
  await p.evaluate(() => window.HEALTH.showTopic('math')); await sleep(300);
  const fit = await p.evaluate(() => { const c = document.querySelector('.hlock .card').getBoundingClientRect(); return { w: c.width, r: c.right, l: c.left, b: c.bottom, iw: innerWidth, ih: innerHeight, sw: document.documentElement.scrollWidth }; });
  ok('the screen fits the window', fit.l >= 0 && fit.r <= fit.iw && fit.b <= fit.ih && fit.sw <= fit.iw, JSON.stringify(fit));
  ok('no page errors', !errs.length, errs.join(' | '));
  // #3166 the world screen is a menu: a meal that just became due shows at once there (not only after 5 min)
  await setClock('2026-11-25T13:02:00'); await p.evaluate(() => { document.querySelectorAll('.hlock').forEach(e => e.remove()); window.HEALTH.setCfg('off', {}); window.HEALTH.setCfg('meals', { l: '13:00' }); window.HEALTH.onActivityEnd('read', 'x');/* a fresh activity end: not "at a level end" yet */ delete window.HEALTH.day().meals.l; const O = window.OREN, W = window.__oren4.WORLDS[0]; O.save.story[W.id + '-in'] = 1; O.showWorld(W); }); await setClock('2026-11-25T13:02:00'); await sleep(200); await p.evaluate(() => window.HEALTH.check()); await sleep(300); await sleep(200); await p.evaluate(() => window.HEALTH.check()); await sleep(300);
  { const l = await lock(); ok('#3166 a due meal shows at once on the world screen', l && /hmeal/.test(l.cls), JSON.stringify(l)); }
  // ---------- #6093: parent notifications are "on" only when the server accepted the device ----------
  {
    await p.evaluate(() => { document.querySelectorAll('.hlock').forEach(e => e.remove()); document.body.classList.remove('hlocked');
      window.HEALTH.setCfg('meals', { l: '' }); // Clear the previous test's lunch before the panel exit returns to the map.
      const subscription = { endpoint: 'https://fcm.googleapis.com/fcm/send/abcdef123456' };
      subscription.unsubscribe = async () => { window.__ppSubscription = null; };
      window.__ppSubscription = window.__ppFixture = subscription; window.__ppPrompts = 0; window.__ppCreates = 0;
      const reg = { pushManager: {
        getSubscription: async () => window.__ppSubscription,
        subscribe: async () => { window.__ppCreates++; return (window.__ppSubscription = subscription); }
      } };
      Object.defineProperty(navigator, 'serviceWorker', { value: { register: async () => reg, getRegistration: async () => reg, ready: Promise.resolve(reg) }, configurable: true });
      window.PushManager = window.PushManager || function () { }; window.Notification = { permission: 'granted', requestPermission: async () => { window.__ppPrompts++; return window.Notification.permission; } };
      const real = window.fetch; window.__pp = 'refused'; window.__ppSubs = 0;
      window.fetch = async (u, o) => { const J = (b, s) => new Response(JSON.stringify(b), { status: s });
        if (u === '/api/pp/key') return J({ key: 'QUJDREVGR0g' }, 200);
        if (/^\/api\/pp\/[a-f0-9]{32}\/unsub$/.test(u)) { if (window.__ppUnsubReply) await window.__ppUnsubReply; return J({ ok: true }, 200); }
        if (/^\/api\/pp\/[a-f0-9]{32}\/sub$/.test(u)) { window.__ppSubs++; if (window.__pp === 'down') throw new TypeError('Failed to fetch'); if (window.__pp === 'delayed') await window.__ppReply; return window.__pp === 'refused' ? J({ error: 'device' }, 401) : window.__pp === 'unavailable' ? J({ error: 'unavailable' }, 503) : J({ ok: true, n: 1 }, 200); }
        return real(u, o); };
      Object.defineProperty(window.OREN, 'family', { value: 'f1'.repeat(16), configurable: true }); localStorage.removeItem('oren4-pp'); window.TAL.parentPanel('day'); });
    const btn = p.locator('#sPar .hppbtn'); await btn.waitFor();
    const tap = async mode => { const n = await p.evaluate(m => { window.__pp = m; return window.__ppSubs; }, mode); await btn.click();
      await p.waitForFunction(n => { const b = document.querySelector('#sPar .hppbtn'); return window.__ppSubs > n && b && !b.disabled; }, n);
      return p.evaluate(() => { const b = document.querySelector('#sPar .hppbtn'), e = document.querySelector('#sPar .hpperr'); return { flag: localStorage.getItem('oren4-pp'), on: b.classList.contains('on'), txt: b.textContent, err: e && e.getClientRects().length ? e.textContent : '' }; }); };
    const FAIL = 'ההתראות לא הופעלו. אפשר לנסות שוב.';
    ok('#6093 no failure line before a try', await p.locator('#sPar .hpperr').count() === 0);
    let r = await tap('refused'); await btn.scrollIntoViewIfNeeded(); await shot('push-refused');
    ok('#6093 the server refused the device: the button stays off and the parent sees it failed', r.flag === null && !r.on && r.txt === '🔔 לקבל התראות' && r.err === FAIL, JSON.stringify(r));
    await p.getByRole('button', { name: 'יציאה מלוח ההורים' }).click();
    await p.evaluate(() => window.TAL.parentPanel('day'));
    await btn.waitFor();
    ok('#6101 reopening the parent panel clears the previous failure', await p.locator('#sPar .hpperr').count() === 0);
    r = await tap('down');
    ok('#6093 no reply from the server: the same', r.flag === null && !r.on && r.err === FAIL, JSON.stringify(r));
    const before = await p.evaluate(() => {
      window.__pp = 'delayed';
      window.__ppReply = new Promise(resolve => { window.__ppRelease = resolve; });
      return window.__ppSubs;
    });
    const opacity = await btn.evaluate(b => Number(getComputedStyle(b).opacity));
    await btn.click();
    ok('#6213 a retry clears the previous failure immediately', await p.locator('#sPar .hpperr').count() === 0);
    await p.waitForFunction(n => window.__ppSubs > n, before);
    await p.evaluate(() => window.TAL.parPull());
    const disabled = await btn.isDisabled();
    ok('#6213 a delayed enable shows a dimmed working button after redraw',
      disabled && await btn.textContent() === '⏳ מפעילים…' &&
      await btn.evaluate(b => Number(getComputedStyle(b).opacity)) < opacity);
    await btn.evaluate(b => b.click());
    const sent = await p.evaluate(() => window.__ppSubs);
    ok('#6101 a refresh keeps the pending button disabled and a second tap sends no request', disabled && sent === before + 1);
    await p.getByRole('button', { name: 'יציאה מלוח ההורים' }).click();
    await p.evaluate(() => window.TAL.parentPanel('day'));
    await btn.waitFor();
    const reopenedDisabled = await btn.isDisabled();
    await p.evaluate(() => { window.__pp = 'refused'; window.__ppRelease(); });
    await p.waitForFunction(() => document.querySelector('#sPar .hppbtn:not(:disabled)'));
    ok('#6101 a refusal that arrives after reopening shows the failure',
      reopenedDisabled && await p.locator('#sPar .hpperr').isVisible() && await p.locator('#sPar .hpperr').textContent() === FAIL);
    await p.evaluate(() => { window.Notification.permission = 'denied'; });
    await btn.click();
    await p.waitForFunction(() => document.querySelector('#sPar .hppbtn:not(:disabled)'));
    ok('#6137 a blocked browser shows browser-settings instructions and leaves the switch off',
      await p.locator('#sPar .hpperr').textContent() === 'ההתראות חסומות בדפדפן. צריך לאשר אותן בהגדרות הדפדפן לאתר הזה, ואז לנסות שוב.' &&
      await p.evaluate(() => !localStorage.getItem('oren4-pp') && !document.querySelector('#sPar .hppbtn.on')));
    await p.evaluate(() => { window.Notification.permission = 'granted'; });
    await tap('accepted');
    await p.waitForFunction(() => document.querySelector('#sPar .hppbtn.on:not(:disabled)'));
    ok('#6093 the server accepted: the button is on, the failure line is gone',
      await p.evaluate(() => localStorage.getItem('oren4-pp') === '1' && !document.querySelector('#sPar .hpperr')));

    const state = () => p.evaluate(() => ({
      mark: localStorage.getItem('oren4-pp'),
      on: document.querySelector('#sPar .hppbtn').classList.contains('on'),
      error: !!document.querySelector('#sPar .hpperr'),
      subs: window.__ppSubs, prompts: window.__ppPrompts, creates: window.__ppCreates
    }));
    for (const [label, permission, hasSubscription, mode, shouldSend, staysOn] of [
      ['permission was reset', 'default', true, 'accepted', false, false],
      ['subscription is missing', 'granted', false, 'accepted', false, false],
      ['server returned 401', 'granted', true, 'refused', true, false],
      ['server accepted', 'granted', true, 'accepted', true, true],
      ['network failed', 'granted', true, 'down', true, true],
      ['server returned 503', 'granted', true, 'unavailable', true, true],
    ]) {
      const previous = await state();
      await p.getByRole('button', { name: 'יציאה מלוח ההורים' }).click();
      await p.evaluate(({ permission, hasSubscription, mode }) => {
        window.Notification.permission = permission;
        window.__ppSubscription = hasSubscription ? window.__ppFixture : null;
        window.__pp = mode;
        localStorage.setItem('oren4-pp', '1');
        window.TAL.parentPanel('day');
      }, { permission, hasSubscription, mode });
      if (shouldSend) {
        await p.waitForFunction(n => window.__ppSubs > n, previous.subs);
      }
      if (!staysOn) {
        await p.waitForFunction(() => document.querySelector('#sPar .hppbtn:not(.on)'));
      }
      const current = await state();
      ok('#6137 opening with an on mark when ' + label,
        current.on === staysOn && current.mark === (staysOn ? '1' : null) && !current.error &&
        current.subs === previous.subs + Number(shouldSend) && current.prompts === previous.prompts &&
        current.creates === previous.creates, JSON.stringify(current));
      if (mode === 'accepted' && staysOn) {
        await p.evaluate(async () => { await window.TAL.parPull(); window.TAL.parentPanel('day'); });
        const redrawn = await state();
        ok('#6137 redraws keep the validated on state without another sub request',
          redrawn.subs === current.subs && redrawn.on && redrawn.mark === '1' && !redrawn.error);
      }
    }

    const last = await state();
    await p.getByRole('button', { name: 'יציאה מלוח ההורים' }).click();
    await p.evaluate(() => {
      window.__pp = 'delayed';
      window.__ppReply = new Promise(resolve => { window.__ppRelease = resolve; });
      window.TAL.parentPanel('day');
    });
    await p.waitForFunction(n => window.__ppSubs === n + 1, last.subs);
    await btn.click();
    await p.waitForFunction(() => document.querySelector('#sPar .hppbtn:not(.on):not(:disabled)'));
    await tap('accepted');
    await p.evaluate(async () => {
      window.__pp = 'refused';
      window.__ppRelease();
      await new Promise(resolve => setTimeout(resolve, 0));
    });
    const afterTap = await state();
    ok('#6137 a late validation refusal cannot undo a later successful tap',
      afterTap.on && afterTap.mark === '1' && !afterTap.error && afterTap.subs === last.subs + 2);

    // #6213: freeze the browser clock so the pending state and deadline are deterministic.
    const clockStart = Date.now();
    await p.clock.install({ time: clockStart });
    await p.clock.pauseAt(clockStart + 60000);
    const err = p.locator('#sPar .hpperr');
    const flush = () => p.evaluate(() => new Promise(resolve => {
      const channel = new MessageChannel();
      channel.port1.onmessage = () => { channel.port1.close(); channel.port2.close(); resolve(); };
      channel.port2.postMessage(null);
    }));
    for (const [on, reply, working, failure] of [
      [true, '__ppUnsubReply', '⏳ מבטלים…', 'ההתראות לא בוטלו. אפשר לנסות שוב.'],
      [false, '__ppReply', '⏳ מפעילים…', FAIL],
    ]) {
      await p.evaluate(reply => {
        window.__pp = 'delayed';
        window[reply] = new Promise(resolve => { window.__ppRelease = resolve; });
      }, reply);
      await btn.evaluate(b => b.click());
      await flush();
      await p.clock.fastForward(14999);
      ok('#6213 pending at 14,999 ms, initially on=' + on,
        await btn.isDisabled() && await btn.textContent() === working &&
        await btn.evaluate(b => Number(getComputedStyle(b).opacity)) < opacity);
      await p.clock.fastForward(1);
      const timedOut = await state();
      ok('#6213 usable at 15,000 ms, initially on=' + on,
        await btn.isEnabled() && timedOut.on === on && timedOut.error && await err.textContent() === failure);
      await p.evaluate(() => window.__ppRelease());
      await flush();
      const afterReply = await state();
      ok('#6213 late success leaves the failure consistent with the button, initially on=' + on,
        await btn.isEnabled() && afterReply.on === on && afterReply.mark === timedOut.mark &&
        afterReply.error && await err.textContent() === failure);

      // Complete a fresh turn-off so the next iteration starts with notifications off.
      if (on && afterReply.on && await btn.isEnabled()) {
        await btn.evaluate(b => b.click());
        await flush();
      }
    }

    await p.evaluate(() => {
      window.__pp = 'accepted';
      window.Notification.permission = 'default';
      window.Notification.requestPermission = () => new Promise(resolve => { window.__ppGrant = resolve; });
    });
    await btn.evaluate(b => b.click());
    await flush();
    await p.clock.fastForward(30000);
    ok('#6213 a slow permission prompt stays pending past the deadline',
      await btn.isDisabled() && await btn.textContent() === '⏳ מפעילים…' && await err.count() === 0);
    await p.evaluate(() => window.__ppGrant?.('granted'));
    await flush();
    const granted = await state();
    ok('#6213 granting permission after the wait still enables notifications',
      await btn.isEnabled() && granted.on && granted.mark === '1' && !granted.error);
  }
  await b.close(); L.finish('health-' + L.variant, res);
})().catch(e => { console.error(e); L.finish('health', res.concat(['FAIL crashed: ' + e.message])); });
