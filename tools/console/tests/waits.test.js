// #3954 cards that do not need the owner now ("waits"): the endpoint, the rows that carry `wait`, the counts that leave them out, no push for them.
// Plain node (no browser, no game test helpers): it builds the console worker into a temp folder and runs it against node:sqlite. The page's group is checked in console.test.js.
// Run: node tools/console/tests/waits.test.js   (PYTHON=<python> when `python3` is not on the path)
const fs = require('fs'), os = require('os'), path = require('path'), { execFileSync } = require('child_process'), { pathToFileURL } = require('url'), crypto = require('crypto');
const { DatabaseSync } = require('node:sqlite');
const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
function fakeD1() {
  const db = new DatabaseSync(':memory:');
  const st = sql => { let a = []; return { bind(...x) { a = x; return this; },
    async run() { const r = db.prepare(sql).run(...a); return { meta: { last_row_id: Number(r.lastInsertRowid), changes: r.changes } }; },
    async all() { return { results: db.prepare(sql).all(...a) }; },
    async first() { return db.prepare(sql).get(...a) || null; } }; };
  return { db, prepare: st, exec: async sql => { db.exec(sql); } };
}
(async () => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'console-waits-'));
  const out = path.join(tmp, '_worker.mjs');
  execFileSync(process.env.PYTHON || 'python3', [path.join(__dirname, '..', 'make_console_worker.py')], { env: { ...process.env, CONSOLE_WORKER_OUT: out, PYTHONUTF8: '1' }, stdio: 'ignore' });
  const m = await import(pathToFileURL(out).href);
  const pair = await crypto.webcrypto.subtle.generateKey({ name: 'ECDSA', namedCurve: 'P-256' }, true, ['sign']);
  const pub = Buffer.from(await crypto.webcrypto.subtle.exportKey('raw', pair.publicKey)).toString('base64url'), priv = (await crypto.webcrypto.subtle.exportKey('jwk', pair.privateKey)).d;
  const D1 = fakeD1(), env = { DB: D1, CONSOLE_PUSH_KEY: 'pk', CONSOLE_READ_KEY: 'rk', CONSOLE_ANSWER_KEY: 'ak', CONSOLE_SIGN_KEY: 'sign', FACTORY_READ_KEY: 'fk', FACTORY_CACHE_S: '0', VAPID_PUBLIC_KEY: pub, VAPID_PRIVATE_KEY: priv };
  const pushes = []; globalThis.fetch = async u => { pushes.push(String(u)); return new Response('', { status: 201 }); };
  const call = (p, key, body, method = body === undefined ? 'GET' : 'POST') => m.default.fetch(new Request('https://oren.test' + p, { method, headers: key ? { 'x-console-key': key } : {}, body: body === undefined ? undefined : typeof body === 'string' ? body : JSON.stringify(body) }), env);
  const json = async (p, key, body) => (await call(p, key, body)).json();
  const waits = (l, key = 'pk') => call('/api/console/waits', key, { waits: l });
  const stored = () => D1.db.prepare('SELECT repo,key,on_he,when_he FROM console_waits ORDER BY repo,key').all().map(r => ({ ...r }));
  const R = 'o/r', W = (key, on = 'בדיקה של המפקח', when = 'בערך היום עד 18:00', repo = R) => ({ repo, key, on, when });

  // ---- the endpoint: who may write
  ok('waits: no key, the read key and the answer key are refused; only POST', (await waits([W('a')], '')).status === 403 && (await waits([W('a')], 'rk')).status === 403 && (await waits([W('a')], 'ak')).status === 403 && (await call('/api/console/waits', 'pk')).status === 405);
  ok('waits: the push key stores the set', (await waits([W('a')])).status === 200 && stored().length === 1);
  // ---- limits
  const bad = [{ waits: 'x' }, {}, { waits: [null] }, { waits: [W('a', 'x'.repeat(201))] }, { waits: [W('a', 'on', 'x'.repeat(201))] }, { waits: [W('a', '')] }, { waits: [W('a', 'on', '')] }, { waits: [W('a b')] }, { waits: [W('a', 'on', 'when', 'norepo')] }, { waits: Array.from({ length: 301 }, (_, i) => W('k' + i)) }];
  const codes = []; for (const b of bad) codes.push((await call('/api/console/waits', 'pk', b)).status);
  ok('waits: a bad shape, a text over 200, an empty on / when, a bad key or repo and 301 rows are 400, and nothing is written', codes.every(c => c === 400) && stored().length === 1 && stored()[0].key === 'a', codes.join());
  ok('waits: 300 rows with texts of 200 characters are accepted', (await waits(Array.from({ length: 300 }, (_, i) => W('k' + i, 'x'.repeat(200), 'y'.repeat(200))))).status === 200 && stored().length === 300);
  ok('waits: the 200 limit counts characters, as the sender cuts them (200 emoji pass, 201 do not)', (await waits([W('e', '\u{1F6E0}'.repeat(200), 'y')])).status === 200 && (await waits([W('e', '\u{1F6E0}'.repeat(201), 'y')])).status === 400);
  // ---- replace
  ok('waits: a new set REPLACES the old one', (await waits([W('b'), W('c')])).status === 200 && stored().map(r => r.key).join() === 'b,c');
  ok('waits: the same set again writes nothing', (await json('/api/console/waits', 'pk', { waits: [W('c'), W('b')] })).changed === false && (await json('/api/console/waits', 'pk', { waits: [W('c'), W('b', 'דבר אחר')] })).changed === true);
  ok('waits: the empty list clears', (await waits([])).status === 200 && stored().length === 0);

  // ---- the rows carry wait
  const q = (key, repo = R) => call('/api/console/question', 'pk', { repo, project: 'game', key, text_he: 'שאלה ' + key, options: ['כן', 'לא'], recommended: 'לא' });
  const todo = (key, o = {}) => call('/api/console/todo', 'pk', { key, project: 'game', repo: R, kind: 'step', title_he: 'צעד ' + key, steps_he: ['צעד'], check: '', ...o });
  await call('/api/console/push-subscribe', 'sk', {});   // creates nothing: no subscribe key is set
  D1.db.prepare('INSERT INTO push_subs(endpoint,p256dh,auth,at) VALUES(?,?,?,?)').run('https://push.example.test/e1', 'p', 'a', 1);
  await q('q1'); await q('q2'); await q('q1', 'o/other'); await todo('t1'); await todo('t2', { check: 'secret:X' });
  const before = pushes.length;
  await waits([W('q2'), W('t2', 'צעד אחר', 'מחר'), W('later-card', 'מיזוג', 'היום')]);
  await q('later-card');
  ok('waits: a new card that does not need him sends no push; the others did', before === 3 && pushes.length === before, before + ' / ' + pushes.length);
  const qs = (await json('/api/console/questions?state=all', 'rk')).questions, ts = (await json('/api/console/todos?state=all', 'rk')).todos;
  const qof = (k, repo = R) => qs.find(x => x.key === k && x.repo === repo), tof = k => ts.find(x => x.key === k);
  ok('waits: a matching question carries wait {on, when}; another one and the same key of another repo do not', JSON.stringify(qof('q2').wait) === JSON.stringify({ on: 'בדיקה של המפקח', when: 'בערך היום עד 18:00' }) && !('wait' in qof('q1')) && !('wait' in qof('q1', 'o/other')));
  ok('waits: a matching to-do carries wait; another does not', tof('t2').wait.on === 'צעד אחר' && tof('t2').wait.when === 'מחר' && !('wait' in tof('t1')));

  // ---- the counts: the SAME sort function the page and the chat card run (taken from the served page)
  const html = await (await call('/console')).text();
  const line = n => new RegExp('^const ' + n + '=([\\s\\S]*?);(?: +/\\*[^\\n]*)?\\n(?=const |let )', 'm').exec(html)[1];
  const sorted = new Function('return ' + line('sorted'))(), todoQ = new Function('return ' + line('todoQ'))();
  const v = sorted(qs.concat(ts.map(todoQ)), Date.now());
  ok('waits: the count, the title and the groups leave the waiting rows out; they are listed apart with their wait', v.count === 3 && v.title === 'מחכה לך (3)' && v.open.map(x => x.key).sort().join() === 'q1,q1,t1' && v.waiting.map(x => x.key).sort().join() === 'later-card,q2,t2' && v.waiting.every(x => x.wait.on && x.wait.when) && v.groups.reduce((a, g) => a + g.count, 0) === 3, v.count + ' ' + v.title + ' ' + v.waiting.map(x => x.key));
  // the chat card / tool
  await call('/oauth/register', '', { redirect_uris: ['https://claude.ai/api/mcp/auth_callback'] });   // creates the chat tool tables
  D1.db.prepare('INSERT INTO con_tokens(hash,kind,client,exp,txn) VALUES(?,?,?,?,?)').run(crypto.createHash('sha256').update('sign|access|tok').digest('hex'), 'access', 'c', Date.now() + 6e5, 't');
  const mcp = await (await m.default.fetch(new Request('https://oren.test/mcp', { method: 'POST', headers: { 'content-type': 'application/json', authorization: 'Bearer tok' }, body: JSON.stringify({ jsonrpc: '2.0', id: 1, method: 'tools/call', params: { name: 'show_questions', arguments: {} } }) }), env)).json();
  const sc = mcp.result && mcp.result.structuredContent;
  ok('waits: the chat card tool counts only what needs him and its rows carry wait', !!sc && sc.count === 3 && sc.questions.filter(x => x.wait).length === 3 && mcp.result.content[0].text === 'מחכה לך (3)', JSON.stringify(mcp).slice(0, 200));
  // the factory read API
  const f = await json('/api/console/factory', 'fk');
  ok('waits: the factory API says "waiting" (not "pending") for them, with what and when', f.questions.filter(x => x.state === 'pending').length === 2 && f.questions.filter(x => x.state === 'waiting' && x.wait.on && x.wait.when).length === 2 && f.todos.filter(x => x.wait).length === 1);

  // ---- done items leave the open list: with no done check the tap closes it; with one it waits for the check
  const tap = key => call('/api/console/todo-tap', 'ak', { repo: R, key });
  const openT = async () => (await json('/api/console/todos?state=open', 'rk')).todos.map(x => x.key).sort().join();
  ok('waits: a waiting step with a check keeps open after the tap (the check closes it); one with no check closes at the tap', (await tap('t2')).status === 200 && (await openT()) === 't1,t2' && (await tap('t1')).status === 200 && (await openT()) === 't2');
  await call('/api/console/todo-done', 'pk', { key: 't2', status: 'done', done_by: 'check' });
  ok('waits: a done item leaves the open list', (await openT()) === '');

  fs.rmSync(tmp, { recursive: true, force: true });
  for (const l of res) console.log(l);
  const fail = res.filter(l => l.startsWith('FAIL')).length;
  console.log(`RESULT waits ${res.length - fail} ${fail}`);
  process.exit(fail ? 1 : 0);
})().catch(e => { console.log('FAIL crashed — ' + e.stack); console.log('RESULT waits 0 1'); process.exit(1); });
