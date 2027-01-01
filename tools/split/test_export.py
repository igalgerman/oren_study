# #814: python tools/split/test_export.py  (fixture trees and two fixture repos with local remotes; no network, a fake gh)
import io, json, os, re, subprocess, sys, tempfile, tomllib, contextlib
from pathlib import Path
os.environ["PRIVATE_NAMES"] = "Zorro,זורו"          # fake kid name for the verify step; never a real one
os.environ["PRIVATE_NAMES_FILE"] = os.devnull
os.environ.pop("SPLIT_PERSONAL_LIST", None)
sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C, export as E, guards as G
if not C.name_check_available():   # game-tree-optional (#1378): the export's verify step runs the GAME's name check; with no game tree there is nothing to export (#797)
    print("SKIP: no game tree in this checkout (the split tools retire with #797)"); sys.exit(0)

NEUTRAL = C.neutral_email()
OTHER = "someone" + "@" + "mailbox-personal.com"

def sh(cwd, *a, **kw):
    e = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": OTHER, "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": OTHER}   # a personal-looking identity on purpose
    r = subprocess.run(["git", "-C", str(cwd), *a], capture_output=True, text=True, env=e)
    assert r.returncode == 0 or kw.get("ok"), (a, r.stderr)
    return r.stdout.strip()

def put(root, files):
    for p, t in files.items():
        f = Path(root) / p; f.parent.mkdir(parents=True, exist_ok=True); f.write_text(t, encoding="utf-8", newline="\n")

INFRA_FILES = {
    "oren2/index.html": "<html>game</html>\n", "oren2/talents.js": "// talents\n", "oren2/ci/tour.js": "// tour\n",
    "oren2/docs/STATUS.md": "private doc\n", "oren2/docs/story-mixer.md": "story\n", "oren2/docs/voice-map.md": "voice\n", "oren2/docs/gemini-terms.md": "terms\n", "oren2/node_modules/x/y.js": "junk\n",
    ".github/workflows/tests.yml": "name: tests\n", ".github/workflows/deploy.yml": "name: deploy\n", ".github/workflows/preview.yml": "name: preview\n",
    ".github/workflows/canary-daily.yml": "name: canary-daily\n",
    ".github/workflows/voice-local.yml": "name: voice-local\n",
    ".github/workflows/infra-only.yml": "name: infra only\n", ".github/actions/playwright/action.yml": "name: playwright\n",
    "GLOSSARY.md": "# glossary\n", ".gitattributes": "* text=auto\n", ".claude/settings.json": "{}\n", ".claude/hooks/guard.py": "# guard\n",
    ".claude/commands/go.md": "infra\n", "CLAUDE.md": "infra rules\n", "FLOW.md": "flow\n", "tools/runner/runner.py": "infra\n",
    "tools/split/game_CLAUDE.md": "# game rules\n",
}
GAME_PATHS = sorted([".github/workflows/canary-daily.yml", ".github/workflows/voice-local.yml", "oren2/docs/story-mixer.md", "oren2/docs/voice-map.md", "oren2/docs/gemini-terms.md", "oren2/index.html","oren2/talents.js", "oren2/ci/tour.js", ".github/workflows/tests.yml", ".github/workflows/deploy.yml",
                     ".github/workflows/preview.yml", ".github/actions/playwright/action.yml", "GLOSSARY.md", ".gitattributes", ".claude/settings.json", ".claude/hooks/guard.py", "CLAUDE.md", "FLOW.md"])

# ---- allowlist: only listed paths, game CLAUDE.md renamed, docs and infra never
tmp = Path(tempfile.mkdtemp(prefix="split-test-"))
infra = tmp / "infra"; infra.mkdir(); put(infra, INFRA_FILES)
out = tmp / "out"; out.mkdir()
assert C.build_tree(infra, out) == GAME_PATHS, C.build_tree(infra, tmp / "o2")
assert (out / "CLAUDE.md").read_text() == "# game rules\n"
for bad in ("oren2/docs/STATUS.md", ".claude/commands/go.md", "tools/runner/runner.py", ".github/workflows/infra-only.yml", "oren2/node_modules/x/y.js"):
    assert not (out / bad).exists(), bad
assert not C.is_game_path("oren2/docs/x.md") and not C.is_game_path("other/x") and C.is_game_path("oren2/ci/a.js")
assert C.to_game("tools/split/game_CLAUDE.md") == "CLAUDE.md" and C.to_infra("CLAUDE.md") == "tools/split/game_CLAUDE.md" and C.to_game("CLAUDE.md") == ""
print("ok allowlist")

# #1369: an executable file stays executable after build_tree and after fill (else tests/run.sh is "Permission denied" in GAME)
if os.name != "nt":
    ex = tmp / "ex"; ex.mkdir(); put(ex, {"oren2/tests/run.sh": "#!/bin/sh\necho ok\n", "oren2/talents.js": "// t\n"})
    os.chmod(ex / "oren2/tests/run.sh", 0o755)
    ext = tmp / "ext"; ext.mkdir(); C.build_tree(ex, ext)
    assert os.access(ext / "oren2/tests/run.sh", os.X_OK) and not os.access(ext / "oren2/talents.js", os.X_OK), "build_tree dropped the file mode"
    exg = tmp / "exg"; exg.mkdir(); E.fill(exg, ext)
    assert os.access(exg / "oren2/tests/run.sh", os.X_OK) and not os.access(exg / "oren2/talents.js", os.X_OK), "fill dropped the file mode"
    print("ok file mode kept")

# ---- dry run prints counts only
buf = io.StringIO()
with contextlib.redirect_stdout(buf): rc = E.dry_run(infra)
txt = buf.getvalue()
assert rc == 0 and "18 paths" in txt and "verify: ok" in txt and "talents" not in txt and "game rules" not in txt, txt
print("ok dry run")

# ---- verify the shipped personal-path rules with synthetic GAME paths
personal_tree = tmp / "personal"
public_paths = (
    "oren2/cf/public/icon-192.png", "oren2/cf/public/icon-512.png",
    "oren2/docs/story-mixer.md", "oren2/docs/voice-map.md", "oren2/docs/gemini-terms.md",
)
put(personal_tree, dict.fromkeys(public_paths, "fixture"))
assert C.verify_tree(personal_tree) == []
blocked_paths = [
    "oren2/cf/public/fixture.png", "oren2/docs/fixture.md", "oren2/X.JPG",
    "shots/fixture.txt", "oren2/REPORTS/nested/fixture.txt", "docs/fixture.txt",
    "oren2/FiXtUrE-SCREENSHOT.txt",
]
blocked_paths += [
    f"oren2/nested/fixture.{ext}"
    for ext in ("pdf doc docx odt rtf xls xlsx ods ppt pptx "
                "png jpg jpeg heic webp gif bmp tif tiff mp4 mov webm").split()
]
put(personal_tree, dict.fromkeys(blocked_paths, "fixture"))
problems = C.verify_tree(personal_tree)
assert problems == [f"{path}: on the personal list (1)" for path in sorted(blocked_paths)], problems
print("ok personal paths, case and exceptions")

# ---- verify rejects missing lists and lists without blocking rules
for i, contents in enumerate((None, "", "# fixture comment\n", "!oren2/index.html\n")):
    personal_list = tmp / f"personal-{i}.txt"
    if contents is not None:
        personal_list.write_text(contents, encoding="utf-8")
    os.environ["SPLIT_PERSONAL_LIST"] = str(personal_list)
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        assert E.dry_run(infra) == 1
    assert "VERIFY FAIL (personal paths list): missing or has no blocking patterns" in buf.getvalue()
os.environ.pop("SPLIT_PERSONAL_LIST")
print("ok missing or ineffective personal paths list")

# ---- verify: fails closed, prints path + count, never the matched text
v = tmp / "v"; v.mkdir()
put(v, {"a.js": "hello Zorro and zorro\n", "b/he.js": "שלום זורו\n", "c.txt": f"mail {OTHER} and {NEUTRAL}\n", "ok.txt": "fine\n", "oren2/x.txt": "see oren2 and oren-game\n",
        "playlog/day1.json": "{}\n", "d/Zorro.txt": "x\n", "docs/mine.md": "mine\n"})
probs = C.verify_tree(v, personal=["docs/*"])
joined = "\n".join(probs)
assert "a.js: private name (2)" in probs and "b/he.js: private name (1)" in probs, probs
assert "c.txt: e-mail address other than the neutral author (1)" in probs, probs
assert any(p.startswith("playlog/day1.json: play-log pattern") for p in probs) and any(p.startswith("d/Zorro.txt: name in path") for p in probs)
assert "docs/mine.md: on the personal list (1)" in probs
assert not any(p.startswith(("ok.txt", "oren2/")) for p in probs), probs            # allowed technical identifiers pass (the list of the CI name check)
assert "Zorro" not in joined.replace("d/Zorro.txt", "") and "זורו" not in joined and OTHER not in joined          # no matched text
assert C.verify_tree(v, names=[], personal=["*.pdf"])[0].startswith("(names list)")          # no names configured: fail closed
# #1369: ONE allow list. The verify step reads the list of the CI name check (oren2/ci/kidname_check.py), there is no second file,
# and every entry of it passes the verify step (Latin names: the entry with the name filled in) while a bare occurrence still fails.
sys.path.insert(0, str(C.ROOT / "oren2" / "ci")); import kidname_check as KC   # game-tree-ok (#1378): the test skips itself without the game tree
assert C._kc() is KC and not (C.HERE / "allowed_identifiers.txt").exists() and not hasattr(C, "allowed_identifiers"), "a second allow list is back"
al = tmp / "al"; al.mkdir()
for i, e in enumerate(KC.ALLOW):
    for ph, form in (("<n>", "zorro"), ("<U>", "ZORRO"), ("<N>", "Zorro")):
        if ph in e: put(al, {f"f{i}{ph[1]}.txt": f"x {e.replace(ph, form)} y\n"})
assert C.verify_tree(al, personal=["*.pdf"]) == [], C.verify_tree(al, personal=["*.pdf"])           # the CI list is accepted as it is
bare = tmp / "bare"; bare.mkdir(); put(bare, {"a.txt": "my friend Zorro\n", "b.txt": "zorro-game and zorro here\n", "c.txt": "לזורו\n", "d.txt": "ZORRO2 ok but zorro5\n"})
bp = C.verify_tree(bare, personal=["*.pdf"])
assert bp == ["a.txt: private name (1)", "b.txt: private name (1)", "c.txt: private name (1)", "d.txt: private name (1)"], bp   # a new forbidden occurrence still fails
ok_mail = tmp / "mail"; ok_mail.mkdir(); put(ok_mail, {"m.txt": "a@secret.example b@example.com c@x.test onboarding@resend.dev\n"})
assert C.verify_tree(ok_mail, personal=["*.pdf"]) == []                                      # reserved test domains are not a person
put(ok_mail, {"m.txt": "me@gmail.com\n"}); assert C.verify_tree(ok_mail, personal=["*.pdf"]) == ["m.txt: e-mail address other than the neutral author (1)"]
# the CI job that runs the six game shards on a copy of the exported tree exists and uses the same shard count as tests.yml
gw_yml = (C.ROOT / ".github/workflows/game-only.yml").read_text(encoding="utf-8"); tw_yml = (C.ROOT / ".github/workflows/tests.yml").read_text(encoding="utf-8")
assert "shard: [1, 2, 3, 4, 5, 6]" in gw_yml and "shard: [1, 2, 3, 4, 5, 6]" in tw_yml and "build_tree" in gw_yml and "SUITES_SHARD: ${{ matrix.shard }}/6" in gw_yml
assert "tar -cf" in gw_yml and "tar -xf" in gw_yml        # artifacts drop file modes: the tree travels as a tar
assert "import export" in gw_yml and "--dry-run" in gw_yml and "game-only.yml" not in "".join(C.GAME_FILES)
print("ok one allow list")

# ---- #1371: the REAL exported tree holds what a game session and its CI need (no fixture: this is the allowlist itself)
real = tmp / "real"; real.mkdir(); real_paths = set(C.build_tree(C.ROOT, real))
problems = C.verify_tree(real)
assert not problems, problems  # verify the real export using the shipped personal paths list
need = {".github/workflows/kidname.yml", "FLOW.md", "tools/runner/view.py", "tools/runner/trust.py", "tools/runner/repos.py", "tools/utf8run.py", "tools/runner/config.toml",
        ".claude/hooks/guard.py", ".claude/hooks/usage_record.py", "CLAUDE.md", "oren2/core.html", "oren2/build_talents.py"}
assert not need - real_paths, sorted(need - real_paths)
# #6846: a docs file named by a file under oren2/ci is in the copy (else mirror CI is red with FileNotFoundError)
DOC_JOIN = re.compile(r"""\bdocs\b["']?\)?((?:\s*[/,]\s*["'][\w.-]+["'])+)""", re.I)                  # G / "docs" / "x.md", join(G, 'docs', 'x.md'), DOCS / "x.md"
DOC_READ = re.compile(r"""\b(?:open|readFileSync|readFile|Path|join)\([^\n]*?\bdocs/([\w./-]+)""")     # open("oren2/docs/x.md")
def ci_docs_left_out(root, paths):
    root = Path(root); out = set()
    for f in (root / "oren2/ci").rglob("*"):   # game-tree-ok: the test skips itself without the game tree
        if f.suffix not in (".py", ".js"): continue
        for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.lstrip().startswith(("#", "//")): continue   # a comment reads nothing
            rels = ["/".join(re.findall(r"""["']([\w.-]+)["']""", m)) for m in DOC_JOIN.findall(line)] + DOC_READ.findall(line)
            for rel in rels:
                found = [d for d in ("docs/" + rel, "oren2/docs/" + rel) if (root / d).is_file()]
                if found and not set(found) & set(paths): out.update(found)
    return sorted(out)
left = tmp / "left"; left.mkdir()
put(left, {"oren2/docs/kept.md": "k\n", "oren2/docs/gone.md": "g\n", "oren2/docs/var.md": "v\n", "docs/sub/lit.md": "l\n",
           "oren2/ci/a.py": "(G / 'docs' / 'kept.md').read_text()\n(G / 'docs' / 'gone.md').read_text()\n(DOCS / 'var.md').read_text()\n# open('docs/kept.md')\n",
           "oren2/ci/b.js": "fs.readFileSync('docs/sub/lit.md')\n// see docs/sub/lit.md\n"})
assert ci_docs_left_out(left, {"oren2/docs/kept.md"}) == ["docs/sub/lit.md", "oren2/docs/gone.md", "oren2/docs/var.md"]
assert not ci_docs_left_out(C.ROOT, real_paths), ("oren2/ci reads docs the game copy leaves out", ci_docs_left_out(C.ROOT, real_paths))
print("ok ci docs exported")
# the name check workflow runs on GAME PRs and pushes to main (same-repo PRs only: it needs the secret)
kn = (real / ".github/workflows/kidname.yml").read_text(encoding="utf-8")
assert "pull_request:" in kn and "push:" in kn and kn.count("branches: [main") == 2 and "oren2/ci/kidname_check.py" in kn and "KID_NAME" in kn
assert {"oren2/ci/kidname_check.py", "oren2/ci/kidname_gate.py"} <= real_paths
# every script the exported hook settings call exists in the export (the test lists the missing ones)
def hook_scripts(tree):
    cfg = json.loads((Path(tree) / ".claude/settings.json").read_text(encoding="utf-8")); out = set()
    for groups in cfg.get("hooks", {}).values():
        for g in groups:
            for h in g.get("hooks", []): out |= set(re.findall(r"\$CLAUDE_PROJECT_DIR/([\w./\-]+)", h.get("command", "")))
    return out
hs = hook_scripts(real); assert hs >= {".claude/hooks/guard.py", ".claude/hooks/usage_record.py"}, hs
missing = sorted(h for h in hs if h not in real_paths)
assert not missing, "hook scripts named in .claude/settings.json but missing from the export: " + ", ".join(missing)
miss_fix = tmp / "miss"; miss_fix.mkdir(); put(miss_fix, {".claude/settings.json": json.dumps({"hooks": {"Stop": [{"hooks": [{"command": "py \"$CLAUDE_PROJECT_DIR/.claude/hooks/nope.py\""}]}]}})})
assert hook_scripts(miss_fix) == {".claude/hooks/nope.py"}                           # the checker itself sees a script that is not there
# the game CLAUDE.md names the real source files and every path it names exists in the export
gc = (real / "CLAUDE.md").read_text(encoding="utf-8")
assert "`core.html`" in gc and "build output" in gc and "the core in `index.html`" not in gc
named = {x.rstrip("/") for x in re.findall(r"`((?:oren2|tools|\.claude|\.github)/[\w./\-]*|[A-Z]+\.md)`", gc)}
named |= {"oren2/" + x for x in re.findall(r"`((?:core\.html|talents\.js|talents\.css|arcade\.js|arcade\.css|build_talents\.py|kidname\.json))`", gc)}
bad = sorted(x for x in named if x not in real_paths and not any(r.startswith(x + "/") for r in real_paths)); assert not bad, "CLAUDE.md names files that are not in the export: " + ", ".join(bad)
# a game session reads its issue from its checkout: view.py runs in the exported tree (fake gh), the repo comes from the exported config
rc_cfg = tomllib.loads((real / "tools/runner/config.toml").read_text(encoding="utf-8")); src_cfg = tomllib.loads((C.ROOT / "tools/runner/config.toml").read_text(encoding="utf-8"))
assert all(rc_cfg[k] == src_cfg[k] for k in ("repo", "owner_login", "bot_logins", "trust_since")), "game config.toml drifted from tools/runner/config.toml"
fb = tmp / "fakebin"; fb.mkdir()
(fb / "gh").write_text("#!/bin/sh\necho \"$@\" >> \"$FAKE_GH_LOG\"\ncase \"$*\" in\n*/comments*) cat <<'EOF'\n" + json.dumps([{"user": {"login": "stranger"}, "body": "bad", "created_at": "x"}])
    + "\nEOF\n;;\n*) cat <<'EOF'\n" + json.dumps({"number": 5, "title": "T", "body": "the body", "user": {"login": rc_cfg["owner_login"]}}) + "\nEOF\n;;\nesac\n", encoding="utf-8"); os.chmod(fb / "gh", 0o755)   # #796: over REST
vr = subprocess.run([sys.executable, "tools/runner/view.py", "issue", "5"], cwd=real, capture_output=True, text=True, env={**os.environ, "PATH": f"{fb}{os.pathsep}{os.environ['PATH']}", "FAKE_GH_LOG": str(tmp / "gh.log")})
assert vr.returncode == 0 and "issue #5: T" in vr.stdout and "the body" in vr.stdout and "bad" not in vr.stdout and "1 comment(s) from untrusted" in vr.stdout, (vr.stdout, vr.stderr)
assert f"api repos/{rc_cfg['repo']}/issues/5\n" in (tmp / "gh.log").read_text(), (tmp / "gh.log").read_text()
print("ok #1371 real tree: name check, issue reader, flow rules, hook scripts, CLAUDE.md")

nik = tmp / "nik"; nik.mkdir(); put(nik, {"n.js": "זוֹרוֹ\n"}); assert C.verify_tree(nik, personal=["*.pdf"]) == ["n.js: private name (1)"]   # with nikud too
print("ok verify")

# ---- fixture repos: INFRA (main + remote) and GAME (empty bare remote + checkout)
def repo_with_remote(name):
    bare = tmp / f"{name}.git"; subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(bare)], check=True)
    w = tmp / name
    return bare, w
ibare, _ = repo_with_remote("infra-r"); gbare, gw = repo_with_remote("game-w")
subprocess.run(["git", "init", "-q", "-b", "main", str(infra)], check=True)
sh(infra, "remote", "add", "origin", str(ibare)); sh(infra, "add", "-A"); sh(infra, "commit", "-q", "-m", "infra start"); sh(infra, "push", "-q", "-u", "origin", "main")
subprocess.run(["git", "clone", "-q", str(gbare), str(gw)], check=True, capture_output=True)

prs = []
def fake_gh(cmd, input=None):
    prs.append(cmd)
    if "pulls" in " ".join(cmd): return 0, json.dumps({"html_url": "https://example.test/pr/" + str(len(prs))})
    return 0, ""
E.RUN = fake_gh

# first import into the empty GAME (#1370): it creates `main` itself (the first branch of an empty repo = the default branch), no owner step,
# neutral author + committer, no PR
buf = io.StringIO()
with contextlib.redirect_stdout(buf): assert E.sync(infra, gw, "o/game") == 0
assert "first import" in buf.getvalue() and "--default-branch" not in buf.getvalue() and "Owner" not in buf.getvalue() and not prs
heads = sh(gbare, "for-each-ref", "--format=%(refname)").split()
assert heads == ["refs/heads/main"], heads
imp = "main"
assert C.commits_bad(gbare, imp) == 0 and len(C.commit_emails(gbare, imp)) == 1
assert sh(gbare, "ls-tree", "-r", "--name-only", imp).split("\n") == GAME_PATHS
assert sh(gw, "config", "user.email") == NEUTRAL                                  # the checkout got the neutral identity
sh(gw, "fetch", "-q", "origin"); sh(gw, "checkout", "-q", "--detach", "origin/main")
print("ok first import")

# sync with a change -> branch + PR, never main; second sync with no change -> no commit
put(infra, {"oren2/talents.js": "// talents v2\n", "FLOW.md": "flow v2\n"}); sh(infra, "commit", "-qam", "infra change"); sh(infra, "push", "-q", "origin", "main")
with contextlib.redirect_stdout(buf): assert E.sync(infra, gw, "o/game") == 0
assert len(prs) == 1 and any(a.startswith("head=sync/") for a in prs[0]) and "base=main" in prs[0] and not any(a == "head=main" for a in prs[0])
br = [r for r in sh(gbare, "for-each-ref", "--format=%(refname:short)").split() if r.startswith("sync/")][0]
assert sh(gbare, "show", f"{br}:oren2/talents.js") == "// talents v2" and C.commits_bad(gbare, f"main..{br}") == 0
assert sh(gbare, "log", "-1", "--format=%B", br).count("Synced-From: " + sh(infra, "rev-parse", "HEAD")) == 1
sh(gbare, "branch", "-D", "main"); sh(gbare, "branch", "-m", br, "main")      # the sync PR is merged
assert sh(gbare, "log", "--format=%ae %ce", "main").split("\n") == [f"{NEUTRAL} {NEUTRAL}"] * 2
n_before = len(prs); commits_before = sh(gbare, "rev-list", "--count", "main")
buf = io.StringIO()
with contextlib.redirect_stdout(buf): assert E.sync(infra, gw, "o/game") == 0
assert "no change" in buf.getvalue() and len(prs) == n_before and sh(gbare, "rev-list", "--count", "main") == commits_before
print("ok sync both directions: change and no change")

# the way back: GAME changes -> ONE PR in INFRA; nothing changed = no PR
sh(gw, "fetch", "-q", "origin"); sh(gw, "checkout", "-q", "-B", "work", "origin/main")
put(gw, {"oren2/index.html": "<html>game v2</html>\n", "oren2/new.js": "// new\n", "CLAUDE.md": "# game rules v2\n"}); sh(gw, "rm", "-q", "oren2/ci/tour.js")
C.git(gw, "add", "-A"); C.commit(gw, "game side change"); C.git(gw, "push", "-q", "origin", "work:main")
prs.clear(); buf = io.StringIO()
with contextlib.redirect_stdout(buf): assert E.back(infra, gw, "o/infra") == 0
assert len(prs) == 1 and "head=back/" + sh(gw, "rev-parse", "origin/main")[:12] in prs[0] and "base=main" in prs[0], prs
assert sh(infra, "rev-parse", "--abbrev-ref", "HEAD") == "main"
bb = [r for r in sh(ibare, "for-each-ref", "--format=%(refname:short)").split() if r.startswith("back/")][0]
assert sh(ibare, "show", f"{bb}:oren2/new.js") == "// new" and sh(ibare, "show", f"{bb}:tools/split/game_CLAUDE.md") == "# game rules v2"
assert sh(ibare, "ls-tree", "-r", "--name-only", bb).count("oren2/ci/tour.js") == 0 and C.commits_bad(ibare, f"main..{bb}") == 0
# sync before the way back is merged must refuse (it would overwrite the GAME-side change)
put(infra, {"oren2/index.html": "<html>infra other</html>\n"}); sh(infra, "commit", "-qam", "infra edits the same file")
buf = io.StringIO()
with contextlib.redirect_stdout(buf): assert E.sync(infra, gw, "o/game") == 3
assert "run --back first" in buf.getvalue() and sh(gw, "status", "--porcelain") == ""
print("ok way back")

# #1373: a GAME-only commit BEFORE a later mirrored commit is carried by --back (the baseline is INFRA at the synced sha, not the newest sync commit)
def mini(name):
    """fresh INFRA + GAME fixture pair after the first import -> (infra, ibare, game, gbare)"""
    ib = tmp / f"{name}-ib.git"; gb = tmp / f"{name}-gb.git"
    for b in (ib, gb): subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(b)], check=True)
    inf = tmp / f"{name}-infra"; inf.mkdir(); put(inf, INFRA_FILES)
    subprocess.run(["git", "init", "-q", "-b", "main", str(inf)], check=True)
    sh(inf, "remote", "add", "origin", str(ib)); sh(inf, "add", "-A"); sh(inf, "commit", "-q", "-m", "start"); sh(inf, "push", "-q", "-u", "origin", "main")
    gm = tmp / f"{name}-game"; subprocess.run(["git", "clone", "-q", str(gb), str(gm)], check=True, capture_output=True)
    with contextlib.redirect_stdout(io.StringIO()): assert E.sync(inf, gm, "o/game") == 0
    sh(gm, "fetch", "-q", "origin"); sh(gm, "checkout", "-q", "-B", "work", "origin/main")
    return inf, ib, gm, gb

def game_commit(gm, files, msg, trailer=""):
    put(gm, files); C.git(gm, "add", "-A"); C.commit(gm, msg + (f"\n\n{E.TRAILER}{trailer}" if trailer else "")); C.git(gm, "push", "-q", "origin", "work:main")

def mirror_commit(inf, gm, files, trailer=True):
    """what mirror.py does: INFRA changes, the same delta + `.mirror-state` land in GAME with the Synced-From trailer of the new INFRA head
    (trailer=False: a squash that dropped the trailer, only `.mirror-state` records the head)"""
    put(inf, files); sh(inf, "commit", "-qam", "infra change"); sh(inf, "push", "-q", "origin", "main")
    head = sh(inf, "rev-parse", "HEAD")
    game_commit(gm, {**{C.to_game(k): v for k, v in files.items()}, ".mirror-state": head + "\n"}, "Mirror INFRA", head if trailer else "")
    return head

def back_branch(ib):
    return [r for r in sh(ib, "for-each-ref", "--format=%(refname:short)").split() if r.startswith("back/")]

inf, ib, gm, gb = mini("late")
game_commit(gm, {"oren2/talents.js": "// game only\n", "oren2/only_game.js": "// new in game\n"}, "game only commit")
head = mirror_commit(inf, gm, {"FLOW.md": "flow mirrored\n"})
prs.clear(); buf = io.StringIO()
with contextlib.redirect_stdout(buf): assert E.back(inf, gm, "o/infra") == 0, buf.getvalue()
bb = [r for r in sh(ib, "for-each-ref", "--format=%(refname:short)").split() if r.startswith("back/")][0]
assert len(prs) == 1 and sh(ib, "show", f"{bb}:oren2/talents.js") == "// game only" and sh(ib, "show", f"{bb}:oren2/only_game.js") == "// new in game", "the GAME-only commit was left out"
assert sh(ib, "show", f"{bb}:FLOW.md") == "flow mirrored" and ".mirror-state" not in sh(ib, "ls-tree", "-r", "--name-only", bb), "back touched what was already mirrored"
assert sh(ib, "diff", "--name-only", "main", bb).split("\n") == ["oren2/only_game.js", "oren2/talents.js"], sh(ib, "diff", "--name-only", "main", bb)
# nothing GAME-only = no PR (the mirrored commit alone is not a change to bring back)
inf2, ib2, gm2, gb2 = mini("quiet"); mirror_commit(inf2, gm2, {"FLOW.md": "flow mirrored\n"}); prs.clear(); buf = io.StringIO()
with contextlib.redirect_stdout(buf): assert E.back(inf2, gm2, "o/infra") == 0
assert not prs and "no change" in buf.getvalue()
# it cannot carry a change when INFRA changed the same file since the synced commit: it fails and names the GAME commit and the INFRA commit
inf3, ib3, gm3, gb3 = mini("clash")
game_commit(gm3, {"oren2/talents.js": "// game edit\n"}, "game edit")
gcommit = sh(gm3, "rev-parse", "HEAD")
mirror_commit(inf3, gm3, {"FLOW.md": "flow mirrored\n"})
put(inf3, {"oren2/talents.js": "// infra edit\n"}); sh(inf3, "commit", "-qam", "infra edits the same file")        # not mirrored yet
prs.clear(); buf = io.StringIO()
with contextlib.redirect_stdout(buf): rc = E.back(inf3, gm3, "o/infra")
assert rc == 3 and gcommit[:12] in buf.getvalue() and "oren2/talents.js" in buf.getvalue() and not prs, (rc, buf.getvalue())
assert not [r for r in sh(ib3, "for-each-ref", "--format=%(refname:short)").split() if r.startswith("back/")] and sh(inf3, "status", "--porcelain") == ""
# the synced INFRA commit is unknown to the INFRA checkout: fail and name it
inf4, ib4, gm4, gb4 = mini("lost")
game_commit(gm4, {"oren2/talents.js": "// game edit\n"}, "game edit", "0123456789abcdef0123456789abcdef01234567")
prs.clear(); buf = io.StringIO()
with contextlib.redirect_stdout(buf): rc = E.back(inf4, gm4, "o/infra")
assert rc == 2 and "0123456789ab" in buf.getvalue() and not prs, (rc, buf.getvalue())
# a file added to the allowlist after the import and never mirrored (unchanged, the mirror sends changed files only) was never in GAME:
# --back must not delete it in INFRA; a file GAME really deleted is still carried as a delete
inf5, ib5, gm5, gb5 = mini("grown")
sh(gm5, "rm", "-q", "oren2/ci/tour.js"); game_commit(gm5, {"oren2/talents.js": "// game edit\n"}, "game edit and delete")
mirror_commit(inf5, gm5, {"FLOW.md": "flow mirrored\n"})
grown, was = "tools/runner/runner.py", C.is_game_path                                   # in INFRA since the start, listed only now
assert not C.to_game(grown) and grown in sh(inf5, "ls-tree", "-r", "--name-only", "main").split("\n")
C.is_game_path = lambda p, *a, **k: C.norm(p) == grown or was(p, *a, **k)
try:
    prs.clear(); buf = io.StringIO()
    with contextlib.redirect_stdout(buf): assert E.back(inf5, gm5, "o/infra") == 0, buf.getvalue()
finally: C.is_game_path = was
bb = back_branch(ib5)[0]
assert sh(ib5, "diff", "--name-status", "main", bb).split("\n") == ["D\toren2/ci/tour.js", "M\toren2/talents.js"], sh(ib5, "diff", "--name-status", "main", bb)
assert sh(ib5, "show", f"{bb}:{grown}") == "infra" and "skipped 1 listed file(s) GAME never had" in buf.getvalue(), buf.getvalue()
# the baseline is `.mirror-state` first (as mirror.last_mirrored): a mirror squash that dropped the trailer is no false clash
inf6, ib6, gm6, gb6 = mini("squash")
mirror_commit(inf6, gm6, {"oren2/talents.js": "// infra v2\n"}, trailer=False)
game_commit(gm6, {"oren2/talents.js": "// game v3\n"}, "game edit after the mirror")
prs.clear(); buf = io.StringIO()
with contextlib.redirect_stdout(buf): assert E.back(inf6, gm6, "o/infra") == 0, buf.getvalue()
assert len(prs) == 1 and sh(ib6, "show", f"{back_branch(ib6)[0]}:oren2/talents.js") == "// game v3"
# INFRA main cannot be read: fail (exit 2), never treat every GAME difference as carryable
inf7, ib7, gm7, gb7 = mini("nomain")
game_commit(gm7, {"oren2/talents.js": "// game edit\n"}, "game edit"); sh(inf7, "branch", "-m", "main", "trunk")
prs.clear(); buf = io.StringIO()
with contextlib.redirect_stdout(buf): rc = E.back(inf7, gm7, "o/infra")
assert rc == 2 and "INFRA main" in buf.getvalue() and not prs and not back_branch(ib7), (rc, buf.getvalue())
print("ok way back carries GAME-only commits before a mirrored commit")

# --identity and the main guard
sh(gw, "config", "--unset", "user.email"); C.set_identity(gw); assert sh(gw, "config", "user.email") == NEUTRAL and sh(gw, "config", "user.name") == C.NEUTRAL_NAME
for t in ("main", "refs/heads/main", "x:main"):
    try: C.guard_branch(t); assert False, t
    except RuntimeError: pass
C.guard_branch("lane/7")
C.guard_branch("main", first_import=True)                                          # #1370: only the first import into an empty GAME may create main
for t in ("master", "x:main", "refs/heads/master"):
    try: C.guard_branch(t, first_import=True); assert False, t
    except RuntimeError: pass
# a GAME that already has main never gets an import pushed to it (no force, no second root)
nonempty = tmp / "game-ne"; subprocess.run(["git", "clone", "-q", str(gbare), str(nonempty)], check=True, capture_output=True)
before = sh(gbare, "rev-parse", "main")
buf = io.StringIO()
with contextlib.redirect_stdout(buf): E.sync(infra, nonempty, "o/game")
assert sh(gbare, "rev-parse", "main") == before and not [r for r in sh(gbare, "for-each-ref", "--format=%(refname:short)").split() if r.startswith("import/")]
print("ok identity + main guard")

# ---- guards: the commit e-mail check of a GAME PR (count only)
good = {"commit": {"author": {"email": NEUTRAL}, "committer": {"email": NEUTRAL}}}
badc = {"commit": {"author": {"email": OTHER}, "committer": {"email": NEUTRAL}}}
badc2 = {"commit": {"author": {"email": NEUTRAL}, "committer": {"email": OTHER}}}
assert G.commit_refusal([good, good]) == ""
r = G.commit_refusal([good, badc, badc2]); assert r.startswith("2 commit(s)") and OTHER not in r
print("ok guards pure")
# ---- #2050: a 100755 file in INFRA stays 100755 in GAME (Windows: core.filemode off, copy2 loses the bit)
def mode_of(repo, ref, path):
    out = sh(repo, "ls-tree", ref, path); return out.split()[0] if out else None
inf, ib, gm, gb = mini("exec")
sh(inf, "config", "core.filemode", "false"); sh(gm, "config", "core.filemode", "false")
put(inf, {"oren2/tests/run.sh": "#!/bin/sh\n"}); sh(inf, "add", "-A"); sh(inf, "update-index", "--chmod=+x", "oren2/tests/run.sh")
os.chmod(inf / "oren2/tests/run.sh", 0o644)          # the Windows copy has no exec bit on disk; only the INFRA index knows
sh(inf, "commit", "-qm", "add run.sh"); sh(inf, "push", "-q", "origin", "main")
assert sh(inf, "ls-files", "-s", "oren2/tests/run.sh").startswith("100755")
with contextlib.redirect_stdout(io.StringIO()): assert E.sync(inf, gm, "o/game") == 0
br = [r for r in sh(gb, "for-each-ref", "--format=%(refname:short)").split() if r.startswith("sync/")][-1]
assert mode_of(gb, br, "oren2/tests/run.sh") == "100755", mode_of(gb, br, "oren2/tests/run.sh")
print("ok exec bit kept by export (#2050)")
print("test_export ok")
