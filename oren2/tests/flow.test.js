// #2387 packet 1/5 (flow and feedback), synthetic profile only: 1 exact resume, 2 the 3-minute choice, 3 one-tap return, 4 control states,
// 5 end card, 6 resume a creation from the album without overwriting the original. Desktop and phone via the shared viewport (run.sh suite arg).
const L = require('./lib'); const W = require('./walk');
const { chromium } = require('playwright'); const sleep = L.sleep;
const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
const NIK = /[ְ-ׇ]/;
(async () => {
  const b = await chromium.launch(); const errs = [];
  const ctx = await b.newContext(L.VIEWPORT);
  await ctx.addInitScript(() => { window.__fast = true; window.__noFamily = true; window.__moments = false; });
  const p = await ctx.newPage(); p.on('pageerror', e => errs.push(e.message)); await p.goto(L.URL); await L.noCoach(p);
  await p.evaluate(() => { const O = window.OREN, T = window.TAL; O.save.story.intro = 1; T.S().prof = { an: 'cat', col: '#3a8fc4', love: 'art' }; T.S().set.noTrio = 1; O.persist(); });
  const home = async () => { await p.evaluate(() => { document.querySelector('#ov').hidden = true; window.OREN.showMap(); }); await sleep(300); };

  // 1. exact resume: a reload in the middle of a math level lands on the same level and the same question
  await p.evaluate(() => { const O = window.OREN; const lv = O.ALLLV.find(x => x.type === 'chal'); O.save.story[lv.w.id + '-in'] = 1; O.persist(); O.startLevel(lv); }); await sleep(500);
  const at = () => p.evaluate(() => { const P = window.__oren4.play; return P ? { id: P.lv.id, i: P.i, k: window.__oren4.qkey(P.qs[P.i]) } : null; });
  for (let n = 0; n < 2; n++) { await sleep(500); const a = await p.evaluate(() => { const P = window.__oren4.play; if (P.choice) { P.choice.row.children[P.choice.ans].click(); return null; } return (P.boxes || []).filter(x => !x.done).map(x => String(x.ans)); });
    if (a) { for (const v of a) await p.keyboard.type(v); await p.keyboard.press('Enter'); } await sleep(1200); }
  const m0 = await at();
  await p.reload(); await L.noCoach(p); await p.click('#btnStart'); await sleep(900);
  const m1 = await at();
  ok('1 exact resume: the same level and the same question after a reload', !!m0 && m0.i === 2 && !!m1 && m1.id === m0.id && m1.i === m0.i && m1.k === m0.k, JSON.stringify({ m0, m1 }));

  // 2. the 3-minute choice: one short mission, no timer, no lock; finishing/leaving comes back to the free choice
  await p.evaluate(() => { window.TAL.dailyEnsure().f2 = 1; }); await home();
  await p.locator('#sHome .dmore').click(); await sleep(300);
  const has3 = await p.evaluate(() => !!document.querySelector('#sTal [data-act="o:three"]'));
  ok('2 "three minutes" is one of the free choices', has3);
  const lab = await p.evaluate(() => (document.querySelector('#sTal [data-act="o:three"] span') || {}).textContent || '');
  ok('2 its label has nikud', NIK.test(lab), lab);
  const days0 = await p.evaluate(() => JSON.stringify(window.TAL.dailyEnsure().t));
  await p.locator('#sTal [data-act="o:three"]').click(); await sleep(600);
  const t3 = await p.evaluate(() => ({ id: window.__three || null, same: JSON.stringify(window.TAL.dailyEnsure().t), lock: !!document.querySelector('.tlock,.hlock'), timer: !!document.querySelector('#sTal .tmr,#sTal [data-timer]'), shown: !document.querySelector('#sTal').hidden || !document.querySelector('#sPlay').hidden }));
  ok('2 it starts one mission outside the path, with no timer and no lock', !!t3.id && t3.same === days0 && !t3.lock && !t3.timer && t3.shown, JSON.stringify(t3));

  // 3. one tap back to the next daily step from free play
  await home(); await p.evaluate(() => { window.TAL.dailyEnsure().f2 = 1; }); await p.locator('#sHome .dmore').click(); await sleep(300);
  const rb = await p.locator('#sTal [data-act="o:return"]').count();
  ok('3 free play has ONE return button', rb === 1);
  const nx = await p.evaluate(() => { const d = window.TAL.dailyEnsure(); return d.done.findIndex(x => !x); });
  await p.evaluate(() => { window.__steps = []; });
  await p.locator('#sTal [data-act="o:return"]').click(); await sleep(700);
  // #6139 a step may open another screen (math: #sLearn / #sPlay) and leave the old list in the hidden #sTal, so ask what SHOWS, not what is in the page
  const nowOn = () => p.evaluate(() => { const d = window.TAL.dailyEnsure(), vis = [...document.querySelectorAll('.screen:not([hidden])')].map(x => x.id), dall = document.querySelector('#sTal .dall');
    return { dall: !!dall && vis.includes('sTal') && dall.getBoundingClientRect().width > 0, home: vis.includes('sHome'), vis, step: d.t[d.done.findIndex(x => !x)] || null }; });
  const started = a => !a.dall && !a.home && a.vis.length > 0 && !!a.step;
  const left = await nowOn();
  ok('3 one tap leaves the free choice and starts the next daily step (' + nx + ')', started(left), JSON.stringify(left));
  // #6139 the same with math as the next step (the topic is picked at random, so the check above meets it only sometimes)
  await home(); const day = await p.evaluate(() => { const d = window.TAL.dailyEnsure(), o = JSON.stringify(d); d.t = ['math']; d.done = [0]; d.bs = 0; window.TAL.otherDay(); return o; }); await sleep(300);
  await p.locator('#sTal [data-act="o:return"]').click(); await sleep(700);
  const leftM = await nowOn();
  ok('3 one tap starts the next daily step when it is math', started(leftM) && !leftM.vis.includes('sTal'), JSON.stringify(leftM));
  await home(); await p.evaluate(o => { window.TAL.S().daily = JSON.parse(o); window.OREN.persist(); }, day);

  // 4. every ambiguous control shows a state (walk home, free choice, arcade, hub)
  const SC = { home: () => window.OREN.showMap(), other: () => window.TAL.otherDay(), arcade: () => window.TAL_arcade(window.OREN.showMap), hub: () => window.TAL.openHub() };
  const w4 = await W.walkScreens(Object.keys(SC), async id => { await p.evaluate(f => { document.querySelector('#ov').hidden = true; (new Function('return ' + f))()(); }, SC[id].toString()); await sleep(300); },
    async id => p.evaluate(() => { const els = [...document.querySelectorAll('.screen:not([hidden]) .dcard,.screen:not([hidden]) .door,.screen:not([hidden]) .dmore,.screen:not([hidden]) .bigbtn,.screen:not([hidden]) .cab,.screen:not([hidden]) .gdoor')].filter(e => e.getBoundingClientRect().width > 0); if (!els.length) return 'no control found';
      const bad = els.filter(e => { e.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true })); return !e.dataset.state; }).map(e => (e.dataset.act || e.className)); return bad.length ? 'no state: ' + bad.join('|') : true; }));
  res.push(W.walkLine('every ambiguous control shows a tapped state', w4));
  await home();
  const na = await p.evaluate(() => { const e = document.createElement('button'); e.className = 'dcard lockb'; document.querySelector('#sHome').appendChild(e); e.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true })); const r = e.dataset.state; e.remove(); return r; });
  ok('4 a locked control shows "not available"', na === 'na', na);
  await home(); await p.evaluate(() => { const e = document.createElement('button'); e.className = 'bigbtn'; document.querySelector('#sHome').appendChild(e); e.dispatchEvent(new MouseEvent('click', { bubbles: true })); window.__ld = e.dataset.state; e.remove(); });
  ok('4 a tapped big button shows "loading" until the next screen', await p.evaluate(() => window.__ld === 'loading'));

  // 5. end card: one skill, one next action
  const card = () => p.evaluate(() => ({ sk: document.querySelectorAll('#ov .rskill').length, txt: (document.querySelector('#ov .rskill') || {}).textContent || '', next: document.querySelectorAll('#ov .bigbtn[data-act="next"]').length }));
  await home(); await p.evaluate(() => { const T = window.TAL; const id = T.dailyPool()[0]; window.__j = T.actName(id); T.S().last = { id, d: window.OREN.today() }; T.record(id, 2); T.result({ title: 'כָּל הַכָּבוֹד!', stars: 2, back: () => {} }); }); await sleep(300);
  const ec = await card(); const nm = await p.evaluate(() => window.__j);
  ok('5 end card: the skill just played (with nikud) and one next action', ec.sk === 1 && NIK.test(ec.txt) && ec.txt.includes(nm) && ec.next === 1, JSON.stringify(ec));
  // a result that is not a recorded mission (arcade game) after another mission: no stale skill line
  await p.evaluate(() => { document.querySelector('#ov').hidden = true; window.TAL.result({ title: 'כָּל הַכָּבוֹד!', stars: 1, back: () => {} }); }); await sleep(200);
  const ea = await card();
  ok('5 end card after a non-mission result (arcade): no skill line, still one next action', ea.sk === 0 && ea.next === 1, JSON.stringify(ea));
  await p.evaluate(() => { document.querySelector('#ov').hidden = true; window.TAL.record('arc-test', 1); window.TAL.result({ title: 'x', back: () => {} }); }); await sleep(200);
  ok('5 end card after an id outside the missions: no skill line', (await card()).sk === 0);

  // 6. resume a creation from the album: saving makes a copy, the original is unchanged (also with a full album)
  await p.evaluate(() => { document.querySelector('#ov').hidden = true; window.TAL_invent(window.OREN.showMap); }); await sleep(400);
  const ids = await p.evaluate(() => window.__invent.PARTS.map(x => x.id));
  const mk = async (a, c) => { await p.evaluate(([a, c]) => { window.__invent.add(a); window.__invent.add(c); }, [a, c]); await sleep(50); };
  await p.evaluate(() => { window.TAL.S().inv = { list: [] }; });
  for (let i = 0; i < 8; i++) await mk(ids[i], ids[(i + 1) % 8]);
  const first = await p.evaluate(() => window.__invent.saved[0].join());
  await p.evaluate(() => window.OREN.persist());
  await p.evaluate(() => { document.querySelector('#ov').hidden = true; window.TAL_invent(window.OREN.showMap); }); await sleep(400);
  await p.locator('.iv-saved .iv-mini').last().click(); await sleep(200);       // the oldest is the last one shown
  await p.evaluate(id => window.__invent.add(id), ids[7]); await sleep(100);
  const after = await p.evaluate(() => window.__invent.saved.map(a => a.join()));
  ok('6 a resumed creature changed and saved: the original is unchanged, a copy is added, the album stays at 8', after.includes(first) && after.length === 8 && new Set(after).size === 8, JSON.stringify({ first, after }));

  ok('no page errors', errs.length === 0, errs.join(' | '));
  await b.close();
  L.finish('flow', res);
})().catch(e => { res.forEach(r => console.log(r)); console.log('FAIL crashed — ' + e.message); console.log('RESULT flow 0 1'); process.exitCode = 1; });
