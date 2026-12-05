"""#1827 (6, and 'b' of the orchestrator's 3 Dec addition): the daily check that merge-in-Actions (#1696) is really on, and the check that
it merges green reviewed PRs. Fake gh, fake clock. Run: python3 tools/runner/test_automerge_check.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import json, time, trust
_login = trust.login
trust.login = lambda c: _login(c) or ("igalgerman" if isinstance(c, dict) else "")
from pathlib import Path
import automerge_check as AC
from test_mergegap import pr          # the same PR fixture the merge-gap test uses (importing it also runs that test: cheap, pure)

NOW = 1_800_000_000.0
def iso(t): return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
def run(min_ago, concl="success", ev="schedule"): return {"createdAt": iso(NOW - min_ago * 60), "conclusion": concl, "status": "completed", "event": ev}
def merged(min_ago, by="oren-study-bot"): return {"number": 9, "mergedAt": iso(NOW - min_ago * 60), "mergedBy": {"login": by}}

# pure: problems() names what is wrong, [] when all is well
ok = dict(where="actions", runs=[run(10)], prs=[], issue_labels={}, merged=[merged(30)], now=NOW)
assert AC.problems(**ok) == []
# OFF: merge_where is not "actions" -> one problem naming the switch (config.toml merge_where; there is no repo variable)
p = AC.problems(**{**ok, "where": "pc"}); assert len(p) == 1 and p[0][0] == "off" and "merge_where" in p[0][1], p
# on, but the merge workflow has not run for 2 h (its schedule is every 15 min: disabled / paused) or the last run failed
p = AC.problems(**{**ok, "runs": [run(130)]}); assert [x[0] for x in p] == ["not-running"], p
p = AC.problems(**{**ok, "runs": []}); assert [x[0] for x in p] == ["not-running"], p
p = AC.problems(**{**ok, "runs": [run(5, "failure"), run(20, "failure"), run(35, "failure")]}); assert [x[0] for x in p] == ["failing"], p
assert AC.problems(**{**ok, "runs": [run(5, "failure"), run(20)]}) == [], "one red run among green ones is not an alarm"
# (b) a green, reviewed, clean PR that waited 90+ min while the Actions merge is on -> named (held ones are not: Tier R / blocked / tester)
waiting = pr(41, ago=120)                                    # review PASS 120 min ago, green, no conflict
p = AC.problems(**{**ok, "prs": [waiting]}); assert [x[0] for x in p] == ["stalled"] and "#41" in p[0][1], p
assert AC.problems(**{**ok, "prs": [pr(42, ago=60)]}) == [], "under 90 min: not yet"
assert AC.problems(**{**ok, "prs": [pr(43, ago=100, labels=("owner-merge",))]}) == [], "Tier R waits for the owner: not a gap"
assert AC.problems(**{**ok, "prs": [pr(44, ago=100, labels=("blocked",))]}) == [], "a blocked PR is held on purpose"
assert AC.problems(**{**ok, "prs": [pr(45, ago=100, green=False)]}) == [], "red checks: not ready"
p = AC.problems(**{**ok, "prs": [waiting, pr(46, ago=100)]}); assert "#41" in p[0][1] and "#46" in p[0][1], p
# when merge_where is "pc" the stalled PRs are the merge-gap tick's business (mergegap.py), not ours
assert [x[0] for x in AC.problems(**{**ok, "where": "pc", "prs": [waiting]})] == ["off"]

# the one daily line: how long ago the last merge by the bot was
line = AC.line("actions", [run(10)], [merged(95)], NOW); assert "on" in line and "last merge 1 h" in line, line
assert "OFF" in AC.line("pc", [], [], NOW) and "no merge" in AC.line("pc", [], [], NOW)

# tick: reads through gh, alarms once per problem per 24 h, writes the daily line once a day
class GH:
    def __init__(s, prs=(), runs=(), mrg=()): s.prs, s.runs, s.mrg, s.calls = list(prs), list(runs), list(mrg), []
    def __call__(s, *a):
        s.calls.append(a)
        if a[:2] == ("run", "list"): return 0, json.dumps(s.runs)
        if a[:2] == ("pr", "list") and "merged" in a: return 0, json.dumps(s.mrg)
        if a[:2] == ("pr", "list"): return 0, json.dumps(s.prs)
        if a[:2] == ("issue", "list"): return 0, "[]"
        return 1, ""
alarms, logs = [], []
def alarm(rule, subject, text, **k): alarms.append((rule, subject, text, k)); return "told"
st = Path(tempfile.mkdtemp(prefix="am-")) / "automerge_check.json"
gh = GH(prs=[waiting], runs=[run(10)], mrg=[merged(30)])
rows = AC.tick(gh, alarm, st, NOW, where="actions", log=logs.append)
assert [a[1] for a in alarms] == ["stalled"] and alarms[0][0] == "MERGE-ACTIONS" and "#41" in alarms[0][2], alarms
assert any("merge-in-Actions" in l for l in logs), logs                  # the daily line
n_alarm, n_logs = len(alarms), len(logs)
AC.tick(gh, alarm, st, NOW + 30 * 60, where="actions", log=logs.append)   # 30 min later: same problem, no new alarm, no new daily line
assert len(alarms) == n_alarm and len(logs) == n_logs, (alarms, logs)
gh.runs = [run(-25 * 60 + 10)]                                              # the workflow keeps running
AC.tick(gh, alarm, st, NOW + 25 * 3600, where="actions", log=logs.append)  # next day: again (the PR is still waiting)
assert len(alarms) == n_alarm + 1 and len(logs) == n_logs + 1
# OFF is alarmed too (once a day) and unreadable gh changes nothing
alarms.clear(); st2 = Path(tempfile.mkdtemp(prefix="am-")) / "a.json"
AC.tick(GH(), alarm, st2, NOW, where="pc", log=logs.append); assert [a[1] for a in alarms] == ["off"], alarms
bad = lambda *a: (1, ""); alarms.clear()
AC.tick(bad, alarm, Path(tempfile.mkdtemp(prefix="am-")) / "b.json", NOW, where="actions", log=logs.append); assert alarms == []
# the watchdog calls it
assert "automerge_check" in (Path(__file__).parent / "watchdog.py").read_text(encoding="utf-8")
print("ok #1827 merge-in-Actions check")
