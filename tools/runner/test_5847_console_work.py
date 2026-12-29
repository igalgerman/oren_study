"""The fast pass only builds console payloads when they can be published."""
import os
import tempfile
from pathlib import Path
from unittest.mock import patch

runs = Path(tempfile.mkdtemp(prefix="console-work-"))
os.environ["RUNNER_RUNS"] = str(runs)
os.environ["OREN_TEST"] = "1"
os.environ.update(OREN_HOME=str(runs),
                  PRIVATE_NAMES_FILE=str(runs / "names"), PRIVATE_NAMES="SyntheticFixture")

import console_now as CN
import factory_journal as J
import journal_view as JV

NOW = 1_800_000_000
CONF = {"url": "https://console.test", "push_key": "test", "read_key": "test"}
calls = []

def http(method, url, key, body=None):
    calls.append((method, url, body))
    return 200, {}

def journal_tick(now):
    assert JV.tick(now=now, c=CONF, http=http, runs=runs, model=None) is False

def snapshots():
    return [body for _, _, body in calls if body and body.get("project") == "journal"]

journal_tick(NOW)
J.append(source="runner", event="work_started", runs=runs, ts=NOW + 1, now=NOW + 1)
with patch.object(Path, "read_bytes", autospec=True, side_effect=Path.read_bytes) as reads:
    journal_tick(NOW + 60)
    # The diary reads from its cursor. Any further history reads are wasted
    # because the snapshot cannot publish during its existing five-minute gap.
    assert sum(p[0][0] == J.store_path(runs) for p in reads.call_args_list) == 1
assert len(snapshots()) == 1
assert any(url.endswith("/events") and body.get("events") for _, url, body in calls)
journal_tick(NOW + 300)
assert [s["state"]["store"]["n"] for s in snapshots()] == [0, 1]

board_reads = []

def board(now):
    board_reads.append(now)
    return {}

def now_tick(now):
    assert CN.tick(now=now, c=CONF, http=http, model_fn=lambda: {}, board_fn=board,
                   repo="test/repo", gov_fn=lambda: "", on_messages=lambda *_: None) is False

now_tick(NOW)
# A failed or delayed command pull can be due while the status push is gated.
state = CN._load()
state["pulled"] = NOW - 40
CN._save(state)
now_tick(NOW + 20)
assert [url for method, url, _ in calls if method == "GET"] == [
    "https://console.test/api/console/cmds?queued=1&msgs=1",
    "https://console.test/api/console/cmds?queued=1&msgs=1",
]
assert board_reads == [NOW], board_reads
now_tick(NOW + 60)
assert board_reads == [NOW, NOW + 60]
print("ok #5847 console work follows existing publish cadence")
