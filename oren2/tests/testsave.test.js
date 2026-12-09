// #3133 test-only switch: a browser profile with the flag 'oren4-testsave' (a 32-hex test id) syncs the TEST save instead of the family save,
// only on localhost or a pr-<n> preview host. The family site ignores the flag. Shows pause + resume receipts going seen -> applied.
const L = require('./lib');
const http = require('http'), fs = require('fs'), path = require('path'); const { chromium } = require('playwright'); const sleep = ms => new Promise(r => setTimeout(r, ms));
const PUB = path.join(L.ROOT, 'cf', 'public'), FAM = 'a0'.repeat(16), TEST = '7e577e577e577e577e577e577e577e57', KV = new Map(), HITS = [];
const d0 = new Date(), day = d0.getFullYear() + '-' + String(d0.getMonth() + 1).padStart(2, '0') + '-' + String(d0.getDate()).padStart(2, '0'), now = Date.now();
const srv = http.createServer((q, r) => {
  const m = /^\/api\/save\/([a-f0-9]{32})$/.exec(q.url);
  if (m) { HITS.push(q.method + ' ' + m[1]); if (q.method === 'GET') { const v = KV.get(m[1]); r.writeHead(v ? 200 : 404, { 'content-type': 'application/json' }); return r.end(v || '{}'); }
    let b = ''; q.on('data', c => b += c); q.on('end', () => { KV.set(m[1], b); r.end('{"ok":true}'); }); return; }
  if (q.url === '/api/diag' || q.url.startsWith('/api/log')) { r.end('{"ok":true}'); return; }
  const f = path.join(PUB, q.url === '/' ? 'index.html' : q.url.split('?')[0].split('#')[0]); if (fs.existsSync(f)) r.end(fs.readFileSync(f)); else { r.writeHead(404); r.end(); } }).listen(0);
const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
const rc = () => { const s = KV.get(TEST); return s ? ((JSON.parse(s).set || {}).rcpt || {}) : {}; };
(async () => { const b = await chromium.launch();
  const open = async (flag, url) => { const P = await (await b.newContext({ viewport: { width: 1366, height: 768 } })).newPage();
    await P.addInitScript(([f, d]) => { window.__fast = true; window.__famTick = 200; window.__famGap = 0; try { if (f) { localStorage.setItem('oren4-testsave', f); localStorage.setItem('oren4-played', d); } } catch (e) {} }, [flag, day]);
    await P.goto(url); await P.waitForFunction(() => window.OREN && window.OREN.family, null, { timeout: 20000 }); await sleep(800); return P; };
  const base = 'http://localhost:' + srv.address().port + '/';
  // family site: the flag is ignored
  const P0 = await (await b.newContext()).newPage(); await P0.route('https://oren-game.pages.dev/**', r => r.fulfill({ status: 200, contentType: 'text/html', body: fs.readFileSync(path.join(PUB, 'index.html')) }));
  await P0.route('https://oren-game.pages.dev/api/**', r => { const m = /\/api\/save\/([a-f0-9]{32})/.exec(r.request().url()); if (m) HITS.push(r.request().method() + ' ' + m[1]); r.fulfill({ status: 404, body: '{}' }); });
  await P0.addInitScript(f => { window.__fast = true; try { localStorage.setItem('oren4-testsave', f); } catch (e) {} }, TEST);
  await P0.goto('https://oren-game.pages.dev/'); await sleep(2500);
  ok('family host ignores the flag: reads the family save only', HITS.length > 0 && HITS.every(h => h.endsWith(FAM)), HITS.join());
  await P0.context().close(); HITS.length = 0;
  // test profile on localhost: the TEST save is read and written, the family save never
  KV.set(TEST, JSON.stringify({ v: 4, smoke: true, t: now, setT: 1, time: { [day]: 600 }, set: { lim: { daily: 30, bed: 0 } } }));
  const P = await open(TEST, base); await sleep(800);
  ok('flagged profile syncs the TEST save', HITS.some(h => h.endsWith(TEST)), HITS.join());
  ok('flagged profile never touches the family save', !HITS.some(h => h.endsWith(FAM)), HITS.join());
  // pause made through the TEST profile: the worker writes the limit and a 'sent' receipt
  const put = fn => { const s = JSON.parse(KV.get(TEST)); fn(s); s.t = Date.now(); s.setT = Date.now() + 1; s.upT = 0; KV.set(TEST, JSON.stringify(s)); };
  put(s => { s.set.mcpPrev = { d: day, v: null }; s.set.lim.today = { d: day, min: 10 }; s.set.rcpt = { p1: { id: 'p1', a: 'pause_today', s: 'sent', t: Date.now() } }; });
  let t0 = Date.now(); while (Date.now() - t0 < 15000 && !(rc().p1 && rc().p1.s === 'applied')) await sleep(300);
  ok('pause: the tab takes it, receipt seen then applied', rc().p1 && rc().p1.s === 'applied' && !!rc().p1.seen && !!rc().p1.ap, JSON.stringify(rc().p1));
  put(s => { delete s.set.mcpPrev; s.set.rcpt.r1 = { id: 'r1', a: 'resume_today', s: 'sent', t: Date.now() + 5 }; });
  t0 = Date.now(); while (Date.now() - t0 < 15000 && !(rc().r1 && rc().r1.s === 'applied')) await sleep(300);
  ok('resume: the tab takes it, receipt applied', rc().r1 && rc().r1.s === 'applied' && !!rc().r1.seen, JSON.stringify(rc().r1));
  ok('family save still untouched after the whole run', !HITS.some(h => h.endsWith(FAM)));
  await b.close(); srv.close(); L.finish('testsave', res); })();
