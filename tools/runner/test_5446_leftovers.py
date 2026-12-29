#!/usr/bin/env python3
"""#5446 leftover review findings (#5359 hooks and ask ledger, #5194 task tree). Synthetic data only. Run: python3 tools/runner/test_5446_leftovers.py"""
import json, os, sys, tempfile
from pathlib import Path
os.environ["OREN_TEST"] = "1"
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="l5446-runs-")
os.environ["LANE_A_MARKS"] = tempfile.mkdtemp(prefix="l5446-marks-")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent.parent / ".claude" / "hooks"))
import ask_gate, ask_ledger as L, guard, tree_check as TC

fails = []
def check(m, c, got=""):
    if not c: fails.append(m); print("FAIL", m, got)

# ---------- ask ledger: a sum is not two asks ----------
for text, want in (("fix 2 + 3", ["fix 2 + 3"]), ("1 + 2", ["1 + 2"]), ("fix 2  + 3", ["fix 2  + 3"]),
                   ("do this + do that", ["do this", "do that"]), ("add level 2 + make it blue", ["add level 2", "make it blue"]),
                   ("colour it + 3 more", ["colour it", "3 more"])):
    check(f"split {text!r}", L.split_items(text) == want, L.split_items(text))

# ---------- ask gate: the text names a filing that is still running ----------
H = tempfile.mkdtemp(prefix="l5446-ledger-")
L.add("make it blue", home=H)
why = (ask_gate.decide({}, role="inspector", home=H) or {}).get("reason", "")
check("Stop text covers a filing still running", "still running" in why, why)

# ---------- guard: the look-up count ----------
for cmd, n in (("# look\ngh issue view 1\ngh issue view 2", 2),
               ("gh issue view 1 # don't stop\ngh issue view 2", 2),
               ("echo a#b; gh issue view 2", 1),
               ("python3 tools/runner/slack_io.py reply x <<'EOF'\ngh is down, we'll retry\ngh issue view 1\nEOF", 0),
               ("gh issue comment 1 --body-file - <<EOF\ngh pr view 2\nEOF", 0),
               ("cat <<'EOF'\ngh a\nEOF\ngh issue view 3", 1),
               ("gh -R o/r issue comment 1 --body x", 0),
               ("gh --repo o/r pr comment 1 --body x", 0),
               ("gh api repos/o/r/issues/1/comments -f body=hi", 0),
               ("gh api repos/o/r/issues/1/comments", 1),
               ('x="$(gh issue view 1)"', 1),
               ('echo "`gh pr view 2`"', 1),
               ("echo '$(gh issue view 1)'", 0),
               ("bash -c 'gh issue view 1; gh pr view 2'", 2),
               ("while gh pr checks 1; do sleep 1; done", 1),
               ("until gh pr checks 1; do sleep 1; done", 1),
               ("x=$(gh issue view 1)", 1),
               ("gh issue comment 1 --body 'a # b'; gh pr view 2", 1)):
    check(f"look-ups {cmd!r} = {n}", guard._lookups(cmd) == n, guard._lookups(cmd))

# ---------- guard: the role of a session is read once ----------
def transcript(title):
    p = Path(tempfile.mkdtemp(prefix="l5446-tr-")) / "t.jsonl"
    p.write_text(json.dumps({"type": "custom-title", "customTitle": title}) + "\n" + json.dumps({"type": "user", "cwd": "/x", "message": {"content": "hi"}}) + "\n", encoding="utf-8")
    return str(p)
def call(tp, sid):
    return guard.inspector_slow({"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": "ls"}, "transcript_path": tp, "session_id": sid})
reads, real = [], ask_gate.role_of
ask_gate.role_of = lambda d: (reads.append(1), real(d))[1]
insp, orch, plain = transcript("inspector"), transcript("orchestrator"), transcript("something")
check("inspector held, read once", bool(call(insp, "s1")) and bool(call(insp, "s1")) and len(reads) == 1, len(reads))
reads.clear(); check("other role free, read once", not call(orch, "s2") and not call(orch, "s2") and len(reads) == 1, len(reads))
reads.clear(); check("the cache is per transcript too", bool(call(insp, "s2")), "")
reads.clear(); call(plain, "s3"); call(plain, "s3"); check("an unknown role is not remembered (a title may come later)", len(reads) == 2, len(reads))
ask_gate.role_of = real

# ---------- task tree: a ready issue with a list mark is a fault ----------
def issue(n, labels, title="A task"): return {"number": n, "title": title, "body": "", "labels": [{"name": x} for x in labels], "comments": [], "state": "OPEN"}
r = TC.check([issue(1, ["ready-for-agent", "not-a-task", "pack", "model:sonnet"], "Polish backlog (pack)"), issue(2, ["ready-for-agent", "rolling-list"]), issue(3, ["not-a-task"]), issue(4, ["ready-for-agent", "not-a-task"], "A record")],
             closed=set(), cards=None, open_prs=[], now=1.8e9, complete=True)
bad = [e["n"] for e in r["faults"].get("ready-unpickable", [])]
check("ready + list mark is ready-unpickable", bad == [1, 2], r["faults"])

# ---------- task tree: marking reads the labels live first ----------
live = {1: ["ready-for-agent"], 2: [], 3: None}
posts = []
def gh(*a):
    if a[1] == "-X": posts.append(int(a[3].split("/")[-2])); return 0, ""
    n = int(a[1].split("/")[-1])
    if live[n] is None: return 1, "timeout"
    return 0, json.dumps({"title": "Polish backlog (core)", "labels": [{"name": x} for x in live[n]]})
done = TC.mark([issue(n, [], "Polish backlog (core)") for n in (1, 2, 3)], gh, "o/r")
check("a just promoted list and an unreadable one are not marked", done == [2] and posts == [2], (done, posts))

print("OK" if not fails else f"{len(fails)} failed"); sys.exit(1 if fails else 0)
