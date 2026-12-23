# #3060: an owner-merge PR that says only "Part of #n" still gets its merge card; no readable issue = one alarm, never silent.
import os, tempfile; os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
import fakegh; fakegh.install()
import runner as R, mergegap as MG
assert R.pr_issues("Part of #3052") == [3052]
assert R.pr_issues("part of " + R.REPO + "#7\nFixes #8") == [7, 8]
assert R.pr_issues("Fixes #64\nFixes #70, closes #71. Refs #72 (see #99)") == [64, 70, 71, 72]
assert R.pr_issues("this is part of the game") == []
now = 2_000_000_000.0
def row(body): return {"pr": 7, "n": 5, "sha": "a" * 40, "held": "tier-r", "untested": False, "since": now - 600, "body": body, "title": "t", "verdict": "VERDICT: PASS", "p0": False, "auto": False}
def run(body, st=None):
    alarms, st = [], {} if st is None else st
    MG.tier_r_step([row(body)], st, lambda k: (0, ""), lambda *a: alarms.append(a), now, card=lambda r: "", gate=lambda r: "closed",
                   rejected=lambda r: False, card_open=lambda r: True, escalate=lambda r: "")
    return alarms, st
a, st = run("")                                   # no readable issue: one alarm
assert len(a) == 1 and "no readable issue" in a[0][2] and "#7" in a[0][2], a
a2, _ = run("", st)                               # once per head
assert a2 == [], a2
a, _ = run("Part of #5")                          # readable: no such alarm
assert a == [], a
print("ok #3060")

# #4233 (seen on PR #4463): a PR body that says "Part of #n" gets no closing line from the runner (merging must not close that issue)
import remote
assert remote.fixes("Part of #4463", 4463) and remote.fixes("part of " + R.REPO + "#4463", 4463)
assert not remote.fixes("Part of #44630", 4463) and not remote.fixes("this is part of the game", 4463)
edits = []
def gh_body(body):
    def g(*a, **k):
        if a[:2] == ("pr", "view"): return 0, R.json.dumps({"body": body})
        if a[:2] == ("issue", "view"): return 1, ""      # #4266: unreadable issue = the Fixes line
        edits.append(a); return 0, ""
    return g
saved = R.gh
try:
    R.gh = gh_body("Summary\n\nPart of #4463\n"); R.add_fixes_line(4463, 9)
    assert edits == [], edits
    R.gh = gh_body("Summary only\n"); R.add_fixes_line(4463, 9)        # the other half: no line at all still gets the Fixes line
    assert len(edits) == 1 and "Fixes " in edits[0][-1] and "4463" in edits[0][-1], edits
finally: R.gh = saved
print("ok #4233: Part of #n gets no Fixes line")

# #4266: the prompts and the runner's own PR line say `Refs` where the pre-check refuses a closing word (#4037); a `Fixes` there is one wasted FIX round
import re, precheck
ISSUES = {41: {"labels": [], "body": "## Acceptance\n- [ ] a live check shows it\n"}, 42: {"labels": [{"name": "main-red"}], "body": ""},
          43: {"labels": [], "body": "## Acceptance\n- [ ] a test passes\n"}}
def gh_issue(*a, **k):
    if a[:2] == ("issue", "view"): return (0, R.json.dumps(ISSUES[int(a[2])])) if int(a[2]) in ISSUES else (1, "no such issue")
    if a[:2] == ("pr", "view"): return 0, R.json.dumps({"body": "Summary only\n"})
    edits.append(a); return 0, ""
try:
    R.gh = gh_issue
    for n, word, closing in ((41, "Refs", "Refs"), (42, "Refs", "Refs"), (43, "Fixes", "Closes"), (44, "Fixes", "Closes")):   # 44 = unreadable issue: as before
        cloud, local = R.remote_worker_prompt(n, "pack"), R.worker_prompt(n, "pack")
        assert f"whose body contains `{word} {R.fixes_ref(n)}`" in cloud, (n, cloud[-1500:])
        assert f"whose body contains `{closing} {R.fixes_ref(n)}`" in local, (n, local[-1500:])
        edits.clear(); R.add_fixes_line(n, 9)
        assert re.search(rf"\n{word} {re.escape(R.fixes_ref(n))}\n$", edits[0][-1]), (n, edits)
        info = precheck.issue_info(n, lambda cmd: gh_issue(*cmd[1:]))
        fails = precheck.check({"body": edits[0][-1]}, n, info=info)
        assert not fails, (n, fails)
finally: R.gh = saved
print("ok #4266: the closing word follows the pre-check")
