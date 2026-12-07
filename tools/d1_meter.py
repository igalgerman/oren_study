#!/usr/bin/env python3
"""#2635 D1 meter reader: D1 rows_read of the last 24 h, ONE line. READ ONLY: one GraphQL analytics QUERY with the read-only token saved by
tools/owner_scripts/2635_cf_read_token.py (~/.oren/cf_read.token). No write call anywhere. The daily rows_read alarm (#2623 step 2) calls line() / read_meter().
  python3 tools/d1_meter.py     -> 'D1 rows_read last 24h: N (rows_written M)'  or  'D1 meter: no token ...' (exit 1)
The token is never printed. It reads a row count of the account, no play data."""
import json, os, sys, time, urllib.error, urllib.request
from pathlib import Path
ACC = os.environ.get("CLOUDFLARE_ACCOUNT_ID", "4c3b50ff49c164a76d735099e5d0e932")
HOME = Path(os.environ.get("OREN_HOME") or "~/.oren/").expanduser()
TOKEN_FILE = "cf_read.token"
URL = "https://api.cloudflare.com/client/v4/graphql"
QUERY = ("query($a:String!,$s:Time!,$e:Time!){viewer{accounts(filter:{accountTag:$a}){"
         "d1AnalyticsAdaptiveGroups(limit:1000,filter:{datetimeHour_geq:$s,datetimeHour_lt:$e}){sum{rowsRead rowsWritten}}}}}")

def read_token(home=None):
    try: return (Path(home or HOME) / TOKEN_FILE).read_text(encoding="utf-8").strip()
    except OSError: return ""

def post(body, tok):
    """-> (status, json or None). The only network call: a GraphQL query (a POST by protocol, no mutation)."""
    req = urllib.request.Request(URL, data=json.dumps(body).encode(), method="POST", headers={"Authorization": "Bearer " + tok, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r: raw, st = r.read().decode("utf-8", "replace"), r.status
    except urllib.error.HTTPError as e: raw, st = e.read().decode("utf-8", "replace"), e.code
    except Exception: return 0, None
    try: return st, json.loads(raw)
    except ValueError: return st, None

def read_meter(home=None, call=None, now=None, window=86400):
    """-> (rows_read, rows_written) of the last `window` seconds (24 h; #2642: 3600 for the hourly alarm), or None when there is no token / no usable answer."""
    tok = read_token(home)
    if not tok: return None
    t = time.time() if now is None else now; iso = lambda x: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(x))
    st, d = (call or post)({"query": QUERY, "variables": {"a": ACC, "s": iso(t - window), "e": iso(t)}}, tok)
    try:
        groups = d["data"]["viewer"]["accounts"][0]["d1AnalyticsAdaptiveGroups"]
        return sum(g["sum"]["rowsRead"] for g in groups), sum(g["sum"]["rowsWritten"] for g in groups)
    except Exception: return None

def line(home=None, call=None, now=None):
    """-> (text, exit code): the one line to print."""
    if not read_token(home): return "D1 meter: no token saved (run tools/owner_scripts/2635_cf_read_token.py)", 1
    r = read_meter(home, call, now)
    if r is None: return "D1 meter: Cloudflare gave no usable answer", 1
    return "D1 rows_read last 24h: %d (rows_written %d)" % r, 0

if __name__ == "__main__":
    t, rc = line(); print(t); sys.exit(rc)
