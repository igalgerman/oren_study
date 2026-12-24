"""#4727: a review/fix terminal of a cloud lane must not start in a lane worktree folder that is gone (spawn_failed, os error 267).
wt_guard.ensure() recreates the folder from the PR branch (git worktree add) and logs it; when that fails the review uses the checkout (#2950),
a fix gets None (the caller stops BLOCKED, never a fix in the owner's checkout). Real git in a temp folder, no network.
Run: python3 tools/runner/test_4727_missing_wt.py"""
import os, sys, tempfile, subprocess, shutil
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import wt_guard

def sh(*a, cwd): return subprocess.run(list(a), cwd=cwd, capture_output=True, text=True, check=True).stdout
def git_in(root):
    def git(args, cwd=None):
        p = subprocess.run(["git", *args], cwd=cwd or root, capture_output=True, text=True)
        return p.returncode, p.stdout + p.stderr
    return git

tmp = Path(tempfile.mkdtemp(prefix="t4727-"))
try:
    origin, root = tmp / "origin.git", tmp / "checkout"
    sh("git", "init", "-q", "--bare", "-b", "main", str(origin), cwd=tmp)
    sh("git", "clone", "-q", str(origin), str(root), cwd=tmp)
    for k, v in (("user.email", "t@example.com"), ("user.name", "t")): sh("git", "config", k, v, cwd=root)
    (root / "a.txt").write_text("main\n"); sh("git", "add", ".", cwd=root); sh("git", "commit", "-qm", "m", cwd=root); sh("git", "push", "-q", "origin", "HEAD:main", cwd=root)
    sh("git", "checkout", "-qb", "lane/7", cwd=root); (root / "a.txt").write_text("lane work\n"); sh("git", "commit", "-qam", "w", cwd=root)
    sh("git", "push", "-q", "origin", "lane/7", cwd=root); sh("git", "checkout", "-q", "main", cwd=root); sh("git", "branch", "-qD", "lane/7", cwd=root)
    logs = []; log = logs.append

    # 1. a folder that exists is used as it is, nothing logged
    here = tmp / "exists"; here.mkdir()
    assert wt_guard.ensure(here, "lane/7", git_in(root), root, log) == str(here) and logs == []

    # 2. the lane folder is gone (cloud lane, cleaned): recreated from the PR branch, on that branch with its work, and logged; the review starts there
    wt = tmp / "wt-7"
    got = wt_guard.ensure(wt, "lane/7", git_in(root), root, log)
    assert got == str(wt) and wt.is_dir(), got
    assert (wt / "a.txt").read_text() == "lane work\n", "the worktree holds the PR branch's work"
    assert sh("git", "rev-parse", "--abbrev-ref", "HEAD", cwd=wt).strip() == "lane/7", "on the branch, so a fix worker can commit and push"
    assert any("#4727" in l and "recreated" in l for l in logs), logs

    # 3. removed again by hand (the folder only; git still lists it): recreated again (prune first)
    shutil.rmtree(wt); logs.clear()
    assert wt_guard.ensure(wt, "lane/7", git_in(root), root, log) == str(wt) and (wt / "a.txt").is_file(), logs

    # 4. cannot be recreated (no such branch): a review falls back to the checkout, a fix gets None; both logged
    gone = tmp / "wt-8"; logs.clear()
    assert wt_guard.ensure(gone, "lane/8", git_in(root), root, log) == str(root), "review: uses the checkout (#2950)"
    assert wt_guard.ensure(gone, "lane/8", git_in(root), None, log) is None, "fix: never in the checkout"
    assert not gone.exists() and len([l for l in logs if "#4727" in l]) == 2, logs

    # 5. the runner's own seam: a review start with a missing lane folder gets the recreated folder (the terminal starts there); a fix that
    #    cannot get one stops BLOCKED
    os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-4727-"); os.environ["OREN_TEST"] = "1"; sys.argv.append("--dry-run")
    import runner as R
    R.ROOT, R.REMOTE = root, "origin"; R.branch_of = lambda n: f"lane/{n}"; R.gitid.set_email = lambda *a, **k: None
    rlog = tmp / "run.log"; wt9 = tmp / "wt-9"
    sh("git", "push", "-q", "origin", "origin/lane/7:refs/heads/lane/9", cwd=root)
    assert R.lane_cwd(9, wt9, rlog) == str(wt9) and (wt9 / "a.txt").is_file(), "the review starts in the recreated folder"
    assert R.lane_cwd(9, wt9, rlog) == wt9, "an existing folder is used as it is"
    assert "#4727" in rlog.read_text(), "logged in run.log"
    try: R.lane_cwd(10, tmp / "wt-10", rlog, review=False); raise AssertionError("a fix without a folder must stop")
    except R.Blocked as e: assert "#4727" in str(e)
    assert str(R.lane_cwd(10, tmp / "wt-10", rlog)) == str(root), "a review without a folder uses the checkout"

    # 6. the runner calls it before the local review and fix terminals
    src = (Path(__file__).resolve().parent / "runner.py").read_text(encoding="utf-8")
    assert src.count("lane_cwd(") >= 3, "runner: review and fix terminals start in lane_cwd(...)"
    print("ok test_4727_missing_wt")
finally:
    shutil.rmtree(tmp, ignore_errors=True)
