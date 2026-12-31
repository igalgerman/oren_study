"""#3647: a verdict posted by a hand-started (`runner.py --cloud-review`) or gap-started (watchdog review_gap_tick) cloud review is recorded in review_log
(model, effort, verdict) without a second review; also a LATE verdict comment; only a comment after a start THIS runner made counts.
Run: python3 tools/runner/test_review_log_hand_3647.py"""
import os, sys, json, tempfile, pathlib
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
sys.argv.append("--dry-run")
import hand_review as H, review_log as RL, runner as R, watchdog as W, trust

RUNS = pathlib.Path(os.environ["RUNNER_RUNS"])
BOT = trust.BOTS[0]
HEAD = "58750ae" + "0" * 33
def cm(body, at, who=BOT): return {"author": {"login": who}, "createdAt": at, "body": body}
def fresh(): d = pathlib.Path(tempfile.mkdtemp(prefix="hr-")); return d
def verdicts(d): return [(r["pr"], r["head"], r["model"], r["effort"], r["verdict"], r["kind"]) for r in RL.rows(d)]

# 1. a hand-started review: the verdict comment is logged with the model + effort of the start, once
d = fresh()
H.note(3593, HEAD, 3411, "opus", "high", "hand", since="2026-12-12T10:00:00Z", runs=d)
cs = [cm("VERDICT: PASS-NOTES polish a; b", "2026-12-12T10:20:00Z")]
assert H.settle(3593, cs, head_now=HEAD, runs=d) == 1
assert verdicts(d) == [(3593, HEAD, "opus", "high", "notes", "review")], verdicts(d)
assert RL.opus_pass(3593, HEAD, d), "merge_ok sees an Opus medium+ PASS on exactly this head"
assert H.settle(3593, cs, head_now=HEAD, runs=d) == 0 and len(RL.rows(d)) == 1, "logged once, never twice"

# 2. only a comment from a session this runner started counts
d = fresh()
assert H.settle(77, [cm("VERDICT: PASS", "2026-12-12T10:20:00Z")], head_now=HEAD, runs=d) == 0 and not RL.rows(d), "no start noted: nothing logged"
H.note(77, HEAD, 5, "opus", "medium", "hand", since="2026-12-12T10:00:00Z", runs=d)
assert H.settle(77, [cm("VERDICT: PASS", "2026-12-12T10:20:00Z", who="someone-else")], head_now=HEAD, runs=d) == 0, "untrusted author never counts"
assert H.settle(77, [cm("VERDICT: PASS", "2026-12-12T09:00:00Z")], head_now=HEAD, runs=d) == 0, "a comment older than the start is not this review"
assert H.settle(77, [cm("looks fine VERDICT PASS", "2026-12-12T10:20:00Z")], head_now=HEAD, runs=d) == 0, "no VERDICT line"
assert H.settle(77, [cm("VERDICT: PASS for head 1234567", "2026-12-12T10:20:00Z")], head_now=HEAD, runs=d) == 0, "a comment naming another head"
assert H.settle(77, [cm("VERDICT: PASS", "2026-12-12T10:20:00Z")], head_now="f" * 40, runs=d) == 0, "the head moved after the start: not logged for the new head"
assert not RL.rows(d)
assert H.settle(78, [cm("VERDICT: PASS", "2026-12-12T10:20:00Z")], head_now=HEAD, runs=d) == 0, "another PR's start does not count"
assert H.settle(77, [cm("VERDICT: FIX do x", "2026-12-12T10:20:00Z")], head_now=HEAD, runs=d) == 1 and verdicts(d)[-1][4] == "fix"

# 3. LATE verdict: the runner's own wait ended with verdict none; the comment arrives later and is still logged (verdict none row does not block)
d = fresh()
RL.record(3624, HEAD, "opus", "medium", "review", "none", d)
H.note(3624, HEAD, 3348, "opus", "medium", "lane", since="2026-12-13T08:00:00Z", runs=d)
assert H.settle(3624, [cm("VERDICT: PASS-NOTES x", "2026-12-13T09:05:00Z")], head_now=HEAD, runs=d) == 1
assert RL.pass_on_head(3624, HEAD, d) == "notes" and RL.opus_pass(3624, HEAD, d)

# 3b. the lane flow already logged a real verdict after the start: no duplicate row
d = fresh()
H.note(9, HEAD, 1, "opus", "medium", "hand", since="2026-12-13T08:00:00Z", runs=d)
RL.record(9, HEAD, "opus", "medium", "review", "pass", d)
assert H.settle(9, [cm("VERDICT: PASS", "2026-12-13T09:00:00Z")], head_now=HEAD, runs=d) == 0 and len(RL.rows(d)) == 1

# 4. the hand start (runner.cloud_job) passes model + effort and notes the start
d = fresh(); R_runs = R.RUNS; R.RUNS = d
calls = []
def st(n, t, cwd, **k): calls.append(k); return {"ok": True, "url": "https://claude.ai/code/session_1"}
pv = lambda pr: {"number": pr, "headRefName": "lane/7", "body": "Fixes #7", "headRefOid": HEAD, "labels": [{"name": "model:opus"}]} if R.cur_repo() == R.REPO else None      # #6801: asked in every repo; this PR is the factory's
try:
    out = R.cloud_job(7, "review", pr=70, start=st, pr_view=pv)
    assert out.startswith("started") and calls == [{"model": "opus", "effort": "medium", "take_as": "review-7-pr70"}], (out, calls)      # #4806: model:opus alone reviews on medium
    assert H.pending(d) and H.pending(d)[0]["head"] == HEAD and H.pending(d)[0]["how"] == "hand"
    assert H.settle(70, [cm("VERDICT: PASS", H.iso(None, plus=60))], head_now=HEAD, runs=d) == 1 and RL.opus_pass(70, HEAD, d)
finally: R.RUNS = R_runs

# 5. the gap start (watchdog.review_gap_tick) passes model + effort, notes the start, and the same tick settles a verdict that arrived
d = fresh(); w_runs = W.R.RUNS; W.R.RUNS = d
ok = [dict(name="build", conclusion="SUCCESS", status="COMPLETED")]
pr = dict(number=11, isDraft=False, labels=[], autoMergeRequest=None, statusCheckRollup=ok, updatedAt="2026-12-01T00:00:00Z", createdAt="2026-12-01T00:00:00Z",
          headRefName="lane/8", headRefOid=HEAD, body="", comments=[], commits=[{"committedDate": "2026-12-01T00:00:00Z"}])
starts = []
def launch(n, task, cwd, name=None, **k): starts.append((n, name, k)); return {"ok": True, "error": ""}
sv = W.R.gh, W.alarm, W.windows, W.locked_issues, W._pl_read
W.R.gh = lambda *a, **k: (0, "[]")
W.alarm = lambda *a, **k: None; W.windows = lambda: []; W.locked_issues = lambda: set()
W._pl_read = lambda fields: (0, json.dumps([pr]))
try:
    W.review_gap_tick(now=1e10, ts=[], launch=launch, seen_path=d / "seen.json")
    assert starts == [(8, "review-8", {"model": "opus", "effort": "medium", "take_as": "review-8-pr11"})], starts
    p = H.pending(d); assert p and p[0]["pr"] == 11 and p[0]["head"] == HEAD and p[0]["how"] == "gap", p
    pr["comments"] = [cm("VERDICT: PASS", H.iso(None, plus=120))]
    W.review_gap_tick(now=1e10, ts=[], launch=launch, seen_path=d / "seen.json")
    assert verdicts(d) == [(11, HEAD, "opus", "medium", "pass", "review")], verdicts(d)
finally: W.R.gh, W.alarm, W.windows, W.locked_issues, W._pl_read = sv; W.R.RUNS = w_runs
# 6. #4720: the verdict is logged FIRST, from a small read of only the PRs with a pending start, even when the big PR-list read times out
d = fresh(); w_runs = W.R.RUNS; W.R.RUNS = d
H.note(12, HEAD, 9, "opus", "medium", "hand", since="2026-12-12T10:00:00Z", runs=d)
H.note(13, HEAD, 9, "opus", "medium", "hand", since="2026-12-12T10:00:00Z", runs=d)
reads = []
def fake_gh(*a, **k):
    reads.append(a)
    if a[:2] == ("pr", "view") and a[2] == "12": return 0, json.dumps({"headRefOid": HEAD, "comments": [cm("VERDICT: PASS", "2026-12-12T10:30:00Z")]})
    return 1, ""
def boom(fields): raise RuntimeError("read timed out")
sv = W.R.gh, W.alarm, W.windows, W.locked_issues, W._pl_read
W.R.gh = fake_gh; W.alarm = lambda *a, **k: None; W.windows = lambda: []; W.locked_issues = lambda: set(); W._pl_read = boom
try:
    try: W.review_gap_tick(now=1e10, ts=[], launch=launch, seen_path=d / "seen.json")
    except RuntimeError: pass
    assert verdicts(d) == [(12, HEAD, "opus", "medium", "pass", "review")], verdicts(d)
    assert {a[2] for a in reads if a[:2] == ("pr", "view")} == {"12", "13"}, "reads only the PRs with a pending start"
finally: W.R.gh, W.alarm, W.windows, W.locked_issues, W._pl_read = sv; W.R.RUNS = w_runs

# 7. #5927: a started review with no verdict past the timeout is dead: the stuck ladder shows the PR, and after one last look settle_pending reads it no more
import stuck_wire as SW
d = fresh(); w_runs = W.R.RUNS; W.R.RUNS = d; env = os.environ["RUNNER_RUNS"]; os.environ["RUNNER_RUNS"] = str(d)
now = 1_800_000_000
def gh_pr(n, head=HEAD): return dict(number=n, state="OPEN", isDraft=False, labels=[], statusCheckRollup=ok, updatedAt=H.iso(now - 90000), createdAt=H.iso(now - 90000),
                                     headRefName=f"lane/{n}", headRefOid=head, body=f"Fixes #{n}", comments=[], commits=[{"committedDate": H.iso(now - 90000)}], files=[{"path": "tools/x.py"}])
def refused(*prs): return sorted(r["n"] for r in SW.pr_rows(W, {"prs": list(prs)}, now) if r["kind"] == "refused")
try:
    (d / "review_gap.json").write_text(json.dumps({"40": HEAD}), encoding="utf-8")
    H.note(40, HEAD, 40, "opus", "medium", "gap", since=H.iso(now - 600), runs=d)          # gap start, still running
    H.note(41, HEAD, 41, "opus", "medium", "hand", since=H.iso(now - 7200), runs=d)        # hand start, dead: no review-gap mark
    H.note(42, HEAD, 42, "opus", "medium", "lane", since=H.iso(now - 7200), runs=d)        # lane wait ended with verdict none, dead
    RL.record(42, HEAD, "opus", "medium", "review", "none", d)
    H.note(43, "f" * 40, 43, "opus", "medium", "hand", since=H.iso(now - 7200), runs=d)    # dead start of an OLD head hides nothing and claims nothing
    H.note(44, HEAD, 44, "opus", "medium", "hand", since=H.iso(now - 7200), runs=d)        # dead start, but the head has a real verdict since
    RL.record(44, HEAD, "opus", "medium", "review", "pass", d)
    all_ = [gh_pr(n) for n in (40, 41, 42, 43, 44)]
    assert refused(*all_) == [41, 42], refused(*all_)
    reads = []
    def read(n): reads.append(n); return [], HEAD
    H.settle_pending(read, runs=d, now=now)
    assert sorted(reads) == [40, 41, 42, 43, 44]
    reads.clear(); H.settle_pending(read, runs=d, now=now)
    assert reads == [40], ("a timed-out start is read no more", reads)
    assert refused(*all_) == [41, 42], ("still shown after the start was closed", refused(*all_))
    H.note(41, HEAD, 41, "opus", "medium", "gap", since=H.iso(now - 60), runs=d)
    assert refused(*all_) == [42], "a new start on the head: waiting again"
    H.note(45, HEAD, 45, "opus", "medium", "hand", since=H.iso(now - 7200), runs=d)
    assert H.settle_pending(lambda n: ([cm("VERDICT: PASS", H.iso(now - 100))], HEAD) if n == 45 else None, runs=d, now=now) == 1, "a late verdict found on the last look is still logged"
finally: W.R.RUNS = w_runs; os.environ["RUNNER_RUNS"] = env
print("ok #3647 hand / gap / late cloud review verdicts are logged")
