"""#4817/#5431: the retro counts a dirty PR as a symptom ('no resolve run') only when it is not held on purpose: its .runs/conflict_skips.json line
is one of #5430's two reasons (waiting out the 3 hours / the owner said no or not now), or its issue is parked; held ones get their own line.
An owner label alone holds nothing, with or without the file. Run: python3 tools/runner/test_nightly_dirty.py"""
import os, sys, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
os.environ["OREN_TEST"] = "1"
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.argv.append("--dry-run")
import nightly as N

def pr(n, labels=(), auto=None, issue=None, repo=""):
    return {"number": n, "mergeable": "CONFLICTING", "labels": [{"name": l} for l in labels], "autoMergeRequest": auto,
            "headRefName": f"lane/{issue or n}", "body": "", "repo": repo}

OWNER = "waits for the owner's merge-OK"
import conflicts as C
WAIT, NO = C.SKIP_HELD_WAIT, C.SKIP_DECLINED

# 1. #5431: the two #5430 reasons and the parked line are held with their reason; an owner label with any other reason, or none, is a symptom
prs = [pr(1, labels=["owner-merge"]), pr(2, labels=["no-automerge"]), pr(3, labels=["owner-merge"]), pr(4), pr(5, labels=["owner-merge"], issue=50),
       pr(14, labels=["owner-merge"])]
skips = {"1": WAIT, "2": NO, "3": OWNER, "4": "issue parked", "14": "a resolve round is still running"}
sym, held = N.dirty_split(prs, skips)
assert sym == [3, 5, 14], sym
assert held == [(1, WAIT), (2, NO), (4, "issue parked")], held

# 2. an issue with a parked label (manual / later) holds its PR whatever the skip line says
sym, held = N.dirty_split([pr(6, issue=60)], {"6": "no review PASS and no auto-merge (last verdict: none)"}, parked={60})
assert sym == [] and held == [(6, "issue parked")], (sym, held)

# 3. #5431: no skip file (the cloud retro): a labelled PR is a symptom, unless its issue is parked
sym, held = N.dirty_split([pr(7, labels=["owner-merge"]), pr(8, labels=["owner-merge"], auto={"x": 1}), pr(15, labels=["owner-merge"], issue=150)], None, parked={150})
assert sym == [7, 8] and held == [(15, "issue parked")], (sym, held)

# 4. clean PRs are not counted at all; GAME PRs use their game:<n> key
clean = dict(pr(9), mergeable="MERGEABLE")
sym, held = N.dirty_split([clean, pr(10, repo="o/game")], {"game:10": NO})
assert sym == [] and held == [(10, NO)], (sym, held)

# 5. the two retro lines
txt = N.dirty_lines([2, 3], [(1, OWNER), (4, "issue parked")])
assert txt.splitlines() == ["DIRTY PRs with no resolve run (symptom, #4817): 2 (#2, #3)",
                            f"DIRTY PRs held on purpose (not counted): #1 {OWNER}; #4 issue parked"], txt
assert N.dirty_lines([], []).splitlines() == ["DIRTY PRs with no resolve run (symptom, #4817): 0",
                                              "DIRTY PRs held on purpose (not counted): none"]

# 6. the REST reader (no GraphQL in the cloud): the state from the single-PR read, parked from the label lists
def api(path):
    if path.endswith("pulls?state=open&per_page=100"):
        return [{"number": 11, "head": {"ref": "lane/110"}, "labels": [], "auto_merge": None, "body": ""},
                {"number": 12, "head": {"ref": "lane/120"}, "labels": [], "auto_merge": None, "body": ""},
                {"number": 13, "head": {"ref": "lane/130"}, "labels": [{"name": "owner-merge"}], "auto_merge": None, "body": ""}]
    if "/pulls/" in path: return {"mergeable_state": "clean" if path.endswith("/12") else "dirty"}
    if "labels=later" in path: return [{"number": 110}]
    return []
N.R.RUNS = Path(tempfile.mkdtemp())   # no skip file here
import projects as P, json as _j
_rf, _cr = P.repo_for, P.code_repo
P.repo_for = P.code_repo = lambda name, reg=None: "o/i"      # one repo for both projects
got = N.dirty_lines_now(api)
assert got.splitlines() == ["DIRTY PRs with no resolve run (symptom, #4817): 1 (#13)",
                            "DIRTY PRs held on purpose (not counted): #11 issue parked"], got
# 7. #4870: dirty GAME-repo PRs are read too (their skips are keyed game:<n>); one repo for both projects = read once
P.repo_for = P.code_repo = lambda name, reg=None: {"infra": "o/i", "game": "o/g"}[name]
seen = []
def api2(path):
    seen.append(path)
    if path == "repos/o/g/pulls?state=open&per_page=100": return [{"number": 21, "head": {"ref": "lane/210"}, "labels": [], "auto_merge": None, "body": ""}]
    if path == "repos/o/i/pulls?state=open&per_page=100": return [{"number": 21, "head": {"ref": "lane/211"}, "labels": [], "auto_merge": None, "body": ""}]
    if "/pulls/" in path: return {"mergeable_state": "dirty"}
    return []
(N.R.RUNS / "conflict_skips.json").write_text(_j.dumps({"game:21": NO}), encoding="utf-8")
got = N.dirty_lines_now(api2)
assert got.splitlines() == ["DIRTY PRs with no resolve run (symptom, #4817): 1 (#21)", f"DIRTY PRs held on purpose (not counted): #21 {NO}"], got
# 7b. #4870 (fp fd0ba1cd): parked issues are per repo: a parked INFRA issue #210 does not hold the GAME PR on lane/210, a parked GAME issue does
(N.R.RUNS / "conflict_skips.json").unlink()
def api3(path, parked_in):
    if path == f"repos/{parked_in}/issues?state=open&labels=later&per_page=100": return [{"number": 210}]
    return [] if "/issues?" in path else api2(path)
got = N.dirty_lines_now(lambda p: api3(p, "o/i"))
assert got.splitlines()[0] == "DIRTY PRs with no resolve run (symptom, #4817): 2 (#21, #21)", got
got = N.dirty_lines_now(lambda p: api3(p, "o/g"))
assert got.splitlines() == ["DIRTY PRs with no resolve run (symptom, #4817): 1 (#21)", "DIRTY PRs held on purpose (not counted): #21 issue parked"], got
sym, held = N.dirty_split([pr(5, issue=50, repo="o/g")], {}, parked={50})
assert sym == [5] and held == [], "a plain number is an infra issue; a game PR needs ('o/g', n)"
sym, held = N.dirty_split([pr(5, issue=50, repo="o/g")], {}, parked={("o/g", 50)})
assert sym == [] and held == [(5, "issue parked")], (sym, held)
P.repo_for = P.code_repo = lambda name, reg=None: "o/i"; seen.clear(); N.dirty_lines_now(api2)
assert sum(x.endswith("pulls?state=open&per_page=100") for x in seen) == 1, seen
P.repo_for, P.code_repo = _rf, _cr
def broken(path): raise RuntimeError(path)
assert N.dirty_lines_now(broken) == ""
# 8. #5431: the cloud task's sentence states the rule: an owner label alone no longer holds a PR
doc = (Path(__file__).resolve().parents[2] / "docs" / "agents" / "cloud-tasks.md").read_text(encoding="utf-8")
sent = doc[doc.index("#4817: a symptom about dirty PRs"):]
for part in ("an owner label alone does not hold", "3 hours", "no / not now", "parked", "with no file"):
    assert part in sent, f"cloud-tasks.md #4817 sentence misses {part!r}"
assert OWNER not in sent, "cloud-tasks.md still names the old held reason"
print("test_nightly_dirty: OK")
