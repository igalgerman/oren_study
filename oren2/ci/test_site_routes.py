# #5772 / #5708 the game site's routes, on the real built worker with a real SQLite database (node:sqlite) and fake Google / Gemini / push services:
#  - every voice route except the game's own (version, clip, clip list, aggregate health, play counts) answers 401 without the key and changes nothing;
#  - the parent key (header, or a page opened with ?key=) and the short-lived key of the deploy's voice tools open them;
#  - limits: new clips a day for callers without the key, the Gemini model list, test saves, pairing tries, push addresses, the restore stamp.
# (noindex and robots.txt: static files of the site, checked in oren2/tests/worker.test.js)
# Needs node 22; skipped without. Run: python3 oren2/ci/test_site_routes.py
import json, os, pathlib, re, shutil, subprocess, sys, tempfile
G = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(G / "ci"))
import deploy_ci
# #5772 / #6334 every workflow job that runs a voice tool makes the key in an earlier step. pregen.js --collect alone calls no voice route.
NEEDS_KEY = re.compile(r"\bnode\b[^\n]*?\b(?:pregen|voicecheck|voicelevel)\.js\b(?! +--collect\b)|\bdeploy_ci\.py +voicemove\b")
def keyless(yml):
    """(job, line) of every step that runs a voice tool with no voice-key step (node ...voicekey.js with the token) before it in its job"""
    bad, parts = [], re.split(r"(?m)^  ([\w-]+):[ \t]*(?:#.*)?$", yml.split("\njobs:", 1)[-1])
    for job, body in zip(parts[1::2], parts[2::2]):
        made = False
        for step in re.split(r"(?m)^      - ", re.sub(r"(?m)(^|[ \t])#.*", "", body)):
            hit = NEEDS_KEY.search(step)
            if hit and not made: bad.append((job, hit.group(0)))
            made = made or bool(re.search(r"\bnode\b[^\n]*\bvoicekey\.js\b", step) and "secrets.CLOUDFLARE_API_TOKEN" in step)
    return bad
key = "      - env:\n          CLOUDFLARE_API_TOKEN: ${{ secrets.CLOUDFLARE_API_TOKEN }}\n        run: node oren2/cf/tools/voicekey.js\n"
for tool in ("node oren2/cf/tools/voicecheck.js --local --measure", "node oren2/cf/tools/pregen.js", "python3 oren2/ci/deploy_ci.py voicemove https://x"):
    step = "      - run: " + tool + "\n"
    assert keyless("on:\njobs:\n  a:\n    steps:\n" + step + key), tool                        # no key, or only after the tool
    assert keyless("on:\njobs:\n  a:\n    steps:\n" + key + "  b:\n    steps:\n" + step), tool   # a key of another job does not count
    assert not keyless("on:\njobs:\n  a:\n    steps:\n" + key + step), tool
assert not keyless("on:\njobs:\n  a:\n    steps:\n      - run: node oren2/cf/tools/pregen.js --collect   # then node voicecheck.js\n")
# a new tool that reads VOICE_KEY has to be added to NEEDS_KEY
assert {p.name for p in (G / "cf" / "tools").glob("*.js") if "process.env.VOICE_KEY" in p.read_text(encoding="utf-8")} == {"pregen.js", "voicecheck.js", "voicelevel.js"}
for wf in sorted((G.parent / ".github" / "workflows").glob("*.yml")):
    assert not keyless(wf.read_text(encoding="utf-8")), (wf.name, "a voice tool runs with no voice key step before it", keyless(wf.read_text(encoding="utf-8")))
if not shutil.which("node"):
    print("skip: no node"); sys.exit(0)
src = (G / "cf" / "tools" / "make_worker.py").read_text(encoding="utf-8")
# the lists stay in step: every model voicecheck.js uses is allowed, and every voice route in the worker's source is in the test below
models = re.search(r"const MODELS = \[([^\]]*)\]", (G / "cf" / "tools" / "voicecheck.js").read_text(encoding="utf-8")).group(1)
allowed = re.search(r"const GM_OK=new Set\(\[([^\]]*)\]\)", src).group(1)
missing = set(re.findall(r"'([^']+)'", models)) - set(re.findall(r"'([^']+)'", allowed)); assert not missing, missing
routes = sorted(set(re.findall(r"'(/api/tts(?:/[a-z0-9/]+)?)'", src.split("async function ttsRoute", 1)[1])))
assert len(routes) >= 15, routes
JS = r"""
import fs from 'node:fs'; import path from 'node:path'; import { DatabaseSync } from 'node:sqlite'; import { createRequire } from 'node:module';
const [, , WORKER, ROOT, ROUTES, CLOSED] = process.argv; const m = (await import('file://' + WORKER)).default;
const db = new DatabaseSync(':memory:');
for (const f of fs.readdirSync(path.join(ROOT, 'cf/migrations')).filter(f => f.endsWith('.sql')).sort()) db.exec(fs.readFileSync(path.join(ROOT, 'cf/migrations', f), 'utf8'));
const st = sql => { let a = []; return { bind(...x) { a = x.map(v => v instanceof ArrayBuffer ? new Uint8Array(v) : v); return this; },
  async run() { const r = db.prepare(sql).run(...a); return { meta: { changes: Number(r.changes) } }; }, async all() { return { results: db.prepare(sql).all(...a) }; }, async first() { return db.prepare(sql).get(...a) || null; } }; };
const kv = new Map(), env = { DIAG_KEY: 'parent-key', GOOGLE_TTS_KEY: 'g', GEMINI_KEY: 'm', FAMILY_CODE: '123456789012', FAMILY_SIGN: 's'.repeat(40), VAPID_PUBLIC_KEY: '', DB: { prepare: st, exec: async s => { db.exec(s); } },
  SAVES: { get: async k => kv.get(k) ?? null, put: async (k, v) => { kv.set(k, v); }, delete: async k => { kv.delete(k); }, list: async () => ({ keys: [] }) } };
const google = [], gem = [], cfl = [], push = [];
globalThis.fetch = async (u, o) => { u = String(u);
  if (u.includes('text:synthesize')) { const b = JSON.parse(o.body); google.push(b.input.text); return new Response(JSON.stringify({ audioContent: Buffer.from('MP3' + b.input.text).toString('base64') })); }
  if (u.includes('generativelanguage')) { gem.push(u); return new Response(JSON.stringify({ candidates: [{ content: { parts: [{ text: '["x"]' }] } }] })); }
  if (u.startsWith('https://api.cloudflare.com/')) { cfl.push({ u, o }); if (!o.body) return new Response(JSON.stringify({ success: true, result: { deployment_configs: { production: { d1_databases: { DB: { id: 'dbid' } } } } } }));
    const b = JSON.parse(o.body); db.prepare(b.sql).run(...b.params); return new Response('{"success":true,"result":[]}'); }
  push.push(u); return new Response('', { status: 201 }); };
let bad = 0; const ok = (n, c, i = '') => { if (!c) { bad++; console.log('FAIL ' + n + ' ' + i); } };
const S = 'https://oren.test', K = { 'x-admin-key': 'parent-key' }, f = (u, o) => m.fetch(new Request(S + u, o), env), T = encodeURIComponent;
const post = (u, b, h = {}) => f(u, { method: 'POST', headers: h, body: typeof b === 'string' ? b : JSON.stringify(b) });
const dump = () => JSON.stringify(['meta', 'tts_audio', 'saves', 'famsave', 'famtry'].map(t => db.prepare('SELECT count(*) n,' + (t === 'meta' ? "group_concat(k||'='||v)" : '1') + ' x FROM ' + t).get()));
await f('/api/tts/status');

// 1. the game's own calls work with no key
const clip = '/api/tts?t=' + T('שָׁלוֹם') + '&r=0.9';
ok('status', (await f('/api/tts/status')).status === 200);
{ const r = await f(clip); ok('a new clip is made for the game', r.status === 200 && r.headers.get('content-type') === 'audio/mpeg'); }
{ const n = google.length; ok('a stored clip is served', (await f(clip)).status === 200 && google.length === n); }
ok('download all: a clip that is not made yet is 404, never made', (await f('/api/tts?t=' + T('לא קיים'), { headers: { 'x-cache-only': '1' } })).status === 404);
ok('the clip list', (await f('/api/tts/list')).status === 200);
const today = new Date().toISOString().slice(0, 10), old = new Date(Date.now() - 40 * 864e5).toISOString().slice(0, 10);
ok('the play counts are accepted', (await post('/api/tts/stats', { days: { [today]: { google: 1 }, [old]: { google: 5 } } })).status === 200);
ok('a day outside the two weeks is not stored', !!db.prepare('SELECT v FROM meta WHERE k=?').get('vstat:' + today) && !db.prepare('SELECT v FROM meta WHERE k=?').get('vstat:' + old));

// 2. everything else: 401 without a key, with a wrong key, and nothing changes
const OPEN = new Set(['GET /api/tts', 'HEAD /api/tts', 'GET /api/tts/status', 'GET /api/tts/health', 'GET /api/tts/list', 'POST /api/tts/stats']);
const BODY = { '/api/tts/fix': { t: 'שלום', words: { 'שלום': 'שָׁלוּם' } }, '/api/tts/listen/vote': { w: 'שלום', v: 'שָׁלוּם' }, '/api/tts/listen/marks': [{ t: 'x', ok: false }], '/api/tts/listen/q': { choose: [], sample: [] },
  '/api/tts/queue': ['אַחַת'], '/api/tts/list': ['אַחַת'], '/api/tts/pregen': { texts: ['אַחַת'] }, '/api/tts/review': [], '/api/tts/verify': { t: 'שלום', fresh: true }, '/api/tts/nikud': { texts: ['שלום'] }, '/api/tts/respell': { w: 'שלום' } };
const before = dump(), g0 = google.length;
for (const p of [...JSON.parse(ROUTES), '/api/tts/try?t=x', '/api/tts/listen/data?marks', '/api/tts/some-new-route', '/api/ttsx']) for (const M of ['GET', 'POST', 'PUT', 'DELETE']) { if (OPEN.has(M + ' ' + p)) continue;
  if (p === '/api/tts/listen/blind') continue;   // its own keys, checked below
  for (const h of [{}, { 'x-admin-key': 'wrong' }, { 'x-voice-key': 'w'.repeat(64) }, { cookie: 'dk=wrong' }]) {
    const r = await f(p, { method: M, headers: h, ...(M === 'GET' ? {} : { body: JSON.stringify(BODY[p] ?? {}) }) }); ok('closed: ' + M + ' ' + p, r.status === 401, r.status + ' ' + JSON.stringify(h)); } }
// the blind listening test (#5759) has its own keys: the test's key k to read and mark, the parent key for the rest
for (const [M, p, s] of [['GET', '', 404], ['GET', '?k=wrong', 404], ['GET', '/clip?k=wrong&n=1', 404], ['POST', '/mark', 404], ['GET', '/results', 401], ['POST', '/set', 401], ['POST', '/clip?n=1', 401]])
  ok('blind: ' + M + ' ' + p, (await f('/api/tts/listen/blind' + p, { method: M, ...(M === 'POST' ? { body: '{"k":"wrong"}' } : {}) })).status === s);
ok('blind: its link opens the page', (await f('/api/tts/listen?b=x')).status === 200);
ok('blind: the link opens nothing else', (await f('/api/tts/listen/data?b=x')).status === 401 && (await f('/api/tts/listen?b=')).status === 401);
ok('the refused calls changed nothing and used no quota', dump() === before && google.length === g0 && gem.length === 0);
for (const [M, p] of JSON.parse(CLOSED)) ok('smoke list: ' + M + ' ' + p, (await f(p, { method: M, ...(M === 'POST' ? { body: '' } : {}) })).status === 401);

// 3. with the parent key they work; a page opened with ?key= leaves a cookie that the page's own calls carry
ok('key: fix', (await post('/api/tts/fix', BODY['/api/tts/fix'], K)).status === 200);
for (const p of ['/api/tts/queue', '/api/tts/list', '/api/tts/pregen', '/api/tts/listen/q', '/api/tts/listen/vote', '/api/tts/listen/marks', '/api/tts/review']) ok('key: ' + p,(await post(p, BODY[p], K)).status === 200);
ok('voice health unavailable before the first report', (await f('/api/tts/health')).status === 404);
{
  const health = { missing: 1, unchecked: 2, bad: 3, waiting: 4, uncheckedSince: 100, waitingSince: 200 };
  await post('/api/tts/review', [{ t: '', voiceHealth: { ...health, extra: 'private' } }, { t: 'Fixture sentence', st: 'bad' }], K);
  const r = await f('/api/tts/health');
  ok('voice health returns only the six aggregate fields', r.status === 200 && JSON.stringify(await r.json()) === JSON.stringify(health));
  ok('voice health metadata is hidden on the pronunciation page', !(await (await f('/api/tts/review', { headers: K })).text()).includes('voiceHealth'));
}
ok('key: an unknown route is 404', (await f('/api/tts/top3', { headers: K })).status === 404);
{ const r = await f('/api/tts/listen?key=parent-key'), c = r.headers.get('set-cookie') || ''; ok('listen page opens with ?key=', r.status === 200 && /^dk=parent-key; Path=\/api\/tts;.*HttpOnly; Secure; SameSite=Lax/.test(c), c);
  const h = { cookie: c.split(';')[0] }; ok('its calls work with the cookie', (await f('/api/tts/listen/data', { headers: h })).status === 200 && (await post('/api/tts/listen/marks', [{ t: 'x', ok: true }], h)).status === 200);
  ok('stats page with the cookie', (await f('/api/tts/stats', { headers: h })).status === 200); }
// #6806 Gemini is paused: with the key too these routes refuse, and nothing goes to Google
for (const p of ['/api/tts/verify', '/api/tts/nikud', '/api/tts/respell', '/api/tts/gm']) { const r = await post(p, BODY[p] ?? {}, K); ok('paused: ' + p, r.status === 503 && (await r.json()).why === 'gemini paused' && gem.length === 0, r.status); }

// 4. the deploy's short-lived key
const { makeKey, TTL } = createRequire(import.meta.url)(path.join(ROOT, 'cf/tools/voicekey.js'));
{ const old = await makeKey('cf-token', Date.now() - TTL - 1000), key = await makeKey('cf-token');
  ok('the tools\' key opens the routes', (await post('/api/tts/pregen', { texts: [] }, { 'x-voice-key': key })).status === 200);
  ok('a key that ran out does not', (await post('/api/tts/pregen', { texts: [] }, { 'x-voice-key': old })).status === 401);
  ok('only the hash is stored; keys that ran out are removed', db.prepare("SELECT count(*) n FROM meta WHERE k GLOB 'ttskey:*'").get().n === 1 && !JSON.stringify(db.prepare('SELECT k,v FROM meta').all()).includes(key));
  ok('the key itself is never sent out', !cfl.some(x => JSON.stringify(x).includes(key))); }

// A levelled replacement keeps the exact source clip ID, including across another levelling.
{
  const t = 'Voice levelling fixture', query = '?t=' + T(t);
  const key = await makeKey('cf-token'), h = { 'x-voice-key': key };
  const fixed = await (await post('/api/tts/fix', { t, words: {} }, K)).json();
  ok('publish a plain replacement', (await post('/api/tts/publish', { t, candidate: fixed.candidate, verdict: 'parent' }, K)).status === 200);
  let live;
  for (const body of ['levelled once', 'levelled twice']) {
    const audio = await (await f('/api/tts' + query)).arrayBuffer();
    const src = Buffer.from(await crypto.subtle.digest('SHA-256', audio)).toString('hex');
    const r = await f('/api/tts/level' + query + '&src=' + src, { method: 'POST', headers: h, body });
    ok('level the active replacement', r.status === 200, r.status);
    const next = (await f('/api/tts/candidate' + query, { method: 'HEAD', headers: h })).headers.get('x-voice-live');
    ok('levelled clip identifies its source', next?.startsWith('lv-') && next.endsWith('~' + fixed.candidate) && next !== live, next);
    live = next;
  }
}

// 5. new clips with no key: a daily allowance for all callers together; then 429 for a new one, stored ones go on, the key is not limited
{ const src = fs.readFileSync(WORKER, 'utf8'), num = k => +new RegExp(k + '=(\\d+)').exec(src)[1], per = num('TTS_OPEN_MIN'), row = () => +db.prepare('SELECT v FROM meta WHERE k=?').get('ttsopen:' + today).v;
  ok('the clips of the allowance stay well below the clips of a day', num('TTS_OPEN_DAY') / per <= 5000 / 4, per); const a = row(); await f('/api/tts?t=' + T('דג')); ok('a very short clip counts as the minimum', row() === a + per, row() - a); }
{ const D = 'ttsopen:' + today, LIM = +/const TTS_OPEN_DAY=(\d+)/.exec(fs.readFileSync(WORKER, 'utf8'))[1]; ok('the allowance of a whole month stays below the monthly cap', LIM * 31 < 950000, LIM);
  db.prepare('UPDATE meta SET v=? WHERE k=?').run(String(LIM - 3), D); const n = google.length;
  ok('allowance used up: 429, Google not called', (await f('/api/tts?t=' + T('עוד משפט'))).status === 429 && google.length === n);
  ok('a stored clip still plays', (await f(clip)).status === 200); ok('with the key a new one is made', (await f('/api/tts?t=' + T('עוד משפט'), { headers: K })).status === 200 && google.length === n + 1); }

// 6. the family save: an upload cannot raise the restore stamp
const FAM = 'a0'.repeat(16), O = { origin: S }, put = (id, o, h = O) => f('/api/save/' + id, { method: 'PUT', headers: h, body: JSON.stringify(o) }), fam = () => JSON.parse(db.prepare('SELECT data FROM famsave WHERE id=?').get(FAM).data);
await put(FAM, { v: 4, gems: 1, ft: { gems: 1 } }); await put(FAM, { v: 4, gems: 2, rst: 9e15, ft: { gems: 2 } });
ok('an upload with a higher stamp is refused, nothing changes', fam().gems === 1 && !fam().rst, JSON.stringify(fam()));
{ const own = await (await post('/api/savehist/restore', { save: { v: 4, gems: 9, rst: 9e15, ft: { gems: 1 } } }, O)).json();
  ok('a device that replaced its save uses the restore route: stored, the server picks the stamp', fam().gems === 9 && fam().rst === own.rst && own.rst <= Date.now(), JSON.stringify(own));
  ok('the copy tells whose own save it is; a restore from the list does not', fam().rstBy === 9e15);
  ok('a device that has not taken it yet cannot write over it; one that has saves on', (await put(FAM, { v: 4, gems: 1, ft: { gems: 5 } })).status === 409 && (await put(FAM, { v: 4, gems: 10, rst: own.rst, ft: { gems: 5 } })).status === 200 && fam().gems === 10);
  const nh = () => db.prepare("SELECT count(*) AS n FROM save_hist WHERE src='famsave' AND id=?").get(FAM).n, R = i => post('/api/savehist/restore', { save: { v: 4, gems: 100 + i, ft: { gems: 1 } } }, O), codes = [];
  for (let i = 0; i < 70; i++) codes.push((await R(i)).status);
  const g = fam().gems, stop = codes.indexOf(429); ok('restores in a loop stop at the daily limit, a refused one changes nothing', stop > 30 && codes.slice(stop).every(x => x === 429) && nh() === 60 && g === 100 + stop - 1, JSON.stringify([stop, nh(), g]));
  ok('an ordinary save still works at the limit', (await put(FAM, { v: 4, gems: 11, rst: fam().rst, ft: { gems: 6 } })).status === 200 && fam().gems === 11);
  db.prepare("UPDATE save_hist SET at=at-90000000 WHERE src='famsave' AND id=?").run(FAM); ok('a day later a restore works again', (await R(1)).status === 200);
  const hid = db.prepare("SELECT hid FROM save_hist WHERE src='famsave' AND id=? AND data LIKE '%rstBy%' LIMIT 1").get(FAM).hid; ok('a restore from the list carries no owner', (await post('/api/savehist/restore', { hid }, O)).status === 200 && !('rstBy' in fam()));
  db.prepare("DELETE FROM save_hist WHERE src='famsave' AND id=?").run(FAM);
  db.prepare('UPDATE famsave SET data=? WHERE id=?').run('{"v":4,"gems":1,"ft":{"gems":1}}', FAM); db.prepare('DELETE FROM saves WHERE id=?').run(FAM); }
ok('an honest device can still save', (await put(FAM, { v: 4, gems: 3, ft: { gems: 3 } })).status === 200 && fam().gems === 3);

// 7. test saves: small, few, one day, no history; the family's rows stay
{ const id = i => i.toString(16).padStart(32, '5'); ok('a big test save is refused', (await put(id(1), { v: 4, smoke: 1, x: 'a'.repeat(41000) })).status === 413);
  db.prepare('INSERT INTO saves(id,data,updated) VALUES(?,?,?)').run('cd'.repeat(16), '{"v":4,"gems":5}', 1); db.prepare('INSERT INTO saves(id,data,updated) VALUES(?,?,?)').run('ce'.repeat(16), 'not json', 1);
  for (let i = 0; i < 260; i++) db.prepare('INSERT INTO saves(id,data,updated) VALUES(?,?,?)').run(id(1000 + i), '{"v":4,"smoke":1}', Date.now() - (i < 30 ? 2 * 864e5 : 1000 + i));
  ok('a test save is stored', (await put(id(2), { v: 4, smoke: 1, gems: 1 })).status === 200 && (await put(id(2), { v: 4, smoke: 1, gems: 2 })).status === 200);
  const n = db.prepare("SELECT count(*) n FROM saves WHERE data LIKE '%smoke%'").get().n; ok('old ones and the ones over the limit are gone, the newest stays', n === 200 && (await f('/api/save/' + id(2))).status === 200, n);
  ok('rows that are not test saves are untouched', !!db.prepare('SELECT 1 x FROM saves WHERE id=?').get('cd'.repeat(16)) && !!db.prepare('SELECT 1 x FROM saves WHERE id=?').get('ce'.repeat(16)) && !!db.prepare('SELECT 1 x FROM saves WHERE id=?').get(FAM));
  ok('no history of test saves is kept', db.prepare("SELECT count(*) n FROM save_hist WHERE data LIKE '%smoke%'").get().n === 0);
  ok('delete works and leaves no history', (await f('/api/save/' + id(2), { method: 'DELETE' })).status === 200 && db.prepare("SELECT count(*) n FROM save_hist WHERE data LIKE '%smoke%'").get().n === 0); }

// 8. pairing: tries sent together are counted together; a right code costs no try
{ const pair = (code, ip) => post('/api/pair', { code, label: 'x' }, { ...O, 'cf-connecting-ip': ip });
  ok('right codes do not use up tries', (await Promise.all(Array.from({ length: 3 }, () => pair('123456789012', '1.1.1.1')))).every(r => r.status === 200) && db.prepare('SELECT count(*) n FROM famtry').get().n === 0);
  const r = (await Promise.all(Array.from({ length: 30 }, () => pair('1', '2.2.2.2')))).map(x => x.status); ok('30 wrong codes at once: 10 are looked at', r.filter(x => x === 403).length === 10 && r.filter(x => x === 429).length === 20, r.join());
  ok('then even the right code waits, another caller does not', (await pair('123456789012', '2.2.2.2')).status === 429 && (await pair('123456789012', '3.3.3.3')).status === 200); }

// 9. the parent's phone notification
{ const pp = (b, a = 'sub', h = O, id = FAM) => post('/api/pp/' + id + '/' + a, b, h), good = { endpoint: 'https://fcm.googleapis.com/fcm/send/abcdef' };
  ok('from another page, or none: refused', (await pp(good, 'sub', {})).status === 403 && (await pp({ i: 'a', x: 'b' }, 'ask', { origin: 'https://other.test' })).status === 403);
  ok('another id: refused', (await pp(good, 'sub', O, 'f1'.repeat(16))).status === 401);
  for (const e of ['https://evil.test/abcdefgh', 'https://fcm.googleapis.com.evil.test/abcdefgh', 'http://fcm.googleapis.com/abcdefgh', 'https://fcm.googleapis.com:8443/abcdefgh', Object.assign(new URL(good.endpoint), { username: 'u' }).href, 'https://127.0.0.1/abcdefgh']) ok('address refused: ' + e, (await pp({ endpoint: e })).status === 400);
  for (const e of [good.endpoint, 'https://updates.push.services.mozilla.com/wpush/v2/abc', 'https://web.push.apple.com/abcdef', 'https://wns2-par02p.notify.windows.com/w/?token=abc']) ok('address accepted: ' + e, (await pp({ endpoint: e })).status === 200);
  db.prepare("INSERT INTO meta(k,v) VALUES('fam_enforce','1')").run(); ok('with connected devices only: refused without one', (await pp({ i: 'a', x: 'b' }, 'ask')).status === 401); db.prepare("DELETE FROM meta WHERE k='fam_enforce'").run(); }

console.log(bad ? 'RESULT ' + bad + ' failed' : 'RESULT ok'); process.exit(bad ? 1 : 0);
"""
tmp = pathlib.Path(tempfile.mkdtemp(prefix="site-routes-"))
try:
    w = tmp / "worker.mjs"; t = tmp / "t.mjs"; t.write_text(JS, encoding="utf-8")
    b = subprocess.run([sys.executable, str(G / "cf" / "tools" / "make_worker.py")], env={**os.environ, "WORKER_OUT": str(w)}, capture_output=True, text=True, encoding="utf-8")
    assert b.returncode == 0, b.stdout + b.stderr
    r = subprocess.run(["node", "--no-warnings", str(t), str(w), str(G), json.dumps(routes), json.dumps(deploy_ci.CLOSED)], capture_output=True, text=True, encoding="utf-8", timeout=180)
    assert r.returncode == 0 and r.stdout.strip().endswith("RESULT ok"), (r.stdout + r.stderr)[-6000:]
finally:
    shutil.rmtree(tmp, ignore_errors=True)
print(f"ok: {len(routes)} voice routes checked, the key, the limits, test saves, pairing, notifications")
