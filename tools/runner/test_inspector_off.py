#!/usr/bin/env python3
"""#6835 A trial without the inspector, behind one setting. Run: python3 tools/runner/test_inspector_off.py"""
import json, os, sys, tempfile, time
from pathlib import Path
HERE = Path(__file__).resolve().parent; sys.path.insert(0, str(HERE))
RUNS = Path(tempfile.mkdtemp(prefix="runs-test-")); os.environ["RUNNER_RUNS"] = str(RUNS); os.environ["OREN_TEST"] = "1"
import alerts, handoff, inspector_off as IO, inspector_queue as Q, localcfg, msg as M, recover, term_adapter as TA

class Window:
    def __init__(self): self.typed = []
    def call(self, args, timeout=300):
        if args[0] == "send": self.typed.append((args[1], args[2]))
        return 0, ""
w = Window()
def raw(to, text): w.typed.clear(); rc = TA.raw(("send", to, text), w, RUNS)[0]; assert rc == 0; return list(w.typed)
def log(): p = RUNS / IO.LOG; return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines()] if p.exists() else []

# the setting: off in the repo; read fresh from the main checkout's files, config.local.toml wins; anything but `true`, or a broken read, is off
assert localcfg._read(localcfg.CONFIG)["inspector_off"] is False
real, shared = IO.on, M.shared_runs
d = Path(tempfile.mkdtemp()); M.shared_runs = lambda here: d / ".runs"
(d / "config.toml").write_text("inspector_off = false\n"); assert real() is False and IO.away() == ()
(d / "config.local.toml").write_text("inspector_off = true\n"); assert real() is True and IO.away() == ("inspector",)
(d / "config.local.toml").write_text("inspector_off = false\n"); assert real() is False, "the way back is that one line"
(d / "config.local.toml").write_text('inspector_off = "true"\n'); assert real() is False
(d / "config.toml").unlink(); assert real() is False, "unreadable: as before"
M.shared_runs = shared

ALARM = "[watchdog>inspector ALARM m3] step is late"
# off: exactly as today (no reader yet, so it is typed; then it is queued)
IO.on = lambda: False
assert raw("inspector", ALARM) == [("inspector", ALARM)] and log() == []
Q.read(RUNS); assert raw("inspector", ALARM) == [] and len(Q.read(RUNS)) == 1
Q.ack(Q.read(RUNS).pos, RUNS)

# on: to the orchestrator, with the sender in the head and the inspector named in the text; nothing waits in the silent queue
IO.on = lambda: True
(to, text), = raw("inspector", ALARM)
assert to == "orchestrator" and text.startswith("[watchdog>orchestrator ALARM m3] step is late\n") and "For the inspector" in text and "NEEDS THE OWNER" not in text, text
(to, text), = raw("inspector", "ALARM (ramp): lanes idle")
assert to == "orchestrator" and text.startswith("[factory>orchestrator] ALARM (ramp)"), text
assert Q.read(RUNS) == []
# what concerns the owner says so, and its first words stay first (other rules read them)
for t in ("NEEDS OWNER: a or b?", "needs you: merge ok?", "P0 the site is down"):
    (to, text), = raw("inspector", f"[executor>inspector ASK m4] {t}")
    assert to == "orchestrator" and text.startswith(f"[executor>orchestrator ASK m4] {t}") and "THIS NEEDS THE OWNER" in text, text
(_, text), = raw("inspector", "[watchdog>inspector] " + alerts.stamped("NEEDS YOU: x")); assert " IL NEEDS YOU" in text and "THIS NEEDS THE OWNER" in text, text
# the owner's own words still count as his; an automatic alarm in his head still does not
(to, text), = raw("inspector", "[owner>inspector] why is it slow?")
assert to == "orchestrator" and "the owner's own words" in text and handoff.OWNER_RE.match(text) and not handoff.ALARM_OWNER_RE.match(text)
(_, text), = raw("inspector", "[owner>inspector] RELAYED IDEA x"); assert handoff.ALARM_OWNER_RE.match(text)
# no loop: the orchestrator's own message and the copy of its own alarm wake nobody, and stay readable
assert raw("inspector", "[orchestrator>inspector ASK m5] NEEDS OWNER: x") == [] and raw("inspector", alerts.COPY_NOTE + "y") == []
assert IO.COPY == alerts.COPY_NOTE.strip()
assert [r["sent"] for r in log()] == [True] * 8 + [False] * 2 and log()[0]["text"] == ALARM
# every other receiver, and a slash command, pass unchanged
assert raw("inbox", "[executor>inbox TASK m6] z") == [("inbox", "[executor>inbox TASK m6] z")]
assert IO.route("inspector", "/clear", RUNS) == ("inspector", "/clear")

# msg.py: the open ask names the orchestrator, so its reply closes it, also without --re; what waits on the owner keeps that mark
sent = []
def hc(*a, **k): sent.append(a); return 0, ""
n = len(log())
r = M.send("executor", "inspector", "ASK", "NEEDS OWNER: which voice?", runs=RUNS, hc=hc, now=1000.0)
o = M.load(RUNS)["open"][r["id"]]
assert sent[0][1] == "orchestrator" and sent[0][2].startswith(f"[executor>orchestrator ASK {r['id']}") and "THIS NEEDS THE OWNER" in sent[0][2], sent
assert o["to"] == "orchestrator" and o["waits_owner"] is True and len(log()) == n + 1
M.send("orchestrator", "executor", "ANSWER", "blue", runs=RUNS, hc=hc, now=1100.0); assert r["id"] not in M.load(RUNS)["open"]
# the orchestrator's reply to an ask the inspector opened before the trial closes it and wakes nobody; an ask of its own is refused with what to do
IO.on = lambda: False; q = M.send("inspector", "orchestrator", "ASK", "old", runs=RUNS, hc=hc, now=2000.0); IO.on = lambda: True; sent.clear()
got = M.send("orchestrator", "inspector", "ANSWER", "done", re=q["id"], runs=RUNS, hc=hc, now=2100.0)
assert got["rc"] == 0 and got["kept"] and sent == [] and q["id"] not in M.load(RUNS)["open"]
assert M.send("orchestrator", "inspector", "ASK", "NEEDS OWNER: x", runs=RUNS, hc=hc, now=2200.0)["kept"] and not M.load(RUNS)["open"] and sent == []
# a result for the inspector without --re closes the inspector's open task, never the orchestrator's own
IO.on = lambda: False; a, b = (M.send(x, "executor", "TASK", "t", runs=RUNS, hc=hc, now=2300.0)["id"] for x in ("inspector", "orchestrator")); IO.on = lambda: True
got = M.send("executor", "inspector", "RESULT", "done", runs=RUNS, hc=hc, now=2400.0)
assert got["closed"] == [a] and set(M.load(RUNS)["open"]) == {b} and sent[-1][1] == "orchestrator", got
M.send("executor", "orchestrator", "RESULT", "done", runs=RUNS, hc=hc, now=2500.0); assert not M.load(RUNS)["open"]
import contextlib, io
err = io.StringIO()
with contextlib.redirect_stderr(err): rc = M.main(["send", "inspector", "ASK", "NEEDS OWNER: x", "--from", "orchestrator"])
assert rc == 2 and "his card" in err.getvalue(), err.getvalue()

# nobody calls the silent inspector stuck, refreshes it or starts it
IO.on = lambda: False; M.send("executor", "inspector", "RESULT", "late", runs=RUNS, hc=lambda *a, **k: TA.raw(a, w, RUNS), now=3000.0)
late = time.time() + 2 * Q.STALE_S; told = []
IO.on = lambda: True; assert Q.tick(RUNS, told.append, now=late) is False and told == []
IO.on = lambda: False; assert Q.tick(RUNS, told.append, now=late) is True and len(told) == 1
T = lambda r, state="live": {"name": r, "state": state, "address": f"a-{r}", "argv": ["claude"]}
others = [T(r) for r in recover.CONTROL if r != "inspector"]
for ts in (others, others + [T("inspector", "finished")]):
    st = {}
    for k in range(3): plan, st = recover.control_plan(st, ts, 10000 + k * 60, off=("inspector",)); assert plan == [], plan
    assert recover.missing_control(ts, ("inspector",)) == []
plan, st = recover.control_plan(st, others, 20000); plan, st = recover.control_plan(st, others, 20060)
assert [p[0] for p in plan] == ["inspector"], "after the way back the watchdog starts it again"

# the watchdog's own steps, run for real with the setting on
import watchdog as W, control_health as CH
W._here = lambda *a: True; started = []; W.R.RUNS = RUNS; recover.start_control = lambda R, name, *a: started.append(name) or 0
IO.on = lambda: True
for k in range(3): W.check_control(others, now=30000 + 60 * k)
seen = []; CH.tick = lambda ts, *a, **k: seen.append([t["name"] for t in ts]); W.control_tick(others + [T("inspector")])
roles = []; handoff.tick = lambda d: roles.append((d["roles"], sorted(d["live"]))); W.handoff_tick(others + [T("inspector")])
assert started == [] and "inspector" not in seen[0] and "inspector" not in roles[0][0] + roles[0][1], (started, seen, roles)
IO.on = lambda: False; W.handoff_tick(others + [T("inspector")]); assert "inspector" in roles[1][0] and "inspector" in roles[1][1]
lines = []
base = dict(spaces=lambda: {}, control_space="c", worker_space="w", no_spaces=True, terminals=lambda: others, start=lambda n, s: started.append(n) or 0, clear=lambda a: True)
recover.start_tabs({**base, "off": lambda: ("inspector",)}, lines); assert started == []
recover.start_tabs(base, lines); assert started == ["inspector"]

# the stuck-item check reads no window of a role that is off; a machine move does not wait for it
import stuck_wire as SW
idle = [{**T(r), "status": "idle"} for r in recover.CONTROL]; SW.terminals = lambda R: [dict(t) for t in idle]; SW._tail = lambda R, addr: "Shall I go on?"; SW.pr_rows = lambda *a, **k: []; SW.label_state = lambda *a, **k: None
def asked():
    mem = {}; SW.sources(W, 50000, mem); return sorted(r["name"] for r in SW.sources(W, 50000 + 86400, mem)["roles"])
IO.on = lambda: False; assert asked() == sorted(recover.CONTROL), asked()
IO.on = lambda: True; assert asked() == sorted(set(recover.CONTROL) - {"inspector"}), asked()
sys.path.insert(0, str(HERE.parent / "move")); import switch, types
(RUNS / "watchdog.beat").write_text("x")
up = lambda ts: switch.Side.op_up(types.SimpleNamespace(runs=RUNS, _locks=lambda: {"watchdog"}, _live=lambda: ts))
assert up(others) and not up(others[1:])
IO.on = lambda: False; assert not up(others) and up(others + [T("inspector")])
print("ok #6835 inspector off")
