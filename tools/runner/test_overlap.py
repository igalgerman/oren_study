# Tests for the control-session overlap hand-over (#1382): hand-over order, exactly one copy holds the role name, close alarm, owner chat, off switch.
# python tools/runner/test_overlap.py
import os, re, sys, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import overlap as O, recover as RC

NOW = 1_800_000_000.0
CFG = {"handoff_overlap": True}

class World:
    """Fake herdr: a name table (name -> address) and the log of what happened, in order."""
    def __init__(self):
        self.names = {"inspector": "a-old"}; self.log = []; self.mtime = 1.0; self.old_status = "done"; self.new_status = "starting"
        self.old_busy = False; self.owner_age = None; self.st = {}; self.alarms = []; self.new_addr = None
    def obs(self, now, tokens=120000):
        return dict(tokens=tokens, limit=100000, old_addr="a-old", old_status=self.old_status, old_busy=self.old_busy,
                    handoff_mtime=self.mtime, new_addr=self.new_addr, new_status=self.new_status, owner_age_min=self.owner_age, locked=False)
    def run(self, now, **kw):
        self.st, acts = O.step(self.st, self.obs(now, **kw), CFG, now)
        for a in acts: self.do(a, now)
        assert len(set(self.names.values())) == len(self.names), "one name per copy"
        return [a[0] for a in acts]
    def do(self, a, now):
        k = a[0]; self.log.append(k)
        if k == "spawn_new": self.names["inspector-next"] = "a-new"; self.new_addr = "a-new"
        elif k == "rename":
            _, addr, name = a; name = "inspector-old" if name == "old" else "inspector"
            old = next(n for n, v in self.names.items() if v == addr); assert name not in self.names, "two copies must never hold one name"
            del self.names[old]; self.names[name] = addr
        elif k == "close": self.names = {n: v for n, v in self.names.items() if v != a[1]}
        elif k == "alarm": self.alarms.append(a[1])

# ---- switch off = today's behaviour: step does nothing
w = World(); st, acts = O.step({}, w.obs(NOW), {"handoff_overlap": False}, NOW); assert acts == [] and st == {}, "switch off: nothing happens"
st, acts = O.step({}, w.obs(NOW, tokens=1000), CFG, NOW); assert acts == [], "under the limit: nothing"
assert O.enabled({}) is False, "default off until config turns it on"
assert O.enabled({"handoff_overlap": True}) and not O.enabled({"handoff_overlap": False})

# ---- full hand-over, in order, without waiting for a quiet moment (old copy is 'working', owner chatting)
w = World(); w.old_status = "working"; w.owner_age = 1
t = NOW
assert w.run(t) == ["send_old"], "over the limit: the old copy is asked to save at once, even while working"
assert w.run(t + 60) == [], "waits for the handoff file"
w.mtime = t + 90
assert w.run(t + 120) == ["spawn_new"], "handoff saved -> fresh copy starts under a temporary name"
assert w.names == {"inspector": "a-old", "inspector-next": "a-new"}, "old copy still holds the role name"
assert w.run(t + 180) == [], "new copy not ready yet"
w.new_status = "done"
assert w.run(t + 240) == [], "new copy ready, but the owner chatted 1 min ago: the chat is not cut"
w.owner_age = 30
acts = w.run(t + 300)
assert acts == ["rename", "rename", "retire_old"], f"promotion: old renamed away first, then the new takes the name, then the old is told to retire ({acts})"
assert w.names == {"inspector-old": "a-old", "inspector": "a-new"}, "from now new messages reach the new copy only"
w.old_status = "working"
assert w.run(t + 360) == [], "old copy still finishing: not closed, no twin alarm yet"
w.mtime = t + 400
assert w.run(t + 420) == ["tell_new"], "old copy saved its final notes: the new copy re-reads the handoff"
assert w.run(t + 430) == [], "old still working: waits"
w.old_status = "done"; w.old_busy = True
assert w.run(t + 440) == [], "old copy has a background task/watcher left: not closed"
w.old_busy = False
assert w.run(t + 450) == ["close"] and w.names == {"inspector": "a-new"}, "old copy closed after it finished; one copy left"
assert w.run(t + 460, tokens=5000) == [] and w.st.get("phase", "idle") == "idle", "back to idle, nothing more happens"

# ---- old copy that does not close in time: one alarm, never silent, never killed
w = World(); w.run(NOW); w.mtime = NOW + 10; w.run(NOW + 20); w.new_status = "done"; w.run(NOW + 30); w.run(NOW + 40)
w.old_status = "working"; w.mtime = NOW + 50; w.run(NOW + 60)
late = NOW + 40 + O.CLOSE_MIN_DEFAULT * 60 + 1
assert "alarm" in w.run(late) and len(w.alarms) == 1, "close deadline passed: one alarm"
assert "close" not in w.log and "alarm" not in w.run(late + 60), "no kill, and no alarm every tick"
assert "alarm" in w.run(late + 3700), "the alarm repeats hourly while the twin lives"

# ---- the old copy never saves: alarm, nothing started, nothing killed, retry later
w = World(); w.run(NOW); out = w.run(NOW + O.SAVE_MIN_DEFAULT * 60 + 1)
assert "alarm" in out and "spawn_new" not in w.log and "close" not in w.log, "no handoff in time: alarm, old keeps working"
assert w.run(NOW + O.SAVE_MIN_DEFAULT * 60 + 100) == [], "backoff: no new try right away"

# ---- the new copy never comes up: closed, alarm, old copy keeps the name
w = World(); w.run(NOW); w.mtime = NOW + 5; w.run(NOW + 10)
out = w.run(NOW + 10 + O.SPAWN_MIN_DEFAULT * 60 + 1)
assert "alarm" in out and "close" in out and w.names == {"inspector": "a-old"}, "new copy stuck: closed, old copy still the one"

# ---- no duplicate: while a hand-over runs no second one starts for the same role
w = World(); w.run(NOW); first = list(w.log); w.run(NOW + 5); assert w.log == first, "one hand-over at a time"

# ---- recover: temporary twins are never a second live role (no duplicate-role alarm, #1208)
assert RC.control_role({"name": "inspector-next", "state": "live"}) is None and RC.control_role({"name": "inspector-old", "state": "live"}) is None
assert RC.control_role({"name": "inspector", "state": "live"}) == "inspector"
print("overlap tests OK")

# ---- tick glue: state is kept between ticks, actions reach the io in order, a failing action is logged not raised
import json, pathlib
tmp = pathlib.Path(tempfile.mkdtemp()); sent = []; calls = []
io = dict(find=lambda n: {"inspector": "a-old", "inspector-next": "a-new"}.get(n), status=lambda a: "done", busy=lambda r, a: False, mtime=lambda r: None, owner_age=lambda r: None,
          tokens=lambda r: 150000, limit=lambda r: 100000, send=lambda a, t: sent.append((a, t)), spawn=lambda r: (calls.append("spawn"), "sid-new")[1], act=lambda r: "ACT-" + r, rename=lambda a, n: calls.append(("rename", a, n)),
          close=lambda a: calls.append(("close", a)), alarm=lambda r, t: calls.append(("alarm", r)), record=lambda r, sid: calls.append(("record", r, sid)), hpy="h.py", sd="sd")
d = dict(roles=["inspector"], live={"inspector": "a-old"}, cfg=CFG, now=NOW, state_file=tmp / "handoff.json", io=io, log=lambda m: None)
O.tick(d); assert sent and sent[0][0] == "a-old" and sent[0][1].startswith("HANDOVER") and "HANDOFF SAVED" in sent[0][1]
assert json.loads((tmp / "handoff.json").read_text())["_overlap"]["inspector"]["phase"] == "saving", "state kept for the next tick"
O.tick({**d, "now": NOW + 5}); assert len(sent) == 1, "no second request"
io["mtime"] = lambda r: NOW + 10; O.tick({**d, "now": NOW + 20}); assert calls == ["spawn"]
assert json.loads((tmp / "handoff.json").read_text())["_overlap"]["inspector"]["new_sid"] == "sid-new", "the new session id is kept in the role's overlap state"
RC.start_control.last_sid = "OTHER"      # another start_control call (recover, a restart of another role) must not change what is recorded
io["new"] = None; io["find"] = lambda n: {"inspector": "a-old", "inspector-next": "a-new"}.get(n); io["status"] = lambda a: "done"; io["owner_age"] = lambda r: 30
O.tick({**d, "now": NOW + 25}); O.tick({**d, "now": NOW + 30})
assert ("record", "inspector", "sid-new") in calls and ("record", "inspector", "OTHER") not in calls, f"promotion records the sid saved at spawn ({calls})"
# a watchdog restart in between: the state file is all that is kept
O.tick({**d, "now": NOW + 35, "cfg": CFG})
io["mtime"] = lambda r: NOW + 50; O.tick({**d, "now": NOW + 60})
assert any("ACT-inspector" in t and "You are the inspector now" in t for a, t in sent), "at promotion the passive copy gets the real start instruction"
del calls[:]
O.tick({**d, "cfg": {"handoff_overlap": False}, "now": NOW + 30}); assert calls == [], "switch off: the tick does nothing"

# ---- Acceptance 2: the -next copy is passive: no act prompt, no role RC name
for role in ("orchestrator", "inbox", "inspector", "executor"):
    _, act = RC.control_argv(role, "/mc", "/pd")
    _, pas = RC.control_argv(role, "/mc", "/pd", passive=True)
    assert re.fullmatch(re.escape(RC.RC_PREFIX) + role + r"-\d{4}-\d{4}", act[act.index("--remote-control") + 1]), "#3554: stamped title"
    assert pas[pas.index("--remote-control") + 1] == f"oren-{role}-next", "passive copy never takes the role's remote-control name"
    assert pas[-1] != act[-1] and "NOTHING" in pas[-1] and "continue as the" not in pas[-1], "passive copy gets a waiting prompt, not the act prompt"
    assert RC.act_prompt(role, "/mc") == act[-1], "promotion sends the real start prompt"
    assert RC.control_role({"name": "x", "foreground": {"argv": pas}}) is None, "the passive copy is never read as a second live role"
assert set(RC.CONTROL) <= {"orchestrator", "inbox", "inspector", "executor"}, "every overlap role (recover.CONTROL) is covered by the passive loop above"
print("overlap glue OK")
