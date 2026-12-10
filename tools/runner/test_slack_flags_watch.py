"""#3368 flag-repeat alarm and size cap of slack_flags.log. Fake log, no Slack, CI only (#2802). Run: python3 tools/runner/test_slack_flags_watch.py"""
import os, sys, tempfile
os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import slack_flags_watch as F

NOW = 2_000_000_000
d = Path(tempfile.mkdtemp()); log = d / "slack_flags.log"
def put(rows): log.write_text("".join(f"{t} dropped {w}\n" for t, w in rows), encoding="utf-8")

# alarm: 31 in the hour fires once, with the word and the count; 30 does not; non-:failed never does
put([(NOW - 60, "ask_registry:failed")] * 31 + [(NOW - 60, "out:dot-exec-failed")] * 30 + [(NOW - 60, "in:send-failed")] * 99 + [(NOW - 7200, "old:failed")] * 99)
st, msgs = {}, []
assert F.alarms(log, NOW, st, msgs.append) == ["ask_registry:failed"], "only the :failed word over 30 in the last hour"
assert len(msgs) == 1 and "ask_registry:failed" in msgs[0] and "31" in msgs[0], msgs
assert F.alarms(log, NOW + 600, st, msgs.append) == [] and len(msgs) == 1, "no repeat inside 6 h"
put([(NOW + 6 * 3600, "ask_registry:failed")] * 31)
assert F.alarms(log, NOW + 6 * 3600, st, msgs.append) == ["ask_registry:failed"] and len(msgs) == 2, "repeats after 6 h"
assert F.alarms(d / "none.log", NOW, {}, msgs.append) == [], "no log, no alarm"

# rotation: under the cap nothing happens; over it, old lines move to .1, the last 24 h stay live, none lost
put([(NOW - 100, "a:failed")]); assert F.rotate(log, NOW) is False
rows = [(NOW - 3 * 86400, "old")] * 50 + [(NOW - 3600, "recent")] * 50 + [(NOW - 5, "newest")]
put(rows)
assert F.rotate(log, NOW, max_bytes=100) is True
live, old = log.read_text().splitlines(), Path(str(log) + ".1").read_text().splitlines()
assert len(live) == 51 and all(l.split()[2] in ("recent", "newest") for l in live), "last 24 h stay live"
assert len(old) == 50 and len(live) + len(old) == len(rows), "nothing lost"
put([(NOW - 3 * 86400, "older")] * 5); F.rotate(log, NOW, max_bytes=10)
assert Path(str(log) + ".1").read_text().count("older") == 5 and "old " not in Path(str(log) + ".1").read_text(), "one old copy only"
print("test_slack_flags_watch: OK")
