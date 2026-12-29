"""Code of #5182 (the groom task's close check) and #5349 (the pre-check's closing word), beside runner.py (#4912), which re-exports every name here
(`from runner_groom import *`); runner's names are read through _R() at call time."""
import json, sys

def _R(): return sys.modules["runner"]

__all__ = ['groom_comments', 'groom_close_why', 'write_refs']

def groom_comments(n, tries=3):
    """#4314: the comment texts of a groom issue (the still-check reads them); None when unreadable after `tries`.
    #5182: read LIVE by REST, never the shared cache or the pass memo (up to 180 s old: the worker's list, posted a minute before, was not in it)."""
    prev = getattr(_R().ghcache._TICK, "nomemo", False); _R().ghcache._TICK.nomemo = True
    try:
        for k in range(tries):
            if k: _R().poll_sleep(10)
            try: return [c.get("body") or "" for c in _R().pr_rest._pages(lambda c: _R().gh(*c[1:]), f"repos/{_R().REPO}/issues/{n}/comments")]
            except (OSError, ValueError, TypeError, AttributeError): pass
        return None
    finally: _R().ghcache._TICK.nomemo = prev

def groom_close_why(n):
    """#4314/#5182: why a finished groom task may not close yet; "" = it closes."""
    comments = groom_comments(n)
    if comments is None: return "#5182: the comments of this groom issue could not be read (3 tries), so the close was not judged; resume to read them again"
    if __import__("findwork").groom_close_ok(comments): return ""
    return "#4314: a groom issue closes only when a comment lists the issue numbers made ready (#123, ...); comment the list, then say RESULT: DONE"

def write_refs(n, pr, body, log=None, tries=3):
    """#5349: put `body` (the closing word of issue n turned into `Refs`) on PR `pr` -> True only when GitHub no longer lists the issue in the PR's
    closingIssuesReferences; still listed, not written or unreadable -> False (the PR goes back to the worker as before)."""
    rc, out = _R().gh("pr", "edit", str(pr), "--body", body, log=log)
    if rc: _R().log_to(log, f"[runner] #5349 #{pr}: body not rewritten: {out.strip()[:200]}"); return False
    for k in range(tries):   # a failed read, or GitHub still showing the old link right after the edit, is read again
        if k: _R().poll_sleep(10)
        rc, out = _R().gh("pr", "view", str(pr), "--json", "closingIssuesReferences", log=log)
        try:
            if rc: raise ValueError(out.strip()[:200])
            refs = json.loads(out)["closingIssuesReferences"]
            listed = any(r.get("number") == n and (not r.get("url") or r["url"].lower().endswith(f"/{_R().REPO}/issues/{n}".lower())) for r in refs)
        except (ValueError, KeyError, TypeError, AttributeError) as e: why = f"closingIssuesReferences not read: {e!r}"; continue
        if not listed: break
        why = f"rewritten to Refs, but the PR still closes #{n}"
    else: _R().log_to(log, f"[runner] #5349 #{pr}: {why}"); return False
    _R().log_to(log, f"[runner] #5349 #{pr}: closing word for #{n} rewritten to Refs by the script, no fix round")
    return True
