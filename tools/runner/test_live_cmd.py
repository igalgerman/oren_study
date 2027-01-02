"""#4915: the worker's `LIVE-CHECK: <command>` line; the runner runs it after the merge of a not-game issue and closes it with no model wake.
Run: python3 tools/runner/test_live_cmd.py"""
import sys, os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import testreg   # #5832: no added projects
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-livecmd-"); os.environ["OREN_TEST"] = "1"
import json, sys
from unittest.mock import patch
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
# #5710: only named files of the checkout: no dot folder or file, no local config, no tree walk
for c in ["grep -n x .runs/a.log", "grep -n x ./.runs/a.log", "grep -n x tools/.cache/a", "grep -n x .env", "grep -n x .git/config", "grep -n x tools/runner/config.local.toml",
          "grep -n x tools/runner/config.LOCAL.toml.bak", "grep -r x tools", "grep -rn x ."]: assert L.argv(c)[0] is None, c
for c in ["grep -n x .github/workflows/deploy.yml", "grep -n x ./tools/runner/runner.py"]: assert L.argv(c)[0], c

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

# ---- pr_live_check: only a trusted author's merged PR
sv = (r.remote.find_pr, r.run)
try:
    ran = []
    r.run = lambda a, cwd=None, timeout=None, **k: (ran.append((a, cwd)), (0, "1:x"))[1]
    r.remote.find_pr = lambda *a, **k: {"number": 5, "body": "LIVE-CHECK: grep -n x tools/a.py", "author": {"login": "someone-else"}}
    assert r.pr_live_check(7)[0] is None and not ran, "an untrusted PR's line is never run"
    r.remote.find_pr = lambda *a, **k: None; assert r.pr_live_check(7)[0] is None
    def refused(*a, **k): raise RuntimeError("read refused")
    r.remote.find_pr = refused; assert r.pr_live_check(7)[0] is None
finally:
    r.remote.find_pr, r.run = sv

# ---- #5376: the check runs only on a main checkout that holds the PR's merge commit (a temporary git repo)
import subprocess
def git(d, *a): return subprocess.run(["git", "-C", d, "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", *a], capture_output=True, text=True, check=True).stdout.strip()
repo = tempfile.mkdtemp(prefix="main-livecmd-"); git(repo, "init", "-q")
def commit(text):
    pathlib.Path(repo, "a.txt").write_text(text); git(repo, "add", "a.txt"); git(repo, "commit", "-qm", text); return git(repo, "rev-parse", "HEAD")
old_head = commit("old"); merge_sha = commit("fixed"); git(repo, "reset", "-q", "--hard", old_head)
sv = (r.remote.find_pr, r.run, r.MAIN_CHECKOUT, dict(r.CFG), r.gh)
real_run = r.run
r.gh = lambda *a, **k: (0, '{"body": ""}')      # #6628: a passing grep also reads the task text
try:
    checks, naps, head_reads = [], [], []
    def run_spy(a, cwd=None, timeout=None, **k):
        if a[0] == "git":
            if a[1] == "rev-parse":
                head_reads.append(a)
            return real_run(a, cwd=cwd, timeout=timeout, **k)
        assert pathlib.Path(cwd) == r.MAIN_CHECKOUT
        checks.append(a); return (0 if pathlib.Path(cwd, "a.txt").read_text() == "fixed" else 1), ""
    r.run, r.MAIN_CHECKOUT = run_spy, pathlib.Path(repo)
    r.CFG.update(live_merge_tries=4, live_merge_wait_s=7)
    def pr(sha, **extra):
        d = {"number": 5, "body": "LIVE-CHECK: grep -n fixed a.txt", "author": {"login": r.trust.OWNER}, **extra}
        if sha: d["mergeCommit"] = {"oid": sha}
        def find(*a, **k):
            assert "mergeCommit" in k["fields"].split(","), k
            return d
        r.remote.find_pr = find
    # behind (the merge is known, or not fetched yet): every try, then "not run", the command never runs
    for sha in (merge_sha, "b" * 40):
        pr(sha); checks.clear(); naps.clear(); head_reads.clear()
        okc, line = r.pr_live_check(7, sleep=naps.append)
        assert okc is None and not checks and naps == [7, 7, 7], (okc, line, checks, naps)
        assert len(head_reads) == r.CFG["live_merge_tries"], head_reads
        assert line.startswith("LIVE-CHECK not run") and sha[:12] in line and old_head[:12] in line and "4 tries" in line, line
    # catches up during the wait
    pr(merge_sha); checks.clear(); naps.clear()
    def catch_up(s):
        naps.append(s)
        if len(naps) == 2: git(repo, "reset", "-q", "--hard", merge_sha)
    okc, line = r.pr_live_check(7, sleep=catch_up)
    assert okc is True and line.startswith("LIVE: ") and naps == [7, 7] and len(checks) == 1, (okc, line, naps, checks)
    # already holds it (HEAD is the merge, or later): no wait; a really failing command is still "failed"
    def no_sleep(s): raise AssertionError("slept")
    assert r.pr_live_check(7, sleep=no_sleep)[0] is True
    commit("broken later"); checks.clear()
    okc, line = r.pr_live_check(7, sleep=no_sleep)
    assert okc is False and line.startswith("LIVE-CHECK failed") and len(checks) == 1, (okc, line)
    # no / unreadable merge commit, or a git error: not run, with the reason
    for sha, extra in ((None, {}), (None, {"mergeCommit": None}), ("--help", {})):
        pr(sha, **extra); checks.clear()
        okc, line = r.pr_live_check(7, sleep=no_sleep)
        assert okc is None and not checks and "not run" in line and "no merge commit" in line, (okc, line)
    pr(merge_sha); checks.clear(); r.MAIN_CHECKOUT = pathlib.Path(tempfile.mkdtemp(prefix="nogit-"))
    okc, line = r.pr_live_check(7, sleep=no_sleep)
    assert okc is None and not checks and "git error" in line, (okc, line)
    r.MAIN_CHECKOUT = pathlib.Path(repo)
    # finish_issue with a checkout that stays behind: the issue comment names the merge commit and the HEAD, the issue stays open
    git(repo, "reset", "-q", "--hard", old_head); pr(merge_sha); checks.clear()
    r.CFG.update(live_merge_tries=2, live_merge_wait_s=0)
    keep = {k: getattr(r, k) for k in ("gh", "tell_orchestrator", "merged_is_game", "reopened_at", "set_labels")}
    try:
        posted = []
        r.merged_is_game = lambda n: False; r.reopened_at = lambda n: ""; r.tell_orchestrator = lambda t: None; r.set_labels = lambda *a, **k: None
        def g(*a, **k):
            posted.append(a)
            return (0, json.dumps({"labels": [{"name": "pack"}], "comments": [], "state": "OPEN", "body": ""})) if a[:2] == ("issue", "view") else (0, "")
        r.gh = g
        assert r.finish_issue(7, "Merged.") is False and not checks
        said = [a[-1] for a in posted if a[:2] == ("issue", "comment")]
        assert said and "LIVE-CHECK not run" in said[0] and merge_sha[:12] in said[0] and old_head[:12] in said[0] and "failed" not in said[0], said
        assert not any(a[:2] == ("issue", "close") for a in posted), posted
        posted.clear()
        real_sleep, waits = r.time.sleep, []
        def nap(seconds):
            if seconds != 0: return real_sleep(seconds)   # subprocess polls with its own tiny sleeps when a timeout is set
            waits.append(seconds); git(repo, "reset", "-q", "--hard", merge_sha)
        with patch.object(r.time, "sleep", side_effect=nap):
            assert r.finish_issue(7, "Merged.") is True and len(checks) == 1
            assert waits == [0], waits
        assert any(a[:2] == ("issue", "close") and "\nLIVE: LIVE-CHECK ok" in a[-1] for a in posted), posted
    finally:
        for k, v in keep.items(): setattr(r, k, v)
finally:
    r.remote.find_pr, r.run, r.MAIN_CHECKOUT, r.gh = *sv[:3], sv[4]; r.CFG.clear(); r.CFG.update(sv[3])

# ---- #5376: the shipped defaults wait at least one watchdog sync; the REST PR reader answers mergeCommit
assert int(r.CFG["live_merge_tries"]) >= 2 and (int(r.CFG["live_merge_tries"]) - 1) * int(r.CFG["live_merge_wait_s"]) >= int(r.CFG.get("watchdog_seconds", 60)) * int(r.CFG.get("sync_minutes", 1))
import pr_read
def api(c):
    one = {"number": 5, "merged_at": "2026-12-23T04:45:00Z", "merge_commit_sha": "c" * 40, "state": "closed"}
    return 0, json.dumps(one if c[2].endswith("/pulls/5") else [one, {"number": 6, "state": "open", "merge_commit_sha": "d" * 40}])
for cmd, pick in ((["gh", "pr", "view", "5", "--json", "mergeCommit"], lambda d: [d]), (["gh", "pr", "list", "--state", "all", "--json", "mergeCommit"], lambda d: d)):
    res = pr_read.read(cmd, api, "o/r")
    assert res and res[0] == 0, (cmd, res)
    got = pick(json.loads(res[1]))
    assert got[0] == {"mergeCommit": {"oid": "c" * 40}} and all(x == {"mergeCommit": None} for x in got[1:]), got   # an open PR's test-merge sha is no merge commit

# ---- #5376: a merged PR read by GraphQL (#5758) answers mergeCommit too
import budget, ghcache, pr_rest
def gql(c):
    assert c[:3] == ["gh", "api", "graphql"] and "mergeCommit{oid}" in " ".join(c), c
    p = {"number": 5, "url": "u", "title": "t", "body": "b", "state": "MERGED", "isDraft": False, "mergeable": "UNKNOWN", "createdAt": "", "updatedAt": "",
         "mergedAt": "2026-12-23T04:45:00Z", "closedAt": "", "mergeCommit": {"oid": "c" * 40}, "headRefName": "lane/7", "headRefOid": "a" * 40,
         "baseRefName": "main", "headRepository": None, "baseRepository": None, "author": None, "labels": {"nodes": []}}
    return 0, json.dumps({"data": {"repository": {"pullRequest": p}, "viewer": {"login": "x"}, "rateLimit": {"cost": 1}}})
with patch.object(budget, "graphql_room", return_value=True), patch.object(ghcache, "is_limited", return_value=False), \
        patch.object(ghcache, "observe_gql"), patch.object(ghcache, "log_cost"):
    rc, out = pr_rest.view("5", "o/r", ["mergeCommit"], gql)
assert rc == 0 and json.loads(out) == {"mergeCommit": {"oid": "c" * 40}}, out

# ---- #6628: a check that only reads repo files is no live proof while a live point is open (the #6441 texts)
PR_6441 = ("LIVE-PROOF: point 1 on the real server (`ss` is not installed in the cloud container): the three alarms stay gone after a tailscaled restart.\n"
           "LIVE-PROOF: the next failed play-data run (if any) names its reason in `journalctl -u play-data-digest.service`.\n\n"
           "Refs #6441\n\nLIVE-CHECK: grep -n TAILSCALED tools/move/selfcheck.py\n")
TASK_6441 = "## Acceptance\n1. A socket bound to the loopback interface raises no alarm (test).\n2. A failed play-data job's journal line names a fixed reason (test).\n"
GREP = "LIVE-CHECK: grep -n TAILSCALED tools/move/selfcheck.py\n"
keep = {k: getattr(r, k) for k in ("gh", "run", "tell_orchestrator", "merged_is_game", "reopened_at", "set_labels")}
sv_find = r.remote.find_pr
try:
    def finish(pr_body, task_body, body_rc=0):
        posted, labelled = [], []
        def g(*a, **k):
            posted.append(a)
            if a[:2] != ("issue", "view"): return 0, ""
            if a[-1] == "body": return body_rc, json.dumps({"body": task_body})
            return 0, json.dumps({"labels": [{"name": "pack"}], "comments": [], "state": "OPEN"})
        def run(a, cwd=None, timeout=None, input=None, **k):
            if a[:2] == ["git", "rev-parse"]: return 0, "a" * 40
            if a[:2] == ["git", "cat-file"]: return 0, input.strip() + " commit"
            return 0, ""
        r.gh, r.run = g, run
        r.set_labels = lambda n, add=(), remove=(): labelled.append(list(add))
        r.remote.find_pr = lambda *a, **k: {"number": 6446, "body": pr_body, "author": {"login": r.trust.OWNER}, "mergeCommit": {"oid": "c" * 40}}
        closed = r.finish_issue(6441, "Merged.")
        assert closed == any(a[:2] == ("issue", "close") for a in posted), posted
        return closed, "\n".join(a[-1] for a in posted if a[:2] in (("issue", "comment"), ("issue", "close"))), labelled
    r.merged_is_game = lambda n: False; r.reopened_at = lambda n: ""; r.tell_orchestrator = lambda t: None

    open_point = TASK_6441 + "- [ ] LIVE: the job passes on the server.\n"
    for pr_body, task_body, rc in ((PR_6441, TASK_6441, 0),
                                   ("6. Says Refs. LIVE-PROOF: `the reading`\n" + GREP, TASK_6441, 0),
                                   (GREP, open_point, 0), (GREP, TASK_6441, 1)):      # the last: the task text cannot be read
        closed, said, labelled = finish(pr_body, task_body, rc)
        assert not closed and "on main, not yet proven live" in said and "LIVE: <what was read" in said and labelled, (pr_body, task_body, said)
        assert not r.has_live_line([said]), said
    # a check that reads something live closes as today, and so does a task with no live point
    for cmd in ("curl -sf https://oren-game.pages.dev/", "python3 tools/owner_scripts/a.py --check"):
        closed, said, _ = finish(PR_6441.replace("grep -n TAILSCALED tools/move/selfcheck.py", cmd), open_point)
        assert closed and "\nLIVE: LIVE-CHECK ok" in said, (cmd, said)
    for pr_body, task_body in ((GREP, TASK_6441), (GREP, TASK_6441 + "- [x] LIVE: read on 29 Dec.\n"),
                               ("The task has no `LIVE-PROOF:` line.\n```\nLIVE-PROOF: an example\n```\n" + GREP, TASK_6441)):
        closed, said, _ = finish(pr_body, task_body)
        assert closed and "\nLIVE: LIVE-CHECK ok" in said, (pr_body, task_body, said)
finally:
    for k, v in keep.items(): setattr(r, k, v)
    r.remote.find_pr = sv_find

# ---- the instructions name it (worker and reviewer prompts share LIVE_NOTE)
for text in (r.LIVE_NOTE, pathlib.Path(__file__).parents[2].joinpath("docs/agents/worker-sheet.md").read_text(encoding="utf-8")):
    assert "A `grep` check does not close a task with a live point" in text
assert "LIVE-CHECK:" in r.LIVE_NOTE and "LIVE-CHECK:" in r.ACCEPT and "LIVE-CHECK:" in r.REVIEW_REPORT
print("test_live_cmd ok")
