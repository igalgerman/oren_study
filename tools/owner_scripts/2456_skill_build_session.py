#!/usr/bin/env python3
"""Owner script (#2456, #1486, #1673): Skill Creator only in ONE dedicated build session. Agents never run it (only --check, and the script gate #2422 is not merged yet).
Smallest mechanism: Claude Code takes an extra settings file from the command line (`claude --settings FILE`), and that beats the repo's .claude/settings.local.json
(where Skill Creator is switched off). So the script writes two small files OUTSIDE the repo, in the private folder/skill-build/:
  settings.json            = {"enabledPlugins": {"skill-creator@claude-plugins-official": true}}   (nothing else)
  start-build-session.cmd  = opens the repo folder and starts `claude --settings <that file>`
The repo's .claude/settings*.json and every routine session stay exactly as they are (routine sessions never load Skill Creator).
Rules: backup first (an existing file of the same name is copied to the private folder/backups/2456_skill_build/ and the path printed); change nothing if something is unexpected
(the plugin is not installed, no `claude` on the path, the folder is not writable); the undo is printed.
  --check  = dry run: changes NOTHING (no file, no backup) and prints what it would write.
  --undo   = removes the two files (and puts a backed-up older copy back, if one was made).
  any other flag stops with an error and exit code 2 BEFORE any change (strict argparse below).
Run from the repo root (the PC's python: config owner_python): python3 tools/owner_scripts/2456_skill_build_session.py [--check | --undo]
Start the build session afterwards by double-clicking the private folder/skill-build/start-build-session.cmd (or run it from a terminal)."""
import argparse, json, os, shutil, sys, time
from pathlib import Path

PLUGIN = "skill-creator@claude-plugins-official"
REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(REPO / "tools" / "runner"))
try:
    from scrub import HOME   # the private folder (one definition, #1824: no name literal here)
except ImportError:          # a bare copy of the script (the flags test): same default folder
    HOME = Path.home() / ".o" "ren"

try:
    import _py               # #2431: the python and the full script path of a printed line
    def printed(args): return _py.cmd(args)
except ImportError:          # a bare copy of the script
    def printed(args): return "python3 " + args

def paths(home=None):
    d = Path(home or HOME) / "skill-build"
    return d, d / "settings.json", d / "start-build-session.cmd"

def plugin_installed(user_home=None):
    """True when the user's plugin list has Skill Creator (a read of ~/.claude/plugins/installed_plugins.json)."""
    try:
        f = Path(user_home or Path.home()) / ".claude" / "plugins" / "installed_plugins.json"
        return PLUGIN in (json.loads(f.read_text(encoding="utf-8")).get("plugins") or {})
    except (OSError, ValueError): return False

def cmd_text(settings, repo, claude):
    return ('@echo off\r\n:: #2456 the dedicated Skill Creator build session; routine sessions are started the usual way and do not load it\r\n'
            'cd /d "%s"\r\n"%s" --settings "%s"\r\n' % (str(repo).replace("/", "\\"), claude, str(settings).replace("/", "\\")))

def main(check=False, undo=False, home=None, repo=None, user_home=None, claude=None, out=print, now=None):
    """-> 0 done / already done / check, 1 nothing changed (a reason is printed), 2 stopped half-way (what to undo is printed)."""
    d, st, cmd = paths(home)
    bkdir = Path(home or HOME) / "backups" / "2456_skill_build" / (now or time.strftime("%Y%m%d-%H%M%S"))
    if undo:
        have = [p for p in (st, cmd) if p.exists()]
        if not have: out("Nothing to undo: no build-session files. Nothing changed."); return 0
        if check: out("CHECK: would remove %s and restore a backed-up older copy if there is one. Nothing changed." % ", ".join(p.name for p in have)); return 0
        for p in have: p.unlink()
        older = sorted((Path(home or HOME) / "backups" / "2456_skill_build").glob("*/" + st.name))
        for src in ((older[-1], older[-1].with_name(cmd.name)) if older else ()):
            if src.exists(): d.mkdir(parents=True, exist_ok=True); shutil.copy2(src, d / src.name)
        try: d.rmdir()
        except OSError: pass
        out("Removed the build-session files. Routine sessions were never changed."); return 0
    if not plugin_installed(user_home): out("Skill Creator (%s) is not in ~/.claude/plugins/installed_plugins.json: install it first. Nothing changed." % PLUGIN); return 1
    claude = claude or shutil.which("claude")
    if not claude: out("The `claude` command is not on the path. Nothing changed."); return 1
    repo = Path(repo or REPO)
    if not (repo / ".claude" / "settings.json").is_file(): out("Not the repo checkout (no .claude/settings.json). Nothing changed."); return 1
    want_settings = json.dumps({"enabledPlugins": {PLUGIN: True}}, indent=2) + "\n"
    want_cmd = cmd_text(st, repo, claude)
    if st.exists() and cmd.exists() and st.read_text(encoding="utf-8") == want_settings and cmd.read_bytes() == want_cmd.encode("utf-8"):
        out("Already set up: %s. Nothing changed." % cmd); return 0
    if check:
        out("CHECK: would write %s (only enabledPlugins: %s = true) and %s (cd to the repo, then claude --settings that file); an older copy of either is backed up first. "
            "The repo .claude files are not touched. Nothing changed." % (st, PLUGIN, cmd)); return 0
    try:
        d.mkdir(parents=True, exist_ok=True)
        old = [p for p in (st, cmd) if p.exists()]
        if old:
            bkdir.mkdir(parents=True, exist_ok=True)
            for p in old: shutil.copy2(p, bkdir / p.name)
            out("Backup: %s" % bkdir)
        st.write_text(want_settings, encoding="utf-8"); cmd.write_bytes(want_cmd.encode("utf-8"))
    except OSError as e:
        out("Could not write the files (%s). Undo: %s" % (type(e).__name__, printed("tools/owner_scripts/2456_skill_build_session.py --undo"))); return 2
    out("Done. Start the build session with: %s" % cmd)
    out("Undo: %s" % printed("tools/owner_scripts/2456_skill_build_session.py --undo"))
    return 0

def parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--check", action="store_true", help="dry run: change nothing, print what would be done")
    g.add_argument("--undo", action="store_true", help="remove the build-session files")
    return ap.parse_args(argv)

if __name__ == "__main__":
    try: import _start; _start.begin(__file__)   # #4100: repo root from this file, not the current folder; #4113: a held script refuses
    except ModuleNotFoundError: pass   # a lone copy of the script (no _start.py next to it) runs as before
    a = parse(sys.argv[1:]); sys.exit(main(check=a.check, undo=a.undo))
