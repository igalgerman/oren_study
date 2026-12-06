#!/usr/bin/env python3
"""#2623 D1 rows_read meter. READ ONLY: one GraphQL query (Cloudflare Analytics) with the new read-only token (Account Analytics: Read + D1: Read, NOT the deploy token).
Daily check (own watchdog step `d1_meter_tick`, once an hour, so a failing check never skips the others): today's rows_read of the account's D1 against the 5,000,000 a day free limit;
at 50 / 75 / 90 percent ONE alarm per level per day through watchdog.alarm (Slack + Dot + owner push, alerts.py), before the provider's own mail. Numbers are counts of reads, no play data.
No token on this PC = a clearly named unknown: the tick says `meter unknown: no token` once a day (the owner card of #2623 sets the token up).
The token file is HOME/cf_meter.key (HOME of tools/playlog.py) (written by tools/owner_scripts/2623_cf_meter_token.py); it is never printed, logged or sent anywhere but api.cloudflare.com.
Usage: python3 tools/runner/d1_meter.py [--check]"""
import json, os, sys, time, urllib.request
from pathlib import Path

LIMIT = 5_000_000
LEVELS = (50, 75, 90)
GQL = "https://api.cloudflare.com/client/v4/graphql"
QUERY = "query($a:String!,$d:Date!){viewer{accounts(filter:{accountTag:$a}){d1AnalyticsAdaptiveGroups(limit:1,filter:{date_geq:$d,date_leq:$d}){sum{rowsRead}}}}}"
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))

def home():
    import playlog; return playlog.HOME   # the private data folder (never the repo)

def read_key(h=None):
    try: return ((h or home()) / "cf_meter.key").read_text(encoding="utf-8").strip()
    except OSError: return ""

def _post(token, body):
    req = urllib.request.Request(GQL, data=json.dumps(body).encode("utf-8"), method="POST",
                                 headers={"authorization": "Bearer " + token, "content-type": "application/json", "user-agent": "factory-meter"})
    with urllib.request.urlopen(req, timeout=20) as r: return json.loads(r.read().decode("utf-8"))

def rows_read(token, account, day, post=None):
    """-> rows read on `day` (UTC date string) or None when unreadable. Never raises, never prints the token."""
    try:
        j = (post or _post)(token, {"query": QUERY, "variables": {"a": account, "d": day}})
        g = j["data"]["viewer"]["accounts"][0]["d1AnalyticsAdaptiveGroups"]
        return int(sum((x.get("sum") or {}).get("rowsRead", 0) for x in g))
    except Exception: return None

def pct(n): return int(n * 100 / LIMIT)

def level(n):
    """-> the highest of 50 / 75 / 90 that the percent reached, else 0."""
    p = pct(n)
    return max([l for l in LEVELS if p >= l] or [0])

def tick(now=None, state_file=None, account=None, post=None, alarm=None, token=None):
    """-> {ok, skipped?, rows?, pct?, alarmed?}. One alarm per level per day (state file); the reset is 02:00 Israel = 23:00 UTC the day before: a new UTC date starts a fresh count, a safe approximation."""
    now = time.time() if now is None else now
    h = home(); sf = Path(state_file) if state_file else h / "d1_meter.json"
    try: st = json.loads(sf.read_text(encoding="utf-8"))
    except (OSError, ValueError): st = {}
    day = time.strftime("%Y-%m-%d", time.gmtime(now))
    if now - st.get("last", 0) < 3600: return {"ok": False, "skipped": "gate"}
    st["last"] = now
    token = read_key(h) if token is None else token
    if account is None:
        try: import runner as R; account = os.environ.get("CLOUDFLARE_ACCOUNT_ID") or R.CFG.get("cloudflare_account_id", "")
        except Exception: account = os.environ.get("CLOUDFLARE_ACCOUNT_ID", "")
    def save():
        try: sf.parent.mkdir(parents=True, exist_ok=True); sf.write_text(json.dumps(st), encoding="utf-8")
        except OSError: pass
    if not token or not account:
        first = st.get("unknown_day") != day; st["unknown_day"] = day; save()
        if first and alarm: alarm("D1-METER-UNKNOWN", "d1", "D1 rows_read meter unknown: no read-only Cloudflare token on this PC (owner card of #2623). The provider mail is the only warning until then.", info=True)
        return {"ok": False, "skipped": "no token"}
    n = rows_read(token, account, day, post)
    if n is None: save(); return {"ok": False, "error": "meter unreadable"}
    lv = level(n); sent = st.get("sent", {}) if st.get("sent_day") == day else {}
    st["sent_day"] = day; alarmed = None
    if lv and str(lv) not in sent and alarm:
        alarm("D1-ROWS-READ", f"d1-{lv}", f"D1 rows_read today is {pct(n)} percent of the 5,000,000 daily limit ({n}). At 100 percent saves, the event log and new voice audio fail until the reset at 02:00 Israel. Find the top reader (D1 Query Insights).")
        sent[str(lv)] = now; alarmed = lv
    st["sent"] = sent; save()
    return {"ok": True, "rows": n, "pct": pct(n), "alarmed": alarmed}

if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] != "--check": print("unknown flag", file=sys.stderr); sys.exit(2)
    r = tick(state_file=os.devnull if "--check" in sys.argv else None)
    print({k: v for k, v in r.items()}); sys.exit(0)
