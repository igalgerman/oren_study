"""#1890: the owner script re-installs the 'Oren recover' task with pythonw: backup first, --check changes nothing, unknown flag exit 2, already-done = no-op.
Run: python3 tools/test_owner_script_1890.py"""
import importlib.util, subprocess, sys, tempfile
from pathlib import Path
HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("owner1890", HERE / "owner_scripts" / "1890_recover_task.py")
S = importlib.util.module_from_spec(spec); spec.loader.exec_module(S)
# unknown flag: exit 2 before any change
r = subprocess.run([sys.executable, str(HERE / "owner_scripts" / "1890_recover_task.py"), "--nope"], capture_output=True, text=True); assert r.returncode == 2, r
OLD = "<Exec><Command>C:\\x\\tools\\recover.cmd</Command></Exec>"; NEW = "<Exec><Command>C:\\py\\pythonw.exe</Command><Arguments>C:\\x\\recover.py</Arguments></Exec>"
assert not S.uses_pythonw(OLD) and S.uses_pythonw(NEW)
S.IS_NT = True
# fake schtasks: query returns the current xml, create swaps it
state = {"xml": OLD, "calls": []}
def fake(cmd, timeout=60):
    state["calls"].append(cmd[1])
    if cmd[1] == "/Query": return 0, state["xml"]
    state["xml"] = NEW; return 0, "SUCCESS"
bk = Path(tempfile.mkdtemp(prefix="bk1890-")) / "b"
import types; sys.path.insert(0, str(HERE / "runner")); import beatcheck
beatcheck.pythonw = lambda: "C:\\py\\pythonw.exe"
# --check: no create, no backup
assert S.main(check=True, run=fake, backup_dir=bk) == 0 and "/Create" not in state["calls"] and not bk.exists()
# real run: backup holds the OLD xml, task now pythonw
assert S.main(run=fake, backup_dir=bk) == 0 and (bk / "task.xml").read_text(encoding="utf-8") == OLD and S.uses_pythonw(state["xml"])
# second run: already done, no backup
bk2 = bk.parent / "b2"; assert S.main(run=fake, backup_dir=bk2) == 0 and not bk2.exists()
# create fails (needs admin): rc 2, old task untouched, backup exists
state.update(xml=OLD, calls=[]); fail = lambda cmd, timeout=60: (0, state["xml"]) if cmd[1] == "/Query" else (1, "Access denied")
assert S.main(run=fail, backup_dir=bk.parent / "b3") == 2 and state["xml"] == OLD
# unreadable task / not Windows: nothing changed
assert S.main(run=lambda c, timeout=60: (1, ""), backup_dir=bk.parent / "b4") == 1 and not (bk.parent / "b4").exists()
S.IS_NT = False; assert S.main(run=fake) == 1
print("owner script 1890 ok")
