#!/usr/bin/env python3
"""#2635 D1 meter reader: D1 rows_read of the last 24 h, ONE line. READ ONLY: one GraphQL analytics QUERY with the read-only token saved by
tools/owner_scripts/2635_cf_read_token.py (~/.oren/cf_read.token). No write call anywhere. The daily rows_read alarm (#2623 step 2) calls line() / read_meter().
  python3 tools/d1_meter.py     -> 'D1 rows_read last 24h: N (rows_written M)'  or  'D1 meter: no token ...' (exit 1)
  python3 tools/d1_meter.py --writers YYYY-MM-DD   -> the statements that wrote the most rows on that UTC day (#5818), as 'INSERT events @1a2b3c4d 60%, ...' (@ = the first 8 characters of the database id: `wrangler d1 list` has the names)
The token is never printed. It reads a row count of the account, no play data."""
import calendar, json, os, re, sys, time, urllib.error, urllib.request
from pathlib import Path
ACC = os.environ.get("CLOUDFLARE_ACCOUNT_ID", "4c3b50ff49c164a76d735099e5d0e932")
HOME = Path(os.environ.get("OREN_HOME") or "~/.oren/").expanduser()
TOKEN_FILE = "cf_read.token"
URL = "https://api.cloudflare.com/client/v4/graphql"
QUERY = ("query($a:String!,$s:Time!,$e:Time!){viewer{accounts(filter:{accountTag:$a}){"
         "d1AnalyticsAdaptiveGroups(limit:1000,filter:{datetimeHour_geq:$s,datetimeHour_lt:$e}){sum{rowsRead rowsWritten}}}}}")
# #5818 rows written per statement and database, of all the account's databases (the write limit is the account's)
WRITERS = ("query($a:String!,$s:Time!,$e:Time!){viewer{accounts(filter:{accountTag:$a}){"
           "d1QueriesAdaptiveGroups(limit:1000,orderBy:[sum_rowsWritten_DESC],filter:{datetimeHour_geq:$s,datetimeHour_lt:$e}){dimensions{query databaseId} sum{rowsWritten}}}}}")
# #6442 the same for the rows read
READERS = WRITERS.replace("sum_rowsWritten_DESC", "sum_rowsRead_DESC").replace("sum{rowsWritten}", "sum{rowsRead}")
READ_FROM = re.compile(r"""\bFROM\s+["`]?([A-Za-z_]\w*)""", re.I)
STATEMENT = re.compile(r"""^\s*(INSERT|REPLACE|UPDATE|DELETE)\b(?:\s+OR\s+\w+)?(?:\s+(?:INTO|FROM))?\s+["`]?(\w+)""", re.I)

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

def read_daily_usage(home=None, call=None, now=None):
    """Return (Workers and Pages requests by script, KV requests by action) since UTC midnight.

    An unavailable dataset is None. A successful dataset with no activity is {}.
    """
    tok = read_token(home)
    if not tok:
        return None, None
    end = int(time.time() if now is None else now)
    start = end - end % 86400
    iso = "%Y-%m-%dT%H:%M:%SZ"
    variables = {"a": ACC, "s": time.strftime(iso, time.gmtime(start)),
                 "e": time.strftime(iso, time.gmtime(max(start + 1, end)))}

    def counts(dataset, dimension):
        query = ("query($a:String!,$s:Time!,$e:Time!){viewer{accounts(filter:{accountTag:$a}){"
                 + f"{dataset}(limit:1000,filter:{{datetime_geq:$s,datetime_lt:$e}})"
                 + f"{{dimensions{{{dimension}}} sum{{requests}}}}" + "}}}")
        status, response = (call or post)({"query": query, "variables": variables}, tok)
        if status != 200 or not isinstance(response, dict) or response.get("errors"):
            return None
        try:
            groups = response["data"]["viewer"]["accounts"][0][dataset]
            totals = {}
            for group in groups:
                name = group["dimensions"][dimension]
                count = group["sum"]["requests"]
                totals[name] = totals.get(name, 0) + count
            return totals
        except (KeyError, IndexError, TypeError):
            return None

    workers = counts("workersInvocationsAdaptive", "scriptName")
    pages = counts("pagesFunctionsInvocationsAdaptiveGroups", "scriptName")
    if workers is None or pages is None:
        workers = None
    else:
        for name, count in pages.items():
            workers[name] = workers.get(name, 0) + count
    return workers, counts("kvOperationsAdaptiveGroups", "actionType")


def _top(query, stat, field, home, call, now, window, n):
    """-> [("VERB table @<database id, 8 characters>", percent of all), ...] of the last `window` seconds, the biggest first; None when there is no token / no usable answer.
    Only the verb, the table and the database of a statement leave here, never its text."""
    tok = read_token(home)
    if not tok: return None
    t = time.time() if now is None else now; iso = lambda x: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(x))
    st, d = (call or post)({"query": query, "variables": {"a": ACC, "s": iso(t - window), "e": iso(t)}}, tok)
    try:
        by = {}
        for g in d["data"]["viewer"]["accounts"][0]["d1QueriesAdaptiveGroups"]:
            m = stat(g["dimensions"]["query"]); k = (m or "other") + " @" + g["dimensions"]["databaseId"][:8]
            by[k] = by.get(k, 0) + g["sum"][field]
        total = sum(by.values())
        return [(k, round(v * 100 / total)) for k, v in sorted(by.items(), key=lambda x: (-x[1], x[0]))[:n] if v] if total else []
    except Exception: return None

def _written_name(q):
    m = STATEMENT.match(q)
    return f"{m[1].upper()} {m[2]}" if m else None

def _read_name(q):
    m = READ_FROM.search(q)
    return f"SELECT {m[1]}" if re.match(r"\s*(SELECT|WITH)\b", q, re.I) and m else _written_name(q)

def top_writers(home=None, call=None, now=None, window=86400, n=5):
    """#5818 the statements that wrote the most rows: [("INSERT events @1a2b3c4d", percent), ...]."""
    return _top(WRITERS, _written_name, "rowsWritten", home, call, now, window, n)

def top_readers(home=None, call=None, now=None, window=86400, n=5):
    """#6442 the statements that read the most rows: [("SELECT questions @1a2b3c4d", percent), ...]."""
    return _top(READERS, _read_name, "rowsRead", home, call, now, window, n)

def writers_text(top): return ", ".join(f"{k} {p}%" for k, p in top)

def is_day(s):
    """A date that exists, written YYYY-MM-DD."""
    try: return bool(re.fullmatch(r"\d{4}-\d\d-\d\d", s)) and bool(time.strptime(s, "%Y-%m-%d"))
    except ValueError: return False

def writers_line(day, home=None, call=None):
    """-> (text, exit code) for one UTC day."""
    end = calendar.timegm(time.strptime(day, "%Y-%m-%d")) + 86400
    if not read_token(home): return "D1 meter: no token saved (run tools/owner_scripts/2635_cf_read_token.py)", 1
    top = top_writers(home, call, now=end)
    if top is None: return "D1 meter: Cloudflare gave no usable answer", 1
    return f"D1 top writers {day} (UTC): " + (writers_text(top) or "no writes"), 0

def line(home=None, call=None, now=None):
    """-> (text, exit code): the one line to print."""
    if not read_token(home): return "D1 meter: no token saved (run tools/owner_scripts/2635_cf_read_token.py)", 1
    r = read_meter(home, call, now)
    if r is None: return "D1 meter: Cloudflare gave no usable answer", 1
    return "D1 rows_read last 24h: %d (rows_written %d)" % r, 0

if __name__ == "__main__":
    a = sys.argv[1:]
    if a and (len(a) != 2 or a[0] != "--writers" or not is_day(a[1])): print("usage: d1_meter.py [--writers YYYY-MM-DD]", file=sys.stderr); sys.exit(2)
    t, rc = writers_line(a[1]) if a else line(); print(t); sys.exit(rc)
