"""#5299 no merge waits for an owner OK. An owner merge card is made ONLY for his fixed list (24 Dec: the command guard and hooks, Claude settings and permission files, who counts
as the owner, the gates that let agents run scripts) and for a change that really touches a secret or a paid limit (judged by the change, not by the file name). Everything else is the
Opus approver's. This test FAILS if a merge card is created for anything else. Run: python3 tools/runner/test_5299_no_merge_card.py"""
import os, tempfile
TMP = tempfile.mkdtemp(prefix="runs-test-"); os.environ["RUNNER_RUNS"] = TMP; os.environ["OREN_TEST"] = "1"
os.environ["OREN_HOME"] = TMP; os.environ["PRIVATE_NAMES_FILE"] = os.path.join(TMP, "none.txt"); os.environ["PRIVATE_NAMES"] = "Zzkidname"
import sys
sys.argv.append("--dry-run")
import runner as R, approver as A, merge_rules as MR, merge_ok as M, severity

def f(path, status="modified", previous=""): return {"path": path, "previous": previous, "status": status}
def patch(*lines): return "@@ -1,3 +1,3 @@\n" + "\n".join(lines) + "\n"
CODE_PATCH = patch("-x = 1", "+x = 2")
WF = ".github/workflows/x.yml"

# ---- HIS: every item of the fixed list, one row each ----
HIS = (".claude/hooks/guard.py", ".claude/hooks/tokens_gate.py", ".githooks/pre-push",                                # the command guard and hooks
       ".claude/settings.json", ".claude/settings.local.json", ".claude/permissions/x.json",       # Claude settings and permission files
       "tools/runner/trust.py", "tools/runner/ghauth.py", "tools/runner/manager_answer.py",                                          # who counts as the owner
       "tools/runner/script_gate.py", "tools/runner/wording_gate.py", "tools/runner/pc_setting.py", "tools/owner_run.py",      # the gates that let agents run scripts
       "tools/runner/owner_apply.py", "tools/runner/owner_apply_allow.json")
for path in HIS:
    for st, pt in (("modified", CODE_PATCH), ("removed", None)):
        files = [f(path, st)]
        assert A.needs_owner(files, (), {path: pt}), (path, st)
        assert MR.owner_reason(files, (), {path: pt}), (path, st)
    assert A.needs_owner([f("tools/runner/x.py", "renamed", path)], (), {}), ("renamed away", path)
    assert R.tier_r_path(path), ("labelled, so the card path runs", path)
for path in ("tools/runner/config.toml", "tools/split/game_runner_config.toml"):                    # who counts as the owner, inside a config file
    for line in ('+owner_login = "someone"', '-bot_logins = ["a"]', '+trust_since = "2099-01-01T00:00:00Z"'):
        assert A.needs_owner([f(path)], (), {path: patch(line)}), (path, line)
    assert A.needs_owner([f(path)], (), {}), ("unreadable patch of the trust config", path)

# ---- NOT his: merge and approval machinery, instruction files, privacy, deletes, workflows, money / secret words in a NAME ----
NOT_HIS = [("CLAUDE.md", "modified", CODE_PATCH), ("CLAUDE.md", "modified", patch("+- Agents never change a permission.")), ("FLOW.md", "modified", CODE_PATCH),
           ("tools/runner/merge_rules.py", "modified", CODE_PATCH), ("tools/runner/tester.py", "modified", CODE_PATCH), ("tools/runner/approver.py", "modified", CODE_PATCH),
           ("tools/runner/runner.py", "modified", CODE_PATCH), ("tools/runner/config.toml", "modified", CODE_PATCH), ("tools/runner/ci_gate.py", "modified", CODE_PATCH),
           ("tools/playlog.py", "modified", CODE_PATCH), ("tools/runner/conflicts.py", "removed", None),
           ("tools/runner/run_tokens.py", "modified", CODE_PATCH), ("tools/runner/budget.py", "modified", CODE_PATCH), ("tools/runner/login_watch.py", "modified", CODE_PATCH),
           (WF, "modified", patch("-  contents: read", "+  contents: write")), (WF, "modified", patch("+      KEY: ${{ secrets.NEW_KEY }}")), (WF, "modified", patch("+      run: gh pr " + "merge 5"))]
for path, status, pt in NOT_HIS:
    files, pts = [f(path, status)], {path: pt}
    for labels in ((), [{"name": "keep-owner"}], [{"name": "owner-merge"}]):
        assert A.needs_owner(files, labels, pts) == "", (path, labels, A.needs_owner(files, labels, pts))
    assert MR.owner_reason(files, (), pts) == "", (path, MR.owner_reason(files, (), pts))
# the sensitive ones are approver-first: a review alone never merges them
for path, status, pt in (("CLAUDE.md", "modified", CODE_PATCH), ("tools/runner/merge_rules.py", "modified", CODE_PATCH), ("tools/runner/tester.py", "modified", CODE_PATCH),
                         ("tools/runner/conflicts.py", "removed", None), ("tools/runner/budget.py", "modified", CODE_PATCH), (WF, "modified", patch("+permissions: write-all"))):
    assert A.approver_first([f(path, status)], (), {path: pt}), path
    assert R.tier_r_path(path) or status == "removed", ("labelled, so the approver is asked", path)
# only a money / secret word in the name: no owner, the approver's kind says what to judge
assert A.approver_first([f("tools/runner/budget.py")], (), {"tools/runner/budget.py": CODE_PATCH}) == "secrets-or-money"
assert "OWNER-CARD: secret-or-money" in A.KIND_RULES["secrets-or-money"]
# the scan for secret-looking text stays
assert A.needs_owner([f("tools/runner/login_watch.py")], (), {"tools/runner/login_watch.py": patch('+password = "hunter2hunter2"')})
# unreadable file list: the fixed list cannot be ruled out
assert A.needs_owner(None) and A.needs_owner([])

# ---- A MERGE OWNER CARD CREATED = A FAILURE ----
HEAD = "a" * 40
FILES = {"v": ([f("CLAUDE.md")], {}, "ok")}
R._approver_files_read = lambda pr, log=None: FILES["v"]
R.ISSUE_LABELS = lambda n, log=None: []      # #6529: no task gate here (test_6529_task_gate_card.py has the gated ones)
posted = []
def post(*a, **k): posted.append(a); return "https://x/1"
def ask(why=None):
    return M.ensure_item(7, [5], HEAD, "t", "VERDICT: PASS", "o/r", post=post, live=lambda: ("OPEN", HEAD), existing=[], why=why, rejected=lambda: False, answered=lambda: False)

for path, status, pt in NOT_HIS:
    FILES["v"] = ([f(path, status)], {path: pt}, "ok")
    for why in (None, "keep-owner", M.WHY_REJECTED, R.APPROVER_WHY_HE["no answer"], R.APPROVER_WHY_HE["refused"]):
        ask(why)
        assert not posted, ("a merge owner card was created", path, why)
    assert not M.escalate_head(7, [5], HEAD, "t", "VERDICT: PASS", "o/r", post=post, live=lambda: ("OPEN", HEAD), answered=lambda: False) and not posted, path
    assert M.reissue("k" * 12, 7, HEAD, "t", "VERDICT: PASS", "o/r", live=lambda: ("OPEN", HEAD), rejected=lambda: False, issues=[5])[0] is None, path
FILES["v"] = (None, {}, "failed")
assert ask() is None and not posted, "unreadable now: no card, asked again next pass"

# ---- a fixed-list change still asks him ----
FILES["v"] = ([f(".claude/settings.json")], {}, "ok")
assert M.card_allowed(7, HEAD, [5]) is True

# ---- the approver decides: its REJECT goes back to the worker; only its OWNER-CARD line (a real secret or paid limit) makes a card ----
FILES["v"] = ([f("tools/runner/budget.py")], {"tools/runner/budget.py": CODE_PATCH}, "ok")
CODE, H3 = "cafe456789abcdef", "c" * 40
R._approver_mark(8, H3, [6]).parent.mkdir(parents=True, exist_ok=True); R._approver_mark(8, H3, [6]).write_text(CODE, encoding="utf-8")
BODY = {"v": ""}
M.pr_field = lambda pr, field: {"comments": [{"body": BODY["v"], "author": {"login": "x"}}]}
R._pr_comments = lambda pr: M.pr_field(pr, "comments")["comments"]
R._trusted = lambda c: True
def reject(extra): BODY["v"] = f"no.\napprover PR #8 head {H3} REJECT {CODE}\nOWNER-ONLY: yes\n{extra}"
reject("")
assert M.card_allowed(8, H3, [6]) is False
comments = []
assert M.reject_to_fix(8, H3, [6], post=lambda t: comments.append(t) or 0) is True and comments[0].startswith("VERDICT: FIX head ccccccc"), comments
R._resume_file(6, f"approver_fix_{H3[:12]}").unlink()
reject("OWNER-CARD: secret-or-money")
assert M.card_allowed(8, H3, [6]) is True
assert M.reject_to_fix(8, H3, [6], post=lambda t: 1 / 0) is False, "money: his card"
assert "OWNER-CARD: secret-or-money" in severity.APPROVER_RULES

# ---- a silent approver: started once more, then no card; asked again APPROVER_AGAIN_H hours after the second silent run ----
FILES["v"] = ([f("CLAUDE.md")], {}, "ok")
H5, asked, D = "e" * 40, [], {"labels": [], "title": "t"}
def fake_ask(pr, sha, issues, d, log=None):
    asked.append(sha); R._approver_mark(pr, sha, issues).write_text(CODE, encoding="utf-8")
R.APPROVER_ASK, R.APPROVER_STUCK = fake_ask, lambda pr, sha, issues: "no answer" if R._approver_mark(pr, sha, issues).exists() else ""
R._pr_comments = lambda pr, log=None: []
def step(): return R.approver_first_stuck(10, H5, [6], D)
assert step() == "" and len(asked) == 2, ("the one retry", asked)
assert step() == "no answer" and step() == "no answer" and len(asked) == 2, ("twice silent: waits", asked)
assert not ask(R.APPROVER_WHY_HE["no answer"]) and not posted, "a silent approver is no card"
old = R.time.time() - R.APPROVER_AGAIN_H * 3600 - 60
os.utime(R._approver_alarmed_file(10, H5, [6]), (old, old))
assert step() == "" and len(asked) >= 3 and not posted, ("asked again after 6 h, no card", asked)
assert R.APPROVER_AGAIN_H == 6

# ---- a verdict that arrives after the second silence stands: the 6 h step erases nothing (its code is what makes the verdict count) ----
H6, late = "f" * 40, {"v": []}
R._pr_comments = lambda pr, log=None: late["v"]
M.pr_field = lambda pr, field: {"comments": late["v"]}
def silent_twice():
    for mark in (R._approver_mark(11, H6, [6]), R._approver_retry_file(11, H6, [6]), R._approver_alarmed_file(11, H6, [6])):
        mark.write_text(CODE, encoding="utf-8"); os.utime(mark, (old, old))
def verdict(word, extra=""): return [{"body": f"x.\napprover PR #11 head {H6} {word} {CODE}\n{extra}", "author": {"login": "x"}}]
silent_twice(); late["v"] = verdict("REJECT", "OWNER-ONLY: yes\nOWNER-CARD: secret-or-money")
assert M.card_allowed(11, H6, [6]) is True
assert R.approver_again(11, H6, [6]) is False and R._approver_code(11, H6, [6]) == CODE, "a late REJECT is kept"
assert M.card_allowed(11, H6, [6]) is True and M.not_owners(11, H6, [6]) is False, "his open card stays"
late["v"] = None
assert R.approver_again(11, H6, [6]) is False and R._approver_code(11, H6, [6]) == CODE, "unreadable comments clear nothing"
late["v"] = []
assert R.approver_again(11, H6, [6]) is True and not R._approver_code(11, H6, [6]), "still no verdict: asked again"
# a late APPROVE ends the hold; without one it stays
R.MERGE_OK, R.MERGE_OK_POST, M.refused_gate = lambda *a: "closed", lambda *a, **k: None, lambda *a: False
def held(): R.merge_ok_hold(6, R.MergeOkWaiting("x", pr=11, sha=H6, issues=[6], owner=True)); return R.held_merge_ok(6, {"sha": H6})
R._approver_mark(11, H6, [6]).write_text(CODE, encoding="utf-8")
assert held() is True
late["v"] = verdict("APPROVE")
M.changed_after_no = lambda *a, **k: False
assert held() is False, "a late APPROVE: the merge step goes on"

# ---- no owner label, review not Opus, and the approver start fails: no card, no owner wait, the start is tried again on the next pass ----
H7, tries, late["v"] = "1" * 40, [], []
R.APPROVER_ASK = lambda pr, sha, issues, d, log=None: tries.append(sha) and False
R.APPROVER_STUCK, R.REVIEW_OK = R._approver_stuck, lambda pr, sha: False
def unlabelled():
    try: R.model_gate_wait(12, H7, D, [6])
    except R.MergeOkWaiting as e: R.merge_ok_hold(6, e); return e
    raise SystemExit("must wait")
def free(): return R.held_merge_ok(6, {"sha": H7}) is False
FILES["v"] = ([f("tools/x.py")], {"tools/x.py": CODE_PATCH}, "ok")
for want in (1, 2):
    e = unlabelled()
    assert e.model and not e.owner and len(tries) == want and free(), (want, tries)
mk7 = R._approver_mark(12, H7, [6]); mk7.write_text(CODE, encoding="utf-8"); os.utime(mk7, (old, old))      # a marker with no start on record
e = unlabelled(); assert e.model and not e.owner and not mk7.exists() and free(), "its marker goes, so the next pass can start"
mk7.write_text("", encoding="utf-8")                                                                       # an old 'stays with the owner' mark
e = unlabelled(); assert e.model and not mk7.exists() and free()
FILES["v"] = (None, {}, "failed"); e = unlabelled(); assert e.model and not e.owner and free(), "unreadable now: tried again, not his"
FILES["v"] = ([f(".claude/settings.json")], {}, "ok"); e = unlabelled(); assert e.owner and not e.model, "a fixed-list change is still his"

# ---- already open cards: retired (no owner answer), and the empty 'stays with owner' mark goes, so the approver is started ----
FILES["v"] = ([f("CLAUDE.md")], {}, "ok")
H4 = "d" * 40
mk = R._approver_mark(9, H4, [6]); mk.write_text("", encoding="utf-8")
card = {"key": "0" * 12, "text": M.question(9, H4, "t", "VERDICT: PASS", R.cur_repo()), "gates": [6]}
done = []
def retire(): return M.retire_stale([card], lambda pr, repo=None: ("OPEN", H4), lambda k, t: done.append((k, t)) or True, not_owners=M.not_owners)
assert retire() == ["0" * 12]
assert done[0][1].startswith("retired:") and "#5299" in done[0][1] and not mk.exists(), done
FILES["v"] = ([f(".claude/hooks/guard.py")], {}, "ok")
assert retire() == [], "a fixed-list card stays"
assert "not_owners=MO.not_owners" in (R.HERE / "owner_q.py").read_text(encoding="utf-8"), "the retire pass closes open cards"
print("ok test_5299_no_merge_card")
