// clock-ok: the test advances a fixed clock relative to the publication time.
const assert = require('node:assert/strict');
const { test, after } = require('node:test');
const { DatabaseSync } = require('node:sqlite');

let passed = 0;
after(() => console.log(`RESULT voice-publish ${passed} ${3 - passed}`));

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
    req,
    audio: text => req('?t=' + text, undefined, ''),
    stage: texts => req('/pregen', { texts }),
    fix: (text, audio) => { next = audio; return req('/fix', { t: text }); },
    candidate: async text => (await req('/candidate?t=' + text)).headers.get('x-voice-candidate'),
    publish: (text, candidate, verdict) => req('/publish', { t: text, candidate, verdict }),
  };
}

test('a candidate stays private until the exact recording passes or is approved', async t => {
  const f = await fixture(t);
  assert.equal((await f.audio('on-demand')).status, 409);
  assert.equal((await f.req('/waiting', undefined, '')).status, 401);
  assert.deepEqual((await (await f.req('/waiting')).json()).items, [
    { t: 'on-demand', v: 'he-IL-Chirp3-HD-Kore', r: 0.9 },
  ]);
  assert.deepEqual((await (await f.stage(['hello'])).json()).res, ['staged']);
  assert.equal((await f.audio('hello')).status, 409);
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

test('online speech uses the browser voice while an on-demand recording is pending', async t => {
  const f = await fixture(t);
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
