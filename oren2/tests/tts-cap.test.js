// clock-ok: (#2661) the month the counter uses is read from the same real clock the worker reads; the month-boundary check freezes its own fixed dates
// #3870 the voice hard block: every Google text-to-speech call is counted, reserved atomically BEFORE the call, in the length actually sent,
// fails closed, follows Google's billing month (Pacific time), and the stop stays below the free-tier maximum.
// Worker bundle + a real SQLite as the fake D1 (it yields between steps, so a read-then-write race would show) + a fake Google. No browser.
const L = require('./lib');
const path = require('path'), fs = require('fs');
const { DatabaseSync } = require('node:sqlite');
const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (c || !i ? '' : ' — ' + i));
const tick = () => new Promise(r => setImmediate(r));
function fakeD1() {
  const db = new DatabaseSync(':memory:'); const D = { db, down: null };   // D.down = a function(sql, binds): throw to simulate the counter failing
  const st = sql => { let a = []; return { bind(...x) { a = x.map(v => v instanceof ArrayBuffer ? new Uint8Array(v) : v); return this; },
    async run() { await tick(); if (D.down) D.down(sql, a); const r = db.prepare(sql).run(...a); await tick(); return { meta: { changes: r.changes } }; },
    async all() { await tick(); return { results: db.prepare(sql).all(...a) }; },
    async first() { await tick(); if (D.down) D.down(sql, a); return db.prepare(sql).get(...a) || null; } }; };
  D.prepare = st; D.exec = async sql => { db.exec(sql); }; return D;
}
const SRC = fs.readFileSync(path.join(L.ROOT, 'cf', 'tools', 'make_worker.py'), 'utf8');
const ptMonth = d => { const p = new Intl.DateTimeFormat('en-US', { timeZone: 'America/Los_Angeles', year: 'numeric', month: '2-digit' }).formatToParts(d);
  return p.find(x => x.type === 'year').value + '-' + p.find(x => x.type === 'month').value; };
(async () => {
  const m = await import(require('url').pathToFileURL((process.env.VOICE_TEST_WORKER || path.join(L.ROOT, 'cf', 'dist', '_worker.js'))).href);
  const kvm = new Map(); const KV = { get: async k => kvm.get(k) || null, put: async (k, v) => { kvm.set(k, v); }, delete: async k => { kvm.delete(k); }, list: async () => ({ keys: [] }) };
  const D1 = fakeD1(); const env = { DIAG_KEY: 'sekret', GOOGLE_TTS_KEY: 'k', SAVES: KV, DB: D1 };
  const pend = []; const ctx = { waitUntil: p => pend.push(p) };
  // #5772 the voice routes need the parent key (who is refused: oren2/ci/test_site_routes.py)
  const f = (u, o, e = env) => m.default.fetch(new Request('https://oren.test' + u, { ...o, headers: { 'x-admin-key': 'sekret', ...((o || {}).headers || {}) } }), e, ctx);
  const calls = []; let gDelay = 0; let googleDown = false; const realFetch = globalThis.fetch;
  globalThis.fetch = async (u, o) => { const b = JSON.parse(o.body); calls.push(b); b.url = String(u); if (gDelay) await new Promise(r => setTimeout(r, gDelay));
    if (b.audioConfig.audioEncoding === 'MP3_64_KBPS' && !/\/v1beta1\/text:synthesize$/.test(b.url)) return new Response('{}', { status: 400 });   // as Google: that format is v1beta1 only
    if (googleDown === 'throw') throw new Error('network'); if (googleDown) return new Response('{}', { status: googleDown === true ? 500 : googleDown });
    return new Response(JSON.stringify({ audioContent: Buffer.from('MP3' + b.input.text).toString('base64') })); };
  const MK = () => 'ttsuse:' + ptMonth(new Date());
  const used = () => { const r = D1.db.prepare('SELECT v FROM meta WHERE k=?').get(MK()); return r ? +r.v : 0; };
  const setUsed = n => D1.db.prepare('INSERT INTO meta(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v').run(MK(), String(n));
  const CAP = +(/const TTS_CAP=(\d+)/.exec(SRC) || [])[1];
  const T = s => encodeURIComponent(s);
  await f('/api/tts/status');   // creates the tables
  const countedBy = async (name, run, expectCalls = 1) => {   // one call path: the counter grows by exactly the length Google got
    const u0 = used(), c0 = calls.length; await run(); await Promise.all(pend.splice(0));
    const sent = calls.slice(c0).reduce((s, c) => s + c.input.text.length, 0);
    ok('every path is counted: ' + name, calls.length - c0 === expectCalls && sent > 0 && used() - u0 === sent, 'calls ' + (calls.length - c0) + ' sent ' + sent + ' counted ' + (used() - u0)); };

  // 1. a test that fails on an uncounted path
  { const n = (SRC.match(/text:synthesize/g) || []).length; const i = SRC.indexOf('async function synth('), j = SRC.indexOf('text:synthesize');
    ok('one Google synthesize call in the whole worker source, and it is inside synth()', n === 1 && i > 0 && j > i && !SRC.slice(i + 10, j).includes('async function '), 'found ' + n);
    ok('synth() reserves the characters before it calls Google', /ttsAdd\(env/.test(SRC.slice(i, j)), SRC.slice(i, j).slice(0, 200));
    for (const f2 of ['fam_part.js', 'mcp_part.js', 'parentpush_part.js']) ok('no other file of the worker bundle calls Google TTS: ' + f2, !/text:synthesize/.test(fs.readFileSync(path.join(L.ROOT, 'cf', 'tools', f2), 'utf8'))); }
  await countedBy('GET /api/tts (the game)', () => f('/api/tts?t=' + T('מִשְׁפָּט אֶחָד') + '&r=0.9'));
  await countedBy('GET /api/tts, English voice', () => f('/api/tts?t=' + T('hello there') + '&v=en-US-Chirp3-HD-Kore&r=0.85'));
  await countedBy('/api/tts/try (variants, respelling checks)', () => f('/api/tts/try?t=' + T('נִסָּיוֹן') + '&r=0.9'));
  await countedBy('/api/tts/fix (word-fix)', () => f('/api/tts/fix', { method: 'POST', body: JSON.stringify({ t: 'מִשְׁפָּט תִּקּוּן', words: { 'שלום': 'שָׁלוֹם' } }) }));
  await countedBy('/api/tts/pregen (2 new sentences)', () => f('/api/tts/pregen', { method: 'POST', body: JSON.stringify({ texts: ['פְּרֶגֶן אֶחָד', 'פְּרֶגֶן שְׁנַיִם'] }) }), 2);
  { const Date0 = Date.now; let now = Date0() + 3600e3; Date.now = () => now;   // the site's queue runs when the page is opened (30 s apart)
    await f('/api/tts/queue', { method: 'POST', body: JSON.stringify(['תּוֹר אֶחָד']) });
    await countedBy('the queue (made while the game is used)', async () => { now += 31000; await f('/api/save/x'); }); Date.now = Date0; }
  await countedBy('/api/tts/verify with fresh audio (goes through try)', async () => { env.GEMINI_KEY = 'g'; const c = calls.length;
    const gf = globalThis.fetch; globalThis.fetch = async (u, o) => /generativelanguage/.test(String(u)) ? new Response(JSON.stringify({ candidates: [{ content: { parts: [{ text: '{"heard":"x","ok":true}' }] } }] })) : gf(u, o);
    await f('/api/tts/verify', { method: 'POST', body: JSON.stringify({ t: 'וֵרִיפַיי טָרִי', fresh: true }) }); globalThis.fetch = gf; delete env.GEMINI_KEY; });

  // #5764 new clips are MP3 64 kbps; voice, speed, monthly cap and the counted characters are as before
  { const S = 'אֵיכוּת טוֹבָה', u0 = used(), c0 = calls.length; const r = await f('/api/tts?t=' + T(S)); const b = calls[c0];
    ok('#5764 a new clip is asked as MP3 64 kbps', r.status === 200 && b.audioConfig.audioEncoding === 'MP3_64_KBPS', r.status + ' ' + JSON.stringify(b.audioConfig));
    ok('#5764 same voice and speed, and the count is still the characters sent', b.voice.name === 'he-IL-Chirp3-HD-Kore' && b.voice.languageCode === 'he-IL' && b.audioConfig.speakingRate === 0.9 && used() - u0 === b.input.text.length); }

  // 2. the count is the text actually sent (digits become words, emoji go, the dictionary respells), not the raw text
  { const raw = '🍎 3 תפוחים 👍'; const u0 = used(), c0 = calls.length; await f('/api/tts?t=' + T(raw) + '&r=0.9');
    const sent = calls[c0].input.text; ok('sent text differs from the raw text (digits in words, no emoji)', sent !== raw && !/[0-9]|🍎/.test(sent), sent);
    ok('the count is the length of the text Google got', used() - u0 === sent.length && sent.length !== raw.length, (used() - u0) + ' vs sent ' + sent.length + ' raw ' + raw.length); }

  // 3. the cap: exactly at the cap is allowed, one character more is refused with no Google call
  { const S = 'אַחַת שְׁתַּיִם', n = S.length; setUsed(CAP - n); const c0 = calls.length;
    const a = await f('/api/tts?t=' + T(S) + '&r=0.9'); ok('a sentence that ends exactly on the cap is made', a.status === 200 && used() === CAP, a.status + ' ' + used());
    const S2 = 'עוֹד מִשְׁפָּט'; const b = await f('/api/tts?t=' + T(S2) + '&r=0.9'); const bj = await b.json();
    ok('one more is refused (429, monthly cap), no Google call, counter unchanged', b.status === 429 && bj.why === 'monthly cap' && calls.length === c0 + 1 && used() === CAP, b.status + ' ' + JSON.stringify(bj));
    ok('a cached sentence is still served at the cap (no Google, no count)', (await f('/api/tts?t=' + T(S) + '&r=0.9')).status === 200 && calls.length === c0 + 1);
    const c1 = calls.length;
    ok('try, fix, pregen also refused at the cap with no Google call', (await f('/api/tts/try?t=' + T('לֹא יוֹצֵא') + '&r=0.9')).status === 429 &&
      (await f('/api/tts/fix', { method: 'POST', body: JSON.stringify({ t: 'לֹא יוֹצֵא תִּקּוּן', words: {} }) })).status === 429 &&
      (await (await f('/api/tts/pregen', { method: 'POST', body: JSON.stringify({ texts: ['לֹא יוֹצֵא פְּרֶגֶן'] }) })).json()).res.join() === 'cap' && calls.length === c1 && used() === CAP); }

  // A parent's fix shares both limits and keeps the existing clip live while stopped.
  { const text = 'שלום חתול', body = JSON.stringify({ t: text, words: { שלום: 'שאלום' }, repair: 'b'.repeat(64) });
    const fix = () => f('/api/tts/fix', { method: 'POST', body });
    setUsed(0);
    const old = await (await f('/api/tts?t=' + T(text))).text();
    const before = calls.length;
    const dictionaryBefore = await (await f('/api/tts/fix')).text();
    setUsed(CAP);
    const monthly = await fix();
    ok('choice recording stops at the monthly cap without a Google call or dictionary change',
      monthly.status === 429 && (await monthly.json()).why === 'monthly cap' &&
      calls.length === before && used() === CAP && await (await f('/api/tts/fix')).text() === dictionaryBefore);
    setUsed(0);
    env.TTS_DAY_BUDGET = '1';
    const daily = await fix();
    delete env.TTS_DAY_BUDGET;
    ok('choice recording stops at the daily limit and keeps the old audio playable',
      daily.status === 429 && (await daily.json()).why === 'daily budget' &&
      calls.length === before && await (await f('/api/tts?t=' + T(text))).text() === old);
    const later = await fix();
    ok('a later choice recording uses the same cap and stages one new clip',
      later.status === 200 && !!(await later.json()).candidate &&
      calls.length === before + 1 && used() === calls.at(-1).input.text.length);
  }

  // 4. atomic: many calls at once near the cap; exactly the ones that fit go through (a read-then-write counter lets them all pass)
  { const S = i => 'מִשְׁפָּט ' + 'אבגדהוזחטיכלמנסעפצקרשת'[i] + ' מַקְבִּיל'; const per = S(0).length; setUsed(CAP - per * 7); const c0 = calls.length; gDelay = 5;
    const r = await Promise.all(Array.from({ length: 22 }, (_, i) => f('/api/tts?t=' + T(S(i)) + '&r=0.9').then(x => x.status)));
    gDelay = 0; const okn = r.filter(s => s === 200).length;
    ok('22 concurrent new sentences with room for 7: exactly 7 reach Google, the rest get 429', okn === 7 && r.filter(s => s === 429).length === 15 && calls.length - c0 === 7, JSON.stringify(r) + ' calls ' + (calls.length - c0));
    ok('and the counter never passes the cap', used() <= CAP && used() === CAP, String(used())); }

  // 5. fail closed: the counter cannot be read or written = no call to Google
  { setUsed(0); const c0 = calls.length;
    D1.down = (sql, a) => { if (/meta/.test(sql) && a.some(x => String(x).startsWith('ttsuse:'))) throw new Error('D1 down'); };
    const r = await f('/api/tts?t=' + T('מִשְׁפָּט כְּשֶׁהַמֵּונֶה נָפַל') + '&r=0.9'); D1.down = null;
    ok('counter write fails: refused (503), Google never called', r.status === 503 && calls.length === c0, r.status + ' calls ' + (calls.length - c0));
    D1.down = () => { throw new Error('D1 down'); }; const r2 = await f('/api/tts/try?t=' + T('עוֹד אֶחָד') + '&r=0.9'); D1.down = null;
    ok('whole database down: try is refused, Google never called', r2.status === 503 && calls.length === c0, String(r2.status));
    D1.db.prepare('UPDATE meta SET v=? WHERE k=?').run('garbage', MK()); const r3 = await f('/api/tts?t=' + T('מִשְׁפָּט עִם מוֹנֶה שָׁבוּר') + '&r=0.9');
    ok('a counter that is not a number blocks (it is not read as 0)', r3.status === 429 && calls.length === c0, String(r3.status)); setUsed(0);
    const noDb = { DIAG_KEY: 'sekret', GOOGLE_TTS_KEY: 'k', SAVES: KV }; const r4 = await f('/api/tts?t=' + T('אֵין מַאֲגָר נְתוּנִים') + '&r=0.9', undefined, noDb);
    ok('no database (no atomic counter): refused, Google never called', r4.status === 503 && calls.length === c0, String(r4.status)); }

  const sentLen = () => calls[calls.length - 1].input.text.length;
  // 6. a failed Google call does not eat the month (nothing was made)
  { setUsed(100); googleDown = true; const r = await f('/api/tts?t=' + T('גּוּגֵל נוֹפֵל') + '&r=0.9'); googleDown = false;
    ok('Google 5xx: the reserved characters stay counted (Google may have billed)', r.status === 502 && used() === 100 + sentLen(), r.status + ' ' + used());
    setUsed(100); googleDown = 'throw'; const r2 = await f('/api/tts?t=' + T('גּוּגֵל נוֹפֵל שׁוּב') + '&r=0.9'); googleDown = false;
    ok('fetch throws or is aborted: 502 and the characters stay counted', r2.status === 502 && used() === 100 + sentLen(), r2.status + ' ' + used());
    setUsed(100); googleDown = 400; const r3 = await f('/api/tts?t=' + T('גּוּגֵל אוֹמֵר לֹא') + '&r=0.9'); googleDown = false;
    ok('Google 4xx: the reserved characters are given back (not billed)', r3.status === 502 && used() === 100, r3.status + ' ' + used()); }

  // 7. the month is Google's billing month (Pacific time), not UTC
  { const RD = Date; const at = iso => { const t = new RD(iso).getTime(); globalThis.Date = class extends RD { constructor(...a) { super(...(a.length ? a : [t])); } static now() { return t; } }; };
    at('2031-01-01T03:00:00Z');   // 1 Jan 03:00 UTC = 31 Dec 19:00 in Los Angeles: still the December billing month
    const c0 = calls.length; await f('/api/tts?t=' + T('סוֹף הַחֹדֶשׁ') + '&r=0.9'); globalThis.Date = RD;
    ok('1 Jan 03:00 UTC is still December (Pacific time)', calls.length === c0 + 1 && !!D1.db.prepare('SELECT v FROM meta WHERE k=?').get('ttsuse:2030-12') && !D1.db.prepare('SELECT v FROM meta WHERE k=?').get('ttsuse:2031-01'));
    at('2031-01-01T09:00:00Z'); await f('/api/tts?t=' + T('תְּחִילַת הַחֹדֶשׁ') + '&r=0.9'); globalThis.Date = RD;
    ok('1 Jan 09:00 UTC is January (a new, empty month)', !!D1.db.prepare('SELECT v FROM meta WHERE k=?').get('ttsuse:2031-01')); }

  // 8. a safety margin: the hard stop is below the free-tier maximum; TTS_CAP itself is 950000 (#3915, owner 13 Dec: never higher without a new owner answer)
  { const FREE = +(/const TTS_FREE=(\d+)/.exec(SRC) || [])[1], MARGIN = +(/TTS_MARGIN=(\d+)/.exec(SRC) || [])[1];
    ok('free tier 1,000,000 characters and a margin of at least 1%', FREE === 1000000 && MARGIN >= 10000, FREE + ' ' + MARGIN);
    ok('TTS_CAP is below the free tier minus the margin', CAP > 0 && CAP <= FREE - MARGIN, String(CAP));
    ok('TTS_CAP is 950000 (owner answer 13 Dec, #3915); never higher without a new owner answer', CAP === 950000, String(CAP));
    setUsed(0); const pj = await (await f('/api/tts/pregen', { method: 'POST', body: JSON.stringify({ texts: [] }) })).json(); ok('pregen reports the cap and the month count', pj.cap === CAP && pj.used === 0, JSON.stringify(pj)); }

  // 9. #4077 pregen stops the batch on the first Google 5xx (or a thrown fetch = 502); a 4xx does not stop it
  { const P = async texts => (await (await f('/api/tts/pregen', { method: 'POST', body: JSON.stringify({ texts }) })).json());
    const A = ['פְּרֶגֶן נוֹפֵל אֶחָד', 'פְּרֶגֶן נוֹפֵל שְׁנַיִם', 'פְּרֶגֶן נוֹפֵל שָׁלוֹשׁ'];
    setUsed(0); googleDown = true; let c0 = calls.length; let j = await P(A); googleDown = false;
    ok('#4077 3 new texts, Google 500: exactly 1 Google call, the month counter grows by that one text only', calls.length - c0 === 1 && used() === calls[c0].input.text.length && j.ok === true && j.res[0] === 'google 500' && !j.res.some(x => x === 'new' || x === 'hit'), JSON.stringify(j.res) + ' calls ' + (calls.length - c0) + ' used ' + used());
    const B = ['פְּרֶגֶן זוֹרֵק אֶחָד', 'פְּרֶגֶן זוֹרֵק שְׁנַיִם', 'פְּרֶגֶן זוֹרֵק שָׁלוֹשׁ'];
    setUsed(0); googleDown = 'throw'; c0 = calls.length; j = await P(B); googleDown = false;
    ok('#4077 a thrown fetch (502) stops the batch the same way', calls.length - c0 === 1 && used() === calls[c0].input.text.length && j.res[0] === 'google 502' && !j.res.some(x => x === 'new' || x === 'hit'), JSON.stringify(j.res) + ' calls ' + (calls.length - c0));
    const C = ['פְּרֶגֶן חֵלֶק אֶחָד', 'פְּרֶגֶן חֵלֶק שְׁנַיִם', 'פְּרֶגֶן חֵלֶק שָׁלוֹשׁ']; setUsed(0); c0 = calls.length;
    const gf = globalThis.fetch; let gn = 0; globalThis.fetch = async (u, o) => (++gn === 2 ? new Response('{}', { status: 500 }) : gf(u, o));
    j = await P(C); globalThis.fetch = gf; const j2 = await P([C[0]]);
    ok('#4077 made before the failure is kept and answered ok; the failed text reads google 500; none after it reads new or hit', j.ok === true && j.res[0] === 'staged' && j.res[1] === 'google 500' && !j.res.slice(2).some(x => x === 'staged' || x === 'hit') && gn === 2, JSON.stringify(j.res));
    ok('#4077 a repeat call reads pending for the first text (staged)', j2.res[0] === 'pending', JSON.stringify(j2.res));
    const Dd = ['פְּרֶגֶן אַרְבַּע אֶחָד', 'פְּרֶגֶן אַרְבַּע שְׁנַיִם']; setUsed(0); googleDown = 400; c0 = calls.length; j = await P(Dd); googleDown = false;
    ok('#4077 Google 4xx does not stop the batch: 2 calls, month counter unchanged', calls.length - c0 === 2 && used() === 0 && j.res.join() === 'google 400,google 400', JSON.stringify(j.res) + ' used ' + used()); }

  // 10. #6123 a sentence that always fails does not hold the background queue: the next one is still made, and the bad one reaches Google at most 3 times, then it is dropped
  { const Date0 = Date.now; let now = Date0() + 48 * 3600e3; Date.now = () => now; const gf = globalThis.fetch;
    const left = async () => (await (await f('/api/tts/queue')).json()).left, visit = async () => { now += 31000; await f('/api/save/x'); await Promise.all(pend.splice(0)); };
    const run = async (name, bad, answer, stop) => { const good = bad + ' טוֹב'; let nb = 0, ng = 0; setUsed(0); D1.down = stop || null;
      globalThis.fetch = async (u, o) => { const t = JSON.parse(o.body).input.text; if (t === bad) { nb++; return answer(u, o); } if (t === good) ng++; return gf(u, o); };
      await f('/api/tts/queue', { method: 'POST', body: JSON.stringify([bad, good]) });
      for (let i = 0; i < 8; i++) await visit(); D1.down = null; globalThis.fetch = gf; return { name, nb, ng, left: await left() }; };
    const js = o => () => new Response(JSON.stringify(o)), good = (u, o) => gf(u, o);
    for (const [name, bad, answer, stop] of [['empty audio', 'תּוֹר רֵיק', js({ audioContent: '' })], ['an answer without audio', 'תּוֹר בְּלִי קוֹל', js({})], ['an answer that is not json', 'תּוֹר שָׁבוּר', () => new Response('oops')],
      ['a clip the store refuses', 'תּוֹר לֹא נִשְׁמָר', good, (sql, a) => { if (/INSERT INTO tts_audio/.test(sql) && Buffer.from(a[1]).toString().endsWith('לֹא נִשְׁמָר')) throw new Error('too big'); }]]) {
      const r = await run(name, bad, answer, stop); ok('#6123 queue, ' + name + ': the second sentence is made, the first tried 3 times and dropped', r.ng === 1 && r.nb === 3 && r.left === 0, JSON.stringify(r)); }
    for (const [name, first, fail] of [
      ['Google 500', 'תּוֹר חָמֵשׁ מֵאוֹת', () => new Response('{}', { status: 500 })],
      ['a thrown fetch', 'תּוֹר זוֹרֵק', () => { throw new Error('network'); }],
    ]) {
      const queued = [first, first + ' טוֹב'];
      const attempted = [];
      setUsed(0);
      globalThis.fetch = async (u, o) => { attempted.push(JSON.parse(o.body).input.text); return fail(); };
      await f('/api/tts/queue', { method: 'POST', body: JSON.stringify(queued) });
      for (let i = 0; i < 7; i++) await visit();
      ok('#6551 queue, ' + name + ': both sentences wait through the outage, tried in turn', (await left()) === 2 && attempted.length === 7 && attempted.every((t, i) => t === queued[i % 2]), JSON.stringify(attempted));
      globalThis.fetch = gf;
      const before = calls.length;
      await visit();
      ok('#6551 queue, ' + name + ': both are recorded after recovery', (await left()) === 0 && calls.slice(before).map(c => c.input.text).sort().join('|') === queued.slice().sort().join('|'));
      const only = first + ' לְבַד', others = [first + ' ב', first + ' ג', first + ' ד'];
      let made = 0;
      globalThis.fetch = async (u, o) => { const t = JSON.parse(o.body).input.text; if (t === only) return fail(); if (others.includes(t)) made++; return gf(u, o); };
      await f('/api/tts/queue', { method: 'POST', body: JSON.stringify([only, ...others]) });
      for (let i = 0; i < 5; i++) await visit();
      ok('#6551 queue, ' + name + ' for one sentence only: the others are made, it waits', made === 3 && (await left()) === 1, 'made ' + made);
      globalThis.fetch = gf;
      await visit();
    }
    { let r = await run('403', 'תּוֹר סָגוּר', () => new Response('{}', { status: 403 })); ok('#6123 queue, Google 403 (key or quota, not the sentence): nothing is dropped and the month is not used', r.left === 2 && r.ng === 0 && used() === 0, JSON.stringify(r) + ' used ' + used());
      await visit(); ok('#6123 queue: both are made once Google answers again', (await left()) === 0); }
    { let n = 0; globalThis.fetch = async () => { n++; return new Response('{}', { status: 500 }); }; await f('/api/tts/queue', { method: 'POST', body: JSON.stringify(['תּוֹר זְמַן']) }); await visit();
      const w2 = (await import(require('url').pathToFileURL((process.env.VOICE_TEST_WORKER || path.join(L.ROOT, 'cf', 'dist', '_worker.js'))).href + '?iso6123')).default; now += 5000; await w2.fetch(new Request('https://oren.test/api/save/x'), env, ctx); await Promise.all(pend.splice(0));
      ok('#6123 queue: the time of a failed try is stored, another worker instance waits the 30 seconds too', n === 1, 'calls ' + n); globalThis.fetch = gf; await visit(); }
    { globalThis.fetch = async (u, o) => /שֵׁנִי רֵיק/.test(o.body) ? js({ audioContent: '' })() : gf(u, o); const j = await (await f('/api/tts/pregen', { method: 'POST', body: JSON.stringify({ texts: ['פְּרֶגֶן שֵׁנִי רֵיק', 'פְּרֶגֶן אַחֲרָיו'] }) })).json(); globalThis.fetch = gf;
      ok('#6123 pregen: empty audio is reported and the next text is still made', j.res.join() === 'google 204,staged', JSON.stringify(j.res)); }
    Date.now = Date0; }

  globalThis.fetch = realFetch; L.finish('tts-cap', res);
})().catch(e => { ok('crash', false, e.stack); L.finish('tts-cap', res); });
