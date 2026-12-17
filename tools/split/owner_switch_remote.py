#!/usr/bin/env python3
"""#1635 (move end T3, plan 4b): OWNER script, agents never run it (#1486). Points `origin` of this PC's checkouts to the fresh INFRA repo
and keeps the old one as the read-only remote `old` (push URL disabled).
  python tools/split/owner_switch_remote.py --old OWNER/OLD --new OWNER/NEW [--path DIR ...] [--check]
Worktrees share the .git/config of their main checkout, so one path per checkout (default: the current directory).
Any unknown flag stops with exit 2 before any change. --check = dry run (changes nothing, #3366). Refuses, changing NOTHING for any path, when a path is not a git repo, has no `origin`, its origin is not the old repo, or an `old` remote
exists with another URL. A path already switched is reported and skipped. Every .git/config is copied to `config.bak-<time>` first; the
undo line is printed. No fetch happens here: run `git fetch origin` yourself after."""
import argparse, shutil, subprocess, sys, time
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

def plan(paths, old, new):
    """-> (steps, refusals). step = (path, 'switch'|'skip', origin_url, new_url, config_path, old_remote_exists)."""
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
            steps.append((p, "skip", url, url, cfg, False)); continue     # origin is already the new repo
        nu = slug_url(url, old, new)
        if not nu: bad.append(f"{p}: origin is not the old repo ({old})"); continue
        rc, oldurl = git(p, "config", "--get", "remote.old.url")
        if not rc and oldurl != url: bad.append(f"{p}: a remote `old` already exists with another URL"); continue
        steps.append((p, "switch", url, nu, cfg, not rc))
    return steps, bad

def main(argv=None, out=print):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0], allow_abbrev=False)
    ap.add_argument("--old", required=True); ap.add_argument("--new", required=True)
    ap.add_argument("--path", action="append"); ap.add_argument("--check", action="store_true", help="dry run: change nothing, print the plan")
    a = ap.parse_args(argv)
    steps, bad = plan(a.path or ["."], a.old, a.new)
    if bad:
        for b in bad: out("REFUSED: " + b)
        out("Nothing changed."); return 2
    stamp = time.strftime("%Y%m%d-%H%M%S")
    for p, act, url, nu, cfg, has_old in steps:
        if act == "skip": out(f"{p}: origin already points to {a.new}, skipped"); continue
        out(f"{'DRY RUN: ' if a.check else ''}{p}: origin {url} -> {nu}; old = {url} (push disabled)")
        if a.check: continue
        bak = cfg.with_name(f"config.bak-{stamp}"); shutil.copy2(cfg, bak)
        git(p, "remote", "set-url", "origin", nu)
        if not has_old: git(p, "remote", "add", "old", url)
        git(p, "remote", "set-url", "--push", "old", "DISABLED")
        out(f"  backup {bak}")
        out(f"  UNDO: copy {bak} over {cfg}")
    out("dry run: nothing was changed" if a.check else "done. Next: git fetch origin   (then `git branch -u origin/main main` if a branch lost its upstream)")
    return 0

if __name__ == "__main__": sys.exit(main())
