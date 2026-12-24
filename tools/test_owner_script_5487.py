"""#5487 the owner script that turns the self-managed rules on: --check changes nothing, backup first, --undo restores, already on = untouched,
unknown flag = exit 2, unexpected state = nothing changed. Run: python3 tools/test_owner_script_5487.py"""
import importlib.util, json, os, subprocess, sys, tempfile
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
from pathlib import Path
HERE = Path(__file__).resolve().parent; SCRIPT = HERE / "owner_scripts" / "5487_self_managed.py"
spec = importlib.util.spec_from_file_location("owner5487", SCRIPT)
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
sys.path.insert(0, str(HERE / "runner")); import owner_auto as OA

def files(h): return {p.name: p.read_bytes() for p in (h / "owner_auto").glob("*")} if (h / "owner_auto").exists() else {}
def dirs(): return Path(tempfile.mkdtemp(prefix="h5487-")), Path(tempfile.mkdtemp(prefix="b5487-"))

h, b = dirs()
assert m.main(check=True, home=h, backups=b) == 0 and not (h / "owner_auto").exists() and not list(b.iterdir()), "--check changes nothing"
assert m.main(home=h, backups=b) == 0 and OA.self_managed(h)
assert len(list(b.iterdir())) == 1, "a backup folder"
snap = files(h); assert m.main(home=h, backups=b) == 0 and files(h) == snap and len(list(b.iterdir())) == 1, "already on: untouched"
assert m.main(undo=True, check=True, home=h, backups=b) == 0 and files(h) == snap
assert m.main(undo=True, home=h, backups=b) == 0 and not OA.self_managed(h) and files(h) == {}, "back to nothing"
# an earlier #4594 approval is restored by --undo
h, b = dirs(); OA.approve(home=h, gate_open=True); before = files(h)
assert m.main(home=h, backups=b) == 0 and OA.self_managed(h)
assert m.main(undo=True, home=h, backups=b) == 0 and files(h) == before and OA.approved(h)
# undo with no backup: nothing changed
h, b = dirs(); assert m.main(undo=True, home=h, backups=b) == 1 and files(h) == {}
assert subprocess.run([sys.executable, str(SCRIPT), "--bogus"], capture_output=True).returncode == 2
# #5654: already on = a line that starts 'Already done' (what tools/owner_run.py recognises), for a real run and for --check
import contextlib, io, owner_run as OR
h, b = dirs(); assert m.main(home=h, backups=b) == 0
for check in (False, True):
    out = io.StringIO()
    with contextlib.redirect_stdout(out): assert m.main(check=check, home=h, backups=b) == 0
    assert OR.is_done_output(out.getvalue()), out.getvalue()
print("ok #5487 owner script")
