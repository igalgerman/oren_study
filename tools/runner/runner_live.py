"""#4915, #5376: the merged PR's LIVE-CHECK (#4912 split: runner.py stays under its ceiling). runner.py re-exports every name here
(`from runner_live import *`); runner names are read through _R() at call time, so a fake set on runner reaches this code."""
import json, re, sys
from datetime import datetime, timezone

def _R(): return sys.modules["runner"]

__all__ = ['LIVE_MERGE_NOT_RUN', 'LIVE_UNPROVEN', 'live_merge_wait', 'pr_live_check', 'smoke_why', 'merged_pr_for_gate']

LIVE_MERGE_NOT_RUN = "LIVE-CHECK not run: merge verification: "

def live_merge_wait(sha, sleep, cwd, tries=None):
    """Return an explanation if the checkout `cwd` cannot prove it contains the merge."""
    R = _R()
    tries = max(1, int(tries or R.CFG.get("live_merge_tries", 3)))
    wait_s = max(0, int(R.CFG.get("live_merge_wait_s", 60)))
    for attempt in range(tries):
        try:
            rc, head = R.run(["git", "rev-parse", "--verify", "HEAD^{commit}"], cwd=cwd, timeout=10)
            if rc:
                return f"git error reading checkout HEAD: {head.strip()[:120]}"
            head = head.strip()
            rc, obj = R.run(["git", "cat-file", "--batch-check=%(objectname) %(objecttype)"],
                            cwd=cwd, input=sha + "\n", timeout=10)
            if rc:
                return f"git error reading merge commit {sha}: {obj.strip()[:120]}"
            if obj.strip() != f"{sha} missing":
                if obj.strip() != f"{sha} commit":
                    return f"unreadable merge commit {sha}: expected a commit object"
                rc, out = R.run(["git", "merge-base", "--is-ancestor", sha, head], cwd=cwd, timeout=10)
                if rc == 0:
                    return ""
                if rc != 1:
                    return f"git error checking merge commit {sha} against checkout HEAD {head}: {out.strip()[:120]}"
        except (OSError, R.subprocess.SubprocessError) as e:
            return f"git error checking merge commit {sha}: {str(e)[:120]}"
        if attempt + 1 < tries:
            sleep(wait_s)
    return f"checkout HEAD {head} does not contain merge commit {sha} after {tries} tries"

LIVE_UNPROVEN = "on main, not yet proven live"
CODE = re.compile(r"(?s)```.*?```|`[^`\n]*`")

# #6659: how a game task's point names a live run or live reading ("a new clip goes live after ..." does not)
NAMED_LIVE = re.compile(r"^[*_ \t]*LIVE\b|(?i:\b(?:the|a) live (?:[\w-]+ ){0,2}(?:site|server|system|run|reading|check)\b|\blive (?:run|reading)\b)")
OWN_LIVE = re.compile(r"^[*_ \t]*LIVE")

def _open_point_why(pr_body, body, named):
    """Why the task still has a live point: a `LIVE-PROOF:` line in the merged PR, or an unticked Acceptance point that matches `named`; else ''."""
    import precheck
    if precheck.LIVE_PROOF.search(CODE.sub("x", pr_body)): return "the merged PR has a `LIVE-PROOF:` line"   # a quoted mention is no line
    unticked = re.sub(r"(?m)^[ \t]*[-*+][ \t]+\[[xX]\].*$", "", body)
    if any(named.search(p) for p in precheck.acceptance_points(unticked)): return "the task has an open `LIVE` Acceptance point"
    return ""

def live_point_why(n, pr_body, *, strict=False):
    """#6628: why a check that only reads repo files is no proof for issue n, else ''. An unreadable task text is a reason too."""
    R = _R()
    rc, out = R.gh("issue", "view", str(n), "--json", "body")
    try: body = None if rc else json.loads(out)["body"]
    except (ValueError, KeyError, TypeError): body = None
    if strict and body is None:
        raise R.remote.ReadRefused("issue body unavailable")
    why = _open_point_why(pr_body, body or "", OWN_LIVE)
    return why or ("the task text is unreadable" if body is None else "")

def merged_pr_for_gate(n, fields, *, strict=False):
    """The recovery gate must distinguish an unreadable PR search from an empty result."""
    R = _R()
    kwargs = dict(run=R.run, state="merged", fields=fields)
    if strict:
        return R.remote.find_pr_repo(n, **kwargs)[0]
    return R.remote.find_pr(n, **kwargs)

def smoke_why(n, body, live, *, strict=False):
    """#6659: why the game site smoke line does not prove game task n (`body` = its text), else ''. A failed check is not this: it goes back to a worker."""
    if live and live[0] is False: return ""
    try: why = _open_point_why((merged_pr_for_gate(n, "number,body", strict=strict) or {}).get("body") or "", body or "", NAMED_LIVE)
    except Exception:
        if strict: raise
        why = "the merged PR is unreadable"
    return f"{LIVE_UNPROVEN}: the game site smoke does not prove this task, because {why} (#6659)" if why else ""

def pr_live_check(n, sleep=None, *, strict=False):
    """#4915: run the merged PR's `LIVE-CHECK: <command>` line (live_cmd allow-list) on the main checkout. -> (ok, line):
    True = the `LIVE:` line to post; False = it ran and failed; None = no line, refused, not a trusted author, unreadable,
    or the merge is not in the checkout."""
    R = _R()
    try:
        p = merged_pr_for_gate(n, "number,body,author,mergeCommit", strict=strict)
    except Exception as e:
        if strict: raise
        return None, f"LIVE-CHECK not run: {str(e)[:120]}"
    try:
        import live_cmd
        if not p or not R.trust.ok(p): return None, "LIVE-CHECK not run: no merged PR by a trusted author"
        cmd = live_cmd.line(p.get("body") or "")
        args, why = live_cmd.argv(cmd)
        if args is None:
            return None, f"LIVE-CHECK not run: {why}"
        merge = p.get("mergeCommit")
        sha = merge.get("oid") if isinstance(merge, dict) else None
        if not isinstance(sha, str) or not re.fullmatch(r"[a-fA-F0-9]{40}(?:[a-fA-F0-9]{24})?", sha):
            return None, LIVE_MERGE_NOT_RUN + "no merge commit with a valid object ID in the PR data"
        day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        with R.live_tree(n) as cwd:   # #5832: a project PR: its own repo's main
            once = None if cwd == R.MAIN_CHECKOUT else 1   # nothing advances a throw-away worktree
            why = live_merge_wait(sha.lower(), R.time.sleep if sleep is None else sleep, cwd, tries=once)
            if why:
                return None, LIVE_MERGE_NOT_RUN + why
            ok, text = live_cmd.run_check(cmd, R.run, cwd, sys.executable, day, timeout=int(R.CFG.get("live_check_s", 60)))
        if ok and args[0] == "grep" and (why := live_point_why(n, p.get("body") or "", strict=strict)):   # #6628: text on main is not the job working
            return None, f"{LIVE_UNPROVEN}: `{cmd}` exit 0 ({day}) only reads repo files, and {why} (#6628)"
        return ok, text
    except Exception as e:
        if strict and isinstance(e, R.remote.ReadRefused): raise
        return None, f"LIVE-CHECK not run: {str(e)[:120]}"
