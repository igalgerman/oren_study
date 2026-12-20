#!/usr/bin/env python3
# CI test (#1069, G3 + G6 producer): the watchdog step `game_health_tick`. Fixture events, a fake events getter, a local fake Worker. No network, no play data.
# Run: python3 tools/runner/test_game_health_tick.py
import json, os, re, sys, tempfile, threading
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="ghtick-")
os.environ["OREN_TEST"] = "1"
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(ROOT / "tools"))
import game_health_tick as T, game_health as GH

MIN = 60_000
NOW = 1_700_000_000_000 + 10 * 3600_000
UNI = {"screens": ["sHome"], "items": [], "missions": [{"id": "m1", "gate": "always"}]}

def events():
    ev = []
    for n in range(6):
        t = NOW - 5 * 3600_000 + n * 3600_000
        ev += [{"sid": f"s{n}", "i": 1, "t": t, "k": "ss", "dev": "phone", "os": "Android", "br": "Chrome 1", "scw": 390, "sch": 844, "dpr": 3},
               {"sid": f"s{n}", "i": 2, "t": t + 1000, "k": "scr", "s": "sHome"}, {"sid": f"s{n}", "i": 3, "t": t + 2000, "k": "se", "dur": 90}]
    return ev

def fake_get(calls):
    def get(q):
        calls.append(q); return {"ev": events(), "next": None}
    return get

class Srv(BaseHTTPRequestHandler):
    seen = []
    def do_PUT(self):
        body = self.rfile.read(int(self.headers.get("content-length", 0)))
        Srv.seen.append((self.path, self.headers.get("x-admin-key"), json.loads(body)))
        self.send_response(200); self.end_headers(); self.wfile.write(b"{}")
    def log_message(self, *a): pass

def test_tick_writes_private_files_and_beat():
    with tempfile.TemporaryDirectory() as h:
        calls = []
        r = T.tick(now=NOW / 1000, home=h, get=fake_get(calls), uni=UNI, put=lambda *a, **k: 200)
        assert r["ok"] and r["new_sessions"] == 6
        d = Path(h) / "game_health"
        assert (d / "game_health.beat").read_text().strip() == str(int(NOW / 1000))      # the dead-man: written at the END of a successful tick
        assert (d / "sessions.jsonl").is_file() and (d / "conclusions.json").is_file()
        assert calls and calls[0]["from"] < calls[0]["to"]

def test_tick_gate_hourly_and_force():
    """#2623: the production D1 rows_read quota: at most one fetch an hour (was every 5 min), force still runs."""
    assert T.STEP_S >= 3600, T.STEP_S
    with tempfile.TemporaryDirectory() as h:
        calls = []
        T.tick(now=NOW / 1000, home=h, get=fake_get(calls), uni=UNI, put=lambda *a, **k: 200)
        n = len(calls)
        for later in (120, 301, 1800, 3599):
            assert T.tick(now=NOW / 1000 + later, home=h, get=fake_get(calls), uni=UNI, put=lambda *a, **k: 200)["skipped"] == "gate" and len(calls) == n, later
        assert T.tick(now=NOW / 1000 + 600, force=True, home=h, get=fake_get(calls), uni=UNI, put=lambda *a, **k: 200).get("ok") and len(calls) > n
        n = len(calls)
        assert T.tick(now=NOW / 1000 + 600 + 3601, home=h, get=fake_get(calls), uni=UNI, put=lambda *a, **k: 200).get("ok") and len(calls) > n

def test_fetch_window_is_at_most_24_hours():
    """#2623: the fetch asks for a narrow window (24 h, was 36 h), so each read scans fewer rows."""
    assert T.WINDOW_MS <= 24 * 3600 * 1000, T.WINDOW_MS
    with tempfile.TemporaryDirectory() as h:
        calls = []
        T.tick(now=NOW / 1000, home=h, get=fake_get(calls), uni=UNI, put=lambda *a, **k: 200)
        assert calls and all(NOW - q["from"] <= 24 * 3600 * 1000 for q in calls), calls      # the past side stays 24 h
        assert all(q["to"] - NOW <= T.FUTURE_MS <= 3600 * 1000 for q in calls), calls        # #4870: only a short future margin (fast device clocks; no rows live there normally)

def test_failed_fetch_writes_no_beat_and_never_raises():
    with tempfile.TemporaryDirectory() as h:
        def bad(q): raise OSError("down")
        r = T.tick(now=NOW / 1000, home=h, get=bad, uni=UNI, put=lambda *a, **k: 200)
        assert not r["ok"] and not (Path(h) / "game_health" / "game_health.beat").exists()    # a silent job must show as a stale beat

def test_failed_fetch_still_holds_the_hourly_gate():
    with tempfile.TemporaryDirectory() as h:
        calls = []
        def bad(q): calls.append(q); raise OSError("down")
        T.tick(now=NOW / 1000, home=h, get=bad, uni=UNI)
        T.tick(now=NOW / 1000 + 60, home=h, get=bad, uni=UNI)
        T.tick(now=NOW / 1000 + 301, home=h, get=bad, uni=UNI)
        T.tick(now=NOW / 1000 + 3599, home=h, get=bad, uni=UNI)
        assert len(calls) == 1, calls                                                           # one try per hour, not one per 60 s watchdog tick (#2623)
        T.tick(now=NOW / 1000 + 3601, home=h, get=bad, uni=UNI); assert len(calls) == 2

def test_no_key_and_test_mode_make_no_fetch():
    with tempfile.TemporaryDirectory() as h:
        assert T.tick(now=NOW / 1000, home=h, uni=UNI)["skipped"] == "test"                      # OREN_TEST is set in this file: watchdog tests never go to the network
        saved = os.environ.pop("OREN_TEST"); old = os.environ.pop("LOG_READ_KEY", None)
        try:
            T.playlog.ENV = Path(h) / "no.env"
            assert T.tick(now=NOW / 1000, home=h, uni=UNI)["skipped"] == "no key"
        finally:
            os.environ["OREN_TEST"] = saved
            if old: os.environ["LOG_READ_KEY"] = old

def test_page_is_put_at_most_hourly_and_weekly_snapshot_on_sunday_evening():
    with tempfile.TemporaryDirectory() as h:
        puts = []
        put = lambda page, week=None, **k: puts.append((page["overall"], week)) or 200
        T.tick(now=NOW / 1000, home=h, get=fake_get([]), uni=UNI, put=put)
        T.tick(now=NOW / 1000 + 600, home=h, get=fake_get([]), uni=UNI, put=put)
        assert len(puts) == 1, puts                                                            # 10 minutes later: not again
        T.tick(now=NOW / 1000 + 3700, home=h, get=fake_get([]), uni=UNI, put=put)
        assert len(puts) == 2
        # Sunday 20:00 Israel and after: ONE weekly snapshot per ISO week (2023-12-03 is a Sunday; Israel is UTC+2 in winter)
        import calendar
        sun = calendar.timegm((2023, 12, 3, 18, 5, 0))          # 20:05 Israel
        T.tick(now=sun, home=h, get=fake_get([]), uni=UNI, put=put)
        T.tick(now=sun + 400, home=h, get=fake_get([]), uni=UNI, put=put)
        weeks = [w for _, w in puts if w]
        assert len(weeks) == 1 and re.fullmatch(r"\d{4}-W\d{2}", weeks[0]), puts

def test_put_page_sends_the_parent_key_and_the_week():
    srv = HTTPServer(("127.0.0.1", 0), Srv); th = threading.Thread(target=srv.serve_forever, daemon=True); th.start()
    try:
        page = {"v": 1, "ts": 1, "overall": "g", "red": [], "sections": [], "trend": []}
        assert GH.put_page(page, key="PARENT", site=f"http://127.0.0.1:{srv.server_port}") == 200
        assert GH.put_page(page, week="2026-W49", key="PARENT", site=f"http://127.0.0.1:{srv.server_port}") == 200
        assert [(p, k) for p, k, _ in Srv.seen] == [("/api/log/health", "PARENT"), ("/api/log/health?week=2026-W49", "PARENT")]
        with tempfile.TemporaryDirectory() as h:
            assert GH.put_page(page, home=h, site="http://127.0.0.1:1") == 0          # no key file: nothing is sent
    finally: srv.shutdown()

def test_page_json_meets_the_worker_contract():
    """The Worker (oren2/cf/tools/make_worker.py PUT /api/log/health) accepts an object with a numeric ts, overall in g|y|r|n and arrays red / sections / trend."""
    with tempfile.TemporaryDirectory() as h:
        r = GH.analyze(events(), UNI, home=h, now=NOW, cfg={})
    p = r["page"]
    assert isinstance(p["ts"], (int, float)) and p["overall"] in "gyrn" and all(isinstance(p[k], list) for k in ("red", "sections", "trend"))
    for s in p["sections"]:
        assert set(s) == {"key", "title", "rows"} and all(set(x) <= {"id", "label", "c", "note"} and x["c"] in "gyrn" for x in s["rows"])
    assert [s["key"] for s in p["sections"]] == ["site", "errors", "coverage", "confusion", "content"]
    assert len(json.dumps(p)) < 200_000

def test_is_a_watchdog_step_and_privacy_listed():
    wd = (HERE / "watchdog.py").read_text(encoding="utf-8")
    assert re.search(r"def game_health_tick\(", wd) and '("game_health_tick", game_health_tick)' in wd, "game_health_tick is one step of watchdog.tick()"
    sys.path.insert(0, str(ROOT / "tools"))
    import test_no_playdata_to_github as P
    assert "tools/runner/game_health_tick.py" in P.STRICT and not P.check(ROOT)

def test_site_and_screen_walk_inputs_are_read_from_the_existing_state():
    with tempfile.TemporaryDirectory() as r:
        runs = Path(r); (runs / "health").mkdir()
        (runs / "health" / "state.json").write_text(json.dumps({"track": {"site_hist": [{"t": 1, "ok": True, "ttfb": 0.2, "ms": 0.9}]}, "metrics": {"G1": {"c": "g", "v": 3}}}), encoding="utf-8")
        site = T.read_site(runs)
        assert site["probes"][0]["ttfb"] == 0.2 and site["metrics"]["G1"]["c"] == "g"
        assert T.read_site(Path(r) / "nowhere") == {"probes": [], "metrics": {}}, "no #1068 state: grey, never a crash"
        cache = lambda *ctxs: {"deploys": {"o/game": [{"oid": "a", "ctx": c} for c in ctxs]}}
        st = lambda d: {"game-screens": {"state": "success", "description": d, "url": ""}}
        (runs / "gh_cache.json").write_text(json.dumps(cache({}, st("FAIL sQuiz,sMap"), st("PASS"))), encoding="utf-8")
        assert T.read_s5(runs) == ["sMap", "sQuiz"], "the newest commit that has the status counts"
        (runs / "gh_cache.json").write_text(json.dumps(cache(st("PASS"))), encoding="utf-8"); assert T.read_s5(runs) == []
        (runs / "gh_cache.json").write_text(json.dumps(cache({}, st("who knows"))), encoding="utf-8"); assert T.read_s5(runs) is None
        (runs / "gh_cache.json").write_text(json.dumps(cache({"deploy": {"state": "success"}})), encoding="utf-8"); assert T.read_s5(runs) is None
        (runs / "gh_cache.json").write_text(json.dumps(cache(st("FAIL ../../etc/passwd, a b"))), encoding="utf-8"); assert T.read_s5(runs) is None, "only ids"

def test_tick_hands_the_site_and_the_walk_to_the_engine():
    with tempfile.TemporaryDirectory() as h:
        seen = {}
        orig = GH.analyze
        GH.analyze = lambda ev, uni, **kw: (seen.update(kw), orig(ev, uni, **kw))[1]
        try:
            r = T.tick(now=NOW / 1000, force=True, home=h, get=fake_get([]), put=lambda page, week=None: 200, uni=UNI, site={"probes": [], "metrics": {}}, s5=["sQuiz"])
        finally: GH.analyze = orig
        assert r["ok"] and seen["s5_failed"] == ["sQuiz"] and seen["site"] == {"probes": [], "metrics": {}}

DAYMS = 86400_000

def probe_events(days_ago):
    t = NOW - days_ago * DAYMS
    return [{"sid": f"p{days_ago}", "i": 1, "t": t, "k": "ss", "auto": 1, "os": "Linux"}, {"sid": f"p{days_ago}", "i": 2, "t": t + 1000, "k": "scr", "s": "sHome"}]

def real_events(days_ago):
    t = NOW - days_ago * DAYMS
    return [{"sid": f"r{days_ago}", "i": 1, "t": t, "k": "ss", "dev": "phone", "os": "Android", "scw": 390, "sch": 844, "dpr": 3}, {"sid": f"r{days_ago}", "i": 2, "t": t + 1000, "k": "scr", "s": "sHome"}]

def get_of(ev): return lambda q: {"ev": ev, "next": None}

def p1(h):
    st = json.loads((Path(h) / "game_health" / "state.json").read_text())
    return st["checks"].get("P1"), [r["id"] for r in st["reds"]]

def test_p1_green_with_a_real_session_today():
    with tempfile.TemporaryDirectory() as h:
        assert T.tick(now=NOW / 1000, home=h, get=get_of(events() + probe_events(0)), uni=UNI, put=lambda *a, **k: 200)["ok"]
        assert p1(h) == ("g", [])

def test_p1_red_after_two_whole_days_only_bots_and_the_date_is_kept_across_ticks():
    """The tick window is 24 h: the last real day comes from the private presence.json, so a later tick with only probes still sees it.
    #3835: red after RED_DAYS WHOLE empty days (last real day 3 days back), as back_after_gap counts; no play with probes arriving is red on the page but is not in `reds` (no alarm)."""
    with tempfile.TemporaryDirectory() as h:
        T.tick(now=(NOW - 3 * DAYMS) / 1000, home=h, get=get_of(real_events(3)), uni=UNI, put=lambda *a, **k: 200)
        assert p1(h)[0] == "g"
        T.tick(now=(NOW - 2 * DAYMS) / 1000, home=h, get=get_of(probe_events(2)), uni=UNI, put=lambda *a, **k: 200)
        T.tick(now=(NOW - DAYMS) / 1000, home=h, get=get_of(probe_events(1)), uni=UNI, put=lambda *a, **k: 200)   # a later tick: its window holds only probes; 2 days since = one whole empty day short
        assert p1(h) == ("g", [])
        T.tick(now=NOW / 1000, home=h, get=get_of(probe_events(0)), uni=UNI, put=lambda *a, **k: 200)
        assert p1(h) == ("r", []), p1(h)   # still red on the page (checks) but not an alarm input (reds)
        pres = json.loads((Path(h) / "game_health" / "presence.json").read_text())
        assert set(pres) == {"first_seen", "last_real_day", "last_probe_day"} and all(len(str(v)) == 10 for v in pres.values())   # dates only

def test_p1_grey_not_red_on_a_young_store_with_no_real_session():
    with tempfile.TemporaryDirectory() as h:
        T.tick(now=NOW / 1000, home=h, get=get_of(probe_events(0)), uni=UNI, put=lambda *a, **k: 200)
        assert p1(h) == ("n", [])   # first tick ever: too early to call it, never a false alarm

def _p1_alarms(ev):
    import game_health_act as ACT
    with tempfile.TemporaryDirectory() as h:
        d = Path(h) / "game_health"; d.mkdir(parents=True, exist_ok=True)
        (d / "presence.json").write_text(json.dumps({"first_seen": "2020-01-01", "last_real_day": "2020-01-02", "last_probe_day": None}))
        pages = []
        T.tick(now=NOW / 1000, home=h, get=get_of(ev), uni=UNI, put=lambda page, week=None, **k: pages.append(page) or 200)
        got = []
        ACT.run(now=NOW / 1000, home=h, alarm=lambda rule, subject, text, **kw: got.append(text), filer=lambda c: ("created", None), actions={})
        return got, p1(h), [r["id"] for r in pages[0]["red"]]

def test_p1_logging_broken_reaches_the_alarm_ladder():   # #3835: an alarm for logging_broken (no probe arrives: there is an action, look at the logging)
    got, p, page_red = _p1_alarms([])
    assert p[0] == "r" and page_red == ["P1"] and got == ["game health P1 red; no automatic action and nothing to file"], (got, p)

def test_p1_no_play_sends_no_alarm_but_stays_red_on_the_page():   # #3835: nobody played, nothing to do
    got, p, page_red = _p1_alarms(probe_events(0))
    assert p == ("r", []) and page_red == ["P1"] and got == [], (got, p, page_red)

def test_back_note_goes_to_the_orchestrator_once_per_episode_through_the_tick():   # #3390
    sent = []; tell = lambda t: sent.append(t) or True
    with tempfile.TemporaryDirectory() as h:
        for k, ev in ((4, real_events(4)), (2, probe_events(2)), (1, probe_events(1)), (0, real_events(0)), (0.5, probe_events(0))):
            T.tick(now=(NOW - k * DAYMS) / 1000, home=h, get=get_of(ev), uni=UNI, put=lambda *a, **k2: 200, tell=tell, force=True)
        assert sent == ["real play is back, run the play review with the seen-in-play list"], sent

def test_note_that_cannot_be_delivered_raises_one_alarm_after_the_limit():   # #3390
    got = []; tried = []
    with tempfile.TemporaryDirectory() as h:
        T.tick(now=(NOW - 4 * DAYMS) / 1000, home=h, get=get_of(real_events(4)), uni=UNI, put=lambda *a, **k2: 200, tell=lambda t: True, force=True)
        for k in range(T.GP.NOTE_TRIES + 3):
            T.tick(now=(NOW - 0.2 * DAYMS + k * 300_000) / 1000, home=h, get=get_of(real_events(0) if k == 0 else []), uni=UNI, put=lambda *a, **k2: 200,
                   tell=lambda t: tried.append(t) and False, alarm=lambda rule, subject, text, **kw: got.append((rule, subject, text)), force=True)
        assert len(tried) == T.GP.NOTE_TRIES, len(tried)
        assert len(got) == 1 and got[0][1] == "game:seen-in-play-note" and "play review" in got[0][2], got

def rows_get(rows, calls, top=True):
    """#4886 a fake /api/log/raw over rows (id, [events]): since=<id> gives only the rows after it and the answer carries top (an older worker: top=False, since ignored)."""
    def get(q):
        calls.append(dict(q)); sv = q.get("since") if top else None
        R = [r for r in rows if sv is None or r[0] > sv]
        ev = [e for _, L in R for e in L if q["from"] <= e["t"] < q["to"]]
        return {"ev": ev, "next": None, **({"top": max([sv] + [r[0] for r in R])} if sv is not None else {})}
    return get

def sess(sid, t): return [{"sid": sid, "i": 1, "t": t, "k": "ss", "dev": "phone"}, {"sid": sid, "i": 2, "t": t + 1000, "k": "scr", "s": "sHome"}]

def test_hourly_tick_reads_only_the_new_rows_and_keeps_its_24_hours():   # #4886 D1 rows_read: no re-read of the whole 24 h window every hour
    seen = []; real = T.GH.analyze
    T.GH.analyze = lambda ev, *a, **k: (seen.append(sorted({e["sid"] for e in ev})), real(ev, *a, **k))[1]
    try:
        with tempfile.TemporaryDirectory() as h:
            rows, calls = [(1, sess("a", NOW - 20 * 3600_000)), (2, sess("b", NOW - 3600_000))], []
            T.tick(now=NOW / 1000, home=h, get=rows_get(rows, calls), uni=UNI, put=lambda *a, **k: 200)
            assert calls[-1].get("since") == 0 and seen[-1] == ["a", "b"], (calls, seen)
            rows.append((3, sess("c", NOW + 1800_000)))
            T.tick(now=NOW / 1000 + 3601, home=h, get=rows_get(rows, calls), uni=UNI, put=lambda *a, **k: 200)
            assert calls[-1].get("since") == 2 and seen[-1] == ["a", "b", "c"], (calls[-1], seen[-1])      # only row 3 is read; a and b come from the private copy
            T.tick(now=NOW / 1000 + 5 * 3600, home=h, get=rows_get(rows, calls), uni=UNI, put=lambda *a, **k: 200)
            assert calls[-1].get("since") == 3 and seen[-1] == ["b", "c"], (calls[-1], seen[-1])           # a is now older than 24 h: dropped
    finally: T.GH.analyze = real

def test_an_event_from_a_fast_device_clock_is_not_lost():   # #4870: its row id moves top forward, so it must be in the read that moves top
    seen = []; real = T.GH.analyze
    T.GH.analyze = lambda ev, *a, **k: (seen.append(sorted({e["sid"] for e in ev})), real(ev, *a, **k))[1]
    try:
        with tempfile.TemporaryDirectory() as h:
            rows, calls = [(1, sess("a", NOW - 3600_000)), (2, sess("f", NOW + 10 * 60_000))], []      # f: the device clock runs 10 min fast
            T.tick(now=NOW / 1000, home=h, get=rows_get(rows, calls), uni=UNI, put=lambda *a, **k: 200)
            T.tick(now=NOW / 1000 + 3601, home=h, get=rows_get(rows, calls), uni=UNI, put=lambda *a, **k: 200)
            assert "f" in seen[-1], seen
    finally: T.GH.analyze = real

def test_an_older_worker_without_top_gets_the_whole_window_and_no_duplicates():
    seen = []; real = T.GH.analyze
    T.GH.analyze = lambda ev, *a, **k: (seen.append(len(ev)), real(ev, *a, **k))[1]
    try:
        with tempfile.TemporaryDirectory() as h:
            rows, calls = [(1, sess("a", NOW - 3600_000))], []
            T.tick(now=NOW / 1000, home=h, get=rows_get(rows, calls, top=False), uni=UNI, put=lambda *a, **k: 200)
            T.tick(now=NOW / 1000 + 3601, home=h, get=rows_get(rows, calls, top=False), uni=UNI, put=lambda *a, **k: 200)
            assert seen == [2, 2], seen
    finally: T.GH.analyze = real

if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn): fn()
    print("ok: game health tick")
