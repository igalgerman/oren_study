"""#2051: print the one line a cloud worker/reviewer puts in its comment: `TOKENS: input=N output=N cache_read=N` (numbers only, no text).
Sums the usage of every assistant message (one count per message id) of THIS session's transcript (CLAUDE_CODE_SESSION_ID, found under
~/.claude/projects or $CLAUDE_CONFIG_DIR/projects) plus the transcripts of its sub-agents (<session>/subagents/*.jsonl). Without a session id it takes the newest main transcript
(never a sub-agent file). Zeros when nothing is found.
#5110: ` model=<full id>` of the main session's newest message is added when the transcript names it.
Usage: python3 run_tokens.py [transcript.jsonl]
       python3 run_tokens.py --codex <rollout.jsonl>   (#4086: a Codex run: the same line from its rollout file under ~/.codex/sessions, via run_facts.codex_run; unknown = zeros like a missing transcript)"""
import json, os, sys
from pathlib import Path

def sum_usage(*paths):
    """pure-ish: transcript lines of the files -> {input, output, cache_read}; a message id counts once (its last reading)."""
    seen = {}
    for path in paths:
        try:
            for i, l in enumerate(Path(path).read_text(encoding="utf-8", errors="replace").splitlines()):
                try: d = json.loads(l)
                except ValueError: continue
                m = d.get("message") if isinstance(d, dict) and d.get("type") == "assistant" else None
                u = (m or {}).get("usage")
                if isinstance(u, dict): seen[(str(path), m.get("id") or f"line{i}")] = u
        except OSError: pass
    n = lambda u, k: u.get(k) if isinstance(u.get(k), int) else 0
    return {"input": sum(n(u, "input_tokens") + n(u, "cache_creation_input_tokens") for u in seen.values()),
            "output": sum(n(u, "output_tokens") for u in seen.values()),
            "cache_read": sum(n(u, "cache_read_input_tokens") for u in seen.values())}

def _root(root=None):
    config = os.environ.get("CLAUDE_CONFIG_DIR")
    return Path(root) if root else (Path(config).expanduser() if config else Path.home() / ".claude") / "projects"

def newest(root=None):
    """the newest MAIN transcript (a sub-agent file under <session>/subagents/ is never the answer)."""
    files = [f for f in _root(root).glob("*/*.jsonl")]
    return max(files, key=lambda f: f.stat().st_mtime) if files else None

def transcript_files(main):
    return [main, *sorted((main.parent / main.stem / "subagents").glob("*.jsonl"))] if main else []

def session_files(root, sid):
    """the transcript of session `sid` and its sub-agent transcripts ([] when the session is not found)."""
    main = next(iter(sorted(_root(root).glob(f"*/{sid}.jsonl"))), None) if sid else None
    return transcript_files(main)

def main_model(path):
    """#5110: the full model id of the newest assistant message of a transcript ('' when none says one)."""
    found = ""
    try:
        for l in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
            try: d = json.loads(l)
            except ValueError: continue
            m = d.get("message") if isinstance(d, dict) and d.get("type") == "assistant" else None
            v = str((m or {}).get("model") or "")
            if v.startswith("claude-"): found = v
    except OSError: pass
    return found

def line(path=None, root=None, sid=None):
    sid = os.environ.get("CLAUDE_CODE_SESSION_ID", "") if sid is None else sid
    if path:
        files = transcript_files(Path(path))
    elif sid:
        files = session_files(root, sid)
    else:
        files = transcript_files(newest(root))
    t = sum_usage(*files)
    model = main_model(files[0]) if files else ""
    return f"TOKENS: input={t['input']} output={t['output']} cache_read={t['cache_read']}" + (f" model={model}" if model else "")

def codex_line(rollout):
    import run_facts
    r = run_facts.codex_run(rollout)
    return "TOKENS: " + " ".join(f"{k}={r[k] or 0}" for k in ("input", "output", "cache_read"))

if __name__ == "__main__":
    print(codex_line(sys.argv[2]) if sys.argv[1:2] == ["--codex"] and len(sys.argv) > 2 else line(sys.argv[1] if len(sys.argv) > 1 else None))
