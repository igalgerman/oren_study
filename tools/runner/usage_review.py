"""#1483 weekly usage review. The watchdog (nightly_tick) starts ONE cloud agent (Opus, effort medium, never a group) on
usage_review_first (config, default 2026-12-03) at usage_review_hour, then every usage_review_every_days (7). The slot is computed from
the calendar, the state (.runs/usage_review.json) only remembers launch and relay per slot, so a restart loses nothing.
The agent opens the issue 'Usage review <slot>' with SUMMARY: lines (<= 6), one COST: line (its own cost) and at most one QUESTION:;
the watchdog relays that (cost line required, one question kept) once. No issue MISSING_H h after the slot = one ALARM and a retry
launch. Report only: nothing is filed without the owner's yes. Off: config `usage_review = false`."""
import json, subprocess, sys, time
from pathlib import Path
HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
import runner as R

RUNS = R.RUNS
MODEL, EFFORT, MISSING_H, RETRY_MIN, MAX_SUMMARY = "opus", "medium", 6, 30, 6
FIRST, EVERY_DAYS, HOUR = "2026-12-03", 7, 9
PROMPT = ("You are the USAGE REVIEW of the Oren study flow for {slot} in {repo}: ONE agent, read-only except the one issue below. Reuse the earlier "
          "usage reports (reports in the repo, 'Daily retro' and usage issues; do not redo them). Compare the daily usage BEFORE and AFTER the "
          "savings already made, and propose only what is still expensive, each with the evidence (#n or a file). File NOTHING without the owner's yes. "
          "Play data never goes to GitHub (#786): no play numbers, answers or kid words. Size cap: stay under 40 tool calls and never write more than 25 lines. "
          "If the issue 'Usage review {slot}' exists: stop. Else create it (labels usage-review, P2) with exactly: up to 6 lines 'SUMMARY: <finding or proposal>', "
          "one line 'COST: <your own cost of this run>', and at most one line 'QUESTION: <the one decision the owner must make>' (none if nothing needs him). Nothing else.")
LAUNCH, GH = None, R.run      # tests swap in fakes

def cfg(k, d): return R.CFG.get(k, d)

def slot_for(now, enabled=None):
    """Pure: the newest slot date (YYYY-MM-DD) whose start (HOUR local) is at or before now; None = off or before the first."""
    if enabled is None: enabled = bool(cfg("usage_review", True))
    if not enabled: return None
    first = time.mktime(time.strptime(str(cfg("usage_review_first", FIRST)), "%Y-%m-%d")); h = int(cfg("usage_review_hour", HOUR))
    step = int(cfg("usage_review_every_days", EVERY_DAYS)) * 86400
    start = first + h * 3600
    if now < start: return None
    return time.strftime("%Y-%m-%d", time.localtime(first + ((now - start) // step) * step + 3600))   # +1 h: DST-safe date

def start_of(slot): return time.mktime(time.strptime(slot, "%Y-%m-%d")) + int(cfg("usage_review_hour", HOUR)) * 3600

def load():
    try: return json.loads((RUNS / "usage_review.json").read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}

def save(st):
    RUNS.mkdir(exist_ok=True); (RUNS / "usage_review.json").write_text(json.dumps(st), encoding="utf-8")

def relay_text(body, url):
    lines = [l.strip() for l in (body or "").splitlines()]
    s = [l for l in lines if l.startswith("SUMMARY:")][:MAX_SUMMARY]; c = [l for l in lines if l.startswith("COST:")][:1]
    q = [l for l in lines if l.startswith("QUESTION:")][:1]
    if not s or not c: return None
    return "USAGE REVIEW " + url + "\n" + "\n".join(s + c + q)

def tick(tell, log, now=None, launch=None, gh=None):
    """Watchdog hook, every tick; never raises. -> True when something was launched or relayed."""
    now = now or time.time()
    try:
        slot = slot_for(now)
        if not slot: return False
        st = load(); rec = st.get(slot, {})
        if rec.get("relayed"): return False
        gh = gh or GH
        rc, out = gh(["gh", "issue", "list", "--repo", R.REPO, "--state", "all", "--search", f'"Usage review {slot}" in:title', "--json", "number,title,body,url"])
        try: found = next((i for i in json.loads(out or "[]") if i.get("title") == f"Usage review {slot}"), None) if rc == 0 else None
        except ValueError: found = None
        if found:
            text = relay_text(found.get("body"), found.get("url") or f"#{found.get('number')}")
            if text: rec["relayed"] = True; st[slot] = rec; save(st); tell(text); return True
            return False
        if now - start_of(slot) >= MISSING_H * 3600 and not rec.get("alarmed"):
            rec["alarmed"] = True; st[slot] = rec; save(st)
            tell(f"ALARM usage review {slot}: no 'Usage review {slot}' issue {MISSING_H} h after the start. Check the cloud job (usage_review.py).")
        if now - rec.get("launched_at", 0) < MISSING_H * 3600 or now - rec.get("tried_at", 0) < RETRY_MIN * 60: return False
        if launch is None:
            import remote; launch = remote.launch
        r = launch(0, PROMPT.format(slot=slot, repo=R.REPO), R.CFG.get("main_checkout", str(R.ROOT)), name="cloud-usage-review", model=MODEL, desk=True, effort=EFFORT)
        ok = bool((r or {}).get("ok"))
        rec["launched_at" if ok else "tried_at"] = now
        st[slot] = rec; save(st)
        log(f"usage review {slot}: " + ("cloud agent started" if ok else "could not start: " + str((r or {}).get("error", ""))[:150]))
        return ok
    except Exception as e:
        try: log(f"usage review error: {e!r}")
        except Exception: pass
        return False
