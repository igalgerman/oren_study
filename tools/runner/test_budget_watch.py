"""#1105 budget watch: levels, one push per event, stall issue, weekly line. Run: python3 tools/runner/test_budget_watch.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-bw-"); os.environ["OREN_TEST"] = "1"
import budget_watch as B

T0 = 1_800_000_000; M = 60
class F:
    def __init__(s): s.runs, s.push, s.issues = tempfile.mkdtemp(prefix="bw-"), [], []
    def go(s, mins, pct, closed=(), raw=None):
        raw = raw or ("normal" if pct >= 40 else "slow" if pct >= 20 else "critical")
        return B.tick(T0 + mins * M, s.push.append, lambda t, b: s.issues.append((t, b)), list(closed), log=lambda m: None, runs=s.runs, raw=raw, pct_=pct)
BUILT = [1086, 1102, 1106, 1107, 1108, 1109]                        # the epic #1103 issues of fixes 1-6, closed

# entering slow = one push; staying slow = none; flapping around 40% = none (recovery needs 45%)
f = F(); assert f.go(0, 80) == [] and not f.push
assert f.go(5, 35) == [("level", "slow")] and len(f.push) == 1
assert f.go(10, 30) == [] and f.go(15, 41) == [] and f.go(20, 38) == [] and len(f.push) == 1, f.push
assert f.go(25, 50) == [] and len(f.push) == 1                           # recovered quietly (no stall)
# critical = one push; a stall over 10 min = one more; the end = one; each only once
assert f.go(30, 15) == [("level", "critical")] and len(f.push) == 2
assert f.go(35, 10) == [] and f.go(41, 10) == [("stall", 11)] and len(f.push) == 3
assert f.go(60, 10) == [] and len(f.push) == 3
assert f.go(70, 60) == [("stall_end", 40)] and len(f.push) == 4, f.push
assert f.issues == []                                                     # fixes 1-6 not built: no issue
# a critical dip under 10 min is not a stall
g = F(); g.go(0, 80); g.go(5, 15); g.go(8, 30); g.go(9, 70)
assert len(g.push) == 1 and B._load(g.runs).get("stalls") is None
# status line
assert B.line({"level": "slow"}, 35) == "GitHub 35% slow" and B.line({}, 80) == "GitHub 80%" and B.line({}, None) == ""
assert B._load(f.runs)["text"] == "GitHub 60%"
# fixes 1-6 built: a stall opens ONE P1 issue for fix 7 with the numbers; none when unbuilt fix is < 7 or all built
assert [f[1] for f in B.FIXES] == [1086, 1102, 1106, 1107, 1108, 1109, 1110]
assert B.next_fix([]) is None and B.next_fix([874]) is None and B.next_fix(BUILT[:5]) is None and B.next_fix(BUILT[1:]) is None
assert B.next_fix(BUILT)[0] == 7 and B.next_fix(BUILT + [874, 5])[0] == 7       # an unrelated closed issue (#874 webhook) never counts as fix 7
assert B.next_fix(BUILT + [1110]) is None                                       # all built
h = F(); h.go(0, 80, BUILT); h.go(5, 15, BUILT); h.go(16, 10, BUILT); h.go(30, 10, BUILT)
assert len(h.issues) == 1 and "fix 7" in h.issues[0][0] and "Part of epic #1103" in h.issues[0][1] and "10%" in h.issues[0][1], h.issues
k = F(); k.go(0, 80, BUILT + [1110]); k.go(5, 15, BUILT + [1110]); k.go(16, 10, BUILT + [1110])
assert k.issues == []                                                     # fix 7 already built: nothing to file
# weekly line: calls per day, stalls, minutes lost (from the rate log + stall history)
now = T0 + 7 * 86400
lines = [f"{T0 + i * 300} normal 90% app=4000/5000 readers: a=3 b=2" for i in range(0, 2016)]
st = {"stalls": [[now - 3 * 86400, now - 3 * 86400 + 2400], [now - 86400, now - 86400 + 1200]]}
assert B.week_stats(st, lines, now) == (1440, 2, 60), B.week_stats(st, lines, now)
assert B.week_line(st, lines, now) == "GitHub week: calls per day 1440, stalls 2, minutes lost 60"
assert B.week_stats({}, [], now) == (0, 0, 0)
print("ok #1105 budget watch")

# #3023: refusals in gh_limited.log count as critical (the readings can look healthy); a replay raises ONE stall, a short refusal none
import os as _os
def limited(f, mins, wait=300):
    with open(_os.path.join(f.runs, "gh_limited.log"), "a") as fh: fh.write(f"{T0 + mins * M} app graphql primary wait={wait}s caller=x:y\n")
r = F()
r.go(0, 90)
evs = []
for m in range(5, 125, 5):
    limited(r, m - 1); evs += r.go(m, 90, raw="normal")          # readings say normal and healthy, refusals go on
assert [e[0] for e in evs].count("stall") == 1 and sum(1 for e in evs if e[0] == "level") == 1, evs
evs = r.go(130, 90, raw="normal") + r.go(135, 90, raw="normal") + r.go(140, 90, raw="normal")
assert [e[0] for e in evs] == ["stall_end"], evs                   # refusals stopped: back to normal
s2 = F(); s2.go(0, 90)
limited(s2, 4, 120)
for m in (5, 10, 15, 20, 25): s2.go(m, 90, raw="normal")
assert not any("נמוכה כבר" in x for x in s2.push) and B._load(s2.runs).get("stalls") is None, s2.push   # under 10 min: no stall push
# a failed send is logged
logs = []
fl = F(); B.tick(T0, lambda t: 0, lambda t, b: None, [], log=logs.append, runs=fl.runs, raw="critical", pct_=10)
assert any("not sent" in l for l in logs), logs
print("ok #3023 refusals count as stall time")
