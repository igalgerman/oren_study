"""#5949: the one reader of a PR's checks and the failing checks of a fix round (code beside runner.py; runner's names are read through _R() at call time)."""
import json, re, sys

def _R(): return sys.modules["runner"]

__all__ = ['read_checks', 'failing_check_points', 'ci_run_going']

def read_checks(pr, log=None):
    """#5949: THE reader of a PR's checks: [{name, bucket, link}] of its head, [] = the PR has no checks. A failed read raises pr_rest.ChecksUnread, never []."""
    rc, out = _R().gh("pr", "checks", str(pr), "--json", "name,bucket,link", log=log)
    try: got = json.loads(out) if rc in (0, 8) else None          # 8 = gh's own 'checks pending' exit code
    except (ValueError, TypeError): got = None
    if not isinstance(got, list):
        e = _R().pr_rest.ChecksUnread(f"cannot read the checks of PR #{pr}: gh exit {rc}: {re.sub(r'^pr_rest: repos/[^ ]+: ', '', ' '.join((out or '').split()))[:120] or 'no output'}")
        e.rc, e.out = rc, out                                    # #5829: the caller tells a refused read from a failed one
        raise e
    return got

def failing_check_points(pr, log=None):
    """#1997: [(check name, log tail text)] of the failing checks of PR `pr` (read_checks, `gh run view --log-failed`); [] = none failed. A failed read raises pr_rest.ChecksUnread (#5949)."""
    out, seen = [], {}
    for c in _R().read_checks(pr, log):
        if c.get("bucket") not in ("fail", "cancel"): continue
        m = re.search(r"/runs/(\d+)", c.get("link") or "")
        if m and m[1] not in seen: seen[m[1]] = (_R().gh("run", "view", m[1], "--log-failed", log=log)[1] or "")[-20000:]
        out.append((c.get("name", "?"), seen.get(m[1], "") if m else ""))
    return out

def ci_run_going(pr, log=None):
    """#6272: True while the CI run of a failed check of PR `pr` is still going, so gh cannot give its log yet. A failed read of the checks raises pr_rest.ChecksUnread."""
    runs = {m[1] for c in _R().read_checks(pr, log) if c.get("bucket") in ("fail", "cancel") and (m := re.search(r"/runs/(\d+)", c.get("link") or ""))}
    return any("logs will be available when it is complete" in (_R().gh("run", "view", r, "--log-failed", log=log)[1] or "") for r in runs)
