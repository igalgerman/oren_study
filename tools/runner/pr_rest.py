"""#2274: `gh pr view --json commits,comments,files,statusCheckRollup` sends GraphQL that asks for up to 1,000,000 nodes (GitHub's limit is 500,000), so
the merge reads of big PRs failed (230 a day). These fields are built here from REST instead, in the shape gh prints. Pure + one injected caller."""
import json, re

HEAVY = {"commits", "comments", "files", "statusCheckRollup"}
LIGHT = {"number", "state", "isDraft", "mergeable", "headRefOid", "headRefName", "title", "body", "createdAt", "updatedAt", "mergedAt", "closedAt",
         "labels", "author", "url", "baseRefName", "isCrossRepository", "mergeCommit"}
PAGES = 30

def merge_commit(pr):
    """GitHub also supplies a test-merge SHA for some unmerged PRs."""
    sha = pr.get("merge_commit_sha")
    return {"oid": sha} if sha and (pr.get("merged") or pr.get("merged_at")) else None

def parse(cmd):
    """`gh pr view <n> [--repo r] --json a,b` -> (n, repo|None, [fields]) when REST can build every field and a heavy one is asked, else None."""
    c = [str(x) for x in cmd]
    if c[:3] != ["gh", "pr", "view"]: return None
    n = repo = fields = None; i = 3
    while i < len(c):
        if c[i] in ("--repo", "-R") and i + 1 < len(c): repo = c[i + 1]; i += 2
        elif c[i] == "--json" and i + 1 < len(c): fields = c[i + 1].split(","); i += 2
        elif c[i].startswith("-") or n is not None: return None
        else: n = c[i].lstrip("#"); i += 1
    if not (n and n.isdigit() and fields) or not HEAVY & set(fields) or set(fields) - HEAVY - LIGHT: return None
    return n, repo, fields

def _json(call, path):
    rc, out = call(["gh", "api", path])
    if rc: raise OSError(f"{path}: {out.strip()[:200]}")
    try: return json.loads(out)
    except ValueError: raise OSError(f"{path}: not JSON")

def _pages(call, path, key=None):
    got = []
    for page in range(1, PAGES + 1):
        d = _json(call, f"{path}{'&' if '?' in path else '?'}per_page=100&page={page}")
        part = (d.get(key) if key else d) or []
        got += part
        if len(part) < 100: break
    return got

def _checks(call, repo, sha):
    names = {r.get("check_suite_id"): r.get("name", "") for r in _pages(call, f"repos/{repo}/actions/runs?head_sha={sha}", "workflow_runs")}
    out = []
    for c in _pages(call, f"repos/{repo}/commits/{sha}/check-runs", "check_runs"):
        out.append({"__typename": "CheckRun", "name": c.get("name", ""), "workflowName": names.get((c.get("check_suite") or {}).get("id"), ""),
                    "status": (c.get("status") or "").upper(), "conclusion": (c.get("conclusion") or "").upper()})
    return out

def view(n, repo, fields, call, default_repo=None):
    """-> (rc, json text) like `gh pr view`; rc 1 and the reason when any REST read fails (the caller treats it as unreadable)."""
    try:
        repo = repo or default_repo or _default_repo()
        pr = _json(call, f"repos/{repo}/pulls/{n}")
        sha = (pr.get("head") or {}).get("sha", "")
        mg = pr.get("mergeable")
        full = {"number": pr.get("number"), "url": pr.get("html_url", ""), "title": pr.get("title", ""), "body": pr.get("body") or "",
                "state": "MERGED" if pr.get("merged") or pr.get("merged_at") else (pr.get("state") or "open").upper(),
                "isDraft": bool(pr.get("draft")), "headRefOid": sha, "headRefName": (pr.get("head") or {}).get("ref", ""),
                "baseRefName": (pr.get("base") or {}).get("ref", ""), "mergeable": "UNKNOWN" if mg is None else ("MERGEABLE" if mg else "CONFLICTING"),
                "createdAt": pr.get("created_at"), "updatedAt": pr.get("updated_at"), "mergedAt": pr.get("merged_at"), "closedAt": pr.get("closed_at"),
                "mergeCommit": merge_commit(pr),
                "author": {"login": (pr.get("user") or {}).get("login", "")}, "labels": [{"name": l.get("name", "")} for l in pr.get("labels") or []],
                "isCrossRepository": bool((pr.get("head") or {}).get("repo") and pr["head"]["repo"].get("full_name") != (pr.get("base") or {}).get("repo", {}).get("full_name"))}
        out = {f: full[f] for f in fields if f in full}
        if "commits" in fields:
            out["commits"] = [{"oid": c.get("sha", ""), "committedDate": ((c.get("commit") or {}).get("committer") or {}).get("date", ""),
                               "messageHeadline": ((c.get("commit") or {}).get("message") or "").split("\n")[0]} for c in _pages(call, f"repos/{repo}/pulls/{n}/commits")]
        if "comments" in fields:
            out["comments"] = [{"author": {"login": (c.get("user") or {}).get("login", "")}, "body": c.get("body") or "", "createdAt": c.get("created_at", ""),
                                "url": c.get("html_url", "")} for c in _pages(call, f"repos/{repo}/issues/{n}/comments")]
        if "files" in fields:
            out["files"] = [{"path": f.get("filename", ""), "additions": f.get("additions", 0), "deletions": f.get("deletions", 0)} for f in _pages(call, f"repos/{repo}/pulls/{n}/files")]
        if "statusCheckRollup" in fields: out["statusCheckRollup"] = _checks(call, repo, sha) if sha else []
        return 0, json.dumps(out, ensure_ascii=False)
    except (OSError, ValueError, TypeError, AttributeError, KeyError) as e:
        return 1, f"pr_rest: {e}"

def _default_repo():
    import runner
    return runner.cur_repo()
