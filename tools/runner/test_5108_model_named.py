"""#5108: every Claude start names its model. A start without --model runs on the PC default (Opus), not on the model the inbox chose.
1. walk: every start in tools/ (cloud: remote.start / launch / routed_start; local: a command list that starts claude) and every command line in
   .claude (commands, skills), docs/agents, docs/roles and the root guides. It fails with the LIST of the starts that name no model. An unknown way to pass a start on fails too.
2. the listed paths run for real, only the process call is faked: the command holds --model and --effort, equal to the stats line.
Run: python3 tools/runner/test_5108_model_named.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import ast, json, re, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent; ROOT = HERE.parent.parent
sys.argv.append("--dry-run"); sys.path.insert(0, str(HERE))

STARTS = ("start", "launch", "routed_start")
# (file, function): why it may start claude with no --model of its own
ALLOWED = {
    ("remote.py", "launch"): "the flags are in start_command(model, effort); its callers are walked",
    ("remote.py", "send"): "a message to a session that already runs on its model",
}

def _is_remote(v):
    return (isinstance(v, ast.Name) and v.id in ("remote", "RM", "_remote")) or (isinstance(v, ast.Attribute) and v.attr == "remote")

def _names_model(v):
    """The value is there and can never be None or ''."""
    return v is not None and not any(isinstance(x, ast.Constant) and x.value in (None, "") for x in ast.walk(v) if not isinstance(x, ast.JoinedStr))

def _kw(call, name): return next((k.value for k in call.keywords if k.arg == name), None)

def _claude_word(e):
    if isinstance(e, ast.Constant): return e.value == "claude"
    if isinstance(e, ast.Name): return e.id in ("claude", "CLAUDE", "CLAUDE_BIN")
    return isinstance(e, ast.BoolOp) and any(isinstance(x, ast.Constant) and x.value == "claude" for x in e.values)

def scan(src, fname):
    """-> ([starts with no model], number of starts looked at)."""
    tree = ast.parse(src); bad, seen = [], 0
    up = {c: p for p in ast.walk(tree) for c in ast.iter_child_nodes(p)}
    def func(n):
        while n in up:
            n = up[n]
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)): return n
        return tree
    def judge(node, ok, what):
        nonlocal seen
        f = getattr(func(node), "name", "")
        if (fname, f) in ALLOWED: return
        seen += 1
        if not ok: bad.append(f"{fname}:{node.lineno} {f or '(module)'}: {what}")
    def by_name(name, scope):
        for c in ast.walk(scope):
            if isinstance(c, ast.Call) and isinstance(c.func, ast.Name) and c.func.id == name: judge(c, _names_model(_kw(c, "model")), f"{name}(...) has no model")
    for n in ast.walk(tree):
        if isinstance(n, ast.Attribute) and n.attr in STARTS and _is_remote(n.value) and isinstance(n.ctx, ast.Load):
            p = up[n]
            if isinstance(p, ast.BoolOp): n, p = p, up[p]                         # (start or remote.start)(...), launch = launch or remote.launch
            if isinstance(p, ast.Call) and p.func is n: judge(p, _names_model(_kw(p, "model")), "a cloud start has no model")
            elif isinstance(p, ast.Call) and getattr(p.func, "id", getattr(p.func, "attr", "")) == "with_effort":
                m = p.args[2] if len(p.args) > 2 else _kw(p, "model"); judge(p, _names_model(m), "with_effort(start, effort) has no model")
            elif isinstance(p, ast.Assign) and isinstance(p.targets[0], ast.Name): by_name(p.targets[0].id, func(p))
            else: judge(n, False, "a cloud start is passed on in a way this test does not know")
        if isinstance(n, ast.List) and any(_claude_word(e) for e in n.elts):
            i = next(i for i, e in enumerate(n.elts) if _claude_word(e)); rest = n.elts[i + 1:]
            if not rest: continue                                                  # a list of words, not a command
            flags = [e.value for e in rest if isinstance(e, ast.Constant)]
            if not any(isinstance(v, str) and (v.startswith("-") or v.startswith("/")) for v in flags) and not any(isinstance(e, (ast.Starred, ast.Call, ast.Name)) for e in rest): continue
            k = next((j for j, e in enumerate(rest) if isinstance(e, ast.Constant) and e.value == "--model"), None)
            judge(n, k is not None and k + 1 < len(rest) and _names_model(rest[k + 1]), "a claude command has no --model")
    return bad, seen

SHELL = re.compile(r"\bhc(?:\.exe)?\"? run\b[^\n`]*?\sclaude\s+(?!\.\.\.)([^\n`]*)")
def scan_text(text, fname):
    hits = [m[1] for m in SHELL.finditer(text)]
    return [f"{fname}: claude {h[:40]}" for h in hits if not re.match(r"(?:--\S+ \S+ )*--model \S+", h)], len(hits)

# ---- the walk itself catches each kind of miss ----
for src in ("remote.start(1, 't', '.')", "remote.launch(1, 't', '.', model=None)", "remote.start(1, 't', '.', model=m if up else None)", "remote.start(1, 't', '.', **kw)",
            "with_effort(remote.start, eff)", "with_effort(remote.start, eff, wm if up else None)", "(start or remote.start)(1, 't', '.')", "f(remote.start)",
            "def f(launch=None):\n    launch = launch or remote.launch\n    launch(1, 't', '.')", "x = ['claude', '-p', q]", "x = ['hc', 'run', shutil.which('claude') or 'claude', prompt(q)]",
            "x = ['claude', *(['--model', m] if m else []), q]"):
    assert scan(src, "x.py")[0], ("not caught", src)
for src in ("remote.start(1, 't', '.', model=m)", "with_effort(remote.start, e, m)", "def f(launch=None):\n    launch = launch or remote.launch\n    launch(1, 't', '.', model=m)",
            "x = ['claude', '-p', '--model', m]", "x = ('claude', 'codex')"):
    assert not scan(src, "x.py")[0], ("a good start is refused", src)
assert scan_text('`"C:\\x\\hc.exe" run --bg --name a claude "/grill-me"`', "x")[0] and not scan_text("`hc run --bg claude --model sonnet \"/x\"`", "x")[0]

# ---- the walk over the real files ----
bad, seen = [], 0
for p in sorted((ROOT / "tools").rglob("*.py")):
    if p.name.startswith("test_") or "node_modules" in p.parts or "scenarios_5523" in p.parts: continue      # #3557: the scenario files are test code
    b, k = scan(p.read_text(encoding="utf-8"), p.name); bad += b; seen += k
for p in [q for d in (".claude/commands", ".claude/skills", "docs/agents", "docs/roles") for q in sorted((ROOT / d).rglob("*.md"))] + [ROOT / "ORCHESTRATOR.md", ROOT / "FLOW.md", ROOT / "HOWTO.md"]:
    b, k = scan_text(p.read_text(encoding="utf-8"), p.name); bad += b; seen += k
assert not bad, "Claude starts with no --model:\n  " + "\n  ".join(bad)
assert seen >= 30, f"the walk sees too few starts ({seen}): did a start function change its name?"
for (f, fn) in ALLOWED: assert f"def {fn}(" in (HERE / f).read_text(encoding="utf-8"), ("an exception with no function", f, fn)

# ---- the listed paths for real: only the process call is faked ----
import runner as R, remote, starts, watchdog as W, desks, recover
ran, stats_ = [], []
def fake(cmd, *a, **k):
    ran.append(list(map(str, cmd)))
    return 0, ("Created cloud session https://claude.ai/code/session_1" if "read" in cmd else "")
real_launch, real_start = remote.launch, remote.start
remote.launch = lambda n, t, cwd, run=None, *a, **k: real_launch(n, t, cwd, fake, *a, **k)
remote.start = lambda n, t, cwd, run=None, *a, **k: real_start(n, t, cwd, fake, *a, **k)
starts.take = lambda *a, **k: None
R.stat = lambda n, lane, ev, **k: stats_.append((ev, k))
W.log = lambda *a, **k: None
def flags():
    """(model, effort) of the last start command."""
    c = " ".join(next(c for c in reversed(ran) if "run" in c))
    m, e = re.search(r"--model (\S+)", c), re.search(r"--effort (\S+)", c)
    return m and m[1], e and e[1]

# cloud worker, owner-answer restart and fix round: the label's model, also on a plain first start
done = lambda: {"state": "done", "line": "RESULT: DONE https://p", "comments": []}
for labels, want in ((["pack", "model:sonnet"], ("sonnet", "medium")), (["pack", "model:opus", "effort:high"], ("opus", "high")), (["pack"], ("sonnet", "medium"))):
    wm, eff = R.floors("worker", R.model_of(labels))[0], R.effort_of(labels)
    go = R.with_effort(remote.start, eff, wm)
    R.remote_worker(7, "pack", False, go, done, lambda s: None, lambda: 0); assert flags() == want, ("worker", labels, flags())
    R.remote_resume(7, "pack", False, "", "yes", None, go, done, lambda s: None, lambda: 0); assert flags() == want, ("resume", labels, flags())
    R.remote_fix(7, "", "VERDICT: FIX x", None, go, done, lambda s: None, lambda: 0); assert flags() == want, ("fix", labels, flags())
src = (HERE / "runner.py").read_text(encoding="utf-8")
assert '"resolve_done", where=where, model=resolver(rounds[0])[0], effort=resolver(rounds[0])[1])' in src      # the line that carries the resolve run's tokens
assert "rstart = with_effort(remote.start, eff, wm)" in src and 'wm, eff = prov.get("model", wm), prov.get("effort", eff); write_rung(n, wm, eff)' in src      # the start and its stats line read the same wm, eff

# a fix round started by hand: the issue's labels; unreadable = the config default
R.gh = lambda *a, **k: (0, json.dumps({"labels": [{"name": "model:opus"}, {"name": "effort:high"}]})); assert R.label_pick(7) == ("opus", "high")
R.gh = lambda *a, **k: (1, "no"); assert R.label_pick(7) == ("sonnet", "medium")

# an owner worker with no model named: the issue's labels, and the panel's record says so; a restart of an old plain tab too
import owner_task as O, providers
d = tempfile.mkdtemp(); lg = os.path.join(d, "o.log"); cmds = []
R.gh = lambda *a, **k: (0, json.dumps({"labels": [{"name": "model:opus"}, {"name": "effort:high"}]}))
assert O._start("v", "go", "local", {"via": "chat"}, "", lambda *a: 9401, lambda c: cmds.append(c) or 0, logpath=lg)[0]
assert (O._flag(cmds[-1], "--model"), O._flag(cmds[-1], "--effort")) == ("opus", "high"), cmds[-1]
who = lambda n: {k: v for k, v in providers.record(n, d)["implementer"].items() if k in ("provider", "mode", "model", "effort")}
assert who(9401) == {"provider": "claude", "mode": "local", "model": "opus", "effort": "high"}, providers.record(9401, d)
assert O.restart_tab("hc", 9402, {"name": "owner-task-9402", "foreground": {"argv": ["claude", "x"]}}, lambda c: cmds.append(c) or 0, ".", "2026-12-21 20:00", lg)[0]
assert (O._flag(cmds[-1], "--model"), O._flag(cmds[-1], "--effort")) == ("opus", "high") and who(9402)["model"] == "opus", cmds[-1]

# resolve: Sonnet medium, Opus medium from round 2; the stats line says the same
for k, want in ((1, ("sonnet", "medium")), (2, ("opus", "medium"))):
    assert W.resolve_start({"n": 7, "pr": 70, "round": k, "branch": "lane/7", "repo": ""})
    assert flags() == want and (stats_[-1][1]["model"], stats_[-1][1]["effort"]) == want, (k, flags(), stats_[-1])
    remote.pr_where = lambda n, run=None: (70, "lane/7", R.REPO)
    assert R.resolve_pr(7, k).startswith("cloud resolve"); assert flags() == want and (stats_[-1][1]["model"], stats_[-1][1]["effort"]) == want, (k, stats_[-1])

# redo of a PR with a red name-check
import name_redo
name_redo.tick = lambda gh, start, path, log=None: start({"number": 70}, "lane/7-redo", "redo it")
W.name_redo_tick(); assert flags() == ("sonnet", "medium"), flags()

# the planner of a task at its start cap (models.md: a plan = Opus medium)
os.environ["OREN_TEST"] = "0"
try: assert R.cap_adapters()["start_planner"](7, 8, "plan it")
finally: os.environ["OREN_TEST"] = "1"
assert flags() == ("opus", "medium"), flags()

# the cloud desks and the intake window: [control_models] inbox; idea.md says the same
inbox = recover.inbox_pick(R); assert inbox[0] == recover.role_model("inbox", recover.control_models(R))[0] and inbox[1] in ("medium", "high")
got = []
desks.tick = lambda d: got.extend((d["start"](r, "hi"), flags())[1] for r in desks.ROLES)
desks.run_once(lambda *a: None); assert got == [inbox] * len(desks.ROLES), got
W._gh_read = lambda *a, **k: (0, json.dumps([{"number": 9, "title": "t", "labels": [{"name": "needs-triage"}], "createdAt": "2026-11-04"}]))
W.alarm = lambda *a, **k: None; R.run = fake; W.check_intake([])
assert "intake-9" in ran[-1] and flags() == inbox, ran[-1]
for f in (".claude/commands/idea.md", "docs/agents/orchestrator-reference.md"):
    assert f"claude --model {inbox[0]} --effort {inbox[1]} " in (ROOT / f).read_text(encoding="utf-8"), (f, "not the model of [control_models] inbox")
print(f"ok every Claude start names its model (#5108): {seen} starts walked")
