#!/usr/bin/env python3
"""#5336: the PC is alarmed once when the server stops reporting and once when it is back, and once per expired login.
Run: python3 tools/move/test_alive.py"""
import json, os, sys, tempfile
from pathlib import Path
os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent / "runner"))
import alive as A

CFG = {"alive": {"quiet_min": 10, "machines": {"server": ["probe-server"]}}}
def good(claude="ok", github="ok", beat=30): return {"beat_age": beat, "tools": {"Claude": claude, "GitHub": github}}

class PC:
    """One PC: a fresh state file, the server's answer (None = unreachable) and the alarms it got."""
    def __init__(self, cfg=CFG, delivered=True):
        self.cfg, self.delivered, self.answer, self.got, self.t = cfg, delivered, good(), [], 1_700_000_000
        self.state = Path(tempfile.mkdtemp()) / "alive.json"
    def alarm(self, rule, subject, text):
        if self.delivered == "deferred": return "deferred"
        if not self.delivered: return None
        self.got.append((rule, subject, text)); return "told"
    def run(self, minutes, step=5):
        for _ in range(minutes // step):
            self.t += step * 60
            A.tick(self.cfg, self.t, probe=lambda argv: self.answer, alarm=self.alarm, state=self.state)
        return [r for r, _, _ in self.got]

# down once, up once; a second outage alarms again
p = PC(); assert p.run(30) == []
p.answer = None; assert p.run(5) == [], "one failed probe is not an outage"
assert p.run(60) == ["SERVER-DOWN"], p.got
p.answer = good(); assert p.run(30) == ["SERVER-DOWN", "SERVER-UP"], p.got
assert p.got[0][1] == "server"
p.answer = None; assert p.run(30)[2:] == ["SERVER-DOWN"], p.got
assert p.got[0][2] != p.got[2][2], "a new outage has its own text, so the alarm layer does not hold it as a repeat"

# the machine answers but its factory loop stopped: also not reporting
p = PC(); p.answer = good(beat=3600); assert p.run(30) == ["SERVER-DOWN"], p.got
p = PC(); p.answer = good(beat=None); assert p.run(30) == ["SERVER-DOWN"], p.got

# a short blip is silent
p = PC(); p.answer = None; p.run(5); p.answer = good(); p.run(5); p.answer = None; assert p.run(5) == []

# the PC itself was off: the first failed probe after it does not alarm
p = PC(); p.run(10); p.t += 8 * 3600; p.answer = None; assert p.run(5) == []

# an expired login: once, naming the tool; each tool on its own; again after it was renewed
p = PC(); p.answer = good(claude="expired"); assert p.run(60) == ["SERVER-LOGIN"], p.got
assert p.got[0][1] == "server-Claude" and "Claude" in p.got[0][2]
p.answer = good(claude="expired", github="expired"); assert p.run(60) == ["SERVER-LOGIN"] * 2, p.got
assert p.got[1][1] == "server-GitHub" and "GitHub" in p.got[1][2]
p.answer = good(claude="unknown", github="expired"); p.run(30)     # a check that could not run changes nothing
p.answer = good(claude="expired", github="expired"); assert len(p.run(30)) == 2, p.got
p.answer = None; p.run(30); p.answer = good(claude="expired", github="expired"); p.run(30)
assert [r for r, _, _ in p.got].count("SERVER-LOGIN") == 2, "an outage does not repeat the login alarms"
p.answer = good(); p.run(5); p.answer = good(github="expired"); p.run(30)     # one "ok" (maybe false) does not re-arm
assert [r for r, _, _ in p.got].count("SERVER-LOGIN") == 2, p.got
p.answer = good(); p.run(15); p.answer = good(github="expired"); p.run(30)
assert p.got[-1][1] == "server-GitHub" and [r for r, _, _ in p.got].count("SERVER-LOGIN") == 3, p.got

# an alarm that could not be sent is tried again
p = PC(delivered=False); p.answer = good(claude="expired"); p.run(10); p.delivered = True
assert p.run(30) == ["SERVER-LOGIN"], p.got

# 'deferred' (#3695: an orchestrator refresh) is not sent: outage, recovery and expired login are all tried again
p = PC(delivered="deferred"); p.answer = None; assert p.run(30) == []
p.delivered = True; assert p.run(30) == ["SERVER-DOWN"], p.got
p.delivered = "deferred"; p.answer = good(); p.run(30)
p.delivered = True; assert p.run(30) == ["SERVER-DOWN", "SERVER-UP"], p.got
p = PC(delivered="deferred"); p.answer = good(claude="expired"); assert p.run(30) == []
p.delivered = True; assert p.run(30) == ["SERVER-LOGIN"], p.got

# a stopped factory loop: quiet_min counts from its last beat, not twice
p = PC(); p.answer = good(beat=601); assert p.run(5) == ["SERVER-DOWN"], p.got

# no machine in the list (today): nothing is probed and nothing is written
p = PC(cfg={}); A.tick(p.cfg, p.t, probe=lambda a: 1 / 0, alarm=p.alarm, state=p.state); assert not p.state.exists()
# three machines: a settings change only
p = PC(cfg={"alive": {"quiet_min": 10, "machines": {n: [n] for n in ("a", "b", "c")}}})
for _ in range(4):
    p.t += 300; A.tick(p.cfg, p.t, probe=lambda argv: None if argv == ["b"] else good(), alarm=p.alarm, state=p.state)
assert [(r, s) for r, s, _ in p.got] == [("SERVER-DOWN", "b")], p.got

# the server side: what its report says
def runner(claude, gh):
    def run(argv):
        return claude if "claude" in argv[0] else gh
    return run
runs = Path(tempfile.mkdtemp()); (runs / "watchdog.beat").write_text("1700000000")
ok = runner((0, '{"loggedIn": true}'), (0, "someone"))
assert A.report(run=ok, runs=runs, now=1_700_000_040) == good(beat=40)
assert A.report(run=runner((1, '{"loggedIn": false}'), (1, "gh: Bad credentials (HTTP 401)")), runs=runs, now=1_700_000_040)["tools"] == {"Claude": "expired", "GitHub": "expired"}
assert A.report(run=runner((1, "connect ETIMEDOUT"), (1, "error connecting to api.github.com")), runs=runs, now=1_700_000_040)["tools"] == {"Claude": "unknown", "GitHub": "unknown"}
(runs / "login_revoked.json").write_text(json.dumps({"at": 1}))   # #2749: a refused start: `auth status` still says logged in
assert A.report(run=ok, runs=runs, now=1_700_000_040)["tools"]["Claude"] == "expired"
assert A.report(run=ok, runs=Path(tempfile.mkdtemp()), now=1)["beat_age"] is None

# the probe: the command's last JSON line; anything else = no report
py = lambda code: [sys.executable, "-c", code]
assert A.probe(py('print("banner"); print(\'{"beat_age": 1, "tools": {}}\')')) == {"beat_age": 1, "tools": {}}
assert A.probe(py("raise SystemExit(255)")) is None
assert A.probe(py("print('not json')")) is None
assert A.probe(["no-such-program-5336"]) is None
assert A.main(["--nope"]) == 2

# wired into the watchdog: its own thread every loop, so it runs after a move and while frozen
sys.argv.append("--dry-run")
import watchdog as W, alerts
assert "alive_tick" in W.BG_STEPS and "alive_tick" not in W.FROZEN_SKIP and W.STEP_LIMITS.get("alive_tick") == 240
assert 'bg_step("alive_tick", alive_tick)' in (HERE.parent / "runner" / "watchdog.py").read_text(encoding="utf-8")
W.alive_tick()                                                    # default settings: no machine, a silent no-op
for rule in ("SERVER-DOWN", "SERVER-UP", "SERVER-LOGIN"):
    assert rule in alerts.INSTANT_RULES and alerts.never_removed(rule), rule
print("test_alive: OK")
