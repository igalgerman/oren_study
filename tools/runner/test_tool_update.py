#!/usr/bin/env python3
"""#4144 keep Claude Code and Codex updated: up to date, update applied, health fails -> rollback + alarm, busy skipped, behind > 3 days,
check idle > 2 days, new models recorded. Run: python3 tools/runner/test_tool_update.py"""
import os, sys, tempfile, time
os.environ["OREN_TEST"] = "1"
os.environ["OREN_HOME"] = tempfile.mkdtemp(prefix="home-test-")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tool_update as T
T.hc_path = lambda: None          # #5715 no herdr on the test machine unless a test says so

def check(c, msg):
    if not c: print("FAIL:", msg); sys.exit(1)

DAY = 86400
class Sys:
    def __init__(self, installed="1.0.0", latest="1.1.0", busy=False, health_ok=True, models=("m1",), install_ok=True, old_ok=True):
        self.v, self.latest, self.busy_, self.health_ok, self.models, self.calls = installed, latest, busy, health_ok, list(models), []
        self.install_ok, self.old_ok = install_ok, old_ok
    def installed(self, i): return self.v
    def latest_of(self, i): return self.latest
    def busy(self, i): return self.busy_
    def install(self, i, version):
        self.calls.append(("install", version))
        if not self.install_ok and version == self.latest: return False, "npm EBUSY"
        self.v = version; return True, ""
    def health(self, i):
        self.calls.append(("health", self.v))
        ok = self.health_ok if self.v == self.latest else self.old_ok
        return ok, ("" if ok else "codex login: rc=1")
    def model_list(self, i): return self.models

INST = [{"name": "owner-claude", "tool": "claude"}]
def run(s, now, st=None, installs=INST):
    alarms, logs = [], []
    st = T.tick(now, s, lambda rule, subj, text: alarms.append((rule, subj, text)), logs.append, installs=installs, state=st if st is not None else {}, force=True)
    return st, alarms, logs

T0 = time.time()
# up to date: nothing installed, no alarm
s = Sys(installed="1.1.0"); st, al, _ = run(s, T0)
check(not [c for c in s.calls if c[0] == "install"] and not al, "up to date installs nothing")
check(st["owner-claude"]["version"] == "1.1.0", "version recorded")

# update applied after a green health check, the new version is recorded
s = Sys(); st, al, _ = run(s, T0)
check(s.calls == [("health", "1.0.0"), ("install", "1.1.0"), ("health", "1.1.0")] and s.v == "1.1.0" and not al, f"update applied {s.calls}")
check(st["owner-claude"]["version"] == "1.1.0" and st["owner-claude"]["result"].startswith("updated"), "status shows the update")

# health check fails: previous version restored, alarm raised
s = Sys(health_ok=False); st, al, _ = run(s, T0)
check(s.v == "1.0.0" and ("install", "1.0.0") in s.calls, "rolled back to the previous version")
check(len(al) == 1 and al[0][0] == "TOOL-UPDATE-FAILED" and "owner-claude" in al[0][1], f"alarm on failed health {al}")
check(st["owner-claude"]["result"].startswith("rolled back"), "status says rolled back")
check("codex login" in al[0][2] and "codex login" in st["owner-claude"]["result"], f"the failing check is named {al}")
check("npm install" not in al[0][2], f"no owner command that installs the failed version {al}")

# #4454 the health check already fails before the update: nothing installed or rolled back, the result names the check
s = Sys(old_ok=False); st, al, _ = run(s, T0)
check(s.calls == [("health", "1.0.0")] and s.v == "1.0.0", f"already failing: nothing installed {s.calls}")
r = st["owner-claude"]["result"]
check("before the update" in r and "codex login" in r and "1.1.0 failed" not in r, f"result names the failing check, not the new version: {r}")
check(not [a for a in al if a[0] == "TOOL-UPDATE-FAILED"], f"no update-failed alarm when the old version already fails {al}")

# #4454 the install command itself fails: nothing to restore, the alarm says the install failed, no owner command
s = Sys(install_ok=False); st, al, _ = run(s, T0)
check(s.calls == [("health", "1.0.0"), ("install", "1.1.0"), ("health", "1.0.0")] and s.v == "1.0.0", f"failed install, old still healthy: no restore {s.calls}")
r = st["owner-claude"]["result"]
check("install" in r and "health check" not in r, f"result says the install failed: {r}")
check(len(al) == 1 and al[0][0] == "TOOL-UPDATE-FAILED" and "install" in al[0][2] and "npm install" not in al[0][2], f"install-failed alarm {al}")

# #5235 the service holds files during the install: the status names the reason; an old version left broken is reinstalled
check("EBUSY" in r and "EBUSY" in al[0][2], f"the reason of the failed install is in the status and alarm: {r}")
class Half(Sys):
    broken = False
    def install(self, i, version):
        done = super().install(i, version); self.broken = not done[0]; return done
    def health(self, i):
        ok = super().health(i)
        return (False, "codex --version unreadable") if self.broken else ok
s = Half(install_ok=False); st, al, _ = run(s, T0)
r = st["owner-claude"]["result"]
check(s.calls[-1] == ("install", "1.0.0") and not s.broken, f"broken by the failed install: old version reinstalled {s.calls}")
check("EBUSY" in r and "1.0.0 restored" in r and len(al) == 1 and "restored" in al[0][2], f"restore said in the status and alarm: {r}")

# #4953 the Codex user runs the codex.exe of its settings and has no Node: npm never touches it; the release exe is fetched next to the
# old one, answers --version, then the settings switch to it
class CU(Sys):
    def __init__(self, fetched=True, answers=None, **k):
        super().__init__(**k); self.fetched, self.answers = fetched, answers
    def fetch_exe(self, i, version):
        self.calls.append(("fetch", version)); return f"C:\\cx\\codex-{version}.exe" if self.fetched else None
    def exe_version(self, i, path):
        self.calls.append(("version", path)); return self.answers if self.answers is not None else self.latest
    def switch_exe(self, i, path):
        self.calls.append(("switch", path)); self.v = self.latest; return True
cu = [{"name": "codex-user", "tool": "codex", "codex_user": True}]
s = CU(); st, al, _ = run(s, T0, installs=cu)
check(not [c for c in s.calls if c[0] == "install"], f"codex user: npm install never run {s.calls}")
check(s.calls == [("fetch", "1.1.0"), ("version", "C:\\cx\\codex-1.1.0.exe"), ("switch", "C:\\cx\\codex-1.1.0.exe")], f"codex user: fetch, check, switch {s.calls}")
r = st["codex-user"]["result"]
check("updated to 1.1.0" in r and "cannot be updated" not in r and st["codex-user"]["version"] == "1.1.0", f"codex user row says updated to X: {r}")
check(not al and st["codex-user"]["behind_since"] is None, f"codex user updated: no alarm {al}")
# the new exe does not answer --version: nothing switched, old exe kept, alarm
s = CU(answers=""); st, al, _ = run(s, T0, installs=cu)
check(not [c for c in s.calls if c[0] == "switch"] and s.v == "1.0.0", f"failed version check: settings not switched {s.calls}")
r = st["codex-user"]["result"]
check("1.0.0 kept" in r and "--version" in r, f"row says the old exe is kept: {r}")
check([a[0] for a in al] == ["TOOL-UPDATE-FAILED"], f"failed version check alarms {al}")
# the download fails: nothing switched, the row says so
s = CU(fetched=False); st, al, _ = run(s, T0, installs=cu)
check(s.calls == [("fetch", "1.1.0")] and "download" in st["codex-user"]["result"], f"failed download: nothing else {s.calls} {st['codex-user']}")
# Codex running: skipped, nothing fetched
s = CU(busy=True); st, al, _ = run(s, T0, installs=cu)
check(not s.calls and st["codex-user"]["result"].startswith("skipped"), f"running codex: skipped {s.calls}")

# busy tool: skipped, never touched
s = Sys(busy=True); st, al, _ = run(s, T0)
check(not s.calls and s.v == "1.0.0", "busy tool is not touched")
check(st["owner-claude"]["result"].startswith("skipped"), "status says skipped")

# behind for more than 3 days: alarm; not before
st = {}; s = Sys(busy=True)
st, al, _ = run(s, T0, st); check(not al, "no alarm on day 0")
st, al, _ = run(s, T0 + 2 * DAY, st); check(not al, "no alarm on day 2")
st, al, _ = run(s, T0 + 3.5 * DAY, st)
check([a[0] for a in al] == ["TOOL-BEHIND"], f"alarm after 3 days behind {al}")
s.busy_ = False; st, al, _ = run(s, T0 + 4 * DAY, st)
check(st["owner-claude"]["behind_since"] is None and s.v == "1.1.0", "behind clock resets once updated")

# the check itself has not run for 2 days
st = {"_last_run": T0 - 3 * DAY}
alarms = []; T.watch(T0, st, lambda *a: alarms.append(a))
check(alarms and alarms[0][0] == "TOOL-UPDATE-IDLE", "idle alarm after 2 days without a run")
alarms = []; T.watch(T0, {"_last_run": T0 - DAY}, lambda *a: alarms.append(a)); check(not alarms, "no idle alarm after 1 day")

# new models are recorded (Codex model list)
s = Sys(installed="1.1.0", models=("a", "b")); st, _, _ = run(s, T0)
s.models = ["a", "b", "c"]; st, _, logs = run(s, T0 + DAY, st)
check(st["owner-claude"]["new_models"] == ["c"], f"new model recorded {st['owner-claude']}")

# a failing latest lookup is not an update and not a crash
s = Sys(); s.latest_of = lambda i: None; st, al, _ = run(s, T0); check(not s.calls, "unknown latest: nothing installed")

# status text for the owner
check("owner-claude" in T.status_text({"owner-claude": {"version": "1.1.0", "latest": "1.1.0", "result": "up to date"}}), "status text names the install")

# Sys._run through a fake codex_launch (launch returns TEXT): the Codex user is read, not swallowed
import types
fake = types.ModuleType("codex_launch")
fake.load_settings = lambda: {"codex": "C:\\cx\\codex.exe"}
fake.System = lambda: None
fake.system32 = lambda n: n
seen = []
def launch(cfg, system, line, app, timeout=0): seen.append((line, app)); return 0, "codex-cli 0.9.1\n", "", False
fake.launch = launch
sys.modules["codex_launch"] = fake
real = T.Sys("nt")
check(real.installed({"name": "u", "tool": "codex", "codex_user": True}) == "0.9.1", "codex user version read from text output")
check(seen[0][1] == "C:\\cx\\codex.exe", "the Codex user's own codex.exe is run")
fake.launch = lambda *a, **k: (0, b"codex-cli 0.9.2", b"", False)
check(real.installed({"name": "u", "tool": "codex", "codex_user": True}) == "0.9.2", "bytes output tolerated too")

# #4953 the real codex.exe step with a fake exe in a temp folder: fetched next to the old one, backup of the settings, version checked
import io, json, zipfile
from pathlib import Path
d = Path(tempfile.mkdtemp(prefix="cx-")); old = d / "codex.exe"; old.write_bytes(b"OLD")
cfgp = d / "codex.json"; cfgp.write_text(json.dumps({"codex": str(old), "work": str(d)}), encoding="utf-8")
os.environ["CODEX_SETTINGS"] = str(cfgp)
fake.load_settings = lambda: json.loads(cfgp.read_text(encoding="utf-8"))
buf = io.BytesIO()
with zipfile.ZipFile(buf, "w") as z: z.writestr(T.WIN_ASSET[:-4], b"NEW")
real = T.Sys("nt"); got = []
real.download = lambda url: got.append(url) or buf.getvalue()
ui = {"name": "codex-user", "tool": "codex", "codex_user": True}
p = real.fetch_exe(ui, "0.179.0")
check(p and Path(p).parent == d and Path(p).read_bytes() == b"NEW" and old.read_bytes() == b"OLD", f"new exe next to the old one, old kept: {p}")
check(got and "rust-v0.179.0" in got[0] and got[0].endswith(T.WIN_ASSET), f"the public release asset is fetched: {got}")
fake.launch = lambda cfg, system, line, app, timeout=0: (seen.append(app), (0, "codex-cli 0.179.0", "", False))[1]
check(real.exe_version(ui, p) == "0.179.0" and seen[-1] == p, f"version asked of the NEW exe {seen[-1:]}")
fake.launch = lambda *a, **k: (1, "", "boom", False)
check(not real.exe_version(ui, p), "an exe that does not answer has no version")
check(real.switch_exe(ui, p), "switch done")
check(json.loads(cfgp.read_text(encoding="utf-8"))["codex"] == p, "settings point at the new exe")
bak = json.loads((d / "codex.json.bak").read_text(encoding="utf-8"))
check(bak["codex"] == str(old) and old.exists(), "backup of the old settings, old exe still there")
real.download = lambda url: None
check(real.fetch_exe(ui, "0.180.0") is None, "failed download -> None")
# #4870: once a switch succeeds only the new exe and the previous one (the rollback target) stay; older codex-<X>.exe files are removed
(d / "codex-0.170.0.exe").write_bytes(b"STALE"); prev = d / "codex-0.178.0.exe"; prev.write_bytes(b"PREV"); new = d / "codex-0.180.0.exe"; new.write_bytes(b"NEW2")
cfgp.write_text(json.dumps({"codex": str(prev), "work": str(d)}), encoding="utf-8")
check(real.switch_exe(ui, str(new)), "second switch done")
check(not (d / "codex-0.170.0.exe").exists() and prev.exists() and new.exists() and old.exists() and not Path(p).exists(),
      f"only the new and the previous exe stay (the plain codex.exe is never touched): {sorted(x.name for x in d.iterdir())}")
# #4870: tool_update finds the settings by codex_launch's own rule
import importlib.util
_spec = importlib.util.spec_from_file_location("codex_launch_real", str(Path(T.__file__).parent / "codex_launch.py")); CLR = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(CLR)
check(T.codex_settings_path() == CLR.settings_path() == cfgp, f"one settings rule: {T.codex_settings_path()} {CLR.settings_path()}")

# #5525 Linux: with the Codex settings file the daily check covers the Codex user's program; without it nothing is looked at
import shutil, subprocess, tarfile
lx = Path(tempfile.mkdtemp(prefix="lx-"))
none = lx / "none.json"; os.environ["CODEX_SETTINGS"] = str(none)
names = lambda: [i["name"] for i in T.load_installs(lx / "no-installs.json", "posix")]
check(names() == ["owner-claude"], f"linux without Codex settings: no codex install {names()}")
s = Sys(installed="1.1.0"); st, al, _ = run(s, T0, installs=T.load_installs(lx / "no-installs.json", "posix"))
check(list(k for k in st if not k.startswith("_")) == ["owner-claude"] and not al, f"nothing checked, nothing alarms {st} {al}")
old = lx / "codex"; old.write_bytes(b"OLD"); none.write_text(json.dumps({"user": "codex", "codex": str(old), "work": str(lx), "deny": [str(lx / "private")]}), encoding="utf-8")
check(names() == ["owner-claude", "codex-user"], f"linux with Codex settings: the Codex user's program only {names()}")

# the real Sys and the real codex_launch, only the start as the Codex user is faked
sys.modules["codex_launch"] = CLR
class LX:
    linux = True
    answer = "codex-cli 1.1.0"
    def __init__(self): self.ran = []
    def run_as(self, user, password, line, app, cwd, stdin, timeout, echo=None):
        self.ran.append((user, list(line)))
        if CLR.HOST_OK in line: p = subprocess.run(list(line)); return p.returncode, b"", b"", False      # the real shell test on the real files
        said = "codex-cli 1.0.0" if line[0] == str(old) else LX.answer
        return (0 if said else 1), said.encode(), b"", False
lxs = LX(); CLR.here = lambda os_name=None: lxs
def tgz(name, data):
    b = io.BytesIO()
    with tarfile.open(fileobj=b, mode="w:gz") as t:
        m = tarfile.TarInfo(name); m.size = len(data); t.addfile(m, io.BytesIO(data))
    return b.getvalue()
host_tgz = tgz("codex-code-mode-host-x86_64-unknown-linux-musl", b"HOST")
def linux(data, machine="x86_64", host=host_tgz):
    real = T.Sys("posix", machine); urls = []
    real.download = lambda url: urls.append(url) or (host if "code-mode-host" in url else data)
    real.latest_of = lambda i: "1.1.0"; real.busy = lambda i: False
    return real, urls
cu = [{"name": "codex-user", "tool": "codex", "codex_user": True}]
new = lx / "1.1.0" / "codex"; newhost = new.with_name("codex-code-mode-host")
good = tgz("codex-x86_64-unknown-linux-musl", b"NEW")

# a failed download, unpack or version check keeps the old program and names the step
for data, step in ((None, "download"), (b"not a tar", "unpacking"), (tgz("readme", b"x"), "unpacking")):
    st, al, _ = run(linux(data)[0], T0, installs=cu); r = st["codex-user"]["result"]
    check(step in r and "1.0.0 kept" in r and not new.exists() and json.loads(none.read_text())["codex"] == str(old), f"{step} failed: {r}")
for said in ("", "codex-cli 0.9.0"):
    LX.answer = said; st, al, _ = run(linux(good)[0], T0, installs=cu); r = st["codex-user"]["result"]
    check("--version" in r and "1.0.0 kept" in r and json.loads(none.read_text())["codex"] == str(old) and [a[0] for a in al] == ["TOOL-UPDATE-FAILED"], f"failed version check: {r} {al}")

LX.answer = "codex-cli 1.1.0"; real, urls = linux(good); lxs.ran.clear()
st, al, _ = run(real, T0, installs=cu)
check("updated to 1.1.0" in st["codex-user"]["result"] and not al, f"linux update {st['codex-user']} {al}")
REL = "https://github.com/openai/codex/releases/download/rust-v1.1.0/"
check(sorted(urls) == [REL + "codex-code-mode-host-x86_64-unknown-linux-musl.tar.gz", REL + "codex-x86_64-unknown-linux-musl.tar.gz"], f"#5997 both files of the same release {urls}")
check(new.read_bytes() == b"NEW" and newhost.read_bytes() == b"HOST" and old.read_bytes() == b"OLD", "the pair in its version folder, old kept")
check(os.name == "nt" or all(f.stat().st_mode & 0o777 == 0o755 for f in (new, newhost, new.parent)), "the Codex user can read and run both")
check([a for _, a in lxs.ran if a[-1] == "--version"] == [[str(old), "--version"], [str(new), "--version"]] and {u for u, _ in lxs.ran} == {"codex"}, f"both asked as the Codex user {lxs.ran}")
check(json.loads(none.read_text())["codex"] == str(new), "settings point at the new program")
# older downloads are removed; the new one, the previous one and the plain program stay
def pair(v, host=True):
    (lx / v).mkdir(exist_ok=True); p = lx / v / "codex"; p.write_bytes(b"x")
    if host: h = p.with_name("codex-code-mode-host"); h.write_bytes(b"h"); h.chmod(0o755)
    return p
def left(): return sorted(f.name for f in lx.iterdir() if not f.name.startswith("none.json"))
pair("0.8.0"); pair("1.2.0"); (lx / "codex-0.9.0").write_bytes(b"x"); (lx / "codex-notes").write_bytes(b"x"); (lx / "keep").mkdir()
check(real.switch_exe(cu[0], str(lx / "1.2.0" / "codex")), "second switch")
check(left() == ["1.1.0", "1.2.0", "codex", "codex-notes", "keep"], f"linux pruning: the current and the previous version stay {left()}")

# #5997 a failed host download keeps the old setting, whichever way it fails
def setting(p): none.write_text(json.dumps({"user": "codex", "codex": str(p), "work": str(lx), "deny": [str(lx / "private")]}), encoding="utf-8")
setting(old)
shutil.rmtree(lx / "1.1.0")
for bad, step in ((None, "download"), (b"not a tar", "unpacking"), (good, "unpacking")):
    st, al, _ = run(linux(good, host=bad)[0], T0, installs=cu); r = st["codex-user"]["result"]
    check(step in r and "host" in r and "1.0.0 kept" in r and json.loads(none.read_text())["codex"] == str(old), f"#5997 host {step} failed: {r}")

# #5997 the latest version is set already, but its host is missing: the next run installs the pair (the server's state on 25 Dec: a flat codex-<version>)
flat = lx / "codex-1.1.0"; flat.write_bytes(b"FLAT"); setting(flat)
real, urls = linux(good); st, al, _ = run(real, T0, installs=cu); r = st["codex-user"]
check(json.loads(none.read_text())["codex"] == str(new) and newhost.read_bytes() == b"HOST" and "host" in r["result"] and r["version"] == "1.1.0" and not al, f"flat install repaired {r} {al}")
check(flat.exists(), "the program before it stays as the way back")
real, urls = linux(good); st, al, _ = run(real, T0, installs=cu)
check(st["codex-user"]["result"] == "up to date" and not urls, f"a whole pair is left alone {st['codex-user']} {urls}")
# the host is gone from the current version's own folder: put back there; the previous version is not lost
newhost.unlink(); prev = pair("1.0.5"); real, urls = linux(good)
st = T.tick(T0, real, lambda *a: None, lambda t: None, installs=cu, state={}, force=True, dry=True)
check("host" in st["codex-user"]["result"] and not urls and not newhost.exists(), f"a look only says it {st['codex-user']}")
real, urls = linux(good); st, al, _ = run(real, T0, installs=cu)
check(newhost.read_bytes() == b"HOST" and json.loads(none.read_text())["codex"] == str(new) and prev.exists(), f"host put back in place {st['codex-user']}")
# a host that only the factory may run counts as missing; a failed repair keeps the setting and is said after 3 days
newhost.chmod(0o644); st = {}
for day, want in ((0, []), (4, ["TOOL-BEHIND"])):
    st, al, _ = run(linux(good, host=None)[0], T0 + day * DAY, st, installs=cu)
    check("download" in st["codex-user"]["result"] and [a[0] for a in al if a[1] == "codex-user"] == want and json.loads(none.read_text())["codex"] == str(new), f"failed repair, day {day}: {st['codex-user']} {al}")
st, al, _ = run(linux(good)[0], T0 + 5 * DAY, st, installs=cu)
check(os.access(newhost, os.X_OK) and st["codex-user"]["behind_since"] is None, "repaired on the next run")
# an installed version newer than npm's latest is repaired as itself, never set back
newhost.unlink(); real, urls = linux(good); real.latest_of = lambda i: "1.0.9"; run(real, T0, installs=cu)
check(urls and all("rust-v1.1.0/" in u for u in urls) and newhost.exists(), f"no downgrade {urls}")
# a `check` that FAILs (here: for the missing host) does not stop the repair
newhost.unlink(); real, urls = linux(good); real.health = lambda i: (False, "codex_launch check: code mode host"); run(real, T0, installs=cu)
check(newhost.exists(), "a failing check does not stop the repair")

real, urls = linux(good, "aarch64"); real.fetch_exe(cu[0], "1.3.0")
check(sorted(u.rsplit("/", 1)[1] for u in urls) == ["codex-aarch64-unknown-linux-musl.tar.gz", "codex-code-mode-host-aarch64-unknown-linux-musl.tar.gz"], f"arm64 assets {urls}")
real, urls = linux(good, "riscv64")
check(real.fetch_exe(cu[0], "1.3.0") is None and not urls, "unknown processor: nothing downloaded")

# busy: a plain program or node running the package; an unrelated list is not busy
check(T.busy_in("node C:/x/node_modules/@anthropic-ai/claude-code/cli.js --resume", "claude"), "npm-installed Claude Code (node) is busy")
check(T.busy_in("claude --print hi", "claude") and T.busy_in("C:\\x\\codex.exe exec", "codex"), "own program is busy")
check(not T.busy_in("bash\nvim notes.txt\nnpm install -g @anthropic-ai/claude-code@2", "codex"), "other tool is not busy")

# #5235 only a real session counts: the program itself, or node running its package (Windows lines are 'name command line')
for tool, line in [
    ("codex", r'codex.exe "C:\x\codex.exe" exec'), ("codex", "codex.exe "), ("codex", "codex-0.179.0.exe C:\\cx\\codex-0.179.0.exe exec"),
    ("codex", r'node.exe "C:\Program Files\nodejs\node.exe" "C:\Users\a b\AppData\Roaming\npm\node_modules\@openai\codex\bin\codex.js" exec'),
    ("codex", "node --no-warnings /usr/local/bin/codex"), ("codex", "/usr/local/bin/codex resume"),
    ("claude", "claude.exe claude --resume"), ("claude", "node /usr/lib/node_modules/@anthropic-ai/claude-code/cli.js")]:
    check(T.busy_in(line, tool), f"a real {tool} session is busy: {line}")
for tool, line in [
    ("codex", r"codex-windows-sandbox-service.exe C:\x\codex-windows-sandbox-service.exe"),
    ("codex", "codex-windows-sandbox-service.exe "),
    ("codex", 'claude.exe claude --print "fix the codex updater, see node_modules/@openai/codex/bin/codex.js"'),
    ("codex", 'powershell.exe powershell -Command "Get-Process codex"'), ("codex", "bash -c grep codex log"),
    ("codex", r'node.exe node C:\x\node_modules\npm\bin\npm-cli.js install -g @openai/codex@1.2.3'),
    ("codex", "node server.js --tool codex"),
    ("claude", "codex.exe codex exec 'update claude-code'"), ("claude", "node server.js /x/node_modules/@anthropic-ai/claude-code/cli.js"),
    ("claude", "vim claude-code.md")]:
    check(not T.busy_in(line, tool), f"not a {tool} session: {line}")

# #5235 the real npm install names the npm error code as the reason
class R:
    returncode, stdout, stderr = 1, "", "npm error code EBUSY\nnpm error path C:\\x\n"
keep = T.utf8run.run; T.utf8run.run = lambda *a, **k: R()
check(T.Sys().install({"name": "o", "tool": "codex"}, "1.1.0") == (False, "npm EBUSY"), "npm error code is the reason")
R.stderr = ""; check(T.Sys().install({"name": "o", "tool": "codex"}, "1.1.0") == (False, "npm exit 1"), "no code: the exit code")
T.utf8run.run = keep

# unreadable install: alarm after 3 days, once
class U(Sys):
    def installed(self, i): return None
st = {}; s = U()
st, al, _ = run(s, T0, st); check(not al, "no unreadable alarm on day 0")
for d in (1, 2, 3): st, al, _ = run(s, T0 + d * DAY, st)
check(not al, "no alarm up to day 3")
st, al, _ = run(s, T0 + 4 * DAY, st); check([a[0] for a in al] == ["TOOL-UNREADABLE"], f"unreadable alarm {al}")
st, al, _ = run(s, T0 + 5 * DAY, st); check(not al, "unreadable alarm only once")

# #5715 Linux Claude Code: role sessions always run, so the new version is installed BESIDE the running one and only the link moves
class Beside(Sys):
    def beside(self, i): return True
s = Beside(busy=True); st, al, _ = run(s, T0)
check(("install", "1.1.0") in s.calls and st["owner-claude"]["result"].startswith("updated") and not al, f"a running session does not block a beside install {s.calls}")
check(T.Sys("posix").beside({"tool": "claude"}) and not T.Sys("nt").beside({"tool": "claude"}) and not T.Sys("posix").beside({"tool": "codex", "codex_user": True}), "only Claude on Linux installs beside")

# the real link switch from a native executable: fake npm rejects an occupied bin path with EEXIST
if os.name != "nt":
    home = Path(tempfile.mkdtemp(prefix="beside-")); keep_home = os.environ.get("HOME"); os.environ["HOME"] = str(home)
    def program(path, v):
        path.parent.mkdir(parents=True, exist_ok=True); path.write_text(f"#!/bin/sh\necho {v}\n"); path.chmod(0o755)
    link = home / ".local" / "bin" / "claude"; program(link, "1.0.0")
    old_prog = link.with_name("claude.old")
    root = home / ".local" / "share" / "factory-claude"
    class Npm(T.Sys):
        latest, broken, fail = "1.1.0", False, False
        def latest_of(self, i): return self.latest
        def model_list(self, i): return []
        def _run(self, i, argv, timeout=300):
            if argv[0] == "npm":
                if self.fail: self.err = "npm error code ENOSPC"; return 1, ""
                prefix = Path(argv[argv.index("--prefix") + 1]) if "--prefix" in argv else home / ".local"
                dest = prefix / "bin" / "claude"
                if dest.exists():
                    self.err = "npm error code EEXIST"
                    return 1, ""
                program(dest, "broken" if self.broken else argv[-1].rsplit("@", 1)[1])
                return 0, ""
            return super()._run(i, argv, timeout)
    ci = [{"name": "owner-claude", "tool": "claude"}]
    n = Npm("posix"); n.proc = home / "noproc"
    st, al, _ = run(n, T0, installs=ci)
    check(st["owner-claude"]["result"].startswith("updated 1.0.0 -> 1.1.0") and os.readlink(link) == str(root / "1.1.0" / "bin" / "claude") and old_prog.exists() and not al, f"updated over native Claude, old executable kept {st} {al}")
    # a running process uses 1.1.0: it survives two later updates; an unused older one is removed
    fake_proc = home / "proc" / "42"; fake_proc.mkdir(parents=True); (fake_proc / "exe").symlink_to(root / "1.1.0" / "bin" / "claude")
    n.proc = home / "proc"
    for v in ("1.2.0", "1.3.0", "1.4.0"): n.latest = v; st, al, _ = run(n, T0, st, installs=ci)
    check(sorted(d.name for d in root.iterdir()) == ["1.1.0", "1.3.0", "1.4.0"], f"in use, previous and current stay: {sorted(d.name for d in root.iterdir())}")
    # npm fails: the link stays on the working version
    n.latest, n.fail = "1.5.0", True; st, al, _ = run(n, T0, st, installs=ci)
    check("ENOSPC" in st["owner-claude"]["result"] and "1.4.0" in os.readlink(link) and [a[0] for a in al] == ["TOOL-UPDATE-FAILED"], f"failed install {st} {al}")
    # the new program does not answer --version: never switched to
    n.latest, n.fail, n.broken = "1.6.0", False, True; st, al, _ = run(n, T0, st, installs=ci)
    check("1.4.0" in os.readlink(link) and "--version" in st["owner-claude"]["result"], f"unreadable new program is not switched to {st}")
    # the health check fails AFTER the switch: the link goes back, no second npm run
    class Sick(Npm):
        def health(self, i): return (False, "boom") if self.installed(i) == "1.7.0" else (True, "")
    n = Sick("posix"); n.proc = home / "noproc"; n.latest = "1.7.0"; before = os.readlink(link)
    st, al, _ = run(n, T0, {}, installs=ci)
    check(os.readlink(link) == before and st["owner-claude"]["result"].startswith("rolled back to 1.4.0"), f"rollback moves the link back {st} {os.readlink(link)}")
    os.environ["HOME"] = keep_home

# #5715 herdr-core: shown with installed and latest; updated only when no local terminal runs, else ONE alarm
class Hd(Sys):
    def install(self, i, version):
        self.calls.append(("install", version)); self.v = version; return True, ""
hi = [{"name": "herdr-core", "tool": "herdr"}]
import urllib.request
from unittest.mock import patch

# #6007 the release site requires an explicit generic User-Agent.
def open_herdr_release(request, *, timeout):
    check(isinstance(request, urllib.request.Request) and request.get_header("User-agent") == "tool-updater",
          "the release request carries a generic User-Agent")
    return io.BytesIO(b'{"version": "0.1.24"}')

with patch("urllib.request.urlopen", side_effect=open_herdr_release):
    check(T.Sys("posix").latest_of(hi[0]) == "0.1.24", "the release version is readable")

s = Hd(installed="0.1.23", latest="0.1.24", busy=True); st, al, _ = run(s, T0, installs=hi)
check(not s.calls and [a[0] for a in al] == ["HERDR-NOT-UPDATED"], f"running terminals: nothing installed, one alarm {s.calls} {al}")
check("herdr-core: 0.1.23 (latest 0.1.24)" in T.status_text(st), T.status_text(st))
for d in (1, 2, 3, 4, 5): st, al, _ = run(s, T0 + d * DAY, st, installs=hi); check(not al, f"one alarm only, day {d}: {al}")
s.latest = "0.1.25"; st, al, _ = run(s, T0 + 6 * DAY, st, installs=hi); check([a[0] for a in al] == ["HERDR-NOT-UPDATED"], "a newer release alarms once again")
s = Hd(installed="0.1.23", latest="0.1.24"); st, al, _ = run(s, T0, installs=hi)
check(("install", "0.1.24") in s.calls and st["herdr-core"]["result"].startswith("updated") and not al, f"no terminals: updated {s.calls}")

# `hc update` can end well and change nothing, or fail: the real version is shown and one alarm per release, on every daily run
class Stuck(Hd):
    ok = True
    def install(self, i, version):
        self.calls.append(("install", version)); return (True, "") if self.ok else (False, "hc update exit 1")
for ok, why in ((True, "still old"), (False, "hc update exit 1")):
    s = Stuck(installed="0.1.23", latest="0.1.24"); s.ok = ok; st, al = {}, []
    for d in range(6): st, a, _ = run(s, T0 + d * DAY, st, installs=hi); al += a
    r = st["herdr-core"]
    check(r["version"] == "0.1.23" and r["result"].startswith("not updated") and why in r["result"] and "npm" not in r["result"], f"not recorded as updated {r}")
    check([a[0] for a in al] == ["TOOL-UPDATE-FAILED"] and "npm" not in al[0][2], f"one alarm over 6 runs {al}")

# a machine that may be off for days: no idle alarm
alarms = []
T.tick(T0, Sys(installed="1.1.0"), lambda *a: alarms.append(a), lambda m: None, installs=INST, state={"_last_run": T0 - 3 * DAY}, force=True, idle_check=False)
check(not alarms, f"no idle alarm on the PC {alarms}")

# the real herdr calls on fakes: the local live terminals decide; remote (machine) rows do not count; unreadable = busy
class Hc(T.Sys):
    out, rc, ran = "", 0, None
    def _run(self, i, argv, timeout=300):
        self.ran = (self.ran or []) + [argv]; return self.rc, self.out
keep_hc = T.hc_path; T.hc_path = lambda: "/x/hc"
h = Hc("posix"); hrow = hi[0]
import link
keep_cfg = link.load_cfg
link.load_cfg = lambda: {"this_machine": "pc", "machines": {"pc": {}, "server": {"herdr": "srv"}}}
h.out = '{"terminals": [{"state": "exited"}, {"state": "finished"}, {"state": "failed"}, {"state": "dead"}, {"state": "live", "machine": "server"}, {"state": "live", "machine": "srv"}]}'
check(not h.busy(hrow) and h.ran[-1] == ["/x/hc", "ls", "--all", "--json"], f"no local terminal runs {h.ran}")
h.out = '{"terminals": [{"state": "live"}]}'; check(h.busy(hrow), "a live local terminal")
h.out = '{"terminals": [{"state": "live", "machine": "pc"}]}'; check(h.busy(hrow), "a live row naming THIS machine is local")
h.out = '{"terminals": [{"state": "live", "machine": "local"}]}'; check(h.busy(hrow), "a live row with any other machine value is local")
link.load_cfg = keep_cfg
h.out = '{"terminals": [{"name": "x"}]}'; check(h.busy(hrow), "an unknown state counts as running")
h.out = "nonsense"; check(h.busy(hrow) and not h.health(hrow)[0], "unreadable list: busy, unhealthy")
h.out, h.rc = '{"terminals": []}', 1; check(h.busy(hrow), "failed list: busy")
# the setting: once a live test showed that terminals survive `hc update`, running terminals no longer hold it back; anything but true = the hold
keep_load, h.rc, h.out = T.localcfg.load, 0, '{"terminals": [{"state": "live"}]}'
for val, held in ((True, False), (False, True), (None, True), ("yes", True)):
    T.localcfg.load = lambda here=None: {"herdr_update_live": val}
    check(h.busy(hrow) is held, f"herdr_update_live={val!r}: held {held}")
class Live(Hc):
    v = "0.1.23"
    def _run(self, i, argv, timeout=300):
        super()._run(i, argv)
        if argv[1:] == ["update"]: self.v = "0.1.24"; return 0, ""
        return (0, f"hc {self.v}") if argv[1:] == ["--version"] else (0, '{"terminals": [{"state": "live"}]}')
    def download(self, url): return b'{"version": "0.1.24"}'
for val, done in ((True, True), (False, False)):
    T.localcfg.load = lambda here=None: {"herdr_update_live": val}
    l = Live("posix"); st, al, _ = run(l, T0, installs=hi)
    check((["/x/hc", "update"] in l.ran) is done and st["herdr-core"]["version"] == ("0.1.24" if done else "0.1.23"), f"a live terminal, setting {val}: {st}")
    check([a[0] for a in al] == ([] if done else ["HERDR-NOT-UPDATED"]), f"alarm only when held {al}")
T.localcfg.load = keep_load
h.rc, h.out = 0, "hc 0.1.23\n"; check(h.installed(hrow) == "0.1.23" and h.ran[-1] == ["/x/hc", "--version"], f"installed {h.ran}")
urls = []; h.download = lambda u: urls.append(u) or b'{"generation": 7, "version": "0.1.24", "notes": "since 9.9.9"}'
check(h.latest_of(hrow) == "0.1.24" and urls == ["https://releases.herdr.dev/core/latest.json"], f"latest from herdr's own release file {urls}")
h.download = lambda u: b'{"generation": 7}'; check(h.latest_of(hrow) is None, "no version field: unknown latest")
h.download = lambda u: None; check(h.latest_of(hrow) is None, "no answer: unknown latest")
h.download = lambda u: b'{"version": "0.1.24"}'; h.latest_of(hrow); h.ran = []
check(h.install(hrow, "0.1.24") == (True, "") and h.ran == [["/x/hc", "update"]], f"hc update {h.ran}")
h.ran = []; ok, why = h.install(hrow, "0.1.23"); check(not ok and not h.ran and why, "herdr cannot be set back: no command runs")
T.hc_path = lambda: None
check("herdr-core" not in [i["name"] for i in T.load_installs(lx / "no-installs.json", "posix")], "no hc on the machine: not looked for")
T.hc_path = lambda: "/x/hc"
check("herdr-core" in [i["name"] for i in T.load_installs(lx / "no-installs.json", "posix")] and "herdr-core" in [i["name"] for i in T.load_installs(lx / "no-installs.json", "nt")], "herdr-core is in the default list on both")
T.hc_path = keep_hc

# an install that was never checked (a new tool in the list) is checked at the next tick, not a day later; the others wait for their day
both = [*INST, *hi]; s = Hd(installed="0.1.23", latest="0.1.23")
st = {"_last_run": T0 - 60, "owner-claude": {"version": "0.1.23", "checked": 1}}
T.tick(T0, s, lambda *a: None, lambda m: None, installs=both, state=st)
check(st["herdr-core"]["latest"] == "0.1.23" and st["owner-claude"]["checked"] == 1 and st["_last_run"] == T0 - 60, f"only the new one is checked {st}")
class Boom(Hd):
    def installed(self, i): self.calls.append("asked"); raise RuntimeError("x")
s = Boom(); st = {"_last_run": T0 - 60}
for k in range(3): T.tick(T0 + k * 60, s, lambda *a: None, lambda m: None, installs=hi, state=st)
check(s.calls == ["asked"], f"one that breaks is not tried again every minute {s.calls}")

print("PASS")
