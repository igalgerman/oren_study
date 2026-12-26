# Unit test for remote.py with a fake CLI: python tools/runner/test_remote.py
import sys, os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import testreg   # #5832: no added projects
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")   # #229: tests never write to the live .runs
os.environ["OREN_TEST"] = "1"   # #325: start_pregen never launches a real pregen.js under tests
import re, trust   # #800: old fixtures have no author: default them to the owner (explicit authors still count; test_trust.py covers the real rules)
_login = trust.login
trust.login = lambda c: _login(c) or (("oren-study-bot" if re.match(r"\s*(OWNER ANSWER|ANSWERED)", c.get("body") or "") or "owner-answer:" in (c.get("body") or "") else "igalgerman") if isinstance(c, dict) else "")
import json
from pathlib import Path
from unittest.mock import patch
import remote as r
import starts; starts.day_limit = lambda: 0      # #4957: this suite starts one issue many times; the day rule has its own test (test_4957_day_rule.py)
import repos, restfake
_GAME = repos.GAME; repos.GAME = ""   # #792: the older sections below run in one-repo mode (game_repo unset); the two-repo cases are in test_repos.py
import owner_q as OQ   # #608: the owner answer record

class Fake:
    """Records commands; answers with the first (needle, rc, out) whose needle is in the joined command."""
    def __init__(self, *answers): self.answers, self.calls = answers, []
    def __call__(self, cmd, env=None):        # #2438: remote.py reads GitHub as REST; restfake turns it back into the gh command these answers are written for
        return restfake.wrap(lambda c, *a, **k: self._raw(c, env))(cmd)
    def _raw(self, cmd, env=None):
        self.calls.append((cmd, env))
        line = " ".join(map(str, cmd))
        for needle, rc, out in self.answers:
            if needle in line: return rc, out
        return 0, ""

CREATED = """Created cloud session: Spike #143 test
View: https://claude.ai/code/session_01USAbYNsMTEcs7c4DnnSVnm?from=cli&m=0
Resume with: claude --teleport session_01USAbYNsMTEcs7c4DnnSVnm
"""

# start: parse the session id + url from the terminal screen
s = r.parse_start(CREATED)
assert s == {"ok": True, "session": "session_01USAbYNsMTEcs7c4DnnSVnm",
             "url": "https://claude.ai/code/session_01USAbYNsMTEcs7c4DnnSVnm?from=cli&m=0", "error": ""}, s
# start refused (403, usage limit, ...): ok False with the error line -> runner falls back to local
s = r.parse_start("Error: Cloud session create failed: Request failed with status code 403\n")
assert s["ok"] is False and s["session"] == "" and "403" in s["error"], s
assert r.parse_start("")["error"] == "no output"

# Stopping a cloud run uses only its session ID. An unconfirmed archive cannot
# authorize a replacement.
credentials = Path(os.environ["RUNNER_RUNS"]) / ".credentials.json"
credentials.write_text(json.dumps({"claudeAiOauth": {"accessToken": "fake-token"}}), encoding="utf-8")
with patch.dict(os.environ, {"OREN_TEST": "", "CLAUDE_CONFIG_DIR": str(credentials.parent)}):
    with patch("urllib.request.urlopen") as open_archive:
        response = open_archive.return_value.__enter__.return_value
        response.status = 200
        assert r.stop("session_example")
        request = open_archive.call_args.args[0]
        assert request.full_url == "https://api.anthropic.com/v1/sessions/session_example/archive"
        assert request.get_method() == "POST"
        response.status = 409
        assert not r.stop("session_example")
        open_archive.side_effect = TimeoutError
        assert not r.stop("session_example")

# start runs claude --cloud in a herdr terminal (needs a TTY) without the inference-only token
f = Fake(("read", 0, CREATED))
s = r.start(143, "do it", cwd="C:/x", run=f)
assert s["ok"] and s["session"].startswith("session_"), s
start_cmd = next(c[0] for c in f.calls if c[0][1] == "run")
first = " ".join(start_cmd)
assert " run " in f"{first} " and "--name remote-143" in first and "--cloud" in first, first
assert "unset CLAUDE_CODE_OAUTH_TOKEN" in first, first
assert start_cmd[-1].endswith("do it " + r.NO_CARDS) and "user.email" in start_cmd[-1], "task passed as its own argument"
assert any("wait" in c[0] for c in f.calls), "waits for the start command to end"
# #778: every cloud start has an explicit permission mode (else the owner's 'auto' default sends approval asks to his phone)
bash_line = start_cmd[start_cmd.index("-c") + 1]
assert "--permission-mode bypassPermissions" in bash_line and bash_line.endswith('--cloud "$1"'), bash_line
assert r.start_command("opus", "high") == ('unset CLAUDE_CODE_OAUTH_TOKEN; "$0" --model opus --effort high '
                                           '--permission-mode bypassPermissions --cloud "$1"'), r.start_command("opus", "high")
assert r.start_command() == 'unset CLAUDE_CODE_OAUTH_TOKEN; "$0" --permission-mode bypassPermissions --cloud "$1"'
# terminal could not even start -> refused
f = Fake(("run", 1, "hc: no server"))
s = r.start(143, "do it", cwd="C:/x", run=f)
assert not s["ok"] and "no server" in s["error"], s

# send: claude -p --cloud <id> <text>, no TTY needed, token removed from env
f = Fake(("--cloud", 0, json.dumps({"ok": True, "session_id": "session_A", "url": "u"}) + "\nSessionEnd hook ... failed\n"))
assert r.send("session_A", "hello", run=f) == {"ok": True, "error": ""}
cmd, env = f.calls[0]
assert cmd[1:4] == ["-p", "--cloud", "session_A"] and cmd[-1] == "hello", cmd
assert env is not None and "CLAUDE_CODE_OAUTH_TOKEN" not in env
f = Fake(("--cloud", 1, "Error: not a cloud session ID or URL."))
s = r.send("bad", "hi", run=f)
assert s["ok"] is False and "not a cloud session" in s["error"], s

# status from GitHub: last RESULT/QUESTION comment wins; otherwise working (PR or not)
assert r.state_from(["hi", "RESULT: DONE https://x/pull/1\n\n---\n_Generated_"], None)["state"] == "done"
assert r.state_from(["RESULT: STUCK no access"], None) == {"state": "stuck", "line": "RESULT: STUCK no access", "pr": None}
assert r.state_from(["QUESTION: A or B?"], None)["state"] == "question"
assert r.state_from(["QUESTION: A or B?", "RESULT: DONE"], None)["state"] == "done"
assert r.state_from(["RESULT: DONE", "QUESTION: again?"], None)["state"] == "question"
assert r.state_from(["Runner: started"], {"number": 5, "url": "u"}) == {"state": "working", "line": "", "pr": {"number": 5, "url": "u"}}
assert r.state_from([], None)["state"] == "working"

f = Fake(("issue view", 0, json.dumps({"comments": [{"body": "RESULT: DONE u"}]})),
         ("pr list", 0, json.dumps([{"number": 145, "url": "u", "isDraft": True}])))
st = r.status(143, run=f)
assert st["state"] == "done" and st["pr"]["number"] == 145, st
assert any("lane/143" in " ".join(c[0]) for c in f.calls)
print("ok remote")
# #133: comments before `since` are ignored (an earlier run's RESULT line)
f = Fake(("issue view", 0, json.dumps({"comments": [{"body": "RESULT: DONE old", "createdAt": "2026-11-26T08:00:00Z"}]})), ("pr list", 0, "[]"))
assert r.status(5, run=f, since="2026-11-26T09:00:00Z")["state"] == "working"
f = Fake(("issue view", 0, json.dumps({"comments": [{"body": "RESULT: DONE new", "createdAt": "2026-11-26T09:30:00Z"}]})), ("pr list", 0, "[]"))
assert r.status(5, run=f, since="2026-11-26T09:00:00Z")["state"] == "done"
print("ok since")
# #2959 (PR #541): a REOPENED rolling issue (the canary): an earlier run's RESULT comment is not read as this run's
rolling = [{"body": "RESULT: DONE https://github.com/x/y/pull/1", "createdAt": "2026-11-26T08:00:00Z"},
           {"body": "Canary run 2026-11-26 09:00: append a line", "createdAt": "2026-11-26T09:00:00Z"}]
f = Fake(("issue view", 0, json.dumps({"comments": rolling})), ("pr list", 0, "[]"))
assert r.status(401, run=f, since="2026-11-26T09:00:00Z")["state"] == "working", "the earlier run's RESULT must not close this run"
print("ok reopened rolling issue")

# cloud (#136): one row per open issue labelled cloud; state, last activity, PR, session, STALE after stuck_hours quiet
assert r.STALE_MIN == int(r.CFG["stuck_hours"] * 60)
import calendar
NOW = calendar.timegm((2026, 11, 26, 12, 0, 0, 0, 0, 0))
c = lambda body, at: {"body": body, "createdAt": at}
iss = {"number": 140, "title": "t140", "createdAt": "2026-11-26T09:00:00Z", "comments": [
    c("Running in a cloud session ... https://claude.ai/code/session_01ABC?from=cli", "2026-11-26T09:05:00Z"),
    c("progress note", "2026-11-26T09:30:00Z")]}
row = r.cloud_lane(iss, None, "", NOW)
assert row == {"n": 140, "title": "t140", "state": "working", "line": "", "last": "2026-11-26T09:30:00Z", "stale": True,
               "pr": "", "session": "https://claude.ai/code/session_01ABC", "manual": False}, row
assert r.cloud_lane(iss, None, "2026-11-26T11:30:00Z", NOW)["stale"] is False          # a new commit counts as activity
pr = {"number": 201, "url": "https://github.com/x/y/pull/201"}
done = {**iss, "comments": iss["comments"] + [c("RESULT: DONE https://github.com/x/y/pull/201", "2026-11-26T09:40:00Z")]}
row = r.cloud_lane(done, pr, "", NOW)
assert (row["state"], row["stale"], row["pr"]) == ("done", True, pr["url"]), row           # any state: quiet stuck_hours+ = STALE
assert r.cloud_lane({**iss, "comments": [c("QUESTION: a or b?", "2026-11-26T11:50:00Z")]}, None, "", NOW)["state"] == "question"
f = Fake(("issue list", 0, json.dumps([iss])), ("issue view", 0, json.dumps({"comments": iss["comments"]})),      # #2438: comments and commits are read per issue / PR
         ("pr view", 0, json.dumps({"commits": [{"committedDate": "2026-11-26T11:45:00Z"}]})),
         ("pr list", 0, json.dumps([{**pr, "headRefName": "lane/140"}])))
rows = r.cloud(run=f, now=NOW)
assert [(x["n"], x["stale"], x["last"], x["pr"]) for x in rows] == [(140, False, "2026-11-26T11:45:00Z", pr["url"])], rows
assert "--label" in f.calls[0][0] and "cloud" in f.calls[0][0]
BR = lambda d: json.dumps({"commit": {"commit": {"committer": {"date": d}}}})          # #2438: the lane's last commit by REST (branches/lane/<n>), not a GraphQL query
f = Fake(("issue list", 0, json.dumps([iss])), ("pr list", 0, "[]"), ("branches/lane/140", 0, BR("2026-11-26T11:55:00Z")))
assert r.cloud(run=f, now=NOW)[0]["last"] == "2026-11-26T11:55:00Z"                       # no PR yet: the lane branch's last commit
assert not any("graphql" in " ".join(map(str, c[0])) for c in f.calls), "#2438: no GraphQL"
f = Fake(("branches/lane/1", 0, BR("d1")), ("branches/lane/2", 1, "404"), ("branches/lane/3", 0, BR("d3")))
assert r.lane_dates([1, 2, 3], run=f) == {1: "d1", 3: "d3"} and len(f.calls) == 3 and r.lane_dates([], run=f) == {} and len(f.calls) == 3, "one REST read per lane, none for no lanes"
assert r.lane_dates([1], run=Fake(("branches", 1, "boom"))) == {}
assert r.cloud(run=Fake(("issue list", 1, "error")), now=NOW) == []
print("ok cloud")

# #236: a reopened issue: RESULT lines from before the latest "Runner: started" comment belong to the earlier run
old_run = [c("RESULT: DONE https://github.com/x/y/pull/197", "2026-11-26T10:00:00Z"),
           c("Runner: started (core lane, remote, worker sonnet, reviewer sonnet).", "2026-11-26T13:16:00Z")]
assert [x["body"] for x in r.current_run(old_run)] == [old_run[1]["body"]]
assert r.current_run([c("RESULT: DONE", "2026-11-26T10:00:00Z")]) == [c("RESULT: DONE", "2026-11-26T10:00:00Z")]   # no runner comment: all count
f = Fake(("issue view", 0, json.dumps({"comments": old_run})), ("pr list", 0, json.dumps([{"number": 197, "url": "u"}])))
assert r.status(192, run=f)["state"] == "working"                                          # CLI status (no since): old RESULT ignored
f = Fake(("issue view", 0, json.dumps({"comments": old_run + [c("RESULT: DONE new", "2026-11-26T14:00:00Z")]})), ("pr list", 0, "[]"))
assert r.status(192, run=f)["state"] == "done"                                             # new RESULT after the start -> done
assert r.status(192, run=f, since="2026-11-26T13:16:00Z")["state"] == "done"
assert r.cloud_lane({**iss, "comments": old_run}, None, "", NOW)["state"] == "working"     # panel row too
# #236: the cloud table/count also has in-progress issues whose run is remote (.runs/<n>/where), not only label cloud
(r.RUNS / "208").mkdir(parents=True); (r.RUNS / "208" / "where").write_text("remote")
(r.RUNS / "209").mkdir(parents=True); (r.RUNS / "209" / "where").write_text("local")
inprog = [{"number": 208, "title": "t208", "createdAt": "2026-11-26T09:00:00Z", "comments": []},
          {"number": 209, "title": "t209", "createdAt": "2026-11-26T09:00:00Z", "comments": []}]
f = Fake(("label cloud", 0, json.dumps([iss])), ("label in-progress", 0, json.dumps(inprog + [iss])), ("pr list", 0, "[]"))
assert [x["n"] for x in r.cloud(run=f, now=NOW)] == [140, 208]
print("ok current run")

# #263: a merged PR means done (even without a RESULT line); a session with no run dir (remote.py start by hand) is manual
assert r.cloud_lane(iss, {**pr, "mergedAt": "2026-11-26T10:00:00Z"}, "", NOW)["state"] == "done"
assert r.cloud_lane(iss, {**pr, "mergedAt": None}, "", NOW)["state"] == "working"
assert r.cloud_lane(iss, None, "", NOW, manual=True)["manual"] is True
f = Fake(("label cloud", 0, json.dumps([iss])), ("label in-progress", 0, json.dumps(inprog)), ("pr list", 0, "[]"))
assert [(x["n"], x["manual"]) for x in r.cloud(run=f, now=NOW)] == [(140, True), (208, False)]   # 140: no .runs/140
assert any("pr" in c and "list" in c for c, _ in f.calls)          # the PR list is read (REST: mergedAt is always in it, #2438)
assert [r.active(x) for x in [{"state": "working"}, {"state": "done"}, {"state": "question"}]] == [True, False, True]
print("ok #263 done/manual")

# #246: a cloud worker may only push claude/* branches: pr_for(n) -> (number, headRefName)
#   lane/<n> first, else the PR URL in this run's RESULT: DONE line, else an open PR whose body says Fixes/Closes #n
CL = "claude/github-issue-236-u7l8gj"
run236 = {"comments": [c("Runner: started (pack lane, remote)", "2026-11-26T13:00:00Z"),
                       c("RESULT: DONE https://github.com/igalgerman/oren_study/pull/243", "2026-11-26T13:25:00Z")]}
f = Fake(("--head lane/236", 0, json.dumps([{"number": 240, "headRefName": "lane/236"}])))
assert r.pr_for(236, run=f) == (240, "lane/236")
f = Fake(("--head lane/236", 0, "[]"), ("issue view", 0, json.dumps(run236)),
         ("pr view 243", 0, json.dumps({"number": 243, "headRefName": CL, "state": "OPEN"})))
assert r.pr_for(236, run=f) == (243, CL)
assert r.pr_for(236, run=f, state="merged") == (None, None)                     # that PR is still open, not merged
f = Fake(("--head lane/236", 0, "[]"), ("issue view", 0, json.dumps(run236)),
         ("pr view 243", 0, json.dumps({"number": 243, "headRefName": CL, "state": "MERGED"})))
assert r.pr_for(236, run=f, state="merged") == (243, CL)
old = {"comments": [c("RESULT: DONE https://github.com/x/y/pull/197", "2026-11-26T10:00:00Z"), c("Runner: started (x)", "2026-11-26T13:00:00Z")]}
f = Fake(("--head lane/236", 0, "[]"), ("issue view", 0, json.dumps(old)),
         ("pr view 197", 0, json.dumps({"number": 197, "headRefName": "lane/197", "state": "OPEN"})),
         ("pr list", 0, json.dumps([{"number": 250, "headRefName": "claude/x", "body": "Fixes #2366"},
                                    {"number": 243, "headRefName": CL, "body": "Summary\n\nCloses #236\n"}])))
assert r.pr_for(236, run=f) == (243, CL)                                         # an earlier run's URL is ignored; body Closes #236 (not #2366)
f = Fake(("issue view", 0, json.dumps({"comments": []})), ("pr list", 0, "[]"))
assert r.pr_for(236, run=f) == (None, None)
_s0 = r._sleep; r._sleep = lambda s: None
try: r.pr_for(236, run=Fake(("gh", 1, "error"))); raise AssertionError("a failed read is not 'no PR' (#2075)")
except r.ReadRefused: pass
r._sleep = _s0
# status() and the cloud table find the claude/* PR too
f = Fake(("--head lane/236", 0, "[]"), ("issue view", 0, json.dumps(run236)),
         ("pr view 243", 0, json.dumps({"number": 243, "headRefName": CL, "state": "OPEN", "url": "https://github.com/igalgerman/oren_study/pull/243", "isDraft": False})))
st = r.status(236, run=f)
assert st["state"] == "done" and st["pr"]["number"] == 243, st
f = Fake(("issue list", 0, json.dumps([iss])), ("pr view", 0, json.dumps({"commits": [{"committedDate": "2026-11-26T11:45:00Z"}]})),
         ("pr list", 0, json.dumps([{**pr, "headRefName": "claude/abc", "body": "Fixes #140"}])))
assert [(x["n"], x["last"], x["pr"]) for x in r.cloud(run=f, now=NOW)] == [(140, "2026-11-26T11:45:00Z", pr["url"])]
print("ok #246 pr_for")

# #1811: a second PR of a multi-PR issue uses lane/<n>-2: found when lane/<n> has no open PR; two open -> the newest, and the log says which
LOG = []
_ll = r.log_line; r.log_line = LOG.append
two = [{"number": 1810, "headRefName": "lane/1614-2", "createdAt": "2026-12-01T10:00:00Z"},
       {"number": 1815, "headRefName": "lane/1614-3", "createdAt": "2026-12-02T10:00:00Z"},
       {"number": 1700, "headRefName": "lane/16140", "createdAt": "2026-12-03T10:00:00Z"},
       {"number": 1701, "headRefName": "claude/x", "createdAt": "2026-12-03T11:00:00Z"}]
f = Fake(("--head lane/1614", 0, "[]"), ("--limit 100", 0, json.dumps(two[:1] + two[2:])))
assert r.pr_for(1614, run=f) == (1810, "lane/1614-2")               # lane/1614 merged (no open PR), -2 open
f = Fake(("--head lane/1614", 0, "[]"), ("--limit 100", 0, json.dumps(two)))
LOG.clear()
assert r.pr_for(1614, run=f) == (1815, "lane/1614-3")               # two open: the newest head
assert any("1815" in l and "1810" in l for l in LOG), LOG           # and the line says which
f = Fake(("--head lane/1614", 0, json.dumps([{"number": 1600, "headRefName": "lane/1614"}])), ("--limit 100", 0, json.dumps(two)))
assert r.pr_for(1614, run=f) == (1600, "lane/1614")                 # plain lane/<n> still first
r.log_line = _ll
print("ok #1811 lane/<n>-<k>")

# #2245: a reopened issue's older merged PR is not done; a PR merged after the run started is
OLD = {"number": 90, "headRefName": "lane/2245", "mergedAt": "2026-11-20T10:00:00Z", "createdAt": "2026-11-20T09:00:00Z"}
NEW = {"number": 95, "headRefName": "lane/2245", "mergedAt": "2026-12-05T10:00:00Z", "createdAt": "2026-12-05T09:00:00Z"}
RUN0 = "2026-12-01T00:00:00Z"
f = Fake(("--head lane/2245", 0, json.dumps([OLD])), ("issue view", 0, json.dumps({"comments": []})), ("pr list", 0, "[]"))
assert r.pr_for(2245, run=f, state="merged") == (90, "lane/2245")                        # no since: as before
f = Fake(("--head lane/2245", 0, json.dumps([OLD])), ("issue view", 0, json.dumps({"comments": []})), ("pr list", 0, "[]"))
assert r.pr_for(2245, run=f, state="merged", merged_since=RUN0) == (None, None)          # merged before this run: not done
# (REST: mergedAt is always in the answer, #2438)
f = Fake(("--head lane/2245", 0, json.dumps([NEW])))
assert r.pr_for(2245, run=f, state="merged", merged_since=RUN0) == (95, "lane/2245")     # merged after: done
print("ok #2245 merged_since")


# #297: a worker that opened a PR but never posted RESULT: DONE -> done once the PR head is quiet 10 min (log it)
assert r.QUIET_MIN == 10
NOW297 = calendar.timegm((2026, 11, 26, 14, 40, 0, 0, 0, 0))
pr297 = lambda at, state="OPEN": {"number": 270, "url": "https://github.com/igalgerman/oren_study/pull/270", "isDraft": False, "state": state,
                                  "headRefName": "claude/x", "createdAt": "2026-11-26T14:24:00Z", "commits": [{"committedDate": at}]}
started = {"comments": [c("Runner: started (pack lane, remote)", "2026-11-26T14:10:00Z")]}
f = Fake(("issue view", 0, json.dumps(started)), ("--head lane/269", 0, "[]"), ("pr list", 0, json.dumps([{**pr297("2026-11-26T14:24:00Z"), "body": "Fixes #269"}])))
st = r.status(269, run=f, now=NOW297)
assert r.status(269, run=f, now=NOW297, quiet_pr=False)["state"] == "working"
assert st["state"] == "done" and st["line"].startswith("RESULT: DONE https://github.com/igalgerman/oren_study/pull/270"), st
assert "done by PR (no RESULT line)" in st["line"] and st["pr"]["number"] == 270, st
assert "done by PR (no RESULT line)" in (r.RUNS / "runner.log").read_text(encoding="utf-8")
f = Fake(("issue view", 0, json.dumps(started)), ("--head lane/269", 0, "[]"), ("pr list", 0, json.dumps([{**pr297("2026-11-26T14:35:00Z"), "body": "Fixes #269"}])))
assert r.status(269, run=f, now=NOW297)["state"] == "working"                       # a commit 5 min ago: still working
f = Fake(("issue view", 0, json.dumps(started)), ("pr list", 0, "[]"))
assert r.status(269, run=f, now=NOW297)["state"] == "working"                       # no PR: working as before
f = Fake(("issue view", 0, json.dumps(started)), ("--head lane/269", 0, "[]"), ("pr list", 0, json.dumps([{**pr297("2026-11-26T14:24:00Z", "CLOSED"), "body": "Fixes #269"}])))
assert r.status(269, run=f, now=NOW297)["state"] == "working"                       # a closed PR does not count
f = Fake(("issue view", 0, json.dumps({"comments": started["comments"] + [c("RESULT: DONE https://github.com/igalgerman/oren_study/pull/270", "2026-11-26T14:36:00Z")]})),
         ("pr view 270", 0, json.dumps(pr297("2026-11-26T14:35:00Z"))))
st = r.status(269, run=f, now=NOW297)
assert st["state"] == "done" and st["line"] == "RESULT: DONE https://github.com/igalgerman/oren_study/pull/270", st   # RESULT line: done as today
assert r.pr_quiet(pr297("2026-11-26T14:30:00Z"), NOW297) and not r.pr_quiet(pr297("2026-11-26T14:31:00Z"), NOW297)
assert not r.pr_quiet({**pr297("2026-11-26T14:24:00Z"), "isDraft": True}, NOW297)   # #247 (PR #308): a draft is not sent to review
assert not r.pr_quiet(None, NOW297) and not r.pr_quiet({**pr297("x"), "commits": []}, NOW297)
# panel row: open PR, quiet 10 min, no RESULT line -> 'waiting review' (not 'working'); recent commit -> working
iss297 = {"number": 269, "title": "t269", "createdAt": "2026-11-26T14:00:00Z", "comments": started["comments"]}
assert r.cloud_lane(iss297, pr297("2026-11-26T14:24:00Z"), "2026-11-26T14:24:00Z", NOW297)["state"] == "waiting review"
assert r.cloud_lane(iss297, pr297("2026-11-26T14:35:00Z"), "2026-11-26T14:35:00Z", NOW297)["state"] == "working"
assert r.active({"state": "waiting review"})
f = Fake(("issue list", 0, json.dumps([iss297])), ("pr list", 0, json.dumps([{**pr297("2026-11-26T14:24:00Z"), "body": "Fixes #269", "mergedAt": None}])))
assert [x["state"] for x in r.cloud(run=f, now=NOW297)] == ["waiting review"]
print("ok #297 done by PR")

# #134: the cloud reviewer posts its verdict as a PR comment; the last VERDICT line (own line, not in backticks) wins
assert r.verdict_from(["looks fine", "Review\n\nVERDICT: FIX no test for x\n\n---\n_Generated by Claude Code_"]) == \
    ("VERDICT: FIX no test for x", "Review\n\nVERDICT: FIX no test for x\n\n---\n_Generated by Claude Code_")
assert r.verdict_from(["VERDICT: FIX a", "VERDICT: PASS"])[0] == "VERDICT: PASS"
assert r.verdict_from(["end with `VERDICT: PASS`", "no verdict"]) == ("", "")
f = Fake(("pr view", 0, json.dumps({"comments": [{"body": "VERDICT: FIX old", "createdAt": "2026-11-26T08:00:00Z"},
                                                 {"body": "VERDICT: PASS-NOTES a; b", "createdAt": "2026-11-26T09:30:00Z"}]})))
st = r.review_status(201, run=f, since="2026-11-26T09:00:00Z")
assert st == {"state": "done", "line": "VERDICT: PASS-NOTES a; b", "body": "VERDICT: PASS-NOTES a; b", "comments": ["VERDICT: PASS-NOTES a; b"]}, st   # #2051: + the round's comments
assert f.calls[0][0][:4] == ["gh", "pr", "view", "201"]
f2 = Fake(("pr view", 0, json.dumps({"comments": [{"body": "TOKENS: input=7 output=8 cache_read=9", "createdAt": "2026-11-26T09:20:00Z"}, {"body": "VERDICT: PASS", "createdAt": "2026-11-26T09:30:00Z"}]})))
st2 = r.review_status(201, run=f2, since="2026-11-26T09:00:00Z")
assert st2["body"] == "VERDICT: PASS" and "TOKENS: input=7 output=8 cache_read=9" in st2["comments"], st2     # #2051: a TOKENS comment beside the VERDICT is still seen
assert r.review_status(201, run=f, since="2026-11-26T10:00:00Z")["state"] == "working"     # only comments of this round count
assert r.review_status(201, run=Fake(("pr view", 1, "error")))["state"] == "working"
print("ok review_status")

# #135: the owner's answer to a cloud QUESTION, read from the issue comments
Q = {"body": "QUESTION: red or green? 1. red 2. green"}
PARK = {"body": "Parked (cloud): the cloud session waits for the owner."}
assert r.answer_after_question([Q]) == ""                                                    # no answer yet
assert r.answer_after_question([Q, PARK]) == ""                                              # runner/tool comments are no answer
assert r.answer_after_question([Q, PARK, {"body": OQ.answer_body("abcdef012345", "green")}]) == "green"
assert r.answer_after_question([{"body": "x"}, {"body": Q["body"]}, {"body": OQ.answer_body("abcdef012345", "2")}]) == "2"
assert r.answer_after_question([Q, {"body": OQ.answer_body("abcdef012345", "ירוק")}]) == "ירוק"     # #608: the owner_q record
# #608: only an owner_q answer record counts; any free comment from the shared account is no answer
assert r.answer_after_question([Q, {"body": "OWNER ANSWER (question window, owner-q:abcdef012345): ירוק"}]) == ""   # no hidden record mark
assert r.answer_after_question([Q, {"body": "HOLD (owner-merge): #64 waits for the owner; re-parked."}]) == ""   # the orchestrator's own note
assert r.answer_after_question([Q, {"body": "design approved (owner, 27 Nov, via cloud session)"}]) == ""
assert r.answer_after_question([Q, {"body": "done\n\n---\n_Generated by [Claude Code](https://claude.ai/code)_"}]) == ""   # a Claude session's comment
assert r.answer_after_question([Q, {"body": "<!-- owner_q --> x"}]) == ""
# #3054: with the issue number, only a record with the key of THIS question counts (like owner_q.gate), not any record
_k = OQ.key_of("remote-9", "QUESTION: red or green? 1. red 2. green")
assert r.answer_after_question([Q, {"body": OQ.answer_body(_k, "green")}], 9) == "green"
assert r.answer_after_question([Q, {"body": OQ.answer_body("abcdef012345", "green")}], 9) == ""     # a record of another question
assert r.answer_after_question([Q, {"body": OQ.answer_body("abcdef012345", "green")}, {"body": "RESULT: DONE https://p"}]) == ""   # the session went on: nothing waits
assert r.answer_after_question([Q, {"body": OQ.answer_body("abcdef012345", "green")}, {"body": "Runner: started (pack lane, remote)"}]) == ""   # already used by a resumed run
assert r.answer_after_question([{"body": OQ.answer_body("abcdef012345", "green")}, Q]) == ""                                 # a comment before the question is no answer
assert r.answer_after_question([Q, {"body": OQ.answer_body("abcdef012345", "a")}, {"body": "QUESTION: b or c?"}, {"body": OQ.answer_body("abcdef012345", "c")}]) == "c"   # the last question counts
assert r.answer_after_question([]) == ""
print("ok answer_after_question")

# #277: a run waiting for a core slot shows 'waiting for core slot' (still listed, not a busy lane);
# STALE counts only activity since THIS run started (older comments/commits ignored)
NOW277 = calendar.timegm((2026, 11, 26, 14, 35, 0, 0, 0, 0))
i57 = {"number": 57, "title": "t57", "createdAt": "2026-11-20T09:00:00Z", "comments": [c("old note", "2026-11-25T22:46:00Z")]}
row = r.cloud_lane(i57, None, "2026-11-25T20:00:00Z", NOW277, waiting=True, since="2026-11-26T14:22:00Z")
assert row["state"] == r.WAIT_CORE == "waiting for core slot" and row["stale"] is False and row["last"] == "2026-11-26T14:22:00Z", row
assert r.active(row) and not r.busy(row) and r.busy({"state": "working"}) and not r.busy({"state": "done"})
assert r.cloud_lane(i57, None, "", calendar.timegm((2026, 11, 26, 18, 0, 0, 0, 0, 0)), since="2026-11-26T14:22:00Z")["stale"] is True   # quiet since start
assert r.cloud_lane(i57, None, "2026-11-26T14:30:00Z", NOW277, since="2026-11-26T14:22:00Z")["last"] == "2026-11-26T14:30:00Z"
# cloud(): since = when .runs/<n>/where was written; waiting = .runs/<n>/core_wait with a live pid
(r.RUNS / "57").mkdir(parents=True, exist_ok=True); (r.RUNS / "57" / "where").write_text("remote")
os.utime(r.RUNS / "57" / "where", (NOW277 - 600, NOW277 - 600)); (r.RUNS / "57" / "core_wait").write_text(str(os.getpid()))
f = Fake(("--label cloud", 0, "[]"), ("--label in-progress", 0, json.dumps([i57])), ("pr list", 0, "[]"), ("branches/", 1, ""))
row = r.cloud(run=f, now=NOW277)[0]
assert row["state"] == "waiting for core slot" and not row["stale"] and row["last"] == "2026-11-26T14:25:00Z", row
print("ok #277")

# ---------- #289: ONE poller serves all cloud lanes (lanes.py) ----------
import tempfile as _tf
from pathlib import Path as _P
import lanes as L
runs = _P(_tf.mkdtemp(prefix="lanes-test-"))
alive = lambda pid: pid == 4242
# a cloud pick is queued, and while queued it already counts as a live run-<n> (no observer rerun, no recover restart)
L.queue(runs, {"number": 12, "labels": ["pack"]}); L.queue(runs, {"number": 7, "labels": ["core"]})
assert [i["number"] for i in L.queued(runs)] == [7, 12]
assert L.held(runs, alive) == {7, 12}
v = L.with_virtual([{"name": "run-7", "state": "live", "address": "w1"}, {"name": "orchestrator", "state": "live"}], runs, alive)
assert [t["name"] for t in v] == ["run-7", "orchestrator", "run-12"] and v[-1]["virtual"] and "address" not in v[-1], v
# serve: ONE loop runs every queued lane (here inline), writes lanes.json while it runs, logs each result, exits when idle
clock = {"t": 1000.0}
seen, results = [], []
def proc(issue):
    seen.append((issue["number"], L.held(runs, alive)))     # while it runs, the poller holds it
    return f"DONE #{issue['number']}"
def fake_sleep(s): clock["t"] += s
n = L.serve(runs, proc, lambda k, res: results.append((k, res)), pid=4242, clock=lambda: clock["t"], sleep=fake_sleep,
            idle_s=60, step_s=10, start=lambda fn: fn())
assert n == 2 and [k for k, _ in seen] == [7, 12] and 12 in seen[1][1], seen
assert results == [(7, "DONE #7"), (12, "DONE #12")], results
assert L.queued(runs) == [] and not (runs / "lanes.json").exists()      # idle -> state cleared, process ends
assert L.held(runs, alive) == set() and L.virtual(runs, alive) == []
# a crashing lane never kills the poller (the other lanes go on), the result says why
L.queue(runs, {"number": 3}); L.queue(runs, {"number": 4})
out = []
def boom(issue):
    if issue["number"] == 3: raise RuntimeError("x")
    return "DONE"
L.serve(runs, boom, lambda k, res: out.append((k, res)), pid=4242, clock=lambda: clock["t"], sleep=fake_sleep, idle_s=30, start=lambda fn: fn())
assert out[0][0] == 3 and out[0][1].startswith("BLOCKED: lanes error") and out[1] == (4, "DONE"), out
# #1195: a TypeError from mixed old/new modules is retried once (not BLOCKED); a second one blocks; a real bug still blocks
L.queue(runs, {"number": 8}); L.queue(runs, {"number": 9})
calls, out = [], []
def mixed(issue):
    calls.append(issue["number"])
    if issue["number"] == 8 and calls.count(8) == 1: raise TypeError("log_line() got an unexpected keyword argument 'saved'")
    if issue["number"] == 9: raise TypeError("real bug")
    return "DONE"
L.serve(runs, mixed, lambda k, res: out.append((k, res)), pid=4242, clock=lambda: clock["t"], sleep=fake_sleep, idle_s=30, start=lambda fn: fn())
assert (8, "DONE") in out and calls.count(8) == 2, (out, calls)
assert calls.count(9) == 2 and [r for k, r in out if k == 9][0].startswith("BLOCKED: lanes error"), (out, calls)
# a dead poller holds nothing (its lanes are free for recover / the observer)
L.write_state(runs, 999, {5}); assert L.held(runs, alive) == set()
L.write_state(runs, 4242, {5}); assert L.held(runs, alive) == {5}
# stop (#364 safety net on a virtual run): a flag the lane's wait loop reads; a new start clears it
L.stop(runs, 5); assert L.stopped(runs, 5); L.clear_stop(runs, 5); assert not L.stopped(runs, 5)
# aligned_sleep: every lane wakes on the same minute grid (one shared poll)
naps = []
L.aligned_sleep(60, clock=lambda: 600_015.0, sleep=naps.append); L.aligned_sleep(60, clock=lambda: 600_050.0, sleep=naps.append)
L.aligned_sleep(60, clock=lambda: 600_000.0, sleep=naps.append)
assert naps == [45.0, 10.0, 60.0] and len({600_015 + naps[0], 600_050 + naps[1]}) == 1, naps
print("ok #289 lanes poller")

# ---------- #289: launch = start a cloud session without waiting (the watchdog tick stays short) ----------
f = Fake()
res = r.launch(262, "resolve it", cwd=".", run=f, name="resolve-262")
assert res["ok"] and [c[0][1] for c in f.calls] == ["rm", "run"], f.calls
run_cmd = f.calls[1][0]
assert "--name" in run_cmd and run_cmd[run_cmd.index("--name") + 1] == "resolve-262" and "issue=262" in run_cmd and "role=remote" in run_cmd, run_cmd
assert not any("wait" == c[0][1] for c in f.calls)
f = Fake(("run --bg", 3, "name_taken"))
assert r.launch(262, "x", cwd=".", run=f, name="resolve-262") == {"ok": False, "session": "", "url": "", "error": "name_taken"}
print("ok #289 launch")

# #713: --effort in the argv; a start refused with it retries once without it
ran = []
def _run(args, **k): ran.append(args); return (0, CREATED)
r.start(7, "t", ".", run=_run, effort="high")
cmd = next(a for a in ran if "--bg" in a)
assert "--effort high" in " ".join(cmd), cmd
ran.clear(); r.start(7, "t", ".", run=_run)
assert "--effort" not in " ".join(next(a for a in ran if "--bg" in a))
ran.clear(); r.launch(7, "t", ".", run=_run, effort="xhigh")
assert "--effort xhigh" in " ".join(next(a for a in ran if "--bg" in a))
ran.clear()
def _run2(args, **k):
    ran.append(args)
    if "read" in args: return (0, CREATED if "--effort" not in " ".join([a for a in ran if "--bg" in a][-1]) else "Error: unknown option '--effort'")
    return (0, "")
s = r.start(7, "t", ".", run=_run2, effort="high")
bgs = [" ".join(a) for a in ran if "--bg" in a]
assert s["ok"] and len(bgs) == 2 and "--effort" in bgs[0] and "--effort" not in bgs[1], bgs
# #1453: only an error about the effort flag drops the effort; any other error is reported and the requested effort is kept (no second start)
ran.clear()
def _run3(args, **k):
    ran.append(args)
    if "read" in args: return (0, "Error: login revoked, run claude login")
    return (0, "")
s = r.start(7, "t", ".", run=_run3, effort="high")
bgs = [" ".join(a) for a in ran if "--bg" in a]
assert not s["ok"] and "login revoked" in s["error"] and len(bgs) == 1 and "--effort high" in bgs[0], (s, bgs)
print("ok remote effort")

# #1237: a slow start (window empty at the first read) is waited for, never reported as 'no output'; a real error ends it at once
_slept = []
_reads = []
def _slow(args, **k):
    if "read" in args:
        _reads.append(1)
        return (0, CREATED if len(_reads) >= 4 else ("" if len(_reads) < 2 else "Starting cloud session...\n"))
    return (0, "")
s = r.start(8, "t", ".", run=_slow, sleep=_slept.append)
assert s["ok"] and s["session"].startswith("session_") and len(_reads) == 4 and len(_slept) == 3, (s, len(_reads), _slept)
_reads.clear(); _slept.clear()
def _err(args, **k):
    if "read" in args: _reads.append(1); return (0, "Error: Cloud session create failed: Request failed with status code 403\n")
    return (0, "")
s = r.start(8, "t", ".", run=_err, sleep=_slept.append)
assert not s["ok"] and "403" in s["error"] and len(_reads) == 1 and not _slept, (s, _reads)
_reads.clear(); _slept.clear()
def _never(args, **k):
    if "read" in args: _reads.append(1); return (0, "")
    return (0, "")
s = r.start(8, "t", ".", run=_never, sleep=_slept.append)
assert not s["ok"] and s["error"] == "no output" and sum(_slept) >= r.START_WAIT_S, (s, sum(_slept))
print("ok #1237 slow start")

# #1579: a QUESTION: followed by a RESULT line is not lost
_c = ["Runner: started (x)", "Some text\nQUESTION: pick A or B?", "RESULT: DONE https://x/pull/1", "QUESTION: pick A or B?"]
assert r.dropped_questions(_c[:3]) == ["QUESTION: pick A or B?"], r.dropped_questions(_c[:3])
assert r.dropped_questions(_c[:2] + ["QUESTION: pick A or B?", "RESULT: DONE u"]) == ["QUESTION: pick A or B?"]                      # same text twice: once
assert r.dropped_questions(["QUESTION: q1", "RESULT: STUCK x"]) == ["QUESTION: q1"]
assert r.dropped_questions(["QUESTION: q1"]) == []                                  # last marker = a normal question, park_remote handles it
assert r.dropped_questions(["RESULT: DONE u"]) == []
_posted = []
_oq = OQ.post; OQ.post = lambda w, q, *a, **k: _posted.append((w, q)) or "url"
_cm = [{"body": "Runner: started (c)"}, {"body": "QUESTION: pick A or B?"}, {"body": "RESULT: DONE https://x/pull/1"}]
_fk = Fake(("issue view", 0, json.dumps({"comments": _cm})), ("pr list", 0, "[]"))
_st = r.status(1579, run=_fk)
assert _st["state"] == "done" and _posted == [("remote-1579", "QUESTION: pick A or B?")], (_st["state"], _posted)
OQ.post = _oq
print("ok #1579 dropped question")
# #1649 end to end: the real owner_q.post with the key already posted -> status() posts nothing to GitHub
_k = OQ.key_of("remote-1579", "QUESTION: pick A or B?"); _sv = (OQ._state,)
_ghcalls = []
OQ._state = lambda: {"posted": [_k]}; _og = OQ.GH; OQ.GH = lambda *a, **k: (_ghcalls.append(a), (0, "[]"))[1]
try:
    _st = r.status(1579, run=_fk)
finally: OQ._state = _sv[0]; OQ.GH = _og
assert _st["state"] == "done" and _ghcalls == [], (_st["state"], _ghcalls)
print("ok #1649 already posted: nothing posted")


# #2075 (trend #381): a REFUSED read (budget guard, rc != 0) is not an empty list: retried 3x with the guard's gap, then 'read refused', never 'no open PR'
class Seq:
    """lane/<n> list answers in order (rc, out); every other call answers an empty list."""
    def __init__(self, *firsts): self.firsts, self.calls = list(firsts), 0
    def __call__(self, cmd, env=None): return restfake.wrap(self._raw)(cmd)
    def _raw(self, cmd, env=None):
        line = " ".join(map(str, cmd))
        if "--head lane/" in line:
            self.calls += 1
            if self.firsts: return self.firsts.pop(0)
        return (0, "{}") if "issue view" in line or "pr view" in line else (0, "[]")
_sl = r._sleep; SLEPT = []; r._sleep = SLEPT.append
REFUSED = (1, "gh read refused by the budget guard")
GOT = (0, json.dumps([{"number": 2068, "headRefName": "lane/2051"}]))
f = Seq(REFUSED, GOT)
assert r.pr_where(2051, run=f)[:2] == (2068, "lane/2051") and SLEPT == [r.RETRY_GAP], SLEPT      # refused, then the answer: the PR
SLEPT.clear(); f = Seq(REFUSED, REFUSED, REFUSED, REFUSED, REFUSED, REFUSED)
try: r.pr_where(2051, run=f); raise AssertionError("3 refused reads must not say 'no open PR'")
except r.ReadRefused as e: assert "GitHub read refused" in str(e)
assert SLEPT == [r.RETRY_GAP] * 2, SLEPT                                                       # 3 tries, 15 s between
assert r.pr_where(2051, run=Seq()) == (None, None, None)                                      # a real empty list still says no PR
r._sleep = _sl
print("ok #2075 refused read")

# #381 (3rd round): the PR named by the RESULT line is read with `gh pr view`; a REFUSED view (rc != 0) is not 'that PR is absent': ReadRefused, not 'no open PR'
def _view_refused(cmd, env=None):
    line = " ".join(map(str, cmd))
    if "pr view" in line: return (1, "gh read refused by the budget guard")
    return (0, "{}") if "issue view" in line else (0, "[]")
try: r.find_pr_repo(2108, run=_view_refused, line="RESULT: DONE https://github.com/%s/pull/2113" % r.REPO); raise AssertionError("a refused pr view must not say 'no open PR'")
except r.ReadRefused: pass
print("ok #381 refused pr view")

# #4400 (PR #2146 note): a RESULT-line PR that truly does not exist (gh "no pull requests found", rc 1) is NOT a refused read: no ReadRefused, no retry loop
def _view_absent(cmd, env=None):
    line = " ".join(map(str, cmd))
    if "pulls/9999" in line or "pr view" in line: return (1, "gh: Not Found (HTTP 404)")    # the REST read of a PR that does not exist
    return (0, "{}") if "issue view" in line else (0, "[]")
assert r.find_pr_repo(2108, run=_view_absent, line="RESULT: DONE https://github.com/%s/pull/9999" % r.REPO)[0] is None
print("ok #4400 absent pr view is not refused")

# #2185: a refused read waits the stated 'retry in N s' (bounded), and two runner processes at once do not both fail on the shared slot
import budget as _B, tempfile as _tf
assert r.retry_in("GitHub budget guard: under 40% left (x), runner reads at most every 15 s, retry in 12 s") == 12
assert r.retry_in("no hint") == r.RETRY_GAP and r.retry_in("retry in 900 s") == 60 and r.retry_in("retry in 0 s") == 1
_sl = r._sleep; SLEPT = []; r._sleep = SLEPT.append
_g = lambda s: (1, f"GitHub budget guard: under 40% left (app:graphql-answer), runner reads at most every 15 s, retry in {s} s")
f = Seq(_g(7), GOT)
assert r.pr_where(2051, run=f)[:2] == (2068, "lane/2051") and SLEPT == [7], SLEPT                # waits the stated 7 s, not the flat 15
_B.RUNS = _P(_tf.mkdtemp()); _B.STATE = _B.RUNS / "gh_budget.json"
_B.observe("app", 1500, 5000, now=1000.0)                                                        # 30 % left: slow mode, one runner read per gap
_clock = [1000.0]
def _proc():                                                                                     # one runner process: reads only when the guard allows
    def run(cmd):
        ok, why = _B.allow("runner", "app", _clock[0])
        return (0, GOT[1]) if ok else (1, why)
    return run
r._sleep = lambda s: _clock.__setitem__(0, _clock[0] + s + 0.01)                                 # a process sleeps; the shared clock moves
res = [r.pr_where(2051, run=restfake.wrap(_proc()))[:2] for _ in range(3)]                                      # three processes starting in the same second
assert res == [(2068, "lane/2051")] * 3, res
r._sleep = _sl
print("ok #2185 retry-in wait, shared slot")

# #2570: a 60000-char prompt is capped (never refused as TOOLONG); the cap keeps the head, the newest part and the RESULT/VERDICT/QUESTION lines
_calls = []
_line_max = r.MAX_CMD_CHARS; r.MAX_CMD_CHARS = r.default_cmd_chars("nt")   # #5686: the #2570 cases are the Windows line limit, on any machine
_old = "".join(f"old comment {i} " + "x" * 190 + "\n" for i in range(400))
_big = "HEAD instructions\n" + _old + "QUESTION: keep me old\n" + "".join(f"new comment {i} " + "y" * 190 + "\n" for i in range(40)) + "LAST STEP post RESULT: DONE"
assert len(_big) > 60000
res = r.start(2354, _big, ".", run=lambda c, env=None: (_calls.append(c), (0, "Created cloud session https://claude.ai/code/session_x"))[1])
assert res.get("error", "") == "" and not res.get("toolong"), res
_task = next(a for c in _calls for a in c if isinstance(a, str) and "HEAD instructions" in a)
assert "\n" not in _task, len(_task)
assert "new comment 39" in _task and "LAST STEP" in _task and "QUESTION: keep me old" in _task and "old comment 200 " not in _task
assert re.search(r"\d+ (chars|lines) left out", _task) and _task.count("left out") == 1
_run = next(c for c in _calls if "run" in c)
assert r.MAX_CMD_CHARS == 8191 and len(" ".join(_run)) <= 8191, len(" ".join(_run))   # the WHOLE hc run line fits cmd.exe's limit
_calls.clear()                                                                      # a long cwd, a model and an effort leave less room for the prompt
r.start(2354, _big, "C:\\Users\\someone\\projects\\" + "deep\\" * 30, run=lambda c, env=None: (_calls.append(c), (0, "Created cloud session https://claude.ai/code/session_x"))[1], model="opus", effort="high")
_run = next(c for c in _calls if "run" in c)
assert len(__import__("subprocess").list2cmdline(_run)) <= 8191 and "LAST STEP" in _run[-1], len(__import__("subprocess").list2cmdline(_run))   # Windows-quoted line too
for _lim in (1000, 7000, 9000):                                                     # the cap fits ANY limit, marks budget included
    _many = "HEAD\n" + "".join(f"QUESTION: q{i} " + "z" * 280 + "\n" for i in range(100)) + "".join("t" * 100 + "\n" for i in range(300))
    assert len(r.cap_prompt(_many, _lim)) <= _lim, _lim
assert r.cap_prompt("short", 1000) == "short"
print("ok #2570 capped long prompt")

# #5686: off Windows the standing worker and reviewer prompts reach the session whole; Windows keeps 8191; a truly oversized one is still capped
assert r.default_cmd_chars("nt") == 8191 and r.default_cmd_chars("posix") == 60000
import runner as _R
_standing = {"worker": _R.remote_worker_prompt(5686, "pack"), "reviewer": _R.remote_review_prompt(5686, 1)}
assert all(len(p) > 7000 for p in _standing.values()), {k: len(p) for k, p in _standing.items()}   # real prompts, not stubs
_nums = iter(range(568600, 568700))                        # a fresh issue number per start: the #1259 start brake is per issue
def _sent(prompt, os_name):
    r.MAX_CMD_CHARS = r.default_cmd_chars(os_name); calls = []
    r.launch(next(_nums), prompt, ".", run=lambda c, env=None: (calls.append(c), (0, ""))[1], model="opus", effort="high")
    return next(c for c in calls if "run" in c)[-1]
for _who, _p in _standing.items():
    assert "left out" not in _sent(_p, "posix") and r.one_line(_p.replace('"', "'")) in _sent(_p, "posix"), _who
assert "left out" in _sent(_standing["worker"], "nt")
for _ch in ("x", "\u05d0", "\u2192"):                                                 # 1, 2, 3 bytes a char: Linux caps ONE argument at 131072 BYTES
    _cut = _sent("HEAD " + _ch * 200000 + " LAST STEP", "posix")
    assert len(_cut.encode()) < 131072 and "left out" in _cut and "HEAD" in _cut and "LAST STEP" in _cut, (_ch, len(_cut.encode()))
    if os.name != "nt": assert __import__("subprocess").run(["true", _cut]).returncode == 0, _ch      # the real kernel takes it
r.MAX_CMD_CHARS = _line_max
print("ok #5686 full prompts off Windows")

# ---------- #5785: cloud() reads the lanes side by side and never re-reads what a list gave ----------
import re as _re, threading as _th, time, ghcache as _G
_R5 = r.REPO; NOW5785 = calendar.timegm((2026, 11, 26, 12, 0, 0, 0, 0, 0))

def _ic(body, at): return {"user": {"login": "igalgerman"}, "body": body, "created_at": at}

class Rest:
    """Fake GitHub at the real request shape: only `gh api repos/<repo>/...` GETs; anything else is refused. Counts calls and calls in flight."""
    def __init__(self, issues=(), prs=(), comments=None, commits=None, branches=None, delay=0, fail=()):
        self.issues, self.prs, self.comments, self.commits, self.branches = issues, prs, comments or {}, commits or {}, branches or {}
        self.delay, self.fail, self.calls, self.seen = delay, fail, [], []
        self.live, self.peak, self.lock = 0, 0, _th.Lock()
    def __call__(self, cmd, env=None):
        c = [str(x) for x in cmd]
        with self.lock:
            self.calls.append(c); self.live += 1; self.peak = max(self.peak, self.live)
            self.seen.append((_G.tick_cap(), _G.quick_left(), _G.waiting_allowed()))
        try:
            if self.delay: time.sleep(self.delay)
            assert c[:2] == ["gh", "api"] and len(c) == 3 and c[2].startswith(f"repos/{_R5}/"), c
            _G._tick_count("gh")
            path = c[2][len(f"repos/{_R5}/"):]
            if any(path.startswith(f) for f in self.fail): return 1, "HTTP 502: Bad Gateway"
            if path.startswith("issues?"):
                lab = _re.search(r"labels=([\w-]+)", path)[1]
                return 0, json.dumps([{"number": i["n"], "title": i["title"], "created_at": i["at"], "state": "open", "labels": []} for i in self.issues if i["label"] == lab])
            if path.startswith("pulls?"):
                return 0, json.dumps([{"number": p["n"], "html_url": p["url"], "body": p.get("body", ""), "state": "closed" if p.get("merged") else "open",
                                       "merged_at": p.get("merged"), "head": {"ref": p["head"]}} for p in self.prs])
            if m := _re.fullmatch(r"issues/(\d+)/comments\?per_page=100&page=1", path): return 0, json.dumps(self.comments.get(int(m[1]), []))
            if m := _re.fullmatch(r"pulls/(\d+)/commits\?per_page=100&page=1", path):
                return 0, json.dumps([{"sha": "a", "commit": {"committer": {"date": d}, "message": "m"}} for d in self.commits.get(int(m[1]), [])])
            if m := _re.fullmatch(r"branches/lane/(\d+)", path):
                d = self.branches.get(int(m[1]))
                return (0, json.dumps({"commit": {"commit": {"committer": {"date": d}}}})) if d else (1, "HTTP 404: Not Found")
            raise AssertionError(f"a read the budget does not allow: {path}")
        finally:
            with self.lock: self.live -= 1

def _iss(n, label="cloud"): return {"n": n, "title": f"t{n}", "at": "2026-11-26T08:00:00Z", "label": label}
_PR = lambda n, head, **k: {"n": n, "head": head, "url": f"https://github.com/x/y/pull/{n}", **k}
_fx = dict(
    issues=[_iss(906), _iss(901), _iss(902), _iss(903), _iss(904), _iss(905)],
    prs=[_PR(11, "lane/901", merged="2026-11-26T11:00:00Z"), _PR(13, "lane/903"), _PR(16, "claude/github-issue-906-x", body="Fixes #906")],
    comments={901: [_ic("RESULT: DONE https://github.com/x/y/pull/11", "2026-11-26T11:00:00Z")],
              902: [_ic("QUESTION: a or b?", "2026-11-26T11:50:00Z")],
              903: [_ic("Runner: started (pack lane, remote)", "2026-11-26T11:00:00Z")],
              905: [_ic("working on it https://claude.ai/code/session_01ABC", "2026-11-26T11:55:00Z")]},
    commits={11: ["2026-11-26T10:00:00Z"], 13: ["2026-11-26T11:30:00Z"], 16: ["2026-11-26T11:59:00Z"]},
    branches={904: "2026-11-26T11:40:00Z", 905: "2026-11-26T11:45:00Z"})
for n in (901, 902, 903, 904, 906):
    (r.RUNS / str(n)).mkdir(parents=True, exist_ok=True)                      # 905 has no run dir: started by hand
(r.RUNS / "904" / "core_wait").write_text(str(os.getpid()))

def _row(n, state, last, line="", stale=False, pr="", session="", manual=False):
    return {"n": n, "title": f"t{n}", "state": state, "line": line, "last": last, "stale": stale,
            "pr": pr and f"https://github.com/x/y/pull/{pr}", "session": session, "manual": manual}
_want = [_row(901, "done", "2026-11-26T11:00:00Z", "RESULT: DONE https://github.com/x/y/pull/11", pr=11),
         _row(902, "question", "2026-11-26T11:50:00Z", "QUESTION: a or b?"),
         _row(903, "waiting review", "2026-11-26T11:30:00Z", pr=13),
         _row(904, r.WAIT_CORE, "2026-11-26T11:40:00Z"),
         _row(905, "working", "2026-11-26T11:55:00Z", session="https://claude.ai/code/session_01ABC", manual=True),
         _row(906, "working", "2026-11-26T11:59:00Z", pr=16)]
f = Rest(**_fx)
rows = r.cloud(run=f, now=NOW5785)
assert rows == _want and [list(x) for x in rows] == [list(x) for x in _want], rows

# side by side: more than one, never more than 4
f = Rest(**_fx, delay=0.05); assert r.cloud(run=f, now=NOW5785) == _want
assert 2 <= f.peak <= 4, f.peak

# call budget: 3 list reads, then per row one comments read and one more read (PR commits or the lane branch); no issue / PR re-read
_got = sorted(c[2].split(f"repos/{_R5}/", 1)[1].split("?")[0] for c in f.calls)
assert _got == sorted(["issues", "issues", "pulls"] + [f"issues/{n}/comments" for n in range(901, 907)]
                      + [f"pulls/{n}/commits" for n in (11, 13, 16)] + [f"branches/lane/{n}" for n in (902, 904, 905)]), _got

# a failed read touches only its own row
_s0 = r._sleep; r._sleep = lambda s: None
rows = r.cloud(run=Rest(**_fx, fail=("issues/902/comments", "pulls/13/commits")), now=NOW5785)
assert [x for x in rows if x["n"] not in (902, 903)] == [x for x in _want if x["n"] not in (902, 903)], rows
assert [x["n"] for x in rows] == [901, 902, 903, 904, 905, 906] and rows[1]["state"] == "working" and rows[2]["state"] == "working", rows

class _Slow(Rest):                                                            # a read that raises (a timeout outside a tick) is a failed read too
    def __call__(self, cmd, env=None):
        if "issues/902/comments" in str(cmd[-1]): raise __import__("subprocess").TimeoutExpired("gh", 600)
        return super().__call__(cmd, env)
rows = r.cloud(run=_Slow(**_fx), now=NOW5785)
assert [x["n"] for x in rows] == [901, 902, 903, 904, 905, 906] and rows[1]["state"] == "working" and rows[0] == _want[0], rows
r._sleep = _s0

# the caller's limits and counts hold in the worker threads
f = Rest(**_fx, delay=0.02); _counts = {}
_G._TICK.cap, _G._TICK.count = 7, _counts
try:
    with _G.quick(100), _G.no_wait(): r.cloud(run=f, now=NOW5785)
finally: _G._TICK.cap, _G._TICK.count = None, None
assert f.peak >= 2 and all(cap == 7 and left is not None and left <= 100 and not wait for cap, left, wait in f.seen), f.seen
assert _counts == {"gh": len(f.calls)}, (_counts, len(f.calls))
assert _G.tick_cap() is None and _G.quick_left() is None and _G.waiting_allowed()
# a gh timeout seen in a worker reaches the caller's tick (#365)
class _Down(Rest):
    def __call__(self, cmd, env=None):
        if "issues/902/comments" in str(cmd[-1]): _G._TICK.gh_down = True
        return super().__call__(cmd, env)
_G._TICK.gh_down = False; r.cloud(run=_Down(**_fx), now=NOW5785)
assert _G._TICK.gh_down is True; _G._TICK.gh_down = False
print("ok #5785 side by side")

# #5883: a PR whose head is not in the repo itself (or whose head repo is gone) is never an issue's PR. Real REST shape.
def _rest(num, ref, body, head_repo):
    return {"number": num, "title": "", "body": body, "state": "open", "draft": False, "merged_at": None, "created_at": "2026-12-01T00:00:00Z",
            "head": {"ref": ref, "sha": "s", "repo": None if head_repo is None else {"full_name": head_repo}}, "base": {"ref": "main", "repo": {"full_name": r.REPO}},
            "labels": [], "user": {"login": "someone"}}
def _api(*prs):
    def run(cmd, env=None):
        path = __import__("urllib.parse").parse.unquote(str(cmd[-1]))
        if "/pulls?" in path: return 0, json.dumps([p for p in prs if "head=" not in path or path.split("head=")[1].split("&")[0].endswith(":" + p["head"]["ref"]) and p["head"]["repo"] == {"full_name": r.REPO}])
        if "/comments" in path: return 0, "[]"
        if "/issues/" in path: return 0, json.dumps({"number": 7, "state": "open", "title": "", "labels": [], "user": {"login": ""}})
        return 0, ""
    return run
for _ref, _body in (("patch-1", f"Fixes {r.REPO}#7"), ("lane/7-2", ""), ("lane/7", "")):
    for _from in ("stranger/fork", None):
        assert r.find_pr(7, run=_api(_rest(90, _ref, _body, _from))) is None, (_ref, _from)
        assert r.open_prs(7, run=_api(_rest(90, _ref, _body, _from))) == [], (_ref, _from)
    assert r.find_pr(7, run=_api(_rest(91, _ref, _body, r.REPO)))["number"] == 91, _ref      # the repo's own PR still counts
    assert [p["number"] for p in r.open_prs(7, run=_api(_rest(91, _ref, _body, r.REPO)))] == [91], _ref
assert r.find_pr(7, run=_api(_rest(92, "lane/7-2", "", "stranger/fork"), _rest(91, "lane/7", "", r.REPO)))["number"] == 91
# ... and the one merge guard refuses it, in both repo paths
import runner as _R
_fork = json.dumps({"isDraft": False, "labels": [], "body": "", "files": [], "isCrossRepository": True})
_gh, _rr = _R.gh, _R.remote.rest
try:
    _R.gh = lambda *a, **k: (0, _fork); _R.remote.rest = lambda *a, **k: (0, _fork)
    for _rp in (None, "other/game"):
        assert "fork" in _R.merge_block(90, repo=_rp), _rp
finally: _R.gh, _R.remote.rest = _gh, _rr
assert _R.bulk_find_pr(7, {r.REPO: [{"number": 90, "headRefName": "lane/7", "body": "", "isCrossRepository": True}]}, []) is None
print("ok #5883 PR origin")
