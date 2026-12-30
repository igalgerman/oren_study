// clock-ok: (#5789) no calendar day is assumed; dates only name today's rows
// #5789 the recorded clips live in their own D1 databases (VOICE1, VOICE2): served from there, old ones moved with a checked copy,
// the store has a ceiling, the automatic walks never add a clip. The worker bundle against a fake D1 on real SQLite (node:sqlite).
const L = require('./lib');
const fs = require('fs'), path = require('path');
const { DatabaseSync } = require('node:sqlite');

// D1 as the worker sees it: BLOBs come back as plain number arrays, at most 100 bound values a statement, meta.size_after on every result
function d1() {
  const s = new DatabaseSync(':memory:'); const me = { s, size: 1000, queries: 0, spoil: false };
  const out = r => { if (!r) return r; for (const k in r) if (r[k] instanceof Uint8Array) r[k] = Array.from(r[k]); return r; };
  const meta = c => ({ changes: c, size_after: me.size });
  const stmt = (q, a) => { const conv = () => { if (a.length > 100) throw new Error('too many SQL variables'); me.queries++; return a.map(x => x instanceof ArrayBuffer ? new Uint8Array(me.spoil ? x.slice(1) : x) : x); };
    const num = () => /\?1/.test(q) ? { sql: q, args: [Object.fromEntries(conv().map((v, i) => ['?' + (i + 1), v]))] } : { sql: q, args: conv() };
    return { bind: (...b) => stmt(q, b),
      first: async () => { const x = num(); return out(s.prepare(x.sql).get(...x.args)) || null; },
      all: async () => { const x = num(); return { results: s.prepare(x.sql).all(...x.args).map(out), meta: meta(0) }; },
      run: async () => { const x = num(); return { meta: meta(Number(s.prepare(x.sql).run(...x.args).changes)) }; } }; };
  me.prepare = q => stmt(q, []); me.exec = async q => s.exec(q); me.batch = async l => { const r = []; for (const x of l) r.push(await x.run()); return r; };
  me.n = (t = 'tts_audio') => { try { return s.prepare('SELECT COUNT(*) AS n FROM ' + t).get().n; } catch (e) { return 0; } };
  return me;
}

(async () => {
  const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
  const m = await import(require('url').pathToFileURL(path.join(L.ROOT, 'cf', 'dist', '_worker.js')).href);
  const calls = []; const realFetch = globalThis.fetch;
  globalThis.fetch = async (u, o) => { const b = JSON.parse(o.body); calls.push(b.input.text); return new Response(JSON.stringify({ audioContent: Buffer.from('MP3' + b.input.text).toString('base64') })); };
  const mk = extra => { const kv = new Map(); return { GOOGLE_TTS_KEY: 'k', DIAG_KEY: 'sekret', SAVES: { get: async k => kv.get(k) || null, put: async (k, v) => { kv.set(k, v); } }, ...extra }; };
  /* #5772 the move, pregen and other tool routes need a key; the game's own calls (a clip, status) do not */
  const req = (env, u, o) => m.default.fetch(new Request('https://oren.test' + u, /^\/api\/tts\/(move|pregen)/.test(u) ? { ...o, headers: { 'x-admin-key': 'sekret', ...(o || {}).headers } } : o), env);
  const say = (env, t, h) => req(env, '/api/tts?t=' + encodeURIComponent(t) + '&r=0.9', h && { headers: h });
  const text = async r => Buffer.from(await r.arrayBuffer()).toString();
  const words = ['אבא', 'אמא', 'בית', 'גן', 'דג', 'הר', 'ורד', 'זית', 'חול', 'טל', 'ים', 'כד', 'לב', 'מים', 'נר', 'סל', 'עץ', 'פה', 'צב', 'קו', 'רם', 'שם', 'תה'];
  const move = async (env, q = '') => (await req(env, '/api/tts/move' + q, { method: 'POST' })).json();
  const moveAll = async env => { let after = '', j, moved = 0, bad = 0; for (let i = 0; i < 40; i++) { env.DB.queries = 0; env.VOICE1.queries = 0; env.VOICE2.queries = 0; j = await move(env, '?after=' + encodeURIComponent(after)); if (env.DB.queries + env.VOICE1.queries + env.VOICE2.queries > 50) throw new Error('over 50 queries in one call'); moved += j.moved; bad += j.bad; after = j.last || after; if (!j.ok || !j.more) break; } return { ...j, moved, bad }; };

  // before the change: clips in the game database
  const DB = d1(); const old = mk({ DB });
  for (const w of words) await say(old, w);
  DB.s.exec("INSERT INTO saves(id,data,updated) VALUES('s','{}',1);CREATE TABLE evlog(id INTEGER PRIMARY KEY,ev TEXT);INSERT INTO evlog(ev) VALUES('e');");
  ok('without voice databases the clips stay in the game database (as before)', DB.n() === words.length, DB.n());
  ok('move without voice databases: refused, nothing lost', (await move(old)).ok === false && DB.n() === words.length);

  const VOICE1 = d1(), VOICE2 = d1(); const env = { ...old, VOICE1, VOICE2 };
  let c = calls.length;
  ok('an old clip is still served, no new recording', (await text(await say(env, words[0]))).startsWith('MP3') && calls.length === c);
  await say(env, 'חדש');
  ok('a new clip goes to a voice database, not the game database', VOICE1.n() + VOICE2.n() === 1 && DB.n() === words.length, `${VOICE1.n()} ${VOICE2.n()} ${DB.n()}`);

  // a copy that does not match is never removed
  VOICE1.spoil = VOICE2.spoil = true; const b = await moveAll(env);
  ok('a copy that differs is not removed from the game database', b.moved === 0 && b.bad === words.length && DB.n() === words.length, JSON.stringify(b));
  VOICE1.spoil = VOICE2.spoil = false;
  { const j = await move(env, '?left=1&n=3'); ok('move?left=1 also gives how many clips are left', j.moved === 3 && j.left === words.length - 3 && !('left' in await move(env, '?n=1')), JSON.stringify(j)); }
  const r = await moveAll(env);
  ok('move: every clip copied, checked, then removed from the game database', r.moved === words.length - 4 && r.bad === 0 && DB.n() === 0 && VOICE1.n() + VOICE2.n() === words.length + 1, JSON.stringify(r));
  ok('both voice databases get a share', VOICE1.n() > 0 && VOICE2.n() > 0);
  ok('saves and event log untouched', DB.n('saves') === 1 && DB.n('evlog') === 1);
  c = calls.length; let all = true; for (const w of words) all = all && (await text(await say(env, w))).startsWith('MP3' );
  ok('after the move every clip plays with no new recording', all && calls.length === c);

  // the daily limit of the move (the free plan allows 100k row writes a day, shared with the saves)
  { const D = d1(), e = mk({ DB: D }); await say(e, 'אבא'); const two = { ...e, VOICE1: d1(), VOICE2: d1() };
    D.s.prepare('INSERT INTO meta(k,v) VALUES(?,?)').run('voicemove:' + new Date().toISOString().slice(0, 10), '15000');
    const asked = [], prepare = D.prepare; D.prepare = q => { asked.push(q); return prepare(q); };
    const j = await move(two, '?left=1'); ok('move stops at its daily limit', j.ok && j.moved === 0 && j.why === 'daily' && D.n() === 1, JSON.stringify(j));
    ok('#6561 at the daily limit the clips are not counted (a count reads every row)', !('left' in j) && asked.length > 0 && !asked.some(q => /tts_audio/.test(q) && /^SELECT/.test(q)), asked.join(' | ')); }

  // a clip made again after the change (a voice fix) is newer than the old row: the move keeps the new one
  { const D = d1(), e = mk({ DB: D }); await say(e, 'אבא'); const two = { ...e, VOICE1: d1(), VOICE2: d1() };
    D.s.prepare('UPDATE tts_audio SET created=1').run(); const row = D.s.prepare('SELECT key FROM tts_audio').get();
    const to = [two.VOICE1, two.VOICE2][parseInt(row.key.slice(4, 6), 16) & 1];
    to.s.exec('CREATE TABLE IF NOT EXISTS tts_audio(key TEXT PRIMARY KEY,bin BLOB,created INTEGER)');
    to.s.prepare('INSERT INTO tts_audio VALUES(?,?,2)').run(row.key, Buffer.from('FIXED'));
    const j = await move(two); ok('move keeps a newer clip already in the voice database', j.moved === 1 && D.n() === 0 && (await text(await say(two, 'אבא'))) === 'FIXED', JSON.stringify(j)); }

  // the walks never add a clip
  c = calls.length; const n0 = VOICE1.n() + VOICE2.n();
  const w = await say(env, 'כמה זה שבע ועוד תשע', { 'x-walk': '1' });
  ok('a walk asking a new sentence: 429, no recording, nothing stored', w.status === 429 && w.headers.get('x-voice') === 'walk' && calls.length === c && VOICE1.n() + VOICE2.n() === n0, w.status);
  ok('a walk gets a recorded clip', (await say(env, words[1], { 'x-walk': '1' })).status === 200);
  for (const f of ['tour.js', 'screens.js', 'canary.js']) ok(f + ' marks its clip requests as a walk', fs.readFileSync(path.join(L.ROOT, 'ci', f), 'utf8').includes("'x-walk'"));

  // the ceiling
  VOICE1.size = VOICE2.size = 460e6; c = calls.length; const n1 = VOICE1.n() + VOICE2.n();
  const full = await say(env, 'משפט כשהמחסן מלא');
  ok('a full voice store records nothing new', full.status === 429 && calls.length === c && VOICE1.n() + VOICE2.n() === n1, full.status);
  ok('a full voice store still plays what it has', (await say(env, words[2])).status === 200);
  const pg = await (await req(env, '/api/tts/pregen', { method: 'POST', body: JSON.stringify({ texts: ['עוד משפט'] }) })).json();
  ok('pregen stores nothing into a full store', pg.res.join() === 'full' && calls.length === c, JSON.stringify(pg));

  // Staging a replacement requires space for both clips.
  { const fix = async t => req(env, '/api/tts/fix', { method: 'POST', headers: { 'x-admin-key': 'sekret' }, body: JSON.stringify({ t, only: { [t]: t + 'א' } }) });
    c = calls.length; const f = await fix(words[3]), after = await text(await say(env, words[3]));
    ok('full store: the existing clip stays live', f.status === 429 && calls.length === c && after === 'MP3' + words[3] && VOICE1.n() + VOICE2.n() === n1, f.status + ' ' + after);
    c = calls.length; const g = await fix('שלג');
    ok('#6052 full store: a fix of a sentence with no clip adds none', g.status === 429 && calls.length === c && VOICE1.n() + VOICE2.n() === n1, g.status); }

  const st = await (await req(env, '/api/tts/status?size=1')).json();
  ok('status?size=1 gives each database size and the limit', st.size && st.size.main === 1000 && st.size.voice.join() === '460000000,460000000' && st.size.limit === 500e6, JSON.stringify(st));
  // #6052 the first clip still waiting in the game database (one row read): the PC sees a stalled move, and that nothing more can move
  ok('#6052 status?size=1: next is null once no clip is left to move', st.size.next === null, JSON.stringify(st));
  { const D = d1(), e = mk({ DB: D }); for (const w of words.slice(0, 3)) await say(e, w); const two = { ...e, VOICE1: d1(), VOICE2: d1() };
    const first = D.s.prepare('SELECT MIN(key) AS k FROM tts_audio').get().k, next = async x => (await (await req(x, '/api/tts/status?size=1')).json()).size.next, a = await next(two);
    await move(two, '?n=1'); const b2 = await next(two);
    ok('#6052 status?size=1: next names the first waiting clip and changes when it moves', a === first && b2 && b2 > a, a + ' ' + b2);
    ok('#6052 status?size=1: no voice databases = no next', (await next(e)) === undefined); }
  globalThis.fetch = realFetch;
  L.finish('voice-move', res);
})().catch(e => { console.log('FAIL ' + e.stack); process.exit(1); });
