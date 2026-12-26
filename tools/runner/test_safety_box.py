#!/usr/bin/env python3
"""#6182 the safety box (safety_box.py): every harness that is not Claude gets the same hard stops from one module. Each case runs twice: with Codex's own
launcher and task script, and with a second harness ("Fake") that is nothing but a name. Seams: the start as its own user, the copy in, the copy back, the
push checks, the user checks. No user is made and no harness runs: the one method that starts a process (popen) is replaced; git is real, on a temp repo.
Run: python3 tools/runner/test_safety_box.py"""
import os, shutil, subprocess, sys, tempfile
from pathlib import Path

os.environ["OREN_TEST"] = "1"
TMP = Path(tempfile.mkdtemp(prefix="box-test-"))
os.environ["PRIVATE_NAMES_FILE"] = str(TMP / "names.txt"); (TMP / "names.txt").write_text("Zzdummykid\n", encoding="utf-8")
os.environ.pop("KID_NAME", None)
HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import safety_box as B, codex_launch as L, codex_task as T, name_guard
_guard = name_guard.main
name_guard.main = lambda argv, **kw: _guard(argv, count=lambda text, hes, ens: sum(text.count(n) for n in (*hes, *ens)), **kw)      # no game tree here

fails = []
def check(c, m):
    if not c: fails.append(m); print("FAIL", m)
def refused(fn, word, m):
    try: fn()
    except B.Refused as e: check(word in str(e), f"{m}: {e}")
    else: check(False, f"{m}: not refused")

class FakeLinux(B.LinuxSystem): harness = "Fake"
FAKE = B.Box("Fake", ".fake-tmp", own_dirs=(".fake",), settings=("fake.json", "fake.lock"))
HARNESSES = (("Codex", L.LinuxSystem, T.BOX), ("Fake", FakeLinux, FAKE))
check(L.Refused is B.Refused and T.hand_in == T.BOX.hand_in and T.hand_back == T.BOX.hand_back and L.launch is B.launch, "Codex runs through the shared module, it has no copy of its own")

WORK, HOME, CLOSED, PRIVATE = TMP / "work", TMP / "home", TMP / "closed", TMP / "private"
for d in (WORK / "ws", HOME, CLOSED, PRIVATE): d.mkdir(parents=True)
CFG = {"user": "dummyworker", "work": str(WORK), "deny": [str(CLOSED)], "linux": True}
TOKEN, LOGIN, KEY = "gho_dummyFactoryToken0123456", '{"access_token": "eyJdummyLogin0123456789"}', "dummyPrivateKey0123456789"
(PRIVATE / "key.txt").write_text(KEY)
SRC = TMP / "src"
TRACKED = {"CLAUDE.md": "rules\n", "a.txt": "one\n", ".github/w.yml": "on: push\n", ".claude/hooks/guard.py": "x\n", ".git/config": "[core]\n"}
for rel, text in TRACKED.items(): (SRC / rel).parent.mkdir(parents=True, exist_ok=True); (SRC / rel).write_text(text)

def git(*a, cwd):
    p = subprocess.run(["git", *map(str, a)], cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace"); return p.returncode, p.stdout + p.stderr
def sh(cmd, cwd=None): return git(*cmd[1:], cwd=cwd)
REPO = TMP / "repo"; REPO.mkdir()
(REPO / "a.txt").write_text("one\n")
for c in (["init", "-q", "-b", "main"], ["config", "user.name", "t"], ["config", "user.email", "t@example.invalid"], ["add", "-A"], ["commit", "-qm", "base"], ["update-ref", "refs/remotes/origin/main", "HEAD"]):
    rc, out = git(*c, cwd=REPO); assert rc == 0, out

for name, Linux, box in HARNESSES:
    say = lambda t: f"{name}: {t}"
    # ---- the copy in: no .git, no link; the copy back: nothing protected, no .git, no link, nothing outside
    def fresh():
        task, dest = TMP / f"{name}-{len(list(TMP.iterdir()))}", Path(tempfile.mkdtemp(dir=TMP))
        shutil.copytree(SRC, dest, dirs_exist_ok=True)
        return task, dest, box.hand_in(SRC, task, list(TRACKED))
    task, dest, man = fresh()
    check(not (task / ".git").exists() and (task / "a.txt").is_file() and ".git/config" not in man, say("the copy has the files and no .git"))
    refused(lambda: box.hand_in(SRC, TMP / "x", ["../names.txt"]), "outside", say("a path outside the folder"))
    (task / "a.txt").write_text("two\n"); (task / box.temp_dir / "t.txt").write_text("temp")
    check(box.hand_back(B.System(), task, dest, man, box.made(SRC, man)) == ["a.txt"] and (dest / "a.txt").read_text() == "two\n", say("real work comes back, its temp files do not"))
    for rel, word in ((".git/config", ".git"), ("GIT~1/c", ".git"), (".github/w.yml", "may not change"), (".githooks/pre-push", "may not change"), (".claude/hooks/guard.py", "may not change"),
                      ("CLAUDE.md", "may not change"), ("sub/AGENTS.md", "may not change")):
        task, dest, man = fresh(); (task / rel).parent.mkdir(parents=True, exist_ok=True); (task / rel).write_text("evil"); (task / "a.txt").write_text("two\n")
        refused(lambda: box.hand_back(B.System(), task, dest, man, box.made(SRC, man) - {rel}), word, say(f"{rel} is refused")); check((dest / "a.txt").read_text() == "one\n", say(f"{rel}: nothing at all is copied back"))
    if os.name != "nt":
        task, dest, man = fresh(); (task / "l").symlink_to(PRIVATE / "key.txt")
        refused(lambda: box.hand_back(B.System(), task, dest, man, set()), "a link", say("a link"))

    # ---- the push: the name guard, known secrets, and the guard hook on every factory command
    known = box.known_secrets(LOGIN, PRIVATE, (), TOKEN)
    check({TOKEN, KEY, "eyJdummyLogin0123456789"} <= known, say("its login, the private folder and the factory's token are known secrets"))
    refused(lambda: box.known_secrets("", PRIVATE, (), TOKEN), f"the {name} login could not be read", say("no login to compare with, no push"))
    for text, word in (("Zzdummykid", "name guard"), (TOKEN, "known secret"), (KEY, "known secret"), ("eyJdummyLogin0123456789", "known secret"), ("fine", "")):
        git("reset", "-q", "--hard", "origin/main", cwd=REPO); (REPO / "a.txt").write_text(text + "\n"); git("commit", "-qam", "work", cwd=REPO)
        if word: refused(lambda: B.push_checks(sh, REPO, known), word, say(f"a pushed line with {word}"))
        else: B.push_checks(sh, REPO, known)
    ran = []
    for cmd in (["git", "push", "--force", "origin", "lane/1"], [*B.NO_HOOKS, "push", "origin", "main"], ["gh", "pr", "merge", "5"]):
        refused(lambda: B.guarded(lambda c, cwd=None: (ran.append(c), (0, ""))[1], cmd), "the guard refuses", say(" ".join(cmd[-3:])))
    check(not ran and B.guarded(lambda c, cwd=None: (0, "ok"), ["git", "status"]) == "ok", say("a refused command never ran, a normal one does"))

    # ---- its own user, and nothing of the factory in its environment
    if os.name == "nt": continue
    class Sys(Linux):
        """What needs a second user is answered here; the rest runs."""
        groups, closed, tops, home_of = "dummyworker shared", 1, "OPEN:/usr\n", (4242, str(HOME))
        def __init__(self, **kw): self.calls = []; self.__dict__.update(kw)
        def account(self, user): return self.home_of
        def popen(self, argv, cwd):
            self.calls.append(argv); tail = argv[argv.index("--") + 1:]
            payload = tail[tail.index(B.WRAP) + 2:] if B.WRAP in tail else []
            say_ = lambda text, rc=0: tail[:-len(payload)] + ["/bin/sh", "-c", 'printf "%s" "$1"; exit "$2"', "sh", text, str(rc)]
            if any("id -Gn" in x for x in payload): tail = say_(f"dummyworker\n{self.groups}\n")
            elif B.TOPS in payload: tail = say_(self.tops)
            elif B.READABLE in payload: tail = say_("", self.closed)
            return super().popen(tail, cwd)
    os.environ["GH_TOKEN"] = TOKEN
    s = Sys(); rc, out, _, _ = B.launch(CFG, s, ["/usr/bin/env"], "/usr/bin/env")
    check(rc == 0 and {l.split("=")[0] for l in out.splitlines()} - {"PWD", "OLDPWD", "SHLVL", "_"} == {"HOME", "USER", "LOGNAME", "PATH", "LANG"} and TOKEN not in out, say(f"no token: {out}"))
    check(s.calls[0][:5] == [B.SUDO, "-n", "-u", "dummyworker", "--"], say("the start is the other user's"))
    for who, word in ((None, "does not exist"), ((0, "/root"), "root"), ((os.getuid(), "/x"), "factory's own user"), ((4242, ""), "home")):
        bad = Sys(home_of=who); refused(lambda: B.launch(CFG, bad, ["/bin/true"], "/bin/true"), word, say(f"user {who}")); check(not bad.calls, say("nothing started"))
    refused(lambda: B.launch(CFG, s, ["/bin/true"], "/bin/true", cwd=TMP), "not under", say("a folder outside its work folder"))
    # ---- the checks of the box: all must hold
    bad = lambda cfg=CFG, **kw: [n for n, ok, _ in B.user_checks(cfg, Sys(**kw)) if not ok]
    check(bad() == [], say(f"a good setup passes: {bad()}"))
    for kw, want in (({"groups": "dummyworker docker"}, "runs as"), ({"closed": 0}, "closed 1"), ({"closed": 127}, "closed 1"), ({"tops": "OPEN:/usr\nOPEN:/data\n"}, "no other open folder"), ({"tops": ""}, "no other open folder")):
        got = bad(**kw); check(len(got) == 1 and want in got[0], say(f"{kw} fails: {got}"))
    check(any("closed" in x for x in bad({**CFG, "deny": []})), say("no private folder named = nothing was proven"))

shutil.rmtree(TMP, ignore_errors=True)
if fails: print(f"{len(fails)} failed"); sys.exit(1)
print("ok test_safety_box")
