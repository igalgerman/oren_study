# Unit test for canary.py (#330) with a fake gh and a fake clock: python tools/runner/test_canary.py
import sys, os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import testreg   # #5832: no added projects
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")   # tests never write to the live .runs
os.environ["OREN_TEST"] = "1"; os.environ["HYGIENE_CANARY"] = "off"   # #4343 row 12: this suite pins today's 6 h cadence = the flag `canary` off; the daily rule is in test_creator_fixes.py
import json, time
import repos; repos.GAME = ""   # #792: this suite is the one-repo mode (game_repo unset); two-repo cases: test_repos.py
import canary as C
assert C.GAP_MIN == 1440, "#4344 row 12: config canary_minutes = once a day"
C.GAP_MIN = 360   # this suite pins today's 6 h cadence (flag `canary` off); the daily rule is in test_creator_fixes.py

M = 60
T0 = time.mktime(time.strptime("2026-11-26 14:00", "%Y-%m-%d %H:%M"))

# ---------- pure: when a canary is due ----------
assert C.due({}, T0, 0) == "first run"
assert C.due({"started": T0 - 3600}, T0, 0) is None, "6 h not over, no tooling change"
assert C.due({"started": T0 - 6 * 3600}, T0, 0) == "every 6 h"
assert C.due({"started": T0 - 3600}, T0, T0 - 600, gap_min=60) == "tools/runner or tools/mods changed", "a merge into the tooling after the last start"
assert C.due({"started": T0 - 3600}, T0, T0 - 7200) is None, "the change was before the last canary"
assert C.due({"started": 0, "run": {"n": 5}}, T0, T0) is None, "never two canaries at once"
# #538: at most one canary per canary_minutes (default 60), whatever the reason
assert C.due({"started": T0 - 300 * M}, T0, T0 - 10 * M) is None, "a tooling change 30 min after the last canary waits"
assert C.due({"started": T0 - 361 * M}, T0, T0 - 10 * M) == "tools/runner or tools/mods changed"
assert C.due({"started": T0 - 30 * M}, T0, T0 - 10 * M, gap_min=20) == "tools/runner or tools/mods changed", "canary_minutes from config"
assert C.p0_waiting([{"number": 3, "labels": [{"name": "P0"}, {"name": "ready-for-agent"}]}]) == [3]
assert C.p0_waiting([{"number": 3, "labels": ["P0", "ready-for-agent", "in-progress"]}, {"number": 4, "labels": ["P0", "needs-orchestrator"]}]) == [], \
       "a P0 that runs, or waits for the orchestrator (not for a lane), does not hold the canary"

# ---------- pure: which steps are done ----------
I = lambda state="OPEN", *labels: {"state": state, "labels": [{"name": l} for l in labels]}
assert C.steps_done(I(), None, "") == set()
assert C.steps_done(I("OPEN", "in-progress"), None, "") == {"start"}
assert C.steps_done(I(), {"state": "OPEN"}, "") == {"start", "pr"}, "a PR means the worker started"
assert C.steps_done(I(), {"state": "OPEN"}, "VERDICT: PASS") == {"start", "pr", "review"}
assert C.steps_done(I(), {"state": "MERGED"}, "") == {"start", "pr", "review", "merge"}
assert C.steps_done(I("CLOSED"), {"state": "MERGED"}, "") == set(s for s, _ in C.STEPS)
assert "close" not in C.steps_done(I("CLOSED"), None, ""), "closed without a merged PR is not a green canary"

# ---------- pure: deadlines, each step's clock starts when the step before it was seen done ----------
run = {"n": 7, "opened": T0, "at": {}}
assert C.late(run, T0 + 9 * M) is None
assert C.late(run, T0 + 11 * M) == ("start", 10)
C.advance(run, {"start"}, T0 + 5 * M)
assert C.late(run, T0 + 34 * M) is None, "pr has 30 min from the start (T0+5)"
assert C.late(run, T0 + 36 * M) == ("pr", 30)
C.advance(run, {"start", "pr", "review", "merge"}, T0 + 40 * M)
assert run["at"]["pr"] == run["at"]["review"] == T0 + 40 * M, "steps seen together all get the same time"
assert run["at"]["start"] == T0 + 5 * M, "a step's first time is kept"
assert C.late(run, T0 + 59 * M) is None and C.late(run, T0 + 61 * M) == ("close", 20)
assert dict(C.STEPS) == {"start": 10, "pr": 30, "review": 20, "merge": 20, "close": 20}


# ---------- #4128: refused GitHub reads never make the 'start' step look broken ----------
_ref = lambda c, env=None: (1, "pr list, no answer (2247)")
_r = {"n": 9, "opened": T0, "at": {}, "alarmed": []}
_log = []
C._check(_ref, {"run": _r}, T0 + 25 * M, lambda t: _log.append(t), lambda m: _log.append(m), stopped=lambda: False)
assert _r["held"] == T0 + 25 * M and C.late(_r, T0 + 30 * M) is None and not _r["alarmed"], "issue read refused: the start clock waits, no alarm"
assert any("refused" in x for x in _log), "and it says GitHub reads were refused"
def _half(c, env=None):   # the issue reads fine, the PR list is refused
    if c[:3] == ["gh", "issue", "view"]: return 0, '{"state":"OPEN","labels":[{"name":"ready-for-agent"}]}'
    return 1, "pr list, no answer (2247)"
_r = {"n": 9, "opened": T0, "at": {}, "alarmed": []}
_log = []
C._check(_half, {"run": _r}, T0 + 25 * M, lambda t: _log.append(t), lambda m: _log.append(m), stopped=lambda: False)
assert _r["held"] == T0 + 25 * M and C.late(_r, T0 + 30 * M) is None and not _r["alarmed"], "PR list refused: the start clock waits, no alarm"
_r = {"n": 9, "opened": T0, "at": {}, "alarmed": []}
import restfake   # #4301: the RESULT-line issue read is REST now and must be answered (a refused one is a failed read, not 'no PR')
_ok = restfake.wrap(lambda c, env=None: (0, '{"state":"OPEN","labels":[{"name":"ready-for-agent"}],"comments":[]}') if c[:3] == ["gh", "issue", "view"] else (0, "[]"))
C._check(_ok, {"run": _r}, T0 + 25 * M, lambda t: None, lambda m: None, stopped=lambda: False)
assert "held" not in _r and C.late(_r, T0 + 25 * M) == ("start", 10), "reads answered and still no start: a real failure still alarms"

# ---------- fake GitHub ----------
import restfake
class GH:
    """Answers gh commands from a little world: the rolling canary issue, maybe its PR; records writes."""
    def __init__(self): self.issue, self.pr, self.verdict, self.calls, self.leftovers, self.p0, self.pr_at = None, None, "", [], [], [], "2099-01-01T00:00:00Z"
    def __call__(self, cmd, env=None): return restfake.wrap(self._raw)(cmd)      # #2438: remote.py reads by REST; restfake maps it back to the gh answers below
    def _raw(self, cmd, env=None):
        self.calls.append(cmd)
        line = " ".join(map(str, cmd))
        if cmd[:3] == ["gh", "label", "create"]: return 0, ""
        if cmd[:3] == ["gh", "issue", "list"] and "canary" in cmd:
            old = [{"number": n, "state": "OPEN", "title": f"Canary 2026-11-2{n % 10} 10:00"} for n in self.leftovers]
            roll = [{"number": 401, "state": self.issue["state"], "title": C.TITLE, "labels": self.issue["labels"]}] if self.issue else []
            return 0, json.dumps(old + roll)
        if cmd[:3] == ["gh", "issue", "list"] and "P0" in cmd: return 0, json.dumps(self.p0)
        if cmd[:3] == ["gh", "issue", "create"] and "P0" in cmd[cmd.index("--label") + 1]:
            self.p0.append({"number": 500 + len(self.p0), "title": cmd[cmd.index("--title") + 1]}); return 0, "https://github.com/x/y/issues/500\n"
        if cmd[:3] == ["gh", "issue", "create"]:
            assert self.issue is None, "the rolling canary issue is never created twice"
            self.issue = {"number": 401, "state": "OPEN", "labels": []}
            return 0, "https://github.com/igalgerman/oren_study/issues/401\n"
        if cmd[:3] == ["gh", "issue", "reopen"]: self.issue["state"] = "OPEN"; return 0, ""
        if cmd[:3] == ["gh", "issue", "edit"]:
            self.issue["labels"] = [{"name": l} for l in cmd[cmd.index("--add-label") + 1].split(",")]; return 0, ""
        if cmd[:3] == ["gh", "issue", "view"]:
            return 0, json.dumps({**self.issue, "comments": []})
        if cmd[:3] == ["gh", "pr", "list"]:
            if "--head" in cmd and self.pr and (cmd[cmd.index("--state") + 1] == "all" or self.pr == cmd[cmd.index("--state") + 1].upper()):
                return 0, json.dumps([{"number": 77, "headRefName": "lane/401", "state": self.pr, "createdAt": self.pr_at}])
            return 0, "[]"
        if cmd[:3] == ["gh", "pr", "view"]:
            return 0, json.dumps({"comments": [{"body": self.verdict}] if self.verdict else []})
        if cmd[:3] in (["gh", "issue", "close"], ["gh", "pr", "close"], ["gh", "issue", "comment"]): return 0, ""
        raise AssertionError("unexpected gh call: " + line)
    def writes(self, *head): return [c for c in self.calls if c[:len(head)] == list(head)]

said = []
def tick(gh, st, now, changed=0, side=None, stopped=False, frozen=False, span=None):
    """frozen: the runner is frozen now (the whole time since the last tick counts); span=(a, b): it was frozen from a to b (unfrozen since)."""
    fs = lambda a, b: (b - a) if frozen else (max(0, min(b, span[1]) - max(a, span[0])) if span else 0)
    return C.tick(run=gh, say=said.append, log=lambda m: None, now=now, st=st, changed=lambda: changed,
                  side=side or (lambda st, now: []), stopped=lambda: stopped, frozen=lambda: frozen, frozen_s=fs)

# a green canary: issue opened -> started -> PR -> review -> merge -> closed; panel 'flow ok HH:MM'
gh, st = GH(), {}
gh.pr_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(T0 + 15 * M))
tick(gh, st, T0)
c = gh.writes("gh", "issue", "create")[0]
assert c[c.index("--label") + 1] == "canary,express,P3,pack,ready-for-agent,creator:canary", c   # #450: its own express lane
body = c[c.index("--body") + 1]
assert "## Acceptance" in body and C.FILE in body and "Out of scope" in body, "the runner refuses an issue without Acceptance (#186)"
assert c[c.index("--title") + 1] == C.TITLE, "one rolling canary issue (#538)"
assert "only" in body and "Refs" not in body, body
assert st["run"]["n"] == 401 and st["started"] == T0
assert gh.writes("gh", "label", "create"), "the canary label is made once"
gh.issue["labels"] = [{"name": "in-progress"}]; tick(gh, st, T0 + 4 * M)
gh.pr = "OPEN"; tick(gh, st, T0 + 20 * M)
gh.verdict = "review...\nVERDICT: PASS"; tick(gh, st, T0 + 30 * M)
gh.pr = "MERGED"; tick(gh, st, T0 + 40 * M)
gh.issue["state"] = "CLOSED"; tick(gh, st, T0 + 45 * M)
assert said == [], said
assert st.get("run") is None and st["last_ok"] == T0 + 45 * M
assert C.line(st) == "flow ok 14:45", C.line(st)
assert not gh.writes("gh", "issue", "close") and not gh.writes("gh", "pr", "close"), "a green canary is closed by the flow itself"
saved = json.loads(C.STATE.read_text(encoding="utf-8"))
assert saved["text"] == "flow ok 14:45", "the panel/dashboard read .runs/canary.json text"
tick(gh, st, T0 + 3 * 3600)
assert st.get("run") is None, "the next canary waits 6 h"
# #538: the next run reuses the same issue: reopened, ready again, a comment for this run; no new issue
# #3866: the previous runs used the model start cap up and parked the issue (blocked + manual): a new run starts from a clean count
import starts as S
S._write(401, {"count": 6, "parked": T0, "stage": "replanned", "limit_why": "6 model starts (cap 6)"})
gh.issue["labels"] = [{"name": "blocked"}, {"name": "manual"}, {"name": "parked-final"}]
tick(gh, st, T0 + 6 * 3600 + M)
assert S.count(401) == 0 and not S.hit(401) and not S._read(401).get("stage"), ("the new run resets the start counter", S._read(401))
_rm = gh.writes("gh", "issue", "edit")[-1]
_rm = set(_rm[_rm.index("--remove-label") + 1].split(","))
assert {"blocked", "manual", "parked-final", "in-progress"} <= _rm, ("the new run leaves no blocked/manual hold", _rm)
for _i in range(6): S.take(401, "worker", lim=6)
try: S.take(401, "worker", lim=6); raise AssertionError("one run that really loops is still stopped by the cap")
except S.LimitHit: pass
S.reset(401)
assert len(gh.writes("gh", "issue", "create")) == 1, "no second canary issue"
assert gh.writes("gh", "issue", "reopen") and gh.writes("gh", "issue", "reopen")[0][3] == "401"
ed = gh.writes("gh", "issue", "edit")[-1]
assert "ready-for-agent" in ed[ed.index("--add-label") + 1] and "in-progress" in ed[ed.index("--remove-label") + 1], ed
assert "canary " + time.strftime("%Y-%m-%d %H:%M", time.localtime(T0 + 6 * 3600 + M)) in ed[ed.index("--body") + 1], "the new line to append"
cm = gh.writes("gh", "issue", "comment")[-1]
assert cm[3] == "401" and "Canary run" in cm[cm.index("--body") + 1], cm
assert st["run"]["n"] == 401 and st["run"]["opened"] == T0 + 6 * 3600 + M
# the last run's merged PR is not this run's: steps start again from nothing
gh.issue["labels"] = []
tick(gh, st, T0 + 6 * 3600 + 5 * M)
assert st["run"]["at"] == {}, st["run"]
gh.pr, gh.verdict, gh.pr_at = "OPEN", "", time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(T0 + 6 * 3600 + 8 * M))
tick(gh, st, T0 + 6 * 3600 + 10 * M)
assert set(st["run"]["at"]) == {"start", "pr"}, st["run"]

# #1162: a request while a canary still runs (state lost, e.g. a watchdog restart) is queued, not applied: no reset of the
# running issue, no 'start late'; when the running one is finished the queued one reopens the issue.
gh, st, said[:] = GH(), {}, []
tick(gh, st, T0)
gh.issue["labels"] = [{"name": "in-progress"}]
st2 = {}                                   # a second watchdog state that knows nothing of the run
n_edits = len(gh.writes("gh", "issue", "edit"))
tick(gh, st2, T0 + 7 * M)                  # 'first run' is due again for it
assert len(gh.writes("gh", "issue", "edit")) == n_edits, "a running canary issue is not reset by a second request"
assert not st2.get("run") and st2.get("queued"), st2
assert said == [], said
tick(gh, st2, T0 + 10 * M)
assert len(gh.writes("gh", "issue", "edit")) == n_edits and not st2.get("run"), "still queued while it runs"
gh.issue["state"], gh.issue["labels"] = "CLOSED", []      # the first run finished and closed the issue
tick(gh, st2, T0 + 14 * M)
assert gh.writes("gh", "issue", "reopen") and st2["run"]["n"] == 401 and not st2.get("queued"), "the queued request runs after it"
assert len(gh.writes("gh", "issue", "edit")) == n_edits + 1
assert said == [], said

# #538: two ticks 10 min apart (a tooling merge in between) -> one canary
gh, st, said[:] = GH(), {}, []
gh.pr_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(T0 + M))
tick(gh, st, T0)
gh.pr, gh.verdict, gh.issue["state"] = "MERGED", "VERDICT: PASS", "CLOSED"
tick(gh, st, T0 + 5 * M)
assert st.get("run") is None and st["last_ok"] == T0 + 5 * M, "green in 5 min"
tick(gh, st, T0 + 15 * M, changed=T0 + 10 * M)
assert len(gh.writes("gh", "issue", "create")) == 1 and not gh.writes("gh", "issue", "reopen"), "only one canary within the gap"
tick(gh, st, T0 + 361 * M, changed=T0 + 10 * M)
assert gh.writes("gh", "issue", "reopen"), "after the gap the tooling change starts the next one"
# never on a governor STOP, never while a P0 waits for a lane; it starts once they are gone
gh, st = GH(), {}
tick(gh, st, T0, stopped=True)
assert not gh.writes("gh", "issue", "create") and st.get("run") is None, "governor STOP: no canary"
gh.p0 = [{"number": 9, "title": "real P0", "labels": [{"name": "P0"}, {"name": "ready-for-agent"}]}]
C._own_slot = lambda: False          # #3432: only without its own slot a waiting P0 holds the canary back
tick(gh, st, T0 + 5 * M)
assert not gh.writes("gh", "issue", "create") and st.get("run") is None, "a P0 waits: no canary"
assert st["blocked"]["why"] == "P0 #9 waiting", st
gh.p0 = []
tick(gh, st, T0 + 10 * M)
assert gh.writes("gh", "issue", "create") and st["run"]["n"] == 401 and "blocked" not in st
C._own_slot = lambda: True

# a missed deadline: ONE alarm naming the step (to orchestrator + inspector), NEEDS-ATTENTION on the panel
gh, st, said[:] = GH(), {}, []
tick(gh, st, T0)
tick(gh, st, T0 + 12 * M)
assert len(said) == 1 and "'start'" in said[0] and "#401" in said[0] and "10 min" in said[0], said
assert C.line(st).startswith("NEEDS-ATTENTION: canary #401 step start late"), C.line(st)
tick(gh, st, T0 + 14 * M)
assert len(said) == 1, "the same step is not alarmed twice"
gh.issue["labels"] = [{"name": "in-progress"}]; gh.pr = "OPEN"; tick(gh, st, T0 + 16 * M)
assert C.line(st).startswith("NEEDS-ATTENTION"), "the attention line stays until the canary is green"
tick(gh, st, T0 + 16 * M + 21 * M)
assert len(said) == 2 and "'review'" in said[1], said
# still stuck GIVE_UP_H after it opened: the flow closes the canary PR and issue itself
tick(gh, st, T0 + C.GIVE_UP_H * 3600 + M)
assert gh.writes("gh", "pr", "close") and gh.writes("gh", "issue", "close")
assert st.get("run") is None and st["fail"]["step"] == "review"
assert "NEEDS-ATTENTION" in C.line(st) and "review" in C.line(st)
assert len(said) == 3 and "closed" in said[2], said
# owner 19:50 (#330): a red step also opens ONE P0 issue (searched first), so the alarm is not lost when no window is up
p0 = [c for c in gh.writes("gh", "issue", "create") if "P0" in c[c.index("--label") + 1]]
titles = [c[c.index("--title") + 1] for c in p0]
assert titles == ["Canary: step 'start' of the flow is broken", "Canary: step 'review' of the flow is broken"], titles
assert all(c[c.index("--label") + 1] == "P0,needs-orchestrator,creator:canary" for c in p0), p0
assert "#401" in p0[0][p0[0].index("--body") + 1]
# an open P0 for the same step already exists: none is created
gh, st, said[:] = GH(), {}, []
gh.p0 = [{"number": 499, "title": "Canary: step 'start' of the flow is broken"}]
tick(gh, st, T0); tick(gh, st, T0 + 12 * M)
assert len(said) == 1 and len(gh.p0) == 1, gh.p0

# #450: all normal lanes busy -> the canary (express) still starts in the express lane, ahead of queued work; no false alarm
import runner as R
busy = [{"number": k, "labels": ["in-progress", "pack"], "createdAt": "2026-11-26T10:00:00Z"} for k in range(1, 9)]
queued = [{"number": 20, "labels": ["ready-for-agent", "pack", "P0"], "createdAt": "2026-11-26T09:00:00Z", "body": "## Acceptance\n- x"}]
can = {"number": 401, "labels": "canary,express,P3,pack,ready-for-agent".split(","), "createdAt": "2026-11-26T14:00:00Z", "body": C.issue_body("x")}
ch = R.select(busy + queued + [can], 8, 1, 2)
assert [i["number"] for i in ch] == [401], ch
assert [(i["number"], w) for i, w in R.assign_where(ch, 0, 8, 0, 8)] == [(401, "remote")], "all lanes busy: the express slot"
assert [i["number"] for i in R.select(queued + [can], 8, 1, 2)] == [20, 401], "#5720: only a show stopper (P0) is ordered ahead of it"
# #1261: with the config break-glass rule (only P0 express gets the extra lane) the canary keeps its own lane, also at 0 lanes
assert [i["number"] for i in R.select(busy + [can], 8, 1, 4, 0, R.BREAK_GLASS)] == [401], "canary: extra lane under break-glass"
assert [i["number"] for i in R.select([can], 0, 1, 4, 0, R.BREAK_GLASS)] == [401], "canary: starts at 0 lanes"
assert R.stop_filter([can], {"stop": True, "pct": 95}, R.BREAK_GLASS) == []
# the canary never runs while the governor says STOP (an owner 'express' still does, #269)
assert R.stop_filter([can], {"stop": True, "pct": 95}) == []
assert R.stop_filter([{"number": 9, "labels": ["express", "P0"]}], {"stop": True, "pct": 95}) != []
assert R.stop_filter([can], {"stop": False, "pct": 50}) == [can]
# ... and its 'start' clock waits while STOP holds it: no false 'start missed deadline'
gh, st, said[:] = GH(), {}, []
tick(gh, st, T0)
tick(gh, st, T0 + 5 * M, stopped=True); tick(gh, st, T0 + 30 * M, stopped=True)
tick(gh, st, T0 + 38 * M)
assert said == [], said
tick(gh, st, T0 + 41 * M)
assert len(said) == 1 and "'start'" in said[0], "10 min after the stop ended it is late again"

# #1288: a frozen runner = the canary posts no run and raises no alarm; its timers do not count frozen time
gh, st, said[:] = GH(), {}, []
tick(gh, st, T0)                                     # run opened
gh.issue["labels"] = [{"name": "in-progress"}]; tick(gh, st, T0 + 2 * M)
for m in range(3, 8 * 60, 3):                        # frozen for 8 h, the watchdog still ticking (frozen=True)
    tick(gh, st, T0 + m * M, frozen=True)
assert said == [] and not gh.writes("gh", "issue", "edit")[1:] and len(gh.writes("gh", "issue", "create")) == 1, "frozen: no alarm, no P0, no new run"
assert not [c for c in gh.writes("gh", "issue", "create") if "P0" in c[c.index("--label") + 1]]
tick(gh, st, T0 + 8 * 60 * M + M)                    # unfrozen: the 'pr' deadline (30 min from start) restarts here, no alarm
assert said == [], said
tick(gh, st, T0 + 8 * 60 * M + 20 * M)
assert said == [], "the 30 min 'pr' clock restarted at unfreeze"
tick(gh, st, T0 + 8 * 60 * M + 35 * M)
assert len(said) == 1 and "'pr'" in said[0], said   # a real late step still alarms after the freeze

# #1288: no run is posted while frozen, even when one is due
gh, st, said[:] = GH(), {}, []
tick(gh, st, T0, frozen=True)
assert not gh.writes("gh", "issue", "create") and st.get("run") is None, "frozen: no canary opens"
tick(gh, st, T0 + M)
assert gh.writes("gh", "issue", "create") and st["run"]["n"] == 401

# #1288: the watchdog skips canary_tick while frozen (no ticks at all): the gap is not counted either ('stuck at start for 3 h')
gh, st, said[:] = GH(), {}, []
tick(gh, st, T0)
tick(gh, st, T0 + M)
tick(gh, st, T0 + 5 * 3600, span=(T0 + M, T0 + 5 * 3600 - M))   # frozen ~5 h with no tick, then the first one after unfreeze
assert said == [] and st["run"] is not None and not gh.writes("gh", "issue", "close"), "not given up, no alarm"
assert not [c for c in gh.writes("gh", "issue", "create") if "P0" in c[c.index("--label") + 1]]
tick(gh, st, T0 + 5 * 3600 + 11 * M)
assert len(said) == 1 and "'start'" in said[0], "the clocks run again after the gap"
# a canary left open when the freeze began: started 08:27, frozen, unfrozen 3 h+ later: the 3 h give-up restarts too
gh, st, said[:] = GH(), {}, []
tick(gh, st, T0); gh.issue["labels"] = [{"name": "in-progress"}]; gh.pr = "OPEN"; tick(gh, st, T0 + M)
tick(gh, st, T0 + 4 * 3600, span=(T0 + 2 * M, T0 + 4 * 3600 - M))
tick(gh, st, T0 + 4 * 3600 + 2 * M)
assert not gh.writes("gh", "pr", "close") and st["run"] is not None and said == [], (said, st.get("run"))

# #1296/#1304: a PR of the previous run that is still open when the next run would open: the run waits (queued), no false 'pr' alarm
gh, st, said[:] = GH(), {}, []
gh.issue = {"number": 401, "state": "OPEN", "labels": []}
gh.pr, gh.pr_at = "OPEN", time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(T0 - M))
tick(gh, st, T0)
assert not gh.writes("gh", "issue", "reopen") and not gh.writes("gh", "issue", "edit") and st.get("run") is None and st.get("queued"), "open PR in flight: queued"
gh.pr = "MERGED"
tick(gh, st, T0 + 3 * M)
assert gh.writes("gh", "issue", "edit") and st["run"]["n"] == 401 and not st.get("queued"), "opens when the PR is gone"

# leftover canary issues (state lost, watchdog restart) are closed before a new canary opens
gh, st, said[:] = GH(), {}, []
gh.leftovers = [390, 395]
tick(gh, st, T0)
closed = [c[3] for c in gh.writes("gh", "issue", "close")]
assert closed == ["390", "395"], closed
# ... but never the rolling one
gh2, st2 = GH(), {}
gh2.issue = {"number": 401, "state": "OPEN", "labels": []}
tick(gh2, st2, T0)
assert not gh2.writes("gh", "issue", "close") and st2["run"]["n"] == 401

# a GitHub error: nothing is opened, retried next tick
class Down(GH):
    def __call__(self, cmd, env=None): self.calls.append(cmd); return 1, "HTTP 502"
d, st = Down(), {}
tick(d, st, T0)
assert st.get("run") is None and st.get("started") is None

# ---------- side paths (read-only) ----------
assert C.budget_problems({"rate": {"graphql": [4000, 5000], "core": [900, 5000]}}) == ["GitHub budget core 18% < 20%"]
assert C.budget_problems({"rate": {"graphql": [4000, 5000]}, "rate_owner": {"graphql": [100, 5000]}}) == ["GitHub budget owner graphql 2% < 20%"]
assert C.budget_problems({}) == [] and C.budget_problems(None) == []
assert C.desks_problems('cloud desks: inbox ok · ask ok') == []
assert C.desks_problems('cloud desks: inbox ok · ask down') == ["cloud desks: inbox ok · ask down"]
assert C.desks_problems(None) == ["cloud desks: no status (.runs/desks.json)"]

# #875: no daily question-popup check any more (the PC question page is gone): a canary state that still holds its old fields drops them
assert not hasattr(C, "popup_check") and not hasattr(C, "POPUP_EVERY_S")

# side checks: hourly, problems on the NEEDS-ATTENTION line, each told once until it is fixed
st, said[:] = {"last_ok": T0, "popup_at": 1, "popup_err": "old"}, []
probs = C.side_tick(st, T0, say=said.append, log=lambda m: None, cache=lambda: {"rate": {"core": [100, 5000]}},
                    desks=lambda: "cloud desks: inbox ok · ask ok")
assert probs == ["GitHub budget core 2% < 20%"] and "popup_err" not in st and "popup_at" not in st, (probs, st)
assert len(said) == 1 and "GitHub budget" in said[0]
assert C.line(st) == "NEEDS-ATTENTION: GitHub budget core 2% < 20% · flow ok 14:00", C.line(st)
C.side_tick(st, T0 + 30 * M, say=said.append, log=lambda m: None, cache=lambda: {}, desks=lambda: "x")
assert st["side"] == ["GitHub budget core 2% < 20%"], "not again within the hour"
C.side_tick(st, T0 + 61 * M, say=said.append, log=lambda m: None, cache=lambda: {"rate": {"core": [100, 5000]}},
            desks=lambda: "cloud desks: inbox ok · ask ok")
assert len(said) == 1, "an unchanged problem is not told again"
C.side_tick(st, T0 + 25 * 3600, say=said.append, log=lambda m: None, cache=lambda: {}, desks=lambda: "cloud desks: inbox ok · ask down")
assert st["side"] == ["cloud desks: inbox ok · ask down"] and len(said) == 2, (st, said)
assert C.line(st) == "NEEDS-ATTENTION: cloud desks: inbox ok · ask down · flow ok 14:00"

# #5507: a reused canary issue carries no resume files of the run before: it starts at the first step, never at merge
gh, st, said[:] = GH(), {}, []
gh.issue = {"number": 401, "state": "CLOSED", "labels": []}
C.R.set_resume(401, "merge", "VERDICT: PASS", "abc1234")
tick(gh, st, T0)
assert st["run"]["n"] == 401, st
assert (C.R.take_resume(401), C.R.take_resume_sha(401), C.R.take_resume_verdict(401)) == ("", "", ""), "the new run starts from the start"

# #5666: the failed worker attempts of earlier runs (loops rule 11) never refuse a new run; counted only from the run's opening
import loops as L, stats as ST
assert ST.LOG.parent == C.R.RUNS, "the test reads the log mark_decided writes"
os.environ["HYGIENE_GROOM"] = "on"   # rule 11 refuses a pick only with the groomer on
def block(n, ts):
    L._append(C.R.RUNS / "stats.jsonl", {"ts": int(ts), "issue": n, "event": "blocked", "why": "stuck"}); L._EV["sig"] = None
def old_fails(*issues):
    ST.LOG.unlink(missing_ok=True)
    for n in issues:
        for k in (3, 2, 1): block(n, T0 - k * 3600)
    assert all(L.retry_stopped(n) for n in issues), "3 failed attempts refuse the pick"
def rolling(state="CLOSED"):
    g = GH(); g.issue = {"number": 401, "state": state, "labels": []}; return g
old_fails(401, 402)
gh, st = rolling(), {}
tick(gh, st, T0)
assert st["run"]["n"] == 401 and L.failed_attempts(None, 401) == 0 and not L.retry_stopped(401), ("a new run starts from 0 failed attempts", L.failed_attempts(None, 401))
last = [e for e in map(json.loads, ST.LOG.read_text(encoding="utf-8").splitlines()) if e.get("issue") == 401][-1]
assert last["event"] == "unblocked", ("the restart is logged as unblocked, not groomed", last)
assert L.failed_attempts(None, 402) == 3 and L.retry_stopped(402), "no other task's count changes"
for k in (1, 2, 3): block(401, T0 + k * M)
assert L.failed_attempts(None, 401) == 3 and L.retry_stopped(401), "failures inside one run still count"
# only when a run really starts: queued behind a running one or an open PR, or a failed issue edit, leaves the count
for label, pr in ((["in-progress"], None), ([], "OPEN")):
    old_fails(401)
    gh, st = rolling("OPEN"), {}
    gh.issue["labels"] = [{"name": l} for l in label]; gh.pr, gh.pr_at = pr, time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(T0 - M))
    tick(gh, st, T0)
    assert st.get("queued") and not st.get("run") and L.failed_attempts(None, 401) == 3, ("a queued request leaves the count", label, pr)
class EditFails(GH):
    def _raw(self, cmd, env=None):
        return (1, "HTTP 502") if cmd[:3] == ["gh", "issue", "edit"] else super()._raw(cmd, env)
old_fails(401)
gh, st = EditFails(), {}
gh.issue = {"number": 401, "state": "CLOSED", "labels": []}
tick(gh, st, T0)
assert not st.get("run") and L.failed_attempts(None, 401) == 3, "a failed issue edit leaves the count"
del os.environ["HYGIENE_GROOM"]

# #989: a reopened canary with no 'Runner: started' yet has the old run's RESULT line in its comments; that old merged PR is not this run's
import remote as _R
def _old_run(cmd):
    if cmd[:3] == ["gh", "pr", "list"] and "--head" in cmd: return 0, "[]"
    if cmd[:3] == ["gh", "issue", "view"]:
        return 0, json.dumps({"comments": [{"body": "RESULT: DONE https://github.com/" + _R.REPO + "/pull/801", "user": {"login": "igalgerman"}, "author": {"login": "igalgerman"}}]})
    if cmd[:3] == ["gh", "pr", "view"]: return 0, json.dumps({"number": 801, "state": "MERGED", "createdAt": "2026-11-28T12:02:21Z"})
    if cmd[:3] == ["gh", "pr", "list"]: return 0, "[]"
    raise AssertionError(cmd)
assert _R.find_pr(653, restfake.wrap(_old_run), state="all", fields="number,state", since="2026-11-28T13:03:00Z") is None, "an earlier run's RESULT PR counted as this run's"
assert _R.find_pr(653, restfake.wrap(_old_run), state="all", fields="number,state", since="2026-11-28T12:00:00Z")["number"] == 801

# #3432: P0 issues waiting for a lane must NOT block the canary: it has its own slot (canary_slot, #910). A real block is recorded in st["blocked"].
_p0_issues = json.dumps([{"number": 9, "title": "x", "labels": [{"name": "P0"}, {"name": "ready-for-agent"}]}])
def _gh_p0(cmd): return 0, _p0_issues
assert C._blocked(_gh_p0, lambda: False, own_slot=True) == "", "own canary slot: a waiting P0 does not block"
assert C._blocked(_gh_p0, lambda: False, own_slot=False) == "P0 #9 waiting", "no own slot: the old rule"
assert C._blocked(_gh_p0, lambda: True, own_slot=True) == "governor STOP"
_st = {"run": None, "started": T0 - 7 * 3600, "loaded": True}
_opened = []
C._open = lambda run, st, now, why, log: _opened.append(why) or True
C.tick(run=_gh_p0, say=lambda t: None, log=lambda m: None, now=T0, st=_st, changed=lambda: 0, side=lambda st, now: [], stopped=lambda: False, frozen=lambda: False, frozen_s=lambda a, b: 0)
assert _opened == ["every 6 h"] and not _st.get("blocked"), (_opened, _st.get("blocked"))
_st2 = {"run": None, "started": T0 - 7 * 3600, "loaded": True}
C.tick(run=_gh_p0, say=lambda t: None, log=lambda m: None, now=T0, st=_st2, changed=lambda: 0, side=lambda st, now: [], stopped=lambda: True, frozen=lambda: False, frozen_s=lambda a, b: 0)
assert _st2["blocked"]["why"] == "governor STOP" and _st2["blocked"]["at"] == T0, _st2.get("blocked")
# #4576: cadence_h() is the one definition due() and health Q7 use
_on, _gap = C.HF.on, C.GAP_MIN
C.HF.on = lambda *a, **k: True; C.GAP_MIN = 360; assert C.cadence_h() == 24, "flag on: daily, whatever the 6 h gap"
C.HF.on = lambda *a, **k: False; assert C.cadence_h() == C.EVERY_H == 6 and C.cadence_h(1440) == 24
C.HF.on, C.GAP_MIN = _on, _gap
print("canary ok")
