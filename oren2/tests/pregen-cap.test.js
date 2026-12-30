// clock-ok: the month/day compared are read from the same real clock the tool under test reads
// #3903: a pregen run that stops on the monthly voice cap is not silently green: ONE alarm per month.
// The site is a stub (local http server); upload() runs in a child with HOME = a temp dir, so the real ~/.cache is never touched.
const path = require('path'), fs = require('fs'), os = require('os'), http = require('http'), cp = require('child_process');
const L = require('./lib');
const out = []; const ok = (c, m, extra) => out.push((c ? 'PASS ' : 'FAIL ') + m + (c || extra == null ? '' : '  ' + extra));
const PRE = path.join(L.ROOT, 'cf', 'tools', 'pregen.js'), VM = path.join(L.ROOT, 'cf', 'tools', 'voicemissing.js');
const month = new Date().toISOString().slice(0, 7), day = new Date().toISOString().slice(0, 10);
const LIST = Array.from({ length: 3 }, (_, i) => 'מִשְׁפָּט ' + (i + 1) + '.');
(async () => {
  let mode = 'ok', n = 0, queued = [];
  const srv = http.createServer((q, r) => { let b = ''; q.on('data', d => b += d); q.on('end', () => { n++;
    if (mode === 'queue-error' && q.url === '/api/tts/queue') { r.statusCode = 503; return r.end(JSON.stringify({ error: 'unavailable' })); }
    if (mode === '500') { r.statusCode = 500; return r.end('{}'); }
    let j = {}; if (q.url === '/api/tts/queue') { queued = JSON.parse(b); j = { ok: true, added: queued.length }; } if (q.url === '/api/tts/pregen') { const t = JSON.parse(b).texts; j = { ok: true, used: 10, cap: 20, res: mode === '5xx' ? t.map((x, i) => n <= 2 && i === 1 ? 'google 503' : 'staged').slice(0, n <= 2 ? 2 : 99) : mode === 'down' ? ['google 503'] : mode === 'budget' ? t.map(() => 'budget') : (mode === 'partial' ? t.slice(0, 1) : t).map(() => mode === 'partial' ? 'staged' : mode === 'cap' ? 'cap' : mode === 'counter' ? 'counter' : mode === '403' ? 'google 403' : 'hit') }; }
    r.setHeader('content-type', 'application/json'); r.end(JSON.stringify(j)); }); });
  await new Promise(r => srv.listen(0, r)); const site = 'http://127.0.0.1:' + srv.address().port;
  // the child's timers are cut to 5 ms: the tool's own waits (a minute after a failed call) are not waited out
  const FASTT = 'const T0=setTimeout;globalThis.setTimeout=(f,ms,...a)=>T0(f,Math.min(ms,5),...a);';
  const run = (home, m, state, key, failed) => { mode = m; const dir = path.join(home, '.cache', 'oren-pregen'); fs.mkdirSync(dir, { recursive: true });
    if (state) fs.writeFileSync(path.join(dir, 'state.json'), JSON.stringify(state));
    const sum = path.join(home, 'sum.md'); fs.writeFileSync(sum, '');
    return new Promise(res => cp.execFile(process.execPath, ['-e', `${FASTT}require(${JSON.stringify(PRE)}).upload(${JSON.stringify(LIST)}, ${JSON.stringify(key || '')}, ${failed || 0}).then(()=>{})`],
      { env: { ...process.env, HOME: home, SITE: site, GITHUB_STEP_SUMMARY: sum, HTTPS_PROXY: '', https_proxy: '', NODE_USE_ENV_PROXY: '' } },
      (e, so, se) => res({ code: e ? e.code : 0, log: so + se, sum: fs.readFileSync(sum, 'utf8'), state: JSON.parse(fs.readFileSync(path.join(dir, 'state.json'), 'utf8')), dir }))); };
  const tmp = () => fs.mkdtempSync(path.join(os.tmpdir(), 'pcap-'));
  // 1. first stop on the cap this month: alarm (red step + error annotation + job summary), month remembered
  const h = tmp(); const a = await run(h, 'cap');
  ok(a.code === 0, '#3903 first cap stop: the step stays green (a red pregen check would start a main-red P0 worker for an owner-only cap)', 'exit ' + a.code);
  ok(/^::error/m.test(a.log) && /cap/i.test(a.log), '#3903 an ::error annotation names the cap', a.log.slice(0, 300));
  ok(/cap/i.test(a.sum), '#3903 the job summary says the cap was reached', a.sum);
  ok(a.state.capMonth === month, '#3903 the state remembers the month (saved on the run)', JSON.stringify(a.state));
  // 2. later run, same month, cap again: no second alarm (green, plain line)
  const b = await run(h, 'cap');
  ok(b.code === 0 && !/^::error/m.test(b.log) && /monthly cap reached/.test(b.log), '#3903 same month, cap again: no new alarm', b.code + ' ' + b.log.slice(0, 200));
  // 3. a new month raises again
  const c = await run(tmp(), 'cap', { capMonth: '2020-01', day, newToday: 0, done: {} });
  ok(c.code === 0 && /^::error/m.test(c.log) && c.state.capMonth === month, '#3903 a stale capMonth (another month) alarms again', c.log.slice(0, 200));
  // 4. no cap: as before, green, no alarm, no capMonth
  const d = await run(tmp(), 'ok');
  ok(d.code === 0 && !/::error/.test(d.log) && !d.state.capMonth && /done: all 3 sentences are recorded/.test(d.log), '#3903 no cap: unchanged, green', d.code + ' ' + d.log.slice(0, 200));
  // 5. daily-limit stop: as before (queue, green, no cap alarm)
  const e = await run(tmp(), 'ok', { day, newToday: 400, done: {} });
  ok(e.code === 0 && /daily limit reached/.test(e.log) && !/::error/.test(e.log) && !e.state.capMonth, '#3903 daily-limit stop unchanged', e.code + ' ' + e.log.slice(0, 200));
  { const r = await run(tmp(), 'queue-error', { day, newToday: 400, done: {} });
    ok(r.code === 0 && /queue hand-off failed/.test(r.log) && !/handed to the site's queue/.test(r.log),
      '#6523 a JSON HTTP error from the queue is reported as a failed hand-off', r.log); }
  // 6. the reader: voicemissing.js (the existing report step -> 'voice-missing' status -> dashboard + night report) says CAP while the month is flagged
  { const sumF = path.join(h, 'sum2.md'), outF = path.join(h, 'out2.txt'); fs.writeFileSync(sumF, ''); fs.writeFileSync(outF, ''); fs.writeFileSync(path.join(a.dir, 'said.json'), JSON.stringify(LIST));
    const r = cp.spawnSync(process.execPath, [VM], { encoding: 'utf8', env: { ...process.env, PREGEN_DIR: a.dir, GITHUB_STEP_SUMMARY: sumF, GITHUB_OUTPUT: outF } });
    const o = fs.readFileSync(outF, 'utf8');
    ok(r.status === 0 && /^text=.*monthly voice cap reached/m.test(o) && /made \d+/.test(o), '#3903 voice-missing status text carries the cap flag (dashboard + night report read it)', o); }
  // 7. #4295 Google answers 403 (API switched off by the budget block): same as the cap: stop at once (one call, no sleeping loop), ONE alarm a month
  { n = 0; const h2 = tmp(); const f = await run(h2, '403');
    ok(f.code === 0 && /^::error/m.test(f.log) && /403/.test(f.log) && /403/.test(f.sum) && f.state.capMonth === month, '#4295 google 403: stops with an ::error annotation + summary, month remembered', f.code + ' ' + f.log.slice(0, 300));
    ok(!/waiting a minute/.test(f.log) && n <= 3, '#4295 google 403: no sleep loop (few calls)', 'calls ' + n);
    const g = await run(h2, '403');
    ok(g.code === 0 && !/^::error/m.test(g.log) && !g.sum.trim() && /stopping/.test(g.log), '#4295 google 403 again the same month: no second alarm', g.log.slice(0, 200)); }
  // 8. #4077 the site answers for only part of a batch (it stopped on a Google 5xx): #6118 the unanswered texts are tried once more, then handed to the queue; never "all exist" while one is missing
  { n = 0; const r = await run(tmp(), 'partial'); const ids = Object.keys(r.state.done || {});
    ok(ids.length === 2 && ids[0].includes(LIST[0]) && ids[1].includes(LIST[1]) && JSON.stringify(queued) === JSON.stringify([LIST[2]]), '#4077 #6118 an unanswered text is tried once more, then queued, never marked done', JSON.stringify([r.state.done, queued]));
    ok(!/sentences are recorded/.test(r.log) && /1 of 3 sentences still missing/.test(r.log), '#6118 a missing sentence: no all-exist line, the real count is printed', r.log);
    n = 0; const x = await run(tmp(), '5xx', null, 'k5');
    ok(Object.keys(x.state.done).length === 3 && /done: all 3 sentences are recorded/.test(x.log) && x.state.complete === 'k5', '#6118 one 5xx in a batch: the failed and the unanswered text are made by the second try', x.log);
    queued = []; const y = await run(tmp(), 'down', null, 'k5');
    ok(queued.length === 3 && !y.state.complete && !/sentences are recorded/.test(y.log), '#6118 Google stays down: all are queued, not complete', y.log);
    n = 0; queued = []; const z = await run(tmp(), 'budget', null, 'k5');
    ok(n === 3 && queued.length === 3 && !z.state.complete && !/sentences are recorded/.test(z.log), '#6118 the site\'s daily budget is used: stops after one call and queues the rest', n + ' ' + z.log); }
  // 8b. #6118 a site that always answers 500: the run ends after 5 calls in a row, with the state saved
  { n = 0; const r = await run(tmp(), '500', { day, newToday: 7, done: { x: 1 } }, 'k5');
    ok(r.code === 0 && n === 6 && r.state.newToday === 7 && r.state.done.x === 1 && !r.state.complete && /^::warning.*5 calls in a row/m.test(r.log) && !/sentences are recorded/.test(r.log), '#6118 always 500: ends after 5 pregen calls (+1 list), state saved, one warning', 'calls ' + n + ' ' + r.log); }
  // 8c. #6118 a failed counter read is no cap: no capMonth, no ::error; a real cap stop later in the month still alarms
  { const h = tmp(); const r = await run(h, 'counter', null, 'k5');
    ok(!r.state.capMonth && !/^::error/m.test(r.log) && !/monthly cap/.test(r.log) && /counter.*stopping/.test(r.log), '#6118 a counter stop leaves the month cap unset and says why it stopped', r.log);
    const c2 = await run(h, 'cap', null, 'k5'); ok(/^::error.*monthly cap/m.test(c2.log) && c2.state.capMonth === month, '#6118 a cap stop after a counter stop still prints the error line', c2.log); }
  // 8d. #6118 a failed collection step is counted and the build is not marked complete, though every collected sentence exists
  { const go = bad => { const h = tmp(); mode = 'ok'; return new Promise(res => cp.execFile(process.execPath, ['-e', `${FASTT}const P=require(${JSON.stringify(PRE)});
        const page={evaluate:async f=>{if(f==='boom')throw new Error('SECRET');}};
        P.main(async()=>{const failed=new Set(),ev=P.stepper(page,failed);ev.at='home';await ev('fine');ev.at='activity x';await ev(${JSON.stringify(bad ? 'boom' : 'fine')});return {list:${JSON.stringify(LIST)},failed:[...failed]};})`],
        { env: { ...process.env, HOME: h, SITE: site, HTTPS_PROXY: '', https_proxy: '', NODE_USE_ENV_PROXY: '' } },
        (e, so, se) => res({ log: so + se, state: JSON.parse(fs.readFileSync(path.join(h, '.cache', 'oren-pregen', 'state.json'), 'utf8')) }))); };
    const f = await go(true); ok(/1 collection steps failed: activity x/.test(f.log) && !f.state.complete && Object.keys(f.state.done).length === 3 && !/SECRET|done: all/.test(f.log), '#6118 one throwing step: reported as 1 failed step by name, complete unset', f.log);
    const g = await go(false); ok(!/failed/.test(g.log) && g.state.complete && /done: all 3/.test(g.log), '#6118 no failed step: complete is set as before', g.log); }
  // The actual page callbacks must record caught errors, even when evaluate itself succeeds.
  {
    const { STATIC, startLevels } = require(PRE);
    const { runInNewContext } = require('node:vm');
    const empty = () => [];
    const broken = () => { throw new Error('fixture failure'); };
    const pack = { speakList: empty };
    const started = [];
    const window = {
      OREN: {
        WORLDS: [], WARD_SAY: [], FNAME: [], friendTexts: empty, save: { seen: {} },
        ALLLV: [{ id: 'broken', type: 'learn', u: { id: 'unit' } }, { id: 'working', type: 'game' }],
        startLevel: broken,
      },
      TAL: { storyWordList: empty, hideList: empty, choiceList: empty },
      READBANK2: { speakList: broken },
      GAPS: pack, CHESS: pack, EXPLORE2: { kidTexts: empty },
      FRIEND: { ...pack, voiceList: empty }, TRIO: { lines: empty },
      BW: pack, HELP: { allTexts: empty }, LESSONS: pack, HEALTH: { remTexts: empty },
      PDAY: pack, ENGLISH2: pack,
      __fullSpell: s => s, __ttsParts: s => [s], __sweep: () => {},
      __oren4: { playLevel: lv => started.push(lv.id) },
    };
    const page = { window, setTimeout: resolve => resolve() };
    await runInNewContext('(' + startLevels + ')()', page);
    ok(JSON.stringify(window.__failed) === '["level broken"]' && started.join() === 'working',
      '#6558 a failed level start is listed and collection continues to the next level', JSON.stringify(window.__failed));
    runInNewContext('(' + STATIC + ')({})', page);
    ok(JSON.stringify(window.__failed) === '["level broken","list W.READBANK2"]',
      '#6558 a broken static list is added alongside earlier level failures', JSON.stringify(window.__failed));
  }
  // 9. #5350 the early end: nothing missing (same build, all done) or the cap reached today -> no collect, no calls
  { const P = require(PRE), now = new Date(month + '-15T12:00:00Z'), d15 = month + '-15';
    ok(P.earlyEnd({ complete: 'k1' }, 'k1', now) && !P.earlyEnd({ complete: 'k1' }, 'k2', now) && !P.earlyEnd({}, 'k1', now), '#5350 ends early only when this build was completed');
    ok(P.earlyEnd({ capMonth: month, capDay: d15, capKey: 'k1' }, 'k1', now), '#5350 ends early on the day the cap stopped it');
    ok(!P.earlyEnd({ capMonth: month, capDay: d15, capKey: 'k1' }, 'k2', now), '#5307 a new build on a cap day is collected (said.json and the download list follow it)');
    ok(!P.earlyEnd({ capMonth: month, capDay: month + '-14' }, 'k1', now) && !P.earlyEnd({ capMonth: '2020-01', capDay: d15 }, 'k1', now), '#5350 the next day it asks the site again (the cap may be raised)');
    const h4 = tmp(); const r = await run(h4, 'ok', null, 'k9');
    ok(r.state.complete === 'k9', '#5350 a run with every sentence done remembers its build', JSON.stringify(r.state));
    const r2 = await run(tmp(), 'partial', null, 'k9'); ok(!r2.state.complete, '#5350 a missing sentence: not complete', JSON.stringify(r2.state));
    const r3 = await run(tmp(), 'cap', null, 'k9'); ok(!r3.state.complete && r3.state.capDay === day && r3.state.capKey === 'k9', '#5350 a cap stop remembers the day and the build', JSON.stringify(r3.state));
    const r4 = await run(tmp(), 'counter', null, 'k9'); ok(!r4.state.capDay && /stopping/.test(r4.log), '#5307 a failed character-counter read stops the run but does not end the rest of the day', JSON.stringify(r4.state)); }
  // 10. #5307 the main run: a finished build really stops before collect(); any other build collects
  { const main = (h, done) => { const dir = path.join(h, '.cache', 'oren-pregen'); fs.mkdirSync(dir, { recursive: true }); mode = 'ok';
      return new Promise(res => cp.execFile(process.execPath, ['-e', `const P=require(${JSON.stringify(PRE)});require('fs').writeFileSync(P.STATE,JSON.stringify(${done}?{complete:P.buildKey()}:{complete:'old'}));P.main(async()=>{console.log('COLLECTED');return {list:[],failed:[]};})`],
        { env: { ...process.env, HOME: h, SITE: site, HTTPS_PROXY: '', https_proxy: '', NODE_USE_ENV_PROXY: '' } }, (e, so, se) => res(so + se))); };
    n = 0; const x = await main(tmp(), true); ok(/nothing to do/.test(x) && !/COLLECTED/.test(x) && n === 0, '#5350 a finished build: the main run stops before collect(), no site calls', x + ' calls ' + n);
    const y = await main(tmp(), false); ok(/COLLECTED/.test(y), '#5307 an unfinished build: the main run collects', y); }
  // 11. #5307 the collect is saved per part: a cancelled run keeps the parts it finished; the same build does not redo them
  { const h5 = tmp(); const part = (key, cancel) => new Promise(res => cp.execFile(process.execPath, ['-e', `const P=require(${JSON.stringify(PRE)});require('fs').mkdirSync(require('path').dirname(P.STATE),{recursive:true});
        P.collectParts(${JSON.stringify(key)},['desktop','phone'],async n=>{if(n==='phone'&&${!!cancel})process.exit(7);console.log('RAN '+n);return {name:n};}).then(r=>console.log('PARTS '+r.map(x=>x.name)))`],
      { env: { ...process.env, HOME: h5 } }, (e, so) => res(so)));
    const a1 = await part('b1', true), a2 = await part('b1'), a3 = await part('b1'), a4 = await part('b2');
    ok(/RAN desktop/.test(a1) && !/PARTS/.test(a1), '#5307 the cancelled run had finished the first part', a1);
    ok(!/RAN desktop/.test(a2) && /RAN phone/.test(a2) && /PARTS desktop,phone/.test(a2), '#5307 the next run of the same build collects only the missing part', a2);
    ok(!/RAN/.test(a3) && /PARTS desktop,phone/.test(a3), '#5307 a finished collect of the same build is not redone', a3);
    ok(/RAN desktop/.test(a4) && /RAN phone/.test(a4), '#5307 a changed build is collected anew', a4); }
  { const h = tmp();
    const part = failed => new Promise(resolve => cp.execFile(process.execPath, ['-e', `const P=require(${JSON.stringify(PRE)});
        P.collectParts('b1',['desktop','phone'],async name=>{
          console.log('RAN '+name);
          return {failed:name==='phone'?${JSON.stringify(failed)}:[]};
        }).then(parts=>console.log('FAILURES '+JSON.stringify(parts.flatMap(p=>p.failed))))`],
      { env: { ...process.env, HOME: h } }, (error, stdout, stderr) => resolve({ error, stdout, stderr })));
    const first = await part(['activity x']);
    const cache = JSON.parse(fs.readFileSync(path.join(h, '.cache', 'oren-pregen', 'collect.json'), 'utf8'));
    const retry = await part([]), done = await part([]);
    ok(!first.error && /FAILURES \["activity x"\]/.test(first.stdout) && !cache.parts.phone &&
      !retry.error && /RAN phone/.test(retry.stdout) && !/RAN desktop/.test(retry.stdout) && /FAILURES \[\]/.test(retry.stdout) &&
      !done.error && !/RAN/.test(done.stdout), '#6523 a failed part is returned, retried and cached only after success',
      [first, retry, done].map(r => r.stdout + r.stderr).join('')); }
  // 12. #5760 a failing nikud pairing step never ends the collect: the collected list is still returned and saved, with a warning that holds no sentence text
  { const part = (h, pairs) => new Promise(res => cp.execFile(process.execPath, ['-e', `const P=require(${JSON.stringify(PRE)});let n=0;
        const page={evaluate:async()=>{if(!n++)return ['MATHS'];${pairs}}};
        P.collectParts('b1',['desktop'],async()=>({maths:await P.mathsAndPairs(page,'b1')})).then(r=>console.log('PARTS '+JSON.stringify(r)))`],
      { env: { ...process.env, HOME: h } }, (e, so, se) => res({ code: e ? e.code : 0, log: so + se })));
    const saved = h => { try { return fs.readFileSync(path.join(h, '.cache', 'oren-pregen', 'collect.json'), 'utf8'); } catch (e) { return ''; } };
    const kept = h => fs.existsSync(path.join(h, '.cache', 'oren-pregen-nikud', 'pairs.json'));
    const good = "return [{t:'SECRET',v:'v',r:1,n:'SECRET'}];";
    const goesOn = (r, h) => r.code === 0 && /PARTS .*MATHS/.test(r.log) && /MATHS/.test(saved(h)) && /warning: nikud pairs/.test(r.log) && !/SECRET/.test(r.log);
    const h6 = tmp(), t1 = await part(h6, "throw new TypeError('SECRET is not iterable');");
    ok(goesOn(t1, h6) && /TypeError/.test(t1.log), '#5760 the page throws while pairing: the collected list is returned and saved, a warning without text', t1.code + ' ' + t1.log.slice(0, 300));
    const h7 = tmp(); fs.mkdirSync(path.join(h7, '.cache')); fs.writeFileSync(path.join(h7, '.cache', 'oren-pregen-nikud'), '');   // a file where the folder should be
    const t2 = await part(h7, good); ok(goesOn(t2, h7), '#5760 the pair file cannot be written: the same', t2.code + ' ' + t2.log.slice(0, 300));
    const h8 = tmp(), t3 = await part(h8, 'return [];'); ok(goesOn(t3, h8) && !kept(h8), '#5760 an empty pair list warns too', t3.code + ' ' + t3.log.slice(0, 300));
    const h9 = tmp(), t4 = await part(h9, good); ok(t4.code === 0 && kept(h9) && !/warning/.test(t4.log), '#5760 a working pairing step keeps the pairs, no warning', t4.code + ' ' + t4.log.slice(0, 300)); }
  srv.close(); L.finish('pregen-cap', out);
})().catch(e => { ok(false, 'crash ' + e.stack); L.finish('pregen-cap', out); });
