#!/usr/bin/env python3
"""#2759 factory journal 3/5: incidents and SOS in the journal (open, owner, actions, resolution under ONE correlation id; a repeat is not a new incident). Synthetic data only.
Seams: journal_events.incident_open / incident_action / incident_resolve / incidents_view, the real sos.tick and the real alerts.raise_alarm, and the journal reader.
Run: python3 tools/runner/test_journal_incidents.py"""
import json, os, sys, tempfile
from pathlib import Path
os.environ["OREN_TEST"] = "1"
RUNS = Path(tempfile.mkdtemp(prefix="jinc-runs-")); os.environ["RUNNER_RUNS"] = str(RUNS)
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import factory_journal as J
import journal_events as E
import sos as S
import alerts as A

fails = []
def check(c, m):
    if not c: fails.append(m); print("FAIL", m)
T = 1_800_000_000.0; MIN = 60
def evs(**kw): return J.read(runs=RUNS, **kw)
def names(cid): return [e["event"] for e in evs(correlation_id=cid)]

# ---- the SOS, driven through the REAL sos.tick: open, owner, actions, resolution under ONE correlation id
class IO:
    def __init__(self): self.lanes, self.ready, self.starts, self.poller, self.code, self.sent, self.killed, self.restarted, self.logs, self.rc, self.runs = 0, 3, [], None, 0, [], [], [], [], 0, RUNS
    def send(self, t): self.sent.append(t); return self.rc
    def kill(self, pid): self.killed.append(pid)
    def restart(self, pid): self.restarted.append(pid)
    def log(self, t): self.logs.append(t)
sf = Path(tempfile.mkdtemp()) / "sos.json"; io = IO()
S.tick(T, io, sf)
check(evs(source="sos") == [], "no blocker, no incident, no event")
S.tick(T + 30 * MIN, io, sf)                                   # raised
opens = evs(event="incident_open")
check(len(opens) == 1, "the SOS opens ONE incident: %r" % opens)
cid = opens[0]["correlation_id"]
check(opens[0]["source"] == "sos" and opens[0]["severity"] == "error" and opens[0]["detail"].get("kind") == "sos", "open: source, severity, kind: %r" % opens[0])
check(opens[0]["ts"] == T + 30 * MIN, "open is stamped with the event time")
own = evs(event="incident_owner")
check(len(own) == 1 and own[0]["correlation_id"] == cid and own[0]["detail"].get("owner") == "orchestrator", "the owner of the SOS is recorded under the same id: %r" % own)
act = evs(event="incident_action")
check(len(act) == 1 and act[0]["correlation_id"] == cid and act[0]["detail"].get("action") == "task_sent", "the first action (task sent to the owner of the SOS): %r" % act)
# repeated every 10 min: the SAME incident, no second open
S.tick(T + 40 * MIN, io, sf); S.tick(T + 50 * MIN, io, sf)
check(len(evs(event="incident_open")) == 1, "a repeated SOS does not open a new incident")
check({e["correlation_id"] for e in evs(source="sos")} == {cid}, "every SOS event carries the one correlation id")
check(names(cid).count("incident_repeated") == 2, "each repeat is recorded as a repeat of the same incident: %r" % names(cid))
# a held tick (nothing sent) writes nothing
n = len(evs()); S.tick(T + 52 * MIN, io, sf); check(len(evs()) == n, "a held tick writes no event")
# the watchdog's own fix of a stale poller is an action of the open incident
io.poller, io.code = (4242, T - 100, 0), T + 5
S.tick(T + 55 * MIN, io, sf)
acts = [e["detail"]["action"] for e in evs(event="incident_action", correlation_id=cid)]
check("poller_killed" in acts, "the poller kill is an action of the open incident: %r" % acts)
# resolution: a lane runs and an issue started
io.poller, io.lanes = None, 1
io.starts = [{"at": T + 56 * MIN, "ok": True, "err": ""}]
S.tick(T + 60 * MIN, io, sf)
res = evs(event="incident_resolved")
check(len(res) == 1 and res[0]["correlation_id"] == cid, "resolution under the same id: %r" % res)
check(res[0]["detail"].get("resolution") and res[0]["detail"].get("open_min") == 30, "resolution says how and how long: %r" % res[0]["detail"])
order = names(cid)
check(order[:2] == ["incident_open", "incident_owner"] and order[-1] == "incident_resolved", "order: open, owner, ..., resolved: %r" % order)
check(E.incidents_view(RUNS, T + 61 * MIN)["open"] == [], "nothing open after the resolution")
# a NEW stall later is a NEW incident (new id)
io.lanes, io.starts = 0, []
S.tick(T + 100 * MIN, io, sf); S.tick(T + 131 * MIN, io, sf)
opens = evs(event="incident_open")
check(len(opens) == 2 and opens[1]["correlation_id"] != cid, "after a resolution a new stall is a new incident: %r" % [o["correlation_id"] for o in opens])

# ---- a failed send is not an action that happened
RUNS2 = Path(tempfile.mkdtemp(prefix="jinc2-"))
io2 = IO(); io2.runs = RUNS2; io2.rc = 1; sf2 = Path(tempfile.mkdtemp()) / "sos.json"
S.tick(T, io2, sf2); S.tick(T + 31 * MIN, io2, sf2)
check([e["detail"]["action"] for e in J.read(event="incident_action", runs=RUNS2)] == [], "a send that failed is not recorded as an action")
check(len(J.read(event="incident_open", runs=RUNS2)) == 1, "the incident is open though the send failed")

# ---- other alarms through the REAL alerts.raise_alarm: the same alarm again is the same incident
P = Path(tempfile.mkdtemp()) / "alerts.json"
def alarm(now, subj="run-3", rule="STUCK"):
    return A.raise_alarm(rule, subj, "STUCK run-3 blah", False, now=now, path=P, orch_state="live", health={}, tell=lambda t: 0,
                         inspector=lambda t: 0, push=lambda t, s=False: 1, inspector_state="live", journal_runs=RUNS)
for k in range(5): alarm(T + k * 6 * MIN)
inc = [e for e in evs(event="incident_open") if e["detail"].get("kind") == "alarm"]
check(len(inc) == 1, "five identical alarms = one incident: %r" % len(inc))
acid = inc[0]["correlation_id"]
check(inc[0]["source"] == "alerts" and "STUCK" in json.dumps(inc[0]), "alarm incident names its rule: %r" % inc[0])
check([e["detail"]["action"] for e in evs(event="incident_action", correlation_id=acid)] == ["alarm_told"], "the one real send is the one action (suppressed repeats are not): %r" % evs(correlation_id=acid))
alarm(T + 5 * MIN, subj="run-4")
check(len([e for e in evs(event="incident_open") if e["detail"].get("kind") == "alarm"]) == 2, "another subject is another incident")
# silence of 24 h: the old one is closed as 'quiet' (marked, time of the last alarm seen), the new alarm is a new incident
alarm(T + 25 * 3600)
res = [e for e in evs(event="incident_resolved", correlation_id=acid)]
check(len(res) == 1 and res[0]["detail"].get("resolution") == "quiet_24h" and res[0]["ts"] == T + 24 * MIN, "quiet incident closed at its last alarm, marked as quiet: %r" % res)
check(len([e for e in evs(event="incident_open") if e["detail"].get("kind") == "alarm" and e["detail"].get("rule") == "STUCK"]) == 3, "the alarm after the quiet day is a new incident")
# the dropped own-usage alarm and a test call with a private path journal nothing
n = len(evs()); A.raise_alarm("USAGE-ENTITY", "orchestrator-1", "x", now=T, path=P, journal_runs=RUNS); check(len(evs()) == n, "a dropped alarm writes nothing")
n = len(evs()); A.raise_alarm("STUCK", "run-9", "x", now=T, path=P, orch_state="live", health={}, tell=lambda t: 0, inspector=lambda t: 0, push=lambda *a: 1, inspector_state="live"); check(len(evs()) == n, "an injected state path (a test) does not touch the real journal")

# ---- privacy: a private-looking reason is withheld, never raises; ids only
cid3, new = E.incident_open(RUNS, "priv", "alarm", "alerts", "orchestrator", T, reason="token=abcdefgh12345678 leaked")
e = evs(correlation_id=cid3)[0]
check(new and e["detail"].get("reason") == "withheld" and "abcdefgh" not in json.dumps(evs(correlation_id=cid3)), "a private-looking reason is withheld: %r" % e)
check(E.incident_open(None, "x" * 500, "k", "s", "o", T) is not None, "a long or odd key never raises")
check(E.incident_action(RUNS, "never-opened", "x", T) is None and E.incident_resolve(RUNS, "never-opened", "x", T) is None, "an action or resolution for an incident that is not open writes nothing (nothing invented backwards)")
v = E.incidents_view(RUNS, T + 100)
check(any(i["correlation_id"] == cid3 and i["owner"] == "orchestrator" for i in v["open"]), "view lists open incidents with their owner: %r" % v)

# ---- review round 1 (#2788)
# (1) a one-off alarm subject never alarms again: ANY later incident_open sweeps it closed as quiet_24h, stamped at its last alarm; the state stays bounded
RUNS3 = Path(tempfile.mkdtemp(prefix="jinc3-")); P3 = Path(tempfile.mkdtemp()) / "alerts.json"
def alarm3(now, subj, rule="STUCK"):
    return A.raise_alarm(rule, subj, "x", False, now=now, path=P3, orch_state="live", health={}, tell=lambda t: 0, inspector=lambda t: 0, push=lambda *a: 1, inspector_state="live", journal_runs=RUNS3)
for k in range(6): alarm3(T + k * MIN, f"run-{k}")                                   # six one-off subjects
check(len(E.incidents_view(RUNS3, T + 10 * MIN)["open"]) == 6, "six one-off alarms are six open incidents")
alarm3(T + 30 * 3600, "run-other")                                                 # a day later, a different alarm
r3 = J.read(event="incident_resolved", runs=RUNS3)
check(len(r3) == 6 and all(e["detail"].get("resolution") == "quiet_24h" for e in r3), "every silent one-off incident is closed as quiet_24h: %r" % len(r3))
check(sorted(e["ts"] for e in r3) == [T + k * MIN for k in range(6)], "each is closed at ITS last alarm time, not at the sweep time")
check([i["key"] for i in E.incidents_view(RUNS3, T + 30 * 3600)["open"]] == ["STUCK-run-other"], "only the new alarm is still open: %r" % E.incidents_view(RUNS3, T + 30 * 3600)["open"])
st3 = json.loads((RUNS3 / "journal_state.json").read_text())
check(len(st3.get("incidents", {})) == 1 and "incident_n" not in st3, "the state does not grow with closed incidents: %r" % list(st3))
alarm3(T + 60 * 3600, "run-0")                                                     # the same subject again after being swept: a NEW incident with a NEW id
ids = [e["correlation_id"] for e in J.read(event="incident_open", runs=RUNS3) if e["detail"].get("rule") == "STUCK"]
check(len(ids) == len(set(ids)) == 8, "ids never repeat after a close: %r" % ids)
# an SOS is never swept as quiet (it has its own explicit resolution)
RUNS4 = Path(tempfile.mkdtemp(prefix="jinc4-"))
E.incident_open(RUNS4, "sos", "sos", "sos", "orchestrator", T); E.incident_open(RUNS4, "other", "alarm", "alerts", "orchestrator", T + 30 * 3600)
check([i["key"] for i in E.incidents_view(RUNS4, T + 30 * 3600)["open"]] == ["other", "sos"], "an open SOS is not closed as quiet")
# two long keys with the same first 40 characters are two incidents
a1 = E.incident_open(RUNS4, "L" * 50 + "a", "alarm", "alerts", "o", T)[0]; a2 = E.incident_open(RUNS4, "L" * 50 + "b", "alarm", "alerts", "o", T)[0]
check(a1 != a2 and len(a1) <= 64, "long keys do not merge")
# (2) a refused detail is retried with the reason withheld and then with ids only (the third try is sent)
RUNS5 = Path(tempfile.mkdtemp(prefix="jinc5-"))
c5, _ = E.incident_open(RUNS5, "p2", "alarm", "alerts", "o", T, reason="token=abcdefgh12345678", rule="token=abcdefgh12345678")
e5 = J.read(event="incident_open", runs=RUNS5)
check(len(e5) == 1 and e5[0]["detail"] == {"kind": "alarm"} and "abcdefgh" not in json.dumps(J.read(runs=RUNS5)), "reason and rule both private: the open event is still stored with the kind only: %r" % e5)
# (3) a poller fix in the SAME tick that clears the SOS is an action of the incident, written BEFORE its resolution
RUNS6 = Path(tempfile.mkdtemp(prefix="jinc6-")); io6 = IO(); io6.runs = RUNS6; sf6 = Path(tempfile.mkdtemp()) / "sos.json"
S.tick(T, io6, sf6); S.tick(T + 30 * MIN, io6, sf6)
io6.lanes, io6.starts, io6.poller, io6.code = 1, [{"at": T + 31 * MIN, "ok": True, "err": ""}], (777, T - 100, 0), T + 5
check(S.tick(T + 35 * MIN, io6, sf6) == "cleared" and io6.killed == [777], "the same tick clears the SOS and kills the old poller")
o6 = [(e["event"], e["detail"].get("action")) for e in J.read(runs=RUNS6)]
check(("incident_action", "poller_killed") in o6 and o6.index(("incident_action", "poller_killed")) < [x[0] for x in o6].index("incident_resolved"), "the poller kill is written before the resolution: %r" % o6)
# (4) a failed send of a repeat writes no incident_repeated and does not count a repeat
RUNS7 = Path(tempfile.mkdtemp(prefix="jinc7-")); io7 = IO(); io7.runs = RUNS7; sf7 = Path(tempfile.mkdtemp()) / "sos.json"
S.tick(T, io7, sf7); S.tick(T + 30 * MIN, io7, sf7); io7.rc = 1
for k in range(1, 6): S.tick(T + (40 + k) * MIN, io7, sf7)
check(J.read(event="incident_repeated", runs=RUNS7) == [] and E.incidents_view(RUNS7, T + 80 * MIN)["open"][0]["repeats"] == 0, "failed repeat sends write no repeat: %r" % J.read(event="incident_repeated", runs=RUNS7))
io7.rc = 0; S.tick(T + 60 * MIN, io7, sf7)
check(len(J.read(event="incident_repeated", runs=RUNS7)) == 1, "the first send that works is ONE repeat")
# a digested alarm (held for the digest, nothing sent) is not an action
RUNS8 = Path(tempfile.mkdtemp(prefix="jinc8-")); P8 = Path(tempfile.mkdtemp()) / "alerts.json"
o8 = A.raise_alarm("SLOW-THING", "run-1", "nothing urgent", False, now=T, path=P8, orch_state="live", health={}, tell=lambda t: 0, inspector=lambda t: 0, push=lambda *a: 1, inspector_state="live", digest_h=3, journal_runs=RUNS8)
check(o8 == "digested" and J.read(event="incident_action", runs=RUNS8) == [] and len(J.read(event="incident_open", runs=RUNS8)) == 1, "a digested alarm opens the incident but records no send: %r" % J.read(runs=RUNS8))
print("FAILED %d" % len(fails) if fails else "OK test_journal_incidents")
sys.exit(1 if fails else 0)
