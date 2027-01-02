"""#4340 (factory 10x step 5a): at plan or filing time a task estimated above about 150 changed lines (#6814, was 200) is split into ordered issues of at most about 150 lines,
with Blocked by lines; a task that cannot be split says why in one line; the measure reads first-pass rate by size and the share of PRs above 150 lines.
Run: python3 tools/runner/test_split_plan.py"""
import os, sys
os.environ["OREN_TEST"] = "1"
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import split_plan as SP

PTS = ["the parser reads the new field", "the runner uses the field", "the board shows the field", "a test covers the field", "docs name the field", "the log line names it"]

# ---- 1. Acceptance test: a plan estimate of 450 lines produces a split into 3 ordered issues
parts = SP.split("Big task", PTS, 450)
assert len(parts) == 3, len(parts)
assert [p["title"] for p in parts] == ["Big task (part 1 of 3)", "Big task (part 2 of 3)", "Big task (part 3 of 3)"], [p["title"] for p in parts]
assert all(p["est_lines"] <= 150 for p in parts), [p["est_lines"] for p in parts]
assert sum(p["est_lines"] for p in parts) == 450
# every point lands in exactly one part, in the original order
got = [a for p in parts for a in p["acceptance"]]
assert got == PTS, got
assert all(p["acceptance"] for p in parts)
# order: part 1 is not blocked; part k is blocked by part k-1 (numbers are filled in at filing time)
assert parts[0]["blocked_by"] is None and parts[1]["blocked_by"] == 1 and parts[2]["blocked_by"] == 2, [p["blocked_by"] for p in parts]

# ---- 2. filing in order writes the real Blocked by numbers
filed = []
def fake_file(title, body):
    n = 900 + len(filed); filed.append((n, title, body)); return n
nums = SP.file_parts(parts, fake_file)
assert nums == [900, 901, 902], nums
assert "Blocked by:" not in filed[0][2]
assert "Blocked by: #900" in filed[1][2] and "Blocked by: #901" in filed[2][2], [f[2] for f in filed]
assert "## Acceptance" in filed[0][2] and PTS[0] in filed[0][2]
assert "Part 2 of 3" in filed[1][2]

# ---- 3. at or under the limit: one issue, no split, no line
one = SP.split("Small task", PTS[:2], 150)
assert len(one) == 1 and one[0]["title"] == "Small task" and one[0]["blocked_by"] is None and "cannot_split" not in one[0], one

# ---- 4. a task that cannot be split says why in one line on the issue
c = SP.split("One file rewrite", PTS[:3], 450, cannot_split="one schema change that must land in one commit")
assert len(c) == 1 and c[0]["cannot_split"] == "one schema change that must land in one commit"
SP.file_parts(c, fake_file)
assert "Cannot split: one schema change that must land in one commit" in filed[-1][2], filed[-1][2]
assert filed[-1][2].count("Cannot split:") == 1
# too few points for the parts and no reason given: refused (the planner must split the points or say why)
try: SP.split("Two points", PTS[:2], 450); raise SystemExit("expected ValueError")
except ValueError as e: assert "Cannot split" in str(e), e
# a reason that is not one line is refused
try: SP.split("x", PTS[:1], 450, cannot_split="a\nb"); raise SystemExit("expected ValueError")
except ValueError: pass

# ---- 5. the measure: first-pass rate by size bucket, and the share of worker PRs above 150 lines (the merged event's size field)
EV = [
    {"event": "work_merged", "task": 1, "detail": {"lines": 40}},
    {"event": "work_merged", "task": 2, "detail": {"lines": 250}},
    {"event": "work_merged", "task": 3, "detail": {"lines": 250}},
    {"event": "work_merged", "task": 4, "detail": {"lines": 500}},
    {"event": "work_merged", "task": 5, "detail": {}},                       # no size known: not counted
    {"event": "review_done", "task": 1, "detail": {"verdict": "pass", "kind": "review"}},
    {"event": "review_done", "task": 2, "detail": {"verdict": "fix", "kind": "review"}},
    {"event": "review_done", "task": 2, "detail": {"verdict": "pass", "kind": "re-review"}},
    {"event": "review_done", "task": 3, "detail": {"verdict": "notes", "kind": "review"}},
    {"event": "review_done", "task": 4, "detail": {"verdict": "fix", "kind": "review"}},
]
m = SP.measure(EV)
assert m["prs"] == 4 and m["above"] == 3 and m["share_above"] == 0.75, m
assert m["buckets"]["<50"] == {"n": 1, "first_pass": 1}, m["buckets"]
assert m["buckets"]["150-300"] == {"n": 2, "first_pass": 1}, m["buckets"]
assert m["buckets"]["300-600"] == {"n": 1, "first_pass": 0}, m["buckets"]
line = SP.measure_line(m)
assert "150-300 50%" in line and "300-600 0%" in line and "above 150: 75%" in line, line

# ---- 5b. (#4950) a PURPLE first review (an owner question, nothing wrong in the code) counts as first-pass; backfilled review_done events
# carry no task (journal_merges.backfill_reviews -> on_review without task), so they are left out, and the doc says so
m2 = SP.measure([{"event": "work_merged", "task": 7, "detail": {"lines": 30}}, {"event": "review_done", "task": 7, "detail": {"verdict": "purple", "kind": "review"}},
                 {"event": "work_merged", "task": 8, "detail": {"lines": 30}}, {"event": "review_done", "detail": {"verdict": "fix", "kind": "review", "pr": 1}}])
assert m2["buckets"]["<50"] == {"n": 1, "first_pass": 1}, m2
assert "backfill" in SP.measure.__doc__ and "no task" in SP.measure.__doc__, SP.measure.__doc__

# ---- 5c. (#4950) --file: a refusal on a later part names the numbers already filed (so they are not orphaned)
filed2 = []
def flaky_file(title, body):
    if len(filed2) == 2: raise RuntimeError("file.py refused: duplicate")
    filed2.append(title); return 700 + len(filed2)
try: SP.file_parts(parts, flaky_file); raise SystemExit("expected PartialFiling")
except SP.PartialFiling as e:
    assert e.filed == [701, 702] and e.part == 3, (e.filed, e.part)
    assert "#701 #702" in str(e) and "part 3 of 3" in str(e) and "duplicate" in str(e), str(e)
import io, contextlib
SP._file_via_tool = flaky_file; filed2.clear(); err = io.StringIO()
with contextlib.redirect_stderr(err): rc = SP.main(["plan", "--title", "Big task", "--est", "450", "--file"] + sum((["--point", p] for p in PTS), []))
assert rc == 1 and "#701 #702" in err.getvalue(), (rc, err.getvalue())

# ---- 6. the rule is written in the places the planner and the inbox read
root = Path(__file__).resolve().parents[2]
models = (root / "docs/agents/models.md").read_text(encoding="utf-8")
assert "~150 changed lines" in models and "split_plan.py" in models
for f in ("desks.py", "recover.py"):
    t = (root / "tools/runner" / f).read_text(encoding="utf-8"); assert "150 lines" in t and "two unrelated goals" in t and "--after-first" in t and "8+ items" not in t, f
assert "two unrelated goals" in models and "8+ items" not in models
# #5282: a task expected to change more than 10 files is split too, or says why not
parts = SP.split("t", ["a", "b", "c"], 100, est_files=25)
assert len(parts) == 3 and all(p["est_files"] <= 10 for p in parts), parts
assert len(SP.split("t", ["a"], 100, est_files=10)) == 1
assert SP.split("t", ["a"], 100, "one rename", est_files=40)[0]["cannot_split"] == "one rename"
try: SP.split("t", ["a"], 100, est_files=11); raise AssertionError("11 files and one point must ask for a reason")
except ValueError as e: assert "Cannot split" in str(e)

# ---- 7. #6814: the limit is 150, the parts carry their estimate, --after-first = one shared part and then parallel ones, the estimate goes to the merged event
assert SP.MAX_LINES == 150 and len(SP.split("t", PTS, 151)) == 2
par = SP.split("Big task", PTS, 450, after_first=True)
assert [p["blocked_by"] for p in par] == [None, 1, 1], par
filed.clear(); SP.file_parts(par, fake_file)
assert "Blocked by: #900" in filed[1][2] and "Blocked by: #900" in filed[2][2] and "#901" not in filed[2][2], filed
assert [SP.est_of(f[2]) for f in filed] == [p["est_lines"] for p in par]
for t, n in (("Size: ~1,200 lines", 1200), ("Size: ~150-200 lines", 200), ("Size: 150 to 200 lines", 200), ("**Size:** ~300 lines", 300), ("- Size: ~300 lines", 300), ("Size: ~300 changed lines", 300), ("Size: about 40 lines", 40)): assert SP.est_of("x\n" + t) == n, t
assert SP.est_of("Size: big") is None
assert SP.est_of("Size: ~40 lines\nx\n size: 120 lines") == 120 and SP.est_of("Font size: 40 lines") is None and SP.est_of(None) is None
cache = [{"number": 5, "body": "x\nSize: ~80 lines\n"}, {"number": 6, "body": None}]
assert SP.merged_est(5, cache) == {"est": 80} and SP.merged_est(6, cache) == SP.merged_est(7, cache) == SP.merged_est(5, None) == SP.merged_est(5, 3) == {}
import tempfile, json, journal_events as JE
_r = Path(tempfile.mkdtemp()); JE.on_stat(_r, 77, "pack", "merged", {"by": "runner", "lines": 90, "files": 2, "est": 80})
_ev = [json.loads(l) for f in _r.rglob("*.jsonl") for l in f.read_text(encoding="utf-8").splitlines()]
assert any(e.get("task") == 77 and e["detail"].get("lines") == 90 and e["detail"].get("est") == 80 for e in _ev), _ev
m = SP.measure([{"event": "work_merged", "task": 1, "detail": {"lines": 100, "est": 50}}, {"event": "work_merged", "task": 2, "detail": {"lines": 30}}])
assert m["est_n"] == 1 and m["est_ratio"] == 2.0 and "median 2.0 (n=1)" in SP.measure_line(m), m

print("test_split_plan: OK")
