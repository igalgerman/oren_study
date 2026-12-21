"""#4119 the PC-setting class of the script gate (owner yes, 14 Dec 2026): an owner script of registry kind `pc-setting` may be run by an agent through
script_gate.py after the independent approver, ONLY when it is one of the three reviewed scripts, pinned here by the sha256 of its file content:
  scope runner-config: sets ONE int key of the local runner config (tools/runner/config.local.toml, the untracked file), or
  scope own-task:      re-installs one of OUR OWN Windows scheduled tasks (OWN_TASKS).
A source check is not an enforcement boundary, so there is none: ANY other file, a fourth script or one changed byte is refused (a new script = a new pin in an owner-merge PR).
The class also needs the #4119 wording in CLAUDE.md on main: while main does not carry it, the whole class is refused (gate and rule never take effect separately).
  refusal(data, entry, claude_md=None) -> '' when the script is in the class, else the reason (the gate prints 'never: <reason>' and the owner gets the card)."""
import ast, hashlib, os, re, subprocess
from pathlib import Path

SCOPES = ("runner-config", "own-task")
RULE_MARK = "Scripts that show a secret, change Claude settings or a rule's meaning, or touch money, privacy, deletes or force pushes are never auto-run (kind `pc-setting`, #4119, is none of these: a local runner key or own Windows task); wording-only edits run via `wording_gate.py` (reviewer + owner's chat yes on the diff, #4112)."      # the exact new rule sentence (REPO[3][1] of tools/owner_scripts/4119_pc_setting_rule.py); a bare word is not enough
PINNED = {"3765_week_stop_100.py": ("7234c3d6f0cb2161695433721232f697a92ae0612b0cf6afe232d7c945d53597", "runner-config"),
          "2596_fast_local.py": ("58a709ece24deebb949bd77fa14a06efb37c9ea314a2e80b599ef709bd912489", "runner-config"),
          "1890_recover_task.py": ("733ab3adacf068c3c49c057160f741b91e4619b4dfe1195a91d5af0c0b0b843b", "own-task")}
def _recover_task():
    """The name of the recover logon task, read (not imported) from recover.py: one source for it."""
    try: return next(n.value.value for n in ast.parse((Path(__file__).resolve().parent / "recover.py").read_text(encoding="utf-8")).body
                     if isinstance(n, ast.Assign) and any(getattr(t, "id", "") == "TASK" for t in n.targets) and isinstance(n.value, ast.Constant))
    except (OSError, SyntaxError, StopIteration): return ""
OWN_TASKS = {"recover": _recover_task()}       # our own Windows scheduled tasks: registry key -> task name; a new one is added here in an owner-merge PR
KEY_OK = re.compile(r"^[a-z][a-z0-9_]{2,40}$")
KEY_REFUSED = re.compile(r"cost|credit|budget|plan|money|paid|price|bill|pay|spend|token|secret|key|pass|perm|allow|deny|privacy|kid|play|delet|force|merge|approv|model|setting|claude|owner", re.I)

def main_claude_md():
    """CLAUDE.md as it is on origin/main ('' when it cannot be read: then the class stays refused)."""
    root = Path(__file__).resolve().parent.parent.parent
    try: return subprocess.run(["git", "show", "origin/main:CLAUDE.md"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30, cwd=str(root), creationflags=0x08000000 if os.name == "nt" else 0).stdout
    except (OSError, subprocess.SubprocessError): return ""

def refusal(data, entry, claude_md=None):
    """'' when this exact file content is one of the pinned scripts under its registry entry, else the reason."""
    entry = entry or {}
    if RULE_MARK not in (main_claude_md() if claude_md is None else claude_md): return "the #4119 wording is not in CLAUDE.md on main yet: the whole pc-setting class is refused"
    scope = entry.get("scope")
    if scope not in SCOPES: return f"pc-setting needs scope {SCOPES} in the registry (scope: {scope!r})"
    if not str(entry.get("reason") or "").strip(): return "pc-setting needs a reason in the registry (why an agent may run it)"
    if entry.get("secret"): return "a secret script is the owner's (secret)"
    pin = PINNED.get(entry.get("file"))
    if not pin: return f"not one of the three reviewed pc-setting scripts: {entry.get('file')!r}"
    if hashlib.sha256(data).hexdigest() != pin[0]: return "the script content differs from the reviewed one (pinned by hash)"
    if scope != pin[1]: return f"the registry scope {scope!r} is not the reviewed one ({pin[1]})"
    return ""
