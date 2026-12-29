"""#5787 owner-script and HTML heredoc regression tests.

Older owner-script tests copy the shared guard suite into fixture checkouts.
Keep this suite separate because it needs the #5787 owner script and helpers.
"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import contextlib
import importlib.util
import io
import subprocess
import sys
from pathlib import Path

P = Path(__file__).resolve().parents[2] / ".claude" / "hooks" / "guard.py"
_TEXT = "git push origin main"


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def lane():
    return "lane/800"


# ---------- #5787: a `.html` document outside the repo is text too; a real write into a hook file, a page in the repo and a page that is run stay refused ----------
def git(cwd, *a):
    p = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false", *a], cwd=cwd, capture_output=True)
    assert p.returncode == 0, (a, p.stderr)
    return p.stdout


def guard_with_html_rule():
    """Run the owner script against a fake GitHub only; -> (the changed guard, loaded from a temporary checkout; that checkout)."""
    script = P.parents[2] / "tools/owner_scripts/5787_guard_html.py"
    owner = load("owner_guard_html", script)
    temp = Path(tempfile.mkdtemp(prefix="guard-html-test-")).resolve()
    original = P.read_bytes()

    def fake(name, contents):
        """A bare repo as GitHub and a checkout of it with this guard on main."""
        d = temp / name
        d.mkdir()
        git(d, "init", "-q", "--bare", "-b", "main", "hub.git")
        git(d, "clone", "-q", "hub.git", "co")
        co = d / "co"
        for key, value in (("user.name", "t"), ("user.email", "t@example.com"), ("commit.gpgsign", "false"), ("core.autocrlf", "false")):
            git(co, "config", key, value)
        git(co, "checkout", "-q", "-B", "main")
        (co / owner.GUARD).parent.mkdir(parents=True)
        (co / owner.GUARD).write_bytes(contents)
        git(co, "add", "-A")
        git(co, "commit", "-q", "-m", "base")
        git(co, "push", "-q", "origin", "main")
        return co

    def quiet(call, **kw):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            code = call(**kw)
        return code, out.getvalue()

    def state(co):
        return git(co, "for-each-ref"), git(co.parent / "hub.git", "for-each-ref"), git(co, "status", "--porcelain"), git(co, "worktree", "list")

    def run(co, bak, check=False, pr_code=0):
        opened = []
        code, out = quiet(owner.main, root=co, tmp=temp / bak, check=check, open_pr=lambda root, branch: opened.append(branch) or pr_code)
        return code, opened, out

    # already on main: the script has nothing to do, and the real guard is the changed one
    if owner.updated_guard(original) == original:
        co = fake("done", original)
        before = state(co)
        code, opened, out = run(co, "b-done")
        assert code == 0 and not opened and state(co) == before, out
        return load("guard_with_html", co / owner.GUARD), co

    # an unexpected guard: nothing changed, no backup
    co = fake("unexpected", b"# Unexpected guard contents\n")
    before = state(co)
    code, opened, out = run(co, "b-unexpected")
    assert code == 1 and not opened and state(co) == before and not (temp / "b-unexpected").exists() and "Nothing changed" in out, out

    co = fake("change", original)
    before = state(co)
    code, opened, out = run(co, "b-check", check=True)
    assert code == 0 and not opened and state(co) == before and not (temp / "b-check").exists(), out

    # the real run: backup, one branch with only the guard changed, one PR; main and the checkout untouched
    code, opened, out = run(co, "b-run")
    assert code == 0 and opened == [owner.BRANCH] and "Backup" in out and "5787_guard_html.py --undo" in out, out
    assert (temp / "b-run" / "guard.py").read_bytes() == original and (co / owner.GUARD).read_bytes() == original
    changed = git(co, "show", f"origin/{owner.BRANCH}:{owner.GUARD}")
    assert changed == owner.updated_guard(original) != original
    assert git(co, "diff", "--name-only", "origin/main", f"origin/{owner.BRANCH}").decode().split() == [owner.GUARD]
    assert git(co, "rev-parse", "origin/main") == git(co, "rev-parse", "main") and git(co, "status", "--porcelain") == b""
    assert len(git(co, "worktree", "list").splitlines()) == 1

    # a second run adds nothing; --undo takes the branch away here and on GitHub
    snapshot = state(co)
    code, opened, out = run(co, "b-again")
    assert code == 1 and not opened and state(co) == snapshot, out
    code, out = quiet(owner.undo, root=co)
    assert code == 0 and state(co) == before, out

    # the PR does not open: exit 2, and the printed --undo works
    code, opened, out = run(co, "b-nopr", pr_code=1)
    assert code == 2 and "--undo" in out, out
    code, out = quiet(owner.undo, root=co)
    assert code == 0 and state(co) == before, out

    # a branch somebody added to stays
    assert run(co, "b-more")[0] == 0
    git(co, "checkout", "-q", owner.BRANCH)
    (co / "other.txt").write_text("x", encoding="utf-8")
    git(co, "add", "-A")
    git(co, "commit", "-q", "-m", "more")
    git(co, "push", "-q", "origin", owner.BRANCH)
    snapshot = state(co)
    code, out = quiet(owner.undo, root=co)
    assert code == 1 and state(co) == snapshot, out

    # the changed guard, in a checkout of its own
    applied = temp / "applied"
    (applied / owner.GUARD).parent.mkdir(parents=True)
    (applied / owner.GUARD).write_bytes(changed)
    for flags in (["--bogus"], ["--check", "--undo"]):
        assert subprocess.run([sys.executable, str(script), *flags], capture_output=True).returncode == 2, flags
    return load("guard_with_html", applied / owner.GUARD), applied


_HTML_GUARD, _HTML_ROOT = guard_with_html_rule()
_ARROW, _HOOK, _REPO = "<p>the change -> .claude/hooks/guard.py</p>", ".claude/hooks/guard.py", _HTML_ROOT.as_posix()
_PAGE = "cat > /tmp/notes/page.html <<'EOF'\n" + _ARROW + "\nEOF"
_PLAIN_PAGE = _PAGE.replace(_ARROW, "<p>Notes</p>")
_HTML_ALLOW = [_PAGE, _PLAIN_PAGE] + [x.replace("~", t) for t in (_ARROW, _TEXT) for x in (
    "cat >> /tmp/notes/page.html <<'EOF'\n~\nEOF", "cat <<'EOF' > /tmp/notes/page.html\n~\nEOF", "mkdir -p /tmp/notes && cat > /tmp/notes/page.html <<'EOF'\n~\nEOF\ngit status")]
_HTML_BLOCK = [
    # a real redirect into a hook file: plain, as a heredoc, after a page, or on the same line as the page
    f"echo x > {_HOOK}", f"cat > {_HOOK} <<'EOF'\nx\nEOF", f"cat <<'EOF' >> {_HOOK}\nx\nEOF", f"{_PAGE}\necho x > {_HOOK}", f"{_PAGE}\ngit status > {_HOOK}", f"{_PAGE}\ncat > {_HOOK} <<'EOF'\nx\nEOF",
    f"{_PLAIN_PAGE}\necho x > {_HOOK}", f"{_PLAIN_PAGE}\ncat > {_HOOK} <<'EOF'\nx\nEOF",
    f"cat > /tmp/x.html > {_HOOK} <<'EOF'\nx\nEOF", f"cat > {_HOOK} > /tmp/x.html <<'EOF'\nx\nEOF", f"cat > /tmp/x.html <<'EOF' > {_HOOK}\nx\nEOF", f"cat <<'EOF' > /tmp/x.html > {_HOOK}\nx\nEOF", f"cat > {_HOOK}<<'EOF'.html\nx\nEOF",
    "cat > .claude/hooks/x.html <<'EOF'\nx\nEOF", f"cat > {_REPO}/.claude/hooks/x.html <<'EOF'\nx\nEOF", f"ln -sf {_HOOK} /tmp/x.html && {_PAGE}",
    # the page is run, or the shell reads its text
    f"{_PAGE} && gh pr merge 5", "cat <<'EOF' > /tmp/x.html | bash\n" + _TEXT + "\nEOF", "bash > /tmp/x.html <<'EOF'\n" + _TEXT + "\nEOF", "trap 'bash /tmp/x.html' EXIT; cat > /tmp/x.html <<'EOF'\n" + _TEXT + "\nEOF",
] + [f"cat > /tmp/x.html <<'EOF'\n{_TEXT}\nEOF\n{run} /tmp/x.html" for run in ("bash", "sh", ".", "source", "python3", "node")] + [
    f"cat > /tmp/x.html <<{m}\n$({_TEXT})\nEOF" for m in ("EOF", "-EOF")
] + [f"cat > {p} <<'EOF'\n{t}\nEOF" for t in (_ARROW, _TEXT) for p in (
    # not surely outside the repo, a hidden folder, or not a page
    "page.html", "oren2/index.html", "./page.html", "../page.html", f"{_REPO}/page.html", f"{_REPO}/oren2/index.html", f"/tmp/..{_REPO}/page.html", "/tmp/../x/page.html", "/tmp/./page.html", "/x/.git/hooks/page.html", "/tmp/.html",
    "/tmp/$X.html", "/tmp/x.html.sh", "/tmp/xhtml", "/tmp/run.sh", "/tmp/run")]
bad = [c for c in _HTML_ALLOW if _HTML_GUARD.check(c, branch=lane)]; assert not bad, ("#5787 should allow", bad)
bad = [c for c in _HTML_BLOCK if not _HTML_GUARD.check(c, branch=lane)]; assert not bad, ("#5787 should block", bad)
print("ok #5787 HTML heredocs and owner script")
