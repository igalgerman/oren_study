"""#1784: a PR that waits for the owner merge-OK: main moves forward by script (no model); when the merge changes none of the PR files the old
merge-OK carries to the new head (no new card); a changed PR file or a conflict still goes the old way. Real git. Run: python3 tools/runner/test_hold_forward.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import subprocess, sys
from pathlib import Path
import mechsync as MS, merge_ok as M, owner_q as OQ, trust
M.card_allowed = lambda *a, **k: True      # #5299: these cases are a money / key PR (the only kind that still gets a card; test_5299_no_merge_card.py)
_login = trust.login
trust.login = lambda c: _login(c) or (("oren-study-bot" if "owner-answer:" in (c.get("body") or "") or (c.get("body") or "").startswith("ANSWERED owner-q:") else "igalgerman") if isinstance(c, dict) else "")

base = Path(tempfile.mkdtemp(prefix="hold-"))
def G(cwd, *a):
    p = subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", *a], cwd=cwd, capture_output=True, text=True); assert p.returncode == 0, (a, p.stdout, p.stderr); return p.stdout.strip()
def run(cmd, cwd=None, log=None, **k):
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True); return p.returncode, p.stdout + p.stderr
def write(d, name, text): p = d / name; p.parent.mkdir(parents=True, exist_ok=True); p.write_text(text, encoding="utf-8", newline="\n")
def scenario(name, main_edit):
    """origin with main + a PR branch changing docs/a.md; main then gets main_edit(dev). -> (worktree, old head, origin)"""
    o = base / f"{name}-origin.git"; G(base, "init", "-q", "--bare", "-b", "main", str(o))
    dev = base / f"{name}-dev"; G(base, "clone", "-q", str(o), str(dev)); G(dev, "checkout", "-q", "-b", "main")
    write(dev, "docs/a.md", "a1\na2\na3\n"); write(dev, "docs/b.md", "b1\n"); G(dev, "add", "-A"); G(dev, "commit", "-q", "-m", "base"); G(dev, "push", "-q", "origin", "main")
    G(dev, "checkout", "-q", "-b", "lane/1"); write(dev, "docs/a.md", "a1\na2\na3\nPR line\n"); G(dev, "commit", "-qam", "pr"); G(dev, "push", "-q", "origin", "lane/1")
    G(dev, "checkout", "-q", "main"); main_edit(dev); G(dev, "add", "-A"); G(dev, "commit", "-q", "-m", "main moves"); G(dev, "push", "-q", "origin", "main")
    wt = base / f"{name}-wt"; G(dev, "worktree", "add", "-q", "--detach", str(wt), "origin/lane/1")
    return wt, G(wt, "rev-parse", "HEAD"), o
git = lambda wt: (lambda a: run(["git", *a], cwd=str(wt)))

# 1. main touches other files only: forward merge by script, files unchanged -> carried, zero model (sync is plain git)
wt, old, o = scenario("other", lambda d: write(d, "docs/b.md", "b1\nb2 from main\n"))
rc, out, new = MS.sync(run, wt, "origin", "main", "lane/1")
assert rc == 0 and new and new != old, (rc, out)
assert MS.pr_files_unchanged(git(wt), old, new, "origin/main") is True
assert MS.pr_files_unchanged(git(wt), old, old, "origin/main") is True
# 2. main edits a different region of a PR file (git merges cleanly, but the PR file changed) -> NOT unchanged
wt2, old2, _ = scenario("samefile", lambda d: write(d, "docs/a.md", "top from main\na1\na2\na3\n"))
rc2, out2, new2 = MS.sync(run, wt2, "origin", "main", "lane/1")
assert rc2 == 0 and new2 and MS.pr_files_unchanged(git(wt2), old2, new2, "origin/main") is False, "a PR file changed by the merge"
# 2b. #3596 (the real PR 3558 case): main edits ANOTHER region of a PR file; the PR's own +/- lines are the same -> the diff is unchanged (the owner's yes carries)
assert MS.pr_diff_unchanged(git(wt2), old2, new2, "origin/main") is True, "main changed another region only: the PR's own diff is the same"
assert MS.pr_diff_unchanged(git(wt), old, new, "origin/main") is True and MS.pr_diff_unchanged(git(wt), old, old, "origin/main") is True
# 2c. negative: the head moved by main AND by one more line of the PR itself -> NOT the same diff (a worker change is never carried)
write(Path(wt2), "docs/a.md", "top from main\na1\na2\na3\nPR line\nsecond PR line\n"); G(wt2, "commit", "-qam", "more of the PR")
new2b = G(wt2, "rev-parse", "HEAD")
assert MS.pr_diff_unchanged(git(wt2), old2, new2b, "origin/main") is False, "an extra PR line is a different diff"
write(Path(wt2), "docs/c.md", "new file\n"); G(wt2, "add", "-A"); G(wt2, "commit", "-qm", "new file")
assert MS.pr_diff_unchanged(git(wt2), new2, G(wt2, "rev-parse", "HEAD"), "origin/main") is False, "a new PR file is a different diff"
assert MS.pr_diff_unchanged(lambda a: (1, ""), "a" * 40, "b" * 40, "origin/main") is False, "unreadable git = not unchanged"
# 2d. #3596 review: the way from the old head to the new one must be CLEAN merges of main only
wt5, old5, _ = scenario("moved", lambda d: write(d, "docs/a.md", "top from main\na1\na2\na3\n"))
rc5, out5, new5 = MS.sync(run, wt5, "origin", "main", "lane/1"); assert rc5 == 0 and new5 and MS.pr_diff_unchanged(git(wt5), old5, new5, "origin/main") is True
write(Path(wt5), "docs/a.md", "PR line\ntop from main\na1\na2\na3\n"); G(wt5, "commit", "-qam", "plain commit: moves the PR line to the top (same +/- lines, other place)")
moved5 = G(wt5, "rev-parse", "HEAD")
assert MS.pr_diff_unchanged(git(wt5), old5, moved5, "origin/main") is False, "a plain (non-merge) commit that only MOVES a PR line is not a main-only move"
assert MS.pr_diff_unchanged(git(wt5), new5, moved5, "origin/main") is False
# a merge that was edited by hand (not what git's own merge gives) is not clean
wt6, old6, _ = scenario("handmerge", lambda d: write(d, "docs/b.md", "b1\nb2 from main\n"))
G(wt6, "fetch", "-q", "origin"); G(wt6, "merge", "-q", "--no-commit", "--no-ff", "origin/main"); write(Path(wt6), "docs/a.md", "PR line\na1\na2\na3\n"); G(wt6, "commit", "-qam", "merge main, and move the PR line by hand")
assert MS.pr_diff_unchanged(git(wt6), old6, G(wt6, "rev-parse", "HEAD"), "origin/main") is False, "a merge with a hand edit is not git's clean merge"
# a merge of something that is not main
wt7, old7, _ = scenario("notmain", lambda d: write(d, "docs/b.md", "b1\nb2 from main\n"))
G(wt7, "checkout", "-q", "-b", "side", old7); write(Path(wt7), "docs/c.md", "side\n"); G(wt7, "add", "-A"); G(wt7, "commit", "-qm", "side"); G(wt7, "checkout", "-q", "--detach", old7)
G(wt7, "merge", "-q", "--no-ff", "-m", "merge a side branch", "side")
assert MS.pr_diff_unchanged(git(wt7), old7, G(wt7, "rev-parse", "HEAD"), "origin/main") is False, "the merged-in side is not main"
# 3. a real conflict in a PR file still goes to the model (sync rc 2)
wt3, old3, _ = scenario("conflict", lambda d: write(d, "docs/a.md", "a1\na2\na3\nmain line\n"))
rc3, out3, new3 = MS.sync(run, wt3, "origin", "main", "lane/1")
assert rc3 == 2 and not new3 and "docs/a.md" in out3, (rc3, out3)
# unreadable git = not unchanged
assert MS.pr_files_unchanged(lambda a: (1, ""), "a" * 40, "b" * 40, "origin/main") is False
print("ok #1784 forward merge decision")

# ---- the merge-OK carries to the new head only with the proof; the card is not re-posted; the old verdict/answer count ----
H1, H2, H3 = "a" * 40, "b" * 40, "c" * 40
REPO = "o/r"
def qcomment(pr, head):
    t = M.question(pr, head, "t", "PASS", REPO); key = OQ.key_of("#5", t)
    return key, {"body": OQ.body(key, "#5", t, gates=(5,)), "author": {"login": "igalgerman"}}
def rec(key, text): return {"body": OQ.answer_body(key, text), "author": {"login": "oren-study-bot"}, "createdAt": "2030-01-01T00:00:00Z"}
k1, q1 = qcomment(7, H1)
op = lambda head, carried=None: M.gate_open(7, head, [5], {5: [rec(k1, M.OK)]}, [q1], OQ.gate, carried)
assert op(H1) and not op(H2), "without a carry a new head is a new question (unchanged rule)"
assert op(H2, {f"7:{H2}": H1}), "carried from H1: the owner's OK for H1 holds"
assert op(H3, {f"7:{H3}": H2, f"7:{H2}": H1}), "a chain of forward merges"
assert not M.gate_open(8, H2, [5], {5: [rec(k1, M.OK)]}, [q1], OQ.gate, {f"7:{H2}": H1}), "another PR never borrows it"
assert not M.gate_open(7, H2, [5], {5: [rec(k1, M.LATER)]}, [q1], OQ.gate, {f"7:{H2}": H1}), "'not now' carries nothing"
assert M.carry(7, H1, H2) and M.carry_map()[f"7:{H2}"] == H1 and not M.carry(7, "x", H3) and not M.carry(7, H1, H1)
assert M.gate_open(7, H2, [5], {5: [rec(k1, M.OK)]}, [q1], OQ.gate, M.carry_map())
# no new card for the carried head; a head with NO carry still gets one
posted = []; fp = lambda w, qn, tail="", gh=None, gates=(), **kw: posted.append(qn) or "u"
r = M.ensure_item(7, [5], H2, "t", "VERDICT: PASS", REPO, post=fp, live=lambda: ("OPEN", H2), existing=[q1])
assert r == "" and not posted, "PR files unchanged: the card stays, none is re-posted"
r = M.ensure_item(7, [5], H3, "t", "VERDICT: PASS", REPO, post=fp, live=lambda: ("OPEN", H3), existing=[q1])
assert r == "u" and len(posted) == 1, "no carry for H3: the card is posted for the new head"
# the open card of the old head is not retired while the head only moved by a carried forward merge
mk = {"key": k1, "text": M.question(7, H1, "t", "PASS", REPO), "gates": [5], "window": "#5"}
gone = []
assert M.retire_stale([mk], lambda pr, repo=None: ("OPEN", H2), lambda k, t="": gone.append(k) or True) == [] and not gone, "carried: still live"
assert M.retire_stale([mk], lambda pr, repo=None: ("OPEN", H3), lambda k, t="": gone.append(k) or True) == [k1], "not carried: retired as before"
print("test_hold_forward: ok")

# ---- #3596: the head moved by a merge the runner did NOT make (a worker/resolver session): the card of an earlier head carries when the PR's own diff is the same ----
import json
cards = [qcomment(40, "1" * 40)[1], qcomment(40, "2" * 40)[1], qcomment(41, "3" * 40)[1]]
assert M.card_heads(40, cards) == ["2" * 40, "1" * 40], "newest card first; other PRs excluded"
asked = {}
wt4, old4, _ = scenario("session", lambda d: write(d, "docs/a.md", "top from main\na1\na2\na3\n"))
G(wt4, "fetch", "-q", "origin"); rc4, out4, new4 = MS.sync(run, wt4, "origin", "main", "lane/1")      # stands for a session's own `git merge origin/main`
assert rc4 == 0 and new4
qs4 = [qcomment(50, old4)[1]]
assert M.auto_carry(50, new4, qs4, git(wt4), "origin/main") is True and M.carry_map()[f"50:{new4}"] == old4, "same PR diff: carried"
assert M.auto_carry(50, new4, qs4, git(wt4), "origin/main") is False, "already carried: nothing to do"
write(Path(wt4), "docs/a.md", "top from main\na1\na2\na3\nPR line\nmore\n"); G(wt4, "commit", "-qam", "worker adds a line")
worker4 = G(wt4, "rev-parse", "HEAD")
assert M.auto_carry(50, worker4, [qcomment(50, new4)[1]], git(wt4), "origin/main") is False and f"50:{worker4}" not in M.carry_map(), "a worker change is a new question"
assert M.auto_carry(51, new4, qs4, git(wt4), "origin/main") is False, "a card of another PR never carries"
assert M.auto_carry(50, new4, [], git(wt4), "origin/main") is False and M.auto_carry(50, new4, qs4, lambda a: (1, ""), "origin/main") is False
# the gate reads the carry made by auto_carry: the owner's OK of the old head opens the gate of the new head
k4, q4 = qcomment(50, old4)
assert M.gate_open(50, new4, [5], {5: [rec(k4, M.OK)]}, [q4], OQ.gate, M.carry_map()), "OK of the asked head holds for the carried head"
print("ok #3596 auto_carry (the head moved by a session's merge)")

# ---- #4546: a card the owner declined (NOT NOW) never carries to a later head; a yes (or unanswered) card still does ----
wt5, old5, _ = scenario("declined", lambda d: write(d, "docs/a.md", "top from main\na1\na2\na3\n"))
G(wt5, "fetch", "-q", "origin"); rc5, out5, new5 = MS.sync(run, wt5, "origin", "main", "lane/1")
assert rc5 == 0 and new5
qs5 = [qcomment(60, old5)[1]]
M.note_answer(60, old5, "not now")
assert M.auto_carry(60, new5, qs5, git(wt5), "origin/main") is False and f"60:{new5}" not in M.carry_map(), "declined card: same diff, new head -> not carried (a new card is posted)"
posted5 = []
r5 = M.ensure_item(60, [5], new5, "t", "PASS", "r/r", post=lambda *a, **k: posted5.append(a) or "url", live=lambda: ("OPEN", new5), existing=qs5, answered=lambda: False)
assert r5 == "url" and len(posted5) == 1, "the new head gets its own card"
M.note_answer(60, old5, "yes")
assert M.auto_carry(60, new5, qs5, git(wt5), "origin/main") is True, "an answered yes card is still carried"
print("ok #4546 declined card does not carry")
