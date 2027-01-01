# The one GitHub write of owner script 2091 (#2230): start the deploy workflow on main.
# Kept apart on purpose: this module never reads play data (no play log, no read key); the POST body is only {"ref": "main"} (#786).
import os, subprocess, sys
from pathlib import Path

def gh_token():
    """GitHub token for the workflow dispatch: GH_TOKEN / GITHUB_TOKEN, else `gh auth token`, else ''."""
    for k in ("GH_TOKEN", "GITHUB_TOKEN"):
        if os.environ.get(k, "").strip(): return os.environ[k].strip()
    try: r = subprocess.run(["gh", "auth", "token"], capture_output=True, text=True, encoding="utf-8", timeout=20)
    except Exception: return ""
    return r.stdout.strip() if r.returncode == 0 else ""

def dispatch_deploy(http, workflow="deploy.yml", project="game"):
    """http(method, url, headers, body) -> (status, json). Start a workflow (default deploy.yml) on main of the repo of that project (the game: the repo that deploys it, repos.py). status 0 = no token / no answer."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    import projects
    if project == "game": sys.path.append(str(Path(__file__).resolve().parents[1] / "runner")); import repos; repo = repos.deploy_repo()
    else: repo = projects.repo_for(project)
    t = gh_token()
    if not t: return 0, None
    return http("POST", "https://api.github.com/repos/%s/actions/workflows/%s/dispatches" % (repo, workflow),
                {"Authorization": "Bearer " + t, "Accept": "application/vnd.github+json", "User-Agent": "owner-script-2091"}, {"ref": "main"})
