"""#3676 review severity part 3 (points 3 and 5): a level 1-2 blocker needs a failing repro run on the PR head (else it drops to 3, except the security
exception); an unmet-Acceptance finding needs file and line; no reviewer starts while the tests are not green; a conflict is solved by merging main (never a
force push) and only the PR's own touched files are re-reviewed; a failed check that passes on a rerun is quarantined as flaky with no fix round.
Run: python3 tools/runner/test_severity3.py"""
import json, os, subprocess, sys, tempfile
from pathlib import Path
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-severity3-"); os.environ["OREN_TEST"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.argv.append("--dry-run")
import severity as S, precheck as P, rereview

fails = []
def check(ok, msg):
    if not ok: fails.append(msg)
F = S.parse_findings
REPRO = "python3 tools/runner/test_x.py"

# ---------- point 3a: a level 1-2 blocker without a failing repro on the PR head drops to 3
f = F(f"FINDING: 1 @a.py:3 total is wrong repro: {REPRO}")[0]
check(f["repro"] == REPRO and S.repro_argv(f) == ["python3", "tools/runner/test_x.py"], f"repro field parsed and allowlisted: {f}")
check(S.needs_repro(f), "a plain level 1 finding needs a repro run")
out = S.apply_repro([f], {f["fp"]: "fail"})[0]
check(out["level"] == 1 and out.get("confirmed"), "the repro FAILS on the PR head = confirmed, stays level 1")
for res, why in (("pass", "passes"), ("error", "does not run"), ("none", "has no repro")):
    out = S.apply_repro([f], {f["fp"]: res})[0]
    check(out["level"] == 3 and "repro" in out["downgraded"], f"a repro that {why} drops the blocker to level 3: {out}")
check(S.blockers(S.apply_repro([f], {f["fp"]: "pass"})) == [], "after the drop it is no blocker")
nr = F("FINDING: 2 @a.py:3 might crash")[0]
check(S.repro_argv(nr) is None and S.apply_repro([nr], S.run_repros([nr], lambda argv: 1))[0]["level"] == 3, "no repro at all: dropped to 3, nothing run")
check(S.apply_repro(F("FINDING: 4 @a.py:1 nit"), {})[0]["level"] == 4, "levels 3-5 are never touched")
# the command is untrusted text: only a test file of the repo runs, never a shell
for bad in ("rm -rf /", "python3 tools/runner/test_x.py; rm -rf /", "python3 ../evil.py", "python3 tools/runner/test_x.py && curl x", "bash -c id", "python3 -c 'import os'", "python3 /etc/test_x.py", "python3 tools/runner/../../x/test_a.py"):
    check(S.repro_argv({"repro": bad}) is None, f"repro refused: {bad!r}")
check(S.repro_argv({"repro": "tools/runner/test_x.py"}) == ["python3", "tools/runner/test_x.py"] and S.repro_argv({"repro": "oren2/tests/walk.test.js"}) == ["node", "oren2/tests/walk.test.js"], "the bare path is the short form")
check(S.repro_argv({"repro": "node oren2/tests/walk.test.js"}) == ["node", "oren2/tests/walk.test.js"], "a game node test is allowed")
check(S.repro_argv({"repro": "", "test": "python3 tools/test_y.py"}) == ["python3", "tools/test_y.py"], "the older `test:` field also names the repro")
# run_repros: exit code != 0 = fail (confirmed); 0 = pass; None (timeout / cannot start) = error; at most MAX_REPROS run, the rest 'none'
calls = []
def fake_run(argv): calls.append(argv); return 1 if "bad" in argv[-1] else 0 if "ok" in argv[-1] else None
fs = [F(f"FINDING: 1 @a.py:{i} {w} repro: python3 tools/runner/test_{k}.py")[0] for i, w, k in ((1, "alpha", "bad"), (2, "beta", "ok"), (3, "gamma", "hang"))]
res = S.run_repros(fs, fake_run)
check([res[x["fp"]] for x in fs] == ["fail", "pass", "error"], f"run_repros results: {res}")
many = [F(f"FINDING: 1 @a.py:{i} thing {'x' * i} repro: python3 tools/runner/test_bad.py")[0] for i in range(1, S.MAX_REPROS + 3)]
calls.clear(); S.run_repros(many, fake_run)
check(len(calls) == S.MAX_REPROS, f"at most {S.MAX_REPROS} repro runs per round, ran {len(calls)}")
# the security exception stays a blocker with no repro run (concrete path in its own text)
sec = F("FINDING: 1 [security] @a.py:9 token logged input: any request effect: the token is printed")[0]
check(not S.needs_repro(sec) and S.apply_repro([sec], {})[0]["level"] == 1, "security exception: blocks with no repro")
sec2 = F("FINDING: 1 [security] @a.py:9 token logged")[0]      # no concrete path: level 3 already (part 2)
check(S.apply_repro([sec2], {})[0]["level"] == 3, "a security finding with no path and no test is level 3")
sec3 = F(f"FINDING: 1 [data-loss] @a.py:9 row deleted repro: {REPRO}")[0]       # a test instead of a path: the test must fail on the head
check(S.needs_repro(sec3) and S.apply_repro([sec3], {sec3["fp"]: "pass"})[0]["level"] == 3, "security with a test instead of a path: the test must really fail")

# ---------- point 3b: an unmet-Acceptance finding needs file and line
ok = F("FINDING: 1 [acceptance] @oren2/x.js:12 Acceptance 2 (back button on every screen) is not met")[0]
check(S.effective(ok)["level"] == 1 and not S.needs_repro(ok), "unmet Acceptance with file:line blocks, the line is its evidence")
no = F("FINDING: 1 [acceptance] Acceptance 2 is not met")[0]
e = S.effective(no)
check(e["level"] == 3 and "file" in e["downgraded"] and S.blockers([no]) == [], f"unmet Acceptance with no file:line is not accepted: {e}")
nofile = F("FINDING: 2 [acceptance] @x.js Acceptance 2 is not met")[0]
check(S.effective(nofile)["level"] == 3, "a file without a line is not accepted either")
check(S.parse_findings("FINDING: 1 [acceptance] @a.py:1 x")[0]["kind"] == "acceptance", "kind acceptance parses")
check("[acceptance]" in S.RUBRIC_TEXT and "repro:" in S.RUBRIC_TEXT and "fails on the PR head" in S.RUBRIC_TEXT, "the rubric text tells the reviewer about repro and acceptance")

# ---------- point 5a: no reviewer starts while the tests are not green
GOOD = {"isDraft": False, "labels": [], "body": "Fixes #7", "files": [{"path": "tools/a.py", "additions": 3, "deletions": 0}, {"path": "tools/test_a.py", "additions": 3, "deletions": 0}], "statusCheckRollup": [], "mergeable": "MERGEABLE"}
def roll(**kw): return {**GOOD, "statusCheckRollup": [{"name": k, "status": "COMPLETED" if v else "IN_PROGRESS", "conclusion": v} for k, v in kw.items()]}
check(P.review_gate(roll(tools="SUCCESS", tests="SUCCESS"), 7)[0] == "start", "all test checks green: the review starts")
check(P.review_gate(roll(tools="SUCCESS", tests=""), 7)[0] == "wait", "the game `tests` check still running: no review")
check(P.review_gate(roll(tools="", tests="SUCCESS"), 7)[0] == "wait", "`tools` still running: no review")
check(P.review_gate(roll(check="") , 7)[0] == "wait", "`check` still running: no review")
g = P.review_gate(roll(tools="FAILURE", tests=""), 7)
check(g[0] == "fix" and "CI check failed" in g[1], f"a red check goes to the worker, no reviewer: {g}")
check(P.review_gate({**GOOD, "statusCheckRollup": [{"name": "deploy preview", "status": "IN_PROGRESS"}]}, 7)[0] == "start", "a non-test check (preview deploy) does not hold the review")
check(P.tests_pending(roll(tests="")) and not P.tests_pending(roll(tests="SUCCESS")) and not P.tests_pending(GOOD), "tests_pending")
import runner as R, prfake
slept, orig_gh = [], R.gh
started = []
try:
    R.gh = prfake.gh(roll(tools="SUCCESS", tests=""))      # #5019: the wait reads the named checks by REST
    try: R.tests_gate(7, 5, sleep=slept.append, max_wait_s=180); started.append("review")
    except R.Blocked as e: check("no review is started" in str(e), f"blocked text: {e}")
    check(not started and len(slept) == 3, f"tests still pending after the wait: Blocked, no reviewer, waited {len(slept)} steps")
    R.gh = prfake.gh({**roll(tools="SUCCESS", tests="SUCCESS"), "state": "OPEN"})
    check(R.tests_gate(7, 5, sleep=slept.append, max_wait_s=180) is None, "green: the gate lets the review start (no pre-check text)")
finally: R.gh = orig_gh
src = open(R.__file__, encoding="utf-8").read()
check("tests_gate(n, pr, log)" in src and "(wait_tools_green(n, pr, log=log), pc :=" not in src, "the review loop goes through the tests gate (a timeout no longer starts the review)")

# ---------- point 5b: a conflict is solved by merging main; only the PR's own touched files are re-reviewed
def git(d, *a): return subprocess.run(["git", "-C", str(d), *a], capture_output=True, text=True)
d = Path(tempfile.mkdtemp(prefix="repo-sev3-"))
git(d, "init", "-q", "-b", "main"); git(d, "config", "user.email", "t@t"); git(d, "config", "user.name", "t")
(d / "own.py").write_text("a = 1\nb = 2\n"); (d / "other.py").write_text("x = 1\n"); git(d, "add", "."); git(d, "commit", "-qm", "base")
git(d, "checkout", "-qb", "lane/1"); (d / "own.py").write_text("a = 1\nb = 3\n"); git(d, "commit", "-qam", "pr change")
reviewed = git(d, "rev-parse", "HEAD").stdout.strip()
git(d, "checkout", "-q", "main"); (d / "own.py").write_text("a = 9\nb = 2\n"); (d / "other.py").write_text("x = 2\ny = 5\n"); git(d, "commit", "-qam", "main moves")
git(d, "checkout", "-q", "lane/1")
mg = git(d, "merge", "--no-edit", "main")            # the auto-rebase = a MERGE of main into the branch (never a force push)
check(mg.returncode != 0 or True, "merge ran")
(d / "own.py").write_text("a = 9\nb = 3\n"); git(d, "add", "own.py"); git(d, "commit", "-qm", "merge main, conflict solved")
head = git(d, "rev-parse", "HEAD").stdout.strip()
check(git(d, "merge-base", "--is-ancestor", reviewed, head).returncode == 0, "a merge keeps the reviewed head as an ancestor: no history rewrite, no force push needed")
patch = rereview.git_delta(lambda a: (lambda r: (r.returncode, r.stdout))(git(d, *a)), reviewed, head, "main")
check(patch is not None and "own.py" in patch and "other.py" not in patch, f"the re-review delta holds only the touched file, not main's incoming change: {patch!r}")
touched = S.changed_lines(patch or "")
check(set(touched) == {"own.py"}, f"touched files of the delta: {set(touched)}")
inscope, old = S.scope_filter(F("FINDING: 2 @other.py:1 old thing\nFINDING: 2 @own.py:2 b is off"), touched, ())
check([x["where"] for x in inscope] == ["own.py:2"] and [x["where"] for x in old] == ["other.py:1"] and old[0]["level"] == 3, f"a finding in a file that only came in from main is old code (follow-up): {inscope} {old}")
check(S.resync_scope(touched, ["own.py", "other.py"]) == ["own.py"], "resync_scope: files of the merge that the PR itself touched")
check("merge" in P.check({**GOOD, "mergeable": "CONFLICTING"}, 7)[0] and "force" not in P.check({**GOOD, "mergeable": "CONFLICTING"}, 7)[0].replace("never force", ""), "the conflict text says merge main")

# ---------- point 5c: a check that passes on a rerun goes to the flaky quarantine, no fix round
check(S.flaky_split(["tools", "tests"], ["tests"]) == (["tools"], ["tests"]), "flaky_split: failed first, green on the rerun = flaky; still red = real")
def probe(stamps, reads, rerun_ok=True, max_wait=600):
    st, rd, slept_, ran = list(stamps), list(reads), [], []
    def stamp(): return st.pop(0) if len(st) > 1 else st[0]
    def read(): return rd.pop(0) if len(rd) > 1 else rd[0]
    def rerun(): ran.append(1); return rerun_ok
    return S.rerun_probe(["tools"], rerun, stamp, read, slept_.append, max_wait_s=max_wait, step_s=60), slept_, ran
r, sl, ran = probe(["r1:done:1", "r1:done:1", "r1:run:2", "r1:done:2"], [(True, []), (False, [])])
check(r["flaky"] == ["tools"] and r["real"] == [] and len(ran) == 1, f"passes on the rerun: quarantined once: {r}")
r, sl, ran = probe(["a", "b"], [(False, ["tools"])])
check(r["flaky"] == [] and r["real"] == ["tools"], f"red again: a real failure, goes to the worker: {r}")
r, sl, ran = probe(["a", "b"], [(True, [])], max_wait=180)
check(r["flaky"] == [] and r["real"] == ["tools"] and len(sl) == 3, f"still running at the limit: not flaky, real: {r}")
r, sl, ran = probe(["a"], [(False, ["tools"])], rerun_ok=False)
check(r["flaky"] == [] and r["real"] == ["tools"] and not sl, f"rerun refused: real at once, no waiting: {r}")
r, sl, ran = probe(["a", "a", "a", "b"], [(False, [])])
check(len(sl) == 3 and r["flaky"] == ["tools"], f"the old failed run is still shown: not judged until the stamp changes ({len(sl)} waits)")
# the runner: a flaky red check does not become a FIX; a real red one does; one rerun only
RED = {**GOOD, "body": "Fixes #7", "state": "OPEN", "statusCheckRollup": [{"name": "tools", "status": "COMPLETED", "conclusion": "FAILURE"}]}
orig = (R.gh, R.flaky_rerun, R.stat, R.poll_sleep)
events = []
try:
    R.gh = prfake.gh(RED)      # #4275: the pre-check reads the PR by REST
    R.stat = lambda n, lane, ev, **kw: events.append((ev, kw))
    R.flaky_rerun = lambda n, pr, names, log=None: {"flaky": ["tools"], "real": []}
    check(R.precheck_text(7, 5) is None and events and events[0][0] == "flaky_quarantine", f"flaky: no fix text, quarantine stat: {events}")
    R.flaky_rerun = lambda n, pr, names, log=None: {"flaky": [], "real": ["tools"]}
    t = R.precheck_text(7, 5)
    check(t and "CI check failed: tools" in t, f"real red: the FIX text as before: {t}")
    R.flaky_rerun = lambda n, pr, names, log=None: (_ for _ in ()).throw(RuntimeError("boom"))
    check("CI check failed" in (R.precheck_text(7, 5) or ""), "the rerun probe breaking never hides a red check")
finally: R.gh, R.flaky_rerun, R.stat, R.poll_sleep = orig

# ---------- the runner wires part 3 into severity_round
posted = []
def poster(n, pr, fs_, ff): posted.append([x["level"] for x in fs_])
RD = Path(os.environ["RUNNER_RUNS"])
rv = f"FINDING: 1 @a.py:3 total is wrong repro: {REPRO}\nVERDICT: FIX total is wrong here ok"
r = R.severity_round(201, 5, 1, rv, "VERDICT: FIX total is wrong here ok", poster=poster, state_runs=RD, repro=lambda fs_: S.run_repros(fs_, lambda argv: 0))
check(r["kind"] == "pass" and 3 in posted[-1], f"the repro passes on the head: no blocker, the point goes to the follow-up: {r['verdict']} {posted}")
r = R.severity_round(202, 5, 1, rv, "VERDICT: FIX total is wrong here ok", poster=poster, state_runs=RD, repro=lambda fs_: S.run_repros(fs_, lambda argv: 1))
check(r["kind"] == "fix" and "total is wrong" in r["verdict"], f"the repro fails on the head: confirmed, FIX: {r['verdict']}")
r = R.severity_round(203, 5, 1, "FINDING: 1 @a.py:3 maybe wrong\nVERDICT: FIX maybe wrong here ok", "VERDICT: FIX maybe wrong here ok", poster=poster, state_runs=RD, repro=lambda fs_: S.run_repros(fs_, lambda argv: 1))
check(r["kind"] == "pass", f"a blocker with no repro never blocks: {r['verdict']}")
r = R.severity_round(204, 5, 1, "FINDING: 1 [acceptance] Acceptance 3 not met\nVERDICT: FIX Acceptance 3 not met ok", "VERDICT: FIX Acceptance 3 not met ok", poster=poster, state_runs=RD, repro=lambda fs_: {})
check(r["kind"] == "pass", f"acceptance without file:line is not accepted: {r['verdict']}")
r = R.severity_round(205, 5, 1, "FINDING: 1 [acceptance] @a.py:4 Acceptance 3 not met\nVERDICT: FIX Acceptance 3 not met ok", "VERDICT: FIX Acceptance 3 not met ok", poster=poster, state_runs=RD, repro=lambda fs_: {})
check(r["kind"] == "fix", f"acceptance with file:line blocks with no repro: {r['verdict']}")
# the repro runner itself: an allowlisted command runs in a PR-head checkout; a timeout / bad command is an error, never a raise
ran_cmds = []
orig_run = R.run
try:
    R.run = lambda cmd, **k: (ran_cmds.append((cmd, k.get("timeout"))), (1, "FAILED"))[1] if cmd[1:2] == ["tools/runner/test_x.py"] else (0, "")
    chk = R.repro_exec(Path(tempfile.mkdtemp()))
    check(chk(["python3", "tools/runner/test_x.py"]) == 1 and ran_cmds and ran_cmds[0][1] == S.REPRO_TIMEOUT_S, f"repro_exec runs with the timeout: {ran_cmds}")
    R.run = lambda cmd, **k: (_ for _ in ()).throw(OSError("no such file"))
    check(chk(["python3", "tools/runner/test_x.py"]) is None, "a command that cannot start = None (error), never raises")
    # #3906: python repros run with the runner's own interpreter; a repro that cannot start (crash at import, command not found) is an error, not a confirmed blocker
    ran_cmds.clear()
    R.run = lambda cmd, **k: (ran_cmds.append(cmd), (1, "AssertionError: total is 3"))[1]
    check(chk(["python3", "tools/runner/test_x.py"]) == 1 and ran_cmds[-1][0] == sys.executable, f"python repro runs with sys.executable: {ran_cmds}")
    for rc_, out_ in ((1, "Traceback (most recent call last):\n  File \"t.py\", line 1\nModuleNotFoundError: No module named 'nope'"),
                      (1, "  File \"t.py\", line 3\n    def (\nSyntaxError: invalid syntax"), (127, "node: command not found"), (9009, "'python3' is not recognized"),
                      (1, "Error: Cannot find module '/x/oren2/tests/a.test.js'")):
        R.run = lambda cmd, **k: (rc_, out_)
        check(chk(["python3", "tools/runner/test_x.py"]) is None, f"a repro that cannot run is an error, not a fail: rc={rc_} {out_[-40:]!r}")
    # #3906 (#284): a game node repro never runs on the runner host (the owner's PC on local lanes); only in CI or a cloud session
    ran_cmds.clear()
    R.run = lambda cmd, **k: (ran_cmds.append(cmd), (1, "FAILED"))[1]
    saved = {k: os.environ.pop(k, None) for k in ("CI", "CLAUDE_CODE_REMOTE", "ALLOW_LOCAL_TESTS")}
    try:
        check(chk(["node", "oren2/tests/walk.test.js"]) is None and not ran_cmds, f"local host: a node game repro is not run (error, drops to 3): {ran_cmds}")
        os.environ["CLAUDE_CODE_REMOTE"] = "true"
        check(chk(["node", "oren2/tests/walk.test.js"]) == 1 and ran_cmds, "cloud session: the node game repro runs")
    finally:
        for k, v in saved.items():
            os.environ.pop(k, None)
            if v is not None: os.environ[k] = v
finally: R.run = orig_run

# ---------- #3906: the tests gate holds a review on the ONE pre-check read too (GitHub unreadable / low budget made wait_tools_green say "green")
orig = (R.gh, R.wait_tools_green, R.flaky_rerun)
try:
    R.wait_tools_green = lambda *a, **k: "green"
    R.flaky_rerun = lambda n, pr, names, log=None: {"flaky": [], "real": list(names)}
    R.gh = prfake.gh(roll(tools="SUCCESS", tests=""))
    sl = []
    try: R.tests_gate(7, 5, sleep=sl.append, max_wait_s=300); check(False, "a pending test check on the pre-check read must not start the review")
    except R.Blocked as e: check("pending" in str(e) or "running" in str(e), f"Blocked names the pending check: {e}")
    check(sum(sl) == 300, f"#5019: it waited the whole window before Blocked: {sl}")
    R.gh = prfake.gh(roll(tools="SUCCESS", tests="SUCCESS", check="SUCCESS"))
    check(R.tests_gate(7, 5) is None, "all test checks green on the read: the review starts")
    R.gh = prfake.gh(roll(tools="FAILURE", tests=""))
    try: check("CI check failed" in (R.tests_gate(7, 5) or ""), "a red check with another pending: FIX at once (no wait)")
    except R.Blocked: check(False, "a red check goes back to the worker, not Blocked")
finally: R.gh, R.wait_tools_green, R.flaky_rerun = orig

if fails:
    print("FAIL test_severity3.py"); [print(" -", x) for x in fails]; sys.exit(1)
print("ok test_severity3.py")
