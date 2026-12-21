#!/usr/bin/env python3
"""#1227: usage hook for SessionStart, Stop and SubagentStop. Appends ONE numeric line per event to .runs/usage_sessions.jsonl
(ts, event, session, role or issue, model, effort, tokens so far, context size, origin, source). Numbers and labels only, never text.
Fails open (always exit 0), prints nothing (no text is injected into a prompt), no model call. Switch: env OREN_USAGE_HOOKS=0 or
the file .runs/usage_hooks.off. Reader: tools/runner/usage_monitor.py."""
import json, os, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "tools" / "runner"

def main_root(root=ROOT):
    """a lane worktree has `.git` as a FILE ("gitdir: <main>/.git/worktrees/<n>"): the records belong to the MAIN checkout's .runs."""
    try:
        g = root / ".git"
        if g.is_file():
            d = Path(g.read_text(encoding="utf-8").split("gitdir:", 1)[1].strip().splitlines()[0])
            if d.parent.name == "worktrees": return d.parent.parent.parent
    except (OSError, IndexError): pass
    return root

RUNS = Path(os.environ.get("RUNNER_RUNS") or main_root() / "tools" / "runner" / ".runs")

def origin():
    """what started the process: cloud session, headless `claude -p` (governor, observers) or a local window."""
    if os.environ.get("CLAUDE_CODE_REMOTE"): return "cloud"
    return "headless" if os.environ.get("CLAUDE_CODE_ENTRYPOINT", "") in ("sdk-cli", "sdk-py", "sdk-ts") else "local"

def context_size(path):
    """numeric only: input + cache tokens of the last assistant message (what the next turn must carry)."""
    last = 0
    try:
        for l in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
            try: d = json.loads(l)
            except ValueError: continue
            u = ((d.get("message") or {}).get("usage") or {}) if isinstance(d, dict) and d.get("type") == "assistant" else {}
            if u: last = sum(v for k, v in u.items() if k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens") and isinstance(v, (int, float)))
    except OSError: pass
    return int(last)

def start_ctx(path):
    """#3331 numeric only: input + cache tokens of the FIRST assistant turn of the session (not a sub-agent's): the real start-up prompt (system prompt,
    tools, skill list, CLAUDE.md, memory, first message). A SessionStart line cannot carry it (no turn yet; a resumed session's transcript is the OLD one)."""
    try:
        for l in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
            try: d = json.loads(l)
            except ValueError: continue
            if not isinstance(d, dict) or d.get("type") != "assistant" or d.get("isSidechain"): continue
            u = (d.get("message") or {}).get("usage") or {}
            n = sum(v for k, v in u.items() if k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens") and isinstance(v, (int, float)))
            if n: return int(n)
    except OSError: pass
    return 0

def record(ev, now=None):
    """one event dict (the hook's stdin JSON) -> the line written (None when switched off)."""
    if os.environ.get("OREN_USAGE_HOOKS") == "0" or (RUNS / "usage_hooks.off").exists(): return None
    sys.path.insert(0, str(RUNNER))
    import usage_entities as UE
    sid, tp = str(ev.get("session_id") or ""), ev.get("transcript_path") or ""
    first, rows, meta = UE.parse_meta(tp) if tp else ("", [], {"title": "", "cwd": ""})
    cwd = ev.get("cwd") or meta.get("cwd") or ""
    role = UE.classify_session(first, UE.known_prompts(), meta.get("title", ""), cwd, None, sid, UE.control_session_map(RUNS))
    if role == "other" and os.environ.get("OREN_ROLE") in UE.CONTROL: role = os.environ["OREN_ROLE"]      # #4337: a control session started with OREN_ROLE (recover.start_control) is never 'other'
    last = rows[-1] if rows else {}
    line = {"ts": int(now or time.time()), "event": ev.get("hook_event_name") or "", "session": sid, "role": role,
            "model": last.get("model", ""), "effort": last.get("effort", ""), "tokens": int(sum(r["tokens"] for r in rows)),
            "units": int(sum(r["tokens"] * UE.weight(r["model"]) for r in rows)),      # #4337: the same weighted unit as the pipeline runs (tokens x model weight)
           
            "context": context_size(tp) if tp else 0, "first_ctx": start_ctx(tp) if tp else 0, "origin": origin(), "source": str(ev.get("source") or "")[:20]}
    RUNS.mkdir(parents=True, exist_ok=True)
    with open(RUNS / "usage_sessions.jsonl", "a", encoding="utf-8") as f: f.write(json.dumps(line) + "\n")
    if line["event"] in ("Stop", "SubagentStop") and tp:      # #1597: which skills did a worker/reviewer really load (names only)
        try:
            import skill_usage as SU; SU.record(SU.row_for(SU.read_rows(tp), sid, now), RUNS)
        except Exception: pass
    return line

if __name__ == "__main__":
    try: record(json.loads(sys.stdin.read() or "{}"))
    except BaseException: pass
    sys.exit(0)
