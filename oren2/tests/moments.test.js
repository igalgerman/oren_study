// Daily moments on home: #680 a small daily surprise, #1011 the riddle of the day (moments.js).
// Days are faked with OREN.today (one day = one play day), the clock with Date.now (the evening). Usage: node tests/moments.test.js [desktop|phone]
const L = require('./lib');
const { chromium } = require('playwright'); const sleep = ms => new Promise(r => setTimeout(r, ms));
const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
const NIK = /[ְ-ּ]/, path = require('path');
(async () => {
  const b = await chromium.launch(); const ctx = await b.newContext(L.VIEWPORT);
  await ctx.addInitScript(() => { try { localStorage.clear(); } catch (e) {} window.__fast = true; window.__noFamily = true; });
  const p = await ctx.newPage(); const errs = []; p.on('pageerror', e => errs.push(e.message));
  await p.goto(L.URL); await p.waitForFunction(() => window.TAL && window.TAL.S && window.MOM); await sleep(300);
  await p.evaluate(() => { const O = window.OREN, T = window.TAL; O.save.story.intro = 1; T.S().prof = { an: 'cat', col: '#3a8fc4', love: 'art' }; });
  await L.noCoach(p);
  // fake play days: day(n) = a fixed date; home() draws home on that day
  const day = n => p.evaluate(n => { const d = new Date(2031, 0, 1 + n); const s = d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0'); window.OREN.today = () => s; return s; }, n);
  const home = async () => { await p.evaluate(() => { const ov = document.querySelector('#ov'); ov.hidden = true; ov.innerHTML = ''; window.OREN.showMap(); }); await sleep(250); };
  const said = () => p.evaluate(() => window.__said.slice());
  await p.evaluate(() => { window.__said = []; const O = window.OREN, sy = O.say; O.say = (t, ...a) => { window.__said.push(String(t)); return sy.call(O, t, ...a); }; });

  // ---------- #680 the surprise ----------
  const S = await p.evaluate(() => window.MOM.SURP.map(x => x[1]));
  ok('#680 at least 14 different surprises, kid text with nikud', S.length >= 14 && new Set(S).size === S.length && S.every(t => NIK.test(t)), String(S.length));
  await day(0); await home();
  ok('#680 home: ONE surprise button (a closed box), nothing opens by itself', await p.locator('#sHome .mom-s').count() === 1 && (await p.locator('#sHome .mom-s').textContent()) === '🎁' && await p.evaluate(() => document.querySelector('#ov').hidden));
  const seen = [];
  for (let i = 0; i < S.length + 1; i++) { await day(i); await home(); seen.push(await p.evaluate(() => window.MOM.surprise()[1])); }
  ok('#680 one surprise per play day: the first ' + S.length + ' days give ' + S.length + ' different ones, no repeat in the set', new Set(seen.slice(0, S.length)).size === S.length, seen.slice(0, S.length).map(t => t.slice(0, 8)).join('|'));
  ok('#680 after the whole set it starts again (the set is the cycle)', seen[S.length] === seen[0]);
  await day(5); await home(); const a1 = await p.evaluate(() => window.MOM.surprise()[1]); await home(); const a2 = await p.evaluate(() => window.MOM.surprise()[1]);
  ok('#680 the same play day again (home drawn twice): the same surprise, not a new one', a1 === a2);
  await p.locator('#sHome .mom-s').click(); await sleep(300);
  const o1 = await p.evaluate(() => ({ ov: !document.querySelector('#ov').hidden, tx: (document.querySelector('#ov .momtx') || {}).textContent, em: (document.querySelector('#ov .momem') || {}).textContent, btns: document.querySelectorAll('#ov button').length, said: window.__said.slice(-3) }));
  ok('#680 one tap: the surprise shows (a picture + its line), is spoken, has only a close button', o1.ov && o1.tx === a1 && o1.em && o1.btns === 1 && o1.said.some(t => t.includes(a1)), JSON.stringify(o1));
  if (process.env.HSHOTS) { await p.screenshot({ path: path.join(process.env.HSHOTS, 'surprise-card-' + L.variant + '.png') }); }
  await p.locator('#ov .momx').click(); await sleep(200);
  ok('#680 never blocks play: it closes with one tap, home and the big play button are still there', await p.evaluate(() => document.querySelector('#ov').hidden && !document.querySelector('#sHome').hidden && !!document.querySelector('#sHome .bigbtn.huge')));
  ok('#680 the opened surprise shows its own picture on home', await p.evaluate(() => document.querySelector('#sHome .mom-s').textContent === window.MOM.surprise()[0]));
  if (process.env.HSHOTS) { await p.screenshot({ path: path.join(process.env.HSHOTS, 'home-' + L.variant + '.png') }); }

  // ---------- #1011 the riddle ----------
  const R = await p.evaluate(() => window.MOM.RID.map(r => r.slice()));
  ok('#1011 a fixed list of at least 30 riddles, each with an answer, kid text with nikud', R.length >= 30 && R.every(r => r[0] && r[1] && r[2] && NIK.test(r[0]) && NIK.test(r[1])) && new Set(R.map(r => r[0])).size === R.length, String(R.length));
  ok('#1011 home: ONE riddle button', await p.locator('#sHome .mom-r').count() === 1);
  const rs = [];
  for (let i = 0; i < R.length + 1; i++) { await day(100 + i); await home(); rs.push(await p.evaluate(() => window.MOM.riddleNo())); }
  ok('#1011 one riddle a day, no repeat until all ' + R.length + ' were used, then again', new Set(rs.slice(0, R.length)).size === R.length && rs[R.length] === rs[0], rs.join(','));
  // morning (the page clock starts at 10:00): read aloud, no answer yet
  await day(200); await home(); await p.evaluate(() => { window.__said = []; });
  const ri = await p.evaluate(() => window.MOM.riddleNo());
  await p.locator('#sHome .mom-r').click(); await sleep(300);
  const m1 = await p.evaluate(() => ({ eve: window.MOM.evening(), tx: (document.querySelector('#ov .momtx') || {}).textContent, ans: (document.querySelector('#ov .momans') || {}).textContent, go: document.querySelectorAll('#ov .momgo').length, said: window.__said.slice() }));
  ok('#1011 morning: the riddle is read aloud, the answer is not there (it comes in the evening)', !m1.eve && m1.tx === R[ri][0] && m1.said.some(t => t.includes(R[ri][0])) && m1.go === 0 && !m1.ans.includes(R[ri][1]) && m1.ans.includes('בָּעֶרֶב'), JSON.stringify(m1));
  if (process.env.HSHOTS) { await p.screenshot({ path: path.join(process.env.HSHOTS, 'riddle-morning-' + L.variant + '.png') }); }
  await p.locator('#ov .momx').click(); await sleep(200);
  // evening (fake clock: Date.now moved to 18:00)
  await p.evaluate(() => { const real = Date.now.bind(Date), n = new Date(real()); const t = new Date(n.getFullYear(), n.getMonth(), n.getDate(), 18, 0, 0).getTime(); window.__off = t - real(); Date.now = () => real() + window.__off; });
  await p.evaluate(() => { window.__said = []; }); await home();
  await p.locator('#sHome .mom-r').click(); await sleep(300);
  const e1 = await p.evaluate(() => ({ eve: window.MOM.evening(), go: document.querySelectorAll('#ov .momgo').length, ans: (document.querySelector('#ov .momans') || {}).textContent, said: window.__said.slice() }));
  ok('#1011 evening: the riddle is read, and one button shows the answer (not shown yet)', e1.eve && e1.go === 1 && !e1.ans.includes(R[ri][1]) && e1.said.some(t => t.includes(R[ri][0])), JSON.stringify(e1));
  await p.locator('#ov .momgo').click(); await sleep(300);
  const e2 = await p.evaluate(() => ({ ans: (document.querySelector('#ov .momans') || {}).textContent, em: (document.querySelector('#ov .momem') || {}).textContent, said: window.__said.slice(-2), saved: window.OREN.save.mom.r.a, btns: [...document.querySelectorAll('#ov button')].map(x => x.className) }));
  ok('#1011 evening: the answer is shown and spoken, no score or stars, only the close button is left', e2.ans.includes(R[ri][1]) && e2.em === R[ri][2] && e2.said.some(t => t.includes(R[ri][1])) && e2.saved === 1 && e2.btns.length === 1 && e2.btns[0] === 'momx', JSON.stringify(e2));
  if (process.env.HSHOTS) { await p.screenshot({ path: path.join(process.env.HSHOTS, 'riddle-evening-' + L.variant + '.png') }); }
  await p.locator('#ov .momx').click(); await sleep(200);
  await p.locator('#sHome .mom-r').click(); await sleep(300);
  ok('#1011 evening, opened again: the answer is already there', await p.evaluate(() => (document.querySelector('#ov .momans') || {}).textContent.includes(window.MOM.RID[window.MOM.riddleNo()][1])));
  await p.locator('#ov .momx').click(); await sleep(200);
  ok('#1011 never blocks play: closes with one tap, the big play button works', await p.evaluate(() => document.querySelector('#ov').hidden && !!document.querySelector('#sHome .bigbtn.huge')));

  // ---------- both: voice (pregen), old saves ----------
  const all = await p.evaluate(() => { const T = window.TAL, list = new Set(T.choiceList()); return { miss: window.MOM.says().filter(t => !list.has(T.spk(t))), n: window.MOM.says().length }; });
  ok('every line of both is in the pre-generated voice list', all.n > 60 && !all.miss.length, all.miss.slice(0, 3).join(' | '));
  const bad = await p.evaluate(async () => { const O = window.OREN, out = []; for (const v of [undefined, 'x', [], null, { s: 5 }, { s: { n: -3, d: 7 }, r: [] }, { s: { n: 2.5 }, r: { n: 'a' } }]) {
    try { if (v === undefined) delete O.save.mom; else O.save.mom = v; O.showMap(); await new Promise(r => setTimeout(r, 60)); const m = O.save.mom, s = window.MOM.surprise(), r = window.MOM.riddleNo(); out.push(Array.isArray(s) && r >= 0 && m.s.n >= 1 && m.r.n >= 1); } catch (e) { out.push(String(e)); } } return out; });
  ok('an old or broken save is a fresh start, no crash', bad.every(x => x === true), JSON.stringify(bad));
  ok('no horizontal overflow', await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
  ok('no page errors', !errs.length, errs.join(' | '));
  await b.close(); L.finish('moments-' + L.variant, res);
})().catch(e => { console.error(e); process.exit(1); });
