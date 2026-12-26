"""#5615 the one-context review trial (config review_one_context): odd PR numbers are reviewed in one context, even ones as today, in the same window.
A review_log row holds its half (`arm`: one | today; runner.remote_review_prompt sets it), so light, local and credit-lane reviews are in neither. The first tick that sees
the switch on records the start; 48 h later ONE comment on #5615 compares the halves: weighted tokens per review (review_effort._wm: input + output + 0.1 x cache_read),
FIX rate, escapes (causes.escapes, merges whose 24 h have passed). Worse = no tokens saved, a lower FIX rate (the reviewer finds less) or a higher escape rate: the switch
goes off by itself (`off` in .runs/review_trial.json, read by review_cut.one_context). Under the minimum sample: no verdict yet, asked again each tick. Config off and on = a new trial."""
import json
from collections import namedtuple
import causes, review_effort, review_log, stats

ISSUE, H, TRIAL_H, ESCAPE_H = 5615, 3600.0, 48.0, 24.0
MIN_REVIEWS, MIN_MERGES = 20, 10      # each half: reviews with a TOKENS line; merges at least 24 h old
Result = namedtuple("Result", "text off")      # a posted comment; off = this verdict switched the trial off

def path(runs=None): return review_log._runs(runs) / "review_trial.json"

def load(runs=None):
    try: st = json.loads(path(runs).read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}
    return st if isinstance(st, dict) else {}

def save(st, runs=None):
    try: path(runs).parent.mkdir(parents=True, exist_ok=True); path(runs).write_text(json.dumps(st), encoding="utf-8")
    except OSError: pass

def half(rows, events, arm, start, now):
    """Pure: the numbers of one half since `start`."""
    rs = [r for r in rows if r.get("arm") == arm and r.get("kind") in review_effort.MODEL_KINDS and r.get("verdict") in review_log.COVERED + ("fix",) and start <= r.get("ts", 0) < now]
    tok = [r for r in rs if isinstance(r.get("tokens"), dict)]
    mean = lambda f: sum(map(f, tok)) / len(tok) if tok else 0.0
    prs = {r.get("pr") for r in rs}
    merges = {e["pr"]: e for e in events if e.get("event") == "merged" and e.get("pr") in prs and start <= e.get("ts", 0) <= now - ESCAPE_H * H}
    esc = causes.escapes([e for e in events if e.get("event") != "merged"] + list(merges.values()), start, now)
    fixes = sum(r["verdict"] == "fix" for r in rs)
    return {"n": len(rs), "measured": len(tok), "m": mean(review_effort._wm), "io": mean(lambda r: r["tokens"].get("input", 0) + r["tokens"].get("output", 0)),
            "cache": mean(lambda r: r["tokens"].get("cache_read", 0)), "fixes": fixes, "fix": 100 * fixes / len(rs) if rs else 0.0,
            "merges": esc["total"], "escapes": esc["count"], "esc": esc["rate"] or 0.0}

def worse(odd, even):
    """Pure: what is worse in the odd half ([] = nothing: keep it); None = too few reviews or merges on a side: no verdict yet."""
    if min(odd["measured"], even["measured"]) < MIN_REVIEWS or min(odd["merges"], even["merges"]) < MIN_MERGES: return None
    return [why for bad, why in ((odd["m"] >= even["m"], "no tokens saved"), (odd["fix"] < even["fix"], "a lower FIX rate"), (odd["esc"] > even["esc"], "a higher escape rate")) if bad]

def message(odd, even, bad):
    side = lambda s: (f"{s['m']:.3f} M weighted tokens per review ({s['measured']} measured; input+output {s['io']:.0f}, cache_read {s['cache']:.0f}), "
                      f"FIX rate {s['fix']:.0f}% ({s['fixes']} of {s['n']}), escapes {s['esc']:.0f}% ({s['escapes']} of {s['merges']} merges)")
    end = (f"NO VERDICT YET: each half needs {MIN_REVIEWS} measured reviews and {MIN_MERGES} merges older than 24 h; the trial goes on and the verdict follows here." if bad is None
           else f"OFF: {', '.join(bad)}. Every PR is reviewed the old way again (the switch went off by itself)." if bad
           else "KEEP: cheaper, with no worse FIX or escape rate. Odd PRs stay on the one-context review.")
    return f"REVIEW-TRIAL (#{ISSUE}, review_one_context), since the start of the trial. Odd PRs (one context): {side(odd)}. Even PRs (as before): {side(even)}. {end}"

def tick(now, runs, cfg, post):
    """post(issue, text) -> True when the comment was written. -> Result of a posted comment, else None. The switch goes off before the post, so a failed post never keeps it on."""
    st = load(runs)
    if not cfg.get("review_one_context"):
        if st: save({}, runs)      # switched off by hand: the next switch-on is a new trial
        return None
    if not st.get("start"): save({"start": now}, runs); return None
    if st.get("done") or now - st["start"] < TRIAL_H * H: return None
    if not st.get("text"):
        rows, events = review_log.rows(runs), stats.read_events(review_log._runs(runs) / "stats.jsonl")
        odd, even = (half(rows, events, a, st["start"], now) for a in ("one", "today"))
        bad = worse(odd, even)
        if bad is None:
            if st.get("noted") or not post(ISSUE, text := message(odd, even, bad)): return None
            save({**st, "noted": now}, runs); return Result(text, False)
        st["text"] = message(odd, even, bad)
        if bad: st["off"] = now
        save(st, runs)
    if not post(ISSUE, st["text"]): return None
    save({**st, "done": now}, runs)
    return Result(st["text"], bool(st.get("off")))
