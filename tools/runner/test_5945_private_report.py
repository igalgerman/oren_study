"""#5945: a task that needs a private report never goes to a cloud worker (it has no msg.py window and no private folder): the start guard labels it `hand`
and the watchdog's task trigger sends it to the executor on the PC, which can deliver. The walk is the real one: poller queue -> runner.process -> labels -> task_trigger.tick.
Only GitHub, the send and the worker start are fake. Run: python3 tools/runner/test_5945_private_report.py"""
import os, sys, tempfile
from pathlib import Path
os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_HOME"] = tempfile.mkdtemp(prefix="home-test-")
HERE = Path(__file__).resolve().parent; sys.path.insert(0, str(HERE))
import runner as R, lanes, no_lane as NL, playlog, provider_run as X, providers as P, task_trigger as TT
R.RUNS = Path(os.environ["RUNNER_RUNS"])

# the texts of the three reported tasks (#5924, #5925, #5926)
FIX = "## Fix\nRe-read the files named by each review, write details to the private data folder only, fix or answer each, and report to the orchestrator privately.\n"
ACC = "## Acceptance\n- [ ] The orchestrator has the private report and each of the 9 points has a decision (fixed or answered).\n"
TITLE = "Private report: code reviews, messaging and console points (9)"

GH, PRS, CLOUD = {}, {}, []      # the issues on GitHub, the open PRs, the cloud starts
def put(n, title=TITLE, body=FIX + ACC, labels=("ready-for-agent", "in-progress", "pack", "P2")): GH[n] = {"number": n, "author": {"login": "igalgerman"}, "title": title, "body": body, "labels": list(labels), "state": "OPEN"}
def set_labels(n, add=(), remove=()): GH[n]["labels"] = [l for l in GH[n]["labels"] if l not in remove and l not in add] + list(add); return True
R.set_labels = set_labels
R.issue_by_number = lambda n: GH.get(n)
R.find_pr = lambda n, *a, **k: PRS.get(n)
R.blocker_open = lambda n: GH.get(n, {}).get("state") == "OPEN"
R.same_file_wait = lambda n, body: ""
R.log_line = lambda t: None
R.process_one = lambda issue, where="local": CLOUD.append(issue["number"]) or "DONE"

def run(n):
    """One lane start as the poller does it (the queued pick has no body) -> (result, who the watchdog's trigger then sends it to, the text)."""
    CLOUD.clear(); lanes.queue(R.RUNS, {k: GH[n][k] for k in ("number", "labels", "title")})
    pick = next(q for q in lanes.queued(R.RUNS) if q["number"] == n); lanes.take(R.RUNS, n)
    res, sent = R.process(pick, "remote"), []
    TT.tick(send=lambda to, text: sent.append((to, text)) or 0, alarm=lambda *a: None, cfg={"groups": {}}, st={}, issues=[GH[n]])
    return res, sent

def delivered(n):
    res, sent = run(n)
    assert CLOUD == [], f"#{n} started in the cloud: the report has no delivery path"
    assert res.startswith("WAITING"), res
    assert [to for to, _ in sent] == ["executor"], f"#{n} would end with no delivery path: labels {GH[n]['labels']}, sent {sent}"
    return sent[0][1]

# 1. the reported tasks: no cloud worker, the executor gets it with a way to hand it over
put(1); text = delivered(1)
assert "in-progress" not in GH[1]["labels"] and NL.no_lane(GH[1]["labels"]), GH[1]["labels"]
assert str(playlog.HOME) in text and "msg.py send orchestrator RESULT" in text and "nothing of it on GitHub" in text, text

# 2. each sign alone is enough
put(2, body="## Acceptance\n- [ ] `x` ends with y\n"); delivered(2)
put(3, title="Check the console", body=ACC); delivered(3)
put(4, title="Check the console", body=FIX); delivered(4)

# #5982: the other word orders, "a" as well as "the"
for k, line in enumerate(("report privately to the orchestrator", "send the report privately to the orchestrator", "send a report privately to the inspector", "The orchestrator got a private report",
                          "the owner has a private report", "the orchestrator got the private report", "report to the orchestrator privately")):
    put(30 + k, title="Check the console", body=f"## Acceptance\n- [ ] {line}.\n"); delivered(30 + k)

# 3. nothing left behind by an earlier try hides it from the executor
put(5); P.note_record(5, "worker", {"provider": "codex", "mode": "local", "model": "sol", "effort": "low"}, R.RUNS); delivered(5)      # a failed Codex run (#5924)
put(6, labels=("ready-for-agent", "hand", "pack")); X.begin_extra(6, R.RUNS); delivered(6)      # picked for the extra slot
put(7, labels=("ready-for-agent", "in-progress", "pack", "owner-now")); delivered(7)
put(8, body="Due: 2026-12-01 10:00\n" + ACC); delivered(8)      # a Due time that has passed: the due path of the trigger

# 4. everything else starts as before
put(20, title="A cloud worker cannot deliver its private report: it stays in the session text",
    body="Problem: a task that asks for a private report ends in a cloud session.\n## Acceptance\n- [ ] A task that needs a private report runs where it can deliver it, or a cloud worker has a private way to hand it over that writes nothing to GitHub.\n")
put(21, title="Report: slow tests", body="## Acceptance\n- [ ] the owner has the report on the reports page\n")
put(25, title="Check the console", body="## Acceptance\n- [ ] the report to the orchestrator names each file\n- [ ] a private report is never posted\n- [ ] the orchestrator has a report\n")
# #5982: a review-finding line (`fp:`) of a rolling list only quotes the words
FP = '- [3/medium] @tools/runner/no_lane.py:43 "report privately to the orchestrator" and "the orchestrator got a private report" do not match (PR #5952) fp:3f5be9b1 d:2026-12-25\n'
put(26, title="Follow-up (runner): rolling list of leftover findings", body="## Acceptance\n- Each line below is fixed or dropped.\n\n" + FP)
put(27, title="Check the console", body=ACC + FP); delivered(27)      # its own sign beside such a line still counts
for n in (20, 21, 25, 26): res, sent = run(n); assert (res, CLOUD, sent) == ("DONE", [n], []), (n, res, sent)
put(22); PRS[22] = {"number": 90}; res, sent = run(22); assert (res, CLOUD) == ("DONE", [22]), "a task with an open PR resumes (review, merge)"
put(23, body=ACC + "Blocked by: #21\n"); res, sent = run(23); assert res.startswith("WAITING") and "#21" in res and sent == [] and NL.HAND not in GH[23]["labels"], (res, sent)
GH[21]["state"] = "CLOSED"; put(23, body=ACC + "Blocked by: #21\n"); R._resume_file(23, "start_refused").unlink(missing_ok=True); delivered(23)
put(24, title="Move a folder", body="## Acceptance\n- [ ] x\n", labels=("ready-for-agent", "hand"))
assert "private report" not in TT.hand_pick([GH[24]], {}, 10**9)[1], "an ordinary hand task keeps its text"
# 5. #5982: the message of the report closes no other open task of the orchestrator (msg.send without --re closes the only one, #4679). The command is read from the real text
import re, shlex, msg as M
hc = lambda *a, **k: (0, "")
def send_as_told(text, frm, own=""):
    """Run the msg.py line of a task text as its reader would: only the ids are filled in."""
    a = shlex.split(re.search(r"msg\.py (send orchestrator RESULT [^`]*?)(?=`|\. A code fix)", text)[1].replace("<this task id>", own).replace("<issue number>", "5"))
    return M.send(frm, a[1], a[2], a[3], re=a[a.index("--re") + 1] if "--re" in a else None, runs=R.RUNS, hc=hc)
def opened(frm, to): return M.send(frm, to, "TASK", "x", runs=R.RUNS, hc=hc)["id"]
put(40); hand_text = delivered(40); put(41, body="Due: 2026-12-01 10:00\n" + ACC); due_text = delivered(41)
for text in (hand_text, due_text):
    other, own = opened("orchestrator", "executor"), opened("watchdog", "executor")
    send_as_told(text, "executor", own); left = M.load(R.RUNS)["open"]
    assert other in left and own not in left, f"the report must close its own task {own} only, not {other}: {list(left)}"
    M.send("executor", "orchestrator", "RESULT", "done", re=other, runs=R.RUNS, hc=hc)
other = opened("orchestrator", "issue-5"); send_as_told(R.REPORT, "issue-5")      # the report of a lane worker (runner.REPORT): it has no task id
assert other in M.load(R.RUNS)["open"], "a worker's report closed an open task it does not answer"
print("ok #5945 private report: runs where it can be delivered")
