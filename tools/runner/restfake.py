"""#2438 test helper: remote.py reads GitHub as `gh api repos/...` (REST). Old tests fake the gh-shaped answers ('issue view', 'pr list' ...).
wrap(fake) turns each REST call into the old gh command for the fake and the answer back into the REST shape."""
import json, re, urllib.parse

def _rest_pr(p):
    st = str(p.get("state", "OPEN")).upper()
    return {"number": p.get("number"), "title": p.get("title", ""), "body": p.get("body", ""), "state": "open" if st == "OPEN" else "closed",
            "draft": bool(p.get("isDraft")), "merged_at": p.get("mergedAt") or ("m" if st == "MERGED" else None), "created_at": p.get("createdAt") or "9999-12-31T00:00:00Z",
            "updated_at": p.get("updatedAt", ""), "html_url": p.get("url", ""), "head": {"ref": p.get("headRefName", ""), "sha": p.get("headRefOid", "")},
            "labels": p.get("labels") or [], "user": {"login": ""}, "_orig": p}

def _load(out):
    try: return json.loads(out)
    except ValueError: return None

def wrap(fake):
    def run(cmd, *a, **k):
        c = list(map(str, cmd))
        if c[:2] != ["gh", "api"] or not any(x.startswith("repos/") for x in c):
            return fake(cmd, *a, **k)
        path = next(x for x in c if x.startswith("repos/")); repo = "/".join(path.split("/")[1:3]); base = path.split("?")[0]
        q = urllib.parse.parse_qs(path.split("?", 1)[1]) if "?" in path else {}
        m = re.fullmatch(rf"repos/{repo}/issues/(\d+)/comments", base)
        if m:
            for old in (["gh", "issue", "view"], ["gh", "pr", "view"]):
                rc, out = fake(old + [m[1], "--repo", repo, "--json", "comments"], *a, **k)
                d = _load(out)
                if rc or isinstance(d, dict):
                    cs = (d or {}).get("comments", [])
                    return rc, json.dumps([{"user": {"login": (x.get("author") or {}).get("login", "")}, "body": x.get("body", ""), "created_at": x.get("createdAt", "")} for x in cs])
            return rc, out
        m = re.fullmatch(rf"repos/{repo}/issues/(\d+)", base)
        if m:
            rc, out = fake(["gh", "issue", "view", m[1], "--repo", repo, "--json", "state"], *a, **k)
            d = _load(out) if rc == 0 else None
            if rc and not isinstance(d, dict): return rc, out
            st = str((d or {}).get("state") or "open").lower() if isinstance(d, dict) else "open"
            return 0, json.dumps({"number": int(m[1]), "state": st, "title": "", "labels": [], "user": {"login": ""}})
        m = re.fullmatch(rf"repos/{repo}/pulls/(\d+)/commits", base)
        if m:
            rc, out = fake(["gh", "pr", "view", m[1], "--repo", repo, "--json", "commits"], *a, **k)
            d = _load(out); cs = d.get("commits", []) if rc == 0 and isinstance(d, dict) else []
            if not cs:                                              # an old answer carried the commits inside its `pr list`
                rc2, out2 = fake(["gh", "pr", "list", "--repo", repo, "--state", "all", "--limit", "100", "--json", "x"], *a, **k)
                cs = next((p.get("commits", []) for p in (_load(out2) or []) if isinstance(p, dict) and str(p.get("number")) == m[1]), []) if rc2 == 0 else []
            return rc, json.dumps([{"sha": "x", "commit": {"committer": {"date": x.get("committedDate", "")}, "message": ""}} for x in cs])
        m = re.fullmatch(rf"repos/{repo}/pulls/(\d+)", base)
        if m:
            rc, out = fake(["gh", "pr", "view", m[1], "--repo", repo, "--json", "x"], *a, **k)
            d = _load(out)
            if rc == 0 and not isinstance(d, dict):                 # an old answer only had the PR inside its `pr list`
                rc2, out2 = fake(["gh", "pr", "list", "--repo", repo, "--state", "all", "--limit", "100", "--json", "x"], *a, **k)
                d = next((p for p in (_load(out2) or []) if isinstance(p, dict) and str(p.get("number")) == m[1]), None) if rc2 == 0 else None
            return (rc, json.dumps(_rest_pr({"number": int(m[1]), **d}))) if rc == 0 and isinstance(d, dict) else (rc or 1, out or "404")
        if base == f"repos/{repo}/pulls":
            head = (q.get("head") or [""])[0].split(":", 1)[-1]
            old = ["gh", "pr", "list", "--repo", repo] + (["--head", head] if head else []) + ["--state", "all" if q.get("state") != ["open"] else "open"] + ([] if head else ["--limit", "100"]) + ["--json", "x"]
            rc, out = fake(old, *a, **k)
            d = _load(out)
            return (rc, json.dumps([_rest_pr(p) for p in d] if isinstance(d, list) else [])) if rc == 0 else (rc, out)
        if base == f"repos/{repo}/issues":
            lab = (q.get("labels") or [""])[0]
            rc, out = fake(["gh", "issue", "list", "--repo", repo, "--state", "open", "--label", lab, "--limit", "50", "--json", "x"], *a, **k)
            d = _load(out)
            return (rc, json.dumps([{"number": i["number"], "title": i.get("title", ""), "created_at": i.get("createdAt", ""), "state": "open", "labels": []} for i in d] if isinstance(d, list) else [])) if rc == 0 else (rc, out)
        return fake(cmd, *a, **k)
    return run
