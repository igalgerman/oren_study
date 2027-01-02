"""#6849: the runner reads the owner gate and the day start limit before it starts a step. A refused start is written once and tried again only when the
gate, the limit or the PR head changes; a closed gate is raised once by the owner-question route. No gate is weakened.
The real runner, owner_q and starts run; only the GitHub reads and the question post are fakes. Run: python3 tools/runner/test_6849_start_wait.py"""
import os, tempfile
TMP = tempfile.mkdtemp(prefix="runs-test-"); os.environ["RUNNER_RUNS"] = TMP; os.environ["OREN_TEST"] = "1"
import json, sys
from pathlib import Path
sys.argv.append("--dry-run")
import fakegh, trust
_login = trust.login
trust.login = lambda c: _login(c) or (("oren-study-bot" if "owner-answer:" in (c.get("body") or "") else "igalgerman") if isinstance(c, dict) else "")
import runner as R, owner_q as OQ, merge_ok as M, starts

OQ.CHAT_STATE = Path(TMP) / "qwin_chat.json"; OQ.STANDING_STATE = Path(TMP) / "qwin_standing.json"
H1, H2 = "a" * 40, "b" * 40
QCS, ICS, POSTS, LOG, TOLD, LABELS, READS = [], [], [], [], [], [], []
BODY = {"v": "Fixes #5\nRefs #9"}
OQ.gate_read = lambda n, **k: (READS.append(n), (list(ICS), list(QCS)))[1]
def post(window, question, tail="", gates=(), **k): POSTS.append((window, question, tuple(gates))); return "url"
OQ.post = post
def fake_gh(*a, **k):
    if a[:2] == ("pr", "view"): return 0, json.dumps({"body": BODY["v"], "headRefOid": H1})
    return 0, ""
R.gh = fake_gh
R.log_line = LOG.append
R.tell_orchestrator = TOLD.append
R.set_labels = lambda n, add=(), remove=(): LABELS.append((n, list(add))) or True

def card(n=9, text="May it go on? Options: 1) yes 2) no"):
    key = OQ.key_of(f"#{n}", text)
    QCS.append({"body": OQ.body(key, f"#{n}", text, gates=(n,)), "author": {"login": "igalgerman"}, "createdAt": "2030-01-01T00:00:00Z"}); return key
def answer(key, text): ICS.append({"body": OQ.answer_body(key, text), "author": {"login": "oren-study-bot"}, "createdAt": "2030-01-01T10:00:00Z"})
def retire(key): QCS.append({"body": f"ANSWERED owner-q:{key} retired: PR is closed", "author": {"login": "oren-study-bot"}, "createdAt": "2030-01-01T11:00:00Z"})
AOK = [False]; R.APPROVER_OK = lambda pr, head, d: AOK[0]
INFO = {"pr": 7, "sha": H1, "verdict": "VERDICT: PASS", "ci_red": [], "mergeable": "MERGEABLE"}
look = lambda n: dict(INFO)
R.resume_lookup = look
def clear():
    for box in (QCS, ICS, POSTS, LOG, TOLD, LABELS, READS): box.clear()
    INFO.update(pr=7, sha=H1)
    for f in Path(TMP).rglob("*"):
        if f.is_file(): f.unlink()

# ---- 1. a closed task gate: the merge step does not start, the wait is written once ----
clear(); key = card()
assert R.resume_of(dict(INFO))[0] == "merge"
assert "#9" in R.start_blocked(5, look), "closed gate of #9 refuses the merge step"
assert R.start_blocked(5, look) and R.start_blocked(5, look) and len([l for l in LOG if "start waits" in l]) == 1, LOG
assert R.pr_waits(5, lookup=look) is True, "a waiting task takes no lane"
assert R.start_waits({"number": 5, "labels": ["pack"], "body": ""}).startswith("WAITING"), "every start path"
# ---- 2. it starts again when the gate changes ----
answer(key, "1) yes"); later = R.time.time() + 601
assert R.start_blocked(5, look, now=later) == "" and not R.start_recorded(5, look)
# ---- 3. ... or when the head changes (read again at once, not from the cache) ----
clear(); card(); assert R.start_blocked(5, look)
INFO["sha"] = H2; READS.clear(); assert not R.start_recorded(5, look)
assert R.start_blocked(5, look) and READS and len([l for l in LOG if "start waits" in l]) == 2
# ---- 4. a 'no' keeps it closed and asks nothing again ----
clear(); answer(card(), "2) no"); assert R.start_blocked(5, look) and not POSTS
# ---- 5. no gate is weakened and nothing else is held: no gated card, another step, this PR's own merge card (the merge-OK hold rules it) ----
clear(); assert R.start_blocked(5, look) == ""
R.MAIN_RED = lambda: []
clear(); card(); INFO["ci_red"] = ["tests"]
assert R.start_blocked(5, look) == "", "a red check: the merge step leads to the fix round"
INFO["ci_red"] = []
clear(); card(); INFO["verdict"] = "VERDICT: FIX 1) x"
assert R.start_blocked(5, look) == "", "a fix round is not refused by the owner gate"
INFO["verdict"] = "VERDICT: PASS"
clear(); text = M.question(7, H1, "t", "PASS", "o/r"); card(9, text)
assert R.start_blocked(5, look) == "", "the PR's own merge card is left to the merge-OK hold"
clear(); card(); saved = OQ.gate_read; OQ.gate_read = lambda n, **k: (None, None)
assert R.start_blocked(5, look) == "", "unreadable = the merge step decides, as before"
OQ.gate_read = saved

# ---- 5b. merge cards of a sibling PR under the same parent task are read as the merge guard reads them (#4901, #5428) ----
clear(); retire(card(9, M.question(6, H2, "t", "PASS", "o/r")))
assert R.start_blocked(5, look) == "" and R.gate_at_open(5, 7) == 7 and not POSTS, ("a retired sibling card is no gate", POSTS)
clear(); card(9, M.question(6, H2, "t", "PASS", "o/r")); AOK[0] = True
assert R.start_blocked(5, look) == "" and R.gate_at_open(5, 7) == 7 and not POSTS, ("an approver-approved head ignores a sibling's card", POSTS)
clear(); card(); assert R.start_blocked(5, look), "the approval does not open another open owner question"
clear(); AOK[0] = False; card(9, M.question(6, H2, "t", "PASS", "o/r"))
assert R.start_blocked(5, look) and not POSTS, "no approval: closed as in the guard, and his open card is not asked twice"

# ---- 6. the day start limit: a fix or worker start waits, the park and its one alarm stay (#4957) ----
def used(n, k): starts._day_add(n, k, TMP)
clear(); used(5, starts.day_limit()); INFO["verdict"] = "VERDICT: FIX 1) x"
assert "model starts today" in R.start_blocked(5, look)
assert R.start_blocked(5, look) and len(TOLD) == 1 and len([l for l in LOG if "start waits" in l]) == 1, (TOLD, LOG)
assert (5, ["blocked", R.NL.HAND]) in LABELS
assert starts.stays_parked(5, "review", runs=TMP)
assert R.pr_waits(5, lookup=look) is True
starts.clear_day(5, TMP); assert R.start_blocked(5, look) == "", "the limit changed: it starts again"
INFO["verdict"] = "VERDICT: PASS"
# a new worker (no PR) waits too; a review or merge step of an open PR is never refused by the limit (#5279)
clear(); used(6, starts.day_limit()); assert R.start_blocked(6, lambda n: None)
clear(); used(5, starts.day_limit()); assert R.start_blocked(5, look) == "" and not TOLD

# ---- 7. the gate is read when a PR is opened; a closed one is raised once by the owner-question route ----
clear(); retire(card())      # closed with no answer of his
assert R.gate_at_open(5, 7) == 7 and len(POSTS) == 1 and POSTS[0][2] == (9,), POSTS
R.gate_at_open(5, 7); assert len(POSTS) == 1 and R.raise_closed_gate(9) is False and len(POSTS) == 1
clear(); answer(card(), "2) no"); R.gate_at_open(5, 7); assert not POSTS, "he answered: never asked again"
clear(); R.gate_at_open(5, 7); assert not POSTS, "no gate: nothing to ask"
clear(); card(); R.gate_at_open(5, 7); assert not POSTS, "his card is still open: no second question on it"
clear(); retire(card()); R.draft_pr = lambda n: 7
assert R.ensure_pr_ready(5) == 7 and len(POSTS) == 1, "read when the runner takes the opened PR"

# ---- 8. deploy_flip.py --check reads the switch's gate and raises a closed one once ----
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "split"))
import deploy_flip as F, go_line, cutover_watch, repos
seen = []
go_line.main_check = lambda *a, **k: seen.append("check") or 0
repos.GAME, repos.INFRA = "o/game", "o/infra"
clear(); retire(card(796))
assert F.main(["--check"]) == 0 and F.main(["--check"]) == 0 and seen and len(POSTS) == 1 and POSTS[0][2] == (796,), POSTS
print("ok #6849")
