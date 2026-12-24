"""#5615 the one-context review trial (config review_one_context). The first tick that sees it on records the start; 48 h later ONE comment on #5615
compares, from review_log, the 48 h before the start with the 48 h after: tokens per review (input+output, as review_log.cost_report) and the FIX rate,
and says KEEP (tokens dropped and the FIX rate did not) or REVERT. Changes nothing itself. State: .runs/review_trial.json (watchdog.review_trial_tick)."""
import json
import review_log

ISSUE = 5615
H = 3600.0
TRIAL_H = 48.0

def path(runs): return review_log._runs(runs) / "review_trial.json"

def stats(rows, a, b):
    """Pure: the model reviews with a verdict in [a, b) -> tokens per review and the FIX share (None = nothing to measure). A carried copy is no run."""
    carried = {(r.get("pr"), r.get("head")) for r in rows if r.get("kind") == "carry"}
    rs = [r for r in rows if r.get("kind") in ("review", "rereview") and r.get("verdict") in review_log.COVERED + ("fix",)
          and (r.get("pr"), r.get("head")) not in carried and a <= r.get("ts", 0) < b]
    tok = [r["tokens"] for r in rs if isinstance(r.get("tokens"), dict)]
    mean = lambda ks: sum(int(t.get(k) or 0) for t in tok for k in ks) / len(tok) if tok else None
    fixes = sum(r["verdict"] == "fix" for r in rs)
    return {"n": len(rs), "measured": len(tok), "tok": mean(("input", "output")), "cache": mean(("cache_read",)),
            "fixes": fixes, "fix": fixes / len(rs) if rs else None}

def verdict(before, after):
    """Pure (the issue's rule): keep it on only if tokens drop and the FIX rate does not."""
    bad = []
    if None in (before["tok"], after["tok"], before["fix"], after["fix"]): bad.append("not enough data to show a gain")
    else:
        if after["tok"] >= before["tok"]: bad.append("tokens per review did not drop")
        if after["fix"] < before["fix"]: bad.append("the FIX rate dropped")
    if not bad: return "KEEP: review_one_context stays on."
    return "REVERT: " + " and ".join(bad) + ". Set review_one_context = false in tools/runner/config.toml (a PR)."

def message(before, after):
    num = lambda x: "n/a" if x is None else f"{x:.0f}"
    pct = lambda s: "n/a" if s["fix"] is None else f"{100 * s['fix']:.0f}% ({s['fixes']} of {s['n']})"
    return (f"REVIEW-TRIAL 48 h (#{ISSUE}, review_one_context), from review_log. "
            f"Tokens per review (input+output): before {num(before['tok'])} ({before['measured']} measured) -> after {num(after['tok'])} ({after['measured']} measured); "
            f"cache_read per review: before {num(before['cache'])} -> after {num(after['cache'])}; "
            f"FIX rate: before {pct(before)} -> after {pct(after)}. {verdict(before, after)}")

def tick(now, runs, cfg, post):
    """post(issue, text) -> True when the comment was written. -> the posted text, else None."""
    p = path(runs)
    try: st = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError): st = {}
    msg = None
    if st.get("done"): return None
    if not cfg.get("review_one_context"):
        if not st: return None
        st = {}      # switched off before the end: no trial
    elif not st.get("start"): st = {"start": now}
    elif now - st["start"] < TRIAL_H * H: return None
    else:
        rows, start = review_log.rows(runs), st["start"]
        msg = message(stats(rows, start - TRIAL_H * H, start), stats(rows, start, now))
        if not post(ISSUE, msg): return None
        st["done"] = now
    try: p.parent.mkdir(parents=True, exist_ok=True); p.write_text(json.dumps(st), encoding="utf-8")
    except OSError: pass
    return msg
