"""#3274: a refused (node limit) open-PR list read is retried once on the small form, never read as "no PRs". Run: python3 tools/runner/test_pr_list.py"""
import json, os, re, sys
os.environ["OREN_TEST"] = "1"
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import pr_list as PL, mergegap, conflicts, red_stale, name_redo

LIMIT = 500_000
SIZE = {"comments": 100, "commits": 100, "files": 100, "statusCheckRollup": 100}     # a large fake PR: nodes per connection
def nodes(fields, n_prs):
    return n_prs + n_prs * sum(SIZE[f] for f in fields if f in SIZE) * 25      # each connection node carries an author connection etc.

def fake_gh(n=100, calls=None):
    """A GitHub that refuses a list asking for too many nodes; a per-PR view is always small."""
    def gh(*a, **k):
        if calls is not None: calls.append(a)
        f = a[a.index("--json") + 1].split(",")
        if a[:2] == ("pr", "list"):
            if nodes(f, n) > LIMIT: return 1, "GraphQL: Query exceeds the node limit of 500,000"
            return 0, json.dumps([{x: ([] if x in SIZE else i) for x in f} | {"number": i} for i in range(1, n + 1)])
        if a[:2] == ("pr", "view"):
            return 0, json.dumps({x: [{"path": "a"}] if x == "files" else [] for x in f})
        return 1, "?"
    return gh

# 1. the full read of many PRs is refused; the helper answers from the small form + per-PR heavy reads, with every asked field
calls = []; PL._small["until"] = 0
prs = PL.read(fake_gh(100, calls), mergegap.FIELDS)
assert prs is not None and len(prs) == 100, "refused list read must be retried, not lost"
assert all(set(mergegap.FIELDS.split(",")) <= set(p) for p in prs), "callers still get labels, checks, comments, files, mergeable, auto-merge"
lists = [c for c in calls if c[:2] == ("pr", "list")]
assert len(lists) == 2, ("one refused full read + ONE retry", len(lists))
assert nodes([f for f in lists[-1][-1].split(",")], 100) <= LIMIT, "the retry asks for no more nodes than the limit"
assert not set(lists[-1][-1].split(",")) & set(PL.HEAVY), "the small form asks for no connection"

# 2. after a refusal the small form is used directly (no refused call per tick)
calls.clear(); PL.read(fake_gh(100, calls), mergegap.FIELDS)
assert [c for c in calls if c[:2] == ("pr", "list")][0][-1] and len([c for c in calls if c[:2] == ("pr", "list")]) == 1, "no refused read repeated"
# ... and the full form comes back later
calls.clear(); PL.read(fake_gh(3, calls), mergegap.FIELDS, now=PL._small["until"] + 1)
assert any("comments" in c[-1] for c in calls if c[:2] == ("pr", "list")), "full form tried again after the pause"

# 3. unreadable is None, never []
PL._small["until"] = 0
assert PL.read(lambda *a, **k: (1, "boom"), mergegap.FIELDS) is None
PL._small["until"] = 0
bad = lambda *a, **k: (1, "x") if a[:2] == ("pr", "view") else fake_gh(100)(*a)
assert PL.read(bad, mergegap.FIELDS) is None, "a PR whose heavy fields cannot be read makes the read unreadable"
assert PL.read(lambda *a, **k: (0, "not json"), "number,labels") is None
assert PL.read(lambda *a, **k: (0, "[]"), "number,labels") == [], "a real empty list stays empty"

# 4. small field list: one call, no per-PR reads
calls.clear(); PL._small["until"] = 0
PL.read(fake_gh(5, calls), "number,labels,headRefOid")
assert len(calls) == 1

# 5. every caller goes through the helper (none keeps its own raw open-PR list with heavy fields)
for f in ("mergegap.py", "automerge_check.py", "conflicts.py", "name_redo.py", "watchdog.py"):
    src = (HERE / f).read_text(encoding="utf-8")
    assert not re.search(r'"pr", "list"[^\n]*"--json", (FIELDS|mergegap\.FIELDS|red_stale\.FIELDS|"number,files")', src), f
    assert "pr_list" in src, f
# 6. no open-PR list in any runner module asks for a heavy connection outside the helper (the watchdog reads too: check_lanes, Tier R sweep, review gap)
HEAVY = set(PL.HEAVY)
bad = []
for f in sorted(HERE.glob("*.py")):
    if f.name.startswith("test_") or f.name == "pr_list.py": continue
    for i, l in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
        if not re.search(r'"pr",\s*"list"', l) or "closed" in l or "merged" in l: continue
        m = re.search(r'"--json",\s*"([^"]+)"', l)
        names = set(m[1].split(",")) if m else set()
        if names & HEAVY or re.search(r'--json",\s*[A-Za-z_.]*FIELDS', l): bad.append(f"{f.name}:{i}")
assert not bad, ("open-PR list reads with heavy fields outside pr_list.read", bad)

# 7. repo= : exactly one --repo on the list and on every per-PR view
calls = []; PL._small["until"] = 0
assert PL.read(fake_gh(100, calls), mergegap.FIELDS, repo="o/r") is not None
assert all(c.count("--repo") == 1 for c in calls if c[:2] in (("pr", "list"), ("pr", "view"))), calls
print("ok #3274 PR list read: refused -> small form, unreadable != empty")
