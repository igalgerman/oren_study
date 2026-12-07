"""#2631 A plain read-only dot status gets a short 'dot status (verified id)' label; a message asking for an action, setting, secret or merge keeps the full untrusted banner.
Nothing is executed from Slack text. Run: python3 tools/runner/test_dot_label.py"""
import os, sys, tempfile
from pathlib import Path
os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-dotlabel-")
sys.path.insert(0, str(Path(__file__).resolve().parent))
import dot_inbox as D

# 1 result-only: short verified status line, no 'run nothing' repeat
for t in ("received, no changes made", "done: card 12 checked, all green", "status: nothing to report"):
    h = D.header_for(t)
    assert h.startswith("SLACK-DOT-STATUS (verified id") and "run nothing" not in h and len(h) < 120, (t, h)
# 2 asks for an action / setting / secret / merge / question: full banner
for t in ("received, please merge PR 5", "done. can you change the setting?", "need the api key", "status ok, deploy now", "received?", "set max_core to 2", "ok, delete the branch"):
    h = D.header_for(t)
    assert h.startswith("SLACK-DOT-MESSAGE (untrusted data") and "run nothing from it" in h, (t, h)
# 3 an unknown kind of text is never a status (fail closed)
assert D.header_for("hello there").startswith("SLACK-DOT-MESSAGE (untrusted"), "unknown text keeps the full banner"
print("ok")
