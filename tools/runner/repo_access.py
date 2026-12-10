"""#795: the infra must reach ALL plan repos (INFRA, GAME, DATA) by every path, or say so with ONE alarm. Deterministic (no AI), read-only.
Names come only from config.toml via repos.py (no literal: a rename #796 just works). Paths per repo (each can fail alone):
  app    the bots' GitHub App token: read the repo, push access (= write a branch, open a PR; DATA: read/write contents); an answer
         without `permissions` = `app-write: unverified`, never a block
  claude the Claude GitHub app (gives cloud sessions their repos): installation mode 'all' or the repo listed, read as the OWNER
         (`user/installations` needs a user token); GitHub refuses it = `claude-app: unverified` (reported, no alarm), the cloud probe covers it
  cloud  the GitHub token inside the cloud environment: .runs/cloud_probe.json {repos|'all', at} from `repo_access.py probe` run in a cloud
         session (a WRITE dry check per repo, `git push --dry-run`). No probe or older than PROBE_H = 'unverified' (reported, never an alarm); probe without the repo = MISSING.
Also reported per repo (never a secret value): visibility, branch rule (required check `tests`, admins included; 404 = rule removed = MISSING, other errors = unverified), auto-merge, interaction
limit days left (alarm < 14), secret NAMES (GAME: CLOUDFLARE_API_TOKEN, KID_NAME), and once (#815): DEPLOY_ENABLED on in exactly one of INFRA and
GAME; both or none = ONE alarm line (on INFRA's list; an unreadable switch is unknown, never an alarm).
Alarm: one Hebrew line (tell + owner push) per repo when its missing set is new or changed (not per tick); recovery clears it.
A repo with a missing ACCESS item is `blocked(repo)`: the runner starts no cloud session for that repo only (never a popup, never an approval ask).
State: .runs/repo_access.json {missing: {repo: [items]}, at}. Never changes anything on GitHub."""
import json, os, sys, time
import repos
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUNS = Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")
STATE, PROBE, PROBE_H, WARN_DAYS = "repo_access.json", "cloud_probe.json", 48, 14
SECRETS = {"game": ["CLOUDFLARE_API_TOKEN", "KID_NAME"], "infra": [], "data": []}
ACCESS = ("app-read", "app-write", "claude-app", "cloud-env")      # these block cloud starts for the repo; the rest only alarm

def plan():
    """-> [(kind, repo)] for the configured repos only."""
    return [(k, r) for k, r in (("infra", repos.INFRA), ("game", repos.GAME), ("data", repos.DATA)) if r]

EMPTY = "409"  # HTTP 409 'Git Repository is empty' (no commits yet, #1236)
NF = "404"     # what a gh reader returns for HTTP 404 (kept apart from other errors, which return None = unverified)
FORBIDDEN = "403"   # #1346: HTTP 403 (kept apart too: the DEPLOY_ENABLED read says 'cannot read', the App token has no access to Actions variables)

def _gh(path, owner=False):
    """gh api -> parsed JSON | NF (HTTP 404) | None (any other error). owner=True: the call runs as the owner, not as the App (#363)."""
    import runner as R, ghauth
    rc, out = R.run(["gh", "api", path], env={ghauth.OWNER: "1"} if owner else None, timeout=60)
    if rc: return NF if "HTTP 404" in out else EMPTY if "HTTP 409" in out else FORBIDDEN if "HTTP 403" in out else None
    try: return json.loads(out)
    except ValueError: return None

def _installation_repos(gh):
    """-> ('all' | set of full names | None unreadable): the Claude app's repository access.
    `user/installations` needs a USER token: `gh` here is the owner reader. Refused (403) = None = 'unverified' (path 2 then rests on the cloud probe)."""
    d = gh("user/installations")
    if not isinstance(d, dict): return None
    for i in d.get("installations", []):
        if "claude" not in str(i.get("app_slug", "")).lower(): continue
        if i.get("repository_selection") == "all": return "all"
        r = gh(f"user/installations/{i['id']}/repositories")
        return {x["full_name"] for x in (r or {}).get("repositories", [])} if isinstance(r, dict) else None
    return set()

def _probe(now):
    try: d = json.loads((RUNS / PROBE).read_text(encoding="utf-8"))
    except Exception: return None
    return d.get("repos") if now - d.get("at", 0) < PROBE_H * 3600 else None

def check_repo(kind, repo, gh, claude, cloud, mode, gh_owner=None):
    """-> (missing [item text], report dict). Pure over the injected readers."""
    miss, rep = [], {"repo": repo}
    raw = gh
    gh = lambda path: (lambda v: v if isinstance(v, dict) else None)(raw(path))   # NF / errors count as 'no answer' except the branch rule below
    d = gh(f"repos/{repo}")
    if not isinstance(d, dict) or not d.get("full_name"):
        # #1236: only a real 404 is 'missing'; a rate limit or any other failed read is 'unverified': no item, no alarm, no block
        if raw(f"repos/{repo}") == NF: return [f"app-read: {repo} not readable (missing or renamed)"], dict(rep, ok=False)
        return [], dict(rep, ok=None, app_read="unverified")
    if d["full_name"].lower() != repo.lower(): miss.append(f"app-read: {repo} was renamed to {d['full_name']} (update config.toml)")
    perm = d.get("permissions")      # an App installation token may get no `permissions` in the answer: then unverified, never a block
    if not isinstance(perm, dict) or (perm.get("pull") is False and not perm.get("push")): rep["app_write"] = "unverified"   # #1089: all-false although the repo was just read
    elif not perm.get("push"): miss.append("app-write: the App cannot write (branch/PR)" if kind != "data" else "app-write: the App cannot write contents")
    rep.update(visibility="private" if d.get("private") else "public", auto_merge=bool(d.get("allow_auto_merge")), mode=mode)
    if claude is None: rep["claude_app"] = "unverified"
    elif claude != "all" and repo not in claude: miss.append("claude-app: the Claude app does not list the repo")
    if cloud is None: rep["cloud_env"] = "unverified"
    elif cloud != "all" and repo not in cloud: miss.append("cloud-env: the cloud environment token does not list the repo")
    empty = kind != "data" and raw(f"repos/{repo}/commits?per_page=1") == EMPTY   # #1236: no commits yet = rules cannot exist yet
    if empty: rep["branch_rule"] = rep["auto_merge"] = "not set up yet"
    elif kind != "data":
        p = raw(f"repos/{repo}/branches/{d.get('default_branch', 'main')}/protection")
        if p == NF: rep["branch_rule"] = False; miss.append("branch-rule: missing (the branch has no protection rule)")   # #797 proof: 404 = rule removed
        elif not isinstance(p, dict): rep["branch_rule"] = "unverified"
        else:
            ctx = (p.get("required_status_checks") or {}).get("contexts", [])
            rep["branch_rule"] = "tests" in ctx and bool((p.get("enforce_admins") or {}).get("enabled"))
            if not rep["branch_rule"]: miss.append("branch-rule: required check `tests` with admins included is missing")
        if not d.get("allow_auto_merge"): miss.append("auto-merge: not allowed")
    if d.get("private") is False:
        import interaction_limit as IL
        v = gh(f"repos/{repo}/interaction-limits")
        e = None if v is None else IL.expiry(json.dumps(v))   # #1089: unreadable is not expired
        if e is not None:
            rep["limit_days"] = max(0, int((e - time.time()) // 86400)) if e else 0
            if not e or e - time.time() < WARN_DAYS * 86400: miss.append(f"interaction-limit: under {WARN_DAYS} days left")   # no day count in the item: one alarm, not one a day
    need = SECRETS.get(kind, [])
    if need:
        s = gh(f"repos/{repo}/actions/secrets")
        have = {x["name"] for x in (s or {}).get("secrets", [])} if isinstance(s, dict) else None
        rep["secrets"] = {n: (n in have) for n in need} if have is not None else "unverified"
        if have is not None: miss += [f"secret: {n} missing" for n in need if n not in have]
    v = raw(f"repos/{repo}/actions/variables/DEPLOY_ENABLED")   # not set (404) = off; any other failed read = unknown (None)
    if v == FORBIDDEN and gh_owner:                            # #3363: the App token cannot read Actions variables; the owner token can
        v2 = gh_owner(f"repos/{repo}/actions/variables/DEPLOY_ENABLED")
        if isinstance(v2, dict) or v2 == NF: v, rep["deploy_read"] = v2, "owner"
    rep["deploy"] = (str(v.get("value", "")).strip() == "1") if isinstance(v, dict) else (False if v == NF else None)   # the workflow's rule (deploy_ci.switch): only '1' is on
    if v == FORBIDDEN: rep["deploy_read"] = "cannot read"      # #1346: reported by name, never as fine (and never as off or on)
    rep["ok"] = not miss
    return miss, rep

def run_check(gh=None, now=None, installation=None, probe=None, gh_owner=None):
    """-> {repo: {missing: [...], report: {...}}, '_deploy': [..]}. Read-only. gh_owner: reader for the owner-token call (default: gh as the owner)."""
    owner_reader = gh_owner or gh or (lambda p: _gh(p, owner=True))
    gh, now = gh or _gh, now or time.time()
    claude = installation if installation is not None else _installation_repos(owner_reader)
    cloud = probe if probe is not None else _probe(now)
    mode = "all" if claude == "all" else ("selected" if isinstance(claude, set) else "unknown")
    out = {}
    for kind, repo in plan():
        m, r = check_repo(kind, repo, gh, claude, cloud, mode, owner_reader)
        out[repo] = {"missing": m, "report": r}
    item = switch_alarm({r: out[r]["report"].get("deploy") for r in (repos.INFRA, repos.GAME) if r in out})
    if item: out[repos.INFRA]["missing"].append(item)
    return out

def check_target(repo, gh=None, installation=None, probe=None, now=None, gh_owner=None):
    """#1633: the same access paths + settings as the plan repos, for ANY repo name (the fresh INFRA repo before the switch). Read-only.
    -> (missing [items], report dict). A path that cannot be read is 'unverified', never missing."""
    now = now or time.time()
    owner_reader = gh_owner or gh or (lambda p: _gh(p, owner=True))
    claude = installation if installation is not None else _installation_repos(owner_reader)
    cloud = probe if probe is not None else _probe(now)
    return check_repo("infra", repo, gh or _gh, claude, cloud, "all" if claude == "all" else ("selected" if isinstance(claude, set) else "unknown"))

def target_report(repo, missing, rep):
    """The owner-ready text: OK, or one line per missing item."""
    if not missing: return f"{repo}: OK (all access paths and settings found)"
    return f"MISSING in {repo}:\n" + "\n".join(f"  - {m}" for m in missing)

def switch_alarm(state):
    """#815, pure: {repo: on True | off False | unknown None} of INFRA and GAME -> '' or the one alarm item (exactly one must be on)."""
    if len(state) != 2 or None in state.values(): return ""   # one-repo mode, or a switch could not be read
    n = sum(1 for v in state.values() if v)
    return "" if n == 1 else ("deploy-switch: DEPLOY_ENABLED is on in both INFRA and GAME" if n else "deploy-switch: DEPLOY_ENABLED is on in neither INFRA nor GAME")

def _state():
    try: return json.loads((RUNS / STATE).read_text(encoding="utf-8")).get("missing", {})
    except Exception: return {}

def blocked(repo):
    """True when the last check found a missing ACCESS item for `repo`: the runner starts no cloud session for it."""
    return any(m.split(":")[0] in ACCESS for m in _state().get(repo, []))

def alarm_text(repo, items):
    return f"⚠️ אין גישה מלאה למאגר {repo}: " + "; ".join(items)

def tick(tell=print, log=print, now=None, send=None, gh=None, installation=None, probe=None, gh_owner=None):
    """One check -> alarms for repos whose missing set is new or changed (one per repo, not per tick). Recovery clears. -> [texts]."""
    now = now or time.time()
    res = run_check(gh, now, installation, probe, gh_owner)
    prev, cur, texts = _state(), {}, []
    for repo, v in res.items():
        if not v["missing"]: continue
        cur[repo] = sorted(v["missing"])
        if sorted(prev.get(repo, [])) != cur[repo]: texts.append(alarm_text(repo, cur[repo]))
    for repo in prev:
        if repo not in cur: log(f"repo access recovered: {repo}")
    try:
        RUNS.mkdir(exist_ok=True)
        (RUNS / STATE).write_text(json.dumps({"missing": cur, "at": now}), encoding="utf-8")
    except OSError as e: log(f"repo access state not saved: {e!r}")
    for x in texts:
        tell("ALARM (repo access): " + x)
        try: (send or __import__("owner_push").send)(x)
        except Exception: pass
    return texts

def report(res):
    lines = []
    for repo, v in res.items():
        unv = [n for k, n in (("app_read", "app-read"), ("claude_app", "claude-app"), ("cloud_env", "cloud-env"), ("app_write", "app-write"), ("branch_rule", "branch-rule")) if v["report"].get(k) == "unverified"]
        unv = [f"{n}: unverified" for n in unv] + (["deploy-switch: cannot read"] if v["report"].get("deploy_read") == "cannot read" else [])   # #1346
        lines.append(f"{repo}: " + ("OK" if not v["missing"] else "MISSING " + "; ".join(v["missing"])) + ("  (" + ", ".join(unv) + ")" if unv else "") + "  " + json.dumps(v["report"], ensure_ascii=False))
    return "\n".join(lines)

def record(line):
    """Store a `CLOUD_PROBE {...}` line (from a cloud session's comment) as .runs/cloud_probe.json; the watchdog check reads it."""
    d = json.loads(line.split("CLOUD_PROBE", 1)[1])
    RUNS.mkdir(exist_ok=True)
    (RUNS / PROBE).write_text(json.dumps({"repos": d["repos"], "at": time.time()}), encoding="utf-8")

def probe_cloud(run=None):
    """Run INSIDE a cloud session (in a checkout): WRITE check per configured repo with `git push --dry-run` of a throwaway ref (public repos
    pass a read-only `ls-remote` with no token, so read proves nothing). One line `CLOUD_PROBE {"repos": [writable repos]}` (names only, no values).
    A session posts it as a comment; `repo_access.py record "<line>"` on the PC stores it."""
    import subprocess
    run = run or (lambda cmd: subprocess.run(cmd, capture_output=True, timeout=120, creationflags=__import__("runner").no_window()).returncode)
    ok = [r for _, r in plan() if run(["git", "push", "--dry-run", f"https://github.com/{r}", "HEAD:refs/heads/repo-access-probe"]) == 0]
    return "CLOUD_PROBE " + json.dumps({"repos": ok})

if __name__ == "__main__":
    if "probe" in sys.argv[1:]: print(probe_cloud()); sys.exit(0)
    if "record" in sys.argv[1:]: record(sys.argv[-1]); sys.exit(0)
    if "target" in sys.argv[1:]:       # #1633: python3 repo_access.py target <owner/repo>
        if sys.argv[-1] == "target": print("usage: repo_access.py target <owner/repo>"); sys.exit(2)
        t = sys.argv[-1]; m, r = check_target(t); print(target_report(t, m, r)); sys.exit(1 if m else 0)
    res = run_check(); print(report(res)); sys.exit(0 if all(not v["missing"] for v in res.values()) else 1)
