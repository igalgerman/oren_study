// #3198: typing workshop: typing a key / word / short sentence (the #3187 ladder) repairs an object. Accuracy matters, speed does not.
// Synthetic fixtures only; no typed text is stored (#3176 rule).
const L = require('./lib');
const { chromium } = require('playwright'); const sleep = ms => new Promise(r => setTimeout(r, ms));
const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
(async () => {
  const b = await chromium.launch(); const ctx = await b.newContext(L.VIEWPORT);
  await ctx.addInitScript(() => { try { localStorage.clear(); } catch (e) {} window.__fast = true; window.__noFamily = true; });
  const p = await ctx.newPage(); const errs = []; p.on('pageerror', e => errs.push(e.message));
  await p.goto(L.URL); await L.noCoach(p);
  await p.evaluate(() => { const O = window.OREN; O.save.story.intro = 1; window.TAL.S().prof = { an: 'cat', col: '#3a8fc4', love: 'art' }; O.save.set = Object.assign(O.save.set || {}, { brk: 0, hide: {} }); });
  const key = c => p.evaluate(c => document.dispatchEvent(new KeyboardEvent('keydown', { key: c, code: c.length > 1 || c === ' ' ? ({ ' ': 'Space', Enter: 'Enter', Backspace: 'Backspace' })[c] : '', bubbles: true, cancelable: true })), c);
  const open = async step => { // step = ladder level index the workshop uses
    await p.evaluate(step => { const T = window.TAL; T.S().typ.c = {}; for (let k = 0; k < step; k++) T.S().typ.c[k] = 2; document.querySelector('#ov').hidden = true; T.ACT['type-workshop'].run(window.OREN.showMap); }, step);
    await sleep(150); };
  const st = () => p.evaluate(() => ({ i: window.__shop.i, n: window.__shop.seq.length, fixed: document.querySelectorAll('#sTal .wpart.fixed').length, parts: document.querySelectorAll('#sTal .wpart').length }));
  // the cut: words steps give whole words only; the sentence step is one whole sentence
  const cuts = await p.evaluate(() => { const T = window.TAL.TYPE; const out = []; for (let k = 0; k < 30; k++) T.COURSE.forEach((L, n) => { if (L.k !== 'words') return; const s = T.shopLevel(n).seq.join(''); out.push({ n, s, last: L.mk1 ? 1 : 0, last3: n === T.COURSE.length - 1 }); }); return { out, whole: T.COURSE.map((L, n) => L.k === 'words' ? n : -1).filter(x => x >= 0) }; });
  const bad = cuts.out.filter(o => /^ | $|  /.test(o.s) || o.s.length > 22 || o.s.length < 2);
  ok('words steps: sequences are whole words (no stray spaces, never longer than a short sentence)', bad.length === 0, JSON.stringify(bad.slice(0, 2)));
  const WL = await p.evaluate(() => window.TAL.TYPE.WL);
  const wordsStep = cuts.out.filter(o => o.n === cuts.whole[0]); const notWord = wordsStep.filter(o => o.s.length > 12 || !o.s.split(' ').every(w => WL.includes(w)));
  ok('the plain words step ends on a whole word: at most 12 letters, every word is in the word list', wordsStep.length > 0 && notWord.length === 0, JSON.stringify(notWord.slice(0, 2)));
  const plainName = require('../kidname.json').tokens.KID_NAME.dummy; // the build fills the dummy name in tests
  const nameStep = cuts.out.filter(o => o.n === cuts.whole[1]);
  ok('the name step is the plain name, once and whole', nameStep.length > 0 && nameStep.every(o => o.s === plainName), JSON.stringify(nameStep[0]));
  const sentStep = await p.evaluate(() => { const T = window.TAL.TYPE; const n = T.COURSE.length - 1; const bank = new Set(); (window.TAL.STORIES || []).forEach(st => (st.s || []).forEach(l => { if (typeof l === 'string') bank.add(l.replace(/[\u0591-\u05C7]/g, '').replace(/[^א-ת ]/g, ' ').replace(/\s+/g, ' ').trim()); })); ['הכלב רץ בגן', 'אני אוהב ספרים', 'השמש עולה בבוקר'].forEach(x => bank.add(x)); const r = []; for (let k = 0; k < 40; k++) r.push(T.shopLevel(n).seq.join('')); return { r, inBank: r.every(x => bank.has(x)) }; });
  ok('the sentence step is exactly one whole sentence', sentStep.inBank, sentStep.r.find(x => true));
  const exists = await p.evaluate(() => !!window.TAL.ACT['type-workshop']); ok('the workshop is an act of the typing tower', exists);
  await open(8); // the words step of the ladder
  const s0 = await st(); ok('a broken object with pieces, none fixed yet', s0.parts >= 3 && s0.fixed === 0, JSON.stringify(s0));
  // inaccurate: wrong keys never fix a piece and cost nothing (same key stays)
  for (let w = 0; w < 6; w++) { const cur = await p.evaluate(() => window.__shop.cur); await key(cur === 'ש' ? 'ד' : 'ש'); }
  const s1 = await st(); ok('wrong keys fix nothing and the step stays (gentle retry)', s1.i === 0 && s1.fixed === 0);
  // type the rest accurately: too many wrong keys, so nothing is mended and nothing is lost
  const before = await p.evaluate(() => JSON.stringify({ g: window.OREN.save.gems | 0, tl: window.TAL.S().tl['type-workshop'] || null, c: window.TAL.S().typ.c }));
  const seqLen = s1.n; for (let k = 0; k < seqLen - 1; k++) { const c = await p.evaluate(() => window.__shop.cur); await key(c); await sleep(30); }
  // the last key and the 'again' screen in one step (the retry delay is short in fast mode)
  const r1 = await p.evaluate(() => { const W = window.__shop; W.old = 1; const c = W.cur; document.dispatchEvent(new KeyboardEvent('keydown', { key: c, code: c === ' ' ? 'Space' : '', bubbles: true, cancelable: true }));
    return { txt: document.querySelector('#sTal').innerText, fixed: W.fixed, parts: document.querySelectorAll('#sTal .wpart.fixed').length, now: JSON.stringify({ g: window.OREN.save.gems | 0, tl: window.TAL.S().tl['type-workshop'] || null, c: window.TAL.S().typ.c }) }; });
  ok('too many wrong keys: the kite is not mended, the gentle "again" line shows, no accuracy card', r1.fixed === false && r1.parts === 0 && r1.txt.includes('נְנַסֶּה עוֹד פַּעַם') && !/דִּיּוּק/.test(r1.txt), JSON.stringify(r1));
  ok('too many wrong keys: no penalty (gems, workshop stars and ladder progress unchanged)', r1.now === before, before + ' -> ' + r1.now);
  await sleep(400);
  const r1b = await p.evaluate(() => ({ old: window.__shop.old, i: window.__shop.i, fixed: window.__shop.fixed, parts: document.querySelectorAll('#sTal .wpart.fixed').length, cur: !!document.querySelector('#sTal .tc.cur') }));
  ok('after the retry delay a fresh try starts: a new try at the first key, kite unmended', r1b.old === undefined && r1b.i === 0 && r1b.fixed === false && r1b.parts === 0 && r1b.cur, JSON.stringify(r1b));
  // one slip is allowed on short steps: the 5 big keys step and the name step still mend the kite
  for (const step of [0, cuts.whole[1]]) {
    await open(step); const sn = (await st()).n; const slack = await p.evaluate(n => window.TAL.TYPE.shopSlack(n), sn);
    const c0 = await p.evaluate(() => window.__shop.cur); await key(c0 === 'ש' ? 'ד' : 'ש');
    for (let k = 0; k < sn; k++) { const c = await p.evaluate(() => window.__shop.cur); await key(c); await sleep(30); }
    await sleep(200);
    const rs = await p.evaluate(() => window.__shop.fixed);
    ok('one wrong key on a short step (step ' + step + ', ' + sn + ' keys) still mends the kite', slack >= 1 && rs === true, JSON.stringify({ sn, slack, rs }));
    await p.evaluate(() => { document.querySelector('#ov').hidden = true; });
  }
  // accurate: repaired
  await open(8); const n2 = (await st()).n;
  for (let k = 0; k < n2; k++) { const c = await p.evaluate(() => window.__shop.cur); await key(c); await sleep(150); }
  await sleep(300);
  const r2 = await p.evaluate(() => ({ fixed: window.__shop.fixed, txt: document.body.innerText }));
  ok('accurate typing repairs the object', r2.fixed === true);
  ok('no speed shown', !/WPM|בְּדַקָּה|בדקה/.test(r2.txt));
  const leak = await p.evaluate(() => { const q = window.__shop.seq.join(''); const j = JSON.stringify(window.OREN.save); return q.length > 3 && j.includes(q); });
  ok('no typed text stored: the typed sequence is not in the save', !leak);
  // #6550 the whole keyboard is on the screen, without scrolling, on a short desktop window and on a phone
  for (const [width, height] of [[1366, 768], [390, 844]]) {
    await p.setViewportSize({ width, height }); await open(8);
    const v = await p.evaluate(() => { const keys = [...document.querySelectorAll('#sTal .kk')]; return { n: keys.length, h: innerHeight, bottom: Math.round(Math.max(...[...document.querySelectorAll('#sTal .kb')].map(e => e.getBoundingClientRect().bottom))) }; });
    ok('#6550 ' + width + 'x' + height + ': every keyboard row is above the screen edge', v.n > 25 && v.bottom <= v.h, JSON.stringify(v));
    if (process.env.SHOTS) await p.screenshot({ path: L.SHOTDIR + '/workshop-' + width + '.png' });
  }
  ok('no page errors', errs.length === 0, errs.join('|'));
  console.log(res.join('\n')); console.log('RESULT typeworkshop ' + res.filter(r => r.startsWith('PASS')).length + ' ' + res.filter(r => r.startsWith('FAIL')).length); await b.close(); process.exit(res.some(r => r.startsWith('FAIL')) ? 1 : 0);
})();
