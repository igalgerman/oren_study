// clock-ok: (#2661) dates here are relative to the same real clock the page uses (yesterday, tomorrow, now), so no calendar day is assumed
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
    await p.evaluate(() => { window.TAL.dailyEnsure().f2 = 1; }); /* #1019: the first tap of the day is two big pictures (section 6); this is the list */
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
      const bad = [...document.querySelectorAll('#sHome button:not(.lkb),#sHome [role=button]')].filter(b => b.offsetParent !== null).filter(b => { const x = b.getBoundingClientRect(); return x.width && !(x.right <= r.left || x.left >= r.right || x.bottom <= r.top || x.top >= r.bottom); }).map(b => b.className);
      return !bad.length; /* #6206 a joined list was truthy: the check could never fail */ }));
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

  // ---------- 5. #678 after a mission: two big pictures, the next path mission or another one that fits ----------
  // Activities are stubbed (made-up ids only): a stub logs its start, records itself as played and shows the result card with its own 'continue'.
  const STUB = () => { const T = window.TAL, O = window.OREN; window.__ran = []; T.dailyPool().forEach(id => { T.ACT[id].run = back => { window.DAYLOG.begin(id); window.__ran.push(id); T.record(id, 2); T.result({ title: 'ok', stars: 2, back }); }; }); const os = T.openStories; T.openStories = (back, step) => { if (step && T.ACT[step]) T.ACT[step].run(back); else os(back, step); }; /* #3396 a story step opens the shelf: here the step counts as run */ };
  const PATH = () => { const T = window.TAL, O = window.OREN, seen = new Set(), ids = []; T.dailyPool().forEach(id => { const b = T.ACT[id].b.id; if (!seen.has(b) && ids.length < 4) { seen.add(b); ids.push(id); } });
    const d = T.dailyEnsure(); d.t = ids.slice(0, 3); d.done = [0, 0, 0]; d.ch = 'plan'; d.cr = []; d.q = []; d.bs = 0; delete d.f2; O.persist(); return ids; };
  { const p = await open();
    await p.evaluate(STUB); const ids = await p.evaluate(PATH);
    const cont = async () => { await p.locator('#ov .bigbtn[data-act=next]').click(); await sleep(350); };
    await p.evaluate(() => window.TAL_step(0)); await sleep(300); await cont();
    const r = await p.evaluate(() => { const g = [...document.querySelectorAll('#sTal .two .dcard')]; return { n: g.length, acts: g.map(x => x.dataset.act), names: g.map(x => x.querySelector('b').textContent), pics: g.map(x => !!x.querySelector('.dic svg,.dic span')),
      other: document.querySelectorAll('#sTal button:not(.dcard)').length, say: String(window.OREN.sayNow || ''), t: window.TAL.S().daily.t.slice() }; });
    ok('after a mission: exactly two big pictures to choose from (nothing else to press)', r.n === 2 && r.other === 0 && r.pics.every(Boolean), JSON.stringify(r));
    ok('one of them is the next path mission, the other is not in the path', r.acts.includes('nx:' + ids[1]) && r.acts.some(a => a !== 'nx:' + ids[1] && !r.t.includes(a.slice(3))), JSON.stringify([r.acts, ids]));
    ok('the voice names both (a, or b) with nikud', r.names.every(n => r.say.includes(n.replace(/[.!?…:]+$/, ''))) && /אוֹ/.test(r.say) && NIK.test(r.names.join('')), r.say);
    const alt = r.acts.find(a => a !== 'nx:' + ids[1]).slice(3);
    ok('the other one fits the variety rules (#358): not the same kind as the one before, and the path mission still fits after it', await p.evaluate(([a, alt, nx]) => { const T = window.TAL; const d = T.S().daily; return T.fits([a], alt) && T.fits([a, alt], d.t[2]) && T.ACT[alt].b.id !== T.ACT[nx].b.id; }, [ids[0], alt, ids[1]]));   /* it takes the place of step 2, so the step after it is step 3 */
    await p.locator('#sTal .two .dcard[data-act="nx:' + ids[1] + '"]').click(); await sleep(300);
    ok('one tap on the path mission starts it', (await p.evaluate(() => window.__ran.slice(-1)[0])) === ids[1]);
    await cont();
    const alt2 = await p.evaluate(() => [...document.querySelectorAll('#sTal .two .dcard')].map(x => x.dataset.act));
    const pick = alt2.find(a => a !== 'nx:' + ids[2]).slice(3);
    await p.locator('#sTal .two .dcard[data-act="nx:' + pick + '"]').click(); await sleep(300);
    const r2 = await p.evaluate(() => ({ ran: window.__ran.slice(-1)[0], t: window.TAL.S().daily.t.slice(), done: window.TAL.S().daily.done.slice() }));
    ok('one tap on the other one starts it, in the place of the path mission (the missions of the path do not grow; an English mission may add its own parent step (rw:eng), so only mission ids are counted, flake fix)', r2.ran === pick && r2.t.filter(x => !/:/.test(x)).length === 3 && r2.t[2] === pick && !r2.t.includes(ids[2]) && r2.done.slice(0, 3).join() === '1,1,1', JSON.stringify(r2));
    await cont();
    { const st = await p.evaluate(() => ({ two: [...document.querySelectorAll('.two')].filter(x => x.offsetParent !== null).length, home: !document.querySelector('#sHome').hidden, ov: !document.querySelector('#ov').hidden, done: window.TAL.S().daily.done, t: window.TAL.S().daily.t }));
      const tail = st.t.slice(3).length > 0 && st.t.slice(3).every(x => /:/.test(x)) && st.done.slice(3).some(x => !x);   /* a parent step added by an English mission is the next step: it shows without a choice */
      ok('the last mission of the path: no choice, the path ends as before (home)', st.two === 0 && (st.home || tail), JSON.stringify(st)); }
    // a parent's real-world step or a together step is never offered against another mission
    await p.evaluate(ids => { const T = window.TAL, d = T.dailyEnsure(); d.t = [ids[0], 'rw:add', ids[1]]; d.done = [0, 0, 0]; d.q = []; window.TAL_step(0); }, ids); await sleep(300); await cont();
    ok('the next step is a parent mission: it goes on without a choice', await p.locator('#sTal .two:visible').count() === 0 && await p.locator('#sTal .tspec').count() === 1);
    await p.context().close(); }

  // ---------- 6. #1019 once a day the friend offers two choices in place of the list of 'something else' ----------
  { const p = await open();
    await p.evaluate(STUB); const ids = await p.evaluate(PATH);
    await p.evaluate(() => { const T = window.TAL; const d = T.dailyEnsure(); d.done = [1, 0, 0]; T.S().coach = { tour: 1, home: 99 }; window.OREN.showMap(); }); await sleep(300);
    await p.locator('#sHome .dmore').click(); await sleep(300);
    const r = await p.evaluate(() => { const g = [...document.querySelectorAll('#sTal .two .dcard')]; return { n: g.length, acts: g.map(x => x.dataset.act), names: g.map(x => x.querySelector('b').textContent), list: document.querySelectorAll('#sTal .dall').length,
      other: document.querySelectorAll('#sTal button:not(.dcard)').length, say: String(window.OREN.sayNow || ''), friend: !!document.querySelector('#sTal .hpet2') }; });
    ok('the first tap on "something else" today: the friend and two big pictures, not the list', r.n === 2 && r.list === 0 && r.other === 0 && r.friend, JSON.stringify(r));
    ok('the voice names both (a, or b) with nikud, after the question', r.names.every(n => r.say.includes(n.replace(/[.!?…:]+$/, ''))) && /אוֹ/.test(r.say) && NIK.test(r.say) && r.names[0] !== r.names[1], r.say);
    ok('the two are different, and not the kind of the mission he just played (#358)', await p.evaluate(([a, acts]) => { const T = window.TAL; const dom = id => { const g = T.GROUPS.find(x => x.ids.includes(T.ACT[id].b.id)); return g ? g.id : ''; }; return new Set(acts).size === 2 && !acts.includes('d:' + dom(a)); }, [ids[0], r.acts]));
    await p.locator('#sTal .two .dcard:not([data-act="d:math"])').first().click(); await sleep(400);   /* the math picture starts a real level, not a stub */
    { const st = await p.evaluate(() => ({ two: [...document.querySelectorAll('#sTal .two')].filter(x => x.offsetParent !== null).length, t: window.TAL.S().daily.t.slice(), ran: window.__ran.slice(-1) }));
      ok('one tap starts a mission of that picture (it is in the path now, as the first open step)', st.ran.length === 1 && st.t.length > 3 && st.t[1] === st.ran[0], JSON.stringify(st)); }
    await p.evaluate(() => window.OREN.showMap()); await sleep(300);
    await p.locator('#sHome .dmore').click(); await sleep(300);
    ok('once a day only: the second tap shows the full list as before', await p.locator('#sTal .dall .dcard').count() >= 3 && await p.locator('#sTal .two:visible').count() === 0);
    await p.evaluate(() => { const T = window.TAL; T.S().daily.f2 = 0; delete T.S().daily.f2; }); // (a new day builds a new daily record: the flag is gone)
    await p.evaluate(() => { const T = window.TAL; T.S().daily.d = '2000-01-01'; T.dailyEnsure(); window.OREN.showMap(); }); await sleep(300);
    await p.locator('#sHome .dmore').click(); await sleep(300);
    ok('the next day it comes again', await p.locator('#sTal .two:visible .dcard').count() === 2);
    await p.context().close(); }

  // ---------- 7. #1018 the big play returns to the last activity he left in the middle ----------
  { const p = await open();
    await p.evaluate(STUB); const ids = await p.evaluate(PATH);
    const leaveMid = id => p.evaluate(id => { const DL = window.DAYLOG, O = window.OREN; if (DL.cur()) DL.end('b'); DL.begin(id); DL.cur().n = 3; O.showMap(); }, id);   /* started, 3 questions, then home: a 'left in the middle' line */
    const bigs = () => p.evaluate(() => [...document.querySelectorAll('#sHome .bigbtn')].filter(x => x.offsetParent !== null).map(x => x.dataset.act));
    const play = async () => { await p.evaluate(() => { window.__ran.length = 0; }); await p.locator('#sHome .bigbtn.huge').click({ force: true }); await sleep(400); return p.evaluate(() => window.__ran.slice()); };
    // an activity that is NOT in today's path, left in the middle
    const out = await p.evaluate(ids => window.TAL.dailyPool().filter(x => !ids.includes(x))[0], ids);
    await p.evaluate(() => { const d = window.TAL.dailyEnsure(); d.q = []; });
    await leaveMid(out); await sleep(300);
    ok('home still has ONE big play (no extra button)', JSON.stringify(await bigs()) === JSON.stringify(['go']), JSON.stringify(await bigs()));
    ok('#2256 left in the middle (outside the path): the big play does not return to it, the path goes on', (await play()).slice(0, 1)[0] === ids[0]);
    // a finished one: it goes on with the path as before
    await p.evaluate(() => { document.querySelector('#ov').hidden = true; const d = window.TAL.dailyEnsure(); d.done = [0, 0, 0]; d.q = []; window.OREN.showMap(); }); await sleep(200);
    await p.evaluate(id => { const DL = window.DAYLOG; if (DL.cur()) DL.end('b'); DL.begin(id); DL.end('c', 2); window.OREN.showMap(); }, out); await sleep(200);
    const nextOpen = () => p.evaluate(() => { const d = window.TAL.dailyEnsure(); return d.t[d.done.findIndex(x => !x)]; });
    const exp1 = await nextOpen();
    ok('a finished activity: the big play goes on with the next path mission', (await play())[0] === exp1 && exp1 === ids[0]);
    // opened and closed at once (an accidental tap): not returned to
    await p.evaluate(() => { document.querySelector('#ov').hidden = true; window.OREN.showMap(); }); await sleep(200);
    await p.evaluate(id => { const DL = window.DAYLOG; if (DL.cur()) DL.end('b'); DL.begin(id); window.OREN.showMap(); }, out); await sleep(200);
    const exp2 = await nextOpen();
    ok('opened and closed at once: not returned to, the path goes on', (await play())[0] === exp2 && exp2 !== out, exp2);
    // a path mission left in the middle: the same mission (it is the next step too)
    await p.evaluate(() => { document.querySelector('#ov').hidden = true; window.OREN.showMap(); }); await sleep(200);
    await p.evaluate(() => { const d = window.TAL.dailyEnsure(); d.done = [0, 0, 0]; d.q = []; });
    await leaveMid(ids[2]); await sleep(300);
    ok('#2256 left in the middle (a path mission that is not the first open one): the big play offers the OTHER open step first, not the same mission', (await play())[0] === ids[0]);
    // the LAST line decides (a parent skip / new day / break after it), and a quick exit (#732, daily.q) is not resumed
    const reset = () => p.evaluate(() => { document.querySelector('#ov').hidden = true; const d = window.TAL.dailyEnsure(); d.done = [0, 0, 0]; d.q = []; window.OREN.showMap(); }); await reset(); await sleep(200);
    await leaveMid(ids[2]); await sleep(200);
    await p.evaluate(id => { window.DAYLOG.add(window.OREN.today(), [601, id, 0, 0, 0, 0, 'p']); }, ids[2]);   /* the parent skipped it */
    ok('a parent skip (or new day, or break) after the "left" line: the big play goes on with the path, not the older activity', (await play())[0] === ids[0]);
    await reset(); await sleep(200);
    await leaveMid(ids[2]); await sleep(200);
    await p.evaluate(id => { window.TAL.dailyEnsure().q = [id]; }, ids[2]);   /* #732: left quickly, swapped out, not offered again today */
    ok('a mission that is in daily.q (quick exit) is not resumed', (await play())[0] === ids[0]);
    // a math level left in the middle opens that level again
    await p.evaluate(() => { document.querySelector('#ov').hidden = true; window.OREN.showMap(); }); await sleep(200);
    const lvr = await p.evaluate(async () => { const O = window.OREN; const lv = O.ALLLV[0]; window.__lv = null; O.startLevel = l => { window.__lv = l.id; }; const DL = window.DAYLOG; if (DL.cur()) DL.end('b');
      const d = window.TAL.dailyEnsure(); d.t = ['rw:add']; d.done = [0]; d.q = []; DL.add(O.today(), [600, 'lv:' + lv.id, 0, 1, 4, 0, 'q']); O.showMap(); return lv.id; }); await sleep(300);
    await p.locator('#sHome .bigbtn.huge').click({ force: true }).catch(() => {}); await sleep(300);
    ok('#2256 a math level left in the middle, math not in the path: the big play does not restart that level, the path goes on', (await p.evaluate(() => window.__lv)) !== lvr, String(await p.evaluate(() => window.__lv)));
    // math open in the path with another step open: the other step first, the level stays open after it
    await p.evaluate(async ([lvr, ids]) => { const O = window.OREN, DL = window.DAYLOG; document.querySelector('#ov').hidden = true; window.__lv = null; window.__ran.length = 0; if (DL.cur()) DL.end('b');
      const d = window.TAL.dailyEnsure(); d.t = ['math', ids[0]]; d.done = [0, 0]; d.q = []; d.bs = 0; DL.add(O.today(), [602, 'lv:' + lvr, 0, 1, 4, 0, 'q']); O.showMap(); }, [lvr, ids]); await sleep(300);
    await p.locator('#sHome .bigbtn.huge').click({ force: true }).catch(() => {}); await sleep(400);
    ok('#2256 a math level left early, another step open: the other step is offered first, the level stays open after it', await p.evaluate(ids => window.__ran[0] === ids[0] && window.__lv === null && window.TAL.dailyEnsure().t.includes('math'), ids));
    // an earlier day does not count
    await reset(); await sleep(100);
    await p.evaluate(ids => { const O = window.OREN; O.save.alog[O.today()].e = []; const prev = new Date(Date.now() - 864e5), k = prev.getFullYear() + '-' + String(prev.getMonth() + 1).padStart(2, '0') + '-' + String(prev.getDate()).padStart(2, '0');
      O.save.alog[k] = { a: {}, s: 0, k: {}, e: [[600, ids[2], 0, 0, 3, 0, 'q']] }; const d = window.TAL.dailyEnsure(); d.t = ids.slice(0, 3); d.done = [0, 0, 0]; d.q = []; O.showMap(); }, ids); await sleep(200);
    ok('the big play never returns to an activity of an earlier day', (await play())[0] === ids[0]);
    await p.context().close(); }

  // ---------- 8. #2256 synthetic saves: completed, skipped, left early, reloaded; the other choice after an early exit; a step advances once ----------
  { const p = await open();
    await p.evaluate(STUB); const ids = await p.evaluate(PATH);
    const st = () => p.evaluate(() => { const d = window.TAL.dailyEnsure(); return { t: d.t.slice(), done: d.done.slice() }; });
    const reset = () => p.evaluate(() => { document.querySelector('#ov').hidden = true; const d = window.TAL.dailyEnsure(); d.done = d.t.map(() => 0); d.q = []; window.OREN.showMap(); });
    const leaveMid = id => p.evaluate(id => { const DL = window.DAYLOG, O = window.OREN; if (DL.cur()) DL.end('b'); DL.begin(id); DL.cur().n = 3; O.showMap(); }, id);
    const play = async () => { await p.evaluate(() => { window.__ran.length = 0; }); await p.locator('#sHome .bigbtn.huge').click({ force: true }); await sleep(400); return p.evaluate(() => window.__ran.slice()); };
    // left early (first step): the big play starts the OTHER open step, the left one stays open right after it
    await leaveMid(ids[0]); await sleep(200);
    ok('#2256 left early: the big play starts the other choice, not the same activity', (await play())[0] === ids[1]);
    let s0 = await st(); ok('#2256 left early: the left mission stays open in the path (not lost, path length same)', s0.t.length === 3 && s0.t.includes(ids[0]) && s0.done.join() === '1,0,0' && s0.t[s0.done.indexOf(0)] !== ids[1], JSON.stringify(s0));
    // nothing else open: a fresh mission replaces it, the path does not grow (#2899: a finished topic group, e.g. eng-abc, may append its real-world step rw:* by checkRW, that is the existing rule, so rw:* steps are not counted)
    await reset(); await p.evaluate(ids => { const d = window.TAL.dailyEnsure(); d.done = [1, 1, 0]; d.t = ids.slice(0, 3); }, ids); await leaveMid(ids[2]); await sleep(200);
    const r1 = await play(); s0 = await st();
    ok('#2256 left early, nothing else open: a different mission is offered, the path does not grow', r1.length >= 1 && r1[0] !== ids[2] && s0.t.filter(x => !/^rw:/.test(x)).length === 3 && s0.t.length <= 4, JSON.stringify([r1, s0]));
    /* #2899: pin the eng-abc shape every run: when that pick finished its group, checkRW appended rw:eng (4 steps); make sure the path has such a step, so the checks below run on both shapes */
    await p.evaluate(() => { const d = window.TAL.dailyEnsure(); if (!d.t.some(x => /^rw:/.test(x))) { d.t.push('rw:eng'); d.done.push(0); } });
    // completed: advances exactly once, also when finished twice and after a reload
    await reset(); await p.evaluate(() => window.TAL_step(0)); await sleep(300);
    await p.evaluate(() => { const T = window.TAL, d = T.dailyEnsure(), id = d.t[0]; T.record(id, 2); T.record(id, 2); }); await sleep(200);
    s0 = await st(); ok('#2256 a completed step advances the path exactly once (even if recorded twice)', s0.done.filter(x => x === 1).length === 1 && s0.done[0] === 1, JSON.stringify(s0));
    /* a reload: the same browser storage opened in a fresh page (the open() helper wipes storage on every load, so seed it from a snapshot) */
    const snap = await p.evaluate(() => JSON.stringify(Object.fromEntries(Object.keys(localStorage).map(k => [k, localStorage.getItem(k)]))));
    await p.context().close();
    const ctx2 = await b.newContext(L.VIEWPORT); await ctx2.addInitScript(sn => { const o = JSON.parse(sn); try { Object.keys(o).forEach(k => localStorage.setItem(k, o[k])); } catch (e) {} window.__fast = true; window.__noFamily = true; window.__moments = false; }, snap);
    const p2 = await ctx2.newPage(); p2.on('pageerror', e => errs.push(e.message)); await p2.goto(L.URL); await L.noCoach(p2); await p2.waitForFunction(() => window.TAL && window.TAL.S); await sleep(500);
    const st2 = () => p2.evaluate(() => { const d = window.TAL.dailyEnsure(); return { t: d.t.slice(), done: d.done.slice() }; });
    const s1 = await st2(); ok('#2256 after a reload the completed step is still done once and the next step is the next one', s1.done.filter(x => x === 1).length === 1 && s1.t.join() === s0.t.join(), JSON.stringify([s0, s1]));
    // skipped (put aside, done=2) never counts as completed and is not offered again
    await p2.evaluate(() => { const d = window.TAL.dailyEnsure(); d.done[1] = 2; window.OREN.showMap(); }); await sleep(300);
    const nx = await p2.evaluate(() => { const d = window.TAL.dailyEnsure(); return d.t[d.done.findIndex(x => !x)]; });
    ok('#2256 a skipped step is not completed and the path goes on to the next open one', nx === s1.t[2] && (await st2()).done.slice(0, 3).join() === '1,2,0', nx);
    await ctx2.close(); }

  ok('no page errors', errs.length === 0, errs.join(' | ').slice(0, 300));
  await b.close(); L.finish('choices', res);
})().catch(e => { res.forEach(r => console.log(r)); console.log('FAIL crashed — ' + e.message); console.log('RESULT choices 0 1'); process.exitCode = 1; });
