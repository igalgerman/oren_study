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
    # #2964: save keeps the state on this PC: no GitHub call at all (the fake gh records every call and fails the test on any)
    live(t, "inbox", "## Now\nSecretname asked for #5\n")
    gh = GH(); rc, line = H.save("inbox", deps(t, gh))
    assert rc == 0 and "locally" in line, line
    assert not gh.calls, gh.calls
    assert "Secretname" in H.live_path("inbox", Path(t) / "runs").read_text()      # the live file stays the state
    assert not hasattr(H, "push") and not hasattr(H, "STATE_BRANCH")
    # refuses: missing names list, over-long, play data, no file
    assert H.save("inbox", deps(t, scrub=Scrub(False)))[0] == 2
    live(t, "inbox", "x\n" * 5); assert H.save("inbox", deps(t, max_lines=3))[0] == 2
    live(t, "inbox", "see playlog numbers\n"); r = H.save("inbox", deps(t)); assert r[0] == 2 and "play data" in r[1]
    assert H.save("executor", deps(t))[0] == 2
    # #1488: text piped to save is never dropped silently: refused (rc 2, names the live file), nothing pushed; no piped text = as before
    live(t, "inbox", "## Now\nok\n"); gh = GH(); r = H.save("inbox", deps(t, gh), piped="new notes\n")
    assert r[0] == 2 and "piped" in r[1] and "inbox-state.md" in r[1] and not gh.calls, r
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
    assert H.save("inbox", deps(t))[0] == 0
    assert "save inbox: saved locally" in (Path(t) / "runs" / "handoff.log").read_text()
    # show: live file, then template (never a public copy: a stale branch copy must not be read), then private notes
    live(t, "inbox", "LIVE\n")
    assert H.show("inbox", deps(t, GH(copy="BRANCH"))).strip() == "LIVE"
    H.live_path("inbox", Path(t) / "runs").unlink()
    g = GH(copy="BRANCH"); assert "BRANCH" not in H.show("inbox", deps(t, g)) and not g.calls
    Path(t, "tpl.md").write_text("TEMPLATE", encoding="utf-8")
    assert H.show("inbox", deps(t, GH())).strip() == "TEMPLATE"
    pp = H.private_path("inbox", Path(t) / "home"); pp.parent.mkdir(parents=True); pp.write_text("PRIVATE", encoding="utf-8")
    out = H.show("inbox", deps(t, GH())); assert out.index("TEMPLATE") < out.index("PRIVATE")
print("ok")
