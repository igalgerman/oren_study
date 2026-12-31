// clock-ok: the dates only name today's counter, read by the worker from the same clock
// #5764 the recorded voice clips are trimmed and levelled (cf/tools/voicelevel.js). The fake site is the real worker bundle with SQLite as D1,
// so it refuses what the real one refuses; a fake Google counts every call. Audio is made and measured here with ffmpeg, independently of the tool.
// The last part plays a levelled clip and a new-format clip to the end in Chromium and WebKit (CI installs both).
const L = require('./lib');
const fs = require('fs'), path = require('path'), crypto = require('crypto');
const { spawnSync } = require('child_process');
const { DatabaseSync } = require('node:sqlite');
const V = require('../cf/tools/voicelevel.js');
const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (c || !i ? '' : ' — ' + i));

// ---- audio
const SR = 24000, amp = db => 10 ** (db / 20), db = a => 20 * Math.log10(a);
const ffmpeg = (args, input) => { const r = spawnSync('ffmpeg', ['-v', 'error', ...args], { input, maxBuffer: 1 << 26 }); if (r.status !== 0) throw new Error('ffmpeg failed'); return r.stdout; };
const mp3 = (x, rate = '32k') => ffmpeg(['-f', 'f32le', '-ar', String(SR), '-ac', '1', '-i', 'pipe:0', '-c:a', 'libmp3lame', '-b:a', rate, '-f', 'mp3', 'pipe:1'], Buffer.from(x.buffer));
const pcm = bin => { const b = ffmpeg(['-i', 'pipe:0', '-f', 'f32le', '-ac', '1', '-ar', String(SR), 'pipe:1'], bin); return new Float32Array(b.buffer.slice(b.byteOffset, b.byteOffset + b.length)); };
/* parts: [seconds, dBFS of the tone (null = silence)] */
const signal = parts => { const x = []; for (const [s, level] of parts) for (let i = 0; i < s * SR; i++) {
  x.push(level === null ? 0 : amp(level) * Math.SQRT2 * Math.sin(2 * Math.PI * 220 * i / SR)); } return Float32Array.from(x, v => Math.max(-1, Math.min(1, v))); };
const audible = x => { let a = 0, b = x.length - 1; while (a < x.length && Math.abs(x[a]) < amp(-50)) a++; while (b > a && Math.abs(x[b]) < amp(-50)) b--; return { lead: a / SR, trail: (x.length - 1 - b) / SR, a, b }; };
const peak = x => x.reduce((m, v) => Math.max(m, Math.abs(v)), 0);
const rms = (x, a, b) => { let s = 0; for (let i = a; i < b; i++) s += x[i] * x[i]; return Math.sqrt(s / (b - a)); };
/* the loudness of the speech only: the 10 ms blocks within 12 dB of the loudest */
const speech = x => { const F = []; for (let i = 0; i + 240 <= x.length; i += 240) F.push(rms(x, i, i + 240)); const top = Math.max(...F);
  const on = F.filter(f => f > top * amp(-12)); return db(Math.sqrt(on.reduce((s, f) => s + f * f, 0) / on.length)); };

const SAMPLES = {
  quiet: [[0.3, null], [0.6, -42], [0.3, null]],
  loud: [[0.2, null], [0.6, -2], [0.2, null]],
  'long silent edges': [[1.5, null], [0.5, -20], [2, null]],
  'one very short word': [[0.4, null], [0.12, -26], [0.4, null]],
  'quiet first and last sound': [[0.5, null], [0.1, -48], [0.4, -18], [0.1, -48], [0.5, null]],
};

// ---- the fake site: the real worker
function database(env) {
  const db = new DatabaseSync(':memory:');
  const prepare = (sql, args = []) => {
    const run = m => { const a = args.map(v => v instanceof ArrayBuffer ? new Uint8Array(v) : v);
      return /\?1/.test(sql) ? db.prepare(sql)[m](Object.fromEntries(a.map((v, i) => [i + 1, v]))) : db.prepare(sql)[m](...a); };
    return { bind: (...v) => prepare(sql, v), first: async () => run('get') || null,
      all: async () => ({ results: run('all'), meta: { size_after: env.size } }), run: async () => ({ meta: run('run') }) };
  };
  return { db, prepare, exec: async sql => db.exec(sql) };
}
const KEY = 'v'.repeat(64);
let google = 0, audio = null;
globalThis.fetch = async () => { google++; return new Response(JSON.stringify({ audioContent: audio.toString('base64') })); };
async function site() {
  const app = (await import(require('url').pathToFileURL(process.env.VOICE_TEST_WORKER || path.join(L.ROOT, 'cf', 'dist', '_worker.js')).href)).default;
  const env = { size: 0, GOOGLE_TTS_KEY: 'k', DIAG_KEY: 'parent', SAVES: { get: async () => null }, TTS_DAY_BUDGET: '100000' };
  env.DB = database(env); env.VOICE1 = database(env); env.VOICE2 = database(env);
  const req = (p, init) => app.fetch(new Request('https://voice.test' + p, init), env);
  const admin = (p, body) => req(p, { method: body === undefined ? 'GET' : 'POST', headers: { 'x-admin-key': 'parent' }, body: body && JSON.stringify(body) });
  await admin('/api/tts/status');
  env.DB.db.exec('CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY,v TEXT)');
  env.DB.db.prepare('INSERT INTO meta(k,v) VALUES(?,?)').run('ttskey:' + crypto.createHash('sha256').update(KEY).digest('hex'), String(Date.now() + 3600e3));
  const S = { env, admin, asked: [], uploads: 0, list: [] };
  S.seed = async (text, x) => { audio = Buffer.isBuffer(x) ? x : mp3(x); const r = await req('/api/tts?t=' + encodeURIComponent(text)); if (r.status !== 200) throw new Error('seed ' + r.status); };
  S.setList = async texts => { S.list = texts; await admin('/api/tts/list', texts); };
  S.heard = async text => Buffer.from(await (await req('/api/tts?t=' + encodeURIComponent(text), { headers: { 'x-cache-only': '1' } })).arrayBuffer());
  S.fetch = async (url, init = {}) => { const u = new URL(url);
    if (u.pathname === '/api/tts') S.asked.push(u.searchParams.get('t'));
    if (u.pathname === '/api/tts/level' && init.method === 'POST') S.uploads++;
    return req(u.pathname + u.search, init); };
  S.lines = [];
  S.run = () => V.run({ site: 'https://voice.test', key: KEY, fetch: S.fetch, log: l => S.lines.push(l) });
  return S;
}
const good = bin => { const x = pcm(bin), e = audible(x); return e.lead < 0.1 && e.trail < 0.1 && Math.abs(speech(x) - V.TARGET) <= 1.5 && db(peak(x)) <= -1; };

(async () => {
  // 1. sample audio
  const made = {};
  for (const [name, parts] of Object.entries(SAMPLES)) {
    const r = V.processClip(mp3(signal(parts))); ok(name + ': the clip passes the tool\'s checks', !!r.out, r.why);
    if (!r.out) continue; made[name] = r.out;
    const x = pcm(r.out), e = audible(x);
    ok(name + ': under 0.1 s of silence at each edge', e.lead < 0.1 && e.trail < 0.1, e.lead.toFixed(3) + ' ' + e.trail.toFixed(3));
    ok(name + ': loudness within 1.5 dB of the target', Math.abs(speech(x) - V.TARGET) <= 1.5, speech(x).toFixed(2));
    ok(name + ': peak at or below -1 dBFS', db(peak(x)) <= -1, db(peak(x)).toFixed(2));
    const sound = parts.filter(p => p[1] !== null).reduce((s, p) => s + p[0], 0);
    ok(name + ': nothing is cut off', (e.b - e.a) / SR >= sound - 0.02, ((e.b - e.a) / SR).toFixed(3) + ' of ' + sound);
  }
  { const x = pcm(made['quiet first and last sound'] || mp3(signal([[1, null]]))), e = audible(x), ms = s => Math.round(s * SR);
    const first = db(rms(x, e.a + ms(0.02), e.a + ms(0.08))), last = db(rms(x, e.b - ms(0.08), e.b - ms(0.02))), body = db(rms(x, e.a + ms(0.2), e.a + ms(0.4)));
    ok('the quiet first and last sounds are still there, still quieter than the word', first < body - 20 && first > body - 40 && last < body - 20 && last > body - 40, [first, last, body].map(n => n.toFixed(1)).join(' ')); }
  ok('a silent clip passes nothing', !V.processClip(mp3(signal([[0.5, null]]))).out && !V.processClip(Buffer.from('not audio')).out);

  // 2. a run over the fake site
  { const S = await site(); const texts = ['מִשְׁפָּט אֶחָד', 'מִשְׁפָּט שְׁנַיִם', 'מִשְׁפָּט שָׁלוֹשׁ'];
    await S.seed(texts[0], signal(SAMPLES.quiet)); await S.seed(texts[1], signal(SAMPLES.loud)); await S.seed(texts[2], signal(SAMPLES['long silent edges']));
    await S.seed('מִשְׁפָּט שֶׁל הוֹרֶה', signal(SAMPLES.loud));   // published, not in the sentence list
    await S.seed('מִשְׁפָּט שָׁקֵט', signal([[0.5, null]]));       // cannot pass the checks
    await S.admin('/api/tts/pregen', { texts: ['מִשְׁפָּט מְמַתִּין'] });   // awaiting approval
    await S.setList([...texts, 'מִשְׁפָּט שָׁקֵט', 'מִשְׁפָּט מְמַתִּין', 'מִשְׁפָּט שֶׁלֹּא הֻקְלַט']);
    const g0 = google, silent = await S.heard('מִשְׁפָּט שָׁקֵט');
    const a = await S.run();
    ok('every published clip of the list is levelled', a.code === 0 && a.processed === 3 && (await Promise.all(texts.map(S.heard))).every(good), a.line);
    ok('a clip that fails the checks is not uploaded, the old one plays', S.uploads === 3 && (await S.heard('מִשְׁפָּט שָׁקֵט')).equals(silent));
    ok('each published clip is read back for the counts', a.outside === 0 && a.edges === 0 && a.unread === 0 && texts.every(t => S.asked.filter(x => x === t).length === 2), a.line);
    ok('left counts the rest: waiting, never recorded, failed the checks', a.left === 3 && a.waiting === 1 && a.missing === 1 && a.failed === 1, a.line);
    ok('the line has the counts the issue asks for', /processed 3\b.*left 3\b.*outside the loudness band 0\b.*edges of 0\.1 s or more 0\b.*voice store \d+%/.test(a.line), a.line);
    ok('only clips of the sentence list are downloaded, none that waits', S.asked.every(t => S.list.includes(t)) && !S.asked.includes('מִשְׁפָּט מְמַתִּין'), String(S.asked.length));
    ok('no sentence reaches the log', !/[֐-׿]/.test(S.lines.join('\n') + a.line));
    const before = await (await S.admin('/api/tts/status')).json(); S.uploads = 0; S.asked = [];
    const b = await S.run(), after = await (await S.admin('/api/tts/status')).json();
    ok('a second run changes nothing', b.code === 0 && b.processed === 0 && b.done === 3 && S.uploads === 0 && after.release === before.release && after.ver === before.ver && !S.asked.some(t => texts.includes(t)), b.line);
    ok('no Google call', google === g0, String(google - g0));
    ok('a refused key fails the run', (await V.run({ site: 'https://voice.test', key: 'w'.repeat(64), fetch: S.fetch, log: () => {} })).code === 1); }

  // 3. the daily limit and a full voice store: a later run goes on
  { const S = await site(); const texts = ['אָלֶף', 'בֵּית', 'גִּימֶל'];
    for (const t of texts) await S.seed(t, signal(SAMPLES.quiet));
    await S.setList(texts); const g0 = google, day = 'voicelevel:' + new Date().toISOString().slice(0, 10);
    S.env.DB.db.prepare('INSERT INTO meta(k,v) VALUES(?,?)').run(day, '1999');
    const a = await S.run(); ok('the daily limit stops the run', a.code === 0 && a.processed === 1 && a.left === 2 && /daily limit/.test(a.line), a.line);
    S.env.DB.db.prepare('DELETE FROM meta WHERE k=?').run(day); S.env.size = 460e6;
    const b = await S.run(); ok('a full voice store stops the run', b.code === 0 && b.processed === 0 && b.left === 2 && /voice store full/.test(b.line) && /voice store 92%/.test(b.line), b.line);
    S.env.size = 0; const c = await S.run(); ok('a later run does the rest', c.processed === 2 && c.done === 1 && c.left === 0 && (await Promise.all(texts.map(S.heard))).every(good), c.line);
    ok('no Google call on the way', google === g0); }

  // 4. the target is near the median of the clips: far from it, nothing is published
  { const S = await site(); const texts = Array.from({ length: 20 }, (_, i) => 'מִלָּה ' + 'אבגדהוזחטיכלמנסעפצקר'[i]);
    const x = mp3(signal(SAMPLES.quiet)); for (const t of texts) await S.seed(t, x);
    await S.setList(texts); const a = await S.run();
    ok('clips far from the target: nothing is published and the run fails with the median', a.code === 1 && S.uploads === 0 && /median of the clips is -4[0-9]/.test(a.line), a.line); }

  // 4b. Failed clips count toward the sample size, while the median uses only passing clips.
  const clicks = new Float32Array(SR);
  for (let i = 0; i < SR; i += 480) clicks[i] = 0.5;   // peaks too high to be made louder
  const unsuitable = mp3(clicks);
  ok('the sample of clicks fails the checks', !V.processClip(unsuitable).out);
  for (const [failures, sample, shouldPublish] of [[20, 'quiet', false], [20, 'long silent edges', true], [1, 'quiet', true]]) {
    const S = await site(), bad = Array.from({ length: failures }, (_, i) => 'קוֹל ' + 'אבגדהוזחטיכלמנסעפצקר'[i]);
    const fresh = ['חָדָשׁ אֶחָד', 'חָדָשׁ שְׁנַיִם'];
    const passing = mp3(signal(SAMPLES[sample]));
    for (const t of bad) await S.seed(t, unsuitable);
    for (const t of fresh) await S.seed(t, passing);
    await S.setList([...bad, ...fresh]);
    const a = await S.run();
    if (shouldPublish) {
      ok(failures + ' failures: passing clips are published', a.code === 0 && S.uploads === 2 &&
        a.processed === 2 && a.failed === failures && (await Promise.all(fresh.map(S.heard))).every(good), a.line);
    } else {
      ok('many sampled clips with few passes far from the target: nothing is published', a.code === 1 &&
        S.uploads === 0 && /median of the clips is -4[0-9]/.test(a.line), a.line);
    }
  }

  // 5. the job that runs it keeps no audio
  { const y = fs.readFileSync(path.join(L.ROOT, '..', '.github', 'workflows', 'deploy.yml'), 'utf8').split(/^  (?=[a-z-]+:$)/m).find(j => j.startsWith('voice-level:')) || '';
    ok('deploy.yml runs the tool in its own job, with the voice key', /voicekey\.js/.test(y) && /voicelevel\.js/.test(y));
    ok('that job keeps no cache and no artifact', y && !/actions\/cache|upload-artifact/.test(y)); }

  // 6. both kinds of clip play to the end in the browsers of the family devices
  const clips = { levelled: made.loud || mp3(signal(SAMPLES.loud), '64k'), 'new format (64 kbps)': mp3(signal(SAMPLES.loud), '64k') };
  const pw = require('playwright'), served = [];
  const server = require('http').createServer((q, a) => {   // as the site serves a clip, with ranges (media players ask for them)
    const bin = served[+q.url.slice(1, -4)];
    if (!q.url.endsWith('.mp3') || !bin) { a.writeHead(200, { 'content-type': 'text/html; charset=utf-8' }); return a.end('<!doctype html><button>▶</button>'); }
    const m = /bytes=(\d+)-(\d*)/.exec(q.headers.range || ''), from = m ? +m[1] : 0, to = m && m[2] ? +m[2] : bin.length - 1;
    a.writeHead(m ? 206 : 200, { 'content-type': 'audio/mpeg', 'accept-ranges': 'bytes', 'content-length': to - from + 1, ...(m ? { 'content-range': `bytes ${from}-${to}/${bin.length}` } : {}) });
    a.end(bin.subarray(from, to + 1)); });
  await new Promise(r => server.listen(0, '127.0.0.1', r));
  const base = 'http://127.0.0.1:' + server.address().port + '/';
  for (const name of ['chromium', 'webkit']) {
    let browser;
    try { browser = await pw[name].launch(name === 'chromium' ? { args: ['--autoplay-policy=no-user-gesture-required'] } : {}); }
    catch (e) {   // a cloud session has no WebKit; in CI it must be there
      if (process.env.CI !== 'true' && name === 'webkit') { console.log('not run here: WebKit is not installed'); continue; }
      ok(name + ' starts', false, e.message.split('\n')[0]); continue; }
    const page = await browser.newPage(); await page.goto(base);
    for (const [i, [kind, bin]] of Object.entries(clips).entries()) {
      served[i] = bin;
      await page.evaluate(src => { window.r = null; document.querySelector('button').onclick = () => { const a = new Audio(src); const no = why => { window.r = window.r || { why }; };
        a.onended = () => { window.r = { t: a.currentTime, d: a.duration }; }; a.onerror = () => no('error ' + (a.error && a.error.code)); setTimeout(() => no('no end'), 8000); a.play().catch(e => no(e.name)); }; }, '/' + i + '.mp3');
      await page.click('button');
      const r = await (await page.waitForFunction(() => window.r, null, { timeout: 10000 })).jsonValue();
      ok(name + ': the ' + kind + ' clip plays to the end', !r.why && r.t > 0.4 && r.t >= r.d - 0.1, JSON.stringify(r));
    }
    await browser.close();
  }
  server.close(); server.closeAllConnections();
  L.finish('voicelevel', res);
})().catch(e => { ok('crash', false, e.stack); L.finish('voicelevel', res); });
