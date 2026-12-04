"""#1352 monthly API credit for small background model jobs. OFF by default (config.toml [api_credit] enabled = false).
When on, the named tool-less jobs (config `jobs`, e.g. ai_governor) call the Messages API directly with the key (the subscriber credit does NOT
cover Claude Code / `claude -p`, so no CLI is used); the key goes only in that request's header (never os.environ, never logged). Spend (estimated from token usage) is logged in .runs/api_credit.json. No stop at a
share of `monthly_usd`: jobs use the key until the API refuses or the call fails (any error, timeout, bad reply), then `ask()` returns None and the caller runs
its normal subscription path. `monthly_usd` is only for the unused alert. `unused_alert()` -> text once when the credit looks
unused with < 7 days left in the cycle (`cycle_day` = day of month the credit renews). Claiming the credit / creating the key stay owner steps."""
import json, os, time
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

MODELS = {"haiku": "claude-haiku-5-5", "sonnet": "claude-sonnet-5-5", "opus": "claude-opus-5-5"}
URL = "https://api.anthropic.com/v1/messages"
POST = None      # tests swap in a fake: (url, headers, body_dict, timeout) -> response dict; default = urllib

def _post(url, headers, body, timeout):
    import urllib.request
    req = urllib.request.Request(url, json.dumps(body).encode(), headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r: return json.loads(r.read().decode("utf-8"))

# per-million-token USD price for the local spend log only (an estimate; nothing stops on it)
PRICE = {"haiku": (1.0, 5.0), "sonnet": (3.0, 15.0), "opus": (5.0, 25.0)}

def ask(job, prompt, model="sonnet", timeout=180, max_tokens=2000, now=None):
    """Direct Messages API call (NOT Claude Code: the subscriber credit does not cover it). -> text, or None when off / no key /
    the API refuses or fails (the caller then runs its normal path). No tools: only for jobs that need none."""
    now = now or time.time(); key = _key() if allowed(job, now) else ""
    if not key: return None
    body = {"model": MODELS.get(model, model), "max_tokens": max_tokens, "messages": [{"role": "user", "content": prompt}]}
    try: d = (POST or _post)(URL, {"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"}, body, timeout)
    except Exception: d = None            # key only in this request's header; the error text is not kept (it could echo a header)
    if not isinstance(d, dict) or d.get("type") == "error" or not d.get("content"):
        st = _load(); st["calls"] = (st.get("calls", []) + [{"at": now, "job": job, "usd": 0, "refused": True}])[-2000:]; _save(st); return None
    u = d.get("usage") or {}; pi, po = PRICE.get(model, (5.0, 25.0))
    usd = (u.get("input_tokens", 0) * pi + u.get("output_tokens", 0) * po) / 1e6
    st = _load(); st["calls"] = (st.get("calls", []) + [{"at": now, "job": job, "usd": round(usd, 4), "refused": False}])[-2000:]; _save(st)
    try:                                   # #2053: the same key pays the credit lane; the console counts this spend, so the lane's ledger (the pace balance) must too
        import credit_review; credit_review.ledger({"ts": int(now), "issue": 0, "job": job, "source": "api_credit", "status": "ok", "cost_usd": round(usd, 4)}, R.RUNS)
    except Exception: pass
    return "".join(b.get("text", "") for b in d["content"] if isinstance(b, dict))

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
