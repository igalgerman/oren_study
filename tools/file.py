"""#956: the one filing helper. `python3 tools/file.py issue|pr|question [--project NAME] [--path PATH ...] --title T --body B [--head BRANCH] [--dry-run]` (question: --why "..." --keep <KEEP kind> is required, #3399)
Repo comes from projects.toml; files under a project's tree map to it (--path), else the default (INFRA). Issues get a duplicate check first."""
import argparse, json, os, subprocess, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import projects as P
sys.path.insert(0, str(Path(__file__).resolve().parent / "runner"))
import scrub
import utf8run   # #1111: one UTF-8 helper

def gh(args, **kw):
    """Every gh call goes through the privacy scrub (#783)."""
    cmd, inp = scrub.scrub_cmd(["gh", *args])[0], kw.pop("input", None)
    kw.pop("text", None); kw.pop("universal_newlines", None)
    kw.setdefault("encoding", "utf-8"); kw.setdefault("errors", "replace")   # #981: never the console code page (cp1255)
    kw.setdefault("creationflags", 0x08000000 if os.name == "nt" else 0)   # #1890: no console flash in a tick
    return subprocess.run(cmd, input=inp, **kw)

def resolve(project, paths, reg=None):
    """-> (project name, warning). Explicit --project wins; else the paths (must agree); else the default."""
    reg = reg or P.load()
    if project: P.get(project, reg); return project, ""
    if not paths: return reg["default"], ""
    found = [P.project_for_path(p, reg, warn=lambda m: None) for p in paths]
    names = sorted({n for n, _ in found})
    warns = [w for _, w in found if w]
    return (names[0] if len(names) == 1 else reg["default"]), "; ".join(warns + ([f"paths span {names}: filed to default"] if len(names) > 1 else []))

def _fields(**kv): return [x for k, v in kv.items() for x in ("-f", f"{k}={v}")]

def plan(kind, project, title, body, labels=(), head=None, reg=None):
    """#1448: REST only (`gh api`): a cloud session has no GraphQL, so no `gh issue create` / `gh pr create` porcelain.
    cmd creates the issue/PR; a PR takes its labels through the issues API afterwards (label_args)."""
    pr = P.get(project, reg); repo = pr["repo"]
    lab = list(dict.fromkeys([*pr.get("labels", []), *labels, *(["question"] if kind == "question" else [])]))
    if kind == "pr":
        cmd = ["api", "-X", "POST", f"repos/{repo}/pulls", *_fields(title=title, body=body, base="main", head=head or current_branch())]
    else:
        cmd = ["api", "-X", "POST", f"repos/{repo}/issues", *_fields(title=title, body=body), *[x for l in lab for x in ("-f", f"labels[]={l}")]]
    return {"repo": repo, "project": project, "labels": lab, "cmd": cmd}

def current_branch():
    r = utf8run.run(["git", "rev-parse", "--abbrev-ref", "HEAD"], capture_output=True)
    return r.stdout.strip()

def label_args(repo, number, labels):
    return ["api", "-X", "POST", f"repos/{repo}/issues/{number}/labels", *[x for l in labels for x in ("-f", f"labels[]={l}")]]

class DuplicateCheckError(Exception): pass

def duplicates(repo, title, run=None):
    """Open or closed issues in `repo` whose title equals ours (case-insensitive), last 200 by REST (#1448). An unreadable check raises DuplicateCheckError (#981)."""
    items = []
    for page in (1, 2):
        r = (run or gh)(["api", f"repos/{repo}/issues?state=all&per_page=100&page={page}"], capture_output=True, text=True)
        if r.returncode: raise DuplicateCheckError(f"gh api issues failed (exit {r.returncode}): {(r.stderr or '').strip()[:200]}")
        try: got = json.loads(r.stdout or "")
        except (ValueError, TypeError): raise DuplicateCheckError("gh api issues gave empty or unreadable output")
        if not isinstance(got, list): raise DuplicateCheckError("gh api issues gave unexpected output")
        items += [{"number": i["number"], "title": i["title"], "state": str(i.get("state", "")).upper()} for i in got if "pull_request" not in i]
        if len(got) < 100: break
    return [i for i in items if i["title"].strip().lower() == title.strip().lower()]

def open_issues(repo, run=None):
    """Open issues (number, title, body) of `repo` by REST, for the intake overlap check (#2052). Unreadable -> []."""
    r = (run or gh)(["api", f"repos/{repo}/issues?state=open&per_page=100"], capture_output=True, text=True)
    try: got = json.loads(r.stdout or "") if not r.returncode else []
    except (ValueError, TypeError): return []
    return [i for i in got if isinstance(i, dict) and "pull_request" not in i]

def add_blocked_by(repo, title, body, run=None):
    """#2052: an issue that names the same files as an open issue gets `Blocked by: #n` (CLAUDE.md: one after the other). -> (body, blockers)"""
    import churn
    return churn.with_blocked_by(title, body, open_issues(repo, run))

def cached_duplicates(repo, title):
    """#2196: same match as duplicates(), read from the watchdog's gh cache (open + last closed issues) when it is fresh. None = cache stale, missing or without this repo."""
    import ghcache
    c = ghcache._usable(__import__("time").time())
    sec = ghcache._section(c, repo) if c else None
    if not sec or not sec.get("open_complete") or not (sec.get("open") or sec.get("closed")): return None
    t = title.strip().lower()
    return [{"number": i["number"], "title": i["title"], "state": str(i.get("state") or ("OPEN" if i in sec["open"] else "CLOSED")).upper()}
            for i in [*sec["open"], *sec["closed"]] if i["title"].strip().lower() == t]

_DRY_N = 0
def dry_report(kind, pl, title, body, head, dups, src="none"):
    """#2196: the one JSON object a dry run prints: a synthetic id (dry-0001 ... per run, never an issue number), what would be filed, and the duplicate check. Only GET calls ran."""
    global _DRY_N
    _DRY_N += 1
    d = {"id": f"dry-{_DRY_N:04d}", "kind": kind, "repo": pl["repo"], "project": pl["project"], "labels": pl["labels"],
         "payload": {"title": title, "body": body, **({"head": head or current_branch()} if kind == "pr" else {})}, "duplicates": dups, "duplicates_source": src}
    return json.loads(scrub.scrub(json.dumps(d, ensure_ascii=False)))

def main(argv=None):
    a = argparse.ArgumentParser(prog="file.py")
    a.add_argument("kind", choices=["issue", "pr", "question"])
    a.add_argument("--project"); a.add_argument("--path", action="append", default=[])
    a.add_argument("--title", required=True); a.add_argument("--body", default=""); a.add_argument("--label", action="append", default=[])
    a.add_argument("--head"); a.add_argument("--dry-run", action="store_true")
    a.add_argument("--round", help="question only (#1079): voice|story|screen|weekly-report, a judgment item for the owner round"); a.add_argument("--min", type=int, help="with --round: minutes it takes")
    a.add_argument("--why", default="", help="question only (#3399): one or two sentences: why he is asked")
    a.add_argument("--keep", default="", help="question only (#3399): money|secret|privacy|delete|account-click|merge-system|judgment; none = refused")
    a.add_argument("--owner-order", choices=["A", "B", "C"], help="issue only (#3359): lane of the owner order (A read-only, B owner script, C repo code); needs --quote")
    a.add_argument("--quote", default="", help="with --owner-order: the owner's words")
    o = a.parse_args(argv)
    if o.owner_order or o.quote:
        if o.kind != "issue" or not o.owner_order or not o.quote.strip(): print("--owner-order A|B|C needs --quote '<owner words>' and is only for `issue`", file=sys.stderr); return 2
        import owner_order
        o.label = [*o.label, owner_order.LABEL, *LANE_LABELS[o.owner_order]]
        o.body = (o.body + "\n\nOwner order (his words): " + o.quote.strip()).strip()
    if o.kind == "question":                              # #3399: the Owner load rule in code: no KEEP kind = no owner question
        import owner_why
        if owner_why.check(o.keep): print(owner_why.REFUSAL, file=sys.stderr); return 2
        o.body = (o.body + "\n\n" + "\n".join(owner_why.lines_he({"why": owner_why.plain(o.why), "why_you": owner_why.KEEP[o.keep]}))).strip()
    elif o.why or o.keep: print("--why / --keep are only for `question`", file=sys.stderr); return 2
    if o.round or o.min is not None:
        if o.kind != "question" or not o.round: print("--round KIND [--min N] is only for `question`", file=sys.stderr); return 2
        import owner_round
        try: o.body = (o.body + "\n\n" + owner_round.marker(o.round, o.min)).strip()
        except ValueError as e: print(e, file=sys.stderr); return 2
    proj, warn = resolve(o.project, o.path)
    if warn: print(warn, file=sys.stderr)
    pl = plan(o.kind, proj, o.title, o.body, o.label, o.head)
    if o.kind != "pr":
        src, d = "live", None
        if o.dry_run:
            d = cached_duplicates(pl["repo"], o.title)
            if d is not None: src = "cache"
        try:
            if d is None: d = duplicates(pl["repo"], o.title)
        except DuplicateCheckError as e:
            if o.dry_run: print(json.dumps({**dry_report(o.kind, pl, o.title, o.body, o.head, [], src), "duplicates_check": {"error": str(e)[:200]}}, ensure_ascii=False)); return 0
            print(f"duplicate check failed, nothing filed: {e}", file=sys.stderr); return 3
        if o.dry_run: print(json.dumps(dry_report(o.kind, pl, o.title, o.body, o.head, [{"number": i["number"], "state": i["state"]} for i in d], src), ensure_ascii=False)); return 0
        if d: print(f"duplicate of #{d[0]['number']} ({d[0]['state']}) in {pl['repo']}: comment there instead", file=sys.stderr); return 2
    if o.kind == "issue" and not o.dry_run:
        o.body, bl = add_blocked_by(pl["repo"], o.title, o.body)
        if bl: pl = plan(o.kind, proj, o.title, o.body, o.label, o.head); print(f"overlaps open {', '.join(f'#{n}' for n in bl)}: Blocked by added", file=sys.stderr)
    if o.dry_run: print(json.dumps(dry_report(o.kind, pl, o.title, o.body, o.head, []), ensure_ascii=False)); return 0
    r = gh(pl["cmd"], capture_output=True, text=True)
    if r.stdout: print(_url(r.stdout))
    if r.stderr: print(r.stderr, file=sys.stderr, end="")
    if o.owner_order and not r.returncode: return triage(pl["repo"], r.stdout, o.owner_order)
    if r.returncode or o.kind != "pr" or not pl["labels"]: return r.returncode
    try: n = json.loads(r.stdout)["number"]
    except (ValueError, KeyError, TypeError): print("PR created but its number is unreadable: labels not added", file=sys.stderr); return 4
    return gh(label_args(pl["repo"], n, pl["labels"]), capture_output=True, text=True).returncode

LANE_LABELS = {"A": ["review"], "B": ["manual"], "C": ["pack"]}    # #3359: the labels of each owner-order lane (owner_order.lane reads them back)

def eta_line(n):
    """eta.py's one line for issue n (it logs the ETA too)."""
    import eta, time
    issues = eta.load_issues(); now = time.time(); r = eta.eta(n, issues, eta.stats.read_events(), now); eta.log_eta(r, now)
    return eta.format_eta(r, now)

def split_eta(line):
    """'#n: today ~21:00 (basis)...' -> (eta text, basis); no data -> ('no time given', the line's reason)."""
    import re
    line = line.strip()
    m = re.match(r"#\d+: no data \((.*?)\) -> no time given(?: \[(.*?)\])?", line)
    if m: return "no time given", m.group(1) + ("; " + m.group(2) if m.group(2) else "")
    m = re.match(r"#\d+: (.*?) \((.*)\)(?:; separately.*)?$", line)
    return (m.group(1), m.group(2)) if m else ("no time given", line)

def triage(repo, out, lane):
    """#3359: after filing an owner order: eta.py, then the ONE triage message (owner_order.triage_line) as a comment on it."""
    import owner_order
    try: n = json.loads(out)["number"]
    except (ValueError, KeyError, TypeError): print("order filed but its number is unreadable: no triage message", file=sys.stderr); return 4
    try: eta_text, basis = split_eta(eta_line(n))
    except Exception as e: eta_text, basis = "no time given", f"eta.py failed: {str(e)[:120]}"
    msg = owner_order.triage_line(n, lane, eta_text, basis)
    c = gh(["api", "-X", "POST", f"repos/{repo}/issues/{n}/comments", *_fields(body=msg)], capture_output=True, text=True)
    print(msg); return c.returncode

def _url(out):
    try: return json.loads(out).get("html_url") or out.strip()
    except (ValueError, AttributeError): return out.strip()

if __name__ == "__main__": sys.exit(main())
