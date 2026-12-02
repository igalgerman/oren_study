"""#1322 tests for startup.py (caps, over-cap alarm, closed-issue archive, live state). Run: python3 tools/runner/test_startup.py"""
import os, sys, tempfile
os.environ["OREN_TEST"] = "1"
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path
import startup as S

tmp = Path(tempfile.mkdtemp(prefix="startup-test-")); root, runs = tmp / "repo", tmp / "runs"
(runs / "roles").mkdir(parents=True)
for role, files in S.CAPS.items():
    for f, cap in files:
        (root / f).parent.mkdir(parents=True, exist_ok=True); (root / f).write_text("x" * 10, encoding="utf-8")

# every control role has start-up files, each with a cap, defined in this one table
assert set(S.CAPS) == {"orchestrator", "inbox", "inspector", "executor"}
assert all(cap > 0 for files in S.CAPS.values() for _, cap in files)
assert S.over(root, runs) == []
# a file over its cap and a state file over its cap are both reported
(root / "FLOW.md").write_text("x" * 30000, encoding="utf-8"); S.state_path("inspector", runs).write_text("y" * 5000, encoding="utf-8")
o = S.over(root, runs); assert any("FLOW.md" in l for l in o) and any("inspector: inspector-state.md" in l for l in o), o
alarms = []; log = []
oo, _ = S.tick(lambda *a: alarms.append(a), log.append, is_closed=lambda n: False, root=root, runs=runs)
assert len(alarms) == len(o) and all(a[0] == "startup-over-cap" for a in alarms), alarms
assert "FLOW.md" in report_ if (report_ := S.report(root, runs)) else False

# closing an issue archives its note, no model: entries naming only closed issues move, the rest (and issue-less notes) stay
S.state_path("orchestrator", runs).write_text("# state\n- rule: owner decided X\n- #5 old thing\n  detail of 5\n- #6 open thing\n- #5 and #7 mixed\n- #8 closed too\n", encoding="utf-8")
closed = {5, 8}
n = S.archive_role("orchestrator", lambda i: i in closed, runs)
kept = S.state_path("orchestrator", runs).read_text(encoding="utf-8"); arch = S.archive_path("orchestrator", runs).read_text(encoding="utf-8")
assert n == 3 and "#6 open thing" in kept and "rule: owner decided X" in kept and "#5 and #7 mixed" in kept and "#5 old thing" not in kept, kept
assert "#5 old thing" in arch and "detail of 5" in arch and "#8 closed too" in arch and "# state" not in arch, arch
closed.add(7); assert S.archive_role("orchestrator", lambda i: i in closed, runs) == 1   # the mixed one goes once #7 closes
assert S.archive_role("orchestrator", lambda i: True, runs) == 1 and S.archive_role("nobody", lambda i: True, runs) == 0

# live state: a script, no model; a failing source says unknown
import json
def gh(*a):
    if "pulls?" in a[1]: return 0, json.dumps([{"number": 9, "title": "A PR", "draft": True}])
    return 0, json.dumps([{"number": 1, "labels": [{"name": "pack"}]}, {"number": 2, "labels": [{"name": "pack"}], "pull_request": {}}])
(runs / "frozen").write_text("1")
t = S.live_state(gh, runs, "o/r"); assert "FROZEN" in t and "open PRs: 1" in t and "#9 draft A PR" in t and "open issues: 1 (pack 1)" in t, t
t = S.live_state(lambda *a: (1, ""), runs, "o/r"); assert "open PRs: unknown" in t and "open issues: unknown" in t and "governor: unknown" in t, t

# the real repo is within its caps right now
assert S.over() == [], S.over()
print("ok #1322 start-up caps, alarm, archive, live state")
