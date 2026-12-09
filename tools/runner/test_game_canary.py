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
COOKIE = "__Host-fam=v1." + "a" * 32 + "." + "b" * 64

class Resp:
    status = 200
    def __enter__(self): return self
    def __exit__(self, *a): return False

def run(home, sent, cookie=COOKIE, now=NOW / 1000, fail=False):
    def opener(req, timeout=0):
        sent.append(req)
        if fail: raise OSError("down")
        return Resp()
    return C.run(home=home, cookie=cookie, opener=opener, now=now, out=lambda m: None)

def test_batch_is_automated_and_read_as_a_probe():
    b = C.batch(NOW)
    ev = b["ev"]
    assert playlog.automated(ev) == {b["sid"]}
    r = GP.presence(ev, NOW)
    assert r["c"] == "r" and r["probes_arriving"] is True and r["verdict"] == "no_play"

def test_day_without_canary_is_logging_broken():
    r = GP.presence([], NOW)
    assert r["probes_arriving"] is False and r["verdict"] == "logging_broken"

def test_once_a_day_and_cookie_header_only():
    with tempfile.TemporaryDirectory() as h:
        sent = []
        assert run(h, sent) == 0 and len(sent) == 1
        req = sent[0]
        assert req.full_url.endswith("/api/log") and req.get_header("Cookie") == COOKIE
        assert json.loads(req.data)["ev"][0]["auto"] == 1
        assert run(h, sent) == 0 and len(sent) == 1          # same day: skipped
        assert run(h, sent, now=NOW / 1000 + 86400) == 0 and len(sent) == 2   # next day: sent

def test_no_cookie_sends_nothing_reports_once_a_day():
    with tempfile.TemporaryDirectory() as h:
        sent = []
        assert run(h, sent, cookie="") == 3 and not sent
        assert run(h, sent, cookie="") == 0                      # same day: quiet
        assert run(h, sent, cookie="", now=NOW / 1000 + 86400) == 3   # next day: reported again

def test_failed_sends_stop_after_three_tries_a_day():
    with tempfile.TemporaryDirectory() as h:
        sent = []
        for _ in range(5): run(h, sent, fail=True)
        assert len(sent) == 3
        assert run(h, sent, now=NOW / 1000 + 86400) == 0 and len(sent) == 4   # tomorrow tries again and lands

def test_cookie_comes_from_the_private_file():
    with tempfile.TemporaryDirectory() as h:
        assert C.read_cookie(h) == ""
        (Path(h) / "canary_cookie").write_text("junk"); assert C.read_cookie(h) == ""
        (Path(h) / "canary_cookie").write_text(COOKIE + "\n"); assert C.read_cookie(h) == COOKIE

def test_owner_todo_card_and_check():
    import owner_todo as O, re
    seed = [x for x in json.loads((HERE / "owner_todo_seed.json").read_text(encoding="utf-8")) if x.get("issue") == 3151][0]
    assert seed["check"] == "canary-cookie" and 1 <= len(seed["steps_he"]) <= 3 and all(re.search(r"[א-ת]", s) for s in seed["steps_he"])
    assert "canary-cookie" in Path(O.__file__).read_text(encoding="utf-8")

if __name__ == "__main__":
    n = 0
    for k, f in sorted(globals().items()):
        if k.startswith("test_"): f(); n += 1
    print(f"ok {n} tests")
