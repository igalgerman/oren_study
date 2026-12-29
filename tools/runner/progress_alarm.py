"""#891 No-progress alarm: the owner hears on his phone when work is ready but nothing has moved for `progress_alarm_min` (60) minutes.
One number, time since the last real progress, read from the GitHub cache (.runs/gh_cache.json, no new gh calls). Progress = the newest of:
a PR merged, a PR opened, a commit on a PR / lane branch, an issue closed, a RESULT or VERDICT comment, an issue moving to in-progress (stats 'start').
decide() is ONE pure function (timestamps and counts -> send / remind / recovered / no) (the cloud twin of #866 was retired, #2482).
cause() picks ONE probable cause by rules. State (.runs/progress_alarm.json) survives a restart; its 'text' is the NEEDS-ATTENTION line
for the panel and dashboard. Never fixes anything. Quiet hours (config progress_quiet_hours = "23-7", default none) and 'nothing startable' are skipped.
#6449 the exception: a standstill at 0 ready tasks with open work rings the phone once per stop, at any hour (still_line), from the manager's beat file (BEAT)."""
import calendar, json, os, re, time
from pathlib import Path
import localcfg   # #1837: config.toml + the owner's config.local.toml

HERE = Path(__file__).resolve().parent
RUNS = Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")
try: _C = localcfg.load(HERE)
except Exception: _C = {}
MIN = float(_C.get("progress_alarm_min", 60))
QUIET = str(_C.get("progress_quiet_hours", ""))
EVERY_S, AGAIN_H, REMIND_H = 300, 3, 6
CACHE_MAX_AGE = 600           # an older cache = watchdog trouble, not a stall: no verdict
STATE = "progress_alarm.json"
BEAT = Path.home() / "link" / "watch" / "beat.json"   # #6449: the manager's own check writes it every minute {at, standing, id, since, told_at}; under the home of the user the watchdog runs as (#5315)
BEAT_STALE_S, STANDING_S = 600, 1800
SIGNAL = re.compile(r"^\s*(RESULT|VERDICT)\b", re.M)

def iso(s):
    """GitHub UTC time -> epoch, 0 when empty/unparsable."""
    try: return calendar.timegm(time.strptime((s or "")[:19], "%Y-%m-%dT%H:%M:%S"))
    except ValueError: return 0

# ---------- pure ----------
def last_progress(cache, events=()):
    """Newest progress time (epoch) in the gh cache dict (+ stats events: 'start' = an issue moved to in-progress); 0 = none seen."""
    t = [0]
    for p in cache.get("prs") or []:
        t += [iso(p.get("mergedAt")), iso(p.get("createdAt"))] + [iso(c.get("committedDate")) for c in p.get("commits") or []]
        t += [iso(c.get("createdAt")) for c in p.get("comments") or [] if SIGNAL.search(c.get("body") or "")]
    for i in cache.get("closed") or []: t.append(iso(i.get("closedAt")))
    for i in cache.get("open") or []:
        t += [iso(c.get("createdAt")) for c in i.get("comments") or [] if SIGNAL.search(c.get("body") or "")]
    t += [iso(v) for v in (cache.get("lanes") or {}).values()]
    t += [e.get("ts") or 0 for e in events if e.get("event") == "start"]
    return max(t)

def startable_count(issues, prs, runner, max_core, core_held=0):
    """#3044: ready issues that can really start (the watchdog lanes split, ready_hold.split); work held for the owner merge-OK or the core limit is not ready work."""
    import ready_hold
    return len(ready_hold.split(issues, prs, max_core, core_held, runner=runner)["startable"])

def open_work(issues):
    """#6449: at least one open task (no_lane.is_task) that is not labelled `later`."""
    import no_lane
    return any(no_lane.is_task(i) and "later" not in (i.get("labels") or []) for i in issues)

def still_line(now, last, ready, open_work_, beat, st, min_=MIN):
    """#6449 pure: -> the line to ring now, or '' (beat: the manager's beat dict, None = missing/unreadable). Drops st['still'] once the stop has ended
    (progress or a ready task); the caller sets it after a send that got through, so one stop gives one line."""
    if "still" in st and (ready > 0 or last > st["still"]): del st["still"]
    if ready > 0 or not open_work_ or "still" in st: return ""
    try: fresh = now - beat["at"] <= BEAT_STALE_S
    except (TypeError, KeyError): fresh = False
    if not fresh:
        if now - max(last, st["since"]) < min_ * 60: return ""
        return f"עצירה: אין אף משימה מוכנה ואין התקדמות כבר {int(min_)} דקות. העבודה עומדת, צריך לבדוק את המחשב."
    since = beat.get("since")
    if beat.get("standing") is not True or beat.get("told_at") is not None or not isinstance(since, (int, float)): return ""
    if now - since < STANDING_S or str(beat.get("id")) in st.get("beat_ids", []): return ""
    return f"עצירה: המנהל מדווח שהעבודה עומדת כבר {STANDING_S // 60} דקות לפחות ואין אף משימה מוכנה. צריך לבדוק את המחשב."

def read_beat(path=None):
    try: return json.loads(Path(path or BEAT).read_text(encoding="utf-8"))
    except (OSError, ValueError): return None

def quiet_now(spec, hour):
    """'23-7' = quiet from 23:00 to 07:00 local; '' = never."""
    m = re.fullmatch(r"\s*(\d{1,2})\s*-\s*(\d{1,2})\s*", spec or "")
    if not m: return False
    a, b = int(m[1]), int(m[2])
    return a <= hour < b if a < b else (hour >= a or hour < b)

def decide(now, last, ready, st, min_=MIN, quiet=False, remind_h=REMIND_H):
    """Pure. now/last: epoch, ready: startable issues, st: {since, alarm_at, sent_at}. -> ('send'|'remind'|'recovered'|'no', new st).
    last = 0 (nothing seen) counts from st['since'] (first look), so a restart never alarms at once."""
    st = dict(st or {})
    st.setdefault("since", now)
    quiet_for = now - max(last, st["since"])
    if st.get("alarm_at"):
        if last > st.get("alarm_last", 0):                                    # progress is back
            for k in ("alarm_at", "sent_at", "alarm_last"): st.pop(k, None)
            return "recovered", st
        if quiet or ready <= 0: return "no", st
        if now - st.get("sent_at", 0) >= remind_h * 3600:
            st["sent_at"] = now; return "remind", st
        return "no", st
    if quiet or ready <= 0 or quiet_for < min_ * 60: return "no", st
    st["alarm_at"] = st["sent_at"] = now; st["alarm_last"] = max(last, st["since"])
    return "send", st

def auto_limit0(gv):
    """#2571 pure: governor.json says the soft daily limit is used up (room <= 0) or 0: only the floor lane runs."""
    a = (gv or {}).get("auto") or {}
    return bool(a) and ((a.get("room") or 0) <= 0 or (a.get("limit") or 0) <= 0)

def cause(s):
    """Pure: first matching cause (a key) from signals {beat_age_s, control_bad, main_red, lock_min, budget_pct, stop, frozen, all_busy}."""
    if s.get("beat_age_s") is None or s["beat_age_s"] > 300: return "watchdog"
    if s.get("gov_hold"): return "hold"      # #1491: the governor holds 0 lanes on purpose (night floor 0, over the week budget): a known reason, not 'unknown'
    if s.get("stop"): return "quota"
    if s.get("frozen"): return "frozen"
    if s.get("control_bad"): return "control"
    if s.get("main_red"): return "ci"
    if (s.get("lock_min") or 0) > 20: return "lock"
    if s.get("budget_pct") is not None and s["budget_pct"] < 20: return "github"
    if s.get("tester_wait"): return "tester"     # #1396: a run waits for its tester (the preview is being played): named, not 'all lanes active'
    if s.get("auto_limit0"): return "limit0"     # #2571: the soft daily limit is 0 / used up: only the floor lane runs
    if s.get("all_busy"): return "lanes"
    return "unknown"

CAUSES = {"watchdog": "המשגיח לא פועל", "quota": "מגבלת שימוש (עצירה)", "frozen": "המערכת מוקפאת",
          "control": "המתאם או המפקח תקועים", "ci": "הבדיקות על main אדומות", "lock": "נעילת המיזוג תפוסה",
          "github": "מכסת GitHub נמוכה", "lanes": "כל הנתיבים פעילים בלי שינוי", "unknown": "לא ידוע",
          "limit0": "מגבלת היום מלאה, רק נתיב הרצפה פועל", "hold": "המנהל מחזיק 0 נתיבים בכוונה", "tester": "ממתין לבודק"}

def hold_text(h):
    """#1491: the known reason in plain words: the real rule name and when it is expected to end ('' resume = no known time)."""
    h = h or {}
    return f"{CAUSES['hold']} ({h.get('rule') or 'governor'})" + (f", חזרה צפויה עד {h['resume']}" if h.get("resume") else ", ממשיך כשהתקציב מאפשר")

def waiting_testers(runs=None):
    """#1396: the issue numbers whose run waits for its tester now: `.runs/<n>/tester_wait` holds a live pid (remote.waiting_core)."""
    import remote
    runs = Path(runs or RUNS)
    try: nums = sorted(int(d.name) for d in runs.iterdir() if d.is_dir() and d.name.isdigit())
    except OSError: return []
    return [n for n in nums if remote.waiting_core(n, runs, "tester_wait")]

def message(kind, min_, ready, busy, why, hold=None, tester=None):
    if kind == "recovered": return "חזר לעבוד"
    if why == "hold": return f"{'תזכורת: ' if kind == 'remind' else ''}אין התקדמות {int(min_)} דקות: {ready} משימות מוכנות, {busy} פעילות. סיבה: {hold_text(hold)}."
    pre = "תזכורת: " if kind == "remind" else ""
    if why == "tester": return f"{pre}אין התקדמות {int(min_)} דקות: {ready} משימות מוכנות, {busy} פעילות. סיבה: {CAUSES['tester']}: " + ", ".join(f"#{n}" for n in tester or []) + "."
    return f"{pre}אין התקדמות {int(min_)} דקות: {ready} משימות מוכנות, {busy} פעילות. בדוק את המחשב. סיבה: {CAUSES[why]}."

def line(st):
    """NEEDS-ATTENTION line for the panel and dashboard, '' when no alarm is on."""
    if not st.get("alarm_at"): return ""
    h = (st.get("at", st["alarm_at"]) - st["alarm_last"]) / 3600
    return f"NEEDS-ATTENTION: no progress {max(1, round(h))}h"

# ---------- side effects ----------
def count(runs=None, now=None, hours=24):
    """Alarm and reminder messages sent in the last `hours` (the night report counts them)."""
    now = now or time.time()
    return sum(now - x < hours * 3600 for x in _load(runs or RUNS).get("log", []))

def _load(runs):
    try: return json.loads((Path(runs) / STATE).read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}

def tick(now, cache, events, ready, busy, signals, send_owner, send_hc, log=print, runs=None, hour=None, frozen=False, ring=None, open_work=False, beat_path=None):
    """Watchdog hook (every EVERY_S): -> the message sent, or None. signals() is read only when an alarm goes out.
    #1278: frozen = the stop is on purpose: no alarm or reminder, and the state restarts (quiet timer from now, alarm cleared), so the
    first minutes after unfreeze never alarm. Unfreezing (#1268's switch back) is what turns the alarm on again.
    #6449: ring (the owner's phone rings; 0 = not sent, tried again) + open_work turn on the 0-ready standstill line (still_line)."""
    runs = Path(runs or RUNS)
    if frozen:
        st = {k: v for k, v in _load(runs).items() if k in ("log", "still", "beat_ids")}
        st.update(since=now, at=now, text="")
        try:
            runs.mkdir(parents=True, exist_ok=True)
            (runs / STATE).write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8")
        except OSError as e: log(f"progress alarm state not saved: {e!r}")
        return None
    if not cache or now - cache.get("ts", 0) > CACHE_MAX_AGE: return None
    st = _load(runs)
    last = last_progress(cache, events)
    q = quiet_now(QUIET, time.localtime(now).tm_hour if hour is None else hour)
    act, st = decide(now, last, ready, st, MIN, q)
    msg = None
    if act != "no":
        sig = signals() if act != "recovered" else {}
        why = cause(sig) if act != "recovered" else ""
        msg = message(act, MIN, ready, busy, why, sig.get("gov_hold"), sig.get("tester_wait"))
        log(f"progress alarm {act}: {msg}")
        if act != "recovered": st["log"] = [x for x in st.get("log", []) if now - x < 7 * 86400] + [now]
        for f in (send_owner, send_hc):
            try: f(msg)
            except Exception as e: log(f"progress alarm not delivered: {e!r}")
    if ring:
        beat = read_beat(beat_path)
        still = still_line(now, last, ready, open_work, beat, st, MIN)
        if still:
            log(f"progress alarm standstill: {still}")
            try: sent = ring(still)
            except Exception as e: sent = 0; log(f"progress alarm not delivered: {e!r}")
            if sent:
                msg = still
                st["still"] = last
                if isinstance(beat, dict) and beat.get("standing") is True: st["beat_ids"] = (st.get("beat_ids", []) + [str(beat.get("id"))])[-20:]
                st["log"] = [x for x in st.get("log", []) if now - x < 7 * 86400] + [now]
                try: send_hc(still)
                except Exception as e: log(f"progress alarm not delivered: {e!r}")
    st["at"] = now
    st["text"] = line(st)
    try:
        runs.mkdir(parents=True, exist_ok=True)
        (runs / STATE).write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8")
    except OSError as e: log(f"progress alarm state not saved: {e!r}")
    return msg
