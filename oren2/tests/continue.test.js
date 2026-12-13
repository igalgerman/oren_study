// clock-ok: (#3181) the "next day" step moves the page clock forward by whole days from the real clock; no calendar day is assumed
// #3181 (quest A4 of #3175): at a quest end the kid continues the topic or changes it; the progress already made is kept either way.
// Cases: refresh in the middle, change topic, next day, two devices (family sync merge). No lost step, no doubled step. Synthetic fixtures only (#786).
const L = require('./lib'); const { chromium } = require('playwright'); const sleep = L.sleep;
(async () => {
  const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
  const b = await chromium.launch(); const errs = [];
  // the page clock can be moved by whole days (sessionStorage 'shift' survives a reload); nothing is cleared by a script, so a reload keeps the save
  const init = () => { window.__fast = true; window.__noFamily = true; window.__moments = false;
    const R = Date, sh = () => { try { return (+sessionStorage.getItem('shift') || 0) * 864e5; } catch (e) { return 0; } };
    window.Date = class extends R { constructor(...a) { if (a.length) super(...a); else super(R.now() + sh()); } static now() { return R.now() + sh(); } }; };
  const open = async (viewport) => { const ctx = await b.newContext(viewport || L.VIEWPORT); await ctx.addInitScript(init);
    const p = await ctx.newPage(); p.on('pageerror', e => errs.push(e.message)); p.on('dialog', d => d.dismiss()); await p.goto(L.URL); await L.noCoach(p);
    await p.evaluate(() => { const O = window.OREN, T = window.TAL; O.save.story.intro = 1; T.S().prof = { an: 'cat', col: '#3a8fc4', love: 'art' }; T.S().set.noTrio = 1; O.persist(); });
    return p; };
  const ready = async p => { for (let k = 0; k < 100; k++) { if (await p.evaluate(() => !!(window.OREN && window.TAL && window.TAL.S && window.TAL.S().tl)).catch(() => false)) break; await sleep(100); } };
  // a started mission finishes at once (the real result card, the real "continue" button); its id is written down
  const stub = p => p.evaluate(() => { const T = window.TAL; window.__ran = window.__ran || []; Object.keys(T.ACT).forEach(id => { T.ACT[id].run = function (back, again) { window.__ran.push(id); T.finishAct(id, 0, 1, 0, back, again); }; }); const os = T.openStories; T.openStories = (back, step) => { if (step && T.ACT[step]) T.ACT[step].run(back); else os(back, step); };   /* #3396 a story step opens the shelf: the stub counts it as run */ });
  const vis = (p, sel) => p.evaluate(sel => [...document.querySelectorAll(sel)].some(e => e.offsetParent !== null && e.getBoundingClientRect().width > 0), sel);
  const tap = async (p, sel) => { if (!await vis(p, sel)) throw new Error('no visible ' + sel); await p.evaluate(sel => [...document.querySelectorAll(sel)].find(e => e.offsetParent !== null).click(), sel); await sleep(350); };
  const more = async p => { await p.evaluate(() => { document.querySelector("#ov").hidden = true; window.TAL.dailyEnsure().f2 = 1; window.OREN.showMap(); }); await sleep(300); await tap(p, '#sHome [data-act="more"]'); };
  // a topic tile of the "something else" screen: a group door when there is one, then the first topic that is not the one to avoid
  const pickTopic = async (p, not) => { await more(p); const doors = await p.evaluate(() => [...document.querySelectorAll('#sTal [data-act^="o:g:"]')].map(e => e.dataset.act));
    for (const d of doors) { await more(p); await tap(p, '#sTal [data-act="' + d + '"]');
      const tiles = await p.evaluate(() => [...document.querySelectorAll('#sTal [data-act^="o:b:"]')].map(e => e.dataset.act));
      const t = tiles.find(x => x !== 'o:b:' + not); if (t) { await tap(p, '#sTal [data-act="' + t + '"]'); return t.slice(2); }
      // a door with one building starts it at once: that building is the topic
      const r = await p.evaluate(() => window.__ran.slice(-1)[0]); const bid = r && await p.evaluate(r => window.TAL.ACT[r].b.id, r);
      if (bid && bid !== not && await p.evaluate(() => !document.querySelector('#sTal [data-act^="o:b:"]'))) return 'b:' + bid; }
    return null; };
  const snap = p => p.evaluate(() => { const T = window.TAL, d = T.S().daily || {}; return { ch: d.ch, t: (d.t || []).slice(), done: (d.done || []).slice(), tl: JSON.stringify(Object.keys(T.S().tl || {}).sort().map(k => [k, T.S().tl[k].n, T.S().tl[k].s])), gems: window.OREN.save.gems | 0, bd: ((window.OREN.save.bd || {}).ids || []).slice().sort().join() }; });
  const dup = a => a.filter((x, i) => x !== 'math' && a.indexOf(x) !== i);
  const cont = async p => { const had = await vis(p, '#ov [data-act="next"]'); if (had) await tap(p, '#ov [data-act="next"]'); return had; };

  // ---- 1. continue the topic: the chosen topic and its steps; one finished step is kept, the next one is a different mission
  const A = await open(); await stub(A);
  const t1 = await pickTopic(A, null);
  ok('fixture: a topic can be picked from the "something else" screen', !!t1, String(t1));
  await sleep(400);
  const s1 = await snap(A); const first = (await A.evaluate(() => window.__ran.slice()))[0];
  ok('the picked topic is the chosen topic of the path', s1.ch === t1, JSON.stringify([s1.ch, t1]));
  ok('the first step of the topic ended with its result card and one continue button', await vis(A, '#ov [data-act="next"]') && !!first);
  const done1 = s1.done.filter(x => x === 1).length;
  ok('the finished step is marked done once', done1 === 1 && s1.bd.includes(first), JSON.stringify(s1.done));
  await cont(A); await sleep(500);
  // #678 after a mission the game may offer two next missions to choose from: the kid taps one (still one main action per screen)
  if (await vis(A, '#sTal [data-act^="nx:"]')) await tap(A, '#sTal [data-act^="nx:"]'); await sleep(400);
  const s2 = await snap(A); const ran2 = await A.evaluate(() => window.__ran.slice());
  ok('continue: the next step is another mission, the first one is not run again', ran2.length >= 2 && ran2[1] !== first, ran2.join());
  ok('continue: the topic stays chosen and the progress only grows', s2.ch === t1 && s2.done.filter(x => x === 1).length >= done1 && s2.gems >= s1.gems, JSON.stringify([s2.ch, s2.done, s1.gems, s2.gems]));
  ok('continue: no step doubled in the path', dup(s2.t).length === 0, s2.t.join());

  // ---- 2. refresh in the middle: everything is in storage, the topic and the done steps come back the same
  let stored = false; for (let k = 0; k < 100 && !stored; k++) { stored = await A.evaluate(g => { window.OREN.persist(); try { return (JSON.parse(localStorage.getItem('oren4-v1') || '{}').gems | 0) === g; } catch (e) { return false; } }, (await snap(A)).gems); if (!stored) await sleep(100); }
  const pre = await snap(A); await A.reload(); await L.noCoach(A); await ready(A); const post = await snap(A);
  ok('refresh in the middle: the chosen topic is kept', post.ch === pre.ch && post.ch === t1, JSON.stringify([pre.ch, post.ch]));
  ok('refresh in the middle: no step lost or doubled (same path, same done marks)', JSON.stringify([post.t, post.done]) === JSON.stringify([pre.t, pre.done]) && dup(post.t).length === 0, JSON.stringify([pre.done, post.done]));
  ok('refresh in the middle: gems, quest progress and the quests done today are kept', post.gems === pre.gems && post.tl === pre.tl && post.bd === pre.bd, JSON.stringify([pre.gems, post.gems]));

  // ---- 3. change the topic at a quest end: the progress made stays, the new topic is the chosen one, nothing doubled
  await stub(A);
  const t2 = await pickTopic(A, t1); await sleep(400);
  ok('fixture: a second topic exists', !!t2 && t2 !== t1, String(t2));
  const s3 = await snap(A);
  ok('change topic: the new topic is the chosen one', s3.ch === t2, JSON.stringify([s3.ch, t2]));
  ok('change topic: the steps already done stay done (none lost)', pre.done.every((x, i) => !x || s3.t.includes(pre.t[i])) && pre.bd.split(',').every(x => !x || s3.bd.includes(x)), pre.bd + ' vs ' + s3.bd);
  ok('change topic: gems and quest progress only grow', s3.gems >= pre.gems && JSON.parse(s3.tl).length >= JSON.parse(pre.tl).length, JSON.stringify([pre.gems, s3.gems]));
  ok('change topic: no step doubled in the path', dup(s3.t).length === 0, s3.t.join());

  // ---- 4. next day: yesterday's progress is kept (quests done, quest stars, gems); the new day starts its own path
  let st = false; for (let k = 0; k < 100 && !st; k++) { st = await A.evaluate(g => { window.OREN.persist(); try { return (JSON.parse(localStorage.getItem('oren4-v1') || '{}').gems | 0) === g; } catch (e) { return false; } }, (await snap(A)).gems); if (!st) await sleep(100); }
  const eve = await snap(A);
  await A.evaluate(() => sessionStorage.setItem('shift', '1')); await A.reload(); await L.noCoach(A); await ready(A);
  const morn = await snap(A);
  ok('next day: the quest progress and gems of yesterday are kept', morn.tl === eve.tl && morn.gems >= eve.gems, JSON.stringify([eve.gems, morn.gems]));
  const dn = await A.evaluate(() => { const d = window.TAL.dailyEnsure(); return { t: d.t.slice(), done: d.done.slice() }; });
  ok('next day: a fresh path starts, no step of yesterday is marked done again', !dn.done.some(x => x === 1) && dup(dn.t).length === 0, JSON.stringify(dn.done));
  await A.evaluate(() => sessionStorage.removeItem('shift'));

  // ---- 5. two devices (family sync): device B merges the copy of device A and keeps playing; A merges B back
  const A2 = await open(); await stub(A2); const B = await open({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true }); await stub(B);
  const tp = await pickTopic(A2, null); await sleep(400);
  const copyA = await A2.evaluate(() => { window.OREN.persist(); return JSON.parse(JSON.stringify(window.OREN.save)); }); const sa = await snap(A2);
  await B.evaluate(c => { window.OREN.mergeIn(c); window.OREN.persist(); }, copyA);
  const sb = await snap(B);
  ok('two devices: B gets the chosen topic and the done steps of A', sb.ch === sa.ch && sb.ch === tp && sb.done.filter(x => x === 1).length === sa.done.filter(x => x === 1).length, JSON.stringify([sa.ch, sb.ch, sa.done, sb.done]));
  ok('two devices: B keeps the path of A, nothing doubled', JSON.stringify(sb.t) === JSON.stringify(sa.t) && dup(sb.t).length === 0, sb.t.join());
  // B plays the next step of the path, then A merges B back
  await B.evaluate(() => { document.querySelector('#ov').hidden = true; const T = window.TAL, d = T.dailyEnsure(), k = d.done.findIndex(x => !x); if (k >= 0 && d.t[k] !== 'math' && T.ACT[d.t[k]]) T.finishAct(d.t[k], 0, 1, 0, () => {}); });
  await sleep(300);
  const copyB = await B.evaluate(() => { window.OREN.persist(); return JSON.parse(JSON.stringify(window.OREN.save)); }); const sb2 = await snap(B);
  await A2.evaluate(c => { window.OREN.mergeIn(c); window.OREN.persist(); }, copyB);
  const sa2 = await snap(A2);
  ok('two devices: the step B played is done on A too (no step lost)', sb2.done.filter(x => x === 1).length > sb.done.filter(x => x === 1).length && sa2.done.filter(x => x === 1).length >= sb2.done.filter(x => x === 1).length, JSON.stringify([sb2.done, sa2.done]));
  ok('two devices: the topic is still the chosen one and no step is doubled on A', sa2.ch === tp && dup(sa2.t).length === 0, JSON.stringify([sa2.ch, sa2.t]));
  // both devices play a different step of the same path while apart (A offline, B offline), then each merges the other: both steps stay done, none doubled
  const play = (p, i) => p.evaluate(i => { document.querySelector('#ov').hidden = true; const T = window.TAL, d = T.dailyEnsure(), open = d.t.map((x, k) => [x, k]).filter(([x, k]) => !d.done[k] && x !== 'math' && T.ACT[x]); const [id] = open[i] || []; if (id) T.finishAct(id, 0, 1, 0, () => {}); return id || null; }, i);
  const ida = await play(A2, 0), idb = await play(B, 1); await sleep(300);
  const cA = await A2.evaluate(() => { window.OREN.persist(); return JSON.parse(JSON.stringify(window.OREN.save)); }), cB = await B.evaluate(() => { window.OREN.persist(); return JSON.parse(JSON.stringify(window.OREN.save)); });
  await A2.evaluate(c => window.OREN.mergeIn(c), cB); await B.evaluate(c => window.OREN.mergeIn(c), cA);
  const fa = await snap(A2), fb = await snap(B), doneIds = s => s.t.filter((x, k) => s.done[k] === 1).sort().join();
  ok('fixture: the two devices played two different steps', !!ida && !!idb && ida !== idb, ida + ' / ' + idb);
  ok('two devices playing apart: both steps are done on both devices, none lost', [ida, idb].every(x => doneIds(fa).split(',').includes(x) && doneIds(fb).split(',').includes(x)), doneIds(fa) + ' | ' + doneIds(fb));
  ok('two devices playing apart: no step doubled, the topic is the same on both', dup(fa.t).length === 0 && dup(fb.t).length === 0 && fa.ch === fb.ch, JSON.stringify([fa.ch, fb.ch]));
  ok('two devices: a merge twice changes nothing (nothing doubled)', await (async () => { await A2.evaluate(c => window.OREN.mergeIn(c), cB); await A2.evaluate(c => window.OREN.mergeIn(c), cA); const s = await snap(A2); return JSON.stringify([s.t, s.done, s.gems, s.tl]) === JSON.stringify([fa.t, fa.done, fa.gems, fa.tl]); })());

  ok('no page errors', !errs.length, errs.join(' | '));
  await b.close(); L.finish('continue', res);
})().catch(e => { console.error(e); process.exit(1); });
