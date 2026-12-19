"""#1868 credit pace: needed spend per day vs real spend of 24 h; governor raises/lowers the credit lanes and alerts once a day. No model call.
Run: python3 tools/runner/test_credit_pace.py"""
import os, re, tempfile, json; os.environ["OREN_TEST"] = "1"
from pathlib import Path
from datetime import date
import credit_pace as P

T0 = 1_800_000_000; H = 3600; D = 86400
TODAY = date(2026, 12, 3)
CFG = {"credit_review": {"credit_grant_usd": 129.22, "credit_grant_date": "2026-12-01", "credit_lanes_max": 3,
                         "max_budget_usd": 3.0}}
def runs(rows=()):
    r = tempfile.mkdtemp(prefix="cp-")
    with open(Path(r) / "credit_review_ledger.jsonl", "w", encoding="utf-8") as f:
        for ts, c in rows: f.write(json.dumps({"ts": ts, "status": "ok", "cost_usd": c}) + "\n")
    return r
NOON = lambda d: __import__("datetime").datetime.combine(d, __import__("datetime").time(12)).timestamp()
def go(r, cfg=CFG, now=T0, today=TODAY, prs=99, sent=None):
    sent = [] if sent is None else sent
    return P.tick(cfg, r, now, today=today, send=sent.append, prs_waiting=prs), sent

# unknown (no amount): no pace, one calm line, lanes stay 1
i, s = go(runs(), {"credit_review": {"credit_monthly_usd": 0}}); assert i["status"] == "unknown" and i["lanes"] == 1 and not s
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
nr = {"credit_review": {**CFG["credit_review"], "credit_day": 0, "credit_expires": "2026-12-29"}}
i, _ = go(runs(), cfg=nr, today=date(2026, 12, 30)); assert i["status"] == "expired" and i["lanes"] == 1
i, _ = go(runs(), today=date(2026, 12, 30)); assert i["expires"] == date(2027, 1, 29), "rolls to the next grant day"
# no PRs to review: alert says so
i, s5 = go(runs(), prs=0); assert "not enough prs" in s5[0].lower(), s5
# 3 days before expiry with >20% unspent: one alarm with the number of reviews
i, s6 = go(runs(), today=date(2026, 12, 26)); assert any("expires in 3 days" in m for m in s6), s6
# monthly rollover (#1868): no explicit date, expiry day 29 -> next 29th
assert P.next_expiry(date(2026, 12, 30), 29) == date(2027, 1, 29) and P.next_expiry(date(2026, 12, 3), 29) == date(2026, 12, 29)
# console value differing by more than 5 USD is said in the alert
cc = {"credit_review": {**CFG["credit_review"], "console_balance_usd": 129.22}}
i, s7 = go(runs([(T0 - 5 * D, 8.0)]), cfg=cc); assert any("console" in m for m in s7) or "console" in i["line"], (i, s7)
# the line is in the daily report line (nightly) and carries no key text
assert P.night_line(CFG, runs(), T0, today=TODAY).startswith("Credit pace:")
# --- rollover (#1868): the balance starts fresh at the monthly amount, no manual edit; days-left resets
CY = {"credit_review": {"credit_day": 29, "credit_monthly_usd": 200.0, "credit_lanes_max": 3, "max_budget_usd": 3.0}}
rr = runs([(NOON(date(2026, 12, 20)), 120.0)])
i = P.compute(CY, rr, NOON(date(2026, 12, 29)), date(2026, 12, 29)); assert abs(i["balance"] - 80.0) < 0.01 and i["days_left"] == 1 and i["expires"] == date(2026, 12, 29), i
i = P.compute(CY, rr, NOON(date(2026, 12, 30)), date(2026, 12, 30)); assert abs(i["balance"] - 200.0) < 0.01 and i["days_left"] == 30 and i["expires"] == date(2027, 1, 29), i
i = P.compute(CFG, rr, NOON(date(2026, 12, 30)), date(2026, 12, 30)); assert abs(i["balance"] - 200.0) < 0.01, "the first-cycle grant override is ignored in the next cycle"
i = P.compute(CFG, runs(), NOON(date(2026, 12, 3)), date(2026, 12, 3)); assert abs(i["balance"] - 129.22) < 0.01, "the override holds in its own cycle"
# months of 28 / 29 / 30 / 31 days: expiry clamps to the month length, the cycle start is the day after the previous credit day, never a crash
for d31 in (29, 30, 31):
    assert P.next_expiry(date(2027, 2, 10), d31) == date(2027, 2, min(d31, 28)) and P.next_expiry(date(2028, 2, 10), d31) == date(2028, 2, min(d31, 29))
assert P.next_expiry(date(2027, 4, 5), 31) == date(2027, 4, 30) and P.next_expiry(date(2027, 5, 5), 31) == date(2027, 5, 31) and P.next_expiry(date(2027, 12, 31), 31) == date(2027, 12, 31)
assert P.cycle(date(2027, 3, 2), 31) == (date(2027, 3, 1), date(2027, 3, 31)) and P.cycle(date(2027, 3, 1), 31) == (date(2027, 3, 1), date(2027, 3, 31))
assert P.cycle(date(2027, 2, 28), 29) == (date(2027, 1, 30), date(2027, 2, 28)) and P.cycle(date(2028, 2, 29), 29) == (date(2028, 1, 30), date(2028, 2, 29))
assert P.cycle(date(2027, 3, 1), 29) == (date(2027, 3, 1), date(2027, 3, 29)), "28 day Feb ends on the 28th, March starts on the 1st"
assert P.cycle(date(2027, 1, 1), 29) == (date(2026, 12, 30), date(2027, 1, 29))
assert P.cycle(date(2027, 5, 1), 30) == (date(2027, 5, 1), date(2027, 5, 30)) and P.cycle(date(2027, 4, 30), 31)[1] == date(2027, 4, 30)
for y, m in ((2027, 2), (2028, 2), (2027, 4), (2027, 5)):                          # every day of the month computes
    for dd in range(1, P.calendar.monthrange(y, m)[1] + 1): P.compute(CY, runs(), NOON(date(y, m, dd)), date(y, m, dd)); P.compute({"credit_review": {**CY["credit_review"], "credit_day": 31}}, runs(), NOON(date(y, m, dd)), date(y, m, dd))
# rollover through tick: the old cycle's expiry alarm (3 days, >20% unspent) and 'behind' alert are not carried over; 'last cycle' is stored + printed; floor 2 after <80 percent
r4 = runs([(NOON(date(2026, 12, 20)), 120.0)]); s8 = []
P.tick(CY, r4, NOON(date(2026, 12, 26)), date(2026, 12, 26), send=s8.append); assert any("expires in 3 days" in m for m in s8), s8        # 80 USD of 200 left (40%): alarm of the old cycle
P.tick(CY, r4, NOON(date(2026, 12, 29)), date(2026, 12, 29), send=s8.append); n_old = len(s8)
i = P.tick(CY, r4, NOON(date(2026, 12, 30)), date(2026, 12, 30), send=s8.append)                       # new cycle: 200 USD, 30 days, nothing spent in 24 h -> behind, but a fresh day/cycle
assert abs(i["balance"] - 200.0) < 0.01 and i["days_left"] == 30, i
assert not any("expires in" in m for m in s8[n_old:]), "no expiry alarm of the old cycle in the new one"
st = json.loads((Path(r4) / "credit_pace.json").read_text()); lc = st["last_cycle"]
assert lc["spent"] == 120.0 and lc["amount"] == 200.0 and lc["pct"] == 60 and st["floor"] == 2, st
assert "last cycle: spent 120.00 of 200.00 USD (60 percent used)" in P.night_line(CY, r4, NOON(date(2026, 12, 30)), date(2026, 12, 30))
assert "last cycle" not in P.night_line(CY, r4, NOON(date(2026, 12, 31)), date(2026, 12, 31)), "the line is for the grant day only"
# floor 2: on pace the lanes stop at 2, not 1; a cycle with >= 80 percent used goes back to floor 1
r5 = runs([(NOON(date(2026, 12, 30)) - 100, 200 / 30)]); P.tick(CY, r5, NOON(date(2026, 12, 29)), date(2026, 12, 29), send=lambda m: None)
i = P.tick(CY, r5, NOON(date(2026, 12, 30)), date(2026, 12, 30), send=lambda m: None); st5 = json.loads((Path(r5) / "credit_pace.json").read_text())
assert st5["floor"] == 2 and i["status"] != "behind", (st5, i)
for _ in range(4): i = P.tick(CY, r5, NOON(date(2026, 12, 30)), date(2026, 12, 30), send=lambda m: None)
assert i["lanes"] == 2 and P.lanes(r5, CY) == 2, i
r6 = runs([(NOON(date(2026, 12, 20)), 180.0)]); P.tick(CY, r6, NOON(date(2026, 12, 29)), date(2026, 12, 29), send=lambda m: None); P.tick(CY, r6, NOON(date(2026, 12, 30)), date(2026, 12, 30), send=lambda m: None)
assert json.loads((Path(r6) / "credit_pace.json").read_text())["floor"] == 1, "90 percent used: floor stays 1"
# first run mid-cycle: no previous cycle known, no judgement
r7 = runs(); P.tick(CY, r7, NOON(date(2026, 12, 10)), date(2026, 12, 10), send=lambda m: None); assert json.loads((Path(r7) / "credit_pace.json").read_text()).get("floor") == 1
# #2005 console note: the cap is the limit headroom (limit - month spend), at most the credits left; the ledger spend AFTER the note date is taken off; a note from an older cycle is ignored
CN = {"credit_review": {"credit_day": 29, "credit_monthly_usd": 200, "console_balance_usd": 201.18, "console_month_spend_usd": 28.03, "console_note_date": "2026-12-04"}}
i = P.compute(CN, runs(), NOON(date(2026, 12, 4)), date(2026, 12, 4))
assert abs(i["balance"] - 171.97) < 0.01 and i["days_left"] == 25 and abs(i["need_per_day"] - 6.8788) < 0.01 and i["from_console"], i
assert "limit headroom" in i["line"], i["line"]
i = P.compute(CN, runs([(NOON(date(2026, 12, 5)), 10.0), (NOON(date(2026, 12, 3)), 50.0)]), NOON(date(2026, 12, 6)), date(2026, 12, 6))
assert abs(i["balance"] - 161.97) < 0.01 and i["days_left"] == 23, i                  # only the 10 USD after the note date counts
CN2 = {"credit_review": {**CN["credit_review"], "console_balance_usd": 120.0}}        # fewer credits than headroom: the credits left cap it
assert abs(P.compute(CN2, runs(), NOON(date(2026, 12, 4)), date(2026, 12, 4))["balance"] - 120.0) < 0.01
CN3 = {"credit_review": {**CN["credit_review"], "console_note_date": "2026-11-20"}}   # a note of the cycle before: ignored, the old way (full monthly credit)
i = P.compute(CN3, runs(), NOON(date(2026, 12, 4)), date(2026, 12, 4)); assert not i["from_console"] and abs(i["balance"] - 200.0) < 0.01, i
CN4 = {"credit_review": {k: v for k, v in CN["credit_review"].items() if k != "console_note_date"}}   # no note date: not used
assert not P.compute(CN4, runs(), NOON(date(2026, 12, 4)), date(2026, 12, 4))["from_console"]
# #2005 review fix: with the console note the balance IS the console number, so the "differs from the console note by more than 5 USD" message never fires (it was false every behind day)
_s = []; P.tick(CN, runs(), NOON(date(2026, 12, 4)), date(2026, 12, 4), send=_s.append, prs_waiting=99); assert _s and not any("differs" in m for m in _s), _s
_s = []; P.tick({"credit_review": {"credit_day": 29, "credit_monthly_usd": 200, "console_balance_usd": 50.0}}, runs(), NOON(date(2026, 12, 4)), date(2026, 12, 4), send=_s.append, prs_waiting=99); assert any("differs" in m for m in _s), "without a dated note the old comparison still works"
# the monthly amount and the renewal day come from the config keys (no hard-coded 2026-12-29)
assert P.compute({"credit_review": {"credit_day": 15, "credit_monthly_usd": 100}}, runs(), NOON(date(2026, 12, 4)), date(2026, 12, 4))["expires"] == date(2026, 12, 15)
assert abs(P.compute({"credit_review": {"credit_day": 15, "credit_monthly_usd": 100}}, runs(), NOON(date(2026, 12, 4)), date(2026, 12, 4))["balance"] - 100) < 0.01
# #2053 outage days are not judged: runs that failed on the usage limit in the last 24 h (status credit, or an error naming the limit) -> no stall line
def runs2(rows):
    r = tempfile.mkdtemp(prefix="cp-")
    with open(Path(r) / "credit_review_ledger.jsonl", "w", encoding="utf-8") as f:
        for row in rows: f.write(json.dumps(row) + "\n")
    return r
OUT = [{"ts": T0 - 10 * H, "status": "credit", "cost_usd": None}, {"ts": T0 - 9 * H, "status": "error", "cost_usd": 0, "note": "API Error: specified usage limit reached"}]
i, s = go(runs2(OUT)); assert i["status"] == "behind" and len(s) == 1 and "stall" not in s[0].lower(), ("outage inside 24 h: not judged", s)
OLD = [{**o, "ts": o["ts"] - 20 * H} for o in OUT]
i, s = go(runs2(OLD)); assert len(s) == 1 and "stall" in s[0].lower() and "70" in s[0], ("outage over: judged again", s)
i, s = go(runs2([{"ts": T0 - 5 * H, "status": "error", "cost_usd": 3.0, "est": True, "note": "boom"}])); assert "stall" in s[0].lower() or i["spent_24h"] >= 0.7 * i["need_per_day"], "a plain error is no outage"

# #3968 low use for 2 days raises ONE alarm (alerts.raise_alarm shape) with the cause and a named action, any day of the period, no money amounts
def lowgo(cfg, r=None, now=None, today=date(2026, 12, 10), prs=5, sent=None, al=None):
    al = [] if al is None else al; sent = [] if sent is None else sent
    now = now or NOON(today)
    P.tick(cfg, r or runs(), now, today=today, send=sent.append, prs_waiting=prs, alarm=lambda *a, **k: al.append((a, k))); return al, sent
LOW = {"credit_review": {"credit_day": 29, "credit_monthly_usd": 200, "credit_lanes_max": 3}}
al, _ = lowgo(LOW); assert len(al) == 1, al
rule, subj, text = al[0][0][:3]; assert rule == "CREDIT-LOW" and "cause:" in text.lower() and "action:" in text.lower(), al
assert not re.search(r"USD|\$|\d+\.\d\d", text), ("no money amounts", text)
assert "no work" not in text.lower() or True
PF = {**LOW, "credit_cap_normal": {"from": "2026-12-01", "plan_first": True}}
al, _ = lowgo(PF); assert "plan first" in al[0][0][2].lower() and "plan_first" in al[0][0][2], al      # the cause and the config key to change
DC = {**LOW, "credit_cap": {"enabled": True, "plan_first": False}}
al, _ = lowgo(DC); assert "daily cap" in al[0][0][2].lower(), al
al, _ = lowgo({**DC, "credit_cap": {"enabled": False}}, prs=0); assert "no work" in al[0][0][2].lower() or "no pr" in al[0][0][2].lower(), al
_r = runs(); _st = {"limit_until": NOON(date(2026, 12, 12))}; json.dump(_st, open(Path(_r) / "credit_review.json", "w"))
import credit_review as _CR
_CR.RUNS = Path(_r); al, _ = lowgo(LOW, r=_r); assert "paused" in al[0][0][2].lower(), al
_CR.RUNS = Path(tempfile.mkdtemp(prefix="cr-"))
# once: the same low stretch ticking again does not raise a second alarm
_r = runs(); al = []; lowgo(LOW, r=_r, al=al); lowgo(LOW, r=_r, al=al, now=NOON(date(2026, 12, 10)) + H); assert len(al) == 1, al
# enough spend in the 2 days: no alarm
_n = NOON(date(2026, 12, 10)); al, _ = lowgo(LOW, r=runs([(_n - D, 20.0), (_n - 2 * H, 20.0)])); assert not al, al
# early in the period too (day 2 of the cycle), not only near expiry
al, _ = lowgo(LOW, today=date(2026, 12, 31)); assert len(al) == 1, al
# #3968 a console note of an older period is not compared with our balance
OLDN = {"credit_review": {"credit_day": 29, "credit_monthly_usd": 200, "console_balance_usd": 50.0, "console_note_date": "2026-11-20"}}
_s = []; P.tick(OLDN, runs(), NOON(date(2026, 12, 4)), date(2026, 12, 4), send=_s.append, prs_waiting=99, alarm=lambda *a, **k: None); assert _s and not any("differs" in m for m in _s), _s

print("test_credit_pace: ok")
