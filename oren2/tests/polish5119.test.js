// #5119 polish: the hero builder's continue button is above the ground on a 1366x768 desktop, the path strip on a phone does not run into the
// pause button, and the parent's day view says "all done" only when there was a plan and all of it is done.
const L = require('./lib'); const { chromium } = require('playwright');
const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
const DONE = 'כל המשימות של היום בוצעו';
(async () => {
  const b = await chromium.launch(), errs = [];
  const open = async viewport => {
    const ctx = await b.newContext({ viewport }); await ctx.addInitScript(() => { window.__fast = true; window.__noFamily = true; });
    const p = await ctx.newPage(); p.on('pageerror', e => errs.push(e.message)); p.on('dialog', d => d.dismiss());
    await p.goto(L.URL); await p.waitForFunction(() => window.TAL && window.OREN, null, { timeout: 20000 }); await L.noCoach(p); return p;
  };

  // hero builder, desktop: the first visit (from the start button), every wardrobe tab
  const desk = await open({ width: 1366, height: 768 });
  await desk.click('#btnStart');
  for (let i = 0; i < 12 && await desk.evaluate(() => !document.querySelector('#dlg').hidden); i++) await desk.click('#dNext');
  await desk.waitForSelector('#sStudio .studio'); await desk.waitForTimeout(400);
  const tabs = await desk.locator('#sStudio .wcat').count(), bad = [];
  for (let i = 0; i < tabs; i++) {
    await desk.locator('#sStudio .wcat').nth(i).click(); await desk.waitForTimeout(400);
    const r = await desk.evaluate(() => ({ btn: document.querySelector('#sStudio > .bigbtn').getBoundingClientRect().bottom, ground: document.querySelector('.ground').getBoundingClientRect().top }));
    if (r.btn > r.ground) bad.push(i + ':' + Math.round(r.btn) + '>' + Math.round(r.ground));
  }
  ok('hero builder 1366x768: the continue button is above the ground strip on every tab', tabs > 0 && !bad.length, bad.join(' '));

  // #5446 (#5194): the word under an age number stays readable when the builder is scaled down
  const word = await desk.evaluate(() => parseFloat(getComputedStyle(document.querySelector('#sStudio .frow .fname small')).fontSize));
  ok('hero builder: the word under an age number is 16 px or more', word >= 16, String(word));

  // phone: a path mission's strip and the top bar buttons
  const ph = await open({ width: 390, height: 844 });
  await ph.evaluate(() => { const O = window.OREN, T = window.TAL; O.save.story.intro = 1; T.S().prof = { an: 'cat', col: '#3a8fc4', love: 'art' }; T.S().daily = null; const d = T.dailyEnsure(); d.t = ['ln-math', 'ln-math', 'ln-math']; d.done = [0, 0, 0]; d.ch = 'math'; O.showMap(); window.TAL_step(0); });
  await ph.waitForSelector('#frPath'); await ph.waitForSelector('#btnPause:not([hidden])'); await ph.waitForTimeout(400);
  const hit = await ph.evaluate(() => { const a = document.querySelector('#frPath').getBoundingClientRect();
    return [...document.querySelectorAll('#hud .ibtn')].filter(x => x.offsetParent && getComputedStyle(x).visibility !== 'hidden').filter(x => { const r = x.getBoundingClientRect(); return a.left < r.right && r.left < a.right && a.top < r.bottom && r.top < a.bottom; }).map(x => x.id); });
  ok('phone 390x844 mission: the path strip does not overlap a top bar button', !hit.length, hit.join(','));

  // parent day view
  const par = await open({ width: 390, height: 844 });
  const view = steps => par.evaluate(async done => { const O = window.OREN, T = window.TAL; O.save.story.intro = 1; T.S().prof = { an: 'cat', col: '#3a8fc4', love: 'art' }; T.S().daily = null;
    const d = T.dailyEnsure(); d.t = done.map(() => 'add-0'); d.done = done.slice(); T.parentPanel('day'); await new Promise(r => setTimeout(r, 800)); return document.querySelector('#sPar .pday').textContent; }, steps);
  const none = await view([]);
  ok('parent day view: no path yet does not say all missions are done', !none.includes(DONE), none.slice(0, 120));
  const NOPATH = 'עדיין לא נבחר מסלול להיום';
  ok('#5446 parent day view: with no path yet a line says so', none.includes(NOPATH), none.slice(0, 160));
  ok('#5446 parent day view: with a path that line is not shown', !(await view([0, 0])).includes(NOPATH));
  ok('parent day view: a finished path still says all missions are done', (await view([1, 1])).includes(DONE));
  ok('no page errors', errs.length === 0, errs.join(';'));
  await b.close(); L.finish('polish5119', res); })();
