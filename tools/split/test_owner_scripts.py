# #1635: python tools/split/test_owner_scripts.py  (temp git repos + fake gh; nothing touches the network or a real repo)
import json, subprocess, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import owner_create_repo as C, owner_switch_remote as W

C.BACKUP_DIR = Path(tempfile.mkdtemp(prefix="bk-"))
REPO = "me/newrepo"
def fake(exists=False, login="me", private=False, main=True):
    def f(path):
        if path == "user": return 0, json.dumps({"login": login})
        if path == f"repos/{REPO}": return (0, json.dumps({"private": private})) if exists else (1, "HTTP 404")
        if path == f"repos/{REPO}/branches/main": return (0, "{\"name\": \"main\"}") if main else (1, "HTTP 404")
        return 1, "HTTP 404"
    return f
def run(argv, **kw):
    C.READ = fake(**kw); ran = []; C.EXEC = lambda c, b=None: (ran.append(c) or (0, "")); buf = []
    import game_settings as GS; GS.check_infra = lambda repo, out=print: 0
    return C.main(argv, out=buf.append), ran, "\n".join(buf)

# create: dry run changes nothing and prints plan + undo
rc, ran, txt = run(["--repo", REPO, "--check"])
assert rc == 0 and not ran and "gh repo create" in txt and "UNDO" in txt and not list(C.BACKUP_DIR.iterdir()), txt
# create: real run makes a backup, creates public repo, labels, settings; no branch rule yet
rc, ran, txt = run(["--repo", REPO])
assert rc == 0 and ran[0][:3] == ["gh", "repo", "create"] and "--public" in ran[0] and len(list(C.BACKUP_DIR.iterdir())) == 1, txt
flat = [" ".join(c) for c in ran]
assert any("interaction-limits" in c for c in flat) and any("fork-pr-contributor-approval" in c for c in flat) and any("name=P1" in c for c in flat)
assert any("has_issues=true" in c for c in flat) and not any("protection" in c for c in flat)
# refusals: nothing runs
for kw, word in [(dict(exists=True), "already exists"), (dict(login="other"), "another account")]:
    rc, ran, txt = run(["--repo", REPO], **kw); assert rc == 2 and not ran and "REFUSED" in txt and word in txt, txt
# settings phase: rule first, auto switch last; refuses without main / private / missing
rc, ran, txt = run(["--repo", REPO, "--settings-only"], exists=True)
flat = [" ".join(c) for c in ran]
assert rc == 0 and "protection" in flat[0] and "allow_auto_merge=true" in flat[1], flat
for kw in (dict(exists=True, main=False), dict(exists=False), dict(exists=True, private=True)):
    rc, ran, txt = run(["--repo", REPO, "--settings-only", "--check"], **kw); assert rc == 2 and not ran and "REFUSED" in txt, (kw, txt)
rc, ran, txt = run(["--repo", REPO, "--settings-only"], exists=True)
C.EXEC = lambda c, b=None: (1, "boom") if "protection" in " ".join(c) else (0, ""); buf = []
assert C.main(["--repo", REPO, "--settings-only"], out=buf.append) == 1 and "NOT turned on" in "\n".join(buf)   # rule failed -> no auto switch

# ---- remote switch on temp git repos ----
def mk(url, old_remote=None):
    d = tempfile.mkdtemp(prefix="co-"); g = lambda *a: subprocess.run(["git", "-C", d, *a], check=True, capture_output=True)
    g("init", "-q"); g("remote", "add", "origin", url)
    if old_remote: g("remote", "add", "old", old_remote)
    return d
def url(d, r): return subprocess.run(["git", "-C", d, "config", "--get", f"remote.{r.split(':')[-1]}.{'pushurl' if r.startswith('push:') else 'url'}"], capture_output=True, text=True).stdout.strip()
OLD, NEW = "me/oldrepo", "me/newrepo"
a, b = mk("https://github.com/me/oldrepo.git"), mk("git@github.com:me/oldrepo.git")
def gh(repo=True, main=True, name="main"):     # GitHub as gh sees it: repos/X and repos/X/branches/main only
    def f(path):
        assert path in (f"repos/{NEW}", f"repos/{NEW}/branches/main"), path
        if path == f"repos/{NEW}": return (0, json.dumps({"full_name": NEW})) if repo else (1, "HTTP 404")
        return (0, json.dumps({"name": name})) if repo and main else (1, "HTTP 404")
    return f
W.READ = gh()
def sw(*argv):
    buf = []; rc = W.main(list(argv), out=buf.append); return rc, "\n".join(buf)
cfg = Path(a) / ".git" / "config"; before = cfg.read_text()
rc, txt = sw("--old", OLD, "--new", NEW, "--path", a, "--path", b, "--check")
assert rc == 0 and cfg.read_text() == before and "nothing was changed" in txt          # dry run
rc, txt = sw("--old", OLD, "--new", NEW, "--path", a, "--path", b)
assert rc == 0 and url(a, "origin") == "https://github.com/me/newrepo.git" and url(b, "origin") == "git@github.com:me/newrepo.git", txt
assert url(a, "old") == "https://github.com/me/oldrepo.git" and url(a, "push:old") == "DISABLED"   # old kept, read-only
baks = list((Path(a) / ".git").glob("config.bak-*")); assert baks and baks[0].read_text() == before and "UNDO" in txt     # backup = the config as it was
rc, txt = sw("--old", OLD, "--new", NEW, "--path", a); assert rc == 0 and "skipped" in txt                                 # second run changes nothing
# a checkout plus its worktree share one .git/config: switched and backed up once, the original backup survives
w = mk("https://github.com/me/oldrepo.git"); wt = w + "-wt"
subprocess.run(["git", "-C", w, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "x"], check=True, capture_output=True)
subprocess.run(["git", "-C", w, "worktree", "add", "-q", "-b", "wtb", wt], check=True, capture_output=True)
wbefore = (Path(w) / ".git" / "config").read_text()
rc, txt = sw("--old", OLD, "--new", NEW, "--path", w, "--path", wt)
wb = list((Path(w) / ".git").glob("config.bak-*")); assert rc == 0 and len(wb) == 1 and wb[0].read_text() == wbefore, txt
# unexpected state: one bad path -> nothing changes anywhere
c, d, e = mk("https://github.com/someone/else.git"), mk("https://github.com/me/oldrepo.git"), mk("https://github.com/me/oldrepo.git", "https://x/y.git")
f = tempfile.mkdtemp(prefix="nogit-")
for bad in (c, f):
    rc, txt = sw("--old", OLD, "--new", NEW, "--path", d, "--path", bad)
    assert rc == 2 and "REFUSED" in txt and url(d, "origin") == "https://github.com/me/oldrepo.git", (bad, txt)
# owner to-do items (#895): one per script, <= 3 Hebrew steps, each step names the script
seed = {x["slug"]: x for x in json.loads((Path(__file__).resolve().parents[1] / "runner" / "owner_todo_seed.json").read_text(encoding="utf-8"))}
for slug, script in (("infra-repo-create-3977", "owner_create_repo.py"), ("infra-repo-settings-3977", "owner_create_repo.py"), ("infra-remote-switch", "owner_switch_remote.py")):
    it = seed[slug]; assert it["issue"] == 1635 and len(it["steps_he"]) <= 3 and any(script in st for st in it["steps_he"]), slug
    assert any("\u05d0" <= ch <= "\u05ea" for ch in it["title_he"] + "".join(it["steps_he"]))
# #3978: an existing `old` remote with another URL is kept under another name, no URL is lost
def urls(d): return subprocess.run(["git", "-C", d, "remote", "-v"], capture_output=True, text=True).stdout
g, g2 = mk("https://github.com/me/oldrepo.git", "https://x/history.git"), mk("https://github.com/me/oldrepo.git", "https://x/history.git")
subprocess.run(["git", "-C", g2, "remote", "add", "old-prev", "https://x/other.git"], check=True)
rc, txt = sw("--old", OLD, "--new", NEW, "--path", g, "--check"); assert rc == 0 and "kept as `old-prev`" in txt and url(g, "old") == "https://x/history.git", txt
rc, txt = sw("--old", OLD, "--new", NEW, "--path", g)
assert rc == 0 and url(g, "origin") == "https://github.com/me/newrepo.git" and url(g, "old") == "https://github.com/me/oldrepo.git", txt
assert url(g, "old-prev") == "https://x/history.git", urls(g)      # the history remote is still there
rc, txt = sw("--old", OLD, "--new", NEW, "--path", g2)
assert rc == 0 and url(g2, "old-prev") == "https://x/other.git" and url(g2, "old-prev2") == "https://x/history.git" and url(g2, "old") == "https://github.com/me/oldrepo.git", urls(g2)
# #3978: the new repo must exist, else nothing changes
h = mk("https://github.com/me/oldrepo.git"); W.READ = gh(repo=False)
hb = (Path(h) / ".git" / "config").read_text()
for extra in ([], ["--check"]):
    rc, txt = sw("--old", OLD, "--new", NEW, "--path", h, *extra)
    assert rc == 2 and "REFUSED" in txt and "does not exist" in txt and (Path(h) / ".git" / "config").read_text() == hb, txt
# #5682: the new repo needs a `main` that can be read (missing, a renamed branch GitHub redirects to, no gh on the machine): one reason line, no change, no backup
real_run = W.utf8run.run
def no_gh(cmd, **kw):
    if cmd[0] == "gh": raise FileNotFoundError("gh")
    return real_run(cmd, **kw)
for read, why in ((gh(main=False), "no `main` branch"), (gh(name="trunk"), "no `main` branch"), (W._read, "cannot read it")):
    W.READ = read; W.utf8run.run = no_gh
    for extra in ([], ["--check"]):
        rc, txt = sw("--old", OLD, "--new", NEW, "--path", h, *extra)
        assert rc == 2 and txt.count("REFUSED") == 1 and why in txt and len(txt.splitlines()) == 2 and (Path(h) / ".git" / "config").read_text() == hb, txt
        assert not list((Path(h) / ".git").glob("config.bak-*")), txt
W.utf8run.run = real_run; W.READ = gh()
rc, txt = sw("--old", OLD, "--new", NEW, "--path", h, "--check"); assert rc == 0 and "DRY RUN" in txt, txt        # with `main`: allowed
rc, txt = sw("--old", OLD, "--new", NEW, "--path", h); assert rc == 0 and url(h, "origin") == "https://github.com/me/newrepo.git", txt
print("ok #5682 new repo has main")
print("ok")

# #3366: --check replaces --dry-run (no alias); any unknown flag = exit 2 before any change
for mod, args in ((C, ["--repo", REPO]), (W, ["--old", OLD, "--new", NEW])):
    for bad in ("--dry-run", "--bogus"):
        r = subprocess.run([sys.executable, mod.__file__, *args, bad], capture_output=True, text=True); assert r.returncode == 2, (mod.__name__, bad, r)
    r = subprocess.run([sys.executable, mod.__file__, *args, "--chec"], capture_output=True, text=True); assert r.returncode == 2, "no abbreviation"
print("ok #3366 --check")

# #3366: all three scripts are in registry.json; all three are owner-only (never auto-run); registry CI rules hold
sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parents[1] / "runner")]
import owner_run as OR, script_gate as G
reg = OR.load_registry(); by = {e["file"]: e for e in reg}
for f in ("owner_create_repo", "owner_switch_remote", "owner_archive_old_repo"): assert f"../split/{f}.py" in by, f
assert OR.problems(reg) == [], OR.problems(reg)
assert by["../split/owner_archive_old_repo.py"]["kind"] == "owner-only" and by["../split/owner_archive_old_repo.py"]["reason"] in OR.KEEP
# #4666 (owner order in PR 4661): create-repo and switch-remote go through script_gate (Opus approver); only the archive/privatise step (T5) stays owner-only
for f in ("owner_create_repo", "owner_switch_remote"):
    assert by[f"../split/{f}.py"]["kind"] == "agent", f
    assert not G.eligible(str(Path(C.__file__).with_name(f + ".py"))).startswith("never:"), f
f = "owner_archive_old_repo"
assert by[f"../split/{f}.py"]["kind"] == "owner-only" and by[f"../split/{f}.py"]["reason"] in OR.KEEP, f
assert G.eligible(str(Path(C.__file__).with_name(f + ".py"))).startswith("never: owner-only"), f   # #3978: the gate names the hard stop
print("ok #3366 registry")

# #5140: each docstring states the same rule as its registry.json note
for mod in (C, W):
    rule = by[f"../split/{mod.__name__}.py"]["note"].split("; ")[1]
    doc = " ".join(mod.__doc__.split())
    assert rule in doc and "never run" not in doc, (mod.__name__, rule)
print("ok #5140 docstrings")
# #5085 (#5140): the approver reads the docstring, so it states the three-repos rule, not "agents never run it"
for m in (C, W):
    d = " ".join(m.__doc__.split())
    assert "never run it" not in d and "script_gate.py after an independent Opus approver" in d, (m.__name__, d[:200])
print("ok #5085 docstrings")
