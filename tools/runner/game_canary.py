#!/usr/bin/env python3
"""#3151 game health canary: ONE automated session a day from a fixed test device, so the P1 check (tools/game_health_presence.py, #3123) always has a probes-arriving signal:
red + canary arrived = no play; red + no canary = logging broken. Synthetic data only (a fixed session, no play, no name).
  python3 tools/runner/game_canary.py     the test device's cookie value (__Host-fam=v1.<dev>.<sig>) comes from the environment CANARY_FAM_COOKIE only (never printed, never stored)
Sends at most once per Israel-independent local day (done day kept in HOME/game_health/game_canary_day.json). Prints ONE line. Exit 0 = sent or already done, 1 = not sent."""
import json, os, secrets, sys, time, urllib.request
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
SITE = os.environ.get("OREN_SITE", "https://oren-game.pages.dev").rstrip("/")
FAM = "c" * 32   # the fixed test device's family id (not the kid's)

def day_of(s): return time.strftime("%Y-%m-%d", time.localtime(s))

def batch(now_ms):
    sid = "canary" + secrets.token_hex(3)
    # auto:1 on the session start flags the whole session automated (playlog.automated); bot:1 keeps it flagged even if the start is lost (#1604)
    ev = [{"sid": sid, "i": 1, "t": now_ms, "k": "ss", "auto": 1, "bot": 1, "os": "Linux", "dpr": 1, "scw": 1280, "sch": 720},
          {"sid": sid, "i": 2, "t": now_ms + 1000, "k": "scr", "s": "sHome", "bot": 1}]
    return {"fam": FAM, "sid": sid, "tz": 0, "ev": ev}

def run(home=None, cookie=None, opener=urllib.request.urlopen, now=None, out=print):
    import playlog
    home = Path(home or playlog.HOME) / "game_health"
    now = time.time() if now is None else now
    cookie = os.environ.get("CANARY_FAM_COOKIE", "").strip() if cookie is None else cookie
    mark = home / "game_canary_day.json"
    try: done = json.loads(mark.read_text(encoding="utf-8")).get("day")
    except (OSError, ValueError, AttributeError): done = None
    if done == day_of(now): out("canary: already sent today"); return 0
    if not cookie: out("canary: CANARY_FAM_COOKIE is not set in the environment"); return 1
    req = urllib.request.Request(SITE + "/api/log", method="POST", data=json.dumps(batch(int(now * 1000))).encode(),
                                 headers={"content-type": "application/json", "Cookie": cookie, "user-agent": "factory-canary"})
    try:
        with opener(req, timeout=20) as r: ok = 200 <= r.status < 300
    except Exception: ok = False
    if not ok: out("canary: send failed"); return 1
    home.mkdir(parents=True, exist_ok=True)
    mark.write_text(json.dumps({"day": day_of(now)}), encoding="utf-8", newline="\n")
    out("canary: sent"); return 0

if __name__ == "__main__":
    if sys.argv[1:]: print("usage: game_canary.py (no arguments)"); sys.exit(2)
    sys.exit(run())
