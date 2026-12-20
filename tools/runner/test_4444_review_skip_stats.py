"""#4444: a skipped review is counted (stat event `review_skip`, report line next to the send-back rate), the report line carries the 7-day escape rate (#4958, test_4958_escapes.py),
and a same-head skip needs an OPUS medium+ PASS (the merge gate reads opus_pass: a Sonnet PASS skip would stall it).
Run: python3 tools/runner/test_4444_review_skip_stats.py"""
import os, tempfile, sys, json
os.environ["RUNNER_RUNS"] = RUNS = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
from pathlib import Path
sys.argv.append("--dry-run")
import review_cut as RC, review_log as RL, causes as CA, runner as R

H1, H2 = "a" * 40, "b" * 40
# 1. same-head skip only on an Opus medium+ PASS
RL.record(1, H1, "sonnet", "medium", "review", "pass", RUNS)
assert RC.skip_same_head(1, H1, RUNS, {}) == "", "a Sonnet PASS is no cover: the merge gate wants an Opus one"
assert RC.skip_head(1, H1, RUNS, {}, lambda: None, "main") == "", "skip_head (the process() review hook) asks for Opus too, not only the approver"
RL.record(2, H1, "opus", "high", "review", "notes", RUNS)
assert RC.skip_same_head(2, H1, RUNS, {}) == "notes"
assert RC.skip_head(2, H1, RUNS, {}, lambda: None, "main") == "same-head"
RL.record(3, H1, "opus", "low", "review", "pass", RUNS)
assert RC.skip_same_head(3, H1, RUNS, {}) == "", "Opus with low effort does not qualify"

# 2. the stat event, written by the one runner helper both skip hooks call (process() review + resolve_round re-review)
seen = []
R.stat = lambda n, lane, ev, **kw: seen.append((n, lane, ev, kw))
R.skip_stat(7, "pack", "same-head")
R.skip_stat(7, "pack", "main-merge", where="rereview")
assert [(s[2], s[3].get("cause")) for s in seen] == [("review_skip", "same-head"), ("review_skip", "main-merge")], seen
# a skip is no verdict: review_pass / review_fix counts (and so the send-back rate) are unchanged by it
assert all(s[2] not in ("review_pass", "review_fix") for s in seen)

# 2b. runner level: BOTH skip hooks of the task run (the review step in the review loop and the re-review in resolve_round) write the event; no skip path stays unlogged
import re, inspect
src = inspect.getsource(R)
for hook in ('skip_model_run(pr, reviewed["sha"], log, git_factory', 'review_cut.skip_same_head(pr, new, RUNS, CFG)'):
    i = src.index(hook); body = src[i:i + 1600]
    assert "skip_stat(n, lane," in body, f"the hook {hook[:30]} must log a review_skip event"
    assert not re.search(r'stat\(n, lane, "review_pass"[^\n]*skipped', body), "a skip is no review_pass"

# 3. the report line: skip count next to the send-back rate; the escape clause only with an esc argument (#4958)
ev = [{"event": "review_fix", "sent": "reviewer"}, {"event": "review_pass"}, {"event": "review_skip", "cause": "same-head"},
      {"event": "review_skip", "cause": "main-merge"}, {"event": "review_skip", "cause": "main-merge"}]
sk = CA.skip_split(ev)
assert sk == {"same-head": 1, "main-merge": 2}, sk
t = CA.sent_text(1, 2, CA.sent_split(ev), skips=sk)
assert t.startswith("sent back 1 of 2 (") and "reviews skipped 3 (same head 1, main merge 2)" in t, t
assert "not measured" not in t and "escapes" not in t, "#4958: no escape clause without an esc argument, and no 'not measured' text"
assert CA.sent_text(11, 14, {"main_red": 2, "own_ci": 3, "reviewer": 4, "conflict": 2}) == "sent back 11 of 14 (main red 2, own CI 3, reviewer points 4, conflict 2)", "no skips argument: the old line"
assert "reviews skipped 0" in CA.sent_text(0, 0, CA.sent_split([]), skips=CA.skip_split([]))
print("OK")
