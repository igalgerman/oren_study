// #6163 the PR preview: the real website (the static files of cf/dist/site + the worker with every /api route, served as Cloudflare Pages does: pages_site.js, #6242) on http://localhost with a temporary database in memory.
// Nothing goes to Cloudflare: no deploy, no Cloudflare database or key, and the worker's own calls out are refused (the voice service gets a stand-in sound).
// Usage: node oren2/ci/local_preview.js [--pr <n>] [--port 8788] [--no-build]
//   --pr <n>    take the head of pull request n (git fetch into a new temporary folder); without it: this checkout
//   --no-build  serve the website that was built already (tests/run.sh builds it)
// Prints `PREVIEW READY http://localhost:<port> <commit>` when the page answers. Stop it with Ctrl-C / kill: the database is gone with it.
const http = require('http'), fs = require('fs'), os = require('os'), path = require('path');
const { execFileSync } = require('child_process'), { pathToFileURL } = require('url');
const { site } = require('./pages_site.js');
const HERE = path.resolve(__dirname, '../..');

// D1 on SQLite in memory: BLOBs come back as number arrays, a batch is one transaction (as on Cloudflare)
function d1() {
  const { DatabaseSync } = require('node:sqlite'), db = new DatabaseSync(':memory:');
  const val = v => { if (v === undefined) throw new Error("D1_TYPE_ERROR: Type 'undefined' not supported"); return typeof v === 'boolean' ? +v : v instanceof ArrayBuffer ? new Uint8Array(v) : v; };
  const row = r => { for (const k in r) if (r[k] instanceof Uint8Array) r[k] = Array.from(r[k]); return r; };
  const stmt = (sql, a) => {
    const args = () => { if (a.length > 100) throw new Error('D1_ERROR: too many SQL variables'); const v = a.map(val); return /\?\d/.test(sql) ? [Object.fromEntries(v.map((x, i) => ['?' + (i + 1), x]))] : v; };
    const all = () => { const s = db.prepare(sql), before = db.prepare('SELECT total_changes() AS n').get().n;
      if (s.columns().length) { const results = s.all(...args()).map(row); return { success: true, results, meta: { changes: db.prepare('SELECT total_changes() AS n').get().n - before } }; }
      const r = s.run(...args()); return { success: true, results: [], meta: { changes: Number(r.changes), last_row_id: Number(r.lastInsertRowid) } }; };
    return { bind: (...b) => stmt(sql, b), all: async () => all(), run: async () => all(), now: all,
      first: async c => { const r = all().results[0]; return r ? (c ? r[c] : r) : null; } }; };
  return { prepare: sql => stmt(sql, []), exec: async sql => { db.exec(sql); return {}; },
    batch: async l => { db.exec('BEGIN'); try { const r = l.map(s => s.now()); db.exec('COMMIT'); return r; } catch (e) { db.exec('ROLLBACK'); throw e; } } };
}
function kv() { const m = new Map();
  return { get: async k => m.has(k) ? m.get(k) : null, put: async (k, v) => { m.set(k, v); }, delete: async k => { m.delete(k); },
    list: async (o = {}) => ({ keys: [...m.keys()].filter(k => k.startsWith(o.prefix || '')).sort().map(name => ({ name })), list_complete: true }) }; }

// every call the worker makes to the outside
async function outside(url) {
  const u = new URL(url && url.url || url);
  if (u.host === 'texttospeech.googleapis.com' && u.pathname === '/v1beta1/text:synthesize')
    return Response.json({ audioContent: fs.readFileSync(path.join(HERE, 'oren2/cf/public/sfx', fs.readdirSync(path.join(HERE, 'oren2/cf/public/sfx')).filter(f => f.endsWith('.mp3')).sort()[0])).toString('base64') });
  throw new Error('local preview: no call to ' + u.host);
}

function prTree(n) {
  if (!/^\d+$/.test(n || '')) throw new Error('--pr needs a number');
  const dir = path.join(fs.mkdtempSync(path.join(os.tmpdir(), 'preview-')), 'pr-' + n), git = (...a) => execFileSync('git', ['-C', HERE, ...a], { encoding: 'utf8' }).trim();
  git('fetch', '--quiet', 'origin', `pull/${n}/head`); const sha = git('rev-parse', 'FETCH_HEAD');
  git('worktree', 'add', '--quiet', '--detach', dir, sha); return dir;
}

async function main(argv) {
  const o = { port: '8788' };
  for (let i = 0; i < argv.length; i++) { const a = argv[i]; if (a === '--no-build') o.nobuild = 1; else if ((a === '--pr' || a === '--port') && argv[i + 1]) o[a.slice(2)] = argv[++i]; else { console.error('unknown option ' + a); return process.exit(2); } }
  const root = o.pr ? prTree(o.pr) : HERE, game = path.join(root, 'oren2');
  if (!o.nobuild) for (const f of ['build_talents.py', 'cf/tools/make_worker.py']) execFileSync('python3', [f], { cwd: game, stdio: ['ignore', 'ignore', 'inherit'], env: { ...process.env, ...(o.pr ? { BUILD_ID: '1' } : {}) } });   // the deployed build carries a build id; this checkout's committed copy does not
  const alone = (await import(pathToFileURL(path.join(game, 'cf/dist/_worker.js')).href)).default, dir = path.join(game, 'cf/dist/site');
  const worker = fs.existsSync(dir) ? site(dir, alone) : alone;   // --pr of a branch from before #6242: its worker still serves the page itself
  const env = { DB: d1(), SAVES: kv(), LOG_READ_KEY: 'local', GOOGLE_TTS_KEY: 'local' };
  for (const d of [path.join(game, 'cf/migrations'), path.join(root, 'tools/console/migrations')])     // the same files, in the same order, as deploy.sh
    for (const f of fs.existsSync(d) ? fs.readdirSync(d).filter(f => f.endsWith('.sql')).sort() : [])
      try { await env.DB.exec(fs.readFileSync(path.join(d, f), 'utf8')); } catch (e) { console.error(`migration ${f}: ${e.message}`); }
  globalThis.fetch = outside;
  const srv = http.createServer(async (q, r) => {
    try {
      const parts = []; for await (const c of q) parts.push(c);
      const body = q.method === 'GET' || q.method === 'HEAD' ? undefined : Buffer.concat(parts);
      const headers = Object.entries(q.headers).flatMap(([k, v]) => [].concat(v).map(x => [k, x]));
      const w = await worker.fetch(new Request(`http://${q.headers.host}${q.url}`, { method: q.method, headers, body }), env, { waitUntil: p => { Promise.resolve(p).catch(() => {}); } });
      const h = {}; w.headers.forEach((v, k) => { if (k !== 'set-cookie') h[k] = v; }); const ck = w.headers.getSetCookie(); if (ck.length) h['set-cookie'] = ck;
      r.writeHead(w.status, h); r.end(Buffer.from(await w.arrayBuffer()));
    } catch (e) { console.error(q.method, q.url.split('?')[0], e.message); r.writeHead(500); r.end('worker error'); }
  });
  srv.on('error', e => { console.error('STOPPED: ' + e.message); process.exit(1); });
  srv.listen(+o.port, 'localhost', () => {
    let sha = '?'; try { sha = execFileSync('git', ['-C', root, 'rev-parse', '--short', 'HEAD'], { encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'] }).trim(); } catch (e) {}
    console.log(`PREVIEW READY http://localhost:${srv.address().port} ${sha}`); });
}

module.exports = { outside };
if (require.main === module) main(process.argv.slice(2)).catch(e => { console.error('STOPPED: ' + e.message); process.exit(1); });
