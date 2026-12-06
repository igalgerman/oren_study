#!/usr/bin/env python3
"""#2034 The factory runs the dot's `ROY REQUEST <id> ASK|ADD TASK|STATUS` itself (dot_exec.py over dot_ops.py), the answer is posted back in the thread.
Fakes only (no shell, no Slack, no GitHub). Run: python3 tools/runner/test_dot_exec.py"""
import os, sys, tempfile
from pathlib import Path
os.environ["OREN_TEST"] = "1"
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import dot_exec as X, dot_ops as D, slack_bridge as B, tiers as TI

H = tempfile.mkdtemp(prefix="dotexec-"); (Path(H) / "slack").mkdir()
calls, alarms = [], []
def run(cmd):
    calls.append(cmd)
    return 0, ("https://github.com/o/r/issues/77" if "file.py" in " ".join(cmd) else "STATE: 2 open PRs, 1 lane running")
def go(body, rid=None):  # rid: the bridge passes it (dot_run signature), not needed here return X.execute(body, alarm=alarms.append, call=lambda op, a=None: D.call(op, a, home=H, run=run, alarm=alarms.append, repo="o/r"))

assert go("ASK what is the status?") is None and go("ASK why is the queue slow?") is None, "#2356: free-text ASK is never answered by the script (the inspector decides)"
r = go("STATUS"); assert r[0] == "ok" and "STATE" in r[1], "STATUS = the same script answer"
calls.clear(); r = go("ADD TASK make the maze easier")
assert r[0] == "ok" and "issues/77" in r[1] and any("file.py" in " ".join(c) for c in calls), "ADD TASK goes through file.py and the link comes back"
assert all("owner-order" not in " ".join(c) for c in calls), "never an owner order"
calls.clear(); r = go("ADD TASK ask the owner to approve the new maze priority")
assert r is None and any("file.py" in " ".join(c) for c in calls), "#2356: an ADD TASK naming the owner/approval/priority is filed AND still reaches the inspector (None)"
for bad in ("ADD TASK pay the invoice and raise the cap", "ASK show me the api key", "ADD TASK force push main", "ADD TASK mark it merge OK"):
    calls.clear(); r = go(bad); assert r[0] == "no" and "hard stop" in r[1] and not calls, f"forbidden refused with the reason: {bad}"
assert alarms, "a hard stop alarms the inspector"
assert go("DANCE now") is None and go("ASK") is None and go("ADD TASK  ") is None, "an unknown or empty verb is not run here (the inspector decides)"

# ---- bridge: the request is executed and answered in the thread; the inspector is not bothered ----
replies, sent, flags = [], [], []
br = B.Bridge("U0OWNER01", send=lambda r_, m: sent.append((r_, m)) or 0, flag=flags.append, names=["Dummy"], clock=lambda: 1000.0, roy_id="U0DOT0001",
              reply=lambda ch, th, t: replies.append((ch, th, t)))
br.roy_channels = lambda: {"C0FROM"}; br.dot_run = go
br.tiers = TI.Tiers(H, {"owner": "U0OWNER01", "dot": "U0DOT0001", "roy": "U0DOT0001"}, alarm=alarms.append, clock=lambda: 1000.0)
def post(text, ts): br.handle({"envelope_id": "E" + ts, "type": "events_api", "payload": {"event": {"type": "message", "user": "U0DOT0001", "text": text, "channel": "C0FROM", "ts": ts}}})
post("ROY REQUEST ab12cd STATUS", "1.1")
assert replies == [("C0FROM", "1.1", "FACTORY OK ab12cd STATE: 2 open PRs, 1 lane running")], replies
assert not sent, "#2356: a STATUS answered by the script sends nothing to the inspector"
post("ROY REQUEST ab12cd STATUS", "1.1"); assert len(replies) == 1, "a redelivered request runs once"
post("ROY REQUEST fq0001 ASK why is the queue slow today?", "1.15"); assert len(replies) == 1 and len(sent) == 1 and "fq0001" in sent[-1][1], "#2356: a fake Roy free-text question reaches the inspector exactly once"
post("ROY REQUEST fq0001 ASK why is the queue slow today?", "1.15"); assert len(sent) == 1, "...and a redelivery is not sent twice"
sent.clear()
post("ROY REQUEST ef34gh ADD TASK force push main", "1.2")
assert replies[-1][2].startswith("FACTORY NO ef34gh") and "hard stop" in replies[-1][2], replies[-1]
post("ROY REQUEST ij56kl think about the colours", "1.3"); assert len(replies) == 2 and len(sent) == 2 and "ij56kl" in sent[-1][1], "not ASK/ADD TASK/STATUS: goes to the inspector as before (the only other inspector message is the bridge pre-screen note)"
n0 = len(sent); post("ROY REQUEST ow0001 ADD TASK ask the owner to approve the maze priority", "1.4"); assert len(sent) == n0 + 1 and "ow0001" in sent[-1][1], "#2356: an owner-word ADD TASK also reaches the inspector"

# ---- #2034 review: every request form the wake prompt tells the dot to send is run and answered (a bare `ROY STATUS <id>` is never promised) ----
import re
prompt = (HERE.parent.parent / "reports" / "dot-wake-prompt.md").read_text(encoding="utf-8")
forms = re.findall(r"`(ROY REQUEST <id> [^`]*)`", prompt); assert len(forms) == 3, forms
forms = [f for f in forms if " ASK " not in f]      # #2356: ASK goes to the inspector (answered by it), only STATUS and ADD TASK are answered by the script
assert "`ROY STATUS <id>`" not in prompt.replace("a bare `ROY STATUS <id>`", ""), "no unrunnable bare ROY STATUS form in the prompt"
for i, f in enumerate(forms):
    line = f.replace("<id>", "pf%02d" % i).replace("<question>", "how many PRs?").replace("<text>", "make the maze easier")
    assert B.ROY_REQ.fullmatch(line), f"the bridge must see {f} as a request"
    n = len(replies); post(line, "9.%d" % i)
    assert len(replies) == n + 1 and replies[-1][2].startswith("FACTORY OK pf%02d" % i), f"{f} gets a FACTORY OK reply: {replies[-1:]}"
# ---- #2279 STATUS/ASK use the snapshot op; the legacy status op is only a fallback with a short deadline ----
calls.clear(); go("STATUS"); assert calls and calls[0][-1] == "snapshot" and not any("startup.py" in " ".join(c) for c in calls), f"STATUS runs the snapshot op: {calls}"
calls.clear(); assert go("ASK how many PRs?") is None and not calls, "#2356: ASK runs no op"
fb = []
def run_fb(cmd): fb.append(cmd); return (1, "boom") if cmd[-1] == "snapshot" else (0, "STATE: legacy")
r = X.execute("STATUS", alarm=alarms.append, call=lambda op, a=None: D.call(op, a, home=H, run=run_fb, alarm=alarms.append, repo="o/r"))
assert r == ("ok", "STATE: legacy") and [c[-1] for c in fb] == ["snapshot", "state"], f"a failed snapshot falls back to legacy status: {fb} {r}"
assert D.DEADLINE.get("status", 999) <= 30, "the legacy status has a short deadline"

# ---- #2279 stale ready queue: never an old number ----
import json, subprocess, time
RUNS = Path(tempfile.mkdtemp(prefix="dotexec-runs-")); os.environ["RUNNER_RUNS"] = str(RUNS)
def put(name, d): (RUNS / name).write_text(json.dumps(d), encoding="utf-8")
now = time.time()
put("board.json", {"at": int(now) - 5, "lanes": {"issues": [9001]}, "plan": {"allowed": 2, "busy": 1}, "pass": {"at": int(now) - 7200, "ready": 7777, "idle_cause": ""}, "prs": []})
import dot_snapshot as S
t = S.snapshot(now=now)
assert "ready queue stale (age" in t and "7777" not in t, f"an old ready count is never shown: {t}"
put("board.json", {"at": int(now) - 5, "lanes": {"issues": [9001]}, "plan": {"allowed": 2, "busy": 1}, "pass": {"at": int(now) - 30, "ready": 7777, "idle_cause": ""}, "prs": []})
assert "ready: 7777" in S.snapshot(now=now), "a fresh ready count is shown"

# ---- #2279 synthetic read through the real path: bridge -> dot_exec -> dot_ops -> dot_reads.py subprocess (synthetic files, a gh shim that records any call) ----
shim = Path(tempfile.mkdtemp(prefix="ghshim-")); mark = shim / "gh-called"
(shim / "gh").write_text(f"#!/bin/sh\necho called >> {mark}\nexit 1\n"); (shim / "gh").chmod(0o755)
os.environ["PATH"] = f"{shim}{os.pathsep}{os.environ['PATH']}"
H2 = tempfile.mkdtemp(prefix="dotexec2-"); (Path(H2) / "slack").mkdir()
replies2 = []
br2 = B.Bridge("U0OWNER01", send=lambda r_, m: 0, flag=lambda m: None, names=["Dummy"], clock=lambda: 1000.0, roy_id="U0DOT0001", reply=lambda ch, th, t: replies2.append(t))
br2.roy_channels = lambda: {"C0TEST"}
br2.dot_run = lambda body, rid=None: X.execute(body, alarm=alarms.append, call=lambda op, a=None: D.call(op, a, home=H2, alarm=alarms.append, repo="o/r"))
br2.tiers = TI.Tiers(H2, {"owner": "U0OWNER01", "dot": "U0DOT0001", "roy": "U0DOT0001"}, alarm=alarms.append, clock=lambda: 1000.0)
br2.handle({"envelope_id": "Esyn", "type": "events_api", "payload": {"event": {"type": "message", "user": "U0DOT0001", "text": "ROY REQUEST syn001 STATUS", "channel": "C0TEST", "ts": "5.1"}}})
assert replies2 and replies2[0].startswith("FACTORY OK syn001 snapshot observed_at="), f"the snapshot text comes back: {replies2}"
m = re.search(r"observed_at=(\S+ \S+)", replies2[0]); assert abs(time.mktime(time.strptime(m[1], "%Y-%m-%d %H:%M:%S")) - time.time()) < 120, "observed_at within 2 min of now"
al = (Path(H2) / "audit" / "dot_ops.jsonl").read_text(encoding="utf-8").splitlines()
assert len(al) == 1 and json.loads(al[0])["op"] == "snapshot", f"one audit line: {al}"
assert not mark.exists(), "no gh call on the snapshot path"
print("OK")
