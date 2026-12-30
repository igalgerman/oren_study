"""#2025 owner_apply: runs an allow-listed owner script by itself; refuses the rest and files one owner to-do item.
Run: python3 tools/runner/test_owner_apply.py"""
import os, tempfile, json, hashlib
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
from pathlib import Path
import owner_apply as A

D = Path(tempfile.mkdtemp()); HOME = Path(tempfile.mkdtemp())
GOOD = '''import argparse, sys
ap = argparse.ArgumentParser(allow_abbrev=False); ap.add_argument("--check", action="store_true"); a = ap.parse_args()
# backup first
print("CHECK ok" if a.check else "Done. Undo: rm x")
'''
def put(name, text): (D / name).write_text(text); return name
def allow(*names): return {"kinds": {"k": list(names)}}
todos = []
def go(name, al, approved=True, **kw):
    todos.clear()
    if approved: A.approve(al, home=HOME, gate_open=True)
    return A.apply(name, scripts=D, allow=al, home=HOME, todo=lambda t: todos.append(t), **kw)

# allowed + approved: runs, one line says what/backup/undo, audit row written, no todo
n = put("1_ok.py", GOOD); r = go(n, allow(n))
assert r[0] == "ran" and "Undo" in r[1] and not todos, r
assert (HOME / "owner_apply" / "audit.jsonl").read_text().count("1_ok.py") >= 1

# unknown kind (not in the allow-list): refused + one todo
put("2_x.py", GOOD); r = go("2_x.py", allow("1_ok.py")); assert r[0] == "refused" and len(todos) == 1, (r, todos)

# failing --check: refused, the real run never happens (marker file absent)
mark = D / "marker"
n = put("3_bad.py", GOOD.replace('print("CHECK ok"', f'sys.exit(1) if a.check else print("CHECK ok"').replace("# backup", f"open(r'{mark}','w') if not a.check else 0  # backup"))
assert str(mark) in (D / n).read_text() and "sys.exit(1)" in (D / n).read_text()   # the edit really applied
r = go(n, allow(n)); assert r[0] == "refused" and len(todos) == 1 and not mark.exists(), (r, todos)

# hard stops: settings / permissions / instruction files / secrets / force push
for i, bad in enumerate(['Path(".claude/settings.json")', 'open("CLAUDE.md","w")', '"permissions"', 'gh secret set X',
                         'api.cloudflare.com token', 'git push --force', 'getpass.getpass()']):
    n = put(f"4_{i}.py", GOOD + f"\n# {bad}\n"); r = go(n, allow(n))
    assert r[0] == "refused" and "hard stop" in r[1] and len(todos) == 1, (bad, r)

# script without --check / Undo / backup is refused
n = put("5_nocheck.py", "print('hi')\n"); r = go(n, allow(n)); assert r[0] == "refused", r

# the allow-list needs the owner's word: not approved -> refused; changed after approval -> refused
n = put("6_ok.py", GOOD); r = go(n, allow(n), approved=False); assert r[0] == "refused" and "approv" in r[1], r
al = allow(n); A.approve(al, home=HOME, gate_open=True); al2 = allow(n, "7.py")
todos.clear(); r = A.apply(n, scripts=D, allow=al2, home=HOME, todo=todos.append); assert r[0] == "refused" and "approv" in r[1], r
# approve without an open owner gate does nothing
H2 = Path(tempfile.mkdtemp()); assert A.approve(al, home=H2, gate_open=False) is False and not A.approved(al, H2)

# the real allow-list: first two cases are listed, and a settings/secret script of the repo is not
real = A.load_allow(); flat = [s for v in real["kinds"].values() for s in v]
assert "796_game_checkout.py" in flat and "2010_slack_dot_channels.py" in flat
assert "862_merge_secrets.py" not in flat and "1837_config_local.py" not in flat
# every listed script that exists passes the hard stops
for s in flat:
    p = A.SCRIPTS / s
    if p.exists(): assert A.hard_stop(p.read_text(encoding="utf-8")) is None, s
print("owner_apply ok")

# #2025 review fix: the tick runs every listed script by itself (no owner action), once; refusals file a todo, at most once a day
import time as _t
D2 = Path(tempfile.mkdtemp()); H3 = Path(tempfile.mkdtemp()); calls = []
for nm in ("a.py", "b.py"): (D2 / nm).write_text(GOOD)
al = {"kinds": {"k1": ["a.py"], "k2": ["b.py", "missing.py"]}}
todos.clear(); out = A.tick(scripts=D2, allow=al, home=H3, todo=todos.append, now=1000, gate=lambda: False)
assert out == [] and not A.approved(al, H3), out        # gate closed, not approved: quiet, nothing runs, no todo
out = A.tick(scripts=D2, allow=al, home=H3, todo=todos.append, now=1000, gate=lambda: True)   # gate OPEN: the tick records the approval itself
assert A.approved(al, H3)
assert sorted(r[1].split()[0] for r in out if r[0] == "ran") == ["a.py", "b.py"] and not todos, (out, todos)   # missing.py is skipped, not an error
assert A.tick(scripts=D2, allow=al, home=H3, todo=todos.append, now=2000) == []        # ran once: not again
(D2 / "c.py").write_text("print(1)"); al["kinds"]["k3"] = ["c.py"]; A.approve(al, home=H3, gate_open=True)
todos.clear(); A.tick(scripts=D2, allow=al, home=H3, todo=todos.append, now=3000); assert len(todos) == 1
A.tick(scripts=D2, allow=al, home=H3, todo=todos.append, now=3100); assert len(todos) == 1   # refusal repeats only after a day
A.tick(scripts=D2, allow=al, home=H3, todo=todos.append, now=3000 + 86500); assert len(todos) == 2
# review fix: gate stays OPEN, the list changes after the owner's word -> the tick does NOT re-approve; nothing runs; one to-do item a day
D4 = Path(tempfile.mkdtemp()); H4 = Path(tempfile.mkdtemp()); (D4 / "a.py").write_text(GOOD); (D4 / "n.py").write_text(GOOD)
al4 = {"kinds": {"k": ["a.py"]}}; (D4 / "a.py").write_text(GOOD); todos.clear()
assert A.tick(scripts=D4, allow=al4, home=H4, todo=todos.append, now=10, gate=lambda: True)[0][0] == "ran"
al4["kinds"]["k"].append("n.py")                       # a merged PR widens the list
assert not A.approved(al4, H4)
assert A.tick(scripts=D4, allow=al4, home=H4, todo=todos.append, now=20, gate=lambda: True) == [] and len(todos) == 1, todos
assert A.tick(scripts=D4, allow=al4, home=H4, todo=todos.append, now=30, gate=lambda: True) == [] and len(todos) == 1
assert A.main_approve_changed(al4, H4, "wrong") is False and not A.approved(al4, H4)
assert A.main_approve_changed(al4, H4, A.digest(al4)[:12]) is True and A.approved(al4, H4)   # the owner confirms the exact digest
assert [r[0] for r in A.tick(scripts=D4, allow=al4, home=H4, todo=todos.append, now=40, gate=lambda: True)] == ["ran"]   # n.py now runs
# the watchdog calls the tick
assert "owner_apply" in (Path(__file__).parent / "watchdog.py").read_text(encoding="utf-8")
# 796_game_checkout.py exists, follows the template rules and passes the hard stops
s = A.SCRIPTS / "796_game_checkout.py"; src = s.read_text(encoding="utf-8")
assert A.hard_stop(src) is None and "--check" in src and "Undo" in src and "backup" in src.lower()
import subprocess, sys
assert subprocess.run([sys.executable, str(s), "--bogus"], capture_output=True).returncode == 2
# #6495: a clone already next to the checkout, named like the game repo, is used: no second clone
import importlib.util, tomllib
spec = importlib.util.spec_from_file_location("s796", s); S = importlib.util.module_from_spec(spec); spec.loader.exec_module(S)
def world(origin):
    top = Path(tempfile.mkdtemp()); root = top / "main"; (root / "tools" / "runner").mkdir(parents=True)
    # the real shape before the cutover: projects.toml still names THIS repo for the game; the copy's repo is `game_repo` of the runner config, as in mirror.py
    (root / "projects.toml").write_text('default = "infra"\n[project.game]\nrepo = "o/main"\n[project.infra]\nrepo = "o/main"\n', encoding="utf-8")
    (root / "tools" / "runner" / "config.toml").write_text('repo = "o/main"\ngame_repo = "o/the-game"\n', encoding="utf-8")
    subprocess.run(["git", "init", "-q", "-b", "main", str(top / "the-game")], check=True)
    subprocess.run(["git", "-C", str(top / "the-game"), "remote", "add", "origin", origin], check=True)
    return top, root
def no_clone(repo, target): raise AssertionError("a second clone")
top, root = world("https://github.com/o/the-game.git"); loc = root / S.LOCAL
assert S.main(check=True, root=root, backup_dir=top / "bak", clone=no_clone) == 0 and not loc.exists()
assert S.main(root=root, backup_dir=top / "bak", clone=no_clone) == 0
assert tomllib.loads(loc.read_text(encoding="utf-8"))["game_checkout"] == (top / "the-game").as_posix()
assert S.main(root=root, backup_dir=top / "bak", clone=no_clone) == 0      # already done
top, root = world("https://github.com/o/other.git")                          # a folder of that name that is another repo: nothing changes
assert S.main(root=root, backup_dir=top / "bak", clone=no_clone) == 1 and not (root / S.LOCAL).exists()
# #6495 (30 Dec): the setting is top level, where the runner reads it; a line inside a section is moved; a file that would not parse is never written
import contextlib, io, localcfg
def run(before, **kw):
    top, root = world("https://github.com/o/the-game.git"); loc = root / S.LOCAL; want = (top / "the-game").as_posix()
    text = before.replace("WANT", want); loc.write_text(text, encoding="utf-8")
    out = io.StringIO()
    with contextlib.redirect_stdout(out): rc = S.main(root=root, backup_dir=top / "bak", clone=no_clone, **kw)
    return rc, out.getvalue(), loc, text, want, root
def read_by_runner(root): return localcfg.load_file(root / "tools/runner/config.toml")
SECTION = 'max_core = 2\n\n[some_section]\nworker = "sonnet"\n'
LINE = 'game_checkout = "WANT"\n'
for before, says in ((SECTION, "would write"), (SECTION + LINE, "would move"), (SECTION + LINE + LINE, "would move")):
    rc, out, loc, text, want, root = run(before, check=True)
    assert rc == 0 and says in out and "Already done" not in out and loc.read_text(encoding="utf-8") == text, (before, out)
    rc, out, loc, text, want, root = run(before)
    got = read_by_runner(root)
    assert rc == 0 and got["game_checkout"] == want and got["max_core"] == 2 and got["some_section"] == {"worker": "sonnet"}, (before, out, got)
    after = loc.read_text(encoding="utf-8")
    with contextlib.redirect_stdout(io.StringIO()) as again: assert S.main(root=root, backup_dir=root.parent / "bak", clone=no_clone) == 0
    assert "Already done" in again.getvalue() and loc.read_text(encoding="utf-8") == after
rc, out, loc, text, want, root = run(LINE + SECTION)                           # already correct
assert rc == 0 and "Already done" in out and loc.read_text(encoding="utf-8") == text
rc, out, loc, text, want, root = run(SECTION + 'broken = \n')                  # it would not parse: nothing changes
assert rc == 1 and "does not parse" in out and loc.read_text(encoding="utf-8") == text
rc, out, loc, text, want, root = run(SECTION + 'game_checkout = "/elsewhere"\n')   # another folder, also inside a section: nothing changes
assert rc == 1 and "another folder" in out and loc.read_text(encoding="utf-8") == text
print("owner_apply tick ok")
