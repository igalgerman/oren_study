"""#5605: tools/owner_scripts/5605_machines.py writes the machine settings on both sides (two temp checkouts, a fake ssh).
Run: python3 tools/test_machines_5605.py"""
import contextlib, importlib, io, json, os, shlex, subprocess, sys, tempfile, tomllib
from pathlib import Path

top = Path(tempfile.mkdtemp(prefix="mm-"))
os.environ.update(OREN_TEST="1", OREN_HOME=str(top / "private-home"))
TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS / "owner_scripts")); sys.path.insert(0, str(TOOLS / "runner"))
M = importlib.import_module("5605_machines")
import link, localcfg

LOCAL = "tools/runner/config.local.toml"

def checkout(name, local):
    root = top / name; (root / "tools" / "runner").mkdir(parents=True)
    if local is not None: (root / LOCAL).write_text(local, encoding="utf-8")
    return root

def read(root):
    p = root / LOCAL
    return p.read_text(encoding="utf-8") if p.exists() else None

def settings(root): return localcfg.merge(tomllib.loads(localcfg.CONFIG.read_text(encoding="utf-8")), tomllib.loads(read(root)))

def go(pc, server, *args, code=0, calls=None):
    def ssh(argv):
        if calls is not None: calls.append(argv)
        if server is None: return 255, ""
        out = io.StringIO()
        with contextlib.redirect_stdout(out): M.main(argv[argv.index("python3") + 2:], root=server, run=None, backups=top / "server-backups")
        return 0, out.getvalue()
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        rc = M.main(list(args), root=pc, run=ssh, backups=top / "pc-backups")
    assert rc == code, (rc, code, out.getvalue())
    return out.getvalue()

PC, SERVER = '# mine\nmax_core = 3\n[slack.channels]\na = "b"\n', '# server\nworktree_prefix = "wt-"\n'

# a dry run changes neither side, takes no backup
pc, server = checkout("pc1", PC), checkout("s1", SERVER)
out = go(pc, server, "--check")
assert read(pc) == PC and read(server) == SERVER and "WOULD" in out and not (top / "pc-backups").exists(), out

# a run writes both sides, keeps what was there, backs up first
calls = []; out = go(pc, server, calls=calls)
here, there = settings(pc), settings(server)
assert here["this_machine"] == "pc" and there["this_machine"] == "server", (here["this_machine"], there["this_machine"])
assert link.machines(here)[0] == "pc" and link.machines(there)[0] == "server"
m = here["machines"]["server"]
assert m["herdr"] == "factory" and m["switch"][-2:] == ["factory/a/tools/move/switch.py", "serve"] and m["open"][-2:] == ["factory/a/tools/runner/link.py", "serve"], m
assert here["max_core"] == 3 and here["slack"]["channels"] == {"a": "b"}
assert all("orchestrator" not in s.get("sessions", []) for c in (here, there) for s in c["machines"].values()), "roles live where the factory is"
for folder, old in (("pc-backups", PC), ("server-backups", SERVER)):
    kept = list((top / folder).glob("5605-*"))
    assert len(kept) == 1 and kept[0].read_text(encoding="utf-8") == old, (folder, kept)
    assert str(kept[0]) in out, out
assert all("BatchMode=yes" in c for c in calls)

def undo_all(out):
    """(#5260) run every printed undo line as it is (only the python path is this one)."""
    lines = [l.split("ndo: ", 1)[1] for l in out.splitlines() if "ndo: " in l]
    for l in lines: subprocess.run([sys.executable, *shlex.split(l)[1:]], check=True)
    return len(lines)
pc2, server2 = checkout("pc-u", PC), checkout("s-u", SERVER); assert undo_all(go(pc2, server2)) == 2 and (read(pc2), read(server2)) == (PC, SERVER)
pc2, server2 = checkout("pc-u2", None), checkout("s-u2", SERVER); assert undo_all(go(pc2, server2)) == 2 and (read(pc2), read(server2)) == (None, SERVER)

# (#5260) a git worktree with no local settings is not the PC's main checkout: nothing changes on either side
wt, server2 = checkout("pc-wt", None), checkout("s-wt", SERVER); (wt / ".git").write_text("gitdir: elsewhere\n", encoding="utf-8")
for flags in ((), ("--check",)):
    out = go(wt, server2, *flags, code=1); assert "Nothing changed" in out and "main checkout" in out and (read(wt), read(server2)) == (None, SERVER), out

# a second run changes nothing
a, b = read(pc), read(server)
assert "nothing to change" in go(pc, server) and (read(pc), read(server)) == (a, b)

# something looks wrong on either side -> nothing changes on BOTH
for n, (local_pc, local_server) in enumerate((
        ('this_machine = "laptop"\n', SERVER),
        (PC, 'this_machine = "pc"\n'),
        ('[machines.server]\nherdr = "other-host"\n', SERVER),
        ("not = [toml\n", SERVER),
        (PC, "not = [toml\n"),
        (PC, None))):      # the server was not set up yet (setup.sh writes its file)
    pc, server = checkout(f"pc-bad{n}", local_pc), checkout(f"s-bad{n}", local_server)
    out = go(pc, server, code=1)
    assert "Nothing changed" in out and (read(pc), read(server)) == (local_pc, local_server), (n, out)

# no answer from the server: the PC is not touched
pc = checkout("pc-off", PC); assert "did not answer" in go(pc, None, code=1) and read(pc) == PC

# bad input and unknown flag
go(pc, None, "--host=-oProxyCommand=x", code=1); go(pc, None, "--name", "pc", code=1); go(pc, None, "--chek", code=2)
assert read(pc) == PC

# (#5260) the server stops answering while it writes: the next step is a whole command with the same flags
pc, server = checkout("pc-half", PC), checkout("s-half", SERVER); n = [0]
def flaky(argv):
    n[0] += 1; return (0, json.dumps({"ok": True, "lines": [], "changed": True})) if n[0] == 1 else (255, "")
with contextlib.redirect_stdout(io.StringIO()) as buf: rc = M.main(["--host", "box"], root=pc, run=flaky, backups=top / "b")
assert rc == 2 and "tools/owner_scripts/5605_machines.py --host box --check" in buf.getvalue() and read(pc) == PC, buf.getvalue()
print("ok")
