#!/usr/bin/env python3
"""#2658 D1 rows-read budget: every watchdog/health tick step has a rows-read-per-hour budget in tools/runner/d1_budget.json.
(1) the budget lives in that one file; (2) a step that reads more rows per hour than its budget fails (fixture, no live call);
(3) a step in the watchdog tick with no budget entry fails; (4) game_health_tick passes its budget.
Run: python3 tools/runner/test_d1_budget.py"""
import json, os, re, sys, tempfile
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="d1b-"); os.environ["OREN_TEST"] = "1"
os.environ["OREN_HOME"] = os.environ["RUNNER_RUNS"]; os.environ["PRIVATE_NAMES_FILE"] = os.path.join(os.environ["RUNNER_RUNS"], "none.txt"); os.environ["PRIVATE_NAMES"] = "Zzkidname"   # #3397: console_now scrubs with SC, which needs a dummy name list (like test_console_now.py)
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
        h = tempfile.mkdtemp()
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

def test_all_writers_fit_the_daily_write_limit():                     # #5818
    """The sum of every writer, the voice clip move (#5789) included, leaves room for the family saves; the caps in the budget are the caps in the code."""
    import journal_view as JV, owner_todo as OT
    W = json.loads((HERE / "d1_budget.json").read_text(encoding="utf-8"))["writes"]; P = W["per_day"]; root = HERE.parents[1]
    total = sum(v["times"] * v["rows"] for v in P.values())
    assert W["limit"] == 100_000 and W["family_room"] >= 15_000 and total <= W["limit"] - W["family_room"], total
    purge = int(re.search(r"CON_EVT_PURGE=(\d+)", (root / "tools/console/console_part.js").read_text(encoding="utf-8"))[1])
    # #6167 a push is a row (+1 index entry with a problem): at most one row per event of the day in, and as many out; the old one-per-event rows go on being dropped
    assert P["console_diary"] ["times"] == 2 * JV.EVENTS_DAY and P["console_diary"]["rows"] == 2
    assert P["console_diary_old"]["times"] == purge and P["console_diary_old"]["rows"] == 7
    gap = int(re.search(r"GH_GAP_MS=(\d+)", (root / "tools/console/ghhook_part.js").read_text(encoding="utf-8"))[1])
    assert P["console_gh_webhook"]["times"] == 86_400_000 // gap
    assert 86400 // OT.WAITS_WHEN_S <= P["console_waits"]["times"]
    mk = root / "oren2/cf/tools/make_worker.py"      # game-tree-ok: read only when the game is here
    m = re.search(r"MOVE_DAY=(\d+)", mk.read_text(encoding="utf-8")) if mk.exists() else None      # MOVE_DAY is there once #5789 is in
    assert m is None or int(m[1]) <= P["voice_move"]["times"], "the voice move writes more a day than the budget has for it"

def test_diary_rows_per_event_and_the_server_counter():              # #5998
    """The live reading of the rows one event costs is written with its date and method, and the writes of the server's own day counter are a writer of the sum."""
    B = json.loads((HERE / "d1_budget.json").read_text(encoding="utf-8"))
    live = B["events"]["measured_rows_per_event"]["live"]
    assert live["rows"] == 7.0 and live["date"] == "2026-12-25" and "INSERT events" in live["method"], live
    day = B["writes"]["per_day"]["console_diary_day"]
    assert day["rows"] == 1 and day["times"] >= 1, day                 # one row, no index: the day's start and one write per purge request
    mig = (HERE.parents[0] / "console/migrations/0024_events_day.sql").read_text(encoding="utf-8")
    assert "con_events_day(id INTEGER PRIMARY KEY," in mig and "INDEX" not in mig.split("CREATE TABLE")[1], mig

def test_missing_entry_fails():                                       # (3) the check itself
    try: over_budget("brand_new_tick", 0)
    except AssertionError: return
    raise AssertionError("a step without a budget entry must fail")

def test_over_budget_fails_and_game_health_passes():                  # (2) (4)
    assert not over_budget("game_health_tick", rows_per_hour_game_health())          # hourly gate, 24 h window
    assert over_budget("game_health_tick", rows_per_hour_game_health(step_s=300))     # the old 5-min tick (#2623) breaches the budget
    assert over_budget("game_health_tick", rows_per_hour_game_health(window_ms=10**13))   # reads the whole log (the other half of the #2623 cause) breaches it

def test_console_now_reads_and_writes_inside_its_budget():            # #3397
    """The state push goes on change (at most once a minute) and at least every 5 min; the command pull reads at most 20 queued rows about once a minute (#6244). Fake API counts both."""
    import console_now as CN
    seen = {"read": 0, "push": 0}
    def http(method, url, key, body=None):
        p = url.split("/api/console/")[1]
        if p == "state": seen["push"] += 1; return 200, {"ok": True}
        if p.startswith("cmds"):
            rows = [{"id": i, "cmd": "noop", "status": "queued", "created_at": 1} for i in range(20)]     # the worst case: the page's full 20 queued rows on every pull
            seen["read"] += len(rows); return 200, {"cmds": rows}
        return 200, {"ok": True}
    class Ctl:
        frozen = False
    board = {"tiles": [{"key": "needs_you", "value": 0, "why": "w", "unknown": False, "at": 1}], "counts": {"working": 1, "allowed": 2, "can_start": 3}}
    for change in (True, False):
        seen.update(read=0, push=0)
        CN.STATE = Path(os.environ["RUNNER_RUNS"]) / f"console_now_{change}.json"
        for i in range(180):                                        # The 20 s fast passes give 60 command pulls an hour.
            b = json.loads(json.dumps(board)); b["tiles"][0]["why"] = f"w{i}" if change else "w"
            assert CN.tick(now=1_800_000_000 + i * 20, c={"url": "https://x.test", "push_key": "p", "read_key": "r"}, http=http, model_fn=lambda: {}, board_fn=lambda t, b=b: b, gov_fn=lambda: "", repo="o/x", ctl=Ctl()) is False
        assert seen["read"] == 60 * 20 <= BUDGET["console_now_tick"], (seen, BUDGET["console_now_tick"])   # #6244: 1200 command rows an hour
        assert seen["push"] == (60 if change else 12), seen
    assert BUDGET["console_now_tick"] > 0, "the step is measured now, no longer declared as 0"

if __name__ == "__main__":
    for n, f in list(globals().items()):
        if n.startswith("test_"): f(); print("ok", n)
