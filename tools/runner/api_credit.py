"""#1352 monthly API credit for small background model jobs. OFF by default (config.toml [api_credit] enabled = false).
When on, the named jobs (config `jobs`, e.g. ai_governor, ai_observer) run their headless `claude -p` with the API key in the env of THAT ONE
subprocess only (never os.environ, never logged). Spend (from the JSON cost the CLI prints) is logged in .runs/api_credit.json; at
`stop_pct` (90) of `monthly_usd` the jobs fall back to the current subscription path. `unused_alert()` -> text once when the credit looks
unused with < 7 days left in the cycle (`cycle_day` = day of month the credit renews). Claiming the credit / creating the key stay owner steps."""
import json, os, subprocess, time
from pathlib import Path
import runner as R

STATE = "api_credit.json"
KEYFILE = Path(os.environ.get("OREN_API_KEY_FILE") or Path.home() / ".oren" / "anthropic_key")   # outside the repo

def conf(): return R.CFG.get("api_credit") or {}
def enabled(job): c = conf(); return bool(c.get("enabled", False)) and job in (c.get("jobs") or [])

def cycle_start(now, day):
    """Epoch of the last cycle start (local midnight of `day`, clamped to 1..28)."""
    day = max(1, min(28, int(day or 1))); t = time.localtime(now)
    y, m = t.tm_year, t.tm_mon
    if t.tm_mday < day: m, y = (12, y - 1) if m == 1 else (m - 1, y)
    return time.mktime((y, m, day, 0, 0, 0, 0, 0, -1))

def _load():
    try: d = json.loads((R.RUNS / STATE).read_text(encoding="utf-8")); return d if isinstance(d, dict) else {}
    except (OSError, ValueError): return {}

def _save(d):
    try: (R.RUNS).mkdir(parents=True, exist_ok=True); (R.RUNS / STATE).write_text(json.dumps(d), encoding="utf-8")
    except OSError: pass

def spent(now=None):
    """USD spent in the current cycle (local log only)."""
    now = now or time.time(); s = cycle_start(now, conf().get("cycle_day", 1))
    return sum(float(e.get("usd") or 0) for e in _load().get("calls", []) if e.get("at", 0) >= s)

def allowed(job, now=None):
    """The job is listed, the switch is on and the owner has confirmed auto-reload is off (no spend cap here: the API refusing ends it)."""
    c = conf()
    return enabled(job) and bool(c.get("owner_confirmed_no_autoreload", False))

def _key():
    try: return KEYFILE.read_text(encoding="utf-8").strip()
    except OSError: return ""

def _cost(stdout):
    try: d = json.loads(stdout or ""); return float(d.get("total_cost_usd") or d.get("cost_usd") or 0), d
    except (ValueError, TypeError, AttributeError): return 0.0, None

def refused(p):
    """True when the API path did not work (any failure: no credit, billing, auth, limit) -> the caller reruns the normal path."""
    return p.returncode != 0 or _cost(p.stdout)[1] is None or bool((_cost(p.stdout)[1] or {}).get("is_error"))

def run(job, run_fn, cmd, now=None, **kw):
    """Drop-in for `RUN(cmd, **kw)`: the API path when allowed; when the API refuses (or no key / cannot start) the normal call runs instead."""
    now = now or time.time()
    key = _key() if allowed(job, now) else ""
    if not key: return run_fn(cmd, **kw)
    env = dict(kw.get("env") or os.environ); env["ANTHROPIC_API_KEY"] = key     # this subprocess only
    kw2 = {k: v for k, v in kw.items() if k != "env"}
    asked_json = "--output-format" in cmd
    c2 = cmd if asked_json else list(cmd) + ["--output-format", "json"]
    try: p = run_fn(c2, env=env, **kw2)
    except OSError: return run_fn(cmd, **kw)
    usd, d = _cost(p.stdout)
    st = _load(); st["calls"] = (st.get("calls", []) + [{"at": now, "job": job, "usd": round(usd, 4), "rc": p.returncode, "refused": refused(p)}])[-2000:]; _save(st)
    if refused(p): return run_fn(cmd, **kw)
    if not asked_json: p = subprocess.CompletedProcess(p.args, p.returncode, str(d.get("result") or ""), p.stderr)
    return p

def unused_alert(now=None):
    """-> text (once per cycle) when enabled, under 7 days left in the cycle and under 10% spent; else None."""
    c = conf(); now = now or time.time()
    if not c.get("enabled", False) or float(c.get("monthly_usd") or 0) <= 0: return None
    s = cycle_start(now, c.get("cycle_day", 1)); nxt = cycle_start(s + 33 * 86400, c.get("cycle_day", 1))
    if (nxt - now) / 86400.0 >= 7 or spent(now) >= float(c["monthly_usd"]) * 0.1: return None
    st = _load()
    if st.get("alerted_cycle") == s: return None
    st["alerted_cycle"] = s; _save(st)
    return f"API credit looks unused: {spent(now):.2f} of {float(c['monthly_usd']):.0f} USD spent, {int((nxt - now) / 86400)} days left in the cycle"
