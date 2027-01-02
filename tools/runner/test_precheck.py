"""#1755: the deterministic pre-check before the Opus review: fail -> FIX text for the worker, no review; pass -> None (the review is unchanged);
never approves. Run: python3 tools/runner/test_precheck.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import json, sys
sys.argv.append("--dry-run")
import precheck as P, runner as R, prfake

def f(path, a=1, d=0): return {"path": path, "additions": a, "deletions": d}
GOOD = {"isDraft": False, "labels": [{"name": "pack"}], "body": "Summary\nFixes o/r#7", "files": [f("tools/runner/x.py", 40, 2), f("tools/runner/test_x.py", 9), f("oren2/index.html", 9000), f("oren2/cf/public/index.html", 9000)],
        "statusCheckRollup": [{"name": "tests", "status": "COMPLETED", "conclusion": "SUCCESS"}, {"name": "kidname", "status": "IN_PROGRESS", "conclusion": ""}]}
# pass: none of the checks fire (a pending check is no failure; the huge built files are not counted)
assert P.check(GOOD, 7) == [] and P.run(GOOD, 7) is None
# each rule fails with its own plain reason
def bad(**k): return P.check({**GOOD, **k}, 7)
assert any("CI check failed: tests" in x for x in bad(statusCheckRollup=[{"name": "tests", "conclusion": "FAILURE"}]))
# #4119: a bench run cancelled by its concurrency group is not red when the newer run of the same check on the head passed (newest run per check, #2893)
_dup = [{"name": "bench", "workflowName": "bench", "conclusion": "CANCELLED", "startedAt": "2026-12-15T04:43:41Z"},
        {"name": "bench", "workflowName": "bench", "conclusion": "SUCCESS", "startedAt": "2026-12-15T04:43:44Z"}]
assert P.failed_names({"statusCheckRollup": _dup}) == [] and P.failed_names({"statusCheckRollup": _dup[::-1]}) == []
assert P.failed_names({"statusCheckRollup": [{**_dup[1], "startedAt": "2026-12-15T04:40:00Z"}, _dup[0]]}) == ["bench"], "the newest run cancelled = red"
assert any("too big" in x for x in bad(files=[f("a.py", 6000, 1)])) and not any("too big" in x for x in bad(files=[f("a.py", 6000)]))
assert P.check({**GOOD, "files": [f("a.md", 6001)]}, 7, max_lines=0) == [], "cap 0 = off"
assert any("node_modules" in x for x in bad(files=[f("oren2/node_modules/x/y.js")])) and any("package" in x for x in bad(files=[f("package-lock.json")]))
assert any("only one of" in x for x in bad(files=[f("oren2/index.html")]))
# #3557: a factory scenario file is the test of its fix: code + only a scenario is not "no test in the PR", and scenarios do not count toward the file cap
SCN = "tools/runner/scenarios_5523/%s.py"
assert any("no test in the PR" in x for x in bad(files=[f("tools/runner/x.py")])) and bad(files=[f("tools/runner/x.py"), f(SCN % "a")]) == [] and bad(files=[f(SCN % "a")]) == []
assert P.new_fails({**GOOD, "files": [f(SCN % i) for i in range(P.MAX_FILES + 5)]}) == [] and P.new_fails({**GOOD, "files": [f(f"tools/m{i}.py") for i in range(P.MAX_FILES + 1)]})
assert any("Fixes #7" in x for x in bad(body="no link")) and not bad(body="Closes #7") and any("Fixes #7" in x for x in bad(body="Fixes #77"))
assert bad(labels=[{"name": "blocked"}]) == [] and P.review_gate({**GOOD, "labels": [{"name": "blocked"}]}, 7)[0] == "wait", "#6838: a `blocked` PR is a hold, not a failure"
# the FIX text is a normal RED verdict the runner's loop understands, says no review was started, and a pass text never exists
txt = P.run({**GOOD, "body": ""}, 7)
kind, text, _ = R.parse_verdict(txt)
assert kind == "fix" and "pre-check" in text and "Fixes #7" in text and "never approves" in txt
assert P.run({**GOOD, "body": ""}, 7, ) and P.run({**GOOD, "body": ""}, 7, {"precheck": False}) is None, "switch off"
assert R.parse_verdict(P.verdict_text(["x"]))[0] == "fix" and all(R.parse_verdict(P.verdict_text(["x"]))[0] != k for k in ("pass", "notes", "purple"))
# runner wiring: gh read -> text or None; unreadable / error -> None (the review starts as before, never blocked by the pre-check)
orig = R.gh
try:
    R.gh = prfake.gh({**GOOD, "body": ""})
    assert R.precheck_text(7, 5).startswith("VERDICT: FIX")
    R.gh = prfake.gh(GOOD); assert R.precheck_text(7, 5) is None
    # #2303: a MERGED or CLOSED PR gets no VERDICT (editing a merged body changes nothing), whatever is wrong with it; an OPEN one is checked as before
    for _st, _want in (("MERGED", False), ("CLOSED", False), ("OPEN", True)):
        R.gh = prfake.gh({**GOOD, "body": "no link", "state": _st}); assert (R.precheck_text(7, 5) is not None) == _want, _st
    # #4275: the description and labels come from a live REST read of the PR in the current repo, never the shared snapshot (`pr view`, up to 180 s old)
    for _stale, _fresh in (({**GOOD, "body": "no link"}, GOOD), ({**GOOD, "files": [f("node_modules/x.js")]}, GOOD)):
        _calls = []; R.gh = prfake.gh(_fresh, stale=_stale, calls=_calls)
        assert R.precheck_text(7, 5) is None, "the stale cached answer decided the verdict"
        assert not [c for c in _calls if c[:2] == ("pr", "view")], _calls
        assert ("api", f"repos/{R.cur_repo()}/pulls/5") in _calls, _calls
        R.gh = prfake.gh(_stale, stale=_fresh); assert (R.precheck_text(7, 5) or "").startswith("VERDICT: FIX"), "a fresh bad body/label is still sent back"
    # the flaky rerun and the changed files still reach the pre-check on the REST read (#3676)
    R.gh = prfake.gh({**GOOD, "files": [f("a.py", 6000, 1)]}); assert "too big" in (R.precheck_text(7, 5) or "")
    R.gh = prfake.gh({**GOOD, "statusCheckRollup": [{"name": "tests", "status": "COMPLETED", "conclusion": "FAILURE"}]})
    _fr = R.flaky_rerun; R.flaky_rerun = lambda n, pr, names, log=None: {"flaky": [], "real": list(names)}
    try: assert "CI check failed: tests" in (R.precheck_text(7, 5) or "")
    finally: R.flaky_rerun = _fr
    R.gh = lambda *a, **k: (1, ""); assert R.precheck_text(7, 5) is None
    R.gh = lambda *a, **k: (0, "not json"); assert R.precheck_text(7, 5) is None
finally: R.gh = orig
# the review branch order in the run loop: the pre-check sits before the API lane and the cloud review
src = open(R.__file__, encoding="utf-8").read()
assert src.index("(pc := tests_gate(n, pr, log)) is not None") < src.index("(api := api_review(n, pr, rred") < src.index("elif where == \"remote\":                  # #134"), "pre-check before every review start"

# ---- #2061: the review waits for the tools check; the worker prompt names the static CI rules; the FIX share line ----
T_PENDING = {**GOOD, "statusCheckRollup": [{"name": "tools", "status": "IN_PROGRESS", "conclusion": ""}]}
assert P.tests_pending(T_PENDING) and not P.tests_pending(GOOD) and not P.tests_pending({**GOOD, "statusCheckRollup": []})
assert P.tests_pending({"statusCheckRollup": [{"name": "tools", "status": "QUEUED"}]}), "queued = pending"
_DRAFT = [{"name": "tools", "status": "COMPLETED", "conclusion": "SUCCESS"}, {"name": "tests-draft", "status": "COMPLETED", "conclusion": "SUCCESS"}]   # #2468: a draft run without the game shards
assert P.tests_pending({"statusCheckRollup": _DRAFT}) and not P.ci_green({"statusCheckRollup": _DRAFT}), "a head with only its draft run waits for `tests`"
assert P.review_gate({**GOOD, "statusCheckRollup": _DRAFT}, 1) == ("wait", "the full test run (game shards) has not finished since the PR was a draft"), P.review_gate({**GOOD, "statusCheckRollup": _DRAFT}, 1)
_READY = _DRAFT + [{"name": "tests", "status": "COMPLETED", "conclusion": "SUCCESS"}]
assert not P.tests_pending({"statusCheckRollup": _READY}) and P.ci_green({"statusCheckRollup": _READY}), "the full run after `ready` ends the wait"
assert not P.tests_pending({"statusCheckRollup": [{"name": "tools", "status": "COMPLETED", "conclusion": "SUCCESS"}]})
# #5547: `tools` is a matrix job, so its checks are named "tools (1)" and "tools (2)": pending and green must still see them
for _st in ("QUEUED", "IN_PROGRESS"):
    assert P.tests_pending({"statusCheckRollup": [{"name": "tools (1)", "status": "COMPLETED", "conclusion": "SUCCESS"}, {"name": "tools (2)", "status": _st}]}), _st
_PARTS = [{"name": f"tools ({i})", "status": "COMPLETED", "conclusion": "SUCCESS"} for i in (1, 2)]
assert P.ci_green({"statusCheckRollup": _PARTS}) and not P.tests_pending({"statusCheckRollup": _PARTS})
assert P.review_gate({**GOOD, "statusCheckRollup": [{"name": "tools (2)", "status": "QUEUED"}]}, 1) == ("wait", "a test check is still running: tools (2)")
assert not P.tests_pending({"statusCheckRollup": [{"name": "tools", "status": "COMPLETED", "conclusion": "FAILURE"}]}), "red is not pending: item 1 sends it back at once"
assert any("CI check failed: tools" in x for x in P.check({**GOOD, "statusCheckRollup": [{"name": "tools", "status": "COMPLETED", "conclusion": "FAILURE"}]}, 7))
orig = R.gh
try:   # live state (#5019: the named checks by REST, prfake): pending -> waits (sleeps), then green -> None; red -> FIX text at once
    seq = [T_PENDING, T_PENDING, GOOD]; got = {"n": 0}
    def _now():
        return seq[min(got["n"], len(seq) - 1)]
    _f = prfake.gh(_now); sl = []
    def _seq_gh(*a, **k):
        if a and a[0] == "api" and a[1].split("?")[0].endswith("/pulls/5"): got["n"] += 1
        return _f(*a, **k)
    got["n"] = -1; R.gh = _seq_gh
    assert R.wait_tools_green(7, 5, sleep=sl.append, max_wait_s=600, step_s=60) == "green" and len(sl) == 2, sl
    R.gh = prfake.gh(T_PENDING); sl = []
    assert R.wait_tools_green(7, 5, sleep=sl.append, max_wait_s=300, step_s=60) == "timeout" and len(sl) == 5
    R.gh = lambda *a, **k: (1, ""); assert R.wait_tools_green(7, 5, sleep=lambda s: None) == "green", "unreadable: the review starts as before"
    # #2162/#5019: under a low budget the wait still waits (no green on a pending check) but polls 5x slower: few reads
    calls = []; R.gh = prfake.gh(T_PENDING, calls=calls); sl = []
    ob = R.ghcache.budget.level
    try:
        for lv in ("slow", "critical"):
            R.ghcache.budget.level = lambda lv=lv: lv; calls.clear(); sl.clear()
            assert R.wait_tools_green(7, 5, sleep=sl.append, max_wait_s=600, step_s=60) == "timeout" and sl == [300, 300], (lv, sl)
        R.ghcache.budget.level = lambda: "normal"; sl.clear()
        assert R.wait_tools_green(7, 5, sleep=sl.append, max_wait_s=120, step_s=60) == "timeout" and calls and sl == [60, 60]
    finally: R.ghcache.budget.level = ob
finally: R.gh = orig
gate = open(os.path.join(os.path.dirname(R.__file__), "runner_gate.py"), encoding="utf-8").read()
assert gate.index("R.wait_tools_green(n, pr, log=log, sleep=slept") < gate.index("return R.precheck_text(n, pr, log)") and "tests_gate(n, pr, log)" in src, "#3676: the wait comes before the pre-check, both inside the tests gate"
for t in ("test_localcfg_readers", "test_no_gh_bypass", "test_quiet", "test_utf8run", "test_owner_scripts_flags"):
    assert t in R.ACCEPT, f"the worker prompt does not name {t}"
    assert any(os.path.exists(os.path.join(os.path.dirname(R.__file__), d, f"{t}.py")) for d in (".", "..")), f"{t} does not exist"
ev = [{"event": "review_fix", "ci_rule": True}, {"event": "review_fix"}, {"event": "review_fix"}, {"event": "review_pass"}]
assert P.fix_share_line(ev) == "FIX-SHARE: 1 of 3 review FIX rounds came from a CI rule (33 percent; target under 30 for 3 days, #2061)"
assert "none" in P.fix_share_line([]) and "0 of 1" in P.fix_share_line([{"event": "review_fix"}])
assert P.ci_rule_fix("VERDICT: FIX pre-check (no review was started): CI check failed: tools") and not P.ci_rule_fix("VERDICT: FIX the PR body has no Fixes")
# #2455 (round 2): a red check names the local command that reproduces it, and a conflict with main is its own line (#2588, #2595 lost rounds to both)
assert any("python3 tools/run_tool_tests.py" in x for x in bad(statusCheckRollup=[{"name": "tools", "conclusion": "FAILURE"}]))
assert any("tests/run.sh" in x for x in bad(statusCheckRollup=[{"name": "shard (2)", "conclusion": "FAILURE"}]))
assert any("buildcheck.py" in x for x in bad(statusCheckRollup=[{"name": "tools", "conclusion": "FAILURE"}]))
assert any("conflict" in x and "main" in x for x in bad(mergeable="CONFLICTING")) and not any("conflict" in x for x in bad(mergeable="UNKNOWN")) and not any("conflict" in x for x in bad(mergeable="MERGEABLE"))
# #2455: the worker runs the same pre-check on its own PR before DONE (`precheck.py --pr <n> <issue>`), so a bounce costs no fix round
assert "precheck.py --pr" in R.ACCEPT, "the worker prompt names the self pre-check"
import pr_rest
def fake_view(n, repo, fields, call, default_repo=None): return 0, json.dumps({**GOOD, "body": "no link"})
_v = pr_rest.view; pr_rest.view = fake_view
try:
    assert P.main(["--pr", "5", "7"]) == 1, "missing Fixes line fails"
    pr_rest.view = lambda *a, **k: (0, json.dumps(GOOD)); assert P.main(["--pr", "5", "7"]) == 0
    pr_rest.view = lambda *a, **k: (1, "pr_rest: boom"); assert P.main(["--pr", "5", "7"]) == 2, "unreadable = exit 2, not a pass"
finally: pr_rest.view = _v
assert P.main(["--pr"]) == 2 and P.main([]) == 2
# #3230: a pre-check bounce ("no review was started") is no review, so it is no fix round
REAL = "VERDICT: FIX the button is not in Hebrew"
assert P.is_bounce(txt) and P.is_bounce("FIX pre-check (no review was started): x") and P.is_bounce("  VERDICT: FIX pre-check (no review was started): x")
assert not P.is_bounce(REAL) and not P.is_bounce("") and not P.is_bounce(None) and not P.is_bounce("VERDICT: FIX pre-check of the diff is wrong")
def rounds(verdicts, cap=P.BOUNCE_FREE):
    """walk a list of FIX verdicts the way the runner loop does: -> the number of fix rounds counted"""
    rnd = free = 0
    for v in verdicts: rnd, free = P.count_fix(rnd, free, v, cap)
    return rnd
PRE = P.verdict_text(["the PR has no Fixes #7 line"])
assert rounds([PRE, PRE, REAL]) == 1, "two pre-check bounces + one real FIX = ONE fix round"
assert rounds([REAL, REAL]) == 2 and rounds([PRE]) == 0 and rounds([]) == 0
assert rounds([PRE] * 10 + [REAL], cap=3) == 8, "a pre-check that never ends is not free forever: past the cap each bounce counts"
import inspect   # the runner's review/fix loop counts rounds with count_fix (the loop itself is one huge function: checked by its source)
_src = inspect.getsource(R)
assert "precheck.count_fix(" in _src and "for rnd in range(1, FIX_ROUNDS + 2)" not in _src, "the fix loop must not count a pre-check bounce as a round (#3230)"
print("test_precheck: ok")

# ---- #3269: a nameless failed item is never called `check` (the real job `check` has the build hint) ----
def ci(*items): return P.check({**GOOD, "statusCheckRollup": list(items)}, 7)
assert ci({"conclusion": "STARTUP_FAILURE"}) == [], "nameless STARTUP_FAILURE is skipped (the review and merge gate still run)"
w = ci({"conclusion": "FAILURE", "workflowName": "disarm-stale"})
assert len(w) == 1 and "CI check failed: disarm-stale" in w[0] and "buildcheck.py" not in w[0], "reported under the workflow name"
assert ci({"conclusion": "CANCELLED"}) == [], "#4359: a nameless CANCELLED entry is no fixable red (it blocked three issues with a no-push fix round)"
assert P.failed_names({**GOOD, "statusCheckRollup": [{"conclusion": "CANCELLED"}, {"name": "tests", "conclusion": "SUCCESS"}]}) == []
assert P.failed_names({**GOOD, "statusCheckRollup": [{"name": "tests", "conclusion": "CANCELLED"}]}) == ["tests"], "a named CANCELLED stays red"
u = ci({"conclusion": "FAILURE"})
assert len(u) == 1 and "unnamed check" in u[0] and "buildcheck.py" not in u[0] and P.GENERIC_HINT in u[0], "nameless FAILURE: generic hint"
assert P.GENERIC_HINT in ci({"name": "check", "conclusion": "FAILURE"})[0], "#4553: tests.yml has no check job since #2468 (buildcheck is a tools step): generic hint"
assert ci({"workflowName": "w", "conclusion": "STARTUP_FAILURE"}) != [], "a named STARTUP_FAILURE is still reported"

# ---- #4037: a PR for an issue with a live or owner step, or a main-red issue, says `Refs`, never a closing word ----
LIVE_BODY = "## Acceptance\n- [ ] the card shows the line\n- [ ] a LIVE: line measuring it is posted after the deploy\n\nOut of scope: x"
assert P.needs_refs([], LIVE_BODY) and P.needs_refs(["main-red", "P0"], "## Acceptance\n- [ ] main is green") and P.needs_refs([], "## Acceptance\n- [ ] the owner key step is done on the phone")
assert not P.needs_refs(["pack"], "## Acceptance\n- [ ] a test covers it\n- [ ] the doc names it\n\n## Out of scope\n- a live read of production") and not P.needs_refs([], "")
assert not P.needs_refs([], "Some text about live things\n## Acceptance\n- [ ] a test covers it"), "only the Acceptance section counts"
# ---- #4222: `phone` inside a hyphenated suite name is no owner phone step ----
def _acc(t): return "## Acceptance\n- [ ] " + t + "\n"
assert P.needs_refs([], _acc("the suites console-desktop and console-phone pass")) == "", "A: console-phone is a CI suite"
assert P.needs_refs([], _acc("the phone-width layout test passes")) == "", "B: phone-width is a test name"
assert P.needs_refs([], _acc("test on the phone")), "C: a plain phone step still counts"
assert P.needs_refs([], _acc("on the owner's phone.")), "D: phone before a full stop still counts"
assert P.needs_refs([], _acc("a live-proof comment is posted")), "E: live-proof keeps counting"
# ---- #4883: the adjective 'live' before another noun is no live step; a live READ/proof still is ----
assert P.needs_refs([], _acc("one with a live tab still is counted")) == "", "F: live tab is no live step"
assert P.needs_refs([], _acc("a live worker and a live cloud fix round are listed")) == "", "G: live worker/round is no live step"
assert P.needs_refs([], _acc("a live read shows the lanes line")), "H: a live read still counts"
assert P.needs_refs([], _acc("a live check after the deploy passes")), "I: a live check still counts"
assert P.needs_refs([], _acc("works on the live site")), "J: on the live site still counts"
assert P.needs_refs([], _acc("seen in production")), "K: in production still counts"
assert P.needs_refs([], _acc("the new page is live.")), "L: 'is live' at the end still counts"
# ---- #4870: the adverb 'live' mid-sentence is a live step; the adjective still is not ----
for t in ("the card goes live after deploy", "the line is shown live on the board", "the page is live (on the site) and readable", "it works live in the dock"):
    assert P.needs_refs([], _acc(t)), ("adverb live counts", t)
assert P.needs_refs([], _acc("a live tab on the board is counted")) == "", "M: live tab (adjective) is still no live step"
assert not P.check({**GOOD, "body": "Fixes o/r#7"}, 7, info={"labels": [], "body": _acc("the suites console-desktop and console-phone pass")}), "Fixes is accepted for case A"
# ---- #5173: a rolling-list finding line (it carries an fp: token) is a quote from a review, not an Acceptance point ----
_FINDING = "- [4/minor] @tools/x.py:3 the CI run called \"feel phone\" is named wrong (PR #9) fp:0a1b2c3d d:2026-12-22"
assert P.needs_refs([], _acc("a test covers it") + _FINDING + "\n") == "", "M: a finding line is skipped"
assert P.needs_refs([], _acc('the run "feel phone" is named')), "N: the same word in a normal point still counts"
assert P.needs_refs([], _acc("a test covers it") + _FINDING + "\n- [ ] test on the phone\n"), "O: a normal point next to a finding still counts"
# ---- #6217: a suite name in backticks, `<one word> phone`, is a name and no owner phone step ----
import re, pathlib
CASE_A = "the suites `flow desktop` and `flow phone` pass"
assert P.needs_refs([], _acc(CASE_A)) == "", "#6217 A"
assert P.needs_refs([], _acc("the `lessoncard phone` suite passes")) == "", "#6217 B"
assert P.needs_refs([], _acc("test on the phone")), "#6217 C"
assert P.needs_refs([], _acc("on the owner's phone.")), "#6217 D"
assert P.needs_refs([], _acc("`flow phone` passes, then test on the phone")), "#6217 E: the plain phone step beside a suite name still counts"
assert P.needs_refs([], _acc("`flow phone` passes, then a live check")), "the other step words beside a suite name still count"
assert P.needs_refs([], _acc("`test on the phone`")) and P.needs_refs([], _acc("the flow phone suite passes")), "more than one word, or no backticks: no suite name"
_suites = {"day-path phone", "lessoncard phone", "chess9 phone"}
_ot = pathlib.Path(P.__file__).resolve().parents[2] / "oren2" / "tests"      # game-tree-ok: guarded, only the three names above without the game tree
if _ot.is_dir():
    _real = set(re.findall(r'"([^"\s]+ phone)"', (_ot / "run.sh").read_text(encoding="utf-8"))) | {l for l in (_ot / "suites-extra.txt").read_text(encoding="utf-8").splitlines() if re.fullmatch(r"\S+ phone", l)}
    assert len(_real) > 30 and _suites <= _real, _real
    _suites = _real
for _s in sorted(_suites): assert P.needs_refs([], _acc(f"the `{_s}` suite passes")) == "", _s
# the proof rule reads the same cleaned text: such a point needs a proof line, a real phone step still does not
_pt = lambda body, *points: P.new_fails({"body": body, "files": []}, {"labels": [], "body": "## Acceptance\n" + "".join(f"- [ ] {t}\n" for t in points)})
_got = _pt("Fixes o/r#7", CASE_A, "test on the phone")
assert len(_got) == 1 and "point 1 (" in _got[0] and "2 (" not in _got[0], _got
assert _pt("Fixes o/r#7\n\nAcceptance:\n1. `oren2/tests/run.sh`\n", CASE_A) == []
print("test_precheck #6217 ok")
info = {"labels": [], "body": LIVE_BODY}
assert not P.check({**GOOD, "body": "Summary\nRefs o/r#7"}, 7, info=info), "Refs is right for a live step"
assert any("Refs" in x and "live" in x for x in P.check({**GOOD, "body": "Fixes o/r#7"}, 7, info=info)), "a closing word is refused"
assert any("Refs" in x for x in P.check({**GOOD, "body": "Closes #7"}, 7, info={"labels": ["main-red"], "body": ""}))
assert any("Refs" in x for x in P.check({**GOOD, "body": "Refs #7\nFixes #7"}, 7, info=info)), "one closing word anywhere is enough to fail"
assert not P.check({**GOOD, "body": "Fixes o/r#7"}, 7, info={"labels": ["pack"], "body": "## Acceptance\n- [ ] a test"}), "a normal issue still closes with Fixes"
assert any("no `Fixes" in x or "names" in x for x in P.check({**GOOD, "body": "no link"}, 7, info=info)), "no line at all still fails"
assert not P.check({**GOOD, "body": "Refs o/r#7"}, 7), "Refs names the issue (the runner finds it, #3060)"
assert P.check({**GOOD, "body": "Refs #77"}, 7) != [], "another issue's number is no link"
# the runner passes the issue's labels and body; an unreadable issue changes nothing
orig = R.gh
try:
    def _g(*a, **k):
        if a[:2] == ("issue", "view"): return 0, json.dumps({"labels": [{"name": "main-red"}], "body": ""})
        return prfake.gh({**GOOD, "body": "Fixes o/r#7", "state": "OPEN"})(*a, **k)
    R.gh = _g; assert "Refs" in (R.precheck_text(7, 5) or ""), "runner: main-red + Fixes is sent back"
    def _g2(*a, **k):
        if a[:2] == ("issue", "view"): return 1, ""
        return prfake.gh({**GOOD, "body": "Fixes o/r#7", "state": "OPEN"})(*a, **k)
    R.gh = _g2; assert R.precheck_text(7, 5) is None, "issue unreadable: the old rule"
finally: R.gh = orig
print("test_precheck #4037 ok")

# #4427: the CLI (--pr) uses the config's size cap, like the runner; precheck does not import the whole runner for its gh call
assert P.cfg_max_lines({"precheck_max_lines": 123}) == 123 and P.cfg_max_lines({}) == P.DEFAULT_MAX_LINES
assert P.cfg_max_lines() == int(__import__("localcfg").load(P.Path(P.__file__).parent).get("precheck_max_lines", P.DEFAULT_MAX_LINES))
import pr_rest, io, contextlib
_pr = {**GOOD, "files": [f("a.py", 100), f("test_a.py", 50)]}
pr_rest.view = lambda *a, **k: (0, json.dumps(_pr)); P.issue_info = lambda i, gh=None: None; _cap = [150]
P.cfg_max_lines = lambda cfg=None: _cap[0]
with contextlib.redirect_stdout(io.StringIO()) as _o: rc = P.main(["--pr", "5", "7"])
assert rc == 0, _o.getvalue()
_cap[0] = 100
with contextlib.redirect_stdout(io.StringIO()) as _o: rc = P.main(["--pr", "5", "7"])
assert rc == 1 and "too big" in _o.getvalue(), _o.getvalue()
assert "import runner" not in open(P.__file__, encoding="utf-8").read().split("def _gh")[1]
print("ok #4427 precheck --pr cap from config")

# #5829: is the conflict with main the only point? (the real pre-check line, a reviewer's line) and the other half: any second point keeps the fix round
_cf = lambda **k: P.verdict_text(bad(mergeable="CONFLICTING", **k))
assert P.conflict_only(_cf()), _cf()
assert not P.conflict_only(_cf(body="no link")) and not P.conflict_only(REAL) and not P.conflict_only("") and not P.conflict_only("VERDICT: PASS") and not P.conflict_only("VERDICT: FIX")
assert P.conflict_only("VERDICT: FIX merge conflict in tools/x.py")
for t in ("merge conflict in x.py; add a test", "it conflicts with main and add a test for y", "conflicts with main. The parser drops a line", "two lanes conflict in the scheduler"): assert not P.conflict_only("VERDICT: FIX " + t), t
assert not P.conflict_only("FINDING: 1 @a.py:3 the parser drops a line\nVERDICT: FIX merge conflict with main") and P.conflict_only("FINDING: 1 @a.py:3 merge conflict\nVERDICT: FIX merge conflict with main")
for separator in (", ", ": "):
    text = "merge conflict in x.py" + separator + "the parser drops a line"
    assert not P.conflict_only("VERDICT: FIX " + text), text
    assert not P.conflict_only("FINDING: 1 @x.py:3 " + text + "\nVERDICT: FIX merge conflict"), text
    assert not P.conflict_only(_cf().replace("\n", separator + "add a test\n", 1))
assert P.conflict_only("VERDICT: FIX merge conflict: merge origin/main")
print("ok #5829 conflict_only")
