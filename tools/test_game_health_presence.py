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

def test_red_only_after_red_days_whole_days_of_no_play():   # #3835: the same rule as back_after_gap (whole empty days between the last real day and today)
    short = GP.presence(sess("a", GP.RED_DAYS) + sess("b", 0, auto=True), NOW)   # play 2 days ago: only 1 whole empty day (yesterday) = one day short
    assert short["c"] == "g" and short["days_since"] == GP.RED_DAYS and short["verdict"] == "ok", short
    full = GP.presence(sess("a", GP.RED_DAYS + 1) + sess("b", 0, auto=True), NOW)   # play 3 days ago: 2 whole empty days = red
    assert full["c"] == "r" and full["days_since"] == GP.RED_DAYS + 1 and full["verdict"] == "no_play", full

def test_presence_and_back_after_gap_agree_on_a_gap():   # #3835
    old = "2026-12-01"; d0 = int(time.mktime((2026, 12, 1, 12, 0, 0, 0, 0, -1)) * 1000)
    for gap in range(1, 7):   # `gap` days between the last real day and the day looked at
        red = GP.presence(at(d0, "a") + at(d0 + gap * DAY, "z", auto=True), d0 + gap * DAY)["c"] == "r"   # today = old + gap, nothing real since old
        back = GP.back_after_gap(old, at(d0 + gap * DAY, "b")) is not None                               # real play on old + gap
        assert red == back, (gap, red, back)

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

# ---- #3390: ONE "real play is back" note per episode (fake clock, fake send) ----
def at(now, sid, auto=False):
    """a session that starts at the fake clock `now` (ms)"""
    ss = {"sid": sid, "i": 1, "t": now, "k": "ss", "os": "Android", "dpr": 3, "scw": 390, "sch": 844}
    if auto: ss["auto"] = 1
    return [ss, {"sid": sid, "i": 2, "t": now + 5000, "k": "scr", "s": "sHome"}]

def _tick(home, ev, now, sent, ok=True):
    def tell(t): sent.append(t); return ok
    return GP.update(home, ev, now, tell=tell)

def mid(day, hh=0, mm=5):
    """a fake clock: ms of HH:MM local time on the date `day` (2026-12-DD)"""
    return int(time.mktime((2026, 12, day, hh, mm, 0, 0, 0, -1)) * 1000)

def _store(): 
    import tempfile; return tempfile.TemporaryDirectory()

def test_back_note_once_per_episode_with_fake_clock():
    sent = []
    with _store() as h:
        _tick(h, at(mid(1, 10), "a"), mid(1, 10), sent)                                # day 1: real play, green
        _tick(h, [], mid(2), sent)                                                     # day 2 00:05: no play yet
        _tick(h, [], mid(3), sent)                                                     # day 3 00:05: two days without play: red, no note while red
        _tick(h, at(mid(4, 9), "p", auto=True), mid(4, 9), sent)                       # day 4: probes only, still red
        assert sent == []
        r = _tick(h, at(mid(5, 9), "c"), mid(5, 9), sent)                              # day 5: real play is back after days 2, 3, 4: ONE note
        assert r["c"] == "g" and r["back"] and sent == [GP.BACK_NOTE], (r, sent)
        _tick(h, at(mid(5, 10), "d"), mid(5, 10), sent); _tick(h, [], mid(5, 11), sent)
        assert len(sent) == 1, "the same episode never notes twice"
        _tick(h, [], mid(7), sent); assert len(sent) == 1                              # a new gap: red again, still no note
        _tick(h, at(mid(8, 9), "e"), mid(8, 9), sent)                                  # days 6 and 7 empty, play on day 8
        assert len(sent) == 2, "a second episode notes once more"

def test_one_day_gap_never_notes_even_with_a_tick_at_00_05_of_day_2():
    import json
    sent = []
    with _store() as h:
        _tick(h, at(mid(1, 10), "a"), mid(1, 10), sent)                                # day 1 real play
        _tick(h, [], mid(3), sent)                                                     # day 3 00:05: the check is red already (days_since 2), but only ONE whole day (day 2) was empty
        _tick(h, [], mid(3, 6), sent)
        _tick(h, at(mid(3, 15), "b"), mid(3, 15), sent)                                # play later on day 3
        assert sent == [], sent
        assert json.loads((Path(h) / "game_health" / "presence.json").read_text()).get("note_due") is None

def test_pc_off_for_the_whole_gap_still_notes_once_on_the_first_tick_back():
    sent = []
    with _store() as h:
        _tick(h, at(mid(1, 10), "a"), mid(1, 10), sent)
        _tick(h, at(mid(6, 9), "b"), mid(6, 9), sent)                                  # no tick ran on days 2-5; play is back on day 6
        assert sent == [GP.BACK_NOTE], sent
        _tick(h, [], mid(6, 10), sent); assert len(sent) == 1

def test_young_install_is_grey_and_does_not_open_an_episode():
    sent = []
    with _store() as h:
        r = _tick(h, [], NOW, sent); assert r["c"] == "n"
        _tick(h, at(NOW + 3600_000, "a"), NOW + 3600_000, sent); assert sent == []

def test_failed_send_is_retried_next_tick_then_once():
    sent = []
    with _store() as h:
        _tick(h, at(mid(1, 10), "a"), mid(1, 10), sent)
        _tick(h, at(mid(5, 9), "c"), mid(5, 9), sent, ok=False); assert len(sent) == 1       # tried, not delivered
        r = _tick(h, [], mid(5, 10), sent, ok=True); assert len(sent) == 2 and not r["note_failed"]   # delivered on the next tick
        _tick(h, [], mid(5, 11), sent); assert len(sent) == 2

def test_failed_send_stops_after_the_limit_and_flags_it_once():
    sent = []; flags = []
    with _store() as h:
        _tick(h, at(mid(1, 10), "a"), mid(1, 10), sent)
        for k in range(GP.NOTE_TRIES + 3):
            r = _tick(h, at(mid(5, 9), "c") if k == 0 else [], mid(5, 9) + k * 300_000, sent, ok=False); flags.append(r["note_failed"])
        assert len(sent) == GP.NOTE_TRIES, len(sent)                                    # no try beyond the limit
        assert flags.count(True) == 1 and flags[GP.NOTE_TRIES - 1] is True, flags       # the alarm flag is raised once, on the last try

def test_note_text_and_state_hold_dates_and_flags_only():
    import json
    assert GP.BACK_NOTE == "real play is back, run the play review with the seen-in-play list"
    with _store() as h:
        _tick(h, at(mid(1, 10), "a"), mid(1, 10), [])
        _tick(h, at(mid(6, 9), "b"), mid(6, 9), [], ok=False)                            # a pending note: its day and the try count
        st = json.loads((Path(h) / "game_health" / "presence.json").read_text())
        assert set(st) <= {"first_seen", "last_real_day", "last_probe_day", "note_due", "note_tries"} and all(v is None or isinstance(v, int) or len(str(v)) == 10 for v in st.values()), st

def test_real_days_leaves_adult_out():  # #3388
    ad = sess("ad", 0)
    for e in ad: e["ad"] = 1
    assert GP.real_days(ad + sess("k", 2)) == [GP.day_of(NOW - 2 * DAY)]

if __name__ == "__main__":
    n = 0
    for k, f in sorted(globals().items()):
        if k.startswith("test_"): f(); n += 1
    print(f"ok {n} tests")
