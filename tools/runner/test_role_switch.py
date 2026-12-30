"""#6177 the owner's switch: which tool (and model) runs each step. The owner's file wins over every file an agent can write; an agent cannot change it;
a choice that cannot run falls back to Claude and says why. No model, no network."""
import os; os.environ["OREN_TEST"] = "1"
import sys, tempfile, tomllib
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import localcfg, providers as P, role_switch as S

fails = []
def check(ok, what):
    if not ok: fails.append(what); print("FAIL:", what)

C = tomllib.loads((HERE / "config.toml").read_text(encoding="utf-8"))
NOW = 1_800_000_000.0
USE = {"claude": {"pct": 30, "reset": NOW + 3.5 * 86400}, "codex": {"pct": 10, "reset": NOW + 3.5 * 86400}}

# ---- one row per step, all on Claude as shipped
check(S.ROLES == ("inspector", "orchestrator", "inbox", "executor", "worker", "reviewer", "tester", "approver", "groomer", "checkers"), "the ten steps")
check(set(C["role_routing"]) == set(S.ROLES) and set(C["role_routing"].values()) == {"claude"}, "config.toml has a row per step, shipped on Claude")

# ---- the value: tool, or tool:model[:effort]
check(S.parse("codex") == ("codex", "", "") and S.parse("codex:sol") == ("codex", "sol", "") and S.parse("codex:sol:high") == ("codex", "sol", "high"), "values")
check(all(S.parse(x) is None for x in ("", "codex:", "codex:sol:high:x", "co dex", 5, None, "codex;rm")), "a broken value is no value")

# ---- the owner's file is read last and wins over the files an agent can write
d = Path(tempfile.mkdtemp())
(d / "config.toml").write_text('[role_routing]\nworker = "claude"\ninspector = "claude"\n[providers.codex]\nenabled = true\n', encoding="utf-8")
own, real, is_owner = d / "owner.toml", localcfg.OWNER_FILE, localcfg.owner_only
def load(local, owner=None, trusted=True):
    (d / "config.local.toml").write_text(local, encoding="utf-8")
    if owner is None: own.unlink(missing_ok=True)
    else: own.write_text(owner, encoding="utf-8")
    localcfg.OWNER_FILE, localcfg.owner_only = str(own), lambda st: trusted
    try: return localcfg.load(d)["role_routing"]
    finally: localcfg.OWNER_FILE, localcfg.owner_only = real, is_owner
got = load('[role_routing]\ninspector = "claude"\nworker = "claude"\n', '[role_routing]\ninspector = "codex"\nworker = "codex:sol"\n')
check(got == {"inspector": "codex", "worker": "codex:sol"}, f"the owner's file wins: {got}")
got = load('[role_routing]\ninspector = "codex"\nworker = "codex"\nreviewer = "claude"\n')
check(got == {"inspector": "claude", "worker": "claude", "reviewer": "claude"}, f"without his file an agent's config.local.toml cannot put a step on another tool: {got}")
check(load('[role_routing]\nworker = "router"\ninspector = "router"\n') == {"worker": "router", "inspector": "claude"}, "the older router switch (#5061) goes on for the three task steps only")
got = load('[role_routing]\nworker = "router"\n', '[role_routing]\nworker = "codex"\n', trusted=False)
check(got["worker"] == "router", "a file root does not own, or that others can write, is not the owner's: ignored")
check(load("", "a = = 1")["worker"] == "claude" and load("", 'role_routing = "x"')["worker"] == "claude", "a broken owner file changes nothing")
(d / "plain").mkdir(); (d / "plain" / "config.toml").write_text("a = 1\n", encoding="utf-8")
check(localcfg.load(d / "plain") == {"a": 1}, "a config without the table stays as it is")

# ---- an agent cannot change it: the real rule for who may own the file, and a real try as another user
class St:
    def __init__(s, uid, mode): s.st_uid, s.st_mode = uid, mode
check(localcfg.owner_only(St(0, 0o100644)) and not localcfg.owner_only(St(1000, 0o100644)), "only root's file")
check(not localcfg.owner_only(St(0, 0o100664)) and not localcfg.owner_only(St(0, 0o100646)) and not localcfg.owner_only(St(0, 0o120777)), "not one that a group or others can write, no link")
check(real == "/etc/factory-routing.toml" and "environ" not in (HERE / "localcfg.py").read_text(encoding="utf-8").split("OWNER_FILE =")[1].split("def ")[0], "a fixed path: no setting and no environment variable moves it")
if os.name != "nt" and os.geteuid() == 0:
    e = Path(tempfile.mkdtemp()); os.chmod(e, 0o755); f = e / "factory-routing.toml"; f.write_text('[role_routing]\nworker = "claude"\n', encoding="utf-8"); os.chmod(f, 0o644)
    pid = os.fork()
    if not pid:
        os.setgid(65534); os.setuid(65534); bad = 0
        for act in (lambda: f.write_text("x", encoding="utf-8"), f.unlink, lambda: f.rename(e / "y"), lambda: os.chmod(f, 0o666)):
            try: act(); bad = 1
            except OSError: pass
        os._exit(bad)
    check(os.waitpid(pid, 0)[1] == 0 and "claude" in f.read_text(encoding="utf-8"), "a user that is not root cannot write, delete, move or open up the file")

# ---- the worker step
row = lambda v, role="worker": {**C, "role_routing": {**C["role_routing"], role: v}}
pk = lambda v, labels=("model:sonnet",), use=USE, **k: P.pick(row(v), "worker", list(labels), {}, use, NOW, **k)
check(P.routed(row("router"), "worker") and P.routed(row("codex"), "worker") and not P.routed(row("claude"), "worker") and not P.routed(row("???"), "worker"), "routed: anything but Claude's old rules; a broken value = Claude")
e = pk("codex:sol:high", ("model:opus", "effort:high"))
check((e["provider"], e["model"], e["effort"]) == ("codex", "sol", "high"), f"the owner's model and effort: {e}")
check(pk("codex", ("model:opus", "effort:high"))["provider"] == "codex", "the tool alone: the grades choose its model")
ahead = {**USE, "codex": {"pct": 45, "reset": NOW + 6 * 86400}}
check(pk("router", ("model:opus",), ahead)["provider"] == "claude" and pk("codex", ("model:opus",), ahead)["provider"] == "codex", "on codex it goes first, whatever the pace")
check(pk("codex", use={**USE, "codex": {"pct": 75}})["provider"] == "claude", "at its stop line: Claude is the backup")
check(pk("codex", skip={"codex"})["provider"] == "claude", "it cannot run: Claude is the backup")
check(pk("codex", ("model:sonnet", "provider:claude"))["provider"] == "claude", "a task's own provider label goes first")

# ---- what is missing before a step may go to a tool: said, never guessed
none = lambda role, c: []
check(S.missing("worker", "claude", C, none) == [] and S.missing("worker", "router", C, none) == [] and S.missing("worker", "codex", C, none) == [], "the worker step can")
check(any("inspector" in x for x in S.missing("inspector", "router", C, none)), "a resident role has no router")
check(any("agy" in x for x in S.missing("worker", "agy", C, none)) and any("nosuch" in x for x in S.missing("worker", "nosuch", C, none)), "a tool that is off or unknown is refused")
check(S.missing("reviewer", "codex", C, none) == S.missing("tester", "codex", C, none) == [], "#6174: Codex reviews and tests")
for r in ("approver", "groomer", "checkers"):      # one model call each (#6180)
    check(S.missing(r, "codex", C, none) == S.missing(r, "claude:opus:high", C, none) == [], f"{r}: may go to Codex or to a named Claude model")
for r in ("reviewer", "tester", "approver", "groomer", "checkers"):
    bare = {**C, "providers": {**C["providers"], "codex": {**C["providers"]["codex"], "roles": ["worker"]}}}
    check(any("roles" in x for x in S.missing(r, "codex", bare, none)), f"{r}: a provider table without the step: Codex cannot do it, and the refusal says so")
    ready = {**C, "providers": {**C["providers"], "codex": {**C["providers"]["codex"], "roles": ["worker", r]}}}
    check(S.missing(r, "codex", ready, none) == [], f"{r}: opens by itself when the provider table says it can")
check(any("nomodel" in x for x in S.missing("worker", "codex:nomodel", C, none)) and any("ultra" in x for x in S.missing("worker", "codex:sol:ultra", C, none)), "a model or effort that is not in its table")
check(any("haiku" in x for x in S.missing("worker", "claude:haiku", C, none)) and S.missing("worker", "claude:opus:high", C, none) == [], "never Haiku (#714)")
off = {**C, "providers": {**C["providers"], "codex": {**C["providers"]["codex"], "permissions": {"local": "ask"}}}}
check(any("hard stops" in x for x in S.missing("worker", "codex", off, none)), "without its hard-stop setup the switch refuses")
for r in ("orchestrator", "inbox", "executor"):
    check(S.missing(r, "codex", C, none) == S.missing(r, "codex:sol:high", C, none) == [S.RECORDS], f"{r}=codex is refused while a role can write the records of the owner's approvals")
    check(S.missing(r, "claude", C, none) == S.missing(r, "claude:opus", C, none) == [], f"{r}: Claude still works")
_held, S.held = S.held, lambda role: ""
check(S.missing("inbox", "codex", C, lambda role, c: ["no guard"]) == ["no guard"], "a resident role, once the records are out of its reach: what its own check misses")
S.held = _held
check(S.missing("inspector", "codex", C, none) == [S.NO_ANSWER], "inspector=codex is refused: no proof of an owner turn")

# ---- the board's rows
v = S.view(row("codex:sol:high", "inspector"), lambda role, c: "codex is at its week stop")
by = {x["role"]: x for x in v}
check([x["role"] for x in v] == list(S.ROLES), "every step has its row")
check(by["inspector"] == {"role": "inspector", "tool": "codex", "model": "sol", "effort": "high", "why": "codex is at its week stop"}, f"value, and why Claude stands in: {by['inspector']}")
check(by["worker"] == {"role": "worker", "tool": "claude", "model": "", "effort": "", "why": ""}, f"{by['worker']}")

print("test_role_switch:", "FAILED" if fails else "OK"); sys.exit(1 if fails else 0)
