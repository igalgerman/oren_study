"""#4345 part 3C: the event triggers (design 7, as changed by D3). Each trigger fires once on a replayed December case, not again inside its cooldown; the ignore list holds.
Run: python3 tools/runner/test_groom_events.py. No gh, no model (OREN_TEST)."""
import json, os, sys, tempfile
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import groom as G, groom_events as GE, groom_fake as K
from groom_fake import NOW, issue, FakeGH

fails = []
def check(name, ok, extra=""):
    if not ok: fails.append(name + (": " + str(extra)[:300] if extra else ""))

K.flags(groom="on")

def replay(frames, st=None, frac=0.0):
    """frames: [(t, sig)] in time order. -> (fired per frame, all queued, last state)."""
    st = st or {}; out, q = [], {}
    for t, sig in frames:
        queued, fired, pauses, st = GE.scan(sig, st, t, frac)
        out.append(fired); q.update(queued)
    return out, q, st

def count(out, trig): return sum(1 for fr in out for t, _ in fr if t == trig)

# The December cases, replayed as signal frames every 5 minutes (the watchdog's pace).
T = NOW
steps = lambda n, f: [(T + k * 300, f(T + k * 300)) for k in range(n)]

# flags: a skeptic FLAG waits 10 min (Dec: 4291 sat flagged for an hour)
out, q, st = replay(steps(12, lambda t: {"flags": [{"issue": 4291, "ts": T}]}))
check("flags: fires once after 10 min", count(out, "flags") == 1 and out[2] and q == {4291: "flags"}, out)
out, q, _ = replay(steps(2, lambda t: {"flags": [{"issue": n, "ts": t} for n in (1, 2, 3, 4)]}))
check("flags: 4 flagged fire at once", out[0] == [("flags", "flags")] and count(out, "flags") == 1)

# burst: 15 new issues in 30 min (Dec 9: the observer's 17 filings), cooldown 60 min
burst = lambda t: {"new": [{"issue": 5000 + k, "ts": T + k * 60, "title": f"thing {k}", "creator": f"c{k}"} for k in range(17) if T + k * 60 <= t]}
out, q, st = replay(steps(12, burst))
check("burst: fires once on the 15th issue", count(out, "burst") == 1 and len(q) >= 15, (count(out, "burst"), len(q)))
burst_at = lambda b: {"new": [{"issue": 5100 + k, "ts": b + k * 60, "title": f"other {k}", "creator": f"d{k}"} for k in range(16)]}
o3, _, _ = replay([(T + 1200, {"new": []}), (T + 1800, burst_at(T + 800))], st)
check("burst: inside the 60 min cooldown it does not fire again, even after going false", count(o3, "burst") == 0, o3)
o2, _, _ = replay([(T + 4800, {"new": []}), (T + 6000, burst_at(T + 5000))], st)
check("burst: after it went false and 60 min passed it may fire again", count(o2, "burst") == 1, o2)

# spam: one creator files 5 in 60 min (Dec: the follow-up creator), or 3 near-same titles in 10 min; the pause starts
spam = lambda t: {"new": [{"issue": 6000 + k, "ts": T + k * 600, "title": f"Follow-up {k * 37} on lanes", "creator": "followup"} for k in range(6) if T + k * 600 <= t]}
out, q, st = replay(steps(14, spam))
check("spam: fires once for the creator", count(out, "spam") == 1 and st["pauses"].get("followup") == T + 2400 + GE.PAUSE_S, (out, st.get("pauses")))
near = lambda t: {"new": [{"issue": 6100 + k, "ts": T + k * 60, "title": "Fix the lane panel count", "creator": "observer"} for k in range(3)]}
out, _, st = replay(steps(3, near))
check("spam: 3 near-same titles in 10 min", count(out, "spam") == 1 and "observer" in st["pauses"])
out, _, _ = replay([(T, {"new": [{"issue": 6200 + k, "ts": T, "title": "Same thing", "creator": "owner"} for k in range(6)]})])
check("spam: the owner is never paused", count(out, "spam") == 0)

# the creator pause: file.py files the issue but not ready, at most 6 h by the clock; never the owner, P0 or an owner order
runs = Path(tempfile.mkdtemp(prefix="groom-runs-")); GE.save(runs, {"pauses": {"followup": T + GE.PAUSE_S}})
check("pause: the creator's next issue is not ready", GE.creator_paused("followup", T + 60, runs))
check("pause: ends by the clock after 6 h", not GE.creator_paused("followup", T + GE.PAUSE_S + 1, runs))
check("pause: never a P0", not GE.creator_paused("followup", T + 60, runs, labels=("P0",)))
check("pause: never an owner order", not GE.creator_paused("followup", T + 60, runs, labels=("owner-order",)))
check("pause: never the owner", not GE.creator_paused("owner", T + 60, runs))
K.flags(groom="off")
check("pause: mode off pauses nothing", not GE.creator_paused("followup", T + 60, runs))
K.flags(groom="shadow")
check("pause: shadow pauses nothing (nothing applied)", not GE.creator_paused("followup", T + 60, runs))
K.flags(groom="on")
fp = (HERE.parent / "file.py").read_text(encoding="utf-8")
check("file.py asks for the pause before marking ready", "creator_paused" in fp and "ready-for-agent" in fp[fp.index("creator_paused") - 400:fp.index("creator_paused") + 400])

# alarm: the same rule opens 3 times in 6 h (Dec: STALE-PR-FILES x3), once per rule per 24 h; an issue reopened a 2nd time
al = lambda t: {"alarms": [{"rule": "STALE-PR-FILES", "ts": T + k * 3600, "issue": 4100 + k} for k in range(3) if T + k * 3600 <= t]}
out, q, st = replay([(T + k * 1800, al(T + k * 1800)) for k in range(16)])
check("alarm: fires once when the 3rd opening comes", count(out, "alarm") == 1 and set(q) == {4100, 4101, 4102}, (out, q))
again = {"alarms": [{"rule": "STALE-PR-FILES", "ts": T + 13 * 3600 - k, "issue": 1} for k in range(3)]}
o2, _, _ = replay([(T + 12 * 3600, {"alarms": []}), (T + 13 * 3600, again)], st)
check("alarm: not again within 24 h", count(o2, "alarm") == 0, o2)
o4, _, _ = replay([(T + 12 * 3600, {"alarms": []}), (T + 27 * 3600, {"alarms": [{"rule": "STALE-PR-FILES", "ts": T + 27 * 3600 - k, "issue": 1} for k in range(3)]})], st)
check("alarm: again after 24 h", count(o4, "alarm") == 1, o4)
for ign in ("usage-pace", "PR-IDLE", "deploy-failed", "groom-idle", "governor-week"):
    out, _, _ = replay([(T, {"alarms": [{"rule": ign, "ts": T - k, "issue": 1} for k in range(5)]})])
    check(f"ignore list: {ign} never fires", count(out, "alarm") == 0)
out, q, _ = replay([(T, {"reopens": [{"issue": 77, "count": 1}]}), (T + 300, {"reopens": [{"issue": 77, "count": 2}]}), (T + 600, {"reopens": [{"issue": 77, "count": 2}]})])
check("alarm: an issue reopened a second time fires once", count(out, "alarm") == 1 and 77 in q)

# red: a second red-main streak in 24 h fires; a first red main is ignored
out, _, _ = replay([(T, {"red": [{"ts": T, "check": "main", "issue": 1}]})])
check("red: a first red main is ignored", count(out, "red") == 0)
out, q, st = replay([(T, {"red": [{"ts": T, "check": "main", "issue": 1}]}), (T + 7200, {"red": [{"ts": T, "check": "main", "issue": 1}, {"ts": T + 7200, "check": "main", "issue": 2}]}),
                     (T + 7500, {"red": [{"ts": T, "check": "main", "issue": 1}, {"ts": T + 7200, "check": "main", "issue": 2}]})])
check("red: the second streak in 24 h fires once", count(out, "red") == 1 and set(q) == {1, 2}, out)

# blocked over 2 h (not owner-waiting, not at the run cap), fix2, needs-update: once per task, ever
b = lambda t: {"blocked": [{"issue": 88, "since": T - 7300}, {"issue": 89, "since": T - 7300, "owner_wait": True}, {"issue": 90, "since": T - 7300, "run_cap": True}, {"issue": 91, "since": T - 100}]}
out, q, st = replay(steps(4, b) + [(T + 5000, {}), (T + 9 * 86400, {"blocked": [{"issue": 88, "since": T}]})])
check("blocked: fires once per task, ever; owner-waiting, run-cap and under 2 h are ignored", count(out, "blocked") == 1 and set(q) == {88}, (out, q))
out, q, _ = replay([(T, {"fix2": [{"issue": 70}, {"issue": 71, "run_cap": True}]}), (T + 300, {}), (T + 600, {"fix2": [{"issue": 70}]})])
check("fix2: once per task; a task at the run cap is ignored", count(out, "fix2") == 1 and set(q) == {70})
out, q, _ = replay([(T, {"needs_update": [{"issue": 60}]}), (T + 300, {"needs_update": [{"issue": 60}]})])
check("needs-update: once per task", count(out, "needs-update") == 1 and set(q) == {60})

# cap: 30 machine issues in 24 h or 130 in all; scope = the top 3 creators' issues; once per 24 h
out, q, st = replay([(T, {"cap": {"machine": 31, "all": 40, "top_issues": [1, 2, 3]}}), (T + 300, {}), (T + 3600, {"cap": {"machine": 33, "all": 45, "top_issues": [1, 2, 3, 4]}})])
check("cap: fires once in 24 h with the top creators' issues", count(out, "cap") == 1 and set(q) == {1, 2, 3}, out)
out, _, _ = replay([(T, {"cap": {"machine": 10, "all": 131, "top_issues": [5]}})])
check("cap: all new over 130 fires", count(out, "cap") == 1)

# at 80 percent of the daily ceiling only stuck (blocked, fix2) and spam queue
mixed = {"flags": [{"issue": 1, "ts": T - 900}], "fix2": [{"issue": 2}], "new": [{"issue": 10 + k, "ts": T - k, "title": f"t{k}", "creator": "x"} for k in range(5)]}
out, q, _ = replay([(T, mixed)], frac=0.85)
check("80 percent: only stuck and spam", {t for fr in out for t, _ in fr} == {"fix2", "spam"} and 1 not in q, out)

# a switched-off trigger never fires
K.flags(**{"trigger-blocked": "off"})
out, _, _ = replay([(T, b(T))])
check("a trigger switched off never fires", count(out, "blocked") == 0)
K.flags(**{"trigger-blocked": "on"})

# the real signals, through the watchdog tick: a trigger only QUEUES for the night (D3); the night run judges the queue; 26 h unjudged = one alarm
gh = FakeGH([issue(88), issue(89)]); runs = K.setup(G, gh, world={"flow": {"blocked_over_2h": [88], "two_fix_verdicts": [89]}, "runs": {"88": {"last_ts": T - 9000}}})
K.ALARMS.clear()
fired = GE.tick(T, runs)
gst = G._read(Path(runs) / G.STATE, {})
check("tick: the world map's blocked and fix2 queue for the night", {t for t, _ in fired} == {"blocked", "fix2"} and set(gst.get("queue") or {}) == {"88", "89"}, (fired, gst))
check("tick: no GitHub call and no model", not gh.calls)
GE.tick(T + 300, runs)
check("tick: no second firing", len((GE.load(runs).get("fired_log") or [])) == 2)
ctx = G.world(T); ctx["fp_of"] = lambda n: ctx["fp"](ctx["issues"][n])
gst["judged"] = {"88": ctx["fp_of"](88), "89": ctx["fp_of"](89)}
check("the night run judges a queued task even when it did not change", G.scope_for("nightly", ctx, gst) == [88, 89])
GE.tick(T + 27 * 3600, runs); GE.tick(T + 28 * 3600, runs)
check("a queued task not judged within 26 h raises ONE alarm", sum(s == "groom-queue" for s, _ in K.ALARMS) == 1, K.ALARMS)
# alarm openings and reopens from the real files
r2 = K.setup(G, FakeGH([issue(5)]), world={})
G._write(Path(r2) / "alerts.json", {"counts": {"STALE-PR-FILES": 1}}); GE.tick(T, r2)
G._write(Path(r2) / "alerts.json", {"counts": {"STALE-PR-FILES": 4}}); f = GE.tick(T + 300, r2)
check("signals: three openings of one rule in alerts.json fire the alarm trigger", ("alarm", "rule:STALE-PR-FILES") in f, f)
check("tick never raises on a broken input", GE.tick("x", "/nonexistent/\0") == [])

if fails: print("FAIL:\n  " + "\n  ".join(fails)); sys.exit(1)
print("ok test_groom_events")
