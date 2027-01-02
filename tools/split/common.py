"""#814: shared helpers of the split tools (export, port_pr, game_settings). Pure functions + thin git/gh wrappers; tests inject `run`.
Nothing here pushes to main (the session guard of #800); nothing prints matched text, only paths and counts."""
import fnmatch, os, re, shutil, subprocess, sys
from pathlib import Path

NOWIN = 0x08000000 if os.name == "nt" else 0   # #2450: creationflags of EVERY child process here (no console window flashes under the watchdog)

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "tools" / "runner"))

# ---------- the ONE explicit allowlist of the GAME tree ----------
GAME_DIRS = ("oren2",)                                   # the game folder ...
EXCLUDE = ("oren2/docs", "oren2/node_modules", "oren2/tests/.tmp")   # ... without its docs/ and build leftovers
GAME_FILES = (".github/workflows/tests.yml", ".github/workflows/deploy.yml", ".github/workflows/preview.yml",   # the three game workflows
              ".github/workflows/canary-daily.yml",                    # #3363: the game canary the 24 h watch reads (cutover_watch game-canary); it skips its steps where there is no game tree
              ".github/workflows/voice-local.yml",                     # #5761: the daily local pronunciation check of the game's clips
              ".github/actions/playwright/action.yml",                 # #1430: shared playwright step used by tests, deploy and game-only
              ".github/workflows/kidname.yml",                         # #1371: the name check (real name not in the game source); runs on GAME PRs and pushes
              "GLOSSARY.md", ".gitattributes",
              ".claude/settings.json", ".claude/hooks/guard.py",       # the session settings + guard hook of #800
              ".claude/hooks/ask_gate.py",                             # #2602: the Stop hook the settings call (fails open where the runner is missing)
              ".claude/hooks/usage_record.py",                         # #1371: the other hook script the settings call (fails open: it only records where the runner is)
              ".claude/hooks/tokens_gate.py",                          # #5044: the tokens Stop hook the settings call (stdlib only; an error lets the reply end, it stops once and asks for run_tokens.py when the TOKENS line is missing)
              "tools/runner/run_tokens.py",                            # #796 part D: what a game-routed worker's prompt orders (runner_projects.game_worker_prompt): the token line ...
              ".claude/skills/mp-tdd/SKILL.md", ".claude/skills/mp-pr/SKILL.md", ".claude/skills/mp-diagnosing-bugs/SKILL.md",   # ... and its skills (test_796_game_worker.py)
              "FLOW.md", "tools/runner/view.py", "tools/runner/trust.py", "tools/runner/repos.py", "tools/runner/localcfg.py", "tools/utf8run.py",   # #1837: trust.py + repos.py read config through localcfg.py. #1111: view.py reads gh as UTF-8 through utf8run. #1371: the flow rules and the issue reader (view.py needs trust.py + repos.py); config.toml is the renamed stub below
              "oren2/docs/story-mixer.md", "oren2/docs/voice-map.md", "oren2/docs/gemini-terms.md")  # #1369, #6846: docs that game tests read (day-path, voice-stats, ci/test_gemini_terms.py); the rest of docs/ stays in INFRA
GAME_CLAUDE_SRC = "tools/split/game_CLAUDE.md"           # INFRA path of the game CLAUDE.md; it is `CLAUDE.md` in GAME
GAME_CLAUDE_DST = "CLAUDE.md"
# INFRA path -> GAME path for files that are written for GAME (#1371: the stub config of the issue reader holds ONLY the repo name and who is trusted;
# the real tools/runner/config.toml never leaves INFRA; test_export.py fails when the stub drifts from it)
RENAMED = {GAME_CLAUDE_SRC: GAME_CLAUDE_DST, "tools/split/game_runner_config.toml": "tools/runner/config.toml",
           "tools/split/game_only_marker": "oren2/cf/game-only"}   # #6803: says "no owner console here", so deploy.sh deploys without tools/console
# GAME-only paths: after the flip a NEW INFRA PR may not change them (they belong in GAME) (#814, runner.merge_block)
GAME_ONLY_DIRS, GAME_ONLY_FILES = GAME_DIRS, ("GLOSSARY.md",)
GAME_ONLY_EXCLUDE = EXCLUDE
BACK_PREFIX = "back/"                                    # branch prefix of the --back PR in INFRA

def _under(p, d): return p == d or p.startswith(d + "/")

def norm(p):
    p = str(p).replace("\\", "/")
    return p[2:] if p.startswith("./") else p

def is_game_path(p, dirs=GAME_DIRS, files=GAME_FILES, exclude=EXCLUDE):
    p = norm(p)
    if p in files: return True                           # an explicitly listed file wins over an excluded folder
    if any(_under(p, e) for e in exclude): return False
    return any(_under(p, d) for d in dirs)

def is_game_only(p):
    return is_game_path(p, GAME_ONLY_DIRS, GAME_ONLY_FILES, GAME_ONLY_EXCLUDE)

def to_game(p):
    """INFRA path -> GAME path ('' when it is not exported)."""
    p = norm(p)
    if p in RENAMED: return RENAMED[p]
    return p if is_game_path(p) else ""

def to_infra(p):
    """GAME path -> INFRA path ('' when it has no INFRA home)."""
    p = norm(p)
    back = {v: k for k, v in RENAMED.items()}
    if p in back: return back[p]
    return p if is_game_path(p) else ""

def list_tree(src):
    """Repo-relative paths of the exported tree of `src` (tracked files when it is a git checkout, else a walk); sorted."""
    src = Path(src); out = set()
    if (src / ".git").exists():
        r = subprocess.run(["git", "-C", str(src), "ls-files", "-z"], capture_output=True, check=True, creationflags=NOWIN)
        cands = [x.decode("utf-8", "surrogateescape") for x in r.stdout.split(b"\0") if x]
        cands = [c for c in cands if (src / c).is_file()]
    else:
        cands = [norm(os.path.relpath(os.path.join(d, f), src)) for d, _, fs in os.walk(src) for f in fs]
    for c in cands:
        g = to_game(c)
        if g: out.add(c)
    return sorted(out)

def build_tree(src, dst):
    """Copy the exported tree of `src` into the empty folder `dst` (INFRA path -> GAME path). -> {game path: ...} sorted list."""
    dst = Path(dst); done = []
    for c in list_tree(src):
        g = to_game(c)
        t = dst / g; t.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(Path(src) / c, t); done.append(g)   # copy2 keeps the file mode (#1369: tests/run.sh stays executable)
    return sorted(done)

def exec_paths(src, ref=None):
    """#2050: {GAME path} of the files INFRA keeps as 100755, read from the git index (or tree `ref`), never from the disk (Windows has no exec bit)."""
    args = ["ls-tree", "-r", ref] if ref else ["ls-files", "-s"]
    r = subprocess.run(["git", "-C", str(src), *args], capture_output=True, creationflags=NOWIN)
    out = set()
    for l in r.stdout.decode("utf-8", "replace").splitlines():
        meta, _, p = l.partition("\t")
        if meta.split()[0] == "100755" and to_game(p): out.add(to_game(p))
    return out

def apply_exec(game, paths):
    """#2050: set the exec bit in the GAME index of every staged/tracked path in `paths` (git update-index --chmod=+x)."""
    for p in sorted(paths):
        if (Path(game) / p).exists(): git(game, "update-index", "--add", "--chmod=+x", "--", p)

def counts(paths):
    """Path counts per top-level folder (never names, never content)."""
    c = {}
    for p in paths:
        k = p.split("/", 1)[0] if "/" in p else "(root)"
        c[k] = c.get(k, 0) + 1
    return c

# ---------- neutral identity ----------
def neutral_email():
    if os.environ.get("SPLIT_NEUTRAL_EMAIL"): return os.environ["SPLIT_NEUTRAL_EMAIL"]
    import gitid; return gitid.email()

NEUTRAL_NAME = "learn-quest"

def neutral_env(base=None):
    """Environment for a git commit: neutral author AND committer."""
    e = dict(os.environ if base is None else base); m = neutral_email()
    e.update(GIT_AUTHOR_NAME=NEUTRAL_NAME, GIT_AUTHOR_EMAIL=m, GIT_COMMITTER_NAME=NEUTRAL_NAME, GIT_COMMITTER_EMAIL=m)
    return e

def git(repo, *args, env=None, check=True, input=None):
    r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, env=env or neutral_env(), input=input, creationflags=NOWIN)
    out = r.stdout.decode("utf-8", "replace")
    if check and r.returncode:
        raise RuntimeError(f"git {args[0]} failed (rc {r.returncode}): {r.stderr.decode('utf-8', 'replace').strip()[:300]}")
    return r.returncode, out

def set_identity(repo):
    """Repo-level neutral identity of a checkout (its worktrees share it)."""
    git(repo, "config", "user.email", neutral_email()); git(repo, "config", "user.name", NEUTRAL_NAME)
    git(repo, "config", "user.useConfigOnly", "true")
    git(repo, "config", "commit.gpgsign", "false")

def commit(repo, msg, config=True):
    """Commit everything staged with the neutral author AND committer (env always; repo config too unless config=False). -> sha."""
    if config: set_identity(repo)
    git(repo, "commit", "-q", "-m", msg)
    return git(repo, "rev-parse", "HEAD")[1].strip()

def commit_emails(repo, rng):
    """[(sha, author e-mail, committer e-mail)] of the commits in `rng`."""
    out = git(repo, "log", "--format=%H %ae %ce", rng)[1].splitlines()
    return [tuple(l.split(" ")) for l in out if l.strip()]

def commits_bad(repo, rng):
    """Count of commits in `rng` whose author or committer e-mail is not the neutral one."""
    m = neutral_email()
    return sum(1 for _, a, c in commit_emails(repo, rng) if a != m or c != m)

def guard_branch(name, first_import=False):
    """The session guard (#800): the split tools never push main/master.
    One exception (#1370): `first_import=True` lets the export create `main` in an EMPTY GAME (the caller checked the remote has no branch)."""
    if first_import and name == "main": return
    if name in ("main", "master", "refs/heads/main", "refs/heads/master") or name.endswith(":main"):
        raise RuntimeError("refusing to push to main: the split tools only push branches (#800)")

# ---------- the verify step ----------
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)+")
PLAYLOG_RE = re.compile(r"(?:^|/)(?:playlog/|playlog[^/]*\.json$|diag\.key$|play[-_]?log[^/]*\.(?:json|jsonl|csv|ndjson)$)", re.I)

def read_list(path):
    try: lines = Path(path).read_text(encoding="utf-8").splitlines()
    except OSError: return []
    return [l.strip() for l in lines if l.strip() and not l.strip().startswith("#")]

def personal_patterns():
    return read_list(os.environ.get("SPLIT_PERSONAL_LIST") or HERE / "personal_paths.txt")

# #1369: the name rules (forms, word boundaries, the allowlist of technical identifiers) are the ones of the CI name check,
# oren2/ci/kidname_check.py: ONE list (ALLOW) and ONE counter read by both. There is no second list here.
_KC_MOD = []
def name_check_available():
    """#1378: True while the game tree (with its CI name check) is in this checkout. The verify step of the export needs it; after the game
    tree leaves INFRA (#797) there is nothing to export and the split tools' tests skip themselves."""
    return (ROOT / "oren2" / "ci" / "kidname_check.py").exists()   # game-tree-ok (#1378): the existence check itself
def _kc():
    """#1378: kidname_check.py is a GAME file (oren2/ci). It is loaded when a name check really runs, not when this module is imported,
    so INFRA tools (guards, runner) still import with the game tree removed (#797)."""
    if not _KC_MOD:
        sys.path.insert(0, str(ROOT / "oren2" / "ci")); sys.path.insert(0, str(ROOT / "oren2"))   # game-tree-ok (#1378): loaded only after name_check_available()
        import kidname_check
        _KC_MOD.append(kidname_check)
    return _KC_MOD[0]

_HEB = re.compile("[\u0590-\u05FF]")
_NIKUD = re.compile("[\u0591-\u05C7]")
# e-mail addresses that are not a person: the reserved test domains (RFC 2606/6761) and the mail service's public test sender
EMAIL_OK = re.compile(r"@(?:example\.(?:com|org|net)|[A-Za-z0-9.\-]+\.(?:example|test|invalid|localhost))$|^onboarding@resend\.dev$", re.I)

def _scrub_names():
    import scrub
    return scrub.names()

def _name_hits(text, names):
    """Hits of the private names in `text` by the CI name check's rules (Hebrew with any nikud and prefix, Latin case-insensitive, allowlist)."""
    names = [n for n in names if n]
    return _kc().count_forms(text, [_NIKUD.sub("", n) for n in names if _HEB.search(n)], [n for n in names if not _HEB.search(n)])

def verify_tree(root, names=None, personal=None, email=None):
    """Fails closed. -> list of problem lines `path: kind (count)`; never the matched text. No names configured = a problem too."""
    root = Path(root); problems = []
    names = _scrub_names() if names is None else names
    names = [n.strip() for n in names if n and n.strip()]
    personal = personal_patterns() if personal is None else personal
    blocked = [norm(pat).lower() for pat in personal if not pat.startswith("!")]
    exceptions = {norm(pat[1:]).lower() for pat in personal if pat.startswith("!")}
    email = (email or neutral_email()).lower()
    if not names: problems.append("(names list): empty, cannot verify (set PRIVATE_NAMES or the private names file) (1)")
    if not blocked:
        problems.append("(personal paths list): missing or has no blocking patterns (1)")
    files = sorted(norm(os.path.relpath(os.path.join(d, f), root)) for d, _, fs in os.walk(root) for f in fs)
    for rel in files:
        path = rel.lower()
        if path not in exceptions and any(
            fnmatch.fnmatchcase(path, pat) or _under(path, pat.rstrip("/")) for pat in blocked
        ):
            problems.append(f"{rel}: on the personal list (1)")
        if PLAYLOG_RE.search(rel): problems.append(f"{rel}: play-log pattern (1)")
        n = _name_hits(rel, names)
        if n: problems.append(f"{rel}: name in path ({n})")
        data = (root / rel).read_bytes()
        if b"\0" in data[:4096]: continue                # binary: names and e-mails are looked for in text only
        text = data.decode("utf-8", "replace")
        n = _name_hits(text, names)
        if n: problems.append(f"{rel}: private name ({n})")
        n = sum(1 for m in EMAIL_RE.findall(text) if m.lower() != email and not EMAIL_OK.search(m))
        if n: problems.append(f"{rel}: e-mail address other than the neutral author ({n})")
    return problems
