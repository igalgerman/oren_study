"""#5320: tools/setup/setup.sh (a new Linux factory machine) run in a temp folder with fake commands. Linux only.
Run: python3 tools/test_setup_linux.py"""
import json, os, re, shutil, subprocess, sys, tempfile
from pathlib import Path

if not sys.platform.startswith("linux"):
    print("setup.sh test skipped (Linux only)"); sys.exit(0)

TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS / "runner"))
import localcfg, israel_time
ISRAEL = f"+{israel_time.offset_hours():02d}00"

SCRIPT = TOOLS / "setup" / "setup.sh"
CONFIG = localcfg.CONFIG
REPO = localcfg.load_file(CONFIG)["repo"]
BASH = shutil.which("bash")
REAL = ("bash", "sed", "mkdir", "chmod", "cat", "dirname", "id", "grep", "cp", "ln")   # the plain tools; everything else is a fake
PRIVATE = "~/.oren/"[2:]      # the private folder, under the temp home
SECRET = "SECRET-MARKER-do-not-print"

FAKE_GIT = r'''
dir=.; if [ "$1" = -C ]; then dir=$2; shift 2; fi
case "$1 $2" in
  "clone "*) [ -e "$FAKE/clone-fails" ] && exit 128
     mkdir -p "$3/.git" "$3/tools/runner"; : > "$3/tools/runner/recover.py"; : > "$3/tools/runner/beatcheck.py"; cp "$FAKE/config.toml" "$3/tools/runner/"; echo "$2" > "$3/.git/url" ;;
  "remote get-url") cat "$dir/.git/url" 2>/dev/null ;;
  "remote set-url"|"remote add") echo "$4" > "$dir/.git/url" ;;
  "config --local") if [ $# -ge 4 ]; then echo "$4" > "$dir/.git/${3#user.}"; else cat "$dir/.git/${3#user.}" 2>/dev/null; fi ;;
  "config user.name") cat "$dir/.git/name" 2>/dev/null ;;
  *) exit 1 ;;
esac
'''
FAKES = {
    "git": FAKE_GIT,
    "gh": "exit 0", "claude": "exit 0",
    "node": 'cat "$FAKE/node-version" 2>/dev/null || echo v22.3.0',
    "python3": r'''case "$1" in --version) echo "Python 3.12.4" ;;
      -B) case "$3" in *claude_agent_sdk*) [ ! -e "$FAKE/no-sdk" ] || [ -e "$FAKE/sdk-installed" ] ;; *) [ ! -e "$FAKE/no-psutil" ] || [ -e "$FAKE/psutil-installed" ] ;; esac ;;
      -m) case "$3" in --version) [ ! -e "$FAKE/no-pip" ] || [ -e "$FAKE/pip-installed" ] ;; install) : > "$FAKE/sdk-installed" ;; esac ;;
      */claude_user.py|*/israel_time.py) exec "$REAL_PYTHON" "$@" ;;
      */recover.py|*/beatcheck.py) u="$HOME/.config/systemd/user"; mkdir -p "$u"; n=${1##*/}; : > "$u/factory-${n%.py}.timer" ;; esac''',
    "openssl": "exit 0", "hc": "exit 0",
    "date": 'cat "$FAKE/zone"',      # `date +%z` of the machine
}

class Machine:
    """A temp home + a PATH that holds only the plain tools and the fakes; every fake call is logged."""
    def __init__(self, without=()):
        self.top = Path(tempfile.mkdtemp(prefix="su-"))
        self.home, self.bin, self.fake = self.top / "home", self.top / "bin", self.top / "fake"
        for d in (self.home, self.bin, self.fake): d.mkdir()
        shutil.copy(CONFIG, self.fake / "config.toml")
        self.zone(ISRAEL)
        for t in REAL: (self.bin / t).symlink_to(shutil.which(t))
        for name, body in FAKES.items():
            if name not in without: self.add(name, body)
        for name in ("systemctl", "service", "nohup", "crontab", "tmux", "setsid"): self.add(name, "exit 0")
        self.root = self.home / "factory"
        self.logins = [self.home / ".config" / "gh" / "hosts.yml", self.home / ".claude" / ".credentials.json"]
        for f in self.logins: f.parent.mkdir(parents=True); f.write_text(SECRET, encoding="utf-8")
        self.local = self.root / "a" / "tools" / "runner" / "config.local.toml"

    def zone(self, offset):
        (self.fake / "zone").write_text(offset + "\n", encoding="utf-8")

    def add(self, name, body):
        p = self.bin / name
        p.write_text(f'#!{BASH}\necho "{name} $*" >> "$FAKE/calls"\n{body}\n', encoding="utf-8"); p.chmod(0o755)

    def run(self, *args, code=0):
        # Keep setup and the fake machine's offset on the same clock.
        clock_env = {key: os.environ[key] for key in ("LD_PRELOAD", "MOVED_CLOCK_S") if key in os.environ}
        p = subprocess.run([BASH, str(SCRIPT), *args], capture_output=True, text=True, timeout=60, cwd=self.top,
                           env={**clock_env, "PATH": str(self.bin), "HOME": str(self.home), "FAKE": str(self.fake), "LANG": "C.UTF-8", "REAL_PYTHON": sys.executable})
        out = p.stdout + p.stderr
        assert p.returncode == code, f"exit {p.returncode}, wanted {code} ({args}):\n{out}"
        assert SECRET not in out, f"a secret was printed:\n{out}"
        return out

    def claude_user(self):
        """What the owner's command and his first `claude` start leave behind (#5514)."""
        d = self.home / ".claude"; d.mkdir(exist_ok=True)
        (d / "settings.json").write_text(json.dumps({"permissions": {"defaultMode": "acceptEdits", "allow": [f"Bash({SECRET}:*)"]}, "agentPushNotifEnabled": True}), encoding="utf-8")
        (d / "CLAUDE.md").write_text(SECRET, encoding="utf-8")
        (self.home / ".claude.json").write_text(json.dumps({"hasCompletedOnboarding": True, "remoteDialogSeen": True,
            "projects": {str(self.root): {"hasTrustDialogAccepted": True}}}), encoding="utf-8")

    def calls(self):
        f = self.fake / "calls"
        return f.read_text(encoding="utf-8").splitlines() if f.exists() else []

    def snapshot(self):
        return {str(p.relative_to(self.home)): (p.read_bytes() if p.is_file() else None) for p in self.home.rglob("*")}

def states(out):
    return [l.split()[0] for l in out.splitlines() if re.match(r"(OK|FIXED|MISSING) ", l)]

def owner_part(out):
    assert "Only the owner can do:" in out, out
    return out.split("Only the owner can do:")[1]

# #5688: a machine whose local time is not Israel time is MISSING, with the command that sets it
m = Machine(); m.zone("+0000")
out = m.run("--check", code=1)
assert re.search(r"(?m)^MISSING local time is not Israel time.*timedatectl set-timezone Asia/Jerusalem", out), out
m.zone(ISRAEL)
assert re.search(r"(?m)^OK +local time is Israel time", m.run("--check", code=1))

# an unknown flag: exit 2, nothing run
m = Machine()
for bad in (["--nope"], ["--check", "extra"]):
    m.run(*bad, code=2)
assert not m.calls() and not m.root.exists()

# --check on an empty machine changes nothing and says what is missing
before = m.snapshot()
out = m.run("--check", code=1)
assert m.snapshot() == before, m.snapshot()
assert "MISSING" in states(out) and "FIXED" not in states(out), out

# #5661: plain `python` on a clean machine: the dry run names it, a run links it to python3 for this user (no root), and it is kept
link = m.home / ".local" / "bin" / "python"
assert re.search(r"(?m)^MISSING python link.*rerun without --check", out) and not link.is_symlink(), out
first = Machine(); got = first.run(code=1); link = first.home / ".local" / "bin" / "python"
assert re.search(r"(?m)^FIXED +python link", got) and os.readlink(link) == str(first.bin / "python3"), got
assert re.search(r"(?m)^OK +python link", first.run("--check", code=1))
other = Machine(); (other.home / ".local" / "bin").mkdir(parents=True); own = other.home / ".local" / "bin" / "python"; own.write_text("the user's own")
assert re.search(r"(?m)^MISSING python link", other.run(code=1)) and own.read_text() == "the user's own"

# a first run: folders, checkout, settings file; a second run: nothing to do
out = m.run(code=1)      # the key files are the owner's, so they are still MISSING
assert "FIXED" in states(out), out
for d in ("bin", "shots", "reports"): assert (m.root / d).is_dir(), d
assert (m.root / "a" / ".git" / "url").read_text().strip() == f"https://github.com/{REPO}.git"
assert (m.root / "a" / ".git" / "email").read_text().strip() == localcfg.load_file(CONFIG)["git_email"]
assert (m.root / "a" / ".git" / "core.hooksPath").read_text().strip() == ".githooks" and re.search(r"(?m)^FIXED +git hooks", out), out      # #5702
assert os.access(TOOLS.parent / ".githooks" / "pre-push", os.X_OK), "git skips a hook that is not executable"
assert not list((m.home / PRIVATE).iterdir()), "the script created a secret file"
own = owner_part(out)
assert "app.pem" in own and "private_names.txt" in own and "gh auth login" not in own, own

# the settings file replaces every PC path of config.toml with a path of this machine
shutil.copy(CONFIG, m.top / "merged.toml"); shutil.copy(m.local, m.top / "config.local.toml")
cfg = localcfg.load_file(m.top / "merged.toml")
left = {k: v for k, v in cfg.items() if isinstance(v, str) and re.match(r"[A-Za-z]:[/\\]|/c/", v)}
assert not left, f"PC paths left on the new machine: {left}"
assert cfg["main_checkout"] == str(m.root / "a") and cfg["extra_path"] == str(m.root / "bin") and cfg["hc"] == str(m.bin / "hc"), cfg

for f in ("app.pem", "private_names.txt"): (m.home / PRIVATE / f).write_text(SECRET, encoding="utf-8")
m.claude_user()
before = m.snapshot()
out = m.run()
assert set(states(out)) == {"OK"} and "nothing to do" in out, out
assert m.snapshot() == before and owner_part(out).strip() == "nothing", out
out = m.run("--check")
assert set(states(out)) == {"OK"} and re.search(r"(?m)^OK +git hooks", out), out
# #5702: hooks off again: the dry run says so and changes nothing, a run fixes it
hp = m.root / "a" / ".git" / "core.hooksPath"; hp.unlink()
before = m.snapshot()
assert re.search(r"(?m)^MISSING git hooks", m.run("--check", code=1)) and m.snapshot() == before
assert re.search(r"(?m)^FIXED +git hooks", m.run()) and hp.read_text().strip() == ".githooks"

# the owner's own edits of the settings file are kept; a missing path key is reported, not overwritten
m.local.write_text('worktree_prefix = "/srv/mine/wt-"\n', encoding="utf-8")
out = m.run(code=1)
assert m.local.read_text(encoding="utf-8") == 'worktree_prefix = "/srv/mine/wt-"\n' and "main_checkout" in out, out

# an old origin is fixed and its URL (it may hold a token) is never printed
(m.root / "a" / ".git" / "url").write_text(f"https://x:{SECRET}@github.com/old/name.git\n", encoding="utf-8")
m.local.unlink()
m.run()
assert (m.root / "a" / ".git" / "url").read_text().strip() == f"https://github.com/{REPO}.git"

# logged out: the script never logs in, it lists the logins for the owner
for f in m.logins: f.unlink()
own = owner_part(m.run(code=1))
assert "gh auth login" in own and "claude" in own, own
assert not [c for c in m.calls() if c.startswith(("gh ", "claude "))], m.calls()      # run, they write into the home folder

# no factory process, no service
assert not [c for c in m.calls() if c.split()[0] in ("systemctl", "service", "nohup", "crontab", "tmux", "setsid") or (c.startswith("python3 ") and ".py" in c and "claude_user.py" not in c and "israel_time.py" not in c and not c.endswith("--install --write-only"))], m.calls()
assert not [c for c in m.calls() if c.startswith("hc ")], m.calls()

# a failed clone: MISSING, and no settings file in an empty folder
m = Machine(); (m.fake / "clone-fails").touch()
out = m.run(code=1)
assert re.search(r"MISSING .*clone", out) and not (m.root / "a").exists(), out

# missing programs: reported, installed only with --install, never with --check
m = Machine(without=("gh", "openssl", "claude"))
(m.fake / "node-version").write_text("v18.19.0\n"); (m.fake / "no-psutil").touch(); (m.fake / "no-sdk").touch(); (m.fake / "no-pip").touch()
m.add("sudo", '[ "$1" = -n ] && shift; "$@"')
m.add("apt-get", r'''for a in "$@"; do case "$a" in
  gh|openssl) cp "$FAKE/../bin/hc" "$FAKE/../bin/$a" ;;
  python3-psutil) : > "$FAKE/psutil-installed" ;;
  python3-pip) : > "$FAKE/pip-installed" ;;
esac; done''')
m.add("npm", 'cp "$FAKE/../bin/hc" "$FAKE/../bin/claude"')
out = m.run(code=1)
for name in ("gh", "openssl", "claude", "node", "psutil", "claude-agent-sdk"): assert re.search(rf"MISSING .*{name}", out), (name, out)
m.run("--check", "--install", code=1)
assert not [c for c in m.calls() if c.startswith(("apt-get", "npm", "sudo")) or "pip install" in c], m.calls()
out = m.run("--install", code=1)
for name in ("gh", "openssl", "claude", "psutil", "claude-agent-sdk"): assert re.search(rf"FIXED .*{name}", out), (name, out)
assert re.search(r"MISSING .*node", out), out      # the distribution's node is too old: not installed by apt

# #5511: the provider rows with no launcher are named with their program; they never fail the setup, and are never installed or run
CFG = localcfg.load_file(CONFIG)
idle = [n for n in ("agy", "opencode") if not CFG["providers"][n]["enabled"]]
assert idle == ["agy", "opencode"], "a provider that is switched off today stays switched off"
m = Machine()
out = m.run(code=1)
assert re.search(r"(?m)^SKIP +provider opencode: .*no launcher.*program opencode not found", out), out
assert re.search(r"(?m)^SKIP +provider agy: not set up .*6183_agy_server.py", out), out
for n in idle: m.add(n, "exit 0")
out = m.run(code=1)
assert re.search(r"(?m)^SKIP +provider opencode: .*program opencode found", out), out
assert not [c for c in m.calls() if c.split()[0] in idle], m.calls()

# #6183: once agy is set up, the check of its launcher (version + `agy login --status`, as its own user) is the setup line; also in a dry run
(m.home / PRIVATE).mkdir(exist_ok=True); (m.home / PRIVATE / "agy.json").write_text(json.dumps({"user": "agy", "agy": "/opt/agy/1.9.0/agy"}), encoding="utf-8")
for args in ((), ("--check",)):
    for rc, said, want in ((0, "PASS agy 1.9.0: signed in", r"^OK +provider agy: PASS agy 1\.9\.0: signed in"), (1, "FAIL agy 1.9.0: login: signed out", r"^MISSING provider agy: FAIL.*signed out.*6183_agy_server"),
                           (3, "agy: busy", r"^SKIP +provider agy: an agy run is going")):
        m.add("python3", FAKES["python3"].replace("-B) case", f'-B) case "$2 $3" in */agy_launch.py" check") echo "{said}"; exit {rc} ;; esac; case', 1))
        out = m.run(*args, code=1); assert re.search("(?m)" + want, out), (args, rc, out)

# #5489: what else lived only on the PC
m = Machine(); before = m.snapshot()
out = m.run("--check", code=1)
assert m.snapshot() == before
out = m.run(code=1)
cfg = localcfg.load_file(CONFIG)
for key in ("game_repo", "data_repo"):      # the other checkouts, each with the git identity
    d = m.root / cfg[key].split("/")[-1]
    assert (d / ".git" / "url").read_text().strip() == f"https://github.com/{cfg[key]}.git", key
    assert (d / ".git" / "email").read_text().strip() == cfg["git_email"], key
assert (m.root / "a" / ".git" / "name").read_text().strip() == REPO.split("/")[0]
# the owner override keys: listed, and none of them set
local = m.local.read_text(encoding="utf-8")
for key in ("governor_week_stop", "max_core", "auto_week_reserve", "fast_local", "this_machine", "[machines.server]", "[slack.channels]"):
    assert re.search(rf"(?m)^# {re.escape(key)}", local), key
    assert not re.search(rf"(?m)^{re.escape(key)}", local), key
# the Claude settings template: the repo's plugins and nothing else; the owner's own file is never touched
settings = m.home / ".claude" / "settings.json"
assert json.loads(settings.read_text()) == {"enabledPlugins": json.loads((TOOLS.parent / ".claude" / "settings.json").read_text(encoding="utf-8"))["enabledPlugins"]}
settings.write_text("{}"); m.run(code=1); assert settings.read_text() == "{}"
# autostart: both unit files, written only
units = m.home / ".config" / "systemd" / "user"
assert (units / "factory-recover.timer").exists() and (units / "factory-beatcheck.timer").exists()
assert all(c.endswith("--install --write-only") for c in m.calls() if c.startswith("python3 ") and ".py" in c and "claude_user.py" not in c and "israel_time.py" not in c)

# every private file a tool needs: the missing ones are named, no value is printed; the PC-only ones are not asked for
NEEDS = ("console.json", "slack/bot_token", "slack/app_token", "slack/owner_id", "slack/dot_id", "slack/dot_channel",
         "slack/dot_from_channel", "slack/owner_channel", "backup.toml", "backup.pub", "drive_token.json", "anthropic_key", "cf_read.token",
         "vapid_backup.json", "projects.local.toml", "private_projects.txt", "slack/roy_id", "slack/bot_id", "codex.json")
out = m.run(code=1)
for name in (*NEEDS, "CLOUDFLARE_API_TOKEN"): assert name in out, name
assert "diag.key" not in out and "playlog" not in out
for name in ("projects.local.toml", "private_projects.txt"): assert re.search(rf"(?m)^  optional {re.escape(name)}: .*comes with the move", out), out      # #5260: switch.py copies them
for f in ("app.pem", "private_names.txt", *NEEDS):
    p = m.home / PRIVATE / f; p.parent.mkdir(parents=True, exist_ok=True); p.write_text(SECRET, encoding="utf-8")
(m.root / "a" / ".env").write_text(f"CLOUDFLARE_API_TOKEN={SECRET}\n", encoding="utf-8")
m.claude_user()
out = m.run()
for name in (*NEEDS, "CLOUDFLARE_API_TOKEN"): assert name not in out, name
assert "nothing to do" in out, out
(m.home / PRIVATE / "console.json").write_text(""); (m.root / "a" / ".env").write_text("CLOUDFLARE_API_TOKEN=\n")
out = m.run()      # an empty file or value counts as missing, and is not a reason to fail
assert "console.json" in out and "CLOUDFLARE_API_TOKEN" in out, out
# #5515: Claude Code goes into the user's own ~/.local (no root), so the factory user can update it; a later run finds it there
m = Machine(without=("claude",))
m.add("npm", r'''[ "$1 $2 $3 $4" = "install -g --prefix $HOME/.local" ] || exit 243
mkdir -p "$HOME/.local/bin"; printf '#!/bin/sh\\n' > "$HOME/.local/bin/claude"; chmod +x "$HOME/.local/bin/claude"''')
m.add("sudo", "exit 1")
out = m.run("--install", code=1)
assert "FIXED   claude (npm)" in out and not [c for c in m.calls() if c.startswith("sudo ") and "claude" in c], (out, m.calls())
assert "OK      claude" in m.run("--check", code=1)

# #5260: a fresh machine has no package lists: they are read once, before the first install; an install that fails says why
m = Machine(without=("openssl",)); m.add("sudo", '[ "$1" = -n ] && shift; exec "$@"')
(m.fake / "no-psutil").touch()
m.add("apt-get", r'''[ "$1" = update ] && { : > "$FAKE/lists"; exit 0; }
[ -e "$FAKE/lists" ] || { echo "E: Unable to locate package $3" >&2; exit 100; }
[ "$3" = openssl ] && { echo "E: openssl is held back" >&2; exit 100; }
: > "$FAKE/psutil-installed"''')
out = m.run("--install", code=1)
assert "FIXED   python psutil (apt python3-psutil)" in out and "E: openssl is held back" in out and re.search(r"(?m)^MISSING openssl", out), out
assert [c for c in m.calls() if c.startswith("apt-get")].count("apt-get update") == 1, m.calls()

# #5661: the owner's guide names the checkout this setup makes, not the old Windows folder
howto = (TOOLS.parent / "HOWTO.md").read_text(encoding="utf-8").splitlines()[2]
assert "~/factory/a" in howto and "C:" not in howto, howto
print("setup.sh OK")

# #5514: the role sessions need the permission mode and rules, the phone push, the user instructions and no first-start dialog; each is MISSING until present, no private text printed
NAMES = ("permission mode", "permission rules", "phone push", "user instructions", "login and theme dialog", "folder trust dialog", "remote control dialog")
m = Machine(); m.run(code=1); before = m.snapshot()
out = m.run("--check", code=1)
assert m.snapshot() == before
for n in NAMES: assert re.search(rf"(?m)^MISSING {n}", out), (n, out)
assert "5514_claude_user.py" in out and "answer Yes" in out, out
m.claude_user()
out = m.run("--check", code=1)      # only the owner's key files are left
for n in NAMES: assert re.search(rf"(?m)^OK +{n}", out), (n, out)
# a permission mode that asks once at the first start is named until it was accepted
s = m.home / ".claude" / "settings.json"; d = json.loads(s.read_text()); d["permissions"]["defaultMode"] = "bypassPermissions"; s.write_text(json.dumps(d))
assert re.search(r"(?m)^MISSING permission mode dialog", m.run("--check", code=1))
d["skipDangerousModePermissionPrompt"] = True; s.write_text(json.dumps(d)); assert re.search(r"(?m)^OK +permission mode dialog", m.run("--check", code=1))
# trust of the checkout only: the inspector starts one folder higher, so that is still a dialog
(m.home / ".claude.json").write_text(json.dumps({"projects": {str(m.root / "a"): {"hasTrustDialogAccepted": True}}}))
assert re.search(r"(?m)^MISSING folder trust dialog", m.run("--check", code=1))

# #5514: the move dry run (switch.py) names each of them too: it reads the lines of this check
m = Machine(); m.run(code=1); out = m.run("--check", code=1)
sys.path.insert(0, str(TOOLS / "move"))
import switch, types
sys.modules["alive"] = types.SimpleNamespace(report=lambda runs: {"tools": {}})
io = object.__new__(switch.Machine); io.runs, io.R = m.top, types.SimpleNamespace(run=lambda argv, timeout=0: (1, out))
io.terminals = lambda: []
named = io.missing()
for n in NAMES: assert [x for x in named if x.startswith(f"MISSING {n}")], (n, named)
assert not [x for x in named if SECRET in x]
print("#5514 ok")
