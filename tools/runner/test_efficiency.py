"""#2054: the daily EFFICIENCY line (tokens per merged issue batch vs single, reviews bounced by the pre-check, rounds per merge Sonnet-first vs Opus-first).
Run: python3 tools/runner/test_efficiency.py"""
import os, sys
os.environ["OREN_TEST"] = "1"
import efficiency as E

def run(i, ev, ts, tok=0, **k): return {"ts": ts, "issue": i, "event": ev, "role": "worker", "input": tok, "output": 0, "cache_read": 0, **k}
EV = [
    {"ts": 1, "issue": 1, "event": "start", "batch": True},
    run(1, "worker_done", 2, 90000), run(1, "review_pass", 3, 10000, review_model="opus"), {"ts": 4, "issue": 1, "event": "merged"},
    {"ts": 1, "issue": 2, "event": "start"}, run(2, "worker_done", 2, 20000),
    run(2, "review_fix", 3, 0, review_model="sonnet"), run(2, "fix_done", 4, 10000),
    run(2, "review_pass", 5, 0, review_model="sonnet"), {"ts": 6, "issue": 2, "event": "merged"},
    {"ts": 1, "issue": 3, "event": "start"}, run(3, "worker_done", 2, 10000),
    run(3, "review_pass", 3, 0, review_model="opus"), {"ts": 4, "issue": 3, "event": "merged"},
    {"ts": 3, "issue": 4, "event": "precheck_fix"}, {"ts": 3, "issue": 5, "event": "precheck_fix"},
    {"ts": 0, "issue": 9, "event": "merged"},      # before the window: ignored
]
got = E.line(EV, since=1)
assert got.startswith("EFFICIENCY: "), got
assert "batch 100k tokens per merged issue (1)" in got, got
assert "single 20k tokens per merged issue (2)" in got, got
assert "precheck bounced 2 reviews" in got, got
assert "rounds per merge sonnet-first 2.0 (1), opus-first 1.0 (2)" in got, got
none = E.line([], since=0)
assert none.startswith("EFFICIENCY: none") and "no merged issues" in none, none
# an issue without token data is left out of the token average, not counted as zero
assert "single no data" in E.line([{"ts": 1, "issue": 7, "event": "merged"}], since=0)
print("test_efficiency: ok")
