"""#4162 spam gate: drops only no-action notes and unchanged list/alarm repeats; fails open; logs + re-sends; no sender bypasses it.
Run: python3 tools/runner/test_spam_gate_4162.py"""
import os; os.environ["OREN_TEST"] = "1"
import re, sys, json, tempfile
from pathlib import Path
HERE = Path(__file__).resolve().parent; sys.path.insert(0, str(HERE))
RUNS = Path(tempfile.mkdtemp(prefix="runs-spam4162-")); os.environ["RUNNER_RUNS"] = str(RUNS)
import spam_gate as G
T = 1_000_000.0
def ok(to, text, now=T):      # as runner.hc: check, then record only after a delivered (rc 0) send
    r = G.check(to, text, RUNS, now)[0]
    if r: G.delivered(to, text, RUNS, now)
    return r

# 1 needs-action samples, real-shaped, are ALWAYS delivered (also repeated, also with no question mark)
REAL = ["[orchestrator>executor TASK m1a2b3] check the lane and report", "[executor>orchestrator ASK m9] should I merge #12 now",
        "[executor>orchestrator RESULT m3 re=m1] DONE https://x/pull/5", "[watchdog>orchestrator ALARM m4] ASK m1 has no ANSWER after 31 min",
        "OWNER ANSWERED (console): yes -> proceed", "owner: ship it", "QUESTION: which option, A or B", "what is the state of lane 3",
        "tell me the status of PR 12", "DOT MESSAGE: please add a new button", "תוסיף כפתור חדש", "decide whether to restart the runner",
        "the build is red on main", "ASK m5 to the executor", "unclear text with no known wording at all zzz",
        "[executor>inspector RESULT m5 re=m2] DONE: report posted, FYI", "[watchdog>inspector ALARM m9] FYI lane 3 idle 50 min", "FYI: tests did not pass on main",
        "info only: the build failed", "FYI: waiting for your answer", "[orchestrator>executor TASK m2] FYI no action needed? do the check"]
for i, m in enumerate(REAL):
    assert ok("inspector", m, T + i), "dropped real message: " + m

for m in ["owner: ship it", "[executor>orchestrator ASK m9] should I merge #12 now", "what is the state of lane 3", "unclear text with no known wording at all zzz", "תוסיף כפתור חדש"]:
    assert ok("inspector", m, T + 100), "an asking/unsure message is delivered every time: " + m
assert not G.dropped(RUNS), "nothing real was dropped"

# 2 unchanged list / alarm is not sent again; a changed one is
L = "INBOX IDEAS (#3203, new or changed): idea one: #41\nidea two: reason"
assert ok("inspector", L, T) and not ok("inspector", L, T + 60), "same list again is dropped"
assert ok("inspector", L + "\nidea three: #42", T + 120), "a changed list goes out"

OD = "INBOX IDEAS (#4159, on demand):\nidea one: #41"      # DotInbox.resend: asked for now, so a repeat within 4 h still goes out (rc 0, really sent)
assert ok("inspector", OD, T) and ok("inspector", OD, T + 60) and ok("inspector", OD, T + 120), "an on-demand list repeat is delivered"
assert '"INBOX IDEAS (#4159, on demand):' in (HERE / "dot_inbox.py").read_text(encoding="utf-8"), "the real on-demand sender (DotInbox.resend) still says on demand"

A = "IDLE: lane 2 idle 40 min"
assert ok("orchestrator", A, T) and not ok("orchestrator", A, T + 600) and ok("orchestrator", "IDLE: lane 3 idle 40 min", T + 700)
assert ok("orchestrator", A, T + G.DUP_S + 10), "after the window it may go again"
# 3 a no-action note is dropped and logged with the reason
assert not ok("inspector", "FYI: ROY ACK for dt-abc, no action needed", T + 5)
rec = G.dropped(RUNS)[-1]; assert rec["to"] == "inspector" and rec["reason"] and "ROY ACK" in rec["text"] and rec["id"], rec
# 4 but a no-action wording that also asks is delivered (fail open)
assert ok("inspector", "FYI the lane is stuck, please check", T + 6) and ok("inspector", "no action needed? or should you restart it", T + 7)
# 5 an error in the gate delivers
orig = G._load; G._load = lambda p: (_ for _ in ()).throw(RuntimeError("boom"))
assert G.check("a", "FYI no action needed", RUNS, T)[0] is True; G._load = orig
# 6 real message after dropped ones is delivered at once (nothing queued behind)
out = []; send = lambda *a, **k: (out.append(a), (0, ""))[1]
for t in ["FYI no action needed 1", "FYI no action needed 2", "[orchestrator>executor TASK mz] do it"]:
    ok2, _ = G.check("executor", t, RUNS, T + 9000)
    if ok2: send("send", "executor", t)
assert [a[2] for a in out] == ["[orchestrator>executor TASK mz] do it"], out
# 7 list and re-send
did = G.dropped(RUNS)[0]["id"]; sent = []
assert G.resend(did, RUNS, hc=lambda *a, **k: (sent.append(a), (0, ""))[1]) == 0 and sent and sent[0][:2] == ("send", G.dropped(RUNS)[0]["to"]), sent
assert G.resend("nope", RUNS, hc=lambda *a, **k: (0, "")) is None
assert G.main(["list"]) == 0 and G.main(["x"]) == 2 and G.main(["resend"]) == 2
# 8 runner.hc is gated: a dropped send never reaches the real hc
import runner as R
calls = []; R.hc_raw_orig = R.hc_raw; R.hc_raw = lambda *a, **k: (calls.append(a), (0, ""))[1]
R.RUNS = RUNS
assert R.hc("send", "inspector", "FYI: ROY ACK dt-xyz, no action needed")[0] == 0 and not calls, calls
assert R.hc("send", "inspector", "TASK: please run the check")[0] == 0 and len(calls) == 1
assert R.hc("ls") and len(calls) == 2, "non-send commands are untouched"
R.hc_raw = R.hc_raw_orig

# 9 CI: no sender bypasses the gate. A direct `hc send` command list or a subprocess hc send in a runner file fails unless allowlisted.
ALLOW = {"owner_task.py": "TASK to the worker window of one issue (an action message)", "dot_ops.py": "task_orchestrator/task_executor: a Dot request that asks for work",
         "spam_gate.py": "the gate itself", "msg.py": "goes through runner.hc"}
bad = []
for p in sorted(HERE.glob("*.py")):
    if p.name.startswith("test_") or p.name in ALLOW and p.name != "dot_ops.py": continue
    for n, l in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
        if l.lstrip().startswith("#"): continue
        if re.search(r"""\[\s*['"]?(hc|HC)['"]?\s*,\s*["']send["']""", l) and "send_via" not in l: bad.append(f"{p.name}:{n}")
        if re.search(r"subprocess\.\w+\([^)]*\bhc\b[^)]*send", l): bad.append(f"{p.name}:{n}")
bad_ops = [b for b in bad if not b.startswith("dot_ops.py") ]
dops = [l for l in (HERE / "dot_ops.py").read_text(encoding="utf-8").splitlines() if re.search(r'\["hc", "send"', l) and "send_via" not in l and "task_" not in l]
assert not bad_ops and not dops, "senders that bypass the spam gate (#4162; use runner.hc or spam_gate.send_via): " + json.dumps(bad_ops + dops)
# 10 replay: a file of real-shaped messages, nothing that needs action would be dropped
f = RUNS / "replay.txt"; f.write_text("[o>e TASK m1] do x\nFYI no action needed\nplease check the lane\n", encoding="utf-8")
import io, contextlib
buf = io.StringIO()
with contextlib.redirect_stdout(buf): assert G.main(["replay", "inspector", str(f)]) == 0
assert buf.getvalue().splitlines() == ["WOULD DROP: FYI no action needed", "1 of 3 would be dropped"], buf.getvalue()
# 11 a failed send is not recorded as sent: the retry of a list is delivered; after rc 0 the repeat is dropped
R2 = Path(tempfile.mkdtemp()); LL = 'INBOX IDEAS: a\nb'
assert G.check('x', LL, R2, T)[0]; assert G.check('x', LL, R2, T + 5)[0], 'not recorded yet (send failed)'
G.delivered('x', LL, R2, T + 6); assert not G.check('x', LL, R2, T + 10)[0]
calls2 = []
assert G.send_via(lambda c: (calls2.append(c), (124, 'timed out'))[1], 'y', LL, R2)[0] == 124 and G.send_via(lambda c: (calls2.append(c), (0, ''))[1], 'y', LL, R2)[0] == 0 and len(calls2) == 2
assert G.send_via(lambda c: (calls2.append(c), (0, ''))[1], 'y', LL, R2)[1].startswith('dropped') and len(calls2) == 2
# 12 inspector replay fixes (invented texts)
for m in ["Lane 7 context: step one is the parser, step two the tests. Handover to you, FYI", "FYI the plan for the new screen: you take it from here",
          "DOT NO ROY ACK after 30 min", "DOT NO ACK 12 min", "ACK missing for 40 min, FYI", "FYI the nightly job is failing", "info only: build failing since noon"]:
    assert G.classify("x", m)[0] == "send", "must deliver: " + m
assert G.classify("x", "FYI nothing to do, lane 4 is tidy")[0] == "drop" and G.classify("x", "ROY ACK")[0] == "drop", "plain ack still dropped"
assert "NEEDS.search(_norm(NO_ACTION" not in (HERE / "spam_gate.py").read_text(encoding="utf-8"), "dead second NEEDS check removed"
# 13 (#3310 marker, main merge): send_via is the Dot-side raw send; a text without a [from>to] head gets "[dot>to] ", a head already there is kept as is
R13 = Path(tempfile.mkdtemp()); c13 = []
G.send_via(lambda c: (c13.append(c), (0, ''))[1], 'inspector', 'DOT REQUEST DENIED plain', R13)
G.send_via(lambda c: (c13.append(c), (0, ''))[1], 'inspector', '[dot>inspector] DOT REQUEST DENIED headed', R13)
assert [c[3] for c in c13] == ['[dot>inspector] DOT REQUEST DENIED plain', '[dot>inspector] DOT REQUEST DENIED headed'], c13
# 14 (16 Dec): news and progress wake nobody (#2885): "started, result follows" and "blocked by the lane cap, retried at 22:40" are dropped; anything that asks, fails or is the real result is delivered
for m in ["[orchestrator>inspector RESULT m1a2b3] STATUS: the fix for #4100 is blocked by the lane cap and will be retried at 22:40",
          "[inbox>orchestrator RESULT m4c5d6] started on #4200, result follows", "Progress update: still working on #4200, result follows"]:
    assert G.classify("x", m)[0] == "drop", "progress note must be dropped: " + m
for m in ["[inbox>orchestrator TASK m1] started on #4200, result follows, please review", "[x>y ASK m2] result follows? should I wait", "started, result follows - but the build failed",
          "[w>o RESULT m3] DONE https://github.com/x/y/pull/9", "owner: result follows after the lane cap", "[w>o ALARM m4] blocked by the lane cap, will be retried at 22:40",
          "SOS lane cap blocks everything, will be retried at 22:40", "will be retried at 22:40 - need your decision on the cap", "STATUS: stuck, retried at 22:40 did not help"]:
    assert G.classify("x", m)[0] == "send", "must deliver: " + m
print("ok #4162 spam gate")
