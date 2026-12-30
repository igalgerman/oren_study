"""#3972 owner script: the CLAUDE.md wording "agents run owner scripts, the owner gets one command" (repo: branch + PR; user file: in place).
Temp repo with a local bare origin and a temp home; no network, no GitHub. Run: python3 tools/test_owner_script_3972.py"""
import contextlib, importlib.util, io, json, subprocess, sys, tempfile
from pathlib import Path
HERE = Path(__file__).resolve().parent
SCRIPT = HERE / "owner_scripts" / "3972_owner_scripts_rule.py"
sp = importlib.util.spec_from_file_location("o3972", SCRIPT); O = importlib.util.module_from_spec(sp); sp.loader.exec_module(O)

def sh(cwd, *c): return subprocess.run(c, cwd=cwd, check=True, capture_output=True, text=True, encoding="utf-8").stdout

# the sentences the script looks for are the ones in the real CLAUDE.md of this repo (or the rule is already applied)
real = (HERE.parent / "CLAUDE.md").read_text(encoding="utf-8")
assert O.MARK in real or all(real.count(old) == 1 for old, _ in O.REPO), "the expected CLAUDE.md sentences moved: update the owner script"

def world(repo_text, user_text):
    T = Path(tempfile.mkdtemp(prefix="t3972-")); bare, work, home = T / "bare.git", T / "work", T / "home"
    sh(T, "git", "init", "-q", "--bare", "-b", "main", str(bare)); sh(T, "git", "clone", "-q", str(bare), str(work))
    sh(work, "git", "config", "user.email", "t@example.org"); sh(work, "git", "config", "user.name", "t")
    (work / "CLAUDE.md").write_text(repo_text, encoding="utf-8", newline="\n")
    sh(work, "git", "add", "."); sh(work, "git", "commit", "-qm", "i"); sh(work, "git", "push", "-q", "origin", "HEAD:main"); sh(work, "git", "fetch", "-q", "origin")
    (home / ".claude").mkdir(parents=True); (home / ".claude" / "CLAUDE.md").write_bytes(user_text.encode())
    return T, work, home

def go(**k):
    b = io.StringIO()
    with contextlib.redirect_stdout(b): rc = O.main(**k)
    return rc, b.getvalue()

REPO_TEXT = "# rules\n- " + " middle. ".join(old for old, _ in O.REPO) + "\n"
USER_TEXT = "mine\r\n- ready script. " + O.USER_OLD + "\r\nend\r\n"
branches = lambda w: sh(w, "git", "branch", "--list", "owner/*")

# (#5260) a git warning never ends up in the text of a file read with `git show`; a failure still says why
assert O.git(HERE, "-c", "alias.w=!echo text; echo warning >&2", "w") == (0, "text\n")
rc, out = O.git(HERE, "no-such-command"); assert rc != 0 and "no-such-command" in out, (rc, out)

# --check: nothing changes
T, work, home = world(REPO_TEXT, USER_TEXT); uf = home / ".claude" / "CLAUDE.md"
rc, out = go(root=work, home=home, check=True)
assert rc == 0 and "would" in out and uf.read_bytes() == USER_TEXT.encode() and not branches(work) and not list(uf.parent.glob("*.bak-3972")), out
# the real run: a branch + PR for the repo file (working copy untouched), the user file changed in place with a backup, line endings kept
prs = []; rc, out = go(root=work, home=home, tmp=T / "o", open_pr=lambda r: prs.append(1) or 0)
assert rc == 0 and prs and "Undo" in out, out
new = sh(work, "git", "show", "origin/owner/3972-claude-md:CLAUDE.md")
assert "#3972" in new and all(old not in new for old, _ in O.REPO) and "--cmd <id>" in new, new
assert (work / "CLAUDE.md").read_text(encoding="utf-8") == REPO_TEXT
assert uf.read_bytes() == USER_TEXT.replace(O.USER_OLD, O.USER_NEW).encode() and (uf.parent / "CLAUDE.md.bak-3972").read_bytes() == USER_TEXT.encode()
# an unexpected repo file, or an unexpected user file: NOTHING changes (neither side)
for repo_text, user_text in (("# other\n", USER_TEXT), (REPO_TEXT, "mine only\n")):
    T, work, home = world(repo_text, user_text); uf = home / ".claude" / "CLAUDE.md"
    rc, out = go(root=work, home=home, tmp=T / "o", open_pr=lambda r: 0)
    assert rc == 1 and "Nothing changed" in out and uf.read_bytes() == user_text.encode() and not branches(work), out
# registry: owner-only (settings), so the gate never runs it; strict flags
import sys as _sys; _sys.path.insert(0, str(HERE / "owner_scripts")); from _registry import load as _load_registry   # #5281: one file per script
reg = [x for x in _load_registry(HERE / "owner_scripts" / "registry") if x["id"] == "3972"]
assert len(reg) == 1 and reg[0]["file"] == SCRIPT.name and reg[0]["kind"] == "owner-only" and reg[0]["reason"] == "settings"
assert subprocess.run([sys.executable, str(SCRIPT), "--nope"], capture_output=True).returncode == 2
print("ok #3972 owner script")
