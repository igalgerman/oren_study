"""#6183: the Antigravity setup owner script with a fake machine: --check changes nothing and shows the AI credit state, a run makes every piece in
order (settings only after the check passes), a second run does nothing, a login lost or not on disk is asked again, --undo takes back (also a stopped run); #6184 the rules are locked last; no root / unknown flag = nothing."""
import contextlib, hashlib, importlib.util, io, itertools, json, os, sys, tarfile, tempfile, time
from pathlib import Path

if os.name == "nt": print("skipped: the script runs on the Linux server"); sys.exit(0)
HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("s6183", HERE / "owner_scripts" / "6183_agy_server.py")
S = importlib.util.module_from_spec(spec); spec.loader.exec_module(S)
import agy_launch as A, scrub

# #2160: the slow machine, forced: every clock read is a new second. The release list and the download are two calls of `get`, and gzip stamps
# the time into the archive, so an archive built per call gets another sha512 than the list names ("wrong checksum" before the first note of the state).
time.time = itertools.count(1_800_000_000).__next__

def archive():
    b = io.BytesIO()
    with tarfile.open(fileobj=b, mode="w:gz") as t: m = tarfile.TarInfo("antigravity"); m.size = 4; t.addfile(m, io.BytesIO(b"PROG"))
    return b
ARCHIVE = archive()      # built once, as a real release file is

def get(url):
    b = ARCHIVE
    if "/manifests/linux_" in url: return json.dumps({"version": "1.9.0", "url": A.FILES + "x/cli_linux_x64.tar.gz", "sha512": hashlib.sha512(b.getvalue()).hexdigest()}).encode()
    return b.getvalue() if url == A.FILES + "x/cli_linux_x64.tar.gz" else None

class Box:
    def __init__(self, passes=True):
        self.root = Path(tempfile.mkdtemp()); self.calls, self.users, self.groups = [], {"factory": "/home/factory"}, "agy"
        self.passes, self.logged, self.credits, self.busy = passes, False, "on", False
        (self.root / "home/factory").mkdir(parents=True)
        self.priv = self.root / "home/factory" / scrub.HOME.name

    def run(self, a, show=False):
        self.calls.append(a)
        if a[:2] == ["getent", "passwd"]: return (0, f"{a[2]}:x:1:1::{self.users[a[2]]}:/bin/bash\n") if a[2] in self.users else (2, "")
        if a[0] == "id": return 0, self.groups
        if a[0] == "useradd": self.users[a[-1]] = f"/home/{a[-1]}"; (self.root / "home" / a[-1]).mkdir()
        if a[0] == "install": Path(a[-1]).mkdir(parents=True, exist_ok=True)
        if a[0] == "runuser":
            assert a[1:4] == ["-u", "factory", "--"] and a[-2].endswith("agy_launch.py"), a
            cfg = json.loads(Path(next(x for x in a if x.startswith("AGY_SETTINGS="))[13:]).read_text())
            assert {k: v for k, v in cfg.items() if k != "work"} == {"user": "agy", "agy": "/opt/agy/1.9.0/agy"} and (self.root / S.SUDOERS).is_file(), cfg
            mode = a[-1]
            if mode == "credits-off": self.credits = "off"
            if mode == "login": assert show and self.credits == "off", "the owner's terminal, and credits are off before the login"; self.logged = True
            if mode == "logout": self.logged = False
            if mode == "status": return (0 if self.logged else 1), ""
            if mode == "check":
                if self.busy: return 3, "agy: another agy run is going"
                good = self.passes and self.logged and self.credits == "off"
                return (0 if good else 1), f"{'PASS' if good else 'FAIL'} agy 1.9.0: AI credit overages {self.credits}"
        return 0, ""

    def go(self, *argv):
        self.calls.clear(); out = io.StringIO()
        with contextlib.redirect_stdout(out): rc = S.main(list(argv), run=self.run, root=self.root, euid=0, get=get)
        return rc, out.getvalue()
    def files(self): return {str(p.relative_to(self.root)): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
    def modes(self): return [c[-1] for c in self.calls if c[0] == "runuser"]

CHANGES = ("useradd", "usermod", "install", "chown", "chmod", "visudo")
b = Box(); rc, out = b.go("--check")
assert rc == 0 and out.count("WOULD") == 6 and "CHECK only" in out and not b.files() and not any(c[0] in CHANGES or c[0] == "runuser" for c in b.calls), out

# a failing check: no agy.json, so agy stays off
b = Box(passes=False); rc, out = b.go(); assert rc == 1 and "FAIL" in out and not (b.priv / "agy.json").exists(), out
# --undo after that stopped run (only agy.json.new is there): logged out and cleaned up too
assert b.logged and (b.priv / "agy.json.new").exists()
rc, out = b.go("--undo"); assert rc == 0 and "agy is logged out" in out and not b.logged and b.modes() == ["logout"], out
assert not list(b.priv.iterdir()) and not (b.root / S.SUDOERS).exists() and not (b.root / S.STATE).exists(), b.files().keys()

# `agy login --status` says yes but nothing is on disk: the real launcher's `status` answers no, so the login starts
def real_status(kept):
    class Fake(A.System):
        def lock(self, p): return 1
        def unlock(self, h): pass
        def run_as(self, user, password, line, *a, **k): return 0, (json.dumps({"kept": kept}) if A.PROBE in line else "").encode(), b"", False
    cfg = Path(tempfile.mkdtemp()) / "agy.json"; cfg.write_text(json.dumps({"user": "agy", "agy": "/opt/agy/1.9.0/agy"})); os.environ["AGY_SETTINGS"] = str(cfg)
    try: return A.main(["status"], system=Fake(), say=lambda t: None)
    finally: del os.environ["AGY_SETTINGS"]
for kept, asked in ((False, True), (True, False)):
    b = Box(); fake = b.run
    b.run = lambda a, show=False: (real_status(kept or b.logged), "") if a[-1] == "status" else fake(a, show)
    if kept: b.logged = True
    rc, out = b.go(); assert rc == 0 and ("login" in b.modes()) == asked, (kept, b.modes(), out)

b = Box(); rc, out = b.go(); assert rc == 0 and "ALL PASSED" in out and "AI credit overages off" in out, out
assert b.modes() == ["credits-off", "status", "login", "check", "check"], b.modes()
# #6184 the rules, the hook and the settings are written and locked last, and agy is checked again with them (that no other user can change them: test_agy_safety.py)
g = b.root / "home/agy/.gemini"; rules = {f: (g / f).read_text() for f in ("config/hooks.json", "config/config.json", "antigravity-cli/settings.json")}
assert "/opt/agy/guard/hook" in rules["config/hooks.json"] and "command(sudo)" in rules["antigravity-cli/settings.json"] and "read_file(/home/agy/.ssh)" in rules["antigravity-cli/settings.json"]
assert ["chown", "-h", "root:agy", str(g / "config")] in b.calls and all(d.stat().st_mode & 0o7777 == 0o1770 for d in (g.parent, g, g / "config", g / "antigravity-cli")) and json.loads((b.root / S.STATE).read_text())["locked"]
exe = b.root / "opt/agy/1.9.0/agy"; assert exe.read_bytes() == b"PROG" and exe.stat().st_mode & 0o777 == 0o755
assert ["chown", "-R", "factory:factory", str(exe.parent)] in b.calls and ["useradd", "-m", "-s", "/bin/bash", "agy"] in b.calls
assert (b.root / S.SUDOERS).read_text() == "factory ALL=(agy) NOPASSWD: ALL\n" and json.loads((b.priv / "agy.json").read_text())["user"] == "agy"
assert json.loads((b.root / S.STATE).read_text())["done"] and not (b.priv / "agy.json.new").exists()

# #6185 the folder of the runs: outside agy's home, the factory's with agy's group, closed to others; its name is in the settings, which stay the factory's own
assert json.loads((b.priv / "agy.json").read_text())["work"] == S.WORK == "/srv/agy-work" and ["install", "-d", "-o", "factory", "-g", "agy", "-m", "2770", str(b.root / "srv/agy-work")] in b.calls
assert (b.priv / "agy.json").stat().st_mode & 0o777 == 0o600 and [c for c in b.calls if c[:2] == ["chown", "factory:factory"]][-1][-1].endswith("agy.json.part") and not (b.priv / "agy.json.part").exists()
# a server that was set up before this step: only this is added, no new login
d = json.loads((b.priv / "agy.json").read_text()); d.pop("work"); (b.priv / "agy.json").write_text(json.dumps(d)); (b.root / "srv/agy-work").rmdir()
before, had = (b.priv / "agy.json").read_bytes(), set(b.priv.glob("agy.json.before-work-*"))
was = b.files(); rc, out = b.go("--check"); assert rc == 0 and out.count("WOULD") == 1 and "/srv/agy-work" in out and b.files() == was and not (b.root / "srv/agy-work").exists(), out
rc, out = b.go(); assert rc == 0 and "login" not in b.modes() and json.loads((b.priv / "agy.json").read_text()) == {**d, "work": "/srv/agy-work"} and (b.root / "srv/agy-work").is_dir(), out
# the settings from before are kept first, byte for byte, closed to others, and the path is printed; an older backup stays
new = set(b.priv.glob("agy.json.before-work-*")) - had; assert len(new) == 1 and had < set(b.priv.glob("agy.json.before-work-*")), new
keep = new.pop(); assert keep.read_bytes() == before and keep.stat().st_mode & 0o777 == 0o600 and f"Backup of the settings: {keep}" in out, out
order = [c[-1] for c in b.calls if c[0] in ("install", "chown")]; assert order.index(str(keep)) < order.index(str(b.root / "srv/agy-work")), order
# the backup fails: the settings and the folder stay as they were
d2 = Box(); assert d2.go()[0] == 0; (d2.priv / "agy.json").write_bytes(before); (d2.root / "srv/agy-work").rmdir(); fake3 = d2.run
d2.run = lambda a, show=False: (1, "no backup") if a[0] == "chown" and ".before-work-" in a[-1] else fake3(a, show)
rc, out = d2.go(); assert rc == 1 and "no backup" in out and (d2.priv / "agy.json").read_bytes() == before and not (d2.root / "srv/agy-work").exists(), out
# a link where the folder goes is not followed
(b.root / "srv/agy-work").rmdir(); (b.root / "srv/agy-work").symlink_to(b.root / "home/agy"); rc, out = b.go(); assert rc == 1 and "is a link" in out, out
(b.root / "srv/agy-work").unlink(); assert b.go()[0] == 0

# a second run and --check: nothing to do, and the AI credit state is shown
for argv in ((), ("--check",)):
    was = b.files(); rc, out = b.go(*argv); assert rc == 0 and "Already done" in out and "AI credit overages off" in out and b.files() == was and b.modes() == ["check"], out
# credits switched on since: --check says so and changes nothing, a run sets it off with no new login; a lost login is asked again
b.credits = "on"; rc, out = b.go("--check"); assert "AI credit overages on" in out and "WOULD" in out and b.credits == "on", out
rc, out = b.go(); assert rc == 0 and b.credits == "off" and "login" not in b.modes(), out
b.logged = False; rc, out = b.go(); assert rc == 0 and "login" in b.modes(), out
# other rules in a newer version: a run writes them again
(g / "config/hooks.json").write_text("old"); rc, out = b.go("--check"); assert "WOULD" in out and "locked" in out and (g / "config/hooks.json").read_text() == "old", out
rc, out = b.go(); assert rc == 0 and (g / "config/hooks.json").read_text() == rules["config/hooks.json"], out
# agy does not work with the locked files: they are taken back, the ones from before are there again
c = Box(); fake2, seen = c.run, []
def second_fails(a, show=False):
    if a[-1] == "check": seen.append(1)
    return (1, "FAIL agy") if a[-1] == "check" and len(seen) == 2 else fake2(a, show)
def with_old(a, show=False):
    r = second_fails(a, show)
    if a[0] == "useradd": (c.root / "home/agy/.gemini/config").mkdir(parents=True); (c.root / "home/agy/.gemini/config/config.json").write_text("mine")
    return r
c.run = with_old; rc, out = c.go(); assert rc == 1 and "taken back" in out and (c.root / "home/agy/.gemini/config/config.json").read_text() == "mine" and not (c.root / "home/agy/.gemini/config/hooks.json").exists(), out
assert not {"locked", "locking"} & set(json.loads((c.root / S.STATE).read_text()))
# the same when an older lock was there: `locked` goes, so the to-do card is open again and a later --undo leaves the files that are back
def undo_keeps(c):
    rc, out = c.go("--undo"); assert rc == 0 and "Undone" in out, out
    cg = c.root / "home/agy/.gemini"
    assert (cg / "config/config.json").read_text() == "mine" and sorted(p.name for p in cg.rglob("*") if p.is_file()) == ["config.json"] and all(d.stat().st_mode & 0o7777 == 0o750 for d in (cg.parent, cg, cg / "config")), c.files().keys()
seen[:] = [1, 1, 1]; rc, out = c.go(); assert rc == 0 and json.loads((c.root / S.STATE).read_text())["locked"], out
(c.root / "home/agy/.gemini/config/hooks.json").write_text("older"); seen.clear(); rc, out = c.go(); assert rc == 1 and "taken back" in out and "locked" not in json.loads((c.root / S.STATE).read_text()), out
undo_keeps(c)
# stopped inside the lock, before any of its owner changes: --undo gives back what was there; so does --undo after a second run
def stopped(at, again):
    c = Box(); fake, left = c.run, [at]
    def run(a, show=False):
        if a[0] == "useradd": r = fake(a, show); (c.root / "home/agy/.gemini/config").mkdir(parents=True); (c.root / "home/agy/.gemini/config/config.json").write_text("mine"); return r
        if a[:3] == ["chown", "-h", "root:agy"]:
            left[0] -= 1
            if left[0] == 0: return 1, "stopped"
        return fake(a, show)
    c.run = run; rc, out = c.go(); assert rc == 1 and "stopped" in out, (at, out)
    st = json.loads((c.root / S.STATE).read_text()); assert "locked" not in st and st["locking"] == [".gemini/config/config.json"], st
    if again: rc, out = c.go(); assert rc == 0 and json.loads((c.root / S.STATE).read_text())["locked"], out
    undo_keeps(c)
for at in range(1, 8): stopped(at, False); stopped(at, True)
b.busy = True; was = b.files(); rc, out = b.go(); assert rc == 1 and "run is going" in out and b.files() == was; b.busy = False

(b.root / "srv/agy-work/left").write_text("x")
rc, out = b.go("--undo"); assert rc == 0 and "Undone" in out and "logged out" in out and not b.logged, out
assert not (b.root / "srv/agy-work").exists() and [(p / "left").read_text() for p in (b.root / "srv").glob("agy-work.old-*")] == ["x"], "the folder of the runs is put aside, not deleted"
assert "lock is taken back" in out and not any((g / f).exists() for f in rules) and g.stat().st_mode & 0o7777 == 0o750
assert not (b.root / S.SUDOERS).exists() and not (b.priv / "agy.json").exists() and (b.priv / "agy.json.off").exists() and exe.exists()
rc, out = b.go("--undo"); assert rc == 0 and "Nothing changed" in out, out

# AppArmor changes are dry-run visible, backed up, and reversible.
for previous in (None, "previous profile"):
    b = Box()
    profile, backup = b.root / S.PROFILE_PATH, b.root / S.PROFILE_BACKUP
    profile.parent.mkdir(parents=True)
    if previous is not None:
        profile.write_text(previous)
    was = b.files()
    rc, out = b.go("--check")
    assert rc == 0 and "WOULD the AppArmor" in out and b.files() == was, out
    assert b.go()[0] == 0 and profile.read_text() == S.PROFILE
    assert [a[1] for a in b.calls if a[0] == "apparmor_parser"] == ["-Q", "-r"]
    assert (backup.read_text() if backup.exists() else None) == previous
    assert b.go()[0] == 0 and not any(a[0] == "apparmor_parser" for a in b.calls)
    assert b.go("--undo")[0] == 0 and not backup.exists()
    assert [a[1] for a in b.calls if a[0] == "apparmor_parser"] == (["-R", "-r"] if previous else ["-R"])
    assert (profile.read_text() if profile.exists() else None) == previous

# stops before any change: a foreign sudo rule, an admin or shared group, no factory user, unreadable settings
def foreign(b): (b.root / S.SUDOERS).parent.mkdir(parents=True); (b.root / S.SUDOERS).write_text("other")
def group(g): return lambda b: (b.users.update(agy="/home/agy"), setattr(b, "groups", f"agy {g}"))
def nofactory(b): b.users.clear()
def broken(b): b.priv.mkdir(); (b.priv / "agy.json").write_text("not json")
for spoil in (foreign, group("docker"), group("factory-codex"), nofactory, broken):
    b = Box(); spoil(b); was = b.files(); rc, out = b.go(); assert rc == 1 and "Nothing changed" in out and b.files() == was and not any(c[0] in CHANGES for c in b.calls), out

for argv, want in (([], 1), (["--check"], 0)):
    out = io.StringIO()
    with contextlib.redirect_stdout(out): assert S.main(argv, run=None, euid=1002) == want
    assert S.ONE in out.getvalue()
with contextlib.redirect_stderr(io.StringIO()): assert S.main(["--nope"], run=None, euid=0) == 2
print("OK")
