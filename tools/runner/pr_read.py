"""#2438 (not #2274 pr_rest.py: that one is the runner raw-call path): `gh pr view|list` reads as REST calls (`gh api repos/<repo>/pulls...`), answered in the shape gh prints, like issue_rest.py (#2290).
GraphQL has a node limit (a comments query with authors was refused) and its own rate limit; REST has neither problem here.
Pure + one injected caller gh(["gh", "api", ...]) -> (rc, out). None = REST cannot do this call (checks, files, mergeable, a --search, any write):
the caller keeps the old gh call. A failed REST read is (rc!=0, text): a failed read, never an absent PR."""
import json, re, urllib.parse
from issue_rest import _opts, _repo, _labels

FIELDS = {"number", "title", "body", "state", "isDraft", "labels", "headRefName", "headRefOid", "createdAt", "updatedAt", "mergedAt", "closedAt", "url", "author", "comments", "commits", "autoMergeRequest"}
LIST_FIELDS = FIELDS - {"comments", "commits"}      # one REST read per PR: a list keeps those on the old path
PAGES = 10

def _state(p): return "MERGED" if p.get("merged_at") else str(p.get("state", "")).upper()

def _shape(p):
    return {"number": p.get("number"), "title": p.get("title", ""), "body": p.get("body") or "", "state": _state(p), "isDraft": bool(p.get("draft")),
            "labels": _labels(p), "headRefName": (p.get("head") or {}).get("ref", ""), "headRefOid": (p.get("head") or {}).get("sha", ""),
            "createdAt": p.get("created_at") or "", "updatedAt": p.get("updated_at") or "", "mergedAt": p.get("merged_at"), "closedAt": p.get("closed_at"),
            "url": p.get("html_url", ""), "author": {"login": (p.get("user") or {}).get("login", "")}, "autoMergeRequest": p.get("auto_merge")}

def _commits(cm):
    return [{"oid": x.get("sha", ""), "committedDate": ((x.get("commit") or {}).get("committer") or {}).get("date", ""),
             "messageHeadline": ((x.get("commit") or {}).get("message") or "").split("\n")[0]} for x in cm]

def _get(gh, path):
    rc, out = gh(["gh", "api", path])
    if rc: return rc, out
    try: return 0, json.loads(out)
    except ValueError: return 2, f"pr_read: not JSON from {path}"

def _pages(gh, path):
    got = []
    for pg in range(1, PAGES * 3 + 1):
        rc, part = _get(gh, f"{path}{'&' if '?' in path else '?'}per_page=100&page={pg}")
        if rc: return rc, part
        if not isinstance(part, list): return 2, "pr_read: list expected"
        got += part
        if len(part) < 100: break
    return 0, got

def read(cmd, gh, default_repo):
    """-> (rc, json text), or None (REST cannot answer it, or answered with something that is not JSON: the old gh call then runs)."""
    r = _read(cmd, gh, default_repo)
    return None if r is not None and r[0] == 2 else r

def _read(cmd, gh, default_repo):
    c = [str(x) for x in cmd]
    if c[:2] != ["gh", "pr"] or c[2:3] not in (["view"], ["list"]): return None
    p = _opts(c[3:], {"--json", "--repo", "-R", "--state", "-s", "--limit", "-L", "--head", "-H"})
    if p is None: return None
    o, pos = p
    if not o.get("--json"): return None
    fields = o["--json"][0].split(","); repo = _repo(o, default_repo)
    if not repo: return None
    if c[2] == "view":
        if len(pos) != 1 or not pos[0].lstrip("#").isdigit() or set(fields) - FIELDS or {"--state", "-s", "--limit", "-L", "--head", "-H"} & set(o): return None
        n = int(pos[0].lstrip("#"))
        rc, d = _get(gh, f"repos/{repo}/pulls/{n}")
        if rc: return rc, d
        if not isinstance(d, dict) or d.get("number") != n: return None
        out = _shape(d)
        if "comments" in fields:
            rc, cs = _pages(gh, f"repos/{repo}/issues/{n}/comments")
            if rc: return rc, cs
            out["comments"] = [{"author": {"login": (x.get("user") or {}).get("login", "")}, "body": x.get("body") or "", "createdAt": x.get("created_at", ""),
                                "url": x.get("html_url", "")} for x in cs]
        if "commits" in fields:
            rc, cm = _pages(gh, f"repos/{repo}/pulls/{n}/commits")
            if rc: return rc, cm
            out["commits"] = _commits(cm)
        return 0, json.dumps({k: out[k] for k in fields}, ensure_ascii=False)
    if pos or set(fields) - LIST_FIELDS - {"commits"}: return None
    if "commits" in fields and not (o.get("--head") or o.get("-H")): return None      # commits cost one REST read per PR: only a one-branch list gets them
    state = (o.get("--state") or o.get("-s") or ["open"])[0].lower()
    if state not in ("open", "closed", "merged", "all"): return None
    try: limit = int((o.get("--limit") or o.get("-L") or ["30"])[0])
    except ValueError: return None
    q = f"repos/{repo}/pulls?state={'open' if state == 'open' else 'all' if state in ('all', 'merged') else 'closed'}"
    head = (o.get("--head") or o.get("-H") or [""])[0]
    if head: q += "&head=" + urllib.parse.quote(head if ":" in head else f"{repo.split('/')[0]}:{head}", safe=":")
    got = []
    for pg in range(1, PAGES + 1):
        rc, d = _get(gh, f"{q}&per_page=100&page={pg}&sort=created&direction=desc")
        if rc: return rc, d
        if not isinstance(d, list): return None
        got += [_shape(x) for x in d]
        if len(d) < 100 or len(got) >= limit * (3 if state == "merged" else 1): break
    if state == "merged": got = [x for x in got if x["state"] == "MERGED"]
    elif state == "closed": got = [x for x in got if x["state"] != "OPEN"]
    got = got[:limit]
    if "commits" in fields:
        for x in got:
            rc, cm = _pages(gh, f"repos/{repo}/pulls/{x['number']}/commits")
            if rc: return rc, cm
            x["commits"] = _commits(cm)
    return 0, json.dumps([{k: x[k] for k in fields} for x in got], ensure_ascii=False)
