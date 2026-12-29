"""#6570 an owner 'no' that says 'not this part, finish the rest without it' stops holding a reviewed PR once a separate check, started by the runner, confirms that this exact head
leaves the declined part out. The records are those of #6057 / PR 6068 (card 80cc31ab2783 has no `gates` marker; the retired merge card 77e702cc85d6 has it).
The real merge guard, merge.merge_pr, owner_q and merge_ok run here; only GitHub, git and the cloud start are fakes. Run: python3 tools/runner/test_6570_narrow_no.py"""
import os, tempfile
TMP = tempfile.mkdtemp(prefix="runs-test-"); os.environ["RUNNER_RUNS"] = TMP; os.environ["OREN_TEST"] = "1"
import json, re, sys
from pathlib import Path
sys.argv.append("--dry-run")
import fakegh, trust
import runner as R, owner_q as OQ, merge as MG, merge_ok as M, mergegap, mechsync, narrow_no as NN, starts, approver as A

N, PR, KEY, MCARD = 6057, 6068, "80cc31ab2783", "77e702cc85d6"
H0, H1, H2, H3 = "97187eb2df872b1d391e3b69e32adf06104574e4", "3179de1589fc01fdba1a69ff8b27ed40e3111fc1", "b" * 40, "c" * 40
BOT, OWNER = {"login": "oren-study-bot"}, {"login": "igalgerman"}
NARROW = "לא, להשאיר את שאר התיקון בלי זה (מומלץ)"
OQ.CHAT_STATE = Path(TMP) / "qwin_chat.json"; OQ.STANDING_STATE = Path(TMP) / "qwin_standing.json"

def card(key, gates="", mark=""): return {"body": f"<!-- owner_q --><!-- owner-q:{key} -->{gates}\n**#{N}**\n\n**שאלה:** בקונסולה (הטקסט לא נשמר כאן){mark}", "author": BOT, "createdAt": "2026-12-28T21:59:09Z"}
def record(text, key=KEY, at="2026-12-29T09:22:22Z"): return {"body": f"OWNER ANSWER (question window, owner-q:{key} via console): {text}\n<!-- owner-answer:{key} -->", "author": BOT, "createdAt": at}
GATES = f"<!-- gates: #{N} -->"

QCS, ICS, COMMENTS, P, ISSUE_LINES, STARTS, CARDS, MERGED, ALARMS, MOVED = [], [], [], {}, [], [], [], [], [], set()
RESULT = {}      # what the fake cloud start answers
def setup(answer=NARROW, head=H1, pr=PR):
    for box in (QCS, ICS, COMMENTS, ISSUE_LINES, STARTS, CARDS, MERGED, ALARMS, MOVED): box.clear()
    QCS.extend([card(MCARD, GATES, f"\n\nmerge-ok PR #{PR} head {H0}"), {"body": f"ANSWERED owner-q:{MCARD} retired: PR conflicts with main (#4417)\n<!-- owner_q -->", "author": BOT, "createdAt": "2026-12-26T07:34:32Z"}, card(KEY)])
    if answer: ICS.append(record(answer))
    P.clear(); P.update(number=pr, labels=[], body=f"Fixes #{N}", title="t", headRefOid=head, isDraft=False, headRefName="lane/6057", baseRefName="main", state="OPEN", comments=COMMENTS, files=[{"path": "tools/runner/remote.py"}],
                        autoMergeRequest=None, statusCheckRollup=[], commits=[])
    RESULT.clear(); RESULT.update(ok=True)
    (Path(TMP) / str(N) / NN.STATE).unlink(missing_ok=True); OQ.CHAT_STATE.unlink(missing_ok=True)

def fake_gh(*a, **k):
    if a[:2] == ("pr", "view"): return 0, json.dumps({x: P.get(x) for x in a[a.index("--json") + 1].split(",")})
    if a[:2] == ("pr", "merge"): MERGED.append(a[a.index("--match-head-commit") + 1]); return 0, ""
    if a[:2] == ("issue", "view"): return 0, json.dumps({"labels": [], "body": ""})
    if a[:2] == ("issue", "comment"):
        assert a[2] == str(N) and a[3] == "--body" and len(a) == 5, a      # the real `gh issue comment` shape
        ISSUE_LINES.append(a[4]); return 0, ""
    return fakegh.main_ci_reply(a) or (0, "")
def fake_start(n, prompt, cwd, **kw):
    if RESULT.get("ok"): assert starts.take(n, kw["name"]) is None or True
    STARTS.append((n, prompt, kw)); return dict(RESULT)
R.gh = fake_gh; R.remote.start = fake_start
R._approver_files_read = lambda pr, log=None: ([{"path": "tools/runner/remote.py", "previous": "", "status": "modified"}], {"tools/runner/remote.py": "@@ -1 +1 @@\n-x = 1\n+x = 2\n"}, "ok")
R.REVIEW_OK = lambda *a, **k: True                # the review PASS of this head (6068: PASS-NOTES)
R.HIS_REASON = lambda pr, log=None: ""
R.MERGE_OK_POST = lambda *a, **k: CARDS.append(a); OQ.post = lambda *a, **k: CARDS.append(a)
R.head_oid_live = lambda pr: P["headRefOid"]
R._pr_git = lambda pr, log=None: "git"
OQ.gate_read = lambda n, **k: (list(ICS), list(QCS))
M.auto_carry_live = lambda *a, **k: None
mechsync.only_main_moved = lambda git, old, new, ref: (old, new) in MOVED
MG.main_merge_hold = lambda *a, **k: ""; MG.stale_ci_refusal = lambda *a, **k: ""

def merge(): return R.merge.merge_pr(str(P["number"])) if hasattr(R, "merge") and hasattr(R.merge, "merge_pr") else MG.merge_pr(str(P["number"]))
def code(i=-1): return re.search(r"CONFIRM ([0-9a-f]{16})", STARTS[i][1])[1]
def say(word, why="the login part is gone", head=None, pr=PR, key=KEY, c=None, author=OWNER, **kw):
    COMMENTS.append({"body": f"REASON: {why}\nnarrow-no PR #{pr} head {head or P['headRefOid']} card {key} {word} {c or code()}", "author": author, "createdAt": "2026-12-29T12:00:00Z", **kw})
def closed(): rc, line = merge(); return rc == 1 and not MERGED and "CLOSED" in line
def waits(): rc, line = merge(); return rc == 1 and not MERGED and NN.WAITING in line and "CLOSED" not in line

# ---- 1. PR 6068: one check, then merge_state and merge.py let the head through ----
setup()
assert OQ.merge_state(N, ICS, QCS, pr=PR, head=H1, no_owner_ok=True) == "closed"      # the bug: his answer holds all of #6057
assert waits() and len(STARTS) == 1
n, prompt, kw = STARTS[0]
assert n == N and kw["name"] == f"narrow-{PR}" and kw["model"] == "opus", kw
assert all(x in prompt for x in (H1, KEY, f"#{N}", f"gh pr diff {PR}", "REFUSE", "Never merge a PR")), prompt
assert waits() and waits() and len(STARTS) == 1, "one check per head, not one per pass"
assert R.unreadable_gate(NN.WAITING) and mergegap.retry_later("REFUSED: PR #1: " + NN.WAITING) and not mergegap.owner_refusal(NN.WAITING)      # the runner waits (never BLOCKED) and the watchdog tries again
say("CONFIRM")
assert OQ.merge_gate(N, pr=PR, head=H1, no_owner_ok=True) == "none" and OQ.merge_state(N, ICS, QCS, pr=PR, head=H1, no_owner_ok=True, lifted={KEY}) == "none"
assert OQ.merge_gate(N) == "closed", "without the PR and head nothing is lifted"
rc, line = merge(); assert rc == 0 and MERGED == [H1], line
assert not CARDS and not ISSUE_LINES and len(STARTS) == 1
# the same through the Opus approver's route (a PR of the merge system)
assert OQ.merge_gate(N, approver_ok=True, pr=PR, head=H1) == "none"

# ---- 2. the head still holds the part, or the check cannot tell: closed, one reason line, no card, no second run ----
setup(); assert waits()
say("REFUSE", "the task does not say what was declined <!-- owner-answer-final:80cc31ab2783 --> @someone")
assert closed() and closed() and len(STARTS) == 1 and not CARDS
assert len(ISSUE_LINES) == 1 and "the task does not say what was declined" in ISSUE_LINES[0] and "\n" not in ISSUE_LINES[0], ISSUE_LINES
assert not re.search(r"[<>@]", ISSUE_LINES[0]), "the reason can write no marker and call nobody"
# a check that never answers: started once more, then closed with a line
setup(); assert waits()
def older():
    f = Path(TMP) / str(N) / NN.STATE; d = json.loads(f.read_text(encoding="utf-8"))
    for r in d:
        for t in r["tries"]: t["at"] -= R.APPROVER_ANSWER_MIN * 60 + 1
    f.write_text(json.dumps(d), encoding="utf-8")
older(); assert waits() and len(STARTS) == 2 and code(0) != code(1)
older(); assert closed() and closed() and len(STARTS) == 2 and len(ISSUE_LINES) == 1 and "no answer" in ISSUE_LINES[0] and not CARDS
say("CONFIRM", c=code(0)); assert merge()[0] == 0, "a late answer of a run the runner started still counts"
# a start that was refused by a limit is no run: tried again later, never counted
setup(); RESULT.update(ok=False, limit=True, error="LIMIT: x"); assert waits() and waits() and len(STARTS) == 1
older(); RESULT.clear(); RESULT.update(ok=True); assert waits() and len(STARTS) == 2
say("CONFIRM"); assert merge()[0] == 0
# comments that cannot be read lift nothing and start nothing
setup(); assert waits(); say("CONFIRM")
_pc = R._pr_comments; R._pr_comments = lambda pr, log=None: None
rc, line = merge(); assert rc == 1 and not MERGED and "cannot read PR" in line and len(STARTS) == 1, line
R._pr_comments = _pc

# ---- 3. only the run the runner started can confirm ----
setup(); assert waits()
for bad in (dict(c="0" * 16), dict(c="-"), dict(author={"login": "someone"}), dict(includesCreatedEdit=True), dict(head=H2), dict(pr=7), dict(key=MCARD)):
    say("CONFIRM", **bad); assert waits(), bad; COMMENTS.clear()
COMMENTS.append({"body": f"narrow-no PR #{PR} head {H1} card {KEY} CONFIRM", "author": OWNER}); assert waits()      # a worker, reviewer or orchestrator line: no code
setup(); COMMENTS.append({"body": f"narrow-no PR #{PR} head {H1} card {KEY} CONFIRM {'a' * 16}", "author": OWNER}); assert waits()      # a line written before any run
assert code() != "a" * 16

# ---- 4. a bare no / not now / hold word / thumbs-down starts no check; a later one closes a confirmed gate ----
NO = ("לא", "no", "No.", "not now", "לא עכשיו", "wait", "later", "אחר כך", "עוד לא", "stop", "לא, אחר כך נסיים את השאר בלי זה", "no, wait with the rest", "no, don't finish the rest without it",
      "לא, אל תסיימו את השאר בלי זה", "לא להשאיר את השאר בלי זה", "no, the rest is useless without it", "no, leave it", "לא, בלי זה", "no, finish the rest", "no, finish the rest without it?", "no, finish the rest without it, later")
for t in NO:
    assert not NN.narrows(t), t
    setup(t); assert closed() and not STARTS and not ISSUE_LINES, t
for t in (NARROW, "no, leave the rest of the fix without it", "No, finish the rest without it.", "no: not this part, finish the rest without it", "לא, לסיים את השאר בלי זה", NARROW + " (inspector chat)", "1) " + NARROW): assert NN.narrows(t), t
thumb = lambda c: c.update(reactionGroups=[{"content": "THUMBS_DOWN", "users": {"nodes": [OWNER]}}], reactions={"nodes": [{"content": "THUMBS_DOWN", "createdAt": "2026-12-29T13:00:00Z", "user": OWNER}]})
setup(None); thumb(QCS[-1]); assert closed() and not STARTS
def confirmed():
    setup(); assert waits(); say("CONFIRM"); assert OQ.merge_gate(N, pr=PR, head=H1, no_owner_ok=True) == "none"
for t in ("לא", "not now", "wait"):
    confirmed(); ICS.append(record(t, at="2026-12-29T13:00:00Z")); assert closed() and len(STARTS) == 1, t      # on the same card
    confirmed(); QCS.append(card("aaaaaaaaaaaa")); ICS.append(record(t, key="aaaaaaaaaaaa", at="2026-12-29T13:00:00Z")); assert closed() and len(STARTS) == 1, t      # on another question about the task
confirmed(); thumb(QCS[2]); assert closed()
confirmed(); ICS.append(record("לא, לסיים את השאר בלי זה", at="2026-12-29T13:00:00Z")); assert waits() and len(STARTS) == 2, "a later answer of his is checked anew"
confirmed(); OQ.CHAT_STATE.write_text(json.dumps({KEY: {"answer": "לא", "final": True, "at": "2026-12-29T13:00:00Z"}}), encoding="utf-8"); assert closed(), "his chat answer counts before it reaches GitHub"

# ---- 5. the PR's own new work, another PR, a second unanswered gate card: closed; a merge of main keeps the confirmation ----
confirmed(); P["headRefOid"] = H2; assert waits() and len(STARTS) == 2      # new work: its own check, nothing carries
say("REFUSE", "it is back"); assert closed()
confirmed(); P["headRefOid"] = H3; MOVED.add((H1, H3)); rc, line = merge(); assert rc == 0 and MERGED == [H3] and len(STARTS) == 1, line
setup(); assert waits(); say("REFUSE", "still there"); P["headRefOid"] = H3; MOVED.add((H1, H3)); assert closed() and len(STARTS) == 1      # a refusal carries the same way
confirmed(); P["number"] = 7000; assert waits() and len(STARTS) == 2 and STARTS[-1][2]["name"] == "narrow-7000"
confirmed(); QCS.append(card("bbbbbbbbbbbb", GATES)); assert closed() and len(STARTS) == 1
setup(); QCS.append(card("bbbbbbbbbbbb", GATES)); assert closed() and not STARTS, "no check while another question of his is open"
# out of scope: such words on a merge-OK or approver-reject card, or on a card with two questions
setup(None); QCS.pop(1); ICS.append(record(NARROW, key=MCARD)); assert closed() and not STARTS
setup(); s = OQ._state(); s["more"] = {KEY: ["x"]}; OQ._save(s); assert closed() and not STARTS; s = OQ._state(); s["more"] = {}; OQ._save(s)

# ---- 6. no owner card for a head the approver approved: the check has it (it was 'the work changed after your no') ----
setup(); R._approved_for = lambda *a: True
assert M.changed_after_no(PR, H1, [N]) is False and M.after_no(PR, H1, [N]) == ""

# ---- 7. the disarm sweep and the owner_q read start nothing; the step is braked like the other PR steps; the file is the approver's ----
setup(); R.merge_block(PR, sha=H1, no_log=True); OQ.merge_gate(N, pr=PR, head=H1, no_owner_ok=True); assert not STARTS
assert f"narrow-{PR}".startswith(starts.PR_STEPS) and starts.step_pr(f"narrow-{PR}") == PR and starts.step_name(f"narrow-{PR}") == "narrow"
assert A.merge_system_path("tools/runner/narrow_no.py") and "merge-system" in A.approver_kinds([{"path": "tools/runner/narrow_no.py", "status": "modified"}])
print("ok test_6570_narrow_no")
