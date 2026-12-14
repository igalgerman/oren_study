"""#4119 the PC-setting class of the script gate (owner yes, 14 Dec 2026): an owner script of registry kind `pc-setting` may be run by an agent through
script_gate.py after the independent approver, when it ONLY
  scope runner-config: sets ONE int key of the local runner config (tools/runner/config.local.toml, the untracked file), or
  scope own-task:      re-installs one of OUR OWN Windows scheduled tasks (OWN_TASKS), reading it first with schtasks /Query,
with backup and undo (the gate's RULES still apply). Everything else stays refused: keys and secrets, permissions, Claude settings, privacy, deletes, money,
instruction text, force pushes. The check is on the source (AST), not on the script's own words; a script that does anything the class does not name is refused.
  refusal(src, entry, never) -> '' when the script is in the class, else the reason (the gate prints 'never: <reason>' and the owner gets the card).
In doubt = refused. The registry entry is tracked: changing it is an owner-merge PR (tools/runner/approver.py REGISTRY_FILE rule)."""
import ast, re
from pathlib import Path

SCOPES = ("runner-config", "own-task")
LOCAL_CONFIG = "tools/runner/config.local.toml"
def _recover_task():
    """The name of the recover logon task, read (not imported) from recover.py: one source for it."""
    try: return next(n.value.value for n in ast.parse((Path(__file__).resolve().parent / "recover.py").read_text(encoding="utf-8")).body
                     if isinstance(n, ast.Assign) and any(getattr(t, "id", "") == "TASK" for t in n.targets) and isinstance(n.value, ast.Constant))
    except (OSError, SyntaxError, StopIteration): return ""
OWN_TASKS = {"recover": _recover_task()}       # our own Windows scheduled tasks: registry key -> task name; a new one is added here in an owner-merge PR
KEY_OK = re.compile(r"^[a-z][a-z0-9_]{2,40}$")
KEY_REFUSED = re.compile(r"cost|credit|budget|plan|money|paid|price|bill|pay|spend|token|secret|key|pass|perm|allow|deny|privacy|kid|play|delet|force|merge|approv|model|setting|claude|owner", re.I)
IMPORTS = {"runner-config": {"argparse", "re", "subprocess", "sys", "time", "tomllib", "pathlib", "_start"},
           "own-task": {"argparse", "re", "subprocess", "sys", "time", "os", "tempfile", "pathlib", "_start", "beatcheck", "recover"}}
BANNED_NAMES = {"eval", "exec", "compile", "__import__", "open", "getattr", "setattr", "globals", "locals", "input", "vars"}
BANNED_ATTRS = {"system", "popen", "remove", "removedirs", "rmdir", "rmtree", "rename", "replace", "kill", "chmod", "chown", "symlink", "link", "startfile",
                "putenv", "unsetenv", "spawn", "execv", "execl", "walk", "copy", "copy2", "copytree", "move", "symlink_to", "hardlink_to", "rglob", "glob"}
WRITE_ATTRS = {"write_text", "write_bytes", "mkdir", "touch", "open", "write", "truncate"}
WRITE_ROOTS = {"runner-config": {"loc", "bak"}, "own-task": {"bk"}}      # the config file, and the backup folder (outside the repo)
TASK_BAD_STR = re.compile(r"/delete|/end\b|/change|/ru\b|/rp\b|powershell|\bsystem\b|\breg(edit)?\b|taskkill|netsh|\bnet\s|\bsc\s|bcdedit|icacls|takeown|\bwmic\b|mshta|curl|http", re.I)
TASK_CMDS = {"/Query", "/Create"}
MODULE_CALLS = {"recover": {"install_cmd"}, "beatcheck": {"pythonw"}}

def _root(n):
    """The leftmost name of an expression: (bak / 'x').write_bytes -> 'bak'; Path.home().joinpath -> 'Path'."""
    while True:
        if isinstance(n, ast.Name): return n.id
        n = n.left if isinstance(n, ast.BinOp) else n.value if isinstance(n, (ast.Attribute, ast.Subscript)) else n.func if isinstance(n, ast.Call) else None
        if n is None: return ""

def _strip_docs(tree):
    for n in ast.walk(tree):
        body = getattr(n, "body", None)
        if isinstance(n, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and body and isinstance(body[0], ast.Expr) \
           and isinstance(body[0].value, ast.Constant) and isinstance(body[0].value.value, str):
            n.body = body[1:] or [ast.Pass()]
    return tree

def code_only(src):
    """The script's code with docstrings and comments dropped (the owner's words about what it does are not code)."""
    return ast.unparse(_strip_docs(ast.parse(src)))

def _consts(tree):
    """{NAME: value} of module-level constant assignments (NAME = c, or A, B = c1, c2)."""
    out = {}
    for n in tree.body:
        if not isinstance(n, ast.Assign): continue
        for t in n.targets:
            if isinstance(t, ast.Name) and isinstance(n.value, ast.Constant): out[t.id] = n.value.value
            elif isinstance(t, ast.Tuple) and isinstance(n.value, ast.Tuple) and len(t.elts) == len(n.value.elts):
                for a, b in zip(t.elts, n.value.elts):
                    if isinstance(a, ast.Name): out[a.id] = b.value if isinstance(b, ast.Constant) else ast.unparse(b)
    return out

def _assigned(tree, name):
    """Every expression text assigned to `name` anywhere (plain assignment)."""
    return [ast.unparse(n.value) for n in ast.walk(tree) if isinstance(n, ast.Assign) for t in n.targets if isinstance(t, ast.Name) and t.id == name]

def refusal(src, entry, never=()):
    """'' when the script is in the PC-setting class under this registry entry, else the reason."""
    entry = entry or {}
    scope = entry.get("scope")
    if scope not in SCOPES: return f"pc-setting needs scope {SCOPES} in the registry (scope: {scope!r})"
    if not str(entry.get("reason") or "").strip(): return "pc-setting needs a reason in the registry (why an agent may run it)"
    if entry.get("secret"): return "a secret script is the owner's (secret)"
    try: tree = ast.parse(src)
    except SyntaxError: return "the script does not parse"
    c = _consts(tree)
    why = _imports(tree, scope) or _names(tree) or _writes(tree, scope) or _subprocess(tree, scope)
    if why: return why
    why = _config(tree, c, entry) if scope == "runner-config" else _task(tree, c, entry)
    if why: return why
    text = code_only(src)
    if scope == "runner-config": text = re.sub(r"\bloc\.unlink\(missing_ok=True\)", "loc_rollback()", text)      # undoing its own just-made file is the one delete allowed
    for label, rx in never:
        if label.startswith("a secret shown"): rx = rx.replace(r"|\bkey\b", "")      # a config KEY name is not a secret; the key-name check above covers it
        if re.search(rx, text, re.I): return label
    return ""

def _imports(tree, scope):
    ok = IMPORTS[scope]
    for n in ast.walk(tree):
        names = [a.name for a in n.names] if isinstance(n, ast.Import) else [n.module or ""] if isinstance(n, ast.ImportFrom) else []
        for m in names:
            if m.split(".")[0] not in ok: return f"import not allowed in this class: {m}"
        if isinstance(n, ast.ImportFrom) and n.module and n.module.split(".")[0] in ("os", "subprocess", "shutil"): return f"from-import not allowed: {n.module}"
    return ""

def _names(tree):
    for n in ast.walk(tree):
        if isinstance(n, ast.Name) and n.id in BANNED_NAMES: return f"not allowed in this class: {n.id}"
        if isinstance(n, ast.Attribute) and n.attr in BANNED_ATTRS: return f"not allowed in this class: .{n.attr}"
        if isinstance(n, (ast.Subscript, ast.Attribute)) and isinstance(getattr(n, "ctx", None), (ast.Store, ast.Del)) and _root(n) == "os": return "writes the environment"
    return ""

def _writes(tree, scope):
    ok = WRITE_ROOTS[scope]
    for n in ast.walk(tree):
        if not (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)): continue
        a = n.func.attr
        if a == "unlink":
            if not (scope == "runner-config" and _root(n.func.value) == "loc" and isinstance(n.func.value, ast.Name)
                    and [k.arg for k in n.keywords] == ["missing_ok"] and not n.args): return "a delete (unlink) other than undoing its own new config file"
        elif a in WRITE_ATTRS and not (isinstance(n.func.value, ast.Name) and n.func.value.id in ("sys",) and a == "write"):
            if _root(n.func.value) not in ok: return f"writes somewhere else than the config file or its backup (.{a} on {ast.unparse(n.func.value)[:40]})"
    return ""

def _subprocess(tree, scope):
    fns = {f.name: f for f in ast.walk(tree) if isinstance(f, ast.FunctionDef)}
    inside = {id(x) for x in ast.walk(fns["_run"])} if "_run" in fns else set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == "subprocess" and not (isinstance(n.ctx, ast.Load) and n.attr in ("run", "SubprocessError", "DEVNULL")):
            return f"subprocess.{n.attr} is not allowed in this class"
        if not (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and isinstance(n.func.value, ast.Name) and n.func.value.id == "subprocess"): continue
        a0 = n.args[0] if n.args else None
        if scope == "runner-config":
            if not (isinstance(a0, ast.List) and [getattr(e, "value", None) for e in a0.elts] == ["git", "rev-parse", "--show-toplevel"]): return "runs a command other than git rev-parse --show-toplevel"
        elif not (id(n) in inside and isinstance(a0, ast.Name) and a0.id == "cmd"): return "runs a command outside the _run(cmd) wrapper"
    return ""

def _config(tree, c, entry):
    if c.get("LOCAL") != LOCAL_CONFIG: return f"it does not write exactly {LOCAL_CONFIG} (LOCAL = {c.get('LOCAL')!r})"
    key = c.get("KEY")
    if not isinstance(key, str) or not KEY_OK.match(key) or KEY_REFUSED.search(key): return f"config key not allowed in this class (money, keys, permissions, plans...): {key!r}"
    if entry.get("config_key") != key: return f"the config key of the script ({key}) is not the one the registry names ({entry.get('config_key')!r})"
    for n in tree.body:       # LOCAL, KEY, WANT... = "path", "key", 1, 0: every other value is a plain int
        if isinstance(n, ast.Assign) and isinstance(n.value, ast.Tuple) and any(isinstance(t, ast.Tuple) and any(getattr(e, "id", "") == "KEY" for e in t.elts) for t in n.targets):
            if any(not (isinstance(v, ast.Constant) and (isinstance(v.value, int) and not isinstance(v.value, bool) or v.value in (LOCAL_CONFIG, key))) for v in n.value.elts):
                return "the config values must be plain whole numbers"
    if _assigned(tree, "loc") != ["root / LOCAL"]: return "the config file must be root / LOCAL"
    if any(not re.search(r"factory_backups|tempfile\.gettempdir\(\)", x) for x in _assigned(tree, "bak")): return "the backup folder must be outside the repo (factory_backups or the temp folder)"
    if entry.get("task") or entry.get("scope") != "runner-config": return "a runner-config script has no task"
    return ""

def _task(tree, c, entry):
    t = c.get("TASK"); own = OWN_TASKS.get(entry.get("task"))
    if not own: return f"the registry task {entry.get('task')!r} is not one of our own scheduled tasks {tuple(OWN_TASKS)}"
    if t != own: return f"the task of the script ({t!r}) is not the own task the registry names ({entry.get('task')!r})"
    if entry.get("config_key"): return "an own-task script has no config key"
    for n in ast.walk(tree):
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and TASK_BAD_STR.search(n.value): return f"a string the class does not allow: {n.value[:40]!r}"
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and isinstance(n.func.value, ast.Name) and n.func.value.id in MODULE_CALLS \
           and n.func.attr not in MODULE_CALLS[n.func.value.id]: return f"calls {n.func.value.id}.{n.func.attr}, not allowed"
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in ("run", "_run"):
            a0 = n.args[0] if n.args else None
            if isinstance(a0, ast.Name) and a0.id == "cmd": continue
            if not isinstance(a0, ast.List): return "runs a command that is not a literal list or cmd"
            el = a0.elts
            if not (len(el) >= 3 and all(isinstance(e, ast.Constant) for e in el[:2]) and el[0].value == "schtasks" and el[1].value in TASK_CMDS): return "runs something else than schtasks /Query or /Create"
            tn = [i for i, e in enumerate(el) if isinstance(e, ast.Constant) and e.value == "/TN"]
            if len(tn) != 1 or tn[0] + 1 >= len(el) or not (isinstance(el[tn[0] + 1], ast.Name) and el[tn[0] + 1].id == "TASK"): return "schtasks must act on TASK (our own task) only"
    if any(not re.fullmatch(r"recover\.install_cmd\(.*\)", x, re.S) for x in _assigned(tree, "cmd")): return "the command to run must come from recover.install_cmd"
    return ""
