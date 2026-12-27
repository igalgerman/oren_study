"""#1773 credit lane watch: two unread live reviews in a row = ONE alarm, ok resets, 24 h silence note, no model call. Run: python3 tools/runner/test_credit_watch.py"""
import os, tempfile, json; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-cw-"); os.environ["OREN_TEST"] = "1"
from pathlib import Path
from datetime import date, datetime
_key = Path(tempfile.mkdtemp(prefix="cw-key-")) / "anthropic_key"; _key.write_text("sk-ant-test", encoding="utf-8"); os.environ["OREN_API_KEY_FILE"] = str(_key)
import credit_watch as W

T0 = 1_800_000_000; H = 3600
ON = {"credit_review": {"enabled": True, "autoreload_off_confirmed": True}}
class F:
    def __init__(s, cfg=ON): s.runs, s.sent, s.cfg = tempfile.mkdtemp(prefix="cw-"), [], cfg
    def add(s, ts, status, **kw): 
        with open(Path(s.runs) / "credit_review_ledger.jsonl", "a", encoding="utf-8") as f: f.write(json.dumps({"ts": ts, "issue": 1, "pr": 2, "status": status, **kw}) + "\n")
    def go(s, now, reviewed=0, behind=False): return W.tick(now, s.sent.append, s.cfg, runs=s.runs, reviewed=lambda since: reviewed, log=lambda m: None, behind=lambda: behind)

# two unread in a row = one alarm with the undo; asking again for the same pair = none
f = F(); f.add(T0, "ok"); f.add(T0 + 10, "unread"); assert f.go(T0 + 20) == [] and not f.sent       # one unread: nothing
f.add(T0 + 30, "unread"); assert f.go(T0 + 40) == ["unread2"] and len(f.sent) == 1
assert "config.toml.bak-1669-20261202-222321" in f.sent[0] and "enabled" in f.sent[0], f.sent[0]
assert f.go(T0 + 50) == [] and f.go(T0 + H) == [] and len(f.sent) == 1                                 # no repeat for the same pair
f.add(T0 + 100, "unread"); assert f.go(T0 + 110) == [] and len(f.sent) == 1                            # a third unread of the same streak: still no repeat? (new pair differs)
# an ok line resets the streak: unread ok unread = none; then two more unread = a new alarm
g = F(); g.add(T0, "unread"); g.add(T0 + 1, "ok"); g.add(T0 + 2, "unread"); assert g.go(T0 + 3) == [] and not g.sent
g.add(T0 + 4, "unread"); assert g.go(T0 + 5) == ["unread2"] and len(g.sent) == 1
# only ok lines = none; compare runs are not live; fewer than two lines = none
h = F(); h.add(T0, "ok"); h.add(T0 + 1, "ok"); assert h.go(T0 + 2) == [] and not h.sent
c = F(); c.add(T0, "unread", compare=True); c.add(T0 + 1, "unread", compare=True); c.add(T0 + 2, "unread"); assert c.go(T0 + 3) == [] and not c.sent
# lane off: no alarm at all, even for two unread
o = F({}); o.add(T0, "unread"); o.add(T0 + 1, "unread"); assert o.go(T0 + 2) == [] and not o.sent
# no ledger at all, lane on, PRs reviewed: still nothing before 24 h from the first look, then one note
n = F(); assert n.go(T0, reviewed=3) == [] and not n.sent
assert n.go(T0 + 25 * H, reviewed=3) == ["silent24"] and len(n.sent) == 1 and "24" in n.sent[0]
assert n.go(T0 + 26 * H, reviewed=3) == [] and len(n.sent) == 1                                        # one note per silent stretch
# silence but nobody reviewed: no note
q = F(); q.go(T0); assert q.go(T0 + 25 * H, reviewed=0) == [] and not q.sent
# a live line within 24 h: no note
r = F(); r.add(T0 + 20 * H, "ok"); r.go(T0); assert r.go(T0 + 25 * H, reviewed=2) == [] and not r.sent       # #1952: 5 h after the line (a later look would be the 6 h spend note)
# the daily total vs the cap is one line, from the ledger, no model call
d = F(); d.add(T0, "ok", cost_usd=1.5, budget_usd=3.0); d.add(T0 + 5, "ok", cost_usd=0.5, budget_usd=3.0)
line = W.cost_line(d.runs, T0 + 10, {"credit_review": {"max_budget_usd": 3.0}}); assert "2.00" in line, line
# #1870 a credit-lane job row (`job` field) is spend, never a live review: two budget-cut jobs send no alarm, an ok job does not reset a real unread streak or hide silence
j = F(); j.add(T0, "ok"); j.add(T0 + 1, "incomplete", job="kid_text", issue=0); j.add(T0 + 2, "incomplete", job="kid_text", issue=0); assert j.go(T0 + 3) == [] and not j.sent, j.sent
k = F(); k.add(T0, "unread"); k.add(T0 + 1, "ok", job="docs_drift", issue=0); k.add(T0 + 2, "unread"); assert k.go(T0 + 3) == ["unread2"] and len(k.sent) == 1, "an ok job row hides a real streak"
m = F(); m.add(T0 + 20 * H, "ok", job="kid_text", issue=0); m.go(T0); assert m.go(T0 + 30 * H, reviewed=2) == ["silent24"], "job rows do not keep the 24 h silence check quiet"
d.add(T0 + 6, "ok", cost_usd=9.0, job="kid_text", issue=0); assert "2.00" in W.cost_line(d.runs, T0 + 10, {"credit_review": {"max_budget_usd": 3.0}}), "the live-review cost stays reviews only"

# #1952 five credit runs in a row end 'error' (reviews AND jobs count): ONE alarm with the last error text; an ok row resets; fewer than five = none
e = F()
for i in range(4): e.add(T0 + i, "error", job="kid_text", issue=0, note="exit code 1")
assert e.go(T0 + 10) == [] and not e.sent
e.add(T0 + 5, "error", note="Command failed: bad flag"); assert e.go(T0 + 11) == ["err5"] and len(e.sent) == 1 and "5" in e.sent[0] and "bad flag" in e.sent[0], e.sent
assert e.go(T0 + 12) == [] and len(e.sent) == 1                                                       # one alarm per streak
e.add(T0 + 20, "ok", cost_usd=0.5); e.go(T0 + 21)
for i in range(5): e.add(T0 + 30 + i, "error")
assert "err5" in e.go(T0 + 40) and sum("credit runs" in t for t in e.sent) == 2                                                  # a new streak after an ok row
c5 = F()
for i in range(5): c5.add(T0 + i, "error" if i != 2 else "incomplete")
assert "err5" not in c5.go(T0 + 10), "incomplete in the middle is not 'error in a row'"
c6 = F()
for i in range(5): c6.add(T0 + i, "error", compare=True)
assert "err5" not in c6.go(T0 + 10), "compare runs are not credit runs of the lane"
lo = F({})
for i in range(5): lo.add(T0 + i, "error")
assert lo.go(T0 + 10) == [] and not lo.sent, "lane off = no alarm"
# a push that was not delivered (owner_push.send returns 0) is not recorded: the next tick tries again
sent = []; drop = [0]
def send_fn(t): sent.append(t); return drop[0]
z = F()
for i in range(5): z.add(T0 + i, "error", job="kid_text", issue=0)
assert W.tick(T0 + 10, send_fn, z.cfg, runs=z.runs, log=lambda m: None) == [] and len(sent) == 1
drop[0] = 1; assert W.tick(T0 + 20, send_fn, z.cfg, runs=z.runs, log=lambda m: None) == ["err5"] and len(sent) == 2
# no credit spend for 6 h while the lane is on and work is due (a PR reviewed in those 6 h, or the pace is behind): ONE note per stretch; spend resets
s6 = F(); s6.add(T0, "error"); s6.go(T0, reviewed=2)
assert s6.go(T0 + 5 * H, reviewed=2) == [] and not s6.sent
assert s6.go(T0 + 7 * H, reviewed=2) == ["nospend6"] and len(s6.sent) == 1 and "6" in s6.sent[0]
assert s6.go(T0 + 8 * H, reviewed=2) == [] and len(s6.sent) == 1
s6.add(T0 + 9 * H, "ok", cost_usd=0.4); assert s6.go(T0 + 10 * H, reviewed=2) == [] and len(s6.sent) == 1
assert s6.go(T0 + 16 * H, reviewed=2) == ["nospend6"] and len(s6.sent) == 2                              # 6 h after the last spend: a new stretch
nd = F(); nd.go(T0, reviewed=0); assert nd.go(T0 + 8 * H, reviewed=0) == [], "nothing due: a quiet lane is fine"
bh = F(); bh.go(T0); assert bh.go(T0 + 8 * H, reviewed=0, behind=True) == ["nospend6"], "pace behind = jobs are due"
# a job row with spend counts as spend
jr = F(); jr.add(T0 + 7 * H, "ok", cost_usd=0.9, job="kid_text", issue=0); jr.go(T0, reviewed=2); assert jr.go(T0 + 8 * H, reviewed=2) == []
# #3968 an old "used up" stop (from a period before the current one) mutes no alarm: it is closed by the watch; a stop of the current period still mutes
import credit_review as CR
from datetime import date as _d, datetime as _dt
_NOON = lambda d: _dt.combine(d, __import__("datetime").time(12)).timestamp()
CFGD = {"credit_review": {**ON["credit_review"], "credit_day": 29}}
def stopped(used_up_day, now_day):
    s = F(CFGD); CR.RUNS = Path(s.runs); CR.save_state({"used_up_at": int(_NOON(used_up_day)), "stop_cause": "credit", "stop_sent": "credit"}, s.runs)
    s.add(_NOON(_d(2026, 12, 20)), "ok", cost_usd=1.0)               # an old live line, more than 24 h before now_day
    return s
s = stopped(_d(2026, 12, 20), _d(2026, 12, 30)); assert W.tick(_NOON(_d(2026, 12, 30)), s.sent.append, CFGD, runs=s.runs, reviewed=lambda x: 3, log=lambda m: None, today=_d(2026, 12, 30)) == ["silent24"], s.sent
assert not CR.stop_open(s.runs) and "used_up_at" not in CR.load_state(s.runs), CR.load_state(s.runs)       # the stop is closed (the lane retries by itself)
s = stopped(_d(2026, 12, 25), _d(2026, 12, 26)); assert W.tick(_NOON(_d(2026, 12, 26)), s.sent.append, CFGD, runs=s.runs, reviewed=lambda x: 3, log=lambda m: None, today=_d(2026, 12, 26)) == [] and CR.stop_open(s.runs)   # same period: still muted

print("test_credit_watch: ok")

# #1951 stale balance snapshot: older than 24 h = ONE owner alarm per snapshot (a new snapshot re-arms it); fresh or missing file = none
import time as _t
def _iso(t): return _t.strftime("%Y-%m-%dT%H:%M:%SZ", _t.gmtime(t))
def _snap(**kw):
    p = Path(tempfile.mkdtemp(prefix="cws-")) / "credit_budget.json"; p.write_text(json.dumps(kw), encoding="utf-8"); return p
s1 = F(); fresh = _snap(balance_snapshot_usd=10, snapshot_time=_iso(T0 - 5 * H))
assert W.snapshot_tick(T0, s1.sent.append, runs=s1.runs, path=fresh) is None and not s1.sent
old = _snap(balance_snapshot_usd=10, snapshot_time=_iso(T0 - 30 * H))
assert W.snapshot_tick(T0, s1.sent.append, runs=s1.runs, path=old) == 30 and len(s1.sent) == 1 and "30" in s1.sent[0]
assert W.snapshot_tick(T0 + H, s1.sent.append, runs=s1.runs, path=old) is None and len(s1.sent) == 1     # once per snapshot
new = _snap(balance_snapshot_usd=9, snapshot_time=_iso(T0 - 26 * H))
assert W.snapshot_tick(T0, s1.sent.append, runs=s1.runs, path=new) == 26 and len(s1.sent) == 2
assert W.snapshot_tick(T0, s1.sent.append, runs=s1.runs, path=Path("/nonexistent/x.json")) is None and len(s1.sent) == 2

# #3447: while a credit stop is open the "no spend 6 h" and "no review 24 h" notes stay quiet
import credit_review as CR
k = F(); k.add(T0, "ok", cost_usd=1.0); CR.save_state({"stop_sent": "limit", "limit_until": T0 + 90 * H}, k.runs)
k.go(T0 + 1); assert k.go(T0 + 30 * H, reviewed=3, behind=True) == [] and not k.sent, k.sent
CR.save_state({}, k.runs); assert k.go(T0 + 31 * H, reviewed=3, behind=True), "quiet only while the stop is open"
print("credit_watch ok")

# #5699 the lane is OFF on this machine, the ledger has spend in the last 30 days and a new cycle started: ONE alarm per cycle, with the owner's one command
def at(d): return datetime.combine(d, datetime.min.time()).timestamp() + 12 * H
OFF = {"credit_review": {"enabled": False, "autoreload_off_confirmed": False, "credit_day": 29, "credit_monthly_usd": 200}}
x = F(OFF); x.add(at(date(2026, 12, 12)), "ok", cost_usd=1.0)
assert x.go(at(date(2026, 12, 30))) == ["missing"] and len(x.sent) == 1 and "OFF" in x.sent[0] and "--cmd 5699" in x.sent[0], x.sent
assert x.go(at(date(2026, 12, 31))) == [] and x.go(at(date(2027, 1, 20))) == [] and len(x.sent) == 1, "one alarm per cycle"
assert x.go(at(date(2027, 1, 30))) == ["missing"] and len(x.sent) == 2, "a new cycle: once again"
assert "200" not in x.sent[0], "no amounts"
# credit left this cycle and the lane off = the same alarm (also with no spend row); no credit left = quiet
assert F(OFF).go(at(date(2026, 12, 24))) == ["missing"]
u = F(OFF); u.add(at(date(2026, 12, 12)), "ok", cost_usd=200.0); assert u.go(at(date(2026, 12, 24))) == [] and not u.sent, "credit used: nothing is missing"
assert u.go(at(date(2026, 12, 30))) == ["missing"], "the next cycle has credit again"
# off on this machine by a missing key, with both switches on
os.environ["OREN_API_KEY_FILE"] = str(_key) + ".none"
nk = F(); assert "missing" in nk.go(T0) and "no key file" in nk.sent[0], nk.sent
os.environ["OREN_API_KEY_FILE"] = str(_key)
# a push that was not delivered is tried again
drop[0] = 0; sent.clear(); y = F(OFF)
assert W.tick(T0, send_fn, y.cfg, runs=y.runs, log=lambda m: None) == [] and len(sent) == 1
drop[0] = 1; assert W.tick(T0 + 600, send_fn, y.cfg, runs=y.runs, log=lambda m: None) == ["missing"]
# lane ON but idle: credit left and no spend for 48 h, even with no work due; one per cycle; a run keeps it quiet
i = F(); assert i.go(T0) == [] and i.go(T0 + 47 * H) == []
assert i.go(T0 + 49 * H) == ["missing"] and "idle" in i.sent[0] and i.go(T0 + 72 * H) == [] and len(i.sent) == 1, i.sent
b = F(); b.add(T0 + 40 * H, "ok", cost_usd=0.5); b.go(T0); assert "missing" not in b.go(T0 + 49 * H)
