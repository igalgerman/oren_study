"""#5685: the owner answered 'no' to one option of a design question, the fix round changed the work as he asked, and the Opus approver approved the new head: the gate stayed
CLOSED on his old 'no' and no card was posted (PR 5482, 24 Dec). Now the changed head gets one merge card and his yes on it opens the gate; without new work his 'no' stays silent.
The real sweep, gate, merge guard and card code over fake GitHub reads and a real git repository with the commit shape of PR 5482 (the fix sits inside a merge commit of main).
Also: card_now.py prints the real reason of a failed read. Run: python3 tools/runner/test_5685_after_no.py"""
import os, tempfile; TMP = tempfile.mkdtemp(prefix="runs-test-"); os.environ["RUNNER_RUNS"] = TMP; os.environ["OREN_TEST"] = "1"
os.environ["OREN_HOME"] = TMP; os.environ["PRIVATE_NAMES_FILE"] = os.path.join(TMP, "none.txt"); os.environ["PRIVATE_NAMES"] = "Zzkidname"
import contextlib, io, json, subprocess, sys, time
from pathlib import Path
sys.argv.append("--dry-run")
import runner as R, owner_q as OQ, merge_ok as M, card_now as C, ghcache

# ---- the repository: work -> (his answer 05:33) -> the fix inside a merge of main -> a clean merge of main ----
REPO = Path(TMP) / "repo"; REPO.mkdir()
def git(*a, at="2026-12-24T00:00:00Z"):
    env = {**os.environ, "GIT_AUTHOR_DATE": at, "GIT_COMMITTER_DATE": at, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull}
    p = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false", *a], cwd=REPO, env=env, capture_output=True, text=True, encoding="utf-8", creationflags=R.no_window())
    return p.returncode, p.stdout
def ok(*a, **k):
    rc, out = git(*a, **k); assert rc == 0, (a, out); return out.strip()
def commit(name, text, msg, at):
    (REPO / name).write_text(text, encoding="utf-8"); ok("add", "-A"); ok("commit", "-q", "-m", msg, at=at); return ok("rev-parse", "HEAD")
def merge_main(at, name="", text=""):
    ok("merge", "-q", "--no-ff", "--no-commit", "main", at=at)
    return commit(name, text, "Merge main into lane/5", at) if name else (ok("commit", "-q", "-m", "Merge main into lane/5", at=at), ok("rev-parse", "HEAD"))[1]
def main_moves(name, at): ok("checkout", "-q", "main"); commit(name, name, name, at); ok("checkout", "-q", "lane")
ok("init", "-q", "-b", "main"); commit("a.txt", "a\n", "base", "2026-12-23T10:00:00Z")
ok("checkout", "-q", "-b", "lane")
WORK = commit("w.txt", "delete the folders\n", "the work", "2026-12-23T16:00:00Z")
main_moves("m1.txt", "2026-12-24T00:30:00Z"); SYNC = merge_main("2026-12-24T06:00:00Z")      # after his answer, main only
ok("branch", "main-only")
ok("reset", "-q", "--hard", WORK); FIX = merge_main("2026-12-24T05:43:14Z", "w.txt", "only list the folders\n")
main_moves("m2.txt", "2026-12-24T06:10:00Z"); HEAD = merge_main("2026-12-24T06:19:30Z")
ok("update-ref", f"refs/remotes/{R.REMOTE}/{R.BRANCH}", "main")
def commits(head):
    rows = ok("log", "--reverse", "--first-parent", "--format=%H %ct", head).splitlines()[1:]
    return [{"oid": r.split()[0], "committedDate": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(int(r.split()[1])))} for r in rows]

# ---- fake GitHub: the PR, the questions issue, the issue's comments ----
ME = {"login": "igalgerman"}; BOT = {"login": "oren-study-bot"}
GREEN = [{"name": "tests", "status": "COMPLETED", "conclusion": "SUCCESS", "workflowName": "tests", "startedAt": "2030-01-01T00:00:00Z"}]
def pr(head):
    return {"number": 7, "state": "OPEN", "title": "t", "labels": [{"name": "owner-merge"}], "isDraft": False, "mergeable": "MERGEABLE", "headRefOid": head, "headRefName": "lane/5", "baseRefName": "main",
            "body": "Refs #5", "statusCheckRollup": GREEN, "commits": commits(head), "files": [{"path": "tools/runner/x.py"}],
            "comments": [{"body": "VERDICT: PASS", "createdAt": "2030-01-01T00:01:00Z", "author": ME}]}
def com(body, who=BOT, at="2026-12-24T05:33:18Z"): return {"body": body, "author": who, "createdAt": at, "reactionGroups": []}
DESIGN = "QUESTION: delete the old folders every day? 1) no: only record it in the log 2) yes"
DKEY = OQ.key_of("#5", DESIGN)
def design(): return com(OQ.body(DKEY, "#5", DESIGN, gates=[5]), ME, "2026-12-24T00:56:00Z")
def answer(key, text, at="2026-12-24T05:33:18Z"): return com(OQ.answer_body(key, text), at=at)
NO = "לא: רק לרשום ביומן"
W = {}
def world(head, ics, qcs=None, approved=True):
    W.clear(); W.update(pr=pr(head), ics=list(ics), qcs=[design()] if qcs is None else list(qcs), approved=approved, fail="")
    s = OQ._state(); s["merge_ok"] = {}; s["merge_answers"] = {}; s["merge_carry"] = {}; s["pending"] = []; OQ._save(s); R._SWEEP_LOOKED.clear()
def gh(*a, **k):
    if W.get("fail") and a[:2] == ("pr", "view") and W["fail"] in a[-1]: return 1, "HTTP 502"
    return 0, json.dumps(W["pr"])
R.gh = gh
R._pr_git = lambda pr, log=None: (lambda a: git(*a))
OQ.gate_read = lambda n, *a, **k: (None, None) if W["qcs"] is None else (W["ics"], W["qcs"])
OQ.question_comments = lambda gh=None: W["qcs"]
OQ.local_chat = lambda: {}
R.ISSUE_LABELS = lambda n, log=None: []
R.APPROVER_FIRST = lambda pr, labels, log=None: "merge-system"
R._approver_rerun = lambda *a, **k: None
R._approver_code = lambda pr, sha, issues: "c0de"
R.APPROVER_STUCK = lambda pr, sha, issues: ""
APPROVED_FOR = R._approved_for
R._approved_for = lambda pr, sha, issues: W["approved"]
R.APPROVER_OK = lambda pr, head, d: W["approved"]
R.AUTO_OK = lambda *a, **k: False
R.stack_refusal = lambda issues, **kw: ""
R.approver_head_rejected_why = lambda *a, **k: ""
R._split_guards = lambda: type("G", (), {"tree_refusal": staticmethod(lambda *a: "")})
M.approver_rejected = lambda pr, head, issues=None: False
M.auto_carry_live = lambda pr, head, qcs: False
R._approver_files_read = lambda pr, log=None: ([{"path": "tools/runner/x.py", "status": "modified"}], {}, "ok")      # #5299: not on his fixed list: only his own earlier 'no' makes this card
M.card_info = lambda pr:("ok", "tools", "plain")
M._final = M.FINAL = lambda pr, head: ""
TEXTS = []
def post(window, text, **k):
    TEXTS.append(text)
    key = OQ.key_of(window, text); W["qcs"].append(com(OQ.body(key, window, text, gates=k["gates"]), ME, "2026-12-24T07:00:00Z")); return "https://example.invalid/" + key
OQ.post = post
def sweep(): return R.merge_ok_sweep([W["pr"]], limit=None)
def cards(): return [c for c in W["qcs"] if M.mark_of(c["body"])]
closed = lambda: "owner gate of #5 is CLOSED" in R.merge_block(7)

# ---- 1: the reported case: his 'no', the fix, the approved new head ----
world(HEAD, [answer(DKEY, NO)])
assert closed(), "the old 'no' alone still never opens the gate"
assert sweep() == [7], "the head changed as he asked gets its owner card"
assert len(cards()) == 1 and M.mark_of(cards()[0]["body"]) == (7, HEAD), cards()
assert M.WHY_AFTER_NO in TEXTS[-1], "the card says why he is asked again"
assert closed(), "an unanswered card opens nothing"
assert M.approver_working(7, HEAD, [5]) is False, "the owner_q pass does not retire the new card as 'rerouted to the approver'"
assert sweep() == [], "one card per head"
key = OQ.KEY_RE.search(cards()[0]["body"])[1]
W["ics"].append(answer(key, M.OK, "2026-12-24T08:00:00Z"))
assert R.merge_block(7) == "", "his yes on the card opens the gate: " + R.merge_block(7)

# ---- 1b (#5701): the same 'no' given by the number of the card's option, not in words ----
for pick in ("1", "1) no: only record it in the log"):
    world(HEAD, [answer(DKEY, pick)]); s_ = OQ._state(); s_.setdefault("texts", {})[DKEY] = {"text": DESIGN.replace("QUESTION: ", ""), "en": ""}; OQ._save(s_)
    assert closed() and sweep() == [7] and len(cards()) == 1, ("the changed head gets its owner card", pick)
    world(WORK, [answer(DKEY, pick)]); assert closed() and sweep() == [] and M.refused_gate(7, WORK, [5]) is True, ("no new work: 'you answered no'", pick)
s_ = OQ._state(); s_["texts"].pop(DKEY); OQ._save(s_)

# ---- 2: 'not now' on the new card is his answer: nothing more to ask for this head ----
world(HEAD, [answer(DKEY, NO)]); sweep()
W["ics"].append(answer(OQ.KEY_RE.search(cards()[0]["body"])[1], M.LATER, "2026-12-24T08:00:00Z"))
assert closed() and sweep() == [] and len(cards()) == 1
assert M.changed_after_no(7, HEAD, [5]) is False and M.refused_gate(7, HEAD, [5]) is True

# ---- 3: no new work since his 'no' (same head, or only main merged in): no card, the gate stays closed ----
for head in (WORK, SYNC):
    world(head, [answer(DKEY, NO)])
    assert closed() and sweep() == [] and not cards(), head
    assert M.refused_gate(7, head, [5]) is True, "the board may say 'you answered no'"
world(HEAD, [answer(DKEY, NO)])
assert M.refused_gate(7, HEAD, [5]) is False, "a changed head is not 'answered, nothing to ask' on the board"

# ---- 4: what is not this case: the approver still works, another question is open, no question at all, an unreadable read ----
world(HEAD, [answer(DKEY, NO)], approved=False)
assert sweep() == [] and R.approver_first_stuck(7, HEAD, [5]) == ""
other = "QUESTION: which colour? 1) red 2) blue"; okey = OQ.key_of("#5", other)
world(HEAD, [answer(DKEY, NO)], [design(), com(OQ.body(okey, "#5", other, gates=[5]), ME)])
assert closed() and sweep() == [], "his other open question comes first: a yes on a card must not jump over it"
world(HEAD, []); assert closed() and sweep() == [], "an unanswered design question is his open card already"
world(HEAD, [], []); assert sweep() == [] and R.merge_block(7) == ""
world(HEAD, [answer(DKEY, "כן")]); assert sweep() == [] and R.merge_block(7) == ""
world(HEAD, [answer(DKEY, NO)]); W["fail"] = "commits"
assert M.changed_after_no(7, HEAD, [5]) is None and M.refused_gate(7, HEAD, [5]) is False, "unreadable: undecided, asked again on the next pass"
W["fail"] = ""; assert sweep() == [7]
world(HEAD, [answer(DKEY, NO)]); W["qcs"] = None
assert M.changed_after_no(7, HEAD, [5]) is None
world(HEAD, [answer(DKEY, NO, at="")]); assert sweep() == [7], "an answer with no readable time: a card, never a silent wait"

# ---- 4b: a failed read never takes the open card away, so one head never gets a second one ----
real_state, real_approved, real_gate_read = APPROVED_FOR, R._approved_for, OQ.gate_read
def retire():
    qs = [{"key": OQ.KEY_RE.search(c["body"])[1], "text": TEXTS[-1]} for c in cards()]      # the list holds the whole question text (the issue comment does not)
    return M.retire_stale(qs, lambda pr, repo=None: ("OPEN", HEAD), lambda key, text="": W["qcs"].append(com(f"ANSWERED owner-q:{key} {text}", at="2026-12-24T07:30:00Z")) or True, rerouted=M.approver_working)
def bad_commits(): W["fail"] = "commits"
def bad_gate(): OQ.gate_read = lambda n, *a, **k: (None, None)
def bad_approval(): W["fail"] = "comments"; R._approved_for = real_state
def healthy(): W["fail"] = ""; R._approved_for = real_approved; OQ.gate_read = real_gate_read
for bad in (bad_commits, bad_gate, bad_approval):
    world(HEAD, [answer(DKEY, NO)]); assert sweep() == [7]
    for _ in range(3):
        bad(); assert R.approver_first_stuck(7, HEAD, [5]) == M.UNREAD, bad.__name__
        assert not M.approver_working(7, HEAD, [5]) and retire() == [], f"{bad.__name__}: the card stays"
        healthy(); assert retire() == [] and sweep() == []
    assert len(cards()) == 1, (bad.__name__, len(cards()))
# a head whose cards were all retired: an unreadable state posts no new one either
world(HEAD, [answer(DKEY, NO)]); sweep(); W["qcs"].append(com(f"ANSWERED owner-q:{OQ.KEY_RE.search(cards()[0]['body'])[1]} retired: rerouted", at="2026-12-24T07:30:00Z"))
assert M.cards_gone(7, HEAD, W["qcs"])[0]
bad_commits(); assert M.ensure_item(7, [5], HEAD, "t", "VERDICT: PASS", "o/r", live=lambda: ("OPEN", HEAD), conflicting=lambda: False) is None and len(cards()) == 1
healthy()
# the retire still works when all is readable and the approver has not decided yet
world(HEAD, [answer(DKEY, NO)]); sweep(); W["approved"] = False
assert len(retire()) == 1, "readable, the approver works on this head: the card is moot (#3295)"
# the approval carries from an older head and this head has only a lost code: an unreadable verdict is no 'not started'
world(HEAD, [answer(DKEY, NO)]); assert sweep() == [7]
real_code, R._approver_code = R._approver_code, lambda pr, sha, issues: ""
lost = R._approver_lost(7, HEAD, [5]); lost.parent.mkdir(parents=True, exist_ok=True); lost.write_text("c0de", encoding="utf-8")
bad_approval(); assert R.approver_first_stuck(7, HEAD, [5]) == M.UNREAD and retire() == [], "the card stays"
healthy(); lost.unlink(); R._approver_code = real_code
# a hold for the approver is not dropped on a failed read
hold = R._resume_file(5, "merge_ok_hold"); hold.parent.mkdir(parents=True, exist_ok=True)
hold.write_text(json.dumps({"pr": 7, "sha": HEAD, "issues": [5], "model": True, "kind": "merge-system"}), encoding="utf-8")
world(HEAD, [answer(DKEY, NO)]); bad_approval()
assert R.held_merge_ok(5, {"sha": HEAD}) is True and hold.exists()
healthy(); hold.unlink()

# ---- 4c: his 'no' was queued and reached GitHub only after the fix: it is timed when he answered; the card names the area too ----
sent = []; real_post_app = OQ.post_app
OQ.post_app = lambda n, text, gh=None: sent.append(text) or True
OQ.queue_answer(5, OQ.answer_body(DKEY, NO), now=OQ._iso("2026-12-24T05:33:18Z")); assert OQ.flush_answers() == 1
OQ.post_app = real_post_app
late = com(sent[0], at="2026-12-24T09:00:00Z")
assert OQ.record_answer(late["body"]) == (DKEY, NO), "his words stay exact"
world(HEAD, [late]); assert closed() and sweep() == [7], "the fix is newer than his answer, whenever the record landed"
assert M.WHY_AFTER_NO in TEXTS[-1] and "tools" in TEXTS[-1], "why he is asked again, and why this kind of PR is his: " + TEXTS[-1]
world(WORK, [late]); assert sweep() == [], "no new work: his answer stands"

# ---- 5: card_now says why a read failed ----
GUARD = "GitHub budget guard: under 40% left (app graphql), card_now reads at most every 15 s, retry in 9 s"
def said(rc, out):
    R.gh = lambda *a, **k: (rc, out)
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf): assert C.main(["7"]) == 1
    R.gh = gh; return buf.getvalue()
assert GUARD in said(1, GUARD), said(1, GUARD)
assert "GitHub rate limit" in said(1, "API rate limit exceeded for user")
assert "gh exit 1: HTTP 502: Bad Gateway" in said(1, "HTTP 502: Bad Gateway\nmore"), said(1, "HTTP 502: Bad Gateway\nmore")
assert "gh exit 124" in said(124, "")
assert "not JSON" in said(0, "<html>"), said(0, "<html>")
# a read that fails later (the labels, the card state): the real runner.gh, only GitHub's answer is fake
real_call = ghcache.call
def call(cmd, raw, **k): return (1, GUARD) if "issue" in cmd[1:2] else (0, json.dumps(W["pr"]))
world(HEAD, [answer(DKEY, NO)])
R.gh = lambda *a, **k: R.run(["gh", *a]); ghcache.call = call
R.ISSUE_LABELS = R._issue_labels
rc, line = C.ask(7)
assert rc == 0 and "could not be read" in line and GUARD in line, line
R.ISSUE_LABELS = lambda n, log=None: []
world(HEAD, [answer(DKEY, NO)])
rc, line = C.ask(7); assert "card asked" in line and GUARD not in line, "an older reason is never shown again: " + line
# a read that fails inside changed_after_no: the reason, never 'the approver has this head'
def call(cmd, raw, **k): return (1, GUARD) if cmd[-1] == "commits" else (0, json.dumps(W["pr"]))
ghcache.call = call
world(HEAD, [answer(DKEY, NO)])
rc, line = C.ask(7); assert rc == 0 and GUARD in line and "approver" not in line and not cards(), line
def no_gate(n, *a, **k): OQ.LAST_WHY = "issue #5: " + GUARD; return None, None
ghcache.call = lambda cmd, raw, **k: (0, json.dumps(W["pr"]))
OQ.gate_read = no_gate; world(HEAD, [answer(DKEY, NO)])
rc, line = C.ask(7); assert GUARD in line and "approver" not in line and not cards(), line
OQ.gate_read = lambda n, *a, **k: (None, None)
rc, line = C.ask(7); assert "could not be read" in line and "approver" not in line, "no known reason: still not 'the approver has this head': " + line
OQ.gate_read = real_gate_read
ghcache.call, R.gh = real_call, gh
print("ok #5685: a card for the head changed after his 'no'; card_now names the reason of a failed read")
