"""#4719: the owner's merge yes carries to a new head that differs from the approved head ONLY in test files, docs or a merge of main,
when the Opus approver approved the new head (same scope) and CI is green; any non-test code, permission/settings/secret path = asked again. Real git, local only.
Run: python3 tools/runner/test_4719_carry_harmless.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import subprocess
from pathlib import Path
import mechsync as MS, merge_ok as M, trust

base = Path(tempfile.mkdtemp(prefix="harmless-"))
def G(cwd, *a):
    p = subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", *a], cwd=cwd, capture_output=True, text=True); assert p.returncode == 0, (a, p.stdout, p.stderr); return p.stdout.strip()
def run(cmd, cwd=None, log=None, **k):
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True); return p.returncode, p.stdout + p.stderr
def write(d, name, text): p = d / name; p.parent.mkdir(parents=True, exist_ok=True); p.write_text(text, encoding="utf-8", newline="\n")
git = lambda wt: (lambda a: run(["git", *a], cwd=str(wt)))

dev = base / "dev"; dev.mkdir(); G(dev, "init", "-q", "-b", "main")
write(dev, "tools/x.py", "a = 1\n"); write(dev, "docs/a.md", "a\n"); write(dev, "tools/test_x.py", "t1\n"); write(dev, "other.txt", "o\n")
G(dev, "add", "-A"); G(dev, "commit", "-q", "-m", "base")
G(dev, "update-ref", "refs/remotes/origin/main", "HEAD")          # the main the PR is measured against (local ref, nothing is sent anywhere)
G(dev, "checkout", "-q", "-b", "lane/1"); write(dev, "tools/x.py", "a = 2\n"); G(dev, "commit", "-qam", "pr")
old = G(dev, "rev-parse", "HEAD")
def head_after(edit):
    G(dev, "reset", "-q", "--hard", old); edit(); G(dev, "add", "-A"); G(dev, "commit", "-q", "-m", "more"); return G(dev, "rev-parse", "HEAD")
ok = lambda new: MS.harmless_delta(git(dev), old, new, "origin/main", M.harmless_path)

# harmless: a test edit, a docs edit, both
assert ok(head_after(lambda: write(dev, "tools/test_x.py", "t2\n"))) is True, "two-line test edit"
assert ok(head_after(lambda: write(dev, "docs/a.md", "a changed\n"))) is True, "docs edit"
assert ok(head_after(lambda: (write(dev, "tools/test_x.py", "t3\n"), write(dev, "docs/new.md", "n\n")))) is True
# must ask: tests PLUS one code line; code only; settings / secrets / permission paths
assert ok(head_after(lambda: (write(dev, "tools/test_x.py", "t4\n"), write(dev, "tools/x.py", "a = 3\n")))) is False, "tests + one code line"
assert ok(head_after(lambda: write(dev, "other.txt", "o2\n"))) is False, "non-test code"
assert ok(head_after(lambda: write(dev, ".github/workflows/ci.yml", "permissions: write-all\n"))) is False
assert ok(head_after(lambda: write(dev, "docs/secrets_token.md", "x\n"))) is False, "secret-named path"
assert ok(head_after(lambda: write(dev, "tools/runner/test_approver.py", "t\n"))) is False, "approval rules test file"
assert ok(head_after(lambda: write(dev, ".claude/settings.json", "{}\n"))) is False
assert ok(head_after(lambda: write(dev, "CLAUDE.md", "x\n"))) is False
assert ok("0" * 40) is False and ok(old) is False, "unknown head / no change is not a harmless delta (the plain carry handles it)"

# the carry: approver same-scope + green CI needed
new = head_after(lambda: write(dev, "tools/test_x.py", "t5\n"))
card = lambda: {"body": f"x\nmerge-ok PR #9 head {old}", "user": {"login": "igalgerman"}}
trust.login = lambda c: "igalgerman"
_MAP = {}
M.carry_map = lambda: _MAP
M.carry = lambda pr, o_, n_: _MAP.__setitem__(f"{pr}:{n_}", o_) or True
noted = []
M._note_carried = lambda pr, head, text: noted.append((pr, head, text))
args = (9, new, [card()], git(dev), "origin/main")
assert M.soft_carry(*args, approved=lambda: False, green=lambda: True) is False, "no approver same-scope verdict"
assert M.soft_carry(*args, approved=lambda: True, green=lambda: False) is False, "CI not green"
assert not _MAP and not noted
assert M.soft_carry(*args, approved=lambda: True, green=lambda: True) is True and _MAP == {f"9:{new}": old}
assert noted and "carried over, only tests changed" in noted[0][2], noted
code = head_after(lambda: write(dev, "tools/x.py", "a = 9\n")); _MAP.clear(); noted.clear()
assert M.soft_carry(9, code, [card()], git(dev), "origin/main", approved=lambda: True, green=lambda: True) is False and not _MAP, "code change asks again"
print("ok #4719 harmless carry")
