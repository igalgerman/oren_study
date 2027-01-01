# #6848: a draft PR held until its task's 'Due:' time raises no 'has not moved' alarm. python3 tools/runner/test_6848_held_draft.py
import os, sys, tempfile
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import calendar, json, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import watchdog as W

NOW = calendar.timegm((2026, 12, 31, 12, 0, 0))
OLD = "2026-12-31T08:00:00Z"                                                   # 4 h quiet


def due(t):
    return "Due: " + time.strftime("%Y-%m-%d %H:%M", time.localtime(t))       # the line due.due_of reads (local time)


def task(n, body):
    return {"number": n, "labels": [], "title": f"task {n}", "body": body, "createdAt": OLD, "updatedAt": OLD}


def pr(n, body, head, draft=True):
    return {"number": n, "title": f"pr {n}", "updatedAt": OLD, "headRefName": head, "headRefOid": "a" * 40, "body": body, "isDraft": draft}


def quiet(issues, prs, now=NOW):
    return [k for k, _ in W.idle_alarms(issues, prs, now, None, 3) if k.startswith("pr")]


HELD = task(6570, "Held.\n" + due(NOW + 3600))
FIXES = pr(6736, "Fixes #6570", "claude/github-issue-6570-abc")                # the PR 6736 shape
REFS = pr(6737, "Refs #6513", "lane/6513")                                     # the PR 6737 shape
HELD2 = task(6513, due(NOW + 3600))

# 1 + 5: a held draft is quiet, for both shapes
assert quiet([HELD, HELD2], [FIXES, REFS]) == [], quiet([HELD, HELD2], [FIXES, REFS])
# 2: after the time passed the same drafts alarm again
assert quiet([HELD, HELD2], [FIXES, REFS], NOW + 3601) == ["pr6736", "pr6737"]
# 3: not a draft: alarms as before
assert quiet([HELD, HELD2], [pr(6736, "Fixes #6570", "x", draft=False), pr(6737, "Refs #6513", "lane/6513", draft=False)]) == ["pr6736", "pr6737"]
# 4: no Due line, a bad date, task not among the open ones
assert quiet([task(6570, "no reminder")], [FIXES]) == ["pr6736"]
assert quiet([task(6570, "Due: 2027-13-45 10:00")], [FIXES]) == ["pr6736"]
assert quiet([HELD2], [FIXES]) == ["pr6736"]
assert quiet([HELD], [pr(6800, "text", "some-branch")]) == ["pr6800"]


# 6: the real read path: gh gives only the fields asked for, as the real one does
def fake_gh(*a):
    want = a[a.index("--json") + 1].split(",")
    rows = {("issue", "list"): [HELD, HELD2], ("pr", "list"): [FIXES, REFS]}.get(a[:2])
    if rows is None: return 1, "unexpected call"
    return 0, json.dumps([{k: r[k] for k in want if k in r} for r in rows])


W.R.gh = fake_gh
W.OQ.open_list = lambda: []
import remote
remote.cloud = lambda now=None: []
alarms = W.alarms_once(NOW)
assert alarms is not None
assert [k for k, _ in alarms if k.startswith("pr")] == [], alarms
print("ok test_6848_held_draft")
