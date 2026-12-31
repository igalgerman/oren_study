"""#1333 daily usage report line: five measures, unknown (never 0) for a missing source, works while frozen, never changes a governor
decision, switch usage_report=false. Run: python3 tools/runner/test_usage_report.py"""
import os, tempfile; RUNS = tempfile.mkdtemp(prefix="runs-test-"); os.environ["RUNNER_RUNS"] = RUNS; os.environ["OREN_TEST"] = "1"
import json, time
from pathlib import Path
import usage_report as U

NOW = 1_800_000_000
H = 3600
hist = [{"at": NOW - 24 * H + i * H, "week": 40 + i * 0.5, "busy": 2} for i in range(25)]   # +12 pts in 24 h, 2 busy for 24 h
sess = [{"ts": NOW - H, "event": "Stop", "session": "a", "role": "orchestrator", "tokens": 300, "context": 50, "origin": "local"},
        {"ts": NOW - H, "event": "Stop", "session": "b", "role": "#7", "tokens": 700, "context": 80, "origin": "cloud"},
        # #3331: the start-up prompt is the FIRST assistant turn of a session (first_ctx on its records); a SessionStart `context` is the old transcript of a
        # resumed or compacted session (314k-367k) or 0 for a new one (the old 'unknown'), so it is never counted
        {"ts": NOW - H, "event": "SessionStart", "session": "a", "role": "orchestrator", "tokens": 0, "context": 320000, "origin": "local", "source": "resume"},
        {"ts": NOW - H, "event": "SessionStart", "session": "b", "role": "#7", "tokens": 0, "context": 0, "origin": "cloud", "source": "startup"}]
sess[0]["first_ctx"] = 20000; sess[1]["first_ctx"] = 10000      # the two Stop lines carry the first-turn size; a session with several lines counts once
m = U.measures(hist, sess, NOW)
assert m["week_pts"] == 12 and m["pts_per_busy_h"] == 0.25 and m["control_share"] == 30.0 and m["prompt_size"] == 15000 and m["local_per_pt"] == 25.0, m
l = U.line(m, NOW)
assert "12.0/14" in l and "0.25" in l and "30%" in l and "start-up prompt 15k" in l and "unknown" not in l and "first turn" in l, l
assert U.measures(hist, sess + [dict(sess[0], ts=NOW - 60)], NOW)["prompt_size"] == 15000      # a second line of the same session does not count twice
assert U.measures(hist, sess[2:], NOW)["prompt_size"] is None      # SessionStart `context` alone (resume 320k / new 0) is never a reading

# #1338: the inspector's own share of the recorded tokens is in the line (target <= 10%); unknown without records, never 0
assert m["inspector_share"] == 0.0 and "inspector 0%" in l, (m, l)
si = sess + [{"ts": NOW - H, "event": "Stop", "session": "i", "role": "inspector", "tokens": 100, "context": 5, "origin": "local"}]
mi = U.measures(hist, si, NOW); assert round(mi["inspector_share"], 1) == 9.1 and "inspector 9%" in U.line(mi, NOW), mi
assert U.measures(hist, [], NOW)["inspector_share"] is None
# the role text says which events start an inspector check
doc = (Path(__file__).resolve().parents[2] / "docs" / "roles" / "INSPECTOR_HANDOFF.template.md").read_text(encoding="utf-8")
assert "## EVENTS (#1338)" in doc and "no event = no check round" in doc and "owner" in doc.split("## EVENTS (#1338)")[1].split("\n## ")[0], "inspector role file lacks the events rule"

# missing sources: unknown, never zero
m0 = U.measures([], [], NOW); l0 = U.line(m0, NOW)
assert all(v is None for k, v in m0.items() if k not in ("window", "sessions", "prompt_n")) and m0["sessions"] == 0 and l0.count("unknown") == 4 and " 0" not in l0.replace("0:00", ""), l0
# #3331 never unknown: no reading shows the last known value with its age, or a named reason (no sessions / sessions without a first-turn record)
assert "start-up prompt unknown" not in l0 and "no reading" in l0 and "no session" in l0, l0
m0["prompt_last"] = (52000, NOW - 2 * 86400 - 60); l0b = U.line(m0, NOW)
assert "start-up prompt 52k (last reading 2 days ago" in l0b and "unknown" not in l0b.split("local tokens")[0].split("start-up prompt")[1], l0b
m0["prompt_last"] = (52000, NOW - 3 * H); assert "last reading 3 h ago" in U.line(m0, NOW)
ms = U.measures(hist, [{"ts": NOW - H, "event": "Stop", "session": "z", "role": "inbox", "tokens": 5, "context": 9, "origin": "local"}], NOW); ls_ = U.line(ms, NOW)
assert ms["sessions"] == 1 and ms["prompt_size"] is None and "ALARM" in ls_ and "1 session" in ls_ and "first-turn" in ls_, (ms, ls_)
mh = U.measures(hist, [], NOW); assert mh["week_pts"] == 12 and mh["control_share"] is None and mh["prompt_size"] is None and mh["local_per_pt"] is None

# the tick keeps the last reading (own file) and reuses it with its age on a day without one
import usage_monitor as M_
rr = Path(tempfile.mkdtemp(prefix="runs-keep-")); U.RUNS = M_.RUNS = rr; (rr / "usage_hist.jsonl").write_text("".join(json.dumps(h) + "\n" for h in hist))
(rr / "usage_sessions.jsonl").write_text("".join(json.dumps(r) + "\n" for r in sess)); out1 = []
t_a = U.tick(out1.append, now=NOW); assert "start-up prompt 15k" in t_a and json.loads((rr / "usage_prompt_last.json").read_text())["value"] == 15000, t_a
(rr / "usage_sessions.jsonl").write_text(""); t_b = U.tick(out1.append, now=NOW + 3 * 86400)
assert "start-up prompt 15k (last reading 3 days ago" in t_b and "no session" in t_b and "start-up prompt unknown" not in t_b, t_b
U.RUNS = M_.RUNS = Path(RUNS)

# frozen runner: busy 0 in samples -> per busy hour unknown, the rest still reported
fz = [{"at": h["at"], "week": h["week"], "busy": 0} for h in hist]
mf = U.measures(fz, sess, NOW); assert mf["pts_per_busy_h"] is None and mf["week_pts"] == 12

# #6818: the line counts the last 24 h, also when it is written minutes after a pace day starts (30 Dec: it read 0.0 while the meter had risen 55 -> 65)
import pace, usage_monitor as M_
WR = NOW + 4 * 24 * H - 240                                          # weekly reset: the pace day started 4 minutes before NOW
assert pace.day_bounds(WR, NOW)[0] == NOW - 240
def day_of(week_at):
    """samples every 2 min over the 24 h before NOW."""
    return [{"at": t, "week": week_at(t), "busy": 2} for t in range(NOW - 24 * H, NOW + 1, 120)]
rose = day_of(lambda t: 55 + min(10, max(0, (t - (NOW - 8 * H)) // 1800)))      # 55 -> 65, all before the pace day began
def report(samples, records=(), name="runs-6818-"):
    d = Path(tempfile.mkdtemp(prefix=name)); U.RUNS = M_.RUNS = d
    (d / "usage_hist.jsonl").write_text("".join(json.dumps(h) + "\n" for h in samples))
    (d / "usage_sessions.jsonl").write_text("".join(json.dumps(r) + "\n" for r in records))
    (d / "governor.json").write_text(json.dumps({"week_reset": WR}))
    try: return U.tick(lambda _: None, now=NOW)
    finally: U.RUNS = M_.RUNS = Path(RUNS)
t = report(rose)
assert "week points last 24 h 10.0/14" in t and "0.0/14" not in t.replace("10.0/14", "") and "since " not in t, t
# too few samples (a window shorter than about a day): unknown, never 0.0
for few in ([], rose[-1:], rose[-3:], [h for h in rose if h["at"] >= NOW - 20 * H]):
    t = report(few); assert "week points last 24 h unknown" in t and "0.0/14" not in t, (len(few), t)
# a full day with a flat meter is a real zero
t = report(day_of(lambda t: 55)); assert "week points last 24 h 0.0/14" in t, t
# the other measures of the line use the same window: sessions and busy hours from before the pace day count, older ones do not
early = [{"ts": NOW - 6 * H, "event": "Stop", "session": "a", "role": "orchestrator", "tokens": 300, "first_ctx": 20000, "origin": "local"},
         {"ts": NOW - 5 * H, "event": "Stop", "session": "b", "role": "#7", "tokens": 700, "first_ctx": 10000, "origin": "cloud"},
         {"ts": NOW - 25 * H, "event": "Stop", "session": "old", "role": "inbox", "tokens": 9000, "first_ctx": 90000, "origin": "local"}]
t = report(rose, early)
assert "per busy agent-hour 0.21" in t and "control share 30%" in t and "start-up prompt 15k" in t and "local tokens per point 30 " in t + " ", t
# #1285: the control share covers hook tokens + the cloud proxy estimate; unknown stays unknown
assert "30% of recorded tokens incl. cloud estimate" in l and "not recorded" not in l, l
px = sess + [{"ts": NOW - H, "event": "Stop", "session": "p", "role": "#9 worker", "tokens": 1000, "context": 0, "origin": "cloud", "proxy": True}]
mp = U.measures(hist, px, NOW); lp = U.line(mp, NOW)
assert round(mp["control_share"], 1) == 15.0 and "15% of recorded tokens incl. cloud estimate" in lp, (mp, lp)   # 300 / (300+700+1000)
assert "control share unknown" in U.line(U.measures(hist, [], NOW), NOW)

# #3332: the control share counts every control role of the ROLES data (inspector included) and the line names the window and the roles
import usage_roles as UR
st = {"days": {"2026-12-09": {"inspector": {"m": {"tokens": 270, "cache_read": 0, "prompt": 0}}, "orchestrator": {"m": {"tokens": 30, "cache_read": 0, "prompt": 0}},
                              "worker": {"m": {"tokens": 700, "cache_read": 0, "prompt": 0}}}}}
mr = U.measures(hist, sess, NOW, roles=st); lr = U.line(mr, NOW)
assert mr["control_share"] == 30.0 and mr["inspector_share"] == 27.0, mr                   # (270 + 30) / 1000, matches the ROLES tokens
assert "control share 30%" in lr and "1d" in lr and "inspector" in lr.split("control share")[1].split("|")[0] and "orchestrator" in lr, lr
assert 'inspector 27%' in lr and abs(UR.week(st)["inspector"]["tokens"] - 270) < 1e-9
assert U.measures(hist, sess, NOW, roles={"days": {}})["control_share"] == 30.0            # no ROLES data: the hook records as before

# tick: writes the file once a day, sends the line, switch off, never raises, touches no governor file
runs = Path(RUNS); (runs / "usage_hist.jsonl").write_text("".join(json.dumps(h) + "\n" for h in hist))
(runs / "usage_sessions.jsonl").write_text("".join(json.dumps(r) + "\n" for r in sess))
(runs / "governor.json").write_text('{"lanes": 3}'); before = (runs / "governor.json").read_text()
sent = []
assert U.tick(sent.append, now=NOW, enabled=False) is None and not sent and not (runs / "usage_report.txt").exists()
assert U.tick(sent.append, now=NOW) and len(sent) == 1 and "week points last 24 h 12.0/14" in sent[0], sent
assert (runs / "usage_report.txt").read_text().strip().endswith(sent[0].split("\n")[-1])
assert U.tick(sent.append, now=NOW + H) is None and len(sent) == 1       # once a day
assert U.tick(sent.append, now=NOW + 25 * H) and len(sent) == 2
assert (runs / "governor.json").read_text() == before and {p.name for p in runs.iterdir()} >= {"usage_report.txt", "usage_report.json"}
# #5270: the report stays in the file and goes to tell; it is never sent to Slack
assert not hasattr(U, "to_private")
(runs / "usage_hist.jsonl").write_text("garbage\n{bad"); (runs / "usage_report.json").unlink(); U.tick(sent.append, now=NOW + 60 * H)   # no raise
# #1336: the rule "no usage deep dives, only the daily report line" is written in FLOW.md and the role files
_root = Path(__file__).resolve().parents[2]
for _f in ("FLOW.md", "ORCHESTRATOR.md", "docs/roles/EXECUTOR.md"):
    _t = (_root / _f).read_text(encoding="utf-8")
    assert "#1336" in _t and "daily report line" in _t and "Sonnet" in _t, f"{_f}: usage deep-dive rule (#1336) missing"
print("ok")
