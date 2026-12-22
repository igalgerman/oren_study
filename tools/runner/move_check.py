"""#5111 the 48 h check of the move of the model aliases to 5.6 (#5102). The same pattern as effort_trial.py: 48 h after the move ONE message
to the orchestrator and the inspector compares the 48 h before with the 48 h after (merges per hour, first-review pass rate, fix rounds per merge,
tester fails, week % per merge) and says KEEP or PIN BACK; it also measures the opus/sonnet burn against the model weights. Read-only: it never
changes a model or a weight. State: .runs/move_check.json {sent: [who got it]} (a watchdog tick calls run)."""
import calendar, json
from pathlib import Path
import usage_monitor

H = 3600.0
TRIAL_H = 48.0
MOVED = calendar.timegm((2026, 12, 21, 20, 0, 0))     # the first starts seen on 5.6 by alias (#5110: 19:58Z on 21 Dec)
TO = ("orchestrator", "inspector")
MIN_N = 10             # fewer runs / merges than this in either window: that measure is not judged
MIN_RATIO = 0.8        # merges per hour after < 80 % of before = worse
RATE_DROP = 0.15       # first-review pass rate down, or tester fail share up, by 15 points = worse
MAX_RATIO = 1.25       # fix rounds per merge, or week % per merge, over 125 % of before = worse
W_SONNET, W_OPUS = 1.0, 2.0      # runner.MODEL_W and usage_entities.WEIGHTS
W_CLEAR = 1.5          # a measured opus/sonnet ratio this many times above or below the weights' is a clear change
MIN_LANE_H, MIN_WEEK = 10.0, 10.0      # busy lane-hours per model and week points needed to measure the burn

def measure(events, hist, a, b):
    """Pure: the window (a, b] -> {name: (value or None when nothing to divide by, sample size)}."""
    ev = sorted((e for e in events if isinstance(e, dict) and "issue" in e and "ts" in e), key=lambda e: e["ts"])
    first, rounds, merged, tests = {}, {}, set(), []
    for e in ev:
        kind, n = e.get("event"), e["issue"]
        if kind in ("review_pass", "review_fix") and e.get("via") not in ("script", "none"): first.setdefault(n, e)
        if kind == "review_fix": rounds[n] = rounds.get(n, 0) + 1
        if a < e["ts"] <= b:
            if kind == "merged": merged.add(n)
            elif kind in ("test_pass", "test_fail"): tests.append(kind == "test_fail")
    firsts = [e["event"] == "review_pass" for e in first.values() if a < e["ts"] <= b]
    div = lambda x, y: x / y if y and x is not None else None
    n = len(merged)
    return {"merges per hour": (n / ((b - a) / H), n), "first-review pass": (div(sum(firsts), len(firsts)), len(firsts)),
            "fix rounds per merge": (div(sum(rounds.get(i, 0) for i in merged), n), n), "tester fails": (div(sum(tests), len(tests)), len(tests)),
            "week % per merge": (div(usage_monitor.week_burn(hist, b, b - a), n), n)}

# name -> (quality measure, is it clearly worse)
MEASURES = {"merges per hour": (False, lambda x, y: y < MIN_RATIO * x),
            "first-review pass": (True, lambda x, y: y < x - RATE_DROP),
            "fix rounds per merge": (True, lambda x, y: y > MAX_RATIO * x and y - x >= 0.25),
            "tester fails": (True, lambda x, y: y > x + RATE_DROP),
            "week % per merge": (False, lambda x, y: y > MAX_RATIO * x)}

def _solve(m):
    """Gauss elimination of a 3x4 matrix -> [x, y, z], None when the columns cannot be told apart."""
    for i in range(3):
        p = max(range(i, 3), key=lambda r: abs(m[r][i]))
        if abs(m[p][i]) < 1e-6: return None
        m[i], m[p] = m[p], m[i]
        for r in range(3):
            if r != i: m[r] = [v - m[r][i] / m[i][i] * w for v, w in zip(m[r], m[i])]
    return [m[i][3] / m[i][i] for i in range(3)]

def burn_ratio(hist, a, b):
    """Pure: usage_hist samples in (a, b] -> measured week-% per opus lane-hour / per sonnet lane-hour, by least squares on
    dWeek = base*dt + s*sonnet_lanes*dt + o*opus_lanes*dt; None when there is too little data to tell."""
    s = sorted((h for h in hist if a < h.get("at", 0) <= b and isinstance(h.get("week"), (int, float))), key=lambda h: h["at"])
    rows = []
    for x, y in zip(s, s[1:]):
        dt, dw, m = (y["at"] - x["at"]) / H, y["week"] - x["week"], x.get("models") or {}
        if 0 < dt <= 1 and dw >= 0 and set(m) <= {"sonnet", "opus", "haiku"}: rows.append((dt, m.get("sonnet", 0) * dt, m.get("opus", 0) * dt, dw))
    if sum(r[1] for r in rows) < MIN_LANE_H or sum(r[2] for r in rows) < MIN_LANE_H or sum(r[3] for r in rows) < MIN_WEEK: return None
    got = _solve([[sum(r[i] * r[j] for r in rows) for j in range(4)] for i in range(3)])
    return got[2] / got[1] if got and got[1] > 0 and got[2] > 0 else None

def weights_line(ratio):
    prior = W_OPUS / W_SONNET
    if ratio is None: return f"Model weights: weights stay (opus {W_OPUS:g}, sonnet {W_SONNET:g}): no measured number (too little or too even burn data)."
    if prior / W_CLEAR <= ratio <= prior * W_CLEAR: return f"Model weights: weights stay (measured opus/sonnet {ratio:.2f}, weights say {prior:.2f})."
    return (f"Model weights: clear change, measured opus/sonnet {ratio:.2f} against {prior:.2f}. Not changed here: file a task for "
            "runner.MODEL_W and usage_entities.WEIGHTS.")

def verdict(events, hist, moved=MOVED):
    """Pure: the one message."""
    w = TRIAL_H * H
    before, after = measure(events, hist, moved - w, moved), measure(events, hist, moved, moved + w)
    f = lambda x: "n/a" if x is None else f"{x:.2f}"
    parts, bad, thin = [], {True: [], False: []}, []
    for name, (quality, worse) in MEASURES.items():
        (x, nx), (y, ny) = before[name], after[name]
        parts.append(f"{name} {f(x)} -> {f(y)} (n {nx}/{ny})")
        if x is None or y is None or min(nx, ny) < MIN_N: thin.append(name)
        elif worse(x, y): bad[quality].append(name)
    # one quality measure is enough; throughput and cost are disturbed by the holiday limits, so both of them are needed
    back = bad[True] + bad[False] if bad[True] or len(bad[False]) == 2 else []
    if back:
        say = ("PIN BACK: worse in " + ", ".join(back) + '. In tools/runner/config.toml [model_pins] set sonnet = "claude-sonnet-5-5" and '
               'opus = "claude-opus-5-5" (a PR)')
    else:
        say = "KEEP: 5.6 stays" + (f" ({', '.join(bad[False])} worse, not enough alone)" if bad[False] else "")
    if thin: say += f". Not judged, too few runs: {', '.join(thin)}"
    return (f"MODEL-MOVE 48 h (#5111, aliases moved to 5.6), before -> after: {'; '.join(parts)}. {say}. "
            "The numbers are disturbed by the holiday limits (#5104) and the effort trial (#4788). "
            + weights_line(burn_ratio(hist, moved, moved + w)))

def run(now, events, hist, runs, send):
    """Watchdog hook: from 48 h after the move, send the message once to each of TO; a failed send is tried again at the next call."""
    if now - MOVED < TRIAL_H * H: return
    path = Path(runs) / "move_check.json"
    try: sent = list(json.loads(path.read_text(encoding="utf-8")).get("sent") or [])
    except (OSError, ValueError, AttributeError): sent = []
    todo = [who for who in TO if who not in sent]
    if not todo: return
    msg, failed = verdict(events, hist), None
    for who in todo:
        try: send(who, msg); sent.append(who)
        except Exception as e: failed = e
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"sent": sent}), encoding="utf-8")
    if failed: raise failed
