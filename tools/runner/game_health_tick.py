#!/usr/bin/env python3
"""#1069 game health (G3, G6): the watchdog step `game_health_tick`. ZERO tokens. It READS play data, so it may never write GitHub (STRICT in tools/test_no_playdata_to_github.py, #786).

Every hour (STEP_S, #2623; own watchdog step, so a failing tick never skips the others, #445): fetch the last 24 hours (WINDOW_MS) of events with the read key
(playlog.fetch_new: only the rows new since the last tick, #4886; the 24 h window is kept privately), run the engine (tools/game_health.py: finished sessions -> rows, checks, private files), PUT the weekly page json to the Worker
at most once an hour (parent key; `?week=` once on Sunday from 20:00 Israel), and write HOME/game_health/game_health.beat at the END of a successful tick.
A failed fetch writes no beat, so a silent job shows as a stale beat (the 15-minute dead-man rule of #1068 H5 reads it).
It files NOTHING (it only sends the orchestrator the fixed 'real play is back' note once per episode, #3390): the red ladder and the neutral issues are tools/runner/game_health_act.py (G11), which the watchdog step runs after this tick and which sees ids only.
Usage: python3 tools/runner/game_health_tick.py [--force]"""
import json, os, re, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(ROOT / "tools"))
import game_health as GH, game_health_sessions as GS, game_health_trials as TR, game_health_presence as GP, job_reason, playlog, israel_time

STEP_S, PUT_S, WINDOW_MS = 3600, 3600, 24 * 3600 * 1000   # #2623: hourly (was 5 min) and 24 h window (was 36 h): the production D1 rows_read quota was at 91 pct
FUTURE_MS = 3600 * 1000   # #4870: a device clock running fast stamps events ahead of now; the read that moves `top` past their row must include them (it is never read again)
UNIVERSE = ROOT / "oren2" / "ci" / "universe.json"   # game-tree-optional: without the game tree there is no universe and the coverage checks are grey

def load_universe():
    try: return json.loads(UNIVERSE.read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}

RUNS = Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")
SCREEN_ID = re.compile(r"[A-Za-z][A-Za-z0-9]{0,39}")   # a screen id of oren2/ci/universe.json (sKing); the same shape as deploy_ci.screens_result   # game-tree-ok (#1378): a comment, reads nothing

def read_site(runs=None):
    """What #1068 already measured (G7): the timing of its last 12 probes (state.json track.site_hist) and its metrics (G1 / G2 / G3 -> S1 / S2 / N2). Read only: no probe here."""
    try: st = json.loads((Path(runs or RUNS) / "health" / "state.json").read_text(encoding="utf-8"))
    except (OSError, ValueError): st = {}
    st = st if isinstance(st, dict) else {}
    return {"probes": (st.get("track") or {}).get("site_hist") or [], "metrics": st.get("metrics") or {}}

def read_s5(runs=None):
    """The newest `game-screens` commit status of the game (posted by the every-screen walk, G8): description `PASS` or `FAIL id,id` -> the failed ids, [] for a pass,
    None when there is none or it is unreadable (grey, never a guess). Only ids are accepted."""
    try: cache = json.loads((Path(runs or RUNS) / "gh_cache.json").read_text(encoding="utf-8"))
    except (OSError, ValueError): return None
    for commits in ((cache or {}).get("deploys") or {}).values():
        for x in commits or []:
            d = ((x.get("ctx") or {}).get("game-screens") or {}).get("description")
            if d is None: continue
            d = d.strip()
            if d == "PASS": return []
            m = re.fullmatch(r"FAIL ([^ ]+)", d)
            ids = m[1].split(",") if m else []
            return sorted(set(ids)) if ids and all(SCREEN_ID.fullmatch(i) for i in ids) else None
    return None

def weekly_due(now_s, last_week):
    """Sunday from 20:00 Israel, once per ISO week -> the week string, else None."""
    il = israel_time.now_il(now_s)
    wk = il.strftime("%G-W%V")
    return wk if il.weekday() == 6 and il.hour >= 20 and last_week != wk else None

def tell_orchestrator(text):
    """#3390: the ONE 'real play is back' note (a fixed sentence, no play data) to the orchestrator; True when delivered. Never raises (tests pass `tell=`)."""
    try:
        import runner as R
        return R.hc("send", "orchestrator", text, timeout=30)[0] == 0
    except Exception: return False

def window_events(d, get, ms):
    """#4886 the last 24 h of events, reading from the site only the rows that arrived since the last tick (the whole window every hour was ~700 D1 queries a day).
    The window is kept in the private game_health folder (ev_cache.json, next to sessions.jsonl); an older worker without since/top = the whole window, no copy kept."""
    c = GH.jload(d / "ev_cache.json", {})
    since = c.get("top") if isinstance(c, dict) and isinstance(c.get("top"), int) else 0
    new, top = playlog.fetch_new(get, ms - WINDOW_MS, ms + FUTURE_MS, since)
    if top is None:
        ev = new; c = {}
    else:
        tm = lambda e: e.get("t") or e.get("at") or 0
        ev = [e for e in ((c.get("ev") or []) if since else []) if tm(e) >= ms - WINDOW_MS] + new
        c = {"top": top, "ev": ev}
    (d / "ev_cache.json").write_text(json.dumps(c, ensure_ascii=False, separators=(",", ":")), encoding="utf-8", newline="\n")   # compact: up to a day of events
    return ev

def tick(now=None, force=False, home=None, get=None, put=None, uni=None, site=None, s5=..., tell=None, alarm=None):
    """-> {ok, skipped?, new_sessions?, error?}. Never raises (a failing step must not stop the watchdog)."""
    now = time.time() if now is None else now
    home = home or GH.HOME
    d = GS.folder(home)
    meta = GH.jload(d / "tick.json", {})
    if not force and now - meta.get("last", 0) < STEP_S: return {"ok": False, "skipped": "gate"}
    if get is None:
        if os.environ.get("OREN_TEST"): return {"ok": False, "skipped": "test"}   # watchdog tests never make a real fetch
        key = playlog.read_token()
        kf = Path(home) / "diag.key"
        if not key and kf.is_file(): key = kf.read_text(encoding="utf-8").strip()
        if not key: return {"ok": False, "skipped": "no key"}   # no read key on this machine: nothing to fetch, nothing to log
        get = playlog.http_get(key, "health-tick")
    meta["last"] = now; GH.jsave(d / "tick.json", meta)   # the hourly gate (#2623) holds also when the fetch fails: a failing fetch is retried at most once an hour
    try:
        ms = int(now * 1000)
        ev = window_events(d, get, ms)
        pr = GP.update(home, ev, ms, tell=tell or tell_orchestrator)   # #3123 P1: days since a real (non-automated) session, red at 2; dates only. #3390: ONE note per episode when real play is back
        if pr.get("note_failed"):   # #3390: the note was not delivered after NOTE_TRIES ticks: ONE alarm (text fixed, no play data); the orchestrator then runs the play review by hand
            try:
                if alarm is None: import alerts; alarm = lambda rule, subject, text, **kw: alerts.raise_alarm(rule, subject, text)
                alarm("HEALTH", "game:seen-in-play-note", "real play is back but the note to the orchestrator was not delivered; run the play review with the seen-in-play list")
            except Exception as e: print("game health: note alarm failed:", type(e).__name__, file=sys.stderr)
        res = GH.analyze(ev, uni if uni is not None else load_universe(), home=home, now=ms, s5_failed=read_s5() if s5 is ... else s5, site=read_site() if site is None else site, extra=[GH.R("P1", pr["c"], note=pr["verdict"])])
        try: TR.run(home, TR.load(), TR.today_il(now))   # #1082 a trial whose window is over is concluded once (private numbers, ids-only conclusion)
        except Exception as e: print("game health: trials skipped:", type(e).__name__, file=sys.stderr)   # a bad registry never stops the page upload
        put = put or (lambda page, week=None: GH.put_page(page, week=week, home=home))
        if now - meta.get("put", 0) >= PUT_S and put(res["page"]) == 200: meta["put"] = now
        wk = weekly_due(now, meta.get("week"))
        if wk and put(res["page"], week=wk) == 200: meta["week"] = wk
        GH.jsave(d / "tick.json", meta)
        (d / "game_health.beat").write_text(str(int(now)), encoding="utf-8")   # LAST: only a whole successful tick beats
        return {"ok": True, "new_sessions": res["new_sessions"], "reds": len(res["alarms"])}
    except Exception as e:   # the reason is the exception TYPE only: a message could hold a URL or a value
        return {"ok": False, "error": type(e).__name__}

def main(argv):
    r = tick(force="--force" in argv); print(r)
    if r.get("ok") or r.get("skipped"): return 0
    job_reason.say(f"error type {r.get('error')}"); return 1   # #6441: data_jobs.py names it in the journal

if __name__ == "__main__": sys.exit(main(sys.argv[1:]))
