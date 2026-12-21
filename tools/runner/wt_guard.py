"""#4727: the folder a local review/fix terminal starts in. A cloud lane has no worktree folder (or it was cleaned), and a terminal started in a
missing folder dies (bash spawn_failed, os error 267). ensure() recreates it from the PR branch (git worktree add), else returns `fallback`
(the checkout for a read-only review, #2950; None for a fix, which must never run in the owner's checkout). Every repair is logged."""
import os

def ensure(wt, br, git, fallback, log, remote="origin"):
    """wt: lane folder; br: the PR head branch; git(args, cwd=None) -> (rc, out) run in the checkout; log(text). -> folder (str) or `fallback`."""
    wt = str(wt)
    if os.path.isdir(wt): return wt
    try:
        git(["worktree", "prune"])                              # the folder was removed by hand: git may still list it
        rc, out = git(["fetch", "-q", remote, br])
        if not rc:
            rc, out = git(["worktree", "add", "-q", "-B", br, wt, f"{remote}/{br}"])
        if not rc and os.path.isdir(wt):
            log(f"[runner] #4727: worktree {wt} was missing: recreated from {remote}/{br}")
            return wt
        err = (out or "").strip()[:200]
    except Exception as e: err = repr(e)
    log(f"[runner] #4727: worktree {wt} was missing and could not be recreated ({err}): " + (f"using {fallback}" if fallback else "not started"))
    return str(fallback) if fallback else None
