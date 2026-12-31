"""#5061: the runner's side of the provider router, with fakes: a provider blocked on purpose and the task moves; nothing fits = one alarm and a wait; off = the old way."""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import copy, sys, tomllib, types
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import codex_task, providers as P, provider_run as X

fails = []
def check(ok, what):
    if not ok: fails.append(what); print("FAIL:", what)

C = tomllib.loads((HERE / "config.toml").read_text(encoding="utf-8"))
ON = copy.deepcopy(C); ON["role_routing"] = {r: "router" for r in P.ROLES}
NOW = 1_800_000_000.0
USE = {"claude": {"pct": 30, "reset": NOW + 3.5 * 86400}, "codex": {"pct": 0, "reset": NOW + 3.5 * 86400}}
OPUS = ["pack", "model:opus", "effort:medium"]
def tmp(): return Path(tempfile.mkdtemp())

# how a Codex run ended
for rc, out, want in ((0, "x\nRESULT: DONE https://g/pull/7", "ok"), (1, "RESULT: LIMIT stopped: the plan week reached 80%", "limit"), (1, "RESULT: FAILED the Codex plan week is at 76% (no new task from 75%): refused", "limit"),
                      (1, "RESULT: FAILED another Codex run is going: one at a time", "busy"), (1, "RESULT: FAILED the Codex user check fails: codex login", "login"), (None, "", "timeout"), (1, "Traceback", "error"),
                      (1, "RESULT: FAILED codex exit 1: stream disconnected", "outage"), (1, "RESULT: FAILED the Codex user check fails: a run starts with its sandbox on", "error"),
                      (1, "RESULT: FAILED Codex reported DONE but changed nothing", "task"), (1, "QUESTION: which login?", "task"), (1, "RESULT: DONE x", "task"),
                      (1, f"unfinished\nRESULT: FAILED {codex_task.NO_HOST}", "error"), (1, "RESULT: FAILED the Codex user check fails: code mode host", "error")):      # #5997: blocks the provider
    check(X.kind_of(rc, out)[0] == want, f"{out[-60:]!r} -> {X.kind_of(rc, out)[0]}, want {want}")

def go(answer, labels=OPUS, runs=None, **k):
    r, said, off, tried = runs or tmp(), [], [], []
    def run(n, e, c): tried.append(e["model"]); return answer
    got = X.worker(7, labels, ON, said.append, None, off.append, r, lambda: NOW, {"codex": run}, USE, **k)
    return got, r, said, off, tried

got, r, said, off, tried = go((0, "RESULT: DONE https://g/pull/7"))
check(got == {"done": "https://g/pull/7"} and P.record(7, r)["implementer"]["provider"] == "codex" and not said and not off, f"Codex did it: {got}")
for out in ("RESULT: LIMIT x", "RESULT: FAILED the Codex user check fails: codex login", "RESULT: FAILED codex exit 1: overloaded", "Traceback", "RESULT: FAILED Codex reported FAILED"):      # #6755: "changed nothing" no more: it goes to a decision (below)
    got, r, said, off, tried = go((1, out))
    check(got.get("claude", {}).get("model") == "sonnet" and tried == ["sol"] and off == [7] and not said, f"{out}: moved to Claude, the hand mark taken off, one Codex try, no alarm: {got}")
    check(P.record(7, r)["implementer"]["provider"] == "claude" and bool(P.view(ON, r, NOW, USE)["move"]) == ("reported" not in out), f"{out}: the record and the panel line (a task's own failure is no provider block)")
r = tmp(); P.note_block("claude", "online", "outage", "x", r, NOW)
got, r, said, off, tried = go((1, "RESULT: LIMIT x"), runs=r)
check("wait" in got and len(said) == 1 and "#7" in said[0], f"nothing fits: wait + one alarm: {got} {said}")
got2 = X.worker(8, OPUS, ON, said.append, None, None, r, lambda: NOW, {"codex": None}, USE)
check("wait" in got2 and len(said) == 1, "the next task: no second alarm")
r = tmp(); P.note_block("claude", "online", "outage", "x", r, NOW)
got, r, said, *_ = go((1, "RESULT: FAILED another Codex run is going: one at a time"), runs=r)
check("wait" in got and not said and {x["name"]: x["state"] for x in P.view(ON, r, NOW, USE)["rows"]}["codex"] == "working", "busy with another task is no alarm and no block on the panel")

# #6177: the owner put the worker step on Codex: Claude's pick moves to its one slot, Claude takes the next one
def _6177(value, *labels):
    c, r, two = {**ON, "role_routing": {**ON["role_routing"], "worker": value}}, tmp(), [{"number": n, "labels": ["ready-for-agent", *OPUS, *labels], "title": "t"} for n in (5, 6)]
    first = lambda issues, g: [(i, "remote") for i in issues if "ready-for-agent" in i["labels"] and "in-progress" not in i["labels"]][:1]
    got = X.pass_pick(two, first(two, {}), {"stop": False, "week_pct": 30, "lanes": 1}, "", c, first, r, NOW, USE)
    return [i["number"] for i, _ in got], sorted(X.extras(r))
check(_6177("codex") == ([6, 5], [5]) and _6177("codex:sol:high") == ([6, 5], [5]), f"worker = codex: Codex has the first task, Claude the next: {_6177('codex')}")
check(_6177("router") == ([5, 6], [6]), f"worker = router: as before, Claude's pick stays: {_6177('router')}")
check(_6177("codex", "provider:claude")[0][0] == 5, "a task that is for Claude stays with Claude")
check("P.routed(" in (HERE / "codex_task.py").read_text(encoding="utf-8").split("self.standing =")[1].split("\n")[0], "a start by the row codex is a standing start too")

# the pass, off and with Claude stopped (#5061)
def iss(n, *l): return {"number": n, "author": {"login": "igalgerman"}, "labels": ["ready-for-agent", *(l or OPUS)], "title": "t", "body": "## Acceptance\n1. it works", "createdAt": f"2026-01-01T00:00:{n:02d}Z"}
I = [iss(5)]
asked = []
def one(issues, g): asked.append(g); return [(i, "remote") for i in issues if "ready-for-agent" in i["labels"] and "in-progress" not in i["labels"]][:1]
def nums(pairs): return [i["number"] for i, _ in pairs]
ok = {"stop": False, "week_pct": 30, "lanes": 2}
r = tmp()
check(X.pass_pick(I, [], {**ok, "stop": True}, "", C, one, r, NOW, USE) == [] and not asked and not P.state(r) and not X.extras(r), "off: the old way, nothing written")
for gv, paused in (({**ok, "stop": True}, ""), ({**ok, "week_pct": 99}, ""), ({**ok, "limit_hit": True}, ""), ({**ok, "lanes": 0}, ""), (ok, "cloud paused")):
    r = tmp()
    check(X.pass_pick(I, [], gv, paused, ON, one, r, NOW, USE) == [(I[0], "remote")] and asked[-1]["lanes"] == 1 and not asked[-1]["stop"] and X.is_extra(5, r), f"Claude stopped ({gv}, {paused}): one task goes to Codex")
check(X.worker(5, OPUS, ON, None, None, None, r, lambda: NOW, {"codex": lambda *a: (1, "RESULT: LIMIT x")}, USE, only="extra").get("wait"), "and Claude is not started past its own stop")
X.end_extra(5, r)
check(X.pass_pick(I, [], {**ok, "stop": True}, "", ON, one, r, NOW, USE) == [], "Codex blocked too: nothing starts")
X.pass_pick(I, [], ok, "", ON, one, r, NOW, USE); check("claude/online" not in P.state(r)["blocks"], "Claude may start again: its block goes")

# #5098 Codex only adds: the runner's real pass choice, one Claude lane allowed, Codex far behind its pace
import runner as REAL, lane_count
REAL.RUNS = tmp(); REAL.CANARY_SLOT = 0
def real(issues, g): return REAL.pass_choice(issues, 0, g["lanes"], g, 0, lambda n: False, where=lambda n: "remote", off=lambda n: False)
LOW = {"claude": {"pct": 90, "reset": NOW + 3.5 * 86400}, "codex": {"pct": 0, "reset": NOW + 3.5 * 86400}}
one_lane = {**ok, "lanes": 1, "pct": 10}
check(P.pick(ON, "worker", OPUS, {}, LOW, NOW)["provider"] == "codex", "the pace alone would choose Codex")
def one_pass(issues, r, gv=one_lane, usage=LOW): return X.pass_pick(issues, real(issues, gv), gv, "", ON, real, r, NOW, usage)
r = tmp(); got = one_pass([iss(1), iss(2), iss(3)], r)
check(nums(got) == [1, 2] and list(X.extras(r)) == [2], f"one lane: the first task is Claude's, ONE more is the extra one: {nums(got)}")
check(nums(one_pass([iss(1)], tmp())) == [1] and not X.extras(REAL.RUNS), "one ready task and a free Claude lane: it is Claude's, nothing for Codex")
run2 = {**iss(2), "labels": iss(2)["labels"] + ["hand"]}      # the extra run goes: no lane count sees it, so Claude's lane stays free
check(lane_count.working([run2]) == [] and lane_count.hand_started([run2]) == [], "an extra run is no lane")
check(nums(one_pass([run2, iss(3), iss(4)], r)) == [3], "while Codex works the Claude lane still starts its own task, and no second extra run")
busy = {**iss(1), "labels": iss(1)["labels"] + ["in-progress"]}
check(nums(one_pass([busy, iss(3)], tmp())) == [3], "the Claude lane is busy: the extra slot still takes one")
check(nums(one_pass([busy, iss(3)], tmp(), usage={**LOW, "codex": {"pct": 75}})) == [], "Codex at its stop line (75%): nothing extra")
check(nums(one_pass([busy, iss(3, "core", "model:opus")], tmp())) == [], "no core task while Claude may start")
check(nums(one_pass([busy, {**iss(3), "body": iss(3)["body"] + "\nBlocked by: #4"}, iss(4, "core", "model:opus")], tmp())) == [], "a task behind an open blocker waits, also when the blocker is not for Codex")
got = one_pass([iss(1), iss(2, *OPUS, "provider:codex")], r2 := tmp()); check(nums(got) == [1, 2], f"the owner's provider:codex task: {nums(got)}")
got = one_pass([iss(1, *OPUS, "provider:codex"), iss(2)], r2 := tmp()); check(nums(got) == [2, 1] and list(X.extras(r2)) == [1], f"#5113: a provider:codex task that Claude's lane would take goes to the extra slot and the freed lane gets the next one: {nums(got)}")
X.end_extra(3, r3 := tmp(), NOW + 60); check(nums(one_pass([busy, iss(3)], r3)) == [], "a task Codex could not do stays Claude's for a while")
X.begin_extra(1, r3); check(nums(one_pass([iss(1)], r3)) == [1] and not X.is_extra(1, r3), "a normal pick is never an extra run")

# the executor gets no `hand` task another provider works on (task_trigger)
r = tmp(); X.begin_extra(1, r); P.note_record(2, "worker", {"provider": "codex", "mode": "local", "model": "sol", "effort": "low"}, r); P.note_record(3, "worker", {"provider": "claude", "mode": "online", "model": "opus", "effort": "high"}, r)
check([X.has_it(n, r) for n in (1, 2, 3, 4)] == [True, True, False, False], "an extra run, or a PR another provider opened")
import task_trigger as TT
hands = [{**iss(n), "labels": ["ready-for-agent", "hand"], "state": "OPEN"} for n in (1, 2, 3)]
check((TT.hand_pick(hands, {}, NOW, TT.taken(hands, r)) or [0])[0] == 3, "the executor gets only the hand task nobody has")

import inspect, runner as _runner; check('tier=__import__("providers").need_of(issue["labels"], CFG)[0]' in inspect.getsource(_runner), "#6188: the runner's own start line carries the tier")
# the hooks, on a fake runner
def fake(cfg, **k):
    f = types.SimpleNamespace(CFG=cfg, RUNS=tmp(), stats=[], stat=lambda n, lane, ev, **k: f.stats.append((n, ev, k)), said=[], labels=[], refusals=[], now=lambda: "now", log_line=lambda t: f.said.append(t), log_to=lambda *a: None, tell_orchestrator=lambda t: f.said.append(t),
                              lane_of=lambda l: "review" if "review" in l else "pack", fast_ok=lambda l: False, pending_answer=lambda n: False, find_pr=lambda n: None, lane_fix_state=lambda i: ((), None),
                              set_labels=lambda n, add=(), remove=(): f.labels.append((n, tuple(add), tuple(remove))), record_refusal=lambda n, e: f.refusals.append(n), blip_until=lambda e: None, smart_start=lambda m: m, issue_by_number=lambda n: {"body": ""})
    f.__dict__.update(k); return f
issue = {"number": 9, "labels": OPUS}
real_usage, P.usage_now = P.usage_now, lambda *a, **k: {"claude": {"pct": 30}, "codex": {"pct": 0}}
real_run = dict(X.RUN)
def boom(*a): raise AssertionError("not called")
X.RUN["codex"] = boom
f = fake(C); check(X.hook(f, issue, "opus", "medium", False, None) == {} and not f.labels and P.record(9, f.RUNS)["implementer"]["model"] == "opus", "off: the runner goes on, the record is written")
for k, lab in (({"find_pr": lambda n: 5}, OPUS), ({"pending_answer": lambda n: True}, OPUS), ({"fast_ok": lambda l: True}, OPUS), ({}, ["review", *OPUS]), ({}, ["model:fable"])):
    f = fake(ON, **k); check(X.hook(f, {"number": 9, "labels": lab}, "opus", "medium", False, None) == {}, f"not routed: an open PR, an answer, the fast path, a report, the owner's Fable: {lab}")
DONE, LIMIT = (0, "RESULT: DONE https://g/pull/7"), (1, "RESULT: LIMIT x")
f = fake(ON); check(X.hook(f, issue, "opus", "medium", False, None) == {"model": "sonnet", "effort": "medium"} and not f.labels, "#5098: a normal pick while Claude may start: Claude, Codex is not called")
f = fake(ON); check(X.hook(f, {"number": 9, "labels": ["model:sonnet"]}, "opus", "high", True, None) == {"model": "opus", "effort": "high"} and P.record(9, f.RUNS)["implementer"]["model"] == "opus", "a stepped-up retry keeps its step up, also when a lower model has a high enough grade (#5112)")
# #5857: in the smart window (until smart_until every worker starts at least on Opus) the router's cheaper Sonnet pick is lifted too, with the runner's own effort; the record says Opus
import runner_rungs
def window(model): return runner_rungs.smart_start(model, now=1, until="2099-01-01T00:00:00Z")
_old_R, runner_rungs._R = runner_rungs._R, lambda: types.SimpleNamespace(_ts=lambda t: 2.0)
for lab, eff in ((["model:sonnet"], "medium"), (["model:opus", "effort:high"], "high")):
    f = fake(ON, smart_start=window); got = X.hook(f, {"number": 9, "labels": lab}, "opus", eff, False, None); rec = P.record(9, f.RUNS)
    check(got == {"model": "opus", "effort": eff} and rec["implementer"]["model"] == "opus" and not rec.get("moves") and not f.said, f"the smart window holds over the router's pick: {lab} -> {got}, {rec}")
runner_rungs._R = _old_R
f = fake({**ON, "grades": {**ON["grades"], "need": {**ON["grades"]["need"], "strong": 95}}}); check(X.hook(f, {"number": 9, "labels": ["model:opus", "effort:xhigh"]}, "opus", "xhigh", False, None) == {} and not f.said, "no Claude grade is enough: the runner's own model, no alarm, not Codex")
def extra(answer, **k):
    f = fake(ON, **k); X.begin_extra(9, f.RUNS); X.RUN["codex"] = lambda *a: answer; return f, X.hook(f, issue, "opus", "medium", False, None)
f, g = extra(DONE); check(g.get("text", "").startswith("WAITING: Codex opened") and not X.extras(f.RUNS) and ("hand",) not in [x[2] for x in f.labels], f"the extra run opened a PR; `hand` stays for codex_auto: {g}")
check([(n, e, k["tier"]) for n, e, k in f.stats] == [(9, "routed", P.need_of(OPUS, ON)[0])], f"#6188: its tier is on record, so its cost counts on that tier: {f.stats}")
for ans, why in ((LIMIT, "its limit"), ((1, "RESULT: FAILED Codex reported DONE but changed nothing"), "the task itself")):
    f, g = extra(ans); check(g.get("text", "").startswith("WAITING") and (9, (), ("hand",)) in f.labels and not X.extras(f.RUNS) and not f.said, f"an extra run that failed ({why}) goes back to the queue, never to Claude, no alarm: {g}")
    check(X.skipped(9, f.RUNS, __import__("time").time()) == (why != "its limit"), f"{why}: Codex tries it again only after its own limit")
X.RUN["codex"] = boom
for k in ({"find_pr": lambda n: 5}, {"find_pr": boom}):
    f = fake(ON, **k); X.begin_extra(9, f.RUNS); g = X.hook(f, issue, "opus", "medium", False, None)
    check(g.get("text", "").startswith("WAITING") and not X.extras(f.RUNS), f"an extra run that cannot go on never becomes a Claude run over the limit: {g}")
def stopped(answer):
    f = fake(ON); P.note_block("claude", "online", "governor", "stop", f.RUNS); X.RUN["codex"] = lambda *a: (check(X.is_extra(9, f.RUNS), "marked while it runs"), answer)[1]; return f, X.hook(f, issue, "opus", "medium", False, None)
f, g = stopped(DONE); check("opened" in g.get("text", "") and (9, ("hand",), ("in-progress",)) in f.labels and not X.extras(f.RUNS), f"Claude blocked: Codex takes the task and frees the Claude lane: {g}")
f = fake(ON); P.note_block("claude", "online", "governor", "stop", f.RUNS); X.RUN["codex"] = boom
check(X.hook(f, issue, "opus", "medium", False, None) == {} and f.labels[-1] == (9, ("in-progress",), ("hand",)) and not X.extras(f.RUNS), f"it broke while Codex had it: the runner's own start, with a lane's label again: {f.labels}")
f, g = stopped(LIMIT); check(g.get("text", "").startswith("WAITING: no provider") and f.labels[-1] == (9, (), ("in-progress",)), f"both blocked: it waits: {g} {f.labels}")
f = fake(C); check(X.refused(f, issue, "opus", "medium", None, "cloud down") == "" and f.refusals == [9], "a refused cloud start, off: recorded, the old way")
X.RUN["codex"] = lambda *a: DONE
f = fake(ON); check("opened" in X.refused(f, issue, "opus", "medium", None, "cloud down") and f.refusals == [9], "a refused cloud start, on: Codex takes the task")
for err, most in (("connect ECONNREFUSED 1.2.3.4:443", 5), ("cloud down", 15)):      # #5596: a network blip blocks Claude no longer than the cloud pause
    f = fake(ON); t0 = __import__("time").time(); f.blip_until = lambda e: t0 + 180 if "ECONN" in e else None; X.refused(f, issue, "opus", "medium", None, err)
    left = (P.state(f.RUNS)["blocks"]["claude/online"]["until"] - t0) / 60; check(most - 3 < left <= most + 0.1, f"{err}: Claude blocked {left:.1f} min")

f = fake({**ON, "providers": {**ON["providers"], "codex": {**ON["providers"]["codex"], "enabled": False}}}); check(X.refused(f, issue, "opus", "medium", None, "cloud down") == "" and not any("in-progress" in x[2] for x in f.labels), f"refused and nobody took it: the runner goes on with the task, its label stays: {f.labels}")

# #6176: normal worker starts use the configured share while Codex is behind pace.
share = copy.deepcopy(ON)
share["providers"]["codex"]["worker_share_pct"] = 100
clock = __import__("time").time()
behind = {"claude": {"pct": 30}, "codex": {"pct": 15, "at": clock, "reset": clock + 3 * 86400}}
P.usage_now = lambda *a, **k: behind
tried = []
X.RUN["codex"] = lambda n, *a: (tried.append(n), DONE)[1]
for task in (issue, {**issue, "labels": ["model:sonnet", "pack"]}):
    f = fake(share)
    check("opened" in X.hook(f, task, "opus", "medium", False, None).get("text", ""), "a sampled worker goes to Codex even without a grade tie")
check(tried == [9, 9], "100% takes both suitable starts")
import lanes
queue_attempts = len(tried)
for body in ("Files: .github/workflows/tests.yml", "Files: oren2/core.html", "Files: CLAUDE.md", "Update the rule in CLAUDE.md.",
             "Files: CLAUDE.md/FLOW.md", None, ""):
    f = fake(share, issue_by_number=lambda n: {"body": body})
    lanes.queue(f.RUNS, issue)
    queued, = lanes.queued(f.RUNS)
    result = X.hook(f, queued, "opus", "medium", False, None)
    check(("opened" in result.get("text", "")) == (body == ""), f"queued task uses the live body: {body!r}")
check(tried[queue_attempts:] == [9], "only the queued task with a readable, eligible body launches")
del tried[queue_attempts:]
for task in ({**issue, "labels": ["core", *OPUS]}, *(
        {**issue, "body": "Files: " + path} for path in
        (".github/workflows/tests.yml", ".claude/skills/example/SKILL.md", ".githooks/pre-commit",
         "AGENTS.md", "tools/CLAUDE.md", "oren2/core.html"))):
    f = fake(share)
    check("text" not in X.hook(f, task, "opus", "medium", False, None), f"excluded task starts on Claude: {task}")
f = fake(share)
P.note_block("claude", "online", "governor", "stop", f.RUNS)
result = X.hook(f, {**issue, "body": "Files: CLAUDE.md"}, "opus", "medium", False, None)
check(result.get("text", "").startswith("WAITING: no provider") and tried == [9, 9]
      and (9, (), ("in-progress",)) in f.labels, "a protected task waits while Claude is blocked")
row = C["providers"]["codex"]
check(row["stop_pct"] == 75 and row["limit_pct"] == 80, "#6599: the configured stop and running limit are 75% and 80%")
lim = codex_task.limits(types.SimpleNamespace(limits={"start_pct": row["stop_pct"], "max_pct": row["limit_pct"]}))
check(not codex_task.check_plan("run", 74, clock, clock, lim)
      and "no new task from 75%" in codex_task.check_plan("run", 75, clock, clock, lim), "#6599: a start is allowed at 74% and refused at 75%")
check(not codex_task.check_plan("fix", 79, clock, clock, lim)
      and "stops at 80%" in codex_task.check_plan("fix", 80, clock, clock, lim), "#6599: a task goes on at 79% and ends at 80%")
P.usage_now = lambda *a, **k: {**behind, "codex": {**behind["codex"], "pct": 50, "reset": clock + 1.5 * 86400}}
f = fake(share)
check("opened" in X.hook(f, issue, "opus", "medium", False, None).get("text", ""), "#6599: behind the pace at 50%: the sampled task is offered to Codex")
for pct, reset in ((15, clock + 6 * 86400), (50, clock + 3 * 86400), (75, clock + 3 * 86400)):
    P.usage_now = lambda *a, **k: {**behind, "codex": {**behind["codex"], "pct": pct, "reset": reset}}
    f = fake(share)
    check(X.hook(f, issue, "opus", "medium", False, None).get("model") == "sonnet", f"Claude starts at Codex usage {pct}% and reset {reset}")
# an old or missing reading (idle past max_age_min, or the week reset) still offers the task; the launcher reads again and refuses at the stop line
unsure = {"idle 4 h": {"pct": 40, "at": clock - 4 * 3600, "reset": clock + 6 * 86400},
          "week reset": {"pct": None, "at": 0.0, "reset": None},
          "kept reading of the old week": {"pct": 70, "at": clock - 3600, "reset": clock - 60},
          "no reading at all": {}}
for name, row_ in unsure.items():
    P.usage_now = lambda *a, **k: {**behind, "codex": row_}
    del tried[:]
    X.RUN["codex"] = lambda n, *a: (tried.append(n), DONE)[1]
    f = fake(share)
    check("opened" in X.hook(f, issue, "opus", "medium", False, None).get("text", "") and tried == [9], f"{name}: the sampled task is offered to Codex")
    X.RUN["codex"] = lambda n, *a: (tried.append(n), (1, "RESULT: LIMIT the Codex plan week is at 76% (no new task from 75%): refused"))[1]
    f = fake(share)
    check(X.hook(f, issue, "opus", "medium", False, None).get("model") == "sonnet" and tried == [9, 9], f"{name}: the launcher's 75% refusal gives it to Claude")
X.RUN["codex"] = lambda n, *a: (tried.append(n), DONE)[1]
tried[:] = [9, 9]
P.usage_now = lambda *a, **k: behind
f = fake(share); X.begin_extra(8, f.RUNS)
check(X.hook(f, issue, "opus", "medium", False, None).get("model") == "sonnet" and tried == [9, 9], "a busy extra slot or excluded task makes no Codex attempt")
f = fake(share); P.note_block("codex", "local", "outage", "offline", f.RUNS)
check(X.hook(f, issue, "opus", "medium", False, None).get("model") == "sonnet" and tried == [9, 9], "an unavailable provider makes no Codex attempt")
X.RUN["codex"] = lambda *a: (1, "RESULT: FAILED another Codex run is going: one at a time")
f = fake(share)
check(X.hook(f, issue, "opus", "medium", False, None).get("model") == "sonnet" and not X.extras(f.RUNS), "a launcher refusal falls back in the same worker start")
share["providers"]["codex"]["worker_share_pct"] = row["worker_share_pct"]
X.RUN["codex"] = lambda *a: DONE
sample = [n for n in range(1, 101) if "opened" in X.hook(fake(share), {**issue, "number": n}, "opus", "medium", False, None).get("text", "")]
check(15 <= len(sample) <= 35, f"25% routes a share of suitable starts: {len(sample)}")
# A second registered launcher can use the same setting without a router code change.
alternate = copy.deepcopy(share)
alternate["providers"]["codex"]["enabled"] = False
alternate["providers"]["alternate"] = {**row, "worker_share_pct": 100}
X.HN.ADAPTERS["alternate"] = X.HN.ADAPTERS["codex"]      # #6179: a provider with no adapter is refused
X.RUN["alternate"] = lambda *a: DONE
P.usage_now = lambda *a, **k: {"claude": behind["claude"], "alternate": behind["codex"]}
f = fake(alternate)
X.hook(f, issue, "opus", "medium", False, None)
check(P.record(9, f.RUNS)["implementer"]["provider"] == "alternate", "a configured alternate launcher gets the sampled start")
del X.RUN["alternate"], X.HN.ADAPTERS["alternate"]
P.usage_now = lambda *a, **k: {"claude": {"pct": 30}, "codex": {"pct": 0}}

# #5098: a dead extra run is freed; the watchdog's check; the start label
import time as _t
class Lock:
    def __init__(s, n): s.n = n
    def held_by_other(s): return s.n == "issue-3"
def world(**k):
    f = fake(ON, FileLock=Lock, pid_alive=lambda p: False, PICK_WHY=["kept"], FACTORY_HELD=[7], _COUNT_ONLY=types.SimpleNamespace(v=False), count_only=lambda: f._COUNT_ONLY.v, governor_now=lambda: one_lane,
             dead_state=dict, dead_why=lambda s, n: "", refusal_state=dict, pause_why=lambda s, n: "", gate=lambda i: (i, []), **k)
    f.pass_now = lambda issues, g, refuse: [(i, w) for i, w in one(issues, g) if not refuse(i["number"])]
    return f
f = world(find_pr=lambda n: 77 if n == 2 else None)
for n in (1, 2, 3): X.begin_extra(n, f.RUNS)
X.sweep(f); check(len(X.extras(f.RUNS)) == 3, "just picked: not dead yet")
X.sweep(f, _t.time() + X.START_S + 5); check(list(X.extras(f.RUNS)) == [3] and f.labels == [(1, (), ("hand",))], f"dead: back to the queue; one with a PR keeps `hand`; a live one stays: {f.labels}")
check(X.skipped(1, f.RUNS, _t.time()) and not X.skipped(2, f.RUNS, _t.time()), "a dead run's task is Claude's for a while")
died = [{**iss(n), "labels": ["ready-for-agent", "hand"], "state": "OPEN"} for n in (2,)]
check(TT.taken(died, f.RUNS) == {2} and TT.hand_pick(died, {}, NOW, TT.taken(died, f.RUNS)) is None, "#5113: a dead extra run that opened its PR is not given to the executor")
f = world(); check([i["number"] for i in X.extra_ready(f, [iss(4)], None)] == [4] and not X.extras(f.RUNS) and f.PICK_WHY == ["kept"], "the watchdog sees work for the extra slot and starts nothing itself")
check(X.extra_ready(world(pending_answer=lambda n: True), [iss(4)], None) == [] and X.extra_ready(world(), [iss(4, "review")], None) == [], "a waiting answer or a review task stays with Claude")
check(X.extra_ready(world(find_pr=lambda n: 5), [iss(4)], None) == [] and X.extra_ready(world(), [iss(4)], lambda n: True) == [], "an open PR or a refused start: no candidate")
f = world(); f.CFG = C; check(X.extra_ready(f, [iss(4)], None) == [], "router off: nothing")
f = world(); check(nums(X.after_pass(f, [iss(4)], [], one_lane, "", None)) == [4] and X.is_extra(4, f.RUNS) and f.FACTORY_HELD == [7] and not f.said, f"after_pass adds it: {f.said}")
sent = []; REAL.set_labels = lambda n, add=(), remove=(): sent.append((n, list(add), list(remove)))
X.begin_extra(4, REAL.RUNS); REAL.set_where = lambda *a: None
REAL.start_chosen([iss(4), iss(6)], {4: "remote", 6: "remote"}, spawn_=lambda a: (0, ""), terms_=lambda: [], lanes_=lambda: (0, ""))
check(sent == [(4, ["hand"], []), (6, ["in-progress"], [])], f"the start label: an extra run is not in-progress: {sent}")
sent.clear(); REAL.start_chosen([iss(4)], {4: "remote"}, spawn_=lambda a: (0, ""), terms_=lambda: [], lanes_=lambda: (1, "down"))
check(sent[-1] == (4, [], ["hand"]) and not X.is_extra(4, REAL.RUNS), f"a failed start gives it back: {sent}")
X.RUN["codex"] = lambda *a: DONE
f = fake({"providers": None, "role_routing": {"worker": "router"}}); check(X.hook(f, issue, "opus", "medium", False, None) == {} or f.said, "a broken table never loses the task")

plan = {"model": "opus", "effort": "high", "light": False}
for cfg in (C, ON, share):
    f = fake(cfg); check(X.tester(f, 9, "sonnet") == "sonnet", "a tester of Claude keeps its model")
    X.note_review(f, 9, plan); rec = P.record(9, f.RUNS); check(rec["reviewers"][0]["model"] == "opus" and rec["tester"]["model"] == "sonnet", f"reviewer and tester in the record: {rec}")

# #6174 a review or a tester run on Codex: which ones, what the runner gets back, and every failure = Claude does it
import remote, review_log, tester as TT, runner as RR
HEAD6, JR = "a" * 40, []
def jfake(cfg=ON, say=(0, ""), text="", unsafe=(), **k):
    X.HN.unsafe = lambda name: list(unsafe)
    f = fake(cfg); f.told = []; f.tell_orchestrator = f.told.append; f.REPO = "o/r"; f.VIA = {}; f.noted = []; f.tester = TT
    f.cur_repo, f.head_oid, f.tester_model, f._tester_file = lambda: "o/r", lambda pr: HEAD6, (lambda lv: "opus" if lv == "T3" else "sonnet"), lambda n: Path(f.RUNS) / str(n) / "tester_wait"
    f.staged_call, f.note_tokens = lambda kind, n, fn, *a, **kw: fn(*a, **kw), lambda n, role, b: f.noted.append((n, role))
    f.REVIEW_REPORT, f.LIGHT_REVIEW, f.NO_POLISH, f.review_colours = RR.REVIEW_REPORT, RR.LIGHT_REVIEW, RR.NO_POLISH, RR.review_colours
    f.log_line = lambda t: JR.append(t); f.now = lambda: "now"
    for a, v in k.items(): setattr(f, a, v)
    del JR[:]
    def run(what, pr, n, sha, model, effort, ask, timeout=0):
        f.waits = f._tester_file(n).exists(); JR.append((what, pr, n, sha, model, effort, Path(ask).read_text(encoding="utf-8")))
        if say != (0, ""): return say
        c = Path(f.RUNS) / "comment.md"; c.write_text(text, encoding="utf-8"); return 0, f"x\nRESULT: DONE {c}"
    X.codex_judge = run; return f
real_judge, real_unsafe, MED = X.codex_judge, X.HN.unsafe, {"model": "opus", "effort": "medium", "light": False, "polish": False, "why": "w"}
runs6 = lambda: [j for j in JR if isinstance(j, tuple)]
f = jfake(text="ok\nVERDICT: PASS\n")
body, line, ran = X.review(f, 9, 77, HEAD6, "", MED, JR.append)
check(line == "VERDICT: PASS" and runs6()[0][:6] == ("review", 77, 9, HEAD6, "gpt-6.3-astra", "medium") and f.VIA == {9: "codex"} and f.noted == [(9, "reviewer")], f"Codex reviews with its strong model: {JR} {f.VIA}")
check(ran["model"] == "gpt-6.3-astra" and ran["why"] == "w", f"the plan it ran with goes to the log: {ran}")
review_log.record(77, HEAD6, ran["model"], ran["effort"], "review", "pass", f.RUNS); check(not review_log.opus_pass(77, HEAD6, f.RUNS) and review_log.pass_on_head(77, HEAD6, f.RUNS) == "pass", "its PASS is never the Opus PASS of the merge gate: the Opus approver still looks before the merge")
X.note_review(f, 9, ran); check(P.record(9, f.RUNS)["reviewers"][0]["provider"] == "codex", "the record names Codex")
ask = runs6()[0][6]; check(all(w in ask for w in ("`_factory/`", "`diff.patch`", "READ: diff=ok issue=ok gate=ok", "VERDICT: PASS-NOTES", "mp-code-review")), "the reviewer's task")
def none(why, f, plan=MED, sha=HEAD6): check(X.review(f, 9, 77, sha, "", plan, JR.append) is None and not runs6() and not f.VIA, f"{why}: Claude reviews: {JR}")
none("switched off", jfake(C)); none("a high review", jfake(), {**MED, "effort": "high"}); none("no head", jfake(), sha=""); none("another repo", jfake(cur_repo=lambda: "o/game"))
f = jfake(); P.note_record(9, "worker", {"provider": "codex"}, f.RUNS); none("Codex wrote the PR", f)
f = jfake(); P.note_record(9, "worker", {"provider": "codex"}, f.RUNS); P.note_record(9, "worker", {"provider": "claude"}, f.RUNS); none("Codex wrote a part of the PR", f)
f = jfake(); X.begin_extra(4, f.RUNS); none("Codex works on a task", f)
f = jfake(); P.note_block("codex", "local", "limit", "x", f.RUNS); none("Codex is blocked", f)
for out, blocks in (((1, "RESULT: LIMIT stopped: the plan week reached 80%"), True), ((1, "RESULT: FAILED not posted: no READ line that says diff, issue and gate were read"), False), ((1, "RESULT: FAILED another Codex run is going: one at a time"), False), ((None, ""), True)):
    f = jfake(say=out); check(X.review(f, 9, 77, HEAD6, "", MED, JR.append) is None and len(runs6()) == 1 and not f.VIA and bool(P.state(f.RUNS).get("blocks")) == blocks, f"{out}: Claude reviews, the provider is blocked only for its own fault: {JR}")
f = jfake(text="SCENARIO 1: a -> pass\nTEST: PASS\n"); got = X.test(f, 9, 77, "T2")
check(got[1] == "TEST: PASS" and runs6()[0][:6] == ("test", 77, 9, HEAD6, "gpt-6.2-sol", "medium") and f.waits and not f._tester_file(9).exists(), f"Codex tests the PR's head, and the no-progress alarm sees it: {JR}")
check(P.record(9, f.RUNS)["tester"]["provider"] == "codex" and X.test_fields(9, "sonnet") == {"tester_model": "gpt-6.2-sol", "via": "codex"} and X.test_fields(9, "sonnet") == {"tester_model": "sonnet"}, "one stats line with its real model, then Claude's again")
check(all(w in runs6()[0][6] for w in ("http://localhost:8788/?auto=1", "node oren2/ci/local_preview.js`", "never test on the live site", "tour.js", "SCENARIO 1:", "1366x768")) and "pages.dev" not in runs6()[0][6], "the tester's task: the local preview, never a Cloudflare address (#6163)")
f = jfake(text="TEST: PASS\n"); X.test(f, 9, 77, "T3"); check(runs6()[0][4] == "gpt-6.3-astra", "a T3 test (Opus on Claude) gets the strong model"); X.TESTED.clear()
f = jfake(say=(1, "RESULT: FAILED a tester run needs on this machine: browser (codex_launch.py tools)")); check(X.test(f, 9, 77, "T2") is None and not P.state(f.RUNS).get("blocks"), "no browser: Claude tests, Codex stays free for work")
f = jfake(C); check(X.test(f, 9, 77, "T2") is None and not runs6(), "switched off: Claude tests")
f = jfake(unsafe=["sandbox closes the rest"]); none("a hard stop does not hold (#6182)", f); check(len(f.told) == 1 and "sandbox closes the rest" in f.told[0], f"one alarm: {f.told}")
def row6(v): return {**ON, "role_routing": {**ON["role_routing"], "reviewer": v}}
for v in ("claude:opus", "claude"): none(f"#6177 the owner's row {v}", jfake(row6(v)))
f = jfake(row6("codex"), text="ok\nVERDICT: PASS\n"); check(X.review(f, 9, 77, HEAD6, "", MED, JR.append) is not None and len(runs6()) == 1, f"#6177 a row that names Codex: Codex reviews: {JR}")
X.codex_judge, X.HN.unsafe = real_judge, real_unsafe
# the runner really asks: both places where a review PASS goes to a tester, and the review round
src = (HERE / "runner.py").read_text(encoding="utf-8")
check(src.count('lambda lv: claimed_tester(') == 2 and src.count('elif tk[0] == "go" and (cx := __import__("provider_run").review(sys.modules[__name__], n, pr, reviewed["sha"]') == 1, "runner.py calls them; a review only while this run holds the claim of the diff")
P.usage_now = real_usage; X.RUN.update(real_run)

# #5113: a pick that run_pass refuses holds no extra slot (the real run_pass; GitHub, the governor and the start are fakes)
import json
REAL.DRY, REAL.CANARY_SLOT, REAL.FACTORY_MAX, REAL.CFG = False, 0, 100, {**REAL.CFG, "role_routing": ON["role_routing"], "providers": ON["providers"]}
REAL.stats.read_events = lambda *a, **k: []
for name in ("ensure_labels", "write_queue", "ask_acceptance", "core_limit_pass", "notify_pass", "tell_orchestrator", "set_labels", "log_line"): setattr(REAL, name, lambda *a, **k: None)
REAL.migrate_human = REAL.dedupe_open_prs = lambda: []
REAL.spawn_lanes = lambda: (0, "")
REAL.held_refuse = lambda *a, **k: (lambda n: False)
REAL.pr_waits = lambda n, *a, **k: False
REAL.resume_lookup = REAL.find_pr = lambda n, *a, **k: None
REAL.pending_answer = lambda n: False
REAL.governor_pass = lambda *a, **k: dict(one_lane)
P.usage_now = lambda *a, **k: LOW
started = []
REAL.start_chosen = lambda chosen, wmap, **k: (started.extend(c["number"] for c in chosen), [(c["number"], "started") for c in chosen])[1]
REAL.USE_HERDR, REAL.TERM = True, "t"
begun, real_begin = [], X.begin_extra
X.begin_extra = lambda n, runs=None: (begun.append(n), real_begin(n, runs))[1]
REAL.gh = lambda *a, **k: (0, json.dumps([{**i, "labels": [{"name": l} for l in i["labels"]], "updatedAt": i["createdAt"], "author": {"login": "igalgerman"}} for i in (iss(1), iss(2))])) if a[:2] == ("issue", "list") else (0, "{}")
for step, over, fresh in (("closed", lambda n: "CLOSED" if n == 2 else "OPEN", lambda n: ""), ("fresh work", lambda n: "OPEN", lambda n: "a cloud session works on it" if n == 2 else "")):
    REAL.RUNS, started[:] = tmp(), []
    REAL.issue_state_live, REAL.refuse_logged = over, lambda n: bool(fresh(n))
    begun.clear()
    check(REAL.run_pass() == 0 and started == [1], f"{step}: only Claude's pick starts: {started}")
    check(begun == [], f"#5527 {step}: the live check refuses it before it takes the extra slot: {begun}")
    check(not X.extras(REAL.RUNS) and not X.skipped(2, REAL.RUNS, _t.time()), f"#5113: {step}: the refused task holds no extra slot and gets no skip: {X.extras(REAL.RUNS)}")
P.usage_now, X.begin_extra = real_usage, real_begin

# ---------------------------------------------------------------- #6755: what Codex is not offered, and the limit hour
P.usage_now = lambda *a, **k: {"claude": {"pct": 30}, "codex": {"pct": 0}}
T6691 = """## Acceptance
- [ ] For each of the top 5 steps the PR body names what makes it slow (gh calls by endpoint from the step line, or own code), and the fix removes repeated reads or parsing where that is the cause.
- [ ] Tests: a second run of each changed step over unchanged data makes fewer gh calls or parses; a changed item is still read again; reads right before a merge or a review start stay live.
- [ ] STEP_SLOW_S, the step limits and the slow-step line itself are not changed.
- [ ] LIVE-PROOF: one full hour of the server watchdog.log after the deploy, with the total of " took " lines and the top 5 steps quoted here. Limit: at most 150.
"""
merged_6691 = T6691.replace("- [ ] For", "- [x] For").replace("- [ ] Tests", "- [x] Tests").replace("- [ ] STEP", "- [x] STEP")
reading_only = {"6691 once its code is merged": merged_6691,
                "only a live reading": "## Acceptance\n- [ ] Live: 7 days after the merge the share of runs without a result is read and written here.\n",
                "GitHub": "## Acceptance\n- [ ] Read the branch protection settings on GitHub and write them here.\n",
                "server logs": "## Acceptance\n- [ ] The last error of the job is found in the server logs and written here.\n",
                "a browser": "## Acceptance\n- [ ] The page is opened in a real browser and the button is seen.\n"}
for name, body in reading_only.items():
    check(X.reading_only(body), f"#6755: {name}: not Codex's: {X.reading_points(body)}")
code_task = "## Acceptance\n- [ ] The log line names the step. A test covers it.\n- [ ] A test with a fake GitHub makes fewer gh calls.\n"
check(not X.reading_only(T6691) and len(X.reading_points(T6691)) == 1 and "watchdog.log" in X.reading_points(T6691)[0], f"#6755: 6691 with both: the code goes to Codex, the reading stays: {X.reading_points(T6691)}")
check(not X.reading_only(code_task) and not X.reading_points(code_task), f"#6755: plain code that names GitHub and logs is Codex's: {X.reading_points(code_task)}")
check(not X.reading_only("") and not X.reading_only("Fix the typo."), "#6755: no Acceptance list: as before")
real_run6755, tried6755 = dict(X.RUN), []
X.RUN["codex"] = lambda n, *a: (tried6755.append(n), DONE)[1]
share6755 = copy.deepcopy(ON); share6755["providers"]["codex"]["worker_share_pct"] = 100
for body, offered in ((merged_6691, False), (T6691, True)):
    tried6755.clear()
    f = fake(share6755); X.hook(f, {**issue, "body": body}, "opus", "medium", False, None)
    check(bool(tried6755) == offered, f"#6755: the normal start offers it to Codex: {offered}: {tried6755}")
    pairs = one_pass([{**iss(1), "body": body}, {**iss(2), "body": body}], tmp())
    check((len(pairs) == 2) == offered, f"#6755: the extra slot takes a second task only when it is Codex's: {offered}: {nums(pairs)}")
# a run with nothing to change goes to a decision, not to another run
got, r, said, off, tried = go((1, "RESULT: FAILED nothing left to change"))
check("wait" in got and "claude" not in got and tried == ["sol"] and not said, f"#6755: no other run after it: {got}")
tried6755.clear(); X.RUN["codex"] = lambda n, *a: (tried6755.append(n), (1, "RESULT: FAILED nothing left to change"))[1]
f = fake(share6755); got = X.hook(f, issue, "opus", "medium", False, None)
check(got.get("text", "").startswith("WAITING") and (9, (), ("hand", "in-progress")) in f.labels and not X.extras(f.RUNS), f"#6755: the start ends, the marks go: {got} {f.labels}")
# the limit hour (#6676: the runs at 19:27 and 20:08 were before it)
r = tmp(); until = NOW + 6240
P.note_block("codex", "local", "limit", "x", r, NOW, until=until, named=True)
P.note_block("codex", "local", "limit", "RESULT: LIMIT plan limit", r, NOW + 60)
for when, free in ((NOW + 22 * 60, False), (NOW + 63 * 60, False), (until + 1, True)):
    got = X.worker(7, OPUS, ON, None, None, None, r, lambda: when, {"codex": lambda *a: DONE}, USE, only="extra")
    check(("done" in got) == free, f"#6755: a start {'after' if free else 'before'} the named hour: {got}")
check(X.kind_of(1, "RESULT: FAILED the Codex plan limit holds until 2026-12-30 20:49 (named in the limit message): refused")[0] == "limit", "#6755: that refusal is the provider's limit, not the task's fault")
r = tmp(); P.note_block("codex", "local", "limit", "x", r, NOW)
check(P.blocked(P.state(r), "codex", "local", "", NOW + 59 * 60) and not P.blocked(P.state(r), "codex", "local", "", NOW + 61 * 60), "#6755: no hour: the present block time")
# a run the factory had to end writes its line too
silent_said = []
for answer in ((None, ""), (1, "Traceback")):
    silent_said.clear(); X.worker(7, OPUS, ON, None, None, None, tmp(), lambda: NOW, {"codex": lambda *a: answer}, USE, silent=silent_said.append)
    check(silent_said == [7], f"#6755: {answer}: a run with no RESULT line is told on its task: {silent_said}")
silent_said.clear(); X.worker(7, OPUS, ON, None, None, None, tmp(), lambda: NOW, {"codex": lambda *a: LIMIT}, USE, silent=silent_said.append)
check(not silent_said, "#6755: a run that wrote its own result is not told twice")
X.worker(7, OPUS, ON, None, None, None, tmp(), lambda: NOW, {"codex": lambda *a: (1, f"{codex_task.TOLD}\nTraceback")}, USE, silent=silent_said.append)
check(not silent_said, "#6755: nor one that told its task before it broke")
X.RUN.update(real_run6755)

print(f"{len(fails)} failed" if fails else "test_provider_run: OK"); sys.exit(bool(fails))
