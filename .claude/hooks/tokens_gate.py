#!/usr/bin/env python3
"""#5044 (#2051) Stop hook, installed by tools/owner_scripts/install_tokens_stop_hook.py (edit the copy there, the test is tools/runner/test_tokens_gate.py).
Cloud sessions only (CLAUDE_CODE_REMOTE=true): when a gh comment with RESULT:/VERDICT:/TEST: was posted and no Bash command ran run_tokens.py or wrote a
TOKENS: line, block once. A comment posted from a file (--body-file/-F/body=@, e.g. made with Write) counts with that file's text; a gh api read is no post (#5054). stop_hook_active passes (never loops); every error fails OPEN (exit 0, no block). Output: {"decision": "block", "reason": ...}."""
import json, os, re, sys
# #5054: a gh api call counts only when it writes (a body field, POST or --input), never a read of the comments
POSTED = re.compile(r"\bgh\s+(?:(?:issue|pr)\s+comment\b|api\s(?=.*comments)(?=.*(?:-[fF]\s*body=|--(?:raw-)?field[\s=]body=|-X\s*POST|--method[\s=]POST|--input\b)))", re.S)
# #5054: the posted text can sit in a file: --body-file X, -F X (gh issue/pr comment), body=@X (gh api)
BODYFILE = re.compile(r"(?:--body-file[\s=]+|(?<!\S)-F\s+(?![^\s=]*=)|body=@)['\"]?([^\s'\"]+)")
RESULT = re.compile(r"\b(?:RESULT|VERDICT|TEST):")
REASON = ("You posted a RESULT:/VERDICT:/TEST: comment without the TOKENS line (#2051). Run `python3 tools/runner/run_tokens.py` and post the same "
          "comment again with the TOKENS line it prints as its own plain line.")

def tool_uses(path):
    """-> (tool name, input dict, cwd) for every tool_use in the transcript, in order."""
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            try: d = json.loads(line)
            except ValueError: continue
            m = d.get("message") if isinstance(d, dict) and d.get("type") == "assistant" else None
            for b in ((m or {}).get("content") if isinstance((m or {}).get("content"), list) else []):
                if isinstance(b, dict) and b.get("type") == "tool_use" and isinstance(b.get("input"), dict): yield b.get("name"), b["input"], d.get("cwd") or ""

def body(p, writes, cwd):
    """The text of body file p: the last Write of that path (an absolute Write path matches a relative p), else the file on disk, else ''."""
    rel = "/" + p.lstrip("./")
    for wp in reversed(list(writes)):
        if wp == p or wp.endswith(rel): return writes[wp]
    try:
        with open(os.path.join(cwd, os.path.expanduser(p)), encoding="utf-8", errors="replace") as f: return f.read()
    except (OSError, ValueError): return ""

def commands(path):
    """Every Bash command; a gh comment command gets the text of its body file appended (#5054: Write + --body-file)."""
    writes = {}
    for name, inp, cwd in tool_uses(path):
        if name == "Write" and isinstance(inp.get("file_path"), str) and isinstance(inp.get("content"), str):
            writes.pop(inp["file_path"], None); writes[inp["file_path"]] = inp["content"]
        elif name == "Bash" and isinstance(inp.get("command"), str):
            c = inp["command"]
            if POSTED.search(c): c += "".join("\n" + body(p, writes, cwd) for p in BODYFILE.findall(c))
            yield c

def decide(ev, remote):
    """-> the block dict, or None to let the reply end."""
    if remote != "true" or ev.get("stop_hook_active"): return None
    if not os.path.isfile(os.path.join(os.path.dirname(__file__), "..", "..", "tools", "runner", "run_tokens.py")): return None   # no runner (game tree): fail open
    cmds = list(commands(ev["transcript_path"]))
    if not any(POSTED.search(c) and RESULT.search(c) for c in cmds): return None
    if any("run_tokens.py" in c or "TOKENS:" in c for c in cmds): return None
    return {"decision": "block", "reason": REASON}

if __name__ == "__main__":
    try:
        r = decide(json.loads(sys.stdin.read() or "{}"), os.environ.get("CLAUDE_CODE_REMOTE"))
        if r: print(json.dumps(r))
    except Exception: pass
    sys.exit(0)
