#!/usr/bin/env python3
"""#3151 test: the daily canary session (flagged automated) reaches the log once a day, and the P1 presence check reads it as probes-arriving:
a day WITH the canary = red + no_play, a day WITHOUT it = red + logging_broken. Fake opener, synthetic data only. Run: python3 tools/runner/test_game_canary.py"""
import json, os, sys, tempfile, time
os.environ["OREN_TEST"] = "1"
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import game_canary as C, game_health_presence as GP, playlog

NOW = int(time.mktime((2026, 12, 9, 12, 0, 0, 0, 0, -1)) * 1000)

class Resp:
    status = 200
    def __enter__(self): return self
    def __exit__(self, *a): return False

def run(home, sent, now=NOW / 1000, fail=False):
    def opener(req, timeout=0):
        sent.append(req)
        if fail: raise OSError("down")
        return Resp()
    return C.run(home=home, opener=opener, now=now, out=lambda m: None)

def test_batch_is_automated_and_read_as_a_probe():
    b = C.batch(NOW)
    ev = b["ev"]
    assert playlog.automated(ev) == {b["sid"]}
    r = GP.presence(ev, NOW)
    assert r["c"] == "r" and r["probes_arriving"] is True and r["verdict"] == "no_play"

def test_day_without_canary_is_logging_broken():
    r = GP.presence([], NOW)
    assert r["probes_arriving"] is False and r["verdict"] == "logging_broken"

def test_once_a_day_and_no_cookie_sent():
    with tempfile.TemporaryDirectory() as h:
        sent = []
        assert run(h, sent) == 0 and len(sent) == 1
        req = sent[0]
        assert req.full_url.endswith("/api/log") and req.get_header("Cookie") is None
        assert json.loads(req.data)["ev"][0]["auto"] == 1
        assert run(h, sent) == 0 and len(sent) == 1          # same day: skipped
        assert run(h, sent, now=NOW / 1000 + 86400) == 0 and len(sent) == 2   # next day: sent

def test_failed_sends_stop_after_three_tries_a_day():
    with tempfile.TemporaryDirectory() as h:
        sent = []
        for _ in range(5): run(h, sent, fail=True)
        assert len(sent) == 3
        assert run(h, sent, now=NOW / 1000 + 86400) == 0 and len(sent) == 4   # tomorrow tries again and lands

def test_a_test_never_reaches_the_live_site():
    """#5809: a tick test calls run() with no opener: nothing is sent, no try is counted, and it is no failure (a slow or dead site never turns CI red)."""
    real, C.SITE = C.SITE, "http://127.0.0.1:9"
    try:
        with tempfile.TemporaryDirectory() as h:
            assert C.run(home=h, now=NOW / 1000, out=lambda m: None) == 0
            assert not os.listdir(h), "a skipped send leaves no mark"
    finally: C.SITE = real

def test_no_owner_card_asks_for_the_family_code_or_cookie():
    seed = json.loads((HERE / "owner_todo_seed.json").read_text(encoding="utf-8"))
    assert not [x for x in seed if x.get("slug") in ("fam-switch-on", "canary-cookie") or x.get("check") in ("fam-switch-on", "canary-cookie")]
    src = (HERE / "owner_todo.py").read_text(encoding="utf-8")
    assert '"fam-switch-on"' not in src and '"canary-cookie"' not in src

if __name__ == "__main__":
    n = 0
    for k, f in sorted(globals().items()):
        if k.startswith("test_"): f(); n += 1
    print(f"ok {n} tests")
