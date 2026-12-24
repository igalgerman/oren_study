"""#5514: the owner's one command tools/owner_scripts/5514_claude_user.py: the old machine's permission mode and rules, phone push and user instructions
are applied on the other machine (backup, --check, --undo); no private text is printed; an agent session is refused. Fake link, temp folders.
Run: python3 tools/test_claude_user.py"""
import json, os, subprocess, sys, tempfile
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
SCRIPT = TOOLS / "owner_scripts" / "5514_claude_user.py"
T = Path(tempfile.mkdtemp(prefix="cu-"))
SECRET = "PRIVATE-RULE-TEXT"
old, new, home = T / "old", T / "new", T / "home"
for d in (old, new, home): d.mkdir()
(old / "settings.json").write_text(json.dumps({"permissions": {"defaultMode": "acceptEdits", "allow": [f"Bash({SECRET}:*)"], "deny": [], "additionalDirectories": ["C:/x"]},
                                               "agentPushNotifEnabled": True, "env": {"TOKEN": SECRET}}), encoding="utf-8")
(old / "CLAUDE.md").write_text(SECRET + "\n", encoding="utf-8")
BEFORE = json.dumps({"enabledPlugins": {"a": True}})
(new / "settings.json").write_text(BEFORE, encoding="utf-8")

# the link: the settings' `switch` command, here a local python that stands for ssh to the other machine
link = T / "link.py"
link.write_text(f"""import os, subprocess, sys
env = dict(os.environ, CLAUDE_CONFIG_DIR={str(new)!r}, OREN_HOME={str(home / "private")!r})
sys.exit(subprocess.run([sys.executable, *sys.argv[1:]], env=env).returncode)
""", encoding="utf-8")
cfg = T / "cfg.json"
cfg.write_text(json.dumps({"this_machine": "pc", "machines": {"pc": {}, "server": {"switch": [sys.executable, str(link), str(TOOLS / "move" / "switch.py"), "serve"]}}}), encoding="utf-8")

def run(*args, code=0, **env):
    base = {k: v for k, v in os.environ.items() if k not in ("CLAUDECODE", "OREN_ROLE")}
    p = subprocess.run([sys.executable, str(SCRIPT), "--config", str(cfg), *args], capture_output=True, text=True, timeout=60, env={**base, "CLAUDE_CONFIG_DIR": str(old), **env})
    out = p.stdout + p.stderr
    assert p.returncode == code, f"exit {p.returncode}, wanted {code} ({args}):\n{out}"
    assert SECRET not in out, out
    return out

def state(): return {p.name: p.read_text(encoding="utf-8") for p in new.iterdir()}

assert "would back up" in run("--check") and state() == {"settings.json": BEFORE} and not (home / "private").exists()
run("--nope", code=2)
for var in ("CLAUDECODE", "OREN_ROLE"):      # agents do not write settings
    assert "Nothing changed" in run(code=1, **{var: "1"}) and state() == {"settings.json": BEFORE}
out = run()
assert "Backup:" in out and "--undo" in out, out
got = json.loads(state()["settings.json"])
assert got == {"enabledPlugins": {"a": True}, "agentPushNotifEnabled": True, "permissions": {"defaultMode": "acceptEdits", "allow": [f"Bash({SECRET}:*)"], "deny": []}}, got
assert state()["CLAUDE.md"] == SECRET + "\n"
assert "Already done" in run() and "Already done" in run("--check")
assert "would put back" in run("--undo", "--check") and "CLAUDE.md" in state()
run("--undo")
assert state() == {"settings.json": BEFORE}, state()
assert "No backup" in run("--undo", code=1)
# something unexpected: nothing changes
(new / "settings.json").write_text("{not json", encoding="utf-8")
assert "Nothing changed" in run(code=1) and state() == {"settings.json": "{not json"}
(old / "CLAUDE.md").unlink()
assert "user instructions" in run(code=1) and state() == {"settings.json": "{not json"}
cfg.write_text(json.dumps({"this_machine": "pc"}), encoding="utf-8")
(old / "CLAUDE.md").write_text("x")
assert "Nothing changed" in run(code=1)
print("ok")
