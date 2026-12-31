"""#5562: #6583 also: a task whose own PR was merged outside a run gets the after-merge step on the next pass, with no worker.
Run: python3 tools/runner/test_5562_after_merge.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-5562-"); os.environ["OREN_TEST"] = "1"
import json, time
from pathlib import Path
import fakegh; fakegh.install()
import runner as r, review_log
REAL_PR_FOR, REAL_FIND, REAL_REOPENED, REAL_VIEW = r.remote.pr_for, r.remote.find_pr_repo, r.reopened_at, r.ghcache.view

NOW = time.time()
def iso(t): return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
MERGED = iso(NOW - 7200)

class W:
    """The outside world of one case."""
    def __init__(self, labels=("ready-for-agent", "pack"), body="## Acceptance\n- [ ] x\n", open_pr=False, verdict="pass", game=False, live=(True, "LIVE: LIVE-CHECK ok on main"),
                 reopened="", down=False):
        r.RUNS = Path(tempfile.mkdtemp(prefix="case-5562-", dir=os.environ["RUNNER_RUNS"])); r.AFTER_SEEN.clear(); r.DUE_HOLDS.clear()
        self.open_pr, self.game, self.live, self.reopened, self.down, self.merged = open_pr, game, live, reopened, down, {"number": 88, "mergedAt": MERGED, "headRefName": "lane/7"}
        self.labels, self.state, self.comments, self.calls, self.refuse = list(labels), "OPEN", [], [], ()
        self.issue = {"number": 7, "labels": self.labels, "body": body, "title": "t", "createdAt": "2026-12-01T00:00:00Z"}
        (r.RUNS / "stats.jsonl").write_text(json.dumps({"event": "review_pass", "issue": 7, "ts": NOW - 9000}) + "\n", encoding="utf-8")
        if verdict: review_log.record(88, "a" * 40, "opus", "medium", "review", verdict, r.RUNS)
        r.gh, r.merged_is_game, r.reopened_at = self.gh, lambda n, **kw: self.game, self.reopened_at
        r.pr_live_check = lambda n, **kw: self.live
        r.live_proof_retry = lambda: self.live
        r.merged_proof = lambda n: ""
        r.tell_orchestrator = lambda *a, **k: None
        r.set_labels = self.set_labels
        r.remote.pr_for, r.remote.find_pr_repo = self.pr_for, self.find_pr_repo
    def read(self):
        if self.down: raise r.remote.ReadRefused("HTTP 503")
    def pr_for(self, n, run=None, state="open", repo=None, merged_since=None):
        self.read()
        if state == "open": return (90, "lane/7") if self.open_pr else (None, None)
        p = self.find_pr_repo(n, state=state, merged_since=merged_since)[0]
        return (p["number"], "lane/7") if p else (None, None)
    def find_pr_repo(self, n, run=None, state="open", line=None, fields="", since=None, repo=None, merged_since=None):
        self.read()
        p = self.merged if state == "merged" and self.merged and (not merged_since or self.merged["mergedAt"] >= merged_since) else None
        return (p, r.REPO) if p else (None, None)
    def reopened_at(self, n, min_closed=3600, strict=False):
        self.read()
        return self.reopened
    def set_labels(self, n, add=(), remove=()):
        if ("issue", "edit") in self.refuse: return False
        self.labels[:] = [l for l in self.labels if l not in remove] + [l for l in add if l not in self.labels]
        return True
    def gh(self, *a, **k):
        if self.down: return 1, "HTTP 503"
        self.calls.append(a)
        if a[:2] in self.refuse: return 1, "HTTP 502"
        if a[:2] == ("api", "graphql"):
            assert "-F" in a and "number=7" in a
            assert any("timelineItems(last:1,itemTypes:[CLOSED_EVENT])" in arg for arg in a)
            return 0, json.dumps({"data": {"repository": {"issue": self.close_event}}})
        if a[:2] == ("issue", "view"): return 0, json.dumps({"labels": [{"name": l} for l in self.labels], "comments": self.comments, "state": self.state, "body": self.issue["body"]})
        if a[:2] == ("issue", "close"): self.state = "CLOSED"
        if a[:2] == ("issue", "reopen"): self.state = "OPEN"
        if a[-1] == "[.state, .closed_at] | @tsv":
            return 0, self.state.lower() + "\t" + self.close_event["closedAt"]
        if a[0] == "api": return 0, self.state.lower()
        return 0, ""
    def step(self): r.after_merge_step([self.issue])
    def waits(self): return r.due_skip([self.issue])
    def closed(self): return [c for c in self.calls if c[:2] == ("issue", "close")]
    def wrote(self): return [c for c in self.calls if c[:2] in (("issue", "close"), ("issue", "comment"), ("issue", "reopen"))]

# ---- non-game: held from every start path, then a passing LIVE-CHECK posts the LIVE line and closes
w = W()
assert 7 in w.waits(), "no worker while the after-merge step is due"
assert r.start_waits(w.issue).startswith("WAITING"), "the poller / hand start obeys it too"
assert [i["number"] for i in r.after_pending([w.issue])] == [7], "the watchdog starts a pass for it"
w.step()
assert w.closed() and "\nLIVE: LIVE-CHECK ok" in w.closed()[0][-1], w.calls
assert not r.starts.count(7), "no model start counted"

# ---- non-game, failed or missing LIVE-CHECK: stays open as finish_issue does, no worker in that pass
for live in ((False, "LIVE-CHECK failed"), (None, "LIVE-CHECK not run: no LIVE-CHECK line")):
    w = W(live=live); w.step()
    assert not w.closed() and "blocked" in w.labels and "ready-for-agent" not in w.labels, (w.calls, w.labels)

# ---- game: the existing game-site check; failed or unrun never closes
w = W(game=True, live=(True, "LIVE: production smoke ok")); w.step()
assert w.closed() and "production smoke ok" in w.closed()[0][-1], w.calls
for live in ((False, "LIVE check FAILED"), (None, "LIVE check could not run")):
    w = W(game=True, live=live); w.step()
    assert not w.closed() and w.wrote(), w.calls

# ---- once per merged PR: the task goes back to ready-for-agent and the following pass starts a worker
w = W(game=True, live=(False, "LIVE check FAILED"))
w.step()
assert "ready-for-agent" in w.labels and w.waits() == {}, (w.labels, w.waits())
assert r.start_waits(w.issue) == ""
w.calls.clear(); w.step(); assert not w.wrote(), "the step ran once"
w.merged = {"number": 89, "mergedAt": iso(NOW + 3600)}; r.AFTER_SEEN.clear()      # a later merged PR gets its own step
review_log.record(89, "b" * 40, "opus", "medium", "review", "pass", r.RUNS)
assert 7 in w.waits(), "a new merged PR"

# ---- the outcome did not reach GitHub (the close, the labels or the comment is refused): not 'ran', so no worker starts and the next pass tries again
for kw, refuse in (({}, ("issue", "close")), ({"game": True}, ("issue", "close")), ({"live": (None, "LIVE-CHECK not run")}, ("issue", "edit")),
                   ({"game": True, "live": (None, "LIVE check could not run")}, ("issue", "edit")), ({"game": True, "live": (False, "LIVE check FAILED")}, ("issue", "comment")),
                   ({}, ("issue", "view"))):
    w = W(**kw); w.refuse = (refuse,); w.step()
    assert w.state == "OPEN" and 7 in w.waits() and r.after_pending([w.issue]), (kw, refuse, w.calls)
    w.refuse = (); w.calls.clear(); w.step()
    assert w.wrote() and r.after_pending([w.issue]) == [], (kw, refuse, w.calls)
w = W(); r.pr_live_check = lambda n: 1 / 0; w.step(); r.pr_live_check = lambda n: w.live
assert 7 in w.waits(), "a crash in the step is not 'ran' either"
# the start cap may refuse `ready-for-agent` for good: the step still ran (no comment every pass)
w = W(game=True, live=(False, "LIVE check FAILED")); w.refuse = (("issue", "edit"),); w.step(); w.calls.clear(); w.step(); assert not w.wrote(), w.calls

# ---- a second PR (lane/7-2) merged after the handled lane/7 gets its own step: the real PR search, only its GitHub reads are fake
w = W(game=True, live=(False, "LIVE check FAILED")); w.step(); assert w.waits() == {}
prs = [{"number": 88, "headRefName": "lane/7", "mergedAt": MERGED, "createdAt": MERGED, "body": ""}, {"number": 91, "headRefName": "lane/7-2", "mergedAt": iso(NOW + 3600), "createdAt": MERGED, "body": ""}]
def rest(run, *a, **k):
    if a[:2] != ("pr", "list"): return 0, "{}"
    if a[a.index("--state") + 1] != "merged": return 0, "[]"
    return 0, json.dumps([p for p in prs if "--head" not in a or p["headRefName"] == a[a.index("--head") + 1]])
rest1_, rest_ = r.remote.rest1, r.remote.rest
r.remote.rest1 = r.remote.rest = rest; r.remote.pr_for, r.remote.find_pr_repo = REAL_PR_FOR, REAL_FIND
review_log.record(91, "c" * 40, "opus", "medium", "review", "pass", r.RUNS); r.AFTER_SEEN.clear()
assert "#91" in r.after_hold(7), r.after_hold(7)
r.remote.rest1, r.remote.rest = rest1_, rest_

# ---- a run that ran the closing gate itself leaves nothing to do
w = W(game=True, live=(False, "LIVE check FAILED")); r.finish_issue(7, "Merged.", live=w.live)
assert w.waits() == {} and r.after_pending([w.issue]) == []

# ---- #6583: the task's own PR is merged, whatever the review log says
for verdict in ("", "fix"):
    assert 7 in W(verdict=verdict).waits(), verdict
# ---- no change: open PR, merge older than the latest reopen
for kw in ({"open_pr": True}, {"reopened": iso(NOW - 3600)}):
    w = W(**kw)
    assert w.waits() == {} and r.after_pending([w.issue]) == [] and r.start_waits(w.issue) == "", kw
    w.step(); assert not w.wrote(), (kw, w.calls)
w = W(); (r.RUNS / "stats.jsonl").write_text("", encoding="utf-8")
assert w.waits() == {}, "no sign of a PR here (no run, no Codex record, not in the cached list): no GitHub read, no hold"

# ---- #6349: GitHub stops recording close/reopen events on a long-lived issue (#653: none after 15 Dec), so the canary's own comment is the reopen
def canary_case(author="oren-study-bot[bot]", merged=MERGED):
    w = W(); w.merged = {"number": 88, "mergedAt": merged}
    tl = [{"event": "closed", "created_at": iso(NOW - 900000)}, {"event": "reopened", "created_at": iso(NOW - 800000)},
          {"event": "commented", "created_at": iso(NOW - 3600), "user": {"login": author}, "body": "Canary run 2026-12-27 18:13 (test): append the line."}]
    r.reopened_at, r.gh = REAL_REOPENED, lambda *a, **k: (0, json.dumps(tl)) if a[0] == "api" and "/timeline" in a[1] else w.gh(*a, **k)
    return w
w = canary_case()
assert w.waits() == {} and r.after_pending([w.issue]) == [] and r.start_waits(w.issue) == "", "the run before's PR does not count: the new run starts"
w.step(); assert not w.wrote(), w.calls
w = canary_case(merged=iso(NOW - 600))
assert 7 in w.waits(), "a PR merged in THIS run still gets its after-merge step"
assert 7 in canary_case(author="someone-else").waits(), "a stranger's comment is no reopen"

# ---- a future Due: neither the step nor a worker; after it passes the step runs
w = W(body="## Acceptance\n- [ ] x\n\nDue: 2999-01-01 09:00\n")
assert 7 in w.waits() and r.after_pending([w.issue]) == []
w.step(); assert not w.wrote(), w.calls
w.issue["body"] = "## Acceptance\n- [ ] x\n\nDue: 2020-01-01 09:00\n"; r.DUE_HOLDS.clear()
assert 7 in w.waits()
w.step(); assert w.closed(), w.calls

# ---- #6583, the state of #6523: a Codex task, ready-for-agent, its `Refs` PR on lane/<n> merged, no run here logged a review PASS
def codex_6523(**kw):
    w = W(verdict="", game=True, live=(True, "LIVE: production smoke ok"), **kw); (r.RUNS / "stats.jsonl").write_text("", encoding="utf-8")
    (r.RUNS / "codex").mkdir(); (r.RUNS / "codex" / "approved-7.json").write_text('{"issue": 7}', encoding="utf-8")
    return w
w = codex_6523()
assert 7 in w.waits(), "no lane pick"
assert r.start_waits(w.issue).startswith("WAITING"), "no lane and no routed Codex start"
assert [i["number"] for i in r.after_pending([w.issue])] == [7]
w.step()
assert w.closed() and "production smoke ok" in w.closed()[0][-1], "a game task: proven by the production check and closed: %r" % w.calls
# the same without the Codex record: the cached PR list alone shows the merged PR of the task's own branch
for head in ("lane/7", "lane/7-2", "claude/github-issue-7-abc"):
    w = codex_6523(); (r.RUNS / "codex" / "approved-7.json").unlink(); w.merged["headRefName"] = head
    r.ghcache.view = lambda: {"prs": [], "game": {"prs": [{**w.merged, "state": "MERGED"}]}}
    assert 7 in w.waits(), head
r.ghcache.view = REAL_VIEW
# another task's PR that only names this one (`Refs #7`) is not its PR
w = codex_6523(); w.merged["headRefName"] = "lane/9"
assert w.waits() == {} and r.start_waits(w.issue) == ""
# a fix round named in the body after the merge: a new build may start; an older one does not count
local = lambda t: time.strftime("%Y-%m-%d %H:%M", time.localtime(t))
for when, held in ((NOW - 3600, False), (NOW - 86400, True)):
    w = codex_6523(body=f"## Acceptance\n- [ ] x\n\nFix round {local(when)}: the voice is still wrong\n")
    assert (7 in w.waits()) is held and bool(r.after_pending([w.issue])) is held and bool(r.start_waits(w.issue)) is held, (when, w.waits())
# AFTER_SEEN keeps the merged PR, not the answer for one body: a fix round added within the minute counts at once
w = codex_6523(); assert 7 in w.waits()
w.issue["body"] += f"\nFix round {local(NOW)}: again\n"; assert w.waits() == {}

# ---- GitHub unreadable: nothing started or closed; the next pass tries again
w = W(down=True)
assert 7 in w.waits() and r.start_waits(w.issue).startswith("WAITING") and r.after_pending([w.issue]) == []
w.step(); assert not w.wrote()
w.down = False
w.step(); assert w.closed(), "read again: the step runs"
# ---- #6659: a game task with an open live point, or a merged PR with a LIVE-PROOF line, is not closed by the general smoke check (the #5763 texts)
SMOKE = (True, "LIVE: production smoke ok on https://oren-game.pages.dev (2026-12-30): page loads, save round trip, D1 bound, voice status")
TASK_5763 = ("## Acceptance\n- [ ] A new clip goes live only after a passed check or the parent's approval; until then the old clip still plays. Test: `oren2/tests/voice-publish.test.js`.\n"
             "- [ ] After merge, the voice check run on the live site is read and the result is one comment here: counts only.\n")
NO_POINT = "## Acceptance\n- [ ] A new clip goes live only after a passed check. Test: `oren2/tests/voice-publish.test.js`.\n"
for body, pr_body in ((TASK_5763, ""), (NO_POINT, "LIVE-PROOF: which words were corrected on the site.\n"),
                      ("## Acceptance\n- [ ] LIVE: the clips play.\n", ""), ("## Acceptance\n- [ ] The live voice check run is read.\n", "")):
    w = W(game=True, live=SMOKE, body=body); w.merged["body"] = pr_body
    w.step()
    assert not w.closed() and "blocked" in w.labels and "ready-for-agent" not in w.labels, (body, pr_body, w.calls, w.labels)
    said = "\n".join(c[-1] for c in w.wrote())
    assert "not yet proven live" in said and "LIVE: <what was read" in said and not r.has_live_line([said]), said
    # the dated live check: its own LIVE line closes it
    w = W(game=True, live=SMOKE, body=body); w.merged["body"] = pr_body
    w.comments = [{"body": "LIVE: voice check summary read, counts posted (2026-12-30)", "author": {"login": r.trust.OWNER}}]
    w.step(); assert w.closed(), (body, w.calls)
# a game task with no live point (or a ticked one) closes on the smoke check as before
for body in (NO_POINT, NO_POINT + "- [x] LIVE: read on 29 Dec.\n"):
    w = W(game=True, live=SMOKE, body=body); w.step()
    assert w.closed() and "production smoke ok" in w.closed()[0][-1], (body, w.calls)
# a failed smoke check still sends it back to a worker
w = W(game=True, live=(False, "LIVE check FAILED"), body=TASK_5763); w.step()
assert not w.closed() and "ready-for-agent" in w.labels, (w.calls, w.labels)

# ---- #6659: GitHub closed the task at the merge and the run stopped before the live check (#6565, 29 Dec): the pass picks it up, no model
def closed_case(game=True, live=SMOKE, body=TASK_5763, closed_after=2, age=600, labels=("pack",), mark=None, refs=True):
    w = W(game=game, live=live, body=body, labels=labels, verdict=""); w.state = "CLOSED"
    at = NOW - age
    w.merged = {"number": 88, "mergedAt": iso(at), "headRefName": "claude/some-other-name", "closingIssuesReferences": [{"number": 7}] if refs else []}
    cache = {"open": [], "prs": [{**w.merged, "state": "MERGED"}],
             "closed": [{"number": 7, "closedAt": iso(at + closed_after), "labels": [{"name": l} for l in labels], "title": "t"}]}
    w.close_event = {"state": "CLOSED", "closedAt": iso(at + closed_after), "timelineItems": {"nodes": [
        {"createdAt": iso(at + closed_after), "closer": {"__typename": "PullRequest", "mergedAt": iso(at)}}
    ]}}
    r.ghcache.view = lambda: cache
    if mark: (r.RUNS / "7").mkdir(); (r.RUNS / "7" / "after_merge").write_text(mark)
    return w
w = closed_case()
assert [i["number"] for i in r.after_pending([])] == [7], "the watchdog starts a pass for it"
r.after_merge_step([])
assert ("issue", "reopen") == w.calls[[c[:2] for c in w.calls].index(("issue", "reopen"))][:2] and w.state == "OPEN" and "blocked" in w.labels, w.calls
assert not r.starts.count(7) and r.after_pending([]) == [], "once, with no model start"
# #6664: on real merge closes the close event is often 1 s after closedAt; an event far from closedAt is another closure
for gap, state in ((1, "OPEN"), (60, "CLOSED")):
    w = closed_case(); w.close_event["timelineItems"]["nodes"][0]["createdAt"] = iso(NOW - 600 + 2 + gap)
    r.after_merge_step([])
    assert w.state == state and bool(w.wrote()) is (state == "OPEN"), (gap, w.calls)
w = closed_case(); r.after_merge_step([])
# Q5: that reopen is the tool's own
import health, stats
ev = stats.read_events(r.RUNS / "stats.jsonl")
st = {}
health.track(st, {"cache": {"open": [], "closed": [{"number": 7}]}, "events": []}, NOW - 300)
ctx = {"cache": {"open": [{"number": 7, "title": "t", "labels": []}], "closed": []}, "events": ev}
health.track(st, ctx, NOW + 60)
assert ctx["reopened"] == [], (ev, ctx["reopened"])
# no live point: the check is posted on the closed task; a failed one reopens it
w = closed_case(body=NO_POINT); r.after_merge_step([])
assert w.state == "CLOSED" and "production smoke ok" in w.wrote()[-1][-1], w.calls
w = closed_case(game=False, live=(None, "LIVE-CHECK not run: no LIVE-CHECK line")); r.after_merge_step([])
assert w.state == "OPEN" and "blocked" in w.labels, w.calls
# not GitHub's close at a merge, an exempt task, an old close, or a step that already ran: left alone
for kw in (dict(closed_after=3600, age=7200), dict(refs=False), dict(labels=("docs",)), dict(labels=("main-red",)), dict(age=3 * 86400), dict(mark=iso(NOW))):
    w = closed_case(**kw)
    assert r.after_pending([]) == [], kw
    r.after_merge_step([]); assert not w.wrote(), (kw, w.calls)
# a LIVE line already there: nothing is written
w = closed_case(body=NO_POINT); w.comments = [{"body": "LIVE: read (2026-12-30)", "author": {"login": r.trust.OWNER}}]
r.after_merge_step([]); assert not w.wrote(), w.calls
# A close by hand or by the groomer can occur within the same merge window.
for actor in ("maintainer", "groomer"):
    w = closed_case()
    w.close_event["timelineItems"]["nodes"][0].update(closer=None, actor={"login": actor})
    r.after_merge_step([])
    assert w.state == "CLOSED" and not w.wrote(), (actor, w.calls)

# The issue can be manually reclosed while a game live check runs.
w = closed_case()
def reclose_during_smoke():
    w.close_event["closedAt"] = iso(NOW)
    return w.live
r.live_proof_retry = reclose_during_smoke
r.after_merge_step([])
assert w.state == "CLOSED" and not w.wrote(), w.calls

# A refused decision read leaves the issue alone and is retried.
w = closed_case()
for refused in (("api", "graphql"), ("issue", "view"), ("api", f"repos/{r.REPO}/issues/7")):
    w = closed_case()
    w.refuse = (refused,)
    r.after_merge_step([])
    assert w.state == "CLOSED" and not w.wrote(), (refused, w.calls)
    w.refuse = ()
    r.after_merge_step([])
    assert w.state == "OPEN", (refused, w.calls)

w = closed_case()
def refused_pr(*a, **k):
    raise r.remote.ReadRefused("HTTP 503")
r.remote.find_pr_repo = refused_pr
r.after_merge_step([])
assert w.state == "CLOSED" and not w.wrote(), w.calls
r.remote.find_pr_repo = w.find_pr_repo
r.after_merge_step([])
assert w.state == "OPEN", w.calls

# Old closures are skipped without reading GitHub.
w = closed_case(age=3 * 86400)
r.after_merge_step([])
assert not w.calls, w.calls
r.ghcache.view = REAL_VIEW
# ---- #6780: own PR merged, the step ran, an open live point and no failed live check: only a reading is left, no new worker
POINT = "## Acceptance\n- [x] built\n- [ ] LIVE-PROOF: after deploy the check is quiet for one day\n"
def reading(body=POINT, labels=("ready-for-agent", "pack"), comments=(), **kw):
    w = W(body=body, labels=labels, **kw)
    r.merged_is_game = lambda n, **kw: False
    (r.RUNS / "7").mkdir(); (r.RUNS / "7" / "after_merge").write_text(iso(NOW - 3600))      # the step already ran
    w.comments = [{"body": t, "createdAt": at, "author": {"login": r.trust.OWNER}} for t, at in comments]
    return w
w = reading()
assert "#6780" in w.waits().get(7, "") and r.start_waits(w.issue).startswith("WAITING"), (w.waits(), "no worker for a task that only waits for a reading")
assert r.after_pending([w.issue]) == [], "the after-merge step does not run again"
with r.answers_from_cache([w.issue]):
    assert "#6780" in r.due_hold(7, POINT), "the status line shows the same hold"
# the live point named by the merged PR alone
w = reading(body="## Acceptance\n- [ ] x\n"); w.merged["body"] = "LIVE-PROOF: the server check stays quiet"
assert 7 in w.waits(), "a LIVE-PROOF line of the merged PR"
# a failed live check after the merge (both kinds) starts a worker; one from before that merge does not
for text in ("LIVE check FAILED on https://x.example (2026-12-30): boom", "LIVE-CHECK failed (2026-12-30): `grep x y` exit 1\nThe issue stays open"):
    assert reading(comments=[(text, iso(NOW - 3000))]).waits() == {}, text
    assert 7 in reading(comments=[(text, iso(NOW - 9000))]).waits(), ("an older failure was answered by the merge", text)
# a Fix round line written after the merge starts one
assert reading(body=POINT + "Fix round %s: the alarm is back\n" % time.strftime("%Y-%m-%d %H:%M", time.localtime(NOW - 600))).waits() == {}
# nothing to hold on: no live point, an open PR, a merge older than a reopen, an owner bug with no CAUSES line yet, a red main
for kw in (dict(body="## Acceptance\n- [ ] x\n"), dict(open_pr=True), dict(reopened=iso(NOW - 3600)),
           dict(labels=("ready-for-agent", "owner-reported")), dict(labels=("ready-for-agent", "main-red"))):
    assert reading(**kw).waits() == {}, kw
assert 7 in reading(labels=("ready-for-agent", "owner-reported"), comments=[("CAUSES: 1 (a)", iso(NOW - 3000))]).waits()
# the task text or its comments unreadable: nothing is started this time
w = reading(); w.refuse = (("issue", "view"),)
assert "unreadable" in w.waits().get(7, ""), w.waits()
print("ok test_5562_after_merge")
