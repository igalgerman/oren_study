# #2885: wake an agent only if it must act or answer now. python tools/runner/test_wake_rule_2885.py
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")   # #229: tests never write to the live .runs
os.environ["OREN_TEST"] = "1"
import fakegh; fakegh.install()
import sys, time; sys.argv.append("--dry-run")
import repos; repos.GAME = ""
import remote as rem
import runner as r

# 1. workers and remote launches send no exit note to the orchestrator (the runner tracks exits itself)
calls = []
def fake_run(cmd, env=None): calls.append(list(cmd)); return 0, ""
rem.launch(1, "task", cwd=".", run=fake_run, name="remote-1")
cmd = next(c for c in calls if c[1:2] == ["run"])
assert "--no-notify" in cmd, cmd
wc = r.worker_run_cmd("issue-5", ".", 5, "worker")
assert wc[1] == "run" and "--no-notify" in wc, wc
print("ok #2885.1 no exit notes from workers / remote launches")

# 2. no copies to the inspector of: the no-progress alarm, the start-limit line, restart notes
sent = []
r.hc = lambda *a, **k: (sent.append(a), (0, ""))[1]
import watchdog as W
W._progress_send("no progress"); assert [x[:2] for x in sent] == [("send", "orchestrator")], sent
sent.clear()
r.USE_HERDR = True
r.remote.pr_for = lambda n, **k: (None, None)
r.set_labels = lambda *a, **k: None; r.stat = lambda *a, **k: None
r.limit_park(78, 10, "worker")
assert "inspector" not in {x[1] for x in sent if x[0] == "send"}, sent   # the line is a note to the orchestrator (batched or at once)
import notes
queued = notes._load(notes._path())
told_orch = [x for x in sent if x[:2] == ("send", "orchestrator")] or [i for i in queued.get("items", []) if "LIMIT #78" in i]
assert told_orch, "the start-limit line reached the orchestrator (at once or in its notes batch)"
import alerts as A
P = os.path.join(tempfile.mkdtemp(), "alerts.json")
from pathlib import Path; P = Path(P)
class F:
    def __init__(s): s.told, s.ins = [], []
    def tell(s, t): s.told.append(t); return 1            # the orchestrator cannot be reached: the fallback route
    def inspector(s, t): s.ins.append(t); return 0
    def push(s, t, silent=False): return 1
T0 = 1_800_000_000
f = F(); A.raise_alarm("RESTARTED", "inspector", "WATCHDOG: inspector had finished; restarted it", True, now=T0, path=P, orch_state="gone", health={}, tell=f.tell, inspector=f.inspector, push=f.push, inspector_state="live")
assert f.ins == [], f.ins
f = F(); A.raise_alarm("STUCK", "run-9", "STUCK run-9", False, now=T0, path=P, orch_state="gone", health={}, tell=f.tell, inspector=f.inspector, push=f.push, inspector_state="live")
assert f.ins, "an alarm the orchestrator cannot take still reaches the inspector"
print("ok #2885.2 no inspector copies")

# 4. digest: STUCK list, usage alarms after the first of the day
f = F(); P2 = Path(tempfile.mkdtemp()) / "a.json"
def go(rule, text, now, **k): return A.raise_alarm(rule, "", text, False, now=now, path=P2, orch_state="live", health={}, tell=f.tell, inspector=f.inspector, push=f.push, inspector_state="live", **k)
f.tell = lambda t: (f.told.append(t), 0)[1]
assert go("STUCK-LIST", "STUCK ISSUES (watchdog, #280): #5 (7 h, missing: x). Owner rule (#906)", T0) == "digested" and f.told == []
assert go("USAGE-OVERUSE-X", "ALARM (usage): first of the day", T0 + 10, every=1) == "told" and len(f.told) == 1, f.told
assert go("USAGE-STOPPED", "ALARM (usage): second one with OWNER in it", T0 + 20, every=1) == "digested" and len(f.told) == 1, f.told
assert go("USAGE-STOPPED", "ALARM (usage): next day", T0 + 86400 + 20, every=1) == "told", "the first usage alarm of a new day stays"
print("ok #2885.4 digest rules")

# 4. the idle-PR nudge goes once per PR and head
seen = {}
prs = [{"number": 7, "headRefOid": "aaa"}, {"number": 8, "headRefOid": "bbb"}]
assert W.new_nudge_prs([7, 8], prs, seen) == [7, 8]
assert W.new_nudge_prs([7, 8], prs, seen) == [], "same PR + same head: no second nudge"
prs[0]["headRefOid"] = "ccc"
assert W.new_nudge_prs([7, 8], prs, seen) == [7], "a new head is nudged once more"
print("ok #2885.4 idle-PR nudge once per PR and head")

# 4. Dot no-ack / no-answer / not-delivered alarms go into the 3 h digest; other inspector lines are untouched
import dot_noise as N, slack_bridge as B
out = []; clk = [100000.0]
br = B.Bridge("UOWNER", lambda role, t: (out.append((role, t)), 0)[1], lambda x: None, clock=lambda: clk[0])
br.outlog = lambda l: None
for t in ("DOT NO ACK (#2032): no ROY ACK/NACK after 3 quiet reposts: dq-1",
          "DOT NO ROY ACK (#2076): 1 of our requests has no ROY ACK/NACK: dq-2",
          "ROY REQUEST UNANSWERED (#2076): 2 requests with no substantive answer: dq-3",
          "DOT MESSAGE UNANSWERED (#2588): 1 message from the dot has no reply",
          "DOT LINK NOT DELIVERED (#2626): request dq-4 could not be read back"):
    assert br.send("inspector", t) == 0
assert out == [], out
assert br.send("inspector", "DOT APPROVAL COUNTS key") == 0 and len(out) == 1, "never-filtered lines still go at once"
clk[0] += 60; assert br.noise.alarm_digest_due() == ""
clk[0] += N.BATCH_S; d = br.noise.alarm_digest_due()
assert d.startswith("DOT ALARM DIGEST (5,") and "dq-4" in d and br.noise.alarm_digest_due() == "", d
print("ok #2885.4 dot alarms digest")

# #4362 a held ROY REQUEST UNANSWERED alarm is re-checked at delivery: answered by then = dropped; still open = delivered
out2 = []; clk2 = [100000.0]
b2 = B.Bridge("UOWNER", lambda role, t: (out2.append((role, t)), 0)[1], lambda x: None, clock=lambda: clk2[0])
b2.outlog = lambda l: None
b2.roy["dq-seven"] = {"state": "answered", "answered": True}; b2.roy["dq-eight"] = {"state": "eta-given"}
b2.send("inspector", "ROY REQUEST UNANSWERED (#2076): 1 request with no substantive answer: dq-seven.")
b2.send("inspector", "ROY REQUEST UNANSWERED (#2076): 1 request with no substantive answer: dq-eight.")
clk2[0] += N.BATCH_S
d2 = b2.noise.alarm_digest_due(stale=b2.alarm_stale)
assert "dq-eight" in d2 and "dq-seven" not in d2 and d2.startswith("DOT ALARM DIGEST (1,"), d2
b2.send("inspector", "ROY REQUEST UNANSWERED (#2076): 1 request with no substantive answer: dq-seven.")
clk2[0] += N.BATCH_S
assert b2.noise.alarm_digest_due(stale=b2.alarm_stale) == "", "all stale: no digest at all"
print("ok #4362 stale alarm dropped at delivery")

# 5. a message that asks the owner to do something is always pushed as a question, even if worded as news
import notes
for t in ("FYI: the owner needs to click the merge button on #12", "DONE #5 - waiting for the owner to run the script", "FYI: please ask the owner to log in again", "RESULT: DONE #9; the owner must approve the cert"):
    assert notes.asks_owner(t) and not notes.info_only(t) and notes.urgent(t), t
for t in ("FYI: #12 merged", "DONE #5", "WATCHDOG: orchestrator restarted it"):
    assert not notes.asks_owner(t) and notes.info_only(t) and not notes.urgent(t), t
print("ok #2885.5 owner asks are never news")

# 8. false alarms of the last 48 h with counts, per rule (read from the watchdog log; a script, no model)
lines = ["2026-12-06 10:00:00 alarm RESTARTED inbox: told: WATCHDOG: inbox restarted it",
         "2026-12-06 11:00:00 alarm RESTARTED inbox: told: WATCHDOG: inbox restarted it",
         "2026-12-06 12:00:00 alarm RESTARTED inbox: told: WATCHDOG: inbox restarted it",
         "2026-12-07 09:00:00 alarm STUCK run-3: told: STUCK RUN",
         "2026-12-07 09:05:00 alarm STUCK run-3: suppressed: STUCK RUN",
         "2026-11-20 09:00:00 alarm OLD x: told: too old",
         "2026-12-07 09:06:00 told orchestrator: not an alarm line"]
now = time.mktime(time.strptime("2026-12-07 12:00:00", "%Y-%m-%d %H:%M:%S"))
rep = A.alarm_report(lines, now, hours=48)
assert rep == {"RESTARTED": {"told": 3}, "STUCK": {"told": 1, "suppressed": 1}}, rep
assert A.report_text(rep).splitlines()[0].startswith("ALARMS last 48 h: 5 in 2 rules; most frequent: RESTARTED 3"), A.report_text(rep)
# #3005: a subject that holds a colon is still counted under its rule; lines without a colon count as before
lines2 = lines + ["2026-12-07 10:00:00 alarm STARTUP-OVER-CAP lane:issue-5: told: over the cap: 3",
                  "2026-12-07 10:01:00 alarm LIVE-BUILD main:abc123: suppressed: live build: old"]
rep2 = A.alarm_report(lines2, now, hours=48)
assert rep2["STARTUP-OVER-CAP"] == {"told": 1} and rep2["LIVE-BUILD"] == {"suppressed": 1}, rep2
assert {k: v for k, v in rep2.items() if k in rep} == rep, rep2
print("ok #2885.8 alarm report")
