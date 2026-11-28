# Tests for the automatic control-session refresh (#924), fake hc, fake clock, fixture transcripts: python tools/runner/test_handoff_auto.py
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
os.environ["OREN_TEST"] = "1"
import calendar, json, sys, time
from pathlib import Path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import handoff as H, recover as RC

NOW = 1_800_000_000.0
def iso(t): return time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(t))
def asst(inp=1, cc=0, cr=0, side=False, t=NOW - 3600):
    return json.dumps({"type": "assistant", "isSidechain": side, "timestamp": iso(t), "message": {"usage": {"input_tokens": inp, "cache_creation_input_tokens": cc, "cache_read_input_tokens": cr, "output_tokens": 9}}})
def user(text, t, meta=False, tool=False):
    c = [{"type": "tool_result", "content": "x"}] if tool else text
    return json.dumps({"type": "user", "isMeta": meta, "timestamp": iso(t), "message": {"content": c}})
def write(p, lines): p.parent.mkdir(parents=True, exist_ok=True); p.write_text("\n".join(lines) + "\n", encoding="utf-8")

with tempfile.TemporaryDirectory() as t:
    t = Path(t)
    # ---- context_tokens
    f = t / "a.jsonl"
    write(f, [asst(1, 2, 3), asst(100, 0, 0, side=True)])
    assert H.context_tokens(f) == 6, "sum of the newest main-chain line; the sidechain line is ignored"
    write(f, [asst(10, 20, 300000), json.dumps({"type": "system", "subtype": "compact_boundary", "compactMetadata": {"preTokens": 507000}}), asst(5, 6, 7)])
    assert H.context_tokens(f) == 18, "after a compaction the small number"
    write(f, [asst(1, 1, 1), "{broken json", asst(2, 2, 2) + "x"])
    assert H.context_tokens(f) == 3, "broken lines skipped"
    assert H.context_tokens(t / "nope.jsonl") is None
    sub = t / "s" / "subagents" / "x.jsonl"; write(sub, [asst(9)])
    assert H.context_tokens(sub) is None, "a subagent transcript is not the main chain"
    write(f, [asst(1)] + [user("x" * 1000, NOW)] * 400 + [asst(4)])
    assert H.context_tokens(f) == 4, "reads only the tail of a big file"
    # ---- owner_last
    write(f, [user("hello", NOW - 7200), user("<hc from=inspector> x", NOW - 60), user("", NOW - 30, tool=True), user("meta", NOW - 20, meta=True)])
    assert abs(H.owner_last(f) - (NOW - 7200)) < 1, "hc, tool results and meta lines are not the owner"
    write(f, [asst(1)]); assert H.owner_last(f) is None

    # ---- refresh_due: every condition alone blocks
    ok = dict(tokens=400000, threshold=300000, status="done", status_ms=300000, idle_s=180, screen_still_s=200, owner_age_min=30, quiet_min=20)
    assert H.refresh_due(**ok) == ""
    for k, v in dict(tokens=1000, status="working", status_ms=1000, screen_still_s=10, owner_age_min=5, busy="busy", frozen=True, locked=True,
                     last_refresh_age_h=1, retry_in_s=60, disabled=True).items():
        assert H.refresh_due(**{**ok, k: v}), f"{k} must block"

    # ---- tick
    root = t / "proj"; runs = t / "runs"; runs.mkdir()
    cwd = {r: f"/w/{r}" for r in RC.CONTROL}
    def setup(tokens=400000, owner_min_ago=60, roles=("inspector",)):
        sess = {}
        for r in roles:
            sess[r] = {"session": f"s-{r}", "cwd": cwd[r], "started": 1}
            write(H.transcript_path(root, cwd[r], f"s-{r}"), [user("go", NOW - owner_min_ago * 60), asst(tokens)])
        return sess
    class Env:
        def __init__(self, sess, state="done", ms=400000, screen="same", busy="", frozen=False, locked=False, rc=0, roles=("inspector",)):
            self.__dict__.update(locals()); self.told, self.logs, self.refreshed, self.mem = [], [], [], {}
            self.sf = runs / "handoff.json"
        def d(self, now):
            return dict(roles=list(RC.CONTROL), live={r: "addr-" + r for r in self.roles}, cfg={}, now=now, sessions=self.sess, root=root, cwd=lambda r: cwd[r],
                        known={}, classify=lambda p, k: "other", get=lambda a: {"status": {"state": self.state, "status_ms": self.ms}}, read=lambda a: self.screen,
                        busy=lambda *a: self.busy, frozen=self.frozen, locked=self.locked, refresh=self.refresh, tell=lambda to, x: self.told.append((to, x)),
                        log=self.logs.append, state_file=self.sf, mem=self.mem)
        def refresh(self, role): self.refreshed.append(role); return self.rc, f"refresh {role}"
        def run(self, now): return H.tick(self.d(now))
    def due_env(**k):
        sess = setup(roles=k.get("roles", ("inspector",)))
        e = Env(sess, **k); e.run(NOW - 400)    # first tick: records the screen hash
        return e
    e = due_env(); e.run(NOW); assert e.refreshed == ["inspector"], "long + idle + quiet -> exactly one refresh"
    assert any("refreshed inspector at 400k tokens" in l for l in e.logs)
    e = Env(setup()); e.run(NOW); assert not e.refreshed, "screen not seen unchanged for 180 s yet"
    e = due_env(); e.sess = setup(owner_min_ago=5); e.run(NOW); assert not e.refreshed, "owner message 5 min ago"
    e = due_env(); e.screen = "typing"; e.run(NOW); assert not e.refreshed, "screen changed"
    e = due_env(state="working"); e.run(NOW); assert not e.refreshed, "status working"
    e = due_env(busy="executor has a running task in its queue", roles=("executor",)); e.sess = setup(roles=("executor",)); e.run(NOW); assert not e.refreshed, "running row"
    e = due_env(); sub = H.transcript_path(root, cwd["inspector"], "s-inspector").with_suffix("") / "subagents" / "a.jsonl"; write(sub, [asst(1)])
    os.utime(sub, (time.time() - 120, time.time() - 120)); e.run(time.time()); assert not e.refreshed, "subagent transcript changed 2 min ago"
    e = due_env(); e.sf.write_text(json.dumps({"inspector": NOW - 3600}), encoding="utf-8"); e.run(NOW); assert not e.refreshed, "refreshed 1 h ago"
    e = due_env(); e.frozen = True; e.run(NOW); assert not e.refreshed, "frozen"
    e = due_env(roles=("orchestrator", "inbox")); e.sess = setup(roles=("orchestrator", "inbox")); e.run(NOW - 400); e.run(NOW)
    assert e.refreshed == ["orchestrator"], "two roles due -> one per tick"
    e.sf.write_text("{}", encoding="utf-8"); e.run(NOW + 1); assert e.refreshed == ["orchestrator", "inbox"] or e.refreshed == ["orchestrator", "orchestrator"]
    e = due_env(); e.run(NOW); e2 = Env(setup(tokens=1000)); e2.run(NOW); assert not e2.refreshed, "short context"
    e = Env(setup()); e.cfg = None
    d = e.d(NOW); d["cfg"] = {"handoff_auto": False}; assert H.tick(d) == "" and not e.refreshed, "handoff_auto=false"

    # ---- failures: backoff 1 h, 2 h, alarm after 2, off until a manual refresh works
    e = due_env(rc=3); e.run(NOW); assert e.refreshed == ["inspector"] and not e.told
    e.run(NOW + 1800); assert len(e.refreshed) == 1, "backoff 1 h"
    e.run(NOW + 3700); assert len(e.refreshed) == 2, "retry after 1 h"
    assert len([x for x in e.told if "HANDOFF ALARM" in x[1]]) == 1 and e.told[-1][0] == "orchestrator", "alarm after 2 failures (the orchestrator for the inspector)"
    e.run(NOW + 3700 + 3 * 3600 * 10); assert len(e.refreshed) == 2, "off after 2 failures"
    st = json.loads(e.sf.read_text()); assert st["_auto"]["inspector"]["disabled"]
    st["inspector"] = NOW + 3700 + 3 * 3600 * 10 - 10000; e.sf.write_text(json.dumps(st))   # a manual refresh that worked
    e.rc = 0; e.run(NOW + 3700 + 3 * 3600 * 10 + 6 * 3600); assert len(e.refreshed) == 3, "manual refresh worked: auto is back"
    # success: the state keeps the role time written by refresh()
    e = due_env(roles=("orchestrator",)); e.sess = setup(roles=("orchestrator",)); e.run(NOW - 400); e.run(NOW)
    assert e.refreshed == ["orchestrator"]

    # ---- find_transcript: hand-started session
    hand = t / "hand"; hp = H.transcript_path(hand, "/w/x", "old"); write(hp, [user(RC.EXECUTOR_PROMPT, NOW - 100), asst(1)])
    import usage_entities as UE
    known = {"executor": RC.EXECUTOR_PROMPT, "inbox": RC.INBOX_PROMPT}
    os.utime(hp, (NOW - 100, NOW - 100))
    assert H.find_transcript("executor", {}, hand, "/w/x", NOW, known, UE.classify) == hp
    assert H.find_transcript("inbox", {}, hand, "/w/x", NOW, known, UE.classify) is None, "first prompt is another role"
    assert H.find_transcript("executor", {}, hand, "/w/x", NOW + 1000, known, UE.classify) is None, "not changed in the last 10 min"

    # ---- --session-id in the argv, control_sessions.json written
    for r in RC.CONTROL:
        cw, argv = RC.control_argv(r, "/mc", "/pd", session_id="uuid-1")
        assert argv[argv.index("--session-id") + 1] == "uuid-1" and "oren-" + r in argv and argv[-1].startswith(RC.HANDOFF_LINE.split("{")[0])
    assert "--session-id" not in RC.control_argv("inbox", "/mc", "/pd")[1]
    RC.record_session(runs, "inbox", "uuid-1", "/mc", now=5)
    assert json.loads((runs / "control_sessions.json").read_text())["inbox"] == {"session": "uuid-1", "cwd": "/mc", "started": 5}
    assert H.slug(r"C:\work\Oren_study\a") == "C--work-Oren-study-a"
print("test_handoff_auto: ok")
