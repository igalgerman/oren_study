#!/usr/bin/env python3
"""#3733 the count of hits on the OLD console routes of the game site (the game worker writes one journal_adds row per route kind and hour, source old-console).
tools/runner/old_console_hits.py reads it (read only) and prints ONE line: QUIET (no hit in the window), HITS n (last hit time) or UNKNOWN <why>. A fake Cloudflare, no network.
Run: python3 tools/runner/test_old_console_hits.py"""
import os
os.environ["OREN_TEST"] = "1"
import io, sys
from contextlib import redirect_stdout
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent / "split"))
import old_console_hits as H

NOW = 1_800_000_000.0   # a fixed clock

class Fake:
    """The Cloudflare API: the game database bound to the Pages project, a journal_adds table with the given rows (at in ms). Refuses any call that could write."""
    def __init__(self, rows, db="id-1", bound="id-1"):
        self.rows, self.db, self.bound, self.calls = rows, db, bound, []
    def __call__(self, method, path, body=None):
        self.calls.append((method, path, body))
        if method == "GET" and path.startswith("/d1/database?name="): return {"result": [{"name": "oren-game", "uuid": self.db}]}
        if method == "GET" and path.startswith("/pages/projects/"): return {"result": {"deployment_configs": {"production": {"d1_databases": {"DB": {"id": self.bound}}}}}}
        if method == "POST" and path.endswith("/query"):
            sql = body["sql"]; assert sql.lstrip().upper().startswith("SELECT"), "write attempt: " + sql
            assert "journal_adds" in sql and "old-console" in sql, sql
            since = int(sql.split("at>")[1].split()[0].rstrip(")"))
            hit = [r for r in self.rows if r > since]
            return {"result": [{"results": [{"n": len(hit), "last": max(hit) if hit else None}]}]}
        raise AssertionError(("unexpected call", method, path))

def run(fake, argv=()):
    b = io.StringIO()
    with redirect_stdout(b): rc = H.main(list(argv), cf=fake, env={"CLOUDFLARE_API_TOKEN": "t"}, now=NOW)
    return rc, b.getvalue().strip()

DAY = 86400 * 1000
# no row at all in 7 days = QUIET (exit 0)
rc, o = run(Fake([])); assert rc == 0 and o.startswith("QUIET") and "7 days" in o, (rc, o)
# a row older than the window does not count
rc, o = run(Fake([int(NOW * 1000) - 8 * DAY])); assert rc == 0 and o.startswith("QUIET"), (rc, o)
# a row inside the window = HITS n, with the time of the last one, exit 1 (not quiet yet)
f = Fake([int(NOW * 1000) - 8 * DAY, int(NOW * 1000) - 2 * DAY, int(NOW * 1000) - 3600 * 1000])
rc, o = run(f); assert rc == 1 and o.startswith("HITS 2") and "last" in o, (rc, o)
# the window can be set
rc, o = run(f, ["--days", "1"]); assert rc == 1 and o.startswith("HITS 1"), (rc, o)
# read only: only GET and SELECT queries went out
assert all(c[0] == "GET" or (c[0] == "POST" and c[1].endswith("/query")) for c in f.calls), f.calls
# the database found by name must be the one bound to the Pages project, else UNKNOWN (never a guess)
rc, o = run(Fake([], bound="other")); assert rc == 2 and o.startswith("UNKNOWN"), (rc, o)
# no token = UNKNOWN, no traceback
b = io.StringIO()
with redirect_stdout(b): rc = H.main([], cf=Fake([]), env={}, now=NOW)
assert rc == 2 and b.getvalue().startswith("UNKNOWN"), (rc, b.getvalue())
# an API error = UNKNOWN with no detail (it may carry an id)
def boom(*a, **k): raise RuntimeError("secret-id-123")
rc, o = run(boom); assert rc == 2 and o.startswith("UNKNOWN") and "secret-id-123" not in o, (rc, o)
# an unknown flag is refused (exit 2) and prints a usage line
b = io.StringIO()
with redirect_stdout(b): rc = H.main(["--nope"], cf=Fake([]), env={"CLOUDFLARE_API_TOKEN": "t"}, now=NOW)
assert rc == 2 and "usage" in b.getvalue(), b.getvalue()
print("ok old_console_hits")
