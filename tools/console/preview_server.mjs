// #3954 the local, read-only preview of the console (started by preview.py). Listens on 127.0.0.1 only.
// The page and its routes = the worker built from this checkout, with an in-memory database. Reads of the live console go out as GET with the read key;
// the `day` state is built locally and put into the in-memory database, so the worker's own cleaner and route serve it. No request here can write anywhere live.
import http from 'node:http';
import fs from 'node:fs';
import { spawn } from 'node:child_process';
import { pathToFileURL } from 'node:url';
import { DatabaseSync } from 'node:sqlite';

const PORT = Number(process.env.PREVIEW_PORT || 8954), HOSTS = [`127.0.0.1:${PORT}`, `localhost:${PORT}`];
const conf = JSON.parse(fs.readFileSync(process.env.PREVIEW_CONF, 'utf8'));      // path and user agent: from console_mirror.py, passed by preview.py
if (!conf.url || !conf.read_key) { console.error('preview: console.json has no url or read_key'); process.exit(1); }
const LIVE = conf.url.replace(/\/+$/, '');

const sq = new DatabaseSync(':memory:');
const st = sql => { let a = []; return { bind(...x) { a = x; return this; }, async run() { const r = sq.prepare(sql).run(...a); return { meta: { last_row_id: Number(r.lastInsertRowid), changes: r.changes } }; }, async all() { return { results: sq.prepare(sql).all(...a) }; }, async first() { return sq.prepare(sql).get(...a) || null; } }; };
const env = { DB: { prepare: st, exec: async q => { sq.exec(q); } }, CONSOLE_PUSH_KEY: 'preview-push', CONSOLE_READ_KEY: 'preview-read' };
const worker = (await import(pathToFileURL(process.env.PREVIEW_WORKER).href)).default;
const call = (url, init) => worker.fetch(new Request('http://127.0.0.1' + url, init), env, { waitUntil() {} });

const live = async p => {
  const r = await fetch(LIVE + p, { method: 'GET', headers: { 'x-console-key': conf.read_key, 'user-agent': process.env.PREVIEW_UA }, signal: AbortSignal.timeout(20000) });
  return { status: r.status, body: await r.text(), type: r.headers.get('content-type') || 'application/json' };
};

// the day and what waits: built by preview.py --data from the local runner files + the live open to-do steps and cards, at most once a minute
let dayAt = 0, dayRun = null, waits = {};
const buildDay = async () => {
  let rows = null, cards = [];
  try { const r = await live('/api/console/todos?state=open'); if (r.status === 200) rows = JSON.parse(r.body).todos; } catch (e) { /* unknown, said so on the page */ }
  try { const r = await live('/api/console/questions?state=open'); if (r.status === 200) cards = JSON.parse(r.body).questions.map(q => ({ key: q.key, repo: q.repo })); } catch (e) { /* no card waits then */ }
  const out = await new Promise((ok, bad) => {
    const p = spawn(process.env.PREVIEW_PYTHON, [process.env.PREVIEW_DATA, '--data'], { env: process.env, stdio: ['pipe', 'pipe', 'inherit'], windowsHide: true });
    const chunks = []; p.stdout.on('data', c => chunks.push(c)); p.on('error', bad);
    p.on('close', code => code === 0 ? ok(Buffer.concat(chunks).toString('utf8')) : bad(new Error('day build ended with ' + code)));
    p.stdin.end(JSON.stringify({ todos: rows, cards }));
  });
  const built = JSON.parse(out);
  waits = built.waits;
  const r = await call('/api/console/state', { method: 'POST', headers: { 'content-type': 'application/json', 'x-console-key': env.CONSOLE_PUSH_KEY }, body: JSON.stringify(built.day) });
  if (r.status !== 200) throw new Error('the worker refused the day state: ' + r.status);
};
const freshDay = () => {
  if (Date.now() - dayAt < 60000) return Promise.resolve();
  dayRun ||= buildDay().then(() => { dayAt = Date.now(); }, e => console.error('preview: ' + e.message)).finally(() => { dayRun = null; });
  return dayRun;
};

const send = (res, status, type, body, extra) => { res.writeHead(status, { 'content-type': type, 'cache-control': 'no-store', ...extra }); res.end(body); };
const NOTE = '<p style="max-inline-size:472px;margin:0 auto;padding:0 16px 16px;font-size:12px;color:#6f7684">תצוגה מקומית · קריאה בלבד · שום לחיצה לא נשמרת</p>';

http.createServer(async (req, res) => {
  try {
    if (!HOSTS.includes(req.headers.host)) return send(res, 421, 'text/plain', 'wrong host');
    if (req.method !== 'GET') return send(res, 503, 'application/json', '{"error":"preview: read only"}');      // nothing is ever sent on
    const u = new URL(req.url, 'http://x');
    if (u.pathname === '/') return send(res, 302, 'text/plain', '', { location: '/console' });
    if (u.pathname.startsWith('/api/console/')) {
      if (u.pathname === '/api/console/state' && u.searchParams.get('project') === 'day') {
        await freshDay();
        const r = await call(u.pathname + u.search, { headers: { 'x-console-key': env.CONSOLE_READ_KEY } });
        return send(res, r.status, 'application/json', await r.text());
      }
      if (u.pathname.startsWith('/api/console/auth/')) return send(res, 503, 'application/json', '{"error":"preview: read only"}');
      const list = { '/api/console/questions': 'questions', '/api/console/todos': 'todos' }[u.pathname];
      if (list) { const p = freshDay(); if (!dayAt) await p; }      // only the first build is waited for (about 10 s); later ones run behind the page
      const r = await live(u.pathname + u.search);
      if (list && r.status === 200) {      // a row the live console does not mark yet gets the wait computed here
        const j = JSON.parse(r.body);
        for (const x of j[list] || []) if (!x.wait && waits[x.repo + '|' + x.key]) x.wait = waits[x.repo + '|' + x.key];
        r.body = JSON.stringify(j);
      }
      return send(res, r.status, r.type, r.body);
    }
    const r = await call(u.pathname + u.search, {});
    const type = r.headers.get('content-type') || 'application/octet-stream';
    let body = Buffer.from(await r.arrayBuffer());
    if (u.pathname === '/console') body = body.toString('utf8').replace('</body>', NOTE + '</body>');
    return send(res, r.status, type, body);
  } catch (e) {
    console.error('preview: ' + e.message);
    send(res, 502, 'application/json', '{"error":"preview: the read failed"}');
  }
}).listen(PORT, '127.0.0.1', () => { console.log(`console preview (read only): http://127.0.0.1:${PORT}/console   stop: Ctrl+C`); freshDay(); });
