const L = require('./lib');
const assert = require('node:assert/strict');
const { pathToFileURL } = require('node:url');
const path = require('node:path');
const crypto = require('node:crypto');
const { rate, decide, heardFrom } = require('../cf/tools/blindtest.js');

(async () => {
  const rows = Array.from({ length: 40 }, (_, i) => ({ ipa: 'ˈsefeʁ', c: [2*i, 2*i+1] }));
  const controls = rows.slice(0, 10).map(({ ipa, c }) => ({ n: c[0], ipa, wrong: 'saˈfaʁ' }));
  const marks = [{ i: 0, c: [{ n: 0, w: [] }] }];
  const output = [], log = line => output.push(line);
  const models = ['a', 'b', 'failed'];
  const heard = new Map(), progress = {};
  let remaining = 20;
  const listen = async (model, n) => {
    if (!remaining) return { deferred: true };
    remaining--;
    const key = model + ':' + n;
    assert(!heard.has(key), 'a completed listen is never repeated');
    heard.set(key, true);
    return { ipa: model === 'failed' ? 'saˈfaʁ' : n % 2 ? 'seˈfeʁ' : 'ˈsefeʁ', natural: false };
  };
  const run = () => rate({ rows, marks, controls, models, progress, listen, log, save: async () => {} });
  assert.equal((await run()).complete, false);
  remaining = 200;
  const result = await run();
  assert.equal(result.complete, true);
  assert.equal(result.ratings.length, 80);
  assert.equal(result.ratings[0].status, 'good');
  assert.equal(result.ratings[1].status, 'bad');
  assert.deepEqual(result.ratings[1].stress, [0]);
  assert.equal(result.ratings[0].natural, false);
  assert.deepEqual(result.ratings[0].parent.w, []);
  assert(output.some(line => line.startsWith('PASS a')));
  assert(output.some(line => line.startsWith('FAIL failed')));
  assert(!heard.has('failed:79'));
  assert.equal(decide(result.ratings, Object.fromEntries(rows.flatMap(({c}) => [[c[0], 'google-plain'], [c[1], 'google-nikud']]))).id, 'google-plain');
  const forms = Object.fromEntries(rows.flatMap(({c}) => [[c[0], 'google-plain'], [c[1], 'google-nikud']]));
  assert.equal(decide(result.ratings.map(r => ({ ...r, status: 'unknown' })), forms).id, 'neither');
  assert.equal(decide(result.ratings.map(r => ({ ...r, status: r.n % 2 ? 'good' : 'bad' })), forms).id, 'google-nikud');
  assert.equal(decide(result.ratings.map(r => ({ ...r, status: 'good' })), forms).id, 'google-plain');
  const disagree = await rate({
    rows, marks: [], controls, models: ['a', 'b'], progress: {}, save: async () => {}, log,
    listen: async (model, n) => ({ ipa: model === 'b' && n % 2 ? 'seˈfeʁ' : 'ˈsefeʁ', natural: true }),
  });
  assert.equal(disagree.ratings[1].status, 'unknown');
  const interrupted = {};
  const resumable = { rows, marks: [], controls, models: ['a', 'b'], progress: interrupted, save: async () => {}, log };
  await assert.rejects(rate({ ...resumable, listen: async (model, n) => {
    if (model === 'a' && n === 21) throw new Error('listener unavailable');
    return { ipa: 'ˈsefeʁ' };
  } }), /listener unavailable/);
  assert.equal(Object.hasOwn(interrupted.a, 21), false);
  assert.equal((await rate({ ...resumable, listen: async (model, n) => {
    assert(!Object.hasOwn(interrupted[model], n));
    return { ipa: 'ˈsefeʁ' };
  } })).complete, true);
  const failed = await rate({
    rows, marks: [], controls, models: ['a', 'b'], progress: {}, save: async () => {}, log,
    listen: async () => ({ ipa: null }),
  });
  assert.equal(failed.complete, false);
  assert.equal(failed.reason, 'no judge qualified');
  assert.equal(failed.ratings, undefined);
  const joined = await rate({
    rows: rows.map(row => ({ ...row, ipa: 'ʔaˈsefeʁ' })),
    marks: [], controls: controls.map(c => ({ ...c, ipa: 'ʔaˈsefeʁ' })),
    models: ['a', 'b'], progress: {}, save: async () => {}, log,
    listen: async () => ({ ipa: 'a ˈsefeʁ' }),
  });
  assert.equal(joined.ratings.every(r => r.status === 'good'), true);
  // One judge keeps failing on one clip: the clip becomes unknown and the rating still ends.
  const stuck = { rows, marks: [], controls, models: ['a', 'b'], progress: {}, save: async () => {}, log,
    listen: async (model, n) => model === 'b' && n === 21 ? heardFrom(200, { ok: true, status: 200, res: null }) : { ipa: n % 2 ? 'seˈfeʁ' : 'ˈsefeʁ' } };
  for (let run = 0; run < 2; run++) await assert.rejects(rate(stuck), /unreadable reply; resume/);
  const ended = await rate(stuck);
  assert.equal(ended.complete, true);
  assert.equal(ended.ratings.length, 80);
  assert.equal(ended.ratings[21].status, 'unknown');
  // A model that answers 404 is skipped, before and during the rating.
  for (const from of [0, 21]) {
    const skipped = await rate({ ...stuck, models: ['old', 'a', 'b'], progress: {},
      listen: async (model, n) => model === 'old' && n >= from ? heardFrom(200, { ok: false, status: 404 }) : { ipa: 'ˈsefeʁ' } });
    assert.equal(skipped.complete, true);
    assert.deepEqual(skipped.qualification.map(q => q.model), ['a', 'b']);
  }
  assert(heardFrom(500, null).failed);
  assert.throws(() => heardFrom(401, null), /resume/);
  assert.throws(() => heardFrom(200, { ok: false, status: 503 }), /resume/);
  assert.throws(() => heardFrom(200, { ok: false, status: 400, err: 'API key not valid' }), /resume/);
  console.log('PASS qualification, quota resume, 80 ratings, parent marks, disagreement and decision');

  const bundle = process.env.WORKER_OUT || path.join(L.ROOT, 'cf', 'dist', '_worker.js');
  const { default: worker } = await import(pathToFileURL(bundle));
  const data = new Map(), k = '1'.repeat(32);
  const env = {
    DIAG_KEY: 'test-parent-key', GOOGLE_TTS_KEY: 'fake', GEMINI_KEY: 'fake',
    SAVES: { get: async key => data.get(key) ?? null, put: async (key, value) => data.set(key, value) },
  };
  const call = (route, body, admin = false) => worker.fetch(new Request('https://example.test/api/tts/' + route, {
    method: body === undefined ? 'GET' : 'POST',
    headers: admin ? { 'x-admin-key': env.DIAG_KEY } : {},
    body: body === undefined ? undefined : JSON.stringify(body),
  }), env);
  const B = 'listen/blind';
  const map = Object.fromEntries(rows.flatMap(({ c }) => [[c[0], 'google-plain'], [c[1], 'google-nikud']]));
  data.set('ttsblind', JSON.stringify({ k, s: rows.map(({ c }) => ({ t: 'secret reference', c })) }));
  assert.equal((await call(B + '/mark', { k, i: 0, c: [{n: 0, w: []}, {n: 1, w: [0]}], best: null, none: true, note: 'test note' })).status, 200);
  assert.equal((await call(B + '/map', { k, map }, true)).status, 200);
  assert.equal((await call(B + '/controls', { k, controls }, true)).status, 200);
  assert.equal((await call(B + '/results')).status, 401);
  assert.equal((await (await call(B + '?k=' + k)).json()).map, undefined);
  const content = Buffer.from('RIFF audio');
  data.set('tts:' + crypto.createHash('sha256').update('blind|0').digest('hex'), content);
  const realFetch = globalThis.fetch;
  globalThis.fetch = async (url, init) => {
    assert.match(url, /generativelanguage.googleapis.com/);
    const parts = JSON.parse(init.body).contents[0].parts;
    assert.equal(parts[0].inline_data.data, content.toString('base64'));
    assert.equal(parts[0].inline_data.mime_type, 'audio/wav');
    assert.doesNotMatch(parts[1].text, /secret reference|google-plain|sefeʁ/);
    return Response.json({ candidates: [{ content: { parts: [{ text: '{"ipa":"ˈsefeʁ","natural":true}' }] } }] });
  };
  try {
    assert.equal((await call('verify', { m: 'gemini-3.5-flash', blindClip: { k, n: 0 } })).status, 401);
    const answer = await (await call('verify', { m: 'gemini-3.5-flash', blindClip: { k, n: 0 } }, true)).json();
    assert.equal(answer.res.ipa, 'ˈsefeʁ');
  } finally { globalThis.fetch = realFetch; }
  const finished = { id: 'google-plain', ratings: result.ratings, samples: [0, 2, 4] };
  assert.equal((await call(B + '/result', { k, result: finished }, true)).status, 200);
  const read = async () => (await call(B + '/results', undefined, true)).json();
  const privateResult = await read();
  assert.equal(privateResult.result.ratings[0].parent.note, 'test note');
  assert.equal(privateResult.result.ratings[0].parent.none, true);
  assert.deepEqual(privateResult.map, map);
  assert.equal(privateResult.ready, false);
  assert.deepEqual(await (await call(B + '/result?k=' + k)).json(), { label: 'אותיות ללא ניקוד', samples: [0, 2, 4], unknown: 0, objected: false });
  assert.equal((await call(B + '/notified', { k }, true)).status, 200);
  assert.equal((await read()).ready, false);
  data.set('ttsblind:notified:' + k, JSON.stringify(Date.now() - 48 * 60 * 60 * 1000));
  assert.equal((await read()).ready, true);
  assert.equal((await call(B + '/object', { k })).status, 200);
  assert.equal((await read()).ready, false);
  console.log('PASS blind audio request, mark and result privacy, notification and objection');
  console.log('RESULT blindrating 2 0');
})().catch(error => { console.error(error); process.exitCode = 1; });
