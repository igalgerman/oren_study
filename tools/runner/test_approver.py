"""#1607 agent merge approval: the owner-or-agent rule, the head-bound approval, no agent approval of the approval rules. Run: python3 tools/runner/test_approver.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import json, sys
sys.argv.append("--dry-run")
import approver as A, runner as R
H1, H2 = "a" * 40, "b" * 40
F = lambda *p: [{"path": x, "status": "modified"} for x in p]
# the rule: an ordinary tooling PR may be approved by an agent
assert A.needs_owner(F("tools/runner/watchdog.py", "tools/runner/test_watchdog.py")) == ""
# the approval rules themselves: always the owner (merge guard, approver, merge-OK, owner questions, Tier R list in runner.py, the rule files)
for p in ("tools/runner/merge.py", "tools/runner/merge_ok.py", "tools/runner/approver.py", "tools/runner/owner_q.py", "tools/runner/qwin.py",
          "tools/runner/runner.py", "tools/runner/trust.py", "CLAUDE.md", "FLOW.md", "tools/runner/test_approver.py"):
    assert "approval rules" in A.needs_owner(F("tools/runner/watchdog.py", p)), p
# secrets / money / privacy / deletes / unknown -> owner
assert A.needs_owner(F("tools/kid_name_secret.py")) and A.needs_owner(F("tools/runner/api_credit.py")) and A.needs_owner(F("tools/playlog.py"))
assert A.needs_owner([{"path": "tools/x.py", "status": "removed"}]) and A.needs_owner([]) and A.needs_owner([{"path": ""}])
assert A.needs_owner(F("tools/x.py"), [{"name": "keep-owner"}]) == "labelled keep-owner"
# workflows: harmless change ok, secrets / permissions / merge gate / unreadable -> owner
wf = ".github/workflows/ci.yml"
assert A.needs_owner(F(wf), patches={wf: "+      - run: echo hi"}) == ""
for bad in ("+        env: ${{ secrets.X }}", "+permissions: write-all", "+      - run: gh pr merge 1", "-  pull_request_target:"):
    assert "workflow" in A.needs_owner(F(wf), patches={wf: bad}), bad
assert "workflow" in A.needs_owner(F(wf)) and "workflow" in A.needs_owner(F(wf), patches={wf: ""})
# the approval is bound to the exact head; any new commit voids it; the last word wins
ap = lambda pr, h, v="APPROVE": {"body": f"ok\napprover PR #{pr} head {h} {v}", "author": {"login": "x"}}
assert A.approval_state(7, H1, [ap(7, H1)]) == "approved"
assert A.approval_state(7, H2, [ap(7, H1)]) == "none"                      # new head
assert A.approval_state(8, H1, [ap(7, H1)]) == "none"                      # other PR
assert A.approval_state(7, H1, [ap(7, H1), ap(7, H1, "REJECT")]) == "rejected"
assert A.approval_state(7, "abc", [ap(7, "abc")]) == "none"
assert A.approval_state(7, H1, [ap(7, H1)], trusted=lambda c: False) == "none"
assert A.approval_state(7, H1, [{"body": "approved, merge OK"}]) == "none"  # free text never counts
# an agent can NOT approve a change to the approval rules, whatever the comment says
assert not A.allowed(7, H1, F("tools/runner/merge.py"), [], {}, [ap(7, H1)])
assert A.allowed(7, H1, F("tools/runner/watchdog.py"), [], {}, [ap(7, H1)])
assert not A.allowed(7, H2, F("tools/runner/watchdog.py"), [], {}, [ap(7, H1)])
# the owner's list
assert A.digest([{"number": 7, "title": "Fix x", "headRefOid": H1}, {"number": 8, "title": "y", "headRefOid": H2}], lambda n: [ap(7, H1)]) == [A.digest_line(7, "Fix x", H1)]
assert "approver PR #7 head " + H1 in A.prompt(5, 7, H1, "o/r") and "NOT the reviewer" in A.prompt(5, 7, H1, "o/r")
# wiring: merge_block lets a Tier R PR through ONLY when the approver is OK (fake); files of the rules never
PR = {"labels": [{"name": "no-automerge"}], "body": "Fixes #5", "isDraft": False, "files": [], "headRefName": "lane/5", "headRefOid": H1}
R.gh = lambda *a, **k: (0, json.dumps(PR)) if a[:2] == ("pr", "view") else (0, "")
R.ISSUE_LABELS = lambda n, log=None: []
R.MERGE_OK = lambda pr, head, issues: "closed"
R.GATE = lambda n: "none"
R.APPROVER_OK = lambda pr, head, d: False
assert "no-automerge" in R.merge_block(7)
R.APPROVER_OK = lambda pr, head, d: True
assert R.merge_block(7) == "", R.merge_block(7)
# the real reader: refuses what it cannot read
R.run = lambda *a, **k: (1, "")
assert R._approver_ok(7, H1, {"labels": []}) is False
print("ok #1607 agent merge approval")
