// Shared helpers for the kid game test suites.
// The page under test is oren2/index.html wrapped in a doctype (tests/.tmp/t.html), built by run.sh.
const path = require('path'), fs = require('fs');
// #284: every suite loads this file; Playwright never runs on the owner's PC, only in CI, a cloud session, or with ALLOW_LOCAL_TESTS=1
if (process.env.CI !== 'true' && process.env.ALLOW_LOCAL_TESTS !== '1' && process.env.CLAUDE_CODE_REMOTE !== 'true') {
  console.error("game suites run in CI only (#284): see the PR's 'tests' check (ALLOW_LOCAL_TESTS=1 to override)"); process.exit(3); }
require('./mute.js');                               // every test browser is silent
/* #2293 a test server never closes an idle connection: after 5 idle seconds (node's default) it did, and when the test process was busy just then the suite's
   next fetch() went out on the dead connection: 'fetch failed' (ECONNRESET), only on a loaded machine. Every suite loads this file, so every server is covered */
{ const http = require('http'), make = http.createServer; http.createServer = function (...a) { const s = make.apply(this, a); s.keepAliveTimeout = 0; return s; }; }
/* #791 ROOT CAUSE FIX: part sources (oren2/*.js, *.css, core.html) hold {{KID_NAME*}} tokens; the build fills them. Every suite loads this file, so
   here every text read of a file under oren2/ (readFileSync, fs.promises.readFile, readFile; Playwright's addScriptTag({path}) too) gets the dummy name
   filled in. A suite added later needs no change. A real name never comes in: only KN.dummy(). tests/kidtokens.test.js fails if a raw token gets through. */
{ const KN = require('../cf/tools/kidname.js'), D = KN.dummy(), R = path.resolve(__dirname, '..') + path.sep;
  const mine = f => { try { return (typeof f === 'string' || f instanceof URL) && path.resolve(f instanceof URL ? require('url').fileURLToPath(f) : f).startsWith(R); } catch (e) { return false; } };
  const fix = (f, o, r) => { const enc = typeof o === 'string' ? o : o && o.encoding;
    if (!mine(f)) return r;
    if (enc && typeof r === 'string' && r.includes('{{KID_NAME')) return KN.fill(r, D);
    if (!enc && Buffer.isBuffer(r) && /\.(js|css|html)$/.test(String(f)) && r.includes('{{KID_NAME')) return Buffer.from(KN.fill(r.toString('utf8'), D), 'utf8');
    return r; };
  const rs = fs.readFileSync; fs.readFileSync = function (f, o) { return fix(f, o, rs.apply(this, arguments)); };
  const pr = fs.promises.readFile; fs.promises.readFile = async function (f, o) { return fix(f, o, await pr.apply(this, arguments)); };
  const rf = fs.readFile; fs.readFile = function (f, o, cb) { const c = typeof o === 'function' ? o : cb, oo = typeof o === 'function' ? undefined : o;
    return rf.call(this, f, ...(oo === undefined ? [] : [oo]), (e, r) => c(e, e ? r : fix(f, oo, r))); }; }
/* #1604 no test page ever posts to the production play log: every browser a suite launches gets a stub for https://<anything>oren-game.pages.dev/api/log
   (answers 204 and writes the hit down); a suite that checks the sending itself routes that address on its own (a later route wins), so only a stray post
   reaches this stub (a later catch-all route, e.g. a route for every address, must fulfill the prod /api/log address itself or the post falls through to the network), and the suite then fails at exit with the list. L.prodLogHits() / L.prodLogClear() let the guard's own test read and reset the list. */
const PROD_LOG_HITS = [];
{ const PROD = /^https?:\/\/([^/]*\.)?oren-game\.pages\.dev\/api\/log(\/|\?|$)/;
  const guard = async c => { await c.addInitScript(() => { window.__hand = true; });   // the suites drive the page by code, so they count as touched; handsync.test.js sets it to false and uses real taps
    await c.route(u => PROD.test(u.toString()), r => { PROD_LOG_HITS.push(r.request().method() + ' ' + r.request().url().slice(0, 80));
    r.fulfill({ status: 204, headers: { 'access-control-allow-origin': '*', 'access-control-allow-headers': '*' } }); }); return c; };
  try { const { chromium } = require('playwright'), launch = chromium.launch.bind(chromium);
    chromium.launch = async function (...a) { const b = await launch(...a), nc = b.newContext.bind(b);
      b.newContext = async (...x) => guard(await nc(...x)); return b; };
  } catch (e) { /* no playwright in this suite: nothing to guard */ }
  process.on('exit', () => { if (PROD_LOG_HITS.length) { console.log('FAIL #1604 a test page posted to the production play log: ' + PROD_LOG_HITS.slice(0, 5).join(' | ')); process.exitCode = 1; } }); }
const ROOT = path.resolve(__dirname, '..');          // oren2/
const TMP = path.join(__dirname, '.tmp');
const PAGE = path.join(TMP, 't.html');
const SHOTDIR = path.join(TMP, 'shots');
const wrap = html => '<!doctype html><html lang="he" dir="rtl"><head><meta charset="utf-8">' +
  '<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover"></head><body>' + html + '</body></html>';
if (!fs.existsSync(PAGE)) { fs.mkdirSync(TMP, { recursive: true }); fs.writeFileSync(PAGE, wrap(fs.readFileSync(path.join(ROOT, 'index.html'), 'utf8'))); }
const sleep = ms => new Promise(r => setTimeout(r, ms));
// screenshots only when SHOTS=1 (they are slow and only useful for eyeballing)
function shot(page, opts) {
  if (!process.env.SHOTS) return Promise.resolve();
  fs.mkdirSync(SHOTDIR, { recursive: true });
  return page.screenshot(opts);
}
// print PASS/FAIL lines + a RESULT summary line, set exit code
function finish(name, lines) {
  const pass = lines.filter(l => /^PASS/.test(l)).length, fail = lines.filter(l => /^FAIL/.test(l)).length;
  lines.forEach(l => console.log(l));
  console.log(`RESULT ${name} ${pass} ${fail}`);
  if (fail || !pass) process.exitCode = 1;
}
const variant = process.argv[2] || 'desktop';
const VIEWPORT = variant === 'phone' ? { viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true } : { viewport: { width: 1366, height: 768 } };
module.exports = { prodLogHits: () => PROD_LOG_HITS.slice(), prodLogClear: () => { PROD_LOG_HITS.length = 0; }, ROOT, TMP, PAGE, URL: 'file://' + PAGE, SHOTDIR, wrap, sleep, shot, finish, variant, VIEWPORT };
// the pointing guide (coach marks), the first-time home tour and the place intros can cover dialogs mid-test; switch them off once the page is up
/* #2661 fixed clock: pins the page's calendar day (default 2031-01-03, not a #685 ask-break day: dayNum % 3 != 0) at TEST_HOUR:00; it still ticks.
   A test that reads the date or walks the day's path uses this on its context/page (oren2/ci/check_bare_date.py fails on a bare Date() without it). */
module.exports.fixedClock = async (x, day = '2031-01-03') => { const [y, m, d] = day.split('-').map(Number);
  await x.addInitScript(([y, m, d, h]) => { const D = Date, off = new D(y, m - 1, d, h, 0, 0).getTime() - D.now();
    const F = function (...a) { return a.length ? new D(...a) : new D(D.now() + off); }; F.prototype = D.prototype; F.UTC = D.UTC; F.parse = D.parse; F.now = () => D.now() + off; window.Date = F; }, [y, m, d, +(process.env.TEST_HOUR || 10)]); };
module.exports.noCoach = async page => { await page.waitForFunction(() => window.TAL && window.TAL.S, null, { timeout: 15000 }); await page.evaluate(() => { window.TAL.S().set.noTrio = 1; /* #1558 the block trio's first meeting would cover every other suite's home; trio.test.js turns it on */ window.TAL.S().coach = { home: 99, hub: 99, group: 99, map: 99, tour: 1, 'i-city': 1, 'i-map': 1, 'i-king': 1, 'i-arc': 1 }; }); };
// a lesson: answer the example (any answer; after two wrong ones the right one lights up), then "now it's your turn"
// (#267: a hands-on board is tapped first, one marked step at a time)
module.exports.doLesson = async page => { for (let k = 0; k < 40; k++) { if (await page.locator('#sLearn').isHidden()) return;
  const n = page.locator('#sLearn .mbh .nxt, #sLearn .tfh .nxt'); if (await n.count()) { await n.first().click(); await sleep(60); continue; }
  const b = page.locator('#sLearn .btnrow .bigbtn'); if (await b.count()) await b.click(); else await page.locator('#sLearn .lch .chb:not([disabled])').first().click(); await sleep(200); } };
/* #6242 the website as Cloudflare Pages serves it: static files from cf/dist/site, the other paths from the worker module w (same shape as the module) */
module.exports.site = w => ({ default: require('../ci/pages_site.js').site(path.join(ROOT, 'cf', 'dist', 'site'), w.default) });
/* #791: a part source holds kid-name tokens; load it (node, global window) with the dummy name filled in, like the build does. Returns its module.exports. */
module.exports.loadSrc = f => { const KN = require('../cf/tools/kidname.js'), m = { exports: {} };
  new Function('window', 'module', 'exports', KN.fill(fs.readFileSync(path.join(ROOT, f), 'utf8'), KN.dummy()))(global.window, m, m.exports); return m.exports; };

/* #1736 the parent login, waiting for the screen that follows instead of a fixed sleep. `open` opens the login (skipped when it is already open); the password is 'abcd'
   (created when the form asks twice). One retry; if the next screen still does not come, the page state is printed so the failure says why. */
module.exports.parentLogin = async (page, open, after) => {
  for (let t = 0; t < 2; t++) {
    if (!(await page.locator('#pw1').count())) await open();
    await page.waitForSelector('#pw1', { timeout: 15000 });
    await page.fill('#pw1', 'abcd'); if (await page.locator('#pw2').count()) await page.fill('#pw2', 'abcd');
    await page.press((await page.locator('#pw2').count()) ? '#pw2' : '#pw1', 'Enter');   // press on the field itself: a keyboard press goes to whatever has focus, and under load the focus can have moved
    try { await page.waitForSelector(after, { timeout: 8000 }); return; }
    catch (e) { console.log('parentLogin: "' + after + '" did not appear (try ' + (t + 1) + '): ' + JSON.stringify(await page.evaluate(() => { const o = document.querySelector('#ov'); return { hidden: o && o.hidden, ov: o && o.textContent.slice(0, 80), pw1: !!document.querySelector('#pw1'), err: (document.querySelector('#pgErr') || {}).textContent, v: [...document.querySelectorAll('#pw1,#pw2')].map(x => x.value.length), focus: (document.activeElement || {}).id, screen: (document.querySelector('.screen:not([hidden])') || {}).id }; }))); }
  }
  await page.waitForSelector(after, { timeout: 5000 });
};
