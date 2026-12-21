"""#4870 round 3 (owner files): owner_task.end() keeps a keep-open worker's tab; a queued notice skipped for age logs one line, once.
Run: python3 tools/runner/test_4870_round3_owner.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
import owner_task as O, owner_todo as T

# ---- fp:8ea9cc04: end() (the runner's DONE path) never closes the tab of a worker the owner marked keep-open; the end log line is still written ----
closed, lg = [], os.path.join(tempfile.mkdtemp(), "e.log")
out = O.end(9101, "DONE https://x/pull/7", "#7", "local", "dummy", "2026-12-20 10:00", ["owner-now", O.KEEP_LABEL], ".", close=lambda c: closed.append(c) or 0,
            finish=lambda *a: "merged", now="2026-12-20 11:00", logpath=lg)
assert out == "merged" and closed == [], ("a keep-open worker's tab stays", closed)
assert [r["outcome"] for r in O.parse_log(open(lg).read())] == ["merged"]
O.end(9102, "DONE https://x/pull/8", "#8", "local", "dummy", "2026-12-20 10:00", ["owner-now"], ".", close=lambda c: closed.append(c) or 0,
      finish=lambda *a: "merged", now="2026-12-20 11:00", logpath=lg)
assert closed and closed[0][-1] == "owner-task-9102", "without keep-open the tab is closed as before"
print("ok end() keeps a keep-open worker's tab")

# ---- fp:e0f3558e: a queued notice older than NOTICE_SEED_DAYS is not posted, and ONE log line says so (not every tick) ----
seed = Path(tempfile.mkdtemp(prefix="nseed-")) / "s.json"; T.NOTICE_SEED = seed
seed.write_text(json.dumps([{"project": "infra", "issue": 4073, "text_he": "הודעה ישנה", "date": "2026-10-01"}]), encoding="utf-8")
now = datetime(2026, 11, 29, 20, 5, tzinfo=ZoneInfo("Asia/Jerusalem")).timestamp()
logged, posted = [], []
T.log, T.post_notice = logged.append, lambda c, p: posted.append(p) or True
st = {}
assert T.post_notice_seed({}, st, now) is False and T.post_notice_seed({}, st, now + 60) is False
assert not posted, "an old entry is never posted"
assert len(logged) == 1 and "#4073" in logged[0] and "14" in logged[0], logged
print("ok an old queued notice logs one line")
