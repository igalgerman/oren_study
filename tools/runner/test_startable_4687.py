"""#4687 An open issue the runner would never pick is no longer invisible: eta.py says "not startable", unblock.py puts ready-for-agent back, one watchdog alarm per issue per day.
Fakes only. Run: python3 tools/runner/test_startable_4687.py"""
import json, os, sys, tempfile, time, calendar
from pathlib import Path
os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-4687-")
HERE = Path(__file__).resolve().parent; sys.path.insert(0, str(HERE))
import startable as S, eta as T

# 1 eta.py: a time only for an issue the runner would pick; else "not startable: <reason>"
H = 3600; NOW = 1_800_000_000
ev = lambda i, e, t, **k: {"issue": i, "event": e, "ts": t, **k}
E = []
for i in range(12): m = NOW - i * H // 2 - 60; E += [ev(i + 1, "start", m - 2 * H), ev(i + 1, "merged", m)]
iss = lambda n, labels, body="", state="open": {"number": n, "state": state, "labels": labels, "body": body}
I = {i["number"]: i for i in [iss(10, ["pack", "P1", "express"]), iss(11, ["ready-for-agent", "pack", "P1"]), iss(12, ["ready-for-agent", "blocked", "pack", "P1"]),
                              iss(13, ["pack", "P1", "in-progress"]), iss(14, ["ready-for-agent", "pack", "P2", "manual"])]}
r = T.eta(10, I, E, NOW)
assert r["ts"] is None and r["why"] == "not startable: missing ready-for-agent", r
txt = T.format_eta(r, NOW); assert "not startable: missing ready-for-agent" in txt and "~" not in txt, txt      # no time given
assert T.eta(12, I, E, NOW)["why"] == "not startable: label blocked" and T.eta(14, I, E, NOW)["why"] == "not startable: label manual"
assert T.eta(11, I, E, NOW)["ts"] is not None and "why" not in T.eta(11, I, E, NOW), "a startable issue keeps its time"
assert T.eta(13, I, E, NOW)["ts"] is not None, "a running issue is not 'not startable'"

# 2 invisible(): P0/P1, open, missing ready-for-agent, no blocker, no manual label, no open PR, untouched for over 2 h
def iso(t): return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
def oi(n, labels, upd, body="", title="x"): return {"number": n, "title": title, "labels": labels, "body": body, "createdAt": iso(upd - 9 * H), "updatedAt": iso(upd)}
old, fresh = NOW - 3 * H, NOW - 1 * H
cache = {"open": [oi(1, ["P1", "express", "pack"], old), oi(2, ["P0", "pack"], old), oi(3, ["P1", "pack"], fresh), oi(4, ["P1", "pack", "manual"], old),
                  oi(5, ["P1", "pack"], old, "Blocked by: #1"), oi(6, ["P1", "pack"], old), oi(7, ["P2", "pack"], old), oi(8, ["P1", "ready-for-agent"], old),
                  oi(9, ["P1", "blocked", "needs-orchestrator"], old), oi(10, ["P1", "pack", "in-progress"], old), oi(11, ["P1", "pack"], old, title="Quest tracker: all")],
         "prs": [{"headRefName": "lane/6", "state": "OPEN", "body": ""}]}
got = S.invisible(cache, NOW)
assert [n for n, _ in got] == [1, 2], got      # 3 too fresh, 4 manual, 5 open blocker, 6 open PR, 7 P2, 8 ready, 9 handled, 10 running, 11 tracker
assert "missing ready-for-agent" in got[0][1] and "P1" in got[0][1]

# 3 the alarm: ONE per issue per day; a failed send is retried; a day later it may come again
sent = []; st = {}
assert S.alarm_tick(got, NOW, st, sent.append) == [1, 2] and len(sent) == 1 and "#1" in sent[0] and "unblock.py" in sent[0], sent
assert S.alarm_tick(got, NOW + H, st, sent.append) == [] and len(sent) == 1, "once per day"
assert S.alarm_tick(got + [(3, "x")], NOW + H, st, sent.append) == [3] and "#3" in sent[1] and "#1" not in sent[1], "a new issue is alarmed alone"
def boom(t): raise RuntimeError("no send")
st2 = {}; assert S.alarm_tick(got, NOW, st2, boom) == [] and st2.get("sent") == {}, "failed send: nothing marked, retried next tick"
st3 = {"sent": {"1": NOW - 25 * H}}; assert S.alarm_tick(got, NOW, st3, sent.append) == [1, 2], "after a day it is alarmed again"
w = open(HERE / "watchdog.py", encoding="utf-8").read(); assert '("startable_tick", startable_tick)' in w and "def startable_tick" in w, "the watchdog runs the step"

# 4 unblock: clearing blocked + needs-orchestrator puts ready-for-agent back, or refuses and says why (fake gh)
class GH:
    def __init__(self, issues): self.issues, self.calls = issues, []
    def __call__(self, *a):
        self.calls.append(a)
        if a[0] == "api" and a[1].startswith("repos/") and len(a) == 2:
            n = int(a[1].rsplit("/", 1)[1]); return (0, json.dumps(self.issues[n])) if n in self.issues else (1, "404")
        return 0, ""
    def writes(self): return [c for c in self.calls if "-X" in c]
mk = lambda labels, body="", state="open": {"state": state, "labels": [{"name": x} for x in labels], "body": body}
g = GH({5: mk(["P1", "blocked", "needs-orchestrator"])}); rc, msg = S.unblock(5, "o/r", g)
assert rc == 0 and ("api", "-X", "DELETE", "repos/o/r/issues/5/labels/blocked") in g.writes() and ("api", "-X", "DELETE", "repos/o/r/issues/5/labels/needs-orchestrator") in g.writes(), g.calls
assert ("api", "-X", "POST", "repos/o/r/issues/5/labels", "-f", "labels[]=ready-for-agent") in g.writes() and "ready-for-agent back" in msg, (msg, g.calls)
g = GH({6: mk(["P1", "blocked", "ready-for-agent"])}); rc, msg = S.unblock(6, "o/r", g); assert rc == 0 and not [c for c in g.writes() if c[1] == "POST"], "no second label"
g = GH({7: mk(["blocked", "needs-orchestrator"], "Blocked by: #8"), 8: mk([], state="open")}); rc, msg = S.unblock(7, "o/r", g)
assert rc == 1 and "#8" in msg and "still open" in msg and not g.writes(), (msg, g.calls)
g = GH({7: mk(["blocked"], "Blocked by: #8"), 8: mk([], state="closed")}); assert S.unblock(7, "o/r", g)[0] == 0, "a closed blocker does not hold it"
g = GH({9: mk(["blocked", "manual"])}); rc, msg = S.unblock(9, "o/r", g); assert rc == 1 and "manual" in msg and not g.writes()
g = GH({10: mk(["blocked"], state="closed")}); rc, msg = S.unblock(10, "o/r", g); assert rc == 1 and "closed" in msg and not g.writes()
g = GH({11: mk(["blocked", "needs-orchestrator"])}); rc, msg = S.unblock(11, "o/r", g, check=True); assert rc == 0 and "would" in msg and not g.writes(), "--check changes nothing"
assert S.unblock(404, "o/r", GH({}))[0] == 1
import subprocess
assert subprocess.run([sys.executable, str(HERE / "unblock.py")], capture_output=True).returncode == 2
assert subprocess.run([sys.executable, str(HERE / "unblock.py"), "5", "--bogus"], capture_output=True).returncode == 2
print("ok test_startable_4687")
