"""#2240 the Factory's drop client: a synthetic document goes to a fake drop server and is read back by a fake 'Dot'; the document text and the key are never printed;
no key / bad name / big document = nothing sent. Fakes only (a local http server). Run: python3 tools/runner/test_dot_drop.py"""
import http.server, os, sys, threading
os.environ["OREN_TEST"] = "1"
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import dot_drop as D

KEY, DOT, STORE = "dropw_" + "w" * 40, "dotk_" + "d" * 40, {}
class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def _go(self, code, body=b""): self.send_response(code); self.send_header("content-length", str(len(body))); self.end_headers(); self.wfile.write(body)
    def do_PUT(self):
        n = int(self.headers.get("content-length", 0)); b = self.rfile.read(n)
        if self.headers.get("x-drop-key") != KEY: return self._go(401)
        STORE[self.path] = b; self._go(200)
    def do_DELETE(self):
        if self.headers.get("x-drop-key") != KEY: return self._go(401)
        STORE.pop(self.path, None); self._go(200)
    def do_GET(self):
        if self.headers.get("authorization") != "Bearer " + DOT: return self._go(401)
        self._go(200, STORE[self.path]) if self.path in STORE else self._go(404)
srv = http.server.HTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
site = "http://127.0.0.1:%d" % srv.server_port
DOC = "SYNTHETIC-DOC-2240 שורה"; lines = []
import urllib.request

assert D.call("PUT", "t-1", DOC, key=KEY, site=site) == (200, "ok")
r = urllib.request.urlopen(urllib.request.Request(site + "/api/drop/t-1", headers={"authorization": "Bearer " + DOT})); assert r.read().decode("utf-8") == DOC, "the Dot reads it back"
assert D.call("PUT", "t-1", DOC, key="wrong" * 10, site=site)[0] == 401, "wrong key refused"
assert D.call("PUT", "t-1", DOC, key="short", site=site)[0] == 0 and not STORE.get("/api/drop/t-2"), "short/no key: nothing sent"
assert D.call("PUT", "Bad Name", DOC, key=KEY, site=site)[0] == 0 and D.call("PUT", "ok", "x" * 200001, key=KEY, site=site)[0] == 0 and D.call("PUT", "ok", "", key=KEY, site=site)[0] == 0
assert D.call("DELETE", "t-1", key=KEY, site=site)[0] == 200 and "/api/drop/t-1" not in STORE, "delete = the undo"
# the CLI line never holds the document or the key
f = Path(__import__("tempfile").mkdtemp()) / "d.txt"; f.write_text(DOC, encoding="utf-8")
rc = D.main(["put", "t-2", str(f)], out=lines.append, key=KEY, site=site); assert rc == 0 and "done" in lines[0] and "SYNTHETIC" not in lines[0] and KEY not in lines[0], lines
assert D.main(["put"], out=lines.append) == 2 and D.main(["bogus", "x"], out=lines.append) == 2
assert D.main(["put", "t-3", str(f)], out=lines.append, key="short", site=site) == 1
print("test_dot_drop: ok")
