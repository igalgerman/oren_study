#!/usr/bin/env python3
"""#2602 Stop hook: the inspector may not end a reply while the owner asks ledger has an item with no issue and no answer
(tools/runner/ask_ledger.py: `asks: asked N, answered or filed N` must match). Only the inspector is gated; every error fails OPEN (exit 0, no block);
`stop_hook_active` (already continuing because of this hook) passes, so it can never loop. Output: {"decision": "block", "reason": ...}."""
import json, os, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]      # #5702: never CLAUDE_PROJECT_DIR: for the inspector that is the parent folder of the checkout
RUNNER = ROOT / "tools" / "runner"

def role_of(ev):
    sys.path.insert(0, str(RUNNER))
    import usage_entities as UE
    tp = ev.get("transcript_path") or ""
    first, _rows, meta = UE.parse_meta(tp) if tp else ("", [], {"title": "", "cwd": ""})
    runs = Path(os.environ.get("RUNNER_RUNS") or RUNNER / ".runs")
    return UE.classify_session(first, UE.known_prompts(), meta.get("title", ""), ev.get("cwd") or meta.get("cwd") or "", None, str(ev.get("session_id") or ""), UE.control_session_map(runs))

def decide(ev, role=None, home=None):
    """-> the block dict, or None to let the reply end."""
    if ev.get("stop_hook_active"): return None
    role = role if role is not None else role_of(ev)
    if role != "inspector": return None
    sys.path.insert(0, str(RUNNER))
    import ask_ledger as L
    ok, line = L.gate(home)
    if ok: return None
    return {"decision": "block", "reason": f"{line}. Open:\n{L.render(home)}\nShow them in your reply (an item holding several asks: `add` each extra one). Every owner ask needs an issue or an answer before you end the reply: "
            "`python3 tools/runner/ask_ledger.py list`, then `file <id> <issue>` or `answer <id> <text>`, then print the count line. "
            "A filing still running in the background: say so, and close the item when its number arrives."}

if __name__ == "__main__":
    try:
        r = decide(json.loads(sys.stdin.read() or "{}"))
        if r: print(json.dumps(r))
    except Exception: pass
    sys.exit(0)
