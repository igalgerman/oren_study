"""#5787 owner-script and HTML heredoc regression tests.

Older owner-script tests copy the shared guard suite into fixture checkouts.
Keep this suite separate because it needs the #5787 owner script and helpers.
"""
import contextlib
import importlib.util
import io
import tempfile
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
def guard_with_html_rule():
    """Apply and undo the owner change on a temporary checkout only."""
    script = P.parents[2] / "tools/owner_scripts/5787_guard_html.py"
    owner = load("owner_guard_html", script)
    temp = Path(tempfile.mkdtemp(prefix="guard-html-test-")).resolve()
    root = temp / "checkout"
    target = root / owner.GUARD
    target.parent.mkdir(parents=True)
    original = P.read_bytes()
    target.write_bytes(original)
    assert owner.main(check=True, root=root) == 0
    assert target.read_bytes() == original
    unexpected = b"# Unexpected guard contents\n"
    target.write_bytes(unexpected)
    assert owner.main(root=root) == 1
    assert target.read_bytes() == unexpected
    target.write_bytes(original)
    if owner.updated_guard(original) == original:
        return load("guard_with_html", target), root
    with contextlib.redirect_stdout(io.StringIO()) as result:
        assert owner.main(root=root) == 0
    output = result.getvalue().splitlines()
    backup = Path(next(line.removeprefix("Backup: ") for line in output if line.startswith("Backup: ")))
    assert backup.read_bytes() == original
    assert any(line.startswith("Undo: ") and str(backup) in line for line in output)
    changed = target.read_bytes()
    assert changed != original
    assert owner.main(root=root) == 0 and target.read_bytes() == changed
    applied = load("guard_with_html", target)
    assert owner.main(undo=backup, root=root) == 0
    assert target.read_bytes() == original
    return applied, root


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
