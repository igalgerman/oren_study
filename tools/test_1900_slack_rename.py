"""#1900 owner script tools/owner_scripts/1900_slack_rename.py: --check changes nothing, real run backs up then renames by id, --undo renames back,
unknown flag = exit 2, a name clash changes nothing. Fakes only."""
import importlib.util, io, sys, tempfile, contextlib, shutil
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "runner"))
import slack_bridge as B
spec = importlib.util.spec_from_file_location("rn", HERE / "owner_scripts" / "1900_slack_rename.py"); rn = importlib.util.module_from_spec(spec); spec.loader.exec_module(rn)

class API:
    def __init__(s): s.chans = {f"C{i}": "old-" + t for i, t in enumerate(B.RENAME_TOPICS)}; s.renames = []
    def list(s): return [{"id": i, "name": n} for i, n in s.chans.items()]
    def rename(s, cid, name): s.renames.append(cid); s.chans[cid] = name
conf = B.Conf("b", "a", "U1", "C0", dot_channel="C%d" % (len(B.RENAME_TOPICS) - 1))
def run(argv, api):
    out = io.StringIO()
    with contextlib.redirect_stdout(out): rc = rn.main(argv, conf=conf, api=api)
    return rc, out.getvalue()
with tempfile.TemporaryDirectory() as d:
    conf.dir = d + "/slack"; api = API()
    (Path(d) / "slack").mkdir(); before = sorted(p.name for p in (Path(d) / "slack").iterdir())
    rc, out = run(["--check"], api); assert rc == 0 and api.renames == [] and "old-inspector -> factory-inspector" in out and sorted(p.name for p in (Path(d) / "slack").iterdir()) == before, "check changes nothing, no backup (no old_prefix file: detected from the channels)"
    rc, out = run([], api); assert rc == 0 and len(api.renames) == len(B.RENAME_TOPICS) and (Path(d) / "slack" / "rename_backup.json").exists() and "Undo:" in out and (Path(d) / "slack" / "old_prefix").read_text().strip() == "old-", "renamed with NO hand-made file; the detected prefix is saved for undo"
    assert all(n.startswith("factory-") for n in api.chans.values()) and run([], api)[0] == 0 and len(api.renames) == len(B.RENAME_TOPICS), "second run: nothing to do"
    assert run(["--undo"], api)[0] == 0 and all(n.startswith("old-") for n in api.chans.values()), "undo renames back"
    api2 = API(); api2.chans["CX"] = "zzz-inspector"; shutil.rmtree(d + "/slack"); (Path(d) / "slack").mkdir()
    for t in B.ALLOWED_TOPICS: api2.chans["CY" + t] = "zzz-" + t
    rc, out = run([], api2); assert rc == 1 and api2.renames == [] and "No old prefix" in out, "ambiguous prefixes: nothing changed"
    api.chans["CZ"] = "factory-alarms"; n0 = len(api.renames); rc, out = run([], api); assert rc == 1 and len(api.renames) == n0 and "Nothing changed" in out
try:
    with contextlib.redirect_stderr(io.StringIO()): rn.main(["--bogus"], conf=conf, api=API())
    raise SystemExit("unknown flag must stop")
except SystemExit as e: assert e.code == 2
print("OK #1900 slack rename")
