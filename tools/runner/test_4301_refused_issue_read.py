# #4301: a refused 'gh issue view' (the RESULT line read) in find_pr_repo is a failed read (ReadRefused), not 'no RESULT line' = 'no PR'.
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
os.environ["OREN_TEST"] = "1"; import fakegh; fakegh.install()
import restfake, remote as r

def refuse_issue(cmd, *a, **k):
    if cmd[1:3] == ["issue", "view"]: return 1, "HTTP 403 refused"
    return 0, "[]"                                   # every PR list answers: empty
run = restfake.wrap(refuse_issue)
try: r.find_pr_repo(4301, run); raise SystemExit("FAIL: refused issue read counted as no PR")
except r.ReadRefused: pass
assert r.find_pr(4301, run) is None                  # find_pr callers keep None (logged)
# the read works: an issue with no RESULT line and no PR is still a plain 'no PR'
ok = restfake.wrap(lambda cmd, *a, **k: (0, '{"comments": []}') if cmd[1:3] == ["issue", "view"] else (0, "[]"))
assert r.find_pr_repo(4301, ok) == (None, None)
print("ok")
