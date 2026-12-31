"""#2644 the review log: every review run (first reviews and re-reviews) and every approver run writes ONE line with its MODEL and EFFORT for the
head it judged, to RUNS/review_log.jsonl. Auto-merge reads it (never assumes): a head merges without the approver only when an Opus run with effort
medium or higher gave PASS / PASS-NOTES on EXACTLY this head. A Sonnet / Haiku review (docs-only, canary), an unlogged one or an old head: an Opus
approver looks first (approver.py, #1607), logging its own model + effort. Also the merge counters for the daily health line.
Plain functions; never raise on I/O."""
import json, os, time
from pathlib import Path

EFFORTS = ("medium", "high", "xhigh", "max")
PASSES = ("pass", "notes")
COVERED = PASSES + ("purple",)      # #4127: PURPLE merge-safe = merge now and ask (its question is already asked); a hold parks before the merge step

def _runs(runs=None):
    return Path(runs or os.environ.get("RUNNER_RUNS") or Path(__file__).resolve().parent / ".runs")

def qualifies(model, effort):
    """Pure: Opus (any 'opus' model id or alias) with effort medium+ . Fable / Sonnet / Haiku / unknown / no effort never count."""
    return "opus" in str(model or "").lower() and str(effort or "").lower() in EFFORTS

def record(pr, head, model, effort, kind, verdict="", runs=None, now=None, tokens=None, narrow=False, task=None, level="", why="", arm="", joined=False, scope="", scope_reason="", repo=""):
    """Append one line. #5719: joined = this run waited for a review another start made (one review, two rows). #5615: arm = the half of the one-context trial (one | today; '' = in neither). #4339: why = the reason of the review effort (review_effort.pick), when known. kind = review | rereview | approver; verdict = pass | notes | purple | fix | '' (approver: approve | reject).
    #2880: tokens = {input, output, cache_read} of the run (the reviewer's TOKENS line) when known; the cost report reads them.
    #3902: level = the reviewer's own `TEST: Tn` line ('' = none written; never the T2 default), so a resume from the log keeps it."""
    try:
        d = _runs(runs); d.mkdir(parents=True, exist_ok=True)
        row = {"ts": int(now or time.time()), "pr": int(pr), "head": head, "kind": kind, "model": model, "effort": effort, "verdict": verdict}
        if narrow: row["narrow"] = True      # #2901: a delta / points-only review
        if level: row["level"] = str(level).upper()
        if why: row["why"] = str(why)[:200]
        if arm: row["arm"] = arm
        if joined: row["joined"] = True
        if scope:
            row.update(scope=scope, scope_reason=scope_reason)
        if repo:
            row.update(repo=repo, task=task)
        if isinstance(tokens, dict):
            row["tokens"] = {k: int(tokens.get(k) or 0) for k in ("input", "output", "cache_read")}
            if tokens.get("model"): row["model_id"] = str(tokens["model"])      # #5110: `model` stays the short name the merge gate reads
        with open(d / "review_log.jsonl", "a", encoding="utf-8") as f: f.write(json.dumps(row) + "\n")
        try:
            if kind not in ("gate", "review_skip"): import journal_events; journal_events.on_review(d, row["pr"], head, model, effort, kind, verdict, row["ts"], task=task)      # #2895: every review in the factory journal; never raises; #4324: a loop-gate row is no finished review
        except Exception: pass
        return True
    except (OSError, ValueError, TypeError): return False

_ROWS = {}      # #6591: path -> ((inode, mtime, size), rows): watchdog steps ask per PR; an unchanged log is parsed once

def rows(runs=None):
    path = _runs(runs) / "review_log.jsonl"
    try:
        st = os.stat(path); sign = (st.st_ino, st.st_mtime_ns, st.st_size)
        kept = _ROWS.get(str(path))
        if not kept or kept[0] != sign:
            out = []
            for l in path.read_text(encoding="utf-8").splitlines():
                try: r = json.loads(l)
                except ValueError: continue
                if isinstance(r, dict): out.append(r)
            kept = _ROWS[str(path)] = (sign, out)
    except OSError: return []
    return [dict(r) for r in kept[1]]      # the caller's own rows

def _review_rows(pr, rs, head=None, passes=False):
    """#3902: the review / rereview rows of this PR in `rs` (only EXACTLY `head` when given; only PASS / PASS-NOTES rows when passes). The one filter."""
    return [r for r in rs if r.get("pr") == int(pr) and r.get("kind") in ("review", "rereview") and (head is None or r.get("head") == head)
            and (not passes or r.get("verdict") in PASSES)]

def _full_before(pr, rs):
    """#2901: True when a qualifying, NOT narrowed model review of this PR (any head, any verdict) exists in `rs`."""
    return any(r.get("pr") == int(pr) and r.get("kind") in ("review", "rereview") and not r.get("narrow") and qualifies(r.get("model"), r.get("effort")) for r in rs)

def had_pass(pr, runs=None):
    """#3699: any earlier review PASS / PASS-NOTES row (any head) of this PR."""
    return bool(_review_rows(pr, rows(runs), passes=True))

def last_on_head(pr, head, runs=None):
    """#3902: the LATEST review / rereview row of EXACTLY this head (any verdict), None when there is none."""
    got = _review_rows(pr, rows(runs), head) if head else []
    return got[-1] if got else None

def pass_on_head(pr, head, runs=None):
    """#3494: 'pass' / 'notes' when the LATEST review verdict on EXACTLY this head is a PASS / PASS-NOTES, else '' (#3902: PASS then FIX on one head = '').
    Deliberately looser than opus_pass (#2901): any model and a narrowed (delta) PASS count too. It only stops a SECOND review of the same head;
    the merge itself still asks opus_pass, so such a head goes to the approver / owner card, never straight to an auto-merge."""
    r = last_on_head(pr, head, runs)
    return r["verdict"] if r and r.get("verdict") in PASSES else ""

def logged(pr, head, runs=None):
    """#4914: True when the log has any row (review, rereview, approver, gate, carry) for EXACTLY this head of the PR."""
    return bool(head) and any(r.get("pr") == int(pr) and r.get("head") == head for r in rows(runs))

def head_covered(pr, head, runs=None):
    """#4127: True when the merge card / approver may be asked for this head: the LAST review row of EXACTLY this head is a PASS / PASS-NOTES (a carried
    main-only head has its copied row; carry copies only an Opus PASS, so a Sonnet-reviewed head that took a main merge costs one re-review). A PR with no review row at all is unknown (True, the old path). FIX as the last verdict on the head, or
    no row for the head while the PR has reviews (a fix round that only changed a test, a new head after FIX): False -> review it first."""
    rs = [r for r in rows(runs) if r.get("pr") == int(pr) and r.get("kind") in ("review", "rereview", "gate")]      # #4324: a `gate` row = the loop gate covered the head (no model PASS)
    if not rs: return True
    mine = [r for r in rs if r.get("head") == head]
    return bool(mine) and mine[-1].get("verdict") in COVERED

def opus_pass(pr, head, runs=None):
    """True when the log holds a qualifying Opus medium+ review (not an approver line) with PASS / PASS-NOTES on EXACTLY this head,
    and no later FIX on that head (#5927: a FIX by any model cancels the earlier PASS; a `none` row changes nothing).
    #2901: a narrowed (delta) PASS counts only when a full (not narrowed) model review of the PR was logged before it."""
    if not head: return False
    rs, ok = rows(runs), False
    for i, r in enumerate(rs):
        if not _review_rows(pr, [r], head): continue
        if r.get("verdict") == "fix": ok = False
        elif r.get("verdict") in PASSES and qualifies(r.get("model"), r.get("effort")) and (not r.get("narrow") or _full_before(pr, rs[:i])): ok = True
    return ok

def last_opus_pass_head(pr, runs=None):
    """#4611: the newest head of this PR that has a qualifying Opus medium+ review PASS (a carried row counts), '' when none."""
    seen = []
    for r in _review_rows(pr, rows(runs), passes=True):
        if r.get("head"): seen.append(r["head"])
    for h in reversed(seen):
        if opus_pass(pr, h, runs): return h
    return ""

def carry(pr, old, new, runs=None):
    """A head that is ONLY a merge of main on top of a reviewed head counts as reviewed (#344): copy the old head's qualifying PASS row to the new head
    (kind review, same model + effort, `carried_from`). Only when the old head has one; the caller proves the move is main-only. -> True when a row was written."""
    if not old or not new or old == new or opus_pass(pr, new, runs) or not opus_pass(pr, old, runs): return False
    if any(r.get("verdict") == "fix" for r in _review_rows(pr, rows(runs), new)[-1:]): return False      # #5927: a copy never cancels the new head's own FIX
    src = [r for r in _review_rows(pr, rows(runs), old, passes=True) if qualifies(r.get("model"), r.get("effort"))][-1]
    return record(pr, new, src["model"], src["effort"], "review", src["verdict"], runs, level=src.get("level", ""), repo=src.get("repo", ""), task=src.get("task")) and _mark_carried(pr, new, old, runs)

def carry_same_diff(pr, head, source, runs=None):
    """Copy the latest PASS without upgrading its model, effort or review scope."""
    old = source.get("head")
    if not old or head == old or source.get("verdict") not in PASSES:
        return False
    if last_on_head(pr, old, runs) != source or last_on_head(pr, head, runs):
        return False
    return (record(pr, head, source.get("model"), source.get("effort"), "review",
                   source["verdict"], runs, narrow=bool(source.get("narrow")),
                   level=source.get("level", ""), repo=source.get("repo", ""), task=source.get("task"))
            and _mark_carried(pr, head, old, runs))


def _mark_carried(pr, new, old, runs):
    try:
        with open(_runs(runs) / "review_log.jsonl", "a", encoding="utf-8") as f: f.write(json.dumps({"ts": int(time.time()), "pr": int(pr), "head": new, "kind": "carry", "carried_from": old}) + "\n")
        return True
    except OSError: return False

def opus_pass_share(prs_heads, runs=None):
    """(n with an Opus medium+ PASS, n total) for [(pr, head)] pairs: the 'last 30 merged PRs' report."""
    return sum(1 for p, h in prs_heads if opus_pass(p, h, runs)), len(prs_heads)

def daily_line(events, since):
    """Pure: the health report line from stats events: merged PRs by who cleared them (auto = Opus review, approver = Opus approver first, owner = a card)."""
    c = {"auto": 0, "approver": 0, "owner": 0}
    for e in events or []:
        if e.get("event") == "merged" and e.get("ts", 0) >= since: c[e.get("by") if e.get("by") in c else "auto"] += 1
    return f"AUTO-MERGE: auto-merged {c['auto']}, approver-first {c['approver']}, owner cards {c['owner']} (24 h)"

def approver_carry(pr, old, new, runs=None):
    """#4806: one `approver_carry` row: the Opus approver's APPROVE of head `old` was carried to `new` (only main moved; no model run). Never raises."""
    try:
        d = _runs(runs); d.mkdir(parents=True, exist_ok=True)
        with open(d / "review_log.jsonl", "a", encoding="utf-8") as f: f.write(json.dumps({"ts": int(time.time()), "pr": int(pr), "head": new, "kind": "approver_carry", "carried_from": old}) + "\n")
        return True
    except (OSError, ValueError, TypeError): return False

def approver_reject_carry(pr, old, new, runs=None):
    """#4962: one `approver_reject_carry` row: the OWNER-ONLY approver REJECT of head `old` also stands for `new` (only main moved; no model run). Never raises."""
    try:
        d = _runs(runs); d.mkdir(parents=True, exist_ok=True)
        with open(d / "review_log.jsonl", "a", encoding="utf-8") as f: f.write(json.dumps({"ts": int(time.time()), "pr": int(pr), "head": new, "kind": "approver_reject_carry", "carried_from": old}) + "\n")
        return True
    except (OSError, ValueError, TypeError): return False

def cost_kind(r, first_heads):
    """#2880: the cost kind of a log row: first (the first real review of a PR), fix delta (a re-review after a fix round), carried (no model run),
    resolve (a re-review of a head after a main merge / conflict resolve / rebuild: kind rereview). Pure."""
    if r.get("kind") == "carry": return "carried"
    if r.get("kind") == "rereview": return "resolve"
    if r.get("kind") == "review": return "first" if first_heads.get(r.get("pr")) == r.get("head") else "fix delta"
    return ""

def cost_report(runs=None, since=0):
    """#2880: runs and tokens per review kind -> {kind: {"runs": n, "tokens": n, "known": n}}; known = runs that carried a TOKENS line. A carried row costs 0 and counts as a run.
    Compare two periods (before/after #2879) with `since`. Also shown in the daily health line (cost_line)."""
    rs = [r for r in rows(runs) if r.get("ts", 0) >= since]
    first = {}
    for r in rs:
        if r.get("kind") == "review": first.setdefault(r.get("pr"), r.get("head"))
    out = {k: {"runs": 0, "tokens": 0, "known": 0} for k in ("first", "fix delta", "carried", "resolve")}
    carried = {(r.get("pr"), r.get("head")) for r in rs if r.get("kind") == "carry"}
    for r in rs:
        if r.get("kind") == "review" and (r.get("pr"), r.get("head")) in carried: continue      # the copy row carry() writes is no model run
        k = cost_kind(r, first)
        if not k: continue
        o = out[k]; o["runs"] += 1
        t = r.get("tokens")
        if isinstance(t, dict): o["known"] += 1; o["tokens"] += int(t.get("input") or 0) + int(t.get("output") or 0)
    return out

def cost_line(runs=None, since=0):
    """#2880: one health line: REVIEW COST: first 12 runs (avg 40k), fix delta ..., carried n (no model run), resolve ..."""
    parts = []
    for k, o in cost_report(runs, since).items():
        avg = f" (avg {o['tokens'] // o['known'] // 1000}k tokens, {o['known']} measured)" if o["known"] else ""
        parts.append(f"{k} {o['runs']} runs{avg}")
    return "REVIEW COST: " + ", ".join(parts)
