# #3373: ONE "why no worker" function (kinds A-E or working) and ONE idle alarm. python3 tools/runner/test_idle_kind.py
import os; os.environ["OREN_TEST"] = "1"
import idle_kind as K

# ---- one test per kind: the kind, a plain sentence, the until-time when known
w = K.classify(2, 3, 4)
assert w["kind"] == "working" and w["code"] == "working", w

a = K.classify(0, 3, 4, blocker="PR-WAIT: #7 (saved 1 min ago)")                  # A: lanes allowed, startable work, nothing running
assert a["kind"] == "A" and a["code"] == "no start" and "3 lane(s) allowed" in a["reason"] and "4 startable" in a["reason"] and "PR-WAIT: #7" in a["reason"], a
assert "governor" not in a["reason"].lower(), "kind A never blames the governor (the governor allowed lanes)"
a2 = K.classify(0, 3, 4)                                                          # no refusal recorded: still a sentence, still not the governor
assert a2["kind"] == "A" and "no refusal recorded" in a2["reason"] and "governor" not in a2["reason"].lower(), a2

b = K.classify(0, 0, 4, gov_why="week budget used", until=1_800_000_900)           # B: the governor allowed 0 lanes
assert b["kind"] == "B" and b["code"] == "governor" and "week budget used" in b["reason"] and b["until"] == 1_800_000_900, b
assert K.classify(0, 0, 4)["until"] is None, "no until-time unless known"

c = K.classify(0, 3, 0)                                                           # C: nothing startable
assert c["kind"] == "C" and c["code"] == "none ready" and "no ready work" in c["reason"], c
c2 = K.classify(0, 3, 0, owner_wait=4)
assert c2["kind"] == "C" and "4" in c2["reason"] and "owner" in c2["reason"], c2

d = K.classify(0, 3, 4, silent_s=15 * 60)                                         # D: the whole PC side silent
assert d["kind"] == "D" and d["code"] == "pc silent" and "15 min" in d["reason"], d

e = K.classify(0, 3, 4, paused="cloud start refused for #9", until=1_800_000_300)  # E: one refused cloud start pauses the cloud starts
assert e["kind"] == "E" and e["code"] == "paused" and "#9" in e["reason"] and e["until"] == 1_800_000_300, e
assert K.classify(0, 0, 4, paused="p")["kind"] == "E", "E before B (the scoreboard order)"
assert K.classify(0, 3, 0, paused="p")["kind"] == "C", "nothing startable beats a pause"

u = K.classify(None, 3, 4)                                                        # unreadable count is unknown, never 0 workers
assert u["kind"] == "unknown" and u["code"] == "unknown", u

# ---- the sample word (what the journal records): never the catch-all for a zero-worker case
for args in ((0, 3, 4), (0, 0, 4), (0, 3, 0), (0, 3, 4, "", "p"), (0, 3, 4, "", "", 900)):
    r = K.classify(*args[:3], blocker=args[3] if len(args) > 3 else "", paused=args[4] if len(args) > 4 else "", silent_s=args[5] if len(args) > 5 else 0)
    assert r["reason"] and r["code"] and len(r["code"]) <= 20, r

# ---- ONE idle alarm: only kind A (work startable, nobody working) for 10 min, once per episode
st = {}
T = 1_800_000_000
assert K.check(st, 0, 3, 4, T) is None                                             # just started
assert K.check(st, 0, 3, 4, T + 9 * 60) is None
m = K.check(st, 0, 3, 4, T + 10 * 60, why="PR-WAIT: #7")
assert m and "10 min" in m and "PR-WAIT: #7" in m and "0 running" in m, m
assert K.check(st, 0, 3, 4, T + 30 * 60) is None                                   # one per episode
st = {}; K.check(st, 0, 3, 4, T)
assert K.check(st, 0, 3, 4, T + 20 * 60, last_start=T + 19 * 60) is None          # #3273: a start in the last 6 min keeps it quiet
st = {}; K.check(st, 1, 3, 4, T); m = K.check(st, 1, 3, 4, T + 11 * 60); assert m, "fewer running than allowed with startable work = the same alarm (#2438)"
st = {}; K.check(st, 0, 3, 4, T); assert K.check(st, 3, 3, 4, T + 20 * 60) is None and st == {}, "lanes full: episode reset"
# owner-waiting items never raise it (#3022): nothing startable = kind C = no alarm, however long
st = {}; K.check(st, 0, 3, 0, T); assert K.check(st, 0, 3, 0, T + 60 * 60) is None and st == {}
# B (governor allowed 0) and E (paused) are not this alarm: the day limit / pause have their own owner and text
st = {}; K.check(st, 0, 0, 4, T); assert K.check(st, 0, 0, 4, T + 60 * 60) is None
m = K.check({}, 0, 3, 4, T, minutes=0, blocking=12); assert m and "blocking issue #12" in m, m
print("ok #3373 idle_kind")
