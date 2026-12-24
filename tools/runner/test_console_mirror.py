"""#5331 the console sync says why it cannot read the question list: the log line and the alarm name the project and OQ.LAST_WHY; one short GitHub read failure (timeout)
is retried once inside the same pass before the pass counts as failed. Fake console, fake open_list, fake hc. Run: python3 tools/runner/test_console_mirror.py"""
import os, sys, tempfile
TMP = tempfile.mkdtemp(prefix="runs-test-"); os.environ["RUNNER_RUNS"] = TMP; os.environ["OREN_TEST"] = "1"
os.environ["OREN_HOME"] = TMP; os.environ["PRIVATE_NAMES_FILE"] = os.path.join(TMP, "none.txt"); os.environ["PRIVATE_NAMES"] = "Zzkidname"
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import runner as R, console_mirror as CM, owner_q as OQ, qwin as QW, ghcache

NOW = 1_800_000_000
TIMEOUT = "timed out after 60 s: gh api graphql"
logs, told = [], []
CM.conf = lambda: {"url": "https://x.test", "push_key": "p", "read_key": "r"}
CM.http = lambda *a: (200, {"questions": [], "later": []})
CM.log = logs.append
QW._hc = lambda *a, **k: told.append(a)
OQ.console_projects = lambda c: {"alpha": R.REPO}

def reads(*answers):
    """open_list fake: each answer is a LAST_WHY text (a failed read) or a list (a good one); -> the calls made."""
    left, calls = list(answers), []
    def open_list(gh=None):
        calls.append(1); a = left.pop(0)
        if isinstance(a, str): OQ.LAST_WHY = a; return None
        return a
    OQ.open_list = open_list
    return calls

def reset():
    logs.clear(); told.clear()
    if CM.STATE.exists(): CM.STATE.unlink()

# one timeout, then a good read: retried once inside the same pass, which is not failed
reset(); calls = reads(TIMEOUT, [])
assert CM.tick(now=NOW, answers=False) is False and len(calls) == 2, (calls, logs)

# the same inside a watchdog tick: the first timeout marks gh down for the tick, the retry is still really made
reset(); seen = []
def open_list(gh=None):
    seen.append((ghcache._TICK.gh_down, R.OUTAGE["until"]))
    if len(seen) == 1:
        ghcache._TICK.gh_down, R.OUTAGE["until"] = True, NOW * 2
        OQ.LAST_WHY = TIMEOUT; return None
    return []
OQ.open_list = open_list
with R.tick_mode():
    assert CM.tick(now=NOW, answers=False) is False and seen[1] == (False, 0.0), seen

# two timeouts: one retry only, the pass fails, the log names the project and the reason
reset(); calls = reads(TIMEOUT, TIMEOUT)
assert CM.tick(now=NOW, answers=False) is True and len(calls) == 2, (calls, logs)
assert any("alpha" in l and TIMEOUT in l for l in logs), logs

# the retry is bounded: both reads together end inside the console_tick step limit, else the watchdog abandons the step and the alarm send is cancelled
import watchdog as W
reset(); left = []
def open_list(gh=None):
    with ghcache.quick(OQ.LONG_S):                   # as the real open_list: nested quick(), the earlier deadline wins
        left.append(ghcache.quick_left())
    OQ.LAST_WHY = TIMEOUT; return None
OQ.open_list = open_list
CM.tick(now=NOW, answers=False)
assert len(left) == 2 and OQ.LONG_S - 1 < left[0] <= OQ.LONG_S and left[1] <= CM.RETRY_S, left
assert OQ.LONG_S + CM.RETRY_S < W.STEP_LIMITS.get("console_tick", W.STEP_LIMIT_S), (OQ.LONG_S, CM.RETRY_S)
assert ghcache.quick_left() is None

# not a timeout (rate limit; a read skipped because GitHub already failed this tick): no retry
for why in ("GitHub GraphQL limited, retry in 90 s (tick skips the read)", "skipped: gh timed out earlier in this watchdog tick"):
    reset(); calls = reads(why)
    assert CM.tick(now=NOW, answers=False) is True and len(calls) == 1, (why, calls)
    assert any("alpha" in l and why in l for l in logs), logs

# a failure that leaves no reason still names the project, never the reason of an older read
reset(); OQ.LAST_WHY = "old reason"
OQ.open_list = lambda gh=None: None
assert CM.tick(now=NOW, answers=False) is True and any("alpha" in l and "no reason given" in l for l in logs), logs

# the alarm (after 30 min without a good sync) names the project and the reason
reset(); reads([]); CM.tick(now=NOW, answers=False); assert not told
reads("HTTP 502 Bad Gateway"); CM.tick(now=NOW + CM.SYNC_ALARM_S, answers=False)
assert len(told) == 1 and "alpha" in told[0][2] and "HTTP 502 Bad Gateway" in told[0][2], (told, logs)
assert any("ALARM" in l and "alpha" in l and "HTTP 502" in l for l in logs), logs
print("ok")
