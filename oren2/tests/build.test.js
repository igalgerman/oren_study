// #64 Building world (spec: oren2/docs/building-world.md): gems build, stars only unlock; one free 8×8 block world replaces the
// kingdom shop; unlock cards; falling sand/water; area arrows; save.bw (newer copy wins in mergeIn); old save.k refunded once;
// parent play never writes the kid's world; the parent day tab shows a picture only when he built something; no overflow.
const L = require('./lib');
const { chromium } = require('playwright'); const sleep = L.sleep;
const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
const NIK = /[ְ-ׇּׁׂ]/;
const shots = !!process.env.SHOTS;
(async () => {
  const b = await chromium.launch(); const errs = [];
  const open = async (vp, init) => { const ctx = await b.newContext(vp);
    await ctx.addInitScript(s => { try { localStorage.clear(); if (s) localStorage.setItem('oren4-v1', s); } catch (e) {} window.__fast = true; window.__noFamily = true; }, init || null);
    const p = await ctx.newPage(); p.on('pageerror', e => errs.push(e.message)); await p.goto(L.URL); await L.noCoach(p);
    await p.evaluate(() => { const O = window.OREN, T = window.TAL; O.save.story.intro = 1; T.S().prof = { an: 'cat', col: '#3a8fc4', love: 'art' }; });
    return p; };
  const W = p => p.evaluate(() => JSON.parse(JSON.stringify(window.OREN.save.bw || null)));
  const cell = (p, x, y) => p.locator(`#sKing .bwc[data-x="${x}"][data-y="${y}"]`);
  const pick = (p, id) => p.locator(`#sKing .bwb[data-b="${id}"]`).click();
  const shot = (p, n) => shots ? L.shot(p, { path: L.SHOTDIR + '/build-' + n + '.png' }) : null;
  const parentDay = async p => { await p.evaluate(() => window.TAL.parentPanel('day')); await sleep(150);
    if (await p.locator('#pw1').count()) { await p.fill('#pw1', 'sod1234'); if (await p.locator('#pw2').count()) await p.fill('#pw2', 'sod1234'); await p.keyboard.press('Enter'); await sleep(300); } };
  const noOverflow = p => p.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1);

  for (const [tag, vp] of [['desktop', { viewport: { width: 1366, height: 768 } }], ['phone', { viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true }]]) {
    const p = await open(vp);
    // ---------- a new world ----------
    await p.evaluate(() => { const O = window.OREN; O.save.gems = 10; O.kingdom(); }); await sleep(150);
    const g = await p.evaluate(() => ({ cells: document.querySelectorAll('#sKing .bwc').length, bar: [...document.querySelectorAll('#sKing .bwb')].map(x => x.dataset.b),
      shop: document.querySelectorAll('#sKing .shop,#sKing .kgrid,#sKing .ktop').length, kmine: document.querySelectorAll('#sKing .kmine').length,
      cw: Math.min(...[...document.querySelectorAll('#sKing .bwc')].map(c => c.getBoundingClientRect().width)), arrows: document.querySelectorAll('#sKing .bwarr').length,
      hint: (document.querySelector('#sKing .bwhint') || {}).textContent || '', next: (document.querySelector('#sKing .bwnext') || {}).textContent || '' }));
    ok(tag + ': one 8×8 world, no shop / old grid / castle strip; my hero + badges row stays', g.cells === 64 && g.shop === 0 && g.kmine === 1, JSON.stringify(g));
    ok(tag + ': cells at least 44 px', g.cw >= 43.5, String(g.cw));
    ok(tag + ': only the unlocked blocks in the bar (no flower at 0 stars)', g.bar.length === 4 && ['grass', 'dirt', 'wood', 'stone'].every(x => g.bar.includes(x)) && !g.bar.includes('flower'), g.bar.join());
    ok(tag + ': no area arrow while only the meadow is open', g.arrows === 0);
    ok(tag + ': first-visit hint + next-unlock line (Hebrew with nikud)', NIK.test(g.hint) && /3/.test(g.next) && NIK.test(g.next), g.hint + ' | ' + g.next);
    // ---------- #1004 one clear choice: tiles are pictures only, the price + name show only for the picked tile ----------
    const one = () => p.evaluate(() => { const bar = [...document.querySelectorAll('#sKing .bwb')];
      return { tilePr: document.querySelectorAll('#sKing .bwb .pr').length, tileTxt: bar.filter(x => x.textContent.trim()).length, prs: [...document.querySelectorAll('#sKing .pr')].map(e => e.textContent), pick: [...document.querySelectorAll('#sKing .bwpick')].map(e => e.textContent), sel: (document.querySelector('#sKing .bwb.sel') || {}).dataset ? document.querySelector('#sKing .bwb.sel').dataset.b : '', n: bar.length, aria: bar.map(x => x.getAttribute('aria-label')), inView: (() => { const r = document.querySelector('#sKing .bwpick'); if (!r) return false; const q = r.getBoundingClientRect(); return q.top >= 0 && q.bottom <= window.innerHeight; })() }; });
    let o1 = await one();
    ok(tag + ': #1004 the tiles are pictures only (no price or text on any tile), every tile keeps its aria-label', o1.tilePr === 0 && o1.tileTxt === 0 && o1.aria.every(Boolean), JSON.stringify(o1));
    ok(tag + ': #1004 exactly one price on the screen, in one line with the picked tile\'s name (Hebrew with nikud)', o1.prs.length === 1 && o1.pick.length === 1 && o1.pick[0].includes('💎1') && o1.sel === 'grass' && NIK.test(o1.pick[0]), JSON.stringify(o1));
    await p.locator('#sKing .bwb[data-b="stone"]').click(); await sleep(50);
    const o2 = await one();
    ok(tag + ': #1004 picking another tile moves the one price to it', o2.sel === 'stone' && o2.prs.length === 1 && o2.pick.length === 1 && o2.pick[0] !== o1.pick[0] && o2.pick[0].includes('💎' + (await p.evaluate(() => window.BW.BLOCKS.find(x => x.id === 'stone').c))), JSON.stringify(o2));
    ok(tag + ': #1004 the price line is on screen without scrolling', o2.inView);
    await p.locator('#sKing .bwb[data-b="grass"]').click(); await sleep(50);
    let w = await W(p);
    ok(tag + ': starter ground = grass row 6, dirt row 7', w && w.a.meadow['0,6'] === 'grass' && w.a.meadow['7,7'] === 'dirt' && Object.keys(w.a.meadow).length === 16, JSON.stringify(w && w.a));
    await shot(p, tag + '-empty');
    // ---------- place / remove / not enough gems ----------
    await pick(p, 'wood'); await cell(p, 2, 1).click(); await sleep(50);
    w = await W(p); let gems = await p.evaluate(() => window.OREN.save.gems);
    ok(tag + ': tap an empty cell places the block (it stays: wood does not fall) and pays its gems', w.a.meadow['2,1'] === 'wood' && gems === 8, gems + ' ' + JSON.stringify(w.a.meadow));
    ok(tag + ': the first-visit hint goes after the first block', await p.locator('#sKing .bwhint').count() === 0 && w.first === 1);
    await cell(p, 2, 1).click(); await sleep(50);
    w = await W(p); gems = await p.evaluate(() => window.OREN.save.gems);
    ok(tag + ': tap a filled cell removes it and gives the gems back', !w.a.meadow['2,1'] && gems === 10, String(gems));
    await p.evaluate(() => { window.OREN.save.gems = 1; }); await pick(p, 'wood'); await cell(p, 4, 2).click(); await sleep(30);
    w = await W(p); gems = await p.evaluate(() => window.OREN.save.gems);
    ok(tag + ': not enough gems: nothing placed, the cell shakes', !w.a.meadow['4,2'] && gems === 1 && await cell(p, 4, 2).evaluate(e => e.classList.contains('shake')));
    // ---------- stars unlock (cards once, newest selected), area arrow, falling ----------
    await p.evaluate(() => { const O = window.OREN, T = window.TAL; T.S().tl = { 'x-test': { s: 40, n: 1 } }; O.save.gems = 100; O.kingdom(); }); await sleep(150);
    const cards = []; for (let k = 0; k < 12 && await p.locator('#ov .bwcard').count(); k++) { cards.push(await p.locator('#ov .bwcard').getAttribute('data-u')); if (k === 0) await shot(p, tag + '-unlock'); await p.locator('#ov .bwcard .bigbtn').click(); await sleep(60); }
    ok(tag + ': 40 stars: one card per new block / area, one after another', ['flower', 'leaves', 'glass', 'door', 'roof', 'water', 'sand', 'beach'].every(x => cards.includes(x)) && cards.length === 8, cards.join());
    const card1 = await p.evaluate(() => document.querySelector('#sKing .bwb.sel') && document.querySelector('#sKing .bwb.sel').dataset.b);
    ok(tag + ': the newest block is selected after the cards', card1 === 'sand', card1);
    w = await W(p); ok(tag + ': cards saved as seen', ['flower', 'sand', 'beach'].every(x => w.seen.includes(x)));
    await p.evaluate(() => window.OREN.kingdom()); await sleep(100);
    ok(tag + ': a card is shown only once', await p.locator('#ov .bwcard').count() === 0);
    ok(tag + ': stars are not spent', await p.evaluate(() => window.TAL.S().tl['x-test'].s === 40 && window.OREN.save.gems === 100));
    ok(tag + ': area arrow once the beach is open', await p.locator('#sKing .bwarr').count() === 1);
    await pick(p, 'sand'); await cell(p, 3, 0).click(); await sleep(50);
    await pick(p, 'water'); await cell(p, 3, 0).click(); await sleep(50);
    w = await W(p); gems = await p.evaluate(() => window.OREN.save.gems);
    ok(tag + ': sand and water fall to the lowest empty cell of the column', w.a.meadow['3,5'] === 'sand' && w.a.meadow['3,4'] === 'water' && !w.a.meadow['3,0'] && gems === 96, JSON.stringify(w.a.meadow) + ' ' + gems);
    await pick(p, 'glass'); await cell(p, 5, 3).click(); await pick(p, 'flower'); await cell(p, 6, 5).click(); await sleep(50);
    await shot(p, tag + '-built');
    await p.locator('#sKing .bwarr').click(); await sleep(100);
    w = await W(p); ok(tag + ': ▶ opens the beach with a sand ground', !!w.a.beach && w.a.beach['0,6'] === 'sand' && await p.locator('#sKing .bwgrid.bw-beach').count() === 1, JSON.stringify(Object.keys(w.a)));
    await shot(p, tag + '-beach');
    ok(tag + ': no horizontal overflow', await noOverflow(p));
    // ---------- parent play never writes the kid's world ----------
    const before = JSON.stringify(await W(p));
    await p.evaluate(() => { window.OREN.parentPlay(true, true); window.OREN.kingdom(); }); await sleep(100);
    const pw = await W(p); await pick(p, 'wood'); await cell(p, 1, 1).click(); await sleep(30);
    await p.evaluate(() => window.OREN.parentPlay(false)); await sleep(50);
    ok(tag + ': parent play starts an empty world and never writes the kid\'s world', pw && Object.keys(pw.a.meadow).length === 16 && JSON.stringify(await W(p)) === before);
    // ---------- #679 show Dad or Mom: one button, appears in the parent panel, a heart goes back to his device ----------
    await p.evaluate(() => { const O = window.OREN; O.save.set = O.save.set || {}; delete O.save.set.show; O.save.gems = 50; O.kingdom(); }); await sleep(100);
    await pick(p, 'wood'); await cell(p, 5, 2).click(); await sleep(30);
    const sb = await p.evaluate(() => [...document.querySelectorAll('#sKing .bwshow')].map(e => e.textContent));
    ok(tag + ': #679 one "show Dad or Mom" button after building, Hebrew with nikud', sb.length === 1 && NIK.test(sb[0]), sb.join());
    await shot(p, tag + '-show');
    await p.locator('#sKing .bwshow').click(); await sleep(80);
    let sh = await p.evaluate(() => (window.OREN.save.set || {}).show || []);
    ok(tag + ': #679 the creation is saved for the parent (set.show) and the button says it was sent', sh.length === 1 && sh[0].a['5,2'] === 'wood' && await p.locator('#sKing .bwshow.sent').count() === 1, JSON.stringify(sh).slice(0, 120));
    for (let k = 0; k < 7; k++) await p.evaluate(() => window.BW.show());
    sh = await p.evaluate(() => window.OREN.save.set.show);
    ok(tag + ': #679 caps: at most 5 saved creations, each under 1500 bytes', sh.length === 5 && sh.every(x => JSON.stringify(x).length <= 1500), sh.length + ' ' + Math.max(...sh.map(x => JSON.stringify(x).length)));
    await parentDay(p);
    ok(tag + ': #679 the parent day tab shows what he showed (3 newest) with a heart and a well-done button', await p.locator('#sPar .bwshow-row').count() === 3 && await p.locator('#sPar .bwshow-row').first().locator('.bwrb').count() === 2);
    if (shots) await L.shot(p, { path: L.SHOTDIR + '/build-' + tag + '-parentshow.png', fullPage: true });
    await p.locator('#sPar .bwshow-row').first().locator('.bwrb').first().click(); await sleep(80);
    const rem = await p.evaluate(() => window.OREN.save.set.rem);
    ok(tag + ': #679 the heart is a ready message only for his device (to kid), spoken text with nikud', rem && rem.k === 'msg' && rem.to === 'kid' && rem.x === 'אוֹהֲבִים אוֹתְךָ!', JSON.stringify(rem));
    ok(tag + ': #679 the answered creation shows "sent", no second tap', await p.locator('#sPar .bwshow-row').first().locator('.bwrb').count() === 0);
    ok(tag + ': #679 every new kid line is in the pregen list', await p.evaluate(() => { const l = window.BW.speakList(); return l.some(x => /לְאַבָּא/.test(x)) && l.length > 0; }));
    // ---------- parent day tab: a picture of what he built ----------
    await parentDay(p);
    // #2241 same area as the newest shown creation: one picture (the row, with its reply buttons), no second .bwpic
    const same = await p.evaluate(() => ({ pic: document.querySelectorAll('#sPar .bwpic').length, newest: document.querySelectorAll('#sPar .bwshow-row')[0].querySelectorAll(':scope > svg').length, btn: document.querySelectorAll('#sPar .bwshow-row')[0].querySelectorAll('.bwreply').length, ar: window.OREN.save.set.show.slice(-1)[0].ar, built: Object.keys(window.OREN.save.bw.a || {}) }));
    ok(tag + ': #2241 same area: one picture, no duplicate .bwpic, reply row under the shown one', same.pic === 0 && same.newest === 1 && same.btn === 1 && same.built.includes(same.ar) && same.ar !== 'beach', JSON.stringify(same));   // the newest shown area is a built one (the best), and not the 'beach' the next step switches to
    // different area: the parent picture stays
    await p.evaluate(() => { const O = window.OREN, L = O.save.set.show; L[L.length - 1].ar = 'beach'; });
    await parentDay(p);
    const pic = await p.evaluate(() => { const e = document.querySelector('#sPar .bwpic'); return e ? { svg: !!e.querySelector('svg'), btn: e.querySelectorAll('button,input,select').length, txt: e.textContent.trim() } : null; });
    ok(tag + ': #2241 different area: parent day tab still shows the picture, no buttons, caption "מה נועם בנה"', pic && pic.svg && !pic.btn && pic.txt === 'מה נועם בנה', JSON.stringify(pic));
    // #4418 the pull while the day tab is open: a synced newest show of the same area drops the picture, another area brings it back, no reopen
    await p.evaluate(() => { const L = window.OREN.save.set.show; L[L.length - 1].ar = 'meadow'; });
    const pulled = async () => { await p.evaluate(() => window.TAL.parPull()); await sleep(150); return p.locator('#sPar .bwpic').count(); };
    const nSame = await pulled();
    await p.evaluate(() => { const L = window.OREN.save.set.show; L[L.length - 1].ar = 'beach'; });
    const nOther = await pulled();
    ok(tag + ': #4418 parPull: same area drops the picture, another area brings it back (no reopen)', nSame === 0 && nOther === 1, nSame + ' ' + nOther);
    if (shots) await L.shot(p, { path: L.SHOTDIR + '/build-' + tag + '-parent.png', fullPage: true });
    ok(tag + ': no horizontal overflow (parent)', await noOverflow(p));
    await p.context().close();
  }

  { // #2243 the show button on the draw and compose screens (walks both); over 1500 bytes is never silent
    const p = await open({ viewport: { width: 1366, height: 768 } });
    let cnt = 0;
    const w = await require('./walk').walkScreens(['art-draw', 'mus-piano'], async id => {
      await p.evaluate(id => { document.querySelector('#ov').hidden = true; window.TAL.ACT[id].run(() => window.OREN.showMap()); }, id); await sleep(150);
      if (id === 'mus-piano') { await p.locator('#sTal .pmode').first().click(); await sleep(100); }
      cnt = await p.locator('#sTal .bwshow').count(); }, () => cnt === 1 ? true : 'no show button');
    ok('#2243 draw and compose screens have the show button', w.total === 2 && w.broken.length === 0, w.broken.join('|'));
    await p.evaluate(() => { window.OREN.save.set = window.OREN.save.set || {}; delete window.OREN.save.set.show; });
    await p.evaluate(() => { window.TAL.ACT['art-draw'].run(() => {}); window.__art.paint(3, 2); }); await sleep(100);
    await p.locator('#sTal .bwshow').click(); await sleep(80);
    let sh = await p.evaluate(() => window.OREN.save.set.show || []);
    ok('#2243 draw: show saves the picture for the parent', sh.length === 1 && sh[0].k === 'art' && sh[0].p.length === 256 && await p.locator('#sTal .bwshow.sent').count() === 1);
    await p.evaluate(() => window.TAL.ACT['mus-piano'].run(() => {})); await p.locator('#sTal .pmode').first().click(); await sleep(100);
    await p.evaluate(() => [60, 62, 64].forEach(m => window.__piano.press(m))); await p.locator('#sTal .bwshow').click(); await sleep(80);
    sh = await p.evaluate(() => window.OREN.save.set.show || []);
    ok('#2243 compose: show saves the tune for the parent', sh.length === 2 && sh[1].k === 'tune' && JSON.stringify(sh[1].m) === '[60,62,64]', JSON.stringify(sh[1]));
    await parentDay(p);
    ok('#2243 parent day tab draws the picture row and the tune row', await p.locator('#sPar .bwshow-row svg').count() >= 2);
    const big = await p.evaluate(() => ({ r: window.BW.send({ k: 'x', p: 'a'.repeat(1600) }), n: (window.OREN.save.set.show || []).length }));
    ok('#2243 a creation over 1500 bytes gives the result "big" (not silence) and is not saved', big.r === 'big' && big.n === 2, JSON.stringify(big));
    ok('#2243 the "too big" line is Hebrew with nikud and in the pregen list', await p.evaluate(() => { const l = window.BW.speakList(); return l.includes(window.BW.SHOWBIG) && /[\u05b0-\u05c7]/.test(window.BW.SHOWBIG); }));
    await p.context().close();
  }

  { // nothing built yet: no parent picture
    const p = await open({ viewport: { width: 1366, height: 768 } });
    await p.evaluate(() => window.OREN.kingdom()); await sleep(100);
    await parentDay(p);
    ok('parent day tab: no picture while only the starter ground is there', await p.locator('#sPar .bwpic').count() === 0);
    // the area arrow is hidden until another area unlocks; a sheep is a block too
    await p.evaluate(() => { const O = window.OREN; O.save.gems = 50; window.TAL.S().tl = { a: { s: 60 } }; window.OREN.save.bw.seen = window.BW.BLOCKS.map(x => x.id).concat(window.BW.AREAS.map(x => x.id)); O.kingdom(); }); await sleep(100);
    await pick(p, 'sheep'); await cell(p, 4, 5).click(); await sleep(30);
    const sx = m => Object.keys(m).filter(k => m[k] === 'sheep').map(k => k.split(',').map(Number));
    const s0 = sx((await W(p)).a.meadow);
    ok('sheep placed (10 gems)', s0.length === 1 && s0[0][1] === 5 && await p.evaluate(() => window.OREN.save.gems === 40), JSON.stringify(s0));
    await p.evaluate(() => window.BW.tick()); const s1 = sx((await W(p)).a.meadow);
    ok('the sheep steps one cell left or right on its ground', s1.length === 1 && s1[0][1] === 5 && Math.abs(s1[0][0] - s0[0][0]) === 1, JSON.stringify([s0, s1]));
    // mergeIn: newer copy wins, an older one does not overwrite
    // #1613 each field has its own change stamp (save.ft): this device's change is saved first, the other copies are older / newer than it
    const m = await p.evaluate(() => { const O = window.OREN; O.save.bw = { a: { meadow: { '0,0': 'wood' } }, seen: [], first: 1 }; O.persist(); const T0 = +O.save.ft.bw;
      O.mergeIn({ t: T0 - 1e6, bw: { a: { meadow: { '1,1': 'stone' } }, seen: [], first: 1 } }); const older = JSON.stringify(O.save.bw.a);
      O.mergeIn({ t: T0 + 1e6, bw: { a: { meadow: { '2,2': 'glass' } }, seen: ['glass'], first: 1 } }); return { older, newer: JSON.stringify(O.save.bw.a) }; });
    ok('bw: an older copy does not overwrite, a newer copy wins (mergeIn)', /0,0/.test(m.older) && !/1,1/.test(m.older) && /2,2/.test(m.newer) && !/0,0/.test(m.newer), JSON.stringify(m));
    // #2728 two devices: the parent's reply (it.r) on one copy survives the family-save merge from the other copy, in both directions
    const rj = await p.evaluate(() => { const O = window.OREN; O.save.set = O.save.set || {}; O.save.set.show = [{ i: 'zz1', t: 1, k: 'art', p: 'x' }]; O.persist(); const T0 = Date.now();
      /* the parent's phone answered with a heart; its (newer) set copy holds the same creation with r */
      O.mergeIn({ t: T0 + 1e6, setT: T0 + 1e6, set: { show: [{ i: 'zz1', t: 1, k: 'art', p: 'x', r: 'h' }] } }); const gotR = (O.save.set.show.find(x => x.i === 'zz1') || {}).r;
      /* the kid's device (older copy, no r) arrives after: the answer stays, nothing is doubled */
      O.mergeIn({ t: T0 - 1e6, setT: T0 - 1e6, set: { show: [{ i: 'zz1', t: 1, k: 'art', p: 'x' }, { i: 'zz2', t: 2, k: 'art', p: 'y' }] } }); const L = O.save.set.show;
      return { gotR, keepR: (L.find(x => x.i === 'zz1') || {}).r, n: L.length, has2: !!L.find(x => x.i === 'zz2') }; });
    ok('#2728 set.show: the parent reply r survives the family-save merge in both directions, no creation doubled', rj.gotR === 'h' && rj.keepR === 'h' && rj.n === 2 && rj.has2, JSON.stringify(rj));
    // kid text: every spoken line has nikud
    const sl = await p.evaluate(() => window.BW.speakList());
    ok('speakList: block names, area names, cards, hints (all with nikud)', sl.length >= 30 && sl.every(s => NIK.test(s)) && sl.some(s => /זְכוּכִית/.test(s)) && sl.some(s => /חֲסֵרִים יַהֲלוֹמִים/.test(s)), sl.filter(s => !NIK.test(s)).join(' | '));
    await p.context().close();
  }

  { // old kingdom items: the gems come back once, save.k is cleared
    const old = JSON.stringify({ v: 4, t: 1, s: {}, m: {}, seen: {}, story: { intro: 1 }, rq: [], days: [], gems: 3, av: { hair: 'lightbrown', skin: 'light', shirt: 'black', pants: 'olive', hat: 'none', pet: 'cat' }, owned: { none: 1, cap: 1 }, k: { '0,0': 'flower', '3,2': 'rainbow' }, tc: [], sp: {}, made: {} });
    const p = await open({ viewport: { width: 1366, height: 768 } }, old);
    const r1 = await p.evaluate(() => { const O = window.OREN; O.kingdom(); return { g: O.save.gems, k: Object.keys(O.save.k || {}).length, bw: !!O.save.bw }; });
    const r2 = await p.evaluate(() => { const O = window.OREN; O.save.k = { '1,1': 'flower' }; O.kingdom(); return O.save.gems; });
    ok('old kingdom items: their gems come back once (5 + 100), save.k cleared', r1.g === 108 && r1.k === 0 && r1.bw && r2 === 108, JSON.stringify(r1) + ' ' + r2);
    await p.context().close();
  }
  { // #1004 an old save keeps what was built and the gems: opening the screen, picking tiles and rendering again change neither
    const built = { '0,6': 'grass', '1,6': 'grass', '2,5': 'wood', '3,5': 'stone', '4,7': 'dirt' };
    const old = JSON.stringify({ v: 4, t: 1, s: {}, m: {}, seen: {}, story: { intro: 1 }, rq: [], days: [], gems: 37, av: { hair: 'lightbrown', skin: 'light', shirt: 'black', pants: 'olive', hat: 'none', pet: 'cat' }, owned: { none: 1, cap: 1 }, bw: { a: { meadow: built }, seen: [], first: 1 }, tc: [], sp: {}, made: {} });
    for (const vp of [{ viewport: { width: 1366, height: 768 } }, { viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true }]) {
      const p = await open(vp, old);
      await p.evaluate(() => window.OREN.kingdom()); await sleep(150);
      for (const id of ['stone', 'wood', 'grass']) { await pick(p, id); await sleep(30); }
      await p.evaluate(() => window.OREN.kingdom()); await sleep(100);
      const r = await p.evaluate(() => ({ g: window.OREN.save.gems, m: window.OREN.save.bw.a.meadow, prs: document.querySelectorAll('#sKing .pr').length }));
      ok('#1004 old save: built cells and gems unchanged after render + picking tiles (' + vp.viewport.width + ')', r.g === 37 && JSON.stringify(r.m) === JSON.stringify(built) && r.prs === 1, JSON.stringify(r));
      ok('#1004 old save: the picked tile, the world and the bar are all on screen, no overflow (' + vp.viewport.width + ')', await noOverflow(p) && await p.evaluate(() => { const q = document.querySelector('#sKing .bwbar').getBoundingClientRect(); return q.bottom <= window.innerHeight + 1; }));
      await shot(p, 'old-' + vp.viewport.width);
      await p.context().close();
    }
  }
  { // #2372 rewards -> my build: walk the reward/home screens with a synthetic save; the list of screens that break the rule
    const W = require('./walk');
    const p = await open({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
    await p.evaluate(() => { window.OREN.save.gems = 5; });
    const SCR = { 'day-end reward card': () => { document.querySelector('#ov').hidden = true; window.TAL.dayDone(); }, 'my build (first visit)': () => { document.querySelector('#ov').hidden = true; window.OREN.save.bw = null; window.OREN.kingdom(); } };
    const w = await W.walkScreens(Object.keys(SCR), async id => { await p.evaluate(f => (new Function('return ' + f))()(), SCR[id].toString()); await sleep(150); }, async id => {
      if (id === 'day-end reward card') { const n = await p.locator('#ov .qwin .mybuild').count(); if (!n) return 'no entry to my build'; await p.locator('#ov .qwin .mybuild').click(); await sleep(150);
        return (await p.locator('#sKing .bwc').count()) === 64 || 'the entry does not open my build'; }
      const r = await p.evaluate(() => ({ gs: (document.querySelector('#sKing .bwgs') || {}).textContent || '', sug: document.querySelectorAll('#sKing .bwc.bwsug').length, sel: (document.querySelector('#sKing .bwb.sel') || {}).dataset && document.querySelector('#sKing .bwb.sel').dataset.b }));
      if (!(NIK.test(r.gs) && r.gs.includes('💎') && r.gs.includes('⭐'))) return 'no gems-vs-stars line'; if (r.sug !== 1 || r.sel !== 'grass') return 'no suggested first block';
      await p.locator('#sKing .bwc.bwsug').click(); await sleep(60); let a = await p.evaluate(() => ({ g: window.OREN.save.gems, n: Object.keys(window.OREN.save.bw.a.meadow).length }));
      if (a.g !== 4 || a.n !== 17) return 'suggested block not placed ' + JSON.stringify(a);
      await p.locator('#sKing .bwc[data-x="3"][data-y="5"]').click(); await sleep(60); a = await p.evaluate(() => ({ g: window.OREN.save.gems, n: Object.keys(window.OREN.save.bw.a.meadow).length }));
      return (a.g === 5 && a.n === 16) || 'undo does not return the gems ' + JSON.stringify(a); });
    res.push(W.walkLine('#2372 reward/home flow: entry to my build, gems-vs-stars line, undoable first block', w));
    // #2372 round 2: on a fresh day the my-build button still shows the day's one-time 'play with Dad or Mom' card first; 'later' opens my build
    await p.evaluate(() => { const T = window.TAL, O = window.OREN; delete T.S().daily; T.chooseDay('math'); const d = T.S().daily; d.t = d.t.filter(x => !/^tog:/.test(x)); d.done = d.t.map(() => 1); d.claimed = 0; d.sg = 0; O.save.gems = 0; document.querySelector('#ov').hidden = true; O.showMap(); }); await sleep(200);
    await p.locator('#sHome [data-act="finale"]').click({ force: true }); await sleep(250);
    await p.locator('#ov .qwin .mybuild').click({ force: true }); await sleep(250);
    const sg = await p.evaluate(() => ({ card: !document.querySelector('#ov').hidden && /אַבָּא אוֹ אִמָּא/.test(document.querySelector('#ov').textContent), sg: window.TAL.S().daily.sg }));
    ok('#2372 fresh day: my-build shows the play-with-a-parent suggestion first (d.sg set)', sg.card && sg.sg === 1, JSON.stringify(sg));
    await p.locator('#ov .bigbtn.plain').click({ force: true }); await sleep(250);
    ok('#2372 the suggestion\'s \'later\' opens my build', await p.locator('#sKing .bwc').count() === 64 && await p.locator('#sKing').isVisible());
    await p.context().close();
  }
  ok('no page errors', !errs.length, errs.join(' | '));
  await b.close(); L.finish('build', res);
})().catch(e => { console.error(e); process.exit(1); });
