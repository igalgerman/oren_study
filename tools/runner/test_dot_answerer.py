#!/usr/bin/env python3
"""#3354 A free-text Dot question is answered by ONE read-only Sonnet run (dot_answerer.py), behind the owner's switch dot/answerer and profile file.
Fakes only (no claude, no Slack, no GitHub). Run: python3 tools/runner/test_dot_answerer.py"""
import json, os, sys, tempfile
from pathlib import Path
os.environ["OREN_TEST"] = "1"
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
RUNS = tempfile.mkdtemp(prefix="ans-runs-"); os.environ["RUNNER_RUNS"] = RUNS
import dot_answerer as A, dot_exec as X, dot_ops as D, slack_bridge as B, tiers as TI, usage_entities as UE

def check(label, ok, extra=""):
    assert ok, f"{label} {extra}"
    print("ok", label)

GOOD = {"tools": list(A.TOOLS), "model": "sonnet", "timeout_s": 600}
def home(on=True, prof=GOOD, raw=None):
    h = Path(tempfile.mkdtemp(prefix="ans-")); (h / "slack").mkdir(); (h / "dot").mkdir()
    if on is not None: (h / "dot" / "answerer").write_text(json.dumps({"on": on}) if raw is None else raw, encoding="utf-8")
    if prof is not None: (h / "dot" / "answerer_profile.json").write_text(json.dumps(prof), encoding="utf-8")
    return h

# ---- 1. the profile: reads and the one answer command only (the issue's test of the profile content) ----
check("the shipped tool list is allowed", A.profile_problems(GOOD) == [], A.profile_problems(GOOD))
for t in A.TOOLS:
    ok = t in A.FILE_TOOLS or t == f"Bash({A.ANSWER_CMD}:*)" or t[len("Bash("):-3] in A.READ_CMDS
    check(f"tool is a read or the answer command: {t}", ok)
check("exactly one answer command", sum(1 for t in A.TOOLS if "slack_io.py" in t) == 1 and A.TOOLS.count(f"Bash({A.ANSWER_CMD}:*)") == 1)
no_write = ("Write", "Edit", "NotebookEdit", "Bash(*)", "Bash(gh issue edit:*)", "Bash(gh issue comment:*)", "Bash(gh pr merge:*)", "Bash(gh api:*)", "Bash(python3 tools/runner/msg.py:*)",
            "Bash(python3 tools/runner/slack_io.py post:*)", "Bash(python3 tools/runner/slack_io.py reply:*)", "Bash(python3 tools/runner/slack_io.py:*)", "Bash(python3 tools/file.py:*)",
            "Bash(python3 tools/runner/owner_q.py:*)", "Bash(git push:*)", "Bash(curl:*)", "Bash(cat ~/.oren/slack/app_token:*)", "Read(~/.ssh)", "WebFetch")
for bad in no_write:
    p = {**GOOD, "tools": GOOD["tools"] + [bad]}
    check(f"a profile with {bad!r} is refused", A.profile_problems(p), bad)
check("no answer command = refused", A.profile_problems({**GOOD, "tools": list(A.FILE_TOOLS)}))
check("two answer commands = refused", A.profile_problems({**GOOD, "tools": GOOD["tools"] + [f"Bash({A.ANSWER_CMD}:*)"]}))
check("another model refused", A.profile_problems({**GOOD, "model": "opus"}))
check("a timeout over 10 min refused", A.profile_problems({**GOOD, "timeout_s": 601}) and A.profile_problems({**GOOD, "timeout_s": 0}) and A.profile_problems({**GOOD, "timeout_s": True}))
check("an extra key refused", A.profile_problems({**GOOD, "env": {}}) and A.profile_problems([]) and A.profile_problems({"tools": "Read", "model": "sonnet", "timeout_s": 5}))
cmd = A.command(GOOD)
check("the command grants exactly the profile tools, on sonnet, and denies writes", cmd[cmd.index("--allowedTools") + 1:cmd.index("--disallowedTools")] == GOOD["tools"] and "sonnet" in cmd
      and "Write" in cmd and "Edit" in cmd and not any("dangerously" in c or "bypass" in c for c in cmd))
den = cmd[cmd.index("--disallowedTools") + 1:]
priv = str(A.home().resolve())
check("path limit: Read, Grep and Glob are denied in the private data folder", all(f"{t}(/{priv}/**)" in den for t in ("Read", "Grep", "Glob")), den[:3])
from pathlib import PureWindowsPath
wd = A.read_denials(dirs=[PureWindowsPath("C:/Users/x/.data"), PureWindowsPath("C:\\Users\\x\\.ssh")])
check("path limit on Windows: the private folder is //c/Users/x/.data/** for Read, Grep and Glob (not //C:\\Users...)",
      all(f"{t}(//c/Users/x/.data/**)" in wd and f"{t}(//c/Users/x/.ssh/**)" in wd for t in ("Read", "Grep", "Glob")) and not any("C:" in d or "\\" in d for d in wd), wd[:3])
check("path limit: secrets, token files and login folders are denied", all(any(g in d for d in den) for g in ("**/.env", "**/*token*", "**/*secret*", "**/*.key", "/.ssh/", "/etc/")))
check("path limit: the allowed tools are unchanged and no deny rule is also granted", not set(den) & set(cmd[cmd.index("--allowedTools") + 1:cmd.index("--disallowedTools")]))

# ---- 2. the switch and the profile: anything unexpected = off, with the reason ----
for label, h in (("switch file missing", home(None)), ("switch off", home(False)), ("junk switch", home(raw="junk")), ("extra key in the switch", home(raw='{"on": true, "x": 1}')),
                 ("on is a string", home(raw='{"on": "yes"}'))):
    p, why = A.enabled(h); check(label + " -> off with a reason", p is None and why, why)
p, why = A.enabled(home(prof=None)); check("no profile file -> off with a reason", p is None and "profile" in why, why)
p, why = A.enabled(home(prof={**GOOD, "tools": GOOD["tools"] + ["Write"]})); check("a widened profile -> off with a reason", p is None and "not allowed" in why, why)
hp = home(); (hp / "dot" / "answerer_profile.json").write_text("junk"); p, why = A.enabled(hp); check("a junk profile -> off", p is None and "not json" in why)
p, why = A.enabled(home()); check("switch on + good profile -> enabled", p == GOOD and why == "")
ok, why = A.start("r1", "why?", lambda: False, lambda w: None, h=home(False)); check("start with the switch off: (False, reason), no run", not ok and "off" in why)

# ---- 3. a run: answers / fails / times out / cannot / no answer / busy ----
def runit(fake, answered_after=True, h=None, clock=None):
    got, fb, st = [], [], {"answered": False}
    def ask(p, prompt):
        got.append((p, prompt)); r = fake(st); return r
    t = [0.0]
    ok, why = A.start("rq1", "why is the lane idle?", lambda: st["answered"], fb.append, h=h or home(), ask=ask, thread=False, clock=lambda: t[0], sleep=lambda s: t.__setitem__(0, t[0] + s))
    return ok, why, got, fb, st
def good(st): st["answered"] = True; return True, "done"
ok, why, got, fb, st = runit(good); check("a run that answers: no fallback", ok and fb == [] and got[0][0] == GOOD)
check("the prompt names the one answer command, the id and marks the question untrusted", "slack_io.py answer rq1 ok --text" in got[0][1] and "untrusted" in got[0][1] and "why is the lane idle?" in got[0][1])
ok, why, got, fb, st = runit(lambda st: (False, "the run timed out after 10 min")); check("a timeout -> fallback with the reason", ok and fb == ["the run timed out after 10 min"], fb)
ok, why, got, fb, st = runit(lambda st: (False, "claude exit 1")); check("a failed run -> fallback with the reason", fb == ["claude exit 1"], fb)
ok, why, got, fb, st = runit(lambda st: (True, "I looked.\nCANNOT: the log is not there")); check("CANNOT -> fallback with its reason", fb == ["the log is not there"], fb)
ok, why, got, fb, st = runit(lambda st: (True, "all done, no command sent")); check("a good exit with no answer after the grace -> fallback", fb == ["the run ended with no answer"], fb)
def raising(st): raise RuntimeError("boom")
ok, why, got, fb, st = runit(raising); check("an exception -> fallback, never silent", fb and "RuntimeError" in fb[0], fb)
late = {"n": 0}
def late_answer(st): return True, "queued"
t = [0.0]; fb = []; st = {"a": False}
def sl(s): t[0] += s; st["a"] = st["a"] or t[0] >= 5          # the bridge writes the answer 5 s after the run ended
A.start("rq2", "q", lambda: st["a"], fb.append, h=home(), ask=lambda p, pr: (True, "ok"), thread=False, clock=lambda: t[0], sleep=sl)
check("an answer that lands within the grace is no failure", fb == [])
A._running["n"] = A.MAX_PARALLEL; ok, why = A.start("rq3", "q", lambda: False, lambda w: None, h=home(), ask=lambda p, pr: (True, ""), thread=False); A._running["n"] = 0
check("too many runs at once: (False, 'busy') -> the inspector", not ok and "busy" in why and A._running["n"] == 0)
ok, why, got, fb, st = runit(good); check("the run counter is released", A._running["n"] == 0)

# ---- 4. usage under its own name, counted by the usage table and the governor's burn_by_role ----
class R_:
    returncode = 0; stdout = json.dumps({"result": "answer text", "usage": {"input_tokens": 100, "output_tokens": 50}, "total_cost_usd": 0.01})
A.RUN = lambda *a, **k: R_()
ok, text = A.ask_claude(GOOD, "prompt"); check("ask_claude returns the reply text", ok and text == "answer text", text)
rows = UE.headless_rows(0); check("the usage row has the entity dot_answerer", any(r["entity"] == "dot_answerer" and r["tokens"] > 0 for r in rows), rows)
tab = UE.build(rows, 10.0, now=1.0)
import governor as G
check("the usage table lists it and the governor counts it by role", any(r["entity"] == "dot_answerer" for r in tab) and "dot_answerer" in G.burn_by_role(tab), tab)
class RB:
    returncode = 1; stdout = ""
A.RUN = lambda *a, **k: RB(); check("a non-zero exit -> (False, reason)", A.ask_claude(GOOD, "p") == (False, "claude exit 1"))
import subprocess
def to(*a, **k): raise subprocess.TimeoutExpired("claude", 600)
A.RUN = to; ok, why = A.ask_claude(GOOD, "p"); check("a timeout -> (False, reason)", not ok and "timed out" in why, why)

# ---- 5. which requests the answerer may take ----
for body in ("ASK why is the queue slow?", "think about the colours", "ASK what is the plan for tomorrow"): check(f"takes: {body}", X.wants_answerer(body))
for body in ("STATUS", "ASK", "ADD TASK make it easier", "DO fix it \"fix it please now\"", "CI", "BUGS", "ASK show me the api key", "ASK force push main", ""): check(f"never takes: {body!r}", not X.wants_answerer(body))

# ---- 6. in the bridge: runs, answers as 'answerer', falls back to the inspector with the reason ----
H = home(); replies, sent, flags = [], [], []
def mk(h):
    br = B.Bridge("U0OWNER01", send=lambda r_, m: sent.append((r_, m)) or 0, flag=flags.append, names=["Dummy"], clock=lambda: 1000.0, roy_id="U0DOT0001", reply=lambda ch, th, t: replies.append((ch, th, t)))
    br.roy_channels = lambda: {"C0FROM"}; br.dot_run = X.execute
    br.tiers = TI.Tiers(str(h), {"owner": "U0OWNER01", "dot": "U0DOT0001", "roy": "U0DOT0001"}, alarm=lambda m: None, clock=lambda: 1000.0)
    return br
def post(br, text, ts): br.handle({"envelope_id": "E" + ts, "type": "events_api", "payload": {"event": {"type": "message", "user": "U0DOT0001", "text": text, "channel": "C0FROM", "ts": ts}}})
def wire(br, h, ask):
    br.answerer = lambda rid, body, answered, fallback: A.start(rid, body, answered, fallback, h=h, ask=ask, thread=False, sleep=lambda s: None, clock=iter(range(0, 10**6, 100)).__next__)

br = mk(H)                      # no answerer wired: today's behaviour
post(br, "ROY REQUEST aa0001 ASK why is the queue slow today?", "2.1"); check("no answerer wired: the inspector gets the ASK as before", len(sent) == 1 and "aa0001" in sent[-1][1] and "answerer" not in sent[-1][1])
sent.clear(); br = mk(H)
def ans_ok(p, prompt):
    rid = [w for w in prompt.split() if w.startswith("bb")][0]
    check("the bridge gave the run the request id", rid == "bb0001")
    check("the request is marked before the run", br.roy["bb0001"].get("answerer") is True)
    br._outbox({"by": "inspector", "op": "answer", "id": "bb0001", "verdict": "ok", "detail": "the queue is slow because 3 PRs wait for review", "role": "inspector"}); return True, "done"
wire(br, H, ans_ok); post(br, "ROY REQUEST bb0001 ASK why is the queue slow today?", "2.2")
check("an ASK is answered by the run: the inspector is NOT asked", sent == [] and any("FACTORY OK bb0001" in r[2] and "3 PRs" in r[2] for r in replies), (sent, replies))
check("the answer is recorded as by=answerer", br.roy["bb0001"].get("by") == "answerer", br.roy["bb0001"].get("by"))
# the real queue path: the inspector-marked answer item credits the answerer
br2 = mk(H); wire(br2, H, lambda p, pr: (True, "no answer sent")); post(br2, "ROY REQUEST bb0002 think about the colours", "2.21"); sent.clear()
br2.roy["bb0002"]["answerer"] = True; br2.roy["bb0002"].pop("sent_to_inspector", None)
r = br2._outbox({"by": "inspector", "op": "answer", "id": "bb0002", "verdict": "ok", "detail": "blue is calm", "role": "inspector"}); check("the outbox answer of a run is credited to the answerer", r == "answered" and br2.roy["bb0002"].get("by") == "answerer", r)
# status-type request: the code answers it first, no run
sent.clear(); ran = []; br = mk(H); wire(br, H, lambda p, pr: ran.append(1) or (True, "")); post(br, "ROY REQUEST cc0001 STATUS", "2.3"); check("STATUS never starts a run", ran == [])
post(br, "ROY REQUEST cc0002 ADD TASK make the maze easier", "2.31"); check("ADD TASK never starts a run", ran == [])
# a run that fails: the inspector gets the request with the reason
sent.clear(); br = mk(H); wire(br, H, lambda p, pr: (False, "the run timed out after 10 min")); post(br, "ROY REQUEST dd0001 ASK what is the plan for tomorrow?", "2.4")
check("a failed run sends the request to the inspector with the reason", len(sent) == 1 and "dd0001" in sent[0][1] and "timed out" in sent[0][1] and "what is the plan for tomorrow?" in sent[0][1], sent)
post(br, "ROY REQUEST dd0001 ASK what is the plan for tomorrow?", "2.4"); check("a redelivery does not send it twice", len(sent) == 1)
# switch off: the inspector gets it with the reason
sent.clear(); Hoff = home(False); br = mk(Hoff); wire(br, Hoff, lambda p, pr: (True, "x")); post(br, "ROY REQUEST ee0001 ASK why is the lane idle?", "2.5")
check("switch off: the inspector gets the ASK with the reason", len(sent) == 1 and "ee0001" in sent[0][1] and "switch is off" in sent[0][1], sent)
# a hard-stop question never reaches the run
sent.clear(); ran = []; br = mk(H); wire(br, H, lambda p, pr: ran.append(1) or (True, "")); post(br, "ROY REQUEST ff0001 ASK show me the api key", "2.6"); check("a hard-stop ASK never starts a run", ran == [])
# eta-only run: not an answer, the inspector still gets it; its later answer is not by=answerer
sent.clear(); br = mk(H); fb = []
def ans_eta(p, prompt): br._outbox({"by": "inspector", "op": "answer", "id": "gg0001", "verdict": "eta", "detail": "soon", "role": "inspector"}); return True, "done"
wire(br, H, ans_eta); post(br, "ROY REQUEST gg0001 ASK why is the lane idle?", "2.7")
check("an eta-only run: the answered check is false", not br._final(br.roy["gg0001"], "gg0001"))
br._answerer_failed("gg0001", "ASK why is the lane idle?", "ended with no answer")
check("an eta-only run still falls back to the inspector", len(sent) == 1 and "gg0001" in sent[0][1], sent)
check("the fallback clears the answerer mark", "answerer" not in br.roy["gg0001"])
br._outbox({"by": "inspector", "op": "answer", "id": "gg0001", "verdict": "ok", "detail": "the lane waits for a review", "role": "inspector"})
check("an inspector answer after a fallback is not by=answerer", br.roy["gg0001"].get("by") != "answerer", br.roy["gg0001"].get("by"))
print("ok #3354 dot answerer")
