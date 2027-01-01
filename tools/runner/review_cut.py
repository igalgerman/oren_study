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

def still_covers(pr, old, new, runs, cfg, git, main_ref):
    """The one test of skip_main_merge and the loop gate's shadow, no write: `old` has an Opus medium+ PASS and `new` is only clean merges of main on it (the PR's own
    diff is unchanged), or only the runner's own scripts changed it (#5719, script_heads.keeps)."""
    import mechsync, script_heads, small_review
    if not enabled(cfg) or not review_log.opus_pass(pr, old, runs):
        return False
    scoped = small_review.carry_policy(pr, old, new, runs, cfg, git, main_ref)
    if scoped is not None:
        return scoped
    return bool(mechsync.only_main_moved(git, old, new, main_ref) or script_heads.keeps(git, pr, old, new, main_ref, runs))

def skip_main_merge(pr, old, new, runs, cfg, git, main_ref):
    """True when the PASS of `old` still covers `new` (still_covers: clean merges of main, or changes of the runner's scripts only): the
    review is carried to `new` (no model run, CI decides). False for anything else, also when it cannot tell."""
    if not old or not new or old == new: return False
    try:
        if not still_covers(pr, old, new, runs, cfg, git, main_ref): return False
        if review_log.carry(pr, old, new, runs):
            row = review_log.last_on_head(pr, new, runs) or {}
            if (cfg or {}).get("small_review", True) is True and row.get("repo"):
                import small_review
                small_review.log_skip(pr, new, row.get("task"), {"repo": row["repo"], "scope": "skipped"}, "same-own-lines", runs)
            return True
        return review_log.opus_pass(pr, new, runs)
    except Exception: return False

def skip_head(pr, head, runs, cfg, git_factory, main_ref, opus_only=True):
    """#4611: THE one check before any model run (review, re-review, gap review, Opus approver) for `head`: -> 'same-head' (this exact head already has a review PASS
    in the log; #4444: always an Opus medium+ one, the merge gate reads that row; `opus_only` is kept for old callers and no longer changes it) | 'main-merge' (only clean merges of main, or #5719 pushes of the runner's own scripts, on the newest Opus-PASSed head: the PASS is carried to `head`, CI decides)
    | '' (run the model). git_factory() -> git(args) -> (rc, out) is called only when an older Opus PASS head exists. Never raises (any doubt = '')."""
    if not enabled(cfg) or not head: return ""
    try:
        if review_log.opus_pass(pr, head, runs): return "same-head"
        old = review_log.last_opus_pass_head(pr, runs)
        if old and old != head and skip_main_merge(pr, old, head, runs, cfg, git_factory(), main_ref): return "main-merge"
    except Exception: pass
    return ""

BUILT = ("oren2/index.html", "oren2/cf/public/index.html")   # game-tree-ok: path names matched against a diff, nothing is read
ONE_CONTEXT_ACC_CAP = 2000   # Windows' command line leaves about 5800 chars for the whole prompt (remote.cap_prompt): a longer list is cut, the reviewer reads the rest

def one_context(cfg, pr, runs=None):
    """#4858 / #5615: is PR `pr` reviewed in one context? Config `review_one_context` on = odd PR numbers only, until the trial switches itself off (review_trial.py)."""
    if not (cfg or {}).get("review_one_context") or int(pr) % 2 == 0: return False
    import review_trial
    return not review_trial.load(runs).get("off")

def trial_arm(cfg, pr, plan, block, runs=None):
    """#5615: the half of the trial a cloud review prompt is in: 'one' (it has the ONE CONTEXT block) | 'today' (an even PR while the trial runs) | '' (a light review, no trial)."""
    if block: return "one"
    return "today" if int(pr) % 2 == 0 and not (plan or {}).get("light") and one_context(cfg, 1, runs) else ""

def _drop_built(diff):
    """The diff without the built files (#5578: the review claim key)."""
    parts = re.split(r"(?m)^(?=diff --git )", diff or "")
    return "".join(p for p in parts if not any(p.startswith(f"diff --git a/{b} ") for b in BUILT))

ONE_CONTEXT_MARK = "ONE CONTEXT (A/B trial"      # skill_usage.role_of and remote.cap_prompt find the block by it
ONE_CONTEXT_END = "=== END ACCEPTANCE ==="

def one_context_text(acceptance, n, pr, repo, cap=ONE_CONTEXT_ACC_CAP):
    """Pure (#4858): the prompt block of the one-context review: no skill, no sub-agents, Standards + Spec in one comment; the runner pastes the Acceptance
    list, never the diff (#5615: it made the launch cap cut this block). remote.cap_prompt keeps this block whole and cuts the text around it, so the block
    itself names every line the comment must have (TOKENS and SKILLS-USED too)."""
    import severity      # here, not at the top: severity is not needed for the other cuts
    acc = acceptance or "(none found: read the issue)"
    if len(acc) > cap: acc = f"{acc[:cap]}\n[cut: read the whole list: `python3 tools/runner/view.py acceptance {n}`]"
    return (f"\n{ONE_CONTEXT_MARK} #4858): this replaces the mp-code-review step above: do NOT load that skill and start NO sub-agents; review in this one context. "
            "CLAUDE.md is already loaded: do not read it again; open FLOW.md only for a section you need. "
            f"Read the diff with `gh pr diff {pr} --repo {repo}` (ignore the built index.html files; a re-review reads only the delta this prompt names). "
            f"Post ONE comment ({severity.post_how(severity.rest_post(repo, pr))}) with two headings: Standards (CLAUDE.md + FLOW.md) and Spec (the Acceptance list below, "
            "read for you: do not fetch it again). End it with these plain lines: `TEST: T0|T1|T2|T3`; the `TOKENS: ...` line that `python3 tools/runner/run_tokens.py` prints "
            "(run it last); `SKILLS-USED: none` (or the skills you did load); and as the last line one of `VERDICT: PASS`, `VERDICT: PASS-NOTES <notes>`, "
            "`VERDICT: PURPLE <question> merge-safe|hold` or `VERDICT: FIX <points>`."
            f"\n=== ACCEPTANCE ===\n{acc}\n{ONE_CONTEXT_END}")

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
