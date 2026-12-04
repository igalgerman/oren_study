"""#2051: print the one line a cloud worker/reviewer puts in its comment: `TOKENS: input=N output=N cache_read=N` (numbers only, no text).
Sums the usage of every assistant message (one count per message id) of the newest session transcript under ~/.claude/projects.
Limits: sub-agent usage is not counted, and the newest file could be a sub-agent transcript while one still writes.
Usage: python3 run_tokens.py [transcript.jsonl]   (prints zeros when no transcript is found)"""
import json, sys
from pathlib import Path

def sum_usage(path):
    """pure-ish: transcript lines -> {input, output, cache_read}; a message id counts once (its last reading)."""
    seen = {}
    try:
        for i, l in enumerate(Path(path).read_text(encoding="utf-8", errors="replace").splitlines()):
            try: d = json.loads(l)
            except ValueError: continue
            m = d.get("message") if isinstance(d, dict) and d.get("type") == "assistant" else None
            u = (m or {}).get("usage")
            if isinstance(u, dict): seen[m.get("id") or f"line{i}"] = u
    except OSError: pass
    n = lambda u, k: u.get(k) if isinstance(u.get(k), int) else 0
    return {"input": sum(n(u, "input_tokens") + n(u, "cache_creation_input_tokens") for u in seen.values()),
            "output": sum(n(u, "output_tokens") for u in seen.values()),
            "cache_read": sum(n(u, "cache_read_input_tokens") for u in seen.values())}

def newest(root=None):
    files = list((root or Path.home() / ".claude" / "projects").glob("**/*.jsonl"))
    return max(files, key=lambda f: f.stat().st_mtime) if files else None

def line(path=None):
    p = path or newest()
    t = sum_usage(p) if p else {"input": 0, "output": 0, "cache_read": 0}
    return f"TOKENS: input={t['input']} output={t['output']} cache_read={t['cache_read']}"

if __name__ == "__main__":
    print(line(sys.argv[1] if len(sys.argv) > 1 else None))
