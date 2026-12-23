#!/usr/bin/env python3
"""#5345 The inspector stays free to talk, by mechanism: the PreToolUse guard sends its slow foreground calls to the background,
and the Stop hook shows the open asks before a reply ends. Synthetic data only. Run: python3 tools/runner/test_inspector_background.py"""
import json, os, subprocess, sys, tempfile
from pathlib import Path
os.environ["OREN_TEST"] = "1"
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="bg-runs-")
HERE = Path(__file__).resolve().parent
HOOKS = HERE.parent.parent / ".claude" / "hooks"
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HOOKS))
import ask_gate, ask_ledger as L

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

print("OK" if not fails else f"{len(fails)} failed")
sys.exit(1 if fails else 0)
