"""#5299 no merge waits for an owner OK: an owner merge card is made ONLY for money limits and keys / secrets / logins (his 22 Dec scope), everything else is the
Opus approver's. This test FAILS if a merge card is created for anything else. Run: python3 tools/runner/test_5299_no_merge_card.py"""
import os, tempfile
TMP = tempfile.mkdtemp(prefix="runs-test-"); os.environ["RUNNER_RUNS"] = TMP; os.environ["OREN_TEST"] = "1"
os.environ["OREN_HOME"] = TMP; os.environ["PRIVATE_NAMES_FILE"] = os.path.join(TMP, "none.txt"); os.environ["PRIVATE_NAMES"] = "Zzkidname"
import sys
sys.argv.append("--dry-run")
import runner as R, approver as A, merge_rules as MR, merge_ok as M, owner_q as OQ

def f(path, status="modified"): return {"path": path, "previous": "", "status": status}
WF = ".github/workflows/x.yml"
PERMS = "@@ -1 +1 @@\n-  contents: read\n+  contents: write"
KEYS = "@@ -1 +1 @@\n+  KEY: ${{ secrets.NEW_KEY }}"

# ---- what is NOT the owner's: every old owner reason that is no money limit and no key ----
NOT_HIS = [("CLAUDE.md", "modified", None), (".claude/hooks/x.sh", "modified", None), (".claude/settings.json", "modified", None),
           ("tools/runner/merge_rules.py", "modified", None), ("tools/runner/tester.py", "modified", None), ("tools/runner/runner.py", "modified", None),
           ("tools/runner/script_gate.py", "modified", None), ("tools/runner/pc_setting.py", "modified", None), ("tools/owner_run.py", "modified", None),
           ("tools/playlog.py", "modified", None), ("tools/name_guard.py", "modified", None), ("tools/runner/conflicts.py", "removed", None),
           ("tools/runner/test_2051_late_tokens.py", "modified", None), ("tools/runner/run_tokens.py", "modified", None), (WF, "modified", PERMS)]
for path, status, patch in NOT_HIS:
    files, pt = [f(path, status)], {path: patch}
    assert A.needs_owner(files, (), pt) == "", (path, A.needs_owner(files, (), pt))
    assert A.needs_owner(files, ["keep-owner"], pt) == "", ("keep-owner", path)
    assert MR.owner_reason(files, (), pt) == "", (path, MR.owner_reason(files, (), pt))

# ---- his: money limits and keys / secrets / logins; an unreadable list cannot be ruled out ----
HIS = [("tools/runner/budget.py", None), ("tools/runner/credit_cap.py", None), ("tools/vapid_secrets.py", None), ("tools/runner/login_watch.py", None),
       ("tools/runner/trust.py", None), ("tools/runner/ghauth.py", None), (WF, KEYS), (WF, None)]
for path, patch in HIS:
    assert A.needs_owner([f(path)], (), {path: patch}), path
assert A.needs_owner(None), "an unreadable file list"

# ---- the moved ones are approver-first: a review alone never merges them ----
for path, status, patch in (("CLAUDE.md", "modified", None), (".claude/settings.json", "modified", None), ("tools/runner/merge_rules.py", "modified", None),
                            ("tools/runner/script_gate.py", "modified", None), ("tools/runner/conflicts.py", "removed", None), (WF, "modified", PERMS)):
    assert A.approver_first([f(path, status)], (), {path: patch}), path
assert A.approver_first([f("oren2/talents.js")], ["keep-owner"], {}), "keep-owner: the approver, never the review alone"
assert R.tier_r_path("CLAUDE.md") and R.tier_r_path(".claude/settings.json") and R.tier_r_path("tools/runner/tester.py"), "labelled, so the approver is asked"
assert MR.standing_refusal("2030-01-01") == "", "the owner's order does not expire"

# ---- A MERGE OWNER CARD CREATED = A FAILURE ----
HEAD = "a" * 40
FILES = {"v": ([f("CLAUDE.md")], {}, "ok")}
R._approver_files_read = lambda pr, log=None: FILES["v"]
posted = []
def post(*a, **k): posted.append(a); return "https://x/1"
def ask(why=None):
    return M.ensure_item(7, [5], HEAD, "t", "VERDICT: PASS", "o/r", post=post, live=lambda: ("OPEN", HEAD), existing=[], why=why, rejected=lambda: False, answered=lambda: False)

for files in ([f(p, s) for p, s, _ in NOT_HIS if p != WF], [f("oren2/talents.js")], [f("tools/runner/conflicts.py", "removed")]):
    FILES["v"] = (files, {}, "ok")
    for why in (None, "keep-owner", M.WHY_REJECTED, R.APPROVER_WHY_HE["no answer"], R.APPROVER_WHY_HE["refused"]):
        ask(why)
        assert not posted, ("a merge owner card was created", files[0], why)
    assert M.escalate_head(7, [5], HEAD, "t", "VERDICT: PASS", "o/r", post=post, live=lambda: ("OPEN", HEAD), answered=lambda: False) == "" and not posted
    assert M.reissue("k" * 12, 7, HEAD, "t", "VERDICT: PASS", "o/r", live=lambda: ("OPEN", HEAD), rejected=lambda: False, issues=[5])[0] is None
FILES["v"] = (None, {}, "failed")
assert ask() is None and not posted, "unreadable now: no card, asked again next pass"

# ---- a money change still asks him ----
FILES["v"] = ([f("tools/runner/budget.py")], {}, "ok")
assert ask("money") and len(posted) == 1, posted

# ---- the approver decides: a REJECT of a non-money change goes back to the worker; only its OWNER-CARD line (a money limit or key inside a file) makes a card ----
FILES["v"] = ([f("tools/runner/config.toml")], {}, "ok")
CODE, H3 = "0123456789abcdef", "c" * 40
R._approver_mark(8, H3, [6]).parent.mkdir(parents=True, exist_ok=True); R._approver_mark(8, H3, [6]).write_text(CODE, encoding="utf-8")
BODY = {"v": ""}
M.pr_field = lambda pr, field: {"comments": [{"body": BODY["v"], "author": {"login": "x"}}]}
R._trusted = lambda c: True
def reject(extra): BODY["v"] = f"no.\napprover PR #8 head {H3} REJECT {CODE}\nOWNER-ONLY: yes\n{extra}"
reject("")
assert M.card_allowed(8, H3, [6]) is False
comments = []
assert M.reject_to_fix(8, H3, [6], post=lambda t: comments.append(t) or 0) is True and comments[0].startswith("VERDICT: FIX head ccccccc"), comments
R._resume_file(6, f"approver_fix_{H3[:12]}").unlink()
reject("OWNER-CARD: money-or-keys")
assert M.card_allowed(8, H3, [6]) is True
assert M.reject_to_fix(8, H3, [6], post=lambda t: 1 / 0) is False, "money: his card"
assert "OWNER-CARD: money-or-keys" in A.prompt(6, 8, H3, "o/r", CODE)

# ---- already open cards: retired (no owner answer), and the empty 'stays with owner' mark goes, so the approver is started ----
FILES["v"] = ([f("CLAUDE.md")], {}, "ok")
H4 = "d" * 40
mk = R._approver_mark(9, H4, [6]); mk.write_text("", encoding="utf-8")
card = {"key": "0" * 12, "text": M.question(9, H4, "t", "VERDICT: PASS", "o/r"), "gates": [6]}
done = []
assert M.retire_stale([card], lambda pr, repo=None: ("OPEN", H4), lambda k, t: done.append((k, t)) or True, not_owners=M.not_owners) == ["0" * 12]
assert done[0][1].startswith("retired:") and "#5299" in done[0][1] and not mk.exists(), done
FILES["v"] = ([f("tools/runner/budget.py")], {}, "ok")
assert M.retire_stale([card], lambda pr, repo=None: ("OPEN", H4), lambda k, t: done.append((k, t)) or True, not_owners=M.not_owners) == [], "a money card stays"

assert "not_owners=MO.not_owners" in (R.HERE / "owner_q.py").read_text(encoding="utf-8"), "the retire pass closes open cards"
print("ok test_5299_no_merge_card")
