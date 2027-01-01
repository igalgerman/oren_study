"""#302: tools/lane.sh must not fail on leftovers of an earlier try. Run: python3 tools/runner/test_lane_sh.py"""
import json, os, shutil, subprocess, sys, tempfile
os.environ["OREN_TEST"] = "1"   # #325: start_pregen never launches a real pregen.js under tests
from pathlib import Path
HERE = Path(__file__).resolve().parent
LANE = HERE.parent / "lane.sh"
BASH = shutil.which("bash") or r"C:/Program Files/Git/bin/bash.exe"
def git(*a, cwd):
    p = subprocess.run(["git", *a], cwd=cwd, capture_output=True, text=True)
    assert p.returncode == 0, (a, p.stdout, p.stderr); return p.stdout.strip()
def lane(n, root, env=None):
    return subprocess.run([BASH, str(LANE), str(n), "main"], cwd=root, capture_output=True, text=True, env=env)
t = Path(tempfile.mkdtemp(prefix="lane-test-"))
try:
    git("init", "-q", "--bare", "-b", "main", str(t / "origin.git"), cwd=t)
    git("clone", "-q", str(t / "origin.git"), str(t / "a"), cwd=t)
    root = t / "a"
    for k, v in (("user.email", "t@t"), ("user.name", "t"), ("commit.gpgsign", "false")): git("config", k, v, cwd=root)
    (root / "x.txt").write_text("x"); git("add", "x.txt", cwd=root); git("commit", "-qm", "x", cwd=root); git("push", "-q", "origin", "main", cwd=root)
    p = lane(7, root); assert p.returncode == 0 and (t / "wt-7").is_dir(), p.stderr          # fresh lane
    shutil.rmtree(t / "wt-7")                                                                 # folder gone, worktree still registered, lane/7 still local
    p = lane(7, root); assert p.returncode == 0 and (t / "wt-7" / "x.txt").exists(), p.stderr  # stale registration + leftover branch: still works
    assert git("rev-parse", "--abbrev-ref", "HEAD", cwd=t / "wt-7") == "lane/7"
    print("ok #302 lane.sh leftovers")
    # #974: lane/<n> checked out in ANOTHER worktree (hand work)
    git("worktree", "add", "-q", "-b", "lane/8", str(t / "hand"), "origin/main", cwd=root); git("push", "-q", "origin", "lane/8", cwd=t / "hand")
    p = lane(8, root); assert p.returncode == 0 and (t / "wt-8" / "x.txt").exists(), p.stderr   # clean + pushed: detached, lane continues
    assert git("rev-parse", "--abbrev-ref", "HEAD", cwd=t / "hand") == "HEAD" and git("rev-parse", "--abbrev-ref", "HEAD", cwd=t / "wt-8") == "lane/8"
    git("worktree", "remove", "--force", str(t / "wt-8"), cwd=root); git("worktree", "remove", "--force", str(t / "hand"), cwd=root)
    for why in ("dirty", "unpushed"):
        git("worktree", "add", "-q", "-f", str(t / "hand"), "lane/8", cwd=root)
        if why == "dirty": (t / "hand" / "x.txt").write_text("changed")
        else: (t / "hand" / "y.txt").write_text("y"); git("add", "y.txt", cwd=t / "hand"); git("commit", "-qm", "y", cwd=t / "hand")
        p = lane(8, root); assert p.returncode != 0 and not (t / "wt-8").exists(), why           # blocks, nothing changed
        msgs = [l for l in p.stderr.splitlines() if l.strip()]
        assert len(msgs) == 1 and "hand" in msgs[0], (why, p.stderr)                            # ONE message naming the path
        assert git("rev-parse", "--abbrev-ref", "HEAD", cwd=t / "hand") == "lane/8"            # not detached, not deleted
        git("worktree", "remove", "--force", str(t / "hand"), cwd=root)
    print("ok #974 lane.sh branch checked out elsewhere")
    # The base has moved on since the old lane head was made.
    old_base = git("rev-parse", "origin/main", cwd=root)
    (root / "base.txt").write_text("new main")
    git("add", "base.txt", cwd=root); git("commit", "-qm", "advance main", cwd=root); git("push", "-q", "origin", "main", cwd=root)
    base_sha = git("rev-parse", "origin/main", cwd=root)
    # #6434: the leftover head is on no remote branch, but it is exactly the head of a merged PR of that branch (squash merge, branch deleted)
    # the fake answers like the real `gh api repos/{owner}/{repo}/commits/<sha>/pulls --jq <filter>`: an unknown commit is HTTP 422, exit 1
    assert shutil.which("jq"), "jq is required to emulate gh api --jq"
    fake = t / "fake"; (fake / "data").mkdir(parents=True)
    (fake / "gh").write_text(f'''#!/usr/bin/env bash
[ "$1" = api ] && [ "$3" = --jq ] || exit 2
case "$2" in "repos/{{owner}}/{{repo}}/commits/"*/pulls) ;; *) exit 2;; esac
sha="${{2%/pulls}}"; f="{(fake / "data").as_posix()}/${{sha##*/}}"
[ -f "$f" ] || {{ echo "gh: No commit found (HTTP 422)" >&2; exit 1; }}
exec jq -r "$4" "$f"
''', newline="\n"); (fake / "gh").chmod(0o755)
    env = {**os.environ, "PATH": str(fake) + os.pathsep + os.environ["PATH"]}
    cases = (("merged", 20, "lane/20", "2026-01-01T00:00:00Z", False), ("open PR", 21, "lane/21", None, False),
             ("merged PR of another branch", 22, "lane/99", "2026-01-01T00:00:00Z", False), ("on no PR", 23, None, None, False),
             ("merged but dirty", 24, "lane/24", "2026-01-01T00:00:00Z", True))
    for why, n, ref, merged, dirty in cases:
        hand = t / f"hand{n}"
        git("worktree", "add", "-q", "-b", f"lane/{n}", str(hand), old_base, cwd=root)
        (hand / f"{n}.txt").write_text("y"); git("add", f"{n}.txt", cwd=hand); git("commit", "-qm", why, cwd=hand)
        sha = git("rev-parse", "HEAD", cwd=hand)
        if ref: (fake / "data" / sha).write_text(json.dumps([{"merged_at": merged, "head": {"ref": ref, "sha": sha}}]))
        if dirty: (hand / "x.txt").write_text("changed")
        p = lane(n, root, env)
        if why == "merged":
            assert p.returncode == 0 and git("rev-parse", "--abbrev-ref", "HEAD", cwd=t / f"wt-{n}") == f"lane/{n}", p.stderr
            assert git("rev-parse", "HEAD", cwd=t / f"wt-{n}") == base_sha
            assert git("rev-parse", "--abbrev-ref", "HEAD", cwd=hand) == "HEAD" and git("rev-parse", "HEAD", cwd=hand) == sha
        else:
            assert p.returncode != 0 and not (t / f"wt-{n}").exists(), why
            assert "with uncommitted or unpushed work" in p.stderr and git("rev-parse", "--abbrev-ref", "HEAD", cwd=hand) == f"lane/{n}", (why, p.stderr)
    print("ok #6434 lane.sh merged PR head")
finally:
    shutil.rmtree(t, ignore_errors=True)
