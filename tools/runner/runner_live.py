"""#4915, #5376: the merged PR's LIVE-CHECK (#4912 split: runner.py stays under its ceiling). runner.py re-exports every name here
(`from runner_live import *`); runner names are read through _R() at call time, so a fake set on runner reaches this code."""
import re, sys
from datetime import datetime, timezone

def _R(): return sys.modules["runner"]

__all__ = ['LIVE_MERGE_NOT_RUN', 'live_merge_wait', 'pr_live_check']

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

def pr_live_check(n, sleep=None):
    """#4915: run the merged PR's `LIVE-CHECK: <command>` line (live_cmd allow-list) on the main checkout. -> (ok, line):
    True = the `LIVE:` line to post; False = it ran and failed; None = no line, refused, not a trusted author, unreadable,
    or the merge is not in the checkout."""
    R = _R()
    try:
        import live_cmd
        p = R.remote.find_pr(n, run=R.run, state="merged", fields="number,body,author,mergeCommit")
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
            return live_cmd.run_check(cmd, R.run, cwd, sys.executable, day, timeout=int(R.CFG.get("live_check_s", 60)))
    except Exception as e: return None, f"LIVE-CHECK not run: {str(e)[:120]}"
