"""#5728: the agent command tools/console_key.py: it makes a console-site key and stores it by name through the site's write-only route; the value is never shown.
Runs against the REAL built console worker (tools/console/make_console_worker.py) behind a small local node server with an in-memory database, plus two bad servers. No outside network.
Run: python3 tools/test_console_key.py"""
import http.server, json, os, stat, subprocess, sys, tempfile, threading, urllib.error, urllib.request
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
CMD = ROOT / "tools" / "console_key.py"
TMP = Path(tempfile.mkdtemp(prefix="t5728key-"))
TOKEN, SEAL, W = "cst_" + "t" * 40, "seal-secret-of-the-test", "CONSOLE_WATCH_KEY"
KEEP = {k: v for k, v in os.environ.items() if k.lower() not in ("http_proxy", "https_proxy", "all_proxy")}

r = subprocess.run([sys.executable, str(ROOT / "tools/console/make_console_worker.py")], capture_output=True, text=True, encoding="utf-8", env={**KEEP, "CONSOLE_WORKER_OUT": str(TMP / "_worker.mjs")})
assert r.returncode == 0, r.stderr
(TMP / "serve.mjs").write_text("""
import http from 'node:http'; import { DatabaseSync } from 'node:sqlite'; import m from './_worker.mjs';
const sq = new DatabaseSync(':memory:'); let hits = 0;
const st = sql => { let a = []; return { bind(...x) { a = x; return this; }, async run() { const r = sq.prepare(sql).run(...a); return { meta: { changes: r.changes } }; }, async all() { return { results: sq.prepare(sql).all(...a) }; }, async first() { return sq.prepare(sql).get(...a) || null; } }; };
const env = { DB: { prepare: st, exec: async q => { sq.exec(q); } }, CONSOLE_STORE_TOKEN: '%s', CONSOLE_STORE_SEAL: '%s', CONSOLE_SUBSCRIBE_KEY: 'set-by-the-owner' };
const s = http.createServer((q, a) => { let b = ''; q.on('data', d => b += d); q.on('end', async () => {
  if (q.url === '/hits') return a.end(String(hits)); hits++;
  if (q.url === '/dump') return a.end(JSON.stringify(sq.prepare('SELECT * FROM site_keys').all()));
  const r = await m.fetch(new Request('https://sw.test' + q.url, { method: q.method, headers: q.headers, ...(q.method === 'POST' ? { body: b } : {}) }), env);
  a.writeHead(r.status, { 'content-type': 'application/json' }); a.end(await r.text()); }); });
s.listen(0, '127.0.0.1', () => console.log(s.address().port));
""" % (TOKEN, SEAL), encoding="utf-8")
node = subprocess.Popen(["node", str(TMP / "serve.mjs")], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding="utf-8")

class Bad(http.server.BaseHTTPRequestHandler):
    """/moved = a redirect to the real site; /broken = a 500 that echoes what it got (the worst error page)."""
    to = ""
    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("content-length") or 0))
        if self.path.startswith("/moved"): self.send_response(302); self.send_header("location", Bad.to + "/api/console/key-store"); self.end_headers(); return
        self.send_response(500); self.end_headers(); self.wfile.write(body + str(self.headers).encode())
    def log_message(self, *a): pass
bad = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Bad); threading.Thread(target=bad.serve_forever, daemon=True).start()
NOPROXY = urllib.request.build_opener(urllib.request.ProxyHandler({}))

def get(path, key=""):
    try:
        with NOPROXY.open(urllib.request.Request(SITE + path, headers={"x-console-key": key} if key else {}), timeout=20) as a: return a.status, a.read().decode()
    except urllib.error.HTTPError as e: return e.code, ""

def home(url=None, token=TOKEN):
    h = Path(tempfile.mkdtemp(prefix="h5728-", dir=TMP))
    if url: (h / "console_key_store.json").write_text(json.dumps({"url": url, "token": token}), encoding="utf-8")
    return h
def files(h): return sorted(str(p.relative_to(h)).replace(os.sep, "/") for p in h.rglob("*") if p.is_file())
SHOWN = []
def run(h, *args):
    p = subprocess.run([sys.executable, "-B", str(CMD), *args], capture_output=True, text=True, encoding="utf-8", env={**KEEP, "OREN_HOME": str(h)}, timeout=60)
    SHOWN.append(p.stdout + p.stderr); return p.returncode, p.stdout + p.stderr

try:
    SITE = "http://127.0.0.1:%s" % node.stdout.readline().strip(); Bad.to = SITE
    # 1. without the token: nothing is sent, nothing is written, and it names the ONE owner command
    h = home(); rc, o = run(h, W)
    assert rc == 1 and "Nothing changed" in o and "5728_console_key_store.py" in o and files(h) == [] and get("/hits")[1] == "0", (rc, o, files(h))
    # 2. it makes a key, stores it by name, keeps a private copy, and shows only the path
    h = home(SITE); rc, o = run(h, W); f = h / "console_keys" / W
    assert rc == 0 and files(h) == ["console_key_store.json", "console_keys/" + W], (rc, o, files(h))
    v1 = f.read_text(encoding="utf-8").strip()
    assert len(v1) >= 40 and str(f) in o, o
    assert sys.platform == "win32" or (stat.S_IMODE(f.stat().st_mode) == 0o600 and stat.S_IMODE(f.parent.stat().st_mode) == 0o700)
    assert get("/api/console/pc-watch", v1)[0] == 200 and get("/api/console/pc-watch", "x" + v1)[0] == 403, "the key really opens its door on the site"
    assert W in get("/dump")[1] and v1 not in get("/dump")[1]
    # 3. a second run never replaces it by accident; --replace does, on the site and here together
    rc, o = run(h, W); assert rc == 1 and "--replace" in o and "Nothing changed" in o and f.read_text(encoding="utf-8").strip() == v1 and get("/api/console/pc-watch", v1)[0] == 200, (rc, o)
    rc, o = run(h, W, "--replace"); v2 = f.read_text(encoding="utf-8").strip()
    assert rc == 0 and v2 != v1 and get("/api/console/pc-watch", v2)[0] == 200 and get("/api/console/pc-watch", v1)[0] == 403, (rc, o)
    # 4. refused names: the answer key, the sign key, an unknown one, and a name the owner set as a site secret: nothing changes here or there
    before = get("/dump")[1]
    for n in ("CONSOLE_ANSWER_KEY", "CONSOLE_SIGN_KEY", "CONSOLE_STORE_TOKEN", "SOMETHING_NEW", "CONSOLE_SUBSCRIBE_KEY"):
        for extra in ((), ("--replace",)):
            rc, o = run(h, n, *extra); assert rc == 1 and "Nothing changed" in o and n in o, (n, rc, o)
    assert get("/dump")[1] == before and files(h) == ["console_key_store.json", "console_keys/" + W]
    hits = get("/hits")[1]; rc, o = run(h, "../../escape"); assert rc == 2 and get("/hits")[1] == hits and files(h) == ["console_key_store.json", "console_keys/" + W], (rc, o)
    assert run(h, W, "--nope")[0] == 2
    # 5. a dead token: says the owner command, changes nothing
    h = home(SITE, "cst_" + "d" * 40); rc, o = run(h, W, "--replace"); assert rc == 1 and "5728_console_key_store.py" in o and files(h) == ["console_key_store.json"] and get("/dump")[1] == before, (rc, o)
    # 6. a redirect is not followed (the token would go to another address); an unclear answer is not reported as done or as refused, and its text is not shown
    B = "http://127.0.0.1:%d" % bad.server_address[1]; hits = get("/hits")[1]
    h = home(B + "/moved"); rc, o = run(h, W); assert rc == 1 and get("/hits")[1] == hits and files(h) == ["console_key_store.json"], (rc, o)
    h = home(B + "/broken"); rc, o = run(h, W); assert rc == 2 and "--replace" in o and files(h) == ["console_key_store.json"], (rc, o)
    h = home("http://sw-factory.example"); rc, o = run(h, W); assert rc == 1 and "https" in o and "Nothing changed" in o, (rc, o)
    # the owner script's live check, against the real route: an EMPTY request answers 400 to the right token, 403 to a wrong one, and stores nothing
    import importlib.util
    s = importlib.util.spec_from_file_location("owner5728", ROOT / "tools/owner_scripts/5728_console_key_store.py"); O = importlib.util.module_from_spec(s); s.loader.exec_module(O)
    os.environ["no_proxy"] = "127.0.0.1"
    A = O.agent(); assert A.post(SITE, TOKEN, {}) == (400, "name not allowed") and A.post(SITE, "wrong", {})[0] == 403 and get("/dump")[1] == before
    # 7. no output ever held a key, the token or the sealing secret
    for s in SHOWN:
        for v in (v1, v2, TOKEN, SEAL, "d" * 40, "ck_"): assert v not in s, "a value was shown: " + s
finally:
    node.kill(); bad.shutdown()
print("ok #5728 console key command")
