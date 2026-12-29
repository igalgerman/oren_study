#!/usr/bin/env python3
"""#2623: D1 rows_read alarm tick (fake token, fake meter, no network) and the 503 body log of the console mirror. Run: python3 tools/runner/test_d1_meter.py"""
import calendar, time, io, json, os, re, sys, tempfile, urllib.error, urllib.request
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
os.environ["OREN_TEST"] = "1"
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp()      # watchdog is imported below
import d1_meter_tick as T
fails = []
def ok(name, cond, info=""):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else " " + str(info))); cond or fails.append(name)
ok("levels", [T.level(int(T.LIMIT * p / 100)) for p in (49, 50, 76, 91)] == [0, 50, 75, 90])
with tempfile.TemporaryDirectory() as d:
    (Path(d) / "cf_read.token").write_text("FAKE-token-" + "x" * 20)
    sf = Path(d) / "s.json"; sent = []
    al = lambda rule, subject, text, info=False, every=None: sent.append((rule, subject, text)) if rule != "D1-ROWS-BRAKE" else None
    t0 = 1_796_000_000
    def run(dt, n, st=sf): return T.tick(now=t0 + dt, state_file=st, alarm=al, read=lambda: (n, 0), token_home=d)
    r = run(0, 4_600_000)
    ok("91 percent: ONE alarm at level 90", r["alarmed"] == 90 and len(sent) == 1 and sent[0][0] == "D1-ROWS-READ" and "92 percent" in sent[0][2], sent)
    ok("hourly gate", run(600, 4_700_000).get("skipped") == "gate")
    run(3700, 4_700_000); ok("same level once a day", len(sent) == 1)
    run(7400, 2_000_000); ok("under 50 percent: no alarm", len(sent) == 1)
    run(11000, 2_600_000); ok("level 50 has its own alarm", len(sent) == 2 and sent[1][1] == "d1-50", sent)
    r = T.tick(now=t0 + 20000, state_file=Path(d) / "e.json", alarm=al, read=lambda: None, token_home=d)
    ok("unreadable meter is a named error", r.get("error") == "meter unreadable")
    n0 = len(sent); un = Path(d) / "r.json"
    T.tick(now=t0 + 30000, state_file=un, alarm=al, read=lambda: None, token_home=d); T.tick(now=t0 + 34000, state_file=un, alarm=al, read=lambda: None, token_home=d)
    ok("unreadable meter: ONE D1-METER-UNKNOWN alarm a day", len(sent) == n0 + 1 and sent[-1][0] == "D1-METER-UNKNOWN" and "unreadable" in sent[-1][2], sent[n0:])
with tempfile.TemporaryDirectory() as d:
    sent = []; al = lambda *a, **k: sent.append(a); sf = Path(d) / "u.json"
    r = T.tick(now=1_796_000_000, state_file=sf, alarm=al, token_home=d)
    ok("no token: named unknown, once a day", r.get("skipped") == "no token" and len(sent) == 1 and sent[0][0] == "D1-METER-UNKNOWN" and "unknown" in sent[0][2])
    T.tick(now=1_796_000_000 + 4000, state_file=sf, alarm=al, token_home=d); ok("unknown said once", len(sent) == 1)
# #5258: the daily limit resets at 00:00 UTC: the alarm counts only reads since then (fake Cloudflare: hourly buckets filtered by the query window)
with tempfile.TemporaryDirectory() as d:
    (Path(d) / "cf_read.token").write_text("FAKE-token-" + "x" * 20)
    midnight = 1_796_083_200; buckets = {midnight - 3600: 4_900_000, midnight: 1_000}; windows = []
    def cf(body, tok):
        v = body["variables"]; s, e = (calendar.timegm(time.strptime(v[k], "%Y-%m-%dT%H:%M:%SZ")) for k in ("s", "e")); windows.append((s, e))
        rows = [{"sum": {"rowsRead": n, "rowsWritten": 0}} for h, n in buckets.items() if s <= h < e]
        return 200, {"data": {"viewer": {"accounts": [{"d1AnalyticsAdaptiveGroups": rows}]}}}
    real_post, T.M.post = T.M.post, cf; sent = []
    try:
        al = lambda *a, **k: sent.append(a)
        r = T.tick(now=midnight + 1800, state_file=Path(d) / "a.json", alarm=al, token_home=d)
        ok("#5258 heavy reads before 00:00 UTC, light reads after: no alarm", r.get("rows") == 1_000 and not sent, (r, sent))
        r = T.tick(now=midnight, state_file=Path(d) / "b.json", alarm=al, token_home=d)
        ok("#5258 at the reset itself the window is positive and starts at 00:00 UTC", r["ok"] and windows[-1][0] == midnight and windows[-1][1] > midnight, (r, windows[-1]))
        buckets[midnight] = 4_600_000
        r = T.tick(now=midnight + 1800, state_file=Path(d) / "c.json", alarm=al, token_home=d)
        ok("#5258 heavy reads after the reset alarm and the text says since the reset", r["alarmed"] == 90 and "since the 00:00 UTC reset" in sent[-1][2], sent)
    finally: T.M.post = real_post
import alerts
with tempfile.TemporaryDirectory() as d:
    told, notes, pushes = [], [], []
    out = alerts.raise_alarm("D1-ROWS-READ", "d1-90", "D1 rows_read is 92 percent of the daily limit", path=Path(d) / "a.json", orch_state="live", health={}, tell=lambda t: told.append(t) or 0,
                             console=lambda t: notes.append(t) or True, phone=lambda t: pushes.append(t), digest_h=3, inspector=lambda t: 0, push=lambda *a, **k: pushes.append(a))
    ok("#2623 D1-ROWS-READ is instant (not held for the digest), told to the orchestrator and sent as a console/Dot notice", out == "notice" and len(told) == 1 and len(notes) == 1, (out, told, notes))
# #2684: the whole chain tick -> alerts.raise_alarm with FAKE senders: an over-limit reading reaches the console notice (Slack and Dot) and the orchestrator, not only the log line
with tempfile.TemporaryDirectory() as d:
    (Path(d) / "cf_read.token").write_text("FAKE-token-" + "x" * 20)
    notes2, told2 = [], []
    def al2(rule, subject, text, info=False, every=None):
        return alerts.raise_alarm(rule, subject, text, info, path=Path(d) / "a2.json", orch_state="live", health={}, tell=lambda t: told2.append(t) or 0,
                                  console=lambda t: notes2.append(t) or True, phone=lambda t: None, digest_h=3, inspector=lambda t: 0, push=lambda *a, **k: None)
    r = T.tick(now=1_796_000_000, state_file=Path(d) / "t2.json", alarm=al2, read=lambda: (4_700_000, 0), token_home=d)
    ok("#2684 over-limit reading: console notice (Slack and Dot) AND orchestrator message are sent, with the percent and the reset time",
       r["alarmed"] == 90 and len(notes2) == 1 and len(told2) == 1 and "94 percent" in notes2[0] and "02:00" in notes2[0] and notes2 == told2, (r, notes2, told2))
import console_mirror as CM
lines = []; CM.log = lines.append
class E503(urllib.error.HTTPError):
    def __init__(self): super().__init__("https://x/api/console/todos?a=1", 503, "x", {}, io.BytesIO(b'{"error":"D1 over limit KEYX ' + b"y" * 300 + b'"}'))
real = urllib.request.urlopen
def boom(req, timeout=None): raise E503()
urllib.request.urlopen = boom
try: code, _ = CM.http("GET", "https://x/api/console/todos?a=1", "KEYX")
finally: urllib.request.urlopen = real
ok("a 503 logs status, route, time, 200 chars of body, key hidden", code == 503 and len(lines) == 1 and "HTTP 503" in lines[0] and "D1 over limit" in lines[0] and "KEYX" not in lines[0] and " at 20" in lines[0] and len(lines[0]) < 400, lines)
# #3419: one line per full hour in the private log; an hour is never written twice; no token / unreadable = no line
with tempfile.TemporaryDirectory() as d:
    lf = Path(d) / "d1_hourly.log"; t1 = 1_796_000_000 + 2000           # some hour, 26 min in
    asked = []
    def rd(end, w): asked.append((end, w)); return (61_234, 56)
    l1 = T.hourly(now=t1, log_file=lf, read=rd)
    ok("hourly: writes ONE line for the last full hour, counts only", l1 and lf.read_text().splitlines() == [l1] and re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:00Z rows_read=61234 rows_written=56", l1) and asked == [((t1 - 900) // 3600 * 3600, 3600)], (l1, asked))
    lg = T.hourly(now=1_796_000_000 - 3200 + 7200 + 600, log_file=Path(d) / "lag.log", read=lambda e, w: (1, 1))
    ok("hourly: 10 min into an hour the hour that just ended is not read yet (analytics lag): the older hour is logged", lg and lg.startswith(time.strftime("%Y-%m-%dT%H:00Z", time.gmtime(1_796_000_000 - 3200))), lg)
    ok("hourly: the same hour is not written twice (no second read)", T.hourly(now=t1 + 600, log_file=lf, read=rd) is None and len(lf.read_text().splitlines()) == 1 and len(asked) == 1)
    l2 = T.hourly(now=t1 + 3600, log_file=lf, read=lambda e, w: (7, 0))
    ok("hourly: the next hour is a second line", l2 and len(lf.read_text().splitlines()) == 2 and l2.endswith("rows_read=7 rows_written=0"), l2)
    ok("hourly: an unreadable meter writes nothing", T.hourly(now=t1 + 7200, log_file=lf, read=lambda e, w: None) is None and len(lf.read_text().splitlines()) == 2)
    ok("hourly: no token = no line, no error", T.hourly(now=t1 + 7200, log_file=Path(d) / "n.log", token_home=d) is None and not (Path(d) / "n.log").exists())
# #5818: rows WRITTEN since the reset against the 100,000 a day write limit, at the same levels, apart from the reads
with tempfile.TemporaryDirectory() as d:
    (Path(d) / "cf_read.token").write_text("FAKE-token-" + "x" * 20)
    sent = []; al = lambda rule, subject, text, info=False, every=None: sent.append((rule, subject, text)) if rule != "D1-ROWS-BRAKE" else None; t0 = 1_796_083_200 + 3600
    def run(dt, rd, wr, w=lambda: []): return T.tick(now=t0 + dt, state_file=Path(d) / "w.json", alarm=al, read=lambda: (rd, wr), token_home=d, writers=w)
    r = run(0, 1000, 49_999); ok("#5818 under 50 percent of the write limit: no alarm", r["ok"] and not sent, (r, sent))
    r = run(3700, 1000, 50_000); ok("#5818 50 percent written, reads low: ONE write alarm", r["alarmed_written"] == 50 and r["alarmed"] is None and [s[:2] for s in sent] == [("D1-ROWS-WRITTEN", "d1w-50")], (r, sent))
    run(7400, 1000, 60_000); ok("#5818 same write level once a day", len(sent) == 1, sent)
    run(11100, 1000, 76_000, lambda: [("INSERT events", 60), ("DELETE con_waits", 20)]); ok("#5818 75 percent: its own alarm, and it names the top writers", len(sent) == 2 and sent[1][1] == "d1w-75" and "INSERT events 60%" in sent[1][2] and "DELETE con_waits 20%" in sent[1][2], sent)
    ok("#5818 the alarm never tells to stop the family saves, and the reset hour is right in summer too", "Never stop family saves" in sent[1][2] and "03:00 in summer" in sent[1][2], sent[1][2])
    def broken(): raise RuntimeError("x")
    run(14800, 4_600_000, 100_000, broken); ok("#5818 90 percent of both: two alarms, one each; unreadable writers never stop the alarm", [s[:2] for s in sent[2:]] == [("D1-ROWS-READ", "d1-90"), ("D1-ROWS-WRITTEN", "d1w-90")] and "100 percent" in sent[3][2] and "02:00" in sent[3][2], sent[2:])
    run(86400 + 3600, 1000, 90_000); ok("#5818 a new day alarms again", sent[-1][1] == "d1w-90" and len(sent) == 5, sent)
import alarm_names as AN
ok("#5818 D1-ROWS-WRITTEN is instant, a console notice and has its Hebrew name", "D1-ROWS-WRITTEN" in alerts.INSTANT_RULES and "D1-ROWS-WRITTEN" in alerts.NOTICE_RULES and "D1-ROWS-WRITTEN" in json.dumps([list(v) for v in vars(AN).values() if isinstance(v, dict)]))
# #5789: the daily database size alarm: 80 percent of the 500 MB of one database, the game database and each voice database
with tempfile.TemporaryDirectory() as d:
    sent = []; al = lambda rule, subject, text, info=False, every=None: sent.append((rule, subject, text)) if rule != "D1-ROWS-BRAKE" else None
    t0 = 1_796_000_000; sf = Path(d) / "z.json"
    size = lambda main, *v: (lambda: {"main": main, "voice": list(v), "limit": 500_000_000})
    r = T.size_tick(now=t0, state_file=sf, alarm=al, read=size(399_000_000, 100, 100)); ok("#5789 under 80 percent: no alarm", r["ok"] and not sent, (r, sent))
    ok("#5789 once a day after a good read", T.size_tick(now=t0 + 4000, state_file=sf, alarm=al, read=size(499_000_000)).get("skipped") == "gate" and not sent)
    r = T.size_tick(now=t0 + 86400, state_file=sf, alarm=al, read=size(400_000_000, 100, 460_000_000))
    ok("#5789 80 percent and more: one alarm per database that is over", [s[:2] for s in sent] == [("D1-SIZE", "d1-size-main"), ("D1-SIZE", "d1-size-voice2")] and "80 percent" in sent[0][2] and "92 percent" in sent[1][2], sent)
    sent.clear(); un = Path(d) / "n.json"
    for k in (0, 4000): r = T.size_tick(now=t0 + k, state_file=un, alarm=al, read=lambda: None)
    ok("#5789 unreadable sizes: a named error, ONE unknown line a day, tried again", r.get("error") == "size unreadable" and len(sent) == 1 and sent[0][0] == "D1-METER-UNKNOWN", (r, sent))
# #6052: a full database nothing more can leave alarms once, then only when it grew; a move that stands still gives its own warning
with tempfile.TemporaryDirectory() as d:
    sent = []; al = lambda rule, subject, text, info=False, every=None: sent.append((rule, subject, text)) if rule != "D1-ROWS-BRAKE" else None; t0 = 1_796_000_000
    def day(n, sf, pct, *v, **k):
        sent.clear(); T.size_tick(now=t0 + n * 86400, state_file=Path(d) / sf, alarm=al, read=lambda: {"main": pct * 5_000_000, "voice": [x * 5_000_000 for x in v], "limit": 500_000_000, **k}); return [s[1] for s in sent]
    got = [day(i, "a.json", 85, 10, next="tts:%02d" % i) for i in range(3)]; ok("#6052 clips still move out: the size alarm stays daily", got == [["d1-size-main"]] * 3, got)
    got = [day(i, "b.json", 85, 82, next=None) for i in range(4)]; ok("#6052 nothing more can move: one alarm per database, not every day", got == [["d1-size-main", "d1-size-voice1"], [], [], []], got)
    got = [day(4, "b.json", 89, 82, next=None), day(5, "b.json", 90, 82, next=None), day(6, "b.json", 90, 82, next=None)]; ok("#6052 it speaks again when the database grew by 5 points", got == [[], ["d1-size-main"], []], got)
    got = [day(7, "b.json", 70, 82, next=None), day(8, "b.json", 81, 82, next=None)]; ok("#6052 it speaks again after the database was under 80 percent", got == [[], ["d1-size-main"]], got)
    got = [day(i, "c.json", 85) for i in range(2)]; ok("#6052 a site that does not say what is left: daily, as before", got == [["d1-size-main"]] * 2, got)
    got = [day(i, "e.json", 50, next="tts:aa") for i in range(4)]; ok("#6052 the same clip waits for 2 days: a visible warning, each day until it moves", got == [[], [], ["voice-move"], ["voice-move"]] and sent[0][0] == "D1-MOVE" and "deploy.yml" in sent[0][2], (got, sent))
    got = [day(4, "e.json", 50, next="tts:bb"), day(5, "e.json", 50, next=None), day(9, "e.json", 50, next=None)]; ok("#6052 a move that goes on, or is done, gives no warning", got == [[], [], []], got)
ok("#6052 D1-MOVE is instant, a console notice and has its Hebrew name", "D1-MOVE" in alerts.INSTANT_RULES and "D1-MOVE" in alerts.NOTICE_RULES and "D1-MOVE" in json.dumps([list(v) for v in vars(AN).values() if isinstance(v, dict)]))
real = urllib.request.urlopen
asked = []
def fake_status(req, timeout=None): asked.append(req.full_url); return io.BytesIO(json.dumps({"ok": True, "size": {"main": 7, "voice": [], "limit": 500_000_000}}).encode())
urllib.request.urlopen = fake_status
try: got = T.site_size()
finally: urllib.request.urlopen = real
ok("#5789 the sizes come from the site's status?size=1", got["main"] == 7 and asked[0].endswith("/api/tts/status?size=1"), (got, asked))
ok("#5789 D1-SIZE is instant, a console notice and has its Hebrew name", "D1-SIZE" in alerts.INSTANT_RULES and "D1-SIZE" in alerts.NOTICE_RULES and "D1-SIZE" in json.dumps([list(v) for v in vars(AN).values() if isinstance(v, dict)]))
ok("#5789 the watchdog tick calls it", "DT.size_tick(alarm=alarm)" in (HERE / "watchdog.py").read_text(encoding="utf-8"))
# #6243: each account quota warns once at each threshold, even if D1 is unreadable.
with tempfile.TemporaryDirectory() as d:
    (Path(d) / "cf_read.token").write_text("FAKE")
    sf = Path(d) / "usage.json"
    midnight = calendar.timegm((2026, 12, 24, 0, 0, 0))
    notices = []
    def send(rule, subject, text, **kw):
        return alerts.raise_alarm(rule, subject, text, **kw, path=Path(d) / "alerts.json",
                                  now=now, orch_state="live", health={}, tell=lambda _: 0,
                                  console=lambda text: notices.append(text) or True)
    def run_usage(hour, requests, reads, writes, deletes, lists):
        global now
        now = midnight + hour * 3600
        def cloudflare(body, token):
            if "workersInvocationsAdaptive" in body["query"]:
                dataset, dimension = "workersInvocationsAdaptive", "scriptName"
                counts = {"console": 20000}
            elif "pagesFunctionsInvocationsAdaptiveGroups" in body["query"]:
                dataset, dimension = "pagesFunctionsInvocationsAdaptiveGroups", "scriptName"
                counts = {"game": requests - 20000}
            else:
                dataset, dimension = "kvOperationsAdaptiveGroups", "actionType"
                counts = {"read": reads, "write": writes, "delete": deletes, "list": lists}
            return 200, {"data": {"viewer": {"accounts": [{dataset: [
                {"dimensions": {dimension: name}, "sum": {"requests": count}}
                for name, count in counts.items()
            ]}]}}}
        T.tick(now=now, state_file=sf, alarm=send, token_home=d, read=lambda: None,
               usage_call=cloudflare)
    run_usage(1, 59999, 59999, 599, 599, 599)
    ok("#6243 all counts below 60 percent are quiet", not notices, notices)
    run_usage(2, 60000, 60000, 600, 600, 600)
    ok("#6243 Pages and Workers together trigger at 60 percent and show the split",
       len(notices) == 5 and all("60 percent" in t for t in notices)
       and "game 40,000" in notices[0] and "console 20,000" in notices[0], notices)
    run_usage(3, 80000, 80000, 800, 800, 800)
    ok("#6243 all five quotas warn again at 80 percent",
       len(notices) == 10 and all("80 percent" in t for t in notices[5:]), notices)
    run_usage(4, 85000, 85000, 850, 850, 850)
    ok("#6243 each threshold is sent once per UTC day", len(notices) == 10, notices)
    run_usage(24, 80000, 80000, 800, 800, 800)
    ok("#6243 after reset a jump to 80 percent sends only the highest threshold",
       len(notices) == 15 and all("crossed 80 percent" in t for t in notices[10:]), notices)
    run_usage(25, 79000, 79000, 790, 790, 790)
    ok("#6243 a lower reading after the 80 percent notice stays quiet", len(notices) == 15, notices)
# #6442 the database rows brake: at 70 percent of the daily rows read OR written the factory's own use slows until 00:00 UTC
T0 = 1_796_083_200 + 3600; RESET = 1_796_083_200 + 86400      # 01:00 UTC of a day, and its reset
def brake_env(d):
    (Path(d) / "cf_read.token").write_text("FAKE-token-" + "x" * 20)
    sent, pushed = [], []
    return sent, pushed, lambda rule, subject, text, info=False, every=None: sent.append((rule, subject, text))
def btick(d, at, r, w, al, pushed, st="b.json", push_ok=True, comments=None, readers=lambda: [("SELECT questions @abcd1234", 80)]):
    return T.tick(now=at, state_file=Path(d) / st, alarm=al, read=(lambda: None) if r is None else (lambda: (r, w)), token_home=d, readers=readers,
                  writers=lambda: [("INSERT events @abcd1234", 60)], push=lambda until: pushed.append(until) or push_ok, comments=comments or (lambda since: []))
ok("#6442 the brake's share is ONE config number in d1_budget.json", json.loads((HERE / "d1_budget.json").read_text(encoding="utf-8"))["brake"]["pct"] == 70 and T.BRAKE_PCT == 70)
with tempfile.TemporaryDirectory() as d:
    sent, pushed, al = brake_env(d); sf = Path(d) / "b.json"
    btick(d, T0, 3_450_000, 69_000, al, pushed)
    ok("#6442 69 percent: no brake", not pushed and T.rows_brake_until(T0 + 1, sf) is None and T.cf_tests_resume_at(T0 + 1, sf) is None)
    btick(d, T0 + 3600, 3_500_000, 0, al, pushed)
    ok("#6442 70 percent of the rows read: the console is told (ms of the reset) and the factory's jobs and tests wait", pushed == [RESET * 1000] and T.rows_brake_until(T0 + 3601, sf) == RESET and T.cf_tests_resume_at(T0 + 3601, sf) == RESET, pushed)
    btick(d, T0 + 7200, 3_600_000, 0, al, pushed); ok("#6442 the console is told once a day", len(pushed) == 1, pushed)
    ok("#6442 the brake ends by itself at the 00:00 UTC reset", T.rows_brake_until(RESET - 1, sf) == RESET and T.rows_brake_until(RESET, sf) is None and T.cf_tests_resume_at(RESET, sf) is None)
with tempfile.TemporaryDirectory() as d:
    sent, pushed, al = brake_env(d)
    btick(d, T0, 0, 70_000, al, pushed, push_ok=False)
    ok("#6442 70 percent of the rows written brakes too", pushed == [RESET * 1000] and T.rows_brake_until(T0 + 1, Path(d) / "b.json") == RESET, pushed)
    btick(d, T0 + 3600, None, None, al, pushed, push_ok=False); btick(d, T0 + 7200, None, None, al, pushed)
    ok("#6442 a console that did not answer is told again (also when the meter is unreadable then), the failure alarms once", len(pushed) == 3 and len([x for x in sent if x[1].startswith("d1-push-")]) == 1, (pushed, sent))
    btick(d, T0 + 10800, None, None, al, pushed); ok("#6442 after the console took it, no more pushes", len(pushed) == 3, pushed)
with tempfile.TemporaryDirectory() as d:
    sent, pushed, al = brake_env(d)
    btick(d, T0, None, None, al, pushed); btick(d, T0 + 3600, None, None, al, pushed)
    ok("#6442 an unreadable meter does not switch the brake on, and alarms once", not pushed and T.rows_brake_until(T0 + 3601, Path(d) / "b.json") is None and [x[0] for x in sent] == ["D1-METER-UNKNOWN"], (pushed, sent))
# the 75 percent alarm: top readers, open until a comment on the task, asked again every hour
def note(body, at, who="oren-study-bot[bot]"): return {"body": body, "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(at)), "user": {"login": who}}
with tempfile.TemporaryDirectory() as d:
    sent, pushed, al = brake_env(d); said = []; cm = lambda since: list(said)
    btick(d, T0, 3_750_000, 0, al, pushed, comments=cm)
    ok("#6442 75 percent: the alarm names the top readers and asks for a comment on the task", len(sent) == 1 and "SELECT questions @abcd1234 80%" in sent[0][2] and "#6442" in sent[0][2] and "D1-BRAKE:" in sent[0][2], sent)
    btick(d, T0 + 1800, 3_760_000, 0, al, pushed, comments=cm); ok("#6442 not asked again before 60 minutes", len(sent) == 1, sent)
    said += [note("D1-BRAKE: old news", T0 - 60), note("D1-BRAKE: forged", T0 + 1900, "stranger"), note("I looked at it", T0 + 1900)]
    btick(d, T0 + 3600, 3_770_000, 0, al, pushed, comments=cm)
    ok("#6442 no answer in 60 min = asked again (an older, untrusted or other comment is no answer)", len(sent) == 2 and sent[1][0] == "D1-ROWS-BRAKE" and "SELECT questions @abcd1234 80%" in sent[1][2], sent)
    btick(d, T0 + 7200, None, None, al, pushed, comments=cm)
    ok("#6442 and once an hour after that, also with an unreadable meter", len([x for x in sent if x[0] == "D1-ROWS-BRAKE"]) == 2 and sent[-1][1] != sent[1][1], sent)
    said.append(note("done.\nD1-BRAKE: closed the old chat windows", T0 + 7300))
    n = len(sent); btick(d, T0 + 10800, 3_800_000, 0, al, pushed, comments=cm); btick(d, T0 + 14400, 3_800_000, 0, al, pushed, comments=cm)
    ok("#6442 a comment that says what was done closes the alarm", len(sent) == n, sent[n:])
import alerts as AL
ok("#6442 the repeated ask reaches the orchestrator at once", "D1-ROWS-BRAKE" in AL.INSTANT_RULES)
# the top readers query
def readers_cf(body, tok):
    assert "sum_rowsRead_DESC" in body["query"]
    g = lambda q, n: {"dimensions": {"query": q, "databaseId": "abcd1234-ffff"}, "sum": {"rowsRead": n}}
    return 200, {"data": {"viewer": {"accounts": [{"d1QueriesAdaptiveGroups": [g("SELECT a,b FROM questions WHERE x='secret'", 75), g("select * from todos", 25)]}]}}}
with tempfile.TemporaryDirectory() as d:
    (Path(d) / "cf_read.token").write_text("FAKE-token-" + "x" * 20)
    ok("#6442 top readers: verb, table and database only", T.M.top_readers(d, call=readers_cf, now=T0) == [("SELECT questions @abcd1234", 75), ("SELECT todos @abcd1234", 25)], T.M.top_readers(d, call=readers_cf, now=T0))
# the daily health line
with tempfile.TemporaryDirectory() as d:
    sent, pushed, al = brake_env(d); sf = Path(d) / "b.json"
    ok("#6442 health line with no reading says so", "אין נתון" in T.health_line(T0, sf))
    btick(d, T0, 1_000_000, 30_000, al, pushed)
    ok("#6442 the daily health line shows rows read and written as a percent of the limit", "20%" in T.health_line(T0 + 60, sf) and "30%" in T.health_line(T0 + 60, sf), T.health_line(T0 + 60, sf))
    ok("#6442 yesterday's reading is not today's", "אין נתון" in T.health_line(RESET + 60, sf))
    real_home = T.home; T.home = lambda: Path(d)
    try:
        import health_act as HA
        (Path(d) / "d1_meter_tick.json").write_text(sf.read_text(encoding="utf-8"), encoding="utf-8")
        line = HA.daily_line({}, {}, T0 + 60, d)
        ok("#6442 the health daily line carries it", T.health_line(T0 + 60) in line and "20%" in line, line)
    finally: T.home = real_home
# the factory's database jobs wait while the brake is on, and run when it is off
import watchdog as WD
JOBS = (("game_health_tick", "game_health_tick"), ("journal_view_tick", "journal_view"), ("topics_tick", "topics"), ("console_state_tick", "console_state"))
real_brake, real_mods = T.rows_brake_until, {m: sys.modules.get(m) for _, m in JOBS}
def ran(fn, mod):
    sys.modules[mod] = None      # its import raises: reaching it shows
    try: getattr(WD, fn)(); return False
    except Exception: return True
try:
    sys.modules["d1_meter_tick"] = T
    T.rows_brake_until = lambda *a, **k: RESET
    ok("#6442 braked: the database jobs do not start", not any(ran(f, m) for f, m in JOBS), [f for f, m in JOBS if ran(f, m)])
    T.rows_brake_until = lambda *a, **k: None
    ok("#6442 not braked: they run", all(ran(f, m) for f, m in JOBS), [f for f, m in JOBS if not ran(f, m)])
finally:
    T.rows_brake_until = real_brake
    for m, v in real_mods.items():
        if v is None: sys.modules.pop(m, None)
        else: sys.modules[m] = v
# #6442 never slowed: the owner's answers (mirror, commands, to-do taps) and the game (its worker has no brake at all)
import inspect
ok("#6442 the jobs that carry the owner's answers never wait", not [f for f in ("console_tick", "console_now_tick", "todo_tick", "console_close_tick", "console_msgs_tick") if "rows_braked" in inspect.getsource(getattr(WD, f))])
game = [p for p in (HERE.parent.parent / "oren2" / "cf").glob("**/*") if p.suffix in (".js", ".py") and p.is_file()]      # game-tree-ok: nothing to check without it
ok("#6442 the game's saves and voice know nothing of the brake", not [p.name for p in game if any(w in p.read_text(encoding="utf-8", errors="replace") for w in ("conBrake", "rows_brake", "/api/console/brake"))])
print("RESULT d1_meter", "FAIL " + ", ".join(fails) if fails else "PASS"); sys.exit(1 if fails else 0)
