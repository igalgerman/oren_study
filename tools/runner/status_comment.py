"""#4486 rule 35: a status script edits its ONE comment on an issue; it never adds a new one. The history of the states goes to a log, not to the issue.
post(gh, issue, key, text, log=None, now=None) -> True when the comment shows `text` afterwards, False when the edit failed (never a second comment then).
The comment starts with the marker `<!-- status:<key> -->`; the first call writes it, every later call finds it by the marker and edits it (gh api PATCH). The same text again
changes nothing and logs nothing. Every new text is one line of the log (JSON: ts, issue, key, text); the log is `.runs/status_comment_log.jsonl` by default (private folder
rules: never put play data in a status text, FLOW.md #786). gh(argv, input=None) -> (rc, out) goes through runner.run (the name scrub) in production and is injected in tests."""
import json, re, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))

LOG = "status_comment_log.jsonl"

def marker(key): return f"<!-- status:{re.sub(r'[^A-Za-z0-9_.-]', '-', str(key))[:60]} -->"

def _gh():
    import runner as R
    return lambda argv, input=None: R.run(["gh", *argv, "--repo", R.REPO], input=input, timeout=60)

def _api(gh, argv, input=None):
    """`gh api` calls take their repo from the {owner}/{repo} placeholders; the injected fake and the real one both get the same argv."""
    return gh(argv, input)

def _find(gh, issue, mark):
    rc, out = _api(gh, ["api", f"repos/{{owner}}/{{repo}}/issues/{int(issue)}/comments?per_page=100"])
    if rc: return None
    try: rows = json.loads(out)
    except (ValueError, TypeError): return None
    for c in rows if isinstance(rows, list) else []:
        if isinstance(c, dict) and str(c.get("body") or "").startswith(mark): return c
    return False

def _log(log, issue, key, text, now):
    try:
        p = Path(log) if log else __import__("runner").RUNS / LOG
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "a", encoding="utf-8") as f: f.write(json.dumps({"ts": now, "issue": int(issue), "key": str(key), "text": text}, ensure_ascii=False) + "\n")
    except OSError: pass

def post(gh, issue, key, text, log=None, now=None):
    now = time.time() if now is None else now
    gh = gh or _gh(); mark = marker(key); body = f"{mark}\n{text}\n"
    cur = _find(gh, issue, mark)
    if cur is None: return False                                             # unreadable: write nothing (a second comment is worse than a late one)
    if cur:
        if str(cur.get("body") or "") == body: return True                  # same text: nothing to do, nothing to log
        rc, _ = _api(gh, ["api", "-X", "PATCH", f"repos/{{owner}}/{{repo}}/issues/comments/{int(cur['id'])}", "-f", f"body={body}"])
        if rc: return False
    else:
        rc, _ = gh(["issue", "comment", str(int(issue)), "--body", body])
        if rc: return False
    _log(log, issue, key, text, now)
    return True
