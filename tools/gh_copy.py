#!/usr/bin/env python3
"""Read tasks, PRs and comments from the shared copy (tools/runner/ghcopy.py) with git only: no GitHub API call, nothing of the owner login's hour.
  python3 tools/gh_copy.py show <n> [--repo NAME]                  one task or PR with its comments (JSON)
  python3 tools/gh_copy.py list [--state open|closed|merged] [--since ISO] [--repo NAME]    one JSON line each, without body and comments
  python3 tools/gh_copy.py path                                    fetch, print the folder: <repo name>/<n>.json and meta.json, for a script
Default repo: the task repo. The copy's age goes to stderr. Exit 3 = older than 15 minutes or no copy (the data, if any, is still printed); it never asks GitHub instead.
Not for merge gates or for who wrote something: read those live. Changed lines of a merged PR: `git show --numstat <merge_sha>`."""
import argparse, json, os, subprocess, sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
OLD_S = 900

def git(*a, cwd=None):
    p = subprocess.run(["git", *(["-C", str(cwd)] if cwd else []), *a], capture_output=True, text=True, encoding="utf-8", timeout=300,
                       creationflags=0x08000000 if os.name == "nt" else 0)
    if p.returncode: raise RuntimeError(f"git {a[0]}: {p.stderr.strip()[-200:]}")
    return p.stdout.strip()

def fetch(dest=None, url=None):
    """Bring the newest day's copy to dest -> its path. RuntimeError when there is none."""
    dest = Path(dest or os.environ.get("GH_COPY_DIR") or Path.home() / ".cache" / "gh-copy")
    url = url or git("remote", "get-url", "origin", cwd=HERE)
    refs = sorted(l.split()[1] for l in git("ls-remote", "--heads", url, "refs/heads/gh-copy/*").splitlines())
    if not refs: raise RuntimeError("no gh-copy branch")
    if not (dest / ".git").exists(): dest.mkdir(parents=True, exist_ok=True); git("init", "-q", cwd=dest)
    git("fetch", "-q", "--depth", "1", url, refs[-1], cwd=dest); git("checkout", "-q", "-f", "--detach", "FETCH_HEAD", cwd=dest)
    return dest

def meta(dest): return json.loads((Path(dest) / "meta.json").read_text(encoding="utf-8"))

def age_s(dest, now=None):
    at = datetime.fromisoformat(meta(dest)["read_at"].replace("Z", "+00:00"))
    return ((now or datetime.now(timezone.utc)) - at).total_seconds()

def load(dest, repo=None):
    """{number: {number, issue, pr, comments, events}} of one repo (short name; default the task repo). `comments` holds only those changed since meta["since"]; the full count is issue["comments_total"].
    A number GitHub gave only a comment or an event for (deleted, moved) is left out."""
    d = Path(dest) / (repo or meta(dest)["repos"][0]).split("/")[-1]
    all_ = {int(f.stem): json.loads(f.read_text(encoding="utf-8")) for f in d.glob("*.json")}
    return {n: x for n, x in all_.items() if "issue" in x}

def rows(items, state=None, since=None):
    for n in sorted(items):
        d = items[n]; i = d["issue"]
        if state == "merged" and not (d.get("pr") or {}).get("merged_at"): continue
        if state in ("open", "closed") and i["state"] != state: continue
        if since and i["updated_at"] < since: continue
        yield {"number": n, **{k: v for k, v in i.items() if k != "body"}, **(d.get("pr") or {})}

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("what", choices=("show", "list", "path")); ap.add_argument("n", nargs="?", type=int)
    ap.add_argument("--repo"); ap.add_argument("--state", choices=("open", "closed", "merged")); ap.add_argument("--since"); ap.add_argument("--url"); ap.add_argument("--dir")
    a = ap.parse_args(argv)
    if a.what == "show" and a.n is None: ap.error("show needs a number")
    try: dest = fetch(a.dir, a.url)
    except (RuntimeError, OSError, subprocess.TimeoutExpired) as e: print(f"gh_copy: no copy: {e}", file=sys.stderr); return 3
    m, old = meta(dest), age_s(dest)
    print(f"gh_copy: read {m['read_at']} ({old / 60:.0f} min ago), complete since {m['since']}" + (" - OLD, the writer may be down" if old > OLD_S else ""), file=sys.stderr)
    if a.what == "path": print(dest)
    elif a.what == "list":
        for r in rows(load(dest, a.repo), a.state, a.since): print(json.dumps(r, ensure_ascii=False))
    else:
        d = load(dest, a.repo).get(a.n)
        if d is None: print(f"gh_copy: #{a.n} is not in the copy (closed and unchanged since {m['since']}?)", file=sys.stderr); return 1
        name = next((r for r in m["repos"] if r.split("/")[-1] == (a.repo or m["repos"][0]).split("/")[-1]), "")
        here, total = len(d.get("comments", [])), d["issue"].get("comments_total")
        print(f"gh_copy: {here} of {'?' if total is None else total} comments" + (", older ones only on GitHub" if total is None or here < total else "")
              + f"; label and close events since {(m.get('events_since') or {}).get(name) or '?: still filling'}", file=sys.stderr)
        print(json.dumps(d, ensure_ascii=False, indent=1))
    return 3 if old > OLD_S else 0

if __name__ == "__main__":
    try: rc = main(); sys.stdout.flush()
    except BrokenPipeError: os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno()); rc = 0      # `list | head`: the reader has enough
    sys.exit(rc)
