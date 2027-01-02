"""#4915: the worker's `LIVE-CHECK: <command>` PR body line. After the merge of a not-game issue the runner runs the command itself
(read-only allow-list, a timeout, in the main checkout) and on exit 0 posts the issue's `LIVE:` line and closes it: no orchestrator model wake.
A refused, failing or missing check changes nothing: finish_issue's old path runs (#4037). So does a passing `grep` while a live point
is open (runner_live.live_point_why, #6628): text on main is no proof that it works.
Allowed (no shell: the line is split with shlex and run as a list; ; | & < > $ and backquotes inside are refused):
  grep [-n -i -E -F -w -l -q -x -o -c ...] <pattern> <repo file>...      a line is in a file on main (exit 0 = found); no dot folders (.github is fine), no local config
  curl -s[SfLI] https://<url>                                            a page answers (use -f so an HTTP error fails)
  python3 tools/owner_scripts/<x>.py ... --check                         an owner script's dry run (they refuse unknown flags, #1673)"""
import re, shlex, shutil
from pathlib import Path

LINE_RE = re.compile(r"^\s*LIVE-CHECK:\s*`?([^`\r\n]+?)`?\s*$", re.M)
SHELL = set(";|&<>$`\r\n")
GREP_FLAGS = set("nicEFwlLqxosvhHc")   # no -r: a named file only, never a tree walk
CURL_FLAGS = set("sSfLI")
CURL_LONG = {"--silent", "--show-error", "--fail", "--location", "--head"}
SCRIPT_RE = re.compile(r"^tools/owner_scripts/[A-Za-z0-9_\-]+\.py$")

MISSING = "LIVE-CHECK not run: program not found: "

def line(body):
    """The first `LIVE-CHECK:` command of a PR body, or ''."""
    m = LINE_RE.search(body or "")
    return m.group(1).strip() if m else ""

def _repo_path(p):
    """A tracked-looking file of the checkout: relative, no dot folder or dot file (the runner's own state; .github is public text), no local config."""
    if not p or p.startswith(("-", "/", "\\", "~")) or ":" in p: return False
    parts = re.split(r"[/\\]", p)
    return not any(x.startswith(".") and x not in (".", ".github") or ".local" in x.lower() for x in parts)

def argv(cmd):
    """-> (argv list, '') when the command is on the allow-list, else (None, why)."""
    if not cmd: return None, "no LIVE-CHECK line"
    if SHELL & set(cmd): return None, "shell characters are not allowed"
    try: a = shlex.split(cmd)
    except ValueError as e: return None, f"unreadable: {e}"
    if not a: return None, "empty"
    prog, rest = a[0], a[1:]
    if prog == "grep":
        flags = [x for x in rest if x.startswith("-")]
        args = [x for x in rest if not x.startswith("-")]
        if any(x.startswith("--") or not x[1:] or not set(x[1:]) <= GREP_FLAGS for x in flags): return None, "grep: only short read flags (-n -i -E -F -w -l -q -x -o -c ...)"
        if len(args) < 2 or not all(_repo_path(p) for p in args[1:]): return None, "grep: a pattern and repo-relative files (no .., no absolute path, no dot folder, no local config)"
        return a, ""
    if prog == "curl":
        urls = [x for x in rest if not x.startswith("-")]
        flags = [x for x in rest if x.startswith("-")]
        if len(urls) != 1 or not re.match(r"^https://[A-Za-z0-9.\-]+(/\S*)?$", urls[0]): return None, "curl: exactly one https:// URL"
        if not all(x in CURL_LONG or (not x.startswith("--") and x[1:] and set(x[1:]) <= CURL_FLAGS) for x in flags): return None, "curl: only -s -S -f -L -I"
        return a, ""
    if prog in ("python3", "python"):
        if not rest or not SCRIPT_RE.match(rest[0]) or "--check" not in rest[1:]: return None, "python: only tools/owner_scripts/<x>.py ... --check"
        if not all(re.match(r"^[A-Za-z0-9_\-=.,:/]+$", x) and ".." not in x for x in rest[1:]): return None, "python: plain arguments only"
        return a, ""
    return None, f"{prog}: not on the allow-list (grep, curl, python3 tools/owner_scripts/<x>.py --check)"

def _grep():
    """#5159: the PC's PATH has Git\\cmd but not Git\\usr\\bin: when `grep` is not on PATH, use the one that ships with Git."""
    git = None if shutil.which("grep") else shutil.which("git")
    for up in list(Path(git).resolve().parents)[1:3] if git else []:      # <Git>/cmd/git.exe or <Git>/mingw64/bin/git.exe
        g = up / "usr" / "bin" / "grep.exe"
        if g.is_file(): return str(g)
    return "grep"

def run_check(cmd, run, cwd, py, day, timeout=60):
    """-> (ok, text). ok True: text is the `LIVE:` line to post; False: the check ran and failed; None: no line, refused, or the program is missing.
    run(argv, cwd=..., timeout=...) -> (rc, out) (the runner's run); py = the python used for python3/python."""
    a, why = argv(cmd)
    if a is None: return None, f"LIVE-CHECK not run: {why}"
    if a[0] in ("python3", "python"): a = [py, *a[1:]]
    prog = a[0]
    if prog == "grep": a = [_grep(), *a[1:]]
    try: rc, out = run(a, cwd=str(cwd), timeout=timeout)
    except FileNotFoundError: return None, f"{MISSING}{prog}"
    except Exception as e: return False, f"LIVE-CHECK failed ({day}): {type(e).__name__}"
    # #5924: the command's output never goes into the line: the line is a comment on a public issue and the command reads this machine's files
    if rc == 0: return True, f"LIVE: LIVE-CHECK ok on main ({day}): `{cmd}` exit 0"
    return False, f"LIVE-CHECK failed ({day}): `{cmd}` exit {rc}"
