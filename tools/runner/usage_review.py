"""#1483 weekly usage review. The watchdog (nightly_tick) starts ONE cloud agent (Opus, effort medium, never a group) on
usage_review_first (config, default 2026-12-03) at usage_review_hour, then every usage_review_every_days (7). The slot is computed from
the calendar, the state (.runs/usage_review.json) only remembers launch and relay per slot, so a restart loses nothing.
The agent opens the issue 'Usage review <slot>' with SUMMARY: lines (<= 6), one COST: line (its own cost) and at most one QUESTION:;
the watchdog relays that (cost line required, one question kept) once and sends the agent's Hebrew owner report comment (#784) to the
inspector; the one question is filed by the agent via tools/file.py question. No issue MISSING_H h after a launch = an alarm (watchdog
alarm(), #844) and ONE retry launch; after the retry only an alarm. Report only: nothing else is filed without the owner's yes. Off: config `usage_review = false`."""
import json, re, sys, time
from pathlib import Path
HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
import runner as R

RUNS = R.RUNS
MODEL, EFFORT, MISSING_H, RETRY_MIN, MAX_SUMMARY = "opus", "medium", 6, 30, 6
MAX_LAUNCHES, CHECK_MIN = 2, 30          # review fix 1: the first launch + ONE retry per run, then only an alarm; GitHub checked once per 30 min
FIRST, EVERY_DAYS, HOUR = "2026-12-03", 7, 9
PROMPT = ("You are the USAGE REVIEW of the Oren study flow for {slot} in {repo}: ONE agent, read-only except the items below. Reuse the earlier "
          "usage reports (reports in the repo, 'Daily retro' and usage issues; do not redo them). Compare the daily usage BEFORE and AFTER the "
          "savings already made, and propose only what is still expensive, each with the evidence (#n or a file). File NOTHING else without the owner's yes. "
          "Play data never goes to GitHub (#786): no play numbers, answers or kid words. Size cap: stay under 40 tool calls and never write more than 25 lines. "
          "If the issue 'Usage review {slot}' exists: stop. Else, in this order: "
          "(1) if one decision needs the owner, file it ONCE with `python3 tools/file.py question --path tools/runner/usage_review.py --title '<short Hebrew question>' "
          "--body '<Hebrew: the decision, the options, your recommended option first>' --why '<Hebrew: one sentence, why he is asked>' --keep money` (one decision = one question; none if nothing needs him; without --keep it is refused, #3399). "
          "(2) create the issue with `python3 tools/file.py issue --creator health --path tools/runner/usage_review.py --label P2 --title 'Usage review {slot}' --body '<body>'` "
          "where the body has exactly: up to 6 lines 'SUMMARY: <finding or proposal>', one line 'COST: <a number: your own cost of this run>' and, "
          "only if you filed a question in step 1, one line 'QUESTION: #<its number> <the question>', "
          "then a '## Acceptance' heading with one line '- [ ] the report is posted'. "
          "(3) post a short plain-HEBREW owner report as a comment on that issue (#784: findings, recommendation, proposals NOT filed). Nothing else.")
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
    if not re.search(r"\d", c[0]): c = [c[0] + " (no number given)"]
    return "USAGE REVIEW " + url + "\n" + "\n".join(s + c + q)

def owner_report(comments):
    """#784: the last trusted comment that is not a control line = the agent's Hebrew owner report ('' = none)."""
    for c in reversed(R.trust.only(comments)):
        b = (c.get("body") or "").strip()
        if b and not b.startswith(("RESULT:", "Runner:", "VERDICT:", "TEST:", "QUESTION:", "SUMMARY:")): return b
    return ""

def send_report(text):
    """#3356: report texts go to the orchestrator (it forwards them to the reports page), not to the inspector."""
    if getattr(R, "USE_HERDR", False): return R.hc("send", "orchestrator", text, timeout=30)[0]
    return None

def tick(tell, log, alarm=None, now=None, launch=None, gh=None, inspector=None):
    """Watchdog hook, every tick; never raises. -> True when something was launched or relayed.
    One run = the first launch, ONE retry when no issue came MISSING_H h later (with an alarm), then only an alarm until the next run."""
    now = now or time.time()
    try:
        slot = slot_for(now)
        if not slot: return False
        st = load(); rec = st.get(slot, {})
        if rec.get("relayed"): return False
        launches = rec.get("launches", 1 if rec.get("launched_at") else 0)
        if launches and now - rec.get("checked_at", 0) < CHECK_MIN * 60: return False   # BLUE: GitHub once per CHECK_MIN, not every tick
        gh = gh or GH
        rec["checked_at"] = now; st[slot] = rec; save(st)
        rc, out = gh(["gh", "issue", "list", "--repo", R.REPO, "--state", "all", "--search", f'"Usage review {slot}" in:title', "--json", "number,title,body,url,author,comments"])
        try: found = next((i for i in json.loads(out or "[]") if i.get("title") == f"Usage review {slot}" and R.trust.ok(i)), None) if rc == 0 else None
        except ValueError: found = None
        if found:
            url = found.get("url") or f"#{found.get('number')}"
            text = relay_text(found.get("body"), url)
            if text:
                rec["relayed"] = True; st[slot] = rec; save(st); tell(text)
                rep = owner_report(found.get("comments"))
                if rep: (inspector or send_report)(f"REPORT usage review {slot} {url}:\n{rep}")   # #784: reaches the owner's reports page
                return True
            return False
        if launches and now - rec.get("launched_at", 0) >= MISSING_H * 3600 and rec.get("alarms", 0) < launches:
            rec["alarms"] = rec.get("alarms", 0) + 1; st[slot] = rec; save(st)
            last = launches >= MAX_LAUNCHES
            msg = (f"usage review {slot}: no 'Usage review {slot}' issue {MISSING_H} h after launch {launches}/{MAX_LAUNCHES}. "
                   + ("No more launches until the next run; check the cloud job (usage_review.py)." if last else "One retry launch now."))
            if alarm: alarm("usage_review", slot, msg)
            else: log("alarm (no alarm hook) " + msg)
        if launches >= MAX_LAUNCHES or (launches and rec.get("alarms", 0) < launches): return False
        if now - rec.get("tried_at", 0) < RETRY_MIN * 60: return False
        if launch is None:
            import remote; launch = remote.launch
        r = launch(0, PROMPT.format(slot=slot, repo=R.REPO), R.CFG.get("main_checkout", str(R.ROOT)), name="cloud-usage-review", model=MODEL, desk=True, effort=EFFORT)
        ok = bool((r or {}).get("ok"))
        if ok: rec["launched_at"] = now; rec["launches"] = launches + 1
        else: rec["tried_at"] = now
        st[slot] = rec; save(st)
        log(f"usage review {slot}: " + (f"cloud agent started ({launches + 1}/{MAX_LAUNCHES})" if ok else "could not start: " + str((r or {}).get("error", ""))[:150]))
        return ok
    except Exception as e:
        try: log(f"usage review error: {e!r}")
        except Exception: pass
        return False
