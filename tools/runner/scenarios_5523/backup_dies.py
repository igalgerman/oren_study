# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#6017 (25 Dec 17:35-19:38): the Drive upload ran inside the watchdog, passed its memory limit and died with it every hour, with no error. Now the watchdog only starts
    a process; one that dies each time is started again every hour, and the outage is exactly one alarm that says why."""
    global CLOCK, Path, R, W, json, os, subprocess
    begun = []
    class Dies:      # started, then killed before it could say anything
        def __init__(self, cmd, *a, **k): begun.append((CLOCK[0], cmd[2:], k.get("start_new_session"))); self.pid = 1 << 30
    subprocess.Popen = Dies
    home = Path(os.environ["OREN_HOME"]); (home / "drive_token.json").write_text('{"daily": true}', encoding="utf-8"); R.RUNS.mkdir(parents=True, exist_ok=True)
    raised, lines = [], []; W.alarm = lambda rule, subject, text, **k: raised.append(text) or "told"; W.log = lines.append
    for _ in range(28 * 12): CLOCK[0] += 300; W.backup_tick()
    state = R.RUNS / "backup_drive.json"
    assert all(c == ["upload", "--state", str(state)] and (own or os.name == "nt") for _, c, own in begun), begun[:2]
    assert len(begun) == 28 and all(b[0] - a[0] == 3600 for a, b in zip(begun, begun[1:])), begun
    assert len(raised) == 1 and "BACKUP" in raised[0] and "died without a result" in raised[0], raised
    assert sum(x.startswith("backup to Drive failed: ") for x in lines) == 28, lines
