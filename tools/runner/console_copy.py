"""#3730 the console has its own site (project sw-factory, own D1). ONE-TIME copy of the old questions, to-dos and updates to the new site, and the live check.
Reads the old site with the old read key, writes the new one through POST /api/console/import (push key). The import is INSERT OR IGNORE, so a second run copies nothing
twice and a row already answered on the new site is never changed. Keys and addresses: ~/.oren/console.json (never in the repo, never printed):
  url / push_key / read_key = the NEW site (what the watchdog pushes to), old_url / old_read_key = the OLD site (the owner script keeps them when it switches).
A merge card is not copied (the watchdog pushes a still-open one again); nothing here ever answers a question.
  python3 tools/runner/console_copy.py           copy once (a later run: 'nothing new')
  python3 tools/runner/console_copy.py --live    the live check: the new address answers /api/console/now with fresh data (and the old one has moved: 410, #3733)
No play data is involved (#786): questions, notices and to-dos only."""
import json, sys, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import console_mirror as CM

BATCH = 100
FRESH_S = 900                       # 'fresh' = the pushed row is younger than this (the watchdog pushes every few minutes)

def log(m): CM.log("copy: " + m)

def _get(http, base, path, key):
    code, d = http("GET", base.rstrip("/") + "/api/console/" + path, key)
    return d if code == 200 and isinstance(d, dict) else None

def read_old(c, http):
    """-> {"questions", "notices", "todos"} from the old site, or None when any list cannot be read (nothing is copied then)."""
    base, key = c["old_url"], c["old_read_key"]
    q = _get(http, base, "questions?state=all", key); n = _get(http, base, "notices", key); t = _get(http, base, "todos?state=full", key)
    if q is None or n is None or t is None: return None
    return {"questions": [{k: v for k, v in x.items() if k != "merge"} for x in q.get("questions", [])],
            "notices": n.get("notices", []), "todos": t.get("todos", [])}

def copy(c, http=None):
    """-> (0, {"questions": n, "notices": n, "todos": n} new rows) done; (1, reason) nothing (more) copied."""
    http = http or CM.http
    if not (c.get("old_url") and c.get("old_read_key") and c.get("url") and c.get("push_key")): return 1, "console.json has no old_url / old_read_key (nothing to copy from) or no new url / push_key"
    if c["old_url"].rstrip("/") == c["url"].rstrip("/"): return 1, "the old and the new address are the same: nothing to copy"
    rows = read_old(c, http)
    if rows is None: return 1, "the old site could not be read"
    new = {"questions": 0, "notices": 0, "todos": 0}
    for k in new:
        for i in range(0, len(rows[k]), BATCH):
            code, d = http("POST", c["url"].rstrip("/") + "/api/console/import", c["push_key"], {k: rows[k][i:i + BATCH]})
            if code != 200 or not d.get("ok"): return 1, f"the new site refused a batch of {k} (HTTP {code}); run again, a second run never copies twice"
            new[k] += int(d.get(k, 0))
    return 0, new

def live(c, http=None, now=None):
    """-> (ok, one plain line). The new address answers /api/console/now with data younger than FRESH_S; the old one answers 410 (it has moved, #3733)."""
    http = http or CM.http; now = time.time() if now is None else now
    d = _get(http, c.get("url", ""), "now", c.get("read_key") or "")
    if d is None: return False, "the new address does not answer /api/console/now"
    at = d.get("at")
    if not isinstance(at, (int, float)): return False, "the new address answers, but has no data yet (the watchdog has not pushed)"
    age = now - at / 1000
    if age > FRESH_S: return False, f"the new address answers, but its data is {int(age // 60)} min old"
    if c.get("old_url") and c.get("old_read_key"):
        o = http("GET", c["old_url"].rstrip("/") + "/api/console/cmds?queued=1", c["old_read_key"])[0]
        if o != 410: return False, f"the new address is fresh, but the old one answers HTTP {o or 'nothing'} (it should answer 410 once the game site is deployed, #3733)"
        return True, f"the new address answers /api/console/now, data {int(age)} s old; the old address answers 410 (moved)"
    return True, f"the new address answers /api/console/now, data {int(age)} s old"

def main(argv=None, http=None):
    argv = sys.argv[1:] if argv is None else argv
    if any(a not in ("--live",) for a in argv): print("usage: console_copy.py [--live]"); return 2
    c = CM.conf()
    if not c: print("no console.json with url and push_key"); return 1
    if "--live" in argv:
        ok, line = live(c, http); print(("OK: " if ok else "NOT YET: ") + line); return 0 if ok else 1
    rc, res = copy(c, http)
    if rc: log(res); print("NOT COPIED: " + res); return 1
    print("copied: %d questions, %d updates, %d to-dos" % (res["questions"], res["notices"], res["todos"]) if any(res.values()) else "nothing new to copy (already copied)")
    log("done: " + json.dumps(res)); return 0

if __name__ == "__main__": sys.exit(main())
