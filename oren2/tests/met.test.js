// #3191 story map: an introduction plays once and is remembered (reload, second device); the Mixer and every mission family use ONE memory (save.met). Synthetic data only.
const L = require('./lib');
const { chromium } = require('playwright'); const sleep = ms => new Promise(r => setTimeout(r, ms));
const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
(async () => { const b = await chromium.launch(); const ctx = await b.newContext(L.VIEWPORT); /* a new context starts with empty storage: no clear here (an init script runs again on reload, and a lost sessionStorage guard wiped the save on CI, #1092) */ await ctx.addInitScript(() => { window.__fast = true; window.__noFamily = true; });
  const p = await ctx.newPage(); const errs = []; p.on('pageerror', e => errs.push(e.message)); await p.goto(L.URL); await p.waitForFunction(() => window.TAL && window.TAL.S); await sleep(300);
  await p.evaluate(() => { const O = window.OREN, T = window.TAL; O.save.story.intro = 1; T.S().prof = { an: 'cat', col: '#3a8fc4', love: 'art' }; delete O.save.frk; delete O.save.met; delete O.save.mixIntro; }); await L.noCoach(p);
  const r = await p.evaluate(async () => { const O = window.OREN, F = window.FRIEND; const w = ms => new Promise(r => setTimeout(r, ms)); const out = {};
    F.mount(); F.reset(); out.fresh = F.families().filter(x => x.met).length;
    // a family (sci-) the first time: its introduction plays; the second entry skips it
    F.log.length = 0; F.question({}, null, { id: 'sci-x', i: 0 }); await w(80); out.first = F.log.includes(F.KINDS.find(k => k.k === 'know').intro); out.met1 = F.met('know');
    F.log.length = 0; F.question({}, null, { id: 'sci-y', i: 0 }); await w(80); out.second = F.log.includes(F.KINDS.find(k => k.k === 'know').intro);
    // another family still plays its own, once
    F.log.length = 0; F.question({}, null, { id: 'nik-x', i: 0 }); await w(80); out.other = F.log.includes(F.KINDS.find(k => k.k === 'nik').intro);
    // the Mixer's opening uses the same memory
    out.mixBefore = F.met('mix'); O.save.mixIntro = 1; out.mixAfter = F.met('mix'); delete O.save.mixIntro; out.mixOld = (O.save.met || {}).mix;
    O.persist(); return out; });
  ok('fresh save: no family met', r.fresh === 0, r.fresh); ok('first entry of a family plays its introduction and remembers it', r.first && r.met1);
  ok('second entry of the same family skips the introduction', r.second === false); ok('a new family plays its introduction', r.other === true);
  ok('the Mixer opening counts as the family "mix" (old flag still honoured)', r.mixBefore === false && r.mixAfter === true);
  // the story map: the chase card lists every family, lit = met
  const m = await p.evaluate(() => { const F = window.FRIEND, O = window.OREN; O.save.mix = { c: 1, s: 1 }; const e = F.openChase(); const all = e ? e.querySelectorAll('.frmap i').length : -1, on = e ? e.querySelectorAll('.frmap i.on').length : -1; const want = F.families().filter(x => x.met).length; e && e.querySelector('button').click(); return { all, on, want, n: F.families().length }; });
  ok('story map shows every family, the met ones lit', m.all === m.n && m.on === m.want && m.on >= 2, JSON.stringify(m));
  // remembered after a refresh
  /* the headless browser sometimes starts a reloaded file:// page with an empty localStorage (a harness flake, as in jump.test.js): put the saved text back and reload again; a game that really drops save.met still fails every try */
  await sleep(400); const raw = await p.evaluate(() => localStorage.getItem('oren4-v1'));
  for (let t = 0; t < 4; t++) { await p.reload(); await p.waitForFunction(() => window.TAL && window.TAL.S); await sleep(300); if (await p.evaluate(() => !!window.OREN.save.t)) break; await p.evaluate(r => localStorage.setItem('oren4-v1', r), raw); }
  const rl = await p.evaluate(() => ({ k: window.FRIEND.met('know'), n: window.FRIEND.met('nik'), e: window.FRIEND.met('eng') })); ok('after a refresh the met families are remembered', rl.k && rl.n && !rl.e, JSON.stringify(rl));
  // a second device: the merge keeps both devices' families (union), never one replacing the other
  const mg = await p.evaluate(() => { const O = window.OREN; O.save.met = { know: 1 }; O.mergeIn({ met: { eng: 1 } }); return JSON.stringify(O.save.met); });
  ok('merge from another device unions the families', /know/.test(mg) && /eng/.test(mg), mg);
  ok('no page errors', errs.length === 0, errs.join(';'));
  await b.close(); console.log(res.join('\n')); L.finish('met', res); })().catch(e => { console.error(e); process.exit(1); });
