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
