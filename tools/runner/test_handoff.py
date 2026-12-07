# Tests for handoff.py save/show (#923), fake gh + tmp dirs: python tools/runner/test_handoff.py
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")   # #229
os.environ["OREN_TEST"] = "1"   # #325
import base64, json, os, sys, tempfile
from pathlib import Path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import handoff as H

class Scrub:
    def __init__(self, ok=True): self.ok = ok
    def require(self):
        if not self.ok: raise RuntimeError("no names")
    def scrub(self, t): return t.replace("Secretname", "the kid")

class GH:
    def __init__(self, fail_put=False, branch=True, copy=None):
        self.calls, self.fail_put, self.branch, self.copy = [], fail_put, branch, copy
    def __call__(self, *a):
        self.calls.append(a); url = a[-1] if "-f" not in a else ""
        if "-X" in a and "PUT" in a:
            if self.fail_put: return 1, "boom"
            self.put = {a[i]: a[i + 1] for i in range(len(a) - 1) if a[i] == "-f"}
            return 0, "{}"
        if "-X" in a: return 0, "{}"
        if "git/ref/heads/state/roles" in a[1]: return (0, "{}") if self.branch else (1, "404")
        if "git/ref/heads/main" in a[1]: return 0, json.dumps({"object": {"sha": "abc"}})
        if "contents/" in a[1]:
            if self.copy is None: return 1, "404"
            return 0, json.dumps({"sha": "s1", "content": base64.b64encode(self.copy.encode()).decode()})
        return 1, ""

def deps(tmp, gh=None, scrub=None, max_lines=80):
    return dict(runs=Path(tmp) / "runs", gh=gh or GH(), repo="o/r", base="main", scrub=scrub or Scrub(), max_lines=max_lines,
                template=Path(tmp) / "tpl.md", home=Path(tmp) / "home", sleep=lambda s: None)

def live(tmp, role, text):
    p = H.live_path(role, Path(tmp) / "runs"); p.parent.mkdir(parents=True, exist_ok=True); p.write_text(text, encoding="utf-8")

with tempfile.TemporaryDirectory() as t:
    # save pushes the scrubbed text to state/roles, creating the branch from main when missing
    live(t, "inbox", "## Now\nSecretname asked for #5\n")
    gh = GH(branch=False); rc, line = H.save("inbox", deps(t, gh))
    assert rc == 0, line
    body = base64.b64decode([x for x in gh.calls[-1] if x.startswith("content=")][0][8:]).decode()
    assert "the kid" in body and "Secretname" not in body, body
    assert any("git/refs" in str(c) for c in gh.calls) and any("branch=state/roles" in c for c in gh.calls[-1])
    assert "docs/roles/inbox-state.md" in gh.calls[-1][3]
    # refuses: missing names list, over-long, play data, no file
    assert H.save("inbox", deps(t, scrub=Scrub(False)))[0] == 2
    live(t, "inbox", "x\n" * 5); assert H.save("inbox", deps(t, max_lines=3))[0] == 2
    live(t, "inbox", "see playlog numbers\n"); r = H.save("inbox", deps(t)); assert r[0] == 2 and "play data" in r[1]
    assert H.save("executor", deps(t))[0] == 2
    # #1488: text piped to save is never dropped silently: refused (rc 2, names the live file), nothing pushed; no piped text = as before
    live(t, "inbox", "## Now\nok\n"); gh = GH(); r = H.save("inbox", deps(t, gh), piped="new notes\n")
    assert r[0] == 2 and "piped" in r[1] and "inbox-state.md" in r[1] and "pushed" not in r[1] and not gh.calls, r
    assert H.save("inbox", deps(t), piped="  \n")[0] == 0 and H.save("inbox", deps(t), piped="")[0] == 0
    import io
    assert H.piped_text(io.StringIO("abc")) == "abc" and H.piped_text(None) == ""
    class _Tty(io.StringIO):
        def isatty(self): return True
    assert H.piped_text(_Tty("typed")) == ""                                    # a terminal is never read (it would wait)
    # #2719: an open stdin that never closes (Windows: select fails, read blocks) returns at once, and real piped text is still read
    import threading, time
    class _Open(io.StringIO):
        def __init__(self): super().__init__(); self.stop = threading.Event()
        def read(self, *a): self.stop.wait(30); return ""
    o = _Open(); t0 = time.time()
    assert H.piped_text(o) == "" and time.time() - t0 < 5; o.stop.set()
    assert H.save("inbox", deps(t), piped=H.piped_text(io.StringIO("new notes\n")))[0] == 2
    # a failed push keeps the live file and logs; the next save retries
    live(t, "inbox", "## Now\nok\n"); r = H.save("inbox", deps(t, GH(fail_put=True)))
    assert r[0] == 1 and H.live_path("inbox", Path(t) / "runs").exists() and "push failed" in (Path(t) / "runs" / "handoff.log").read_text()
    assert H.save("inbox", deps(t))[0] == 0
    # #1609: a failed call is logged with the call, its exit code and gh's error text (a token is never logged); transient failures are retried
    class Flaky:
        """fails the first `n` calls whose args contain `key` with rc 1 and `err`; everything else as GH."""
        def __init__(self, key, n, err="HTTP 502 Bad Gateway", owner=False):
            self.g, self.key, self.n, self.err, self.owner, self.calls = GH(), key, n, err, owner, 0
        def __call__(self, *a):
            if any(self.key in str(x) for x in a) and self.calls < self.n: self.calls += 1; return 1, self.err
            return self.g(*a)
    logp = Path(t) / "runs" / "handoff.log"
    live(t, "inbox", "## Now\nok\n"); logp.write_text("")
    f = Flaky("-X", 2); r = H.save("inbox", deps(t, f))          # the write fails twice, then works: retried, ok
    assert r[0] == 0 and f.calls == 2, (r, f.calls)
    log = logp.read_text(); assert "exit 1" in log and "502 Bad Gateway" in log and "PUT" in log and "contents/docs/roles/inbox-state.md" in log, log
    logp.write_text(""); f = Flaky("git/ref/heads/state/roles", 9, err="HTTP 403 rate limit ghs_SECRET123abc Bearer abc.def")   # a failing read, never recovers
    r = H.save("inbox", deps(t, f)); assert r[0] == 1
    log = logp.read_text(); assert "git/ref/heads/state/roles" in log and "exit 1" in log and "rate limit" in log, log
    assert "ghs_SECRET123abc" not in log and "abc.def" not in log, log      # no token in the log
    assert f.calls == 3, f.calls                                            # tried 3 times, then gave up
    # no main sha: the branch is missing (404) and the failing read of main is logged too
    logp.write_text(""); f = Flaky("git/ref/heads/main", 99, err="HTTP 500"); g = GH(branch=False); f.g = g
    r = H.save("inbox", deps(t, f)); assert r[0] == 1 and "no main sha" in r[1] and "HTTP 500" in logp.read_text()
    # a missing state branch (404) is expected: no retry, no failure line
    logp.write_text(""); g = GH(branch=False); r = H.save("inbox", deps(t, g)); assert r[0] == 0 and "exit" not in logp.read_text(), logp.read_text()
    # an App token problem falls back to the owner login (gh_owner), once, and says so
    logp.write_text(""); seen = []
    app = lambda *a: (1, "HTTP 401 Bad credentials")
    owner = lambda *a: (seen.append(a), GH()(*a))[1]
    r = H.save("inbox", {**deps(t, app), "gh_owner": owner}); assert r[0] == 0 and seen, r
    assert "owner login" in logp.read_text() and "Bad credentials" in logp.read_text(), logp.read_text()
    # retry waits are 1 s then 3 s (injected sleep)
    waits = []; f = Flaky("-X", 2); H.save("inbox", {**deps(t, f), "sleep": waits.append}); assert waits == [1, 3], waits
    # show: live, then branch copy, then template, then private notes
    live(t, "inbox", "LIVE\n")
    assert H.show("inbox", deps(t, GH(copy="BRANCH"))).strip() == "LIVE"
    H.live_path("inbox", Path(t) / "runs").unlink()
    assert H.show("inbox", deps(t, GH(copy="BRANCH"))).strip() == "BRANCH"
    Path(t, "tpl.md").write_text("TEMPLATE", encoding="utf-8")
    assert H.show("inbox", deps(t, GH())).strip() == "TEMPLATE"
    pp = H.private_path("inbox", Path(t) / "home"); pp.parent.mkdir(parents=True); pp.write_text("PRIVATE", encoding="utf-8")
    out = H.show("inbox", deps(t, GH())); assert out.index("TEMPLATE") < out.index("PRIVATE")
print("ok")
