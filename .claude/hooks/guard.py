#!/usr/bin/env python3
"""#800: PreToolUse guard for Bash and PowerShell (replaces block-dangerous-git.sh). Parses the command (no regex over raw JSON).
Blocks: merge commands (`gh pr merge`, REST/GraphQL merge and auto-merge calls), every git push whose target is main/master in any
refspec form (main, +main, HEAD:main, HEAD:refs/heads/main, refs/heads/main, :main = delete), forced pushes, mass pushes,
a push with no refspec while the current branch is main/master, deleting main, git clean -x.
Allows lane/<n> pushes (also HEAD:lane/<n>), gh pr create, gh pr comment. Exit 2 = blocked (message on stderr).
#1860 lane A (owner order, read-only): on UserPromptSubmit a task with the lane A mark (tools/runner/owner_order.LANE_A_MARK)
marks the session; from then on every PreToolUse call that writes (owner_order.hook_refuses: Edit/Write/Agent, git push/commit,
scripts, redirects ...) is blocked. `gh issue comment` (the report) and reads pass. The mark lives in a temp folder per session id."""
import json, os, re, shlex, subprocess, sys, tempfile
from pathlib import Path

PROTECTED = ("main", "master")
SPLIT = re.compile(r"\|\||&&|[;|&\n]")
MERGE_API = re.compile(r"(/merge\b|auto_merge|mergePullRequest|enablePullRequestAutoMerge|merge_pull_request)", re.I)

def segments(cmd):
    for part in SPLIT.split(cmd):
        part = part.strip().strip("()`{}")
        if not part: continue
        try: yield shlex.split(part, posix=True)
        except ValueError: yield part.split()

def strip_ref(r):
    r = r.lstrip("+")
    for p in ("refs/heads/", "heads/"):
        if r.startswith(p): r = r[len(p):]
    return r

def is_protected_dst(spec):
    dst = spec.split(":", 1)[1] if ":" in spec else spec          # `src:dst` -> dst; a bare name is its own target
    return strip_ref(dst) in PROTECTED

def current_branch():
    try: return subprocess.run(["git", "rev-parse", "--abbrev-ref", "HEAD"], capture_output=True, text=True, timeout=5).stdout.strip()
    except Exception: return ""

def git_args(tok):
    """tokens after `git`, minus global options -> (subcommand, args)."""
    i = 0
    while i < len(tok):
        t = tok[i]
        if t in ("-C", "-c", "--git-dir", "--work-tree", "--namespace"): i += 2; continue
        if t.startswith("-"): i += 1; continue
        return t, tok[i + 1:]
    return "", []

def check_git(tok, branch=current_branch):
    sub, args = git_args(tok)
    if sub == "push":
        flags = [a for a in args if a.startswith("-") and a != "-"]
        pos = [a for a in args if not a.startswith("-") or a == "-"]
        if any(f in ("-f", "--mirror", "--all", "--prune") or f.startswith("--force") or re.fullmatch(r"-[a-zA-Z]*f[a-zA-Z]*", f) for f in flags):
            return "forced or mass push"
        refs = pos[1:]
        if any(f in ("-d", "--delete") for f in flags) and any(strip_ref(p) in PROTECTED for p in refs): return "deleting main"
        for r in refs:
            if r.startswith("+"): return "forced push (+refspec)"
            if is_protected_dst(r): return "push to the protected branch"
        if (not refs or "HEAD" in refs) and branch() in PROTECTED: return "push of the protected branch"
    elif sub == "branch" and any(a in ("-D", "-d", "--delete") for a in args) and any(strip_ref(a) in PROTECTED for a in args):
        return "deleting main"
    elif sub == "clean" and any(re.fullmatch(r"-[a-zA-Z]*x[a-zA-Z]*", a) for a in args):
        return "git clean -x (deletes ignored files such as .env)"
    return ""

def check_gh(tok):
    pos, i = [], 1
    while i < len(tok):
        if tok[i] in ("-R", "--repo", "--hostname"): i += 2; continue
        if not tok[i].startswith("-"): pos.append(tok[i])
        i += 1
    if pos[:2] == ["pr", "merge"]: return "gh pr merge"
    if pos[:1] == ["api"] and any(MERGE_API.search(t) for t in tok[2:]) and not api_is_read(tok): return "merge via the API"
    return ""

def api_is_read(tok):
    """#1058: a `gh api` call is a read when it has no body flag and its method is GET (or unset): naming auto_merge in a jq filter is fine."""
    for i, t in enumerate(tok):
        # any short cluster holding f/F (-f, -F, -if ...) or a long body flag is a write
        if re.match(r"-[a-zA-Z]*[fF]", t) or re.match(r"--(field|raw-field|input)", t): return False
        m = re.fullmatch(r"(?:-[a-zA-Z]*X|--method)=?(\S*)", t)  # -X, -iX, -XPUT, -iXPUT, --method[=]M
        if m:
            v = m.group(1) or (tok[i + 1] if i + 1 < len(tok) else "")
            if v.upper() != "GET": return False
    return True

def check(cmd, branch=current_branch):
    for tok in segments(cmd):
        while tok and (re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=.*", tok[0]) or tok[0] in ("env", "sudo", "command", "exec", "nohup", "time")): tok = tok[1:]
        if not tok: continue
        exe = re.sub(r"\.exe$", "", tok[0].replace("\\", "/").rsplit("/", 1)[-1]).lower()
        r = ""
        if exe == "git": r = check_git(tok[1:], branch)
        elif exe == "gh": r = check_gh(tok)
        elif exe in ("bash", "sh", "pwsh", "powershell") and len(tok) > 2: r = check(" ".join(tok[2:]), branch)
        elif exe in ("curl", "wget", "python", "python3", "node"):
            line = " ".join(tok)
            if MERGE_API.search(line) and re.search(r"api\.github\.com|graphql", line): r = "merge via the API"
        if r: return r
    return ""

# ---------- #1860 lane A ----------
MARKS = Path(os.environ.get("LANE_A_MARKS") or Path(tempfile.gettempdir()) / "claude-lane-a")

def _owner_order():
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools" / "runner"))
    import owner_order
    return owner_order

def _mark(session):
    return MARKS / re.sub(r"[^A-Za-z0-9_.-]", "_", str(session or "none"))

AUTO_HEAD = re.compile(r"^(?:[A-Z][A-Z0-9 #:()_/-]{5,}|[\[<])")   # an automatic message: an alarm or report head (REPORT #n:), a `[for X] ...` alarm, a `<task-notification>` block; not typed by the owner here

def record_ask(d):
    """#3310 an owner message typed into the inspector session is recorded in the ask ledger by code (Slack messages are recorded by the bridge). Never blocks, never raises."""
    try:
        p = d.get("prompt") or ""
        if not p.strip() or AUTO_HEAD.match(p.strip()) or "SLACK-OWNER-TEXT" in p[:200]: return
        sys.path.insert(0, str(Path(__file__).resolve().parent)); import ask_gate
        if ask_gate.role_of(d) != "inspector": return
        sys.path.insert(0, str(ask_gate.RUNNER)); import ask_ledger; ask_ledger.add(p)
    except Exception: pass

def lane_a(d):
    """None = not a lane A event. Otherwise the reason to block ('' = allowed). A UserPromptSubmit with the mark sets the session mark."""
    ev, session = d.get("hook_event_name") or "", d.get("session_id") or ""
    if ev == "UserPromptSubmit":
        record_ask(d)
        try: oo = _owner_order()
        except Exception: return None
        if oo.is_lane_a_task(d.get("prompt") or ""):
            try: MARKS.mkdir(parents=True, exist_ok=True); _mark(session).write_text("lane A", encoding="utf-8")
            except OSError: pass
        return None
    if not session or not _mark(session).exists(): return None
    try: oo = _owner_order()
    except Exception: return "lane A, and the read-only check could not load"   # fail closed
    tool = d.get("tool_name") or ""
    return f"{tool} writes, and an owner order in lane A is read-only" if oo.hook_refuses(tool, d.get("tool_input") or {}) else ""

def main():
    try: d = json.load(sys.stdin)
    except ValueError: return 0
    why = lane_a(d)
    if why:
        print(f"BLOCKED by the guard (#1860): {why}. Only read, and report with `gh issue comment <n> --body \"...\"`.", file=sys.stderr)
        return 2
    cmd = (d.get("tool_input") or {}).get("command") or ""
    why = check(cmd)
    if why:
        print(f"BLOCKED by the guard (#800): {why}. Ask the orchestrator/owner instead (FLOW.md: never merge, never force, never push to main).", file=sys.stderr)
        return 2
    return 0

if __name__ == "__main__": sys.exit(main())
