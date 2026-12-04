// Batch #1158 (ideas 10, 13, 15, 16, 23 of #673): game feel and friend reactions. Called by feel.test.js (same browser, own pages).
//  #1012 the friend's mood moves with the day (fake clock): sleepy in the morning, bouncy after a finished mission, no text / button / sound
//  #1013 after 2 misses on a question the friend says ONE calm line, once per mission, and the help ladder goes on
//  #1014 every tappable button of every screen sinks on a press and bounces on release (walk of every screen); reduced motion respected
//  #1015 every screen change has ONE short transition (< 0.5 s) that never swallows a tap (walk of every screen); reduced motion respected
//  #1017 a small 'new' dot on every building / activity never tried: gone after the first visit (saved, synced); old saves do not mark played things
const W = require('./walk'), S = require('../ci/screens');
const IDS = require('../ci/universe.json').screens;
module.exports = async function run(b, L, ok, res) {
  const sleep = L.sleep;
  const mk = async (o = {}) => {
    const c = await b.newContext(Object.assign({}, L.VIEWPORT, o.ctx || {}));
    await c.addInitScript(f => { try { localStorage.clear(); } catch (e) {} window.__noFamily = true; window.__listen = false; window.__fast = f; }, o.fast !== false);
    const p = await c.newPage(); p.errs = []; p.on('pageerror', e => p.errs.push(e.message)); p.on('dialog', d => d.dismiss());
    await p.goto(L.URL); await L.noCoach(p);
    await p.evaluate(() => { const O = window.OREN, T = window.TAL; O.save.story.intro = 1; T.S().prof = { an: 'cat', col: '#3a8fc4', love: 'art' }; O.showMap(); });
    await sleep(200); return p;
  };
  const errs = [];

  // ================= #1012 the friend's mood follows the day =================
  { const m = await mk();
    const read = async (hh, done) => { await m.clock.setFixedTime(new Date(2026, 11, 4, hh, 30));
      return m.evaluate(done => { const T = window.TAL, F = window.FRIEND, d = T.dailyEnsure(); d.t = ['math', 'math']; d.done = [done ? 1 : 0, 0]; F.unmount();
        const n = F.log.length, s = F.said.length; F.mount(); const e = document.querySelector('.frc'), f = e.querySelector('.frs');
        return { sleepy: e.classList.contains('sleepy'), bouncy: e.classList.contains('bouncy'), anim: getComputedStyle(f).animationName, dur: parseFloat(getComputedStyle(f).animationDuration),
          ctl: e.querySelectorAll('button,a,input,[onclick]').length, kids: e.children.length, text: F.log.length - n, said: F.said.length - s, bub: e.querySelector('.frb').hidden }; }, done); };
    const a = await read(7, false), c = await read(14, false), d = await read(14, true), e = await read(7, true);
    ok('#1012 morning, nothing finished yet: the friend is sleepy (slower, calmer movement than the plain one)', a.sleepy && !a.bouncy && a.dur > c.dur && c.dur > 0, JSON.stringify({ a, c }));
    ok('#1012 afternoon, nothing finished: plain movement (neither sleepy nor bouncy)', !c.sleepy && !c.bouncy, JSON.stringify(c));
    ok('#1012 after a finished mission the friend is bouncy (faster movement), also in the morning', d.bouncy && !d.sleepy && d.dur < c.dur && e.bouncy && !e.sleepy, JSON.stringify({ d, e, c }));
    ok('#1012 no new text, button or sound: no line said or logged, no control, the bubble stays shut, same two parts as before', [a, c, d, e].every(x => x.text === 0 && x.said === 0 && x.ctl === 0 && x.kids === 2 && x.bub), JSON.stringify([a, c, d, e]));
    await m.emulateMedia({ reducedMotion: 'reduce' }); const r1 = await read(7, false), r2 = await read(14, true);
    ok('#1012 reduced motion: the moods stand still', r1.anim === 'none' && r2.anim === 'none', JSON.stringify({ r1, r2 }));
    errs.push(...m.errs); await m.context().close(); }

  // ================= #1013 after two misses the friend says it is hard for him too =================
  { const h = await mk();
    const open = async () => { await h.evaluate(() => { window.TAL.ACT['read-first'].run(() => window.TAL.openHub()); }); await h.waitForFunction(() => window.__quiz && window.__quiz.wrap.isConnected && window.__quiz.i === 0, null, { timeout: 8000 }); };
    const miss = async () => { await h.waitForFunction(() => !(window.OREN.tapTooSoon && window.OREN.tapTooSoon()), null, { polling: 50 });
      return h.evaluate(() => { const q = window.__quiz, ch = [...q.wrap.querySelector('.chs').children], k = ch.findIndex((x, j) => j !== q.ans && !x.disabled); ch[k].click();
        const F = window.FRIEND, hq = document.querySelector('#sTal .helpq'); return { n: F.log.filter(x => x === F.HARD).length, said: F.said.filter(x => x === window.TAL.spk(F.HARD)).length,
          step: hq && hq._help ? hq._help.step : -1, ctl: document.querySelectorAll('.frc button').length, hq: document.querySelectorAll('#sTal .helpq').length, hard: F.HARD }; }); };
    const next = i => h.waitForFunction(i => window.__quiz && window.__quiz.wrap.isConnected && window.__quiz.i === i && !window.OREN.tapTooSoon(), i, { timeout: 8000, polling: 50 });
    await open(); const m1 = await miss(); const m2 = await miss();
    ok('#1013 the line exists, in Hebrew with nikud, one calm sentence', typeof m2.hard === 'string' && /[\u05b0-\u05c7]/.test(m2.hard) && /קָשֶׁה/.test(m2.hard) && !/[A-Za-z]/.test(m2.hard) && m2.hard.length < 60, String(m2.hard));
    ok('#1013 one miss: no such line yet; two misses on the question: the friend says it, once, aloud in his voice', m1.n === 0 && m2.n === 1 && m2.said === 1, JSON.stringify({ m1, m2 }));
    ok('#1013 it leads into the existing help steps (the help ladder is at its answer step) and adds no button', m2.step >= 3 && m2.ctl === 0 && m2.hq === m1.hq && m1.hq === 1, JSON.stringify({ m1, m2 }));
    await next(1); await miss(); const m4 = await miss();
    ok('#1013 at most once per mission: two more misses on the next question do not say it again', m4.n === 1, JSON.stringify(m4));
    await open(); await miss(); const m5 = await miss();
    ok('#1013 a new mission may say it once again', m5.n === 2, JSON.stringify(m5));
    ok('#1013 it is in the pregen lists (spoken in the friend\'s voice)', await h.evaluate(() => { const F = window.FRIEND; return F.voiceList().includes(F.HARD) && F.speakList().includes(F.HARD); }));
    errs.push(...h.errs); await h.context().close(); }

  // ================= #1014 buttons sink and bounce (every screen) =================
  { const g = await mk();
    const press = () => g.evaluate(() => { const vis = e => e.offsetParent !== null && getComputedStyle(e).visibility !== 'hidden' && !e.disabled && e.getBoundingClientRect().width > 0;
      const bs = [...document.querySelectorAll('button,[role=button]')].filter(vis), bad = [];
      for (const e of bs) { const t = (e.id ? '#' + e.id : '') + '.' + String(e.className).split(' ')[0]; e.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true, composed: true, pointerType: 'touch' }));
        const sc = parseFloat(getComputedStyle(e).scale); const down = e.classList.contains('prs') && sc < 1;
        document.dispatchEvent(new PointerEvent('pointerup', { bubbles: true, pointerType: 'touch' }));
        const up = !e.classList.contains('prs') && e.getAnimations().some(a => a.id === 'btnbounce');
        e.getAnimations().forEach(a => a.id === 'btnbounce' && a.cancel()); if (!down) bad.push(t + ' (no sink)'); else if (!up) bad.push(t + ' (no bounce)'); }
      return { n: bs.length, bad }; });
    let seen = 0;
    const w = await W.walkScreens(IDS, async id => { await S.SCREENS_OPEN[id](g); await sleep(250); }, async id => { const r = await press(); seen += r.n; return r.n === 0 ? 'no button found' : r.bad.length ? [...new Set(r.bad)].slice(0, 6).join(', ') : true; });
    res.push(W.walkLine('#1014 every tappable button on every screen sinks on press and bounces on release', w));
    ok('#1014 the walk really pressed buttons (not an empty walk)', seen >= IDS.length * 2, String(seen));
    // a real mouse press, then released away from the button (no click): the button is smaller while held and back to normal after the bounce
    await S.SCREENS_OPEN.sHome(g); await sleep(300);
    const box = await g.evaluate(() => { const e = document.querySelector('#btnMusic') || document.querySelector('#sHome button'); e.id = e.id || 'pressme'; const r = e.getBoundingClientRect(); return { id: e.id, x: r.x + r.width / 2, y: r.y + r.height / 2 }; });
    await g.mouse.move(box.x, box.y); await g.mouse.down(); await sleep(150);
    const held = await g.evaluate(id => parseFloat(getComputedStyle(document.getElementById(id)).scale), box.id);
    await g.mouse.move(2, 2); await g.mouse.up(); await sleep(900);
    const after = await g.evaluate(id => { const e = document.getElementById(id); return { sc: getComputedStyle(e).scale, cls: e.className, anim: e.getAnimations().length }; }, box.id);
    ok('#1014 a real press holds the button smaller, and after release it is back to normal size', held < 1 && (after.sc === 'none' || parseFloat(after.sc) === 1) && !/\bprs\b/.test(after.cls) && after.anim === 0, JSON.stringify({ held, after }));
    await g.emulateMedia({ reducedMotion: 'reduce' });
    const rm = await g.evaluate(() => { const e = document.querySelector('#sHome button'); e.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true, composed: true })); const a = getComputedStyle(e).scale + '/' + e.classList.contains('prs');
      document.dispatchEvent(new PointerEvent('pointerup', { bubbles: true })); const n = e.getAnimations().length; return { a, n }; });
    ok('#1014 reduced motion: a press does not move the button', rm.a === 'none/false' && rm.n === 0, JSON.stringify(rm));
    errs.push(...g.errs); await g.context().close(); }

  // ================= #1015 one short transition on every screen change (every screen) =================
  { const t = await mk({ fast: false });
    await t.evaluate(() => { const w = document.getElementById('wipe'); window.__wl = []; let t0 = 0;
      /* #1809: the overlay time is the delay the game gives the hide timer (wipe.t), not the elapsed wall time, which grows by the event-loop lag on a loaded CI box */
      window.__wd = -1; const st = window.setTimeout; window.setTimeout = function (fn, d, ...r) { if (typeof fn === 'function' && String(fn).includes('wipeEl')) window.__wd = d; return st.call(this, fn, d, ...r); };
      new MutationObserver(() => { if (!w.hidden) { const tile = w.firstElementChild, cs = getComputedStyle(tile), mid = document.elementFromPoint(innerWidth / 2, innerHeight / 2);
          window.__wl.push({ pe: getComputedStyle(w).pointerEvents, thru: !(mid && w.contains(mid)), anim: Math.max(...[...w.children].map(c => parseFloat(getComputedStyle(c).animationDelay) + parseFloat(getComputedStyle(c).animationDuration))) * 1000 }); }
        else if (window.__wl.length) window.__wl[window.__wl.length - 1].ms = window.__wd; }).observe(w, { attributes: true, attributeFilter: ['hidden'] });
      new MutationObserver(() => { t0 = performance.now(); }).observe(w, { attributes: true, attributeFilter: ['style'], subtree: true }); });   // t0 = the last wipe start (an opener that changes screen twice starts two wipes)
    const w = await W.walkScreens(IDS, async id => { await sleep(700); await t.evaluate(() => { window.__wl.length = 0; }); await S.SCREENS_OPEN[id](t); await sleep(900); }, async id => {
      const l = await t.evaluate(() => window.__wl.slice()); if (!l.length) return 'no transition'; const x = l[l.length - 1];
      if (!(x.anim > 0 && x.anim < 500)) return 'animation ' + Math.round(x.anim) + ' ms, not under 500'; if (!(x.ms > 0 && x.ms < 500)) return 'overlay stays ' + Math.round(x.ms) + ' ms, not under 500';
      return x.pe === 'none' && x.thru ? true : 'it covers taps (pointer-events ' + x.pe + ')'; });
    res.push(W.walkLine('#1015 every screen change has one transition under half a second that does not swallow a tap', w));
    await t.emulateMedia({ reducedMotion: 'reduce' }); await sleep(700); await t.evaluate(() => { window.__wl.length = 0; }); await S.SCREENS_OPEN.sKing(t); await sleep(300);
    ok('#1015 reduced motion: no transition at all', (await t.evaluate(() => window.__wl.length)) === 0);
    errs.push(...t.errs); await t.context().close(); }

  // ================= #1017 a 'new' dot on what he has not tried =================
  { const dots = p => p.evaluate(() => { const r = {}; document.querySelectorAll('#sTal .bld,#sTal .actc').forEach(e => { const n = e.querySelector('.nm,.an').textContent.trim(); r[n] = { dot: !!e.querySelector('.newdot'), txt: (e.querySelector('.newdot') || { textContent: '' }).textContent, locked: e.classList.contains('lockb') }; }); return r; });
    const click = (p, sel, i = 0) => p.evaluate(([s, i]) => { document.querySelectorAll(s)[i].click(); }, [sel, i]);
    const hub = async p => { await p.evaluate(() => { document.querySelector('#ov').hidden = true; window.TAL.openHub(); }); await sleep(150); };
    const group = async p => { await hub(p); await click(p, '#sTal .gdoor'); await sleep(200); };
    const n = await mk();
    await group(n); const d1 = await dots(n); const bk = Object.keys(d1), open1 = bk.filter(k => !d1[k].locked);
    ok('#1017 fresh save: every building of the door that can be opened has a dot, and the dot has no text', bk.length >= 2 && open1.length >= 1 && open1.every(k => d1[k].dot && d1[k].txt === ''), JSON.stringify(d1));
    await click(n, '#sTal .bld:not(.lockb)'); await sleep(250); const a1 = await dots(n), ak = Object.keys(a1);
    ok('#1017 inside a building every activity he has not tried has a dot', ak.length >= 2 && ak.every(k => a1[k].dot && a1[k].txt === ''), JSON.stringify(a1));
    await click(n, '#sTal .actc'); await sleep(300);
    const seenKeys = await n.evaluate(() => Object.keys(window.OREN.save.seen).filter(k => /^v:/.test(k)));
    ok('#1017 the first visit is saved (in the synced save.seen map), for the activity and for the building', seenKeys.length >= 2 && await n.evaluate(() => Object.values(localStorage).some(v => /"v:/.test(v))), seenKeys.join(','));
    await group(n); const d2 = await dots(n); const first = Object.keys(d2).find(k => !d2[k].locked);
    ok('#1017 after the first visit the building has no dot; the other buildings still have theirs', !d2[first].dot && Object.keys(d2).filter(k => !d2[k].locked && k !== first).every(k => d2[k].dot), JSON.stringify(d2));
    await click(n, '#sTal .bld:not(.lockb)'); await sleep(250); const a2 = await dots(n); const ak2 = Object.keys(a2);
    ok('#1017 ...and inside it, the activity he opened has no dot, the others keep theirs', !a2[ak2[0]].dot && ak2.slice(1).every(k => a2[k].dot), JSON.stringify(a2));
    // synced: the other device's visit comes in through the merge and clears the dot here
    const key = seenKeys.find(k => /^v:/.test(k) && !/^v:b:/.test(k));
    const other = await mk(); await group(other); await click(other, '#sTal .bld:not(.lockb)'); await sleep(250); const first1 = Object.keys(await dots(other))[0];
    await other.evaluate(k => { window.OREN.mergeIn({ seen: { [k]: 1 } }); }, key); await group(other); await click(other, '#sTal .bld:not(.lockb)'); await sleep(250); const sy = await dots(other);
    ok('#1017 a visit made on another device (arrives through the sync merge) clears the dot here too, the other activities keep theirs', !sy[first1].dot && Object.keys(sy).slice(1).every(k => sy[k].dot) && await other.evaluate(() => window.OREN.MERGE.seen === 'union'), JSON.stringify(sy));
    errs.push(...n.errs, ...other.errs); await n.context().close(); await other.context().close();
    // an old save: things he already played are not new (no 'v:' marks at all, only the activity records)
    const o = await mk(); await o.evaluate(() => { const T = window.TAL; T.S().tl['read-first'] = { s: 2, n: 3, b: 0 }; T.S().tl['read-pw'] = { s: 1, n: 1, b: 0 }; window.OREN.persist(); });
    await group(o); const od = await dots(o); const readB = Object.keys(od)[0];
    ok('#1017 old save: a building where he played something has no dot (the first building of the first door is the reading house)', !od[readB].dot && Object.keys(od).slice(1).some(k => !od[k].locked && od[k].dot), JSON.stringify(od));
    await click(o, '#sTal .bld:not(.lockb)'); await sleep(250); const oa = await dots(o); const names = await o.evaluate(() => [window.TAL.ACT['read-first'].name, window.TAL.ACT['read-pw'].name, window.TAL.ACT['read-wp'].name]);
    ok('#1017 old save: the activities he played have no dot, an untried one has', !oa[names[0]].dot && !oa[names[1]].dot && oa[names[2]].dot, JSON.stringify(oa));
    errs.push(...o.errs); await o.context().close(); }

  ok('batch #1158: no page errors', !errs.length, errs.slice(0, 3).join(' | '));
};
