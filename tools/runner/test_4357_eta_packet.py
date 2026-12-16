"""#4357: the ETA line uses the lanes the governor really allows (1 lane, low budget = slower than the measured merge rate);
one state packet file is stamped and read by the control roles; the inspector restarts only on size, never on a timer.
Run: python3 tools/runner/test_4357_eta_packet.py (CI only)"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import json, sys, tomllib
from pathlib import Path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import eta as E, state_packet as SP

H1 = 3600; NOW = 1_800_000_000.0
def ev(i, start, merge): return [{"issue": i, "event": "start", "ts": start, "lane": "pack"}, {"issue": i, "event": "merged", "ts": merge}]
lab = lambda *l: [{"name": x} for x in l]
issues = {n: {"number": n, "state": "open", "labels": lab("ready-for-agent"), "body": ""} for n in range(100, 106)}
issues[4357] = {"number": 4357, "state": "open", "labels": lab("ready-for-agent"), "body": ""}

# fast history (3 merges/h, 0.5 h cycle): measured rate says fast; ONE allowed lane merges at most 1 per cycle = 2/h
fast = [e for i in range(1, 19) for e in ev(i, NOW - i * 1200, NOW - i * 1200 + 1800)]
r0, r1 = E.eta(4357, issues, fast, NOW), E.eta(4357, issues, fast, NOW, lanes=1)
assert r0["per_hour"] > r1["per_hour"], (r0["per_hour"], r1["per_hour"])
assert abs(r1["per_hour"] - 1 / (r1["cycle"] / H1)) < 1e-9 and r1["lanes"] == 1
assert r1["ts"] > r0["ts"], "one lane gives a later ETA than the measured rate"
line = E.format_eta(r1, NOW)
assert "1 lane" in line and "ahead" in line, line
assert "lane" not in E.format_eta(r0, NOW), "no governor info: line as before"
# a low budget that allows 0 lanes: no time given
r2 = E.eta(4357, issues, fast, NOW, lanes=0)
assert r2["ts"] is None and "0 lane" in E.format_eta(r2, NOW)

# lanes from the governor log: the last tick's allowed; none logged -> None
runs = Path(tempfile.mkdtemp())
assert E.allowed_lanes(runs) is None
(runs / "governor.log").write_text(json.dumps({"kind": "tick", "at": 1, "allowed": 3}) + "\n" + json.dumps({"kind": "tick", "at": 2, "allowed": 1}) + "\n", encoding="utf-8")
assert E.allowed_lanes(runs) == 1

# state packet: stamped, read back, stale or missing refused
p = runs / "state_packet.json"
SP.write({"lanes_allowed": 1, "ready": 6}, NOW, p)
d = json.loads(p.read_text(encoding="utf-8")); assert d["at"] == NOW and d["data"]["ready"] == 6
assert SP.read(NOW + 60, 600, p)["data"]["lanes_allowed"] == 1
assert SP.read(NOW + 7200, 600, p) is None, "older than max age: the role looks up itself"
assert SP.read(NOW, 600, runs / "none.json") is None
assert "packet" in SP.stamp_line(SP.read(NOW, 600, p), NOW + 120)

# the inspector restart is size-only: no timer gap for it
c = tomllib.loads(Path(__file__).with_name("config.toml").read_text(encoding="utf-8"))
assert "inspector" not in (c.get("handoff_every_h_role") or {}), "no timer gap for the inspector (size only)"
assert c["handoff_context_tokens_role"]["inspector"] == c["handoff_restart_tokens"]
print("ok")
