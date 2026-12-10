"""#3274: the open-PR list read that GitHub refuses as too large (GraphQL node limit 500,000: comments + commits + files + checks of 100 PRs).
read(gh, fields) asks for the full list first; a refusal is retried ONCE on the small form (list: light fields only; then one `gh pr view` per PR
for the heavy ones, which go over REST, #2274). Still failing = None (unreadable), NEVER [] (no PRs). After a refusal the small form is used
directly for SMALL_FOR_S seconds, so a tick does not pay a refused call first. Callers: mergegap, automerge_check, conflicts, name_redo, watchdog (red_stale)."""
import json, re, time

HEAVY = ("comments", "commits", "files", "statusCheckRollup")      # connections that carry author / check nodes
SMALL_FOR_S = 1800
_small = {"until": 0.0}

def _load(out):
    try: d = json.loads(out)
    except (ValueError, TypeError): return None
    return d if isinstance(d, list) else None

TOO_LARGE = re.compile(r"node limit|500,?000|too large|exceeds", re.I)

def _list(gh, fields, limit, repo=""):
    """-> (list or None, refused-as-too-large)"""
    rc, out = gh("pr", "list", *(["--repo", repo] if repo else []), "--state", "open", "--limit", str(limit), "--json", ",".join(fields))
    return (None, bool(TOO_LARGE.search(out or ""))) if rc else (_load(out), False)

def read(gh, fields, limit=100, now=None, repo=""):
    """-> list of PR dicts with every asked field, or None (unreadable). repo = exactly one `--repo` for the list and the per-PR views."""
    now = time.time() if now is None else now
    fields = [f for f in (fields.split(",") if isinstance(fields, str) else fields) if f]
    heavy = [f for f in fields if f in HEAVY]
    light = [f for f in fields if f not in HEAVY]
    if not heavy: return _list(gh, fields, limit, repo)[0]                # nothing that can be too large
    if now >= _small["until"]:
        prs, big = _list(gh, fields, limit, repo)
        if prs is not None: return prs
        if big: _small["until"] = now + SMALL_FOR_S                  # refused as too large: the small form from now on
    prs = _list(gh, light or ["number"], limit, repo)[0]                   # the retry, once
    if prs is None: return None
    for p in prs:
        rc, out = gh("pr", "view", str(p["number"]), *(["--repo", repo] if repo else []), "--json", ",".join(heavy))
        try: more = json.loads(out) if rc == 0 else None
        except (ValueError, TypeError): more = None
        if not isinstance(more, dict): return None                   # a PR that cannot be read: the whole read is unreadable, not "no heavy data"
        p.update(more)
    return prs
