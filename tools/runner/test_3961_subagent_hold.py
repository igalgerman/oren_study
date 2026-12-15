# #3961: a control session with a running sub-agent is never restarted/handed over; the refresh waits and happens by itself when the sub-agent ends;
# a wait longer than the bound raises ONE alarm. CI only: python tools/runner/test_3961_subagent_hold.py
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import itertools, json, sys, time
from pathlib import Path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import handoff as H, recover as RC

NOW = 1_800_000_000.0
def iso(t): return time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(t))
def asst(tokens): return json.dumps({"type": "assistant", "isSidechain": False, "timestamp": iso(NOW - 3600), "message": {"usage": {"input_tokens": tokens, "output_tokens": 9}}})
def user(text, t): return json.dumps({"type": "user", "isMeta": False, "timestamp": iso(t), "message": {"content": text}})
SEQ = itertools.count()

# --- seam 1: recover.refresh (the ONE restart path, also `recover.py refresh <role>`): a sub-agent on the screen holds it, forced or not
def kills():
    ks = []
    def hc(*a):
        ks.append(a); return (0, SCREEN[0])
    return ks, hc
SCREEN = [""]
with tempfile.TemporaryDirectory() as t:
    t = Path(t); live = t / "state.md"; live.write_text("x")
    def go(screen, **kw):
        SCREEN[0] = screen; ks, hc = kills()
        r = RC.refresh("inspector", dict(hc=hc, find=lambda r: {"address": "a", "status": "done"}, start=lambda r: 0, live_file=live, queue="", patterns=None, wait_min=0.01,
            now=lambda: NOW, sleep=lambda s: os.utime(live, (NOW, NOW)), tell=lambda *a: None, log=lambda m: None, state_file=t / "x.json", owner_last=lambda: None, **kw))
        return r, ks
    for kw in ({}, {"force": True}, {"mid_turn": True, "sent_at": NOW - 200}):
        (rc, line), ks = go("2 agents running\n> ", **kw)
        assert rc == 4 and "sub-agent" in line, (kw, rc, line)
        assert not any(a[0] in ("kill", "send") for a in ks), f"{kw}: nothing killed or typed while a sub-agent runs: {ks}"
    (rc, line), ks = go("1 local agent running", force=True); assert rc == 4, "the screen wording 'local agent' counts"
    (rc, line), ks = go("all quiet\n> ", force=True); assert rc == 0 and any(a[0] == "kill" for a in ks), "sub-agent ended: the refresh goes through"
    (rc, line), ks = go("2 agents running", subagent=lambda: False, force=True); assert rc == 4, "screen sub-agent holds even if the transcript says none"
    (rc, line), ks = go("quiet", subagent=lambda: True, force=True); assert rc == 4, "the transcript signal holds too"

# --- seam 2: handoff.tick (auto path): hold while a sub-agent runs, restart by itself after, ONE alarm after the bound
with tempfile.TemporaryDirectory() as t:
    t = Path(t); root = t / "proj"; runs = t / "runs"; runs.mkdir(); cwd = "/w/inspector"
    tp = H.transcript_path(root, cwd, "s-inspector"); tp.parent.mkdir(parents=True)
    tp.write_text("\n".join([user("go", NOW - 3600), asst(400000)]) + "\n")
    subd = tp.with_suffix("") / "subagents"; subd.mkdir(parents=True); sub = subd / "agent-1.jsonl"; sub.write_text("{}\n")
    class E: pass
    e = E(); e.refreshed, e.logs, e.alarms, e.told = [], [], [], []; e.sf = runs / "h.json"; e.mem = {}
    e.cfg = {"handoff_hard_tokens": 0, "handoff_alarm_min": 10_000, "handoff_subagent_max_min": 30}
    def run(now):
        return H.tick(dict(roles=["inspector"], live={"inspector": "a"}, cfg=e.cfg, now=now, sessions={"inspector": {"session": "s-inspector", "cwd": cwd, "started": 1}}, root=root, cwd=lambda r: cwd,
            known={}, classify=lambda p, k: "other", get=lambda a: {"status": {"state": "done"}, "status_ms": now * 1000 - 400000}, read=lambda a: "same", busy=lambda *a: "", frozen=False, locked=False,
            refresh=lambda role, force=False, **kw: (e.refreshed.append(role), (0, "ok"))[1], tell=lambda to, x: e.told.append((to, x)), log=e.logs.append, state_file=e.sf, mem=e.mem, send=lambda a, x: None,
            alarm=lambda role, text: e.alarms.append((role, text)), tg=lambda x: 1))
    def touch(now): os.utime(sub, (now, now))
    for i in range(0, 20 * 60, 60): touch(NOW + i); run(NOW + i)
    assert not e.refreshed, "a running sub-agent (its transcript changes): the refresh is held"
    assert any("sub-agent" in l for l in e.logs), "the log names the reason"
    assert not e.alarms, "within the bound: no alarm"
    for i in range(20 * 60, 50 * 60, 60): touch(NOW + i); run(NOW + i)
    assert not e.refreshed, "still held after the bound (a hung sub-agent never forces a kill)"
    al = [a for a in e.alarms + [(r, x) for r, x in e.told] if "sub-agent" in str(a[1])]
    assert len(al) == 1 and "inspector" in al[0][1], f"one named alarm after the bound: {e.alarms} {e.told}"
    run(NOW + 50 * 60 + 400); run(NOW + 50 * 60 + 800)      # the sub-agent file goes quiet (> 5 min): the pending refresh happens by itself
    assert e.refreshed and set(e.refreshed) == {"inspector"}, "sub-agent ended: the pending refresh happens by itself"

# --- the handoff text states the rule
for txt in (RC.handoff_now_text("inspector", "/w/handoff.py"), H.HANDOFF_NOW.format(role="inspector")):
    assert "sub-agent" in txt, txt
print("ok #3961")
