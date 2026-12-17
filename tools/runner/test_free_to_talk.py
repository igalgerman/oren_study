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

# 3. #3344: the first-line check is replaced by msg.py: runner.hc no longer opens an ask, the watchdog step is msg_tick
import runner as R, watchdog as W, json, time as _t
RUNS = Path(R.RUNS); assert str(RUNS) == os.environ["RUNNER_RUNS"]
real_run = R.run
R.run = lambda cmd, **k: (0, "")
try: R.hc("send", "orchestrator", "where are the idle lanes?", timeout=30)
finally: R.run = real_run
assert A.load(RUNS).get("open", {}) == {} and A.TRACKED == (), "no first-line ask any more"
assert not hasattr(W, "answer_tick") and hasattr(W, "msg_tick")
alarms = []
# the alarm itself: alerts.raise_alarm with the silent orchestrator as unreachable (owner push + inspector), plus Slack + Dot
got, posts = [], []
out = W.answer_alarm("ROLE-SILENT", "orchestrator", "ALARM text", raise_alarm=lambda *a, **k: (got.append((a, k)), "fallback")[1], post=lambda t: (posts.append(t), True)[1])
assert out == ("fallback", True) and got[0][0] == ("ROLE-SILENT", "orchestrator", "ALARM text") and got[0][1]["orch_state"] == "silent" and posts == ["ALARM text"], (out, got, posts)
import alerts as AL
pushed, ins = [], []
assert AL.raise_alarm("ROLE-SILENT", "orchestrator", "ALARM text", path=Path(T.mkdtemp()) / "a.json", orch_state="silent", health={}, tell=lambda t: 0,
                      inspector=lambda t: ins.append(t), push=lambda t, s=False: pushed.append(t), inspector_state="live", digest_h=0) == "fallback"
assert pushed and ins == [AL.COPY_NOTE + "ALARM text"], (pushed, ins)
# 4. #3441: the first answer is the real reply to the message, also a few seconds after it (times kept to the sub-second, not truncated)
import handoff as _H
def _iso(t): return _t.strftime("%Y-%m-%dT%H:%M:%S", _t.gmtime(int(t))) + ("%.3f" % (t % 1))[1:] + "Z"
def _line(t, kind, text="x"): return {"timestamp": _iso(t), "type": kind, "message": {"content": text}}
B = 1_800_000_000.0            # the message was taken in at B + 0.9 (the ask is recorded after the delivery)
def _chat(start, reply, later_start=B + 600, later_reply=B + 606):
    return [_line(start, "user"), _line(reply, "assistant"), _line(B + 21, "assistant"), _line(later_start, "user"), _line(later_reply, "assistant")]
since = B + 0.9
# reply 4 s later, turn start line stamped just BEFORE the ask time (same second / earlier fraction): the real reply counts, not the later turn
for start in (B + 0.2, B + 0.95, B - 1.5):
    assert A.first_answer(_chat(start, B + 4.3), since, _H._epoch) is not None
    assert abs(A.first_answer(_chat(start, B + 4.3), since, _H._epoch) - (B + 4)) <= 1, start      # the stock epoch parser truncates to the second
# minute boundary: ask at xx:59.6, turn start xx:59.4, reply at the next minute
mb = B - (B % 60) + 59.6
assert A.first_answer([_line(mb - 0.2, "user"), _line(mb + 3.1, "assistant"), _line(mb + 600, "user"), _line(mb + 604, "assistant")], mb, _H._epoch) < mb + 4
# a truly unanswered message: no assistant line after its turn start -> None (and tick alarms)
assert A.first_answer([_line(B + 0.5, "user")], since, _H._epoch) is None
assert A.first_answer([], since, _H._epoch) is None
# tick(): the logged time is the time to the first real reply, and nothing alarms
rr = Path(T.mkdtemp()); st = {"open": {"orchestrator": since}}; A.save(st, rr)
al = []
out = A.tick(rr, {"orchestrator": "t"}, lambda *a: al.append(a), now=B + 700, epoch=_H._epoch, tail=lambda path: _chat(B + 0.2, B + 4.3))
assert al == [] and out["alarmed"] == [] and len(out["answered"]) == 1 and out["answered"][0][1] < 6, (al, out)
assert "SLOW" not in (rr / A.LOG).read_text(encoding="utf-8"), (rr / A.LOG).read_text(encoding="utf-8")
rr2 = Path(T.mkdtemp()); A.save({"open": {"orchestrator": since}}, rr2)
out = A.tick(rr2, {"orchestrator": "t"}, lambda *a: al.append(a), now=B + 700, epoch=_H._epoch, tail=lambda path: [_line(B - 100, "user"), _line(B - 99, "assistant")])
assert out["alarmed"] == ["orchestrator"] and len(al) == 1, "a truly unanswered message still alarms"
print("OK first answer #3441")
print("OK free to talk")
