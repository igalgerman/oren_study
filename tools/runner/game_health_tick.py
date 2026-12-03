#!/usr/bin/env python3
"""#1069 game health (G3, G6): the watchdog step `game_health_tick`. ZERO tokens. It READS play data, so it may never write GitHub (STRICT in tools/test_no_playdata_to_github.py, #786).

Every 5 minutes (own watchdog step, so a failing tick never skips the others, #445): fetch the last 36 hours of events with the read key
(playlog.fetch_all), run the engine (tools/game_health.py: finished sessions -> rows, checks, private files), PUT the weekly page json to the Worker
at most once an hour (parent key; `?week=` once on Sunday from 20:00 Israel), and write HOME/game_health/game_health.beat at the END of a successful tick.
A failed fetch writes no beat, so a silent job shows as a stale beat (the 15-minute dead-man rule of #1068 H5 reads it).
It files NOTHING: filing the conclusions is tools/game_health_file.py (the red ladder and the caps are build issue G11).
Usage: python3 tools/runner/game_health_tick.py [--force]"""
import json, os, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(ROOT / "tools"))
import game_health as GH, game_health_sessions as GS, game_health_trials as TR, playlog, israel_time

STEP_S, PUT_S, WINDOW_MS = 300, 3600, 36 * 3600 * 1000
UNIVERSE = ROOT / "oren2" / "ci" / "universe.json"   # game-tree-optional: without the game tree there is no universe and the coverage checks are grey

def load_universe():
    try: return json.loads(UNIVERSE.read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}

def weekly_due(now_s, last_week):
    """Sunday from 20:00 Israel, once per ISO week -> the week string, else None."""
    il = israel_time.now_il(now_s)
    wk = il.strftime("%G-W%V")
    return wk if il.weekday() == 6 and il.hour >= 20 and last_week != wk else None

def tick(now=None, force=False, home=None, get=None, put=None, uni=None):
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
        get = playlog.http_get(key)
    meta["last"] = now; GH.jsave(d / "tick.json", meta)   # the 5-minute gate holds also when the fetch fails: a failing fetch is retried at most every 5 minutes
    try:
        ms = int(now * 1000)
        ev = playlog.fetch_all(get, ms - WINDOW_MS, ms)
        res = GH.analyze(ev, uni if uni is not None else load_universe(), home=home, now=ms)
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

if __name__ == "__main__":
    r = tick(force="--force" in sys.argv[1:]); print(r); sys.exit(0 if r.get("ok") or r.get("skipped") else 1)
