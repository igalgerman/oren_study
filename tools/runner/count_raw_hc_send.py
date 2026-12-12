#!/usr/bin/env python3
"""#3345 Read-only: how many raw `hc send` shell calls (vs `msg.py send`) the Claude Code transcripts of the last 24 h hold. Counts only, never text.
Run: python3 tools/runner/count_raw_hc_send.py   (root: $CLAUDE_PROJECTS or ~/.claude/projects). Prints `raw=N msg=N transcripts=N`."""
import json, os, re, sys, time
from pathlib import Path
RAW = re.compile(r"(?:^|[\s;&|(])hc send\b")
MSG = re.compile(r"msg\.py send\b")

def count(root, now=None, hours=24):
    since = (now or time.time()) - hours * 3600; raw = msg = n = 0
    for f in Path(root).rglob("*.jsonl"):
        if f.parent.name == "subagents": continue
        try:
            if f.stat().st_mtime < since: continue
            lines = f.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError: continue
        n += 1
        for l in lines:
            try: d = json.loads(l)
            except ValueError: continue
            c = (d.get("message") or {}).get("content") if isinstance(d, dict) else None
            for b in c if isinstance(c, list) else ():
                if isinstance(b, dict) and b.get("type") == "tool_use" and b.get("name") == "Bash":
                    cmd = str((b.get("input") or {}).get("command") or "")
                    raw += bool(RAW.search(cmd)); msg += bool(MSG.search(cmd))
    return {"raw": raw, "msg": msg, "transcripts": n}

def render(r): return f"raw={r['raw']} msg={r['msg']} transcripts={r['transcripts']}"

def main(argv):
    if argv: print("usage: count_raw_hc_send.py (no arguments)", file=sys.stderr); return 2
    root = Path(os.environ.get("CLAUDE_PROJECTS") or Path.home() / ".claude" / "projects")
    print(render(count(root))); return 0

if __name__ == "__main__": sys.exit(main(sys.argv[1:]))
