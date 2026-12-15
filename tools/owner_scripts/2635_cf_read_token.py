#!/usr/bin/env python3
"""Owner script (#2635): save the READ-ONLY Cloudflare token (Account Analytics read + D1 read; not the deploy token) on this PC for the D1 meter (tools/d1_meter.py). Agents never run it.
The token is typed at a HIDDEN prompt (getpass), checked live with Cloudflare (token verify, read only), then saved ONLY in the private folder (~/.oren/cf_read.token, owner-only
permissions where the OS has them). Never printed, never in chat, a commit, a log or an issue. Backup first: a note (time, token present or not; never the value) in ~/.oren/backups/.
  --check   = dry run: only reads whether the file holds a token; changes NOTHING (no file, no prompt, no backup) and prints what it would do.
  --revoke  = delete the saved file (the undo). The token itself stays valid in Cloudflare: to kill it there, delete it in My Profile > API Tokens.
  any other flag stops with exit code 2 BEFORE any change. Run from the repo root: python3 tools/owner_scripts/2635_cf_read_token.py [--check | --revoke]"""
import argparse, getpass, json, os, re, sys, time, urllib.error, urllib.request
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent)); import _py   # #2431: the python path to print

NAME = "cf_read.token"          # the same file tools/d1_meter.py reads (a test keeps the two equal)
ACC = os.environ.get("CLOUDFLARE_ACCOUNT_ID", "4c3b50ff49c164a76d735099e5d0e932")
HOME = Path(os.environ.get("OREN_HOME") or "~/.oren/").expanduser()
SHAPE = re.compile(r"^[A-Za-z0-9_\-]{20,}$")

def http_get(url, tok):
    """-> (status, parsed json or None); status 0 = no answer. GET only: this script never writes to Cloudflare."""
    req = urllib.request.Request(url, headers={"Authorization": "Bearer " + tok})
    try:
        with urllib.request.urlopen(req, timeout=30) as r: raw, st = r.read().decode("utf-8", "replace"), r.status
    except urllib.error.HTTPError as e: raw, st = e.read().decode("utf-8", "replace"), e.code
    except Exception: return 0, None
    try: return st, json.loads(raw)
    except ValueError: return st, None

def verify_live(tok):
    """True when Cloudflare says the token is active (user token or account token endpoint)."""
    for path in ("/user/tokens/verify", f"/accounts/{ACC}/tokens/verify"):
        st, d = http_get("https://api.cloudflare.com/client/v4" + path, tok)
        try:
            if st == 200 and d["result"]["status"] == "active": return True
        except Exception: pass
    return False

def holds_token(p):
    try: return bool(SHAPE.match(Path(p).read_text(encoding="utf-8").strip()))
    except OSError: return False

def main(check=False, revoke=False, home=None, getkey=getpass.getpass, verify=None, out=print):
    """-> 0 done / already done, 1 nothing changed (a reason is printed), 2 stopped half-way (what to undo is printed)."""
    h = Path(home or HOME); f = h / NAME; have = holds_token(f)
    undo = "Undo: " + _py.cmd("tools/owner_scripts/2635_cf_read_token.py --revoke")
    if revoke:
        if not f.exists(): out("%s is not saved: already revoked. Nothing changed." % NAME); return 0
        if check: out("CHECK: would delete %s (the token stays valid in Cloudflare). Nothing changed." % f); return 0
        f.unlink(); out("Deleted %s. To kill the token itself: Cloudflare > My Profile > API Tokens > delete it." % f); return 0
    if have: out("%s already holds a token (its value is not shown). To replace it: run with --revoke, then again. Nothing changed." % NAME); return 0
    if f.exists(): out("%s exists but does not look like a token. Delete it by hand or run --revoke, then again. Nothing changed." % f); return 1
    if check:
        out("CHECK: %s is missing in %s. Would: ask for the token at a hidden prompt, verify it live (read only), back up a note, save it there. Nothing changed." % (NAME, h)); return 0
    tok = (getkey("Paste the READ-ONLY Cloudflare token (hidden), Enter: ") or "").strip()
    if not SHAPE.match(tok): out("That does not look like a token. Nothing changed."); return 1
    if not (verify or verify_live)(tok): out("Cloudflare does not accept that token (not active, or no answer). Nothing changed."); return 1
    bk = h / "backups" / "2635_cf_read_token" / (time.strftime("%Y%m%d-%H%M%S") + ".json")
    bk.parent.mkdir(parents=True, exist_ok=True)
    bk.write_text(json.dumps({"at": time.strftime("%Y-%m-%d %H:%M"), "file": NAME, "token_present_before": False, "note": "values are never stored in a backup"}), encoding="utf-8")
    out("Backup note: %s" % bk)
    try:
        fd = os.open(f, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as w: w.write(tok + "\n")
    except OSError as e: out("Could not save the file (%s). Nothing saved. %s" % (type(e).__name__, undo)); return 2
    out("Done: the token is saved in %s (not shown). %s" % (f, undo)); return 0

def parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("--check", action="store_true", help="dry run: change nothing, print what would be done")
    ap.add_argument("--revoke", action="store_true", help="delete the saved token file")
    return ap.parse_args(argv)

if __name__ == "__main__":
    try: import _start; _start.begin(__file__)   # #4100: repo root from this file, not the current folder; #4113: a held script refuses
    except ModuleNotFoundError: pass   # a lone copy of the script (no _start.py next to it) runs as before
    a = parse(sys.argv[1:]); sys.exit(main(check=a.check, revoke=a.revoke))
