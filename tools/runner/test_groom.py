"""#4345 part 3A (design 16, as changed by D1-D3) + undo (rule 15) + the read-only guard + mode off. Run: python3 tools/runner/test_groom.py
A fake GitHub (groom_fake.FakeGH), a fake proposer and a fake reviewer; never the real gh, model or owner channel (OREN_TEST)."""
import json, os, sys, tempfile
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import groom as G, groom_apply as GA, groom_review as GR, hygiene_log as HL, groom_fake as K
from groom_fake import NOW, issue, FakeGH, line, merged_pr

fails = []
def check(name, ok, extra=""):
    if not ok: fails.append(name + (": " + str(extra)[:300] if extra else ""))

ROOT = Path(tempfile.mkdtemp(prefix="groom-root-"))
(ROOT / "tools/runner").mkdir(parents=True)
(ROOT / "tools/runner/net.py").write_text("def fetch():\n    for attempt in range(3):\n        # retry with backoff, then self-heal by reconnecting\n        pass\n", encoding="utf-8")
(ROOT / "tools/runner/x.py").write_text("a = 1\nb = 2\n", encoding="utf-8")

G.CHECKED_MIN = 0                                   # #4715: the older tests run with the gate open; the gate has its own section at the end

def run_with(issues, decisions="", prs=(), stage="nightly", mode="on", review=None, events=(), world=None, week=None, tokens=0, runs=None):
    gh = FakeGH(issues); K.flags(groom=mode)
    seen = []
    def propose(t): seen.append(t); return True, decisions, 1000
    r = K.setup(G, gh, prs=prs, propose=propose, review=review, root=ROOT, events=events, world=world, week=week, tokens=tokens, runs=runs)
    rec = G.run(stage, NOW, r)
    return gh, rec, r, seen

# ---- mode off: nothing runs, no GitHub write ----
gh, rec, r, seen = run_with([issue(1)], line(issue=1, action="CLOSE", rule=1, evidence=[{"type": "pr", "ref": 5}]), prs=[merged_pr(5, 1)], mode="off")
check("off: nothing runs", rec["line"] == "off" and not seen and not gh.calls, (rec, gh.calls))
check("off: the watchdog step does nothing", G.tick(NOW, r) is None and not gh.calls)
check("off: no action log", not HL.read(0, Path(r) / HL.NAME))

# ---- the read-only guard: the session can only read; its only output is the decisions file ----
cmd = G.flags()
check("only read tools", cmd[cmd.index("--tools") + 1] == "Read,Grep,Glob", cmd)
dis = cmd[cmd.index("--disallowedTools") + 1:]
import playlog
home = G._read_deny(Path(playlog.HOME) / "**")
check("the private data folder is never readable (#786)", home in dis and home.startswith("Read(//") and home.endswith("/**)"), (home, dis))
check("every write tool is disallowed", all(t in dis for t in ("Edit", "Write", "NotebookEdit", "Bash", "Agent")), dis)
for tool, inp in (("Edit", {}), ("Write", {}), ("NotebookEdit", {}), ("Agent", {}), ("Bash", {"command": "gh issue close 5"}), ("Bash", {"command": "git commit -m x"}),
                  ("Bash", {"command": "gh issue comment 5 --body x"}), ("WebFetch", {}), ("PowerShell", {"command": "rm x"})):
    check(f"the guard refuses {tool} {inp.get('command', '')}", G.refuses(tool, inp))
check("the guard lets Read, Grep, Glob through", not any(G.refuses(t, {}) for t in ("Read", "Grep", "Glob")))
import owner_order
check("the proposer prompt carries the read-only mark first", G.prompt("x").startswith(owner_order.LANE_A_MARK))
check("the reviewer prompt carries the read-only mark first", GR.prompt([("r0", "x")]).startswith(owner_order.LANE_A_MARK))
gh, rec, r, seen = run_with([issue(1), issue(2)], "note\n" + line(issue=2, action="IMPORTANCE", importance="low", reason="only untidy") + "\nnot json")
dec = list((Path(r) / "groom").glob("*.decisions.jsonl"))
check("the decisions file is the session's output", len(dec) == 1 and json.loads(dec[0].read_text(encoding="utf-8").splitlines()[0])["issue"] == 2, dec)
check("no GitHub write but through apply of a confirmed action", all(c[0][1] in ("view", "list", "edit", "comment") for c in gh.calls) and rec["applied"] == 1, (gh.calls, rec))

# ---- the packet: one line per open issue, full text only in scope; the weekly pass reads all open bodies ----
iss = [issue(n, title=f"Follow-up: thing {n}", body=f"## Acceptance\n- [ ] body-of-{n} (test.py)\n") for n in range(10, 16)]
gh = FakeGH(iss); K.setup(G, gh, root=ROOT)
ctx = G.world(NOW); ctx["fp_of"] = lambda n: ctx["fp"](ctx["issues"][n])
pk = G.packet(ctx, [11], "nightly", {})
check("one line per open issue", all(f"#{n} [" in pk for n in range(10, 16)), pk[:400])
check("full text only for the scope", "body-of-11" in pk and "body-of-12" not in pk)
pkw = G.packet(ctx, G.scope_for("weekly", ctx, {}), "weekly", {})
check("weekly: all open bodies", all(f"body-of-{n}" in pkw for n in range(10, 16)))

# ---- the decisions schema: bad lines, other issues, unknown actions and medium confidence are never applied ----
ps = G.parse_decisions("\n".join([line(issue=1, action="CLOSE", rule=1), line(issue=99, action="CLOSE"), line(issue=1, action="EXPLODE"), "{bad json", line(issue=2, action="RUN")]), {1, 2})
check("only valid lines in scope", [(p["issue"], p["action"]) for p in ps] == [(1, "CLOSE")], ps)
gh, rec, r, _ = run_with([issue(1)], line(issue=1, action="CLOSE", rule=1, confidence="medium", evidence=[{"type": "pr", "ref": 5}]), prs=[merged_pr(5, 9)])
check("medium confidence is a watch list only", rec["applied"] == 0 and gh.issues[1]["state"] == "OPEN", rec)
gh, rec, r, _ = run_with([issue(1)], decisions="", review=lambda t, e: (False, "timeout", 0))
check("bad or late output means no action", rec["applied"] == 0 and not gh.writes())

# ---- fix (e): the proof rules run first, by script; the AI sees only what is left ----
gh, rec, r, seen = run_with([issue(1), issue(2)], "", prs=[merged_pr(5, 1)])
check("rule 1 by script: a merged PR that fixes it closes it (after the reviewer)", gh.issues[1]["state"] == "CLOSED" and rec["applied"] == 1, rec)
check("the AI checks only what is left", seen and "SCOPE (you may propose only for these): 2" in seen[0], seen[0][:300] if seen else "")
gh, rec, r, _ = run_with([issue(1, title="Follow-up: same words"), issue(3, title="Follow-up: same words")], "")
check("rule 2 by script: an exact twin, the older survives", gh.issues[3]["state"] == "CLOSED" and gh.issues[1]["state"] == "OPEN")
gh, rec, r, _ = run_with([issue(20, title="Batch: three things", body="Members: #21 #22\n## Acceptance\n- [ ] all"), issue(21, state="CLOSED"), issue(22, state="CLOSED")], "")
check("a batch with no open member closes", gh.issues[20]["state"] == "CLOSED", rec)

# ---- the evidence check: never trusts a claim ----
for name, ev, rule in (("a PR that is not merged", [{"type": "pr", "ref": 777}], 1), ("a quote not in the issue", [{"type": "quote", "ref": "words that are nowhere in this issue text"}], 4),
                       ("a file that does not exist", [{"type": "file", "ref": "tools/runner/nothere.py:3"}], 16), ("a line past the end", [{"type": "file", "ref": "tools/runner/x.py:99"}], 16)):
    gh, rec, r, _ = run_with([issue(1)], line(issue=1, action="CLOSE", rule=rule, evidence=ev, need="N3"))
    check(f"evidence check drops {name}", gh.issues[1]["state"] == "OPEN" and rec["dropped"], rec)
gh, rec, r, _ = run_with([issue(1)], line(issue=1, action="CLOSE", rule=7, evidence=[{"type": "quote", "ref": "## Acceptance - [ ] the thing is tidy"}]))
check("fix (c): rule 7 with no quote from the code keeps the task", gh.issues[1]["state"] == "OPEN" and "fix (c)" in json.dumps(rec["dropped"]), rec["dropped"])
gh, rec, r, _ = run_with([issue(1)], line(issue=1, action="CLOSE", rule=7, evidence=[{"type": "quote", "ref": "tools/runner/net.py:3", "text": "retry with backoff, then self-heal by reconnecting"}]))
check("rule 7 with a quoted retry from the code closes", gh.issues[1]["state"] == "CLOSED", rec["dropped"])

# ---- fix (b): no harm shown (H0) never closes by itself; N3 = cosmetic only ----
gh, rec, r, _ = run_with([issue(1)], line(issue=1, action="CLOSE", rule=5, harm="H0", evidence=[{"type": "alarm", "ref": "CLEARED-RULE"}]))
check("H0 goes to the shelf, not closed", gh.issues[1]["state"] == "OPEN" and G.SHELF in gh.issues[1]["labels"], (gh.issues[1], rec["dropped"]))
gh, rec, r, _ = run_with([issue(1, body="## Acceptance\n- [ ] the button text reads better in the log line\n")], line(issue=1, action="CLOSE", rule=4, harm="H0", need="N3", evidence=[{"type": "quote", "ref": "the button text reads better in the log line"}]))
check("H0 + N3 (cosmetic only, rule 4) closes", gh.issues[1]["state"] == "CLOSED", rec["dropped"])
gh, rec, r, _ = run_with([issue(1, labels=("owner-order", "pack", "P1"))], line(issue=1, action="CLOSE", rule=5, harm="H0", evidence=[{"type": "alarm", "ref": "CLEARED-RULE"}]))
check("an owner's H0 task is listed as unsure, nothing changes", gh.issues[1]["state"] == "OPEN" and not gh.writes() and "UNSURE" in json.dumps(rec["dropped"]), rec["dropped"])

# ---- the live re-read: running, a new PR, a role touch in 2 h, changed facts = skip ----
ok_close = line(issue=1, action="CLOSE", rule=1, evidence=[{"type": "pr", "ref": 5}])
gh, rec, r, _ = run_with([issue(1, labels=("creator:followup", "pack", "in-progress"))], ok_close, prs=[merged_pr(5, 9)])
check("D6: a running task is never touched", gh.issues[1]["state"] == "OPEN" and not gh.writes())
gh, rec, r, _ = run_with([issue(1, comments=[{"body": "worker note", "createdAt": K.iso(NOW - 600)}])], ok_close, prs=[merged_pr(5, 9)])
check("a role touch in the last 2 hours skips", gh.issues[1]["state"] == "OPEN" and "2 hours" in json.dumps(rec["dropped"]), rec["dropped"])
class Moving(FakeGH):
    def __call__(self, argv, input=None):
        if argv[1] == "view": self.issues[1]["body"] = "changed meanwhile"
        return super().__call__(argv, input)
gh = Moving([issue(1)]); K.flags(groom="on"); r = K.setup(G, gh, prs=[merged_pr(5, 9)], propose=lambda t: (True, ok_close, 10), root=ROOT)
rec = G.run("nightly", NOW, r)
check("a changed fingerprint skips", gh.issues[1]["state"] == "OPEN" and "changed" in json.dumps(rec["dropped"]), rec["dropped"])

# ---- one comment with the marker, the evidence and the undo; one action log line; no owner card on an ordinary task ----
K.TOLD.clear(); K.ALARMS.clear()
gh, rec, r, _ = run_with([issue(1)], ok_close, prs=[merged_pr(5, 9)])
cm = gh.issues[1]["comments"]
check("one comment with marker, evidence and undo", len(cm) == 1 and "(groomer)" in cm[0]["body"] and "pr 5" in cm[0]["body"] and "Undo" in cm[0]["body"], cm)
ent = [e for e in HL.read(0, Path(r) / HL.NAME) if e.get("kind")]
check("one action log line with a snapshot", len(ent) == 1 and ent[0]["source"] == "groomer" and ent[0]["undo"]["snap"]["1"]["state"] == "OPEN", ent)
check("D1/ordinary: applied alone, no owner card or message", not K.ALARMS and not K.TOLD and gh.issues[1]["state"] == "CLOSED")
check("rule 15: a ready restore script for the run", (Path(r) / "groom_restore" / f"{rec['run']}.sh").exists())

# ---- D1: merges, edits text and changes priority ----
body2 = "## Acceptance\n- [ ] the lane count shows (test_panel.py)\n"
t_body = "## Acceptance\n- [ ] the panel loads (test_panel.py)\n"
mi = line(issue=31, action="MERGE-INTO", target=30, new_text=t_body + "- [ ] the lane count shows (test_panel.py)\n", evidence=[{"type": "issue", "ref": 30}])
gh, rec, r, _ = run_with([issue(30, body=t_body + "tools/runner/panel.py", labels=("creator:agent", "pack", "sub:panel")), issue(31, body=body2 + "tools/runner/panel.py", labels=("creator:agent", "pack", "sub:panel"))], mi)
check("D1: merge into a survivor with every point", gh.issues[31]["state"] == "CLOSED" and "lane count" in gh.issues[30]["body"], rec["dropped"])
lost = line(issue=31, action="MERGE-INTO", target=30, new_text=t_body, evidence=[{"type": "issue", "ref": 30}])
gh, rec, r, _ = run_with([issue(30, body=t_body + "tools/runner/panel.py", labels=("creator:agent", "pack", "sub:panel")), issue(31, body=body2 + "tools/runner/panel.py", labels=("creator:agent", "pack", "sub:panel"))], lost)
check("a merge that loses a point is refused", gh.issues[31]["state"] == "OPEN" and "lost" in json.dumps(rec["dropped"]), rec["dropped"])
gh, rec, r, _ = run_with([issue(1)], line(issue=1, action="REWRITE", new_text="## Acceptance\n- [ ] the thing is tidy (test_x.py): the log has no blank lines\n"))
check("D1: a text rewrite that keeps every point", "no blank lines" in gh.issues[1]["body"], rec["dropped"])
gh, rec, r, _ = run_with([issue(1)], line(issue=1, action="REWRITE", new_text="## Acceptance\n- [ ] something else\n"))
check("a rewrite that drops a point is refused", "something else" not in gh.issues[1]["body"])
gh, rec, r, _ = run_with([issue(1)], line(issue=1, action="PRIORITY", priority="P1", reason="the alarm fires daily", evidence=[{"type": "quote", "ref": "the thing is tidy (test_x.py)"}]))
check("D1: changes priority", "P1" in gh.issues[1]["labels"] and "P2" not in gh.issues[1]["labels"], gh.issues[1]["labels"])
gh, rec, r, _ = run_with([issue(1)], line(issue=1, action="PRIORITY", priority="P0"))
check("never raises to P0", "P0" not in gh.issues[1]["labels"])

# ---- the script decides the group; the groomer's own issues carry creator:groomer ----
check("group by script: owner label", G.group_of(issue(1, labels=("owner-order",))) == "owner")
check("group by script: careful", G.group_of(issue(1, labels=("creator:agent", "express"))) == "careful")
check("group by script: game task of the factory", G.group_of(issue(1, labels=("creator:agent", "area:game"))) == "game")
check("group by script: D5 protected", G.group_of(issue(1, body="rotate the API key in the secret store")) == "protected")
check("group by script: D6 running", G.group_of(issue(1, labels=("creator:agent", "in-progress"))) == "running")
check("fix (d): a part of an owner's epic is his", G.group_of(issue(41, body="Part of #40\n", labels=("creator:agent",)), {40: issue(40, labels=("owner-order",))}) == "owner")
check("fix (d): the whole chain is walked", G.group_of(issue(42, body="Split from #41\n", labels=("creator:agent",)),
      {41: issue(41, body="Part of #40", labels=("creator:agent",)), 40: issue(40, labels=("owner-order",))}) == "owner")
check("fix (d): an unknown parent counts as his", G.group_of(issue(43, body="Part of #12345\n", labels=("creator:agent",)), {}) == "owner")
args = GA.file_args("t", "b", ["P2", "creator:followup"], False)
check("the groomer's parts and root causes carry creator:groomer", args[args.index("--creator") + 1] == "groomer" and "creator:followup" not in args, args)

# ---- caps (design 4.6): above a cap the rest is listed; one action per issue per 7 days; one automatic close per life ----
many = [issue(100 + k, title=f"Follow-up: item {k}") for k in range(25)]
gh, rec, r, _ = run_with(many, "", prs=[merged_pr(500 + k, 100 + k) for k in range(25)])
rec2 = G.run("nightly", NOW + 60, r)
check("at most 20 closes a day, the rest listed", rec["applied"] + rec2["applied"] == 20
      and sum("cap" in d.get("why", "") for d in rec["dropped"] + rec2["dropped"]) == 5, (rec, rec2))
runs1 = tempfile.mkdtemp(prefix="groom-runs-")
gh, rec, r, _ = run_with([issue(1)], line(issue=1, action="IMPORTANCE", importance="low", reason="untidy"), runs=runs1)
gh2 = FakeGH([issue(1)]); K.setup(G, gh2, propose=lambda t: (True, line(issue=1, action="PRIORITY", priority="P3", reason="x"), 1), root=ROOT, runs=runs1)
st = G._read(Path(runs1) / G.STATE, {}); st["judged"] = {}; G._write(Path(runs1) / G.STATE, st)
rec2 = G.run("nightly", NOW + 3600, runs1)
check("one action per issue per 7 days", "7 days" in json.dumps(rec2["dropped"]) and "P3" not in gh2.issues[1]["labels"], rec2["dropped"])
runs2 = tempfile.mkdtemp(prefix="groom-runs-")
gh, rec, r, _ = run_with([issue(1)], ok_close, prs=[merged_pr(5, 9)], runs=runs2)
gh.issues[1]["state"] = "OPEN"
K.setup(G, gh, prs=[merged_pr(5, 9)], propose=lambda t: (True, ok_close, 1), root=ROOT, runs=runs2)
st = G._read(Path(runs2) / G.STATE, {}); st["judged"] = {}; G._write(Path(runs2) / G.STATE, st)
rec2 = G.run("nightly", NOW + 8 * 86400, runs2)
check("one automatic close per issue for its life", gh.issues[1]["state"] == "OPEN" and "whole life" in json.dumps(rec2["dropped"]), rec2["dropped"])

# ---- rules ----
gh, rec, r, _ = run_with([issue(1, labels=("creator:agent", "pack", "P3"), age=20 * 86400)], line(issue=1, action="CLOSE", rule=6, harm="H1"))
check("rule 6: low priority, not started in 2 weeks", gh.issues[1]["state"] == "CLOSED", rec["dropped"])
gh, rec, r, _ = run_with([issue(1, labels=("creator:agent", "pack", "P3"), age=20 * 86400)], line(issue=1, action="CLOSE", rule=6, harm="H1"), events=[{"issue": 1, "event": "start", "ts": NOW - 86400}])
check("rule 6: a task started in 2 weeks stays", gh.issues[1]["state"] == "OPEN")
gh, rec, r, _ = run_with([issue(1, age=5 * 86400), issue(2, labels=("owner-decision",), age=86400)], line(issue=1, action="CLOSE", rule=8, evidence=[{"type": "issue", "ref": 2}]))
check("rule 8: a newer owner decision", gh.issues[1]["state"] == "CLOSED", rec["dropped"])
gh, rec, r, _ = run_with([issue(1, age=86400), issue(2, labels=("owner-decision",), age=5 * 86400)], line(issue=1, action="CLOSE", rule=8, evidence=[{"type": "issue", "ref": 2}]))
check("rule 8: an older decision does not count", gh.issues[1]["state"] == "OPEN")
gh, rec, r, _ = run_with([issue(1)], line(issue=1, action="CLOSE", rule=16, evidence=[{"type": "alarm", "ref": "CLEARED-RULE"}]))
check("rule 16: an old investigation whose problem is gone today", gh.issues[1]["state"] == "CLOSED", rec["dropped"])
gh, rec, r, _ = run_with([issue(1)], line(issue=1, action="CLOSE", rule=16, evidence=[{"type": "alarm", "ref": "STILL-RAISED"}]))
check("rule 16: still a problem today = keep", gh.issues[1]["state"] == "OPEN")
gh, rec, r, _ = run_with([issue(1, labels=("creator:agent", "area:game"), body="## Acceptance\n- [ ] the word reads clearly\n")], line(issue=1, action="CLOSE", rule=4, need="N3", harm="H1", evidence=[{"type": "quote", "ref": "the word reads clearly"}]))
check("rule 18: rule 4 does not apply to a game task", gh.issues[1]["state"] == "OPEN" and "rule 18" in json.dumps(rec["dropped"]), rec["dropped"])
gh, rec, r, _ = run_with([issue(1, labels=("creator:agent", "area:game"))], ok_close, prs=[merged_pr(5, 9)])
check("rule 18 / D4: a game task proven done is a question, not a close", gh.issues[1]["state"] == "OPEN" and rec["questions"] == 1, rec)
gh, rec, r, _ = run_with([issue(1)], line(issue=1, action="SHELF", rule=13, reason="nice but not now"))
check("rule 13: shelved, not closed; agents skip it", gh.issues[1]["state"] == "OPEN" and G.SHELF in gh.issues[1]["labels"] and G.group_of(gh.issues[1]) == "shelf")
gh, rec, r, _ = run_with([issue(1, labels=("owner-order", "pack"))], line(issue=1, action="SHELF", rule=13, reason="nice but not now"))
check("rule 13: nothing he requested is shelved without asking", G.SHELF not in gh.issues[1]["labels"] and rec["questions"] == 1, rec)
blockers = {k: [1] for k in range(50, 61)}; blockers[1] = []
check("rule 17: helps counts the tasks waiting on it", G.helps(1, blockers) == 11)
check("rule 17: helping 10 others moves up one level", G.importance("low", 11) == "medium" and G.importance("high", 11) == "high" and G.importance("low", 2) == "low")
tb = "## Acceptance\n- [ ] the report has a date (test_r.py)\ntools/runner/report.py\n"
fl = line(issue=71, action="FOLD-LEFTOVER", rule=19, target=70, priority="P1", new_text="## Acceptance\n- [ ] the report has a date (test_r.py)\n- [ ] the report names its source (test_r.py)\n", evidence=[{"type": "issue", "ref": 70}])
gh, rec, r, _ = run_with([issue(70, body=tb, labels=("creator:agent", "pack", "P3")), issue(71, body="## Acceptance\n- [ ] the report names its source (test_r.py)\ntools/runner/report.py\n")], fl)
check("rule 19: a leftover folded into a task on the same subject, which may move up", gh.issues[71]["state"] == "CLOSED" and "names its source" in gh.issues[70]["body"] and "P1" in gh.issues[70]["labels"], rec["dropped"])
st22 = tempfile.mkdtemp(prefix="groom-runs-"); gh = FakeGH([issue(1)])
K.setup(G, gh, prs=[merged_pr(5, 9)], propose=lambda t: (True, ok_close, 1), root=ROOT, runs=st22)
ctx = G.world(NOW); fp = ctx["fp"](ctx["issues"][1]); G._write(Path(st22) / G.STATE, {"kept": {"1": fp}})
rec = G.run("nightly", NOW, st22)
check("rule 22: a task the owner kept is not suggested again unless it changes", gh.issues[1]["state"] == "OPEN" and "rule 22" in json.dumps(rec["dropped"]), rec["dropped"])
gh, rec, r, _ = run_with([issue(1), issue(2, body="Blocked by: #1\n## Acceptance\n- [ ] x"), issue(3, body="Blocked by: #1, #4\n## Acceptance\n- [ ] y"), issue(4)], ok_close, prs=[merged_pr(5, 9)])
check("rule 23: closing releases the tasks that waited on it", "Blocked by" not in gh.issues[2]["body"] and "#1" not in gh.issues[3]["body"] and "#4" in gh.issues[3]["body"], (gh.issues[2]["body"], gh.issues[3]["body"]))
gh, rec, r, seen = run_with([issue(1)], ok_close, week={"week_pct": 95.0, "week_projected": 99.0})
check("rule 24: skipped when the week budget is tight", "tight" in rec["line"] and not seen and not gh.calls, rec)
gh, rec, r, seen = run_with([issue(1)], ok_close, week={})
check("rule 24: an unreadable week counts as tight", "tight" in rec["line"] and not seen)
gh = FakeGH([issue(1)]); K.flags(groom="on"); r = K.setup(G, gh, prs=[merged_pr(5, 9)], propose=lambda t: (True, ok_close, G.RUN_TOKENS + 1), root=ROOT)
rec = G.run("nightly", NOW, r)
check("rule 24: a run over its token limit is cut, its decisions dropped", gh.issues[1]["state"] == "OPEN" and "cut" in rec["line"], rec)
gh, rec, r, seen = run_with([issue(1)], ok_close, tokens=G.CEILING)
check("the daily ceiling stops every model part", "ceiling" in rec["line"] and not seen and G.model_parts_off(NOW))

# rule 25: only changed tasks at night; rule 26: every week a full pass; rule 36: deep chains wait
gh = FakeGH([issue(1), issue(2)]); r = K.setup(G, gh, root=ROOT); ctx = G.world(NOW); ctx["fp_of"] = lambda n: ctx["fp"](ctx["issues"][n])
st = {"judged": {"1": ctx["fp_of"](1), "2": "old"}}
check("rule 25: a task that did not change is not judged again", G.scope_for("nightly", ctx, st) == [2])
check("rule 25: a queued task is judged that night", G.scope_for("nightly", ctx, {**st, "queue": {"1": {"ts": NOW}}}) == [1, 2])
check("rule 26: the weekly pass judges every task", G.scope_for("weekly", ctx, st) == [1, 2])
chain = [issue(1), issue(2, body="Blocked by: #1"), issue(3, body="Blocked by: #2"), issue(4, body="Blocked by: #3"), issue(5, body="Blocked by: #4", labels=("creator:agent", "P1")),
         issue(6, body="Blocked by: #4", labels=("owner-order",))]
gh = FakeGH(chain); K.setup(G, gh, root=ROOT); ctx = G.world(NOW); ctx["fp_of"] = lambda n: ctx["fp"](ctx["issues"][n])
sc = G.scope_for("weekly", ctx, {})
check("rule 36: 3 or more deep waits; P1 and owner tasks are judged", sc == [1, 2, 3, 5, 6], sc)
check("rule 36: a first task that blocks many others is flagged", G.flag_first_blockers(ctx) == [(1, 5)], G.flag_first_blockers(ctx))
K.TOLD.clear()
gh, rec, r, _ = run_with(chain, "", stage="weekly")
check("the first full run reports how many tasks are not needed", any("first full pass" in t for t in K.TOLD) and any("rule 36" in t for t in K.TOLD), K.TOLD)

# ---- review of 5332: an empty weekly run ends at "nothing in scope": no first-pass message, first_full stays unset ----
K.TOLD.clear()
gh, rec, r, seen = run_with([], "", stage="weekly")
_st = json.loads((Path(r) / "groom_state.json").read_text(encoding="utf-8")) if (Path(r) / "groom_state.json").exists() else {}
check("empty weekly run: nothing in scope, no message, first_full unset", rec["line"] == "nothing in scope" and not any("first full pass" in t for t in K.TOLD) and not _st.get("first_full") and not seen, (rec["line"], K.TOLD, _st.get("first_full")))

# ---- #3649 folded in: a released polish list that waits for an open issue gives its lane's slot back ----
pl = lambda n, body, labels: issue(n, title="Polish backlog (pack)", body=body, labels=labels)
stuck = [pl(41, "Blocked by: #43\n- note a", ("pack", "P3", "ready-for-agent")), pl(42, "- note b\n- note c", ("pack", "later")), issue(43, labels=("creator:agent", "pack", "P2"))]
gh, rec, r, seen = run_with(stuck, "", stage="nightly")
check("#3649: the blocked released list gives up the slot (blocked label, no ready-for-agent)", "ready-for-agent" not in gh.issues[41]["labels"] and "blocked" in gh.issues[41]["labels"] and rec["applied"] >= 1, (gh.issues[41]["labels"], rec["dropped"]))
check("#3649: a comment says why and how it comes back", any("#1708" in c["body"] and "(groomer)" in c["body"] for c in gh.issues[41]["comments"]))
check("#3649: the model may not propose it", not G.parse_decisions(line(issue=41, action="RELEASE-SLOT"), {41}))
for name, its in (("not blocked", [pl(41, "- note a", ("pack", "P3", "ready-for-agent"))]), ("running", [pl(41, "Blocked by: #43", ("pack", "ready-for-agent", "in-progress")), issue(43)]),
                  ("blocked by a later issue (done for selection)", [pl(41, "Blocked by: #43", ("pack", "ready-for-agent")), issue(43, labels=("later",))])):
    gh, rec, r, _ = run_with(its, "")
    check(f"#3649: a list that is {name} keeps its slot", "ready-for-agent" in gh.issues[41]["labels"] and not gh.writes(), gh.writes())
import parked
check("#3649: parked does not promote a list set aside as blocked", not parked.polish_due({"state": "OPEN", "title": "Polish backlog (pack)", "labels": ["blocked"]}, [], NOW))
gh, rec, r, _ = run_with(stuck, "")
GA.undo(issue=41, gh=gh, runs=r)
check("#3649: undo gives the slot back exactly", sorted(gh.issues[41]["labels"]) == sorted(stuck[0]["labels"]), gh.issues[41]["labels"])

# ---- rule 14: more than 1 in 10 reopened = closing stops until the rule is fixed ----
runs14 = tempfile.mkdtemp(prefix="groom-runs-")
for k in range(12): HL.log_action("close", 200 + k, "groomer", "x", undo={"action": "CLOSE"}, now=NOW - 3600, path=Path(runs14) / HL.NAME)
K.ALARMS.clear()
iss14 = [issue(200 + k, state="OPEN" if k < 2 else "CLOSED") for k in range(12)] + [issue(1)]
gh, rec, r, _ = run_with(iss14, "", runs=runs14)
check("rule 14: one short line closed, reopened, merged", "closed 12, reopened 2, merged 0" in rec["line"], rec["line"])
check("rule 14: over 1 in 10 reopened stops closing, with one alarm", G._read(Path(runs14) / G.STATE, {}).get("closes_stopped") and any(s == "groom-reopened" for s, _ in K.ALARMS), K.ALARMS)
gh, rec, r, _ = run_with([issue(2)], line(issue=2, action="CLOSE", rule=1, evidence=[{"type": "pr", "ref": 5}]), prs=[merged_pr(5, 9)], runs=runs14)
check("rule 14: while stopped nothing is closed", gh.issues[2]["state"] == "OPEN" and "stopped" in json.dumps(rec["dropped"]), (rec, gh.issues[2]))
G.resume_closes(runs14)
check("rule 14: resume-closes after the fix", not G._read(Path(runs14) / G.STATE, {}).get("closes_stopped"))

# ---- the schedule (D3) and the alarm when the job stops (D7) ----
night = NOW - 8 * 3600 + 3600 * 0                                  # 02:00 Israel on Friday 15 Jan 2027
check("nightly at 02:00 Israel", G.due(night, {}) == "nightly")
check("once a night", G.due(night + 600, {"last_run": {"nightly": night}}) is None)
sat = night + 86400
check("Saturday night is the weekly full pass", G.due(sat, {"last_run": {"nightly": night}}) == "weekly")
check("intake when a task is opened", G.due(NOW, {"last_run": {"nightly": NOW - 3600}}, has_new=True) == "intake")
check("before a worker starts", G.due(NOW, {"last_run": {"nightly": NOW - 3600}}, has_next=True) == "prestart")
check("day stages 30 min apart", G.due(NOW, {"last_run": {"nightly": NOW - 3600, "intake": NOW - 600}}, has_new=True) is None)
check("at most 12 day runs", G.due(NOW, {"last_run": {"nightly": NOW - 3600}, "day_runs": {G.day(NOW): 12}}, has_new=True) is None)
K.ALARMS.clear(); K.flags(groom="on")
gh = FakeGH([issue(1)]); r = K.setup(G, gh, root=ROOT, propose=lambda t: (True, "", 0))
G._write(Path(r) / G.STATE, {"since": NOW - 30 * 3600, "last_finished": NOW - 27 * 3600})
G.tick(NOW, r)
check("D7: no finished run in 26 h raises one alarm", sum(s == "groom-idle" for s, _ in K.ALARMS) == 1, K.ALARMS)
G.tick(NOW + 60, r)
check("D7: once a day", sum(s == "groom-idle" for s, _ in K.ALARMS) == 1)
check("the step never raises", G.tick("not a time", r) is None)
# #5617: a wait on purpose (rule 24, _waiting) raises no idle alarm, and the 26 h count starts over when it ends
K.ALARMS.clear(); tight = {"week_pct": 95.0, "week_projected": 130.0}; calm = {"week_pct": 40.0, "week_projected": 80.0}
r = K.setup(G, FakeGH([issue(1)]), root=ROOT, propose=lambda t: (False, "claude exit 1: down", 0))
G._write(Path(r) / G.STATE, {"since": NOW - 90 * 3600, "last_finished": NOW - 80 * 3600})
idle = lambda: sum(s == "groom-idle" for s, _ in K.ALARMS)
G.IO["week"] = lambda: tight
for h in (0, 30, 60): G.tick(NOW + h * 3600, r)
check("#5617: no idle alarm while the groomer waits on purpose", idle() == 0, K.ALARMS)
G.IO["week"] = lambda: calm
G.tick(NOW + 85 * 3600, r)
check("#5617: the 26 h count starts over when the wait ends", idle() == 0, K.ALARMS)
G.tick(NOW + 87 * 3600, r)
check("#5617: with no wait reason, 26 h without a finished run still alarms", idle() == 1, K.ALARMS)

# ---- undo: one issue, one run, one day restore state, body, labels, hold lines and parts exactly ----
runsu = tempfile.mkdtemp(prefix="groom-runs-")
base = [issue(1, labels=("creator:agent", "pack", "P2")), issue(2, body="Blocked by: #1\n## Acceptance\n- [ ] x"), issue(3, body="## Acceptance\n- [ ] one (a.py)\n- [ ] two (b.py)\n"),
        issue(4), issue(5), issue(6, labels=("creator:agent", "pack", "ready-for-agent")), issue(7, labels=("creator:agent", "pack", "ready-for-agent"))]
before = {i["number"]: (i["state"], i["body"], sorted(i["labels"])) for i in base}
gh = FakeGH(base); K.flags(groom="on"); K.FILED.clear()
dec = "\n".join([ok_close, line(issue=3, action="SPLIT", children=[{"title": "part one", "body": "- [ ] one (a.py)"}, {"title": "part two", "body": "- [ ] two (b.py)"}]),
                 line(issue=4, action="HOLD", target=5, reason="waits for #5"), line(issue=5, action="PRIORITY", priority="P1", reason="r")])
r = K.setup(G, gh, prs=[merged_pr(9, 1)], propose=lambda t: (True, dec, 1), root=ROOT, runs=runsu, world={"flow": {}, "runs": {}})
G._write(Path(runsu) / "governor.json", {"lanes": 1})
rec = G.run("nightly", NOW, runsu)
check("undo setup: close, release, split, hold, priority applied", gh.issues[1]["state"] == "CLOSED" and gh.issues[3]["state"] == "CLOSED" and "groomer hold" in gh.issues[4]["body"] and "P1" in gh.issues[5]["labels"] and len(K.FILED) == 2,
      (rec, [gh.issues[k]["state"] for k in range(1, 6)]))
kids = [9000 + k for k in (1, 2)]
for k in kids: gh.issues[k] = issue(k, title=f"part {k}")
res = GA.undo(issue=1, gh=gh, runs=runsu)
check("undo one issue: state, labels and the released line come back", res and all(ok for _, ok, _ in res) and (gh.issues[1]["state"], gh.issues[1]["body"], sorted(gh.issues[1]["labels"])) == before[1] and gh.issues[2]["body"] == before[2][1], (res, gh.issues[2]["body"]))
check("undo marks the issue immune", 1 in HL.immune(Path(runsu) / HL.NAME))
res = GA.undo(run=rec["run"], gh=gh, runs=runsu)
check("undo one run: the split parts close and the parent comes back exactly", all(ok for _, ok, _ in res) and gh.issues[3]["state"] == "OPEN" and gh.issues[3]["body"] == before[3][1] and all(gh.issues[k]["state"] == "CLOSED" for k in kids), res)
check("undo one run: the hold line goes", gh.issues[4]["body"] == before[4][1] and sorted(gh.issues[5]["labels"]) == before[5][2], gh.issues[4]["body"])
gh2 = FakeGH([issue(6), issue(7)]); K.setup(G, gh2, propose=lambda t: (True, line(issue=6, action="PRIORITY", priority="P1", reason="r") + "\n" + line(issue=7, action="IMPORTANCE", importance="high", reason="r"), 1), root=ROOT, runs=runsu)
G.run("nightly", NOW + 86400, runsu)
n_writes = len(gh2.writes()); dry = GA.undo(day=G.day(NOW + 86400), check=True, gh=gh2, runs=runsu)
check("undo --check lists and changes nothing", len(dry) == 2 and len(gh2.writes()) == n_writes and "P1" in gh2.issues[6]["labels"], dry)
res = GA.undo(day=G.day(NOW + 86400), gh=gh2, runs=runsu)
check("undo one day", len(res) == 2 and sorted(gh2.issues[6]["labels"]) == sorted(issue(6)["labels"]) and not any(l.startswith(G.IMP) for l in gh2.issues[7]["labels"]), (res, gh2.issues[7]["labels"]))
import hygiene_summary as HS
check("the daily summary's undo reaches the groomer's snapshot undo", "groom_apply" in Path(HS.__file__).read_text(encoding="utf-8"))

# ---- review of PR 4516: run() must not write its old copy of groom_state.json over what groom_apply saved (holds, told, rootcause) ----
runss = tempfile.mkdtemp(prefix="groom-runs-"); K.flags(groom="on"); K.TOLD.clear(); K.FILED.clear()
ghs = FakeGH([issue(8), issue(9), issue(10, labels=("creator:agent", "pack", "ready-for-agent")), issue(11, labels=("creator:agent", "pack", "ready-for-agent"))]); step = [0]
def propose_state(t):
    k = step[0]
    if k == 0: return True, line(issue=8, action="HOLD", target=9, reason="waits for #9"), 1
    return True, "\n".join([line(issue=100 + k, action="TELL", text=f"line {k}"), line(issue=100 + k, action="ROOTCAUSE", text=f"cause {k}")]), 1
K.setup(G, ghs, propose=propose_state, root=ROOT, runs=runss, world={"flow": {}, "runs": {}})
G._write(Path(runss) / "governor.json", {"lanes": 1})
G.run("nightly", NOW, runss)
st = G._read(Path(runss) / G.STATE, {})
check("state: a HOLD applied in run() is still in groom_state.json after the run", "8" in (st.get("holds") or {}) and "groomer hold" in ghs.issues[8]["body"], (st, ghs.issues[8]["body"]))
check("state: the run's own keys are written too", st.get("last_run", {}).get("nightly") == NOW and "lock" not in st and (st.get("judged") or {}).get("8"), st)
G._expire_holds(NOW + 71 * 3600, Path(runss), G._read(Path(runss) / G.STATE, {}), {})
check("state: a hold is not removed before 72 h", "groomer hold" in ghs.issues[8]["body"] and "8" in (G._read(Path(runss) / G.STATE, {}).get("holds") or {}))
G._expire_holds(NOW + 73 * 3600, Path(runss), G._read(Path(runss) / G.STATE, {}), {})
check("state: the hold ends by the clock after 72 h (line gone, record gone)", "groomer hold" not in ghs.issues[8]["body"] and not (G._read(Path(runss) / G.STATE, {}).get("holds") or {}), (ghs.issues[8]["body"], G._read(Path(runss) / G.STATE, {})))
for k in range(1, 8):
    step[0] = k; ghs.issues[100 + k] = issue(100 + k, title=f"fresh {k}")
    G.run("nightly", NOW + k * 60, runss)
st = G._read(Path(runss) / G.STATE, {}); dday = G.day(NOW)
check("state: the TELL cap (5 a day) holds across 7 runs", len(K.TOLD) == 5 and (st.get("told") or {}).get(dday) == 5, (len(K.TOLD), st.get("told")))
check("state: the ROOTCAUSE cap (2 a day) holds across 7 runs", len(K.FILED) == 2 and (st.get("rootcause") or {}).get(dday) == 2, (len(K.FILED), st.get("rootcause")))

# ---- #4589: one owner allowance past the week-budget skip ----
tight = {"week_pct": 95.0, "week_projected": 99.0}
ALLOW = "groom_week_allow.json"
r0 = K.setup(G, FakeGH([issue(1)]), prs=[], propose=lambda t: (True, "", 1000), root=ROOT, week=tight)
G.allow_week_skip(NOW, r0)
check("allowance: the file exists after allow", (Path(r0) / ALLOW).exists())
gh = FakeGH([issue(1)]); K.flags(groom="on")
seen = []
r1 = K.setup(G, gh, prs=[], propose=lambda t: (seen.append(t) or (True, "", 1000)), root=ROOT, week=tight)
G.allow_week_skip(NOW, r1)
rec = G.run("nightly", NOW, r1)
check("allowance: the first run goes past the week skip and says so", "tight" not in rec["line"] and rec.get("week_override") == "owner", rec)
check("allowance: it clears itself", not (Path(r1) / ALLOW).exists())
rec2 = G.run("nightly", NOW + 10, r1)
check("allowance: the second run skips again", "tight" in rec2["line"] and not rec2.get("week_override"), rec2)
gh, rec, r, seen = run_with([issue(1)], "", week=tight)
check("allowance: none = old behaviour", "tight" in rec["line"] and not seen, rec)
gh = FakeGH([issue(1)]); K.flags(groom="on")
r3 = K.setup(G, gh, prs=[], propose=lambda t: (True, "", 1000), root=ROOT, week=tight, tokens=G.CEILING)
G.allow_week_skip(NOW, r3)
rec = G.run("nightly", NOW, r3)
check("allowance: the daily ceiling still applies and keeps the allowance", "ceiling" in rec["line"] and (Path(r3) / ALLOW).exists(), rec)

# ---- #4520: non-blocking review notes of PR #4516 ----
BODY = "## Acceptance\n- [ ] x (t.py)\n"
# 1. rule 23 releases only tasks the groomer may touch (not protected, running, shelf, left alone, owner, owner-game)
waits = [issue(1)] + [issue(n, body="Blocked by: #1\n" + BODY, labels=lb) for n, lb in (
    (2, ("owner-order", "pack", "P2")), (3, ("creator:agent", "pack", "in-progress")), (4, ("creator:agent", "pack", G.SHELF)), (5, ("creator:agent", "pack", "P2")),
    (6, ("creator:agent", "standing")), (7, ("owner-order", "area:game", "P2")))]
waits.append(issue(8, body="Blocked by: #1\nrotate the API key in the secret store\n" + BODY, labels=("creator:agent", "pack", "P2")))
gh, rec, r, _ = run_with(waits, ok_close, prs=[merged_pr(5, 9)])
still = [n for n in (2, 3, 4, 6, 7, 8) if "Blocked by: #1" in gh.issues[n]["body"]]
check("#4520 rule 23: only an ordinary task is released; owner, running, shelf, left-alone, game-owner and protected tasks keep their line", gh.issues[1]["state"] == "CLOSED" and still == [2, 3, 4, 6, 7, 8] and "Blocked by" not in gh.issues[5]["body"], (still, rec))

# 2. `--check` is a real dry run: no model session, nothing recorded, scope not marked judged
chk = FakeGH([issue(1), issue(2, title="Follow-up: other words")]); K.flags(groom="on"); K.PROMPTS.clear()
calls = []
r = K.setup(G, chk, propose=lambda t: calls.append("p") or (True, line(issue=2, action="CLOSE", rule=1, evidence=[{"type": "pr", "ref": 5}]), 5), review=lambda t, e: calls.append("r") or K.reject_all(t, e), prs=[merged_pr(5, 1)], root=ROOT)
rec = G.run("nightly", NOW, r, check=True)
runs_files = sorted(p.name for p in Path(r).iterdir())
check("#4520 --check: no model session, no write to GitHub", not calls and not chk.writes() and rec["scope"] == 2, (calls, rec))
check("#4520 --check: no rejection, no question, nothing judged, no state or run log", not any(f in runs_files for f in ("groom_rejections.jsonl", "groom_questions.json", G.STATE, G.RUNLOG)), runs_files)
chk_o = FakeGH([issue(1, labels=("owner-order", "pack", "P2"))]); r = K.setup(G, chk_o, prs=[merged_pr(5, 1)], root=ROOT)
rec = G.run("nightly", NOW, r, check=True)
check("#4520 --check: a question on an owner task is not recorded either", not (Path(r) / "groom_questions.json").exists() and rec["questions"] == 0, rec)

# 3. a SPLIT of an owner or game task: the parts are filed, the parent stays open, the owner is asked before it is closed (D4)
for lbls in (("owner-order", "pack", "P2"), ("creator:agent", "area:game", "P2")):
    K.FILED.clear(); runs_s = tempfile.mkdtemp(prefix="groom-runs-")
    sp = line(issue=1, action="SPLIT", children=[{"title": "part one", "body": "- [ ] one (a.py)"}, {"title": "part two", "body": "- [ ] two (b.py)"}])
    gh, rec, r, _ = run_with([issue(1, labels=lbls, body="## Acceptance\n- [ ] one (a.py)\n- [ ] two (b.py)\n")], sp, runs=runs_s)
    qs = G._read(Path(runs_s) / "groom_questions.json", {})
    check(f"#4520 D4: split of {lbls[0]}: parts filed, parent still open, one question to the owner", len(K.FILED) == 2 and gh.issues[1]["state"] == "OPEN" and "1" in (qs.get("waiting") or {}), (rec, qs, gh.issues[1]["state"]))
    check(f"#4520 D4: split of {lbls[0]}: a question is not a second close", rec["applied"] == 1, rec)
K.FILED.clear()
gh, rec, r, _ = run_with([issue(1, body="## Acceptance\n- [ ] one (a.py)\n- [ ] two (b.py)\n")], sp)
check("#4520 D4: an ordinary task is still split and closed with no question", gh.issues[1]["state"] == "CLOSED" and len(K.FILED) == 2, rec)

# 4a. the owner's "drop N" releases the tasks waiting on N (rule 23)
import owner_classes as OC
runs_d = tempfile.mkdtemp(prefix="groom-runs-")
gh = FakeGH([issue(1, labels=("owner-order", "pack", "P2")), issue(2, body="Blocked by: #1\n" + BODY), issue(3, body="Blocked by: #1, #9\n" + BODY)]); K.flags(groom="on")
K.setup(G, gh, runs=runs_d, root=ROOT)
OC.save(runs_d, {"asked": {"1": {"day": G.day(NOW), "action": "CLOSE"}}})
msg = OC.reply("drop 1", runs_d, NOW, gh)
check("#4520 drop N: closed on his answer and the waiting tasks are released", gh.issues[1]["state"] == "CLOSED" and "Blocked by" not in gh.issues[2]["body"] and "#1" not in gh.issues[3]["body"] and "#9" in gh.issues[3]["body"], (msg, gh.issues[2]["body"]))
ent = [e for e in HL.read(0, Path(runs_d) / HL.NAME) if e.get("issue") == 1]
check("#4520 drop N: the undo snapshot holds the released tasks", ent and {"1", "2", "3"} <= set(ent[0]["undo"]["snap"]), ent)

# 4b. a failed SPLIT logs the parts already filed (so an undo closes them)
runs_f = tempfile.mkdtemp(prefix="groom-runs-"); K.FILED.clear()
gh = FakeGH([issue(1, body="## Acceptance\n- [ ] one (a.py)\n- [ ] two (b.py)\n")]); K.flags(groom="on")
r = K.setup(G, gh, runs=runs_f, root=ROOT); n_f = []
G.IO["file_issue"] = lambda title, body, labels: (n_f.append(1), 7000 + len(n_f))[1] if len(n_f) < 1 else None
res = GA.apply({"issue": 1, "action": "SPLIT", "group": "ordinary", "rule": None, "children": [{"title": "a", "body": "x"}, {"title": "b", "body": "y"}]}, G.world(NOW) | {"fp": lambda i: ""}, "run-x", NOW, runs_f)
ent = [e for e in HL.read(0, Path(runs_f) / HL.NAME) if e.get("issue") == 1]
check("#4520 failed split: not ok, the part already filed is logged for undo", not res["ok"] and ent and ent[0]["undo"]["children"] == [7001] and gh.issues[1]["state"] == "OPEN", (res, ent))

# 4c. the run's token limit counts the reviewer and is checked before the proposer spends
lim = G.RUN_TOKENS
try:
    gh = FakeGH([issue(1)]); K.flags(groom="on"); K.PROMPTS.clear()
    r = K.setup(G, gh, prs=[merged_pr(5, 9)], propose=lambda t: (True, ok_close, 400_000), review=lambda t, e: (True, "CONFIRM r0", 250_000), root=ROOT)
    rec = G.run("nightly", NOW, r)
    check("#4520 token limit: proposer 400k + reviewer 250k is over 600k: cut, nothing applied", gh.issues[1]["state"] == "OPEN" and rec["applied"] == 0 and "cut" in rec["line"] and rec["tokens"] == 650_000, rec)
    G.RUN_TOKENS = 100
    gh = FakeGH([issue(1)]); calls = []
    r = K.setup(G, gh, prs=[merged_pr(5, 9)], propose=lambda t: calls.append(1) or (True, ok_close, 1),
                root=ROOT, world={"flow": {"next_up": [1]}})
    rec = G.run("prestart", NOW, r)
    check("#4520 token limit: a packet that cannot fit is cut before the proposer is called", not calls and "cut" in rec["line"] and gh.issues[1]["state"] == "OPEN", (calls, rec))
finally: G.RUN_TOKENS = lim

# #6274: reviewing the whole backlog would push either scheduled run over 600k.
for stage in ("nightly", "weekly"):
    gh = FakeGH([issue(n) for n in range(1, 23)])
    batches = []

    def propose_batch(text):
        scope_line = next(l for l in text.splitlines() if l.startswith("STAGE:"))
        batch = [int(n) for n in scope_line.rsplit(": ", 1)[1].split(", ")]
        batches.append(batch)
        return True, "\n".join(line(issue=n, action="IMPORTANCE", importance="low", reason="only untidy") for n in batch), 15_000 * len(batch)

    def review_batch(text, effort):
        ok, verdicts, _ = K.confirm_all(text, effort)
        return ok, verdicts, 15_000 * len(verdicts.splitlines())

    r = K.setup(G, gh, propose=propose_batch, review=review_batch, root=ROOT)
    queue = {str(n): {"ts": NOW - n, "why": "test trigger"} for n in range(1, 22)}
    # In a weekly run even a previously judged task must carry over if deferred.
    ctx = G.world(NOW)
    judged = {"22": ctx["fp"](ctx["issues"][22])} if stage == "weekly" else {}
    G._write(r / G.STATE, {"queue": queue, "judged": judged})
    rec = G.run(stage, NOW, r)
    state = G._read(r / G.STATE, {})
    first = [n for b in batches for n in b]      # #6494: the run reads in parts
    n_parts = len(batches)
    check(f"#6274 {stage}: fit proposer and reviewer together, oldest queued first",
          0 < len(first) <= 20 and all(len(b) <= G.PART_TASKS for b in batches)
          and [sorted(b, reverse=True) for b in batches] == [list(range(21, 21 - len(first), -1))[k:k + G.PART_TASKS] for k in range(0, len(first), G.PART_TASKS)]
          and rec["applied"] == len(first) and rec["tokens"] <= G.RUN_TOKENS, (batches, rec))
    deferred = set(range(1, 23)) - set(first)
    check(f"#6274 {stage}: deferred tasks stay queued with their original entries",
          set(state.get("queue", {})) == {str(n) for n in deferred}
          and all(state["queue"][str(n)] == queue[str(n)] for n in deferred - {22})
          and all(state.get("judged", {}).get(str(n)) == judged.get(str(n)) for n in deferred), state)
    rec = G.run("nightly", NOW + 86400, r)
    check(f"#6274 {stage}: the next run judges the deferred tasks",
          set([n for b in batches[n_parts:] for n in b][:len(deferred)]) == deferred and rec["applied"] == len(deferred)
          and not {str(n) for n in deferred} & G._read(r / G.STATE, {}).get("queue", {}).keys(), (batches, rec))

# #6369: a full weekly backlog can have long bodies as well as costly reviews.
def weekly_propose(text):
    scope_line = next(line for line in text.splitlines() if line.startswith("STAGE:"))
    selected = [int(n) for n in scope_line.rsplit(": ", 1)[1].split(", ")]
    decisions = [line(issue=n, action="IMPORTANCE", importance="low", reason="only untidy") for n in selected]
    return True, "\n".join(decisions), 60_000 + len(text) // 3 + 15_000 * len(selected)

def weekly_review(text, effort):
    ok, verdicts, _ = K.confirm_all(text, effort)
    return ok, verdicts, 40_000 + 15_000 * len(verdicts.splitlines())

gh = FakeGH([issue(n, body=("Long acceptance criteria and context. " * 160) + str(n)) for n in range(1, 162)])
r = K.setup(G, gh, propose=weekly_propose, review=weekly_review, root=ROOT)
rec = G.run("weekly", NOW, r)
deferred = G._read(r / G.STATE, {}).get("queue", {})
check("#6369 weekly with long bodies: both passes fit and decisions apply",
      0 < rec["applied"] == rec["scope"] and rec["tokens"] <= G.RUN_TOKENS
      and 0 < len(deferred) == rec.get("deferred") == 161 - rec["scope"], rec)

# 5. rule 36: a task 3 or more deep in a blocked chain waits in every stage, not only the weekly pass
iss36 = [issue(1, age=60), issue(2, body="Blocked by: #1", age=60), issue(3, body="Blocked by: #2", age=60), issue(4, body="Blocked by: #3", age=60),
         issue(5, body="Blocked by: #4", labels=("creator:agent", "P1"), age=60), issue(6, body="Blocked by: #4", labels=("owner-order",), age=60)]
gh = FakeGH(iss36); K.setup(G, gh, root=ROOT); ctx = G.world(NOW); ctx["fp_of"] = lambda n: ctx["fp"](ctx["issues"][n]); ctx["next_up"] = [1, 2, 3, 4, 5, 6]
for stg in ("intake", "prestart", "nightly", "weekly"):
    sc = G.scope_for(stg, ctx, {})
    check(f"#4520 rule 36: {stg} leaves out the task 3 deep (P1 and owner tasks stay)", sc == [1, 2, 3, 5, 6], (stg, sc))

# 6. rule 14 stops on a small sample too (5 closes, over 1 in 10 reopened)
runs5 = tempfile.mkdtemp(prefix="groom-runs-")
for k in range(5): HL.log_action("close", 300 + k, "groomer", "x", undo={"action": "CLOSE"}, now=NOW - 3600, path=Path(runs5) / HL.NAME)
gh, rec, r, _ = run_with([issue(300 + k, state="OPEN" if k < 2 else "CLOSED") for k in range(5)] + [issue(1)], "", runs=runs5)
check("#4520 rule 14: 2 of 5 closes reopened already stops closing", G._read(Path(runs5) / G.STATE, {}).get("closes_stopped"), rec["line"])
runs4 = tempfile.mkdtemp(prefix="groom-runs-")
for k in range(4): HL.log_action("close", 400 + k, "groomer", "x", undo={"action": "CLOSE"}, now=NOW - 3600, path=Path(runs4) / HL.NAME)
gh, rec, r, _ = run_with([issue(400 + k, state="OPEN" if k < 2 else "CLOSED") for k in range(4)] + [issue(1)], "", runs=runs4)
check("#4520 rule 14: under 5 closes is too few to judge", not G._read(Path(runs4) / G.STATE, {}).get("closes_stopped"), rec["line"])

# 7. simplicity: one groom switch, one machine-creator list
import hygiene_flags as HF, creator as CR, intake_cap as IC, world_map as WM, task_class as TC
check("#4520 one switch: no trigger-* or owner-classes flags", not [k for k in HF.FLAGS if k.startswith("trigger-") or k == "owner-classes"], [k for k in HF.FLAGS if k.startswith("trigger-")])
check("#4520 one machine-creator list", IC.MACHINE is CR.MACHINE and WM.MACHINE is CR.MACHINE and TC.MACHINE_CREATORS is CR.MACHINE and "alarm" in CR.MACHINE and "owner" not in CR.MACHINE and "agent" not in CR.MACHINE)

# 8. #4715: the gate is back: no automatic close until 30 checked closes (reviewer-confirmed, listed, not applied); rule 14 is unchanged
G.CHECKED_MIN = 30
ok1 = line(issue=1, action="CLOSE", rule=1, evidence=[{"type": "pr", "ref": 5}])
runsg = tempfile.mkdtemp(prefix="groom-runs-")
gh, rec, r, _ = run_with([issue(1)], ok1, prs=[merged_pr(5, 1)], runs=runsg)
check("#4715 gate: a close below the bar is refused (the issue stays open, listed as checked)", gh.issues[1]["state"] == "OPEN" and rec["applied"] == 0 and G._read(Path(runsg) / G.STATE, {}).get("checked_closes") == 1, rec)
check("#4715 gate: one alarm says the closes wait for the gate", [s for s, _ in K.ALARMS].count("groom-gate") == 1, K.ALARMS)
st = G._read(Path(runsg) / G.STATE, {}); st["checked_closes"] = 30; G._write(Path(runsg) / G.STATE, st)
ok2 = line(issue=2, action="CLOSE", rule=1, evidence=[{"type": "pr", "ref": 6}])
gh, rec, r, _ = run_with([issue(2)], ok2, prs=[merged_pr(6, 2)], runs=runsg)
check("#4715 gate: at 30 checked closes the close is applied", gh.issues[2]["state"] == "CLOSED" and rec["applied"] == 1, rec)
check("#4715 rule 14 unchanged: still over 1 in 10 of at least 5", G.RULE14_MIN == 5)
G.CHECKED_MIN = 0

# 9. #5700: until the close gate passed, intake is log mode (script facts only, no model session); nightly still judges and counts; the daily line shows n/30
G.CHECKED_MIN = 30
runsl = tempfile.mkdtemp(prefix="groom-runs-")
new2 = [issue(1, age=600), issue(2, age=600)]
gh, rec, r, seen = run_with(new2, line(issue=2, action="IMPORTANCE", importance="low"), prs=[merged_pr(5, 1)], runs=runsl, stage="intake")
st = G._read(Path(runsl) / G.STATE, {})
check("#5700 intake before the gate: no model session, no tokens, nothing written", not seen and rec["tokens"] == 0 and rec["applied"] == 0 and not gh.writes() and rec["scope"] == 2, (rec, gh.calls))
would = G._jsonl(Path(runsl) / G.WOULD)
check("#5700 intake before the gate: the script's finding is only logged", [(w["issue"], w["action"]) for w in would] == [(1, "CLOSE")] and rec["shadow"] == 1 and not st.get("checked_closes"), (would, st))
check("#5700 the tasks stay unjudged (nightly reads them) and take no day slot", not st.get("judged") and not st.get("day_runs") and "checked closes 0/30" in rec["line"], (st, rec["line"]))
ran = []; real_run, G.run = G.run, lambda stage, *a, **k: (ran.append(stage), {"scope": 0, "proposed": 0, "applied": 0, "questions": 0, "rejected": 0, "shadow": 0, "line": ""})[1]
G._write(Path(runsl) / G.STATE, {**st, "since": NOW, "last_run": {"nightly": NOW, "intake": NOW - 3600}})
G.tick(NOW, runsl); G.run = real_run
check("#5700 a task already logged does not start intake again", "intake" not in ran, ran)
gh, rec, r, seen = run_with(new2, line(issue=2, action="CLOSE", rule=1, evidence=[{"type": "pr", "ref": 6}]), prs=[merged_pr(6, 2)], runs=runsl)
st = G._read(Path(runsl) / G.STATE, {})
check("#5700 nightly keeps running: the model judges and checked closes add up", seen and st.get("checked_closes") == 1, (rec, st))
check("#5700 the daily summary line shows checked closes n/30", "checked closes 1/30" in G.note(NOW, runsl), G.note(NOW, runsl))
st["checked_closes"] = 30; G._write(Path(runsl) / G.STATE, st)
gh, rec, r, seen = run_with([issue(7, age=600)], line(issue=7, action="IMPORTANCE", importance="low"), runs=runsl, stage="intake")
check("#5700 after the gate passed, intake asks the model and applies again", seen and rec["applied"] == 1, rec)
G.CHECKED_MIN = 0

# ---- #5068 (b): a failed run is never silent (groom_health.py; the pure cases are in test_5068_groom_failed.py) ----
runsf = tempfile.mkdtemp(prefix="groom-runs-"); K.flags(groom="on"); K.ALARMS.clear(); tries = []; alarms5068 = []
ghf = FakeGH([issue(1)])
K.setup(G, ghf, propose=lambda t: (False, "claude exit 1: not logged in", 0), root=ROOT, runs=runsf, world={"flow": {}, "runs": {}})
G.IO["propose_retry"] = lambda t: (tries.append("retry"), (False, "claude exit 1: not logged in", 0))[1]
rec = G.run("nightly", NOW, runsf)
st = G._read(Path(runsf) / G.STATE, {})
check("#5068 b: a failed proposer keeps its reason in the run record", rec["line"].startswith("proposer failed: claude exit 1: not logged in") and rec.get("failed"), rec)
check("#5068 b: a failed proposer is not a finished run (the 26 h idle alarm counts real runs)", not st.get("last_finished"), st)
check("#5068 b: the task the proposer never read is not marked judged", not (st.get("judged") or {}).get("1"), st)
import groom_health as GH5068; LATER = NOW + GH5068.RETRY_S
acts = G.health(NOW, runsf, G.IO["cache"](), lambda n, t: alarms5068.append((n, t)))
check("#5068 b: the first sight of a failure is only noted: the re-run waits RETRY_S (a short outage must not alarm)", acts.get("groom:nightly") == "noted" and not tries and not alarms5068, (tries, alarms5068, acts))
acts = G.health(LATER, runsf, G.IO["cache"](), lambda n, t: alarms5068.append((n, t)))
check("#5068 b: ONE re-run on the fallback model, then ONE alarm with the reason", tries == ["retry"] and len(alarms5068) == 1 and "not logged in" in alarms5068[0][1] and acts.get("groom:nightly") == "alarmed", (tries, alarms5068, acts))
G.health(LATER + 60, runsf, G.IO["cache"](), lambda n, t: alarms5068.append((n, t)))
check("#5068 b: no second re-run and no second alarm for the same episode", tries == ["retry"] and len(alarms5068) == 1, (tries, alarms5068))
G.IO["propose"] = lambda t: (True, "", 0)
G.run("nightly", LATER + 120, runsf)
acts = G.health(LATER + 120, runsf, G.IO["cache"](), lambda n, t: alarms5068.append((n, t)))
check("#5068 b: the next good run clears the episode by itself", acts.get("groom:nightly") == "cleared" and len(alarms5068) == 1, (acts, alarms5068))

# ---- #5704: the target's live text, an undo out of order, a PR opened after the proposal ----
T0, S1, S2 = "## Acceptance\n- [ ] base (t.py)\n", "## Acceptance\n- [ ] one (t.py)\n", "## Acceptance\n- [ ] two (t.py)\n"
def three(): return FakeGH([issue(30, body=T0), issue(31, body=S1), issue(32, body=S2)])
def setup57(gh, prs=()):
    K.flags(groom="on"); r = K.setup(G, gh, prs=prs, root=ROOT); return r, G.world(NOW)
def merge57(n, new_text, action="MERGE-INTO", **kw): return {"issue": n, "action": action, "target": 30, "new_text": new_text, "group": "ordinary", "rule": 2, "reason": "same thing", **kw}
for act in ("MERGE-INTO", "FOLD-LEFTOVER"):
    gh = three(); r, cx = setup57(gh); gh.issues[30]["body"] = T0 + "- [ ] added by hand (t.py)\n"
    res = GA.apply(merge57(31, T0 + "- [ ] one (t.py)\n", act), cx, "r1", NOW, r, gh=gh)
    check(f"#5704 {act}: a target edited since the proposal is skipped, its edit stays", not res["ok"] and "target changed" in res["why"] and "added by hand" in gh.issues[30]["body"] and gh.issues[31]["state"] == "OPEN" and not gh.writes(), res)
    gh = three(); r, cx = setup57(gh)
    res = GA.apply(merge57(31, T0 + "- [ ] one (t.py)\n", act), cx, "r1", NOW, r, gh=gh)
    check(f"#5704 {act}: an unchanged target is rewritten", res["ok"] and gh.issues[30]["body"] == T0 + "- [ ] one (t.py)\n" and gh.issues[31]["state"] == "CLOSED", res)
gh = three(); r, cx = setup57(gh)
app = [GA.apply(merge57(n, "unused", append=s), cx, "r1", NOW, r, gh=gh) for n, s in ((31, "From #31: one"), (32, "From #32: two"))]
check("#5704: two members appended into one survivor both apply (the second on the changed live text)", all(a["ok"] for a in app) and all(x in gh.issues[30]["body"] for x in ("base", "From #31: one", "From #32: two")), (app, gh.issues[30]["body"]))

def ids57(r): return [e for e in HL.read(0, Path(r) / HL.NAME) if e.get("kind")]
body2 = gh.issues[30]["body"]; first, second = ids57(r)
dry = GA.undo(issue=31, check=True, gh=gh, runs=r); n_w = len(gh.writes()); res = GA.undo(issue=31, gh=gh, runs=r)
check("#5704 undo: the older of two folds is refused and names the later entry", not res[0][1] and second["id"] in res[0][2] and "#32" in res[0][2] and gh.issues[30]["body"] == body2 and gh.issues[31]["state"] == "CLOSED" and len(gh.writes()) == n_w, res)
check("#5704 undo --check says the same", not dry[0][1] and second["id"] in dry[0][2], dry)
import hygiene_summary as HS57
ok_, why_ = HS57.undo(first, gh, path=Path(r) / HL.NAME)
check("#5704 undo: the daily summary's undo refuses it too", not ok_ and second["id"] in why_, why_)
one = GA.undo(issue=32, gh=gh, runs=r); check("#5704 undo: the newer fold alone keeps the older section", one[0][1] and "From #31: one" in gh.issues[30]["body"] and "From #32" not in gh.issues[30]["body"], one)
two = GA.undo(issue=31, gh=gh, runs=r); check("#5704 undo: then the older one works", two[0][1] and gh.issues[30]["body"] == T0 and all(gh.issues[n]["state"] == "OPEN" for n in (31, 32)), two)
for how in ("run", "day"):
    gh = three(); r, cx = setup57(gh)
    for n, s in ((31, "From #31: one"), (32, "From #32: two")): GA.apply(merge57(n, "unused", append=s), cx, "r1", NOW, r, gh=gh)
    kw = {"run": "r1"} if how == "run" else {"day": G.day(NOW)}
    dry = GA.undo(check=True, gh=gh, runs=r, **kw); res = GA.undo(gh=gh, runs=r, **kw)
    check(f"#5704 undo --{how}: both, newest first (and --check agrees)", [ok for _, ok, _ in dry] == [True, True] and [ok for _, ok, _ in res] == [True, True] and gh.issues[30]["body"] == T0, (dry, res))
gh = three(); r, cx = setup57(gh); GA.apply(merge57(31, "unused", append="From #31: one"), cx, "r1", NOW, r, gh=gh)
HL.log_action("rewrite", 99, "parked", "another task", {"old_body": "x"}, now=NOW + 5, path=Path(r) / HL.NAME)
check("#5704 undo: a later entry of another task does not stop it", GA.undo(issue=31, gh=gh, runs=r)[0][1])

def pr57(num, n, **kw): return {"number": num, "title": "work", "state": "OPEN", "body": f"Fixes #{n}", "headRefName": "x", "closingIssuesReferences": [], **kw}
for what, n in (("task", 31), ("target", 30)):
    for body in (f"Fixes #{n}", f"Fixes #77\nFixes {__import__('repos').INFRA}#{n}"):      # the full ref is what our PRs really carry; a batch PR names several
        gh = three(); r, cx = setup57(gh); gh.prs = [pr57(500, n, body=body)]
        res = GA.apply(merge57(31, T0 + "- [ ] one (t.py)\n"), cx, "r1", NOW, r, gh=gh)
        check(f"#5704: a PR opened on the {what} after the proposal skips ({body!r})", not res["ok"] and "#500" in res["why"] and not gh.writes(), res)
        gh = three(); gh.prs = [pr57(500, n, body=body)]; r, cx = setup57(gh, prs=gh.prs)
        res = GA.apply(merge57(31, T0 + "- [ ] one (t.py)\n"), cx, "r1", NOW, r, gh=gh)
        check(f"#5704: a PR the {what} already had at proposal time does not skip ({body!r})", res["ok"], res)
gh = three(); r, cx = setup57(gh); gh.prs = [pr57(500, 32)]
check("#5704: a new PR of another task does not skip", GA.apply(merge57(31, T0 + "- [ ] one (t.py)\n"), cx, "r1", NOW, r, gh=gh)["ok"])
gh = three(); r, cx = setup57(gh); gh.fail.add("pr list"); res = GA.apply(merge57(31, T0 + "- [ ] one (t.py)\n"), cx, "r1", NOW, r, gh=gh)
check("#5704: an unreadable PR list skips", not res["ok"] and "open PRs" in res["why"] and not gh.writes(), res)
import runner as R57
argv57, real57 = [], R57.run
R57.run = lambda cmd, **kw: (argv57.append(cmd), (0, "[]"))[1]; io57 = G.IO.pop("gh")
try: GA._gh()(["pr", "list", "--repo", "o/game"]); GA._gh()(["issue", "view", "1"])
finally: R57.run = real57; G.IO["gh"] = io57
check("#5704: the real gh call keeps a named repo and adds the backlog repo only when none is named", argv57[0].count("--repo") == 1 and "o/game" in argv57[0] and argv57[1][-2:] == ["--repo", R57.REPO], argv57)

# ---- #6494: a run works in parts: each part is proposed, reviewed and applied before the next one starts ----
def scope_of(text): return [int(n) for n in next(l for l in text.splitlines() if l.startswith("STAGE:")).rsplit(": ", 1)[1].split(", ")]
def parts_run(cost, runs=None, n=15):
    """n tasks; cost(part) = the proposer's tokens of that part, or raises. -> (gh, runs, batches, review calls)."""
    gh = FakeGH([issue(k) for k in range(1, n + 1)]); batches, reviews = [], []
    def propose(t):
        batches.append(scope_of(t))
        return True, "\n".join(line(issue=k, action="IMPORTANCE", importance="low", reason="only untidy") for k in batches[-1]), cost(len(batches))
    def review(t, e): reviews.append(len(batches)); return K.confirm_all(t, e)
    r = K.setup(G, gh, propose=propose, review=review, root=ROOT, runs=runs)
    return gh, r, batches, reviews
done = lambda gh: sorted(k for k, i in gh.issues.items() if any(l.startswith(G.IMP) for l in i["labels"]))
K.flags(groom="on")
gh, r, batches, reviews = parts_run(lambda p: 700_000 if p == 3 else 1000)
rec = G.run("nightly", NOW, r); st = G._read(r / G.STATE, {})
check("#6494 a cut in part 3 keeps parts 1 and 2", done(gh) == list(range(1, 11)) and rec["applied"] == 10 and len(batches) == 3, (done(gh), batches, rec))
check("#6494 each part is reviewed and applied before the next is proposed", reviews == [1, 2], reviews)
check("#6494 the cut says so and names the part", rec["line"].startswith("cut:") and "part 3" in rec["line"], rec["line"])
check("#6494 the tasks of the cut part are not judged and stay queued", sorted(map(int, st["queue"])) == list(range(11, 16)) and sorted(map(int, st["judged"])) == list(range(1, 11)) and rec["deferred"] == 5 and rec["scope"] == 15, (st, rec))
G.IO["propose"] = lambda t: batches.append(scope_of(t)) or (True, "", 1000)
G.run("nightly", NOW + 86400, r)
check("#6494 the next run reads them", sorted(batches[3]) == list(range(11, 16)) and not G._read(r / G.STATE, {}).get("queue"), batches)

class Killed(BaseException): pass
def die(p):
    if p == 3: raise Killed()
    return 1000
gh, r, batches, _ = parts_run(die)
try: G.run("nightly", NOW, r); check("#6494 the kill reaches the caller", False)
except Killed: pass
st = G._read(r / G.STATE, {})
check("#6494 a stop keeps every part already done", done(gh) == list(range(1, 11)) and sorted(map(int, st.get("judged") or {})) == list(range(1, 11)) and sorted(map(int, st.get("queue") or {})) == list(range(11, 16)), (done(gh), st))
check("#6494 a stopped run leaves the restore script of what it applied", len(list((r / G.RESTORE).glob("*.sh"))) == 1)

# oldest first across runs: what was left waits ahead of what arrived later
gh, r, batches, _ = parts_run(lambda p: 700_000 if p == 2 else 1000, n=8)
G.run("nightly", NOW, r)
for k in (21, 22, 23): gh.issues[k] = issue(k)
G.IO["propose"] = lambda t: batches.append(scope_of(t)) or (True, "", 1000)
G.run("nightly", NOW + 86400, r)
check("#6494 oldest queued first: the left-over tasks are in the first part of the next run", batches[2][:3] == [6, 7, 8] and {21, 22, 23} <= {n for b in batches[2:] for n in b}, batches)

# the skip for a tight week uses the measured forecast of #6488, never the raw slope
import forecast as FC
day3 = {"week_pct": 15.0, "week_reset": NOW + 4 * 86400}
rates = {"base_h": 0.1, "cost": 0.2, "busy": 2.0, "source": "measured"}
fc = lambda rt: FC.project(15.0, 4 * 24, rt["base_h"], rt["cost"], rt["busy"])
for name, gv, runs_ in (("15 percent on day 3, forecast under the limit, raw slope over it", {**day3, "rates": rates, "week_projected": fc(rates), "slope_projected": 160.0}, True),
                        ("15 percent on day 3, no measured forecast: the raw slope does not skip", {**day3, "week_projected": 160.0}, True),
                        ("a measured forecast over 110 still skips", {**day3, "rates": {**rates, "cost": 0.6}, "week_projected": fc({**rates, "cost": 0.6})}, False),
                        ("90 percent used still skips with no forecast", {"week_pct": 90.0}, False)):
    gh, rec, r, seen = run_with([issue(1)], "", week=gv)
    check(f"#6494 {name}", bool(seen) == runs_ and ("tight" in rec["line"]) != runs_, (gv, rec["line"]))

if fails: print("FAIL:\n  " + "\n  ".join(fails)); sys.exit(1)
print("ok test_groom")
