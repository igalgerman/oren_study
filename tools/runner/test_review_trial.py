"""#5615: the one-context review trial is on, and 48 h later ONE comment on #5615 compares tokens per review and the FIX rate from review_log.
Run: python3 tools/runner/test_review_trial.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import tomllib
from pathlib import Path
import review_log as RL, review_trial as T

assert tomllib.loads((Path(T.__file__).parent / "config.toml").read_text(encoding="utf-8"))["review_one_context"] is True, "the trial is on"

H, N = 3600.0, 10_000_000
RUNS = Path(tempfile.mkdtemp(prefix="trial-"))
def rv(ts, pr, verdict, tok=None, kind="review", head=None):
    RL.record(pr, head or f"h{pr}-{ts}", "opus", "medium", kind, verdict, RUNS, now=ts, tokens=tok and {"input": tok, "output": 0, "cache_read": 10})
rv(N - 49 * H, 1, "pass", 999_000)                  # older than the 48 h before: not counted
rv(N - 10 * H, 2, "fix", 100_000)
rv(N - 9 * H, 3, "pass", 300_000, kind="rereview")
rv(N - 8 * H, 4, "approve", 5_000, kind="approver")  # no review
rv(N - 7 * H, 5, "", 5_000)                          # no verdict: not counted
posts = []
def post(n, text): posts.append((n, text)); return True
tick = lambda now, on=True, p=post: T.tick(now, RUNS, {"review_one_context": on}, p)

assert tick(N) is None and not posts, "first sight of the switch: the trial starts, quiet"
rv(N + H, 6, "fix", 50_000)
rv(N + 2 * H, 7, "pass", 70_000)
rv(N + 3 * H, 8, "pass")                             # no TOKENS line: counts for the FIX rate, not for tokens
rv(N + 4 * H, 9, "fix", 60_000)
rv(N + 5 * H, 10, "pass", 1_000, head="old"); RL.carry(10, "old", "new", RUNS)   # the carried copy is no run
assert tick(N + 47 * H) is None and not posts
assert tick(N + 48 * H, p=lambda n, t: False) is None, "a failed post is tried again"
msg = tick(N + 49 * H)
assert posts == [(5615, msg)], posts
assert "before 200000 (2 measured)" in msg and "after 45250 (4 measured)" in msg, msg
assert "before 50% (1 of 2)" in msg and "after 40% (2 of 5)" in msg, msg
assert "REVERT" in msg and "FIX rate dropped" in msg and "tokens" not in msg.split("REVERT")[1].split(".")[0], msg
assert tick(N + 60 * H) is None and len(posts) == 1, "once"

keep = T.verdict({"tok": 200.0, "fix": 0.4}, {"tok": 100.0, "fix": 0.4}); assert keep.startswith("KEEP"), keep
both = T.verdict({"tok": 100.0, "fix": 0.4}, {"tok": 100.0, "fix": 0.3}); assert "REVERT" in both and "tokens" in both and "FIX" in both, both
none = T.verdict({"tok": None, "fix": None}, {"tok": 100.0, "fix": 0.3}); assert "REVERT" in none and "not enough data" in none, none

# switched off before the end: the trial is forgotten, nothing is posted
T.path(RUNS).unlink(); posts.clear()
assert tick(N) is None and tick(N + H, on=False) is None and tick(N + 49 * H) is None and not posts, "a new start after off -> on"

import watchdog as W
src = Path(W.__file__).read_text(encoding="utf-8")
assert '("review_trial_tick", review_trial_tick)' in src and callable(W.review_trial_tick), "the watchdog calls it"
print("ok review trial")
