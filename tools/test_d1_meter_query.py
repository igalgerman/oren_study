"""#2664: the D1 meter query must use only filter keys Cloudflare knows (datetimeHour_geq / _lt)."""
import importlib.util, re
from pathlib import Path
spec = importlib.util.spec_from_file_location("d1m", Path(__file__).parent / "d1_meter.py")
M = importlib.util.module_from_spec(spec); spec.loader.exec_module(M)
m = re.search(r"filter:\{([^}]*)\}\)\{sum", M.QUERY)
assert m, "no d1AnalyticsAdaptiveGroups filter in QUERY"
keys = sorted(k.strip() for k in re.findall(r"(\w+)\s*:", m.group(1)))
assert keys == ["datetimeHour_geq", "datetimeHour_lt"], keys
assert "datetimeGt" not in M.QUERY and "datetimeLt" not in M.QUERY
print("ok")
# #5818 who writes: the statement and table of the top writers (d1QueriesAdaptiveGroups); a fake that refuses what Cloudflare refuses (an unknown field or argument, checked against the real API on 24 Dec)
import json, tempfile
KNOWN = {"viewer", "accounts", "d1QueriesAdaptiveGroups", "dimensions", "query", "databaseId", "sum", "rowsWritten", "filter", "accountTag", "limit", "orderBy", "sum_rowsWritten_DESC", "datetimeHour_geq", "datetimeHour_lt", "a", "s", "e", "String", "Time"}
asked = []
def cf(body, tok):
    unknown = set(re.findall(r"[A-Za-z_]\w*", body["query"])) - KNOWN
    assert not unknown, unknown
    asked.append(body["variables"])
    g = lambda q, n, db="aaaaaaaa-1111": {"dimensions": {"query": q, "databaseId": db}, "sum": {"rowsWritten": n}}
    return 200, {"data": {"viewer": {"accounts": [{"d1QueriesAdaptiveGroups": [
        g("INSERT OR IGNORE INTO events(id,ts) VALUES(?,?)", 500), g("DELETE FROM con_waits", 200), g("INSERT INTO saves(id) VALUES('secret-text') ON CONFLICT(id) DO UPDATE SET data=excluded.data", 100),
        g("\n UPDATE \"todos\" SET x=1", 100), g("INSERT OR REPLACE INTO events(id) VALUES(?)", 100, "bbbbbbbb-2222"), g("SELECT 1", 0)]}]}}}
with tempfile.TemporaryDirectory() as d:
    assert M.top_writers(home=d, call=cf) is None and not asked, "no token: nothing is asked"
    (Path(d) / M.TOKEN_FILE).write_text("FAKE", encoding="utf-8")
    top = M.top_writers(home=d, call=cf, now=1_800_000_000, window=3600)
    assert top == [("INSERT events @aaaaaaaa", 50), ("DELETE con_waits @aaaaaaaa", 20), ("INSERT events @bbbbbbbb", 10), ("INSERT saves @aaaaaaaa", 10), ("UPDATE todos @aaaaaaaa", 10)], top      # percent of all rows written; statement, table and database (the same table in two databases is two writers)
    assert "secret-text" not in json.dumps(top)
    assert M.top_writers(home=d, call=lambda b, t: (403, {"data": None, "errors": [{"message": "not authorized"}]})) is None
    t, rc = M.writers_line("2026-12-24", home=d, call=cf)
    assert rc == 0 and t == "D1 top writers 2026-12-24 (UTC): INSERT events @aaaaaaaa 50%, DELETE con_waits @aaaaaaaa 20%, INSERT events @bbbbbbbb 10%, INSERT saves @aaaaaaaa 10%, UPDATE todos @aaaaaaaa 10%", t
    assert asked[-1]["s"] == "2026-12-24T00:00:00Z" and asked[-1]["e"] == "2026-12-25T00:00:00Z", asked[-1]
    assert M.writers_line("2026-12-24", home=d, call=lambda b, t: (0, None))[1] == 1
import subprocess, sys
for bad in ("2026-13-40", "2026-02-30", "yesterday"):      # a date that does not exist: the usage line, no traceback
    r = subprocess.run([sys.executable, str(Path(__file__).parent / "d1_meter.py"), "--writers", bad], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 2 and r.stderr.startswith("usage:") and "Traceback" not in r.stderr, (bad, r.stderr)
print("ok top writers")

# #6243: read-only analytics for today's account usage, grouped by script and KV action.
with tempfile.TemporaryDirectory() as d:
    def unexpected_call(*args):
        raise AssertionError("no analytics request without a token")
    assert M.read_daily_usage(d, unexpected_call) == (None, None)
    (Path(d) / M.TOKEN_FILE).write_text("FAKE", encoding="utf-8")
    def usage(body, token):
        assert token == "FAKE" and body["query"].startswith("query(")
        assert body["variables"]["s"] == "2026-12-24T00:00:00Z"
        assert body["variables"]["e"] == "2026-12-24T01:00:00Z"
        for dataset, dimension, counts in (
            ("workersInvocationsAdaptive", "scriptName", [("game", 30000), ("console", 22000), ("game", 10000)]),
            ("pagesFunctionsInvocationsAdaptiveGroups", "scriptName", [("pages-game", 10000), ("console", 2000)]),
            ("kvOperationsAdaptiveGroups", "actionType", [("read", 70000), ("write", 500)]),
        ):
            if dataset in body["query"]:
                assert f"dimensions{{{dimension}}}" in body["query"]
                assert "sum{requests}" in body["query"]
                assert "datetime_geq:$s,datetime_lt:$e" in body["query"]
                return 200, {"data": {"viewer": {"accounts": [{dataset: [
                    {"dimensions": {dimension: name}, "sum": {"requests": count}}
                    for name, count in counts
                ]}]}}}
        raise AssertionError(body)
    now = M.calendar.timegm((2026, 12, 24, 1, 0, 0))
    assert M.read_daily_usage(d, usage, now) == (
        {"game": 40000, "console": 24000, "pages-game": 10000}, {"read": 70000, "write": 500}
    )
    assert M.read_daily_usage(d, lambda *_: (403, None), now) == (None, None)
    def workers_only(body, token):
        if "kvOperationsAdaptiveGroups" in body["query"]:
            return 200, {"errors": [{"message": "dataset unavailable"}]}
        return usage(body, token)
    assert M.read_daily_usage(d, workers_only, now) == ({"game": 40000, "console": 24000, "pages-game": 10000}, None)
    for missing in ("workersInvocationsAdaptive", "pagesFunctionsInvocationsAdaptiveGroups"):
        def incomplete(body, token):
            if missing in body["query"]:
                return 200, {"errors": [{"message": "dataset unavailable"}]}
            return usage(body, token)
        assert M.read_daily_usage(d, incomplete, now) == (None, {"read": 70000, "write": 500})
print("ok daily usage")
