"""#4356 token cut 4: the reviewer gets the diff + the issue's Acceptance list (not the whole task thread), and a head that already has a review is
not reviewed again. Config `review_cut` (default true; false = today's behaviour: full thread, every head reviewed). Plain functions; never raise."""
import review_log

def enabled(cfg):
    return bool((cfg or {}).get("review_cut", True))

def issue_read(n, py, cfg):
    """The prompt part that tells the reviewer what to read of the issue: the Acceptance list only (cut on), or the whole thread (cut off)."""
    if enabled(cfg):
        return (f"the issue's Acceptance list (`{py} tools/runner/view.py acceptance {n}`: title + its `## Acceptance` section; the whole thread only if a point is unclear: "
                f"`{py} tools/runner/view.py issue {n}`)")
    return f"the issue with its comments (`{py} tools/runner/view.py issue {n}` (trusted authors only))"

def skip_same_head(pr, head, runs, cfg):
    """-> the log verdict ('pass' / 'notes') when this exact head already has an OPUS medium+ review PASS in the review log and the cut is on, else ''. The merge
    gate reads the same row (opus_pass), so a skip on any other model's PASS would stall it (#4444): no Opus row, no skip."""
    if not enabled(cfg) or not head: return ""
    try: return review_log.pass_on_head(pr, head, runs) if review_log.opus_pass(pr, head, runs) else ""
    except Exception: return ""

def skip_main_merge(pr, old, new, runs, cfg, git, main_ref):
    """True when `new` is only clean merges of main on top of the reviewed `old` (the PR's own diff is unchanged) and `old` has an Opus medium+ PASS: the
    review is carried to `new` (no model run, CI decides). False for anything else, also when it cannot tell."""
    if not enabled(cfg) or not old or not new or old == new: return False
    try:
        import mechsync
        if not review_log.opus_pass(pr, old, runs): return False
        if not mechsync.only_main_moved(git, old, new, main_ref): return False
        return bool(review_log.carry(pr, old, new, runs)) or review_log.opus_pass(pr, new, runs)
    except Exception: return False

def skip_head(pr, head, runs, cfg, git_factory, main_ref, opus_only=True):
    """#4611: THE one check before any model run (review, re-review, gap review, Opus approver) for `head`: -> 'same-head' (this exact head already has a review PASS
    in the log; #4444: always an Opus medium+ one, the merge gate reads that row; `opus_only` is kept for old callers and no longer changes it) | 'main-merge' (only clean merges of main on the newest Opus-PASSed head: the PASS is carried to `head`, CI decides)
    | '' (run the model). git_factory() -> git(args) -> (rc, out) is called only when an older Opus PASS head exists. Never raises (any doubt = '')."""
    if not enabled(cfg) or not head: return ""
    try:
        if review_log.opus_pass(pr, head, runs): return "same-head"
        old = review_log.last_opus_pass_head(pr, runs)
        if old and old != head and skip_main_merge(pr, old, head, runs, cfg, git_factory(), main_ref): return "main-merge"
    except Exception: pass
    return ""
