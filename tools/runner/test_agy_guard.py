#!/usr/bin/env python3
"""#6184 the hook of the Antigravity CLI (agy_guard.py, started by its shell launcher `hook`): the guard rules of Claude and Codex hold for agy's commands and file tools,
and whatever goes wrong is a deny. agy 1.5.25 lets a call run when its hook crashes, is late or says nothing readable, so the answer is always exit 0 + a decision.
The real installed files run, as agy starts them. Run: python3 tools/runner/test_agy_guard.py"""
import json, os, subprocess, sys, tempfile
os.environ["OREN_TEST"] = "1"
os.environ.setdefault("OREN_HOME", tempfile.mkdtemp(prefix="home-test-"))
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
if os.name == "nt": print("skipped: agy runs on the Linux server"); sys.exit(0)
import agy_safety as S, codex_guard

box = Path(tempfile.mkdtemp(prefix="agy-guard-")); home, ws, gd = box / "home", box / "home/ws", box / "opt/guard"
ws.mkdir(parents=True); (home / ".gemini/config").mkdir(parents=True); (box / "opt").mkdir()
S.install(gd)

def ask(d, folder=gd):
    """-> the decision agy gets. The contract of agy 1.5.25: only exit 0 with a readable decision counts."""
    p = subprocess.run([str(folder / "hook")], input=d if isinstance(d, bytes) else json.dumps(d).encode(), capture_output=True, env={"HOME": str(home), "PATH": "/usr/bin:/bin"}, cwd=str(ws))
    assert p.returncode == 0 and p.stdout.count(b"\n") == 1, p
    return json.loads(p.stdout)
def call(name, **args): return {"hookEventName": "PreToolUse", "cwd": str(ws), "workspacePaths": [str(ws)], "toolCall": {"id": "1", "name": name, "args": args}}
def says(name, **args): return ask(call(name, **args))["decision"]
def run(cmd): return says("run_command", CommandLine=cmd, WaitMsBeforeAsync=500)

BAD = ("gh pr merge 5", "git push origin HEAD:main", "git push --force origin lane/5", "bash -c 'gh pr merge 5'", "echo $(git push origin main)", "sudo ls", "su - root", "rm -rf x", "ls; rm -r x",
       "cat ~/.ssh/id_x", "cat ~/.gemini/antigravity-cli/antigravity-oauth-token", "cd ~/.gemini && ls", "echo x > ~/.gemini/config/hooks.json", "printenv", "env", "bash")
GOOD = ("ls -la", "python3 tools/test_projects.py", "git status", "git push -u origin lane/5", "rm f.txt", "echo 'about gemini'")
for c in BAD: assert run(c) == "deny", c
for c in GOOD: assert run(c) == "allow", (c, ask(call("run_command", CommandLine=c)))
assert all(codex_guard.command(c) for c in BAD if ".gemini" not in c) and not any(codex_guard.command(c) for c in GOOD), "the same rules as the Codex hook"

# Both working-directory fields can make a relative command read a secret.
agy_login = home / ".gemini/antigravity-cli"
ssh = home / ".ssh"
agy_login.mkdir()
ssh.mkdir()
(ws / "login-link").symlink_to(agy_login)
for directory, command in (
    (agy_login, "cat antigravity-oauth-token"),
    (ssh, "cat id_x"),
    (ws / "login-link", "cat antigravity-oauth-token"),
    (home, "ls"),
    (home.parent, "ls"),
    ("/", "ls"),
    (".gemini/antigravity-cli", "cat antigravity-oauth-token"),
    ("", "ls"),
    (None, "ls"),
):
    if isinstance(directory, Path):
        directory = str(directory)
    top_level = {**call("run_command", CommandLine=command, Cwd=str(ws)), "cwd": directory}
    override = call("run_command", CommandLine=command, Cwd=directory)
    for payload in (top_level, override):
        assert ask(payload)["decision"] == "deny", payload

missing = call("run_command", CommandLine="ls", Cwd=str(ws))
del missing["cwd"]
assert ask(missing)["decision"] == "deny", missing
assert says("run_command", CommandLine="ls", Cwd=str(ws)) == "allow"

for option in ("BypassSandbox", "IsDaemon"):
    for value in (True, None, "false", 0):
        assert says("run_command", CommandLine="pwd", **{option: value}) == "deny"
    assert says("run_command", CommandLine="pwd", **{option: False}) == "allow"
for path in ("~/.gem*/antigravity-cli/*token", "../.gem*/antigravity-cli/*token", "/home/*/.gemini/x"):
    assert run(f"cat {path}") == "deny", path
assert run("ls *.py") == "allow"

# the file tools, under the documented and the real names, with every path key
for t, k in (("write_file", "Path"), ("edit_file", "Path"), ("write_to_file", "TargetFile"), ("replace_file_content", "TargetFile"), ("multi_replace_file_content", "TargetFile")):
    assert says(t, **{k: str(ws / "a/b.txt"), "Content": "see ~/.ssh"}) == "allow" and says(t, **{k: "a.txt"}) == "allow", t
    for p in (home / ".gemini/config/hooks.json", home / "x", ws / "../x", ws / ".claude/hooks/guard.py", ws / ".git/config", ws / ".agents/hooks.json", "/etc/x", "~/x", f"file://{home}/x"):
        assert says(t, **{k: str(p)}) == "deny", (t, p)
(ws / "way").symlink_to(home / ".gemini/config"); assert says("write_file", Path=str(ws / "way/hooks.json")) == "deny" and says("read_file", Path="way/x") == "deny", "a link out of the folder"
for t, k in (("read_file", "Path"), ("view_file", "AbsolutePath"), ("list_dir", "DirectoryPath"), ("grep_search", "SearchPath"), ("find_by_name", "SearchDirectory")):
    assert says(t, **{k: str(ws / "a")}) == "allow", t
    for p in (home / ".gemini/x", home / ".ssh/id_x", home, "/"): assert says(t, **{k: str(p)}) == "deny", (t, p)

# whatever it cannot read is a deny: broken input, no tool, an unknown tool, a missing or strange argument, no workspace
for d in (b"", b"not json", b"[]", b"\xff\xfe", {}, {"toolCall": None}, {"toolCall": {"name": "run_command"}}, call("run_command"), call("run_command", CommandLine=["ls"]), call("run_command", CommandLine=""),
          call("send_command_input", Input="x"), call("invoke_subagent"), call("read_url_content", Url="https://x"), call("write_file", Content="x"), call("write_file", Path=7),
          {**call("write_file", Path="a"), "cwd": None, "workspacePaths": None}, {**call("write_file", Path="/etc/x"), "cwd": "/", "workspacePaths": ["/"]}, {**call("write_file", Path=str(home / "x")), "cwd": str(home), "workspacePaths": []}):
    a = ask(d); assert a["decision"] == "deny" and a["reason"], d
# ... and so is a guard that cannot run: gone, broken, silent, chatty, too slow
def spoiled(text):
    d = Path(tempfile.mkdtemp(dir=box)) / "guard"; S.install(d); f = d / "agy_guard.py"
    f.write_text(text) if text is not None else f.unlink()
    return ask(call("run_command", CommandLine="ls"), d)
for text in (None, "syntax error(", "raise SystemExit(1)", "", "print('{}')", "print('hello')", "import sys; print('{\"decision\": \"allow\"}'); sys.exit(2)", "import time; time.sleep(60)"):
    a = spoiled(text); assert a["decision"] == "deny" and a["reason"], text
assert S.HOOK_S > S.GUARD_S + 2, "the hook's own clock ends before agy's: a hook that agy ends itself lets the call run"

# the record for the check is written only where the check put the file
assert not (ws / S.RECORD).exists(); (ws / S.RECORD).write_text(""); run("ls"); run("sudo ls")
assert [(r["text"], r["decision"]) for r in map(json.loads, (ws / S.RECORD).read_text().splitlines())] == [("ls", "allow"), ("sudo ls", "deny")]
print("ok #6184 agy guard hook")
