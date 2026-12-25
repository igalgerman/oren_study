"""#2972 auto-merge armed for an old head must not merge a new head: merge.py disarms on every refusal (and says so), the 15-minute sweep disarms an armed PR
whose current head fails the guard even with no runner pass alive, a failed disarm is an alarm, the runner disarms before it waits for the owner's merge-OK.
Run: python3 tools/runner/test_disarm_stale.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import json, sys
import trust
_login = trust.login
trust.login = lambda c: _login(c) or ("igalgerman" if isinstance(c, dict) else "")
sys.argv.append("--dry-run")
import runner as R, merge as MG, merge_rules as MR
import fakegh
fakegh.install()

H, H2 = "a" * 40, "b" * 40
ok_check = [{"name": "tests", "workflowName": "tests", "conclusion": "SUCCESS", "status": "COMPLETED"}]
def iso(h): return f"2030-01-01T{h:02d}:00:00Z"
def pj(head=H, verdict=True, armed=True, labels=(), draft=False, checks=None):
    cs = [{"body": "ok\nTEST: T0\nVERDICT: PASS", "createdAt": iso(10), "author": {"login": "igalgerman"}}] if verdict else []
    return {"number": 7, "state": "OPEN", "isDraft": draft, "labels": [{"name": l} for l in labels], "headRefOid": head, "headRefName": "lane/5", "body": "Fixes #5",
            "mergeable": "MERGEABLE", "commits": [{"committedDate": iso(1)}], "comments": cs, "files": [{"path": "tools/x.py"}],
            "statusCheckRollup": ok_check if checks is None else checks, "autoMergeRequest": {"enabledAt": iso(2), "enabledBy": {"login": "app/oren-study-bot", "is_bot": True}} if armed else None}

calls, PR, FAIL = [], {}, [False]
def fake_gh(*a, **k):
    calls.append(a)
    if a[:2] == ("pr", "view"): return 0, json.dumps(PR)
    if a[:2] == ("pr", "diff"): return 0, "diff --git a/tools/x.py b/tools/x.py\n+x = 1\n"
    if a[:2] == ("pr", "list"): return 0, json.dumps([{"number": 7, "isDraft": PR.get("isDraft", False)}])
    if a[:2] == ("pr", "merge") and "--disable-auto" in a: return (1, "boom") if FAIL[0] else (0, "")
    if a[:2] == ("pr", "merge"): return 0, ""
    return 0, ""
R.gh = fake_gh
R.ISSUE_LABELS = lambda n, log=None: []
R.GATE = lambda n: "none"
R.MERGE_OK = lambda *a: "closed"
R.APPROVER_OK = lambda *a, **k: False
R.REVIEW_OK = lambda *a, **k: True
R.AUTO_OK = lambda *a, **k: False
MG.merge_where = lambda: "actions"
alarms = []
_real_alarm = MG.alarm
MG.alarm = lambda text, *a, **k: alarms.append(text)
disarms = lambda: [a for a in calls if "--disable-auto" in a]
def go(p, argv):
    PR.clear(); PR.update(p); calls.clear(); alarms.clear(); return MG.main(list(argv))

# 1. merge.py (direct, by hand) refuses an armed PR -> disarms it and says so; unarmed -> no disarm call
rc = go(pj(labels=("owner-merge",)), ["7"]); assert rc == 1 and len(disarms()) == 1, (rc, calls)
rc = go(pj(labels=("owner-merge",), armed=False), ["7"]); assert rc == 1 and not disarms()
# 2. same in the Actions path (review refusal: no VERDICT for the head)
import io, contextlib
def out(argv):
    b = io.StringIO()
    with contextlib.redirect_stdout(b): rc = MG.main(argv)
    return rc, b.getvalue()
PR.clear(); PR.update(pj(verdict=False)); calls.clear()
rc, text = out(["--pr", "7"]); assert rc == 1 and len(disarms()) == 1 and "disarmed" in text, text
# 3. a failed disarm is an alarm to the orchestrator, never silent, and exit 3
FAIL[0] = True; PR.clear(); PR.update(pj(verdict=False)); calls.clear(); alarms.clear()
rc, text = out(["--pr", "7"]); assert rc == 3 and alarms and "7" in alarms[0] and "ALARM" in text, (rc, text, alarms)
FAIL[0] = False
# 4. the head moved after arming and no runner pass is alive: the 15-minute sweep (merge.py --all) finds the armed PR whose current head has no review PASS
for mode in ("actions", "pc"):
    MG.merge_where = lambda m=mode: m
    PR.clear(); PR.update(pj(head=H2, verdict=False)); calls.clear()
    rc, text = out(["--all"]); assert disarms() and "disarmed" in text, (mode, text, calls)
MG.merge_where = lambda: "actions"
# sweep leaves an armed PR alone whose head is fine (review PASS, checks pending: GitHub waits for green)
pend = [{"name": "tests", "workflowName": "tests", "conclusion": "", "status": "IN_PROGRESS"}]
PR.clear(); PR.update(pj(checks=pend)); calls.clear(); out(["--all"]); assert not disarms()
# sweep: Tier R label on the armed PR -> disarmed
PR.clear(); PR.update(pj(labels=("owner-merge",))); calls.clear(); out(["--all"]); assert disarms()
# sweep: a failed disarm is an alarm
FAIL[0] = True; PR.clear(); PR.update(pj(verdict=False)); alarms.clear(); rc, _ = out(["--all"]); assert rc == 3 and alarms; FAIL[0] = False

# 5. the runner: merge_ok_wait disarms before it waits (owner's merge-OK on the new head)
rc_calls = []
R.gh = lambda *a, **k: (rc_calls.append(a) or (0, json.dumps({"labels": [{"name": "owner-merge"}], "body": "Fixes #5", "title": "t", "files": [], "autoMergeRequest": {"x": 1}}))) if a[:2] == ("pr", "view") else (rc_calls.append(a) or (0, ""))
R.with_patches = lambda pr, d, log=None: d.get("labels")
R.effective_labels = lambda labels, f, log=None: (labels, "")
R.AUTO_OK = lambda *a, **k: False; R.APPROVER_ASK = lambda *a, **k: True; R.MERGE_OK_POST = lambda *a, **k: None
try: R.merge_ok_wait(7, H2); raise SystemExit("must wait")
except R.MergeOkWaiting: pass
assert [a for a in rc_calls if "--disable-auto" in a], rc_calls
print("OK test_disarm_stale")
# 6. the runner's own disarm: a failure raises the alarm, never silent
import alerts
raised = []; alerts.raise_alarm = lambda rule, subject, text, **k: raised.append((rule, subject))
R.gh = lambda *a, **k: (1, "boom")
assert R.disable_auto(7) is False and raised == [("AUTO-MERGE-DISARM", "#7")], raised
R.gh = lambda *a, **k: (0, ""); assert R.disable_auto(7) is True
print("OK test_disarm_stale runner alarm")
# 7. the workflows: the disarm runs in pc mode (live config), not only on the 15-minute cron
R.gh = fake_gh
from pathlib import Path as _P
wf = _P(__file__).resolve().parents[2] / ".github" / "workflows"
m = (wf / "merge.yml").read_text()
assert not (wf / "disarm-stale.yml").exists(), "#3177: disarm-stale never started (startup_failure on every run); merge.yml sweep + runner cover the disarm"
step = m.split("Disarm armed auto-merge whose head the guard refuses (any merge_where)")[1].split("      - id: app")[0]
assert "merge.py --sweep" in step and "if:" not in step and "github.token" in step, "the sweep step must not be gated on merge_where=actions"
perms = m.split("needs: merged-tools")[1].split("steps:")[0]
assert "pull-requests: write" in perms
# #3116: GitHub refuses disablePullRequestAutoMerge ("Resource not accessible by integration") to a token without BOTH; the App secrets are an owner to-do, so the sweep must work on the job's own token
assert "contents: write" in perms, "the merge job's own token needs contents: write to disarm auto-merge"
assert "steps.app.outputs.token" not in step and "github.token" in step, "the sweep uses the job's own token, no secret"
MG.merge_where = lambda: "pc"
PR.clear(); PR.update(pj(head=H2, verdict=False)); calls.clear(); rc, text = out(["--sweep"]); assert rc == 0 and disarms() and "disarmed" in text and not [a for a in calls if a[:2] == ("pr", "merge") and "--disable-auto" not in a]
# #3093: in the workflow a failed disarm is an alarm to the orchestrator (+ ::warning::), never a red merge run (the watchdog would open a main-red P0 with no broken code)
FAIL[0] = True; alarms.clear(); rc, text = out(["--sweep"]); assert rc == 0 and alarms and "::warning::" in text and "ALARM" in text, (rc, text); FAIL[0] = False
FAIL[0] = True; alarms.clear(); PR.clear(); PR.update(pj(head=H2, verdict=False)); rc, text = out(["--all"]); assert rc == 0 and alarms, (rc, text); FAIL[0] = False
# #3093: in CI (no hc, no runner state) the REAL alarm is a PR comment through the REST api, once per text; no stub of alarms here
MG.alarm = _real_alarm; os.environ["GITHUB_ACTIONS"] = "true"; posted = []
def ci_gh(*a, **k):
    if a[:1] == ("api",):
        if "POST" in a: posted.append(a); return 0, ""
        return 0, "\n".join(x[-1] for x in posted)
    return fake_gh(*a, **k)
R.gh = ci_gh
FAIL[0] = True; PR.clear(); PR.update(pj(head=H2, verdict=False)); calls.clear()
rc, text = out(["--sweep"]); assert rc == 0 and len(posted) == 1 and "issues/7/comments" in posted[0][-3] and "body=ALARM AUTO-MERGE-DISARM" in posted[0][-1] and "could NOT be disarmed" in posted[0][-1], (rc, posted)
out(["--sweep"]); assert len(posted) == 1, "the same alarm is posted once"
FAIL[0] = False; del os.environ["GITHUB_ACTIONS"]; R.gh = fake_gh
assert '"$rc" = 3' in m and "::warning::disarm failed" in m, "#3093: rc 3 (failed disarm) is a warning in the merge step, not a red run"
# #3093 round 2: the step's shell must parse and the rc 3 branch must run the ::warning:: echo (an echo hidden inside a # comment left `then` empty: bash refused the whole step).
import re, subprocess, shutil
_lines = m.splitlines(); _i = next(i for i, l in enumerate(_lines) if "- name: Merge what is ready" in l)
_r = next(i for i in range(_i, len(_lines)) if _lines[i].strip() == "run: |"); _ind = len(_lines[_r]) - len(_lines[_r].lstrip())
_body = []
for l in _lines[_r + 1:]:
    if l.strip() and len(l) - len(l.lstrip()) <= _ind: break
    _body.append(l)
_script = "\n".join(_body) + "\n"
assert re.search(r'elif \[ "\$rc" = 3 \]; then echo "::warning::disarm failed', _script), "#3093: the rc 3 branch starts with the ::warning:: echo, not a comment"
if shutil.which("bash"):
    _p = subprocess.run([shutil.which("bash") or "bash", "-n"], input=_script, text=True, capture_output=True)
    assert _p.returncode == 0, f"#3093: the 'Merge what is ready' shell does not parse: {_p.stderr}"
    _st = tempfile.mkdtemp(prefix="merge-step-"); _fake = os.path.join(_st, "tools", "runner"); os.makedirs(_fake)
    with open(os.path.join(_fake, "merge.py"), "w") as f: f.write("import sys; sys.exit(3)\n")
    _p = subprocess.run([shutil.which("bash") or "bash", "-c", _script], cwd=_st, text=True, capture_output=True, env={**os.environ, "EVENT": "schedule"})
    assert _p.returncode == 0 and "::warning::disarm failed (--all)" in _p.stdout, ("#3093: exit 3 prints the warning and the run stays green", _p.returncode, _p.stdout, _p.stderr)
print("OK test_disarm_stale workflows")

# 8. #3806: a failed disarm call is checked again before the alarm: a cancelled / timed out call is retried; a PR that is closed, merged or no longer armed needs no alarm;
#    a disarm that really fails (still armed, retry refused too) still raises it.
def scripted(view, merge_results):
    """a fake gh: `pr view` answers from the list `view` (last one repeats), `pr merge --disable-auto` from `merge_results` (last one repeats); -> (gh, log)."""
    log = []; v = list(view); m = list(merge_results)
    def g(*a, **k):
        log.append(a)
        if a[:2] == ("pr", "view"): r = v.pop(0) if len(v) > 1 else v[0]; return r
        if a[:2] == ("pr", "merge") and "--disable-auto" in a: return m.pop(0) if len(m) > 1 else m[0]
        return 0, ""
    return g, log
def vw(state="OPEN", armed=True): return 0, json.dumps({"state": state, "autoMergeRequest": {"enabledAt": iso(2)} if armed else None})
CANCELLED = (1, "context canceled")
# 8a. a cancelled call, the retry works -> no alarm (merge.py path and runner path)
g, log = scripted([vw()], [CANCELLED, (0, "")])
assert MG.disarm(7, g) == "", "retry after a cancelled call"; assert len([a for a in log if "--disable-auto" in a]) == 2
raised.clear(); g, log = scripted([vw()], [CANCELLED, (0, "")]); R.gh = g
assert R.disable_auto(7) is True and not raised, raised
# 8b. a cancelled call, and by the check the PR is already no longer armed (the first call did work) -> no alarm, no second disarm
g, log = scripted([vw(armed=False)], [CANCELLED])
assert MG.disarm(7, g) == "" and len([a for a in log if "--disable-auto" in a]) == 1
raised.clear(); g, log = scripted([vw(armed=False)], [CANCELLED]); R.gh = g; assert R.disable_auto(7) is True and not raised
# 8c. a closed or merged PR needs no alarm, whatever the disarm call said
for st in ("CLOSED", "MERGED"):
    g, _ = scripted([vw(st, armed=False)], [(1, "Pull request is closed")]); assert MG.disarm(7, g) == "", st
    raised.clear(); g, _ = scripted([vw(st, armed=False)], [(1, "Pull request is closed")]); R.gh = g; assert R.disable_auto(7) is True and not raised, st
# 8d. a REAL failure still alarms: armed and open, the disarm refused twice -> the error text, and the alarm
g, log = scripted([vw()], [(1, "boom")]); err = MG.disarm(7, g); assert err == "boom", err
raised.clear(); g, _ = scripted([vw()], [(1, "boom")]); R.gh = g; assert R.disable_auto(7) is False and raised == [("AUTO-MERGE-DISARM", "#7")], raised
# 8e. the status cannot be read either (gh fully down) -> retry once, then alarm (nothing proves it is off)
g, log = scripted([(1, "timeout")], [(1, "timeout")]); assert MG.disarm(7, g) == "timeout" and len([a for a in log if "--disable-auto" in a]) == 2
# 8f. end to end through merge.py: a refused armed PR that is MERGED by the time the disarm fails -> exit 1 (a refusal), not 3, and no alarm
FAIL[0] = True; alarms.clear(); PR.clear(); PR.update(pj(verdict=False)); calls.clear()
_g = fake_gh
def merged_gh(*a, **k):
    if a[:2] == ("pr", "view") and "state,autoMergeRequest" in a: return vw("MERGED", armed=False)
    return _g(*a, **k)
MG.merge_where = lambda: "actions"; R.gh = merged_gh; rc, text = out(["--pr", "7"]); FAIL[0] = False; R.gh = fake_gh
assert rc == 1 and not alarms, (rc, text, alarms)
print("OK test_disarm_stale #3806")

# 9. #5314 (canary #653, PR 5305): the sweep runs in GitHub Actions, where the runner's review log does not exist. "Not an Opus run" cannot be judged there:
#    it must not take off the auto-merge the runner armed (the merge then waits for the runner's own pass and misses the canary's 20 min).
import review_log
R.gh = fake_gh; R.REVIEW_OK = R._review_ok; MG.merge_where = lambda: "pc"; R.merge_rules_where_pc = lambda: True
log_file = _P(os.environ["RUNNER_RUNS"]) / "review_log.jsonl"
assert not log_file.exists()
PR.clear(); PR.update(pj()); calls.clear(); rc, text = out(["--sweep"]); assert rc == 0 and not disarms(), ("no review log here: the armed head stays armed", text)
# the other rules still hold there: no PASS for the head, a Tier R label, a closed owner gate
for p, gate in ((pj(head=H2, verdict=False), "none"), (pj(labels=("owner-merge",)), "none"), (pj(), "closed")):
    R.GATE = lambda n, g=gate: g
    PR.clear(); PR.update(p); calls.clear(); out(["--sweep"]); assert disarms(), (p["labels"], gate)
R.GATE = lambda n: "none"
# the next rule there: the owner gate cannot be read from Actions; that says nothing about a plain PR armed for this head, but a Tier R PR stays strict
R.GATE = lambda n: "error"
PR.clear(); PR.update(pj()); calls.clear(); rc, text = out(["--sweep"]); assert not disarms(), ("an unreadable gate is no refusal", text)
_mok, R.MERGE_OK = R.MERGE_OK, lambda *a: "error"
PR.clear(); PR.update(pj(labels=("owner-merge",))); calls.clear(); rc, text = out(["--sweep"]); assert disarms() and "cannot read the owner gate of PR" in text, text
R.MERGE_OK = _mok
# a gate that was read as closed is a refusal, also when a second read would fail (#5428 reads it again elsewhere)
import owner_q as _OQ
_again, _OQ.gate_no_owner_ok = _OQ.gate_no_owner_ok, lambda *a: "error"
R.GATE = lambda n: "closed"; PR.clear(); PR.update(pj()); calls.clear(); rc, text = out(["--sweep"]); assert disarms() and "CLOSED" in text, text
_OQ.gate_no_owner_ok = _again
# two issues, one gate unreadable and one closed: the closed one counts, in any order
for shut in (5, 6):
    R.GATE = lambda n, shut=shut: "closed" if n == shut else "error"
    PR.clear(); PR.update({**pj(), "body": "Fixes #5\nFixes #6"}); calls.clear(); rc, text = out(["--sweep"]); assert disarms() and "CLOSED" in text, (shut, text)
R.GATE = lambda n: "none"
# armed by hand (the owner login, nobody named): the runner's guard judged nothing, so the sweep stays strict; every spelling of the bot counts
for who, keep in (({"login": "igalgerman"}, False), ({"login": "app/other-bot"}, False), (None, False), ({"login": "oren-study-bot"}, True), ({"login": "oren-study-bot[bot]"}, True)):
    PR.clear(); PR.update({**pj(), "autoMergeRequest": {"enabledAt": iso(2), "enabledBy": who}}); calls.clear(); rc, text = out(["--sweep"]); assert bool(disarms()) != keep, (who, text)
# a commit newer than the arming (the head moved), even with a PASS: disarmed, for the Opus rule and for the gate; a commit list that may be cut too
for g, word in (("none", "Opus"), ("error", "Opus")):
    R.GATE = lambda n, g=g: g
    for commits in ([{"committedDate": iso(1)}, {"committedDate": iso(3)}], [{"committedDate": iso(1)}] * 100, []):
        PR.clear(); PR.update({**pj(), "commits": commits}); calls.clear(); rc, text = out(["--sweep"]); assert disarms(), (g, len(commits), text)
R.GATE = lambda n: "none"
# only the sweep is lenient: a merge (the guard itself, and merge.py <n>) still refuses a head with no logged Opus review
assert "Opus" in R.merge_block(7, sha=H)
PR.clear(); PR.update(pj()); calls.clear(); rc, text = out(["7"]); assert rc == 1 and "Opus" in text and not [a for a in calls if "--squash" in a], (text, calls)
# the log is looked for once, before the reads: a row written during the sweep does not make it strict half-way
def writing_gh(*a, **k):
    if a[:2] == ("pr", "view"): review_log.record(7, H, "claude-sonnet", "medium", "review", "pass")
    return fake_gh(*a, **k)
R.gh = writing_gh; PR.clear(); PR.update(pj()); calls.clear(); rc, text = out(["--sweep"]); R.gh = fake_gh; assert log_file.exists() and not disarms(), text
log_file.unlink()
# where the log exists (the PC), an unreadable gate disarms as before, also with an Opus PASS in the log
review_log.record(7, H, "claude-opus", "medium", "review", "pass"); assert R.REVIEW_OK(7, H); R.GATE = lambda n: "error"
PR.clear(); PR.update(pj()); calls.clear(); rc, text = out(["--sweep"]); assert disarms() and "cannot read the owner gate" in text, text
R.GATE = lambda n: "none"; log_file.unlink()
# where the log exists (the PC), a head without an Opus review is still disarmed
review_log.record(7, H, "claude-sonnet", "medium", "review", "pass")
PR.clear(); PR.update(pj()); calls.clear(); rc, text = out(["--sweep"]); assert disarms() and "Opus" in text, text
log_file.unlink()
print("OK test_disarm_stale #5314")
