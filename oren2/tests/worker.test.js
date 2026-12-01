// The Cloudflare worker bundle (cf/dist/_worker.js): page, icons, manifest and the family save API, with a fake KV.
const L = require('./lib');
const path = require('path');
(async () => {
  const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
  const m = await import(require('url').pathToFileURL(path.join(L.ROOT, 'cf', 'dist', '_worker.js')).href);
  const kv = new Map(); const env = { DIAG_KEY: 'sekret', SAVES: { get: async k => kv.get(k) || null, put: async (k, v) => { kv.set(k, v); }, delete: async k => { kv.delete(k); }, list: async o => ({ keys: [...kv.keys()].filter(k => k.startsWith(o.prefix)).map(name => ({ name })) }) } };
  const f = (u, o) => m.default.fetch(new Request('https://oren.test' + u, o), env);
  const id = 'ab'.repeat(16);
  const home = await f('/'); const html = await home.text();
  ok('home page served as html', home.status === 200 && /text\/html/.test(home.headers.get('content-type')) && html.includes('window.OREN'));
  const ic = await f('/icon-192.png'); ok('icon served as png', ic.status === 200 && ic.headers.get('content-type') === 'image/png' && (await ic.arrayBuffer()).byteLength > 500);
  const mf = await f('/manifest.webmanifest'); ok('manifest served', mf.status === 200 && JSON.parse(await mf.text()).start_url === '/');
  ok('unknown path is 404', (await f('/nope')).status === 404);
  ok('bad family id rejected', (await f('/api/save/xyz')).status === 400);
  ok('missing save is 404', (await f('/api/save/' + id)).status === 404);
  const put = await f('/api/save/' + id, { method: 'PUT', body: JSON.stringify({ v: 4, gems: 7 }) });
  ok('save stored', put.status === 200 && JSON.parse(kv.get(id)).gems === 7);
  const get = await f('/api/save/' + id); ok('save read back', get.status === 200 && (await get.json()).gems === 7 && get.headers.get('cache-control') === 'no-store');
  ok('non-game json rejected', (await f('/api/save/' + id, { method: 'PUT', body: '{"hello":1}' })).status === 400);
  ok('oversized save rejected', (await f('/api/save/' + id, { method: 'PUT', body: JSON.stringify({ v: 4, x: 'a'.repeat(310000) }) })).status === 413);
  ok('other methods rejected', (await f('/api/save/' + id, { method: 'POST' })).status === 405);
  // live smoke check (#150): DELETE removes only a save marked smoke; a real family save can never be deleted
  ok('DELETE refuses a real family save', (await f('/api/save/' + id, { method: 'DELETE' })).status === 403 && JSON.parse(kv.get(id)).gems === 7);
  { const sid = '5e'.repeat(16); await f('/api/save/' + sid, { method: 'PUT', body: JSON.stringify({ v: 4, smoke: '1' }) });
    ok('DELETE removes a smoke save', (await f('/api/save/' + sid, { method: 'DELETE' })).status === 200 && !kv.has(sid) && (await f('/api/save/' + sid)).status === 404); }
  // #129: a failing store write says why (not a crash), and sync diagnostics are kept for the orchestrator
  { const p0 = env.SAVES.put; env.SAVES.put = async () => { throw new Error('KV put() limit exceeded for the day'); };
    const r = await f('/api/save/' + id, { method: 'PUT', body: JSON.stringify({ v: 4, gems: 8 }) }); const j = await r.json();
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
  // Google voice: cache, game voice default, pregen (fake Google)
  env.GOOGLE_TTS_KEY = 'k'; const calls = []; const realFetch = globalThis.fetch;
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
  ok('pregen skips cached and creates new', pg.status === 200 && pj.res.join() === 'hit,new,new,empty' && calls.length === 4, JSON.stringify(pj));
  ok('pregen: one KV write per new sentence, month and day counters once', writes() - n0 === 2 && +kv.get('ttsuse:' + new Date().toISOString().slice(0, 7)) === 'שָׁלוֹם'.length + 1 + 'אַחַת'.length + 'שְׁתַּיִם'.length);
  const a3 = await f('/api/tts?t=' + encodeURIComponent('שְׁתַּיִם') + '&v=he-IL-Chirp3-HD-Kore&r=0.9');
  ok('pregen sentence served from cache with the client key', a3.status === 200 && calls.length === 4);
  ok('pregen rejects >15 texts / GET / bad json', (await f('/api/tts/pregen', { method: 'POST', body: JSON.stringify({ texts: Array(16).fill('a') }) })).status === 400 && (await f('/api/tts/pregen')).status === 405 && (await f('/api/tts/pregen', { method: 'POST', body: 'x' })).status === 400);
  // English voices (Chirp3-HD en-US) and the "download all voices" cache-only fetch
  const ae = await f('/api/tts?t=cat&v=en-US-Chirp3-HD-Kore&r=0.85');
  ok('en-US Chirp3-HD voice accepted, sent as en-US', ae.status === 200 && calls.at(-1).voice.languageCode === 'en-US' && calls.at(-1).audioConfig.speakingRate === 0.85);
  ok('other English voices rejected', (await f('/api/tts?t=cat&v=en-GB-Chirp3-HD-Kore')).status === 400 && (await f('/api/tts?t=cat&v=en-US-Wavenet-A')).status === 400);
  const en = await f('/api/tts/en'); const enh = await en.text();
  ok('English listening page', en.status === 200 && /text\/html/.test(en.headers.get('content-type')) && enh.includes('en-US-Chirp3-HD-') && enh.includes('"Kore","Leda"') && enh.includes('r=0.85') && enh.includes('width:100%'));
  const nc = calls.length; const co = await f('/api/tts?t=' + encodeURIComponent('לֹא קַיָּם') + '&r=0.9', { headers: { 'x-cache-only': '1' } });
  ok('cache-only request never creates a sentence', co.status === 404 && calls.length === nc);
  // full sentence list for the offline download: URLs exactly as the game builds them
  ok('list stored', (await (await f('/api/tts/list', { method: 'POST', body: JSON.stringify(['שָׁלוֹם', 'שָׁלוֹם', ' אַחַת ']) })).json()).n === 2);
  const lu = (await (await f('/api/tts/list')).json()).urls;
  ok('list gives the game URLs with the audio version', lu.length === 2 && lu[0] === '/api/tts?t=' + encodeURIComponent('שָׁלוֹם') + '&v=he-IL-Chirp3-HD-Kore&r=0.9&k=1');
  // English game voice (Despina 0.85): pregen and the download list take {t,v,r} items; the cache key matches the client URL
  const EN = { t: 'A. apple', v: 'en-US-Chirp3-HD-Despina', r: 0.85 };
  const pe = await (await f('/api/tts/pregen', { method: 'POST', body: JSON.stringify({ texts: [EN, { t: 'x', v: 'evil' }] }) })).json();
  ok('pregen makes an English item in its voice', pe.res.join() === 'new,bad voice' && calls.at(-1).voice.name === EN.v && calls.at(-1).voice.languageCode === 'en-US' && calls.at(-1).audioConfig.speakingRate === 0.85, JSON.stringify(pe));
  const enUrl = '/api/tts?t=' + encodeURIComponent('A. apple') + '&v=en-US-Chirp3-HD-Despina&r=0.85'; const enK = enUrl + '&k=1';
  const ce = calls.length; ok('English pregen sentence served from cache with the client URL', (await f(enUrl)).status === 200 && calls.length === ce);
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
  ok('page load schedules background work', (await fc('/')) === 1);
  let q = await qs();
  ok('batch: at most 5 new, cached ones skipped free', calls.length - c0 === 5 && q.left === 4 && q.doneToday === 5, JSON.stringify(q));
  ok('batch: KV writes = new sentences + queue + month counter + day counter', puts === 8, 'puts ' + puts);
  c0 = calls.length; now += 5000; await fc('/api/save/' + id);
  ok('no new batch within the gap', calls.length === c0);
  now += 31000; await fc('/api/save/' + id); q = await qs();
  ok('next batch on a save call finishes the queue (en item made in its voice)', q.left === 0 && q.doneToday === 9 && calls.some(b => b.input.text === 'dog' && b.voice.name === 'en-US-Chirp3-HD-Leda'), JSON.stringify(q));
  now += 31000; c0 = calls.length; puts = 0; await fc('/'); ok('empty queue: no Google call, no write', calls.length === c0 && puts === 0);
  ok('unrelated paths do not schedule work', (await fc('/manifest.webmanifest')) === 0 && (await fc('/api/tts/status')) === 0);
  const st = JSON.parse(kv.get('ttsq')); st.n = 298; kv.set('ttsq', JSON.stringify(st));
  await f('/api/tts/queue', { method: 'POST', body: JSON.stringify(Array.from({ length: 6 }, (_, i) => 'עוֹד ' + i)) });
  now += 31000; c0 = calls.length; await fc('/'); q = await qs();
  ok('daily budget (300) respected', calls.length - c0 === 2 && q.doneToday === 300 && q.left === 4, JSON.stringify(q));
  now += 31000; c0 = calls.length; await fc('/'); ok('over budget: nothing more today', calls.length === c0);
  // daily KV write budget (#68): TTS writes stop at the budget, family saves never do
  const DK = 'ttsday:' + new Date().toISOString().slice(0, 10);
  // #36: the background (queue, pregen) leaves the last 100 of the day to the game, so a sentence the kid meets is still made
  kv.set(DK, '499'); { const st2 = JSON.parse(kv.get('ttsq')); st2.n = 0; kv.set('ttsq', JSON.stringify(st2)); }
  await f('/api/tts/queue', { method: 'POST', body: JSON.stringify(['תַּקְצִיב א', 'תַּקְצִיב ב', 'תַּקְצִיב ג']) });
  now += 31000; c0 = calls.length; await fc('/');
  ok('queue batch stops 100 before the daily budget (1 left = 1 sentence)', calls.length - c0 === 1 && kv.get(DK) === '500', calls.length - c0 + ' ' + kv.get(DK));
  now += 31000; c0 = calls.length; await fc('/'); ok('background share used: queue makes nothing more', calls.length === c0);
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
  ok('fix: 3 KV writes (dictionary + audio + day counter)', puts === 3, 'puts ' + puts);
  const c1 = calls.length; const a4 = await f(u1);
  ok('fix: game URL now plays the fixed audio from cache', calls.length === c1 && Buffer.from(await a4.arrayBuffer()).toString() === 'MP3' + want);
  puts = 0; await f('/api/tts/fix', { method: 'POST', body: JSON.stringify({ t: S1, words: { 'עשרות': 'עֲשָׂרוֹת' } }) });
  ok('fix: same words again does not rewrite the dictionary', puts === 2, 'puts ' + puts);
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
  const v0 = (await (await f('/api/tts/status')).json()).ver; const vb = await (await f('/api/tts/ver', { method: 'POST' })).json();
  ok('status gives the audio version; POST /api/tts/ver bumps it', v0 === 1 && vb.ver === 2 && (await (await f('/api/tts/status')).json()).ver === 2 && kv.get('ttsver') === '2');
  const ck = calls.length; ok('k= is ignored by the cache key', (await f('/api/tts?t=' + encodeURIComponent('כמה עשרות?') + '&r=0.9&k=2')).status === 200 && calls.length === ck);
  // daily budget (#68): pregen and new single sentences stop at the budget; cached audio and saves keep working
  kv.set(DK, '498'); const cb = calls.length;
  const pb = await (await f('/api/tts/pregen', { method: 'POST', body: JSON.stringify({ texts: ['בּוּדְגֶט 1', 'בּוּדְגֶט 2', 'בּוּדְגֶט 3'] }) })).json();
  ok('pregen: stops 100 before the daily budget (the game keeps its share)', pb.res.join() === 'new,new,budget' && calls.length - cb === 2 && kv.get(DK) === '500', JSON.stringify(pb) + ' ' + kv.get(DK));
  kv.set(DK, '600');
  const nb = await f('/api/tts?t=' + encodeURIComponent('משפט חדש לגמרי') + '&r=0.9'); const nbj = await nb.json().catch(() => null);
  ok('single new sentence: 429 with a clear message, no Google call', nb.status === 429 && nbj && /daily voice budget used, retry tomorrow/.test(nbj.error) && calls.length - cb === 2, nb.status + ' ' + JSON.stringify(nbj));
  ok('cached sentence still served over the budget', (await f('/api/tts?t=' + encodeURIComponent('בּוּדְגֶט 1') + '&r=0.9')).status === 200 && calls.length - cb === 2);
  const sv = await f('/api/save/' + id, { method: 'PUT', body: JSON.stringify({ v: 4, gems: 9 }) });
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
  const realPut = env.SAVES.put; env.SAVES.put = async () => { throw new Error('KV put() limit exceeded for the day.'); };
  const fl = await f('/api/tts/fix', { method: 'POST', body: JSON.stringify({ t: S1, words: { 'עשרות': 'עֲשָׂרוֹתא' } }) }); const flj = await fl.json().catch(() => null);
  ok('fix: a failing KV write gives JSON 503 with the reason', fl.status === 503 && flj && flj.ok === false && /limit/.test(flj.why), fl.status + ' ' + JSON.stringify(flj));
  const vl = await f('/api/tts/ver', { method: 'POST' }); const vlj = await vl.json().catch(() => null);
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
  // #885 owner console in the Claude chat: /mcp + OAuth (email code), one-time card code, sort/collapse (fake D1 + fake mail API)
  { const { DatabaseSync } = require('node:sqlite'); const sq = new DatabaseSync(':memory:');
    const st = sql => { let a = []; return { bind(...x) { a = x; return this; }, async run() { const r = sq.prepare(sql).run(...a); return { meta: { last_row_id: Number(r.lastInsertRowid), changes: r.changes } }; }, async all() { return { results: sq.prepare(sql).all(...a) }; }, async first() { return sq.prepare(sql).get(...a) || null; } }; };
    const cenv = { DB: { prepare: st, exec: async q => { sq.exec(q); } }, CONSOLE_SIGN_KEY: 'sign-1', CONSOLE_OWNER_EMAIL: 'owner@secret.example', CONSOLE_MAIL_KEY: 'mailkey-secret' };
    const mails = []; let mailOk = true; const keepFetch = globalThis.fetch;
    globalThis.fetch = async (u, o) => { mails.push({ u: String(u), o }); return new Response('{}', { status: mailOk ? 200 : 500 }); };
    const w = (u, o, e) => m.default.fetch(new Request('https://oren.test' + u, o), e || cenv);
    const form = o => ({ method: 'POST', headers: { 'content-type': 'application/x-www-form-urlencoded' }, body: new URLSearchParams(o).toString() });
    const b64u = b => Buffer.from(b).toString('base64').replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
    const verifier = 'v'.repeat(50), challenge = b64u(require('crypto').createHash('sha256').update(verifier).digest());
    const lastCode = () => /: (\d{6})/.exec(JSON.parse(mails[mails.length - 1].o.body).subject)[1];
    const RU = 'https://claude.ai/api/mcp/auth_callback';
    const mcp = (tok, method, params, e) => w('/mcp', { method: 'POST', headers: { 'content-type': 'application/json', ...(tok ? { authorization: 'Bearer ' + tok } : {}) }, body: JSON.stringify({ jsonrpc: '2.0', id: 1, method, params }) }, e);
    // metadata + 401 with WWW-Authenticate
    const pr = await (await w('/.well-known/oauth-protected-resource')).json(), as = await (await w('/.well-known/oauth-authorization-server')).json();
    ok('console oauth: metadata (protected resource, S256, registration)', pr.resource === 'https://oren.test/mcp' && as.code_challenge_methods_supported[0] === 'S256' && !!as.registration_endpoint && !!as.token_endpoint);
    const r401 = await mcp(null, 'ping'); ok('console /mcp: no token -> 401 with WWW-Authenticate', r401.status === 401 && /resource_metadata=/.test(r401.headers.get('www-authenticate')));
    ok('console /mcp: bad token -> 401', (await mcp('nope', 'ping')).status === 401);
    ok('console /mcp: no CONSOLE_SIGN_KEY -> 401, authorize off', (await mcp('x', 'ping', {}, { ...cenv, CONSOLE_SIGN_KEY: undefined })).status === 401 && (await w('/oauth/register', { method: 'POST', body: '{}' }, { ...cenv, CONSOLE_SIGN_KEY: undefined })).status === 503);
    // registration + authorize page: one button, no address field
    ok('console oauth: registration refuses a bad redirect', (await w('/oauth/register', { method: 'POST', body: JSON.stringify({ redirect_uris: ['http://evil.example/cb'] }) })).status === 400);
    const cl = await (await w('/oauth/register', { method: 'POST', body: JSON.stringify({ redirect_uris: [RU] }) })).json();
    const authz = async () => { const p = await (await w('/oauth/authorize?' + new URLSearchParams({ response_type: 'code', client_id: cl.client_id, redirect_uri: RU, code_challenge: challenge, code_challenge_method: 'S256', state: 'st1' }))).text(); return /name="txn" value="(\w+)"/.exec(p); };
    { const p = await (await w('/oauth/authorize?' + new URLSearchParams({ response_type: 'code', client_id: cl.client_id, redirect_uri: RU, code_challenge: challenge, code_challenge_method: 'S256' }))).text();
      ok('console oauth: authorize page = one button "שלח לי קוד", no address field, no address', /שלח לי קוד/.test(p) && !/type="(email|text)"/.test(p) && !/<input(?![^>]*hidden)/.test(p) && !p.includes('secret.example')); }
    ok('console oauth: unknown redirect_uri refused', (await w('/oauth/authorize?' + new URLSearchParams({ response_type: 'code', client_id: cl.client_id, redirect_uri: 'https://evil.example/', code_challenge: challenge, code_challenge_method: 'S256' }))).status === 400);
    const send = async txn => w('/oauth/authorize', form({ txn, step: 'send' })), check = (txn, code) => w('/oauth/authorize', form({ txn, step: 'check', code }));
    // wrong code, then the 6th attempt with the right one
    { const txn = (await authz())[1]; const s = await send(txn); const bodyS = await s.text();
      ok('console oauth: code mailed to the secret address via the mail API; never shown', mails.length === 1 && /api\.resend\.com/.test(mails[0].u) && JSON.parse(mails[0].o.body).to[0] === 'owner@secret.example' && mails[0].o.headers.authorization === 'Bearer mailkey-secret' && !bodyS.includes('secret.example') && !bodyS.includes(lastCode()));
      ok('console oauth: the code is stored hashed only', !JSON.stringify(sq.prepare('SELECT * FROM con_txn').all()).includes(lastCode()));
      const good = lastCode(), bad = good === '000000' ? '111111' : '000000';
      for (let i = 0; i < 5; i++) await check(txn, bad);
      const six = await check(txn, good); ok('console oauth: the 6th attempt is refused even with the right code', six.status === 403 && sq.prepare('SELECT used FROM con_txn WHERE id=?').get(txn).used === 0); }
    // expired code
    { const txn = (await authz())[1]; await send(txn); sq.prepare('UPDATE con_txn SET code_exp=? WHERE id=?').run(Date.now() - 1, txn);
      ok('console oauth: an expired code is refused', (await check(txn, lastCode())).status === 403); }
    // good login: code -> redirect with auth code -> token (PKCE)
    mails.length = 0; sq.exec('DELETE FROM con_mail');
    const txn = (await authz())[1]; await send(txn);
    const wrong = await check(txn, lastCode() === '123456' ? '654321' : '123456'); ok('console oauth: wrong code -> error page, no redirect', wrong.status === 200 && /קוד שגוי/.test(await wrong.text()));
    const good = await check(txn, lastCode()); const loc = new URL(good.headers.get('location') || 'https://x.test/');
    ok('console oauth: right code redirects to the registered uri with code + state', good.status === 302 && loc.origin + loc.pathname === RU && loc.searchParams.get('state') === 'st1' && !!loc.searchParams.get('code'));
    ok('console oauth: a used code cannot be used again', (await check(txn, lastCode())).status === 400);
    const tk = o => w('/oauth/token', form({ client_id: cl.client_id, redirect_uri: RU, ...o }));
    ok('console oauth: token refuses a wrong PKCE verifier', (await tk({ grant_type: 'authorization_code', code: loc.searchParams.get('code'), code_verifier: 'w'.repeat(50) })).status === 400);
    ok('console oauth: ...and the auth code is burnt by that try', (await tk({ grant_type: 'authorization_code', code: loc.searchParams.get('code'), code_verifier: verifier })).status === 400);
    const t2 = (await authz())[1]; await send(t2); const l2 = new URL((await check(t2, lastCode())).headers.get('location'));
    const tok = await (await tk({ grant_type: 'authorization_code', code: l2.searchParams.get('code'), code_verifier: verifier })).json();
    ok('console oauth: token issued (30 days), only hashes in D1', !!tok.access_token && tok.expires_in === 30 * 86400 && !JSON.stringify(sq.prepare('SELECT * FROM con_tokens').all()).includes(tok.access_token));
    ok('console /mcp: valid token -> initialize + ping', (await (await mcp(tok.access_token, 'initialize', {})).json()).result.serverInfo.name === 'oren-console' && (await mcp(tok.access_token, 'ping')).status === 200);
    const rf = await (await tk({ grant_type: 'refresh_token', refresh_token: tok.refresh_token })).json();
    ok('console oauth: refresh gives a new token, the old refresh token is dead', !!rf.access_token && (await tk({ grant_type: 'refresh_token', refresh_token: tok.refresh_token })).status === 400);
    sq.prepare('UPDATE con_tokens SET exp=? WHERE kind=?').run(Date.now() - 1, 'access'); ok('console /mcp: an expired token -> 401', (await mcp(rf.access_token, 'ping')).status === 401);
    sq.exec('DELETE FROM con_tokens'); const t3 = (await authz())[1]; await send(t3); const l3 = new URL((await check(t3, lastCode())).headers.get('location'));
    const T = (await (await tk({ grant_type: 'authorization_code', code: l3.searchParams.get('code'), code_verifier: verifier })).json()).access_token;
    ok('console oauth: a new CONSOLE_SIGN_KEY revokes every token', (await mcp(T, 'ping')).status === 200 && (await mcp(T, 'ping', {}, { ...cenv, CONSOLE_SIGN_KEY: 'sign-2' })).status === 401);
    // code-request limit: 5 per hour
    { sq.exec('DELETE FROM con_mail'); let st6; for (let i = 0; i < 6; i++) st6 = (await send((await authz())[1])).status; ok('console oauth: at most 5 code requests per hour (the 6th -> 429)', st6 === 429 && sq.prepare('SELECT COUNT(*) n FROM con_mail').get().n === 5);
      sq.exec('DELETE FROM con_mail'); mailOk = false; ok('console oauth: mail API failure -> an error page, nothing leaked', (await send((await authz())[1])).status === 502); mailOk = true; }
    // ----- the card + tools -----
    const call = async (name, args, tok0) => (await (await mcp(tok0 || T, 'tools/call', { name, arguments: args })).json()).result;
    const now = Date.now(), H = 36e5;
    const push = (repo, key, o) => sq.prepare('INSERT INTO questions(repo,key,project,issue,gates,text_he,options,recommended,asked_at) VALUES(?,?,?,?,?,?,?,?,?)').run(repo, key, o.project, o.issue || null, JSON.stringify(o.gates || []), o.text || 'שאלה ' + key, JSON.stringify(o.options || ['כן', 'לא']), o.rec === undefined ? 'כן' : o.rec, o.at);
    push('igalgerman/a', 'old', { project: 'game', at: now - 5 * H }); push('igalgerman/a', 'new', { project: 'game', at: now - 1 * H });
    push('igalgerman/a', 'gate2', { project: 'game', at: now - 2 * H, gates: [1, 2] }); push('igalgerman/a', 'gate1', { project: 'game', at: now - 9 * H, gates: [1] });
    push('igalgerman/c', 'p3', { project: 'learn', at: now - 3 * H, options: [], rec: null });
    const tl = (await (await mcp(T, 'tools/list')).json()).result.tools, vis = n => tl.find(t => t.name === n)._meta.ui.visibility;
    ok('console tools: answer_question is app-only, never offered to the model; show_questions is for both', vis('answer_question').join() === 'app' && vis('refresh_questions').join() === 'app' && vis('show_questions').includes('model') && tl.filter(t => t._meta.ui.visibility.includes('model')).map(t => t.name).join() === 'show_questions,show_topics,propose_task,message_inspector');
    const sh = await call('show_questions', {});
    const order = sh.structuredContent.questions.map(q => q.key);
    ok('console card: count in the title and text fallback "מחכה לך (5)"', sh.content[0].text === 'מחכה לך (5)' && sh.structuredContent.count === 5);
    // #977: the 30 s auto-refresh redraws the list; a half-typed free answer survives it (and keeps the cursor), a drawn-away question drops its draft
    {
      const src = require('fs').readFileSync(path.join(L.ROOT, 'cf', 'tools', 'console_part.js'), 'utf8');
      const fn = /function saveDrafts[\s\S]*?\nfunction restoreDrafts[^\n]*/.exec(src)[0];
      const { saveDrafts, restoreDrafts } = new Function(fn + '; return { saveDrafts, restoreDrafts };')();
      const mk = (k, value) => { const t = { value, focused: false, focus() { this.focused = true; }, setSelectionRange(a, b) { this.sel = [a, b]; } }; t.closest = () => ({ dataset: { k } }); return t; };
      const list = ts => ({ querySelectorAll: () => ts });
      const d = saveDrafts(list([mk('r|a', 'חצי תשובה'), mk('r|b', '')]));
      ok('console card: a half-typed free answer is saved before the redraw, an empty box is not', JSON.stringify(d) === '{"r|a":"חצי תשובה"}');
      const fresh = [mk('r|a', ''), mk('r|c', '')]; restoreDrafts(list(fresh), d, 'r|a');
      ok('console card: after the redraw the text is back, the box has the focus and the cursor at its end', fresh[0].value === 'חצי תשובה' && fresh[0].focused && fresh[0].sel[0] === 9 && fresh[1].value === '' && !fresh[1].focused);
      ok('console card: draw() saves and restores the drafts around the rebuild', /dr=saveDrafts\(L\);L\.innerHTML=''/.test(src) && /restoreDrafts\(L,dr,fk\);\}/.test(src));
    }
    const srt = (await import('data:text/javascript,' + encodeURIComponent('export default ' + /function conSortCollapse[\s\S]*?(?=\nfunction conRows)/.exec(require('fs').readFileSync(path.join(L.ROOT, 'cf', 'tools', 'console_part.js'), 'utf8'))[0]))).default;
    const sv = srt(sh.structuredContent.questions, now); const keys = a => a.map(q => q.key).join();
    ok('console sort: most gated first, then oldest (one pure function)', keys(sv.open) === 'gate2,gate1,old,p3,new', keys(sv.open));
    ok('console sort: grouped by project with a count per group, project list for the filter', sv.groups.length === 2 && sv.groups[0].project === 'game' && sv.groups[0].count === 4 && sv.groups[1].project === 'learn' && sv.projects.join() === 'game,learn');
    push('igalgerman/d', 'z', { project: 'third', at: now }); ok('console projects: a third project appears with no code change', (await call('show_questions', {})).structuredContent.questions.some(q => q.project === 'third'));
    ok('console sort: answered collapses to one line and leaves the count', (() => { const a = sh.structuredContent.questions.map(q => q.key === 'old' ? { ...q, answer: 'כן', answered_at: now, via: 'x' } : q); const x = srt(a, now); return x.count === 4 && x.answered[0].line === '✓ נענה: כן' && !x.open.some(q => q.key === 'old'); })());
    ok('console card: a long-answered question drops off the card', srt([{ repo: 'r', key: 'k', answered_at: now - 3 * 864e5, answer: 'a', gates: [] }], now).answered.length === 0);
    // one-time codes
    const rr = async () => (await (await mcp(T, 'resources/read', { uri: 'ui://console/questions.html' })).json()).result.contents[0];
    const c1 = await rr(), c2 = await rr(); const code1 = /__CODE__="([0-9a-f]{48})"/.exec(c1.text)[1], code2 = /__CODE__="([0-9a-f]{48})"/.exec(c2.text)[1];
    ok('console card: ui:// resource, RTL Hebrew, fresh code on every render', c1.mimeType === 'text/html;profile=mcp-app' && /dir="rtl"/.test(c1.text) && /מחכה לך/.test(c1.text) && code1 !== code2 && /viewport/.test(c1.text) && /overflow-x:hidden/.test(c1.text));
    ok('console card: ⭐ מומלץ, details fold, free-text only without options are in the card script', /⭐ מומלץ/.test(c1.text) && /פרטים נוספים/.test(c1.text) && /textarea/.test(c1.text) && /setInterval\(/.test(c1.text) && /30000/.test(c1.text));
    const wire = [JSON.stringify(tl), JSON.stringify(sh), JSON.stringify(await call('refresh_questions', {})), JSON.stringify(await (await mcp(T, 'tools/list')).json())];
    ok('console code: the card code is in no tool text, structuredContent or tools/list', wire.every(x => !x.includes(code1) && !x.includes(code2)));
    const ans = (code, o) => call('answer_question', { repo: 'igalgerman/a', key: 'new', answer: 'כן', code, ...o });
    const cnt = () => sq.prepare('SELECT COUNT(*) n FROM questions WHERE answered_at IS NOT NULL').get().n;
    { const r1 = await ans(); ok('console answer: a missing code writes nothing, plain error', r1.isError && cnt() === 0 && !/[0-9a-f]{48}/.test(JSON.stringify({ c: r1.content, s: r1.structuredContent })));
      ok('console answer: a wrong code writes nothing', (await ans('f'.repeat(48))).isError && cnt() === 0);
      sq.prepare('UPDATE con_otc SET exp=? WHERE hash=(SELECT hash FROM con_otc LIMIT 1)').run(Date.now() - 1); const left = sq.prepare('SELECT COUNT(*) n FROM con_otc').get().n;
      ok('console answer: an expired code writes nothing', left >= 1 && (await (async () => { sq.exec('DELETE FROM con_otc'); return ans(code1); })()).isError && cnt() === 0); }
    const c3 = await rr(); const code3 = /__CODE__="(\w+)"/.exec(c3.text)[1];
    const bad = await ans(code3, { answer: 'אולי' }); ok('console answer: an answer outside the options writes nothing (and burns the code)', bad.isError && cnt() === 0);
    const c4 = /__CODE__="(\w+)"/.exec((await rr()).text)[1];
    const g1 = await ans(c4); ok('console answer: a valid call writes via=chat-card, first wins', !g1.isError && JSON.stringify(sq.prepare("SELECT answer,via FROM questions WHERE key='new'").get()) === '{"answer":"כן","via":"chat-card"}');
    ok('console answer: returns a fresh code to the card only (_meta), not in text or structuredContent', /^[0-9a-f]{48}$/.test(g1._meta.code) && !JSON.stringify([g1.content, g1.structuredContent]).includes(g1._meta.code));
    const g2 = await ans(g1._meta.code, { answer: 'לא' }); ok('console answer: a second answer gets "כבר נענה (via, time)" and the first stays', g2.isError && /^כבר נענה \(chat-card, /.test(g2.content[0].text) && sq.prepare("SELECT answer FROM questions WHERE key='new'").get().answer === 'כן' && !!g2._meta.code);
    ok('console answer: a used code cannot be replayed', (await ans(g1._meta.code, { key: 'old' })).isError && cnt() === 1);
    const fr = await ans(g2._meta.code, { repo: 'igalgerman/c', key: 'p3', answer: 'טקסט חופשי' }); ok('console answer: free text works when a question has no options', !fr.isError && sq.prepare("SELECT answer FROM questions WHERE key='p3'").get().answer === 'טקסט חופשי');
    // ----- #895 owner to-do list: endpoints, one card for questions + to-dos, tap, migration -----
    { const tenv = { ...cenv, CONSOLE_PUSH_KEY: 'pk', CONSOLE_READ_KEY: 'rk' };
      const td = (u, o, k, m) => w('/api/console/' + u, { method: m || 'POST', headers: { 'x-console-key': k === undefined ? 'pk' : k }, ...(o ? { body: JSON.stringify(o) } : {}) }, tenv);
      const row = (k, o) => ({ key: k, project: 'infra', repo: 'igalgerman/a', issue: 895, kind: 'step', title_he: 'סוד ' + k, steps_he: ['א', 'ב'], check: '', ...o });
      const n0 = (await call('show_questions', {})).structuredContent.count;
      ok('todo api: a push without the key / with the read key is forbidden', (await td('todo', row('t1'), '')).status === 403 && (await td('todo', row('t1'), 'rk')).status === 403 && (await td('todos', null, 'pk', 'GET')).status === 403);
      ok('todo api: more than 3 steps, a bad kind or a bad check is refused', (await td('todo', row('t1', { steps_he: ['1', '2', '3', '4'] }))).status === 400 && (await td('todo', row('t1', { kind: 'x' }))).status === 400 && (await td('todo', row('t1', { check: 'a b' }))).status === 400);
      ok('todo api: push creates, a second push updates the text and does not duplicate', (await (await td('todo', row('t1'))).json()).created === true && (await (await td('todo', row('t1', { title_he: 'חדש' }))).json()).created === false && sq.prepare("SELECT COUNT(*) n FROM todos WHERE key='t1'").get().n === 1 && sq.prepare("SELECT title_he t FROM todos WHERE key='t1'").get().t === 'חדש');
      await td('todo', row('t2', { repo: 'igalgerman/c', project: 'learn', check: 'secret:X' })); await td('todo', row('infra:igalgerman.a:s', { slug: 1 })); await td('todo', row('infra:igalgerman.c:s', { repo: 'igalgerman/c' }));
      ok('todo api: the same slug in two repos is two rows (keys unique across repos)', sq.prepare("SELECT COUNT(*) n FROM todos WHERE key LIKE '%:s'").get().n === 2);
      const lst = await (await td('todos', null, 'rk', 'GET')).json();
      ok('todo api: list with the read key; steps come back as an array; the reserved column "check" works', lst.todos.length === 4 && Array.isArray(lst.todos[0].steps_he) && lst.todos.some(x => x.check === 'secret:X'));
      const sh2 = await call('show_questions', {}), v2 = sh2.structuredContent;
      ok('todo card: N counts questions AND to-dos, the title says so', v2.count === n0 + 4 && sh2.content[0].text === 'מחכה לך (' + (n0 + 4) + ')', v2.count);
      const wr = await rr();
      ok('todo card: groups by project incl. to-dos, filter chips, steps list and ONE button "עשיתי" are in the card script', /עשיתי/.test(wr.text) && /class="st"/.test(wr.text) && /tap_todo/.test(wr.text) && /conFilter/.test(wr.text));
      const srt2 = (await import('data:text/javascript,' + encodeURIComponent('export default ' + /function conSortCollapse[\s\S]*?(?=\nfunction conTodoRows)/.exec(require('fs').readFileSync(path.join(L.ROOT, 'cf', 'tools', 'console_part.js'), 'utf8'))[0]))).default;
      const gr = srt2(v2.questions, Date.now()); ok('todo card: grouped by project with a count per group, to-dos next to questions', gr.groups.find(g => g.project === 'learn').items.some(q => q.todo) && gr.groups.find(g => g.project === 'infra').items.some(q => q.todo));
      ok('todo card: a done to-do collapses to one "✓ title" line and leaves the count', (() => { const a = v2.questions.map(q => q.key === 't1' ? { ...q, answered_at: Date.now(), answer: q.text_he } : q); const x = srt2(a, Date.now()); return x.count === gr.count - 1 && x.answered.some(l => l.line === '✓ חדש'); })());
      const tl2 = (await (await mcp(T, 'tools/list')).json()).result.tools;
      ok('todo tool: tap_todo is app-only, never offered to the model', tl2.find(t => t.name === 'tap_todo')._meta.ui.visibility.join() === 'app');
      const tap = async (key, repo, code) => call('tap_todo', { repo: repo || 'igalgerman/a', key, code: code || /__CODE__="(\w+)"/.exec((await rr()).text)[1] });
      const bt = await tap('t1', 'igalgerman/a', 'f'.repeat(48)); ok('todo tap: a wrong code writes nothing', bt.isError && sq.prepare("SELECT status s FROM todos WHERE key='t1'").get().s === 'open');
      const t1 = await tap('t1'); ok('todo tap: no check -> the owner confirms with one tap (done_by owner)', !t1.isError && JSON.stringify(sq.prepare("SELECT status,done_by FROM todos WHERE key='t1'").get()) === '{"status":"done","done_by":"owner"}');
      const t2 = await tap('t2', 'igalgerman/c'); ok('todo tap: with a check it stays open and waits for the check (tap_at set)', !t2.isError && t2.structuredContent.checking === true && sq.prepare("SELECT status,tap_at FROM todos WHERE key='t2'").get().status === 'open' && sq.prepare("SELECT tap_at t FROM todos WHERE key='t2'").get().t > 0);
      ok('todo tap: a closed item is a plain error, nothing reopened', (await tap('t1')).isError && sq.prepare("SELECT status s FROM todos WHERE key='t1'").get().s === 'done');
      ok('todo api: a done row is never reopened by a push', (await (await td('todo', row('t1', { title_he: 'שוב' }))).json()).created === false && sq.prepare("SELECT status s,title_he t FROM todos WHERE key='t1'").get().s === 'done' && sq.prepare("SELECT title_he t FROM todos WHERE key='t1'").get().t === 'חדש');
      ok('todo api: the check closes an item (done_by check), once', (await (await td('todo-done', { key: 't2', status: 'done', done_by: 'check' })).json()).changed === true && (await (await td('todo-done', { key: 't2', status: 'done', done_by: 'check' })).json()).changed === false && sq.prepare("SELECT done_by d FROM todos WHERE key='t2'").get().d === 'check');
      ok('todo api: a seeded-done row is created as done', (await td('todo', row('t3', { status: 'done', done_by: 'check' }))).status === 200 && sq.prepare("SELECT status s,done_by d FROM todos WHERE key='t3'").get().d === 'check');
      const fresh = new DatabaseSync(':memory:'); const mig = require('fs').readFileSync(path.join(L.ROOT, 'cf', 'migrations', '0004_todos.sql'), 'utf8'); fresh.exec('CREATE TABLE questions(repo,key,project);CREATE TABLE notices(repo,project);INSERT INTO questions VALUES(\'r\',\'k\',NULL)'); fresh.exec(mig); fresh.exec(mig);
      ok('todo migration 0004: runs twice, creates todos, old rows get the infra project', fresh.prepare("SELECT COUNT(*) n FROM sqlite_master WHERE name='todos'").get().n === 1 && fresh.prepare('SELECT project p FROM questions').get().p === 'infra'); }
    // ----- #971 a chat answer that did not come from his own tap shows on the card with undo + אשר (the safeguard) -----
    { const tenv = { ...cenv, CONSOLE_PUSH_KEY: 'pk', CONSOLE_READ_KEY: 'rk' };
      const pd = (o, k, m) => w('/api/console/pending', { method: m || 'POST', headers: { 'x-console-key': k === undefined ? 'pk' : k }, ...(o ? { body: JSON.stringify(o) } : {}) }, tenv);
      const prow = (k, o) => ({ repo: 'igalgerman/a', key: k, answer: 'כן', quote: 'הוא אמר כן', at: Date.now(), until: Date.now() + 6e5, state: 'pending', ...o });
      const nq = () => sq.prepare('SELECT COUNT(*) n FROM questions WHERE answered_at IS NOT NULL').get().n, q0 = nq();
      ok('pending api: no key, the read key or a bad body is refused', (await pd(prow('p1'), '')).status === 403 && (await pd(prow('p1'), 'rk')).status === 403 && (await pd(null, 'pk', 'GET')).status === 403
        && (await pd(prow('p1', { quote: '' }))).status === 400 && (await pd(prow('p1', { state: 'weird' }))).status === 400 && (await pd(prow('p1', { repo: 'bad repo' }))).status === 400);
      ok('pending api: a push creates the row, a second push of the same key is one row', (await pd(prow('p1'))).status === 200 && (await pd(prow('p1', { quote: 'שוב' }))).status === 200 && sq.prepare("SELECT COUNT(*) n FROM pending_answers WHERE key='p1'").get().n === 1);
      const lst = await (await pd(null, 'rk', 'GET')).json();
      ok('pending api: the read key lists the pending rows with their decision (none yet)', lst.pending.length === 1 && lst.pending[0].key === 'p1' && lst.pending[0].decision == null && lst.pending[0].repo === 'igalgerman/a');
      const sp1 = (await call('show_questions', {})).structuredContent; const wr1 = await rr();
      ok('pending card: the pending answer is in the card data (not counted as a question) and the card script shows "נרשמה תשובה", בטל and אשר',
        sp1.pending.length === 1 && sp1.pending[0].quote === 'שוב' && /נרשמה תשובה/.test(wr1.text) && /בטל/.test(wr1.text) && /אשר/.test(wr1.text) && /decide_answer/.test(wr1.text) && /דק/.test(wr1.text));
      const tl2 = (await (await mcp(T, 'tools/list')).json()).result.tools;
      ok('pending tool: decide_answer is app-only, never offered to the model', tl2.find(t => t.name === 'decide_answer')._meta.ui.visibility.join() === 'app' && !tl2.filter(t => t._meta.ui.visibility.includes('model')).some(t => t.name === 'decide_answer'));
      const code0 = async () => /__CODE__="([0-9a-f]{48})"/.exec((await rr()).text)[1];
      const dec = (code, o) => call('decide_answer', { repo: 'igalgerman/a', key: 'p1', decision: 'undo', code, ...o });
      const dcol = () => sq.prepare("SELECT decision d FROM pending_answers WHERE key='p1'").get().d;
      { const r1 = await dec(); ok('pending decide: a missing, wrong or used code writes nothing', r1.isError && dcol() == null && (await dec('f'.repeat(48))).isError && dcol() == null); }
      ok('pending decide: an unknown decision or row writes nothing', (await dec(await code0(), { decision: 'maybe' })).isError && dcol() == null && (await dec(await code0(), { key: 'nope' })).isError && dcol() == null);
      const d1 = await dec(await code0()); ok('pending decide: a valid tap stores the decision, returns a fresh code to the card only, never touches the questions', !d1.isError && dcol() === 'undo' && /^[0-9a-f]{48}$/.test(d1._meta.code) && !JSON.stringify([d1.content, d1.structuredContent]).includes(d1._meta.code) && nq() === q0);
      const d2 = await dec(d1._meta.code, { decision: 'approve' }); ok('pending decide: the first decision wins, a second is a plain error', d2.isError && dcol() === 'undo');
      ok('pending api: the watchdog sees the decision', (await (await pd(null, 'rk', 'GET')).json()).pending[0].decision === 'undo');
      ok('pending api: a state push (undone / final / closed) removes the row from the card and the list', (await pd({ repo: 'igalgerman/a', key: 'p1', state: 'undone' })).status === 200 && (await (await pd(null, 'rk', 'GET')).json()).pending.length === 0 && (await call('show_questions', {})).structuredContent.pending.length === 0);
      ok('pending decide: a row that is no longer pending takes no decision', (await dec(await code0(), { decision: 'approve' })).isError && dcol() === 'undo');
      ok('pending api: a closed row is never re-opened by a push', (await pd(prow('p1', { state: 'pending' }))).status === 200 && (await (await pd(null, 'rk', 'GET')).json()).pending.length === 0);
      await pd(prow('p2', { until: Date.now() - 2 * 36e5 })); ok('pending card: a row long past its 10 minutes (a dead watchdog) drops off the card', (await call('show_questions', {})).structuredContent.pending.length === 0);
      const fresh6 = new DatabaseSync(':memory:'), m6 = require('fs').readFileSync(path.join(L.ROOT, 'cf', 'migrations', '0006_pending_answers.sql'), 'utf8'); fresh6.exec(m6); fresh6.exec(m6);
      ok('pending migration 0006: runs twice, creates pending_answers', fresh6.prepare("SELECT COUNT(*) n FROM sqlite_master WHERE name='pending_answers'").get().n === 1); }
    ok('console /mcp: unknown tool and method are plain errors', (await (await mcp(T, 'tools/call', { name: 'x' })).json()).error.code === -32602 && (await (await mcp(T, 'nope')).json()).error.code === -32601);
    ok('console /api/mcp (#674) is untouched: a console token is not its token', (await w('/api/mcp', { method: 'POST', headers: { authorization: 'Bearer ' + T }, body: '{}' })).status === 401);
    { const sq2 = sq.prepare("SELECT COUNT(*) n FROM sqlite_master WHERE name LIKE 'con_%'").get().n; await cenv.DB.exec(require('fs').readFileSync(path.join(L.ROOT, 'cf', 'migrations', '0003_console_auth.sql'), 'utf8')); await cenv.DB.exec(require('fs').readFileSync(path.join(L.ROOT, 'cf', 'migrations', '0002_console.sql'), 'utf8')); ok('console schema: the migrations are idempotent', sq.prepare("SELECT COUNT(*) n FROM sqlite_master WHERE name LIKE 'con_%'").get().n === sq2); }
    // ----- #887 console messages: a draft, the owner's tap queues it, the watchdog delivers; never an answer -----
    { const menv = { ...cenv, CONSOLE_PUSH_KEY: 'pk', CONSOLE_READ_KEY: 'rk' };
      const api = (u, o, k) => w('/api/console/' + u, { method: o ? 'POST' : 'GET', headers: { 'x-console-key': k === undefined ? (o ? 'pk' : 'rk') : k }, ...(o ? { body: JSON.stringify(o) } : {}) }, menv);
      const row = id => sq.prepare('SELECT * FROM console_msgs WHERE id=?').get(id);
      const queued = () => sq.prepare("SELECT COUNT(*) n FROM console_msgs WHERE status NOT IN ('draft','dropped')").get().n;
      const mrr = async () => (await (await mcp(T, 'resources/read', { uri: 'ui://console/message.html' })).json()).result.contents[0];
      const mcode = async () => /__CODE__="([0-9a-f]{48})"/.exec((await mrr()).text)[1];
      const sub = async (id, o) => call('submit_message', { id, code: await mcode(), ...o });
      const tl3 = (await (await mcp(T, 'tools/list')).json()).result.tools, vis3 = n => tl3.find(t => t.name === n)._meta.ui.visibility.join();
      ok('msg tools: submit, drop and status are app-only; propose_task and message_inspector are for the model', ['submit_message', 'drop_message', 'message_status'].every(n => vis3(n) === 'app') && ['propose_task', 'message_inspector'].every(n => vis3(n).includes('model')));
      // no projects list yet: a draft cannot be submitted
      const p0 = await call('propose_task', { text_he: 'משימה ראשונה' }); const id0 = p0.structuredContent.id;
      ok('msg: propose writes a DRAFT only and answers "ככה הבנתי: ..."', !p0.isError && /^ככה הבנתי: משימה ראשונה/.test(p0.content[0].text) && row(id0).status === 'draft' && row(id0).kind === 'task' && queued() === 0);
      ok('msg: no projects list -> the draft cannot be submitted', (await sub(id0)).isError && row(id0).status === 'draft');
      const PL = { projects: [{ name: 'infra', repo: 'igalgerman/a' }, { name: 'fake2', repo: 'o/two' }] };
      ok('msg api: the projects list needs the push key, a bad repo is refused', (await api('projects', PL, 'rk')).status === 403 && (await api('projects', PL, '')).status === 403 && (await api('projects', { projects: [{ name: 'x', repo: 'bad' }] })).status === 400);
      ok('msg api: the push key stores the projects list', (await api('projects', PL)).status === 200 && sq.prepare('SELECT COUNT(*) n FROM console_projects').get().n === 2);
      const p1 = await call('propose_task', { text_he: 'לתקן את הכפתור', project: 'infra' }), id1 = p1.structuredContent.id;
      ok('msg: the row carries project and repo, the result lists the projects', row(id1).project === 'infra' && row(id1).repo === 'igalgerman/a' && p1.structuredContent.projects.join() === 'fake2,infra', JSON.stringify(p1.structuredContent));
      ok('msg code: no code in the tool result', !/[0-9a-f]{48}/.test(JSON.stringify(p1)));
      const mc = await mrr();
      ok('msg card: ui:// resource, RTL, [פתח] [תקן], the inspector line, data time, fresh code', mc.mimeType === 'text/html;profile=mcp-app' && /dir="rtl"/.test(mc.text) && /פתח/.test(mc.text) && /תקן/.test(mc.text) && /לא תשובה לשאלה/.test(mc.text) && /נתונים מ-/.test(mc.text) && /__CODE__="[0-9a-f]{48}"/.test(mc.text) && /ui\/notifications\/tool-result/.test(mc.text));
      // a model-only call can never queue or send
      for (const code of [undefined, 'f'.repeat(48), '']) await call('submit_message', { id: id1, ...(code === undefined ? {} : { code }) });
      await call('drop_message', { id: id1 });
      ok('msg: a missing or wrong code writes nothing (model-only calls cannot queue or drop)', row(id1).status === 'draft' && queued() === 0 && (await (await api('msgs')).json()).msgs.length === 0);
      for (const [u, o] of [['msg-sent', { id: id1 }], ['msg-issue', { id: id1, issue: 3, title: 't' }], ['msg-reply', { id: id1, reply: 'x' }]]) await api(u, o);
      ok('msg api: no key can queue, send, number or answer a draft', row(id1).status === 'draft' && row(id1).issue === null && row(id1).reply === null);
      const code1 = await mcode(), s1 = await call('submit_message', { id: id1, code: code1 });
      ok('msg: the card code queues the draft', !s1.isError && row(id1).status === 'queued' && queued() === 1);
      const p2 = await call('propose_task', { text_he: 'עוד משימה' }), id2 = p2.structuredContent.id;
      ok('msg: no project given -> the last used one', row(id2).project === 'infra' && row(id2).repo === 'igalgerman/a');
      ok('msg: a used code cannot be replayed', (await call('submit_message', { id: id2, code: code1 })).isError && row(id2).status === 'draft');
      const st2 = await call('message_status', { id: id2 });
      ok('msg status (app only): row + projects, fresh code only in _meta', st2.structuredContent.message.text_he === 'עוד משימה' && st2.structuredContent.projects.join() === 'fake2,infra' && /^[0-9a-f]{48}$/.test(st2._meta.code) && !JSON.stringify([st2.content, st2.structuredContent]).includes(st2._meta.code));
      ok('msg chips: the owner changes the project before "פתח"; project and repo follow', !(await sub(id2, { project: 'fake2' })).isError && row(id2).project === 'fake2' && row(id2).repo === 'o/two');
      const p3 = await call('propose_task', { text_he: 'לפרויקט שלא קיים', project: 'nope' }), id3 = p3.structuredContent.id;
      ok('msg: a draft with an unknown project says which ones exist and is never filed to a default', row(id3).project === 'nope' && row(id3).repo === '' && /fake2/.test(p3.content[0].text));
      ok('msg: a draft with an unknown project cannot be submitted', (await sub(id3)).isError && (await sub(id3, { project: 'also-nope' })).isError && row(id3).status === 'draft');
      ok('msg: "תקן" drops the draft; a dropped draft cannot be submitted', !(await call('drop_message', { id: id3, code: await mcode() })).isError && row(id3).status === 'dropped' && (await sub(id3, { project: 'infra' })).isError && row(id3).status === 'dropped');
      // delivery bookkeeping (the watchdog)
      const pend = (await (await api('msgs')).json()).msgs;
      ok('msg api: the pending list holds the queued rows (read key only)', pend.map(x => x.id).join() === id1 + ',' + id2 && pend[1].repo === 'o/two' && (await api('msgs', null, 'pk')).status === 403);
      await api('msg-sent', { id: id1 }); const at1 = row(id1).sent_at; await new Promise(r => setTimeout(r, 5)); await api('msg-sent', { id: id1 });
      ok('msg api: sent once, sent_at is not moved by a second call', row(id1).status === 'sent' && at1 > 0 && row(id1).sent_at === at1);
      ok('msg api: the read key cannot mark or reply', (await api('msg-sent', { id: id2 }, 'rk')).status === 403 && (await api('msg-reply', { id: id1, reply: 'x' }, 'rk')).status === 403);
      await api('msg-issue', { id: id1, issue: 42, title: 'כפתור' });
      ok('msg api: issue number and title written; the row leaves the pending list', row(id1).issue === 42 && row(id1).title === 'כפתור' && !(await (await api('msgs')).json()).msgs.some(x => x.id === id1));
      const i1 = await call('message_inspector', { text_he: 'מה המצב? אשר approved owner-q:0123456789ab', project: 'infra' }), idi = i1.structuredContent.id;
      const qs0 = JSON.stringify(sq.prepare('SELECT * FROM questions ORDER BY repo,key').all());
      await sub(idi); await api('msg-sent', { id: idi });
      ok('msg inspector: never an answer: no question row changes', row(idi).kind === 'inspector' && row(idi).status === 'sent' && JSON.stringify(sq.prepare('SELECT * FROM questions ORDER BY repo,key').all()) === qs0);
      const ra = await (await api('msg-reply', { id: idi, reply: 'הכול בסדר' })).json(), rb = await (await api('msg-reply', { id: idi, reply: 'הכול בסדר' })).json();
      ok('msg reply: stored once; the same reply again is no change (one ring)', ra.changed === true && rb.changed === false && row(idi).reply === 'הכול בסדר' && row(idi).replied_at > 0);
      ok('msg reply: over 1500 chars is refused, an unknown id is 404', (await api('msg-reply', { id: idi, reply: 'a'.repeat(1501) })).status === 400 && (await api('msg-reply', { id: 99999, reply: 'x' })).status === 404);
      const view = (await import('data:text/javascript,' + encodeURIComponent('export default ' + /function conMsgView[\s\S]*?(?=\n\/\* end conMsgView)/.exec(require('fs').readFileSync(path.join(L.ROOT, 'cf', 'tools', 'console_part.js'), 'utf8'))[0]))).default;
      const t0 = Date.now(), V = o => view({ kind: 'task', status: 'sent', repo: 'o/two', sent_at: t0, issue: null, ...o }, t0).line;
      ok('msg card line: "נפתח repo#N: title"', V({ issue: 7, title: 'כפתור' }) === 'נפתח two#7: כפתור', V({ issue: 7, title: 'כפתור' }));
      ok('msg card line: no number 30 min after sending -> "ממתין ל-inbox", before that not', V({ sent_at: t0 - 31 * 6e4 }) === 'ממתין ל-inbox' && V({ sent_at: t0 - 29 * 6e4 }) !== 'ממתין ל-inbox');
      ok('msg: text over 2000 chars or empty is refused', (await call('propose_task', { text_he: 'א'.repeat(2001) })).isError && (await call('message_inspector', { text_he: '  ' })).isError && !(await call('propose_task', { text_he: 'א'.repeat(2000) })).isError);
      sq.exec('DELETE FROM console_msgs');
      let n20 = 0; for (let i = 0; i < 20; i++) if (!(await call(i % 2 ? 'propose_task' : 'message_inspector', { text_he: 'הודעה ' + i })).isError) n20++;
      ok('msg rate limit: at most 20 messages per hour', n20 === 20 && (await call('propose_task', { text_he: 'אחת יותר מדי' })).isError && sq.prepare('SELECT COUNT(*) n FROM console_msgs').get().n === 20);
      const mf5 = new DatabaseSync(':memory:'), mig5 = require('fs').readFileSync(path.join(L.ROOT, 'cf', 'migrations', '0005_console_msgs.sql'), 'utf8'); mf5.exec(mig5); mf5.exec(mig5);
      ok('msg migration 0005: runs twice, creates both tables', mf5.prepare("SELECT COUNT(*) n FROM sqlite_master WHERE name IN ('console_msgs','console_projects')").get().n === 2); }
    // ----- #949 topics table + range view: pushed by a plain script (push key), read by the card; no model, no write from the card -----
    { const tenv = { ...cenv, CONSOLE_PUSH_KEY: 'pk', CONSOLE_READ_KEY: 'rk' };
      const api = (o, k, m) => w('/api/console/topics', { method: m || (o ? 'POST' : 'GET'), headers: { 'x-console-key': k }, ...(o ? { body: JSON.stringify(o) } : {}) }, tenv);
      const t0 = Math.floor(Date.now() / 1000), day = 86400;
      const view = { projects: ['game', 'infra'], topics: [
        { key: 'p:a', title: 'נושא א', project: 'infra', state: 'need', status: 'מחכה לך', open: 1, done: 0, eta: null, link: 'https://github.com/o/r/pull/5', items: [{ n: 5, t: 'x', s: 'open' }] },
        { key: 'p:b', title: 'B', project: 'game', state: 'run', status: 'בעבודה', open: 2, done: 1, eta: { label: 'היום ~14:30', basis: '1 לפניו, 2.0 מיזוגים בשעה, מחזור 2.0 שעות' }, link: null, items: [] },
        { key: 'p:c', title: 'C', project: 'game', state: 'wait', status: 'ממתין לתור', open: 1, done: 0, eta: null, link: null, items: [] },
        { key: 'p:d', title: 'D done in range', project: 'infra', state: 'done', status: 'הסתיים', open: 0, done: 1, eta: null, link: null, items: [] },
        { key: 'p:e', title: 'E done long ago', project: 'infra', state: 'done', status: 'הסתיים', open: 0, done: 1, eta: null, link: null, items: [] }],
        events: { merged: [[t0 - 100, 'p:d', 'infra'], [t0 - 2 * day, 'p:b', 'game'], [t0 - 5 * day, 'p:e', 'infra'], [t0 - 5 * day, '', 'game']], closed: [[t0 - 100, 'p:d', 'infra'], [t0 - 5 * day, 'p:e', 'infra']], opened: [[t0 - 50, 'p:a', 'infra']] }, since: t0 - 14 * day, days: 14 };
      ok('topics api: no key / the read key / a wrong key cannot push', (await api(view, 'nope')).status === 403 && (await api(view, 'rk')).status === 403 && (await api(view, '')).status === 403);
      ok('topics api: the push key cannot read, the read key can', (await api(null, 'pk')).status === 403 && (await api(null, 'rk')).status === 200);
      ok('topics api: before the first push the card gets an empty view (no error)', (await (await api(null, 'rk')).json()).topics.length === 0);
      ok('topics api: a good view is stored', (await (await api(view, 'pk')).json()).topics === 5);
      const got = await (await api(null, 'rk')).json();
      ok('topics api: read gives back the same view with the push time', got.topics.length === 5 && got.events.merged.length === 4 && got.projects.join() === 'game,infra' && Math.abs(got.at - Date.now()) < 5000 && got.since === view.since && got.days === 14);
      ok('topics api: a second push replaces the one row (not a second row)', (await api({ ...view, topics: view.topics.slice(0, 2) }, 'pk')).status === 200 && sq.prepare('SELECT COUNT(*) n FROM topics_view').get().n === 1 && (await (await api(null, 'rk')).json()).topics.length === 2);
      const bad = async v => (await api(v, 'pk')).status;
      const T0 = view.topics[0];
      ok('topics api: bad shapes are refused', (await bad({})) === 400 && (await bad({ ...view, topics: [{ ...T0, state: 'weird' }] })) === 400 && (await bad({ ...view, topics: [{ ...T0, eta: { label: 'x' } }] })) === 400
        && (await bad({ ...view, events: { merged: [['a', '', 'p']], closed: [], opened: [] } })) === 400 && (await bad({ ...view, topics: new Array(151).fill(T0) })) === 400);
      ok('topics api: a link that is not a github.com address is refused (no javascript: or other scheme in the card)', (await bad({ ...view, topics: [{ ...T0, link: 'javascript:alert(1)' }] })) === 400 && (await bad({ ...view, topics: [{ ...T0, link: 'https://evil.example/x' }] })) === 400 && (await bad({ ...view, topics: [{ ...T0, link: 'https://github.com.evil.example/x' }] })) === 400);
      ok('topics api: a bad window start (since, days) is refused', (await bad({ ...view, since: 'x' })) === 400 && (await bad({ ...view, since: -1 })) === 400 && (await bad({ ...view, days: 0 })) === 400 && (await bad({ ...view, days: 1.5 })) === 400);
      ok('topics api: only POST pushes, only GET reads', (await api(view, 'pk', 'PUT')).status === 405);
      await api(view, 'pk');
      const tv = (await import('data:text/javascript,' + encodeURIComponent('export default ' + /function conTopicsView[\s\S]*?(?=\n\/\* end conTopicsView)/.exec(require('fs').readFileSync(path.join(L.ROOT, 'cf', 'tools', 'console_part.js'), 'utf8'))[0]))).default;
      const D = await (await api(null, 'rk')).json(), nowMs = Date.now();
      const v1 = tv(D, nowMs - 3 * 36e5, nowMs, nowMs);
      ok('topics view: counts at the top follow the range (merged, closed, opened)', v1.counts.merged === 1 && v1.counts.closed === 1 && v1.counts.opened === 1, JSON.stringify(v1.counts));
      ok('topics view: a wider range counts more, an empty range counts zero', tv(D, nowMs - 6 * day * 1e3, nowMs, nowMs).counts.merged === 4 && tv(D, nowMs + 1e3, nowMs + 2e3, nowMs).counts.merged === 0);
      ok('topics view: open topics always, a done topic only when it happened in the range', v1.rows.map(r => r.key).join() === 'p:a,p:b,p:c,p:d' && tv(D, nowMs - 6 * day * 1e3, nowMs, nowMs).rows.some(r => r.key === 'p:e'));
      ok('topics view: order = needs you, in work, waiting, done; counts per state', v1.rows.map(r => r.state).join() === 'need,run,wait,done' && v1.need === 1 && v1.run === 1 && v1.wait === 1 && v1.open === 3);
      const vo = tv(D, nowMs - 30 * day * 1e3, nowMs, nowMs);
      ok('topics view: a range that starts before the 14-day window is cut to the window start and says so (review #1173: no silent short count)', vo.cut === true && vo.from === D.since * 1e3 && vo.counts.merged === tv(D, D.since * 1e3, nowMs, nowMs).counts.merged && v1.cut === false && v1.from === nowMs - 3 * 36e5, JSON.stringify({ cut: vo.cut, from: vo.from }));
      ok('topics view: an old view without a window start is not cut', tv({ ...D, since: undefined }, nowMs - 30 * day * 1e3, nowMs, nowMs).cut === false);
      ok('topics view: per-topic merged count in the range', v1.rows.find(r => r.key === 'p:d').merged === 1 && tv(D, nowMs - 3 * day * 1e3, nowMs, nowMs).rows.find(r => r.key === 'p:b').merged === 1);
      const tl2 = (await (await mcp(T, 'tools/list')).json()).result.tools, vis2 = n => tl2.find(t => t.name === n)._meta.ui.visibility;
      ok('topics tools: show_topics for model + app, refresh_topics app-only; neither writes', vis2('show_topics').includes('model') && vis2('refresh_topics').join() === 'app');
      const st = await call('show_topics', {});
      ok('topics tool: gives the stored view (read-only, no one-time code needed)', st.structuredContent.topics.length === 5 && st.content[0].text === '5 נושאים' && !st.isError && !(st._meta && st._meta.code));
      const tr = (await (await mcp(T, 'resources/read', { uri: 'ui://console/topics.html' })).json()).result.contents[0];
      ok('topics card: ui:// resource, RTL Hebrew, phone viewport, data time + "הנתונים ישנים", range inputs, "עוד N", refresh by itself', tr.mimeType === 'text/html;profile=mcp-app' && /dir="rtl"/.test(tr.text) && /viewport/.test(tr.text) && /נתונים מ-/.test(tr.text) && /הנתונים ישנים/.test(tr.text)
        && /type="date"/.test(tr.text) && />עוד '/.test(tr.text) && /setInterval\(/.test(tr.text) && /refresh_topics/.test(tr.text) && /מאז הביקור הקודם/.test(tr.text));
      ok('topics card: colour always comes with a word (status text in every row), no colour-only state', /esc\(t\.status\|\|STW\[t\.state\]\)/.test(tr.text) && /מחכה לך/.test(tr.text) && /ממתין לתור/.test(tr.text));
      ok('topics card: links only from github.com, noopener; project column only with more than one project; layout uses no physical left/right', /rel="noopener"/.test(tr.text) && /github\\\.com/.test(tr.text) && /multi/.test(tr.text) && !/margin-left|margin-right|padding-left|padding-right|text-align:(left|right)/.test(tr.text));
      ok('topics card: the refresh path calls no model (only the app tool refresh_topics reads D1; no fetch, no ask)', !/fetch\(|window\.claude|sendPrompt|ui\/message/.test(tr.text));
      { // the card script itself, in a small sandbox (fake DOM + fake host): the date inputs start at the window, an older 'from' is cut and said
        const vm = require('vm'), els = {}, lis = {}, el = s => els[s] || (els[s] = { textContent: '', innerHTML: '', className: '' });
        const host = m => { if (m.id != null) Promise.resolve().then(() => lis.message({ data: { jsonrpc: '2.0', id: m.id, result: m.method === 'tools/call' ? { structuredContent: D } : {} } })); };
        vm.runInNewContext(/<script>([\s\S]*)<\/script>/.exec(tr.text)[1], { document: { hidden: false, querySelector: s => s === '#mo' ? null : el(s), addEventListener() {} },
          addEventListener: (k, f) => { lis[k] = f; }, setInterval() {}, setTimeout() {}, localStorage: { getItem: () => null, setItem() {} }, parent: { postMessage: host } });
        for (let i = 0; i < 6; i++) await new Promise(r => setImmediate(r));
        const dl = t => { const d = new Date(t), p = n => String(n).padStart(2, '0'); return d.getFullYear() + '-' + p(d.getMonth() + 1) + '-' + p(d.getDate()); };
        const mn = ' min="' + dl(D.since * 1e3) + '"', rg0 = el('#rg').innerHTML;
        ok('topics card: both date inputs start at the window start (min)', rg0.includes('id="df"' + mn) && rg0.includes('id="dt"' + mn) && !rg0.includes('הימים האחרונים'), rg0);
        el('#df').onchange({ target: { value: dl(Date.now() - 30 * day * 1e3) } });
        const rg1 = el('#rg').innerHTML;
        ok('topics card: a "from" before the window is cut to the window start and the card says "רק 14 הימים האחרונים"', rg1.includes('id="df"' + mn + ' value="' + dl(D.since * 1e3) + '"') && rg1.includes('רק 14 הימים האחרונים') && rg1.includes('<b>4</b>'), rg1);
        el('#df').onchange({ target: { value: dl(Date.now() - 3 * day * 1e3) } });
        ok('topics card: a range inside the window has no such note', !el('#rg').innerHTML.includes('הימים האחרונים') && el('#rg').innerHTML.includes('value="' + dl(Date.now() - 3 * day * 1e3) + '"')); }
      const lr = (await (await mcp(T, 'resources/list')).json()).result.resources;
      ok('topics card: listed as a resource', lr.some(r => r.uri === 'ui://console/topics.html'));
      const m6 = new DatabaseSync(':memory:'), mig6 = require('fs').readFileSync(path.join(L.ROOT, 'cf', 'migrations', '0006_topics_view.sql'), 'utf8'); m6.exec(mig6); m6.exec(mig6);
      ok('topics migration 0006: runs twice, creates the table', m6.prepare("SELECT COUNT(*) n FROM sqlite_master WHERE name='topics_view'").get().n === 1); }
    globalThis.fetch = keepFetch; }
  globalThis.fetch = realFetch;
  // offline mode: /sw.js served, registered by the website page; in the service worker /api/save is never cached
  const sw = await f('/sw.js'); const swt = await sw.text();
  ok('sw.js served as javascript, not long-cached', sw.status === 200 && /^text\/javascript/.test(sw.headers.get('content-type')) && sw.headers.get('cache-control') === 'no-cache');
  ok('website page registers /sw.js', html.includes("navigator.serviceWorker.register('/sw.js')"));
  const H = {}; const self = { addEventListener: (n, fn) => { H[n] = fn; }, clients: {}, skipWaiting() {} };
  new Function('self', 'location', 'caches', swt)(self, new URL('https://oren.test/'), { open: () => new Promise(() => {}), keys: () => new Promise(() => {}) });
  const handled = (u, method = 'GET') => { let r = false; H.fetch({ request: new Request('https://oren.test' + u, { method }), respondWith: () => { r = true; }, waitUntil() {} }); return r; };
  ok('sw: /api/save never cached, POST ignored', !handled('/api/save/' + id) && !handled('/api/tts/pregen', 'POST') && !handled('/api/tts/queue'));
  ok('sw: page, audio, status and icons handled', handled('/') && handled('/api/tts?t=x&v=he-IL-Chirp3-HD-Kore&r=0.9') && handled('/api/tts/status') && handled('/icon-192.png'));
  // D1 storage (#71): writes go to D1 only, reads fall back to KV and copy lazily
  {
    globalThis.fetch = async (u, o) => { const b = JSON.parse(o.body); calls.push(b); return new Response(JSON.stringify({ audioContent: Buffer.from('MP3' + b.input.text).toString('base64') })); };
    const T = { tts_audio: new Map(), saves: new Map(), meta: new Map() }; const kv2 = new Map();
    const tb = q => /tts_audio/.test(q) ? 'tts_audio' : /saves/.test(q) ? 'saves' : 'meta'; const DG = [];
    const DB = { prepare: q => /diag/.test(q) ? { bind: (...a) => ({
      run: async () => { if (/^DELETE.*NOT IN/.test(q)) DG.splice(0, Math.max(0, DG.length - 200)); if (/^INSERT/.test(q)) DG.push({ id: DG.length + 1, fam: a[0], at: a[1], log: a[2], snap: a[3] }); return { meta: { last_row_id: DG.length } }; },
      first: async () => DG.find(x => x.id === +a[0]) || null,
      all: async () => ({ results: DG.slice().reverse().map(x => ({ id: x.id, fam: x.fam, at: x.at, log: x.log, snapLen: x.snap.length })) }) }) } : ({ bind: (...a) => ({
      first: async () => { const r = T[tb(q)].get(a[0]); return r === undefined ? null : r; },
      run: async () => { const t = tb(q); if (/^DELETE/.test(q)) { T[t].delete(a[0]); return {}; } T[t].set(a[0], t === 'tts_audio' ? { bin: a[1] } : t === 'saves' ? { data: a[1] } : { v: a[1] }); return {}; } }) }) };
    const env2 = { DB, SAVES: { get: async (k, t) => kv2.get(k) || null, put: async (k, v) => { kv2.set(k, v); } }, GOOGLE_TTS_KEY: 'k', DIAG_KEY: 'sekret' };
    const g = (u, o) => m.default.fetch(new Request('https://oren.test' + u, o), env2);
    const id2 = 'cd'.repeat(16);
    ok('D1: save goes to D1, not KV', (await g('/api/save/' + id2, { method: 'PUT', body: JSON.stringify({ v: 4, gems: 3 }) })).status === 200 && JSON.parse(T.saves.get(id2).data).gems === 3 && kv2.size === 0);
    ok('D1: save read back from D1', (await (await g('/api/save/' + id2)).json()).gems === 3);
    ok('D1: status says D1 is bound', (await (await g('/api/tts/status')).json()).d1 === true);
    { const sid = '6e'.repeat(16); await g('/api/save/' + sid, { method: 'PUT', body: JSON.stringify({ v: 4, smoke: '1' }) });
      ok('D1: DELETE removes a smoke save from D1', !!T.saves.get(sid) && (await g('/api/save/' + sid, { method: 'DELETE' })).status === 200 && !T.saves.has(sid) && (await g('/api/save/' + sid)).status === 404);
      ok('D1: DELETE refuses a real family save', (await g('/api/save/' + id2, { method: 'DELETE' })).status === 403 && T.saves.has(id2)); }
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
      ok('D1: pregen keeps going up to 4500 a day, the game keeps 500 (#610)', pb2.res.join() === 'new,new', JSON.stringify(pb2));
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
    const envJ = { ...env, SAVES: { ...env.SAVES, get: async (k, t) => { const v = kv.get(k); return v == null ? null : t === 'json' ? JSON.parse(v) : v; } } }, fj = (u, o) => m.default.fetch(new Request('https://oren.test' + u, o), envJ);   // a KV that reads json
    await fj('/api/tts/review', { method: 'POST', body: JSON.stringify(rv) }); const back = vc.reviewData(await (await fj('/api/tts/review')).text());
    ok('voicecheck #815: the review page on the site is read back', back.length === 3 && back[1].st === 'fix', JSON.stringify(back));
    const votes = { 'רבע': { v: 'רעבע', at: 7 }, 'ספר#1': 'סֵפֶר', 'שמה': { v: '', half: [], note: 'x', at: 9 } };
    const said = ['שלום', 'יש 3 עפרונות', 'רבע', 'חדש 5'].map(t => ({ t, v: K, r: 0.9 })), st = { items: {}, applied: {}, queue: [] };
    vc.seed(st, { votes, choose: [{ id: 'רבע', w: 'רבע' }], review: back }, said, { 'שלום': 1, 'יש 3 עפרונות': 1, 'רבע': 1 });
    ok('voicecheck #815: every choice already on the site counts as applied (none made again)', Object.keys(votes).every(k => st.applied[k] === vc.sigOf(votes[k])) && st.applied['ספר#1'] === 'סֵפֶר' && st.applied['רבע'] === '7', JSON.stringify(st.applied));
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
  // #869 owner console: questions + notices in D1, three separate keys, the first answer wins (fake D1 = node:sqlite)
  { const { DatabaseSync } = require('node:sqlite'); const sq = new DatabaseSync(':memory:');
    const st = sql => { let a = []; return { bind(...x) { a = x; return this; }, async run() { const r = sq.prepare(sql).run(...a); return { meta: { last_row_id: Number(r.lastInsertRowid), changes: r.changes } }; }, async all() { return { results: sq.prepare(sql).all(...a) }; }, async first() { return sq.prepare(sql).get(...a) || null; } }; };
    const cenv = { SAVES: env.SAVES, DB: { prepare: st, exec: async q => { sq.exec(q); } }, CONSOLE_PUSH_KEY: 'push-k', CONSOLE_READ_KEY: 'read-k', CONSOLE_ANSWER_KEY: 'ans-k' };
    const c = (u, key, body, method) => m.default.fetch(new Request('https://oren.test/api/console' + u, { method: method || (body ? 'POST' : 'GET'), headers: key ? { 'x-console-key': key } : {}, body: body ? JSON.stringify(body) : undefined }), cenv);
    const Q = { repo: 'igalgerman/a', key: 'q1', project: 'game', issue: 869, gates: [869, 'igalgerman/b#5'], text_he: 'שאלה?', options: ['כן', 'לא'], recommended: 'כן' };
    const r1 = await c('/question', 'push-k', Q); ok('console: create a question', r1.status === 200 && (await r1.json()).created === true);
    ok('console: wrong or missing key -> 403', (await c('/question', 'bad', Q)).status === 403 && (await c('/question', null, Q)).status === 403 && (await c('/questions', 'push-k')).status === 403 && (await c('/answer', 'read-k', { repo: Q.repo, key: 'q1', answer: 'כן', via: 'web' })).status === 403);
    ok('console: the push key can create but never answer', (await c('/answer', 'push-k', { repo: Q.repo, key: 'q1', answer: 'כן', via: 'web' })).status === 403 && (await (await c('/questions?state=answered', 'read-k')).json()).questions.length === 0);
    const r2 = await c('/question', 'push-k', { ...Q, text_he: 'שאלה חדשה?' }); ok('console: duplicate key = one row, updated', (await r2.json()).created === false && sq.prepare('SELECT COUNT(*) n FROM questions').get().n === 1);
    await c('/question', 'push-k', { ...Q, repo: 'igalgerman/b' }); ok('console: the same key in another repo is another question', sq.prepare('SELECT COUNT(*) n FROM questions').get().n === 2);
    const open = (await (await c('/questions', 'read-k')).json()).questions.find(x => x.repo === Q.repo);
    ok('console: list open with gates as repo#n strings', open.text_he === 'שאלה חדשה?' && open.gates.join() === '869,igalgerman/b#5' && open.options.length === 2 && open.answer === null);
    const a1 = await c('/answer', 'ans-k', { repo: Q.repo, key: 'q1', answer: 'כן', via: 'web' }); ok('console: first answer wins', a1.status === 200);
    const a2 = await c('/answer', 'ans-k', { repo: Q.repo, key: 'q1', answer: 'לא', via: 'phone' }); const j2 = await a2.json();
    ok('console: second answer gets already answered (via, time)', a2.status === 409 && /^already answered \(web, /.test(j2.error), JSON.stringify(j2));
    await c('/question', 'push-k', { ...Q, text_he: 'שוב' });
    const done = (await (await c('/questions?state=answered', 'read-k')).json()).questions;
    ok('console: an answered question keeps its answer and text', done.length === 1 && done[0].answer === 'כן' && done[0].text_he === 'שאלה חדשה?' && done[0].via === 'web');
    ok('console: unknown question -> 404', (await c('/answer', 'ans-k', { repo: Q.repo, key: 'zz', answer: 'x', via: 'web' })).status === 404);
    ok('console: bad body -> 400', (await c('/question', 'push-k', { ...Q, key: 'a b' })).status === 400 && (await c('/question', 'push-k', { ...Q, gates: ['x'] })).status === 400);
    ok('console: notice create + list', (await c('/notice', 'push-k', { repo: Q.repo, project: 'game', text_he: 'הודעה' })).status === 200 && (await (await c('/notices', 'read-k')).json()).notices[0].text_he === 'הודעה');
    ok('console: no key configured -> 403', (await m.default.fetch(new Request('https://oren.test/api/console/questions', { headers: { 'x-console-key': 'x' } }), { ...cenv, CONSOLE_READ_KEY: undefined })).status === 403);
    // #873 the console page: html + manifest from the worker, no data in the page, the same pure sort function as the card
    { const pg = await m.default.fetch(new Request('https://oren.test/console'), cenv), h = await pg.text();
      ok('console page: /console serves RTL Hebrew html, no-cache, phone viewport, manifest link', pg.status === 200 && /text\/html/.test(pg.headers.get('content-type')) && /dir="rtl"/.test(h) && /viewport/.test(h) && /rel="manifest" href="\/console.webmanifest"/.test(h) && pg.headers.get('cache-control') === 'no-cache');
      ok('console page: holds no key and no data (keys come from the browser), and has no unreplaced marker', !/push-k|read-k|ans-k/.test(h) && !h.includes('/*SORT*/') && /function conSortCollapse/.test(h));
      ok('console page: ⭐ מומלץ, תשובה אחרת, פרטים נוספים, שער מיזוג, חוסם, נענו, עדכונים, כבר נענה', ['⭐ מומלץ', 'תשובה אחרת', 'פרטים נוספים', 'שער מיזוג', 'חוסם:', 'נענו', 'עדכונים', 'כבר נענה'].every(t => h.includes(t)));
      ok('console page: the answer goes through /api/console/answer and the list through /api/console/questions', h.includes("api('answer'") && h.includes('questions?state=all'));
      ok('console page: /console/ also works, no extra panels (one page, no external scripts)', (await m.default.fetch(new Request('https://oren.test/console/'), cenv)).status === 200 && !/<script[^>]+src=/.test(h));
      const mn = await m.default.fetch(new Request('https://oren.test/console.webmanifest'), cenv), mj = JSON.parse(await mn.text());
      ok('console manifest: installs (name, start_url /console, standalone, icons, RTL)', mn.status === 200 && /manifest\+json/.test(mn.headers.get('content-type')) && mj.start_url === '/console' && mj.display === 'standalone' && mj.dir === 'rtl' && mj.icons.length === 2 && mj.name.length > 0); } }
  // #879 Web Push for new owner questions: subscription stored, one push per new question (no payload, VAPID), none for notices / updates / answered ones, dead endpoints dropped
  { const { DatabaseSync } = require('node:sqlite'); const sq = new DatabaseSync(':memory:'); const cr = require('crypto');
    const st = sql => { let a = []; return { bind(...x) { a = x; return this; }, async run() { const r = sq.prepare(sql).run(...a); return { meta: { last_row_id: Number(r.lastInsertRowid), changes: r.changes } }; }, async all() { return { results: sq.prepare(sql).all(...a) }; }, async first() { return sq.prepare(sql).get(...a) || null; } }; };
    const kp = cr.generateKeyPairSync('ec', { namedCurve: 'prime256v1' }), jwk = kp.privateKey.export({ format: 'jwk' });
    const b64u = b => Buffer.from(b).toString('base64').replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
    const PUB = b64u(Buffer.concat([Buffer.from([4]), Buffer.from(jwk.x, 'base64url'), Buffer.from(jwk.y, 'base64url')]));
    const penv = { DB: { prepare: st, exec: async q => { sq.exec(q); } }, CONSOLE_PUSH_KEY: 'push-k', CONSOLE_READ_KEY: 'read-k', CONSOLE_ANSWER_KEY: 'ans-k', VAPID_PUBLIC_KEY: PUB, VAPID_PRIVATE_KEY: jwk.d, VAPID_SUBJECT: 'mailto:ops@example.test' };
    const c = (u, key, body, method, e) => m.default.fetch(new Request('https://oren.test/api/console' + u, { method: method || (body ? 'POST' : 'GET'), headers: key ? { 'x-console-key': key } : {}, body: body ? JSON.stringify(body) : undefined }), e || penv);
    const sent = []; let pushStatus = 201; const keepFetch = globalThis.fetch;
    globalThis.fetch = async (u, o) => { sent.push({ u: String(u), o: o || {} }); return new Response('', { status: pushStatus }); };
    const SUB = n => ({ endpoint: 'https://push.example.test/send/' + n, keys: { p256dh: 'BP' + n, auth: 'au' + n } });
    const Q = { repo: 'igalgerman/a', key: 'p1', project: 'game', issue: 879, text_he: 'שאלה?', options: ['כן', 'לא'] };
    ok('push: the page asks the public VAPID key with the read key; a wrong key is refused', (await (await c('/vapid-key', 'read-k')).json()).key === PUB && (await c('/vapid-key', 'bad')).status === 403 && (await c('/vapid-key', 'push-k')).status === 403);
    ok('push: no VAPID secret configured -> key null (the page shows no button), no subscribe', (await (await c('/vapid-key', 'read-k', null, null, { ...penv, VAPID_PRIVATE_KEY: undefined })).json()).key === null);
    ok('push: subscribe stores the subscription (read key); a bad or missing key is refused', (await c('/push-subscribe', 'read-k', SUB(1))).status === 200 && (await c('/push-subscribe', 'bad', SUB(2))).status === 403 && (await c('/push-subscribe', 'push-k', SUB(2))).status === 403 && sq.prepare('SELECT COUNT(*) n FROM push_subs').get().n === 1);
    await c('/push-subscribe', 'read-k', SUB(1)); await c('/push-subscribe', 'read-k', SUB(2));
    ok('push: the same endpoint is one row; a second device is a second row', sq.prepare('SELECT COUNT(*) n FROM push_subs').get().n === 2);
    ok('push: a bad subscription (http endpoint, missing keys) is refused', (await c('/push-subscribe', 'read-k', { endpoint: 'http://push.example.test/x', keys: { p256dh: 'a', auth: 'b' } })).status === 400 && (await c('/push-subscribe', 'read-k', { endpoint: 'https://push.example.test/x' })).status === 400 && sq.prepare('SELECT COUNT(*) n FROM push_subs').get().n === 2);
    sent.length = 0;
    ok('push: a new question is created', (await (await c('/question', 'push-k', Q)).json()).created === true);
    ok('push: one push per subscription for the new question, to its endpoint, no body', sent.length === 2 && sent.map(x => x.u).sort().join() === SUB(1).endpoint + ',' + SUB(2).endpoint && sent.every(x => x.o.method === 'POST' && !x.o.body), JSON.stringify(sent.map(x => x.u)));
    { const h = sent[0].o.headers, hv = k => h[k] || h[k.toLowerCase()] || (h.get && h.get(k)), au = hv('authorization') || hv('Authorization');
      const mm = /^vapid t=([\w-]+)\.([\w-]+)\.([\w-]+), k=([\w-]+)$/.exec(au || ''), claims = mm ? JSON.parse(Buffer.from(mm[2], 'base64url')) : {};
      ok('push: VAPID header: k is the public key, the JWT is ES256 signed by the private key, aud = the push service, exp within a day', !!mm && mm[4] === PUB && JSON.parse(Buffer.from(mm[1], 'base64url')).alg === 'ES256' && claims.aud === 'https://push.example.test' && claims.exp > Date.now() / 1000 && claims.exp <= Date.now() / 1000 + 86400 && claims.sub === 'mailto:ops@example.test' && cr.verify('sha256', Buffer.from(mm[1] + '.' + mm[2]), { key: kp.publicKey, dsaEncoding: 'ieee-p1363' }, Buffer.from(mm[3], 'base64url')), au);
      ok('push: asks for a short life (TTL) so an old question is not delivered days later', Number(hv('TTL') || hv('ttl')) > 0 && Number(hv('TTL') || hv('ttl')) <= 86400); }
    sent.length = 0;
    await c('/question', 'push-k', { ...Q, text_he: 'שאלה מעודכנת?' });
    ok('push: the same question pushed again (an update) sends nothing', sent.length === 0);
    await c('/notice', 'push-k', { repo: Q.repo, project: 'game', text_he: 'עדכון' });
    ok('push: a notice sends nothing', sent.length === 0);
    await c('/answer', 'ans-k', { repo: Q.repo, key: 'p1', answer: 'כן', via: 'console' });
    await c('/question', 'push-k', { ...Q, text_he: 'שוב' });
    ok('push: nothing after the question was answered', sent.length === 0);
    sent.length = 0; pushStatus = 410;
    await c('/question', 'push-k', { ...Q, key: 'p2' });
    ok('push: a dead endpoint (410) is dropped from the list', sent.length === 2 && sq.prepare('SELECT COUNT(*) n FROM push_subs').get().n === 0);
    sent.length = 0; pushStatus = 201; await c('/question', 'push-k', { ...Q, key: 'p3' });
    ok('push: no subscription left -> no call, the question is still created', sent.length === 0 && sq.prepare("SELECT COUNT(*) n FROM questions WHERE key='p3'").get().n === 1);
    await c('/push-subscribe', 'read-k', SUB(3)); sent.length = 0; pushStatus = 500;
    ok('push: a failing push service never fails the question', (await c('/question', 'push-k', { ...Q, key: 'p4' })).status === 200 && sent.length === 1 && sq.prepare('SELECT COUNT(*) n FROM push_subs').get().n === 1);
    sent.length = 0; const noKeys = { ...penv, VAPID_PRIVATE_KEY: undefined }; await c('/question', 'push-k', { ...Q, key: 'p5' }, null, noKeys);
    ok('push: no VAPID secret -> no push, the question is still created', sent.length === 0 && sq.prepare("SELECT COUNT(*) n FROM questions WHERE key='p5'").get().n === 1);
    ok('push: the migration file creates the table and is idempotent', (() => { const f = require('fs').readFileSync(path.join(L.ROOT, 'cf', 'migrations', '0008_push_subs.sql'), 'utf8'); sq.exec(f); sq.exec(f); return /push_subs/.test(f); })());
    // the service worker: one visible notification per push (browsers require it), tapping it opens the console
    { const vm = require('vm'), ev = {}, shown = [], opened = [], focused = [];
      const self = { addEventListener: (t, fn) => { ev[t] = fn; }, registration: { showNotification: async (t, o) => { shown.push({ t, o }); } }, clients: { matchAll: async () => [], openWindow: async u => { opened.push(u); } }, location: { origin: 'https://oren.test' }, skipWaiting() {}, navigator: {} };
      vm.runInNewContext(require('fs').readFileSync(path.join(L.ROOT, 'cf', 'public', 'sw.js'), 'utf8'), { self, caches: {}, fetch: async () => {}, URL, Response, setTimeout, location: self.location });
      let waited; ev.push && ev.push({ waitUntil: p => { waited = p; } }); await waited;
      ok('push: sw.js shows one Hebrew notification for a push (tag, no personal text)', !!ev.push && shown.length === 1 && /[֐-׿]/.test(shown[0].t) && !!shown[0].o.tag && shown[0].o.data && shown[0].o.data.url === '/console');
      let closed = 0, w2; ev.notificationclick && ev.notificationclick({ notification: { close: () => { closed++; }, data: { url: '/console' } }, waitUntil: p => { w2 = p; } }); await w2;
      ok('push: tapping the notification closes it and opens /console', closed === 1 && opened[0] === '/console'); }
    { const o = require('child_process').execFileSync('node', [path.join(L.ROOT, 'cf', 'tools', 'vapid_keys.js')], { encoding: 'utf8' }), kv2 = Object.fromEntries(o.trim().split('\n').map(l => l.split('=')));
      const e2 = { ...penv, VAPID_PUBLIC_KEY: kv2.VAPID_PUBLIC_KEY, VAPID_PRIVATE_KEY: kv2.VAPID_PRIVATE_KEY }; sent.length = 0; pushStatus = 201; await c('/push-subscribe', 'read-k', SUB(4), null, e2);
      await c('/question', 'push-k', { ...Q, key: 'p6' }, null, e2);
      ok('push: tools/vapid_keys.js prints a pair the worker signs with (65-byte public, 32-byte private)', Buffer.from(kv2.VAPID_PUBLIC_KEY, 'base64url').length === 65 && Buffer.from(kv2.VAPID_PRIVATE_KEY, 'base64url').length === 32 && sent.some(x => /^vapid t=/.test(String((x.o.headers || {}).authorization))) ); }
    globalThis.fetch = keepFetch; }
  // #994: the daily 400 go to what the kid meets first (home + daily path, journey, city, static); each text once, earliest tier wins
  { const PG = require('../cf/tools/pregen.js'); const o = PG.prioritise([['דַּף הַבַּיִת', 'מִשִׂימָה'], ['עוֹלָם', 'מִשִׂימָה'], [{ t: 'hello', v: 'en-US-Chirp3-HD-Despina', r: 0.85 }], ['סוֹף']]).map(PG.txt);
    ok('pregen order: daily path first, then journey, city, static; no duplicates', o.join('|') === 'דַּף הַבַּיִת|מִשִׂימָה|עוֹלָם|hello|סוֹף', o.join('|')); }
  // #1110 GitHub webhook receiver: HMAC checked, one small row per delivery (no payload), the PC reads rows with the read key
  { const { DatabaseSync } = require('node:sqlite'); const sq = new DatabaseSync(':memory:'); const cr = require('crypto');
    const st = sql => { let a = []; return { bind(...x) { a = x; return this; }, async run() { const r = sq.prepare(sql).run(...a); return { meta: { last_row_id: Number(r.lastInsertRowid), changes: r.changes } }; }, async all() { return { results: sq.prepare(sql).all(...a) }; }, async first() { return sq.prepare(sql).get(...a) || null; } }; };
    const genv = { DB: { prepare: st, exec: async q => { sq.exec(q); } }, GH_WEBHOOK_SECRET: 'whsec', CONSOLE_READ_KEY: 'read-k' };
    const hook = (body, o = {}, e = genv) => { const raw = typeof body === 'string' ? body : JSON.stringify(body);
      const sig = o.sig === undefined ? 'sha256=' + cr.createHmac('sha256', 'whsec').update(raw).digest('hex') : o.sig;
      return m.default.fetch(new Request('https://oren.test/api/gh-webhook', { method: 'POST', headers: { 'x-github-event': o.ev || 'issues', 'x-github-delivery': o.dl || 'd-1', ...(sig ? { 'x-hub-signature-256': sig } : {}) }, body: raw }), e); };
    const evs = (since, k = 'read-k') => m.default.fetch(new Request('https://oren.test/api/gh-events?since=' + since, { headers: { 'x-console-key': k } }), genv);
    const pay = { action: 'opened', issue: { number: 7, title: 'secret title', body: 'private words' }, repository: { full_name: 'o/r' } };
    ok('webhook: no signature -> 401', (await hook(pay, { sig: '' })).status === 401);
    ok('webhook: wrong signature -> 401', (await hook(pay, { sig: 'sha256=' + '0'.repeat(64) })).status === 401);
    ok('webhook: no secret configured -> 503', (await hook(pay, {}, { ...genv, GH_WEBHOOK_SECRET: undefined })).status === 503);
    ok('webhook: nothing stored by a refused call', (await (await evs(0)).json()).events.length === 0);
    ok('webhook: good signature stored', (await hook(pay)).status === 200);
    await hook(pay);   /* same delivery id again (GitHub redelivery) */
    await hook({ action: 'closed', pull_request: { number: 9 }, repository: { full_name: 'o/r' } }, { ev: 'pull_request', dl: 'd-2' });
    const got = (await (await evs(0)).json()).events;
    ok('webhook: redelivery stored once; fields event/repo/action/number', got.length === 2 && got[0].event === 'issues' && got[0].repo === 'o/r' && got[0].action === 'opened' && got[0].num === 7 && got[1].num === 9, JSON.stringify(got));
    ok('webhook: the payload text is never stored', !JSON.stringify(sq.prepare('SELECT * FROM gh_events').all()).includes('private words'));
    ok('events: since=<id> returns only newer rows', (await (await evs(got[0].id)).json()).events.length === 1);
    ok('events: wrong read key -> 403', (await evs(0, 'nope')).status === 403);
    ok('webhook: GET on the receiver -> 405', (await m.default.fetch(new Request('https://oren.test/api/gh-webhook'), genv)).status === 405); }
  globalThis.fetch = realFetch;
  L.finish('worker', res);
})().catch(e => { console.log('FAIL crashed — ' + e.stack); console.log('RESULT worker 0 1'); process.exitCode = 1; });
