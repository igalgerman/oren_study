"""#1092: Israel time from the system clock, without a tz database (Git Bash / Windows have none)."""
import os, subprocess, sys, time
os.environ["OREN_TEST"] = "1"
from datetime import datetime, timezone, timedelta
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import israel_time as I

def ts(*a): return datetime(*a, tzinfo=timezone.utc).timestamp()

# fixed rule: winter UTC+2, summer UTC+3 (Friday before last Sunday of March 02:00 -> last Sunday of October 02:00)
assert I.offset_hours(ts(2026, 11, 28, 18, 46)) == 2
assert I.fmt(ts(2026, 11, 28, 18, 46)) == "2026-11-28 20:46"          # the owner's case: UTC 18:46 = Israel 20:46
assert I.offset_hours(ts(2026, 7, 1, 12, 0)) == 3
assert I.offset_hours(ts(2026, 3, 26, 23, 59)) == 2                    # before the Friday 27 Mar 02:00 jump
assert I.offset_hours(ts(2026, 3, 27, 0, 1)) == 3
assert I.offset_hours(ts(2026, 10, 24, 22, 59)) == 3                   # DST ends Sun 25 Oct 02:00 local = 23:00 UTC Sat
assert I.offset_hours(ts(2026, 10, 24, 23, 1)) == 2

# the fixed rule agrees with the real tz database where there is one
try:
    from zoneinfo import ZoneInfo
    z = ZoneInfo("Asia/Jerusalem")
    t = ts(2026, 1, 1)
    while t < ts(2030, 1, 1):
        assert datetime.fromtimestamp(t, z).strftime("%Y-%m-%d %H:%M") == I.fmt(t), t
        t += 3600 * 5 + 17 * 60
except Exception as e:
    if not isinstance(e, (ImportError, KeyError)) and "ZoneInfo" not in type(e).__name__: raise

# the CLI matches the PC clock within 2 minutes, even with a broken TZ variable (Git Bash silently means UTC)
env = dict(os.environ, TZ="Asia/Jerusalem")
out = subprocess.run([sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), "israel_time.py")], capture_output=True, text=True, env=env).stdout.strip()
got = datetime.strptime(out, "%Y-%m-%d %H:%M").replace(tzinfo=timezone(timedelta(hours=I.offset_hours(time.time()))))
assert abs(got.timestamp() - time.time()) < 120, (out, time.time())
print("ok israel_time")
