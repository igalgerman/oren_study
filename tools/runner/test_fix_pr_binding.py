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
pv = lambda pr: next((p for p in PRS if p["number"] == pr), None) if r.cur_repo() == r.REPO else None      # #6801: asked in every repo; these PRs are the factory's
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

# 3: in the run, every fix / resolve round (review FIX, red CI, conflict) takes the branch from the run's PR number, never from the issue number
PRS.append({"number": 82, "headRefName": "lane/7-waiting", "body": "Refs #7"})
r.gh = lambda *a, **k: (0, "lane/7-waiting\n") if a[:1] == ("api",) and "pulls/82" in a[1] else (1, "")
r.branch_of = lambda n: "lane/7"            # a second PR appeared mid-run: the issue-number lookup now answers the wrong branch
assert r.run_branch(7, 82) == "lane/7-waiting"          # the resolve / ci-fix / integrate.sh rounds use run_branch(n, pr)
assert r.run_branch(7, None) == "lane/7"                # no PR: as today
r.gh = lambda *a, **k: (1, "gh: Not Found (HTTP 404)")        # no such PR: blocked, never the issue-number branch
try: r.run_branch(7, 82); assert False, "must block"
except r.Blocked: pass
# #5829: a read the budget guard refused is tried again after the time it names; still refused = a transient ReadRefused (retried next pass), never Blocked
GUARD = "GitHub budget guard: under 40% left for the time to the reset (core), runner reads at most every 15 s, retry in 12 s"
naps = []; remote._sleep = naps.append
answers = iter([(1, GUARD), (0, "lane/7-waiting\n")]); r.gh = lambda *a, **k: next(answers)
assert r.run_branch(7, 82) == "lane/7-waiting" and naps == [12], naps
for refusal in ((1, GUARD), (1, "gh: API rate limit exceeded (HTTP 403)"), (124, "timed out after 60 s"), (1, "gh: HTTP 502")):
    r.gh = lambda *a, **k: refusal
    try: r.run_branch(7, 82); assert False, "must not go on without a branch"
    except remote.ReadRefused as e: assert r.is_transient(e) and "PR #82" in str(e), e
alarms = []; import alerts; alerts.raise_alarm = lambda rule, subject, text, **k: alarms.append((rule, subject, text))      # #5982: the repeat alarm of the reads below
# #5851: only 'PR not found' and 'no access' block, at once; every other failure (an empty answer with exit 0 too) is retried, then tried again next pass. Each failed read is logged
logged = []; real_log, r.log_line = r.log_line, logged.append
def failing(answer):
    calls = []; logged.clear()
    def gh(*a, **k):
        calls.append(a)
        if isinstance(answer, Exception): raise answer
        return answer
    r.gh = gh
    try: r.run_branch(7, 82)
    except (r.Blocked, remote.ReadRefused) as e: return e, len(calls)
    assert False, "must not go on without a branch"
for answer, code, text in (((0, ""), "exit 0", "''"), ((0, "\n"), "exit 0", "\\n"), ((1, ""), "exit 1", "''"), ((1, "gh: Server Error (HTTP 500)"), "exit 1", "HTTP 500"), ((1, "gh: Bad credentials (HTTP 401)"), "exit 1", "HTTP 401"),
                           ((1, "error connecting to api.github.com"), "exit 1", "error connecting"), ((1, "PR 404 of the list: connection reset"), "exit 1", "connection reset"),
                           ((1, "gh: You have exceeded a secondary rate limit (HTTP 403)"), "exit 1", "secondary rate"), (OSError(11, "Resource temporarily unavailable"), "exit 1", "temporarily unavailable"),
                           (ValueError("bad answer"), "exit 1", "bad answer")):
    e, tries = failing(answer)
    assert r.is_transient(e) and tries == remote.RETRIES == len(logged), (answer, e, tries, logged)
    assert all("PR #82" in l and code in l and text in l for l in logged), (answer, logged)
for answer in ((1, "gh: Not Found (HTTP 404)"), (1, '{"message":"Not Found","status":"404"}gh: Not Found (HTTP 404)'), (1, "gh: Resource not accessible by integration (HTTP 403)")):
    e, tries = failing(answer)
    assert isinstance(e, r.Blocked) and tries == 1 and len(logged) == 1 and "exit 1" in logged[0] and answer[1][-10:] in logged[0], (answer, e, tries, logged)
answers = iter([(0, ""), (0, "lane/7-waiting\n")]); r.gh = lambda *a, **k: next(answers); logged.clear()
assert r.run_branch(7, 82) == "lane/7-waiting" and len(logged) == 1, logged      # the retry gets the branch
r.gh = lambda *a, **k: (0, "lane/7-waiting\n"); logged.clear()
assert r.run_branch(7, 82) == "lane/7-waiting" and not logged, logged           # a good read logs nothing
# #5982: a TypeError / AttributeError is a code mismatch, not a failed read: it leaves at once, unread as a refusal, for the runner's full reload (#2591)
for boom in (TypeError("gh() got an unexpected keyword argument 'log'"), AttributeError("module 'remote' has no attribute 'x'")):
    logged.clear()
    def gh(*a, **k): raise boom
    r.gh = gh
    try: r.run_branch(7, 82); assert False, "must not be swallowed"
    except (TypeError, AttributeError) as e: assert e is boom and not r.is_transient(e) and not logged, (e, logged)
# #5982: a read that fails in 3 runs in a row raises the alarm; a good read or a final answer starts the count again
def alarms_after(*answers):
    alarms.clear(); __import__("runner_ci").READ_FAILS.clear()
    for a in answers:
        r.gh = lambda *_, **k: a
        try: r.run_branch(7, 82)
        except (r.Blocked, remote.ReadRefused): pass
    return alarms
BAD, GOOD, GONE = (1, "gh: Bad credentials (HTTP 401)"), (0, "lane/7-waiting\n"), (1, "gh: Not Found (HTTP 404)")
assert not alarms_after(BAD, BAD), alarms
assert [a[:2] for a in alarms_after(BAD, BAD, BAD)] == [("HEAD-READ", "#82")] and "HTTP 401" in alarms[0][2] and "3 runs" in alarms[0][2], alarms
assert not alarms_after(BAD, BAD, GOOD, BAD, BAD) and not alarms_after(BAD, BAD, GONE, BAD, BAD), alarms
def dead(*a, **k): raise RuntimeError("alerts is down")
alerts.raise_alarm = dead; alarms_after(BAD, BAD, BAD)      # an alarm that cannot be sent changes nothing: still a ReadRefused
r.log_line = real_log
# the run loop code of every round names run_branch, and none looks the branch up by issue number any more
import re as _re
src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "runner.py")).read()
start = src.index("def process_locked(")
loop = src[start:src.index("\ndef ", start + 20)]
assert loop.count("run_branch(n, pr)") >= 4, loop.count("run_branch(n, pr)")
_mr = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "merge.py")).read().split("def merge_round(", 1)[1].split("\ndef ", 1)[0]      # #5713: the fifth place, the local merge
assert '"tools/integrate.sh", _R().run_branch(n, pr)' in _mr and "branch_of(n)" not in _mr
for line in loop.splitlines():
    if "resolve_prompt(" in line or "_pbr = " in line: assert "branch_of(n)" not in line and "run_branch(n, pr)" in line, line

# 4: DONE without a commit on that PR's head = blocked, the message names PR and head branch
m = r.fix_no_push_msg(82, "lane/7-waiting", "abc1234def"); assert "#82" in m and "lane/7-waiting" in m and "abc1234" in m, m
print("ok")
