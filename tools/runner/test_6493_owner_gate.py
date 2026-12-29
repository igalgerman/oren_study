"""#6493 a change that is the owner's never merges without his recorded answer on the card of its head: also with no label and no card, and never through his standing chat approval.
The real merge guard, merge_ok and owner_q run here; only the reads of GitHub are fakes. Run: python3 tools/runner/test_6493_owner_gate.py"""
import os, tempfile
TMP = tempfile.mkdtemp(prefix="runs-test-"); os.environ["RUNNER_RUNS"] = TMP; os.environ["OREN_TEST"] = "1"
import json, re, sys
from pathlib import Path
sys.argv.append("--dry-run")
import fakegh, trust
_login = trust.login      # fixtures: an answer record comes from the App bot, everything else from the owner's login
trust.login = lambda c: _login(c) or (("oren-study-bot" if "owner-answer:" in (c.get("body") or "") else "igalgerman") if isinstance(c, dict) else "")
import runner as R, owner_q as OQ, merge_ok as M, approver as A

H1, REPO = "a" * 40, "o/r"
OQ.CHAT_STATE = Path(TMP) / "qwin_chat.json"; OQ.STANDING_STATE = Path(TMP) / "qwin_standing.json"
CODE = "@@ -1,3 +1,3 @@\n-x = 1\n+x = 2\n"
def row(path, status="modified", previous=""): return {"path": path, "previous": previous, "status": status}

FILES, PR, QCS, ICS, COMMENTS, CARDS = {}, {}, [], [], [], []
def setup(rows, patches=None, labels=(), pr=7):
    """An open PR of issue #5 with these files, a review PASS and green checks, no card and no answer."""
    for box in (QCS, ICS, COMMENTS, CARDS): box.clear()
    FILES["v"] = (rows, patches if patches is not None else {r["path"]: CODE for r in rows or []}, "ok" if rows is not None else "failed")
    PR.clear(); PR.update(number=pr, labels=[{"name": x} for x in labels], body="Fixes #5", title="t", headRefOid=H1, isDraft=False, headRefName="lane/5", comments=COMMENTS, baseRefName="main", state="OPEN",
                          files=[{"path": r["path"]} for r in rows or []])
    for f in (OQ.CHAT_STATE, OQ.STANDING_STATE): f.unlink(missing_ok=True)
def card(head=H1, pr=7):
    text = M.question(pr, head, "t", "PASS", REPO); key = OQ.key_of("#5", text)
    QCS.append({"body": OQ.body(key, "#5", text, gates=(5,)), "author": {"login": "igalgerman"}, "createdAt": "2030-01-01T00:00:00Z"}); return key
def answer(key, text, at="2030-01-01T10:20:00Z"): ICS.append({"body": OQ.answer_body(key, text), "author": {"login": "oren-study-bot"}, "createdAt": at})
def stand(*issues): OQ.STANDING_STATE.write_text(json.dumps([{"issues": list(issues), "quote": "private words of his", "at": "2030-01-01T09:00:00Z"}]), encoding="utf-8")

def fake_gh(*a, **k):
    if reply := fakegh.main_ci_reply(a): return reply
    if a[:2] == ("pr", "view"): return 0, json.dumps({x: PR.get(x) for x in a[a.index("--json") + 1].split(",")})
    if a[:2] == ("pr", "comment"): COMMENTS.append({"body": a[a.index("--body") + 1], "author": {"login": "igalgerman"}}); return 0, ""
    if a[:2] == ("issue", "view"): return 0, json.dumps({"labels": []})
    return 0, ""
R.gh = fake_gh
R._approver_files_read = lambda pr, log=None: FILES["v"]
R.REVIEW_OK = lambda *a, **k: True                # an Opus PASS on this head: the review is not the question here
R.AUTO_OK = lambda *a, **k: True                  # the worst case: every other way to merge says yes
R.APPROVER_OK = lambda *a, **k: True
R.MERGE_OK_POST = lambda pr, sha, issues, title="", log=None, why=None: CARDS.append((pr, sha, tuple(issues)))
OQ.gate_read = lambda n, **k: (list(ICS), list(QCS))
M.auto_carry_live = lambda *a, **k: None
TIER_R = R.tier_r_files

# ---- 1. one source: every file of his fixed list is refused without his recorded answer, also with no label and when the label list does not know the file; the card is made then ----
HIS = (".claude/hooks/guard.py", ".claude/hooks/tokens_gate.py", ".githooks/pre-push", ".claude/settings.json", ".claude/settings.local.json", ".claude/permissions/x.json",
       "tools/runner/trust.py", "tools/runner/ghauth.py", "tools/runner/script_gate.py", "tools/runner/wording_gate.py", "tools/runner/pc_setting.py", "tools/owner_run.py",
       "tools/runner/owner_apply.py", "tools/runner/owner_apply_allow.json")
CASES = [(p, [row(p)], None) for p in HIS]
CASES += [(f"{p} renamed away", [row("tools/x.py", "renamed", p)], None) for p in HIS]
CASES += [("the owner's login in the config", [row("tools/runner/config.toml")], {"tools/runner/config.toml": '@@ -1 +1 @@\n+owner_login = "x"\n'}),
          ("a real secret in a file named so", [row("tools/runner/login_watch.py")], {"tools/runner/login_watch.py": '@@ -1 +1 @@\n+password = "hunter2hunter2"\n'})]
for knows in (True, False):                       # False = the label list does not know the file (#6439)
    R.tier_r_files = TIER_R if knows else lambda files, patches=None: False
    for name, rows, patches in CASES:
        setup(rows, patches)
        why = R.merge_block(7)
        assert why and "owner" in why and not R.unreadable_gate(why), (name, knows, why)
        assert CARDS == [(7, H1, (5,))], (name, knows, "the card is made at the refusal", CARDS)
        st, _head, _why = R.pr_owner_gate(5, 7)
        assert st == "closed" and len(CARDS) == 1, (name, knows, "the gate query says the same and makes no card", st)
        k = card(); assert R.merge_block(7), (name, "an unanswered card")
        answer(k, M.OK); assert R.merge_block(7) == "" and R.pr_owner_gate(5, 7)[0] == "open", (name, knows, "his yes on this head's card", R.merge_block(7))
        ICS.clear(); answer(k, M.LATER); assert R.merge_block(7), (name, "his 'not now'")
R.tier_r_files = TIER_R
for p in HIS: assert R.tier_r_files([row(p)], {p: CODE}) and R.tier_r_files([{"path": p}]), ("the label list knows it too", p)
# the merge wait uses the same source: no label, a file the label list does not know -> his card, never a merge
R.tier_r_files = lambda files, patches=None: False
setup([row(".githooks/pre-push")])
try: R._merge_ok_wait(7, H1); raise SystemExit("must wait for the owner")
except R.MergeOkWaiting: pass
R.tier_r_files = TIER_R
# the sweep on a GitHub runner refuses too and makes no card (it cannot read the review log)
setup([row(".githooks/pre-push")]); assert R.merge_block(7, no_log=True) and not CARDS
# a failed file read is retried, never a merge and never a card
setup(None); assert R.unreadable_gate(R.merge_block(7)) and not CARDS, R.merge_block(7)
# no more kinds than today: the approver's changes and plain code still merge without him
for p in ("CLAUDE.md", "tools/runner/merge.py", "tools/runner/x.py", "oren2/talents.js"):
    setup([row(p)]); assert R.merge_block(7) == "" and not CARDS, (p, R.merge_block(7))
print("ok 1: one source")

print("ok test_6493_owner_gate")
