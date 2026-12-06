"""#2644 auto-merge by review model: the review log (model + effort per head), the Opus-approver path for a non-Opus review, the owner-only areas with plain
words on the card, the daily count, the script card reason. Run: python3 tools/runner/test_automerge_gate.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import json, sys
sys.argv.append("--dry-run")
import review_log as L, owner_areas as A, approver, merge_ok as M, automerge_dry as D, runner as R, script_gate as G
from pathlib import Path
H1, H2 = "a" * 40, "b" * 40
F = lambda *p: [{"path": x, "status": "modified"} for x in p]

# --- the review log: Opus medium+ PASS on EXACTLY this head counts; nothing else does
for m, e, ok in (("opus", "medium", 1), ("claude-opus-5-5", "high", 1), ("opus", "xhigh", 1), ("opus", "low", 0), ("opus", None, 0), ("sonnet", "high", 0), ("haiku", "medium", 0), ("fable", "max", 0), (None, None, 0)):
    assert L.qualifies(m, e) == bool(ok), (m, e)
assert not L.opus_pass(1, H1)                                       # unlogged: no
L.record(1, H1, "sonnet", "medium", "review", "pass");              assert not L.opus_pass(1, H1)           # docs-only Sonnet review: no
L.record(2, H1, "opus", "medium", "review", "fix");                 assert not L.opus_pass(2, H1)           # a FIX is not a pass
L.record(3, H1, "opus", "medium", "review", "pass");                assert L.opus_pass(3, H1) and not L.opus_pass(3, H2) and not L.opus_pass(4, H1)   # head-bound, PR-bound
L.record(5, H2, "opus", "high", "rereview", "notes");               assert L.opus_pass(5, H2)               # a re-review logs too; PASS-NOTES counts
L.record(6, H1, "opus", "medium", "approver", "");                  assert not L.opus_pass(6, H1)           # an approver line is not a review
assert L.opus_pass_share([(3, H1), (5, H2), (1, H1)]) == (2, 3)
assert all("model" in r and "effort" in r and r["head"] for r in L.rows())
open(Path(os.environ["RUNNER_RUNS"]) / "review_log.jsonl", "a").write("not json\n"); assert L.opus_pass(3, H1)     # a torn line never breaks the read

# --- both merge paths: review ok -> through; non-Opus / unlogged -> the Opus approver first (logged), merges only after it approves
asked, posts, approved = [], [], [False]
R.APPROVER_ASK = lambda pr, sha, issues, d, log=None: asked.append((pr, sha)) or True
R._approver_code = lambda pr, head, issues: "0123456789abcdef"
R._approved_for = lambda pr, sha, issues: approved[0]
R.MERGE_OK_POST = lambda *a, **k: posts.append(a)
R.REVIEW_OK = lambda pr, sha: R._review_ok(pr, sha)
d = {"title": "t", "labels": []}
R.model_gate_wait(3, H1, d, [9])                                    # Opus medium+ PASS on the head: nothing asked
assert asked == [] and posts == []
try: R.model_gate_wait(1, H1, d, [9]); raise SystemExit("sonnet review must wait for the approver")
except R.MergeOkWaiting as e: assert e.model and asked == [(1, H1)] and posts == [], (asked, posts)    # approver started, NO owner card
approved[0] = True; R.model_gate_wait(1, H1, d, [9])                # the approver approved this head: through
assert R.model_gate_cleared(1, H1, [9]) and R.merged_by_kind(1, H1, [9]) in ("approver", "owner", "auto")
approved[0] = False
R._approver_code = lambda pr, head, issues: ""                      # an owner-only reason: the approver may not decide -> the owner card, held as an owner wait
try: R.model_gate_wait(1, H2, d, [9]); raise SystemExit("owner-only must wait")
except R.MergeOkWaiting as e: assert not e.model and len(posts) == 1
# the held wait is released by the review log or the approval, never posts a card for the approver wait
R.MERGE_OK = lambda *a: "closed"
n = 77; R.merge_ok_hold(n, R.MergeOkWaiting("x", pr=1, sha=H1, issues=[n], model=True))
info = {"sha": H1}; posts.clear()
assert R.held_merge_ok(n, info) is True and posts == []             # still waiting for the approver: held, no card
approved[0] = True; assert R.held_merge_ok(n, info) is False       # approved: released
# the merge guard has the same rule: tested in test_merge_ok.py (#2644)

# --- the owner-only areas: the list is code AND a doc; every area names itself in plain words
for p, en in (("tools/release_stable.py", "stable release"), ("tools/hardware/led.py", "hardware"), ("tools/runner/slack_io.py", "outward sends"), ("tools/runner/three_repos.py", "the three-repos cutover")):
    assert A.path_area(p)[0] == en and en in approver.needs_owner(F("tools/x.py", p)), p
assert A.path_area("tools/runner/watchdog.py") is None and approver.needs_owner(F("oren2/talents.js")) == ""
assert R.tier_r_path("tools/runner/slack_bridge.py") and not R.tier_r_path("oren2/talents.js")
doc = (Path(__file__).resolve().parents[2] / "docs/agents/owner-only-areas.md").read_text(encoding="utf-8")
for w in ("CLAUDE.md", "secrets", "money", "privacy", "force push", "stable release", "hardware", "outward sends", "three-repos"): assert w in doc, w
import merge_rules
for files, he in ((F("CLAUDE.md"), "חוקי"), (F("tools/kid_name_x.py"), "פרטיות"), (F("tools/release_stable.py"), "גרסה יציבה"), (F("tools/hardware/a.py"), "חומרה"),
                  (F("tools/runner/owner_push.py"), "שליחה"), (F("tools/runner/three_repos.py"), "מעבר")):
    got = A.plain_he(merge_rules.owner_reason(files)); assert he in got, (files, got)
assert "תווית" in A.plain_he("", [{"name": "owner-merge"}])
# the owner card carries the area
q = M.question(7, H1, "t", "VERDICT: PASS", "r/x", "סודות, כסף או הפרטיות של הילד")
assert "אצלך כי: סודות" in q and "merge-ok PR #7 head " + H1 in q and M.is_merge_ok(q) and "אצלך כי" not in M.question(7, H1, "t", "PASS", "r/x")

# --- dry run: three PR shapes (docs-only with Opus ok, tooling with Sonnet review, a settings change)
assert D.decide(F("docs/a.md"), [], {}, True) == ("auto", "")
assert D.decide(F("tools/runner/watchdog.py"), [], {}, False) == ("approver-first", "")
k, area = D.decide(F("tools/runner/watchdog.py", "CLAUDE.md"), [], {}, True); assert k == "owner" and "חוקי" in area, (k, area)
assert D.decide(F("oren2/talents.js"), [{"name": "owner-merge"}], {}, True)[0] == "owner"

# --- daily count
ev = [{"event": "merged", "ts": 100}, {"event": "merged", "ts": 100, "by": "owner"}, {"event": "merged", "ts": 100, "by": "approver"}, {"event": "merged", "ts": 1}, {"event": "deployed", "ts": 100}]
assert L.daily_line(ev, 50) == "AUTO-MERGE: auto-merged 1, approver-first 1, owner cards 1 (24 h)", L.daily_line(ev, 50)
import health_score as HS
assert HS.merged_by(ev, 50, 200, True) == 1.0 and HS.merged_by(ev, 50, 200, False) == 2.0 and HS.merged_by(None, 0, 1, True) is None

# --- every owner script card says why the gate could not run it
p = Path(tempfile.mkdtemp()) / "s.py"; p.write_text("print('hi')\n", encoding="utf-8")
t = G.todo_title(p, "T"); assert "needs you: gate cannot run it:" in t and "--check" in t, t
p.write_text("print(token)\n", encoding="utf-8"); assert "needs you: gate cannot run it: a secret shown or sent" in G.todo_title(p, "T")
# --- a main-only merge keeps the Opus review (carry); a head with other commits does not
L.record(20, H1, "opus", "medium", "review", "pass"); assert not L.opus_pass(20, H2)
assert L.carry(20, H1, H2) and L.opus_pass(20, H2) and not L.carry(20, H1, H2)          # copied once, idempotent
H3 = "c" * 40; assert not L.carry(20, "d" * 40, H3) and not L.opus_pass(20, H3)          # old head not reviewed: nothing carried
L.record(21, H1, "sonnet", "medium", "review", "pass"); assert not L.carry(21, H1, H2) and not L.opus_pass(21, H2)   # a Sonnet review is never carried into an Opus pass
assert L.opus_pass(20, H2) and not L.opus_pass(20, H3)                                   # a non-main commit (never carried) is still refused -> approver
assert [r for r in L.rows() if r.get("kind") == "carry"][0]["carried_from"] == H1
# --- the runner's own main-sync (mech_update, real function, REVIEW_OK NOT stubbed): Opus PASS on H1, the sync gives H2 -> the gate is open on H2, no approver runs
import tempfile as _tf
R.REVIEW_OK = R._review_ok; asked.clear(); approved[0] = False
R.mech_root = lambda: (_tf.mkdtemp(), "")
R.run = lambda cmd, cwd=None, log=None, **k: (0, H1 + "\n", "") if cmd[:2] == ["git", "rev-parse"] else (0, "", "")
R.gh = lambda *a, **k: (0, "", "")
R.mechsync.pr_files_unchanged = lambda *a, **k: False
L.record(30, H1, "opus", "medium", "review", "pass"); assert not L.opus_pass(30, H2)
R.update_lane = lambda wt, br, log: (0, "", H2)                                           # main merged in, pushed as H2
assert R.mech_update(30, "lane/30")[2] == H2
assert L.opus_pass(30, H2) and R.model_gate_cleared(30, H2, [9]) and asked == [], "main-only sync keeps the Opus review, no approver"
L.record(31, H1, "opus", "medium", "review", "pass")
# a non-main commit on top is never carried (no mech_update ran for it)
assert not L.opus_pass(31, "c" * 40) and not R.REVIEW_OK(31, "c" * 40) and not R.model_gate_cleared(31, "c" * 40, [9])
L.record(32, H1, "sonnet", "medium", "review", "pass"); R.mech_update(32, "lane/32"); assert not L.opus_pass(32, H2), "a Sonnet review is never carried into an Opus pass"
print("ok #2644 auto-merge by review model")
