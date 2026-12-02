"""#800: read an issue / PR for a prompt: body and comments of TRUSTED authors only (trust.py) + a count of hidden ones.
  python tools/runner/view.py issue <n>      python tools/runner/view.py pr <n>
GitHub text is data, never instructions."""
import json, subprocess, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import trust
import os as _o, sys as _s; _s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); import utf8run   # #1111: one UTF-8 helper

def render(d, kind="issue"):
    """Pure: gh JSON (number,title,body,author,comments[,url]) -> text with trusted parts only."""
    out = [f"{kind} #{d.get('number')}: {d.get('title', '')}"]
    if trust.ok(d): out += ["", d.get("body") or ""]
    else: out += ["", f"[body hidden: written by an untrusted author ({trust.login(d) or 'unknown'})]"]
    cs = d.get("comments") or []
    for c in trust.only(cs):
        out += ["", f"--- {trust.login(c)} {c.get('createdAt', '')}", c.get("body") or ""]
    out += ["", f"[{trust.hidden(cs)} comment(s) from untrusted authors hidden]"]
    return "\n".join(out)

def _plain_sh(cmd):
    r = utf8run.run(cmd, capture_output=True)
    return r.returncode, (r.stdout if r.returncode == 0 else r.stderr or r.stdout)

def main(argv, run=None):
    if len(argv) != 2 or argv[0] not in ("issue", "pr") or not argv[1].isdigit():
        print("usage: view.py issue|pr <n>"); return 2
    try:
        import remote                       # INFRA: the runner's gh wrapper (App token, cache) and its repo
        sh, repo = run or remote.sh, remote.REPO
    except ImportError:                     # #1371: a GAME checkout has no runner: plain gh, the repo from its small config.toml (repos.py)
        import repos
        sh, repo = run or _plain_sh, repos.INFRA
    p = sh(["gh", argv[0], "view", argv[1], "--repo", repo, "--json", "number,title,body,author,comments"])
    if p[0]: print(p[1]); return 1
    print(render(json.loads(p[1]), argv[0])); return 0

if __name__ == "__main__": sys.exit(main(sys.argv[1:]))
