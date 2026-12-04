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
def go(body): return X.execute(body, alarm=alarms.append, call=lambda op, a=None: D.call(op, a, home=H, run=run, alarm=alarms.append, repo="o/r"))

r = go("ASK what is the status?"); assert r == ("ok", "STATE: 2 open PRs, 1 lane running"), r
r = go("STATUS"); assert r[0] == "ok" and "STATE" in r[1], "STATUS = the same script answer"
calls.clear(); r = go("ADD TASK make the maze easier")
assert r[0] == "ok" and "issues/77" in r[1] and any("file.py" in " ".join(c) for c in calls), "ADD TASK goes through file.py and the link comes back"
assert all("owner-order" not in " ".join(c) for c in calls), "never an owner order"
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
post("ROY REQUEST ab12cd ASK how many PRs?", "1.1")
assert replies == [("C0FROM", "1.1", "FACTORY OK ab12cd STATE: 2 open PRs, 1 lane running")], replies
assert not sent, "an executed request does not go to the inspector"
post("ROY REQUEST ab12cd ASK how many PRs?", "1.1"); assert len(replies) == 1, "a redelivered request runs once"
post("ROY REQUEST ef34gh ADD TASK force push main", "1.2")
assert replies[-1][2].startswith("FACTORY NO ef34gh") and "hard stop" in replies[-1][2], replies[-1]
post("ROY REQUEST ij56kl think about the colours", "1.3"); assert len(replies) == 2 and len(sent) == 2 and "ij56kl" in sent[-1][1], "not ASK/ADD TASK/STATUS: goes to the inspector as before (the only other inspector message is the bridge pre-screen note)"

# ---- #2034 review: every request form the wake prompt tells the dot to send is run and answered (a bare `ROY STATUS <id>` is never promised) ----
import re
prompt = (HERE.parent.parent / "reports" / "dot-wake-prompt.md").read_text(encoding="utf-8")
forms = re.findall(r"`(ROY REQUEST <id> [^`]*)`", prompt); assert len(forms) == 3, forms
assert "`ROY STATUS <id>`" not in prompt.replace("a bare `ROY STATUS <id>`", ""), "no unrunnable bare ROY STATUS form in the prompt"
for i, f in enumerate(forms):
    line = f.replace("<id>", "pf%02d" % i).replace("<question>", "how many PRs?").replace("<text>", "make the maze easier")
    assert B.ROY_REQ.fullmatch(line), f"the bridge must see {f} as a request"
    n = len(replies); post(line, "9.%d" % i)
    assert len(replies) == n + 1 and replies[-1][2].startswith("FACTORY OK pf%02d" % i), f"{f} gets a FACTORY OK reply: {replies[-1:]}"
print("OK")
