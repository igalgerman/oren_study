#!/usr/bin/env python3
"""#2658 D1 rows-read budget: every watchdog/health tick step has a rows-read-per-hour budget in tools/runner/d1_budget.json.
(1) the budget lives in that one file; (2) a step that reads more rows per hour than its budget fails (fixture, no live call);
(3) a step in the watchdog tick with no budget entry fails; (4) game_health_tick passes its budget.
Run: python3 tools/runner/test_d1_budget.py"""
import json, os, re, sys, tempfile
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="d1b-"); os.environ["OREN_TEST"] = "1"
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import game_health_tick as T

BUDGET = json.loads((HERE / "d1_budget.json").read_text(encoding="utf-8"))["steps"]   # (1) one place

def steps_in_watchdog():
    src = (HERE / "watchdog.py").read_text(encoding="utf-8")
    body = src[src.index("def main():"):]
    return set(re.findall(r'\bstep\("([a-z_0-9]+)"', body)) | set(re.findall(r'\("([a-z_0-9]+_tick)", ', body))

RATE_PER_MS = 20000 / (24 * 3600 * 1000)   # fixture: the log grows by 20000 events per day, so a 24 h window holds 20000 rows

def rows_per_hour_game_health(step_s=None, window_ms=None):
    """Rows the tick pulls from the events endpoint (what D1 counts): the fake serves rate x the asked from..to window, a page of q["n"] at a time,
    so a wider window or a more frequent tick both show. Scaled to one hour by the tick gate."""
    served = [0]; left = {}
    def get(q):
        total = left.setdefault("n", int(RATE_PER_MS * (q["to"] - q["from"])))
        k = min(q["n"], total); left["n"] = total - k; served[0] += k
        return {"ev": [], "next": "c" if left["n"] > 0 else None}
    if window_ms is not None: T.WINDOW_MS, old = window_ms, T.WINDOW_MS
    else: old = T.WINDOW_MS
    try:
        with tempfile.TemporaryDirectory() as h:
            T.tick(now=1_700_000_000, force=True, home=h, get=get, put=lambda *a, **k: 200, uni={}, site={}, s5=None)
    finally: T.WINDOW_MS = old
    return served[0] * (3600 / (step_s or T.STEP_S))

def over_budget(step, rows_per_hour):
    assert step in BUDGET, f"step {step} has no entry in tools/runner/d1_budget.json"
    return rows_per_hour > BUDGET[step]

def test_every_step_has_a_budget():                                   # (3)
    missing = sorted(s for s in steps_in_watchdog() if s not in BUDGET)
    assert not missing, f"watchdog steps with no D1 rows-read budget (add them to d1_budget.json): {missing}"
    assert all(isinstance(v, int) and v >= 0 for v in BUDGET.values())

def test_missing_entry_fails():                                       # (3) the check itself
    try: over_budget("brand_new_tick", 0)
    except AssertionError: return
    raise AssertionError("a step without a budget entry must fail")

def test_over_budget_fails_and_game_health_passes():                  # (2) (4)
    assert not over_budget("game_health_tick", rows_per_hour_game_health())          # hourly gate, 24 h window
    assert over_budget("game_health_tick", rows_per_hour_game_health(step_s=300))     # the old 5-min tick (#2623) breaches the budget
    assert over_budget("game_health_tick", rows_per_hour_game_health(window_ms=10**13))   # reads the whole log (the other half of the #2623 cause) breaches it

if __name__ == "__main__":
    for n, f in list(globals().items()):
        if n.startswith("test_"): f(); print("ok", n)
