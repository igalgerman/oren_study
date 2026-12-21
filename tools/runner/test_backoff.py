"""#842: backoff helper, fake clock. Run: python3 tools/runner/test_backoff.py"""
import os, tempfile, time; os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
import sys; sys.argv.append("--dry-run"); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import backoff as B
from pathlib import Path
P = Path(tempfile.mkdtemp()) / "backoff.json"
alerts = []; a = alerts.append
t = 10_000.0
assert B.due("ai", t, P)
waits = []
for _ in range(3):                                   # 3 failures -> waits of 2/4/8 min
    B.failed("ai", t, a, P)
    waits.append((B.load(P)["ai"]["next"] - t) / 60)
    assert not B.due("ai", t + waits[-1] * 60 - 1, P) and B.due("ai", t + waits[-1] * 60, P)
    t += waits[-1] * 60
assert waits == [2, 4, 8], waits
assert len(alerts) == 1 and "ai started failing" in alerts[0], alerts      # exactly one alert
assert B.load(P)["ai"]["next"] and B.lines(t - 1, P) and B.lines(t - 1, P)[0].startswith("backoff: ai next try ")
for _ in range(6): B.failed("ai", t, a, P)
assert B.delay_min(20) == 60 and (B.load(P)["ai"]["next"] - t) / 60 == 60       # capped at 60
assert len(alerts) == 1
assert B.load(P)["ai"]["fails"] == 9 and B.load(P) == B.load(P)                  # state is on disk (survives a restart)
B.ok("ai", t, a, P)                                  # success resets, one recovery alert
assert B.due("ai", t, P) and B.lines(t, P) == [] and len(alerts) == 2 and "recovered" in alerts[1]
B.ok("ai", t, a, P); assert len(alerts) == 2          # a success with no failure: quiet
B.failed("ai", t, a, P); assert (B.load(P)["ai"]["next"] - t) / 60 == 2           # starts again at 2
print("test_backoff: ok")

# wiring: the dashboard prints the line while a job backs off
import dashboard as D
B.failed("ai"); assert any(l.startswith("backoff: ai next try ") for l in B.lines()); B.ok("ai")
assert B.lines() == []

# #1098: quiet mode (gh-cache): nothing unless the failure lasts quiet_min (or backoff reaches 8 min); recovered only after a failing message
Q = Path(tempfile.mkdtemp()) / "backoff.json"; qa = []; q = qa.append; t = 50_000.0
B.failed("gh", t, q, Q, quiet_min=10); t += 120; B.failed("gh", t, q, Q, quiet_min=10); t += 120
B.ok("gh", t, q, Q, quiet_min=10); assert qa == [], qa                          # fail, recover: silent
B.failed("gh", t, q, Q, quiet_min=10); t += 180; B.ok("gh", t, q, Q, quiet_min=10); assert qa == [], qa   # fail, recover: silent
B.failed("gh", t, q, Q, quiet_min=10); t += 120; B.failed("gh", t, q, Q, quiet_min=10); assert qa == []
t += 540; B.failed("gh", t, q, Q, quiet_min=10)                                   # failed > 10 min: ONE message
assert len(qa) == 1 and "failing" in qa[0] and time.strftime("%H:%M", time.localtime(B.load(Q)["gh"]["next"])) in qa[0], qa
assert "2, 4, 8" not in qa[0]                                                     # real next retry, not the list
t += 600; B.failed("gh", t, q, Q, quiet_min=10); assert len(qa) == 1             # no repeat
B.ok("gh", t, q, Q, quiet_min=10); assert len(qa) == 2 and "recovered" in qa[1]
# backoff reaching 8 min also counts
t += 10; B.failed("gh", t, q, Q, quiet_min=10); t += 120; B.failed("gh", t, q, Q, quiet_min=10); assert len(qa) == 2
t += 240; B.failed("gh", t, q, Q, quiet_min=10); assert len(qa) == 3, qa

# both messages go through alerts.py (rule + subject, counted)
import watchdog as W, alerts as AL
seen = []
AL_raise = AL.raise_alarm; AL.raise_alarm = lambda rule, subject, text, info=False, **k: seen.append((rule, subject, text)) or "told"
try:
    P2 = Path(tempfile.mkdtemp()) / "b.json"; t = 90_000.0
    B.failed("gh-cache", t, W.gh_alert, P2, quiet_min=0); B.ok("gh-cache", t + 1, W.gh_alert, P2, quiet_min=0)
finally: AL.raise_alarm = AL_raise
assert [s[:2] for s in seen] == [("GH-CACHE-FAILING", "gh-cache"), ("GH-CACHE-RECOVERED", "gh-cache")], seen
print("test_backoff #1098: ok")

# #3459: a transient error (HTML answer, cut-off JSON, connection error) waits 30 s, then at most 2 min, never the 2..60 min backoff
T = Path(tempfile.mkdtemp()) / "backoff.json"; ta = []; t = 90_000.0; waits = []
for _ in range(5):                                   # 5 transient failures in a row, fake clock
    B.failed("gh", t, ta.append, T, quiet_min=10, transient=True)
    waits.append(B.load(T)["gh"]["next"] - t)
    assert not B.due("gh", t + waits[-1] - 1, T) and B.due("gh", t + waits[-1], T)
    t += waits[-1]
assert waits[0] <= 60 and max(waits) <= 120 and waits == [30, 60, 120, 120, 120], waits
assert ta == [], ta                                  # quiet: not failing for 10 min yet, wait never reached 8 min
for _ in range(10): B.failed("gh", t, ta.append, T, quiet_min=10, transient=True); t += 120
assert len(ta) == 1 and "failing since" in ta[0], ta   # the failing alert is sent ONCE, not per try
B.failed("gh", t, ta.append, T, quiet_min=10, transient=True); assert len(ta) == 1
B.ok("gh", t, ta.append, T, quiet_min=10); assert len(ta) == 2 and "recovered" in ta[1]
# a rate limit (transient=False) still waits 2, 4, 8 ... min
R2 = Path(tempfile.mkdtemp()) / "backoff.json"; t = 1.0; w2 = []
for _ in range(4): B.failed("gh", t, None, R2, quiet_min=10); w2.append((B.load(R2)["gh"]["next"] - t) / 60)
assert w2 == [2, 4, 8, 16], w2
print("ok #3459 transient backoff")
