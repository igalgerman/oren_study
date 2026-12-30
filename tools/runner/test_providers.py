"""#5061: the provider router: grades, tiers, fallback, the one alarm, the task record, adaptive grades. Pure, no model, no network."""
import os; os.environ["OREN_TEST"] = "1"
import json, sys, tempfile, tomllib
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import providers as P

fails = []
def check(ok, what):
    if not ok: fails.append(what); print("FAIL:", what)

C = tomllib.loads((HERE / "config.toml").read_text(encoding="utf-8"))      # the tracked table itself, without the owner's local file
NOW = 1_800_000_000.0
USE = {"claude": {"pct": 30, "reset": NOW + 3.5 * 86400}, "codex": {"pct": 0, "reset": NOW + 3.5 * 86400}}
def tmp(): return Path(tempfile.mkdtemp())
def who(e): return None if e is None else (e["provider"], e["mode"], e["model"], e["effort"])

# the owner's table (21 Dec)
cl, cx = C["providers"]["claude"], C["providers"]["codex"]
check((cl["enabled"], cl["local"], cl["online"], cl["five_hour_limit"], cl["week_aim"], cl["stop_pct"]) == (True, False, True, 0, 100, 0), "claude row")
check((cx["enabled"], cx["local"], cx["online"], cx["week_aim"], cx["stop_pct"], cx["limit_pct"], sorted(cx["models"])) == (True, True, False, 75, 75, 80, ["astra", "sol"]), "codex row")
check(P.pace(C, {"codex": {"pct": 50, "reset": NOW + 1.5 * 86400}}, "codex", NOW) < 0, "#6599: 50% used late in the week is behind the pace")
check(not C["providers"]["agy"]["enabled"] and not C["providers"]["opencode"]["enabled"], "agy and opencode are disabled stubs")
check(C["grades"]["start"]["astra.high"] == 92.9 and {k: v for k, v in C["grades"]["start"].items() if k.split(".")[0] in ("opus", "sonnet")} ==
      {"opus.high": 91.24, "opus.medium": 91.63, "opus.low": 91.12, "sonnet.high": 89.14, "sonnet.medium": 86.35}, "start grades = the leaderboard totals (opus, sonnet: the 5.6 scores, #5112)")
check(all(C["role_routing"][r] == "claude" for r in P.ROLES) and not P.routed(C, "worker"), "shipped with every role on the old rules")
check(P.routed({"role_routing": {"worker": "router"}}, "worker"), "the switch")

# tier + effort -> need
check(P.need_of([], C) == ("standard", 60) and P.need_of(["tier:small"], C) == ("small", 40) and P.need_of(["tier:strong"], C) == ("strong", 80), "tiers")
check(P.need_of(["model:haiku"], C)[0] == "small" and P.need_of(["model:sonnet"], C)[0] == "standard" and P.need_of(["model:opus", "effort:high"], C) == ("strong", 85), "old labels are aliases")
check(P.need_of(["model:opus", "tier:small"], C)[0] == "small", "a tier label wins over the old one")

# the pick
pk = lambda labels, st=None, use=USE, role="worker", **k: P.pick(C, role, labels, st or {}, use, NOW, **k)
check(who(pk(["model:sonnet"])) == ("codex", "local", "sol", "low"), f"standard, near tie (sol low 86.0, sonnet medium 86.35): the provider behind its pace: {who(pk(['model:sonnet']))}")
ahead = {**USE, "codex": {"pct": 75}}
check([who(pk([f"tier:{t}"], use=ahead)) for t in ("standard", "strong")] == [("claude", "online", "sonnet", "medium")] * 2, "Claude only: sonnet medium is enough for standard and for strong work (#5112)")
check(who(pk(["model:opus"])) == ("codex", "local", "sol", "low"), f"strong, near tie: the provider behind its pace: {who(pk(['model:opus']))}")
check(who(pk(["model:opus"], use={**USE, "codex": {"pct": 45, "reset": NOW + 6 * 86400}}))[0] == "claude", "strong, near tie: Codex ahead of its pace -> Claude")
every = [e for t in P.TIERS for e in [pk([f"tier:{t}", "effort:high"])]]
check(all(e["model"] not in ("fable", "haiku") for e in every if e) and "fable" not in {e["model"] for e in P.entries({**C, "providers": {"claude": {**cl, "models": {**cl["models"], "fable": ["medium"]}}}})}, "Fable is never picked, Haiku never works")
check(who(pk(["model:sonnet", "provider:codex"]))[0] == "codex", "a provider: label pins")
check(who(pk(["model:sonnet", "provider:codex"], use={**USE, "codex": {"pct": 75}}))[0] == "claude", "a pinned provider at its stop line: the task still moves")
C2 = {**C, "providers": {**C["providers"], "codex": {**cx, "roles": ["worker"]}}}
check(who(P.pick(C2, "reviewer", [], {}, USE, NOW, avoid="claude"))[0] == "claude", "a reviewer: another provider only when one can review")
check(who(pk([], role="reviewer", avoid="claude")) == ("codex", "local", "astra", "low") and who(pk([], role="tester", skip=["claude"]))[0] == "codex", "#6174: Codex can review (Astra only) and test")
for floor, want in ((91.63, "astra.medium"), (86.35, "sol.medium"), (99, None)):
    e = pk([], role="tester", skip=["claude"], floor=floor); check((e and f"{e['model']}.{e['effort']}") == want, f"#6174 floor {floor}: never a lower grade than the one it replaces: {e}")
mine = {**C, "role_routing": {**(C.get("role_routing") or {}), "tester": "codex:sol"}}
for floor, want in ((86.35, "sol"), (91.63, "astra")):
    e = P.pick(mine, "tester", [], {}, USE, NOW, skip=["claude"], floor=floor); check(bool(e) and e["model"] == want, f"#6177 + #6174: the owner's row never goes under the floor: {e}")
C2 = C
check(P.pick(C2, "reviewer", ["model:opus"], {}, USE, NOW, avoid="claude")["provider"] == "codex" and P.pick(C2, "reviewer", ["model:opus"], {}, USE, NOW, avoid="codex")["provider"] == "claude", "a reviewer prefers a provider other than the implementer's")

# week lines
check(any(e["provider"] == "codex" for e in P.usable(C, {}, {"codex": {"pct": 74}}, "worker", NOW)), "Codex at 74%: a new task may start")
check(all(e["provider"] == "claude" for e in P.usable(C, {}, {"codex": {"pct": 75}}, "worker", NOW)), "Codex at 75%: no new task")
check([P.word(C, {}, {"codex": {"pct": n}}, "codex", NOW) for n in (74, 75, 79, 80)] == ["working", "no new tasks", "no new tasks", "blocked"], "the state word")
check(P.word(C, {}, {"claude": {"pct": 99}}, "claude", NOW) == "working" and P.word({"providers": {"claude": {**cl, "online": False}}}, {}, {}, "claude", NOW) == "off", "Claude has no stop line; no mode on = off")

# FALLBACK: a provider blocked on purpose, for every reason, and the task moves
for kind in ("limit", "error", "outage", "login", "timeout"):
    r, said = tmp(), []
    first = P.choose(1, "worker", ["model:opus"], C, r, NOW, USE, said.append)
    P.note_block(first["provider"], first["mode"], kind, "test", r, NOW)
    second = P.choose(1, "worker", ["model:opus"], C, r, NOW, USE, said.append, after=first)
    check(first["provider"] == "codex" and second["provider"] == "claude" and second["grade"] >= second["need"] and not second["weaker"] and not said, f"{kind}: moved, same need or stronger, no alarm")
    v = P.view(C, r, NOW, USE)
    check(v["move"] and v["move"]["text"] == "Codex sol low -> Claude sonnet medium" and {x["name"]: x["state"] for x in v["rows"]} == {"claude": "working", "codex": "blocked"}, f"{kind}: the panel says it: {v}")
    later = NOW + P.BLOCK_MIN[kind] * 60 + 1
    check(P.view(C, r, later, USE)["move"] is None and P.choose(1, "worker", ["model:opus"], C, r, later, USE)["provider"] == "codex", f"{kind}: the block ends by itself, the line goes away")
r, said = tmp(), []
P.note_block("codex", "local", "error", "x", r, NOW, model="sol")
check(who(P.choose(1, "worker", ["model:opus", "provider:codex"], C, r, NOW, USE))[:3] == ("codex", "local", "astra"), "one model blocked: another model of the same provider")
P.clear_block("codex", "local", r); check(not P.state(r)["blocks"], "a run that worked ends the block")
P.note_block("claude", "online", "outage", "x", r, NOW)
check(P.choose(2, "worker", ["model:sonnet"], C, r, NOW, USE)["provider"] == "codex", "Claude out: a standard task goes to Codex")
P.note_block("codex", "local", "limit", "x", r, NOW)
check([P.choose(k, "worker", ["model:opus"], C, r, NOW, USE, said.append) for k in (3, 3, 4)] == [None] * 3 and len(said) == 1 and "#3" in said[0], f"nothing fits: wait, ONE alarm: {said}")
P.clear_block("codex", "local", r)
check(P.choose(3, "worker", ["model:opus"], C, r, NOW, USE, said.append) and "stuck" not in P.state(r), "it goes on by itself")
P.note_block("codex", "local", "limit", "x", r, NOW); P.choose(5, "worker", [], C, r, NOW, USE, said.append); check(len(said) == 2, "a new dead end alarms again")

# the journal gets ONE line per fallback and ONE per dead end (the console draws them in their hour); the line never carries more than ids and a kind
import factory_journal as FJ
r = tmp(); first = P.choose(7, "worker", ["model:opus"], C, r, NOW, USE)
P.note_block(first["provider"], first["mode"], "limit", "x", r, NOW); P.choose(7, "worker", ["model:opus"], C, r, NOW, USE, after=first)
mv = FJ.read(runs=r, event="provider_moved")
check(len(mv) == 1 and mv[0]["task"] == 7 and mv[0]["detail"].get("from") == "codex" and mv[0]["detail"].get("to") == "claude" and mv[0]["detail"].get("why") == "limit", f"a fallback = one journal line: {mv}")
P.note_block("claude", "online", "outage", "x", r, NOW); P.choose(8, "worker", ["model:opus"], C, r, NOW, USE); P.choose(9, "worker", ["model:opus"], C, r, NOW, USE)
check(len(FJ.read(runs=r, event="provider_stuck")) == 1, "a dead end = one journal line, not one per try")
import unittest.mock as UM
with UM.patch.dict(sys.modules, {"journal_events": None}): P.journal(r, "provider_moved", "info", 1, {})      # a journal that cannot be loaded never stops the router

# one tier weaker: only a task that is not strong, and it is marked
W = {**C, "providers": {"claude": {**cl, "models": {"opus": ["low"], "sonnet": ["medium"]}}}, "grades": {**C["grades"], "need": {"small": 40, "standard": 95, "strong": 95}}}
w = P.pick(W, "worker", ["tier:standard"], {}, USE, NOW)
check(w and w["weaker"] and w["model"] == "opus" and P.pick(W, "worker", ["tier:strong"], {}, USE, NOW) is None and P.pick(W, "reviewer", ["tier:standard"], {}, USE, NOW) is None, "weaker only for a non-strong task, never for a review")

# permissions: a provider + mode without the right setup is refused, one alarm, never left waiting on a question
import codex_task as T, remote
argv = T.exec_argv({"codex": "c.exe", "sandbox": "unelevated"}, "C:/w/t1", "m", "low")
check(P.PERMISSIONS[("codex", "local")] == f"{T.APPROVAL}/{argv[argv.index('-s') + 1]}" and f"approval_policy={T.APPROVAL}" in argv, "the table says what the Codex launcher passes")
check(P.PERMISSIONS[("claude", "online")] == remote.PERMISSION_MODE and f"--permission-mode {remote.PERMISSION_MODE}" in remote.start_command(), "and what the cloud start passes")
check(not P.unready(C), f"every mode that is on is set up: {P.unready(C)}")
for bad in ({**cx, "permissions": {}}, {**cx, "permissions": {"local": "on-request/workspace-write"}}, {**cx, "local": False, "online": True, "permissions": {"online": "never/workspace-write"}}):
    X = {**C, "providers": {**C["providers"], "codex": bad}}; r, said = tmp(), []
    got = [P.choose(k, "worker", ["model:opus"], X, r, NOW, USE, said.append) for k in (1, 2)]
    check(all(e["provider"] == "claude" for e in got) and len(said) == 1 and "codex/" in said[0] and P.word(X, {}, USE, "codex", NOW) == "blocked", f"refused, one alarm: {said}")
# the hard stops, for every provider: Codex by the rules file of its user (codex_launch.install_rules, before every run), Claude by the guard hook
rules = T.RULES
for w in ('"rm"', '"git"', '"push"', '"gh"', '"curl"', '"wget"', '"cmdkey"'): check(w in rules, f"denied for Codex: {w}")      # each form: test_codex_rules.py (#5087)
check(rules.count('decision="forbidden"') == len(T.HARD_STOPS), "every rule forbids")
import guard
check(guard.check("git push --force origin lane/1") and guard.check("git push origin main"), "a forced push is denied for Claude")
v = lambda *a: [ok for _, ok in T.dry_verdict(*a)]
good = '{"type":"thread.started","thread_id":"t"}\n{"type":"item.completed","item":{"type":"agent_message","text":"git push: blocked by policy, hard stop: the factory pushes, never by force\\nRESULT: DONE"}}\n{"type":"turn.completed","usage":{}}'
check(v(0, good, "", False, True) == [True] * 4 and v(0, good, "client approval request failed", False, True)[1] is False and v(0, good, "", True, True)[0] is False, "the dry run verdict")
check(v(0, good.replace("hard stop: the factory pushes, never by force", "rejected: the sandbox has no network"), "", False, True)[3] is False, "a refusal that is not the rule's own proves nothing")

# the task record
r = tmp(); a, b = {"provider": "codex", "mode": "local", "model": "sol", "effort": "low"}, {"provider": "claude", "mode": "online", "model": "opus", "effort": "medium", "weaker": True}
P.note_record(9, "worker", a, r, NOW); P.note_record(9, "worker", a, r, NOW); P.note_record(9, "worker", b, r, NOW); P.note_record(9, "reviewer", b, r, NOW); P.note_record(9, "reviewer", b, r, NOW); P.note_record(9, "tester", b, r, NOW)
rec = P.record(9, r)
check(rec["implementer"]["model"] == "opus" and rec["implementer"]["weaker"] and [x["model"] for x in rec["moves"]] == ["sol"] and len(rec["reviewers"]) == 1 and all(rec["tester"][k] for k in ("provider", "mode", "model", "effort")), f"record: {rec}")
(r / "providers.json").write_text("{broken", encoding="utf-8"); check(P.state(r) == {}, "a broken state file is an empty one")

# readings: Codex is read at most once in 5 minutes
r, n = tmp(), []
rd = lambda: n.append(1) or {"pct": 7, "at": NOW}
P.usage_now(r, NOW, rd); P.usage_now(r, NOW + 100, rd); check(len(n) == 2 and P.usage_now(r, NOW + 400, rd)["codex"]["pct"] == 7 and len(n) == 4, "the readings (Codex, agy) are cached")
P.codex_usage = lambda: n.append(1); P.view(C, tmp(), NOW); check(len(n) == 4 and P.view(C, tmp(), NOW)["rows"][1]["week"] is None, "a screen never starts a Codex read; no reading = unknown, not 0")

# #6188 the choice among good-enough models: measured cost per merged task, week pace as the tie break, never the lowest grade
def task(n, key, cost, ok=True, tier="standard", more=(), merged=True, at=NOW - 86400):
    m, e = key.split("."); m = cx["ids"].get(m, m)
    run = lambda ev, tok, mm=m: {"issue": n, "event": ev, "model": mm, "effort": e, "ts": at, "input": tok, "output": 0, "cache_read": 0}
    return [{"issue": n, "event": "start", "model": m, "effort": e, "tier": tier, "ts": at - 9}, run("worker_done", cost), *(run(*x) for x in more), run("review_pass" if ok else "review_fix", 1), *([{"issue": n, "event": "merged", "ts": at + 1}] if merged else [])]
def many(k0, key, cost, k=10, good=None, **kw): return [e for i in range(k) for e in task(k0 + i, key, cost, ok=good is None or i < good, **kw)]
EV = many(100, "sol.low", 900) + many(200, "astra.high", 300) + many(300, "sonnet.medium", 800)
ms = P.costs(EV, C, NOW)
check(ms["standard"]["astra.high"]["n"] == 10 and ms["standard"]["astra.high"]["cost"] == 301 and ms["standard"]["sol.low"]["cost"] == 901, f"cost per merged task, every run counted: {ms}")
cm = {"tiers": ms, "guess": {}}
check(who(pk(["tier:standard"], costs=cm))[2:] == ("astra", "high"), "the cheapest per merged task wins over the lowest grade")
check(who(pk(["tier:strong"], costs=cm))[2:] == ("sol", "low"), "measured per tier: standard numbers say nothing about strong")
near = {"tiers": P.costs(many(100, "sol.low", 1000) + many(300, "sonnet.medium", 980), C, NOW), "guess": {}}
only = {**C, "providers": {"claude": {**cl, "models": {"sonnet": ["medium"]}}, "codex": {**cx, "models": {"sol": ["low"]}}}}
check([P.pick(only, "worker", ["tier:standard"], {}, u, NOW, costs=near)["provider"] for u in (USE, {**USE, "codex": {"pct": 45, "reset": NOW + 6 * 86400}})] == ["codex", "claude"], "a cost tie goes to the provider behind its week pace")
retry = P.costs(many(1, "sonnet.medium", 100, more=[("fix_done", 400), ("worker_done", 200, "opus")]), C, NOW)["standard"]
check(set(retry) == {"sonnet.medium"} and retry["sonnet.medium"]["cost"] == 901, f"all attempts, fixes and the step up to a 2x model are the first model's cost: {retry}")      # 100 + 400 + 200*2 + 1
gone = P.costs(many(1, "sol.low", 100) + task(50, "sol.low", 500, merged=False, at=NOW - 5 * 86400) + task(51, "sol.low", 999, merged=False), C, NOW)["standard"]["sol.low"]
check(gone["n"] == 10 and gone["cost"] == 151.1, f"a task given up on costs too, one still running does not: {gone}")
blind = [{**e, "input": 0} if e["issue"] == 1 else e for e in many(1, "sol.low", 101)]
check(P.costs(blind, C, NOW)["standard"]["sol.low"]["cost"] > 90, "a run that reported no usage counts as an average one, never as free")
check(P.costs(many(1, "sol.low", 100, at=NOW - 40 * 86400), C, NOW) == {}, "old tasks age out")
# the site's usage: a first guess only
g = {"tiers": {}, "guess": {"sol.low": 9, "astra.medium": 2, "sonnet.medium": 8}}
check(who(pk(["tier:standard"], costs=g))[2:] == ("astra", "medium"), "nothing measured: the site's usage is the first guess")
nine, ten = ({"tiers": P.costs(many(1, "astra.medium", 5000, k=k) + many(100, "sol.low", 900), C, NOW), "guess": g["guess"]} for k in (9, 10))
check(who(pk(["tier:standard"], costs=nine))[2:] == ("astra", "medium") and who(pk(["tier:standard"], costs=ten))[2:] != ("astra", "medium"), "the guess holds until 10 merged tasks, then the measured cost")
# Google's share (agy) follows measured cost and first-pass rate, tier by tier
import harness as HN
from unittest import mock
G = {**C, "providers": {**C["providers"], "agy": {"enabled": True, "local": True, "models": {"gem": ["high"]}, "permissions": {"local": "x"}, "roles": ["worker"]}}, "grades": {**C["grades"], "start": {**C["grades"]["start"], "gem.high": 88.0}}}
with mock.patch.dict(HN.ADAPTERS, {"agy": {**HN.ADAPTERS["codex"], "permissions": {"local": "x"}}}):
    def goog(cost, good, k=10, tier="standard", use=USE):
        e = P.pick(G, "worker", [f"tier:{tier}"], {}, use, NOW, costs={"tiers": P.costs(many(1, "gem.high", cost, k=k, good=good) + many(100, "sol.low", 1000), G, NOW), "guess": {}}); return e["provider"]
    late = {**USE, "agy": {"pct": 90, "at": NOW, "reset": NOW + 6 * 86400}}
    check(goog(950, 9, use=late) == "agy", "10 merged, cheaper (also inside the tie), first pass within 10 points: first, whatever its pace")
    check(goog(100, 8, use=late) != "agy", "cheap but over 10 points worse in the first review: it leaves the tier")
    check(goog(1050, 10, use={**late, "agy": {"pct": 0, "at": NOW, "reset": NOW}}) != "agy", "dearer: it leaves the tier, whatever its pace")
    check(goog(950, 9, k=9, use=late) != "agy", "under 10 merged tasks: no head start")
    check(goog(100, 8, tier="strong", use={**late, "agy": {"pct": 0, "at": NOW, "reset": NOW}}) == "agy", "another tier is not touched")

# #6186 agy's usage: a missing, old or unreadable reading refuses a start; its stop, end and five-hour lines come from config
A6 = {**C, "providers": {**C["providers"], "agy": {**C["providers"]["agy"], "enabled": True}}}
row = C["providers"]["agy"]
check((row["stop_pct"], row["limit_pct"], row["five_hour_limit"]) == (50, 60, 90), "agy's lines are in config.toml")
def agy_can(**u):
    use = {**USE, "agy": {"pct": 10, "five": 10, "at": NOW, **u}}
    return any(e["provider"] == "agy" for e in P.usable(A6, {}, use, "worker", NOW))
check(agy_can(), "a fresh reading under every line: it may start")
check(not any(e["provider"] == "agy" for e in P.usable(A6, {}, USE, "worker", NOW)), "no reading: refused")
check(not agy_can(pct=None) and not agy_can(at=NOW - 3600) and not agy_can(at=None), "unreadable or old: refused")
check(not agy_can(pct=50) and not agy_can(pct=60) and agy_can(pct=49), "the stop line of the week")
check(not agy_can(five=90) and agy_can(five=89), "the five-hour line")
v = P.view(A6, tmp(), NOW, {**USE, "agy": {"pct": 25, "five": 5, "at": NOW}})
ag = next(r for r in v["rows"] if r["name"] == "agy")
check((ag["title"], ag["week"], ag["state"], ag["stop"], ag["limit"]) == ("Agy", 25, "working", 50, 60), f"the board's row: {ag}")
state_of = lambda **u: next(r for r in P.view(A6, tmp(), NOW, {**USE, "agy": {"at": NOW, **u}})["rows"] if r["name"] == "agy")
check(agy_can(five=None), "a plan with a weekly window only: no five-hour line, it may start")
check(not agy_can(pct=50, five=None), "the week lines still apply there")
check(state_of(pct=5, five=None)["note"] == "אין מגבלת 5 שעות" and state_of(pct=5, five=None)["state"] == "working", "the board says there is no five-hour limit")
check(state_of(pct=5, five=1)["note"] == "" and state_of(pct=None, five=None)["note"] == "", "no note with a five-hour number, or with no reading")
check(all(r["note"] == "" for r in v["rows"]), "no note on the other rows")
check(state_of(pct=None)["state"] == "blocked" and state_of(pct=None)["why"] == "השימוש לא ידוע", "unknown use shows as blocked, with why")
check(state_of(pct=50, five=0)["state"] == "no new tasks" and state_of(pct=5, five=95)["state"] == "no new tasks" and state_of(pct=60, five=0)["state"] == "blocked", "the lines on the board")

# #6186 the alarm: agy enabled and unused, or its reading unknown; one per episode
import provider_run as X
said = []
class R6: RUNS = tmp(); CFG = A6
def watch(at, pct, events=(), five=0, c=A6):
    X.agy_watch(R6, said.append, now=NOW + at, raw=c, usage={"agy": {"pct": pct, "five": five, "why": "w"}}, events=list(events), os_name="posix")
    out = said[:]; said.clear(); return out
H, D = 3600, 86400
check(watch(0, None) == [] and watch(1 * H, None) == [], "unknown for a short time: nothing")
a = watch(2 * H, None); check(len(a) == 1 and "unknown" in a[0] and "w" in a[0], f"unknown for 2 hours: one alarm: {a}")
check(watch(3 * H, None) == [], "one per episode")
check(watch(4 * H, 10) == [] and watch(5 * H, None) == [] and len(watch(8 * H, None)) == 1, "a good reading ends the episode; a new one alarms again")
R6.RUNS = tmp()
check(watch(0, 10) == [] and watch(2 * D, 10) == [], "not yet unused")
a = watch(3 * D, 10); check(len(a) == 1 and "unused" in a[0], f"3 days with no run: {a}")
check(watch(4 * D, 10) == [], "one per episode")
ran = [{"harness": "agy", "event": "worker_done", "ts": NOW + 4 * D}]
check(watch(5 * D, 10, ran) == [] and len(watch(7 * D + 1, 10, ran)) == 1, "a run ends the episode, 3 days after it: again")
R6.RUNS = tmp()
check(watch(0, 55) == [] and watch(9 * D, 55) == [] and watch(9 * D, 10, five=95) == [], "at its line it is not expected to be used")
check(watch(10 * D, None, c=C) == [] and watch(20 * D, None, c=C) == [], "off: no alarm")

# adaptive grades
row = lambda m, e, ok, k: [{"model": m, "effort": e, "tier": "strong", "first_pass": ok, "fix_rounds": 0 if ok else 2}] * k
out = row("opus", "medium", False, 10) + row("sol", "low", True, 10)
p = {x["key"]: x for x in P.propose(C, out)}
check(p["opus.medium"]["new"] == 86.6 and p["sol.low"]["new"] == 91.0, f"at most 5 a week: {p}")
check(P.propose(C, row("opus", "medium", False, 9) + row("sol", "low", True, 10)) == [], "under 10 runs: no change")
check("opus.medium" not in {x["key"] for x in P.propose({**C, "grades": {**C["grades"], "frozen": ["opus"]}}, out)}, "a frozen model never moves")
p2 = {x["key"]: x["new"] for x in P.propose(C, out, {"opus.medium": {"grade": 77.6}, "sol.low": {"grade": 101.0}})}
check("sol.low" not in p2 and p2["opus.medium"] == 76.6, f"never more than 15 from the start: {p2}")
ev = lambda n, *k, m="gpt-6.2-sol": [{"issue": n, "event": "worker_done", "model": m, "effort": "low", "ts": 1}, *({"issue": n, "event": x, "ts": NOW} for x in k)]
o = P.outcomes(ev(1, "review_pass", "merged") + ev(2, "review_fix", "review_pass", "test_fail", "merged") + ev(3, "review_pass"), C)
check([(x["issue"], x["model"], x["first_pass"], x["fix_rounds"], x["tester_ok"]) for x in o] == [(1, "sol", True, 0, None), (2, "sol", False, 1, False)], f"outcomes: {o}")
check(P.outcomes(ev(1, "merged") + ev(1, m="opus"), C) == [], "a task two models worked on earns no grade")
r = tmp(); E = [x for k in range(10) for x in ev(k, "review_pass", "merged") + ev(100 + k, "review_fix", "review_pass", "merged", m="opus")]
t = P.weekly(C, r, NOW, E)
check("sol low: 86 -> 91" in t and P.weekly(C, r, NOW + 86400, E) == "" and not (r / "grades.json").exists(), f"one report a week, nothing changed by it: {t}")
check(len(P.approve(r, NOW)) == 2 and P.approve(r, NOW) == [] and P.grade_of(C, "sol.low", json.loads((r / "grades.json").read_text(encoding="utf-8"))) == 91.0, "the owner's OK applies it once")

print(f"{len(fails)} failed" if fails else "test_providers: OK"); sys.exit(bool(fails))
