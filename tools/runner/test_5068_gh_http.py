"""#5068 (pure: a fake connection, no network): a plain read over the open connection answers exactly what `gh api -i` prints, and everything else is left to the real gh.
Run: python3 tools/runner/test_5068_gh_http.py"""
import gzip, http.client, os, sys, tempfile
os.environ["OREN_TEST"] = "1"; os.environ.setdefault("RUNNER_RUNS", tempfile.mkdtemp())
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import gh_http as H, ghcache as G

class R:
    def __init__(s, st, body=b"", hs=()): s.status, s.reason, s._b, s._h = st, {200: "OK", 304: "Not Modified"}.get(st, "x"), body, list(hs)
    def getheaders(s): return s._h
    def read(s): return s._b
class Conn:
    """Answers the queue of replies; an exception in the queue is raised by getresponse."""
    made = []
    def __init__(s, replies): s.q, s.asked, s.sock = replies, [], None; Conn.made.append(s)
    def request(s, m, p, headers=None): s.asked.append((m, p, headers))
    def getresponse(s):
        x = s.q.pop(0)
        if isinstance(x, Exception): raise x
        return x
    def close(s): pass
def fresh(): H._tl.c = None; H._bad.update(n=0, until=0.0); Conn.made.clear()
ENV = {"GH_TOKEN": "t"}; P = "repos/o/r/issues/5"; CMD = ["gh", "api", "-i", P]
ET = 'W/"abc"'; COND = ["gh", "api", "-i", "-H", f"If-None-Match: {ET}", P]

# 1. 200: the text ghcache reads (status, headers, body), the token only to GitHub's host, one open connection for two reads
fresh(); q = [R(200, '[{"title":"שלום"}]'.encode(), [("ETag", ET), ("Link", '<x>; rel="next"')]), R(304)]
p = H.get(CMD, ENV, connect=lambda t: Conn(q))
st, hs, body = G.split_headers(p.stdout + p.stderr)
assert (p.returncode, st, hs["etag"], hs["link"], body) == (0, 200, ET, '<x>; rel="next"', '[{"title":"שלום"}]'), p
p = H.get(COND, ENV, connect=lambda t: Conn(q))
assert (p.returncode, G.split_headers(p.stdout + p.stderr)[0], p.stderr) == (1, 304, "gh: HTTP 304\n") and len(Conn.made) == 1
assert Conn.made[0].asked[1][:2] == ("GET", "/" + P) and Conn.made[0].asked[1][2]["If-None-Match"] == ET and Conn.made[0].asked[1][2]["Authorization"] == "token t" and H.HOST == "api.github.com"

fresh(); z = H.get(CMD, ENV, connect=lambda t: Conn([R(200, gzip.compress("[שלום]".encode()), [("Content-Encoding", "gzip")])]))
assert G.split_headers(z.stdout)[2] == "[שלום]" and Conn.made[0].asked[0][2]["Accept-Encoding"] == "gzip"      # the same request as gh's: else GitHub gives another ETag

# 2. what is left to the real gh, without a request: writes, fields, other commands, placeholders, GraphQL, no token, a proxy, --jq with no condition, inside a test with no fake
never = lambda t: (_ for _ in ()).throw(AssertionError("a request was made"))
left = [["gh", "api", "-i", "-X", "POST", P], ["gh", "api", "-i", "-f", "a=b", P], ["gh", "api", P], ["gh", "pr", "view", "5"], ["gh", "api", "-i", "repos/{owner}/{repo}/issues"], ["gh", "api", "-i", "graphql"],
        ["gh", "api", "-i", "https://evil.example/repos/o/r"], ["gh", "api", "-i", "--jq", ".x", P], ["gh", "api", "-i", "-H", "Accept: x", P], ["gh", "api", "-i", P + "\r\nX: y"], ["git", "status"]]
bad = [c for c in left if H.get(c, ENV, connect=never) is not None]
assert not bad, ("commands that must run the real gh", bad)
assert H.get(CMD, {}, connect=never) is None and H.get(CMD, {**ENV, "HTTPS_PROXY": "p"}, connect=never) is None and H.get(CMD, ENV) is None

# 3. an error status, and a --jq read with new data: the real gh answers (its own words, its own jq); a --jq read with nothing new is answered here
for st in (301, 401, 403, 404, 429, 500, 502):
    fresh(); assert H.get(CMD, ENV, connect=lambda t: Conn([R(st, b"{}")])) is None, st
JQ = COND[:-1] + ["--jq", ".x", P]
fresh(); assert H.get(JQ, ENV, connect=lambda t: Conn([R(200, b"{}")])) is None
fresh(); assert H.get(JQ, ENV, connect=lambda t: Conn([R(304)])).returncode == 1

# 4. a connection the server closed is opened again once; three failed reads in a row = the real gh for a while, then tried again
fresh(); qs = [[R(200, b"[]"), http.client.RemoteDisconnected("closed")], [R(200, b"[1]")]]
mk = lambda t: Conn(qs.pop(0))
assert H.get(CMD, ENV, connect=mk).stdout.endswith("[]") and H.get(CMD, ENV, connect=mk).stdout.endswith("[1]") and len(Conn.made) == 2
fresh(); clock = [1000.0]; dead = lambda t: Conn([OSError("no net")])
for _ in range(3): assert H.get(CMD, ENV, connect=dead, now=lambda: clock[0]) is None
assert H.get(CMD, ENV, connect=never, now=lambda: clock[0]) is None, "out of the way"
clock[0] += H.BAD_S + 1; assert H.get(CMD, ENV, connect=lambda t: Conn([R(200, b"[]")]), now=lambda: clock[0]).returncode == 0

# 5. the command the cache really builds is one this module understands
assert H.parse(G._page_cmd("repos/o/r/pulls?state=open", True, None, 2, ET)) == ("/repos/o/r/pulls?state=open&per_page=100&page=2", ET, False)
# the real gh gets the time that is left, not the whole budget again; a call that is not a plain read, and one without a limit, stay as they were
got, keep = [], H.get
for name, answer, plain, to, want in (("slow miss", None, True, 60, [45]), ("nothing left", None, True, 10, [1]), ("no limit", None, True, None, [None]), ("not a read", "never", False, 60, [60]), ("answered", "text", True, 60, [])):
    t = [0.0]; got.clear()
    def fake_get(*a): t[0] += 15; return answer
    H.get = fake_get; r = H.first(["gh"], {}, to, plain, lambda s: got.append(s) or "real", clock=lambda: t[0])
    assert got == want and r == ("real" if want else "text"), (name, got, r)
H.get = keep
print("ok #5068 gh_http: same text as gh api -i, everything else left to gh")
