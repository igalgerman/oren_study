"""#5516: an owner command printed on a server says in plain words where to paste it, and nothing claims to be on the PC's clipboard; a PC-only script says it
runs on the PC and is not run there. Run: python3 tools/test_owner_run_5516.py"""
import contextlib, io, json, os, re, sys, tempfile
from pathlib import Path
os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="or-runs-")
sys.path.insert(0, str(Path(__file__).resolve().parent)); import owner_run as R

t = Path(tempfile.mkdtemp(prefix="t5516-")); sd = t / "scripts"; sd.mkdir(); root = t / "repo"; root.mkdir(); home = t / "home"; home.mkdir()
for n in ("1", "2", "3"):
    (sd / f"{n}_x.py").write_text(f"import sys\nif '--check' in sys.argv: sys.exit(0)\nopen('ran','a').write('{n}')\n", encoding="utf-8")
E = lambda i, **k: dict({"id": i, "file": f"{i}_x.py", "status": "pending", "kind": "owner-only", "reason": "settings", "added": "2026-12-06T00:00:00Z"}, **k)
reg_path = sd / "registry.json"
reg_path.write_text(json.dumps({"scripts": [E("1"), E("2", pc_only=True), E("3", kind="pc-setting", scope="own-task", task="recover", reason="our task")]}), encoding="utf-8")
SERVER, PC = {"this_machine": "server", "owner_python": "python3"}, {"this_machine": "pc", "owner_python": "python"}

def cmd(sid, cfg):
    clip = []
    with contextlib.redirect_stdout(io.StringIO()) as out:
        rc = R.give(sid, registry=reg_path, backup_root=t / "bak", cfg=cfg, clip=lambda x: clip.append(x) or True)
    return rc, out.getvalue(), clip

# the PC: as before
rc, out, clip = cmd("1", PC); assert rc == 0 and "paste it in PowerShell" in out and len(clip) == 1, out
rc, out, clip = cmd("2", PC); assert rc == 0 and "PowerShell" in out and len(clip) == 1, out
# the server: where to paste, no clipboard, no PowerShell
rc, out, clip = cmd("1", SERVER)
assert rc == 0 and clip == [] and "PowerShell" not in out and "terminal on the server" in out and "not on your PC" in out and "owner_run.py --only 1" in out, out
# a PC-only script on the server: it runs on the PC, with the command for there
rc, out, clip = cmd("2", SERVER)
assert rc == 0 and clip == [] and "runs on the PC" in out and "owner_run.py --only 2" in out and str(R.HERE) not in out, out

# #6055: one of our own Windows tasks (kind pc-setting) that the gate refused is the owner's own now, and it still runs on the PC, not on the server
rc, out, clip = cmd("3", SERVER); assert rc == 1 and "not the owner's" in out, out
rt = t / "refused"; R.mark_gate_refused("3_x.py", "approver DENY: x", rt)
with contextlib.redirect_stdout(io.StringIO()) as o: rc = R.give("3", registry=reg_path, backup_root=rt, cfg=SERVER, clip=lambda x: True)
assert rc == 0 and "runs on the PC" in o.getvalue() and str(R.HERE) not in o.getvalue(), o.getvalue()

def run(cfg, **k):
    with contextlib.redirect_stdout(io.StringIO()) as out:
        rc = R.main(root=root, scripts_dir=sd, home=home, backup_root=t / "bak", ask=lambda q: "n", cfg=cfg, **k)
    return rc, out.getvalue()
rc, out = run(SERVER, only="2"); assert rc == 1 and "runs on the PC" in out and not (root / "ran").exists(), out
rc, out = run(SERVER, check=True); assert rc == 0 and "runs on the PC" in out and re.search(r"^\s+1\s", out, re.M) and not re.search(r"^\s+2\s", out, re.M), out
rc, out = run(PC, check=True); assert rc == 0 and "runs on the PC" not in out and re.search(r"^\s+2\s", out, re.M), out
with contextlib.redirect_stdout(io.StringIO()) as o:
    assert R.ready(check=True, root=root, scripts_dir=sd, home=home, backup_root=t / "bak", cfg=SERVER) == 0
assert "runs on the PC" in o.getvalue() and not re.search(r"^\s+2\s", o.getvalue(), re.M), o.getvalue()
# the real registry: every script still to run that touches Windows itself is marked
for e in R.load_registry():
    f = R.SCRIPTS / e["file"]
    if e["status"] in ("pending", "standing") and f.is_file() and re.search(r"winreg|schtasks|ScheduledTask|LOCALAPPDATA|Codex Windows user", f.read_text(encoding="utf-8", errors="replace")):
        assert R.pc_only(e), f"{e['id']} changes the PC: mark it \"pc_only\": true in the registry"
print("ok owner command on a server (#5516)")
