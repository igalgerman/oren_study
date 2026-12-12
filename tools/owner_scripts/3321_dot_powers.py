#!/usr/bin/env python3
"""Owner script (#3353, part of #3321): let the Dot start owner workers. Agents never run it.
Writes the private switch <private folder>/dot/relay_owner_order = {"on": true, "daily_cap": 3}. While it is on, a verified `ROY REQUEST <id> DO <task> "<owner words>"`
from the Dot starts an owner worker (owner_task.py start --via dot), at most 3 a day. The worker keeps its hard stops and never merges. No file = off (the default).
  --check   = dry run: only READS the switch file; changes NOTHING (no file, no backup) and prints what it would do.
  (none)    = back up the previous switch file (a small json in <private folder>/backups/3321_dot_powers/, no secret), then switch on.
  --undo    = switch off again (the file says "on": false; the cap stays). Works any time. With --check: a dry run of the undo.
  any other flag stops with exit code 2 BEFORE any change. A switch file that is not the expected small json is left as it is (nothing changed, exit 1).
Prints only the switch state: never a secret. Run from the repo root: python3 tools/owner_scripts/3321_dot_powers.py [--check | --undo]"""
import argparse, json, os, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent)); import _py   # #2431: the python path to print

ME = "tools/owner_scripts/3321_dot_powers.py"
HOME = Path(os.environ.get("OREN_HOME") or "~/.oren/").expanduser()
CAP = 3

def read(path):
    """-> (state, data): ('missing', None) | ('ok', {"on": bool, "daily_cap": int}) | ('unexpected', None)."""
    try: raw = path.read_text(encoding="utf-8")
    except FileNotFoundError: return "missing", None
    except OSError: return "unexpected", None
    try: d = json.loads(raw)
    except ValueError: return "unexpected", None
    cap = d.get("daily_cap") if isinstance(d, dict) else None
    if not isinstance(d, dict) or set(d) != {"on", "daily_cap"} or not isinstance(d["on"], bool) or not isinstance(cap, int) or isinstance(cap, bool) or cap < 0: return "unexpected", None
    return "ok", d

def main(check=False, undo=False, home=None, out=print, now=None):
    """-> 0 done / already done, 1 nothing changed (a reason is printed), 2 stopped half-way (what to undo is printed)."""
    home = Path(home or HOME); path = home / "dot" / "relay_owner_order"
    state, d = read(path)
    if state == "unexpected": out("The switch file %s is not the expected small json. Left as it is. Nothing changed." % path); return 1
    on = state == "ok" and d["on"]
    out("The Dot owner-order switch is %s%s." % ("ON" if on else "OFF", " (cap %d a day)" % d["daily_cap"] if on else ""))
    if undo:
        if not on: out("Already off. Nothing changed."); return 0
        new = {"on": False, "daily_cap": d["daily_cap"]}
        if check: out("CHECK: would back up the switch file, then set it off. Nothing changed."); return 0
    else:
        if on and d["daily_cap"] == CAP: out("Already on. Nothing changed."); return 0
        new = {"on": True, "daily_cap": CAP}
        if check: out("CHECK: would back up the switch file, then write it on with a cap of %d starts a day. Nothing changed." % CAP); return 0
    bk = home / "backups" / "3321_dot_powers" / (time.strftime("%Y%m%d-%H%M%S", time.localtime(now)) + ".json")
    bk.parent.mkdir(parents=True, exist_ok=True)
    bk.write_text(json.dumps({"before": d, "note": "undo = " + ME + " --undo"}), encoding="utf-8")
    out("Backup: %s" % bk)
    try: path.parent.mkdir(parents=True, exist_ok=True); path.write_text(json.dumps(new), encoding="utf-8")
    except OSError: out("The write failed. Check with: " + _py.cmd(ME + " --check")); return 2
    if undo: out("Done: the switch is OFF. To turn it on again: " + _py.cmd(ME)); return 0
    out("Done: the Dot may start up to %d owner workers a day. Undo: %s" % (CAP, _py.cmd(ME + " --undo"))); return 0

def parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("--check", action="store_true", help="dry run: change nothing, print what would be done")
    ap.add_argument("--undo", action="store_true", help="switch off again")
    return ap.parse_args(argv)

if __name__ == "__main__":
    a = parse(sys.argv[1:]); sys.exit(main(check=a.check, undo=a.undo))
