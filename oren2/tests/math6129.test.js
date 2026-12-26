// #6129: a sequence hint never shows the answer, a level never asks the same picture twice, a level keeps its scene on every page load.
const L = require('./lib');
const { chromium } = require('playwright');
const res = [];
const ok = (name, good, info) => res.push((good ? 'PASS ' : 'FAIL ') + name + (good ? '' : ' :: ' + info));
const seeded = s => { let a = s; Math.random = () => { a = (a + 0x6D2B79F5) | 0; let t = Math.imul(a ^ (a >>> 15), 1 | a); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; }; };
(async () => {
  const b = await chromium.launch(), errs = [];
  const open = async seed => { const p = await b.newPage(); p.on('pageerror', e => errs.push(e.message)); await p.addInitScript(seeded, seed); await p.goto(L.URL); await p.waitForFunction(() => window.__oren4); return p; };
  const p = await open(1);

  // 1. the first hint of a sequence
  const seq = await p.evaluate(() => { const O = window.__oren4, bad = []; let n = 0, second = 0;
    for (const id of ['num-seq1', 'num-seq2']) { const u = O.ALLU.find(x => x.id === id);
      for (let i = 0; i < 3000; i++) { const q = u.gen(i % 5), seen = q.toks.filter(t => t !== ','), nums = (O.hintHTML(q, 1).replace(/<[^>]+>/g, ' ').match(/\d+/g) || []).map(Number); n++;
        if (seen[1] === '?') second++;
        const at = seen.indexOf(nums[0]);
        if (nums.length !== 2 || nums.includes(q.ans) || at < 0 || seen[at + 1] !== nums[1]) bad.push(id + ' ' + seen.join() + ' hint ' + nums); } }
    return { n, second, bad }; });
  ok(`1 the first hint shows two neighbours he can see, never the answer (${seq.n} sequences, the second number missing in ${seq.second})`, !seq.bad.length && seq.second > 300, seq.bad.length + ': ' + seq.bad.slice(0, 4).join(' | '));

  // 2. no picture twice in a level. The picture is read from the question's own data (chk), not from the key under test
  const rep = await p.evaluate(() => { const O = window.__oren4, out = {}, short = [], T = ['clock', 'setclock', 'add', 'tfill', 'coins', 'coinsum', 'change', 'chg'];
    for (const id of ['time-h', 'time-half', 'time-q', 'time-add', 'word-c1', 'word-c2', 'add-2']) for (const lv of O.ALLU.find(u => u.id === id).lv) { let twice = 0;
      for (let r = 0; r < 300; r++) { const qs = O.uniq(lv.gen, lv.n), pics = qs.filter(q => q.chk && T.includes(q.chk.t)).map(q => JSON.stringify(q.chk));
        if (new Set(pics).size < pics.length) twice++; if (qs.length !== lv.n) short.push(lv.id); }
      if (twice) out[lv.id] = Math.round(twice / 3) + '%'; }
    return { out, short }; });
  ok('2 no level of the clock, coin and fill-the-ten units asks the same picture twice', !Object.keys(rep.out).length, 'rounds with a repeat: ' + JSON.stringify(rep.out));
  const btn = await p.evaluate(() => { const O = window.__oren4, bad = [];
    for (const [n, g] of [['clock', () => O.GT.h()], ['fill', () => O.tfFillQ(7)], ['sum', () => O.GC.sum()], ['change', () => O.GC.chg()]]) for (let i = 0; i < 40; i++) { const q = g(); if (q.hand) continue;
      const other = Object.assign({}, q, { opts: [...q.opts.slice().reverse().slice(0, -1), '99'] });
      if (O.uniq(k => k % 2 ? other : q, 2).length !== 1) bad.push(n); }
    return bad; });
  ok('2 the same picture with other wrong answers or another button order is the same question', !btn.length, btn.length + ' ' + [...new Set(btn)]);

  // 3. different questions stay different, and every level is full
  const dif = await p.evaluate(() => { const O = window.__oren4, bad = [], most = {}; let pairs = 0;
    const differ = (n, qs) => { if (new Set(qs.map(O.qkey)).size !== qs.length) bad.push(n); };
    const reads = {}; for (let i = 0; i < 4000; i++) { const q = O.GT.q(); reads[JSON.stringify(q.chk)] = q; } differ('times ' + Object.keys(reads).length, Object.values(reads));
    differ('fill', [3, 4, 5, 6, 7, 8, 9].map(n => O.tfFillQ(n)));
    const by = (g, n) => { const m = {}; for (let i = 0; i < n; i++) { const q = g(); m[JSON.stringify(q.chk)] = q; } return Object.values(m); };
    differ('coins', by(O.GC.sum, 2000)); differ('pay', by(O.GC.pay, 500)); differ('change', by(O.GC.change, 500)); differ('chg', by(O.GC.chg, 500));
    for (const id of ['num-cmp1', 'num-cmp2']) { const u = O.ALLU.find(x => x.id === id); for (let i = 0; i < 3000; i++) { const q = u.gen(1); if (q.chk.t !== 'most') continue; pairs++; const k = q.chk.big + ':' + q.chk.ns.slice().sort().join(); most[k] = q;
      const turned = Object.assign({}, q, { opts: q.opts.slice().reverse(), ans: 2 - q.ans }); if (O.qkey(turned) !== O.qkey(q)) bad.push('biggest in another order'); } }
    differ('biggest / smallest', Object.values(most));
    const short = []; for (const lv of O.ALLLV) for (let r = 0; r < 40; r++) if (O.uniq(lv.gen, lv.n).length !== lv.n) { short.push(lv.id); break; }
    return { bad: [...new Set(bad)], short, pairs, levels: O.ALLLV.length }; });
  ok(`3 another time, price, coins or other numbers = another question (${dif.pairs} biggest / smallest)`, !dif.bad.length && dif.pairs > 500, dif.bad.join(' | '));
  ok(`3 every level has its full number of questions (${dif.levels} levels)`, !dif.short.length && !rep.short.length, dif.short.concat(rep.short).slice(0, 8).join());

  // 4. the review list, played on the real screen
  await p.evaluate(() => { const O = window.__oren4; O.setFast(true); O.save.snd = 0; for (const w of O.WORLDS) O.save.story[w.id + '-in'] = 1; });
  const play = async (q, miss) => { await p.evaluate(q => { const O = window.__oren4, lv = O.ALLU.find(u => u.id === 'add-2').lv[0]; O.playLevel(lv, [q, O.ALLU.find(u => u.id === 'add-0').gen(0)]); }, q);
    if (miss) { await p.waitForTimeout(450); await p.click(`#qa .chb[data-i="${(q.ans + 1) % q.opts.length}"]`); }
    await p.waitForTimeout(450); await p.click(`#qa .chb[data-i="${q.ans}"]`); await p.waitForFunction(() => window.__oren4.play.i > 0, null, { timeout: 8000 });
    return p.evaluate(() => window.__oren4.save.rq.map(x => x.q.pr)); };
  const [a, a2, big, big2] = await p.evaluate(() => { const O = window.__oren4, a = O.tfFillQ(7), a2 = Object.assign({}, a, { opts: ['5', 3, 4], ans: 1 }); let q; const u = O.ALLU.find(x => x.id === 'num-cmp1'); do { q = u.gen(1); } while (q.chk.t !== 'most');
    return [a, a2, q, Object.assign({}, q, { opts: q.opts.slice().reverse(), ans: 2 - q.ans })]; });
  for (const [name, x, y] of [['fill the ten', a, a2], ['the biggest', big, big2]]) {
    await p.evaluate(() => { window.__oren4.save.rq = []; });
    const one = await play(x, true), two = await play(y, true);
    ok(`4 ${name}: a missed question is on the review list once, also after a second miss with other buttons`, one.length === 1 && two.length === 1, one.length + ' then ' + two.length);
    // an entry as an old version wrote it: {q, u}, no key inside
    await p.evaluate(q => { const O = window.__oren4; O.save.rq = [{ q: JSON.parse(JSON.stringify(q)), u: 'add-2' }]; }, x);
    const again = await play(y, true), done = await play(Object.assign({ fromRq: 1 }, y), false);
    ok(`4 ${name}: an entry saved before is not added again, and goes when it is answered right`, again.length === 1 && done.length === 0, again.length + ' then ' + done.length);
  }
  const tr = await p.evaluate(([x, y]) => { const O = window.__oren4; O.save.s['add-0-0'] = 3; O.save.rq = [{ q: x, u: 'add-2' }, { q: y, u: 'add-2' }]; O.startTraining(); const pr = O.play.qs.filter(q => q.pr === x.pr).length; return { pr, n: O.play.qs.length }; }, [a, a2]);
  ok('4 two old entries of one picture are asked once in the daily training', tr.pr === 1 && tr.n === 12, JSON.stringify(tr));

  // 5. the scene of every level, over page loads with other random seeds
  const maps = []; for (let s = 1; s <= 16; s++) { const q = await open(s * 7919); maps.push(await q.evaluate(() => Object.fromEntries(window.__oren4.ALLLV.filter(l => l.mode).map(l => [l.id, l.mode])))); await q.close(); }
  const moved = Object.keys(maps[0]).filter(k => new Set(maps.map(m => m[k])).size > 1);
  ok(`5 every level has the same scene on every page load (${maps.length} loads, ${Object.keys(maps[0]).length} game levels)`, !moved.length, moved.map(k => k + ' ' + maps.map(m => m[k])).join(' | '));
  ok('5 the even / odd game level has the running scene, never the bubbles', maps.every(m => m['num-eo-1'] === 'run'), maps.map(m => m['num-eo-1']).join());
  const bub = await p.evaluate(() => { const O = window.__oren4, bad = []; let n = 0; for (const l of O.ALLLV) if (l.mode === 'bubbles') { n++; for (let i = 0; i < 200; i++) if (!['bin', 'add3', 'eq', 'word'].includes(l.gen(i % 5).k)) { bad.push(l.id); break; } } return { n, bad }; });
  ok(`5 a bubbles level only asks questions with a number to pop (${bub.n} levels)`, bub.n > 5 && !bub.bad.length, bub.n + ' ' + bub.bad.join());

  ok('no JS errors', !errs.length, errs.slice(0, 3).join(' | '));
  await b.close();
  L.finish('math6129', res);
})().catch(e => { res.forEach(r => console.log(r)); console.log('FAIL crashed — ' + e.message); console.log('RESULT math6129 0 1'); process.exitCode = 1; });
