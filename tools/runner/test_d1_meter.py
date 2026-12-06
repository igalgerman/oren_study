#!/usr/bin/env python3
"""#2623: D1 rows_read meter (fake token, fake Cloudflare, no network), the owner script for the token (fake prompt, temp home) and the 503 body log of the console mirror.
Run: python3 tools/runner/test_d1_meter.py"""
import importlib.util, io, json, os, sys, tempfile, urllib.error
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
os.environ["OREN_TEST"] = "1"
import d1_meter as M
FAKE = "FAKE-meter-token-" + "x" * 20
fails = []
def ok(name, cond, info=""):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else " " + str(info)), file=sys.__stdout__); cond or fails.append(name)

def cf(n, seen=None):
    def post(token, body):
        if seen is not None: seen.append((token, body))
        return {"data": {"viewer": {"accounts": [{"d1AnalyticsAdaptiveGroups": [{"sum": {"rowsRead": n}}]}]}}}
    return post

ok("levels: 49 -> 0, 50 -> 50, 75 -> 75, 91 -> 90", [M.level(int(M.LIMIT * p / 100)) for p in (49, 50, 76, 91)] == [0, 50, 75, 90])
seen = []; ok("rows_read reads one number with the token in the header call only", M.rows_read(FAKE, "acct", "2026-12-06", cf(4_550_000, seen)) == 4_550_000 and seen[0][0] == FAKE and "acct" in json.dumps(seen[0][1]) and FAKE not in json.dumps(seen[0][1]))
ok("unreadable answer -> None, never raises", M.rows_read(FAKE, "a", "d", lambda t, b: {"errors": [1]}) is None and M.rows_read(FAKE, "a", "d", lambda t, b: 1 / 0) is None)

with tempfile.TemporaryDirectory() as d:
    sf = Path(d) / "m.json"; sent = []
    al = lambda rule, subject, text, info=False, every=None: sent.append((rule, subject, text))
    t0 = 1_796_000_000
    r = M.tick(now=t0, state_file=sf, account="acct", token=FAKE, post=cf(4_600_000), alarm=al)
    ok("91 percent -> ONE alarm at level 90, text has the percent and the reset, no token", r["alarmed"] == 90 and len(sent) == 1 and sent[0][0] == "D1-ROWS-READ" and "92 percent" in sent[0][2] and FAKE not in json.dumps(sent), sent)
    ok("the hourly gate holds", M.tick(now=t0 + 600, state_file=sf, account="acct", token=FAKE, post=cf(4_700_000), alarm=al).get("skipped") == "gate")
    M.tick(now=t0 + 3700, state_file=sf, account="acct", token=FAKE, post=cf(4_700_000), alarm=al)
    ok("the same level does not alarm twice the same day", len(sent) == 1)
    M.tick(now=t0 + 7400, state_file=sf, account="acct", token=FAKE, post=cf(2_000_000), alarm=al)
    ok("under 50 percent: no alarm", len(sent) == 1)
    M.tick(now=t0 + 11000, state_file=sf, account="acct", token=FAKE, post=cf(2_600_000), alarm=al)
    ok("level 50 on the same day: its own alarm", len(sent) == 2 and sent[1][1] == "d1-50", sent)
    sent.clear(); sf2 = Path(d) / "u.json"
    r = M.tick(now=t0, state_file=sf2, account="acct", token="", alarm=al)
    ok("no token = the named unknown, once a day, info", r.get("skipped") == "no token" and len(sent) == 1 and sent[0][0] == "D1-METER-UNKNOWN" and "unknown" in sent[0][2])
    M.tick(now=t0 + 4000, state_file=sf2, account="acct", token="", alarm=al)
    ok("the unknown is said once that day", len(sent) == 1)
    sf3 = Path(d) / "x.json"; r = M.tick(now=t0, state_file=sf3, account="acct", token=FAKE, post=lambda t, b: 1 / 0, alarm=al)
    ok("a failing meter is a named error, no alarm for a number", r.get("error") == "meter unreadable")

# the owner script: fake prompt, temp home, fake verify
spec = importlib.util.spec_from_file_location("o2623", HERE.parent / "owner_scripts" / "2623_cf_meter_token.py"); O = importlib.util.module_from_spec(spec); spec.loader.exec_module(O)
with tempfile.TemporaryDirectory() as d:
    import playlog; old_home = playlog.HOME; playlog.HOME = Path(d); f = Path(d) / "cf_meter.key"; out = io.StringIO()
    so = sys.stdout; sys.stdout = out
    try:
        c = O.main(check=True, ask=lambda p: 1 / 0)
        ok("--check changes nothing and asks nothing", c == 0 and not f.exists())
        ok("a short value is refused, nothing written", O.main(ask=lambda p: "short", verify_fn=lambda t: True) == 1 and not f.exists())
        ok("a token Cloudflare refuses is not stored", O.main(ask=lambda p: FAKE, verify_fn=lambda t: False) == 1 and not f.exists())
        ok("a good token is stored (owner only), never printed", O.main(ask=lambda p: FAKE, verify_fn=lambda t: True) == 0 and f.read_text() == FAKE and (os.name == "nt" or oct(f.stat().st_mode & 0o777) == "0o600") and FAKE not in out.getvalue())
        f.write_text("old-token-value-xxxxxxxxxxxx"); O.main(ask=lambda p: FAKE, verify_fn=lambda t: True)
        ok("an existing file is backed up first", (Path(d) / "cf_meter.key.bak").read_text() == "old-token-value-xxxxxxxxxxxx")
    finally: sys.stdout = so
    playlog.HOME = old_home

# console mirror: a 503 keeps its body (200 chars) and the time in the log, never the key
import console_mirror as CM
lines = []; CM.log = lines.append
class E503(urllib.error.HTTPError):
    def __init__(self): super().__init__("https://x/api/console/todos?a=1", 503, "x", {}, io.BytesIO(b'{"error":"D1 over limit KEYX ' + b"y" * 300 + b'"}'))
real = urllib.request.urlopen
def boom(req, timeout=None): raise E503()
urllib.request.urlopen = boom
try: code, _ = CM.http("GET", "https://x/api/console/todos?a=1", "KEYX")
finally: urllib.request.urlopen = real
ok("a 503 logs status, route, time and the first 200 chars of the body, key hidden", code == 503 and len(lines) == 1 and "HTTP 503" in lines[0] and "D1 over limit" in lines[0] and "KEYX" not in lines[0] and " at 20" in lines[0] and len(lines[0]) < 400, lines)
print("RESULT d1_meter", "FAIL " + ", ".join(fails) if fails else "PASS"); sys.exit(1 if fails else 0)
