#!/usr/bin/env python3
"""#2623 daily D1 rows_read alarm, #5818 and the rows written alarm. Uses the read-only meter reader tools/d1_meter.py (#2635, read-only token on this PC). Hourly gate; counts the reads and the writes since the last 00:00 UTC reset (#5258); at 50 / 75 / 90 percent of the
5,000,000 rows read or the 100,000 rows written a day limit (both are the account's, all databases together) ONE alarm per level per day through watchdog.alarm (orchestrator), before the provider mail. No token = ONE named `unknown` line a day. Counts only, no play data.
Usage: python3 tools/runner/d1_meter_tick.py [--check]"""
import json, os, subprocess, sys, time, urllib.request
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import d1_meter as M

LIMIT = 5_000_000
WRITE_LIMIT = 100_000      # #5818 the free plan's rows written a day; over it every write of the account fails, the family save too
REQUEST_LIMIT = 100_000
LEVELS = (50, 75, 90)

def pct(n, limit=LIMIT): return int(n * 100 / limit)
def level(n, limit=LIMIT): return max([l for l in LEVELS if pct(n, limit) >= l] or [0])

def home():
    import playlog; return playlog.HOME   # the private data folder, never the repo

def cf_tests_resume_at(now=None, state_file=None):
    """Return the UTC reset timestamp while factory Cloudflare tests are paused."""
    now = time.time() if now is None else now
    sf = Path(state_file) if state_file else home() / "d1_meter_tick.json"
    try:
        reset = json.loads(sf.read_text(encoding="utf-8")).get("cf_tests_resume_at", 0)
    except (OSError, ValueError, AttributeError):
        return None
    return reset if isinstance(reset, int) and now < reset else None

STOP_VAR = "CF_TESTS_STOP_UNTIL"      # a repo variable the game's workflows read: their live-site walks are skipped before this UTC time

def publish_stop(reset, run=subprocess.run):
    """Write the reset time to the game repo's variable STOP_VAR (create it on first use). -> True when written."""
    try:
        import projects
        base = f"repos/{projects.repo_for('game')}/actions/variables"
        fields = ["-f", f"name={STOP_VAR}", "-f", f"value={reset}"]
        for method, path in (("PATCH", f"{base}/{STOP_VAR}"), ("POST", base)):
            if run(["gh", "api", "-X", method, path, *fields], capture_output=True, text=True, timeout=60).returncode == 0: return True
    except Exception: pass
    return False

def usage_alarms(now, day, state, alarm, token_home, call, save, publish=None):
    """#6243: each free-plan quota is shared by the account and resets at UTC midnight."""
    workers, kv = M.read_daily_usage(token_home, call, now)
    requests = sum(workers.values()) if workers is not None else 0
    reset = (int(now) // 86400 + 1) * 86400
    if pct(requests, REQUEST_LIMIT) >= 80 and state.get("cf_tests_resume_at") != reset:
        state["cf_tests_resume_at"] = reset
        save()
    if publish and state.get("cf_tests_resume_at") == reset and state.get("cf_stop_published") != reset:
        if publish(reset):
            state["cf_stop_published"] = reset
        elif alarm and state.get("cf_stop_unpublished") != day:
            state["cf_stop_unpublished"] = day
            alarm("CF-DAILY-USAGE", f"workers-stop-var-{day}", f"The repo variable {STOP_VAR} could not be written: the live-site walks in GitHub Actions still run. It is tried again in an hour.")
        save()
    if not alarm:
        return
    usage = state.get("cf_usage", {})
    if usage.get("day") != day:
        usage = {"day": day, "sent": {}}
    state["cf_usage"] = usage
    sent = usage["sent"]
    meters = []
    if workers is not None:
        split = ", ".join(f"{name} {count:,}" for name, count in sorted(workers.items()))
        meters.append(("workers", "Workers requests", requests, REQUEST_LIMIT, f" By project: {split}."))
    if kv is not None:
        for action, limit in (("read", 100_000), ("write", 1_000), ("delete", 1_000), ("list", 1_000)):
            meters.append((f"kv-{action}", f"KV {action} operations", kv.get(action, 0), limit, ""))
    for key, label, count, limit, detail in meters:
        percent = pct(count, limit)
        high_subject = f"workers-80-stop-{day}" if key == "workers" else f"{key}-80-{day}"
        if percent < 60 or high_subject in sent:
            continue
        threshold = 80 if percent >= 80 else 60
        subject = high_subject if threshold == 80 else f"{key}-60-{day}"
        if subject not in sent:
            stop = " Factory Cloudflare tests are stopped until the reset." if key == "workers" and threshold == 80 else ""
            alarm("CF-DAILY-USAGE", subject,
                  f"Cloudflare {label} crossed {threshold} percent of the account's daily limit "
                  f"({count:,}/{limit:,}, now {percent} percent). The limit resets at 00:00 UTC.{stop}{detail}")
            sent[subject] = now
    for name, counts in (("Workers requests", workers), ("KV operations", kv)):
        if counts is None and name not in sent:
            alarm("D1-METER-UNKNOWN", f"cf-{name.lower().replace(' ', '-')}",
                  f"Cloudflare {name} analytics unreadable. The 60 and 80 percent quota alarms are unavailable.",
                  info=True)
            sent[name] = now


def tick(now=None, state_file=None, alarm=None, read=None, token_home=None, writers=None, usage_call=None, publish=None):
    """-> {ok, skipped?, error?, rows?, pct?, alarmed?, written?, alarmed_written?}. `read` returns (rows_read, rows_written) or None; `writers` the top writers (d1_meter.top_writers), asked only for a write alarm."""
    now = time.time() if now is None else now
    sf = Path(state_file) if state_file else home() / "d1_meter_tick.json"
    try: st = json.loads(sf.read_text(encoding="utf-8"))
    except (OSError, ValueError): st = {}
    day = time.strftime("%Y-%m-%d", time.gmtime(now))
    if now - st.get("last", 0) < 3600: return {"ok": False, "skipped": "gate"}
    st["last"] = now
    def save():
        if sf == Path(os.devnull): return
        try:
            sf.parent.mkdir(parents=True, exist_ok=True)
            pending = sf.with_name(f"{sf.name}.{os.getpid()}.tmp")
            pending.write_text(json.dumps(st), encoding="utf-8")
            pending.replace(sf)
        except OSError: pass
    if not M.read_token(token_home):
        first = st.get("unknown_day") != day; st["unknown_day"] = day; save()
        if first and alarm: alarm("D1-METER-UNKNOWN", "d1", "D1, Workers and KV meters unknown: no read-only Cloudflare token on this PC (owner card of #2635). The provider mail is the only warning until then.", info=True)
        return {"ok": False, "skipped": "no token"}
    if usage_call is not None or (read is None and not os.environ.get("OREN_TEST")):
        usage_alarms(now, day, st, alarm, token_home, usage_call, save,
                     publish or (None if os.environ.get("OREN_TEST") or state_file == os.devnull else publish_stop))
        save()
    since = max(int(now) % 86400, 1)      # #5258: the daily limit resets at 00:00 UTC; at the reset itself the window is 1 s, never zero
    r = read() if read else M.read_meter(token_home, now=int(now) - int(now) % 86400 + since, window=since)
    if r is None:      # #2664: the meter is unreadable (today always): the owner must see the alarm is blind, ONE named line a day
        first = st.get("unreadable_day") != day; st["unreadable_day"] = day; save()
        if first and alarm: alarm("D1-METER-UNKNOWN", "d1-unreadable", "D1 rows_read meter unreadable: the daily D1 alarm is blind until the meter reader works (#2664). The provider mail is the only warning until then.", info=True)
        return {"ok": False, "error": "meter unreadable"}
    n = int(r[0]); lv = level(n); sent = st.get("sent", {}) if st.get("sent_day") == day else {}
    st["sent_day"] = day; alarmed = None
    if lv and str(lv) not in sent and alarm:
        alarm("D1-ROWS-READ", f"d1-{lv}", f"D1 rows_read since the 00:00 UTC reset is {pct(n)} percent of the 5,000,000 daily limit ({n}). At 100 percent saves, the event log and new voice audio fail until the reset at 02:00 Israel (03:00 in summer). Find the top reader (D1 Query Insights).")
        sent[str(lv)] = now; alarmed = lv
    w = int(r[1]); wl = level(w, WRITE_LIMIT); alarmed_w = None
    if wl and f"w{wl}" not in sent and alarm:
        try: top = M.writers_text((writers or (lambda: M.top_writers(token_home, now=int(now) - int(now) % 86400 + since, window=since)))() or [])
        except Exception: top = ""      # the names are a help, never a reason to miss the alarm
        alarm("D1-ROWS-WRITTEN", f"d1w-{wl}", f"D1 rows written since the 00:00 UTC reset are {pct(w, WRITE_LIMIT)} percent of the 100,000 daily limit ({w}). At 100 percent family saves, the event log and previews fail until the reset at 02:00 Israel (03:00 in summer). "
              + (f"Top writers: {top}. Check the first one; stop it only if it is a tool or a test. Never stop family saves." if top else "Find the top writer: python3 tools/d1_meter.py --writers " + day + "."))
        sent[f"w{wl}"] = now; alarmed_w = wl
    st["sent"] = sent; save()
    return {"ok": True, "rows": n, "pct": pct(n), "alarmed": alarmed, "written": w, "alarmed_written": alarmed_w}

SIZE_STEP = 5      # #6052: a database nothing more can leave speaks again only when it grew by this many points
MOVE_WAIT = 2 * 86400 - 3600      # #6052: the same first clip still waits after two daily move runs (an hour less: this check runs hourly)
SIZE_PCT = 80      # #5789: at this share of one database's limit (free plan: 500 MB) writes, the family save among them, are close to failing

def site_size():
    """The live worker's own database sizes (GET /api/tts/status?size=1, no token) -> {main, voice: [..], limit, next} or None."""
    try:
        from game_canary import SITE      # the one live address of the game
        with urllib.request.urlopen(urllib.request.Request(SITE +"/api/tts/status?size=1", headers={"user-agent": "game-d1-size"}), timeout=30) as r:
            s = json.loads(r.read().decode()).get("size")
        return s if s and s.get("limit") and s.get("main") else None
    except Exception: return None

def size_tick(now=None, state_file=None, alarm=None, read=None):
    """#5789 daily: one alarm per database at SIZE_PCT percent of its limit or more. Unreadable = one named `unknown` line a day, tried again the next hour.
    #6052 `next` = the first clip that waits to leave `main` (None = nothing more can move): the alarm of a database nothing can leave (a voice one, or `main` with next None) is not
    repeated daily, only when it grew by SIZE_STEP points or was under SIZE_PCT in between; the same `next` for two days = the move stands still, a D1-MOVE warning each day until it moves.
    -> {ok, skipped?, error?, alarmed?}."""
    now = time.time() if now is None else now
    if read is None and os.environ.get("OREN_TEST"): return {"ok": False, "skipped": "test"}      # a test never reads the live site
    sf = Path(state_file) if state_file else home() / "d1_size_tick.json"
    if read is None and cf_tests_resume_at(now=now):
        return {"ok": False, "skipped": "Cloudflare request quota"}
    try: st = json.loads(sf.read_text(encoding="utf-8"))
    except (OSError, ValueError): st = {}
    day = time.strftime("%Y-%m-%d", time.gmtime(now))
    if st.get("ok_day") == day or now - st.get("last", 0) < 3600: return {"ok": False, "skipped": "gate"}
    st["last"] = now
    def save():
        try: sf.parent.mkdir(parents=True, exist_ok=True); sf.write_text(json.dumps(st), encoding="utf-8")
        except OSError: pass
    s = (read or site_size)()
    if not s:
        first = st.get("unknown_day") != day; st["unknown_day"] = day; save()
        if first and alarm: alarm("D1-METER-UNKNOWN", "d1-size-unreadable", "D1 database size unreadable (the site's /api/tts/status?size=1 gave none): the 80 percent size alarm is blind until it answers.", info=True)
        return {"ok": False, "error": "size unreadable"}
    alarmed, told, nxt = [], st.get("told", {}), s.get("next")
    for name, n in [("main", s["main"])] + [(f"voice{i}", v) for i, v in enumerate(s.get("voice") or [], 1)]:
        p = int(n * 100 / s["limit"])
        if p < SIZE_PCT: told.pop(name, None); continue
        if "next" in s and (name != "main" or nxt is None) and p < told.get(name, 0) + SIZE_STEP: continue
        if alarm:
            alarm("D1-SIZE", f"d1-size-{name}", f"D1 database '{name}' of the game is at {p} percent of its {s['limit'] // 1_000_000} MB limit. When it is full, writes fail (the family save is in 'main'). Make room before that (#5789).")
            alarmed.append(name); told[name] = p
    if not nxt: st.pop("move", None)
    elif (st.get("move") or {}).get("next") != nxt: st["move"] = {"next": nxt, "since": now}
    elif now - st["move"]["since"] >= MOVE_WAIT and alarm:
        alarm("D1-MOVE", "voice-move", "The voice clips stopped moving out of the game database: the same first clip has waited 2 days or more. Read the last `voice-move` job of deploy.yml (its last line says why) and fix it; until then the game database keeps the clips (#5789).")
        alarmed.append("move")
    st["told"] = told; st["ok_day"] = day; save()
    return {"ok": True, "alarmed": alarmed}

def hourly(now=None, log_file=None, read=None, token_home=None):
    """#3419: ONE line per full hour, `YYYY-MM-DDTHH:00Z rows_read=N rows_written=M`, appended to d1_hourly.log in the private data folder (counts only, never in the repo).
    The hour is the last full UTC hour that ended at least 15 minutes ago (Cloudflare analytics lag, so a fresher hour would be undercounted); an hour already in the file is not written again. `read(end, window)` -> (read, written) or None.
    -> the line written, or None (no token, unreadable, or already logged)."""
    now = time.time() if now is None else now
    end = int((now - 900) // 3600) * 3600; stamp = time.strftime("%Y-%m-%dT%H:00Z", time.gmtime(end - 3600))
    lf = Path(log_file) if log_file else home() / "d1_hourly.log"
    try: seen = lf.read_text(encoding="utf-8")
    except OSError: seen = ""
    if any(l.startswith(stamp + " ") for l in seen.splitlines()): return None
    r = read(end, 3600) if read else M.read_meter(token_home, now=end, window=3600)
    if r is None: return None
    line = f"{stamp} rows_read={int(r[0])} rows_written={int(r[1])}"
    try: lf.parent.mkdir(parents=True, exist_ok=True); open(lf, "a", encoding="utf-8").write(line + "\n")
    except OSError: return None
    return line

if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] != "--check": print("unknown flag", file=sys.stderr); sys.exit(2)
    import os; chk = "--check" in sys.argv
    print(tick(state_file=os.devnull if chk else None)); print(hourly(log_file=os.devnull if chk else None)); sys.exit(0)
