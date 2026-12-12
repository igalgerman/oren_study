"""#2879: fewer repeat reviews. Plain functions, never raise.
- delta_text: the re-review after a fix round reads only what changed since the last reviewed head; only a show stopper is a new RED.
- own_lines_same / carry_if_same: after a main merge, conflict resolve, rebuild or pre-check fix, when the PR's OWN changed lines are identical, the
  earlier review is carried over with no model run (review log only; never an owner merge OK, CI still runs on the new head).
- rereviews_per_issue: the count after merge, from the review log."""
import os, re, review_log

BUILT = ("oren2/index.html", "oren2/cf/public/index.html")   # game-tree-ok: path names matched against a diff, nothing is read
SHOW_STOPPERS = "wrong behaviour, data loss, secrets, privacy, money, a weakened gate, a broken test or a broken build"

RULES = ("Frozen scope (#3675, review round 2+): review only this delta plus the earlier blockers; a new finding on old code is a follow-up unless it is a verified level 1 (with evidence). "
         "A NEW point blocks (rubric level 1-2) only if it is a show stopper: " + SHOW_STOPPERS + ". Anything else is level 3-5 and never blocks.")

def compare_text(old, new, repo, points=""):
    """Prompt addition for a route that may call `gh api` (the cloud reviewer): re-review of `new` after the reviewed head `old` ('' = full review)."""
    if not old or not new or old == new: return ""
    return (f"\nThis is a DELTA re-review: the last review was at {old[:7]}, the head is now {new[:7]}. Read only what changed since "
            f"(`gh api repos/{repo}/compare/{old}...{new}`) and whether the earlier points are fixed:\n---\n{(points or '')[-3000:]}\n---\n{RULES} "
            "If the delta cannot be read safely (compare fails, history rewritten, too big to read), do the full review instead.")

def narrow(model_sha, red):
    """The round-1 points that narrow a re-review: only when a REAL model review of a recorded head exists. After a pre-check bounce (no model ran) -> '' = the first real review is full."""
    return red if model_sha else ""

def track(model_sha, model_red, ran, sha, points):
    """#2901: the (head, points) of the last REAL model review. A pre-check bounce (ran = {}) changes nothing, so its text never becomes the points a later review is narrowed to."""
    return (sha, points) if ran else (model_sha, model_red)

def git_cwd(wt, fallback):
    """#2950: the folder git runs in. A remote run has no worktree folder (NotADirectoryError), so use the checkout `fallback`."""
    return str(wt) if wt and os.path.isdir(str(wt)) else str(fallback)

def git_delta(git, old, new, main_ref, cap=60000):
    """The runner reads the delta for EVERY route (the credit lane may not run gh or git): the branch's own commits since `old`, a merge of main only by its
    hand edits (`git log -p --remerge-diff old..new --not main`), without the built files. -> text, or None = not safely readable (history rewritten, error, empty, over cap)."""
    try:
        if not old or not new or old == new or git(["merge-base", "--is-ancestor", old, new])[0]: return None
        rc, out = git(["log", "-p", "--remerge-diff", "--no-color", f"{old}..{new}", "--not", main_ref, "--", ".", *[":(exclude)" + b for b in BUILT]])
        return out if not rc and "diff --git" in out and len(out) <= cap else None
    except Exception: return None

def delta_text(old, new, patch, points=""):
    """Prompt addition (every route) for a re-review after a REAL model review of head `old` ('' = none: the full review, no addition). `patch` = git_delta():
    None = say in the comment that this is a full review."""
    if not old or not new or old == new: return ""
    if patch is None: return "\nFULL REVIEW: the change since the last review could not be read safely by the runner (history rewritten, too big or empty); review the whole PR and say so in your comment."
    return (f"\nThis is a DELTA re-review: the last review was at {old[:7]}, the head is now {new[:7]}. Read only this delta (the branch's own commits since, "
            f"the runner read it for you) and whether the earlier points are fixed:\n---\n{(points or '')[-3000:]}\n---\n{RULES}\n=== DELTA ===\n{patch}\n=== END DELTA ===")

def _own_patch(git, base, head):
    """The PR's own changed lines between base and head, without the built files, without line numbers and index hashes."""
    rc, out = git(["diff", "-U0", "--no-color", base, head, "--", ".", *[":(exclude)" + b for b in BUILT]])
    if rc: return None
    return "\n".join(l for l in out.split("\n") if l and not l.startswith(("index ", "@@")))

def own_lines_same(git, old, new, main_ref):
    """True when the PR's own diff (against the merge-base with main) is line for line the same at `old` and `new`. Unreadable = False."""
    try:
        if old == new: return True
        rc1, b1 = git(["merge-base", old, main_ref]); rc2, b2 = git(["merge-base", new, main_ref])
        if rc1 or rc2 or not b1.strip() or not b2.strip(): return False
        a, b = _own_patch(git, b1.strip(), old), _own_patch(git, b2.strip(), new)
        return a is not None and a == b and bool(a)
    except Exception: return False

def carry_if_same(git, pr, old, new, main_ref, runs=None):
    """Carry the Opus review of `old` to `new` when the own lines are identical -> True when a row was written."""
    try: return own_lines_same(git, old, new, main_ref) and review_log.carry(pr, old, new, runs)
    except Exception: return False

def rereviews_per_issue(runs=None):
    """-> (re-review runs, PRs reviewed, ratio). A re-review = a `rereview` row, or a 2nd+ review row of the same PR; a carried head ran no model."""
    rows = review_log.rows(runs)
    carried = {(r.get("pr"), r.get("head")) for r in rows if r.get("kind") == "carry"}
    seen, again = {}, 0
    for r in rows:
        if r.get("kind") not in ("review", "rereview") or (r.get("pr"), r.get("head")) in carried: continue
        seen[r["pr"]] = seen.get(r["pr"], 0) + 1
        if r["kind"] == "rereview" or seen[r["pr"]] > 1: again += 1
    return again, len(seen), round(again / len(seen), 2) if seen else 0.0

if __name__ == "__main__":          # python3 tools/runner/rereview.py -> the two counts of #2879 (numbers only, no play data)
    import json, os, causes
    from pathlib import Path
    d = Path(os.environ.get("RUNNER_RUNS") or Path(__file__).resolve().parent / ".runs")
    ev = []
    try: ev = [json.loads(l) for l in (d / "stats.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    except (OSError, ValueError): pass
    again, prs, ratio = rereviews_per_issue(str(d))
    print(f"RE-REVIEWS: {again} re-reviews over {prs} reviewed PRs = {ratio} per PR (#2879)")
    print("FIRST-FIX REASONS: " + causes.first_fix_reasons(ev))
