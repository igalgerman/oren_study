#!/usr/bin/env python3
"""#2305 the dot's first real read proof: ONE GET /api/log/health with the dot's own key DOT_READ_KEY (from the environment only), header only.
Prints ONE line with the HTTP status code and nothing else (never the key, the body or play data) and writes one audit line (op health_probe) to the private audit log.
  python3 tools/runner/dot_probe.py
Exit 0 = HTTP 200, 1 = any other answer or no answer, 2 = usage. Nothing goes to Slack or GitHub."""
import os, sys, time, urllib.error, urllib.request
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
SITE = os.environ.get("OREN_SITE", "https://oren-game.pages.dev").rstrip("/")

def main(argv=None, out=print, key=None, opener=urllib.request.urlopen, home=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv: out("usage: dot_probe.py (no arguments)"); return 2
    import dot_ops as D
    key = os.environ.get("DOT_READ_KEY", "").strip() if key is None else key
    if len(key) < 32: code, line = None, "dot read proof: DOT_READ_KEY is not set in the environment (at least 32 characters)"
    else:
        req = urllib.request.Request(SITE + "/api/log/health", method="GET", headers={"Authorization": "Bearer " + key, "user-agent": "factory-dot-probe"})
        try:
            with opener(req, timeout=20) as r: code = r.status                     # the body is never read
        except urllib.error.HTTPError as e: code = e.code
        except Exception: code = 0
        line = f"dot read proof: GET /api/log/health -> HTTP {code}" if code else "dot read proof: no answer"
    D._audit("health_probe", {}, "done" if code == 200 else "refused", line.split(": ", 1)[1][:60], home, time.time())
    out(line); return 0 if code == 200 else 1

if __name__ == "__main__": sys.exit(main())
