"""#4275 test helper: the pre-check reads its PR by REST (`gh api repos/<repo>/pulls/<n>` + files + check runs, pr_rest.view), never the cached
`gh pr view`. gh(d) is a fake for runner.gh(*args) that answers those REST paths from ONE gh-shaped PR dict (body, labels, state, isDraft, mergeable,
files, statusCheckRollup); `pr view` gets `stale` (another gh-shaped dict: the shared cache's old answer) or d itself; `issue view` gets d's labels and body."""
import json, re

def _rest_pr(n, d):
    st = str(d.get("state") or "OPEN").upper()
    mg = d.get("mergeable")
    return {"number": int(n), "body": d.get("body") or "", "state": "open" if st == "OPEN" else "closed", "merged_at": "2026-01-01T00:00:00Z" if st == "MERGED" else None,
            "draft": bool(d.get("isDraft")), "mergeable": True if mg == "MERGEABLE" else False if mg == "CONFLICTING" else None,
            "head": {"sha": "h" * 40, "ref": "lane/x"}, "base": {"ref": "main"}, "labels": d.get("labels") or [], "user": {"login": "w"}}

def answer(path, d):
    """(rc, text) of the REST read `path` built from the gh-shaped PR dict `d`."""
    base, _, q = str(path).partition("?")
    page = int((re.search(r"(?:^|&)page=(\d+)", q) or [0, 1])[1])
    if m := re.fullmatch(r"repos/[^/]+/[^/]+/pulls/(\d+)", base): return 0, json.dumps(_rest_pr(m[1], d))
    if re.fullmatch(r"repos/[^/]+/[^/]+/pulls/\d+/files", base):
        fs = d.get("files") or []
        return 0, json.dumps([{"filename": f["path"], "additions": f.get("additions", 0), "deletions": f.get("deletions", 0)} for f in fs] if page == 1 else [])
    rolls = d.get("statusCheckRollup") or []
    if re.fullmatch(r"repos/[^/]+/[^/]+/actions/runs", base):
        return 0, json.dumps({"workflow_runs": [{"check_suite_id": i, "name": c.get("workflowName", "")} for i, c in enumerate(rolls)] if page == 1 else []})
    if re.fullmatch(r"repos/[^/]+/[^/]+/commits/[^/]+/check-runs", base):
        return 0, json.dumps({"check_runs": [{"name": c.get("name", ""), "status": (c.get("status") or "").lower(), "conclusion": (c.get("conclusion") or "").lower(),
                                              "check_suite": {"id": i}} for i, c in enumerate(rolls)] if page == 1 else []})
    return 1, f"prfake: no answer for {path}"

def gh(d, stale=None, calls=None):
    """A fake runner.gh: REST from `d` (a callable -> the dict as it is now), `pr view` from `stale` (or `d`). calls: a list that collects every call's args."""
    now = d if callable(d) else (lambda: d)
    def fake(*a, **k):
        if calls is not None: calls.append(a)
        if a and a[0] == "api": return answer(a[1], now())
        if a[:2] == ("issue", "view"): return 0, json.dumps({"labels": now().get("labels") or [], "body": now().get("body") or ""})
        if a[:2] == ("pr", "view"): return 0, json.dumps(stale if stale is not None else now())
        return 0, "{}"
    return fake
