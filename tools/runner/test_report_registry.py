#!/usr/bin/env python3
"""#2435: the report registry alarm. Pure, no network. Run: python3 tools/runner/test_report_registry.py"""
import os
os.environ["OREN_TEST"] = "1"
import sys, tempfile, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import report_registry as RR

reg = RR.load()
assert RR.problems(reg) == [], RR.problems(reg)
for need in ("nightly_retro", "game_retro", "game_health_weekly", "usage_review", "usage_report", "weekly_retro_doc"):
    assert need in reg, need
assert RR.problems({"x": {"period_h": 24, "produced": {"file": "a"}, "consumer": "nobody", "consumed": "file_marker"}})
print("ok registry: all reports, named consumers")

def iso(t): return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
now = 2_000_000_000.0
tmp = Path(tempfile.mkdtemp())
sent = []
note = lambda rule, subj, t: sent.append((rule + "|" + subj, t))
one = {"game_retro": reg["game_retro"]}
gh_none = lambda p: {"items": []}
assert not reg["game_health_weekly"].get("pending"), "#1851 built: the weekly game health is checked"
st = {}
assert RR.tick(now, st, gh_none, "o/r", note, reg=one, root=tmp, runs=tmp) == "ok"
assert len(sent) == 1 and "MISSING" in sent[0][1], sent
assert RR.tick(now + 60, st, gh_none, "o/r", note, reg=one, root=tmp, runs=tmp) == "gate"
assert RR.tick(now + 3600, st, gh_none, "o/r", note, reg=one, root=tmp, runs=tmp) == "ok" and len(sent) == 1   # same period: not repeated
assert RR.tick(now + 3 * 3600, {"sent": list(st["sent"])}, gh_none, "o/r", note, reg=one, root=tmp, runs=tmp) == "ok" and len(sent) == 1
print("ok a missing report raises one alert, not repeated")

# json_key proof: the job's own last_drop time, not the file's mtime
import json
(tmp / "g.json").write_text(json.dumps({"last_drop": now - 26 * 3600}))
jr = {"g": {"period_h": 24, "grace_h": 3, "produced": {"file": "g.json", "json_key": "last_drop"}, "consumer": "inspector", "consumed": "file_marker"}}
sent.clear(); RR.tick(now, {}, gh_none, "o/r", note, reg=jr, root=tmp, runs=tmp)
assert len(sent) == 1 and "read marker" in sent[0][1] and sent[0][0].startswith("REPORT-UNREAD"), sent       # produced, not read
(tmp / "g.json").write_text(json.dumps({"last_drop": now - 40 * 3600}))
sent.clear(); RR.tick(now, {}, gh_none, "o/r", note, reg=jr, root=tmp, runs=tmp)
assert any(x[0].startswith("REPORT-MISSING") for x in sent), sent
# pending reports are not checked
sent.clear(); RR.tick(now, {}, gh_none, "o/r", note, reg={"p": {**jr["g"], "pending": "#1851"}}, root=tmp, runs=tmp); assert sent == []
# issue_closed + touched
body = "RETRO: a | EVIDENCE: #1"
made = now - 26 * 3600
ic = {"d": {"period_h": 24, "grace_h": 3, "produced": {"issue_title": "Daily retro "}, "consumer": "orchestrator", "consumed": "issue_closed"}}
def gh_i(state, upd=made, title="Daily retro x"): return lambda p: {"items": [{"number": 7, "title": title, "created_at": iso(made), "updated_at": iso(upd), "state": state, "body": body}]}
sent.clear(); RR.tick(now, {}, gh_i("open"), "o/r", note, reg=ic, root=tmp, runs=tmp)
assert len(sent) == 1 and "#7" in sent[0][1], sent
sent.clear(); RR.tick(now, {}, gh_i("closed"), "o/r", note, reg=ic, root=tmp, runs=tmp); assert sent == [], sent
tc = {"w": {"period_h": 168, "grace_h": 26, "produced": {"issue_title": "Game health (weekly)", "touched": True}, "consumer": "orchestrator", "consumed": "issue_closed"}}
sent.clear(); RR.tick(now, {}, gh_i("open", now - 3600, "Game health (weekly)"), "o/r", note, reg=tc, root=tmp, runs=tmp); assert sent == [], sent    # created long ago but touched an hour ago
# file + read marker
f = tmp / "rep.txt"; f.write_text("x"); os.utime(f, (now - 30 * 3600,) * 2)
fr = {"u": {"period_h": 24, "grace_h": 6, "produced": {"file": "rep.txt"}, "consumer": "orchestrator", "consumed": "file_marker"}}
sent.clear(); RR.tick(now, {}, gh_none, "o/r", note, reg=fr, root=tmp, runs=tmp)
assert len(sent) == 1 and "read marker" in sent[0][1], sent
RR.read_marker("u", tmp); os.utime(RR.marker("u", tmp), (now, now))
sent.clear(); RR.tick(now, {}, gh_none, "o/r", note, reg=fr, root=tmp, runs=tmp)
assert sent == [], sent
logs = []
assert RR.tick(now, {}, lambda p: 1 / 0, "o/r", note, reg=ic, root=tmp, runs=tmp, log=logs.append) == "ok" and logs, logs     # a broken read is logged, never raises
src = (HERE / "watchdog.py").read_text(encoding="utf-8")
assert "report_registry_tick" in src and "raise_alarm(rule, subject, text), runs=R.RUNS" in src and "dot_request.request((\"rep-" not in src      # never an owner_q card
print("ok consumer proofs, json_key, pending, watchdog step")
