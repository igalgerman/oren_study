#!/usr/bin/env python3
"""#4144 keep Claude Code and Codex updated: up to date, update applied, health fails -> rollback + alarm, busy skipped, behind > 3 days,
check idle > 2 days, new models recorded. Run: python3 tools/runner/test_tool_update.py"""
import os, sys, tempfile, time
os.environ["OREN_TEST"] = "1"
os.environ["OREN_HOME"] = tempfile.mkdtemp(prefix="home-test-")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tool_update as T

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
        if not self.install_ok: return False
        self.v = version; return True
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
check(s.calls == [("health", "1.0.0"), ("install", "1.1.0")] and s.v == "1.0.0", f"failed install: no restore attempted {s.calls}")
r = st["owner-claude"]["result"]
check("install" in r and "health check" not in r, f"result says the install failed: {r}")
check(len(al) == 1 and al[0][0] == "TOOL-UPDATE-FAILED" and "install" in al[0][2] and "npm install" not in al[0][2], f"install-failed alarm {al}")

# #4454 the Codex user runs the codex.exe of its settings and has no Node: npm never updates it, the row says so plainly
s = Sys(); cu = [{"name": "codex-user", "tool": "codex", "codex_user": True}]
st, al, _ = run(s, T0, installs=cu)
check(not [c for c in s.calls if c[0] == "install"] and s.v == "1.0.0", f"codex user: npm install never run {s.calls}")
r = st["codex-user"]["result"]
check("cannot be updated" in r and "settings" in r, f"codex user row says plainly it cannot be updated this way: {r}")
check(not [a for a in al if a[0] == "TOOL-UPDATE-FAILED"], f"codex user: no update-failed alarm {al}")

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
real = T.Sys()
check(real.installed({"name": "u", "tool": "codex", "codex_user": True}) == "0.9.1", "codex user version read from text output")
check(seen[0][1] == "C:\\cx\\codex.exe", "the Codex user's own codex.exe is run")
fake.launch = lambda *a, **k: (0, b"codex-cli 0.9.2", b"", False)
check(real.installed({"name": "u", "tool": "codex", "codex_user": True}) == "0.9.2", "bytes output tolerated too")

# busy: a plain program or node running the package; an unrelated list is not busy
check(T.busy_in("node C:/x/node_modules/@anthropic-ai/claude-code/cli.js --resume", "claude"), "npm-installed Claude Code (node) is busy")
check(T.busy_in("claude --print hi", "claude") and T.busy_in("C:\\x\\codex.exe exec", "codex"), "own program is busy")
check(not T.busy_in("bash\nvim notes.txt\nnpm install -g @anthropic-ai/claude-code@2", "codex"), "other tool is not busy")

# unreadable install: alarm after 3 days, once
class U(Sys):
    def installed(self, i): return None
st = {}; s = U()
st, al, _ = run(s, T0, st); check(not al, "no unreadable alarm on day 0")
for d in (1, 2, 3): st, al, _ = run(s, T0 + d * DAY, st)
check(not al, "no alarm up to day 3")
st, al, _ = run(s, T0 + 4 * DAY, st); check([a[0] for a in al] == ["TOOL-UNREADABLE"], f"unreadable alarm {al}")
st, al, _ = run(s, T0 + 5 * DAY, st); check(not al, "unreadable alarm only once")
print("PASS")
