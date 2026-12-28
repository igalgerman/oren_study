"""#5527: the housekeeping part of a runner pass, after the lanes are filled and the 'pass' lock is free: everything a start does not need. It has its own
lock ('house'): a slow or hung one never stops the filler, the next pass just skips it. It also keeps the list of red / conflicting PRs of blocked issues
that the filler reads (.runs/filler_facts.json). New code beside runner.py (#4912), which re-exports every name here; runner's names are read through _R()."""
import json, sys
import passlog as PL

def _R(): return sys.modules["runner"]

__all__ = ['housekeeping', 'save_facts', 'due_saved', 'ready_saved', 'DUE_FILE']

DUE_FILE = [False]      # True while the filler picks: pass_now reads due_saved() instead of asking GitHub

READY_FRESH_S = 900

def _file(): return _R().RUNS / "filler_facts.json"

def _facts():
    try:
        d = json.loads(_file().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError): return {}

def due_saved():
    """The issues whose open PR the last housekeeping found red or conflicting (#3492)."""
    try: return {int(n) for n in _facts().get("due") or []}
    except (ValueError, TypeError): return set()

def ready_saved(issues):
    """The governor's ready count: what the last housekeeping found startable (#2752); older than READY_FRESH_S or missing = the ready labels."""
    R, d = _R(), _facts()
    if isinstance(d.get("ready"), int) and isinstance(d.get("at"), (int, float)) and R.time.time() - d["at"] < READY_FRESH_S: return d["ready"]
    return len(R.waiting_ready_list(R.lane_issues(issues)))

def save_facts(issues):
    """What the filler may not ask GitHub for itself: the red / conflicting PRs of blocked issues and the startable count."""
    R = _R()
    due, found = R.fix_due_lookup(R.resume_lookup, has_pr=R.open_pr_checker()), []
    def ask(n):
        v = due(n)
        if v: found.append(n)
        return v
    R.ready_issues(issues, R.pending_nums(issues), ask)      # asks only about issues that wait for an open blocker
    facts = {"due": found, "ready": R.ready_count(issues), "at": R.time.time()}
    try: _file().write_text(json.dumps(facts), encoding="utf-8")
    except OSError: pass

def _migrate(issues):
    """#264: owner gets only real questions; blocked issues with an open PR resume."""
    R = _R()
    moved = set(R.migrate_human())
    for i in issues:                                    # migrated ones are now plain blocked: auto_resume may take them
        if i["number"] in moved:
            i["labels"] = [l for l in i["labels"] if l != "ready-for-human"] + ["needs-orchestrator"]
            R.log_line(f"{R.now()} #{i['number']}: ready-for-human without a QUESTION -> needs-orchestrator")

def _resume(issues):
    R = _R()
    for m, step in R.auto_resume(issues, R.timed_lookup('resume', R.resume_lookup_safe), R.set_labels, lambda k, b: R.gh("issue", "comment", str(k), "--body", b), R.tell_orchestrator):
        R.log_line(f"{R.now()} #{m}: auto-resume at {step}")

def _acceptance_tick():
    """#4324: a would-hold whose task was completed with the same Acceptance text was wrongly held (body + reason read live)."""
    R = _R()
    import loop_gate
    if loop_gate.mode() != "off": loop_gate.acceptance_tick(R.time.time(), (R.ghcache.load() or {}).get("closed"), R.issue_close_live, R.RUNS)

def housekeeping(issues, gv, refused, stuck):
    R = _R()
    try: lock = R.FileLock("house").__enter__()
    except R.Blocked:
        R.log_line(f"{R.now()} housekeeping: an earlier one still runs, skipped"); return
    def step(name, fn):
        with PL.step(name): fn()
    def sweep():
        if stuck: R.ensure_labels()
        for s in stuck: R.block_stuck(s["number"], R.CFG["stuck_hours"])
    try:
        step("write queue", lambda: R.write_queue(issues))      # #1120: queue order for the board
        if refused: step("ask acceptance", lambda: R.ask_acceptance(refused))
        step("migrate human", lambda: _migrate(issues))
        step("auto resume", lambda: _resume(issues))
        step("core limit", lambda: R.core_limit_pass(issues, gv, core_held_n=R.core_held()))      # #903: one step per pass (once an hour inside)
        step("acceptance tick", _acceptance_tick)
        step("filler facts", lambda: save_facts(issues))
        step("duplicate PRs", R.dedupe_open_prs)      # #843: two PRs for one issue: keep one, draft the other
        step("stuck sweep", sweep)
        step("after merge", lambda: R.after_merge_step(issues))      # #5562: last: a game's live check may wait minutes
    finally: lock.__exit__()
