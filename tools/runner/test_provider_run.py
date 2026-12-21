"""#5061: the runner's side of the provider router, with fakes: a provider blocked on purpose and the task moves; nothing fits = one alarm and a wait; off = the old way."""
import os; os.environ["OREN_TEST"] = "1"
import copy, sys, tempfile, tomllib, types
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import providers as P, provider_run as X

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
for rc, out, want in ((0, "x\nRESULT: DONE https://g/pull/7", "ok"), (1, "RESULT: LIMIT stopped: the plan week reached 60%", "limit"), (1, "RESULT: FAILED the Codex plan week is at 51% (no new task from 50%): refused", "limit"),
                      (1, "RESULT: FAILED another Codex run is going: one at a time", "busy"), (1, "RESULT: FAILED the Codex user check fails: codex login", "login"), (None, "", "timeout"), (1, "Traceback", "error"),
                      (1, "RESULT: FAILED codex exit 1: stream disconnected", "outage"), (1, "RESULT: FAILED the Codex user check fails: a run starts with its sandbox on", "error"),
                      (1, "RESULT: FAILED Codex reported DONE but changed nothing", "task"), (1, "QUESTION: which login?", "task"), (1, "RESULT: DONE x", "task")):
    check(X.kind_of(rc, out)[0] == want, f"{out[-60:]!r} -> {X.kind_of(rc, out)[0]}, want {want}")

def go(answer, labels=OPUS, runs=None, **k):
    r, said, off, tried = runs or tmp(), [], [], []
    def run(n, e, c): tried.append(e["model"]); return answer
    got = X.worker(7, labels, ON, said.append, None, off.append, r, lambda: NOW, {"codex": run}, USE, **k)
    return got, r, said, off, tried

got, r, said, off, tried = go((0, "RESULT: DONE https://g/pull/7"))
check(got == {"done": "https://g/pull/7"} and P.record(7, r)["implementer"]["provider"] == "codex" and not said and not off, f"Codex did it: {got}")
for out in ("RESULT: LIMIT x", "RESULT: FAILED the Codex user check fails: codex login", "RESULT: FAILED codex exit 1: overloaded", "Traceback", "RESULT: FAILED Codex reported DONE but changed nothing"):
    got, r, said, off, tried = go((1, out))
    check(got.get("claude", {}).get("model") == "opus" and tried == ["sol"] and off == [7] and not said, f"{out}: moved to Claude, the hand mark taken off, one Codex try, no alarm: {got}")
    check(P.record(7, r)["implementer"]["provider"] == "claude" and bool(P.view(ON, r, NOW, USE)["move"]) == ("nothing" not in out), f"{out}: the record and the panel line (a task's own failure is no provider block)")
r = tmp(); P.note_block("claude", "online", "outage", "x", r, NOW)
got, r, said, off, tried = go((1, "RESULT: LIMIT x"), runs=r)
check("wait" in got and len(said) == 1 and "#7" in said[0], f"nothing fits: wait + one alarm: {got} {said}")
got2 = X.worker(8, OPUS, ON, said.append, None, None, r, lambda: NOW, {"codex": None}, USE)
check("wait" in got2 and len(said) == 1, "the next task: no second alarm")
r = tmp(); P.note_block("claude", "online", "outage", "x", r, NOW)
got, r, said, *_ = go((1, "RESULT: FAILED another Codex run is going: one at a time"), runs=r)
check("wait" in got and not said and {x["name"]: x["state"] for x in P.view(ON, r, NOW, USE)["rows"]}["codex"] == "working", "busy with another task is no alarm and no block on the panel")

# the pass: Claude may start nothing
I = [{"number": 5, "labels": ["ready-for-agent", *OPUS]}]
asked = []
def one(g): asked.append(g); return [(I[0], "remote")]
ok = {"stop": False, "week_pct": 30, "lanes": 2}
r = tmp()
check(X.pass_pick(I, [], {**ok, "stop": True}, "", C, one, r, NOW, USE) == [] and not asked and not P.state(r), "off: the old way, nothing written")
check(X.pass_pick(I, [], ok, "", ON, one, r, NOW, USE) == [] and not asked, "Claude works: its own picks count")
for gv, paused in (({**ok, "stop": True}, ""), ({**ok, "week_pct": 99}, ""), ({**ok, "limit_hit": True}, ""), ({**ok, "lanes": 0}, ""), (ok, "cloud paused")):
    check(X.pass_pick(I, [], gv, paused, ON, one, r, NOW, USE) == [(I[0], "remote")] and asked[-1]["lanes"] == 1 and not asked[-1]["stop"], f"Claude stopped ({gv}, {paused}): the task goes to Codex")
check(X.worker(5, OPUS, ON, None, None, None, r, lambda: NOW, {"codex": lambda *a: (1, "RESULT: LIMIT x")}, USE).get("wait"), "and Claude is not started past its own stop")
check(X.pass_pick(I, [], {**ok, "stop": True}, "", ON, one, r, NOW, USE) == [], "Codex blocked too: nothing starts")
X.pass_pick(I, [], ok, "", ON, one, r, NOW, USE); check("claude/online" not in P.state(r)["blocks"], "Claude may start again: its block goes")

# the hooks, on a fake runner
def fake(cfg, **k):
    f = types.SimpleNamespace(CFG=cfg, RUNS=tmp(), said=[], labels=[], refusals=[], now=lambda: "now", log_line=lambda t: f.said.append(t), log_to=lambda *a: None, tell_orchestrator=lambda t: f.said.append(t),
                              lane_of=lambda l: "review" if "review" in l else "pack", fast_ok=lambda l: False, pending_answer=lambda n: False, find_pr=lambda n: None,
                              set_labels=lambda n, add=(), remove=(): f.labels.append((n, tuple(add), tuple(remove))), record_refusal=lambda n, e: f.refusals.append(n))
    f.__dict__.update(k); return f
issue = {"number": 9, "labels": OPUS}
real_usage, P.usage_now = P.usage_now, lambda *a, **k: {"claude": {"pct": 30}, "codex": {"pct": 0}}
real_run = dict(X.RUN)
def boom(*a): raise AssertionError("not called")
X.RUN["codex"] = boom
f = fake(C); check(X.hook(f, issue, "opus", "medium", False, None) == {} and not f.labels and P.record(9, f.RUNS)["implementer"]["model"] == "opus", "off: the runner goes on, the record is written")
for k, lab in (({"find_pr": lambda n: 5}, OPUS), ({"pending_answer": lambda n: True}, OPUS), ({"fast_ok": lambda l: True}, OPUS), ({}, ["review", *OPUS]), ({}, ["model:fable"])):
    f = fake(ON, **k); check(X.hook(f, {"number": 9, "labels": lab}, "opus", "medium", False, None) == {}, f"not routed: an open PR, an answer, the fast path, a report, the owner's Fable: {lab}")
X.RUN["codex"] = lambda *a: (0, "RESULT: DONE https://g/pull/7")
f = fake(ON); g = X.hook(f, issue, "opus", "medium", False, None)
check(g.get("text", "").startswith("WAITING: Codex opened") and (9, (), ("in-progress",)) in f.labels, f"Codex opened the PR: the lane is free again: {g}")
X.RUN["codex"] = lambda *a: (1, "RESULT: LIMIT x")
f = fake(ON); check(X.hook(f, issue, "opus", "medium", False, None) == {"model": "opus", "effort": "medium"} and (9, (), tuple(sorted(X.NL.NO_LANE))) in f.labels, "Codex at its limit: the hand mark goes and the same run goes on with Claude")
f = fake(ON); check(X.hook(f, {"number": 9, "labels": ["model:sonnet"]}, "opus", "high", True, None)["effort"] == "high", "a stepped-up retry keeps its step up")
f = fake(C); check(X.refused(f, issue, "opus", "medium", None, "cloud down") == "" and f.refusals == [9], "a refused cloud start, off: recorded, the old way")
X.RUN["codex"] = lambda *a: (0, "RESULT: DONE https://g/pull/7")
f = fake({**ON, "providers": {**ON["providers"], "codex": {**ON["providers"]["codex"], "enabled": False}}}); check(X.refused(f, issue, "opus", "medium", None, "cloud down") == "" and not any("in-progress" in x[2] for x in f.labels), f"refused and nobody took it: the runner goes on with the task, its label stays: {f.labels}")
for k, lab in (({"find_pr": lambda n: 5}, OPUS), ({}, ["review", *OPUS]), ({}, OPUS)):      # Claude is stopped: a task only Claude goes on with is refused as a pick, so hook() cannot start Claude past its stop
    f = fake(ON); seen = []
    for a, b in k.items(): setattr(f, a, b)
    f.pass_now = lambda iss, g, refuse: seen.append(refuse(9)) or []
    X.after_pass(f, [{"number": 9, "labels": lab}], [], {"stop": True}, "", None); check(seen == [bool(k) or "review" in lab], f"stays with Claude = no pick: {lab} {seen}")
f = fake(ON); check("opened" in X.refused(f, issue, "opus", "medium", None, "cloud down") and f.refusals == [9], "a refused cloud start, on: Codex takes the task")
f = fake({"providers": None, "role_routing": {"worker": "router"}}); check(X.hook(f, issue, "opus", "medium", False, None) == {} or f.said, "a broken table never loses the task")

plan = {"model": "opus", "effort": "high", "light": False}
for cfg in (C, ON):
    f = fake(cfg); check(X.review(f, 9, plan) == plan and X.tester(f, 9, "sonnet") == "sonnet", "review stays Opus high, the tester Sonnet")
    X.note_review(f, 9, plan); rec = P.record(9, f.RUNS); check(rec["reviewers"][0]["model"] == "opus" and rec["tester"]["model"] == "sonnet", f"reviewer and tester in the record: {rec}")
P.usage_now = real_usage; X.RUN.update(real_run)

print(f"{len(fails)} failed" if fails else "test_provider_run: OK"); sys.exit(bool(fails))
