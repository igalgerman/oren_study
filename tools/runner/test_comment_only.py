"""#2781 fewer owner merge approvals: a change that touches only comments or blank lines in a file whose NAME looks like secrets / money / privacy
(or a release / hardware / outward-send / cutover path) no longer reaches the owner. Real secret, privacy, workflow, merge-gate and approval-rule
changes still do. Plus the one short owner list (owner_cards). Run: python3 tools/runner/test_comment_only.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import sys
sys.argv.append("--dry-run")
import approver as A, merge_rules as M, owner_areas as OA, owner_cards as OC

def patch(*lines): return "@@ -1,3 +1,3 @@\n" + "\n".join(lines) + "\n"
def F(*p): return [{"path": x, "status": "modified"} for x in p]

# ---- comment_only(): the pure test ----
c = A.comment_only
assert c("tools/playlog.py", patch(" x = 1", "-# old note", "+# new note", " y = 2"))                 # one comment line changed
assert c("tools/playlog.py", patch("-x = 1  # old note", "+x = 1  # old notes"))                       # one char in a trailing comment
assert c("oren2/tests/budget.txt", patch("-voice-stats 120           # a +1", "+voice-stats 120           # a + 1"))   # the PR 2716 shape
assert c("tools/scrub.py", patch("+", "-"))                                                              # blank lines only
assert c("tools/a.js", patch("-// old", "+// new", "-/* a */", "+/* b */"))
# NOT comment-only: any code change, a changed code part behind a comment, quotes before the '#', no patch, unknown file kind
assert not c("tools/playlog.py", patch("-x = 1  # n", "+x = 2  # n"))
assert not c("tools/playlog.py", patch("-# a", "+# a", "+x = 2"))
assert not c("tools/playlog.py", patch("-s = 'a # b'", "+s = 'a # c'"))                                   # the '#' is inside a string
assert not c("tools/playlog.py", None) and not c("tools/playlog.py", "")
assert not c("tools/playlog.py", patch(" x = 1"))                                                        # no changed line at all: unknown, not "harmless"
assert not c("tools/playlog.py", patch("-#!/usr/bin/env python3", "+#!/bin/sh"))                         # the shebang is code
assert not c("tools/a.js", patch("-# a", "+# b"))                                                        # '#' is no comment in JS
assert not c("tools/a.bin", patch("-# a", "+# b"))
# a comment that smuggles a secret is not harmless
for s in ("# token = ghp_abcdefghijklmnopqrstuvwxyz0123456789", "# -----BEGIN PRIVATE KEY-----", "# key AKIAABCDEFGHIJKLMNOP",
          "# password: hunter2hunter2", "# " + "a1b2c3d4" * 5, "# sk-ant-abcdefghijklmnop"):
    assert not c("tools/playlog.py", patch("-# old", "+" + s)), s

# ---- needs_owner(): the keyword path rule uses it; every real owner area stays ----
cm = {"tools/vapid_secrets.py": patch("-# a", "+# b"), "tools/playlog.py": patch("-x = 1  # a", "+x = 1  # ab"),
      "tools/runner/api_credit.py": patch("-a = 1  # x", "+a = 1  # y"), "tools/runner/slack_io.py": patch("-# a", "+# b"),
      "tools/runner/three_repos.py": patch("-# a", "+# b")}
for p in cm:
    assert A.needs_owner(F(p)), p                              # no patch read: the old, safe answer
    assert A.needs_owner(F(p), (), {}), p
    assert A.needs_owner(F(p), (), {p: None}), p
    assert A.needs_owner(F(p), (), cm) == "", (p, A.needs_owner(F(p), (), cm))
    assert M.owner_reason(F(p), (), cm) == "", p               # the no-card merge rule agrees
# the game tests' time budget is no money, whatever the change; other 'budget' files still are
assert A.needs_owner(F("oren2/tests/budget.txt", "oren2/tests/budget.test.sh")) == "" and A.needs_owner(F("oren2/tests/budget.txt"), (), None, narrow=False)
assert A.needs_owner(F("tools/runner/d1_budget.json")) and A.needs_owner(F("tools/runner/api_credit.py")) and A.needs_owner(F("oren2/tests/budget_x/api_credit.py"))
# a real code change in the same files still reaches the owner
code = {"tools/vapid_secrets.py": patch("-    return a", "+    return b"), "tools/playlog.py": patch("+x = 2"), "tools/runner/api_credit.py": patch("-a = 1", "+a = 2"),
        "tools/runner/slack_io.py": patch("+import os"), "tools/runner/three_repos.py": patch("+x = 1")}
for p in code: assert A.needs_owner(F(p), (), code), p
assert "privacy" in A.needs_owner(F("tools/playlog.py"), (), code)
# a rename, a deletion or an added file is never exempt, even with a comment-only patch
for st in ("renamed", "removed", "added"):
    f = [{"path": "tools/vapid_secrets.py", "previous": "tools/old.py" if st == "renamed" else "", "status": st}]
    assert A.needs_owner(f, (), cm), st
assert "approval rules" in A.needs_owner([{"path": "tools/x.py", "previous": "tools/runner/merge_ok.py", "status": "renamed"}], (), {"tools/x.py": patch("-# a", "+# b")})
# the approval rules, CLAUDE.md, hooks, the merge gate, settings and keep-owner are NEVER exempt, comment or not
cmt = patch("-# a", "+# b")
for p in ("tools/runner/merge.py", "tools/runner/merge_ok.py", "tools/runner/approver.py", "tools/runner/owner_q.py",
          "tools/runner/trust.py", "CLAUDE.md", ".claude/hooks/x.py", "tools/runner/config.toml", "tools/split/guards.py"):
    assert "approval rules" in A.needs_owner(F(p), (), {p: cmt}), p
for p in ("FLOW.md", ".claude/settings.json", "tools/runner/merge_rules.py", "tools/runner/tester.py"):
    assert M.owner_reason(F(p), (), {p: cmt}), p
assert A.needs_owner(F("tools/runner/vapid_secrets.py"), [{"name": "keep-owner"}], {"tools/runner/vapid_secrets.py": cmt}) == "labelled keep-owner"
# a mixed PR: one exempt file + one real owner file -> owner
assert A.needs_owner(F("tools/playlog.py", "tools/runner/merge.py"), (), {"tools/playlog.py": cmt, "tools/runner/merge.py": cmt})
assert A.needs_owner(F("tools/playlog.py", "tools/vapid_secrets.py"), (), {"tools/playlog.py": cmt, "tools/vapid_secrets.py": code["tools/vapid_secrets.py"]})
# workflows keep their own rule: a comment change in a workflow that touches secrets still reaches the owner
wf = ".github/workflows/deploy.yml"
assert A.needs_owner(F(wf), (), {wf: patch("+      KEY: ${{ secrets.NEW_KEY }}"), }), "workflow secret"
assert A.needs_owner(F(wf), (), {wf: patch("+permissions: write-all")})
assert A.needs_owner(F(wf), (), {wf: patch("+      run: gh pr merge 5")})
assert A.needs_owner(F(wf), (), {wf: None})
# the secrets-named WORKFLOW file with a comment-only patch: the patch is the same rule as before (workflow_sensitive decides, not the name)
assert A.needs_owner(F(".github/workflows/secret-scan.yml"), (), {".github/workflows/secret-scan.yml": cmt}) == ""

# ---- runner.py: a change inside a non-gate function passes; gate code, top-level code and anything unclear stays the owner's ----
RUN = "tools/runner/runner.py"
def rp(head, *lines): return "@@ -10,6 +10,6 @@ " + head + "\n" + "\n".join(lines) + "\n"
safe = rp("def sos_text(x):", " def a():", "-    return 1", "+    return 2", "     pass")
assert A.runner_scope_ok(safe)
assert A.needs_owner(F(RUN), (), {RUN: safe}) == "" and M.owner_reason(F(RUN), (), {RUN: safe}) == ""
assert "approval rules" in A.needs_owner(F(RUN)) and "approval rules" in A.needs_owner(F(RUN), (), {})   # no patch: the old answer
assert "approval rules" in A.needs_owner(F(RUN), (), {RUN: safe}, narrow=False)                        # the old rule, for the audit
for bad, why in ((rp("def merge_block(pr):", "-    return 1", "+    return 2"), "gate function name"),
                 (rp("def lane_count(x):", "-    a = 1", "+    ok = approver.allowed(x)"), "gate word in the line"),
                 (rp("def lane_count(x):", "+    gh('pr', 'merge', str(x))"), "merge call"),
                 (rp("TIER_R_PATHS = (", "-    'a',", "+    'b',"), "constant, not a def"),
                 (rp("def lane_count(x):", "-TOP = 1", "+TOP = 2"), "top-level line changed"),
                 (rp("", "-    a = 1", "+    a = 2"), "no enclosing def"),
                 (rp("def lane_count(x):", "     return x", " def trust_ok(y):", "-    return 1", "+    return 2"), "a second, gated def inside the hunk"),
                 (rp("def lane_count(x):", "-    # note", "+    # token = ghp_abcdefghijklmnopqrstuvwxyz0123"), "secret in a comment"),
                 (rp("def lane_count(x):", "+    os.unlink(p)"), "delete word"),
                 (rp("def lane_count(x):", "+    run(['git', 'push', '--force', 'origin', 'main'])"), "force push"),
                 (rp("def gh(*a):", "-    x = 1", "+    x = 2"), "the gh wrapper"),
                 (rp("def parse_verdict(t):", "-    x = 1", "+    x = 2"), "verdict parsing"),
                 ("@@ -1,2 +1,2 @@\n-x = 1\n+x = 2\n", "no header")):
    assert not A.runner_scope_ok(bad), why
    assert "approval rules" in A.needs_owner(F(RUN), (), {RUN: bad}), why
assert A.runner_scope_ok(rp("def lane_count(x):", "-    # old", "+    # new"))
assert A.runner_scope_ok(rp("def start_review(x):", "-    a = 1", "+    a = 2"))        # starting a review window is no gate (parse_verdict / review_refusal are)
assert A.needs_owner(F(RUN), (), {RUN: cmt}) == ""          # a plain comment change in runner.py is harmless too
# one other approval path in the same PR keeps the owner in, whatever runner.py says
assert "approval rules" in A.needs_owner(F(RUN, "tools/runner/config.toml"), (), {RUN: safe, "tools/runner/config.toml": safe})
assert "approval rules" in A.needs_owner([{"path": RUN, "status": "removed"}], (), {RUN: safe}) or A.needs_owner([{"path": RUN, "status": "removed"}], (), {RUN: safe})

# ---- owner_cards: one short list, one plain sentence each ----
rows = [{"number": 11, "title": "Fix a typo in a note", "files": F("tools/playlog.py"), "patches": {"tools/playlog.py": cmt}, "labels": []},
        {"number": 12, "title": "Change the merge guard", "files": F("tools/runner/merge.py"), "patches": {"tools/runner/merge.py": cmt}, "labels": []},
        {"number": 13, "title": "Rotate the key code", "files": F("tools/vapid_secrets.py"), "patches": {"tools/vapid_secrets.py": code["tools/vapid_secrets.py"]}, "labels": []},
        {"number": 14, "title": "Plain tool fix", "files": F("tools/runner/watchdog.py"), "patches": {}, "labels": []},
        {"number": 15, "title": "Owner label", "files": F("tools/runner/watchdog.py"), "patches": {}, "labels": [{"name": "owner-merge"}]}]
d = OC.classify(rows)
assert [r["number"] for r in d if r["owner"]] == [12, 13, 15], d
assert [r["number"] for r in d if r["owner_before"]] == [11, 12, 13, 15], d      # without the narrower rule PR 11 would have been a card
text = OC.short_list(rows)
lines = [l for l in text.splitlines() if l.strip()]
assert len(lines) == 3 and all(l.startswith("#") for l in lines), text            # one line per card, nothing else
assert "#11" not in text and "#14" not in text
assert "חוקי האישור" in lines[0] and "סודות" in lines[1] and "תווית" in lines[2], text
assert OC.short_list([]) == "אין כרגע שינויים שמחכים לאישורך."
rep = OC.audit_table(rows)
assert "| #11 |" in rep and "| #12 |" in rep and "no (narrower rule" in rep.splitlines()[2], rep
print("ok #2781 comment-only owner rule")
