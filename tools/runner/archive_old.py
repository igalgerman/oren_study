"""#3572: archive the outgoing control session after a handover (refresh, recover, overlap), so old copies do not pile up in the owner's session list.
Safe by rule (archive_outgoing): a live successor of the role is up (another terminal with another title: never the only live session), the old
session no longer runs, and the role has no unanswered owner question. Every archive = ONE factory journal line (role, old title, time); a failed
one = a warn line + one alarm. The way to archive is config `archive_cmd`: an argv list, `{session}` = the old local session id, `{title}` = its
Remote Control title (unique since #3554). Empty = no way known: a warn line, never a guess (no scripted way was found on the PC, see #3572;
the owner script tools/owner_scripts/3572_archive_cmd.py sets one when it exists).
#3617: all of it is OFF unless config `cloud_archive = true` (one line, owner OK first: it costs money); off = nothing runs, nothing is logged."""
import os, shlex, subprocess, sys
import recover

def short(title, role):
    """The title from the role name on: the prefix before it never goes to the journal (it refuses private names). Role not in it = ''."""
    t = str(title or ""); i = t.find(role)
    return t[i:] if i >= 0 else ""

def rc_title(t):
    """The Remote Control title of a terminal row (its `--remote-control` value), else ''."""
    return next(iter(recover._rc_names(recover._argv(t or {}))), "")

def archive_fn(cmd, run=None):
    """config archive_cmd (argv list, or one string) -> archive(old) -> (rc, out), or None when empty. A placeholder with no value = (1, why): nothing runs."""
    parts = [str(x) for x in cmd] if isinstance(cmd, (list, tuple)) else shlex.split(cmd or "")
    if not parts: return None
    if run is None:
        sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        import utf8run
        def run(argv):
            try: p = utf8run.run(argv, capture_output=True, timeout=120); return p.returncode, (p.stdout or "") + (p.stderr or "")
            except (OSError, subprocess.SubprocessError) as e: return 1, repr(e)
    def archive(old):
        for k in ("session", "title"):
            if any("{" + k + "}" in x for x in parts) and not old.get(k): return 1, f"no {{{k}}} known for the old session"
        return run([x.replace("{session}", old.get("session") or "").replace("{title}", old.get("title") or "") for x in parts])
    return archive

def why_not(role, old, terminals, has_question):
    """Pure rule: '' = safe to archive, else the reason. old = {session, title, addr}; terminals = `hc ls --all` rows AFTER the successor started."""
    if not (old.get("session") or old.get("title")): return "nothing names the old session"
    live = [t for t in terminals or [] if t.get("state") == "live"]
    title, addr = old.get("title"), old.get("addr")
    def is_old(t):      # its title, or its address unless the row's own title shows a different (new) session: herdr may give the address again
        own = rc_title(t)
        return bool(title and own == title) or bool(addr and t.get("address") == addr and not (title and own and own != title))
    if any(is_old(t) for t in live): return "the old session (or a copy with its title) still runs"
    if not any(recover.control_role(t) == role for t in live): return "no live successor (never the only live session)"
    if has_question(role): return "an owner question of the role is open"
    return ""

def archive_outgoing(role, old, terminals, d):
    """d: enabled (config cloud_archive, #3617; missing = on; off = nothing runs, no journal line), archive(old)->(rc, out) (missing = no way configured), has_question(role)->bool, journal(event, severity, detail), alarm(subject, text), log(msg).
    -> 'archived' | 'skipped' | 'failed'."""
    if not d.get("enabled", True): d["log"](f"archive: {role} off (config cloud_archive = false, #3617)"); return "skipped"
    old = dict(old or {})
    why = why_not(role, old, terminals, d["has_question"])
    if why: d["log"](f"archive: {role} old session '{short(old.get('title'), role)}' not archived: {why}"); return "skipped"
    detail = {"role": role, "title": short(old.get("title"), role)}
    fn = d.get("archive")
    if not fn:
        d["journal"]("control_session_archive_failed", "warn", {**detail, "reason": "no archive way configured"})
        d["log"](f"archive: {role} old session '{detail['title']}' stays in the list: no archive way configured (config archive_cmd)"); return "failed"
    rc, out = fn(old)
    if rc != 0:
        d["journal"]("control_session_archive_failed", "warn", {**detail, "reason": f"exit {rc}"})
        d["alarm"](role, f"ARCHIVE FAILED: the old {role} session '{detail['title']}' was not archived (exit {rc}): {str(out).strip()[:120]}; check config archive_cmd")
        return "failed"
    d["journal"]("control_session_archived", "info", detail)
    d["log"](f"archive: {role} old session '{detail['title']}' archived")
    return "archived"
