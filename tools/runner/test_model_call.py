"""#6180: one seam for every one-shot model call (model_call.ask). 1. nothing starts `claude -p` outside the Claude adapter; 2. the default rows give each step the model and
effort of today; 3. the chosen harness fails -> the same call runs on Claude; 4. only a whole answer counts, so no gate passes on a failed, empty or cut-off one; 5. private data
goes to no harness that is not marked safe for it. Seams: the steps' own functions, model_call.ask, the registry; faked: the process start and the clock."""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"; os.environ["OREN_HOME"] = tempfile.mkdtemp(prefix="home-test-")
import ast, json, re, subprocess, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent; ROOT = HERE.parents[1]
sys.argv.append("--dry-run"); sys.path[:0] = [str(HERE), str(HERE.parent), str(HERE.parent / "move")]

fails = []
def check(ok, what):
    if not ok: fails.append(what); print("FAIL:", what)

# ---------------------------------------------------------------- 1. the walk: who starts `claude -p`
ADAPTER = {("claude_call.py", "argv"), ("remote.py", "send")}      # the adapter's one-shot start; its message to a session that already runs
FLAG = ("-p", "--print")

def starts(src, name):
    """-> [file:line function] of every command that starts claude with -p / --print: a list or tuple with the program and the flag, a flag added to such a list, a shell line."""
    tree = ast.parse(src); up = {c: p for p in ast.walk(tree) for c in ast.iter_child_nodes(p)}; out = []
    prose = {id(n.value) for n in ast.walk(tree) if isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant)}
    def func(n):
        while n in up:
            n = up[n]
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)): return n.name
        return ""
    def program(e): return any(isinstance(x, ast.Constant) and isinstance(x.value, str) and re.search(r"(^|[/\\])claude(\.exe|\.cmd)?$", x.value) or isinstance(x, ast.Name) and re.search("claude", x.id, re.I) for x in ast.walk(e))
    def flag(e): return isinstance(e, ast.Constant) and e.value in FLAG
    lists = [n for n in ast.walk(tree) if isinstance(n, (ast.List, ast.Tuple))]
    names = {t.id for n in ast.walk(tree) if isinstance(n, ast.Assign) and any(program(x) for x in ast.walk(n.value) if isinstance(x, (ast.List, ast.Tuple))) for t in n.targets if isinstance(t, ast.Name)}
    for n in lists:
        if not any(flag(e) or isinstance(e, ast.Starred) and any(flag(x) for x in ast.walk(e)) for e in n.elts): continue
        p = up.get(n)
        added = isinstance(p, ast.AugAssign) and isinstance(p.target, ast.Name) and p.target.id in names or isinstance(p, ast.BinOp) and program(p) or isinstance(p, ast.BinOp) and any(isinstance(x, ast.Name) and x.id in names for x in ast.walk(p))
        if any(program(e) for e in n.elts) or any(isinstance(x, ast.Name) and x.id in names for e in n.elts for x in ast.walk(e)) or added: out.append((n.lineno, func(n)))
    for n in ast.walk(tree):
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in prose and re.match(r"\s*(\S*[/\\])?claude(\.exe|\.cmd)?\s([^`]*\s)?(-p|--print)\b", n.value): out.append((n.lineno, func(n)))
    return [f"{name}:{line} {f or '(module)'}" for line, f in out if (name, f) not in ADAPTER]

for src in ("x = [shutil.which('claude') or 'claude', '-p', '--model', m]", "x = ('claude', '--model', m, '--print')", "c = ['claude']\nc += ['-p', q]", "c = [CLAUDE, *(['-p'] if a else [])]", "c = ['claude'] + ['-p']",
            "c = ['claude', '--model', m]\nrun([*c, '-p'])", "subprocess.run('claude -p --model opus', shell=True)", "os.system('/usr/bin/claude --model opus --print x')"):
    check(starts(src, "x.py"), f"the walk misses a direct start: {src}")
for src in ("x = ['git', 'log', '-p']", '"""a headless `claude -p` run"""', "x = ['claude', '--model', m]", "x = ['mkdir', '-p', d]"): check(not starts(src, "x.py"), f"the walk refuses what is no start: {src}")
FILES = [p for p in sorted((ROOT / "tools").rglob("*.py")) if not p.name.startswith("test_") and "node_modules" not in p.parts]
found = [x for p in FILES for x in starts(p.read_text(encoding="utf-8"), p.name)]
check(not found, "direct `claude -p` starts outside the Claude adapter (use model_call.ask):\n  " + "\n  ".join(found))
SCRIPTS = [p for d in ("tools", ".github", ".claude", "oren2/cf") for ext in ("sh", "cmd", "ps1", "mjs", "js", "yml") for p in (ROOT / d).rglob(f"*.{ext}") if "node_modules" not in p.parts]
found = [f"{p.name}:{i}" for p in SCRIPTS for i, l in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1) if re.search(r"(^|[\s;|&(\"'])claude(\.exe)?\s+([^#\n]*\s)?(-p|--print)\s", l) and not re.match(r"\s*(#|//|REM\b)", l)]
check(not found, f"a script starts `claude -p`: {found}")
for name, f in ADAPTER: check(f"def {f}(" in (HERE / name).read_text(encoding="utf-8"), f"an exception with no function: {name} {f}")


# nobody goes round the seam: a harness's `ask` is reached by model_call only, and the adapter's command line by runner.claude_hidden (a whole local task run, no one-shot call)
OWN = {"claude_call": {"runner.py"}, "codex_call": set()}
def users(src, mod):
    return any(isinstance(n, ast.Import) and any(a.name == mod for a in n.names) or isinstance(n, ast.ImportFrom) and n.module == mod or isinstance(n, ast.Call) and any(isinstance(a, ast.Constant) and a.value == mod for a in n.args)
               for n in ast.walk(ast.parse(src)))
for mod, ok in OWN.items():
    who = {p.name for p in FILES if p.stem != mod and users(p.read_text(encoding="utf-8"), mod)}; check(who == ok, f"{mod} is used by {sorted(who)}, only {sorted(ok)} may")
src = (HERE / "runner.py").read_text(encoding="utf-8"); check(src.count("claude_call.") == 1 and "claude_call.argv(" in src, "runner.py takes only the command line")

# ---------------------------------------------------------------- the machine of this test: the shipped config, a fake claude, a fake second harness
import claude_call as CC, claude_fake as CF, codex_launch as L, factory_journal as FJ, harness as HN, model_call as MC, providers as P, pcload, placement
import ai_observer, dot_answerer, game_health_weekly, game_retro, gov_agent, groom, groom_review, localcfg, nightly, owner_q, reviewer_eval, runner as R, script_gate, skeptic, wording_gate
SHIPPED = localcfg.load_file(HERE / "config.toml"); ROWS = {"approver", "groomer", "checkers"}
localcfg.load = lambda *a: {**SHIPPED, "role_routing": {**SHIPPED["role_routing"], **LOCAL}}; LOCAL = {}
L.set_up = lambda *a: True; pcload.codex_block = lambda *a, **k: ""; placement.why_not = lambda *a, **k: ""      # a machine with Codex, not busy
HOLD = []; L.hard_stops = lambda *a, **k: list(HOLD)      # its hard stops hold (test_codex_linux.py runs the real check)
def lines(): return [(e["detail"]["from"], e["detail"]["to"], e["detail"].get("why"), e["detail"]["role"]) for e in FJ.read(runs=P.RUNS, event="provider_moved")]
def moved(): return lines()[SEEN[0]:]      # since the last fresh()
SEEN = [0]
def blocks(): return P.state().get("blocks") or {}

# ---------------------------------------------------------------- 2. every step's own function: with the shipped rows Claude gets the model, effort and tools of before #6180
PROFILE = {"tools": list(dot_answerer.TOOLS), "model": "sonnet", "timeout_s": 300}
def gov(): os.environ.pop("OREN_TEST"); r = gov_agent.ask("the prompt", gov_agent.settings({})); os.environ["OREN_TEST"] = "1"; return r
def heb(): os.environ.pop("OREN_TEST"); r = owner_q._claude_hebrew("the prompt"); os.environ["OREN_TEST"] = "1"; return bool(r), r
def raises(fn):
    try: return True, fn("the prompt")
    except OSError as e: return False, str(e)
def ga(**k): return groom.ask("the prompt", **k)[:2]
def reviewer(eff):
    groom._io, keep = lambda name, d=None: d if name == "root" else None, groom._io
    ctx = {"issues": {1: {"number": 1, "title": "t", "body": "the prompt", "labels": []}}, "merged": {}, "open": {1}}
    try: ok, no, tok, pend = groom_review.review([{"issue": 1, "action": "PRIORITY", "priority": "P2", "group": "owner" if eff == "high" else "ordinary", "evidence": []}], ctx, 1_800_000_000, Path(tempfile.mkdtemp()))
    finally: groom._io = keep
    return bool(ok), "confirmed" if ok else "pending" if pend else "rejected"
SAFE, READ, RUNS = ["--tools", ""], ["--tools", "Read,Grep,Glob"], ["--tools", "Read,Grep,Glob,Bash"]
#        step's function                                  entity                   row         model     effort    seconds tools private
STEPS = [(lambda: raises(script_gate.claude_approver),    "script-gate-approver",  "approver", "opus",   "medium", 600,  SAFE, False),
         (lambda: raises(wording_gate.claude_approver),   "wording-gate-approver", "approver", "opus",   "medium", 600,  SAFE, False),
         (ga,                                             "groom",                 "groomer",  "opus",   "medium", 600,  READ, False),
         (lambda: ga(model=groom.RETRY_MODEL),            "groom",                 "groomer",  "sonnet", "medium", 600,  READ, False),
         (lambda: reviewer("medium"),                     "groom-review",          "groomer",  "opus",   "medium", 600,  READ, False),
         (lambda: reviewer("high"),                       "groom-review",          "groomer",  "opus",   "high",   600,  READ, False),
         (lambda: skeptic.ask("the prompt"),              "skeptic",               "checkers", "sonnet", "medium", 60,   SAFE, False),
         (gov,                                            "governor",              "checkers", "opus",   "medium", 600,  SAFE, False),
         (lambda: nightly.ask_claude("the prompt"),       "retro",                 "checkers", "sonnet", "medium", 900,  RUNS, True),
         (lambda: ai_observer.ask_claude("the prompt"),   "observer",              "checkers", "sonnet", "medium", 600,  RUNS, True),
         (lambda: game_retro.ask_claude("the prompt"),    "game_retro",            "checkers", "opus",   "medium", 900,  RUNS, True),
         (lambda: game_health_weekly.ask_claude("the prompt"), "game_health_weekly", "checkers", "opus", "high",   1800, RUNS, True),
         (heb,                                            "owner-q-hebrew",        "checkers", "haiku",  "",       15,   SAFE, True),
         (lambda: dot_answerer.ask_claude(PROFILE, "the prompt", "rq01"), "dot_answerer", "",    "sonnet", "medium", 300,  RUNS, True),
         (lambda: reviewer_eval.ask("the prompt", "opus", "high", "."), "reviewer-eval", "",     "opus",   "high",   1800, ["--tools", "Read,Grep,Glob,Skill,Agent"], False)]
def opt(cmd, k): return cmd[cmd.index(k) + 1] if k in cmd else ""
WHOLE = {"groom-review": "CONFIRM r0", "owner-q-hebrew": "שלום"}
def said(ent): return "confirmed" if ent == "groom-review" else WHOLE.get(ent, "a whole answer")
def starts_log(): f = P.RUNS / "headless_starts.jsonl"; return [json.loads(l) for l in f.read_text(encoding="utf-8").splitlines()] if f.exists() else []

check({k: v for k, v in SHIPPED["role_routing"].items() if k in ROWS} == {k: "claude" for k in ROWS} and all(HN.STEP_SHAPE[k] == "one-shot" for k in ROWS), "the three rows, on claude as shipped")
asked, real_ask = [], MC.ask
def spy(prompt, **k): asked.append(k); return real_ask(prompt, **k)
MC.ask = spy
for fn, ent, step, model, effort, secs, tools, private in STEPS:
    CC.RUN = CF.Fake(WHOLE.get(ent, "a whole answer")); del asked[:]; got = fn()
    cmd, kw = CC.RUN.calls[0] if CC.RUN.calls else ([], {})
    check(len(CC.RUN.calls) == 1 and got == (True, said(ent)), f"{ent}: one Claude call, its answer comes back: {got}")
    check((opt(cmd, "--model"), opt(cmd, "--effort"), kw.get("timeout")) == (model, effort, secs) and cmd[cmd.index("--tools"):][:2] == tools and "the prompt" in kw["input"], f"{ent}: as before: {cmd} {kw.get('timeout')}")
    check(len(asked) == 1 and (asked[0]["step"], asked[0]["private"]) == (step, private), f"{ent}: row {step!r}, private {private}: {asked}")
    check((starts_log() or [{}])[-1].get("entity") == ent, f"{ent}: its start is in the usage log")
asks = {(p.name, ast.unparse(k.value).strip("'")) for p in FILES for n in ast.walk(ast.parse(p.read_text(encoding="utf-8"))) if isinstance(n, ast.Call) and ast.unparse(n.func) == "model_call.ask" for k in n.keywords if k.arg == "entity"}
names = {{"entity": "groom", "ENTITY": dot_answerer.ENTITY}.get(e, e) for _, e in asks}
check(names | {"groom-review"} == {s[1] for s in STEPS}, f"this table holds every step that asks a model once: {names ^ {s[1] for s in STEPS}}")
check(moved() == [] and blocks() == {}, "the default rows move nothing")

# ---------------------------------------------------------------- 3. another harness: its adapter and its table are all it needs; whatever goes wrong with it, Claude does the same call
import types
got_, reply = [], {}
def fake_ask(prompt, **call):
    got_.append({"prompt": prompt, **call})
    if isinstance(reply["is"], Exception): raise reply["is"]
    return reply["is"]
sys.modules["fake_cli"] = types.SimpleNamespace(ask=fake_ask)
FULL = {**HN.ADAPTERS["codex"], "ask": "fake_cli:ask", "shapes": ("one-shot",), "permissions": {"local": "deny-all"}, "private_ok": False}; HN.ADAPTERS["fake"] = FULL
TABLE = {"enabled": True, "local": True, "stop_pct": 50, "roles": sorted(ROWS), "models": {"sol": ["low", "medium", "high"], "astra": ["medium"]}, "permissions": {"local": "deny-all"}}
real_load = localcfg.load
def rows(table=TABLE, **r): localcfg.load = lambda *a: {**real_load(), "providers": {**SHIPPED["providers"], "fake": table}, "role_routing": {**SHIPPED["role_routing"], **r}}
def fresh(): P.save_state({}); SEEN[0] = len(lines()); del got_[:]
def one(answer=("ok", "from fake", 7, ""), step="approver", entity="t", private=False, claude="from claude", **k):
    fresh(); reply["is"] = answer; CC.RUN = CF.Fake(claude)
    return MC.ask("the prompt", step=step, entity=entity, model=k.pop("model", "opus"), effort=k.pop("effort", "medium"), private=private, **k)

for step in sorted(ROWS):
    rows(**{step: "fake"}); a = one(step=step)
    check(a == (True, "from fake", 7, "fake", "") and not CC.RUN.calls and moved() == [] and got_[0]["prompt"] == "the prompt", f"{step} runs on the harness of its row, Claude is not asked: {a} {moved()}")
    others = [o for o in ROWS if o != step]; check(all(one(step=o).by == "claude" and not got_ for o in others), f"the row of {step} moves only {step}")
rows(approver="fake"); one(); check((got_[0]["model"], got_[0]["effort"]) == ("astra", "medium"), f"no model named: the lowest grade as good as Opus medium: {got_}")
one(model="sonnet"); check((got_[0]["model"], got_[0]["effort"]) == ("sol", "medium"), f"in place of Sonnet medium: {got_}")
rows({**TABLE, "models": {"sol": ["low", "medium"]}}, approver="fake"); one(); check((got_[0]["model"], got_[0]["effort"]) == ("sol", "medium"), "nothing as good: its strongest, the owner chose the harness")
rows(approver="fake:sol:high"); one(); check((got_[0]["model"], got_[0]["effort"]) == ("sol", "high"), "the model and effort of the row")

FAILS = {"limit": ("limit", "the plan is used up", 0, ""), "login": ("login", "sign in again", 0, ""), "timeout": ("timeout", "timeout after 10 min", 0, ""), "outage": ("outage", "503", 0, ""), "busy": ("busy", "another run", 0, ""),
         "error": RuntimeError("the program is gone"), "task": ("task", "it cannot do this one", 0, "")}
for why, answer in {**FAILS, "task ": ("ok", " \n", 3, "")}.items():
    rows(approver="fake"); a = one(answer); why = why.strip(); cmd = CC.RUN.calls[0][0] if CC.RUN.calls else []
    check(a[:2] == (True, "from claude") and a.by == "claude" and len(CC.RUN.calls) == 1 and (opt(cmd, "--model"), opt(cmd, "--effort")) == ("opus", "medium") and CC.RUN.calls[0][1]["input"] == "the prompt", f"{why}: the same call on Claude: {a} {cmd}")
    check(moved() == [("fake", "claude", why, "approver")], f"{why}: one journal line: {moved()}")
    check(list(blocks()) == ([] if why in ("task",) or isinstance(answer, Exception) else ["fake/local"]), f"{why}: the harness is left alone for a while only when it is the harness's fault: {blocks()}")
rows(approver="fake"); one(FAILS["limit"]); del got_[:]; reply["is"] = ("ok", "x", 0, "")
a = MC.ask("again", step="approver", entity="t", model="opus", effort="medium", private=False); check(a.by == "claude" and not got_ and len(moved()) == 2, f"a blocked harness is not tried again: {got_}")
a = MC.ask("later", step="approver", entity="t", model="opus", effort="medium", private=False, now=__import__("time").time() + 3 * 3600); check(a.by == "fake" and blocks() == {}, "after the block it is tried again, and an answer ends the block")
CANNOT = {"no adapter": (TABLE, None), "no one-shot start": (TABLE, {**FULL, "shapes": ("task",)}), "a missing ask": (TABLE, {**FULL, "ask": None}), "the step is not in its roles": ({**TABLE, "roles": ["worker"]}, FULL),
          "switched off": ({**TABLE, "enabled": False}, FULL), "not in the table": (None, FULL), "another permission setup": ({**TABLE, "permissions": {"local": "ask"}}, FULL)}
for what, (table, adapter) in CANNOT.items():
    HN.ADAPTERS["fake"] = adapter
    if adapter is None: del HN.ADAPTERS["fake"]
    rows(table or {}, approver="fake"); a = one(); check(a.by == "claude" and a.ok and not got_ and len(moved()) == 1, f"{what}: Claude, one line: {a} {moved()}")
HN.ADAPTERS["fake"] = FULL
rows(approver="fake"); fresh(); P.save_state({"usage": {"fake": {"pct": 51, "read": 9e12}}}); CC.RUN = CF.Fake("from claude"); a = MC.ask("p", step="approver", entity="t", model="opus", effort="medium", private=False)
check(a.by == "claude" and not got_, "over its week line: Claude")
for bad in ("", "Fake!", "router", 7, "claude:haiku", "claude:no-such-model"):
    rows(approver=bad); a = one(); cmd = CC.RUN.calls[0][0]; check(a.by == "claude" and (opt(cmd, "--model"), opt(cmd, "--effort")) == ("opus", "medium") and moved() == [], f"a row nobody can follow ({bad!r}) is the default: {cmd}")
rows(approver="claude:sonnet:high"); a = one(); cmd = CC.RUN.calls[0][0]; check(a.by == "claude" and (opt(cmd, "--model"), opt(cmd, "--effort")) == ("sonnet", "high"), f"another Claude model by the row: {cmd}")
rows(approver="fake"); L.set_up, keep = (lambda *a: 1 / 0), L.set_up; a = one(); check(a.ok and a.by == "claude", "the table cannot be read on this machine: Claude"); L.set_up = keep

# the real second harness: Codex, with the shipped table; its child process is faked here (test_codex_linux.py runs it)
import codex_call as CX
kids = []
def kid(out, rc=0):
    def go(argv, input, **kw): kids.append((argv, input, kw["timeout"])); return subprocess.CompletedProcess(argv, rc, out, "")
    fresh(); del kids[:]; CX.RUN = go; CC.RUN = CF.Fake("from claude")
DONE = json.dumps({"text": "from codex", "tokens": 9}) + "\nRESULT: DONE\n"
def codex(step="approver", private=False, **k): return MC.ask("the prompt", step=step, entity="t", model="opus", effort="medium", private=private, **k)
rows(**{r: "codex" for r in ROWS})
for step in sorted(ROWS):
    kid(DONE); a = codex(step); check(a == (True, "from codex", 9, "codex", "") and not CC.RUN.calls and moved() == [], f"{step} on Codex: {a} {moved()}")
argv, text, secs = kids[0]
check([opt(argv, k) for k in ("--step", "--model", "--effort", "--needs", "--seconds")] == [step, "gpt-6.3-astra", "medium", "text", "600"] and text == "the prompt" and "the prompt" not in argv and secs == 660, f"what its child gets: {argv} {secs}")
for what, out, rc, why in (("its plan line", "RESULT: LIMIT the plan week reached 60%\n", 1, "limit"), ("no login", "RESULT: FAILED the Codex user check fails: codex login\n", 1, "login"), ("no whole answer", "RESULT: FAILED no whole answer\n", 1, "task"),
                           ("it crashed", "", 1, "error"), ("an answer it cannot read", "x\nRESULT: DONE\n", 0, "task"), ("an answer with exit 1", DONE, 1, "task")):
    kid(out, rc); a = codex(); check(a[:2] == (True, "from claude") and moved() == [("codex", "claude", why, "approver")] and list(blocks()) == ([] if why == "task" else ["codex/local"]), f"Codex: {what}: Claude answers: {a} {moved()} {blocks()}")
for what, k, why in (("private data", {"private": True}, "private"), ("the factory's commands", {"needs": "commands"}, "task"), ("a short time limit", {"timeout": 60}, "task")):
    kid(DONE); a = codex("checkers", **k); check(a.by == "claude" and not kids and moved() == [("codex", "claude", why, "checkers")] and blocks() == {}, f"Codex and {what}: never started: {a} {moved()}")

# #6182: a harness whose hard stops do not hold is never started for a one-shot call either
told = []; R.tell_orchestrator = told.append; HOLD[:] = ["closed 1"]
kid(DONE); a = codex(); b = codex()
check(a[:2] == b[:2] == (True, "from claude") and not kids and moved()[0] == ("codex", "claude", "unsafe", "approver") and list(blocks()) == ["codex/local"], f"a failing hard stop: Codex is not started, Claude answers: {a} {moved()} {blocks()}")
check(len(told) == 1 and "closed 1" in told[0], f"one alarm: {told}")
HOLD.clear(); kid(DONE); a = codex(); check(a.by == "codex" and not P.state().get("unsafe"), f"once it holds again Codex answers: {a}")

# ---------------------------------------------------------------- 4. a gate passes on a whole answer only, whoever gave it. Every reply below carries a full approval
YES = "VERDICT: APPROVE fine"; CONF = "CONFIRM r0"
def bad(t): return {"exit 1": CF.Fake(t, rc=1), "exit 1 with the words on stderr": CF.Fake(raw="", rc=1, err=t), "nothing printed": CF.Fake(raw=""), "an empty answer": CF.Fake(""), "cut off at the output limit": CF.Fake(t, stop_reason="max_tokens"),
                    "stopped in the middle of a tool call": CF.Fake(t, stop_reason="tool_use"), "a refusal": CF.Fake(t, stop_reason="refusal"), "stopped at the turn limit": CF.Fake(t, subtype="error_max_turns"),
                    "an error with exit 0": CF.Fake(t, is_error=True), "plain text": CF.Fake(raw=t), "half a JSON": CF.Fake(raw=CF.out(t)[:-30]), "not in time": CF.Fake(t, timeout=True)}
SCRIPT = Path(tempfile.mkdtemp()) / "ok.py"; SCRIPT.write_text("""#!/usr/bin/env python3
\"\"\"Owner script, synthetic. backup first; Undo printed; Nothing changed on error.\"\"\"
import argparse, sys
def main(check=False): print("CHECK: would write. Nothing changed." if check else "Backup: none. Done. Undo: none"); return 0
def parse(argv): ap = argparse.ArgumentParser(allow_abbrev=False); ap.add_argument("--check", action="store_true"); return ap.parse_args(argv)
if __name__ == "__main__": sys.exit(main(check=parse(sys.argv[1:]).check))
""", encoding="utf-8")
DIFF = "--- a/CLAUDE.md\n+++ b/CLAUDE.md\n@@ -1 +1 @@\n-Agents run helper scripts at once, one ready command.\n+Agents run helper scripts at once: one ready command.\n"
GATES = {"the script gate": (YES, lambda: script_gate.review(SCRIPT, "w", home=Path(tempfile.mkdtemp()), card=lambda *a: True)["status"] == "approved"),
         "the wording gate": (YES, lambda: wording_gate.decide(DIFF, home=tempfile.mkdtemp(), managed=True)["status"] == "allowed"),
         "the groomer's second key": (CONF, lambda: reviewer("medium")[0])}
rows(approver="fake", groomer="fake")
for gate, (yes, passes) in GATES.items():
    fresh(); reply["is"] = ("ok", yes, 1, ""); CC.RUN = CF.Fake("no"); check(passes() is True and got_ and not CC.RUN.calls, f"{gate} passes on a whole approval of the chosen harness")
    fresh(); reply["is"] = FAILS["limit"]; CC.RUN = CF.Fake(yes); check(passes() is True and CC.RUN.calls, f"{gate} passes on a whole approval of the backup")
    for what, answer in bad(yes).items():
        fresh(); reply["is"] = ("task", yes, 0, yes); CC.RUN = answer; check(passes() is False and answer.calls, f"{gate} must not pass: {what}")
    fresh(); reply["is"] = ("ok", "", 0, ""); CC.RUN = CF.Fake(raw=""); check(passes() is False, f"{gate} must not pass: both empty")

# ---------------------------------------------------------------- 5. private data: a harness that is not marked safe never gets the prompt
rows(approver="fake", groomer="fake", checkers="fake")
for fn, ent, step, *_, private in STEPS:
    fresh(); reply["is"] = ("ok", WHOLE.get(ent, "a whole answer"), 0, ""); CC.RUN = CF.Fake(WHOLE.get(ent, "a whole answer")); fn()
    if private: check(not got_ and len(CC.RUN.calls) == 1 and moved() == ([("fake", "claude", "private", step)] if step else []) and blocks() == {}, f"{ent} sees private data: only Claude gets it: {got_} {moved()}")
    elif step: check(len(got_) == 1 and not CC.RUN.calls, f"{ent} sees none: it runs on the chosen harness")
    else: check(not got_ and len(CC.RUN.calls) == 1 and not moved(), f"{ent} has no row: always Claude")
for mark in (None, 0, "yes", 1): HN.ADAPTERS["fake"] = {**FULL, "private_ok": mark}; a = one(private=True); check(a.by == "claude" and not got_, f"private_ok = {mark!r} is no mark")
HN.ADAPTERS["fake"] = {**FULL, "private_ok": True}; a = one(private=True); check(a.by == "fake" and got_, "a harness marked safe gets it"); HN.ADAPTERS["fake"] = FULL
keep = HN.ADAPTERS["claude"]; HN.ADAPTERS["claude"] = {**keep, "private_ok": False}; rows(); a = one(private=True); check(not a.ok and not CC.RUN.calls, f"the backup needs the mark too: {a}"); HN.ADAPTERS["claude"] = keep
rows(approver="fake"); os.environ["PRIVATE_NAMES"] = "Zorblat"; fresh(); CC.RUN = CF.Fake("x"); a = MC.ask("the output says Zorblat", step="approver", entity="t", model="opus", effort="medium", private=False)
check(a.by == "claude" and not got_, "a prompt with a private name in it is private, whatever the step says"); del os.environ["PRIVATE_NAMES"]
try: MC.ask("p", step="approver", entity="t", model="opus", effort="medium"); check(False, "a step that does not say whether it sees private data")
except TypeError: pass
for fn, ent, *_, private in STEPS:
    if ent in ("game_retro", "game_health_weekly", "dot_answerer", "skeptic", "governor"): CC.RUN = CF.Fake(raw="the kid said x", rc=1, err="the kid said y"); rows(); r = fn(); check(r == (False, "claude exit 1"), f"{ent}: its failure line holds no word of the output: {r}")
print(f"{len(fails)} failed" if fails else "test_model_call: OK"); sys.exit(bool(fails))
