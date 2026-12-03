"""#1868 credit pace: needed spend per day vs real spend of 24 h; governor raises/lowers the credit lanes and alerts once a day. No model call.
Run: python3 tools/runner/test_credit_pace.py"""
import os, tempfile, json; os.environ["OREN_TEST"] = "1"
from pathlib import Path
from datetime import date
import credit_pace as P

T0 = 1_800_000_000; H = 3600; D = 86400
TODAY = date(2026, 12, 3)
CFG = {"credit_review": {"credit_grant_usd": 129.22, "credit_grant_date": "2026-12-01", "credit_expires": "2026-12-29", "credit_lanes_max": 3,
                         "max_budget_usd": 3.0}}
def runs(rows=()):
    r = tempfile.mkdtemp(prefix="cp-")
    with open(Path(r) / "credit_review_ledger.jsonl", "w", encoding="utf-8") as f:
        for ts, c in rows: f.write(json.dumps({"ts": ts, "status": "ok", "cost_usd": c}) + "\n")
    return r
def go(r, cfg=CFG, now=T0, today=TODAY, prs=99, sent=None):
    sent = [] if sent is None else sent
    return P.tick(cfg, r, now, today=today, send=sent.append, prs_waiting=prs), sent

# unknown expiry: no pace, one calm line, lanes stay 1
i, s = go(runs(), {"credit_review": {"credit_grant_usd": 100}}); assert i["status"] == "unknown" and i["lanes"] == 1 and not s
# behind: nothing spent in 24 h, 26 days left -> ~4.97 USD/day needed; lanes +1, ONE alert with number of extra reviews
r = runs([(T0 - 5 * D, 8.0)]); i, s = go(r)
assert i["status"] == "behind" and i["lanes"] == 2 and len(s) == 1 and "extra reviews" in s[0], (i, s)
assert abs(i["need_per_day"] - (129.22 - 8.0) / 26) < 0.01, i
assert "behind by" in i["line"] and "USD per day" in i["line"], i["line"]
# second tick same day: lanes keep rising (cap 3) but NO second alert
i, s2 = go(r, now=T0 + H, sent=s); assert i["lanes"] == 3 and len(s) == 1
i, _ = go(r, now=T0 + 2 * H, sent=s); assert i["lanes"] == 3, "cap"
# next day: one more alert
i, _ = go(r, now=T0 + D + H, today=date(2026, 12, 4), sent=s); assert len(s) == 2
# on pace: spent 24 h = need -> lanes go back down by one per tick, no alert
r2 = runs([(T0 - 100, 4.7)]); i, s3 = go(r2, now=T0, sent=[]); assert i["status"] == "on pace", i
st = json.loads((Path(r) / "credit_pace.json").read_text()); assert st["lanes"] == 3
Path(r2, "credit_pace.json").write_text(json.dumps({"lanes": 3})); i, s4 = go(r2, sent=[]); assert i["lanes"] == 2 and not s4
# ahead: spending far above the need
r3 = runs([(T0 - 100, 20.0)]); i, _ = go(r3, sent=[]); assert i["status"] == "ahead" and "ahead" in i["line"], i
# expired
nr = {"credit_review": {**CFG["credit_review"], "credit_day": 0}}
i, _ = go(runs(), cfg=nr, today=date(2026, 12, 30)); assert i["status"] == "expired" and i["lanes"] == 1
i, _ = go(runs(), today=date(2026, 12, 30)); assert i["expires"] == date(2027, 1, 29), "rolls to the next grant day"
# no PRs to review: alert says so
i, s5 = go(runs(), prs=0); assert "not enough prs" in s5[0].lower(), s5
# 3 days before expiry with >20% unspent: one alarm with the number of reviews
i, s6 = go(runs(), today=date(2026, 12, 26)); assert any("expires in 3 days" in m for m in s6), s6
# monthly rollover: no explicit date, expiry day 29 -> next 29th
assert P.next_expiry(date(2026, 12, 30), 29) == date(2027, 1, 29) and P.next_expiry(date(2026, 12, 3), 29) == date(2026, 12, 29)
# console value differing by more than 5 USD is said in the alert
cc = {"credit_review": {**CFG["credit_review"], "console_balance_usd": 129.22}}
i, s7 = go(runs([(T0 - 5 * D, 8.0)]), cfg=cc); assert any("console" in m for m in s7) or "console" in i["line"], (i, s7)
# the line is in the daily report line (nightly) and carries no key text
assert P.night_line(CFG, runs(), T0, today=TODAY).startswith("Credit pace:")
print("test_credit_pace: ok")
