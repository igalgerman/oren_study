// clock-ok: the test advances a fixed clock relative to the publication time.
require('./lib'); // #284 and #791: every suite loads it
const assert = require('node:assert/strict');
const { test, after } = require('node:test');
const { DatabaseSync } = require('node:sqlite');

let passed = 0;
after(() => console.log(`RESULT voice-publish ${passed} ${7 - passed}`));

const worker = import(process.env.VOICE_TEST_WORKER || '../cf/dist/_worker.js').then(m => m.default);
function database() {
  const db = new DatabaseSync(':memory:');
  const prepare = (sql, args = []) => {
    const run = method => {
      const bound = args.map(value => value instanceof ArrayBuffer ? new Uint8Array(value) : value);
      return /\?1/.test(sql)
        ? db.prepare(sql)[method](Object.fromEntries(bound.map((value, i) => [i + 1, value])))
        : db.prepare(sql)[method](...bound);
    };
    return {
      bind: (...values) => prepare(sql, values),
      first: async () => run('get') || null,
      all: async () => ({ results: run('all'), meta: { size_after: 0 } }),
      run: async () => ({ meta: run('run') }),
    };
  };
  return { prepare, exec: async sql => db.exec(sql) };
}

async function fixture(t, shards = false) {
  const app = await worker;
  const env = { DB: database(), SAVES: { get: async () => null }, GOOGLE_TTS_KEY: 'test', DIAG_KEY: 'parent' };
  if (shards) Object.assign(env, { VOICE1: database(), VOICE2: database() });
  let next = 'first recording';
  t.mock.method(globalThis, 'fetch', async () => Response.json({ audioContent: Buffer.from(next).toString('base64') }));
  const req = (path, body, key = 'parent', method = body === undefined ? 'GET' : 'POST') =>
    app.fetch(new Request('https://voice.test/api/tts' + path, {
      method, headers: { 'x-admin-key': key }, body: body === undefined ? undefined : JSON.stringify(body),
    }), env);
  return {
    env,
    req,
    audio: text => req('?t=' + text, undefined, ''),
    stage: texts => req('/pregen', { texts }),
    fix: (text, audio, choices) => { next = audio; return req('/fix', { t: text, ...choices }); },
    candidate: async text => (await req('/candidate?t=' + text)).headers.get('x-voice-candidate'),
    publish: (text, candidate, verdict) => req('/publish', { t: text, candidate, verdict }),
  };
}

test('a recording made ahead or again stays private until the exact one passes or is approved', async t => {
  const f = await fixture(t);
  const live = await f.audio('on-demand'); // no clip and nothing waiting: made, stored and played at once
  assert.equal(live.status, 200);
  assert.equal(await live.text(), 'first recording');
  assert.deepEqual((await (await f.stage(['hello'])).json()).res, ['staged']);
  const early = await f.audio('hello'); // #6806 no live clip: the waiting recording plays
  assert.equal(early.status, 200);
  assert.equal(early.headers.get('cache-control'), 'no-store');
  assert.equal(await early.text(), 'first recording');
  assert.equal((await f.req('/candidate?t=hello', undefined, '')).status, 401);
  const first = await f.candidate('hello');
  assert.ok(first);
  assert.equal((await f.publish('hello', first, 'fail')).status, 400);
  assert.equal((await f.publish('hello', first, 'pass')).status, 200);
  assert.equal(await (await f.audio('hello')).text(), 'first recording');
  assert.equal((await f.fix('hello', 'replacement')).status, 200);
  const stale = await f.candidate('hello');
  assert.notEqual(first, stale);
  assert.equal((await f.fix('hello', 'approved replacement')).status, 200);
  const second = await f.candidate('hello');
  assert.notEqual(stale, second);
  assert.equal((await f.req('/candidate?t=hello&id=' + stale)).status, 404);
  assert.equal((await f.publish('hello', stale, 'pass')).status, 409);
  assert.equal(await (await f.audio('hello')).text(), 'first recording');
  assert.equal((await f.publish('hello', second, 'parent')).status, 200);
  assert.equal(await (await f.audio('hello')).text(), 'approved replacement');
  passed++;
});

test('a chosen reading keeps old audio live and retries reuse the exact replacement', async t => {
  const f = await fixture(t);
  const text = 'שָׁלוֹם חבר';
  const audio = () => f.audio(encodeURIComponent(text));
  assert.equal(await (await audio()).text(), 'first recording');
  const repair = 'a'.repeat(64);
  const fix = () => f.fix(text, 'chosen reading', { words: { שלום: 'שאלום' }, only: { שלום: 'שלום' }, repair });
  const result = await (await fix()).json();
  assert.ok(result.candidate);
  assert.equal(result.sent, 'שלום חבר');
  assert.equal((await (await fix()).json()).reused, true);
  const status = () => f.req('/candidate?t=' + encodeURIComponent(text), undefined, 'parent', 'HEAD');
  assert.equal((await status()).headers.get('x-voice-candidate'), result.candidate);
  assert.equal((await status()).headers.get('x-voice-live'), null);
  assert.equal(await (await audio()).text(), 'first recording');
  assert.equal((await f.publish(text, result.candidate, 'fail')).status, 400);
  assert.equal((await f.publish(text, result.candidate, 'parent')).status, 200);
  assert.equal((await status()).headers.get('x-voice-live'), result.candidate);
  assert.equal(await (await audio()).text(), 'chosen reading');
  assert.equal((await (await fix()).json()).reused, true);
  assert.equal(globalThis.fetch.mock.callCount(), 2);
  assert.equal((await f.req('/fix', { t: 'missing clip', repair })).status, 404);
  assert.equal(globalThis.fetch.mock.callCount(), 2);
  passed++;
});

test('one switch restores multiple clips through the 30-day rollback window', async t => {
  const f = await fixture(t, true);
  const publish = async text => {
    const candidate = await f.candidate(text);
    assert.ok(candidate);
    assert.equal((await f.publish(text, candidate, 'pass')).status, 200);
  };
  const status = async () => (await f.req('/status')).json();
  const start = Date.now();
  const day = 864e5;
  t.mock.method(Date, 'now', () => start);
  await f.stage(['one', 'two']);
  await publish('one');
  await publish('two');
  const previous = await status();
  await f.fix('one', 'new one');
  await publish('one');
  await f.fix('two', 'new two');
  await publish('two');
  assert.equal(await (await f.audio('one')).text(), 'new one');
  assert.equal(await (await f.audio('two')).text(), 'new two');
  const live = await status();
  assert.ok(live.previous > previous.release);
  Date.now.mock.mockImplementation(() => start + 30 * day + 1);
  assert.equal((await f.req('/rollback', { version: previous.release })).status, 409);
  Date.now.mock.mockImplementation(() => start + 30 * day);
  assert.equal((await f.req('/move', {})).status, 200);
  assert.equal((await f.req('/rollback', { version: previous.release }, '')).status, 401);
  assert.equal((await f.req('/rollback', { version: previous.release })).status, 200);
  assert.equal(await (await f.audio('one')).text(), 'first recording');
  assert.equal(await (await f.audio('two')).text(), 'first recording');
  const restored = await status();
  assert.equal(restored.release, previous.release);
  assert.ok(restored.ver > live.ver);
  await f.fix('one', 'next one');
  await publish('one');
  assert.equal(await (await f.audio('one')).text(), 'next one');
  assert.equal(await (await f.audio('two')).text(), 'first recording');
  Date.now.mock.mockImplementation(() => start + 61 * day);
  // The maintenance route reports another batch when it collects expired history.
  const swept = await (await f.req('/move', {})).json();
  assert.equal(swept.ok, true);
  assert.equal(swept.more, true);
  assert.equal(await (await f.audio('one')).text(), 'next one');
  assert.equal(await (await f.audio('two')).text(), 'first recording');
  passed++;
});

// #5764 the levelled clip of the voice tools is a normal release
test('a levelled clip is a release for the voice key only, never over a waiting one, and rolls back', async t => {
  const f = await fixture(t, true);
  const app = await worker, crypto = require('node:crypto');
  const KEY = 'v'.repeat(64);
  await f.req('/status'); // creates the tables
  await f.env.DB.prepare('CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY,v TEXT)').run();
  await f.env.DB.prepare('INSERT INTO meta(k,v) VALUES(?,?)').bind('ttskey:' + crypto.createHash('sha256').update(KEY).digest('hex'), String(Date.now() + 3600e3)).run();
  const sha = s => crypto.createHash('sha256').update(s).digest('hex');
  const level = (text, src, body, headers = { 'x-voice-key': KEY }) => app.fetch(new Request(
    'https://voice.test/api/tts/level?t=' + text + '&src=' + sha(src), { method: 'POST', headers, body }), f.env);
  const state = async () => (await app.fetch(new Request('https://voice.test/api/tts/level', { headers: { 'x-voice-key': KEY } }), f.env)).json();
  const id = text => crypto.createHash('sha256').update('he-IL-Chirp3-HD-Kore|0.90|' + text).digest('hex').slice(0, 16);
  assert.equal(await (await f.audio('one')).text(), 'first recording');
  for (const headers of [{}, { 'x-admin-key': 'parent' }, { 'x-voice-key': 'w'.repeat(64) }])
    assert.equal((await level('one', 'first recording', 'louder', headers)).status, 401);
  assert.equal((await level('one', 'another clip', 'louder')).status, 409);
  const before = (await (await f.req('/status')).json());
  await f.stage(['one-new']);
  assert.equal((await level('one-new', 'first recording', 'louder')).status, 409, 'awaiting approval');
  assert.ok((await state()).waiting.includes(id('one-new')));
  assert.equal((await level('one', 'first recording', 'louder')).status, 200);
  assert.equal(await (await f.audio('one')).text(), 'louder');
  const live = await (await f.req('/status')).json();
  assert.ok(live.ver > before.ver && live.release > before.release);
  assert.ok((await state()).done.includes(id('one')));
  assert.equal((await f.req('/rollback', { version: 0 })).status, 200);
  assert.equal(await (await f.audio('one')).text(), 'first recording');
  assert.ok((await state()).done.includes(id('one')), 'a rolled back levelling is not made again');
  // a later recording is levelled again, and its original is kept past the rollback window
  await f.fix('one', 'second recording');
  assert.equal((await f.publish('one', await f.candidate('one'), 'pass')).status, 200);
  assert.ok(!(await state()).done.includes(id('one')));
  assert.equal((await level('one', 'second recording', 'second louder')).status, 200);
  const later = Date.now() + 31 * 864e5;
  t.mock.method(Date, 'now', () => later);
  await f.req('/move', {});
  const rows = [];
  for (const db of [f.env.DB, f.env.VOICE1, f.env.VOICE2]) {
    await db.exec('CREATE TABLE IF NOT EXISTS tts_audio(key TEXT PRIMARY KEY,bin BLOB,created INTEGER)');
    rows.push(...(await db.prepare('SELECT bin FROM tts_audio').all()).results.map(r => Buffer.from(r.bin).toString()));
  }
  assert.ok(rows.includes('second recording'), 'the original stays');
  passed++;
});

// #6806 nothing publishes by itself while Gemini is paused
test('a recording made ahead plays before review, a replacement of a live clip waits for the parent', async t => {
  const f = await fixture(t, true);
  await f.stage(['ahead']);
  assert.equal(await (await f.audio('ahead')).text(), 'first recording');
  const waiting = await f.candidate('ahead');
  assert.ok(waiting, 'still waiting for review');
  assert.equal((await f.publish('ahead', waiting, 'parent')).status, 200);
  assert.equal((await f.fix('ahead', 'replacement')).status, 200);
  assert.equal(await (await f.audio('ahead')).text(), 'first recording');
  assert.equal((await f.publish('ahead', await f.candidate('ahead'), 'parent')).status, 200);
  assert.equal(await (await f.audio('ahead')).text(), 'replacement');
  passed++;
});

test('online speech uses the browser voice when the waiting recording is gone', async t => {
  const f = await fixture(t);
  await f.stage(['on-demand']);
  await f.env.DB.exec('DELETE FROM tts_audio');
  const vm = require('node:vm');
  const fs = require('node:fs');
  const core = fs.readFileSync(require('node:path').join(__dirname, '../core.html'), 'utf8');
  const googleSay = core.slice(core.indexOf('function googleSay('), core.indexOf('/* #435 emit'));
  const spoken = [];
  const noop = () => {};
  const context = {
    MISS: new Map(), GV: { ms: 100 }, navigator: { onLine: true }, GEN: { v: 'en-US-Chirp3-HD-Despina' },
    Audio: class { pause() {} play() { return Promise.reject(new Error('no audio')); } },
    fetch: (url, opts) => f.req(url, undefined, '', opts?.method),
    ttsUrl: text => '?t=' + text, ttsParts: text => text.split(' '), plain: text => text, partEn: () => true,
    evHash: text => text, speechSynthesis: { cancel: noop }, window: {}, sqOld: () => false,
    setTimeout, clearTimeout, duck: noop, track: noop, clipLog: noop, vo: noop, logIssue: noop,
    vmMark: noop, sqTag: () => ({}), BUILD: 'test',
    browserSay: (text, lang, why, slow, done) => { spoken.push({ text, lang, why }); done(); },
  };
  const speak = vm.runInNewContext(googleSay + '\ngoogleSay', context);
  await new Promise(resolve => speak('on-demand', 'en', 0, 0, false, resolve));
  assert.deepEqual(spoken, [{ text: 'on-demand', lang: 'en', why: 'voice-approval' }]);
  passed++;
});

test('a typed message the game asked for reaches no Gemini route in the check', async t => {
  const f = await fixture(t);
  const fs = require('node:fs'), os = require('node:os'), path = require('node:path'), http = require('node:http');
  const { spawn } = require('node:child_process');
  const typed = 'סבתא צפורה מחכה לך בגינה', listed = 'כלב גדול'; // made up
  assert.equal((await f.audio(encodeURIComponent(typed))).status, 200);
  await f.stage([listed]);
  const gemini = [];
  const srv = http.createServer((q, a) => {
    const chunks = [];
    q.on('data', d => chunks.push(d)).on('end', async () => {
      const u = new URL(q.url, 'http://x'), body = Buffer.concat(chunks).toString();
      const send = async r => { a.writeHead(r.status, Object.fromEntries(r.headers)); a.end(Buffer.from(await r.arrayBuffer())); };
      if (['/api/tts/nikud', '/api/tts/verify', '/api/tts/respell'].includes(u.pathname)) gemini.push(body);
      const app = await worker;
      send(await app.fetch(new Request('https://voice.test' + q.url, { method: q.method,
        headers: { ...q.headers, 'x-admin-key': 'parent' }, body: body || undefined }), f.env));
    });
  });
  await new Promise(r => srv.listen(0, '127.0.0.1', r));
  const home = fs.mkdtempSync(path.join(os.tmpdir(), 'vpriv-')), pre = path.join(home, '.cache', 'oren-pregen'), vc = path.join(home, '.cache', 'oren-voicecheck');
  fs.mkdirSync(pre, { recursive: true }); fs.mkdirSync(vc, { recursive: true });
  fs.writeFileSync(path.join(pre, 'said.json'), JSON.stringify([listed])); fs.writeFileSync(path.join(pre, 'said.kind'), 'real');
  fs.writeFileSync(path.join(vc, 'state.json'), '{}');
  const child = spawn(process.execPath, [path.join(__dirname, '../cf/tools/voicecheck.js')], { env: { PATH: process.env.PATH, HOME: home, USERPROFILE: home,
    SITE: 'http://127.0.0.1:' + srv.address().port, NO_PROXY: '127.0.0.1', PER_MIN: '100000', DAILY: '1000' } });
  const code = await new Promise(r => { child.stdout.resume(); child.stderr.resume(); child.on('close', r); });
  srv.close();
  assert.equal(code, 0);
  assert.deepEqual(gemini, [], '#6806 paused: nothing is sent, neither the listed sentence nor the typed one');
  passed++;
});
