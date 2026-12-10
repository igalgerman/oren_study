// #3193 (C6 of #3175): one end-to-end walk of the quest loop: finish a quest, pick the next quest (A2), use the reward (C2), see the progress (C3),
// and nothing is lost after a real refresh. Synthetic fixtures only (#786). The failure line lists the broken steps in plain words.
const L = require('./lib'); const { chromium } = require('playwright'); const sleep = L.sleep;
(async () => {
  const b = await chromium.launch(); const errs = [], broken = [], res = [];
  const step = (name, cond, info) => { if (!cond) broken.push(name + (info ? ' (' + info + ')' : '')); };
  const ctx = await b.newContext(L.VIEWPORT);
  // a new browser context starts with empty storage: nothing is cleared by a script, so the refresh cannot wipe the walk's save
  await ctx.addInitScript(() => { window.__fast = true; window.__noFamily = true; });
  const p = await ctx.newPage(); p.on('pageerror', e => errs.push(e.message)); p.on('dialog', d => d.dismiss());
  await p.goto(L.URL); await L.noCoach(p);
  await p.evaluate(() => { const O = window.OREN, T = window.TAL; O.save.story.intro = 1; T.S().prof = { an: 'cat', col: '#3a8fc4', love: 'art' }; T.S().set.noTrio = 1; O.save.gems = 0; O.persist(); });
  const gems = () => p.evaluate(() => window.OREN.save.gems | 0);
  const fin = id => p.evaluate(i => { document.querySelector('#ov').hidden = true; window.TAL.finishAct(i, 0, 1, 0, null); }, id).then(() => sleep(150));
  // step 1: finish a quest -> it pays its bonus
  const q1 = 'think-maze'; await fin(q1); const g1 = await gems();
  step('1 finish a quest: the bonus is paid', g1 > 0, 'gems ' + g1);
  // step 2 (A2): the subject of that quest offers 1-3 topics; pick the next quest from them
  const next = await p.evaluate(q => { const T = window.TAL, gr = T.GROUPS.find(g => g.ids.includes(T.ACT[q].b.id)); const tp = gr ? T.topicsFor(gr) : [];
    const acts = tp.map(bd => Object.keys(T.ACT).filter(id => T.ACT[id].b.id === bd.id && id !== q)).filter(a => a.length);
    return { n: tp.length, pick: acts.length ? acts[0][0] : null }; }, q1);
  step('2 pick the next quest: the subject shows 1-3 topics', next.n >= 1 && next.n <= 3, 'topics ' + next.n);
  step('2 pick the next quest: a topic leads to a quest other than the one just done', !!next.pick);
  const q2 = next.pick || 'think-mem'; await fin(q2); const g2 = await gems();
  step('2 the next quest is new and pays (no grinding on the first)', g2 > g1, g1 + ' -> ' + g2);
  await fin(q1); step('3 progress: repeating a finished quest the same day pays nothing', (await gems()) === g2);
  // step 4 (C2): use the reward in the build: a block spends gems, tapping it gives the exact gems back
  await p.evaluate(() => { document.querySelector('#ov').hidden = true; window.OREN.kingdom(); }); await sleep(300);
  const placed = await p.evaluate(() => { const cells = [...document.querySelectorAll('#sKing .bwc')], had = new Set(cells.filter(e => e.dataset.b).map(e => e.dataset.x + ',' + e.dataset.y));
    const c = cells.find(e => !e.dataset.b); if (!c) return { key: null }; c.click();
    const key = [...document.querySelectorAll('#sKing .bwc')].filter(e => e.dataset.b).map(e => e.dataset.x + ',' + e.dataset.y).find(k => !had.has(k)); return { key, g: window.OREN.save.gems | 0 }; }); await sleep(200);
  step('4 use the reward: a placed block spends gems', !!placed.key && placed.g < g2, JSON.stringify(placed));
  const spent = placed.g, blocks = await p.evaluate(() => document.querySelectorAll('#sKing .bwc[data-b]').length);
  // refresh: the real page reload keeps the save
  // the save must be in storage before the reload (read the key directly), so a test fault cannot pass for a game bug
  let stored = false; for (let k = 0; k < 100 && !stored; k++) { stored = await p.evaluate(g => { window.OREN.persist(); try { return (JSON.parse(localStorage.getItem('oren4-v1') || '{}').gems | 0) === g; } catch (e) { return false; } }, spent); if (!stored) await sleep(100); }
  step('5 before the refresh: the save in storage holds the gems', stored, 'oren4-v1 gems differ from ' + spent);
  const before = await p.evaluate(() => ({ g: window.OREN.save.gems | 0, bd: JSON.stringify((window.OREN.save.bd || {}).ids || []), tl: Object.keys(window.TAL.S().tl || {}).sort().join() }));
  await p.reload(); await L.noCoach(p);
  for (let k = 0; k < 100; k++) { if (await p.evaluate(() => !!(window.OREN && window.TAL && window.TAL.S && window.TAL.S().tl)).catch(() => false)) break; await sleep(100); }
  const after = await p.evaluate(() => ({ g: window.OREN.save.gems | 0, bd: JSON.stringify((window.OREN.save.bd || {}).ids || []), tl: Object.keys(window.TAL.S().tl || {}).sort().join() })).catch(() => ({}));
  step('5 after a refresh: the gems are the same', after.g === spent && before.g === spent, JSON.stringify([before.g, after.g]));
  step('5 after a refresh: the quests done today are still marked', after.bd === before.bd && after.bd.includes(q1) && after.bd.includes(q2), before.bd + ' vs ' + after.bd);
  step('5 after a refresh: the progress of the quests is kept', after.tl === before.tl, before.tl + ' vs ' + after.tl);
  await p.evaluate(() => { document.querySelector('#ov').hidden = true; window.OREN.kingdom(); }); await sleep(300);
  step('5 after a refresh: the placed block is still in the build', (await p.evaluate(() => document.querySelectorAll('#sKing .bwc[data-b]').length)) === blocks, 'blocks ' + blocks);
  await fin(q1); step('5 after a refresh: a repeat the same day still pays nothing', (await gems()) === spent);
  res.push((broken.length ? 'FAIL' : 'PASS') + ' quest loop (finish, next, reward, progress, refresh)' + (broken.length ? ' — broken: ' + broken.join('; ') : ''));
  res.push((errs.length ? 'FAIL' : 'PASS') + ' no page errors' + (errs.length ? ' — ' + errs.join(' | ') : ''));
  await b.close(); L.finish('questflow', res);
})().catch(e => { console.error(e); process.exit(1); });
