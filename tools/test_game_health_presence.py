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

# ---- #3390: ONE "real play is back" note per episode (fake clock, fake send) ----
def at(now, sid, auto=False):
    """a session that starts at the fake clock `now` (ms)"""
    ss = {"sid": sid, "i": 1, "t": now, "k": "ss", "os": "Android", "dpr": 3, "scw": 390, "sch": 844}
    if auto: ss["auto"] = 1
    return [ss, {"sid": sid, "i": 2, "t": now + 5000, "k": "scr", "s": "sHome"}]

def _tick(home, ev, now, sent, ok=True):
    def tell(t): sent.append(t); return ok
    return GP.update(home, ev, now, tell=tell)

def test_back_note_once_per_episode_with_fake_clock():
    import tempfile
    sent = []; T = NOW - 10 * DAY
    with tempfile.TemporaryDirectory() as h:
        _tick(h, at(T, "a"), T, sent)                                                  # day 0: real play, green
        _tick(h, [], T + DAY, sent)                                                    # day 1: one day gap, green
        _tick(h, [], T + 2 * DAY, sent)                                                # day 2: two days without real play: red, episode opens
        _tick(h, at(T + 3 * DAY, "p", auto=True), T + 3 * DAY, sent)                   # day 3: probes only, still red
        assert sent == []
        r = _tick(h, at(T + 4 * DAY, "c"), T + 4 * DAY, sent)                          # day 4: real play is back: ONE note
        assert r["c"] == "g" and sent == [GP.BACK_NOTE], (r, sent)
        _tick(h, at(T + 4 * DAY + 3600_000, "d"), T + 4 * DAY + 3600_000, sent)
        _tick(h, [], T + 4 * DAY + 7200_000, sent)
        assert len(sent) == 1, "the same episode never notes twice"
        _tick(h, [], T + 6 * DAY, sent); assert len(sent) == 1                         # a new gap: red again, still no note
        _tick(h, at(T + 7 * DAY, "e"), T + 7 * DAY, sent)
        assert len(sent) == 2, "a second episode notes once more"

def test_one_day_gap_never_notes():
    import tempfile
    sent = []; T = NOW - 5 * DAY
    with tempfile.TemporaryDirectory() as h:
        _tick(h, at(T, "a"), T, sent); _tick(h, at(T + DAY, "b"), T + DAY, sent); _tick(h, at(T + 2 * DAY + 2 * DAY // 3, "c"), T + 2 * DAY + 2 * DAY // 3, sent)
        assert sent == []

def test_young_install_is_grey_and_does_not_open_an_episode():
    import tempfile
    sent = []
    with tempfile.TemporaryDirectory() as h:
        r = _tick(h, [], NOW, sent); assert r["c"] == "n"
        _tick(h, at(NOW + 3600_000, "a"), NOW + 3600_000, sent); assert sent == []

def test_failed_send_is_retried_next_tick_then_once():
    import tempfile
    sent = []; T = NOW - 10 * DAY
    with tempfile.TemporaryDirectory() as h:
        _tick(h, at(T, "a"), T, sent); _tick(h, [], T + 2 * DAY, sent)
        _tick(h, at(T + 3 * DAY, "c"), T + 3 * DAY, sent, ok=False); assert len(sent) == 1       # tried, not delivered
        _tick(h, [], T + 3 * DAY + 3600_000, sent, ok=True); assert len(sent) == 2              # delivered on the next tick
        _tick(h, [], T + 3 * DAY + 7200_000, sent); assert len(sent) == 2

def test_note_text_and_state_hold_dates_and_flags_only():
    import tempfile, json
    assert GP.BACK_NOTE == "real play is back, run the play review with the seen-in-play list"
    with tempfile.TemporaryDirectory() as h:
        _tick(h, at(NOW, "a"), NOW, []); st = json.loads((Path(h) / "game_health" / "presence.json").read_text())
        assert set(st) <= {"first_seen", "last_real_day", "last_probe_day", "gap"} and all(v is None or len(str(v)) == 10 for v in st.values()), st

if __name__ == "__main__":
    n = 0
    for k, f in sorted(globals().items()):
        if k.startswith("test_"): f(); n += 1
    print(f"ok {n} tests")
