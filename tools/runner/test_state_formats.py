"""#2488: a state-file format change must keep reading the old format (#2304: a new gh_limited.json marker format broke every runner start).

Every state file the runner or watchdog reads under .runs has an old-format fixture in tools/runner/testdata/state/<name> and a
reader call here (STATE_FILES: the list). Each case copies the fixture into a fresh .runs, calls the code that reads it and must not raise.
COVERAGE: the test scans the tool sources for every file name under .runs; a name that is neither in STATE_FILES (with its fixture file)
nor in OTHER (with the reason it is not a state file) FAILS with its name, so a new state file cannot be added without a fixture.
Changing a format: keep reading the old one, then add the old shape to the fixture (FLOW.md, "State files").
Run: python3 tools/runner/test_state_formats.py"""
import importlib, os, re, shutil, sys, tempfile, time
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


def _gov_hold(): m("runner").gov_hold({"lanes": 3, "mode": "normal", "hold": 0}, NOW)
def _limited():
    G = m("ghcache")
    assert G.is_limited("app", NOW) in (True, False) and G.is_limited("app", NOW, res="core") in (True, False)
    G.mark_limited("app", "secondary rate limit", now=NOW, res="core", caller="test")      # the writer reads the marker too
def _override(): m("runner").override_step({"lanes": 3, "rule": "x"}, NOW)
def _pace(): m("pace").load(RUNS)
def _pc(): m("pcload").busy(RUNS, NOW); m("pcload").load(RUNS)
def _lanes():
    L = m("lanes"); L.clear_state(RUNS, 0)
def _core_limit(): m("core_limit").current({"max_core_min": 1, "max_core_max": 4}, RUNS / "core_limit.json")
def _starts(): m("starts").count(1, RUNS)
def _usage_by_entity(): m("usage_entities").load()
def _sweep(): m("watchdog")._load_seen()
def _self_restart(): m("watchdog")._self_restart_at()
def _last_pass(): m("watchdog").last_pass_start()
def _refused(): m("runner").refusal_state()
def _dead(): m("runner").dead_state()
def _read_json(name): return lambda: m("runner")._read_json(name)
def _spp(): m("starts_per_pr").starts_of(1) if hasattr(m("starts_per_pr"), "starts_of") else m("starts_per_pr")._starts(1)

def _sub(name, sub):
    """The reader looks in a sub-folder of .runs (issue folder, owner_apply): move the fixture there first."""
    d = RUNS / sub; d.mkdir(exist_ok=True); shutil.copy(RUNS / name, d / name)
def _answer(): _sub("answer.json", "1"); m("runner").pending_answer(1); m("runner").take_answer(1)
def _approved(): _sub("approved.json", "owner_apply"); m("owner_apply").approved({"kinds": {}}, home=RUNS)
def _remote(): _sub("remote.json", "1"); assert m("qwin").session_of(1) == "s"
def _waitcp(): _sub("wait_checkpoint.json", "1"); assert m("waitcp")._take(1, RUNS)
def _ctl_sessions(): m("recover").record_session(RUNS, "orchestrator", "s2", "/x"); m("usage_entities").control_session_map(RUNS)
def _usage_mon(name): return lambda: m("usage_monitor")._read(name, {})
def _pc_tick(): m("pcload").tick([], lambda *a: None, lambda *a: None, now=NOW, sample={"cpu": 1, "ram_free": 5, "procs": []}, runs=RUNS, st={})
def _three(): m("three_repos").tick(lambda *a: None, now=NOW, gh=lambda *a, **k: (0, "[]"))
def _main_idle(): m("main_idle").run(m("runner"), lambda *a: None, lambda *a: None, now=NOW, state_file=RUNS / "main_idle.json", read=lambda: None)
def _credit_budget(): m("credit_watch").snapshot_tick(NOW, lambda *a, **k: None, runs=RUNS, path=RUNS / "credit_budget.json", log=lambda *a: None)
def _spp(): m("starts_per_pr").comment_once("2020-01-01", lambda *a, **k: (1, ""))


# the list the issue asks for: file name -> the call that reads it (the PR body prints this list)
STATE_FILES = {
    "gh_limited.json": _limited,
    "governor.json": _gov_hold,
    "override.json": _override,
    "pace.json": _pace,
    "pc.json": _pc,
    "lanes.json": _lanes,
    "stuck.json": call("stuck", "_load"),
    "canary.json": call("canary", "_load"),
    "cloudwatch.json": call("cloudwatch", "_load"),
    "console_state.json": call("console_state", "_load"),
    "console_msgs.json": call("console", "_load"),
    "console_mirror.json": call("console_mirror", "_load"),
    "console_now.json": call("console_now", "_load"),
    "control_health.json": call("control_health", "load"),
    "crash_issue.json": lambda: m("crash_issue")._load(RUNS / "crash_issue.json"),
    "cutover_watch.json": call("cutover_watch", "load"),
    "desks_state.json": call("desks", "_load"),
    "gh_webhook.json": call("ghwebhook", "_load"),
    "main_red.json": lambda: m("main_red")._load(RUNS / "main_red.json"),
    "mainsync.json": call("mainsync", "load"),
    "nightly.state.json": call("nightly", "load_state"),
    "orch_notes.json": lambda: m("notes")._load(RUNS / "orch_notes.json"),
    "owner_action.json": call("owner_action", "_state"),
    "owner_q.json": call("owner_q", "_state"),
    "qwin.json": call("qwin", "load"),
    "qwin_chat.json": call("qwin", "load_chat"),
    "ramp_check.json": call("ramp_check", "_load"),
    "repo_access.json": call("repo_access", "_state"),
    "privacy_scrub.json": call("scrub", "_load"),
    "topics.json": call("topics", "_load"),
    "trends.state.json": call("trends", "_load"),
    "usage_review.json": call("usage_review", "load"),
    "usage_by_entity.json": _usage_by_entity,
    "mission.json": call("mission", "load_state"),
    "mergegap.json": lambda: m("mergegap")._load(RUNS / "mergegap.json"),
    "red_stale.json": lambda: m("red_stale")._load(RUNS / "red_stale.json"),
    "live_check.json": lambda: m("live_check")._load(RUNS / "live_check.json"),
    "automerge_check.json": lambda: m("automerge_check")._load(RUNS / "automerge_check.json"),
    "conflicts.json": lambda: m("conflicts")._load(RUNS / "conflicts.json"),
    "deploy_watch.json": lambda: m("deploy_watch")._load(RUNS / "deploy_watch.json"),
    "disk_check.json": lambda: m("diskwatch")._load(RUNS / "disk_check.json"),
    "api_credit.json": call("api_credit", "_load"),
    "ai_observer.state.json": call("ai_observer", "load_state"),
    "dot_request_seen.json": call("dot_request", "_load_seen"),
    "credit_cap.json": call("credit_cap", "_state", RUNS),
    "credit_pace.json": call("credit_pace", "_state", RUNS),
    "credit_watch.json": call("credit_watch", "_state", RUNS),
    "credit_lane.json": lambda: m("credit_lane")._json(RUNS / "credit_lane.json"),
    "credit_review.json": call("credit_review", "load_state", RUNS),
    "credit_jobs.json": call("credit_jobs", "_state", RUNS),
    "findwork.json": call("findwork", "_state", RUNS),
    "backoff.json": call("backoff", "load", RUNS / "backoff.json"),
    "core_limit.json": _core_limit,
    "core_wait.json": _read_json("core_wait.json"),
    "usage_monitor.json": call("usage_monitor", "_read", "usage_monitor.json", {}),
    "usage_alarms.json": _read_json("usage_alarms.json"),
    "usage_report.json": _read_json("usage_report.json"),
    "progress_alarm.json": _read_json("progress_alarm.json"),
    "remote_refused.json": _refused,
    "dead_lanes.json": _dead,
    "pass_start.json": _last_pass,
    "sweep_seen.json": _sweep,
    "watchdog_self_restart.json": _self_restart,
    "model_starts.json": _starts,
    "gh_budget.json": call("budget", "_load"),
    "gh_budget_watch.json": lambda: m("budget_watch")._load(RUNS),
    "owner_order_alarm.json": lambda: m("owner_order").load_state(RUNS / "owner_order_alarm.json"),
    "usage_roles.json": call("usage_roles", "load", RUNS),
    "observer.state.json": call("observer", "load_state"),
    "gh_app_token.json": call("ghauth", "_read"),
    "slack_cutover.json": call("slack_cutover", "load"),
    "usage_calib.json": lambda: m("usage_split").load(RUNS),
    "alerts.json": call("alerts", "load"),
    "parked-at.json": lambda: m("parked")._last_at({}, disk=True),
    "asks.json": call("ask_registry", "load", RUNS),
    "dot_tasks.json": call("dot_reminder", "load", RUNS),
    "intake_trace.json": lambda: m("intake_trace").due({"open": [{"number": 5, "labels": []}, {"number": 6, "labels": []}]}, m("intake_trace").load(RUNS), {}, NOW),
    "cloud_probe.json": lambda: m("repo_access")._probe(NOW),
    "owner_round.json": lambda: m("owner_round").spent(NOW),
    "interaction_limit.json": lambda: m("interaction_limit").tick(tell=lambda *a: None, log=lambda *a: None, now=NOW, send=lambda *a, **k: None, fetch=lambda repo, login: (1, "no answer"), repos=["o/r"], private=lambda r: False),
    "gitid_alarm.json": lambda: m("gitid").alarm("remote: GH007 email privacy", RUNS, lambda *a: None, now=NOW),
    "disk.json": lambda: m("diskwatch").stop_lanes_now(RUNS / "disk.json"),
    "act.json": lambda: m("health_act").load_act(RUNS),
    "ai_governor.json": lambda: m("ai_governor")._load("ai_governor.json", None),
    "ai_governor_hist.json": lambda: m("ai_governor")._load("ai_governor_hist.json", []),
    "ai_governor_state.json": lambda: m("ai_governor")._load("ai_governor_state.json", {}),
    "ai_governor_usage.json": lambda: m("ai_governor")._load("ai_governor_usage.json", []),
    "answer.json": _answer,
    "approved.json": _approved,
    "ci_gate.json": _read_json("ci_gate.json"),
    "ci_signals.json": _read_json("ci_signals.json"),
    "control_sessions.json": _ctl_sessions,
    "freeze_spans.json": lambda: m("freeze").frozen_seconds(RUNS, 0, NOW),
    "freeze.json": _usage_mon("freeze.json"),
    "plan.json": _usage_mon("plan.json"),
    "owner_todo.json": _usage_mon("owner_todo.json"),
    "usage.json": _usage_mon("usage.json"),
    "main_ci.json": lambda: m("dot_reads").ci_state({}, now=NOW),
    "use_it_owner.json": lambda: m("use_it").owner_route(RUNS, NOW),
    "starts_per_pr.json": _spp,
    "three_repos.json": _three,
    "main_idle.json": _main_idle,
    "wait_checkpoint.json": _waitcp,
    "orch_wakeups.json": lambda: m("wakeups").tick(RUNS / "none.jsonl", True, now=NOW, runs=RUNS),
    "express_cap.json": lambda: m("express_cap").tick([], now=NOW, state=RUNS / "express_cap.json"),
    "qwin_flags.json": lambda: m("qwin").st_flag("x"),
    "qwin_nopush.json": lambda: m("qwin").nopush(),
    "qwin_paged.json": lambda: m("qwin").paged(),
    "remote.json": _remote,
    "gh_cache.json": lambda: m("ghcache").load(),
    "owner_q_comments.json": lambda: m("owner_q")._cache_load(),
    "credit_budget.json": _credit_budget,
    "dot_digest.json": lambda: m("dot_digest").tick(now=NOW, post=lambda t: None, state=RUNS / "dot_digest.json", cfg={}),
    "pc_fail.json": _pc_tick,
    "pc_alarm.json": _pc_tick,
}

# every other name the sources write or read under .runs / elsewhere, with the reason it is not a state file that needs a fixture
OTHER = {}
def _other(reason, names): OTHER.update({n: reason for n in names.split()})
_other("append-only log (a line per event; readers skip a bad line)",
       "actions.jsonl audit.jsonl churn.jsonl credit_review_ledger.jsonl dot_ops.jsonl doublework.jsonl eta.jsonl events.jsonl headless_starts.jsonl "
       "idle_lanes.jsonl metrics.jsonl records.jsonl refreshes.jsonl rollup.jsonl script_gate.jsonl sessions.jsonl silence.jsonl skill_usage.jsonl "
       "stats.jsonl usage_cuts.jsonl usage_headless.jsonl usage_hist.jsonl usage_sessions.jsonl")
_other("lock or heartbeat file: its content is not read",
       "credit_cap.lock merge-ok-post.lock gh_app_token.lock integrate.lock pass.lock watchdog.lock game_health.beat health.beat slack_bridge.beat watchdog.beat rung.blocked")
_other("static config or data shipped in the repo, not runner state",
       "owner_apply_allow.json owner_todo_seed.json slack_allow.json tiers.json registry.json settings.json manifest.json coverage.json universe.json bench_issues.json parent_actions.json")
_other("display output, written only (nobody reads it back as state)",
       "board.json inspector_mod.json desks.json stuck_lanes.json pr_conflicts.json ai_ready.json queue.json card.json page.json")
_other("written only, nobody reads it back as state (the dashboard/board copy it)", "pass.json")
_other("not a file: a result key in a test, not a state file", "toolong.json")
# GAP (#2566): read inline in a long tick function with no isolated reader yet; ONE line of reason per file. The list may only shrink (GAP_MAX).
GAP = {
    "askback.json": "relay._asked(words, h) reads the private OREN_HOME folder, not .runs",
    "beatcheck.json": "read inline in beatcheck.main()",
    "behind_fix.json": "read inline in the runner pass (runner.py behind-fix step)",
    "changed.json": "read inline in owner_apply.tick(), under ~/.oren/owner_apply",
    "console.json": "read from ~/.oren/console.json (OREN_CONSOLE_JSON) by console_mirror/owner_q, not .runs",
    "control_state.json": "read inline in a watchdog tick (watchdog.py control state)",
    "finish_alarm.json": "read inline in the watchdog finish alarm",
    "freeze.recovered.json": "only renamed by recover.py, never read",
    "game_health_weekly.json": "read inline in a watchdog weekly tick",
    "game_retro.json": "read inline in a watchdog retro tick",
    "gh_gql_alarm.json": "read in ghcache.gql_alarm only above the call limit (needs the call log)",
    "handoff.json": "read by overlap.tick / dashboard inline with a role set",
    "logkey_check.json": "read inline in logkey_check.main()",
    "orphans_seen.json": "read inline in a watchdog tick",
    "owner_weekly.json": "write-only producer proof (#2435)",
    "q.answers.json": "read inside canary.run (a question window)",
    "q.json": "read inside canary.run (a question window)",
    "report_registry.json": "read inline in a watchdog tick",
    "review_gap.json": "read inline in watchdog review_gap_tick",
    "roy_push.json": "read in roy_push.tick after a GitHub read (owner_q)",
    "skill_usage_state.json": "read inside skill_usage.tick (never raises, no value to return)",
    "slack_bridge_watch.json": "read inline in a watchdog tick",
    "slack_state.json": "read inline in console_now and slack_accept",
    "usage_alarm.json": "read inline in usage_entities.tick (needs the whole usage table)",
    "tick.json": "game_health_tick.GH.jload (never raises, gate state)",
}
GAP_MAX = 25     # may only go down: a new GAP entry fails the test
_other("GAP: no isolated reader yet (see GAP above)", " ".join(GAP))

_other("another tool's file (skill_eval, game_health, privacy_cleanup, owner_run, vapid_secrets) or a name in a comment: the runner and watchdog do not read it",
       "cases.json conclusions.json trial_conclusions.json trials.json state.json privacy_cleanup_plan.json vapid_backup.json owner_run_state.json .meta.json wait.json rename_backup.json")

NAME_RE = re.compile(r"""["']([A-Za-z0-9_\-.]+\.(?:json|jsonl|lock|beat|blocked))["']""")


def used_names():
    """Every file name the non-test sources of tools/ and tools/runner/ mention in quotes."""
    out = {}
    for p in sorted(list((HERE).glob("*.py")) + list(HERE.parent.glob("*.py"))):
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
    stale = sorted(n for n in STATE_FILES if OTHER.get(n, "").startswith("GAP"))
    assert not stale, f"in STATE_FILES but still GAP: {stale}"
    print(f"test_state_formats OK ({len(STATE_FILES)} state files with a fixture, {len(OTHER)} others classified, {len(gap)} still GAP: no reader call yet)")
