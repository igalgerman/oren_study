"""#4204: the watchdog's handoff_tick must not wait for the handoff file inside the loop. In nowait mode `recover.refresh` asks (HANDOFF NOW),
saves a pending record and returns rc 5 at once; a later tick resumes the wait (no second ask) and completes the refresh. `handoff.tick`
resumes a pending role first, whatever the due rules say.
Run: python3 tools/runner/test_handoff_nowait.py"""
import json, os, sys, tempfile, time
os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path
import recover as rc, handoff as H

q_idle = ""
def fake(role, tmp, write=False, status="done", step=60):
    ev, clk = [], [1000.0]
    live = Path(tmp) / f"{role}-state.md"; live.write_text("old", encoding="utf-8"); os.utime(live, (1, 1))
    def hc(*a):
        ev.append(a)
        if a[0] == "send" and write: live.write_text("new", encoding="utf-8"); os.utime(live, (5, 5))
        return 0, ""
    def sleep(n): ev.append(("sleep", n)); clk[0] += step
    qf = Path(tmp) / "queue.md"; qf.write_text(q_idle, encoding="utf-8")
    d = dict(hc=hc, find=lambda r: {"address": "t:9", "status": status}, start=lambda r: ev.append(("start", r)) or 0, live_file=live, queue=qf, patterns=[], wait_min=5,
             now=lambda: clk[0], sleep=sleep, tell=lambda to, t: ev.append(("tell", to, t)), log=lambda m: ev.append(("log", m)), state_file=Path(tmp) / "handoff.json", nowait=True)
    return d, ev, clk, live

def sent(ev): return [e for e in ev if e[0] == "send"]

with tempfile.TemporaryDirectory() as tmp:
    # 1. the role has not written yet: ask once, return rc 5 at once, NO sleep in the call, nothing killed
    d, ev, clk, live = fake("inbox", tmp)
    t0 = time.monotonic(); rc5, line = rc.refresh("inbox", d)
    assert rc5 == 5 and "waiting" in line, (rc5, line)
    assert not [e for e in ev if e[0] == "sleep"], "nowait must never sleep inside the call"
    assert len(sent(ev)) == 1 and "HANDOFF NOW" in sent(ev)[0][2]
    assert not [e for e in ev if e[0] in ("kill", "rm", "keep", "start")], ev
    assert rc.pending_roles(d["state_file"], clk[0]) == ["inbox"], "a pending record is kept"
    # 2. a later tick, still nothing written: rc 5 again, NO second ask
    clk[0] += 30; rc5, _ = rc.refresh("inbox", d)
    assert rc5 == 5 and len(sent(ev)) == 1, "the resume must not ask a second time"
    # 3. the role writes its handoff: the next tick completes the refresh (a refresh that needs several ticks still completes)
    live.write_text("new", encoding="utf-8"); os.utime(live, (5, 5)); clk[0] += 30
    r, line = rc.refresh("inbox", d)
    cmds = [e[0] for e in ev]
    assert r == 0 and cmds.index("keep") < cmds.index("kill") < cmds.index("rm") < cmds.index("start"), (r, ev)
    assert rc.pending_roles(d["state_file"], clk[0]) == [], "pending cleared after the restart"

    # 4. a role that never writes: past the first window one more ask, past the second window rc 3 (nothing killed), pending cleared
    d, ev, clk, live = fake("inspector", tmp)
    assert rc.refresh("inspector", d)[0] == 5
    clk[0] += 5 * 60 + 1; assert rc.refresh("inspector", d)[0] == 5 and len(sent(ev)) == 2, "ONE more ask after the first window"
    clk[0] += 5 * 60 + 1; r, line = rc.refresh("inspector", d)
    assert r == 3 and not [e for e in ev if e[0] in ("kill", "rm", "start")], (r, ev)
    assert rc.pending_roles(d["state_file"], clk[0]) == [], "a failed refresh leaves no pending record"
    assert not [e for e in ev if e[0] == "sleep"]

    # 5. a pending record older than its deadline + 10 min (watchdog was down) is dropped: the next call asks afresh
    d, ev, clk, live = fake("orchestrator", tmp)
    assert rc.refresh("orchestrator", d)[0] == 5
    clk[0] += 5 * 60 + 11 * 60
    assert rc.pending_roles(d["state_file"], clk[0]) == [], "stale pending ignored"
    assert rc.refresh("orchestrator", d)[0] == 5 and len(sent(ev)) == 2, "a fresh ask after a stale record"

    # 6. the blocking mode (recover.py refresh by hand) is unchanged: no nowait = waits (sleeps) and completes
    d, ev, clk, live = fake("executor", tmp, write=True); d["nowait"] = False
    assert rc.refresh("executor", d)[0] == 0

# 7. handoff.tick: a role with a pending refresh is resumed even when the due rules would hold it (owner active, screen changed)
now = 2_000_000.0
with tempfile.TemporaryDirectory() as t:
    t = Path(t); root = t / "proj"
    sess = {"inspector": {"session": "s-inspector", "cwd": "/w/inspector", "started": 1}}
    tr = H.transcript_path(root, "/w/inspector", "s-inspector"); tr.parent.mkdir(parents=True, exist_ok=True)
    ln = lambda o: json.dumps(o)
    tr.write_text("\n".join([ln({"type": "user", "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(now - 60)), "message": {"role": "user", "content": "go"}}),
                             ln({"type": "assistant", "message": {"role": "assistant", "usage": {"input_tokens": 400000, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0, "output_tokens": 1}}})]) + "\n", encoding="utf-8")
    calls, logs = [], []
    def env(pending):
        return dict(roles=["inspector"], live={"inspector": "t:1"}, cfg={"handoff_hard_tokens": 0}, now=now, sessions=sess, root=root, cwd=lambda r: "/w/inspector", known={}, classify=lambda p, k: "other",
                    get=lambda a: {"status": {"state": "working"}, "status_ms": 1000}, read=lambda a: "typing", busy=lambda *a: "", frozen=False, locked=False,
                    refresh=lambda role, force=False, **kw: (calls.append(role), (5, "refresh inspector: waiting for its handoff"))[1], tell=lambda to, x: None,
                    log=logs.append, state_file=t / "handoff.json", mem={}, pending=lambda: pending)
    H.tick(env([])); assert not calls, "owner active + working: not due, no refresh"
    H.tick(env(["inspector"])); assert calls == ["inspector"], "a pending role is resumed although it is not due"
    st = json.loads((t / "handoff.json").read_text()) if (t / "handoff.json").exists() else {}
    assert not (st.get("_auto") or {}).get("inspector", {}).get("fails"), "rc 5 is not a failure: no fail count, no backoff"
print("ok handoff nowait")
