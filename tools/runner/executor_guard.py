#!/usr/bin/env python3
"""#1482 PreToolUse hook of the EXECUTOR session (matcher `Agent`): its sub-agents run on Sonnet unless the owner asked for Opus.
The rule of #1264 (docs/roles/EXECUTOR.md) was only written; this enforces it. The hook reads the tool call on stdin and DENIES an Agent call
whose model is Opus (any Opus id) unless the sub-agent prompt/description carries the marker `owner-opus` (the executor copies it from a task
the owner asked to run on Opus), and always denies Fable (#1215). No model given = the sub-agent inherits the executor (Sonnet) = allowed.
Wired by recover.control_argv (the executor's `--settings`). Never raises: an unreadable call is allowed (the role file still says Sonnet)."""
import json, sys

MARK = "owner-opus"

def decide(tool_input):
    """Pure: the Agent tool_input -> '' (allow) or the reason to deny."""
    ti = tool_input if isinstance(tool_input, dict) else {}
    m = str(ti.get("model") or "").lower()
    if "fable" in m: return "Fable sub-agents are never used (#1215): use Sonnet."
    if "opus" in m and MARK not in (str(ti.get("prompt") or "") + " " + str(ti.get("description") or "")).lower():
        return ("Executor helpers run on Sonnet (#1264, #1482). Opus only for a task where the owner asked for Opus: "
                f"then put `{MARK}` in the sub-agent's description. Otherwise pass model sonnet at the matching effort.")
    return ""

def main(stdin=None):
    try: call = json.loads((stdin or sys.stdin).read() or "{}")
    except ValueError: return 0
    if not isinstance(call, dict) or call.get("tool_name") not in ("Agent", "Task"): return 0
    why = decide(call.get("tool_input"))
    if why: print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": why}}))
    return 0

if __name__ == "__main__": sys.exit(main())
