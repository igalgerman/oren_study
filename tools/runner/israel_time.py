"""Israel time from the system clock (#1092): `python tools/runner/israel_time.py` prints `YYYY-MM-DD HH:MM`.
Every role uses this when it writes a time into a handoff or a reply. Never `TZ=Asia/Jerusalem date` (Git Bash has no tz database and
silently prints UTC) and never UTC-to-Israel math by hand. Fixed rule, no tz database needed: UTC+2, UTC+3 from the Friday before the
last Sunday of March 02:00 local to the last Sunday of October 02:00 local."""
import os, sys, time
from datetime import datetime, timedelta, timezone

ZONE = "Asia/Jerusalem"

def use_il_clock():
    """#5688: off Windows this process and every child read the machine clock (time.localtime, datetime.now, date.today) as Israel time.
    Called first in the `__main__` of the factory's processes (needs the tz database, which Linux has). Windows stays on the PC's own clock."""
    if os.name == "nt": return
    os.environ["TZ"] = ZONE
    time.tzset()

def _last_sunday(year, month):
    d = datetime(year, month + 1, 1) - timedelta(days=1) if month < 12 else datetime(year, 12, 31)
    return d - timedelta(days=(d.weekday() + 1) % 7)

def offset_hours(now=None):
    """2 or 3 (hours ahead of UTC) at unix time `now`."""
    u = datetime.fromtimestamp(time.time() if now is None else now, timezone.utc).replace(tzinfo=None)
    start = datetime.combine((_last_sunday(u.year, 3) - timedelta(days=2)).date(), datetime.min.time())   # Fri 02:00 local (+2) = 00:00 UTC
    end = datetime.combine(_last_sunday(u.year, 10).date(), datetime.min.time()) + timedelta(hours=2 - 3)   # 02:00 local (+3)
    return 3 if start <= u < end else 2

def now_il(now=None):
    now = time.time() if now is None else now
    return datetime.fromtimestamp(now, timezone.utc).replace(tzinfo=None) + timedelta(hours=offset_hours(now))

def day(now=None): return now_il(now).strftime("%Y-%m-%d")

def fmt(now=None): return now_il(now).strftime("%Y-%m-%d %H:%M")

if __name__ == "__main__":
    print(f"+{offset_hours():02d}00" if "--offset" in sys.argv else fmt())
