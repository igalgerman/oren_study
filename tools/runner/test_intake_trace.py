#!/usr/bin/env python3
"""#2354 request id -> issue number -> label state in one place, a receipt line for the sender, and ONE alarm for an issue made from a request that has
neither needs-triage nor ready-for-agent after 30 min. Synthetic data only. Run: python3 tools/runner/test_intake_trace.py"""
import os, sys, tempfile
from pathlib import Path
os.environ["OREN_TEST"] = "1"
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="intake-runs-")   # ghcache.CACHE in a temp folder, never the live .runs
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import intake_trace as IT, dot_exec as X, dot_ops as D

fails = []
def check(c, m):
    if not c: fails.append(m); print("FAIL", m)

H = tempfile.mkdtemp(prefix="intake-")
# record + receipt
n = IT.record("req001", "https://github.com/o/r/issues/77", "needs-triage", H, now=1000)
check(n == 77, "record takes the issue number from the link")
check(IT.load(H)["req001"] == {"issue": 77, "label": "needs-triage", "at": 1000}, "one record: request id -> issue -> label state")
check(IT.record("req002", "no link here", "needs-triage", H, now=1000) is None and "req002" not in IT.load(H), "no link: nothing recorded")
r = IT.receipt("req001", 77, "needs-triage")
check("req001" in r and "#77" in r and "needs-triage" in r and "\n" not in r, "receipt line names id, issue and label state: " + r)

# alarm: neither label for 30 min -> one alarm; a label present -> none
def cache(labels): return {"open": [{"number": 77, "state": "OPEN", "labels": [{"name": x} for x in labels], "body": ""}], "closed": []}
st, tr = {}, {"req001": {"issue": 77, "label": "needs-triage", "at": 1000}}
check(IT.due(cache([]), tr, st, 1000 + 29 * 60) == [], "29 min with no label: still quiet")
a = IT.due(cache([]), tr, st, 1000 + 31 * 60)
check(len(a) == 1 and "#77" in a[0] and "req001" in a[0], "30 min with neither label: one alarm naming it: " + str(a))
check(IT.due(cache([]), tr, st, 1000 + 90 * 60) == [], "one alarm per issue, not repeated")
for lab in ("needs-triage", "ready-for-agent"):
    check(IT.due(cache([lab, "pack"]), tr, {}, 1000 + 99 * 60) == [], f"label {lab} present: no alarm")
check(IT.due({"open": [], "closed": [{"number": 77, "state": "CLOSED", "labels": [], "body": ""}]}, tr, {}, 1000 + 99 * 60) == [], "closed issue: no alarm")
check(IT.due({"open": [], "closed": []}, tr, {}, 1000 + 99 * 60) == [], "issue not in the cache: no alarm (cache gap is not a missing label)")

# tick: Slack + dot both get the line, once; saved
import ghcache, time
check(not str(ghcache.CACHE).startswith(str(HERE / ".runs")), "the test never touches the live .runs cache")
H2 = tempfile.mkdtemp(prefix="intake2-"); now = time.time()
IT.record("req009", "https://github.com/o/r/issues/77", "needs-triage", H2, now=now - 31 * 60)
ghcache.CACHE.write_text(__import__("json").dumps({"ts": now, **cache([])}), encoding="utf-8")
slack, dot = [], []
IT.tick(slack.append, dot.append, H2, now); IT.tick(slack.append, dot.append, H2, now + 60)
check(len(slack) == 1 and len(dot) == 1, f"tick: one alarm to Slack and one to the dot: {slack} {dot}")
ghcache.CACHE.unlink()

# dot_exec: ADD TASK with a request id answers with the receipt and records the chain
H3 = tempfile.mkdtemp(prefix="intake3-"); (Path(H3) / "slack").mkdir()
def run(cmd): return 0, "https://github.com/o/r/issues/88"
res = X.execute("ADD TASK make the maze easier", rid="req003", home=H3, alarm=lambda m: None,
                call=lambda op, a=None: D.call(op, a, home=H3, run=run, alarm=lambda m: None, repo="o/r"))
check(res and res[0] == "ok" and "issues/88" in res[1] and "req003" in res[1] and "needs-triage" in res[1], f"answer carries the receipt line: {res}")
check(IT.load(H3).get("req003", {}).get("issue") == 88, "the chain is recorded for the request id")
# a failing record is flagged to the inspector, never swallowed; the answer still comes back
al = []; orig = IT.record
IT.record = lambda *a, **k: (_ for _ in ()).throw(OSError("disk"))
res = X.execute("ADD TASK make the maze easier", rid="req004", home=H3, alarm=al.append,
                call=lambda op, a=None: D.call(op, a, home=H3, run=run, alarm=al.append, repo="o/r"))
IT.record = orig
check(res and res[0] == "ok" and any("INTAKE RECORD FAILED" in m for m in al), f"record failure alarms the inspector, answer still returned: {res} {al}")

# bridge: an owner-word ADD TASK is filed and goes on to the inspector (dot_run -> None); the sender still gets the receipt line in the thread (review round 3)
import slack_bridge as B, tiers as TI
H4 = tempfile.mkdtemp(prefix="intake4-"); (Path(H4) / "slack").mkdir()
replies, sent = [], []
br = B.Bridge("U0OWNER01", send=lambda r_, m: sent.append((r_, m)) or 0, flag=lambda m: None, names=["Dummy"], clock=lambda: 1000.0, roy_id="U0DOT0001",
              reply=lambda ch, th, t: replies.append((ch, th, t)))
br.roy_channels = lambda: {"C0FROM"}; br.intake_home = H4
br.tiers = TI.Tiers(H4, {"owner": "U0OWNER01", "dot": "U0DOT0001", "roy": "U0DOT0001"}, alarm=lambda m: None, clock=lambda: 1000.0)
br.dot_run = lambda body, rid=None: X.execute(body, rid=rid, home=H4, alarm=lambda m: None,
                                              call=lambda op, a=None: D.call(op, a, home=H4, run=run, alarm=lambda m: None, repo="o/r"))
def post(text, ts): br.handle({"envelope_id": "E" + ts, "type": "events_api", "payload": {"event": {"type": "message", "user": "U0DOT0001", "text": text, "channel": "C0FROM", "ts": ts}}})
post("ROY REQUEST ow0007 ADD TASK ask the owner to approve the maze priority", "2.1")
check(IT.load(H4).get("ow0007", {}).get("issue") == 88, "owner-word ADD TASK: the chain is recorded")
check(replies == [("C0FROM", "2.1", IT.receipt("ow0007", 88, "needs-triage"))], f"owner-word ADD TASK: the receipt line goes to the sender's thread: {replies}")
check(any("ow0007" in m for _, m in sent), "owner-word ADD TASK: the inspector still gets the request")
post("ROY REQUEST ow0007 ADD TASK ask the owner to approve the maze priority", "2.1")
check(len(replies) == 1, "a redelivered request: no second receipt")
post("ROY REQUEST fq0008 ASK why is the queue slow?", "2.2")
check(len(replies) == 1, "a request that filed no issue (ASK): no receipt line")
print("OK" if not fails else f"{len(fails)} FAILED"); sys.exit(1 if fails else 0)
