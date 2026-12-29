"""#2290: `gh issue view|list`, `gh issue edit` and `gh label create` are GraphQL calls (484 + 284 an hour). The same things are plain REST
(`gh api repos/<repo>/issues...`): own rate limit, and a repeated read is a conditional request (ETag, a 304 is free, #1102). Here each of them is
rewritten to REST calls, answered in the shape gh prints. Pure + one injected caller: gh(["gh", "api", ...]) -> (rc, out). None = REST cannot
do this one (a --search, a field REST lacks, an unknown flag): the caller keeps the old gh call. Must-stay-GraphQL calls are not touched here."""
import json, re, sys, urllib.parse

VIEW_FIELDS = {"number", "title", "body", "state", "labels", "author", "comments", "createdAt", "updatedAt", "closedAt", "url"}
LIST_FIELDS = VIEW_FIELDS - {"comments"}          # a list with comments would cost one REST read per issue: it stays as it is
PAGES = 10

def _opts(args, valued, bare=()):
    """flags -> ({flag: [values]}, [positionals]) or None on a flag not named."""
    o, pos, i = {}, [], 0
    while i < len(args):
        a = str(args[i])
        if a in valued and i + 1 < len(args): o.setdefault(a, []).append(str(args[i + 1])); i += 2
        elif a in bare: o.setdefault(a, [True]); i += 1
        elif a.startswith("-"): return None
        else: pos.append(a); i += 1
    return o, pos

def _repo(o, default):
    r = (o.get("--repo") or o.get("-R") or [default])[0]
    return r if r and re.fullmatch(r"[\w.-]+/[\w.-]+", r) else None

def _labels(i): return [{"name": l.get("name", "") if isinstance(l, dict) else str(l)} for l in i.get("labels") or []]

def _shape(i):
    return {"number": i.get("number"), "title": i.get("title", ""), "body": i.get("body") or "", "state": str(i.get("state", "")).upper(),
            "labels": _labels(i), "author": {"login": (i.get("user") or {}).get("login", "")}, "createdAt": i.get("created_at") or "",
            "updatedAt": i.get("updated_at") or "", "closedAt": i.get("closed_at"), "url": i.get("html_url", "")}

def _get(gh, path):
    rc, out = gh(["gh", "api", path])
    if rc: return rc, out
    try: return 0, json.loads(out)
    except ValueError: return 1, f"issue_rest: not JSON from {path}"

def is_pr(cmd, gh, default_repo):
    """#5041: True when this `gh issue view <n>` names a pull request (one REST read)."""
    c = [str(x) for x in cmd]
    if c[:3] != ["gh", "issue", "view"]: return False
    p = _opts(c[3:], {"--json", "--repo", "-R"})
    if p is None or len(p[1]) != 1 or not p[1][0].lstrip("#").isdigit(): return False
    repo = _repo(p[0], default_repo)
    if not repo: return False
    rc, d = _get(gh, f"repos/{repo}/issues/{p[1][0].lstrip('#')}")
    return not rc and isinstance(d, dict) and "pull_request" in d

class _Failed(Exception): pass

def comments(gh, repo, n):
    """The comments of issue n in the shape gh prints, without reading the issue itself (#5785). -> (0, list) | (rc, error text) | None (not a list)."""
    cs = []
    for pg in range(1, PAGES * 3 + 1):
        rc, part = _get(gh, f"repos/{repo}/issues/{n}/comments?per_page=100&page={pg}")
        if rc: return rc, part
        if not isinstance(part, list): return None
        cs += [{"author": {"login": (x.get("user") or {}).get("login", "")}, "body": x.get("body") or "", "createdAt": x.get("created_at", ""),
                "url": x.get("html_url", ""), "authorAssociation": x.get("author_association", "")} for x in part]
        if len(part) < 100: break
    return 0, cs

def read(cmd, gh, default_repo):
    """`gh issue view <n> --json ...` / `gh issue list [--state s] [--label l]... [--limit n] --json ...` -> (rc, json text) from REST, or None."""
    c = [str(x) for x in cmd]
    if c[:2] != ["gh", "issue"] or c[2:3] not in (["view"], ["list"]): return None
    p = _opts(c[3:], {"--json", "--repo", "-R", "--state", "-s", "--label", "-l", "--limit", "-L"})
    if p is None: return None
    o, pos = p
    if not o.get("--json"): return None
    fields = o["--json"][0].split(","); repo = _repo(o, default_repo)
    if not repo: return None
    if c[2] == "view":
        if len(pos) != 1 or not pos[0].lstrip("#").isdigit() or set(fields) - VIEW_FIELDS or {"--state", "-s", "--label", "-l", "--limit", "-L"} & set(o): return None
        n = int(pos[0].lstrip("#"))
        rc, d = _get(gh, f"repos/{repo}/issues/{n}")
        if rc: return rc, d
        if not isinstance(d, dict) or d.get("number") != n or "pull_request" in d: return None      # a PR number: gh issue view says so itself
        out = _shape(d)
        if "comments" in fields:
            def fetch():      # #5777: kept while the issue's updatedAt and comment count are the same
                got = comments(gh, repo, n)
                if got is None: raise _Failed(None, None)
                if got[0]: raise _Failed(*got)
                return got[1]
            import ghcache
            try: out["comments"] = ghcache.kept("icomments", repo, n, [d.get("updated_at"), d.get("comments")], fetch, count=d.get("comments"), max_age=ghcache.COMMENTS_KEEP)
            except _Failed as e: return None if e.args[0] is None else e.args
        return 0, json.dumps({k: out[k] for k in fields}, ensure_ascii=False)
    if pos or set(fields) - LIST_FIELDS: return None
    state = (o.get("--state") or o.get("-s") or ["open"])[0].lower()
    if state not in ("open", "closed", "all"): return None
    try: limit = int((o.get("--limit") or o.get("-L") or ["30"])[0])
    except ValueError: return None
    labels = ",".join(urllib.parse.quote(x, safe="") for x in o.get("--label", []) + o.get("-l", []))
    got = []
    for pg in range(1, PAGES + 1):
        rc, d = _get(gh, f"repos/{repo}/issues?state={state}&per_page=100&page={pg}" + (f"&labels={labels}" if labels else ""))
        if rc: return rc, d
        if not isinstance(d, list): return None
        got += [_shape(i) for i in d if "pull_request" not in i]          # REST lists PRs among the issues
        if len(d) < 100 or len(got) >= limit: break
        if pg == PAGES: print(f"issue_rest: list cut at {PAGES} pages ({PAGES * 100} issues); more exist", file=sys.stderr)      # #3878: not silent
    return 0, json.dumps([{k: i[k] for k in fields} for i in got[:limit]], ensure_ascii=False)

def write(cmd, gh, default_repo):
    """`gh issue edit <n> [--add-label l]... [--remove-label l]... [--title t] [--body b | --body-file f]` and `gh label create <name> [--color c] [--description d] [--force]`
    -> (rc, text) through REST, or None."""
    c = [str(x) for x in cmd]
    if c[1:3] == ["issue", "edit"]:
        p = _opts(c[3:], {"--repo", "-R", "--add-label", "--remove-label", "--title", "--body", "--body-file"})
        if p and "--body-file" in p[0] and (p[0]["--body-file"][-1] == "-" or "--body" in p[0]): return None      # stdin / both: gh says
        if p is None: return None
        o, pos = p; repo = _repo(o, default_repo)
        if not repo or len(pos) != 1 or not pos[0].lstrip("#").isdigit(): return None
        n = pos[0].lstrip("#")
        add = [x for v in o.get("--add-label", []) for x in v.split(",") if x]; rem = [x for v in o.get("--remove-label", []) for x in v.split(",") if x]
        fields = [x for k, f in (("--title", "title"), ("--body", "body")) if k in o for x in ("-f", f"{f}={o[k][-1]}")]
        if "--body-file" in o: fields += ["-F", f"body=@{o['--body-file'][-1]}"]      # #5340: gh reads the file: the body is never on the command line
        if not (add or rem or fields): return None
        last = ""
        if fields:
            rc, out = gh(["gh", "api", "-X", "PATCH", f"repos/{repo}/issues/{n}", *fields])
            if rc: return rc, out
            last = out
        if add:
            a = ["gh", "api", "-X", "POST", f"repos/{repo}/issues/{n}/labels"]
            a += [x for l in add for x in ("-f", f"labels[]={l}")]
            rc, out = gh(a)
            if rc: return rc, out
            last = out
        for l in rem:                                                          # gh edit does not mind a label that is not on the issue
            rc, out = gh(["gh", "api", "-X", "DELETE", f"repos/{repo}/issues/{n}/labels/{urllib.parse.quote(l, safe='')}"])
            if rc and not re.search(r"404|Not Found|Label does not exist", out or ""): return rc, out
            last = out
        return 0, last
    if c[1:3] == ["label", "create"]:
        p = _opts(c[3:], {"--repo", "-R", "--color", "-c", "--description", "-d"}, {"--force", "-f"})
        if p is None: return None
        o, pos = p; repo = _repo(o, default_repo)
        if not repo or len(pos) != 1: return None
        name, force = pos[0], bool(o.get("--force") or o.get("-f"))
        color = ((o.get("--color") or o.get("-c") or ["ededed"])[0]).lstrip("#"); desc = (o.get("--description") or o.get("-d") or [""])[0]
        rc, out = gh(["gh", "api", "-X", "POST", f"repos/{repo}/labels", "-f", f"name={name}", "-f", f"color={color}", "-f", f"description={desc}"])
        if rc and force and re.search(r"already_exists|already exists", out or ""):
            rc, out = gh(["gh", "api", "-X", "PATCH", f"repos/{repo}/labels/{urllib.parse.quote(name, safe='')}", "-f", f"color={color}", "-f", f"description={desc}"])
        return (rc, out) if rc else (0, f"✓ Label \"{name}\" created in {repo}\n")
    return None
