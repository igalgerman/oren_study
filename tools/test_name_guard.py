# #1824 tools/name_guard.py with an invented name: a name added in an early commit is caught even when a later commit removes it.
import contextlib, io, subprocess, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from unittest.mock import patch
import name_guard as G

NAMES = ["Zivo", "זיבו", "זִיבוֹ"]                       # invented dummy, not the real name
def git(cwd, *a): subprocess.run(["git", *a], cwd=cwd, check=True, capture_output=True, text=True, encoding="utf-8")
def commit(cwd, f, text, msg):
    (Path(cwd) / f).write_text(text, encoding="utf-8"); git(cwd, "add", "-A"); git(cwd, "commit", "-m", msg)
def run(*a, **kw):
    b = io.StringIO()
    with contextlib.redirect_stdout(b): rc = G.main(list(a), **kw)
    return rc, b.getvalue()

def test_log_error_message():
    for version, expected in (("2.35.8.windows.1", "requires Git 2.36 or newer"),
                              ("2.36.0", "git log failed")):
        def subprocess_run(command, **kwargs):
            if command == ["git", "--version"]:
                return subprocess.CompletedProcess(command, 0, stdout=f"git version {version}\n".encode())
            return subprocess.CompletedProcess(command, 128, stdout=b"", stderr=b"")

        with patch("subprocess.run", side_effect=subprocess_run):
            rc, out = run("--strict", "main..HEAD", names=NAMES, env={}, project_names=[],
                          count=lambda text, he, en: text.count(en[0]))
        assert rc == 1 and expected in out, (rc, out)


test_log_error_message()

NO_TREE = not G.counter_available()     # CI step "tests again with the game tree removed" (#1378): INFRA must pass without oren2/
with tempfile.TemporaryDirectory() as d:
    git(d, "init", "-q", "-b", "main"); git(d, "config", "user.email", "t@t"); git(d, "config", "user.name", "t")
    commit(d, "sw.js", "var a = 1;\n", "base")
    git(d, "checkout", "-q", "-b", "lane")
    commit(d, "sw.js", "var a = 1;\nvar t = 'Hello Zivo';\n", "step one")        # the name goes in
    commit(d, "sw.js", "var a = 1;\n", "step two")                                # and out again
    if NO_TREE:                                                                  # no counter: warns, exit 0, nothing else to check
        rc, out = run("main..lane", names=NAMES, env={}, cwd=d)
        assert rc == 0 and "WARNING" in out, (rc, out)
        assert run("--bogus", names=NAMES, env={}, cwd=d)[0] == 2
        print("name_guard: ok (no game tree)"); sys.exit(0)
    rc, out = run("main..lane", names=NAMES, env={}, cwd=d)
    assert rc == 1 and "sw.js: 1" in out and "Zivo" not in out, (rc, out)         # caught in history, never printed
    commit(d, "x.js", "// זִיבוֹ\n", "hebrew with nikud")
    rc, out = run("main..lane", names=NAMES, env={}, cwd=d)
    assert rc == 1 and "x.js: 1" in out and "זיבו" not in out, out
    (Path(d) / "cr.txt").write_bytes(b"first\rZivo\n")
    git(d, "add", "cr.txt"); git(d, "commit", "-qm", "lone carriage return")
    rc, out = run("main..lane", names=NAMES, env={}, cwd=d)
    assert rc == 1 and "cr.txt: 1" in out and "Zivo" not in out, (rc, out)
    git(d, "checkout", "-q", "main"); git(d, "checkout", "-q", "-b", "clean"); commit(d, "sw.js", "var a = 2;\n", "clean change")
    rc, out = run("main..clean", names=NAMES, env={}, cwd=d)
    assert rc == 0 and "ok" in out, (rc, out)                                    # passes without the name
    commit(d, "m.txt", "x\n", "mentions Zivo in the message")
    rc, out = run("main..clean", names=NAMES, env={}, cwd=d)
    assert rc == 1 and "<message>" in out and "Zivo" not in out, out              # a commit message counts too
    rc, out = run("main..clean", env={"KID_NAME": '{"he":"זיבו","he_nikud":"זִיבוֹ","en":"Zivo"}'}, cwd=d)
    assert rc == 1, out                                                          # the secret works like the file
    rc, out = run("main..clean", names=[], env={}, cwd=d)
    assert rc == 0 and "WARNING" in out                                          # no name configured: warns, cannot block
    assert run("--bogus", names=NAMES, env={}, cwd=d)[0] == 2
    assert G.ranges_from_hook(io.StringIO(f"refs/heads/a abc refs/heads/a {G.ZERO}\nrefs/heads/b {G.ZERO} refs/heads/b def\n"), "m") == ["m..abc"]
    # #2131: every path counts, tools/ and workflows and docs too; the output names the path only
    git(d, "checkout", "-q", "main"); git(d, "checkout", "-q", "-b", "paths")
    (Path(d) / "tools").mkdir(); (Path(d) / ".github" / "workflows").mkdir(parents=True); (Path(d) / "docs").mkdir()
    commit(d, "tools/helper.py", "# written by Zivo\n", "tools file")
    rc, out = run("main..paths", names=NAMES, env={}, cwd=d)
    assert rc == 1 and "tools/helper.py: 1" in out and "Zivo" not in out, (rc, out)
    commit(d, ".github/workflows/w.yml", "name: Zivo\n", "workflow file")
    commit(d, "docs/a.md", "זיבו\n", "docs file")
    rc, out = run("main..paths", names=NAMES, env={}, cwd=d)
    assert all(x in out for x in ("tools/helper.py: 1", ".github/workflows/w.yml: 1", "docs/a.md: 1")) and "Zivo" not in out and "זיבו" not in out, out
    # #5926: what a merge commit itself adds, a file name, and an added line that starts with "++" are read too
    git(d, "checkout", "-q", "main"); git(d, "checkout", "-q", "-b", "gaps"); commit(d, "a.txt", "a\n", "a")
    git(d, "checkout", "-q", "main"); git(d, "checkout", "-q", "-b", "side"); commit(d, "b.txt", "b\n", "b")
    git(d, "checkout", "-q", "gaps"); git(d, "merge", "-q", "--no-commit", "side")
    commit(d, "a.txt", "a\nZivo\n", "merge side")
    rc, out = run("main..gaps", names=NAMES, env={}, cwd=d)
    assert rc == 1 and "a.txt: 1" in out and "Zivo" not in out, (rc, out)
    git(d, "checkout", "-q", "main"); git(d, "checkout", "-q", "-b", "plus"); commit(d, "p.txt", "++ Zivo\n", "plus line")
    rc, out = run("main..plus", names=NAMES, env={}, cwd=d)
    assert rc == 1 and "p.txt: 1" in out, (rc, out)
    for i, fname in enumerate(("Zivo.txt", "זיבו.md")):                             # an empty file: the name is only in the path
        git(d, "checkout", "-q", "main"); git(d, "checkout", "-q", "-b", f"fname{i}"); commit(d, fname, "", "empty file")
        rc, out = run(f"main..fname{i}", names=NAMES, env={}, cwd=d)
        assert rc == 1 and "<file name>: 1" in out and "Zivo" not in out and "זיבו" not in out, (rc, out)
        git(d, "checkout", "-q", "-b", f"gone{i}"); git(d, "rm", "-q", fname); git(d, "commit", "-qm", "remove it")
        rc, out = run(f"fname{i}..gone{i}", names=NAMES, env={}, cwd=d)
        assert rc == 0, (rc, out)                                                 # taking the file away is not blocked
# #5254: like the pre-push hook, a finding on a commit GitHub already has on this branch does not block the next push
with tempfile.TemporaryDirectory() as d, tempfile.TemporaryDirectory() as origin:
    git(origin, "init", "-q", "--bare"); git(d, "init", "-q", "-b", "main"); git(d, "remote", "add", "origin", origin); git(d, "config", "user.email", "t@t"); git(d, "config", "user.name", "t")
    git(d, "config", "push.default", "current")
    commit(d, "sw.js", "var a = 1;\n", "base")
    git(d, "checkout", "-q", "-b", "lane/9")
    commit(d, "old.md", "Zivo\n", "already pushed")
    git(d, "push", "-q", "origin", "lane/9")
    commit(d, "new.md", "clean\n", "not pushed yet")
    rc, out = run("main..HEAD", names=NAMES, env={}, cwd=d)
    assert rc == 0 and "old.md: 1" in out and "already on GitHub" in out and "Zivo" not in out, (rc, out)
    rc, out = run("--target=new-name", "main..HEAD", names=NAMES, env={}, cwd=d)
    assert rc == 1 and "old.md: 1" in out and "already on GitHub" not in out, (rc, out)
    with contextlib.redirect_stdout(io.StringIO()):
        assert G.main(["--strict", "main..HEAD"], names=NAMES, env={}, cwd=d) == 1      # CI still checks the whole branch
    commit(d, "new.md", "Zivo\n", "a new leak")
    rc, out = run("main..HEAD", names=NAMES, env={}, cwd=d)
    assert rc == 1 and "new.md: 1" in out, (rc, out)                             # an unpushed finding still blocks
    # #5260: a line of a commit MESSAGE that looks like a commit header or a diff header must not move the finding to a pushed commit or hide it
    pushed = subprocess.run(["git", "log", "-1", "--format=%h", "origin/lane/9"], cwd=d, capture_output=True, text=True, encoding="utf-8").stdout.strip()
    git(d, "reset", "-q", "--hard", "HEAD~1")
    for fake in (f"COMMIT {pushed}", "diff --git a/x b/x"):
        commit(d, "msg.md", fake + "\n", f"title\n\n{fake}\nZivo\n")
        rc, out = run("main..HEAD", names=NAMES, env={}, cwd=d)
        assert rc == 1 and "<message>: 1" in out, (fake, rc, out)
        git(d, "reset", "-q", "--hard", "HEAD~1")
    rc, out = run("main..HEAD", names=NAMES, env={}, cwd=d)
    assert rc == 0 and "old.md: 1" in out and "ok, the commits to push hold no real name" in out, (rc, out)      # only old findings: the last line speaks of the commits to push
    commit(d, "new.md", "Zivo\n", "a new leak")
    git(d, "checkout", "-q", "-b", "other", "lane/9")                             # no origin/other: the whole range blocks
    assert run("main..HEAD", names=NAMES, env={}, cwd=d)[0] == 1
    # a private project name still blocks, also in an already pushed commit (CI --strict may not know the list)
    git(d, "checkout", "-q", "main"); git(d, "checkout", "-q", "-b", "lane/10")
    commit(d, "proj.md", "Acmeproj\n", "already pushed project name")
    git(d, "push", "-q", "origin", "lane/10")
    commit(d, "clean.md", "clean\n", "not pushed yet")
    rc, out = run("main..HEAD", names=NAMES, project_names=["Acmeproj"], env={}, cwd=d)
    assert rc == 1 and "proj.md: 1 (private project name)" in out and "Acmeproj" not in out, (rc, out)
    # the local origin/<branch> is stale: the branch was rewritten or deleted on the server to take the name off -> block
    git(d, 'checkout', '-q', 'lane/9'); git(d, 'reset', '-q', '--hard', 'main')
    commit(d, 'old.md', 'Zivo\n', 'leak, pushed then removed')
    git(d, 'push', '-q', '-f', 'origin', 'lane/9')
    assert run('main..HEAD', names=NAMES, env={}, cwd=d)[0] == 0
    git(origin, 'update-ref', 'refs/heads/lane/9', 'refs/heads/lane/9~1')          # rewritten on the server
    assert run('main..HEAD', names=NAMES, env={}, cwd=d)[0] == 1
    git(origin, 'update-ref', '-d', 'refs/heads/lane/9')                            # deleted on the server
    assert run('main..HEAD', names=NAMES, env={}, cwd=d)[0] == 1
    git(d, 'push', '-q', '-f', 'origin', 'lane/9'); git(d, 'remote', 'set-url', 'origin', origin + '/gone')
    assert run('main..HEAD', names=NAMES, env={}, cwd=d)[0] == 1                    # origin does not answer
# #2131: CI runs the same guard on every lane push and every PR, with full history
wf = (Path(__file__).resolve().parent.parent / ".github" / "workflows" / "kidname.yml").read_text(encoding="utf-8")
assert "lane/**" in wf and "tools/name_guard.py" in wf and "fetch-depth: 0" in wf and "secrets.KID_NAME" in wf, "kidname.yml misses the branch guard"
print("name_guard: ok")

# strict (CI): a non-JSON secret, no name, or no game tree fail instead of warning
def _strict():
    import io, contextlib, name_guard as G
    def run(**kw):
        with contextlib.redirect_stdout(io.StringIO()): return G.main(["--strict"], **kw)
    assert run(env={"KID_NAME": "not json"}, names=[], count=lambda *a: 0) == 1
    assert run(env={}, names=[], count=lambda *a: 0) == 1
    assert run(env={"KID_NAME": '{"he":"x"}'}, names=[]) in (0, 1)
    assert G.main([], env={}, names=[]) == 0   # not strict: still a warning
    print("ok strict")
_strict()
