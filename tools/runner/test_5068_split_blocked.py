"""#5068 (g): the groomer splits blocked tasks (split_blocked.py). Run: python3 tools/runner/test_5068_split_blocked.py
A fake backlog with EVERY class and every refusal; it fails with the list of wrong decisions. A fake GitHub, proposer and reviewer (groom_fake): never the real gh, model or owner channel."""
import json, os, sys, tempfile, types
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
if not os.environ.get("GITHUB_ACTIONS") and "runner" not in sys.modules:     # this PC: churn.py imports runner (7000 lines, the real tick); a tiny stand-in keeps this test pure. CI runs the real one.
    sys.modules["runner"] = types.SimpleNamespace(RUNS=Path(os.environ["RUNNER_RUNS"]), REPO="test/test")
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
    T(3, "Blocked by: #1\nFiles: tools/z.py\n" + pts("z (tools/z.py)", "z2 (tools/z.py)")),                                                # drop: no file in common, text does not name #1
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
    T(29, "Blocked by: #1\nFiles: tools/p.py\n## Acceptance\n- [ ] p (tools/p.py)\nloose prose line inside the list\n- [ ] p2 (tools/p.py)\n"),  # leave... drop (no file shared): it has an irregular list but a drop does not need to parse it
    T(30, "Blocked by: #1\nFiles: oren2/talents.js, tools/s30.py\nSee also tools/s30.py in the text.\n" + pts("t (oren2/talents.js)", "s (tools/s30.py)")),  # split candidate refused: a file is named outside the Acceptance and Files lines
    T(31, "Blocked by: #1\nFiles: tools/z.py\n" + pts("z (tools/z.py)", "z2 (tools/z.py)"), labels=LAB + ("someday",)),                         # leave: shelf
    T(32, "Blocked by: #1\nFiles: oren2/talents.js, tools/b.py\n" + pts("t (oren2/talents.js)"), title="Batch: tidy"),                      # leave: a batch
]
WORLD = {"flow": {}, "runs": {"11": {"state": "running"}}}
EXPECT = {2: "split", 3: "drop", 23: "split", 24: "split", 25: "split", 29: "drop", 30: "split"}      # everything else: leave

def ctx_of(issues, prs=(), world=None):
    gh = FakeGH(issues); K.setup(G, gh, prs=prs, world=world or WORLD)
    c = G.world(NOW); c["fp_of"] = lambda n: c["fp"](c["issues"][n]); return gh, c

pr12 = {"number": 800, "title": "Task 12", "state": "OPEN", "body": "Fixes #12", "headRefName": "lane/12", "closingIssuesReferences": [{"number": 12}], "files": [{"path": "tools/x.py"}]}
gh, c = ctx_of(BACKLOG + [issue(99, state="CLOSED")], prs=[pr12])
got = {n: SB.classify(n, c) for n in c["open"]}
wrong = [f"#{n}: expected {EXPECT.get(n, 'leave')}, got {g['kind']} ({g['why']})" for n, g in sorted(got.items()) if g["kind"] != EXPECT.get(n, "leave")]
check("every class decided as expected: " + "; ".join(wrong), not wrong)
check("a split names the shared and the free files", got[2]["shared"] == ["oren2/talents.js"] and got[2]["free"] == ["tools/b2.py", "tools/c2.py"], got[2])
check("a drop names exactly the wrong blocker", got[3]["blockers"] == [1], got[3])
check("the blocker itself (no blocker) is left", got[1]["kind"] == "leave" and got[1]["why"] == "no open blocker", got[1])
check("a task that blocks others is left with the reason", got[21]["kind"] == "leave" and "wait on it" in got[21]["why"], got[21])
check("the task with a shared built output is a split candidate only through its real shared file", got[25]["shared"] == ["oren2/talents.js"] and got[25]["free"] == ["tools/h25.py"], got[25])

# ---------- the proposals: at most 2 splits, drops, the refused ones listed ----------
props, info = SB.proposals(c)
kinds = {p["issue"]: p["kind"] for p in props}
check("proposals: the 2 first cuttable splits and both drops (23 and 24 cannot be cut, 30 waits for the cap)", sorted(kinds.items()) == [(2, "blocked-split"), (3, "blocked-drop"), (25, "blocked-split"), (29, "blocked-drop")], kinds)
check("proposals: the cap of 2 splits is never passed", sum(1 for v in kinds.values() if v == "blocked-split") <= SB.MAX_SPLITS, kinds)
check("candidates counted", info["candidates"] == len(EXPECT), info)
ref = dict(info["refused"])
check("a file on both sides moves its line back, nothing is free: refused (23)", 23 in ref and "names only files" in ref[23], ref)
check("a candidate with no free Acceptance line is refused (24)", 24 in ref and "names only files" in ref[24], ref)
check("a file named outside the Acceptance and Files lines refuses (30)", SB.plan_split(c["issues"][30], got[30])[0] is None and "outside" in SB.plan_split(c["issues"][30], got[30])[1], SB.plan_split(c["issues"][30], got[30]))
check("an Acceptance list with a loose line cannot be split (29 as a split)", SB.parse_body(c["issues"][29]["body"])[0] is None)
P = {p["issue"]: p for p in props}
sp = P[2]; free, rem = sp["children"]
check("the split: source script, action SPLIT, exactly 2 parts", sp["source"] == "script" and sp["action"] == "SPLIT" and len(sp["children"]) == 2)
check("free part: names no file of the blocker", not (SB.all_files(free["body"] + free["title"]) & {"oren2/talents.js", "tools/a.py"}), free["body"])
check("free part: its own Files line, the b and c lines, no Blocked-by, ready", "Files: tools/b2.py, tools/c2.py" in free["body"] and "b works" in free["body"] and "c works" in free["body"] and "Blocked by" not in free["body"] and free["ready"] is True, free)
check("remainder: keeps the Blocked-by line, the talents line and the file-less line", free["body"] != rem["body"] and rem["body"].startswith("Blocked by: #1") and "talents change" in rem["body"] and "the general line" in rem["body"] and "Files: oren2/talents.js\n" in rem["body"], rem["body"])
check("both parts keep the shared text lines (If never done)", "If never done: x" in free["body"] and "If never done: x" in rem["body"])
check("every Acceptance line in exactly one part", SB._count(G.points(c["issues"][2]["body"])) == SB._count(G.points(free["body"]) + G.points(rem["body"])))
ok, why = G.verify(sp, c); check("the deterministic check accepts the good split", ok, why)
dp = P[3]; ok, why = G.verify(dp, c)
check("the drop: REWRITE of the body without the number, nothing else changed", ok and dp["action"] == "REWRITE" and "Blocked by" not in dp["new_text"] and "z2 (tools/z.py)" in dp["new_text"], (ok, why, dp["new_text"]))

# ---------- every refusal of the deterministic check ----------
def bad(name, mutate, want, key="split"):
    p = json.loads(json.dumps(P[2] if key == "split" else P[3])); mutate(p)
    ok, why = G.verify(p, c)
    check(f"refused for the right reason: {name}", not ok and want in why, why)
bad("the free part names a file of the blocker", lambda p: p["children"][0].update(body=p["children"][0]["body"] + "- [ ] more (oren2/talents.js)\n"), "names a file of the blocker")
bad("an Acceptance line of the original is lost", lambda p: p["children"][0].update(body=p["children"][0]["body"].replace("- [ ] c works (tools/c2.py)\n", "")), "Acceptance point")
bad("an Acceptance line is in both parts", lambda p: p["children"][1].update(body=p["children"][1]["body"] + "- [ ] b works (tools/b2.py)\n"), "exactly one part")
bad("a part has no Acceptance line", lambda p: (p["children"][1].update(body=p["children"][1]["body"] + "- [ ] b works (tools/b2.py)\n- [ ] c works (tools/c2.py)\n"), p["children"][0].update(body="Files: tools/b2.py\n\n## Acceptance\n")), "no Acceptance line")
bad("a part has no Files line", lambda p: p["children"][1].update(body="\n".join(l for l in p["children"][1]["body"].splitlines() if not l.startswith("Files:")) + "\n"), "Files line")
bad("the free part keeps a Blocked-by line", lambda p: p["children"][0].update(body="Blocked by: #1\n" + p["children"][0]["body"]), "Blocked-by line")
bad("the remainder lost its Blocked-by line", lambda p: p["children"][1].update(body=p["children"][1]["body"].replace("Blocked by: #1\n", "")), "does not keep")
bad("the remainder blocks on a wrong number", lambda p: p["children"][1].update(body=p["children"][1]["body"].replace("#1", "#9")), "does not keep")
bad("both parts name the same file", lambda p: p["children"][1].update(body=p["children"][1]["body"].replace("Files: oren2/talents.js", "Files: oren2/talents.js, tools/b2.py")), "same file")
bad("three parts", lambda p: p["children"].append({"title": "x", "body": "- [ ] x"}), "exactly 2")
bad("one part", lambda p: p["children"].pop(), "2 to 4")
bad("the proposal names another blocker than the task has", lambda p: p.update(blockers=[1, 9]), "changed")
bad("a drop that changes more than the number", lambda p: p.update(new_text=p["new_text"] + "\nextra"), "more than", key="drop")
bad("a drop on a task whose files are shared", lambda p: p.update(issue=4), "", key="drop")
# the facts changed between the proposal and the check: the task got an open PR / a label / is running now
for what, mut in (("an open PR", lambda cc: cc["prs_open"].update({2: [801]})), ("running", lambda cc: cc["running"].add(2)), ("an owner label", lambda cc: cc["issues"][2]["labels"].append("owner-order")),
                  ("another task now waits on it", lambda cc: cc["blockers"].update({40: [2]}))):
    gh_, c2 = ctx_of(BACKLOG, prs=[pr12]); mut(c2); ok, why = G.verify(json.loads(json.dumps(P[2])) | {"issue": 2}, c2)
    check(f"refused: facts changed ({what})", not ok, why)

# ---------- the run: shadow, off, on; the daily line; the apply; the undo ----------
def run_with(mode="on", flag="on", issues=BACKLOG, review=None, prs=(pr12,), runs=None, create=False):
    gh = FakeGH(issues); K.flags(groom=mode, split_blocked=flag, board_rules="off")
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
check("groom shadow: proposals are logged as would-be, nothing written to GitHub", rec.get("sb", {}).get("proposed", 0) >= 3 and rec["sb"]["would"] >= 1 and not gh.writes() and not K.FILED, rec)
would = [json.loads(l) for l in (Path(r) / G.WOULD).read_text(encoding="utf-8").splitlines()] if (Path(r) / G.WOULD).exists() else []
check("groom shadow: the would-be lines say the kind and the blockers", any(w.get("kind") == "blocked-split" and w.get("blockers") == [1] for w in would), would)
gh, rec, r = run_with(review=K.reject_all)
check("the second Opus check rejects: nothing changes, counted as refused", not gh.writes() and not K.FILED and rec["sb"]["applied"] == 0 and rec["sb"]["refused"] >= 1, rec)
gh, rec, r = run_with(create=True)
sb = rec.get("sb") or {}
check("on: candidates, split, block dropped, refused are counted", sb.get("candidates") == len(EXPECT) and sb.get("split") == 2 and sb.get("unblocked") == 2 and sb.get("refused", 0) >= 2, rec)
check("on: the parent is closed, two parts filed per split", gh.issues[2]["state"] == "CLOSED" and gh.issues[25]["state"] == "CLOSED" and len(K.FILED) == 4, [(k, i["state"]) for k, i in gh.issues.items() if k in (2, 25)])
free_k, rem_k = 9001, 9002
check("on: the free part is ready-for-agent, keeps P level and model labels", {"ready-for-agent", "P2", "model:sonnet", "effort:medium", "pack"} <= set(gh.issues[free_k]["labels"]), gh.issues[free_k]["labels"])
check("on: the parent number is taken off the free part's Blocked-by (intake had added it)", "Blocked by" not in gh.issues[free_k]["body"], gh.issues[free_k]["body"])
check("on: the remainder keeps Blocked by #1", "Blocked by: #1" in gh.issues[rem_k]["body"] and "ready-for-agent" in gh.issues[rem_k]["labels"], gh.issues[rem_k])
check("on: the drop edited the body (no Blocked-by) and the Acceptance is unchanged", "Blocked by" not in gh.issues[3]["body"] and G.points(gh.issues[3]["body"]) == G.points(BACKLOG[2]["body"]), gh.issues[3]["body"])
check("on: ONE comment with the marker, the reason and the undo on a dropped block", sum(1 for x in gh.issues[3]["comments"] if "(groomer)" in x["body"] and "was dropped" in x["body"] and "Undo" in x["body"]) == 1, gh.issues[3]["comments"])
check("on: tasks that must be left are untouched", all(gh.issues[n]["state"] == "OPEN" and gh.issues[n]["body"] == next(i for i in BACKLOG if i["number"] == n)["body"] for n in (4, 5, 6, 7, 8, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 24, 27, 28, 31, 32)), None)
check("on: the daily line carries candidates, split, refused", "split-blocked: candidates" in G.status(NOW, r) and "split 2" in G.status(NOW, r) and "refused" in G.status(NOW, r), G.status(NOW, r))
# undo: the parts close, the parent comes back exactly, the drop comes back
res = GA.undo(run=rec["run"], gh=gh, runs=r)
check("undo: the parts are closed again", all(gh.issues[k]["state"] == "CLOSED" for k in (9001, 9002, 9003, 9004)), res)
check("undo: the parents are open with their exact old text", all(gh.issues[n]["state"] == "OPEN" and gh.issues[n]["body"] == next(i for i in BACKLOG if i["number"] == n)["body"] for n in (2, 25)), res)
check("undo: the dropped Blocked-by line is back", gh.issues[3]["body"] == BACKLOG[2]["body"], gh.issues[3]["body"])
check("undo: every undo step ok", all(ok for _, ok, _ in res), res)
# a part that cannot be filed: the part already filed is closed again, nothing is left twice
gh = FakeGH(BACKLOG); K.flags(groom="on", split_blocked="on", board_rules="off"); K.FILED.clear()
r2 = K.setup(G, gh, prs=[pr12], root=Path(tempfile.mkdtemp()), world=WORLD); G._write(Path(r2) / "governor.json", {"lanes": 1})
seq = []
def file_half(title, body, labels):
    k = 9100 + len(seq); seq.append(k)
    if len(seq) == 2: return None
    gh.issues[k] = issue(k, title=title, body=body, labels=labels); return k
G.IO["file_issue"] = file_half
c3 = G.world(NOW); c3["fp_of"] = lambda n: c3["fp"](c3["issues"][n])
pp = SB.proposals(c3)[0]; one = next(p for p in pp if p["issue"] == 2); one["group"] = "ordinary"; one["fp"] = c3["fp_of"](2)
res = GA.apply(one, c3, "run-x", NOW, r2, gh=gh)
check("a half-filed split: refused, the filed part is closed, the parent stays open", not res["ok"] and gh.issues[2]["state"] == "OPEN" and gh.issues[9100]["state"] == "CLOSED", (res, gh.issues[2]["state"]))

# ---------- the old SPLIT path of the model is untouched ----------
mp = G.proposal(2, "SPLIT", None, [], "r", source="model", children=[{"title": "a", "body": "- [ ] talents change (oren2/talents.js)\n- [ ] b works (tools/b2.py)"}, {"title": "b", "body": "- [ ] c works (tools/c2.py)\n- [ ] the general line, no file named"}])
ok, why = G.verify(mp, c); check("a model SPLIT still goes the old way (no blocked-split rules)", ok, why)

print("\n".join("FAIL " + f for f in fails) if fails else "OK split_blocked: every class, every refusal, the run, the undo")
sys.exit(1 if fails else 0)
