"""#2642 console probe (02:05 and 03:00 Israel, then hourly until 200 twice) + hourly D1 rows_read alarm. Fake clock, fake console, fake push.
Run: python3 tools/runner/test_console_probe.py"""
import os, tempfile, calendar, json
TMP = tempfile.mkdtemp(prefix="runs-test-"); os.environ["RUNNER_RUNS"] = TMP; os.environ["OREN_TEST"] = "1"; os.environ["OREN_HOME"] = TMP
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import console_probe as P, d1_meter as M

KEY = "SECRET-READ-KEY-xyz"; TOKEN = "SECRET-CF-TOKEN-abc"
CONF = {"url": "https://x.test", "push_key": "pk", "read_key": KEY}
def il(h, m, d=7):   # Israel winter time (UTC+2): 2026-12-<d> h:m -> epoch
    return calendar.timegm((2026, 12, d, h - 2, m, 0))

class Env:
    def __init__(self, codes): self.codes, self.pushed, self.logs, self.calls, self.path = list(codes), [], [], [], Path(tempfile.mkdtemp()) / "p.json"
    def http(self, method, url, key):
        self.calls.append((method, url, key)); return (self.codes.pop(0) if self.codes else 200), {}
    def run(self, now, meter=None):
        return P.tick(now=now, c=CONF, http=self.http, send=lambda t: self.pushed.append(t) or 1, log=self.logs.append, path=self.path, meter=meter or (lambda: None))

# slots: nothing before 02:05; once at 02:05; not again; once at 03:00
e = Env([200, 200])
e.run(il(2, 4)); assert not e.calls
e.run(il(2, 5)); assert len(e.calls) == 1 and e.calls[0][0] == "GET" and e.calls[0][2] == KEY
e.run(il(2, 6)); e.run(il(2, 40)); assert len(e.calls) == 1, "02:05 fires once"
e.run(il(3, 0)); assert len(e.calls) == 2, "03:00 fires once"
e.run(il(3, 1)); e.run(il(4, 5)); e.run(il(9, 0)); assert len(e.calls) == 2, "two 200s end the day's probing"
assert len(e.pushed) == 2 and all("200" in t and "ok" in t.lower() for t in e.pushed), e.pushed

# 503 = failure line; hourly retry until 200 twice
e = Env([503, 200, 503, 200])
e.run(il(2, 5)); assert "503" in e.pushed[0] and "FAIL" in e.pushed[0], e.pushed
e.run(il(3, 0)); assert len(e.calls) == 2                       # 03:00 slot, 200 (1 ok)
e.run(il(3, 30)); assert len(e.calls) == 2                      # not yet an hour since the last probe
e.run(il(4, 0)); assert len(e.calls) == 3 and "FAIL" in e.pushed[-1]   # hourly retry, 503
e.run(il(5, 0)); e.run(il(6, 0)); assert len(e.calls) == 4      # second 200 at 05:00 -> done
e.run(il(7, 0)); assert len(e.calls) == 4

# a new day starts again
e.codes = [200, 200]; e.run(il(2, 5, d=8)); assert len(e.calls) == 5

# idle alarm: the tick did not run in its slot (first look is 40 min late) -> one alarm
e = Env([200, 200])
e.run(il(2, 45)); assert any("missed" in t.lower() and "02:05" in t for t in e.pushed), e.pushed
n = len([t for t in e.pushed if "missed" in t.lower()]); e.run(il(2, 50)); assert len([t for t in e.pushed if "missed" in t.lower()]) == n == 1

# no console configured -> the probe cannot run: one failure line, no crash
e = Env([]); assert P.tick(now=il(2, 5), c=None, http=e.http, send=e.pushed.append, log=e.logs.append, path=e.path, meter=lambda: None) is None and "console" in e.pushed[0].lower()

# D1 rows_read: over the limit alarms, under stays quiet, no token = one log line
e = Env([200, 200]); e.run(il(10, 0), meter=lambda: (150001, 5)); assert any("rows_read" in t and "150001" in t for t in e.pushed), e.pushed
e = Env([]); e.run(il(10, 0), meter=lambda: (149999, 5)); assert not [t for t in e.pushed if "rows_read" in t]
e = Env([]); e.run(il(10, 0), meter=lambda: (150001, 5)); k = len(e.pushed); e.run(il(10, 30), meter=lambda: (150001, 5)); assert len(e.pushed) == k, "hourly only"
e = Env([]); e.run(il(10, 0), meter=lambda: None); assert not [t for t in e.pushed if "rows_read" in t] and any("no token" in l or "skipped" in l for l in e.logs)

# d1_meter: a one-hour window; the token never appears in output
(Path(TMP) / "cf_read.token").write_text(TOKEN)
seen = {}
def call(body, tok): seen.update(body["variables"]); return 200, {"data": {"viewer": {"accounts": [{"d1AnalyticsAdaptiveGroups": [{"sum": {"rowsRead": 7, "rowsWritten": 1}}]}]}}}
assert M.read_meter(call=call, now=100000, window=3600) == (7, 1)
assert seen["e"] > seen["s"] and (100000 - 3600) == calendar.timegm(__import__("time").strptime(seen["s"], "%Y-%m-%dT%H:%M:%SZ"))

# nothing printed or logged or pushed holds a key or token
e = Env([503]); e.run(il(2, 5), meter=lambda: (150001, 1))
blob = json.dumps(e.pushed + e.logs) + e.path.read_text()
assert KEY not in blob and TOKEN not in blob
print("test_console_probe: ok")
