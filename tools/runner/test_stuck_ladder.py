"""#5068 area (f): the stuck table with its remediation ladder (stuck_ladder.py). Pure: only stuck_ladder is imported, state in a temp folder, every action and alarm is a fake.
A fake backlog holds ONE stuck item per rule. For each rule: before its limit nothing happens; at the limit action 1; only after the gap (min(limit, retry_min)) action 2; then exactly ONE
alarm (the card reminder never alarms); a resolved item is cleared (its alarm too) and can start again. Every SAFETY case gives no action, an unreadable source gives no claim.
The test FAILS WITH THE LIST of rules / cases that break.  Run: python3 tools/runner/test_stuck_ladder.py"""
import os, sys, tempfile, time, tomllib
os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")      # before any runner module could be imported
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import stuck_ladder as S

T0 = 1_800_000_000
RULES = S.rules_of({})
BAD = []
def check(name, cond, extra=""):
    if not cond: BAD.append(f"{name}{': ' + str(extra) if extra else ''}")

OK = {k: True for k in ("gh", "terms", "working", "cards", "roles", "labels", "tree", "asked")}
def base(**kw): return {"ok": dict(OK), "workers": [], "prs": [], "lanes": {}, "roots": [], "chains": [], "cards": [], "labels": {}, "roles": [], "tree": {}, **kw}
def worker(now, **kw): return {"issue": 5068, "tab": "owner-task-5068", "status": "idle", "idle_s": now - T0, "state": "running", "where": "local", "open_items": True, "labels": ["owner-worker"], **kw}

# one stuck item per rule, as a function of the pass time (an item with a known `since` keeps it; the others start at their first pass)
FAKE = {
    "idle": lambda now: base(workers=[worker(now)]),
    "stalled": lambda now: base(workers=[worker(now, status="working", idle_s=0, last_change=T0)]),
    "pr_green": lambda now: base(prs=[{"n": 5071, "kind": "green", "reason": "other", "since": T0, "labels": [], "issue": 5068, "head": "abc"}]),
    "pr_red": lambda now: base(prs=[{"n": 5072, "kind": "red", "since": T0, "labels": [], "issue": 5069, "head": "def"}]),
    "ready_free": lambda now: base(lanes={"allowed": 1, "working": 0, "ready": 2, "held": {"owner": [3600, 3913], "refused": [3382]}}),
    "held": lambda now: base(roots=[{"n": 4870, "blocks": [4871, 4872], "why": "blocked", "labels": ["blocked"], "bare": True}]),
    "chain": lambda now: base(chains=[{"root": 4666, "members": [4667, 4668], "startable": False, "labels": []}]),
    "card": lambda now: base(cards=[{"ref": "card-77", "key": "q77", "age_s": now - T0}]),
    "labels": lambda now: base(labels={"manual_no_card": [{"n": 4974, "since": T0}], "later_old": []}),
    "tree": lambda now: base(tree={"faults": {"no-state": [{"n": 5076, "labels": ["pack"], "title": "a task"}]}}),
    "question": lambda now: base(roles=[{"name": "orchestrator", "status": "idle", "idle_s": now - T0, "tail": "Done with the plan.\napprove running tools/runner/foo.py now?"}]),
}
assert set(FAKE) == set(S.LIMIT) == set(S.LADDER) == set(S.SOURCES), "every rule needs a fake item"

def run(facts_of, rules=RULES, until=None, acts=None, step=60, state=None):
    """Passes every `step` s from T0; -> (log of (time, kind, key), resolved list, state file)."""
    runs = state or {}; ev, calls = [], []
    A = acts or {r: (lambda f, r=r: (True, f"did {r}")) for r in set(sum(S.LADDER.values(), ()))}
    t = T0
    while t <= (until or T0 + 4 * 86400 + 7200):
        r = S.tick(t, runs, facts_of(t), rules, {k: (lambda f, fn=fn, k=k: (calls.append((t, k, f["key"])) or fn(f))) for k, fn in A.items()}, lambda key, txt: ev.append((t, "alarm", key)), lambda key: ev.append((t, "resolved", key)),
                   lambda f, line: None, lambda f, text: ev.append((t, "told", f["key"])))
        t += step
    return [(a, "act", k) for a, k, _ in calls] + ev, runs

# 1. the schedule of every rung, per rule
for rule, make in FAKE.items():
    lim = S.limit_s(rule, RULES); gap = min(lim, RULES["retry_min"] * 60); n = len(S.LADDER[rule][:RULES["tries"]])
    end = T0 + lim + (n + 1) * gap + 7200
    evs, _ = run(make, until=end)
    acts = sorted(t for t, k, _ in evs if k == "act"); alarms = [t for t, k, _ in evs if k == "alarm"]
    check(f"{rule}: nothing before its limit ({lim / 60:g} min)", not [t for t in acts + alarms if t < T0 + lim], acts[:1])
    check(f"{rule}: action 1 at the limit", bool(acts) and T0 + lim <= acts[0] < T0 + lim + 120, acts[:1])
    if n > 1: check(f"{rule}: action 2 only after the gap", len(acts) == 2 and acts[1] - acts[0] >= gap and acts[1] - acts[0] < gap + 120, acts)
    check(f"{rule}: {n} action(s) at most", len(acts) == n, acts)
    if rule in S.NO_ALARM: check(f"{rule}: never an alarm of its own", not alarms, alarms)
    else: check(f"{rule}: exactly ONE alarm, after the last action", len(alarms) == 1 and alarms[0] >= acts[-1] + min(lim, gap), (alarms, acts[-1:]))

# 2. resolved = cleared (and the alarm too), and the same kind of item can start again with a fresh clock
for rule in ("held", "chain"):
    runs = {}; lim = S.limit_s(rule, RULES); gap = min(lim, RULES["retry_min"] * 60); ev, calls = [], []
    A = {r: (lambda f, r=r: (calls.append(f["key"]) or (True, "ok"))) for r in set(sum(S.LADDER.values(), ()))}
    alarm = lambda key, txt: ev.append("alarm"); res = lambda key: ev.append("resolved")
    t = T0
    while t < T0 + lim + 3 * gap + 600: S.tick(t, runs, FAKE[rule](t), RULES, A, alarm, res); t += 60
    check(f"{rule}: alarmed once before it is solved", ev == ["alarm"], ev)
    S.tick(t, runs, base(), RULES, A, alarm, res)
    check(f"{rule}: solved -> alarm cleared", ev == ["alarm", "resolved"], ev); check(f"{rule}: solved -> forgotten", not S._load(runs)["items"])
    n0, t1 = len(calls), t + 60
    S.tick(t1, runs, FAKE[rule](t1), RULES, A, alarm, res); check(f"{rule}: back again = a fresh clock, no action at once", len(calls) == n0, calls[n0:])
    S.tick(t1 + lim, runs, FAKE[rule](t1 + lim), RULES, A, alarm, res); check(f"{rule}: back again = acts again at its limit", len(calls) == n0 + 1, calls[n0:])

# 2b. a worker that goes on for a moment after each nudge and stops again: its tries are kept (nudge, restart, then ONE alarm), never an endless row of nudges; after 2 quiet hours it starts fresh
def onoff(now):
    m = int(now - T0) // 60 % 15                       # 12 min idle, 3 min at work, again and again
    return base(workers=[worker(now, idle_s=m * 60)] if m < 12 else [worker(now, status="working", idle_s=0, last_change=now)])
evs, st_ = run(onoff, until=T0 + 100 * 60)
check("idle, on and off: two actions, then ONE alarm", [k for _, k, _ in sorted(evs)][:3] == ["act", "act", "alarm"], sorted(evs)[:5])
runs = {}; got = []; A = {r: (lambda f, r=r: (got.append(r) or (True, "ok"))) for r in ("continue", "restart")}
S.tick(T0 + 700, runs, base(workers=[worker(T0 + 700)]), RULES, A, lambda k, x: got.append("alarm"))
S.tick(T0 + 760, runs, base(), RULES, A, lambda k, x: None); check("idle: the try is kept", S._load(runs)["items"]["idle:owner-task-5068"]["tries"] == 1)
S.tick(T0 + 760 + S.IDLE_KEEP_S, runs, base(), RULES, A, lambda k, x: None); check("idle: forgotten after 2 h of work", not S._load(runs)["items"] and got == ["continue"], got)

# 2c. a rule that is off (a negative number) is off for a permission dialog too, and the pass does not fail
off = {**RULES, "question_min": -1}; got = []
S.tick(T0, {}, base(roles=[{"name": "orchestrator", "status": "idle", "idle_s": 9000, "tail": "Do you want to proceed?\n 1. Yes\n 2. No"}]), off, {}, lambda k, x: got.append(k)); check("question rule off", not got, got)

# 2e. a worker tab at a permission dialog (status blocked), 45 min and more without a change: reported at once, NOTHING is sent to it, and the alarm clears when the dialog is gone
got, ev, runs = [], [], {}; A = {r: (lambda f, r=r: (got.append(r) or (True, "ok"))) for r in set(sum(S.LADDER.values(), ()))}
dlg = lambda now: base(workers=[worker(now, status="blocked", idle_s=0, last_change=T0 - 9000)])
for t in range(T0, T0 + 3 * 3600, 60): S.tick(t, runs, dlg(t), RULES, A, lambda k, x: ev.append(x), lambda k: ev.append("resolved"))
check("worker at a permission dialog: no action, ONE alarm", not got and len(ev) == 1 and "dialog" in ev[0], (got, ev))
S.tick(T0 + 3 * 3600, runs, base(workers=[worker(T0 + 3 * 3600, status="working", idle_s=0, last_change=T0 + 3 * 3600)]), RULES, A, lambda k, x: ev.append(x), lambda k: ev.append("resolved"))
check("the dialog is answered: its alarm clears", ev[1:] == ["resolved"] and not got, (got, ev))

# 2f. a hold with a written reason and a chain get ONE line, not two; tries = 0 means no automatic action, only the alarm
for rule, make in (("held", lambda now: base(roots=[{"n": 4870, "blocks": [4871], "why": "Hold: a reason", "labels": ["blocked"]}])), ("chain", FAKE["chain"])):
    calls = [k for _, k, _ in run(make, until=T0 + S.limit_s(rule, RULES) + 4 * 3600)[0]]
    check(f"{rule} with no safe repair: one line, then ONE alarm", calls == ["act", "alarm"], calls)
kinds = [k for _, k, _ in run(FAKE["stalled"], rules={**RULES, "tries": 0}, until=T0 + 6 * 3600)[0]]; check("tries = 0: no action, one alarm", kinds == ["alarm"], kinds)

# 2d. the root of a chain is its deepest leaf (10 waits for 11 and 12, 12 waits for 13: 13), not the lowest number
one = lambda n, *b: (n, {"number": n, "title": "t", "labels": [], "body": "".join(f"Blocked by: #{x}\n" for x in b)})
C = S._chains(dict([one(9, 10), one(10, 11, 12), one(11), one(12, 13), one(13)]), set())
check("chain: the deepest root", [c["root"] for c in C] == [13], C)
busy = dict([one(9, 10), one(10, 13), one(13)]); busy[13]["labels"] = [{"name": "in-progress"}]
check("chain: a root that is being worked on is not stuck", S._chains(busy, set())[0]["startable"] is True, S._chains(busy, set()))
check("chain: a root nobody works on and no lane may pick is stuck", S._chains({**busy, 13: one(13)[1]}, set())[0]["startable"] is False)

# 3. SAFETY: labelled / future-plan items get ONE line, never an action or an alarm
def hit(facts, rules=RULES, until=None):
    calls, ev, told, t, runs = [], [], [], T0, {}
    A = {r: (lambda f, r=r: (calls.append(r) or (True, "x"))) for r in set(sum(S.LADDER.values(), ()))}
    while t < (until or T0 + 2 * 86400 + 7200):
        S.tick(t, runs, facts(t) if callable(facts) else facts, rules, A, lambda k, x: ev.append(k), lambda k: None, lambda f, l: None, lambda f, x: told.append(f["key"])); t += 1200
    return calls, ev, told
for lab in ("no-automerge", "owner-merge", "keep-owner", "hold-owner-design"):
    for rule, make in (("pr_green", lambda now, lab=lab: base(prs=[{"n": 5071, "kind": "green", "reason": "other", "since": T0, "labels": [lab], "head": "a"}])),
                       ("pr_red", lambda now, lab=lab: base(prs=[{"n": 5072, "kind": "red", "since": T0, "labels": [lab], "head": "b"}])),
                       ("held", lambda now, lab=lab: base(roots=[{"n": 4870, "blocks": [1], "why": "manual", "labels": [lab]}])),
                       ("idle", lambda now, lab=lab: base(workers=[worker(now, labels=["owner-worker", lab])]))):
        calls, ev, told = hit(make)
        check(f"safety {lab} on {rule}: no action, no alarm, one line", not calls and not ev and len(told) == 1, (calls, ev, told))
for n in (797, 1035, 1332, 796):
    calls, ev, told = hit(lambda now, n=n: base(roots=[{"n": n, "blocks": [1], "why": "later", "labels": []}]))
    check(f"safety #{n} (future plan / cutover): no action, no alarm, one line", not calls and not ev and len(told) == 1, (calls, ev, told))
calls, ev, told = hit(lambda now: base(prs=[{"n": 5073, "kind": "green", "reason": "other", "since": T0, "labels": [], "owner_no": True, "head": "c"}]))
check("safety: owner said 'not now' -> nothing: no action, no alarm, no pr_green line (#3952)", not calls and not ev and not told, (calls, ev, told))
calls, ev, told = hit(lambda now: base(lanes={"allowed": 1, "working": 0, "ready": 2, "waiting": "budget zero"}))
check("waiting (budget zero / week used up / token ceiling) is not stuck", not calls and not ev and not told, (calls, ev, told))
calls, ev, told = hit(lambda now: {**FAKE["idle"](now), "frozen": True})
check("frozen: nothing", not calls and not ev, (calls, ev))
calls, ev, told = hit(lambda now: base(workers=[worker(now, asked=True)]))
check("an open owner question = waiting for the owner, not idle", not calls and not ev, (calls, ev))
calls, ev, told = hit(lambda now: base(workers=[worker(now, pr=True)]))
check("a worker with its own PR is not an idle worker", not calls and not ev, (calls, ev))
calls, ev, told = hit(lambda now: base(workers=[worker(now, open_items=False)]))
check("an idle worker with nothing open is finished, not stuck", not calls and not ev, (calls, ev))
calls, ev, told = hit(lambda now: base(prs=[{"n": 5071, "kind": "green", "reason": "owner card", "since": T0, "labels": [], "head": "a"}]))
check("a green PR that waits for the owner card is the owner's, not stuck", not calls and not ev, (calls, ev))
own = lambda **k: lambda now: base(prs=[{"n": 5071, "kind": "green", "reason": "owner card", "since": T0, "labels": ["owner-merge"], "head": "a", **k}])
calls, ev, told = hit(own(card=True)); check("an owner card is open for this head: his, nothing at all", not calls and not ev and not told, (calls, ev, told))
calls, ev, told = hit(own()); check("the cards could not be read: no claim", not calls and not ev and not told, (calls, ev, told))
calls, ev, told = hit(own(card=False)); check("only the owner may merge it and NO card is open (never asked, or his yes was refused): no action, ONE alarm", not calls and len(ev) == 1 and not told, (calls, ev, told))
calls, ev, told = hit(own(card=False), until=T0 + 7000); check("the same, before 2 h: nothing", not calls and not ev and not told, (calls, ev, told))
calls, ev, told = hit(own(card=False, approved=True)); check("no card, but the merge approver approved this head: the merge gate is tried, then ONE alarm", len(calls) == 2 and len(ev) == 1, (calls, ev, told))
calls, ev, told = hit(own(card=False, owner_no=True)); check("the owner said 'not now' for this head: no line, no alarm (#3952)", not calls and not ev and not told, (calls, ev, told))
calls, ev, told = hit(own(card=False, labels=["owner-merge", "keep-owner"])); check("keep-owner still guards it", not calls and not ev and len(told) == 1, (calls, ev, told))
calls, ev, told = hit(lambda now: base(prs=[{"n": 5072, "kind": "red", "since": T0, "labels": [], "fix_busy": True, "head": "b"}]))
check("a red PR with a fix run going is not stuck", not calls and not ev, (calls, ev))

calls, ev, told = hit(lambda now: base(roots=[{"n": 3600, "blocks": [5044], "why": "picker: owner", "labels": []}]))
check("a root held for the owner merge-OK (its card exists) is the owner's, not stuck", not calls and not ev and not told, (calls, ev))

# 4. an unreadable source gives no claim, no action, and does not 'resolve' what it cannot see
for rule, make in FAKE.items():
    for src in S.SOURCES[rule]:
        calls, ev, told = hit(lambda now, make=make, src=src: {**make(now), "ok": {**OK, src: False}})
        check(f"unreadable {src}: no claim for {rule}", not calls and not ev and not told, (calls, ev))
runs = {}; res = []
for t in range(T0, T0 + 5000, 300): S.tick(t, runs, FAKE["pr_red"](t), RULES, {"fix_round": lambda f: (True, "x")}, lambda k, x: None, lambda k: res.append(k))
S.tick(T0 + 6000, runs, base(ok={**OK, "gh": False}), RULES, {}, lambda k, x: None, lambda k: res.append(k))
check("unreadable GitHub does not resolve a known item", not res and S._load(runs)["items"], res)

# 5. one switch: act = false records only, at most max_actions per pass, a failing or missing action still counts as a try
calls, ev, told = hit(FAKE["pr_red"], {**RULES, "act": False}, T0 + 2 * 86400)
check("act = false: no action, no alarm", not calls and not ev, (calls, ev))
runs = {}; n = []; many = lambda now: base(prs=[{"n": 6000 + i, "kind": "red", "since": T0, "labels": [], "head": str(i)} for i in range(5)])
r = S.tick(T0 + 4000, runs, many(0), RULES, {"fix_round": lambda f: (n.append(f["key"]) or (True, "x"))}, lambda k, x: None)
check("at most max_actions (2) actions per pass", len(n) == 2 and len(r["actions"]) == 2, n)
S.tick(T0 + 4060, runs, many(0), RULES, {"fix_round": lambda f: (n.append(f["key"]) or (True, "x"))}, lambda k, x: None)
check("the rest follows on the next pass, nobody twice", len(n) == 4 and len(set(n)) == 4, n)
runs = {}; n = []; many9 = lambda now: base(prs=[{"n": 6100 + i, "kind": "red", "since": T0, "labels": [], "head": str(i)} for i in range(9)])
S.tick(T0 + 4000, runs, many9(0), RULES, {"fix_round": lambda f: (n.append(f["key"]) or (True, "x"))}, lambda k, x: None)
S.tick(T0 + 4000 + 3 * 60, runs, many9(0), RULES, {"fix_round": lambda f: (n.append(f["key"]) or (True, "x"))}, lambda k, x: None)
check("a pass 3 min after the last may do 3 x max_actions (a slow PC does not starve the newest item)", len(n) == 2 + 6 and len(set(n)) == 8, n)
check("the cap grows with the gap, at most 15 minutes' worth", S.pass_cap(RULES, 10000, 10000 - 3600) == 15 * RULES.get("max_actions", 2) and S.pass_cap(RULES, 100, None) == RULES.get("max_actions", 2) and S.pass_cap(RULES, 100, 90) == RULES.get("max_actions", 2), None)
# review of 5351: a pass stops at the step time limit (no try for the rest), saves after every action, and a frozen pass sets `at`
runs = {}; n = []; cut = {"on": False}
def act_cut(f):
    n.append(f["key"]); cut["on"] = len(n) >= 3; return (True, "x")
S.tick(T0 + 4000, runs, many9(0), RULES, {"fix_round": act_cut}, lambda k, x: None)
S.tick(T0 + 4000 + 10 * 60, runs, many9(0), RULES, {"fix_round": act_cut}, lambda k, x: None, stop=lambda: cut["on"])
untouched = [k for k, v in S._load(runs)["items"].items() if not v["tries"]]
check("5351: the pass ends when the step is abandoned; the rest has no try spent", len(n) == 3 and len(untouched) == 6, (n, untouched))
S.tick(T0 + 4000 + 11 * 60, runs, many9(0), RULES, {"fix_round": act_cut}, lambda k, x: None, budget_s=-1)
check("5351: past budget_s nothing more starts", len(n) == 3, n)
runs = {}; n = []; cut2 = {"on": False}
def act_skip(f):
    n.append(f["key"]); cut2["on"] = True; return (False, "skipped: this watchdog step was abandoned (#3669)")
S.tick(T0 + 4000, runs, many9(0), RULES, {"fix_round": act_skip}, lambda k, x: None, stop=lambda: cut2["on"])
check("5351 round 2: the action running when the step was cut is no try (its commands were skipped)", len(n) == 1 and not any(v["tries"] for v in S._load(runs)["items"].values()), (n, S._load(runs)))
# review of 5351 round 3: an action cut on every pass: the other items go first, and from the second cut in a row it counts as a try, so it still ends in the ONE alarm
runs = {}; seen3, al3, flag3 = [], [], {"on": False}
two = lambda now: base(prs=[{"n": 6200, "kind": "red", "since": T0, "labels": [], "head": "a"}, {"n": 6201, "kind": "red", "since": T0 + 1, "labels": [], "head": "b"}])
def act3(f):
    seen3.append(f["key"])
    if f["key"].endswith("6200"): flag3["on"] = True; return (False, "skipped")
    return (True, "x")
for k3 in range(12):
    flag3["on"] = False; S.tick(T0 + 4000 + k3 * 3600, runs, two(0), RULES, {"fix_round": act3}, lambda k, x: al3.append(k), stop=lambda: flag3["on"])
check("5351 round 3: after a cut the other item goes first", seen3[:2] == ["pr_red:PR 6200", "pr_red:PR 6201"], seen3[:4])
check("5351 round 3: an action cut on every pass still ends in ONE alarm", al3.count("pr_red:PR 6200") == 1, (al3, S._load(runs)["items"].get("pr_red:PR 6200")))
runs = {}; n = []
def act_die(f):
    n.append(f["key"])
    if len(n) == 3: raise SystemExit("loop restarted")
    return (True, "x")
try: S.tick(T0 + 4000, runs, many9(0), {**RULES, "max_actions": 9}, {"fix_round": act_die}, lambda k, x: None)
except SystemExit: pass
check("5351: the state is saved after each action (a pass cut at action 3 keeps the first 2)", sum(1 for v in S._load(runs)["items"].values() if v["tries"]) == 2, S._load(runs))
runs = {"at": T0 - 3600, "items": {}}; S.tick(T0, runs, {"frozen": True}, RULES, {}, lambda k, x: None)
check("5351: a frozen pass sets at", S._load(runs).get("at") == T0, runs)
ev = []; runs = {}
for t in range(T0, T0 + 4 * 3600, 60): S.tick(t, runs, FAKE["pr_red"](t), RULES, {"fix_round": lambda f: (_ for _ in ()).throw(OSError("gh down"))}, lambda k, x: ev.append(x))
check("a raising action is a failed try and ends in ONE alarm", len(ev) == 1 and "failed" in ev[0] and "gh down" in ev[0], ev)

# 6. the alarm names the item, the reason, the time stuck and the next action
evs = []; runs = {}
for t in range(T0, T0 + 4 * 86400, 600): S.tick(t, runs, FAKE["held"](t), RULES, {"unpark": lambda f: (True, "asked"), "line": lambda f: (True, "told")}, lambda k, x: evs.append(x))
txt = evs[0] if evs else ""
check("the alarm text: item, reason, time stuck, next action", all(x in txt for x in ("Who acts: the orchestrator", "#4870", "held (blocked)", "stuck", "Next:", "owner card")), txt)
check("a held root needs its 24 h before the first action", S.limit_s("held", RULES) == 86400.0)

# 7. role tab questions
q_on = "Reset done? I can continue after that.\napprove running starts.py reset 4870?"
q_off = "The next step needs a rewrite of the board.\nshall I run python3 tools/runner/board.py rebuild now?"
q_hard = "May I force push the branch and delete the old one?"
dialog = "Bash command\n  rm tmp.txt\nDo you want to proceed?\n❯ 1. Yes\n  2. Yes, and don't ask again\n  3. No\nEsc to cancel"
done = "All 12 checks green. The work is merged.\nRESULT: DONE"
check("ask_of: a plain question", S.ask_of(q_on)[0] == "question", S.ask_of(q_on))
check("ask_of: a harness dialog", S.ask_of(dialog)[0] == "dialog", S.ask_of(dialog))
check("ask_of: a finished tab asks nothing", S.ask_of(done)[0] == "", S.ask_of(done))
check("no action can be approved by configuration", "allow" not in S.rules_of({"allow": ["starts.py reset <n>"]}) and not hasattr(S, "allowed_action"))
real = tomllib.loads((Path(__file__).resolve().parent / "config.toml").read_text(encoding="utf-8")).get("stuck") or {}
check("config.toml has the [stuck] table with every key", set(real) == set(S.DEFAULTS), sorted(set(S.DEFAULTS) ^ set(real)))
check("config.toml numbers equal the defaults the table documents", all(real.get(k) == v for k, v in S.DEFAULTS.items()), [k for k, v in S.DEFAULTS.items() if real.get(k) != v])
def roles(tail, status="idle", idle=700): return lambda now: base(roles=[{"name": "orchestrator", "status": status, "idle_s": idle + (now - T0), "tail": tail, "addr": "t1"}])
def seen(tail, **kw):
    sent, ev, runs, t = [], [], {}, T0
    while t < T0 + 3 * 3600:
        S.tick(t, runs, roles(tail, **kw)(t), RULES, {"reply": lambda f: (sent.append(S.reply_text(f)) or (True, "sent"))}, lambda k, x: ev.append(x)); t += 60
    return sent, ev
sent, ev = seen(q_on)
check("a question that asks for a cap reset: ONE message that approves nothing and names no way to do it, then ONE alarm", len(sent) == 1 and "Nothing in your question was approved" in sent[0] and "msg.py" in sent[0] and "reset" not in sent[0] and "Do it" not in sent[0] and len(ev) == 1, (sent, ev))
sent, ev = seen(q_off)
check("any other question: the same message, then ONE alarm", len(sent) == 1 and "never approves an action" in sent[0] and len(ev) == 1, (sent, ev))
sent, ev = seen(q_hard)
check("hard stop: no message, ONE alarm", not sent and len(ev) == 1, (sent, ev))
sent, ev = seen(dialog, status="blocked", idle=0)
check("harness dialog: never answered, reported at once (one alarm, no message)", not sent and len(ev) == 1, (sent, ev))
sent, ev = seen(done)
check("finished tab without a question: nothing", not sent and not ev, (sent, ev))
sent, ev = seen(q_on, status="working", idle=0)
check("a working role tab is not waiting", not sent and not ev, (sent, ev))
sent, ev = seen(q_on, idle=-3 * 3600)
check("a question younger than 10 min waits (nothing in the first 10 min)", not sent and not ev, (sent, ev))

# 8. two alarms for one fault never: the same item gets one key
check("one key per item", len({c["key"] for c in S.candidates(FAKE["held"](T0), RULES, T0)}) == 1)

# 9. the facts builder: raw sources -> the facts the rules read (the same fake backlog, through the real blocker_hygiene rules)
def iss(n, labels=(), body="", title="t"): return {"number": n, "labels": [{"name": x} for x in labels], "body": body, "title": title, "state": "OPEN"}
GH = {"open": [iss(4870, ["manual"], "Hold: owner step"), iss(4871, ["ready-for-agent"], "Blocked by #4870"), iss(4872, ["ready-for-agent"], "Blocked by #4870"),
               iss(4667, ["ready-for-agent"], "Blocked by #4666"), iss(4666, ["ready-for-agent"], "Blocked by #4665"), iss(4665, ["needs-triage"], "x"), iss(4900, ["blocked"], "no reason")],
      "open_complete": True, "prs": [{"headRefName": "lane/5068", "createdAt": "2026-12-21T16:00:00Z", "commits": [{"committedDate": "2026-12-21T16:30:00Z"}]}], "lanes": {}}
WK = {"at": T0, "n": 0, "ready": 1, "ready_nums": [4871], "held": {"refused": [4870]}}
src = {"gh": GH, "working": WK, "terms": [{"name": "owner-task-5068", "state": "live", "status": "working", "idle_s": 0}], "allowed": 1,
       "workers": [{"issue": 5068, "state": "running", "where": "local", "pr": None}], "progress": lambda n: ("## Next\n- [ ] x\n", 1_000_000), "asked": set(), "cards": [], "roles": [], "labels": {}}
F = S.build_facts(src, T0 + 10)
check("facts: the held root and what it holds", [r["n"] for r in F["roots"]] == [4870] and F["roots"][0]["blocks"] == [4871, 4872], F["roots"])
check("facts: the chain and its root", len(F["chains"]) == 1 and F["chains"][0]["root"] == 4665 and not F["chains"][0]["startable"], F["chains"])
check("facts: a bare `blocked` label is bare, a manual one with a reason is not", S.build_facts({**src, "gh": {**GH, "open": GH["open"] + [iss(4901, ["blocked"], "x"), iss(4902, ["ready-for-agent"], "Blocked by #4901")]}}, T0 + 10)["roots"][-1].get("bare") is True)
check("facts: the lanes line", F["lanes"]["allowed"] == 1 and F["lanes"]["working"] == 0 and F["lanes"]["ready"] == 1, F["lanes"])
check("facts: the worker: last change = newest of progress file / PR commit", F["workers"][0]["last_change"] > 1_700_000_000 and F["workers"][0]["open_items"] and F["workers"][0]["status"] == "working", F["workers"])
F2 = S.build_facts({**src, "gh": {**GH, "prs": [], "lanes": {"lane/5068": "2026-12-21T10:00:00Z", "lane/5068-stuck": "2026-12-21T19:00:00Z", "lane/50689": "2026-12-21T23:00:00Z"}}}, T0)
check("facts: a job's other branches count as its work, another issue's do not", F2["workers"][0]["last_change"] == S._iso("2026-12-21T19:00:00Z"), F2["workers"])
kept = S.build_facts({**src, "gh": {**GH, "open": GH["open"] + [iss(5068, ["owner-worker", "keep-owner"])]}}, T0)["workers"][0]
check("facts: a worker carries its issue's real labels (keep-owner guards it)", "keep-owner" in kept["labels"] and S.guard_of(kept["labels"], 5068), kept)
hold = S.build_facts({**src, "gh": {**GH, "open": GH["open"] + [iss(4901, ["blocked", "needs-orchestrator"], "x"), iss(4902, ["ready-for-agent"], "Blocked by #4901")]}}, T0 + 10)["roots"][-1]
check("facts: blocked + needs-orchestrator is the orchestrator's hold, never a bare label", hold["n"] == 4901 and not hold["bare"], hold)
import stall_alarm as SA      # the reason as the live code gives it: from the label alone, with or without a card
real_p = {"number": 5071, "labels": [{"name": "owner-merge"}], "state": "OPEN", "files": []}
calls, ev, told = hit(own(card=False, reason=SA.reason(real_p, []))); check("the live reason of an owner-merge PR with no card still ends in ONE alarm", SA.reason(real_p, []) == "owner card" and not calls and len(ev) == 1, (SA.reason(real_p, []), calls, ev))
check("facts: owner questions unreadable = no idle and no stalled claim", not S.readable(S.build_facts({**src, "asked": None}, T0)) & {"idle", "stalled"} and "idle" in S.readable(F))
check("facts: a stale working.json is not read (no lane claim)", not S.build_facts({**src, "working": {**WK, "at": T0 - 1000}}, T0 + 10)["ok"]["working"])
check("facts: an unreadable cache reads nothing", not any(S.build_facts({**src, "gh": None}, T0)["ok"][k] for k in ("gh", "working")) and not S.readable(S.build_facts({**src, "terms": None}, T0)) & {"idle", "stalled"})
check("facts: the findings of the built facts reach the table", {c["rule"] for c in S.candidates(F, RULES, T0 + 10)} >= {"held", "chain"}, S.candidates(F, RULES, T0 + 10))

# 10. #5068 follow-up: a PR the merge approver approved is no longer hidden by the owner-merge guard; the alarm names the gate; a refused review is the red-PR rule
def prow(**kw): return base(prs=[{"n": 4627, "kind": "green", "reason": "other", "since": T0, "labels": ["owner-merge"], "head": "ac38", **kw}])
calls, ev, told = hit(prow())
check("owner-merge, not approved: still a line only (the owner's)", not calls and not ev and len(told) == 1, (calls, ev, told))
calls, ev, told = hit(prow(approved=True, gate="the owner gate of #3913 is CLOSED"))
check("owner-merge but the approver approved this head: the ladder acts (the merge guard still decides) and ends in ONE alarm naming the gate", len(calls) == 2 and len(ev) == 1 and not told, (calls, ev))
evs = []; runs = {}
for t in range(T0, T0 + 6 * 3600, 60): S.tick(t, runs, prow(approved=True, gate="the owner gate of #3913 is CLOSED"), RULES, {"merge_gate": lambda f: (False, "REFUSED: the owner gate of #3913 is CLOSED")}, lambda k, x: evs.append(x))
check("the green-PR alarm names the gate and the approval", len(evs) == 1 and "gate: the owner gate of #3913 is CLOSED" in evs[0] and "approved this head" in evs[0] and "REFUSED" in evs[0], evs)
calls, ev, told = hit(prow(approved=True, labels=["owner-merge", "keep-owner"]))
check("keep-owner still guards an approved head", not calls and not ev and len(told) == 1, (calls, ev, told))
rf = lambda now: base(prs=[{"n": 5071, "kind": "refused", "since": None, "labels": [], "issue": 5068, "head": "abc"}])
evs2, _ = run(rf, until=T0 + 3 * 3600)
acts2 = sorted(t for t, k, _ in evs2 if k == "act"); al2 = [t for t, k, _ in evs2 if k == "alarm"]
check("a refused review start is the red-PR rule: action at 1 h, second 1 h later, ONE alarm", len(acts2) == 2 and len(al2) == 1 and T0 + 3600 <= acts2[0] < T0 + 3720, (acts2, al2))
# the real shape: the action clears the mark, so the item is GONE after it, and the review is refused again 50 min later: still two tries, then ONE alarm; a new head starts fresh
def comes_back(head_at=lambda t: "abc"):
    runs, st, acts3, al3 = {}, {"until": 0}, [], []
    def fix(f): acts3.append((t, f["item"])); st["until"] = t + 3000; return True, "cleared its review-gap mark"
    for t in range(T0, T0 + 6 * 3600, 60):
        facts = base(prs=[{"n": 5071, "kind": "refused", "since": None, "labels": [], "issue": 5068, "head": head_at(t)}] if t >= st["until"] else [])
        S.tick(t, runs, facts, RULES, {"fix_round": fix}, lambda k, x: al3.append(k))
    return acts3, al3
a3, l3 = comes_back(); check("a refused review whose mark comes back: two tries, then ONE alarm", len(a3) == 2 and len(l3) == 1, (a3, l3))
a3, l3 = comes_back(lambda t: "abc" if t < T0 + 2 * 3600 else "new"); check("a new head starts with fresh tries", len([x for x in a3 if x[1].endswith("new")]) == 2 and len(l3) <= 1, (a3, l3))
check("a refused review names its reason", "review start was refused" in S.findings(rf(T0), RULES, T0 + 3700, {"pr_red:PR 5071 review of abc": T0})[0]["why"])

# 11. review of 5082 (head 9f2893b), its notes
# many `manual` issues with no card: ONE item that lists them (one line, then at most ONE alarm), a guarded one keeps its own item (its one line, never an alarm)
labs = lambda now: base(labels={"manual_no_card": [{"n": 4974 + i, "since": T0} for i in range(5)] + [{"n": 4999, "since": T0, "labels": ["keep-owner"]}], "later_old": []})
items = S.candidates(labs(T0), RULES, T0)
check("labels: one item for the five, the guarded one apart", sorted(i["item"] for i in items) == ["#4999", "manual_no_card"] and "5 issue(s)" in [i for i in items if i["item"] == "manual_no_card"][0]["why"], items)
calls, ev, told = hit(labs); check("labels: ONE line and at most ONE alarm for the five", calls.count("line") == 1 and len(ev) <= 1, (calls, ev))
# a `blocked` issue whose older comments are not in the cache may have a written Hold: never treated as bare
cut = iss(4901, ["blocked"], "x") | {"comments_cut": True}
check("facts: cut comments = maybe a reason: not bare", S.build_facts({**src, "gh": {**GH, "open": GH["open"] + [cut, iss(4902, ["ready-for-agent"], "Blocked by #4901")]}}, T0 + 10)["roots"][-1].get("bare") is False)
# a worker whose open PR is only on a part branch (lane/<n>-part, "Part of #n") has a PR: never told to go on while it waits for the gate
part = S.build_facts({**src, "gh": {**GH, "prs": [{"headRefName": "lane/5068-part", "createdAt": "2026-12-21T16:00:00Z", "commits": []}]}}, T0)["workers"][0]
check("facts: a part-branch PR counts as the worker's PR", part["pr"] is True, part)
check("facts: no PR of its own = no PR", S.build_facts({**src, "gh": {**GH, "prs": [{"headRefName": "lane/50689", "createdAt": "2026-12-21T16:00:00Z", "commits": []}]}}, T0)["workers"][0]["pr"] is False)
# the gate text belongs to the head it was written for
import stuck_wire as SW
why = {"pr-7": {"text": "the owner gate is CLOSED", "at": 1000.0}, "pr-8": "old plain text"}
check("gate text written after the head: shown", SW.gate_text(why, 7, 900) == "the owner gate is CLOSED")
check("gate text of an older head: not shown", SW.gate_text(why, 7, 1100) == "" and SW.gate_text(why, 8, 0) == "" and SW.gate_text({}, 9, 0) == "")

# 12. review of 5093: the labels list item has a stable key; an issue that JOINS after the alarm starts its tries again (a line, then ONE more alarm); one that leaves changes nothing
def joins(extra_at, leave_at=None):
    acts4, al4, res4 = [], [], []
    def facts(t):
        ns = [4974, 4975] + ([4976] if t >= extra_at else [])
        if leave_at and t >= leave_at: ns = [4974]
        return base(labels={"manual_no_card": [{"n": n, "since": T0} for n in ns], "later_old": []})
    st = {}
    for t in range(T0, T0 + 4 * 86400, 600):
        S.tick(t, st, facts(t), RULES, {r: (lambda f, t=t: (acts4.append((t, f["key"])) or (True, "x"))) for r in set(sum(S.LADDER.values(), ()))}, lambda k, x: al4.append((t, k)), lambda k: res4.append((t, k)))
    return acts4, al4, res4
a4, l4, r4 = joins(T0 + 2 * 86400)
check("labels list: a later issue gets a line and ONE more alarm, the old alarm is cleared first", len(l4) == 2 and len(r4) == 1 and l4[0][1] == l4[1][1] == "labels:manual_no_card" and any(t >= T0 + 2 * 86400 for t, _ in a4), (a4, l4, r4))
a4, l4, r4 = joins(T0 + 9 * 86400, leave_at=T0 + 2 * 86400)
check("labels list: an issue that leaves changes nothing (no new line, no new alarm)", len(l4) == 1 and not r4 and not [t for t, _ in a4 if t >= T0 + 2 * 86400], (a4, l4, r4))

# 13. review of 5332: an action that says "wait" (every issue waits for its next repair) is no try and no line; the ladder asks again after the gap
tf = lambda now: base(tree={"faults": {"no-state": [{"n": 5301}]}})
st5, res5, notes5 = {}, iter([(None, "just tried", "wait")] * 3 + [(True, "x")] * 9), []
for t in range(T0, T0 + 6 * 3600, 60):
    S.tick(t, st5, tf(t), RULES, {r: (lambda f: next(res5)) for r in set(sum(S.LADDER.values(), ()))}, lambda k, x: None, note=lambda f, l: notes5.append(l))
e5 = [v for k, v in st5["items"].items() if k.startswith("tree")]
check("a wait is no try and no line", e5 and all("just tried" not in l for l in notes5) and len(notes5) >= 1, (e5, notes5))

# 14. review of 5332: an issue that joins a tree class after its ladder is spent gets the repair, with no second alarm
calls6, al6 = [], []
def tf6(t): return base(tree={"faults": {"no-state": [{"n": 5401}] + ([{"n": 5402}] if t >= T0 + 2 * 86400 else [])}})
def fix6(f): calls6.append((t6, sorted(x["n"] for x in f.get("fix") or []))); return (True, "repaired", "progress") if any(x["n"] == 5402 for x in f.get("fix") or []) else (None, "no safe edit")
st6 = {}
for t6 in range(T0, T0 + 3 * 86400, 600):
    S.tick(t6, st6, tf6(t6), RULES, {**{r: (lambda f: (True, "x")) for r in set(sum(S.LADDER.values(), ()))}, "tree_fix": fix6}, lambda k, x: al6.append(k))
late = [c for c in calls6 if c[0] >= T0 + 2 * 86400]
check("tree: the joined issue gets tree_fix after the ladder was spent, still ONE alarm", late and late[0][1] == [5402] and len(al6) == 1, (calls6, al6))

# 15. #5195: a manual task held on purpose (a future Due line, or an open Blocked by line) is not stuck; without a hold, or with a past Due, it is
import label_rules as LR
held = [iss(5201, ["manual"], "Due: 2026-12-26 10:00"), iss(5202, ["manual"], "Split from #1. Blocked by: #5210\nBlocked by: #5210"), iss(5203, ["manual"]),
        iss(5204, ["manual"], "Due: 2026-12-19 12:00"), iss(5205, ["manual"], "Blocked by: #3915"), iss(5206, ["manual"], "Due: 2026-12-19 12:00\nBlocked by: #5210"), iss(5210, ["ready-for-agent"])]
NOW22 = time.mktime(time.strptime("2026-12-22 08:40", "%Y-%m-%d %H:%M"))
man = [{"n": f["n"], "since": None, "labels": ["manual"]} for f in LR.findings(held, set(), NOW22) if f["rule"] == LR.RULE_MANUAL]
flagged = sorted(n for c in S.candidates(base(labels={"manual_no_card": man, "later_old": []}), RULES, NOW22) if c["rule"] == "labels" for n in (c.get("issues") or [c.get("issue")]))      # review of 5082: the unguarded ones are ONE item listing them
check("#5195: a future Due or an open Blocked by is not flagged", not {5201, 5202, 5206} & set(flagged), flagged)
check("#5195: no hold, a past Due, or a closed blocker is still flagged", {5203, 5204, 5205} <= set(flagged), flagged)

# 16. #6546: an alarm nobody can act on (held on purpose, waiting for a free lane) stays quiet; a really stuck task still wakes; every wake names one command
def quiet_run(src_of):
    """src_of(pass time) -> build_facts source. -> (actions, alarm texts)."""
    calls, al, st = [], [], {}
    A = {r: (lambda f, r=r: (calls.append(r) or (True, "x"))) for r in set(sum(S.LADDER.values(), ()))}
    for t in range(T0, T0 + 2 * 86400, 1200): S.tick(t, st, S.build_facts(src_of(t), t), RULES, A, lambda k, x: al.append(x), tell=lambda f, x: al.append(x))
    return calls, al
def one_item(kind, labels, body="", n_working=0):
    pr = {"n": 6414, "kind": kind, "since": T0 - 7200, "labels": [], "issue": 6411, "head": "abc1234", "reason": "other"}
    def src_of(t):
        return {**src, "gh": {**GH, "open": [iss(6411, labels, body)], "prs": []}, "working": {**WK, "at": t, "n": n_working, "ready": 0, "ready_nums": [], "held": {}}, "workers": [], "prs_red": [pr]}
    return src_of
for name, labels, body in (("blocked with a Hold line", ["blocked"], "Hold: a supervised session"), ("a Waits for line", ["pack"], "Waits for: the owner's device"),
                           ("parked for good", ["blocked", "parked-final"], ""), ("a future Due", ["pack"], "Due: 2027-06-01 12:00")):
    for kind in ("red", "refused"):
        calls, al = quiet_run(one_item(kind, labels, body))
        check(f"#6546: held on purpose ({name}, {kind}): no action, no wake", not calls and not al, (calls, al))
calls, al = quiet_run(one_item("red", ["ready-for-agent"], n_working=1))
check("#6546: a queued fix round that waits for a free lane does not wake", not al, al)
for name, labels, body, working in (("queued but a lane is free", ["ready-for-agent"], "", 0), ("not queued, lanes full", ["pack"], "", 1), ("bare blocked, no reason", ["blocked"], "", 0), ("a past Due", ["pack"], "Due: 2026-01-01 12:00", 0)):
    calls, al = quiet_run(one_item("red", labels, body, working))
    check(f"#6546: really stuck ({name}) still wakes, once", calls and len(al) == 1, (calls, al))
    check(f"#6546: the wake names the one command ({name})", al and "Run: `python3 tools/runner/runner.py 6411 --cloud-fix= --pr=6414`" in al[0], al)
calls, al = quiet_run(one_item("refused", ["pack"]))
check("#6546: a refused review names the review command", al and "Run: `python3 tools/runner/runner.py 6411 --cloud-review --pr=6414`" in al[0], al)
def held_worker(labels, body): return lambda t: {**src, "gh": {**GH, "open": [iss(6019, labels, body)], "prs": [], "lanes": {}}, "working": {**WK, "at": t, "ready": 0, "ready_nums": [], "held": {}},
                                                 "terms": [{"name": "owner-task-6019", "state": "live", "status": "idle", "idle_s": 3600}], "workers": [{"issue": 6019, "state": "running", "where": "local", "pr": None}]}
calls, al = quiet_run(held_worker(["owner-worker", "blocked"], "Hold: a supervised guard session"))
check("#6546: a held owner worker is not nudged, restarted or alarmed", not calls and not al, (calls, al))
calls, al = quiet_run(held_worker(["owner-worker"], ""))
check("#6546: an idle owner worker with no hold still wakes and names its command", len(al) == 1 and "Run: `hc read owner-task-6019`" in al[0], al)
for rule, make in FAKE.items():
    for c in S.candidates(make(T0), RULES, T0): check(f"#6546: {rule} names one command", c.get("cmd") and "`" not in c["cmd"], c.get("cmd"))

if BAD:
    print(f"FAIL: {len(BAD)} broken:"); [print(" -", b) for b in BAD]; sys.exit(1)
print("ok: test_stuck_ladder")
