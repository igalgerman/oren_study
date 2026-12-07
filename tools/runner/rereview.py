"""#2879: fewer repeat reviews. Plain functions, never raise.
- delta_text: the re-review after a fix round reads only what changed since the last reviewed head; only a show stopper is a new RED.
- own_lines_same / carry_if_same: after a main merge, conflict resolve, rebuild or pre-check fix, when the PR's OWN changed lines are identical, the
  earlier review is carried over with no model run (review log only; never an owner merge OK, CI still runs on the new head).
- rereviews_per_issue: the count after merge, from the review log."""
import re, review_log

BUILT = ("oren2/index.html", "oren2/cf/public/index.html")   # game-tree-ok: path names matched against a diff, nothing is read
SHOW_STOPPERS = "wrong behaviour, data loss, secrets, privacy, money, a weakened gate, a broken test or a broken build"

def delta_text(old, new, repo, points=""):
    """Prompt addition for a re-review of `new` after the reviewed head `old` ('' = no delta: the full review stays)."""
    if not old or not new or old == new: return ""
    return (f"\nThis is a DELTA re-review: the last review was at {old[:7]}, the head is now {new[:7]}. Read only what changed since "
            f"(`gh api repos/{repo}/compare/{old}...{new}`) and whether the earlier points are fixed:\n---\n{(points or '')[-3000:]}\n---\n"
            f"A NEW point blocks (RED) only if it is a show stopper: {SHOW_STOPPERS}. Anything else is a BLUE note. "
            "If the delta cannot be read safely (compare fails, history rewritten, too big to read), do the full review instead.")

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
