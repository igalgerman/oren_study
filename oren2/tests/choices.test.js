// #1077 (batch #1229): why are side activities picked over the main ones? The log says which choices are on screen ('ch') and which was tapped (a distinct
// label in the tap event, not one class), a mission end says why (mleft / mdone / mskip carry why), after leaving an activity one tiny optional
// 👍 / 👎 question, and the first start of home shows ONE clear button with a spoken hint. No play data here: all values are made up by the test.
const L = require('./lib');
const W = require('./walk');
const { chromium } = require('playwright'); const sleep = L.sleep;
const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
const NIK = /[ְ-ׇּׁׂ]/;
(async () => {
  const b = await chromium.launch(); const errs = [];
  const open = async (opts) => { const ctx = await b.newContext(L.VIEWPORT);
    await ctx.addInitScript(() => { try { localStorage.clear(); } catch (e) {} window.__fast = true; window.__noFamily = true; window.__moments = false; });
    const p = await ctx.newPage(); p.on('pageerror', e => errs.push(e.message)); await p.goto(L.URL);
    if (!opts || !opts.first) await L.noCoach(p); else await p.waitForFunction(() => window.TAL && window.TAL.S, null, { timeout: 15000 });
    await p.evaluate(() => { const O = window.OREN, T = window.TAL; O.save.story.intro = 1; T.S().prof = { an: 'cat', col: '#3a8fc4', love: 'art' }; T.S().set.noTrio = 1; window.__said = []; const s0 = O.say; O.say = (...x) => { window.__said.push(String(x[0])); return s0(...x); }; });
    return p; };
  const evs = (p, k, n) => p.evaluate(([k, n]) => window.OREN.evBuf().filter(e => e.k === k && e.i > n), [k, n]);
  const mark = p => p.evaluate(() => window.OREN.evBuf().reduce((a, e) => Math.max(a, e.i), 0));

  // ---------- 1. the log: choices on screen + the tapped one ----------
  { const p = await open();
    let n0 = await mark(p);
    await p.evaluate(() => window.OREN.showMap()); await sleep(300);
    const home = (await evs(p, 'ch', n0)).filter(e => e.s === 'sHome').pop();
    ok('home logs its choices (ch): the big button and "something else", each with its own label', !!home && /(^|,)go(,|$)/.test(home.o) && /(^|,)more(,|$)/.test(home.o), JSON.stringify(home));
    n0 = await mark(p);
    await p.locator('#sHome .dmore').click(); await sleep(300);
    const t1 = (await evs(p, 'tap', n0)).pop();
    ok('the tap on "something else" is logged as @more (not the class)', !!t1 && t1.tg === '@more', JSON.stringify(t1));
    const oth = (await evs(p, 'ch', n0)).pop();
    const ids = oth ? oth.o.split(',') : [];
    ok('"something else" logs its choices: several, all different labels', ids.length >= 3 && new Set(ids).size === ids.length && ids.every(x => /^o:/.test(x)), JSON.stringify(oth));
    n0 = await mark(p);
    await p.locator('#sTal .dcard').nth(1).click(); await sleep(300);
    const t2 = (await evs(p, 'tap', n0))[0];
    ok('a tap on one of them says which one (@o:...)', !!t2 && /^@o:/.test(t2.tg) && ids.includes(t2.tg.slice(1)), JSON.stringify(t2));
    // the screens that offer a choice: every choice button has its own label, none twice on a screen
    const SC = { home: () => window.OREN.showMap(), other: () => window.TAL.otherDay(), hub: () => window.TAL.openHub() };
    const w = await W.walkScreens(Object.keys(SC), async id => { await p.evaluate(f => { document.querySelector('#ov').hidden = true; (new Function('return ' + f))()(); }, SC[id].toString()); await sleep(250); },
      async id => p.evaluate(sid => { const root = document.querySelector(sid === 'home' ? '#sHome' : '#sTal');
        const bs = [...root.querySelectorAll('button.bigbtn.huge,button.dmore,button.dcard,button.gdoor,button.door')].filter(x => x.offsetParent !== null);
        const a = bs.map(x => x.dataset.act || ''); const bad = bs.length < 1 ? 'no choice buttons' : a.some(x => !x) ? 'a button without a label' : new Set(a).size !== a.length ? 'a label twice: ' + a.join() : '';
        return bad || true; }, id));
    res.push(W.walkLine('every choice button of the choice screens has its own label (#1077)', w));
    const hub = await p.evaluate(() => { const g = [...document.querySelectorAll('#sTal .gdoor')]; return g.map(x => x.dataset.act); });
    ok('the city doors are g:<id>', hub.length >= 3 && hub.every(x => /^g:/.test(x)), hub.join());
    await p.context().close(); }

  // ---------- 2. why a mission ended ----------
  { const p = await open();
    const r = await p.evaluate(async () => { const O = window.OREN, T = window.TAL, DL = window.DAYLOG, sl = ms => new Promise(r => setTimeout(r, ms)); const ids = T.dailyPool().slice(0, 4); if (DL.cur()) DL.end('b'); const n0 = O.evBuf().length;
      DL.begin(ids[0]); DL.cur().n = 2; DL.end('c', 3);                       /* done */
      DL.begin(ids[1]); DL.end('k');                                          /* skipped by the kid */
      DL.begin(ids[2]); DL.cur().n = 2; DL.begin(ids[3]); DL.cur().n = 2;      /* the 2nd one begins while the 1st is open: left, because of the next one */
      O.showMap(); await sl(100);                                             /* another screen, no back tap: left */
      DL.begin(ids[0]); DL.cur().n = 2; document.getElementById('btnBack').style.visibility = 'visible'; T.openHub(); await sl(60);   /* hub: left */
      return { ids, ev: O.evBuf().slice(n0).filter(e => /^m(done|skip|left)$/.test(e.k)).map(e => [e.k, e.m, e.why]) }; });
    ok('mdone / mskip / mleft carry why: done, skip, next (another began), screen (it went elsewhere), hub (the city doors)',
      JSON.stringify(r.ev) === JSON.stringify([['mdone', r.ids[0], 'done'], ['mskip', r.ids[1], 'skip'], ['mleft', r.ids[2], 'next'], ['mleft', r.ids[3], 'screen'], ['mleft', r.ids[0], 'hub']]), JSON.stringify(r));
    // a real activity left with the ‹ button says back
    const ids = await p.evaluate(() => Object.keys(window.TAL.ACT).filter(id => !(window.TAL.ACT[id].avail && !window.TAL.ACT[id].avail())).slice(0, 1));
    const n0 = await mark(p);
    await p.evaluate(id => { const T = window.TAL; T.openHub(); T.ACT[id].run(() => T.openHub()); const c = window.DAYLOG.cur(); if (c) c.n = 2; }, ids[0]); await sleep(200);
    await p.locator('#btnBack').click(); await sleep(250);
    const left = (await evs(p, 'mleft', n0)).pop();
    ok('leaving a real activity with the ‹ button: mleft why = back', !!left && left.m === ids[0] && left.why === 'back', JSON.stringify(left));
    await p.context().close(); }

  // ---------- 3. one tiny optional "did you like it?" after leaving ----------
  { const p = await open();
    const leave = id => p.evaluate(id => { const DL = window.DAYLOG, O = window.OREN; if (DL.cur()) DL.end('b'); DL.begin(id); if (DL.cur()) DL.cur().n = 2; O.showMap(); }, id);
    const q = () => p.locator('.lkq');
    const id0 = await p.evaluate(() => window.TAL.dailyPool()[0]), id1 = await p.evaluate(() => window.TAL.dailyPool()[1]);
    await leave(id0); await sleep(250);
    ok('after leaving an activity: ONE small strip, two emoji buttons, nikud', await q().count() === 1 && await q().locator('button').count() === 2 && NIK.test(await q().innerText()), await q().innerText().catch(() => ''));
    ok('it does not cover the main action (strip is small and does not block the screen)', await p.evaluate(() => { const el = document.querySelector('.lkq'); if (!el) return false; const r = el.getBoundingClientRect(); const bb = document.querySelector('#sHome .bigbtn.huge'); const rb = bb ? bb.getBoundingClientRect() : null; return r.height <= 90 && (!rb || r.top >= rb.bottom - 1 || r.bottom <= rb.top + 1); }));
    ok('the strip overlaps no other button on home (big button, friend, BAG / MOM / AGAIN, parent lock)', await p.evaluate(() => { const r = document.querySelector('.lkq').getBoundingClientRect();
      const bad = [...document.querySelectorAll('#sHome button,#sHome [role=button]')].filter(b => b.offsetParent !== null).filter(b => { const x = b.getBoundingClientRect(); return x.width && !(x.right <= r.left || x.left >= r.right || x.bottom <= r.top || x.top >= r.bottom); }).map(b => b.className);
      return bad.length ? bad.join() : true; }));
    const n0 = await mark(p);
    await q().locator('button').first().click(); await sleep(200);
    const lk = (await evs(p, 'like', n0))[0];
    ok('a tap writes one like event (mission + answer) and the strip goes', !!lk && lk.m === id0 && lk.a === 'y' && await q().count() === 0, JSON.stringify(lk));
    await leave(id0); await sleep(250);
    ok('the same activity is not asked twice in a day', await q().count() === 0);
    await leave(id1); await sleep(250);
    ok('ignoring it is fine: it goes by itself when the next activity starts', await q().count() === 1 && (await p.evaluate(id => { window.DAYLOG.begin(id); return true; }, id0)) && (await sleep(100), await q().count() === 0));
    // not asked: an activity opened and closed at once, a finished one (it has its own result card), more than 3 times a day
    await p.evaluate(() => { document.querySelectorAll('.lkq').forEach(x => x.remove()); });
    const ids = await p.evaluate(() => window.TAL.dailyPool().slice(2, 8));
    await p.evaluate(id => { const DL = window.DAYLOG; DL.begin(id); DL.end('c', 2); window.OREN.showMap(); }, ids[0]); await sleep(200);
    ok('a finished activity gets no strip (its result card has the easy / hard question)', await q().count() === 0);
    await p.evaluate(id => { const DL = window.DAYLOG; DL.begin(id); window.OREN.showMap(); }, ids[1]); await sleep(200);
    ok('opened and closed at once: no strip', await q().count() === 0);
    const asked = [];
    for (const id of ids.slice(2)) { await leave(id); await sleep(200); asked.push(await q().count()); await p.evaluate(() => { document.querySelectorAll('.lkq').forEach(x => x.remove()); }); }
    ok('at most 3 questions a day in all (id0, id1 above + this round)', asked.filter(Boolean).length <= 1, JSON.stringify(asked));
    // the parent's play never asks
    await p.evaluate(() => { document.querySelectorAll('.lkq').forEach(x => x.remove()); window.OREN.parentPlay(true, true); }); await sleep(100);
    await leave(await p.evaluate(() => window.TAL.dailyPool()[9])); await sleep(200);
    ok('the parent\'s own play never gets the question', await q().count() === 0);
    await p.context().close(); }

  // ---------- 4. first start of home: one clear button, a spoken hint ----------
  { const p = await open({ first: true });
    await p.evaluate(() => window.OREN.showMap()); await sleep(1300);
    const r = await p.evaluate(() => ({ big: [...document.querySelectorAll('#sHome .bigbtn')].filter(x => x.offsetParent !== null).length, more: document.querySelectorAll('#sHome .dmore').length,
      tour: document.querySelectorAll('.tour').length, said: window.__said.slice(), now: window.OREN.sayNow }));
    ok('first start: one big button, no "something else" yet', r.big === 1 && r.more === 0, JSON.stringify([r.big, r.more]));
    ok('first start: the friend points at the big button and says the hint (one step)', r.tour === 1 && r.said.length >= 1, JSON.stringify(r.said));
    let taps = 0; while (await p.locator('.tour').count() && taps < 6) { await p.locator('.tour').click({ position: { x: 5, y: 5 } }); taps++; await sleep(150); }
    ok('first start: the guide is ONE tap long', taps === 1, String(taps));
    await p.evaluate(() => window.OREN.showMap()); await sleep(400);
    ok('after the guide, "something else" is there again', await p.locator('#sHome .dmore').count() === 1);
    // every state of home speaks a hint (every-screen walk)
    const ST = { 'first start': () => { const T = window.TAL; T.S().coach = {}; window.OREN.showMap(); }, 'path, step 1': () => { const T = window.TAL; T.S().coach = { tour: 1, home: 99 }; window.OREN.showMap(); },
      'no daily path': () => { const T = window.TAL; T.S().coach = { tour: 1, home: 99 }; T.S().set.noDaily = 1; window.OREN.showMap(); },
      'path done, pick the next': () => { const T = window.TAL; T.S().set.noDaily = 0; T.S().coach = { tour: 1, home: 99 }; const d = T.dailyEnsure(); d.done = d.t.map(() => 1); d.claimed = 1; d.ch = null; window.OREN.showMap(); } };
    const w = await W.walkScreens(Object.keys(ST), async id => { await p.evaluate(f => { document.querySelector('#ov').hidden = true; document.querySelectorAll('.tour,.coach').forEach(x => x.remove()); (new Function('return ' + f))()(); }, ST[id].toString()); await sleep(250); },
      async id => p.evaluate(() => { const s = String(window.OREN.sayNow || '').replace(/[⁠-⁤]/g, ' ').trim(); return s.length > 8 && /[֑-ׇ]/.test(s) && /[א-ת]/.test(s) ? true : 'no spoken hint: ' + s; }));
    res.push(W.walkLine('every state of the home screen has a spoken hint (#1077)', w));
    const hint = await p.evaluate(() => { document.querySelectorAll('.tour,.coach').forEach(x => x.remove()); const T = window.TAL; T.S().coach = {}; window.OREN.showMap(); return String(window.OREN.sayNow || ''); });
    ok('the first-start hint names the big button', /הַכַּפְתּוֹר הַגָּדוֹל/.test(hint), hint);
    await p.context().close(); }

  ok('no page errors', errs.length === 0, errs.join(' | ').slice(0, 300));
  await b.close(); L.finish('choices', res);
})().catch(e => { res.forEach(r => console.log(r)); console.log('FAIL crashed — ' + e.message); console.log('RESULT choices 0 1'); process.exitCode = 1; });
