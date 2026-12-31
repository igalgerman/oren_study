#!/usr/bin/env python3
"""#6803: walk the WHOLE production path of cf/tools/deploy.sh in a copy of this checkout with fake network commands, up to the upload.
  python3 oren2/ci/deploy_path.py [<repo root>]   -> one line `PASS: ...` / `FAIL: <why>`, exit 0 / 1 (2 = not on Linux)
Nothing reaches Cloudflare: `curl` and `npx` are fakes first on PATH, the Cloudflare API is a local server (env CF_API), every other
address goes to a dead proxy, and no real token or name is passed on. The fakes refuse a call without the token, like the real service.
After the upload the built worker is asked for the old console addresses (302 / 410, #3733).
Used by tools/test_game_deploy_path.py (on the exported game tree) and by deploy.yml's preview-main job, which posts the result as the
commit status `deploy-path` (tools/split/deploy_flip.py --check reads it)."""
import json, os, shutil, subprocess, sys, tempfile, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

TOKEN = "walk-token"
UPLOADED = "https://walk.oren-game.pages.dev"
NAME = {"he": "בדיקה", "he_nikud": "בְּדִיקָה", "en": "Walk"}      # never a real name; a real-name build takes the same path

FAKE_CURL = f"""#!/usr/bin/env python3
import json, os, sys
a = sys.argv[1:]
if "Authorization: Bearer {TOKEN}" not in a or not any(x.startswith("https://api.cloudflare.com/") for x in a): sys.exit(22)
body = a[a.index("-d") + 1] if "-d" in a else ""
with open(os.environ["WALK_LOG"], "a", encoding="utf-8") as f: f.write(json.dumps({{"url": a[-1], "body": body}}) + "\\n")
print(json.dumps({{"success": True, "result": [{{"results": [{{"n": 7}}]}}]}}))
"""
FAKE_NPX = f"""#!/usr/bin/env python3
import os, shutil, sys
a = sys.argv[1:]
if os.environ.get("CLOUDFLARE_API_TOKEN") != "{TOKEN}" or a[2:4] != ["pages", "deploy"] or not os.path.isfile(os.path.join(a[4], "_worker.js")):
    print("ERROR: not a Pages upload of a built folder"); sys.exit(1)
shutil.copyfile(os.path.join(a[4], "_worker.js"), os.environ["WALK_WORKER"])
print("Deployment complete! Take a peek over at {UPLOADED}")
"""
# the old console addresses -> the answer of today's worker (#3733)
ASK_WORKER = """
const w = (await import('./worker.mjs')).default;
const want = { '/console': 302, '/console/': 302, '/console.webmanifest': 302, '/mcp': 410, '/oauth/token': 410,
  '/.well-known/oauth-authorization-server': 410, '/api/gh-webhook': 410, '/api/gh-events': 410, '/api/console/x': 410 };
const bad = [];
for (const [p, s] of Object.entries(want)) {
  const r = await w.fetch(new Request('https://walk.oren-game.pages.dev' + p), {}, { waitUntil() {} });
  if (r.status !== s) bad.push(p + ' ' + r.status + ' not ' + s);
}
if (bad.length) { console.log(bad.join(', ')); process.exit(1); }
"""

class FakeCloudflare(BaseHTTPRequestHandler):
    """The API calls of deploy_ci.py (dbguard, voice): the game database and the two voice databases, all bound already."""
    IDS = {"oren-game": "walk-db", "oren-game-voice1": "walk-v1", "oren-game-voice2": "walk-v2"}

    def log_message(self, *a): pass

    def do_GET(self):
        if self.headers.get("authorization") != "Bearer " + TOKEN: return self.answer(403, {"success": False})
        path = self.path.partition("?")[0]
        if path.endswith("/d1/database"):
            return self.answer(200, {"success": True, "result": [{"name": n, "uuid": i} for n, i in self.IDS.items() if self.path.endswith("name=" + n)]})
        if path.endswith("/pages/projects/oren-game"):
            d1 = {b: {"id": self.IDS[n]} for b, n in (("DB", "oren-game"), ("VOICE1", "oren-game-voice1"), ("VOICE2", "oren-game-voice2"))}
            return self.answer(200, {"success": True, "result": {"deployment_configs": {"production": {"d1_databases": d1}}}})
        return self.answer(404, {"success": False})

    def answer(self, status, body):
        data = json.dumps(body).encode()
        self.send_response(status); self.send_header("content-type", "application/json"); self.send_header("content-length", str(len(data))); self.end_headers()
        self.wfile.write(data)

def walk(root):
    """-> (ok, one line, {"log": deploy.sh output, "sql": [the SQL sent to the database]})."""
    root, info = Path(root).resolve(), {"log": "", "sql": []}
    tmp = Path(tempfile.mkdtemp(prefix="deploy-path-"))
    server = ThreadingHTTPServer(("127.0.0.1", 0), FakeCloudflare)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        tree, fake = tmp / "tree", tmp / "bin"
        skip = shutil.ignore_patterns("node_modules", ".tmp", ".runs", "dist", "__pycache__")
        for d in ("oren2", "tools"):                       # the build writes into the tree: always a copy
            if (root / d).is_dir(): shutil.copytree(root / d, tree / d, ignore=skip)
        # a committed checkout, as on the runner: build_talents.py compares index.html with HEAD (#791)
        git = ["git", "-C", str(tree), "-c", "user.name=walk", "-c", "user.email=walk@localhost", "-c", "commit.gpgsign=false", "-c", "core.hooksPath=" + os.devnull]
        for args in (["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "walk"]): subprocess.run(git + args, check=True, capture_output=True, timeout=120)
        fake.mkdir()
        for name, text in (("curl", FAKE_CURL), ("npx", FAKE_NPX)):
            (fake / name).write_text(text, encoding="utf-8"); (fake / name).chmod(0o755)
        calls, worker = tmp / "curl.jsonl", tmp / "worker.mjs"
        env = {"PATH": str(fake) + os.pathsep + os.environ.get("PATH", ""), "HOME": str(tmp), "PYTHONUTF8": "1",
               "DEPLOY_ENABLED": "1", "DEPLOY_BRANCH": "main", "KID_NAME": json.dumps(NAME), "KID_NAME_REQUIRED": "1",
               "CLOUDFLARE_API_TOKEN": TOKEN, "CF_API": f"http://127.0.0.1:{server.server_port}", "WALK_LOG": str(calls), "WALK_WORKER": str(worker),
               "HTTP_PROXY": "http://127.0.0.1:9", "HTTPS_PROXY": "http://127.0.0.1:9", "NO_PROXY": "127.0.0.1,localhost"}
        env.update({k: os.environ[k] for k in ("LD_LIBRARY_PATH", "LANG", "LC_ALL") if k in os.environ})   # setup-python's python needs the first
        r = subprocess.run(["bash", "cf/tools/deploy.sh"], cwd=tree / "oren2", env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600)
        info["log"] = r.stdout + r.stderr
        if calls.exists():
            for line in calls.read_text(encoding="utf-8").splitlines():
                body = json.loads(line)["body"]
                if body: info["sql"].append(json.loads(body).get("sql", ""))
        last = (r.stdout.strip().splitlines() or [""])[-1]
        if r.returncode or last != "ok " + UPLOADED:
            why = last or (r.stderr.strip().splitlines() or ["no output"])[-1]
            return False, f"FAIL: the production deploy path stops (exit {r.returncode}): {why}"[:300], info
        (tmp / "ask.mjs").write_text(ASK_WORKER, encoding="utf-8")
        n = subprocess.run(["node", "ask.mjs"], cwd=tmp, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
        if n.returncode:
            return False, f"FAIL: the built worker answers the old console addresses wrong: {(n.stdout or n.stderr).strip()}"[:300], info
        return True, "PASS: the production deploy path runs up to the upload; old console addresses answer 302 / 410", info
    finally:
        server.shutdown(); server.server_close()
        shutil.rmtree(tmp, ignore_errors=True)

def main(argv):
    if os.name == "nt": print("FAIL: deploy_path runs on Linux only (CI, cloud): on Windows the fake npx would not be used"); return 2
    ok, line, info = walk(argv[0] if argv else Path(__file__).resolve().parents[2])
    if not ok: print(info["log"][-3000:], file=sys.stderr)
    print(line)
    return 0 if ok else 1

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
