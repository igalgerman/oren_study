#!/usr/bin/env python3
"""#1224 (H11 of docs/design/1068-system-health.md, section 7.1): the CI benchmark for infra PRs. No network, no Claude, no secrets: fixed inputs only.
  python3 tools/runner/bench.py --json [--runs 3] [--root <checkout>] [--times times.tsv]    one JSON object {metric: value} on stdout, every run on stderr
  python3 tools/runner/bench.py --compare base.json head.json [--comment] [--bench-ok "<reason>"]    table + verdict
What one measurement (a child process, so peak RSS is its own) does, with the modules of `--root` (default: this checkout):
  pass_s    (a) one `runner.one_pass(run_pass)` over the fixed queue testdata/bench_issues.json (36 issues), dry-run mode: the real gate / governor /
            select code, no start. This is the closest deterministic unit: a real start spawns windows and Claude, so it is not benchmarked.
  gh_calls  (b) gh calls of that pass, counted by the fake (a stand-in for subprocess.run, as test_tick_real.py: fakegh.py answers every call with
            ONE fixed reply, the pass needs a queue). The exact number: a new call in a pass shows as +N here, never as noise.
  lock_s    (c) how long `pass.lock` is held in that pass (FileLock enter to exit): every second here blocks the next pass and the watchdog.
  tick_s    (d) one real `watchdog.tick()` (every step, real modules, fake subprocess, no sleeping), as test_tick_real.py; threads joined.
  rss_mb    (e) peak resident set of the child (`resource.getrusage`, MB; absent on Windows: skipped there).
  tests_s   (f) the tests workflow time: the sum of the `seconds` column of the `times.tsv` given by --times (the game test runner writes it); else skipped.
Time and memory metrics are the MEDIAN of --runs runs (one odd run, fast or slow, cannot decide: #6076); gh_calls is exact, the same in every run. The compare is pure (compare()).
Levels (lower is better for every metric): ok / flag (yellow: +25% or more AND at least the absolute floor in FLOORS) / fail (+60% or more AND the floor on a
time / RSS metric, or gh_calls +10% or more: that number is exact, so no floor and no noise margin). A flag or fail below its floor is ok (noise on tiny numbers).
`--bench-ok "<reason>"` (the PR label `bench-ok`) turns a fail into a pass; the numbers are still printed. `--comment` = the PR comment text (markdown).
BENCH_SEED_SLOW=1 seeds a slowdown (extra gh calls + a busy wait in the pass): the test uses it to prove a slow PR fails. Exit: 0 ok / flag / bench-ok, 1 fail, 2 bad arguments."""
import atexit, json, os, shutil, statistics, subprocess, sys, tempfile, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
FIXTURE = HERE / "testdata" / "bench_issues.json"
TIMING = ("pass_s", "lock_s", "tick_s", "rss_mb", "tests_s")      # time / memory: the +60% fail rule; gh_calls has its own
FLAG_PCT, FAIL_PCT, CALLS_FAIL_PCT = 25.0, 60.0, 10.0
FLOORS = {"pass_s": 0.05, "lock_s": 0.05, "tick_s": 0.15, "rss_mb": 15.0, "tests_s": 30.0}    # absolute increase below this never flags
SEED_CALLS, SEED_BUSY = 5, 0.15                                    # BENCH_SEED_SLOW: extra gh calls and busy seconds in the pass

# ---------- one measurement (runs in a child process) ----------
def measure_once(root, times=None):
    """-> {metric: value} for the checkout `root` (its tools/runner modules). Imports them, so call it in a fresh process only."""
    rr = Path(root).resolve() / "tools" / "runner"
    runs = tempfile.mkdtemp(prefix="bench-runs-"); atexit.register(shutil.rmtree, runs, True)
    os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = runs                                    # never the live .runs
    sys.argv = [sys.argv[0], "--dry-run"]                                                              # the runner reads argv at import
    sys.path[:] = [str(rr)] + [p for p in sys.path if p and Path(p).resolve() != HERE]                 # the modules of root, not the script's
    queue = FIXTURE.read_text(encoding="utf-8")
    seed = os.environ.get("BENCH_SEED_SLOW") == "1"
    calls = []
    def fake_run(cmd, *a, **k):
        """GitHub / herdr / git answer 'nothing there'; `issue list` answers the fixed queue. Every gh call is counted."""
        calls.append([str(x) for x in cmd]); s = " ".join(calls[-1])
        if "issue list" in s: out = queue
        elif "issue create" in s: out = "https://github.com/x/y/issues/5\n"
        elif " ls" in s and "--json" in s: out = json.dumps({"terminals": []})
        elif " view" in s: out = "{}"
        elif "--json" in s or " api " in s: out = "[]"
        else: out = ""
        return subprocess.CompletedProcess(cmd, 0, out, "")
    class NoPopen:
        def __init__(self, cmd, *a, **k): raise FileNotFoundError("no processes in the bench")
    subprocess.run, subprocess.Popen = fake_run, NoPopen
    real_sleep = time.sleep
    time.sleep = lambda s: None                                  # a fake window is empty: never really wait
    import threading
    import runner as R
    held = []
    class TimedLock(R.FileLock):
        def __enter__(self):
            r = super().__enter__(); self._t = time.perf_counter(); return r
        def __exit__(self, *a):
            if self.path.name == "pass.lock": held.append(time.perf_counter() - self._t)
            return super().__exit__(*a)
    R.FileLock = TimedLock
    def pass_fn():
        if seed:                                                 # seeded slowdown (the test): extra gh calls + a busy wait inside the lock
            for _ in range(SEED_CALLS): R.gh("api", "rate_limit")
            t = time.perf_counter()
            while time.perf_counter() - t < SEED_BUSY: pass
        return R.run_pass()
    out = {}
    import io, contextlib
    t0 = time.perf_counter()
    with contextlib.redirect_stdout(io.StringIO()):              # the dry-run pass prints its plan
        R.one_pass(pass_fn)
    out["pass_s"] = time.perf_counter() - t0
    out["gh_calls"] = sum(1 for c in calls if c and c[0] == "gh")
    out["lock_s"] = held[0] if held else 0.0
    import watchdog as W
    W.log = lambda m: None
    calls.clear(); t0 = time.perf_counter()
    W.tick()
    for t in threading.enumerate():                              # a tick starts threads (ai assessment, ...): the measured time includes them
        if t is not threading.main_thread() and t.name != "pc_beater": t.join(60)   # #3651: the pc_beater loops forever
    out["tick_s"] = time.perf_counter() - t0
    time.sleep = real_sleep
    try:
        import resource
        rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        out["rss_mb"] = rss / (1024 * 1024 if sys.platform == "darwin" else 1024)     # Linux: KB, macOS: bytes
    except ImportError: pass
    if times: out.update(tests_time(times))
    return out

def tests_time(path):
    """times.tsv (suite, seconds, budget, status; a header line) -> {"tests_s": sum of seconds}; {} when unreadable (the metric is skipped)."""
    try: lines = Path(path).read_text(encoding="utf-8").splitlines()
    except OSError: return {}
    tot, n = 0.0, 0
    for ln in lines[1:]:
        p = ln.split("\t")
        try: tot += float(p[1]); n += 1
        except (IndexError, ValueError): continue
    return {"tests_s": tot} if n else {}

def pick(res):
    """[{metric: value} per run] -> {metric: the number compared}: the median, so one odd run (fast or slow) cannot decide (#6076). gh_calls is exact: its min."""
    vals = {k: [r[k] for r in res if k in r] for k in res[0]}
    return {k: min(v) if k == "gh_calls" else statistics.median(v) for k, v in vals.items()}

def measure(root, runs=3, times=None):
    """pick() of `runs` child measurements (each in a fresh process: same cold start every time). -> {metric: value}."""
    res = []
    for i in range(runs):
        p = subprocess.run([sys.executable, str(Path(__file__).resolve()), "--one", "--root", str(root)] + (["--times", str(times)] if times else []),
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
        if p.returncode: raise SystemExit(f"bench: a measurement failed (exit {p.returncode}):\n{(p.stdout + p.stderr)[-1500:]}")
        res.append(json.loads(p.stdout.strip().splitlines()[-1]))
        print(f"bench run {i + 1}/{runs} of {root}: {json.dumps(rounded(res[-1]), sort_keys=True)}", file=sys.stderr, flush=True)   # stdout stays the one object
    return pick(res)

def rounded(d): return {k: round(v, 4) if isinstance(v, float) else v for k, v in d.items()}

# ---------- compare (pure) ----------
def compare(base, head, floors=None):
    """-> [(metric, base, head, pct, level)] for every metric in both. pct = (head-base)/base*100 (inf when base is 0 and head is not). level: ok | flag | fail."""
    floors = FLOORS if floors is None else floors
    rows = []
    for m in sorted(set(base) & set(head)):
        b, h = float(base[m]), float(head[m])
        pct = (h - b) / b * 100 if b else (0.0 if h == b else float("inf"))
        pct = round(pct, 6) if pct != float("inf") else pct
        if m == "gh_calls": lvl = "fail" if pct >= CALLS_FAIL_PCT else "ok"          # exact number: no floor, no noise margin
        elif h - b < floors.get(m, 0.0): lvl = "ok"                                   # tiny absolute change: noise
        elif pct >= FAIL_PCT: lvl = "fail"
        elif pct >= FLAG_PCT: lvl = "flag"
        else: lvl = "ok"
        rows.append((m, b, h, pct, lvl))
    return rows

def verdict(rows, bench_ok=""):
    """-> 'ok' | 'flag' | 'fail' | 'bench-ok' (a fail that the label turned into a pass)."""
    lv = {r[4] for r in rows}
    if "fail" in lv: return "bench-ok" if bench_ok else "fail"
    return "flag" if "flag" in lv else "ok"

def fmt(v): return f"{v:.3f}".rstrip("0").rstrip(".") if abs(v) < 100 else f"{v:.0f}"
def pct_s(p): return "new" if p == float("inf") else f"{p:+.1f}%"

def table(rows):
    w = max([len(r[0]) for r in rows] + [6])
    L = [f"{'metric':<{w}}  {'base':>9}  {'head':>9}  {'change':>8}  level"]
    L += [f"{m:<{w}}  {fmt(b):>9}  {fmt(h):>9}  {pct_s(p):>8}  {lvl}" for m, b, h, p, lvl in rows]
    return "\n".join(L)

def comment(rows, bench_ok=""):
    """The PR comment (markdown): the verdict, then each metric with both numbers."""
    v = verdict(rows, bench_ok)
    head = {"ok": "Bench: ok. No infra metric got worse beyond the limits.", "flag": "Bench: FLAG (yellow). A metric got worse by 25% or more.",
            "fail": "Bench: FAIL. A metric got worse beyond the limit (time/memory +60%, or gh calls per pass +10%). Fix it, or an orchestrator adds the label `bench-ok` with a one-line reason.",
            "bench-ok": f"Bench: would FAIL, passed by the label `bench-ok`: {bench_ok}"}[v]
    L = [head, "", "| metric | main | PR | change | level |", "|---|---:|---:|---:|---|"]
    L += [f"| `{m}` | {fmt(b)} | {fmt(h)} | {pct_s(p)} | {lvl} |" for m, b, h, p, lvl in rows]
    bad = [f"`{m}`: {fmt(b)} -> {fmt(h)} ({pct_s(p)})" for m, b, h, p, lvl in rows if lvl != "ok"]
    if bad: L += ["", "Worse: " + "; ".join(bad)]
    L += ["", "Fixed inputs, no network (`tools/runner/bench.py`, #1224). Time and memory: the median of 3 runs on each side."]
    return "\n".join(L)

# ---------- CLI ----------
def usage_error(msg):
    print(f"bench.py: {msg}\nusage: bench.py --json [--runs N] [--root DIR] [--times FILE] | --compare base.json head.json [--comment] [--bench-ok REASON]", file=sys.stderr)
    return 2

def main(argv):
    opts, i, cmp_files = {}, 0, None
    while i < len(argv):
        a = argv[i]
        if a in ("--json", "--one", "--comment"): opts[a[2:]] = True
        elif a in ("--runs", "--root", "--times", "--bench-ok"):
            if i + 1 >= len(argv): return usage_error(f"{a} needs a value")
            opts[a[2:]] = argv[i + 1]; i += 1
        elif a == "--compare":
            if i + 2 >= len(argv): return usage_error("--compare needs base.json head.json")
            cmp_files = (argv[i + 1], argv[i + 2]); i += 2
        else: return usage_error(f"unknown argument {a}")
        i += 1
    try: runs = int(opts.get("runs", 3)); assert runs >= 1
    except (ValueError, AssertionError): return usage_error("--runs needs a number >= 1")
    root = opts.get("root") or str(HERE.parents[1])
    if cmp_files:
        try: base, head = (json.loads(Path(f).read_text(encoding="utf-8")) for f in cmp_files)
        except (OSError, ValueError) as e: return usage_error(f"cannot read the json files: {e}")
        rows, reason = compare(base, head), (opts.get("bench-ok") or "").strip()
        v = verdict(rows, reason)
        if opts.get("comment"): print(comment(rows, reason))
        else:
            print(table(rows))
            for m, b, h, p, lvl in rows:
                if lvl == "flag": print(f"FLAG {m}: {fmt(b)} -> {fmt(h)} ({pct_s(p)})")
            print({"ok": "verdict: ok", "flag": "verdict: flag (yellow, passes)", "fail": "verdict: FAIL",
                   "bench-ok": f"verdict: pass by bench-ok ({reason})"}[v])
            for m, b, h, p, lvl in rows:
                if lvl == "fail": print(f"{'FAIL' if v == 'fail' else 'FAIL (waived)'} {m}: {fmt(b)} -> {fmt(h)} ({pct_s(p)})")
        return 1 if v == "fail" else 0
    if opts.get("one"):
        print(json.dumps(measure_once(root, opts.get("times")))); return 0
    if opts.get("json"):
        print(json.dumps(rounded(measure(root, runs, opts.get("times"))), sort_keys=True)); return 0
    return usage_error("give --json or --compare")

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
