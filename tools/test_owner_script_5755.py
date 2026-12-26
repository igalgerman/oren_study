"""#5755: the server's Codex setup owner script, with a fake machine: --check changes nothing, a run makes every piece in order (settings only after
the check passes, restart last), a second run does nothing, --undo takes back, no root / unknown flag change nothing."""
import contextlib, io, json, os, shutil, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "owner_scripts"))
import importlib.util
spec = importlib.util.spec_from_file_location("s5755", HERE / "owner_scripts" / "5755_codex_server.py")
S = importlib.util.module_from_spec(spec); spec.loader.exec_module(S)

if os.name == "nt": print("skipped: the script runs on the Linux server"); sys.exit(0)

class Box:
    def __init__(self, check_rc=0, tools_rc=0):
        self.root = Path(tempfile.mkdtemp()); self.calls, self.users, self.pkgs, self.group = [], {"factory": ("1002", "/home/factory")}, {"gh"}, False
        self.check_rc, self.tools_rc, self.logged, self.routed, self.member = check_rc, tools_rc, False, [], set()
        for d in (f"home/factory/{S.private()}", "home/factory/.claude", "home/factory/.ssh", "home/factory/.local/lib/node_modules/@openai/codex", "etc/apparmor.d",
                  "var/lib/systemd/linger", "proc/77"): (self.root / d).mkdir(parents=True)
        (self.root / "home/factory/.ssh/authorized_keys").write_text("ssh-ed25519 x")
        (self.root / "var/lib/systemd/linger/factory").write_text("")
        (self.root / "proc/77/status").write_text("Name:\tsystemd\nGroups:\t1002\n")
        (self.root / "home/factory/.local/lib/node_modules/@openai/codex/package.json").write_text('{"version": "0.177.4"}')

    def run(self, argv, show=False):
        a = [str(x) for x in argv]; self.calls.append(a)
        if a[:2] == ["getent", "passwd"]:
            u = self.users.get(a[2]); return (0, f"{a[2]}:x:{u[0]}:1::{u[1]}:/bin/bash\n") if u else (2, "")
        if a[:2] == ["getent", "group"]: return (0, f"{S.SHARED}:x:990:\n") if self.group else (2, "")
        if a[0] == "id": return 0, a[2] + (f" {S.SHARED}" if a[2] in self.member else "")
        if a[0] == "dpkg-query": return (0, "install ok installed") if a[-1] in self.pkgs else (1, "")
        if a[0] == "node": return 0, "v22.1.0"
        if a[0] == "apt-get" and a[1] == "install": self.pkgs |= set(a[3:])
        if a[0] == "groupadd": self.group = True
        if a[0] == "useradd": self.users[a[-1]] = ("1003", f"/home/{a[-1]}")
        if a[0] == "usermod": self.member.add(a[-1])
        if a[0] == "install" and "-d" in a: Path(a[-1]).mkdir(parents=True, exist_ok=True)
        if a[0] == "npm": p = Path(a[a.index("--prefix") + 1]) / "node_modules/playwright"; p.mkdir(parents=True, exist_ok=True); (p / "package.json").write_text(json.dumps({"version": a[-1].split("@")[1]}))
        if a[0] == "env" and a[-1] == "chromium": Path(a[1].split("=")[1], "chromium-1").mkdir(parents=True, exist_ok=True)
        if a[0] == "systemctl" and a[1] == "show": return 0, "77\n"
        if a[0] == "runuser":
            if "status" in a: return (0 if self.logged else 1), ""
            if a[-1] == "login": self.logged = True
            if a[-1] == "check": return self.check_rc, ""
            if a[-1] == "tools": return self.tools_rc, "PASS git\n" + ("PASS browser" if self.tools_rc == 0 else "FAIL browser: no libnss3")
            if any(x.endswith("5061_role_routing.py") for x in a):
                on = [x for x in a[a.index("--on") + 1:] if x != "--check"] if "--on" in a else []
                if a[-1] == "--check": return 0, "Already done (x)" if self.routed == on else "CHECK: would"
                self.routed = on
        return 0, ""

    def get(self, v, m):
        self.gets = getattr(self, "gets", []) + [v]
        return v or "0.180.0", {"codex": f"codex {v}".encode(), "codex-code-mode-host": f"host {v}".encode()}

    def go(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out): rc = S.main(list(argv), run=self.run, root=self.root, euid=0, get=self.get)
        return rc, out.getvalue()

    def files(self): return sorted(str(p.relative_to(self.root)) for p in self.root.rglob("*") if p.is_file())

# --check: nothing changes
b = Box(); before = b.files()
rc, out = b.go("--check"); assert rc == 0 and "WOULD" in out and "CHECK only" in out, out
assert b.files() == before and not b.users.get("codex") and not (b.root / "srv").exists(), b.files()
assert not any(c[0] in ("npm", "env", "chmod", "apt-get", "useradd", "usermod", "groupadd", "install", "chown", "apparmor_parser", "visudo") or c[:2] == ["systemctl", "restart"] for c in b.calls), b.calls

# a failing launcher check: no codex.json, the router is not touched, no restart
b = Box(check_rc=1); rc, out = b.go(); priv = b.root / "home/factory" / S.private()
assert rc == 1 and "FAIL" in out and not (priv / "codex.json").exists() and not b.routed and ["systemctl", "restart", "user@1002.service"] not in b.calls, out

# the run
b = Box(); rc, out = b.go(); assert rc == 0 and "ALL PASSED" in out, out
priv = b.root / "home/factory" / S.private()
cfg = json.loads((priv / "codex.json").read_text())
assert cfg["user"] == "codex" and cfg["work"] == "/srv/codex-work" and cfg["codex"] == "/opt/codex/0.177.4/codex", cfg
assert {"/home/factory", f"/home/factory/{S.private()}", "/home/factory/.claude", "/root"} <= set(cfg["deny"]), cfg
exe, host = b.root / "opt/codex/0.177.4/codex", b.root / "opt/codex/0.177.4/codex-code-mode-host"      # #5997: the pair, one version, one folder
assert exe.read_bytes() == b"codex 0.177.4" and host.read_bytes() == b"host 0.177.4" and all(f.stat().st_mode & 0o777 == 0o755 for f in (exe, host))
assert all(["chown", "factory:factory", str(f)] in b.calls for f in (exe, host)), b.calls
assert (b.root / S.SUDOERS).read_text() == S.RULE
assert (b.root / S.PROFILE).read_text() == S.OWN_PROFILE and b.routed and b.logged and (b.root / "srv/codex-work/ws").is_dir()
assert b.calls[-1] == ["systemctl", "restart", "user@1002.service"], b.calls[-1]
# #6174 the browser of a tester run: pinned, no install scripts, root's and readable by all, proved as the Codex user before the testers go to the router
web = str(b.root / "opt/codex-browser")
assert ["npm", "install", "--prefix", web, "--ignore-scripts", "--no-audit", "--no-fund", "playwright@1.63.0"] in b.calls and ["chmod", "-R", "a+rX", web] in b.calls, b.calls
assert any(c[0] == "env" and c[1] == f"PLAYWRIGHT_BROWSERS_PATH={web}/browsers" and c[-3:] == ["install", "--with-deps", "chromium"] for c in b.calls), b.calls
at = lambda word: next(i for i, c in enumerate(b.calls) if word in c)
assert b.routed == ["worker", "reviewer", "tester"] and at("check") < at("npm") < at("tools") < at("--on"), b.routed
assert {"browser", "done"} <= set(json.loads((b.root / S.STATE).read_text())), "both cards can close"

# a second run: nothing to do
(b.root / "proc/77/status").write_text("Groups:\t1002 990\n"); n = len(b.calls)
rc, out = b.go(); assert rc == 0 and "Already done" in out, out
rc, out = b.go("--check"); assert "Already done" in out, out
assert b.gets == ["0.177.4"], b.gets

# #5997 a second run adds a missing host: in the version's own folder, and for an older install (one flat program), whose settings then point at the pair
host.unlink(); rc, out = b.go("--check"); assert rc == 0 and "WOULD" in out and "host" in out and not host.exists(), out
before = (priv / "codex.json").read_text()
rc, out = b.go(); assert rc == 0 and host.read_bytes() == b"host 0.177.4" and (priv / "codex.json").read_text() == before, out
for flat, v in (("codex-0.179.1", "0.179.1"), ("codex", "0.177.4")):
    (b.root / "opt/codex" / flat).write_bytes(b"flat"); (priv / "codex.json").write_text(json.dumps({**cfg, "codex": f"/opt/codex/{flat}", "disable": ["x"]}))
    b.check_rc = 1; rc, out = b.go(); assert rc == 1 and json.loads((priv / "codex.json").read_text())["codex"] == f"/opt/codex/{flat}", out      # a failing check: the old settings stay
    b.check_rc = 0; rc, out = b.go(); assert rc == 0, out
    now = json.loads((priv / "codex.json").read_text()); assert now == {**cfg, "codex": f"/opt/codex/{v}/codex", "disable": ["x"]}, now
    assert (b.root / f"opt/codex/{v}/codex-code-mode-host").is_file() and json.loads((priv / "codex.json.bak").read_text())["codex"] == f"/opt/codex/{flat}"
    rc, out = b.go(); assert rc == 0 and "Already done" in out, out
(priv / "codex.json").write_text("not json"); rc, out = b.go(); assert rc == 1 and "codex.json" in out and (priv / "codex.json").read_text() == "not json", out
(priv / "codex.json").write_text(json.dumps(cfg))

# the real download step: both files of one release; a release without the host stops the script
import tarfile, tool_update as TU
def tgz(name):
    f = io.BytesIO()
    with tarfile.open(fileobj=f, mode="w:gz") as t: m = tarfile.TarInfo(name); m.size = 1; t.addfile(m, io.BytesIO(b"x"))
    return f.getvalue()
asked = []
def web(url): asked.append(url); return json.dumps({"tag_name": "rust-v0.180.0"}).encode() if "api.github.com" in url else tgz(url.rsplit("/", 1)[1].removesuffix(".tar.gz"))
v, got = S.fetch(None, "x86_64", web); assert v == "0.180.0" and got == {"codex": b"x", "codex-code-mode-host": b"x"}, (v, got)
assert all("/rust-v0.180.0/" in u for u in asked[1:]) and len(asked) == 3, asked
try: S.fetch("0.180.0", "x86_64", lambda url: tgz("codex-x86_64-unknown-linux-musl")); assert False, "a release without the host was taken"
except S.Failed as e: assert "codex-code-mode-host" in str(e), e

# #6174 a server that was set up before (workers only): the same command adds only the browser and the roles
shutil.rmtree(b.root / "opt/codex-browser"); st = json.loads((b.root / S.STATE).read_text()); st.pop("browser"); (b.root / S.STATE).write_text(json.dumps(st)); b.routed = ["worker"]
rc, out = b.go("--check"); assert rc == 0 and out.count("WOULD") == 2 and "Chromium" in out and "reviewer" in out and b.routed == ["worker"] and not (b.root / "opt/codex-browser").exists(), out
rc, out = b.go(); assert rc == 0 and out.count("CHANGED") == 2 and b.routed == ["worker", "reviewer", "tester"], out
rc, out = b.go(); assert rc == 0 and "Already done" in out, out
# a browser that does not work: said, reviews go on, testers stay with Claude, its card stays open; the next run tries again
c = Box(tools_rc=1); rc, out = c.go(); st = json.loads((c.root / S.STATE).read_text())
assert rc == 1 and "FAIL browser" in out and "tester runs stay with Claude" in out and c.routed == ["worker", "reviewer"] and "done" in st and "browser" not in st, out
c.tools_rc = 0; rc, out = c.go(); assert rc == 0 and c.routed == ["worker", "reviewer", "tester"], out

# --undo
(b.root / "srv/codex-work").chmod(0o2770)
rc, out = b.go("--undo"); assert rc == 0 and "Undone" in out, out
assert not (b.root / S.SUDOERS).exists() and not (priv / "codex.json").exists() and (priv / "codex.json.off").exists() and not b.routed
assert not (b.root / "srv/codex-work").exists() and list((b.root / "srv").glob("codex-work.old-*"))
assert all(p.stat().st_mode & 0o7777 == 0o700 for p in (b.root / "srv").glob("codex-work.old-*"))
rc, out = b.go("--undo"); assert rc == 0 and "Nothing changed" in out, out

# a foreign sudo rule: stops before anything is made
b = Box(); (b.root / S.SUDOERS).parent.mkdir(parents=True); (b.root / S.SUDOERS).write_text("other")
rc, out = b.go(); assert rc == 1 and "other content" in out and "codex" not in b.users and not (b.root / "srv").exists(), out

# no root, unknown flag
for argv, want in (([], 1), (["--check"], 0)):
    out = io.StringIO()
    with contextlib.redirect_stdout(out): assert S.main(argv, run=None, euid=1002) == want
    assert S.ONE in out.getvalue()
with contextlib.redirect_stderr(io.StringIO()): assert S.main(["--nope"], run=None, euid=0) == 2
print("OK")
