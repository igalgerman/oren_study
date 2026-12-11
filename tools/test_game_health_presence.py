#!/usr/bin/env python3
# CI test (#3123): days since the last real (non-automated) session; red at 2 days; probe sessions told apart from no play. Fixture events only.
# Run: python3 tools/test_game_health_presence.py
import sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools")); sys.path.insert(0, str(ROOT / "tools" / "runner"))
import game_health_presence as GP

DAY = 86400_000
NOW = int(time.mktime((2026, 12, 9, 12, 0, 0, 0, 0, -1)) * 1000)

def sess(sid, days_ago, auto=False):
    t = NOW - days_ago * DAY
    ss = {"sid": sid, "i": 1, "t": t, "k": "ss", "os": "Android", "dpr": 3, "scw": 390, "sch": 844}
    if auto: ss["auto"] = 1
    return [ss, {"sid": sid, "i": 2, "t": t + 5000, "k": "scr", "s": "sHome"}]

def test_real_session_today_is_green():
    r = GP.presence(sess("a", 0) + sess("b", 0, auto=True), NOW)
    assert r["c"] == "g" and r["days_since"] == 0 and r["last_real_day"] == "2026-12-09" and r["probes_arriving"] is True

def test_two_days_only_bots_is_red_with_date_only():
    ev = sess("a", 3) + sess("b", 1, auto=True) + sess("c", 0, auto=True)
    r = GP.presence(ev, NOW)
    assert r["c"] == "r" and r["days_since"] == 3 and r["last_real_day"] == "2026-12-06"
    assert r["probes_arriving"] is True and r["verdict"] == "no_play"
    assert set(r) == {"c", "days_since", "last_real_day", "probes_arriving", "verdict"}   # no counts, no play data

def test_one_day_gap_is_not_red():
    r = GP.presence(sess("a", 1) + sess("b", 0, auto=True), NOW)
    assert r["c"] == "g" and r["days_since"] == 1

def test_no_sessions_at_all_is_red_logging_unknown():
    r = GP.presence([], NOW)
    assert r["c"] == "r" and r["last_real_day"] is None and r["probes_arriving"] is False and r["verdict"] == "logging_broken"

def test_no_real_no_probe_recent_is_logging_broken_but_dated():
    r = GP.presence(sess("a", 5), NOW)
    assert r["c"] == "r" and r["verdict"] == "logging_broken" and r["last_real_day"] == "2026-12-04"

def test_bot_flag_on_event_is_not_real():
    ev = sess("a", 0); ev[1]["bot"] = 1
    assert GP.presence(ev, NOW)["c"] == "r"

def test_exactly_two_days_is_the_red_boundary():
    r = GP.presence(sess("a", 2) + sess("b", 0, auto=True), NOW)
    assert r["c"] == "r" and r["days_since"] == 2 and r["verdict"] == "no_play"

def test_main_missing_day_files_are_unknown_not_logging_broken(monkeypatch=None):
    import tempfile, io, contextlib
    with tempfile.TemporaryDirectory() as h:
        GP.playlog.HOME = Path(h)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf): rc = GP.main([])
        assert rc == 0 and "P1 n" in buf.getvalue() and "logging_broken" not in buf.getvalue()

def test_zoomed_out_pc_session_is_real():  # #3387
    t = NOW
    ss = {"sid": "z", "i": 1, "t": t, "k": "ss", "os": "Windows", "plat": "Win32", "dpr": 0.5, "scw": 1280, "sch": 720, "vw": 2400, "vh": 1300}
    r = GP.presence([ss, {"sid": "z", "i": 2, "t": t + 5000, "k": "scr", "s": "sHome"}], NOW)
    assert r["c"] == "g" and r["last_real_day"] == "2026-12-09" and r["probes_arriving"] is False, r

def test_adult_tryout_is_not_kid_play():  # #3388
    ad = sess("ad", 0)
    for e in ad: e["ad"] = 1
    r = GP.presence(ad + sess("old", 3), NOW)
    assert r["c"] == "r" and r["last_real_day"] == "2026-12-06" and r["verdict"] == "no_play", r   # only an adult played today: no kid play, but events arrive
    assert GP.presence(ad + sess("kid", 0), NOW)["c"] == "g"

if __name__ == "__main__":
    n = 0
    for k, f in sorted(globals().items()):
        if k.startswith("test_"): f(); n += 1
    print(f"ok {n} tests")
