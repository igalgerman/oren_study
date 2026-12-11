"""#3295: the owner script delivers the CLAUDE.md change as a branch + PR from main (never touches the working copy), backs up outside the
repo, and changes nothing when main already has it, the line is missing, or the branch exists. Local git only (a bare 'origin' in a temp dir).
Run: python3 tools/test_owner_script_3295.py"""
import importlib.util, re, subprocess, tempfile
from pathlib import Path
HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("owner3295", HERE / "owner_scripts" / "3295_owner_load.py")
S = importlib.util.module_from_spec(spec); spec.loader.exec_module(S)

def g(cwd, *a): return subprocess.run(["git", *a], cwd=cwd, capture_output=True, text=True, check=True).stdout

def setup(claude):
    t = Path(tempfile.mkdtemp(prefix="t3295-"))
    g(t, "init", "-q", "--bare", "-b", "main", "origin.git")
    g(t, "clone", "-q", str(t / "origin.git"), "work")
    w = t / "work"
    g(w, "config", "user.email", "t@example.invalid"); g(w, "config", "user.name", "t")
    (w / "CLAUDE.md").write_text(claude, encoding="utf-8")
    g(w, "add", "CLAUDE.md"); g(w, "commit", "-q", "-m", "init"); g(w, "push", "-q", "origin", "HEAD:main")
    return t, w

LINE = "- Only these reach the owner (KEEP): money, " + S.OLD + " Everything else ...\n"
t, w = setup("# rules\n" + LINE)
(w / "CLAUDE.md").write_text("# rules\n" + LINE + "local edit\n", encoding="utf-8")     # the owner's working copy is dirty: never touched
prs = []
assert S.main(w, open_pr=lambda root: prs.append(root) or 0, tmp=t / "tmp1") == 0 and len(prs) == 1
assert (w / "CLAUDE.md").read_text(encoding="utf-8").endswith("local edit\n")            # working copy unchanged
assert (t / "tmp1" / "CLAUDE.md.bak-3295").read_text(encoding="utf-8") == "# rules\n" + LINE   # backup outside the repo
assert not list(w.glob("CLAUDE.md.bak*"))
on_branch = g(t / "origin.git", "show", f"{S.BRANCH}:CLAUDE.md")
assert "#3295" in on_branch and S.OLD not in on_branch and on_branch.startswith("# rules\n")
assert "#3295" not in g(t / "origin.git", "show", "main:CLAUDE.md")                  # main changes only by the PR merge
assert not (t / "tmp1" / "wt").exists()                                                      # temporary worktree removed
# a second run: the branch exists -> the next free name, the first branch stays
assert S.main(w, open_pr=lambda root: prs.append(root) or 0, tmp=t / "tmp2") == 0 and len(prs) == 2
assert S.BRANCH in g(t / "origin.git", "branch") and S.BRANCH + "-2" in g(t / "origin.git", "branch")
# merged on main -> 'already on main'
g(t / "origin.git", "update-ref", "refs/heads/main", f"refs/heads/{S.BRANCH}")
assert S.main(w, open_pr=lambda root: prs.append(root) or 0, tmp=t / "tmp3") == 0 and len(prs) == 2
# the expected line is not there -> nothing changed, no branch
t2, w2 = setup("# rules\nsomething else\n")
assert S.main(w2, open_pr=lambda root: prs.append(root) or 0, tmp=t2 / "tmp") == 1 and len(prs) == 2
assert S.BRANCH not in g(t2 / "origin.git", "branch")
# opening the PR failed -> says what to undo (2)
t3, w3 = setup("# rules\n" + LINE)
assert S.main(w3, open_pr=lambda root: 1, tmp=t3 / "tmp") == 2
# #3517: the text keeps the owner decision (merge system, money, keys, deletes, Opus review) and CLAUDE.md stays within the cap
root = HERE.parent
main_text = subprocess.run(["git", "show", "origin/main:CLAUDE.md"], cwd=root, capture_output=True, text=True).stdout or (root / "CLAUDE.md").read_text(encoding="utf-8")
if S.OLD in main_text:
    new_text = main_text.replace(S.OLD2, S.NEW2).replace(S.OLD, S.NEW).replace(S.OLD3, S.NEW3).replace(S.OLD4, S.NEW4).replace(S.OLD5, S.NEW5)
    cap = re.search(r'\("CLAUDE.md", (\d+)\)', (HERE / "runner" / "startup.py").read_text(encoding="utf-8")).group(1)
    assert len(new_text) <= int(cap) - 50, (len(new_text), cap)   # margin >= 50 chars
    for word in ("money", "paid limits", "secrets/keys/logins", "irreversible deletes", "merge-system", "#3295"): assert word in new_text, word   # every KEEP item stays
    assert "Every other merge reason goes to the Opus approver, with a notice he can override" in new_text   # the approver sentence
    assert "manual step" not in S.NEW + S.NEW3 + S.NEW5
# an old branch exists (older try, PR 3506) -> the script uses the next free name itself (no manual steps), deletes nothing; --check changes nothing
t4, w4 = setup("# rules\n" + LINE)
g(w4, "checkout", "-q", "-b", S.BRANCH); g(w4, "push", "-q", "-u", "origin", S.BRANCH); g(w4, "checkout", "-q", "main")
import io, contextlib
buf = io.StringIO()
with contextlib.redirect_stdout(buf): assert S.main(w4, open_pr=lambda r: 1, tmp=t4 / "tmp", check=True) == 0
assert "-2" in buf.getvalue() and "Nothing is deleted" in buf.getvalue()
assert S.BRANCH in g(t4 / "origin.git", "branch")
assert S.main(w4, open_pr=lambda r: 0, tmp=t4 / "tmp2") == 0
assert S.BRANCH + "-2" in g(t4 / "origin.git", "branch") and S.BRANCH in g(t4 / "origin.git", "branch")
print("ok #3295 owner script")
