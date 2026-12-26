"""#5576: a red-main P0 (labels P0 + main-red) skips the same-file wait and its silent cloud session is restarted after 10 minutes.
Fake gh, fake clock. Run: python3 tools/runner/test_5576_main_red.py"""
import os, sys, json, tempfile; os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
sys.argv.append("--dry-run"); HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); sys.path.insert(0, os.path.dirname(HERE))
import runner as R, ready_hold, lanes
from unittest.mock import patch
R.log_line = lambda m: None; R.FACTORY_MAX = 100

# ---- 1. same file
RED = ["P0", "main-red"]
def mk(n, *extra): return {"number": n, "labels": ["ready-for-agent", "pack", *extra], "title": f"t{n}", "body": "edit tools/x.py\n\n## Acceptance\n- x\nMeasured: #5576",
                           "createdAt": f"2026-12-{n:02d}T00:00:00Z", "updatedAt": "2026-12-12T00:00:00Z"}
def picks(issues): return [c["number"] for c, _ in R.pass_choice(issues, 0, 3, {"lanes": 3, "stop": False, "pace_far": False}, 0, lambda n: False, off=lambda n: False)]
running = mk(1, "in-progress")
assert picks([running, mk(2, *RED)]) == [2], ("a red P0 starts beside a running issue on the same file", picks([running, mk(2, *RED)]))
assert picks([running, mk(2, "P0")]) == [] and picks([running, mk(2, "main-red")]) == [], "only P0 AND main-red skips the wait"
order = mk(3, "owner-order")
assert 2 in picks([order, mk(2, *RED)]), ("an owner order does not hold it", picks([order, mk(2, *RED)]))

real_gh = R.gh
def gh_for(labels):
    def gh(*a):
        if a[:2] == ("issue", "list"): return 0, json.dumps([{"number": 1, "body": running["body"]}])
        if a[:2] == ("issue", "view"): return 0, json.dumps({"body": running["body"], "labels": [{"name": l} for l in labels]})
        return 0, "[]"
    return gh
R.gh = gh_for(RED)
assert R.same_file_wait(2, running["body"]) == "" and R.overlap_probe(2) == "", "the one start guard and the fresh-work probe let it through"
R.gh = gh_for(["P1"])
assert "#1" in R.overlap_probe(2)
R.gh = real_gh

import runner_spent; runner_spent.live_elsewhere = lambda n: False
def local(labels): return R.local_refuse(2, [{**running}, mk(2, *labels)])
assert local(RED) == "" and local([]) == "same-file", (local(RED), local([]))      # a spent GitHub budget
same = ready_hold._same_file_fn([running, mk(2, *RED), mk(3)])
assert not same(mk(2, *RED)) and same(mk(3)), "the governor's startable count agrees"

# ---- 2. a silent session on a red P0 is restarted after 10 minutes
T = [0]
def clock(): return T[0]
def sleep(s): T[0] += s
def session(silent):      # -> (start, get_status, starts): the first `silent` sessions never show a sign of life
    started = []
    def start(n, task, cwd=None, **kw): started.append(T[0]); return {"ok": True, "url": f"s{len(started)}", "session": f"s{len(started)}"}
    def status(): return {"state": "done", "line": "RESULT: DONE u", "comments": ["TOKENS: input=1 output=1 cache_read=1"]} if len(started) > silent else {"state": "running"}
    return start, status, started
def stopped_first(start, started):
    stopped = []
    def stop(session):
        assert started == [0] and T[0] == 600
        stopped.append(session)
        return True
    def launch(*args):
        if started:
            assert stopped == ["s1"], "replacement started before the first session stopped"
        return start(*args)
    return launch, stop

def worker(labels):
    T[0] = 0; start, status, started = session(1)
    launch, stop = stopped_first(start, started)
    try: out = R.remote_worker(2, "pack", False, launch, status, sleep, clock, labels=labels, life=lambda: "same", dead_s=2700, nudge=lambda: None, nudge_s=1800, stop=stop)
    except R.Dead as e: out = f"dead after {e.minutes}"
    return out, started
assert worker(RED) == ("RESULT: DONE u", [0, 600]), worker(RED)                      # a new session at 10 min, in this same run
assert worker(["P0"]) == ("dead after 45", [0]), worker(["P0"])                      # others: as before

# Main-red watchdog updates are not worker activity, but a worker comment still is.
comments = []
def read_comments(*args):
    return 0, json.dumps({"comments": comments})
def life_signature():
    with patch.object(R.remote, "rest", side_effect=read_comments):
        return R.remote.life(2, git=lambda args: (0, ""))
baseline = life_signature()
comments.append({"body": "Main is still red (same streak), now at commit abc: link"})
comments.append({"body": "Main is green again: link"})
assert life_signature() == baseline
comments.append({"body": "STATUS: testing a fix"})
assert life_signature() != baseline

def fix(labels, stop_ok=True, restart_ok=True):
    stopped = []
    silence_log = R.RUNS / "silence.jsonl"
    previous_records = silence_log.read_text().splitlines()
    def stop(session):
        assert json.loads(silence_log.read_text().splitlines()[len(previous_records)])["min"] == 10
        assert started == [0] and T[0] == 600, "stop the old session before starting its replacement"
        stopped.append(session)
        return stop_ok
    def launch(*args):
        assert args[2] == "routed-checkout", "restart must use the same checkout as the first fix"
        if started and not restart_ok:
            assert stopped == ["s1"]
            return {"ok": False, "error": "quota"}
        return start(*args)
    T[0] = 0; start, status, started = session(1)
    with patch.object(R, "fix_start", return_value=(launch, "routed-checkout")):
        out = R.remote_fix(2, None, "1. x (a.py:1)", None, launch, status, sleep, clock, life=lambda: "same", dead_s=3600, labels=labels, stop=stop)
    return out, started, stopped
assert fix(RED) == ("RESULT: DONE u", [0, 600], ["s1"]), fix(RED)
assert fix([])[0].startswith("RESULT: STUCK remote fix silent for 60 min") and len(fix([])[1]) == 1, fix([])

assert fix(RED, stop_ok=False)[1:] == ([0], ["s1"])
refused = fix(RED, restart_ok=False)[0]
assert "restart" in refused and "quota" in refused and "silent" not in refused, refused

T[0] = 0
res = R.remote_fix(2, None, "1. x (a.py:1)", None, lambda *a: (_ for _ in ()).throw(AssertionError("duplicate fix")),
                   lambda: {"state": "done", "line": "RESULT: DONE u", "comments": ["TOKENS: input=1 output=1 cache_read=1"]} if T[0] >= 1200 else {"state": "working"},
                   sleep, clock, life=lambda: "same", dead_s=3600, labels=RED,
                   lock=(lambda: (False, "holder working"), None, None, lambda: True))
assert res == "RESULT: DONE u" and T[0] == 1200, res

def task(labels, silent=1):
    T[0] = 0; start, status, started = session(silent)
    launch, stop = stopped_first(start, started)
    return R.remote_task(2, "resolve", launch, status, sleep, clock, life=lambda: "same", dead_s=3600, labels=labels, stop=stop), started
assert task(RED) == ("RESULT: DONE u", [0, 600]), task(RED)
assert task(RED, silent=9)[0].startswith("RESULT: STUCK") and len(task(RED, silent=9)[1]) == 2, "one restart, never a loop"
assert task([])[0].startswith("RESULT: STUCK cloud resolve silent for 60 min"), task([])

with patch.object(R, "FileLock") as file_lock, patch.object(R, "pending_answer", return_value=False):
    file_lock.return_value.held_by_other.return_value = False
    refuse = R.stall_refuse_bulk([running, mk(2, *RED), mk(3)], {}, [])
    assert not refuse(2) and refuse(3), "the stall probe should agree with the scheduler"

print("ok #5576 main red")
