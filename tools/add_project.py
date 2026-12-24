#!/usr/bin/env python3
"""#5832: add a project to the factory with one command; `--check` = dry run, `--undo <name>` = take it back. How-to: docs/add-project.md.

  python3 tools/add_project.py <name> <owner/repo> [--test CMD] [--path PREFIX] [--kind app|game|infra] [--checkout DIR] [--check]
  python3 tools/add_project.py --undo <name> [--check]

It checks the access, makes the labels, clones the checkout and appends one [project.<name>] block to projects.toml.
Exit: 0 done, 1 a GitHub step failed (nothing changed), 2 refused input, 3 no access (the owner's step is printed)."""
import argparse, json, os, re, sys, tomllib
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent / "runner"))
import projects as P, file as F, repos, utf8run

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
    lines = [f"[project.{name}]   # added by tools/add_project.py; undo: --undo {name}", f"repo = {q(o.repo)}", f"kind = {q(o.kind)}",
             f"private = {q(private)}", f"paths = [{q(o.path)}]", 'deploy = ""', f"test = {q(o.test)}", f'labels = ["pack", {q(P.tag(name))}]',
             'question_channel = "owner_q"', *([f"checkout = {q(o.checkout)}"] if o.checkout else []),
             f"{MARK} {' '.join(f'{r}={l}' for r, l in created)}".rstrip(), f"# end project {name}"]
    return "\n" + "\n".join(lines) + "\n"

def add(name, o):
    reg = P.load()
    if not re.fullmatch(r"[a-z][a-z0-9-]{1,30}", name): return refuse(f"name {name!r}: small letters, digits and '-', starting with a letter")
    if name in reg["project"]: return refuse(f"project {name!r} exists already")
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", o.repo): return refuse(f"repo {o.repo!r}: write owner/name")
    o.path = o.path or f"{name}/"
    if not o.path.endswith("/"): o.path += "/"
    clash = [(n, x) for n, p in reg["project"].items() for x in p.get("paths", []) if x.startswith(o.path) or o.path.startswith(x)]
    if clash: return refuse(f"path {o.path!r} overlaps {clash[0][1]!r} of project {clash[0][0]!r}")
    ok, info = api(f"repos/{o.repo}")
    if not ok or not ((info or {}).get("permissions") or {}).get("push"):
        print(f"OWNER (yes/no): give the factory write access to {o.repo}? Yes = add it at {APP_URL} , then run this command again.")
        return refuse(f"no write access to {o.repo}", 3)
    want = [(repos.INFRA, P.tag(name)), *([(o.repo, P.tag(name)), (o.repo, "pack")] if o.repo != repos.INFRA else [])]
    missing = [(r, l) for r, l in want if not api(f"repos/{r}/labels/{l}")[0]]
    clone = ""
    if o.repo not in (repos.INFRA, repos.GAME):
        folder = repos.project_folder(o.repo, o.checkout)
        if not Path(folder).is_dir(): clone = folder
    if o.check:
        for r, l in missing: print(f"would create label {l} in {r}")
        if clone: print(f"would clone {o.repo} into {clone}")
        print(f"would add to {registry().name}:{block(name, o, bool(info.get('private')), missing)}")
        return 0
    created = []
    for r, l in missing:
        if not api("-X", "POST", f"repos/{r}/labels", "-f", f"name={l}", "-f", "color=ededed")[0]:
            for r2, l2 in created: api("-X", "DELETE", f"repos/{r2}/labels/{l2}")
            return refuse(f"label {l} not created in {r}", 1)
        created.append((r, l))
    with registry().open("ab") as f: f.write(block(name, o, bool(info.get("private")), created).encode("utf-8"))
    tomllib.loads(registry().read_text(encoding="utf-8"))
    print(f"added project {name} ({o.repo}), labels made: {', '.join(l for _, l in created) or 'none'}")
    if clone:
        url = f"https://github.com/{o.repo}.git"
        if utf8run.run(["git", "clone", "-q", url, clone], capture_output=True).returncode:
            print(f"checkout not cloned; run: git clone {url} {clone}")
    if not o.test: print("no test command: add it with --undo and a new add with --test, or edit `test` in projects.toml")
    if o.repo != repos.INFRA:
        print(f"OWNER (yes/no): is the Claude GitHub App on {o.repo}? Cloud workers need it: {APP_URL}")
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
    a.add_argument("--kind", choices=["app", "game", "infra"], default="app")
    o = a.parse_args(argv)
    return undo(o.name, o.check) if o.undo else add(o.name, o)

if __name__ == "__main__": sys.exit(main())
