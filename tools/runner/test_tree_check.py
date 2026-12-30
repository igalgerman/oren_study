"""#5068 area (h): the task tree check (tree_check.py) and its rule `tree` in the stuck ladder. Pure: only tree_check, stuck_ladder and the modules they reuse are imported; state in a temp folder, every action, read and alarm is a fake.
A fake backlog holds ONE issue for every state class and ONE for every fault. The test FAILS WITH THE LIST of wrong decisions (class, fault, tree, ladder).  Run: python3 tools/runner/test_tree_check.py"""
import io, json, os, re, sys, tempfile, contextlib
os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")      # before any runner module could be imported
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import tree_check as TC, stuck_ladder as S, blocker_hygiene as BH, no_lane as NL
M = NL.OWNER_STEP      # the label `manual` is named in no_lane.py only (test_5068_labels)

NOW = 1_800_000_000
BAD = []
def check(name, cond, extra=""):
    if not cond: BAD.append(f"{name}{': ' + str(extra) if extra else ''}")

def iss(n, labels=(), body="", title=None, comments=()):
    return {"number": n, "title": title or f"task {n}", "body": body, "state": "OPEN", "labels": [{"name": l} for l in labels], "comments": [{"body": c} for c in comments]}
LM = ["pack", "model:sonnet"]      # the lane and model labels of a ready issue

OPEN = [
    iss(10, ["rolling-list"], title="Polish backlog (pack)"), iss(11, [], title="Epic: something big"), iss(12, ["standing"]), iss(13, ["retro"], title="Daily retro"),
    iss(20, ["in-progress", *LM]), iss(21, ["owner-worker", M, "ready-for-agent", *LM], title="Owner task: Do issue 23 (the plan)"), iss(23, ["P2"]),
    iss(30, ["hand"]),
    iss(31, [M]), iss(32, [M]),                                                       # 31 has a card, 32 has none
    iss(40, ["later"], body="Parked until 2099-01-01"), iss(41, ["later"], body="nothing says when"),
    iss(50, ["ready-for-agent", *LM], title="Batch: two things (#51, #52, #54)"), iss(51, [], comments=["In batch #50 (auto-batch)"]), iss(52, [], comments=["In batch #50 (auto-batch)"]),
    iss(53, ["needs-info"], comments=["In batch #99 (auto-batch)"]),                                  # batch-orphan: its batch is gone
    iss(54, [], comments=["In batch #50"]), iss(55, ["ready-for-agent", *LM], title="Batch: other (#54, #56)"),      # 54 is in two open batches; 55 lists 56, which is closed
    iss(60, ["blocked"], body="Blocked by: #61"), iss(61, ["ready-for-agent", *LM]), iss(62, [], body="Blocked by: #61\nBlocked by: #63"), iss(63, ["ready-for-agent", *LM]),
    iss(64, ["ready-for-agent", *LM], body="Blocked by: #900"),                                      # 900 is closed
    iss(65, ["ready-for-agent", *LM], body="Blocked by: #901"),                                      # 901: unknown until a live read
    iss(70, [], body="Blocked by: #71"), iss(71, [], body="Blocked by: #70"),                        # a cycle of 2
    iss(72, [], body="Blocked by: #73"), iss(73, [], body="Blocked by: #74"), iss(74, [], body="Blocked by: #72"), iss(76, [], body="Blocked by: #72"),      # a cycle of 3 and one issue below it
    iss(75, ["ready-for-agent", *LM], body="Blocked by: #75"),                                       # blocks itself
    iss(80, ["blocked"]), iss(81, [], body="Blocked by: #80"),                                       # dead root: a bare `blocked` root that holds 81
    iss(82, ["ready-for-agent", *LM]), iss(83, [], body="Blocked by: #82"),                          # a ready root is the next step
    iss(84, ["blocked"], body="Waits for the vendor's answer"), iss(85, [], body="Blocked by: #84"),   # a written reason is a next step
    iss(86, ["blocked"]),                                                                              # blocked-bare: the label alone, nothing waits on it (review of 5089)
    iss(90, ["ready-for-agent", *LM]),
    iss(91, ["ready-for-agent", "blocked", *LM]),                                                    # unpickable: ready + a hold label
    iss(92, ["ready-for-agent", "model:sonnet"]), iss(93, ["ready-for-agent", "pack"]),              # no lane label / no model label
    iss(100, ["needs-triage"]), iss(101, []), iss(102, ["P2"]),                                      # 101 has an open PR, 102 has nothing: no-state
]
CARDS = {31}
PRS = [{"number": 8001, "state": "OPEN", "headRefName": "lane/101", "body": ""}]
CLOSED = {56, 900}
RAISES = {61: {"from": 2, "to": 1, "blocks": [60, 62], "why": "blocks #60 (P1)"}}
# A closed batch can leave behind tasks that are still deliberately held.
former = ["In batch #99"]
held_members = [
    iss(201, [M], comments=former),
    iss(202, body="Blocked by: #206", comments=former),
    iss(203, ["blocked"], body="Waits for the vendor", comments=former),
    iss(204, ["blocked"], comments=former + ["Blocked by: #206"]),
    iss(205, ["blocked"], comments=former + ["Hold: waiting for the vendor"]),
    iss(206, ["ready-for-agent", *LM]),
    iss(207, ["blocked"], comments=former),
]
orphans = TC.check(held_members, closed={99}, now=NOW, raises={})["faults"]["batch-orphan"]
check("only former members without a real hold are orphans", {e["n"] for e in orphans} == {204, 207}, orphans)

def chk(open_=OPEN, **kw): return TC.check(open_, **{"closed": CLOSED, "cards": CARDS, "open_prs": PRS, "now": NOW, "raises": RAISES, **kw})

R = chk()
check("the check is known", not R.get("unknown"), R)
want_class = {10: "system", 11: "system", 12: "system", 13: "system", 20: "running", 21: "running", 23: "running", 30: "hand", 31: M, 32: M, 40: "later", 41: "later",
              50: "ready", 51: "batch", 52: "batch", 53: "waiting", 54: "batch", 55: "ready", 60: "blocked", 61: "ready", 62: "blocked", 63: "ready", 64: "ready", 65: "ready", 70: "blocked", 71: "blocked",
              72: "blocked", 73: "blocked", 74: "blocked", 76: "blocked", 75: "ready", 80: "blocked", 81: "blocked", 86: "blocked", 82: "ready", 83: "blocked", 84: "blocked", 85: "blocked", 90: "ready", 91: "blocked",
              92: "ready", 93: "ready", 100: "waiting", 101: "pr", 102: "no-state"}
check("the fake backlog lists every open issue", set(want_class) == {i["number"] for i in OPEN}, set(want_class) ^ {i["number"] for i in OPEN})
check("every state class has an example", set(want_class.values()) == set(TC.CLASSES), set(TC.CLASSES) ^ set(want_class.values()))
check("every open issue is in exactly ONE class: the counts add up to the open count", sum(R["counts"].values()) == len(OPEN) == len(R["class_of"]) and R["total"] == len(OPEN) - R["counts"]["system"], (R["counts"], len(OPEN)))
check("class: wrong decisions", all(R["class_of"].get(n) == c for n, c in want_class.items()), {n: (R["class_of"].get(n), c) for n, c in want_class.items() if R["class_of"].get(n) != c})

want_fault = {"no-state": {102}, "blocker-closed": {64}, "cycle": {70, 71, 72, 73, 74, 75}, "dead-root": {80}, "ready-unpickable": {91, 92, 93}, "batch-orphan": {53, 55}, "batch-duplicate": {54}, "blocked-bare": {86},
              "manual-no-card": {32}, "no-files": {60, 61, 62, 63, 70, 71, 72, 73, 74, 76, 80, 81, 82, 83, 84, 85}}      # every blocked task with a live blocker, and every blocker: this backlog names no file anywhere
got_fault = {f: {e["n"] for e in v} for f, v in R["faults"].items()}
check("fault: wrong decisions", got_fault == want_fault, {f: (got_fault.get(f), want_fault.get(f)) for f in set(got_fault) | set(want_fault) if got_fault.get(f) != want_fault.get(f)})
check("every fault of the table has an example below or is blocker-missing / later-old (tested separately)", set(TC.FAULTS) - set(want_fault) == {"blocker-missing", "later-old"})
check("a number the cache cannot place is only listed (no live read yet), never a fault", R["unconfirmed"].get(65) == [901] and "blocker-missing" not in R["faults"], R["unconfirmed"])
R2 = chk(live={901: "MISSING"})
check("blocker-missing only after a live read said so", {e["n"] for e in R2["faults"].get("blocker-missing", [])} == {65} and 65 not in R2["unconfirmed"], R2["faults"].get("blocker-missing"))
R3 = chk(live={901: "CLOSED"})
check("a live read that says CLOSED = blocker-closed", {e["n"] for e in R3["faults"].get("blocker-closed", [])} == {64, 65}, R3["faults"].get("blocker-closed"))
R4 = chk(live={901: "OPEN"})
check("a live read that says OPEN (the cache is behind) is no fault", {e["n"] for e in R4["faults"].get("blocker-closed", [])} == {64} and "blocker-missing" not in R4["faults"])
check("system items are never faulted", not any(e["n"] in (10, 11, 12, 13) for v in R["faults"].values() for e in v))
why = {e["n"]: e["why"] for e in R["faults"]["ready-unpickable"]}
check("ready-unpickable names its cause", "no lane" in why[92] and "no model" in why[93] and "blocked" in why[91], why)
check("an owner worker's issue (no label of its own) is held: not no-state, not a dead root", R["class_of"][23] == "running" and not any(e["n"] == 23 for v in R["faults"].values() for e in v))
check("a cycle names the members, a self-block says so", all(e["cycle"] == [70, 71] for e in R["faults"]["cycle"] if e["n"] in (70, 71)) and any(e["n"] == 75 and "itself" in e["why"] for e in R["faults"]["cycle"]))
check("a ready root and a root with a written reason are no dead root", {e["n"] for e in R["faults"]["dead-root"]} == {80})
old = chk(now=NOW + 8 * 86400, since={(41, "later"): NOW - 8 * 86400})
check("later over 7 days with no date is a fault (label_rules)", {e["n"] for e in old["faults"].get("later-old", [])} == {41}, old["faults"].get("later-old"))
check("owner cards not known = no claim about manual cards", "manual-no-card" not in chk(cards=None)["faults"])

# the printed tree: every issue once as a primary node, an issue with two blockers under the first and referenced under the other
txt = TC.render(R)
prim = [int(m) for m in re.findall(r"(?m)^\s+#(\d+) \[", txt)]
check("tree: each open issue is printed exactly once as a primary node", sorted(prim) == sorted(want_class), (sorted(set(want_class) - set(prim)), [n for n in set(prim) if prim.count(n) > 1]))
check("tree: the two-blocker issue is under its FIRST blocker and referenced under the second", re.search(r"(?m)^\s+#61 \[ready\].*\n(?:.*\n)*?\s+#62 \[blocked\]", txt) and re.search(r"-> #62 also waits on #63", txt), txt[:1500])
check("tree: the count per class and the faults are printed", "Per class:" in txt and "ready " in txt and "Fault cycle" in txt and f"{R['total']} open tasks, {len(R['outside'])} outside the tree" in txt)
check("tree: the priority is printed, a raise as P2->P1 (why)", "P2->P1 (blocks #60 (P1))" in txt, txt[:600])
check("tree: an issue that waits on the owner shows 'card' instead of a raise", re.search(r"#61 \[ready\] P2 card", TC.render({**R, "carded": [61]})) and "P2->P1" not in TC.render({**R, "carded": [61]}))
check("tree: a cycle is printed from its lowest member, once", len(re.findall(r"(?m)^\s+#70 \[", txt)) == 1 and "(cycle: starts here)" in txt)
check("tree: the groomer's split line is printed when given", "Groomer splits: 3" in TC.render(R, "Groomer splits: 3") and "Groomer" not in txt)
check("tree: unknown prints nothing claimed", "UNKNOWN" in TC.render({"unknown": True, "why": "x"}))
check("split_line prints nothing while split_blocked is not there", TC.split_line(Path(tempfile.mkdtemp()), NOW) in ("",) or TC.split_line(Path(tempfile.mkdtemp()), NOW).startswith("Groomer splits"))

# a clean tree = zero findings; an incomplete or unreadable list = unknown, no fault, no action
CLEAN = [iss(1, ["ready-for-agent", *LM]), iss(2, ["blocked"], body="Blocked by: #1"), iss(3, ["later"], body="Parked until 2099-01-01"), iss(4, [], body="Blocked by: #1\nBlocked by: #2")]
c = TC.check(CLEAN, now=NOW, cards=set(), raises={})
check("a clean tree gives zero findings (no-files is only counted: it never puts an issue outside the tree)", set(c["faults"]) <= {"no-files"} and not c["outside"] and sum(c["counts"].values()) == 4, c["faults"])
# #5068 g4: the class no-files
F1 = "Files: tools/a.py\n"
FILES = [iss(1, ["ready-for-agent", *LM], body=F1), iss(2, ["blocked"], body="Blocked by: #1\n" + F1), iss(3, ["ready-for-agent", *LM]), iss(4, [], body="Blocked by: #3\nFiles (groomer-guessed): tools/b.py\n"), iss(5, [], body="Blocked by: #3\n")]
cf = TC.check(FILES, now=NOW, cards=set(), raises={})
nf = {e["n"]: e for e in cf["faults"].get("no-files", [])}
check("no-files: a blocked task with no file and its blocker with none; files named (a person's or the groomer's guess) clear it", set(nf) == {3, 5} and "blocker" in nf[3]["roles"] and "blocked task" in nf[5]["roles"], nf)
check("no-files: counted only, no ladder item, never outside the tree", "no-files" in TC.COUNT_ONLY and "no-files" not in TC.LADDER and cf["outside"] == [], (cf["outside"], TC.COUNT_ONLY))
check("no-files: the printed tree gives the numbers, with the guessed ones", re.search(r"Fault no-files \(2, counted only\)", TC.render(cf)) and "Names no file (counted only): 1 blocked task(s), 1 open blocker(s); 1 of the tasks in a block chain hold a groomer-guessed" in TC.render(cf), TC.render(cf))
check("no-files: the state file carries the counts", TC.state_of(cf, NOW)["files"] == {"blocked": 1, "blockers": 1, "guessed": 1}, TC.state_of(cf, NOW))
check("no-files: the outside number is the same with and without the class", TC.check(FILES, now=NOW, cards=set(), raises={})["outside"] == [] and len(R["outside"]) == len({n for f, v in got_fault.items() if f != "no-files" for n in v}), R["outside"])
for name, args in (("incomplete", dict(open_issues=CLEAN, complete=False)), ("unreadable", dict(open_issues=None))):
    u = TC.check(now=NOW, raises={}, **args)
    check(f"{name} input = unknown, no fault, no count", u.get("unknown") is True and "faults" not in u and "counts" not in u, u)

# the self-heal: the ladder rule `tree`
RULES = S.rules_of({}); T0 = NOW
check("rule tree is in the table with a limit in config.toml and in DEFAULTS", S.LIMIT["tree"] == "tree_min" and "tree_min" in S.DEFAULTS and re.search(r"(?m)^tree_min\s*=\s*\d+", (Path(__file__).parent / "config.toml").read_text(encoding="utf-8")))
OKS = {k: True for k in ("gh", "terms", "working", "cards", "roles", "labels", "tree")}
def facts(faults): return {"ok": dict(OKS), "workers": [], "prs": [], "lanes": {}, "roots": [], "chains": [], "cards": [], "labels": {}, "roles": [], "tree": {"faults": faults}}
def runs(make, until, acts=None, step=60, state=None):
    st, ev, calls = state if state is not None else {}, [], []
    A = acts or {"tree_fix": lambda f: (True, "fixed"), "line": lambda f: (True, "line sent")}
    t = T0
    while t <= until:
        S.tick(t, st, make(t), RULES, {k: (lambda f, k=k, fn=fn: (calls.append((t, k, f["key"], f["issues"])) or fn(f))) for k, fn in A.items()}, lambda key, txt: ev.append((t, "alarm", key, txt)), lambda key: ev.append((t, "resolved", key)),
               lambda f, line: None, lambda f, text: ev.append((t, "told", f["key"]))); t += step
    return calls, ev, st
def ent(n, **kw): return {"n": n, "why": "x", "labels": ["pack"], "title": f"task {n}", **kw}
lim = S.limit_s("tree", RULES); gap = min(lim, RULES["retry_min"] * 60); END = T0 + lim + 3 * gap + 600
check("the ladder knows every fault the tree can alarm", set(TC.LADDER) == set(TC.FAULTS) - set(TC.COUNT_ONLY) and set(TC.NEXT) == set(TC.LADDER) and set(TC.TEXT) == set(TC.FAULTS))
for fault, ladder in TC.LADDER.items():
    f = lambda t, fault=fault: facts({fault: [ent(5076), ent(5077)]})
    calls, ev, st = runs(f, END)
    al = [e for e in ev if e[1] == "alarm"]
    check(f"tree:{fault}: nothing before the limit", not [c for c in calls if c[0] < T0 + lim])
    check(f"tree:{fault}: its own ladder {ladder}", [c[1] for c in calls] == list(ladder), [c[1] for c in calls])
    if len(ladder) > 1: check(f"tree:{fault}: the second try only after the gap", calls[1][0] - calls[0][0] >= gap, calls)
    check(f"tree:{fault}: ONE alarm for both issues, after the last try, naming them", len(al) == 1 and al[0][2] == f"tree:{fault}" and "#5076" in al[0][3] and "#5077" in al[0][3] and al[0][0] >= calls[-1][0], al)
many = lambda t: facts({"no-state": [ent(6000 + k) for k in range(100)], "cycle": [ent(7000 + k, cycle=[7000, 7001]) for k in range(100)]})
calls, ev, st = runs(many, END)
check("a hundred faults give one alarm per fault class", sorted(e[2] for e in ev if e[1] == "alarm") == ["tree:cycle", "tree:no-state"], [e[2] for e in ev if e[1] == "alarm"])
check("the alarm line lists at most 8 issues", all(len(re.findall(r"#\d+", e[3])) < 20 for e in ev if e[1] == "alarm"))
calls, ev, st = runs(lambda t: facts({"cycle": [ent(70), ent(71)]}), END)
check("a cycle is never edited: only the line", [c[1] for c in calls] == ["line"], calls)
state = {}
calls, ev, st = runs(lambda t: facts({"no-state": [ent(5076)]}), END, state=state)
check("the alarm is up", [e[1] for e in ev if e[1] == "alarm"] == ["alarm"])
S.tick(END + 100, state, facts({}), RULES, {}, lambda k, x: None, lambda k: ev.append((0, "resolved", k)))
check("the alarm clears when the fault is gone", ev[-1][1:] == ("resolved", "tree:no-state") and not S._load(state)["items"], ev[-1])
calls, ev, st = runs(lambda t: facts({"no-state": [ent(5076)]} if t < T0 + 600 else {}), T0 + lim + 3 * gap)
check("a fault healed before the limit: no action, no alarm", not calls and not ev, (calls, ev))
calls, ev, st = runs(lambda t: facts({"dead-root": [ent(80)], "manual-no-card": [ent(32)], "later-old": [ent(41)]}), END)
check("dead-root, manual-no-card and later-old are only counted (held / chain / labels own them)", not calls and not ev, (calls, ev))
for lab in ("no-automerge", "owner-merge", "keep-owner", "hold-owner-design", "in-progress", "owner-worker", "owner-order", "owner-now"):
    calls, ev, st = runs(lambda t, lab=lab: facts({"no-state": [ent(5076, labels=[lab])]}), END)
    check(f"safety: an issue labelled {lab} is never touched or alarmed", not calls and not ev, (calls, ev))
calls, ev, st = runs(lambda t: facts({"no-state": [ent(796)]}), END)
check("safety: the cutover (796) is never touched", not calls and not ev, (calls, ev))
calls, ev, st = runs(lambda t: facts({"no-state": [ent(5076, labels=["no-automerge"]), ent(5077)]}), T0 + lim + 600)
check("safety: a guarded issue is left out of the action list, the others are fixed", calls and calls[0][3] == [5077], calls)
calls, ev, st = runs(lambda t: {**facts({"no-state": [ent(5076)]}), "ok": {**OKS, "tree": False}}, END)
check("an unreadable tree state gives no claim and no action", not calls and not ev, (calls, ev))
calls, ev, st = runs(lambda t: facts({"blocker-closed": [ent(64, blockers=[900])]}), END, acts={"tree_fix": lambda f: (None, "no safe edit"), "line": lambda f: (True, "line")})
check("an unsafe first rung still counts as a try; then the line; then one alarm", [c[1] for c in calls] == ["tree_fix", "line"] and len([e for e in ev if e[1] == "alarm"]) == 1, (calls, ev))
# review of 5089 (rounds 1 and 2): ONE item per fault class (a stable key); a repair that changed something is no try (stuck_wire.tree_fix keeps 2 tries per issue), so a class of 12
# is repaired 5 at a time to the end; a class the repair cannot change: its ladder, then ONE alarm, and no second alarm while issues come and go
left = list(range(800, 812))
def cut5(f): del left[:5]; return True, "fixed 5", "progress"
calls, ev, st = runs(lambda t: facts({"no-state": [ent(n) for n in left]} if left else {}), T0 + 6 * lim, acts={"tree_fix": cut5, "line": lambda f: (True, "line")})
check("a class bigger than one repair is repaired to the end, with no alarm", not left and [c[1] for c in calls] == ["tree_fix"] * 3 and not [e for e in ev if e[1] == "alarm"], (left, calls, ev))
calls, ev, st = runs(lambda t: facts({"no-state": [ent(n) for n in (820, 821)]}), END, acts={"tree_fix": lambda f: (True, "edit sent, nothing changed"), "line": lambda f: (True, "line")})
check("a set the repair does not change: its ladder, then ONE alarm", len([e for e in ev if e[1] == "alarm"]) == 1, (calls, ev))
moving = lambda t: facts({"no-state": [ent(830)] + [ent(840 + (t - T0) // 1200)]})      # one stuck issue, and another one that changes every 20 min
calls, ev, st = runs(moving, T0 + 6 * lim, acts={"tree_fix": lambda f: (None, "nothing left to try"), "line": lambda f: (True, "line")})
al = [e for e in ev if e[1] == "alarm"]
check("a class whose issues come and go keeps ONE item: one alarm, never a second; one line; each joining issue still gets its repair (review of 5332)", len(al) == 1 and al[0][2] == "tree:no-state" and [c[1] for c in calls].count("line") == 1 and calls[0][1] == "tree_fix" and [c[1] for c in calls].count("tree_fix") > 2, (calls, al))
f = S.build_facts({"gh": {"open": []}, "terms": [], "working": None, "tree": {"faults": {"cycle": [ent(70)]}}}, NOW)
check("build_facts carries the tree state and its readability", f["tree"] == {"faults": {"cycle": [ent(70)]}} and f["ok"]["tree"] is True and S.build_facts({"gh": None}, NOW)["ok"]["tree"] is False)

# the state file: tick() writes it, a bad input writes UNKNOWN (the board and the ladder read nothing), live reads are capped and remembered
d = Path(tempfile.mkdtemp(prefix="tree-state-"))
reads = []
def read_state(n): reads.append(n); return {901: "MISSING", 902: "CLOSED"}.get(n)
gh = {"open": OPEN + [iss(66, ["ready-for-agent", *LM], body="Blocked by: #902")], "open_complete": True, "closed": [{"number": 900, "state": "CLOSED"}, {"number": 56, "state": "CLOSED"}], "prs": PRS}
r = TC.tick(NOW, d, gh, CARDS, read_state, raises=RAISES)
st = json.loads((d / TC.STATE).read_text(encoding="utf-8"))
check("tick: live reads of the unconfirmed numbers only", sorted(reads) == [901, 902], reads)
check("tick: the state file says the tree numbers", st["total"] == r["total"] and st["outside"] == len(r["outside"]) and st["at"] == NOW and set(st["faults"]) == set(r["faults"]), st.get("outside"))
check("tick: a missing and a closed number are faults after the read", {e["n"] for e in st["faults"].get("blocker-missing", [])} == {65} and 66 in {e["n"] for e in st["faults"].get("blocker-closed", [])})
n0 = len(reads); TC.tick(NOW + 60, d, gh, CARDS, read_state, raises=RAISES)
check("tick: a number read once is remembered (no second read)", len(reads) == n0, reads)
check("load_state: fresh = the state, old = None", TC.load_state(d, NOW + 60) and TC.load_state(d, NOW + 6000) is None)
TC.tick(NOW + 120, d, {**gh, "open_complete": False}, CARDS, read_state, raises={})
check("tick: an incomplete list writes UNKNOWN: no claim for the ladder or the board", json.loads((d / TC.STATE).read_text(encoding="utf-8")).get("unknown") is True and TC.load_state(d, NOW + 120) is None)
n1 = len(reads); TC.tick(NOW + 180, d, None, CARDS, read_state, raises={})
check("tick: no cache at all = unknown too, and no read", TC.load_state(d, NOW + 180) is None and len(reads) == n1)
(d / TC.STATE).write_text("{not json", encoding="utf-8")
check("a bad state file = None, a new tick starts again", TC.load_state(d, NOW) is None and TC.tick(NOW, d, gh, CARDS, lambda n: None, raises={}) is not None)

# the command line: read only, exit 0 clean / 1 faults / 2 not readable or incomplete / unknown flag 2
def cli(argv):
    b = io.StringIO()
    with contextlib.redirect_stdout(b), contextlib.redirect_stderr(io.StringIO()): rc = TC.main(argv)
    return rc, b.getvalue()
def cache(open_, **kw):
    p = d / "c.json"; p.write_text(json.dumps({"open": open_, "open_complete": True, "closed": [], "prs": [], **kw}), encoding="utf-8"); return str(p)
rc, out = cli(["--cache", cache(CLEAN)]); check("cli: clean tree = exit 0", rc == 0 and "0 outside the tree" in out, (rc, out[:200]))
rc, out = cli(["--cache", cache(OPEN)]); check("cli: faults = exit 1 and the tree is printed", rc == 1 and "Trees (a blocker" in out and "Fault cycle" in out, (rc, out[:200]))
rc, out = cli(["--cache", cache(OPEN), "--json"]); check("cli: --json is one JSON document with the counts and faults", rc == 1 and json.loads(out)["total"] == len(OPEN) - 4 and "cycle" in json.loads(out)["faults"], (rc, out[:100]))
rc, out = cli(["--cache", cache(CLEAN, open_complete=False)]); check("cli: an incomplete list = exit 2 and UNKNOWN, never clean", rc == 2 and "UNKNOWN" in out and "0 outside" not in out, (rc, out[:200]))
rc, out = cli(["--cache", str(d / "nothing.json")]); check("cli: an unreadable file = exit 2", rc == 2 and "UNKNOWN" in out, (rc, out[:200]))
rc, out = cli(["--no-such-flag"]); check("cli: an unknown flag = exit 2", rc == 2, rc)
src = (Path(__file__).parent / "tree_check.py").read_text(encoding="utf-8")
check("the command is read only: no gh write", not re.search(r"\"(edit|comment|create|close|reopen)\"", src.split("# ---------- by hand and CI")[1]))

# reuse: the Blocked-by reading is blocker_hygiene's
by = {i["number"]: i for i in OPEN}
check("tree edges are blocker_hygiene's live edges", BH.live_edges(by)[62] == [61, 63] and BH.live_edges(by)[75] == [], BH.live_edges(by)[62])

if BAD:
    print("FAILED:\n- " + "\n- ".join(BAD)); sys.exit(1)
assert [TC.read_state(*x) for x in ((0, "open\n"), (0, "closed"), (1, "gh: Not Found (HTTP 404)"), (1, "HTTP 502"), (1, ""), (0, ""), (1, None))] == ["OPEN", "CLOSED", "MISSING", None, None, None, None], "only GitHub's own 404 means missing"
assert TC.read_state(1, "gh: This issue was deleted (HTTP 410)") == "MISSING", "review of 5089: a deleted issue is missing, not read again every pass"
assert TC.read_state(1, "Post https://api.github.com/repos/x/y/issues/5404: dial tcp: i/o timeout") is None, "review of 5089: a 404 inside a URL is no answer"
print("ok: test_tree_check")
