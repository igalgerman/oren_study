#!/usr/bin/env python3
"""Owner script (#2055, #1486, #1673): hides the generic global skills that agent sessions never use (about 24k context per session) by setting
`skillOverrides: {<skill>: "off"}` in the owner's global Claude settings (~/.claude/settings.json, or $CLAUDE_CONFIG_DIR/settings.json). Agents never run it.
KEPT (never touched, this is the whole list of what stays): the factory skills batch, board-topics, three-repos, owner-round, play-review, bug, go, idea, status, task, undo,
the project copies mp-code-review, mp-pr, mp-tdd, mp-triage, and the dev helpers code-review, simplify, security-review, loop, run, init.
Everything else in HIDE below is switched off; an override the owner already set for a skill is left as it is.
Backup first (outside the repo, path printed); change nothing if something is unexpected (unreadable or non-JSON file, odd shape); undo is printed.
  --check  = dry run: changes NOTHING (no file, no backup) and lists the skills it would hide.
  any other flag stops with an error and exit code 2 BEFORE any change (strict argparse below).
Run from the repo root: python3 tools/owner_scripts/2055_trim_skills.py [--check]"""
import argparse, json, os, shutil, sys, time
from pathlib import Path

HIDE = [
    "session-start-hook", "update-config", "keybindings-help", "fewer-permission-prompts", "claude-api", "workflow-authoring", "plugin-authoring",
    "dataviz", "artifact-design", "artifact-diagramming", "artifact-capabilities",
    "cowork-plugin-management:cowork-plugin-customizer", "cowork-plugin-management:create-cowork-plugin",
    "anthropic-skills:artifact-emulator", "anthropic-skills:built-in-browser", "anthropic-skills:chrome-browser", "anthropic-skills:computer-use",
    "anthropic-skills:deep-research", "anthropic-skills:docs", "anthropic-skills:docx", "anthropic-skills:google-workspace", "anthropic-skills:import-memory",
    "anthropic-skills:morning", "anthropic-skills:pdf", "anthropic-skills:pptx", "anthropic-skills:skill-creator", "anthropic-skills:xlsx",
]
KEEP = ["batch", "board-topics", "three-repos", "owner-round", "play-review", "bug", "go", "idea", "status", "task", "undo",
        "mp-code-review", "mp-pr", "mp-tdd", "mp-triage", "code-review", "simplify", "security-review", "loop", "run", "init"]
assert not set(HIDE) & set(KEEP)

def settings_path(): return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "settings.json"

def main(check=False, settings=None, backup_dir=None):
    """-> 0 done / already done, 1 nothing changed (a reason is printed), 3 stopped half-way (what to undo is printed; 2 is only for an unknown flag)."""
    f = Path(settings or settings_path()); cur_text = None; data = {}
    if f.exists():
        try: cur_text = f.read_text(encoding="utf-8"); data = json.loads(cur_text) if cur_text.strip() else {}
        except (OSError, ValueError): print(f"{f} cannot be read as JSON. Nothing changed."); return 1
        if not isinstance(data, dict) or not isinstance(data.get("skillOverrides", {}), dict):
            print(f"{f} has an unexpected shape. Nothing changed."); return 1
    have = data.get("skillOverrides", {})
    new = [s for s in HIDE if s not in have]
    if not new: print("Already done. Nothing changed."); return 0
    if check:
        print(f"CHECK: would back up {f} outside the repo and hide {len(new)} skills:"); [print("  " + s) for s in new]; print("Nothing changed."); return 0
    bak = Path(backup_dir or Path(os.environ.get("OREN_HOME") or Path.home() / "factory_backups")) / f"settings.json.{time.strftime('%Y%m%d-%H%M%S')}"
    try:
        bak.parent.mkdir(parents=True, exist_ok=True)
        if f.exists(): shutil.copy2(f, bak); print(f"Backup: {bak}")
        else: bak.write_text("", encoding="utf-8"); print(f"No settings file before; empty marker: {bak}")
        data.setdefault("skillOverrides", {}).update({s: "off" for s in new})
        f.parent.mkdir(parents=True, exist_ok=True); f.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    except OSError as e: print(f"Stopped half-way ({type(e).__name__}). Undo: restore {bak} over {f} (empty marker = delete {f})"); return 3
    print(f"Done. Hid {len(new)} skills (new sessions only). Undo: restore {bak} over {f}" + (" (empty marker = delete the file)" if cur_text is None else "")); return 0

def parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("--check", action="store_true", help="dry run: change nothing, print what would be done")
    return ap.parse_args(argv)

if __name__ == "__main__":
    try: import _start; _start.begin(__file__)   # #4100: repo root from this file, not the current folder; #4113: a held script refuses
    except ModuleNotFoundError: pass   # a lone copy of the script (no _start.py next to it) runs as before
    sys.exit(main(check=parse(sys.argv[1:]).check))
