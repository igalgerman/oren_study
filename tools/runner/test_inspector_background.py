#!/usr/bin/env python3
"""#5345 The inspector stays free to talk, by mechanism: the PreToolUse guard sends its slow foreground calls to the background,
and the Stop hook shows the open asks before a reply ends. Synthetic data only. Run: python3 tools/runner/test_inspector_background.py"""
import json, os, subprocess, sys, tempfile, time
from pathlib import Path
os.environ["OREN_TEST"] = "1"
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="bg-runs-")
HERE = Path(__file__).resolve().parent
HOOKS = HERE.parent.parent / ".claude" / "hooks"
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HOOKS))
import ask_gate, ask_ledger as L, jobq

fails = []
def check(c, m):
    if not c: fails.append(m); print("FAIL", m)

def session(title):
    """A transcript of a session named `title` -> its path."""
    p = Path(tempfile.mkdtemp(prefix="bg-tr-")) / "t.jsonl"
    p.write_text(json.dumps({"type": "custom-title", "customTitle": title}) + "\n" + json.dumps({"type": "user", "cwd": "/x", "message": {"content": "hello"}}) + "\n", encoding="utf-8")
    return str(p)
INSP, OTHER = session("inspector"), session("orchestrator")

def guard(tool, inp, tp=INSP, **extra):
    """Run the real hook as Claude Code does -> (exit code, stderr)."""
    ev = {"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": inp, "transcript_path": tp, "session_id": "s-5345", **extra}
    r = subprocess.run([sys.executable, str(HOOKS / "guard.py")], input=json.dumps(ev), capture_output=True, text=True, timeout=30)
    return r.returncode, r.stderr

def bash(cmd, **kw): return {"command": cmd, **kw}
FILING = 'python3 tools/file.py issue --title "a" --body "b"'

# 1. issue filing in the foreground is blocked, also with a short timeout (a kill would leave it half done); in the background it passes
for inp in (bash(FILING), bash(FILING, timeout=10000), bash("cd /r && gh issue create --title a --body b", timeout=10000)):
    rc, err = guard("Bash", inp)
    check(rc == 2 and "run_in_background" in err, f"slow filing blocked: {inp} {rc} {err}")
check("final" not in guard("Bash", bash(FILING))[1].lower(), "not a final refusal: the same command may run in the background")
check(guard("Bash", bash(FILING, run_in_background=True))[0] == 0, "filing in the background passes")
# 2. any other command: a foreground call may wait a few seconds at most
for inp in (bash("python3 tools/runner/report.py"), bash("ls", timeout=120000)):
    check(guard("Bash", inp)[0] == 2, f"unbounded foreground call blocked: {inp}")
check(guard("PowerShell", bash("dir"))[0] == 2, "PowerShell too")
check(guard("Bash", bash("git log --oneline -3", timeout=15000))[0] == 0, "a short look-up passes")
# 3. a sub-agent: only in the background; inside the sub-agent anything may wait
for tool in ("Agent", "Task"):
    check(guard(tool, {"prompt": "x"})[0] == 2 and guard(tool, {"prompt": "x", "run_in_background": False})[0] == 2, f"foreground {tool} blocked")
    check(guard(tool, {"prompt": "x", "run_in_background": True})[0] == 0, f"background {tool} passes")
check(guard("Bash", bash(FILING), agent_id="agent-1")[0] == 0, "inside a sub-agent nothing is blocked")
# 4. only the inspector; other tools untouched; no transcript -> fail open
check(guard("Bash", bash(FILING), tp=OTHER)[0] == 0, "other roles are not touched")
check(guard("Edit", {"file_path": "/x/a.md"})[0] == 0, "edits pass")
check(guard("Bash", bash(FILING), tp="")[0] == 0, "unknown session passes")

# 5. several asks in one message are several items, each closed alone; the open ones are shown before a reply ends
H = tempfile.mkdtemp(prefix="bg-ledger-")
ids = L.add("run long commands in a sub agent + make sure nothing is forgotten", home=H)
check(len(ids) == 2, f"two asks joined by + are two items: {ids}")
L.file_issue(ids[0], 1, home=H)
r = ask_gate.decide({}, role="inspector", home=H) or {}
why = r.get("reason", "")
check(r.get("decision") == "block" and "make sure nothing is forgotten" in why and "run long commands" not in why, f"the reply is blocked and lists only the open ask: {why}")
L.answer(ids[1], "done", home=H)
check(ask_gate.decide({}, role="inspector", home=H) is None, "all closed -> the reply ends")

# 6. #5398 a chain of short look-ups: after LOOKUPS of gh / owner_q.py since the last message, the next one is held until a new message arrives
os.environ["LANE_A_MARKS"] = tempfile.mkdtemp(prefix="bg-marks-")          # the count lives next to the guard's other marks
def look(cmd, sid="s-turn", tp=INSP, **extra): return guard("Bash", bash(cmd, timeout=10000), tp=tp, session_id=sid, **extra)
def message(sid="s-turn", tp=INSP): return guard("", {}, tp=tp, session_id=sid, hook_event_name="UserPromptSubmit", prompt="[watchdog>inspector TASK m1] x")
message()
for cmd in ("gh issue view 1", "python3 tools/runner/owner_q.py open"):
    check(look(cmd)[0] == 0, f"the first look-ups of a turn pass: {cmd}")
for cmd in ("gh issue list", "cd /r && python tools/runner/owner_q.py gate '#5'", "git log -1; gh pr view 2", "GH_PAGER= gh api repos/o/r/issues", "x=$(gh issue view 3)"):
    rc, err = look(cmd)
    check(rc == 2 and "sub-agent" in err and "run_in_background" in err, f"past the limit a look-up is held: {cmd} {rc} {err}")
# replies, owner questions, the own queue and unrelated short commands are never held
for cmd in ('python3 tools/runner/msg.py send orchestrator ANSWER "see gh issue view 1; owner_q.py open"', "python3 tools/runner/slack_io.py reply --channel C --thread 1 --text 'gh ok'",
            "gh issue comment 1 --body hi", "gh pr comment 2 --body hi", "python3 tools/runner/owner_q.py ask '#5' 'q'", "python3 tools/runner/owner_q.py answered K yes",
            "python3 tools/runner/inspector_queue.py read", "git log --oneline -3", "grep -n owner_q.py FLOW.md"):
    check(look(cmd)[0] == 0, f"never held: {cmd}")
check(guard("Bash", bash("gh issue view 9", run_in_background=True), session_id="s-turn")[0] == 0, "a background look-up passes")
# other roles and sub-agents are not counted or held
check(look("gh issue view 1", agent_id="agent-1")[0] == 0, "inside a sub-agent nothing is held")
for _ in range(5): check(look("gh issue view 1", sid="s-other", tp=OTHER)[0] == 0, "other roles are not touched")
# a new message starts a new turn
message()
check(look("gh issue view 1")[0] == 0 and look("gh issue view 2")[0] == 0 and look("gh issue view 3")[0] == 2, "the count starts again at each message")
message()
check(look("gh issue view 1 && gh issue view 2 && gh issue view 3")[0] == 0 and look("gh issue view 4")[0] == 2, "each look-up of a chain counts")

# 7. #5729 while the watchdog drains the write queue, `file.py issue|pr` returns at once: a short foreground call passes
message()
jobq.beat()
QUEUED = (FILING, 'cd /r && python tools/file.py pr --title a --body b',
          'python3 tools/file.py issue --title a --body "add --wait to the call"',
          "python3 tools/file.py issue --title a --body \"$(cat <<'EOF'\nit's --wait\nEOF\n)\"",
          # #5672: the same filing inside a quoted `$(...)` or a `bash -c` string; a --wait of another command in a quoted `$(...)` is not the filing's
          'url="$(python3 tools/file.py issue --title a --body b)"', "bash -c 'python3 tools/file.py issue --title a --body b'",
          'python3 tools/file.py issue --title a --body "$(printf %s --wait)"', FILING + " && git log --oneline -1")
for cmd in QUEUED:
    rc, err = guard("Bash", bash(cmd, timeout=15000))
    check(rc == 0, f"queued filing passes in the foreground: {cmd} {rc} {err}")
for inp in (bash(FILING), bash(FILING, timeout=15001)):
    check(guard("Bash", inp)[0] == 2, f"queued filing still needs a short timeout: {inp}")
for cmd in (FILING + " --wait", FILING + " --wai", FILING + " --owner-order C --quote q",
            'python3 tools/file.py question --title a --body b', "gh issue create --title a --body b", "gh pr create --title a --body b",
            FILING + " && python3 tools/file.py question --title a --body b", FILING + "; gh issue create --title a --body b", FILING + " --wait && ls",
            # #5672: posting at once inside a quoted substitution or a shell's -c string, and every short form argparse takes for --owner-order
            'url="$(python3 tools/file.py issue --title a --body b --wait)"', 'url="`python3 tools/file.py issue --title a --body b --wait`"', "url=`python3 tools/file.py issue --title a --body b --wait`",
            'url=$(python3 tools/file.py issue --title a --body b --wait)', "bash -c 'python3 tools/file.py issue --title a --body b --wait'",
            'timeout 9 bash -lc "python3 tools/file.py issue --title a --body b --owner-order C --quote q"', 'echo "$(bash -c \'python3 tools/file.py issue --title a --body b --wait\')"',
            FILING + " --o C --quote q", FILING + " --ow=C --quote q", FILING + " --own C --quote q"):
    rc, err = guard("Bash", bash(cmd, timeout=10000))
    check(rc == 2 and "run_in_background" in err, f"posts at once, so still held: {cmd} {rc} {err}")
jobq.beat(now=time.time() - jobq.ALIVE_S - 5)
check(guard("Bash", bash(FILING, timeout=10000))[0] == 2, "a stale queue (watchdog down): filing is held")

print("OK" if not fails else f"{len(fails)} failed")
sys.exit(1 if fails else 0)
