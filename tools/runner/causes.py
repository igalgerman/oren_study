"""#2472: why did a runner start / a fix round happen? A cause code on every `start` event and on every fix event of .runs/stats.jsonl,
and the daily CAUSES line of the night report (top causes of starts and fix events, share of fix events with a cause). Pure, read-only."""
import re
FIX_EVENTS = ("review_fix", "precheck_fix", "test_fail", "resolve", "fix_done")
_AFTER = {"review_fix": "review_fix", "fix_done": "review_fix", "resolve": "review_fix", "precheck_fix": "review_fix", "test_fail": "review_fix",
          "parked": "limit_park", "blocked": "blocked", "red_escalated": "blocked", "waiting": "retry", "retry": "retry", "merged": "already_merged", "deployed": "already_merged"}

def start_cause(count, events, upgrade):
    """Pure: first | review_fix | limit_park | blocked | retry | already_merged | restart. count = model starts so far, events = this issue's
    earlier stats events (oldest first, the new start not yet in), upgrade = the rung-upgrade reason or None."""
    if (upgrade or "").startswith("blocked restart"): return "blocked"
    last = [e.get("event") for e in events if e.get("event") not in ("start", "worker_done", "ended")]
    if not (count or 0) and not events: return "first"
    return _AFTER.get(last[-1], "restart") if last else ("first" if not (count or 0) else "restart")

def fix_cause(tfail, ci_rule):
    """Pure: the cause of a review FIX round: test | ci_rule | review."""
    return "test" if tfail else "ci_rule" if ci_rule else "review"

def is_review(e):
    """Pure (#2026): a verdict a reviewer really gave: review_pass, or a review_fix that is no pre-check bounce ("no review was started", #3230) and no tester FAIL."""
    ev = e.get("event")
    return ev == "review_pass" or (ev == "review_fix" and not e.get("bounce") and e.get("cause") != "test")

def review_counts(events):
    """Pure (#2026): the reviewer verdicts behind every FIX rate -> (passes, [review_fix events]). One FIX per issue and head: a resumed run logs the same verdict again."""
    passes, fixes = 0, {}
    for i, e in enumerate(events):
        if not is_review(e): continue
        if e["event"] == "review_pass": passes += 1
        else: fixes[(e.get("issue"), e.get("head") or i)] = e
    return passes, list(fixes.values())

SENT = (("main_red", "main red"), ("own_ci", "own CI"), ("reviewer", "reviewer points"), ("conflict", "conflict"))

def sent_cause(verdict, main_red=()):
    """Pure (#2526): why a review sent the work back: main_red (every failed check of the FIX is also red on main) | own_ci | conflict | reviewer.
    main_red = the names of the checks failing on main at that time."""
    v = verdict or ""
    if "CI check failed:" in v:
        bad = {x.strip() for x in (v.split("CI check failed:", 1)[1].splitlines() or [""])[0].split(",") if x.strip()}
        return "main_red" if bad and bad <= set(main_red or ()) else "own_ci"
    return "conflict" if "conflict" in v.lower() else "reviewer"

def sent_split(events):
    """Pure (#2526): review_fix events -> {cause: count}; an event without the field (older) counts as reviewer."""
    out = {k: 0 for k, _ in SENT}
    for e in events:
        if e.get("event") == "review_fix": out[e.get("sent") if e.get("sent") in out else "reviewer"] += 1
    return out

def skip_split(events):
    """Pure (#4444): review_skip events -> {'same-head': n, 'main-merge': n} (the cause the runner logged)."""
    out = {"same-head": 0, "main-merge": 0}
    for e in events:
        if e.get("event") == "review_skip": out[e.get("cause") if e.get("cause") in out else "same-head"] += 1
    return out

ESCAPE_BASE = 10.7    # #4958: % of merges followed within 24 h by more work on the same issue, 9-15 Dec 2026 (48 of 448; token re-measure of 20 Dec, #4358)
ESCAPE_EVENTS = ("start", "review_fix", "resolve")

def escapes(events, since, until, reverts=(), hours=24):
    """Pure (#4958): the escape proxy. A merged issue (stat `merged`, ts in [since, until)) is an ESCAPE when, within `hours` after the merge, the same issue
    gets a new `start`, `review_fix` or `resolve` event, or a revert commit names it (`reverts` = [{"ts", "subject"}] of commits on main; a subject that starts
    with Revert and holds #<issue> counts, a PR number only matches when it equals the issue number). -> {"count", "total", "rate" (% or None), "prs" (issues)}."""
    ev = [e for e in events if isinstance(e, dict) and "issue" in e]
    rv = [(c.get("ts", 0), {int(x) for x in re.findall(r"#(\d+)", c.get("subject") or "")}) for c in reverts or () if (c.get("subject") or "").startswith("Revert")]
    merges = [e for e in ev if e.get("event") == "merged" and since <= e.get("ts", 0) < until]
    bad = []
    for m in merges:
        lo, hi, n = m["ts"], m["ts"] + hours * 3600, m["issue"]
        if any(e.get("issue") == n and e.get("event") in ESCAPE_EVENTS and lo < e.get("ts", 0) <= hi for e in ev) or \
           any(lo < t <= hi and n in nums for t, nums in rv): bad.append(n)
    return {"count": len(bad), "total": len(merges), "rate": round(100 * len(bad) / len(merges), 1) if merges else None, "prs": bad}

def escape_text(esc):
    """Pure (#4958): the report clause for escapes(): the 7-day rate next to the baseline, and the plain rule line when the rate is above it."""
    if not esc or esc.get("rate") is None: return "escapes (merge followed by more work on it within 24 h, 7 d): no merges to count"
    s = f"escapes 7 d: {esc['count']} of {esc['total']} merges ({esc['rate']}%), baseline 9-15 Dec {ESCAPE_BASE}%"
    return s + ("; no further review cut while the escape rate is above the baseline" if esc["rate"] > ESCAPE_BASE else "")

def sent_text(fixes, total, split, skips=None, esc=None):
    """Pure (#2526): 'sent back 115 of 286 (main red N, own CI N, reviewer points N, conflict N)'.
    #4444: with `skips` (skip_split) the skipped reviews follow; #4958: with `esc` (escapes()) the 7-day escape rate follows next to the send-back rate."""
    s = f"sent back {fixes} of {total} (" + ", ".join(f"{label} {split.get(k, 0)}" for k, label in SENT) + ")"
    if skips is not None:
        s += f"; reviews skipped {sum(skips.values())} (same head {skips.get('same-head', 0)}, main merge {skips.get('main-merge', 0)})"
    if esc is not None: s += "; " + escape_text(esc)
    return s

def escapes_now(events, now, reverts=()):
    """Pure (#4958): the 7-day escapes() for the reports: merges from 7 d to 24 h ago (younger ones have not had their 24 h yet)."""
    return escapes(events, now - 7 * 86400, now - 86400, reverts)

TAGS = (("spec_miss", ("acceptance", "not implemented", "spec miss", "not done")), ("test_missing", ("no test", "test missing", "untested", "without a test", "missing test")),
        ("loose_regex", ("regex", "too loose", "too broad")), ("style_rule", ("claude.md", "nikud", "flow.md", "simplicity", "style rule")))

def point_tags(verdict):
    """Pure (#2582): short reason tags of a reviewer FIX verdict (keyword match): spec_miss | test_missing | loose_regex | style_rule | other.
    A CI-failure or empty verdict gives [] (those have their own `sent` cause)."""
    v = (verdict or "")
    v = ((v.split("VERDICT: FIX", 1)[1].splitlines() or [""])[0] if "VERDICT: FIX" in v else v).lower()   # only the FIX points, not the review boilerplate
    if not v.strip() or "ci check failed:" in v: return []
    return [t for t, kws in TAGS if any(k in v for k in kws)] or ["other"]

def top_tags(events, since=0, n=3):
    """Pure (#2582): top n reason tags over review_fix events with ts >= since -> 'spec_miss 3, test_missing 2'."""
    return _top([t for e in events if isinstance(e, dict) and e.get("event") == "review_fix" and e.get("ts", 0) >= since for t in e.get("tags") or ()], n)

def first_fix_reasons(events, n=5):
    """Pure (#2879): the most common reasons of the FIRST review FIX of each issue, with counts -> 'spec_miss 12, precheck 4' ('none' = no FIX).
    A reason is a point tag; a FIX with no tag counts as its `sent` cause (precheck, ci ...) or 'other'."""
    first = {}
    for e in events:
        if isinstance(e, dict) and e.get("event") == "review_fix" and e.get("issue") not in first: first[e.get("issue")] = e
    names = [t for e in first.values() for t in (e.get("tags") or [e.get("sent") or "other"])]
    return _top(names, n) or "none"

def _top(names, n=None):
    c = {}
    for x in names: c[x] = c.get(x, 0) + 1
    return ", ".join(f"{k} {v}" for k, v in sorted(c.items(), key=lambda kv: (-kv[1], kv[0]))[:n])

PROOF_CUT_TS = 1796621000    # #2671: 2026-12-07, the worker prompt got the "list each Acceptance point with its proof" line; the share is compared before/after this

def spec_miss_share(events, cut_ts=PROOF_CUT_TS, days=7, now=None):
    """Pure (#2671): share of reviewer FIX events tagged spec_miss (of those with tags), the `days` before cut_ts vs since cut_ts
    -> 'spec_miss share 48% (7 d before #2671) -> 30% (since)'; a side with no tagged events shows 'n/a'."""
    import time; now = time.time() if now is None else now
    tagged = [e for e in events if isinstance(e, dict) and e.get("event") == "review_fix" and e.get("tags")]
    def share(lo, hi):
        w = [e for e in tagged if lo <= e.get("ts", 0) < hi]
        return f"{round(100 * sum('spec_miss' in e['tags'] for e in w) / len(w))}%" if w else "n/a"
    return f"spec_miss share {share(cut_ts - days * 86400, cut_ts)} ({days} d before #2671) -> {share(cut_ts, now + 1)} (since)"

def line(events, since=0):
    """Pure: stats events -> the one CAUSES line for events with ts >= since (starts and fix events, top causes, % of fix events with a cause)."""
    ev = [e for e in events if isinstance(e, dict) and e.get("ts", 0) >= since and "issue" in e]
    st = [e.get("cause") or "none" for e in ev if e.get("event") == "start"]
    fx = [e.get("cause") or "none" for e in ev if e.get("event") in FIX_EVENTS]
    if not st and not fx: return "CAUSES: none: no starts or fix events in 24 h"
    pct = f", recorded {round(100 * sum(1 for c in fx if c != 'none') / len(fx))}%" if fx else ""
    tt = top_tags(ev, since)
    return f"CAUSES: starts {len(st)} ({_top(st) or 'none'}); fix events {len(fx)} ({_top(fx) or 'none'}){pct}" + (f"; top send-back reasons: {tt}" if tt else "") + "; " + spec_miss_share(events)

MODEL_FAIL = ("no result line", "no verdict line", "worker silent", "still red after", "reviewer still red", "but no open pr", "no open pr for")

def block_kind(why):
    """Pure (#3348): why a run ended blocked: 'model' (no RESULT/VERDICT line, silent run, still RED after the fix rounds, DONE with no PR:
    the next start climbs one rung) | 'wait' (lane, CI, lock, merge-OK/owner wait, runner or infra error: the next start keeps the rung)."""
    w = (why or "").lower()
    return "model" if any(m in w for m in MODEL_FAIL) else "wait"

def restart_rung(marker):
    """Pure (#3348): the rung.blocked file text -> 'model' | 'wait'. An old file ('1') or anything unknown counts as model (as before)."""
    return "wait" if (marker or "").strip() == "wait" else "model"
