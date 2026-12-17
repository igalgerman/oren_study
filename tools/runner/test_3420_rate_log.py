"""#3420: the GitHub call log keeps its 14 days; a fake "now" or a test never trims or touches the live log.
Run: python3 tools/runner/test_3420_rate_log.py"""
import os, re, sys, tempfile, time
os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-3420-")
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import budget as B, budget_watch as BW

real = time.time(); D = 86400
calls = lambda t: [(t - 10, "app", "watchdog:api", "")]

# 1. a 13-day-old real line stays; a line older than 14 days of real time goes
B.LOG.write_text(f"{real - 13 * D:.0f} normal 90% old13\n{real - 15 * D:.0f} normal 90% old15\n")
assert B.log_line(calls(real), now=real)
txt = B.LOG.read_text()
assert "old13" in txt and "old15" not in txt, txt

# 2. a call with a FUTURE fake now removes no real line (this cut the live log on 10 Dec)
B.LOG.write_text("".join(f"{real - i * 3600:.0f} normal 90% real{i}\n" for i in range(1, 13 * 24, 6)))
n = len(B.LOG.read_text().splitlines())
assert B.log_line(calls(real + 400 * D), now=real + 400 * D)
assert len(B.LOG.read_text().splitlines()) == n + 1, "a fake future now dropped real lines"

# 3. a line with an odd shape is kept, not dropped
B.LOG.write_text(f"odd line\n{real - D:.0f} normal 90% ok\n")
B.log_line(calls(real), now=real)
assert "odd line" in B.LOG.read_text()

# 4. under a test the LIVE log is never written (RUNNER_RUNS unset -> .runs of the repo)
live = HERE / ".runs" / "gh_rate.log"; before = live.read_bytes() if live.exists() else None
live_log, B.LOG = B.LOG, live
try: assert B.log_line(calls(real), now=real) is None, "wrote the live log under a test"
finally: B.LOG = live_log
assert (live.read_bytes() if live.exists() else None) == before

# 5. every test file that names the rate log or budget.LOG sets RUNNER_RUNS to a temp folder
bad = []
for f in sorted(HERE.glob("test_*.py")):
    src = f.read_text(encoding="utf-8", errors="replace")
    if f.name == Path(__file__).name: continue
    if re.search(r"\bB2?\.LOG\b|budget\.LOG|gh_rate\.log|import ghcache|import budget\b|^import pr_rest|^import budget_watch", src, re.M) and "RUNNER_RUNS" not in src:
        bad.append(f.name)
assert not bad, f"tests that reach budget without RUNNER_RUNS: {bad}"

# 6. 72 h of sample lines give a real number for the week line and the check
now = real; lines = [f"{now - 72 * 3600 + i * 300:.0f} normal 90% pool=core app=4000/5000 readers: a=3 b=2" for i in range(0, 72 * 12)]
c, s, m = BW.week_stats({}, lines, now)
assert c > 0 and "calls per day" in BW.week_line({}, lines, now), (c, s, m)
assert c == 1440 and BW.week_line({}, lines, now) == "GitHub week: calls per day 1440, stalls 0, minutes lost 0", c
print("ok #3420 rate log keeps its 14 days")
