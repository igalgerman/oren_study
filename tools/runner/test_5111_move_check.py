"""#5111: 48 h before / after the model aliases moved to 5.6: one KEEP or PIN BACK message; weights stay unless measured; nothing is changed.
Run: python3 tools/runner/test_5111_move_check.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import json
from pathlib import Path
import move_check as M

H, T = 3600.0, M.MOVED

def events(start, merges=20, first_fix=2, extra_fix=0, test_fail=1):
    """48 h from `start`: `merges` issues, each with a first review, a test and a merge."""
    out, n = [], int(start // H)
    for i in range(merges):
        t, issue = start + (i + 1) * 47 * H / merges, n + i
        out.append({"ts": t - 40, "issue": issue, "event": "review_fix" if i < first_fix else "review_pass", "review_model": "opus"})
        out += [{"ts": t - 30 + k, "issue": issue, "event": "review_fix"} for k in range(extra_fix)]
        out.append({"ts": t - 20, "issue": issue, "event": "test_fail" if i < test_fail else "test_pass"})
        out.append({"ts": t, "issue": issue, "event": "merged"})
    return out

def hist(sonnet_w=0.2, opus_w=0.4, per_side=(24, 24)):
    """hourly samples over both windows; the week meter rises by the lanes busy x their weight (+ a base burn of 0.1)."""
    out, week = [], 0.0
    for i in range(97):
        models = {"sonnet": 1 + i % 3, "opus": 1 + (i // 3) % 2}
        out.append({"at": T - 48 * H + i * H, "week": week, "models": models})
        week += 0.1 + sonnet_w * models["sonnet"] + opus_w * models["opus"]
    return out

before = events(T - 48 * H)

# the verdict
good = M.verdict(before + events(T), hist())
assert good.startswith("MODEL-MOVE 48 h") and "KEEP" in good and "PIN BACK" not in good, good
for word in ("merges per hour", "first-review pass", "fix rounds per merge", "tester fails", "week % per merge", "#5104", "#4788"):
    assert word in good, (word, good)
assert "weights stay" in good and "opus/sonnet 2.00" in good, good

for bad, name in ((dict(first_fix=9), "first-review pass"), (dict(extra_fix=1), "fix rounds per merge"), (dict(test_fail=8), "tester fails")):
    m = M.verdict(before + events(T, **bad), hist())
    assert "PIN BACK" in m and name in m.split("PIN BACK")[1] and "claude-sonnet-5-5" in m and "claude-opus-5-5" in m and "[model_pins]" in m, m

# throughput and cost are disturbed by the holiday limits: one of them alone does not pin back, both do
at_move = next(h["week"] for h in hist() if h["at"] == T)
less = [{**h, "week": at_move + (h["week"] - at_move) * 0.7} if h["at"] > T else h for h in hist()]      # fewer merges, as much less burn
assert "PIN BACK" not in M.verdict(before + events(T, merges=14), less)
slow = M.verdict(before + events(T, merges=10, first_fix=1), hist())
assert "PIN BACK" in slow and "merges per hour" in slow.split("PIN BACK")[1], slow

# too few runs: no verdict on noise, and said so
few = M.verdict(events(T - 48 * H, merges=3) + events(T, merges=2, first_fix=2), [])
assert "KEEP" in few and "too few" in few and "PIN BACK" not in few, few

# the weights: a clear measured change is named, never applied
far = M.verdict(before + events(T), hist(sonnet_w=0.1, opus_w=0.6))
assert "opus/sonnet 6.00" in far and "clear change" in far and "weights stay" not in far, far
assert "weights stay" in M.verdict(before + events(T), []) and "no measured number" in M.verdict(before + events(T), [])

# one message, after 48 h, to both; a failed send is tried again, only for that one
runs, sent, fail = Path(os.environ["RUNNER_RUNS"]), [], {"inspector"}
def send(who, text):
    if who in fail: raise RuntimeError("down")
    sent.append((who, text))
config = Path(M.__file__).with_name("config.toml"); kept = config.read_bytes()
ev = before + events(T)
M.run(T + 47 * H, ev, hist(), runs, send); assert not sent, "before 48 h: quiet"
try: M.run(T + 48 * H, ev, hist(), runs, send); raise AssertionError("a failed send is not silent")
except RuntimeError: pass
assert [w for w, _ in sent] == ["orchestrator"]
fail.clear()
M.run(T + 49 * H, ev, hist(), runs, send); assert [w for w, _ in sent] == ["orchestrator", "inspector"] and sent[0][1] == sent[1][1]
M.run(T + 60 * H, ev, hist(), runs, send); assert len(sent) == 2, "once"
assert config.read_bytes() == kept, "no model is changed by the script"

# the watchdog runs it
import watchdog as W
said = []
W.R.hc = lambda *a, **k: said.append(a) or (0, "")
W.R.RUNS = Path(tempfile.mkdtemp(prefix="runs-test-"))
(W.R.RUNS / "stats.jsonl").write_text("".join(json.dumps(e) + "\n" for e in ev))
M_now = W.time.time
W.time.time = lambda: T + 48 * H
try: W.move_check_tick()
finally: W.time.time = M_now
assert [a[1] for a in said] == ["orchestrator", "inspector"] and "MODEL-MOVE" in said[0][2], said
print("ok move check")
