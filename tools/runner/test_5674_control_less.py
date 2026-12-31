"""#5674 control sessions use less: one command per alarm (alarm_do.py), short outputs, a restart close to the hard size, and the measuring tool (control_usage.py).
Run: python3 tools/runner/test_5674_control_less.py"""
import os, tempfile; RUNS = tempfile.mkdtemp(prefix="runs-test-"); os.environ["RUNNER_RUNS"] = RUNS; os.environ["OREN_TEST"] = "1"
import fakegh; fakegh.install()
import json, re, sys, time; sys.argv.append("--dry-run")
from pathlib import Path
HERE = Path(__file__).resolve().parent; ROOT = HERE.parent.parent
T = 1_800_000_000

# ---- 1. one command per alarm type: it reads the state and does the standard action
import alarm_do as D
class IO:
    """The factory as alarm_do sees it: every action is recorded, nothing is real."""
    def __init__(s, prs=None, runner=None, lanes=None, tab=("idle", "tests are green"), started=(True, "runner pass started"), refused=None):
        s.prs, s.runner_out, s.l, s.t, s.st = prs or {}, runner or {}, lanes or {}, tab, started; s.held = refused or {}; s.did = []
    def pr(s, n): return s.prs[n]
    def merge(s, n): s.did.append(("merge", n)); return s.runner_out.get("merge", (True, "PR merged"))
    def review(s, issue, n): s.did.append(("review", issue, n)); return s.runner_out.get("review", (True, "started review"))
    def fix(s, issue, n): s.did.append(("fix", issue, n)); return s.runner_out.get("fix", (True, "started fix"))
    def lanes(s): return s.l
    def refused(s): return s.held
    def start_pass(s): s.did.append(("pass",)); return s.st
    def tab(s, name): return s.t
    def send(s, name, text): s.did.append(("send", name, text)); return True
def pr(**k): return {"state": "open", "draft": False, "red": [], "pending": 0, "verdict": "none", "issue": 50, "conflict": False, **k}
def did(rule, subject, **k): io = IO(**k); out, acted = D.do(rule, subject, io); assert acted == bool(io.did), (out, acted, io.did); return io.did, out

got, out = did("WAITING-REVIEW", "prs-7-8-9-10-11", prs={7: pr(verdict="pass"), 8: pr(), 9: pr(pending=2), 10: pr(state="closed"), 11: pr(red=["tools"])})
assert got == [("merge", 7), ("review", 50, 8)], got                      # CI running, closed and red PRs: no review is started
assert len(out) == 5 and all(l.startswith("PR #") and len(l) <= D.WIDTH for l in out), out      # one short line per item
got, _ = did("WAITING-FIX", "prs-7", prs={7: pr(verdict="fix")}); assert got == [("fix", 50, 7)], got
assert did("WAITING-REVIEW", "prs-7", prs={7: pr(verdict="notes")})[0] == [("merge", 7)], "PASS-NOTES merges like PASS"
assert did("WAITING-REVIEW", "prs-7", prs={7: pr(verdict="purple")})[0] == [], "a PURPLE head was reviewed: no second review"
# a refused start is shown and is NOT an action (exit 1, the alarm is not marked as acted); one started item among refused ones is an action
for kind, verdict in (("merge", "pass"), ("fix", "fix"), ("review", "none")):
    io = IO(prs={7: pr(verdict=verdict)}, runner={kind: (False, "REFUSED: some reason")}); out, acted = D.do("WAITING-REVIEW", "prs-7", io)
    assert len(io.did) == 1 and not acted and "some reason" in out[0], (kind, out, acted)
io = IO(prs={7: pr(verdict="pass"), 8: pr()}, runner={"merge": (False, "REFUSED: x")}); assert D.do("WAITING-REVIEW", "prs-7-8", io)[1] is True
for odd in ("approver-7-a12b34c", "", "prs-7-x"): out, acted = D.do("WAITING-REVIEW", odd, IO()); assert not acted and "no PR number" in out[0], (odd, out)      # digits inside other words are no PR numbers
assert did("WAITING-REVIEW", "prs-7", prs={7: pr(draft=True)})[0] == [] and did("WAITING-REVIEW", "prs-7", prs={7: pr(conflict=True)})[0] == [] and did("WAITING-REVIEW", "prs-7", prs={7: pr(issue=None)})[0] == []

free = {"working": 1, "allowed": 3, "ready": [50, 51], "why": "NO-START: x", "frozen": False}
for rule in ("STARVE", "IDLE-FREE", "ZERO-LANES", "LANES-COUNT", "P0-NO-WORKER", "ALL-PICKS-REFUSED"):      # ALL-PICKS-REFUSED: no pick is refused any more
    assert did(rule, "lanes", lanes=free)[0] == [("pass",)], rule
for hold in ({"working": 3}, {"allowed": 0}, {"ready": []}, {"frozen": True}, {"working": None}):      # full, brake, nothing startable, frozen, count unknown: only the reason
    got, out = did("STARVE", "lanes", lanes={**free, **hold}); assert got == [] and out, (hold, got, out)
io = IO(lanes=free, started=(False, "a pass is already running")); out, acted = D.do("STARVE", "lanes", io); assert not acted and "already running" in out[-1], out

got, out = did("ALL-PICKS-REFUSED", "runner", lanes=free, refused={"51": "start check (pr-wait)", "50": "lock (another run holds the issue)"})
assert got == [] and out[:2] == ["#50: lock (another run holds the issue)", "#51: start check (pr-wait)"] and "clear" in out[2], (got, out)      # the picks and their rules, no second pass that is refused again

got, out = did("STUCK", "issue-50", tab=("idle", "a\nb\nlast line")); assert got[0][:2] == ("send", "issue-50") and "RESULT:" in got[0][2] and "last line" in "\n".join(out), (got, out)
assert "VERDICT:" in did("STUCK", "review-50")[0][0][2]
assert did("STUCK", "issue-50", tab=("blocked", "Allow this command?"))[0] == [], "an open permission dialog is never typed into"
assert did("STUCK", "issue-50", tab=("working", "x"))[0] == [] and did("STUCK", "run-50", tab=("idle", "x"))[0] == [], "a busy window and a runner window are only shown"
out, acted = D.do("CANARY", "", IO()); assert not acted and "no standard action" in out[0], out
class Broken(IO):
    def pr(s, n): raise OSError("GitHub read refused")
out, acted = D.do("WAITING-REVIEW", "prs-7-8", Broken()); assert not acted and len(out) == 2 and "refused" in out[0], out      # said plainly, never "done"

# the real state reader on the shape GitHub returns, and the real commands of each action (faked at the gh / process seam)
real = D.Factory(); seen = []
def api(path):
    if path.endswith("/pulls/7"): return {"state": "open", "draft": False, "mergeable": False, "body": "x", "head": {"sha": "abc", "ref": "lane/50"}}
    if path.endswith("/commits/abc/check-runs?per_page=100"): return {"check_runs": [{"status": "completed", "conclusion": "failure", "name": "tools"}, {"status": "queued", "conclusion": None, "name": "x"}]}
    raise AssertionError(path)
import lookup; lookup.gh_api, keep_api = api, lookup.gh_api
def view(*comments, rc=0):
    """`gh pr view --json` of PR 7, whose head was committed at 12:00."""
    d = {"number": 7, "mergeable": "MERGEABLE", "headRefOid": "abc", "commits": [{"committedDate": "2026-12-24T12:00:00Z"}], "comments": [{"author": {"login": u}, "createdAt": f"2026-12-24T{t}:00Z", "body": b} for u, t, b in comments]}
    def gh(*a, **k):
        assert a[:3] == ("pr", "view", "7") and set(a[4].split(",")) >= {"headRefOid", "commits", "comments"}, a
        return rc, json.dumps(d)
    return gh
keep_gh = real.R.gh; ME = "igalgerman"; V7 = lambda *c, **k: (setattr(real.R, "gh", view(*c, **k)), real.pr(7))[1]
assert V7((ME, "13:00", "ok\nVERDICT: PASS"), ("evil", "14:00", "VERDICT: FIX 1. x")) == {"state": "open", "draft": False, "red": ["tools"], "pending": 1, "conflict": True, "verdict": "pass", "issue": 50}, V7()
# a verdict counts only for the current head, decided by the head and not by the words of a refusal; a FIX with no points starts no round
assert V7((ME, "11:00", "VERDICT: FIX 1. x"))["verdict"] == "none" and V7((ME, "13:00", "VERDICT: FIX"))["verdict"] == "none"
assert V7((ME, "13:00", "1. the lock is never freed in runner.py:10\nVERDICT: FIX 1. free the lock"))["verdict"] == "fix"
try: V7(rc=1); raise SystemExit("an unreadable PR must not count as 'no verdict'")
except OSError: pass
real.R.gh = keep_gh; lookup.gh_api = keep_api
# the real commands: merge.py says it by its exit code, the runner by its `started` line (cloud_job itself, so a reworded line fails here)
keep_run = real.R.run; reply = [0, "log\nPR #7: merged\n"]; real.R.run = lambda cmd, **k: seen.append(cmd[1:]) or tuple(reply)
assert real.merge(7) == (True, "PR #7: merged"); reply[:] = [1, "REFUSED: PR #7: PR is a draft\n"]; assert real.merge(7) == (False, "REFUSED: PR #7: PR is a draft")
own = {"headRefName": "lane/50", "body": "", "headRefOid": "", "labels": []}
job = lambda kind, ok, **k: real.R.cloud_job(50, kind, "1. a real point: fix the lock", pr=7, pr_view=lambda n: own if real.R.cur_repo() == real.R.REPO else None,start=lambda *a, **q: {"ok": ok, "url": "u", "error": "limit"}, **k)
for kind, call in (("review", real.review), ("fix", real.fix)):
    reply[:] = [0, job(kind, True)]; assert call(50, 7)[0] is True, reply
    reply[:] = [0, job(kind, False)]; assert call(50, 7)[0] is False, reply
reply[:] = [0, job("fix", True, fix_cap=lambda n: (False, "the lane cap is full"))]; assert real.fix(50, 7) == (False, "refused: the lane cap is full"), reply
real.R.run = keep_run
cmds = [[Path(c[0]).name, *c[1:]] for c in seen if str(c[0]).endswith(".py")]
assert cmds == [["merge.py", "7"]] * 2 + [["runner.py", "50", "--cloud-review", "--pr=7"]] * 2 + [["runner.py", "50", "--cloud-fix=", "--pr=7"]] * 3, cmds
(Path(RUNS) / "pass.json").write_text(json.dumps({"at": time.time(), "refused_at": time.time(), "refused": {"50": "lock"}}), encoding="utf-8"); assert real.refused() == {"50": "lock"}
(Path(RUNS) / "pass.json").write_text(json.dumps({"at": 1, "refused_at": 1, "refused": {"50": "lock"}}), encoding="utf-8"); assert real.refused() == {}, "an old pass says nothing about now"
(Path(RUNS) / "governor.json").write_text(json.dumps({"lanes": 3}), encoding="utf-8"); import lane_count; lane_count.write_working(RUNS, time.time(), [9], ready=[50])
l = real.lanes(); assert (l["working"], l["allowed"], l["ready"], l["frozen"]) == (1, 3, [50], False), l
for row, want in (({"status": "idle"}, "idle"), ({"terminal": {"status": "done"}}, "done"), ({"status": "blocked"}, "blocked"), ({}, "")):
    real.R.hc_json = lambda *a, **k: row
    real.R.hc = lambda *a, **k: (0, "all done\n")
    assert real.tab("issue-50")[0] == want, (row, real.tab("issue-50"))
# the alarm itself names the command (the real path: watchdog._alarm_send); a rule with no standard action gets none, a strange subject never reaches a shell line
import alerts as A, watchdog as W
sent = []; W._send_orch = lambda t: sent.append(t) or 0; W.log = lambda *a, **k: None
A.state_of = lambda n: "live"; W.R.CFG["alarm_digest_h"] = 0
W._alarm_send("WAITING-REVIEW", "prs-7", "PRs wait: #7", False, None)
assert len(sent) == 1 and sent[0].splitlines()[-1] == "Do: python3 tools/runner/alarm_do.py WAITING-REVIEW prs-7", sent
W._alarm_send("CANARY", "", "canary red", False, None); assert "alarm_do" not in sent[-1], sent
assert D.hint("STUCK", "issue-1; rm x") == D.hint("STUCK", "run-1") == "" and D.hint("STUCK", "issue-1") and D.hint("STARVE", "") == "\nDo: python3 tools/runner/alarm_do.py STARVE"
assert "MERGE-GAP" not in D.RULES, "it reaches no session through the watchdog (#5068), so it has no Do: line"
# an alarm that waits for the 3 h digest keeps its command there (WAITING-FIX is one); a lane line that only says the state moved gets none
W.R.CFG["alarm_digest_h"] = 3; n0 = len(sent)
W._alarm_send("WAITING-FIX", "prs-8", "WATCHDOG (#225): a fix waits: #8", False, None); W._alarm_send("LANES-COUNT", "lanes", "lanes CLEARED", False, None); assert len(sent) == n0, sent
assert A.flush_digest(lambda t: sent.append(t) or 0, now=time.time() + 4 * 3600, digest_h=3) == 2
assert "Do: python3 tools/runner/alarm_do.py WAITING-FIX prs-8" in sent[-1].splitlines() and sent[-1].count("Do:") == 1, sent[-1]
# acted is written on the alarm the watchdog stored, also when its subject is '#50' (a shell reads '#50' as a comment, so the command has 50)
A.raise_alarm("P0-NO-WORKER", "#50", "P0 #50 has no worker", tell=lambda t: 0, orch_state="live", health={})
assert D.hint("P0-NO-WORKER", "#50").endswith("P0-NO-WORKER 50")
class Main(IO):
    def __init__(s): super().__init__(lanes=free)
keep_f, D.Factory = D.Factory, Main; assert D.main(["P0-NO-WORKER", "50"]) == 0; D.Factory = keep_f
assert A.load()["items"]["P0-NO-WORKER|#50"].get("acted_at"), A.load()["items"]
for rule in D.RULES: assert re.search(r'"%s"' % rule, "".join(p.read_text(encoding="utf-8") for p in HERE.glob("*.py") if p.name not in ("alarm_do.py", "alarm_names.py") and not p.name.startswith("test_"))), f"{rule} is raised by no code"

# ---- 2. the look-up commands print short output, the whole text on request
import lookup as V, journal_events as E, notes as N
d = {"number": 5, "title": "T", "state": "open", "is_pr": False, "labels": ["core"], "acceptance": ["- [ ] " + "long point " * 30, "- [x] done"], "comments": [{"user": "u", "first": f"c{i} " + "x" * 300} for i in range(4)],
     "hidden_comments": 0, "events": [], "pr": None}
short, full = V.render(d), V.render(d, full=True)
assert "Acceptance: 2 points, 1 open (--full)" in short and "long point" not in short and "c3" in short and "c2" not in short, short
assert all(len(l) <= 200 for l in short.splitlines()) and len(short.splitlines()) <= 8, short
assert full.count("long point") == 30 and "c0" in full, full
for i in range(20): E.on_stat(RUNS, 9001, "pack", "waiting", {"why": f"limit {i}"}, now=T - 500 + i)
s = E.short_task(E.task_lines(RUNS, 9001, T)); assert len(s) == 10 and "earlier lines" in s[0] and s[-1].startswith("last hold reason: limit 19"), s
assert E.short_task(["a", "b"]) == ["a", "b"]
q = Path(RUNS) / "q"; q.mkdir(); (q / "b.txt").write_text("- short\n", encoding="utf-8"); (q / "n.json").write_text(json.dumps({"items": ["y" * 500]}), encoding="utf-8")
look = lambda *a: N.delta_lines(N.delta(T, q / "b.txt", q / "n.json", q / "f.json"), *a)
assert look()[1] == "y" * (N.BOARD_MAX_CHARS - 1) + "…" and look(True)[0] == "y" * 500      # a queued note is whole with --full
assert N.short_items(["one\ntwo", "x" * 500]) == ["one two", "x" * (N.BOARD_MAX_CHARS - 1) + "…"]

# ---- 3. over the hard size a control session is restarted close to it, with the values of config.toml
import tomllib, handoff as H
cfg = tomllib.loads((HERE / "config.toml").read_text(encoding="utf-8"))
gap_h = cfg["handoff_hard_min_gap_min"] / 60
def due(age_min, tokens): return H.refresh_due(tokens, 90000, "done", 60000, 20, 60, None, 20, last_refresh_age_h=age_min / 60, every_h=1.5, hard=tokens >= cfg["handoff_hard_tokens"], hard_gap_h=gap_h)
assert due(12, 135000) == "", "12 min after the last restart and over the hard size: restarted now (was held to 20 min)"
assert due(5, 135000) == "refreshed lately", "still no restart loop"
assert due(12, 120000) == "refreshed lately", "under the hard size the role's own gap holds, as before"

# ---- 4. measured use of the four control sessions, from the transcripts
import control_usage as C
def iso(t): return time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(t))
def user(t, text): return {"type": "user", "timestamp": iso(t), "message": {"content": text}}
def step(t, i, ctx, cmd=None):
    c = [{"type": "tool_use", "id": f"u{i}", "name": "Bash", "input": {"command": cmd}}] if cmd else [{"type": "text", "text": "ok"}]
    return {"type": "assistant", "timestamp": iso(t), "message": {"id": f"m{i}", "model": "claude-opus", "content": c, "usage": {"input_tokens": 0, "cache_read_input_tokens": ctx, "output_tokens": 0}}}
def result(t, i, text): return {"type": "user", "timestamp": iso(t), "message": {"content": [{"type": "tool_result", "tool_use_id": f"u{i}", "content": text}]}}
W1 = "<hc from=watchdog> 2027-01-15 08:00 IL WATCHDOG (#225): you are idle while PRs wait\nDo: python3 tools/runner/alarm_do.py WAITING-REVIEW prs-7"
objs = [user(T - 90000, W1), step(T - 89999, 0, 50000),                                    # before the window: not counted
        user(T - 5000, W1), step(T - 4999, 1, 60000, "cd /x && python3 tools/runner/lookup.py 7"), result(T - 4998, 1, "x" * 400), step(T - 4997, 2, 80000),
        step(T - 4997, 2, 80000),                                                              # the same message written twice: one step
        user(T - 3000, "<hc from=run-9> [runner>orchestrator RESULT m1] done"), step(T - 2999, 3, 100000, "git status"), result(T - 2998, 3, "y")]
m = C.measure([objs], T - 86400, T)
assert (m["steps"], m["wakes"], m["avg_ctx"], m["restarts"]) == (3, 2, 80000, 0), m
assert m["steps_per_wake"] == 1.5 and m["sources"] == {"WAITING-REVIEW": {"n": 1, "steps": 2}, "RESULT": {"n": 1, "steps": 1}}, m
assert m["commands"]["lookup.py"] == {"n": 1, "chars": 400} and m["commands"]["git status"]["n"] == 1, m
second = [user(T - 1000, "start"), step(T - 999, 4, 40000)]
assert C.measure([objs, second], T - 86400, T)["restarts"] == 1, "a session whose first step falls in the window is a start"
assert C.measure([], T - 86400, T)["steps"] == 0 and C.measure([], T - 86400, T)["steps_per_wake"] is None
rows = [{"entity": "orchestrator", "model": "opus", "tokens": 20, "ts": T - 10}, {"entity": "orchestrator/sub:x", "model": "opus", "tokens": 10, "ts": T - 10}, {"entity": "#5 worker", "model": "opus", "tokens": 70, "ts": T - 10},
        {"entity": "orchestrator", "model": "opus", "tokens": 999, "ts": T + 10}]
hist = [{"at": T - 86000, "week": 10.0}, {"at": T - 100, "week": 22.0}, {"at": T + 50, "week": 90.0}]
r = C.rates(rows, hist, T - 86400, T); assert abs(r["orchestrator"] - 12 * .3 / 24) < 1e-9 and r["inbox"] == 0, r      # sub-agents belong to their role
assert C.rates(rows, [], T - 86400, T)["orchestrator"] is None, "no week reading = unknown, never 0"
note = {"type": "user", "timestamp": iso(T - 900), "message": {"content": "<task-notification>done</task-notification>"}}
assert C.measure([second + [note, step(T - 899, 5, 1)]], T - 86400, T)["sources"]["own-background"] == {"n": 1, "steps": 1}, "a session woken by its own finished background command is named"
assert C.source("<hc from=watchdog> 2027-01-15 08:00 IL ALARM DIGEST (2, #1334):\n- x\nDo: python3 tools/runner/alarm_do.py WAITING-FIX prs-8", {}) == "ALARM DIGEST", "a digest is not counted as the alarm it holds"
# merges per hour stand beside the use, so a drop after the shorter restart gap is seen in the same line (#5674: watched 48 h)
ev_ = [{"event": "merged", "issue": 1, "ts": T - 100}, {"event": "merged", "issue": 1, "ts": T - 50}, {"event": "merged", "issue": 2, "ts": T - 7200}, {"event": "merged", "issue": 3, "ts": T - 90000}, {"event": "start", "issue": 4, "ts": T - 9}]
assert C.merges_h(ev_, T - 86400, T) == 0.08 and C.merges_h([], T - 86400, T) is None, "no events = unknown, never 0"
# the daily line: one saved row a day, and before / after side by side
rec = {"at": T, "merges_h": 4.0, "roles": {"orchestrator": {**m, "pct_h": .15}}}
C.save(rec, RUNS); C.save({"at": T + 86400, "merges_h": 3.5, "roles": {"orchestrator": {**m, "pct_h": .05, "steps_per_wake": 2.0}}}, RUNS)
with open(Path(RUNS) / C.NAME, "a", encoding="utf-8") as f: f.write('{"at": 1, "ro\n')      # a half-written line is skipped
cmp_ = C.compare(RUNS); assert "orchestrator" in cmp_ and "0.15 -> 0.05" in cmp_ and "1.5 -> 2.0" in cmp_ and "merges per hour 4.0 -> 3.5" in cmp_, cmp_
assert "orchestrator" in C.text(rec) and "WAITING-REVIEW 1" in C.text(rec) and "lookup.py 1" in C.text(rec), C.text(rec)
# the real path: the daily usage report saves it, from the transcripts of the control sessions
import usage_report as U
proj = Path(tempfile.mkdtemp()) / "p"; proj.mkdir(); now = time.time()
(proj / "sess-o.jsonl").write_text("\n".join(json.dumps(o) for o in [user(now - 500, W1), step(now - 499, 1, 60000)]), encoding="utf-8")
os.environ["CLAUDE_PROJECTS"] = str(proj.parent); (Path(RUNS) / "control_sessions.json").write_text(json.dumps({"orchestrator": {"session": "sess-o"}}), encoding="utf-8")
(Path(RUNS) / C.NAME).unlink(); U.tick(lambda t: None, now=now, enabled=True)
saved = [json.loads(l) for l in (Path(RUNS) / C.NAME).read_text(encoding="utf-8").splitlines()]
assert len(saved) == 1 and saved[0]["roles"]["orchestrator"]["steps"] == 1 and "idle while" not in json.dumps(saved), saved      # counts and names only, no message text

# ---- 5. the inspector is not woken by its own finished command: a send runs in the foreground (it returns at once) and the hook lets it
import subprocess
tp = Path(tempfile.mkdtemp()) / "t.jsonl"; tp.write_text(json.dumps({"type": "custom-title", "customTitle": "inspector"}) + "\n", encoding="utf-8")
ev = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": 'python3 tools/runner/msg.py send orchestrator TASK "x"', "timeout": 15000}, "transcript_path": str(tp), "session_id": "s-5674"}
assert subprocess.run([sys.executable, str(ROOT / ".claude/hooks/guard.py")], input=json.dumps(ev), capture_output=True, text=True, encoding="utf-8", timeout=30).returncode == 0
ftt = (ROOT / "docs/agents/free-to-talk.md").read_text(encoding="utf-8"); assert "`msg.py send` runs in the foreground" in ftt
# the orchestrator's start file names the command
assert "An alarm with a `Do:` line" in (ROOT / "ORCHESTRATOR.md").read_text(encoding="utf-8")
print("test_5674_control_less: ok")
