"""#792: the ONE place that knows the repo names. INFRA = `repo` (backlog, runner), GAME = `game_repo` (game PRs), DATA = `data_repo`.
Every name comes from config.toml; no other source file hardcodes one (test_repos.py: test_no_hardcoded_repo).
game_repo unset/empty = one-repo mode: the runner behaves as before (INFRA only)."""
import threading
import sys
from pathlib import Path
import localcfg   # #1837: config.toml + the owner's config.local.toml

HERE = Path(__file__).resolve().parent
sys.path.append(str(HERE.parent))   # tools/projects.py (#5832)

def load(path=None):
    """-> {infra, game, data}; game/data '' when unset. A bare name gets the INFRA owner."""
    try: cfg = localcfg.load_file(path or localcfg.CONFIG)   # #1837: + the owner's config.local.toml
    except (OSError, ValueError): cfg = {}
    infra = cfg.get("repo", "")
    owner = infra.split("/")[0] if "/" in infra else ""
    full = lambda n: (n if "/" in n or not n or not owner else f"{owner}/{n}")
    return {"infra": infra, "game": full(cfg.get("game_repo", "")), "data": full(cfg.get("data_repo", "")),
            "route_game": cfg.get("route_to_game", False) is True}

_R = load()
INFRA, GAME, DATA = _R["infra"], _R["game"], _R["data"]
ROUTE_GAME = _R["route_game"]   # #1122: `route_to_game` in config.toml: on since 1 Jan 2027 (#796 part D); a config without the key = off. GAME stays set for access checks and the mirror either way.

def deploy_repo():
    """#792: deployments, deploy runs and the voice-missing status live in GAME (INFRA in one-repo mode).
    #1375: GAME only once the cutover switch is on; before it GAME is an empty repo and INFRA still deploys."""
    return (GAME if ROUTE_GAME else "") or INFRA

def extras():
    """#5832: {repo: project name} of the projects added by tools/add_project.py that have their own repo (not INFRA, not GAME).
    Read on each call: a new project needs no restart. Unreadable registry = none."""
    try:
        import projects
        return {p["repo"]: n for n, p in projects.added().items() if p["repo"] not in (INFRA, GAME)}
    except (ImportError, OSError, ValueError, KeyError): return {}

def project_folder(repo, checkout="", cfg=None):
    """#5832: the local checkout of an added project's repo: its `checkout`, else a folder named after the repo next to `main_checkout`."""
    if checkout: return checkout
    main = (localcfg.load_file(localcfg.CONFIG) if cfg is None else cfg).get("main_checkout", ".")
    return str(Path(main).resolve().parent / repo.split("/")[-1])

def both(infra=None, game=None):
    """The repos a PR may live in, INFRA first ([INFRA] in one-repo mode), then the added projects' repos (#5832)."""
    own = game is None and infra in (None, INFRA)      # an explicit other pair (tests of one-repo mode) gets no extras
    infra, game = INFRA if infra is None else infra, GAME if game is None else game
    return [infra] + ([game] if game and game != infra else []) + (list(extras()) if own else [])

FLIPPED = "route-flipped"   # #793: set once the runner has turned a wrong route around

def route(labels, game=None, infra=None):
    """#793: the ONE routing rule -> the repo (INFRA, GAME or an added project's) a session for an issue works in.
    A `project:<name>` label of an added project (#5832) wins: its own repo. Else the first that is there decides: `game` -> GAME, `infra` -> INFRA,
    the `area:` tag every new issue gets (#3957; `area:game` -> GAME, any other area -> INFRA, also with `core`), `core` -> GAME, none -> INFRA.
    One-repo mode (no GAME): INFRA."""
    game, infra = GAME if game is None else game, INFRA if infra is None else infra
    more = {f"project:{n}": r for r, n in extras().items()}       # #5832: an added project's task goes to its repo
    for l in labels or ():
        if l in more: return more[l]
    if not ROUTE_GAME: game = ""   # #1122: before the cutover switch every issue (core too) starts in INFRA
    labels = set(labels or ())
    if not game: return infra
    if labels & {"game", "infra"}: return game if "game" in labels else infra      # the explicit label; flip_route sets it
    areas = {l for l in labels if str(l).startswith("area:")}
    return game if "area:game" in areas or ("core" in labels and not areas) else infra

def flip_route(labels, game=None, infra=None):
    """#793: a session found no files to change (`RESULT: STUCK wrong repo`): -> (labels to add, labels to remove) that move the issue to the
    other repo, or None when it was flipped once already (the orchestrator decides then) or there is no second repo. #796: a `core` issue flips too (the factory has `core` tasks)."""
    game = GAME if game is None else game
    labels = set(labels or ())
    if not game or not ROUTE_GAME or FLIPPED in labels: return None
    if route(labels, game, infra) in extras(): return None        # #5832: a project task has one repo
    to_game = route(labels, game, infra) != game
    return ([FLIPPED, "game" if to_game else "infra"], ["infra" if to_game else "game"])

def closes_ref(n, infra=None):
    """#792: the full cross-repo reference for a PR body written in GAME: 'Closes owner/infra#n' (a bare '#n' there is a GAME number)."""
    return f"Closes {INFRA if infra is None else infra}#{n}"

def pr_ref(repo, pr):
    """#792: a PR reference on an INFRA issue is always a full URL (GAME PR 5 and INFRA issue 5 coexist)."""
    return f"https://github.com/{repo}/pull/{pr}"

_T = threading.local()

def pr_repo():
    """#792: the repo of the PR this lane thread works on (set when its PR is found, in GAME or INFRA); INFRA when none."""
    return getattr(_T, "repo", None) or INFRA

def set_pr_repo(repo): _T.repo = repo or None

class in_repo:
    """`with in_repo(r):` PR commands of this thread go to repo r."""
    def __init__(self, repo): self.repo = repo
    def __enter__(self): self.prev = getattr(_T, "repo", None); _T.repo = self.repo
    def __exit__(self, *a): _T.repo = self.prev
