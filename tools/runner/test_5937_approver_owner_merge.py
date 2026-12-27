"""#5937: an owner-merge PR with no owner-only reason and an Opus PASS on its head gets the Opus merge approver (a carried review PASS is no
approver APPROVE). The measured cases: PR 5620 / 5754 (label owner-merge, Opus PASS on the head) got an owner card instead.
Run: python3 tools/runner/test_5937_approver_owner_merge.py"""
import os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["RUNS_DIR"] = os.environ["RUNNER_RUNS"]
sys.argv.append("--dry-run")
import review_log, runner as R, mergegap, merge_ok

FILES = [{"path": "tools/runner/stats.py", "status": "modified"}]
D = {"labels": ["owner-merge"]}
starts = []
R.remote.start = lambda *a, **k: starts.append(k.get("name")) or {"ok": True}
R._approver_files_read = lambda pr, log=None: (list(FILES), {}, "")
R._approver_files = lambda pr, log=None: (list(FILES), {})
R._approver_carried = R._approver_reject_carried = lambda *a, **k: ""
R._pr_comments = lambda pr, log=None: []
R._MO.pr_field = lambda pr, field: {"comments": []}
R.gh = lambda *a, **k: (0, '{"body": "Fixes #5720", "labels": [{"name": "owner-merge"}], "comments": []}')
R.ISSUE_LABELS = lambda n, log=None: ["keep-owner"] if n == 61 else []
def passed(pr, head): review_log.record(pr, head, "opus", "medium", "review", "pass", R.RUNS)

# 1. same-head Opus PASS + owner-merge: the approver starts, once for that head
H = "a" * 40; passed(5620, H)
assert R.skip_model_run(5620, H, opus_only=True) == "same-head"
assert R._approver_ask(5620, H, [5615], D) is True and starts == ["approver-5620"], starts
assert R._approver_ask(5620, H, [5615], D) is False and len(starts) == 1, starts
# ... a PR without the owner label stays skipped (#4611)
passed(41, H)
assert R._approver_ask(41, H, [9], {"labels": []}) is False and len(starts) == 1, starts

# 1b. the real path for a PR with no live lane (its card already asked): the watchdog's Tier R step starts it, no card, and waits
def row(pr, n, head, labels): return {"pr": pr, "n": n, "sha": head, "held": "tier-r", "untested": False, "labels": labels,
                                      "body": f"Fixes #{n}", "title": "t", "verdict": "VERDICT: PASS", "since": 0, "p0": False, "auto": False}
def step(r):
    cards, alarms = [], []
    mergegap.tier_r_step([r], {}, lambda k: (1, "no"), lambda *a: alarms.append(a), 0, card=cards.append, gate=lambda r: "closed",
                         wait_min=10 ** 9, rejected=lambda r: False, declined=lambda r: "")
    return cards, alarms
starts.clear(); H2 = "b" * 40; passed(5754, H2)
for _ in range(2): assert step(row(5754, 5720, H2, ["owner-merge"])) == ([], [])
assert starts == ["approver-5754"], starts
# ... its open owner card is moot while that run works, and the lane's hold is not released by the review PASS alone
assert merge_ok.approver_working(5754, H2) is True
# ... a live lane: it waits for the approver (no card), and the review PASS alone does not release the hold (else: release / wait every pass)
cards = []
R.MERGE_OK, R.AUTO_OK, R.MERGE_OK_POST, R.disable_auto = (lambda *a: "closed"), (lambda *a: False), (lambda *a, **k: cards.append(a)), (lambda *a, **k: None)
H5 = "f" * 40; passed(5700, H5)
try: R.merge_ok_wait(5700, H5); raise SystemExit("did not wait")
except R.MergeOkWaiting as e: assert e.model and e.kind == "owner-label" and cards == [], (e.kind, cards); R.merge_ok_hold(5720, e)
assert starts[-1] == "approver-5700" and R.held_merge_ok(5720, {"sha": H5}) is True, starts

# #5806 / PR 5783: workflow paths can be Tier R without an explicit label or a named kind.
from unittest.mock import patch
wf = ".github/workflows/ci.yml"
workflow = ([{"path": wf}], {wf: "+      - run: echo hi"})
H7 = "7" * 40
passed(5783, H7)
with (patch.object(R, "_approver_files_read", return_value=(*workflow, "ok")),
      patch.object(R, "_approver_files", return_value=workflow)):
    assert step(row(5783, 5806, H7, [])) == ([], [])
assert starts[-1] == "approver-5783", starts

# 2. owner-only: no approver run, the owner card stays
starts.clear(); H3 = "c" * 40; passed(60, H3)
ko = ["keep-owner", "owner-merge"]
assert R._approver_ask(60, H3, [61], {"labels": ko}) is False and starts == []
cards, alarms = step(row(60, 61, H3, ko))
assert [c["pr"] for c in cards] == [60] and starts == [] and alarms == [], (cards, alarms)
# ... also when keep-owner sits only on the issue (the PR's own labels show owner-merge alone): the card is not retired
assert merge_ok.approver_working(60, H3, [61]) is False

# ... #6000: the log says the owner-only reason, never "the Opus review carries" (that line hid the cause of #5937)
logs = []; real_log, R.log_to = R.log_to, lambda log, m: logs.append(m)
H6 = "9" * 40; passed(62, H6)
assert R._approver_ask(62, H6, [63], {"labels": ko}) is False and starts == []
assert any("stays with the owner: labelled keep-owner" in m for m in logs) and not any("carries" in m for m in logs), logs
assert "carries" not in R.approver_not_started_why(62, H6, [63])
# ... a PR with no owner reason and no approver kind still says that the review carries
logs.clear(); passed(64, H6)
assert R._approver_ask(64, H6, [65], {"labels": []}) is False and any("the Opus review carries" in m for m in logs), logs
R.log_to = real_log

# 3. a carried APPROVE or one already given for the head: no second run
H4 = "d" * 40; passed(70, H4)
R._approver_carried = lambda *a, **k: "e" * 40
assert R._approver_ask(70, H4, [71], D) is False and starts == []
R._approver_carried = lambda *a, **k: ""
code = R._approver_code(5620, H, [5615])
R._pr_comments = lambda pr, log=None: [{"body": f"approver PR #5620 head {H} APPROVE {code}"}]
assert R._approver_ask(5620, H, [5615], D) is False and starts == []
print("ok #5937 owner-merge with an Opus PASS gets the approver")
