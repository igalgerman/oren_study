// #6565: a parent tab left open while another device's newer settings arrive (the family sync, mergeIn) must still save a tap.
// Walks EVERY tab of the parent panel (MORE in talents.js): a new tab needs a probe here (or a line in NONE), else the walk fails.
// A probe: open the tab, the other device changes settings, tap the control drawn BEFORE that, check the tap is saved AND the other change stays.
// Usage: node tests/setsync.test.js
const L = require('./lib');
const fs = require('fs'), path = require('path'); const { chromium } = require('playwright'); const { walkScreens, walkLine } = require('./walk');
const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
const TABS = [...fs.readFileSync(path.join(L.ROOT, 'talents.js'), 'utf8').match(/^const MORE=(\[.*\]);/m)[1].matchAll(/\['(\w+)',/g)].map(m => m[1]);
/* tabs with no family setting to change: read only (full, iss, map is in PROBES), actions on the progress (try, back, prog) or on the device (perm) */
const NONE = ['full', 'iss', 'try', 'perm', 'back', 'prog'];

/* one probe = [name, other (the other device's change, edits the copy of the save), tap (in the open tab), saved (true when the tap is in the save), kept (the other device's change is there)] */
const btn = (t, root = 'details[open]') => `[...document.querySelectorAll('#sPar ${root} button')].find(x => x.textContent.includes('${t}'))`;
const chip = (row, t) => `[...document.querySelectorAll('#sPar details[open] ${row} button')].find(x => x.textContent.trim() === '${t}')`;
const rowChip = (label, t) => `[...[...document.querySelectorAll('#sPar details[open] .popt')].find(r => r.textContent.includes('${label}')).querySelectorAll('button')]${t ? `.find(x => x.textContent.includes('${t}'))` : '[0]'}`;
const tap = sel => `(${sel}).click()`;
const mk = 's => { s.set.zz = 7; }';   /* a setting no tap here is about: it must survive the tap */
const KEPT = 's => s.set.zz === 7';
const P = (name, other, doTap, saved, kept = KEPT, pre = '') => ({ name, other, doTap, saved, kept, pre });
const PROBES = {
  time: [
    P('no limit', mk, tap(btn('ללא הגבלה')), 's => !!(s.set.lim.today && s.set.lim.today.none)'),
    P('like every day', `s => { s.set.lim.daily = 45; }`, tap(btn('כמו כל יום')), 's => s.set.lim.today == null', 's => s.set.lim.daily === 45'),
    P('end now', mk, tap(btn('לסיים עכשיו')), 's => !!(s.set.lim.today && s.set.lim.today.min != null && !s.set.lim.today.none)'),
    P('grant', `s => { s.set.lim.daily = 45; }`, tap(`document.querySelector('#sPar .pbig .bigbtn')`), 's => !!(s.set.lim.today && s.set.lim.today.add > 0)', 's => s.set.lim.daily === 45'),
    P('daily minutes', `s => { s.set.lim.bed = 21; }`, tap(rowChip('דקות ביום', '60')), 's => s.set.lim.daily === 60', 's => s.set.lim.bed === 21'),
    P('bed hour', `s => { s.set.lim.daily = 45; }`, tap(rowChip('לא לשחק אחרי', '20:00')), 's => s.set.lim.bed === 20', 's => s.set.lim.daily === 45'),
    /* the other device flips the SAME switch: the tap still ends in the opposite of what the panel showed */
    P('finish switch (shown on)', `s => { s.set.lim.nofin = 1; s.set.zz = 7; }`, tap(btn('לסיים את מה שהתחיל')), 's => s.set.lim.nofin === 1'),
    P('stop-when-done switch (shown off)', `s => { s.set.lim.stopDone = 1; s.set.zz = 7; }`, tap(btn('לעצור אותו')), 's => s.set.lim.stopDone === 1'),
  ],
  rem: [
    P('pause now (shown: playing)', `s => { s.set.pz = { on: 1, t: Date.now(), to: 'kid', by: 'other' }; s.set.zz = 7; }`, tap(`document.querySelector('#sPar .hpzbtn')`), 's => !!(s.set.pz && s.set.pz.on)'),
    P('reminder', mk, tap(`document.querySelector('#sPar details[open] .pbig .bigbtn:not(.hpzbtn)')`), `s => !!(s.set.rem && s.set.rem.k)`),
  ],
  tmpl: [P('save template', mk, tap(btn('שמירת התבנית')), 's => Array.isArray(s.set.plan)')],
  know: [P('know answer', `s => { s.set.zz = 7; }`, `document.querySelector('#sPar details[open] .knq button[data-yes="1"]').click()`, `s => Object.values((s.kn || {}).pl || {}).includes(1)`)],
  /* the pace button does not save by itself (with or without a sync): the next save carries it, so one is made here */
  learn: [P('pace', mk, `${tap(btn('מהיר'))}; window.OREN.persist()`, 's => s.lrn.pf.pace === 2')],
  voice: [P('voice ok', mk, tap(btn('הקול טוב')), 's => !!s.set.voiceOk')],
  parts: [
    P('gradual opening (shown off)', `s => { s.set.grad = Object.assign({}, s.set.grad, { on: 1, base: 4, extra: 1 }); s.set.zz = 7; }`, tap(rowChip('מצב:')), 's => s.set.grad.on === 1', 's => s.set.zz === 7 && s.set.grad.extra === 1 && s.set.grad.base === 4'),
    P('open every', `s => { s.set.grad = Object.assign({}, s.set.grad, { on: 1, extra: 3 }); }`, tap(rowChip('בניין חדש כל', '7')), 's => s.set.grad.every === 7', 's => s.set.grad.extra === 3', 'window.TAL.S().set.grad = { on: 1, every: 2, base: 0, extra: 0, order: null, seen: 0 }'),
    P('building off', mk, tap(`document.querySelector('#sPar details[open] .pbld .pchip.on')`), 's => Object.keys(s.set.hide).length === 1'),
    P('activity off', mk, tap(`document.querySelector('#sPar details[open] .pacts .pchip.on')`), 's => Object.keys(s.set.offA).length === 1'),
    P('world off', mk, tap(`[...document.querySelectorAll('#sPar details[open] .psec')].find(x => x.querySelector('h3').textContent === 'עולמות החשבון').querySelector('.pchip.on')`), 's => Object.keys(s.set.offW).length === 1'),
    P('daily tasks switch (shown on)', `s => { s.set.noDaily = 1; s.set.zz = 7; }`, tap(rowChip('משימות היום')), 's => s.set.noDaily === 1'),
    P('friend visits switch (shown on)', `s => { s.set.noTrio = 1; s.set.zz = 7; }`, tap(rowChip('ביקורים של החברים')), 's => s.set.noTrio === 1', KEPT, 'window.TAL.S().set.noTrio = 0'),
    P('all levels switch (shown off)', `s => { s.set.all = true; s.set.zz = 7; }`, tap(rowChip('כל השלבים פתוחים')), 's => s.set.all === true'),
  ],
  health: [
    P('water off', `s => { s.set.hl = { brk: 30 }; }`, tap(btn('מים')), 's => !!(s.set.hl.off && s.set.hl.off.water)', 's => s.set.hl.brk === 30'),
    P('break every', mk, tap(chip('.popt', '15 דק׳')), 's => s.set.hl.brk === 15'),
  ],
  read: [
    P('reading mode', `s => { s.set.rh = { w: 45 }; }`, tap(btn('קורא לבד')), `s => s.set.rh.m === 'alone'`, 's => s.set.rh.w === 45'),
  ],
  words: [P('save words', mk, `document.querySelector('#sPar details[open] .pdwords input').value = 'abc'; ${tap(btn('שמירה'))}`, `s => !!(s.set.words && s.set.words.n && s.set.words.n[0] === 'abc')`)],
  skip: [P('skip off', mk, tap(chip('.skset', 'כבוי')), `s => s.set.skip === 'off'`)],
  map: [P('reviewed mark', mk, `document.querySelector('#sPar details[open] .cmrow input[type=checkbox]').click()`, `s => Object.keys(s.set.reviewed || {}).length === 1`)],
  set: [P('password change', mk, `const i = [...document.querySelectorAll('#sPar details[open] input[type=password]')]; i[0].value = i[1].value = 'wxyz'; ${tap(btn('שמירת סיסמה'))}`, `s => !!s.set.pw && s.set.pw !== 'old'`)],
};

(async () => {
  const b = await chromium.launch(); const errs = [];
  const open = async (id) => {
    const ctx = await b.newContext(L.VIEWPORT); await ctx.addInitScript(() => { window.__fast = true; window.__noFamily = true; });
    const p = await ctx.newPage(); p.setDefaultTimeout(5000); p.on('pageerror', e => errs.push(id + ': ' + e.message));
    await p.goto(L.URL); await L.noCoach(p);
    await p.evaluate(() => { const O = window.OREN, T = window.TAL; O.save.story.intro = 1; T.S().prof = { an: 'cat', col: '#3a8fc4', love: 'art' }; T.S().set.pw = 'old'; T.S().set.lim = { daily: 30, today: { d: O.today(), min: 40 } }; O.say = () => { }; O.persist(); O.showMap(); });
    return { ctx, p };
  };
  const probe = async (id, x) => {
    const { ctx, p } = await open(id);
    try {
      if (x.pre) await p.evaluate(`(() => { ${x.pre}; window.OREN.persist(); })()`);
      await p.evaluate(id => window.TAL.parentPanel(id), id);
      await p.waitForSelector('#sPar details[open] .pdin > *', { state: 'attached' });
      await p.evaluate(() => document.querySelectorAll('#sPar details[open] details').forEach(d => { d.open = true; }));
      /* the other device's newer settings arrive, the panel is not redrawn */
      await p.evaluate(`(() => { const O = window.OREN, o = JSON.parse(JSON.stringify(O.save)); (${x.other})(o); o.setT = (+O.save.setT || 0) + 100000; O.mergeIn(o); })()`);
      await p.evaluate(`(() => { ${x.doTap}; })()`); await L.sleep(150);
      return await p.evaluate(`(() => { const s = JSON.parse(localStorage.getItem('oren4-v1')); return (${x.saved})(s) ? (${x.kept})(s) ? '' : 'the other device\\'s setting was lost' : 'the tap was not saved'; })()`);
    } finally { await ctx.close(); }
  };
  const w = await walkScreens(TABS, async () => { }, async id => {
    if (NONE.includes(id)) return true;
    if (!PROBES[id]) return 'no probe for this tab';
    const bad = [];
    for (const x of PROBES[id]) { let r; try { r = await probe(id, x); } catch (e) { r = String(e.message).split('\n')[0]; } if (r) bad.push(x.name + ' (' + r + ')'); }
    return bad.length ? bad.join('; ') : true;
  });
  res.push(walkLine('a tap after a synced settings change is saved, on every parent tab', w));
  ok('no page errors', !errs.length, errs.join(' | '));
  await b.close(); L.finish('setsync', res);
})().catch(e => { console.error(e); L.finish('setsync', res.concat(['FAIL crashed: ' + e.message])); });
