"""#5598: the owner's ordered first-day list (docs/agents/two-machines.md): one command and a good result per step, and every command named there
exists with those flags. A repo script is asked for its own --help; setup.sh is read for its flags.
Run: python3 tools/test_first_day_commands.py"""
import re, shlex, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOC = ROOT / "docs" / "agents" / "two-machines.md"
HEAD = "### The owner's commands, in order"
PROGRAMS = {"ssh", "scp", "python", "python3", "bash", "gh", "chmod", "git", "shutdown", "timedatectl"}      # anything else in backticks is not a command
SSH_FLAGS, SCP_FLAGS = {"-t"}, {"-r"}
ORDER = ["server_users.py root@SERVER:", "python3 server_users.py", "gh auth login", "app.pem", "5605_machines.py", "5514_claude_user.py",
         ".local/bin/claude", "harden.py", "switch.py to server", "switch.py back"]

def section():
    text = DOC.read_text(encoding="utf-8")
    first = text.split("\n## First day", 1)[1].split("\n", 1)[1]
    assert first.lstrip().startswith(HEAD), f"`{HEAD}` is not at the top of the first-day part"
    return re.split(r"\n##+ ", first.lstrip()[len(HEAD):])[0]

def rows(body):
    return [[c.strip() for c in line.strip().strip("|").split("|")] for line in body.splitlines() if re.match(r"\|\s*\d+\s*\|", line)]

def spans(text): return re.findall(r"`([^`]+)`", text)

def script(word):
    """A word of a command -> the repo file it means, or None."""
    if not word.endswith((".py", ".sh")): return None
    if "tools/" in word: path = ROOT / word[word.index("tools/"):]
    else: path = ROOT / "tools" / "setup" / word      # server_users.py, copied to the server's home
    assert path.is_file(), f"no such script: {word}"
    return path

def known(path, args):
    flags = [a for a in args if a.startswith("--")]
    if path.suffix == ".sh":
        have = set(re.findall(r"(?m)^\s*(--[\w-]+)\)", path.read_text(encoding="utf-8")))
    else:
        sub = args[:1] if path.name == "switch.py" else []
        p = subprocess.run([sys.executable, "-B", str(path), *sub, "--help"], capture_output=True, text=True, timeout=60)
        assert p.returncode == 0, f"{path.name} {' '.join(sub)}: no such command"
        have = set(re.findall(r"--[\w-]+", p.stdout))
    assert set(flags) <= have, f"{path.name} has no {sorted(set(flags) - have)}"

def verify(words):
    prog, args = words[0], words[1:]
    if prog == "ssh":
        while args and args[0].startswith("-"): assert args.pop(0) in SSH_FLAGS, f"ssh flag in {words}"
        inner = args[1:]
        if not inner or inner == ["reboot"] or inner == ["exit"]: return
        if len(inner) == 1: inner = shlex.split(inner[0])
        if inner[:1] == ["cd"]: inner = inner[inner.index("&&") + 1:]
        if inner[0].endswith(".local/bin/claude"): return
        assert inner[0] in PROGRAMS, f"unknown command: {inner[0]}"
        verify(inner)
    elif prog == "scp":
        for a in args:
            if a.startswith("-"): assert a in SCP_FLAGS, f"scp flag {a}"
            elif a.endswith((".py", ".sh")) and a.startswith("tools/"): script(a)
    elif prog in ("python", "python3", "bash"):
        while args and args[0] == "-B": args = args[1:]
        known(script(args[0]), args[1:])
    elif prog == "gh":
        assert args[:2] in (["auth", "login"], ["auth", "setup-git"], ["repo", "clone"]) and not [a for a in args if a.startswith("-")], f"gh: {args}"
    elif prog == "timedatectl": assert args == ["set-timezone", "Asia/Jerusalem"], args
    elif prog == "chmod": assert args[0] == "600", args
    elif prog == "git": assert args == ["status"], args
    elif prog == "shutdown": assert args == ["/s", "/t", "0"], args

def command(span):
    words = shlex.split(span, posix=False)
    words = [w[1:-1] if w[:1] == '"' else w for w in words]
    return words if words and words[0] in PROGRAMS else None

def test_each_step_has_one_command_and_a_good_result():
    got = rows(section())
    assert [int(r[0]) for r in got] == list(range(1, len(got) + 1)), "steps are not numbered in order"
    for r in got:
        assert len(r) == 4, f"step {r[0]}: want | # | step | command | good result |"
        assert len(spans(r[2])) == 1 and command(spans(r[2])[0]), f"step {r[0]}: not exactly one command"
        assert r[3], f"step {r[0]}: no good result"

def test_the_steps_are_in_order():
    cmds = [spans(r[2])[0] for r in rows(section())]
    at = [next((i for i, c in enumerate(cmds) if want in c), None) for want in ORDER]
    assert None not in at, f"missing: {[w for w, i in zip(ORDER, at) if i is None]}"
    assert at == sorted(at), f"out of order: {list(zip(ORDER, at))}"

def test_every_named_command_exists_with_its_flags():
    found = [c for c in map(command, spans(section())) if c]
    assert found, "no commands"
    for c in found: verify(c)

def test_a_wrong_flag_or_script_is_caught():
    for bad in ("python tools/move/switch.py to server --force", "ssh factory bash factory/a/tools/setup/setup.sh --dry-run",
                "python tools/move/nothing.py", "python tools/move/switch.py return"):
        try: verify(command(bad))
        except AssertionError: continue
        raise AssertionError(f"not caught: {bad}")

def step(n): return next(r for r in rows(section()) if r[0] == str(n))

def test_the_backup_setup_runs_again_after_the_switch():      # #5629: only then is the role handoff file there
    line = next(l for l in section().splitlines() if l.startswith("- After step 11"))
    assert "tools/setup/server_backup.py" in line, line

def test_hc_must_be_where_the_factory_user_finds_it():      # #5629: the check runs in root's shell
    assert "/usr/local/bin/hc" in step(4)[3], step(4)[3]

def test_after_a_trial_of_the_way_back_the_switch_is_run_again():      # #5629
    assert "run step 11 again" in step(15)[1], step(15)[1]

if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"): fn(); print(f"OK {name}")
