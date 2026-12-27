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
assert ok(head_after(lambda: write(dev, "docs/agents/flow-owner-questions.md", "x\n"))) is False, "rule doc (approval rules)"
assert ok(head_after(lambda: write(dev, "docs/adr/0001.md", "x\n"))) is False, "adr"
assert ok(head_after(lambda: write(dev, "HOWTO.md", "x\n"))) is False and ok(head_after(lambda: write(dev, "GLOSSARY.md", "x\n"))) is False
assert ok(head_after(lambda: write(dev, "oren2/tests/run.sh", "x\n"))) is False, "test runner is code"
assert ok(head_after(lambda: write(dev, "oren2/tests/walk.js", "x\n"))) is False, "test helper is code"
assert ok(head_after(lambda: write(dev, "oren2/tests/new.test.js", "x\n"))) is True
assert ok(head_after(lambda: write(dev, "tools/runner/scenarios_5523/x.py", "x\n"))) is True, "#3557: a factory scenario is a test"
assert ok(head_after(lambda: write(dev, "tools/runner/scenarios_5523/x.json", "x\n"))) is False and ok(head_after(lambda: write(dev, "tools/scenarios_5523/x.py", "x\n"))) is False, "only the scenario files themselves"
assert ok(head_after(lambda: write(dev, ".claude/settings.json", "{}\n"))) is False
assert ok(head_after(lambda: write(dev, "CLAUDE.md", "x\n"))) is False
assert ok(head_after(lambda: write(dev, "ORCHESTRATOR.md", "x\n"))) is False, "role rules"
assert ok(head_after(lambda: write(dev, "tools/split/game_CLAUDE.md", "x\n"))) is False, "a CLAUDE.md copy"
assert ok(head_after(lambda: write(dev, "tools/runner/credit_jobs/x.md", "x\n"))) is False, "#4731: an agent prompt .md under tools/ is a rule, not a doc"
assert ok(head_after(lambda: write(dev, "tools/runner/prompts/x.md", "x\n"))) is False, "#4731: any .md under tools/ is an agent prompt"
assert ok(head_after(lambda: write(dev, "tools/.hidden/notes.md", "x\n"))) is False, "hidden path"
assert ok("0" * 40) is False and ok(old) is False, "unknown head / no change is not a harmless delta (the plain carry handles it)"

# the carry: approver same-scope + green CI needed
new = head_after(lambda: write(dev, "tools/test_x.py", "t5\n"))
card = lambda: {"body": f"x\nmerge-ok PR #9 head {old}", "user": {"login": "igalgerman"}}
trust.login = lambda c: "igalgerman"
_MAP = {}
M.carry_map = lambda: _MAP
M.carry = lambda pr, o_, n_: _MAP.__setitem__(f"{pr}:{n_}", o_) or True
import owner_q as OQ
_ST = {}
OQ._state = lambda: _ST; OQ._save = lambda st: None      # the real _note_carried / carry_note run against this in-memory state
args = (9, new, [card()], git(dev), "origin/main")
assert M.soft_carry(*args, approved=lambda: False, green=lambda: True) is False, "no approver same-scope verdict"
assert M.soft_carry(*args, approved=lambda: True, green=lambda: False) is False, "CI not green"
assert not _MAP and not _ST
assert M.soft_carry(*args, approved=lambda: True, green=lambda: True) is True and _MAP == {f"9:{new}": old}
assert _ST["merge_carry_note"] == {f"9:{new}": M.CARRIED_LINE} and M.carry_note(9) == M.CARRIED_LINE, "the card line is really stored"
import owner_cards as OC
row = OC.merge_rows([{"text": f"{M.PREFIX}: PR #9 - t. {M.REVIEW_NAME}: ok. בדיקות אוטומטיות: עברו. גרסה {old[:7]}. merge-ok PR #9 head {old}", "key": "k"}])
assert row and row[0]["note"] == M.CARRIED_LINE and M.CARRIED_LINE in OC.day_table([{"text": f"{M.PREFIX}: PR #9 - t. {M.REVIEW_NAME}: ok. בדיקות אוטומטיות: עברו. גרסה {old[:7]}. merge-ok PR #9 head {old}", "key": "k"}]), "the card line is shown"
_ST.clear()
# retry: CI / approver pending on the first check must not stop the carry on a later check (_TRIED)
import types, sys
state = {"green": False}
fr = types.SimpleNamespace(mech_root=lambda: (str(dev), ""), run=lambda c, cwd=None: run(c, cwd=cwd), REMOTE="origin", BRANCH="main", RUNS=Path(os.environ["RUNNER_RUNS"]),
    gh=lambda *a: (0, "{}" if a[1:2] == ("view",) else "[]"), pr_field=lambda js, n: "", pr_issues=lambda b: [1],
    _approved_for=lambda pr, h, i: True, read_checks=lambda pr: [], pr_rest=__import__("pr_rest"), checks_green=lambda c: state["green"])
sys.modules["runner"] = fr; M._TRIED.clear(); _MAP.clear()
M.card_heads = lambda pr, qcs: [old]
G(dev, "update-ref", "refs/remotes/origin/main", "main")
assert M.auto_carry_live(9, new, []) is False and not _MAP, "CI pending: nothing carried yet"
state["green"] = True
assert M.auto_carry_live(9, new, []) is True and _MAP == {f"9:{new}": old}, "CI turned green on a later check: carried"
code = head_after(lambda: write(dev, "tools/x.py", "a = 9\n")); _MAP.clear()
assert M.soft_carry(9, code, [card()], git(dev), "origin/main", approved=lambda: True, green=lambda: True) is False and not _MAP, "code change asks again"
print("ok #4719 harmless carry")
