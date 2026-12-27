"""Regression tests for the terminal sweep and deferred watchdog alarms."""
import importlib
import os
import sys
import tempfile
import threading
import time
from unittest.mock import patch

os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-5693-")
os.environ["OREN_TEST"] = "1"
sys.argv.append("--dry-run")

import alerts as A
import watchdog as W


def test_sweep():
    now = 1_800_000_000
    rows = [
        {"name": name, "address": f"t{i}", "state": state,
         "finished_ms": (now - age * 60) * 1000}
        for i, (name, state, age) in enumerate([
            ("approver-1", "finished", 60), ("cloud-start-2", "exited", 61),
            ("desk-3", "dead", 61), ("redo-4", "failed", 61),
            (None, "finished", 61), ("orchestrator", "finished", 61),
            ("desk-live", "live", 61), ("desk-recent", "finished", 30),
            ("desk-idle", "idle", 61), ("run-5", "finished", 5),
            ("run-6", "finished", 4),
        ])
    ]
    removed = []

    def hc(*argv, **kwargs):
        removed.append(argv)
        return 0, ""

    with patch.object(W.R, "gh", side_effect=AssertionError("sweep must work offline")):
        assert W.sweep_tick(rows, now=now, seen={}, hc=hc, say=lambda _: None) == 6
    assert removed == [("rm", f"t{i}") for i in (0, 1, 2, 3, 4, 9)], removed


def test_abandon_reload():
    sent = []
    A.mark_refreshing("orchestrator", W.R.RUNS, time.time())
    with patch.object(W, "_beat_write"), patch.object(A, "state_of", return_value="live"):
        for _ in range(3):
            release = threading.Event()
            W.step("batch_test", release.wait, limit=0.01)
            thread, _ = W._abandoned["batch_test"]
            release.set()
            thread.join(1)
            assert not thread.is_alive()
        with patch.object(W, "_send_orch", side_effect=AssertionError("refreshing")):
            W.alarm_digest_flush()

    importlib.reload(W)
    A.clear_refreshing("orchestrator", W.R.RUNS)
    with patch.object(W, "_send_orch", side_effect=lambda text: sent.append(text) or 0), \
         patch.object(A, "state_of", return_value="live"), patch.object(A, "digest_hours", return_value=0):
        W.alarm_digest_flush()
        W.alarm_digest_flush()
    assert len(sent) == 1 and "batch_test" in sent[0] and "3 runs in a row" in sent[0], sent


def test_lock_busy_and_caller_retry():
    sent = []
    busy = threading.Event()
    release = threading.Event()

    def hold():
        with W._alarm_lock:
            busy.set()
            release.wait()

    thread = threading.Thread(target=hold)
    thread.start()
    try:
        assert busy.wait(1)
        with patch.object(W, "ALARM_LOCK_S", 0):
            assert W.alarm("SERVER-DOWN", "test-server", "outage", every=0) is None
            assert W.alarm("SERVER-UP", "test-server", "recovered", every=0) is None
    finally:
        release.set()
        thread.join()

    with patch.object(W, "_send_orch", side_effect=lambda text: sent.append(text) or 0), \
         patch.object(A, "state_of", return_value="live"), patch.object(A, "unchanged_hold_h", return_value=0):
        assert W.alarm("SERVER-UP", "test-server", "recovered", every=0) == "told"
        W.alarm_digest_flush()
        assert W.alarm("SERVER-DOWN", "test-server", "outage", every=0) == "suppressed"
        W.alarm_digest_flush()
    assert len(sent) == 2 and "recovered" in sent[0] and "outage" in sent[1], sent


def test_receipt_allows_new_cause():
    sent = []
    A.mark_refreshing("orchestrator", W.R.RUNS, time.time())
    assert W.alarm("LANES-COUNT", "test-lanes", "Over capacity", every=0) == "deferred"
    A.clear_refreshing("orchestrator", W.R.RUNS)
    with patch.object(W, "_send_orch", side_effect=lambda text: sent.append(text) or 0), \
         patch.object(A, "state_of", return_value="live"):
        W.alarm_digest_flush()
        assert W.alarm("LANES-COUNT", "test-lanes", "Capacity fell", every=0) == "told"
    assert len(sent) == 2, sent


if __name__ == "__main__":
    test_sweep()
    test_abandon_reload()
    test_lock_busy_and_caller_retry()
    test_receipt_allows_new_cause()
    print("test_5693_batch OK")
