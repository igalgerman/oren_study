#!/usr/bin/env python3
"""Owner script (#2634): put the GitHub App private key (.pem) on this PC so the bots can post owner answers to GitHub as the App. Agents never run it.
Asks for the PATH of the .pem file you downloaded from the App's settings page (the key itself is never typed, shown or sent in chat), checks it is a private key,
backs up an existing ~/.oren/app.pem (note + copy, outside the repo), then copies the file to ~/.oren/app.pem (owner-only permissions where the OS has them).
App id, installation id and the key path stay in tools/runner/config.toml (github_app_*); nothing in the repo changes.
  --check   = dry run: only reads whether ~/.oren/app.pem exists; changes NOTHING (no file, no prompt, no backup) and prints what it would do.
  --revoke  = the undo: restore the backup of the previous key, or delete app.pem when there was none. The key stays valid at GitHub: to kill it, delete it on the App's settings page.
  any other flag stops with exit code 2 BEFORE any change. Run from the repo root: python3 tools/owner_scripts/2634_app_token.py [--check | --revoke]"""
import argparse, os, shutil, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent)); import _py   # #2431: the python path to print

NAME = "app.pem"                 # the file name of github_app_key in tools/runner/config.toml
HOME = Path(os.environ.get("OREN_HOME") or "~/.oren/").expanduser()
BEGIN = ("-----BEGIN RSA PRIVATE KEY-----", "-----BEGIN PRIVATE KEY-----")

def is_key(p):
    try: return Path(p).read_text(encoding="utf-8", errors="replace").lstrip().startswith(BEGIN)
    except OSError: return False

def main(check=False, revoke=False, home=None, ask=input, out=print):
    """-> 0 done / already done, 1 nothing changed (a reason is printed), 2 stopped half-way (what to undo is printed)."""
    h = Path(home or HOME); f = h / NAME; bdir = h / "backups" / "2634_app_token"
    undo = "Undo: " + _py.cmd("tools/owner_scripts/2634_app_token.py --revoke")
    if revoke:
        olds = sorted(bdir.glob("*.pem")) if bdir.exists() else []
        if check: out("CHECK: would %s. Nothing changed." % ("restore " + olds[-1].name if olds else "delete " + str(f))); return 0
        if olds: shutil.copy2(olds[-1], f); out("Restored the previous key from %s." % olds[-1]); return 0
        if not f.exists(): out("%s is not there: already revoked. Nothing changed." % NAME); return 0
        f.unlink(); out("Deleted %s. To kill the key itself: the App's settings page > Private keys > delete it." % f); return 0
    if is_key(f): out("%s already holds a private key (not shown). To replace it: run --revoke, then again. Nothing changed." % f); return 0
    if check:
        out("CHECK: no private key in %s. Would: ask for the path of the downloaded .pem file, check it, back up any old file, copy it there. Nothing changed." % f); return 0
    src = Path((ask("Path of the downloaded .pem file (not its content), Enter: ") or "").strip().strip('"').strip("'")).expanduser()
    if not src.is_file() or not is_key(src): out("That is not a readable private key (.pem) file. Nothing changed."); return 1
    h.mkdir(parents=True, exist_ok=True)
    if f.exists():
        bdir.mkdir(parents=True, exist_ok=True); bk = bdir / (time.strftime("%Y%m%d-%H%M%S") + ".pem"); shutil.copy2(f, bk); out("Backup of the old file: %s" % bk)
    try:
        fd = os.open(f, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb") as w: w.write(src.read_bytes())
    except OSError as e: out("Could not save the file (%s). %s" % (type(e).__name__, undo)); return 2
    out("Done: the key is in %s (not shown). The bots post as the App from their next pass; the queued answers go out by themselves. %s" % (f, undo)); return 0

def parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("--check", action="store_true", help="dry run: change nothing, print what would be done")
    ap.add_argument("--revoke", action="store_true", help="restore the previous key or delete app.pem")
    return ap.parse_args(argv)

if __name__ == "__main__":
    try: import _start; _start.begin(__file__)   # #4100: repo root from this file, not the current folder; #4113: a held script refuses
    except ModuleNotFoundError: pass   # a lone copy of the script (no _start.py next to it) runs as before
    a = parse(sys.argv[1:]); sys.exit(main(check=a.check, revoke=a.revoke))
