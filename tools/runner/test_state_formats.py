"""#2488: a state-file format change must keep reading the old format (#2304: a new gh_limited.json marker format broke every runner start).

Every state file the runner or watchdog reads under .runs has an old-format fixture in tools/runner/testdata/state/<name> and a
reader call here (STATE_FILES: the list). Each case copies the fixture into a fresh .runs, calls the code that reads it and must not raise.
COVERAGE: the test scans the tool sources for every file name under .runs; a name that is neither in STATE_FILES (with its fixture file)
nor in OTHER (with the reason it is not a state file) FAILS with its name, so a new state file cannot be added without a fixture.
Changing a format: keep reading the old one, then add the old shape to the fixture (FLOW.md, "State files").
Run: python3 tools/runner/test_state_formats.py"""
import importlib, json, os, re, shutil, sys, tempfile, time
from pathlib import Path
RUNS = Path(tempfile.mkdtemp(prefix="runs-state-"))
os.environ["RUNNER_RUNS"] = str(RUNS); os.environ["OREN_TEST"] = "1"
HERE = Path(__file__).resolve().parent
FIX = HERE / "testdata" / "state"
sys.argv.append("--dry-run"); sys.path.insert(0, str(HERE))
import fakegh; fakegh.install()
import repos; repos.GAME = ""

NOW = 1700000100


def m(name): return importlib.import_module(name)
def call(mod, fn, *a, **kw): return lambda: getattr(m(mod), fn)(*a, **kw)
def attr(mod, fn, name, *a):
    """The reader keeps its path in a module constant read at import: point it at the fixture copy, then call."""
    return lambda: getattr(m(mod), fn)(*a)


def _skeptic_log():
    S = m("skeptic"); assert len(S.read_log(RUNS)) == 3 and S.line_for(6, RUNS)["code"] == "Q2" and "Skeptic hint" in S.hint_for(6, RUNS)      # #4344: an old line without `assumed` / `doubtful` still reads
def _skeptic_tick(issues):
    m("skeptic").tick(NOW, RUNS, ask_fn=lambda t: (False, "no model in a test"), cache={"open": issues, "closed": [], "prs": []}, mode="on")
def _gate_pass(name):
    """#4344: the start gate reads its old state / needs-update record at the pass start and the first ask of an issue; a broken file means 'starts as today'."""
    H = m("hygiene_hooks"); H.IO.clear(); H.IO["runs"] = str(RUNS)
    iss = [{"number": 5, "title": "Follow-up: x", "body": "", "labels": [{"name": "creator:followup"}, {"name": "ready-for-agent"}], "createdAt": "2023-11-14T20:00:00Z"}]
    H.begin_pass(iss, {"lanes": 1}, NOW, runs=RUNS, cache={"open": iss, "closed": [], "prs": []}); H.refuse(5); H.gate_tick(NOW, RUNS); H.IO.clear()
def _gov_hold(): m("runner").gov_hold({"lanes": 3, "mode": "normal", "hold": 0}, NOW)
def _limited():
    G = m("ghcache")
    assert G.is_limited("app", NOW) in (True, False) and G.is_limited("app", NOW, res="core") in (True, False)
    G.mark_limited("app", "secondary rate limit", now=NOW, res="core", caller="test")      # the writer reads the marker too
def _override(): m("runner").lane_order(NOW, None)
def _pace(): m("pace").load(RUNS)
def _pc(): m("pcload").busy(RUNS, NOW); m("pcload").load(RUNS)
def _lanes():
    L = m("lanes"); L.clear_state(RUNS, 0)
def _core_limit(): m("core_limit").current({"max_core_min": 1, "max_core_max": 4}, RUNS / "core_limit.json")
def _starts():
    m("starts").count(1, RUNS)
    _sub("model_starts.json", "1"); R = m("run_cap")      # #4411: an old cap hold (no cap_pending) is still the cap's hold and has nothing to finish
    assert R.cap_hold(1, RUNS) and m("starts").count(1, RUNS) == 1
    noop = lambda *a, **k: None
    assert R.watchdog_tick([{"number": 1, "labels": ["blocked", "manual"], "updatedAt": ""}], NOW, set_labels=noop, file_issue=noop, start_planner=noop, comment=noop, runs=RUNS, lim=6) == []
def _usage_by_entity(): m("usage_entities").load()
def _sweep(): m("watchdog")._load_seen()
def _self_restart(): m("watchdog")._self_restart_at()
def _last_pass(): m("watchdog").last_pass_start()
def _refused(): m("runner").refusal_state()
def _dead(): m("runner").dead_state()
def _held(): m("runner").issue_held(7, 1700000100)
def _login(): m("login_watch").active(RUNS / "login_revoked.json")
def _login_days():
    """#5722: the days-left state: a login told once stays told, its check still answers."""
    L = m("login_watch"); told = []
    assert L.days_ok("Claude", NOW, RUNS / "login_days.json") is False
    L.days_tick(NOW, lambda now: {"Claude": (True, 1700300000)}, told.append, RUNS / "login_days.json", log=lambda t: None); assert not told, told
def _journal_state():
    E = m("journal_events"); assert E.workers_view(RUNS, NOW)["workers"][0]["task"] == 7001 and E.lanes_view(RUNS, NOW)["cap"]["value"] == 3      # #2758: the old shape still reads
    assert E.incidents_view(RUNS, NOW)["open"][0]["correlation_id"] == "inc-sos-1ac3f2a00-ab12"; E.incident_open(RUNS, "sos", "sos", "sos", "orchestrator", NOW)      # #2759
    E.record_workers(RUNS, NOW, [7001], {7001}); E.record_lanes(RUNS, NOW, [7001]); E.on_stat(RUNS, 7001, "pack", "start", {})                      # and the writers keep it
def _journal_newest():
    _sub("newest.json", "journal"); J = m("factory_journal"); assert J.newest_ts(RUNS) == 1800000000.5; J.append(source="runner", event="x", ts=1800000001, runs=RUNS)      # #2895: the newest-event time
def _journal_trim():
    _sub("trim.json", "journal"); J = m("factory_journal"); assert J.info(RUNS)["last_trim"]["files"] == 2; J.append(source="runner", event="x", runs=RUNS)      # #2895: the last trim note
def _journal_items():
    _sub("items.json", "journal"); I = m("journal_items"); J = m("factory_journal"); J.append(source="runner", event="x", task=7001, ts=NOW, runs=RUNS)      # #2782: the cached item info
    assert I.lookup(RUNS, NOW)["list"][0]["t"] == "Old cached title"; I.refresh(RUNS, NOW, cache={"ts": NOW, "open": []})                        # and a refresh keeps an entry the snapshot lacks
    assert I.lookup(RUNS, NOW)["list"][0]["t"] == "Old cached title"
def _journal_merges():
    M = m("journal_merges"); assert M.tick(RUNS, NOW + 1, lambda *a: (1, "no network")) == 0      # #2895: the old shape (at + backfilled) is read: within 10 min no GitHub read happens
def _read_json(name): return lambda: m("runner")._read_json(name)

def _sub(name, sub):
    """The reader looks in a sub-folder of .runs (issue folder, owner_apply): move the fixture there first."""
    d = RUNS / sub; d.mkdir(exist_ok=True); shutil.copy(RUNS / name, d / name)
def _queued_job():
    """#5283/#5309: a job left in the write queue (jobq/<time>-<id>.json) is read, posted once and removed."""
    _sub("jobq_job.json", "jobq"); (RUNS / "jobq" / "jobq_job.json").rename(RUNS / "jobq" / "00001700000000000000000-j0a1b2c.json")
    Q = m("jobq"); ran = []
    assert Q.drain(lambda j: (ran.append(j["payload"]["repo"]), (True, ""))[1], lambda j: True, runs=RUNS, now=NOW) == ["j0a1b2c"] and ran == ["o/r"] and not Q.jobs(RUNS)
def _answer(): _sub("answer.json", "1"); m("runner").pending_answer(1); m("runner").take_answer(1)
def _approved(): _sub("approved.json", "owner_apply"); m("owner_apply").approved({"kinds": {}}, home=RUNS)
def _remote(): _sub("remote.json", "1"); assert m("qwin").session_of(1) == "s"
def _providers():
    P = m("providers"); st = P.state(RUNS); assert P.blocked(st, "codex", "local", "sol", NOW) and P.view(P.cfg(), RUNS, NOW)["rows"]      # #5061: a block, a kept usage reading, the last move
def _grades(): P = m("providers"); assert P.grade_of(P.cfg(), "sol.low", P._load(RUNS / "grades.json", {})) == 88.0
def _grades_proposal(): assert len(m("providers").approve(RUNS, NOW)) == 1 and m("providers").approve(RUNS, NOW) == []
def _site_grades():      # #6188
    P = m("providers"); c = {**P.cfg(), "site_grades": {"author_ok": "2026-12-30"}}
    c["grades"] = {**c["grades"], "start": {**c["grades"]["start"], "sol.low": 86.0}}
    assert P.live_grades(c, RUNS)["sol.low"]["grade"] == 87.0 and P.measured(c, RUNS, NOW)["guess"] == {"sol.low": 3} and m("site_grades").undo(c, RUNS)
def _record(): _sub("record.json", "1"); assert m("providers").record(1, RUNS)["implementer"]["model"] == "sol"
def _waitcp(): _sub("wait_checkpoint.json", "1"); assert m("waitcp")._take(1, RUNS)
def _voice_health():
    V = m("voice_health"); assert V.latest(RUNS / V.FILE, NOW)["bad"] == 1
    V.tick(RUNS / V.FILE, lambda *a, **k: None, now=NOW + V.POLL_S, fetch=lambda: None)
def _ctl_sessions(): m("recover").record_session(RUNS, "orchestrator", "s2", "/x"); m("usage_entities").control_session_map(RUNS)
def _usage_mon(name): return lambda: m("usage_monitor")._read(name, {})
def _pc_tick(): m("pcload").tick([], lambda *a: None, lambda *a: None, now=NOW, sample={"cpu": 1, "ram_free": 5, "procs": []}, runs=RUNS, st={})
def _three(): m("three_repos").tick(lambda *a: None, now=NOW, gh=lambda *a, **k: (0, "[]"))
def _main_idle(): m("main_idle").run(m("runner"), lambda *a: None, lambda *a: None, now=NOW, state_file=RUNS / "main_idle.json", read=lambda: None)
def _credit_budget(): m("credit_watch").snapshot_tick(NOW, lambda *a, **k: None, runs=RUNS, path=RUNS / "credit_budget.json", log=lambda *a: None)
def _pool_wait():
    job = {"created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(NOW - 600)), "started_at": None}     # a 10-min wait: decide() uses the saved streak
    m("pool_wait").tick(NOW, lambda: [job], lambda t: None, RUNS / "pool_wait.json", log=lambda *a: None)
def _spp(): m("starts_per_pr").comment_once("2020-01-01", lambda *a, **k: (1, ""))

def _d1_tick():
    """#2623: the hourly D1 rows_read gate reads its old state (last tick, levels sent today) and still alarms a new level."""
    M = m("d1_meter"); (RUNS / M.TOKEN_FILE).write_text("t", encoding="utf-8"); sent = []
    r = m("d1_meter_tick").tick(now=NOW, state_file=RUNS / "d1_meter_tick.json", alarm=lambda *a, **k: sent.append(a[1]), read=lambda: (4_000_000, 0), token_home=RUNS)
    assert r["ok"] and sent == ["d1-75"], (r, sent)

def _d1_size():
    """#5789: the daily size check reads its state (last good day, last unknown day) and does not check twice a day."""
    r = m("d1_meter_tick").size_tick(now=NOW, state_file=RUNS / "d1_size_tick.json", alarm=None, read=lambda: {"main": 1, "voice": [], "limit": 10})
    assert r.get("skipped") == "gate", r

def _wd(name): return lambda: m("watchdog").read_state(RUNS / name)
def _changed(): _sub("changed.json", "owner_apply"); m("owner_apply").last_notice(RUNS / "owner_apply" / "changed.json")
def _script_heads():
    L = m("script_heads").links(RUNS); assert L["def5678"]["old"] == "abc1234" and len(L) == 2, L      # a broken line is passed over

def _review_log():
    R = m("review_log"); assert R.opus_pass(7, "abc1234", RUNS) and not R.opus_pass(8, "fed4321", RUNS); R.carry(7, "abc1234", "new9999", RUNS)
def _skill_usage():
    """#3836: a row written before the fix (session id cut to 40 chars) is still read by the alarm, and the same session written again with its full id replaces it."""
    S = m("skill_usage"); rows = [json.loads(l) for l in (RUNS / "skill_usage.jsonl").read_text(encoding="utf-8").splitlines()]
    assert S.alarm_text(rows, now=rows[0]["ts"] + 5) == "", rows   # #4630: a legacy comment row (no new_pr mark) no longer alarms for pr
    full = rows[0]["session"] + "WXYZ"
    S.record({"ts": rows[0]["ts"] + 9, "session": full, "role": "worker", "used": ["pr", "tdd"], "failed": [], "missing": []}, RUNS)
    after = [json.loads(l) for l in (RUNS / "skill_usage.jsonl").read_text(encoding="utf-8").splitlines()]
    assert len(after) == len(rows) and full in [r["session"] for r in after] and rows[0]["session"] not in [r["session"] for r in after], after
def _pc_mem():
    """#2762: the old row file is appended to (record_mem), never rewritten from scratch: an old row must survive and the new one must be added."""
    _sub("pc_mem.jsonl", "health"); P = m("pcload")
    P.record_mem({"ram_total": 16 * 1024 ** 3, "ram_avail": 6 * 1024 ** 3, "procs": []}, NOW, RUNS)
    assert len((RUNS / "health" / "pc_mem.jsonl").read_text(encoding="utf-8").splitlines()) == 2
def _sos_ticks():
    """#2740: the tick log reads old rows (missing fields, a broken line) and appends a new one."""
    S = m("sos"); assert len(S.tick_rows(RUNS)) == 2; S.log_tick(RUNS, S.tick_row(NOW, [], 0, 0, 0, None, {}, "")); assert len(S.tick_rows(RUNS)) == 3
def _handoff(): m("handoff").request_refresh(RUNS / "handoff.json", "orchestrator", NOW)
def _owner_task():
    O = m("owner_task"); O.state_line(O._load(RUNS).get("workers") or [])          # startup line / board read it as-is
    O.governor_tick(NOW, {}, [], runs=RUNS, alarm=lambda *a, **k: None)          # the watchdog tick reads the old state, then rewrites it

def _alive():
    """#5336: the PC's server state (down mark, told logins) reads the old shape: a marked outage recovers once, a told login stays quiet."""
    sys.path.insert(0, str(HERE.parent / "move")); A = m("alive"); sent = []
    A.tick({"alive": {"machines": {"server": ["x"]}}}, NOW, probe=lambda a: {"beat_age": 1, "tools": {"Claude": "expired"}},
           alarm=lambda rule, *a: sent.append(rule) or "told", state=RUNS / "alive.json")
    assert sent == ["SERVER-UP"], sent

def _harden():
    """#5335: the login watch's state (where it read to, the logins told) keeps a told stranger quiet in the old shape."""
    sys.path.insert(0, str(HERE.parent / "move")); H = m("harden"); sent = []
    (RUNS / "expected_logins").write_text("factory SHA256:ok\n", encoding="utf-8")
    line = f"{NOW:.6f} box sshd[1]: Accepted password for root from 203.0.113.9 port 1 ssh2\n"
    assert H.watch(run=lambda a: (0, line), send=lambda t: sent.append(t) or True, expected=RUNS / "expected_logins",
                   state=RUNS / "harden_watch.json", now=NOW) == 0
    assert sent == [], sent

def _selfcheck():
    """#5520: the server self-check's memory (told problems) keeps a told low disk quiet in the old shape."""
    sys.path.insert(0, str(HERE.parent / "move")); C = m("selfcheck"); sent = []
    root = RUNS / "server"; (root / "etc/factory-harden").mkdir(parents=True, exist_ok=True)
    C.tick(lambda rule, subject, text: sent.append(subject) or "told", run=lambda a: (127, ""), root=root, runs=RUNS, now=NOW, free_gb=lambda: 8.0)
    assert "disk" not in sent, sent

def _worker_place(check):
    """#5325: where a worker runs, who ordered it, and the last look at its tab."""
    def run(): assert check(m("worker_place"), lambda me: {"this_machine": me, "machines": {"pc": {}, "server": {}}})
    return run
def _placement():
    """#5323: `split` keeps settings that broke from looking like one machine, and `alarmed` keeps a told fault quiet."""
    P = m("placement"); old, sent = P.local_error, []; P.local_error = lambda: "torn"
    try: assert "torn" in P.why_not("control", RUNS, {}, alarm=lambda g, t: sent.append(g)) and not sent
    finally: P.local_error = old

def _main_red_hold():
    """#6273: an old main-red hold is still read: the PR keeps waiting while it cannot be read live."""
    _sub("main_red_hold.json", "7"); R = m("runner")
    old, R.cur_repo = R.cur_repo, lambda: "o/r"      # the fixture names no real repo (test_repos.py)
    try: R.main_red_gate(7, 5, data={})
    except R.MainRedWaiting: return
    finally: R.cur_repo = old
    raise AssertionError("the old hold was not read")

def _pr_hold():
    """#6838: a PR-label hold is still read: the task keeps waiting while the PR cannot be read."""
    _sub("pr_hold", "7"); R = m("runner")
    old, R.gh = R.gh, lambda *a, **k: (1, "no read in a test")
    try: assert R.held_pr(7) is True
    finally: R.gh = old

# the list the issue asks for: file name -> the call that reads it (the PR body prints this list)
def _temp_overrides():
    L = m("localcfg"); assert L.temp_tick(NOW, RUNS / "no-config", RUNS, lambda t: None) == ["budget_zero"]      # #5858: a record before its end: read, nothing done

def _pass_holds():
    assert m("ready_hold")._pass_holds(m("runner"), now=NOW) == {"80": "pr_wait", "81": "same_file"}


STATE_FILES = {
    # sorted-list: start (#5281: one entry per line, sorted; tools/runner/test_list_files.py)
    "act.json": lambda: m("health_act").load_act(RUNS),
    "actions_health.json": lambda: m("actions_health").wait_reason("none", NOW, RUNS),
    "ai_observer.state.json": call("ai_observer", "load_state"),
    "alerts.json": call("alerts", "load"),
    "alive.json": _alive,                                                     # #5336 (written by tools/move/alive.py)
    "answer.json": _answer,
    "approved.json": _approved,
    "ask_ledger.json": call("ask_ledger", "tick", lambda *a: None, RUNS, NOW),
    "asks.json": call("ask_registry", "load", RUNS),
    "away.json": lambda: m("away").active(1.0e9, RUNS),
    "away_care.json": lambda: m("away_care").load_state(RUNS / "away_care.json"),
    "backoff.json": call("backoff", "load", RUNS / "backoff.json"),
    "beatcheck.json": lambda: m("beatcheck").load_state(RUNS / "beatcheck.json"),
    "canary.json": call("canary", "_load"),
    "changed.json": _changed,
    "ci_gate.json": _read_json("ci_gate.json"),
    "ci_signals.json": _read_json("ci_signals.json"),
    "cloud_probe.json": lambda: m("repo_access")._probe(NOW),
    "codex_role.json": lambda: m("codex_role")._proof(RUNS)["missing"] == ["x"] or 1 / 0,      # #6177
    "conflicts.json": lambda: m("conflicts")._load(RUNS / "conflicts.json"),
    "console_mirror.json": call("console_mirror", "_load"),
    "console_msgs.json": call("console", "_load"),
    "console_now.json": call("console_now", "_load"),
    "console_probe.json": call("console_probe", "_load", RUNS / "console_probe.json"),
    "console_state.json": call("console_state", "_load"),
    "control_health.json": call("control_health", "load"),
    "control_sessions.json": _ctl_sessions,
    "control_state.json": _wd("control_state.json"),
    "core_limit.json": _core_limit,
    "core_wait.json": _read_json("core_wait.json"),
    "crash_issue.json": lambda: m("crash_issue")._load(RUNS / "crash_issue.json"),
    "credit_budget.json": _credit_budget,
    "credit_cap.json": call("credit_cap", "_state", RUNS),
    "credit_jobs.json": call("credit_jobs", "_state", RUNS),
    "credit_lane.json": lambda: m("credit_lane")._json(RUNS / "credit_lane.json"),
    "credit_pace.json": call("credit_pace", "_state", RUNS),
    "credit_review.json": call("credit_review", "load_state", RUNS),
    "credit_skips.jsonl": lambda: m("credit_review").note_skip(RUNS, NOW, "plan first"),
    "credit_watch.json": call("credit_watch", "_state", RUNS),
    "cutover_watch.json": call("cutover_watch", "load"),
    "d1_meter_tick.json": _d1_tick,
    "d1_size_tick.json": _d1_size,
    "dead_lanes.json": _dead,
    "deploy_go.json": lambda: m("three_repos").deploy_go_line(),   # #3364 (written by tools/split/go_line.py)
    "deploy_watch.json": lambda: m("deploy_watch")._load(RUNS / "deploy_watch.json"),
    "desks_state.json": call("desks", "_load"),
    "disk.json": lambda: m("diskwatch").stop_lanes_now(RUNS / "disk.json"),
    "disk_check.json": lambda: m("diskwatch")._load(RUNS / "disk_check.json"),
    "dot_reminders.json": call("dot_reminder", "load", RUNS),      # #3367 the reminder's own file
    "dot_request_seen.json": call("dot_request", "_load_seen"),
    "dot_tasks.json": lambda: (m("tiers").split_dot_state(RUNS), m("tiers").DotTasks.load(RUNS / "dot_tasks.json"), m("dot_reminder").load(RUNS)),      # #3367 the mixed old shape is split, never crashes
    "express_cap.json": lambda: m("express_cap").tick([], now=NOW, state=RUNS / "express_cap.json"),
    "findwork.json": call("findwork", "_state", RUNS),
    "finish_alarm.json": lambda: m("watchdog").load_finish_state(RUNS / "finish_alarm.json"),
    "freeze.json": _usage_mon("freeze.json"),
    "freeze_spans.json": lambda: m("freeze").frozen_seconds(RUNS, 0, NOW),
    "game_health_weekly.json": _wd("game_health_weekly.json"),
    "game_retro.json": _wd("game_retro.json"),
    "gap_check.json": lambda: m("gap_check").status(RUNS, NOW),     # #3731
    "gh_app_token.json": call("ghauth", "_read"),
    "gh_budget.json": call("budget", "_load"),
    "gh_budget_watch.json": lambda: m("budget_watch")._load(RUNS),
    "gh_cache.json": lambda: m("ghcache").load(),
    "gh_gql_alarm.json": lambda: m("ghcache")._gql_last(RUNS / "gh_gql_alarm.json"),
    "gh_limited.json": _limited,
    "gh_webhook.json": call("ghwebhook", "_load"),
    "gitid_alarm.json": lambda: m("gitid").alarm("remote: GH007 email privacy", RUNS, lambda *a: None, now=NOW),
    "goals.json": call("goal", "load_state"),
    "gov_agent.json": lambda: m("gov_agent").may_run(m("gov_agent")._json(RUNS / "gov_agent.json"), NOW, m("gov_agent").settings({})),
    "gov_decisions.jsonl": lambda: m("gov_agent").check(m("gov_agent").load_decisions(RUNS), {"hist": [], "reset": None, "gv": {"lanes": 2}}, NOW),
    "gov_rates.json": lambda: m("forecast").rates([], NOW, RUNS),          # #2875
    "gov_rules.json": lambda: m("gov_rules").owner_orders(m("gov_rules").load(RUNS), NOW),
    "governor.json": _gov_hold,
    "grades.json": _grades,
    "grades_proposal.json": _grades_proposal,
    "groom_log.jsonl": lambda: m("hygiene_log").read(0),                      # #4343 1E
    "hand_reviews.jsonl": lambda: m("hand_review").settle(7, [], runs=RUNS) is not None,      # #3647: starts of hand / gap cloud reviews waiting for their verdict comment
    "handoff.json": _handoff,
    "harden_watch.json": _harden,                                             # #5335 (written by tools/move/harden.py)
    "inspector_queue.jsonl": lambda: m("inspector_queue").read(RUNS),          # #5286
    "intake_trace.json": lambda: m("intake_trace").due({"open": [{"number": 5, "labels": []}, {"number": 6, "labels": []}]}, m("intake_trace").load(RUNS), {}, NOW),
    "interaction_limit.json": lambda: m("interaction_limit").tick(tell=lambda *a: None, log=lambda *a: None, now=NOW, send=lambda *a, **k: None, fetch=lambda repo, login: (1, "no answer"), repos=["o/r"], private=lambda r: False),
    "issue_held.json": _held,
    "jobq_job.json": _queued_job,
    "journal_merges.json": _journal_merges, "newest.json": _journal_newest, "trim.json": _journal_trim, "items.json": _journal_items,
    "journal_state.json": _journal_state,
    "journal_view.json": call("journal_view", "_load", RUNS),
    "lanes.json": _lanes,
    "lean_start.json": lambda: (m("lean_start").unused("inbox", runs=RUNS, now=1700000100), m("lean_start").report_tick(lambda *a: (0, ""), now=1700000100, runs=RUNS, root=RUNS)),      # #5717
    "live_check.json": lambda: m("live_check")._load(RUNS / "live_check.json"),
    "login_days.json": _login_days,
    "login_revoked.json": _login,
    "logkey_check.json": lambda: m("logkey_check").last_asked(RUNS / "logkey_check.json"),
    "main_ci.json": lambda: m("dot_reads").ci_state({}, now=NOW),
    "main_idle.json": _main_idle,
    "main_only_carry.json": _wd("main_only_carry.json"),
    "main_red.json": lambda: m("main_red")._load(RUNS / "main_red.json"),
    "main_red_hold.json": _main_red_hold,
    "mainsync.json": call("mainsync", "load"),
    "mem_restarts.json": lambda: m("watchdog").restarts_today(NOW),      # #5847
    "mergegap.json": lambda: m("mergegap")._load(RUNS / "mergegap.json"),
    "mergegap_prs.json": lambda: m("journal_events").prs_lines(RUNS, NOW),      # #3448
    "mission.json": call("mission", "load_state"),
    "model_starts.json": _starts,
    "moved_away.json": lambda: m("freeze").moved(RUNS) == "server" or 1 / 0,      # #5326
    "msg_open.json": lambda: (m("msg").load(RUNS), m("msg").tick(RUNS, lambda *a: None, now=NOW)),      # #3344
    "name_redo.json": lambda: m("name_redo")._load(RUNS / "name_redo.json"),   # #2660
    "needs_update.json": lambda: _gate_pass("needs_update.json"),             # #4344 2C
    "nightly.state.json": call("nightly", "load_state"),
    "observer.state.json": call("observer", "load_state"),
    "orch_notes.json": lambda: m("notes")._load(RUNS / "orch_notes.json"),
    "orch_nudged_heads.json": _wd("orch_nudged_heads.json"),   # #6694: {PR: [head, phase, recheck epoch or null]}
    "orch_wakeups.json": lambda: m("wakeups").tick(RUNS / "none.jsonl", True, now=NOW, runs=RUNS),
    "orphans_seen.json": _wd("orphans_seen.json"),
    "override.json": _override,
    "owner_action.json": call("owner_action", "_state"),
    "owner_count.json": lambda: m("owner_count").report(path=RUNS / "owner_count.json", limit=5),
    "owner_days.json": lambda: m("owner_days").extras(m("owner_days").load(RUNS), {}),
    "owner_issues.json": lambda: m("owner_wait").issues_seen(RUNS),                                                    # #3954: other repos' issues already read
    "owner_order_alarm.json": lambda: m("owner_order").load_state(RUNS / "owner_order_alarm.json"),
    "owner_q.json": call("owner_q", "_state"),
    "owner_q_comments.json": lambda: m("owner_q")._cache_load(),
    "owner_round.json": lambda: m("owner_round").spent(NOW),
    "owner_task.json": _owner_task,
    "owner_task_homes.json": _worker_place(lambda W, on: W.home(5, RUNS, on("server")) == "pc"),
    "owner_task_looks.json": _worker_place(lambda W, on: W.looks(RUNS, NOW)["server"]["tabs"]["owner-task-5"]["window"]["done"] and W.looks(RUNS, NOW + 900)["server"]["tabs"] is None),
    "owner_task_moves.json": _worker_place(lambda W, on: W._entry(W.MOVES, 5, RUNS)["progress"] == "step 1 done"),
    "owner_task_places.json": _worker_place(lambda W, on: W.place(5, RUNS, on("pc")) == "server"),      # #5325
    "owner_todo.json": _usage_mon("owner_todo.json"),
    "owner_waiting.json": lambda: m("owner_todo").waiting_now(),                                                       # #3954: the computed list
    "owner_waits.json": lambda: m("owner_wait").update([{"key": "k", "repo": "o/i"}], [], "o/i", RUNS, NOW),        # #3954: the explicit waits (CLI)
    "pace.json": _pace,
    "parked-at.json": lambda: m("parked")._last_at({}, disk=True),
    "pass_holds.json": _pass_holds,
    "pass_start.json": _last_pass,
    "pc.json": _pc,
    "pc_alarm.json": _pc_tick,
    "pc_fail.json": _pc_tick,
    "pc_mem.jsonl": _pc_mem,
    "placement.json": _placement,      # #5323
    "plan.json": _usage_mon("plan.json"),
    "pool_wait.json": _pool_wait,
    "pr_hold": _pr_hold,                                                      # #6838
    "privacy_scrub.json": call("scrub", "_load"),
    "progress_alarm.json": _read_json("progress_alarm.json"),
    "providers.json": _providers,                                             # #5061
    "qwin.json": call("qwin", "load"),
    "qwin_chat.json": call("qwin", "load_chat"),
    "qwin_standing.json": call("owner_q", "local_standing"),      # #4488
    "ramp_check.json": call("ramp_check", "_load"),
    "record.json": _record,
    "red_stale.json": lambda: m("red_stale")._load(RUNS / "red_stale.json"),
    "remote.json": _remote,
    "remote_refused.json": _refused,
    "repo_access.json": call("repo_access", "_state"),
    "report_registry.json": _wd("report_registry.json"),
    "review_gap.json": _wd("review_gap.json"),
    "review_log.jsonl": _review_log,
    "reviewer_eval.json": call("reviewer_eval", "load_state"),   # #5905
    "role_answer.json": lambda: (m("role_answer").late(m("role_answer").load(RUNS).get("open", {}), NOW), m("role_answer").slow(m("role_answer").load(RUNS).get("lat", [])), m("role_answer").tick(RUNS, {"orchestrator": None}, lambda *a: None, now=NOW)),      # #3205
    "roy_push.json": lambda: m("roy_push").load_state(RUNS / "roy_push.json"),
    "script_gate_pending.json": lambda: m("script_gate")._pending(RUNS),
    "script_heads.jsonl": _script_heads,                                      # #5719
    "selfcheck.json": _selfcheck,                                             # #5520 (written by tools/move/selfcheck.py)
    "site_grades.json": _site_grades,
    "skeptic_log.jsonl": _skeptic_log,                                        # #4344 2A
    "skeptic_recheck.json": lambda: _skeptic_tick([{"number": 5, "title": "Add the alpha counter", "body": "", "labels": [{"name": "creator:agent"}], "createdAt": "2023-11-14T20:00:00Z"}]),   # #4344 2C layer B
    "skeptic_state.json": lambda: _skeptic_tick([]),                          # #4344 2A (the old shape: no narrow_until, no rate_day)
    "skill_usage.jsonl": _skill_usage,      # #3836: old rows hold the session id cut to 40 chars
    "skill_usage_state.json": lambda: m("skill_usage").load_state(RUNS / "skill_usage_state.json"),
    "slack_bridge_watch.json": _wd("slack_bridge_watch.json"),
    "slack_cutover.json": call("slack_cutover", "load"),
    "slack_state.json": lambda: m("slack_io")._load_state(),      # #3370 an old file with the removed digest / dot_sync keys is still read
    "sos.json": lambda: m("sos").tick(NOW, __import__("types").SimpleNamespace(lanes=0, ready=1, starts=[], poller=None, code=None, kill=lambda p: None, restart=lambda p: None, send=lambda t: 0, log=lambda t: None), RUNS / "sos.json"),
    "sos_held.json": lambda: m("sos").held_tick(NOW, {7: "x"}, 0, 0, 0, RUNS / "sos_held.json", lambda t: 0),
    "sos_starts.json": lambda: m("sos").starts(RUNS),
    "sos_ticks.jsonl": _sos_ticks,
    "stall_alarm.json": lambda: m("stall_alarm").tick(1700001000, {"ts": 1700001000, "prs": [], "open": []}, lambda t: None, log=lambda t: None, runs=RUNS),     # #3226
    "start_gate_log.jsonl": lambda: m("hygiene_hooks").note(NOW, RUNS),       # #4344 2C
    "start_gate_state.json": lambda: _gate_pass("start_gate_state.json"),     # #4344 2C
    "startable_alarm.json": lambda: m("startable").load_state(RUNS / "startable_alarm.json"),   # #4687
    "starts_per_pr.json": _spp,
    "stuck.json": call("stuck", "_load"),
    "sweep_seen.json": _sweep,
    "temp_overrides.json": _temp_overrides,      # #5858
    "three_repos.json": _three,
    "ticket_groom.json": call("ticket_groom", "_load", RUNS),      # #2783
    "topics.json": call("topics", "_load"),
    "trends.state.json": call("trends", "_load"),
    "usage.json": _usage_mon("usage.json"),
    "usage_alarm.json": lambda: m("usage_entities").load_sent(RUNS),
    "usage_alarms.json": _read_json("usage_alarms.json"),
    "usage_by_entity.json": _usage_by_entity,
    "usage_calib.json": lambda: m("usage_split").load(RUNS),
    "usage_monitor.json": call("usage_monitor", "_read", "usage_monitor.json", {}),
    "usage_prompt_last.json": _read_json("usage_prompt_last.json"),      # #3331
    "usage_report.json": _read_json("usage_report.json"),
    "usage_review.json": call("usage_review", "load"),
    "usage_roles.json": call("usage_roles", "load", RUNS),
    "use_it_owner.json": lambda: m("use_it").owner_route(RUNS, NOW),
    "value_gate.json": lambda: m("value_gate").weekly_line(1797000200.0, RUNS),      # #5716
    "voice_health.json": _voice_health,                                      # #5768
    "wait_checkpoint.json": _waitcp,
    "watchdog_self_restart.json": _self_restart,
    "week_fill.json": lambda: m("week_fill").load(RUNS),          # #3121
    "working.json": lambda: m("lane_count").read_working(RUNS, NOW),
    "world_map.json": call("world_map", "map_age", NOW),                     # #4343 1C
    # sorted-list: end
}

# every other name the sources write or read under .runs / elsewhere, with the reason it is not a state file that needs a fixture
OTHER = {"free_lane_alarm.json": "New in #5714, with no older format to migrate.", "nightly_dated.json": "New in #6465, with no older format to migrate; a missing or bad file is read as nothing done.",
         "owner_merge_audit.json": "New in #6493, with no older format to migrate; a missing or bad file is read as nothing checked yet (the last day is read).",
         "owner_todo_waits.json": "#6733: not runner state: a tracked repo file (what waits for each seed card)."}
APPEND_LOG = "append-only log (a line per event; readers skip a bad line)"
GOV_ROUTE = "rebuilt each pass from the live warnings; an unreadable file means a warning is routed to the governor once more (#3311)"
CANARY_DAY = "one date a day; an unreadable file means the canary is sent once more (#3151)"
INTAKE_TRIED = "rotation memory (issue -> last intake open time); unreadable = empty, every issue counts as never tried (#3296)"
MODELS_SEEN = "set of finding keys; an unreadable file means an empty set (the finding is reported once more) (#3068)"
STEP_BUDGET = "config: per-step time budget in seconds (read-only, committed)"
LOCK_BEAT = "lock or heartbeat file: its content is not read"
STATIC_DATA = "static config or data shipped in the repo, not runner state"
DISPLAY_ONLY = "display output, written only (nobody reads it back as state)"
SAFE_DEFAULT = "read back with a safe default: an unreadable file counts as empty (the warning restarts, nothing breaks)"
RESULT_KEY = "not a file: a result key in a test, not a state file"
PRIVATE_FOLDER = "not read from .runs: a file in a private folder outside the repo, or in the temp dir of one check"
WRITE_ONLY = "write-only or only renamed, nobody reads it back"
OTHER_TOOL = "another tool's file (skill_eval, game_health, owner_run, vapid_secrets) or a name in a comment: the runner and watchdog do not read it"
# sorted-list: start (#5281: one entry per line, sorted; tools/runner/test_list_files.py)
OTHER[".claude.json"] = "#5605: not runner state: Claude Code's own file of answered dialogs; harden.py only reads its remoteDialogSeen flag; a missing or bad file is named as a missing step"
OTHER[".credentials.json"] = "#5722: not runner state: the Claude CLI's own login file; login_watch reads only the refresh token's expiry time; a missing or changed file means 'expiry cannot be read'"
OTHER[".factory-hook.jsonl"] = "#6184: not runner state: the check's own folder holds it for one run (what agy asked, what the hook answered) and removes it"
OTHER[".meta.json"] = OTHER_TOOL
OTHER["actions.jsonl"] = APPEND_LOG
OTHER["actions_told.json"] = "#4349: [[PR, head sha]] already alarmed for one head with no check suite, read with a set() default; a missing or bad file means each such head may alarm once more after a restart (the old in-memory behaviour)"
OTHER["agy.json"] = "#6183: the Antigravity CLI's settings {user, agy, work = the folder of its task runs (#6185)}, written by the owner script and the daily update, read with .get; missing or bad = refused, nothing starts"
OTHER["agy.lock"] = "#6183: a lock file (one agy start at a time), no content to read"
OTHER["agy_login.json"] = "#6183: {boot} = the machine's boot number at the last agy login, read with a default; a missing or bad file means 'restart since the login: unknown'"
OTHER["agy_proof.json"] = "#6184: {key, at} = the last good run of agy_safety.py check, read with a default; a missing, bad or other-version file means 'not proven': agy is not started"
OTHER["agy_trial.json"] = "#6603: new, no older format: {issue, repo, status, pr, reason} of the first agy task; a missing file means no trial yet, a bad one is refused (agy takes no task)"
OTHER["agy_usage.json"] ="#6186: the raw answer of the last `agy usage --json`, private, for reading its field names; nothing reads it back"
OTHER["alarm_text.json"] = "#4343: {counts, passes} of the alarm-text still-true check, read with a default; a missing or bad file means no history (the alarm is held until it passes twice again)"
OTHER["api_credit.json"] = "#5489: not runner state: a private-folder file of the owner; switch.py only copies its bytes to the other machine (board.py reads it with a fallback)"
OTHER["applied.jsonl"] = "#4594: append-only log of owner cards applied by the written rule (private data folder), readers skip a bad line; a missing file means an empty digest"
OTHER["askback.json"] = PRIVATE_FOLDER   # #4886 ev_cache.json: game_health_tick reads it with a {} default; a bad file = one full 24 h read
OTHER["asked.jsonl"] = "#4594: append-only log of cards put to the owner (distinct keys per day = the questions metric), readers skip a bad line; a missing file means 0 asked"
OTHER["audit.jsonl"] = APPEND_LOG
OTHER["auto-batch.json"] = "#6814: new, no older format: {at, members: {issue: time}} of the last batch look, read with defaults; a missing or bad file means the batches are looked at now"
OTHER["auto.lock"] = "#4156: a lock file (one automatic Codex fix pass at a time, older than 70 min = stale), no content to read"
OTHER["auto_wait_pr.json"] = "#5830: {issue: [checked at, held]} of the last pr_waits read, read with a {} default; a missing or bad file means each held task is read once more"
OTHER["backup_drive.json"] = "#5321: {connected_at, checked_at, tried_at, error, alarmed, carded, card_at, setup_said, counts, held, held_alarmed, attempt: {at, pid, peak_mb} while an upload runs (#6017)} read with a {} default; a missing or bad file means one more upload now, a fresh 26 h clock, no earlier counts to compare with (#5697) and at worst one repeated alarm"
OTHER["beat.json"] = "#6449: not runner state: the manager's own check writes it in its folder; progress_alarm reads it with a default, a missing or bad file means the manager is silent"
OTHER["bench_issues.json"] = STATIC_DATA
OTHER["blocker_hygiene.json"] = "#5067: {last, share_told, skip: {issue: time}} read field by field with defaults; a missing or bad file means at worst one more blocked-share alarm and the live reads again"
OTHER["board.json"] = DISPLAY_ONLY
OTHER["board_topics.json"] = "#5489: not runner state: the board topics in the private folder; switch.py only copies its bytes to the other machine (board_topics.py owns the format)"
OTHER["cap_skip.json"] = "#4786: {issue: run-cap reason} already logged as skipped, read with a {} default; a missing or bad file means each capped task is logged once more (the skip itself reads run_cap live)"
OTHER["card.json"] = DISPLAY_ONLY
OTHER["cases.json"] = OTHER_TOOL
OTHER["churn.jsonl"] = APPEND_LOG
OTHER["ci_queue.json"] = "#5915: {at, count, count_at, paused, told_at} of the CI queue read, read with .get defaults; a missing or bad file means one new read and at worst one repeated note"
OTHER["close_by_symptom.json"] = "#3338: {reopened: {ticket: epoch}}, read with a {} default; a missing or bad file means the count shows 0 and a still-there fix may be reopened once more"
OTHER["cloud.json"] = "#5327: what the other machine's commands said, sent to the PC's lanes pane (switch.op_view, away_view.py) and rewritten every minute; the pane reads each in a try, a missing or bad file shows 'unavailable' until the next round"
OTHER["codex.json"] = "#4087: the Codex user's settings, written by the owner's setup command and read with .get; missing or incomplete = refused, nothing starts"
OTHER["codex.lock"] = "#4087: a lock file (one Codex start at a time), no content to read"
OTHER["conclusions.json"] = OTHER_TOOL
OTHER["conflict_refused.json"] = "#3807: {pr key: {head, main, reason}} of a refused resolve run, rewritten whole every tick and read with a default; a missing or bad file only asks the refused run once more"
OTHER["conflict_skips.json"] = "#3808: {pr key: why it got no resolve run}, rewritten whole every tick and read with a default; a missing or bad file only repeats one log line"
OTHER["console.json"] = PRIVATE_FOLDER   # #4886 ev_cache.json: game_health_tick reads it with a {} default; a bad file = one full 24 h read
OTHER["console_fastclose.json"] = "#4980: {closed: {repo|key: time}} the cards closed at once after a local answer, read with a {} default (a non-dict counts as {}); a missing or bad file means an answered card is closed once more (an idempotent close)"
OTHER["console_fresh.json"] = "#5060: {read, cards} the merge-OK cards the fast pass saw that the mirror list did not hold yet; a missing, old or bad file means no extra cards (the mirror pass lists them by itself)"
OTHER["console_key_store.json"] = "#5728: not runner state: {url, token} in the private folder, written by the owner script 5728 and read by console_key.load_token; a missing or bad file means the agent command changes nothing and names the owner command"
OTHER["control_usage.jsonl"] = "#5674: append-only, one row a day {at, roles: {role: counts}}; control_usage.compare skips a bad line; a missing file means nothing to compare yet"
OTHER["coverage.json"] = STATIC_DATA
OTHER["creator_score.json"] = "#4315: {day}, read with a default; a missing or bad file means the daily creator score runs again once"
OTHER["credit_cap.lock"] = LOCK_BEAT
OTHER["credit_review_ledger.jsonl"] = APPEND_LOG
OTHER["cutover_stall.json"] = "#6265: {blockers, since, alarmed}; a missing or unreadable file restarts the 24-hour observation"
OTHER["d1_budget.json"] = "#6442: config, not runner state: committed, read-only; d1_meter_tick.py reads its brake shares"
OTHER["date_checks.json"] = "#4486 rule 33: {issue: {date, cmd, judge, result, ts, detail}} of date_check.py, read with a {} default; a missing or bad file means the dated checks are recorded again from the task texts (a check that already ran may run once more)"
OTHER["day_starts.json"] = "#4957: {day, count, alarmed} read with a {} default; any other day, a missing or bad file means the count starts at 0 (one more day of starts is allowed)"
OTHER["desks.json"] = DISPLAY_ONLY
OTHER["disk_stops.jsonl"] = APPEND_LOG
OTHER["dot_exec_alarm.json"] = "#3352: {refusal kind: epoch of its last inspector alarm}, read with a default; a missing or bad file means the alarm may fire again"
OTHER["dot_ops.jsonl"] = APPEND_LOG
OTHER["doublework.jsonl"] = APPEND_LOG
OTHER["drive_token.json"] = "#5321: not runner state: the backup's Google Drive login in the private folder, written by tools/backup/drive.py connect; owner_todo only reads its `daily` flag; a missing or bad file means Drive is not connected (run connect again)"
OTHER["due_skip.json"] = "#5455: {issue: why} of the merged tasks already logged as waiting for their Due time, read with a {} default; a missing or bad file means each is logged once more and the governor's status line counts them as startable until the next pass writes it (#5758; a start itself reads the body and GitHub live)"
OTHER["effort_trial.json"] = "#4913: {start, before, counts, acted, done}, read with a {} default; a missing or bad file means the 48 h trial starts again from the next tick"
OTHER["eta.jsonl"] = APPEND_LOG
OTHER["ev_cache.json"] = PRIVATE_FOLDER   # #4886 ev_cache.json: game_health_tick reads it with a {} default; a bad file = one full 24 h read
OTHER["events.jsonl"] = APPEND_LOG
OTHER["events.lock"] = LOCK_BEAT
OTHER["fable_guard_cache.json"] = "#4803: {issue: {at, issue}} gh reads of the Fable guard, read with a {} default and dropped after 10 min; a missing or bad file means one more gh read"
OTHER["file-timing.jsonl"] = APPEND_LOG
OTHER["filed.json"] = "#5283: [{repo, number, title, body, at}] filed in the last hour, read with a [] default; a missing or bad file means a duplicate is judged by the gh cache alone"
OTHER["filler_facts.json"] = "#5527: {due: [issue numbers], ready, at} written by housekeeping each pass, read with defaults; a missing, old or bad file means blocked red PRs wait one more pass and the ready labels are counted"
OTHER["fix_narrow_guard.json"] = "#4338: {off, why, ts, since}, read with a {} default and .get per key; a missing or bad file means narrow fix rounds on (config fix_narrow decides) and the switch time is written again at the next round"
OTHER["fold_followups_undo.json"] = "#4343: one-shot undo file of fold_followups.py, written once and read only by its --undo; a missing or bad file means nothing to undo"
OTHER["freeze.recovered.json"] = WRITE_ONLY
OTHER["game_canary_day.json"] = CANARY_DAY
OTHER["game_health.beat"] = LOCK_BEAT
OTHER["gate_refused.json"] = OTHER_TOOL
OTHER["gate_refused_hash.json"] = "#4119: {script file: sha256 its refusal mark was made for}, read with a default; a bad file means the marks stay (never dropped); a missing file or entry drops only the old mark of a pinned pc-setting script (#4196)"
OTHER["gate_unreadable.json"] = "#4974: {pr: {count, until, alarmed}}, read with a {} default (a broken or non-dict file counts as no back-off); a missing or bad file means an unreadable gate retries every pass as before"
OTHER["gh_app_token.lock"] = LOCK_BEAT
OTHER["gh_cache_error.json"] = "#3643: {at, text} of the last gh cache refresh error, read with a default; a missing or bad file means no error text in the stale alarm"
OTHER["gh_closed.json"] = "#5704: {items: {issue number: title}, cursor, done_at, error}: every closed task, read with an empty default; a missing or bad file is filled again one page per refresh (until then the filing warning names fewer closed tasks)"
OTHER["gov_route.json"] = GOV_ROUTE
OTHER["groom_events.json"] = "#4345: {last, true, pauses, counts seen}, read with a {} default; a missing or bad file means each trigger may fire once more"
OTHER["groom_health.json"] = "#5068 (b): {groomer: {first, tries, alarmed}} the open failed/missed groomer episodes (groom_health.py), read with a {} default; a missing or bad file means no episode is open (at worst one more re-run and one more alarm)"
OTHER["groom_ladder.json"] = "#4345: {levels, moved, stop, until, day}, read with a {} default; a missing or bad file means every piece at its top step and nothing stopped"
OTHER["groom_pending.json"] = "#4345: {issue:action: ts} of reviews that could not run, read with a {} default; a missing or bad file means nothing pending"
OTHER["groom_questions.json"] = "#4345: {waiting, asked, today, owner_undos}, read with a {} default; a missing or bad file may ask one question again (no answer = keep)"
OTHER["groom_rejections.jsonl"] = "#4343/#4345: reviewer rejection lines read by world_map.py and groom.py line by line; a missing file or bad line means none"
OTHER["groom_review.json"] = "#4345: {verdicts, decoy_log, decoys}, read with a {} default; a missing or bad file means no review history (the ladder moves nothing)"
OTHER["groom_runs.jsonl"] = "#4345: append-only run log of the groomer; readers skip a bad line; a missing file means no runs yet"
OTHER["groom_runs_would.jsonl"] = "#4345: append-only shadow log (what would have been applied), never read by code"
OTHER["groom_state.json"] = "#4345: {judged, queue, kept, holds, last_run, day_runs, closes_stopped}, read with a {} default and .get per key; a missing or bad file means every task is judged once more"
OTHER["groom_week_allow.json"] = "#4589: {ts, by} one-shot owner allowance for one groom run past the week-budget skip, only its existence is read; a missing or bad file means no allowance (old behaviour)"
OTHER["guess_files_would.json"] = "#5068 g4: {at, lacking, script, unfilled, items: [{issue, roles, files, how}]} the would-be file guesses of flag guess-files=log, rewritten at every groom run, read by people only; a missing or bad file means nothing"
OTHER["headless_starts.jsonl"] = APPEND_LOG
OTHER["health.beat"] = LOCK_BEAT
OTHER["held_prs.json"] = "#5216: {at, prs: {number: why}} the PRs the review reminder skips, rewritten by orch_idle_tick and only shown by startup.py state (older than 1 h is not shown); a missing or bad file means no held line until the next tick"
OTHER["hygiene_flags.json"] = "#4343: {flag: state} owner-written switches, read with a default; a missing or bad file means the built-in defaults"
OTHER["hygiene_history.json"] = "#4343: {day: waste numbers} for the 7-days-before value, read with a default; a missing or bad file prints no data"
OTHER["hygiene_summary.json"] = "#4343: {day sent, numbering per day}, read with a default; a missing or bad file means the summary may be sent again once"
OTHER["idle_alarm.json"] = "#5527: {since, alarmed} the idle alarm's clock, read with a {} default; a missing or bad file starts the 10 min clock again"
OTHER["idle_lanes.jsonl"] = APPEND_LOG
OTHER["inbox_waits.json"] = "New in #6445, with no older format to migrate; {first_seen, notified, review_day, report, reports} read with .get defaults, a missing or bad file starts the wait clocks from each issue's last update (#6593 adds holds, guard_sent, decide_at, all read with .get)"
OTHER["inspector_mod.json"] = DISPLAY_ONLY
OTHER["inspector_notes.json"] = "#3357: {alarm_day}, read with a default; a missing or bad file means the one daily alarm may be sent again once"
OTHER["inspector_off.jsonl"] = APPEND_LOG
OTHER["inspector_queue.lock"] = LOCK_BEAT
OTHER["intake_cap.json"] = "#4343: {cap step, alarm days}, read with a default; a missing or bad file means the built-in cap and file as today"
OTHER["intake_tried.json"] = INTAKE_TRIED
OTHER["integrate.lock"] = LOCK_BEAT
OTHER["jobq.beat"] = "#5283: one epoch in plain text; a missing or bad file means writes are posted by the caller, as before"
OTHER["journal_state.lock"] = LOCK_BEAT
OTHER["label_first_seen.json"] = "#5068: {\"<issue>|<label>\": first epoch} (label_rules.first_seen); a missing or bad file starts the 7-day clock of `later` again"
OTHER["lane_count.json"] = SAFE_DEFAULT
OTHER["lessons.json"] = "#4347: {cause: {since, last, hits7}}, read with a {} default; a missing or bad file means the lessons are rebuilt from the cause log"
OTHER["loop_cases.json"] = "#4347: {issue: {ts, fix_verdicts, runs, tags, tokens, merged, creator}}, read with a {} default; a missing or bad file means the cases are marked again at the next merge"
OTHER["loop_causes.jsonl"] = "#4347: one cause line per loop case, read line by line; a missing file or bad line means no cause line yet (the case is asked again)"
OTHER["loop_gate_log.jsonl"] = "#4324: one line per loop-gate decision, read line by line by the nightly note; a missing file or bad line means none"
OTHER["loop_gate_state.json"] = "#4324: {shadow_since, would:{issue: row}, last_fix:{issue: epoch}}, read with a default; a missing or bad file means the shadow window starts again and no hold acts"
OTHER["loops_state.json"] = "#4347: {requests, repaired, days, split_start, groomer_low, alarm_day}, read with a {} default and .get per key; a missing or bad file means no repair is waiting and the split test clock starts again"
OTHER["manager_orders.json"] = "New in #6816, with no older format to migrate; {id: until}; a bad file accepts no instruction"
OTHER["manager_orders.lock"] = LOCK_BEAT
OTHER["manifest.json"] = STATIC_DATA
OTHER["merge-ok-post.lock"] = LOCK_BEAT
OTHER["mergegap_why.json"] = "#5068: {\"pr-<n>\": {text, at}} the last merge-gap text and when it was written read for the stuck ladder's alarm text; missing = no gate text"
OTHER["meta.json"] = "#6833: not runner state: the read time inside the published GitHub copy; written anew at each push, read by tools/gh_copy.py after a fetch"
OTHER["metrics.jsonl"] = APPEND_LOG
OTHER["models_seen.json"] = MODELS_SEEN
OTHER["move_check.json"] = "#5111: {sent: [who got the 48 h message]}, read with an empty list default; a missing or bad file means the message is sent once more"
OTHER["msg_line.json"] = "#3347: {day number: {sent, missing, raw}} (7 rows), read with a {} default and .get per key; a missing or bad file means the 7-day check starts again"
OTHER["next_try.json"] = "#4957, #5329: {fp, until, runs: [epochs of the no-model waits]} read with a {} default (a file without runs counts none); a missing or bad file means no throttle: the issue may be entered at once"
OTHER["orch_full_scan.json"] = "#4353: {last: epoch of the last full scan}, read with a default; a missing or bad file means one extra full scan"
OTHER["orch_seen.json"] = "#4353: {fact key: epoch it was told}, read with a default; a missing or bad file means one repeated note"
OTHER["owner_apply_allow.json"] = STATIC_DATA
OTHER["owner_notice_seed.json"] = STATIC_DATA
OTHER["owner_run_alarm.json"] = OTHER_TOOL
OTHER["owner_run_state.json"] = OTHER_TOOL
OTHER["owner_task_idle.json"] = "#5200: {tab name: idle since, epoch}, read with a {} default (a non-dict counts as {}); a missing or bad file means the idle clock of a finished worker starts again"
OTHER["owner_task_orphans.json"] = "#4031: [tab names] already reported once, read with a [] default (a non-list counts as []); a missing or bad file means a finished orphan tab is named once more"
OTHER["owner_todo_seed.json"] = STATIC_DATA
OTHER["owner_weekly.json"] = WRITE_ONLY
OTHER["p0_watch.json"] = "#4371: {issue number: {since, reason, alerted}}, read with a default; a missing or bad file restarts each P0 two-hour clock"
OTHER["page.json"] = DISPLAY_ONLY
OTHER["parent_actions.json"] = STATIC_DATA
OTHER["pass.json"] = SAFE_DEFAULT
OTHER["pass.lock"] = LOCK_BEAT
OTHER["pc_down.json"] = "#3564: {gaps:[{start,end}]}, read with a default; a missing or bad file means no gaps"
OTHER["pc_heartbeat"] = "#3564: one epoch number; a missing or bad file means no heartbeat yet"
OTHER["pending_alarms.json"] = "#5693: {rule|subject: {args} or {sent_at, cause}} for deferred alarms and one-time delivery receipts; a missing file means an empty queue"
OTHER["pr_conflicts.json"] = DISPLAY_ONLY
OTHER["pr_numbers.json"] = "#5196: {prs: [numbers read as PRs]}, a cache read with a default; a missing or bad file only reads each number once more"
OTHER["presence.json"] = OTHER_TOOL
OTHER["prestart_rules.json"] = "#4485: {issue: {fp, ts, action, why}} of task_hygiene.py, read with a {} default; a missing or bad file means each pick is checked once more (the groomer queue is deduplicated)"
OTHER["prestart_rules_log.jsonl"] = "#4485: append-only log of what the pick check would do or did, never read by code"
OTHER["push_no_tool.json"] = "#1419: [session names] that reported no PushNotification tool, read with a [] default; a missing or bad file means every session may be tried again for a push"
OTHER["push_state.json"] = "#5661: {\"<alert id> <session>\": {state: pending|sent|skipped, at}} of the phone push, read with a {} default; a missing or bad file means nothing was handed over yet, so a push may be asked again (never counted as sent)"
OTHER["q.answers.json"] = PRIVATE_FOLDER   # #4886 ev_cache.json: game_health_tick reads it with a {} default; a bad file = one full 24 h read
OTHER["q.json"] = PRIVATE_FOLDER   # #4886 ev_cache.json: game_health_tick reads it with a {} default; a bad file = one full 24 h read
OTHER["questions.json"] = "#5327: what the other machine's commands said, sent to the PC's lanes pane (switch.op_view, away_view.py) and rewritten every minute; the pane reads each in a try, a missing or bad file shows 'unavailable' until the next round"
OTHER["queue.json"] = DISPLAY_ONLY
OTHER["records.jsonl"] = APPEND_LOG
OTHER["refresh_defer.json"] = "#4199: {role: {n, until}}, read with a default; a missing or bad file means no deferrals counted and no backoff"
OTHER["refresh_pending.json"] = "#4204: {role: {addr, before, sent_at, saved_before, deadline, retried}}, read with a default; a missing or bad file means no refresh is waiting (the next refresh asks afresh)"
OTHER["refreshes.jsonl"] = APPEND_LOG
OTHER["refreshing.json"] = "#3695: {role: epoch} marker of a planned refresh, read with a default and ignored after 15 min; a missing or bad file means no refresh is running (alarms go out as before)"
OTHER["registry.json"] = STATIC_DATA
OTHER["rename_backup.json"] = OTHER_TOOL
OTHER["repair_gate.json"] = "#4347: {verdict, at, stats} of the text repair split test, read with a {} default; a missing or bad file means the test is still running (odd issues repaired, even ones logged)"
OTHER["result.json"] = "#4087: the record of one Codex run, written once in its own folder and never read back"
OTHER["review_effort_guard.json"] = "#4339: {off, why, ts, since}, read with a {} default and .get per key; a missing or bad file means the new review effort rule on (config [review_effort] decides) and the switch time is written again at the next review"
OTHER["review_trial.json"] = "#5615: {start, noted, text, off, done}, read with a {} default; a missing or bad file means the 48 h review trial starts again from the next tick, switched on (config decides)"
OTHER["reviewer_eval_cases.json"] = "#5905: the fixed eval cases, a committed repo file (not under .runs), checked by test_reviewer_eval.py"
OTHER["reviewer_eval_replies.jsonl"] = APPEND_LOG
OTHER["rollup.jsonl"] = APPEND_LOG
OTHER["round.json"] = "#4594: {round_day, forwarded}, read with a {} default; a missing or bad file means the daily round may go out once more"
OTHER["rule_acts.jsonl"] = "#5907: append-only {ts, rule}; readers skip a bad line; a missing file or one younger than 30 days shows unknown, not 0"
OTHER["rule_trial.json"] = "#5907: {month, trial, done}, read with a {} default; a missing or bad file means this month starts again, a rule left off by `_trial` goes back on by its time"
OTHER["rung.blocked"] = LOCK_BEAT
OTHER["script_gate.jsonl"] = APPEND_LOG
OTHER["self_managed.json"] = "#5487: the owner's mark in the private folder (not under .runs), only its existence is read; missing = the rules are off"
OTHER["sessions.jsonl"] = APPEND_LOG
OTHER["settings.json"] = STATIC_DATA
OTHER["severity_shadow.jsonl"] = "#4347: one line per review in severity shadow mode, read line by line; a missing file or bad line means no shadow history (go-live is not ready)"
OTHER["show_sessions.json"] = "#5303: the server's show_sessions setting, sent to the PC (switch.op_view, away_view.py) and rewritten every minute; window.sound reads it in a try, a missing or bad file means no sound"
OTHER["silence.jsonl"] = APPEND_LOG
OTHER["slack_allow.json"] = STATIC_DATA
OTHER["slack_bridge.beat"] = LOCK_BEAT
OTHER["slack_bridge.lock"] = "#3369: one pid in plain text (single-instance lock), read with a default; a missing or bad file means no other copy runs"
OTHER["slack_delivery.jsonl"] = APPEND_LOG
OTHER["spam_dropped.jsonl"] = "#4162: append-only log of dropped messages; readers skip a bad line; a missing file means nothing was dropped"
OTHER["spam_seen.json"] = "#4162: {hash of agent+text: epoch it was last sent}, read with a default; a missing or bad file means the next repeat is delivered (fail open)"
OTHER["state.json"] = OTHER_TOOL
OTHER["state_packet.json"] = "#4357: {at, data}, read with a default; a missing, bad or older-than-10-min file means the role looks up itself"
OTHER["stats.jsonl"] = APPEND_LOG
OTHER["status_comment_log.jsonl"] = "#4486 rule 35: append-only history of status comments (status_comment.py), never read by code"
OTHER["step_budget.json"] = STEP_BUDGET
OTHER["stuck_decide.json"] = "New in #6722, with no older format; {orch, tasks, sent_at} read with .get, a missing or bad file takes a standing decision once more and starts the stuck clocks again"
OTHER["stuck_ladder.json"] = "#5068: {at (the last pass), items: {key: {first, tries, last, alarmed, told, dry, log, issues, cut}}} read field by field; a missing or bad file starts the clocks again (at worst one more automatic try)"
OTHER["stuck_lanes.json"] = DISPLAY_ONLY
OTHER["tap_cards.json"] = "New in #6506, with no older format; {script id: {card, title, at, state, closed, unread, told}} in the owner-run private folder, read with .get; a missing or bad file means no card is read back and a script may be offered once more (the service keeps one card open at a time)"
OTHER["tap_cards.lock"] = "#6506: a lock file (one read-and-write of tap_cards.json at a time), no content to read"
OTHER["task_requests.jsonl"] = APPEND_LOG
OTHER["task_trigger.json"] = "#4352: {seen, sent, alarmed: event key -> epoch; fail_since, fail_alarmed: the pass-failed clock (#4370); hand: {issue: epoch it was handed to the executor, #5068, one at a time}}, read with a default; a missing or bad file means each event may send its task one more time"
OTHER["task_watch.json"] = "#4352: the watched groups, owner-edited list in the repo (not a run state), read by task_trigger.load_cfg; a bad file stops the trigger step with one log line"
OTHER["tick.json"] = PRIVATE_FOLDER   # #4886 ev_cache.json: game_health_tick reads it with a {} default; a bad file = one full 24 h read
OTHER["tiers.json"] = STATIC_DATA
OTHER["tool_update.json"] = "#4144: {install name: row, _last_run}, read with a default; a missing or bad file means no check yet (a new row is made at the next run)"
OTHER["tool_update_installs.json"] = "#4144: owner-written list of installs, read with a fallback to the built-in list; a missing or bad file means the defaults"
OTHER["toolong.json"] = RESULT_KEY
OTHER["tree_state.json"] = "#5068 h: {at, total, outside, counts, faults, unconfirmed, live} or {at, unknown, why}: written by tree_check.tick, read field by field by the board and the stuck ladder (a file older than 10 min or unknown = no claim); a missing or bad file starts again (one more live read of a blocker number)"
OTHER["trial_conclusions.json"] = OTHER_TOOL
OTHER["trials.json"] = OTHER_TOOL
OTHER["unblock_priority.json"] = "#5068: {at, raised: {number: {from, to, blocks, why}}, cards: [numbers]} rewritten on a change; read by runner_rungs.order_key via cards_seen; a missing or bad file means at worst one repeated log line and no card skip in the pick order"
OTHER["unblock_priority.jsonl"] = "#5068: append-only history of the raises, read by people only"
OTHER["universe.json"] = STATIC_DATA
OTHER["unread_picks.json"] = "#2294: [issue numbers] the picks a pass left unread, read with a [] default (a bad file or entry counts as []); a missing or bad file means one pass checks in the plain pick order"
OTHER["usage_cuts.jsonl"] = APPEND_LOG
OTHER["usage_headless.jsonl"] = APPEND_LOG
OTHER["usage_hist.jsonl"] = APPEND_LOG
OTHER["usage_sessions.jsonl"] = APPEND_LOG
OTHER["vapid_backup.json"] = OTHER_TOOL
OTHER["wait.json"] = OTHER_TOOL
OTHER["wait_checks.json"] = "New in #6593, with no older format; {done: {issue: {asked, at, result}}} read with .get, a missing or bad file checks an overdue task once more"
OTHER["wait_merges.json"] = "New in #6594, with no older format; {issue: {at, checked}}, merges that left the PR cache; a missing or bad file is read live again"
OTHER["wait_relabel_undo.json"] ="New in #6594, with no older format; the one-time relabel's undo list [{n, add, remove, line, body}], read only by wait_labels.py --undo"
OTHER["watchdog.beat"] = LOCK_BEAT
OTHER["watchdog.lock"] = LOCK_BEAT
OTHER["windows.json"] = "#5327: what the other machine's commands said, sent to the PC's lanes pane (switch.op_view, away_view.py) and rewritten every minute; the pane reads each in a try, a missing or bad file shows 'unavailable' until the next round"
OTHER["wording_gate.jsonl"] = APPEND_LOG
OTHER["world_map_fail.json"] = "#4343: {since}: when the map builds started failing, read with a default"
OTHER["zero_lanes.json"] = "#5498: {since} the zero-lanes alarm's clock; a missing or bad file starts the 5 min clock again"
# sorted-list: end
GAP = {}         # #2566: every state file has a reader call; a new file with no isolated reader needs a small reader first, not a GAP entry
GAP_MAX = 0

NAME_RE = re.compile(r"""["']([A-Za-z0-9_\-.]+\.(?:json|jsonl|lock|beat|blocked))["']""")


def used_names():
    """Every file name the non-test sources of tools/ and tools/runner/ mention in quotes."""
    out = {}
    for p in sorted(list((HERE).glob("*.py")) + list(HERE.parent.glob("*.py")) + list((HERE.parent / "move").glob("*.py"))):
        if p.name.startswith("test_"): continue
        for n in NAME_RE.findall(p.read_text(encoding="utf-8", errors="replace")): out.setdefault(n, p.name)
    return out


def coverage_problems(used=None, state=None, other=None, fixdir=None):
    """-> list of lines: names with no fixture/classification, and state files whose fixture file is missing."""
    used = used_names() if used is None else used
    state = STATE_FILES if state is None else state
    other = OTHER if other is None else other
    fixdir = FIX if fixdir is None else fixdir
    bad = [f"{n} (used in {w}): no old-format fixture in tools/runner/testdata/state/ and no entry in STATE_FILES; add both, or list it in OTHER with the reason"
           for n, w in sorted(used.items()) if n not in state and n not in other]
    bad += [f"{n}: in STATE_FILES but tools/runner/testdata/state/{n} is missing" for n in sorted(state) if not (Path(fixdir) / n).exists()]
    return bad


def run_case(name, fn):
    for f in list(RUNS.iterdir()):
        shutil.rmtree(f) if f.is_dir() else f.unlink()
    shutil.copy(FIX / name, RUNS / name)
    try: fn()
    except Exception as e: return f"{type(e).__name__}: {e}"
    return None


if __name__ == "__main__":
    # --- the coverage rule itself works: a made-up new state file is named in the failure, a classified one is not
    probs = coverage_problems(used={"brand_new_state.json": "x.py", "stats.jsonl": "x.py"}, state={}, other=OTHER)
    assert len(probs) == 1 and probs[0].startswith("brand_new_state.json"), probs
    assert coverage_problems(used={"gh_limited.json": "x.py"}, state={"gh_limited.json": None}, other={}, fixdir=Path(tempfile.mkdtemp())), "a missing fixture file is named"

    # --- the real coverage: every file name in the sources has a fixture or a reason
    probs = coverage_problems()
    assert not probs, "state files without an old-format fixture:\n  " + "\n  ".join(probs)

    stray = sorted(f.name for f in FIX.iterdir() if f.name not in STATE_FILES)
    assert not stray, f"fixtures with no entry in STATE_FILES: {stray}"

    # --- the fixtures are read: no crash, per file
    fails = {}
    for name, fn in sorted(STATE_FILES.items()):
        r = run_case(name, fn)
        if r: fails[name] = r
    assert not fails, "state files that crash on their old-format fixture:\n  " + "\n  ".join(f"{n}: {r}" for n, r in fails.items())
    gap = sorted(GAP)
    assert len(gap) <= GAP_MAX and not (set(gap) & set(STATE_FILES)), f"GAP grew or lists a covered file: {len(gap)} > {GAP_MAX}"
    assert not [n for n, why in OTHER.items() if why.startswith("GAP")], "a GAP entry in OTHER: give the file a small reader and a fixture instead"
    stale = sorted(n for n in STATE_FILES if OTHER.get(n, "").startswith("GAP"))
    assert not stale, f"in STATE_FILES but still GAP: {stale}"
    print(f"test_state_formats OK ({len(STATE_FILES)} state files with a fixture, {len(OTHER)} others classified, {len(gap)} still GAP: no reader call yet)")
