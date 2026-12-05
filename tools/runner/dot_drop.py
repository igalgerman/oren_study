#!/usr/bin/env python3
"""#2240 the Factory's side of the private file drop: put a text document where only the Dot (with its DOT_READ_KEY) can read it.
  python3 tools/runner/dot_drop.py put <name> <file|->    (name: a-z 0-9 _ -, up to 40; one document per name, a new put replaces it; kept 7 days; max 200 KB)
  python3 tools/runner/dot_drop.py delete <name>          (the undo)
The write key DROP_WRITE_KEY comes ONLY from the environment (made by tools/owner_scripts/2240_drop_write_key.py). The document text is never printed, logged or written
anywhere by this tool; it prints one line (name, size, HTTP status). Nothing goes to Slack or GitHub."""
import os, re, sys, urllib.error, urllib.request
SITE = os.environ.get("OREN_SITE", "https://oren-game.pages.dev").rstrip("/")
NAME = re.compile(r"^[a-z0-9][a-z0-9_-]{0,39}$")
MAX = 200000

def call(method, name, body=None, key=None, site=None):
    """-> (status, short reason). status 0 = no answer. Never returns the document or the key."""
    key = os.environ.get("DROP_WRITE_KEY", "") if key is None else key
    if not NAME.match(name or ""): return 0, "bad name (a-z 0-9 _ -, up to 40 characters)"
    if len(key) < 32: return 0, "DROP_WRITE_KEY is not set in the environment (run tools/owner_scripts/2240_drop_write_key.py)"
    if body is not None and not (0 < len(body) <= MAX): return 0, "document is empty or over 200000 characters"
    req = urllib.request.Request((site or SITE) + "/api/drop/" + name, method=method, data=body.encode("utf-8") if body is not None else None,
                                 headers={"x-drop-key": key, "content-type": "text/plain; charset=utf-8", "user-agent": "factory-dot-drop"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r: return r.status, "ok"
    except urllib.error.HTTPError as e: return e.code, "refused"
    except Exception: return 0, "no answer"

def main(argv, out=print, **kw):
    """-> 0 stored / deleted, 1 not done (a reason is printed), 2 usage."""
    if len(argv) < 2 or argv[0] not in ("put", "delete") or (argv[0] == "put" and len(argv) != 3) or (argv[0] == "delete" and len(argv) != 2):
        out(__doc__.splitlines()[1] + "\n" + __doc__.splitlines()[2]); return 2
    name = argv[1]
    if argv[0] == "put":
        try: text = sys.stdin.read() if argv[2] == "-" else open(argv[2], encoding="utf-8").read()
        except OSError: out("cannot read the file"); return 1
        st, why = call("PUT", name, text, **kw); n = len(text)
    else: st, why = call("DELETE", name, **kw); n = 0
    out(f"drop {argv[0]} {name}: {'done' if st == 200 else 'NOT done'} (HTTP {st}, {why}{', %d chars' % n if n else ''})")
    return 0 if st == 200 else 1

if __name__ == "__main__": sys.exit(main(sys.argv[1:]))
