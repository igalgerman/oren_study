"""#862, #5694: the one rule module (merge_rules.py), the hand merge (merge.py <pr>), and what merge.yml may do: the disarm sweep only. Fake gh, fake gates.
Run: python3 tools/runner/test_merge_actions.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import json, sys
import trust
_login = trust.login
trust.login = lambda c: _login(c) or ("igalgerman" if isinstance(c, dict) else "")      # fixtures without an author: the owner
sys.argv.append("--dry-run")
import tester
import runner as R, merge as MG, merge_rules as MR, mergegap
R.HIS_REASON = lambda pr, log=None: ""      # #6493: tested in test_6493_owner_gate.py
import time; time.sleep = lambda s: None   # #5547: no real retry waits (owner_q.gate_read waited 5 + 15 s per unreadable card; importing owner_q here changes what it binds)
import fakegh
fakegh.install()          # #1161: merge_block reads through run(); a fake gh on PATH, never the real one

H = "a" * 40
T0DIFF = "diff --git a/oren2/x.js b/oren2/x.js\n+++ b/oren2/x.js\n+let a = 1\n"
T3DIFF = "diff --git a/oren2/x.js b/oren2/x.js\n+++ b/oren2/x.js\n+function say(t) { return t }\n"
TOOLDIFF = "diff --git a/tools/x.py b/tools/x.py\n+x = 1\n"
def iso(h): return f"2030-01-01T{h:02d}:00:00Z"

def rr(p, diff=T0DIFF): return MR.review_refusal(p, diff)
def pj(verdict="VERDICT: PASS", test=None, level="T0", checks=None, labels=(), draft=False, files=("tools/x.py",), head=H, body="Fixes #5", extra=()):
    cs = []
    if verdict: cs.append({"body": f"ok\nTEST: {level}\n{verdict}", "createdAt": iso(10), "author": {"login": "igalgerman"}})
    if test: cs.append({"body": test, "createdAt": iso(11), "author": {"login": "igalgerman"}})
    cs += list(extra)
    return {"number": 7, "isDraft": draft, "labels": [{"name": l} for l in labels], "headRefOid": head, "headRefName": "lane/5", "body": body,
            "mergeable": "MERGEABLE", "commits": [{"committedDate": iso(1)}], "comments": cs, "files": [{"path": f} for f in files],
            "statusCheckRollup": checks if checks is not None else [{"name": "tests", "workflowName": "tests", "conclusion": "SUCCESS", "status": "COMPLETED"}]}

# ---- review_refusal (pure): verdict for the head, TEST: PASS for T1+, tests green ----
assert rr(pj()) == ""
assert rr(pj(verdict="VERDICT: PASS-NOTES polish")) == ""                  # blue merges too
assert "review" in rr(pj(verdict=None))                                    # no VERDICT
assert "review" in rr(pj(verdict="VERDICT: FIX x")) and "review" in rr(pj(verdict="VERDICT: RED x"))
old = pj(); old["commits"] = [{"committedDate": iso(20)}]                                  # review is older than the head commit
assert "review" in rr(old)
untrusted = pj(verdict=None, extra=[{"body": "VERDICT: PASS", "createdAt": iso(10), "author": {"login": "stranger"}}])
trust.login = lambda c: (c.get("author") or {}).get("login", "") if isinstance(c, dict) else ""
assert "review" in rr(untrusted), "an untrusted author's VERDICT never counts (#800)"
trust.login = lambda c: _login(c) or ("igalgerman" if isinstance(c, dict) else "")
assert "tester" in rr(pj(level="T2", files=("oren2/talents.js",)))          # T2+ without TEST: PASS
assert rr(pj(level="T2", files=("oren2/talents.js",), test="TEST: PASS")) == ""
assert "tester" in rr(pj(level="T2", files=("oren2/talents.js",), test="TEST: FAIL repro"))
assert rr(pj(level="T2", files=("tools/x.py",)), TOOLDIFF) == ""                      # no game file = T0 (as the runner does, #1478)
assert "draft" in rr(pj(draft=True))
red = [{"name": "tests", "workflowName": "tests", "conclusion": "FAILURE", "status": "COMPLETED"}]
pend = [{"name": "tests", "workflowName": "tests", "conclusion": "", "status": "IN_PROGRESS"}]
assert "tests" in rr(pj(checks=red)) and "tests" in rr(pj(checks=pend)) and "tests" in rr(pj(checks=[]))
mine = {"name": "sweep", "workflowName": "merge", "conclusion": "", "status": "IN_PROGRESS"}   # the disarm sweep is no test of the PR: it never counts
assert rr(pj(checks=[pj()["statusCheckRollup"][0], mine])) == ""
assert "tests" in rr(pj(checks=[mine]))                                      # only itself = no tests yet
import tester as _T5691                                                                    # #5691: with no diff the level uses the runner's own path list
for _f in _T5691.GAME_PATHS: assert MR.level_of({"files": [{"path": _f + "a.js"}]}, "TEST: T2") == "T2", _f
assert MR.level_of({"files": [{"path": "tools/x.py"}]}, "TEST: T2") == "T0"
assert "never merges itself" not in MR.level_of.__doc__
assert MR.green is mergegap.green and MR.level_of is mergegap.level_of, "mergegap uses the same rule functions (no copy)"

# #746 (review of PR #1696): the level is the runner's tester.gate level = reviewer level raised to T3 by sync/speech code in the DIFF, lowered to T0 with no oren2/ file
g3 = pj(level="T0", files=("oren2/x.js",))
assert "tester" in rr(g3, T3DIFF) and "T3" in rr(g3, T3DIFF), "a T0 review of a PR that defines say() still needs the T3 tester"
assert rr(pj(level="T0", files=("oren2/x.js",), test="TEST: PASS"), T3DIFF) == ""
assert rr(g3, T0DIFF) == "" and rr(pj(level="T2", files=("oren2/x.js",)), TOOLDIFF) == "", "T0 stays T0; no game file in the diff = T0"
assert "diff" in MR.review_refusal(g3, ""), "an unreadable diff is refused"
assert tester.effective_level("TEST: T0", T3DIFF) == "T3" and tester.effective_level("TEST: T2", TOOLDIFF) == "T0" and tester.effective_level("TEST: T1", "") == "T1"

# ---- merge.py <pr>: every block prevents a merge, otherwise merge the pinned head ----
calls, PR, ISSUE_L, DIFF = [], {}, {}, [T0DIFF]
main_ci = "success"
def fake_gh(*a, **k):
    calls.append(a)
    if reply := fakegh.main_ci_reply(a, main_ci):
        return reply
    if a[:2] == ("pr", "view"): return 0, json.dumps(PR)
    if a[:2] == ("pr", "diff"): return (0, DIFF[0]) if DIFF[0] is not None else (1, "boom")
    if a[:2] == ("pr", "merge"): return 0, ""
    if a[:2] == ("pr", "list"): return 0, json.dumps([PR])
    if a[:2] == ("issue", "view"): return 0, json.dumps({"labels": [{"name": x} for x in ISSUE_L.get(int(a[2]), [])]})
    return 0, ""
R.gh = fake_gh
R.ISSUE_LABELS = lambda n, log=None: ISSUE_L.get(n, [])
R.GATE = lambda n: "none"
R.MERGE_OK = lambda pr, head, issues: "closed"
R.APPROVER_OK = lambda *a, **k: False
R.REVIEW_OK = lambda *a, **k: True          # #2644: the Opus-review log is tested in test_automerge_gate.py
R.AUTO_OK = lambda *a, **k: False          # #1910: the old Tier R tests below run with the no-card rule off; the new rule is tested at the end
merges = lambda: [a for a in calls if a[:2] == ("pr", "merge")]
def go(p, diff=T0DIFF, argv=("7",)):
    PR.clear(); PR.update(p); DIFF[0] = diff; calls.clear(); return MG.main(list(argv))

main_ci = "failure"
assert go(pj()) == 1 and not merges(), "a green PR waits while main is red"
ISSUE_L[5] = ["P0", "main-red"]
assert go(pj()) == 0, "the main-red repair can merge"
ISSUE_L.clear()
main_ci = None
assert go(pj()) == 1 and not merges(), "pending main CI keeps the merge on hold"
main_ci = "success"
assert go(pj()) == 0
m = merges(); assert len(m) == 1 and m[0][m[0].index("--match-head-commit") + 1] == H and "--squash" in m[0] and "--auto" not in m[0], m
for bad in (pj(labels=("blocked",)), pj(labels=("no-automerge",)), pj(labels=("owner-merge",)),     # labels (Tier R gate is closed)
            pj(draft=True), pj(files=(".github/workflows/merge.yml",))):                            # Tier R path with no label
    assert go(bad) == 1 and not merges(), bad
R.GATE = lambda n: "closed"; assert go(pj()) == 1 and not merges(), "owner gate closed"
R.GATE = lambda n: "error"; assert go(pj()) == 1 and not merges(), "owner gate unreadable"
R.GATE = lambda n: "open"; assert go(pj()) == 0 and len(merges()) == 1
ISSUE_L[5] = ["no-automerge"]; assert go(pj()) == 1 and not merges(), "the issue's Tier R label"; ISSUE_L.clear()
R.MERGE_OK = lambda pr, head, issues: "open"; assert go(pj(labels=("no-automerge",))) == 0 and len(merges()) == 1, "Tier R with the owner's merge-OK for this head"
R.MERGE_OK = lambda pr, head, issues: "closed"
# unknown flags and missing numbers: exit 2, nothing runs (#5694: also the flags of the retired Actions merge)
for argv in (["--pr"], ["--pr", "7"], ["--issue", "5"], ["--all"], ["--merged-tests", "--all"], ["--bogus"], [], ["7", "8"], ["--sweep", "7"]):
    calls.clear(); assert MG.main(argv) == 2 and not calls, argv

# ---- #5694: merge.yml has one job, the disarm sweep, on the schedule and on a trusted FIX verdict ----
import re, subprocess
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
def workflow_problems(text):
    """Pure: what a merge.yml may not hold ([] = fine)."""
    text = "\n".join(l for l in text.splitlines() if not l.lstrip().startswith("#"))
    on = re.findall(r"(?m)^  ([\w-]+):", text.split("\non:\n", 1)[1].split("\npermissions:", 1)[0])
    jobs = re.findall(r"(?m)^  ([\w-]+):", text.split("\njobs:\n", 1)[1])
    out = [f"trigger {t}" for t in on if t not in ("schedule", "issue_comment")] + [f"job {j}" for j in jobs if j != "sweep"]
    return out + [f"missing {x}" for x in ("schedule", "issue_comment") if x not in on] + ([] if "sweep" in jobs else ["missing sweep"])
wf = (ROOT / ".github/workflows/merge.yml").read_text(encoding="utf-8")
assert workflow_problems(wf) == [], workflow_problems(wf)
assert workflow_problems(wf.replace("\non:\n", "\non:\n  workflow_run:\n    workflows: [tests]\n")) == ["trigger workflow_run"]
assert workflow_problems(wf + "  second:\n    runs-on: ubuntu-latest\n") == ["job second"]
code = "\n".join(l.split("   #")[0] for l in wf.splitlines() if not l.lstrip().startswith("#"))
assert re.findall(r"run: (.*)", code) == ["python3 tools/runner/merge.py --sweep"], "the one command"
assert re.search(r"cron: '7,22,37,52 \* \* \* \*'", code), "every 15 minutes"
cond = " ".join(code.split("    if: >-\n")[1].split("    concurrency:")[0].split())
assert cond == ("github.event_name == 'schedule' || ((github.event.comment.user.type == 'Bot' || github.event.comment.author_association == 'OWNER') "
                "&& contains(github.event.comment.body, 'VERDICT: FIX'))"), cond
assert "secrets." not in code and "github.event.pull_request" not in code and "pull_request_target" not in code and "default_branch" in code, "main's code only, no secret"
assert "concurrency:" not in code.split("\njobs:\n")[0], "a workflow-wide group would let a comment that starts nothing cancel a waiting sweep"

# ---- #5694: the retired names stay out of the repo (this file names them) ----
RETIRED = ("merged-tools", "merged_tests", "automerge_check", "merge_where", "merge_in_actions")
def retired(files, read):
    """[(file, name)] of the files whose path or text holds a retired name."""
    return [(f, n) for f in files for n in RETIRED if n in f or n in read(f)]
def read(f):
    try: return (ROOT / f).read_text(encoding="utf-8", errors="ignore")
    except OSError: return ""
tracked = subprocess.run(["git", "ls-files", "*.py", "*.yml", "*.toml", "*.json", "*.md", "*.sh", "*.js", "*.mjs", "*.ps1"], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", check=True).stdout.splitlines()
assert "tools/runner/merge.py" in tracked
back = retired([f for f in tracked if f != "tools/runner/test_merge_actions.py"], read)
assert not back, f"retired with the Actions merge path (#5694), do not bring it back: {back}"
for n in RETIRED: assert retired(["a.py"], lambda f, n=n: f"x = '{n}'") == [("a.py", n)]
assert retired(["tools/runner/merged_tests.py"], lambda f: "") == [("tools/runner/merged_tests.py", "merged_tests")]
print("test_merge_actions: ok")

# ---- #1910: PASS + green CI merges with no owner card; rule / secret PRs and failures do not ----
def F(*paths): return [{"path": x, "status": "modified"} for x in paths]
approval_day = "2026-12-04"
good = pj(labels=("owner-merge",))
assert MR.auto_merge_refusal(good, TOOLDIFF, F("tools/x.py"), today=approval_day) == "", "PASS + green: no owner card"
assert MR.auto_merge_refusal(pj(verdict="VERDICT: PASS-NOTES p"), TOOLDIFF, F("tools/x.py"), today=approval_day) == ""
for paths in (("CLAUDE.md",), ("FLOW.md",), (".claude/settings.json",), ("tools/runner/merge_rules.py".replace("merge_rules", "merge"),), ("tools/secrets_x.py",),
              ("tools/runner/merge_rules.py",), ("tools/runner/tester.py",)):
    assert MR.auto_merge_refusal(good, TOOLDIFF, F(*paths), today=approval_day), paths                       # still the owner's
assert MR.auto_merge_refusal(good, TOOLDIFF, F("tools/runner/merge_rules.py"), today=approval_day) != "", "#1910 review: the no-card gate itself stays with the owner"
assert MR.auto_merge_refusal(pj(labels=("keep-owner",)), TOOLDIFF, F("tools/x.py"), today=approval_day), "keep-owner stays with the owner"
assert MR.auto_merge_refusal(good, TOOLDIFF, None, today=approval_day), "unreadable file list"
assert MR.auto_merge_refusal(pj(checks=red), TOOLDIFF, F("tools/x.py"), today=approval_day), "red CI never merges"
assert MR.auto_merge_refusal(pj(verdict="VERDICT: FIX x"), TOOLDIFF, F("tools/x.py"), today=approval_day), "failed review never merges"
# through the real guard: Tier R label, closed owner gate, AUTO_OK wired with a fake file list
_until = MR.STANDING_UNTIL; MR.STANDING_UNTIL = "9999-12-31"   # #2018 review: these runs use the real date; the expiry itself is tested below with an explicit `today`
R.AUTO_OK = R._auto_ok; R._approver_files = lambda pr, log=None: (F(*FILES[0]), {})
FILES = [("tools/x.py",)]
R.GATE = lambda n: "none"                                       # no owner question gates the issue (#2837: with one, only the head's merge-OK card merges a Tier R PR; test_owner_gap.py)
assert go(pj(labels=("owner-merge",))) == 0 and len(merges()) == 1, "owner-merge PR with PASS + green merges, no card"
R.GATE = lambda n: "open"; assert go(pj(labels=("owner-merge",))) == 1 and not merges(), "#2837: an owner question of the issue was answered: no card = no merge"
R.GATE = lambda n: "none"
assert go(pj(labels=("no-automerge",), checks=red)) == 1 and not merges(), "red CI"
FILES[0] = ("CLAUDE.md",); assert go(pj(labels=("owner-merge",))) == 1 and not merges(), "CLAUDE.md change needs the owner"
FILES[0] = ("tools/x.py",); assert go(pj(labels=("owner-merge",), verdict=None)) == 1 and not merges()
MR.STANDING_UNTIL = _until
# ---- #2018: the standing approval is a record with an expiry; Tier R paths still need a card; a conflict-only new head needs nothing new ----
assert MR.standing_refusal("2026-12-04") == "" and "expired" in MR.standing_refusal("2027-03-05")
assert MR.auto_merge_refusal(good, TOOLDIFF, F("tools/x.py"), today="2027-03-05"), "expired: the owner card is back"
assert MR.auto_merge_refusal(good, TOOLDIFF, F("tools/x.py"), today="2026-12-04") == "", "normal PR: no card"
assert MR.auto_merge_refusal(good, TOOLDIFF, F("tools/runner/merge_ok.py"), today="2026-12-04"), "Tier R / approval-rule PR: still a card"
assert MR.auto_merge_refusal(good, TOOLDIFF, F("tools/x.py"), today="2026-12-04") == MR.auto_merge_refusal(good, TOOLDIFF, F("tools/x.py"), today="2026-12-05"), "a new head with the same diff: same answer"
print("OK test_merge_actions #1910")
