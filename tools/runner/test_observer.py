"""#1474 observer label check: ready-for-agent + blocked, two P labels, no P label, two model:/effort: labels. No network (fake gh).
Run: python3 tools/runner/test_observer.py   (pytest works too)"""
import json, os, sys, tempfile, time
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")   # #229: tests never write to the live .runs
os.environ["OREN_TEST"] = "1"
from pathlib import Path
sys.argv.append("--dry-run"); sys.path.insert(0, str(Path(__file__).resolve().parent))
import runner as R
import observer as ob
import notes

NOW = 1_000_000.0

def issue(n, *labels, body="", times=None):
    return {"label_times": times or {}, "number": n, "title": f"t{n}", "labels": list(labels), "body": body, "createdAt": "", "updatedAt": "", "touched_min_ago": 0, "no_run_min": 0}

def snap(*issues):
    return {"issues": list(issues), "orchestrator": "busy", "orchestrator_idle_min": 0, "open_prs": [], "integrating": False, "terminals": []}

def label_acts(*issues):
    return ob.label_rules(snap(*issues))

class Fake:
    """Records set_labels / gh comment / tell_orchestrator calls instead of touching GitHub."""
    def __enter__(self):
        self.labels, self.gh, self.told, self.woke = [], [], [], []
        self.o = (R.set_labels, R.gh, R.tell_orchestrator, ob.STATE, ob.LOG, ob.LAST, ob.snapshot, notes.board)
        R.set_labels = lambda n, add=(), remove=(): self.labels.append((n, list(add), list(remove)))
        R.gh = lambda *a, **k: (self.gh.append(a), (0, ""))[1]
        R.tell_orchestrator = lambda t: self.woke.append(t)   # #4827: must stay empty, the line goes to the board
        notes.board = lambda t, path=None: self.told.append(t) or 0
        tmp = Path(tempfile.mkdtemp()); ob.STATE, ob.LOG, ob.LAST = tmp / "s.json", tmp / "l.log", tmp / "last"
        return self
    def __exit__(self, *e): R.set_labels, R.gh, R.tell_orchestrator, ob.STATE, ob.LOG, ob.LAST, ob.snapshot, notes.board = self.o

def test_ready_and_blocked():
    assert not label_acts(issue(1, "P2", "ready-for-agent")) and not label_acts(issue(1, "P2", "blocked"))
    with Fake() as f:                       # executed: the older label of the pair goes, the fix is logged as a comment
        s = snap(issue(7, "P2", "ready-for-agent", "blocked", times={"ready-for-agent": 5, "blocked": 9}))
        assert label_acts(s["issues"][0])[0][:2] == ("fix_labels", 7)
        assert ob.execute("fix_labels", 7, "x", s) is True
        assert f.labels == [(7, [], ["ready-for-agent"])] and any(g[:2] == ("issue", "comment") for g in f.gh)

def test_open_body_hold_preserves_blocked():
    for body in ("Blocked by: #8", "Hold: until the guard fix is live"):
        held = issue(7, "P2", "ready-for-agent", "blocked", body=body,
                     times={"ready-for-agent": 9, "blocked": 5})
        s = snap(held, issue(8, "P2"))
        assert ob.label_rules(s) == []
        with Fake() as f:
            assert ob.execute("fix_labels", 7, "x", s) is False
            assert f.labels == []
        held["labels"].append("needs-triage")
        assert ob.label_rules(s)[0][:2] == ("fix_labels", 7)
        with Fake() as f:
            assert ob.execute("fix_labels", 7, "x", s) is True
            assert f.labels == [(7, [], ["needs-triage"])]
        held.update(labels=["P0", "blocked", "in-progress"], touched_min_ago=99, no_run_min=99)
        s.update(orchestrator="idle", orchestrator_idle_min=99)
        assert not ob.rules(s)
        with Fake() as f:
            assert ob.execute("make_ready", 7, "x", s) is False
            assert ob.execute("rerun", 7, "x", s) is False
            assert f.labels == []

    unheld = issue(7, "P2", "ready-for-agent", "blocked", body="Blocked by: #8",
                   times={"ready-for-agent": 9, "blocked": 5})
    with Fake() as f:
        assert ob.execute("fix_labels", 7, "x", snap(unheld)) is True
        assert f.labels == [(7, [], ["blocked"])]


def label_removals_from_events(second_page_rc):
    def labeled(name, day):
        return {"event": "labeled", "label": {"name": name}, "created_at": f"2026-01-{day:02d}T00:00:00Z"}

    first_page = [labeled("blocked", 1), labeled("ready-for-agent", 2)] + [{"event": "commented"}] * 98
    second_page = [{"event": "commented"}] * 7 + [labeled("blocked", 3)]
    with Fake() as f:
        def events_api(*args, **kwargs):
            if args[0] != "api": return 0, ""
            if args[1].endswith("&page=2"): return second_page_rc, json.dumps(second_page)
            return 0, json.dumps(first_page)

        R.gh = events_api
        s = snap(issue(7, "P2", "ready-for-agent", "blocked", times=ob.label_times(7)))
        ob.snapshot = lambda now=None, st=None: s
        ob.run_once(now=NOW)
        return f.labels


def test_newest_label_on_second_page():
    assert label_removals_from_events(0) == [(7, [], ["ready-for-agent"])]


def test_failed_second_event_page_removes_no_label():
    assert label_removals_from_events(1) == []


def test_contradiction_3_fixture():      # #2489
    a = issue(21, "P2", "ready-for-agent", "blocked", times={"ready-for-agent": 9, "blocked": 5})          # agent is newer: drop blocked
    b = issue(22, "P2", "ready-for-agent", "ready-for-human", times={"ready-for-agent": 3, "ready-for-human": 8})  # human newer: drop agent
    c = issue(23, "P2", "ready-for-agent", "blocked", times={})                                           # intent unknown: flag only
    clean = issue(24, "P2", "ready-for-agent")
    s = snap(a, b, c, clean)
    assert ob.contradiction(a["labels"], a["label_times"]) == ("blocked", None)
    assert ob.contradiction(b["labels"], b["label_times"]) == ("ready-for-agent", None)
    assert ob.contradiction(c["labels"], {})[0] is None and ob.contradiction(c["labels"], {})[1]
    assert ob.contradiction(clean["labels"], {}) == (None, None)
    acts = ob.label_rules(s)
    assert sorted(x[1] for x in acts) == [21, 22]                       # c flagged, clean untouched
    assert [k for k, n, _ in ob.label_unclear(s, {}, NOW)] == ["contradict:23"]
    with Fake() as f:
        ob.snapshot = lambda now=None, st=None: s
        ob.run_once(now=NOW)
        assert sorted(f.labels) == [(21, [], ["blocked"]), (22, [], ["ready-for-agent"])]   # only the older label, once per issue
        assert len(f.told) == 1 and "#23" in f.told[0]
        assert len([l for l in ob.LOG.read_text().splitlines() if "fix_labels #21" in l]) == 1

def test_two_p_labels():
    assert ob.label_check(["P3", "P1"])[:2] == ([], ["P3"])           # clear: keep the more urgent
    assert ob.label_check(["P2", "P3", "P1"])[:2] == ([], ["P2", "P3"])
    assert label_acts(issue(2, "P1", "P3"))
    u = ob.label_check(["P0", "P2"])                                  # unclear: never escalate to P0 by guessing
    assert u[:2] == ([], []) and u[3][0][0] == "two-p"
    assert not label_acts(issue(2, "P0", "P2"))

def test_no_p_label():
    assert ob.label_check(["ready-for-agent"])[:2] == (["P2"], [])
    assert label_acts(issue(3, "core"))[0][:2] == ("fix_labels", 3)
    with Fake() as f:
        assert ob.execute("fix_labels", 3, "x", snap(issue(3, "core"))) is True and f.labels == [(3, ["P2"], [])]

def test_needs_triage_beside_ready_for_agent():      # #1474 reopened: stale needs-triage next to ready-for-agent is removed
    assert ob.label_check(["P2", "ready-for-agent", "needs-triage"])[:2] == ([], ["needs-triage"])
    assert not ob.label_check(["P2", "needs-triage"])[1]
    assert label_acts(issue(7, "P2", "ready-for-agent", "needs-triage"))[0][:2] == ("fix_labels", 7)
    with Fake() as f:
        assert ob.execute("fix_labels", 7, "x", snap(issue(7, "P2", "ready-for-agent", "needs-triage"))) is True and f.labels == [(7, [], ["needs-triage"])]
    # #4255 case: two P labels + all else fine is fixed in the same pass
    assert ob.label_check(["P2", "P3", "ready-for-agent"])[:2] == ([], ["P3"])

def test_two_model_or_effort_labels():
    assert ob.label_check(["P2", "model:opus", "model:sonnet"])[3][0][0] == "two-model"
    assert ob.label_check(["P2", "effort:high", "effort:low"])[3][0][0] == "two-effort"
    assert not ob.label_check(["P2", "model:opus", "effort:high"])[3]
    assert not label_acts(issue(4, "P2", "model:opus", "model:sonnet"))      # unclear: not edited
    s0 = snap(issue(4, "P2", "model:opus", "model:sonnet"))
    st = {}
    (key, n, text), = ob.label_unclear(s0, st, NOW)
    assert n == 4 and key == "two-model:4" and text.startswith("OBSERVER: #4") and "orchestrator" in text
    with Fake() as f:                       # #4827: told once as a board line (never a wake), not again for a week
        ob.snapshot = lambda now=None, st=None: s0
        ob.run_once(now=NOW); assert len(f.told) == 1 and f.woke == []
        ob.run_once(now=NOW + 6 * 3600 + 60); assert len(f.told) == 1
        ob.run_once(now=NOW + 7 * 24 * 3600 + 60); assert len(f.told) == 2

def test_hand_and_manual_get_only_the_missing_p():   # #5711
    for mark in ("hand", "manual"):
        for extra in ((), ("ready-for-human",)):
            s = snap(issue(30, mark, *extra, "needs-triage", "ready-for-agent", "blocked", times={"ready-for-agent": 5, "blocked": 9}))
            sel = ob.select_actions(ob.label_rules(s), s, {}, NOW)
            assert [a[:2] for a in sel] == [("fix_labels", 30)], (mark, extra, sel)
            with Fake() as f:
                assert ob.execute("fix_labels", 30, "x", s) is True
                assert f.labels == [(30, ["P2"], [])] and any(g[:2] == ("issue", "comment") for g in f.gh), (mark, extra, f.labels)
        s = snap(issue(31, mark, "bug", "ready-for-human"))
        with Fake() as f:
            ob.execute("fix_labels", 31, "x", s); assert f.labels == [(31, ["P1"], [])]

def test_hand_and_manual_change_no_other_label():   # #5711
    for mark in ("hand", "manual"):
        two_p = issue(32, mark, "P1", "P3", "ready-for-agent", "needs-triage")
        both = issue(33, mark, "P2", "ready-for-agent", "blocked", times={"ready-for-agent": 5, "blocked": 9})
        stuck = issue(34, mark, "P0", "blocked", "needs-orchestrator"); stuck["touched_min_ago"] = 99
        lost = issue(35, mark, "P2", "in-progress"); lost["no_run_min"] = 99
        s = {**snap(two_p, both, stuck, lost), "orchestrator": "idle", "orchestrator_idle_min": 99}
        with Fake() as f:
            ob.snapshot = lambda now=None, st=None: s
            ob.run_once(now=NOW)
            assert f.labels == [] and f.told == [], (mark, f.labels, f.told)

def test_observer_gives_the_same_p_as_filing():   # #5711
    import task_hygiene as TH
    cases = [("Add a thing", ["core"]), ("Broken thing", []), ("Crash on start", ["pack"]), ("x", ["bug"]), ("x", ["main-red"]), ("x", ["creator:main-red"]),
             ("x", ["polish"]), ("x", ["creator:polish"]), ("Polish the list", []), ("x", ["ready-for-human"]), ("Broken x", ["ready-for-human", "needs-triage"])]
    for title, labels in cases:
        i = issue(40, *labels); i["title"] = title
        s = snap(i)
        assert [a[:2] for a in ob.select_actions(ob.label_rules(s), s, {}, NOW)] == [("fix_labels", 40)], (title, labels)
        with Fake() as f:
            ob.execute("fix_labels", 40, "x", s)
            assert f.labels == [(40, TH.priority_for(title, labels), [])], (title, labels, f.labels)

def test_skips_and_limits():
    assert not label_acts(issue(5, "P2", "ready-for-human"), issue(6, "P2", "manual"))
    assert not ob.label_unclear(snap(issue(5, "ready-for-human", "model:opus", "model:low")), {}, NOW)
    sel = lambda s, st={}: ob.select_actions(ob.label_rules(s), s, st, NOW)
    s = snap(*[issue(n) for n in range(10, 20)])                      # ten fixes: the existing MAX_ACTIONS limit applies
    assert len(sel(s)) == ob.MAX_ACTIONS
    s = snap(issue(8))
    assert len(sel(s)) == 1 and sel(s, {"acted": {"fix_labels:8": NOW - 60}}) == []     # REPEAT_MIN
    s = {**snap(issue(9)), "open_prs": [{"headRefName": "lane/9"}]}
    assert sel(s) == []                                               # open lane PR: not touched
    # make_ready on P0+blocked+ready-for-agent is not undone by the label fix in the same run
    s = {**snap(issue(11, "P0", "blocked", "ready-for-agent", "needs-orchestrator")), "orchestrator": "idle", "orchestrator_idle_min": 99}
    s["issues"][0]["touched_min_ago"] = 99
    base = ob.rules(s)
    assert [a[0] for a in base] == ["make_ready"] and ob.label_rules(s, base) == []
    s["issues"][0]["labels"].remove("needs-orchestrator"); s["issues"][0]["labels"].remove("P0"); s["issues"][0]["labels"].append("P1")
    s["issues"][0]["label_times"] = {"ready-for-agent": 1, "blocked": 2}
    assert [a[0] for a in ob.label_rules(s, [])] == ["fix_labels"]

def test_no_make_ready_with_open_blocker():     # #2225
    blocked = issue(2156, "P2", "blocked", "needs-orchestrator", body="Blocked by: #1827")
    blocked["touched_min_ago"] = 60
    def S(*extra): return {**snap(blocked, *extra), "orchestrator": "idle", "orchestrator_idle_min": 40}
    assert ob.rules(S(issue(1827, "P2", "in-progress"))) == []                 # blocker open: no make_ready
    assert [a[0] for a in ob.rules(S())] == ["make_ready"]                      # blocker closed (not in the open snapshot)
    assert [a[0] for a in ob.rules(S(issue(1827, "later")))] == ["make_ready"]  # 'later' blocker counts as done

def test_single_start_refuses_open_blocker():   # #2225
    logs, labels, ran = [], [], []
    names = ("issue_by_number", "blocker_open", "log_line", "set_labels", "process", "DRY", "ensure_labels")
    o = {n: getattr(R, n) for n in names}
    try:
        R.ensure_labels = lambda: None
        R.issue_by_number = lambda n: {"number": n, "labels": ["ready-for-agent"], "title": "t", "body": "Blocked by: #1827"}
        R.blocker_open = lambda m: m == 1827
        R.log_line = logs.append; R.set_labels = lambda *a, **k: labels.append(a); R.process = lambda *a: ran.append(a) or "ok"; R.DRY = False
        assert R.run_issue(2156) == 0 and ran == [] and labels == [] and any("#2156 waits for #1827" in l for l in logs)
        R.blocker_open = lambda m: False
        R.run_issue(2156); assert len(ran) == 1                                 # blocker closed: starts
    finally:
        for n, v in o.items(): setattr(R, n, v)

def test_every_start_path_refuses_open_blocker():   # #2839
    """The poller, the watchdog orphan pickup and red_stale hand issues to process() without select(): process() itself must not start a fresh issue whose blocker is open."""
    labels, ran, logs = [], [], []
    o = (R.process_one, R.blocker_open, R.find_pr, R.set_labels, R.log_line, R.fast_ok)
    try:
        R.process_one = lambda *a: ran.append(a) or "DONE"
        R.find_pr = lambda n: None; R.fast_ok = lambda l: False
        R.set_labels = lambda *a, **k: labels.append((a, k)); R.log_line = logs.append
        iss = {"number": 2782, "labels": ["ready-for-agent", "in-progress"], "title": "t", "body": "Blocked by: #2758\nBlocked by: #2761"}
        R.blocker_open = lambda m: m == 2761                       # blocker open (also past review, PR waiting for the merge-OK)
        res = R.process(iss, "remote")
        assert ran == [] and res.startswith("WAITING") and "#2761" in res
        assert labels == [((2782,), {"remove": ["in-progress"]})]  # back to plain ready: no blocked label, so it restarts by itself
        ready = {**iss, "labels": ["ready-for-agent"]}
        assert R.ready_issues([ready], {2761}) == []               # still held while the blocker is open
        assert [i["number"] for i in R.ready_issues([ready], set())] == [2782]   # blocker closed: the pass picks it again
        R.blocker_open = lambda m: False
        assert R.process(iss, "remote") == "DONE" and len(ran) == 1
        R.blocker_open = lambda m: True; R.find_pr = lambda n: {"number": 9}   # an issue that already has its PR resumes
        assert R.process(iss, "remote") == "DONE" and len(ran) == 2
    finally: R.process_one, R.blocker_open, R.find_pr, R.set_labels, R.log_line, R.fast_ok = o

def test_poller_queue_path_refuses_open_blocker():   # #2839 (2nd cause): the queued pick has no body
    """start_chosen queues number/labels/title/createdAt only; process() must read the body live, so the poller path holds too."""
    import tempfile, lanes
    labels, ran = [], []
    o = (R.process_one, R.blocker_open, R.find_pr, R.set_labels, R.log_line, R.fast_ok, R.issue_by_number)
    try:
        R.process_one = lambda *a: ran.append(a) or "DONE"
        R.find_pr = lambda n: None; R.fast_ok = lambda l: False
        R.set_labels = lambda *a, **k: labels.append((a, k)); R.log_line = lambda *a: None
        R.issue_by_number = lambda n: {"number": n, "labels": ["ready-for-agent"], "title": "t", "body": "Blocked by: #2895"}
        R.blocker_open = lambda m: m == 2895
        with tempfile.TemporaryDirectory() as d:
            lanes.queue(Path(d), {"number": 2910, "labels": ["ready-for-agent", "in-progress"], "title": "t", "createdAt": "x"})
            picked = lanes.queued(Path(d))[0]
            assert "body" not in picked
            res = R.process(picked, "remote")
        assert ran == [] and res.startswith("WAITING") and "#2895" in res
        R.blocker_open = lambda m: False
        assert R.process(picked, "remote") == "DONE" and len(ran) == 1
    finally: R.process_one, R.blocker_open, R.find_pr, R.set_labels, R.log_line, R.fast_ok, R.issue_by_number = o

def test_refused_blocker_still_blocks_dependent():   # #2839 (2nd cause): pass_choice drops refused issues from the pool
    mk = lambda n, *l, body="": {"number": n, "labels": list(l), "title": "t", "createdAt": f"2026-12-0{n % 9 + 1}", "body": body}
    blocker = mk(2895, "ready-for-agent", "P2"); dep = mk(2910, "ready-for-agent", "P2", body="Blocked by: #2895\n## Acceptance\n- x")
    blocker["body"] = "## Acceptance\n- x"
    gv = {"stop": False, "lanes": 3, "week_pct": 10}
    out = R.pass_choice([blocker, dep], 0, 3, gv, 0, lambda n: False, refuse=lambda n: n == 2895)   # blocker refused (PR waits for the merge-OK)
    assert [c["number"] for c, _ in out] == [], out

def test_due_future_no_make_ready():   # #4506: an issue that only waits for its Due time is not re-readied
    def mk(body):
        i = issue(4204, "P2", "needs-orchestrator", body=body); i["touched_min_ago"] = 10**6
        sn = snap(i); sn["orchestrator"] = "idle"; sn["orchestrator_idle_min"] = 10**6
        return [a for a in ob.rules(sn) if a[0] == "make_ready"]
    assert not mk("Due: 2099-01-01 08:00\n## Acceptance\n- x")
    assert mk("Due: 2000-01-01 08:00\n## Acceptance\n- x")      # passed: as today
    assert mk("## Acceptance\n- x")                              # no Due line: as today

def test_health_regression_done_no_restart():   # #4900: a 'Health regression:' issue answered DONE with a finding and no PR is not re-readied
    def mk(title, comments):
        i = issue(2524, "P2", "needs-orchestrator"); i["touched_min_ago"] = 10**6; i["title"] = title
        i["last_result"] = ob.last_result(comments)
        sn = snap(i); sn["orchestrator"] = "idle"; sn["orchestrator_idle_min"] = 10**6
        return [a for a in ob.rules(sn) if a[0] == "make_ready"]
    done = [{"body": "work log"}, {"body": "SKILLS-USED: x\nRESULT: DONE expected: the metric rose because of the new missions\nTOKENS: input=1"}]
    assert not mk("Health regression: build minutes up", done)
    assert mk("Health regression: build minutes up", done + [{"body": "Reopened: still high"}, {"body": "RESULT: STUCK no access"}])   # last RESULT is STUCK: as today
    assert mk("Health regression: build minutes up", [{"body": "RESULT: DONE"}])     # bare DONE, no finding: as today
    assert mk("Other task", done)                                                    # not a health regression: as today
    assert mk("Health regression: build minutes up", [])                             # no RESULT yet: as today

def acts_from_snapshot(body, *others):   # #5454: the real read path: gh issue list -> snapshot() -> rules()
    listed = [{"number": n, "title": f"t{n}", "labels": [{"name": l} for l in labels], "body": b, "createdAt": "2000-01-01T00:00:00Z",
               "updatedAt": "2000-01-01T00:00:00Z", "comments": []}
              for n, labels, b in [(5280, ["P2", "needs-orchestrator"], body), *others]]
    o = (R.gh, R.hc)
    R.gh = lambda *a, **k: (0, json.dumps(listed if a[:2] == ("issue", "list") else []))
    R.hc = lambda *a, **k: (0, json.dumps({"terminals": [{"name": "orchestrator", "status": "idle", "state": "live"}]}))
    try: sn = ob.snapshot(time.time(), {"orch_idle_since": 1})
    finally: R.gh, R.hc = o
    return [a for a in ob.rules(sn) if a[0] == "make_ready" and a[1] == 5280]

LONG = "## Acceptance\n" + "- x\n" * 500   # pushes what follows past character 1500

def test_late_future_due_no_make_ready():   # #5454
    assert not acts_from_snapshot(LONG + "Due: 2099-01-01 08:00\n")

def test_late_open_blocker_no_make_ready():   # #5454
    assert not acts_from_snapshot(LONG + "Blocked by: #2895\n", (2895, ["P2"], "## Acceptance\n- x"))
    assert acts_from_snapshot(LONG + "Blocked by: #2895\n")   # the blocker is closed: as today

def test_late_passed_due_as_early_one():   # #5454
    assert acts_from_snapshot("Due: 2000-01-01 08:00\n" + LONG)
    assert acts_from_snapshot(LONG + "Due: 2000-01-01 08:00\n")

if __name__ == "__main__":
    for k, v in list(globals().items()):
        if k.startswith("test_"): v(); print("ok", k)
