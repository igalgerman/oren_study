#!/usr/bin/env python3
"""#5605 (server move, #5303): write the backup settings of a server (backup.toml in the private folder) with this machine's paths.
On the server, from the checkout, as the factory user, after tools/setup/setup.sh:
    python3 tools/setup/server_backup.py --check      dry run: changes nothing
    python3 tools/setup/server_backup.py              writes it; a second run prints `nothing to change`
The paths come from the runner settings of this machine. A file that this script did not write is left as it is; its own file is copied to
owner_backups/ before a change. It never makes or copies a key: backup.pub (it only locks) is named when missing.
Test: tools/test_server_backup.py"""
import argparse, json, os, sys, time
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1]
for _d in ("backup", "runner"): sys.path.insert(0, str(TOOLS / _d))
import atomic_io, backup, localcfg, scrub

MARK = "# written by tools/setup/server_backup.py"

def places(cfg, claude):
    """-> ({entry: path}, [what is left out until it exists]). The same entry names as tools/backup/backup.example.toml."""
    main = Path(cfg["main_checkout"]); handoff = Path(cfg["inspector_handoff"])
    pack = {"runs": main / "tools" / "runner" / ".runs", "private": scrub.HOME, "config": main / "tools" / "runner" / localcfg.LOCAL,
            "handoff": handoff, "reports": Path(cfg["reports_dir"]), "claude": claude}
    later = []
    if not handoff.is_file():
        del pack["handoff"]; later.append(f"{handoff} is not there yet, so it is not listed: run this again after the move")
    return pack, later

def text_of(pack):
    return f"{MARK}: run it again after a path changes\n[pack]\n" + "".join(f"{k} = {json.dumps(v.as_posix(), ensure_ascii=False)}\n" for k, v in pack.items())

def main(argv, cfg=None, claude=None):
    ap = argparse.ArgumentParser(prog="server_backup.py", allow_abbrev=False, description="write this server's backup settings")
    ap.add_argument("--check", action="store_true", help="dry run: change nothing, print what would be done")
    try: a = ap.parse_args(argv)
    except SystemExit as e: return e.code
    cfg = cfg or localcfg.load(TOOLS / "runner")
    local = Path(cfg["main_checkout"]) / "tools" / "runner" / localcfg.LOCAL
    if not local.is_file(): print(f"no {local}: run `bash tools/setup/setup.sh` on this machine first. Nothing changed."); return 1
    claude = Path(claude or os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    target = scrub.HOME / backup.SETTINGS
    pack, later = places(cfg, claude)
    old = target.read_text(encoding="utf-8-sig") if target.is_file() else None
    if old is not None and not old.startswith(MARK):
        print(f"{target} is there and this script did not write it: look at it, or move it away and run again. Nothing changed."); return 1
    new = text_of(pack)
    if old == new: print("nothing to change")
    elif a.check: print(f"WOULD write {target} with: {', '.join(pack)}")
    else:
        for name, p in pack.items():      # backup.py refuses a listed folder that is not there
            if name in ("runs", "reports", "claude"): p.mkdir(parents=True, exist_ok=True)
        if old is not None:
            kept = scrub.HOME / "owner_backups" / f"5605-{time.strftime('%Y%m%d-%H%M%S')}-{backup.SETTINGS}"
            kept.parent.mkdir(parents=True, exist_ok=True); atomic_io.write_text(kept, old)
            print(f"Backup: {kept} (undo: copy it over {target})")
        target.parent.mkdir(parents=True, exist_ok=True); atomic_io.write_text(target, new)
        print(f"CHANGED wrote {target} with: {', '.join(pack)}")
    for t in later: print(f"NOTE {t}")
    if not (scrub.HOME / backup.PUBLIC).is_file():
        print(f"MISSING {scrub.HOME / backup.PUBLIC}: copy backup.pub from the private folder of the PC (it only locks; the private key stays off both machines)")
        return 1
    return 0

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
