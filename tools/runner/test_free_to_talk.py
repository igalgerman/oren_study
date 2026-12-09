"""#3205: every role stays free to talk. Run: python3 tools/runner/test_free_to_talk.py"""
import os, sys, tempfile
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
sys.argv.append("--dry-run"); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import startup as S, recover as C, role_answer as A, tempfile as T
from pathlib import Path

# 1. the startup check: every role's instructions carry the rule
assert S.RULE_MARK in C.ORCH_PROMPT + Path(S.ROOT, "ORCHESTRATOR.md").read_text(encoding="utf-8")
assert S.free_missing() == [], S.free_missing()
d = Path(T.mkdtemp()); (d / "docs/roles").mkdir(parents=True)
for f in ("ORCHESTRATOR.md", "docs/roles/EXECUTOR.md", "docs/roles/INSPECTOR_HANDOFF.template.md", "docs/agents/free-to-talk.md"): (d / f).parent.mkdir(parents=True, exist_ok=True); (d / f).write_text("x")
miss = S.free_missing(d)
assert sorted(m.split(":")[0] for m in miss) == ["docs", "executor", "inspector", "orchestrator"], miss
assert S.free_missing(d, prompts={}) == miss
# every real prompt must fail the check when it loses the rule
for name, text in S.rule_prompts().items():
    assert S.RULE_MARK in text, name
    bad = S.free_missing(prompts={**S.rule_prompts(), name: text.replace(S.RULE_MARK, "")})
    assert bad == [f"{name}: prompt lacks '{S.RULE_MARK}'"], (name, bad)
assert set(S.rule_prompts()) == {"inbox prompt", "orchestrator prompt", "inspector prompt", "governor TALK", "governor PROMPT", "governor hourly"}
assert S.main(["free"]) == 0

# 2. first answer within 2 min, alarm at 5 min without any answer
now = 10000.0
asks = {"orchestrator": now - 400, "executor": now - 100}
assert A.late(asks, now) == ["orchestrator"]
assert A.late({"x": now - 299}, now) == []
st = {}; A.ask(st, "executor", 50.0); A.answer(st, "executor", 130.0)
assert st.get("lat") == [("executor", 80.0)] and "executor" not in st["open"]
assert A.slow([("executor", 80.0), ("inspector", 130.0)]) == ["inspector"]

# 3. live wiring (orchestrator first): the real hc send path opens an ask, the watchdog tick logs the first answer, 5 min silent -> ONE alarm
import runner as R, watchdog as W, handoff as H, json, time as _t
RUNS = Path(R.RUNS); assert str(RUNS) == os.environ["RUNNER_RUNS"]
def iso(e): return _t.strftime("%Y-%m-%dT%H:%M:%S.000Z", _t.gmtime(e))
def logl(): p = RUNS / A.LOG; return p.read_text(encoding="utf-8").splitlines() if p.exists() else []
real_run, sent = R.run, []
R.run = lambda cmd, **k: (sent.append(cmd), (0, ""))[1]
try:
    R.hc("send", "orchestrator", "where are the idle lanes?", timeout=30)
    R.hc("send", "executor", "x", timeout=30)                       # not rolled out yet: no ask
finally: R.run = real_run
st = A.load(RUNS); assert set(st["open"]) == {"orchestrator"}, st
assert A.on_send(RUNS, "orchestrator", 1) is False                   # not delivered: no ask
t0 = st["open"]["orchestrator"]
orch = [{"name": "orchestrator", "state": "live"}]
busy = [{"type": "assistant", "timestamp": iso(t0 + 5), "message": {"content": [{"type": "tool_use"}]}}]          # the busy turn goes on: no answer
took = [{"type": "user", "timestamp": iso(t0 + 40), "message": {"content": "<hc from=watchdog> where are the idle lanes?"}},
        {"type": "assistant", "timestamp": iso(t0 + 70), "message": {"content": [{"type": "text", "text": "two idle"}]}}]
alarms = []
def tr(objs): return lambda role, now: (Path(T.mkdtemp()) / "t.jsonl").__str__() if objs is not None else None
def run_tick(objs, now):
    real = H._tail; H._tail = lambda p: objs or []
    try: return W.answer_tick(orch, find=tr(objs), alarm=lambda *a: alarms.append(a), now=now)
    finally: H._tail = real
r = run_tick(busy, t0 + 60)
assert r == {"answered": [], "alarmed": []} and logl() == [], (r, logl())
r = run_tick(busy + took, t0 + 90)
assert [x for x, _ in r["answered"]] == ["orchestrator"] and 69 <= r["answered"][0][1] <= 70, r      # transcript times are whole seconds
assert len(logl()) == 1 and logl()[0].split(" ", 3)[3] in ("orchestrator first answer 69s", "orchestrator first answer 70s"), logl()
assert "orchestrator" not in A.load(RUNS)["open"] and alarms == []
# silent for 5 min -> ONE alarm (rule ROLE-SILENT, subject the role), a second tick sends no second one
A.on_send(RUNS, "orchestrator", 0, now=t0 + 1000)
r = run_tick(busy, t0 + 1000 + 299); assert r["alarmed"] == [] and alarms == []
r = run_tick(busy, t0 + 1000 + 301); assert r["alarmed"] == ["orchestrator"] and len(alarms) == 1, (r, alarms)
assert alarms[0][0] == "ROLE-SILENT" and alarms[0][1] == "orchestrator" and "5 min" in alarms[0][2], alarms
assert logl()[-1].endswith(" orchestrator no answer 5 min ALARM"), logl()
run_tick(busy, t0 + 1000 + 600); assert len(alarms) == 1, alarms
# a role that is not running drops its ask (the restart check owns it)
assert W.answer_tick([], find=tr(busy), alarm=lambda *a: alarms.append(a), now=t0 + 2000)["alarmed"] == [] and A.load(RUNS)["open"] == {}
# the alarm itself: alerts.raise_alarm with the silent orchestrator as unreachable (owner push + inspector), plus Slack + Dot
got, posts = [], []
out = W.answer_alarm("ROLE-SILENT", "orchestrator", "ALARM text", raise_alarm=lambda *a, **k: (got.append((a, k)), "fallback")[1], post=lambda t: (posts.append(t), True)[1])
assert out == ("fallback", True) and got[0][0] == ("ROLE-SILENT", "orchestrator", "ALARM text") and got[0][1]["orch_state"] == "silent" and posts == ["ALARM text"], (out, got, posts)
import alerts as AL
pushed, ins = [], []
assert AL.raise_alarm("ROLE-SILENT", "orchestrator", "ALARM text", path=Path(T.mkdtemp()) / "a.json", orch_state="silent", health={}, tell=lambda t: 0,
                      inspector=lambda t: ins.append(t), push=lambda t, s=False: pushed.append(t), inspector_state="live", digest_h=0) == "fallback"
assert pushed and ins == ["ALARM text"], (pushed, ins)
print("OK free to talk")
