"""#1825 model starts per merged PR (after batch 1797 vs the baseline before it) + the once-a-day usage comment on the daily retro issue.
No model, counts only. Run: python3 tools/runner/test_starts_per_pr.py"""
import os, tempfile; RUNS = tempfile.mkdtemp(prefix="runs-test-"); os.environ["RUNNER_RUNS"] = RUNS; os.environ["OREN_TEST"] = "1"
import json, time
from pathlib import Path
import starts_per_pr as S

D = 86400; B = 1_800_000_000      # B = the batch merge
def put(n, count):
    p = Path(RUNS) / str(n); p.mkdir(parents=True, exist_ok=True); (p / "model_starts.json").write_text(json.dumps({"count": count}))
ev = [{"ts": B - 2 * D, "event": "merged", "issue": 1}, {"ts": B - D, "event": "merged", "issue": 2},      # baseline: 4 + 2 starts / 2 PRs = 3.0
      {"ts": B + D, "event": "merged", "issue": 3}, {"ts": B + 2 * D, "event": "merged", "issue": 4}, {"ts": B + 2 * D, "event": "merged", "issue": 5},   # after: 1+2+3 / 3 = 2.0
      {"ts": B + 2 * D, "event": "start", "issue": 6}, {"ts": B + 9 * D, "event": "merged", "issue": 7}]      # outside both windows / not a merge
for n, c in ((1, 4), (2, 2), (3, 1), (4, 2), (5, 3), (7, 9)): put(n, c)

after = S.compute(ev, B, B + 3 * D); base = S.compute(ev, B - 3 * D, B)
assert (after["prs"], after["starts"]) == (3, 6) and after["per_pr"] == 2.0, after
assert (base["prs"], base["starts"]) == (2, 6) and base["per_pr"] == 3.0, base
assert S.compute([], B, B + D)["per_pr"] is None                      # no merges = unknown, never 0
assert S.compute(ev, B + 3 * D, B + 4 * D)["per_pr"] is None
# #3332: rolling window = the last 3 days before `now` (and the 3 days before that); two different dates give two different results
l = S.line(ev, B + 3 * D)
assert "last 3 days" in l and "2.0 (counted 3 of 3 PRs)" in l and "3.0 (counted 2 of 2 PRs)" in l and "unknown" not in l, l
l2 = S.line(ev, B + 9 * D + 1)
assert "9.0 (counted 1 of 1 PRs)" in l2 and l2 != l, l2
assert S.line(ev, B + 30 * D).count("unknown") == 2                  # nothing merged lately: unknown, never 0
assert "unknown" in S.line([], B + 3 * D)

# daily comment: once per date (marker in an existing comment or in the state file), only when the retro issue exists, no play data
calls = []
def fake_gh(*a):
    calls.append(a)
    if a[0] == "issue" and a[1] == "list": return 0, json.dumps([{"number": 77, "title": "Daily retro 2026-12-05"}])
    if a[0] == "api" and "-X" not in a: return 0, "[]"
    return 0, "ok"
(Path(RUNS) / "usage_report.txt").write_text("USAGE 2026-12-04: old\nUSAGE 2026-12-05: week points since 12-05 00:00 3.0/14 | wasted-run minutes 5\n")
r = S.comment_once("2026-12-05", fake_gh, ev, B + 3 * D)
posts = [c for c in calls if "-X" in c and "POST" in c]
assert r and len(posts) == 1, (r, calls)
body = " ".join(posts[0]); assert "<!-- usage-line 2026-12-05 -->" in body and "week points" in body and "old" not in body and "per merged PR" in body, body
calls.clear(); assert S.comment_once("2026-12-05", fake_gh, ev, B + 3 * D) is None and not calls      # state: same date, nothing
os.remove(Path(RUNS) / "starts_per_pr.json")
def gh_has(*a):
    if a[0] == "api" and "-X" not in a: return 0, json.dumps([{"body": "x <!-- usage-line 2026-12-05 --> y"}])
    return fake_gh(*a)
calls.clear(); assert S.comment_once("2026-12-05", gh_has, ev, B + 3 * D) is None      # marker on the issue: deduplicated
assert not [c for c in calls if "POST" in c]
def gh_none(*a): return 0, "[]"
os.remove(Path(RUNS) / "starts_per_pr.json")
assert S.comment_once("2026-12-06", gh_none, ev, B) is None                              # no retro issue yet: retry later
assert not (Path(RUNS) / "starts_per_pr.json").exists()

# #4640: the count is saved in the merged event (`starts`), so it survives the run-folder cleanup
import shutil
sv = [{"ts": B + D, "event": "merged", "issue": 11, "starts": 2}, {"ts": B + D, "event": "merged", "issue": 12, "starts": 0}]
for n in (11, 12): put(n, 7); shutil.rmtree(Path(RUNS) / str(n))                  # (c) folder removed after merge: the saved count is still read
w = S.compute(sv, B, B + 3 * D); assert (w["prs"], w["counted"], w["starts"], w["per_pr"]) == (2, 2, 2, 1.0), w   # a saved 0 is a real 0
# (d) an old merged event with no saved count and no folder is missing, never 0
old = [{"ts": B + D, "event": "merged", "issue": 20}, {"ts": B + D, "event": "merged", "issue": 21}, {"ts": B + D, "event": "merged", "issue": 22, "starts": 3}]
w = S.compute(old, B, B + 3 * D); assert (w["prs"], w["counted"], w["per_pr"]) == (3, 1, None), w     # 1 of 3 < half: unknown
# (a) all present: the average;  (b) exactly half present still reads; fewer than half reads unknown
a = [{"ts": B + D, "event": "merged", "issue": 30 + i, "starts": c} for i, c in enumerate((1, 2, 3))]
assert S.compute(a, B, B + 3 * D)["per_pr"] == 2.0
h = [{"ts": B + D, "event": "merged", "issue": 40, "starts": 4}, {"ts": B + D, "event": "merged", "issue": 41}]
w = S.compute(h, B, B + 3 * D); assert (w["counted"], w["per_pr"]) == (1, 4.0), w
h.append({"ts": B + D, "event": "merged", "issue": 42}); assert S.compute(h, B, B + 3 * D)["per_pr"] is None
# at merge the runner saves the count in the merged event, and it survives the folder cleanup
import runner as R
put(50, 4); R.stat(50, "pack", "merged"); shutil.rmtree(Path(RUNS) / "50")
saved = [json.loads(l) for l in (Path(RUNS) / "stats.jsonl").read_text().splitlines() if '"merged"' in l]
assert saved and saved[-1]["issue"] == 50 and saved[-1]["starts"] == 4, saved
R.stat(51, "pack", "merged"); assert "starts" not in json.loads((Path(RUNS) / "stats.jsonl").read_text().splitlines()[-1])      # no count known: no field (never a 0)
lk = S.line(old, B + 3 * D); assert "unknown (counted 1 of 3 PRs)" in lk and "STARTS: model starts per merged PR" in lk and "| baseline" in lk, lk
print("OK")
