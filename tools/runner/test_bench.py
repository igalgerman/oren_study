"""#1224 (H11 of docs/design/1068-system-health.md): the CI benchmark for infra PRs (tools/runner/bench.py). The fixture is deterministic (gh calls per pass exact),
compare() has its boundaries, `bench-ok` passes a fail, a seeded slowdown fails, unknown flags exit 2. No network, never reads the game tree.
Run: python3 tools/runner/test_bench.py"""
import contextlib, io, json, os, re, shutil, subprocess, sys, tempfile
os.environ["OREN_TEST"] = "1"
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import bench as B

EXPECTED_CALLS = 1      # gh calls of one dry-run pass over testdata/bench_issues.json: the issue list. A change here is a change of the pass: say why in the PR.

def run_main(*argv):
    """bench.main in-process -> (exit code, stdout)."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = B.main(list(argv))
    return rc, out.getvalue()

def lvl(base, head, metric, floors=None):
    return {r[0]: r for r in B.compare({metric: base}, {metric: head}, floors)}[metric][4]

# ---------- compare(): the boundaries (time metric, floor 0 so only the percentage counts) ----------
F0 = {"pass_s": 0.0}
assert lvl(100, 124, "pass_s", F0) == "ok", "+24% ok"
assert lvl(100, 125, "pass_s", F0) == "flag", "+25% flag"
assert lvl(100, 159, "pass_s", F0) == "flag", "+59% flag"
assert lvl(100, 160, "pass_s", F0) == "fail", "+60% fail"
assert lvl(100, 90, "pass_s", F0) == "ok", "faster is ok"
assert lvl(100, 100, "pass_s", F0) == "ok"
for m in ("lock_s", "tick_s", "rss_mb", "tests_s"):                 # the same rules for every time / memory metric
    assert lvl(100, 124, m, {m: 0}) == "ok" and lvl(100, 125, m, {m: 0}) == "flag" and lvl(100, 160, m, {m: 0}) == "fail", m
# calls per pass: exact, +10% fails, below is ok, no floor, never only a flag
assert lvl(100, 109, "gh_calls") == "ok" and lvl(100, 110, "gh_calls") == "fail" and lvl(100, 100, "gh_calls") == "ok"
assert lvl(100, 124, "gh_calls") == "fail", "calls fail at +10%, +24% is not a mere flag"
assert lvl(1, 2, "gh_calls") == "fail", "one extra call on a one-call pass is +100%"
assert lvl(0, 3, "gh_calls") == "fail" and lvl(0, 0, "gh_calls") == "ok", "from zero calls"
# the absolute floor: +100% of a tiny number is noise, +100% above the floor is not
assert lvl(0.010, 0.020, "pass_s") == "ok", "10 ms -> 20 ms is below the floor"
assert lvl(0.010, 0.080, "pass_s") == "fail", "+70 ms over the floor and +700%"
assert lvl(0.100, 0.130, "pass_s") == "ok", "+30% but only +30 ms: below the 50 ms floor"
assert lvl(0.200, 0.260, "pass_s") == "flag", "+30% and +60 ms: over the floor"
assert lvl(40, 50, "rss_mb") == "ok", "+25% but +10 MB: below the 15 MB floor"
assert lvl(100, 130, "rss_mb") == "flag", "+30 MB"
assert lvl(50, 100, "tests_s") == "fail" and lvl(100, 110, "tests_s") == "ok"      # +100% and +50 s: over the 30 s floor; +10% is ok
# a metric only one side has is skipped; rows are (metric, base, head, pct, level)
rows = B.compare({"pass_s": 1.0, "tests_s": 100}, {"pass_s": 2.0})
assert [r[0] for r in rows] == ["pass_s"] and rows[0][1:4] == (1.0, 2.0, 100.0) and rows[0][4] == "fail", rows
assert B.compare({}, {}) == []

# ---------- #6076: the compared number is the median of the runs, so one odd run on either side cannot decide ----------
def runs_lvl(metric, base, head):
    """The level of two sets of runs, through the same pick() that measure() uses."""
    return lvl(B.pick([{metric: v} for v in base])[metric], B.pick([{metric: v} for v in head])[metric], metric)
assert runs_lvl("tick_s", (0.874, 1.65, 1.66), (1.66, 1.65, 1.67)) == "ok", "one fast run on main (PR #6064) fails nothing"
assert runs_lvl("tick_s", (1.66, 1.65, 1.67), (3.32, 1.65, 1.66)) == "ok", "one head run at twice the others fails nothing"
assert runs_lvl("tick_s", (1.66, 1.65, 1.67), (2.70, 2.66, 2.68)) == "fail", "every head run +60%: a real slowdown"
assert runs_lvl("tick_s", (0.874, 1.65, 1.66), (2.70, 2.66, 2.68)) == "fail", "a real slowdown still fails next to an odd run on main"
for m in ("pass_s", "lock_s", "tick_s", "rss_mb", "tests_s"):
    assert B.pick([{m: 90.0}, {m: 10.0}, {m: 50.0}]) == {m: 50.0}, m
assert B.pick([{"gh_calls": 1, "tick_s": 3.0}, {"gh_calls": 1, "tick_s": 1.0}]) == {"gh_calls": 1, "tick_s": 2.0}, "gh_calls stays the exact whole number"
assert "the median of 3 runs" in B.comment(B.compare({"tick_s": 1.0}, {"tick_s": 1.0}))
for f in ("tools/runner/bench.py", ".github/workflows/bench.yml", "docs/design/1068-system-health.md"):
    left = re.findall(r"(?i)\bminimum\b|\bthe min\b", (HERE.parents[1] / f).read_text(encoding="utf-8"))
    assert not left, (f, left)

# ---------- verdict, bench-ok, the report ----------
ok = B.compare({"pass_s": 1.0, "gh_calls": 10}, {"pass_s": 1.1, "gh_calls": 10})
flag = B.compare({"pass_s": 1.0, "gh_calls": 10}, {"pass_s": 1.3, "gh_calls": 10})
fail = B.compare({"pass_s": 1.0, "gh_calls": 10}, {"pass_s": 1.0, "gh_calls": 12})
assert [B.verdict(r) for r in (ok, flag, fail)] == ["ok", "flag", "fail"]
assert B.verdict(fail, "a new check, one more call on purpose") == "bench-ok", "bench-ok turns a fail into a pass"
assert B.verdict(flag, "x") == "flag" and B.verdict(ok, "x") == "ok"
tmp = Path(tempfile.mkdtemp(prefix="bench-test-"))
def js(name, d): p = tmp / name; p.write_text(json.dumps(d), encoding="utf-8"); return str(p)
b, h_ok, h_flag, h_fail = (js("b.json", {"pass_s": 1.0, "gh_calls": 10, "rss_mb": 100}), js("ok.json", {"pass_s": 1.05, "gh_calls": 10, "rss_mb": 100}),
                           js("flag.json", {"pass_s": 1.3, "gh_calls": 10, "rss_mb": 100}), js("fail.json", {"pass_s": 1.0, "gh_calls": 12, "rss_mb": 100}))
rc, out = run_main("--compare", b, h_ok); assert rc == 0 and "FLAG" not in out and "verdict: ok" in out, out
rc, out = run_main("--compare", b, h_flag); assert rc == 0 and "FLAG pass_s: 1 -> 1.3 (+30.0%)" in out, out
rc, out = run_main("--compare", b, h_fail); assert rc == 1 and "verdict: FAIL" in out and "gh_calls" in out, out
rc, out = run_main("--compare", b, h_fail, "--bench-ok", "one more call on purpose")
assert rc == 0 and "bench-ok" in out and "10" in out and "12" in out and "one more call on purpose" in out, out   # passes, the numbers are still printed
rc, out = run_main("--compare", b, h_fail, "--comment")                                                              # the PR comment: names the metric and both numbers
assert rc == 1 and "gh_calls" in out and "10 -> 12" in out and "FAIL" in out and out.count("|") > 8, out
rc, out = run_main("--compare", b, h_fail, "--comment", "--bench-ok", "ok by me")
assert rc == 0 and "passed by the label `bench-ok`: ok by me" in out and "10 -> 12" in out, out
rc, out = run_main("--compare", b, h_flag, "--comment"); assert rc == 0 and "FLAG" in out and "pass_s" in out and "1 -> 1.3" in out, out

# ---------- unknown flags exit 2 (in-process and as a program) ----------
assert run_main("--bogus")[0] == 2 and run_main("--json", "--nope")[0] == 2 and run_main()[0] == 2
assert run_main("--compare", b)[0] == 2 and run_main("--json", "--runs", "x")[0] == 2 and run_main("--json", "--runs")[0] == 2
assert run_main("--compare", b, str(tmp / "missing.json"))[0] == 2
p = subprocess.run([sys.executable, str(HERE / "bench.py"), "--bogus"], capture_output=True, text=True)
assert p.returncode == 2 and "unknown argument --bogus" in p.stderr and not p.stdout, (p.returncode, p.stderr)

# ---------- times.tsv (metric f) ----------
tsv = tmp / "times.tsv"
tsv.write_text("suite\tseconds\tbudget\tstatus\nspell\t70\t80\tSLOW\nentry\t12\t60\tok\nbroken line\nx\tnan?\t1\tok\n", encoding="utf-8")
assert B.tests_time(tsv) == {"tests_s": 82.0}, B.tests_time(tsv)
assert B.tests_time(tmp / "none.tsv") == {} and B.tests_time(js("e.tsv", "")) == {}, "missing or empty: the metric is skipped"

# ---------- the bench on the fixture: deterministic ----------
def one(*args, env=None):
    p = subprocess.run([sys.executable, str(HERE / "bench.py"), "--one", *args], capture_output=True, text=True, timeout=300, env={**os.environ, **(env or {})})
    assert p.returncode == 0, p.stdout + p.stderr
    return json.loads(p.stdout.strip().splitlines()[-1])
runs3 = [one("--times", str(tsv)) for _ in range(3)]
assert [r["gh_calls"] for r in runs3] == [EXPECTED_CALLS] * 3, [r["gh_calls"] for r in runs3]       # exact and identical across 3 runs
for r in runs3:
    assert {"pass_s", "gh_calls", "lock_s", "tick_s", "rss_mb", "tests_s"} <= set(r), r             # (a)-(f)
    assert r["tests_s"] == 82.0 and 0 < r["lock_s"] <= r["pass_s"] and r["tick_s"] > 0 and r["rss_mb"] > 5, r
q = json.loads(B.FIXTURE.read_text(encoding="utf-8"))
assert len(q) == 36 and q[0]["number"] == 1, "the fixed queue"
# --json: one flat object on stdout, the median of the runs, rounded; every run on stderr (#6076)
p = subprocess.run([sys.executable, str(HERE / "bench.py"), "--json", "--runs", "2"], capture_output=True, text=True, timeout=300)
assert p.returncode == 0, p.stderr
j = json.loads(p.stdout)
assert j["gh_calls"] == EXPECTED_CALLS and "tests_s" not in j and set(j) == {"pass_s", "gh_calls", "lock_s", "tick_s", "rss_mb"}, j
assert {r[0]: r[4] for r in B.compare(j, runs3[0])}["gh_calls"] == "ok", "the same code against itself: the calls never differ"
each = [json.loads(m) for m in re.findall(r"^bench run \d/2 of .*?: (\{.*\})$", p.stderr, re.M)]
assert len(each) == 2 and all(set(r) == set(j) for r in each), p.stderr
for m in ("pass_s", "lock_s", "tick_s", "rss_mb"):                  # the real path: the printed number is the median (of 2: the middle) of the logged runs
    assert abs(j[m] - (each[0][m] + each[1][m]) / 2) < 2e-4, (m, j, each)

# ---------- a seeded slowdown fails the compare ----------
slow = one(env={"BENCH_SEED_SLOW": "1"})
assert slow["gh_calls"] == EXPECTED_CALLS + B.SEED_CALLS and slow["pass_s"] >= B.SEED_BUSY, slow
res = {r[0]: r for r in B.compare(j, slow)}
assert res["gh_calls"][4] == "fail" and res["pass_s"][4] == "fail" and res["lock_s"][4] == "fail", res
assert B.verdict(list(res.values())) == "fail"
rc, out = run_main("--compare", js("base.json", j), js("head.json", slow)); assert rc == 1 and "verdict: FAIL" in out, out
rc, out = run_main("--compare", js("base.json", j), js("head.json", slow), "--bench-ok", "seeded"); assert rc == 0, out

# ---------- --root: a copy of the modules with a real slowdown in watchdog.tick is measured, not this checkout's ----------
root = tmp / "slowroot"; (root / "tools" / "runner").mkdir(parents=True)
for f in (HERE.parent).glob("*.py"): shutil.copy(f, root / "tools" / f.name)
for f in [*HERE.glob("*.py"), *HERE.glob("*.toml")]: shutil.copy(f, root / "tools" / "runner" / f.name)
if (HERE.parents[1] / "projects.toml").exists(): shutil.copy(HERE.parents[1] / "projects.toml", root / "projects.toml")
SLOW_TICK = max(1.5, 3 * j["tick_s"])      # a loaded CI runner makes the base tick slow: scale the seeded slowdown so it stays well over +60%
with open(root / "tools" / "runner" / "watchdog.py", "a", encoding="utf-8", newline="\n") as f:
    f.write("\n_real_tick = tick\ndef tick():\n    _real_tick()\n    import time as _t; _e = _t.perf_counter() + %r\n    while _t.perf_counter() < _e: pass      # bench test: a seeded slowdown\n" % SLOW_TICK)
slow_root = one("--root", str(root))
assert slow_root["tick_s"] >= SLOW_TICK and slow_root["gh_calls"] == EXPECTED_CALLS, slow_root
assert {r[0]: r[4] for r in B.compare(j, slow_root)}["tick_s"] == "fail", "the copy's tick is +150%: fail"
shutil.rmtree(tmp, ignore_errors=True)
print("ok bench (#1224): deterministic fixture, thresholds, bench-ok, seeded slowdown, flags")
