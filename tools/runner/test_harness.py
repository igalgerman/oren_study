"""#6179: the harness contract (harness.py): one adapter per harness, a harness that lacks an item is never picked, a provider with no adapter is refused with one alarm
and never treated as Claude, Claude is the backup with one journal line. Seams: the registry, the pick (providers.py), the start (provider_run.worker / hook), the watchdog's check."""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import copy, sys, time, tomllib, types
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1] / ".claude" / "hooks")]
import codex_launch as CL, harness as HN, safety_box as B, providers as P, provider_run as X, factory_journal as FJ
import role_switch

fails = []
def check(ok, what):
    if not ok: fails.append(what); print("FAIL:", what)

C = tomllib.loads((HERE / "config.toml").read_text(encoding="utf-8"))
ON = copy.deepcopy(C); ON["role_routing"] = {r: "router" for r in P.ROLES}
NOW = 1_800_000_000.0
USE = {"claude": {"pct": 30, "reset": NOW + 3.5 * 86400}, "codex": {"pct": 0, "reset": NOW + 3.5 * 86400}, "fake": {"pct": 0, "reset": NOW + 3.5 * 86400}, "agy": {"pct": 0, "five": 0, "at": NOW}}
OPUS = ["pack", "model:opus", "effort:medium"]
def tmp(): return Path(tempfile.mkdtemp())

# 1. the registry: the stated list, for every harness; every reference names code that exists
want = {"start", "ask", "result", "error_class", "usage", "hard_stops", "permissions", "instructions", "record", "upkeep", "private_ok", "shapes"}
check(set(HN.ITEMS) == want and set(HN.ADAPTERS) == {"claude", "codex", "agy"}, f"the contract: {HN.ITEMS}")
for name, a in HN.ADAPTERS.items():
    check(HN.lacks(name) == [] and set(a) == (want if "one-shot" in a["shapes"] else want - {"ask"}), f"{name} has every item its step shapes need and no other")
    for item in set(a) - {"permissions", "private_ok", "shapes"}:
        for ref in a[item] if isinstance(a[item], tuple) else (a[item],): check(callable(HN.resolve(ref)), f"{name}.{item}: {ref} is real code")
check(set(HN.ADAPTERS["claude"]["shapes"]) == {"one-shot", "task", "resident"} and HN.ADAPTERS["codex"]["shapes"] == ("one-shot", "task") and HN.ADAPTERS["agy"]["shapes"] == ("task",), "the step shapes each has today")
check(HN.ADAPTERS["claude"]["private_ok"] is True and HN.ADAPTERS["codex"]["private_ok"] is HN.ADAPTERS["agy"]["private_ok"] is False, "private data: Claude only")
check(set(HN.STEP_SHAPE) == set(C["role_routing"]) - set(role_switch.RESIDENT) and {k for k, v in HN.STEP_SHAPE.items() if v == "task"} == set(P.ROLES), "every row of [role_routing] has a shape; a role that stays is codex_role.py's")

# a third harness = one adapter + its config table; nothing else in the router changes
ended = []
def fake_start(n, e, c): ended.append(e["model"]); return 0, "RESULT: DONE https://g/pull/3"
holds = {"now": lambda: []}      # what the fake's own hard-stop check answers
sys.modules["fake_cli"] = types.SimpleNamespace(start=fake_start, hard_stops=lambda: holds["now"](), usage=lambda runs=None: {"pct": 12, "at": NOW}, result=lambda rc, out: out.split("DONE ")[1] if "DONE " in out else None, error_class=lambda rc, out: ("login", "sign in"))
FULL = {**HN.ADAPTERS["codex"], **{k: f"fake_cli:{k}" for k in ("start", "usage", "result", "error_class", "hard_stops")}, "permissions": {"local": "deny-all"}}
F = copy.deepcopy(ON); F["providers"]["codex"]["enabled"] = False
F["providers"]["fake"] = {"enabled": True, "local": True, "roles": ["worker", "reviewer", "tester"], "models": {"sol": ["low", "medium"]}, "permissions": {"local": "deny-all"}}
def pick(role="worker", labels=(*OPUS, "provider:fake")): return P.pick(F, role, labels, {}, USE, NOW)["provider"]
HN.ADAPTERS["fake"] = FULL
check(pick() == "fake" and X.others(F) == {"codex", "agy", "fake"} and X.claude_side(F) == {"claude"}, "a full adapter: the harness is picked")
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

# 3. #6182: a harness whose hard-stop check does not pass is never started: Claude does the step, ONE alarm until the check passes again
HN.ADAPTERS["fake"] = FULL
def fake_run(r, at=NOW, only="", said=None): return X.worker(5, [*OPUS, "provider:fake"], F, said.append if said is not None else None, None, None, r, lambda: at, HN.starts(), USE, only=only)
def broke(): raise OSError("secret-path")
def busy(): raise B.Busy("another Fake run is going: one at a time")
for answer, word in ((lambda: ["closed 1", "sandbox closes the rest"], "closed 1; sandbox closes the rest"), (broke, "OSError"), (lambda: None, "no answer"), (lambda: True, "no answer"), (lambda: "", "no answer")):
    holds["now"], ended[:], r, said = answer, [], tmp(), []
    got = fake_run(r, said=said); b = P.state(r)["blocks"]["fake/local"]
    check(got["claude"]["provider"] == "claude" and not ended and b["kind"] == "unsafe", f"not started, Claude does it ({word}): {got} {b}")
    check(len(said) == 1 and "fake" in said[0].lower() and word in said[0] and "secret-path" not in said[0], f"one alarm that names it: {said}")
    check([(e["detail"]["from"], e["detail"]["to"], e["detail"]["why"]) for e in FJ.read(runs=r, event="provider_moved")] == [("fake", "claude", "unsafe")], "one journal line")
    check(P.pick(F, "worker", [*OPUS, "provider:fake"], P.state(r), USE, NOW + 60)["provider"] == "claude", "the next task does not try it either")
    fake_run(r, NOW + 7200, said=said); fake_run(r, NOW + 14400, "extra", said); check(len(said) == 1 and not ended, f"still failing on later tries: no second alarm: {said}")
    holds["now"] = busy; fake_run(r, NOW + 21600, said=said); check(len(said) == 1 and not ended and P.state(r)["blocks"]["fake/local"]["kind"] == "busy" and P.state(r).get("unsafe"), "busy proves nothing: no start, no alarm, the episode goes on")
    holds["now"] = lambda: []; got = fake_run(r, NOW + 28800, said=said); check("done" in got and ended and not P.state(r).get("unsafe"), f"it passes again: the harness works, the episode is over: {got}")
    holds["now"] = answer; fake_run(r, NOW + 36000, said=said); check(len(said) == 2, "a new episode is a new alarm")
holds["now"], r, said = (lambda: []), tmp(), []
fake_run(r, said=said); check(not said and "unsafe" not in P.state(r), "a check that passes says nothing")
# Codex: its real check decides (which of its checks: test_codex_linux.py), and the 30-minute refusal alarm does not repeat this one
r, said, real_stops = tmp(), [], CL.hard_stops
CL.hard_stops = lambda: ["runs as the Codex user"]
try: got = X.worker(6, [*OPUS, "provider:codex"], ON, said.append, None, None, r, lambda: NOW, HN.starts(), USE)
finally: CL.hard_stops = real_stops
check(got["claude"]["provider"] == "claude" and len(said) == 1 and "runs as the Codex user" in said[0], f"Codex goes through the same gate: {got} {said}")
G = types.SimpleNamespace(RUNS=r, CFG=ON, log_line=said.append, now=lambda: "now", lane_of=lambda l: "pack", fast_ok=lambda l: False)
P.gated, real_gate = (lambda *a, **k: {}), P.gated
for at in (60, 1900, 3500): X.refusal_watch(G, [{"number": 8, "labels": ["ready-for-agent", *OPUS]}], said.append, NOW + at, USE)
P.gated = real_gate
check(len(said) == 1, f"one alarm for one cause: {said}")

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
stub = copy.deepcopy(C); stub["providers"]["opencode"] = {"enabled": True}      # the shipped stub, only switched on
X.setup_watch(types.SimpleNamespace(**{**vars(R), "RUNS": tmp()}), asked.append, raw=stub, why=lambda: ""); check(len(asked) == 4 and "opencode" in asked[3], "a stub with no table at all is alarmed too")
off = []; X.setup_watch(types.SimpleNamespace(**{**vars(R), "RUNS": tmp()}), off.append, raw=C, why=lambda: ""); check(not off, "the shipped config: no alarm")

# 5. the chosen harness cannot run -> Claude, ONE journal line
def moved(r): return [(e["detail"]["from"], e["detail"]["to"], e["detail"].get("why")) for e in FJ.read(runs=r, event="provider_moved")]
def go(answer, labels=OPUS, **k): r = tmp(); return X.worker(7, labels, ON, None, None, None, r, lambda: NOW, {"codex": lambda *a: answer}, USE, **k), moved(r)
for out, why in (("RESULT: LIMIT x", "limit"), ("RESULT: FAILED the Codex user check fails: codex login", "login"), ("RESULT: FAILED another Codex run is going", "busy"),
                 ("RESULT: FAILED Codex reported FAILED", "task")):
    got, m = go((1, out)); check(got["claude"]["provider"] == "claude" and m == [("codex", "claude", why)], f"{why}: Claude runs it, one line: {got} {m}")
got, m = go((1, "RESULT: FAILED Codex reported DONE but changed nothing")); check("wait" in got and m == [], f"#6755: nothing to change: a decision, not another harness: {got} {m}")
got, m = go((0, "RESULT: DONE x")); check("done" in got and m == [], "it ran: no line")
got, m = go((1, "RESULT: LIMIT x"), only="extra"); check("wait" in got and m == [("codex", "claude", "limit")], f"the extra slot: back to Claude's queue, one line: {m}")
r = tmp(); P.note_block("claude", "online", "governor", "stop", r, NOW); X.worker(7, OPUS, ON, None, None, None, r, lambda: NOW, {"codex": lambda *a: (1, "RESULT: LIMIT x")}, USE); check(moved(r) == [], "Claude may not start either: nothing moved")
got, m = go((0, ""), ["provider:opencode", *OPUS], only="claude"); check(got["claude"]["provider"] == "claude" and m == [("opencode", "claude", "adapter")], f"a task given to a harness with no adapter: {m}")
got, m = go((0, ""), ["provider:codex", *OPUS], only="claude"); check(got["claude"]["provider"] == "claude" and m == [("codex", "claude", "refused")], f"a task given to a harness that cannot take it now: {m}")

# the hooks: a launcher that breaks, and a review whose chosen harness does not finish it
def fake_runner(cfg, **k):
    f = types.SimpleNamespace(CFG=cfg, RUNS=tmp(), said=[], now=lambda: "now", log_line=lambda t: f.said.append(t), log_to=lambda *a: None, tell_orchestrator=lambda t: f.said.append(t), lane_of=lambda l: "pack", fast_ok=lambda l: False,
                              pending_answer=lambda n: False, find_pr=lambda n: None, set_labels=lambda *a, **k: None, issue_by_number=lambda n: {"body": ""}, blip_until=lambda e: None, smart_start=lambda m: m, **k)
    return f
def boom(*a): raise FileNotFoundError("no program")
LIVE = {**USE, "agy": {**USE["agy"], "at": time.time()}}      # these cases run on the real clock: the agy reading is fresh on it, on any date (#6186)
P.usage_now, real_usage = (lambda *a, **k: LIVE), P.usage_now
X.RUN["codex"], real = boom, X.RUN["codex"]
f = fake_runner(ON); P.note_block("claude", "online", "governor", "stop", f.RUNS)
check(X.hook(f, {"number": 9, "labels": OPUS}, "opus", "medium", False, None) == {} and moved(f.RUNS) == [("codex", "claude", "error")], f"the launcher broke: the runner's own Claude start, one line: {moved(f.RUNS)}")
X.RUN["codex"] = real
# #6185 agy opened a PR: it has no fix rounds of its own, so the task is a ready one of Claude's lanes again (they find the PR: review, fixes, merge); a Codex PR stays with codex_auto.py
AG = copy.deepcopy(ON); AG["providers"]["agy"]["enabled"] = True
for name, want in (("agy", {"ready-for-agent"}), ("codex", {"hand"})):
    for extra in (False, True):
        now_l = {"hand"} if extra else {"in-progress"}
        def labels(n, add=(), remove=()): now_l.difference_update(remove); now_l.update(add); return True
        def ran(n, e, c): now_l.add("hand"); return 0, "RESULT: DONE https://g/pull/8"      # codex_task.py sets it itself
        f = fake_runner(AG, stat=lambda *a, **k: None); f.set_labels = labels; extra and X.begin_extra(9, f.RUNS); keep, X.RUN[name] = X.RUN[name], ran
        if not extra: P.note_block("claude", "online", "limit", "x", f.RUNS)
        try: got = X.hook(f, {"number": 9, "labels": ["model:sonnet", f"provider:{name}"]}, "sonnet", "medium", False, None)
        finally: X.RUN[name] = keep
        check("https://g/pull/8" in got["text"] and now_l == want and not X.is_extra(9, f.RUNS) and P.record(9, f.RUNS)["implementer"]["provider"] == name, f"{name}, extra {extra}: {got} {now_l}")
        check(P.NAMES[name] in got["text"], f"the end text names it: {got}")
    # its run died after it opened the PR: the same end, and the record names the right provider
    f = fake_runner(AG, pid_alive=lambda p: False, FileLock=lambda k: types.SimpleNamespace(held_by_other=lambda: False)); f.find_pr = lambda n: 8; now_l = {"hand"}; f.set_labels = labels
    def dies(n, e, c): raise KeyboardInterrupt
    X.begin_extra(9, f.RUNS); keep, X.RUN[name] = X.RUN[name], dies
    try: X.worker(9, ["model:sonnet", f"provider:{name}"], AG, None, None, None, f.RUNS, time.time, None, LIVE, only="extra")
    except KeyboardInterrupt: pass
    finally: X.RUN[name] = keep
    X.sweep(f, time.time() + 7200)
    check(now_l == want and P.record(9, f.RUNS)["implementer"]["provider"] == name and not X.is_extra(9, f.RUNS), f"{name}, a dead run with a PR: {now_l} {P.record(9, f.RUNS)}")
V = copy.deepcopy(ON); V["providers"]["codex"]["roles"] = ["worker", "reviewer"]
f = fake_runner(V, REPO="o/r", cur_repo=lambda: "o/r", VIA={}, staged_call=lambda kind, n, fn, *a: fn(*a), REVIEW_REPORT="", review_colours=lambda *a: "", LIGHT_REVIEW="", NO_POLISH="")
P.note_record(9, "worker", {"provider": "claude", "mode": "online", "model": "opus", "effort": "high"}, f.RUNS)
plan = {"model": "opus", "effort": "medium", "light": False}
real_unsafe, X.HN.unsafe = X.HN.unsafe, lambda name: []      # its hard stops hold: this machine has no Codex
real_judge, X.codex_judge = X.codex_judge, lambda *a: (1, "RESULT: LIMIT x")
check(X.review(f, 9, 77, "a" * 40, "", plan, f.said.append) is None and moved(f.RUNS) == [("codex", "claude", "limit")], f"a review on Claude in place of the chosen harness: one line: {moved(f.RUNS)} {f.said}")
X.codex_judge, X.HN.unsafe = real_judge, real_unsafe
P.usage_now = real_usage

# the page a new harness is built from names every item, step shape and the backup rule
doc = (HERE.parents[1] / "docs" / "agents" / "providers.md").read_text(encoding="utf-8").split("## Add a harness", 1)[-1]
check(all(f"`{i}`" in doc for i in (*HN.ITEMS, *HN.SHAPES)) and "harness.py" in doc and "backup" in doc, f"providers.md lists: {[i for i in (*HN.ITEMS, *HN.SHAPES) if f'`{i}`' not in doc]}")

print(f"{len(fails)} failed" if fails else "test_harness: OK"); sys.exit(bool(fails))
