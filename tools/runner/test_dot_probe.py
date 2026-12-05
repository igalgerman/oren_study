#!/usr/bin/env python3
"""#2305 the dot's first real read proof: ONE GET /api/log/health with DOT_READ_KEY, only the status code is reported, one audit line (private home),
no key / body / play data anywhere in the output or the audit. Fake opener, synthetic data only. Run: python3 tools/runner/test_dot_probe.py"""
import json, os, sys, tempfile, urllib.error
from pathlib import Path
os.environ["OREN_TEST"] = "1"
H = Path(tempfile.mkdtemp(prefix="probe-home-")); os.environ["OREN_HOME"] = str(H)
sys.path.insert(0, str(Path(__file__).resolve().parent))
import dot_probe as P

fails = []
def check(c, m):
    if not c: fails.append(m); print("FAIL", m)
KEY = "k" * 40
seen = []
class R:
    status = 200
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def read(self, *a): return b'{"play":"SECRET-BODY kid said banana"}'
def ok(req, timeout=0): seen.append(req); return R()
def deny(req, timeout=0): raise urllib.error.HTTPError(req.full_url, 403, "no", {}, None)
def down(req, timeout=0): raise OSError("net")

out = []
rc = P.main([], out=out.append, key=KEY, opener=ok)
req = seen[0]
check(rc == 0 and out == ["dot read proof: GET /api/log/health -> HTTP 200"], f"200 reported as one line: {out}")
check(req.get_method() == "GET" and req.full_url.endswith("/api/log/health") and "?" not in req.full_url, "one GET, no query (key never in the URL)")
check(req.get_header("Authorization") == "Bearer " + KEY, "key goes in the Authorization header")
text = " ".join(out)
check("SECRET-BODY" not in text and "banana" not in text and KEY not in text, "no body, no key in the output")
rows = [json.loads(l) for l in (H / "audit" / "dot_ops.jsonl").read_text().splitlines()]
check(len(rows) == 1 and rows[0]["op"] == "health_probe" and rows[0]["result"] == "done" and "200" in rows[0]["why"], f"one audit line: {rows}")
check(KEY not in json.dumps(rows) and "SECRET" not in json.dumps(rows), "no key or body in the audit")
out.clear(); rc = P.main([], out=out.append, key=KEY, opener=deny)
check(rc == 1 and out == ["dot read proof: GET /api/log/health -> HTTP 403"], f"403 reported as the code only: {out}")
out.clear(); rc = P.main([], out=out.append, key=KEY, opener=down)
check(rc == 1 and "no answer" in out[0] and KEY not in out[0], f"no answer: {out}")
n = len(seen); out.clear(); rc = P.main([], out=out.append, key="short", opener=ok)
check(rc == 1 and len(seen) == n and "DOT_READ_KEY" in out[0] and "short" not in out[0], f"a missing/short key makes no request: {out}")
check(P.main(["--bogus"], out=out.append, key=KEY, opener=ok) == 2, "unknown flag -> exit 2")
rows = (H / "audit" / "dot_ops.jsonl").read_text().splitlines()
check(len(rows) == 4, f"every real try (200, 403, no answer, no key) has an audit line: {len(rows)}")
print("FAILED" if fails else "OK", len(fails)); sys.exit(1 if fails else 0)
