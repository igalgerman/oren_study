#!/usr/bin/env python3
"""Owner script (#1858, #1486, #1673): adds one narrow allow rule per approved helper command to .claude/settings.local.json. Agents never run it.
Rules: a rule is a fixed command prefix (Claude's `Bash(<prefix>:*)`), never `Bash(*)`, `python3 *` or a shell; rules already there are not added twice;
backup first (outside the repo, path printed); change nothing if something is unexpected (unreadable or non-JSON file); undo is printed.
  --check  = dry run: changes NOTHING (no file, no backup) and lists the rules it would add.
  any other flag stops with an error and exit code 2 BEFORE any change (strict argparse below).
Run from the repo root: python3 tools/owner_scripts/1858_allow_rules.py [--check]"""
import argparse, json, os, re, shutil, sys, time
from pathlib import Path

SETTINGS = ".claude/settings.local.json"
# the helpers the owner approved: (name, exact command prefix). The prefix ends at the subcommand, so only that helper+subcommand matches.
HELPERS = [
    ("relay record (owner words with a message id, #1855)", "python3 tools/runner/relay.py record"),
    ("relay verify (inspector checks id + words, #1855)",   "python3 tools/runner/relay.py verify"),
    ("Slack post (inspector, filtered by the bridge)",       "python3 tools/runner/slack_io.py post"),
    ("status (T0, dot_ops)",                                 "python3 tools/runner/dot_ops.py status"),
    ("owner to-do list (T0, dot_ops)",                       "python3 tools/runner/dot_ops.py owner_todo_list"),
    ("handoff show (T0, dot_ops)",                           "python3 tools/runner/dot_ops.py handoff_show"),
    ("notes board (T0, dot_ops)",                            "python3 tools/runner/dot_ops.py notes_board"),
    ("add task (T1, dot_ops)",                               "python3 tools/runner/dot_ops.py add_task"),
    ("ask owner (T1, dot_ops)",                              "python3 tools/runner/dot_ops.py ask_owner"),
    ("task orchestrator (T1, dot_ops)",                      "python3 tools/runner/dot_ops.py task_orchestrator"),
    ("task executor (T1, dot_ops)",                          "python3 tools/runner/dot_ops.py task_executor"),
    ("issue comment (T1, dot_ops)",                          "python3 tools/runner/dot_ops.py issue_comment"),
    ("issue label (T1, dot_ops)",                            "python3 tools/runner/dot_ops.py issue_label"),
    ("issue unlabel (T1, dot_ops)",                          "python3 tools/runner/dot_ops.py issue_unlabel"),
    ("owner to-do add (T1, dot_ops)",                        "python3 tools/runner/dot_ops.py owner_todo_add"),
]
SHELL_CHARS = re.compile(r"[;&|`$<>(){}\n\\*]")

def rule(prefix): return f"Bash({prefix}:*)"
def rules(): return [rule(p) for _, p in HELPERS]

def matches(rl, command):
    """Does allow rule `rl` allow this exact command line? Prefix match on whole words; any shell metacharacter in the command -> no."""
    m = re.fullmatch(r"Bash\((.+):\*\)", rl)
    if not m or SHELL_CHARS.search(command): return False
    p = m.group(1); return command == p or command.startswith(p + " ")

def main(check=False, root=None, backup_dir=None):
    """-> 0 done / already done, 1 nothing changed (a reason is printed), 3 stopped half-way (what to undo is printed; 2 is only for an unknown flag)."""
    root = Path(root or Path(__file__).resolve().parents[2]); f = root / SETTINGS
    cur_text = None; data = {}
    if f.exists():
        try: cur_text = f.read_text(encoding="utf-8"); data = json.loads(cur_text) if cur_text.strip() else {}
        except (OSError, ValueError): print(f"{f} cannot be read as JSON. Nothing changed."); return 1
        if not isinstance(data, dict) or not isinstance(data.get("permissions", {}), dict) or not isinstance(data.get("permissions", {}).get("allow", []), list):
            print(f"{f} has an unexpected shape. Nothing changed."); return 1
    have = data.get("permissions", {}).get("allow", [])
    new = [r for r in rules() if r not in have]
    if not new: print("Already done. Nothing changed."); return 0
    if check:
        print(f"CHECK: would back up {SETTINGS} outside the repo and add {len(new)} allow rules:"); [print("  " + r) for r in new]; print("Nothing changed."); return 0
    bak = Path(backup_dir or Path(os.environ.get("OREN_HOME") or Path.home() / "factory_backups")) / f"settings.local.json.{time.strftime('%Y%m%d-%H%M%S')}"
    try:
        bak.parent.mkdir(parents=True, exist_ok=True)
        if f.exists(): shutil.copy2(f, bak); print(f"Backup: {bak}")
        else: bak.write_text("", encoding="utf-8"); print(f"No settings file before; empty marker: {bak}")
        data.setdefault("permissions", {}).setdefault("allow", []).extend(new)
        f.parent.mkdir(parents=True, exist_ok=True); f.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    except OSError as e: print(f"Stopped half-way ({type(e).__name__}). Undo: restore {bak} over {f} (empty marker = delete {f})"); return 3
    print(f"Done. Added {len(new)} rules. Undo: restore {bak} over {f}" + (" (empty marker = delete the file)" if cur_text is None else "")); return 0

def parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("--check", action="store_true", help="dry run: change nothing, print what would be done")
    return ap.parse_args(argv)

if __name__ == "__main__":
    try: import _start; _start.begin(__file__)   # #4100: repo root from this file, not the current folder; #4113: a held script refuses
    except ModuleNotFoundError: pass   # a lone copy of the script (no _start.py next to it) runs as before
    sys.exit(main(check=parse(sys.argv[1:]).check))
