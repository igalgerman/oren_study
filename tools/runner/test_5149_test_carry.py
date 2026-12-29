# Tests for #5149: a head that only merged main keeps its TEST: PASS (card sweep + merge.py). python3 tools/runner/test_5149_test_carry.py
import os, subprocess, sys, tempfile
os.environ["OREN_TEST"] = "1"   # guard: set before importing runner modules
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-5149-")
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import runner as R, merge_rules as MR

base = Path(tempfile.mkdtemp(prefix="carry-"))
def G(cwd, *a):
    p = subprocess.run(["git", *a], cwd=cwd, capture_output=True, text=True); assert p.returncode == 0, (a, p.stdout, p.stderr); return p.stdout.strip()
G(base, "init", "-q", "-b", "main", "origin"); origin = base / "origin"            # stands for GitHub; the runner's checkout only fetches from it
for c in ("user.email t@t", "user.name t"): G(origin, "config", *c.split())
def day(d): os.environ["GIT_COMMITTER_DATE"] = f"2030-01-0{d}T00:00:00Z"
day(1)
def commit(msg, name, text):
    (origin / name).write_text(text, encoding="utf-8", newline="\n"); G(origin, "add", "-A"); G(origin, "commit", "-qm", msg); return G(origin, "rev-parse", "HEAD")
commit("m0", "a.txt", "1\n2\n3\n4\n5\n6\n7\n8\n9\n")
G(origin, "checkout", "-qb", "lane/1")
TESTED = commit("lane", "a.txt", "1\n2\n3\n4\n5\n6\n7\n8\nPR\n")
G(base, "clone", "-q", str(origin), "runner")                                      # cloned now: it has not seen the later heads
G(origin, "checkout", "-q", "main"); day(3); commit("main moves", "a.txt", "MAIN\n2\n3\n4\n5\n6\n7\n8\n9\n")
G(origin, "checkout", "-q", "lane/1"); G(origin, "merge", "-q", "--no-edit", "main"); MERGED = G(origin, "rev-parse", "HEAD")
day(4); CHANGED = commit("a real change", "b.txt", "new\n")
R.mech_root = lambda: (base / "runner", "")

who = {"login": "igalgerman"}
def comment(body, at): return {"body": body, "createdAt": at, "author": who}
def pr(head, later=()):
    commits = [{"committedDate": {TESTED: "2030-01-01", MERGED: "2030-01-03", CHANGED: "2030-01-04"}[head] + "T00:00:00Z"}]   # the cached list: the last commit's date only, no oid
    return {"number": 7, "title": "t", "labels": [{"name": "owner-merge"}], "isDraft": False, "mergeable": "MERGEABLE", "headRefOid": head, "body": "Fixes #5",
            "statusCheckRollup": [{"conclusion": "SUCCESS"}], "files": [{"path": "oren2/talents.js"}], "commits": commits,
            "comments": [comment("TEST: PASS", "2030-01-02T00:00:00Z"), *later, comment(f"head {head}\nTEST: T2\nVERDICT: PASS", "2030-01-05T00:00:00Z")]}
def sweep(p):
    asked = []
    R.merge_ok_sweep([p], post=lambda n, sha, *a: asked.append((n, sha)) or "url", issue_labels=lambda n: [], first=lambda n, l: "")
    return asked
def refusal(p): return MR.review_refusal(p, "diff --git a/oren2/talents.js b/oren2/talents.js\n+x\n")

# 1. only main merged: the TEST: PASS carries, both gates accept it
assert sweep(pr(MERGED)) == [(7, MERGED)], sweep(pr(MERGED))
assert refusal(pr(MERGED)) == "", refusal(pr(MERGED))
print("ok #5149 main-only head keeps TEST: PASS")

# 2. any other change: a new test is needed
assert sweep(pr(CHANGED)) == [] and "no TEST: PASS" in refusal(pr(CHANGED)), refusal(pr(CHANGED))
# a later FAIL of the older head is never replaced by the PASS before it
failed = pr(MERGED, later=[comment("TEST: FAIL button dead", "2030-01-02T01:00:00Z")])
assert sweep(failed) == [] and "no TEST: PASS" in refusal(failed)
# an untrusted author's TEST: PASS carries nothing
alien = pr(MERGED); alien["comments"][0]["author"] = {"login": "stranger"}
assert sweep(alien) == [] and "no TEST: PASS" in refusal(alien)
print("ok #5149 a real change, a later FAIL or a stranger's PASS needs a new test")

# 3. the live shape of PR #5133: the review PASS names the OLD head only (no comment names the merged head) - it carries by the same test as the TEST line
def live(head, later=()):
    p = pr(head); p["comments"] = [p["comments"][0], comment(f"Review of PR #7 at head {TESTED[:7]}.\nTEST: T2\nVERDICT: PASS-NOTES small note", "2030-01-02T00:30:00Z"), *later]
    return p
assert sweep(live(MERGED)) == [(7, MERGED)], (sweep(live(MERGED)), R.pr_resume_info(live(MERGED)))
assert refusal(live(MERGED)) == "", refusal(live(MERGED))
info = R.pr_resume_info(live(MERGED)); assert "Review of PR #7" in info["review"] and info["verdict"].startswith("VERDICT: PASS-NOTES"), info   # the body too: the tester level is read from it
assert sweep(live(CHANGED)) == [] and "no review PASS" in refusal(live(CHANGED)), refusal(live(CHANGED))
later_fix = live(MERGED, later=[comment(f"head {TESTED}\nVERDICT: FIX 5 button dead", "2030-01-02T02:00:00Z")])     # only the NEWEST verdict counts
assert sweep(later_fix) == [] and "no review PASS" in refusal(later_fix), R.pr_resume_info(later_fix)
alien = live(MERGED); alien["comments"][1]["author"] = {"login": "stranger"}
assert sweep(alien) == [] and "no review PASS" in refusal(alien)
print("ok #5149 main-only head keeps the review PASS; a real change, a later FIX or a stranger's PASS does not")

# 3b. #5719: a FIX with only script points, done by the runner's script (recorded): the merge step keeps the PASS of the older head; a tester PASS and a model change do not carry
import script_heads as SH
def later(n, text): day(n); return commit("Fix round by script, no model (#4338)", "a.txt", text)
G(origin, "checkout", "-q", "lane/1"); G(origin, "reset", "-q", "--hard", MERGED); SCRIPT = later(4, "MAIN\n2\n3\n4\n5\n6\n7\n8\nPR word\n")
def resumed(head, *more):
    p = live(CHANGED, later=[comment(f"Review of PR #7 at head {MERGED[:7]}.\nVERDICT: FIX WORDING a.txt: \"PR\" -> \"PR word\"", "2030-01-03T01:00:00Z"), *more]); p["headRefOid"] = head
    return R.pr_resume_info(p)
assert resumed(SCRIPT)["verdict"] == "", "no record: a commit message proves nothing"
SH.note(MERGED, SCRIPT, "fix", False, R.RUNS); assert resumed(SCRIPT)["verdict"] == "", "points were left for the model"
SH.note(MERGED, SCRIPT, "fix", True, R.RUNS); got = resumed(SCRIPT)
assert got["verdict"].startswith("VERDICT: PASS-NOTES") and "Review of PR #7" in got["review"] and got["test"] == "", got
assert resumed(SCRIPT, comment(f"Review of PR #7 at head {SCRIPT[:7]}.\nVERDICT: FIX 5 dead", "2030-01-04T01:00:00Z"))["verdict"].startswith("VERDICT: FIX 5"), "the head's own FIX stands"
assert resumed(later(4, "a model wrote this\n"))["verdict"] == "", "a model change on top"
print("ok #5719 the merge step keeps the PASS of a head only scripts changed")

# 4. #5149 cause 1: main merged in, then the runner's own 'Rebuild index.html' commit (mechsync.sync): a one-parent commit of built files only
BUILT = R.mechsync.BUILT
G(origin, "checkout", "-q", "lane/1"); G(origin, "reset", "-q", "--hard", MERGED)
(origin / "oren2" / "cf" / "public").mkdir(parents=True)
def rebuild(day_, text, files=BUILT):
    day(day_)
    for f in files: (origin / f).parent.mkdir(parents=True, exist_ok=True); (origin / f).write_text(text, encoding="utf-8", newline="\n")
    G(origin, "add", "-A"); G(origin, "commit", "-qm", "Rebuild index.html after merging main (#594, #840)"); return G(origin, "rev-parse", "HEAD")
def clean_since(new): return R.mechsync.only_clean_merges(lambda a: R.run(["git", *a], cwd=str(origin))[:2], TESTED, new, "main")
REBUILT = rebuild(3, "built\n")
assert clean_since(REBUILT), "a commit of the built files only is part of a main-only move"
G(origin, "reset", "-q", "--hard", MERGED); MIXED = rebuild(3, "built\n", (*BUILT, "b.txt"))
assert not clean_since(MIXED), "a plain commit that also changes another file is a real change"
print("ok #5149 a rebuild commit of the built files is main-only; with any other file it is not")

# 5. #5149 cause 2: a newer pre-check FIX (no review was started) does not hide the carried review PASS
BOUNCE = R.precheck.verdict_text(["CI check failed: x"])
for at in ("2030-01-02T02:00:00Z", "2030-01-03T01:00:00Z"):      # posted on the old head / on the merged head
    p = live(MERGED, later=[comment(BOUNCE, at)])
    assert sweep(p) == [(7, MERGED)] and refusal(p) == "", (at, R.pr_resume_info(p))
p = live(CHANGED, later=[comment(BOUNCE, "2030-01-04T01:00:00Z")])      # a real change: the bounce stays the head's verdict
assert sweep(p) == [] and R.pr_resume_info(p)["verdict"].startswith("VERDICT: FIX pre-check"), R.pr_resume_info(p)
p = live(MERGED, later=[comment(f"head {TESTED}\nVERDICT: FIX 5 button dead", "2030-01-02T02:00:00Z"), comment(BOUNCE, "2030-01-02T03:00:00Z")])
assert sweep(p) == [] and "no review PASS" in refusal(p), R.pr_resume_info(p)
print("ok #5149 a pre-check bounce is no review: it hides no carried PASS and no real FIX")

# 6. #5149 cause 1: sync() solves a built-file conflict in the merge commit itself (checkout --ours), then commits the rebuild: still a main-only move
def built_conflict(extra=None):
    G(origin, "checkout", "-q", "main"); G(origin, "reset", "-q", "--hard", "main"); G(origin, "checkout", "-qB", "lane/2")
    old = rebuild(2, "lane build\n"); G(origin, "checkout", "-qB", "main2", "main"); rebuild(3, "main build\n"); G(origin, "checkout", "-q", "lane/2")
    subprocess.run(["git", "merge", "--no-edit", "main2"], cwd=origin, capture_output=True)
    for f in BUILT: (origin / f).write_text("lane build\n", encoding="utf-8", newline="\n")
    if extra: (origin / extra).write_text("typed by hand\n", encoding="utf-8", newline="\n")
    G(origin, "add", "-A"); G(origin, "commit", "-qm", "merge")
    return R.mechsync.only_clean_merges(lambda a: R.run(["git", *a], cwd=str(origin))[:2], old, G(origin, "rev-parse", "HEAD"), "main2")
assert built_conflict(), "a conflict only in the built files, solved by the mechanical merge, is a main-only move"
assert not built_conflict("a.txt"), "a hand edit in another file inside the merge commit is a real change"
print("ok #5149 a built-file conflict solved by sync() is main-only; a hand edit in the merge is not")
