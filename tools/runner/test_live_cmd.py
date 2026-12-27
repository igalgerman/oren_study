"""#4915: the worker's `LIVE-CHECK: <command>` line; the runner runs it after the merge of a not-game issue and closes it with no model wake.
Run: python3 tools/runner/test_live_cmd.py"""
import sys, os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import testreg   # #5832: no added projects
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-livecmd-"); os.environ["OREN_TEST"] = "1"
import json, sys
import fakegh; fakegh.install()
sys.argv.append("--dry-run")
import live_cmd as L

# ---- the line and the allow-list
assert L.line("What\nLIVE-CHECK: grep -n def tools/runner/x.py\nmore") == "grep -n def tools/runner/x.py"
assert L.line("LIVE-CHECK: `curl -sf https://oren-game.pages.dev/`") == "curl -sf https://oren-game.pages.dev/"
assert L.line("no line here") == "" and L.line(None) == ""
ok = ["grep -n 'def pr_live_check' tools/runner/runner.py", "grep -qF LIVE-CHECK docs/agents/worker-sheet.md tools/runner/runner.py",
      "curl -sf https://oren-game.pages.dev/", "curl -sSfL https://example.org/a?b=1", "python3 tools/owner_scripts/x_y.py --check",
      "python tools/owner_scripts/a.py --cmd=1 --check"]
for c in ok: assert L.argv(c)[0], (c, L.argv(c))
bad = ["grep -n x /etc/passwd", "grep -n x ../other/file", "grep -n x C:/w/f", "grep --include=x y tools/a.py", "grep -f pats tools/a.py", "grep -n onlypattern",
       "grep x tools/a.py; rm -r tools", "grep x tools/a.py | sh", "grep x tools/a.py > out", "grep $(whoami) tools/a.py", "grep x tools/a.py && curl -s https://e.org",
       "curl -s http://e.org", "curl -s -X POST https://e.org", "curl -s -d a=1 https://e.org", "curl -o f https://e.org", "curl -sf https://a.org https://b.org",
       "python3 tools/runner/runner.py --check", "python3 tools/owner_scripts/x.py", "python3 tools/owner_scripts/../runner/runner.py --check", "python3 -c print(1) --check",
       "rm -r tools", "bash -c x", "git push", "", "grep 'x tools/a.py"]
for c in bad: assert L.argv(c)[0] is None, c

# ---- run_check: exit 0 = a LIVE line; a fail = False; refused = None (never run)
seen = []
def fake(rc, out=""):
    def r(a, cwd=None, timeout=None): seen.append((a, cwd, timeout)); return rc, out
    return r
okc, line = L.run_check("grep -n def tools/runner/x.py", fake(0, "12:def x"), "C:/main", "py.exe", "2026-12-20")
assert okc is True and line.startswith("LIVE: LIVE-CHECK ok on main (2026-12-20)") and "12:def x" not in line and seen[-1] == (["grep", "-n", "def", "tools/runner/x.py"], "C:/main", 60)
okc, line = L.run_check("grep -n def tools/runner/x.py", fake(1), "C:/main", "py.exe", "2026-12-20")
assert okc is False and not line.startswith("LIVE:"), line
n = len(seen); okc, line = L.run_check("rm -r tools", fake(0), "C:/main", "py.exe", "d")
assert okc is None and len(seen) == n, "a refused command never runs"
L.run_check("python3 tools/owner_scripts/a.py --check", fake(0), "C:/main", "py.exe", "d"); assert seen[-1][0][0] == "py.exe"
def boom(a, cwd=None, timeout=None): raise TimeoutError("timed out")
assert L.run_check("grep -n x tools/a.py", boom, "C:/m", "p", "d")[0] is False

assert "def x" not in L.run_check("grep -n def tools/runner/x.py", fake(1, "12:def x"), "C:/main", "py.exe", "d")[1]      # #5924: nor on a failure
def leak(argv, cwd=None, timeout=None): raise OSError("12:def x")
assert "def x" not in L.run_check("grep -n def tools/runner/x.py", leak, "C:/main", "py.exe", "d")[1]
# ---- #5159: the PC's PATH has Git\cmd but no grep: the grep that ships with Git is used; a missing program is "not run", by name
import shutil, pathlib
real_which = shutil.which
with tempfile.TemporaryDirectory() as d:
    grep = pathlib.Path(d, "Git/usr/bin/grep.exe"); grep.parent.mkdir(parents=True); grep.write_text("")
    for git_rel in ("Git/cmd/git.exe", "Git/mingw64/bin/git.exe"):
        try:
            shutil.which = lambda p, *a, **k: str(pathlib.Path(d, git_rel)) if p == "git" else None
            okc, line = L.run_check("grep -n def tools/runner/x.py", fake(0), "C:/main", "py.exe", "d")
        finally: shutil.which = real_which
        assert okc is True and seen[-1][0] == [str(grep.resolve()), "-n", "def", "tools/runner/x.py"], (git_rel, seen[-1])
        assert "`grep -n def tools/runner/x.py`" in line, line
def gone(a, cwd=None, timeout=None): raise FileNotFoundError(2, "The system cannot find the file specified")
okc, line = L.run_check("grep -n x tools/a.py", gone, "C:/m", "p", "d")
assert okc is None and line == "LIVE-CHECK not run: program not found: grep", (okc, line)

# ---- finish_issue: a not-game issue closes from the check, no orchestrator note; a fail or no line keeps today's path
import runner as r
saved = {k: getattr(r, k) for k in ("gh", "tell_orchestrator", "merged_is_game", "reopened_at", "pr_live_check", "set_labels")}
try:
    calls, told, labels = [], [], []
    r.merged_is_game = lambda n: False; r.reopened_at = lambda n: ""; r.tell_orchestrator = told.append
    r.set_labels = lambda n, add=(), remove=(): labels.append((n, list(add), list(remove)))
    def gh(state="OPEN"):
        def g(*a, **k):
            calls.append(a)
            if a[:2] == ("issue", "view"): return 0, json.dumps({"labels": [{"name": "pack"}], "comments": [], "state": state})
            return 0, ""
        return g
    def reset(): calls.clear(); told.clear(); labels.clear()
    r.pr_live_check = lambda n: (True, "LIVE: LIVE-CHECK ok on main (2026-12-20): `grep -n x tools/a.py` exit 0")
    reset(); r.gh = gh(); assert r.finish_issue(7, "Merged.") is True
    close = [a for a in calls if a[:2] == ("issue", "close")]
    assert close and "\nLIVE: LIVE-CHECK ok" in close[0][-1] and not told and not labels, (calls, told, labels)
    assert r.has_own_live_line([close[0][-1]]), "the posted line is an own LIVE line"
    reset(); r.gh = gh("CLOSED"); assert r.finish_issue(7, "Merged.") is True        # closed at merge by GitHub: the line is a comment, no reopen
    assert not any(a[:2] in (("issue", "reopen"), ("issue", "close")) for a in calls) and any(a[:2] == ("issue", "comment") for a in calls) and not told
    r.pr_live_check = lambda n: (False, "LIVE-CHECK failed (2026-12-20): `grep -n x tools/a.py` exit 1")
    reset(); r.gh = gh(); assert r.finish_issue(7, "Merged.") is False
    assert told and not any(a[:2] == ("issue", "close") for a in calls) and any("LIVE-CHECK failed" in " ".join(map(str, a)) for a in calls), calls
    r.pr_live_check = lambda n: (None, "LIVE-CHECK not run: program not found: grep")     # #5159: the issue comment names the missing program
    reset(); r.gh = gh(); assert r.finish_issue(7, "Merged.") is False
    assert any(a[:2] == ("issue", "comment") and "program not found: grep" in a[-1] for a in calls), calls
    r.pr_live_check = lambda n: (None, "LIVE-CHECK not run: no LIVE-CHECK line")
    reset(); r.gh = gh(); assert r.finish_issue(7, "Merged.") is False and told and not any(a[:2] == ("issue", "close") for a in calls)
    assert not any("LIVE-CHECK" in " ".join(map(str, a)) for a in calls), "no line: today's comment only"
finally:
    for k, v in saved.items(): setattr(r, k, v)

# ---- pr_live_check: only a trusted author's merged PR; its body line is run in the main checkout
sv = (r.remote.find_pr, r.run)
try:
    ran = []
    r.run = lambda a, cwd=None, timeout=None, **k: (ran.append((a, cwd)), (0, "1:x"))[1]
    r.remote.find_pr = lambda *a, **k: {"number": 5, "body": "x\nLIVE-CHECK: grep -n x tools/a.py\n", "author": {"login": r.trust.OWNER}}
    okc, line = r.pr_live_check(7); assert okc is True and ran and ran[-1][1] == str(r.MAIN_CHECKOUT), (okc, line, ran)
    ran.clear(); r.remote.find_pr = lambda *a, **k: {"number": 5, "body": "LIVE-CHECK: grep -n x tools/a.py", "author": {"login": "someone-else"}}
    assert r.pr_live_check(7)[0] is None and not ran, "an untrusted PR's line is never run"
    r.remote.find_pr = lambda *a, **k: None; assert r.pr_live_check(7)[0] is None
    def refused(*a, **k): raise RuntimeError("read refused")
    r.remote.find_pr = refused; assert r.pr_live_check(7)[0] is None
finally:
    r.remote.find_pr, r.run = sv

# ---- the instructions name it (worker and reviewer prompts share LIVE_NOTE)
assert "LIVE-CHECK:" in r.LIVE_NOTE and "LIVE-CHECK:" in r.ACCEPT and "LIVE-CHECK:" in r.REVIEW_REPORT
print("test_live_cmd ok")
