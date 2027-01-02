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
assert c("tools/x.py", patch("-voice_stats = 120           # a +1", "+voice_stats = 120           # a + 1"))   # the PR 2716 shape (a trailing comment)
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
# #2781 review RED: a content line that starts with '++' / '--' is code, not a '+++'/'---' file header (GitHub's patches have no headers)
assert not c("tools/playlog.js", patch("-// a", "+// b", "+++sent;"))
assert not c("tools/playlog.js", patch("-// a", "+// b", "---retries;"))
assert not c("tools/playlog.yml", patch("-# a", "+# b", "----"))                                         # a removed YAML '---'
assert not c("tools/playlog.py", patch("-# a", "+# b", "+++x"))
for code_line in ("+++sent;", "---retries;"):      # #5299: a real code change in a money / secret-named file without secret-looking text: the approver, never the review alone
    pt = {"tools/vapid_secrets.js": patch("-// a", "+// b", code_line)}
    assert A.needs_owner(F("tools/vapid_secrets.js"), (), pt) == "" and "secrets-or-money" in A.approver_kinds(F("tools/vapid_secrets.js"), (), pt), code_line
    assert M.owner_reason(F("tools/vapid_secrets.js"), (), pt) == "" and M.approver_first_refusal(F("tools/vapid_secrets.js"), (), pt), code_line
# real file headers before the first '@@' (a git diff) are still skipped
assert c("tools/playlog.py", "--- a/tools/playlog.py\n+++ b/tools/playlog.py\n" + patch("-# a", "+# b"))
# a comment that smuggles a secret is not harmless
for s in ("# token = ghp_abcdefghijklmnopqrstuvwxyz0123456789", "# -----BEGIN PRIVATE KEY-----", "# key AKIAABCDEFGHIJKLMNOP",
          "# password: hunter2hunter2", "# " + "a1b2c3d4" * 5, "# sk-ant-abcdefghijklmnop"):
    assert not c("tools/playlog.py", patch("-# old", "+" + s)), s

# ---- needs_owner(): #5299: a money / secret file name alone is the approver's; the owner only for secret-looking added text ----
cm = {"tools/vapid_secrets.py": patch("-# a", "+# b"), "tools/playlog.py": patch("-x = 1  # a", "+x = 1  # ab"),
      "tools/runner/api_credit.py": patch("-a = 1  # x", "+a = 1  # y"), "tools/runner/slack_io.py": patch("-# a", "+# b"),
      "tools/runner/three_repos.py": patch("-# a", "+# b")}
for p in cm:
    for pt in (None, {}, {p: None}):                           # no patch read: never the review alone (#5299: the approver)
        assert A.needs_owner(F(p), (), pt) == "" and A.approver_first(F(p), (), pt) != "", (p, pt)
    assert A.needs_owner(F(p), (), cm) == "" and (A.approver_first(F(p), (), cm) == "" or "slack_io" in p), (p, A.needs_owner(F(p), (), cm))     # slack_io: kind slack-notify (#3049)
    assert M.owner_reason(F(p), (), cm) == "", p               # the no-card merge rule agrees
# the game tests' time budget is no money, whatever the change; other 'budget' files still go to the approver to judge
money = lambda p: "secrets-or-money" in A.approver_kinds(F(p)) and A.needs_owner(F(p)) == ""
assert A.needs_owner(F("oren2/tests/budget.txt", "oren2/tests/budget.test.sh")) == "" and A.needs_owner(F("oren2/tests/budget.txt"), (), None, narrow=False)
assert not money("oren2/tests/budget.txt") and not money("tools/runner/d1_budget.json") and A.needs_owner(F("tools/runner/d1_budget.json"), (), None, narrow=False) and money("tools/runner/d1_budget2.json"), "#4921: only the exact D1 budget file is safe (narrow)"
assert money("tools/runner/api_credit.py") and money("oren2/tests/budget_x/api_credit.py")
# a real code change in the same files still waits for the owner or the approver
code = {"tools/vapid_secrets.py": patch("-    return a", "+    return b"), "tools/playlog.py": patch("+x = 2"), "tools/runner/api_credit.py": patch("-a = 1", "+a = 2"),
        "tools/runner/slack_io.py": patch("+import os"), "tools/runner/three_repos.py": patch("+x = 1")}
for p in code: assert A.needs_owner(F(p), (), code) or A.approver_first(F(p), (), code), p      # #3295: the owner (money / secrets) or the approver (privacy, areas)
assert A.approver_first(F("tools/playlog.py"), (), code) == "privacy"
# a rename, a deletion or an added file is never exempt, even with a comment-only patch
for st in ("renamed", "removed", "added"):
    f = [{"path": "tools/vapid_secrets.py", "previous": "tools/old.py" if st == "renamed" else "", "status": st}]
    assert A.needs_owner(f, (), cm) == "" and A.approver_first(f, (), cm), st      # #5299
assert "approval rules" in A.needs_owner([{"path": "tools/x.py", "previous": "tools/runner/trust.py", "status": "renamed"}], (), {"tools/x.py": patch("-# a", "+# b")})
_mv = [{"path": "tools/x.py", "previous": "tools/runner/merge_ok.py", "status": "renamed"}]
assert A.needs_owner(_mv, (), {"tools/x.py": patch("-# a", "+# b")}) == "" and A.approver_first(_mv, (), {"tools/x.py": patch("-# a", "+# b")}) == "merge-system"      # #4806: the approver
# the fixed list (approval rules, hooks, settings) is NEVER exempt, comment or not
cmt = patch("-# a", "+# b")
for p in ("tools/runner/trust.py", "tools/runner/ghauth.py", ".claude/hooks/x.py"):
    assert "approval rules" in A.needs_owner(F(p), (), {p: cmt}), p
_title = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "CLAUDE.md"), encoding="utf-8").readline().rstrip("\n")
_doc = {"CLAUDE.md": "@@ -1 +1 @@\n-" + _title + "\n+" + _title + " (games)\n"}      # #5710: a change outside the owner's sections, at a provable place
assert A.needs_owner(F("CLAUDE.md"), (), _doc) == "" and A.approver_first(F("CLAUDE.md"), (), _doc)      # #5299: the approver
assert A.needs_owner(F("CLAUDE.md"), (), {"CLAUDE.md": cmt})      # #5710: a change whose place cannot be proven
for p in ("tools/runner/runner.py", "tools/runner/config.toml", "tools/split/guards.py", "tools/runner/merge_rules.py", "tools/runner/tester.py"):      # #4806, #5299: a comment-only change needs no approver either
    assert A.needs_owner(F(p), (), {p: cmt}) == "" and A.approver_first(F(p), (), {p: cmt}) == "", p
assert M.owner_reason(F(".claude/settings.json"), (), {".claude/settings.json": cmt})
kept = ({"tools/runner/vapid_secrets.py": cmt}, [{"name": "keep-owner"}])
assert A.needs_owner(F("tools/runner/vapid_secrets.py"), kept[1], kept[0]) == "" and "owner-label" in A.approver_kinds(F("tools/runner/vapid_secrets.py"), kept[1], kept[0])
# a mixed PR: one exempt file + one real owner file -> owner
assert A.needs_owner(F("tools/runner/vapid_secrets.py", "tools/runner/trust.py"), (), {"tools/runner/vapid_secrets.py": cmt, "tools/runner/trust.py": cmt})
assert A.needs_owner(F("tools/playlog.py", "tools/vapid_secrets.py"), (), {"tools/playlog.py": cmt, "tools/vapid_secrets.py": patch('+API_TOKEN = "example123"')})
# workflows: secrets, permissions, merge calls and an unreadable patch go to the approver (kind workflow), never the review alone (#5299, the row moved here from #5311)
wf = ".github/workflows/deploy.yml"
for wp in (patch("+      KEY: ${{ secrets.NEW_KEY }}"), patch("+permissions: write-all"), patch("+      run: gh pr merge 5"), None):
    assert A.needs_owner(F(wf), (), {wf: wp}) == "" and "workflow" in A.approver_kinds(F(wf), (), {wf: wp}) and M.approver_first_refusal(F(wf), (), {wf: wp}), wp
# the secrets-named WORKFLOW file with a comment-only patch: the patch is the same rule as before (workflow_sensitive decides, not the name)
assert A.needs_owner(F(".github/workflows/secret-scan.yml"), (), {".github/workflows/secret-scan.yml": cmt}) == ""

# ---- #2781 review bypasses: every one is a real code change and must reach the owner ----
# (a) moved / reordered code (the same lines removed and added, not in one block)
assert not c("tools/playlog.py", patch("-    scrub(d)", "     send(d)", "+    scrub(d)"))                      # moved below a context line
assert not c("tools/playlog.py", patch("-    scrub(d)", "-    send(d)", "+    send(d)", "+    scrub(d)"))         # reordered in one block
assert not c("tools/playlog.py", "@@ -1,2 +1,2 @@\n-    scrub(d)\n x\n@@ -9,2 +9,2 @@\n+    scrub(d)\n")           # moved across hunks
assert c("tools/playlog.py", patch("-    a(d)  # one", "-# note", "+# note2", "+    a(d)  # two"))                  # same block, same order: fine
assert A.approver_first(F("tools/playlog.py"), (), {"tools/playlog.py": patch("-    scrub(d)", "     send(d)", "+    scrub(d)")}) == "privacy"      # #3295: a real code change: the approver
# (b) a '/* */' line with code around the comment
assert not c("tools/a.js", patch("-x = 1", "+/* a */ sendToServer(x); // */"))
assert not c("tools/a.js", patch("-// a", "+/* a */ f(); /* b */"))
assert c("tools/a.js", patch("-/* a */", "+/* b */"))
# (c) an inline '#' in .ini / .cfg / .txt is part of the value
for f in ("tools/a.ini", "tools/a.cfg", "tools/a.txt"):
    assert not c(f, patch("-password = abc  #x", "+password = abc  #yz")), f
    assert c(f, patch("-# a", "+# b")), f                                    # a full-line comment is still fine
assert c("tools/a.py", patch("-x = 1  # a", "+x = 1  # b")) and c("tools/a.yml", patch("-a: 1  # a", "+a: 1  # b"))
# (d) merge.py: no function-scope narrowing; #4806: edits of effective_labels / tier_of / parse_verdict go to the Opus approver (kind merge-system), never the review alone (#5713: the gate moved here from runner.py)
RUN = "tools/runner/merge.py"
for head, ch in (("def effective_labels(d, issue_labels, log=None):", ("-    labels = list(d.get(\"labels\") or [])", "+    labels = []")),
                 ("def tier_of(x):", ("-    return 2", "+    return 1")), ("def parse_verdict(x):", ("-    if kind in ('pass', 'notes'):", "+    if kind in ('pass', 'notes', 'purple'):")),
                 ("def sos_text(x):", ("-    return 1", "+    return 2"))):
    pt = "@@ -10,6 +10,6 @@ " + head + "\n" + "\n".join(ch) + "\n"
    assert A.needs_owner(F(RUN), (), {RUN: pt}) == "" and A.approver_first(F(RUN), (), {RUN: pt}) == "merge-system", head
    assert M.owner_reason(F(RUN), (), {RUN: pt}) == "" and M.approver_first_refusal(F(RUN), (), {RUN: pt}), head
assert not hasattr(A, "runner_scope_ok")
assert A.approver_first(F("tools/runner/merge_ok.py"), (), {}) == "merge-system"      # #4806: unreadable patches: the approver
assert "who counts as the owner" in A.needs_owner(F("tools/runner/merge_ok.py", "tools/runner/config.toml"), (), {})      # #5299: config.toml with no patch: owner_login cannot be ruled out

# ---- owner_cards: one short list, one plain sentence each ----
rows = [{"number": 11, "title": "Fix a typo in a note", "files": F("tools/runner/api_credit.py"), "patches": {"tools/runner/api_credit.py": cmt}, "labels": []},
        {"number": 12, "title": "Change the merge guard", "files": F("tools/runner/trust.py"), "patches": {"tools/runner/trust.py": cmt}, "labels": []},
        {"number": 13, "title": "Rotate the key code", "files": F("tools/vapid_secrets.py"), "patches": {"tools/vapid_secrets.py": patch('+API_TOKEN = "example123"')}, "labels": []},
        {"number": 14, "title": "Plain tool fix", "files": F("tools/runner/watchdog.py"), "patches": {}, "labels": []},
        {"number": 15, "title": "Owner label", "files": F("tools/runner/watchdog.py"), "patches": {}, "labels": [{"name": "owner-merge"}]}]
d = OC.classify(rows)
assert [r["number"] for r in d if r["owner"]] == [12, 13], d      # #5299: PR 15 carries only the owner-merge label: not his
assert [r["number"] for r in d if r["owner_before"]] == [11, 12, 13], d      # without the narrower rule PR 11 would have been a card
text = OC.short_list(rows)
lines = [l for l in text.splitlines() if l.strip()]
assert len(lines) == 2 and all(l.startswith("#") for l in lines), text            # one line per card, nothing else
assert "#11" not in text and "#14" not in text and "#15" not in text
assert "חוקי האישור" in lines[0] and "סודות" in lines[1], text
assert OC.short_list([]) == "אין כרגע שינויים שמחכים לאישורך."
rep = OC.audit_table(rows)
assert "| #11 |" in rep and "| #12 |" in rep and "no (narrower rule" in rep.splitlines()[2], rep
# the list is where the owner looks: the owner-round skill calls it, and `list` prints exactly short_list of the open PRs
import io, contextlib
skill = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".claude", "skills", "owner-round", "SKILL.md"), encoding="utf-8").read()
assert "tools/runner/owner_cards.py list" in skill
OC._rows = lambda days=None, state="open": rows
buf = io.StringIO()
with contextlib.redirect_stdout(buf): assert OC.main(["list"]) == 0
assert buf.getvalue().strip() == text.strip(), buf.getvalue()
with contextlib.redirect_stdout(buf): assert OC.main(["audit", "7"]) == 0
print("ok #2781 comment-only owner rule")
