"""Watchdog alarm thresholds, deduplication and recovery with a fake site and clock."""
import os
import tempfile
from pathlib import Path
from unittest.mock import patch

os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
os.environ["OREN_TEST"] = "1"
import voice_health as V

day = 86400
now = 20 * day
path = Path(tempfile.mkdtemp(prefix="voice-health-")) / "voice_health.json"
calls = []
report = dict(missing=2, unchecked=1, bad=3, waiting=1,
              uncheckedSince=now - 3 * day, waitingSince=now - 7 * day)


def tick(at, read=lambda: report):
    V.tick(path, lambda *args, **kwargs: calls.append(args), now=at, fetch=read)


tick(now)
assert not calls
tick(now + V.POLL_S, lambda: None)
assert not calls
tick(now + 2 * V.POLL_S)
assert [(rule, subject) for rule, subject, _ in calls] == [
    ("VOICE-HEALTH", "unchecked"), ("VOICE-HEALTH", "waiting"),
]
tick(now + 3 * V.POLL_S)
assert len(calls) == 2
report.update(waiting=0, waitingSince=0, unchecked=0, uncheckedSince=0)
tick(now + 4 * V.POLL_S)
assert V.latest(path, now + 4 * V.POLL_S)["bad"] == 3
report.update(waiting=1, waitingSince=now - 7 * day)
tick(now + 5 * V.POLL_S)
assert len(calls) == 3 and calls[-1][1] == "waiting"

# Cloudflare answers the default urllib User-Agent with 403.
with patch.object(V.urllib.request, "urlopen", side_effect=OSError) as opened:
    assert V.fetch_report() is None
assert opened.call_args[0][0].get_header("User-agent") == V.UA

# The night report uses the checker result even if the earlier pregen status said zero.
import dashboard
import nightly

with patch.object(dashboard, "ci_voice", return_value={"text": "voice 2026-12-27: made 8 · missing 2 · bad 0"}), \
        patch.object(V, "latest", return_value={"bad": 3}):
    assert nightly.voice_line() == "Voice recordings: voice 2026-12-27: made 8 · missing 2 · bad 3"
