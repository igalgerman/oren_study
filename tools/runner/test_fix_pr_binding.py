# Tests for #4033: a fix round is bound to the PR it was meant for: python3 tools/runner/test_fix_pr_binding.py
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
os.environ["OREN_TEST"] = "1"
import remote
import runner as r

PRS = [{"number": 84, "headRefName": "lane/7", "body": "Fixes #7"}, {"number": 82, "headRefName": "lane/7-waiting", "body": "Refs #7"}]
started = []
st = lambda n, t, c, **k: started.append(t) or {"ok": True, "url": "u"}
r.head_oid = lambda pr: "abc1234"
r.has_points = lambda t: True
pv = lambda pr: next((p for p in PRS if p["number"] == pr), None)
call = lambda **k: r.cloud_job(7, "fix", "FIX x", start=st, prs_of=lambda n: PRS, pr_view=pv, **k)

# belongs: head lane/<n> or lane/<n>-<x>, or the body closes / refs the issue; nothing else
assert remote.belongs(7, "lane/7", "") and remote.belongs(7, "lane/7-waiting", "") and remote.belongs(7, "claude/x", "Fixes #7")
assert not remote.belongs(7, "lane/70", "") and not remote.belongs(7, "lane/8-a", "Fixes #8") and not remote.belongs(7, "claude/x", "")

# 1: the named PR gives the branch (not lane/<n>); the prompt names PR and branch and asks for STUCK
out = call(pr=82); assert out == "started u", out
t = started[-1]; assert "lane/7-waiting" in t and "#82" in t and "RESULT: STUCK" in t and "lane/7 " not in t.split("THE POINTS")[0], t
# a PR that does not belong is refused, nothing starts
n0 = len(started)
PRS.append({"number": 99, "headRefName": "lane/55", "body": "Fixes #55"})
out = call(pr=99); assert out.startswith("refused") and "#99" in out and len(started) == n0, out
out = call(pr=12345); assert out.startswith("refused") and len(started) == n0, out
PRS.pop()
# 2: two open PRs and none named: nothing starts, the reply lists each PR with its branch
out = call(); assert out.startswith("refused") and "#84" in out and "lane/7" in out and "#82" in out and "lane/7-waiting" in out and len(started) == n0, out
r.head_oid = lambda pr: "fff9999"   # a new head = a new fix lock
# 5: one open PR behaves as today
PRS.pop()
assert r.cloud_job(7, "fix", "FIX x", start=st, prs_of=lambda n: PRS, pr_view=pv, pr_for=lambda k: (84, "lane/7")) == "started u"

# 3: in the run, the branch is read from the PR, not from the issue number: a second PR appears mid-run, the branch stays
PRS.append({"number": 82, "headRefName": "lane/7-waiting", "body": "Refs #7"})
r.gh = lambda *a, **k: (0, "lane/7-waiting\n") if a[:1] == ("api",) and "pulls/82" in a[1] else (1, "")
r.branch_of = lambda n: "lane/7"            # the old lookup by issue number would now answer the wrong PR
assert r.pr_branch(82, fallback="lane/7-waiting") == "lane/7-waiting"
r.gh = lambda *a, **k: (1, "refused")        # an unreadable PR keeps the branch the run already had
assert r.pr_branch(82, fallback="lane/7-waiting") == "lane/7-waiting"

# 4: DONE without a commit on that PR's head = blocked, the message names PR and head branch
m = r.fix_no_push_msg(82, "lane/7-waiting", "abc1234def"); assert "#82" in m and "lane/7-waiting" in m and "abc1234" in m, m
print("ok")
