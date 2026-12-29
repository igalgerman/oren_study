"""Owner lane: the watchdog opens ONE intake-<n> window for the oldest needs-triage/needs-info issue. Run: python3 tools/runner/test_intake.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")   # #229: tests never write to the live .runs
os.environ["OREN_TEST"] = "1"   # #325: start_pregen never launches a real pregen.js under tests
import os, sys
sys.argv.append("--dry-run"); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import watchdog as W

def I(n, labels, t): return {"number": n, "title": f"t{n}", "labels": labels, "createdAt": t}
issues = [I(5, ["needs-triage"], "2026-11-05"), I(3, ["needs-info"], "2026-11-03"), I(2, ["ready-for-agent"], "2026-11-01"), I(4, ["needs-triage"], "2026-11-04")]
# oldest needs-triage / needs-info, not other labels
assert W.pick_intake(issues, [])["number"] == 3
# never a second window: any live intake-* blocks it
assert W.pick_intake(issues, [{"name": "intake-3", "state": "live"}]) is None
# a finished intake window does not block
assert W.pick_intake(issues, [{"name": "intake-3", "state": "finished"}])["number"] == 3
assert W.pick_intake([I(2, ["ready-for-agent"], "2026-11-01")], []) is None

# check_intake starts exactly one window, and tells the orchestrator nothing at open (#3521)
runs, told = [], []
W.R.gh = lambda *a, **k: (0, '[{"number":3,"title":"t3","labels":[{"name":"needs-info"}],"createdAt":"2026-11-03"},{"number":4,"title":"t4","labels":[{"name":"needs-triage"}],"createdAt":"2026-11-04"}]')
W.R.run = lambda cmd, **k: (runs.append(cmd), (0, ""))[1]
W.R.space_args = lambda name="": ["--label", "herdr.space=sp1"]
W.tell = lambda t: told.append(t)
W.log = lambda m: None
W.check_intake([])
assert len(runs) == 1, runs
c = runs[0]
assert c[c.index("--name") + 1] == "intake-3" and "--outlive-parent" in c and "herdr.space=sp1" in c, c
assert "/grill-me" in c[-1] and "#3" in c[-1] and "/to-tickets" in c[-1], c[-1]
assert "## Acceptance" in c[-1] and "{n}" not in c[-1], c[-1]          # #186: the intake writes the Acceptance section
assert told == [], told   # #3521: opening a window sends no NEEDS YOU (the window has asked nothing yet)
# #5438: the result of intake is written INTO #n; a repeat or a one-for-one re-file is not a new ticket
p = c[-1]
assert "write the result into #3" in p and "stays open" in p and "with links to the new tickets" not in p and "then close #3" not in p, p
assert "only for further separate parts" in p and "never a one-for-one replacement of #3" in p and "names #3" in p, p
assert "repeats a bug that already has an open issue" in p and "add a comment there" in p and "close #3 as a duplicate" in p and "file nothing" in p, p
assert "A different bug" in p and "duplicate check" in p and "every new ticket" in p, p
assert "ready-for-agent" in p and "'Out of scope'" in p, p
# #3521: a window that waits for the owner is told once, via the normal waiting line
assert W.needs_you_line("intake-3", "QUESTION: which one?", "").startswith("NEEDS YOU: intake-3 which one?")
# #29: every new ticket goes through the triage steps (mp-triage)
for step in ("mp-triage", "docs/agents/triage-labels.md", "P-level", "lane label", "Blocked by", "duplicate check", "CLAUDE.md"):
    assert step in c[-1], (step, c[-1])
W.check_intake([{"name": "intake-3", "state": "live"}])
assert len(runs) == 1
assert "sub: label" in c[-1] and "never create it yourself" in c[-1], c[-1]          # #3957: two tags; a new project only after the owner's OK
import recover as RC                    # #29: the inbox prompt and the commands that make issues say the same
assert "שם בעברית: <short Hebrew title" in c[-1], c[-1]                                    # #3957: the line the panel reads
for need in ("שם בעברית: <short Hebrew title", "area:<key>", "sub:<slug>", "[mission.subs.<key>]", "On EVERY new task also check whether a new project or sub-project is needed",
             "propose it to the owner", "Never create a project, a sub-project or an area: or sub: label on your own: only after his OK"):
    assert need in RC.INBOX_PROMPT, need                                                  # #3957
for step in ("mp-triage", "docs/agents/triage-labels.md", "P-level", "lane label", "Blocked by", "duplicate check"):
    assert step in RC.INBOX_PROMPT, (step, RC.INBOX_PROMPT)
_cmds = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".claude", "commands")
for f in ("task.md", "bug.md", "idea.md"):
    t = open(os.path.join(_cmds, f), encoding="utf-8").read()
    for step in ("mp-triage", "docs/agents/triage-labels.md", "P-level", "Blocked by", "One backlog, no duplicates"):
        assert step in t, (f, step)
    assert "follow the `mp-triage` skill" in t.replace("Follow", "follow"), f                   # #5795: a skill an agent can start
assert "Follow the mp-triage skill" in RC.INBOX_PROMPT, RC.INBOX_PROMPT
_tri = open(os.path.join(_cmds, "..", "skills", "mp-triage", "SKILL.md"), encoding="utf-8").read()
assert "disable-model-invocation" not in _tri.split("---")[1], "mp-triage must stay a skill agents can start"
# #5795: /bug and /task file through tools/file.py; the command they show is run for real as a dry run (no network: an empty issue list)
import contextlib, io, json as _json, re, shlex
sys.path.insert(0, os.path.join(_cmds, "..", "..", "tools"))
import file as FILE
FILE.issue_list = lambda repo, run=None, timing=None: ([], "cache")
for f, kind in (("bug.md", "bug"), ("task.md", "")):
    t = open(os.path.join(_cmds, f), encoding="utf-8").read()
    cmd = re.findall(r"`python3 tools/file\.py (issue --wait [^`]*)`", t)
    assert len(cmd) == 1 and "gh issue create" not in t and "Create a GitHub issue" not in t and "create a GitHub issue" not in t, (f, cmd)
    for opt in ("--title", "--body", "--label", "--path"): assert opt in cmd[0], (f, opt)
    assert "`--project <name>`" in t and "comment there" in t, f                                 # no file known; a duplicate is refused
    sample = {"title": "Sample", "what happens, with the sections below": "x\n\n## Acceptance\n- [ ] y", "the task, with the sections below": "x\n\n## Acceptance\n- [ ] y",
              "file": "tools/file.py", "lane": "pack", "P0-P3": "P2", "key": "factory"}
    argv = shlex.split(re.sub(r"<([^>]+)>", lambda m: sample[m[1]], cmd[0]))
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err): rc = FILE.main([*argv, "--dry-run"])
    assert rc == 0 and out.getvalue().startswith("{"), (f, rc, err.getvalue())                    # the value gate (#5716) would drop it without --creator owner
    d = _json.loads(out.getvalue())
    assert {"ready-for-agent", "pack", "P2", "area:factory", "creator:owner"} <= set(d["labels"]) and ("bug" in d["labels"]) == bool(kind), (f, d["labels"])
    for path, lane in (("oren2/reading.js", "core"), ("oren2/talents.js", "review"), ("oren2/packs/x.js", "pack")):   # game-tree-ok: path text only. One lane label: the named lane replaces the game's standard `pack`
        sample.update(file=path, lane=lane, key="game"); argv = shlex.split(re.sub(r"<([^>]+)>", lambda m: sample[m[1]], cmd[0]))
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()): rc = FILE.main([*argv, "--dry-run"])
        assert rc == 0 and [l for l in _json.loads(out.getvalue())["labels"] if l in FILE.LANES] == [lane], (f, path, lane, out.getvalue())
_bug = open(os.path.join(_cmds, "bug.md"), encoding="utf-8").read()
assert "FLOW.md 'Lanes'" in _bug and "`index.html` is a build output" in _bug and "index.html/talents.js" not in _bug, _bug
# #5795: /to-tickets is person-only: every intake prompt says what to follow instead (idea.md: inside the window's own prompt, a double-quoted shell text)
_FALL = "cannot start /to-tickets, follow docs/agents/skills/to-tickets.md"
_win = open(os.path.join(_cmds, "idea.md"), encoding="utf-8").read().split('"/grill-me $ARGUMENTS', 1)[1].split('"`', 1)[0]
assert _FALL in _win and "`" not in _win and '"' not in _win, _win
assert _FALL in c[-1], c[-1]                                                                  # the watchdog's own intake window
print("ok intake")

# #5794: the factory runs on Linux: the owner's start commands name run.sh; run.cmd is only named as the Windows one
import re
_root = os.path.join(_cmds, "..", "..")
def _read(*p): return open(os.path.join(_root, *p), encoding="utf-8").read()
def only_windows_cmd(t): return "run.cmd" not in re.sub(r"Windows: `tools/runner/run\.cmd(?: <n>)?`", "", t)
cmds = {f: _read(".claude", "commands", f) for f in ("go.md", "bug.md", "task.md")}
for f, t in cmds.items():
    assert "`tools/runner/run.sh`" in t and "Windows: `tools/runner/run.cmd`" in t and only_windows_cmd(t), f
    assert not re.search(r"run\.(sh|cmd)[ \t]+[<#$\d]", t), f                    # no issue number: it starts a local run past the cap
assert "window issue-" not in cmds["bug.md"] and "<number>" not in cmds["bug.md"], cmds["bug.md"]
assert "3 lanes" not in cmds["go.md"] and "max 1 core" not in cmds["go.md"] and "config decides the lanes and `core`" in cmds["go.md"], cmds["go.md"]
ref = _read("docs", "agents", "orchestrator-reference.md")
assert ref.count("`tools/runner/run.sh <n>`") == 3 and only_windows_cmd(ref), "orchestrator-reference.md"
for t in (cmds["bug.md"], ref): assert "past the queue and the parallel cap" in t, t

# #3296 reviewer: the first check_intake run remembered #3; it is in cooldown, so the next tick opens #4, then nothing
W.check_intake([])
assert len(runs) == 2 and runs[1][runs[1].index("--name") + 1] == "intake-4", runs
W.check_intake([])
assert len(runs) == 2, runs

# #3296: a live intake window that is done/idle does not block the next pick, and is in the close list at once
done = [{"name": "intake-3", "state": "live", "status": "done"}]
assert W.pick_intake(issues, done, tried={3: 100})["number"] == 4
assert W.pick_intake(issues, [{"name": "intake-3", "state": "live", "status": "idle"}], tried={3: 100})["number"] == 4
assert W.pick_intake(issues, [{"name": "intake-3", "state": "live", "status": "working"}]) is None
assert W.leftovers([{**done[0], "address": "a", "marker": False}], set(), set()) == ["intake-3"]
assert W.leftovers([{"name": "intake-3", "state": "live", "status": "working"}], set(), set()) == []
assert W.leftovers([{**done[0]}], set(), {3}) == ["intake-3"]   # even a parked issue: the window ended its turn
# reviewer: one candidate whose own intake window is live and done -> None (no same-name second window); tried 5 min ago -> None; after the cooldown -> back
NOW = 1_800_000_000
only3 = [I(3, ["needs-info"], "2026-11-03")]
assert W.pick_intake(only3, done, now=NOW) is None
assert W.pick_intake(only3, [], tried={3: NOW - 5 * 60}, now=NOW) is None
assert W.pick_intake(only3, [], tried={3: NOW - W.INTAKE_COOLDOWN_MIN * 60}, now=NOW) is None      # #4805: needs-info, unchanged: not after the cooldown alone
assert W.pick_intake(only3, [], tried={3: NOW - 25 * 3600}, now=NOW)["number"] == 3      # but once a day
# rotation: the first issue was already tried and is still labelled -> the second is picked; then the first again
assert W.pick_intake(issues, [], tried={3: 100}, now=NOW)["number"] == 4
assert W.pick_intake(issues, [], tried={3: 100, 4: 200}, now=NOW)["number"] == 5
assert W.pick_intake(issues, [], tried={3: 100, 4: 200, 5: 300}, now=NOW)["number"] == 3
# idle alarm: needs-triage older than 60 min with no intake window; not before
import time as _t
NOW = __import__('calendar').timegm(_t.strptime("2026-11-06T12:00:00", "%Y-%m-%dT%H:%M:%S"))
def at(mins): return _t.strftime("%Y-%m-%dT%H:%M:%S", _t.gmtime(NOW - mins * 60))
def Z(n, mins): return {**I(n, ["needs-triage"], at(mins))}
import calendar
def lst(m): return [i["number"] for i in W.stale_triage(m, [], NOW)]
assert lst([Z(7, 61)]) == [7]
assert lst([Z(7, 59)]) == []
assert W.stale_triage([Z(7, 120)], [{"name": "intake-7", "state": "live", "status": "working"}], NOW) == []
assert W.stale_triage([I(7, ["ready-for-agent"], at(500))], [], NOW) == []
# reviewer: a done intake window that waits for the owner's answer is kept (until PARKED_MIN) and blocks the pick
wait = {**done[0], "waiting": True}
assert W.leftovers([{**wait, "address": "a"}], set(), set()) == []
assert W.leftovers([{**wait, "address": "a"}], set(), set(), old={"intake-3"}) == ["intake-3"]
assert W.pick_intake(issues, [wait], tried={3: 100}) is None
assert W.pick_intake(issues, [{**done[0], "waiting": False}], tried={3: 100})["number"] == 4
W.screen_text = lambda n: "...\nQUESTION: which one?"
assert W.mark_waiting(done)[0]["waiting"] is True
W.screen_text = lambda n: "all done"
assert W.mark_waiting(done)[0]["waiting"] is False
# #3652: ready-for-agent + needs-triage is never picked or counted; only needs-triage still is
both, only = I(7, ["needs-triage", "ready-for-agent"], "2026-11-01T00:00:00Z"), I(8, ["needs-triage"], "2026-11-08T00:00:00Z")
assert W.pick_intake([both], []) is None
assert W.pick_intake([both, only], [])["number"] == 8
assert [x["number"] for x in W.stale_triage([both, only], [], 4e9)] == [8]
edits = []
W.R.gh = lambda *a, **k: (edits.append(a), (0, '[{"number":7,"title":"t","labels":[{"name":"needs-triage"},{"name":"ready-for-agent"}],"createdAt":"2026-11-01"}]'))[1]
runs.clear(); W.check_intake([])
assert not runs and any(a[:3] == ("issue", "edit", "7") and "needs-triage" in a for a in edits), (runs, edits)
print("test_intake ok")

# #4805: a needs-info issue already tried is reopened only when it changed (after the window's own 2 h) or once a day; needs-triage and never-tried are unchanged
H = 3600
ni = [{**I(3, ["needs-info"], "2026-11-03"), "updatedAt": "2027-01-15T08:00:00Z"}]
import calendar, time as _t
t_up = calendar.timegm(_t.strptime("2027-01-15T08:00:00", "%Y-%m-%dT%H:%M:%S"))
assert W.pick_intake(ni, [], tried={3: t_up - 3 * H}, now=t_up + 20 * H) is not None     # changed 3 h after the try: reopen
assert W.pick_intake(ni, [], tried={3: t_up - 1 * H}, now=t_up + 3 * H) is None         # only its own window's edit: no reopen
assert W.pick_intake(ni, [], tried={3: t_up - 1 * H}, now=t_up + 24 * H)["number"] == 3  # once a day
assert W.pick_intake(ni, [], tried={}, now=t_up)["number"] == 3                          # never tried
nt = [{**I(4, ["needs-triage"], "2026-11-03"), "updatedAt": "2020-01-01T00:00:00Z"}]
assert W.pick_intake(nt, [], tried={4: t_up - 2 * H}, now=t_up)["number"] == 4           # needs-triage keeps the 30 min cooldown only
print("test_intake: ok (#4805)")

# #3988: an issue labelled followup never opens an intake window (and is not reported as stale triage)
fu = [I(6, ["needs-triage", "followup"], "2026-11-01")]
assert W.pick_intake(fu, []) is None
assert W.stale_triage(fu, [], 10 ** 10) == []
assert W.pick_intake(fu + [I(7, ["needs-triage"], "2026-11-02")], [])["number"] == 7
print("test_intake: ok (#3988)")
