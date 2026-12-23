#!/usr/bin/env python3
"""#5044 owner script (#2051; agents never run it: it edits .claude/settings.json): installs the tokens Stop hook on MAIN, so every cloud session gets it.
The hook (.claude/hooks/tokens_gate.py, its source is HOOK below): in a cloud session (CLAUDE_CODE_REMOTE=true) that posted a RESULT:/VERDICT:/TEST: comment with gh
but ran neither run_tokens.py nor wrote a TOKENS: line in any Bash command or posted body file (#5054), the reply may not end once: "run run_tokens.py and post the same comment again
with the TOKENS line". stop_hook_active passes (never loops); any error fails open.
It never touches your working copy: it takes .claude/settings.json from origin/main, writes the hook and adds ONE Stop entry in a temporary git worktree on the
new branch owner/5044-tokens-hook, commits, pushes and opens the PR (tools/file.py pr). You then press Merge in GitHub.
Changes NOTHING when: main already has it (a second run), the settings file looks unexpected (not JSON, `hooks` not a dict, `Stop` not a list), or a different
tokens_gate.py is already on main.
Backup first: main's .claude/settings.json is copied OUTSIDE the repo (your temp folder; the path is printed).
Undo: before the merge, close the PR (the script prints the branch delete command); after the merge, revert its commit.
Run from any folder: python3 tools/owner_scripts/install_tokens_stop_hook.py   (add --check to only print what it would do; any other flag stops with exit 2)"""
import argparse, json, subprocess, sys, tempfile
from pathlib import Path

BASE = "owner/5044-tokens-hook"
SETTINGS = Path(".claude") / "settings.json"
HOOK_FILE = Path(".claude") / "hooks" / "tokens_gate.py"
ENTRY = {"hooks": [{"type": "command", "command": 'for P in python3 python "$HOME/miniforge3/python.exe"; do "$P" -c "" 2>/dev/null && break; done; '
                    '"$P" "$CLAUDE_PROJECT_DIR/.claude/hooks/tokens_gate.py"', "timeout": 10}]}
TITLE = "Tokens Stop hook for cloud sessions (#5044)"
BODY = ("Owner script `tools/owner_scripts/install_tokens_stop_hook.py`: adds .claude/hooks/tokens_gate.py and its Stop entry in .claude/settings.json. "
        "A cloud session that posts RESULT:/VERDICT:/TEST: without a TOKENS line is asked once to run run_tokens.py and post again (#2051). "
        "Test: tools/runner/test_tokens_gate.py. Undo: close this PR, or revert it after the merge.\n\nRefs #5044")

HOOK = r'''#!/usr/bin/env python3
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
'''

def plan(settings_text, hook_text):
    """-> (status, new settings text). status: 'done' (already installed), 'change', or the reason it looks unexpected."""
    try: st = json.loads(settings_text)
    except ValueError: return "the settings file is not JSON", None
    hooks = st.get("hooks") if isinstance(st, dict) else None
    if not isinstance(hooks, dict): return "`hooks` in the settings file is not a dict", None
    stop = hooks.setdefault("Stop", [])
    if not isinstance(stop, list): return "`Stop` in the settings file is not a list", None
    if hook_text is not None and hook_text != HOOK: return "a different tokens_gate.py is already there", None
    have = "tokens_gate.py" in json.dumps(stop)
    if have and hook_text == HOOK: return "done", None
    if not have: stop.append(ENTRY)
    return "change", json.dumps(st, indent=2, ensure_ascii=False) + "\n"

def install(tree):
    """Writes the hook and the Stop entry into the checkout `tree`. -> (0 done/already, 1 nothing changed: unexpected; message)."""
    s, h = Path(tree) / SETTINGS, Path(tree) / HOOK_FILE
    try: text = s.read_text(encoding="utf-8")
    except OSError: return 1, "No .claude/settings.json. Nothing changed."
    status, new = plan(text, h.read_text(encoding="utf-8") if h.exists() else None)
    if status == "done": return 0, "Already installed. Nothing changed."
    if status != "change": return 1, f"Unexpected: {status}. Nothing changed."
    h.parent.mkdir(parents=True, exist_ok=True)
    h.write_text(HOOK, encoding="utf-8", newline="\n"); s.write_text(new, encoding="utf-8", newline="\n")
    return 0, "Installed."

def git(root, *a):
    p = subprocess.run(["git", *a], cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return p.returncode, (p.stdout or "") + (p.stderr or "")

def branch_name(root):
    """First free branch name (here and on GitHub): BASE, BASE-2, BASE-3 ..."""
    for i in range(1, 50):
        b = BASE if i == 1 else f"{BASE}-{i}"
        if git(root, "rev-parse", "--verify", "-q", "refs/heads/" + b)[0] != 0 and git(root, "ls-remote", "--exit-code", "--heads", "origin", b)[0] != 0: return b
    return BASE

def default_pr(root, branch):
    return subprocess.run([sys.executable, "tools/file.py", "pr", "--wait", "--path", ".claude/settings.json", "--head", branch, "--title", TITLE, "--body", BODY], cwd=root).returncode

def main(root=None, open_pr=None, tmp=None, check=False):
    """check=True: change nothing (no fetch, no backup, no branch, no PR), print what would happen.
    -> 0 done / already done, 1 nothing changed (a reason is printed), 2 stopped half-way (what to undo is printed)."""
    root = Path(root or Path(__file__).resolve().parents[2])   # #4100: the repo root from this file, not the current folder
    if not (root / ".git").exists(): print("Not a git checkout. Nothing changed."); return 1
    if check: print("CHECK (dry run): nothing will be changed; reading the local copy of origin/main (no fetch).")
    rc, out = (0, "") if check else git(root, "fetch", "-q", "origin", "main")
    if rc: print(f"Cannot fetch main from GitHub: {out.strip()[:200]}. Nothing changed."); return 1
    rc, text = git(root, "show", f"origin/main:{SETTINGS.as_posix()}")
    if rc: print("Cannot read .claude/settings.json on main. Nothing changed."); return 1
    rc, hook = git(root, "show", f"origin/main:{HOOK_FILE.as_posix()}")
    status, _ = plan(text, hook if rc == 0 else None)
    if status == "done": print("Already on main. Nothing changed."); return 0
    if status != "change": print(f"Unexpected on main: {status}. Nothing changed."); return 1
    branch = branch_name(root)
    if check:
        print(f"CHECK: would back up main's .claude/settings.json outside the repo, write {HOOK_FILE.as_posix()} and add one Stop entry on branch {branch} "
              "in a temporary worktree, commit, push, open the PR. Nothing changed."); return 0
    tmp = Path(tmp or tempfile.mkdtemp(prefix="owner-5044-")); tmp.mkdir(parents=True, exist_ok=True)
    backup = tmp / "settings.json.bak-5044"
    backup.write_text(text, encoding="utf-8")
    print(f"Backup of main's .claude/settings.json: {backup}")
    wt = tmp / "wt"
    rc, out = git(root, "worktree", "add", "-q", "-b", branch, str(wt), "origin/main")
    if rc: print(f"Cannot make the temporary worktree: {out.strip()[:200]}. Nothing changed."); return 1
    try:
        rc, msg = install(wt)
        if rc: print(msg + f" Undo: git branch -D {branch}"); return 1
        for step in (("add", SETTINGS.as_posix(), HOOK_FILE.as_posix()), ("commit", "-q", "-m", TITLE), ("push", "-q", "-u", "origin", branch)):
            rc, out = git(wt, *step)
            if rc:
                print(f"git {step[0]} failed: {out.strip()[:200]}\nUndo: git branch -D {branch}" + (f" and git push origin --delete {branch}" if step[0] == "push" else "")); return 2
    finally:
        git(root, "worktree", "remove", "--force", str(wt))
    if (open_pr or default_pr)(root, branch):
        print(f"The branch {branch} is pushed, but opening the PR failed. Open it on GitHub, or undo: git push origin --delete {branch}"); return 2
    print(f"Done: PR opened from {branch}. Press Merge on it in GitHub. Undo: close the PR and run git push origin --delete {branch} (after the merge: revert it).")
    return 0

def parse(argv):
    """Strict: any unknown flag or argument -> error, exit code 2 (argparse), before any change."""
    ap = argparse.ArgumentParser(description="#5044 owner script", allow_abbrev=False)
    ap.add_argument("--check", action="store_true", help="dry run: change nothing, print what would be done")
    return ap.parse_args(argv)

if __name__ == "__main__":
    try: import _start; _start.begin(__file__)   # #4100: repo root from this file, not the current folder; #4113: a held script refuses
    except ModuleNotFoundError: pass   # a lone copy of the script (no _start.py next to it) runs as before
    sys.exit(main(check=parse(sys.argv[1:]).check))
