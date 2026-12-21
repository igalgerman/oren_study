"""#5068 (g): the groomer splits blocked tasks (split_blocked.py). Run: python3 tools/runner/test_5068_split_blocked.py
A fake backlog with EVERY class and every refusal; it fails with the list of wrong decisions. A fake GitHub, proposer and reviewer (groom_fake): never the real gh, model or owner channel."""
import json, os, sys, tempfile, types
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
if not os.environ.get("GITHUB_ACTIONS") and "runner" not in sys.modules:     # this PC: churn.py imports runner (7000 lines, the real tick); a tiny stand-in keeps this test pure. CI runs the real one.
    sys.modules["runner"] = types.SimpleNamespace(RUNS=Path(os.environ["RUNNER_RUNS"]), REPO="test/test", CFG={})
import groom as G, groom_apply as GA, hygiene_log as HL, groom_fake as K
import split_blocked as SB
G.CHECKED_MIN = 0                                   # #4715: the checked-closes gate is open here (tested in test_groom.py)
from groom_fake import NOW, issue, FakeGH, line

fails = []
def check(name, ok, extra=""):
    if not ok: fails.append(name + (": " + str(extra)[:300] if extra else ""))

LAB = ("creator:agent", "pack", "P2", "ready-for-agent", "model:sonnet", "effort:medium")
def pts(*xs): return "## Acceptance\n" + "".join(f"- [ ] {x}\n" for x in xs)
def T(n, body, labels=LAB, title=None, **kw): return issue(n, title=title or f"Task number {n}", body=body, labels=labels, **kw)

# ---------- the fake backlog: blocker 1 names oren2/talents.js and tools/a.py ----------
BLOCKER = T(1, "Files: oren2/talents.js, tools/a.py\n" + pts("a (tools/a.py)", "t (oren2/talents.js)"))
SPLITTABLE = lambda n, bl="#1", labels=LAB: T(n, f"Blocked by: {bl}\nIf never done: x\nFiles: oren2/talents.js, tools/b{n}.py, tools/c{n}.py\n" + pts(f"talents change (oren2/talents.js)", f"b works (tools/b{n}.py)", f"c works (tools/c{n}.py)", "the general line, no file named"), labels=labels)
BACKLOG = [BLOCKER,
    SPLITTABLE(2),                                                                                                                        # split: b and c are free, talents and the general line stay
    T(3, "Blocked by: #1\nFiles: tools/z.py\n" + pts("z (tools/z.py)", "z2 (tools/z.py)")),                                                # leave: no file in common, so the block was written on purpose
    T(4, "Blocked by: #1\nFiles: oren2/talents.js\n" + pts("one (oren2/talents.js)", "two (oren2/talents.js)")),                           # leave: every file is shared
    T(5, "Blocked by: #1\n" + pts("no path named anywhere", "none here either")),                                                          # leave: unknown files
    T(6, "Blocked by: #9\nFiles: tools/q.py\n" + pts("q (tools/q.py)", "q2 (tools/q.py)")),                                                # leave: the blocker names no file
    T(9, "Nothing with a path here.\n" + pts("a thing")),
    T(7, "Blocked by: #1\nFiles: tools/y.py\nIt goes on after #1 has landed.\n" + pts("y (tools/y.py)", "y2 (tools/y.py)")),               # leave: the text names the blocker
    SPLITTABLE(8, labels=LAB + ("owner-order",)),                                                                                          # leave: owner order
    SPLITTABLE(10, labels=LAB + ("in-progress",)),                                                                                         # leave: in progress
    SPLITTABLE(11),                                                                                                                        # leave: running
    SPLITTABLE(12),                                                                                                                        # leave: open PR
    SPLITTABLE(13, labels=LAB + ("no-automerge",)),                                                                                        # leave
    SPLITTABLE(14, labels=LAB + ("owner-merge",)),                                                                                         # leave
    SPLITTABLE(15, labels=LAB + ("owner-worker",)),                                                                                        # leave
    SPLITTABLE(16, labels=LAB + ("money",)),                                                                                               # leave: money (protected)
    SPLITTABLE(17, labels=LAB + ("privacy",)),                                                                                             # leave: privacy (protected)
    SPLITTABLE(18, labels=LAB + ("kid-safety",)),                                                                                          # leave: kid safety (protected)
    SPLITTABLE(19, labels=LAB + ("secret",)),                                                                                              # leave: secret (protected)
    SPLITTABLE(20, labels=("creator:agent", "P2", "ready-for-agent", "game")),                                                             # leave: game task
    SPLITTABLE(21),                                                                                                                        # leave: task 22 waits on it
    T(22, "Blocked by: #21\nFiles: tools/w.py\nIt waits for #21 to land.\n" + pts("w (tools/w.py)", "w2 (tools/w.py)")),                       # leave: the text names its blocker; and 21, which blocks it, is left too
    T(23, "Blocked by: #1\nFiles: oren2/talents.js, tools/f23.py\n" + pts("a (tools/f23.py)", "b (tools/f23.py, oren2/talents.js)")),       # split candidate that cannot be cut: f23.py is on both sides -> refused
    T(24, "Blocked by: #1\nFiles: oren2/talents.js, tools/g24.py\n" + pts("only the shared (oren2/talents.js)", "no file here")),          # split candidate with no free line -> refused
    T(25, "Blocked by: #1\nFiles: oren2/index.html, oren2/talents.js, tools/h25.py\n" + pts("x (tools/h25.py)", "y (oren2/talents.js)")),       # split: the built output is generated and never counts as a file of the task
    T(26, "Blocked by: #99\nFiles: tools/z.py\n" + pts("z (tools/z.py)", "z2 (tools/z.py)")),                                              # leave: the blocker is closed or unknown (no open blocker)
    T(27, "Blocked by: #1\nFiles: tools/z.py\n" + pts("z (tools/z.py)", "z2 (tools/z.py)"), labels=LAB + ("blocked",)),                    # leave: held
    T(28, "Blocked by: #1 (groomer hold until 2027-01-16 10:00)\nFiles: tools/z.py\n" + pts("z (tools/z.py)", "z2 (tools/z.py)")),         # leave: a groomer hold
    T(29, "Blocked by: #1\nFiles: tools/p.py\n## Acceptance\n- [ ] p (tools/p.py)\nloose prose line inside the list\n- [ ] p2 (tools/p.py)\n"),  # leave: no file in common (and an irregular list)
    T(30, "Blocked by: #1\nFiles: oren2/talents.js, tools/s30.py\nSee also tools/s30.py in the text.\n" + pts("t (oren2/talents.js)", "s (tools/s30.py)")),  # split candidate refused: a file is named outside the Acceptance and Files lines
    T(31, "Blocked by: #1\nFiles: tools/z.py\n" + pts("z (tools/z.py)", "z2 (tools/z.py)"), labels=LAB + ("someday",)),                         # leave: shelf
    T(32, "Blocked by: #1\nFiles: oren2/talents.js, tools/b.py\n" + pts("t (oren2/talents.js)"), title="Batch: tidy"),                      # leave: a batch
]
WORLD = {"flow": {}, "runs": {"11": {"state": "running"}}}
EXPECT = {2: "split", 23: "split", 24: "split", 25: "split", 30: "split"}      # everything else: leave

def ctx_of(issues, prs=(), world=None):
    gh = FakeGH(issues); K.setup(G, gh, prs=prs, world=world or WORLD)
    c = G.world(NOW); c["fp_of"] = lambda n: c["fp"](c["issues"][n]); return gh, c

pr12 = {"number": 800, "title": "Task 12", "state": "OPEN", "body": "Fixes #12", "headRefName": "lane/12", "closingIssuesReferences": [{"number": 12}], "files": [{"path": "tools/x.py"}]}
gh, c = ctx_of(BACKLOG + [issue(99, state="CLOSED")], prs=[pr12])
got = {n: SB.classify(n, c) for n in c["open"]}
wrong = [f"#{n}: expected {EXPECT.get(n, 'leave')}, got {g['kind']} ({g['why']})" for n, g in sorted(got.items()) if g["kind"] != EXPECT.get(n, "leave")]
check("every class decided as expected: " + "; ".join(wrong), not wrong)
check("a split names the shared and the free files", got[2]["shared"] == ["oren2/talents.js"] and got[2]["free"] == ["tools/b2.py", "tools/c2.py"], got[2])
check("a block with no file in common is left with the reason: somebody wrote it on purpose", got[3]["kind"] == "leave" and "on purpose" in got[3]["why"], got[3])
two = dict(c, blockers={**c["blockers"], 2: [1, 60]}, issues={**c["issues"], 60: T(60, "Files: tools/other.py\n" + pts("o (tools/other.py)"))})
check("one blocker shares a file and a second one does not: left", SB.classify(2, two)["kind"] == "leave" and "#60" in SB.classify(2, two)["why"], SB.classify(2, two))
check("the blocker itself (no blocker) is left", got[1]["kind"] == "leave" and got[1]["why"] == "no open blocker", got[1])
check("a task that blocks others is left with the reason", got[21]["kind"] == "leave" and "wait on it" in got[21]["why"], got[21])
check("the task with a shared built output is a split candidate only through its real shared file", got[25]["shared"] == ["oren2/talents.js"] and got[25]["free"] == ["tools/h25.py"], got[25])

# ---------- the proposals: at most 2 splits, the refused ones listed ----------
props, info = SB.proposals(c)
kinds = {p["issue"]: p["kind"] for p in props}
check("proposals: the 2 first cuttable splits and nothing else (23 and 24 cannot be cut, 30 waits for the cap)", sorted(kinds.items()) == [(2, "blocked-split"), (25, "blocked-split")], kinds)
check("proposals: the cap of 2 splits is never passed", sum(1 for v in kinds.values() if v == "blocked-split") <= SB.MAX_SPLITS, kinds)
check("candidates counted", info["candidates"] == len(EXPECT), info)
ref = dict(info["refused"])
check("a file on both sides moves its line back, nothing is free: refused (23)", 23 in ref and "names only files" in ref[23], ref)
check("a candidate with no free Acceptance line is refused (24)", 24 in ref and "names only files" in ref[24], ref)
check("a file named outside the Acceptance and Files lines refuses (30)", SB.plan_split(c["issues"][30], got[30], c)[0] is None and "outside" in SB.plan_split(c["issues"][30], got[30], c)[2], SB.plan_split(c["issues"][30], got[30], c))
check("an Acceptance list with a loose line cannot be split (29 as a split)", SB.parse_body(c["issues"][29]["body"])[0] is None)
P = {p["issue"]: p for p in props}
sp = P[2]; free, rem = sp["children"]
check("the split: source script, action SPLIT, exactly 2 parts", sp["source"] == "script" and sp["action"] == "SPLIT" and len(sp["children"]) == 2)
check("free part: names no file of the blocker", not (SB.all_files(free["body"] + free["title"]) & {"oren2/talents.js", "tools/a.py"}), free["body"])
check("free part: its own Files line, the b and c lines, no Blocked-by, ready", "Files: tools/b2.py, tools/c2.py" in free["body"] and "b works" in free["body"] and "c works" in free["body"] and "Blocked by" not in free["body"] and free["ready"] is True, free)
check("remainder: the talents line and the file-less line; no Blocked-by (it goes into the blocker)", "talents change" in rem["body"] and "the general line" in rem["body"] and "Files: oren2/talents.js\n" in rem["body"] and "Blocked by" not in rem["body"], rem["body"])
check("both parts keep the shared text lines (If never done)", "If never done: x" in free["body"] and "If never done: x" in rem["body"])
check("every Acceptance line in exactly one part", SB._count(G.points(c["issues"][2]["body"])) == SB._count(G.points(free["body"]) + G.points(rem["body"])))
check("the route: free stands alone, the remainder goes into the blocker; PRs 1 -> 1", sp["dest"] == [{"kind": "alone"}, {"kind": "blocker", "n": 1}] and sp["count"] == {"before": 1, "after": 1, "saved": 0}, (sp["dest"], sp["count"]))
check("the reviewer sees the shared and free files, where each part goes, the target text and the PR count", all(x in sp["facts"] for x in ("oren2/talents.js", "tools/b2.py", "the remainder is added to the blocker #1", "PRs before the split: 1, after: 1")), sp["facts"])
ok, why = G.verify(sp, c); check("the deterministic check accepts the good split", ok, why)

# ---------- every refusal of the deterministic check ----------
def bad(name, mutate, want):
    p = json.loads(json.dumps(P[2])); mutate(p)
    ok, why = G.verify(p, c)
    check(f"refused for the right reason: {name}", not ok and want in why, why)
bad("the free part names a file of the blocker", lambda p: p["children"][0].update(body=p["children"][0]["body"] + "- [ ] more (oren2/talents.js)\n"), "names a file of the blocker")
bad("an Acceptance line of the original is lost", lambda p: p["children"][0].update(body=p["children"][0]["body"].replace("- [ ] c works (tools/c2.py)\n", "")), "Acceptance point")
bad("an Acceptance line is in both parts", lambda p: p["children"][1].update(body=p["children"][1]["body"] + "- [ ] b works (tools/b2.py)\n"), "exactly one part")
bad("a part has no Acceptance line", lambda p: (p["children"][1].update(body=p["children"][1]["body"] + "- [ ] b works (tools/b2.py)\n- [ ] c works (tools/c2.py)\n"), p["children"][0].update(body="Files: tools/b2.py\n\n## Acceptance\n")), "no Acceptance line")
bad("a part has no Files line", lambda p: p["children"][1].update(body="\n".join(l for l in p["children"][1]["body"].splitlines() if not l.startswith("Files:")) + "\n"), "Files line")
bad("the remainder keeps a Blocked-by line though it goes into the blocker", lambda p: p["children"][1].update(body="Blocked by: #1\n" + p["children"][1]["body"]), "Blocked-by")
bad("the destination in the proposal is not what the script finds now", lambda p: p.update(dest=[{"kind": "alone"}, {"kind": "alone"}]), "changed")
bad("the PR count in the proposal is wrong", lambda p: p.update(count={"before": 1, "after": 0, "saved": 1}), "changed")
bad("the free part keeps a Blocked-by line", lambda p: p["children"][0].update(body="Blocked by: #1\n" + p["children"][0]["body"]), "Blocked-by line")
bad("both parts name the same file", lambda p: p["children"][1].update(body=p["children"][1]["body"].replace("Files: oren2/talents.js", "Files: oren2/talents.js, tools/b2.py")), "same file")
bad("three parts", lambda p: p["children"].append({"title": "x", "body": "- [ ] x"}), "exactly 2")
bad("one part", lambda p: p["children"].pop(), "2 to 4")
bad("the proposal names another blocker than the task has", lambda p: p.update(blockers=[1, 9]), "changed")
# the facts changed between the proposal and the check: the task got an open PR / a label / is running now
for what, mut in (("an open PR", lambda cc: cc["prs_open"].update({2: [801]})), ("running", lambda cc: cc["running"].add(2)), ("an owner label", lambda cc: cc["issues"][2]["labels"].append("owner-order")),
                  ("another task now waits on it", lambda cc: cc["blockers"].update({40: [2]}))):
    gh_, c2 = ctx_of(BACKLOG, prs=[pr12]); mut(c2); ok, why = G.verify(json.loads(json.dumps(P[2])) | {"issue": 2}, c2)
    check(f"refused: facts changed ({what})", not ok, why)

# ---------- where the parts go: every target for every part, the refusals ----------
AR = ("area:tools", "sub:x")
BLAB = ("creator:groom", "pack", "P2", "ready-for-agent", "model:sonnet") + AR
def batch(n, members, labels=BLAB, body=None):
    return issue(n, title=f"Batch: tools ({', '.join('#%d' % m for m in members)})", labels=labels,
                 body=body or "Members (each keeps its own acceptance):\n" + "".join(f"- [ ] #{m}  member {m}\n" for m in members) + "## Acceptance\nEvery member's acceptance is met.\n")
def scen(extra=(), plabels=LAB, blabels=LAB, prs=(), world=None, flag_ab="on"):
    """blocker 1, the parent 2 (cuttable: b and c free), and `extra`. -> (gh, ctx, classify(2), plan_split(2))"""
    K.flags(auto_batch=flag_ab)
    gh, cc = ctx_of([T(1, BLOCKER["body"], labels=blabels), SPLITTABLE(2, labels=plabels), *extra], prs=prs, world=world)
    k = SB.classify(2, cc); return gh, cc, k, SB.plan_split(cc["issues"][2], k, cc)
def dest(*a, **kw):
    gh, cc, k, (ch, r, why) = scen(*a, **kw); return (r["dest"] if r else None), (r["after"] if r else None), why
wrong = []
def want(name, got, exp):
    if got != exp: wrong.append(f"{name}: expected {exp}, got {got}")
A, B1 = {"kind": "alone"}, {"kind": "blocker", "n": 1}
want("remainder into the blocker, free alone", dest()[:2], ([A, B1], 1))
want("the blocker's own batch comes before the blocker", dest([batch(70, [1, 71, 72])])[0], [A, {"kind": "batch", "n": 70}])
want("the blocker's batch is full (8 members): the blocker itself", dest([batch(70, [1, 71, 72, 73, 74, 75, 76, 77])])[0], [A, B1])
want("the blocker's batch has started (in-progress): the blocker itself", dest([batch(70, [1, 71, 72], BLAB + ("in-progress",))])[0], [A, B1])
want("the blocker's batch has a PR: the blocker itself", dest([batch(70, [1, 71, 72])], prs=[{**pr12, "number": 801, "body": "Fixes #70", "headRefName": "lane/70", "closingIssuesReferences": [{"number": 70}]}])[0], [A, B1])
want("the blocker's batch is running: the blocker itself", dest([batch(70, [1, 71, 72])], world={"flow": {}, "runs": {"70": {"state": "running"}}})[0], [A, B1])
want("the blocker started (in-progress), no batch: nothing joins, a PR would be added", dest(blabels=LAB + ("in-progress",))[1:], (2, "would add a PR (before 1, after 2)"))
want("the blocker is the owner's: nothing joins, refused", dest(blabels=LAB + ("owner-order",))[1:], (2, "would add a PR (before 1, after 2)"))
want("free part into an open batch of the same area and sub (parent has the labels)", dest([batch(80, [81, 82])], plabels=LAB + AR)[0], [{"kind": "batch", "n": 80}, B1])
want("... a batch of another area: not used", dest([batch(80, [81, 82], BLAB[:-2] + ("area:other", "sub:x"))], plabels=LAB + AR)[0], [A, B1])
want("... a batch that is full: not used", dest([batch(80, list(range(81, 89)))], plabels=LAB + AR)[0], [A, B1])
want("... a batch that has started: not used", dest([batch(80, [81, 82], BLAB + ("in-progress",))], plabels=LAB + AR)[0], [A, B1])
want("... a batch that is blocked: not used", dest([batch(80, [81, 82], body="Blocked by: #1\nMembers:\n- [ ] #81  a\n## Acceptance\nall\n")], plabels=LAB + AR)[0], [A, B1])
want("... a big task (effort:high) never joins", dest([batch(80, [81, 82])], plabels=("creator:agent", "pack", "P2", "ready-for-agent", "effort:high") + AR)[0], [A, A])
want("... a new batch: 2 ready small tasks of the same area and sub (batch_plan)", dest([T(91, pts("x"), labels=LAB + AR), T(92, pts("y"), labels=LAB + AR)], plabels=LAB + AR)[:2], ([{"kind": "newbatch", "members": [91, 92]}, B1], -1))
want("... a new batch needs 3 in all: one ready task is not enough", dest([T(91, pts("x"), labels=LAB + AR)], plabels=LAB + AR)[0], [A, B1])
want("... a new batch is off when auto-batch is off", dest([T(91, pts("x"), labels=LAB + AR), T(92, pts("y"), labels=LAB + AR)], plabels=LAB + AR, flag_ab="off")[0], [A, B1])
want("a batch blocked by the same blocker takes the remainder", dest([batch(83, [84, 85], body="Blocked by: #1\nMembers:\n- [ ] #84  a\n## Acceptance\nall\n")], plabels=LAB + AR, blabels=LAB + ("in-progress",))[0], [A, {"kind": "batch", "n": 83}])
want("both parts into the same batch need 2 places", dest([batch(70, [1, 71, 72, 73, 74, 75, 76])], plabels=LAB + AR)[0], [{"kind": "batch", "n": 70}, B1])
want("a P0 task joins nothing (never raised or mixed)", dest([batch(80, [81, 82])], plabels=("creator:agent", "pack", "P0", "ready-for-agent") + AR)[1:], (2, "would add a PR (before 1, after 2)"))
check("where the parts go: " + "; ".join(wrong), not wrong)
# the count and the refusal are recorded; proposals() lists the cost of the refused
gh, cc, k, _ = scen(blabels=LAB + ("in-progress",)); pr_, inf = SB.proposals(cc)
check("a refused split names the cost in the run record: {before 1, after 2, saved -1}", {"issue": 2, "before": 1, "after": 2, "saved": -1} in inf["costs"] and (2, "would add a PR (before 1, after 2)") in inf["refused"], inf)

# ---------- the run: shadow, off, on; the daily line; the apply; the undo; the roll back ----------
def snapshot(gh): return {k: (i["state"], i["body"], sorted(i["labels"])) for k, i in gh.issues.items()}
def lines_of(*bodies):
    out = {}
    for b in bodies:
        for k_, v in SB._count(G.points(b)).items(): out[k_] = out.get(k_, 0) + v
    return out
def apply_scen(extra=(), plabels=LAB, blabels=LAB, mut=None, gh_wrap=None, **kw):
    """plan + apply the split of 2 on a fake GitHub; `mut(gh)` changes GitHub between the plan and the write. -> (gh, res, before snapshot, proposal)"""
    K.flags(groom="on", split_blocked="on", board_rules="off", **kw)
    gh, cc, k, (ch, r, why) = scen(extra, plabels, blabels); assert ch, why
    p = SB.proposals(cc)[0][0]; p["group"] = "ordinary"; p["fp"] = cc["fp_of"](2)
    seq = []
    def file_issue(title, body, labels):
        n = 9100 + len(seq); seq.append(n)
        if gh_wrap and gh_wrap(len(seq)): return None
        gh.issues[n] = issue(n, title=title, body=body, labels=labels); return n
    G.IO["file_issue"] = file_issue; r2 = Path(tempfile.mkdtemp()); G.IO["runs"] = str(r2); before = snapshot(gh)
    if mut: mut(gh)
    return gh, GA.apply(p, cc, "run-t", NOW, r2, gh=gh), before, p, r2
orig2 = SPLITTABLE(2)["body"]
gh, res, before, p, r2 = apply_scen([batch(80, [81, 82], tuple(l for l in BLAB if l != "P2") + ("P3",))], plabels=tuple(l for l in LAB if l != "P2") + AR + ("P1",))
check("apply: ok", res["ok"], res)
check("apply: the free part joins the batch as a member (filed, no ready-for-agent), the batch lists it, the parent is closed", gh.issues[80]["body"].count("#9100") == 1 and "ready-for-agent" not in gh.issues[9100]["labels"] and gh.issues[2]["state"] == "CLOSED", (gh.issues[80]["body"], gh.issues[9100]["labels"]))
check("apply: the most urgent P level wins (P1 parent, P3 batch -> P1)", "P1" in gh.issues[80]["labels"] and "P3" not in gh.issues[80]["labels"], gh.issues[80]["labels"])
check("apply: the remainder is in the blocker with a Moved-from line; the member says In batch", "talents change" in gh.issues[1]["body"] and "Moved from #2" in gh.issues[1]["body"] and any("In batch #80" in c["body"] for c in gh.issues[9100]["comments"]), gh.issues[1]["body"])
allpts = lines_of(orig2, BLOCKER["body"], batch(80, [81, 82])["body"])
after_pts = lines_of(gh.issues[9100]["body"], gh.issues[1]["body"], gh.issues[80]["body"])
check("no line lost, none in two places over every touched issue (parent, blocker, batch, new member)", after_pts == allpts, (allpts, after_pts))
ent = [e for e in HL.read(0, r2 / HL.NAME) if e.get("kind") == "split"]
check("apply: logged once, with every touched issue in the snapshot", len(ent) == 1 and set(ent[0]["undo"]["snap"]) == {"2", "1", "80"} and ent[0]["undo"]["children"] == [9100], ent)
undo = GA.undo(issue=2, gh=gh, runs=r2)
now_s = snapshot(gh)
check("undo: the parent, the blocker and the batch are exactly as before (state, text, labels); the member is closed", all(now_s[k_] == before[k_] for k_ in (1, 2, 80)) and now_s[9100][0] == "CLOSED" and all(ok for _, ok, _ in undo), (undo, {k_: (now_s[k_], before[k_]) for k_ in (1, 2, 80) if now_s[k_] != before[k_]}))
# the target changed between the plan and the write: nothing is written
for what, mut in (("the batch started", lambda g: g.issues[80]["labels"].append("in-progress")), ("the batch is closed", lambda g: g.issues[80].update(state="CLOSED")),
                  ("the batch is full now", lambda g: g.issues[80].update(body=batch(80, list(range(81, 89)))["body"])), ("the blocker started", lambda g: g.issues[1]["labels"].append("in-progress")),
                  ("the blocker is closed", lambda g: g.issues[1].update(state="CLOSED")), ("the blocker has an owner label", lambda g: g.issues[1]["labels"].append("owner-order"))):
    gh, res, before, p, r2 = apply_scen([batch(80, [81, 82])], plabels=LAB + AR, mut=mut)
    check(f"changed before the write ({what}): refused, nothing written, nothing filed", not res["ok"] and not gh.writes() and not [k_ for k_ in gh.issues if k_ >= 9100] and snapshot(gh) == {**before, **{k_: v for k_, v in snapshot(gh).items() if k_ in (1, 80)}}, (res, gh.writes()))
# a half-done apply rolls back: the second filing fails (both parts are filed here) / the second target edit fails
def trap(gh, nth):
    orig = gh.__call__; cnt = [0]
    def call(argv, input=None):
        if argv[:2] == ["issue", "edit"] and "--body-file" in argv and int(argv[2]) in (1, 70, 80):
            cnt[0] += 1
            if cnt[0] == nth: return 1, ""
        return orig(argv, input)
    gh.__class__ = type("G2", (type(gh),), {"__call__": lambda self, argv, input=None: call(argv, input)})
for what, kw in (("the second filing fails", dict(extra=[batch(70, [1, 71, 72])], gh_wrap=lambda n_: n_ == 2)), ("the second target edit fails", dict(extra=[batch(80, [81, 82])], plabels=LAB + AR, mut=lambda g: trap(g, 2))),
                 ("the only target edit fails", dict(extra=[batch(70, [1, 71, 72])], mut=lambda g: trap(g, 1)))):
    gh, res, before, p, r2 = apply_scen(**kw); st = snapshot(gh)
    check(f"half-done ({what}): not ok, the parent stays open, every target is back, every part is closed", not res["ok"] and st[2] == before[2] and st[1] == before[1] and st.get(70, before.get(70)) == before.get(70) and st.get(80, before.get(80)) == before.get(80) and all(v[0] == "CLOSED" for k_, v in st.items() if k_ >= 9100), (res, {k_: v for k_, v in st.items() if before.get(k_) != v}))

# ---------- totals() over the run records ----------
tr = Path(tempfile.mkdtemp()); recs = [{"ts": NOW - 86400, "sb": {"log": [{"issue": 2, "before": 1, "after": 0, "saved": 1, "state": "applied"}, {"issue": 5, "before": 1, "after": 2, "saved": -1, "state": "refused"}]}},
                                         {"ts": NOW - 3600, "sb": {"log": [{"issue": 25, "before": 1, "after": 1, "saved": 0, "state": "applied"}, {"issue": 5, "before": 1, "after": 2, "saved": -1, "state": "refused"}]}},
                                         {"ts": NOW - 30 * 86400, "sb": {"log": [{"issue": 9, "before": 1, "after": 0, "saved": 1, "state": "applied"}]}}]
(tr / G.RUNLOG).write_text("\n".join(json.dumps(r) for r in recs), encoding="utf-8")
check("totals(): 2 splits in the week, 1 PR saved, none added, a task refused twice counts once", SB.totals(tr, NOW) == {"splits": 2, "prs_saved": 1, "prs_added": 0, "refused_cost": 1}, SB.totals(tr, NOW))
check("totals(): a longer window sees the old split", SB.totals(tr, NOW, days=60)["splits"] == 3)

def run_with(mode="on", flag="on", issues=BACKLOG, review=None, prs=(pr12,), runs=None, create=False):
    gh = FakeGH(issues); K.flags(groom=mode, split_blocked=flag, board_rules="off", auto_batch="on")
    K.FILED.clear(); r = K.setup(G, gh, prs=prs, review=review, root=Path(tempfile.mkdtemp()), runs=runs, world=WORLD)
    if create:                                                      # the part filed by file.py: intake blocks it on the parent (same files) like it does in real life
        def file_issue(title, body, labels):
            k = 9000 + len(K.FILED) + 1; K.FILED.append((title, body, list(labels)))
            gh.issues[k] = issue(k, title=title, body=body if "Blocked by" in body else "Blocked by: #2\n" + body, labels=labels); return k
        G.IO["file_issue"] = file_issue
    G._write(Path(r) / "governor.json", {"lanes": 1})
    return gh, G.run("nightly", NOW, r), r

gh, rec, r = run_with(flag="off")
check("flag off: nothing proposed, nothing written, no sb record", not rec.get("sb") and not gh.writes() and not K.FILED, rec)
gh, rec, r = run_with(mode="shadow")
check("groom shadow: proposals are logged as would-be, nothing written to GitHub", rec.get("sb", {}).get("proposed", 0) == 2 and rec["sb"]["would"] >= 1 and not gh.writes() and not K.FILED, rec)
would = [json.loads(l) for l in (Path(r) / G.WOULD).read_text(encoding="utf-8").splitlines()] if (Path(r) / G.WOULD).exists() else []
check("groom shadow: the would-be lines say the kind and the blockers", any(w.get("kind") == "blocked-split" and w.get("blockers") == [1] for w in would), would)
gh, rec, r = run_with(review=K.reject_all)
check("the second Opus check rejects: nothing changes, counted as refused", not gh.writes() and not K.FILED and rec["sb"]["applied"] == 0 and rec["sb"]["refused"] >= 1, rec)
gh, rec, r = run_with(create=True)
sb = rec.get("sb") or {}
check("on: candidates, split, refused are counted", sb.get("candidates") == len(EXPECT) and sb.get("applied") == 2 and sb.get("refused", 0) >= 2, rec)
check("on: each split is in the run record with {before, after, saved}", [(e["issue"], e["before"], e["after"], e["saved"], e["state"]) for e in sb.get("log", []) if e["state"] == "applied"] == [(2, 1, 1, 0, "applied"), (25, 1, 1, 0, "applied")], sb)
check("on: the parent is closed, ONE part filed per split (the other went into the blocker)", gh.issues[2]["state"] == "CLOSED" and gh.issues[25]["state"] == "CLOSED" and len(K.FILED) == 2, [(k_, i["state"]) for k_, i in gh.issues.items() if k_ in (2, 25)])
free_k = 9001
check("on: the free part is ready-for-agent, keeps P level and model labels", {"ready-for-agent", "P2", "model:sonnet", "effort:medium", "pack"} <= set(gh.issues[free_k]["labels"]), gh.issues[free_k]["labels"])
check("on: the parent number is taken off the free part's Blocked-by (intake had added it)", "Blocked by" not in gh.issues[free_k]["body"], gh.issues[free_k]["body"])
check("on: both remainders are in the blocker, which keeps its own lines", all(x in gh.issues[1]["body"] for x in ("talents change", "y (oren2/talents.js)", "a (tools/a.py)", "Moved from #2", "Moved from #25")), gh.issues[1]["body"])
check("on: tasks that must be left are untouched", all(gh.issues[n]["state"] == "OPEN" and gh.issues[n]["body"] == next(i for i in BACKLOG if i["number"] == n)["body"] for n in (3, 4, 5, 6, 7, 8, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 24, 27, 28, 29, 31, 32)), None)
check("on: the daily line carries candidates, split, refused and the PRs", "split-blocked: candidates" in G.status(NOW, r) and "split 2" in G.status(NOW, r) and "PRs saved 0" in G.status(NOW, r), G.status(NOW, r))
res = GA.undo(run=rec["run"], gh=gh, runs=r)
check("undo (whole run): the parts are closed again", all(gh.issues[k_]["state"] == "CLOSED" for k_ in (9001, 9002)), res)
check("undo (whole run): the parents are open with their exact old text and the blocker has its old text", all(gh.issues[n]["state"] == "OPEN" and gh.issues[n]["body"] == next(i for i in BACKLOG if i["number"] == n)["body"] for n in (1, 2, 25)), res)
check("undo: every undo step ok", all(ok for _, ok, _ in res), res)

# ---------- the old SPLIT path of the model is untouched ----------
mp = G.proposal(2, "SPLIT", None, [], "r", source="model", children=[{"title": "a", "body": "- [ ] talents change (oren2/talents.js)\n- [ ] b works (tools/b2.py)"}, {"title": "b", "body": "- [ ] c works (tools/c2.py)\n- [ ] the general line, no file named"}])
ok, why = G.verify(mp, c); check("a model SPLIT still goes the old way (no blocked-split rules)", ok, why)

print("\n".join("FAIL " + f for f in fails) if fails else "OK split_blocked: every class, every refusal, the run, the undo")
sys.exit(1 if fails else 0)
