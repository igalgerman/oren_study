"""#1827 (3), retro 2 Dec: the merge step runs the tools tests on the PR MERGED with main, not on the PR alone (a PR that is green alone can be red once main
moved: its new test calls something main just changed). merge.py (merge_in_actions) calls refusal() right before it squash-merges; the pc path keeps GitHub's own
`tests` check, which runs on the PR's merge commit.
What it does: the PR head is fetched, a temporary worktree is made from the base (origin/main), the PR head is merged into it (`--no-commit`, never touching the
real checkout), and the tools tests that matter are run there: the tests the PR changed + the test of every tools/ module either side changed (select()). The
whole run has a time budget (BUDGET_S; the merge job has 5 min); a test that does not finish in time is a notice, not a refusal (the full `tools` CI job of the PR
and of main still runs them all). A PR that changes no tools/ file runs nothing; a PR that conflicts with main is the conflict rule's business (no refusal here).
refusal() -> '' (fine / nothing to run) or the reason text `tools tests fail on the PR merged with main: <tests>` (merge.py prints it as a REFUSED line)."""
import os, re, shutil, subprocess, sys, tempfile, time

BUDGET_S, ONE_S = 150.0, 90.0
NOWIN = 0x08000000 if os.name == "nt" else 0       # no console window flashes (#284, test_quiet)
TEST_RE = re.compile(r"^(tools(?:/runner)?)/(test_[^/]+\.py)$")
MOD_RE = re.compile(r"^(tools(?:/runner)?)/([^/]+)\.py$")

def touches_tools(files): return any(f.startswith("tools/") for f in files or [])

def select(pr_files, main_files, exists):
    """Pure: the test files (repo paths, sorted, no duplicates) to run on the merged tree. A changed test file runs itself; a changed module `dir/x.py` runs
    `dir/test_x.py` when it exists. exists(path) says whether the file is in the merged tree. Only the CI patterns tools/test_*.py and tools/runner/test_*.py."""
    out = set()
    for f in list(pr_files or []) + list(main_files or []):
        m = TEST_RE.match(f)
        if m: t = f
        else:
            m = MOD_RE.match(f)
            if not m or m[2].startswith("test_"): continue
            t = f"{m[1]}/test_{m[2]}.py"
        if exists(t): out.add(t)
    return sorted(out)

def _git(cwd, *a, run=subprocess.run, timeout=120):
    return run(["git", "-c", "user.email=merge-check@invalid", "-c", "user.name=merge-check", *a], cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, creationflags=NOWIN)

def refusal(sha, repo=None, base="origin/main", budget_s=BUDGET_S, python=None, log=print):
    """-> '' or the refusal reason. `repo` = the checkout (default: the current directory)."""
    repo, python, t0 = repo or os.getcwd(), python or sys.executable, time.time()
    if _git(repo, "cat-file", "-e", sha + "^{commit}").returncode:
        _git(repo, "fetch", "--no-tags", "-q", "origin", sha)                               # a PR head that is not here yet
    if _git(repo, "cat-file", "-e", sha + "^{commit}").returncode:
        log(f"::notice::merged tools tests: cannot read the PR head {sha[:7]}; not run"); return ""
    if _git(repo, "rev-parse", "--is-shallow-repository").stdout.strip() == "true": _git(repo, "fetch", "--no-tags", "-q", "--unshallow", "origin")
    mb = _git(repo, "merge-base", base, sha).stdout.strip()
    if not mb: log("::notice::merged tools tests: no merge base with main; not run"); return ""
    names = lambda a, b: [x for x in _git(repo, "diff", "--name-only", a, b).stdout.splitlines() if x]
    pr_files, main_files = names(mb, sha), names(mb, base)
    if not touches_tools(pr_files): return ""
    wt = tempfile.mkdtemp(prefix="mt-wt-"); os.rmdir(wt)
    try:
        if _git(repo, "worktree", "add", "--detach", "-q", wt, base).returncode: log("::notice::merged tools tests: no worktree; not run"); return ""
        if _git(wt, "merge", "--no-commit", "--no-ff", "-q", sha).returncode: return ""      # a conflict: the conflict rule handles it
        tests = select(pr_files, main_files, lambda p: os.path.isfile(os.path.join(wt, p)))
        bad, skipped = [], []
        for t in tests:
            left = budget_s - (time.time() - t0)
            if left <= 0: skipped.append(t); continue
            try:
                env = {**os.environ, "OREN_TEST": "1", "RUNNER_RUNS": tempfile.mkdtemp(prefix="mt-runs-")}
                p = subprocess.run([python, t], cwd=wt, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=min(ONE_S, left), env=env, creationflags=NOWIN)
                if p.returncode: bad.append(t); log(f"merged tools tests: {t} FAILED on the PR merged with main:\n" + "\n".join((p.stdout + p.stderr).strip().splitlines()[-12:]))
            except subprocess.TimeoutExpired: skipped.append(t)
        if skipped: log("::notice::merged tools tests: not finished in time (the tools CI job runs them): " + ", ".join(skipped))
        return ("tools tests fail on the PR merged with main: " + ", ".join(bad)) if bad else ""
    finally:
        _git(repo, "worktree", "remove", "--force", wt); shutil.rmtree(wt, ignore_errors=True); _git(repo, "worktree", "prune")
