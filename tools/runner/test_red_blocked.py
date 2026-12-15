"""#3492 (added Acceptance): a task that already has an open PR with red checks or a conflict gets its fix / resolve run even when its `Blocked by` issue is
still open. A task with no such PR keeps waiting. Run: python3 tools/runner/test_red_blocked.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import sys
sys.argv.append("--dry-run")
import runner as R
R.FACTORY_MAX = 100

def iss(n, *labels, body=""): return {"number": n, "labels": ["ready-for-agent", "pack", *labels], "body": "## Acceptance\n- [ ] a\n" + body, "createdAt": "2026-12-01T00:00:00Z", "title": f"t{n}"}
H = "a" * 40
base = {"pr": 7, "sha": H, "verdict": "VERDICT: PASS", "review": "", "test": "", "lane": None}

# (1) the rule: an open PR (not a draft) with red checks or a conflict is due; green / pending / no PR is not
assert R.fix_due({**base, "mergeable": "MERGEABLE", "ci_red": ["tools"]}) is True
assert R.fix_due({**base, "mergeable": "CONFLICTING", "ci_red": []}) is True
assert R.fix_due({**base, "mergeable": "MERGEABLE", "ci_red": []}) is False
assert R.fix_due(None) is False and R.fix_due({"pr": None}) is False

# (2) ready_issues / select: the blocked task starts only when `due` says so
R.blocker_open = lambda m: True
blocker, task, plain = iss(10, "in-progress"), iss(11, body="Blocked by: #10"), iss(12, body="Blocked by: #10")
backlog = [blocker, task, plain]
assert [i["number"] for i in R.ready_issues(backlog)] == [], "default: both wait"
due = lambda n: n == 11
assert [i["number"] for i in R.ready_issues(backlog, due=due)] == [11]
got = R.select(backlog, 3, open_nums=R.pending_nums(backlog), due=due)
assert [c["number"] for c in got] == [11], [c["number"] for c in got]

# (3) the pass: pass_choice with a lookup picks the blocked task whose PR is red, never the one with a green PR or none
infos = {11: {**base, "mergeable": "MERGEABLE", "ci_red": ["tools"]}, 12: {**base, "pr": 8, "mergeable": "MERGEABLE", "ci_red": []}}
GV = {"lanes": 3, "stop": False}
pc = R.pass_choice(backlog, 0, 3, GV, 0, lambda n: False, where=lambda n: "remote", off=lambda n: False, due=R.fix_due_lookup(lambda n: infos.get(n)))
assert [c["number"] for c, _ in pc] == [11], pc
# no lookup / unreadable lookup (None) = the old rule
assert R.pass_choice(backlog, 0, 3, GV, 0, lambda n: False, where=lambda n: "remote", off=lambda n: False) == []
def boom(n): raise RuntimeError("gh down")
assert R.pass_choice(backlog, 0, 3, GV, 0, lambda n: False, where=lambda n: "remote", off=lambda n: False, due=R.fix_due_lookup(boom)) == []
# the lookup is only asked for issues that wait for an open blocker (not for free ones), once each
asked = []
R.fix_due_lookup(lambda n: asked.append(n))  # build only
d = R.fix_due_lookup(lambda n: asked.append(n) or None); d(11); d(11)
assert asked == [11], asked

# (4) the start guard lets such a task through: it has an open PR (the existing rule, kept)
R.find_pr = lambda n: 7; R.set_labels = lambda *a, **k: None; R.log_line = lambda t: None
assert R.start_waits(task) == ""
print("ok red_blocked")

# (5) #4209: due checks must stay cheap. has_pr = the already-read open-PR list: no open PR = no per-issue lookup at all
asked = []
blocked = [iss(100 + k, body="Blocked by: #10") for k in range(60)]
d = R.fix_due_lookup(lambda n: asked.append(n) or None, has_pr=lambda n: False)
assert [i["number"] for i in R.ready_issues([blocker] + blocked, due=d)] == [] and asked == [], asked
# a blocked issue whose open PR is red is still picked (#3492 kept)
d = R.fix_due_lookup(lambda n: infos.get(n), has_pr=lambda n: n == 11)
assert [i["number"] for i in R.ready_issues(backlog, due=d)] == [11]
# slow or refused reads: the per-pass cap on calls ends the lookups (False = keeps waiting) and the pass still picks a startable issue
asked = []
def slow(n): asked.append(n); raise SystemExit("refused")
d = R.fix_due_lookup(slow, has_pr=lambda n: True, max_calls=3)
assert [d(100 + k) for k in range(10)] == [False] * 10 and len(asked) == 3, asked
free = iss(500)
pc = R.pass_choice([blocker] + blocked + [free], 0, 3, GV, 0, lambda n: False, where=lambda n: "remote", off=lambda n: False, due=R.fix_due_lookup(slow, has_pr=lambda n: True, max_calls=3))
assert [c["number"] for c, _ in pc] == [500], pc
# the time cap: once max_s seconds went by, no more lookups
t = [0.0]; asked = []
def tick(n): asked.append(n); t[0] += 10; return None
d = R.fix_due_lookup(tick, has_pr=lambda n: True, max_s=25, now=lambda: t[0], max_calls=99)
[d(100 + k) for k in range(10)]
assert len(asked) == 3, asked
print("red_blocked #4209 ok")
