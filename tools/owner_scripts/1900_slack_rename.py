#!/usr/bin/env python3
"""#1900 owner script: rename the Slack channels <old>-<topic> -> factory-<topic> (and the private dot channel) by channel id; history and pins stay.
Agents never run it. The old prefix is found by itself from the channel list (the one X- with all topic channels present); the optional private file old_prefix overrides it. It is never in the repo. Backup first (the old names, in rename_backup.json next to it: a record only; --undo swaps the prefixes back using old_prefix, which the script saves after the rename); changes nothing on a name clash.
  --check  = dry run: lists old and new names, changes NOTHING (no rename, no backup).
  --undo   = renames factory-<topic> back to <old>-<topic>.
  any other flag stops with exit 2 BEFORE any change.
Run from the repo root: python3 tools/owner_scripts/1900_slack_rename.py [--check|--undo]"""
import argparse, json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent)); import _py   # #2431: the python path to print

def main(argv, conf=None, api=None):
    """-> 0 done / already done / check, 1 nothing changed (reason printed). The arguments are parsed FIRST (an unknown flag = exit 2 from argparse, no import, no change)."""
    a = parse(argv)
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "runner"))
    try: import slack_bridge as B
    except ImportError as e: print("Run it from the repo root (the runner folder was not found):", e, "Nothing changed."); return 1
    conf = conf or B.load_conf()
    if not conf: print("Slack is not configured (no tokens in the private folder). Nothing changed."); return 1
    if api is None:
        import slack_io as IO; api = IO.SlackTopicsApi(conf.bot); api.list = api.list_all      # the private dot channel is listed too
    home = Path(conf.dir)
    try: old = (home / "old_prefix").read_text(encoding="utf-8").strip()
    except OSError: old = ""
    if not old.endswith("-") or old == B.PREFIX: old = B.detect_old_prefix(api.list())      # #1900 no hand-made file needed
    if not old: print("No old prefix found (no single X- with all topic channels; already renamed? then --undo needs the saved old_prefix). Nothing changed."); return 1
    src, dst = (B.PREFIX, old) if a.undo else (old, B.PREFIX)
    plan, _ = B.run_rename(api, src, dst, dot_id=getattr(conf, "dot_channel", "") or "")
    for cid, x, y, st in plan: print(f"{st:9} {cid or '-':12} {x} -> {y}")
    if any(p[3] == "conflict" for p in plan): print("A target name already belongs to another channel. Nothing changed."); return 1
    todo = [p for p in plan if p[3] == "rename"]
    if a.check: print(f"CHECK: would rename {len(todo)} channel(s). Nothing changed."); return 0
    if not todo: print("Nothing to rename (already done)."); return 0
    bk = home / "rename_backup.json"; bk.write_text(json.dumps([{"id": c, "name": x} for c, x, _y, _s in todo]), encoding="utf-8"); print("Backup:", bk)
    B.run_rename(api, src, dst, dot_id=getattr(conf, "dot_channel", "") or "", apply=True)
    if not a.undo and not (home / "old_prefix").exists(): (home / "old_prefix").write_text(old + "\n", encoding="utf-8")      # kept for --undo and the bridge's restart net (private folder, never the repo)
    print(f"Done: {len(todo)} renamed. Undo: {_py.cmd("tools/owner_scripts/1900_slack_rename.py")} {'' if a.undo else '--undo'}".rstrip()); return 0

def parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    g = ap.add_mutually_exclusive_group(); g.add_argument("--check", action="store_true"); g.add_argument("--undo", action="store_true")
    return ap.parse_args(argv)

if __name__ == "__main__":
    try: import _start; _start.begin(__file__)   # #4100: repo root from this file, not the current folder; #4113: a held script refuses
    except ModuleNotFoundError: pass   # a lone copy of the script (no _start.py next to it) runs as before
    sys.exit(main(sys.argv[1:]))
