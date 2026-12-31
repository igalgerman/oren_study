#!/usr/bin/env python3
"""#3345 Read-only: how many raw `hc send` shell calls (vs `msg.py send`) the Claude Code transcripts of the last 24 h hold. Counts only, never text.
Run: python3 tools/runner/count_raw_hc_send.py   (root: $CLAUDE_PROJECTS or ~/.claude/projects). Prints `raw=N msg=N transcripts=N`."""
import json, os, re, sys, time
from pathlib import Path
MSG = re.compile(r"msg\.py send\b")
ASSIGN = re.compile(r"\w+\+?=")
HEREDOC = re.compile(r"[ \t]*(['\"]?)\\?([^\s'\";&|<>()]+)\1")
PREFIX = {"then", "do", "else", "elif", "if", "while", "until", "!", "{", "time", "env", "command", "exec", "nohup", "sudo", "nice", "xargs", "timeout"}

def _scan(s, i, end, out):
    """#6831: a small shell reader: appends each simple command (its words, quotes resolved) to `out`; comments and heredoc bodies are skipped. -> index after `end`."""
    words, word, docs, n = [], None, [], len(s)
    def cut(command=False):
        nonlocal words, word
        if word is not None: words.append(word); word = None
        if command and words: out.append(words); words = []
    while i < n:
        c = s[i]
        if c == end: cut(True); return i + 1
        if c == "\\":
            if s[i + 1:i + 2] != "\n": word = (word or "") + s[i + 1:i + 2]
            i += 2
        elif c == "'":
            j = s.find("'", i + 1); j = n if j < 0 else j
            word = (word or "") + s[i + 1:j]; i = j + 1
        elif c == '"':
            word = word or ""; i += 1
            while i < n and s[i] != '"':
                if s[i] == "\\": word += s[i + 1:i + 2]; i += 2
                elif s.startswith("$(", i) and not s.startswith("$((", i): i = _scan(s, i + 2, ")", out)
                elif s[i] == "`": i = _scan(s, i + 1, "`", out)
                else: word += s[i]; i += 1
            i += 1
        elif s.startswith("$((", i) or s.startswith("((", i):      # arithmetic: its `<<` is not a heredoc
            j = s.find("))", i); i = n if j < 0 else j + 2
        elif s.startswith("$(", i): word = word or ""; i = _scan(s, i + 2, ")", out)
        elif c == "`": word = word or ""; i = _scan(s, i + 1, "`", out)
        elif c == "(": cut(True); i = _scan(s, i + 1, ")", out)
        elif c == "#" and word is None:
            j = s.find("\n", i); i = n if j < 0 else j
        elif s.startswith("<<<", i): cut(); i += 3
        elif s.startswith("<<", i):
            cut(); i += 2; tabs = s[i:i + 1] == "-"; m = HEREDOC.match(s, i + tabs)
            if m: docs.append((m[2], tabs)); i = m.end()
        elif c == "\n":
            cut(True); i += 1
            for mark, tabs in docs:
                while i < n:
                    j = s.find("\n", i); j = n if j < 0 else j
                    line, i = s[i:j].rstrip("\r"), j + 1
                    if (line.lstrip("\t") if tabs else line) == mark: break
            docs = []
        elif c in "<>" or s.startswith("&>", i):
            cut(); i += 2 if s[i + 1:i + 2] in ("&", "|", ">") else 1
        elif c in ";&|": cut(True); i += 1
        elif c in " \t\r": cut(); i += 1
        else: word = (word or "") + c; i += 1
    cut(True)
    return n

def _calls_send(words):
    """True when this simple command really runs `hc send` (not its help)."""
    w = list(words)
    while w and (ASSIGN.match(w[0]) or w[0] in PREFIX):
        head = w.pop(0)
        if head == "command" and w[:1] in (["-v"], ["-V"]): return False
        while head in PREFIX and w and w[0].startswith("-"): w.pop(0)
        if head == "timeout" and w: w.pop(0)      # the duration
    if not w: return False
    name = w[0].replace("\\", "/").rsplit("/", 1)[-1].lower()
    if name in ("bash", "sh", "zsh"):
        for k, a in enumerate(w[1:-1], 1):
            if re.fullmatch(r"-[a-z]*c", a): return is_raw(w[k + 1])
    if name == "eval": return is_raw(" ".join(w[1:]))
    return name in ("hc", "hc.exe", "hc.cmd") and w[1:2] == ["send"] and not {"--help", "-h"} & set(w[2:])

def is_raw(cmd):
    """#6831: does this shell text call `hc send`? Quoted text, heredoc bodies, comments and search patterns are not calls."""
    if "send" not in cmd: return False
    out = []; _scan(cmd, 0, None, out)
    return any(_calls_send(w) for w in out)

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
                    raw += is_raw(cmd); msg += bool(MSG.search(cmd))
    return {"raw": raw, "msg": msg, "transcripts": n}

def render(r): return f"raw={r['raw']} msg={r['msg']} transcripts={r['transcripts']}"

def main(argv):
    if argv: print("usage: count_raw_hc_send.py (no arguments)", file=sys.stderr); return 2
    root = Path(os.environ.get("CLAUDE_PROJECTS") or Path.home() / ".claude" / "projects")
    print(render(count(root))); return 0

if __name__ == "__main__": sys.exit(main(sys.argv[1:]))
