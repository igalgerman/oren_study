"""#1465 governor and the API credit review lane (#1460): a review paid by the API credit does not count against plan usage.

The credit lane (credit_review.py, #1460) runs ONE read-only reviewer at a time through the Agent SDK. While it runs, the issue's run holds the lock
`credit-review` (note "#<n> API review"). That run burns no plan usage, so it holds no governor lane: `reviewing(n, ...)` is true for it and
runner.off_lane(n) returns True (the same mechanism as a run past review PASS, #1219). So it is not in `busy` (nor in the burn fit), and the freed slot
starts the next worker at once; the plan lane count N itself stays inside the usual bounds (N_lo..N_hi, governor_ceiling).

Automatic drop back, no owner action: when the credit is used up, the key is expired / revoked / invalid, or the lane is off, the review runs the old way
on the plan; `reviewing` is then false, the run counts as a plan lane again and the extra slot is gone. A later grant starts the lane again (the lane's
own retry), and the extra slot with it. Review quality (model, prompt, effort) is not touched here: this module only READS the lane's files:
  config.toml [credit_review] enabled, autoreload_off_confirmed, retry_minutes, key_expires   (same keys as credit_review.settings)
  .runs/credit_review.json     used_up_at, key_bad, alerted (written by the lane)
  .runs/credit-review.lock     pid, note, since (runner.FileLock)
It writes only .runs/credit_lane.json (samples of the lane being busy, for the bottleneck line). Pure functions take the config, the runs folder and
`now`, so the tests need no clock and no runner."""
import json, os, re, time
from datetime import date
from pathlib import Path

LOCK = "credit-review"
DEFAULTS = {"enabled": False, "autoreload_off_confirmed": False, "retry_minutes": 60, "key_expires": "",
            "bottleneck_share": 0.9, "bottleneck_samples": 20, "window_samples": 60}

def settings(cfg):
    out = dict(DEFAULTS); out.update((cfg or {}).get("credit_review") or {}); return out

def _json(path):
    try: d = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}
    return d if isinstance(d, dict) else {}

def key_file(env=None):
    env = os.environ if env is None else env
    p = env.get("OREN_API_KEY_FILE")                       # same file as #1352 / #1460
    return Path(p) if p else Path(env.get("USERPROFILE") or Path.home()) / ".oren" / "anthropic_key"

def key_mark(env=None):
    """Changes when the owner saves a new key file (mtime + size); never the key itself. Same as credit_review.key_mark."""
    try: st = key_file(env).stat(); return f"{st.st_mtime_ns}:{st.st_size}"
    except OSError: return ""

def slot_name(k):
    """#1868: the lock of credit lane k (1 = the old `credit-review`, 2.. = `credit-review-k`, raised by the governor's credit pace)."""
    return LOCK if k <= 1 else f"{LOCK}-{k}"

def holders(runs, alive=None, slots=8):
    """-> the issue numbers whose API reviews hold a credit lane lock now."""
    return [n for n in (holder(runs, alive, slot_name(k)) for k in range(1, slots + 1)) if n]

def holder(runs, alive=None, lock=LOCK):
    """-> the issue number whose API review holds the lock now, else None (no lock, a dead pid, or a note without '#n')."""
    try: parts = (Path(runs) / f"{lock}.lock").read_text(encoding="utf-8").split("\n")
    except OSError: return None
    try: pid = int(parts[0].strip())
    except (ValueError, IndexError): return None
    if alive is None:
        from credit_jobs import pid_alive as alive                        # #2006: Windows-safe (SystemError, tasklist)
    if not alive(pid): return None
    m = re.search(r"#(\d+)", parts[1] if len(parts) > 1 else "")
    return int(m.group(1)) if m else None

def state(cfg, runs, now=None, today=None, env=None, alive=None):
    """-> (name, n): 'off' | 'idle' | 'reviewing' (n = the issue) | 'used up' | 'key bad'. Mirrors credit_review.review's own checks, read only:
    off = switch or owner's auto-reload word missing or no key file; key bad = past key_expires, or the lane marked this very key file bad;
    used up = the last 'credit used up' answer is younger than retry_minutes (the lane tries again after that: a later grant)."""
    s = settings(cfg); now = time.time() if now is None else now
    if not s["enabled"] or not s["autoreload_off_confirmed"] or not key_mark(env): return "off", None
    try:
        if (today or date.today()) > date.fromisoformat(str(s["key_expires"]).strip()): return "key bad", None
    except ValueError: pass
    st = _json(Path(runs) / "credit_review.json")
    if st.get("key_bad") and st["key_bad"] == key_mark(env): return "key bad", None
    if st.get("limit_until") and now < float(st["limit_until"]): return "used up", None                  # #1983: usage limit, until its date
    at = st.get("used_up_at")
    if at and now - float(at) < float(s["retry_minutes"]) * 60: return "used up", None
    hs = holders(runs, alive)
    return ("reviewing", hs[0]) if hs else ("idle", None)

def reviewing(n, cfg, runs, now=None, today=None, env=None, alive=None):
    """True while issue n's review runs on the API credit: its run holds no plan lane (runner.off_lane)."""
    name, who = state(cfg, runs, now, today, env, alive)
    return name == "reviewing" and int(n) in holders(runs, alive)

def sample(cfg, runs, now=None, today=None, env=None, alive=None):
    """One governor pass: note whether the lane is busy -> {state, n, busy_share, samples}. Keeps the last `window_samples` in .runs/credit_lane.json."""
    s = settings(cfg); now = time.time() if now is None else now
    name, n = state(cfg, runs, now, today, env, alive)
    f = Path(runs) / "credit_lane.json"; d = _json(f)
    rows = [r for r in d.get("rows", []) if isinstance(r, list) and len(r) == 2][-int(s["window_samples"]) + 1:]
    if name != "off": rows.append([int(now), 1 if name == "reviewing" else 0])
    else: rows = []                                               # off: no history to mislead the next time it is on
    share = sum(b for _, b in rows) / len(rows) if rows else 0.0
    try: Path(runs).mkdir(parents=True, exist_ok=True); f.write_text(json.dumps({**d, "rows": rows}), encoding="utf-8")
    except OSError: pass
    return {"state": name, "n": n, "busy_share": share, "samples": len(rows)}

def bottleneck(cfg, info, others_in_flight=0):
    """True when the ONE credit lane is the bottleneck: busy in at least bottleneck_share of the last samples while other runs are in flight
    (their reviews run on the plan, so a second credit lane would free more plan budget)."""
    s = settings(cfg)
    return (info.get("state") != "off" and info.get("samples", 0) >= int(s["bottleneck_samples"]) and info.get("busy_share", 0) >= float(s["bottleneck_share"])
            and others_in_flight > 0)

def line(info, is_bottleneck=False):
    """The decision-line part, '' while the lane is off (nothing to say)."""
    name = info.get("state")
    if not name or name == "off": return ""
    t = {"reviewing": f"credit lane reviewing #{info.get('n')} (off the plan, its lane is free)", "idle": "credit lane idle",
         "used up": "credit used up (reviews on the plan)", "key bad": "credit key bad (reviews on the plan)"}.get(name, name)
    return t + (f", busy {info.get('busy_share', 0) * 100:.0f}% of the last {info.get('samples', 0)} passes: the ONE credit lane is the bottleneck, other reviews run on the plan" if is_bottleneck else "")
