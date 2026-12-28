#!/usr/bin/env python3
"""#1635 (move end T3, plan 4b): OWNER script (#1486): agents run it only via tools/runner/script_gate.py after an independent Opus approver (#4666, owner order in PR 4661)
approves (#2422); a script the gate refuses stays an owner to-do card. Points `origin` of this PC's checkouts to the fresh INFRA repo
and keeps the old one as the read-only remote `old` (push URL disabled).
  python tools/split/owner_switch_remote.py --old OWNER/OLD --new OWNER/NEW [--path DIR ...] [--check]
Worktrees share the .git/config of their main checkout, so one path per checkout (default: the current directory).
Any unknown flag stops with exit 2 before any change. --check = dry run (changes nothing, #3366). Refuses, changing NOTHING for any path, when a path is not a git repo, has no `origin`, or its origin is not the old repo
exists with another URL (#3978: that remote is KEPT, renamed to old-prev, old-prev2 ...; no URL is lost). Refuses when the NEW repo does not exist, or has no `main` branch, or gh cannot read it (#5682). A path already switched is reported and skipped. Every .git/config is copied to `config.bak-<time>` first; the
undo line is printed. No fetch happens here: run `git fetch origin` yourself after."""
import argparse, json, shutil, subprocess, sys, time
from pathlib import Path
import os as _o, sys as _s; _s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); import utf8run   # #1111: one UTF-8 helper

def git(path, *args):
    r = utf8run.run(["git", "-C", str(path), *args], capture_output=True)
    return r.returncode, r.stdout.strip()

def slug_url(url, old, new):
    """The same URL form (https / ssh, with or without .git) with the repo slug swapped; '' when `old` is not the repo of the URL."""
    low, o = url.lower(), old.lower()
    i = low.rfind(o)
    if i < 0 or low[i + len(o):] not in ("", ".git", "/") or (i and low[i - 1] not in "/:"): return ""
    return url[:i] + new + url[i + len(o):]

def _read(path):
    try: r = utf8run.run(["gh", "api", path], capture_output=True)
    except OSError as e: return 1, str(e)          # no gh on this machine: the same as "cannot read"
    return r.returncode, r.stdout
READ = _read        # tests swap in a fake

def new_repo_problem(slug):
    """'' when the new repo can be read and has a `main` branch, else the one reason to refuse (#5682)."""
    if READ(f"repos/{slug}")[0]: return f"{slug} does not exist (or gh cannot read it): create it first"
    rc, text = READ(f"repos/{slug}/branches/main")
    try: name = "" if rc else json.loads(text).get("name")
    except (ValueError, AttributeError): name = ""
    return "" if name == "main" else f"{slug} has no `main` branch (or gh cannot read it): do the first import, then run again"       # a renamed branch answers with its new name

def free_name(path, base):
    """#3978: 'old-prev', else 'old-prev2', ... : a remote name not used yet."""
    n = 1
    while True:
        name = base if n == 1 else f"{base}{n}"
        if git(path, "config", "--get", f"remote.{name}.url")[0]: return name
        n += 1

def plan(paths, old, new):
    """-> (steps, refusals). step = (path, 'switch'|'skip', origin_url, new_url, config_path, old_remote_exists, kept_name)
    kept_name = the new name of an existing `old` remote with another URL ('' when none)."""
    steps, bad, seen = [], [], set()
    for p in paths:
        rc, common = git(p, "rev-parse", "--git-common-dir")
        if rc: bad.append(f"{p}: not a git checkout"); continue
        cfg = (Path(p) / common).resolve() / "config"
        if cfg in seen: continue          # a worktree shares its checkout's .git/config: switch and back it up once
        seen.add(cfg)
        rc, url = git(p, "config", "--get", "remote.origin.url")
        if rc: bad.append(f"{p}: no `origin` remote"); continue
        if slug_url(url, new, new):
            steps.append((p, "skip", url, url, cfg, False, "")); continue     # origin is already the new repo
        nu = slug_url(url, old, new)
        if not nu: bad.append(f"{p}: origin is not the old repo ({old})"); continue
        rc, oldurl = git(p, "config", "--get", "remote.old.url")
        kept = free_name(p, "old-prev") if (not rc and oldurl != url) else ""
        steps.append((p, "switch", url, nu, cfg, not rc and not kept, kept))
    return steps, bad

def main(argv=None, out=print):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0], allow_abbrev=False)
    ap.add_argument("--old", required=True); ap.add_argument("--new", required=True)
    ap.add_argument("--path", action="append"); ap.add_argument("--check", action="store_true", help="dry run: change nothing, print the plan")
    a = ap.parse_args(argv)
    steps, bad = plan(a.path or ["."], a.old, a.new)
    if not bad: bad = [w for w in [new_repo_problem(a.new)] if w]
    if bad:
        for b in bad: out("REFUSED: " + b)
        out("Nothing changed."); return 2
    stamp = time.strftime("%Y%m%d-%H%M%S")
    for p, act, url, nu, cfg, has_old, kept in steps:
        if act == "skip": out(f"{p}: origin already points to {a.new}, skipped"); continue
        out(f"{'DRY RUN: ' if a.check else ''}{p}: origin {url} -> {nu}; old = {url} (push disabled)" + (f"; the existing remote `old` is kept as `{kept}`" if kept else ""))
        if a.check: continue
        bak = cfg.with_name(f"config.bak-{stamp}"); shutil.copy2(cfg, bak)
        if kept: git(p, "remote", "rename", "old", kept)
        git(p, "remote", "set-url", "origin", nu)
        if not has_old: git(p, "remote", "add", "old", url)
        git(p, "remote", "set-url", "--push", "old", "DISABLED")
        out(f"  backup {bak}")
        out(f"  UNDO: copy {bak} over {cfg}")
    out("dry run: nothing was changed" if a.check else "done. Next: git fetch origin   (then `git branch -u origin/main main` if a branch lost its upstream)")
    return 0

if __name__ == "__main__": sys.exit(main())
