"""#2837 merge gate gaps seen on PR 2819 / 2836: the no-card rule (#1910/#2018) must not merge
  (1) a PR that adds or changes an owner script or its registry (owner_areas: area 10),
  (2) a PR whose issue carries the label keep-owner (it is carried to the PR; #5299: the Opus approver decides it, never the review alone),
  (3) a Tier R PR whose issue has an owner question that was answered, while this head's merge-OK card was not (an answer to a different question).
Run: python3 tools/runner/test_owner_gap.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import json, sys
sys.argv.append("--dry-run")
import runner as R, owner_areas as A, approver, merge_rules, merge_ok as M, owner_q as OQ
R.HIS_REASON = lambda pr, log=None: ""      # #6493: tested in test_6493_owner_gate.py
R.APPROVER_OK = lambda *a, **k: False; R.APPROVER_ASK = lambda *a, **k: False
F = lambda *p: [{"path": x, "status": "modified"} for x in p]
H1 = "a" * 40

# --- 1. owner scripts and their registry are an owner-only area (the PR 2819 shape)
for p in ("tools/owner_scripts/2799_dot_pause.py", "tools/owner_scripts/registry/862.json", "tools/owner_scripts/TEMPLATE.py"):
    assert A.path_area(p) and A.path_area(p)[0] == "owner scripts", p
    assert merge_rules.owner_reason(F("tools/x.py", p)) == "", p                       # #3295: the approver decides, not the owner
    assert merge_rules.approver_first_refusal(F("tools/x.py", p)), p
    assert R.tier_r_path(p), p                                         # Tier R too: the old owner-merge path, not the no-card rule
assert A.path_area("tools/owner_run.py")[0] == "owner scripts" and "approval rules" in merge_rules.owner_reason(F("tools/x.py", "tools/owner_run.py"))   # #4130: its change is the owner's
assert A.path_area("tools/runner/script_gate.py") is None              # the gate's own code is not an owner script
assert A.path_area("tools/owner_runner_notes.md") is None              # a look-alike prefix is not the folder
assert merge_rules.owner_reason(F("tools/runner/watchdog.py")) == ""    # control: an ordinary tools PR still has no owner reason
assert merge_rules.approver_first_refusal([{"path": "tools/x.py", "previous": "tools/owner_scripts/a.py", "status": "renamed"}]), "a rename counts by its old path"

# --- 2. the issue's own words: its label keep-owner is carried to the PR and the no-card rule obeys it
d = {"body": "Fixes #5", "labels": [], "files": F("tools/runner/watchdog.py")}
eff, bad = R.effective_labels(dict(d), lambda n: ["ready-for-agent", "keep-owner"], None)
assert not bad and "keep-owner" in {l["name"] for l in eff}, eff
assert merge_rules.owner_reason(d["files"], eff) == "" and merge_rules.approver_first_refusal(d["files"], eff), "#5299: no owner card, the approver must approve the head"
assert "owner-merge" in {l["name"] for l in eff}, "keep-owner is held by the Tier R branch (the approver for the head), never merged plain"
assert "owner-merge" in {l["name"] for l in R.effective_labels({**d, "labels": [{"name": "keep-owner"}]}, lambda n: [], None)[0]}, "a keep-owner label on the PR itself too"
eff2, _ = R.effective_labels(dict(d), lambda n: ["ready-for-agent", "owner-merge"], None)
assert "keep-owner" not in {l["name"] for l in eff2} and "owner-merge" in {l["name"] for l in eff2}, eff2   # owner-merge alone still means the standing rule applies
assert merge_rules.owner_reason(d["files"], eff2) == ""
assert R.effective_labels(dict(d), lambda n: None, None)[1].startswith("cannot read"), "unreadable issue labels still refuse"
# the whole guard: the no-card route is closed for such a PR, only the approver's APPROVE (or his merge-OK) of this head opens it
PR = {"labels": [], "body": "Fixes #5", "title": "t", "headRefOid": H1, "isDraft": False, "files": F("tools/runner/watchdog.py"), "headRefName": "lane/5"}
def fake_gh(*a, **k):
    if a[:2] == ("pr", "view"):
        want = a[a.index("--json") + 1].split(","); return 0, json.dumps({k_: PR[k_] for k_ in want if k_ in PR})
    return 0, ""
R.gh = fake_gh
ISSUE = {5: ["owner-merge"]}   # (3 below: keep-owner alone, no owner-merge label, is held too)
R.ISSUE_LABELS = lambda n, log=None: ISSUE[n]
state = {"merge_ok": "closed", "gate": "none"}
R.MERGE_OK = lambda pr, head, issues: state["merge_ok"]
R.GATE = lambda n: state["gate"]
R.REVIEW_OK = lambda *a, **k: True
R._approved_for = lambda *a, **k: False
R.AUTO_OK = lambda pr, head, d: not (merge_rules.owner_reason(F("tools/runner/watchdog.py"), d.get("labels")) or merge_rules.approver_first_refusal(F("tools/runner/watchdog.py"), d.get("labels")))    # the pure part of the no-card rule
assert R.merge_block(7, sha=H1) == "", "control: owner-merge issue, no owner reason, no gate question: the standing rule merges"
ISSUE[5] = ["owner-merge", "keep-owner"]
why = R.merge_block(7, sha=H1); assert why, "keep-owner issue must not merge on a review alone"
ISSUE[5] = ["keep-owner"]; assert R.merge_block(7, sha=H1), "keep-owner alone (no owner-merge label) is held"
ISSUE[5] = ["owner-merge", "keep-owner"]
state["merge_ok"] = "open"; assert R.merge_block(7, sha=H1) == "", "the merge-OK card of this head opens it"
state["merge_ok"] = "closed"
_no, _ga = R.APPROVER_OK, R.GATE_APPROVED; R.APPROVER_OK = lambda *a, **k: True; R.GATE_APPROVED = lambda n, pr=None, head=None: "none"
assert R.merge_block(7, sha=H1) == "", "#5299: the Opus approver's APPROVE of this head opens it too, with no owner card"
R.APPROVER_OK, R.GATE_APPROVED = _no, _ga

# --- 3. an answer to a different question is no merge approval
ISSUE[5] = ["owner-merge"]
for g in ("open", "closed", "error"):
    state["gate"] = g
    assert R.merge_block(7, sha=H1), f"Tier R PR whose issue has an owner question (gate {g}): the no-card rule must not merge it"
state["gate"] = "none"; assert R.merge_block(7, sha=H1) == ""
state["gate"] = "open"; state["merge_ok"] = "open"; assert R.merge_block(7, sha=H1) == "", "the owner's merge-OK for this head still merges"
# the merge-OK gate itself reads only the merge-ok question of the head (pure)
def rec(key, text): return {"body": OQ.answer_body(key, text), "author": {"login": "oren-study-bot"}, "createdAt": "2030-01-01T00:00:00Z"}
import trust
_login = trust.login
trust.login = lambda c: _login(c) or (("oren-study-bot" if "owner-answer:" in (c.get("body") or "") else "igalgerman") if isinstance(c, dict) else "")
mq = M.question(7, H1, "t", "PASS", "o/r"); mk = OQ.key_of("#5", mq)
other = "QUESTION: blue or green?"; ok_ = OQ.key_of("review-5", other)
mqc = {"body": OQ.body(mk, "#5", mq, gates=(5,)), "author": {"login": "igalgerman"}}
oqc = {"body": OQ.body(ok_, "review-5", other, gates=(5,)), "author": {"login": "igalgerman"}}
assert not M.gate_open(7, H1, [5], {5: [rec(ok_, "כן")]}, [mqc, oqc], OQ.gate), "an answer to the reviewer's other question is no merge-OK"
assert M.gate_open(7, H1, [5], {5: [rec(ok_, "כן"), rec(mk, M.OK)]}, [mqc, oqc], OQ.gate)
print("ok #2837 owner scripts, keep-owner carried, other answer never approves")
