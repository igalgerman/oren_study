"""#284: the PC stays quiet - no console windows, one runner pass, gh timeouts never block. Run: python3 tools/runner/test_quiet.py"""
import shutil
import os, re, subprocess, sys, tempfile, time
from pathlib import Path
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
os.environ["OREN_TEST"] = "1"   # #325: start_pregen never launches a real pregen.js under tests
HERE = Path(__file__).resolve().parent
sys.argv.append("--dry-run"); sys.path.insert(0, str(HERE))
import runner as R, remote, watchdog as W, ai_observer as A, nightly as N; R.FACTORY_MAX = 100   # #3766: not about the factory cap
R.REVIEW_OK = lambda *a, **k: True      # #2644: the Opus-review log is tested in test_automerge_gate.py

# 1. one helper: CREATE_NO_WINDOW on Windows, 0 elsewhere
assert R.no_window("nt") == 0x08000000, hex(R.no_window("nt"))
assert R.no_window("posix") == 0
assert R.no_window() == (0x08000000 if os.name == "nt" else 0)

# ... R.run and remote.sh pass it to every child
seen = []
real = subprocess.run
def fake(cmd, **kw):
    seen.append(kw); return subprocess.CompletedProcess(cmd, 0, "", "")
subprocess.run = fake
try:
    R.run(["x"]); remote.sh(["x"])
finally:
    subprocess.run = real
assert len(seen) == 2 and all(kw.get("creationflags") == R.no_window() for kw in seen), seen

# ... and no subprocess call in the PC tools forgets it (source scan)
for f in ("runner.py", "watchdog.py", "qwin.py", "remote.py", "ai_observer.py", "nightly.py", "dashboard.py"):
    src = (HERE / f).read_text(encoding="utf-8")
    for m in re.finditer(r"(subprocess\.(?:run|Popen|call|check_output)|\(popen or subprocess\.Popen\)|\bRUN)\(", src):
        i, depth = m.end(), 1                                                  # the whole call, up to its closing paren
        while depth: depth += {"(": 1, ")": -1}.get(src[i], 0); i += 1
        call = src[m.start():i]
        assert "creationflags" in call, f"{f}: {call[:160]!r} has no creationflags (#284: use no_window())"

# #1861: the guard covers EVERY non-test source in tools/runner (the watchdog runs as pythonw: a child without the flag opens a console window).
# start_new_session does nothing on Windows, so it never counts. Allow-list: only reviewed exceptions, with the reason.
ALLOW_NO_FLAG = {
    "bench.py": "test harness: subprocess is replaced by a fake / runs only in CI",
}
_scan_bad = []
for fp in sorted(HERE.glob("*.py")):
    if fp.name.startswith("test_") or fp.name in ALLOW_NO_FLAG: continue
    src = fp.read_text(encoding="utf-8")
    aliases = re.findall(r"^(\w+)\s*=\s*subprocess\.(?:run|Popen|call|check_output|check_call)\b", src, re.M)   # e.g. RUN = subprocess.run -> RUN(...) is a subprocess call too
    names = "|".join([r"subprocess\.(?:run|Popen|call|check_output|check_call)", r"\(popen or subprocess\.Popen\)"] + [rf"\b{a}" for a in aliases])
    for m in re.finditer(rf"(?<![\w.])({names})\(", src):
        i, depth = m.end(), 1
        while depth: depth += {"(": 1, ")": -1}.get(src[i], 0); i += 1
        call = src[m.start():i]
        if "creationflags" not in call: _scan_bad.append(f"{fp.name}:{src.count(chr(10), 0, m.start()) + 1}")
assert not _scan_bad, "#1861: subprocess call without creationflags=no_window(): " + ", ".join(_scan_bad)

# #1861: recover --install installs the logon task with pythonw (no console window), like beatcheck
import recover as RC
_cmd = RC.install_cmd("C:\\py\\pythonw.exe", "C:\\x\\recover.py", "PC\\u")
_tr = _cmd[_cmd.index("/TR") + 1]
assert "pythonw.exe" in _tr and "recover.py" in _tr and "recover.cmd" not in _tr, _tr

# 2. a gh timeout is transient: the issue is retried next pass, never BLOCKED
assert R.is_transient(subprocess.TimeoutExpired(["gh", "api", "graphql"], 1.48))
assert not R.is_transient(R.Blocked("lane.sh failed twice"))
assert not R.is_transient(ValueError("x"))
assert R.is_transient(R.GateUnreadable("cannot read the owner gate of #1")) and R.unreadable_gate("cannot read the owner gate of #1")   # #908: never BLOCKED
assert not R.unreadable_gate("the owner gate of #1 is CLOSED (x)") and not R.unreadable_gate("")
# #932: a rate-limited / empty `gh pr view` (labels, body) is unreadable (transient), never an empty PR and never BLOCKED
_g = R.gh
try:
    for out, cause in (("GraphQL: API rate limit already exceeded for installation ID 1", "rate limit"), ("", "gh exit 1")):
        R.gh = lambda *a, _o=out, **k: (1, _o)
        why = R.merge_block(5)
        assert R.unreadable_gate(why) and cause in why, why
    R.gh = lambda *a, **k: (0, '{"isDraft": false, "labels": [], "body": "Fixes #5", "files": [], "headRefName": "lane/5"}')
    R.GATE = lambda n: "error"
    assert R.unreadable_gate(R.merge_block(5))                       # an unreadable owner gate stays transient too
    # #1610: the guard's reads run inside ghcache.merge_reads (slow mode never holds them); a budget refusal is a 'budget wait', still transient
    seen = []
    R.gh = lambda *a, **k: (seen.append(R.ghcache.in_merge_reads()), (1, "GitHub budget guard: under 20% left (app:graphql), only the merger and canary read until the reset"))[1]
    why = R.merge_block(5)
    assert seen and all(seen) and R.unreadable_gate(why) and "budget wait" in why, (seen, why)
    assert not R.ghcache.in_merge_reads()
    # #1610: the log line says 'budget wait' and drops the reset when none is known; a real rate limit keeps it
    assert R.guard_wait_line(5, why, 0) == "[runner] #1610: budget wait for PR #5: " + why, R.guard_wait_line(5, why, 0)
    assert "reset in" not in R.guard_wait_line(5, why, 0) and "merge guard unreadable" not in R.guard_wait_line(5, why, 0)
    assert R.guard_wait_line(5, "cannot read PR body/labels (GitHub rate limit)", 120).endswith("; GitHub limit reset in 120 s")
    # #1610: an unread merge-OK label read waits (GateUnreadable), never skips to the guard as 'no Tier R label'
    for out in ("GitHub budget guard: under 40% left (app:graphql), runner reads at most every 15 s", ""):
        R.gh = lambda *a, _o=out, **k: (1, _o)
        try: R.merge_ok_wait(5, "a" * 40); raise AssertionError("merge_ok_wait must wait on an unread label set")
        except R.GateUnreadable as e: assert R.unreadable_gate(str(e)) and ("budget wait" in str(e) or "gh exit 1" in str(e)), e
    # #1610: merge_reads is per thread: another thread's reads stay slowed while one thread is on the merge path
    import threading
    other = []
    with R.ghcache.merge_reads():
        t = threading.Thread(target=lambda: other.append(R.ghcache.in_merge_reads())); t.start(); t.join()
        assert R.ghcache.in_merge_reads()
    assert other == [False], other
finally:
    R.gh = _g
assert R.unreadable_gate("cannot read PR draft/labels state") and R.unreadable_gate("cannot read the PR commits")
# a cloud-status poll that times out just polls again
t = [0]
seq = iter([subprocess.TimeoutExpired("gh", 60), {"state": "working"}, {"state": "done", "line": "RESULT: DONE"}])
def st():
    v = next(seq)
    if isinstance(v, Exception): raise v
    return v
res = R.wait_remote(st, lambda s: t.__setitem__(0, t[0] + s), lambda: t[0], 3600, 30)
assert res["state"] == "done" and t[0] == 60, (res, t)

# 3. one runner pass at a time, and no restart for the same reason within 5 min
key = (5, 7)
ok, why = W.pass_decision(pass_held=True, key=key, last=None, now=1000)
assert not ok and "running" in why
ok, _ = W.pass_decision(pass_held=False, key=key, last=None, now=1000); assert ok
ok, why = W.pass_decision(pass_held=False, key=key, last={"ts": 900, "key": [5, 7]}, now=1000)
assert not ok and "back off" in why, why
ok, _ = W.pass_decision(pass_held=False, key=key, last={"ts": 1000 - 301, "key": [5, 7]}, now=1000); assert ok   # 5 min later: again
ok, _ = W.pass_decision(pass_held=False, key=(5, 8), last={"ts": 900, "key": [5, 7]}, now=1000); assert ok       # new reason: at once
# the watchdog keeps its last start in .runs/pass_start.json
W.note_pass_start(key, 1234.0)
assert W.last_pass_start() == {"ts": 1234.0, "key": [5, 7]}

# 4. the game suites refuse to run on the PC (oren2/tests/localguard.test.sh: run.sh + lib.js guard)
if (HERE.parent.parent / "oren2" / "tests" / "localguard.test.sh").exists():   # game-tree-optional (#1378): a GAME test, runs only while the game tree is in this checkout
    p = subprocess.run([shutil.which("bash") or "bash", "tests/localguard.test.sh"], cwd=str(HERE.parent.parent / "oren2"), capture_output=True, text=True, timeout=120)   # game-tree-ok (#1378): inside the exists() check
    assert p.returncode == 0 and "PASS localguard" in p.stdout, (p.stdout, p.stderr)

print("ok")

# 5. quiet.py wrapper (#305): exit code, stdout and stderr pass through; a missing binary -> 127
Q = str(HERE / "quiet.py")
p = subprocess.run([sys.executable, Q, sys.executable, "-c", "print('x'); import sys; sys.stderr.write('e'); sys.exit(3)"],
                   capture_output=True, text=True)
assert p.returncode == 3, p.returncode
assert p.stdout.strip() == "x", p.stdout
assert p.stderr == "e", p.stderr
p = subprocess.run([sys.executable, Q, "no-such-binary-xyz"], capture_output=True)
assert p.returncode == 127
print("quiet ok")

# 6. #279: an empty pass is not spawned and does not notify the orchestrator
ACC = "x\n## Acceptance\n- a\n"
def iss(n, *labels, body=ACC): return {"number": n, "labels": list(labels), "createdAt": f"2026-11-26T10:0{n % 10}:00Z", "body": body, "title": f"t{n}"}
GV = {"lanes": 2, "stop": False, "pct": 10}
nolock = lambda n: False
busy2 = [iss(1, "in-progress", "pack"), iss(2, "in-progress", "pack")]
# all lanes busy -> nothing to start
assert R.pass_choice(busy2 + [iss(3, "ready-for-agent", "pack")], 0, 2, GV, 0, nolock, lambda n: "remote") == []
# a free lane + a ready issue -> it starts in the free lane
got = R.pass_choice([busy2[0], iss(3, "ready-for-agent", "pack")], 0, 2, GV, 0, nolock, lambda n: "remote")
assert [(i["number"], w) for i, w in got] == [(3, "remote")], got
# the same checks as the pass: no Acceptance, issue lock held, governor stop, core slots held -> nothing
assert R.pass_choice([iss(3, "ready-for-agent", "pack", body="no list")], 0, 2, GV, 0, nolock) == []
assert R.pass_choice([iss(3, "ready-for-agent", "pack")], 0, 2, GV, 0, lambda n: n == 3) == []
assert R.pass_choice([iss(3, "ready-for-agent", "pack")], 0, 2, {**GV, "stop": True}, 0, nolock) == []
assert R.pass_choice([iss(3, "ready-for-agent", "core")], 0, 2, GV, R.MAX_CORE, nolock) == []
# #1395: a run past review PASS (off lane) holds no lane: with 1 lane the next ready issue starts; a building run still blocks
gv1 = {"lanes": 1, "stop": False, "pct": 10}
done = [iss(1, "in-progress", "pack"), iss(3, "ready-for-agent", "pack")]
got = R.pass_choice(done, 0, 1, gv1, 0, nolock, lambda n: "remote", off=lambda n: n == 1)
assert [(i["number"], w) for i, w in got] == [(3, "remote")], got
assert R.pass_choice(done, 0, 1, gv1, 0, nolock, lambda n: "remote", off=lambda n: False) == []
# core limit: a passed core run frees its core slot, a building one keeps it
cdone = [iss(10 + k, "in-progress", "core") for k in range(R.MAX_CORE)] + [iss(3, "ready-for-agent", "core")]
GV9 = {**GV, "lanes": R.MAX_CORE + 2}
assert R.pass_choice(cdone, 0, R.MAX_CORE + 2, GV9, 0, nolock, lambda n: "remote", off=lambda n: False) == []
assert [i["number"] for i, _ in R.pass_choice(cdone, 0, R.MAX_CORE + 2, GV9, 0, nolock, lambda n: "remote", off=lambda n: n == 10)] == [3]
# governor_now reads governor.json without a new sample; stale -> config the floor (#1220)
import json as _j
_real_pr_waits = R.pr_waits; R.pr_waits = lambda n, *a, **k: False     # #2001: the older checks below start from 'no PR waits' (no gh lookups); the real one is tested at the end
(R.RUNS / "governor.json").write_text(_j.dumps({"at": time.time(), "lanes": 5, "stop": False, "pct": 40}))
assert R.governor_now()["lanes"] == 5 and not R.governor_now()["stop"]
(R.RUNS / "governor.json").write_text(_j.dumps({"at": time.time() - 3600, "lanes": 5, "stop": True}))
assert R.governor_now() == {"lanes": R.GOV["floor"], "stop": False, "pct": None, "week_pct": None, "limit_hit": False, "shift": 0, "pace_far": False}
(R.RUNS / "governor.json").write_text(_j.dumps({"at": time.time(), "lanes": 2, "stop": False, "pct": 10}))
# the watchdog: no free lane -> no `hc run` (no pass, no gh call of a pass); a free lane -> a pass with notify off
calls, issues_now = [], []
saved = (R.gh, R.run, R.hc_json, R.where_of, W.pass_decision)
R.gh = lambda *a, **k: (0, _j.dumps([{**i, "labels": [{"name": l} for l in i["labels"]]} for i in issues_now]))
R.run = lambda cmd, **k: (calls.append(cmd), (0, ""))[1]
R.hc_json = lambda *a, **k: {"address": "orch1"}
R.where_of = lambda n: "remote"
W.pass_decision = lambda *a, **k: (True, "")
try:
    issues_now[:] = busy2 + [iss(3, "ready-for-agent", "pack")]
    W.check_lanes([]); assert calls == [], calls
    issues_now[:] = [busy2[0], iss(3, "ready-for-agent", "pack")]
    W.check_lanes([]); assert len(calls) == 1, calls
    c = calls[0]
    assert "--no-parent" in c and "--parent" not in c and "--notify=orch1" in c, c
finally:
    R.gh, R.run, R.hc_json, R.where_of, W.pass_decision = saved
# #2247: a refused GitHub read (budget guard) inside the pass_choice refusal pr_waits crashed the watchdog step check_lanes (ReadRefused out of find_pr_repo).
# Now the issue whose read was refused is unknown = not started this pass; the others still start; nothing raises.
calls.clear(); issues_now[:] = [iss(3, "ready-for-agent", "pack"), iss(4, "ready-for-agent", "pack")]
saved = (R.gh, R.run, R.hc_json, R.where_of, W.pass_decision, R.pr_waits, W.log)
R.gh = lambda *a, **k: (0, _j.dumps([{**i, "labels": [{"name": l} for l in i["labels"]]} for i in issues_now]))
R.run = lambda cmd, **k: (calls.append(cmd), (0, ""))[1]
R.hc_json = lambda *a, **k: {"address": "orch1"}
R.where_of = lambda n: "remote"
W.pass_decision = lambda *a, **k: (True, "")
logs_r = []; W.log = logs_r.append
def _refused_for_3(n, *a, **k):
    if n == 3: raise R.remote.ReadRefused("GitHub read refused: GitHub budget guard: retry in 9 s")
    return False
R.pr_waits = _refused_for_3
try:
    W.check_lanes([])                                                 # must not raise
    assert len(calls) == 1, calls                                      # the pass still starts (issue 4 is readable)
    (R.RUNS / "pass_start.json").unlink(missing_ok=True)
    issues_now[:] = [iss(3, "ready-for-agent", "pack")]; calls.clear()
    W.check_lanes([]); assert len(calls) == 1, calls                   # #3949: the only ready issue is unreadable: the pass still starts (it re-checks itself), no crash
finally:
    R.gh, R.run, R.hc_json, R.where_of, W.pass_decision, R.pr_waits, W.log = saved
# a pass started by a run (spawn_out with no args) is notify-off too and passes its parent on as --notify
calls.clear(); saved = (R.run, R.hc_json); R.run = lambda cmd, **k: (calls.append(cmd), (0, ""))[1]; R.hc_json = lambda *a, **k: {"parent": "orch2"}
R.TERM = "run-9"
try:
    R.spawn_out([]); c = calls[0]
    assert "--no-parent" in c and "--parent" not in c and "--notify=orch2" in c, c
    # #1513: an issue run is notify-off too (no herdr 'run exited' note); it tells --notify itself at its end
    calls.clear(); R.spawn_out(["7"]); c = calls[0]
    assert "--no-parent" in c and "--parent" not in c and "--notify=orch2" in c and "run-7" in c, c
    R.hc_json = lambda *a, **k: {}                      # no parent known: herdr's default note as before
    calls.clear(); R.spawn_out(["7"]); assert "--no-parent" not in calls[0] and not any(a.startswith("--notify") for a in calls[0]), calls
    R.hc_json = lambda *a, **k: {"parent": "orch2"}
    calls.clear(); sys.argv.append("8"); R.launch_self(); sys.argv.pop(); c = calls[0]     # launch_self (run.cmd entry) too
    assert "--no-parent" in c and "--parent" not in c and "--notify=orch2" in c and "run-8" in c, c
finally:
    R.run, R.hc_json = saved; R.TERM = ""
# the pass itself tells its notify target only when it started or blocked something
sent = []
send = lambda to, text: sent.append((to, text))
R.notify_pass(0, 0, "pass: started=0 stuck=0", "orch1", send); assert sent == []
R.notify_pass(1, 0, "pass: started=1 stuck=0 #3:started", "orch1", send); assert sent == [("orch1", "pass: started=1 stuck=0 #3:started")]
R.notify_pass(0, 2, "pass: started=0 stuck=2", "orch1", send); assert len(sent) == 2
R.notify_pass(1, 0, "x", "", send); assert len(sent) == 2     # no target (started by hand): herdr's own exit note as before
# #1513: a clean pass line is batched, a stuck or failed one still wakes at once
sent.clear(); b = []
R.notify_pass(1, 0, "pass: started=1 stuck=0 #3:started", "orch1", send, b.append); assert b == ["pass: started=1 stuck=0 #3:started"] and sent == []
R.notify_pass(0, 2, "pass: started=0 stuck=2", "orch1", send, b.append); assert len(sent) == 1 and len(b) == 1
R.notify_pass(1, 0, "pass: FAILED HTTP 502", "orch1", send, b.append); assert len(sent) == 2 and len(b) == 1
# #1513: the end line of an issue run: clean batched, failure at once
sent.clear(); b = []
R.notify_run(0, "run-7: DONE merged", "orch1", send, b.append); assert b == ["run-7: DONE merged"] and sent == []
R.notify_run(0, "run-7: WAITING: limit hit, back in the queue", "orch1", send, b.append); assert len(b) == 2 and sent == []
R.notify_run(0, "run-7: BLOCKED: tests red", "orch1", send, b.append); assert sent == [("orch1", "run-7: BLOCKED: tests red")] and len(b) == 2
R.notify_run(1, "run-7: x", "orch1", send, b.append); assert len(sent) == 2 and len(b) == 2
R.notify_run(0, "run-7: STUCK no open PR", "orch1", send, b.append); assert len(sent) == 3
R.notify_run(0, "run-7: DONE", "", send, b.append); assert len(sent) == 3 and len(b) == 2           # no target: herdr's own note
# #1513: a run that crashes (process / issue_by_number raises) still wakes the orchestrator at once, never batched, and re-raises
sent.clear(); b = []
saved = (R.USE_HERDR, R.NOTIFY, R.hc, R.tell_orchestrator, R.issue_by_number, R.process, R.ensure_labels, R.DRY, R.hc_json)
R.USE_HERDR, R.TERM, R.NOTIFY, R.DRY = True, "run-7", "orch1", False
R.hc_json = lambda *a, **k: {"state": "live"}     # #4202: the notify window is live (send_notify checks it)
R.hc = lambda *a, **k: sent.append(a); R.tell_orchestrator = b.append
R.issue_by_number = lambda n: iss(n, "ready-for-agent", "pack"); R.ensure_labels = lambda: None
def boom(*a, **k): raise RuntimeError("disk full")
R.process = boom
try:
    try: R.guard_run(7, lambda: R.run_issue(7)); raise AssertionError("crash swallowed")
    except RuntimeError: pass
    assert sent == [("send", "orch1", "run-7: CRASHED RuntimeError: disk full")] and b == [], (sent, b)
    def gone(n): raise SystemExit("gh: HTTP 500")       # issue_by_number raises a SystemExit that is no rate limit
    R.issue_by_number = gone; sent.clear()
    try: R.guard_run(7, lambda: R.run_issue(7)); raise AssertionError("crash swallowed")
    except SystemExit: pass
    assert len(sent) == 1 and "CRASHED SystemExit" in sent[0][2] and b == [], (sent, b)
    sent.clear(); assert R.guard_run(7, lambda: 0) == 0 and sent == []      # a normal return sends nothing extra
finally:
    R.USE_HERDR, R.NOTIFY, R.hc, R.tell_orchestrator, R.issue_by_number, R.process, R.ensure_labels, R.DRY, R.hc_json = saved; R.TERM = ""
# #4202: the urgent end line (run end, pass line) goes through live_parent: a notify window closed mid-run -> the live orchestrator, else dropped
sent.clear()
saved = (R.USE_HERDR, R.NOTIFY, R.hc, R.hc_json)
R.USE_HERDR, R.NOTIFY = True, "orch1"
state = {"orch1": "live", "orchestrator": "live"}
R.hc_json = lambda *a, **k: {"state": state.get(a[1], "")} if a[0] == "get" else {}
R.hc = lambda *a, **k: (sent.append(a), (0, ""))[1]
try:
    R.tell_run_end(1, "run-7: BLOCKED x"); assert sent == [("send", "orch1", "run-7: BLOCKED x")], sent       # live window: as before
    state["orch1"] = "gone"; sent.clear()
    R.tell_run_end(1, "run-7: BLOCKED x"); assert sent == [("send", "orchestrator", "run-7: BLOCKED x")], sent   # closed: orchestrator fallback
    sent.clear(); R.send_notify("orch1", "pass: FAILED"); assert sent == [("send", "orchestrator", "pass: FAILED")], sent
    state["orchestrator"] = "gone"; sent.clear()
    R.tell_run_end(1, "run-7: BLOCKED x"); assert sent == [], sent          # nobody live: nothing sent to a dead id
finally:
    R.USE_HERDR, R.NOTIFY, R.hc, R.hc_json = saved
# a child run of a notify-off pass still reports to the orchestrator
R.NOTIFY = "orch1"; saved = R.hc_json; R.hc_json = lambda *a, **k: {}
try: assert R.my_parent() == "orch1"
finally: R.NOTIFY = ""; R.hc_json = saved
print("empty pass ok")
# #1491 a pass that started nothing because the governor holds 0 lanes is no failed run-pass (no backoff growth)
assert W.pass_failed(True, False) is True and W.pass_failed(True, True) is False and W.pass_failed(False, False) is False
# #1504 a failing run-pass leaves its reason (exit code + last lines) in a log, and the watchdog alarm names it
import backoff as _BO
assert _BO.failed.__defaults__ is not None and "reason" in _BO.failed.__code__.co_varnames
al = []; _BO.failed("jx", 1000.0, al.append, path=R.RUNS / "bo_test.json", reason="rc 7: boom"); assert al and "rc 7: boom" in al[0] and "started failing" in al[0], al
al = []; _BO.failed("jy", 1000.0, al.append, path=R.RUNS / "bo_test.json"); assert al and "reason" not in al[0].lower(), al    # no reason: the old text
assert "rc 1" in W.pass_reason({"ts": 1, "key": [3], "rc": 1, "tail": "hc: name_taken"}) and "name_taken" in W.pass_reason({"ts": 1, "key": [3], "rc": 1, "tail": "hc: name_taken"})
assert "started nothing" in W.pass_reason({"ts": 1, "key": [3], "rc": 0, "tail": ""}) and "#3" in W.pass_reason({"ts": 1, "key": [3], "rc": 0, "tail": ""})
assert W.pass_reason(None)                                                                         # never empty
saved = (R.gh, R.run, R.hc_json, W.tell, W.pass_decision, W.log)
told_f, logs_f, spawned = [], [], [(1, "line a\nline b\nhc: cannot start run-pass: boom")]
R.gh = lambda *a, **k: (0, _j.dumps([{**i, "labels": [{"name": l} for l in i["labels"]]} for i in [iss(3, "ready-for-agent", "pack")]]))
R.run = lambda cmd, **k: spawned[0]
R.hc_json = lambda *a, **k: {"address": "orch1"}
W.tell = told_f.append; W.pass_decision = lambda *a, **k: (True, ""); W.log = logs_f.append
(R.RUNS / "pass_start.json").unlink(missing_ok=True); (R.RUNS / "backoff.json").unlink(missing_ok=True)
try:
    W.check_lanes([])                                                  # 1st start: fails to spawn (rc 1), no alarm yet
    st1 = W.last_pass_start(); assert st1["rc"] == 1 and "boom" in st1["tail"] and not told_f, (st1, told_f)
    assert any("rc 1" in l and "boom" in l for l in logs_f), logs_f    # the error is in the watchdog log
    assert "rc 1" in (R.RUNS / "runner.log").read_text(encoding="utf-8") and "boom" in (R.RUNS / "runner.log").read_text(encoding="utf-8")
    W.check_lanes([])                                                  # same ready issues again = the pass started nothing = failed -> alarm names why
    assert told_f and "run-pass" in told_f[0] and "rc 1" in told_f[0] and "boom" in told_f[0], told_f
finally:
    R.gh, R.run, R.hc_json, W.tell, W.pass_decision, W.log = saved
    (R.RUNS / "pass_start.json").unlink(missing_ok=True); (R.RUNS / "backoff.json").unlink(missing_ok=True)
# #1808 a run-pass window that is live (or whose issues start a few seconds later) is not a failed start: no backoff growth, no alarm
assert W.pass_worked({"ts": 100, "key": [3], "rc": 0}) is False and W.pass_worked(None) is False                    # no window, no event: still a failure
assert W.pass_worked({"ts": 100, "key": [3], "rc": 0, "live_at": 105}) is True
assert W.pass_worked({"ts": 100, "key": [3], "rc": 0}, [{"event": "start", "ts": 103, "issue": 3}]) is True
assert W.pass_worked({"ts": 100, "key": [3], "rc": 0}, [{"event": "start", "ts": 90, "issue": 3}, {"event": "merge", "ts": 120}]) is False
saved = (R.gh, R.run, R.hc_json, W.tell, W.pass_decision, W.log)
told_l = []
R.gh = lambda *a, **k: (0, _j.dumps([{**i, "labels": [{"name": l} for l in i["labels"]]} for i in [iss(3, "ready-for-agent", "pack")]]))
R.run = lambda cmd, **k: (0, "run-pass-1 live")
R.hc_json = lambda *a, **k: {"address": "orch1"}
W.tell = told_l.append; W.pass_decision = lambda *a, **k: (True, ""); W.log = lambda *a: None
(R.RUNS / "pass_start.json").unlink(missing_ok=True); (R.RUNS / "backoff.json").unlink(missing_ok=True)
try:
    for _ in range(3):
        W.check_lanes([])                                              # start returns rc 0, the window is live a moment later
        W.check_lanes([{"name": "run-pass-1", "state": "live"}])       # watchdog tick sees the window live
        assert W.last_pass_start().get("live_at"), W.last_pass_start()
    assert told_l == [], told_l
    (R.RUNS / "pass_start.json").unlink(missing_ok=True)
    for _ in range(2): W.check_lanes([])                               # a start that really starts nothing (no window, no event): the second one fails and alarms
    assert told_l and "run-pass" in told_l[0] and "started nothing" in told_l[0], told_l
finally:
    R.gh, R.run, R.hc_json, W.tell, W.pass_decision, W.log = saved
    (R.RUNS / "pass_start.json").unlink(missing_ok=True); (R.RUNS / "backoff.json").unlink(missing_ok=True)
print("pass held at 0 lanes ok")

# #1890: the long-lived children (watchdog, runner pass, Slack bridge) start with pythonw, never python.exe (a python.exe child opens a console)
_have = lambda p: True
assert R.pythonw("C:\\py\\python.exe", exists=_have) == "C:\\py\\pythonw.exe"
assert R.pythonw("C:\\py\\python.exe", exists=lambda p: False) == "C:\\py\\python.exe"      # no pythonw next to it: unchanged
assert R.pythonw("/usr/bin/python3") == "/usr/bin/python3"                                  # not Windows: unchanged
_real_pw = R.pythonw
R.pythonw = lambda exe=None, exists=None: "X:\\pythonw.exe"
try:
    assert R.pass_cmd("run-pass", "")[R.pass_cmd("run-pass", "").index(str(R.HERE / "runner.py")) - 1] == "X:\\pythonw.exe"
    import recover as RC2
    _sent = {}
    R.hc = lambda *a, **k: (_sent.setdefault("a", a), (0, "ok"))[1]
    _rr, _cfg = R.run, dict(R.CFG); R.run = lambda *a, **k: (0, ""); R.CFG["main_checkout"] = str(R.ROOT)
    try: RC2.start_control(R, "watchdog", space_id="")
    finally: R.run = _rr; R.CFG.clear(); R.CFG.update(_cfg)
    assert "X:\\pythonw.exe" in _sent["a"] and not any(str(x).lower().endswith("python.exe") for x in _sent["a"]), _sent
    import slack_io as SI
    _pop = []; _rp = subprocess.Popen
    subprocess.Popen = lambda cmd, **kw: _pop.append((cmd, kw))
    try: SI.start()
    finally: subprocess.Popen = _rp
    assert _pop and _pop[0][0][0] == "X:\\pythonw.exe", _pop
finally:
    R.pythonw = _real_pw

# #1890: tools run in a tick or per alarm pass no_window too (source scan of the tools/ scripts)
TOOLS = HERE.parent
for f in ("file.py", "utf8run.py", "game_health_file.py", "kid_name_secret.py", "name_guard.py"):
    src = (TOOLS / f).read_text(encoding="utf-8")
    assert "0x08000000" in src, f"{f}: no creationflags no_window (#1890)"
    for m in re.finditer(r"(?<![\w.])subprocess\.(?:run|Popen)\(", src):
        i, depth = m.end(), 1
        while depth: depth += {"(": 1, ")": -1}.get(src[i], 0); i += 1
        call = src[m.start():i]
        assert "creationflags" in call or "kw)" in call or "..." in call, f"{f}: {call[:120]!r}"      # **kw calls get the flag via setdefault above
print("pythonw + tools no_window ok (#1890)")

# #2007: the black cmd window titled 'claude'. The credit lane (credit_review / credit_jobs) starts claude through the Agent SDK, which calls
# anyio.open_process WITHOUT creationflags; under pythonw (no console) Windows then opens a new visible console for claude.exe.
# Every SDK start must pass CREATE_NO_WINDOW: quiet_sdk() wraps anyio.open_process once.
import types, inspect, credit_review as CRV
_calls = []
async def _fake_open(command, **kw): _calls.append((command, kw)); return "proc"
_fa = types.SimpleNamespace(open_process=_fake_open)
CRV.quiet_sdk("nt", anyio_mod=_fa); CRV.quiet_sdk("nt", anyio_mod=_fa)                 # twice: wrapped once
import asyncio
assert asyncio.run(_fa.open_process(["claude"], cwd="x")) == "proc"
assert _calls == [(["claude"], {"cwd": "x", "creationflags": 0x08000000})], _calls       # the flag is added, the other args stay
_calls.clear(); asyncio.run(_fa.open_process(["claude"], creationflags=0x200))
assert _calls[0][1]["creationflags"] == 0x08000000 | 0x200, _calls                      # a caller's own flags are kept
_fb = types.SimpleNamespace(open_process=_fake_open)
CRV.quiet_sdk("posix", anyio_mod=_fb); assert _fb.open_process is _fake_open            # other OS: untouched
assert "quiet_sdk(" in inspect.getsource(CRV._sdk_query), "#2007: the real SDK stream must call quiet_sdk() before it starts claude"
import credit_jobs as CJ
assert CJ.A is CRV and CJ.A._sdk_query is CRV._sdk_query                                # the credit jobs use the same stream (one fix covers both)

# #2007: the guard covers EVERY window-opening start in tools/ (not only tools/runner/*.py): subprocess (also an alias), os.system / os.popen,
# the SDK's anyio.open_process, asyncio subprocesses. Allow-list: only reviewed exceptions, each with its reason (owner-started tools only).
ALLOW_TOOLS = {
    "runner/dashboard.py": "the owner's own dashboard page is meant to open (webbrowser)",
    "runner/bench.py": "test harness: runs only in CI / from a console",
    "file.py": "kw: gets the flag via setdefault in the same file", "utf8run.py": "kw: gets the flag via setdefault",
    "move_to_data.py": "owner/agent one-off from a console, never a background task",
    "privacy_cleanup.py": "owner/agent one-off from a console",
    "owner_run.py": "the owner runs it himself in his own terminal (#2547); secret steps type into that console; alarm_tick (watchdog) starts nothing",
}
ALLOW_DIRS = {"owner_scripts": "owner runs it himself in his own terminal (#1486)"}   # #2450: tools/split is NOT exempt: the watchdog runs mirror_tick every minute
_tools_bad = []
for fp in sorted(TOOLS.rglob("*.py")):
    rel = fp.relative_to(TOOLS).as_posix()
    if fp.name.startswith("test_") or "/test" in rel or rel in ALLOW_TOOLS or rel.split("/")[0] in ALLOW_DIRS or "__pycache__" in rel: continue
    src = fp.read_text(encoding="utf-8")
    aliases = re.findall(r"^\s*(\w+)\s*=\s*subprocess\.(?:run|Popen|call|check_output|check_call)\b", src, re.M)
    names = "|".join([r"subprocess\.(?:run|Popen|call|check_output|check_call)", r"os\.(?:system|popen|startfile)", r"anyio\.open_process",
                      r"asyncio\.create_subprocess_\w+", r"\(popen or subprocess\.Popen\)"] + [rf"\b{a}" for a in aliases])
    for m in re.finditer(rf"(?<![\w.])({names})\(", src):
        i, depth = m.end(), 1
        while depth and i < len(src): depth += {"(": 1, ")": -1}.get(src[i], 0); i += 1
        if "creationflags" not in src[m.start():i]: _tools_bad.append(f"{rel}:{src.count(chr(10), 0, m.start()) + 1}")
assert not _tools_bad, "#2007: window-opening start without creationflags=no_window(): " + ", ".join(_tools_bad)
print("claude window guard ok (#2007)")

# #2031: the run-pass start is one hc call through R.run (no_window) of a pythonw command; the watchdog self-restart is Popen(pythonw, no_window)
_seen = []; _r = subprocess.run
subprocess.run = lambda c, **kw: _seen.append(kw) or subprocess.CompletedProcess(c, 0, "", "")
try: R.run(R.pass_cmd("run-pass-1", ""))
finally: subprocess.run = _r
assert _seen and _seen[0].get("creationflags") == R.no_window(), "#2031: run-pass start must be hidden"
_wsrc = (HERE / "watchdog.py").read_text(encoding="utf-8")
assert "R.pythonw()" in _wsrc and "creationflags=R.no_window()" in _wsrc.split("def restart_self")[1].split("def sync_tick")[0]
print("run-pass + self-restart hidden ok (#2031)")

# #2001: an issue whose PR waits (open PR with no step to resume, or head held for the merge-OK) is no candidate of a pass: no lane slot, no failed run-pass, no backoff
_info_nostep = {"pr": 7, "mergeable": "MERGEABLE", "verdict": "", "sha": "a"}
_sv = (R.resume_lookup, R.held_refuse, R.pending_answer, R.resume_of, R.pr_waits)
try:
    R.pr_waits = _real_pr_waits
    R.held_refuse = lambda gate=None, lookup=None: (lambda n: n == 5)                  # #5 held for the owner's merge-OK
    R.pending_answer = lambda n: False; R.resume_of = lambda info: ("", "")           # an open PR with nothing to resume
    R.resume_lookup = lambda n: {"pr": 7} if n == 6 else None
    assert R.pr_waits(5) is True and R.pr_waits(6) is True and R.pr_waits(8) is False    # held / open PR no step / no PR
    R.resume_of = lambda info: ("merge", "")
    assert R.pr_waits(6) is False                                                      # a step to resume is real work
finally: R.resume_lookup, R.held_refuse, R.pending_answer, R.resume_of, R.pr_waits = _sv
_sv = (R.gh, R.run, R.hc_json, R.pr_waits, W.tell, W.pass_decision, W.log, R.pass_now)
told_w, spawned_w, _gov = [], [], {"lanes": 1, "stop": False}
R.gh = lambda *a, **k: (0, _j.dumps([{**i, "labels": [{"name": l} for l in i["labels"]]} for i in [iss(3, "ready-for-agent", "pack"), iss(4, "ready-for-agent", "pack")]]))
R.run = lambda cmd, **k: (spawned_w.append(cmd), (0, "run-pass live"))[1]
R.hc_json = lambda *a, **k: {"address": "orch1"}
W.tell = told_w.append; W.pass_decision = lambda *a, **k: (True, ""); W.log = lambda *a: None
_real_pass_now = R.pass_now
R.pass_now = lambda issues, gv=None, refuse=None: _real_pass_now(issues, _gov, refuse)
(R.RUNS / "pass_start.json").unlink(missing_ok=True); (R.RUNS / "backoff.json").unlink(missing_ok=True)
try:
    R.pr_waits = lambda n: n in (3, 4)                                                  # every ready issue waits at its PR
    for _ in range(4): W.check_lanes([])
    assert spawned_w == [] and told_w == [] and W.last_pass_start() is None, (spawned_w, told_w)   # no pass, no failure, no backoff
    R.pr_waits = lambda n: n == 3                                                       # #3 waits, #4 is free: the pass starts for #4 in the same pass
    W.check_lanes([])
    assert len(spawned_w) == 1 and W.last_pass_start()["key"] == [4], W.last_pass_start()
    R.pr_waits = lambda n: False                                                        # nothing waits: a pass that starts nothing is still a failure with backoff
    (R.RUNS / "pass_start.json").unlink(missing_ok=True); (R.RUNS / "backoff.json").unlink(missing_ok=True)
    R.run = lambda cmd, **k: (0, "")
    W.check_lanes([]); W.check_lanes([]); assert told_w and "run-pass" in told_w[0], told_w
finally:
    R.gh, R.run, R.hc_json, R.pr_waits, W.tell, W.pass_decision, W.log, R.pass_now = _sv
    (R.RUNS / "pass_start.json").unlink(missing_ok=True); (R.RUNS / "backoff.json").unlink(missing_ok=True)
print("pr-waiting issues are no pass candidates ok (#2001)")
# #2679: a pass that crashes tells the orchestrator (`pass: error`), not only the log
_sv = (R.hc, R.USE_HERDR, R.NOTIFY, R.log_pass_exit, R.hc_json)
sent = []
R.hc, R.USE_HERDR, R.NOTIFY, R.log_pass_exit = (lambda *a, **k: sent.append(a) or (0, "")), True, "orchestrator", lambda e: None
R.hc_json = lambda *a, **k: {"state": "live"}     # #4202: the notify window is live (send_notify checks it)
try:
    def boom(): raise RuntimeError("kaput")
    try: R.one_pass(boom); raise SystemExit("one_pass swallowed the crash")
    except RuntimeError: pass
finally: R.hc, R.USE_HERDR, R.NOTIFY, R.log_pass_exit, R.hc_json = _sv
assert len(sent) == 1 and sent[0][:2] == ("send", "orchestrator") and sent[0][2].startswith("pass: error") and "kaput" in sent[0][2], sent
print("a crashed pass tells the orchestrator ok (#2679)")
