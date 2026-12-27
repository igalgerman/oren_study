"""#844 watchdog alerts: dedupe with a count, routing orchestrator -> tell, down/frozen -> owner push (+ inspector), night line.
Run: python3 tools/runner/test_alerts.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
os.environ["OREN_TEST"] = "1"
from pathlib import Path
import time; os.environ["TZ"] = "UTC"; time.tzset()   # #2885: the usage alarms count per local day
import alerts as A

T0 = 1_800_000_000; M = 60
P = Path(tempfile.mkdtemp()) / "alerts.json"

class Fake:
    def __init__(s, tell_rc=0): s.told, s.ins, s.tg, s.tell_rc = [], [], [], tell_rc
    def tell(s, t): s.told.append(t); return s.tell_rc
    def inspector(s, t): s.ins.append(t); return 0
    def push(s, t, silent=False): s.tg.append((t, silent)); return 1
def go(f, rule, subj, now, orch="live", health=None, ins="live", info=False, text="STUCK run-3 blah"):
    return A.raise_alarm(rule, subj, text, info, now=now, path=P, orch_state=orch, health=health or {}, tell=f.tell,
                         inspector=f.inspector, push=f.push, inspector_state=ins)

# 10 identical STUCK in 1 hour -> 1 tell; a different subject has its own message
f = Fake()
for k in range(10): go(f, "STUCK", "run-3", T0 + k * 6 * M)
assert len(f.told) == 1 and f.tg == [], (f.told, f.tg)
go(f, "STUCK", "run-4", T0 + 61 * M); assert len(f.told) == 2
# after 180 min the next one carries the count and the time of the first held-back one
go(f, "STUCK", "run-3", T0 + 181 * M)
assert len(f.told) == 2, f.told       # #3255: same key, same cause: no new turn before the hold (24 h)
go(f, "STUCK", "run-3", T0 + 25 * 60 * M)
assert len(f.told) == 3 and " x11 since " in f.told[-1], f.told[-1]
go(f, "STUCK", "run-3", T0 + 60 * 60 * M); assert f.told[-1].endswith("blah"), f.told[-1]       # one repeat only: no count

# orchestrator down -> exactly 1 owner push (Hebrew, rule + subject only), the inspector too, nothing else; repeats suppressed
f = Fake()
for k in range(5): go(f, "STUCK", "run-9", T0 + k * M, orch="gone", text="STUCK Secret issue title here")
assert f.told == [] and len(f.tg) == 1 and len(f.ins) == 1, (f.told, f.tg, f.ins)
t, silent = f.tg[0]
assert "התראה" in t and "STUCK" in t and "run-9" in t and "Secret" not in t and silent is False, t
# info level -> silent
f = Fake(); go(f, "PLAN-CHANGED", "", T0, orch="gone", info=True); assert f.tg[0][1] is True
# owner push carries the count on the next window
f = Fake()
for k in range(4): go(f, "IDLE", "lanes", T0 + k * 100 * M, orch="gone", ins="gone")
assert len(f.tg) == 2 and "×" in f.tg[1][0] and f.ins == [], f.tg
# the alarm stays in NEEDS-ATTENTION while its window is open, then goes
assert A.attention(T0 + 200 * M, P) == ["IDLE lanes"] and A.lines(T0 + 200 * M, P)[0].startswith("NEEDS-ATTENTION")
assert A.attention(T0 + 400 * M + 181 * M, P) == []

# orchestrator state 'frozen' in the health file -> 1 owner push, 0 tell (also error, approval; both shapes of the file)
for h in ({"orchestrator": "frozen"}, {"orchestrator": {"state": "error"}}, {"orchestrator": {"state": "approval"}}):
    f = Fake(); go(f, "STUCK", "x" + str(len(str(h))), T0, health=h); assert f.told == [] and len(f.tg) == 1, (h, f.told, f.tg)
f = Fake(); go(f, "STUCK", "ok", T0, health={"orchestrator": {"state": "ok"}}); assert len(f.told) == 1 and f.tg == []

# #3933: WAITS-NO-CARD is a board gap for the agents: with the orchestrator out of reach it is copied to the inspector, never pushed to the owner's phone
f = Fake(); go(f, "WAITS-NO-CARD", "board", T0, orch="gone", ins="live", text="WAITS-NO-CARD (board): 1 issue(s)"); assert f.tg == [] and len(f.ins) == 1, (f.tg, f.ins)

# orchestrator and inspector both down -> 1 owner push, no tell, no inspector send
f = Fake(); go(f, "STUCK", "both", T0, orch="gone", ins="gone"); assert f.told == [] and f.ins == [] and len(f.tg) == 1
# live but `hc send` fails (rc != 0) -> not reachable: owner push
f = Fake(tell_rc=1); assert go(f, "STUCK", "rc", T0) == "fallback" and len(f.tg) == 1

# subject sanitising: no spaces / titles leak into owner push
assert A.clean("run 12: Hello World!") == "run-12:-Hello-World"[:30].replace("!", "") and " " not in A.clean("a b")

# night line: one count per rule, reset after
line = A.night_line(P)
assert line.startswith("ALARMS") and "STUCK" in line and "IDLE 4" in line, line
assert A.night_line(P) == "ALARMS (since last report, opened/sent): none"

# usage alarms move onto the same function (rules unchanged: still once per rule per 3 h in due())
import usage_alarms as U
seen = []
gv = {"week_pct": 50.0, "week_reset": T0 + 50 * 3600, "need": 0.5, "n_hi": 1, "lanes": 4, "b": 0.2, "b0": 0.1, "mode": "week-only"}
(Path(os.environ["RUNNER_RUNS"]) / "governor.json").write_text(__import__("json").dumps(gv))
U.tick(tell=lambda t: seen.append(("tell", t)), now=T0, hist=[], busy=4, send=lambda t: seen.append(("tg", t)),
       alarm=lambda r, s, t, info=False: seen.append((r, t)))
assert seen == [], seen      # #3311: a usage warning goes to the governor (gov_route), not to an alarm or the owner; test_gov_route.py covers the follow-up alarm
# ---- the watchdog wiring (reviewer #945): W.alarm, sync_tick, WAITING ----
import time, watchdog as W, mainsync
A.state_of = lambda n: "live"; A.R.RUNS = Path(tempfile.mkdtemp(prefix="runs-w-"))
told = []; W.tell = W._send_orch = lambda t: (told.append(t), 0)[1]; W.log = lambda m: None
W.R.CFG["alarm_digest_h"] = 0       # #1334: these wiring checks cover the routing itself; the digest has its own checks at the end (0 = each alarm at once)
# sync_tick: the SYNC alarm reaches the orchestrator (no NameError from a shadowed `alarm`)
W._sync.update(last=0.0, msg=""); W.R.sync_main = lambda info=None: ""
mainsync.deliver_tick = lambda log: None
mainsync.after_sync = lambda info, now, say, log: say("MAINSYNC behind 12 min")
W.sync_tick(); assert told == ["MAINSYNC behind 12 min"], told
# WAITING: two DIFFERENT questions from one window both arrive; the same screen again does not
told.clear(); W.OQ.post = lambda *a, **k: ""; W.pin = lambda t, on: None
scr = {"v": "x\n● QUESTION: first?\n"}; W.screen_text = lambda n: scr["v"]; W.told.clear()
ts = [{"name": "issue-5", "status": "idle", "state": "live"}]
W.check_windows(ts); W.check_windows(ts); assert len(told) == 1, told
scr["v"] = "x\n● QUESTION: second?\n"; W.check_windows(ts); assert len(told) == 2 and "second?" in told[1], told
print("test_alerts: ok")
# IDLE ALARM and the #225 nudge go through alerts: identical ones merge, and the route follows presence (#844)
told.clear(); W.R.CFG["alert_repeat_minutes"] = 180
W._alarm.update(last=0.0, sent={}); W.alarms_once = lambda now: ["PR #31 quiet"]; W.load_finish_state = lambda: {}
W.pick_alarms = lambda al, sent, fin, f, now: (al, sent, fin); W.save_finish_state = lambda f: None
W.nightly_ci_tick = lambda now=None: None   # #2453: no GitHub read in this test (test_nightly_ci_watch.py)
W.alarm_tick(); assert len(told) == 1 and told[0].startswith("IDLE ALARM"), told
W._alarm["last"] = 0.0; W.alarm_tick(); assert len(told) == 1, told                  # identical IDLE ALARM merged
n = W.alarm("WAITING-REVIEW", "prs-7", "WATCHDOG (#225): you are idle while PRs wait for review: #7"); assert n == "told"
n = W.alarm("WAITING-REVIEW", "prs-7", "WATCHDOG (#225): you are idle while PRs wait for review: #7"); assert n == "suppressed"
assert len(told) == 2, told
# orchestrator not reachable -> Hebrew owner push instead of tell
tg = []; A._push = lambda t, silent=False: tg.append(t); A.state_of = lambda n: "gone"; told.clear()
W.alarm("WAITING-REVIEW", "prs-8", "WATCHDOG (#225): idle while PRs wait: #8"); assert told == [] and len(tg) == 1 and "WAITING-REVIEW" in tg[0], (told, tg)
# #1216: an alarm text with no urgent keyword goes at once (never into the notes batch), and a failed send reaches the inspector fallback
import notes as NT
assert not NT.urgent("WATCHDOG: could not start inspector (rc 1)")
batched = []; W.tell = lambda t: batched.append(t) or 0
told.clear(); A.state_of = lambda n: "live"
W.alarm("CONTROL-START-FAILED", "inspector", "WATCHDOG: could not start inspector (rc 1)")
assert told == ["WATCHDOG: could not start inspector (rc 1)"] and batched == [], (told, batched)
W._send_orch = lambda t: 1; insp = []
A.raise_alarm("X", "y", "WATCHDOG: could not start z", now=time.time() + 99999, path=Path(tempfile.mkdtemp()) / "a.json", orch_state="live", health={}, tell=lambda t: W._send_orch(t), inspector=lambda t: insp.append(t) or 0, inspector_state="live")
assert insp, "failed alarm send must fall back to the inspector"
print("test_alerts: ok (idle + #225 routing)")

# #1067: IDLE and PASS-LOCK alarms go to the console as a notice (not owner push); no console -> the phone push line to an idle inbox/orchestrator session
for rule in ("USAGE-IDLE", "PASS-LOCK"):
    notices, pushes, tg = [], [], []
    A.state_of = lambda n: "gone"
    A._push = lambda t, silent=False: tg.append(t)
    A.raise_alarm(rule, "", "stuck", now=T0 + 9000, path=P, orch_state="gone", health={}, tell=lambda t: 0, inspector=lambda t: 0, inspector_state="gone",
                  push=lambda t, silent=False: tg.append(t), console=lambda t: notices.append(t) or True, phone=lambda t: pushes.append(t))
    assert len(notices) == 1 and tg == [] and pushes == [], (rule, notices, tg, pushes)
    A.raise_alarm(rule, "x", "stuck", now=T0 + 9000, path=P, orch_state="live", health={}, tell=lambda t: 0, push=lambda t, silent=False: tg.append(t),
                  console=lambda t: False, phone=lambda t: pushes.append(t))               # console not set up / failed -> phone push, still no owner push
    assert tg == [] and len(pushes) == 1 and "stuck" in pushes[0], (tg, pushes)
notices, pushes, told = [], [], []   # #2272: MERGE-GAP is told at once (not digested) and gives a notice / push
A.state_of = lambda n: "live"
r = A.raise_alarm("MERGE-GAP", "pr-7", "WATCHDOG: PR #7 ready 30+ min", now=T0 + 9000, path=P, orch_state="live", health={}, tell=lambda t: told.append(t) or 0,
                  push=lambda t, silent=False: 0, console=lambda t: notices.append(t) or True, phone=lambda t: pushes.append(t))
assert r == "notice" and len(told) == 1 and len(notices) == 1, (r, told, notices)
f = Fake(); go(f, "STUCK", "run-77", T0 + 99999, orch="gone"); assert len(f.tg) == 1       # other rules keep the old route
print("test_alerts: ok (#1067 console notice)")

# #1334 alarm digest: non-urgent alarms to a reachable orchestrator are collected and sent as ONE message per alarm_digest_h (3 h)
P2 = Path(tempfile.mkdtemp()) / "alerts.json"
def gd(f, rule, subj, now, text, digest_h=3, orch="live"):
    return A.raise_alarm(rule, subj, text, now=now, path=P2, orch_state=orch, health={}, tell=f.tell, inspector=f.inspector,
                         push=f.push, inspector_state="live", digest_h=digest_h)
f = Fake()
assert gd(f, "WAITING-FIX", "pr-1", T0, "WATCHDOG: green PR #1 had no review") == "digested"
assert gd(f, "SYNC", "", T0 + 20 * M, "SYNC: main behind") == "digested"
notices = []
assert A.raise_alarm("USAGE-IDLE", "", "ALARM (usage): IDLE: 2 of 4 lanes busy", now=T0 + 30 * M, path=P2, orch_state="live", health={}, tell=f.tell,
                     inspector=f.inspector, push=f.push, inspector_state="live", digest_h=3, console=lambda t: notices.append(t) or True) == "notice"
assert len(notices) == 1                                                                 # the real USAGE-IDLE rule: console notice at once ...
assert f.told == [] and f.tg == [], f.told                                               # ... but the orchestrator is not told at once (its copy is in the digest)
# instant: P0, main red, owner answers/questions, stuck runs, a waiting window
for rule, text in (("STUCK", "STUCK RUN (watchdog #248): run-3"), ("WAITING", "NEEDS YOU: #5 question"), ("X1", "P0 #7 waits for a lane"),
                   ("X2", "main is red: tests failing"), ("X3", "OWNER ANSWERED in 'Questions for the owner' (#5): yes"),
                   ("CONTROL-START-FAILED", "could not start inbox"), ("CANARY", "CANARY: step merge of the flow is broken: check it now")):
    assert gd(f, rule, "s", T0 + 40 * M, text) == "told", (rule, text)
assert len(f.told) == 7, f.told
# the digest goes out once per 3 h, as ONE message with every held alarm
assert A.flush_digest(f.tell, now=T0 + 100 * M, path=P2, digest_h=3) == 0 and len(f.told) == 7         # too early
assert A.flush_digest(f.tell, now=T0 + 181 * M, path=P2, digest_h=3) == 3 and len(f.told) == 8
d = f.told[-1]; assert "green PR #1" in d and "SYNC: main behind" in d and "IDLE: 2 of 4" in d and "ALARM DIGEST (3" in d, d
assert A.flush_digest(f.tell, now=T0 + 400 * M, path=P2, digest_h=3) == 0 and len(f.told) == 8         # empty: nothing sent
# a failed send keeps the alarms for the next flush
f = Fake(); gd(f, "SYNC", "k", T0 + 500 * M, "SYNC: later"); f.tell_rc = 1
assert A.flush_digest(f.tell, now=T0 + 700 * M, path=P2, digest_h=3) == 0
f.tell_rc = 0; assert A.flush_digest(f.tell, now=T0 + 701 * M, path=P2, digest_h=3) == 1 and "SYNC: later" in f.told[-1]
# off switch: alarm_digest_h = 0 -> every alarm goes at once, as before
f = Fake(); assert gd(f, "SYNC", "off", T0 + 900 * M, "SYNC: now", digest_h=0) == "told" and len(f.told) == 1
# orchestrator not reachable: the digest never hides it, the fallback route stays
f = Fake(); assert gd(f, "SYNC", "down", T0 + 950 * M, "SYNC: down", orch="gone") == "fallback" and len(f.tg) == 1
# the orchestrator's own usage alarm is dropped (the handoff/restart of #1087 does not need the message)
f = Fake(); assert gd(f, "USAGE-ENTITY", "orchestrator", T0 + 960 * M, "ALARM (usage): orchestrator 20% of the day") == "dropped"
assert gd(f, "USAGE-ENTITY", "inbox", T0 + 300 * M, "ALARM (usage): inbox 12% of the day") == "digested"   # #2885: same day as the first usage alarm (the IDLE notice) and f.told == []
# #1587: the OVERUSE alarm goes to the inspector only, never to the orchestrator (no digest either), still once per repeat window
f = Fake(); assert gd(f, "USAGE-OVERUSE", "", T0 + 970 * M, "ALARM (usage): OVERUSE: week projected 150%") == "inspector"
assert f.told == [] and f.tg == [] and len(f.ins) == 1 and "OVERUSE" in f.ins[0], (f.told, f.tg, f.ins)
assert gd(f, "USAGE-OVERUSE", "", T0 + 975 * M, "ALARM (usage): OVERUSE again") == "suppressed" and len(f.ins) == 1
assert A.flush_digest(f.tell, now=T0 + 2000 * M, path=P2, digest_h=3) == 1 and len(f.told) == 1 and "inbox 12% of the day" in f.told[0] and "OVERUSE" not in f.told[0], f.told   # the OVERUSE text never reaches the orchestrator digest
# #2709: a failing inspector send is logged, not swallowed
import io, contextlib
f = Fake(); err = io.StringIO()
with contextlib.redirect_stderr(err): r_ = A.raise_alarm("USAGE-OVERUSE", "", "ALARM (usage): OVERUSE: x", now=T0 + 3000 * M, path=P2, inspector=lambda t: 1, tell=f.tell, push=f.push)
assert r_ == "inspector" and "inspector send of USAGE-OVERUSE failed" in err.getvalue(), err.getvalue()
print("test_alerts: ok (#1334 alarm digest)")
# the watchdog wiring of the digest: W.alarm holds a non-urgent alarm, the tick step flush_digest sends them as one
W.R.CFG["alarm_digest_h"] = 3; A.state_of = lambda n: "live"; W._send_orch = lambda t: (told.append(t), 0)[1]; told.clear(); A.R.RUNS = Path(tempfile.mkdtemp(prefix="runs-d-"))
r1 = W.alarm("SYNC", "", "SYNC: behind 12 min"); assert r1 == "digested", r1
r2 = W.alarm("STUCK", "run-1", "STUCK RUN (watchdog #248): x"); assert r2 == "told", (r2, told)
assert told == ["STUCK RUN (watchdog #248): x"], told
assert A.flush_digest(W._send_orch, now=time.time() + 4 * 3600) == 1 and "SYNC: behind 12 min" in told[-1], told
print("test_alerts: ok (#1334 watchdog wiring)")
# #2748: idle alarms are keyed by kind; no-start / under-use stall rules are instant by name; a replay keeps every real stall and sends fewer messages
assert all(A.instant(r, "x") for r in ("STARVE", "LANES-COUNT", "IDLE-FREE")) and not A.instant("LANES-COUNT", "CLEARED lanes count: ok") and not A.instant("IDLE", "PR #3 quiet")
told.clear(); W.R.CFG["alarm_digest_h"] = 3; A.R.RUNS = Path(tempfile.mkdtemp(prefix="runs-k-")); W._send_orch = lambda t: (told.append(t), 0)[1]; A.state_of = lambda n: "live"
W._alarm.update(last=0.0, sent={}); W.pick_alarms = lambda al, sent, fin, f, now: ([t for k, t in al], sent, fin)
W.alarms_once = lambda now: [("pr5", "PR #5 has not moved for 90 min")]; W.alarm_tick()
assert told == [] , told                                                                 # a quiet PR is digested, not instant
W._alarm["last"] = 0.0; W.alarms_once = lambda now: [("free", "2 lane(s) free for 20 min while work is ready")]; W.alarm_tick()
assert len(told) == 1 and "lane(s) free" in told[0], told                                # the earlier PR alarm does not suppress the free-lanes alarm
assert A.flush_digest(W._send_orch, now=time.time() + 4 * 3600) == 1 and "PR #5 has not moved" in told[-1] and len(told) == 2, told   # #4479: the held quiet-PR alarm really goes out with the digest
# replay: 30 passes of mixed idle alarms + 2 real stalls (idle lanes, over the cap)
told.clear(); A.R.RUNS = Path(tempfile.mkdtemp(prefix="runs-r-")); W._alarm.update(last=0.0, sent={})
for i in range(30):
    W._alarm["last"] = 0.0; W.alarms_once = lambda now, i=i: [(f"pr{i % 4}", f"PR #{i % 4} has not moved for {60 + i} min"), (f"bl{i % 3}", f"#{i % 3} blocked for 3 h")]
    W.alarm_tick()
    if i == 10: W.alarm("STARVE", "lanes", "STARVE: 2 lanes idle, ready work waits")
    if i == 20: W.alarm("LANES-COUNT", "lanes", "ALARM (lanes): WARN over the cap: working 4, allowed 3")
assert sum("STARVE" in t for t in told) == 1 and sum("over the cap" in t for t in told) == 1 and len(told) < 30, told
print("test_alerts: ok (#2748 keyed idle alarms)")

# ---------- #3255: unchanged, already answered alarms give no new turn ----------
def fresh(): return Path(tempfile.mkdtemp()) / "a.json"
def raise_(f, p, rule, subj, text, now, hold=None):
    if hold is not None: A.R.CFG["alarm_unchanged_hold_h"] = hold
    return A.raise_alarm(rule, subj, text, False, now=now, path=p, orch_state="live", health={}, tell=f.tell, inspector=f.inspector, push=f.push, inspector_state="live")
A.R.CFG.pop("alarm_unchanged_hold_h", None)
# (a) same key + same cause with only numbers changing: counted, no turn; the digest carries the count
f = Fake(); p = fresh()
assert raise_(f, p, "STUCK", "i7", "STUCK #7: waits 10 min on CI", T0) == "told"
for k in range(1, 20): assert raise_(f, p, "STUCK", "i7", f"STUCK #7: waits {10 + 5 * k} min on CI", T0 + k * 60 * M) == "suppressed"
assert len(f.told) == 1, f.told
# (d) a new cause passes at once, also inside the repeat window; a new head too
assert raise_(f, p, "STUCK", "i7", "STUCK #7: tests red on head 3a9f12c", T0 + 4000 * M) == "told" and len(f.told) == 2
assert raise_(f, p, "STUCK", "i7", "STUCK #7: tests red on head 9b8e77d", T0 + 4001 * M) == "told" and len(f.told) == 3
# a Due always passes
assert raise_(f, p, "STUCK", "i7", "STUCK #7: DUE REACHED", T0 + 4002 * M) == "told"
assert raise_(f, p, "STUCK", "i7", "STUCK #7: DUE REACHED", T0 + 4003 * M + 200 * M) == "told"
# after the hold even an unchanged alarm comes once again
assert raise_(f, p, "STUCK", "i8", "STUCK #8: x", T0) == "told" and raise_(f, p, "STUCK", "i8", "STUCK #8: x", T0 + 25 * 60 * M) == "told"
# (b) owner waits: first line normal, later (after the hold) the inspector only, never the orchestrator; a new cause passes
f = Fake(); p = fresh()
assert raise_(f, p, "SCRIPTS", "s", "18 owner scripts pending", T0) == "told" and len(f.told) == 1
assert raise_(f, p, "SCRIPTS", "s", "17 owner scripts pending", T0 + 300 * M) == "suppressed"
assert raise_(f, p, "SCRIPTS", "s", "17 owner scripts pending", T0 + 25 * 60 * M) == "inspector" and len(f.told) == 1 and len(f.ins) == 1, (f.told, f.ins)
assert raise_(f, p, "OWNER-WORKER-STALE", "2886", "owner worker #2886 stale: tab gone", T0) == "board"      # #4805: the card is on the owner's list: a board count only
assert raise_(f, p, "OWNER-WORKER-STALE", "2886", "owner worker #2886 stale: tab gone", T0 + 26 * 60 * M) == "board" and len(f.told) == 1
assert raise_(f, p, "SCRIPTS", "s", "owner scripts pending: one is REFUSED by the gate", T0 + 26 * 60 * M) == "told"
# (c) before/after on a fixture night: ~150 repeated lines, wake-ups counted from the watchdog log lines
import random; random.seed(3)
night = []
for k in range(150):
    rule, subj, txt = [("SCRIPTS", "s", "{} owner scripts pending"), ("OWNER-WORKER-STALE", "2886", "owner worker #2886 stale ({} min)"),
                       ("LANES-COUNT", "lanes", "ALARM (lanes): over-cap {} of 3"), ("IDLE", "pr5", "PR #5 waits on an owner card for {} min"),
                       ("STUCK", "i9", "STUCK #9: no marker for {} min")][k % 5]
    night.append((T0 + k * 8 * M, rule, subj, txt.format(10 + k)))
def run_night(hold):
    f = Fake(); p = fresh(); log = []
    for t, r, s_, x in night:
        o = raise_(f, p, r, s_, x, t, hold=hold); log.append(time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(t)) + f" alarm {r} {s_}: {o}: {x}")
    return A.wakeups(log, T0 + 150 * 8 * M + 60, hours=24)
before, after = run_night(0), run_night(24)
print(f"test_alerts: #3255 orchestrator wake-ups on the fixture night: before {before}, after {after}")
assert before >= 20 and after <= 8 and after < before / 4, (before, after)
A.R.CFG.pop("alarm_unchanged_hold_h", None)
print("test_alerts: ok (#3255 unchanged alarms)")

# ---------- #3374: an alarm with no action in 7 days is removed ----------
REMOVED = ("REVIEW-GAP", "startup-over-cap", "CONTEXT-OVER", "lane-cap-old", "PANEL-VIEW-OLD", "MERGE-ACTIONS", "LIVE-BUILD", "REPORT-UNREAD", "REPORT-MISSING", "graphql-calls")
assert set(A.REMOVED_RULES) == set(REMOVED), set(A.REMOVED_RULES) ^ set(REMOVED)
assert all(A.REMOVED_RULES[r].strip() for r in REMOVED), "each removed rule names why"
for r in ("SOS", "STUCK", "STARVE", "LANES-COUNT", "WAITING-REVIEW", "MERGE-GAP", "main-red", "MAIN-RED"): assert r not in A.REMOVED_RULES, r     # SOS and main-red are untouched
f = Fake(); p = fresh()
for r in REMOVED:
    assert A.raise_alarm(r, "x", f"{r} something", now=T0, path=p, orch_state="live", health={}, tell=f.tell, inspector=f.inspector, push=f.push, inspector_state="live") == "dropped", r
assert f.told == [] and f.ins == [] and f.tg == [] and A.load(p) == {}, (f.told, f.ins, f.tg, A.load(p))     # nothing sent, no state, no count
assert A.raise_alarm("STUCK", "x", "STUCK #7", now=T0, path=p, orch_state="live", health={}, tell=f.tell, inspector=f.inspector, push=f.push, inspector_state="live") == "told"      # a kept rule still goes
print("test_alerts: ok (#3374 removed rules)")

# ---------- #3374: the nightly line says per rule: opened / acted on (a send to someone; held repeats and the digest are not acted on) ----------
P3 = fresh(); f = Fake()
def g3(rule, subj, now, text): return A.raise_alarm(rule, subj, text, now=now, path=P3, orch_state="live", health={}, tell=f.tell, inspector=f.inspector, push=f.push, inspector_state="live", digest_h=3)
assert g3("STUCK", "a", T0, "STUCK #1: waits 1 min") == "told"
for k in range(1, 4): assert g3("STUCK", "a", T0 + k * M, f"STUCK #1: waits {k + 1} min") == "suppressed"
assert g3("SYNC", "", T0, "SYNC: main behind") == "digested"
line = A.night_line(P3, reset=False)
assert "STUCK 4/1" in line and "SYNC 1/0" in line and line.startswith("ALARMS (since last report, opened/sent):"), line
A.night_line(P3); assert A.night_line(P3).startswith("ALARMS (since last report, opened/sent): none")
for o in A.ACTED + ("suppressed", "digested", "dropped"): assert repr(o) in A.raise_alarm.__doc__, o   # #4455: the docstring lists every return value ('inspector' was missing)
print("test_alerts: ok (#3374 night line)")

# ---- #3584: `events` lists alarm incidents from the journal; the night line shows sent and resolved apart
import tempfile as _tf
JR = Path(_tf.mkdtemp(prefix="ev3584-")); P9 = Path(_tf.mkdtemp()) / "alerts.json"
def go9(rule, subj, now, text="SECRET alarm text"):
    return A.raise_alarm(rule, subj, text, False, now=now, path=P9, orch_state="live", health={}, tell=lambda t: 0, inspector=lambda t: 0, push=lambda *a: 1, inspector_state="live", journal_runs=JR)
go9("STUCK", "run-secret-9", T0); go9("STUCK", "run-secret-9", T0 + 5 * M)       # repeat: same incident
go9("IDLE", "lane-x", T0 + 10 * M)
go9("STUCK", "other-subj", T0 + 30 * 3600)      # sweep: STUCK and IDLE close as quiet_24h
txt = A.events_text(48, now=T0 + 31 * 3600, runs=JR)
rows = txt.splitlines()
assert len(rows) == 3, txt      # STUCK run (repeat folded in) + late STUCK + IDLE
assert sum(r.startswith("STUCK") for r in rows) == 2, txt          # a repeat is not a second line
assert "secret" not in txt.lower() and "alarm text" not in txt and "run-" not in txt and "lane-x" not in txt, txt
assert any(r.startswith("STUCK") and "resolved: quiet_24h" in r for r in rows) and any(r.startswith("STUCK") and r.endswith("open") for r in rows), txt
nl = A.night_line(P9, reset=False, now=T0 + 31 * 3600, runs=JR, hours=48)
assert "sent/resolved: IDLE 0/1 · STUCK 2/1" in nl, nl      # STUCK: 2 sends, 1 closed (the late one is still open)
assert A.sent_resolved_line(1, now=T0 + 31 * 3600, runs=JR) == "STUCK 1/0", A.sent_resolved_line(1, now=T0 + 31 * 3600, runs=JR)      # sent, never closed -> resolved 0
assert "no alarm events" in A.events_text(1, now=T0 + 99 * 3600, runs=JR)
import factory_journal as _J; assert _J.KEEP_DAYS >= 7      # #3584: the journal keeps events 90 days, so alarm incidents stay readable for 7+ days
print("OK #3584 alarm events")

# ---- #3695: a planned orchestrator refresh is not "unreachable"; WAITING-* never copied to the inspector; other copies are labelled
P5 = Path(_tf.mkdtemp()) / "alerts.json"; RUNS5 = Path(_tf.mkdtemp())
def go5(f, rule, subj, now, orch="live", text="x review them now", runs=RUNS5):
    return A.raise_alarm(rule, subj, text, False, now=now, path=P5, orch_state=orch, health={}, tell=f.tell, inspector=f.inspector, push=f.push, inspector_state="live", refresh_runs=runs, digest_h=0)
A.mark_refreshing("orchestrator", RUNS5, T0)
f = Fake(tell_rc=1)      # send fails during the refresh
assert go5(f, "WAITING-REVIEW", "prs-1", T0 + 3) == "deferred" and f.ins == [] and f.tg == [], (f.ins, f.tg)
f = Fake(); assert go5(f, "STUCK", "run-1", T0 + 5, orch="gone") == "deferred" and f.ins == [] and f.tg == []      # unreachable while refreshing: no copy, no push
A.clear_refreshing("orchestrator", RUNS5)
f = Fake(); r5 = go5(f, "WAITING-REVIEW", "prs-1", T0 + 60); assert r5 == "told" and len(f.told) == 1, r5      # retried for the fresh session
assert A.refreshing("orchestrator", T0 + 20 * M, RUNS5) is False
A.mark_refreshing("orchestrator", RUNS5, T0); assert A.refreshing("orchestrator", T0 + 20 * M, RUNS5) is False      # a stale marker (dead refresh) does not hold alarms
# WAITING-REVIEW / WAITING-FIX: orchestrator really gone -> owner push, never the inspector
for r in ("WAITING-REVIEW", "WAITING-FIX"):
    f = Fake(); go5(f, r, "prs-2", T0 + 99 * M, orch="gone"); assert f.ins == [] and len(f.tg) == 1, (r, f.ins, f.tg)
# any other fallback copy says it is a copy
f = Fake(); go5(f, "STUCK", "run-7", T0 + 99 * M, orch="gone")
assert len(f.ins) == 1 and f.ins[0].startswith("[copy of an orchestrator alarm"), f.ins
print("OK #3695 refresh-aware fallback")

# ---- #3780: a paused mirror reaches the orchestrator as an action line at once (not the digest); the same pause is told once; a new pause after a resume is told again
P6 = Path(tempfile.mkdtemp()) / "alerts.json"
PAUSE1 = "MIRROR ACTION: paused at INFRA abc123def456: INFRA abc123def456 does not apply on GAME main (2 files). Do: fix it in GAME, then run mirror.py --resume. (pause #1)"
PAUSE2 = PAUSE1.replace("(pause #1)", "(pause #2)")
LAG = "MIRROR ACTION: lag over 30 min with the mirror paused (paused at INFRA abc123def456). Do: fix it in GAME, then run mirror.py --resume. (pause #1)"
def go6(f, rule, text, now, digest_h=3):
    return A.raise_alarm(rule, "", text, False, now=now, path=P6, orch_state="live", health={}, tell=f.tell, inspector=f.inspector, push=f.push, inspector_state="live", digest_h=digest_h)
f = Fake(); assert go6(f, "MIRROR-PAUSED", PAUSE1, T0) == "told" and f.told == [PAUSE1], f.told                  # told at once, digest on
assert go6(f, "MIRROR-PAUSED", PAUSE1, T0 + 10 * M) == "suppressed" and len(f.told) == 1, f.told                 # nothing changed: not again
assert go6(f, "MIRROR-PAUSED", PAUSE2, T0 + 20 * M) == "told" and f.told[-1].startswith(PAUSE2), f.told                   # a new pause after a resume: told again
assert go6(f, "MIRROR-PAUSED", LAG, T0 + 40 * M) == "told" and f.told[-1].startswith(LAG), f.told                         # the lag alarm of a paused mirror: an action line too
f = Fake(); r = go6(f, "MIRROR", "MIRROR lag over 30 min: mirror PR #5 is open and stuck", T0 + 2 * 24 * 60 * M)
assert r == "digested" and f.told == [], (r, f.told)                                                              # the plain lag of an open PR stays a digest entry
print("OK #3780 paused mirror is an action line")

# ---- #4805: owner waits are board counts only; WAITS-NO-CARD is alarmed once per issue per 24 h
P7 = Path(tempfile.mkdtemp()) / "alerts.json"
def go7(f, rule, subj, text, now): return A.raise_alarm(rule, subj, text, False, now=now, path=P7, orch_state="live", health={}, tell=f.tell, inspector=f.inspector, push=f.push, inspector_state="live", digest_h=0)
f = Fake()
assert go7(f, "owner-card-unseen", "q1", 'Owner card still open after 30 min: "x".', T0) == "board"
TIER = "WATCHDOG (#2132): Tier R PR #9 is green with PASS for 2+ h and still has no owner merge-OK (the card is on the owner's list)."
assert go7(f, "MERGE-GAP", "pr-9", TIER, T0) == "board"
assert f.told == [] and f.ins == [] and f.tg == [], (f.told, f.ins, f.tg)
for where in ("no open card for this head: the orchestrator reissues it", "no open card for this head could be confirmed on the owner's list: the orchestrator checks it"):
    r8 = go7(f, "MERGE-GAP", "pr-8", TIER.replace("the card is on the owner's list", where), T0); assert r8 in ("told", "notice"), (where, r8)      # a really missing card still alarms
assert not A.board_only("OWNER-WORKER-STALE", "owner worker #5 stale; main is red") and not A.board_only("owner-card-unseen", "SOS")
assert A.board_only("OWNER-WORKER-STALE", "x") and not A.board_only("OWNER-WORKER-BURN", "burn 90%")
NC = lambda *n: f"WAITS-NO-CARD (board): {len(n)} issue(s) wait for the owner but have no open question or merge card for 40 min: " + ", ".join(f"#{x}" for x in n) + ". Action: create the card or correct the label/reason."
f = Fake()
assert go7(f, "WAITS-NO-CARD", "board", NC(11, 12), T0) == "told" and "2 issue(s)" in f.told[-1]
assert go7(f, "WAITS-NO-CARD", "board", NC(11, 12), T0 + 5 * 60 * M) == "told"                       # #5056: never held back while the issues still wait (was: once per issue per 24 h)
# a send that is deferred (refresh began during the send) does not mark the issues: the next tick alarms them again
P8 = Path(tempfile.mkdtemp()) / "alerts.json"; RUNS8 = Path(tempfile.mkdtemp())
def go8(f, now): return A.raise_alarm("WAITS-NO-CARD", "board", NC(21), False, now=now, path=P8, orch_state="live", health={}, tell=f.tell, inspector=f.inspector, push=f.push, inspector_state="live", digest_h=0, refresh_runs=RUNS8)
class Racing(Fake):
    def tell(s, t): s.told.append(t); A.mark_refreshing("orchestrator", RUNS8, T0 + 10); return 1      # the send fails and the refresh began meanwhile
f = Racing(); assert go8(f, T0 + 10) == "deferred", "deferred"
A.clear_refreshing("orchestrator", RUNS8)
f2 = Fake(); assert go8(f2, T0 + 20) == "told" and "#21" in f2.told[-1], f2.told      # the next tick alarms the same issue
assert go8(f2, T0 + 30) == "suppressed"
print("OK #4805 board-only owner waits, WAITS-NO-CARD every 15 min (#5056)")

# ---- #5232: at send time repeats merge into one line, stale loop-time alarms are dropped, nothing is left waiting
P10 = Path(tempfile.mkdtemp()) / "alerts.json"; H = 3600
def go10(rule, subj, text, now):
    return A.raise_alarm(rule, subj, text, now=now, path=P10, orch_state="live", health={}, tell=lambda t: 0, inspector=lambda t: 0, push=lambda *a, **k: 1, inspector_state="live", digest_h=3)
T = T0 + 5000 * H
for k, step in enumerate(("alpha", "beta", "gamma")):      # a new cause each time: all three are queued
    assert go10("SYNC", "", f"SYNC: {step} behind", T + k * 60) == "digested"
assert go10("loop-slow", "", "WATCHDOG (#2803): one loop took 900 s; slowest steps: oldstep 800 s", T) == "digested"
assert go10("loop-slow", "", "WATCHDOG (#2803): one loop took 400 s; slowest steps: newstep 300 s", T + 4 * H) == "digested"
sent = []
assert A.flush_digest(lambda t: sent.append(t) or 0, now=T + 5 * H, path=P10, digest_h=3) == 5
d = sent[0]
assert len(sent) == 1 and d.count("SYNC:") == 1 and "SYNC: gamma behind x3 since " in d and "alpha" not in d, d      # merged: latest text plus a count
assert "newstep" in d and "oldstep" not in d and "1 stale loop-time alarm(s) dropped" in d, d                      # stale loop-time: only counted
assert not A.load(P10).get("digest"), A.load(P10)
# several hundred items (also old plain-string entries of a queue written before #5232) leave in ONE message
items = [{"k": f"R{i % 7}|s{i}", "t": T + i, "s": f"R{i % 7}: item {i} " + "z" * 150, "n": 1, "since": T + i} for i in range(400)]
legacy = [f"WATCHDOG (#2803): one loop took {i} s (limit 120 s) x2 since 01:00" for i in range(100)] + ["SYNC: main behind 5 min", "SYNC: main behind 9 min x4 since 02:00"]
A._save({"digest": {"first": T - 40 * H, "items": legacy + items}}, P10)
sent.clear(); assert A.flush_digest(lambda t: sent.append(t) or 0, now=T + 500, path=P10, digest_h=3) == 502
d = sent[0]
assert len(sent) == 1 and len(d) <= A.DIGEST_MAX_CHARS and not A.load(P10).get("digest"), len(d)
assert "item 399 " in d and "item 0 " not in d, "the newest are shown in full"
assert "200 stale loop-time alarm(s) dropped" in d and "one loop took" not in d, d
assert "SYNC: main behind 9 min x5" in d or "SYNC x5" in d, d
import re as _re
shown = sum(1 for l in d.splitlines() if l.startswith("- ") and "item " in l)
m = _re.search(r"\+(\d+) more, by kind: (.*)", d); assert m, d
assert sum(int(n) for n in _re.findall(r" x(\d+)", m[2])) + shown + (5 if "SYNC: main behind" in d else 0) == 405, (shown, m[0])      # every non-stale alarm is shown or counted by kind
# a failed send keeps the whole queue
A._save({"digest": {"first": 0, "items": legacy}}, P10)
assert A.flush_digest(lambda t: 1, now=T, path=P10, digest_h=3) == 0 and A.load(P10)["digest"]["items"] == legacy
# ---------- #5692: saving drops alarm entries untouched for 7 days, but never what rule 27 reads ----------
import board_rules as BR
P11 = Path(tempfile.mkdtemp()) / "alerts.json"; D = 86400
it = lambda born, last, **k: {"last": last, "n": 0, "born": born, "fp": "x", **k}
st = {"items": {"A|old": it(T0 - 60 * D, T0 - 50 * D), "A|acted": it(T0 - 40 * D, T0 - 30 * D, acted_at=T0 - 20 * D), "A|gone": it(T0 - 30 * D, T0 - 8 * D),
                "A|held": it(T0 - 30 * D, T0 - 8 * D, first=T0 - D), "A|new": it(T0 - 6 * D, T0 - 6 * D), "B|1": it(T0 - 9 * D, T0 - 9 * D), "B|2": it(T0 - 8 * D, T0 - 8 * D)},
      "removed": {"R": {"ts": T0 - 90 * D}}, "counts": {"A": 40, "B": 2}, "acted": {"A": 3}, "digest": {"first": T0 - 30 * D, "items": [{"k": "A|gone", "t": T0 - 30 * D, "s": "x"}]}}
import copy; was = copy.deepcopy(st); A._save(st, P11, T0); got = A.load(P11)
assert set(got["items"]) == {"A|old", "A|acted", "A|held", "A|new", "B|1"}, set(got["items"])      # A|gone and B|2 dropped; A|old (oldest born), A|acted (latest acted_at), B|1 kept
assert BR.alarms_from_alerts(got) == BR.alarms_from_alerts(was), "each rule keeps its age and its last action"
assert {k: got[k] for k in ("removed", "counts", "acted", "digest")} == {k: was[k] for k in ("removed", "counts", "acted", "digest")}
f = Fake(); A.raise_alarm("STUCK", "x", "STUCK x", now=T0 + 20 * D, path=P11, orch_state="live", health={}, tell=f.tell)      # the real path: a raise prunes too
assert set(A.load(P11)["items"]) == {"A|old", "A|acted", "B|1", "STUCK|x"} and f.told, A.load(P11)["items"]
print("OK #5692 old alarm entries dropped, rule 27 ages kept")
print("OK #5232 digest merge, stale drop, long queue")
