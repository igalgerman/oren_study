# Unit test for tester.py (#618: reviewer test level, Tester role, post-deploy tour): python tools/runner/test_tester.py
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
os.environ["OREN_TEST"] = "1"
import re, trust   # #800: old fixtures have no author: default them to the owner (explicit authors still count; test_trust.py covers the real rules)
_login = trust.login
trust.login = lambda c: _login(c) or (("oren-study-bot" if re.match(r"\s*(OWNER ANSWER|ANSWERED)", c.get("body") or "") or "owner-answer:" in (c.get("body") or "") else "igalgerman") if isinstance(c, dict) else "")
import tester as T

# the reviewer's TEST line: T0-T3; a missing or broken line counts as T2
assert T.parse_level("Looks fine.\nTEST: T0\nVERDICT: PASS") == "T0"
assert T.parse_level("TEST: T3\nVERDICT: PASS-NOTES a") == "T3"
assert T.parse_level("TEST:t1") == "T1"
assert T.parse_level("VERDICT: PASS") == "T2"                   # missing -> T2
assert T.parse_level("TEST: T9\nVERDICT: PASS") == "T2"         # unknown -> T2
assert T.parse_level("") == "T2" and T.parse_level(None) == "T2"
assert T.parse_level("TEST: T1\nTEST: T3") == "T3"              # the last line counts
assert T.parse_level("the tester posts `TEST: PASS`\nVERDICT: PASS") == "T2"   # a tester result is no level
print("ok level")

# who tests: T0 nobody; T2 Sonnet; T3 Opus with two browsers
assert not T.needs_test("T0") and not T.needs_test("T1") and all(T.needs_test(l) for l in ("T2", "T3"))   # #2481: T1 is CI only
assert T.model_for("T2") == "sonnet" and T.model_for("T3") == "opus"
import runner as _R
assert _R.floors("tester", T.model_for("T3"), "low") == ("opus", "medium") and _R.floors("tester", T.model_for("T2")) == ("sonnet", "medium")   # #714
assert T.session_name(618) == "test-618"
assert T.preview_url(640) == "http://localhost:8788"   # #6163: never a Cloudflare address
print("ok roles")

# the tester's prompt: preview URL, both viewports, the regression tour, the fit check, the result line
p = T.prompt(618, 640, "T2", T.preview_url(640))
assert "http://localhost:8788/?auto=1" in p   # #1604 the tester opens the game with auto=1
for s in ("node oren2/ci/local_preview.js --pr 640", "PREVIEW READY http://localhost:8788", "never deploy", "1366x768", "390x844", "TEST: PASS", "TEST: FAIL",
          "3 missions", "help", "music", "story", "parent panel", "parent message", "time limit", "+minutes",
          "duplicate", "one main action", "node oren2/ci/tour.js http://localhost:8788", "nikud", "open PR", "Polish backlog", "gh pr comment 640"):
    assert s in p, s
assert "two browsers" not in p                                  # only T3 plays kid + parent at once
assert "two browsers" in T.prompt(618, 640, "T3", T.preview_url(640))
assert "pages.dev" not in p and "pages.dev" not in T.prompt(618, 640, "T3", T.preview_url(640))   # #6163: no PR test on a Cloudflare site or database
assert len(T.TOUR) == 7
# #5906: scenarios from the Acceptance list alone, written before the PR is opened; one is a case the list does not name; each reported pass/fail
assert "## Acceptance" in p and "3-5 scenarios" in p and "added in the issue comments" in p
assert p.index("3-5 scenarios") < p.index("gh pr diff") and p.index("3-5 scenarios") < p.index("local_preview.js") and p.index("gh pr diff") < p.index("local_preview.js"), "scenarios come before the code and the preview"
assert "Only after" in p and "do not open the PR" in p and "At least one scenario is a case the Acceptance list does not name" in p
assert "each scenario" in p and "pass or fail" in p
assert "read only the issue's `## Acceptance` list" in T.prompt(618, 640, "T3", T.preview_url(640))
print("ok prompt")

# the tester's result: only PASS / FAIL count (not the reviewer's `TEST: T2` level line)
assert T.parse_result("TEST: PASS") == ("pass", "")
assert T.parse_result("TEST: FAIL tap skip on mission 2 -> nothing") == ("fail", "tap skip on mission 2 -> nothing")
assert T.parse_result("TEST: T2") == ("none", "") and T.parse_result("") == ("none", "")
c = ["review\nTEST: T2\nVERDICT: PASS", "shots...\nTEST: FAIL help -> read is silent", "TEST: PASS"]
assert T.result_from(c) == ("TEST: FAIL help -> read is silent", c[1])
assert T.result_from(c[::-1]) == T.result_from(c)
assert T.result_from(c[:2])[0] == "TEST: FAIL help -> read is silent"
assert T.result_from(c[:1]) == ("", "")
print("ok result")

# status on the PR: only comments since this test round started
class Fake:
    def __init__(self, out): self.out, self.calls = out, []
    def __call__(self, cmd, env=None): return restfake.wrap(self._raw)(cmd)      # #2438: REST reads, answered from the gh-shaped fixture
    def _raw(self, cmd, env=None): self.calls.append(cmd); return 0, self.out
import json, restfake
f = Fake(json.dumps({"comments": [{"body": "TEST: FAIL old", "createdAt": "2026-11-27T09:00:00Z"},
                                  {"body": "TEST: PASS", "createdAt": "2026-11-27T10:00:00Z"},
                                  {"body": "TOKENS: input=7 output=2 cache_read=30", "createdAt": "2026-11-27T10:01:00Z"}]}))
assert T.status(640, run=f, since="2026-11-27T09:30:00Z") == {
    "state": "done", "line": "TEST: PASS", "body": "TEST: PASS",
    "comments": ["TEST: PASS", "TOKENS: input=7 output=2 cache_read=30"],
}
assert T.status(640, run=f, since="2026-11-27T11:00:00Z")["state"] == "working"
print("ok status")

# the order review -> test -> merge (T2+), T0 skips the tester; FAIL goes back like a RED review (same FIX loop)
ran = []
def tester(level): ran.append(level); return ("shots + TEST: PASS", "TEST: PASS")
assert T.gate("TEST: T0\nVERDICT: PASS", tester) == ("merge", "T0", "") and ran == []
assert T.gate("TEST: T1\nVERDICT: PASS", tester) == ("merge", "T1", "") and ran == []   # #2481: T1 goes to CI only
assert T.gate("VERDICT: PASS", tester)[:2] == ("merge", "T2") and ran == ["T2"]   # no line -> T2 -> tested
step, level, red = T.gate("TEST: T3\nVERDICT: PASS", lambda l: ("body", "TEST: FAIL parent +10 min -> kid still locked"))
assert (step, level) == ("fix", "T3") and red.startswith("VERDICT: FIX") and "parent +10 min" in red, red
step, _, why = T.gate("TEST: T2", lambda l: ("tester posted nothing in 60 min", ""))
assert step == "blocked" and "60 min" in why, why
print("ok gate")

# #746: sync / speech / home-redraw code in the diff raises the level to T3, whatever the reviewer wrote
def d(path, line, sign="+"): return f"diff --git a/{path} b/{path}\n--- a/{path}\n+++ b/{path}\n@@ -1 +1 @@\n{sign}{line}\n"
for line in ("O.on('synced',()=>limCheck());", "if(x)emit('synced');", "async function famPull(){", "function say(t,lang){", "function hush(){",
             "const hush=()=>{vmClear();", "O.quiet(home);", "window.OREN.famNow()", "mergeIn(snap.data());"):
    assert T.touches_t3(d("oren2/talents.js", line)), line
assert T.touches_t3(d("oren2/talents.js", "function say(t){", "-")), "a removed line counts"
# #1482: ordinary uses of the speech helpers (a mission setting its sentence, a screen calling hush) are NOT T3 any more
for line in ("O.sayNow=q.say||spoken(q.pr);", "O.hush();", "O.hush&&O.hush();", "hush();say(t,lang,slow);", "sayAs('q',()=>say(sayNow));", "// hush() empties the line"):
    assert not T.touches_t3(d("oren2/talents.js", line)), line
assert T.touches_t3(d("oren2/cf/functions/api/save/[id].js", "x"))
assert not T.touches_t3(d("oren2/talents.js", "const a = 1;")) and not T.touches_t3("") and not T.touches_t3(None)
assert not T.touches_t3(d("oren2/cf/public/index.html", "function say(t){")), "the built copy alone does not count"
assert T.raise_level("T0", d("oren2/talents.js", "function hush(){")) == "T3" and T.raise_level("T1", d("oren2/talents.js", "O.sayNow='x';")) == "T1" and T.raise_level("T1", "") == "T1"
ran = []
def tester2(l): ran.append(l); return ("ok", "TEST: PASS")
assert T.gate("TEST: T0\nVERDICT: PASS", tester2, d("oren2/index.html", "emit('synced');"))[:2] == ("merge", "T3") and ran == ["T3"]
assert T.gate("TEST: T0\nVERDICT: PASS", tester2, "")[:2] == ("merge", "T0") and ran == ["T3"]
print("ok t3 rule")

# #1478: the tester runs only when the PR changes oren2/; a pack-only PR (tools, docs, workflows) is T0 whatever the reviewer wrote
assert T.touches_game(d("oren2/talents.js", "x")) and T.touches_game(d("oren2/cf/functions/api/x.js", "x"))
assert not T.touches_game(d("tools/runner/runner.py", "x")) and not T.touches_game(d("FLOW.md", "x")) and not T.touches_game(d(".github/workflows/a.yml", "x"))
assert T.touches_game(d("tools/a.py", "x") + d("oren2/core.html", "y")), "one oren2/ file is enough"
assert not T.touches_game("") and not T.touches_game(None)
ran = []
pack = d("tools/runner/runner.py", "x") + d("FLOW.md", "y")
assert T.lower_level("T2", pack) == "T0" and T.lower_level("T3", pack) == "T0" and T.lower_level("T2", d("oren2/talents.js", "x")) == "T2"
assert T.lower_level("T2", "") == "T2", "an unreadable diff keeps the reviewer's level"
assert T.gate("TEST: T2\nVERDICT: PASS", tester2, pack) == ("merge", "T0", "") and ran == []
assert T.gate("TEST: T1\nVERDICT: PASS", tester2, pack + d("oren2/talents.js", "x"))[:2] == ("merge", "T1") and ran == []
assert T.gate("VERDICT: PASS", tester2, "")[:2] == ("merge", "T2") and ran == ["T2"], "no diff -> as before"
# #3642: a console UI PR (tools/console/) whose review says T3: the tester runs BEFORE the merge step / owner card, not skipped as T0
con = d("tools/console/console_part.js", "x")
assert T.touches_game(con) and T.lower_level("T3", con) == "T3"
ran = []
assert T.gate("TEST: T3\nVERDICT: PASS", tester2, con)[:2] == ("merge", "T3") and ran == ["T3"], "tester started first for a T3 console PR"
print("ok pack-only is T0")

# after deploy: a tour fail opens a P0 bug with the repro; it undoes that change only when the tour passed on the previous deploy
a = T.tour_fail_actions("parent-live: panel did not update", "abc1234def", "Fix the skip button (#614)", prev="pass")
assert a["undo"] is True and set(a["labels"]) >= {"P0", "bug", "express", "ready-for-agent"}, a
assert "parent-live: panel did not update" in a["body"] and "git revert" in a["body"] and "abc1234" in a["title"] + a["body"]
assert "## Acceptance" in a["body"] and T.TESTER_MARK in a["body"]
b = T.tour_fail_actions("story: no question", "abc1234def", "x", prev="fail")
assert b["undo"] is False and "express" not in b["labels"] and "git revert" not in b["body"] and {"P0", "bug"} <= set(b["labels"])
assert T.tour_fail_actions("x", "abc", "x", prev="")["undo"] is False        # no earlier tour: never undo blindly
print("ok tour")

# #6364: the PR snapshot, the cloud command and the lane share one result and claim.
from contextlib import ExitStack, nullcontext
from unittest.mock import patch
from threading import Event, Thread
import merge_rules, merge_ok, mergegap, provider_run

tested, merged, empty, changed, unreadable = (f"{i:040x}" for i in range(1, 6))
first_at, fail_at, merged_at, empty_at, changed_at = (f"2030-01-0{i}T00:00:00Z" for i in range(1, 6))
dates = dict(zip((tested, merged, empty, changed, unreadable), (first_at, merged_at, empty_at, changed_at, changed_at)))
game_diff = d("oren2/talents.js", "old code")
fail = "TEST: FAIL open the shop and tap back twice"
def said(body, at=fail_at):
    return {"body": body, "createdAt": at, "author": {"login": "igalgerman"}}

def snapshot(head, *tests):
    return {"number": 17, "state": "OPEN", "headRefOid": head, "mergeable": "MERGEABLE",
            "commits": [{"committedDate": dates[head]}], "comments": [
                *tests, said(f"head {head}\nTEST: T2\nVERDICT: PASS", "2030-01-06T00:00:00Z")],
            "files": [{"path": "oren2/talents.js"}], "statusCheckRollup": [{"conclusion": "SUCCESS"}]}

def run_fixture(cmd, **kwargs):
    # The command boundary models each head's merge base and added lines.
    verb, *args = cmd[1:]
    if verb == "log": return 0, f"{args[-2]} 1893715200\n{tested} 1893456000"
    if verb == "rev-list":
        return 0, f"{args[-1].split('..')[1]} rebuild-parent\nrebuild-parent {tested} main-after"
    if verb == "diff-tree": return 0, "oren2/index.html"
    if verb == "merge-tree": return 0, "merge-tree-oid"
    if verb == "merge-base": return 0, "main-after" if args[0] != tested else "main-before"
    if verb == "diff":
        if args[0] == "--name-only": return 0, ""
        if args[-1] == unreadable: return 1, ""
        diff = d("oren2/talents.js", "fixed code") if args[-1] == changed else game_diff
        return 0, diff.replace("@@ -1 +1 @@", "@@ -8 +8 @@") if args[-1] != tested else diff
    if verb == "rev-parse" and args[0] == "--verify": return 0, args[1].split("^")[0]
    return 0, ""

class Clock:
    def __init__(self): self.t = 1893456000
    def __call__(self): return self.t
    def sleep(self, seconds): self.t += seconds

with ExitStack() as stack:
    current = snapshot(tested)
    clock = Clock()
    def gh_fixture(*args, **kwargs):
        if args[:2] == ("pr", "view"): return 0, json.dumps(current)
        if args[:2] == ("pr", "diff"): return 0, game_diff
        assert args[:2] == ("issue", "comment"), args
        return 0, ""
    for name, value in {
        "mech_root": lambda: (os.environ["RUNNER_RUNS"], ""), "run": run_fixture, "gh": gh_fixture,
        "find_pr": lambda n: current["number"], "tester_check": lambda pr, at: T,
        "TOKEN_GRACE_S": 0, "note_tokens": lambda *a: None, "log_line": lambda line: None,
        "DRY": True, "USE_HERDR": False,
    }.items(): stack.enter_context(patch.object(_R, name, value))
    stack.enter_context(patch.object(_R.time, "time", clock))
    stack.enter_context(patch.object(_R.starts, "for_pr", lambda pr: nullcontext()))
    stack.enter_context(patch.object(provider_run.P, "routed", lambda *a: False))
    starts = []
    def start(n, task, cwd, **kwargs):
        starts.append((n, task))
        return {"ok": True, "url": "session"}
    stack.enter_context(patch.object(_R.remote, "start", start))

    def hand():
        import io, sys
        from contextlib import redirect_stdout
        out = io.StringIO()
        with patch.object(sys, "argv", ["runner.py", "7", "--cloud-test"]), redirect_stdout(out):
            rc = _R.main()
        return rc, out.getvalue()

    def wait(sleep=None, **kwargs):
        return _R.claimed_tester(7, current["number"], "T2", start, sleep or clock.sleep, clock,
                                 timeout_s=6, poll_s=1, **kwargs)

    def verify_fail():
        info = _R.pr_resume_info(current)
        assert info["test"] == fail, info
        step, red = _R.resume_of(info)
        assert step == "fix" and "tap back twice" in red, (step, red)
        assert _R.fix_resume(red, info)[:2] == ("fix", red)
        assert merge_rules.review_refusal(current, game_diff)
        assert merge_ok.not_final(current, current["headRefOid"]) == "TEST: FAIL on this head"
        assert mergegap.tester_hold(current, gh_fixture) == "tester"

    assert hand()[0] == 0 and len(starts) == 1
    rc, message = hand()
    assert rc == 1 and "already running" in message and len(starts) == 1

    def post_results(seconds):
        assert len(starts) == 1
        current["comments"].extend([said(fail), said("TEST: PASS")])
        clock.sleep(seconds)
    assert wait(post_results)[1] == fail and len(starts) == 1
    for order in ((fail, "TEST: PASS"), ("TEST: PASS", fail)):
        for head in (tested, merged, empty, unreadable):
            # Legacy comments predate the main-only merge and its following empty commit.
            current = snapshot(head, *map(said, order))
            if head == merged: current["comments"].append(said("TEST: PASS", merged_at))
            verify_fail()
            assert wait()[1] == fail
            rc, message = hand()
            assert rc == 1 and "already answered" in message and len(starts) == 1
        current = snapshot(changed, *map(said, order))
        fixed_info = _R.pr_resume_info(current)
        assert not fixed_info["test"] and _R.fix_resume(_R.tester.fail_red(fail), fixed_info)[0] == "merge"
    for head in (tested, merged):
        current = snapshot(head, said("TEST: PASS"))
        assert _R.pr_resume_info(current)["test"] == "TEST: PASS"
        assert hand()[0] == 1 and len(starts) == 1
    current = snapshot(changed, said(f"Tested head {tested}\n{fail}", at="2030-01-07T00:00:00Z"))
    assert not _R.pr_resume_info(current)["test"], "a late result names the head the tester played"
    current = snapshot(tested, {**said(fail), "author": {"login": "untrusted"}})
    assert not _R.pr_resume_info(current)["test"]

    # A running claim on a completed head ends and lets a later genuinely changed head start.
    current = snapshot(changed, said(f"Tested head {tested}\n{fail}"))
    assert hand()[0] == 0 and len(starts) == 2

    current = {**snapshot(tested), "number": 18}
    starts.clear()
    # Two concurrent start requests share a real file claim. Keep the winning provider in its start call.
    starting, finish = Event(), Event()
    def slow_start(*args, **kwargs):
        result = start(*args, **kwargs)
        starting.set()
        assert finish.wait(5)
        return result
    responses = []
    running = Thread(target=lambda: responses.append(_R.start_cloud_tester(7, 18, "T2", start=slow_start)))
    running.start()
    try:
        assert starting.wait(5)
        assert hand()[0] == 1 and len(starts) == 1
    finally:
        finish.set()
        running.join(5)
    assert responses[0][0]

    current = {**snapshot(tested), "number": 19}
    refused = lambda *a, **k: {"ok": False, "error": "service unavailable"}
    assert "start failed" in _R.start_cloud_tester(7, 19, "T2", start=refused)[1]
    assert hand()[0] == 0

    current = {**snapshot(tested), "number": 20}
    assert "no TEST line" in wait()[0]
    assert hand()[0] == 0, "the lane timeout released its own claim"

    current = {**snapshot(tested), "number": 21}
    assert _R.tester_claim(21, ttl=1, clock=clock)[0] == "go"
    clock.sleep(2)
    assert _R.tester_claim(21, ttl=1, clock=clock)[0] == "go"

    current = {**snapshot(tested), "number": 22}
    starts.clear()
    def second_answers(seconds):
        if len(starts) == 2: current["comments"].append(said("TEST: PASS"))
        clock.sleep(seconds)
    assert wait(second_answers, life=lambda: "unchanged", dead_s=2)[1] == "TEST: PASS"
    assert len(starts) == 2
    current = {**snapshot(merged), "number": 23}
    review = said(f"head {tested}\nTEST: T2\nVERDICT: PASS")
    current["comments"] = [review, said(f"Tested head {tested}\n{fail}")]
    starts.clear()
    assert wait(expected=tested)[1] == fail and not starts
    current["comments"] = [review]

    def answer_new_head(seconds):
        current["comments"].append(said(f"Tested head {merged}\nTEST: PASS", merged_at))
        clock.sleep(seconds)

    go, _, message = _R.tester_gate(7, current["comments"][0]["body"],
                                     lambda level: wait(answer_new_head, expected=tested), diff=game_diff)
    assert go == "merge", (go, message)
    assert len(starts) == 1 and merged in starts[0][1], starts
    assert _R._count(7, "resumes") == 0

    for head in (changed, unreadable):
        current = {**snapshot(head), "number": 24, "comments": [review]}
        assert wait(expected=tested) == ("tester refused: head moved", "")
        assert len(starts) == 1
print("ok #6364 tester claim, waiting, retry, resume and merge gates")

# #5842: the command file's own `git log` picks the newest change that changed a game file: not a tooling-only or tests-only one, a squash commit as well as an old merge
import shlex, subprocess
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
UNDO = (ROOT / ".claude/commands/undo.md").read_text(encoding="utf-8")
pick = shlex.split(re.search(r"`(git log [^`]+)`", UNDO)[1])
repo = Path(tempfile.mkdtemp(prefix="undo-test-"))
def git(*a):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false", "-c", "core.hooksPath=" + os.devnull, *a],
                          cwd=repo, check=True, capture_output=True, encoding="utf-8").stdout
def commit(path, msg):
    (repo / path).parent.mkdir(parents=True, exist_ok=True); (repo / path).write_text(msg, encoding="utf-8")
    git("add", "-A"); git("commit", "-qm", msg)
def picked():
    git("update-ref", "refs/remotes/origin/main", "HEAD")
    return git(*pick[1:]).strip()
git("init", "-q"); git("checkout", "-qb", "trunk"); commit("tools/a.py", "start")
git("checkout", "-qb", "side"); commit("oren2/talents.js", "side work"); git("checkout", "-q", "trunk"); git("merge", "-q", "--no-ff", "-m", "old merge", "side")
assert picked().endswith("old merge"), picked()
commit("oren2/talents.js", "squash game change (#7)"); commit("tools/a.py", "tooling only (#8)"); commit("oren2/tests/x.js", "tests only (#9)")
assert picked().endswith("squash game change (#7)"), picked()
assert [x for x in pick[pick.index("--") + 1:] if not x.startswith(":")] == ["oren2/"], "the game the site serves"
# the revert goes through an issue and a PR; the reverted change's issue is reopened
for s in ("ask for a yes", "tools/file.py issue", "lane/<n>", "git revert", "PR", "reopen", "comment", "No push to main"):
    assert s in UNDO, s
# Acceptance 4: every place that describes /undo says the same as the command file (the newest game change, not "the last merge")
for f in (".claude/commands/undo.md", "docs/agents/flow-ci.md", "tools/runner/tester.py", "tools/runner/console_now.py"):
    assert "last merge" not in (ROOT / f).read_text(encoding="utf-8").lower(), f
assert "revert that game change through a lane branch and PR, reopen its issue" in (ROOT / "docs/agents/flow-ci.md").read_text(encoding="utf-8")
for s in ("so that change is undone (/undo)", "on a lane branch, PR to main", "reopen the issue of that change with a comment"):
    assert s in a["body"], s
print("ok undo command")

# dashboard: bugs found by the tester vs bugs the owner reports from the live game
iss = [{"number": 1, "labels": [{"name": "bug"}], "body": "found by the tester\n" + T.TESTER_MARK},
       {"number": 2, "labels": [{"name": "bug"}], "body": "Owner (27 Nov): no voice ![photo](https://x/y.jpg)"},
       {"number": 3, "labels": [{"name": "bug"}], "body": "<img src=a.png> skip does nothing"},
       {"number": 4, "labels": [{"name": "enhancement"}], "body": "Owner wants a new game"},
       {"number": 5, "labels": [{"name": "bug"}], "body": "CI found it"}]
assert T.bug_sources(iss) == {"tester": 1, "owner": 2}
print("ok dashboard")
# #6464: a fault outside the Acceptance list that main also has does not FAIL the PR; it ends in exactly one open task
import provider_run as PR6464
codex6464 = PR6464.test_ask(_R, 618, 640, "T2")
for who, text in (("cloud", T.prompt(618, 640, "T2", T.preview_url(640))), ("codex", codex6464)):
    for s in ("outside the Acceptance list", "points the owner added in the comments count as the list", "also happens on main", "does not make a FAIL",
              "your scenarios, the regression tour and the fit check", "-> pass (fault also on main)",
              "a missed Acceptance point (also when main has it too)", "a fault the PR adds or makes worse", "a fault not shown on main", "main could not be run", "did not show the same symptom",
              "same steps at the same screen size", "beside the PR's preview", "--port 8789", "the main commit", "what was seen", "MAIN-FAULT:", "do not file it yourself"):
        assert s in text, (who, s)
    assert "wrong behaviour in one is FAIL, except a fault also on main" in text, who
assert "git fetch origin main" in p or "git fetch origin main" in T.prompt(618, 640, "T2", T.preview_url(640))
cloud6464 = T.prompt(618, 640, "T2", T.preview_url(640))
assert "git worktree add --detach" in cloud6464 and "state=open" in cloud6464
assert "_factory/main/oren2/ci/local_preview.js --port 8789" in codex6464 and "_factory/main_commit.txt" in codex6464 and "_factory/open_issues.txt" in codex6464
print("ok #6464 prompts")

LINE = "MAIN-FAULT: add-14-1 shows no sum | main: abc1234 | task: new | repro: open add 14, tap 1, phone 390x844 | seen on main: the sum stays empty"
BODY = "SCENARIO 1: add -> pass (fault also on main)\n" + LINE + "\nTEST: PASS"
got = T.main_faults(BODY)
assert got == [{"title": "add-14-1 shows no sum", "main": "abc1234", "task": 0, "repro": "open add 14, tap 1, phone 390x844", "seen": "the sum stays empty"}], got
assert T.main_faults("MAIN-FAULT: x | repro: y") == [] and T.main_faults("MAIN-FAULT: x | main: nope | repro: y") == [] and T.main_faults("we saw MAIN-FAULT: x | main: abc1234 | repro: y") == []   # not shown on main = no fault on main

class Gh:
    """file.py and the issue read, refusing what the real ones refuse."""
    def __init__(self, fail=0, closed=(), titles=None): self.fail, self.closed, self.filed, self.comments, self.calls, self.next = fail, set(closed), dict(titles or {}), [], [], 900
    def __call__(self, cmd):
        cmd = [str(c) for c in cmd]; self.calls.append(cmd)
        if cmd[:2] == ["gh", "api"]:
            n = int(cmd[2].rsplit("/", 1)[-1])
            return 0, json.dumps({"state": "closed" if n in self.closed else "open"})
        kind = cmd[2]; arg = lambda k: cmd[cmd.index(k) + 1]
        assert cmd[1].endswith("file.py") and "--wait" in cmd and "--project" in cmd, cmd
        if self.fail: self.fail -= 1; return 1, "gh: 502"
        if kind == "comment": self.comments.append((int(arg("--issue")), arg("--body"))); return 0, "https://github.com/o/r/issues/1#c"
        title = arg("--title")
        assert "## Acceptance" in arg("--body") and "needs-triage" in cmd, cmd
        if title in self.filed: return 2, f"duplicate of #{self.filed[title]} ({'CLOSED' if self.filed[title] in self.closed else 'OPEN'}) in o/r: comment there instead"
        self.next += 1; self.filed[title] = self.next; return 0, f"https://github.com/o/r/issues/{self.next}"
told = []
def fresh(): return Path(tempfile.mkdtemp(prefix="main-fault-"))
def run_faults(body, gh, runs, pr=640): return T.file_main_faults(pr, body, run=gh, tell=told.append, runs=runs, sleep=lambda s: None)
from pathlib import Path
# a new fault: one task, with the repro, the main commit and the PR, and the PR is told its number; the same PASS read twice does nothing more
gh, runs = Gh(), fresh()
assert run_faults(BODY, gh, runs) == [901]
filed = [c for c in gh.calls if c[2:3] == ["issue"]][0]; text = filed[filed.index("--body") + 1]
assert "open add 14, tap 1, phone 390x844" in text and "abc1234" in text and "#640" in text and T.TESTER_MARK in text and "the sum stays empty" in text
assert [n for n, _ in gh.comments] == [640] and "#901" in gh.comments[0][1] and not T.RESULT.search(gh.comments[0][1])
n = len(gh.calls)
assert run_faults(BODY, gh, runs) == [901] and len(gh.calls) == n and len(gh.filed) == 1, "the same PASS read twice"
# the same fault on another PR: the open task gets a comment
assert run_faults(BODY, gh, runs, pr=641) == [901] and len(gh.filed) == 1 and [k for k, _ in gh.comments] == [640, 901, 641]
# a known task named by the tester gets the comment; a closed one does not count
gh, runs = Gh(), fresh()
assert run_faults(BODY.replace("task: new", "task: #77"), gh, runs) == [77] and not gh.filed and [k for k, _ in gh.comments] == [77, 640] and "abc1234" in gh.comments[0][1] and "#640" in gh.comments[0][1]
gh, runs = Gh(closed=[77]), fresh()
assert run_faults(BODY.replace("task: new", "task: #77"), gh, runs) == [901]
# file.py finds it already: an open duplicate gets the comment, a closed one is filed anew
title = "Fault also on main: add-14-1 shows no sum"
gh, runs = Gh(titles={title: 55}), fresh()
assert run_faults(BODY, gh, runs) == [55] and [k for k, _ in gh.comments] == [55, 640]
gh, runs = Gh(titles={title: 55}, closed=[55]), fresh()
assert run_faults(BODY, gh, runs) == [901] and len(gh.filed) == 2
print("ok #6464 one task per fault")

# a filing that fails: tried again, then ONE line with the repro to the orchestrator; never raises, never holds the PR
gh, runs, told[:] = Gh(fail=2), fresh(), []
assert run_faults(BODY, gh, runs) == [901] and told == []
gh, runs, told[:] = Gh(fail=99), fresh(), []
assert run_faults(BODY, gh, runs) == [] and len(told) == 1 and "\n" not in told[0] and "open add 14, tap 1" in told[0] and "#640" in told[0] and "abc1234" in told[0]
assert run_faults(BODY, gh, runs) == [] and len(told) == 1, "one line, not one per read"
gh.fail = 0
assert run_faults(BODY, gh, runs) == [901], "a later read tries again"
def boom(cmd): raise OSError("no gh")
told[:] = []; assert run_faults(BODY, boom, fresh()) == [] and len(told) == 1
told[:] = []; run_faults("SCENARIO 1: add -> pass (fault also on main)\nTEST: PASS", Gh(), fresh()); assert len(told) == 1 and "MAIN-FAULT" in told[0], "a fault with no usable line is not lost"
# the gate files on the result it reads, and the PR goes on
seen6464 = []
old = T.file_main_faults; T.file_main_faults = lambda pr, body, **k: seen6464.append((pr, body))
try:
    assert T.gate("TEST: T2\nVERDICT: PASS", lambda lv: (BODY, "TEST: PASS"), pr=640)[0] == "merge" and seen6464 == [(640, BODY)]
    assert T.gate("TEST: T2", lambda lv: ("x", ""), existing={"line": "TEST: FAIL a", "body": BODY}, pr=640)[0] == "fix" and len(seen6464) == 2
finally: T.file_main_faults = old
RUNNER6464 = (ROOT / "tools/runner/runner.py").read_text(encoding="utf-8")
assert RUNNER6464.count("pr=pr, tell=tell_orchestrator)") == 2, "both runner gate calls file the faults"
for f in (".claude/skills/flow-tester/SKILL.md", "docs/agents/flow-runner.md"):
    doc = (ROOT / f).read_text(encoding="utf-8")
    for s in ("outside the Acceptance list", "also happens on main", "does not make a FAIL", "-> pass (fault also on main)", "MAIN-FAULT:", "a missed Acceptance point", "makes worse", "not shown on main", "same screen size", "exactly one open task"):
        assert s in doc, (f, s)
print("ok #6464 filing retry, gate, docs")
print("PASS test_tester")
