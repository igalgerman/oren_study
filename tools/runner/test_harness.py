"""#6179: the harness contract (harness.py): one adapter per harness, a harness that lacks an item is never picked, a provider with no adapter is refused with one alarm
and never treated as Claude, Claude is the backup with one journal line. Seams: the registry, the pick (providers.py), the start (provider_run.worker / hook), the watchdog's check."""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import copy, sys, time, tomllib, types
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1] / ".claude" / "hooks")]
import harness as HN, providers as P, provider_run as X, factory_journal as FJ

fails = []
def check(ok, what):
    if not ok: fails.append(what); print("FAIL:", what)

C = tomllib.loads((HERE / "config.toml").read_text(encoding="utf-8"))
ON = copy.deepcopy(C); ON["role_routing"] = {r: "router" for r in P.ROLES}
NOW = 1_800_000_000.0
USE = {"claude": {"pct": 30, "reset": NOW + 3.5 * 86400}, "codex": {"pct": 0, "reset": NOW + 3.5 * 86400}, "fake": {"pct": 0, "reset": NOW + 3.5 * 86400}}
OPUS = ["pack", "model:opus", "effort:medium"]
def tmp(): return Path(tempfile.mkdtemp())

# 1. the registry: the stated list, for both harnesses; every reference names code that exists
want = {"start", "ask", "result", "error_class", "usage", "hard_stops", "permissions", "instructions", "record", "upkeep", "private_ok", "shapes"}
check(set(HN.ITEMS) == want and set(HN.ADAPTERS) == {"claude", "codex"}, f"the contract: {HN.ITEMS}")
for name, a in HN.ADAPTERS.items():
    check(HN.lacks(name) == [] and set(a) == (want if "one-shot" in a["shapes"] else want - {"ask"}), f"{name} has every item its step shapes need and no other")
    for item in set(a) - {"permissions", "private_ok", "shapes"}:
        for ref in a[item] if isinstance(a[item], tuple) else (a[item],): check(callable(HN.resolve(ref)), f"{name}.{item}: {ref} is real code")
check(set(HN.ADAPTERS["claude"]["shapes"]) == {"one-shot", "task", "resident"} and HN.ADAPTERS["codex"]["shapes"] == ("one-shot", "task"), "the step shapes each has today")
check(HN.ADAPTERS["claude"]["private_ok"] is True and HN.ADAPTERS["codex"]["private_ok"] is False, "private data: Claude only")
check(set(HN.STEP_SHAPE) == set(C["role_routing"]) and {k for k, v in HN.STEP_SHAPE.items() if v == "task"} == set(P.ROLES), "every row of [role_routing] has a shape")

# a third harness = one adapter + its config table; nothing else in the router changes
ended = []
def fake_start(n, e, c): ended.append(e["model"]); return 0, "RESULT: DONE https://g/pull/3"
sys.modules["fake_cli"] = types.SimpleNamespace(start=fake_start, usage=lambda runs=None: {"pct": 12, "at": NOW}, result=lambda rc, out: out.split("DONE ")[1] if "DONE " in out else None, error_class=lambda rc, out: ("login", "sign in"))
FULL = {**HN.ADAPTERS["codex"], **{k: f"fake_cli:{k}" for k in ("start", "usage", "result", "error_class")}, "permissions": {"local": "deny-all"}}
F = copy.deepcopy(ON); F["providers"]["codex"]["enabled"] = False
F["providers"]["fake"] = {"enabled": True, "local": True, "roles": ["worker", "reviewer", "tester"], "models": {"sol": ["low", "medium"]}, "permissions": {"local": "deny-all"}}
def pick(role="worker", labels=(*OPUS, "provider:fake")): return P.pick(F, role, labels, {}, USE, NOW)["provider"]
HN.ADAPTERS["fake"] = FULL
check(pick() == "fake" and X.others(F) == {"codex", "fake"} and X.claude_side(F) == {"claude"}, "a full adapter: the harness is picked")
got = X.worker(3, [*OPUS, "provider:fake"], F, None, None, None, r := tmp(), lambda: NOW, HN.starts(), USE)
check(got == {"done": "https://g/pull/3"} and ended and P.record(3, r)["implementer"]["provider"] == "fake", f"it starts and ends through its adapter: {got}")
check(P.usage_now(tmp(), NOW)["fake"]["pct"] == 12, "its usage reading comes through its adapter")

# 2. an item missing (or empty) = never picked, for each item; a missing shape only closes the steps that need it
for item in set(HN.ITEMS) - {"ask"}:      # `ask` belongs to the one-shot steps (test_model_call.py)
    for a in ({k: v for k, v in FULL.items() if k != item}, {**FULL, item: None}):
        HN.ADAPTERS["fake"] = a
        check([pick(role) for role in P.ROLES] == ["claude"] * 3 and HN.lacks("fake"), f"without `{item}` it is never picked")
        check(set(P.usage_now(tmp(), NOW, read=lambda: {"pct": 1})) >= {"claude", "codex"}, f"without `{item}` the other readings go on")
HN.ADAPTERS["fake"] = {**FULL, "private_ok": False}; check(pick() == "fake", "`private_ok` False is an answer, not a missing item")
HN.ADAPTERS["fake"] = {**FULL, "shapes": ("one-shot",), "ask": "fake_cli:start"}; check(pick() == "claude" and not HN.lacks("fake"), "one-shot only: no task step, and nothing wrong with the adapter")
HN.ADAPTERS["fake"] = {**FULL, "shapes": ("one-shot", "task"), "ask": None}; check(HN.lacks("fake") == ["ask"] and pick() == "claude", "a harness that says one-shot has the way to do it")
HN.ADAPTERS["fake"] = {k: v for k, v in FULL.items() if k != "ask"} | {"shapes": ("task",)}; check(HN.lacks("fake") == [] and HN.lacks("fake", "approver") == ["shape for approver"] and pick() == "fake", "no one-shot shape: no `ask` needed, and no one-shot step")
check(HN.lacks("codex", "no-such-step"), "a step the contract does not know is given to nobody")
HN.ADAPTERS["fake"] = {**FULL, "permissions": {"local": "other"}}; check(pick() == "claude", "another permission setup than its launcher passes: refused")

# 4. enabled, no adapter: refused, ONE alarm, never Claude's start
del HN.ADAPTERS["fake"]
check(pick() == "claude" and "fake" not in X.claude_side(F) | X.others(F), "no adapter: never picked, and on nobody's side")
check(P.word(F, {}, USE, "fake", NOW) == "blocked", "the board shows it blocked")
said, asked = [], []
R = types.SimpleNamespace(RUNS=tmp(), CFG=F, log_line=said.append, now=lambda: "now")
for _ in range(3): X.setup_watch(R, asked.append, raw=F)
check(len(asked) == 1 and "fake" in asked[0] and "adapter" in asked[0] and not said, f"one alarm: {asked} {said}")
X.setup_watch(R, asked.append, raw=C, why=lambda: ""); X.setup_watch(R, asked.append, raw=F); check(len(asked) == 2, "fixed, then back: a new episode")
quiet = []; P.choose(4, "worker", OPUS, F, tmp(), NOW, USE, quiet.append); check(not quiet, f"the router adds no second alarm for it: {quiet}")
HN.ADAPTERS["fake"] = {**FULL, "record": None}; X.setup_watch(R, asked.append, raw=F); check(len(asked) == 3 and "record" in asked[2], f"an adapter with a hole is said the same way: {asked[2:]}")
del HN.ADAPTERS["fake"]
stub = copy.deepcopy(C); stub["providers"]["agy"] = {"enabled": True}      # the shipped stub, only switched on
X.setup_watch(types.SimpleNamespace(**{**vars(R), "RUNS": tmp()}), asked.append, raw=stub, why=lambda: ""); check(len(asked) == 4 and "agy" in asked[3], "a stub with no table at all is alarmed too")
off = []; X.setup_watch(types.SimpleNamespace(**{**vars(R), "RUNS": tmp()}), off.append, raw=C, why=lambda: ""); check(not off, "the shipped config: no alarm")

# 5. the chosen harness cannot run -> Claude, ONE journal line
def moved(r): return [(e["detail"]["from"], e["detail"]["to"], e["detail"].get("why")) for e in FJ.read(runs=r, event="provider_moved")]
def go(answer, labels=OPUS, **k): r = tmp(); return X.worker(7, labels, ON, None, None, None, r, lambda: NOW, {"codex": lambda *a: answer}, USE, **k), moved(r)
for out, why in (("RESULT: LIMIT x", "limit"), ("RESULT: FAILED the Codex user check fails: codex login", "login"), ("RESULT: FAILED another Codex run is going", "busy"),
                 ("RESULT: FAILED Codex reported DONE but changed nothing", "task")):
    got, m = go((1, out)); check(got["claude"]["provider"] == "claude" and m == [("codex", "claude", why)], f"{why}: Claude runs it, one line: {got} {m}")
got, m = go((0, "RESULT: DONE x")); check("done" in got and m == [], "it ran: no line")
got, m = go((1, "RESULT: LIMIT x"), only="extra"); check("wait" in got and m == [("codex", "claude", "limit")], f"the extra slot: back to Claude's queue, one line: {m}")
r = tmp(); P.note_block("claude", "online", "governor", "stop", r, NOW); X.worker(7, OPUS, ON, None, None, None, r, lambda: NOW, {"codex": lambda *a: (1, "RESULT: LIMIT x")}, USE); check(moved(r) == [], "Claude may not start either: nothing moved")
got, m = go((0, ""), ["provider:agy", *OPUS], only="claude"); check(got["claude"]["provider"] == "claude" and m == [("agy", "claude", "adapter")], f"a task given to a harness with no adapter: {m}")
got, m = go((0, ""), ["provider:codex", *OPUS], only="claude"); check(got["claude"]["provider"] == "claude" and m == [("codex", "claude", "refused")], f"a task given to a harness that cannot take it now: {m}")

# the hooks: a launcher that breaks, and a review whose chosen harness has no way to run it yet
def fake_runner(cfg, **k):
    f = types.SimpleNamespace(CFG=cfg, RUNS=tmp(), said=[], now=lambda: "now", log_line=lambda t: f.said.append(t), log_to=lambda *a: None, tell_orchestrator=lambda t: f.said.append(t), lane_of=lambda l: "pack", fast_ok=lambda l: False,
                              pending_answer=lambda n: False, find_pr=lambda n: None, set_labels=lambda *a, **k: None, blip_until=lambda e: None, smart_start=lambda m: m)
    return f
def boom(*a): raise FileNotFoundError("no program")
P.usage_now, real_usage = (lambda *a, **k: USE), P.usage_now
X.RUN["codex"], real = boom, X.RUN["codex"]
f = fake_runner(ON); P.note_block("claude", "online", "governor", "stop", f.RUNS)
check(X.hook(f, {"number": 9, "labels": OPUS}, "opus", "medium", False, None) == {} and moved(f.RUNS) == [("codex", "claude", "error")], f"the launcher broke: the runner's own Claude start, one line: {moved(f.RUNS)}")
X.RUN["codex"] = real
V = copy.deepcopy(ON); V["providers"]["codex"]["roles"] = ["worker", "reviewer"]
f = fake_runner(V); P.note_record(9, "worker", {"provider": "claude", "mode": "online", "model": "opus", "effort": "high"}, f.RUNS)
plan = {"model": "opus", "effort": "high", "light": False}
check(X.review(f, 9, plan) == plan and [m[:2] for m in moved(f.RUNS)] == [("codex", "claude")], f"a review on Claude in place of the chosen harness: one line: {moved(f.RUNS)}")
P.usage_now = real_usage

# the page a new harness is built from names every item, step shape and the backup rule
doc = (HERE.parents[1] / "docs" / "agents" / "providers.md").read_text(encoding="utf-8").split("## Add a harness", 1)[-1]
check(all(f"`{i}`" in doc for i in (*HN.ITEMS, *HN.SHAPES)) and "harness.py" in doc and "backup" in doc, f"providers.md lists: {[i for i in (*HN.ITEMS, *HN.SHAPES) if f'`{i}`' not in doc]}")

print(f"{len(fails)} failed" if fails else "test_harness: OK"); sys.exit(bool(fails))
