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
