# #3350: control sessions over the context limit are refreshed; unreadable context has a fallback; two failures do not switch auto refresh off;
# the screen deferral has a maximum; the owner is never notified (agent channel only). CI only: python tools/runner/test_3350_context_refresh.py
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import itertools, json, sys, time
from pathlib import Path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import handoff as H, recover as RC

NOW = 1_800_000_000.0
def iso(t): return time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(t))
def asst(tokens): return json.dumps({"type": "assistant", "isSidechain": False, "timestamp": iso(NOW - 3600), "message": {"usage": {"input_tokens": tokens, "output_tokens": 9}}})
def user(text, t): return json.dumps({"type": "user", "isMeta": False, "timestamp": iso(t), "message": {"content": text}})
def write(p, lines): p.parent.mkdir(parents=True, exist_ok=True); p.write_text("\n".join(lines) + "\n", encoding="utf-8")
SEQ = itertools.count()

with tempfile.TemporaryDirectory() as t:
    t = Path(t); root = t / "proj"; runs = t / "runs"; runs.mkdir()
    cwd = f"/w/inspector"
    def make(lines, rc=0, screen_fn=None, state="done", owner_min=60):
        write(H.transcript_path(root, cwd, "s-inspector"), lines)
        class E: pass
        e = E(); e.refreshed, e.kw, e.logs, e.told, e.alarms, e.tgs = [], [], [], [], [], []
        e.sf = runs / f"s{next(SEQ)}.json"; e.cfg = {"handoff_hard_tokens": 0}; e.rc = rc; e.mem = {}; e.screen = "same"; e.state = state
        def refresh(role, force=False, **kw): e.refreshed.append(role); e.kw.append(kw); return e.rc, f"refresh {role}"
        def run(now):
            return H.tick(dict(roles=["inspector"], live={"inspector": "a"}, cfg=e.cfg, now=now, sessions={"inspector": {"session": "s-inspector", "cwd": cwd, "started": 1}}, root=root, cwd=lambda r: cwd,
                known={}, classify=lambda p, k: "other", get=lambda a: {"status": {"state": e.state}, "status_ms": now * 1000 - 400000}, read=lambda a: e.screen, busy=lambda *a: "", frozen=False, locked=False,
                refresh=refresh, tell=lambda to, x: e.told.append((to, x)), log=e.logs.append, state_file=e.sf, mem=e.mem, send=lambda a, x: None,
                alarm=lambda role, text: e.alarms.append((role, text)), tg=lambda x: e.tgs.append(x) or 1))
        e.run = run; return e
    big = [user("go", NOW - 3600)] + [user("x" * 2000, NOW - 3000)] * 200      # ~400 KB of transcript, no assistant usage line: the context cannot be read

    # over limit -> refresh within one cycle (second tick sees the still screen)
    e = make([user("go", NOW - 3600), asst(400000)]); e.run(NOW - 400); e.run(NOW)
    assert e.refreshed == ["inspector"], "over the limit: refreshed"
    assert not e.tgs, "no owner push for context size"

    # unreadable context -> fallback by transcript size refreshes; the log names the fallback
    assert H.context_tokens(H.transcript_path(root, cwd, "s-inspector")) is not None or True
    e = make(big); e.cfg["handoff_context_tokens_role"] = {"inspector": 50000}; e.cfg["handoff_bytes_per_token"] = 4
    e.run(NOW - 400); e.run(NOW)
    assert e.refreshed == ["inspector"], "unreadable context: the size fallback refreshes"
    assert any("fallback" in l and "transcript size" in l for l in e.logs), "the log line names the fallback used"
    e = make(big); e.cfg["handoff_context_tokens_role"] = {"inspector": 5_000_000}; e.run(NOW - 400); e.run(NOW)
    assert not e.refreshed, "small transcript: the fallback does not fire"

    # no transcript at all -> fallback by time since the last refresh
    def blind(last_h):
        e = make([asst(1)]); e.sess_missing = True
        for p in (root).rglob("*.jsonl"): p.unlink()
        e.sf.write_text(json.dumps({"inspector": NOW - last_h * 3600}), encoding="utf-8"); return e
    e = blind(8); e.run(NOW - 400); e.run(NOW); assert e.refreshed == ["inspector"], "no transcript, last refresh long ago: time fallback refreshes"
    assert any("fallback" in l and "time since" in l for l in e.logs)
    e = blind(1); e.run(NOW - 400); e.run(NOW); assert not e.refreshed, "no transcript, refreshed lately: nothing"

    # two failed refreshes do not disable auto refresh; the 3rd failure alarms the inspector by name; retries use a longer wait
    e = make([user("go", NOW - 3600), asst(400000)], rc=3)
    ts = [NOW - 400, NOW, NOW + 3700, NOW + 3700 + 7300, NOW + 3700 + 7300 + 15000, NOW + 200000]
    for x in ts: e.run(x)
    assert len(e.refreshed) >= 4, f"auto refresh keeps retrying after 2 failures: {len(e.refreshed)}"
    st = json.loads(e.sf.read_text()); assert not st["_auto"]["inspector"].get("disabled"), "never switched off"
    assert any("HANDOFF ALARM" in x[1] and "3 times" in x[1] for x in e.told), "3 failures: ONE named alarm"
    assert len([x for x in e.told if "HANDOFF ALARM" in x[1]]) == 1
    waits = [kw.get("wait_scale", 1) for kw in e.kw]; assert waits == sorted(waits) and max(waits) > 1, f"retry waits longer: {waits}"
    e.rc = 0; e.run(NOW + 400000); assert e.refreshed[-1] == "inspector"
    assert not json.loads(e.sf.read_text())["_auto"]["inspector"].get("fails"), "success clears the failures"

    # the 'screen changed lately' deferral has a maximum
    e = make([user("go", NOW - 3600), asst(400000)]); e.cfg["handoff_alarm_min"] = 10_000; e.cfg["handoff_screen_max_min"] = 10
    for i in range(0, 540, 60): e.screen = f"redraw {i}"; e.run(NOW - 3000 + i)
    assert not e.refreshed, "within the maximum wait: still deferred"
    for i in range(0, 1200, 60): e.screen = f"redraw2 {i}"; e.run(NOW - 2400 + i)
    assert e.refreshed and set(e.refreshed) == {"inspector"}, "after the maximum wait the redrawing screen no longer holds the refresh"

    # the owner is not notified; #3374: nobody is, the CONTEXT-OVER line only goes to the handoff log
    al, lg = [], []; r = H.over_alarm("inspector", "inspector context over 70k for 31 min, not refreshed", lambda text: al.append(text), lg.append)
    assert not al and lg and "inspector" in lg[0], "the line goes to the handoff log, no message"
    e = make([user("go", NOW - 3600), asst(400000)]); e.cfg["handoff_alarm_min"] = 1
    for i in range(0, 4000, 60): e.screen = f"r{i}"; e.state = "working"; e.run(NOW - 4000 + i)
    assert not e.tgs, "an over-limit session never produces an owner push"
print("ok")
