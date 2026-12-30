#!/usr/bin/env python3
"""#5516: one job that reads the play log, run by its own timer as the game project's data user (tools/move/data_user.py), never by the factory.

    python3 tools/move/data_jobs.py archive|digest|health|review|weekly

Everything a job prints stays in that user's private folder (logs/<job>.log, the reports in reports/). Its own output, which goes to the system
journal, is ONE line: the job and ok / failed with a reason from a closed list (tools/job_reason.py, #6441), never a word or a number from play (#786). Nothing is sent to GitHub: this user has no GitHub login.
Test with fakes: tools/move/test_data_user.py"""
import argparse, os, subprocess, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOOLS = HERE.parent
ROOT = TOOLS.parent
for _d in (TOOLS / "runner", TOOLS): sys.path.insert(0, str(_d))
import job_reason, playlog

TIMEOUT_S = {"archive": 600, "digest": 600, "health": 900, "review": 1800, "weekly": 3600}

def _run(argv, stdin=None, timeout=600):
    """-> (rc, everything it printed)."""
    try:
        p = subprocess.run(argv, input=stdin, stdin=None if stdin is not None else subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=timeout, cwd=str(ROOT), env={**os.environ, "RUNNER_RUNS": str(playlog.HOME / "runs")},
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired: return 124, ""
    except OSError: return 127, ""
    return p.returncode, p.stdout + p.stderr

def has_key(): return bool(playlog.read_token()) or (playlog.HOME / "diag.key").is_file()

def setup_gap():
    """#5698: what the owner still has to put in, or "". The health job fails on it, so the factory's done check (private_jobs.ready) sees it in systemd."""
    if not (playlog.HOME / "diag.key").is_file(): return "no parent key"
    return "" if (Path.home() / ".claude" / ".credentials.json").is_file() else "no Claude login"

def command(job, now):
    """-> (argv, stdin, name of the report file its output is, or "")."""
    day = lambda t: time.strftime("%Y-%m-%d", time.localtime(t))
    lt = time.localtime(now)
    yesterday = day(time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday - 1, 12, 0, 0, 0, 0, -1)))
    if job == "archive": return [sys.executable, str(TOOLS / "playlog.py"), "day", yesterday], None, ""
    if job == "digest": return [sys.executable, str(TOOLS / "parent_digest.py"), "day", yesterday], None, ""
    if job == "health": return [sys.executable, str(TOOLS / "runner" / "game_health_tick.py"), "--force"], None, ""
    if job == "review":
        import game_retro as G, israel_time
        date = israel_time.now_il(G.slot_ts(now)).strftime("%Y-%m-%d")      # the day of its 23:30 slot, also when it runs late (#5260)
        return [sys.executable, str(TOOLS / "runner" / "game_retro.py"), "report", date], None, G.drop_name(date)
    import game_health_weekly as W
    slot = W.slot_ts(now); date = W.IT.now_il(slot).strftime("%Y-%m-%d")
    return [sys.executable, str(TOOLS / "runner" / "game_health_weekly.py"), "report", W.week_of_slot(slot), date], None, W.drop_name(date)

def private(folder, name, text):
    """A file only this user can read."""
    folder.mkdir(parents=True, exist_ok=True); folder.chmod(0o700)
    p = folder / name; p.touch(mode=0o600); p.chmod(0o600); p.write_text(text, encoding="utf-8")

def main(argv, run=_run, now=None):
    ap = argparse.ArgumentParser(prog="data_jobs.py", allow_abbrev=False, description="one play-data job")
    ap.add_argument("job", choices=tuple(TIMEOUT_S))
    try: job = ap.parse_args(argv).job
    except SystemExit as e: return e.code
    say = lambda what: print(f"play-data job {job}: {what}")
    try:
        if not has_key(): say("failed (no key, see tools/move/data_user.py)"); return 1
        cmd, stdin, report = command(job, time.time() if now is None else now)
        rc, out = run(cmd, stdin, TIMEOUT_S[job])
        private(playlog.HOME / "logs", f"{job}.log", out)
        if rc == 0 and report: private(playlog.HOME / "reports", f"{report}.md", out)
    except Exception as e:      # the type only: a message could hold a word from play
        say(f"failed (error type {type(e).__name__})"); return 1
    gap = setup_gap() if rc == 0 and job == "health" else ""
    if gap: say(f"failed ({gap}, see tools/move/data_user.py)"); return 1
    say("ok" if rc == 0 else f"failed ({job_reason.read(rc, out)})")
    return 0 if rc == 0 else 1

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
