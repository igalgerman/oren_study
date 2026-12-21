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
