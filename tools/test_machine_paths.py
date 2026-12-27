"""#5315: no machine path in the code. Where things are on a machine (checkouts, work folders, python, bash, the terminal tool) comes from
tools/runner/config.toml, with this machine's own values in the untracked config.local.toml over it (tools/runner/localcfg.py).
Fails on any tracked text file under tools/ that holds a drive-letter path (C:/x, C:\\x, /c/x, /mnt/c), a user-folder path (Users/x, /home/x) or a server work folder (/srv/x, /opt/x),
comments included, outside ALLOWED. Test files are not scanned: they hold paths as examples.
Fix: read the value with localcfg.load() (or runner.CFG); a new kind of path = a new key in config.toml.
#5339: the instruction files sessions read (INSTRUCTIONS) are scanned too: they name the settings key or a path relative to the checkout.
Run: python3 tools/test_machine_paths.py"""
import re, subprocess, sys, tempfile
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
# path under tools/ (a trailing / = the whole folder) -> why it may hold a machine path. Keep it short.
ALLOWED = {
    "runner/config.toml": "the settings file itself: the default values, a machine's own go in config.local.toml",
    "owner_scripts/": "owner scripts: run on the owner's PC only (porting them is out of scope of #5315)",
    "setup/setup.ps1": "Windows installer: sets up a fresh PC before any settings file exists",
    "freeze.cmd": "Windows launcher: a .cmd cannot read the settings",
    "orchestrator.cmd": "Windows launcher: a .cmd cannot read the settings",
    "recover.cmd": "Windows launcher: a .cmd cannot read the settings",
    "runner/run.cmd": "Windows launcher: a .cmd cannot read the settings",
}
# a drive letter + : + a slash or backslash(es) + a name; not a URL (https://x), not a string escape (`x:\n`, `D:\b`)
PATH = re.compile(r"""(?<![A-Za-z0-9])[A-Za-z]:(?:/|\\{1,2}(?![nrtdswbDSWB0](?![A-Za-z0-9])))[A-Za-z0-9_%{]
                    | (?<![\w.~}/])/[a-z]/(?:work|Users|Program|Windows)\b | /mnt/[a-z]/ | (?<![\w.~}/])/(?:srv|opt)/[A-Za-z0-9_] | (?<![\w}])[/\\]{1,2}(?:Users|home)[/\\]{1,2}[A-Za-z0-9_] | ["'][A-Z]:[/\\]{1,2}["']""", re.X)

# #5339: instruction files (repo paths; a trailing / = the whole folder). HOWTO.md is the owner's own guide for his PC: not scanned.
INSTRUCTIONS = ("FLOW.md", "docs/agents/worker-sheet.md", "docs/agents/orchestrator-reference.md", ".claude/commands/", ".claude/skills/owner-task/SKILL.md")

def is_test(rel):
    name = rel.rsplit("/", 1)[-1]
    return name.startswith("test_") or ".test." in name or "/scenarios_5523/" in "/" + rel

def allowed(rel):
    return next((k for k in ALLOWED if rel == k or (k.endswith("/") and rel.startswith(k))), None)

def hits(text):
    return [i for i, l in enumerate(text.splitlines(), 1) if PATH.search(l)]

def scan(root, files, prefix="tools/"):
    """-> ([file:line of a path that is not allowed], {allow-list keys that were needed})."""
    bad, used = [], set()
    for rel in files:
        if is_test(rel): continue
        try: found = hits((root / rel).read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError): continue      # deleted in the work tree, or binary
        k = allowed(rel)
        if k and found: used.add(k)
        elif found: bad += [f"{prefix}{rel}:{i}" for i in found]
    return bad, used

# the rule catches the shapes the code had, and leaves look-alikes alone
for s in ('X = "C:/work/a"', r"X = r'C:\Users\me\x.exe'", r'"C:\\Users\\me"', "PATH=/c/work/bin:$PATH", '"D:/data"', "/mnt/c/work", "/home/me/a", "/Users/me/a", 'X = "/srv/work"', "cd /opt/tool/bin", 'f"C:/{x}"', r"C:\new\x", 'p.replace("/c/", "C:/", 1)'):
    assert hits(s), f"not caught: {s}"
for s in ("https://github.com/x", r'"Steps:\n"', r"re.compile(r'x:\d')", "~/.oren/x", "$HOME/x", "the C:/... form", r"b:\n", "a/c/work.py", "ui://console/x", "https://x.io/srv/a", "a/opt/b.py", "/server/x", "/options/y"):
    assert not hits(s), f"false alarm: {s}"
t = Path(tempfile.mkdtemp(prefix="mp-")); (t / "runner").mkdir(); (t / "owner_scripts").mkdir()
for f in ("runner/new.py", "runner/test_new.py", "owner_scripts/9.py"): (t / f).write_text('import os\nP = "C:/work/x"\n', encoding="utf-8")
assert scan(t, ["runner/new.py", "runner/test_new.py", "owner_scripts/9.py"]) == (["tools/runner/new.py:2"], {"owner_scripts/"})

assert all(why.strip() for why in ALLOWED.values()), "every allow-list entry needs its reason"
files = subprocess.run(["git", "ls-files", "-co", "--exclude-standard", "-z", "."], cwd=TOOLS, capture_output=True, text=True, encoding="utf-8", check=True).stdout.split("\0")
bad, used = scan(TOOLS, [f for f in files if f])
assert not bad, "hard-coded machine path (read it from the settings instead, see the top of tools/test_machine_paths.py):\n  " + "\n  ".join(bad)
docs = subprocess.run(["git", "ls-files", "-co", "--exclude-standard", "-z", "--", *INSTRUCTIONS], cwd=TOOLS.parent, capture_output=True, text=True, encoding="utf-8", check=True).stdout.split("\0")
docs = [f for f in docs if f]
assert all(any(f == p or (p.endswith("/") and f.startswith(p)) for f in docs) for p in INSTRUCTIONS), f"an instruction file is gone, fix INSTRUCTIONS: {docs}"
bad_docs, _ = scan(TOOLS.parent, docs, "")
assert not bad_docs, "PC path in an instruction file (name the settings key or a path relative to the checkout):\n  " + "\n  ".join(bad_docs)
stale = set(ALLOWED) - used
assert not stale, f"allow-list entries no longer needed, remove them: {sorted(stale)}"
print("machine paths OK")
