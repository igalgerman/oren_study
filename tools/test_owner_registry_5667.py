"""#5667: after the server move the owner is not offered scripts that are done, moot or PC-only. Checks the REAL registry, then runs
owner_run --check / --ready --check as a server on a copy of these seven entries (fake script files, fake runner: no owner script is run).
Run: python3 tools/test_owner_registry_5667.py"""
import contextlib, io, json, shutil, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent)); import owner_run as R

by = {e["id"]: e for e in R.load_registry()}
RETIRED, PC_ONLY = ("5044", "3381", "reviews_to_plan"), ("3385", "4149", "1890", "2456")
for i in RETIRED:
    assert by[i]["status"] == "retired" and str(by[i].get("note") or "").startswith("retired (#5667): "), (i, by[i])
    assert (R.SCRIPTS / by[i]["file"]).is_file(), f"{i}: the script file stays"
for i in PC_ONLY:
    assert R.pc_only(by[i]), f"{i} must be PC-only"
assert "obsolete on the server" in str(by["2456"].get("note") or ""), by["2456"]

t = Path(tempfile.mkdtemp(prefix="t5667-")); sd = t / "scripts"; sd.mkdir(); root = t / "repo"; root.mkdir(); home = t / "home"; home.mkdir()
entries = [by[i] for i in RETIRED + PC_ONLY]
for e in entries: (sd / e["file"]).write_text("", encoding="utf-8")
(sd / "registry.json").write_text(json.dumps({"scripts": entries}), encoding="utf-8")
ran = []
def fake(path, flags, cwd, env=None, interactive=False):
    ran.append(path.name); return 0, "CHECK: fake"
for name, call in (("main", R.main), ("ready", R.ready)):
    with contextlib.redirect_stdout(io.StringIO()) as out:
        rc = call(check=True, root=root, scripts_dir=sd, home=home, backup_root=t / "bak", ask=lambda q: "n", run=fake, cfg={"this_machine": "server", "owner_python": "python3"})
    assert rc == 0 and ran == [], (name, rc, ran, out.getvalue())
shutil.rmtree(t)      # (#5260)
print("ok #5667 done scripts retired, PC-only scripts never offered on the server")
