"""#2644 the review log: every review run (first reviews and re-reviews) and every approver run writes ONE line with its MODEL and EFFORT for the
head it judged, to RUNS/review_log.jsonl. Auto-merge reads it (never assumes): a head merges without the approver only when an Opus run with effort
medium or higher gave PASS / PASS-NOTES on EXACTLY this head. A Sonnet / Haiku review (docs-only, canary), an unlogged one or an old head: an Opus
approver looks first (approver.py, #1607), logging its own model + effort. Also the merge counters for the daily health line.
Plain functions; never raise on I/O."""
import json, os, time
from pathlib import Path

EFFORTS = ("medium", "high", "xhigh", "max")
PASSES = ("pass", "notes")

def _runs(runs=None):
    return Path(runs or os.environ.get("RUNNER_RUNS") or Path(__file__).resolve().parent / ".runs")

def qualifies(model, effort):
    """Pure: Opus (any 'opus' model id or alias) with effort medium+ . Fable / Sonnet / Haiku / unknown / no effort never count."""
    return "opus" in str(model or "").lower() and str(effort or "").lower() in EFFORTS

def record(pr, head, model, effort, kind, verdict="", runs=None, now=None):
    """Append one line. kind = review | rereview | approver; verdict = pass | notes | purple | fix | '' (approver: approve | reject)."""
    try:
        d = _runs(runs); d.mkdir(parents=True, exist_ok=True)
        row = {"ts": int(now or time.time()), "pr": int(pr), "head": head, "kind": kind, "model": model, "effort": effort, "verdict": verdict}
        with open(d / "review_log.jsonl", "a", encoding="utf-8") as f: f.write(json.dumps(row) + "\n")
        return True
    except (OSError, ValueError, TypeError): return False

def rows(runs=None):
    try: lines = (_runs(runs) / "review_log.jsonl").read_text(encoding="utf-8").splitlines()
    except OSError: return []
    out = []
    for l in lines:
        try: r = json.loads(l)
        except ValueError: continue
        if isinstance(r, dict): out.append(r)
    return out

def opus_pass(pr, head, runs=None):
    """True when the log holds a qualifying Opus medium+ review (not an approver line) with PASS / PASS-NOTES on EXACTLY this head."""
    if not head: return False
    return any(r.get("pr") == int(pr) and r.get("head") == head and r.get("kind") in ("review", "rereview") and r.get("verdict") in PASSES
               and qualifies(r.get("model"), r.get("effort")) for r in rows(runs))

def carry(pr, old, new, runs=None):
    """A head that is ONLY a merge of main on top of a reviewed head counts as reviewed (#344): copy the old head's qualifying PASS row to the new head
    (kind review, same model + effort, `carried_from`). Only when the old head has one; the caller proves the move is main-only. -> True when a row was written."""
    if not old or not new or old == new or opus_pass(pr, new, runs) or not opus_pass(pr, old, runs): return False
    src = [r for r in rows(runs) if r.get("pr") == int(pr) and r.get("head") == old and r.get("kind") in ("review", "rereview") and r.get("verdict") in PASSES and qualifies(r.get("model"), r.get("effort"))][-1]
    return record(pr, new, src["model"], src["effort"], "review", src["verdict"], runs) and _mark_carried(pr, new, old, runs)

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
