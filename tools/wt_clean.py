"""#878 stale `wt-*` folders: folders next to the lane worktrees that git no longer knows (not in `git worktree list`).
  python3 tools/wt_clean.py [--root DIR] [--checkout DIR]            list them, each CLEAN or KEPT (why); changes nothing
  python3 tools/wt_clean.py --apply                                  delete ONLY the clean ones, then `git worktree prune`
CLEAN = nothing modified in the last 24 h, and every git repo in the folder (the folder itself or one nested in it) has no uncommitted or
untracked files and nothing from HEAD or a local ref (branch, tag, stash) missing on the remotes (git must be able to say so). No `.git` anywhere = CLEAN.
Registered worktrees are never touched. A `node_modules` junction / symlink is taken off alone, never followed (the real modules stay).
Default --root = the folder of config.toml `worktree_prefix`; --checkout = this checkout (where `git worktree list` runs)."""
import argparse, os, shutil, stat, subprocess, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import utf8run

HERE = Path(__file__).resolve().parent
RECENT_S = 24 * 3600

def _norm(p): return os.path.normcase(os.path.realpath(str(p)))

def git(checkout, *args):
    """-> (rc, text). Injected in the tests."""
    try:
        p = utf8run.run(["git", "-C", str(checkout), *args], capture_output=True, timeout=120)
        return p.returncode, (p.stdout or "") + ("" if p.returncode == 0 else (p.stderr or ""))
    except (OSError, subprocess.SubprocessError) as e: return 1, str(e)

def registered(checkout, run=git):
    rc, out = run(checkout, "worktree", "list", "--porcelain")
    if rc: raise RuntimeError(f"git worktree list failed: {out.strip()[:200]}")
    return {_norm(l[9:].strip()) for l in out.splitlines() if l.startswith("worktree ")}

def newest_mtime(d):
    """Newest modification time under d (the folder itself included); .git and node_modules are not walked, links are not followed."""
    best = os.lstat(d).st_mtime
    for base, dirs, files in os.walk(d):
        dirs[:] = [x for x in dirs if x not in (".git", "node_modules") and not os.path.islink(os.path.join(base, x))]
        for n in dirs + files:
            try: best = max(best, os.lstat(os.path.join(base, n)).st_mtime)
            except OSError: pass
    return best

def bare(dirs, files): return "HEAD" in files and "objects" in dirs and "refs" in dirs

def repos(d):
    """Every folder under d (d included) that holds a `.git` or is a bare repo (#5260); node_modules and links are not walked. An unreadable folder raises OSError."""
    def fail(e): raise e
    for base, dirs, files in os.walk(d, onerror=fail):
        if ".git" in dirs or ".git" in files or bare(dirs, files): yield Path(base)
        dirs[:] = [x for x in dirs if x not in (".git", "node_modules") and not os.path.islink(os.path.join(base, x))]

def verdict(d, now, run=git):
    """-> (clean bool, reason). Never raises."""
    d = Path(d)
    try:
        age = now - newest_mtime(d)
        if age < RECENT_S: return False, f"modified {age / 3600:.1f} h ago"
        for r in repos(d):
            if not (r / ".git").exists(): return False, "holds a bare repo"      # its branches are its own: git cannot say what is pushed
            # explicit flags: a repo / global setting (status.showUntrackedFiles=no) must not hide local-only files
            rc, st = run(r, "status", "--porcelain", "--untracked-files=normal", "--ignore-submodules=none")
            if rc: return False, "git cannot read it: " + st.strip()[:80]
            if st.strip(): return False, "uncommitted changes"
            rc, un = run(r, "log", "--all", "--not", "--remotes", "--oneline", "-1")   # #5483: --all = HEAD (also detached), branches, tags, stash
            if rc: return False, "git cannot read it: " + un.strip()[:80]
            if un.strip(): return False, "unpushed commits"
        return True, "clean"
    except OSError as e: return False, f"unreadable: {e}"

def only_copy_note(d, run=git):
    """#5644: what a CLEAN folder may hold that exists nowhere else, so the list does not read as safe to delete unseen. "" = nothing seen."""
    repo = False
    for base, dirs, files in os.walk(d):
        if ".git" in dirs or ".git" in files:
            repo = True
            rc, st = run(Path(base), "status", "--porcelain", "--ignored")
            left = [l[3:].rstrip("/").split("/")[-1] for l in st.splitlines() if l.startswith("!! ")]
            if rc or any(n not in ("node_modules", "__pycache__") for n in left): return "holds git-ignored files"
        dirs[:] = [x for x in dirs if x not in (".git", "node_modules") and not os.path.islink(os.path.join(base, x))]
    if not repo and any(files for _, _, files in os.walk(d)): return "no git repo, holds files"
    return ""

def stale(root, checkout, run=git):
    """-> sorted wt-* folders under root that are not registered worktrees."""
    reg = registered(checkout, run)
    return sorted(p for p in Path(root).glob("wt-*") if p.is_dir() and not p.is_symlink() and _norm(p) not in reg)

def remove(d):
    """Take a node_modules junction/symlink off alone first (never follow it), then delete the folder."""
    for nm in Path(d).rglob("node_modules"):
        if nm.is_symlink() or getattr(os.path, "isjunction", lambda p: False)(nm):
            try: os.rmdir(nm) if os.name == "nt" else nm.unlink()
            except OSError: return False
    def retry(fn, p, exc):      # #5260: Windows refuses to delete a read-only file (git's object files): clear the flag, once more
        if not isinstance(exc, PermissionError) or fn not in (os.unlink, os.rmdir): raise exc
        os.chmod(p, stat.S_IWRITE); fn(p)
    shutil.rmtree(d, onexc=retry)
    return not Path(d).exists()

def default_root():
    try:
        if str(HERE / "runner") not in sys.path: sys.path.append(str(HERE / "runner"))
        import localcfg   # #1837: config.toml + the owner's config.local.toml
        pre = localcfg.load(HERE / "runner").get("worktree_prefix", "")
        if pre: return Path(pre).parent
    except Exception: pass
    return HERE.parent.parent

def main(argv=None, now=None, run=git, out=print):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root"); ap.add_argument("--checkout"); ap.add_argument("--apply", action="store_true")
    a = ap.parse_args(argv)                           # unknown flag -> exit 2
    root, checkout, now = Path(a.root or default_root()), Path(a.checkout or HERE.parent), now or time.time()
    try: rows = [(d, *verdict(d, now, run)) for d in stale(root, checkout, run)]
    except RuntimeError as e: out(f"ERROR: {e}"); return 1
    for d, ok, why in rows: out(f"{'CLEAN' if ok else 'KEPT '} {d.name}  ({ok and only_copy_note(d, run) or why})")
    clean = [d for d, ok, _ in rows if ok]
    out(f"{len(rows)} stale wt-* folder(s): {len(clean)} clean, {len(rows) - len(clean)} kept")
    if not a.apply: out("list only; add --apply to delete the clean ones" if clean else "nothing to delete"); return 0
    gone = 0
    for d in clean:
        try: ok, err = remove(d), ""
        except OSError as e: ok, err = False, f": {e}"   # one folder that cannot go must not stop the others
        if ok: gone += 1; out(f"deleted {d.name}")
        else: out(f"could not delete {d.name}{err}")
    rc, txt = run(checkout, "worktree", "prune")
    out(f"deleted {gone}; git worktree prune " + ("done" if rc == 0 else f"failed: {txt.strip()[:100]}"))
    return 0 if gone == len(clean) and rc == 0 else 1

if __name__ == "__main__": sys.exit(main())
