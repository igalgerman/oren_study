// #2706 parent panel polish: day-view names, problem-log labels, story line inside the card, scroll kept on a parts toggle.
const L = require('./lib'); const { chromium } = require('playwright'); const sleep = ms => new Promise(r => setTimeout(r, ms));
const fs = require('fs'), path = require('path');
const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
(async () => { const b = await chromium.launch(); const ctx = await b.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  await ctx.addInitScript(() => { try { localStorage.clear(); } catch (e) {} window.__fast = true; });
  const p = await ctx.newPage(); const errs = []; p.on('pageerror', e => errs.push(e.message));
  await p.goto(L.URL); await p.waitForFunction(() => window.TAL && window.DAYLOG && window.OREN, null, { timeout: 20000 }); await L.noCoach(p); await sleep(300);
  // 1+2: raw mission / arcade ids never reach the row
  const r = await p.evaluate(() => { const D = window.DAYLOG, T = window.TAL, g = T.arcGames[0];
    const row = id => D.rowHTML([600, id, 0, 0, 0, 0, 'c', null]).replace(/<small[^>]*>.*?<\/small>/g, '');
    return { arc: row('arc-' + g.id), arcN: g.n, sent: row('rb2-sent-1'), mix: row('rb2-mix-2'), pp: row('rb2-pp-3'), wm: window.TAL.ACT['write-mix'].name.replace(/[\u0591-\u05C7]/g, ''), wp: window.TAL.ACT['write-paper'].name.replace(/[\u0591-\u05C7]/g, '') }; });
  ok('arcade row shows the cabinet title, not arc-id', !/arc-/.test(r.arc) && r.arc.includes(r.arcN.replace(/[֑-ׇ]/g, '')) , r.arc);
  ok('reading-bank row shows a name, not rb2-id', !/rb2-/.test(r.sent) && !/rb2-/.test(r.mix), r.sent + r.mix);
  ok('rb2-mix row shows the write-mix mission name, rb2-pp the write-paper name', r.mix.includes(r.wm) && r.pp.includes(r.wp), r.mix + r.pp);
  // 3+4: problem log
  const iss = await p.evaluate(async () => { const O = window.OREN, T = window.TAL, d = O.today(); O.realSave.iss = [{ d, k: 'store', n: 2, m: 'QuotaExceededError' }, { d, k: 'damaged', n: 1, m: 'oren4-damaged-123' }, { d, k: 'damaged', n: 1, m: 'nokeep' }];
    T.parentPanel('more'); await new Promise(r => setTimeout(r, 400)); const sum = [...document.querySelectorAll('#sPar summary')].find(s => /תקלות|בעיות|מה לא עבד/.test(s.textContent)); if (sum) sum.click(); await new Promise(r => setTimeout(r, 300));
    return { rows: [...document.querySelectorAll('#sPar .piss .prow')].map(x => x.textContent), small: document.querySelectorAll('#sPar .piss small').length, sum: !!sum }; });
  ok('problem log opened', iss.sum && iss.rows.length === 3, JSON.stringify(iss));
  ok('store-full entry has a Hebrew label and no raw key', iss.rows.some(t => /מלא/.test(t) && !/store/.test(t) && !/Quota/.test(t)), iss.rows[0]);
  ok('damaged-save line shows no raw storage key', iss.rows.every(t => !/oren4-damaged|store/.test(t)), iss.rows.join('|'));
  ok('damaged without a kept copy keeps its reason', iss.rows.some(t => /לא היה מקום/.test(t)));
  // 5: story line is the first line inside the "what he did" card
  const st = await p.evaluate(async () => { const O = window.OREN, T = window.TAL, d = O.today(); const al = O.realSave.alog = O.realSave.alog || {}; al[d] = { a: {}, s: 0, k: {}, e: [[600, 'read-first', 1, 3, 3, 0, 'c', null]] };
    T.parentPanel('day'); await new Promise(r => setTimeout(r, 500)); const ps = document.querySelector('#sPar .pdstory'); const sec = ps && ps.closest('section.psec');
    return { has: !!ps, inSec: !!sec, first: !!sec && sec.querySelector('h3') && sec.querySelector('h3').nextElementSibling === ps, h: sec ? sec.querySelector('h3').textContent : '' }; });
  ok('story line sits first inside the "what he did" card', st.has && st.inSec && st.first && /עשה/.test(st.h), JSON.stringify(st));
  // 6: a parts toggle keeps the scroll place
  const sc = await p.evaluate(async () => { const T = window.TAL; T.parentPanel('parts'); await new Promise(r => setTimeout(r, 400)); const sc = document.querySelector('#screens'); const spacer = document.createElement('div'); spacer.style.height = '3000px'; document.querySelector('#sPar').appendChild(spacer);
    sc.scrollTop = 400; const before = sc.scrollTop; const t = [...document.querySelectorAll('#sPar .pchip')].find(x => /כבוי|פועל/.test(x.textContent)); if (t) t.click(); await new Promise(r => setTimeout(r, 400)); return { before, after: sc.scrollTop, t: !!t }; });
  ok('parts toggle keeps the scroll position', sc.t && sc.before > 100 && Math.abs(sc.after - sc.before) < 5, JSON.stringify(sc));
  // 7: pair page has a way back to the game
  const pair = fs.readFileSync(path.join(L.ROOT, 'cf', 'tools', 'fam_part.js'), 'utf8'); const pg = /const PAIR=`([\s\S]*?)`;/.exec(pair)[1];
  ok('pair page has a "back to the game" link to /', /<a[^>]*href="\/"[^>]*>[^<]*חזרה למשחק/.test(pg));
  ok('no page errors', errs.length === 0, errs.join(';'));
  await b.close(); L.finish('parentpolish', res); })();
