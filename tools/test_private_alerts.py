#!/usr/bin/env python3
# CI test (#3208): private notices for (a) two inactive days with healthy probe, (b) failed/incomplete telemetry; dedup + recovery; synthetic fixture, in-memory test inbox only.
# Run: python3 tools/test_private_alerts.py
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools")); sys.path.insert(0, str(ROOT / "tools" / "runner"))
import private_alerts as PA

OK = {"c": "g", "verdict": "ok"}
NO_PLAY = {"c": "r", "verdict": "no_play"}
BROKEN = {"c": "r", "verdict": "logging_broken"}

class Inbox:
    def __init__(self): self.mail = []
    def __call__(self, kind, text): self.mail.append((kind, text))

def test_two_distinct_notices(tmp_path=None):
    import tempfile; st = Path(tempfile.mkdtemp()) / "s.json"; box = Inbox()
    PA.run(NO_PLAY, True, st, box)
    PA.run(BROKEN, True, st, box)
    kinds = [k for k, _ in box.mail]
    assert kinds == ["inactive", "telemetry"]   # no false "play is back" when logging breaks
    assert box.mail[0][1] != [t for k, t in box.mail if k == "telemetry"][0]

def test_incomplete_telemetry_flag_alerts():
    import tempfile; st = Path(tempfile.mkdtemp()) / "s.json"; box = Inbox()
    PA.run(OK, False, st, box)
    assert [k for k, _ in box.mail] == ["telemetry"]

def test_dedup_then_recovery_then_realert():
    import tempfile; st = Path(tempfile.mkdtemp()) / "s.json"; box = Inbox()
    for _ in range(3): PA.run(NO_PLAY, True, st, box)
    assert [k for k, _ in box.mail] == ["inactive"]            # one notice while it lasts
    PA.run(OK, True, st, box)
    assert [k for k, _ in box.mail] == ["inactive", "inactive_recovered"]
    PA.run(OK, True, st, box)
    assert len(box.mail) == 2                                  # nothing more when healthy
    PA.run(NO_PLAY, True, st, box)
    assert [k for k, _ in box.mail][-1] == "inactive"          # new episode, new notice

def test_failed_send_is_retried_not_marked():
    import tempfile; st = Path(tempfile.mkdtemp()) / "s.json"; box = Inbox()
    def bad(k, t): raise OSError("down")
    PA.run(NO_PLAY, True, st, bad)
    PA.run(NO_PLAY, True, st, box)
    assert [k for k, _ in box.mail] == ["inactive"]

def test_no_sender_means_no_send_and_no_state():
    import tempfile; st = Path(tempfile.mkdtemp()) / "s.json"
    assert PA.run(NO_PLAY, True, st, None) == [] and not st.exists()               # external-send hard stop: no approved target

def test_inactive_recovered_only_on_green():
    import tempfile; st = Path(tempfile.mkdtemp()) / "s.json"; box = Inbox()
    PA.run(NO_PLAY, True, st, box); PA.run(BROKEN, True, st, box)
    PA.run({"c": "n", "verdict": "ok"}, True, st, box)
    assert "inactive_recovered" not in [k for k, _ in box.mail]
    PA.run(OK, True, st, box)
    assert [k for k, _ in box.mail] == ["inactive", "telemetry", "telemetry_recovered", "inactive_recovered"]

def test_text_is_neutral():
    import tempfile; st = Path(tempfile.mkdtemp()) / "s.json"; box = Inbox()
    PA.run(NO_PLAY, True, st, box); PA.run(BROKEN, True, st, box); PA.run(OK, True, st, box)
    for _, t in box.mail:
        assert not any(ch.isdigit() for ch in t) and "http" not in t

if __name__ == "__main__":
    n = 0
    for k, f in list(globals().items()):
        if k.startswith("test_"): f(); n += 1
    print(f"private_alerts ok: {n} tests")
