"""#5296: owner_run.py with no keyboard input (the command pasted in the chat with `!`): no traceback, says nothing was changed and how to confirm;
the ready command carries --yes and works with closed stdin. Secret, money and own-step scripts still need a terminal (each kind: test_owner_run.py, #5968).
Run: python3 tools/test_owner_run_noinput.py"""
import json, subprocess, sys, tempfile
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); import owner_run as R

def setup(reg):
    t = Path(tempfile.mkdtemp(prefix="t5296-")); sd = t / "scripts"; sd.mkdir(); root = t / "repo"; root.mkdir(); (t / "home").mkdir()
    for e in reg:
        (sd / e["file"]).write_text("import sys\nif '--check' in sys.argv: sys.exit(0)\n"
                                    f"open('log','a').write('{e['id']}'); print('Done. Undo: none')\n", encoding="utf-8")
    (sd / "registry.json").write_text(json.dumps({"scripts": reg}), encoding="utf-8")
    return t, sd, root

E = lambda i, **k: dict({"id": i, "file": f"{i}_x.py", "status": "pending", "kind": "owner-only", "reason": "settings", "added": "2026-12-06T00:00:00Z"}, **k)

def closed(reg, only, yes=False):
    """The real default `input` with stdin closed, in a child process."""
    t, sd, root = setup(reg)
    code = (f"import sys; sys.path.insert(0, {str(HERE)!r}); import owner_run as R\n"
            f"sys.exit(R.main(root={str(root)!r}, scripts_dir={str(sd)!r}, home={str(t / 'home')!r}, backup_root={str(t / 'bak')!r}, only={only!r}, yes={yes}))")
    p = subprocess.run([sys.executable, "-c", code], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=120)
    log = (root / "log").read_text() if (root / "log").exists() else ""
    return p.returncode, p.stdout + p.stderr, log, t

# no input, no --yes: plain words, no traceback, nothing changed, the command to confirm with
rc, out, log, t = closed([E("1")], "1")
assert rc == 1 and "Traceback" not in out and log == "" and not (t / "bak").exists(), (rc, out)
assert "nothing was changed" in out.lower() and "--only 1 --yes" in out, out
# the ready command (--yes) runs with closed stdin, its needed script too
rc, out, log, _ = closed([E("1"), E("2", needs="1")], "2", yes=True)
assert rc == 0 and log == "12" and "Traceback" not in out, (rc, out, log)
# a secret or an irreversible delete still needs a terminal: --yes changes nothing and the plain command says where to run it
for extra in (dict(secret=True, reason="secret"), dict(reason="delete")):
    reg = [E("1", **extra)]
    rc, out, log, _ = closed(reg, "1", yes=True)
    assert rc == 1 and log == "" and "Traceback" not in out and "terminal" in out, (rc, out)
    rc, out, log, _ = closed(reg, "1")
    assert rc == 1 and log == "" and "Traceback" not in out and "terminal" in out and "--yes" not in out, (rc, out)

# the one command given to the owner: --yes where it works
reg = [E("1"), E("2", secret=True, reason="secret"), E("3", reason="delete"), E("4", needs="2")]
t, sd, root = setup(reg); cfg = {"owner_python": "P:/py", "main_checkout": "M:/r"}
cmd = lambda i: R.one_command(f"{i}_x.py", registry=sd / "registry.json", cfg=cfg)
assert cmd("1") == "P:/py M:/r/tools/owner_run.py --only 1 --yes", cmd("1")
assert not any("--yes" in cmd(i) for i in "234"), [cmd(i) for i in "234"]
# --yes only with --only
p = subprocess.run([sys.executable, str(HERE / "owner_run.py"), "--yes"], stdin=subprocess.DEVNULL, capture_output=True, text=True)
assert p.returncode == 2 and "Nothing changed" in p.stdout, (p.returncode, p.stdout, p.stderr)
print("ok")
