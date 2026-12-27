"""#5487 #5723 How many things reach the owner per Israel day, in ONE number, each ask counted once: question / merge-ok cards, to-do steps, owner scripts, login requests,
chat lines that need him (a role's NEEDS OWNER / NEEDS YOU ASK, TASK or ALARM, msg.py). A chat line and a card or step about the same issue on the same day are one ask.
Above the limit (config `owner_asks_day_max`, default 1) ONE alarm a day goes to the agents through alerts.py (never a message to the owner); it lists every ask outside the
owner-only kinds as a fault to fix, and a fault that comes later the same day repeats that alarm with the longer list. Counting only: nothing is blocked or allowed here.
Numbers, kinds and ids only, never words.
State: <runner runs>/owner_count.json {days: {day: {key: kind}}, faults: {day: [key]}, issues: {day: {key: issue}}, aliases: {day: {other key of a counted ask: its key}}, alarmed: day}. CLI: python3 tools/runner/owner_count.py  (the last 14 days)."""
import collections, json, os, re, sys, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import israel_time

DEFAULT_LIMIT = 1
KEEP_DAYS = 14

# the owner-only kinds (CLAUDE.md 'Owner load', owner_why.KEEP without owner_why.DECIDED)
OWNER_ONLY = ("money", "secret", "privacy", "delete", "account-click", "settings")
_WORDS = (("secret", r"secret|\bkeys?\b|token|login|password|סוד|מפתח|סיסמ|התחבר"), ("money", r"money|paid|budget|\bUSD\b|\$|credit|limit|כסף|תשלום"),
          ("privacy", r"privacy|פרטיות"), ("delete", r"delete|irreversible|מחיק|מחוק"), ("settings", r"settings|permission|הגדר|הרשא"))
_LOGIN_CHECKS = ("cloud-login", "console-login", "drive-connected", "login-days")

def keep_of_text(text):
    """The owner-only kind a chat line or a to-do names, '' when none (= a fault to fix)."""
    return next((k for k, rx in _WORDS if re.search(rx, text or "", re.I)), "")

def keep_of_merge(why_you):
    """The owner-only kind of a merge card from its Hebrew 'why it is yours' part (owner_areas.HE); '' = the merge system's own files (the Opus approver's)."""
    for k, words in (("secret", ("סודות, מפתחות",)), ("delete", ("מחיקה",)), ("settings", ("הגדרות", "הרשאות", "חוקי האישור"))):
        if any(w in (why_you or "") for w in words): return k
    return ""

def of_script(entry):
    """The owner-only kind of an owner script from its registry `reason` ('gate' = an approval rule = permissions)."""
    r = (entry or {}).get("reason") or ""
    return "settings" if r == "gate" else r if r in OWNER_ONLY else ""

def _registry():
    sys.path.insert(0, str(HERE.parent)); import owner_run
    return owner_run.load_registry()

def of_step(item, registry=None):
    """One to-do item -> (kind 'script' | 'login' | 'step', key, owner-only kind). A script has ONE key however it reaches him (card or `owner_run.py --cmd`)."""
    check, steps = item.get("check") or "", " ".join(item.get("steps_he") or [])
    if check.split(":")[0] in _LOGIN_CHECKS: return "login", item["key"], "secret"
    file = check.partition(":")[2] if check.startswith("script-done:") else ""
    ref, path = re.search(r"owner_run\.py --(?:only|cmd) (\d+)", steps), re.search(r"owner_scripts/([\w-]+\.py)", steps)
    file = file or (path[1] if path else "")
    if file or ref:
        try: rows = _registry() if registry is None else registry
        except Exception: rows = []
        e = next((x for x in rows if x.get("file") == file or (ref and not file and x.get("id") == ref[1])), None)
        return "script", f"script:{(e or {}).get('file') or file or ref[1]}", of_script(e)
    if check.startswith("secret:"): return "step", item["key"], "secret"
    return "step", item["key"], keep_of_text(f"{item.get('title_he') or ''} {steps}")

def _runner():
    import runner as R
    return R

def _path(path): return Path(path) if path else _runner().RUNS / "owner_count.json"
def _limit(limit): return int(_runner().CFG.get("owner_asks_day_max", DEFAULT_LIMIT)) if limit is None else limit

def _load(path):
    try: d = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError): d = {}
    return d if isinstance(d, dict) else {}

def _kinds(rows):
    return ", ".join(f"{n} {k}" for k, n in sorted(collections.Counter(rows.values()).items()))

def _alarm(day, text):
    if os.environ.get("OREN_TEST") == "1": return
    import alerts; alerts.raise_alarm("OWNER-ASKS-HIGH", day, text)

def note(kind, key, now=None, path=None, limit=None, alarm=None, keep="", issue=None):
    """Count one ask ('question' | 'merge-ok' | 'step' | 'script' | 'login' | 'chat'); keep = its owner-only kind ('' = none). -> today's count. Never raises: counting never stops an ask."""
    try:
        now = time.time() if now is None else now
        p, limit, day = _path(path), _limit(limit), israel_time.day(now)
        st = _load(p); days = st.get("days") or {}
        today = days.get(day) or {}
        faults, issues, aliases = st.get("faults") or {}, st.get("issues") or {}, st.get("aliases") or {}
        if any(key in rows for part in (days, aliases) for rows in part.values()): return len(today)
        bad, seen, also = faults.get(day) or [], issues.get(day) or {}, aliases.get(day) or {}
        fault = keep not in OWNER_ONLY
        same = [k for k, n in seen.items() if issue and n == int(issue) and "chat" in (kind, today.get(k))]
        if same:      # one ask by two routes: its other key is kept, so a later route by that key (--cmd after the card) is not a new ask
            also[key] = same[0]; added = False
            if kind != "chat":      # the card or script names its kind better than the chat words did: it decides both ways
                added = fault and not any(k in bad for k in same)
                bad = bad + same[:1] if added else bad if fault else [k for k in bad if k not in same]
        else:
            today[key] = kind; days[day] = today; added = fault
            if fault: bad = bad + [key]
            if issue: seen[key] = int(issue)
        st["days"] = {d: days[d] for d in sorted(days)[-KEEP_DAYS:]}
        for name, now_of, all_of in (("faults", bad, faults), ("issues", seen, issues), ("aliases", also, aliases)):
            st[name] = {d: v for d, v in {**all_of, day: now_of}.items() if d in st["days"]}
        over = len(today) > limit and (added or (not same and st.get("alarmed") != day))
        if over: st["alarmed"] = day
        p.parent.mkdir(parents=True, exist_ok=True); p.write_text(json.dumps(st), encoding="utf-8")
        if over:
            listed = ", ".join(f"{today[k]} {k}" for k in bad if k in today)
            tail = f"Faults to fix (not an owner-only kind): {listed}. Orchestrator: fix each at its source and decide it yourself." if listed else "Each is an owner-only kind, no fault to fix: they already reached him, never ask them again."
            (alarm or _alarm)(day, f"OWNER ASKS: {len(today)} today, above the limit {limit} ({_kinds(today)}). {tail}")
        return len(today)
    except Exception: return 0

def report(now=None, path=None, limit=None):
    limit = _limit(limit); st = _load(_path(path)); days = st.get("days") or {}; faults = st.get("faults") or {}
    return "\n".join(f"{d}: {len(r)} ({_kinds(r)})" + (f" OVER LIMIT {limit}" if len(r) > limit else "") + (f" faults: {', '.join(faults[d])}" if faults.get(d) else "")
                     for d, r in sorted(days.items())) or "no owner asks counted yet"

if __name__ == "__main__": print(report())
