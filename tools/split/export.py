#!/usr/bin/env python3
"""#814: export the GAME tree from INFRA as clean commits, and the way back.
  export.py --dry-run               build the GAME tree in a temp folder from the ONE allowlist, verify it, print path counts only
  export.py --sync --game DIR       the next clean commit from INFRA main as a branch + PR in GAME (normal `tests` gate); no change = no commit
  export.py --back --game DIR       ONE PR in INFRA with what changed in GAME since the last sync (the way back)
  export.py --identity DIR          set the neutral git identity (repo level) of a GAME checkout
The last sync is the newest commit on GAME main whose message holds `Synced-From: <INFRA sha>` (the sync PR title/body carry it too);
--back reads the mirror's `.mirror-state` file first, like mirror.last_mirrored.
Never pushes to an existing main (#800). The one exception (#1370): the first import into an EMPTY GAME (the remote has no branch at all)
creates `main` itself (the first branch of an empty repo is its default branch), so mirror, tests and deploy find `main` with no owner step. Prints paths and counts only, never matched text."""
import argparse, json, os, re, shutil, subprocess, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import projects as _P   # #956: the repo name lives only in projects.toml
import os as _o, sys as _s; _s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); import utf8run   # #1111: one UTF-8 helper

GAME_REPO, INFRA_REPO = "igalgerman/learn-quest", _P.repo_for("infra")
TRAILER = "Synced-From: "

def gh_run(cmd, input=None):
    import scrub                                         # #783: the kid's name never reaches a GitHub write
    cmd, input = scrub.scrub_cmd(cmd, input)
    r = utf8run.run(cmd, capture_output=True, input=input)
    return r.returncode, (r.stdout or r.stderr)
RUN = gh_run          # tests swap in a fake gh

def head_sha(repo):
    rc, out = C.git(repo, "rev-parse", "HEAD", check=False)
    return out.strip() if rc == 0 else "nogit"

def verify_dir(tree):
    problems = C.verify_tree(tree)
    for p in problems: print("VERIFY FAIL " + p)
    return problems

def dry_run(src):
    tmp = Path(tempfile.mkdtemp(prefix="game-export-"))
    try:
        paths = C.build_tree(src, tmp)
        print(f"export: {len(paths)} paths " + json.dumps(C.counts(paths), sort_keys=True))
        bad = verify_dir(tmp)
        print("verify: " + (f"FAILED, {len(bad)} problems" if bad else "ok"))
        return 1 if bad else 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

def last_sync(game, ref="origin/main"):
    """(commit sha, INFRA sha) of the newest sync commit on `ref`, or (None, None)."""
    rc, out = C.git(game, "log", ref, "--format=%H%x00%B%x01", check=False)
    if rc: return None, None
    for chunk in out.split("\x01"):
        sha, _, body = chunk.strip().partition("\0")
        for line in body.splitlines():
            if line.startswith(TRAILER): return sha, line[len(TRAILER):].strip()
    return None, None

def changed_since(game, base, ref="origin/main"):
    """{path: status letter} of files that differ between `base` and `ref` (no rename detection)."""
    out = C.git(game, "diff", "--name-status", "--no-renames", base, ref)[1]
    return {l.split("\t", 1)[1]: l[0] for l in out.splitlines() if "\t" in l}

def open_pr(repo, title, head, base, body):
    rc, out = RUN(["gh", "api", f"repos/{repo}/pulls", "-f", f"title={title}", "-f", f"head={head}", "-f", f"base={base}", "-f", f"body={body}"])
    if rc: raise RuntimeError("could not open the PR: " + (out or "")[:200])
    try: return json.loads(out).get("html_url") or out.strip()
    except ValueError: return out.strip()

def push(repo, branch, first_import=False, replace=False):
    C.guard_branch(branch, first_import)
    # replace: a bot-owned mirror/<head> branch rebuilt from scratch (a replaced PR at the same head makes a new commit): overwrite it
    C.git(repo, "push", "-q", "-u", *(["--force"] if replace and branch.startswith("mirror/") else []), "origin", branch)

def fill(game, tree):
    """Make the working tree of `game` equal to `tree` (everything but .git replaced)."""
    for p in list(Path(game).iterdir()):
        if p.name == ".git": continue
        shutil.rmtree(p) if p.is_dir() else p.unlink()
    for d, _, fs in os.walk(tree):
        for f in fs:
            s = Path(d) / f; t = Path(game) / s.relative_to(tree)
            t.parent.mkdir(parents=True, exist_ok=True); shutil.copy2(s, t)   # keeps the file mode (#1369)

def sync(src, game, game_repo=GAME_REPO):
    src, game = Path(src), Path(game)
    if C.git(src, "rev-parse", "--abbrev-ref", "HEAD")[1].strip() != "main":
        print("sync: the source checkout is not on main (the export is made from INFRA main)"); return 2
    sha = head_sha(src)
    execs = C.exec_paths(src)                                       # #2050: the modes come from the INFRA index
    C.set_identity(game)
    tmp = Path(tempfile.mkdtemp(prefix="game-export-"))
    try:
        paths = C.build_tree(src, tmp)
        if verify_dir(tmp): print("sync: verify failed, nothing committed"); return 1
        C.git(game, "fetch", "-q", "origin", check=False)
        have_main = C.git(game, "rev-parse", "--verify", "-q", "origin/main", check=False)[0] == 0
        if not have_main:                                           # first import into the empty GAME (#1370: it creates main)
            rc, heads = C.git(game, "ls-remote", "--heads", "origin", check=False)
            if rc: print("sync: cannot read the GAME remote, nothing pushed"); return 2
            if heads.strip(): print("sync: GAME has branches but no main, nothing pushed (not an empty GAME)"); return 2
            C.guard_branch("main", first_import=True)
            C.git(game, "checkout", "-q", "--orphan", "main")
            fill(game, tmp)
            C.git(game, "add", "-A"); C.apply_exec(game, execs); C.commit(game, f"Import from INFRA {sha[:12]}\n\n{TRAILER}{sha}")
            push(game, "main", first_import=True)
            print(f"sync: first import, main created ({len(paths)} paths); next: game_settings.py --apply (protection first)")
            return 0
        base, _ = last_sync(game)
        br = f"sync/{sha[:12]}"
        C.guard_branch(br)
        C.git(game, "checkout", "-q", "-B", br, "origin/main")
        fill(game, tmp)
        C.git(game, "add", "-A"); C.apply_exec(game, execs)
        def leave():
            C.git(game, "reset", "-q", "--hard", "origin/main"); C.git(game, "checkout", "-q", "--detach"); C.git(game, "branch", "-qD", br, check=False)
        if C.git(game, "diff", "--cached", "--quiet", check=False)[0] == 0:
            leave(); print("sync: no change, no commit"); return 0
        mine = set(C.git(game, "diff", "--cached", "--name-only")[1].splitlines())
        if base:                                                    # never overwrite a GAME-side change that is not back in INFRA yet
            clash = sorted(set(changed_since(game, base)) & mine)
            if clash:
                leave(); print(f"sync: GAME has {len(clash)} changed file(s) that are not back in INFRA yet: run --back first"); return 3
        C.commit(game, f"Sync from INFRA {sha[:12]}\n\n{TRAILER}{sha}")
        push(game, br)
        url = open_pr(game_repo, f"Sync from INFRA {sha[:12]}", br, "main",
                      f"Clean export of the game tree from INFRA main ({len(mine)} files changed).\n\n{TRAILER}{sha}")
        print(f"sync: {len(mine)} files changed, PR {url}")
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

def infra_blobs(src, ref):
    """{GAME path: blob sha} of the exported part of INFRA at `ref`; None when INFRA does not have `ref`."""
    rc, out = C.git(src, "ls-tree", "-r", ref, check=False)
    if rc: return None
    d = {}
    for l in out.splitlines():
        meta, _, p = l.partition("\t"); g = C.to_game(p)
        if g: d[g] = meta.split()[2]
    return d

MIRROR_STATE = ".mirror-state"       # mirror.py STATE_FILE: the last mirrored INFRA sha, kept in GAME

def game_blobs(game, ref="origin/main"):
    """{path: blob sha} of GAME at `ref` without the mirror's state file."""
    d = {}
    for l in C.git(game, "ls-tree", "-r", ref)[1].splitlines():
        meta, _, p = l.partition("\t")
        if p != MIRROR_STATE: d[p] = meta.split()[2]
    return d

def synced(game, ref="origin/main"):
    """(GAME commit, INFRA sha) GAME was last brought up to, the same baseline as mirror.last_mirrored: the `.mirror-state` file first
    (it survives a squash that drops the trailer), else the newest `Synced-From:` trailer; (None, None) when GAME has neither."""
    rc, out = C.git(game, "show", f"{ref}:{MIRROR_STATE}", check=False)
    s = out.strip()
    if rc == 0 and re.fullmatch(r"[0-9a-f]{7,40}", s):
        return C.git(game, "log", "-1", "--format=%H", ref, "--", MIRROR_STATE)[1].strip(), s
    return last_sync(game, ref)

def back(src, game, infra_repo=INFRA_REPO):
    """#1373: the baseline is the INFRA tree at the synced commit (what GAME was built from), not the newest sync/mirror commit:
    a GAME-only commit made BEFORE a later mirrored commit is inside that commit's tree and would be left out by a plain diff.
    Everything GAME has that INFRA-at-that-commit does not is carried; when INFRA changed the same file since, it fails and names the commits.
    A listed file GAME does not have is a delete only when GAME history deleted it: a file listed after the import and never mirrored
    (the mirror sends changed files only) was never in GAME, so it is skipped, never deleted in INFRA."""
    src, game = Path(src), Path(game)
    C.git(game, "fetch", "-q", "origin", check=False)
    base, isha = synced(game)
    if not base: print("back: GAME has no sync commit yet, nothing to bring back"); return 2
    old = infra_blobs(src, isha)
    if old is None: print(f"back: INFRA does not have the synced commit {isha[:12]} (GAME commit {base[:12]}): cannot tell what is GAME-only, nothing brought back"); return 2
    now = infra_blobs(src, "main")
    if now is None: print("back: cannot read INFRA main, nothing brought back"); return 2
    new = game_blobs(game)
    todo, skipped, never = {}, 0, 0
    for p in sorted(set(old) | set(new)):
        if old.get(p) == new.get(p): continue
        t = C.to_infra(p)
        if not t: skipped += 1; continue
        if now.get(p) == new.get(p): continue                                           # INFRA main already equal = nothing to carry
        if p in new: todo[t] = (p, "M", ""); continue
        gone = C.git(game, "log", "-1", "--diff-filter=D", "--format=%H", "origin/main", "--", p)[1].strip()
        if gone: todo[t] = (p, "D", gone)                                                # GAME really deleted it (that commit is named)
        else: never += 1                                                                 # GAME never had it: not a GAME change
    if never: print(f"back: skipped {never} listed file(s) GAME never had (listed after the import, not mirrored yet)")
    if not todo: print(f"back: no change since the last sync ({skipped} outside the list)"); return 0
    clash = {}
    for p, _, gc in todo.values():
        if now.get(p) != old.get(p) and now.get(p) != new.get(p): clash[p] = gc or C.git(game, "log", "-1", "--format=%H", "origin/main", "--", p)[1].strip() or base
    if clash:
        for p, c in sorted(clash.items()): print(f"back: cannot carry {p} from GAME commit {c[:12]}: INFRA changed it after the synced commit {isha[:12]}")
        print(f"back: {len(clash)} file(s) clash, nothing brought back (merge or mirror them first)"); return 3
    if C.git(src, "status", "--porcelain")[1].strip(): print("back: the INFRA checkout has local changes, commit or stash them first"); return 2
    gsha = C.git(game, "rev-parse", "origin/main")[1].strip()
    prev = C.git(src, "rev-parse", "--abbrev-ref", "HEAD")[1].strip()
    br = f"{C.BACK_PREFIX}{gsha[:12]}"
    C.git(src, "checkout", "-q", "-b", br, "main")
    try:
        for t, (p, st, _) in todo.items():
            f = src / t
            if st == "D": f.unlink(missing_ok=True)
            else:
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_bytes(subprocess.run(["git", "-C", str(game), "show", f"origin/main:{p}"], capture_output=True, check=True, creationflags=C.NOWIN).stdout)
        C.git(src, "add", "-A")
        C.commit(src, f"Bring back GAME changes up to {gsha[:12]}", config=False)
        push(src, br)
        url = open_pr(infra_repo, f"Bring back GAME changes up to {gsha[:12]}", br, "main",
                      f"Way back (#814): {len(todo)} file(s) in GAME that INFRA at the synced commit {isha[:12]} does not have (#1373). The merge guard allows this branch.")
        print(f"back: {len(todo)} files, PR {url}")
        return 0
    finally:
        C.git(src, "checkout", "-q", prev)

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true"); g.add_argument("--sync", action="store_true")
    g.add_argument("--back", action="store_true"); g.add_argument("--identity", metavar="DIR")
    ap.add_argument("--src", default=str(C.ROOT), help="the INFRA checkout (default: this repo)")
    ap.add_argument("--game", help="the local GAME checkout")
    ap.add_argument("--game-repo", default=GAME_REPO); ap.add_argument("--infra-repo", default=INFRA_REPO)
    a = ap.parse_args(argv)
    if a.identity: C.set_identity(a.identity); print("neutral identity set"); return 0
    if a.dry_run: return dry_run(a.src)
    if not a.game: ap.error("--game DIR is required")
    return sync(a.src, a.game, a.game_repo) if a.sync else back(a.src, a.game, a.infra_repo)

if __name__ == "__main__":
    sys.exit(main())
