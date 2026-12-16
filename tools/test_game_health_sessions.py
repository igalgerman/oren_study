#!/usr/bin/env python3
# CI test (#1069, build issue G3): the per-session analyzer. Fixture days only, no network, no play data. Run: python3 tools/test_game_health_sessions.py
# Row per finished session, every flag, a session cut by a missing `se`, the finished-session rule, an idempotent re-run, rollup rows.
import json, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools")); sys.path.insert(0, str(ROOT / "tools" / "runner"))
import game_health_sessions as GS, playlog

T0 = 1_700_000_000_000
MIN = 60_000

class Day:
    """Builds one session's events with a running clock."""
    def __init__(self, sid, t=T0, **ss):
        self.sid, self.t, self.i, self.ev = sid, t, 0, []
        self.add("ss", dev="phone", os="Android", br="Chrome 120", net="4g", scw=390, sch=844, dpr=3, **ss)
    def add(self, k, dt=1500, **kw):
        self.t += dt; self.i += 1
        self.ev.append({"sid": self.sid, "i": self.i, "t": self.t, "k": k, **kw}); return self
    def end(self, dur=120): return self.add("se", dur=dur)

def rows_of(*days, now=None, dead_ends=()):
    ev = [e for d in days for e in d.ev]
    now = now or (max(e["t"] for e in ev) + 5 * MIN)
    return GS.analyze(ev, now, dead_ends)

def test_playlog_sessions_groups_and_sorts():
    S = playlog.sessions([{"sid": "a", "t": 5, "i": 1}, {"sid": "b", "t": 1, "i": 1}, {"sid": "a", "t": 2, "i": 2}])
    assert sorted(S) == ["a", "b"] and [e["t"] for e in S["a"]] == [2, 5]

def test_row_counts_and_fields():
    d = Day("s1")
    d.add("scr", s="sHome").add("mis", m="m1", lv="l1", s="sQuiz").add("q", q="a", m="m1").add("ans", q="a", ok=1, m="m1")
    d.add("q", q="b", m="m1").add("ans", q="b", ok=0, m="m1").add("help", h="hint").add("mdone", m="m1").add("mis", m="m2").add("mskip", m="m2").add("mis", m="m3").add("mleft", m="m3")
    d.add("retry", what="save", n=1).add("err", msg="x", at="a:1:1", s="sHome").end(200)
    r = rows_of(d)["sessions"]
    assert len(r) == 1
    x = r[0]
    assert x["sid"] == "s1" and x["dev"] == "phone" and x["os"] == "Android" and x["br"] == "Chrome 120" and x["net"] == "4g"
    assert (x["dur_s"], x["screens"], x["mis_started"], x["mis_done"], x["mis_skip"], x["mis_left"]) == (200, 1, 3, 1, 1, 1)
    assert (x["q"], x["ans_ok"], x["ans_wrong"], x["help"], x["errs"], x["retries"]) == (2, 1, 1, 1, 1, 1)
    assert set(x) >= {"sid", "day", "dev", "os", "br", "net", "dur_s", "screens", "mis_started", "mis_done", "mis_skip", "mis_left", "q", "ans_ok", "ans_wrong", "help", "idle", "silent_waits", "errs", "retries", "flags"}

def test_zoomed_out_pc_session_counts_as_real():  # #3387
    d = Day("zo")
    d.ev[0].update(dev="desktop", os="Windows", plat="Win32", scw=1280, sch=720, vw=2400, vh=1300, dpr=0.5)
    d.add("mis", m="m1").end()
    r = rows_of(d)
    assert len(r["sessions"]) == 1 and r["sessions"][0]["dev"] == "PC", r

def test_flags_each():
    a = Day("err").add("scr", s="sHome").add("mis", m="m1").add("err", msg="x", at="f:1:1", s="sHome").end()
    b = Day("voice").add("scr", s="sHome").add("mis", m="m1").add("au", ev="missing", src="google", sn="s1").end()
    c = Day("stuck").add("scr", s="sHome").add("mis", m="m1").add("q", q="a", m="m1").add("idle", ms=30000, q="a").add("idle", ms=30000, q="a").end()
    e = Day("bounce")
    for _ in range(2): e.add("scr", s="sA", dt=1000).add("scr", s="sB", dt=1000).add("scr", s="sA", dt=1000)
    e.add("mis", m="m1").end()
    f = Day("short").add("scr", s="sHome").end(30)
    g = Day("ok").add("scr", s="sHome").add("mis", m="m1").add("au", ev="missing", src="google", sn="s1").add("au", ev="play", src="google", sn="s2").end(300)
    out = {x["sid"]: set(x["flags"]) for x in rows_of(a, b, c, e, f, g)["sessions"]}
    assert "error" in out["err"] and "silent_voice" in out["voice"] and "stuck" in out["stuck"] and "bounce" in out["bounce"] and "short" in out["short"]
    assert out["ok"] == set(), out["ok"]   # a voice miss followed by a play is not a silent wait
    assert "short" not in out["err"]       # it ran a mission

def test_dead_end_flag_and_rollup():
    d = Day("d1").add("scr", s="sHome").add("scr", s="sQuiz", dt=5000).end()   # ends on sQuiz
    r = rows_of(d, dead_ends={"sQuiz"})
    assert "dead_end" in r["sessions"][0]["flags"]
    roll = {(x["kd"], x["id"]): x for x in r["rollup"]}
    assert roll[("scr", "sQuiz")]["dead"] == 1 and roll[("scr", "sHome")]["dead"] == 0 and roll[("scr", "sHome")]["n"] == 1

def test_finished_rule_and_cut_session():
    d = Day("open").add("scr", s="sHome")           # no se
    assert rows_of(d, now=d.t + 10 * MIN)["sessions"] == []                      # 10 minutes quiet: still running
    cut = rows_of(d, now=d.t + 31 * MIN)["sessions"]
    assert len(cut) == 1 and cut[0]["sid"] == "open" and cut[0]["dur_s"] >= 1   # 31 minutes quiet: finished without se
    e = Day("se").add("scr", s="sHome").end()
    assert len(rows_of(e, now=e.t + 1)["sessions"]) == 1                          # an se ends it at once

def test_automated_sessions_are_left_out():
    d = Day("bot", auto=1).add("scr", s="sHome").end()
    assert rows_of(d)["sessions"] == []

def test_adult_tryout_sessions_are_left_out():  # #3895 (#3388)
    d = Day("adult").add("scr", s="sHome").add("mis", m="m1", ad=1).end()
    k = Day("kid").add("scr", s="sHome").add("mis", m="m1").end()
    assert [r["sid"] for r in rows_of(d, k)["sessions"]] == ["kid"]

def _pc(sid, os_, plat):
    d = Day(sid).add("scr", s="sHome").add("retry", what="save", n=1).end()
    d.ev[0].update(os=os_, plat=plat, dev="desktop", scw=1920, sch=1080, dpr=1); return d

def test_scripted_browser_with_a_mismatched_platform_is_left_out():
    # #2173 E2 fired on desktop browsers that call themselves Windows while navigator.platform says Linux (a scripted browser with a spoofed user agent,
    # no auto flag): their failed uploads are not the kid's devices. A real PC, a real Linux PC and an Android phone (platform Linux armv8l) stay.
    bad = _pc("spoof", "Windows", "Linux x86_64")
    assert playlog.device_class(bad.ev[0]) == "automated" and "spoof" in playlog.automated(bad.ev)
    assert rows_of(bad)["sessions"] == []
    for sid, os_, plat in (("win", "Windows", "Win32"), ("lin", "Linux", "Linux x86_64"), ("mac", "Mac", "MacIntel"), ("and", "Android", "Linux armv8l"), ("old", "Windows", None)):
        d = _pc(sid, os_, plat)
        assert playlog.device_class(d.ev[0]) != "automated", sid
        assert [r["sid"] for r in rows_of(d)["sessions"]] == [sid], sid
        assert rows_of(d)["sessions"][0]["save_fail"] == 1

def test_rollup_confusion_inputs():
    d = Day("c1").add("scr", s="sQuiz").add("mis", m="m1", s="sQuiz").add("q", q="a", m="m1", s="sQuiz")
    for _ in range(4): d.add("ans", q="a", ok=0, m="m1", s="sQuiz")          # 4 wrong in a row: 2 beyond the 2nd
    d.add("ans", q="a", ok=1, m="m1", s="sQuiz").add("q", q="b", m="m1", s="sQuiz").add("ans", q="b", ok=1, m="m1", s="sQuiz")
    d.add("idle", ms=30000, q="b", m="m1", s="sQuiz").add("tap", dt=5000, tg="x", m="m1", s="sQuiz").add("mleft", m="m1").end()
    roll = {(x["kd"], x["id"]): x for x in rows_of(d)["rollup"]}
    m = roll[("mis", "m1")]
    assert (m["n"], m["q"], m["wrong"], m["idle"], m["dead_taps"], m["left"], m["done"]) == (1, 2, 2, 1, 1, 1, 0), m
    assert (m["first_n"], m["first_ok"]) == (2, 1)    # the first answer per question: a was wrong first, b right
    s = roll[("scr", "sQuiz")]
    assert s["wrong"] == 2 and s["idle"] == 1 and s["q"] == 2, s

def test_error_signature_rows():
    d = Day("e1").add("err", msg="boom", at="f:1:1", s="sHome").add("err", msg="boom", at="f:1:1", s="sHome").add("err", msg="x", rs="img", at="/img/a.png", s="sHome").end()
    r = rows_of(d)
    errs = [x for x in r["rollup"] if x["kd"] == "err"]
    assert len(errs) == 2 and sum(x["n"] for x in errs) == 3 and {len(x["id"]) for x in errs} == {len("sHome")}
    assert len({x.get("sig") for x in errs}) == 2 and all(len(x["sig"]) == 8 for x in errs)
    assert any(x.get("img") for x in errs)

def test_store_is_idempotent():
    with tempfile.TemporaryDirectory() as h:
        d = Day("i1").add("scr", s="sHome").add("mis", m="m1").end()
        ev = d.ev; now = d.t + MIN
        a = GS.update_store(h, ev, now); b = GS.update_store(h, ev, now)
        assert a["new"] == 1 and b["new"] == 0
        folder = Path(h) / "game_health"
        assert len((folder / "sessions.jsonl").read_text().splitlines()) == 1
        n = len((folder / "rollup.jsonl").read_text().splitlines()); assert n >= 1
        GS.update_store(h, ev, now); assert len((folder / "rollup.jsonl").read_text().splitlines()) == n

def test_retention_400_days():
    with tempfile.TemporaryDirectory() as h:
        folder = Path(h) / "game_health"; folder.mkdir()
        old = {"sid": "old", "day": "2020-01-01", "ts": T0 - 500 * 86400_000}; new = {"sid": "new", "day": "2026-01-01", "ts": T0 - 86400_000}
        (folder / "sessions.jsonl").write_text(json.dumps(old) + "\n" + json.dumps(new) + "\n")
        GS.update_store(h, [], T0)
        assert [json.loads(l)["sid"] for l in (folder / "sessions.jsonl").read_text().splitlines()] == ["new"]

def test_arcade_leave_is_not_a_mission_left():   # #3122
    d = Day("arc").add("scr", s="sHome").add("mis", m="m1").add("mleft", m="arc-mole", sec=9, why="back").add("mleft", m="m1", why="back").end(200)
    x = rows_of(d)["sessions"][0]
    assert x["mis_left"] == 1, x["mis_left"]

def _dead(*mk):   # #4185 dead taps of screen sQuiz after building one session with mk(d)
    d = Day("dt").add("scr", s="sQuiz")
    for f in mk: f(d)
    d.end()
    return {(x["kd"], x["id"]): x for x in rows_of(d)["rollup"]}[("scr", "sQuiz")]["dead_taps"]

def test_response_in_the_same_millisecond_after_the_tap_counts():   # #4185
    assert _dead(lambda d: d.add("tap", dt=5000, tg="#go", s="sQuiz").add("ans", dt=0, q="a", ok=1, s="sQuiz")) == 0
    assert _dead(lambda d: d.add("tap", dt=5000, tg="#go", s="sQuiz").add("scr", dt=0, s="sNext")) == 0
    assert _dead(lambda d: d.add("tap", dt=5000, tg="#go", s="sQuiz").add("au", dt=0, ev="play", s="sQuiz")) == 0
    assert _dead(lambda d: d.add("tap", dt=5000, tg="#go", s="sQuiz").add("mis", dt=0, m="m1", s="sQuiz")) == 0

def test_response_before_the_tap_does_not_count():   # #4185
    assert _dead(lambda d: d.add("ans", dt=5000, q="a", ok=1, s="sQuiz").add("tap", dt=0, tg="#go", s="sQuiz")) == 1
    assert _dead(lambda d: d.add("tap", dt=5000, tg="#go", s="sQuiz").add("ans", dt=3000, q="a", ok=1, s="sQuiz")) == 1   # too late (> 1.5 s)

def test_choice_only_taps_are_not_dead():   # #4185 sudoku pictures, pixel colours and tools, logic-grid legend
    for tg in ("button.sdp", "button.sw", "button.tbtn", "button.lg"):
        assert _dead(lambda d: d.add("tap", dt=5000, tg=tg, s="sQuiz")) == 0, tg

def test_tap_on_nothing_or_a_dead_button_still_counts():   # #4185
    assert _dead(lambda d: d.add("tap", dt=5000, tg="div.bg", dead=1, s="sQuiz")) == 1
    assert _dead(lambda d: d.add("tap", dt=5000, tg="#nothing", s="sQuiz")) == 1
    assert _dead(lambda d: d.add("tap", dt=5000, tg="button.other", s="sQuiz")) == 1

def test_rollup_rows_carry_the_dead_tap_rule_version():   # #4185
    d = Day("v").add("scr", s="sQuiz").end()
    assert all(x["dtv"] == GS.DEAD_TAP_RULE for x in rows_of(d)["rollup"])

if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn): fn()
    print("ok: game health sessions")
