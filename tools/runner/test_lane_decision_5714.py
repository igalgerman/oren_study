"""Owner orders and budget pace through the runner's governor pass."""
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

os.environ["OREN_TEST"] = "1"
runs = Path(tempfile.mkdtemp())
os.environ["RUNNER_RUNS"] = str(runs)
import gov_rules
import runner
import watchdog

NOW = 1_800_000_000
runner.DRY = False
runner.CFG.update(auto_lanes=True, budget_zero=False)

def sample(at, week):
    iso = lambda t: datetime.fromtimestamp(t, timezone.utc).isoformat()
    (runs / "usage.json").write_text(json.dumps({
        "at": iso(at), "week_pct": week, "week_reset": iso(NOW + 72 * 3600),
    }), encoding="utf-8")

def order(at, count):
    (runs / "override.json").write_text(
        json.dumps(runner.override_make(str(count), at, 3600)), encoding="utf-8")

def decision(at, week):
    sample(at, week)
    out = runner.governor_pass(0, now=at, ready=30)
    assert "\n" not in runner.decision_line(out)
    return out

order(NOW, 2)
first = decision(NOW, 5)
assert first["lanes"] == 2 and "owner order" in runner.decision_line(first), first
held = decision(NOW + 1799, 90)
assert held["lanes"] == 2 and "30-minute hold" in runner.decision_line(held), held
budget = decision(NOW + 1800, 90)
assert budget["lanes"] == 1 and "budget pace" in runner.decision_line(budget), budget
order(NOW + 1801, 3)
sample(NOW + 1801, 5)
new = watchdog.refresh_governor([], NOW + 1801)
assert new and new["lanes"] == 3, new

rules = gov_rules.load(runs)
for kind, n in (("cap", 1), ("boost", 20)):      # #6592 no longer addable; a record written before it is still ignored
    rules["rules"].append({"id": rules["next"], "kind": kind, "lanes": n, "start": NOW, "end": NOW + 3 * 3600, "reason": "agent", "by": gov_rules.GOVERNOR})
    rules["next"] += 1
gov_rules.save(rules, runs)
(runs / "gap_check.json").write_text(json.dumps({
    "mode": "EXPLAINED", "request": 1, "at": NOW + 3601,
}), encoding="utf-8")
(runs / "ci_signals.json").write_text(json.dumps({"waiting": 30, "at": NOW + 3601}))
during_order = decision(NOW + 3601, 5)
assert during_order["lanes"] == 3 and during_order["ci_gate"]["warning"], during_order
assert decision(NOW + 5400, 5)["lanes"] == 3
assert decision(NOW + 5401, 5)["lanes"] > 3

issues = [
    {"number": 7, "labels": ["blocked"], "body": "Blocked by: #9"},
    {"number": 8, "labels": ["blocked"]},
    {"number": 9, "labels": []},
    {"number": 10, "labels": ["auto-wait", "blocked"], "body": "Waits for #9: same file tools/runner/runner.py (auto)"},
    {"number": 11, "labels": ["ready-for-agent"]},
]
prs = [{"number": 12, "headRefName": "lane/11", "updatedAt": "2027-01-15T07:59:00Z"}]
alarms = watchdog.idle_alarms(issues, prs, NOW, None, 4, held={"pr_wait": [11]})
assert alarms == [("blocked", "4 blocked tasks (1 blocked by task, 1 no named reason, 1 same file, 1 waiting PR)"
                  " | #8 no named reason, #7 behind #9, #10 behind #9: same file tools/runner/runner.py, #11 waiting for PR #12")], alarms

more = [{"number": n, "labels": ["blocked"]} for n in range(20, 25)]
line = watchdog.blocked_task_line(issues + more, prs, held={"pr_wait": [11]})
assert line.startswith("9 blocked tasks") and "6 no named reason" in line
assert line.endswith("| #8 no named reason, #20 no named reason, #21 no named reason, #22 no named reason, #23 no named reason, and 4 more"), line
# more than five blocked tasks: the one with no named reason has the highest number and is still shown, first
many = [{"number": n, "labels": ["blocked"], "body": "Blocked by: #1"} for n in range(2, 9)]
line = watchdog.blocked_task_line([{"number": 1, "labels": []}, *many, {"number": 50, "labels": ["blocked"]}])
assert line.endswith("| #50 no named reason, #2 behind #1, #3 behind #1, #4 behind #1, #5 behind #1, and 3 more"), line

assert watchdog.free_lane_since(runs, True, NOW) == NOW
assert watchdog.free_lane_since(runs, True, NOW + 1200) == NOW
assert watchdog.free_lane_since(runs, False, NOW + 1300) is None
assert watchdog.free_lane_since(runs, True, NOW + 1400) == NOW + 1400
print("ok #5714 governor pass and blocked task alarm")
