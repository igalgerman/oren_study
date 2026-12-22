"""#4338: narrow fix rounds. The fix run gets only the review points and the PR diff (nothing else of the task); wording and CI-rule points are fixed by a
script (no model); the before/after measure and the quality guard read stats events. Pure functions, fake git. Run: python3 tools/runner/test_narrow_fix.py"""
import json, os, sys, tempfile
os.environ["OREN_TEST"] = "1"
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import narrow_fix as NF

# ---- 1. a fake fix run prompt holds the points and the diff and nothing else of the task
ISSUE_BODY = "## Problem\nSECRET-HISTORY-TALK\n\n## Acceptance\n- ACCEPT-POINT-ZETA\n"
ISSUE_TITLE = "TITLE-OMEGA of the task"
POINTS = "Review text.\nVERDICT: FIX make the regex anchor at line start in tools/runner/a.py"
DIFF = "diff --git a/tools/runner/a.py b/tools/runner/a.py\n--- a/tools/runner/a.py\n+++ b/tools/runner/a.py\n@@ -1 +1 @@\n-X = re.compile('a')\n+X = re.compile('ab')\n"
p = NF.prompt(7, POINTS, DIFF, "lane/7", pr=70, repo="o/r", remote="origin", main="main")
assert "make the regex anchor at line start" in p and "X = re.compile('ab')" in p, p
for gone in ("SECRET-HISTORY-TALK", "ACCEPT-POINT-ZETA", "TITLE-OMEGA", "worker-sheet", "view.py issue"):
    assert gone not in p, (gone, p)
assert p.index("make the regex anchor") < p.index("re.compile('ab')"), "points first, then the diff"
assert "lane/7" in p and "RESULT: DONE" in p and "PR #70" in p
# a huge diff is capped (the points are never lost)
big = NF.prompt(7, POINTS, "+x\n" * 50000, "lane/7", pr=70)
assert len(big) < NF.DIFF_CAP + 4000 and "make the regex anchor" in big and "diff cut" in big, len(big)
# an empty diff: the run is told to read it itself
assert "git diff" in NF.prompt(7, POINTS, "", "lane/7")
try: NF.prompt(7, "VERDICT: FIX", DIFF, "lane/7"); raise SystemExit("an empty point list must raise")
except ValueError: pass

# ---- 2. split: script points vs model points
pre = "VERDICT: FIX pre-check (no review was started): only one of oren2/index.html and oren2/cf/public/index.html changed: run build_talents.py and commit both; the PR body has no `Fixes #7` line"
s = NF.split(pre, 7)
assert s["actions"] == [{"kind": "rebuild"}, {"kind": "fixes_line", "issue": 7}] and s["rest"] == "", s
mixed = "VERDICT: FIX pre-check (no review was started): the PR body has no `Fixes #7` line; no test in the PR: code changed (a.py) and no test file; add the test"
s = NF.split(mixed, 7)
assert s["actions"] == [{"kind": "fixes_line", "issue": 7}] and "no test in the PR" in s["rest"] and "Fixes #7" not in s["rest"], s
# a wording point in the exact replace shape is a script point; a vague wording note stays with the model
word = 'Good.\nVERDICT: FIX WORDING tools/runner/a.py: "recieve" -> "receive"; fix the off-by-one in count()'
s = NF.split(word, 7)
assert s["actions"] == [{"kind": "wording", "path": "tools/runner/a.py", "old": "recieve", "new": "receive"}], s
assert "off-by-one" in s["rest"] and "recieve" not in s["rest"], s
s = NF.split("VERDICT: FIX please reword the docstring of f()", 7)
assert s["actions"] == [] and "reword" in s["rest"], s
# a red CI check is a model point (its cause is unknown to a script); a conflict too
s = NF.split("VERDICT: FIX pre-check (no review was started): CI check failed: tools (reproduce: python3 tools/run_tool_tests.py)", 7)
assert s["actions"] == [] and "CI check failed" in s["rest"], s
# a path that leaves the checkout is never edited by the script
s = NF.split('VERDICT: FIX WORDING ../x.py: "a" -> "b"', 7)
assert s["actions"] == [], s

# ---- 3. the wording edit (pure) and the PR body line (pure)
assert NF.apply_wording("we recieve it; recieve", "recieve", "receive") == ("we receive it; receive", 2)
assert NF.apply_wording("nothing", "recieve", "receive") == ("nothing", 0)
assert NF.body_with_fixes("Summary\n", 7, "o/r") == "Summary\n\nFixes o/r#7\n"
assert NF.body_with_fixes("", 7) == "Fixes #7\n"

# ---- 4. run the script actions in a worktree with a fake git (no model)
wt = Path(tempfile.mkdtemp(prefix="nf-wt-")); (wt / "tools/runner").mkdir(parents=True); (wt / "tools/runner/a.py").write_text("x = 'recieve'\n", encoding="utf-8")
calls = []
def git(args):
    calls.append(args)
    return (0, "abc1234\n") if args[:1] == ["rev-parse"] else (0, "")
body = {}
res = NF.run_actions([{"kind": "wording", "path": "tools/runner/a.py", "old": "recieve", "new": "receive"}, {"kind": "fixes_line", "issue": 7}],
                     str(wt), git, "lane/7", remote="origin", rebuild=lambda: (0, ""), get_body=lambda: "Summary", set_body=lambda b: body.setdefault("b", b) and True,
                     info=lambda i: {"labels": [], "body": ""})
assert (wt / "tools/runner/a.py").read_text(encoding="utf-8") == "x = 'receive'\n"
assert any("commit" in c for c in calls) and ["push", "origin", "HEAD:lane/7"] in calls, calls
assert body["b"].endswith("Fixes #7\n") and res["done"] == 2 and not res["failed"], res
# #4870: a main-red issue (or a live/owner Acceptance step) gets `Refs #n`, never `Fixes #n` (#4037)
body.clear()
res = NF.run_actions([{"kind": "fixes_line", "issue": 7}], str(wt), git, "lane/7", get_body=lambda: "Summary", set_body=lambda b: body.setdefault("b", b) and True,
                     repo="o/r", info=lambda i: {"labels": ["main-red"], "body": ""})
assert body["b"] == "Summary\n\nRefs o/r#7\n" and res["done"] == 1, (body, res)
body.clear()
NF.run_actions([{"kind": "fixes_line", "issue": 7}], str(wt), git, "lane/7", get_body=lambda: "", set_body=lambda b: body.setdefault("b", b) and True,
               info=lambda i: {"labels": [], "body": "## Acceptance\n- [ ] a live read shows the line\n"})
assert body["b"] == "Refs #7\n", body
body.clear()
NF.run_actions([{"kind": "fixes_line", "issue": 7}], str(wt), git, "lane/7", get_body=lambda: "", set_body=lambda b: body.setdefault("b", b) and True, info=lambda i: None)
assert body["b"] == "Fixes #7\n", "an unreadable issue keeps the old Fixes line"
# a wording text that is not in the file: that action fails, nothing is pushed for it
calls.clear()
res = NF.run_actions([{"kind": "wording", "path": "tools/runner/a.py", "old": "NOT-THERE", "new": "y"}], str(wt), git, "lane/7")
assert res["done"] == 0 and res["failed"] and not any(c[:1] == ["push"] for c in calls), (res, calls)

# ---- 5. the flag and the guard file
runs = Path(tempfile.mkdtemp(prefix="nf-runs-"))
assert NF.on({}, runs) and not NF.on({"fix_narrow": False}, runs)
NF.write_guard(runs, off=True, why="test")
assert not NF.on({}, runs) and json.loads((runs / NF.GUARD_FILE).read_text())["off"] is True

# ---- 6. the measure and the quality guard over stats events
H = 3600
def ev(issue, event, ts, **k): return {"issue": issue, "event": event, "ts": ts, **k}
EV = [
    ev(1, "start", 0), ev(1, "review_fix", 1 * H), ev(1, "fix_done", 2 * H, model="sonnet", input=100_000, output=100_000, cache_read=1_000_000), ev(1, "merged", 3 * H),
    ev(2, "start", 0), ev(2, "review_fix", H), ev(2, "fix_done", H, model="opus", input=100_000, output=0, cache_read=0), ev(2, "review_fix", 2 * H),
    ev(2, "fix_done", 2 * H, fix_session="script", model="", input=0, output=0, cache_read=0), ev(2, "merged", 5 * H),
    ev(3, "start", 0), ev(3, "review_pass", H), ev(3, "merged", 2 * H),
]
m = NF.measure(EV, 0, 10 * H)
assert m["rounds"] == 3 and m["model_rounds"] == 2 and m["script_rounds"] == 1, m
# sonnet round: (0.1 + 0.1 + 0.1 x 1.0 cache) M x 1 = 0.3 M; opus round: 0.1 M x 2 = 0.2 M; the script round costs no model
assert abs(m["weighted_m_per_round"] - 0.25) < 1e-9, m
assert m["median_cycle_h_with_fix"] == 4.0, m                       # issue 1: 3 h, issue 2: 5 h (issue 3 had no fix)
assert abs(m["second_fix_share"] - 100 / 3) < 1e-6, m               # issue 2's first round was followed by a second FIX
assert "0.25" in NF.measure_line(m) and "4.0" in NF.measure_line(m)
# #4870: also per fix round (script rounds included), comparable with the 0.7-0.8 baseline: 0.5 M over 3 rounds
assert abs(m["weighted_m_per_fix_round"] - 0.5 / 3) < 1e-9, m
assert "0.17 M per fix round" in NF.measure_line(m), NF.measure_line(m)

# the guard: 30 rounds before the switch with 10 percent second FIX, 30 after
def rounds(t0, n, second, last=False):
    """n issues with one FIX round each; `second` of them (the first ones, or the last ones) get a second FIX right after."""
    out = []
    for j in range(n):
        i = n - 1 - j if last else j
        iss = 1000 + t0 + i
        out += [ev(iss, "review_fix", t0 + i * 10), ev(iss, "fix_done", t0 + i * 10 + 1)]
        if j < second: out += [ev(iss, "review_fix", t0 + i * 10 + 2), ev(iss, "fix_done", t0 + i * 10 + 3)]
    return out
before = rounds(0, 30, 3, last=True)                                                     # the 30 rounds before the switch: 3 of 30 = 10 percent
assert NF.guard(before + rounds(10_000, 20, 2), 5_000)["decision"] == "wait"          # fewer than 30 rounds after the switch
assert NF.guard(before + rounds(10_000, 30, 4), 5_000)["decision"] == "keep"           # 4 of 30 = 13 percent: within 5 points
g = NF.guard(before + rounds(10_000, 30, 5), 5_000)
assert g["decision"] == "revert" and round(g["before"]) == 10 and round(g["after"]) == 17, g                                                    # risen by more than 5 points
# the CLI guard step writes the flag file that switches narrow rounds off
runs2 = Path(tempfile.mkdtemp(prefix="nf-runs2-"))
(runs2 / "stats.jsonl").write_text("\n".join(json.dumps(e) for e in before + rounds(10_000, 30, 8)), encoding="utf-8")
NF.write_guard(runs2, off=False, why="switched on", since=5_000)
assert NF.main(["guard", "--runs", str(runs2)]) == 0 and not NF.on({}, runs2)
assert NF.main(["--bogus"]) == 2
import contextlib, io
with contextlib.redirect_stdout(io.StringIO()): assert NF.main(["measure", "--days", "abc", "--runs", str(runs2)]) == 2, "#4870: a bad --days is exit 2, no traceback"
# #4870: a broken guard is logged, never silently swallowed
_g = NF.guard
NF.guard = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("guard-broke"))
NF.write_guard(runs2, off=False, why="on again", since=5_000)
with contextlib.redirect_stderr(io.StringIO()) as err: assert NF.check_guard(runs2) is None
assert "guard-broke" in err.getvalue(), err.getvalue()
NF.guard = _g
bad = Path(tempfile.mkdtemp(prefix="nf-bad-")) / "a-file"; bad.write_text("x")
with contextlib.redirect_stderr(io.StringIO()) as err: NF.mark_since(bad)
assert "mark_since" in err.getvalue(), err.getvalue()
print("ok test_narrow_fix")
