"""#1607 agent merge approval: the owner-or-agent rule, the head-bound approval from the runner's own approver run, no agent approval of the
approval rules, the owner notice. Run: python3 tools/runner/test_approver.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import json, re, sys
sys.argv.append("--dry-run")
import approver as A, runner as R
import time; time.sleep = lambda s: None   # #5547: no real retry waits (owner_q.gate_read waited 5 + 15 s per unreadable card; importing owner_q here changes what it binds)
H1, H2 = "a" * 40, "b" * 40
K, K2 = "0123456789abcdef", "fedcba9876543210"           # one-time codes of two approver runs
F = lambda *p: [{"path": x, "status": "modified"} for x in p]
# the rule: an ordinary tooling PR may be approved by an agent
assert A.needs_owner(F("tools/runner/watchdog.py", "tools/runner/test_watchdog.py")) == ""
# #4806 (owner, 19 Dec 2026): the merge system (merge guard, approver, merge-OK, owner questions, runner, config, the console answer part) goes to the Opus approver,
# kind merge-system: no owner reason, and the approver's APPROVE of the exact head is a must (approver_first)
for p in ("tools/runner/merge.py", "tools/runner/merge_ok.py", "tools/runner/approver.py", "tools/runner/owner_q.py", "tools/runner/qwin.py", "tools/runner/console_mirror.py",
          "tools/console/console_part.js", "tools/runner/runner_ownerok.py", "tools/runner/test_approver.py", "tools/runner/test_merge_ok.py",
          "tools/split/game_runner_config.toml", "tools/test_no_gh_bypass.py", "tools/split/guards.py"):
    cfg_ = {p: "@@ -1 +1 @@\n-tries = 1\n+tries = 2\n"} if p.endswith(".toml") else {}      # a config holds owner_login: with no patch it cannot be ruled out (#5299)
    assert A.needs_owner(F("tools/runner/watchdog.py", p), (), cfg_) == "" and bool(A.needs_owner(F(p))) == bool(cfg_), p
    assert A.approver_first(F("tools/runner/watchdog.py", p), (), cfg_) == "merge-system" and A.moved_path(p) and R.tier_r_path(p), p
    gone_ = [{"path": p, "status": "removed"}]
    assert bool(A.needs_owner(gone_)) == bool(cfg_) and (cfg_ or A.approver_first(gone_) == "merge-system"), p        # #5299: a delete git restores: the approver
assert "merge-system" in A.KIND_RULES and "OWNER-ONLY: yes" in A.KIND_RULES["merge-system"] and A.KIND_HE["merge-system"]
assert "KIND merge-system" in A.prompt(5, 7, H1, "o/r", K, "", A.approver_kinds(F("tools/runner/merge.py")))
assert "Never approve a change to the owner's fixed list: Claude settings, permissions, hooks" in A.prompt(5, 7, H1, "o/r", K) and "approval rules" not in A.prompt(5, 7, H1, "o/r", K)
# still the owner's (#5299, his fixed list): hooks, who counts as the owner (trust.py), the GitHub sign-in (ghauth.py), the script gates; settings / permissions (RULE_PATHS)
for p in ("tools/runner/trust.py", "tools/runner/ghauth.py", ".claude/hooks/x.py"):
    assert "approval rules" in A.needs_owner(F("tools/runner/watchdog.py", p)), p
    assert "approval rules" in A.needs_owner(F("tools/runner/merge.py", p)), p        # a merge-system PR that also touches one of them stays the owner's
for p in (".claude/settings.json", ".claude/permissions.json"):
    assert "rules, permissions or settings" in A.needs_owner(F("tools/runner/merge.py", p)), p
for p in ("tools/runner/merge_rules.py", "tools/runner/tester.py"):      # #5299: the approver's
    assert A.needs_owner(F(p)) == "" and A.approver_first(F(p)) == "merge-system", p
for p in ("tools/runner/api_credit.py", "tools/runner/login_secret.py"):      # #5299: a word in the name is the approver's; a real key in the change is the owner's
    assert A.needs_owner(F("tools/runner/merge.py", p)) == "" and "secrets-or-money" in A.approver_kinds(F("tools/runner/merge.py", p)), p
    assert "secrets, keys, logins or money" in A.needs_owner(F("tools/runner/merge.py", p), (), {p: "@@ -1 +1 @@\n+KEY = 'sk-" + "a1" * 12 + "'\n"}), p
# #5187: a registry diff stacked on an unmerged owner-gated PR needs no hand-set label: the merge guard itself adds owner-merge for the path
eff, why = R.effective_labels({"labels": [], "files": [{"path": "tools/owner_scripts/registry/862.json"}]}, lambda n: [])
assert why == "" and [l["name"] for l in eff] == ["owner-merge"], (eff, why)
print("ok #5187 registry PR is held without a PR label")
assert A.needs_owner(F("tools/runner/merge.py"), [{"name": "keep-owner"}]) == "" and "owner-label" in A.approver_kinds(F("tools/runner/merge.py"), [{"name": "keep-owner"}])      # #5299
# #4130, #5299: the gates that let agents run scripts or edit for him are the owner's by the path rule; any other (or new) *_gate.py in tools/runner is the approver's
assert A.needs_owner(F("tools/runner/brand_new_gate.py")) == "" and A.approver_first(F("tools/runner/brand_new_gate.py")) == "merge-system"
for p in ("tools/runner/script_gate.py", "tools/runner/wording_gate.py", "tools/runner/pc_setting.py", "tools/runner/owner_apply.py", "tools/owner_run.py"):
    assert "approval rules" in A.needs_owner(F("tools/runner/watchdog.py", p)), p
    assert "approval rules" in A.needs_owner([{"path": p, "status": "added"}]), p
assert A.needs_owner(F("tools/runner/test_wording_gate.py", "tools/runner/test_script_gate.py")) == ""
assert A.needs_owner(F("tools/runner/dot_gate_notes.txt")) == ""
# #1753, #3295, #5299: FLOW.md and CLAUDE.md go to the approver (kind working-rules); .claude/hooks/ stays the owner's
for md in ("FLOW.md", "CLAUDE.md"): assert A.needs_owner(F(md)) == "" and A.approver_first(F(md)) == "working-rules" and A.needs_owner(F(md, "tools/runner/watchdog.py")) == "", md
assert A.needs_owner(F("FLOW.md", "CLAUDE.md")) == "" and "approval rules" in A.needs_owner(F("FLOW.md", ".claude/hooks/x.py"))
# #5299: a secret / money name and a delete: the approver; an unknown file list: the owner
for p in ("tools/kid_name_secret.py", "tools/runner/api_credit.py"):
    assert A.needs_owner(F(p)) == "" and "secrets-or-money" in A.approver_kinds(F(p)), p
for p in ("tools/playlog.py", "tools/runner/scrub.py", "tools/runner/test_scrub.py", "tools/test_no_playdata_to_github.py"):      # #3295: the kid's privacy files go to the approver
    assert A.needs_owner(F(p)) == "" and A.approver_first(F(p)) == "privacy", p
gone_ = [{"path": "tools/x.py", "status": "removed"}]
assert A.needs_owner(gone_) == "" and A.approver_first(gone_) == "reversible-delete" and A.needs_owner([]) and A.needs_owner(None) and A.needs_owner([{"path": ""}])
assert A.needs_owner(F("tools/x.py"), [{"name": "keep-owner"}]) == "" and A.approver_first(F("tools/x.py"), [{"name": "keep-owner"}]) == "owner-label"
# #6000 (and #6193): a money word in the NAME of a test file is no money change (PR 5620: one line of test_credit_review.py); #5299: the real credit / billing code: the approver judges the change
TC = "tools/runner/test_credit_review.py"
ONE = "@@ -259,1 +259,1 @@\n-assert src.index('api_review(n') < src.index('elif where == \"remote\":')\n+assert src.index('api_review(n') < src.index('elif where == \"remote\" or held:')\n"
for p in (TC, "tools/herdr/factory-board/test_credit_figures.py", "oren2/tests/billing.test.js"):
    assert A.needs_owner(F(p), (), {p: ONE}) == "", (p, A.needs_owner(F(p), (), {p: ONE}))
assert A.needs_owner([{"path": TC, "status": "added"}], (), {TC: ONE}) == ""
for p in ("tools/runner/credit_review.py", "tools/billing.py", "tools/runner/api_credit.py", "tools/runner/testdata/state/credit_cap.json", "tools/runner/credit_jobs/test_gap.md",
          "tools/runner/login_watch.py"):      # real code, state, a job text in a keyword directory
    assert A.needs_owner(F(p), (), {p: ONE}) == "" and "secrets-or-money" in A.approver_kinds(F(p), (), {p: ONE}), p
    assert A.needs_owner(F(TC, p), (), {TC: ONE, p: ONE}) == "" and "secrets-or-money" in A.approver_kinds(F(TC, p), (), {TC: ONE, p: ONE}), p      # next to the test change
KEYISH = ONE + "+KEY = 'sk-" + "a1" * 12 + "'\n"
assert A.needs_owner(F(TC), (), {TC: KEYISH}) and A.needs_owner(F(TC), (), {TC: ONE}, narrow=False), "a key-looking string, the audit rule: as before"
assert A.needs_owner(F(TC)) == "" and A.approver_kinds(F(TC)) == ["secrets-or-money"], "#5299: no patch: the approver reads the change"
for st, old in (("removed", ""), ("renamed", "tools/runner/credit_review.py")):
    row_ = [{"path": TC, "previous": old, "status": st}]
    assert A.needs_owner(row_, (), {TC: ONE}) == "" and A.approver_kinds(row_, (), {TC: ONE}), (st, old)
# a rename counts by its OLD path too: moving a rule file away is still the owner's
mv = lambda old, new: [{"path": new, "previous": old, "status": "renamed"}]
assert A.needs_owner(mv("tools/runner/merge_ok.py", "tools/runner/old/m.py")) == "" and A.approver_first(mv("tools/runner/merge_ok.py", "tools/runner/old/m.py")) == "merge-system"   # #4806
assert "approval rules" in A.needs_owner(mv("tools/runner/trust.py", "tools/x.py"))
assert A.needs_owner(mv("tools/runner/scrub.py", "tools/runner/s.py")) == "" and A.approver_first(mv("tools/runner/scrub.py", "tools/runner/s.py")) == "privacy"
assert "approval rules" in A.needs_owner(mv(".claude/hooks/guard.py", "tools/g.py"))
assert A.needs_owner(mv("tools/runner/a.py", "tools/runner/b.py")) == ""
# the full file list: GitHub rows -> list only when the count matches the PR's changed_files (>100 files, a missing page -> owner)
row = lambda name, prev=None, st="modified": {"filename": name, "status": st, **({"previous_filename": prev} if prev else {})}
rows = [row(f"tools/f{i}.py") for i in range(100)]
assert A.file_list(rows, 100) is not None and len(A.file_list(rows, 100)) == 100
assert A.file_list(rows, 101) is None                                       # a cut list (first page only of a 101-file PR)
assert A.file_list(rows + [row("tools/runner/merge_ok.py")], 100) is None
assert A.file_list(rows, None) is None and A.file_list(None, 3) is None and A.file_list(rows, True) is None
assert A.file_list([row("tools/b.py", "tools/runner/trust.py", "renamed")], 1) == [{"path": "tools/b.py", "previous": "tools/runner/trust.py", "status": "renamed"}]
assert "approval rules" in A.needs_owner(A.file_list([row("tools/b.py", "tools/runner/trust.py", "renamed")], 1))
assert "approval rules" in A.needs_owner(A.file_list(rows + [row("tools/runner/trust.py")], 101))   # the rule file after the first 100
# workflows: harmless change ok, secrets / permissions / merge gate / unreadable -> the approver (#5299)
wf = ".github/workflows/ci.yml"
assert A.needs_owner(F(wf), patches={wf: "+      - run: echo hi"}) == ""
for bad in ("+        env: ${{ secrets.X }}", "+permissions: write-all", "+      - run: gh pr merge 1", "-  pull_request_target:"):
    assert A.needs_owner(F(wf), patches={wf: bad}) == "" and A.approver_first(F(wf), (), {wf: bad}) == "workflow", bad      # #5299: the approver
assert A.approver_first(F(wf)) == "workflow" and A.approver_first(F(wf), (), {wf: ""}) == "workflow"
# #1722: read-only permissions, bare "merge", a known or removed secret do not need the approver; write permissions, a NEW secret, gh pr merge, pull_request_target, GITHUB_TOKEN do
for ok in ("+permissions:\n+  contents: read", "+permissions: {}", "+permissions:\n+  actions: read", "+      - run: echo merge the results",
           "+  merge_group:", "-        env: ${{ secrets.X }}", " e: ${{ secrets.X }}\n+        env: ${{ secrets.X }}"):
    assert A.needs_owner(F(wf), patches={wf: ok}) == "" and A.approver_first(F(wf), (), {wf: ok}) == "", ok
for bad in ("+permissions:\n+  contents: write", "+permissions:\n+  pull-requests: write", "+permissions: write-all", "+permissions: contents: write",
            " e: ${{ secrets.X }}\n+        env: ${{ secrets.Y }}", "+  run: gh pr merge 2", "+  pull_request_target:", "+  t: ${{ github.token }} GITHUB_TOKEN",
            "+permissions:\n+  contents: read\n+  id-token: write", "+  automerge: 1",
            "+  run: gh api -X PUT repos/$R/pulls/$N/merge", " e: ${{ secrets.X }}\n+  run: gh api -X PUT repos/$R/pulls/$N/merge -H ${{ secrets.X }}",
            "+  run: git merge lane/x && git push origin main", "-permissions:\n-  contents: read", "-  contents: read", "+  t: ${{ github.token }}",
            "+  run: gh api -X PUT repos/${{ github.repository }}/pulls/${{ github.event.pull_request.number }}/merge"):
    assert A.needs_owner(F(wf), patches={wf: bad}) == "" and A.approver_first(F(wf), (), {wf: bad}) == "workflow", bad      # #5299
# the approval: from the runner's own approver run (its one-time code), bound to the exact head; any new commit voids it
ap = lambda pr, h, v="APPROVE", k=K, **kw: {"body": f"זה מתקן משהו קטן.\nאין שינוי במשחק.\napprover PR #{pr} head {h} {v} {k}", "author": {"login": "x"}, **kw}
assert A.approval_state(7, H1, [ap(7, H1)], K) == "approved"
assert A.approval_state(7, H2, [ap(7, H1)], K) == "none"                    # new head
assert A.approval_state(8, H1, [ap(7, H1)], K) == "none"                    # other PR
assert A.approval_state(7, H1, [ap(7, H1, "REJECT")], K) == "rejected"
assert A.approval_state(7, "abc", [ap(7, "abc")], K) == "none"
assert A.approval_state(7, H1, [ap(7, H1)], K, trusted=lambda c: False) == "none"
assert A.approval_state(7, H1, [{"body": "approved, merge OK"}], K) == "none"   # free text never counts
# a SEPARATE run is enforced: a trusted comment without the runner's approver start (no code / another code / an old line) is refused
assert A.approval_state(7, H1, [ap(7, H1)], "") == "none"                   # the runner started no approver for this head
assert A.approval_state(7, H1, [ap(7, H1, k=K2)], K) == "none"              # a worker or reviewer guessing a code
assert A.approval_state(7, H1, [{"body": f"approver PR #7 head {H1} APPROVE"}], K) == "none"   # the old line without a code
# only the FIRST comment that shows the code counts: a copy after a REJECT, or an edited approver comment, never opens the gate
assert A.approval_state(7, H1, [ap(7, H1, "REJECT"), ap(7, H1)], K) == "rejected"
assert A.approval_state(7, H1, [ap(7, H1, includesCreatedEdit=True)], K) == "none"
assert A.approval_state(7, H1, [ap(7, H1, created_at="2026-12-01T10:00:00Z", updated_at="2026-12-01T10:05:00Z")], K) == "none"
assert A.approval_state(7, H1, [{"body": "x " + K, "author": {"login": "x"}}, ap(7, H1)], K) == "none"
assert A.approval_state(7, H1, [ap(7, H1)], "nothex") == "none"
# an agent can NOT approve a change to what stays the owner's, whatever the comment says; #4806: the merge system it may
assert not A.allowed(7, H1, F("tools/runner/trust.py"), [], {}, [ap(7, H1)], K) and not A.allowed(7, H1, F(".claude/settings.json"), [], {}, [ap(7, H1)], K)
assert A.allowed(7, H1, F("tools/runner/merge.py"), [], {}, [ap(7, H1)], K) and A.allowed(7, H1, F("CLAUDE.md"), [], {}, [ap(7, H1)], K)      # #5299
assert A.allowed(7, H1, F("tools/runner/watchdog.py"), [], {}, [ap(7, H1)], K)
assert not A.allowed(7, H2, F("tools/runner/watchdog.py"), [], {}, [ap(7, H1)], K)
assert not A.allowed(7, H1, F("tools/runner/watchdog.py"), [], {}, [ap(7, H1)], "")
# the prompt: the code, the head, the no-merge / no-approval rules, plain Hebrew for the owner, deletes
pt = A.prompt(5, 7, H1, "o/r", K, "RULES-X")
assert f"approver PR #7 head {H1} APPROVE {K}" in pt and "NOT the reviewer" in pt and pt.endswith("RULES-X") and "Hebrew" in pt and "delete" in pt
assert "--repo o/r" in pt
# the owner's notice: the approver's plain sentences, without the approver line or the code
nt = A.notice_text(7, ap(7, H1))
assert "PR #7" in nt and "זה מתקן משהו קטן. אין שינוי במשחק." in nt and K not in nt and "approver PR" not in nt and "\n" not in nt
assert "PR #7" in A.notice_text(7, None)
# wiring: merge_block lets a Tier R PR through ONLY when the approver is OK (fake); files of the rules never
PR = {"labels": [{"name": "no-automerge"}], "body": "Fixes #5", "isDraft": False, "files": [], "headRefName": "lane/5", "headRefOid": H1}
R.gh = lambda *a, **k: (0, json.dumps(PR)) if a[:2] == ("pr", "view") else (0, "")
R.ISSUE_LABELS = lambda n, log=None: []
R.MERGE_OK = lambda pr, head, issues: "closed"
R.MERGE_OK_POST = R.merge_ok_post_if_green
R.GATE = lambda n: "none"; R.GATE_APPROVED = lambda n, pr=None, head=None: "none"
R.AUTO_OK = lambda pr, head, d: False          # #1910: the no-card rule is tested in test_merge_actions
R.APPROVER_OK = lambda pr, head, d: False
assert "no-automerge" in R.merge_block(7)
R.APPROVER_OK = lambda pr, head, d: None          # #4983: the approver check could not read GitHub: unreadable, retry, never the owner-merge refusal
_w = R.merge_block(7); assert R.unreadable_gate(_w) and "owner-merge" not in _w and "approver check" in _w, _w
R.APPROVER_OK = lambda pr, head, d: True
assert R.merge_block(7) == "", R.merge_block(7)
# #3520: an approver-approved head is checked with the approver gate (old unanswered merge-OK card ignored); a human-allowed one is not
_g, _ga = R.GATE, R.GATE_APPROVED
R.GATE = lambda n: "closed"; R.GATE_APPROVED = lambda n, pr=None, head=None: "none"
assert R.merge_block(7) == "", "approver approved this head: an older head's unanswered card does not refuse"
R.GATE_APPROVED = lambda n, pr=None, head=None: "closed"
assert "CLOSED" in R.merge_block(7), "a no / other open owner question (approver gate closed) still refuses"
_seen = []
R.GATE_APPROVED = lambda n, pr=None, head=None: (_seen.append((n, pr, head)), "none")[1]
assert R.merge_block(7) == "" and _seen == [(5, 7, H1)], _seen   # #3520: pr and head reach the approver gate
R.GATE, R.GATE_APPROVED = _g, _ga
R.APPROVER_OK = R._approver_ok
# the real reader: refuses what it cannot read, and refuses without the runner's own approver start (marker with the code)
R.run = lambda *a, **k: (1, "")
assert R._approver_ok(7, H1, {"labels": [], "body": "Fixes #5"}) is False
GH = {"repos/%s/pulls/7" % R.REPO: {"changed_files": 2},
      "repos/%s/pulls/7/files?per_page=100&page=1" % R.REPO: [row("tools/runner/watchdog.py"), row("tools/runner/test_watchdog.py")]}
R.run = lambda cmd, **k: (0, json.dumps(GH[cmd[2]])) if cmd[:2] == ["gh", "api"] and cmd[2] in GH else (1, "")
COMMENTS = [ap(7, H1)]
R.gh = lambda *a, **k: (0, json.dumps({"comments": COMMENTS, "body": "Fixes #5"})) if a[:2] == ("pr", "view") else (0, "")
R.trust.only = lambda cs: list(cs)
D = {"labels": [], "body": "Fixes #5"}
assert R._approver_ok(7, H1, D) is False                                   # no approver run started for this head: the owner decides
mark = R._approver_mark(7, H1, [5]); mark.parent.mkdir(parents=True, exist_ok=True); mark.write_text(K, encoding="utf-8")
assert R._approver_ok(7, H1, D) is True
assert R._approver_ok(7, H2, D) is False                                   # another head
COMMENTS[:] = [ap(7, H1, k=K2)]; assert R._approver_ok(7, H1, D) is False  # a line not from this runner's approver run
COMMENTS[:] = [ap(7, H1)]
GH["repos/%s/pulls/7" % R.REPO] = {"changed_files": 101}; assert R._approver_ok(7, H1, D) is None    # #4983: the count differs = a failed read: unreadable (retry), still no merge
GH["repos/%s/pulls/7" % R.REPO] = {"changed_files": 2}
# #4983: a failing files or comments read of a started run is 'unreadable' (None), never a 'no' (False): merge_block then says 'cannot read', the merge gap retries
_run = R.run; R.run = lambda *a, **k: (1, "gh: timeout")
assert R._approver_ok(7, H1, D) is None
R.run = _run; _gh = R.gh; R.gh = lambda *a, **k: (1, "")
assert R._approver_ok(7, H1, D) is None
R.gh = _gh; assert R._approver_ok(7, H1, D) is True
# paging: 100 files on page 1, the rule file on page 2 -> the owner
GH["repos/%s/pulls/9" % R.REPO] = {"changed_files": 101}
GH["repos/%s/pulls/9/files?per_page=100&page=1" % R.REPO] = rows
GH["repos/%s/pulls/9/files?per_page=100&page=2" % R.REPO] = [{"filename": "tools/runner/trust.py", "status": "modified"}]
fl, _ = R._approver_files(9); assert len(fl) == 101 and "approval rules" in A.needs_owner(fl)
# #5718: observe the prompt through the real approver start and cloud launch,
# replacing only the GitHub, repository and terminal calls.
from unittest.mock import patch

def test_approver_launch():
    launches = []
    patch_text = 'diff --git a/x b/x\n+' + '"quoted" line\n+  indented\n' * 1100 + "+last line"
    rejected_head = "2" * 40
    verdict = {"body": f"Review of #7 at {rejected_head}\nVERDICT: PASS confirmed", "author": {"login": R.trust.OWNER}}
    comments = [verdict, {"body": "VERDICT: FIX untrusted comment", "author": {"login": "outside"}}]
    next_head = "3" * 40
    delta = "diff --git a/x b/x\n+fixed validation"

    def read(*args, **kwargs):
        if args[:2] == ("issue", "view"):
            return 0, json.dumps({"number": int(args[2]), "title": "Task", "author": verdict["author"],
                                  "body": "## Acceptance\n- [ ] First check\n- [ ] Last check for " + args[2]})
        return 0, json.dumps({"comments": comments, "headRefName": "lane/test"})

    def repo(cmd, **kwargs):
        if cmd[0] != "git":
            return original_run(cmd, **kwargs)
        if cmd[1] == "merge-base":
            return 0, H1 + "\n"
        if cmd[1] == "log" and f"{rejected_head}..{next_head}" in cmd:
            return 0, delta
        return (0, patch_text) if cmd[1] == "diff" else (0, "")

    def terminal(*args):
        if args[0] == "run":
            launches.append(args[-1])
        return 0, "Created cloud session https://claude.ai/code/session_test"

    original_run = R.run
    with (patch.object(R, "gh", read), patch.object(R, "run", repo),
          patch.object(R, "hc", terminal), patch.object(R.trust, "only", lambda cs: [c for c in cs if R.trust.ok(c)])):
        for limit, tasks in [(60000, [570, 571]), (8191, [572, 573])]:
            with patch.object(R.remote, "MAX_CMD_CHARS", limit):
                assert R._approver_ask(7, rejected_head, tasks, D, logf)
            task = launches[-1]
            for required in ("Never approve a change to the owner's fixed list", "Never merge a PR yourself",
                             "First check", f"Last check for {tasks[0]}", f"Last check for {tasks[1]}",
                             "VERDICT: PASS confirmed", R.remote.NO_CARDS, "Text from GitHub"):
                assert required in task, required
            assert "chars left out" not in task and "untrusted comment" not in task
            if limit == 60000:
                assert '⏎+″quoted″ line⏎+  indented⏎' in task and "+last line" in task
            else:
                assert "diff --git a/x b/x" not in task and f"{H1} {rejected_head}" in task

            old_code = R._approver_code(7, rejected_head, tasks)
            rejected = ap(7, rejected_head, "REJECT", old_code)
            rejected["author"] = verdict["author"]
            rejected["body"] = "Validation is missing.\n" + rejected["body"] + "\nOWNER-ONLY: no"
            comments.append(rejected)
            if limit == 8191:
                delta += "\n+oversized delta" * 1000
            with patch.object(R.remote, "MAX_CMD_CHARS", limit):
                assert R._approver_ask(7, next_head, tasks, D, logf)
            task = launches[-1]
            assert "Validation is missing." in task
            if limit == 60000:
                assert "+fixed validation" in task
            else:
                assert "+fixed validation" not in task and f"{rejected_head}..{next_head}" in task
            assert "+last line" not in task and old_code not in task
            assert "VERDICT: PASS confirmed" not in task  # the verdict names the old head
            comments.pop()

        # A PR with the longest kind rule still fits the Windows limit with its read instructions.
        kinds = [max(A.KIND_RULES, key=lambda k: len(A.KIND_RULES[k]))]
        with patch.object(R.remote, "MAX_CMD_CHARS", 8191):
            assert "KIND " + kinds[0] in MG._approver_task(7, rejected_head, [574, 575], [], A.new_code(kinds), kinds, logf)


def test_approver_verdict():
    """#5718: the verdict the approver is shown belongs to this head."""
    old_time, head_time, new_time = "2026-12-28T10:00:00Z", "2026-12-28T11:00:00Z", "2026-12-28T12:00:00Z"
    comment = {"body": "VERDICT: PASS without a head", "createdAt": old_time, "author": {"login": R.trust.OWNER}}
    commits = [{"oid": H2, "committedDate": head_time}]

    def read(*args, **kwargs):
        return (0, json.dumps({"comments": [comment], "commits": commits, "headRefName": "lane/test"})) if args[0] == "pr" else (1, "")

    def task():
        return MG._approver_task(77, H2, [577], [], K, [], None)

    with patch.object(R, "gh", read), patch.object(R, "run", lambda *a, **k: (1, "")):
        # a verdict without a head, written before this head: an older head's
        text = task()
        assert "PASS without a head" not in text and "No trusted reviewer verdict for this head was found." in text
        # the same verdict written after the head counts
        comment["createdAt"] = new_time
        assert "PASS without a head" in task()
        # the head time cannot be read: neither shown nor called missing
        commits.clear()
        text = task()
        assert "PASS without a head" not in text and "No trusted reviewer verdict" not in text and "Read the latest trusted reviewer verdict" in text
        # only main was merged since the reviewed head: the PASS is only in the review log
        commits.append({"oid": H2, "committedDate": head_time})
        comment["createdAt"] = old_time
        review_log.record(77, H1, "opus", "medium", "review", "pass", R.RUNS)
        assert review_log.carry(77, H1, H2, R.RUNS)
        text = task()
        assert f"review log holds `VERDICT: PASS` for {H2}" in text and "No trusted reviewer verdict" not in text


import merge as MG, review_log
logf = os.path.join(os.environ["RUNNER_RUNS"], "log.txt")
test_approver_launch()
test_approver_verdict()
print("ok #5718 approver material")

# _approver_ask: once per head, one-time code in the marker and in the prompt, nothing started for an owner-only PR, a failure logged
started = []
R.remote.start = lambda n, task, cwd, **kw: started.append((n, task, kw)) or {"ok": True}
assert R._approver_ask(7, H2, [6], D, logf) is True and len(started) == 1
code = R._approver_code(7, H2, [6]); assert len(code) == 16 and code in started[0][1] and started[0][2]["name"] == "approver-7"
assert R.remote.NO_MERGE in started[0][1]
assert R._approver_ask(7, H2, [6], D, logf) is False and len(started) == 1     # once per head
assert R._approver_ask(9, H1, [8], D, logf) is False and len(started) == 1     # owner-only PR (rule file on page 2)
assert R._approver_code(9, H1, [8]) == "" and "stays with the owner" in open(logf, encoding="utf-8").read()
R.remote.start = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom"))
assert R._approver_ask(7, H1, [11], D, logf) is False and "not started: RuntimeError" in open(logf, encoding="utf-8").read()
# the notice: an approved PR merged -> ONE console notice with the approver's sentences; once; not when the owner tapped OK; not for REJECT
import owner_push
sent = []
owner_push.send = lambda text, silent=False, **k: sent.append((text, silent)) or 1
assert R._approver_notice(7, H1) is True and len(sent) == 1 and "זה מתקן" in sent[0][0] and sent[0][1] is True
assert R._approver_notice(7, H1) is False and len(sent) == 1                     # once per head
R.MERGE_OK = lambda pr, head, issues: "open"
m2 = R._approver_mark(7, "c" * 40, [5]); m2.write_text(K, encoding="utf-8"); COMMENTS[:] = [ap(7, "c" * 40)]
assert R._approver_notice(7, "c" * 40) is False and len(sent) == 1               # the owner tapped OK himself
R.MERGE_OK = lambda pr, head, issues: "closed"
R.MERGE_OK_POST = R.merge_ok_post_if_green
m3 = R._approver_mark(7, "d" * 40, [5]); m3.write_text(K, encoding="utf-8"); COMMENTS[:] = [ap(7, "d" * 40, "REJECT")]
assert R._approver_notice(7, "d" * 40) is False and len(sent) == 1               # rejected: nothing to tell
# #2991: an owner-labelled PR with no owner-only reason: the approver run is started, then NO owner card while it works (the card used to go out at once);
# a stuck approver (rejected / never started / silent) still gives the card with that reason; an approver-only area still gets its card at once
posted, waits = [], []
R.gh = lambda *a, **k: (0, json.dumps({"labels": [{"name": "owner-merge"}], "body": "Fixes #5", "title": "t", "files": []}))
R.with_patches = lambda pr, d, log=None: d
R.effective_labels = lambda d, f, log=None: (d.get("labels"), "")
R.MERGE_OK = lambda pr, head, issues: "closed"
R.MERGE_OK_POST = R.merge_ok_post_if_green
R.AUTO_OK = lambda *a, **k: False; R.APPROVER_OK = lambda *a, **k: False
R.MERGE_OK_POST = lambda pr, sha, issues, title="", log=None, why=None: posted.append(why) or "x"
R.pr_issues = lambda body: [5]
def _ask_started(pr, sha, issues, d, log=None):
    m = R._approver_mark(pr, sha, issues); m.parent.mkdir(parents=True, exist_ok=True); m.write_text(K, encoding="utf-8"); return True
R.APPROVER_ASK = _ask_started
R.APPROVER_STUCK = lambda pr, sha, issues, now=None: ""
H5 = "e" * 40
try: R._merge_ok_wait(21, H5); raise AssertionError("no wait")
except R.MergeOkWaiting as e: assert e.model is True
assert posted == [], posted                                              # approver working: no owner card
R.APPROVER_STUCK = lambda pr, sha, issues, now=None: "rejected"
try: R._merge_ok_wait(21, H5); raise AssertionError("no wait")
except R.MergeOkWaiting as e: pass
assert len(posted) == 1 and posted[0] == R.APPROVER_WHY_HE["rejected"], posted   # stuck: the card, with the reason
R.APPROVER_ASK = lambda *a, **k: False                                   # owner-only area: no approver code -> card at once
posted.clear()
try: R._merge_ok_wait(22, "f" * 40); raise AssertionError("no wait")
except R.MergeOkWaiting as e: pass
assert posted == [None], posted
print("ok #1607 agent merge approval")
# #3771: a line with a quote before a trailing '#' makes _comment_split return None (unclear); _kind_of crashed with TypeError. None = a code line (strict side).
Q = '    x = "a" if y else b  # why'          # quote before a trailing '#': _comment_split -> None
assert A._comment_split("tools/runner/merge.py", Q) is None
def _patch(rem=(), add=()): return "@@ -1,3 +1,3 @@\n ctx\n" + "".join("-" + x + "\n" for x in rem) + "".join("+" + x + "\n" for x in add) + " ctx\n"
row = lambda p: {"path": p, "status": "modified"}
# removed line of that shape in a TIGHT_CODE file: no exception, it is code, so the file stays with the old rule
assert A._kind_of(row("tools/runner/merge.py"), _patch(rem=[Q])) == ""
# added line of that shape: no exception; a plain one is a tightening, a bypass on such a line is still read
assert A._kind_of(row("tools/runner/merge.py"), _patch(add=['    log("a")  # note'])) == "approval-tightening"
assert A._kind_of(row("tools/runner/merge.py"), _patch(add=['    run("gh pr merge --admin")  # why'])) == ""
assert A._kind_of(row("tools/runner/merge.py"), _patch(add=['    return True  # "early"'])) == ""
# TIGHT_TESTS: a removed line of that shape with an assert stays with the old rule; without an assert the file is a tightening
assert A._kind_of(row("tools/runner/test_approver.py"), _patch(rem=['assert x == "a"  # why'])) == ""
assert A._kind_of(row("tools/runner/test_approver.py"), _patch(rem=['print("a")  # why'])) == "approval-tightening"
print("ok #3771 _kind_of with an unclear comment line")

# #4391: a start that reports a failure (it may have run) keeps the code on record, logs PR + head, and an approval carrying it still counts
import approver as _A4391
_calls = {}
class _Rem:
    @staticmethod
    def start(*a, **k): return {"ok": False, "error": "timed out"}
_real_start, _real_skip, _real_files = R.remote.start, R.skip_model_run, R._approver_files
R.remote.start = _Rem.start; R.skip_model_run = lambda *a, **k: ""; R._approver_files = lambda pr, log=None: (["oren2/talents.js"], None)
_logs = []; _H = "a" * 40
R.log_to = lambda log, msg: _logs.append(msg)
R._approver_ask(4391, _H, [4391], {"labels": []}, None)
_lost = R._approver_lost(4391, _H, [4391])
assert _lost.exists() and _lost.read_text(encoding="utf-8").strip(), "code kept"
assert not R._approver_mark(4391, _H, [4391]).exists()
assert any("#4391" in m and "4391" in m and _H[:7] in m for m in _logs), _logs
R.remote.start, R.skip_model_run, R._approver_files = _real_start, _real_skip, _real_files
print("ok #4391 lost approver code kept")

# #4806: an approver APPROVE of head H carries to a new head that only merged main (mechsync.only_main_moved), like merge_ok.carry (#1784) for an owner yes
HA, HB, HC = "1" * 40, "2" * 40, "3" * 40
cs = [ap(7, HA)]
assert A.carried_from(7, HB, cs, [K], lambda o, n: (o, n) == (HA, HB)) == HA
assert A.carried_from(7, HB, cs, [K], lambda o, n: False) == ""                              # the PR's own diff changed: no carry
assert A.carried_from(7, HB, cs, [K], lambda o, n: 1 / 0) == ""                              # cannot tell: no carry
assert A.carried_from(7, HB, [ap(7, HA, "REJECT")], [K], lambda o, n: True) == ""            # a REJECT never carries
assert A.carried_from(8, HB, cs, [K], lambda o, n: True) == ""                               # another PR
assert A.carried_from(7, HB, cs, [K2], lambda o, n: True) == ""                              # not this runner's code
assert A.carried_from(7, HB, [ap(7, HA, includesCreatedEdit=True)], [K], lambda o, n: True) == ""   # an edited comment
assert A.carried_from(7, HB, cs, [K], lambda o, n: True, trusted=lambda c: False) == ""     # untrusted
assert A.carried_from(7, HA, cs, [K], lambda o, n: True) == "" and A.carried_from(7, "x", cs, [K], lambda o, n: True) == ""   # its own head is no carry; a bad head
# the runner: the marker of head HA holds K; a new head HB with no approver run of its own gets the carry, ONE approver_carry row, and no new approver start
import mechsync, review_log
R.log_to = lambda log, msg: None
R.gh = lambda *a, **k: (0, json.dumps({"comments": [ap(7, HA)], "headRefName": "lane/31", "body": "Fixes #31", "labels": []})) if a[:2] == ("pr", "view") else (0, "")
R.run = lambda cmd, **k: (0, "")
moved = {"v": True}
_real_omm = mechsync.only_main_moved
mechsync.only_main_moved = lambda git, old, new, ref: moved["v"] and old == HA
ma = R._approver_mark(7, HA, [31]); ma.parent.mkdir(parents=True, exist_ok=True); ma.write_text(K, encoding="utf-8")
assert R._approver_carried(7, HB, [31]) == HA
assert R._approved_for(7, HB, [31]) is True
rows_ = [r for r in review_log.rows(R.RUNS) if r.get("kind") == "approver_carry" and r.get("pr") == 7]
assert len(rows_) == 1 and rows_[0]["head"] == HB and rows_[0]["carried_from"] == HA, rows_
assert R._approver_carried(7, HB, [31]) == HA and len([r for r in review_log.rows(R.RUNS) if r.get("kind") == "approver_carry"]) == 1   # remembered, logged once
started.clear(); R.remote.start = lambda n, task, cwd, **kw: started.append(n) or {"ok": True}
assert R._approver_ask(7, HB, [31], {"labels": []}, None) is False and started == []          # no new approver run for the carried head
import owner_q as _oq; _gr = _oq.gate_read
_oq.gate_read = lambda n, *a, **k: ([], [])
assert R.approver_first_stuck(7, HB, [31], {"labels": []}) == ""                               # nothing stuck: no owner card
_oq.gate_read = _gr
GH["repos/%s/pulls/7" % R.REPO] = {"changed_files": 1}; GH["repos/%s/pulls/7/files?per_page=100&page=1" % R.REPO] = [{"filename": "tools/runner/merge.py", "status": "modified"}]
R.run = lambda cmd, **k: (0, json.dumps(GH[cmd[2]])) if cmd[:2] == ["gh", "api"] and cmd[2] in GH else (0, "")
R.pr_issues = lambda body: [31]
assert R._approver_ok(7, HB, {"labels": [], "body": "Fixes #31"}) is True                     # the merge gate: carried approval, no owner reason
GH["repos/%s/pulls/7/files?per_page=100&page=1" % R.REPO] = [{"filename": "tools/runner/trust.py", "status": "modified"}]
assert R._approver_ok(7, HB, {"labels": [], "body": "Fixes #31"}) is False                    # an owner path: a carry never clears it
moved["v"] = False                                                                           # HC: the PR's own diff changed: no carry, a new approver run
assert R._approver_carried(7, HC, [31]) == "" and R._approved_for(7, HC, [31]) is False
# #4871: an approver REJECT of the CURRENT head beats an older head's APPROVE (no carry), in the runner and in merge.py (both use the same gate)
HD = "4" * 40
moved["v"] = True
md = R._approver_mark(7, HD, [31]); md.write_text(K2, encoding="utf-8")
R.gh = lambda *a, **k: (0, json.dumps({"comments": [ap(7, HA), ap(7, HD, "REJECT", K2)], "headRefName": "lane/31", "body": "Fixes #31", "labels": []})) if a[:2] == ("pr", "view") else (0, "")
_logs4871 = []; R.log_line = lambda m: _logs4871.append(m)
assert R._approver_carried(7, HD, [31]) == ""
assert any("#4871" in m and HD[:7] in m and "reject" in m.lower() for m in _logs4871), _logs4871     # the refusal names the rejecting head
assert R._approved_for(7, HD, [31]) is False
GH["repos/%s/pulls/7/files?per_page=100&page=1" % R.REPO] = [{"filename": "tools/runner/merge.py", "status": "modified"}]
assert R._approver_ok(7, HD, {"labels": [], "body": "Fixes #31"}) is False                    # the merge gate (runner.merge_block -> APPROVER_OK, used by merge.py too)
assert HD[:7] in R.approver_head_rejected_why(7, HD, [31])                                     # merge_block's refusal text names the rejecting head
_PRD = {"labels": [{"name": "no-automerge"}], "body": "Fixes #31", "isDraft": False, "files": [], "headRefName": "lane/31", "headRefOid": HD,
        "comments": [ap(7, HA), ap(7, HD, "REJECT", K2)]}
_gh0 = R.gh; R.gh = lambda *a, **k: (0, json.dumps(_PRD)) if a[:2] == ("pr", "view") else (0, "")
_mok, _aok = R.MERGE_OK, R.AUTO_OK; R.MERGE_OK = lambda pr, head, issues: "closed"; R.AUTO_OK = lambda pr, head, d: False
_why = R.merge_block(7, sha=HD); assert HD[:7] in _why and "rejected" in _why, _why                        # the runner's merge guard refuses, naming the head
_mgc, _oq = R.model_gate_cleared, R.owner_question_open_or_answered
R.AUTO_OK = lambda pr, head, d: True; R.model_gate_cleared = lambda *a, **k: True; R.owner_question_open_or_answered = lambda *a, **k: False
_why = R.merge_block(7, sha=HD); assert HD[:7] in _why and "rejected" in _why, ("#4870: the #1910 path (review PASS, no owner card) never merges a head the approver rejected", _why)
R.AUTO_OK, R.model_gate_cleared, R.owner_question_open_or_answered = (lambda pr, head, d: False), _mgc, _oq
import merge as MG
_merges = []
_rc, _line = MG.merge_pr("7", gh=lambda *a, **k: (_merges.append(a), R.gh(*a, **k))[1], sha=HD)
assert _rc != 0 and "REFUSED" in _line and HD[:7] in _line and not [a for a in _merges if a[:2] == ("pr", "merge")], (_rc, _line)   # merge.py refuses too
R.gh, R.MERGE_OK, R.AUTO_OK = _gh0, _mok, _aok
# a remembered carry (from before the head's REJECT) never wins over that REJECT
R._approver_mark(7, HD, [31]).with_name(f"approver_carry_{HD[:12]}").write_text(HA, encoding="utf-8")
assert R._approver_carried(7, HD, [31]) == "" and R._approver_ok(7, HD, {"labels": [], "body": "Fixes #31"}) is False
# #4870: the head has its own approver run but the comments read fails (rc != 0 or empty): the REJECT cannot be seen, so no carry (fail closed), also not a remembered one
_gh1 = R.gh
for _bad in ((1, ""), (0, ""), (0, "not json")):
    R.gh = lambda *a, _b=_bad, **k: _b if a[:2] == ("pr", "view") else (0, "")
    assert R._approver_carried(7, HD, [31]) == "", _bad
    assert R._approver_ok(7, HD, {"labels": [], "body": "Fixes #31"}) is None, _bad      # #4983: still no merge (falsy), but 'unreadable, retry', not a 'no'
    _w = R.approver_head_rejected_why(7, HD, [31])      # #4870 (fp 3b55f800): the #1910-path check fails closed too, naming the head
    assert HD[:7] in _w and "could not be read" in _w, (_bad, _w)
R.gh = _gh1
assert R.approver_head_rejected_why(7, HB, [31]) == ""      # a head without its own approver run: nothing to refuse
# only a harmless main merge and NO verdict on the current head: still carries (the #4806 case above with HB)
assert R._approver_carried(7, HB, [31]) == HA
mechsync.only_main_moved = _real_omm
print("ok #4806 approver APPROVE carries across main-only merges")

# #4962, #5299: an approver REJECT of head H that is the owner's card (a real secret or paid limit) also stands for a new head that only merged main: no new Opus run
RA, RB, RC = "5" * 40, "6" * 40, "7" * 40
CARD_ = "\nOWNER-CARD: secret-or-money"
rej = lambda h, flag="yes", card=CARD_: {"body": f"אני לא מאשר.\napprover PR #9 head {h} REJECT {K}\nOWNER-ONLY: {flag}{card}\nCHECKS: acceptance=ok tests=ok blockers=ok", "author": {"login": "x"}}
assert A.rejected_from(9, RB, [rej(RA)], [K], lambda o, n: (o, n) == (RA, RB)) == RA
assert A.rejected_from(9, RB, [rej(RA)], [K], lambda o, n: False) == ""                      # the PR's own diff changed: the approver judges the new diff
assert A.rejected_from(9, RB, [rej(RA)], [K], lambda o, n: 1 / 0) == ""                      # cannot tell: it runs
assert A.rejected_from(9, RB, [rej(RA, "yes", "")], [K], lambda o, n: True) == ""            # any other REJECT goes to the worker, never carried
assert A.rejected_from(9, RB, [ap(9, RA)], [K], lambda o, n: True) == ""                     # an APPROVE is carried_from's business
assert A.rejected_from(8, RB, [rej(RA)], [K], lambda o, n: True) == ""                       # another PR
assert A.rejected_from(9, RB, [rej(RA)], [K2], lambda o, n: True) == ""                      # not this runner's code
assert A.rejected_from(9, RB, [{**rej(RA), "includesCreatedEdit": True}], [K], lambda o, n: True) == ""   # an edited comment
assert A.rejected_from(9, RB, [rej(RA)], [K], lambda o, n: True, trusted=lambda c: False) == ""
assert A.rejected_from(9, RA, [rej(RA)], [K], lambda o, n: True) == "" and A.rejected_from(9, "x", [rej(RA)], [K], lambda o, n: True) == ""
_cs9 = {"v": [rej(RA)]}
R.gh = lambda *a, **k: (0, json.dumps({"comments": _cs9["v"], "headRefName": "lane/41", "body": "Fixes #41", "labels": []})) if a[:2] == ("pr", "view") else (0, "")
R.run = lambda cmd, **k: (0, "")
R.pr_issues = lambda body: [41]
moved9 = {"v": True}
mechsync.only_main_moved = lambda git, old, new, ref: moved9["v"] and old == RA
m9 = R._approver_mark(9, RA, [41]); m9.parent.mkdir(parents=True, exist_ok=True); m9.write_text(K, encoding="utf-8")
started.clear(); R.remote.start = lambda n, task, cwd, **kw: started.append(n) or {"ok": True}
assert R._approver_ask(9, RB, [41], {"labels": []}, None) is False and started == [], "no new approver run for the carried REJECT"
assert R._approver_rcarry_of(9, RB, [41]) == RA and not R._approver_mark(9, RB, [41]).exists()
rows9 = [r for r in review_log.rows(R.RUNS) if r.get("kind") == "approver_reject_carry" and r.get("pr") == 9]
assert len(rows9) == 1 and rows9[0]["head"] == RB and rows9[0]["carried_from"] == RA, rows9
assert R._approver_ask(9, RB, [41], {"labels": []}, None) is False and started == [] and len([r for r in review_log.rows(R.RUNS) if r.get("kind") == "approver_reject_carry"]) == 1   # remembered, logged once
assert R.APPROVER_STUCK(9, RB, [41]) == "rejected"                                           # the owner card path (mergegap / the sweep) sees a rejected head
import merge_ok as _MO4962
assert _MO4962.approver_rejected(9, RB, [41]) is True
assert _MO4962.rejection_reason(9, RB, [41]) == A.reason_sentence(rej(RA)) and _MO4962.rejection_reason(9, RB, [41]), "the card carries the older head's reason"
assert R._approver_ok(9, RB, {"labels": [], "body": "Fixes #41"}) is False and R._approved_for(9, RB, [41]) is False
assert RB[:7] in R.approver_head_rejected_why(9, RB, [41]) or RA[:7] in R.approver_head_rejected_why(9, RB, [41])      # the merge guard refuses it, naming the rejecting head
# an older APPROVE never carries over a carried REJECT
_cs9["v"] = [ap(9, RA), rej(RA)]
assert R._approver_carried(9, RB, [41]) == ""
# the PR's own diff changed (a worker fix): the approver runs on the new head, as before
moved9["v"] = False
started.clear()
_files_real = R._approver_files; R._approver_files = lambda pr, log=None: (["tools/owner_scripts/x.py"], {}); R.skip_model_run = lambda *a, **k: ""
_cs9["v"] = [rej(RA)]
assert R._approver_reject_carried(9, RC, [41]) == "" and R._approver_rcarry_of(9, RC, [41]) == ""
R._approver_ask(9, RC, [41], {"labels": []}, None)
assert started == [41], started      # the approver of the new head started (name approver-9, issue 41)
R._approver_files = _files_real
mechsync.only_main_moved = _real_omm
print("ok #4962 an OWNER-ONLY approver REJECT carries across main-only merges: no new approver run")

# #5267: the carried REJECT posts exactly ONE rejection card, with the approver's reason, from the sweep and from the held-head check
import owner_q as OQ5267
_cards = []
_saved = (OQ5267.post, OQ5267.question_comments, _MO4962.pr_live, _MO4962.pr_conflicting, _MO4962.FINAL, _MO4962.log_verdict, _MO4962.auto_carry_live, R.APPROVER_FIRST, R.MERGE_OK, R.MERGE_OK_POST)
_files_5267 = R._approver_files_read; R._approver_files_read = lambda pr, log=None: ([{"path": "tools/x.py", "status": "modified"}], {}, "ok")      # #5299: not his by path: only the carried OWNER-CARD REJECT makes the card
OQ5267.post = lambda target, text, **kw: _cards.append(text) or "url-%d" % len(_cards)
OQ5267.question_comments = lambda *a, **k: []
_MO4962.pr_live = lambda pr, repo=None: ("OPEN", RB); _MO4962.pr_conflicting = lambda pr, repo=None: False
_MO4962.FINAL = lambda pr, head: ""; _MO4962.log_verdict = lambda *a, **k: "VERDICT: PASS"; _MO4962.auto_carry_live = lambda *a, **k: None
R.MERGE_OK = lambda pr, head, issues: "closed"
R.MERGE_OK_POST = R.merge_ok_post_if_green
mechsync.only_main_moved = lambda git, old, new, ref: old == RA
_cs9["v"] = [rej(RA), {"body": f"VERDICT: PASS head {RB[:7]}", "author": {"login": "x"}}]
_checks = json.dumps([{"name": "t", "bucket": "pass"}])
_view = lambda *a, **k: (0, _checks) if a[:2] == ("pr", "checks") else (0, json.dumps({"comments": _cs9["v"], "headRefName": "lane/41", "headRefOid": RB, "body": "Fixes #41", "labels": [], "title": "t", "mergeable": "MERGEABLE"}))
R.gh = _view
_pr9 = {"number": 9, "title": "t", "labels": [{"name": "no-automerge"}], "isDraft": False, "mergeable": "MERGEABLE", "headRefOid": RB, "body": "Fixes #41",
        "statusCheckRollup": [{"name": "t", "status": "COMPLETED", "conclusion": "SUCCESS"}], "comments": _cs9["v"], "commits": [{"oid": RB}], "files": [{"path": "tools/x.py"}]}
def _forget():
    st = OQ5267._state(); st.get("merge_ok", {}).pop(f"9:{RB}", None); OQ5267._save(st); _cards.clear()
def _one_card(path):
    assert len(_cards) == 1 and _MO4962.is_rejection(_cards[0]) and A.reason_sentence(rej(RA)).rstrip(".") in _cards[0], (path, _cards)
for first in (True, False):      # an approver-first kind and any other Tier R PR
    R.APPROVER_FIRST = lambda *a, **k: first
    _forget()
    R.merge_ok_sweep([_pr9], issue_labels=lambda n: []); R.merge_ok_sweep([_pr9], issue_labels=lambda n: [])
    _one_card(("sweep", first))
    _forget()
    hold = R._resume_file(41, "merge_ok_hold"); hold.parent.mkdir(parents=True, exist_ok=True)
    hold.write_text(json.dumps({"pr": 9, "sha": RB, "issues": [41]}), encoding="utf-8")
    assert R.held_merge_ok(41, {"sha": RB}) is True and R.held_merge_ok(41, {"sha": RB}) is True
    _one_card(("held", first))
    R.merge_ok_sweep([_pr9], issue_labels=lambda n: [])
    _one_card(("held then sweep", first))
    hold.unlink()
(OQ5267.post, OQ5267.question_comments, _MO4962.pr_live, _MO4962.pr_conflicting, _MO4962.FINAL, _MO4962.log_verdict, _MO4962.auto_carry_live, R.APPROVER_FIRST, R.MERGE_OK, R.MERGE_OK_POST) = _saved
R._approver_files_read = _files_5267
mechsync.only_main_moved = _real_omm
print("ok #5267 a carried REJECT gets exactly one rejection card (sweep and held head)")

# #4840: the approver reports its real tokens: the prompt asks for the TOKENS line; reading its verdict writes ONE approver_done row with the tokens;
# the owner's plain words never show the TOKENS line
assert "run_tokens.py" in A.prompt(5, 7, H1, "o/r", K) and "TOKENS:" in A.prompt(5, 7, H1, "o/r", K)
TOK = "TOKENS: input=12 output=34 cache_read=5600"
assert "TOKENS" not in A.plain_words({"body": "זה מתקן משהו קטן.\n" + TOK + "\napprover PR #7 head " + H1 + " APPROVE " + K})
# #4888: approver_done is written once per head and the rows file is shared by the whole script, so each head below must be new here
def _fresh_head(h):
    used = [r.get("verdict") for r in review_log.rows(R.RUNS) if r.get("kind") == "approver_done" and r.get("head") == h]
    assert not used, f"#4888: head {h[:7]} already has approver_done rows {used} from an earlier block: pick an unused head"
    return h
HD = _fresh_head("7" * 40)
md = R._approver_mark(7, HD, [31]); md.write_text(K, encoding="utf-8")
R.gh = lambda *a, **k: (0, json.dumps({"comments": [dict(ap(7, HD), body=ap(7, HD)["body"] + "\n" + TOK)]})) if a[:2] == ("pr", "view") else (0, "")
assert R._approved_for(7, HD, [31]) is True and R._approved_for(7, HD, [31]) is True
dn = [r for r in review_log.rows(R.RUNS) if r.get("kind") == "approver_done" and r.get("head") == HD]
assert len(dn) == 1 and dn[0]["verdict"] == "approve" and dn[0]["tokens"] == {"input": 12, "output": 34, "cache_read": 5600} and dn[0]["model"] == "opus", dn   # once per head
HE = _fresh_head("5" * 40)
me = R._approver_mark(7, HE, [31]); me.write_text(K, encoding="utf-8")
R.gh = lambda *a, **k: (0, json.dumps({"comments": [ap(7, HE, "REJECT")]})) if a[:2] == ("pr", "view") else (0, "")
R._approved_for(7, HE, [31])
dn = [r for r in review_log.rows(R.RUNS) if r.get("kind") == "approver_done" and r.get("head") == HE]
assert len(dn) == 1 and dn[0]["verdict"] == "reject" and "tokens" not in dn[0], dn                  # no TOKENS line: the row has no tokens (the meter keeps its estimate)
HF = _fresh_head("6" * 40)
mf = R._approver_mark(7, HF, [31]); mf.write_text(K, encoding="utf-8")
R.gh = lambda *a, **k: (0, json.dumps({"comments": []})) if a[:2] == ("pr", "view") else (0, "")
R._approved_for(7, HF, [31])
assert not [r for r in review_log.rows(R.RUNS) if r.get("kind") == "approver_done" and r.get("head") == HF]   # no verdict yet: no row
print("ok #4840 approver tokens")

# #5713: the merge gate lives in merge.py. runner.py only re-exports it: it holds no merge or arm call and neither defines nor rebinds a gate name (the moved code reads
# its helpers through the runner, so a second definition there would replace the gate), and it never runs the local merge script (tools/integrate.sh: merge.merge_round).
import ast, pathlib
def gate_in_runner(src, names):
    """[(line, what)]: the merge-gate code found in the source text `src` of runner.py."""
    out = []
    for node in ast.walk(ast.parse(src)):
        bound = []
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)): bound = [node.name]
        elif isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)): bound = [node.id]
        elif isinstance(node, ast.Global): bound = node.names
        elif isinstance(node, (ast.Import, ast.ImportFrom)): bound = [(a.asname or a.name).split(".")[0] for a in node.names]
        out += [(node.lineno, f"defines {b}") for b in bound if b in names]
        if isinstance(node, ast.Call):
            words = [a.value for a in ast.walk(node) if isinstance(a, ast.Constant) and isinstance(a.value, str)]
            if ("pr", "merge") in zip(words, words[1:]): out.append((node.lineno, "a merge or arm call"))
            if any(isinstance(e, ast.Constant) and e.value == "tools/integrate.sh" for a in node.args for e in getattr(a, "elts", [a])): out.append((node.lineno, "a local merge call"))
    return sorted(set(out))
_names = set(MG.__all__)
assert {"merge_block", "merge_ok_wait", "ci_integrate", "effective_labels", "tier_r_files", "APPROVER_OK", "MERGE_OK", "merge_round"} <= _names
for bad, what in (("def merge_block(pr): return ''", "defines merge_block"), ("APPROVER_OK = lambda *a: True", "defines APPROVER_OK"), ("def f():\n    global MERGE_OK\n    MERGE_OK = 1", "defines MERGE_OK"),
                  ("from x import y as merge_ok_wait", "defines merge_ok_wait"), ("gh('pr', 'merge', str(pr))", "a merge or arm call"), ("run(['gh', 'pr', 'merge', n])", "a merge or arm call"),
                  ("run([BASH, 'tools/integrate.sh', b])", "a local merge call")):
    assert any(what in w for _, w in gate_in_runner(bad, _names)), bad
assert gate_in_runner("from merge import *\nx = merge_block(5)\nrun(['git', 'merge', '--abort'])", _names) == []
_here = pathlib.Path(__file__).parent
_found = gate_in_runner((_here / "runner.py").read_text(encoding="utf-8"), _names)
assert not _found, "merge-gate code belongs in merge.py (#5713), runner.py has:\n  " + "\n  ".join(f"line {l}: {w}" for l, w in _found)
for _m in sorted(_here.glob("runner_*.py")):      # a later `from runner_x import *` must not replace a gate name either
    _t = next((ast.literal_eval(n.value) for n in ast.parse(_m.read_text(encoding="utf-8")).body if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "__all__"), [])
    assert not _names & set(_t), f"{_m.name} exports merge-gate names of merge.py: {sorted(_names & set(_t))}"
assert not [n for n in ast.parse((_here / "merge.py").read_text(encoding="utf-8")).body if isinstance(n, ast.Import) and any(a.name == "runner" for a in n.names)], \
    "merge.py: no top-level `import runner` (watchdog.dep_order would reload runner.py with the old merge.py)"
print("ok #5713 merge gate only in merge.py")

# #5713: runner.py and config.toml are off the approver list: a PR that changes only them needs the review and green CI, like any runner change.
RUN_, CFG_ = "tools/runner/runner.py", "tools/runner/config.toml"
def _pt(*lines): return "@@ -30,3 +30,3 @@ x\n" + "\n".join(lines)
def _gate(files, patches):
    """-> (the approver's kind, Tier R) of a PR with these files, as the merge gate judges it."""
    fl = [{"path": f, "status": "modified"} for f in files]
    assert A.needs_owner(fl, (), patches) == ""
    return A.approver_first(fl, (), patches), R.tier_r_files(fl, patches)
_tune = _pt(" governor_floor = 1", "-remote_lanes = 24   # x", "+remote_lanes = 20   # x")
assert not A.merge_system_path(RUN_) and not A.merge_system_path(CFG_) and not R.tier_r_path(RUN_)
assert _gate([RUN_, CFG_], {RUN_: _pt("-    a = 1", "+    a = 2"), CFG_: _tune}) == ("", False)
assert _gate([RUN_], {}) == ("", False) and _gate([CFG_], {CFG_: _tune}) == ("", False)
assert _gate([RUN_, "tools/runner/merge.py"], {RUN_: _pt("+    a = 2")}) == ("merge-system", True)      # next to a merge file: the approver, as before
# the settings of config.toml that approve, trust, cap or pay stay with the approver (the reject on PR 5082: a command pre-approved in [stuck] allow)
for bad in (_pt(' allow = ["x"]', '+  "python3 tools/runner/run_cap.py reset",'),
            _pt("-model_start_limit = 6", "+model_start_limit = 60"), _pt("+run_cap_min = 9"), _pt("+github_app_key = \"x\""), _pt("-ci_merge = true", "+ci_merge = false"),
            _pt("-daily_mult = 1.5", "+daily_mult = 9"), _pt("-enabled = false", "+enabled = true"),                   # a key of a table whose header the patch does not show: cannot tell
            _pt(" [stuck]", "-idle_min = 10", "+idle_min = 1"), _pt("+[credit_cap]"), _pt("-[stuck]"),
            _pt("+remote_lanes = 20", "+tries = 9"),                                                               # an added line proves no place in the file
            _pt("+credit_cap.x = 5"), _pt("+a_new_min = 1"), _pt(" fast_lanes = 1", " [\"x\"]", "+a_new_min = 1"), _pt(" [game_health]", "+m = {login = 1}"),
            _pt(" [site_grades]", "-author_ok = \"\"", "+author_ok = \"2026-12-24\""),                                  # set only on the owner's word
            _pt(" governor_floor = 1", "-cloud_archive = false", "+cloud_archive = true")):                        # costs money, owner OK first
    assert _gate([CFG_], {CFG_: bad}) == ("merge-system", True), bad
for his in (_pt("-owner_login = \"a\"", "+owner_login = \"b\""), _pt("+bot_logins = []"), _pt("+trust_since = \"2099-01-01T00:00:00Z\""), "", None):      # #5299: who counts as the owner, or no patch to rule it out: his card
    assert "who counts as the owner" in A.needs_owner(F(CFG_), (), {CFG_: his}) and R.tier_r_files(F(CFG_), {CFG_: his}), his
assert _gate([CFG_], {CFG_: _pt(" [game_health]", "+x_min = 5")}) == ("", False) and _gate([CFG_], {CFG_: _pt(" governor_floor = 1", "+a_new_min = 1", "+# a note")}) == ("", False)
for f_ in ({"path": CFG_, "status": "removed"}, {"path": "tools/runner/old.toml", "previous": CFG_, "status": "renamed"}):
    assert "merge-system" in A.moved_kinds([f_], {f_["path"]: _tune}).values(), f_
# the gate reads the patch of config.toml itself; an unreadable patch stays Tier R
_keep = R._approver_files
for _pat, _want in (({CFG_: _tune}, False), ({CFG_: _pt("+owner_login = \"b\"")}, True), ({}, True)):
    R._approver_files = lambda pr, log=None: ([], _pat)
    _l, _ = MG.effective_labels(MG.with_patches(7, {"files": [{"path": CFG_}, {"path": RUN_}], "labels": [], "body": ""}), lambda n: [])
    assert ({"name": "owner-merge"} in _l) == _want, _pat
R._approver_files = _keep
# the review stays the same: Opus high for both files, as while they were on the list
import review_effort, mergegap
for f_ in (RUN_, CFG_): assert review_effort.pick([], [f_], cfg={}, runs=tempfile.mkdtemp())[0] == "high", f_
assert not mergegap._path_owner({"files": [{"path": CFG_}, {"path": RUN_}]}) and mergegap._path_owner({"files": [{"path": CFG_}, {"path": "tools/runner/merge.py"}]})
# owner-only-areas.md says the same as the code
_doc = (_here.parents[1] / "docs/agents/owner-only-areas.md").read_text(encoding="utf-8")
_kind = _doc.split("The kind covers ", 1)[1].split("The approver's rule", 1)[0]
assert {f.rsplit("/", 1)[-1] for f in A.MERGE_SYSTEM} == set(re.findall(r"[\w.]+\.(?:py|js|toml)", _kind.split("Not on the list", 1)[0].replace("tools/console/", ""))), _kind
assert "Not on the list (#5713): runner.py and config.toml" in _kind
print("ok #5713 runner.py and config.toml off the approver list")

# #5713: the merge try of a run (merge.merge_round): CI decides; ci_merge = false = the local script, and a failed one is aborted
_old = {k: getattr(R, k) for k in ("gh", "run", "ci_integrate", "run_branch")}; _cm = R.CFG.get("ci_merge", True); _ran = []
import fakegh
R.gh = lambda *a, **k: fakegh.main_ci_reply(a) or (0, "")
R.run = lambda cmd, **k: _ran.append(cmd[-3:]) or (2 if "tools/integrate.sh" in cmd else 0, "x"); R.run_branch = lambda n, pr: f"b{pr}"; R.ci_integrate = lambda *a, **k: (6, "CI RED")
try:
    R.CFG["ci_merge"] = True; _k = {"ci": False}
    assert MG.merge_round(5, 9, "w", None, None, HF, 0, _k) == (6, "CI RED") and _k == {"ci": True, "rc": 6} and not _ran
    R.CFG["ci_merge"] = False; _k = {"ci": False}
    assert MG.merge_round(5, 9, "w", None, None, HF, 0, _k) == (2, "x") and _k == {"ci": False, "rc": 2}
    assert _ran == [["tools/integrate.sh", "b9", R.BRANCH], ["git", "merge", "--abort"]], _ran
finally:
    R.CFG["ci_merge"] = _cm
    for k, v in _old.items(): setattr(R, k, v)
print("ok #5713 merge_round")
