"""#5758: the store of free 304 answers is bigger than one pass needs and drops the least recently USED file, not the oldest written. Run: python3 tools/runner/test_5758_etag_keep.py"""
import os, sys, tempfile, time; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ghcache as G
T = time.time()
U = lambda n: ["gh", "api", f"repos/{G.REPO}/issues/{n}/comments"]
def gh(cmd):
    if any("If-None-Match" in a for a in cmd): return 1, 'HTTP/2.0 304 Not Modified\r\netag: "e"\r\n\r\ngh: HTTP 304'
    return 0, 'HTTP/2.0 200 OK\r\netag: "e"\r\n\r\n[{"id":1}]'
def read(n):
    c = U(n); return G.cond_run(c, G.cond_plan(c), "app", lambda: gh(c), caller="t")
f = lambda n: G._etag_path("app", U(n), 1)
def unstamp(): (G.ETAGS / "pruned").unlink(missing_ok=True)

assert G.ETAG_KEEP >= 5000, "24 lanes read about 500 different answers in 50 s: 400 files lasted 70 s, less than one pass"
G.ETAG_KEEP = 3
for n in (1, 2, 3): read(n); os.utime(f(n), (T - 1000 + n, T - 1000 + n))
assert read(1) == (0, '[{"id":1}]') and f(1).stat().st_mtime > T - 10, "a 304 marks the file as used"
unstamp(); read(4)
assert [n for n in (1, 2, 3, 4) if f(n).exists()] == [1, 3, 4], "2 is the least recently used; 1 is the oldest written but still in use"
# at most one count per ETAG_PRUNE_S, whoever writes; then the store is back at its size
read(5); read(6)
assert len(list(G.ETAGS.glob("*.json"))) == 5, "inside ETAG_PRUNE_S nothing is counted"
for x in G.ETAGS.glob("*.json"): os.utime(x, (T - 500, T - 500))       # files written in one clock tick have the same mtime: 7 must be the newest for sure
os.utime(G.ETAGS / "pruned", (T - 61, T - 61)); read(7)
assert len(list(G.ETAGS.glob("*.json"))) == 3 and f(7).exists()
# the purge of stored error answers opens only files small enough to be one
import json
err = json.dumps({"etag": '"x"', "out": ("API rate limit exceeded " + chr(0x1F600) * 2000)[:2000], "ts": T})      # one emoji = 12 bytes as JSON
assert len(err) < G.ETAG_ERR_MAX, "the longest error answer is still opened"
f(8).write_text(err, encoding="utf-8"); f(9).write_text(json.dumps({"etag": '"x"', "out": "x" * G.ETAG_ERR_MAX, "ts": T}), encoding="utf-8")
assert G.purge_rate_limited() == 1 and not f(8).exists() and f(9).exists()
print("ok")
