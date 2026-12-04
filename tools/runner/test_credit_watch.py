"""#1773 credit lane watch: two unread live reviews in a row = ONE alarm, ok resets, 24 h silence note, no model call. Run: python3 tools/runner/test_credit_watch.py"""
import os, tempfile, json; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-cw-"); os.environ["OREN_TEST"] = "1"
from pathlib import Path
import credit_watch as W

T0 = 1_800_000_000; H = 3600
ON = {"credit_review": {"enabled": True, "autoreload_off_confirmed": True}}
class F:
    def __init__(s, cfg=ON): s.runs, s.sent, s.cfg = tempfile.mkdtemp(prefix="cw-"), [], cfg
    def add(s, ts, status, **kw): 
        with open(Path(s.runs) / "credit_review_ledger.jsonl", "a", encoding="utf-8") as f: f.write(json.dumps({"ts": ts, "issue": 1, "pr": 2, "status": status, **kw}) + "\n")
    def go(s, now, reviewed=0): return W.tick(now, s.sent.append, s.cfg, runs=s.runs, reviewed=lambda since: reviewed, log=lambda m: None)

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
r = F(); r.add(T0 + 20 * H, "ok"); r.go(T0); assert r.go(T0 + 30 * H, reviewed=2) == [] and not r.sent
# the daily total vs the cap is one line, from the ledger, no model call
d = F(); d.add(T0, "ok", cost_usd=1.5, budget_usd=3.0); d.add(T0 + 5, "ok", cost_usd=0.5, budget_usd=3.0)
line = W.cost_line(d.runs, T0 + 10, {"credit_review": {"max_budget_usd": 3.0}}); assert "2.00" in line, line
# #1870 a credit-lane job row (`job` field) is spend, never a live review: two budget-cut jobs send no alarm, an ok job does not reset a real unread streak or hide silence
j = F(); j.add(T0, "ok"); j.add(T0 + 1, "incomplete", job="kid_text", issue=0); j.add(T0 + 2, "incomplete", job="kid_text", issue=0); assert j.go(T0 + 3) == [] and not j.sent, j.sent
k = F(); k.add(T0, "unread"); k.add(T0 + 1, "ok", job="docs_drift", issue=0); k.add(T0 + 2, "unread"); assert k.go(T0 + 3) == ["unread2"] and len(k.sent) == 1, "an ok job row hides a real streak"
m = F(); m.add(T0 + 20 * H, "ok", job="kid_text", issue=0); m.go(T0); assert m.go(T0 + 30 * H, reviewed=2) == ["silent24"], "job rows do not keep the 24 h silence check quiet"
d.add(T0 + 6, "ok", cost_usd=9.0, job="kid_text", issue=0); assert "2.00" in W.cost_line(d.runs, T0 + 10, {"credit_review": {"max_budget_usd": 3.0}}), "the live-review cost stays reviews only"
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
print("credit_watch ok")
