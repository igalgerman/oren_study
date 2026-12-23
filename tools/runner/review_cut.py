"""#4356 token cut 4: the reviewer gets the diff + the issue's Acceptance list (not the whole task thread), and a head that already has a review is
not reviewed again. Config `review_cut` (default true; false = today's behaviour: full thread, every head reviewed). Plain functions; never raise."""
import re, review_log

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

BUILT = ("oren2/index.html", "oren2/cf/public/index.html")   # game-tree-ok: path names matched against a diff, nothing is read
ONE_CONTEXT_CAP = 60000

def one_context(cfg):
    """#4858 A/B switch (config `review_one_context`, default False = today's review)."""
    return bool((cfg or {}).get("review_one_context", False))

def _drop_built(diff):
    parts = re.split(r"(?m)^(?=diff --git )", diff or "")
    return "".join(p for p in parts if not any(p.startswith(f"diff --git a/{b} ") for b in BUILT))

def one_context_text(acceptance, diff, cap=ONE_CONTEXT_CAP):
    """Pure (#4858): the prompt block of the one-context review: no skill, no sub-agents, Standards + Spec in one comment; the runner pastes the Acceptance
    list and the diff (built files dropped). diff None = a delta re-review (its delta is already in the prompt); a diff over `cap` is not pasted."""
    d = None if diff is None else _drop_built(diff)
    head = ("\nONE CONTEXT (A/B trial #4858): this replaces the mp-code-review step above: do NOT load that skill and start NO sub-agents; review in this one context "
            "and write two headings in your one comment: Standards (CLAUDE.md + FLOW.md) and Spec (the Acceptance list below). The runner read the Acceptance list"
            + (" and the diff" if d and len(d) <= cap else "") + " for you: do not fetch them again (open a file only to check a line in its context).")
    if d is not None and len(d) > cap: head += " The diff was too big to paste: read it yourself (`gh pr diff`)."
    body = f"\n=== ACCEPTANCE ===\n{(acceptance or '(none found: read the issue)')[:6000]}\n=== END ACCEPTANCE ==="
    if d and len(d) <= cap: body += f"\n=== DIFF ===\n{d}\n=== END DIFF ==="
    return head + body

CARRY_PER_PASS = 6
def carry_new_heads(prs, seen, skip, save, cancelled=lambda: False, log=lambda t: None, limit=CARRY_PER_PASS):
    """#4633, pure (the watchdog's main_only_carry_tick): each open non-draft PR head is asked once (skip(pr, sha) -> reason or ''). seen = {pr: head} of the heads already asked.
    #5068: saved after EVERY head and at most `limit` new heads a pass: before, the list was saved only at the end, so a pass cut at 120 s asked every PR again, pass after pass (64 and 98 GitHub calls).
    A step that was cut off gets no answers any more: that head is not marked as asked, the next pass asks it. -> the numbers asked in this pass."""
    nums, asked = {str(p["number"]) for p in prs}, []
    for k in [k for k in seen if k not in nums]: del seen[k]
    for p in prs:
        n, sha = p["number"], p.get("headRefOid") or ""
        if p.get("isDraft") or not sha or seen.get(str(n)) == sha: continue
        if len(asked) >= limit or cancelled(): break
        why = skip(n, sha)
        if not why and cancelled(): break
        seen[str(n)] = sha; asked.append(n); save(seen)
        if why: log(f"#4633 main-only carry: PR #{n} head {sha[:7]}: {why}: no model run, the Opus PASS carries")
    if not asked: save(seen)
    return asked
