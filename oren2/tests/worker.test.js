// clock-ok: (#2661) dates here are relative to the same real clock the page uses (yesterday, tomorrow, now), so no calendar day is assumed
// The website as Cloudflare serves it (#6242: the static files of cf/dist/site, the rest from the worker bundle): page, icons, manifest and the family save API, with a fake KV.
const L = require('./lib');
const path = require('path');
(async () => {
  const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
  const m = L.site(await import(require('url').pathToFileURL(path.join(L.ROOT, 'cf', 'dist', '_worker.js')).href));
  const kv = new Map(); const env = { DIAG_KEY: 'sekret', SAVES: { get: async k => kv.get(k) || null, put: async (k, v) => { kv.set(k, v); }, delete: async k => { kv.delete(k); }, list: async o => ({ keys: [...kv.keys()].filter(k => k.startsWith(o.prefix)).map(name => ({ name })) }) } };
  // #5772 the voice routes need the parent key: these checks are about what they do, so they send it (who is refused: oren2/ci/test_site_routes.py); a header given by the check wins
  const withKey = (u, o) => /^\/api\/tts(\/(?!ver)|\?)/.test(u) ? { ...o, headers: { 'x-admin-key': 'sekret', ...((o || {}).headers || {}) } } : o;
  const f = (u, o) => m.default.fetch(new Request('https://oren.test' + u, withKey(u, o)), env);
  const id = 'a0'.repeat(16), O = { origin: 'https://oren.test' };   // #1614 the family save; its writes come from the site's own page
  const home = await f('/'); const html = await home.text();
  ok('home page served as html', home.status === 200 && /text\/html/.test(home.headers.get('content-type')) && html.includes('window.OREN'));
  const ic = await f('/icon-192.png'); ok('icon served as png', ic.status === 200 && ic.headers.get('content-type') === 'image/png' && (await ic.arrayBuffer()).byteLength > 500);
  const mf = await f('/manifest.webmanifest'); ok('manifest served', mf.status === 200 && JSON.parse(await mf.text()).start_url === '/');
  ok('unknown path is 404', (await f('/nope')).status === 404);
  ok('bad family id rejected', (await f('/api/save/xyz')).status === 400);
  ok('missing save is 404', (await f('/api/save/' + id)).status === 404);
  const put = await f('/api/save/' + id, { method: 'PUT', headers: O, body: JSON.stringify({ v: 4, gems: 7 }) });
  ok('save stored', put.status === 200 && JSON.parse(kv.get(id)).gems === 7);
  // #1681 an old page (no per-field stamps ft) can never replace a copy that has them: refused (409), the copy is untouched, a page with ft still works (on a test save; the family save in famdev)
  { const sid = 'c3'.repeat(16);
    ok('#1681 first upload without ft is stored (no copy yet)', (await f('/api/save/' + sid, { method: 'PUT', body: JSON.stringify({ v: 4, smoke: 'x', gems: 1 }) })).status === 200);
    ok('#1681 a copy with ft is stored', (await f('/api/save/' + sid, { method: 'PUT', body: JSON.stringify({ v: 4, smoke: 'x', gems: 2, ft: { gems: 5 } }) })).status === 200);
    const r = await f('/api/save/' + sid, { method: 'PUT', body: JSON.stringify({ v: 4, smoke: 'x', gems: 9 }) }); const j = await r.json();
    ok('#1681 an upload without ft over a copy with ft is refused (409) and loses nothing', r.status === 409 && j.error === 'old build' && JSON.parse(kv.get(sid)).gems === 2 && JSON.parse(kv.get(sid)).ft.gems === 5, r.status + JSON.stringify(j));
    ok('#1681 an upload with ft over a copy with ft is stored', (await f('/api/save/' + sid, { method: 'PUT', body: JSON.stringify({ v: 4, smoke: 'x', gems: 3, ft: { gems: 6 } }) })).status === 200 && JSON.parse(kv.get(sid)).gems === 3);
    const sid2 = 'd4'.repeat(16); await f('/api/save/' + sid2, { method: 'PUT', body: JSON.stringify({ v: 4, smoke: 'x', gems: 1 }) });
    ok('#1681 without ft on both sides (a copy from before #1613) still stores', (await f('/api/save/' + sid2, { method: 'PUT', body: JSON.stringify({ v: 4, smoke: 'x', gems: 4 }) })).status === 200 && JSON.parse(kv.get(sid2)).gems === 4); }
  const get = await f('/api/save/' + id); ok('save read back', get.status === 200 && (await get.json()).gems === 7 && get.headers.get('cache-control') === 'no-store');
  ok('non-game json rejected', (await f('/api/save/' + id, { method: 'PUT', headers: O, body: '{"hello":1}' })).status === 400);
  ok('#1614 family save written from another page address is refused', (await f('/api/save/' + id, { method: 'PUT', headers: { origin: 'https://elsewhere.test' }, body: JSON.stringify({ v: 4, gems: 1 }) })).status === 403 && JSON.parse(kv.get(id)).gems === 7);
  ok('#1614 another id takes only a test save (smoke)', (await f('/api/save/' + 'ab'.repeat(16), { method: 'PUT', body: JSON.stringify({ v: 4, gems: 1 }) })).status === 403 && !kv.has('ab'.repeat(16)));
  ok('oversized save rejected', (await f('/api/save/' + id, { method: 'PUT', headers: O, body: JSON.stringify({ v: 4, x: 'a'.repeat(310000) }) })).status === 413);
  ok('other methods rejected', (await f('/api/save/' + id, { method: 'POST' })).status === 405);
  // live smoke check (#150): DELETE removes only a save marked smoke; a real family save can never be deleted
  ok('DELETE refuses a real family save', (await f('/api/save/' + id, { method: 'DELETE' })).status === 403 && JSON.parse(kv.get(id)).gems === 7);
  { const sid = '5e'.repeat(16); await f('/api/save/' + sid, { method: 'PUT', body: JSON.stringify({ v: 4, smoke: '1' }) });
    ok('DELETE removes a smoke save', (await f('/api/save/' + sid, { method: 'DELETE' })).status === 200 && !kv.has(sid) && (await f('/api/save/' + sid)).status === 404); }
  // #129: a failing store write says why (not a crash), and sync diagnostics are kept for the orchestrator
  { const p0 = env.SAVES.put; env.SAVES.put = async () => { throw new Error('KV put() limit exceeded for the day'); };
    const r = await f('/api/save/' + id, { method: 'PUT', headers: O, body: JSON.stringify({ v: 4, gems: 8 }) }); const j = await r.json();
    ok('store write failure answers 503 with the reason', r.status === 503 && j.error === 'store' && /limit/.test(j.why), JSON.stringify(j));
    env.SAVES.put = p0; }
  { const D = { fam: id, log: [{ t: 1, ep: 'PUT /api/save', st: 503, rt: 4, e: 'store' }], snap: '<body><main>x</main></body>' };
    ok('diag: bad family id / bad body rejected', (await f('/api/diag', { method: 'POST', body: JSON.stringify({ ...D, fam: 'x' }) })).status === 400 && (await f('/api/diag', { method: 'POST', body: 'x' })).status === 400);
    ok('diag: oversized report rejected', (await f('/api/diag', { method: 'POST', body: JSON.stringify({ ...D, snap: 'a'.repeat(210000) }) })).status === 413);
    const r = await f('/api/diag', { method: 'POST', body: JSON.stringify(D) }); const j = await r.json();
    ok('diag stored', r.status === 200 && j.ok && !!j.id, JSON.stringify(j));
    const H = { headers: { 'x-admin-key': 'sekret' } };
    ok('diag GET without the key is refused (401)', (await f('/api/diag')).status === 401 && (await f('/api/diag?id=1')).status === 401 && (await f('/api/diag', { headers: { 'x-admin-key': 'wrong' } })).status === 401);
    const noKey = await m.default.fetch(new Request('https://oren.test/api/diag', H), { ...env, DIAG_KEY: undefined });
    ok('diag GET is refused when no key is configured', noKey.status === 401);
    ok('diag GET refuses ?key= (header only)', (await f('/api/diag?key=sekret')).status === 401 && (await f('/api/diag', { headers: { 'x-admin-key': 'sekret' } })).status === 200);
    ok('diag POST over 20 KB rejected', (await f('/api/diag', { method: 'POST', body: JSON.stringify({ ...D, snap: 'a'.repeat(21000) }) })).status === 413);
    const l = await (await f('/api/diag', H)).json();
    ok('diag list for the orchestrator (log, no snapshot)', l.length === 1 && l[0].fam.length === 6 && !JSON.stringify(l).includes(id) && l[0].log[0].st === 503 && l[0].snap === undefined && l[0].snapLen === D.snap.length, JSON.stringify(l));
    const one = await (await f('/api/diag?id=' + encodeURIComponent(l[0].id), H)).json();
    ok('diag one record with its snapshot', one.snap === D.snap && one.log.length === 1, JSON.stringify(one).slice(0, 200));
    for (let i = 0; i < 205; i++) kv.set('diag:' + (1000000000000 + i), '{}');
    await f('/api/diag', { method: 'POST', body: JSON.stringify(D) });
    ok('diag KV fallback keeps only the newest 200', [...kv.keys()].filter(k => k.startsWith('diag:')).length === 200);
    [...kv.keys()].filter(k => k.startsWith('diag:')).forEach(k => kv.delete(k)); }
  // #6806 Gemini is paused: the four Gemini routes refuse and nothing is sent to Google, also with GEMINI_KEY set and the parent key
  { const real = globalThis.fetch, sent = [], genv = { ...env, GOOGLE_TTS_KEY: 'k', GEMINI_KEY: 'm' };
    globalThis.fetch = async u => { sent.push(String(u)); return new Response('{}'); };
    for (const [method, route, body] of [['POST', 'verify', { t: 'שלום' }], ['POST', 'verify', { blindClip: { k: 'x', n: 0 } }],
      ['POST', 'nikud', { texts: ['שלום'] }], ['POST', 'respell', { w: 'שלום' }], ['GET', 'gm']]) {
      const r = await m.default.fetch(new Request('https://oren.test/api/tts/' + route, { method, headers: { 'x-admin-key': 'sekret' }, ...(body ? { body: JSON.stringify(body) } : {}) }), genv), j = await r.json();
      ok('#6806 gemini paused: ' + method + ' ' + route + (body && body.blindClip ? ' blindClip' : ''), r.status === 503 && j.why === 'gemini paused', r.status + ' ' + JSON.stringify(j)); }
    ok('#6806 gemini paused: no request left the worker', sent.length === 0, sent.join());
    globalThis.fetch = real; }
  // Google voice: cache, game voice default, pregen (fake Google)
  env.GOOGLE_TTS_KEY = 'k'; env.TTS_COUNTER = 'kv'; /* #3870: this suite has no D1; the hard block (tts-cap suite) refuses without an atomic counter unless a test opts in */ const calls = []; const realFetch = globalThis.fetch;
  globalThis.fetch = async (u, o) => { const b = JSON.parse(o.body); calls.push(b); return new Response(JSON.stringify({ audioContent: Buffer.from('MP3' + b.input.text).toString('base64') })); };
  const writes = () => [...kv.keys()].length;
  const a1 = await f('/api/tts?t=' + encodeURIComponent('שָׁלוֹם') + '&r=0.9');
  ok('tts default is Kore 0.9', a1.status === 200 && calls[0].voice.name === 'he-IL-Chirp3-HD-Kore' && calls[0].audioConfig.speakingRate === 0.9 && a1.headers.get('content-type') === 'audio/mpeg');
  const a2 = await f('/api/tts?t=' + encodeURIComponent('שָׁלוֹם') + '&v=he-IL-Chirp3-HD-Kore&r=0.9');
  ok('tts second call is a cache hit', a2.status === 200 && calls.length === 1 && Buffer.from(await a2.arrayBuffer()).toString().startsWith('MP3'));
  ok('tts other listed voices still accepted', (await f('/api/tts?t=x&v=he-IL-Wavenet-D')).status === 200 && calls.length === 2);
  ok('tts bad voice rejected', (await f('/api/tts?t=x&v=evil')).status === 400);
  const n0 = writes();
  const pg = await f('/api/tts/pregen', { method: 'POST', body: JSON.stringify({ texts: ['שָׁלוֹם', 'אַחַת', 'שְׁתַּיִם ', ''] }) }); const pj = await pg.json();
  ok('pregen skips cached and creates new', pg.status === 200 && pj.res.join() === 'hit,staged,staged,empty' && calls.length === 4, JSON.stringify(pj));
  ok('pregen: two KV writes per staged sentence, month and day counters once', writes() - n0 === 4 && +kv.get('ttsuse:' + new Intl.DateTimeFormat('en-CA', { timeZone: 'America/Los_Angeles', year: 'numeric', month: '2-digit' }).format(new Date()).slice(0, 7)) === 'שָׁלוֹם'.length + 1 + 'אַחַת'.length + 'שְׁתַּיִם'.length);
  const a3 = await f('/api/tts?t=' + encodeURIComponent('שְׁתַּיִם') + '&v=he-IL-Chirp3-HD-Kore&r=0.9');
  ok('pregen sentence is staged with the client key, and its waiting recording plays (#6806)', a3.status === 200 && a3.headers.get('cache-control') === 'no-store' && calls.length === 4);
  ok('pregen rejects >15 texts / GET / bad json', (await f('/api/tts/pregen', { method: 'POST', body: JSON.stringify({ texts: Array(16).fill('a') }) })).status === 400 && (await f('/api/tts/pregen')).status === 405 && (await f('/api/tts/pregen', { method: 'POST', body: 'x' })).status === 400);
  // English voices (Chirp3-HD en-US) and the "download all voices" cache-only fetch
  const ae = await f('/api/tts?t=cat&v=en-US-Chirp3-HD-Kore&r=0.85');
  ok('en-US Chirp3-HD voice accepted, sent as en-US', ae.status === 200 && calls.at(-1).voice.languageCode === 'en-US' && calls.at(-1).audioConfig.speakingRate === 0.85);
  ok('other English voices rejected', (await f('/api/tts?t=cat&v=en-GB-Chirp3-HD-Kore')).status === 400 && (await f('/api/tts?t=cat&v=en-US-Wavenet-A')).status === 400);
  ok('#5772 the old voice-choice pages are gone', (await f('/api/tts/en')).status === 404 && (await f('/api/tts/top3')).status === 404);
  const nc = calls.length; const co = await f('/api/tts?t=' + encodeURIComponent('לֹא קַיָּם') + '&r=0.9', { headers: { 'x-cache-only': '1' } });
  ok('cache-only request never creates a sentence', co.status === 404 && calls.length === nc);
  // full sentence list for the offline download: URLs exactly as the game builds them
  ok('list stored', (await (await f('/api/tts/list', { method: 'POST', body: JSON.stringify(['שָׁלוֹם', 'שָׁלוֹם', ' אַחַת ']) })).json()).n === 2);
  const lu = (await (await f('/api/tts/list')).json()).urls;
  ok('list gives the game URLs with the audio version', lu.length === 2 && lu[0] === '/api/tts?t=' + encodeURIComponent('שָׁלוֹם') + '&v=he-IL-Chirp3-HD-Kore&r=0.9&k=1');
  // #3056: one stored sentence with a lone surrogate must not make the whole list answer 503 (URI malformed)
  await f('/api/tts/list', { method: 'POST', body: JSON.stringify(['שָׁלוֹם', 'bad\ud800x']) });
  const lb = await f('/api/tts/list'); const lbj = await lb.json();
  ok('list with a lone-surrogate sentence answers 200, skips it and counts it', lb.status === 200 && lbj.urls.length === 1 && lbj.skipped === 1 && lbj.urls[0] === lu[0], lb.status + ' ' + JSON.stringify(lbj).slice(0, 120));
  // English game voice (Despina 0.85): pregen and the download list take {t,v,r} items; the cache key matches the client URL
  const EN = { t: 'A. apple', v: 'en-US-Chirp3-HD-Despina', r: 0.85 };
  const pe = await (await f('/api/tts/pregen', { method: 'POST', body: JSON.stringify({ texts: [EN, { t: 'x', v: 'evil' }] }) })).json();
  ok('pregen makes an English item in its voice', pe.res.join() === 'staged,bad voice' && calls.at(-1).voice.name === EN.v && calls.at(-1).voice.languageCode === 'en-US' && calls.at(-1).audioConfig.speakingRate === 0.85, JSON.stringify(pe));
  const enUrl = '/api/tts?t=' + encodeURIComponent('A. apple') + '&v=en-US-Chirp3-HD-Despina&r=0.85'; const enK = enUrl + '&k=1';
  const ce = calls.length, en = await f(enUrl); ok('English pregen sentence stays staged with the client URL', en.status === 200 && en.headers.get('cache-control') === 'no-store' && calls.length === ce);
  await f('/api/tts/list', { method: 'POST', body: JSON.stringify(['שָׁלוֹם', EN, EN]) });
  ok('list keeps English items with their voice', JSON.stringify((await (await f('/api/tts/list')).json()).urls) === JSON.stringify([lu[0], enK]));
  // automatic pregen queue: processed in the background of ordinary requests, budget, gap, dedupe, few KV writes
  let now = Date.now(); const realNow = Date.now; Date.now = () => now;
  let puts = 0; const put0 = env.SAVES.put; env.SAVES.put = async (k, v, o) => { puts++; return put0(k, v, o); };
  const fc = async u => { const w = []; const r = await m.default.fetch(new Request('https://oren.test' + u), env, { waitUntil: p => w.push(p) }); await r.arrayBuffer(); await Promise.all(w); return w.length; };
  const qs = () => f('/api/tts/queue').then(r => r.json());
  const Q = ['שָׁלוֹם', ...Array.from({ length: 8 }, (_, i) => 'מִשְׁפָּט ' + i), 'מִשְׁפָּט 0', { t: 'dog', v: 'en-US-Chirp3-HD-Leda', r: 0.85 }, { t: 'x', v: 'evil' }, 5];
  const qp = await (await f('/api/tts/queue', { method: 'POST', body: JSON.stringify(Q) })).json();
  ok('queue upload dedupes and drops bad items', qp.added === 10 && qp.left === 10, JSON.stringify(qp));
  ok('queue upload again adds nothing and does not write', (await (await f('/api/tts/queue', { method: 'POST', body: JSON.stringify(Q) })).json()).added === 0 && puts === 1);
  ok('queue rejects bad body / other methods', (await f('/api/tts/queue', { method: 'POST', body: '{"a":1}' })).status === 400 && (await f('/api/tts/queue', { method: 'DELETE' })).status === 405);
  let c0 = calls.length; puts = 0;
  ok('#6242 a page load never reaches the worker; a save call schedules the background work', (await fc('/')) === 0 && (await fc('/api/save/x')) === 1);
  let q = await qs();
  ok('batch: at most 5 new, cached ones skipped free', calls.length - c0 === 5 && q.left === 4 && q.doneToday === 5, JSON.stringify(q));
  ok('batch: KV writes = new sentences + queue + month counter (one per sentence now, #3870: reserved before each Google call) + day counter', puts === 17, 'puts ' + puts);
  c0 = calls.length; now += 5000; await fc('/api/save/' + id);
  ok('no new batch within the gap', calls.length === c0);
  now += 31000; await fc('/api/save/' + id); q = await qs();
  ok('next batch on a save call finishes the queue (en item made in its voice)', q.left === 0 && q.doneToday === 9 && calls.some(b => b.input.text === 'dog' && b.voice.name === 'en-US-Chirp3-HD-Leda'), JSON.stringify(q));
  now += 31000; c0 = calls.length; puts = 0; await fc('/api/save/x'); ok('empty queue: no Google call, no write', calls.length === c0 && puts === 0);
  ok('unrelated paths do not schedule work', (await fc('/manifest.webmanifest')) === 0 && (await fc('/api/tts/status')) === 0);
  const st = JSON.parse(kv.get('ttsq')); st.n = 298; kv.set('ttsq', JSON.stringify(st));
  await f('/api/tts/queue', { method: 'POST', body: JSON.stringify(Array.from({ length: 6 }, (_, i) => 'עוֹד ' + i)) });
  now += 31000; c0 = calls.length; await fc('/api/save/x'); q = await qs();
  ok('daily budget (300) respected', calls.length - c0 === 2 && q.doneToday === 300 && q.left === 4, JSON.stringify(q));
  now += 31000; c0 = calls.length; await fc('/api/save/x'); ok('over budget: nothing more today', calls.length === c0);
  // daily KV write budget (#68): TTS writes stop at the budget, family saves never do
  const DK = 'ttsday:' + new Date().toISOString().slice(0, 10);
  // #36: the background (queue, pregen) leaves the last 100 of the day to the game, so a sentence the kid meets is still made
  kv.set(DK, '499'); { const st2 = JSON.parse(kv.get('ttsq')); st2.n = 0; kv.set('ttsq', JSON.stringify(st2)); }
  await f('/api/tts/queue', { method: 'POST', body: JSON.stringify(['תַּקְצִיב א', 'תַּקְצִיב ב', 'תַּקְצִיב ג']) });
  now += 31000; c0 = calls.length; await fc('/api/save/x');
  ok('queue batch stops 100 before the daily budget (1 left = 1 sentence)', calls.length - c0 === 1 && kv.get(DK) === '500', calls.length - c0 + ' ' + kv.get(DK));
  now += 31000; c0 = calls.length; await fc('/api/save/x'); ok('background share used: queue makes nothing more', calls.length === c0);
  { const pr = await (await f('/api/tts/pregen', { method: 'POST', body: JSON.stringify({ texts: ['שְׁמוּרָה לַמִּשְׁחָק'] }) })).json();
    ok('pregen also leaves the game its share', pr.res.join() === 'budget', JSON.stringify(pr)); }
  c0 = calls.length; ok('the game still gets a new sentence made', (await f('/api/tts?t=' + encodeURIComponent('מִשְׁפָּט שֶׁל הַמִּשְׁחָק') + '&r=0.9')).status === 200 && calls.length === c0 + 1);
  kv.set(DK, '600'); ok('over the whole daily budget the game gets 429', (await f('/api/tts?t=' + encodeURIComponent('עוֹד מִשְׁפָּט') + '&r=0.9')).status === 429);
  kv.set(DK, '0');
  Date.now = realNow; env.SAVES.put = put0;
  // pronunciation dictionary: POST /api/tts/fix merges words, re-makes the sentence under its ORIGINAL key; synth applies whole words only
  const S1 = 'יש עשרות, אחדות, ועשרות.'; const u1 = '/api/tts?t=' + encodeURIComponent(S1) + '&v=he-IL-Chirp3-HD-Kore&r=0.9';
  await f(u1); ok('before the fix the plain text goes to Google', calls.at(-1).input.text === S1);
  puts = 0; env.SAVES.put = async (k, v, o) => { puts++; return put0(k, v, o); };
  const fx = await (await f('/api/tts/fix', { method: 'POST', body: JSON.stringify({ t: S1, words: { 'עשרות': 'עֲשָׂרוֹת', 'אחדות': 'אֲחָדוֹת' } }) })).json();
  const want = 'יש עֲשָׂרוֹת, אֲחָדוֹת, ועשרות.';
  ok('fix: dictionary applied to whole words only (ועשרות untouched)', fx.ok && fx.sent === want && calls.at(-1).input.text === want, JSON.stringify(fx));
  ok('fix: 5 KV writes (dictionary + candidate and pointer + month counter, #3870 counted now + day counter)', puts === 5, 'puts ' + puts);
  const c1 = calls.length; const a4 = await f(u1);
  ok('fix: the preview plays the replacement while the game keeps the old clip', calls.length === c1 && a4.status === 200 && Buffer.from(await a4.arrayBuffer()).toString() !== 'MP3' + want && Buffer.from(await (await f(u1.replace('/api/tts?', '/api/tts/candidate?'))).arrayBuffer()).toString() === 'MP3' + want);
  puts = 0; await f('/api/tts/fix', { method: 'POST', body: JSON.stringify({ t: S1, words: { 'עשרות': 'עֲשָׂרוֹת' } }) });
  ok('fix: same words again does not rewrite the dictionary', puts === 4, 'puts ' + puts);
  await f('/api/tts?t=' + encodeURIComponent('כמה עשרות?') + '&r=0.9');
  ok('new sentences get the dictionary', calls.at(-1).input.text === 'כמה עֲשָׂרוֹת?');
  await f('/api/tts?t=' + encodeURIComponent('three עשרות') + '&v=en-US-Chirp3-HD-Kore&r=0.85');
  ok('English voices are left alone', calls.at(-1).input.text === 'three עשרות');
  const lo = await (await f('/api/tts/fix', { method: 'POST', body: JSON.stringify({ t: 'ספר לי על הספר', only: { 'ספר': 'סַפֵּר' } }) })).json();
  ok('fix: "only" applies to this sentence, not stored', lo.sent === 'סַפֵּר לי על הספר' && !('ספר' in (await (await f('/api/tts/fix')).json())));
  await f('/api/tts/fix', { method: 'POST', body: JSON.stringify({ t: S1, words: { 'אחדות': null } }) });
  const dict = await (await f('/api/tts/fix')).json();
  ok('fix: null removes a word; GET gives the dictionary', JSON.stringify(dict) === JSON.stringify({ 'עשרות': 'עֲשָׂרוֹת' }) && calls.at(-1).input.text === 'יש עֲשָׂרוֹת, אחדות, ועשרות.');
  const bad = async body => (await f('/api/tts/fix', { method: 'POST', body: JSON.stringify(body) })).status;
  ok('fix rejects bad input', await bad({ t: '', words: {} }) === 400 && await bad({ t: 'x', words: { 'a b': 'x' } }) === 400 && await bad({ t: 'x', words: { 'שלום': '<b>' } }) === 400 && await bad({ t: 'x', v: 'evil' }) === 400 && (await f('/api/tts/fix', { method: 'DELETE' })).status === 405);
  // emoji and pictographs are never read aloud (he and en); the cache key stays the client's text
  const E1 = '🗝️ חבר נתקע במערה. כל משימה פותחת מנעול אחד! ⭐ 1️⃣ ✓'; await f('/api/tts?t=' + encodeURIComponent(E1) + '&r=0.9');
  ok('emoji stripped before Google (keycap digit kept)', calls.at(-1).input.text === 'חבר נתקע במערה. כל משימה פותחת מנעול אחד! אחת', calls.at(-1).input.text);
  await f('/api/tts?t=' + encodeURIComponent('🍎 apple 👍🏽') + '&v=en-US-Chirp3-HD-Kore&r=0.85'); ok('emoji stripped in English too', calls.at(-1).input.text === 'apple');
  const c3 = calls.length; ok('emoji sentence cached under the original text', (await f('/api/tts?t=' + encodeURIComponent(E1) + '&r=0.9')).status === 200 && calls.length === c3);
  // numbers in Hebrew words (gender agreement with the noun after them, counting form otherwise)
  const NUM = [
    ['47 הוא 4 עשרות ו-7 אחדות.', 'ארבעים ושבע הוא ארבע עֲשָׂרוֹת ושבע אחדות.'],
    ['3 עשרות ו- 9 אחדות הן המספר:', 'שלוש עֲשָׂרוֹת ותשע אחדות הן המספר:'],
    ['במספר ‎538 יש 5 מאות', 'במספר חמש מאות שלושים ושמונה יש חמש מאות'],
    ['ישבו 11 נוסעים', 'ישבו אחד עשר נוסעים'], ['עלו עוד 4 נוסעים', 'עלו עוד ארבעה נוסעים'], ['יש 2 תפוחים', 'יש שני תפוחים'],
    ['עוד 2 דקות', 'עוד שתי דקות'], ['יש 12 עמודים', 'יש שנים עשר עמודים'], ['יש 12 מדבקות', 'יש שתים עשרה מדבקות'],
    ['10 צעצועים', 'עשרה צעצועים'], ['10 אצבעות', 'עשר אצבעות'], ['3 דברים', 'שלושה דברים'], ['3 שעות', 'שלוש שעות'],
    ['81 ילדים', 'שמונים ואחד ילדים'], ['21 עוגיות', 'עשרים ואחת עוגיות'], ['22 כדורים', 'עשרים ושניים כדורים'], ['22 גולות', 'עשרים ושתיים גולות'],
    ['ב- 47 שקלים', 'בארבעים ושבעה שקלים'], ['ל- 4 מכוניות', 'לארבע מכוניות'], ['ל- 6 ילדים', 'לשישה ילדים'], ['ב- 2 שבועות', 'בשני שבועות'],
    ['7 ימים', 'שבעה ימים'], ['15 דקות', 'חמש עשרה דקות'], ['45 דקות', 'ארבעים וחמש דקות'], ['19 תפוחים', 'תשעה עשר תפוחים'],
    ['8 + 7 = 15', 'שמונה ועוד שבע שווה חמש עשרה'], ['15 − 7 = 8', 'חמש עשרה פחות שבע שווה שמונה'], ['15 - 7', 'חמש עשרה פחות שבע'],
    ['3 × 5', 'שלוש כפול חמש'], ['17 : 5 = 3', 'שבע עשרה חלקי חמש שווה שלוש'], ['40 ÷ 4', 'ארבעים חלקי ארבע'], ['3+4=7', 'שלוש ועוד ארבע שווה שבע'],
    ['כמה זה 3 ועוד 4?', 'כמה זה שלוש ועוד ארבע?'], ['השעה 3', 'השעה שלוש'], ['1:30', 'אחת וחצי'], ['10:00', 'עשר'], ['12:30', 'שתים עשרה וחצי'],
    ['3:15', 'שלוש ורבע'], ['7:45', 'שבע וארבעים וחמש'], ['ל-10', 'לעשר'], ['מ-100', 'ממאה'], ['ב-0', 'באפס'],
    ['0', 'אפס'], ['1', 'אחת'], ['2', 'שתיים'], ['20', 'עשרים'], ['100', 'מאה'], ['101', 'מאה ואחת'], ['110', 'מאה ועשר'],
    ['111', 'מאה ואחת עשרה'], ['120', 'מאה ועשרים'], ['123', 'מאה עשרים ושלוש'], ['200', 'מאתיים'], ['340', 'שלוש מאות וארבעים'],
    ['999', 'תשע מאות תשעים ותשע'], ['1000', 'אלף'], ['1,000', 'אלף'], ['2000', 'אלפיים'], ['3000', 'שלושת אלפים'], ['1001', 'אלף ואחת'],
    ['1250', 'אלף מאתיים וחמישים'], ['12000', 'שנים עשר אלף'], ['4.5', 'ארבע נקודה חמש'],
    ['2 4 6 8 ?', 'שתיים, ארבע, שש, שמונה ?'], ['10, 81, 74', 'עשר, שמונים ואחת, שבעים וארבע'],
    ['הכו רק כשהתשובה היא 6', 'הכו רק כשהתשובה היא שש'], ['13 × 4 = 10 × 4 + 3 × 4', 'שלוש עשרה כפול ארבע שווה עשר כפול ארבע ועוד שלוש כפול ארבע'],
    ['מחפשים 2 מספרים', 'מחפשים שני מספרים'], ['2 חלקים', 'שני חלקים'], ['12 עפרונות', 'שנים עשר עפרונות'], ['במספר 89 ?', 'במספר שמונים ותשע ?'],
    ['A1 ו3ד', 'A1 ו3ד'], ['דו-ספרתי', 'דו-ספרתי'],
    ['2 חלקים ← חצי, 3 ← שליש', 'שני חלקים, חצי, שלוש, שליש'],
  ];
  for (const [inp, out] of NUM) { await f('/api/tts?t=' + encodeURIComponent('מספר: ' + inp) + '&r=0.9'); const got = calls.at(-1).input.text.replace(/^מספר: /, '');
    ok('number: ' + inp, got === out, got); }
  await f('/api/tts?t=' + encodeURIComponent('3 apples') + '&v=en-US-Chirp3-HD-Kore&r=0.85'); ok('numbers left alone in English', calls.at(-1).input.text === '3 apples');
  // audio version for the game's URLs (&k=ver): bumped after fixes, read from /api/tts/status
  ok('status says D1 is not bound (KV only)', (await (await f('/api/tts/status')).json()).d1 === false);
  const v0 = (await (await f('/api/tts/status')).json()).ver; const nk = await f('/api/tts/ver', { method: 'POST' }), nk2 = await f('/api/tts/ver?key=sekret', { method: 'POST' }); ok('POST /api/tts/ver without the key (or with ?key=) is 401 and the version stays', nk.status === 401 && nk2.status === 401 && (await (await f('/api/tts/status')).json()).ver === v0 && !kv.has('ttsver'));
  const vb = await (await f('/api/tts/ver', { method: 'POST', headers: { 'x-admin-key': 'sekret' } })).json();
  ok('status gives the audio version; POST /api/tts/ver bumps it', v0 === 1 && vb.ver === 2 && (await (await f('/api/tts/status')).json()).ver === 2 && kv.get('ttsver') === '2');
  const ck = calls.length; ok('k= is ignored by the cache key', (await f('/api/tts?t=' + encodeURIComponent('כמה עשרות?') + '&r=0.9&k=2')).status === 200 && calls.length === ck);
  // daily budget (#68): pregen and new single sentences stop at the budget; cached audio and saves keep working
  kv.set(DK, '498'); const cb = calls.length;
  const pb = await (await f('/api/tts/pregen', { method: 'POST', body: JSON.stringify({ texts: ['בּוּדְגֶט 1', 'בּוּדְגֶט 2', 'בּוּדְגֶט 3'] }) })).json();
  ok('pregen: stops 100 before the daily budget (the game keeps its share)', pb.res.join() === 'staged,staged,budget' && calls.length - cb === 2 && kv.get(DK) === '500', JSON.stringify(pb) + ' ' + kv.get(DK));
  kv.set(DK, '600');
  const nb = await f('/api/tts?t=' + encodeURIComponent('משפט חדש לגמרי') + '&r=0.9'); const nbj = await nb.json().catch(() => null);
  ok('single new sentence: 429 with a clear message, no Google call', nb.status === 429 && nbj && /daily voice budget used, retry tomorrow/.test(nbj.error) && calls.length - cb === 2, nb.status + ' ' + JSON.stringify(nbj));
  ok('cached sentence still served over the budget', (await f('/api/tts?t=' + encodeURIComponent('בּוּדְגֶט 1') + '&r=0.9')).status === 200 && calls.length - cb === 2);
  const sv = await f('/api/save/' + id, { method: 'PUT', headers: O, body: JSON.stringify({ v: 4, gems: 9 }) });
  ok('family save is never blocked by the voice budget', sv.status === 200 && JSON.parse(kv.get(id)).gems === 9);
  const fx2 = await f('/api/tts/fix', { method: 'POST', body: JSON.stringify({ t: 'עוד משפט', words: {} }) });
  ok('fix over the budget: 429, nothing written for audio', fx2.status === 429);
  kv.set(DK, '0'); env.TTS_DAY_BUDGET = '2'; kv.set(DK, '1');
  ok('budget is configurable (TTS_DAY_BUDGET)', (await f('/api/tts?t=' + encodeURIComponent('אחד') + '&r=0.9')).status === 200 && (await f('/api/tts?t=' + encodeURIComponent('שניים') + '&r=0.9')).status === 429);
  delete env.TTS_DAY_BUDGET; kv.set(DK, '0');
  // counter is written on EVERY new sentence (not every 5th), cached hits cost no writes
  kv.delete(DK); { const c1 = calls.length; for (let i = 0; i < 6; i++) await f('/api/tts?t=' + encodeURIComponent('מונה חדש ' + i) + '&r=0.9');
    ok('counter: 6 new single sentences -> ttsday is 6', kv.get(DK) === '6' && calls.length - c1 === 6, kv.get(DK));
    const rp = env.SAVES.put; const wr = []; env.SAVES.put = async (k, ...a) => { wr.push(k); return rp.call(env.SAVES, k, ...a); };
    await f('/api/tts?t=' + encodeURIComponent('מונה חדש 0') + '&r=0.9'); ok('counter: cached sentence costs 0 writes', wr.length === 0 && kv.get(DK) === '6', wr.join());
    env.TTS_DAY_BUDGET = '6';
    const ob = await f('/api/tts?t=' + encodeURIComponent('מעבר לתקציב') + '&r=0.9');
    ok('counter: budget reached -> over-budget answer, nothing written', ob.status === 429 && wr.length === 0, ob.status + ' ' + wr.join());
    const ofx = await f('/api/tts/fix', { method: 'POST', body: JSON.stringify({ t: 'תיקון מעבר', words: { מילה: 'מִלָּה' } }) });
    ok('fix over budget: 429 and ttsfixw not written', ofx.status === 429 && wr.length === 0, ofx.status + ' ' + wr.join());
    delete env.TTS_DAY_BUDGET; kv.set(DK, '0');
    const ok1 = await f('/api/tts/fix', { method: 'POST', body: JSON.stringify({ t: 'תיקון חדש', words: {} }) });
    ok('fix: first new sentence bumps the counter to 1', ok1.status === 200 && kv.get(DK) === '1', ok1.status + ' ' + kv.get(DK));
    env.SAVES.put = rp; kv.set(DK, '0'); }
  // a KV write that fails (daily write limit) must give readable JSON, not Cloudflare's HTML error 1101 (#22)
  const realPut = env.SAVES.put; env.SAVES.put = async (k, ...a) => {
    if (k.startsWith('ttsuse:')) return realPut.call(env.SAVES, k, ...a);   // the Google counter still works: the save after it fails
    throw new Error('KV put() limit exceeded for the day.'); };
  const fl = await f('/api/tts/fix', { method: 'POST', body: JSON.stringify({ t: S1, words: { 'עשרות': 'עֲשָׂרוֹתא' } }) }); const flj = await fl.json().catch(() => null);
  ok('fix: a failing KV write gives JSON 503 with the reason', fl.status === 503 && flj && flj.ok === false && /limit/.test(flj.why), fl.status + ' ' + JSON.stringify(flj));
  const vl = await f('/api/tts/ver', { method: 'POST', headers: { 'x-admin-key': 'sekret' } }); const vlj = await vl.json().catch(() => null);
  ok('ver: a failing KV write gives JSON 503 with the reason', vl.status === 503 && vlj && vlj.ok === false && /limit/.test(vlj.why), vl.status);
  env.SAVES.put = realPut;
  // /api/tts/try: made fresh with the dictionary, never stored
  const k0 = kv.size, c2 = calls.length; const tr = await f('/api/tts/try?t=' + encodeURIComponent('יש עשרות'));
  ok('try: fresh audio with the dictionary, no KV write', tr.status === 200 && calls.length === c2 + 1 && calls.at(-1).input.text === 'יש עֲשָׂרוֹת' && kv.size === k0);
  // the parent's listening page: choices queue, votes, marks in batches
  const lp = await f('/api/tts/listen'); const lh = await lp.text();
  ok('listen page served', lp.status === 200 && /text\/html/.test(lp.headers.get('content-type')) && lh.includes('/api/tts/listen/data') && lh.includes('חצי') && lh.includes('הערה'));
  await f('/api/tts/listen/q', { method: 'POST', body: JSON.stringify({ choose: [{ w: 'אחדות', s: '4 עשרות ו-7 אחדות', vars: ['אחדות', 'אחאדות'] }], sample: [{ t: 'שלום', v: 'he-IL-Chirp3-HD-Kore', r: 0.9 }] }) });
  ok('vote stored; bad vote rejected', (await f('/api/tts/listen/vote', { method: 'POST', body: JSON.stringify({ w: 'אחדות', v: 'אחאדות', half: ['אחדות'], note: 'כמעט' }) })).status === 200 && (await f('/api/tts/listen/vote', { method: 'POST', body: JSON.stringify({ w: 'x', v: '<b>' }) })).status === 400);
  await f('/api/tts/listen/marks', { method: 'POST', body: JSON.stringify([{ t: 'שלום', ok: false, w: ['שלום'], note: 'הטעמה' }, { t: 'כן', ok: true }]) });
  const ld = await (await f('/api/tts/listen/data?marks')).json();
  ok('listen data: queue, votes, marks', ld.choose[0].w === 'אחדות' && ld.sample.length === 1 && ld.votes['אחדות'].v === 'אחאדות' && ld.votes['אחדות'].half[0] === 'אחדות' && ld.votes['אחדות'].note === 'כמעט' && ld.marks.length === 2 && ld.marks[0].w[0] === 'שלום' && ld.marks[0].note === 'הטעמה' && !ld.marks[0].ok && ld.marks[1].ok === true && !!ld.sid);
  env.SAVES.put = put0;
  globalThis.fetch = realFetch;
  // #6242 the upload folder: the fixed files are static (no worker request), everything else still reaches the worker
  { const fs = require('fs'), D = path.join(L.ROOT, 'cf', 'dist', 'site'), P = path.join(L.ROOT, 'cf', 'public'), rd = x => { const n = fs.openSync(x); try { return fs.readFileSync(n); } finally { fs.closeSync(n); } }, tx = x => rd(x).toString('utf8');   // by file number: lib.js fills the name tokens of a read by path
    const SND = ['back-birds', 'back-crickets', 'back-drip', 'back-hum', 'back-tick', 'back-waves', 'back-wind', 'confirm', 'music-boss', 'music-day', 'music-deep', 'right', 'star', 'tap', 'win', 'wrong'].map(x => 'sfx/' + x + '.mp3');
    const want = ['404.html', '_headers', '_routes.json', '_worker.js', 'icon-192.png', 'icon-512.png', 'index.html', 'manifest.webmanifest', 'robots.txt', 'sw.js', ...SND].sort();
    const got = fs.readdirSync(D, { recursive: true }).filter(x => fs.statSync(path.join(D, x)).isFile()).sort();
    ok('#6242 the upload folder holds exactly the fixed list', got.join() === want.join(), got.filter(x => !want.includes(x)).concat(want.filter(x => !got.includes(x))).join());
    const diff = ['icon-192.png', 'icon-512.png', 'sw.js', ...SND].filter(x => !rd(path.join(D, x)).equals(rd(path.join(P, x))));
    ok('#6242 icons, sounds and sw.js are byte for byte the source files', !diff.length, diff.join());
    const REG = "<script>if('serviceWorker' in navigator&&location.protocol==='https:')addEventListener('load',()=>navigator.serviceWorker.register('/sw.js').catch(()=>{}));</script>", pg = tx(path.join(D, 'index.html'));
    ok('#6242 the page is the built page + the service worker registration, nothing else', pg.split(REG).length === 2 && pg.replace(REG, '') === tx(path.join(P, 'index.html')) && pg.endsWith(REG + pg.slice(pg.lastIndexOf('</body>'))));
    const KN = require('../cf/tools/kidname.js').dummy(), man = tx(path.join(D, 'manifest.webmanifest'));
    ok('#6242 the manifest holds the filled name', JSON.parse(man).short_name === 'המסע של ' + KN.he && JSON.parse(man).name.endsWith(KN.he_nikud), man.slice(0, 120));
    const tok = got.filter(x => !/png|mp3/.test(x) && tx(path.join(D, x)).includes('{' + '{KID_NAME')); ok('#6242 no kid-name token left in any uploaded file', !tok.length, tok.join());
    // path by path, by the rules of _routes.json: who answers?
    const { site } = require('../ci/pages_site.js'), who = down => async p => { let w = 0; const r = await site(D, { fetch: async () => { w = 1; return new Response('w'); } }, down).fetch(new Request('https://oren.test' + p)); return w ? 'worker' : r.status + ' ' + r.headers.get('content-type'); };
    const list = async (ps, f) => (await Promise.all(ps.map(async p => p + ' ' + await f(p))));
    const st = ['/', '/robots.txt', '/sw.js', '/manifest.webmanifest', '/icon-192.png', '/icon-512.png', ...SND.map(x => '/' + x)], s1 = await list(st, who(false));
    ok('#6242 page, sw.js, manifest, icons and every sound: static, 200', s1.every(x => / 200 /.test(x)), s1.filter(x => !/ 200 /.test(x)).join());
    const api = ['/api/save/' + id, '/api/savehist', '/api/savehist/restore', '/api/pair', '/pair', '/api/log', '/api/log/raw', '/api/tts', '/api/tts/status', '/api/tts/list', '/api/tts/move', '/api/diag', '/api/mcp', '/api/dot/act', '/api/drop/x', '/api/pp/x/y', '/console', '/mcp', '/nothing'];
    const s2 = await list(api, who(false)); ok('#6242 every /api path, /pair and the old console address: the worker', s2.every(x => / worker$/.test(x)), s2.filter(x => !/ worker$/.test(x)).join());
    const s3 = await list(['/nothing', '/api/tts?t=x', '/api/save/' + id, '/sfx/none.mp3', '/_worker.js', '/_headers'], who(true));
    ok('#6242 worker used up: an unknown path and /api answer 404 with the 404 page, never 200', s3.every(x => / 404 text\/html/.test(x)) && !tx(path.join(D, '404.html')).includes('OREN'), s3.join());
    ok('#6242 worker used up: the page and a sound still open', (await who(true)('/')).startsWith('200 text/html') && await who(true)('/sfx/tap.mp3') === '200 audio/mpeg');
    const DAY = 'public, max-age=86400', H = { '/': { 'content-type': 'text/html; charset=utf-8', 'cache-control': 'no-cache', 'x-content-type-options': 'nosniff', 'referrer-policy': 'no-referrer', 'x-robots-tag': 'noindex, nofollow' }, '/robots.txt': { 'content-type': 'text/plain; charset=utf-8' }, '/sw.js': { 'content-type': 'text/javascript; charset=utf-8', 'cache-control': 'no-cache' }, '/manifest.webmanifest': { 'content-type': 'application/manifest+json' } };
    for (const x of ['/icon-192.png', '/icon-512.png']) H[x] = { 'content-type': 'image/png', 'cache-control': DAY }; for (const x of SND) H['/' + x] = { 'content-type': 'audio/mpeg', 'cache-control': DAY };
    ok('#5772 the page says noindex in a meta tag too', /<meta name="robots" content="noindex,nofollow">/.test(pg.slice(0, 2000)));
    ok('#5772 robots.txt', /User-agent: \*\nDisallow: \/\n/.test(tx(path.join(D, 'robots.txt'))), tx(path.join(D, 'robots.txt')));
    const hf = {}; let cur; for (const l of tx(path.join(D, '_headers')).split('\n').filter(Boolean)) if (l[0] === '/') cur = hf[l] = {}; else { const k = l.indexOf(': '); cur[l.slice(0, k).trim().toLowerCase()] = l.slice(k + 2); }
    const flat = o => Object.keys(o).sort().map(p => p + JSON.stringify(Object.entries(o[p]).sort())).join('\n');
    ok('#6242 _headers: the content types, cache times, nosniff and referrer-policy the worker sent', flat(hf) === flat(H), flat(hf).slice(0, 300)); }
  // offline mode: /sw.js served, registered by the website page; in the service worker /api/save is never cached
  const sw = await f('/sw.js'); const swt = await sw.text();
  ok('sw.js served as javascript, not long-cached', sw.status === 200 && /^text\/javascript/.test(sw.headers.get('content-type')) && sw.headers.get('cache-control') === 'no-cache');
  ok('website page registers /sw.js', html.includes("navigator.serviceWorker.register('/sw.js')"));
  const H = {}; const self = { addEventListener: (n, fn) => { H[n] = fn; }, clients: {}, skipWaiting() {} };
  new Function('self', 'location', 'caches', swt)(self, new URL('https://oren.test/'), { open: () => new Promise(() => {}), keys: () => new Promise(() => {}) });
  const handled = (u, method = 'GET') => { let r = false; H.fetch({ request: new Request('https://oren.test' + u, { method }), respondWith: () => { r = true; }, waitUntil() {} }); return r; };
  ok('sw: /api/save never cached, POST ignored', !handled('/api/save/' + id) && !handled('/api/tts/pregen', 'POST') && !handled('/api/tts/queue'));
  ok('sw: page, audio, status and icons handled', handled('/') && handled('/api/tts?t=x&v=he-IL-Chirp3-HD-Kore&r=0.9') && handled('/api/tts/status') && handled('/icon-192.png'));
  // #5706 an error answer (server or deploy hiccup) must not hide a good saved copy
  {
    const store = new Map(); let answer;
    const cache = { match: async k => { const r = store.get(k.url || k); return r && r.clone(); }, put: async (k, r) => { store.set(k.url || k, r); } };
    const HS = {}; const me = { addEventListener: (n, fn) => { HS[n] = fn; }, clients: {}, skipWaiting() {} };
    new Function('self', 'location', 'caches', 'fetch', swt)(me, new URL('https://oren.test/'), { open: async () => cache }, async () => answer());
    const get = async u => { let p; HS.fetch({ request: new Request('https://oren.test' + u), respondWith: x => { p = x; }, waitUntil() {} }); const r = await p; return r.status + ' ' + await r.text(); };
    const says = (status, body) => { answer = () => new Response(body, { status }); };
    for (const [u, key] of [['/', '/'], ['/api/tts/status', '/api/tts/status']]) {
      store.clear();
      says(503, 'down'); ok('sw: 503 without a saved copy is passed on ' + u, await get(u) === '503 down' && !store.size);
      says(200, 'v1'); await get(u);
      says(503, 'down'); ok('sw: 503 serves the saved copy ' + u, await get(u) === '200 v1');
      says(404, 'gone'); ok('sw: 404 serves the saved copy ' + u, await get(u) === '200 v1');
      says(200, 'v2'); ok('sw: a good answer replaces the saved copy ' + u, await get(u) === '200 v2' && await store.get(key).clone().text() === 'v2');
    }
    answer = () => ({ ok: false, status: 0, type: 'opaqueredirect', text: async () => 'moved' });   // a navigation's redirect is no error
    ok('sw: a redirect is passed on, not replaced by the saved copy', await get('/') === '0 moved');
  }
  // #6122 the worker on a device with a saved-clips cache: a page of its own per case, a cache that keeps its order, a put that can be refused (storage full)
  {
    const PG = 'oren-page-v1', AU = 'oren-audio-v2', clip = i => 'https://oren.test/api/tts?t=s' + i;
    const device = ({ full = false, saved = [], net } = {}) => {
      const S = { [PG]: new Map(), [AU]: new Map(saved.map(u => [u, new Response('old')])) }, H6 = {}, shown = [], opened = [], late = [], gone = [];
      const open = async n => ({ match: async k => { const r = S[n].get(k.url || k); return r && r.clone(); }, keys: async () => [...S[n].keys()].map(url => ({ url })),
        delete: async k => { const u = k.url || k; gone.push(u); return S[n].delete(u); },
        put: async (k, r) => { await null; if (full) throw new DOMException('full', 'QuotaExceededError'); const u = k.url || k; S[n].delete(u); S[n].set(u, r); } });
      const me = { addEventListener: (n, fn) => { H6[n] = fn; }, skipWaiting() {}, clients: { matchAll: async () => [], openWindow: async u => { opened.push(u); } },
        registration: { pushManager: { getSubscription: async () => ({ endpoint: 'https://fcm.googleapis.com/x' }) }, showNotification: async (title, o) => { shown.push({ title, ...o }); } } };
      new Function('self', 'location', 'caches', 'fetch', swt)(me, new URL('https://oren.test/'), { open }, net);
      const fire = async (n, ev) => { let p; H6[n]({ ...ev, respondWith: x => { p = x; }, waitUntil: x => { late.push(x); } }); const r = await p; for (let i = 0; i < late.length; i++) await late[i]; return r; };
      return { S, fire, shown, opened, gone, audio: S[AU], page: S[PG] };
    };
    const load = async (saved, list, net) => { const said = [], d = device({ saved, net: net || (async () => new Response('new')) });
      await d.fire('message', { data: { type: 'prefetch', urls: list }, source: { postMessage: m => said.push(m) } }); return { ...d, last: said[said.length - 1] }; };
    const all = Array.from({ length: 2000 }, (_, i) => clip(i)), rel = u => u.slice('https://oren.test'.length);
    { const r = await load(all.slice(0, 1500), all.map(rel));
      ok('#6122 voices: 2000 clips, 1500 saved: none of the saved is deleted', r.audio.size === 1500 && !r.gone.length && all.slice(0, 1500).every(u => r.audio.has(u)), r.audio.size + ' left, ' + r.gone.length + ' deleted');
      ok('#6122 voices: the number shown is the clips in the cache', r.last.left === 0 && r.last.ok === 1500, JSON.stringify(r.last)); }
    { const r = await load(all.slice(0, 1400), all.map(rel));
      ok('#6122 voices: room for 100 more: exactly those are added, the number is right', r.audio.size === 1500 && !r.gone.length && r.last.ok === 1500, r.audio.size + ' ' + JSON.stringify(r.last)); }
    { const old = Array.from({ length: 1447 }, (_, i) => clip('old' + i)), mine = all.slice(0, 50), r = await load([...mine, ...old], all.slice(0, 200).map(rel));
      ok('#6122 voices: clips no longer in the list make room, oldest first; the ones in the list stay', r.audio.size === 1500 && all.slice(0, 200).every(u => r.audio.has(u)) && r.gone.length === 147 && r.gone[0] === old[0] && r.last.ok === 1500, r.audio.size + ' ' + r.gone.length); }
    { const r = await load(all.slice(0, 10), all.slice(0, 30).map(rel), async u => new Response('x', { status: u === clip(12) ? 404 : 200 }));
      ok('#6122 voices: a clip the server does not have is not counted as saved', r.audio.size === 29 && r.last.ok === 29 && r.last.fail === 1, JSON.stringify(r.last)); }
    // #6559 the clips that did not fit are counted apart from the ones the server does not have
    { const r = await load(all.slice(0, 1400), all.map(rel)), some = await load(all.slice(0, 10), all.slice(0, 30).map(rel), async u => new Response('x', { status: u === clip(12) ? 404 : 200 }));
      ok('#6559 voices: 2000 clips: the 500 over the limit are told; with room for all, none', r.last.over === 500 && some.last.over === 0 && some.last.fail === 1, JSON.stringify([r.last, some.last])); }
    { const said = [], d = device({ full: true, net: async () => new Response('new') });
      await d.fire('message', { data: { type: 'prefetch', urls: all.slice(0, 30).map(rel) }, source: { postMessage: m => said.push(m) } }); const last = said.pop();
      ok('#6559 voices: storage full: every refused clip is told as one that did not fit', last.left === 0 && last.ok === 0 && last.over === 30 && last.fail === 0, JSON.stringify(last)); }
    // storage full: the cache refuses every write
    { const d = device({ full: true, saved: [clip(1)], net: async u => new Response('net ' + new URL(u.url || u).pathname) }); d.page.set('/', new Response('old page'));
      const get = async u => { const r = await d.fire('fetch', { request: new Request('https://oren.test' + u) }).catch(e => new Response(String(e), { status: 599 })); return r.status + ' ' + await r.text(); };
      ok('#6122 storage full: the page is the new one from the network, not the old copy', await get('/') === '200 net /', await get('/'));
      ok('#6122 storage full: a clip that was downloaded plays', await get('/api/tts?t=new') === '200 net /api/tts', await get('/api/tts?t=new'));
      ok('#6122 storage full: a sound file plays too', await get('/sfx/tap.mp3') === '200 net /sfx/tap.mp3', await get('/sfx/tap.mp3')); }
    // the parent's phone: a push with nothing found (or no network) = a neutral line that opens the game, never the console address
    for (const [n, net] of [['nothing waits', async () => new Response('{}')], ['no network', async () => { throw new Error('offline'); }]]) {
      const d = device({ net }); await d.fire('push', {}); const s = d.shown[0] || {};
      await d.fire('notificationclick', { notification: { close() {}, data: s.data } });
      ok('#6122 fallback notice (' + n + '): one line, opens the game', d.shown.length === 1 && d.opened.join() === '/' && !/console|קונסולה/.test(JSON.stringify(s)), JSON.stringify([s, d.opened])); }
    { const d = device({}); await d.fire('notificationclick', { notification: { close() {}, data: { url: '/console' } } });
      ok('#6122 a notice from the old worker still on the phone opens the game too', d.opened.join() === '/', d.opened.join()); }
    { const d = device({ net: async () => new Response(JSON.stringify({ i: 'r9', x: 'why', t: 'T', a: ['a', 'b', 'c'] })) }); await d.fire('push', {});
      await d.fire('notificationclick', { action: 'lock', notification: { close() {}, data: d.shown[0].data } });
      ok('#6122 a waiting lock request still shows itself and opens its action', d.shown[0].tag === 'lock-request' && d.shown[0].actions.length === 3 && d.opened.join() === '/?lq=lock&i=r9', d.opened.join()); }
  }
  // D1 storage (#71): writes go to D1 only, reads fall back to KV and copy lazily
  {
    globalThis.fetch = async (u, o) => { const b = JSON.parse(o.body); calls.push(b); return new Response(JSON.stringify({ audioContent: Buffer.from('MP3' + b.input.text).toString('base64') })); };
    const T = { tts_pending: new Map(), tts_audio: new Map(), saves: new Map(), meta: new Map(), hist: new Map() }; const kv2 = new Map();
    const tb = q => /tts_pending/.test(q) ? 'tts_pending' : /save_hist/.test(q) ? 'hist' : /tts_audio/.test(q) ? 'tts_audio' : /saves/.test(q) ? 'saves' : 'meta'; const DG = [];
    const DB = { prepare: q => /diag/.test(q) ? { bind: (...a) => ({
      run: async () => { if (/^DELETE.*NOT IN/.test(q)) DG.splice(0, Math.max(0, DG.length - 200)); if (/^INSERT/.test(q)) DG.push({ id: DG.length + 1, fam: a[0], at: a[1], log: a[2], snap: a[3] }); return { meta: { last_row_id: DG.length } }; },
      first: async () => DG.find(x => x.id === +a[0]) || null,
      all: async () => ({ results: DG.slice().reverse().map(x => ({ id: x.id, fam: x.fam, at: x.at, log: x.log, snapLen: x.snap.length })) }) }) } : ({ all: async () => ({ results: [] }), bind: (...a) => ({
      first: async () => { const r = T[tb(q)].get(a[0]); return r === undefined ? null : r; },
      run: async () => { const t = tb(q); if (/^DELETE/.test(q)) { T[t].delete(a[0]); return {}; }
        if (/ON CONFLICT\(k\) DO UPDATE SET v=CAST\(CAST\(v AS INTEGER\)\+CAST/.test(q)) { const cur = T.meta.get(a[0]), u = cur ? +cur.v : 0, n = +a[1]; if (u + n > a[2]) return { meta: { changes: 0 } }; T.meta.set(a[0], { v: String(u + n) }); return { meta: { changes: 1 } }; }   // #3870 the month counter's one atomic statement (the real SQL runs in the tts-cap suite)
        T[t].set(a[0], t === 'tts_pending' ? { clip: a[1] } : t === 'tts_audio' ? { bin: a[1] } : t === 'saves' ? { data: a[1] } : { v: a[1] }); return { meta: { changes: 1 } }; } }) }) };
    const env2 = { DB, SAVES: { get: async (k, t) => kv2.get(k) || null, put: async (k, v) => { kv2.set(k, v); } }, GOOGLE_TTS_KEY: 'k', DIAG_KEY: 'sekret' };
    const g = (u, o) => m.default.fetch(new Request('https://oren.test' + u, withKey(u, o)), env2);
    const id2 = 'cd'.repeat(16);
    ok('D1: save goes to D1, not KV', (await g('/api/save/' + id2, { method: 'PUT', body: JSON.stringify({ v: 4, gems: 3, smoke: '1' }) })).status === 200 && JSON.parse(T.saves.get(id2).data).gems === 3 && kv2.size === 0);
    ok('D1: save read back from D1', (await (await g('/api/save/' + id2)).json()).gems === 3);
    ok('D1: status says D1 is bound', (await (await g('/api/tts/status')).json()).d1 === true);
    { const sid = '6e'.repeat(16); await g('/api/save/' + sid, { method: 'PUT', body: JSON.stringify({ v: 4, smoke: '1' }) });
      ok('D1: DELETE removes a smoke save from D1', !!T.saves.get(sid) && (await g('/api/save/' + sid, { method: 'DELETE' })).status === 200 && !T.saves.has(sid) && (await g('/api/save/' + sid)).status === 404);
      ok('D1: DELETE refuses a real family save', (await g('/api/save/' + id, { method: 'DELETE' })).status === 403); }
    const id3 = 'ef'.repeat(16); kv2.set(id3, JSON.stringify({ v: 4, gems: 9 }));
    ok('D1: old save in KV is still read and copied to D1', (await (await g('/api/save/' + id3)).json()).gems === 9 && !!T.saves.get(id3));
    const k0 = kv2.size; const nc2 = calls.length;
    const v1 = await g('/api/tts?t=' + encodeURIComponent('דִּין') + '&r=0.9');
    ok('D1: new sentence stored in D1 audio table, KV untouched', v1.status === 200 && T.tts_audio.size === 1 && T.meta.size >= 1 && kv2.size === k0 && calls.length === nc2 + 1);
    const v2 = await g('/api/tts?t=' + encodeURIComponent('דִּין') + '&r=0.9');
    ok('D1: second request is a D1 hit', v2.status === 200 && calls.length === nc2 + 1 && Buffer.from(await v2.arrayBuffer()).toString().startsWith('MP3'));
    const dr = await g('/api/diag', { method: 'POST', body: JSON.stringify({ fam: id2, log: [{ t: 1, ep: 'PUT /api/save', st: 503, rt: 4, e: 'store' }], snap: '<body>y</body>' }) });
    ok('D1: diag record goes to the diag table', dr.status === 200 && DG.length === 1 && DG[0].fam.length === 6 && DG[0].fam !== id2 && JSON.parse(DG[0].log)[0].st === 503 && kv2.size === k0);
    const KH = { headers: { 'x-admin-key': 'sekret' } }; ok('D1: diag GET without key refused', (await g('/api/diag')).status === 401);
    const dl = await (await g('/api/diag', KH)).json(); const d1 = await (await g('/api/diag?id=' + dl[0].id, KH)).json();
    ok('D1: diag list and one record read back', dl.length === 1 && dl[0].snapLen === 14 && d1.snap === '<body>y</body>', JSON.stringify(dl));
    const key = [...T.tts_audio.keys()][0]; const bytes = T.tts_audio.get(key).bin; T.tts_audio.clear(); kv2.set(key, bytes);
    const v3 = await g('/api/tts?t=' + encodeURIComponent('דִּין') + '&r=0.9');
    ok('D1: old audio in KV is served without Google and copied to D1', v3.status === 200 && calls.length === nc2 + 1 && T.tts_audio.size === 1);
    // #610: the 600-a-day voice budget was for the KV free tier (1000 writes a day); with D1 (100k writes a day) the game's new sentences
    // must not stop at 600 (most sentences were not made yet: the game got 429 and stayed silent). D1 default: 5000 a day, the game keeps 10%.
    { const DK2 = 'ttsday:' + new Date().toISOString().slice(0, 10), c3 = calls.length;
      T.meta.set(DK2, { v: '600' }); const n1 = await g('/api/tts?t=' + encodeURIComponent('אֵיךְ טָסִים לֶחָלָל?') + '&r=0.9');
      ok('D1: the game still gets a new sentence after 600 new ones today (#610)', n1.status === 200 && calls.length === c3 + 1, n1.status);
      T.meta.set(DK2, { v: '4400' }); const pb2 = await (await g('/api/tts/pregen', { method: 'POST', body: JSON.stringify({ texts: ['בַּחֲלָלִית', 'בְּסִירָה'] }) })).json();
      ok('D1: pregen keeps going up to 4500 a day, the game keeps 500 (#610)', pb2.res.join() === 'staged,staged', JSON.stringify(pb2));
      T.meta.set(DK2, { v: '4500' }); const pb3 = await (await g('/api/tts/pregen', { method: 'POST', body: JSON.stringify({ texts: ['בְּאוֹפַנַּיִם'] }) })).json();
      const n2 = await g('/api/tts?t=' + encodeURIComponent('בְּאוֹפַנַּיִם') + '&r=0.9');
      ok('D1: at 4500 pregen stops, the game still gets its sentence (#610)', pb3.res.join() === 'budget' && n2.status === 200, JSON.stringify(pb3) + ' ' + n2.status);
      T.meta.set(DK2, { v: '5000' }); ok('D1: over 5000 a day the game gets 429', (await g('/api/tts?t=' + encodeURIComponent('עוֹד אֶחָד') + '&r=0.9')).status === 429);
      T.meta.set(DK2, { v: '0' }); }
  }
  // #36 voice stats: the game posts day counts + browser-voice events in one batch; GET shows per day Google vs browser by reason
  { const d = new Date().toISOString().slice(0, 10);
    const B = { days: { [d]: { google: 40, claude: 0, browser: 2 } }, ev: [{ d, r: 'no-audio', k: 'שָׁלוֹם', ms: 8000, h: 'oren-game.pages.dev', l: 'he' }, { d, r: 'timeout', k: 'אַחַת', ms: 8000, h: 'oren-game.pages.dev', l: 'he' }] };
    const p1 = await f('/api/tts/stats', { method: 'POST', body: JSON.stringify(B) });
    ok('stats: batch stored (text/plain beacon body)', p1.status === 200 && p1.headers.get('access-control-allow-origin') === '*');
    await f('/api/tts/stats', { method: 'POST', body: JSON.stringify({ days: { [d]: { google: 8, browser: 1 } }, ev: [{ d, r: 'artifact-host', k: 'x', ms: 8000, h: 'a.claudeusercontent.com' }] }) });
    ok('stats: bad batches rejected', (await f('/api/tts/stats', { method: 'POST', body: '{"days":1}' })).status === 400 && (await f('/api/tts/stats', { method: 'POST', body: JSON.stringify({ days: {}, ev: [{ d, r: 'evil' }] }) })).status === 400 && (await f('/api/tts/stats', { method: 'POST', body: JSON.stringify({ days: { x: { google: 1 } } }) })).status === 400 && (await f('/api/tts/stats', { method: 'DELETE' })).status === 405);
    ok('stats: a foreign Origin is refused, claude/pages hosts and no Origin pass (#1038)', (await f('/api/tts/stats', { method: 'POST', headers: { origin: 'https://evil.example' }, body: JSON.stringify(B) })).status === 403 && (await f('/api/tts/stats', { method: 'POST', headers: { origin: 'https://x.claudeusercontent.com' }, body: JSON.stringify({ days: {}, ev: [] }) })).status === 200);
    ok('stats: only our own pages.dev site (and its previews) passes, another project does not (#2854)', (await f('/api/tts/stats', { method: 'POST', headers: { origin: 'https://other-proj.pages.dev' }, body: JSON.stringify(B) })).status === 403 && (await f('/api/tts/stats', { method: 'POST', headers: { origin: 'https://ab12.oren-game.pages.dev' }, body: JSON.stringify({ days: {}, ev: [] }) })).status === 200 && (await f('/api/tts/stats', { method: 'POST', headers: { origin: 'https://oren-game.pages.dev' }, body: JSON.stringify({ days: {}, ev: [] }) })).status === 200);
    const sj = await (await f('/api/tts/stats?json')).json(); const t0 = sj.find(x => x.d === d) || {};
    ok('stats: per day sentences, Google vs browser, by reason', t0.total === 51 && t0.n.google === 48 && t0.n.browser === 3 && t0.r['no-audio'] === 1 && t0.r.timeout === 1 && t0.r['artifact-host'] === 1 && t0.ev.length === 3 && t0.ev[0].k === 'שָׁלוֹם', JSON.stringify(t0));
    ok('stats: browser share in percent', Math.abs(t0.browserPct - 5.9) < 0.05, JSON.stringify(t0.browserPct));
    const sh = await f('/api/tts/stats'); const html = await sh.text();
    ok('stats page for the parent (html)', sh.status === 200 && /text\/html/.test(sh.headers.get('content-type')) && html.includes(d) && html.includes('no-audio') && html.includes('5.9%')); }
  // #86 voicecheck: the parent's pick on a follow-up (word#1xx) is applied to the whole word even when this machine's
  // queue does not hold it (state from another machine); a 'none is right' that was already followed up is not asked again
  { const vc = require(path.join(L.ROOT, 'cf', 'tools', 'voicecheck.js')), R = [{ w: 'שארית', want: 'שְׁאֵרִית', vars: ['שארית'] }];
    const a = vc.voteScope('שארית#101', { v: 'שאי-רית', at: 2 }, [], R, {});
    ok('voicecheck: follow-up pick without a local queue entry is the word\'s pick', a.w === 'שארית' && a.global === true && !a.ask, JSON.stringify(a));
    const q = [{ id: 'שארית', w: 'שארית', s: 'בלי שארית', want: 'שְׁאֵרִית', vars: ['שארית'], global: true }];
    const b = vc.voteScope('שארית', { v: '', half: ['שאירית'], note: 'מוזר', at: 1 }, q, R, { 'שארית#101': { v: 'שאי-רית', at: 2 } });
    ok('voicecheck: a followed-up "none is right" is not asked again', b.ask === false, JSON.stringify(b));
    const c = vc.voteScope('עשרת#100', { v: '', half: ['עסרת'], note: 'האחדות פה לא נכון', at: 3 }, [], [{ w: 'עשרת', vars: [] }], {});
    ok('voicecheck: a follow-up the queue does not know is never asked again', c.ask === false, JSON.stringify(c));
    const d = vc.voteScope('רבע', { v: '', half: [], note: 'לא נכון', at: 1 }, [{ id: 'רבע', w: 'רבע', s: 'רבע', vars: ['רבע'], global: true }], [], {});
    ok('voicecheck: a new "none is right" with a note still gets new variants', d.ask === true && d.global === true, JSON.stringify(d));
    const t = require('fs').readFileSync(path.join(L.ROOT, 'talents.js'), 'utf8');
    ok('the sentence with ישן writes כיסא in full (#86)', t.includes("'הֶחָתוּל יָשֵׁן עַל הַכִּיסֵּא.'") && !t.includes("'הֶחָתוּל יָשֵׁן עַל הַכִּסֵּא.'"));
    ok('every sentence with ישן writes כיסא in full, the voice sample too (#86)', !t.includes('יָשֵׁן עַל הַכִּסֵּא') && /const SAMPLE='[^']*יָשֵׁן עַל הַכִּיסֵּא/.test(t)); }
  // #570 the CI sweep runs once a day and stops while a reserve of Gemini calls is left, so targeted runs
  // (--pages, the parent's picks of #86) still work on a day with many deploys
  { const vc = require(path.join(L.ROOT, 'cf', 'tools', 'voicecheck.js')), D = '2026-11-27', M = 'gemini-3.6-flash';
    ok('voicecheck #570: the sweep is due when it did not run today', vc.sweepDue({}, D) && vc.sweepDue({ swept: '2026-11-26' }, D));
    ok('voicecheck #570: the sweep is skipped when it already ran today', !vc.sweepDue({ swept: D }, D));
    const st = {}; for (let i = 0; i < 15; i++) vc.countCall(st, D, M);
    ok('voicecheck #570: the sweep may not touch the last 5 calls of a model (20 a day)', !vc.mayCall(st, D, M, true, 20, 5) && vc.mayCall(st, D, 'gemini-3.5-flash', true, 20, 5), JSON.stringify(st));
    ok('voicecheck #570: a targeted run may use the reserve', vc.mayCall(st, D, M, false, 20, 5));
    const st2 = {}; for (let i = 0; i < 14; i++) vc.countCall(st2, D, M);
    ok('voicecheck #570: the sweep may call while above the reserve', vc.mayCall(st2, D, M, true, 20, 5));
    ok('voicecheck #570: the count starts again on a new day', vc.mayCall(st, '2026-11-28', M, true, 20, 5));
    vc.countCall(st, '2026-11-28', M); ok('voicecheck #570: counting on a new day drops yesterday', st.used.day === '2026-11-28' && st.used[M] === 1, JSON.stringify(st));
    ok('voicecheck #570: the quota day is the Pacific date (Gemini resets at 08:00Z): 23:00Z and 01:00Z next day are one day', vc.qday(new Date('2026-11-27T23:00:00Z')) === vc.qday(new Date('2026-11-28T01:00:00Z')) && vc.qday(new Date('2026-11-28T01:00:00Z')) === '2026-11-27' && vc.qday(new Date('2026-11-28T09:00:00Z')) === '2026-11-28');
    ok('voicecheck #570: the summary line says why the sweep stopped', vc.sweepNote('ran') === 'sweep skipped: ran today' && vc.sweepNote('reserve', 5) === 'reserve kept: 5 calls per model'); }
  // #815 the first run in a new repo (empty Actions cache) starts from the site's marks: no sweep that day, the parent's
  // choices count as applied, the sentences on the review page (read back from the real worker) as checked, the stored ones as made again
  { const vc = require(path.join(L.ROOT, 'cf', 'tools', 'voicecheck.js')), D = '2026-11-27', K = 'he-IL-Chirp3-HD-Kore';
    ok('voicecheck #815: no sweep on the first run with an empty cache', !vc.sweepDue({}, D, false) && vc.sweepDue({}, D, true));
    ok('voicecheck #815: the summary line says the first run starts from the site', vc.sweepNote('first') === "sweep skipped: first run with an empty cache (starts from the site's marks)");
    const rv = [{ t: 'שלום', n: 'שָׁלוֹם', st: 'ok', note: '', v: K, r: 0.9 }, { t: 'יש 3 עפרונות', n: 'יֵשׁ', st: 'fix', note: 'תוקן', v: K, r: 0.9 }, { t: 'רבע', n: 'רֶבַע', st: 'bad', note: 'x', v: K, r: 0.9 }];
    const envJ = { ...env, SAVES: { ...env.SAVES, get: async (k, t) => { const v = kv.get(k); return v == null ? null : t === 'json' ? JSON.parse(v) : v; } } }, fj = (u, o) => m.default.fetch(new Request('https://oren.test' + u, withKey(u, o)), envJ);   // a KV that reads json
    const post = await fj('/api/tts/review', { method: 'POST', body: JSON.stringify(rv) });
    ok('#6418 the authenticated review POST still returns JSON', post.status === 200 && (await post.json()).ok === true);
    const back = vc.reviewData(await (await fj('/api/tts/review')).text());
    ok('voicecheck #815: the review page on the site is read back', back.length === 3 && back[1].st === 'fix', JSON.stringify(back));
    // the voice review page shows the stored text as plain text: markup in a sentence, a note or a mark stays text, and the tools still read it back
    { const odd = [{ t: 'x', n: '</script><i>a</i>', st: 'ok" class="y', note: '<b class="x">n</b>', v: K, r: 0.9 }, null, 5];
      await fj('/api/tts/review', { method: 'POST', body: JSON.stringify(odd) }); const h = await (await fj('/api/tts/review')).text();
      const el = {}, doc = { getElementById: id => (el[id] = el[id] || {}), querySelectorAll: () => [] };
      new Function('document', 'Audio', /<script>([\s\S]*)<\/script>/.exec(h)[1])(doc, function () {});
      const back2 = vc.reviewData(h), L2 = (el.l && el.l.innerHTML) || '';
      ok('voice review page: markup in the stored text shows as plain text', h.split('</script>').length === 2 && !/<i>|<b /.test(L2) && /&#60;i&#62;/.test(L2) && /class="c "/.test(L2) && back2.length === 1 && back2[0].n === odd[0].n, L2);
      await fj('/api/tts/review', { method: 'POST', body: '{"x":1}' }); const e2 = await fj('/api/tts/review');
      ok('voice review page: stored text that is not a list shows an empty page', e2.status === 200 && /const D=\[\];let a,/.test(await e2.text())); }
    // #5761 the local checker's verdict (a row with no sentence) is a plain line: outside the counts and the filters, no play button
    { const V = 'הבודק המקומי מול הסימונים שלך: לא עבר', two = [{ t: '', n: V, st: 'bad', note: '' }, { t: 'שלום', n: 'שָׁלוֹם', st: 'ok', note: '', v: K, r: 0.9 }];
      await fj('/api/tts/review', { method: 'POST', body: JSON.stringify(two) }); const h = await (await fj('/api/tts/review')).text();
      const b = await require('playwright').chromium.launch(), p = await b.newPage(); await p.addInitScript(() => { window.Audio = function (u) { window.__u = u; this.play = this.pause = () => {}; }; });
      await p.route('https://oren.test/**', r => r.fulfill({ contentType: 'text/html; charset=utf-8', body: h })); await p.goto('https://oren.test/api/tts/review');
      const see = () => p.evaluate(() => ({ s: document.getElementById('s').textContent, plays: document.querySelectorAll('#l button').length, cards: document.querySelectorAll('.c').length, v: (document.getElementById('v') || {}).innerText }));
      const all = await see(); await p.click('#l button'); const u = await p.evaluate(() => window.__u); await p.click('.f button:nth-child(2)'); const bad = await see(); await b.close();
      ok('voice review page #5761: a verdict row and one good sentence = 1 checked, 0 problems, one play button that plays the sentence', all.s === 'נבדקו 1 · תקינים 1 · תוקנו 0 · בעייתיים 0' && all.plays === 1 && all.cards === 1 && new URL(u, 'https://oren.test').searchParams.get('t') === 'שלום', JSON.stringify({ all, u }));
      ok('voice review page #5761: the verdict is a plain line, also under the problems filter', all.v === V && bad.v === V && bad.cards === 0, JSON.stringify({ all, bad })); }
    const votes = { 'רבע': { v: 'רעבע', at: 7 }, 'ספר#1': 'סֵפֶר', 'שמה': { v: '', half: [], note: 'x', at: 9 } };
    const said = ['שלום', 'יש 3 עפרונות', 'רבע', 'חדש 5'].map(t => ({ t, v: K, r: 0.9 })), st = { items: {}, applied: {}, queue: [] };
    vc.seed(st, { votes, choose: [{ id: 'רבע', w: 'רבע' }], review: back }, said, { 'שלום': 1, 'יש 3 עפרונות': 1, 'רבע': 1 });
    ok('voicecheck: seeding the review does not mark unproven choices as applied', Object.keys(st.applied).length === 0);
    const q = vc.todo(said, st.items, false).map(x => x.t);
    ok('voicecheck #815: checked sentences are not listened to again; a bad one and a new one are', q.length === 2 && q.includes('רבע') && q.includes('חדש 5'), JSON.stringify(q));
    ok('voicecheck #815: the stored sentences are not made again (regen) and the site\'s listening queue is kept', st.regen['יש 3 עפרונות'] === 'num2' && !st.regen['חדש 5'] && st.queue.length === 1); }
  // #405 voicecheck over ALL kid sentences: every sentence of the pregen list is queued until it was checked (not only
  // risky/new ones), a static pass lists the findings for every sentence, and the CI pregen job runs it (no PC cost)
  { const vc = require(path.join(L.ROOT, 'cf', 'tools', 'voicecheck.js'));
    const said = [{ t: 'שָׁלוֹם', v: 'he-IL-Chirp3-HD-Kore', r: 0.9 }, { t: 'יש 3 עפרונות', v: 'he-IL-Chirp3-HD-Kore', r: 0.9 }, { t: 'cat', v: 'en-US-Chirp3-HD-Despina', r: 0.85 }, { t: 'בַּיִת', v: 'he-IL-Chirp3-HD-Kore', r: 0.9 }];
    const items = { ['he-IL-Chirp3-HD-Kore|0.90|בַּיִת']: { st: 'ok' } };
    const q = vc.todo(said, items, false).map(x => x.t);
    ok('voicecheck: every sentence not checked yet is queued, plain and English ones too', q.length === 3 && ['שָׁלוֹם', 'יש 3 עפרונות', 'cat'].every(t => q.includes(t)) && !q.includes('בַּיִת'), JSON.stringify(q));
    ok('voicecheck --again: every sentence is queued', vc.todo(said, items, true).length === 4);
    const ng = { 'עפרונות': 'm' }, has = (t, rule) => vc.lint(t, ng).some(f => f.rule === rule);
    ok('voicecheck lint: a misspelling the voice misreads (שוה, למלה, כסא)', has('חלק שוה בשווה', 'spell') && has('איזו תמונה מתאימה למלה?', 'spell') && has('על הכסא', 'spell') && !has('חלק שווה בשווה', 'spell'));
    ok('voicecheck lint: a number before a noun whose gender the voice does not know', has('יש 5 גלידות', 'num-noun') && !has('יש 5 עפרונות', 'num-noun') && !has('רבע של 12 הוא:', 'num-noun'));
    ok('voicecheck lint: a homograph the parent picks on the listen page', has('הוא ספר עשרה כוכבים', 'risky') && !has('שָׁלוֹם', 'risky'));
    const rep = vc.report(said, items, ng);
    ok('voicecheck report: covers every sentence and lists the findings', /4 sentences/.test(rep) && /1 checked/.test(rep) && /3 to check/.test(rep), rep.slice(0, 300));
    const wf = require('fs').readFileSync(path.join(L.ROOT, '..', '.github', 'workflows', 'deploy.yml'), 'utf8');
    ok('CI pregen job runs voicecheck time-boxed with its state kept (no PC cost)', /node oren2\/cf\/tools\/voicecheck\.js/.test(wf) && /MAX_MIN/.test(wf) && /oren-voicecheck/.test(wf), '');
  }
  // #994: the daily 400 go to what the kid meets first (home + daily path, journey, city, static); each text once, earliest tier wins
  { const PG = require('../cf/tools/pregen.js'); const o = PG.prioritise([['דַּף הַבַּיִת', 'מִשִׂימָה'], ['עוֹלָם', 'מִשִׂימָה'], [{ t: 'hello', v: 'en-US-Chirp3-HD-Despina', r: 0.85 }], ['סוֹף']]).map(PG.txt);
    ok('pregen order: daily path first, then journey, city, static; no duplicates', o.join('|') === 'דַּף הַבַּיִת|מִשִׂימָה|עוֹלָם|hello|סוֹף', o.join('|')); }
  // #1379 the owner console lives in INFRA (tools/console/, its suites in tools/console/tests/): a build without that folder (the game tree)
  // answers every console route with 404 and still serves the game's own routes
  { const out = path.join(L.TMP, '_worker_noconsole.js');
    const b = require('child_process').spawnSync('python3', [path.join(L.ROOT, 'cf', 'tools', 'make_worker.py')], { encoding: 'utf8', env: { ...process.env, CONSOLE_DIR: path.join(L.TMP, 'no-console-here'), WORKER_OUT: out } });
    ok('no console folder: the worker still builds and says so', b.status === 0 && /no console folder/.test(b.stderr), b.stdout + b.stderr);
    const nc = await import(require('url').pathToFileURL(out).href), g = (u, o) => nc.default.fetch(new Request('https://oren.test' + u, o), { SAVES: env.SAVES });
    const post = { method: 'POST', body: '{}' };
    const st = await Promise.all([['/console'], ['/console/'], ['/console.webmanifest']].map(async ([u, o]) => u + ' ' + (await g(u, o)).status));
    ok('no console folder: the old page routes still redirect (302), as in the full build (#3733)', st.every(s => / 302$/.test(s)), st.join(', '));
    const st2 = await Promise.all([['/api/console/questions'], ['/api/console/question', post], ['/mcp', post], ['/oauth/register', post],
      ['/.well-known/oauth-authorization-server'], ['/api/gh-webhook', post], ['/api/gh-events']].map(async ([u, o]) => u + ' ' + (await g(u, o)).status));
    ok('no console folder: /api/console/*, /mcp + OAuth and the GitHub hook answer 410 (#3733)', st2.every(s => / 410$/.test(s)), st2.join(', '));
    ok('no console folder: the save route still answers', (await g('/api/save/xyz')).status === 400); }
  // #3733 the old console address on the game site: the page redirects (302) to the console's own address, every console door answers 410 with a short JSON hint,
  // nothing of the console is served here any more, and each hit is counted (old_console_hits) (at most one row per route kind and hour; the kind only, never a path or a key)
  { const NEW = 'https://sw-factory.pages.dev', rows = [];
    const DBx = { prepare: q => ({ bind: (...a) => ({ first: async () => /SELECT/.test(q) ? (rows.find(r => r.text === a[0] && r.at > a[1]) ? { x: 1 } : null) : null,
      run: async () => { rows.push({ at: a[0], text: a[1] }); return {}; } }) }) };
    const E3 = { ...env, DB: DBx, CONSOLE_READ_KEY: 'readkey', CONSOLE_PUSH_KEY: 'pushkey' };
    const h = (u, o, e = E3) => m.default.fetch(new Request('https://oren.test' + u, o), e);
    const loc = async (u, e) => { const r = await h(u, { redirect: 'manual' }, e); return r.status + ' ' + r.headers.get('location'); };
    ok('#3733 /console redirects (302) to the console address', (await loc('/console')) === '302 ' + NEW + '/console', await loc('/console'));
    ok('#3733 /console/ and the manifest redirect too', (await loc('/console/')) === '302 ' + NEW + '/console' && (await loc('/console.webmanifest')) === '302 ' + NEW + '/console.webmanifest');
    ok('#3733 the redirect target can be set (CONSOLE_URL, a pages.dev address); anything else falls back', (await loc('/console', { ...E3, CONSOLE_URL: 'https://sw-factory-9x2.pages.dev/' })) === '302 https://sw-factory-9x2.pages.dev/console' &&
      (await loc('/console', { ...E3, CONSOLE_URL: 'https://evil.example' })) === '302 ' + NEW + '/console' && (await loc('/console', { ...E3, CONSOLE_URL: 'http://x.pages.dev' })) === '302 ' + NEW + '/console');
    const post = { method: 'POST', body: '{}', headers: { 'x-console-key': 'readkey', authorization: 'Bearer pushkey' } };
    for (const [u, o] of [['/api/console/now'], ['/api/console/questions', post], ['/api/console/push', post], ['/api/console/journal'], ['/mcp', post], ['/oauth/register', post],
      ['/.well-known/oauth-authorization-server'], ['/api/gh-webhook', post], ['/api/gh-events']]) {
      const r = await h(u + '?key=abc', o), t = await r.text(); let j = {}; try { j = JSON.parse(t); } catch (e) {}
      ok('#3733 ' + u + ' answers 410 with a JSON hint and no data', r.status === 410 && /json/.test(r.headers.get('content-type')) && j.error === 'moved' && j.use === NEW + u && t.length < 300 && !/key|abc|readkey|pushkey/.test(t.replace('"use"', '')), r.status + ' ' + t); }
    ok('#3733 the game keeps /api/mcp, its page and its saves (not touched by the redirect)', (await h('/api/mcp', { method: 'POST', body: '{}' })).status !== 410 && (await h('/')).status === 200 && (await h('/api/save/xyz')).status === 400);
    const n = rows.length;
    ok('#3733 hits are counted: one row per route kind and hour, kind only', n === 4 && rows.every(r => /^(page|api|mcp|hook)$/.test(r.text)) && new Set(rows.map(r => r.text)).size === 4, JSON.stringify(rows));
    await h('/console'); await h('/api/console/now');
    ok('#3733 a second hit in the same hour adds no row', rows.length === n);
    ok('#3733 no database (a preview) = still redirects and answers', (await loc('/console', { ...env })) === '302 ' + NEW + '/console' && (await h('/api/console/now', {}, { ...env })).status === 410);
    ok('#3733 a failing database never breaks the answer', (await h('/api/console/now', {}, { ...env, DB: { prepare: () => { throw new Error('d1 down'); } } })).status === 410); }
  globalThis.fetch = realFetch;
  { const browser = { headers: { accept: 'text/html' } };
    const review = await m.default.fetch(new Request('https://oren.test/api/tts/review', browser), env);
    const listen = await m.default.fetch(new Request('https://oren.test/api/tts/listen', browser), env);
    ok('#6418 the review and listen pages give the same parent-key instructions', review.status === 401 && listen.status === 401 &&
      /text\/html/.test(review.headers.get('content-type')) && review.headers.get('cache-control') === 'no-store' &&
      await review.text() === await listen.text());
    const post = await m.default.fetch(new Request('https://oren.test/api/tts/review', { method: 'POST', body: '[]' }), env);
    ok('#6418 a review POST without a key still returns a JSON 401', post.status === 401 && (await post.json()).error === 'unauthorized'); }
  // #6052 the listening page when the voice routes ask for the parent key: one short Hebrew line, never a bare error object
  { const fs = require('fs'), os = require('os'), src = fs.readFileSync(path.join(L.ROOT, 'cf', 'dist', '_worker.js'), 'utf8'), at = 'async function tts(req,env,u){';
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'w6052-')), file = path.join(dir, 'w.mjs');   // the built worker with its voice routes closed
    fs.writeFileSync(file, src.replace(at, at + "if(req.headers.get('x-admin-key')!=='sekret')return J({error:'unauthorized'},401);"));
    const shut = await import(require('url').pathToFileURL(file).href), e = { ...env, GOOGLE_TTS_KEY: 'k' }, g = (w, u, o) => w.default.fetch(new Request('https://oren.test' + u, o), e);
    const r = await g(shut, '/api/tts/listen'), t = await r.text(), body = t.replace(/<title>.*?<\/title>|<style>.*?<\/style>|<[^>]+>/g, '').trim();
    ok('#6052 listening page without the key: one short Hebrew line how to open it, still 401', src.split(at).length === 2 && r.status === 401 && /text\/html/.test(r.headers.get('content-type')) && r.headers.get('cache-control') === 'no-store' && /מפתח ההורה/.test(body) && body.includes('?key=') && body.length < 100 && !/error|unauthorized|\n/.test(body), r.status + ' ' + body);
    ok('#6052 with the key the page opens', /טוען/.test(await (await g(shut, '/api/tts/listen', { headers: { 'x-admin-key': 'sekret' } })).text()));
    const d = await g(shut, '/api/tts/listen/data'), q = await g(shut, '/api/tts/listen', { method: 'POST', body: '{}' });
    ok('#6052 the other routes keep their json answer', d.status === 401 && (await d.json()).error === 'unauthorized' && q.status === 401 && (await q.json()).error === 'unauthorized');
    const now = await g(m, '/api/tts/listen'), nt = await now.text();   // the worker as it is: the page (open) or the line (closed), never an error object
    ok('#6052 the built worker answers the listening page with a Hebrew page', /text\/html/.test(now.headers.get('content-type')) && (now.status === 200 ? /טוען/ : /מפתח ההורה/).test(nt), now.status); }
  // #1727 the parent's lock-request push: subscribe / unsubscribe / ask / pending (KV only; no VAPID secrets = nothing is sent)
  { const ep = 'https://fcm.googleapis.com/fcm/send/abcdef123456', post = (p, b) => f('/api/pp/' + id + '/' + p, { method: 'POST', headers: O, body: JSON.stringify(b) });   // #5772 the family's own page and id, a real push service
    ok('#1727 key: null while the VAPID secrets are not set', (await (await f('/api/pp/key')).json()).key === null);
    ok('#1727 subscribe stores the endpoint (https only)', (await (await post('sub', { endpoint: ep })).json()).n === 1 && (await post('sub', { endpoint: 'http://x' })).status === 400);
    ok('#1727 nothing pending before a request', JSON.stringify(await (await f('/api/pp/pending?ep=' + encodeURIComponent(ep))).json()) === '{}');
    const a1 = await (await post('ask', { i: 'r1', x: '15 דק׳ ארקייד' })).json();
    ok('#1727 ask is stored (no secrets: nothing sent), the same id twice is a no-op', a1.ok && a1.sent === 0 && (await (await post('ask', { i: 'r1', x: 'x' })).json()).dup === 1);
    const pd = await (await f('/api/pp/pending?ep=' + encodeURIComponent(ep))).json(); ok('#1727 the service worker\'s question gets the waiting request', pd.i === 'r1' && pd.x === '15 דק׳ ארקייד', JSON.stringify(pd));
    ok('#1727 a request older than 2 hours is not pending', await (async () => { const k = [...kv.keys()].find(k => k.startsWith('ppreq:')); const o = JSON.parse(kv.get(k)); o.at -= 3 * 3600e3; kv.set(k, JSON.stringify(o)); return JSON.stringify(await (await f('/api/pp/pending?ep=' + encodeURIComponent(ep))).json()) === '{}'; })());
    ok('#1727 bad ask / bad id are refused', (await post('ask', { i: '', x: '' })).status === 400 && (await f('/api/pp/zz/ask', { method: 'POST', body: '{}' })).status === 404);
    ok('#1727 unsubscribe removes it: nothing pending for that endpoint any more', (await (await post('unsub', { endpoint: ep })).json()).n === 0 && JSON.stringify(await (await f('/api/pp/pending?ep=' + encodeURIComponent(ep))).json()) === '{}'); }
  // #1069 G6 the weekly game-health page: PUT (parent key only) + GET (key or cookie; read token ok), json, stale, pruning, Hebrew RTL page (fixture data only)
  { const E2 = { ...env, LOG_READ_KEY: 'readtok' }, PK = { 'x-admin-key': 'sekret' }, RK = { 'x-admin-key': 'readtok' }, g = (u, o, e = E2) => m.default.fetch(new Request('https://oren.test' + u, o), e);
    const now = Date.now(), FX = { v: 1, ts: now - 5 * 6e4, week: '2026-W49', overall: 'r', red: [{ id: 'E1', area: 'scr-fx1', action: 'fixing' }, { id: 'E2', area: 'scr-fx2', action: 'filed' }, { id: 'E3', area: 'scr-fx3', action: 'owner' }],
      sections: [{ key: 'site', title: 'אתר', rows: [{ id: 'S1', label: 'עמוד הבית', c: 'g' }, { id: 'S2', label: 'שמירה', c: 'y', note: 'איטי' }, { id: 'S3', label: 'x<script>alert(1)</script>', c: 'r', note: '"quote" & <b>' }, { id: 'S4', label: 'לא ידוע', c: 'n' }] }],
      trend: [{ area: 'אתר', dir: 'better' }, { area: 'שגיאות', dir: 'worse' }, { area: 'כיסוי', dir: 'same' }] };
    const hput = (body, h = PK, q = '', e = E2) => g('/api/log/health' + q, { method: 'PUT', headers: h, body: typeof body === 'string' ? body : JSON.stringify(body) }, e);
    ok('#1069 health: no key = 401 on GET and PUT', (await g('/api/log/health')).status === 401 && (await g('/api/log/health?fmt=json')).status === 401 && (await hput(FX, {})).status === 401 && (await hput(FX, { 'x-admin-key': 'wrong' })).status === 401);
    ok('#1069 health: nothing stored yet = 404 none', await (async () => { const r = await g('/api/log/health?fmt=json', { headers: PK }); return r.status === 404 && (await r.json()).error === 'none'; })());
    const rp = await hput(FX, RK); ok('#1069 health: the read token cannot PUT (403) and nothing is stored', rp.status === 403 && !kv.has('ghpage') && (await g('/api/log/health?fmt=json', { headers: PK })).status === 404);
    ok('#1069 health: the parent key PUTs', (await hput(FX)).status === 200 && kv.has('ghpage'));
    const rj = await g('/api/log/health?fmt=json', { headers: RK }); const jj = await rj.json();
    ok('#1069 health: GET json round-trips (read token allowed), not stale', rj.status === 200 && JSON.stringify(jj) === JSON.stringify(FX) && /no-store/.test(rj.headers.get('cache-control')), JSON.stringify(jj).slice(0, 100));
    ok('#1069 health: bad bodies = 400 and never echoed', await (async () => { const bad = ['not json', '[]', '{}', JSON.stringify({ ...FX, ts: 'x' }), JSON.stringify({ ...FX, overall: 'z' }), JSON.stringify({ ...FX, red: 1 }), JSON.stringify({ ...FX, sections: null }), JSON.stringify({ ...FX, trend: {} }), 'null'];
      for (const b of bad) { const r = await hput(b); const t = await r.text(); if (r.status !== 400 || t.includes('not json')) return false; } return true; })());
    ok('#1069 health: over 200000 chars = 413', (await hput(JSON.stringify({ ...FX, pad: 'a'.repeat(200001) }))).status === 413 && (await hput('{' + ' '.repeat(199998) + '}')).status === 400);
    ok('#1069 health: bad week pattern = 400', (await hput(FX, PK, '?week=2026-49')).status === 400 && (await g('/api/log/health?week=x', { headers: PK })).status === 400);
    ok('#1069 health: ?week= stores ghw:<week>, GET ?week= returns it, the newest page is untouched', await (async () => { await hput({ ...FX, overall: 'g' }, PK, '?week=2026-W49'); return kv.has('ghw:2026-W49') && (await (await g('/api/log/health?fmt=json&week=2026-W49', { headers: PK })).json()).overall === 'g' && (await (await g('/api/log/health?fmt=json', { headers: PK })).json()).overall === 'r'; })());
    ok('#1069 health: a week never stored = 404', (await g('/api/log/health?fmt=json&week=2020-W01', { headers: PK })).status === 404);
    { const { DatabaseSync } = require('node:sqlite'), db = new DatabaseSync(':memory:'), st = sql => { let a = []; return { bind(...x) { a = x; return this; }, async run() { db.prepare(sql).run(...a); return {}; }, async all() { return { results: db.prepare(sql).all(...a) }; }, async first() { return db.prepare(sql).get(...a) || null; } }; };
      const ED = { ...E2, DB: { prepare: st, exec: async x => { db.exec(x); } } }, wk = n => '2026-W' + String(n).padStart(2, '0'), keys = () => db.prepare("SELECT k FROM meta WHERE k LIKE 'ghw:%' ORDER BY k").all().map(r => r.k);
      for (let n = 1; n <= 12; n++) await hput(FX, PK, '?week=' + wk(n), ED);
      const k12 = keys(); await hput(FX, PK, '?week=' + wk(13), ED); const k13 = keys();
      ok('#1069 health: D1: 12 weeks kept, the 13th week prunes the oldest', k12.length === 12 && k13.length === 12 && !k13.includes('ghw:' + wk(1)) && k13.includes('ghw:' + wk(13)), k13.join());
      await hput(FX, PK, '', ED); ok('#1069 health: D1: the page is the meta row ghpage (no new table), json back', !!db.prepare("SELECT v FROM meta WHERE k='ghpage'").get() && (await (await g('/api/log/health?fmt=json', { headers: PK }, ED)).json()).ts === FX.ts);
      ok('#1069 health: D1: the read token cannot PUT there either', (await hput(FX, RK, '?week=' + wk(20), ED)).status === 403 && !keys().includes('ghw:' + wk(20))); }
    ok('#1069 health: KV: 13 weeks prune the oldest too', await (async () => { for (let n = 1; n <= 13; n++) await hput(FX, PK, '?week=2027-W' + String(n).padStart(2, '0')); const w = [...kv.keys()].filter(k => k.startsWith('ghw:2027')); return w.length === 12 && !kv.has('ghw:2027-W01'); })());
    kv.set('ghpage', JSON.stringify({ ...FX, ts: now - 49 * 36e5 })); const sj = await (await g('/api/log/health?fmt=json', { headers: PK })).json();
    const sh = await (await g('/api/log/health', { headers: PK })).text();
    ok('#1069 health: older than 48 h = stale:true (json) and the Hebrew stale line (page)', sj.stale === true && sh.includes('ישן: אולי המחשב כבוי') && sh.includes('עודכן לפני 2 ימים'), sh.slice(-200));
    kv.set('ghpage', JSON.stringify({ ...FX, ts: now - 47 * 36e5 })); ok('#1069 health: 47 h is not stale', (await (await g('/api/log/health?fmt=json', { headers: PK })).json()).stale === undefined && !(await (await g('/api/log/health', { headers: PK })).text()).includes('ישן:'));
    kv.set('ghpage', JSON.stringify(FX)); const hr = await g('/api/log/health?key=sekret'); const html = await hr.text(); const ck = hr.headers.get('set-cookie') || '';
    ok('#1069 health page: the key opens it and sets the dk cookie (Path=/api/log, HttpOnly); the cookie opens it too', hr.status === 200 && /^dk=sekret; Path=\/api\/log;.*HttpOnly/.test(ck) && (await g('/api/log/health', { headers: { cookie: 'dk=sekret' } })).status === 200 && /text\/html/.test(hr.headers.get('content-type')));
    ok('#1069 health page: Hebrew RTL, noindex, no script, no button', /<html lang="he" dir="rtl">/.test(html) && /<meta name="robots" content="noindex">/.test(html) && !/<script|<button|<form/i.test(html), html.slice(0, 120));
    ok('#1069 health page: big word for r, red list first with the action words, then sections, trend, age', html.includes('יש בעיות') && html.indexOf('scr-fx1') < html.indexOf('עמוד הבית') && html.includes('מתקן') && html.includes('נפתחה משימה') && html.includes('צריך אותך') && html.includes('E3')
      && html.includes('טוב יותר') && html.includes('גרוע יותר') && html.includes('ללא שינוי') && html.includes('עודכן לפני 5 דקות') && !html.includes('ישן:') && html.indexOf('עמוד הבית') < html.indexOf('גרוע יותר'));
    ok('#1069 health page: every string is escaped (no raw <script> or <b> from a label/note)', !html.includes('<script') && !html.includes('<b>') && html.includes('&#60;script&#62;') && html.includes('&#34;quote&#34; &#38; &#60;b&#62;'));
    const bigOf = async o => { kv.set('ghpage', JSON.stringify({ ...FX, ts: now, overall: o, red: o === 'r' ? FX.red : [] })); return (await (await g('/api/log/health', { headers: PK })).text()); };
    const hg = await bigOf('g'), hy = await bigOf('y'), hn = await bigOf('n');
    ok('#1069 health page: big word per overall (g, y = all fine; n = no data yet); no red list when nothing is red', hg.includes('הכל תקין') && !hg.includes('יש בעיות') && hy.includes('הכל תקין') && hn.includes('אין נתונים עדיין') && !hg.includes('מתקן'));
    ok('#1069 health: other methods = 405', (await g('/api/log/health', { method: 'DELETE', headers: PK })).status === 405);
    // screenshots (fixture data only, no server needed: the page is a single html string)
    { const { chromium } = require('playwright'), fs = require('fs'); kv.set('ghpage', JSON.stringify({ ...FX, ts: now - 5 * 6e4 }));
      const page = await (await g('/api/log/health', { headers: PK })).text(), b = await chromium.launch(); fs.mkdirSync(L.TMP, { recursive: true });
      for (const [nm, w, h] of [['phone', 390, 844], ['desktop', 1366, 768]]) { const c = await b.newContext({ viewport: { width: w, height: h } }), p = await c.newPage(); await p.setContent(page);
        const v = await p.evaluate(() => ({ over: document.documentElement.scrollWidth - document.documentElement.clientWidth, dir: document.documentElement.dir, mw: document.querySelector('main').getBoundingClientRect().width, fs: parseFloat(getComputedStyle(document.body).fontSize) }));
        await p.screenshot({ path: path.join(L.TMP, 'health-' + nm + '.png') }); await c.close();
        ok('#1069 health page ' + w + 'x' + h + ': rtl, readable font, centered column <= 640, no sideways scroll', v.over <= 0 && v.dir === 'rtl' && v.fs >= 16 && v.mw <= 640, JSON.stringify(v)); }
      await b.close(); } }
  // #4886 the hourly evlog prune (DELETE old rows + the screenshot prune 'FROM evlog WHERE ns>0') runs at most once an hour across ALL isolates:
  // the last-prune time lives in the database (meta row), not only in one isolate's variable. Two fresh isolates = two fresh imports of the bundle.
  { const { DatabaseSync } = require('node:sqlite'), db = new DatabaseSync(':memory:'), seen = [];
    const st = sql => { let a = []; seen.push(sql); return { bind(...x) { a = x; return this; }, async run() { db.prepare(sql).run(...a); return {}; }, async all() { return { results: db.prepare(sql).all(...a) }; }, async first() { return db.prepare(sql).get(...a) || null; } }; };
    const ED = { ...env, DB: { prepare: st, exec: async x => { db.exec(x); } } }, url = path.join(L.ROOT, 'cf', 'dist', '_worker.js');
    const iso = async n => (await import(require('url').pathToFileURL(url).href + '?iso4886=' + n)).default;
    const prunes = () => seen.filter(s => /FROM evlog WHERE ns>0/.test(s)).length;
    const post = w => w.fetch(new Request('https://oren.test/api/log', { method: 'POST', headers: O, body: JSON.stringify({ fam: id, sid: 'abcd1234', tz: 0, ev: [{ i: 1, t: Date.now(), k: 'tap' }] }) }), ED);
    const w1 = await iso(1), w2 = await iso(2), w3 = await iso(3);
    const r1 = await post(w1); const p1 = prunes(); const r2 = await post(w2); const p2 = prunes(); await post(w3); const p3 = prunes();
    ok('#4886 the first isolate stores its batch and prunes once', r1.status === 200 && p1 === 1, r1.status + ' prunes=' + p1);
    ok('#4886 two more fresh isolates within the hour do not prune again (the slot is in the database)', r2.status === 200 && p2 === 1 && p3 === 1, 'prunes=' + p2 + ',' + p3);
    db.prepare("UPDATE meta SET v=? WHERE k='evprune'").run(String(Date.now() - 37e5));
    await post(await iso(4)); ok('#4886 after an hour the next fresh isolate prunes again, once', prunes() === 2, 'prunes=' + prunes());
    await post(await iso(5)); ok('#4886 and another fresh isolate then waits for the next hour', prunes() === 2, 'prunes=' + prunes()); }
  L.finish('worker', res);
})().catch(e => { console.log('FAIL crashed — ' + e.stack); console.log('RESULT worker 0 1'); process.exitCode = 1; });
