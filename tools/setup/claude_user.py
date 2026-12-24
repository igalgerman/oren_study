#!/usr/bin/env python3
"""#5514: the user's own Claude Code settings that the role sessions need on a factory machine: permission mode and rules, phone push, user-level
instructions, and the first-start dialogs. setup.sh runs `check` (read only; names only, never a value or a line of the private text); the owner's
command tools/owner_scripts/5514_claude_user.py uses `pick` / `apply` / `undo`. Agents never write these settings themselves.
  python3 tools/setup/claude_user.py MAIN_CHECKOUT ...    one line per point: OK<tab>name  or  MISSING<tab>name: the one step
Test: tools/test_setup_linux.py, tools/test_claude_user.py"""
import json, os, shutil, sys, time
from pathlib import Path

KEYS = ("agentPushNotifEnabled", "inputNeededNotifEnabled", "skipDangerousModePermissionPrompt", "skipAutoPermissionPrompt")   # phone push; the accepted mode warnings
PERMS = ("defaultMode", "allow", "deny", "ask")          # not additionalDirectories: those are paths of the old machine
ACCEPT = {"bypassPermissions": "skipDangerousModePermissionPrompt", "auto": "skipAutoPermissionPrompt"}   # a mode that asks once
APPLY = "on the old machine run python3 tools/owner_scripts/5514_claude_user.py"

def claude_dir(): return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
def state_file():
    """Claude Code's own file of answered dialogs."""
    return (claude_dir() if os.environ.get("CLAUDE_CONFIG_DIR") else Path.home()) / ".claude.json"

def _json(path):
    """-> the object; {} when there is no file; None when it cannot be read as an object."""
    try: d = json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError: return {}
    except (OSError, ValueError): return None
    return d if isinstance(d, dict) else None

def _text(path):
    try: return Path(path).read_text(encoding="utf-8")
    except (OSError, ValueError): return ""

def _perms(settings):
    p = settings.get("permissions")
    return p if isinstance(p, dict) else {}

def check(checkouts):
    """-> [(name, ok, the one step)]. checkouts = the folders where the role sessions start."""
    s, st = _json(claude_dir() / "settings.json") or {}, _json(state_file()) or {}
    perms, projects = _perms(s), st.get("projects") if isinstance(st.get("projects"), dict) else {}
    trusted = lambda d: any((projects.get(str(x)) or {}).get("hasTrustDialogAccepted") for x in (d, *d.parents))   # a trusted folder covers the ones inside
    open_ = [str(d) for d in map(Path, checkouts) if not trusted(d)]
    mode = perms.get("defaultMode")
    out = [("permission mode", bool(mode), APPLY),
           ("permission rules", any(perms.get(k) for k in ("allow", "deny", "ask")), APPLY),
           ("phone push setting", s.get("agentPushNotifEnabled") is True, APPLY),
           ("user instructions", bool(_text(claude_dir() / "CLAUDE.md").strip()), APPLY),
           ("login and theme dialog", st.get("hasCompletedOnboarding") is True, "run `claude` once and answer its questions"),
           ("folder trust dialog", not open_, f"run `claude` in {open_[0] if open_ else 'the work folder'} and answer Yes to trust it"),
           ("remote control dialog", st.get("remoteDialogSeen") is True, "run `claude`, type /remote-control and answer yes")]
    if mode in ACCEPT: out.append(("permission mode dialog", s.get(ACCEPT[mode]) is True, f"run `claude --permission-mode {mode}` and accept the warning"))
    return out

def pick(folder=None):
    """What this machine gives to the other one. -> payload, or a str: why not."""
    folder = Path(folder or claude_dir()); s = _json(folder / "settings.json"); text = _text(folder / "CLAUDE.md")
    if s is None: return "settings.json here cannot be read"
    perms = {k: v for k, v in _perms(s).items() if k in PERMS}
    lack = [n for n, ok in (("permission mode", perms.get("defaultMode")), ("phone push setting", s.get("agentPushNotifEnabled") is True), ("user instructions", text.strip())) if not ok]
    if lack: return "not set on this machine: " + ", ".join(lack)
    return {"permissions": perms, "settings": {k: s[k] for k in KEYS if k in s}, "instructions": text}

def apply(payload, backups, check_only=False, folder=None):
    """Write the payload over this machine's user settings, after a backup. -> (ok, lines); names only."""
    folder = Path(folder or claude_dir()); sf, mf = folder / "settings.json", folder / "CLAUDE.md"
    old = _json(sf)
    if old is None: return False, [f"{sf} is not readable JSON. Nothing changed."]
    new = {**old, **{k: v for k, v in payload["settings"].items() if k in KEYS}, "permissions": {**_perms(old), **{k: v for k, v in payload["permissions"].items() if k in PERMS}}}
    change = [n for n, differs in (("permission mode and rules", new["permissions"] != _perms(old)),
                                   ("phone push setting", any(new.get(k) != old.get(k) for k in KEYS)),
                                   ("user instructions", _text(mf) != payload["instructions"])) if differs]
    if not change: return True, ["Already done: nothing to change."]
    if check_only: return True, ["CHECK: would back up and change: " + ", ".join(change) + ". Nothing changed."]
    stamp = time.strftime("%Y%m%d-%H%M%S"); keep = Path(backups) / f"5514-{stamp}-{time.time_ns() % 10**9:09d}"
    keep.mkdir(parents=True, mode=0o700)
    had = [p.name for p in (sf, mf) if p.is_file()]
    for n in had: shutil.copy2(folder / n, keep / n)
    (keep / "manifest.json").write_text(json.dumps({"had": had}), encoding="utf-8")
    folder.mkdir(parents=True, exist_ok=True)
    for path, text in ((sf, json.dumps(new, indent=2, ensure_ascii=False) + "\n"), (mf, payload["instructions"])):
        tmp = path.with_name(path.name + ".tmp"); tmp.write_text(text, encoding="utf-8"); os.replace(tmp, path)
    return True, [f"Backup: {keep}", "Changed: " + ", ".join(change) + "."]

def undo(backups, check_only=False, folder=None):
    """Put back what the newest apply replaced. -> (ok, lines)"""
    folder = Path(folder or claude_dir())
    kept = sorted(p.parent for p in Path(backups).glob("5514-*/manifest.json"))
    if not kept: return False, ["No backup to undo. Nothing changed."]
    keep = kept[-1]
    if check_only: return True, [f"CHECK: would put back {keep}. Nothing changed."]
    had = json.loads((keep / "manifest.json").read_text(encoding="utf-8"))["had"]
    for n in ("settings.json", "CLAUDE.md"):
        if n in had: shutil.copy2(keep / n, folder / n)
        else: (folder / n).unlink(missing_ok=True)
    os.replace(keep / "manifest.json", keep / "undone.json")
    return True, [f"Put back from {keep}."]

if __name__ == "__main__":
    for name, ok, step in check(sys.argv[1:]): print(f"OK\t{name}" if ok else f"MISSING\t{name}: {step}")
