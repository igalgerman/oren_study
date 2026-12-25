#!/usr/bin/env python3
"""#5832: add a project to the factory with one command; `--check` = dry run, `--undo <name>` = take it back. How-to: docs/add-project.md.

  python3 tools/add_project.py <name> <owner/repo> [--test CMD] [--path PREFIX] [--checkout DIR] [--check]
  python3 tools/add_project.py --undo <name> [--check]

It checks the access, makes the labels, clones the checkout and appends one [project.<name>] block to projects.toml.
Exit: 0 done, 1 a GitHub step failed (nothing changed), 2 refused input, 3 no access (the owner's step is printed)."""
import argparse, json, os, re, sys, tomllib
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent / "runner"))
import projects as P, file as F, localcfg, repos, utf8run

APP_URL = "https://github.com/apps/claude/installations/select_target"
MARK = "# created_labels ="

def api(*args):
    """-> (ok, parsed JSON or None); every call goes through file.gh (the privacy scrub, the test guard)."""
    r = F.gh(["api", *args], capture_output=True, text=True)
    try: return r.returncode == 0, json.loads(r.stdout or "null")
    except ValueError: return False, None

def registry(): return Path(os.environ.get("PROJECTS_TOML") or P.REGISTRY)

def refuse(why, rc=2):
    print(f"refused, nothing changed: {why}", file=sys.stderr); return rc

def block(name, o, private, created):
    q = lambda v: json.dumps(v, ensure_ascii=False)
    lines = [f"[project.{name}]   # added by tools/add_project.py; undo: --undo {name}", f"repo = {q(o.repo)}", 'kind = "app"',
             f"private = {q(private)}", f"paths = [{q(o.path)}]", 'deploy = ""', f"test = {q(o.test)}", f'labels = ["pack", {q(P.tag(name))}]',
             'question_channel = "owner_q"', *([f"checkout = {q(o.checkout)}"] if o.checkout else []),
             f"{MARK} {' '.join(f'{r}={l}' for r, l in created)}".rstrip(), f"# end project {name}"]
    return "\n" + "\n".join(lines) + "\n"

def take_back(created, why):
    for r, l in created: api("-X", "DELETE", f"repos/{r}/labels/{l}")
    return refuse(why, 1)

def app_on(repo):
    """Is the Claude GitHub App on this repo? True / False, None = the list could not be read (it needs a user token)."""
    ok, d = api("user/installations?per_page=100")
    if not ok or not isinstance(d, dict): return None
    for i in d.get("installations", []):
        if "claude" not in str(i.get("app_slug")).lower() or str((i.get("account") or {}).get("login")).lower() != repo.split("/")[0].lower(): continue
        if i.get("repository_selection") == "all": return True
        ok, r = api(f"user/installations/{i['id']}/repositories?per_page=100")
        if not ok or not isinstance(r, dict): return None
        names = {x["full_name"].lower() for x in r.get("repositories", [])}
        return True if repo.lower() in names else None if r.get("total_count", 0) > len(names) else False
    return False

def add(name, o):
    reg = P.load()
    if not re.fullmatch(r"[a-z][a-z0-9-]{1,30}", name): return refuse(f"name {name!r}: small letters, digits and '-', starting with a letter")
    if name in reg["project"]: return refuse(f"project {name!r} exists already")
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", o.repo): return refuse(f"repo {o.repo!r}: write owner/name")
    taken = {p["repo"].lower(): n for n, p in reg["project"].items()} | {r.lower(): "the factory's own" for r in (repos.INFRA, repos.GAME) if r}
    if o.repo.lower() in taken: return refuse(f"repo {o.repo} is registered already ({taken[o.repo.lower()]}): one project per repo")
    o.path = o.path or f"{name}/"
    if not o.path.endswith("/"): o.path += "/"
    clash = [(n, x) for n, p in reg["project"].items() for x in p.get("paths", []) if x.startswith(o.path) or o.path.startswith(x)]
    if clash: return refuse(f"path {o.path!r} overlaps {clash[0][1]!r} of project {clash[0][0]!r}")
    ok, info = api(f"repos/{o.repo}")
    if not ok or not ((info or {}).get("permissions") or {}).get("push"):
        print(f"OWNER (yes/no): give the factory write access to {o.repo}? Yes = add it at {APP_URL} , then run this command again.")
        return refuse(f"no write access to {o.repo}", 3)
    if info.get("default_branch") != localcfg.load()["branch"]:
        return refuse(f"the default branch of {o.repo} is {info.get('default_branch')!r}; the factory works on {localcfg.load()['branch']!r} only: rename it there first")
    want = [(repos.INFRA, P.tag(name)), (o.repo, P.tag(name)), (o.repo, "pack")]
    missing = [(r, l) for r, l in want if not api(f"repos/{r}/labels/{l}")[0]]
    folder = repos.project_folder(o.repo, o.checkout)
    clone = "" if Path(folder).is_dir() else folder
    if o.check:
        for r, l in missing: print(f"would create label {l} in {r}")
        if clone: print(f"would clone {o.repo} into {clone}")
        print(f"would add to {registry().name}:{block(name, o, bool(info.get('private')), missing)}")
        return 0
    created = []
    for r, l in missing:
        if not api("-X", "POST", f"repos/{r}/labels", "-f", f"name={l}", "-f", "color=ededed")[0]:
            return take_back(created, f"label {l} not created in {r}")
        created.append((r, l))
    if clone and utf8run.run(["git", "clone", "-q", f"https://github.com/{o.repo}.git", clone], capture_output=True).returncode:
        return take_back(created, f"{o.repo} could not be cloned into {clone}")
    with registry().open("ab") as f: f.write(block(name, o, bool(info.get("private")), created).encode("utf-8"))
    tomllib.loads(registry().read_text(encoding="utf-8"))
    print(f"added project {name} ({o.repo}), labels made: {', '.join(l for _, l in created) or 'none'}")
    if not o.test: print("no test command: add it with --undo and a new add with --test, or edit `test` in projects.toml")
    on = app_on(o.repo)
    if on is False: print(f"OWNER (yes/no): put the Claude GitHub App on {o.repo}? Cloud workers need it: {APP_URL}")
    if on is None: print(f"the Claude GitHub App on {o.repo} could not be checked from here (recorded: All repositories, docs/agents/remote.md)")
    print(f"next: commit {registry().name} on a lane branch and open a PR (the runner reads it from main)")
    return 0

def undo(name, check):
    text = registry().read_bytes().decode("utf-8")
    m = re.search(rf"\n\[project\.{re.escape(name)}\]   # added by tools/add_project\.py.*?\n# end project {re.escape(name)}\n", text, re.S)
    if not m: return refuse(f"{name!r} was not added by this command")
    ok, open_ = api(f"repos/{repos.INFRA}/issues?labels={P.tag(name)}&state=open&per_page=1")
    if not ok: return refuse("the open tasks of the project could not be read", 1)
    if open_: return refuse(f"the project has open tasks (label {P.tag(name)}): close them first", 1)
    mark = re.search(rf"^{MARK}(.*)$", m[0], re.M)
    for item in (mark[1].split() if mark else []):
        r, l = item.split("=", 1)
        ok, used = api(f"repos/{r}/issues?labels={l}&state=all&per_page=1")
        if not ok or used: print(f"label {l} in {r} is in use (or unreadable): kept"); continue
        if check: print(f"would delete label {l} in {r}")
        elif not api("-X", "DELETE", f"repos/{r}/labels/{l}")[0]: print(f"label {l} in {r} not deleted (delete it by hand)")
    if check: print(f"would remove [project.{name}] from {registry().name}"); return 0
    registry().write_bytes((text[:m.start()] + text[m.end():]).encode("utf-8"))
    print(f"removed project {name}; its checkout folder is left as it is")
    return 0

def main(argv=None):
    a = argparse.ArgumentParser(prog="add_project.py", allow_abbrev=False)
    a.add_argument("name"); a.add_argument("repo", nargs="?", default="")
    a.add_argument("--undo", action="store_true"); a.add_argument("--check", action="store_true")
    a.add_argument("--test", default=""); a.add_argument("--path", default=""); a.add_argument("--checkout", default="")
    o = a.parse_args(argv)
    return undo(o.name, o.check) if o.undo else add(o.name, o)

if __name__ == "__main__": sys.exit(main())
