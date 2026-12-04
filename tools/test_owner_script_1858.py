"""#1858: the allow-rule owner script: --check changes nothing, unknown flag exit 2, backup + undo, idempotent, unexpected file -> nothing changed,
and every rule matches only its exact helper command (no other helper, no shell chaining). Every helper op exists in tools/runner/tiers.json.
Run: python3 tools/test_owner_script_1858.py"""
import importlib.util, json, subprocess, sys, tempfile
from pathlib import Path
HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("owner1858", HERE / "owner_scripts" / "1858_allow_rules.py")
S = importlib.util.module_from_spec(spec); spec.loader.exec_module(S)

# helper list is backed by the real allow-list (no invented ops)
ops = json.loads((HERE / "runner" / "tiers.json").read_text(encoding="utf-8"))["dot_ops"]
for _, p in S.HELPERS:
    if "dot_ops.py" in p: assert p.rsplit(" ", 1)[1] in ops, p
for _, p in S.HELPERS: assert (HERE.parent / p.split()[1]).exists(), f"helper file missing: {p}"
# no broad rule
for r in S.rules(): assert r.startswith("Bash(python3 tools/runner/") and r.endswith(":*)") and "*" not in r[:-3], r

# the rule matches only the exact command
rl = S.rule("python3 tools/runner/relay.py record")
assert S.matches(rl, 'python3 tools/runner/relay.py record "hello"')
assert not S.matches(rl, "python3 tools/runner/relay.py verify rl-1 x"), "other subcommand"
assert not S.matches(rl, "python3 tools/runner/relay.pyx record x"), "other file"
assert not S.matches(rl, "python3 tools/runner/relay.py recordx"), "word boundary"
for evil in ('python3 tools/runner/relay.py record x; rm -rf ~', 'python3 tools/runner/relay.py record x && id', 'python3 tools/runner/relay.py record $(id)',
             'python3 tools/runner/relay.py record x | sh', 'python3 tools/runner/relay.py record x\nid', 'python3 tools/runner/relay.py record `id`'):
    assert not S.matches(rl, evil), evil
for r in S.rules():
    for other in S.HELPERS:
        c = other[1] + ' --arg x=1'
        assert S.matches(r, c) == (r == S.rule(other[1])), (r, c)

def root(text=None):
    t = Path(tempfile.mkdtemp(prefix="t1858-")); (t / ".claude").mkdir()
    if text is not None: (t / S.SETTINGS).write_text(text, encoding="utf-8")
    return t
def snap(t): return {p.relative_to(t).as_posix(): p.read_bytes() for p in t.rglob("*") if p.is_file()}
BASE = json.dumps({"hooks": {"x": 1}, "permissions": {"allow": ["Bash(ls:*)"], "deny": ["Bash(rm:*)"]}})

t = root(BASE); bk = Path(tempfile.mkdtemp(prefix="bk1858-")); before = snap(t)
assert S.main(check=True, root=t, backup_dir=bk / "b") == 0 and snap(t) == before and not (bk / "b").exists(), "--check changes nothing"
assert S.main(root=t, backup_dir=bk / "b") == 0
d = json.loads((t / S.SETTINGS).read_text(encoding="utf-8"))
assert d["hooks"] == {"x": 1} and d["permissions"]["deny"] == ["Bash(rm:*)"] and d["permissions"]["allow"][0] == "Bash(ls:*)", "rest untouched"
assert set(S.rules()) <= set(d["permissions"]["allow"])
baks = list((bk / "b").iterdir()); assert len(baks) == 1 and baks[0].read_text(encoding="utf-8") == BASE, "backup holds the old file"
after = snap(t); assert S.main(root=t, backup_dir=bk / "b2") == 0 and snap(t) == after and not (bk / "b2").exists(), "second run: nothing, no backup"
# no file yet: created, undo = delete
t = root(); assert S.main(root=t, backup_dir=bk / "n") == 0 and set(S.rules()) <= set(json.loads((t / S.SETTINGS).read_text())["permissions"]["allow"])
# unexpected: not JSON, wrong shape -> nothing changed
for bad in ("{nope", "[1]", json.dumps({"permissions": {"allow": "x"}})):
    t = root(bad); b = snap(t); assert S.main(root=t, backup_dir=bk / "x") == 1 and snap(t) == b and not (bk / "x").exists(), bad

# CLI: unknown flag exit 2, no change
script = HERE / "owner_scripts" / "1858_allow_rules.py"
for flags in (["--bogus"], ["--check", "--bogus"]):
    r = subprocess.run([sys.executable, str(script), *flags], capture_output=True, text=True); assert r.returncode == 2, flags
print("ok #1858 allow-rule owner script")
