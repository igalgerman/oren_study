#!/usr/bin/env python3
"""Owner script (#3390, #3151, #1486, #1673): save the test device's cookie for the daily game-health canary (tools/runner/game_canary.py). Agents never run it (registry: owner-only, secret).
The cookie value (__Host-fam=v1.<device>.<signature>, copied from a test browser connected as a parent device) is typed at a HIDDEN prompt (getpass) and saved ONLY in the private
folder (~/.oren/canary_cookie, owner-only permissions where the OS has them). Never printed, never in chat, a commit, a log or an issue. Backup first: a note (time, present or not;
never the value) in ~/.oren/backups/.
  --check   = dry run: says only `present` or `missing` for the file; changes NOTHING (no file, no prompt, no backup).
  --revoke  = delete the saved file (the undo; a value-free backup note first, like the save). With --check it only says present or missing too. The cookie itself stays valid for that test device: to kill it, disconnect the test device in the parent panel.
  any other flag stops with exit code 2 BEFORE any change. Run from the repo root: python3 tools/owner_scripts/3390_canary_cookie.py [--check | --revoke]"""
import argparse, getpass, json, os, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent)); import _py   # #2431: the python path to print
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "runner"))
try: from game_canary import COOKIE_SHAPE as SHAPE   # the ONE shape the canary reads
except ImportError:                                   # the flags test runs the script in a copy with no runner/; a test keeps the two shapes equal
    import re; SHAPE = re.compile(r"__Host-fam=v1\.[a-f0-9]{32}\.[a-f0-9]{64}")

NAME = "canary_cookie"          # the same file tools/runner/game_canary.py reads (a test keeps the two equal)
HOME = Path(os.environ.get("OREN_HOME") or "~/.oren/").expanduser()

def holds_cookie(p):
    try: return bool(SHAPE.fullmatch(Path(p).read_text(encoding="utf-8").strip()))
    except OSError: return False

def note(h, present):
    """The value-free backup note (time, whether the file was there; never the value) in <home>/backups/3390_canary_cookie/. -> its path."""
    bk = h / "backups" / "3390_canary_cookie" / (time.strftime("%Y%m%d-%H%M%S") + "-%06d" % (int(time.time() * 1e6) % 1000000) + ".json")
    bk.parent.mkdir(parents=True, exist_ok=True)
    bk.write_text(json.dumps({"at": time.strftime("%Y-%m-%d %H:%M"), "file": NAME, "present_before": present, "note": "values are never stored in a backup"}), encoding="utf-8")
    return bk

def main(check=False, revoke=False, home=None, getkey=getpass.getpass, out=print):
    """-> 0 done / already done, 1 nothing changed (a reason is printed), 2 stopped half-way (what to undo is printed)."""
    h = Path(home or HOME); f = h / NAME; have = holds_cookie(f)
    undo = "Undo: " + _py.cmd("tools/owner_scripts/3390_canary_cookie.py --revoke")
    if check:
        out("canary-cookie: present" if have else "canary-cookie: missing")   # only present or missing, never the value
        return 0
    if revoke:
        if not f.exists(): out("%s is not saved: already revoked. Nothing changed." % NAME); return 0
        out("Backup note: %s" % note(h, present=True))
        f.unlink(); out("Deleted %s. To kill the cookie itself: disconnect the test device in the parent panel." % f); return 0
    if have: out("%s already holds the cookie (its value is not shown). To replace it: run with --revoke, then again. Nothing changed." % NAME); return 0
    if f.exists(): out("%s exists but does not look like the cookie. Delete it by hand or run --revoke, then again. Nothing changed." % f); return 1
    v = (getkey("Paste the test device cookie, __Host-fam=v1.... (hidden), Enter: ") or "").strip()
    if v.startswith("v1."): v = "__Host-fam=" + v
    if not SHAPE.fullmatch(v): out("That does not look like the cookie. Nothing changed."); return 1
    out("Backup note: %s" % note(h, present=False))
    try:
        fd = os.open(f, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as w: w.write(v + "\n")
    except OSError as e: out("Could not save the file (%s). Nothing saved. %s" % (type(e).__name__, undo)); return 2
    out("Done: the cookie is saved in %s (not shown). %s" % (f, undo)); return 0

def parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("--check", action="store_true", help="dry run: say only present or missing, change nothing")
    ap.add_argument("--revoke", action="store_true", help="delete the saved cookie file")
    return ap.parse_args(argv)

if __name__ == "__main__":
    a = parse(sys.argv[1:]); sys.exit(main(check=a.check, revoke=a.revoke))
