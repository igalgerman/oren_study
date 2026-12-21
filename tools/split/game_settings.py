#!/usr/bin/env python3
"""#814: game_settings.py --check | --apply: GAME repo settings against what the game needs and against INFRA.
Checked (booleans and enum words only, a secret value is never read or printed): required check `tests`, no force push, no deletion,
the rule holds for admins, auto-merge + squash allowed, head branches deleted after merge, Issues off, interaction limit,
fork PR workflows need approval. `--check` prints OK/DIFF per line and exits 1 on any difference (or unreadable answer).
`--apply` is run by the OWNER (GitHub settings are his): it asks to type the GAME repo name and nothing starts by itself.
Order (#1370): branch protection with the required check first; auto-merge is turned on last and only if that call succeeded."""
import argparse, json, subprocess, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import projects as _P   # #956: the repo name lives only in projects.toml
import os as _o, sys as _s; _s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); import utf8run   # #1111: one UTF-8 helper

GAME, INFRA = "igalgerman/learn-quest", _P.repo_for("infra")

def gh_api(path):
    r = utf8run.run(["gh", "api", path], capture_output=True)
    return r.returncode, r.stdout
RUN = gh_api          # tests swap in fake gh answers: RUN(api path) -> (rc, json text)

def _j(rc_out):
    rc, out = rc_out
    if rc: return None
    try: return json.loads(out or "null")
    except ValueError: return None

def _en(d, k):
    v = (d or {}).get(k)
    return v.get("enabled") if isinstance(v, dict) else None

# name -> (api path suffix, extractor(json) -> value, wanted value)
ITEMS = [
    ("required check tests",        "branches/main/protection", lambda d: "tests" in ((d.get("required_status_checks") or {}).get("contexts") or [])
                                                                       or "tests" in [c.get("context") for c in ((d.get("required_status_checks") or {}).get("checks") or [])], True),
    ("no force push",               "branches/main/protection", lambda d: _en(d, "allow_force_pushes") is False, True),
    ("no deletion",                 "branches/main/protection", lambda d: _en(d, "allow_deletions") is False, True),
    ("rule holds for admins",       "branches/main/protection", lambda d: _en(d, "enforce_admins") is True, True),
    ("auto-merge allowed",          "",                          lambda d: d.get("allow_auto_merge"), True),
    ("squash merge allowed",        "",                          lambda d: d.get("allow_squash_merge"), True),
    ("head branches deleted",       "",                          lambda d: d.get("delete_branch_on_merge"), True),
    ("issues off",                  "",                          lambda d: d.get("has_issues") is False, True),
    ("interaction limit",           "interaction-limits",        lambda d: (d or {}).get("limit") or "none", "collaborators_only"),
    ("fork PR workflows approval",  "actions/permissions/fork-pr-contributor-approval", lambda d: (d or {}).get("approval_policy") or "none", "all_external_contributors"),
]

def read(repo, items=None, no_rule_is_data=False):
    """{name: value or None(unreadable)} for one repo. no_rule_is_data (INFRA mode): an HTTP 404 on the branch rule means 'no rule yet' = {} (a gap), not unreadable."""
    cache, out = {}, {}
    for name, path, fn, _ in (items or ITEMS):
        if path not in cache:
            rc, o = RUN(f"repos/{repo}" + (f"/{path}" if path else ""))
            cache[path] = {} if (no_rule_is_data and rc and path.endswith("protection") and "HTTP 404" in o) else _j((rc, o))
        d = cache[path]
        if d is None and path == "interaction-limits": d = {}      # an empty answer means no limit set
        try: out[name] = None if d is None else fn(d)
        except Exception: out[name] = None
    return out

def compare(game, infra):
    """-> (lines, number of differences). Values are booleans / enum words only."""
    lines, bad = [], 0
    for name, _, _, want in ITEMS:
        g, i = game.get(name), infra.get(name)
        if g is None: st, bad = "UNREADABLE", bad + 1
        elif g != want: st, bad = "DIFF", bad + 1
        else: st = "OK"
        lines.append(f"{st:10} {name}: game={_s(g)} infra={_s(i)} want={_s(want)}")
    return lines, bad

def _s(v): return "unreadable" if v is None else str(v)

def apply_commands(repo):
    """The gh commands that make GAME match; one list of argv (the protection body goes through stdin: (argv, body))."""
    prot = {"required_status_checks": {"strict": False, "contexts": ["tests"]}, "enforce_admins": True,
            "required_pull_request_reviews": None, "restrictions": None, "allow_force_pushes": False, "allow_deletions": False}
    return [
        (["gh", "api", "-X", "PUT", f"repos/{repo}/branches/main/protection", "--input", "-"], json.dumps(prot)),   # FIRST (#1370, #796 note of 29 Nov)
        (["gh", "api", "-X", "PATCH", f"repos/{repo}", "-F", "has_issues=false", "-F", "allow_squash_merge=true", "-F", "delete_branch_on_merge=true"], None),
        (["gh", "api", "-X", "PUT", f"repos/{repo}/interaction-limits", "-f", "limit=collaborators_only", "-f", "expiry=six_months"], None),
        (["gh", "api", "-X", "PUT", f"repos/{repo}/actions/permissions/fork-pr-contributor-approval", "-f", "approval_policy=all_external_contributors"], None),
        (["gh", "api", "-X", "PATCH", f"repos/{repo}", "-F", "allow_auto_merge=true"], None),                          # LAST, only after protection succeeded
    ]

def run_cmd(cmd, body=None):
    r = utf8run.run(cmd, capture_output=True, input=body)
    return r.returncode, (r.stdout or r.stderr)
EXEC = run_cmd        # tests swap in a recorder

def check(game=GAME, infra=INFRA, out=print):
    lines, bad = compare(read(game), read(infra))
    for l in lines: out(l)
    out(f"{bad} difference(s)" if bad else "GAME settings equal what the game needs")
    return 1 if bad else 0

def apply(game=GAME, ask=input, out=print):
    out("The owner applies these GitHub settings to " + game + ":")
    cmds = apply_commands(game)
    for c, _ in cmds: out("  " + " ".join(c))
    if (ask(f"Type the repo name ({game}) to apply: ") or "").strip() != game:
        out("not confirmed, nothing changed"); return 2
    fails, protected = 0, None
    for c, body in cmds:
        if "allow_auto_merge=true" in c and not protected:         # #1370: auto-merge on only when the protection call succeeded
            fails += 1; out("auto-merge not turned on: the branch protection call did not succeed (needs `main` to exist; run the first import)"); continue
        rc, o = EXEC(c, body)
        if "branches/main/protection" in " ".join(c): protected = rc == 0
        if rc: fails += 1; out(f"FAILED rc {rc}: {c[3] if len(c) > 3 else c[0]} (no output shown)")
    out(f"applied with {fails} failure(s); run --check to verify")
    return 1 if fails else 0

# ---- #1633: INFRA target (the fresh public `sw-factory`, plan section 4b) and the old-repo archive check. Read-only: GET calls only.
REQUIRED_LABELS = ["core", "pack", "review", "game", "infra", "manual", "hand", "rolling-list", "standing", "canary", "express", "blocked", "needs-orchestrator", "needs-triage", "needs-info",
                   "ready-for-agent", "ready-for-human", "wontfix", "P0", "P1", "P2", "P3", "tier-2", "tier-3", "no-automerge", "owner-merge",
                   "model:sonnet", "model:opus"]       # `in-progress` is not listed: the runner sets it itself
INFRA_ITEMS = [(("issues on" if n == "issues off" else n), p, (lambda d: d.get("has_issues") is True) if n == "issues off" else f, w) for n, p, f, w in ITEMS]

def _commit_email_ok(repo):
    """e-mail privacy proof without a secret (a stand-in: the account-level "keep my email private" setting cannot be read without a user token, so the newest commit's addresses are checked instead): the newest commit's author and committer e-mail is a GitHub noreply address. None = unreadable (empty repo too)."""
    d = _j(RUN(f"repos/{repo}/commits?per_page=1"))
    try: c = d[0]["commit"]; mails = [c["author"]["email"], c["committer"]["email"]]
    except Exception: return None
    return all(str(m).lower().endswith("@users.noreply.github.com") for m in mails)

def _labels_missing(repo):
    d = _j(RUN(f"repos/{repo}/labels?per_page=100"))
    if not isinstance(d, list): return None
    have = {x.get("name") for x in d if isinstance(x, dict)}
    return [l for l in REQUIRED_LABELS if l not in have]

def check_infra(repo, out=print):
    """Prints OK / MISSING / UNREADABLE per item for the INFRA target repo; the MISSING lines are the owner-ready list. Exit 1 on any gap."""
    vals = read(repo, INFRA_ITEMS, no_rule_is_data=True)
    rows = [(n, vals.get(n), w, _s(vals.get(n)), _s(w)) for n, _, _, w in INFRA_ITEMS]
    rows.append(("e-mail privacy", _commit_email_ok(repo), True, "", "noreply e-mail on the newest commit"))
    lm = _labels_missing(repo)
    rows.append(("labels present", None if lm is None else not lm, True, "" if not lm else "missing: " + ", ".join(lm), "all labels"))
    bad = 0
    for name, v, want, have, wanted in rows:
        if v is None: st, bad = "UNREADABLE", bad + 1
        elif v != want: st, bad = "MISSING", bad + 1
        else: st = "OK"
        out(f"{st:10} {name}: have={have or _s(v)} want={wanted}")
    out(f"{bad} item(s) missing in {repo}: apply them (owner script, #1486), then run again" if bad else f"{repo} settings are complete")
    return 1 if bad else 0

def check_archive(old, out=print):
    """The OLD repo must be archived, private, and no workflow can run (T5 uses this). Read-only."""
    r = _j(RUN(f"repos/{old}")); a = _j(RUN(f"repos/{old}/actions/permissions"))
    rows = [("archived", None if r is None else r.get("archived") is True), ("private", None if r is None else r.get("private") is True),
            ("no workflow can run (actions off)", None if a is None else a.get("enabled") is False)]
    bad = 0
    for name, v in rows:
        st = "UNREADABLE" if v is None else "OK" if v else "MISSING"
        bad += st != "OK"; out(f"{st:10} {name}: {old}")
    out(f"{bad} archive item(s) missing" if bad else f"{old} is a frozen private archive")
    return 1 if bad else 0

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true"); g.add_argument("--apply", action="store_true")
    g.add_argument("--check-infra", metavar="REPO", help="#1633: settings of the INFRA target repo (read-only)")
    g.add_argument("--check-archive", metavar="OLD_REPO", help="#1633: the old repo is archived + private + no workflow can run (read-only)")
    ap.add_argument("--game-repo", default=GAME); ap.add_argument("--infra-repo", default=INFRA)
    a = ap.parse_args(argv)
    if a.check_infra: return check_infra(a.check_infra)
    if a.check_archive: return check_archive(a.check_archive)
    return check(a.game_repo, a.infra_repo) if a.check else apply(a.game_repo)

if __name__ == "__main__":
    sys.exit(main())
