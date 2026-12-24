"""#3513: the removed REVIEW-GAP and LIVE-BUILD alarms keep ONE neutral factory journal event per failure (a failed review start, a live-build mismatch),
deduplicated across loops, and still send nothing to anyone (no alarm count or state). The nightly ALARMS line says 'sent', never 'acted on' (a send is not handled).
Run: python3 tools/runner/test_3513_retained_alarm_events.py"""
import os, tempfile, json, sys
os.environ["RUNNER_RUNS"] = RUNS = tempfile.mkdtemp(prefix="runs-3513-"); os.environ["OREN_TEST"] = "1"
from pathlib import Path
sys.argv.append("--dry-run")
import factory_journal as J, journal_events as E, alerts as A, live_check as L

def evs(event, runs=RUNS): return J.read(event=event, runs=runs)

# 1. note_once: one event per key; the same key later adds nothing; another key is its own event
R1 = tempfile.mkdtemp(prefix="j-")
assert E.note_once(R1, "watchdog", "review_start_failed", "review-gap|5|abc", {"pr": 5}, ts=1000.0) is not None
assert E.note_once(R1, "watchdog", "review_start_failed", "review-gap|5|abc", {"pr": 5}, ts=1600.0) is None, "same failure, later loop: no second event"
assert E.note_once(R1, "watchdog", "review_start_failed", "review-gap|5|def", {"pr": 5}, ts=1700.0) is not None, "a new head is a new failure"
assert len(evs("review_start_failed", R1)) == 2, evs("review_start_failed", R1)
assert E.note_once("/proc/nope/x", "watchdog", "x", "k") is None, "a bad folder never raises"
print("ok note_once dedup")

# 2. live-build mismatch: the watchdog step (live_check.tick) writes ONE journal event for the mismatch over many loops, and the alarm is dropped (nothing sent)
import watchdog as W
def page(i): return f"<html><script>const B0='{i}',BUILD=B0.includes('@')?'dev':B0;</script></html>"
OK = [{"oid": "a" * 40, "title": "merge", "ctx": {"deploy": {"state": "SUCCESS", "description": "deployed build=1a2b3c4", "url": "u"},
                                                  "voice-missing": {"state": "SUCCESS", "description": "", "url": ""}}}]
sent = []
sv = W._send_orch, W.log
W._send_orch = lambda t: sent.append(t) or 0; W.log = lambda *a, **k: None
alerts_file = Path(RUNS) / "alerts.json"
before = alerts_file.read_text(encoding="utf-8") if alerts_file.exists() else None
try:
    st = Path(tempfile.mkdtemp(prefix="lc-")) / "live_check.json"
    for k in range(4):        # four loops of the same mismatch (also after the 'told' state is lost: a restart)
        if k == 2: st.unlink()
        L.tick({"deploys": {"o/g": OK}}, lambda: page("9f9f9f9"), W.alarm, st, 1_800_000_000 + 700 * k, log=lambda m: None, repo="o/g", note=W.retain_event)
finally: W._send_orch, W.log = sv
lb = evs("live_build_mismatch")
assert len(lb) == 1 and lb[0]["source"] == "watchdog" and lb[0]["severity"] == "info", lb
assert sent == [], "no notification: nothing reached the orchestrator"
assert (alerts_file.read_text(encoding="utf-8") if alerts_file.exists() else None) == before, "no alarm count or state returns"
print("ok live-build mismatch: one journal event, silent")

# 3. a failed review start: ONE journal event, the REVIEW-GAP alarm still sends nothing; a later loop on the same head adds none; a good start writes none
import review_claim as C
H1, H2 = "c" * 40, "d" * 40
ok = [dict(name="build", conclusion="SUCCESS", status="COMPLETED")]
pr = dict(number=901, isDraft=False, labels=[], autoMergeRequest=None, statusCheckRollup=ok, updatedAt="2026-12-01T00:00:00Z", createdAt="2026-12-01T00:00:00Z",
          headRefName="lane/91", headRefOid=H1, body="Fixes #91", comments=[], commits=[{"committedDate": "2026-12-01T00:00:00Z"}])
sv = W.R.gh, W.windows, W.locked_issues, W._pl_read, W.log, W.R.skip_model_run, W.R.RUNS, W._send_orch
W.R.gh = lambda *a, **k: (0, "[]"); W.windows = lambda: []; W.locked_issues = lambda: set(); W._send_orch = lambda t: sent.append(t) or 0
W._pl_read = lambda fields: (0, json.dumps([pr])); W.log = lambda *a, **k: None; W.R.skip_model_run = lambda *a, **k: ""; W.R.RUNS = Path(RUNS)
d = Path(tempfile.mkdtemp())
try:
    W.review_gap_tick(now=1e10, ts=[], launch=lambda *a, **k: {"ok": False, "error": "pool busy"}, seen_path=d / "s1.json")
    W.review_gap_tick(now=1e10, ts=[], launch=lambda *a, **k: {"ok": False, "error": "pool busy"}, seen_path=d / "s2.json")   # a later loop that lost its seen state
    rf = evs("review_start_failed")
    assert len(rf) == 1 and rf[0]["detail"].get("pr") == 901 and rf[0]["source"] == "watchdog", rf
    pr["headRefOid"] = H2
    W.review_gap_tick(now=1e10, ts=[], launch=lambda *a, **k: {"ok": True}, seen_path=d / "s3.json")
    assert len(evs("review_start_failed")) == 1, "a good start is no failure"
finally: W.R.gh, W.windows, W.locked_issues, W._pl_read, W.log, W.R.skip_model_run, W.R.RUNS, W._send_orch = sv
assert sent == [], "REVIEW-GAP: nothing sent"
assert "REVIEW-GAP" in A.REMOVED_RULES and "LIVE-BUILD" in A.REMOVED_RULES, "both alarms stay removed"
P = Path(tempfile.mkdtemp()) / "alerts.json"
for rule in ("REVIEW-GAP", "LIVE-BUILD"):
    assert A.raise_alarm(rule, "x", "t", path=P, journal_runs=tempfile.mkdtemp(), tell=lambda t: 1 / 0, push=lambda *a: 1 / 0) == "dropped"
assert not P.exists(), "no alarm state or count for either rule"
print("ok failed review start: one journal event, silent")

# 4. the nightly line tells sent apart from resolved: 'opened/sent', never 'acted on'
line = A.night_line(Path(tempfile.mkdtemp()) / "a.json", runs=tempfile.mkdtemp())
assert line.startswith("ALARMS (since last report, opened/sent):") and "acted on" not in line, line
print("ok night line wording")
print("OK test_3513_retained_alarm_events")
