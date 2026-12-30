# Tests for #840: the runner's mechanical main merge + rebuild (no model). python3 tools/runner/test_mechsync.py
import os, subprocess, sys, tempfile
os.environ["OREN_TEST"] = "1"   # guard: set before importing runner modules
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import mechsync as m

# pure
t = "default 60\nactivities 180  # why\nx 90\nactivities 120\nx 150\n<<<<<<< a\ny 5\n=======\n>>>>>>> b\n"
d = m.dedupe_budget(t)
assert d == "default 60\nactivities 180  # why\nx 150\ny 5\n", repr(d)
assert m.duplicates(t) == ["activities", "x"] and m.duplicates(d) == []
assert m.split_conflicts(["oren2/index.html", "oren2/tests/budget.txt", "a.js"]) == (["oren2/index.html", "oren2/tests/budget.txt"], ["a.js"])
# the real budget.txt names every suite once; .gitattributes has the union driver (game-tree-optional, #1378: GAME files, checked only while they are here)
root = Path(__file__).resolve().parents[2]
if (root / "oren2/tests/budget.txt").exists():   # game-tree-ok (#1378): checked only while the game tree is here
    assert m.duplicates((root / "oren2/tests/budget.txt").read_text(encoding="utf-8")) == [], "budget.txt names a suite twice"   # game-tree-ok (#1378): inside the exists() check
    assert "oren2/tests/budget.txt merge=union" in (root / ".gitattributes").read_text(encoding="utf-8")
print("ok #840 pure + budget.txt")

base = Path(tempfile.mkdtemp(prefix="mech-"))
def G(cwd, *a):
    p = subprocess.run(["git", *a], cwd=cwd, capture_output=True, text=True); assert p.returncode == 0, (a, p.stdout, p.stderr); return p.stdout.strip()
def real_run(cmd, cwd=None, log=None, **k):
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True); return p.returncode, p.stdout + p.stderr
BUILD = ("import pathlib\nd=pathlib.Path(__file__).parent\ns='<html>'+(d/'talents.js').read_text()+(d/'arcade.js').read_text()\n"
         "(d/'index.html').write_text(s)\n(d/'cf'/'public'/'index.html').write_text('site '+s)\n")
def build(dev): subprocess.run([sys.executable, "build_talents.py"], cwd=dev / "oren2", check=True)
def put(dev, name, text): (dev / name).write_text(text, encoding="utf-8", newline="\n")

def scenario(name):
    s = base / name; s.mkdir()
    G(s, "init", "-q", "--bare", "-b", "main", "origin.git")
    G(s, "clone", "-q", str(s / "origin.git"), "dev"); dev = s / "dev"
    for c in ("user.email t@t", "user.name t"): G(dev, "config", *c.split())
    (dev / "oren2" / "cf" / "public").mkdir(parents=True); (dev / "oren2" / "tests").mkdir()
    put(dev, "oren2/build_talents.py", BUILD); put(dev, "oren2/talents.js", "t1\n"); put(dev, "oren2/arcade.js", "a1\n")
    put(dev, "oren2/tests/budget.txt", "default 60\nfoo 90\n"); put(dev, ".gitattributes", "oren2/tests/budget.txt merge=union\n")
    build(dev); G(dev, "add", "-A"); G(dev, "commit", "-qm", "m0"); G(dev, "push", "-q", "origin", "main")
    G(dev, "checkout", "-qb", "lane/1")
    return dev
def lane_commit(dev, msg, rebuild=True):
    if rebuild: build(dev)
    G(dev, "add", "-A"); G(dev, "commit", "-qm", msg); G(dev, "push", "-q", "origin", "lane/1")
def on_main(dev, fn, msg):
    G(dev, "checkout", "-q", "main"); fn(); build(dev); G(dev, "add", "-A"); G(dev, "commit", "-qm", msg); G(dev, "push", "-q", "origin", "main"); G(dev, "checkout", "-q", "lane/1")
def sync(dev): return m.sync(real_run, dev, "origin", "main", "lane/1")
def idx(dev): return G(dev, "show", "origin/lane/1:oren2/index.html")

# 1. stale build, main did not move -> rebuild pushed (the CI #503 check would be red; no FIX round)
dev = scenario("stale"); put(dev, "oren2/arcade.js", "a2\n"); lane_commit(dev, "lane without rebuild", rebuild=False)
rc, out, new = sync(dev)
assert rc == 0 and new == G(dev, "rev-parse", "origin/lane/1"), (rc, out)
assert idx(dev) == "<html>t1\na2" and G(dev, "show", "origin/lane/1:oren2/cf/public/index.html") == "site <html>t1\na2"
assert sync(dev) == (0, "", ""), "second call: nothing to do, nothing pushed"
print("ok #840 stale build -> rebuild push")

# 2. conflict only in the built files -> rebuilt from the merged sources
dev = scenario("built"); put(dev, "oren2/arcade.js", "a2 lane\n"); lane_commit(dev, "lane")
on_main(dev, lambda: put(dev, "oren2/talents.js", "t2 main\n"), "main")
rc, out, new = sync(dev)
assert rc == 0 and new, (rc, out)
assert idx(dev) == "<html>t2 main\na2 lane", idx(dev)
assert G(dev, "show", "origin/lane/1:oren2/cf/public/index.html") == "site " + idx(dev)
assert G(dev, "status", "--porcelain") == ""
print("ok #840 built-file conflict -> rebuilt")

# 3. budget.txt: both sides add the same suite -> one line per suite, the higher budget
dev = scenario("budget")
with open(dev / "oren2/tests/budget.txt", "a") as f: f.write("bar 100\n")
lane_commit(dev, "lane budget")
on_main(dev, lambda: open(dev / "oren2/tests/budget.txt", "a").write("bar 200\nbaz 30\n"), "main budget")
rc, out, new = sync(dev)
assert rc == 0, (rc, out)
b = G(dev, "show", "origin/lane/1:oren2/tests/budget.txt").splitlines()
assert m.duplicates("\n".join(b)) == [] and "bar 200" in b and "bar 100" not in b and "baz 30" in b and "foo 90" in b, b
# same without the union driver (a real conflict in budget.txt): still solved
dev = scenario("budget2"); put(dev, ".gitattributes", ""); lane_commit(dev, "no driver")
with open(dev / "oren2/tests/budget.txt", "a") as f: f.write("bar 100\n")
lane_commit(dev, "lane budget")
on_main(dev, lambda: open(dev / "oren2/tests/budget.txt", "a").write("bar 200\n"), "main budget")
rc, out, new = sync(dev)
assert rc == 0, (rc, out)
b = G(dev, "show", "origin/lane/1:oren2/tests/budget.txt").splitlines()
assert b.count("bar 200") == 1 and "bar 100" not in b and not any(x.startswith(("<", "=", ">")) for x in b), b
print("ok #840 budget conflict -> one line per suite")

# 4. another file conflicts -> not solved here: merge aborted, rc 2 names the file (the resolver gets it)
dev = scenario("other"); put(dev, "oren2/talents.js", "t lane\n"); lane_commit(dev, "lane")
on_main(dev, lambda: put(dev, "oren2/talents.js", "t main\n"), "main")
head = G(dev, "rev-parse", "HEAD"); rc, out, new = sync(dev)
assert rc == 2 and "oren2/talents.js" in out and new == "", (rc, out)
assert G(dev, "rev-parse", "HEAD") == head and G(dev, "status", "--porcelain") == "", "merge aborted, nothing pushed"
assert G(dev, "rev-parse", "origin/lane/1") == head
print("ok #840 other conflict -> resolver")

# 5. #5547: the EARLY sync (before the review, before the merge card) pushes only when main changed a file of the PR. Every push is a whole CI run and cancels the
# running one; 163 of the 328 runner pushes on 24-25 Dec were early ones for a main that touched nothing of the PR, on a head that was replaced before it merged.
import types
def early(pr_files, main_files, broken=""):
    """The real early_update with git's answers given: files the PR changed / files main changed since they split; broken = the git command that fails."""
    calls = []
    def run(cmd, cwd=None, log=None, **k):
        if broken and broken in cmd: return 128, "fatal: bad revision 'x'"
        if "merge-base" in cmd: return 0, "b" * 40 + "\n"
        if "diff" in cmd: return 0, "\n".join(main_files if cmd[-1] == "origin/main" else pr_files) + "\n"
        return 0, ""
    R = types.SimpleNamespace(REMOTE="origin", BRANCH="main", run=run, mech_root=lambda: (".", ""), log_to=lambda log, t: calls.append(t),
                              mech_update=lambda pr, br, log=None: calls.append("SYNC") or (0, "", "f" * 40))
    return m.early_update(R, 9, "lane/1"), calls
res, calls = early(["tools/a.py", "docs/a.md"], ["tools/b.py"])
assert res == (0, "", "") and len(calls) == 1 and "#5547" in calls[0], "main changed other files only: no push, one log line: %r" % calls
assert early(["tools/a.py", "docs/a.md"], ["tools/b.py", "docs/a.md"]) == ((0, "", "f" * 40), ["SYNC"]), "main changed a file of the PR: synced as before"
assert early(["oren2/talents.js"], ["tools/b.py"])[1] == ["SYNC"], "a game PR can have a stale build: always synced"   # game-tree-ok: only a path name, nothing is read
for cmd in ("fetch", "merge-base", "diff"): assert early(["tools/a.py"], ["tools/b.py"], broken=cmd)[1] == ["SYNC"], cmd + " unreadable: synced as before"
assert early([], ["tools/b.py"])[1] == ["SYNC"], "no PR files read: synced as before"
print("ok #5547 early sync only when main touches the PR's files")

# the runner uses it: before the review, before the merge, with a log line + one PR comment
src, gate = ((Path(__file__).parent / f).read_text(encoding="utf-8") for f in ("runner.py", "merge.py"))      # #5713: the merge gate is in merge.py
ci = gate.split("def _ci_integrate", 1)[1]
assert "return _R().mechsync.early_update(_R(), pr, br, log, **_R().urgent_kw(n))" in ci and "rc, out, new = _R().mech_update(pr, br, log, **_R().urgent_kw(n))" in ci, "#5547: early before the merge card, always before the merge"
assert src.index("mechsync.early_update(sys.modules[__name__], pr, _br or branch_of(n), log, **urgent_kw(n))") < src.index('cloud_review(n, pr, rred')
assert "Runner: merged main + rebuilt" in gate and "[runner] #840" in gate
print("ok #840 wired before review and merge")
