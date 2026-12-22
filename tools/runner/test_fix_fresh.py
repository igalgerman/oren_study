"""#3349: a cloud fix round starts a NEW short session (a brief: issue Acceptance, review points, PR branch, diff summary) when the key
`fix_fresh_session` is on, and sends the points to the saved worker session when it is off. CI-only, fake remote (no real cloud session).
Run: python3 tools/runner/test_fix_fresh.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import sys; sys.argv.append("--dry-run")
import runner as R

BODY = "Part of #1.\n\n## Problem\nlong history talk\n\n## Acceptance\n- Point ALPHA done\n- Point BETA done\n\n## Out of scope\n- nothing\n"
assert R.issue_acceptance(BODY) == "- Point ALPHA done\n- Point BETA done", repr(R.issue_acceptance(BODY))
assert R.issue_acceptance("no list here") == ""
FILES = [{"path": "tools/runner/a.py", "additions": 10, "deletions": 2}, {"path": "oren2/talents.js", "additions": 1, "deletions": 0}]
ds = R.diff_summary(FILES)
assert "tools/runner/a.py (+10 -2)" in ds and "oren2/talents.js (+1 -0)" in ds, ds
assert len(R.diff_summary([{"path": f"f{i}.py", "additions": 1, "deletions": 1} for i in range(500)])) < 2000

REVIEW = "Review.\nVERDICT: FIX narrow the check to words after HANDOFF SAVED"
brief = R.fresh_fix_prompt(7, REVIEW, "lane/7", BODY, FILES)
assert "narrow the check to words after HANDOFF SAVED" in brief and "Point BETA done" in brief and "lane/7" in brief and "tools/runner/a.py" in brief, brief
assert "long history talk" not in brief                      # only the Acceptance section, not the whole issue
assert brief.index("narrow the check") < 600, brief[:700]    # the points come first


def run_round(fresh, session="session_A", send_ok=True):
    sent, started, info = [], [], {}
    send = lambda s, t: sent.append((s, t)) or {"ok": send_ok}
    start = lambda n, t, cwd, **k: started.append(t) or {"ok": True}
    res = R.remote_fix(7, session, REVIEW, send, start, lambda: {"state": "done", "line": "RESULT: DONE https://p"}, lambda s: None, lambda: 0,
                       br="lane/7", fresh=(lambda: R.fresh_fix_prompt(7, REVIEW, "lane/7", BODY, FILES)) if fresh else None, info=info)
    assert res == "RESULT: DONE https://p", res
    return sent, started, info

# on: no send to the saved session, one new start with the short brief, recorded as fresh
sent, started, info = run_round(True)
assert not sent and len(started) == 1 and info["fix_session"] == "fresh", (sent, started, info)
assert "Point ALPHA done" in started[0] and "narrow the check" in started[0]
# off: today's behaviour: the points go to the saved session, recorded as resumed
sent, started, info = run_round(False)
assert len(sent) == 1 and sent[0][0] == "session_A" and not started and info["fix_session"] == "resumed", (sent, started, info)
# off, the send fails: a new session with the full prompt, recorded as fresh
sent, started, info = run_round(False, send_ok=False)
assert len(sent) == 1 and len(started) == 1 and info["fix_session"] == "fresh", (sent, started, info)
# off, no saved session: a new session
sent, started, info = run_round(False, session="")
assert not sent and len(started) == 1 and info["fix_session"] == "fresh"

# the switch: a one-line key, read by fix_fresh_on()
assert R.fix_fresh_on({"fix_fresh_session": True}) is True and R.fix_fresh_on({"fix_fresh_session": False}) is False
assert R.fix_fresh_on({}) is True                            # default on (#3349)
print("test_fix_fresh: ok")

# the real start call (remote.launch) of both paths: the fresh one carries the brief, the same fix rules, the PR branch (the PR lock is taken in remote_fix as before)
import remote, tomllib
from pathlib import Path
def argv_round(fresh):
    calls = []
    run = lambda cmd, env=None, **k: calls.append(cmd) or (0, '{"ok": true}\nCreated cloud session https://claude.ai/code/session_x')
    start = lambda n, t, cwd, **k: (remote.launch(n, t, cwd, run=run), {"ok": True})[1]
    send = lambda s, t: (remote.send(s, t, run=run), {"ok": True})[1]
    R.remote_fix(7, "session_A", REVIEW, send, start, lambda: {"state": "done", "line": "RESULT: DONE https://p"}, lambda s: None, lambda: 0, br="lane/7",
                 fresh=(lambda: R.fresh_fix_prompt(7, REVIEW, "lane/7", BODY, FILES)) if fresh else None, info={})
    return [c for c in calls if c and c[-1] and len(c[-1]) > 200]
for fresh in (True, False):
    c = argv_round(fresh)
    assert c, fresh
    a = c[-1][-1]
    assert "narrow the check to words after HANDOFF SAVED" in a and "lane/7" in a and "never force-push" in a, (fresh, a[:300])
    assert ("Point BETA done" in a) == fresh, (fresh, "the Acceptance is only in the fresh brief")
    assert len(" ".join(c[-1])) <= remote.MAX_CMD_CHARS
# the key is one line in config.toml and parses
cfg = tomllib.loads((Path(R.__file__).parent / "config.toml").read_text(encoding="utf-8"))
assert cfg.get("fix_fresh_session") is True, cfg.get("fix_fresh_session")
print("test_fix_fresh: argv ok")
