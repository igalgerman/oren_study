// #5759 the blind listening test, end to end: cf/tools/blindtest.js (pick, plan, --go, --results) against the real worker bundle and the real
// listening page, with fake vendors and storage. No call leaves this machine: any other address fails the test.
const fs = require('fs'), path = require('path'), os = require('os'), http = require('http'), cp = require('child_process'); const L = require('./lib');
const HOME = fs.mkdtempSync(path.join(os.tmpdir(), 'blind-')); process.env.OREN_HOME = HOME; const DIR = path.join(HOME, 'blindtest');
process.on('exit', () => fs.rmSync(HOME, { recursive: true, force: true }));
const KEYS = { GEMINI_API_KEY: 'gk', AZURE_SPEECH_KEY: 'ak', AZURE_SPEECH_REGION: 'testregion', ELEVENLABS_API_KEY: 'ek' };
for (const k of [...Object.keys(KEYS), 'DIAG_KEY']) delete process.env[k];
const PORT = 20000 + process.pid % 20000; process.env.SITE = 'http://127.0.0.1:' + PORT;
const B = require('../cf/tools/blindtest.js'); const TOOL = path.join(L.ROOT, 'cf/tools/blindtest.js');
const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
const thrown = async f => { try { await f(); return ''; } catch (e) { return String(e.message); } };
const pcm = Buffer.alloc(48000);  // one second of mono 16-bit audio at 24 kHz
const wave = Buffer.concat([Buffer.from(
  '52494646a4bb000057415645666d74201000000001000100c05d000080bb0000020010006461746180bb0000', 'hex'), pcm]);
const ffmpeg = cp.spawnSync('ffmpeg', ['-version'], { stdio: 'ignore' });
if (ffmpeg.error || ffmpeg.status !== 0) {
  delete process.env.NODE_OPTIONS;  // #6128 run.sh's --require mute.js would load Playwright in every one of the fake's ~200 starts (CI has no FFmpeg): over budget
  // CI can exercise the FFmpeg command and the saved WAV without a system FFmpeg.
  fs.writeFileSync(path.join(HOME, 'ffmpeg'), `#!/usr/bin/env node
const assert = require('node:assert/strict');
const fs = require('node:fs');
const args = process.argv.slice(2);
if (args.length === 1 && args[0] === '-version') process.exit(0);
assert.deepEqual(args, ['-v', 'error', '-i', 'pipe:0', '-af', 'atempo=0.9',
  '-ar', '24000', '-ac', '1', '-f', 's16le', 'pipe:1']);
const input = fs.readFileSync(0);
assert.equal(input.toString('ascii', 0, 4), 'RIFF');
assert.equal(input.readUInt32LE(40), 48000);
process.stdout.write(Buffer.alloc(53334));
`, { mode: 0o755 });
  process.env.PATH = HOME + path.delimiter + process.env.PATH;
}
(async () => {
  // ---- the sentences
  const G = ['hard', 'readings', 'everyday', 'short'], groups = S => G.map(g => S.filter(x => x.g === g).length).join();
  const P = B.pick(), set = B.readSet(), names = JSON.stringify(require('../cf/tools/kidname.js').dummy());
  ok('the script picks 40 different game sentences, 10 in each of the four groups', groups(P) === '10,10,10,10' && new Set(P.map(x => x.t)).size === 40, groups(P));
  ok('the committed set: 40, 10 in each group, all different', groups(set) === '10,10,10,10' && new Set(set.map(x => x.t)).size === 40);
  const ten = set.find(x => x.g === 'hard' && /\b10\b/.test(x.t));
  ok('the ten sentence uses the counting form with initial stress and agrees across inputs',
    ten?.t === 'כַּמָּה חָסֵר עַד 10?' && ten.sent === 'כמה חסר עד עשר?' &&
    ten.say === 'כַּמָּה חָסֵר עַד עֶשֶׂר?' && ten.ipa === 'ˈkama χaˈseʁ ʔad ˈʔeseʁ' &&
    P.some(x => x.g === 'hard' && x.t === ten.t));
  ok('short items have one or two words', set.filter(x => x.g === 'short').every(x => x.t.split(' ').length <= 2));
  const by = {}; for (const x of set.filter(x => x.g === 'readings')) for (const w of B.words(x.t)) (by[B.bare(w)] = by[B.bare(w)] || new Set()).add(w);
  ok('the readings group holds one spelling with different readings (ספר, ישן, פתח)', by['ספר'].size >= 4 && by['ישן'].size === 2 && by['פתח'].size === 2);
  ok('no kid-name token or name, no Latin letters, no markup in a sentence', [...P, ...set].every(x => /^[\u05B0-\u05EA 0-9.,!?:–-]+$/.test(x.t)) && !set.some(x => Object.values(JSON.parse(names)).some(n => (x.t + ' ' + x.sent).includes(n))));
  const text = id => B.CANDS.find(c => c.id === id).text(set.find(x => x.t.startsWith('הַתִּינוֹק')));
  ok('three input forms', text('google-plain') === 'התינוק ישן במיטה שלו.' && text('google-nikud') === 'הַתִּינוֹק יָשֵׁן בַּמִּטָּה שֶׁלּוֹ.'.normalize('NFC') && text('eleven-ipa') === '/hatiˈnok/ /jaˈʃen/ /bamiˈta/ /ʃeˈlo/.', [text('google-plain'), text('eleven-ipa')].join(' '));

  // ---- the site: the real worker with a fake store, on a local port
  const m = await import(require('url').pathToFileURL(path.join(L.ROOT, 'cf', 'dist', '_worker.js')).href);
  const kv = new Map(), env = { DIAG_KEY: 'sekret', GOOGLE_TTS_KEY: 'g', TTS_COUNTER: 'kv', SAVES: { get: async k => kv.get(k) ?? null, put: async (k, v) => { kv.set(k, v); }, delete: async k => { kv.delete(k); } } };
  const real = globalThis.fetch, calls = { google: 0, gemini: 0, azure: 0, eleven: 0, other: [] }; let spentAtCall = [], azureDown = false;
  const spent = () => JSON.parse(fs.readFileSync(path.join(DIR, 'state.json'), 'utf8')).spent;
  globalThis.fetch = async (u, o = {}) => { u = String(u); const h = new Headers(o.headers), J = o.body && /json/.test(h.get('content-type') || '') ? JSON.parse(o.body) : null, no = s => new Response('refused', { status: s });
    if (u.startsWith(process.env.SITE)) return u.includes('/api/tts/try') &&
      (h.get('x-admin-key') !== 'sekret' || new URL(u).searchParams.get('r') !== '0.9') ? no(400) : real(u, o);
    if (u === 'https://texttospeech.googleapis.com/v1beta1/text:synthesize') { calls.google++; return new Response(JSON.stringify({ audioContent: Buffer.from('MP3 google ' + J.input.text).toString('base64') })); }
    spentAtCall.push(spent());
    if (u === 'https://generativelanguage.googleapis.com/v1beta/interactions') { calls.gemini++; if (h.get('x-goog-api-key') !== 'gk' || J.model !== 'gemini-3.8-flash-tts' || !J.input || J.response_format.type !== 'audio') return no(400);
      return new Response(JSON.stringify({ outputs: [{ type: 'audio', mime_type: 'audio/wav', data: pcm.toString('base64') }] }), { headers: { 'content-type': 'application/json' } }); }
    if (u === 'https://testregion.tts.speech.microsoft.com/cognitiveservices/v1') { calls.azure++; if (azureDown) return no(503);
      if (h.get('ocp-apim-subscription-key') !== 'ak' || h.get('content-type') !== 'application/ssml+xml' || !h.get('x-microsoft-outputformat') || !h.get('user-agent') || !/^<speak version="1.0" xmlns="[^"]+" xml:lang="he-IL"><voice name="he-IL-HilaNeural"><prosody rate="-10%">.+<\/prosody><\/voice><\/speak>$/.test(o.body)) return no(400);
      return new Response('MP3 azure ' + o.body, { headers: { 'content-type': 'audio/mpeg' } }); }
    if (u.startsWith('https://api.elevenlabs.io/v1/text-to-speech/')) {
      calls.eleven++;
      if (h.get('xi-api-key') !== 'ek' || J.model_id !== 'eleven_v4' || !J.text || J.voice_settings?.speed !== undefined) return no(400);
      return new Response(wave, { headers: { 'content-type': 'audio/wav' } });
    }
    calls.other.push(u); return no(599); };
  const srv = http.createServer(async (q, r) => { const b = []; for await (const c of q) b.push(c); const x = await m.default.fetch(new Request(process.env.SITE + q.url, { method: q.method, headers: q.headers, body: /GET|HEAD/.test(q.method) ? undefined : Buffer.concat(b) }), env);
    r.writeHead(x.status, Object.fromEntries(x.headers)); r.end(Buffer.from(await x.arrayBuffer())); }); await new Promise(r => srv.listen(PORT, '127.0.0.1', r));
  const total = () => calls.google + calls.gemini + calls.azure + calls.eleven;
  let out = []; const log = s => out.push(s);

  // ---- cost first, no call without --go, the hard cap
  const cli = (a, keys = KEYS) => cp.spawnSync(process.execPath, [TOOL, ...a], { encoding: 'utf8', env: { ...process.env, ...keys, DIAG_KEY: 'sekret', NODE_OPTIONS: '--require ' + JSON.stringify(path.join(HOME, 'nonet.js')) } });
  fs.writeFileSync(path.join(HOME, 'nonet.js'), "globalThis.fetch=async u=>{console.log('NETWORK '+u);process.exit(9);};");
  const c0 = cli([]); ok('without --go: prints each candidate, the cost and the cap, and makes no call', c0.status === 0 && B.CANDS.every(c => c0.stdout.includes(c.id)) && /all 8 candidates: \$0\.\d\d .*hard cap: \$2\.00/.test(c0.stdout) && !/NETWORK/.test(c0.stdout) && !fs.existsSync(DIR), c0.stdout.slice(-300) + c0.stderr);
  const cb = cli(['--Go']); ok('an unknown flag is refused (exit 2), no call', cb.status === 2 && !/NETWORK/.test(cb.stdout), String(cb.status));
  const cg = cli(['--go'], {}); ok('--go prints the cost before its first call', cg.status === 9 && cg.stdout.indexOf('hard cap') > 0 && cg.stdout.indexOf('hard cap') < cg.stdout.indexOf('NETWORK'), cg.stdout.slice(-200)); fs.rmSync(DIR, { recursive: true, force: true });
  const hold = path.join(HOME, 'hold.js');
  fs.writeFileSync(hold, "globalThis.fetch = () => { console.log('WAITING ' + process.pid); setInterval(() => {}, 1000); return new Promise(() => {}); };");
  const stopProxyRun = () => new Promise(resolve => {
    const child = cp.spawn(process.execPath, [TOOL, '--go'], { stdio: ['ignore', 'pipe', 'pipe'], env: {
      ...process.env, HTTPS_PROXY: 'http://127.0.0.1:1', NODE_USE_ENV_PROXY: '', DIAG_KEY: 'sekret',
      NODE_OPTIONS: '--require ' + JSON.stringify(hold),
    } });
    let output = '', runPid;
    const timeout = setTimeout(() => {
      child.kill('SIGKILL');
      if (runPid) try { process.kill(runPid, 'SIGKILL'); } catch (e) { if (e.code !== 'ESRCH') throw e; }
      resolve(false);
    }, 5000);
    child.stdout.on('data', chunk => {
      output += chunk;
      const m = output.match(/WAITING (\d+)\n/);
      if (m && !runPid) { runPid = Number(m[1]); child.kill('SIGKILL'); }
    });
    // Close waits for the inherited stdout/stderr too, so it only fires once the child run is gone.
    child.on('close', (code, signal) => {
      clearTimeout(timeout);
      resolve(Boolean(runPid && runPid !== child.pid && signal === 'SIGKILL'));
    });
  });
  ok('killing the proxy parent stops its active child run', await stopProxyRun());
  fs.rmSync(DIR, { recursive: true, force: true });
  ok('no parent key: refused before any call', /no parent key/.test(await thrown(() => B.go(set, log, 0))) && total() === 0); process.env.DIAG_KEY = 'sekret';
  const put = s => { fs.mkdirSync(DIR, { recursive: true }); fs.writeFileSync(path.join(DIR, 'state.json'), JSON.stringify(s)); };
  Object.assign(process.env, KEYS);
  put({ spent: B.CAP_USD - 0.01 }); ok('the hard cap: a run that would pass it makes no call', /HARD CAP/.test(await thrown(() => B.go(set, log, 0))) && total() === 0);
  { const vendor = B.CANDS.find(c => c.id === B.TODAY).v, usd = vendor.usd, fetchBefore = globalThis.fetch;
    put({ spent: 0 });
    for (const k of Object.keys(KEYS)) delete process.env[k];
    let made = 0;
    globalThis.fetch = async u => {
      if (!u.startsWith(process.env.SITE + '/api/tts/try?')) throw new Error('unexpected upload');
      made++;
      return new Response('fake clip');
    };
    vendor.usd = s => made ? B.CAP_USD : usd(s);  // the live price rises after one clip
    try {
      const e = await thrown(() => B.go(set.slice(0, 2), log, 0));
      ok('the cap stops the second clip inside the run', /next clip would pass/.test(e) &&
        made === 1 && spent() > 0 && spent() <= B.CAP_USD, e + ' ' + spent());
    } finally {
      vendor.usd = usd; globalThis.fetch = fetchBefore;
      Object.assign(process.env, KEYS); fs.rmSync(DIR, { recursive: true, force: true });
    } }

  // ---- a vendor that fails: stopped after two failures, nothing on the page; the next run makes only the missing clips
  Object.assign(calls, { google: 0, gemini: 0, azure: 0, eleven: 0 }); azureDown = true; spentAtCall = [];
  const e1 = await thrown(() => B.go(set, log, 0));
  ok('a failing vendor: two calls a form, and the test does not go on the page', /not every candidate/.test(e1) && calls.azure === 4 && !kv.has('ttsblind'), e1 + ' ' + calls.azure);
  ok('the cost is counted before each call', spentAtCall.length > 0 && spentAtCall.every((x, i) => x > (i ? spentAtCall[i - 1] : 0)));
  azureDown = false; const n0 = { ...calls }; out = []; const st = await B.go(set, log, 0);
  ok('the next run makes only the missing clips', calls.google === n0.google && calls.gemini === n0.gemini && calls.eleven === n0.eleven && calls.azure === n0.azure + 80, JSON.stringify(calls));
  ok('it ends with the link of the page', out.some(l => l.includes('/api/tts/listen?b=' + st.k)) && /^[a-f0-9]{32}$/.test(st.k));
  const t1 = total(); await B.go(set, log, 0); ok('a test that is on the page is not made again', total() === t1);

  // ---- the routes: the page needs the test's key, uploads and results need the parent key
  const get = (p, h) => real(process.env.SITE + '/api/tts/listen/blind' + p, h), D = await (await get('?k=' + st.k)).json();
  ok('the page gets 40 sentences with 8 clips each and nothing about whose they are', D.s.length === 40 && D.s.every(x => x.c.length === 8 && Object.keys(x).join() === 't,c') && !/google|gemini|azure|eleven|openai|ipa|nikud|plain/i.test(JSON.stringify(D)));
  const pos = D.s.map(x => x.c.findIndex(n => st.map[n] === B.TODAY)); ok('the order of the voices is random in each sentence, and so is the order of the sentences', new Set(pos).size >= 4 && D.s.some((x, i) => x.t !== set[i].t), pos.join());
  ok('every clip belongs to its sentence', D.s.every(x => { const i = set.findIndex(y => y.t === x.t); return x.c.every(n => Buffer.from(kvClip(n)).equals(fs.readFileSync(path.join(DIR, st.map[n] + '-' + i)))); }));
  function kvClip(n) { return kv.get('tts:' + require('crypto').createHash('sha256').update('blind|' + n).digest('hex')); }
  const n1 = D.s[0].c[0], wavN = Object.keys(st.map).find(n => st.map[n] === 'gemini-nikud'), mpN = Object.keys(st.map).find(n => st.map[n] === 'azure-ipa');
  ok('clips play as wav or mp3', (await get('/clip?k=' + st.k + '&n=' + wavN)).headers.get('content-type') === 'audio/wav' && (await get('/clip?k=' + st.k + '&n=' + mpN)).headers.get('content-type') === 'audio/mpeg');
  for (const id of ['gemini-plain', 'gemini-nikud', 'eleven-nikud', 'eleven-ipa']) {
    const n = D.s[0].c.find(n => st.map[n] === id);
    const r = await get('/clip?k=' + st.k + '&n=' + n);
    const clip = Buffer.from(await r.arrayBuffer());
    ok(id + ' plays at 0.9×, with the original sample rate', r.headers.get('content-type') === 'audio/wav' &&
      clip.length >= 44 && clip.readUInt32LE(24) === 24000 && clip.readUInt32LE(40) === clip.length - 44 &&
      Math.abs((clip.length - 44) / 48000 - 1 / 0.9) < 0.05);
  }
  ok('no key or a wrong key: no sentences, no clip, no mark', (await get('')).status === 404 && (await get('?k=' + 'a'.repeat(32))).status === 404 && (await get('/clip?n=' + n1)).status === 404 && (await get('/mark', { method: 'POST', body: JSON.stringify({ k: 'x', i: 0, c: [], best: null }) })).status === 404);
  const st401 = async h => [(await get('/results', { headers: h })).status, (await get('/set', { method: 'POST', body: '{}', headers: h })).status, (await get('/clip?n=1', { method: 'POST', body: 'x', headers: h })).status].join();
  ok('results and uploads are refused without the parent key', await st401({}) === '401,401,401' && await st401({ 'x-admin-key': 'no' }) === '401,401,401');
  ok('bad uploads and marks are refused', (await get('/clip?n=5000', { method: 'POST', body: 'x', headers: { 'x-admin-key': 'sekret' } })).status === 400 && (await get('/set', { method: 'POST', body: '{"k":"x","s":[]}', headers: { 'x-admin-key': 'sekret' } })).status === 400
    && (await get('/mark', { method: 'POST', body: JSON.stringify({ k: st.k, i: 0, c: [{ n: n1, w: [] }], best: null }) })).status === 400 && (await get('/mark', { method: 'POST', body: JSON.stringify({ k: st.k, i: 0, c: D.s[0].c.map(n => ({ n, w: [99] })), best: null }) })).status === 400);

  // ---- the parent's page (phone): hear every voice, touch a wrong word, choose the nicest
  const { chromium } = require('playwright'); const b = await chromium.launch(), errs = []; const ctx = await b.newContext({ viewport: { width: 390, height: 844 } });
  await ctx.addInitScript(() => { window.__p = []; window.Audio = class { constructor(u) { this.u = u; } play() { window.__p.push(this.u); return window.__bad ? Promise.reject(new Error('x')) : Promise.resolve(); } pause() {} }; });
  const p = await ctx.newPage(); p.on('pageerror', e => errs.push(e.message)); const open = async () => { await p.goto(process.env.SITE + '/api/tts/listen?b=' + st.k); await p.waitForSelector('#m .v'); };
  const phones = [{ width: 390, height: 844 }, { width: 375, height: 667 }];
  const smallTargets = () => p.locator('#m button, #m .w, #m input, #m textarea, #m audio').evaluateAll(targets =>
    targets.filter(e => e.getBoundingClientRect().height < 44)
      .map(e => e.id || e.textContent || e.tagName));
  const fits = () => p.evaluate(() => document.documentElement.scrollWidth <= innerWidth);
  await open();
  ok('page: 8 numbered voices, no names, plain Hebrew', await p.locator('.v').count() === 8 &&
    !/google|gemini|azure|eleven/i.test(await p.content()) && /משפט 1 מתוך 40/.test(await p.innerText('#m')));
  for (const phone of phones) {
    await p.setViewportSize(phone);
    const small = await smallTargets();
    ok('initial page fits and all controls are at least 44 px at ' + phone.width, !small.length && await fits(), small.join(', '));
  }
  const nextOff = () => p.locator('#nx').isDisabled();
  await p.evaluate(() => { window.__bad = 1; }); await p.locator('.v').nth(0).click(); await p.waitForSelector('#er:not(:empty)'); ok('page: a clip that does not play does not count as heard', await nextOff() && await p.locator('.v.h').count() === 0); await p.evaluate(() => { window.__bad = 0; window.__p = []; });
  for (let i = 0; i < 8; i++) { ok('page: next is closed until every voice was heard (' + i + ')', await nextOff()); await p.locator('.v').nth(i).click(); await p.waitForFunction(n => document.querySelectorAll('.v.h').length === n, i + 1);
    if (i === 1) { await p.locator('.w').first().click(); await p.locator('#best').click(); }
    if (i === 2) ok('page: a wrong word belongs to the voice it was heard in', await p.locator('.w.on').count() === 0); }
  ok('page: every button plays the clip of its own voice', (await p.evaluate(() => window.__p)).join() === D.s[0].c.map(n => '/api/tts/listen/blind/clip?k=' + st.k + '&n=' + n).join());
  const note = p.getByLabel('הערה (לא חובה)', { exact: true });
  const longNote = 'מ'.repeat(400);
  await note.fill(longNote);
  await note.press('End');
  await p.keyboard.insertText('א');
  ok('the optional note is capped at 400 characters', await note.inputValue() === longNote);
  for (const phone of phones) {
    await p.setViewportSize(phone);
    const small = await smallTargets();
    ok('active page fits and all controls are at least 44 px at ' + phone.width,
      await p.locator('.w').count() > 0 && await p.locator('#best').isVisible() && !small.length && await fits(), small.join(', '));
    ok('the long note wraps inside a multiline box at ' + phone.width, await note.evaluate(e =>
      e.tagName === 'TEXTAREA' && e.getBoundingClientRect().height >= 88 &&
      e.scrollWidth <= e.clientWidth && e.scrollHeight > e.clientHeight));
  }
  await p.locator('.w').last().click();
  await p.locator('#none').click();
  ok('the note survives redraws', await note.inputValue() === longNote);
  await p.setViewportSize(phones[0]);
  if (process.env.SHOTS) {
    const phone = path.join(L.SHOTDIR, 'blind-phone.png');
    const desktop = path.join(L.SHOTDIR, 'blind-desktop.png');
    const phoneImage = await L.shot(p, { path: phone, fullPage: true });
    await p.setViewportSize({ width: 1366, height: 768 });
    const desktopImage = await L.shot(p, { path: desktop });
    await p.setViewportSize({ width: 390, height: 844 });
    ok('SHOTS saves phone and desktop screenshots in tests/.tmp/shots',
      fs.readFileSync(phone).equals(phoneImage) && fs.readFileSync(desktop).equals(desktopImage));
  }
  env.SAVES.put = (f => async (k, v) => { if (env.full) throw new Error('limit'); return f(k, v); })(env.SAVES.put); env.full = true; await p.locator('#nx').click(); await p.waitForFunction(() => /לא נשמר/.test(document.getElementById('er').textContent)); ok('page: marks that were not saved stay on the screen and the page says so', /משפט 1 מתוך 40/.test(await p.innerText('#m')) && await p.locator('.w.on').count() === 1);
  env.full = false; await p.locator('#nx').click(); await p.waitForFunction(() => /משפט 2 מתוך 40/.test(document.getElementById('m').innerText));
  const key = { headers: { 'x-admin-key': 'sekret' } }, R1 = await (await get('/results', key)).json(), last = D.s[0].t.split(' ').length - 1;
  ok('the marks arrive as they were made', R1.k === st.k && R1.marks.length === 1 && R1.marks[0].best === null && R1.marks[0].none && R1.marks[0].note === longNote && JSON.stringify(R1.marks[0].c.map(x => x.w)) === JSON.stringify([[], [0], [], [], [], [], [], [last]]), JSON.stringify(R1));
  await open(); ok('page: reopening goes on at the same sentence', /משפט 2 מתוך 40/.test(await p.innerText('#m')));
  out = []; const pending = await B.results(set, log);
  ok('existing marks and map are available to agents while model ratings are pending',
    out.includes('Model ratings are pending.') && pending.marks.length === 1 &&
    JSON.stringify(pending.map) === JSON.stringify(st.map));
  const resultPage = process.env.SITE + '/api/tts/listen?b=' + st.k + '&result=1';
  await p.goto(resultPage);
  await p.getByText('בדיקת הקול עדיין בעבודה.').waitFor();
  const samples = D.s[0].c.slice(0, 2);
  const results = [
    ['google-plain', 'אותיות ללא ניקוד'],
    ['google-nikud', 'ניקוד'],
    ['neither', 'אף אפשרות לא מתאימה'],
  ];
  for (const [id, label] of results) {
    kv.set('ttsblind:result:' + st.k, JSON.stringify({
      id, samples, ratings: [{ n: samples[0], status: 'unknown' }],
    }));
    await p.reload();
    await p.locator('audio').first().waitFor();
    ok('result heading identifies the voice test for ' + id,
      await p.locator('h1').innerText() === 'תוצאת מבחן הקולות: ' + label);
  }
  // The model test also opens the result from the plain blind-test link.
  kv.set('ttsblind', JSON.stringify({ ...D, k: st.k, s: D.s.map(x => ({ ...x, c: x.c.slice(0, 2) })) }));
  await p.goto(process.env.SITE + '/api/tts/listen?b=' + st.k);
  await p.locator('audio').first().waitFor();
  ok('plain model-test link shows the result heading',
    await p.locator('h1').innerText() === 'תוצאת מבחן הקולות: אף אפשרות לא מתאימה');
  ok('result page shows sample clips and the unknown count', await p.locator('audio').count() === 2 &&
    /1 מתוך 80/.test(await p.innerText('#m')));
  for (const phone of phones) {
    await p.setViewportSize(phone);
    const layouts = await p.locator('audio').evaluateAll(players => players.map((player, i) => {
      const label = player.previousElementSibling;
      if (label?.textContent !== 'דוגמה ' + (i + 1)) return false;
      const range = document.createRange();
      range.selectNodeContents(label);
      const fragments = Array.from(range.getClientRects());
      const audio = player.getBoundingClientRect();
      return fragments.length > 0 && fragments.every(rect => rect.top === fragments[0].top &&
        rect.bottom <= audio.top && (i === 0 || rect.top >= players[i - 1].getBoundingClientRect().bottom));
    }));
    const small = await smallTargets();
    ok('samples fit with single-line labels above their own players at ' + phone.width,
      layouts.length === samples.length && layouts.every(Boolean) && !small.length && await fits(), small.join(', '));
  }
  await p.locator('#object').click();
  await p.getByText('ההתנגדות נשמרה.').waitFor();
  await p.reload();
  await p.getByText('ההתנגדות נשמרה.').waitFor();
  ok('the objection survives reopening the result page', await p.locator('#object').count() === 0);
  await p.goto(process.env.SITE + '/api/tts/listen?b=' + 'c'.repeat(32)); await p.waitForFunction(() => /שגיאה/.test(document.body.innerText));
  ok('page: a wrong link says there is an error', true); ok('page: no script errors', !errs.length, errs.join(' | ')); await b.close();
  ok('no call went to any other address', !calls.other.length, calls.other.join());
  srv.close(); globalThis.fetch = real; fs.rmSync(HOME, { recursive: true, force: true }); L.finish('blindtest', res);
})().catch(e => { console.error(e); process.exit(1); });
