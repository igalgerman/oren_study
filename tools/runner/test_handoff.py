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
    rc2, line2 = H.save("inbox", deps(t, GH())); assert rc2 == 0 and "unchanged" in line2, line2      # #4909: same content = no second save
    live(t, "inbox", "## Now\nSecretname asked for #6\n"); assert "locally" in H.save("inbox", deps(t, GH()))[1]
    # refuses: missing names list, over-long, play data, no file
    assert H.save("inbox", deps(t, scrub=Scrub(False)))[0] == 2
    live(t, "inbox", "x\n" * 5); assert H.save("inbox", deps(t, max_lines=3))[0] == 2
    live(t, "inbox", "see playlog numbers\n"); r = H.save("inbox", deps(t)); assert r[0] == 2 and "play data" in r[1]
    assert H.save("executor", deps(t))[0] == 2
    # #6831: a state file that teaches a raw `hc send` is refused: the line and the msg.py form are named
    for bad in ('Report to the inbox with `hc send inbox "done #5"`.', "Messages: hc send orchestrator <text>", "- send with hc send, not by comment", "MSYS_NO_PATHCONV=1 hc send t:9 hi"):
        live(t, "inbox", "## Now\nok\n" + bad + "\n"); r = H.save("inbox", deps(t))
        assert r[0] == 2 and "line 3" in r[1] and "msg.py send <to>" in r[1], (bad, r)
    for good in ("- #6831 the raw `hc send` count is too high", "- send with msg.py send, not a raw `hc send`", "- do not use hc send", "- `hc send --help` was counted as a send"):
        live(t, "inbox", "## Now\n" + good + "\n"); r = H.save("inbox", deps(t)); assert r[0] == 0, (good, r)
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
    # #2723 note: a slow writer on a real pipe (data is waiting, no end of file within the read limit) is refused, not dropped
    if os.name != "nt":
        r_fd, w_fd = os.pipe(); os.write(w_fd, b"new notes\n")
        slow = os.fdopen(r_fd, "r")
        got = H.piped_text(slow)
        assert got.strip() and H.save("inbox", deps(t), piped=got)[0] == 2, repr(got)
        os.close(w_fd)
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

# #4330: the inspector handoff must carry the owner's last message and the open question; show prints them first
with tempfile.TemporaryDirectory() as t:
    live(t, "inspector", "## Now\nwork\n")
    r = H.save("inspector", deps(t)); assert r[0] == 2 and "OWNER LAST MESSAGE" in r[1], r
    live(t, "inspector", "## Now\nwork\n## OWNER LAST MESSAGE\nidea about severity\n")
    r = H.save("inspector", deps(t)); assert r[0] == 2 and "OPEN QUESTION TO OWNER" in r[1], r
    live(t, "inspector", "## Now\nwork\n## OWNER LAST MESSAGE\n\n## OPEN QUESTION TO OWNER\nnone\n")
    assert H.save("inspector", deps(t))[0] == 2      # an empty section does not count
    live(t, "inspector", "## Now\nwork\n## OWNER LAST MESSAGE\nidea about severity\n## OPEN QUESTION TO OWNER\nnone\n")
    assert H.save("inspector", deps(t))[0] == 0
    live(t, "inbox", "## Now\nok\n"); assert H.save("inbox", deps(t))[0] == 0      # other roles are not forced
    out = H.show("inspector", deps(t)); assert out.startswith("## OWNER LAST MESSAGE\nidea about severity"), out
    assert out.index("OPEN QUESTION TO OWNER") < out.index("## Now"), out
    live(t, "inspector", "## Now\nwork\n## OWNER LAST MESSAGE\nA\n## OPEN QUESTION TO OWNER\nQ?\n## Next\nx\n")
    out = H.show("inspector", deps(t)); assert out.index("Q?") < out.index("## Now") and out.count("OWNER LAST MESSAGE") == 1 and "## Next" in out, out

# #4199: lines the factory sends itself never count as the owner; a real owner line does
def _u(text, ts="2026-12-15T01:00:00"): return {"type": "user", "timestamp": ts, "message": {"content": text}}
for fl in ("[factory>inbox] NEEDS YOU: intake-3 is open", "[orchestrator>inbox ASK ab12] hi", "[from the dot] do x", "HANDOFF NOW (inbox)", "<pasted_content id=x>[watchdog>inbox] LANES STARVED</pasted_content>",
           "Read your handoff (python C:/m/tools/runner/handoff.py show inspector), say in one line that you restarted from it, and continue as the inspector.",      # #4309: the start prompt recover.py types
           "Read your handoff (python h.py show inbox), reply READY in one line, and then do NOTHING until you are told you are the inbox now: x",
           "[owner>inspector] RELAYED IDEA UNFILED (#3203): 2 ideas", "[owner>inspector] DOT NO ANSWER (#1857): request k has no OK", "[owner>inspector] DOT ALARM DIGEST (3, #2885):\n- a"):
    assert not H._owner_line(_u(fl)), fl
for ol in ("fix the login", "#12 is wrong, look", "[1] first idea", "<pasted_content id=x>my own pasted notes</pasted_content>",
           "[owner>inspector] please look at the dot", "[owner>inspector] SLACK-DOT-MESSAGE: add a red button", "SLACK-DOT-MESSAGE (owner): hello"):
    assert H._owner_line(_u(ol)), ol
assert H.factory_text("inbox", "LANES STARVED") == "[factory>inbox] LANES STARVED" and H.factory_text("inbox", "[a>b ASK 1] x") == "[a>b ASK 1] x"
assert H.factory_text("orchestrator", "/reload-plugins") == "/reload-plugins" and H.factory_text("x", "/clear") == "/clear"      # slash commands stay unmarked
# every sender goes through runner.hc, which adds the marker; no raw `hc send` outside it
import runner as _R, re as _re
_seen = []; _R.run = lambda cmd, timeout=0: (_seen.append(cmd) or (0, ""))
_R.hc("send", "inbox", "DUE IGNORED x"); assert not H._owner_line(_u(_seen[-1][3])), _seen[-1]
_R.hc("send", "orchestrator", "/reload-plugins"); assert _seen[-1][3] == "/reload-plugins", _seen[-1]      # mainsync.deliver_tick path
_R.hc("send", "t:9", "HANDOFF NOW (inbox)"); assert not H._owner_line(_u(_seen[-1][3])), _seen[-1]      # herdr address target
_R.hc("send", "inbox", "[owner>inbox] fix it"); assert _seen[-1][3] == "[owner>inbox] fix it" and H._owner_line(_u(_seen[-1][3]))      # relayed owner words still block
_R.hc("send", "inbox", "[a>b ASK 1] x"); assert _seen[-1][3] == "[a>b ASK 1] x"
_here = Path(__file__).parent
for _f in _here.glob("*.py"):
    if _f.name.startswith("test_"): continue
    for _m in _re.finditer(r'"hc", "send", [^,]+, (.*)', _f.read_text(encoding="utf-8")):
        assert "[dot>" in _m.group(1) or "[owner>" in _m.group(1) or "[from the dot]" in _m.group(1), (_f.name, _m.group(0))
# a raw send list with a variable command (`[hc, "send", ...]`) is only allowed to a worker tab (owner_task.py), never to a control session
for _f in _here.glob("*.py"):
    if _f.name.startswith("test_") or _f.name == "owner_task.py": continue
    assert not _re.search(r'\[\w+, "send", ', _f.read_text(encoding="utf-8")), (_f.name, "raw send list without the marker")
print("ok")
