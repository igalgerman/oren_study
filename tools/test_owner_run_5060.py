"""#5060: owner_run closes the matching to-do itself after ALL PASSED (the board does not wait for a tick); --only runs a script whose own check says it is not done even with an old done mark.
Run: python3 tools/test_owner_run_5060.py"""
import contextlib, io, json, os, sys, tempfile
from pathlib import Path
os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="or-runs-")
sys.path.insert(0, str(Path(__file__).resolve().parent)); import owner_run as R
sys.path.insert(0, str(Path(__file__).resolve().parent / "runner")); import owner_todo as OT

t = Path(tempfile.mkdtemp(prefix="t5060-")); sd = t / "scripts"; sd.mkdir(); root = t / "repo"; root.mkdir(); home = t / "home"; home.mkdir()
(sd / "1_x.py").write_text("import sys\nif '--check' in sys.argv: sys.exit(0)\nopen('ran','a').write('1')\nprint('Done.')\n", encoding="utf-8")
(sd / "2_x.py").write_text("import sys\nif '--check' in sys.argv: sys.exit(0)\nsys.exit(1)\n", encoding="utf-8")
E = lambda i, **k: dict({"id": i, "file": f"{i}_x.py", "status": "pending", "kind": "agent", "added": "2026-12-06T00:00:00Z"}, **k)
(sd / "registry.json").write_text(json.dumps({"scripts": [E("1"), E("2")]}), encoding="utf-8")
reg = R.load_registry(sd / "registry.json")
def go(only, close=None, marks=()):
    for m in marks: R.mark_done(t / "bak", m)
    with contextlib.redirect_stdout(io.StringIO()) as out:
        rc = R.main(root=root, scripts_dir=sd, home=home, backup_root=t / "bak", ask=lambda q: "y", only=only, close=close)
    return rc, out.getvalue()

# --only 1 with an OLD done mark: its own check does not say 'Already done', so it runs
rc, out = go("1", marks=["1"])
assert rc == 0 and (root / "ran").read_text() == "1" and "old done mark" in out and "ALL PASSED" in out, out
# a mark whose check really says 'Already done' is not run again
(sd / "1_x.py").write_text("import sys\nif '--check' in sys.argv: print('Already done: yes'); sys.exit(0)\nopen('ran','a').write('x')\n", encoding="utf-8")
rc, out = go("1", marks=["1"]); assert (root / "ran").read_text() == "1" and "nothing to run" in out, out

# ALL PASSED -> the matching to-do is closed (and leaves the saved list), a failed run closes nothing
class Console:
    items = [{"key": "k1", "status": "open", "check": "script-done:1_x.py"}, {"key": "k2", "status": "open", "check": "script-done:2_x.py"}, {"key": "k3", "status": "open", "check": "secret:X"}]
    closed = []
    CM = type("CM", (), {"conf": staticmethod(lambda: {"url": "https://c", "push_key": "k"})})
    fetch = staticmethod(lambda c, st="open": [dict(i) for i in Console.items])
    close = staticmethod(lambda c, it, by, status="done": Console.closed.append((it["key"], by, status)) or True)
    script_of = staticmethod(OT.script_of); log = staticmethod(lambda m: None)
    drop_open = staticmethod(lambda k: dropped.append(k))
dropped = []
assert R.close_todos(["1"], reg, owner_todo=Console) == ["k1"] and Console.closed == [("k1", "agent", "done")] and dropped == ["k1"], Console.closed
Console.closed.clear()
(sd / "1_x.py").write_text("import sys\nif '--check' in sys.argv: sys.exit(0)\nprint('Done.')\n", encoding="utf-8")
got = []
rc, out = go("1", close=lambda ids: got.append(ids) or ["k1"], marks=[]); (t / "bak" / "owner_run_state.json").unlink()
assert got == [["1"]] and "Board: closed k1" in out, (got, out)
rc, out = go("2", close=lambda ids: got.append(ids) or ["k2"]); (t / "bak" / "owner_run_state.json").unlink(missing_ok=True)
assert rc == 2 and got == [["1"]], "a failed script closes nothing"
# the real list: an unreadable console closes nothing, never raises
assert R.close_todos(["1"], reg, conf=False, owner_todo=Console) == []
# the saved needs-you list drops a closed key at once
OT.STATE = t / "owner_todo.json"; OT._save({"open": [{"key": "a"}, {"key": "b"}], "open_at": 1}); OT.drop_open("a")
assert [i["key"] for i in OT._st()["open"]] == ["b"]
print("ok")
