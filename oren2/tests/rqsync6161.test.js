// #6161 the maths review list (save.rq) over two copies of the save: a question answered right stays off the list after a merge with an older copy, a question missed again stays on it.
// Misses and right answers are real taps on the real screen; the copies are merged by direct calls in a fixed order (parts 1-6) and over a fake /api/save (part 7), never by waiting for the sync timer.
const L = require('./lib');
const http = require('http'), fs = require('fs'), path = require('path'); const { chromium } = require('playwright');
const PUB = path.join(L.ROOT, 'cf', 'public');
let KV = null, puts = 0;
const srv = http.createServer((q, r) => {
  if (/^\/api\/save\/[a-f0-9]{32}$/.test(q.url)) {
    if (q.method === 'GET') { r.writeHead(KV ? 200 : 404, { 'content-type': 'application/json' }); return r.end(KV || '{}'); }
    if (q.method === 'PUT') { let b = ''; q.on('data', c => b += c); q.on('end', () => { puts++; KV = b; r.end('{"ok":true}'); }); return; } }
  const f = path.join(PUB, q.url === '/' ? 'index.html' : q.url.split('?')[0]);
  if (fs.existsSync(f) && fs.statSync(f).isFile()) r.end(fs.readFileSync(f)); else { r.writeHead(404); r.end(); }
}).listen(0);
const res = [], ok = (n, c, i) => res.push((c ? 'PASS ' : 'FAIL ') + n + (c || i === undefined ? '' : ' :: ' + JSON.stringify(i)));
(async () => {
  const b = await chromium.launch(), errs = [];
  const dev = async url => { const p = await (await b.newContext({ viewport: { width: 1366, height: 768 }, serviceWorkers: 'block' })).newPage(); p.on('pageerror', e => errs.push(e.message));
    await p.addInitScript(() => { window.__fast = true; window.__famGap = 0; window.__famVerify = 1e9; window.__famTick = 1e9; });
    await p.goto(url || L.URL); await p.waitForFunction(f => window.__oren4 && (!f || window.OREN.family), !!url, { timeout: 20000 });
    await p.evaluate(() => { const O = window.__oren4; O.setFast(true); O.save.snd = 0; for (const w of O.WORLDS) O.save.story[w.id + '-in'] = 1; }); return p; };
  const A = await dev(), B = await dev();
  const [Q, Q2] = await A.evaluate(() => [window.__oren4.tfFillQ(7), window.__oren4.tfFillQ(4)]);
  const copy = p => p.evaluate(() => JSON.parse(JSON.stringify(window.OREN.save)));
  const merge = (p, o) => p.evaluate(o => window.OREN.mergeIn(o), o);
  const list = sv => sv.rq.map(x => x.q.pr), on = async (p, q) => list(await copy(p)).filter(x => x === q.pr).length;
  const reset = async (...ps) => { for (const p of ps) await p.evaluate(() => { const s = window.OREN.save; s.rq = []; s.rqx = {}; }); };
  // one question on the play screen, answered by taps: a wrong one first (miss), or right on the first tap
  const answer = async (p, q, miss) => { await p.evaluate(([q, miss]) => { const O = window.__oren4; O.playLevel(O.ALLU.find(u => u.id === 'add-2').lv[0], [miss ? q : Object.assign({ fromRq: 1 }, q), O.ALLU.find(u => u.id === 'add-0').gen(0)]); }, [q, miss]);
    if (miss) { await p.waitForTimeout(450); await p.click(`#qa .chb[data-i="${(q.ans + 1) % q.opts.length}"]`); }
    await p.waitForTimeout(450); await p.click(`#qa .chb[data-i="${q.ans}"]`); await p.waitForFunction(() => window.__oren4.play.i > 0, null, { timeout: 8000 }); };
  const miss = (p, q) => answer(p, q, true), right = (p, q) => answer(p, q, false);

  // 1 one device, an older copy of its own save comes back
  await miss(A, Q); await miss(A, Q2); const old = await copy(A);
  ok('1 the older copy holds both missed questions', list(old).length === 2, list(old));
  await right(A, Q); ok('1 a right answer takes the question off the list', await on(A, Q) === 0);
  await merge(A, old); ok('1 it stays off after a merge with an older copy', await on(A, Q) === 0);
  ok('1 the other question stays, once', await on(A, Q2) === 1, list(await copy(A)));

  // 2 two devices hold the entry; removed on A
  await merge(B, old); ok('2 B holds the entry too', await on(B, Q) === 1);
  const bOld = await copy(B); await merge(B, await copy(A));
  ok('2 the removal on A removes it on B, the other question stays', await on(B, Q) === 0 && await on(B, Q2) === 1, list(await copy(B)));
  await merge(A, bOld); await merge(A, await copy(B)); await merge(B, bOld);
  ok('2 what B sends next does not bring it back, on either device', await on(A, Q) === 0 && await on(B, Q) === 0);

  // 3 missed again after the removal: the other copy still holds the removal
  const gone = await copy(B); await miss(A, Q); await merge(A, gone);
  ok('3 a question missed again after its removal stays on the list', await on(A, Q) === 1);
  await merge(B, await copy(A)); ok('3 and it reaches the device that still had the removal', await on(B, Q) === 1);
  await merge(B, gone); ok('3 also after that older copy comes once more', await on(B, Q) === 1);
  // a removal stamped by a clock that runs ahead: the next miss is still newer
  await reset(A); await miss(A, Q); await right(A, Q); await A.evaluate(() => { const m = window.OREN.save.rqx; for (const k in m) m[k] += 36e5; }); const ahead = await copy(A);
  await miss(A, Q); await merge(A, ahead); ok('3 a miss is newer than its removal stamp also when that stamp is an hour ahead', await on(A, Q) === 1);
  const missed = await copy(A); await right(A, Q); await merge(A, missed); ok('3 and a removal is newer than that miss', await on(A, Q) === 0);

  // 4 removed on A, then missed again on B where it was still on the list
  await reset(A, B); await miss(A, Q); await merge(B, await copy(A)); await right(A, Q); await L.sleep(20); await miss(B, Q);
  ok('4 B still has it once', await on(B, Q) === 1);
  await merge(B, await copy(A)); ok('4 the older removal from A does not delete it on B', await on(B, Q) === 1);
  await merge(A, await copy(B)); ok('4 and the newer miss brings it back on A', await on(A, Q) === 1);
  // both hold the entry, the newer miss is on the other copy: its time is taken, so a removal between the two misses does not win
  await reset(A, B); await miss(A, Q); await merge(B, await copy(A)); const aOld = await copy(A); await L.sleep(20); await right(A, Q); const rem = await copy(A); await L.sleep(20); await miss(B, Q);
  await A.evaluate(o => { window.OREN.save.rq = o.rq; window.OREN.save.rqx = {}; }, aOld); await merge(A, await copy(B)); await merge(A, rem);
  ok('4 the time of the newer miss is taken over from the other copy', await on(A, Q) === 1);

  // 5 saves from before this change: {q, u} entries, no stamps
  const before = q => ({ v: 4, t: 1, s: {}, m: {}, rq: [{ q, u: 'add-2' }] });
  await reset(A); await A.evaluate(o => { window.OREN.save.rq = o.rq; delete window.OREN.save.rqx; }, before(Q)); await merge(A, before(Q2));
  ok('5 two saves with no stamps: no entry is lost', (await copy(A)).rq.length === 2, list(await copy(A)));
  await right(A, Q2); await merge(A, before(Q)); ok('5 a removal takes only its own question', await on(A, Q) === 1 && await on(A, Q2) === 0);
  await merge(A, before(Q2)); ok('5 a removed question does not come back from an old copy with no stamps', await on(A, Q2) === 0);
  await merge(A, Object.assign(before(Q2), { rqx: 'x' })); await merge(A, Object.assign(before(Q2), { rqx: null, rq: [null, { u: 1 }] }));
  ok('5 a damaged record or list in the other copy changes nothing', await on(A, Q) === 1 && await on(A, Q2) === 0 && (await copy(A)).rq.length === 1);

  // 6 the record is limited, the newest stay, and it has a merge rule
  await reset(A, B);
  const big = (n, from) => ({ v: 4, t: 1, s: {}, m: {}, rq: [], rqx: Object.fromEntries(Array.from({ length: n }, (_, i) => ['k' + (from + i), from + i + 1])) });
  await merge(A, big(500, 0)); await merge(A, big(500, 300)); const m6 = Object.keys((await copy(A)).rqx);
  ok('6 the removal record keeps the 120 newest after a merge', m6.length === 120 && m6.includes('k799') && !m6.includes('k679'), [m6.length, m6[0], m6[m6.length - 1]]);
  await miss(A, Q); await right(A, Q); const m6b = Object.keys((await copy(A)).rqx);
  ok('6 and after a right answer', m6b.length === 120 && !m6b.includes('k680') && await on(A, Q) === 0, m6b.length);
  ok('6 the record has its merge rule in MERGE', await A.evaluate(() => window.OREN.MERGE.rqx) === 'max');

  // 7 the real pulls: the plain one and the one before an upload, with an older family copy on the server
  const C = await dev('http://localhost:' + srv.address().port + '/');
  const settle = async () => { await C.evaluate(() => window.OREN.famNow()); for (let n = -1, i = 0; i < 40 && n !== puts; i++) { n = puts; await L.sleep(1800); } };   /* longer than the 1.5 s upload delay: nothing is left waiting */
  await miss(C, Q); await settle(); const fam = KV; ok('7 the family copy holds the missed question', list(JSON.parse(fam)).includes(Q.pr));
  await right(C, Q); await settle(); ok('7 the upload after the right answer has it no more', !list(JSON.parse(KV)).includes(Q.pr));
  KV = fam; await C.evaluate(() => window.OREN.famPull()); ok('7 a plain pull of the older family copy does not bring it back', await on(C, Q) === 0);
  await C.evaluate(() => { window.OREN.save.rq = []; });
  KV = fam; const n = puts; await C.evaluate(() => window.OREN.famNow());
  ok('7 nor does the pull before an upload, on the device or in the family copy', puts > n && await on(C, Q) === 0 && !list(JSON.parse(KV)).includes(Q.pr), [puts - n, list(JSON.parse(KV))]);

  ok('no page errors', !errs.length, errs.slice(0, 3));
  await b.close(); srv.close(); L.finish('rqsync6161', res); process.exit(process.exitCode || 0);
})().catch(e => { res.forEach(r => console.log(r)); console.log('FAIL crashed — ' + (e && e.stack || e)); process.exit(1); });
