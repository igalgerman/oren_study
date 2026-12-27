"""#636 The only way an orchestrator agent merges a PR by hand. It refuses a draft, a PR labelled blocked / no-automerge /
owner-merge, and a PR whose issue is owner-gated with its gate CLOSED (owner_q.py gate #n) - the same guard as the runner.
Otherwise it marks `gh pr merge <pr> --auto --squash` (GitHub merges when the checks are green); a PR that is already clean is squash-merged directly (#1036). Head pinned.
Usage: python tools/runner/merge.py <pr>
#862 the merge workflow (.github/workflows/merge.yml) runs `merge.py --pr <n>` (or `--issue <n>`: every open PR that names the issue, after an
owner answer): with config `merge_where = "actions"` it applies the runner's rules (merge_rules.review_refusal: VERDICT PASS for the head, TEST: PASS
for T2+, tests green, not draft; then runner.merge_block: no-automerge / blocked / owner-merge unless the owner's merge-OK, owner gate, trusted
authors) and squash-merges with --match-head-commit (the workflow's App token, so the push workflows start). `merge_where = "pc"` (default): does nothing.
`--all` (the 15-minute schedule backstop) tries every open, non-draft PR; #3061: after the first merge of a batch the rest are held (their merged-tests ran on the older main) and re-tested next run.
#1827 (3): the merge job never runs PR code. `merge.py --merged-tests <--all | --pr n | --issue n ...>` runs in the separate `merged-tools` job (no App token, no secrets) and prints
`result=<json>` {pr: {sha, why}} of the PRs whose tools tests FAIL on the PR merged with main (merged_tests.py); the merge job reads it from env MERGED_TESTS and refuses those heads. Exit: 0 merged / nothing to do, 1 not ready (REFUSED line, no merge; also a head
that moved or a PR merged a moment earlier), 2 bad usage, 3 the merge itself failed.
"""
import json, re, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import runner as R
import merge_rules as MR
import trust

PR_FIELDS = "number,state,isDraft,mergeable,headRefOid,commits,comments,files,statusCheckRollup,autoMergeRequest"

def alarm(text, pr=None, gh=None):
    """#2972: a failed disarm is an alarm to the orchestrator (alerts.py); in the workflow it is also printed. Never raises.
    #3093: a GitHub Actions runner has no `hc` and no runner state, so alerts.py reaches no one there. In the workflow the alarm is also a PR comment (REST, the job's
    pull-requests: write), once per distinct text, which the orchestrator's PR scan reads; the run itself stays green."""
    print(f"ALARM: {text}")
    try:
        import alerts; alerts.raise_alarm("AUTO-MERGE-DISARM", "", text)
    except Exception: pass
    if pr and __import__("os").environ.get("GITHUB_ACTIONS"):
        try:
            import hashlib
            gh = gh or R.gh
            mark = "<!-- disarm-alarm:" + hashlib.sha1(text.encode()).hexdigest()[:12] + " -->"
            path = f"repos/{{owner}}/{{repo}}/issues/{pr}/comments"
            rc, out = gh("api", path, "--jq", ".[].body")
            if rc == 0 and mark in (out or ""): return
            gh("api", "-X", "POST", path, "-f", f"body=ALARM AUTO-MERGE-DISARM (merge workflow): {text}\n{mark}")
        except Exception: pass

GENERATED = ("oren2/index.html", "oren2/cf/public/index.html")     # #3809: built copies, rebuilt by every game PR from the sources: a shared build output alone is no shared change (game-tree-ok: only path names compared, nothing is read)

def main_changed_files(since, gh):
    """#3809: {path} changed by the commits on main made since `since` (ISO time); None when GitHub could not be read."""
    rc, out = gh("api", f"repos/{R.REPO}/commits?sha={R.BRANCH}&since={since}&per_page=30", "--jq", "[.[].sha]")
    try: shas = json.loads(out) if rc == 0 else None
    except (ValueError, TypeError): shas = None
    if not isinstance(shas, list): return None
    files = set()
    for sha in shas:
        rc, out = gh("api", f"repos/{R.REPO}/commits/{sha}", "--jq", "[.files[].filename]")
        try: fl = json.loads(out) if rc == 0 else None
        except (ValueError, TypeError): fl = None
        if not isinstance(fl, list): return None
        files |= set(fl)
    return files

def stale_ci_refusal(p, gh):
    """#3809: '' | why. main changed one of the PR's files AFTER the PR's CI started: that CI never saw both changes together (two PRs on the same file, each green alone, broke main).
    A head with main merged in has a newer CI and passes. No shared file, no CI start time or an unreadable main = '' (nothing else is loosened)."""
    since = MR.ci_started((p or {}).get("statusCheckRollup"))
    mine = {f.get("path") for f in (p or {}).get("files") or [] if f.get("path")} - set(GENERATED)
    if not since or not mine: return ""
    changed = main_changed_files(since, gh)
    shared = sorted(mine & (changed or set()))
    if not shared: return ""
    return (f"main changed {', '.join(shared[:3])}{f' (+{len(shared) - 3} more)' if len(shared) > 3 else ''} after this PR's CI started ({since}); "
            f"merge main into the branch so CI runs again on both changes")

def is_armed(p): return bool((p or {}).get("autoMergeRequest"))

def disarm(pr, gh):
    """#2972: take GitHub's auto-merge off. -> '' (done) | the error text."""
    rc, out = gh("pr", "merge", str(pr), "--disable-auto")
    if rc == 0: return ""
    return MR.disarm_error(pr, gh, (out or "").strip() or f"gh pr merge --disable-auto failed (exit {rc})")   # #3806: a cancelled call or a finished PR is no alarm

def refuse(pr, line, gh, armed=None):
    """#2972: a guard refused PR `pr`: if its auto-merge is armed (armed=None: read it) take it off, so GitHub cannot merge a head the guard refused on an old arming.
    -> (rc, line): 1 + the line (with ', auto-merge disarmed' when it was armed); 3 + an ALARM when the disarm failed."""
    if "the tests are not green" in line: return 1, line               # pending / red checks are GitHub's own wait for an armed PR, not a guard refusal
    if armed is None:
        rc, out = gh("pr", "view", str(pr), "--json", "autoMergeRequest")
        try: armed = is_armed(json.loads(out)) if rc == 0 else True      # unreadable: try the disarm anyway (harmless when not armed)
        except (ValueError, TypeError): armed = True
    if not armed: return 1, line
    err = disarm(pr, gh)
    if not err: return 1, f"{line} (auto-merge was armed: disarmed)"
    import alerts; alarm(alerts.disarm_failed_text(pr, err), pr, gh)
    return 3, f"{line} ALARM: disarm failed: {err[:200]}"
def merge_where(): return MR.where(R.CFG)

def merge_pr(pr, gh=None, block=None, direct=False, sha=None, armed=None):
    """#1036: returns (rc, line). Head pinned (--match-head-commit); GitHub refuses --auto for a PR already clean -> merge directly."""
    gh = gh or R.gh
    if why := R.not_here(): return 1, f"REFUSED: PR #{pr}: {why}"      # #5323: before refuse(): the auto-merge may be armed by the machine that holds the merges
    if block and (why := block(pr)):          # injected guard: refuse before any gh call
        return refuse(pr, f"REFUSED: PR #{pr}: {why}", gh, armed)
    sha = sha or R.pr_field(gh("pr", "view", pr, "--json", "headRefOid")[1], "headRefOid")   # #904: merge exactly the head the gate was checked for
    if not re.fullmatch(r"[0-9a-f]{40}", sha or ""):
        return 1, f"REFUSED: PR #{pr}: cannot read the head commit"
    why = "" if block else R.merge_block(pr, sha=sha)
    if why:
        return refuse(pr, f"REFUSED: PR #{pr}: {why}", gh, armed)
    if not block and armed is not False:                       # #3809: merge_in_actions checked it on its own read already (armed=False)
        rc_, o = gh("pr", "view", str(pr), "--json", "files,statusCheckRollup")
        try: pv = json.loads(o) if rc_ == 0 else {}
        except (ValueError, TypeError): pv = {}
        why = stale_ci_refusal(pv, gh) if isinstance(pv, dict) else ""
        if why: return refuse(pr, f"REFUSED: PR #{pr}: {why}", gh, armed)
    pin = ["--match-head-commit", sha]
    if direct:                                # #862: the workflow checked everything just now: merge, no auto-merge arming
        rc, out = gh("pr", "merge", pr, "--squash", *pin)
        if rc == 0: return 0, f"PR #{pr}: merged (squash, head {sha[:7]})"
        out = out.strip() or f"gh pr merge failed (exit {rc})"
        race = R.head_modified(out) or R.merge_conflict(out) or "already merged" in out.lower()     # a normal race with another run / a push: not ready, not an error
        return (1, f"REFUSED: PR #{pr}: {out}") if race else (3, out)
    rc, out = gh("pr", "merge", pr, "--auto", "--squash", *pin)
    if rc == 0:
        return 0, f"PR #{pr}: auto-merge armed (not merged yet; GitHub merges when the checks are green)"
    if R.auto_refused_clean(out):
        rc, out = gh("pr", "merge", pr, "--squash", *pin)
        if rc == 0:
            return 0, f"PR #{pr}: merged (squash; it was already clean, auto-merge not needed)"
    return 1, out.strip() or f"gh pr merge failed (exit {rc})"

def current_main(gh=None):
    """#3061: the SHA main has right now ('' when unreadable)."""
    rc, out = (gh or R.gh)("api", f"repos/{R.REPO}/git/ref/heads/{R.BRANCH}", "--jq", ".object.sha")
    out = (out or "").strip()
    return out if rc == 0 and re.fullmatch(r"[0-9a-f]{40}", out) else ""

def merge_in_actions(pr, gh=None, tests=None, tested_main=None, current_main=None):
    """#862: (rc, line) for one PR in the merge workflow. 'pc' mode: nothing (the runner on the PC merges).
    #1827 (3): after the review rules and before the squash, the result of the tools tests on the PR MERGED with main is checked: `tests(pr, sha)` -> '' | why. This job
    holds the App token, so it NEVER runs PR code: the result comes from the separate token-free `merged-tools` job (env MERGED_TESTS, merged_results)."""
    if merge_where() != "actions": return 0, f"PR #{pr}: merge_where is pc, the runner on the PC merges; nothing to do"
    gh = gh or R.gh
    rc, out = gh("pr", "view", pr, "--json", PR_FIELDS)
    try: p = json.loads(out)
    except (ValueError, TypeError): return 1, f"REFUSED: PR #{pr}: cannot read the PR"
    if rc or not isinstance(p, dict): return 1, f"REFUSED: PR #{pr}: cannot read the PR"
    armed = is_armed(p)
    if (p.get("state") or "OPEN").upper() != "OPEN": return 0, f"PR #{pr}: already {p['state'].lower()}; nothing to do"
    drc, diff = gh("pr", "diff", pr)
    why = MR.review_refusal(p, diff if drc == 0 else "")
    if why: return refuse(pr, f"REFUSED: PR #{pr}: {why}", gh, armed)
    if tests is None:
        res = merged_results_env(); tested_main = res.get("_main")
        tests = lambda n, sha: (res.get(str(n)) or {}).get("why", "") if (res.get(str(n)) or {}).get("sha") == sha else ""
    why = tests(pr, p.get("headRefOid") or "")
    if why: return refuse(pr, f"REFUSED: PR #{pr}: {why}", gh, armed)
    if tested_main:                       # #3061: separate runs (one per --pr) must not merge on a merged-tests result from an older main; the PR head stays untouched
        cur = (current_main or (lambda: globals()["current_main"](gh)))()
        if cur != tested_main: return refuse(pr, f"REFUSED: PR #{pr}: main moved since its merged-tests ({tested_main[:7]} -> {(cur or 'unreadable')[:7]}); re-tested next run", gh, armed)
    why = stale_ci_refusal(p, gh)                                      # #3809
    if why: return refuse(pr, f"REFUSED: PR #{pr}: {why}", gh, armed)
    rc, line = merge_pr(pr, gh, direct=True, sha=p.get("headRefOid"), armed=False)    # armed=False: merge_pr does not disarm, this wrapper does it once
    if rc == 1 and line.startswith("REFUSED"): return refuse(pr, line, gh, armed)   # #2972: also a race refusal of the direct merge
    return (1 if line.startswith("REFUSED") and rc != 3 else rc), line

def armed_for_head(p):
    """Pure (#5314): did the factory's own bot arm auto-merge after the newest commit of the PR (so the runner's guard judged this head, not an older one)? Armed by hand, anything missing, or a commit list that
    may be cut (100) = False. Limit: a commit made before the arming and pushed after it looks the same; it still needs its own review PASS."""
    cs, am = p.get("commits") or [], p.get("autoMergeRequest") or {}
    at = am.get("enabledAt") or ""
    return bool(at) and trust.is_bot({"author": am.get("enabledBy") or {}}) and 0 < len(cs) < 100 and all(c.get("committedDate") and c["committedDate"] <= at for c in cs)

def sweep_armed(gh=None):
    """#2972, the mechanism that needs no live runner pass: the 15-minute `--all` backstop (any merge_where) looks at every OPEN PR whose auto-merge is armed and applies the guard to its
    CURRENT head (draft, no review PASS / tester PASS for this head, Tier R label without the merge-OK, owner gate: merge_rules.review_refusal + runner.merge_block). A refused head is disarmed, so
    an arming made for an older head cannot merge a head that moved (main merged in, a push) before the checks went green. Pending / red checks alone keep the arming (GitHub waits for green).
    #5314: GitHub Actions has no review log and could not read the owner gate, so two answers there say nothing about the PR: "not an Opus review" and "cannot read the owner gate". Where no log exists they do
    not disarm a PR that was armed for this very head (armed_for_head): the runner's own guard judged both when it armed it (a gate that closes after that is not seen here). Every other rule disarms, and so does everything on a Tier R PR or a head that moved.
    -> (0, [lines]); a failed disarm is a ::warning:: line + an alarm, never rc 3 (#3093)."""
    gh = gh or R.gh
    has_log = (R.RUNS / "review_log.jsonl").exists()      # once, before the reads below can write a row to it
    rc, out = gh("pr", "list", "--state", "open", "--limit", "100", "--json", "number")
    try: rows = json.loads(out) if rc == 0 else []
    except ValueError: rows = []
    lines, worst = [], 0
    for r in rows:
        pr = str(r.get("number"))
        rc, o = gh("pr", "view", pr, "--json", PR_FIELDS + ",labels,body,headRefName")
        try: p = json.loads(o) if rc == 0 else {}
        except ValueError: p = {}
        if not isinstance(p, dict) or not is_armed(p) or (p.get("state") or "OPEN").upper() != "OPEN": continue
        sha = p.get("headRefOid") or ""
        drc, diff = gh("pr", "diff", pr)
        why = MR.review_refusal(p, diff if drc == 0 else "")
        if why.startswith("the tests are not green"): why = ""      # pending / red checks: GitHub's own wait
        if not why:
            no_log = not has_log and armed_for_head(p)
            why = R.merge_block(pr, sha=sha, no_log=no_log)
            if no_log and why.startswith("cannot read the owner gate of #"): why = ""      # #5314: the last rule of merge_block; a Tier R PR's own card reads "of PR #"
        why = why or stale_ci_refusal(p, gh)     # #3809: an arming made on a CI that did not see main's change to the same file
        if not why: continue
        rc2, line = refuse(pr, f"PR #{pr}: armed auto-merge refused for head {sha[:7]}: {why}", gh, True)
        if rc2 == 3: line = f"::warning::{line}"      # #3093: the alarm (alerts.py) already reached the orchestrator; the run stays green, no main-red P0 for a refusal that broke no code
        lines.append(line)
    return 0, lines

def merged_results_env(env=None):
    """The merged-tools job's result from env MERGED_TESTS: {pr: {sha, why}} (failures only); anything unreadable = {} (nothing refused)."""
    try: d = json.loads((env if env is not None else __import__("os").environ).get("MERGED_TESTS") or "{}")
    except ValueError: return {}
    return d if isinstance(d, dict) else {}

def fair_deadline(now, deadline, left):
    """Pure: the deadline for the next PR = now + the time still available / the PRs still to test (min 1), never past the shared deadline."""
    return min(deadline, now + max(0.0, deadline - now) / max(1, left))

def merged_results(prs, gh=None, test=None, deadline=None, now=None, main_sha=None):
    """#1827 (3), run by the token-free `merged-tools` job (merge.py --merged-tests): the tools tests on each open non-draft PR of a TRUSTED author (#800: the owner login or the App bot; never a fork, never a stranger: the tests are the PR's own code) merged with main -> {pr: {sha, why}} for
    the ones that FAIL. ONE deadline for the whole call, shared fairly (fair_deadline), so many PRs never pass the job limit and a red PR cannot starve the later ones.
    `test(sha, deadline)` -> '' | why (default merged_tests.refusal)."""
    import time, merged_tests
    gh, test, now = gh or R.gh, test or (lambda sha, dl: merged_tests.refusal(sha, deadline=dl)), now or time.time
    end = deadline if deadline is not None else now() + merged_tests.BUDGET_S
    out = {}
    for i, pr in enumerate(prs):
        rc, o = gh("pr", "view", pr, "--json", "state,isDraft,headRefOid,author,isCrossRepository")
        try: p = json.loads(o) if rc == 0 else {}
        except ValueError: p = {}
        sha = p.get("headRefOid") or ""
        if (p.get("state") or "").upper() != "OPEN" or p.get("isDraft") or not re.fullmatch(r"[0-9a-f]{40}", sha): continue
        if p.get("isCrossRepository") or not trust.ok(p):      # review of PR 2159: this job runs the PR's code in the repo's own context: only the #800 trusted authors, never a fork or a stranger
            print(f"::notice::merged tools tests: PR #{pr} is from an untrusted author or a fork; not fetched, not run"); continue
        if now() >= end: print(f"::notice::merged tools tests: no time left for PR #{pr}; not run (the tools CI job runs them)"); continue
        why = test(sha, fair_deadline(now(), end, len(prs) - i))
        if why: out[str(pr)] = {"sha": sha, "why": why}
    m = (main_sha or _main_sha)() if prs else ""
    if m: out["_main"] = m      # #3061: the main these results ran on (merge_in_actions refuses when main moved)
    return out

def _main_sha():
    import merged_tests
    r = merged_tests._git(None, "rev-parse", "origin/main")
    return r.stdout.strip() if r.returncode == 0 else ""

def merge_batch(prs, merge=None):
    """#3061: the merged-tools result of every PR in the batch was computed against the main from BEFORE the batch (two PRs green alone, red together: main broke).
    So after the first PR merges, the others are held (rc 0, 'main moved'): the next run (the 15-minute backstop, or the next workflow trigger) re-tests them on the new main.
    Nothing touches a PR head (no update-branch), so an owner merge-OK for that head stays valid. A refused PR does not move main, so it does not hold the rest. -> (rc, [lines])."""
    merge, rcs, lines, merged = merge or merge_in_actions, [], [], False
    for pr in prs:
        if merged and len(prs) > 1:
            lines.append(f"PR #{pr}: held: main moved (a PR of this batch merged); its tests ran on the older main, so the next run tests it on the new one"); continue
        rc, line = merge(pr); lines.append(line); rcs.append(rc)
        merged = merged or (rc == 0 and " merged" in line and "already" not in line and "nothing to do" not in line)
    return max(rcs + [0]), lines

def targets(argv, gh=None):
    """PR numbers named by `--all` | `--pr n` | `--issue n` (possibly several groups, as the workflow passes them); None on bad usage."""
    num = lambda x: x.lstrip("#").isdigit()
    prs, i = [], 0
    while i < len(argv):
        if argv[i] == "--all": prs += open_prs(gh); i += 1
        elif argv[i] in ("--pr", "--issue") and i + 1 < len(argv) and num(argv[i + 1]):
            n = argv[i + 1].lstrip("#"); prs += [n] if argv[i] == "--pr" else issue_prs(int(n), gh); i += 2
        else: return None
    return list(dict.fromkeys(prs))

def issue_prs(n, gh=None):
    """Open PR numbers whose body names issue n (Fixes / Closes / ...)."""
    rc, out = (gh or R.gh)("pr", "list", "--state", "open", "--limit", "100", "--json", "number,body")
    try: rows = json.loads(out) if rc == 0 else []
    except ValueError: rows = []
    return [str(r["number"]) for r in rows if n in R.pr_issues(r.get("body"))]

def open_prs(gh=None):
    """Open, non-draft PR numbers (the schedule backstop of the merge workflow)."""
    rc, out = (gh or R.gh)("pr", "list", "--state", "open", "--limit", "100", "--json", "number,isDraft")
    try: rows = json.loads(out) if rc == 0 else []
    except ValueError: rows = []
    return [str(r["number"]) for r in rows if not r.get("isDraft")]

def main(argv):
    if argv[:1] == ["--merged-tests"]:      # the token-free `merged-tools` job: prints one line, `result=<json>` (also written to $GITHUB_OUTPUT by the workflow step)
        prs = targets(argv[1:]) if merge_where() == "actions" else []
        if prs is None: print(__doc__); return 2
        print("result=" + json.dumps(merged_results(prs), separators=(",", ":"))); return 0
    num = lambda x: x.lstrip("#").isdigit()
    sweep_rc = 0
    if argv == ["--sweep"]:                # #2972: only the disarm sweep, any merge_where (the workflow runs it with the job's own token, no App key needed)
        rc, sl = sweep_armed()
        for l in sl: print(l)
        return rc
    if argv == ["--all"]:                  # #2972: the backstop disarms an armed PR whose current head the guard refuses, in every merge_where mode
        sweep_rc, sl = sweep_armed()
        for l in sl: print(l)
    if argv == ["--all"] or (len(argv) == 2 and argv[0] in ("--pr", "--issue") and num(argv[1])):
        if argv[0] == "--all": prs = open_prs() if merge_where() == "actions" else []
        elif argv[0] == "--pr": prs = [argv[1].lstrip("#")]
        else: prs = issue_prs(int(argv[1].lstrip("#"))) if merge_where() == "actions" else []
        if not prs: print(f"no open PR to merge ({' '.join(argv)}, merge_where={merge_where()})"); return sweep_rc
        rc, lines = merge_batch(prs)
        for l in lines: print(l)
        return max(rc, sweep_rc)
    if len(argv) != 1 or not num(argv[0]):
        print(__doc__); return 2
    rc, line = merge_pr(argv[0].lstrip("#"))
    print(line)
    return rc

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
