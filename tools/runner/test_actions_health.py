# #2856: alarm when GitHub Actions makes no check suite / startup_failure; the runner names that reason. python3 tools/runner/test_actions_health.py
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import sys, json
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.argv.append("--dry-run")
import actions_health as A
import runner as R

T = 1_800_000_000.0
pr = lambda n, age, sha="s": {"number": n, "head": {"sha": sha}, "updated_at": None, "_push_at": T - age}
# 1) head with no actions suite: quiet before 15 min, an alarm after
assert A.missing_suites([pr(1, 600)], lambda sha: False, T) == []
assert A.missing_suites([pr(1, 901)], lambda sha: False, T) == [1]
assert A.missing_suites([pr(1, 901)], lambda sha: True, T) == []                      # has a suite: fine
# 2) startup_failure run
runs = [{"id": 1, "name": "tests", "conclusion": "success"}, {"id": 2, "name": "disarm-stale", "conclusion": "startup_failure"}]
assert A.startup_failures(runs) == [[2, "disarm-stale"]]
assert A.startup_failures([]) == []
# 3) alarm text says nothing can merge; healthy -> no text
t = A.alarm_text([1, 2], [[5, "merge"]])
assert "nothing can merge" in t and "#1" in t and "startup_failure" in t and "merge x1" in t, t
# 3b) #3177: only a workflow fails to start while others ran green -> names it, no "nothing can merge"
assert A.others_ran_ok(runs) and not A.others_ran_ok([runs[1]])
t = A.alarm_text([], A.startup_failures(runs), True)
assert "disarm-stale x1" in t and "nothing can merge" not in t and "other workflows run fine" in t, t
assert "nothing can merge" in A.alarm_text([], A.startup_failures(runs), False)       # nothing else ran green: still the big alarm
assert "nothing can merge" in A.alarm_text([3], A.startup_failures(runs), True)       # a PR head with no suite and a startup_failure: still the big alarm
assert A.alarm_text([], []) == ""
# 4) state file + runner reason for a waiting PR (verdict none)
A.write_state([7], [], T, R.RUNS)
why = A.wait_reason("none", T + 60, R.RUNS)
assert "GitHub Actions" in why and "#7" in why, why
assert A.wait_reason("pending", T + 60, R.RUNS) == ""                                 # only for "no checks"
A.write_state([], [], T, R.RUNS); assert A.wait_reason("none", T + 60, R.RUNS) == ""
assert A.wait_reason("none", T + 99999, R.RUNS) == ""                                 # stale state is not used
# 5) read(): a conflicted PR (mergeable_state dirty) is not reported, a clean one with no suite is
import datetime
old = datetime.datetime.fromtimestamp(T - 3600, datetime.timezone.utc).isoformat()
def fake(path):
    if path.startswith("pulls?"): return [{"number": 1, "head": {"sha": "a"}}, {"number": 2, "head": {"sha": "b"}}, {"number": 3, "head": {"sha": "c"}}]
    if path == "pulls/1": return {"mergeable_state": "dirty", "mergeable": False}
    if path == "pulls/2": return {"mergeable_state": "clean", "mergeable": True}
    if path == "pulls/3": return {"mergeable_state": "unknown", "mergeable": None}
    if path.startswith("commits/") and "check-suites" in path: return {"check_suites": []}
    if path.startswith("commits/"): return {"commit": {"committer": {"date": old}}}
    if path.startswith("actions/runs"): return {"workflow_runs": []}
ns, sf, ok = A.read(T, fake); assert ns == [2, 3] and sf == [] and ok is False, (ns, sf)
# 6) an old commit pushed just now (PR updated_at is recent) is not an alarm yet: push time = the later of commit date and updated_at
fresh = datetime.datetime.fromtimestamp(T - 60, datetime.timezone.utc).isoformat()
def fake2(path):
    if path.startswith("pulls?"): return [{"number": 4, "head": {"sha": "d"}}]
    if path == "pulls/4": return {"mergeable_state": "clean", "mergeable": True, "updated_at": fresh}
    return fake(path)
ns, sf, ok = A.read(T, fake2); assert ns == [], ns
# 7) #3590: a timed-out gh read (get returns None) is "unknown", never "no check suite"
def fake_t(bad):
    def f(path):
        if any(b in path for b in bad): return None
        return fake(path)
    return f
def fake_suite(path):                                                                   # PR 2: clean, suite read answers; PR 3 (head c): suite read times out
    if path.startswith("pulls?"): return [{"number": 2, "head": {"sha": "b"}}, {"number": 3, "head": {"sha": "c"}}]
    if path.startswith("commits/c/check-suites"): return None
    return fake(path)
assert A.read(T, fake_t(["check-suites"]))[0] == [], "all suite reads timed out: nothing is 'no suite'"
assert A.alarm_text(*A.read(T, fake_t(["check-suites"]))) == "", "#3902: end to end, timed-out suite reads raise no alarm"
assert A.read(T, fake_suite)[0] == [2], A.read(T, fake_suite)                          # mix: only the truly empty one
assert A.read(T, fake_t(["pulls/2", "pulls/3"]))[0] == [], "pull read failed: left out"
assert A.read(T, (lambda p: None if (p.startswith("commits/") and "check-suites" not in p) else fake(p)))[0] == [], "commit read failed: left out"
assert A.missing_suites([pr(1, 901)], lambda sha: None, T) == []                       # has_suite unknown -> not listed
assert A.read(T, fake)[0] == [2, 3]                                                    # successful empty read: alarm as before
# 8) #4232: one head with no suite while other runs started recently: own line (PR, head, action), not "not running checks"
live = [{"id": 1, "name": "tests", "conclusion": None}]
assert A.any_started(live) and not A.any_started([]) and not A.any_started([runs[1]])
t = A.alarm_text([4056], [], False, True, {"4056": "bb4e63ef0000"})
assert "#4056" in t and "bb4e63ef" in t and "Re-trigger" in t and "not running checks" not in t and "nothing can merge" not in t, t
t = A.alarm_text([4056], [], False, False, {"4056": "bb4e63ef0000"})
assert "not running checks" in t, t                                                    # no run started anywhere: the big alarm
def fake3(path):
    if path.startswith("actions/runs"): return {"workflow_runs": [{"id": 9, "name": "tests", "conclusion": None, "created_at": datetime.datetime.fromtimestamp(T - 60, datetime.timezone.utc).isoformat()}]}
    return fake(path)
r = A.read_full(T, fake3); assert r["no_suite"] == [2, 3] and r["started"] is True and r["heads"] == {"2": "b", "3": "c"}, r
assert A.read_full(T, fake)["started"] is False
# 9) the runner's CI wait still sees the head as having no suite
A.write_state([2], [], T, R.RUNS, False, True, {"2": "bb4e63ef"})
why = A.wait_reason("none", T + 60, R.RUNS); assert "#2" in why and "bb4e63ef" in why, why
assert A.read(T, fake3)[0] == [2, 3]
# 10) #4232: once per head: same (PR, head) twice = one alarm, a new head alarms again
told = set()
assert A.new_heads([5], {"5": "aaa"}, told) == [5]
assert A.new_heads([5], {"5": "aaa"}, told) == [], "same head: silent"
assert A.new_heads([5], {"5": "bbb"}, told) == [5], "new head: alarm again"
assert A.new_heads([5, 6], {"5": "bbb", "6": "ccc"}, told) == [6]
assert "those heads" in A.head_text([1, 2], {}) and "that head" in A.head_text([1], {})
print("ok")

# The watchdog's bulk PR read supplies fresh merge state. Only the immutable
# head commit date is reused, and a suite appearing on that head is seen.
reads = []
state = {"sha": "first", "mergeable": "MERGEABLE", "suite": False}
dates = {}


def live_prs():
    return [{"number": 123, "headRefOid": state["sha"], "mergeable": state["mergeable"],
             "updatedAt": "2023-01-01T00:00:00Z"}]


def read_api(path):
    reads.append(path)
    if path.endswith("/check-suites"):
        return {"check_suites": [{"app": {"slug": "github-actions"}}] if state["suite"] else []}
    if path.startswith("commits/"):
        return {"commit": {"committer": {"date": "2023-01-01T00:00:00Z"}}}
    return {}


def scan():
    return A.read_full(T, read_api, open_prs=live_prs, commit_dates=dates)["no_suite"]


assert scan() == [123]
reads.clear()
state["suite"] = True
assert scan() == []
assert reads == ["actions/runs?per_page=20", "commits/first/check-suites"], reads
reads.clear()
state["mergeable"] = "CONFLICTING"
assert scan() == [] and reads == ["actions/runs?per_page=20"], reads
state.update(sha="second", mergeable="MERGEABLE")
assert scan() == [] and "commits/second" in reads, reads
print("ok #5847 Actions scan reuses commit dates and reads suite and conflicts live")
