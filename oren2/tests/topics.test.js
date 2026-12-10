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
  for (const g of multi) { const [x, y] = g.reach; const mk = (rx, ry) => p.evaluate(([gid, x, y, rx, ry]) => { const T = window.TAL, gr = T.GROUPS.find(z => z.id === gid); T.S().tl = {};
      const put = (bid, r) => { const a = T.BUILD.find(b => b.id === bid).acts[0]; if (r) T.S().tl[a.id] = Object.assign({ s: 0, n: 1, b: 0 }, r); };
      put(x, rx); put(y, ry); return T.topicsFor(gr).map(b => b.id); }, [g.id, x, y, rx, ry]);
    const base = await mk(null, null);
    ok(`no attempts anywhere = default order, ${g.id}`, JSON.stringify(base) === JSON.stringify((await p.evaluate(gid => { window.TAL.S().tl = {}; return window.TAL.topicsFor(window.TAL.GROUPS.find(z => z.id === gid)).map(b => b.id); }, g.id))));
    // same plays, only right answers vs one wrong answer: the topic with a wrong answer comes first (weaker), never the other way
    const all = rx => p.evaluate(([gid, ids, x, rx]) => { const T = window.TAL, gr = T.GROUPS.find(z => z.id === gid); T.S().tl = {};
      ids.forEach(bid => { const a = T.BUILD.find(b => b.id === bid).acts[0]; T.S().tl[a.id] = { s: 0, n: 1, b: 0, a: rx < 0 ? 0 : 4, w: bid === x && rx > 0 ? rx : 0 }; }); return T.topicsFor(gr).map(b => b.id); }, [g.id, g.reach, x, rx]);
    const right = await all(0), wrong = await all(2);
    ok(`wrong attempts lower a topic (it comes first), ${g.id}`, wrong[0] === x, wrong.join() + ' / ' + right.join());
    ok(`only right answers leave the order as with no attempts (same plays), ${g.id}`, JSON.stringify(right) === JSON.stringify(await all(-1)), right.join() + ' / ' + (await all(-1)).join());
  }
  // the weight function itself: help / skip / back write nothing, so a record without a/w weighs the same as none
  const W = await p.evaluate(() => { const f = window.TAL.topicWeight; return [f([]), f([{ n: 1, s: 3 }]), f([{ n: 1, a: 4, w: 0 }]), f([{ n: 1, a: 4, w: 2 }])]; });
  ok('topicWeight: no attempts = accuracy 1 (not weak); wrong answers lower it', W[0][1] === 1 && W[1][1] === 1 && W[2][1] === 1 && W[3][1] === 0.5, JSON.stringify(W));
  // a real quiz: a wrong first tap and a right first tap are counted (a, w); then the help button's reveal on the next question counts nothing
  const att = await p.evaluate(async () => { const T = window.TAL, sl = ms => new Promise(r => setTimeout(r, ms)); const id = 'sci-animals'; T.S().tl = {};
    document.querySelector('#ov').hidden = true; T.ACT[id].run(() => {});
    const vis = x => x.offsetParent && !x.disabled && !x.closest('.helpq'), qb = () => [...document.querySelectorAll('#sTal .chs .chb')].filter(vis);
    for (let k = 0; k < 10 && qb().length < 2; k++) { const b = [...document.querySelectorAll('#sTal .bigbtn')].find(vis) || (qb().length === 1 ? qb()[0] : null); if (!b) break; b.click(); await sl(80); }
    const rec = () => { const r = T.S().tl[id] || {}; return [r.a | 0, r.w | 0]; };
    if (qb().length < 2) return { fail: 'no question screen' };
    const first = qb()[0]; first.click(); await sl(50); const afterTap = rec();
    for (let k = 0; k < 6 && !document.querySelector('#sTal .chb.ok'); k++) { const o = qb(); if (o.length) o[0].click(); await sl(40); }
    await sl(1500); const afterQ = rec();
    // next question: help button 3 times (clue, narrow, answer), no tap on an option
    let h = 0; for (let k = 0; k < 4; k++) { const hb = [...document.querySelectorAll('.helpbtn')].find(vis); if (hb) { hb.click(); h++; await sl(120); } }
    const afterHelp = rec(); return { afterTap, afterQ, afterHelp, h }; });
  ok('a real first tap is counted as an attempt', att.afterTap && att.afterTap[0] === 1, JSON.stringify(att));
  ok('help presses add no attempt and no wrong answer', att.afterQ && att.afterHelp && att.afterHelp[0] === att.afterQ[0] && att.afterHelp[1] === att.afterQ[1], JSON.stringify(att));
  // every page of "עוֹד" together covers every reachable topic (nothing becomes unreachable), each page has at most 3
  for (const g of multi) { const pg = await p.evaluate(gid => { const T = window.TAL, gr = T.GROUPS.find(x => x.id === gid); T.S().tl = {}; const out = []; for (let i = 0; i < 4; i++) { const t = T.topicsFor(gr, i); out.push(t.map(b => b.id)); } return out; }, g.id);
    ok(`the "more" pages cover all topics of ${g.id}, at most 3 each`, pg.every(x => x.length <= 3) && g.reach.every(id => pg.some(x => x.includes(id))), JSON.stringify(pg)); }
  // on screen: a subject with many topics shows 3 big pictures
  if (multi.length) { const g = multi[0]; await p.evaluate(gid => { window.TAL.S().tl = {}; window.TAL.otherDay(window.TAL.GROUPS.find(x => x.id === gid)); }, g.id); await sleep(300);
    const n = await p.locator('#sTal .dall .dcard').count(); ok('the subject screen shows 3 big pictures and one "more" tile, not a long list', n === 4 && await p.locator('#sTal [data-act^="o:more:"]').count() === 1, String(n)); }
  ok('no page errors', errs.length === 0, errs.join(';'));
  res.forEach(r => console.log(r)); const f = res.filter(r => r.startsWith('FAIL')).length; console.log(`RESULT topics ${res.length - f} ${f}`); await b.close(); process.exit(f ? 1 : 0);
})();
