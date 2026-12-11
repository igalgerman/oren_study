"""#3572: archive the outgoing control session after a handover, so old copies do not pile up in the session list.
Safe by rule: only when a DIFFERENT live terminal of the role exists (never the only live session), the old one is not working and has no
unanswered owner question. One log line per archive, one alarm line when it fails or no way to archive is configured.
The way to archive is config `archive_cmd` (argv template, `{session}` filled); empty = none known: an alarm, never a guess."""
import shlex, time

BUSY = ("working", "blocked")

def archive_fn(cmd, run=None):
    """config archive_cmd -> archive(session)->(rc, out), or None when empty."""
    parts = shlex.split(cmd or "")
    if not parts: return None
    if run is None:
        import subprocess, sys, os
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
        import utf8run
        def run(a):
            try: p = utf8run.run(a, capture_output=True, timeout=60); return p.returncode, (p.stdout or p.stderr or "")
            except (OSError, subprocess.SubprocessError) as e: return 1, repr(e)
    return lambda session: run([x.replace("{session}", session) for x in parts])

def archive_outgoing(role, old, live, d):
    """old: {session, title, addr, status} read BEFORE the kill; live: live terminal rows of the role AFTER the restart;
    d: archive(session)->(rc,out) (optional), has_question(role)->bool, log(msg), alarm(msg), now(). -> 'archived' | 'skipped' | 'failed'"""
    if not (old or {}).get("session"): return "skipped"
    if not any(t.get("state") == "live" and t.get("address") and t.get("address") != old.get("addr") for t in live or []): return "skipped"   # successor not confirmed
    if old.get("status") in BUSY or d["has_question"](role): return "skipped"
    fn = d.get("archive")
    if not fn: d["alarm"](f"ARCHIVE ALARM: no way to archive configured (config archive_cmd); old {role} session '{old.get('title', '')}' stays in the list"); return "failed"
    rc, out = fn(old["session"])
    if rc != 0: d["alarm"](f"ARCHIVE ALARM: archiving the old {role} session '{old.get('title', '')}' failed: {str(out).strip()[:120]}"); return "failed"
    d["log"](f"archive: {role} old session '{old.get('title', '')}' archived at {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(d['now']()))}")
    return "archived"
