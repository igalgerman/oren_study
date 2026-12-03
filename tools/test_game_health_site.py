#!/usr/bin/env python3
# CI test (#1069, build issue G7): site checks. S3 from the #1068 probe's timing (median of the last 12), S4 shown with its boundaries,
# S1 / S2 / N2 are READ from the #1068 health state and never measured again (no second probe). FIXTURE data only. Run: python3 tools/test_game_health_site.py
import ast, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools")); sys.path.insert(0, str(ROOT / "tools" / "runner"))
import game_health as GH
import health as H

def probes(n, ttfb, total): return [{"t": i, "ok": True, "ttfb": ttfb, "ms": total} for i in range(n)]

def test_s3_boundaries_green_yellow_red():
    assert GH.s3(probes(12, 0.3, 1.0), {})[0]["c"] == "g"
    assert GH.s3(probes(12, 0.8, 1.0), {})[0]["c"] == "y"            # ttfb at the green limit is yellow
    assert GH.s3(probes(12, 0.3, 2.5), {})[0]["c"] == "y"            # total at the green limit is yellow
    assert GH.s3(probes(12, 1.5, 1.0), {})[0]["c"] == "r"
    assert GH.s3(probes(12, 0.3, 5.0), {})[0]["c"] == "r"
    r = GH.s3(probes(12, 2.0, 6.0), {})[0]; assert r["c"] == "r" and r["kind"] == "slow" and r["area"] == "site"

def test_s3_is_grey_with_too_little_data_and_uses_the_median():
    assert GH.s3(probes(4, 9, 9), {})[0]["c"] == "n"                  # fewer than 5 probes: grey, never red
    assert GH.s3([], {})[0]["c"] == "n"
    assert GH.s3([{"t": 1, "ok": True}] * 12, {})[0]["c"] == "n"      # no timing recorded (an old probe row): grey
    one_slow_hour = probes(11, 0.3, 1.0) + [{"t": 99, "ok": True, "ttfb": 30.0, "ms": 60.0}]
    assert GH.s3(one_slow_hour, {})[0]["c"] == "g"                    # one bad probe does not turn the site red (median)
    ten = probes(20, 0.3, 1.0)[:8] + probes(12, 2.0, 6.0)             # only the LAST 12 count
    assert GH.s3(ten, {})[0]["c"] == "r"

def test_s3_threshold_override_from_config():
    assert GH.s3(probes(12, 0.3, 1.0), {"S3": [0.1, 0.5, 0.2, 0.9]})[0]["c"] == "r"

def test_s4_boundaries_per_device_class():
    rows = lambda ms, dev="phone": [{"sid": f"s{i}", "ts": 1_000, "dev": dev, "load": ms} for i in range(20)]
    now = 1_000 + 1
    assert GH.s4(rows(2000), [], now, {})[0]["c"] == "g"
    assert GH.s4(rows(3000), [], now, {})[0]["c"] == "y"
    r = GH.s4(rows(6000), [], now, {})[0]; assert r["c"] == "r" and r["area"] == "phone" and r["kind"] == "slow"
    assert GH.s4(rows(9000, "desktop"), [], now, {})[0]["c"] == "n"   # only phone and tablet are judged
    assert GH.s4(rows(9000)[:19], [], now, {})[0]["c"] == "n"         # n < 20: grey

def test_s1_s2_n2_are_read_from_the_1068_state_not_measured():
    ms = {"G1": {"c": "r", "v": 0}, "G2": {"c": "y", "v": 40}, "G3": {"c": "g", "v": 100}}
    out = {r["id"]: r for r in GH.mirror(ms)}
    assert [out[k]["c"] for k in ("S1", "S2", "N2")] == ["r", "y", "g"]
    assert all(r.get("kind") is None and r.get("area") is None for r in out.values()), "a mirror never files: #1068 owns the action"
    assert [r["c"] for r in GH.mirror({})] == ["n", "n", "n"]          # no #1068 state: grey

def test_no_second_probe_in_the_game_health_engine():
    src = (ROOT / "tools" / "game_health.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)} | {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
    assert not names & {"probe_site", "_http", "urlopen_site"}, "the site is probed ONLY by the #1068 health job"
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and getattr(n.func, "attr", "") == "urlopen"]
    assert len(calls) == 1, "the only network call of the engine is the page PUT"

def test_the_1068_probe_records_timing_without_a_second_request():
    st = {}
    n = []
    def http(url): n.append(url); return 200, 0.25, 0.75
    H.probe_site(st, 1000, "http://x/", http)
    assert len(n) == 1 and st["probes"][-1]["ok"] is True
    assert st["site_hist"][-1] == {"t": 1000, "ok": True, "ttfb": 0.25, "ms": 0.75}
    H.probe_site(st, 1000 + 301, "http://x/", lambda u: 200)           # an old-style http fake (a bare status) still works
    assert st["probes"][-1]["ok"] and "ttfb" not in st["site_hist"][-1]
    for i in range(20): H.probe_site(st, 2000 + i * 301, "http://x/", lambda u: (200, 0.1, 0.2))
    assert len(st["site_hist"]) == 12 and len(st["probes"]) == 3

def test_run_checks_includes_the_site_checks():
    out = GH.run_checks([], [], {}, 1_000, {}, site={"probes": probes(12, 3.0, 7.0), "metrics": {"G1": {"c": "g"}, "G2": {"c": "g"}, "G3": {"c": "g"}}})
    ids = {r["id"]: r for r in out}
    assert ids["S3"]["c"] == "r" and ids["S1"]["c"] == "g" and ids["S2"]["c"] == "g" and ids["N2"]["c"] == "g"

def test_s3_area_site_passes_the_filer_vocabulary():
    import game_health_file as F
    c = {"check": "S3", "area_id": "site", "kind": "slow", "since": "2026-W49"}
    assert F.validate(c, {})[0] and "site" in F.build(c, {})["title"]
    assert not F.validate({**c, "kind": "save"}, {})[0], "the pseudo-area 'site' is for the slow kind only"

if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn): fn()
    print("ok: game health site checks")
