"""#3226: the stall alarm. (1) nothing merged for 4 h while a green, reviewed PR waits -> ONE alarm listing each PR with its blocking reason;
(2) an open P0 with no ready-for-agent and no lane label for 2 h -> ONE alarm naming it. Both deduplicated and cleared when the condition ends.
Fake clock, fake cache. Run: python3 tools/runner/test_stall_alarm.py"""
import os, sys, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
sys.argv.append("--dry-run")
import time
import stall_alarm as S

T0 = 1_800_000_000; H = 3600
ts = lambda t: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
BOT = {"login": "oren-study-bot"}

def pr(n, now, verdict="VERDICT: PASS", rollup="SUCCESS", labels=(), merge_state="CLEAN", mergeable="MERGEABLE", armed=False, draft=False, state="OPEN", merged_h=None, owner_q=False):
    head = ts(now - 6 * H)
    p = {"number": n, "state": state, "isDraft": draft, "labels": [{"name": l} for l in labels], "mergeStateStatus": merge_state, "mergeable": mergeable,
         "autoMergeRequest": {"enabledAt": ts(now)} if armed else None, "headRefOid": f"{n:07x}" + "0" * 33,
         "commits": [{"committedDate": head, "statusCheckRollup": {"state": rollup}}],
         "statusCheckRollup": [{"state": rollup, "conclusion": rollup}],
         "comments": [{"body": f"Review head {n:07x}\n{verdict}", "createdAt": ts(now - 5 * H), "author": BOT}] if verdict else [], "createdAt": head}
    if merged_h is not None: p.update(state="MERGED", mergedAt=ts(now - merged_h * H))
    return p
def issue(n, now, labels, age_h):
    return {"number": n, "title": "t", "labels": [{"name": l} for l in labels], "createdAt": ts(now - age_h * H), "updatedAt": ts(now - age_h * H)}
def cache(now, prs=(), issues=()): return {"ts": now, "prs": list(prs), "open": list(issues), "closed": []}

class Fake:
    """#5068: the merge-stall part is a LOG line now (the ladder's STUCK-ITEM is the one alarm): it is collected into `sent` like the P0 message, so the checks below keep their shape."""
    def __init__(s): s.sent, s.runs, s.merge_logs = [], tempfile.mkdtemp(prefix="sa-"), []
    def go(s, now, prs=(), issues=(), owner_q=(), frozen=False, held=()):
        got = []
        def log(m):
            if m.startswith(S.MERGE_LOG): got.append(m[len(S.MERGE_LOG):]); s.sent.append(m[len(S.MERGE_LOG):]); s.merge_logs.append(m)
        r = S.tick(now, cache(now, prs, issues), s.sent.append, log=log, runs=s.runs, owner_prs=owner_q, frozen=frozen, held_prs=held)
        return " ".join(got + ([r] if r else [])) or None

# ---- reasons per PR (pure) ----
now = T0
assert S.reason(pr(1, now, labels=["owner-merge"])) == "owner card"
assert S.reason(pr(2, now), owner_prs=[2]) == "owner card"                      # an open owner question names the PR
assert S.reason(pr(3, now, armed=True)) == "armed"
assert S.reason(pr(4, now, merge_state="BEHIND")) == "behind main" and S.reason(pr(5, now, mergeable="CONFLICTING", merge_state="DIRTY")) == "conflict"     # #3991
assert S.reason(pr(6, now, merge_state="BLOCKED")) == "red check" and S.reason(pr(7, now, merge_state="UNSTABLE")) == "red check"
assert S.reason(pr(8, now)) == "other"
# which PRs wait: open, not draft, a PASS / PASS-NOTES verdict for the head, rollup green
assert [p["number"] for p in S.waiting([pr(1, now), pr(2, now, draft=True), pr(3, now, verdict="VERDICT: FIX x"), pr(4, now, verdict=""), pr(5, now, rollup="FAILURE"),
                                          pr(6, now, state="MERGED", merged_h=1), pr(7, now, verdict="VERDICT: PASS-NOTES fine")])] == [1, 7]

# ---- check 1: no merge for 4 h while a green reviewed PR waits (a log line only since #5068) ----
f = Fake()
waiting = [pr(10, now, labels=["owner-merge"]), pr(11, now, armed=True), pr(12, now, merge_state="BEHIND")]
assert f.go(T0, waiting + [pr(9, now, state="MERGED", merged_h=1)]) is None               # merged 1 h ago: no alarm
now = T0 + 3 * H
assert f.go(now, [pr(10, now, labels=["owner-merge"]), pr(9, now, state="MERGED", merged_h=3.9)]) is None   # 3.9 h
now = T0 + 5 * H
ps = [pr(10, now, labels=["owner-merge"]), pr(11, now, armed=True), pr(12, now, merge_state="BEHIND"), pr(13, now), pr(9, now, state="MERGED", merged_h=4.5)]
m = f.go(now, ps)
assert m and len(f.sent) == 1, f.sent
for want in ("#10", "owner card", "#11", "armed", "#12", "behind main", "#13", "other", "4"): assert want in m, (want, m)
# deduplicated: not repeated every tick, also not when the set of waiting PRs only grows
now2 = now + 10 * 60
assert f.go(now2, ps) is None and f.go(now2 + 3600, ps + [pr(14, now)]) is None and len(f.sent) == 1
# cleared when the condition ends (a merge), and a NEW stall alarms again
now3 = now + 2 * H
assert f.go(now3, ps + [pr(15, now3, state="MERGED", merged_h=0.1)]) is None and len(f.sent) == 1
now4 = now3 + 5 * H
assert f.go(now4, ps) and len(f.sent) == 2
# no waiting PR (nothing green and reviewed) = no alarm, however long nothing merged
g = Fake(); assert g.go(T0 + 20 * H, [pr(1, now, verdict="VERDICT: FIX x"), pr(2, now, draft=True)]) is None and not g.sent
# no merge ever seen in the cache: the clock starts at the first look (a restart never alarms at once)
h = Fake(); assert h.go(T0, [pr(1, T0)]) is None and h.go(T0 + 3 * H, [pr(1, T0)]) is None and h.go(T0 + 5 * H, [pr(1, T0)]) and len(h.sent) == 1

# ---- check 2: an open P0 with no ready-for-agent and no lane label for 2 h ----
p0 = Fake(); now = T0
assert p0.go(now, issues=[issue(3075, now, ["P0"], 1.5)]) is None                         # 1.5 h: too early
m = p0.go(now + H, issues=[issue(3075, now + H, ["P0"], 2.5)])
assert m and "#3075" in m and len(p0.sent) == 1, p0.sent
assert p0.go(now + 2 * H, issues=[issue(3075, now + 2 * H, ["P0"], 3.5)]) is None and len(p0.sent) == 1     # deduplicated
# the fix ends the condition (a lane label, ready-for-agent): cleared, a later new P0 alarms again
assert p0.go(now + 3 * H, issues=[issue(3075, now, ["P0", "pack"], 4.5)]) is None
m = p0.go(now + 4 * H, issues=[issue(3075, now, ["P0"], 6)]); assert m and len(p0.sent) == 2        # the same issue loses its label again: a new alarm
q = Fake()
for ok_labels in (["P0", "ready-for-agent"], ["P0", "core"], ["P0", "pack"], ["P0", "review"], ["P1"], ["P0", "in-progress"]):
    assert q.go(T0, issues=[issue(1, T0, ok_labels, 9)]) is None, ok_labels
assert not q.sent
two = Fake(); m = two.go(T0, issues=[issue(5, T0, ["P0"], 3), issue(6, T0, ["P0", "bug"], 8)]); assert "#5" in m and "#6" in m and len(two.sent) == 1
# ---- #3991: held, conflict, script approver ----
now = T0
# a conflicting PR is named 'conflict', not 'behind main'; a PR only behind main stays 'behind main'
assert S.reason(pr(20, now, mergeable="CONFLICTING", merge_state="DIRTY")) == "conflict"
assert S.reason(pr(21, now, mergeable="CONFLICTING", merge_state="BEHIND")) == "conflict"
assert S.reason(pr(22, now, merge_state="BEHIND")) == "behind main"
# a PR that waits for the script approver (approver-first files, read from the cache) is not named 'owner card', even with an owner label
ap = {**pr(23, now, labels=["owner-merge"]), "files": [{"path": "tools/owner_scripts/x.py", "additions": 1, "deletions": 0}]}
assert S.reason(ap) == "script approver", S.reason(ap)
assert S.reason({**pr(24, now), "files": [{"path": "FLOW.md", "additions": 1, "deletions": 0}]}) == "script approver"
assert S.reason(ap, owner_prs=[23]) == "owner card"                              # a real open owner card (the approver rejected) is an owner card
assert S.reason({**ap, "files_cut": True}) == "owner card"                         # a cut file list is not read as approver-first
assert S.reason({**pr(25, now), "files": [{"path": "oren2/talents.js", "additions": 1, "deletions": 0}]}) == "other"
# a PR the owner held ('not now' for its head) is not listed and does not raise the alarm alone
hd = Fake(); now = T0 + 5 * H
merged = pr(9, now, state="MERGED", merged_h=4.5)
assert hd.go(now, [pr(30, now), merged], held=[30]) is None and not hd.sent
m = hd.go(now, [pr(30, now), pr(31, now), merged], held=[30])
assert m and "#31" in m and "#30" not in m and "1 green reviewed" in m, m
# the message names the three cases right
cf = Fake(); m = cf.go(now, [pr(40, now, mergeable="CONFLICTING", merge_state="DIRTY"), ap, merged])
assert "#40 conflict" in m and "#23 script approver" in m and "owner card" not in m and "behind main" not in m, m

# both checks at once = ONE message with both parts
both = Fake(); now = T0 + 6 * H
m = both.go(now, [pr(1, now), pr(9, now, state="MERGED", merged_h=5)], issues=[issue(7, now, ["P0"], 3)])
assert m and "#1" in m and "#7" in m and len(both.sent) == 2      # #5068: the merge part is a log line, the P0 part the one message
# frozen: no alarm
fr = Fake(); assert fr.go(T0 + 9 * H, [pr(1, T0)], issues=[issue(7, T0, ["P0"], 30)], frozen=True) is None and not fr.sent
# the watchdog runs it as a step
import watchdog as W
assert callable(W.stall_alarm_tick) and any(name == "stall_alarm_tick" for name, _ in W._tail_steps()), "stall_alarm_tick is not a watchdog step"
print("test_stall_alarm: ok")
