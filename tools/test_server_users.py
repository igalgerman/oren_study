"""#5605: tools/setup/server_users.py on a fake server (a temp root folder and fake commands).
Run: python3 tools/test_server_users.py"""
import contextlib, io, sys, tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "setup"))
import server_users as S

class Server:
    """A fresh Debian-like server: root has one SSH key, no factory users, no programs."""
    def __init__(self, root_key="ssh-ed25519 AAAA owner@pc\n"):
        self.root = Path(tempfile.mkdtemp(prefix="server-"))
        self.users, self.pkgs, self.groups, self.changes, self.node, self.broken = {"root": {"root"}}, set(), set(), [], "", set(); self.python = "Python 3.13.5"
        if root_key: self.put("root/.ssh/authorized_keys", root_key)
    def put(self, rel, text):
        p = self.root / rel; p.parent.mkdir(parents=True, exist_ok=True); p.write_text(text, encoding="utf-8"); return p
    def files(self): return {p.relative_to(self.root).as_posix(): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
    def run(self, argv):
        line = " ".join(argv)
        if any(line.startswith(b) for b in self.broken): return 1, "failed"
        cmd = argv[0]
        if cmd == "dpkg-query": return (0, "install ok installed") if argv[-1] in self.pkgs else (1, "")
        if line == "node --version": return (0, self.node + "\n") if self.node else (127, "")
        if line == "python3 --version": return 0, self.python + "\n"
        if line.startswith("getent passwd"):
            u = argv[2]
            if u not in self.users: return 2, ""
            return 0, f"{u}:x:1000:1000::{'/root' if u == 'root' else '/home/' + u}:/bin/bash\n"
        if line.startswith("getent group"): return (0, "g:x:1:\n") if argv[2] in self.groups else (2, "")
        if line.startswith("id -nG"): return 0, " ".join(sorted(self.users[argv[2]]))
        self.changes.append(line)
        if line == "apt-get update": return 0, ""
        if argv[:3] == ["apt-get", "install", "-y"]:
            self.pkgs.update(argv[3:])
            if "nodejs" in argv: self.node = "v22.3.0"
        elif cmd == "curl": Path(argv[-1]).write_text("KEY", encoding="utf-8")
        elif cmd == "useradd":
            self.users[argv[-1]] = {argv[-1]}; (self.root / "home" / argv[-1]).mkdir(parents=True)
        elif cmd == "groupadd": self.groups.add(argv[-1])
        elif cmd == "usermod": self.users[argv[-1]].add(argv[2])
        elif cmd == "install" and argv[1] == "-d": Path(argv[-1]).mkdir(parents=True, exist_ok=True)
        elif cmd == "install": Path(argv[-1]).write_bytes(Path(argv[-2]).read_bytes())
        elif cmd == "loginctl": self.put("var/lib/systemd/linger/" + argv[-1], "")
        elif cmd != "chmod": raise AssertionError(f"unknown command: {line}")
        return 0, ""
    def go(self, *args, code=0, euid=0):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            rc = S.main(list(args), run=self.run, root=self.root, euid=euid)
        assert rc == code, (rc, code, out.getvalue())
        return out.getvalue()

# a dry run changes nothing and says what a run would do
s = Server(); before = s.files()
out = s.go("--check")
assert s.changes == [] and s.files() == before, s.changes
for word in ("WOULD", "factory", "codex", "nodejs", "gh"): assert word in out, (word, out)

# a run makes the users and installs the base programs; a second run changes nothing
s = Server(); out = s.go()
assert {"factory", "codex"} <= set(s.users)
assert {"git", "gh", "nodejs", "python3", "python3-psutil", "python3-pip", "openssl", "cron", "curl"} <= s.pkgs, s.pkgs
assert S.SHARED in s.users["factory"] and S.SHARED in s.users["codex"]
assert not ({"sudo", "root", "docker", "adm"} & (s.users["factory"] | s.users["codex"]))
assert (s.root / "home/factory/.ssh/authorized_keys").read_text() == "ssh-ed25519 AAAA owner@pc\n"
assert (s.root / "var/lib/systemd/linger/factory").exists()
assert "signed-by" in (s.root / "etc/apt/sources.list.d/nodesource.list").read_text()
assert "signed-by" in (s.root / "etc/apt/sources.list.d/github-cli.list").read_text()
done = list(s.changes)
assert "nothing to change" in s.go() and s.changes == done, s.changes[len(done):]

# the factory user's own key file stays
s = Server(); s.users["factory"] = {"factory"}; s.put("home/factory/.ssh/authorized_keys", "mine\n"); s.go()
assert (s.root / "home/factory/.ssh/authorized_keys").read_text() == "mine\n"

# something looks wrong: a factory user with admin rights -> nothing at all is changed
s = Server(); s.users["codex"] = {"codex", "sudo"}; before = s.files()
assert "Nothing changed" in s.go(code=1) and s.changes == [] and s.files() == before

# #5260: a release whose python is too old for the factory (setup.sh needs 3.12) is refused at once, naming the releases that fit
s = Server(); s.python = "Python 3.11.2"; before = s.files()
out = s.go(code=1); assert "Python 3.11 " in out and "Debian 13" in out and "Ubuntu 24.04" in out and "Nothing changed" in out and s.changes == [] and s.files() == before, out
s.go("--check", code=1); s.python = "Python 3.12.3"; s.go()

# root has no key: said, not a success
s = Server(root_key=""); assert "MISSING" in s.go(code=1)

# a failed install is reported, not claimed
s = Server(); s.broken = {"apt-get install"}
assert "FAILED" in s.go(code=1) and "factory" not in s.users

# unknown flag and not root: nothing happens
s = Server(); s.go("--chek", code=2); s.go(code=1, euid=1000); assert s.changes == []
print("ok")
