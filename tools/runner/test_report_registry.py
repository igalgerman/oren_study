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
note = lambda k, t: sent.append((k, t))
one = {"game_retro": reg["game_retro"]}
gh_none = lambda p: {"items": []}
st = {}
assert RR.tick(now, st, gh_none, "o/r", note, reg=one, root=tmp, runs=tmp) == "ok"
assert len(sent) == 1 and "MISSING" in sent[0][1], sent
assert RR.tick(now + 60, st, gh_none, "o/r", note, reg=one, root=tmp, runs=tmp) == "gate"
assert RR.tick(now + 3600, st, gh_none, "o/r", note, reg=one, root=tmp, runs=tmp) == "ok" and len(sent) == 1   # same period: not repeated
assert RR.tick(now + 3 * 3600, {"sent": list(st["sent"])}, gh_none, "o/r", note, reg=one, root=tmp, runs=tmp) == "ok" and len(sent) == 1
print("ok a missing report raises one alert, not repeated")

# producer present, consumer proof missing / present
body = "GAME-RETRO: a | EVIDENCE: #1\nGAME-RETRO: b | EVIDENCE: #2 | ANSWER: #5"
made = now - 26 * 3600
gh = lambda p: {"items": [{"number": 7, "title": "Game retro 2026-01-01", "created_at": iso(made), "updated_at": iso(made), "state": "open", "body": body}]}
sent.clear(); RR.tick(now, {}, gh, "o/r", note, reg=one, root=tmp, runs=tmp)
assert len(sent) == 1 and "NOT ACTED" in sent[0][1] and "#7" in sent[0][1], sent
gh2 = lambda p: {"items": [{"number": 7, "title": "Game retro x", "created_at": iso(made), "updated_at": iso(made), "state": "open", "body": body.replace("#2 |", "#2 |").replace("EVIDENCE: #1", "EVIDENCE: #1 | ANSWER: declined: dup")}]}
sent.clear(); RR.tick(now, {}, gh2, "o/r", note, reg=one, root=tmp, runs=tmp)
assert sent == [], sent
# file + read marker
f = tmp / "rep.txt"; f.write_text("x"); os.utime(f, (now - 30 * 3600,) * 2)
fr = {"u": {"period_h": 24, "grace_h": 6, "produced": {"file": "rep.txt"}, "consumer": "orchestrator", "consumed": "file_marker"}}
sent.clear(); RR.tick(now, {}, gh_none, "o/r", note, reg=fr, root=tmp, runs=tmp)
assert len(sent) == 1 and "read marker" in sent[0][1], sent
RR.read_marker("u", tmp); os.utime(RR.marker("u", tmp), (now, now))
sent.clear(); RR.tick(now, {}, gh_none, "o/r", note, reg=fr, root=tmp, runs=tmp)
assert sent == [], sent
assert RR.tick(now, {}, lambda p: 1 / 0, "o/r", note, reg=one, root=tmp, runs=tmp) == "ok"      # a broken read never raises
assert "report_registry_tick" in (HERE / "watchdog.py").read_text(encoding="utf-8")
print("ok consumer proofs + watchdog step")
