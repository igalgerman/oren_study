#!/usr/bin/env python3
"""#5728 make a key of the factory's own console site and store it there by name, without the owner and without ever showing it.
Usage: python3 tools/console_key.py <NAME> [--replace]      e.g. CONSOLE_WATCH_KEY
It makes a random key, sends it to the site's write-only route (POST /api/console/key-store, tools/console/console_part.js) and keeps this machine's copy in <private folder>/console_keys/<NAME>,
readable by this user only: a tool that needs the key reads that file. The value never goes to the output, a command line, a log, an error, GitHub or a commit; only the path is printed.
Which names: the site decides (CON_STORE_NAMES in console_part.js); a name outside the list is refused, and the keys that decide who the owner is are never on it.
A stored key is replaced only with --replace (whoever uses the old value is cut off at once).
Needs the store token in <private folder>/console_key_store.json. The owner makes it once with tools/owner_scripts/5728_console_key_store.py; without it this command changes nothing and says so.
Exit 0 = stored, 1 = nothing changed (the reason is printed), 2 = wrong usage, or no clear answer from the site (what to do is printed)."""
import argparse, json, os, re, secrets, sys, urllib.error, urllib.request
from pathlib import Path
HERE = Path(__file__).resolve().parent
HOME = Path(os.environ.get("OREN_HOME") or "~/.oren/").expanduser()
ROUTE = "/api/console/key-store"
OWNER = "tools/owner_scripts/5728_console_key_store.py"

def token_file(home=None): return Path(home or HOME) / "console_key_store.json"

def write_private(path, text):
    """Write a file only this user can read (0600 from its first byte), whole or not at all."""
    p = Path(path); p.parent.mkdir(parents=True, exist_ok=True); tmp = p.with_name(p.name + ".new")
    tmp.unlink(missing_ok=True)
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as f: f.write(text)
    os.replace(tmp, p)

def load_token(home=None):
    """-> {"url", "token"} the owner script wrote, or None."""
    try: d = json.loads(token_file(home).read_text(encoding="utf-8"))
    except (OSError, ValueError): return None
    return d if isinstance(d, dict) and isinstance(d.get("url"), str) and isinstance(d.get("token"), str) and d["url"] and d["token"] else None

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k): return None      # the token goes to the site it was made for, never on to another address

def post(url, token, body):
    """-> (status, the site's short error text or ''); status 0 = no answer. The answer's text is never passed on: only the known error words are used."""
    req = urllib.request.Request(url.rstrip("/") + ROUTE, method="POST", data=json.dumps(body).encode(), headers={"x-console-key": token, "content-type": "application/json", "user-agent": "console-key"})
    try:
        with urllib.request.build_opener(_NoRedirect).open(req, timeout=30) as r: st, raw = r.status, r.read()
    except urllib.error.HTTPError as e:
        st = e.code
        try: raw = e.read()
        except Exception: raw = b""
    except Exception: return 0, ""
    try: d = json.loads(raw)
    except ValueError: return st, ""
    return st, d["error"] if isinstance(d, dict) and isinstance(d.get("error"), str) else ""

def owner_step():
    sys.path.insert(0, str(HERE / "owner_scripts")); import _py
    return "The owner runs ONE command: " + _py.cmd(OWNER)

def main(name, replace=False, home=None, out=print):
    t = load_token(home)
    if not t: out("The console's key-store token is not on this machine. Nothing changed. " + owner_step()); return 1
    if not re.match(r"https://|http://127\.0\.0\.1[:/]", t["url"]): out("The site address in %s is not https. Nothing changed. %s" % (token_file(home), owner_step())); return 1
    copy = Path(home or HOME) / "console_keys" / name
    try: copy.parent.mkdir(parents=True, exist_ok=True, mode=0o700); fresh = copy.with_name(name + ".fresh"); value = "ck_" + secrets.token_urlsafe(36); write_private(fresh, value + "\n")     # first: a key that cannot be kept is never stored
    except OSError as e: out("Cannot write to the private folder (%s). Nothing changed." % type(e).__name__); return 1
    st, why = post(t["url"], t["token"], {"name": name, "value": value, "replace": replace}); value = None
    if st == 200:
        try: os.replace(fresh, copy)
        except OSError as e: out("%s is stored on the site, but its copy here could not be kept (%s). Run again with --replace: it makes a new key." % (name, type(e).__name__)); return 2
        out("Stored %s on the console site. The key was not shown; the copy for our tools (this user only): %s" % (name, copy)); return 0
    fresh.unlink(missing_ok=True)
    try: copy.parent.rmdir()      # only when empty
    except OSError: pass
    if st == 403 or why == "key store not set up": out("The site does not accept this machine's key-store token. Nothing changed. " + owner_step()); return 1
    if why == "name not allowed": out("Refused: %s is not a key that can be stored this way (the list: CON_STORE_NAMES in tools/console/console_part.js; never a key that decides who the owner is). Nothing changed." % name); return 1
    if why == "already stored": out("%s is already stored. Nothing changed. To make a new one (the old value stops working): the same command with --replace." % name); return 1
    if why == "set as a site secret": out("%s is set as a secret of the site itself, and that one always wins. Nothing changed." % name); return 1
    if 300 <= st < 500: out("The site refused %s (HTTP %d). Nothing changed." % (name, st)); return 1
    out("No clear answer from the site (HTTP %d): %s may or may not be stored, and no copy was kept here. Run again with --replace: it makes a new key." % (st, name)); return 2

def parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("name", help="the key's name on the console site, e.g. CONSOLE_WATCH_KEY")
    ap.add_argument("--replace", action="store_true", help="replace a key that is already stored (the old value stops working)")
    a = ap.parse_args(argv)
    if not re.fullmatch(r"[A-Z][A-Z0-9_]{2,60}", a.name): ap.error("a key name is capital letters, digits and _")
    return a

if __name__ == "__main__":
    a = parse(sys.argv[1:]); sys.exit(main(a.name, a.replace))
