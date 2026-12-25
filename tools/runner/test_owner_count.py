"""#5487 the daily count of owner asks and owner steps, with one alarm a day above the limit. Run: python3 tools/runner/test_owner_count.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import calendar
from pathlib import Path
import owner_count as C

f = Path(tempfile.mkdtemp()) / "c.json"; sent = []
T = calendar.timegm((2026, 12, 23, 8, 0, 0))
note = lambda kind, key, now=T: C.note(kind, key, now=now, path=f, limit=3, alarm=lambda day, text: sent.append((day, text)))
assert note("question", "a") == 1 and note("merge-ok", "b") == 2 and note("step", "c") == 3 and not sent, "at the limit: no alarm"
assert note("step", "c") == 3, "the same ask counts once"
assert note("step", "d") == 4 and len(sent) == 1, sent
assert sent[0][0] == "2026-12-23" and "4" in sent[0][1] and "limit 3" in sent[0][1] and "2 step" in sent[0][1], sent
assert note("step", "e") == 5 and len(sent) == 1, "one alarm a day"
assert note("step", "c", T + 86400) == 0, "an ask counted on an earlier day is not a new ask"
assert note("step", "z", T + 86400) == 1
rep = C.report(now=T + 86400, path=f, limit=3)
assert "2026-12-23: 5 (1 merge-ok, 1 question, 3 step) OVER LIMIT 3" in rep and "2026-12-24: 1 (1 step)" in rep, rep
# never raises: a state folder that cannot be written
assert C.note("step", "x", now=T, path=Path(__file__) / "no" / "c.json", limit=3) == 0
# #5654: the alarm never falls back to a push to the owner
import alerts
pushed = []
for rule in ("OWNER-ASKS-HIGH",):
    alerts._raise_alarm(rule, "d", "OWNER ASKS: 9 today", now=T, path=Path(tempfile.mkdtemp()) / "a.json", orch_state="dead", health={}, tell=lambda t: 1,
                        inspector=lambda t: 0, push=lambda *a: pushed.append(a), inspector_state="dead", refresh_runs=tempfile.mkdtemp())
assert rule in alerts.NO_PUSH and not pushed, pushed
print("test_owner_count: ok")
