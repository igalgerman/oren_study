"""#4451: all four control start prompts say to run state_packet.py first; the packet has a ready count; watchdog.py and dot_reads.py give lane-capped ETAs; 0 lanes = no time.
Run: python3 tools/runner/test_4451_leftovers.py (CI only)"""
import os, tempfile; runs = tempfile.mkdtemp(prefix="runs-test-"); os.environ["RUNNER_RUNS"] = runs; os.environ["OREN_TEST"] = "1"
import json, sys
from pathlib import Path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import recover as RC, eta as E, state_packet as SP
for role in ("orchestrator", "inbox", "inspector", "executor"):
    assert "state_packet.py" in RC.act_prompt(role, "/w"), role
src = Path(__file__).parent
for f in ("watchdog.py", "dot_reads.py"):
    assert "allowed_lanes()" in (src / f).read_text(encoding="utf-8"), f + " must pass the allowed lanes to eta"
assert "ready" in SP.collect.__code__.co_consts, "packet carries the ready count"
assert "Write only what changed" in (src / "../../docs/roles/INSPECTOR_HANDOFF.template.md").read_text(encoding="utf-8")
NOW = 1_800_000_000.0
iss = {1: {"number": 1, "state": "open", "labels": [{"name": "ready-for-agent"}], "body": ""}}
ev = [{"issue": 9, "event": "start", "ts": NOW - 4000, "lane": "pack"}, {"issue": 9, "event": "merged", "ts": NOW - 2000}]
r = E.eta(1, iss, ev, NOW, lanes=0)
assert r["ts"] is None and "0 lane" in E.format_eta(r, NOW), "0 lanes: no time even with nothing ahead"
r1 = E.eta(1, iss, ev, NOW, lanes=1); assert r1["lanes"] == 1
print("ok")
