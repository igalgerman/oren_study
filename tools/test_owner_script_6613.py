"""#6613: the owner proposal is judged on a temporary copy of the guard, keeping the live guard intact. The rows of tools/runner/test_guard.py and
test_guard_dangerous.py must hold on the patched copy too. Run: python3 tools/test_owner_script_6613.py"""
import runpy
import subprocess
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
TESTS = ROOT / "tools/runner"
SCRIPT = ROOT / "tools/owner_scripts/6613_guard_refusals.py"
# Runs the live guard tests too, and gives their rows.
rows_of = runpy.run_path(str(TESTS / "test_guard.py"))
P, lane, mainb = rows_of["P"], rows_of["lane"], rows_of["mainb"]


def owner_proposal_cases(guard, guard_path, folder):
    body = folder / "draft.md"
    body.write_text("Refs #6613\nSee .github/workflows/merge.yml and tools/runner/merge.py.", encoding="utf-8")
    fields = f"-f title=Fix -f head=lane/6613 -f base=main -F draft=true -F body=@{body.as_posix()}"
    assert not guard.check(
        f"gh pr create --draft --head lane/6613 --base main --body-file {body.as_posix()}",
        branch=mainb,
    )
    # The method pair stands before or after the path; each order keeps every other check.
    for request in ("-X POST repos/a/b/pulls", "repos/a/b/pulls -X POST", "repos/a/b/pulls --method POST"):
        draft = f"gh api {request} {fields}"
        assert not guard.check(draft, branch=mainb), (draft, guard.check(draft, branch=mainb))
        assert not guard.check("git push -u origin lane/6613 && " + draft, branch=mainb)
        for command in (
            draft.replace("/pulls ", "/pulls/5/merge "),
            draft.replace(" POST", " PUT"),
            draft.replace("-F body=", "-F query="),
            draft + f" --input {body.as_posix()}",
            draft + " && gh pr merge 5",
            "git push -u origin HEAD:main && " + draft,
            "git push -u origin lane/6613 --force && " + draft,
        ):
            assert guard.check(command, branch=mainb), command
    assert guard.check(rows_of["_EDIT"] + rows_of["_RUN"], branch=mainb)
    # A failed display suffix search used to retry at every space. Run in a
    # child so a regression has a hard time limit.
    subprocess.run(
        [sys.executable, "-c",
         "import runpy, sys; check = runpy.run_path(sys.argv[1])['check']; "
         "assert not check(\"cat > docs/note.md <<'EOF'\\ngh pr merge 5\\nEOF\\ngit\" "
         "+ ' ' * 50000 + 'status')",
         str(guard_path)],
        check=True, timeout=5,
    )


def test_owner_proposal():
    proposal = runpy.run_path(str(SCRIPT))
    original = P.read_bytes()
    calls = []

    def preview_git(root, *args):
        calls.append(args)
        replies = {
            ("rev-parse", "--verify", "origin/main"): (0, b"example-revision\n"),
            ("show", "example-revision:.claude/hooks/guard.py"): (0, original),
            ("show-ref", "--verify", "--quiet",
             "refs/heads/owner/6613-guard-refusals"): (1, b""),
        }
        code, stdout = replies[args]
        return subprocess.CompletedProcess(args, code, stdout)

    preview = proposal["main"]
    preview.__globals__["git"] = preview_git
    assert preview(check=True) == 0
    assert calls[:2] == [
        ("rev-parse", "--verify", "origin/main"),
        ("show", "example-revision:.claude/hooks/guard.py"),
    ]
    assert len(calls) == (2 if proposal["updated_guard"](original) == original else 3)
    unknown = subprocess.run(
        [sys.executable, str(SCRIPT), "--chec"], capture_output=True, text=True,
    )
    assert unknown.returncode == 2, unknown.stderr

    folder = Path(tempfile.mkdtemp(prefix="guard-6613-"))
    copy = folder / ".claude/hooks/guard.py"
    copy.parent.mkdir(parents=True)
    updated = proposal["updated_guard"](original)
    copy.write_bytes(updated)
    assert proposal["updated_guard"](updated) == updated
    try:
        proposal["updated_guard"](original.replace(b"SHOWN =", b"DISPLAY ="))
    except ValueError:
        pass
    else:
        raise AssertionError("an unexpected guard revision must be refused")
    guard = SimpleNamespace(**runpy.run_path(str(copy)))
    owner_proposal_cases(guard, copy, folder)
    for rows, should_block in (("BLOCK", True), ("BYPASS", True), ("ALLOW", False), ("OK_STILL", False)):
        for command in rows_of[rows]:
            reason = guard.check(command, branch=lane)
            assert bool(reason) == should_block, (command, reason)
    # The rows of test_guard_dangerous.py must stay refused on the copy too.
    dangerous = runpy.run_path(str(TESTS / "test_guard_dangerous.py"))
    for rows, on in ((dangerous["ALWAYS"] + dangerous["SINCE"], "lane/1"), (dangerous["ON_MAIN"], "main")):
        got = dangerous["through"](guard, rows, on)
        assert rows and not got, f"the patched guard lets through: {got[:20]}"
    assert P.read_bytes() == original
    print("ok guard owner proposal #6613")


test_owner_proposal()
