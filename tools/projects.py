"""#956: project registry reader. The only code that knows which repo belongs to which project (data: projects.toml).
Path -> project: longest matching prefix in `paths`; unknown -> the `default` project + a warning."""
import os, sys, tomllib
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
REGISTRY = Path(os.environ.get("PROJECTS_TOML") or ROOT / "projects.toml")   # tests point this at a dummy registry

def local_path():
    """#3710: the private registry: env PROJECTS_LOCAL_TOML, else `projects.local.toml` in the private home folder. A test that
    sets PROJECTS_TOML (a dummy registry) gets no home file unless it also names a local one."""
    env = os.environ.get("PROJECTS_LOCAL_TOML")
    if env: return Path(env)
    if os.environ.get("PROJECTS_TOML"): return None
    import playlog                                     # its HOME is the private data folder (one definition of it)
    return playlog.HOME / "projects.local.toml"

def load(path=None, local="auto"):
    """The registry. `path` given = exactly that file (no private merge unless `local` names one). Without a path the private file
    (see local_path) is merged over projects.toml: its [project.<name>] blocks add projects or add/override fields; `default` stays."""
    reg = tomllib.loads(Path(path or os.environ.get("PROJECTS_TOML") or REGISTRY).read_text(encoding="utf-8"))
    lp = (local_path() if path is None else None) if local == "auto" else local
    if lp and Path(lp).is_file():
        loc = tomllib.loads(Path(lp).read_text(encoding="utf-8"))
        for name, pr in (loc.get("project") or {}).items():
            reg.setdefault("project", {}).setdefault(name, {}).update(pr)
    return reg

def checkout(name, reg=None):
    """#3710: the project's local folder (a cloud session start needs it); '' = none."""
    return get(name, reg).get("checkout") or ""

def owner_only(name, reg=None):
    """#3710: extra paths of the project's repo that stay owner-only; [] = none."""
    return list(get(name, reg).get("owner_only") or [])

def projects(reg=None):
    return (reg or load())["project"]

def get(name, reg=None):
    reg = reg or load()
    if name not in reg["project"]: raise KeyError(f"unknown project {name!r}; known: {', '.join(reg['project'])}")
    return reg["project"][name]

def repo_for(name, reg=None):
    return get(name, reg)["repo"]

def code_repo(name, reg=None):
    """#796: the repo that holds the project's code: PRs, the deploy workflow, Actions variables. `repo_for` stays the repo of its tasks; the same one when no `code_repo` is set."""
    p = get(name, reg)
    return p.get("code_repo") or p["repo"]

def tag(name):
    """#5832: the label that marks a backlog task of project `name`."""
    return f"project:{name}"

def added(reg=None):
    """#5832: the projects whose tasks carry their own `project:<name>` label (tools/add_project.py): their tasks live in the default
    project's repo (the one backlog the runner reads), their PRs in their own repo."""
    return {n: p for n, p in projects(reg).items() if tag(n) in p.get("labels", [])}

def issue_repo(name, reg=None):
    """#5832: the repo where an issue of project `name` is filed."""
    reg = reg or load()
    return repo_for(reg["default"] if name in added(reg) else name, reg)

def project_for_path(path, reg=None, warn=None):
    """-> (project name, warning or ''). Absolute paths are taken relative to the repo root."""
    reg = reg or load()
    p = Path(path)
    if p.is_absolute():
        try: p = p.relative_to(ROOT)
        except ValueError: pass
    s = p.as_posix().lstrip("./") if str(path).startswith("./") else p.as_posix()
    best, blen = None, -1
    for name, pr in reg["project"].items():
        for pre in pr.get("paths", []):
            if (s + "/").startswith(pre) or s.startswith(pre):
                if len(pre) > blen: best, blen = name, len(pre)
    if best: return best, ""
    msg = f"warning: path {path!r} is under no project in projects.toml; using the default project {reg['default']!r}"
    (warn or (lambda m: print(m, file=sys.stderr)))(msg)
    return reg["default"], msg

if __name__ == "__main__":
    for n, p in projects().items(): print(n, p["repo"], p["kind"])
