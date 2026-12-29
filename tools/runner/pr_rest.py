"""#2274: `gh pr view --json commits,comments,files,statusCheckRollup` sends GraphQL that asks for up to 1,000,000 nodes (GitHub's limit is 500,000), so
the merge reads of big PRs failed (230 a day). These fields are built here from REST instead (the PR itself by our own small GraphQL query while that budget has room, #5758), in the shape gh prints. One injected caller; #5777: unchanged lists come from ghcache.kept."""
import json, re

HEAVY = {"commits", "comments", "files", "statusCheckRollup"}
LIGHT = {"number", "state", "isDraft", "mergeable", "headRefOid", "headRefName", "title", "body", "createdAt", "updatedAt", "mergedAt", "closedAt",
         "labels", "author", "url", "baseRefName", "isCrossRepository", "mergeCommit"}
PAGES = 30

def cross(pr):
    """True when the head of a REST PR is not in its base repo; a head repo that is gone (null) counts too (#5883)."""
    head = pr.get("head") or {}
    if "repo" not in head: return False
    return not head["repo"] or head["repo"].get("full_name") != ((pr.get("base") or {}).get("repo") or {}).get("full_name")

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

_PR_Q = ("query($o:String!,$r:String!,$n:Int!){repository(owner:$o,name:$r){pullRequest(number:$n){number url title body state isDraft mergeable createdAt "
         "updatedAt mergedAt closedAt mergeCommit{oid} headRefName headRefOid baseRefName headRepository{nameWithOwner} baseRepository{nameWithOwner} "
         "author{__typename login} labels(first:100){nodes{name}}}} viewer{login} rateLimit{cost remaining limit resetAt}}")

def _pull_gql(call, repo, n):
    """#5758: PR n by one GraphQL point, in the shape of REST `pulls/<n>`; None = no room there or any doubt: the caller reads REST.
    Why: the REST answer carries the whole repo (last push, open issue count), so every push anywhere made it "changed" and it was paid again each time.
    A refused GraphQL budget is not asked and never waited for: REST answers at once. The count goes to the login that answered (the bot or the owner)."""
    import budget, ghcache
    if ghcache.is_limited("app", res="graphql") or not budget.graphql_room(): return None
    o, _, r = repo.partition("/")
    with ghcache.no_wait(): rc, out = call(["gh", "api", "graphql", "-f", f"query={_PR_Q}", "-f", f"o={o}", "-f", f"r={r}", "-F", f"n={n}"])
    if rc: return None
    try:
        data = json.loads(out)["data"]
        ghcache.observe_gql(data, "app" if data["viewer"]["login"].endswith("[bot]") else "owner"); ghcache.log_cost("pr", (data.get("rateLimit") or {}).get("cost"))
        p = data["repository"]["pullRequest"]
        if p["number"] != int(n) or not p["headRefOid"]: return None
        a = p["author"] or {}
        full = lambda k: {"full_name": p[k]["nameWithOwner"]} if p[k] else None
        return {"number": p["number"], "html_url": p["url"], "title": p["title"], "body": p["body"], "state": "open" if p["state"] == "OPEN" else "closed",
                "merged": p["state"] == "MERGED", "draft": p["isDraft"], "mergeable": {"MERGEABLE": True, "CONFLICTING": False}.get(p["mergeable"]),
                "created_at": p["createdAt"], "updated_at": p["updatedAt"], "merged_at": p["mergedAt"], "closed_at": p["closedAt"],
                "merge_commit_sha": (p.get("mergeCommit") or {}).get("oid"),
                "head": {"ref": p["headRefName"], "sha": p["headRefOid"], "repo": full("headRepository")},
                "base": {"ref": p["baseRefName"], "repo": full("baseRepository")},
                "user": {"login": a.get("login", "") + ("[bot]" if a.get("__typename") == "Bot" else "")}, "labels": p["labels"]["nodes"]}
    except (ValueError, TypeError, KeyError, AttributeError): return None

def _checks(call, repo, n, sha):
    """The check runs are read each time (they change on the same head). #5777: the workflow name of a check suite never changes, so the runs are read only
    when a suite has no kept name."""
    import ghcache
    runs = _pages(call, f"repos/{repo}/commits/{sha}/check-runs", "check_runs")
    suites = {(c.get("check_suite") or {}).get("id") for c in runs} - {None}
    names = dict(ghcache.kept("suites", repo, n, [sha], lambda: [[r.get("check_suite_id"), r.get("name", "")] for r in
                 _pages(call, f"repos/{repo}/actions/runs?head_sha={sha}", "workflow_runs")], covers=lambda got: suites <= {s for s, _ in got}))
    return [{"__typename": "CheckRun", "name": c.get("name", ""), "workflowName": names.get((c.get("check_suite") or {}).get("id"), ""),
             "status": (c.get("status") or "").upper(), "conclusion": (c.get("conclusion") or "").upper(),
             "startedAt": c.get("started_at") or "", "detailsUrl": c.get("details_url") or ""} for c in runs]

def commit_rows(call, repo, n):
    return [{"oid": c.get("sha", ""), "committedDate": ((c.get("commit") or {}).get("committer") or {}).get("date", ""),
             "messageHeadline": ((c.get("commit") or {}).get("message") or "").split("\n")[0]} for c in _pages(call, f"repos/{repo}/pulls/{n}/commits")]

def kept_commits(call, repo, pr):
    """#5777: the commit list of a PR (`pr` = the REST pull), kept while its head and base are the same (GitHub lists at most 250)."""
    import ghcache
    return ghcache.kept("commits", repo, pr["number"], _head_base(pr), lambda: commit_rows(call, repo, pr["number"]), count=pr.get("commits"), cap=250)

def _head_base(pr):
    head, base = pr.get("head") or {}, pr.get("base") or {}
    return [head.get("sha"), base.get("ref"), base.get("sha")]

def view(n, repo, fields, call, default_repo=None):
    """-> (rc, json text) like `gh pr view`; rc 1 and the reason when any REST read fails (the caller treats it as unreadable)."""
    try:
        repo = repo or default_repo or _default_repo()
        pr = _pull_gql(call, repo, n) or _json(call, f"repos/{repo}/pulls/{n}")
        sha = (pr.get("head") or {}).get("sha", "")
        mg = pr.get("mergeable")
        full = {"number": pr.get("number"), "url": pr.get("html_url", ""), "title": pr.get("title", ""), "body": pr.get("body") or "",
                "state": "MERGED" if pr.get("merged") or pr.get("merged_at") else (pr.get("state") or "open").upper(),
                "isDraft": bool(pr.get("draft")), "headRefOid": sha, "headRefName": (pr.get("head") or {}).get("ref", ""),
                "baseRefName": (pr.get("base") or {}).get("ref", ""), "mergeable": "UNKNOWN" if mg is None else ("MERGEABLE" if mg else "CONFLICTING"),
                "createdAt": pr.get("created_at"), "updatedAt": pr.get("updated_at"), "mergedAt": pr.get("merged_at"), "closedAt": pr.get("closed_at"),
                "mergeCommit": merge_commit(pr),
                "author": {"login": (pr.get("user") or {}).get("login", "")}, "labels": [{"name": l.get("name", "")} for l in pr.get("labels") or []],
                "isCrossRepository": cross(pr)}
        out = {f: full[f] for f in fields if f in full}
        import ghcache      # #5777: the lists are kept while unchanged
        if "commits" in fields: out["commits"] = kept_commits(call, repo, {**pr, "number": int(n)})
        if "comments" in fields:
            out["comments"] = ghcache.kept("comments", repo, n, [pr.get("updated_at"), pr.get("comments")], lambda: [
                {"author": {"login": (c.get("user") or {}).get("login", "")}, "body": c.get("body") or "", "createdAt": c.get("created_at", ""),
                 "url": c.get("html_url", ""),
                 **({"includesCreatedEdit": True} if c.get("updated_at") not in (None, c.get("created_at")) else {})}      # #5924: approver._edited
                for c in _pages(call, f"repos/{repo}/issues/{n}/comments")], count=pr.get("comments"), max_age=ghcache.COMMENTS_KEEP)
        if "files" in fields:
            out["files"] = ghcache.kept("files", repo, n, _head_base(pr), lambda: [
                {"path": f.get("filename", ""), "additions": f.get("additions", 0), "deletions": f.get("deletions", 0)}
                for f in _pages(call, f"repos/{repo}/pulls/{n}/files")], count=pr.get("changed_files"), cap=3000)
        if "statusCheckRollup" in fields: out["statusCheckRollup"] = _checks(call, repo, n, sha) if sha else []
        return 0, json.dumps(out, ensure_ascii=False)
    except (OSError, ValueError, TypeError, AttributeError, KeyError) as e:
        return 1, f"pr_rest: {e}"

# #5949: `gh pr checks --json` does not exist in every gh (2.45.0 on the server: "unknown flag"), so runner.run answers it from REST too
class ChecksUnread(Exception):
    """The checks of a PR could not be read: never the same as 'no checks'."""

CHECK_FIELDS = {"name", "bucket", "state", "link", "workflow", "startedAt"}
BUCKETS = {"SUCCESS": "pass", "SKIPPED": "skipping", "NEUTRAL": "skipping", "CANCELLED": "cancel",
           **dict.fromkeys(("FAILURE", "ERROR", "TIMED_OUT", "ACTION_REQUIRED", "STARTUP_FAILURE"), "fail")}      # as gh; every other state = pending

def parse_checks(cmd):
    """`gh pr checks <n> [--repo r] --json a,b` -> (n, repo|None, [fields]) when REST can build every field, else None (gh as before)."""
    c = [str(x) for x in cmd]
    if c[:3] != ["gh", "pr", "checks"]: return None
    n = repo = fields = None; i = 3
    while i < len(c):
        if c[i] in ("--repo", "-R") and i + 1 < len(c): repo = c[i + 1]; i += 2
        elif c[i] == "--json" and i + 1 < len(c): fields = c[i + 1].split(","); i += 2
        elif c[i].startswith("-") or n is not None: return None
        else: n = c[i].lstrip("#"); i += 1
    return (n, repo, fields) if n and n.isdigit() and fields and set(fields) <= CHECK_FIELDS else None

def checks(n, repo, fields, call, default_repo=None):
    """-> (rc, json text) like `gh pr checks --json` of a gh that has it: the newest run of every check of the PR's head. No checks = `[]`; rc 1 and the reason = a failed read."""
    import merge_rules
    rc, out = view(n, repo, ["statusCheckRollup"], call, default_repo)
    if rc: return rc, out
    got = []
    for c in merge_rules.latest_checks(json.loads(out)["statusCheckRollup"]):
        state = c["conclusion"] if c["status"] == "COMPLETED" else c["status"]
        full = {"name": c["name"], "bucket": BUCKETS.get(state, "pending"), "state": state, "link": c["detailsUrl"], "workflow": c["workflowName"], "startedAt": c["startedAt"]}
        got.append({f: full[f] for f in fields})
    return 0, json.dumps(got, ensure_ascii=False)

def _default_repo():
    import runner
    return runner.cur_repo()
