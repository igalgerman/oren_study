"""#891 no-progress alarm: fake clock, fake cache, fake owner push. Run: python3 tools/runner/test_progress_alarm.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
os.environ["OREN_TEST"] = "1"
import time
import progress_alarm as P
REAL_BEAT = str(P.BEAT)
P.BEAT = os.path.join(tempfile.mkdtemp(prefix="beat-"), "none.json")   # #6449: never the real manager beat file

T0 = 1_800_000_000; M = 60
ts = lambda t: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
def cache(prog=None, now=T0):
    c = {"ts": now, "prs": [], "closed": [], "open": [], "lanes": {}}
    if prog is not None: c["closed"] = [{"number": 1, "closedAt": ts(prog)}]
    return c
class Fake:
    def __init__(s): s.tg, s.hc, s.runs = [], [], tempfile.mkdtemp(prefix="pa-")
    def go(s, now, c, ready=3, busy=2, sig=None, ev=(), hour=12, frozen=False):
        return P.tick(now, c, ev, ready, busy, lambda: sig or {"beat_age_s": 10}, s.tg.append, s.hc.append, log=lambda m: None, runs=s.runs, hour=hour, frozen=frozen)
def at(f, mins, last_prog_min=0, **k):          # progress last happened at T0+last_prog_min
    now = T0 + mins * M
    return f.go(now, cache(T0 + last_prog_min * M, now), **k)

# 59 min quiet -> none; 61 -> one message (Hebrew, with the cause), also one hc send; no issue titles
f = Fake(); at(f, 0)
assert at(f, 59) is None and not f.tg
m = at(f, 61)
assert m and f.tg == [m] and f.hc == [m], (m, f.tg, f.hc)
assert "אין התקדמות 60 דקות: 3 משימות מוכנות, 2 פעילות. בדוק את המחשב." in m and "סיבה" in m, m
assert "NEEDS-ATTENTION: no progress" in P._load(f.runs)["text"]
# again within 3 h -> none; reminder at 6 h; again after the reminder within 6 h -> none
assert at(f, 61 + 170) is None and len(f.tg) == 1
r = at(f, 61 + 6 * 60)
assert r and r.startswith("תזכורת") and len(f.tg) == 2
assert P.count(f.runs, T0 + (61 + 361) * M) == 2   # the night report counts alarms + reminders
assert at(f, 61 + 7 * 60) is None
# the state survives a restart (same state dir, fresh calls)
assert at(f, 61 + 8 * 60) is None and len(f.tg) == 2
# recovery -> exactly one message, the alarm line is gone, no new alarm right after
rec = f.go(T0 + 600 * M, cache(T0 + 599 * M, T0 + 600 * M))
assert rec == "חזר לעבוד" and len(f.tg) == 3 and P._load(f.runs)["text"] == ""
assert f.go(T0 + 601 * M, cache(T0 + 599 * M, T0 + 601 * M)) is None

# a merge at 30 min resets the clock: nothing at 61, alarm only 60 min after the merge
f = Fake(); at(f, 0)
assert at(f, 61, last_prog_min=30) is None
assert at(f, 91, last_prog_min=30) is not None

# no startable issue -> never an alarm (nothing to do is not stuck)
f = Fake(); at(f, 0, ready=0); assert at(f, 300, ready=0) is None and not f.tg
# quiet hours skip
P.QUIET = "23-7"
f = Fake(); at(f, 0, hour=3); assert at(f, 120, hour=3) is None and not f.tg
assert at(f, 121, hour=12) is not None
P.QUIET = ""
assert P.quiet_now("23-7", 3) and P.quiet_now("23-7", 23) and not P.quiet_now("23-7", 12) and not P.quiet_now("", 3)
st = {"since": T0}
assert P.decide(T0 + 7200, 0, 2, st, 60, quiet=True)[0] == "no"
# a stale cache gives no verdict
f = Fake(); at(f, 0); assert f.go(T0 + 300 * M, cache(T0, T0 + 100 * M)) is None

# causes: governor STOP names the quota; stale beat -> watchdog; the rest in order
f = Fake(); at(f, 0)
at(f, 61, sig={"beat_age_s": 10, "stop": True}); assert P.CAUSES["quota"] in f.tg[0]
f = Fake(); at(f, 0)
at(f, 61, sig={"beat_age_s": 400, "stop": True}); assert P.CAUSES["watchdog"] in f.tg[0]
c = P.cause
ok = {"beat_age_s": 1}
assert c({}) == "watchdog" and c(ok) == "unknown"
assert c({**ok, "frozen": True}) == "frozen" and c({**ok, "control_bad": True, "main_red": True}) == "control"
assert c({**ok, "main_red": True, "lock_min": 30}) == "ci" and c({**ok, "lock_min": 30, "budget_pct": 5}) == "lock"
assert c({**ok, "lock_min": 20}) == "unknown" and c({**ok, "budget_pct": 19, "all_busy": True}) == "github"
assert c({**ok, "all_busy": True}) == "lanes"

# progress sources: merged / opened PR, PR commit, lane branch, closed issue, RESULT / VERDICT comment, start event
base = {"prs": [], "closed": [], "open": [], "lanes": {}}
assert P.last_progress(base) == 0
assert P.last_progress({**base, "prs": [{"mergedAt": ts(T0)}]}) == T0
assert P.last_progress({**base, "prs": [{"createdAt": ts(T0 + 5), "commits": [{"committedDate": ts(T0 + 9)}]}]}) == T0 + 9
assert P.last_progress({**base, "lanes": {"891": ts(T0 + 3)}}) == T0 + 3
assert P.last_progress({**base, "open": [{"comments": [{"body": "chat", "createdAt": ts(T0 + 50)}, {"body": "RESULT: DONE x", "createdAt": ts(T0 + 20)}]}]}) == T0 + 20
assert P.last_progress({**base, "prs": [{"comments": [{"body": "VERDICT: GREEN", "createdAt": ts(T0 + 7)}]}]}) == T0 + 7
assert P.last_progress(base, [{"event": "start", "ts": T0 + 11}, {"event": "merged", "ts": T0 + 99}]) == T0 + 11

# #1278: frozen runner = no alarm, no reminder; the quiet timer restarts at unfreeze; unfreeze = the switch back
f = Fake(); at(f, 0)
assert at(f, 61) and len(f.tg) == 1                      # an alarm is on before the freeze
n = len(f.tg)
for m_ in (70, 61 + 6 * 60 + 5, 1000):                   # frozen: nothing sent, not even the 6 h reminder
    assert f.go(T0 + m_ * M, cache(T0, T0 + m_ * M), frozen=True) is None
assert len(f.tg) == n and len(f.hc) == n and P._load(f.runs)["text"] == "", (f.tg, P._load(f.runs))
assert f.go(T0 + 1001 * M, cache(T0, T0 + 1001 * M)) is None and len(f.tg) == n   # right after unfreeze: no alarm
assert f.go(T0 + 1059 * M, cache(T0, T0 + 1059 * M)) is None
assert f.go(T0 + 1062 * M, cache(T0, T0 + 1062 * M)) and len(f.tg) == n + 1       # still quiet 60 min after unfreeze: alarms again
print("ok")
# #1491 a governor hold at 0 lanes is a known reason: the alarm names the rule and the expected resume time; 'unknown' only without any known reason
assert P.cause({"beat_age_s": 10, "gov_hold": {"rule": "night floor 0", "resume": "07:00"}}) == "hold" and P.cause({"beat_age_s": 10}) == "unknown"
f = Fake(); at(f, 0)
m = at(f, 61, sig={"beat_age_s": 10, "gov_hold": {"rule": "night floor 0 (over the week budget)", "resume": "07:00"}})
assert m and "night floor 0" in m and "07:00" in m and "לא ידוע" not in m, m
m2 = at(f, 61 + 6 * 60, sig={"beat_age_s": 10, "gov_hold": {"rule": "night floor 0", "resume": ""}})
assert m2.startswith("תזכורת") and "night floor 0" in m2 and "לא ידוע" not in m2, m2
f = Fake(); at(f, 0); assert "לא ידוע" in at(f, 61)                                             # no hold, no other cause: still unknown
print("ok #1491 hold reason")

# #1396: a run that waits for its tester is named by the alarm (not 'all lanes active'); the marker is .runs/<n>/tester_wait (its live pid)
assert P.cause({"beat_age_s": 10, "tester_wait": [1341], "all_busy": True}) == "tester" and P.cause({"beat_age_s": 10, "tester_wait": [], "all_busy": True}) == "lanes"
assert P.cause({"beat_age_s": 10, "tester_wait": [1341], "stop": True}) == "quota" and P.cause({"beat_age_s": 10, "tester_wait": [1341], "main_red": True}) == "ci"   # a known worse cause still wins
f = Fake(); at(f, 0)
m = at(f, 61, sig={"beat_age_s": 10, "tester_wait": [1341, 1002], "all_busy": True})
assert m and "#1341" in m and "#1002" in m and P.CAUSES["tester"] in m and "כל הנתיבים" not in m and "לא ידוע" not in m, m
m = P.message("remind", 60, 3, 2, "tester", tester=[7]); assert m.startswith("תזכורת") and "#7" in m, m
import tempfile, os as _os
_rd = tempfile.mkdtemp(prefix="tw-")
for n_, pid in ((7, _os.getpid()), (8, 2 ** 22 + 12345)):        # 7: a live run; 8: a dead pid (stale marker)
    _os.makedirs(f"{_rd}/{n_}"); open(f"{_rd}/{n_}/tester_wait", "w").write(str(pid))
_os.makedirs(f"{_rd}/9"); open(f"{_rd}/9/post_pass", "w").write(str(_os.getpid()))   # another marker is not a tester wait
assert P.waiting_testers(_rd) == [7] and P.waiting_testers(_rd + "/none") == []
assert "PA.waiting_testers(R.RUNS)" in open(_os.path.join(_os.path.dirname(P.__file__), "watchdog.py"), encoding="utf-8").read(), "the watchdog feeds the alarm's signals from the markers"
print("ok #1396 tester wait named by the no-progress alarm")

# #2571 the soft daily limit at 0 is a named cause, not 'unknown'
assert P.cause({"beat_age_s": 10, "auto_limit0": True}) == "limit0" and P.cause({"beat_age_s": 10}) == "unknown"
f = Fake(); at(f, 0); m = at(f, 61, sig={"beat_age_s": 10, "auto_limit0": True}); assert m and "לא ידוע" not in m and P.CAUSES["limit0"] in m, m
print("ok #2571 limit0 cause")
# the live wiring: governor.json auto.room 0 (day limit used up) -> the signal; room left -> no signal; no auto block -> none
assert P.auto_limit0({"auto": {"limit": 1.0, "room": 0.0}}) and P.auto_limit0({"auto": {"limit": 0.0, "room": 0.0}})
assert not P.auto_limit0({"auto": {"limit": 16.0, "room": 3.0}}) and not P.auto_limit0({}) and not P.auto_limit0(None)
import json, watchdog as W
(W.R.RUNS / "governor.json").write_text(json.dumps({"auto": {"limit": 1.0, "room": 0.0}}), encoding="utf-8")
W.R.hc_json = lambda *a, **k: {"state": "live"}; W.R.run = lambda *a, **k: (1, "")      # no hc / gh here
assert W.progress_signals({}, 1, 1)["auto_limit0"] is True
print("ok #2571 watchdog signal wiring")

# #3044: ready = the startable count of the watchdog lanes split, never held work
class FR:
    ready_issues = staticmethod(lambda iss: iss)
    lane_of = staticmethod(lambda labels: "core" if "core" in labels else "pack")
    _resume_file = staticmethod(lambda n, name: type("P", (), {"exists": lambda s: False})())
held = [{"number": n, "labels": ["no-automerge"]} for n in range(1, 10)]
_hp = [{"headRefName": f"lane/{n}", "state": "OPEN", "body": ""} for n in range(1, 10)]      # #4408: the label holds only with an open PR
assert P.startable_count(held, _hp, FR, 3, 0) == 0                      # 9 held for the owner merge-OK -> 0 ready
assert P.startable_count(held + [{"number": 20, "labels": ["pack"]}], _hp, FR, 3, 0) == 1   # one startable still counts
f = Fake(); at(f, 0)
assert at(f, 61, ready=P.startable_count(held, _hp, FR, 3, 0)) is None and not f.tg    # nothing startable: quiet
assert at(f, 62, ready=P.startable_count([{"number": 20, "labels": ["pack"]}], [], FR, 3, 0)), "one startable alarms"
print("ok #3044")

# #6449 standstill at 0 ready tasks reaches the phone. Fake beat file, fake clock, fake senders.
import json
from pathlib import Path
assert Path(REAL_BEAT) == Path.home() / "link" / "watch" / "beat.json"
class Still(Fake):
    def __init__(s, ok=True):
        super().__init__(); s.phone, s.ok = [], ok; s.beat = os.path.join(s.runs, "beat.json")
    def ring(s, m):
        s.phone.append(m); return 1 if s.ok else 0
    def put(s, now, age=1, standing=False, id="a", since=0, told=None):
        with open(s.beat, "w") as f: json.dump({"at": now - age * M, "standing": standing, "id": id, "since": now - since * M, "told_at": told}, f)
    def at(s, mins, prog=0, ready=0, work=True, hour=12, frozen=False, beat=None):
        now = T0 + mins * M
        if beat is None: 
            if os.path.exists(s.beat): os.remove(s.beat)     # manager silent: no file
        else: s.put(now, **beat)
        return P.tick(now, cache(T0 + prog * M, now), (), ready, 0, lambda: {"beat_age_s": 10}, s.tg.append, s.hc.append, log=lambda m: None, runs=s.runs,
                      hour=hour, frozen=frozen, ring=s.ring, open_work=work, beat_path=s.beat)
def still(**k):
    f = Still(**k); f.at(0); return f

# manager silent (no file) + factory standstill: one line, once; Hebrew, to phone and orchestrator, no reminders
f = still()
assert f.at(59) is None and not f.phone
m = f.at(61)
assert m and f.phone == [m] and f.hc == [m] and not f.tg and "אין אף משימה מוכנה" in m, (m, f.phone, f.hc, f.tg)
assert f.at(66) is None and f.at(61 + 13 * 60) is None and len(f.phone) == 1 and len(f.hc) == 1
assert P.count(f.runs, T0 + 70 * M) == 1
# silent = old 'at' (over 10 min) or unreadable; 10 min or younger is fresh
f = still(); assert f.at(61, beat={"age": 11}) and len(f.phone) == 1
f = still(); assert f.at(61, beat={"age": 9}) is None and not f.phone
f = still()
with open(f.beat, "w") as h: h.write("{broken")
assert P.tick(T0 + 61 * M, cache(T0, T0 + 61 * M), (), 0, 0, dict, f.tg.append, f.hc.append, log=lambda m: None, runs=f.runs, ring=f.ring, open_work=True, beat_path=f.beat)
# the stop ends with progress or a ready task: the next standstill is told again
f = still(); assert f.at(61)
assert f.at(70, prog=69) is None and f.at(100, prog=69) is None and f.at(130, prog=69) and len(f.phone) == 2
f = still(); assert f.at(61)
f.at(66, ready=1)                                            # (here the ready > 0 alarm has its own say)
assert f.at(71) and len(f.phone) == 2

# fresh beat, standing, not told, 30 min old: one line per beat id (factory progress may be recent)
f = still()
assert f.at(40, prog=39, beat={"standing": True, "since": 29}) is None and not f.phone
m = f.at(41, prog=39, beat={"standing": True, "since": 30})
assert m and f.phone == [m] and f.hc == [m] and "המנהל" in m, m
assert f.at(46, prog=39, beat={"standing": True, "since": 35}) is None
assert f.at(50, prog=49, beat={"standing": True, "since": 39}) is None       # progress came back, same id: not again
assert f.at(55, prog=49, beat={"standing": True, "since": 30, "id": "b"}) and len(f.phone) == 2

# nothing is sent
for why, k in {"standing false": {"beat": {"standing": False, "since": 90}}, "told_at set": {"beat": {"standing": True, "since": 90, "told": T0}},
               "since under 30": {"beat": {"standing": True, "since": 29}}, "ready task (silent)": {"ready": 1}, "ready task (standing)": {"ready": 1, "beat": {"standing": True, "since": 90}},
               "no open work (silent)": {"work": False}, "no open work (standing)": {"work": False, "beat": {"standing": True, "since": 90}},
               "frozen (silent)": {"frozen": True}, "frozen (standing)": {"frozen": True, "beat": {"standing": True, "since": 90}}}.items():
    f = still()
    if "ready task" in why: k = {**k, "prog": 60}       # recent progress: the ready > 0 alarm (its own path) stays out of the way
    assert f.at(61, **k) is None and not f.phone and not f.hc, (why, f.phone)

# one stop, one line: silent -> back standing, standing -> silent, watchdog restart, freeze
f = still(); assert f.at(61)
assert f.at(95, beat={"standing": True, "since": 90}) is None and f.at(200) is None and len(f.phone) == 1
f = still(); assert f.at(41, beat={"standing": True, "since": 35})
assert f.at(90) is None and f.at(120, beat={"standing": True, "since": 100, "id": "b"}) is None and len(f.phone) == 1
import importlib
beat_fake = P.BEAT; P = importlib.reload(P); P.BEAT = beat_fake     # a restart: only the state file is left
assert f.at(130) is None and len(f.phone) == 1
assert f.at(140, frozen=True) is None and f.at(260) is None and len(f.phone) == 1

# rings in quiet hours; a send that returns 0 is not marked sent and is tried again
P.QUIET = "23-7"
f = still(); assert f.at(61, hour=3) and len(f.phone) == 1
P.QUIET = ""
for k in ({}, {"beat": {"standing": True, "since": 61}}):
    f = still(ok=False)
    assert f.at(61, **k) is None and f.at(66, **k) is None and len(f.phone) == 2 and not f.hc
    assert f.phone[0] == f.phone[1], "the retried text is the same (the phone push path de-duplicates by it)"
    f.ok = True
    assert f.at(71, **k) and f.hc == [f.phone[-1]] and f.at(76, **k) is None and len(f.phone) == 3

# open work: a task not labelled later
assert P.open_work([{"labels": ["blocked"], "title": "x"}])
assert not P.open_work([{"labels": ["later"]}, {"labels": ["not-a-task"]}, {"labels": ["standing"]}]) and not P.open_work([])
# the watchdog step feeds it: the open-work rule and the ringing push
src = open(os.path.join(os.path.dirname(P.__file__), "watchdog.py"), encoding="utf-8").read()
assert "ring=owner_push.ring, open_work=PA.open_work(issues)" in src
print("ok #6449 standstill at 0 ready")
