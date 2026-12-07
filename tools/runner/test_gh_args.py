# #2725: gh() must not add --repo to `gh api` (gh api rejects it: 'unknown flag: --repo').
import os, tempfile; os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
import fakegh; fakegh.install()
import sys; sys.argv.append("--dry-run")
import runner as r
seen = []
r.run = lambda cmd, **k: (seen.append(list(cmd)) or (0, ""))
r.gh("api", "repos/x/y/issues/1/events?per_page=100"); r.gh("api", "rate_limit")
r.gh("issue", "view", "5"); r.gh("pr", "list"); r.gh("run", "list")
api1, api2, issue, pr, run_ = seen
assert "--repo" not in api1 and api1 == ["gh", "api", "repos/x/y/issues/1/events?per_page=100"], api1
assert "--repo" not in api2, api2
assert issue[-2:] == ["--repo", r.REPO], issue
assert pr[-2] == "--repo" and run_[-2] == "--repo", (pr, run_)
print("ok #2725 gh(): no --repo on api; issue/pr/run keep it")
