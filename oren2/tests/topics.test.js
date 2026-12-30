// #3179 (quest A2): in a subject the kid sees at most 3 suitable topics (big pictures), picked by the adaptive state (least played first, then fewest stars),
// only topics that exist and can be reached (in the daily pool, or a peer hub that is on). Synthetic fixtures only (#786).
const L = require('./lib'); const { chromium } = require('playwright'); const sleep = L.sleep;
(async () => {
  const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
  const b = await chromium.launch(); const errs = [];
  const ctx = await b.newContext(L.VIEWPORT);
  await ctx.addInitScript(() => { try { localStorage.clear(); } catch (e) {} window.__fast = true; window.__noFamily = true; window.__moments = false; });
  const p = await ctx.newPage(); p.on('pageerror', e => errs.push(e.message)); await p.goto(L.URL); await L.noCoach(p);
  await p.evaluate(() => { const O = window.OREN, T = window.TAL; O.save.story.intro = 1; T.S().prof = { an: 'cat', col: '#3a8fc4', love: 'art' }; T.S().set.noTrio = 1; O.persist(); });
  // the groups that show topics, and for each the buildings it could offer (reachable = in the daily pool or a peer hub)
  const info = await p.evaluate(() => { const T = window.TAL; const pool = T.dailyPool();
    return T.GROUPS.map(g => ({ id: g.id, ids: g.ids, reach: g.ids.filter(bid => { const bd = T.BUILD.find(x => x.id === bid); return bd && T.bState(bd) === 'on' && (pool.some(id => T.ACT[id].b.id === bid) || (bd.acts.length > 0 && bd.acts.every(a => a.peer))); }) })); });
  const multi = info.filter(g => g.reach.length > 3);
  ok('fixture: at least one subject has more than 3 reachable topics', multi.length >= 1, JSON.stringify(info.map(g => [g.id, g.reach.length])));
  const topics = g => p.evaluate(gid => window.TAL.topicsFor(window.TAL.GROUPS.find(x => x.id === gid)).map(b => b.id), g);
  // fixture A: nothing played -> 2 or 3 topics per subject (one when the subject has one), all reachable
  for (const g of info.filter(x => x.reach.length)) { const t = await topics(g.id);
    ok(`fresh state, ${g.id}: ${Math.min(3, g.reach.length)} topic(s), all reachable`, t.length === Math.min(3, g.reach.length) && t.every(x => g.reach.includes(x)), t.join()); }
  // fixture B: the played ones are left for later, unplayed ones come first
  for (const g of multi) { const played = g.reach.slice(0, g.reach.length - 2);
    await p.evaluate(([ids]) => { const T = window.TAL; T.S().tl = {}; Object.keys(T.ACT).forEach(id => { if (ids.includes(T.ACT[id].b.id)) T.S().tl[id] = { s: 3, n: 5, b: 0 }; }); }, [played]);
    const t = await topics(g.id);
    ok(`played topics come last, ${g.id}`, t.length === 3 && t.filter(x => played.includes(x)).length === Math.max(0, 3 - 2), t.join() + ' played=' + played.join()); }
  // fixture C: a topic that is switched off is never offered
  for (const g of multi) { await p.evaluate(([id]) => { const T = window.TAL; T.S().tl = {}; T.S().set.hide[id] = 1; }, [g.reach[0]]);
    const t = await topics(g.id); ok(`switched-off topic never offered, ${g.id}`, !t.includes(g.reach[0]) && t.length === 3, t.join());
    await p.evaluate(([id]) => { delete window.TAL.S().set.hide[id]; }, [g.reach[0]]); }
  // #3180 (A3): rank by real attempts. Back, "not now" and help never lower a topic; wrong answers do; no attempts = default order, not weak
  const setTl = (gid, ids, wrongOn, wrongN, noA) => p.evaluate(([gid, ids, x, wn, noA]) => { const T = window.TAL, gr = T.GROUPS.find(z => z.id === gid); T.S().tl = {};
    ids.forEach(bid => { const a = T.BUILD.find(b => b.id === bid).acts[0]; T.S().tl[a.id] = { s: 0, n: 1, b: 0, a: noA ? 0 : 4, w: bid === x ? wn : 0 }; }); return T.topicsFor(gr).map(b => b.id); }, [gid, ids, wrongOn, wrongN, noA]);
  for (const g of multi) { const last = g.reach[g.reach.length - 1];
    const ref = await setTl(g.id, g.reach, last, 0, false), none = await setTl(g.id, g.reach, last, 0, true), wrong = await setTl(g.id, g.reach, last, 3, false);
    ok(`fixture: the last topic is not first by default, ${g.id}`, ref[0] !== last, ref.join());
    ok(`only right answers (or none) keep the default order, ${g.id}`, JSON.stringify(ref) === JSON.stringify(none), ref.join() + ' / ' + none.join());
    ok(`wrong attempts lower a topic: the last one moves to first, ${g.id}`, wrong[0] === last, wrong.join()); }
  const W = await p.evaluate(() => { const f = window.TAL.topicWeight; return [f([]), f([{ n: 1, s: 3 }]), f([{ n: 1, a: 4, w: 0 }]), f([{ n: 1, a: 4, w: 2 }])]; });
  ok('topicWeight: no attempts = accuracy 1 (not weak); wrong answers lower it', W[0][1] === 1 && W[1][1] === 1 && W[2][1] === 1 && W[3][1] === 0.5, JSON.stringify(W));
  // the one shared place (OREN.evAns, called by every activity): a first try counts, a retry (tr>0) and a call without a mission do not
  const sh = await p.evaluate(() => { const O = window.OREN, T = window.TAL; T.S().tl = {}; O.evAns(false, { m: 'x-act', tr: 0 }); O.evAns(true, { m: 'x-act' }); O.evAns(true, { m: 'x-act', tr: 1 }); O.evAns(false, {}); const r = T.S().tl['x-act']; delete T.S().tl['x-act']; return [r.a, r.w, Object.keys(T.S().tl).length]; });
  ok('evAns: a right answer counts on a first try only: 2 answers, 1 wrong; a right retry and a mission-less call count nothing', sh[0] === 2 && sh[1] === 1 && sh[2] === 0, JSON.stringify(sh));
  // review fix: every wrong answer counts, also with tr>0 (round games pass their error count as tr); the help ladder's answer step (hp:1) never counts
  const sh2 = await p.evaluate(() => { const O = window.OREN, T = window.TAL; T.S().tl = {}; O.evAns(false, { m: 'x-act', tr: 2 }); O.evAns(false, { m: 'x-act', tr: 0, hp: 1 }); const r = T.S().tl['x-act'] || {}; delete T.S().tl['x-act']; return [r.a | 0, r.w | 0]; });
  ok('evAns: a wrong answer with tr>0 counts (1 answer, 1 wrong); a help answer (hp:1) counts nothing', sh2[0] === 1 && sh2[1] === 1, JSON.stringify(sh2));
  // a real round game (the planets order game, explore2 orderGame): one wrong tap, then the right order -> the round is a wrong attempt
  const ord = await p.evaluate(async () => { const T = window.TAL, sl = ms => new Promise(r => setTimeout(r, ms)), id = 'sky-order'; T.S().tl = {};
    const vis = x => x && x.offsetParent && !x.disabled, its = () => [...document.querySelectorAll('#sTal .e2items .e2it')].filter(vis);
    const names = window.EXPLORE2.DATA.PLANETS.map(x => x.n);
    document.querySelector('#ov').hidden = true; T.ACT[id].run(() => {}); await sl(150);
    for (let k = 0; k < 10 && !its().length; k++) { const b = [...document.querySelectorAll('#sTal .bigbtn')].find(vis); if (!b) break; b.click(); await sl(80); }
    if (!its().length) return { fail: 'no order screen' };
    const lbl = b => b.querySelector('b').textContent, pos = b => names.indexOf(lbl(b));
    const want = Math.min(...its().map(pos)), wrong = its().find(b => pos(b) !== want); wrong.click(); await sl(50);
    const wrongStill = !wrong.disabled;
    for (let k = 0; k < 10 && its().length; k++) { const b = its().reduce((m, x) => pos(x) < pos(m) ? x : m); b.click(); await sl(40); }
    const r = T.S().tl[id] || {}; return { a: r.a | 0, w: r.w | 0, wrongStill }; });
  ok('a round game with one wrong tap counts a wrong attempt (planets order: w >= 1)', !ord.fail && ord.wrongStill && ord.a >= 1 && ord.w >= 1, JSON.stringify(ord));
  // a real story game with the help ladder (pizza): pressing help up to its answer step writes no attempt; a real wrong check (fresh pizza) does
  const pzh = await p.evaluate(async () => { const T = window.TAL, sl = ms => new Promise(r => setTimeout(r, ms)), id = 'pizza-share'; T.S().tl = {};
    const vis = x => x && x.offsetParent && !x.disabled, rec = () => { const r = T.S().tl[id] || {}; return [r.a | 0, r.w | 0]; };
    const open = async () => { document.querySelector('#ov').hidden = true; window.LEARN.setLevel('a:' + id, 2); T.ACT[id].run(() => {}); await sl(250); return !!document.querySelector('#sTal .pizza'); };
    if (!await open()) return { fail: 'no pizza' };
    let h = 0, shown = ''; for (let k = 0; k < 3; k++) { const hb = [...document.querySelectorAll('.helpbtn')].find(vis); if (!hb) break; hb.click(); h++; await sl(200); }
    shown = (document.querySelector('.hq-a') || {}).textContent || (window.FRIEND && window.FRIEND.hinted) || '';
    const afterHelp = rec();
    if (!await open()) return { fail: 'no pizza 2' };
    const s = document.querySelector('#sTal .pizza'), e = window.__pizza.each; let cur = +s.querySelector('.pznum').textContent; const goal = e > 1 ? e - 1 : e + 1;
    while (cur < goal) { s.querySelector('.pzplus').click(); cur++; } while (cur > goal) { s.querySelector('.pzminus').click(); cur--; }
    s.querySelector('.pzcheck').click(); await sl(100); const afterWrong = rec();
    return { h, shown: !!shown, afterHelp, afterWrong }; });
  ok('pizza: help pressed to its answer step writes no attempt; a real wrong check writes one wrong attempt', !pzh.fail && pzh.h === 3 && pzh.shown && pzh.afterHelp[0] === 0 && pzh.afterHelp[1] === 0 && pzh.afterWrong[0] === 1 && pzh.afterWrong[1] === 1, JSON.stringify(pzh));
  // a real quiz: help, "not now" and Back write nothing and the topic order does not change; a real first tap does count
  const real = await p.evaluate(async () => { const T = window.TAL, sl = ms => new Promise(r => setTimeout(r, ms)); const id = 'sci-animals', gr = T.GROUPS.find(g => g.ids.includes(T.ACT[id].b.id)); T.S().tl = {};
    const vis = x => x && x.offsetParent && !x.disabled, qb = () => [...document.querySelectorAll('#sTal .chs .chb')].filter(x => vis(x) && !x.closest('.helpq'));
    const rec = () => { const r = T.S().tl[id] || {}; return [r.a | 0, r.w | 0]; }, order = () => T.topicsFor(gr).map(b => b.id).join();
    const open = async () => { document.querySelector('#ov').hidden = true; T.ACT[id].run(() => {}); await sl(150); for (let k = 0; k < 10 && qb().length < 2; k++) { const b = [...document.querySelectorAll('#sTal .bigbtn')].find(vis) || (qb().length === 1 ? qb()[0] : null); if (!b) break; b.click(); await sl(80); } return qb().length >= 2; };
    if (!await open()) return { fail: 'no question screen' };
    const r0 = rec(), o0 = order(); await sl(600);
    let h = 0, shown = 0; for (let k = 0; k < 3; k++) { const hb = [...document.querySelectorAll('.helpbtn')].find(vis); if (!hb) break; hb.click(); h++; await sl(150); }
    shown = document.querySelectorAll('.helpbox:not([hidden]),.hintbox:not([hidden]),#sTal .chb.show').length + (window.FRIEND && window.FRIEND.hinted ? 1 : 0);
    const afterHelp = [rec(), order()];
    const sk = [...document.querySelectorAll('.skipbtn')].find(vis); if (sk) { sk.click(); await sl(200); }
    const afterSkip = [rec(), order()];
    const bk = document.querySelector('#btnBack'); if (bk) { bk.click(); await sl(200); }
    const afterBack = [rec(), order()];
    await open(); await sl(600); qb()[0].click(); await sl(100); const afterTap = rec();
    return { r0, o0, h, shown, hasSkip: !!sk, hasBack: !!bk, afterHelp, afterSkip, afterBack, afterTap }; });
  const same = a => a && JSON.stringify(a[0]) === JSON.stringify(real.r0) && a[1] === real.o0;
  ok('quiz fixture: help pressed at least once and something shown', real.h >= 1 && real.shown >= 1, JSON.stringify(real));
  ok('help writes no attempt, wrong answer or rank change', same(real.afterHelp), JSON.stringify(real.afterHelp));
  ok('"not now" (skip) was really pressed and writes nothing', real.hasSkip && same(real.afterSkip), JSON.stringify(real.afterSkip));
  ok('Back was really pressed and writes nothing', real.hasBack && same(real.afterBack), JSON.stringify(real.afterBack));
  ok('a real first tap is counted as an attempt', real.afterTap && real.afterTap[0] === 1, JSON.stringify(real.afterTap));
  // every page of "עוֹד" together covers every reachable topic (nothing becomes unreachable), each page has at most 3
  for (const g of multi) { const pg = await p.evaluate(gid => { const T = window.TAL, gr = T.GROUPS.find(x => x.id === gid); T.S().tl = {}; const out = []; for (let i = 0; i < 4; i++) { const t = T.topicsFor(gr, i); out.push(t.map(b => b.id)); } return out; }, g.id);
    ok(`the "more" pages cover all topics of ${g.id}, at most 3 each`, pg.every(x => x.length <= 3) && g.reach.every(id => pg.some(x => x.includes(id))), JSON.stringify(pg)); }
  // on screen: a subject with many topics shows 3 big pictures
  if (multi.length) { const g = multi[0]; await p.evaluate(gid => { window.TAL.S().tl = {}; window.TAL.otherDay(window.TAL.GROUPS.find(x => x.id === gid)); }, g.id); await sleep(300);
    const n = await p.locator('#sTal .dall .dcard').count(); ok('the subject screen shows 3 big pictures and one "more" tile, not a long list', n === 4 && await p.locator('#sTal [data-act^="o:more:"]').count() === 1, String(n)); }
  // #6571 a flag of two country letters shows as the bare letters (GB) on Windows: English has another icon, and no such flag is in the game sources
  const eng = await p.evaluate(() => { document.querySelector('#ov').hidden = true;
    window.TOPIC.grid(); const t = document.querySelector('#ov .tpt[data-id="eng"] .tpe'), grid = t && t.textContent;
    const F = window.FRIEND, at = F.families().findIndex(x => x.k === 'eng'); document.querySelector('#ov').hidden = true;
    const e = F.openChase(), i = e && e.querySelectorAll('.frmap i')[at], map = i && i.textContent; if (e) e.remove(); return { grid, map }; });
  ok('#6571 the English icon is 🅰️ in the topic grid and in the friend\'s story map', eng.grid === '🅰️' && eng.map === '🅰️', JSON.stringify(eng));
  { const fs = require('fs'), path = require('path'), one = '(?:[\\u{1F1E6}-\\u{1F1FF}]|\\\\u\\{1f1(?:e[6-9a-f]|f[0-9a-f])\\}|\\\\ud83c\\\\udd(?:e[6-9a-f]|f[0-9a-f])|&#x1f1(?:e[6-9a-f]|f[0-9a-f]);)', FLAG = new RegExp(one + one, 'iu');
    const files = fs.readdirSync(L.ROOT).filter(f => /\.(js|css|html|json)$/.test(f)).map(f => path.join(L.ROOT, f)).concat(path.join(L.ROOT, 'cf/public/index.html'));
    const flags = files.filter(f => FLAG.test(fs.readFileSync(f, 'utf8'))).map(f => path.relative(L.ROOT, f));
    ok('#6571 the flag check knows a flag, written out or as codes', ['\u{1F1EC}\u{1F1E7}', '\\u{1F1EC}\\u{1F1E7}', '\\uD83C\\uDDEC\\uD83C\\uDDE7'].every(x => FLAG.test(x)) && !FLAG.test('🚩'));
    ok('#6571 no flag made of two country letters in the game sources', files.length > 50 && !flags.length, flags.join()); }
  ok('no page errors', errs.length === 0, errs.join(';'));
  res.forEach(r => console.log(r)); const f = res.filter(r => r.startsWith('FAIL')).length; console.log(`RESULT topics ${res.length - f} ${f}`); await b.close(); process.exit(f ? 1 : 0);
})();
