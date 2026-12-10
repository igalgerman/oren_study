#!/usr/bin/env python3
"""#3151 game health canary: ONE automated session a day from a fixed test device, so the P1 check (tools/game_health_presence.py, #3123) always has a probes-arriving signal:
red + canary arrived = no play; red + no canary = logging broken. Synthetic data only (a fixed session, no play, no name).
  python3 tools/runner/game_canary.py     the test device's cookie value is read from the private folder file canary_cookie (owner to-do card canary-cookie; never printed)
Sends at most once per Israel-independent local day (done day kept in HOME/game_health/game_canary_day.json). Prints ONE line. Exit 0 = sent or already done, 1 = not sent."""
import json, os, re, secrets, sys, time, urllib.request
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
SITE = os.environ.get("OREN_SITE", "https://oren-game.pages.dev").rstrip("/")
COOKIE_SHAPE = re.compile(r"__Host-fam=v1\.[a-f0-9]{32}\.[a-f0-9]{64}")   # the one shape of the cookie (the owner script tools/owner_scripts/3390_canary_cookie.py saves only this)
FAM = "c" * 32   # the fixed test device's family id (not the kid's)

def day_of(s): return time.strftime("%Y-%m-%d", time.localtime(s))

def batch(now_ms):
    sid = "canary" + secrets.token_hex(3)
    # auto:1 on the session start flags the whole session automated (playlog.automated); bot:1 keeps it flagged even if the start is lost (#1604)
    ev = [{"sid": sid, "i": 1, "t": now_ms, "k": "ss", "auto": 1, "bot": 1, "os": "Linux", "dpr": 1, "scw": 1280, "sch": 720},
          {"sid": sid, "i": 2, "t": now_ms + 1000, "k": "scr", "s": "sHome", "bot": 1}]
    return {"fam": FAM, "sid": sid, "tz": 0, "ev": ev}

MAX_TRIES = 3   # failed sends per day, then it waits for tomorrow

def read_cookie(home):
    """The test device's cookie value (__Host-fam=v1.<dev>.<sig>) from HOME/canary_cookie (private folder, like cf_read.token); '' when missing or malformed. Never printed."""
    try: v = (Path(home) / "canary_cookie").read_text(encoding="utf-8").strip()
    except OSError: return ""
    return v if COOKIE_SHAPE.fullmatch(v) else ""

def run(home=None, cookie=None, opener=urllib.request.urlopen, now=None, out=print):
    """-> 0 sent or nothing to do today, 1 send failed, 3 no cookie (the first time today; later ticks the same day return 0 quietly)."""
    import playlog
    home = Path(home or playlog.HOME)
    gh = home / "game_health"
    now = time.time() if now is None else now
    today = day_of(now)
    cookie = read_cookie(home) if cookie is None else cookie
    mark = gh / "game_canary_day.json"
    try: st = json.loads(mark.read_text(encoding="utf-8"))
    except (OSError, ValueError): st = {}
    st = st if isinstance(st, dict) else {}
    if st.get("day") != today: st = {"day": today, "tries": 0}
    def save():
        gh.mkdir(parents=True, exist_ok=True)
        mark.write_text(json.dumps(st), encoding="utf-8", newline="\n")
    if st.get("sent"): out("canary: already sent today"); return 0
    if not cookie:
        if st.get("nocookie"): return 0
        st["nocookie"] = 1; save(); out("canary: no test-device cookie"); return 3
    if st.get("tries", 0) >= MAX_TRIES: return 0
    req = urllib.request.Request(SITE + "/api/log", method="POST", data=json.dumps(batch(int(now * 1000))).encode(),
                                 headers={"content-type": "application/json", "Cookie": cookie, "user-agent": "factory-canary"})
    try:
        with opener(req, timeout=20) as r: ok = 200 <= r.status < 300
    except Exception: ok = False
    st["tries"] = st.get("tries", 0) + 1
    if ok: st["sent"] = 1
    save()
    out("canary: sent" if ok else "canary: send failed"); return 0 if ok else 1

if __name__ == "__main__":
    if sys.argv[1:]: print("usage: game_canary.py (no arguments)"); sys.exit(2)
    sys.exit(run())
