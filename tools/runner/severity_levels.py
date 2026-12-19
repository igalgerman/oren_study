"""#4347 Build 4, part 4D (design 8.1 and 16 part 4D): review severity in five levels S1-S5, an IMPROVEMENT of today's review (severity.py), never a replacement.
Plain pure functions + one small log; no model, never raises into the runner. Switch `severity-levels` (hygiene_flags): off = exactly today; shadow = log what would be
fixed, batched and dropped (the real round is unchanged); on = the rules below. Wiring: runner.severity_round (round plan, batch), runner's red-after-two-rounds step
(next_step), hygiene_hooks.review_lines (prompt line), world_map.line (W4 = fix runs in a third round or later, target 0). Test: tools/runner/test_severity_levels.py.

The rounds (kept: two fix rounds, the frozen scope, the tie-breaker, PASS-NOTES, the Polish backlog, the rolling follow-up lists and their limit of 20):
  round 1  the worker gets every S1 and S2 and each S3 and S4 (it fixes the ones it agrees with and writes ONE reason line for the others, which go to the batch);
  round 2  S1 and S2 only; what is left of S3 and S4 goes to the batch;
  no round 3  an S1 or S2 point still open after fix round 2 sends the task to REPAIR (loops.py), once, on the same PR; a second failure parks it;
  batch    S3 and S4 not fixed go out as ONE block of lines in the rolling follow-up list of the PR's area (deduped on `fp:` across every list and the Polish backlog);
  S5       written to the PR log only; never filed, never a reason for a round."""
import json, re, sys, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import severity as S
import hygiene_flags as HF

SHADOW_LOG = "severity_shadow.jsonl"

def mode(): return HF.state("severity-levels")

WORDING = re.compile(r"\b(wording|typo|spelling|rephrase|rephrasing|phrasing|word choice|comment text|docstring|reword)\b", re.I)

def is_wording(f):
    """Owner decision of 16 Dec: a wording note from a review is fixed at once or dropped (never batched, never filed)."""
    return f.get("level") in (3, 4) and bool(WORDING.search(f.get("text") or ""))

def round_points(rnd, findings, disagreed=None):
    """-> {fix, batch, dropped} (lists of effective findings). rnd = the review round just done (1 = first review). Round 1: every S1-S4 point goes to the worker, except the ones it
    disagrees with (`disagreed` = {fp: reason}, they go to the batch). Round 2 and later: S1 and S2 only. S5 is always dropped. With no S1 or S2 point there is no fix round at all."""
    eff = [S.effective(f) for f in findings or []]
    s12 = [f for f in eff if f["level"] in S.BLOCKING]
    s34 = [f for f in eff if f["level"] in (3, 4)]
    dropped = [f for f in eff if f["level"] == 5]
    keep = lambda fs: ([f for f in fs if not is_wording(f)], [f for f in fs if is_wording(f)])      # a wording note left over is dropped, never batched
    if not s12:
        b, w = keep(s34); return {"fix": [], "batch": b, "dropped": dropped + w}
    if rnd <= 1:
        no = set(disagreed or ()); b, w = keep([f for f in s34 if f["fp"] in no])
        return {"fix": s12 + [f for f in s34 if f["fp"] not in no], "batch": b, "dropped": dropped + w}
    b, w = keep(s34)
    return {"fix": s12, "batch": b, "dropped": dropped + w}

def next_step(fix_rounds_done, blockers, fix_rounds, repaired=False, tiebreak=""):
    """-> 'pass' | 'fix' | 'repair' | 'park'. `fix_rounds` = runner.FIX_ROUNDS (the one definition). There is no third fix round: with a blocker still open after `fix_rounds` rounds the task text is repaired (once);
    after that, or past it, the task parks. The tie-breaker (`tiebreak` = fix|accept|park) decides a blocker that came back twice but never adds a round."""
    if not blockers or tiebreak == "accept": return "pass"
    if fix_rounds_done < fix_rounds: return "fix"
    if tiebreak == "park": return "park"
    return "park" if (repaired or fix_rounds_done > fix_rounds) else "repair"

# ---------- shadow: what would have been fixed, batched and dropped
def shadow_record(runs, issue, pr, rnd, plan, now=None):
    """One line per review in shadow mode: the levels that would be fixed, batched and dropped. Never raises."""
    try:
        row = {"ts": int(now or time.time()), "issue": issue, "pr": pr, "round": rnd,
               "would": {k: sorted(f["level"] for f in plan[k]) for k in ("fix", "batch", "dropped")}}
        p = Path(runs) / SHADOW_LOG; p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "a", encoding="utf-8") as fh: fh.write(json.dumps(row) + "\n")
    except Exception: pass

def shadow_rows(runs, since=0):
    out = []
    try:
        for l in (Path(runs) / SHADOW_LOG).read_text(encoding="utf-8").splitlines():
            try: d = json.loads(l)
            except ValueError: continue
            if isinstance(d, dict) and d.get("ts", 0) >= since: out.append(d)
    except OSError: pass
    return out

def go_live_ok(rows, now, days=3):
    """Ready to go on after `days` shadow days in which no S1 or S2 point would have been batched or dropped."""
    rows = [r for r in rows or [] if isinstance(r, dict) and isinstance(r.get("would"), dict)]
    if len({int(r["ts"]) // 86400 for r in rows}) < days: return False
    return not any(l in S.BLOCKING for r in rows for k in ("batch", "dropped") for l in r["would"].get(k) or [])

def note(runs, now=None):
    """The severity part of the nightly HYGIENE line ('' while off)."""
    try:
        m = mode()
        if m == "off": return ""
        if m == "on": return " | severity S1-S5 on"
        rows = shadow_rows(runs, (now or time.time()) - 7 * 86400)
        tot = {k: sum(len(r["would"].get(k) or []) for r in rows) for k in ("fix", "batch", "dropped")}
        bad = sum(1 for r in rows for k in ("batch", "dropped") for l in r["would"].get(k) or [] if l in S.BLOCKING)
        return (f" | severity S1-S5 shadow: {len(rows)} reviews in 7 days, would fix {tot['fix']}, batch {tot['batch']}, drop {tot['dropped']}, "
                f"S1/S2 wrongly batched or dropped {bad}; go-live {'ready' if go_live_ok(rows, now or time.time()) else 'not yet'}")
    except Exception: return ""
