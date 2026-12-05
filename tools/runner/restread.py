"""#2271 reads by REST or git, not gh GraphQL. `gh pr list|view` and `gh issue list|view` are GraphQL; the same facts are one REST call
(`gh api repos/<repo>/...`, own rate limit, works while GraphQL is refused, #2270) or plain git. Read-only: merge, label and comment paths are untouched.
  try_gh(args, api)      a `gh <pr|issue> <list|view> ...` read -> (rc, gh-shaped json) from REST, or None when REST cannot answer it
  merged_pr_numbers(git) PR numbers merged to main, from `git log --first-parent` subjects '(#n)'  (0 API calls)
  lane_heads(git)        {branch: sha} of lane/* heads from `git ls-remote` (0 API calls)
Fields are named like gh's --json so the callers do not change. `api(path)` -> (rc, out); `git(args)` -> (rc, out)."""
import json, re

def _repo(repo):
    if repo: return repo
    import runner as R; return R.REPO

def _api_default(path):
    import runner as R; return R.run(["gh", "api", path], timeout=60)

def _get(api, path):
    rc, out = (api or _api_default)(path)
    if rc: return None
    try: return json.loads(out)
    except ValueError: return None

def open_prs(api=None, repo=None):
    """-> [{number, title, isDraft}] of the open PRs (one REST call, up to 100), or None."""
    d = _get(api, f"repos/{_repo(repo)}/pulls?state=open&per_page=100")
    if not isinstance(d, list): return None
    return [{"number": p["number"], "title": p.get("title", ""), "isDraft": bool(p.get("draft")), "updatedAt": p.get("updated_at") or "",
             "createdAt": p.get("created_at") or "", "headRefName": (p.get("head") or {}).get("ref", ""), "headRefOid": (p.get("head") or {}).get("sha", ""),
             "body": p.get("body") or "", "labels": _labels(p), "autoMergeRequest": p.get("auto_merge")} for p in d]

def _labels(i): return [{"name": l["name"] if isinstance(l, dict) else str(l)} for l in i.get("labels") or []]

def open_issues(api=None, repo=None, pages=4):
    """-> [{number, labels:[{name}]}] of the open issues (REST lists PRs among issues: those are left out), or None."""
    out = []
    for pg in range(1, pages + 1):
        d = _get(api, f"repos/{_repo(repo)}/issues?state=open&per_page=100&page={pg}")
        if not isinstance(d, list): return None
        out += [{"number": i["number"], "labels": _labels(i), "title": i.get("title", ""), "body": i.get("body") or "",
                 "createdAt": i.get("created_at") or "", "updatedAt": i.get("updated_at") or ""} for i in d if "pull_request" not in i]
        if len(d) < 100: break
    return out

def issue(n, api=None, repo=None):
    """-> {number, state (OPEN/CLOSED), labels} of one issue, or None."""
    d = _get(api, f"repos/{_repo(repo)}/issues/{int(n)}")
    if not isinstance(d, dict) or d.get("number") != int(n): return None
    return {"number": d["number"], "state": str(d.get("state", "")).upper(), "labels": _labels(d)}

_JSON = re.compile(r"--json")

PR_FIELDS = {"number", "title", "isDraft", "updatedAt", "createdAt", "headRefName", "headRefOid", "body", "labels", "autoMergeRequest"}
ISSUE_FIELDS = {"number", "labels", "title", "body", "createdAt", "updatedAt"}

def try_gh(args, api=None, repo=None):
    """A `gh pr list`, `gh issue list` or `gh issue view <n>` read whose --json fields REST can give (number, title, isDraft, state, labels)
    -> (0, json) from REST; (1, '') when REST failed; None when this read is not one REST answers (the caller keeps its old path)."""
    a = list(args)
    if len(a) < 2 or a[0] not in ("pr", "issue") or a[1] not in ("list", "view") or "--json" not in a: return None
    fields = set(a[a.index("--json") + 1].split(","))
    flags = [x for x in a[2:] if x.startswith("-")]
    if any(f not in ("--json", "--state", "--limit") for f in flags if f.startswith("--") and f != "--json") or "-q" in a: return None
    if "--state" in a and a[a.index("--state") + 1] != "open" and a[1] == "list": return None
    if a[1] == "list" and a[0] == "pr" and fields <= PR_FIELDS: r = open_prs(api, repo)
    elif a[1] == "list" and a[0] == "issue" and fields <= ISSUE_FIELDS: r = open_issues(api, repo)
    elif a[1] == "view" and a[0] == "issue" and fields <= {"number", "state", "labels"} and len(a) > 2 and a[2].isdigit(): r = issue(a[2], api, repo)
    else: return None
    if r is None: return 1, ""
    if a[1] == "list":
        if "--limit" in a: r = r[:int(a[a.index("--limit") + 1])]
        r = [{k: v for k, v in x.items() if k in fields} for x in r]
    return 0, json.dumps(r)

_MERGE = re.compile(r"\(#(\d+)\)\s*$")

def merged_pr_numbers(git, branch="origin/main", limit=500):
    """PR numbers merged to main, newest first, from the first-parent subjects 'Title (#n)' (squash merges): 0 API calls."""
    rc, out = git(["log", "--first-parent", f"-{int(limit)}", "--format=%s", branch])
    if rc: return None
    return [int(m[1]) for m in (_MERGE.search(l.strip()) for l in out.splitlines()) if m]

def merged_pr_known(n, git):
    """True when PR n is already merged to main by git (0 API calls); False means 'not known', never 'not merged' (origin/main may be behind)."""
    got = merged_pr_numbers(git)
    return bool(got) and int(n) in got

def lane_heads(git, remote="origin"):
    """{lane/<n>: sha} of the pushed lane branches, from `git ls-remote` (0 API calls); None when git fails."""
    rc, out = git(["ls-remote", "--heads", remote, "refs/heads/lane/*"])
    if rc: return None
    return {l.split("\t")[1][len("refs/heads/"):]: l.split("\t")[0] for l in out.splitlines() if "\t" in l}
