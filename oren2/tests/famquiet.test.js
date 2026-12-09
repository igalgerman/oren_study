// #3124 an untouched tab: after the quiet time the family pull slows down and a good pull is not logged; a tap pulls at once and the normal rate returns.
const L = require('./lib');
const http = require('http'), fs = require('fs'), path = require('path'); const { chromium } = require('playwright'); const sleep = ms => new Promise(r => setTimeout(r, ms));
const PUB = path.join(L.ROOT, 'cf', 'public'), FIX = 'a0'.repeat(16), KV = new Map(); let gets = 0;
const srv = http.createServer((q, r) => {
  const m = /^\/api\/save\/([a-f0-9]{32})$/.exec(q.url);
  if (m) { if (q.method === 'GET') { gets++; const v = KV.get(m[1]); r.writeHead(v ? 200 : 404, { 'content-type': 'application/json' }); return r.end(v || '{}'); }
    let b = ''; q.on('data', c => b += c); q.on('end', () => { KV.set(m[1], b); r.end('{"ok":true}'); }); return; }
  if (q.url === '/api/diag' || q.url.startsWith('/api/log')) { r.end('{"ok":true}'); return; }
  const f = path.join(PUB, q.url === '/' ? 'index.html' : q.url.split('?')[0].split('#')[0]); if (fs.existsSync(f)) r.end(fs.readFileSync(f)); else { r.writeHead(404); r.end(); } }).listen(0);
const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
(async () => { const b = await chromium.launch(); const P = await (await b.newContext({ viewport: { width: 1366, height: 768 } })).newPage();
  // short test constants: tick 200 ms, quiet after 1 s, slow rate 3 s (the real ones: 60 s, 30 min, 10 min)
  await P.addInitScript(() => { window.__fast = true; window.__famTick = 200; window.__famQuiet = 1000; window.__famSlow = 30000; });
  await P.goto('http://localhost:' + srv.address().port + '/'); await P.waitForFunction(() => window.OREN && window.OREN.family, null, { timeout: 20000 });
  const okPulls = () => P.evaluate(() => window.OREN.evBuf().filter(e => e.tg === 'fs' && e.op === 'pull' && e.r === 'ok').length);
  // normal rate: right after load the tab is active, so ticks pull
  await P.mouse.click(5, 5); let g0 = gets; await sleep(1000); const normal = gets - g0; ok('active tab pulls at the normal rate', normal >= 3, 'gets=' + normal);
  await sleep(1500); // now quiet (> 1 s with no tap)
  const o0 = await okPulls(); g0 = gets; await sleep(2500); const slow = gets - g0, o1 = await okPulls();
  ok('quiet tab pulls at the slow rate', slow <= 1, 'gets=' + slow); ok('quiet tab logs no ok pull', o1 === o0, o0 + ' -> ' + o1);
  g0 = gets; await P.mouse.click(5, 5); await sleep(300); ok('the first tap after the quiet time pulls at once', gets - g0 >= 1, 'gets=' + (gets - g0));
  g0 = gets; await P.mouse.click(5, 5); await sleep(1000); ok('then the normal rate is back', gets - g0 >= 3, 'gets=' + (gets - g0));
  await b.close(); srv.close(); L.finish('famquiet', res); })();
