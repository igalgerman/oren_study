"""#2471: waiting sessions save a checkpoint and stop; an event resumes them at the right step with the same model. Run: python3 tools/runner/test_waitcp.py"""
import os, tempfile; RUNS = tempfile.mkdtemp(prefix="runs-test-"); os.environ["RUNNER_RUNS"] = RUNS; os.environ["OREN_TEST"] = "1"
import json
from pathlib import Path
import waitcp as W

# the three kinds are named
assert W.KINDS == ("idle_review", "parked_question", "waiting_ci")

# a waiting session saves a checkpoint and may stop; the checkpoint says what it waits for and the model
cp = W.save(7, "idle_review", waits_for="verdict", state={"pr": 70, "head": "abc1234"}, model="opus", runs=RUNS)
assert cp["kind"] == "idle_review" and cp["model"] == "opus"
assert W.should_stop({"state": "waiting", "kind": "idle_review"}, checkpoint_saved=True)

# a session that is not waiting is never stopped (working, unknown kind, no checkpoint yet)
assert not W.should_stop({"state": "working", "kind": "idle_review"}, checkpoint_saved=True)
assert not W.should_stop({"state": "waiting", "kind": "something_else"}, checkpoint_saved=True)
assert not W.should_stop({"state": "waiting", "kind": "waiting_ci"}, checkpoint_saved=False), "no checkpoint, no stop"
assert not W.should_stop({}, checkpoint_saved=True) and not W.should_stop(None, checkpoint_saved=True)

# fake events resume at the right step, same reviewer model
r = W.on_event(7, {"type": "verdict", "verdict": "VERDICT: PASS"}, runs=RUNS)
assert r["step"] == "merge" and r["model"] == "opus" and r["from"] == "checkpoint"
assert not (Path(RUNS) / "7" / W.FILE).exists(), "a checkpoint is used once"
W.save(8, "idle_review", "verdict", {"pr": 80}, "opus", runs=RUNS)
assert W.on_event(8, {"type": "verdict", "verdict": "VERDICT: FIX a; b"}, runs=RUNS)["step"] == "fix"
W.save(9, "waiting_ci", "ci", {"pr": 90}, "sonnet", runs=RUNS)
assert W.on_event(9, {"type": "ci", "result": "failure"}, runs=RUNS)["step"] == "fix"
W.save(9, "waiting_ci", "ci", {"pr": 90}, "sonnet", runs=RUNS)
assert W.on_event(9, {"type": "ci", "result": "success"}, runs=RUNS)["step"] == "review"
W.save(10, "parked_question", "owner_answer", {}, "sonnet", runs=RUNS)
r = W.on_event(10, {"type": "owner_answer", "text": "yes"}, runs=RUNS)
assert r["step"] == "worker" and r["model"] == "sonnet"

# a lost or broken checkpoint is rebuilt from the issue / PR and never blocks
assert W.on_event(11, {"type": "verdict", "verdict": "VERDICT: PASS"}, runs=RUNS,
                  rebuild=lambda n: {"kind": "idle_review", "model": "opus", "pr": 110})["from"] == "rebuilt"
p = Path(RUNS) / "12"; p.mkdir(); (p / W.FILE).write_text("{not json", encoding="utf-8")
r = W.on_event(12, {"type": "ci", "result": "failure"}, runs=RUNS, rebuild=lambda n: {"kind": "waiting_ci", "model": "sonnet"})
assert r["step"] == "fix" and r["from"] == "rebuilt"
def boom(n): raise RuntimeError("gh down")
r = W.on_event(13, {"type": "verdict", "verdict": "VERDICT: PASS"}, runs=RUNS, rebuild=boom)
assert r["step"] == "review" and r["from"] == "default", "no checkpoint, no rebuild: start at the safe step, never block"
assert W.on_event(14, {"type": "weird"}, runs=RUNS)["step"] == "review"

# measure: tokens per day per kind, counts only, from usage records
rec = [{"ts": 100, "wait": "idle_review", "tokens": 50}, {"ts": 200, "wait": "idle_review", "tokens": 25},
       {"ts": 300, "wait": "waiting_ci", "tokens": 10}, {"ts": 400, "tokens": 999}, {"ts": 5, "wait": "waiting_ci", "tokens": 1}]
m = W.tokens_by_kind(rec, since=50)
assert m == {"idle_review": 75, "parked_question": 0, "waiting_ci": 10}, m
assert "idle_review 75" in W.line(m) and "no message text" not in W.line(m)
print("test_waitcp: ok")
