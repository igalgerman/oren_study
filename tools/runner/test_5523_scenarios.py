"""#5523: real-world failures of the factory, end to end: the watchdog, the governor and the runner together on a fake clock. Each scenario ends with workers
running while work is ready, or with exactly one alarm. Only the outside world is fake (GitHub, the windows, the usage reader, the worker start, the clock).
Rule: a fix for a live factory failure adds its scenario HERE (docs/agents/worker-sheet.md point 2).
Run: python3 tools/runner/test_5523_scenarios.py [scenario]   (no argument: all, side by side, each in its own process with its own empty .runs)"""
import sys, os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import testreg   # #5832: no added projects
import os, subprocess, sys, tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

SCENARIOS = ("plain", "pc_sleep", "usage_reset", "usage_reader_dead", "github_down", "github_slow", "stuck_session", "hand_starts", "slow_checks", "slow_starts", "waiting_task", "stale_brake", "runless_issue", "unreadable_list", "owner_order_night", "groom_waits", "groom_comment", "net_blip", "busy_ci_queue", "locked_state_file", "park_loop", "moot_fix_round", "red_main_same_file", "waiting_same_file", "server_tab", "play_jobs_off", "cut_prompt", "flicker_alarm", "canary_old_failures", "rebuilt_from_main", "sweep_no_log", "broken_merge", "queued_ci", "late_tester", "overloaded", "poller_names")
SCENARIOS += ("held_cards",)      # #5953: here, away from the end where other PRs append

SCENARIOS += ("long_pr_list",)        # #5930
SCENARIOS += ("no_p_label",)      # #5711
SCENARIOS += ("merged_outside",)      # #5562: its own line, so a PR that adds a name above does not conflict
SCENARIOS += ("credit_off",)      # #5699
SCENARIOS += ("hot_reload",)          # #5690
SCENARIOS += ("repeated_picks",)  # #5687, own line for the same reason
SCENARIOS += ("private_report",)      # #5945
SCENARIOS += ("create_timeout",)      # #5596
SCENARIOS += ("lost_timer",)      # #5858
SCENARIOS += ("two_prs",)
SCENARIOS += ("poller_old_code",)      # #6209
SCENARIOS += ("old_gh_checks",)
SCENARIOS += ("owner_only_card",)      # #5680
SCENARIOS += ("shared_pr_fix",)      # #5913
SCENARIOS += ("own_pr_wait_mark",)      # #5314
SCENARIOS += ("double_review",)      # #5578
SCENARIOS += ("review_guard",)      # #5889
SCENARIOS += ("answered_no",)      # #5685
SCENARIOS += ("owner_merge_approver",)      # #5937
SCENARIOS += ("approved_head",)      # #5892
SCENARIOS += ("stale_bounce",)      # #6217
SCENARIOS += ("empty_branch_read",)      # #5851
SCENARIOS += ("held_pr_file_taken",)      # #5830
SCENARIOS += ("budget_brake_lifted",)      # #5995
SCENARIOS += ("codex_no_host",)      # #5997
SCENARIOS += ("permission_cards",)      # #6034
SCENARIOS += ("backup_dies",)      # #6017
SCENARIOS += ("dead_launches",)      # #3574
SCENARIOS += ("tester_held",)      # #6245
SCENARIOS += ("review_verdict",)      # #6256
SCENARIOS += ("codex_failed_fix",)      # #6272

if len(sys.argv) < 2:      # the watchdog and the runner keep state in module globals: one process per scenario
    sheet = (Path(__file__).resolve().parents[2] / "docs" / "agents" / "worker-sheet.md").read_text(encoding="utf-8")
    assert "live factory failure" in sheet and f"`tools/runner/{Path(__file__).name}`" in sheet, "the worker sheet no longer says: a fix for a live factory failure adds its scenario here"
    # side by side: one after another they passed the 90 s per-file budget of run_tool_tests.py (#5547)
    with ThreadPoolExecutor(4) as ex: done = list(ex.map(lambda s: subprocess.run([sys.executable, __file__, s], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600, env={**os.environ, "PYTHONIOENCODING": "utf-8"}), SCENARIOS))
    for p in done: print(p.stdout + p.stderr, end="")
    bad = [s for s, p in zip(SCENARIOS, done) if p.returncode]
    assert not bad, f"failed scenarios: {bad}"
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

def plain():
    started = steady()
    for n in started: WORLD.finish(n)
    minutes(5); working("free lanes are refilled"); assert not set(started) & set(WORLD.workers())
    assert not alarm_keys(), alarm_keys()

def pc_sleep():
    for n in steady(): WORLD.finish(n)
    CLOCK[0] += 3 * 3600                     # asleep 3 h: no tick, no reading; the runs ended meanwhile
    WORLD.reader = False; minutes(1)         # awake: the watchdog ticks before the panel has read again (the 23 Dec order)
    WORLD.reader = True; minutes(10)
    working("after the sleep")
    assert any("PC was off" in t for t in WORLD.notes), WORLD.notes
    assert not alarm_keys(), f"#5548: an alarm for the slept time: {alarm_keys()} {WORLD.alarms}"
    import usage_alarms as UA                # the burn windows: a long sleep is inside them, so BEHIND / PACE would measure the sleep
    found = [(r, "t", False) for r in ("STALE", "BEHIND", "PACE", "UNDERUSE")]
    rules = lambda since: [r for r, _, _ in UA.after_sleep(found, CLOCK[0] - since, CLOCK[0])]
    assert rules(60) == ["UNDERUSE"] and rules(3600) == ["STALE", "UNDERUSE"] and rules(86400) == ["STALE", "BEHIND", "PACE", "UNDERUSE"], [rules(60), rules(3600), rules(86400)]

def held_cards():
    """#5953 (25 Dec 04:07): three merge cards made by the WAITS-NO-CARD step were held for the 09:00 round, and the alarm still called them missing."""
    import owner_q as OQ, owner_auto, nocard_fix as NF
    OQ.AUTO_HOME = Path(tempfile.mkdtemp()); owner_auto.approve(home=OQ.AUTO_HOME, gate_open=True)
    CLOCK[0] = calendar.timegm((2026, 12, 25, 2, 7, 0))
    def card(n): assert isinstance(OQ.post(f"#{n}", f"QUESTION: merge OK for PR {n}?", gates=(n,)), OQ.Held); return f"PR #{n}: merge-OK card asked"
    NF._real = lambda: dict(read=None, find_pr=lambda n: n, ask_pr=card, give_back=None, asked_about=None, answered=None)
    text = "WAITS-NO-CARD (board): 3 issue(s) wait for the owner but have no open question or merge card for 16 min: #5668, #5770, #5818. Action: create the card or correct the label/reason."
    W.names_alarm_send(text); W.join_bg()
    assert OQ.held_issues() == {5668, 5770, 5818} and not alarm_keys(), (OQ.held_issues(), WORLD.alarms)
    CLOCK[0] += 6 * 3600      # 10:07: the round never posted them
    W.names_alarm_send(text); W.join_bg()
    assert alarm_keys() == ["WAITS-NO-CARD board"], WORLD.alarms

def usage_reset():
    WORLD.week = 99.5; WORLD.week_reset = CLOCK[0] + 1800
    minutes(10); assert not WORLD.workers(), "the week is used up: no start"
    CLOCK[0] = WORLD.week_reset + 60         # the reset passes; the reader still shows the old week's numbers
    WORLD.reader = False; minutes(3)
    WORLD.reader, WORLD.week, WORLD.five = True, 0.0, 0.0; WORLD.week_reset = CLOCK[0] + 7 * 86400
    minutes(10); working("after the weekly reset")

def usage_reader_dead():
    for n in steady(): WORLD.finish(n)
    WORLD.reader = False                     # the reading goes stale and never comes back
    minutes(90)
    working("a dead usage reader holds the floor")
    usage = [k for k in alarm_keys() if k.startswith("USAGE-")]
    assert usage == ["USAGE-READ-STUCK usage"], f"#5548: a dead reader is ONE usage-reading alarm: {alarm_keys()} {WORLD.alarms}"
    over = lambda: {"LANES-COUNT lanes", "GOVERNOR-OVER-ALLOWED governor"} & set(alarm_keys())
    assert not over(), f"#5590: over-cap alarm for runs started before the reading went stale: {WORLD.alarms}"
    WORLD.issues[799] = {**WORLD.issues[WORLD.workers()[0]], "number": 799, "labels": ["pack", "P1"]}
    WORLD.add_run(799); minutes(30)          # a run started while stale, over the floor: still alarmed
    assert over() == {"LANES-COUNT lanes", "GOVERNOR-OVER-ALLOWED governor"}, f"#5590: {alarm_keys()} {WORLD.alarms}"

def github_down():
    for n in steady(): WORLD.finish(n)
    WORLD.github = "down"; minutes(45)
    one_alarm("GitHub down 45 min")
    WORLD.github = "ok"; minutes(70)         # the longest backoff wait is 1 h
    working("GitHub is back")

def github_slow():
    for n in steady(): WORLD.finish(n)
    WORLD.github = "slow"; minutes(12)
    if not WORLD.workers(): assert len(alarm_keys()) <= 1, alarm_keys()
    minutes(20)
    if not WORLD.workers(): one_alarm("GitHub slow 30+ min")
    WORLD.github = "ok"; minutes(70)
    working("GitHub is fast again")

def stuck_session():
    stuck = steady()
    for n in stuck[1:]: WORLD.finish(n)
    minutes(5)
    before = set(WORLD.workers())
    n = stuck[0]                             # its hook hangs: the window lives, its files never move again
    for _ in range(200):
        tick()
        for m in before - {n}: WORLD.finish(m)
        before = set(WORLD.workers())
    working("one stuck session does not stop the others")
    assert n in WORLD.workers()
    assert [k for k in alarm_keys() if k == f"STUCK run-{n}"], alarm_keys()
    assert sum(1 for r, s, _ in WORLD.alarms if (r, s) == ("STUCK", f"run-{n}")) <= 2, "first alarm + one 'still stuck'"

def hand_starts():
    for n in (701, 702, 703, 704, 705): WORLD.add_run(n, extra=("manual",))      # started by hand, more than the cap
    minutes(5)
    lanes = R.governor_now(CLOCK[0])["lanes"]
    assert 5 > lanes, f"the case needs hand starts over the cap: {lanes} lanes"
    assert WORLD.workers() == [701, 702, 703, 704, 705], f"the pass started more on top of a full factory: {WORLD.workers()}"
    minutes(100)                             # long enough for the 1 h re-check of the usage warnings too
    assert WORLD.workers() == [701, 702, 703, 704, 705], WORLD.workers()
    working("hand starts")
    assert not alarm_keys(), f"#5548: hand runs fill the cap, yet: {alarm_keys()} {WORLD.alarms}"

def slow_checks():
    """#5486 (23 Dec): the start checks run out of time, work is ready and the lanes stay empty: the pass records TIME-LIMIT and ONE idle alarm says it within 10 minutes."""
    for n in steady(): WORLD.finish(n)
    R.FILL_CHECK_S = 0                                         # the time limit of the start checks is used up before the first pick is read
    R.cache_fresh = lambda n: False                            # and the cache does not clear the unread ones
    (R.RUNS / "idle_alarm.json").unlink(missing_ok=True)      # a fresh idle clock (#5527: it is on disk)
    minutes(12)                                                # 10 min after the first idle tick
    assert not WORLD.workers(), WORLD.workers()
    d = json.loads((R.RUNS / "pass.json").read_text(encoding="utf-8"))
    assert d.get("code") == "TIME-LIMIT", d
    assert any(r == "STARVE" and "TIME-LIMIT" in t for r, _, t in WORLD.alarms), f"{alarm_keys()} {WORLD.alarms}"

def busy_ci_queue():
    """#5544 (24 Dec, #5529 and #5507): a busy CI queue: a review waits for its tests. Nothing is blocked, the other work runs, a long wait raises ONE line with
    the queue length, and the review is due again by itself once the checks finish."""
    steady()
    n, sha, told, state = 706, "a" * 40, [], {"status": "QUEUED"}
    R.tell_orchestrator, R.head_oid_live = told.append, lambda pr: sha
    R.resume_lookup = lambda k: {"pr": 7, "sha": sha, "verdict": "", "mergeable": "MERGEABLE"} if k == n else None
    R.pr_rest.view = lambda *a, **k: (0, json.dumps({"headRefOid": sha, "statusCheckRollup": [{"name": "tools", "status": state["status"]}]}))
    R.tests_wait(n, "pack", R.TestsPending("pending", 7), None)
    held = lambda: R.held_tests(n, R.resume_lookup(n))      # what open_pr_resumes / pr_waits ask (both stubbed in this harness; test_5544 runs them)
    for _ in range(5):
        CLOCK[0] += 3600; assert held()
    assert len(told) == 1 and "CI queue" in told[0], told
    working("one held review does not stop the others")
    state["status"] = "COMPLETED"; CLOCK[0] += 120
    assert not held() and not R._resume_file(n, "tests_hold").exists()

def tester_held():
    """#6245 (26 Dec, the live game stopped on Cloudflare's daily limit): no tester may play a Cloudflare preview. The reviewed PR waits, the other work runs,
    and the PR is due again by itself once the tester gets a local preview."""
    import calendar, tester as T
    steady()
    n, sha, site = 706, "a" * 40, ["https://pr-7.oren-game.pages.dev"]
    T.preview_url, R.head_oid_live = lambda pr: site[0], lambda pr: sha
    CLOCK[0] = max(CLOCK[0], calendar.timegm((2026, 12, 27, 0, 0, 0)))
    info = {"pr": 7, "sha": sha, "verdict": "VERDICT: PASS", "mergeable": "MERGEABLE", "test": ""}
    try: R.remote_tester(n, 7, "T2", lambda *a, **k: 1 / 0, None, None, time.time); raise AssertionError("a tester started")
    except R.TesterHeld as e: R.tester_wait(n, "pack", e, None)
    working("one held test does not stop the others")
    assert R.held_tester(n, info)
    site[0] = "http://localhost:8788"
    assert not R.held_tester(n, info) and not R._held_file(n)

def slow_starts():
    """#5527 (24 Dec): on a loaded PC each pick and start took minutes, the picks together passed the 10 min pass.lock limit, so no pass finished. A pass stops
    picking in time; the next ones fill the rest."""
    import passlog as PL
    PL._clock = lambda: CLOCK[0]
    took, real = [], R.run_pass
    def timed():
        t0 = CLOCK[0]; rc = real(); took.append(CLOCK[0] - t0); return rc
    R.run_pass = timed
    R.start_chosen = lambda chosen, wmap, **k: (CLOCK.__setitem__(0, CLOCK[0] + 250), WORLD.start(chosen, wmap))[1]
    minutes(5)
    assert took and max(took) < R.CFG["pass_lock_max_min"] * 60, f"a pass took {max(took or [0]):.0f} s"
    lanes = R.governor_now(CLOCK[0])["lanes"]
    assert lanes >= 3, f"the case needs more lanes than one pass can fill: {lanes}"
    assert len(WORLD.workers()) >= 3, f"the next passes fill the rest: {WORLD.workers()}, passes {took}"

def waiting_task():
    """#5329 (22 Dec, task 5254): a waiting task whose head, checks and comments keep changing is entered at most twice an hour; a changed verdict enters it at once."""
    steady()
    n, entered, info = 706, [], {"pr": 7, "verdict": "VERDICT: PASS", "ci_red": []}
    def locked(issue, where): entered.append(CLOCK[0]); return "WAITING: x"
    R.process_locked, R.MERGE_OK = locked, lambda *a: "closed"
    R.resume_lookup = lambda k: dict(info) if k == n else None
    issue = {"number": n, "labels": ["pack"], "title": "t", "body": ""}
    for m in range(60):
        tick()
        info.update(sha=f"{m // 7:040x}", ci_open=m % 4, talk=[m // 5])
        R.process_one(issue, "remote")
    assert len(entered) == 2, entered
    info["verdict"] = "VERDICT: FAIL"; R.process_one(issue, "remote"); assert len(entered) == 3, entered
    working("one waiting task does not stop the others")

def merged_outside():
    """#5562 (23 Dec, task 5475): review PASS, the run waited for the merge-OK, the PR was merged outside any run: the next pass runs the after-merge step
    (live check, close); no worker is started, no lane taken, no model start counted."""
    import review_log
    for n in (702, 703, 704, 705, 706): WORLD.finish(n)
    closed, gh0 = [], WORLD.gh
    def gh(*a, **k):
        if a[:2] == ("issue", "view") and int(a[2]) in WORLD.issues:
            return 0, json.dumps({"labels": [{"name": l} for l in WORLD.issues[int(a[2])]["labels"]], "comments": [], "state": "OPEN"})
        if a[:2] == ("issue", "close"): closed.append(int(a[2])); WORLD.issues.pop(int(a[2]), None)
        return gh0(*a, **k)
    R.gh = gh
    merged = {"number": 88, "mergedAt": iso(CLOCK[0] - 600)}
    R.remote.pr_for = lambda n, *a, **k: (None, None)
    R.remote.find_pr_repo = lambda n, *a, **k: (merged, R.REPO) if n == 701 else (None, None)
    R.reopened_at = lambda *a, **k: ""
    R.merged_is_game, R.merged_proof = (lambda n: False), (lambda n: "")
    R.pr_live_check = lambda n: (True, "LIVE: LIVE-CHECK ok on main")
    R.live_proof_retry = lambda: (None, "")
    R.RUNS.mkdir(parents=True, exist_ok=True)
    (R.RUNS / "stats.jsonl").write_text(json.dumps({"event": "review_pass", "issue": 701, "ts": CLOCK[0] - 3600}) + "\n", encoding="utf-8")
    review_log.record(88, "a" * 40, "opus", "medium", "review", "pass", R.RUNS)
    minutes(5)
    assert not (R.RUNS / "701").exists() or not (R.RUNS / "701" / "worker1.out").exists(), "a worker was started for merged work"
    assert not WORLD.workers(), WORLD.workers()
    assert closed == [701], f"the after-merge step did not close it: {closed}; {alarm_keys()} {WORLD.notes}"
    assert not R.starts.count(701)

def stale_brake():
    """#5498 (23 Dec): the reading goes stale while the pace is far ahead: the pace brake never takes a decision without a reading to 0."""
    for n in steady(): WORLD.finish(n)
    WORLD.reader = False; CLOCK[0] += 20 * 60
    (R.RUNS / "usage.json").write_text(json.dumps({"at": iso(CLOCK[0] - 20 * 60)}), encoding="utf-8")
    (R.RUNS / "pace.json").write_text(json.dumps({"level": "far", "diff": 10, "far": 7, "target": 10, "at": CLOCK[0], "brake_until": CLOCK[0] + 3600}), encoding="utf-8")
    (R.RUNS / "governor.json").write_text(json.dumps({"at": CLOCK[0] - 20 * 60, "lanes": 1, "stop": False, "why": "w"}), encoding="utf-8")
    W.check_lanes(WORLD.terms())
    working("a stale reading with the brake on")

def runless_issue():
    """#4587 (24 Dec): a run is gone, its issue stays in-progress with an open PR, and GitHub reads are slow: orphan_tick reads that one PR, not every open PR
    (it read them all on the main loop and hit its 240 s limit)."""
    def pr(n): return {"number": n, "title": "t", "labels": [], "state": "OPEN", "isDraft": False, "mergeable": "CONFLICTING", "updatedAt": iso(CLOCK[0]), "createdAt": iso(CLOCK[0]),
                       "headRefName": f"lane/{n}", "headRefOid": f"sha{n}", "body": f"Fixes #{n}", "commits": [], "comments": []}
    prs = [pr(n) for n in (701, *range(801, 830))]
    WORLD.issues[701]["labels"] = ["in-progress", "pack"]
    ghcache._save({"ts": CLOCK[0], "open": WORLD.open(), "open_complete": True, "closed": [], "prs": prs, "prs_complete": True, "open_prs": len(prs), "game": {}})
    (R.RUNS / "701").mkdir(parents=True, exist_ok=True); (R.RUNS / "701" / "where").write_text("remote")
    def slow(cmd, *a, **k):
        c = [str(x) for x in cmd]
        if c[:1] != ["gh"]: return 1, ""
        CLOCK[0] += 5
        if c[1:3] == ["pr", "view"]: return 0, json.dumps(pr(int(c[3])))
        return 1, "refused (test)"
    R.run, R.repos.GAME = slow, None
    t0 = CLOCK[0]; W.orphan_tick([])
    assert "701" in json.loads((R.RUNS / "orphans_seen.json").read_text(encoding="utf-8")), "the orphan is found"
    assert CLOCK[0] - t0 <= 60, f"orphan_tick took {CLOCK[0] - t0:.0f} s of GitHub reads"

def unreadable_list():
    """#4587 (24 Dec): three runs wait on their first worker and the open-PR list cannot be read: net_due_tick tries the list once, not once per run (65-120 s on the main loop)."""
    runs = (701, 702, 703)
    (R.RUNS / "stats.jsonl").write_text("".join(json.dumps({"issue": n, "event": "start", "ts": 1}) + "\n" for n in runs), encoding="utf-8")
    tried, read = [], W._pass_prs
    W._pass_prs = lambda rp: tried.append(rp) or read(rp)
    R.run = lambda cmd, *a, **k: (1, "HTTP 503: Service Unavailable")
    R.find_pr, R.repos.GAME = lambda n: None, None
    W.net_due_tick([{"name": f"run-{n}", "state": "live", "virtual": True} for n in runs], now=CLOCK[0])
    assert len(tried) == 1, f"the unreadable list was tried {len(tried)} times in one pass"

def double_review():
    """#5578 (23 Dec): one PR got four full reviews, another three PASS reviews on one head in 12 minutes. A lane run, its resume, the gap review and a hand start
    on one diff: one starts; after its PASS none does."""
    import review_log
    R.pr_diff = lambda pr: "diff --git a/f b/f\n@@ -1 +1 @@\n+x\n"; R.head_oid_live = lambda pr: "a" * 40
    starters = ("run-701", "run-701", "gap", "hand")
    got = [R.review_start(701, 7010, "a" * 40, who)[0] for who in starters]
    assert got == ["go", "held", "held", "held"], got
    review_log.record(7010, "a" * 40, "opus", "high", "review", "pass", R.RUNS)
    got = [R.review_start(701, 7010, "a" * 40, who)[0] for who in starters]
    assert got == ["pass"] * 4, got

def review_verdict():
    """#6256 (26 Dec): three tasks blocked "reviewer posted no VERDICT": a full review report with no VERDICT line, a verdict that came after 63 minutes,
    and a run that joined a claimed review but never saw its earlier verdict, or waited on a holder that said nothing."""
    import remote, review_claim
    comments, starts_ = [], []                     # (minute it appears, body)
    def rest(run, *a, **k):
        return 0, json.dumps({"comments": [{"createdAt": iso(T0 + m * 60), "body": b} for m, b in comments if T0 + m * 60 <= CLOCK[0]]})
    remote.rest, remote.trust.only = rest, lambda cs: cs
    def sleep(s): CLOCK[0] += s
    def review(posts, join="", at=0):
        """One cloud review: posts = per started session the [(minutes after its start, body)]. -> (verdict kind, sessions started, minutes it took)."""
        CLOCK[0] = T0 + at * 60; starts_.clear(); todo = list(posts)
        def start(*a, **k):
            starts_.append(1)
            comments.extend((int((CLOCK[0] - T0) // 60) + m, b) for m, b in (todo.pop(0) if todo else []))
            return {"ok": True, "url": "u"}
        rv, verdict, _ = R.cloud_review(701, 7010, "", start, lambda since: remote.review_status(7010, since=since, repo="o/r"), task="t", join=join, sleep=sleep, clock=lambda: CLOCK[0])
        return R.parse_verdict(verdict)[0], len(starts_), (CLOCK[0] - T0) / 60 - at
    report = "Review of the PR.\nFINDING: 4 [code] @a.py:1 small thing"
    # #6143: the report has no VERDICT line: asked again after a few minutes, not after the whole wait
    kind, n, took = review([[(10, report)], [(10, "VERDICT: PASS")]]); assert (kind, n) == ("pass", 2) and took <= 45, (kind, n, took)      # 10 + 10 grace + 10, and the TOKENS grace of each
    comments.clear()
    # ...and a verdict that follows the report in a second comment is taken, with no second session
    kind, n, took = review([[(10, report), (14, "VERDICT: PASS")]]); assert (kind, n) == ("pass", 1), (kind, n, took)
    comments.clear()
    # #6182: the verdict of a slow reviewer (63 min) is still taken
    kind, n, took = review([[(63, "VERDICT: PASS")]]); assert (kind, n) == ("pass", 1), (kind, n, took)
    comments.clear()
    # #6182: the holder of the claim posted its verdict before this run joined it
    CLOCK[0] = T0; tk = review_claim.take(R.RUNS, 7010, "a" * 40, "diff --git a/f b/f\n+x\n", "gap", now=CLOCK[0])
    join = review_claim.claimed_at(R.RUNS, 7010, tk[1]); assert join == iso(T0), join
    comments.append((3, "VERDICT: PASS"))
    kind, n, took = review([], join=join, at=5); assert (kind, n) == ("pass", 0), (kind, n, took)
    comments.clear()
    # #6107: the holder said nothing: this run starts its own review
    kind, n, took = review([[(10, "VERDICT: PASS")]], join=join, at=5); assert (kind, n) == ("pass", 1), (kind, n, took)
    assert review_claim.TTL_S > R.REVIEW_WAIT_S, "a claim outlives the wait for its review"

def owner_order_night():
    """#5597 (23-24 Dec): the owner's server move did not finish overnight: move tasks kept waiting on each other's files and nothing alarmed. A waiting owner
    order keeps its files (no other task takes one), and past the ETA given to him the orchestrator and he hear it once."""
    import eta, owner_push
    def task(n, files, *labels): WORLD.issues[n] = {**WORLD.issues[706], "number": n, "labels": ["ready-for-agent", "pack", *labels],
                                                    "body": f"edit {files}\n\n## Acceptance\n- [ ] `x` ends with y\n"}
    WORLD.issues = {706: {"number": 706, "labels": [], "title": "t", "body": "", "createdAt": "2026-12-01T00:00:00Z", "author": {"login": "igalgerman"}}}
    task(701, "tools/a.py"); task(702, "tools/a.py and tools/b.py", "owner-order"); task(703, "tools/b.py", "P0"); del WORLD.issues[706]
    WORLD.add_run(701)
    eta.log_eta({"issue": 702, "ts": CLOCK[0] + 1800, "ahead": 0, "chain": 0}, CLOCK[0], R.RUNS / "eta.jsonl")
    told, notes = [], []
    W._send_to, owner_push.send = lambda who, text: told.append(text), lambda text, **k: notes.append(text) or 1
    minutes(40)
    assert WORLD.workers() == [701], f"703 took a file the waiting order needs: {WORLD.workers()}"
    for _ in range(3): W.owner_order_tick()
    assert len([t for t in told if "ETA" in t and "#702" in t]) == 1 and len(notes) == 1 and "#702" in notes[0], (told, notes)
    WORLD.finish(701); minutes(5)
    assert WORLD.workers() == [702], f"the order starts first: {WORLD.workers()}"

def groom_waits():
    """#5617 (24 Dec): every groom run is skipped on purpose for a whole tight week: the watchdog's groom step raises no idle alarm; once the week is calm and
    no run ever finishes, it raises ONE."""
    import groom as G
    os.environ["HYGIENE_GROOM"] = "on"
    week = {"week_pct": 95.0, "week_projected": 130.0}
    G.IO.update({"week": lambda: week, "tokens_today": lambda now: 0, "cache": lambda: {}, "world": lambda: {}, "events": lambda: [], "gh": None,
                 "propose": lambda t: (False, "down", 0), "propose_retry": lambda t: (False, "down", 0), "tell": lambda t: None})
    idle = lambda: [t for r, s, t in WORLD.alarms if (r, s) == ("HYGIENE", "groom-idle")]
    def hours(n):
        for _ in range(n):
            CLOCK[0] += 3600; W.groom_tick()
            for t in threading.enumerate():
                if t is not threading.current_thread(): t.join(60)
    G.run = lambda *a, **k: dict.fromkeys(("scope", "proposed", "applied", "questions", "rejected", "shadow", "line"), 0)      # the job itself is stopped: no run ever records a finish
    hours(72); assert not idle(), f"an alarm while waiting on purpose: {idle()}"
    week.update(week_pct=40.0, week_projected=80.0)
    hours(25); assert not idle(), f"the 26 h did not start over when the wait ended: {idle()}"
    hours(3); assert len(idle()) == 1, f"a job that stopped must still alarm once: {idle()}"

def groom_comment():
    """#5570 (24 Dec, task 5565): a cloud groom worker posts its list and says DONE a minute later; the close check reads the list, not the watchdog's older snapshot."""
    WORLD.issues[707] = {"number": 707, "labels": ["manual", "pack"], "title": "Find work: groom the backlog", "body": "", "comments": []}
    minutes(1)                                                   # the watchdog's snapshot: no worker comment yet
    said = "Made ready-for-agent: #2540 #5356"                    # posted now, by no write of this PC: nothing marks the issue dirty
    subprocess.run = lambda cmd, *a, **k: subprocess.CompletedProcess(cmd, 0, json.dumps([{"body": said}]), "")   # GitHub (REST)
    R.gh, R.run = REAL_GH, REAL_RUN
    assert __import__("findwork").groom_close_ok(R.groom_comments(707)), "the close check read an old comment list"

def net_blip():
    """#5596 (24 Dec): one cloud start fails with 'read ECONNRESET': work is ready and lanes are free, so workers run again within minutes, not after 1 h."""
    R.record_refusal(701, "read ECONNRESET")
    minutes(6); working("after one network reset")

def create_timeout():
    """#5596 (25 Dec): one cloud create fails with 'timeout of 15000ms exceeded': the other ready work runs again within minutes; the issue whose session may be alive is not started again."""
    err = "Error: Cloud session create failed: timeout of 15000ms exceeded"
    assert R.hold_lost(701, err)
    minutes(6); working("after one timed-out create"); assert 701 not in WORLD.workers(), WORLD.workers()

def locked_state_file():
    """#3613 (24 Dec): Windows locks state files. owner_q's save waits out a lock past 5 tries; a lock that never goes on the inspector's read
    position does not kill its waiter, and the queued line is still handed out."""
    import inspector_queue as Q, owner_q as OQ
    R.RUNS.mkdir(parents=True, exist_ok=True); real = os.replace; left = [8]
    def locked(a, b):
        if str(b).endswith(Q.POS): raise PermissionError(13, "locked")
        if str(b) == str(OQ._state_path()) and left[0] > 0: left[0] -= 1; raise PermissionError(13, "locked")
        return real(a, b)
    os.replace = locked
    try:
        OQ._save({"issue": 7, "posted": []})
        Q.read(R.RUNS); assert Q.hold("inspector", "[watchdog>inspector ALARM m1] one", R.RUNS)
        got = Q.wait(R.RUNS, timeout_s=60, sleep=lambda s: None); Q.ack(got.pos, R.RUNS)
        assert len(got) == 1 and Q.read(R.RUNS) == got, got
    finally: os.replace = real
    assert OQ._state()["issue"] == 7 and not WORLD.alarms, (OQ._state(), WORLD.alarms)

def park_loop():
    """#5575 (23 Dec): the day limit refuses the fix round of a task whose PR keeps going into conflict: it is parked ONCE, no pass releases it for a resolve step
    (7 parks of one task in 6 h, then a false STUCK), and the other work goes on."""
    steady()
    n, parks = 799, []
    starts.ON_DAY = lambda k, lim: parks.append(k)
    starts._day_add(n, starts.day_limit())
    for _ in range(6):
        try: starts.take(n, f"remote-{n}"); raise AssertionError("the fix start was not refused")
        except starts.LimitHit: pass
        info = {"pr": 7, "sha": "ab" * 20, "mergeable": "CONFLICTING", "verdict": "VERDICT: FIX\n1. x (a.py:1)", "lane": n}
        out = R.auto_resume([{"number": n, "labels": ["blocked", "manual"]}], lambda _: info, lambda *a, **k: None, lambda *a: None, lambda *a: None)
        assert not out, f"released again: {out}"
        minutes(5)
    assert parks == [n], parks
    working("one parked task does not stop the others")

def moot_fix_round():
    """#5600 (24 Dec): a tool test ran over its time limit once, the pre-check asked for a fix, the fix round had nothing to change and the task was marked STUCK.
    With CI green on the same head the run goes to review; with CI still red it does not."""
    R.head_oid_live = lambda pr: "a" * 40
    R.wait_tools_green = lambda *a, **k: "green"
    R.cur_repo = lambda: "o/r"
    for ci, want in (("SUCCESS", True), ("FAILURE", False)):
        R.pr_rest.view = lambda *a, ci=ci, **k: (0, json.dumps({"statusCheckRollup": [{"name": "tools", "status": "COMPLETED", "conclusion": ci}]}))
        got = R.fix_moot(706, 9, R.precheck.verdict_text(["CI check failed: tools"]), "RESULT: DONE", "", "a" * 40)
        assert got is want, (ci, got)
    steady(); working("the other work goes on")

def red_main_same_file():
    """#5576 (23 Dec): the one-line fix of a red main waited for a running task on the same file. It starts at once."""
    n, other = steady()[:2]
    body = WORLD.issues[n]["body"] = "edit tools/x.py\n\n## Acceptance\n- [ ] `x` ends with y\n"
    WORLD.issues[799] = {**WORLD.issues[n], "number": 799, "labels": ["ready-for-agent", "pack", "P0", "main-red"], "body": body}
    WORLD.finish(other)      # one lane is free; the task on the same file still runs
    minutes(3)
    assert 799 in WORLD.workers() and n in WORLD.workers(), f"the red-main fix waits: {WORLD.workers()}"


def waiting_same_file():
    """#5670 (24 Dec): 1 lane coded of 7-9 while ready tasks waited for the files of finished runs that only waited for review / merge."""
    n, other = steady()[:2]
    body = WORLD.issues[n]["body"] = "edit tools/x.py\n\n## Acceptance\n- [ ] `x` ends with y\n"
    WORLD.issues[799] = {**WORLD.issues[n], "number": 799, "labels": ["ready-for-agent", "pack", "P0"], "body": body}
    WORLD.finish(other); minutes(3)
    assert 799 not in WORLD.workers(), f"a coding run keeps its files: {WORLD.workers()}"
    R.mark_pass(n, kick=lambda: None); minutes(3)
    assert 799 in WORLD.workers(), f"the waiting run still holds its file: {WORLD.workers()}"


def server_tab():
    """#5660 (24 Dec): on a server without the herdr app the watchdog restarted the inspector with no herdr.space label: the owner lost its tab on the PC."""
    import quiet
    quiet.has_desktop, ran = (lambda *a, **k: False), []
    R.hc = lambda *a, **k: (ran.append(a), (0, ""))[1]
    R.CFG.update(herdr_app="/no/such/herdr-app", main_checkout=tempfile.mkdtemp(prefix="main-test-"), inspector_handoff=str(Path(tempfile.mkdtemp(prefix="hand-test-")) / "h.md"), show_sessions=["inspector"])
    with contextlib.redirect_stdout(io.StringIO()):
        W.check_control([{"name": "inspector", "state": "finished", "address": "s/1"}])
    starts_ = [a for a in ran if a[0] == "run" and "inspector" in a]
    assert len(starts_) == 1 and "herdr.space=factory" in starts_[0], ran
    assert not alarm_keys(), alarm_keys()

def credit_off():
    """#5699: after the move the credit lane was off on the server with credit left, and nothing said so: the watchdog tick now tells the owner once per cycle."""
    import owner_push
    sent = []
    owner_push.send = owner_push.phone_push = lambda text, *a, **k: (sent.append(text), 1)[1]
    R.CFG["credit_review"] = {"enabled": False, "autoreload_off_confirmed": False, "credit_day": 29, "credit_monthly_usd": 200}
    for _ in range(3):
        W.credit_watch_tick(); CLOCK[0] += 3600
    assert len([t for t in sent if "credit is left" in t]) == 1, sent

def sweep_no_log():
    """#5314 (22 and 24 Dec, canary #653): the sweep in GitHub Actions has no review log, called every arming "not an Opus review" and took it off: green reviewed PRs waited for a hand merge."""
    import merge as MG
    log = R.RUNS / "review_log.jsonl"; assert not log.exists()
    head, off = "a" * 40, []
    pr = {"number": 7, "state": "OPEN", "isDraft": False, "labels": [], "headRefOid": head, "headRefName": "lane/701", "body": "Fixes #701", "mergeable": "MERGEABLE", "files": [{"path": "tools/x.py"}],
          "commits": [{"committedDate": "2026-12-01T00:00:00Z"}], "autoMergeRequest": {"enabledAt": iso(T0), "enabledBy": {"login": "app/oren-study-bot"}}, "statusCheckRollup": [{"name": "tests", "workflowName": "tests", "conclusion": "", "status": "IN_PROGRESS"}],
          "comments": [{"body": "ok\nTEST: T0\nVERDICT: PASS", "createdAt": "2026-12-02T00:00:00Z", "author": {"login": "igalgerman"}}]}
    def gh(*a, **k):
        if "--disable-auto" in a: off.append(a)
        if a[:2] == ("pr", "list"): return 0, json.dumps([{"number": 7}])
        if a[:2] == ("pr", "view"): return 0, json.dumps(pr)
        return 0, "diff --git a/tools/x.py b/tools/x.py\n+x = 1\n" if a[:2] == ("pr", "diff") else ""
    R.gh, R.GATE, R.MERGE_OK, R.ISSUE_LABELS, R.merge_rules_where_pc = gh, lambda n: "none", lambda *a: "closed", lambda n, log=None: [], lambda: True
    got = MG.sweep_armed(); assert got == (0, []) and not off, f"the sweep took off an arming it cannot judge: {got}"
    assert "Opus" in R.merge_block(7, sha=head), "the merge itself still needs the Opus review"
    pr["comments"] = []; MG.sweep_armed(); assert off, "no review PASS on the head: disarmed, log or no log"


def hot_reload():
    """#5690 (24 Dec): a step that imports a module for the first time made the next tick reload every module (20 full reloads in 45 min, one more gap-check thread each)."""
    steady(); logs = []
    W._fresh_at["t"] = max(p.stat().st_mtime for p in Path(W.HERE).glob("*.py")) + 1      # every file is older than the last pass
    for n in W.local_modules(): sys.modules[n]._loaded_mtime = W._mtime(sys.modules[n])
    sys.modules.pop("journal_merges", None); import journal_merges
    assert W.fresh(logs.append) == [] and not logs, logs
    minutes(5); working("after a first-time import")


def no_p_label():
    """#5711 (24 Dec): 7 open tasks had no P label: nothing added one at filing, and the observer backstop skipped `hand` / `manual` ones."""
    import observer as ob
    added = []
    R.set_labels = lambda n, add=(), remove=(): added.append((n, list(add), list(remove)))
    R.gh = lambda *a, **k: (0, "")
    iss = lambda n, *l: {"number": n, "title": f"t{n}", "labels": list(l), "body": "", "label_times": {}, "touched_min_ago": 99, "no_run_min": 99}
    sn = {"issues": [iss(901, "hand", "in-progress"), iss(902, "manual", "ready-for-human"), iss(903, "bug")], "orchestrator": "busy",
          "orchestrator_idle_min": 0, "open_prs": [], "integrating": False, "terminals": []}
    ob.snapshot = lambda now=None, st=None: sn
    ob.run_once(now=CLOCK[0])
    assert sorted(added) == [(901, ["P2"], []), (902, ["P2"], []), (903, ["P1"], [])], added


def play_jobs_off():
    """#5698 (24 Dec): after the server move the play-log steps were skipped there and the play-data timers were never set up: the jobs ran nowhere, nobody was told."""
    import private_jobs
    R.CFG["this_machine"] = "server"
    private_jobs.timers_on = lambda run=None: False      # only systemd is fake
    private_jobs.saves_ready = lambda *args: True        # the separate saves timer is healthy
    private_jobs.time.time = lambda: CLOCK[0]
    for _ in range(3): W.step("play_jobs_tick", W.play_jobs_tick); CLOCK[0] += 3600
    assert set(alarm_keys()) == {"PLAY-JOBS-OFF play-data"}, alarm_keys()

def canary_old_failures():
    """#5666 (24 Dec, #653): the rolling canary kept the failed attempts of earlier runs: every later run was refused at pick (rule 11)."""
    import canary as C
    os.environ["HYGIENE_GROOM"] = "on"
    R.CANARY_SLOT = 1                        # as config.toml: the canary has its own slot, not a normal lane (#910)
    steady()
    with open(R.RUNS / "stats.jsonl", "a", encoding="utf-8") as f:
        for k in (3, 2, 1): f.write(json.dumps({"event": "blocked", "why": "stuck", "issue": 799, "ts": CLOCK[0] - k * 3600}) + "\n")
    canary = {**WORLD.issues[701], "number": 799, "title": C.TITLE, "labels": C.LABELS.split(",")}
    WORLD.issues[799] = canary
    minutes(3); assert 799 not in WORLD.workers(), "rule 11 refuses the pick"
    def gh(cmd, env=None):
        if cmd[:3] == ["gh", "issue", "list"]: return 0, json.dumps([{"number": 799, "title": C.TITLE, "state": "CLOSED", "labels": canary["labels"]}])
        return 0, ""
    assert C._open(gh, {}, CLOCK[0], "test", lambda m: None), "the new run opens"
    minutes(5); assert 799 in WORLD.workers(), f"the new canary run is still refused: {WORLD.workers()}"
    assert not alarm_keys(), alarm_keys()

def rebuilt_from_main():
    """#5425 (23 Dec): a reviewed PR rebuilt from main waited for the unmerged parent of its first try, until someone noticed. It takes its merge step; a really stacked one waits."""
    steady()
    parent, shas = "a" * 40, {31: ["c" * 40], 32: ["a" * 40, "d" * 40], 30: ["a" * 40]}
    def gh(*a, **k):
        if a[:2] == ("issue", "view"): return 0, json.dumps({"state": "OPEN", "labels": []})
        if a[:2] == ("pr", "view"): return 0, json.dumps({"state": "OPEN", "headRefName": "lane/790", "body": ""})
        path = a[1].partition("?")[0] if a[0] == "api" else ""
        if "/compare/" in path: return 0, "diverged" if path.endswith("c" * 40) else "ahead"
        if "/pulls/" not in path: return WORLD.gh(*a, **k)
        pr = int(path.split("/pulls/")[1].split("/")[0])
        if path.endswith("/commits"): return 0, json.dumps([{"sha": s} for s in shas[pr]])
        return 0, json.dumps({"body": "", "commits": len(shas[pr]), "head": {"ref": f"lane/{pr + 760}", "sha": shas[pr][-1]}, "base": {"ref": "main"}})
    prs = {n: {"pr": pr, "sha": shas[pr][-1], "mergeable": "MERGEABLE", "verdict": "VERDICT: PASS", "test": "TEST: PASS"} for n, pr in ((791, 31), (792, 32))}
    R.gh, R.resume_lookup, R.pr_waits = gh, prs.get, lambda n, *a, **k: R.stack_waits(n, prs.get(n))
    for n in prs:
        WORLD.issues[n] = {**WORLD.issues[701], "number": n, "labels": ["ready-for-agent", "pack", "P0"]}
        (R.RUNS / str(n)).mkdir(exist_ok=True); (R.RUNS / str(n) / "stacked_on").write_text(json.dumps({"790": {"pr": 30, "sha": parent}}), encoding="utf-8")
    for n in WORLD.workers(): WORLD.finish(n)
    minutes(5)
    assert 791 in WORLD.workers() and 792 not in WORLD.workers(), WORLD.workers()


def cut_prompt():
    """#5686 (24 Dec): on the Linux server every worker prompt lost its middle (Acceptance proofs, LIVE-CHECK) to the Windows line limit."""
    import remote
    prompt, sent = R.remote_worker_prompt(701, "pack"), []
    remote.MAX_CMD_CHARS = remote.default_cmd_chars("posix")
    remote.launch(701, prompt, ".", run=lambda c, env=None: (sent.append(c), (0, ""))[1])
    task = next(c for c in sent if "run" in c)[-1]
    assert remote.one_line(prompt.replace('"', "'")) in task and "left out" not in task, task[:200]

def answered_no():
    """#5685 (24 Dec): the owner said 'no: only record it' to a design question, the fix round did that and the approver approved the new head: the gate stayed closed
    on his old 'no' and no card was asked. The sweep asks ONE card for the new head."""
    import merge_ok as M, owner_q as OQ
    old, new, me, asked = "a" * 40, "b" * 40, {"login": "igalgerman"}, []
    q = "QUESTION: delete the folders? 1) no: only record it 2) yes"; key = OQ.key_of("#701", q)
    qcs = [{"body": OQ.body(key, "#701", q, gates=[701]), "author": me, "createdAt": "2026-12-24T00:56:00Z"}]
    ics = [{"body": OQ.answer_body(key, "לא: רק לרשום ביומן"), "author": {"login": "oren-study-bot"}, "createdAt": "2026-12-24T05:33:18Z"}]
    pr = {"number": 7, "title": "t", "labels": [{"name": "owner-merge"}], "isDraft": False, "mergeable": "MERGEABLE", "headRefOid": new, "baseRefName": "main", "body": "Fixes #701",
          "statusCheckRollup": [{"name": "tests", "status": "COMPLETED", "conclusion": "SUCCESS", "workflowName": "tests", "startedAt": "2026-12-24T06:00:00Z"}], "files": [{"path": "tools/runner/x.py"}],
          "commits": [{"oid": old, "committedDate": "2026-12-23T16:00:00Z"}, {"oid": new, "committedDate": "2026-12-24T05:43:14Z"}],
          "comments": [{"body": "VERDICT: PASS", "createdAt": "2026-12-24T06:01:00Z", "author": me}]}
    R.gh = lambda *a, **k: (0, json.dumps(pr))
    R._pr_git = lambda *a, **k: (lambda args: (0, ""))
    OQ.gate_read = lambda n, *a, **k: (ics, qcs)
    R._approved_for = lambda *a: True; R._approver_code = lambda *a: "c0de"; R.APPROVER_STUCK = lambda *a: ""; R._approver_rerun = lambda *a, **k: None
    sweep = lambda: R.merge_ok_sweep([pr], post=lambda p, sha, *a: asked.append((p, sha)) or "url", issue_labels=lambda n: [], first=lambda *a: "merge-system")
    assert sweep() == [7] and asked == [(7, new)], asked
    pr["commits"].pop(); pr["headRefOid"] = old      # no work since his 'no': nothing to ask
    assert sweep() == [] and len(asked) == 1 and not alarm_keys(), (asked, alarm_keys())

def broken_merge():
    """#5689: a merged file that does not import: the running watchdog keeps ticking (and beating); it used to skip every tick."""
    stamp, ticks = iter([{"a.py": 1}, {"a.py": 2}]), []
    def broken(*a, **k): raise ImportError("no module named x")
    W.stamps, W.reload_all, W.tick = lambda *a: next(stamp), broken, lambda: ticks.append(1)
    W.loop(True)
    assert ticks == [1], "the reload failed and the tick was skipped: the beat stops"

def flicker_alarm():
    """#5700 (24 Dec): STOPPED and IDLE go off and on in turns all day: the watchdog's governor-agent step wakes the model once for each, not at every return."""
    import gov_agent as A
    woken = []
    def spawn(why):      # the real run, with a fake model, in this process
        woken.append(why)
        A.run(why, R.RUNS, R.CFG, CLOCK[0], asker=lambda t, c: (True, '{"actions": [], "expect": {}}'), tell=lambda t: None)
    A._spawn = spawn
    W.importlib.reload = lambda m: m      # the step reloads gov_agent, which would drop the fake model
    steady()
    for hour in range(12):
        CLOCK[0] += 3600; WORLD.usage()
        (R.RUNS / "usage_alarms.json").write_text(json.dumps({"active": ["IDLE" if hour % 2 else "STOPPED"]}), encoding="utf-8")
        W.gov_agent_tick()
    assert [sum(a in w for w in woken) for a in ("STOPPED", "IDLE")] == [1, 1], woken

def long_pr_list():
    """#5930 (25 Dec): 30 unchanged open PRs, all re-read in one pass once older than 300 s: the merge step's 60 s ran out reading them, 4 passes merged nothing."""
    import pr_list
    ghcache._clock = lambda: CLOCK[0]
    def gh(*a, **k):
        left = ghcache.quick_left()
        if left is not None and left < 1: return 124, "skipped: no time left for GitHub (quick budget spent)"      # as runner.run
        if a[:2] == ("pr", "list"):
            if "comments" in a[-1]: return 1, "exceeds the node limit"
            CLOCK[0] += 2
            return 0, json.dumps([{"number": n, "updatedAt": "u", "headRefOid": f"h{n}", "mergeStateStatus": "CLEAN"} for n in range(1, 31)])
        CLOCK[0] += 2      # one PR's heavy fields go over REST, about 5 calls
        return 0, json.dumps({f: [] for f in pr_list.HEAVY})
    def loop(budget):
        CLOCK[0] += 360; pr_list.new_pass()
        with ghcache.quick(budget), pr_list.reusing(W.PR_HEAVY_REUSE_S): return pr_list.read(gh, "number,comments")
    assert loop(600), "the first read (empty cache)"
    for i in range(8): assert len(loop(W.budget_of("mergegap_tick")) or []) == 30, f"pass {i + 1}: the merge step got no PR list"


def repeated_picks():
    """#5687 (24 Dec): the passes took ever longer: every pick round of a fill refused the same heads again (the same lines about 30 times in 46 minutes)."""
    with R.FileLock("issue-701"):
        WORLD.usage()
        with contextlib.redirect_stdout(io.StringIO()): R.run_pass()
    log = (R.RUNS / "runner.log").read_text(encoding="utf-8").splitlines()
    working("a locked head does not stop the fill"); assert sum("pick #701 refused" in l for l in log) == 1, log

def review_guard():
    """#5889 (24 Dec): a lane A review worker stopped with nothing done: it joined its two reads, and the guard refused the token count the stop hook asks for."""
    import owner_order as O
    task = R.remote_worker_prompt(701, "review", labels=["owner-order", "review"])
    assert "each prescribed read as its own command, one per call" in task, task
    refused = lambda c: O.hook_refuses("Bash", {"command": c}, O.own_order(task))
    reads = ["python3 tools/runner/view.py issue 701", f"gh api repos/{R.REPO}/issues/701/comments"]
    assert not any(map(refused, reads + [O.RUN_TOKENS])), "one read per call and the token count pass"
    assert refused("; ".join(reads)) and refused(O.RUN_TOKENS + " && rm f"), "nothing joined passes"


def two_prs():
    """#5885 (24 Dec, #5857): two open PRs on one issue: the review of #5875 was refused by the runs counted on the head of #5865."""
    import remote
    heads = {5865: "8" * 40, 5875: "9" * 40}
    R.gh = lambda *a, **k: (0, json.dumps({"headRefOid": heads[int(a[2])]})) if a[:2] == ("pr", "view") else (1, "")
    R.find_pr = lambda n: 5865
    starts._write(701, {"steps": {"review@" + "8" * 12: starts.STEP_MAX}}, R.RUNS)
    os.environ["OREN_TEST"] = "0"      # step_head reads no head in a test run; the reads above are stubs
    with starts.for_pr(5875): remote.launch(701, "t", ".", run=lambda c, env=None: (0, ""), name="review-701")
    assert starts._read(701, R.RUNS)["steps"].get("review@" + "9" * 12) == 1, starts._read(701, R.RUNS)

def overloaded():
    """#5847 (24 Dec): 1.67 GB and 33 threads: hung steps do not pile up, and a watchdog over its memory limit restarts with exactly one alarm."""
    import procs
    exits, hang, raised = [], threading.Event(), []
    W._exit, procs.rss_mb = exits.append, lambda pid=None: 1670
    W.alarm = lambda rule, subject, text, **k: raised.append(rule)
    for i in range(12): W.step(f"hang{i}", lambda: threading.Event().wait() if hang.is_set() else hang.wait(), limit=0.05)
    assert W.live_steps() == W.MAX_LIVE_STEPS, W.live_steps()
    beats = []; W.bg_step("health_tick", beats.append, 1); W.join_bg(); assert beats == [1]      # #6045 (25 Dec): the health job ran on, no HEALTH JOB SILENT
    W.memory_tick(); assert exits == []
    W.memory_tick(); assert exits == [3] and raised == ["OVERLOAD"], (exits, raised)
    hang.set()


def poller_old_code():
    """#6209 (26 Dec): a poller held on old code keeps taking picks. A merge changed review_claim.py, the old runner.py imported it for the first time after the pull:
    AttributeError "module 'review_claim' has no attribute 'claim'", four tasks blocked. The real `runner.py --lanes` start on a copy of the code; the pull happens while it serves."""
    import importlib, shutil
    importlib.reload(subprocess)      # this scenario starts one real process: a fresh poller on the copy
    here = Path(__file__).resolve().parent
    root = Path(tempfile.mkdtemp(prefix="old-code-")); code = root / "tools" / "runner"
    shutil.copytree(here.parent, root / "tools", ignore=shutil.ignore_patterns(".runs*", "__pycache__", "node_modules", "test_*"))
    shutil.copytree(here.parents[1] / ".claude" / "hooks", root / ".claude" / "hooks"); shutil.copy(here.parents[1] / "projects.toml", root)
    (code / "world_map.py").write_text("def broken(:\n", encoding="utf-8")      # a module that cannot load never stops the poller
    (root / "poller.py").write_text("""import sys
sys.path.insert(0, sys.argv.pop(1))
import runner as R, lanes
from pathlib import Path
def serve(runs, process, done, **k):
    f = Path(R.__file__).with_name("review_claim.py")
    f.write_text(f.read_text(encoding="utf-8").replace("def take(", "def take_new("), encoding="utf-8")      # the pull: the new file has another name for it
    R.pr_diff = lambda pr: ""
    print("CLAIM", R.review_start(6177, 6192, "a" * 40, "run-6177"))
    return 1
lanes.serve = serve
R.main()
""", encoding="utf-8")
    env = {**os.environ, "RUNNER_RUNS": str(root / "runs"), "PYTHONDONTWRITEBYTECODE": "1"}
    p = subprocess.run([sys.executable, str(root / "poller.py"), str(code), "--lanes", "--term=lanes"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120, env=env)
    assert "CLAIM ('go', " in p.stdout, (p.stdout + p.stderr)[-1500:]
    assert "poller: 1 module(s) not loaded at the start: world_map (SyntaxError)" in p.stdout, p.stdout[-1500:]


def poller_names():
    """#5692 (24 Dec): three restart requests in 45 minutes of merges: every retired poller kept its window name until all five were taken and no pick started."""
    import types, sos
    st, asked, old = {}, [], []
    for m in range(0, 46):                       # new code all the time: the working poller is older than the code each time; its lanes never end
        pid = 9000 + len(asked)
        io = types.SimpleNamespace(poller=(pid, CLOCK[0] - 1, 2), code=CLOCK[0], starts=[], retired=len(old), log=lambda t: None,
                                   restart=lambda p: (asked.append(p), old.append(p)), kill=lambda p: None, runs=R.RUNS)
        sos.poller_step(CLOCK[0], io, st); CLOCK[0] += 60
    assert len(asked) == 1, f"{len(asked)} pollers were asked to go in 45 minutes"


def queued_ci():
    """#5829 (24 Dec): the CI checks of a reviewed PR wait in GitHub's queue for 3 hours: five tasks were marked 'CI timed out' that day. The real CI wait keeps
    waiting until GitHub's own auto-merge lands the PR."""
    sha, t0 = "a" * 40, CLOCK[0]
    def gh(*a, **k):
        done = CLOCK[0] - t0 > 3 * 3600
        if a[:2] == ("pr", "checks"): return 8, '[{"name":"tests","bucket":"pending"}]'
        return 0, json.dumps({"state": "MERGED" if done else "OPEN", "mergeable": "MERGEABLE", "headRefOid": sha})
    for k, v in {"gh": gh, "run": lambda *a, **k: (0, ""), "carry_main_moves": lambda pr, br, wt, sha, log=None: sha, "merge_ok_wait": lambda *a, **k: None, "merge_block": lambda *a, **k: "",
                 "mech_update": lambda *a, **k: (0, "", ""), "APPROVER_NOTICE": lambda *a, **k: None}.items(): setattr(R, k, v)
    R.ghcache.pr_rollup = lambda *a, **k: None
    __import__("review_log").head_covered = lambda *a, **k: True
    time.sleep = lambda s: CLOCK.__setitem__(0, CLOCK[0] + s)
    rc, out = R._ci_integrate(5829, "", R.RUNS / "x.log", None, sha, 9, "lane/5829")
    assert rc == 0 and CLOCK[0] - t0 > 3 * 3600, (rc, out, CLOCK[0] - t0)
    assert "still queued or running" in (R.RUNS / "x.log").read_text(encoding="utf-8"), "the long wait is written in the run log"


def owner_only_card():
    """#5680 (24 Dec, PR 5560): the approver rejected the head as owner-only, the PR had no owner label, the card sweep skipped it: no card, no way to say yes.
    Also: an older 'FIX pre-check: CI failed' line on a head whose checks are now green does not block the card."""
    import merge_ok as M, owner_q as OQ
    K, H = "0123456789abcdef", "a" * 40
    cm = lambda body, at: {"body": body, "createdAt": at, "author": {"login": "igalgerman"}}
    passed = cm(f"review head {H[:7]}\nTEST: T0\nVERDICT: PASS", "2030-01-02T00:00:00Z")
    bounce = lambda pts: cm(f"VERDICT: FIX pre-check (no review was started): {pts}\nFix these points.", "2030-01-03T00:00:00Z")
    ci = bounce("CI check failed: tools (reproduce: python3 tools/run_tool_tests.py)")
    reject = lambda n, flag: cm(f"It changes who may say yes.\nOWNER-ONLY: {flag}\napprover PR #{n} head {H} REJECT {K}", "2030-01-04T00:00:00Z")
    prs, cards, added = {}, [], []
    def pr(n, *comments, rejected="", red=False):
        if rejected:
            comments += (reject(n, rejected),)
            mark = R._approver_mark(n, H, [n + 100]); mark.parent.mkdir(parents=True, exist_ok=True); mark.write_text(K, encoding="utf-8")
        prs[n] = {"number": n, "title": "t", "labels": [], "isDraft": False, "mergeable": "MERGEABLE", "headRefOid": H, "body": f"Fixes #{n + 100}", "state": "OPEN", "baseRefName": "main",
                  "statusCheckRollup": [{"name": "tools", "status": "COMPLETED", "conclusion": "FAILURE" if red else "SUCCESS"}], "files": [{"path": "tools/x.py"}],
                  "commits": [{"committedDate": "2030-01-01T00:00:00Z"}], "comments": list(comments)}
        return prs[n]
    def gh(*a, **k):
        if a[:2] == ("pr", "view"): return 0, json.dumps({f: prs[int(a[2])].get(f) for f in a[a.index("--json") + 1].split(",")})
        if a[:3] == ("api", "-X", "POST") and a[3].endswith("/labels"): added.append((int(a[3].split("/")[-2]), a[-1])); return 0, "[]"
        return 1, "not faked"
    R.gh, R.APPROVER_FIRST = gh, lambda *a, **k: ""
    OQ.post = lambda target, text, **k: cards.append(text) or f"url-{len(cards)}"
    OQ.question_comments = lambda *a, **k: []
    M.auto_carry_live = lambda *a, **k: False
    M.card_info = lambda n: ("ok", "tools", "")      # the file list read (R.run) is outside this scenario
    sweep = lambda p: R.merge_ok_sweep([p], issue_labels=lambda n: [])
    # rejected as owner-only, no owner label: the label is added and the card says who rejected
    assert sweep(pr(1, passed, rejected="yes")) == [1], cards
    assert added == [(1, "labels[]=owner-merge")] and len(cards) == 1 and M.is_rejection(cards[0]), (added, cards)
    # the same for an approver-first kind (its approver run is in the review log)
    import review_log
    added.clear(); cards.clear(); R.APPROVER_FIRST = lambda *a, **k: "merge-system"
    p = pr(8, passed, rejected="yes"); review_log.record(8, H, "opus", "medium", "approver", "", R.RUNS)
    assert sweep(p) == [8] and len(added) == 1 and M.is_rejection(cards[0]), (added, cards)
    R.APPROVER_FIRST = lambda *a, **k: ""
    # a fixable rejection (OWNER-ONLY: no) is the worker's: no label, no card
    added.clear(); cards.clear()
    assert sweep(pr(2, passed, rejected="no")) == [] and not added and not cards, (added, cards)
    # an older 'CI failed' pre-check on a head that is green now: the card is posted, with and without the rejection
    assert sweep(pr(3, passed, ci, rejected="yes")) == [3] and len(cards) == 1, cards
    cards.clear(); p = pr(4, passed, ci); p["labels"] = [{"name": "owner-merge"}]
    assert sweep(p) == [4] and len(cards) == 1, cards
    cards.clear(); p = pr(5, passed, ci); p["labels"] = [{"name": "owner-merge"}]      # the held head's ask (no rollup in its own read)
    real, R.gh = R.gh, lambda *a, **k: (0, json.dumps([{"name": "tools", "bucket": "pass"}])) if a[:2] == ("pr", "checks") else real(*a, **k)
    R.merge_ok_post_if_green(5, H, [105]); R.gh = real
    assert len(cards) == 1, cards
    # the other half: still red, or a pre-check with another point, blocks as before
    cards.clear()
    for n, p in ((6, pr(6, passed, ci, red=True)), (7, pr(7, passed, bounce("CI check failed: tools; the PR body has no `Fixes #107` line")))):
        p["labels"] = [{"name": "owner-merge"}]
        assert sweep(p) == [] and not cards, (n, cards)

def shared_pr_fix():
    """#5913 (25 Dec): one PR fixed six issues; each got its own fix run on the one branch and they stalled, STUCK after 60 silent minutes."""
    head, started = ["a" * 40], []
    R.head_oid = R.head_oid_live = lambda pr: head[0]
    R.pr_is_open = lambda pr: True
    R.kick_pass = lambda: None
    locks = {n: R.fix_lock(n, 850, f"run-{n}") for n in (701, 702, 703)}
    for n, (take, _release, started_mark) in locks.items():
        if take()[0]: started_mark(); started.append(n)
    assert started == [701], started
    def holder_pushes(s):
        head[0] = "b" * 40
        locks[701][1]()
        CLOCK[0] += s
        assert CLOCK[0] < T0 + 3600, "the waiter never woke"
    assert [R.shared_fix_wait(n, 850, sleep=holder_pushes) for n in (702, 703)] == [True, False]   # 702 waited; the pushed head is free for 703

def approved_head():
    """#5892 (24 Dec): GitHub refused the PR comments and commits in the cache refresh; the kept comments ended with the FIX of an older head, so an approved head got a
    fix round with nothing to push and ended STUCK. The cache leaves such a PR to GitHub, and the run reads the verdict of the head from GitHub before a fix round."""
    said = lambda body, t: {"body": body, "createdAt": iso(t), "author": {"login": "igalgerman"}}
    old = said(R.precheck.verdict_text(["CI check failed: tools"]), T0 - 9000)
    pr = {"number": 9, "headRefOid": "a" * 40, "mergeable": "MERGEABLE", "updatedAt": iso(T0)}
    cached = ghcache._heal([ghcache._flat({**pr, "comments": None, "commits": None})], [{"number": 9, "updatedAt": iso(T0 - 8000), "comments": [old]}])
    assert R.resume_of(R.pr_resume_info(cached[0]))[0] == "fix", "the copy that misled the runner"
    for f in ("comments", "commits"): assert ghcache._pick(cached, ["number", f]) is None, f
    R.pr_rest.view = lambda *a, **k: (0, json.dumps({**pr, "commits": [{"committedDate": iso(T0 - 7200)}], "comments": [old, said("TEST: T0\nVERDICT: PASS", T0 - 3600)]}))
    assert R.head_pass(9) == ("a" * 40, "TEST: T0\nVERDICT: PASS")

def stale_bounce():
    """#6217 (26 Dec): a finished PR was bounced for a suite name (`flow phone` read as an owner step); its body was corrected, but the resume still started a fix round on the
    old text, with nothing left to change, and the task ended blocked. The name is no owner step, and a resume on a bounce runs the pre-check again on the PR as it is now."""
    import prfake
    pr = {"body": "no link", "labels": [], "files": [], "state": "OPEN", "mergeable": "MERGEABLE", "statusCheckRollup": [{"name": "tools", "status": "COMPLETED", "conclusion": "SUCCESS"}]}
    issue = {"labels": [], "body": "## Acceptance\n- [ ] the suites `flow desktop` and `flow phone` pass\n"}
    said, read = [], prfake.gh(lambda: pr)
    def gh(*a, **k):
        if a[:2] == ("issue", "view"): return 0, json.dumps(issue)
        if a[:2] == ("pr", "comment"): said.append(a[a.index("--body") + 1]); return 0, ""
        return read(*a, **k)
    R.gh, R.wait_tools_green = gh, lambda *a, **k: "green"
    bounce = R.tests_gate(701, 9)
    assert R.precheck.is_bounce(bounce) and len(said) == 1, (bounce, said)
    info = R.pr_resume_info({"number": 9, "headRefOid": "a" * 40, "mergeable": "MERGEABLE", "commits": [{"committedDate": iso(T0 - 7200)}],
                             "comments": [{"body": said[0], "createdAt": iso(T0 - 3600), "author": {"login": "igalgerman"}}]})
    step, red = R.resume_of(info)
    assert (step, R.fix_resume(red, info)[0]) == ("fix", "review"), "the stored bounce starts no fix round by itself"
    pr["body"] = "Fixes o/r#701"      # corrected by hand: no new head
    assert R.tests_gate(701, 9) is None and len(said) == 1, said

def late_tester():
    """#5736: the merge-gap step named a PR as waiting for its tester; its lane run is gone and TEST: PASS comes later on the same head: the step merges it."""
    import merge
    said = lambda body, t: {"body": body, "createdAt": iso(t), "author": {"login": "igalgerman"}}
    pr = {"number": 9, "headRefName": "lane/701", "headRefOid": "a" * 40, "isDraft": False, "mergeable": "MERGEABLE", "autoMergeRequest": None, "labels": [], "title": "t701", "body": "Fixes #701",
          "statusCheckRollup": [{"conclusion": "SUCCESS", "status": "COMPLETED"}], "commits": [{"committedDate": iso(T0 - 7200)}], "files": [{"path": "/".join(("oren2", "talents.js"))}],
          "comments": [said("TEST: T2\nVERDICT: PASS", T0 - 3600)], "updatedAt": iso(T0)}
    merged, noted = [], []
    W._pl_read = lambda fields: (0, json.dumps([pr]))
    W.importlib.reload = lambda m: m
    W.merge_gap_note = lambda *a: noted.append(a)
    merge.merge_pr = lambda k: (merged.append(k), (0, f"PR #{k}: merged"))[1]
    def step(): CLOCK[0] += 300; W.mergegap_tick()
    step(); step()
    assert merged == [] and len(noted) == 1 and "tester" in noted[0][2], (merged, noted)
    pr["comments"].append(said("TEST: PASS", CLOCK[0]))
    for _ in range(8): step()      # the pass acts 30 min after the TEST: PASS
    assert merged and len(noted) == 1, (merged, noted)

def own_pr_wait_mark():
    """#5314 (26 Dec, canary #653, PR 6259): its run ended while the tests ran, so the task got the wait mark `blocked` + `auto-wait` for its own PR. Tests green, review PASS: the mark
    never ended (the cached look answered for the live one) and the merge step took it for a hold, so nobody merged. Each of the two is enough to get the PR merged in the canary's 20 min."""
    import merge
    n, sha, live, merged = 702, "a" * 40, [False], []
    task = {"number": n, "state": "OPEN", "labels": ["ready-for-agent", "pack", "canary"], "body": "## Acceptance\n- [ ] x"}
    checks = lambda status, end: [{"name": "tools", "workflowName": "tests", "status": status, "conclusion": end}]
    pr = {"number": 9, "state": "OPEN", "headRefName": f"lane/{n}", "headRefOid": sha, "isDraft": False, "mergeable": "MERGEABLE", "autoMergeRequest": None, "labels": [], "title": "canary",
          "body": f"Fixes #{n}", "statusCheckRollup": checks("IN_PROGRESS", ""), "commits": [{"committedDate": iso(T0 - 600)}], "files": [{"path": "tools/runner/.canary.md"}], "comments": [], "updatedAt": iso(T0)}
    def gh(*a, **k):
        if a[:2] == ("issue", "list"): return 0, json.dumps([{"number": n, "labels": [{"name": l} for l in task["labels"]]}])
        if a[:2] == ("pr", "diff"): return 0, "diff --git a/tools/runner/.canary.md b/tools/runner/.canary.md\n+canary\n"
        if a[:2] == ("issue", "edit"):
            for flag, val in zip(a[3::2], a[4::2]):
                if flag == "--add-label": task["labels"].append(val)
                elif flag == "--remove-label": task["labels"].remove(val)
                else: task["body"] = Path(val).read_text(encoding="utf-8")
        return 0, ""
    R.gh, R.head_oid_live = gh, lambda p: sha
    R.pr_waits, R.held_refuse = REAL_WAITS
    R.resume_lookup = lambda k: R.pr_resume_info(pr) if live[0] and k == n else None
    R.pr_rest.view = lambda p, repo, fields, *a, **k: (0, json.dumps({f: pr[f] for f in fields}))
    W._pl_read = lambda fields: (0, json.dumps([pr]))
    W.importlib.reload = lambda m: m
    merge.merge_pr = lambda k: (merged.append(CLOCK[0]), (0, f"PR #{k}: merged"))[1]
    def go(mins):
        for _ in range(mins):
            CLOCK[0] += 60
            W.auto_wait_pass({"open": [json.loads(json.dumps(task))], "prs": [{**pr, "comments_cut": True}]}, lambda k: task, lambda t: None)      # GitHub refused the comments of the cached list
            W.mergegap_tick()
    held = {"blocked", "auto-wait"}
    R.tests_wait(n, "pack", R.TestsPending("pending", 9), None)
    go(9); assert held <= set(task["labels"]) and "its open PR" in task["body"], task
    pr["statusCheckRollup"] = checks("COMPLETED", "SUCCESS"); passed = CLOCK[0]
    pr["comments"] = [{"body": "TEST: T0\nVERDICT: PASS", "createdAt": iso(passed), "author": {"login": "igalgerman"}}]
    go(20); assert held <= set(task["labels"]) and merged and merged[0] - passed <= 20 * 60, f"marked for its own PR, reviewed and green, not merged in 20 min: {merged}"
    live[0] = True      # the live look at the PR works again: the mark ends and the lane can take the task
    go(7); assert not held & set(task["labels"]) and "ready-for-agent" in task["labels"] and "Waits for" not in task["body"], task

def private_report():
    """#5945 (25 Dec, tasks 5924-5926): a picked task that needs a private report starts no cloud worker (it could not send the report); the trigger hands it to the executor, once."""
    import task_trigger as TT
    WORLD.issues[706].update(title="Private report: code reviews, factory and server points (18)", labels=["ready-for-agent", "pack", "P0"])
    started, sent, i = [], [], WORLD.issues[706]
    def labels(n, add=(), remove=()): L = WORLD.issues[n]["labels"]; L[:] = [l for l in L if l not in {*add, *remove}] + list(add); return True
    def start(chosen, wmap, **k):      # the poller: every pick goes through the real process()
        for c in chosen: labels(c["number"], add=["in-progress"], remove=["ready-for-agent"]); R.process(c, wmap[c["number"]])
        return [(c["number"], "started") for c in chosen]
    R.set_labels, R.start_chosen, R.find_pr, R.fast_ok = labels, start, lambda n, *a, **k: None, lambda l: False
    R.process_one = lambda issue, where="local": started.append(issue["number"]) or WORLD.add_run(issue["number"]) or "DONE"
    state = {}
    def trigger(): TT.tick(send=lambda to, text: sent.append((to, text)) or 0, alarm=lambda *a: None, now=CLOCK[0], cfg={"groups": {}}, st=state, issues=WORLD.open())
    for _ in range(12): minutes(10); trigger()
    assert 706 not in started and started, f"the private report task started in a lane: {started}"
    assert [to for to, t in sent if "#706" in t] == ["executor"], (i["labels"], sent)
    working("the other tasks run")

def owner_merge_approver():
    """#5937 (25 Dec): reviewed, green owner-merge PRs with no owner-only reason got an owner card and no approver. The merge-gap pass starts ONE approver per head."""
    import mergegap, review_log
    steady()
    head, started, cards = "a" * 40, [], []
    R._approver_files = lambda pr, log=None: ([{"path": "tools/runner/stats.py", "status": "modified"}], {})
    R._approver_files_read = lambda pr, log=None: (*R._approver_files(pr), "ok")
    R.remote.start = lambda *a, **k: started.append(k.get("name")) or {"ok": True}
    review_log.record(31, head, "opus", "medium", "review", "pass", R.RUNS)
    pr = {"number": 31, "title": "t", "body": "Fixes #701", "headRefOid": head, "headRefName": "lane/701", "isDraft": False, "mergeable": "MERGEABLE",
          "labels": [{"name": "owner-merge"}], "files": [{"path": "tools/runner/stats.py"}], "autoMergeRequest": None,
          "statusCheckRollup": [{"name": "tools", "status": "COMPLETED", "conclusion": "SUCCESS"}], "commits": [{"committedDate": iso(T0)}],
          "comments": [{"body": "VERDICT: PASS", "createdAt": iso(T0 + 60), "author": {"login": "igalgerman"}}]}
    for _ in range(3):
        CLOCK[0] += 300
        mergegap.tick(R.gh, lambda k: (1, "PR has label owner-merge"), W.merge_gap_note, R.RUNS / "mergegap.json", now=CLOCK[0], read_prs=lambda: [pr],
                      card=cards.append, gate=lambda r: "closed", declined=lambda r: "")
    assert started == ["approver-31"] and cards == [], (started, cards)
    assert not alarm_keys(), alarm_keys()

def lost_timer():
    """#5858 (24 Dec): a restart deleted the one-off timer that was to end a temporary override. Now the end time is a file: a watchdog
    that starts long after it (nothing in memory) puts the value back in the file and in its own settings, once."""
    import localcfg, tomllib
    h = Path(tempfile.mkdtemp(prefix="tmpo-"))
    (h / "config.toml").write_text("budget_zero = true\n", encoding="utf-8")
    localcfg.temp_set("budget_zero", False, CLOCK[0] + 600, h, R.RUNS, now=CLOCK[0])
    W.temp_override_tick(CLOCK[0], here=h)
    assert R.CFG["budget_zero"] is False, "a new override must reach the running watchdog"
    CLOCK[0] += 7200
    W.temp_override_tick(CLOCK[0], here=h)
    assert tomllib.loads((h / "config.local.toml").read_text(encoding="utf-8")) == {} and R.CFG["budget_zero"] is True, R.CFG.get("budget_zero")
    W.temp_override_tick(CLOCK[0] + 60, here=h)
    assert len([n for n in WORLD.notes if "#5858" in n]) == 1 and not alarm_keys(), (WORLD.notes, alarm_keys())
    import inspect
    assert 'step("temp_override_tick", temp_override_tick)' in inspect.getsource(sys.modules["watchdog"].tick)


def old_gh_checks():
    """#5949 (25 Dec): the server's gh 2.45.0 has no --json on `pr checks`: a finished test run was read as 'no checks' and the task ended STUCK with 'CI timed out'.
    Finished tests are acted on; a read that fails to the end of the wait is said as that."""
    import budget, review_log
    sha, tests = "a" * 40, {}
    def old_gh(argv, *a, **k):
        a_, done = [str(x) for x in argv], lambda rc, out="", err="": subprocess.CompletedProcess(argv, rc, out, err)
        if a_[0] != "gh": return done(1, "", "no processes in tests")
        if a_[1:3] == ["pr", "checks"]: return done(1, "", "unknown flag: --json")
        path = next((x for x in a_ if x.startswith("repos/")), "")
        if "/check-runs" in path:
            if tests["conclusion"] == "unreadable": return done(1, "", "gh: Server Error (HTTP 500)")
            return done(0, json.dumps({"check_runs": [{"name": "tools", "status": tests["status"], "conclusion": tests["conclusion"], "started_at": iso(T0), "check_suite": {"id": 1}}]}))
        if "/actions/runs" in path: return done(0, json.dumps({"workflow_runs": [{"check_suite_id": 1, "name": "tests"}]}))
        if path.endswith("/pulls/9"): return done(0, json.dumps({"number": 9, "state": "open", "head": {"sha": sha, "ref": "lane/701"}, "mergeable": True}))
        return done(1, "", "gh: Not Found (HTTP 404)")
    subprocess.run, R.gh, R.run = old_gh, REAL_GH, REAL_RUN
    budget.graphql_room = lambda *a, **k: False
    ghcache.pr_rollup = lambda *a, **k: None
    review_log.head_covered = lambda *a, **k: True
    R.remote.pr_where = lambda *a, **k: (9, "lane/701", R.REPO)
    R.carry_main_moves = lambda pr, br, wt, sha, log: sha
    R.merge_ok_wait = R.disable_auto = lambda *a, **k: None
    R.merge_block, R.mech_update = lambda *a, **k: "", lambda *a, **k: (0, "", "")
    log = R.RUNS / "old_gh.log"
    def ends(status, conclusion):
        tests.update(status=status, conclusion=conclusion); log.write_text("", encoding="utf-8")
        return R.ci_integrate(701, tempfile.gettempdir(), str(log), None, sha)
    assert ends("completed", "failure") == (6, "CI RED\ntools")
    rc, out = ends("completed", "success"); assert rc == 7 and out.startswith("CI green"), (rc, out)      # seen as green; this GitHub takes no merge
    rc, out = ends("completed", "unreadable")
    assert rc == 7 and out.startswith("CI checks could not be read") and "HTTP 500" in R.integrate_failure(rc, out), (rc, out)
    assert "cannot read the checks of PR #9" in log.read_text(encoding="utf-8")

def empty_branch_read():
    """#5851 (25 Dec): two tasks were blocked at the fix round with 'the head branch of PR #n is unreadable'; a read a moment later worked. GitHub answers once with an empty body:
    the retry must reach GitHub, not the empty answer kept by the pass memo or the ETag store."""
    asked, healthy = [], []
    def fake(argv, *a, **k):
        a_, done = [str(x) for x in argv], lambda rc, out="", err="": subprocess.CompletedProcess(argv, rc, out, err)
        if a_[0] != "gh" or not any(x.endswith("/pulls/9") for x in a_): return done(1, "", "no processes in tests")
        asked.append(a_); head = "" if "-i" not in a_ else 'HTTP/2.0 200 OK\nEtag: W/"x"\r\n\r\n'
        if any(x.startswith("If-None-Match") for x in a_): return done(1, 'HTTP/2.0 304 Not Modified\nEtag: W/"x"\r\n\r\n', "gh: HTTP 304\n")
        return done(0, head + ("lane/701\n" if len(asked) > 1 and healthy else ""))
    subprocess.run, R.gh, R.run = fake, REAL_GH, REAL_RUN
    R.remote._sleep = lambda s: None
    with ghcache.pass_memo():
        try: R.run_branch(701, 9); assert False, "no branch was read"
        except R.remote.ReadRefused as e: assert R.is_transient(e)
        assert len(asked) == R.remote.RETRIES, asked
        asked.clear(); healthy.append(1)
        assert R.run_branch(701, 9) == "lane/701", asked
    assert "PR #9" in (R.RUNS / "runner.log").read_text(encoding="utf-8")

def held_pr_file_taken():
    """#5830 (25 Dec): a task whose PR waited for the merge OK read ready, blocked, ready four times in 90 min: a run that took one of its files, or one unread gate, ended its mark.
    The real watchdog pass, pick rules and pr_waits: the mark stays through both and goes when the gate opens."""
    import watchdog as W
    sha, gate, by = "a" * 40, ["closed"], {702: {"number": 702, "state": "OPEN", "labels": ["ready-for-agent"], "body": "Files: tools/a.py\n## Acceptance\n- [ ] x"}}
    pr = {"number": 9, "state": "OPEN", "headRefName": "lane/702", "labels": [], "body": ""}
    def gh(*a):
        if a[0] == "label": return 0, ""
        i = by[int(a[2])]
        for flag, val in zip(a[3::2], a[4::2]):
            if flag == "--add-label": i["labels"].append(val)
            elif flag == "--remove-label": i["labels"].remove(val)
            else: i["body"] = Path(val).read_text(encoding="utf-8")
        return 0, ""
    R.gh, R.MERGE_OK, R.MERGE_OK_POST, R._mark_refused = gh, lambda *a: gate[0], lambda *a: None, lambda *a: None
    R.pr_waits, R.held_refuse = REAL_WAITS
    R.resume_lookup = lambda n: {"pr": 9, "mergeable": "MERGEABLE", "verdict": "VERDICT: PASS", "sha": sha, "review": "", "test": "", "ci_red": []} if n == 702 else None
    hold = R.RUNS / "702" / "merge_ok_hold"; hold.parent.mkdir(parents=True, exist_ok=True)
    def one(state):
        gate[0] = state; hold.write_text(json.dumps({"pr": 9, "sha": sha}), encoding="utf-8"); (R.RUNS / "auto_wait_pr.json").unlink(missing_ok=True)
        W.auto_wait_pass({"open": json.loads(json.dumps(list(by.values()))), "prs": [pr]}, by.get, lambda t: None)
        return set(by[702]["labels"])
    held = {"blocked", "auto-wait"}
    assert one("closed") == held, by
    by[703] = {"number": 703, "state": "OPEN", "labels": ["in-progress"], "body": "Files: tools/a.py"}
    assert one("closed") == held, "a run took its file: still held for the merge OK"
    del by[703]
    assert one("error") == held, "one unread gate ends no wait"
    assert one("open") == {"ready-for-agent"}, by

def budget_brake_lifted():
    """#5995 (25 Dec 12:33): the 1 h budget-0 brake was used up, the forecast had room again, and one worker ran until midnight while 6 to 7 tasks were startable."""
    R.measured_rates = lambda hist, now: {"base_h": 0.1, "cost": 0.3, "busy": 1.0, "source": "measured"}
    brake = lambda: (R.RUNS / "governor.json").write_text(json.dumps({"at": CLOCK[0] - 20 * 60, "lanes": 1, "stop": False, "why": "w", "budget_zero_capped": CLOCK[0] - 1800}), encoding="utf-8")
    WORLD.week = 85.0; brake(); minutes(30)
    assert len(WORLD.workers()) == 1, f"no room in the week: the floor worker only: {WORLD.workers()}"
    WORLD.week = 20.0; minutes(30)
    assert len(WORLD.workers()) > 1, f"the forecast has room: {WORLD.workers()} {(R.RUNS / 'governor.json').read_text(encoding='utf-8')[:600]}"

def codex_no_host():
    """#5997 (24-25 Dec): the server's Codex had no code-mode host: 37 runs did nothing, each ended as a failure of its task, and the next task started. The run's
    real event lines -> the result line -> the router: the provider is blocked after the first one, and the extra slot starts no second task on it."""
    import codex_task as T, provider_run as X, providers as P
    host = "Code Mode is unavailable because failed to spawn code-mode host /opt/codex/codex-code-mode-host: host executable was not found."
    out = "\n".join(json.dumps(e) for e in ({"type": "thread.started", "thread_id": "a-1"}, {"type": "item.completed", "item": {"type": "error", "message": host}},
                                            {"type": "item.completed", "item": {"type": "agent_message", "text": "RESULT: FAILED the workspace cannot be edited"}}, {"type": "turn.completed"}))
    ran, now = [], 1_800_000_000.0
    def run(n, e, c): ran.append(n); return 1, "RESULT: FAILED " + T.parse(out, "", 0, False)["why"]
    c = tomllib.loads((Path(__file__).resolve().parent / "config.toml").read_text(encoding="utf-8")); c["role_routing"] = {r: "router" for r in P.ROLES}
    use = {"claude": {"pct": 30, "reset": now + 3e5}, "codex": {"pct": 0, "reset": now + 3e5}}
    for n in (701, 702): assert "wait" in X.worker(n, ["pack", "model:opus", "effort:medium"], c, runs=R.RUNS, now=lambda: now, run={"codex": run}, usage=use, only="extra"), n
    assert ran == [701], f"a second task started on the broken Codex: {ran}"
    assert [b["kind"] for b in P.state(R.RUNS)["blocks"].values()] == ["error"], P.state(R.RUNS)

def codex_failed_fix():
    """#6272 (26 Dec): 8 Codex fix runs that ended FAILED with nothing pushed used up the fix rounds of 4 PRs, two of them while the failed check's CI was still going.
    The real automatic pass and the real handoff: no start while the log cannot be read, one failed run, no second one, the task is a Claude lane's and nobody alarms."""
    import codex_auto as A, codex_task as T, provider_run as X, providers as P, types
    env = types.SimpleNamespace(runs=R.RUNS / "codex")
    labels = WORLD.issues[701]["labels"]; labels.remove("ready-for-agent"); labels.append("hand")
    def set_labels(n, add=(), remove=()):
        WORLD.issues[n]["labels"] = [l for l in WORLD.issues[n]["labels"] if l not in remove] + [l for l in add if l not in WORLD.issues[n]["labels"]]
        return True
    R.set_labels = set_labels
    T.record_approval(env, 701, "words", "astra", "high"); P.note_record(701, "worker", {"provider": "codex"}, R.RUNS)
    ran, going = [], [True]
    def fails(n, model, effort): ran.append(n); T.start_fix_mark(env, n); return 1
    def auto(): A.tick(env, fails, R.FIX_ROUNDS, lambda n: {"pr": 9, "ci_red": ["tools"], "sha": "a" * 40}, lambda i: "merge", lambda n, t: None,
                       handoff=lambda n: X.to_claude(R, n), alive=lambda pid: True, ci_going=lambda n, pr: going[0])
    auto(); assert not ran and T.rounds(env, 701) == 0 and "hand" in WORLD.issues[701]["labels"], "a fix started while CI was still going"
    going[0] = False
    for _ in range(4): auto()
    assert ran == [701] and T.rounds(env, 701) == 0, f"{ran}: the failed run used a round or ran again"
    assert not X.has_it(701, R.RUNS) and {"ready-for-agent"} <= set(WORLD.issues[701]["labels"]) and "hand" not in WORLD.issues[701]["labels"], WORLD.issues[701]
    minutes(5); assert 701 in WORLD.workers(), f"no Claude worker took the PR: {WORLD.workers()}"
    assert not alarm_keys(), alarm_keys()

def permission_cards():
    """#6034 (25 Dec): five cloud sessions hung about 9 to 13 h on a permission card: `rm -f shots/*` and `rm ../../../r3.py` after a `cd`, and `sed -n` on a saved tool output.
    The real start of every kind of cloud session (worker, reviewer, tester, approver, fix, lane A) through a fake hc: its prompt forbids what opened the cards."""
    import approver, owner_order, tester
    lane_a = owner_order.LANE_A_MARK + " " + owner_order.lane_a_prompt(716, R.REPO, cloud=True)
    kinds = {"worker": R.remote_worker_prompt(711, "pack"), "reviewer": R.remote_review_prompt(712, 9), "tester": tester.prompt(713, 9, "T3", "https://x"),
             "approver": approver.prompt(714, 9, "a" * 40, R.REPO, "c0de"), "fix": R.remote_fix_prompt(715, "VERDICT: FIX x", "lane/715", 9), "lane A": lane_a, "long": "x" * 200_000}
    for i, (kind, task) in enumerate(kinds.items()):
        calls = []
        assert R.remote.launch(711 + i, task, ".", run=lambda c, env=None: (calls.append(c), (0, ""))[1])["ok"], kind
        sent = calls[-1][-1]
        for must in ("permission card", "fresh output folder", "never delete files to clean up", "tool-results", "Read tool", "never with sed", "update_environment", "QUESTION:"):
            assert must in sent, f"{kind}: {must!r} is not in the prompt"
        assert owner_order.is_lane_a_task(sent) == (kind == "lane A"), kind
        assert "--permission-mode bypassPermissions" in " ".join(calls[-1]), "the permission mode stays as it was"

def backup_dies():
    """#6017 (25 Dec 17:35-19:38): the Drive upload ran inside the watchdog, passed its memory limit and died with it every hour, with no error. Now the watchdog only starts
    a process; one that dies each time is started again every hour, and the outage is exactly one alarm that says why."""
    begun = []
    class Dies:      # started, then killed before it could say anything
        def __init__(self, cmd, *a, **k): begun.append((CLOCK[0], cmd[2:], k.get("start_new_session"))); self.pid = 1 << 30
    subprocess.Popen = Dies
    home = Path(os.environ["OREN_HOME"]); (home / "drive_token.json").write_text('{"daily": true}', encoding="utf-8"); R.RUNS.mkdir(parents=True, exist_ok=True)
    raised, lines = [], []; W.alarm = lambda rule, subject, text, **k: raised.append(text) or "told"; W.log = lines.append
    for _ in range(28 * 12): CLOCK[0] += 300; W.backup_tick()
    state = R.RUNS / "backup_drive.json"
    assert all(c == ["upload", "--state", str(state)] and (own or os.name == "nt") for _, c, own in begun), begun[:2]
    assert len(begun) == 28 and all(b[0] - a[0] == 3600 for a, b in zip(begun, begun[1:])), begun
    assert len(raised) == 1 and "BACKUP" in raised[0] and "died without a result" in raised[0], raised
    assert sum(x.startswith("backup to Drive failed: ") for x in lines) == 28, lines

def dead_launches():
    """#3574 (24 Dec 20:07): a pass said "11 started, 0 free" while 10 of the 11 runs had ended within 90 s. The real end of each run -> the pass log says which start holds
    no lane and why, the lanes read as free, and the next passes fill them."""
    real, dead = R.start_chosen, []
    def start(chosen, wmap, **k):
        for c in chosen:
            if len(dead) < 3: dead.append(c["number"]); R.process(c, "remote")
        return [(c["number"], "started") for c in chosen]
    R.start_waits, R.process_one = (lambda issue: ""), (lambda issue, where="local": "WAITING: cloud start refused (busy), held 1 h")
    WORLD.usage(); R.start_chosen = start
    with contextlib.redirect_stdout(io.StringIO()): R.run_pass()
    log = (R.RUNS / "pass_steps.log").read_text(encoding="utf-8")
    assert dead and all(f"started #{n} holds no lane: ended (WAITING: cloud start refused" in log for n in dead), log
    assert json.loads((R.RUNS / "pass.json").read_text(encoding="utf-8"))["free"] >= len(dead), "a lane whose run ended is free"
    R.start_chosen = real; minutes(5); working("the free lanes are filled")

globals()[sys.argv[1]]()
print(f"ok {sys.argv[1]}: workers {WORLD.workers()}, alarms {alarm_keys()}")
