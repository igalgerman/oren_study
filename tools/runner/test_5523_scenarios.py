"""#5523: real-world failures of the factory, end to end: the watchdog, the governor and the runner together on a fake clock. Each scenario ends with workers
running while work is ready, or with exactly one alarm. Only the outside world is fake (GitHub, the windows, the usage reader, the worker start, the clock).
Rule: a fix for a live factory failure adds its scenario as a NEW file tools/runner/scenarios_5523/<name>.py with one `def scenario():` (docs/agents/worker-sheet.md
point 2); its first line after the docstring is `global <the names it takes from this file>` (else the names check #5724 fails). This file is only the shared
world: nothing is listed or appended here per scenario, so two fix PRs never collide on it (#3557).
Run: python3 tools/runner/test_5523_scenarios.py [<name> | --list]   (no argument: all, side by side, each in its own process with its own empty .runs)"""
import ast, os, shutil, subprocess, sys, tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

DIR = Path(__file__).resolve().parent / "scenarios_5523"
SCENARIOS = sorted(p.stem for p in DIR.glob("*.py"))
HELPERS = ("layout", "iso", "run", "tick", "minutes", "alarm_keys", "working", "one_alarm", "steady")      # every other function is a scenario and belongs in DIR
_stray = [n.name for n in ast.parse(Path(__file__).read_text(encoding="utf-8")).body if isinstance(n, ast.FunctionDef) and n.name not in HELPERS]
assert not _stray, f"a scenario here never runs: move it to tools/runner/scenarios_5523/<name>.py as `def scenario():` ({_stray})"
assert SCENARIOS, f"no scenario files in {DIR}"
if sys.argv[1:] == ["--list"]: print("\n".join(SCENARIOS)); sys.exit(0)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import testreg   # #5832: no added projects; after --list, which layout() runs in a bare copy

def layout():
    """#3557: every open fix PR added its scenario to this one file (the list line + the end of the file), so any two of them conflicted: a model resolve run and a new
    review each time. Two branches that each add a scenario now merge clean and both run; a scenario left in this file is refused (it would never run)."""
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp); here = Path(__file__).resolve(); copy = repo / here.name
        shutil.copy(here, copy); shutil.copytree(here.parent / "scenarios_5523", repo / "scenarios_5523")
        def git(*a):
            p = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false", *a], cwd=repo, capture_output=True, text=True, encoding="utf-8", errors="replace")
            assert p.returncode == 0, f"git {a[0]}: {p.stdout}{p.stderr}"
        listed = lambda: subprocess.run([sys.executable, str(copy), "--list"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
        git("init", "-q", "-b", "main"); git("add", "."); git("commit", "-qm", "base")
        for branch, name in (("a", "zz_a"), ("b", "zz_b")):
            git("checkout", "-q", "-b", branch, "main")
            (repo / "scenarios_5523" / f"{name}.py").write_text("def scenario(): pass\n", encoding="utf-8")
            git("add", "."); git("commit", "-qm", name)
        git("merge", "-q", "--no-edit", "a")
        both = listed()
        assert both.returncode == 0 and {"zz_a", "zz_b", "plain"} <= set(both.stdout.split()), both.stdout + both.stderr
        copy.write_text(copy.read_text(encoding="utf-8") + "\ndef stray():\n    pass\n", encoding="utf-8")
        bad = listed()
        assert bad.returncode and "stray" in bad.stderr and "scenarios_5523" in bad.stderr, bad.stdout + bad.stderr

if len(sys.argv) < 2:      # the watchdog and the runner keep state in module globals: one process per scenario
    sheet = (Path(__file__).resolve().parents[2] / "docs" / "agents" / "worker-sheet.md").read_text(encoding="utf-8")
    assert "live factory failure" in sheet and f"`tools/runner/{DIR.name}/<name>.py`" in sheet, "the worker sheet no longer says: a fix for a live factory failure adds its scenario file"
    # side by side: one after another they passed the 90 s per-file budget of run_tool_tests.py (#5547)
    with ThreadPoolExecutor(4) as ex: done = list(ex.map(lambda s: subprocess.run([sys.executable, __file__, s], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600, env={**os.environ, "PYTHONIOENCODING": "utf-8"}), SCENARIOS))
    for p in done: print(p.stdout + p.stderr, end="")
    bad = [s for s, p in zip(SCENARIOS, done) if p.returncode]
    assert not bad, f"failed scenarios: {bad}"
    layout()
    print("ok #5523 factory scenarios"); sys.exit(0)

os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_HOME"] = tempfile.mkdtemp(prefix="home-test-")
import calendar, contextlib, functools, io, json, pickle, threading, time, tomllib

# the ticks re-read the same config files hundreds of times per scenario; parsing was most of this file's time on CI (FILE_BUDGET_S). Keyed by the text, a fresh copy per call.
_loads = tomllib.loads
_parsed = functools.lru_cache(maxsize=None)(lambda text: pickle.dumps(_loads(text)))
tomllib.loads = tomllib._parser.loads = lambda text, **k: _loads(text, **k) if k else pickle.loads(_parsed(text))

T0 = calendar.timegm((2026, 12, 23, 8, 0, 0))      # a fixed Wednesday morning: the same run every time
CLOCK = [T0]
time.time = lambda: CLOCK[0]
time.sleep = lambda s: None

class NoProcess:
    def __init__(self, cmd, *a, **k): raise FileNotFoundError("no processes in tests")
REAL_PROCESSES = subprocess.run, subprocess.Popen      # for a scenario on a real git repo (stays_list)
subprocess.run = lambda cmd, *a, **k: subprocess.CompletedProcess(cmd, 1, "", "no processes in tests")
subprocess.Popen = NoProcess

import runner as R, watchdog as W, starts, ghcache, pc_down, provider_run
starts.ON_LIMIT = None

def iso(t): return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))

class World:
    """What is outside the factory."""
    def __init__(self):
        self.issues = {n: {"number": n, "labels": ["ready-for-agent", "pack", "P1"], "title": f"t{n}", "body": "## Acceptance\n- [ ] `x` ends with y\n",
                           "createdAt": "2026-12-01T00:00:00Z", "author": {"login": "igalgerman"}} for n in (701, 702, 703, 704, 705, 706)}
        self.windows, self.alarms, self.notes = {}, [], []
        self.github = "ok"                 # ok | down | slow
        self.reader = True                 # the panel's usage reader writes usage.json
        self.week, self.five = 20.0, 10.0
        self.week_reset = T0 + 4 * 86400
    # ---- GitHub
    def open(self):
        return [{**i, "updatedAt": iso(CLOCK[0]), "labels": [{"name": l} for l in i["labels"]]} for i in self.issues.values()]
    def gh(self, *a, **k):
        if self.github == "slow": CLOCK[0] += 200                 # one read longer than the whole start check
        if self.github != "ok": return 1, "HTTP 503: Service Unavailable"
        if a[:2] == ("issue", "list"): return 0, json.dumps(self.open())
        if a[0] == "api": return 0, "[]"
        return 0, "{}"
    def refresh(self, run, *a, **k):
        if self.github != "ok":
            if self.github == "slow": CLOCK[0] += 200
            raise RuntimeError("HTTP 503: Service Unavailable")
        ghcache._save({"ts": CLOCK[0], "open": self.open(), "closed": [], "prs": [], "game": {}})
    # ---- the factory's own machine
    def terms(self): return [{"name": n, "state": "live", "title": n, "address": n} for n in self.windows]
    def workers(self): return sorted(int(n[4:]) for n in self.windows)
    def start(self, chosen, wmap, **k):
        for c in chosen: self.add_run(c["number"])
        return [(c["number"], "started") for c in chosen]
    def add_run(self, n, extra=()):
        i = self.issues[n]
        i["labels"] = [l for l in i["labels"] if l != "ready-for-agent"] + ["in-progress", *extra]
        self.windows[f"run-{n}"] = True
        (R.RUNS / str(n)).mkdir(parents=True, exist_ok=True)
        (R.RUNS / str(n) / "worker1.out").write_text("working\n", encoding="utf-8")
        os.utime(R.RUNS / str(n) / "worker1.out", (CLOCK[0], CLOCK[0])); os.utime(R.RUNS / str(n), (CLOCK[0], CLOCK[0]))
        with open(R.RUNS / "stats.jsonl", "a", encoding="utf-8") as f: f.write(json.dumps({"event": "start", "issue": n, "ts": CLOCK[0], "lane": "pack"}) + "\n")
    def finish(self, n):
        """The worker ends: its issue closes, its window goes."""
        self.issues.pop(n, None); self.windows.pop(f"run-{n}", None)
    def usage(self):
        if not self.reader: return
        at = iso(CLOCK[0])
        (R.RUNS / "usage.json").write_text(json.dumps({"at": at, "checked_at": at, "read_at": at, "five_h_pct": self.five, "five_h_reset": iso(CLOCK[0] + 3 * 3600),
                                                       "week_pct": self.week, "week_reset": iso(self.week_reset)}), encoding="utf-8")

WORLD = World()

def run(cmd, *a, **k):
    """The one process seam of the runner: a `run-pass` window runs the real pass here; everything else answers 'nothing'."""
    if any(str(x).startswith("run-pass") for x in (cmd if isinstance(cmd, (list, tuple)) else [cmd])):
        with contextlib.redirect_stdout(io.StringIO()): rc = R.run_pass()
        return rc, ""
    return 0, "[]" if "--json" in cmd else ""

R.DRY, R.USE_HERDR, R.TERM, R.CANARY_SLOT, R.FACTORY_MAX = False, True, "t", 0, 100
REAL_GH, REAL_RUN = R.gh, R.run
REAL_WAITS = R.pr_waits, R.held_refuse
REAL_RESUMES = R.open_pr_resumes
R.gh, R.run = WORLD.gh, run
R.hc = lambda *a, **k: (0, "")
R.hc_json = lambda *a, **k: {"terminals": WORLD.terms()} if a[:1] == ("ls",) else {}
for name in ("ensure_labels", "ask_acceptance", "notify_pass", "set_labels"): setattr(R, name, lambda *a, **k: None)
R.tell_orchestrator = lambda text, *a, **k: WORLD.notes.append(str(text))
R.migrate_human = R.dedupe_open_prs = lambda: []
R.spawn_lanes = R.spawn_out = lambda *a, **k: (0, "")
R.held_refuse = lambda *a, **k: (lambda n: False)
R.pr_waits = lambda n, *a, **k: False
R.fresh_probe = lambda n, now=None: ""
R.resume_lookup = lambda n: None
R.start_chosen = WORLD.start
R.drop_over = lambda chosen, state=None: chosen
R.open_pr_resumes = lambda chosen, lookup, gate=None: chosen
R.hold_fresh = lambda chosen, *a, **k: chosen
provider_run.refusal_watch = lambda *a: None
provider_run.extra_ready = lambda *a: []
ghcache.refresh = WORLD.refresh
pc_down.IS_PC = True  # simulate a Windows PC
pc_down.start_beater = lambda *a, **k: None      # the beater thread is what a sleeping PC stops
W.log = lambda *a: None
W.tell = lambda text: WORLD.notes.append(str(text))
W._alarm_send = lambda rule, subject, text, info, every: None if info else WORLD.alarms.append((rule, subject, text))
W.windows = WORLD.terms

def tick():
    """One watchdog minute: the real steps, in the order of watchdog.tick()."""
    CLOCK[0] += 60
    WORLD.usage()
    W.pc_down_tick()
    W.ghcache_tick(start=lambda f: f())
    W.check_lanes(WORLD.terms())
    W.stuck_tick(WORLD.terms())
    W.lane_count_tick()
    W.usage_alarm_tick()
    W.ci_gate_tick()          # holds the "running above allowed" check
    W.use_it_tick()           # holds the usage read repair
    W.idle_tick()

def minutes(n):
    for _ in range(n): tick()

def alarm_keys():
    """One key per alarm: rule + subject of alarm(), plus the backoff notes of a job that keeps failing (the second way an alarm leaves)."""
    return sorted({f"{r} {s}" for r, s, _ in WORLD.alarms} | {" ".join(t.split()[:2]) for t in WORLD.notes if t.startswith("WATCHDOG:") and "recovered" not in t} - {"GH-CACHE-RECOVERED gh-cache"})

def working(label):
    assert WORLD.workers(), f"{label}: work is ready and no worker runs; alarms {alarm_keys()}"

def one_alarm(label):
    assert not WORLD.workers(), f"{label}: workers {WORLD.workers()}"
    assert len(alarm_keys()) == 1, f"{label}: expected ONE alarm, got {alarm_keys()}: {WORLD.alarms} {WORLD.notes}"

def steady():
    """A healthy factory: workers started, nothing raised."""
    minutes(5); working("steady"); return WORLD.workers()

exec(compile((DIR / f"{sys.argv[1]}.py").read_text(encoding="utf-8"), str(DIR / f"{sys.argv[1]}.py"), "exec"), globals())
globals()["scenario"]()      # the exec above defines it (a bare name fails the names check, #5724)
print(f"ok {sys.argv[1]}: workers {WORLD.workers()}, alarms {alarm_keys()}")
