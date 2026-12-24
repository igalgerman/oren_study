// No-repeat picking (LEARN.pickItem / LEARN.seen) in think (ana, rel, sen), gaps (nikud ladder, first sound), english2 (letter keywords) and explore2 (question banks):
// an item is not shown again until every item of its bank was seen (#66).
// Usage: node tests/norepeat.test.js [desktop|phone]
const L = require('./lib');
const { chromium } = require('playwright');
(async () => {
  const out = []; const ok = (c, m, info) => out.push((c ? 'PASS ' : 'FAIL ') + m + (c || info == null ? '' : ' — ' + info));
  const b = await chromium.launch(); const ctx = await b.newContext(L.VIEWPORT);
  await ctx.addInitScript(() => { window.__fast = true; window.__noFamily = true; /* #4438 no clear here: a new context starts empty, and a clear that ran again on a reload (sessionStorage flag lost under load) wiped the merged save */ });
  const page = await ctx.newPage(); const errs = []; page.on('pageerror', e => errs.push(e.message));
  await page.goto(L.URL); await L.noCoach(page);
  const fresh = () => page.evaluate(() => { const s = window.LEARN.state(); s.sn = {}; s.wr = {}; s.bu = {}; });

  /* think: SEN at level 1, ANA words at level 4 (text pairs), REL (opp at level 2 draws OPP/PICCAT: use level 4 → part/syn/wordOdd/belongs; check the bank ones through B.SYN/B.PART) */
  await fresh();
  const sen = await page.evaluate(() => { const T = window.THINK, B = window.THINK_BANK; const n = B.SEN.filter(x => x[0] === 1).length; const keys = []; for (let i = 0; i < n; i++) keys.push(T.GEN.sen(1).key); return { n, keys }; });
  ok(sen.n > 3 && new Set(sen.keys).size === sen.n, 'think sentences: no sentence twice until all ' + sen.n + ' (level 1) were seen', sen.keys.length + ' draws, ' + new Set(sen.keys).size + ' different');
  await fresh();
  const ana = await page.evaluate(() => { const T = window.THINK, B = window.THINK_BANK; const n = B.ANA.filter(x => x[0] === 4).length; const keys = []; for (let i = 0; i < n; i++) keys.push(T.GEN.ana(4).key); return { n, keys }; });
  ok(ana.n > 3 && new Set(ana.keys).size === ana.n, 'think analogies: no analogy twice until all ' + ana.n + ' (level 4) were seen', ana.keys.length + ' draws, ' + new Set(ana.keys).size + ' different');
  await fresh();
  const rel = await page.evaluate(() => { const T = window.THINK, B = window.THINK_BANK; const n = B.OPP.length; const keys = []; const R = T.GEN.rel; /* draw until n opposites were shown; each opposite question has the key 'op…' */
    for (let i = 0; i < 400 && keys.length < n; i++) { const q = R(2); if (/^op/.test(q.key || '')) keys.push(q.key); } return { n, keys }; });
  ok(rel.keys.length === rel.n && new Set(rel.keys).size === rel.n, 'think opposites: none twice until all ' + rel.n + ' were seen', rel.keys.length + ' draws, ' + new Set(rel.keys).size + ' different');

  /* gaps */
  await fresh();
  const gp = await page.evaluate(() => { const G = window.GAPS; const ws = []; for (let i = 0; i < 12; i++) ws.push(G.sndQ(1).chk.w); const nk = []; for (let i = 0; i < 12; i++) nk.push(G.nikQ(0, i % 8, 8).chk.w); return { ws, nk }; });
  ok(new Set(gp.ws).size === gp.ws.length, 'gaps first sound: 12 words in a row, none twice', gp.ws.join());
  ok(new Set(gp.nk).size === gp.nk.length, 'gaps nikud ladder: 12 words in a row, none twice', gp.nk.join());

  /* english2: the keyword of a letter (box 1+) */
  await fresh();
  const en = await page.evaluate(() => { const E = window.ENGLISH2; const only = { en2: { i: { 's:B': [1, 0] }, u: {}, g: {} } }; const w0 = []; for (let i = 0; i < 4; i++) w0.push(E.gen(only, { k: 's:B' }).w);
    /* #58: only taught keywords; teach them all (ball on the letter card, bus by reading, bed and banana as words) */
    const save = { en2: { i: { 's:B': [1, 0], 'r:bus': [0, 0], 'v:bed': [0, 0], 'v:banana': [0, 0] }, u: {}, g: {} } }; const n = E.LET.B.kw.length; const ws = []; for (let i = 0; i < n; i++) ws.push(E.gen(save, { k: 's:B' }).w); return { n, ws, w0 }; });
  ok(en.w0.every(w => w === 'ball'), 'english2 letter sound: only the taught keyword (ball) before the others are taught', en.w0.join());
  ok(en.n > 2 && new Set(en.ws).size === en.n, 'english2 letter sound: each keyword of B once before any repeats', en.ws.join());

  /* explore2: a question bank (6 questions per round) */
  await fresh();
  const x2 = await page.evaluate(() => { const X = window.EXPLORE2; const banks = X.DATA.banks(); let id = null, tot = 0; for (const k in banks) { const n = banks[k].filter(q => q.lv <= 3).length; if (n >= 12 && n > tot) { id = k; tot = n; } }
    const rounds = Math.floor(tot / 6); const seenQ = []; for (let r = 0; r < rounds; r++) X.gen.pickQs(banks[id], 3, 6, id).forEach(q => seenQ.push(q.q)); return { id, tot, rounds, seenQ }; });
  ok(x2.id && x2.rounds >= 2 && new Set(x2.seenQ).size === x2.seenQ.length, 'explore2 ' + x2.id + ': ' + x2.rounds + ' rounds of 6, no question twice', x2.seenQ.length + ' shown, ' + new Set(x2.seenQ).size + ' different');

  /* #1594: two synced devices on the same day: what the other device finished (done mark or quit-fast list) is never offered again, whichever copy is newer */
  const dm = await page.evaluate(() => { const O = window.OREN, T = window.TAL, d0 = T.dailyEnsure().d;
    const run = (mineNewer) => { const mine = { d: d0, t: ['math', 'aa', 'bb'], done: [0, 0, 0], q: [] }, other = { d: d0, t: ['math', 'aa', 'cc'], done: [1, 1, 0], q: ['zz'] };
      O.save.daily = JSON.parse(JSON.stringify(mine)); O.save.t = 100; O.mergeIn({ t: mineNewer ? 50 : 200, daily: other }); const r = O.save.daily; return { done: r.t.filter((x, i) => r.done[i]), q: r.q }; };
    return { newer: run(true), older: run(false) }; });
  for (const k of ['newer', 'older']) ok(dm[k].done.includes('math') && dm[k].done.includes('aa') && dm[k].q.includes('zz') && dm[k].q.includes('aa'), 'synced device (' + k + ' copy wins): finished missions of the other device stay finished and are in the not-again list', JSON.stringify(dm[k]));

  /* #4438 explicit reload step: after the two-device merge the merged path is in storage and comes back the same after a real reload */
  const rl = await page.evaluate(() => { const O = window.OREN, T = window.TAL, d0 = T.dailyEnsure().d;
    O.save.daily = { d: d0, t: ['math', 'aa', 'bb'], done: [0, 0, 0], q: [] }; O.save.t = 100; O.mergeIn({ t: 200, daily: { d: d0, t: ['math', 'aa', 'cc'], done: [1, 1, 0], q: ['zz'] } }); O.persist(); const r = O.save.daily; return { done: r.t.filter((x, i) => r.done[i]), q: r.q.slice().sort() }; });
  let stored = false; for (let k = 0; k < 50 && !stored; k++) { stored = await page.evaluate(() => { window.OREN.persist(); try { const dd = JSON.parse(localStorage.getItem('oren4-v1') || '{}').daily || {}; return !!dd.d && (dd.q || []).includes('zz') && (dd.t || []).some((x, i) => x === 'aa' && dd.done && dd.done[i]); } catch (e) { return false; } }); if (!stored) await new Promise(r => setTimeout(r, 100)); }
  await page.reload(); await L.noCoach(page);
  const rl2 = await page.evaluate(() => { const r = (window.TAL.S() || {}).daily || {}; return { done: (r.t || []).filter((x, i) => r.done[i]), q: (r.q || []).slice().sort() }; });
  ok(stored && JSON.stringify(rl2) === JSON.stringify(rl) && rl.done.includes('aa') && rl.q.includes('zz'), 'synced device: after a reload the merged finished missions and the not-again list are the same', JSON.stringify([rl, rl2]));

  /* #2708: a mission the kid left fast on the other device (only in its q) is SWAPPED on the winning path like quick() does locally, never marked done */
  const qs = await page.evaluate(() => { const O = window.OREN, T = window.TAL, d0 = T.dailyEnsure().d, pool = T.dailyPool().filter(x => T.ACT[x] && x !== 'math'), [p0, p1] = pool;
    const run = (mineNewer) => { const mine = { d: d0, t: ['math', p0, p1], done: [0, 0, 0], q: [] }, other = { d: d0, t: ['math', p0, p1], done: [0, 0, 0], q: [p1] };
      O.save.daily = JSON.parse(JSON.stringify(mine)); O.save.t = 100; O.mergeIn({ t: mineNewer ? 50 : 200, daily: other }); const r = O.save.daily; return { t: r.t, done: r.done, q: r.q, p1 }; };
    return { newer: run(true), older: run(false) }; });
  for (const k of ['newer', 'older']) { const r = qs[k]; ok(r.q.includes(r.p1) && !r.t.includes(r.p1) && r.done.every(x => !x), '#2708 quit-fast mission of the other device (' + k + ' copy wins): swapped for another mission, no star for it', JSON.stringify(r)); }

  /* #5446: the swap never picks another mission the other copy finished or left today (it would be ticked, or swapped again) */
  const al = await page.evaluate(() => { const O = window.OREN, T = window.TAL, d0 = T.dailyEnsure().d, pool = T.pathPool().filter(x => x !== 'math'), [p0, p1, keep] = pool, rest = pool.slice(3);
    const run = mineNewer => { O.save.daily = { d: d0, t: ['math', p0, p1], done: [0, 0, 0], q: [p1] }; O.save.t = 100;
      O.mergeIn({ t: mineNewer ? 50 : 200, daily: { d: d0, t: rest.slice(), done: rest.map(() => 1), q: [] } }); return O.save.daily; };
    return { mine: run(true), keep, n: rest.length }; });
  ok(al.n > 0 && al.mine.t[2] === al.keep && al.mine.done.every(x => !x), '#5446 the swap picks a mission neither copy finished or left, and ticks nothing', JSON.stringify(al));

  /* #2708 missions that draw their whole question list once before the quiz (blk-count, blk-view) offer "again" as a fresh run and are not a fixed set */
  const pl = {}; for (const id of ['blk-count', 'blk-view']) {
    await page.evaluate(id => { const T = window.TAL; window.__q = null; if (!window.__q0) window.__q0 = T.quiz; T.quiz = o => { window.__q = { redo: typeof o.redo }; }; T.ACT[id].run(() => { }); }, id);
    for (let k = 0; k < 8 && !(await page.evaluate(() => window.__q)); k++) { await page.evaluate(() => { const b = document.querySelector('#sTal .bigbtn:not([data-act=again])'); if (b) b.click(); }); await L.sleep(250); }
    pl[id] = await page.evaluate(() => window.__q); }
  await page.evaluate(() => { window.TAL.quiz = window.__q0; });
  for (const id of ['blk-count', 'blk-view']) ok(pl[id] && pl[id].redo === 'function', '#2708 ' + id + ': the quiz offers "again" as a fresh run (redo), so it is not marked fixed', JSON.stringify(pl[id]));

  /* #1594: every activity reachable from home (the day pool): once played today, the planner and the 'fit' picker never offer it again while unplayed ones remain */
  const sw = await page.evaluate(() => { const T = window.TAL, LN = window.LEARN, pool = T.dailyPool().filter(x => T.ACT[x]), keep = pool.slice(-4), bad = [];
    pool.filter(x => !keep.includes(x)).forEach(x => T.record(x, 1)); const d = T.dailyEnsure(), used = new Set([...d.t, ...(d.q || [])]);
    const played = new Set(d.q || []); const offer = [], missing = [];
    /* #2708 no silent skips: the planner and the step builder must exist and the domains come from T.GROUPS (LN.groupOf never existed, so only the default domain was planned) */
    if (typeof LN.plan !== 'function') missing.push('LN.plan'); if (typeof T.stepsOf !== 'function') missing.push('T.stepsOf'); if (!(T.GROUPS || []).length) missing.push('T.GROUPS');
    const doms = [undefined, ...(T.GROUPS || []).map(g => g.id)];
    if (!missing.length) doms.forEach(dm => { (LN.plan(dm, 6, used) || []).forEach(x => offer.push(x)); (T.stepsOf(dm, 6, used) || []).forEach(x => offer.push(x)); });
    offer.forEach(x => { if (x !== 'math' && played.has(x) && !bad.includes(x)) bad.push(x); });
    const alt = pool.filter(x => !d.t.includes(x) && !played.has(x)); const fp = alt.length ? T.fitPick(d.t.slice(0, 1), alt) : null; if (fp && played.has(fp)) bad.push(fp);
    return { n: pool.length, bad, missing, offered: offer.length }; });
  ok(sw.n > 10 && !sw.missing.length && sw.offered > 0 && !sw.bad.length, 'every home activity (' + sw.n + '): a played one is not offered again today; broken: ' + (sw.bad.join(',') || 'none'), sw.bad.join(','));

  /* #1601 the random fill alone (stepsOfRnd, no engine): in every group a played mission never goes before an unplayed one */
  const rf = await page.evaluate(() => { const T = window.TAL, S = T.S(), pool = T.dailyPool().filter(x => T.ACT[x]), bad = [];
    const grp = id => (T.GROUPS.find(g => g.ids.includes(T.ACT[id].b.id)) || {}).id;
    T.GROUPS.forEach(g => { const ids = pool.filter(x => grp(x) === g.id); if (ids.length < 4) return; ids.slice(0, -2).forEach(x => { S.tl[x] = { s: 2, n: 1, b: 0 }; }); ids.slice(-2).forEach(x => { delete S.tl[x]; });
      for (let r = 0; r < 8; r++) T.stepsOfRnd(g.id, 2, new Set()).forEach(x => { if ((S.tl[x] || {}).n && !bad.includes(g.id + ':' + x)) bad.push(g.id + ':' + x); }); });
    return bad; });
  ok(!rf.length, '#1601 random fill (stepsOfRnd alone): a played mission never goes before an unplayed one; broken: ' + (rf.join(', ') || 'none'), rf.join(', '));
  /* #2214 the swap pickers (a mission left fast, a domain that hit its limit, a parent's plan slot) go through fitPick: a finished mission (also from an earlier day) never replaces a step while unplayed ones are in the pool */
  const fp2 = await page.evaluate(() => { const T = window.TAL, S = T.S(), pool = T.dailyPool().filter(x => T.ACT[x] && !/^ln-/.test(x)), keep = pool.slice(-6), bad = new Set();
    pool.filter(x => !keep.includes(x)).forEach(x => { S.tl[x] = { s: 3, n: 2, b: 0 }; });
    for (let r = 0; r < 80; r++) { const x = T.fitPick(['math'], pool); if (!keep.includes(x)) bad.add(x); const y = T.fitPick([], pool.slice(0, 40).concat(keep)); if (!keep.includes(y)) bad.add(y); }
    const only = T.fitPick([], pool.filter(x => !keep.includes(x)).slice(0, 3)); return { n: pool.length, bad: [...bad], onlyPlayedOk: !!only }; });
  ok(fp2.n > 20 && !fp2.bad.length && fp2.onlyPlayedOk, '#2214 swap picker (fitPick): a finished mission is never taken while unplayed ones remain; when only finished ones are left one is still picked; broken: ' + (fp2.bad.join(',') || 'none'), JSON.stringify(fp2));
  /* stories: an unread story before a read one */
  const sy = await page.evaluate(() => { const T = window.TAL, S = T.S(); const C = (window.LEARN.cands('readg') || []).filter(c => /^a:story-/.test(c.skill)); if (C.length < 3) return { n: C.length, bad: [] };
    const ids = C.map(c => c.skill.slice(2)); const un = ids[ids.length - 1]; ids.slice(0, -1).forEach(x => { S.tl[x] = { s: 3, n: 2, b: 0 }; }); delete S.tl[un]; window.LEARN.state().k = {};
    const C2 = window.LEARN.cands('readg').filter(c => /^a:story-/.test(c.skill)); const bad = []; for (let r = 0; r < 6; r++) { const pick = window.LEARN.next('readg', { cands: C2 }); if (!pick || pick.skill !== 'a:' + un) bad.push(pick && pick.skill); } return { n: C.length, bad, ex: C2.map(c => (c.ext||{}).n + ':' + c.skill.slice(8)).join(), kk: Object.keys(window.LEARN.state().k).length }; });
  ok(sy.n >= 3 && !sy.bad.length, '#1601 stories: the path picks an unread story before a read one (' + sy.n + ' stories)', JSON.stringify(sy));
  /* opened = not offered again today (outside the path); a path step stays an open step (continue, parent skip) */
  const op = await page.evaluate(() => { const T = window.TAL, O = window.OREN, d = T.dailyEnsure(); d.q = [];
    const ids = Object.keys(T.ACT).filter(x => T.dailyPool().includes(x) && /^[a-z]/.test(x) && !d.t.includes(x)); const id = ids[0], ps = ids[1];
    T.ACT[id].run(() => {}); const inQ = (T.dailyEnsure().q || []).includes(id);
    d.t.push(ps); d.done.push(0); T.ACT[ps].run(() => {}); const dd = T.dailyEnsure(), j = dd.t.indexOf(ps);
    return { id, q: inQ, step: ps, stepQ: (dd.q || []).includes(ps), stepOpen: j >= 0 && !dd.done[j] }; });
  ok(op.q && !op.stepQ && op.stepOpen, '#1601 a mission opened outside the path is in today\'s not-again list; an opened path step stays open (continue / parent skip)', JSON.stringify(op));
  /* "again" on the result card: not on a fixed question set, yes where a new round draws other questions */
  const ag = await page.evaluate(async () => { const T = window.TAL, fin = async fixed => { const st = fixed ? [['a1', 'x', ['y', 'z']], ['a2', 'x', ['y', 'z']]] : null; let n = 0;
      T.quiz({ id: 'again-t' + (fixed ? 'f' : 'r'), title: 't', back: () => {}, n: 2, gen: i => { const q = fixed ? st[i] : ['r' + Math.random(), 'x', ['y', 'z']]; return { pr: q[0], opts: [q[1], ...q[2]], ans: 0, key: fixed ? q[0] : undefined }; } });
      for (let j = 0; j < 2; j++) { await new Promise(r => setTimeout(r, 200)); window.__quiz.wrap.querySelectorAll('.chb')[window.__quiz.ans].click(); await new Promise(r => setTimeout(r, 1500)); }
      await new Promise(r => setTimeout(r, 600)); return !!document.querySelector('#ov:not([hidden]) .btnrow .plain'); };
    return { fixed: await fin(true), random: await fin(false) }; });
  ok(ag.fixed === false && ag.random === true, '#1601 "again" is not offered on a fixed question set, and is offered where a new round draws other questions', JSON.stringify(ag));

  ok(errs.length === 0, 'no page errors', errs.join(' | '));

  /* #1601 Acceptance 6: the real path builder (choose: engine, random fill, surprise, HEALTH review, variety swap, English scene) on the next day,
     after a reload and after a synced second device's save. The played missions carry the state a real finish leaves (answers recorded per question
     through LEARN, the round closed, the result card's tl record), dated yesterday. Every group keeps 2 unplayed missions (English aside: one a day).
     A finished mission offered while an unplayed one of its group is left out of the path is listed; reviews (the engine's review slot and the
     HEALTH review) are allowed, at most one per path, and never a fixed question set. */
  const ctx2 = await b.newContext(L.VIEWPORT);
  await ctx2.addInitScript(() => { window.__fast = true; window.__noFamily = true; });   /* a new context starts empty; no clear, so the save survives the reload */
  const p2 = await ctx2.newPage(); const errs2 = []; p2.on('pageerror', e => errs2.push(e.message));
  await p2.goto(L.URL); await L.noCoach(p2);
  const SETUP = () => { window.__fin = (ids, daysAgo) => { const T = window.TAL, LN = window.LEARN, S = T.S(), t0 = Date.now() - daysAgo * 864e5;
      LN.setNow(() => t0); try { ids.forEach(id => { const sk = 'a:' + id; LN.start(sk, 1); [1, 1, 0, 1].forEach(g => LN.record(sk, !!g, true, 4000)); LN.done(sk); const c = S.tl[id] || { s: 0, n: 0, b: 0 }; c.s = Math.max(c.s | 0, 2); c.n = (c.n | 0) + 1; S.tl[id] = c; }); } finally { LN.setNow(null); } };
    window.__walk = rounds => { const T = window.TAL, O = window.OREN, LN = window.LEARN, S = T.S(), pool = T.dailyPool().filter(x => T.ACT[x]);
      const grp = id => (T.GROUPS.find(g => g.ids.includes(T.ACT[id].b.id)) || {}).id, isEn = id => T.ACT[id].b.id === 'eng', pl = id => ((S.tl[id] || {}).n | 0) > 0;
      const bad = [], revBad = [], fixRev = []; let paths = 0; const tr = O.track; const C = LN.core, cp = C.plan; let ev = null, revs = [];
      O.track = (k, o) => { if (k === 'path') ev = o; return tr && tr.apply(O, [k, o]); };
      C.plan = function () { const r = cp.apply(C, arguments); r.forEach(x => { if (x.why === 'review') revs.push(x.step); }); return r; };
      try { for (const g of T.GROUPS) for (let r = 0; r < rounds; r++) { S.daily = null; ev = null; revs = []; T.chooseDay(g.id, null, 1); const d = T.dailyEnsure(); if (!ev) continue; paths++;
        const src = {}; Object.keys(ev).filter(k => /^p\d+$/.test(k)).forEach(k => { const [x, w] = ev[k].split(':'); src[x] = w; });
        const rv = d.t.filter(x => src[x] === 'review' || revs.includes(x)); if (rv.length > 1) revBad.push(g.id + ': ' + rv.join('+'));
        rv.forEach(x => { if (T.fixedSet(x)) fixRev.push(g.id + ':' + x); });
        d.t.forEach(x => { if (!T.ACT[x] || !pool.includes(x) || /^ln-/.test(x) || !grp(x) || !pl(x) || rv.includes(x)) return;   /* ln-math / ln-paper: the drill and paper steps always play the next level, like 'math' */
          const left = pool.filter(y => grp(y) === grp(x) && !isEn(y) && !pl(y) && !d.t.includes(y)); if (left.length) bad.push(g.id + ' path: ' + x + ' (' + (src[x] || '?') + ') while unplayed ' + left.slice(0, 3).join('/')); }); } }
      finally { O.track = tr; C.plan = cp; }
      return { paths, bad: [...new Set(bad)], revBad, fixRev }; };
    window.__keep = () => { const T = window.TAL, pool = T.dailyPool().filter(x => T.ACT[x]), keep = [];
      const grp = id => (T.GROUPS.find(g => g.ids.includes(T.ACT[id].b.id)) || {}).id;
      T.GROUPS.forEach(g => pool.filter(x => grp(x) === g.id && T.ACT[x].b.id !== 'eng' && !/^ln-/.test(x)).slice(-2).forEach(x => keep.push(x))); return { pool, keep }; }; };
  await p2.evaluate(SETUP);
  const st0 = await p2.evaluate(() => { const T = window.TAL, O = window.OREN, { pool, keep } = window.__keep(); window.__fin(pool.filter(x => !keep.includes(x)), 1); O.persist(); return { n: pool.length, keep }; });
  const w1 = await p2.evaluate(() => window.__walk(6));
  ok(st0.keep.length >= 6 && w1.paths >= 12 && !w1.bad.length, '#1601 next day, real path builder: no finished mission while unplayed ones remain (' + st0.n + ' missions, ' + w1.paths + ' paths); offered again: ' + (w1.bad.join('; ') || 'none'), w1.bad.join('; '));
  ok(!w1.revBad.length && !w1.fixRev.length, '#1601 at most one review per path, never a fixed question set', JSON.stringify(w1));
  await p2.reload(); await L.noCoach(p2); await p2.evaluate(SETUP);
  const w2 = await p2.evaluate(() => ({ kept: Object.keys(window.TAL.S().tl).length, ...window.__walk(4) }));
  ok(w2.kept > 10 && w2.paths >= 8 && !w2.bad.length && !w2.revBad.length && !w2.fixRev.length, '#1601 after a reload: no finished mission while unplayed ones remain; offered again: ' + (w2.bad.join('; ') || 'none'), JSON.stringify(w2));
  /* #1594 (#3609) the same-day sync join survives a reload: merge the other device's day, save, reload the page, and the path still shows its finished step and the not-again list */
  await p2.evaluate(() => { const O = window.OREN, T = window.TAL, d0 = T.dailyEnsure().d; O.save.daily = { d: d0, t: ['math', 'aa', 'bb'], done: [0, 0, 0], q: [] }; O.save.t = 100;
    O.mergeIn({ t: 200, daily: { d: d0, t: ['math', 'aa', 'cc'], done: [1, 1, 0], q: ['zz'] } }); O.persist(); });
  await p2.reload(); await L.noCoach(p2); await p2.evaluate(SETUP);
  const dr = await p2.evaluate(() => { const r = window.OREN.save.daily || {}; return { done: (r.t || []).filter((x, i) => r.done[i]), q: r.q || [] }; });
  ok(dr.done.includes('math') && dr.done.includes('aa') && dr.q.includes('zz') && dr.q.includes('aa'), '#1594 after a reload: the other device\'s finished missions are still finished and in the not-again list', JSON.stringify(dr));
  /* a synced second device finished one more mission of every group (its own save: tl + learning records, newer copy) */
  const w3 = await p2.evaluate(() => { const T = window.TAL, O = window.OREN, LN = window.LEARN, { keep } = window.__keep(); const other = []; const grp = id => (T.GROUPS.find(g => g.ids.includes(T.ACT[id].b.id)) || {}).id;
    T.GROUPS.forEach(g => { const k = keep.find(x => grp(x) === g.id); if (k) other.push(k); });
    const mine = JSON.parse(JSON.stringify({ tl: T.S().tl, lrn: O.save.lrn }));
    window.__fin(other, 1); const theirs = JSON.parse(JSON.stringify({ tl: T.S().tl, lrn: O.save.lrn }));
    O.save.tl = mine.tl; O.save.lrn = mine.lrn; const before = other.filter(x => (T.S().tl[x] || {}).n).length;
    O.mergeIn({ t: Date.now() + 6e5, tl: theirs.tl, lrn: theirs.lrn }); const after = other.filter(x => (T.S().tl[x] || {}).n && ((LN.state().k['a:' + x] || {}).n)).length;
    return { other, before, after, ...window.__walk(4) }; });
  ok(w3.before === 0 && w3.after === w3.other.length && w3.paths >= 8 && !w3.bad.length && !w3.revBad.length && !w3.fixRev.length, '#1601 after a synced second device finished other missions: none of them (nor any other finished one) is offered while unplayed ones remain; offered again: ' + (w3.bad.join('; ') || 'none'), JSON.stringify(w3));
  /* Acceptance 5: a review comes back with other questions: with read stories (fixed sets) and one pooled quiz all due, the review slot never takes a story */
  const fx = await p2.evaluate(() => { const T = window.TAL, LN = window.LEARN; const ids = T.dailyPool().filter(x => /^story-/.test(x)); const other = T.dailyPool().find(x => /^world-flag$/.test(x)) || T.dailyPool().find(x => T.ACT[x] && !T.fixedSet(x) && T.ACT[x].b.id === 'world');
    window.__fin(ids.concat(other), 3); const revs = []; for (let r = 0; r < 12; r++) { (LN.planDetail(undefined, 4) || []).forEach(x => { if (x.why === 'review') revs.push(x.step); }); (LN.planDetail('readg', 3) || []).forEach(x => { if (x.why === 'review') revs.push(x.step); }); }
    return { stories: ids.length, other, revs: [...new Set(revs)], fixed: [...new Set(revs.filter(x => T.fixedSet(x)))] }; });
  ok(fx.stories >= 3 && fx.revs.length && !fx.fixed.length, '#1601 a due review never brings back a fixed question set (story): reviews were ' + (fx.revs.join(', ') || 'none'), JSON.stringify(fx));
  /* a fixed set is known from its own round: a quiz whose next round could draw no other question is marked, a pooled one is not */
  const fm = await p2.evaluate(async () => { const T = window.TAL; const run = async (id, fixed) => { const st = [['f1', 'x'], ['f2', 'x']];
      T.quiz({ id, title: 't', back: () => {}, n: 2, gen: i => { const q = fixed ? st[i] : ['r' + Math.random(), 'x']; return { pr: q[0], opts: [q[1], 'y', 'z'], ans: 0, key: fixed ? q[0] : undefined }; } });
      for (let j = 0; j < 2; j++) { await new Promise(r => setTimeout(r, 200)); window.__quiz.wrap.querySelectorAll('.chb')[window.__quiz.ans].click(); await new Promise(r => setTimeout(r, 1500)); }
      await new Promise(r => setTimeout(r, 400)); document.querySelector('#ov').hidden = true; return T.fixedSet(id); };
    return { fixed: await run('fx-t1', true), pooled: await run('fx-t2', false) }; });
  ok(fm.fixed === true && fm.pooled === false, '#1601 a fixed question set is marked by its own round (no review, no "again"); a drawn one is not', JSON.stringify(fm));
  /* #5206 the save merge keeps the fixed mark from either copy */
  const mg = await p2.evaluate(() => { const O = window.OREN, T = window.TAL, r = fx => Object.assign({ s: 1, n: 1, b: 1 }, fx ? { fx: 1 } : {});
    T.S().tl['fx-mine'] = r(true); T.S().tl['fx-theirs'] = r(false); O.mergeIn({ v: 4, t: 1, tl: { 'fx-mine': r(false), 'fx-theirs': r(true), 'fx-new': r(true) } });
    return ['fx-mine', 'fx-theirs', 'fx-new'].filter(id => !T.fixedSet(id)); });
  ok(mg.length === 0, '#1601 a save merge keeps the fixed mark from either copy', 'lost: ' + mg.join(', '));
  ok(errs2.length === 0, 'no page errors (#1601 walk)', errs2.join(' | '));
  /* #1618 lesson quizzes: each draws from a bank with seen-item tracking: "again" offers a new round with other questions, also on a later day and on a synced second device; never marked fixed */
  const mk = async () => { const c = await b.newContext(L.VIEWPORT); await c.addInitScript(() => { try { localStorage.clear(); } catch (e) {} window.__fast = true; window.__noFamily = true; window.__lessons = false; window.__off = 0; const R = Date; window.Date = class extends R { constructor(...a) { if (a.length) super(...a); else super(R.now() + window.__off); } static now() { return R.now() + window.__off; } }; });
    const pg = await c.newPage(); pg.on('pageerror', e => errs3.push(e.message)); await pg.goto(L.URL); await L.noCoach(pg); await pg.waitForFunction(() => window.TAL && window.TAL.S); return pg; };
  const errs3 = []; const p3 = await mk(), p4 = await mk();
  const HELP = () => { window.__round = async (id, again) => { const T = window.TAL, sl = ms => new Promise(r => setTimeout(r, ms)); const ov = document.querySelector('#ov');
      if (again) { const a = [...ov.querySelectorAll('.bigbtn.plain')][0]; if (!a) return { noAgain: true }; a.click(); } else { window.__quiz = null; ov.hidden = true; T.ACT[id].run(window.OREN.showMap); }
      await sl(300); for (let c = 0; c < 15 && !window.__quiz; c++) { const nx = document.querySelector('#sTal .e2next'); if (!nx) break; nx.click(); await sl(150); } const q = window.__quiz; if (!q || !q.keys) return { none: true }; const keys = q.keys.slice();
      for (let j = 0; j < keys.length; j++) { await sl(30); const w = window.__quiz.wrap, bs = w.querySelectorAll('.chb'); if (!bs[window.__quiz.ans]) break; const i0 = window.__quiz.i; bs[window.__quiz.ans].click(); for (let w = 0; w < 150 && window.__quiz.i === i0 && window.__quiz.wrap.isConnected && !(j === keys.length - 1 && !ov.hidden); w++) await sl(20); }
      await sl(400); return { keys, fx: !!(T.S().tl[id] || {}).fx, again: !ov.hidden && [...ov.querySelectorAll('.bigbtn.plain')].length > 0 }; }; };
  await p3.evaluate(HELP); await p4.evaluate(HELP);
  const ids = await p3.evaluate(() => { const B = window.EXPLORE2 && window.EXPLORE2.DATA.banks(); return Object.keys(B || {}).concat(['yr-gk'], window.EXPLORE2.ids().filter(x => window.TAL.ACT[x] && window.TAL.ACT[x].gen)).filter((x, i, a) => a.indexOf(x) === i && window.TAL.ACT[x]); });
  const bad18 = [], na18 = [];
  /* a generator lesson (no finite bank) draws fresh random questions each round: only 'again' offered and not fixed is checked */
  const gen18 = new Set(await p3.evaluate(() => window.EXPLORE2.ids().filter(x => window.TAL.ACT[x] && window.TAL.ACT[x].gen)));
  for (const id of ids) {
    const size = await p3.evaluate(id => { const a = window.TAL.ACT[id], bk = (window.EXPLORE2.DATA.banks()[id]) || a.bank || []; const L = window.EXPLORE2.level(id); return a.gen ? 1e9 : bk.filter(q => q.lv <= L).length; }, id);
    const r1 = await p3.evaluate(id => window.__round(id, false), id); if (r1.none) { na18.push(id); continue; }
    const n = r1.keys.length;
    /* a synced second device gets the first device's save (tl + learning records), then plays its own round */
    await p4.evaluate(() => { window.__quiz = null; document.querySelector('#ov').hidden = true; });
    const sv = await p3.evaluate(() => JSON.parse(JSON.stringify({ tl: window.TAL.S().tl, lrn: window.OREN.save.lrn })));
    await p4.evaluate(sv => window.OREN.mergeIn({ t: Date.now() + 6e5, tl: sv.tl, lrn: sv.lrn }), sv);
    const rd = await p4.evaluate(id => window.__round(id, false), id);
    const r2 = await p3.evaluate(id => window.__round(id, true), id);
    /* a later day (the page clock moves one day on): the day's asked list is gone, the learning records stay */
    await p3.evaluate(() => { window.__off += 864e5; });
    const r3 = await p3.evaluate(id => window.__round(id, false), id);
    const seenSoFar = new Set(r1.keys), rep = [];
    [['again', r2], ['synced device', rd], ['next day', r3]].forEach(([nm, r]) => { if (!r || !r.keys) return; r.keys.forEach(k => { if (!gen18.has(id) && seenSoFar.has(k) && seenSoFar.size < size) rep.push(nm + ':' + k.slice(0, 20)); seenSoFar.add(k); }); });
    const offered = size > n * 2 ? (r1.again && r2 && r2.keys) : true;
    if (rep.length || r1.fx && size > n * 2 || !offered) bad18.push(id + ' (bank ' + size + ', round ' + n + (r1.fx ? ', fx' : '') + (!offered ? ', no again' : '') + ': ' + rep.slice(0, 2).join(' ') + ')');
  }
  ok(ids.length >= 12 && !bad18.length && !na18.length, '#1618 every lesson quiz (' + ids.length + ') draws from a seen-tracked bank: "again" gives other questions, also on a later day and on a synced second device, never marked fixed; repeating: ' + (bad18.join('; ') || 'none') + (na18.length ? ' [no quiz: ' + na18.join(',') + ']' : ''), bad18.join('; ') + na18.join(','));
  const ru = await p3.evaluate(() => { const r = window.LEARN.runwayAll().find(x => x.bank === 'tq-world-il'); return r ? { total: r.total, acts: r.acts } : null; });
  ok(ru && ru.acts.includes('world-il'), '#1618 a lesson bank (world-il, with its own seen-tracking) is in the parent runway list', JSON.stringify(ru));
  /* every lesson bank is in the parent's runway; a bank played to its end (one round or less) is listed as running out */
  const rw = await p3.evaluate(() => { const lb = window.EXPLORE2.DATA.banks(), have = new Set(window.LEARN.runwayAll().map(r => r.bank)), miss = Object.keys(lb).filter(id => !have.has('x2-' + id));
    const id = Object.keys(lb).sort((a, b) => lb[a].length - lb[b].length)[0]; lb[id].forEach(q => window.LEARN.seen('x2-' + id, q.q, true, false));
    return { miss, endLow: window.LEARN.runway().some(r => r.bank === 'x2-' + id), id }; });
  ok(!rw.miss.length && rw.endLow, '#1618 every lesson bank is in the parent runway; one played to its end is listed as running out', JSON.stringify(rw));
  ok(errs3.length === 0, 'no page errors (#1618)', errs3.join(' | '));
  await b.close();
  L.finish('norepeat', out);
})();
