#!/usr/bin/env python3
"""#3733 how often the OLD console routes of the game site were hit (the count the 7-day removal waits for).
The game worker answers /console (302) and every other old console door (410) and writes one old_console_hits row per route kind and hour (its own table, not the journal's added entries); the kind only,
never a path, a query or a key. This reads that count from the game database, read only (a SELECT through the Cloudflare API, needs env CLOUDFLARE_API_TOKEN).
  python3 tools/runner/old_console_hits.py [--days N]     (default 7)
Prints ONE line: `QUIET no hit in the last N days` (exit 0), `HITS n (last <utc time>) in the last N days` (exit 1) or `UNKNOWN <why>` (exit 2). Numbers of hits only.
The follow-up PR that removes the console paste (make_worker.py, deploy.sh) needs QUIET and a merge of #3733 at least N days ago (a quiet count says nothing before that)."""
import os, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "split"))
import db_export as X

def main(argv, cf=None, env=None, now=None):
    env = os.environ if env is None else env
    days = 7
    try:
        a = list(argv)
        if a:
            if len(a) != 2 or a[0] != "--days" or not a[1].isdigit() or not 1 <= int(a[1]) <= 365: raise ValueError
            days = int(a[1])
    except ValueError:
        print("usage: old_console_hits.py [--days N]"); return 2
    try:
        if not env.get("CLOUDFLARE_API_TOKEN"): raise X.Failed("no Cloudflare token")
        cf = cf or X.default_cf(env)
        try:
            db = X.database(cf)
            since = int(((now if now is not None else time.time()) - days * 86400) * 1000)
            r = X.select(cf, db, f"SELECT COUNT(*) AS n, MAX(at) AS last FROM old_console_hits WHERE at>{since}")[0]
        except X.Failed: raise
        except Exception: raise X.Failed("the database could not be read")   # no detail: it may carry an id
    except X.Failed as e:
        print("UNKNOWN " + str(e)); return 2
    n = int(r.get("n") or 0)
    if not n: print(f"QUIET no hit in the last {days} days"); return 0
    last = time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(int(r["last"]) / 1000))
    print(f"HITS {n} (last {last}) in the last {days} days"); return 1

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
