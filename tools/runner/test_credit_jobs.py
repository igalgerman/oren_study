"""#1870 credit lane extra jobs: read-only Opus jobs when no review waits and the credit pace is behind. Run: python3 tools/runner/test_credit_jobs.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-cjobs-"); os.environ["OREN_TEST"] = "1"
import fakegh; fakegh.install()                       # #1161: never the real gh
import json, re, sys
from pathlib import Path
from types import SimpleNamespace as NS
try: import claude_agent_sdk                       # CI's tools job has no SDK: a stand-in with the same option names keeps the options test running
except ImportError:
    import types
    _m = types.ModuleType("claude_agent_sdk"); _m.ClaudeAgentOptions = lambda **kw: NS(**kw); sys.modules["claude_agent_sdk"] = _m
import credit_jobs as J, credit_review as A
import itertools; _pr = itertools.count(1000)
J.merged_prs = lambda *a, **k: [str(next(_pr)) for _ in range(3)]       # the real one asks GitHub; here every call has fresh merged PRs

KEY = "sk-ant-test-SECRET-123"
tmp = Path(tempfile.mkdtemp(prefix="cjobs-"))
kf = tmp / "anthropic_key"; kf.write_text(KEY + "\n", encoding="utf-8")
ENV = {"OREN_API_KEY_FILE": str(kf)}
CR = {"enabled": True, "autoreload_off_confirmed": True, "max_budget_usd": 2.5, "retry_minutes": 60}
CFG = {"credit_review": CR, "credit_jobs": {"enabled": True, "scheduled": True, "max_budget_usd": 1.75}}   # #2480: scheduled starts are opt-in; the tests of the tick switch them on
T0 = 1_800_000_000
def runs(): return Path(tempfile.mkdtemp(prefix="cj-runs-", dir=tmp))
def rows(r):
    p = Path(r) / "credit_review_ledger.jsonl"
    return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines()] if p.exists() else []

class AssistantMessage:
    def __init__(s, text="", error=None): s.content = [NS(text=text)] if text else []; s.error = error
class ResultMessage:
    def __init__(s, result="", is_error=False, cost=0.9, turns=5, errors=None): s.result, s.is_error, s.total_cost_usd, s.num_turns, s.errors = result, is_error, cost, turns, errors
def stream(text, cost=0.9, is_error=False):
    calls = []
    async def q(prompt, options):
        calls.append((prompt, options))
        yield AssistantMessage(text); yield ResultMessage(text, is_error=is_error, cost=cost)
    q.calls = calls
    return q
class Filed:
    """Stands in for tools/file.py: records what would be filed; a title seen before is a duplicate (file.py's own check)."""
    def __init__(s): s.issues, s.comments = [], []
    def issue(s, title, body, labels): s.issues.append((title, body, tuple(labels))); return len(s.issues) + 500
    def comment(s, n, body): s.comments.append((n, body)); return True

# 1. the queue (config list, priority order) and the five first jobs, each a small prompt file
assert J.settings(CFG)["queue"] == ["post_merge_audit", "kid_text", "test_gap", "docs_drift", "acceptance_drafts"], J.settings(CFG)["queue"]
for name in J.settings(CFG)["queue"]:
    p = J.HERE / "credit_jobs" / f"{name}.md"
    assert p.exists() and 0 < len(p.read_text(encoding="utf-8")) < 3000, f"{name}: one small prompt file"
assert J.JOBS["acceptance_drafts"]["mode"] == "comment" and all(J.JOBS[n]["mode"] == "issues" for n in J.JOBS if n != "acceptance_drafts")

# 2. tick: pace "behind" + no PR waits + lane idle -> the next job starts; "on pace" -> none; and every other blocker
def tick(r, status="behind", now=T0, prs_waiting=0, cfg=CFG, started=None, lane="idle", **kw):  # kw: lanes=
    started = [] if started is None else started
    got = J.tick(cfg, r, now, pace_status=status, prs_waiting=prs_waiting, lane_state=lane, env=ENV, start_fn=lambda job, target: started.append((job, target)) or True, **kw)
    return got, started
r = runs()
got, st = tick(r); assert got == "post_merge_audit" and [s[0] for s in st] == ["post_merge_audit"], (got, st)
for status in ("on pace", "ahead", "unknown", "expired"):
    got, st = tick(runs(), status=status); assert got is None and not st, status
got, st = tick(runs(), prs_waiting=2); assert got is None and not st, "a PR waits for review: the lane reviews, no job"
for lane in ("reviewing", "off", "used up", "key bad"):
    got, st = tick(runs(), lane=lane); assert got is None and not st, lane
got, st = tick(runs(), cfg={**CFG, "credit_jobs": {"enabled": False}}); assert got is None and not st, "switched off"
got, st = tick(runs(), cfg={"credit_review": {**CR, "autoreload_off_confirmed": False}}); assert got is None and not st, "same safety switches as #1460"

# 3. one job at a time: a live lock blocks the next start; a dead lock does not
r = runs(); lk = Path(r) / "credit-job.lock"; lk.write_text(f"{os.getpid()}\ncredit job x\n1", encoding="utf-8")
got, st = tick(r); assert got is None and not st, "a job runs now"
lk.write_text("999999999\nold\n1", encoding="utf-8")
got, st = tick(r); assert got == "post_merge_audit", "a dead pid is stale"

# 3b. #2006: Windows raises SystemError (not OSError) from os.kill(dead pid, 0): a stale lock is not live, is removed, and a job starts
_kill = os.kill
def _win_kill(pid, sig):
    if pid == 999999998: raise SystemError("<built-in function kill> returned a result with an exception set")
    return _kill(pid, sig)
os.kill = _win_kill
try:
    r = runs(); lk = Path(r) / "credit-job.lock"; lk.write_text("999999998\nstale\n1", encoding="utf-8")
    assert J._live(r) is False, "SystemError from os.kill = a dead pid"
    assert not lk.exists(), "the stale lock file is removed"
    lk.write_text("999999998\nstale\n1", encoding="utf-8")
    got, st = tick(r); assert got == "post_merge_audit" and st, "a job starts after a stale lock"
    lk.write_text(f"{os.getpid()}\nlive\n1", encoding="utf-8")
    assert J._live(r) is True and lk.exists(), "a live lock stays"
finally: os.kill = _kill

# 3b2. #2227: the Windows branch (tasklist) says live for a listed pid and dead for an unlisted one, never raises, never calls os.kill
import types
import procs as _R                                   # #4263, #5318: the one copy is procs.alive (runner.pid_alive asks it)
_jos, _jrun = _R.os, _R.subprocess.run
class _NoKill:
    name = "nt"
    def kill(self, *a): raise AssertionError("os.kill must not be used on Windows")
_R.os = _NoKill()
def _tasklist(cmd, **k):
    assert cmd[0] == "tasklist"
    pid = cmd[2].split()[-1]
    return types.SimpleNamespace(stdout=f"python.exe   {pid} Console 1 10 K\n" if pid == "4242" else "INFO: No tasks are running which match the specified criteria.\n")
_R.subprocess.run = _tasklist
try:
    assert J.pid_alive(4242) is True, "a listed pid is live on Windows"
    assert J.pid_alive(999999997) is False, "an unlisted pid is dead on Windows"
    assert J.pid_alive("junk") is False
    def _nobin(*a, **k): raise OSError("no tasklist")
    _R.subprocess.run = _nobin
    assert J.pid_alive(4242) is False, "tasklist missing = not live, no raise"
finally: _R.os, _R.subprocess.run = _jos, _jrun

# 3c. #2006: an exception in tick is logged once (not swallowed silently)
r = runs(); logged = []
_o, _ol = J._state, J._log
def _boom(*a, **k): raise RuntimeError("boom-2006")
J._state = _boom; J._log = lambda msg: logged.append(msg)
try:
    for _ in range(3): got = J.tick(CFG, r, T0, pace_status="behind", env=ENV, start_fn=lambda j, t: True)
finally: J._state, J._log = _o, _ol          # #4263: J._log is restored too
assert got is None and len(logged) == 1 and "boom-2006" in logged[0], logged

# 4. run_job: a complete run files its findings through the filing helper, once (dedupe), and writes one ledger row with the spend
OUT = ("Checked PR 11 and 12.\nFINDING: P1 | pack | Audit: x breaks y | PR 11 drops the guard in credit_review.py (line 3).\n"
       "FINDING: P3 | core | Audit: z typo | in talents.js.\nJOB-DONE")
r = runs(); f = Filed(); q = stream(OUT)
res = J.run_job("post_merge_audit", "11,12", CFG, runs=r, env=ENV, query_fn=q, file=f, now=T0)
assert res["status"] == "ok" and res["found"] == 2 and res["filed"] == 2, res
assert [i[0] for i in f.issues] == ["Audit: x breaks y", "Audit: z typo"] and "P1" in f.issues[0][2] and "pack" in f.issues[0][2], f.issues
assert "P1" in f.issues[0][1] or "P1" in f.issues[0][2]
rw = rows(r); assert len(rw) == 1 and rw[0]["job"] == "post_merge_audit" and rw[0]["cost_usd"] == 0.9 and rw[0]["status"] == "ok" and rw[0]["issue"] == 0, rw
assert KEY not in (Path(r) / "credit_review_ledger.jsonl").read_text(encoding="utf-8") and os.environ.get(A.KEY_ENV) is None
res = J.run_job("post_merge_audit", "13", CFG, runs=r, env=ENV, query_fn=stream(OUT), file=f, now=T0 + 10)
assert res["found"] == 2 and res["filed"] == 0 and len(f.issues) == 2, ("the same finding is filed once", res)

# 5. a comment-mode job (Acceptance drafts) posts ONE comment on a rolling issue, never several issues; a second run posts a second comment on the same issue
OUT5 = "Proposals:\n#7: - [ ] a\n#9: - [ ] b\nISSUES: 7, 9\nJOB-DONE"
r = runs(); f = Filed()
res = J.run_job("acceptance_drafts", "", CFG, runs=r, env=ENV, query_fn=stream(OUT5), file=f, now=T0)
assert len(f.issues) == 1 and "rolling" in f.issues[0][0].lower() and len(f.comments) == 1 and f.comments[0][0] == 501 and "#7" in f.comments[0][1], (f.issues, f.comments)
res = J.run_job("acceptance_drafts", "", CFG, runs=r, env=ENV, query_fn=stream("More.\n#11: - [ ] c\nISSUES: 11\nJOB-DONE"), file=f, now=T0 + 5)
assert len(f.issues) == 1 and len(f.comments) == 2 and f.comments[1][0] == 501, "the rolling issue is made once"
assert J._state(r)["proposed"] == [7, 9, 11], "memory: issues already proposed"

# 6. the budget cap: the SDK gets max_budget_usd of the job table (not the review one); a run cut off by it (no JOB-DONE) files nothing, is not 'ok'
q = stream("Partial text. FINDING: P1 | pack | half | body")
r = runs(); f = Filed(); res = J.run_job("test_gap", "talents.js", CFG, runs=r, env=ENV, query_fn=q, file=f, now=T0)
assert res["status"] == "incomplete" and not f.issues and rows(r)[0]["status"] == "incomplete", res
o = J._options(".", "opus", "high", KEY, J.settings(CFG), ENV)
assert o.cli_path == J.A.installed_cli()                          # #5109: the installed CLI, not the SDK bundled one (old models only)
assert o.max_budget_usd == 1.75 and o.model == "opus" and o.env == {A.KEY_ENV: KEY} and o.permission_mode == "dontAsk", o
assert J.settings({"credit_review": CR})["max_budget_usd"] <= 3.0, "a default cap exists"
res = J.run_job("test_gap", "x", CFG, runs=r, env=ENV, query_fn=stream("", is_error=True), file=f, now=T0)
assert res["status"] == "error" and not f.issues

# 7. safety: read-only tools, no write/merge/push tools, the key file and the private data folder are denied for Read/Grep/Glob, key only in the call's env
tools = " ".join(o.allowed_tools); deny = " ".join(o.disallowed_tools)
assert "Edit" not in o.allowed_tools and "Write" not in o.allowed_tools and "Edit" in o.disallowed_tools and "Write" in o.disallowed_tools
assert not re.search(r"git (push|commit|add|merge|checkout)|gh pr (merge|comment|review|create)|gh issue (comment|create|edit)|gh api", tools), tools
for forbidden in ("gh pr merge", "gh api", "Write", "Edit"): assert forbidden in deny, forbidden
assert A.read_deny(kf) in o.disallowed_tools, "no key in text"
import scrub, playlog
for home in (scrub.HOME, playlog.HOME):
    assert any(str(home).replace("\\", "/").lstrip("/") in d.replace("\\", "/") for d in o.disallowed_tools if d.startswith("Read(")), f"the private folder {home} is denied"

# 8. no play data / real kid name: no prompt (file or built) reads the private play folder; the built prompt names the dummy-name rule; output is scrubbed
FORBID = re.compile(r"playlog|\.oren\b|OREN_HOME|private_names|play[ _]?log|/api/log", re.I)
for name in J.JOBS:
    raw = (J.HERE / "credit_jobs" / f"{name}.md").read_text(encoding="utf-8")
    built = J.build_prompt(name, "TARGET", CFG)
    assert not FORBID.search(raw) and not FORBID.search(built), f"{name}: a prompt must never touch the private play folder"
    assert "TARGET" in built and "{target}" not in built and "dummy" in built.lower() and "FINDING:" in built and "JOB-DONE" in built, name
assert not FORBID.search(J.COMMON), "the common header has no private path"
os.environ["PRIVATE_NAMES"] = "Zedname"
r = runs(); f = Filed()
J.run_job("docs_drift", "FLOW.md", CFG, runs=r, env=ENV, query_fn=stream("FINDING: P2 | infra | Zedname doc | text about Zedname\nJOB-DONE"), file=f, now=T0)
assert f.issues and "Zedname" not in json.dumps(f.issues), f.issues
os.environ.pop("PRIVATE_NAMES")

# 9. rotation + memory: a target is not repeated until the whole area is covered; state holds names and counts only
r = runs(); f = Filed(); seen = []
areas = ["a.js", "b.js", "c.js"]
for i in range(7):
    t = J.next_target("test_gap", r, targets=areas); seen.append(t)
    J.run_job("test_gap", t, CFG, runs=r, env=ENV, query_fn=stream(f"FINDING: P3 | pack | gap {i} | b\nJOB-DONE"), file=f, now=T0 + i)
assert seen == ["a.js", "b.js", "c.js", "a.js", "b.js", "c.js", "a.js"], seen
stj = json.dumps(J._state(r)); assert "FINDING" not in stj and "gap 0" not in stj
# every game file is an area for the real target list; the post-merge audit never repeats a PR
fx = tmp / "tree"; (fx / "oren2").mkdir(parents=True); [(fx / "oren2" / n).write_text("x", encoding="utf-8") for n in ("talents.js", "arcade.js", "index.html", "core.html")]      # a fixture tree: CI runs this test again with the game tree deleted
real = J.targets("kid_text", fx, runs=r)
assert real and all(t.endswith((".js", ".html")) and "/" not in t for t in real) and "index.html" not in real and "talents.js" in real, real[:5]
r = runs(); f = Filed()
assert J.next_target("post_merge_audit", r, targets=["9", "8", "7", "6", "5", "4"]) == "9,8,7,6,5"
J.run_job("post_merge_audit", "9,8,7,6,5", CFG, runs=r, env=ENV, query_fn=stream("FINDINGS: none\nJOB-DONE"), file=f, now=T0)
assert J.next_target("post_merge_audit", r, targets=["9", "8", "7", "6", "5", "4"]) == "4", "audited PRs are not audited again"
assert J.next_target("post_merge_audit", runs(), targets=["9", "8", "7", "6", "5"], cfg={"credit_jobs": {"audit_batch": 2}}) == "9,8", "audit_batch from config"
assert J.next_target("post_merge_audit", r, targets=["9", "8", "7", "6", "5"]) is None, "nothing new: no run"

# 10. a job that finds nothing twice in a row drops to the end of the queue; a finding resets the count; the round goes through every job once
r = runs(); f = Filed(); NONE = "FINDINGS: none\nJOB-DONE"
J.run_job("post_merge_audit", "1", CFG, runs=r, env=ENV, query_fn=stream(NONE), file=f, now=T0)
assert J.queue(CFG, r)[0] == "post_merge_audit", "once is not twice"
J.run_job("post_merge_audit", "2", CFG, runs=r, env=ENV, query_fn=stream(NONE), file=f, now=T0 + 1)
assert J.queue(CFG, r) == ["kid_text", "test_gap", "docs_drift", "acceptance_drafts", "post_merge_audit"], J.queue(CFG, r)
r = runs(); order = []
for i in range(6):
    got, _ = tick(r, now=T0 + i * 100); order.append(got)
    if got: J.run_job(got, J.next_target(got, r) or "x", CFG, runs=r, env=ENV, query_fn=stream("FINDING: P3 | infra | t%d | b\nJOB-DONE" % i), file=f, now=T0 + i * 100)
assert order[:5] == ["post_merge_audit", "kid_text", "test_gap", "docs_drift", "acceptance_drafts"] and order[5] == "post_merge_audit", order

# 11. the daily report line: which jobs ran in the last 24 h and their spend; a job whose run was in a real stream shows its cost
r = runs(); f = Filed()
assert "no credit jobs" in J.night_line(CFG, r, T0).lower()
J.run_job("kid_text", "talents.js", CFG, runs=r, env=ENV, query_fn=stream(NONE, cost=1.25), file=f, now=T0 - 60)
J.run_job("kid_text", "arcade.js", CFG, runs=r, env=ENV, query_fn=stream(NONE, cost=0.75), file=f, now=T0 - 30)
J.run_job("docs_drift", "FLOW.md", CFG, runs=r, env=ENV, query_fn=stream(NONE, cost=0.5), file=f, now=T0 - 20)
J.run_job("docs_drift", "CLAUDE.md", CFG, runs=r, env=ENV, query_fn=stream(NONE, cost=0.5), file=f, now=T0 - 10 - 86400 * 2)    # older than 24 h: not counted
nl = J.night_line(CFG, r, T0); assert "kid_text x2" in nl and "docs_drift x1" in nl and "2.50 USD" in nl, nl

# 12. the job spend counts for the pace (same ledger file, no new cost source): behind goes away once the jobs spend enough
import credit_pace as CP
r = runs(); cfg = {"credit_review": {**CR, "credit_day": 29, "credit_monthly_usd": 200}}
import datetime
today = datetime.date(2026, 12, 3); now = datetime.datetime.combine(today, datetime.time(12)).timestamp()
assert CP.compute(cfg, r, now, today)["status"] == "behind"
with open(Path(r) / "credit_review_ledger.jsonl", "w", encoding="utf-8") as lf: lf.write(json.dumps({"ts": int(now) - 60, "job": "kid_text", "issue": 0, "status": "ok", "cost_usd": 8.0}) + "\n")
assert CP.compute(cfg, r, now, today)["status"] == "on pace", CP.compute(cfg, r, now, today)["line"]

# 13. the spawner: a started job runs as its own process (the runner pass never waits for it); the CLI refuses unknown jobs
cmd = J.spawn_cmd("kid_text", "talents.js")
assert cmd[1:3] == [str(Path(J.__file__)), "run"] and cmd[3:] == ["kid_text", "talents.js"], cmd
assert J.main(["run", "nope", "x"], cfg=CFG, runs=runs()) == 2 and J.main(["bogus"], cfg=CFG, runs=runs()) == 2

# #1952 a failed job run keeps the error text in its ledger row and in the credit error log (key masked)
r = runs()
async def boom(prompt, options):
    raise RuntimeError("Command failed with exit code 1 " + KEY)
    yield
res = J.run_job("test_gap", "x", CFG, runs=r, env=ENV, query_fn=boom, file=Filed(), now=T0)
assert res["status"] == "error" and "exit code 1" in res["note"] and KEY not in res["note"], res
assert rows(r)[-1]["job"] == "test_gap" and "exit code 1" in rows(r)[-1]["note"] and KEY not in json.dumps(rows(r)), rows(r)
assert "test_gap" in (Path(r) / "credit_errors.log").read_text(encoding="utf-8")
# #1988 a result line with a warning sign does not raise under a cp1255 stdout (the Windows console), and the job's own output is utf-8
import io, contextlib
async def warn(prompt, options):
    raise RuntimeError("\u26a0 stderr: cut off")
    yield
class Cp1255(io.TextIOWrapper): pass
raw = io.BytesIO(); old_out = sys.stdout; sys.stdout = Cp1255(raw, encoding="cp1255", errors="strict")
try:
    r = runs(); orig = J.run_job
    J.run_job = lambda *a, **k: {"status": "error", "found": 0, "filed": 0, "cost": None, "note": "\u26a0 stderr: cut off"}
    assert J.main(["run", "kid_text", "x"], cfg=CFG, runs=r) == 0
    sys.stdout.flush(); assert b"credit job kid_text: error" in raw.getvalue(), raw.getvalue()
finally: J.run_job = orig; sys.stdout = old_out
assert J.spawn_env()["PYTHONIOENCODING"].startswith("utf-8")

# #1988 a crashed / cut-off run (the SDK gives no cost) adds a row with an ESTIMATED cost = the run's budget cap (est=true); the pace balance drops by it
r = runs(); res = J.run_job("test_gap", "x", CFG, runs=r, env=ENV, query_fn=warn, file=Filed(), now=T0)
row = rows(r)[-1]; assert row["status"] == "error" and row["cost_usd"] == 1.75 and row["est"] is True, row
r2 = runs(); J.run_job("test_gap", "x", CFG, runs=r2, env=ENV, query_fn=stream(NONE, cost=0.4), file=Filed(), now=T0)
assert "est" not in rows(r2)[-1] and rows(r2)[-1]["cost_usd"] == 0.4, rows(r2)[-1]       # a real cost is never replaced
r3 = runs(); J.run_job("test_gap", "x", CFG, runs=r3, env=ENV, query_fn=stream(NONE, cost=None), file=Filed(), now=T0)
assert rows(r3)[-1]["cost_usd"] == 1.75 and rows(r3)[-1]["est"] is True, rows(r3)[-1]      # an ok-looking run with no cost from the SDK is estimated too
today = datetime.date(2026, 12, 3); now = datetime.datetime.combine(today, datetime.time(12)).timestamp()
cfg = {"credit_review": {**CR, "credit_day": 29, "credit_monthly_usd": 200}}
empty = CP.compute(cfg, runs(), now, today)["balance"]
rr = runs(); (Path(rr) / "credit_review_ledger.jsonl").write_text(json.dumps({**row, "ts": int(now) - 60}) + "\n", encoding="utf-8")
assert abs(empty - CP.compute(cfg, rr, now, today)["balance"] - 1.75) < 1e-9, "the pace balance drops by the estimate"
# #2053 (1) the job log line never shows cost None: a run with no SDK cost reports the estimate (the same number as the ledger row)
r = runs(); res = J.run_job("test_gap", "x", CFG, runs=r, env=ENV, query_fn=stream(NONE, cost=None), file=Filed(), now=T0)
assert res["cost"] == 1.75 == rows(r)[-1]["cost_usd"], res
r = runs(); res = J.run_job("test_gap", "x", CFG, runs=r, env=ENV, query_fn=warn, file=Filed(), now=T0)
assert res["cost"] == 1.75, res
r = runs(); res = J.run_job("test_gap", "x", CFG, runs=r, env=ENV, query_fn=stream(NONE, cost=0.4), file=Filed(), now=T0); assert res["cost"] == 0.4
buf = io.StringIO(); old_out = sys.stdout; sys.stdout = buf
try: J.run_job = lambda *a, **k: {"status": "ok", "found": 0, "filed": 0, "cost": 1.75}; J.main(["run", "kid_text", "x"], cfg=CFG, runs=runs())
finally: J.run_job = orig; sys.stdout = old_out
assert "cost None" not in buf.getvalue(), buf.getvalue()

# #2053 (2) parallel job slots: with `lanes` = 2 (the pace is behind) a second job starts while the first runs, a different job; never more than `lanes`; lanes 1 = as before
r = runs(); lk = Path(r) / "credit-job.lock"; lk.write_text(f"{os.getpid()}\ncredit job post_merge_audit\n1", encoding="utf-8")
got, st = tick(r, lanes=1); assert got is None and not st, "one lane: the running job blocks"
got, st = tick(r, lanes=2); assert got == "kid_text" and [s[0] for s in st] == ["kid_text"], ("a second job beside the first, not the same job", got, st)
(Path(r) / "credit-job-2.lock").write_text(f"{os.getpid()}\ncredit job kid_text\n1", encoding="utf-8")
got, st = tick(r, lanes=2, now=T0 + 500); assert got is None and not st, "both slots busy"
got, st = tick(r, lanes=3, now=T0 + 1000); assert got == "test_gap", "a third slot"
# run_job takes the first free slot lock and says busy only when every slot is taken
r = runs(); (Path(r) / "credit-job.lock").write_text(f"{os.getpid()}\ncredit job a\n1", encoding="utf-8")
cfg2 = {**CFG, "credit_review": {**CR, "credit_lanes_max": 2}}
res = J.run_job("test_gap", "x", cfg2, runs=r, env=ENV, query_fn=stream(NONE), file=Filed(), now=T0); assert res["status"] == "ok", "slot 2 was free"
(Path(r) / "credit-job-2.lock").write_text(f"{os.getpid()}\ncredit job b\n1", encoding="utf-8")
res = J.run_job("test_gap", "x", cfg2, runs=r, env=ENV, query_fn=stream(NONE), file=Filed(), now=T0); assert res["status"] == "busy", res

# #2053 (3) stall alarm: spend under 70 percent of the pace for a day -> ONE alarm per day to the orchestrator; 70 percent or more -> none
import credit_pace as CP2, datetime as _dt
today = _dt.date(2026, 12, 5); now = _dt.datetime.combine(today, _dt.time(12)).timestamp()
cfg3 = {"credit_review": {**CR, "credit_day": 29, "credit_monthly_usd": 200}}
sent = []; rr = runs()
CP2.tick(cfg3, rr, now, today, send=sent.append); assert any("stall" in m.lower() and "70" in m for m in sent), sent
n = len(sent); CP2.tick(cfg3, rr, now + 60, today, send=sent.append); assert len([m for m in sent if "stall" in m.lower()]) == 1, "once a day"
need = CP2.compute(cfg3, rr, now, today)["need_per_day"]
rr2 = runs(); (Path(rr2) / "credit_review_ledger.jsonl").write_text(json.dumps({"ts": int(now) - 60, "cost_usd": need * 0.8}) + "\n", encoding="utf-8")
sent2 = []; CP2.tick(cfg3, rr2, now, today, send=sent2.append); assert not [m for m in sent2 if "stall" in m.lower()], sent2

# #2053 the slot cap comes from credit_pace.settings (default 3), not from a credit_jobs default of 1
r = runs(); (Path(r) / "credit-job.lock").write_text(f"{os.getpid()}\ncredit job a\n1", encoding="utf-8"); (Path(r) / "credit-job-2.lock").write_text(f"{os.getpid()}\ncredit job b\n1", encoding="utf-8")
res = J.run_job("test_gap", "x", CFG, runs=r, env=ENV, query_fn=stream(NONE), file=Filed(), now=T0); assert res["status"] == "ok", ("no credit_lanes_max in config: pace default 3", res)

# #1983: a job that fails on the usage limit pauses the lane until the date; no job starts before it; the alarm text is not repeated
import credit_review as _A
_LIM = "You have reached your specified API usage limits. You will regain access on 2027-02-01 at 00:00 UTC."
_N = 1801440000 - 5 * 86400
_al = []; r = runs(); _orig = _A.note_limit
_A.note_limit = lambda text, now=None, runs=None, alert=None, log=lambda m: None: _orig(text, now, runs, alert=_al.append, log=log)
res = J.run_job("test_gap", "talents.js", CFG, runs=r, env=ENV, query_fn=stream(_LIM, is_error=True), file=Filed(), now=_N)
_A.note_limit = _orig
assert res["status"] == "limit" and _A.limit_active(CFG, _N + 60, r) and len(_al) == 1, (res, _al)
got, st = tick(r, now=_N + 4000); assert got is None and not st, "paused: no job starts before the date"
got, st = tick(r, now=1801440000 + 4000); assert got is not None and st, "after the date a job starts again"
print("ok #1983 jobs pause on the usage limit")
# 2480: no scheduled run by default: tick starts nothing unless [credit_jobs] scheduled = true; a run by name (main run <job> <target>) is untouched
_nosched = {**CFG, "credit_jobs": {"enabled": True, "max_budget_usd": 1.75}}
got, st = tick(runs(), cfg=_nosched); assert got is None and not st, "#2480 default: no scheduled job"
got, st = tick(runs(), cfg={**CFG, "credit_jobs": {**CFG["credit_jobs"], "scheduled": False}}); assert got is None and not st, "#2480 scheduled=false"
assert J.settings(_nosched)["scheduled"] is False, "#2480 default is off"
print("ok #2480 credit jobs only on request")
print("ok #1870 credit lane extra jobs")
