#!/usr/bin/env python3
"""#2895 factory journal: every merge and the missing event kinds are recorded. Synthetic data only.
Seams: the real hooks (runner.stat, runner.hc, review_log.record, dot_request.request, sos.tick, runner's Ended path by its source), journal_events.note / on_*,
journal_merges (merged_prs, reconcile, check, backfill_*, tick) and the journal reader. The owner_q hooks are tested in test_owner_q.py.
Run: python3 tools/runner/test_journal_complete.py"""
import json, os, sys, tempfile
from pathlib import Path
os.environ["OREN_TEST"] = "1"
RUNS = Path(tempfile.mkdtemp(prefix="jcomp-runs-")); os.environ["RUNNER_RUNS"] = str(RUNS)
os.environ["PRIVATE_NAMES"] = "Zzkidname"
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.argv.append("--dry-run")
import factory_journal as J
import journal_events as E
import journal_merges as M

fails = []
def check(c, m):
    if not c: fails.append(m); print("FAIL", m)
T = 1_800_000_000
def fresh(): return Path(tempfile.mkdtemp(prefix="jcomp-"))
def evs(runs, **kw): return J.read(runs=runs, **kw)

# ---- Acceptance 1: EVERY MERGE PATH is recorded, one test per path
# path 1: the runner's own merge step (runner.stat "merged" -> work_merged)
import runner as R
R.RUNS = RUNS
R.stat(8001, "pack", "start", where="cloud"); R.stat(8001, "pack", "merged", by="auto")
w = evs(RUNS, event="work_merged", task=8001)
check(len(w) == 1 and w[0]["detail"].get("by") == "auto", "path runner merge step: work_merged: %r" % w)
# path 2: GitHub auto-merged / merged elsewhere and the runner only saw the run END (runner's `Ended` path)
r2 = fresh(); E.on_merged(r2, 8002, "github", T)
w = evs(r2, event="work_merged")
check(len(w) == 1 and w[0]["task"] == 8002 and w[0]["detail"]["by"] == "github" and w[0]["ts"] == T, "path ended (merged by GitHub): work_merged: %r" % w)
src = (HERE / "runner.py").read_text(encoding="utf-8")
ended = src[src.index("except Ended as e:"):src.index("except Parked as e:")]
check("journal_events.on_merged(RUNS, n" in ended and ended.index("on_merged") > ended.index("find_pr_merged(n, started) or isinstance(e, EndedMerged)"),
      "the Ended branch calls on_merged only when the PR really was merged")
# path 3: owner merge / fast path / batch / any other: no runner event at all, GitHub is the source (pr_merged)
r3 = fresh()
prs = M.merged_prs([{"number": 501, "mergedAt": "2027-01-15T08:00:05Z", "body": "Summary\n\nFixes some-owner/some-repo#2895\nFixes #2896"},
                    {"number": 502, "mergedAt": "2027-01-15T09:30:00Z", "body": "owner hand fix, no issue"},
                    {"number": 503, "mergedAt": None, "body": "open, not merged"}, {"number": "x"}, "junk"])
check([p["pr"] for p in prs] == [501, 502] and prs[0]["issues"] == [2895, 2896] and prs[1]["issues"] == [], "merged_prs: only merged ones, the fixed issues read from the body: %r" % prs)
check(M.reconcile(r3, prs) == 2, "reconcile writes one event per merged PR the journal lacks")
pm = evs(r3, event="pr_merged")
check([e["detail"]["pr"] for e in pm] == [501, 502] and pm[0]["task"] == 2895 and pm[0]["source"] == "github" and "task" not in pm[1], "path other (owner, fast path, batch): pr_merged with the PR and its first issue: %r" % pm)
check(pm[0]["ts"] == prs[0]["ts"], "the event time is GitHub's mergedAt, not now")
check(M.reconcile(r3, prs) == 0 and len(evs(r3, event="pr_merged")) == 2, "reconcile twice adds nothing")
check("Zzkidname" not in json.dumps(evs(r3)), "neutral: no text from the PR is stored")

# ---- Acceptance 1 (second half): a check compares the journal with GitHub merges for one day
r4 = fresh()
day = [{"number": 600 + i, "mergedAt": "2027-01-20T%02d:10:00Z" % (6 + i), "body": "Fixes #%d" % (7000 + i)} for i in range(5)] + \
      [{"number": 700, "mergedAt": "2027-01-21T07:00:00Z", "body": "next day"}]
P = M.merged_prs(day); d0 = M._epoch("2027-01-20T00:00:00Z"); d1 = d0 + 86400
E.on_merged(r4, 7000, "auto", P[0]["ts"]); E.note(r4, "github", "pr_merged", task=7001, ts=P[1]["ts"], detail={"pr": 601})      # the journal has 2 of the 5 merges
c = M.check(r4, P, d0, d1)
check(c["github"] == 5 and c["journal"] == 1 and c["missing"] == [600, 602, 603, 604], "the check names the merges of that day the journal lacks: %r" % c)
check(c["work_merged_missing"] == [7001, 7002, 7003, 7004], "and the issues with no work_merged (merged outside the runner's step): %r" % c)
M.reconcile(r4, P, d0, d1)
c = M.check(r4, P, d0, d1)
check(c["missing"] == [] and c["journal"] == 5 and c["github"] == 5, "after the tick nothing is missing: %r" % c)
check(len(evs(r4, event="pr_merged", since=d1)) == 0, "the next day's merge is not touched by a one-day reconcile")

# the watchdog tick: one cached GitHub read, writes the gap, then waits TICK_EVERY_S; the first run also backfills
r5 = fresh(); calls = []
def gh(*a): calls.append(a); return 0, json.dumps([{"number": 800, "mergedAt": "2027-01-20T10:00:00Z", "body": "Fixes #8800"}])
now = M._epoch("2027-01-20T12:00:00Z")
check(M.tick(r5, now, gh) == 1 and len(calls) == 1 and calls[0][:3] == ("pr", "list", "--state") and "merged" in calls[0], "tick: one read of the merged PRs, one event written: %r" % (calls,))
check(M.tick(r5, now + 60, gh) == 0 and len(calls) == 1, "tick: within %d s it does not read GitHub again" % M.TICK_EVERY_S)
check(M.tick(r5, now + M.TICK_EVERY_S + 1, gh) == 0 and len(calls) == 2 and len(evs(r5, event="pr_merged")) == 1, "tick: later it reads again and adds nothing twice")
check(M.tick(fresh(), now, lambda *a: (1, "network down")) == 0, "tick: GitHub unreadable -> nothing written, no error")
wd = (HERE / "watchdog.py").read_text(encoding="utf-8")
check('step("journal_merges_tick"' in wd and "journal_merges.tick" in wd, "the watchdog runs the merge reconcile")

# ---- Acceptance 2: reviews, CI, owner questions/answers, restarts, Dot requests, stopped message wakes
# reviews: every record in review_log (first review, re-review, approver run) is a journal event
import review_log
r6 = fresh()
review_log.record(901, "abcdef1234567890", "opus", "high", "review", "pass", runs=r6, now=T)
review_log.record(901, "abcdef1234567890", "sonnet", "medium", "review", "fix", runs=r6, now=T + 60)
review_log.record(902, "0123456789ab", "opus", "high", "approver", "approve", runs=r6, now=T + 90)
rv = evs(r6, event="review_done")
check([(e["detail"]["pr"], e["detail"]["verdict"], e["severity"]) for e in rv] == [(901, "pass", "info"), (901, "fix", "warn"), (902, "approve", "info")], "reviews: pr + verdict + severity: %r" % rv)
check(rv[0]["detail"]["model"] == "opus" and rv[0]["detail"]["effort"] == "high" and rv[0]["detail"]["head"] == "abcdef123456" and rv[0]["ts"] == T, "reviews: model, effort, short head, event time")
# tests of the tester
R.stat(8003, "pack", "test_pass", level="T2"); R.stat(8003, "pack", "test_fail", level="T2", cause="test"); R.stat(8003, "pack", "test_skip", level="T1")
tr = evs(RUNS, event="test_result", task=8003)
check([(e["detail"]["result"], e["severity"]) for e in tr] == [("pass", "info"), ("fail", "warn"), ("skip", "info")], "test results: %r" % tr)
# CI results
r7 = fresh()
for rc in (6, 5, 0, 2, 4): E.on_ci(r7, 8004, rc)
ci = evs(r7, event="ci_result", task=8004)
check([(e["detail"]["result"], e["severity"]) for e in ci] == [("red", "warn"), ("timeout", "warn"), ("green", "info"), ("conflict", "warn"), ("failed", "warn")], "CI results: %r" % ci)
body = src[src.index("def integrate():"):src.index("rounds = [0]")]
check("return red_integrate(" in body and "merge_round(" in body and "on_ci(_R().RUNS, n, rc)" in (Path(__file__).with_name("merge.py").read_text(encoding="utf-8").split("def merge_round(", 1)[1].split("\ndef ", 1)[0]), "the runner's integrate step reports every merge try")
# #6763: the early CI RED return skips merge_round: it reports its round too
saved = R.RUNS, R.merge_red_state, R.not_here
R.RUNS = fresh()
R.merge_red_state = lambda pr, log: ({"headRefOid": "a" * 40, "state": "OPEN", "baseRefName": R.BRANCH}, ["tests"], "key")
R.not_here = lambda: ""
try:
    got = R.red_integrate(8005, 9, None, "a" * 40, {}, lambda: (0, "merged"))
    ci = evs(R.RUNS, event="ci_result", task=8005)
    check(got[0] == 6 and [e["detail"]["result"] for e in ci] == ["red"], "the early CI RED return is journalled: %r %r" % (got, ci))
finally: R.RUNS, R.merge_red_state, R.not_here = saved
# restarts
r8 = fresh()
E.on_restart(r8, "control", "orchestrator", 0, "closed"); E.on_restart(r8, "control", "inspector", 1, "finished"); E.on_restart(r8, "watchdog", "watchdog", 0, "new code on main")
rs = evs(r8, event="restarted")
check([(e["detail"]["name"], e["severity"]) for e in rs] == [("orchestrator", "info"), ("inspector", "error"), ("watchdog", "info")], "restarts, a failed start is an error: %r" % rs)
check("journal_events.on_restart(R.RUNS, \"control\"" in wd and "journal_events.on_restart(R.RUNS, \"watchdog\"" in wd, "the watchdog's control restart and self-restart both write it")
import sos as S
class IO:
    def __init__(self): self.lanes, self.ready, self.starts, self.poller, self.code, self.runs, self.logs = 1, 3, [], (4242, T - 100, 0), T + 5, r8, []
    def send(self, t): return 0
    def kill(self, pid): pass
    def restart(self, pid): pass
    def log(self, t): self.logs.append(t)
S.tick(T + 60, IO(), Path(tempfile.mkdtemp()) / "sos.json")
check(any(e["detail"].get("what") == "poller" for e in evs(r8, event="restarted")), "a stale poller restarted by the watchdog is a restart: %r" % evs(r8, event="restarted"))
# Dot requests (the real request(), fake post and queue)
import dot_request as DR
R_ = DR.R; old_runs = R_.RUNS; R_.RUNS = r6
try:
    posted = []
    ok = DR.request("merge-abc1", "A", "merge PR 5 now? recommendation: yes", ref="abc1", post=lambda w, t, **k: posted.append(w), queue=lambda i: None, seen={}, names=[], kind="keep_question")
    bad = DR.request("x", "A", "text", post=lambda w, t, **k: None, queue=lambda i: None, seen={}, names=[])
    blocked = DR.request("merge-abc2", "A", "token ghp_abcdefghijklmnopqrstuvwxyz0123456789 here", post=lambda w, t, **k: None, queue=lambda i: None, seen={}, names=[], log=lambda m: None)
finally: R_.RUNS = old_runs
dr = evs(r6, event="dot_request")
check([e["detail"]["result"] for e in dr] == [ok, bad, blocked] == ["ok", "refused", "blocked"], "Dot requests: ok, refused and blocked are all recorded: %r" % dr)
check(dr[0]["detail"]["key"] == "merge-abc1" and dr[0]["detail"]["kind"] == "keep_question" and "ghp_" not in json.dumps(evs(r6)) and "recommendation" not in json.dumps(dr), "Dot requests: key, class, kind, result; never the text")
# stopped message wakes: runner.hc send (a fake herdr call)
R.RUNS = RUNS
_run = R.run
for rc_, want in ((0, "message_sent"), (1, "message_failed")):
    R.run = lambda cmd, timeout=None, **kw: (rc_, "")      # a fake herdr: the test never reaches the real one (#2802)
    n0 = len(evs(RUNS, event=want))
    R.hc("send", "orchestrator", "a secret sounding message text that must never be stored", timeout=10)
    got = evs(RUNS, event=want)
    check(len(got) == n0 + 1 and got[-1]["detail"]["target"] == "orchestrator", "hc send ends as %s with the target only: %r" % (want, got[-1:]))
check("secret sounding" not in json.dumps(evs(RUNS)), "a message text is never stored")
R.hc("get", "orchestrator", "--json", timeout=10); R.run = _run
check(not [e for e in evs(RUNS, event="message_sent") if e["detail"].get("target") == "get"], "only `send` is a message")

# ---- Acceptance 5: older history is filled in only from exact sources, with the source's own time, once
r9 = fresh(); NOW = T + 40 * 86400
(r9).mkdir(exist_ok=True)
(r9 / "stats.jsonl").write_text("\n".join(json.dumps(x) for x in [
    {"ts": T + 100, "issue": 8101, "lane": "pack", "event": "merged", "by": "auto"}, {"ts": T + 200, "issue": 8101, "lane": "pack", "event": "start"},
    {"ts": T + 300, "issue": 8102, "lane": "core", "event": "test_fail", "level": "T2"}, {"ts": NOW - 91 * 86400, "issue": 8103, "event": "merged"}]) + "\n{bad\n", encoding="utf-8")
review_log.record(910, "aa11bb22cc33", "opus", "high", "review", "pass", runs=r9, now=T + 400)
n_before = len(evs(r9))
bs = M.backfill_stats(r9, NOW); br = M.backfill_reviews(r9, NOW)
check(bs == 2 and br == 0, "backfill: merged + test_result from stats.jsonl; the review is already in the journal (written live above): %d %d" % (bs, br))
w = evs(r9, event="work_merged")
check(len(w) == 1 and w[0]["ts"] == T + 100 and w[0]["task"] == 8101 and w[0]["detail"]["attempt"] == "unknown", "backfilled with the source's own time, attempt unknown (never guessed): %r" % w)
check(not evs(r9, task=8103), "history older than the keep time is not filled in")
check(M.backfill_stats(r9, NOW) == 0 and M.backfill_reviews(r9, NOW) == 0, "backfill twice adds nothing")
# a review that was written before the journal existed: only the log has it
(r9 / "review_log.jsonl").write_text((r9 / "review_log.jsonl").read_text(encoding="utf-8") + json.dumps({"ts": T + 50, "pr": 911, "head": "dd44", "kind": "review", "model": "opus", "effort": "high", "verdict": "fix"}) + "\n", encoding="utf-8")
check(M.backfill_reviews(r9, NOW) == 1 and [e["detail"]["pr"] for e in evs(r9, event="review_done")] == [911, 910], "a review only the log knew is filled in, in time order: %r" % [e["detail"]["pr"] for e in evs(r9, event="review_done")])
doc = (HERE / "journal_merges.py").read_text(encoding="utf-8")
check("NOT filled in" in doc and "owner questions" in doc, "the module says what cannot be filled in")

# ---- the command line: refuses unknown flags
check(M.main(["bogus"]) == 2 and M.main(["check", "--nope"]) == 2, "the command line refuses what it does not know")

# ---- review of #2902: a backfill with a REAL clock (events many days old) must not rotate on every append: a handful of files, not one per event
import time as _t
r10 = fresh(); real = _t.time()
(r10 / "stats.jsonl").write_text("\n".join(json.dumps({"ts": int(real) - (63 - i) * 3600 * 7, "issue": 9000 + i, "event": "merged", "by": "auto"}) for i in range(60)) + "\n", encoding="utf-8")
for i in range(40): review_log.record(950 + i, "aa", "opus", "high", "review", "pass", runs=r10, now=int(real) - (42 - i) * 3600 * 9)
for f in (r10 / "journal").glob("*"): f.unlink()          # the live writes of review_log.record are not the backfill: start empty
check(M.backfill_stats(r10, real) == 60 and M.backfill_reviews(r10, real) == 40, "backfill with the real clock writes every old event")
nf = len(list((r10 / "journal").glob("events*.jsonl")))
check(nf <= 2, "100 old events written at once make at most 2 files, not one each: %d files" % nf)
check(len(evs(r10)) == 100 and [e["ts"] for e in evs(r10)] == sorted(e["ts"] for e in evs(r10)), "all of them are read back, in time order")
check(M.tick(fresh(), real, lambda *a: (0, json.dumps([{"number": 1000 + i, "mergedAt": _t.strftime("%Y-%m-%dT%H:%M:%SZ", _t.gmtime(real - (5 + i) * 86400)), "body": ""} for i in range(30)]))) == 30,
      "the first tick writes the old merges")

print("FAILED: %d" % len(fails) if fails else "ok test_journal_complete")
sys.exit(1 if fails else 0)
