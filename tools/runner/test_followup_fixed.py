"""#3989: a later review round of a PR names the earlier follow-up lines of that PR that are now fixed (by fp id); those lines are struck, an empty
follow-up is closed, nothing else changes, and a bad read never blocks. Run: python3 tools/runner/test_followup_fixed.py"""
import json, os, sys, tempfile
from pathlib import Path
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-fixed-"); os.environ["OREN_TEST"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.argv.append("--dry-run")
import severity as S, runner as R

fails = []
def check(ok, msg):
    if not ok: fails.append(msg)

HEAD = "Rolling list of low-priority review findings.\n\n## Acceptance\n- Each line below is fixed or deliberately dropped.\n\n"
L1 = "- [3/medium] @tools/runner/a.py:2 first point (PR #5) fp:aaaaaaa1 d:2026-12-19"
L2 = "- [4/low] @tools/runner/b.py:3 second point (PR #5) fp:bbbbbbb2 d:2026-12-19"
L3 = "- [4/low] @tools/runner/c.py:4 other PR point (PR #6) fp:ccccccc3 d:2026-12-19"
BODY = HEAD + "\n".join([L1, L2, L3])

# pure: the lines of THIS PR, the FIXED line, the strike
check(S.pr_followup_lines(BODY, 5) == [L1, L2], f"only PR #5's lines: {S.pr_followup_lines(BODY, 5)}")
check(S.pr_followup_lines(BODY, 55) == [] and S.pr_followup_lines(None, 5) == [], "another PR number or no body: none")
check(S.parse_fixed("text\nFIXED: fp:aaaaaaa1 fp:bbbbbbb2\nVERDICT: PASS") == {"aaaaaaa1", "bbbbbbb2"}, "FIXED line read")
check(S.parse_fixed("FINDING: 3 x fp:aaaaaaa1\nVERDICT: PASS") == set() and S.parse_fixed(None) == set(), "fp ids outside a FIXED line are not 'fixed'")
nb, n, left = S.strike_fixed(BODY, {"aaaaaaa1"}, 5)
check(n == 1 and L1 not in nb and L2 in nb and L3 in nb and nb.startswith(HEAD) and left == 2, f"one struck, the rest unchanged: {n} {left}")
nb, n, left = S.strike_fixed(BODY, {"ccccccc3"}, 5)
check(n == 0 and nb == BODY, "a line of another PR is never struck by this PR's round")
nb, n, left = S.strike_fixed(HEAD + L1, {"aaaaaaa1"}, 5)
check(n == 1 and left == 0, "the last line struck: no lines left")

# the prompt of a later round holds the PR's open follow-up lines
calls, rows = [], [{"number": 9, "title": S.followup_title("runner"), "body": BODY}]
state = {"rc": 0}
def fake_gh(*a, **k):
    if "--body-file" in a:       # #5340: read the body file, recorded as --body
        i = a.index("--body-file"); a = (*a[:i], "--body", open(a[i + 1], encoding="utf-8").read(), *a[i + 2:])
    calls.append(a)
    if a[:2] == ("issue", "list"): return state["rc"], json.dumps(rows) if state["rc"] == 0 else ""
    return 0, ""
R.gh = fake_gh
for name, fn in (("local", R.review_prompt), ("remote", R.remote_review_prompt), ("api", R.api_review_prompt)):
    try: p = fn(3, 5)
    except Exception as e: p = f"error {e!r}"
    check("fp:aaaaaaa1" in p and "fp:bbbbbbb2" in p and "fp:ccccccc3" not in p and "FIXED: fp:" in p, f"{name} prompt has PR #5's open follow-up lines and the FIXED instruction")
rows_saved = list(rows); rows[:] = []
check("FIXED: fp:" not in R.review_prompt(3, 5), "no open follow-up lines: no block in the prompt")
rows[:] = rows_saved

# strike on the issue: synthetic review names one -> that line goes, the others stay
calls.clear()
R.strike_followups(5, "FINDING: 4 @x.py:1 new\nFIXED: fp:aaaaaaa1\nVERDICT: PASS")
ed = [c for c in calls if c[:2] == ("issue", "edit")]
check(len(ed) == 1 and ed[0][2] == "9" and L1 not in ed[0][-1] and L2 in ed[0][-1] and L3 in ed[0][-1], f"one line struck from #9: {ed}")
check(not [c for c in calls if c[:2] == ("issue", "close")], "lines left: not closed")

# the last lines struck -> closed with one short comment
calls.clear(); rows[:] = [{"number": 9, "title": S.followup_title("runner"), "body": HEAD + L1 + "\n" + L2}]
R.strike_followups(5, "FIXED: fp:aaaaaaa1 fp:bbbbbbb2\nVERDICT: PASS")
cl = [c for c in calls if c[:2] == ("issue", "close")]
check(len(cl) == 1 and cl[0][2] == "9" and "--comment" in cl[0], f"empty follow-up closed with one comment: {calls}")
check(not [c for c in calls if c[:2] == ("issue", "comment")], "no extra comment besides the close comment")

# nothing named / unreadable list / gh raises -> nothing changes, no raise
rows[:] = [{"number": 9, "title": S.followup_title("runner"), "body": BODY}]
calls.clear(); R.strike_followups(5, "VERDICT: PASS")
check(not calls, f"a round naming nothing reads and writes nothing: {calls}")
calls.clear(); state["rc"] = 1; R.strike_followups(5, "FIXED: fp:aaaaaaa1\nVERDICT: PASS")
check(not [c for c in calls if c[:2] in (("issue", "edit"), ("issue", "close"))], "unreadable list: nothing written")
check("FIXED: fp:" not in R.review_prompt(3, 5), "unreadable list: the prompt has no block, still built")
state["rc"] = 0
def boom(*a, **k): raise RuntimeError("gh down")
R.gh = boom
try: R.strike_followups(5, "FIXED: fp:aaaaaaa1"); R.review_prompt(3, 5); ok = True
except Exception: ok = False
check(ok, "a failing gh never raises (never blocks the merge)")
R.gh = fake_gh

# severity_round hands the review to the striker, also when the review has no FINDING line, and a striker error changes nothing
got = []
v = "VERDICT: PASS"
r = R.severity_round(301, 5, 2, "FIXED: fp:aaaaaaa1\n" + v, v, state_runs=os.environ["RUNNER_RUNS"], striker=lambda pr, rv: got.append((pr, rv)))
check(got and got[0][0] == 5 and "FIXED: fp:aaaaaaa1" in got[0][1] and r["verdict"] == v, f"severity_round calls the striker: {got}")
def bad(pr, rv): raise RuntimeError("x")
r = R.severity_round(302, 5, 2, "FIXED: fp:aaaaaaa1\n" + v, v, state_runs=os.environ["RUNNER_RUNS"], striker=bad)
check(r["verdict"] == v, "a striker error never changes the verdict")

print("FAIL: " + "; ".join(fails) if fails else "ok test_followup_fixed")
sys.exit(1 if fails else 0)
