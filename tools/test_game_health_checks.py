#!/usr/bin/env python3
# CI test (#1069, build issues G4 + G5): errors, confusion, difficulty, dead ends and coverage checks on FIXTURE rows (no network, no play data).
# Boundaries G/Y/R per check, grey with too little data, the relative-to-median rule (one slow day never turns a screen red), signature de-dup,
# coverage: reached sets against a fixture universe, `gate: unlock` never counted. Run: python3 tools/test_game_health_checks.py
import sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools")); sys.path.insert(0, str(ROOT / "tools" / "runner"))
import game_health as GH

DAY = 86400_000
NOW = 1_700_000_000_000 + 60 * DAY
UNI = {"screens": ["sHome", "sQuiz", "sPlay", "sMap"], "worlds": [{"id": "add", "levels": ["add-0-0"]}],
       "items": [{"id": "w:add", "area": "math", "gate": "always"}, {"id": "a1", "area": "think", "gate": "always"}, {"id": "a2", "area": "think", "gate": "always"},
                 {"id": "a3", "area": "think", "gate": "always"}, {"id": "u1", "area": "think", "gate": "unlock"}],
       "missions": [{"id": f"m{i}", "gate": "always"} for i in range(6)] + [{"id": "add-0", "gate": "always"}]}

def S(i, hours_ago=1, **kw):
    r = {"sid": f"s{i}", "day": "d", "ts": NOW - int(hours_ago * 3600_000), "dev": "phone", "dur_s": 300, "screens": 3, "mis_started": 2, "q": 5, "errs": 0, "fails": 0, "save_fail": 0,
         "played": 10, "silent_waits": 0, "img_errs": 0, "load": 1000, "lf": [], "lvs": [], "flags": []}
    r.update(kw); return r

def R(kd, id, i=0, days_ago=1, **kw):
    r = {"kd": kd, "id": id, "sid": f"s{i}", "ts": NOW - int(days_ago * DAY), "n": 0, "q": 0, "wrong": 0, "idle": 0, "dead_taps": 0, "first_n": 0, "first_ok": 0, "done": 0, "skip": 0, "left": 0, "dead": 0, "bounce": 0, "dtv": GH.GS.DEAD_TAP_RULE}
    if kd == "err": r.update({"sig": kw.pop("sig", "aaaaaaaa"), "img": 0})
    if kd == "voice": r.update({"s": "sQuiz"})
    r.update(kw); return r

def res(sess, roll=(), cfg=None, **kw):
    return GH.run_checks(sess, list(roll), UNI, NOW, cfg or {}, **kw)

def one(results, id, area=None):
    r = [x for x in results if x["id"] == id and (area is None or x.get("area") == area)]
    assert len(r) == 1, (id, area, r)
    return r[0]

def colours(results, id): return sorted({x["c"] for x in results if x["id"] == id})

# ---------- errors ----------
def test_e1_boundaries_and_grey():
    clean = [S(i) for i in range(20)]
    assert one(res(clean), "E1")["c"] == "g"
    assert one(res(clean[:4]), "E1")["c"] == "n"                                                   # fewer than 5 sessions: grey, never red
    # 2 of 20 sessions (10%) with two DIFFERENT signatures, each seen once: yellow
    s = [S(i, errs=1 if i < 2 else 0) for i in range(20)]
    r = [R("err", "sHome", 0, sig="aaaaaaaa", n=1), R("err", "sHome", 1, sig="bbbbbbbb", n=1)]
    assert one(res(s, r), "E1")["c"] == "y"
    # the SAME signature in 2 sessions: red, area = the screen
    r2 = [R("err", "sHome", 0, sig="aaaaaaaa", n=1), R("err", "sHome", 1, sig="aaaaaaaa", n=1)]
    x = one(res(s, r2), "E1", "sHome"); assert x["c"] == "r" and x["kind"] == "error"
    # more than 15% of sessions with an error: red, even with distinct signatures
    s3 = [S(i, errs=1 if i < 4 else 0) for i in range(20)]
    r3 = [R("err", "sHome", i, sig=f"{i:08d}", n=1) for i in range(4)]
    assert "r" in colours(res(s3, r3), "E1")
    # a signature that first appeared after the latest deploy is red (one session is enough); the same one before the deploy is only yellow
    s1 = [S(i, errs=1 if i == 0 else 0) for i in range(20)]
    r1 = [R("err", "sPlay", 0, sig="cccccccc", n=1, days_ago=0.5)]
    assert one(res(s1, r1, deploy_ms=NOW - DAY), "E1", "sPlay")["c"] == "r"
    assert one(res(s1, r1, deploy_ms=NOW - 0.1 * DAY), "E1")["c"] == "y"

def test_e1_old_signature_stays_green():
    s = [S(i, errs=1 if i == 0 else 0) for i in range(30)]                                          # 1 of 30 sessions: 3.3%, under the 5% line
    known = [R("err", "sHome", 0, sig="eeeeeeee", n=1, days_ago=10), R("err", "sHome", 0, sig="eeeeeeee", n=1, days_ago=0.2)]
    assert one(res(s, known), "E1")["c"] == "g"                                                      # first seen 10 days ago: not a new signature
    assert one(res(s, known[1:]), "E1")["c"] == "y"                                                  # first seen today, once: yellow

def test_e1_signature_dedupe():
    s = [S(i, errs=3 if i < 2 else 0) for i in range(20)]
    r = [R("err", "sHome", 0, sig="aaaaaaaa", n=3), R("err", "sHome", 1, sig="aaaaaaaa", n=3)]
    out = [x for x in res(s, r) if x["id"] == "E1" and x["c"] == "r"]
    assert len(out) == 1, out                                                                     # one conclusion per screen, not one per event

def test_e2_e4():
    base = [S(i) for i in range(20)]
    assert one(res(base), "E2")["c"] == "g"
    assert one(res([S(i, fails=1 if i < 2 else 0) for i in range(20)]), "E2")["c"] == "y"         # 10%
    assert one(res([S(i, fails=1 if i < 4 else 0) for i in range(20)]), "E2")["c"] == "r"         # 20%
    sv = [S(i, fails=1 if i < 2 else 0, save_fail=3 if i < 2 else 0) for i in range(20)]
    x = one(res(sv), "E2"); assert x["c"] == "r" and x["kind"] == "save" and x["area"] == "phone"
    assert one(res(base), "E4")["c"] == "g"
    img = lambda n: [S(i, img_errs=1 if i < n else 0) for i in range(20)]
    rr = lambda n: [R("err", "sMap", i, sig="dddd0000", n=1, img=1) for i in range(n)]
    assert one(res(img(1), rr(1)), "E4")["c"] == "y"
    x = one(res(img(2), rr(2)), "E4", "sMap"); assert x["c"] == "r" and x["kind"] == "image"

def test_e3_voice():
    s = lambda w: [S(i, played=100, silent_waits=w if i == 0 else 0) for i in range(5)]
    assert one(res(s(0)), "E3")["c"] == "g"
    assert one(res(s(4)), "E3")["c"] == "g"                                                       # 4 per 500 sentences = 0.8 per 100: still green
    assert one(res(s(10)), "E3")["c"] == "y"                                                      # 2 per 100
    assert one(res([S(i, played=5, silent_waits=0) for i in range(5)]), "E3")["c"] == "n"        # 25 sentences: too few
    red = res(s(20), [R("voice", "sn1", 0, n=20, s="sQuiz")])                                      # 4 per 100: red, the area is the screen it happened on
    x = one(red, "E3", "sQuiz"); assert x["c"] == "r" and x["kind"] == "voice"

def test_e5_never_red_and_s4():
    s = [S(i, lf=[900] * 10) for i in range(10)]
    assert colours(res(s), "E5") == ["y"]
    assert colours(res([S(i, lf=[10] * 10) for i in range(10)]), "E5") == ["g"]
    ok = [S(i, load=1000) for i in range(20)]
    assert one(res(ok), "S4", "phone")["c"] == "g"
    assert one(res([S(i, load=4000) for i in range(20)]), "S4", "phone")["c"] == "y"
    x = one(res([S(i, load=7000) for i in range(20)]), "S4", "phone"); assert x["c"] == "r" and x["kind"] == "slow"
    assert one(res([S(i, load=7000) for i in range(19)]), "S4", "phone")["c"] == "n"               # below 20 sessions
    assert not [x for x in res([S(i, load=9000, dev="PC") for i in range(30)]) if x["id"] == "S4" and x["c"] == "r"]   # PCs never alarm

# ---------- confusion (relative to the median) ----------
def mis_rows(left_by_id, visits=20):
    out = []
    for k, (mid, left) in enumerate(left_by_id.items()):
        for v in range(visits):
            out.append(R("mis", mid, v, n=1, left=1 if v < left else 0, done=0 if v < left else 1, q=2, idle=0))
    return out

def test_k1_relative_rule():
    fine = {"m0": 2, "m1": 2, "m2": 2, "m3": 2}                                                    # 10% quit each
    r = mis_rows({**fine, "m4": 12})                                                               # one mission at 60%
    out = res([], r)
    assert one(out, "K1", "m4")["c"] == "r" and one(out, "K1", "m4")["kind"] == "quit" and one(out, "K1", "m0")["c"] == "g"
    # one slow day: EVERY mission quits a lot -> the median is high too, so nothing is red (yellow at most)
    allbad = mis_rows({f"m{i}": 10 for i in range(5)})                                              # 50% each
    assert "r" not in colours(res([], allbad), "K1"), colours(res([], allbad), "K1")
    # absolute floor: twice the median but under the floor stays green/yellow
    low = mis_rows({"m0": 0, "m1": 0, "m2": 0, "m3": 0, "m4": 3})                                   # 15%: under the 25% yellow floor
    assert one(res([], low), "K1", "m4")["c"] == "g"
    # grey below 10 visits
    few = mis_rows({"m0": 0, "m1": 0, "m2": 0, "m3": 0, "m4": 5}, visits=9)
    assert all(x["c"] == "n" for x in res([], few) if x["id"] == "K1")
    # an issue is proposed only for red
    assert [x["area"] for x in res([], r) if x["id"] == "K1" and x["c"] == "r"] == ["m4"]

def scr_rows(extra, ids=("sHome", "sQuiz", "sPlay", "sMap"), visits=20):
    out = []
    for sid_i, sid in enumerate(ids):
        for v in range(visits):
            kw = {"n": 1, "q": 1}
            kw.update({k: (1 if v < cnt else 0) for k, cnt in extra.get(sid, {}).items()})
            out.append(R("scr", sid, v, **kw))
    return out

def test_k2_k3_k4_c4():
    r = scr_rows({"sQuiz": {"idle": 10, "wrong": 14, "bounce": 10, "dead": 12}})                   # per visit: idle .5, wrong .7, bounce 50%, dead 60%
    out = res([], r)
    for id, kind in (("K2", "idle"), ("K3", "wrong"), ("K4", "bounce"), ("C4", "leave")):
        x = one(out, id, "sQuiz"); assert x["c"] == "r" and x["kind"] == kind, (id, x)
        assert one(out, id, "sHome")["c"] == "g"
    # yellow band: idle .2 per question
    y = res([], scr_rows({"sQuiz": {"idle": 4}}))
    assert one(y, "K2", "sQuiz")["c"] == "y" and not [x for x in y if x["c"] == "r"]

def test_k2_skips_screens_without_questions():
    # #4073: stray idle events on a screen that shows no question give no K2 result at all, so no issue
    rows = scr_rows({"sQuiz": {"idle": 10}})
    for r in rows:
        if r["id"] == "sHome":
            r["q"] = 0; r["idle"] = 1                                                              # idle on every visit, no question shown
    out = res([], rows)
    assert not [x for x in out if x["id"] == "K2" and x.get("area") == "sHome"]
    assert not [x for x in out if x["id"] == "K2" and x["c"] == "r" and x.get("area") == "sHome"]
    # a screen with questions and many idle events is still red; the others are unchanged
    assert one(out, "K2", "sQuiz")["c"] == "r" and one(out, "K2", "sPlay")["c"] == "g"

def test_k2_k3_k4_c4_yellow_and_grey():
    for id, extra, area in (("K2", {"idle": 4}, "sQuiz"), ("K3", {"wrong": 8}, "sQuiz"), ("K4", {"bounce": 5}, "sQuiz"), ("C4", {"dead": 4}, "sQuiz")):
        y = res([], scr_rows({area: extra}))
        assert one(y, id, area)["c"] == "y" and one(y, id, "sHome")["c"] == "g", id              # between the yellow and the red line: yellow, never an issue
        assert not [x for x in y if x["id"] == id and x["c"] == "r"], id
        g = res([], scr_rows({area: {k: 9 for k in extra}}, visits=9))                            # 9 visits: below the minimum of 10
        assert one(g, id)["c"] == "n", id                                                          # grey, never red
    assert one(res([], mis_rows({"m4": 9}, visits=9)), "K1")["c"] == "n"

def test_n4_difficulty():
    def rows(p, n=40):
        return [R("mis", "m0", i, n=1, first_n=1, first_ok=1 if i < p * n else 0) for i in range(n)]
    for rate, want, kind in ((0.70, "g", None), (0.40, "y", None), (0.30, "r", "hard"), (0.95, "y", None), (0.99, "r", "easy")):
        x = one(res([], rows(rate)), "N4", "m0"); assert x["c"] == want, (rate, x)
        if kind: assert x["kind"] == kind
    assert one(res([], rows(0.3, n=29)), "N4")["c"] == "n"                                    # fewer than 30 first answers

def test_config_overrides_thresholds():
    s = [S(i, fails=1 if i < 2 else 0) for i in range(20)]
    assert one(res(s, cfg={"E2": [0.05, 0.10]}), "E2")["c"] == "r"                                   # 10% is now the red line

# ---------- coverage (G5) ----------
def reach(*ids, days_ago=1): return [R("mis", i, 0, n=1, days_ago=days_ago) for i in ids]

def hist(days):
    """sessions old enough that `days` of history exist"""
    return [S(i, hours_ago=24 * days - i) for i in range(12)]

def test_c1_map_and_unlock_never_counted():
    cov = GH.coverage(hist(60), reach("a1", "a2"), UNI, NOW)
    think = cov["areas"]["think"]
    assert (think["reached"], think["total"]) == (2, 3), think                                       # u1 is `unlock`: not in the total
    assert "u1" in cov["not_open_yet"] and "u1" not in cov["never"]
    assert sorted(cov["never"]) == ["a3", "w:add"]

def test_c1_world_reached_by_level_or_unit_id():
    cov = GH.coverage(hist(60), reach("add-0"), UNI, NOW)
    assert "w:add" not in cov["never"]

def test_c2_windows():
    h = hist(60)
    out = res(h, reach("a1", "a2", "a3", "w:add", days_ago=1))
    assert one(out, "C2")["c"] == "g"
    # 3 of 4 reached, the 4th unseen for 60 days: ONE never-visited item is in the green band, so no red and no issue
    out = res(h, reach("a1", "a2", "a3", days_ago=1))
    assert one(out, "C2")["c"] == "g" and not [y for y in out if y["id"] == "C2" and y["c"] == "r"]
    # 3 unseen items is yellow (3-8): an item at 56 days alone does not make it red
    out = res(h, reach("a1", days_ago=1))
    assert one(out, "C2")["c"] == "y"
    # red = more than the red count AND an item at 56 days with zero reaches (config: red from 3 items)
    out = res(h, reach("a1", days_ago=1), cfg={"C2": [1, 3]})
    x = [y for y in out if y["id"] == "C2" and y.get("area")]
    assert {y["area"] for y in x} == {"a2", "a3", "w:add"} and all(y["c"] == "r" and y["kind"] == "hidden" for y in x)
    # the same count with under 56 days of history: yellow at most (the 56-day rule cannot apply yet)
    out = res(hist(30), reach("a1"), cfg={"C2": [1, 3]})
    assert one(out, "C2")["c"] == "y" and not [y for y in out if y["id"] == "C2" and y["c"] == "r"]
    out = res(hist(10), reach("a1"))                                                                  # under 28 days of history: grey
    assert one(out, "C2")["c"] == "n"
    assert one(res([S(i, hours_ago=24 * 60 - i) for i in range(5)], []), "C2")["c"] == "n"          # under 10 sessions: grey

def test_c3_unreachable_comes_from_the_walk():
    out = res(hist(60), reach("a1"), s5_failed=["sQuiz"])
    x = one(out, "C3", "sQuiz"); assert x["c"] == "r" and x["kind"] == "broken"
    assert one(res(hist(60), reach("a1"), s5_failed=[]), "C3")["c"] == "g"
    assert one(res(hist(60), reach("a1")), "C3")["c"] == "n"                                          # the walk has not run: no data, never a guess

# ---------- the rest of the engine ----------
def test_calibrate_prints_p75_p95_privately():
    out = GH.calibrate(scr_rows({"sQuiz": {"idle": 10}}) + mis_rows({"m0": 2, "m1": 2, "m2": 2}), [S(i) for i in range(10)])
    assert {"K2", "K1"} <= set(out) and all(set(v) == {"p75", "p95"} for v in out.values())

def test_replay_matches_the_summary():
    import test_game_health_sessions as T
    d = T.Day("r1").add("scr", s="sHome").add("mis", m="m1").add("q", q="a", m="m1").add("ans", q="a", ok=1, m="m1").add("mdone", m="m1").end()
    assert GH.replay(d.ev, d.t + T.MIN) == []                                                           # no difference between the day summary and the engine rows

def test_k3_ignores_dead_taps_counted_with_the_old_rule():   # #4185
    rows = [R("scr", "sQuiz", i, n=1, dead_taps=1) for i in range(40)]
    for r in rows: del r["dtv"]
    rows += [R("scr", "sOther", i, n=1) for i in range(40)]
    T = GH.totals(rows, "scr", NOW)
    assert T["sQuiz"]["dead_taps"] == 0 and T["sQuiz"]["n"] == 40
    new = GH.totals([R("scr", "sQuiz", i, n=1, dead_taps=1) for i in range(40)], "scr", NOW)
    assert new["sQuiz"]["dead_taps"] == 40

if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn): fn()
    print("ok: game health checks")
