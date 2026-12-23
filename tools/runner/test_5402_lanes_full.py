"""#5402: free worker places stayed empty while ready tasks waited. A pick dropped by a step AFTER the lanes were filled (issue closed, open PR with no step, fresh work)
left its lane empty: the pass now picks the next startable task in the same pass. Seam: runner.run_pass; GitHub, the governor and the start itself are fakes.
Run: python3 tools/runner/test_5402_lanes_full.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import json
import runner as R, starts
starts.ON_LIMIT = None

def it(n): return {"number": n, "labels": ["ready-for-agent", "pack", "P1"], "title": f"t{n}", "body": "## Acceptance\n- [ ] `x` ends with y\n",
                   "createdAt": f"2026-12-01T00:00:{n % 60:02d}Z", "updatedAt": "2099-12-21T00:00:00Z", "author": {"login": "igalgerman"}}
TASKS = [it(n) for n in (701, 702, 703, 704, 705)]
GV = {"lanes": 3, "stop": False, "why": "ok", "pct": 10}

R.DRY, R.USE_HERDR, R.TERM, R.CANARY_SLOT, R.FACTORY_MAX = False, True, "t", 0, 100
R.stats.read_events = lambda *a, **k: []
for name in ("ensure_labels", "write_queue", "ask_acceptance", "core_limit_pass", "notify_pass", "tell_orchestrator", "set_labels"): setattr(R, name, lambda *a, **k: None)
R.migrate_human = R.dedupe_open_prs = lambda: []
R.spawn_lanes = lambda: (0, "")
R.held_refuse = lambda *a, **k: (lambda n: False)
R.pr_waits = lambda n, *a, **k: False
R.fresh_probe = lambda n, now=None: ""
R.refuse_logged = lambda n: False
R.governor_pass = lambda *a, **k: dict(GV)
R.resume_lookup = lambda n: None
R.gh = lambda *a, **k: (0, json.dumps([{**i, "labels": [{"name": l} for l in i["labels"]]} for i in TASKS])) if a[:2] == ("issue", "list") else (0, "{}")
REAL = R.drop_over, R.open_pr_resumes, R.hold_fresh

def one_pass(closed=(), pr_no_step=(), fresh=()):
    started, asked = [], []
    R.start_chosen = lambda chosen, wmap, **k: (started.extend(c["number"] for c in chosen) or [(c["number"], "started") for c in chosen])
    def drop(chosen, state=None): asked.extend(c["number"] for c in chosen); return [c for c in chosen if c["number"] not in closed]
    R.drop_over = drop
    R.open_pr_resumes = lambda chosen, lookup, gate=None: [c for c in chosen if c["number"] not in pr_no_step]
    R.hold_fresh = lambda chosen, *a, **k: [c for c in chosen if c["number"] not in fresh]
    assert R.run_pass() == 0
    assert len(asked) == len(set(asked)), f"an issue was checked twice: {asked}"
    return sorted(started)

assert one_pass() == [701, 702, 703], "3 lanes, nothing refused"
assert one_pass(closed={701}) == [702, 703, 704], "a closed pick: the next task takes its lane"
assert one_pass(pr_no_step={702}) == [701, 703, 704], "a pick whose PR has no step: the next task takes its lane"
assert one_pass(fresh={703}) == [701, 702, 704], "a pick with fresh work: the next task takes its lane"
assert one_pass(closed={701, 704}, fresh={702}) == [703, 705], "a refused replacement is replaced too, until none is left"
assert one_pass(closed={701, 702, 703, 704, 705}) == [], "all refused: nothing starts and the pass ends"

# (a) issues auto-resumed AFTER the first picks sorts before them: the refill sees the kept picks as running, so it never starts more runs than lanes
FIRST = list(TASKS)
TASKS = [{**it(n), "labels": ["blocked", "pack", "P1"]} for n in (699, 700)] + FIRST
R.resume_lookup = lambda n: {"pr": 1, "lane": n} if n in (699, 700) else None
R.resume_of = lambda info: ("review", "")
got = one_pass(closed={701})
assert got == [699, 702, 703], f"3 lanes, two auto-resumed: {got}"
R.resume_lookup = lambda n: None
# (b) 702 waits behind 701 (same file), 703 shares another file with 702: with 701 closed, 702 must not start beside the kept 703
def naming(n, *files): return {**it(n), "body": it(n)["body"] + "".join(f"Edit `{f}`.\n" for f in files)}
TASKS = [naming(701, "tools/a.py"), naming(702, "tools/a.py", "tools/b.py"), naming(703, "tools/b.py"), it(704), it(705)]
got = one_pass(closed={701})
assert got == [703, 704, 705], f"two runs on one file: {got}"
TASKS = FIRST
# (c) 702 is a kept pick that resumes at review and whose earlier worker reported RESULT: DONE (lane_count.finished): it starts now, so it holds its lane in the refill
(R.RUNS / "702").mkdir(parents=True, exist_ok=True); (R.RUNS / "702" / "worker1.out").write_text("RESULT: DONE https://github.com/x/y/pull/1\n", encoding="utf-8")
assert R.lane_fix_state([])[1](702), "the case needs a run that reads as finished"
got = one_pass(closed={701})
assert got == [702, 703, 704], f"3 lanes, a kept pick with a finished worker: {got}"

# the watchdog's lane check (watchdog.check_lanes) has its own refusal reads of up to 2 x LANE_READ_BUDGET_S: it was abandoned at the 120 s default and started no pass
import watchdog as W
assert W.STEP_LIMITS.get("check_lanes", W.STEP_LIMIT_S) > 2 * W.LANE_READ_BUDGET_S, W.STEP_LIMITS.get("check_lanes")
# a pick the start guard just refused is no candidate there either (run_pass refuses it): the next task is what the check sees, no pass is started for the refused one
seen = []
R.note_guard_refusal(701, "test")
R.pass_now = lambda issues, gv=None, refuse=None: (seen.extend((n, refuse(n)) for n in (701, 702)) or [])
W._gh_read = lambda *a: (0, R.gh("issue", "list")[1]); W.refresh_governor = lambda i: None; W.note_all_refused = lambda i: None
import provider_run; provider_run.refusal_watch = lambda *a: None; provider_run.extra_ready = lambda *a: []
W.check_lanes([])
assert seen == [(701, True), (702, False)], seen
print("ok #5402 lanes full")
