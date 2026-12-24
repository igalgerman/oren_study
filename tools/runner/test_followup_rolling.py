"""#4312: one rolling follow-up issue per area, a still-true read, the cap at every level, the 7-day cleanup.
Run: python3 tools/runner/test_followup_rolling.py"""
import json, os, sys, tempfile
from pathlib import Path
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-followup-"); os.environ["OREN_TEST"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.argv.append("--dry-run")
import severity as S, runner as R, nightly as N

fails = []
def check(ok, msg):
    if not ok: fails.append(msg)

calls, openrows = [], []
cmdline = []                 # #5340: the longest argument list of each write, as gh would get it on the command line
def fake_gh(*a, **k):
    if "--body-file" in a:       # the body as GitHub would read it; recorded as --body so the checks below read it
        i = a.index("--body-file")
        cmdline.append(sum(map(len, a)))
        a = (*a[:i], "--body", Path(a[i + 1]).read_text(encoding="utf-8"), *a[i + 2:])
    elif a[:2] != ("issue", "list"): cmdline.append(sum(map(len, a)))
    calls.append(a)
    if a[:2] == ("issue", "list"): return 0, json.dumps(openrows)
    return 0, "https://github.com/x/y/issues/9"
R.gh = fake_gh; N.gh = fake_gh
F = S.parse_findings
writes = lambda: [c for c in calls if c[:2] in (("issue", "create"), ("issue", "edit"))]

# 1. two PRs in the same area -> ONE issue (created by PR 1, appended to by PR 2)
R.post_followup(1, 11, F("FINDING: 3 @tools/runner/severity.py:2 first point"))
cr = [c for c in calls if c[:2] == ("issue", "create")]
check(len(cr) == 1 and S.followup_title("runner") in cr[0] and "d:" in cr[0][-1], f"PR 1 creates the runner issue: {cr}")
calls.clear(); openrows[:] = [{"number": 9, "title": S.followup_title("runner"), "body": cr[0][-1]}]
R.post_followup(2, 12, F("FINDING: 4 @tools/runner/runner.py:5 second point"))
check([c[:3] for c in writes()] == [("issue", "edit", "9")], f"PR 2 (same area) appends to it, no second issue: {writes()}")
# another area -> its own issue
calls.clear()
R.post_followup(3, 13, F("FINDING: 3 @tools/file.py:1 tool point"))
check(len([c for c in calls if c[:2] == ("issue", "create")]) == 1 and S.followup_title("tools") in [x for c in calls for x in c], "another area gets its own rolling issue")

# 2. still-true read: a vanished file or a line past the end is dropped
rd = lambda p: "a\nb\nc\n" if p == "x.py" else None
check(S.still_true({"where": "x.py:3"}, rd) and not S.still_true({"where": "x.py:4"}, rd) and not S.still_true({"where": "gone.py:1"}, rd) and S.still_true({"where": ""}, rd), "still_true: file+line must exist")
pl = S.plan_followup(5, F("FINDING: 3 @x.py:2 keep\nFINDING: 3 @gone.py:1 drop"), 0, read=rd)
check(len(pl["issue_lines"]) == 1 and "keep" in pl["issue_lines"][0] and len(pl["dropped"]) == 1, "a finding on a vanished file is dropped")
# #4317: bare file name (looked up in origin/main's file list), several files with that name, and a file NEW in the PR
tree = ["tools/runner/severity.py", "a/dup.py", "b/dup.py"]
txt = {"tools/runner/severity.py": "l\n" * 300, "a/dup.py": "l\n" * 5, "b/dup.py": "l\n" * 50}
rd2 = lambda p: txt.get(p)
check(S.still_true({"where": "severity.py:12"}, rd2, tree=tree), "a bare name that exists on main is kept")
check(S.still_true({"where": "dup.py:40"}, rd2, tree=tree) and S.still_true({"where": "dup.py:3"}, rd2, tree=tree), "several files with the name: kept if in range of any")
check(not S.still_true({"where": "dup.py:51"}, rd2, tree=tree), "several files: past the end of all is dropped")
check(not S.still_true({"where": "nothere.py:1"}, rd2, tree=tree), "a bare name no file on main has is dropped")
check(not S.still_true({"where": "tools/nothere.py:1"}, rd2, tree=tree), "a full path not on main is dropped")
check(not S.still_true({"where": "severity.py:9999"}, rd2, tree=tree), "a bare name past the end is dropped")
check(S.still_true({"where": "tools/runner/review_cut.py:40"}, rd2, tree=tree, new=["tools/runner/review_cut.py"]), "a file new in the PR is kept")
check(S.still_true({"where": "review_cut.py:40"}, rd2, tree=tree, new=["tools/runner/review_cut.py"]), "a bare name of a file new in the PR is kept")
check(not S.still_true({"where": "tools/runner/other_new.py:1"}, rd2, tree=tree, new=["tools/runner/review_cut.py"]), "a file the PR does not add is still dropped")
pl = S.plan_followup(5, F("FINDING: 3 @severity.py:2 keep\nFINDING: 3 @nothere.py:1 drop"), 0, read=rd2, tree=tree)
check(len(pl["issue_lines"]) == 1 and [d["where"] for d in pl["dropped"]] == ["nothere.py:1"], "plan_followup passes tree: dropped listed")
calls.clear(); openrows[:] = []
R.post_followup(4, 14, F("FINDING: 3 @tools/runner/no_such_file_xyz.py:1 stale"))
check(not writes(), "post_followup: nothing filed for a finding whose file is gone on main")

# 3. cap at every level
for open_n, want in ((20, False), (21, False), (19, True)):
    calls.clear(); openrows[:] = [{"number": 100 + i, "title": f"t{i}", "body": ""} for i in range(open_n)]
    R.post_followup(7, 6, F("FINDING: 3 @tools/runner/severity.py:2 medium A"))
    check(bool(writes()) == want, f"{open_n} open: level 3 filed={bool(writes())}, want {want}")
    if not want: check(any(c[:2] == ("pr", "comment") for c in calls), f"{open_n} open: level 3 stays in the PR log")

# 4. cleanup: lines older than 7 days dropped with a note; undated lines kept
body = "intro\n- [3/medium] old (PR #1) fp:aaaaaaaa d:2026-12-01\n- [3/medium] new (PR #2) fp:bbbbbbbb d:2026-12-12\n- [3/medium] undated (PR #3) fp:cccccccc"
nb, n = S.prune_body(body, "2026-12-15")
check(n == 1 and "] old" not in nb and "new" in nb and "undated" in nb and "dropped 1 finding(s)" in nb, f"prune_body: {nb!r}")
calls.clear(); openrows[:] = [{"number": 9, "title": S.followup_title("runner"), "body": body, "labels": []},
                              {"number": 8, "title": S.followup_title("game"), "body": body, "labels": [{"name": "in-progress"}]},
                              {"number": 7, "title": "Follow-up from PR #3: low-priority review findings", "body": body, "labels": []}]
import time; N.log_state = None
st = {}; N.load_state = lambda: st; N.save_state = lambda s: st.update(s)
done = N.followup_prune_if_due(lambda m: None, now=time.mktime(time.strptime("2026-12-15", "%Y-%m-%d")))
check(done == [9], f"cleanup edits only the idle rolling issue (not in-progress, not old per-PR ones): {done}")
check(N.followup_prune_if_due(lambda m: None, now=time.mktime(time.strptime("2026-12-15", "%Y-%m-%d"))) is None, "once a day")
check(S.is_followup_pr("Follow-up from PR #3: x") and S.is_followup_pr(S.followup_title("game")), "old and new titles are follow-ups")

# #3988: a new follow-up is filed already triaged (lane, model, effort, ready-for-agent), never needs-triage
for path, lane in (("tools/runner/severity.py:2", "pack"), ("oren2/talents.js:1", "core")):
    calls.clear(); openrows[:] = []
    R.post_followup(8, 15, F(f"FINDING: 3 @{path} triaged point"))
    cr = [c for c in calls if c[:2] == ("issue", "create")]
    labs = set(cr[0][cr[0].index("--label") + 1].split(",")) if cr else set()
    check({"followup", "P3", lane, "model:sonnet", "effort:medium", "ready-for-agent"} <= labs and "needs-triage" not in labs, f"#3988 {path}: filed triaged with lane {lane}: {labs}")

# #5340: a rolling body longer than a Windows command line (32767) is appended through a body file, never on the command line
line = "- [3/medium] " + "x" * 200 + " (PR #1) fp:%08x d:2026-12-22"
long_body = "intro\n" + "\n".join(line % i for i in range(200))
calls.clear(); cmdline.clear(); openrows[:] = [{"number": 9, "title": S.followup_title("runner"), "body": long_body}]
R.post_followup(20, 21, F("FINDING: 3 @tools/runner/severity.py:2 appended to a long list"))
w = writes()
check(len(long_body) > 32767 and len(w) == 1 and w[0][:3] == ("issue", "edit", "9") and "appended to a long list" in w[0][-1], f"#5340 long append: {[c[:3] for c in w]}")
check(cmdline and max(cmdline) < 32767, f"#5340 a body went on the command line: {max(cmdline, default=0)} chars")
# ... and the PR comment of the findings that are only logged
calls.clear(); cmdline.clear(); openrows[:] = []
many = "\n".join(f"FINDING: 3 @tools/runner/severity.py:2 point {i} " + "y" * 150 for i in range(300))
R.post_followup(20, 22, F(many), from_followup=True)
com = [c for c in calls if c[:2] == ("pr", "comment")]
check(com and max(cmdline) < 32767, f"#5340 the PR comment is a command-line body: {max(cmdline, default=0)}")
# near GitHub's 65536 limit: the findings go to a NEW rolling issue, none dropped; a later finding is appended to that newest one
full = "intro\n" + "\n".join(line % i for i in range(263))
calls.clear(); openrows[:] = [{"number": 9, "title": S.followup_title("runner"), "body": full}]
R.post_followup(20, 23, F("FINDING: 3 @tools/runner/severity.py:2 does not fit " + "z" * 100))
w = writes()
check(len(full) < 65536 and len(w) == 1 and w[0][:2] == ("issue", "create") and "does not fit" in w[0][-1] and len(w[0][-1]) < 65536, f"#5340 full list: a new rolling issue: {[c[:3] for c in w]}")
calls.clear(); openrows[:] = [{"number": 30, "title": S.followup_title("runner"), "body": "intro"}, {"number": 9, "title": S.followup_title("runner"), "body": full}]
R.post_followup(20, 24, F("FINDING: 3 @tools/runner/severity.py:2 goes to the newest"))
check([c[:3] for c in writes()] == [("issue", "edit", "30")], f"#5340 the newest rolling issue takes the next finding: {[c[:3] for c in writes()]}")
calls.clear()
R.post_followup(20, 23, F("FINDING: 3 @tools/runner/severity.py:2 does not fit " + "z" * 100))
openrows[1]["body"] = full + "\n" + S.followup_lines(F("FINDING: 3 @tools/runner/severity.py:2 already filed"), 25)[0]
calls.clear(); R.post_followup(20, 25, F("FINDING: 3 @tools/runner/severity.py:2 already filed"))
check(not writes(), "#5340 a finding already in an older full list is not filed twice")
# a refused write is logged, not silent
saved_gh = R.gh
R.gh = lambda *a, **k: (0, "[]") if a[:2] == ("issue", "list") else (1, "HTTP 422 nope")
logged = []; saved_log = R.log_line; R.log_line = logged.append
R.post_followup(20, 26, F("FINDING: 3 @tools/runner/severity.py:2 refused write"))
R.gh, R.log_line = saved_gh, saved_log
check(any("PR #26" in l and "422" in l for l in logged), f"#5340 refused write logged: {logged}")

# strike_followups writes the same long rolling body: through a file too
calls.clear(); cmdline.clear(); openrows[:] = [{"number": 9, "title": S.followup_title("runner"), "body": long_body + "\n" + line % 999999, "labels": []}]
R.strike_followups(1, "FIXED: fp:%08x" % 999999)
check([c[:3] for c in writes()] == [("issue", "edit", "9")] and max(cmdline) < 32767, f"#5340 strike through a file: {max(cmdline, default=0)}")

# the REST path of `gh issue edit` keeps the body in its file (`-F body=@file`), and a PATCH argument never carries it
import issue_rest
got = []
issue_rest.write(["gh", "issue", "edit", "9", "--repo", "o/r", "--body-file", "b.md"], lambda c: got.append(c) or (0, "{}"), "o/r")
check(got == [["gh", "api", "-X", "PATCH", "repos/o/r/issues/9", "-F", "body=@b.md"]], f"#5340 REST edit through the file: {got}")

print("FAIL: " + "; ".join(fails) if fails else "ok test_followup_rolling")
sys.exit(1 if fails else 0)
