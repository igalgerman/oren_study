"""#1092: Israel time from the system clock, without a tz database (Git Bash / Windows have none)."""
import ast, os, subprocess, sys, time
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

# #5688: off Windows the factory's processes read the machine clock as Israel time, set in one place
HERE = os.path.dirname(os.path.abspath(__file__))
if os.name != "nt":
    probe = f"""import sys, time, subprocess
sys.path.insert(0, {HERE!r}); import israel_time as I
I.use_il_clock()
for t in ({ts(2026, 12, 24, 14, 49)}, {ts(2026, 7, 1, 12, 0)}):
    assert time.strftime("%Y-%m-%d %H:%M", time.localtime(t)) == I.fmt(t), time.strftime("%H:%M", time.localtime(t))
print(subprocess.check_output([sys.executable, "-c", "import time; print(time.strftime('%H:%M', time.localtime({ts(2026, 12, 24, 14, 49)})))"], text=True, encoding="utf-8").strip())
"""
    p = subprocess.run([sys.executable, "-c", probe], capture_output=True, text=True, encoding="utf-8", env=dict(os.environ, TZ="UTC"))
    assert p.returncode == 0 and p.stdout.strip() == "16:49", (p.stdout, p.stderr)      # a child process inherits it

# Windows: nothing changes
old = os.name, os.environ.get("TZ")
try:
    os.name = "nt"; os.environ["TZ"] = "UTC"
    I.use_il_clock()
    assert os.environ["TZ"] == "UTC"
finally:
    os.name = old[0]
    if old[1] is None: os.environ.pop("TZ", None)
    else: os.environ["TZ"] = old[1]

# the unit text
import linux_units
assert '\nEnvironment="TZ=Asia/Jerusalem"\n' in linux_units.service_text("x", "/usr/bin/python3", "x.py", "/usr/bin")

# the entry points: the first thing their `__main__` does (the lanes poller is runner.py)
for name in ("runner", "watchdog", "eta", "recover", "beatcheck"):
    with open(os.path.join(HERE, name + ".py"), encoding="utf-8") as f: tree = ast.parse(f.read())
    guards = [n for n in tree.body if isinstance(n, ast.If) and ast.unparse(n.test) == "__name__ == '__main__'"]
    assert guards and ast.unparse(guards[-1].body[0]).endswith("use_il_clock()"), name
print("ok israel clock at entry points")
